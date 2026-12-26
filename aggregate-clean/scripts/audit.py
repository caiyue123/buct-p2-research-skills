"""Reconcile actual files with the source, not just totals printed by the renderer."""

import json
import re
from collections import Counter, defaultdict
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction

from cells import need
from files import read_json, read_table, table_stream


def rational(text):
    parts = str(text).split("/", 1)
    return Fraction(Decimal(parts[0])) / (Fraction(Decimal(parts[1])) if len(parts) > 1 else 1)


def revalue(ev, rule, actual, where):
    # Independent arithmetic: undo the transform where no rounding was requested.
    tr = ev["trace"]
    if not actual:
        return
    need("source_number" in tr and "code" not in tr, where + " no source quantity")
    u = tr["source_unit"]
    cfg = rule.get("units", {}).get(u, 1)
    opt = cfg if isinstance(cfg, dict) else dict(scale=cfg)
    a, b, c = [rational(opt.get(k, n)) for k, n in [("pre", 0), ("scale", 1), ("offset", 0)]]
    if rule.get("role", "value") != "value":
        a, b, c = 0, abs(b), 0
        if rule["role"] == "variance":
            b **= 2
    original = Fraction(tr["source_number"])
    x = original
    if "storage" in rule:
        s = rule["storage"]
        if isinstance(s,dict) and "by" in s:
            s=s["rules"][tr["storage_code"]]
        op=s if isinstance(s,dict) else {"scale":s}
        d,e,f = [rational(op.get(k,n)) for k,n in (("pre",0),("scale",1),("offset",0))]
        x=rational(tr["decoded"])
        need((x-f)/e-d==original,where+" storage inverse")
    y = Fraction(actual)
    if "places" in rule:
        v = x * b + a * b + c
        with localcontext() as ctx:
            ctx.prec = max(100, 4 * (len(str(v.numerator)) + len(str(v.denominator))) + 80)
            d = Decimal(v.numerator) / Decimal(v.denominator)
            mode = {"half_even": ROUND_HALF_EVEN, "half_up": ROUND_HALF_UP}[rule["rounding"]]
            need(
                d.quantize(Decimal(1).scaleb(-rule["places"]), rounding=mode) == Decimal(actual),
                where + " rounding",
            )
    else:
        need((y - c) / b - a == x, where + " inverse unit check")
    need(not any(rational(k) == original for k in rule.get("codes", {}).get(u, {})), where + " sentinel leaked")
    need(not rule.get("integer") or y.denominator == 1, where + " fractional count")
    need(rule.get("role", "value") == "value" or x >= 0, where + " negative spread")
    return x * b + a * b + c


