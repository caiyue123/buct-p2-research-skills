"""Align two versions by observation identity. Keep each decision and both values."""
from __future__ import annotations
from collections import Counter, defaultdict
from decimal import Decimal
from math import fsum

from sources import (Gap, READ, codes_ok, dec, keys, missing, need, table, text)
import json
import re


def columns(v):
    return [v] if isinstance(v, str) else v


def identity(r, cols):
    parts = [str(r[k]) if r[k] is not None else "" for k in cols]
    need(all(x.strip() for x in parts), f"blank identifier in {cols}: {parts}")
    return parts[0] if len(parts) == 1 else json.dumps(parts, ensure_ascii=False, separators=(",", ":"))


def checkcols(names, allnames, role):
    need(isinstance(names, list) and names and len(set(names)) == len(names), f"need distinct {role} columns")
    need(set(names) <= set(allnames), f"{role}: {set(names) - set(allnames)} not in {allnames}")


def indexed(rows, cols):
    out = defaultdict(list)
    for i, r in enumerate(rows, 1):
        out[identity(r, cols)].append((i, r))
    return out


def sentinel_hints(root, plan, raw, quantities, codes):
    """Flag a narrow, explicit missing-code statement contradicted by the plan. Never infer a deletion."""
    from pathlib import Path
    from sources import read, under
    root = Path(root)
    docs = {"source": str(plan["source"])}
    names = {"dictionary.md", "task.md"}
    if (root / "case.json").is_file():
        doc = read(root / "case.json")
        from scope import dictionary_name
        if dictionary_name(doc):
            names.add(dictionary_name(doc))
        for k in ("question","dictionary","data_dictionary","task"):
            if isinstance(doc.get(k),str):
                docs["case.json#"+k] = doc[k]
    for name in sorted(names):
        p = under(root, name)
        try:
            if p.is_file() and p.suffix.lower() in (".md", ".txt") and p.stat().st_size <= 500000:
                docs[name] = p.read_text("utf-8-sig")
        except (UnicodeError, OSError):
            pass
    number = r"(?<![0-9a-z.+\-])([+\-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+\-]?\d+)?)(?![0-9a-z.])"
    link = r"\s*(?:表示|代表|为|指|means|denotes|is|=)\s*"
    expressions = [number + link + r"(?:(?:响应|读数|测量|数值|数据|值|a|not)\s*)?(?:缺失|未测|缺测|无读数|missing|unobserved)",
                   r"(?:缺失码|缺测码|未测码|missing[\s_-]+code)\s*(?:是|为|=|:|：|is)?\s*" + number]
    hints = []
    for name, doc in docs.items():
        body = doc.replace("−", "-").replace(chr(96), "")
        for expr in expressions:
            for match in re.finditer(expr, body, re.I):
                token = match.group(1)
                value = dec(token)
                if value is None:
                    continue
                hits = [field for field in sorted(quantities) if field in raw[0]
                        and not missing(token, codes.get(field, []), True) and any(dec(r[field]) == value for r in raw)]
                before = re.split(r"[。；;\n]",body[max(match.start()-80,0):match.start()])[-1]
                mentioned = [k for k in raw[0] if re.search(r"(?<![a-zA-Z0-9_])"+re.escape(k)+r"(?![a-zA-Z0-9_])",before)]
                if len(mentioned)==1 and mentioned[0] in codes and mentioned[0] not in hits:
                    if re.search(re.escape(mentioned[0])+r"\s*(?:列)?(?:的|中|[:：])\s*$",before):
                        continue
                if hits:
                    hints.append({"document": name, "line": body.count("\n", 0, match.start()) + 1,
                                  "statement": match.group(0), "code": token, "check": hits})
    return hints