def reconcile(dest, p, layout, data, paths, snapshot=None):
    header, keys, nums, _, sources = layout
    rows, kept, groups, pairs = data
    cols, main = read_table(dest / paths["table"])
    need(cols == header and len(main) == len(kept), "table shape/order differs")
    final = dict(main)
    stats = read_json(dest / paths["summary"])
    _, flags = read_table(dest / paths["review"])
    links = table_stream(dest / paths["lineage"])
    next(links)
    sources_in = {}
    for spec, names, _ in sources:
        file = spec["path"]
        fields, records = read_table((snapshot or dest / "input") / file, spec)
        need(set(fields) == set(names.values()), "source header coverage " + file)
        need(len(records) == stats["sources"][file]["input"], "source count " + file)
        for i, d in records:
            sources_in[file, i] = d
    need(len(sources_in) == stats["input_rows"] == len(main) + stats["merged"], "row balance")
    # One bit per destination column avoids retaining a second copy of every lineage row.
    bits = {k: 1 << i for i, k in enumerate(cols)}
    seen = defaultdict(int)
    linked = 0
    expected_lines = {}
    responsible = {}
    need_review = set()
    issues = defaultdict(list)
    for r in rows:
        ref = (r["source"], r["line"])
        out_line = main[r["out_idx"]][0]
        expected_lines[ref] = out_line
        if r["decision"] != "merge":
            responsible[out_line] = ref
        if r["issues"]:
            need_review.add(out_line)
            issues[out_line].extend(k + ":" + c for k, c in r["issues"])
    need(
        set(expected_lines) == set(sources_in) and set(responsible) == set(final),
        "missing source or destination",
    )
    actual_rows = {(r["source"], r["line"]): r for r in rows}
    numeric = direct = 0
    rounded_zero = Counter()
    metric_ledger = defaultdict(Counter)
    inactive = Counter()
    touched = Counter()
    original_empty = Counter()
    to_review = defaultdict(set)
    for _, link in links:
        file = link["source"]
        row = int(link["source_row"])
        key = (file, row)
        src = link["field"]
        k = link["output_field"]
        line = int(link["output_row"])
        where = f"{file}:{row}:{src}"
        need(
            k in bits
            and not seen[key] & bits[k]
            and key in sources_in
            and sources_in[key].get(src) == link["raw"],
            where + " raw or duplicate",
        )
        seen[key] |= bits[k]
        if hasattr(sources_in[key],"loc"):
            need(link["source_pointer"]==sources_in[key].loc[src] and link["raw_type"]==sources_in[key].kinds[src],where+" JSON pointer or source type")
            obj=json.loads(link["raw_json"],parse_float=Decimal)
            if link["raw_type"]=="number":
                need(link["raw_json"]==link["raw"] and type(obj) in (Decimal,int),where+" numeric text")
            elif link["raw_type"]=="null":
                need(obj is None and not link["raw"],where+" native null")
            elif link["raw_type"]=="boolean":
                need(type(obj) is bool and str(obj).lower()==link["raw"],where+" boolean")
            else:
                need(type(obj) is str and obj==link["raw"],where+" string")
        linked += 1
        need(
            expected_lines[key] == line and link["output_value"] == final[line][k],
            where + " wrong target",
        )
        r = actual_rows[key]
        event = r["events"][k]
        need(link["basis"] == event["basis"] and link["rule"] == "|".join(event["codes"])
             and link["review"] == ("yes" if event["review"] else "no"), where+" decision evidence")
        for attr, expected in event["trace"].items():
            if attr in link:
                need(link[attr] == str(expected), where+" incorrect evidence "+attr)
        original_empty[k] += not link["raw"]
        touched[k] += link["raw"] != link["normalized"]
        if link["review"] == "yes":
            to_review[k].add(line)
        stays = link["action"] != "merge"
        if stays and any(c in event["codes"] for c in ("not_applicable","unexpected_value")):
            need(not link["output_value"], where+" inactive value retained")
            inactive[k] += 1
        if k in nums:
            agg = metric_ledger[k, link["metric"], link["target_unit"], link.get("stat_role") or "value"]
            agg["source_rows"] += 1
            agg["source_blank"] += not link["normalized"]
            agg["source_review"] += link["review"] == "yes"
            for tag, name in [("decode_storage","decoded"),("convert","converted"),("invalid_qc","invalid_qc"),("out_of_range","out_of_range")]:
                agg["source_"+name] += tag in event["codes"]
            if stays:
                agg["retained"] += 1
                agg["blank"] += not link["output_value"]
                if link["output_value"] and Fraction(link["output_value"]) == 0:
                    agg["zero"] += 1
                    agg["rounded_to_zero" if link.get("unrounded") else "exact_zero"] += 1
        need(
            r["names"][k] == src
            and link["action"] == r["decision"]
            and r["out"][k] == link["normalized"],
            where + " field or decision",
        )
        if r["decision"] != "merge":
            need(final[line][k] == r["out"][k], where + " readback")
        elif k in (p.get("compare") or header) or k in keys:
            pre, post = link["normalized"], link["output_value"]
            need(
                pre == post or k in nums and pre and post and Decimal(pre) == Decimal(post),
                where + " wrongful merge",
            )
        if k in nums and link["normalized"]:
            base = nums[k]
            rule = {**base, **base.get("rules", {}).get(r["out"].get(base.get("by")), {})}
            for sel, roles in rule.get("role_by", {}).items():
                rule["role"] = roles.get(r["out"][sel], rule.get("role", "value"))
            store=rule.get("storage",{})
            if isinstance(store,dict) and "by" in store:
                need(link["storage_code"]==r["out"][store["by"]],where+" storage code differs")
            ev = r["events"][k]
            exact = revalue(ev, rule, link["normalized"], where)
            written = Fraction(link["normalized"])
            need(
                link.get("unrounded", "") == (str(exact) if exact != written else ""),
                where + " exact value",
            )
            if r["decision"] != "merge":
                if exact and not written:
                    rounded_zero[k] += 1
            elif (k in (p.get("compare") or header) or k in keys) and not p.get("compare_rounded"):
                first = actual_rows[responsible[line]]["events"][k]["trace"]
                need(
                    exact == Fraction(first.get("unrounded", final[line][k])),
                    where + " merge hides rounding",
                )
            numeric += 1
            raw = (link["component"] if src in p.get("split", {}) else link["raw"]).strip()
            # Cross-check source parse independently for simple tokens. Complex forms need probes.
            if "level" not in ev["trace"] and re.fullmatch(
                r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", raw
            ):
                need(Decimal(raw) == Decimal(link["source_number"]), where + " source number differs")
                direct += 1
            if rule.get("unit"):
                need(final[line][rule["unit"]] == rule["target"], where + " wrong target unit")
    need(
        linked == len(sources_in) * len(cols)
        and all(seen[ref] == (1 << len(cols)) - 1 for ref in sources_in),
        "source field without a destination",
    )
    need(len(flags) == len(need_review) == stats["review_rows"], "review count")
    need({int(f["output_row"]) for _, f in flags} == need_review, "wrong review rows")
    expected_categories = defaultdict(set)
    for r in rows:
        dest_line = expected_lines[(r["source"], r["line"])]
        for _, issue in r["issues"]:
            reason = issue.partition(":")[0]
            expected_categories["unknown_unit" if reason == "unit_unresolved" else reason].add(dest_line)
    actual_categories = stats["review_categories"]
    need(
        actual_categories == {k: sorted(v) for k, v in expected_categories.items()}
        and {line for group in actual_categories.values() for line in group} == need_review,
        "review reason coverage",
    )
    for _, f in flags:
        j = int(f["output_row"])
        ref = responsible[j]
        orig = actual_rows[ref]
        need(json.loads(f["clean_record"]) == final[j] and json.loads(f["raw_record"]) == sources_in[ref], "review snapshot mismatch")
        need(json.loads(f["origins"]) == [[rows[i]["source"],rows[i]["line"]] for i in orig["from_rows"]], "review sources mismatch")
        expected_values={k:rational(orig["events"][k]["trace"].get("unrounded",orig["out"][k])) for k in nums if orig["out"][k]}
        need({k:rational(v) for k,v in json.loads(f["exact_values"]).items()}==expected_values, "review exact value differs")
        need(
            responsible[j] == (f["source"], int(f["source_row"])) and f["reason"].strip(),
            "review origin or reason",
        )
        need("|".join(dict.fromkeys(issues[j])) == f["issues"], "review reasons")
    report = (dest / paths["report"]).read_text("utf8")
    dimensions = ("field","metric","unit","role")
    need(len(stats["metrics"]) == len(metric_ledger), "metric coverage")
    for j, g in enumerate(stats["metrics"]):
        key = tuple(g[c] for c in dimensions)
        need(key in metric_ledger, "missing metric " + str(key))
        m = metric_ledger.pop(key)
        names = "source_rows source_decoded source_converted source_invalid_qc source_out_of_range source_review source_blank retained blank exact_zero".split()
        need(all(g[c] == m[c] for c in names+["zero","rounded_to_zero"]), "metric counts " + str(key))
        if j < 80:
            label = " / ".join(str(g[c] or "—").replace("|","&#124;").replace("\n"," ").replace("\r"," ").replace("<","&lt;")
                               for c in ("field","metric","role","unit"))
            need("|"+label+"|"+"|".join(str(m[c]) for c in names)+"|" in report, "displayed metric counts "+str(key))
    need(
        f"状态 {stats['status']}。" in report
        and f"输出 {len(main)} 行" in report
        and f"复核 {len(flags)} 行" in report,
        "report counts",
    )
    heading = "|字段|源空串|规范变更|空白|空白率|真实零|字段待核|空因|"
    report_lines = report.splitlines()
    need(report_lines.count(heading) == 1, "missing or duplicate Markdown field table")
    start = report_lines.index(heading) + 2
    visible = report_lines[start : start + len(cols)]
    need(
        len(visible) == len(cols) and not report_lines[start + len(cols)].startswith("|"),
        "Markdown field count",
    )
    for i, k in enumerate(cols):
        m = stats["fields"][k]
        blanks = sum(d[k] == "" for _, d in main)
        zeros = sum(bool(d[k]) and not Decimal(d[k]) for _, d in main) if k in nums else 0
        need(
            m["blank"]
            == sum(m["blank_reasons"].values())
            == sum(m["after_merge_reasons"].values())
            == blanks
            and sum(m["before_merge_reasons"].values()) == sum(not r["out"][k] for r in rows)
            and zeros == m["zero"]
            and rounded_zero[k] == m["rounded_to_zero"]
            and m["exact_zero"] == zeros - rounded_zero[k]
            and m["denominator"] == len(main),
            k + " blank, zero or denominator",
        )
        need(m["blank_rate"] == (blanks / len(main) if main else None), k + " blank rate")
        eligible = len(main) - inactive[k]
        missed = blanks - inactive[k]
        need(m["applicable"] == eligible and m["applicable_blank"] == missed
             and m["applicable_blank_rate"] == (missed / eligible if eligible else None), k+" applicable rate")
        need(m["input_blank"] == original_empty[k] and m["review"] == len(to_review[k])
             and m["changed_before_merge"] == touched[k], k+" input or review totals")
        name = k.replace("|", "&#124;").replace("\n", " ").replace("\r", " ").replace("<", "&lt;")
        cells = visible[i].strip("|").split("|")
        pct = f"{blanks / len(main):.2%}" if main else "无分母"
        need(
            cells[:7]
            == [
                name,
                str(m["input_blank"]),
                str(m["changed_before_merge"]),
                str(blanks),
                pct,
                str(zeros - rounded_zero[k]),
                str(m["review"]),
            ],
            k + " displayed field counts differ from files",
        )
    return dict(
        source_cells=sum(len(d) for d in sources_in.values()),
        mapped_cells=linked,
        retained_rows=len(main),
        review_rows=len(flags),
        inverse_unit_checks=numeric,
        metric_groups_checked=len(stats["metrics"]),
        independently_parsed_simple_numbers=direct,
        other_numeric_forms_for_spot_checks=numeric - direct,
    )