def reconcile(root, plan):
    raw, meta = table(root, plan)
    names = meta["columns"]
    ids = columns(plan.get("key", []))
    if ids:
        checkcols(ids, names, "key")
    else:
        need(plan.get("row_id") is True and not plan.get("mirror") and not plan.get("population"),
             "set key or, for a single table without IDs, row_id:true to count logical records")
    policy = plan.get("duplicates", "review")
    need(policy in ("review", "collapse_exact"), "duplicates must be review or collapse_exact")
    codes = plan.get("missing", {})
    codes_ok(codes, names)
    issues = []
    quantities = {a[t] for a in plan.get("analyses", [plan]) for t in ("x", "y") if a.get(t)}
    numeric_filters = {name for a in plan.get("analyses", [plan]) for name, choices in a.get("where", {}).items()
                       if isinstance(choices, list) and choices and all(type(x) in (int, float) for x in choices)}
    numeric = quantities | numeric_filters
    hints = sentinel_hints(root, plan, raw, numeric, codes)
    if "missing_basis" in plan:
        need(isinstance(plan["missing_basis"], str) and text(plan["missing_basis"]), "give missing_basis")
    if hints and not plan.get("missing_basis") and not plan.get("confirm",{}).get("missing"):
        h = hints[0]
        issues.append(f"{h['document']} 第 {h['line']} 行提到 {h['statement']}，实测列有该值但计划未声明。核对 missing 或说明 missing_basis")
    sources = {"primary": meta}
    audit = {"input_n": len(raw), "duplicate_rows": 0, "duplicate_ids": [], "conflict_ids": [], "missing_ids": [],
             "extra_ids": [], "checked": 0, "mirror_state": "not requested", "paired_missing": 0,
             "population": "query only" if "sql" in plan else "source rows"}
    records = []
    content_fields = [k for k in names if k not in ids]
    same_content = Counter(tuple(r[k] for k in content_fields) for r in raw)
    audit.update(missing_hints=hints, content_fields=content_fields, duplicates_ignoring_key=sum(n - 1 for n in same_content.values()),
                 blank_counts={k: sum(not text(r[k]) for r in raw) for k in names},
                 missing_counts={k: sum(missing(r[k], codes.get(k, []), k in numeric) for r in raw) for k in names})
    grouped = indexed(raw, ids) if ids else {str(i): [(i, r)] for i, r in enumerate(raw, 1)}
    for k, items in grouped.items():
        exact = True
        if len(items) > 1:
            exact = all(v == items[0][1] for _, v in items)
            audit["duplicate_rows"] += len(items) - 1
            audit["duplicate_ids"].append(k)
            if policy == "review" or not exact:
                issues.append(f"{k} 主键重复，" + ("未指定去重规则" if exact else "同键记录内容不同，需先裁决"))
        for j, (line, r) in enumerate(items):
            drop = ""
            if len(items) > 1:
                if policy == "collapse_exact" and exact:
                    drop = "duplicate" if j else ""
                else:
                    drop = "unresolved_key"
            records.append(dict(id=k, line=line, raw=r, data=dict(r), skip=drop, other_line=None, alt={}, changed=[]))
    records.sort(key=lambda x: x["line"])
    if "population" in plan:
        pop = plan["population"]
        keys(pop, READ + ["key", "basis"], "population")
        try:
            poprows, popmeta = table(root, {"input": plan["input"], **pop})
            cols = columns(pop.get("key", ids))
            checkcols(cols, popmeta['columns'], "population")
            wanted = indexed(poprows, cols)
            unmatched = sorted(k for k in set(wanted) | set(grouped) if len(wanted.get(k, ())) != len(grouped.get(k, ())))
            audit["population"] = {"expected": len(poprows), "mismatch": unmatched, "basis": pop.get("basis", "")}
            sources["population"] = popmeta
            if unmatched:
                issues.append(f"样本清单与取数记录不符，共 {len(unmatched)} 个键，如 {unmatched[:4]}")
        except Gap as e:
            issues.append("样本清单不可用 " + str(e))
    conflicts = []
    comparisons = []
    result = dict(records=records, audit=audit, sources=sources, issues=issues, conflicts=conflicts, comparisons=comparisons, columns=list(names), mirror_rows=[])
    if "inventory" in plan:
        from scope import multiset
        multiset(root, plan, result)
    if "mirror" not in plan:
        return result
    m = plan["mirror"]
    keys(m, READ + ["key", "fields", "authority", "basis", "append", "missing", "scope"], "mirror")
    authority = m.get("authority", "review")
    need(authority in {"review", "primary"}, "use primary only with evidence, otherwise review")
    if authority == "primary":
        need(text(m.get("basis")), "give mirror.basis for precedence")
    fields = m.get("fields")
    if isinstance(fields, list):
        checkcols(fields, names, "mirror.fields")
        fields = {q: q for q in fields}
    need(isinstance(fields, dict) and fields, "specify mirror.fields to compare")
    keys(fields, names, "mirror.fields")
    add = m.get("append", {})
    need(isinstance(add, dict) and not (set(names) & set(add)), "append fields need unused output names")
    targets = {a.get(t) for a in plan.get("analyses", [plan]) for t in ("group", "x", "y", "subject", "pair") if a.get(t)}
    targets.update(k for a in plan.get("analyses", [plan]) for k in a.get("where", {}))
    omitted = sorted(targets - set(fields) - set(ids))
    if omitted:
        audit.update(unchecked=omitted, scope=m.get("scope"))
        if not text(m.get("scope")) and quantities.intersection(omitted):
            issues.append("镜像未核对测量字段 " + ", ".join(omitted) + "。补齐 fields 或按工单声明 scope")
    result["columns"] += list(add)
    for rec in records:
        rec["data"].update(dict.fromkeys(add))
    audit["authority"] = authority
    audit["basis"] = m.get("basis", "未声明优先顺序")
    try:
        other, refmeta = table(root, m)
    except Gap as e:
        audit["mirror_state"] = "unavailable"
        issues.append("第二来源无法读取，未完成独立核对。" + str(e))
        return result
    sources["mirror"] = refmeta
    result["mirror_rows"] = other
    otherids = columns(m.get("key", ids))
    checkcols(otherids, refmeta["columns"], "mirror.key")
    need(len(otherids) == len(ids), "key arity differs")
    need(meta["file"] != refmeta["file"] or meta.get("sql") != refmeta.get("sql") or meta.get("sheet") != refmeta.get("sheet") or
         meta.get("params") != refmeta.get("params"),
         "the same selection is not a second source")
    codes2 = m.get("missing", {})
    codes_ok(codes2, refmeta["columns"])
    check = []
    for f, rule in fields.items():
        rule = {"column": rule} if isinstance(rule, str) else rule
        keys(rule, ["column", "scale", "offset", "atol", "type"], "mirror.fields." + f)
        ref = rule.get("column", f)
        checkcols([ref], refmeta["columns"], "mirror")
        scale, offset, tol = [dec(rule.get(k, v)) for k, v in (("scale", 1), ("offset", 0), ("atol", 0))]
        need(None not in (scale, offset, tol) and tol >= 0 and scale != 0, "invalid unit conversion " + f)
        typ = rule.get("type", "number" if f in numeric or scale != 1 or offset != 0 or tol else "text")
        need(typ in ("text", "number") and (typ == "number" or (scale == 1 and offset == 0 and tol == 0)), f"type mismatch {f}")
        check.append((f, ref, scale, offset, tol, typ))
    need(len({t[1] for t in check}) == len(check), "two primary fields bound to the same mirror field")
    if add:
        checkcols(list(add.values()), refmeta["columns"], "append")
    spans = {f: dict(mirror=ref, scale=str(scale), offset=str(off), tolerance=str(tol), paired=0, max_abs=None, example=None)
             for f, ref, scale, off, tol, kind in check if kind == "number"}
    otheridx = indexed(other, otherids)
    diff = set()
    ambiguous = {k for k, items in otheridx.items() if len(items) != 1}
    audit.update(missing_ids=sorted(set(grouped) - set(otheridx)), extra_ids=sorted(set(otheridx) - set(grouped)),
                 mirror_duplicates=sorted(ambiguous), mirror_fields=fields, mirror_state="aligned")
    if ambiguous or audit["missing_ids"] or audit["extra_ids"]:
        audit["mirror_state"] = "unequal coverage"
        if authority != "primary" or ambiguous:
            issues.append("第二来源有未决键差异，需核实两侧覆盖范围或重复记录")

    def log(row, why, column="", ref="", a=None, b=None, scaled=None):
        entry = dict(id=row["id"], primary_line=row["line"], mirror_line=row["other_line"],
                     reason=why, column=column, mirror_column=ref, primary=a, mirror=b, converted=scaled,
                     use="matched" if why in ("equal", "both_missing") else authority)
        comparisons.append(entry)
        if why not in ("equal", "both_missing"):
            conflicts.append(entry)
    for rec in records:
        k = rec["id"]
        if rec["skip"]:
            continue
        if k not in otheridx or k in ambiguous:
            log(rec, "not_in_mirror" if k not in otheridx else "mirror_duplicate")
            continue
        (rec["other_line"], r), = otheridx[k]
        audit["checked"] += 1
        for alias, col in add.items():
            rec["data"][alias] = None if missing(r[col], codes2.get(col, ())) else r[col]
        for f, ref, scale, offset, tol, typ in check:
            a, b = rec["raw"][f], r[ref]
            left, right = missing(a, codes.get(f, ()), typ == "number" or f in numeric), missing(b, codes2.get(ref, ()), typ == "number")
            if left and right:
                audit["paired_missing"] += 1
                log(rec, "both_missing", f, ref, a, b)
                continue
            scaled = None
            if typ == "number":
                av, bv = dec(a), dec(b)
                if not right and bv is not None:
                    scaled = str(scale * bv + offset)
                equal = False
                if not left and not right and av is not None and scaled is not None:
                    delta = abs(av - Decimal(scaled))
                    equal = delta <= tol
                    span = spans[f]
                    span["paired"] += 1
                    if span["max_abs"] is None or delta > Decimal(span["max_abs"]):
                        span.update(max_abs=str(delta), example=k)
            else:
                scaled = None if right else b
                equal = not left and not right and text(a) == text(b)
            if equal:
                log(rec, "equal", f, ref, a, b, scaled)
            else:
                rec["alt"][f] = scaled
                rec["changed"].append(f)
                diff.add(k)
                why = "one_missing" if left != right else ("invalid_number" if typ == "number" and (av is None or bv is None) else "different")
                log(rec, why, f, ref, a, b, scaled)
    for k in audit['extra_ids']:
        log(dict(id=k, line=None, other_line=otheridx[k][0][0]), "not_in_primary")
    audit["comparison_counts"] = dict(Counter(t["reason"] for t in comparisons))
    audit["agreement"] = spans
    audit["conflict_ids"] = sorted(diff)
    audit["missing_by_append"] = {c: sum(r["other_line"] is None for r in records if not r["skip"]) for c in add}
    if diff and authority == "review":
        audit["only_value_disputes"] = not issues
        issues.append(f"{len(diff)} 个键的来源值不一致，无授权优先值。需确认 " + ", ".join(sorted(diff)[:8]))
    return result


ENDPOINT = "name method x y unit xunit xlabel ylabel group order include pair subject aggregate bounds where design limitations title alpha sensitivity pairwise invalid strata unique_by observed_only diagnose".split()
OPTIONS = READ + ENDPOINT + " source key row_id duplicates population mirror inventory confirm analyses family missing missing_basis fields columns files row_unit".split()
ASSOC = {"pearson", "spearman", "linear"}
GROUPS = {"welch", "paired", "anova", "welch_anova"}


def endpoints(p):
    keys(p, OPTIONS, "plan")
    for f in ("input", "source"):
        need(text(p.get(f)), f"{f} is required")
    need(type(p.get("row_id", False)) == bool and not ("key" in p and p.get("row_id")), "choose key or row_id:true")
    if "analyses" not in p:
        items = [{k: v for k, v in p.items() if k in ENDPOINT}]
    else:
        items = p["analyses"]
        need(isinstance(items, list) and items, "analyses should be a nonempty list")
        need(not (set(p) & (set(ENDPOINT) - {"design", "limitations"})), "place endpoint fields inside analyses")
    result = []
    for i, a in enumerate(items):
        keys(a, ENDPOINT, "analysis")
        a = dict(a)
        a.setdefault("name", "main" if i == 0 else f"analysis{i + 1}")
        name = a["name"]
        need(isinstance(name, str) and name.isascii() and name.replace("_", "").isalnum() and len(name) <= 48,
             "name must be an ASCII word")
        need(name.casefold() not in {v["name"].casefold() for v in result}, "non-unique analysis name")
        for k in ["design", "limitations"]:
            a.setdefault(k, p.get(k))
        for k in ("y", "unit", "design", "limitations"):
            need(isinstance(a.get(k), str) and text(a[k]), f"{name}: provide {k}, state uncertainty explicitly")
        method = a.setdefault("method", "describe")
        need(method in ASSOC | GROUPS | {"describe"}, "unknown method " + str(method))
        need((method in ASSOC) == bool(a.get("x")), "set x for correlation or linear regression only")
        need(not a.get("x") or a.get('xunit'), "specify xunit")
        need(method not in GROUPS or a.get("group"), f"{method} requires group")
        need((method == "paired") == bool(a.get("pair")), "pair is required and only applies to paired analysis")
        need(not (method in ASSOC and a.get("group")), "stratification needs separate analyses with where")
        if method in ("welch", "paired"):
            need(len(a.get("order", [])) == 2, "give order [first, second] for the signed difference")
        if "subject" in a or "aggregate" in a:
            need(a.get("subject") and a.get("aggregate") in ("mean", "median") and not a.get("pair") and not a.get('x'),
                 "use subject + aggregate (mean/median), or pair for matched observations")
        for k in ("include", "order"):
            if k in a:
                need(a.get("group") and isinstance(a[k], list) and a[k], f"{k} requires group and a list")
                a[k] = [text(v) for v in a[k]]
                need(all(a[k]) and len(set(a[k])) == len(a[k]), "empty or repeated group")
        if "include" in a and "order" in a:
            need(set(a["order"]) == set(a["include"]), "order and include must cover the same groups")
        need(a.get("invalid", "review") in ("review", "exclude"), "invalid must be review or exclude")
        for k in ("title", "xlabel", "ylabel", "xunit", "group", "x", "pair", "subject"):
            if k in a:
                need(isinstance(a[k], str) and text(a[k]), "need text for " + k)
        for k in ("sensitivity", "pairwise", "diagnose"):
            need(type(a.get(k, False)) == bool, f"{k} is boolean")
        need(not a.get("pairwise") or method in ("anova", "welch_anova"), "pairwise requires an omnibus method")
        if "strata" in a:
            need(method == "pearson" and isinstance(a["strata"],str) and text(a["strata"]) and a["strata"] not in {a["x"],a["y"]}, "strata is a separate grouping column for Pearson")
        for k in ("unique_by","observed_only"):
            if k in a:
                cols=columns(a[k])
                need(isinstance(cols,list) and cols and all(isinstance(v,str) and text(v) for v in cols) and len(set(cols))==len(cols),
                     k + " needs one or more distinct source fields")
                need(not (a.get("subject") or a.get("pair")), k+" requires one record per unit")
        need(a.get("diagnose",True) or not any(k in a for k in ("strata","unique_by","observed_only")), "diagnose:false conflicts with requested sensitivity checks")
        need(not a.get("sensitivity") or method in ("welch", "paired"), "leave-one-unit analysis requires welch or paired")
        alpha = a.setdefault("alpha", 0.05)
        need(type(alpha) in (float, int) and 1e-10 <= alpha < 1, "alpha must be between 1e-10 and 1 (exclusive)")
        result.append(a)
    need(p.get("family") in (None, "holm", "unadjusted"), "family should be holm or unadjusted")
    need(p.get("row_unit", "observations") in ("observations", "pairs"), "row_unit must be observations or pairs")
    if p.get("row_unit") == "pairs":
        need(result[0].get("pair"), "row_unit:pairs needs paired data")
    if sum(a["method"] != "describe" for a in result) > 1:
        need(p.get("family"), "declare family: holm for a joint family, unadjusted only with justification")
    if p.get("family") == "holm":
        need(len({a["alpha"] for a in result if a["method"] != "describe"}) <= 1, "use one alpha for the Holm family")
    return result


def flow(data, a, ledger, values, codes):
    """Report the distribution of observed outcomes at each filtering stage; never average missing codes."""
    from statistics import median
    totals = []
    rows = []
    y = a["y"]
    for r in ledger:
        raw = data['records'][r['line'] - 1]['data'][y]
        w = None if missing(raw, codes.get(y, ()), True) else dec(raw)
        rows.append((r["reason"].split(":")[0].split("|")[0], r["unit_id"], r["group"], float(w) if w is not None else None))

    def summarize(stage, items):
        observed = [v for _, _, _, v in items if v is not None]
        totals.append(dict(stage=stage, rows=len(items), valid_y=len(observed),
                           units=len({u for _, u, _, v in items if u.strip()}), groups=dict(Counter(g for _, _, g, _ in items)),
                           mean_y=fsum(observed) / len(observed) if observed else None,
                           median_y=median(observed) if observed else None))
    summarize("input", rows)
    for name, reasons in [("keys", {"duplicate", "unresolved_key"}), ("filter", {"filter"}), ("group", {"other_group"}),
                          ("measured", {"invalid", "missing", "bounds"}), ("eligible", {"incomplete_pair", "duplicate_pair", "unit_multiple_groups"})]:
        rows = [item for item in rows if item[0] not in reasons]
        summarize(name, rows)
    need(len(rows) == sum(r["included"] for r in ledger), "accounting of exclusions differs")
    if a.get("subject"):
        summarize("unit", [(None, v["unit_id"], v["group"], v["y"]) for v in values])
    return totals


def cohort(data, a, codes):
    """For each endpoint, track logical rows -> eligible readings -> independent units."""
    from statistics import median
    names = data['columns']
    y = a["y"]
    x = a.get("x")
    group = a.get("group")
    pair = a.get("pair")
    subject = a.get("subject")
    used = [k for k in (x, y, group, pair, subject) if k]
    checkcols(used, names, "analysis")
    where = a.get("where", {})
    keys(where, names, "where")
    filters = {}
    for k, v in where.items():
        need(isinstance(v, list) and v and all(text(t) for t in v), f"where.{k} needs a nonempty array")
        numeric = all(type(t) in (int, float) and dec(t) is not None for t in v)
        need(numeric or all(isinstance(t, str) for t in v), f"where.{k}: use either all numbers or all text codes")
        convert = dec if numeric else text
        filters[k] = (numeric, convert, {convert(t) for t in v})
    bounds = a.get("bounds", {})
    keys(bounds, [v for v in (x, y) if v], "bounds")
    for k, b in bounds.items():
        need(isinstance(b, list) and len(b) == 2 and all(v is None or dec(v) is not None for v in b)
             and (None in b or dec(b[0]) <= dec(b[1])), f"{k}: use inclusive [min,max] or null for open ends")
    audit = []
    keep = []
    assigned = defaultdict(set)
    for rec in data["records"]:
        r = rec["data"]
        reasons = []
        if rec["skip"]:
            reasons.append(rec["skip"])
        if not reasons:
            for col, (numeric, convert, allowed) in filters.items():
                if missing(r[col], codes.get(col, ()), numeric or col in (x, y)) or convert(r[col]) not in allowed:
                    reasons.append("filter:" + col)
        g = text(r[group]) if group else "all"
        if group and not reasons:
            if missing(r[group], codes.get(group, ())):
                reasons.append("missing:" + group)
            elif a.get("include") and g not in a["include"]:
                reasons.append("other_group")
        sid = ("" if r[pair or subject] is None else str(r[pair or subject])) if pair or subject else rec["id"]
        if (pair or subject) and not reasons and missing(r[pair or subject], codes.get(pair or subject, ())):
            reasons.append("missing:" + (pair or subject))
        if subject and not reasons:
            assigned[sid].add(g)
        row = dict(line=rec["line"], id=rec["id"], unit_id=sid, group=g, x=None, y=None,
                   y_raw=r[y], x_raw=r[x] if x else None, source_line=rec["other_line"], conflict="|".join(rec["changed"]), reason="", included=0)
        if not reasons:
            for k, role in ((y, "y"), (x, "x")):
                if k is None:
                    continue
                val = r[k]
                d = dec(val)
                if missing(val, codes.get(k, ()), True):
                    reasons.append("missing:" + k)
                elif d is None:
                    reasons.append("invalid:" + k)
                else:
                    lo, hi = bounds.get(k, (None, None))
                    if (lo is not None and d < dec(lo)) or (hi is not None and d > dec(hi)):
                        reasons.append("bounds:" + k)
                    row[role] = float(d)
        row["reason"] = "|".join(reasons)
        audit.append(row)
        if not reasons:
            keep.append(row)
    order = a.get("order") or a.get("include") or sorted({r["group"] for r in keep})
    unexpected = set(r["group"] for r in keep) - set(order)
    need(not unexpected, f"groups missing from order: {unexpected}; use include to select a subset")
    clusters = defaultdict(list)
    for row in keep:
        clusters[row["unit_id"]].append(row)
    values = []
    partial = []
    for sid, obs in sorted(clusters.items()):
        gs = Counter(r["group"] for r in obs)
        if pair:
            if max(gs.values()) > 1:
                partial.append("多条记录对应相同配对同一侧 " + sid)
                for r in obs:
                    r["reason"] = "duplicate_pair"
                continue
            if set(gs) != set(order):
                for r in obs:
                    r["reason"] = "incomplete_pair"
                continue
        if subject and len(assigned[sid]) > 1:
            partial.append("同一个独立单元分属多组 " + sid)
            for r in obs:
                r["reason"] = "unit_multiple_groups"
            continue
        if subject:
            v = [r["y"] for r in obs]
            z = median(v) if a["aggregate"] == "median" else fsum(v) / len(v)
            values.append(dict(id=sid, group=obs[0]["group"], unit_id=sid, x=None, y=z, lines=[r["line"] for r in obs]))
        else:
            values.extend(dict(id=r['id'], group=r["group"], unit_id=sid, x=r['x'], y=r['y'], lines=[r["line"]]) for r in obs)
        for r in obs:
            r["included"] = 1
    for uid, group_set in assigned.items():
        if len(group_set) > 1 and uid not in clusters:
            partial.append("跨组单元未进入估计 " + uid)
    invalid = [r["id"] for r in audit if any(k.startswith("invalid:") for k in r["reason"].split("|"))]
    if invalid and a.get("invalid", "review") == "review":
        partial.append(f"发现 {len(invalid)} 个无法解析的测量，请核实编码或按字典声明排除。如 " + ", ".join(invalid[:5]))
    counts = Counter(r['reason'] for r in audit if r['reason'])
    blanks = {k: sum(missing(data["records"][r["line"] - 1]["data"][k], codes.get(k, ()), k in (x, y)) for r in audit if r["included"]) for k in names}
    for k in set(names) - set(data["sources"]["primary"]["columns"]):
        if any(r["included"] and r["source_line"] is None for r in audit):
            blanks[k] = None
    return dict(ledger=audit, values=values, order=order, issues=partial, exclusions=dict(counts), blanks=blanks,
                flow=flow(data, a, audit, values, codes),
                raw_n=len(audit), included_rows=sum(r["included"] for r in audit), unit_count=len({r['unit_id'] for r in values}))
