"""Evaluate per-cell rules, then compare whole groups. Record observations separately from edits."""

import re
from collections import defaultdict
from fractions import Fraction

from cells import OPS, decimal, frac, measure, metadata, need, only, present


def emit(item, field, codes, flag, basis, trace=None):
    event = item["events"].setdefault(field, dict(codes=[], basis=basis, trace={}, review=False))
    if trace:
        event["trace"].update(trace)
    if codes != ["unchanged"] and "unchanged" in event["codes"]:
        event["codes"].remove("unchanged")
    for code in codes:
        if code not in event["codes"]:
            event["codes"].append(code)
        if flag and code not in ("normalize", "convert", "unchanged", "rounded", "decode_storage","category"):
            item["issues"].append([field, code])
    event["review"] |= flag


def resolve(r, row):
    if not r.get("by"):
        return r
    chosen = r["rules"].get(row[r["by"]])
    return {**r, **chosen} if chosen is not None else None


def amount(item, column, shown=False):
    """Exact canonical value, before output rounding; never reparse through float."""
    raw = item["out"][column]
    if not raw or shown:
        return frac(raw)
    return frac(item["events"][column]["trace"].get("unrounded", raw))


def block_value(item, column, values, shown):
    v = item["out"][column]
    return amount(item, column, shown) if column in values and v else v


def row_rules(p, layout, s, names, line, raw):
    columns, keys, values, fields, _ = layout
    source = {k: raw[names[k]] for k in columns}
    orig = source.copy() if p.get("split") else source
    pieces = {}
    for name, spec in p.get("split", {}).items():
        text = raw[name].strip()
        parts = spec.get("literals", {}).get(text)
        why = "split_literal"
        if parts is None:
            pattern = re.compile(spec["pattern"])
            found = pattern.fullmatch(text)
            parts = found.groupdict("") if found else dict.fromkeys(pattern.groupindex, "")
            why = "split" if found else "unparsed"
        for field, component in parts.items():
            orig[field] = component
            pieces[field] = (why, spec["basis"])
    out = {}
    record = dict(
        source=s["path"], line=line, names=names, raw=source, out=out, events={}, issues=[], checks=[]
    )
    if hasattr(raw,"loc"):
        record.update(pointers=raw.loc,raw_types=raw.kinds)
    for k in columns:
        if k in values:
            continue
        r = fields.get(k, {})
        if k in pieces and pieces[k][0] == "unparsed":
            v, reason, flag = "", "unparsed", True
        else:
            v, reason, flag = metadata(orig[k], r)
        out[k] = v
        emit(record, k, [reason], flag, r.get("basis", p["basis"]))
        if record.get("raw_types",{}).get(names[k])=="null":
            need(not v, "JSON null cannot be imputed: "+k)
            emit(record,k,["json_null"],False,r.get("basis",p["basis"]))
    # All unit rules read the same immutable snapshot. Do not convert a shared unit twice.
    before = out.copy()
    unit_updates = {}
    for k, base in values.items():
        rule = resolve(base, before)
        if rule is None:
            out[k] = ""
            emit(
                record,
                k,
                ["unknown_metric"],
                True,
                base.get("basis", p["basis"]),
                {"metric": before[base["by"]]},
            )
            continue
        r = {**p.get("format", {}), **rule}
        if "role_by" in r:
            select, mapping = next(iter(r["role_by"].items()))
            r["role"] = mapping.get(before[select], r.get("role", "value"))
        u = r.get("unit")
        value, label, codes, review, trail = measure(
            orig[k], r, before.get(u, ""), fields.get(u, {}), before,
            json_null=record.get("raw_types",{}).get(names[k])=="null"
        )
        if r.get("role_by"):
            trail["stat_role"] = r["role"]
        if k in pieces and pieces[k][0] == "unparsed":
            value, codes, review = (
                "",
                ["unparsed"] + (["unknown_unit"] if "unknown_unit" in codes else []),
                True,
            )
        if u:
            trail.update(unit_field=u, raw_unit=orig[u])
            need(
                u not in unit_updates or unit_updates[u] == label,
                f"{s['path']}:{line} conflicting shared unit labels in {u}; review blank_unit/units",
            )
            unit_updates[u] = label
        if r.get("by"):
            trail["metric"] = before[r["by"]]
        out[k] = value
        emit(record, k, codes, review, r.get("basis", p["basis"]), trail)
        if record.get("raw_types",{}).get(names[k])=="null":
            need(not value, "JSON null cannot be imputed: "+k)
            emit(record,k,["json_null"],False,r.get("basis",p["basis"]))
    for u, value in unit_updates.items():
        if value != out[u]:
            bad = any(
                e["trace"].get("unit_field") == u and "unknown_unit" in e["codes"]
                for e in record["events"].values()
            )
            emit(record, u, ["unit_label" if value else "unit_unresolved"], bad, p["basis"])
        out[u] = value
    for field, (why, basis) in pieces.items():
        emit(record, field, [why], why == "unparsed", basis, {"component": orig[field]})
        record["events"][field]["basis"] += " / " + basis
    for n, check in enumerate(p.get("checks", [])):
        a, b = check["left"], check["right"]
        rounded = check.get("use_display", False)
        if not all(
            (bool(out[k]) and amount(record, k, rounded) == frac(v))
            if k in values and v != "" else out[k] == v
            for k, v in check.get("when", {}).items()
        ):
            record["checks"].append("not_applicable")
        elif not out[a] or not out[b]:
            record["checks"].append("missing")
        else:
            limit = amount(record, b, rounded) * frac(check.get("scale", 1)) + frac(check.get("offset", 0))
            hit = OPS[check["op"]](amount(record, a, rounded), limit)
            record["checks"].append("flag" if hit else "pass")
            if hit:
                try:
                    shown = present(limit, {})
                except ValueError:
                    shown = str(limit)
                emit(
                    record, a, ["cross_limit:" + str(n)], True, check["basis"], {"limit" + str(n): shown}
                )
                if a != b and frac(check.get("scale", 1)) == -1:
                    emit(record, b, ["sum_check:" + str(n)], False, check["basis"])
                    record["events"][b]["review"] = True
                for k in {a, b}:
                    if check["basis"] not in record["events"][k]["basis"]:
                        record["events"][k]["basis"] += " / " + check["basis"]
    record["key"] = [
        record["events"][k]["trace"].get("unrounded", out[k])
        if k in values and not p.get("compare_rounded") else out[k] for k in keys
    ]
    missing_key = [
        k
        for k in keys
        if not out[k].strip()
        or any(x.startswith("invalid") or x == "unrecognized" for x in record["events"][k]["codes"])
    ]
    record["valid_key"] = not missing_key
    if not record["valid_key"]:
        record["invalid_key_fields"] = missing_key
        for k in missing_key:
            emit(record, k, ["key_incomplete"], False, p["basis"])
            record["events"][k]["review"] = True
        record["issues"].append(["key", "incomplete"])
    return record


def signature(rec, compare, values, blank_equal, compare_rounded=False, blank_by_reason=False):
    for k in compare:
        v = rec["out"][k]
        ev = rec["events"][k]
        if not v and not blank_equal:
            registered = [x for x in ev["codes"] if x.startswith("missing:")]
            # A structural absence is not a physical reading. A spelling or unit belonging to
            # the adjacent value cannot distinguish two such absences when the work order
            # explicitly compares their meanings. Invalid or unexpected values stay separate.
            if blank_by_reason and "not_applicable" in ev["codes"] and not ev["review"]:
                yield ("structural_blank",)
                continue
            if blank_by_reason and registered and not ev["review"]:
                yield ("declared_blank", *registered)
                continue
            # Incomplete evidence is not proof that two empty cells denote the same observation.
            yield (
                tuple(ev["codes"]),
                rec["raw"][k] if ev["review"] else "",
                ev["trace"].get("raw_unit", ""),
            )
        elif k in values and v:
            # Display precision never establishes equivalence unless the work order says so.
            exact = ev["trace"].get("unrounded")
            yield Fraction(exact) if exact and not compare_rounded else decimal(v)
        else:
            yield v


def check_near(p, kept, values, header):
    if "near" not in p:
        return []
    spec = p["near"]
    only(spec, ["field", "within", "distance", "basis", "use_display"], "near")
    need(type(spec.get("use_display", False)) is bool, "near.use_display must be boolean")
    k = spec["field"]
    blocks = spec["within"]
    need(
        k in values and isinstance(blocks, list) and blocks and k not in blocks and set(blocks) <= set(header) and spec.get("basis"),
        "near needs field, within and basis",
    )
    for over in values[k].get("rules", {}).values() or [{}]:
        r = {**values[k], **over}
        need(
            all(not r.get(f) or r[f] in blocks for f in ("unit", "by")),
            "near must block on metric and unit",
        )
    distance = frac(spec["distance"])
    need(distance >= 0, "negative tolerance")
    grouped = defaultdict(list)
    pairs = []
    for idx, rec in enumerate(kept):
        shown = spec.get("use_display", False)
        block = tuple(block_value(rec, c, values, shown) for c in blocks)
        if any(x == "" for x in block) or not rec["out"][k] or rec["events"][k]["review"] or not rec["valid_key"]:
            continue
        grouped[block].append((amount(rec, k, shown), idx))
    for items in grouped.values():
        items.sort()
        start = 0
        for j, (v, b) in enumerate(items):
            while v - items[start][0] > distance:
                start += 1
            for a in range(start, j):
                prev, i = items[a]
                need(len(pairs) < 10000, "more than 10000 near candidates; use a narrower block")
                pairs.append(
                    dict(field=k, outputs=[i + 1, b + 1], gap=str(v - prev), basis=spec["basis"])
                )
                for left, right in ((i, b), (b, i)):
                    emit(kept[left], k, ["near:" + str(right + 1)], True, spec["basis"])
    return pairs


def execute(p, layout):
    header, keys, values, _, tables = layout
    all_rows = []
    blocks = defaultdict(list)
    for s, names, rows in tables:
        for line, raw in rows:
            rec = row_rules(p, layout, s, names, line, raw)
            rec["decision"] = "keep"
            rec["index"] = len(all_rows)
            all_rows.append(rec)
            if keys and rec["valid_key"]:
                blocks[
                    tuple(block_value(rec, k, values, p.get("compare_rounded", False)) for k in keys)
                ].append(rec)
    groups = []
    compare = list(dict.fromkeys([*(p.get("compare") or header), *keys]))
    for part in blocks.values():
        if len(part) < 2:
            continue
        key = part[0]["key"]
        signatures = [
            tuple(
                signature(
                    x, compare, values, p.get("blank_equal", False), p.get("compare_rounded", False),
                    p.get("blank_by_reason", False)
                )
            )
            for x in part
        ]
        diff = [c for i, c in enumerate(compare) if len({v[i] for v in signatures}) > 1]
        decision = "conflict" if diff else ("merge" if p.get("merge") else "duplicate")
        groups.append(
            dict(key=list(key), decision=decision, differences=diff, members=[x["index"] for x in part])
        )
        for i, rec in enumerate(part):
            if decision == "merge":
                if i:
                    rec["decision"] = "merge"
                    rec["into"] = part[0]["index"]
            else:
                rec["decision"] = decision
                rec["issues"].append(["key", decision])
                rec["disagree"] = diff
                for k in diff:
                    emit(rec, k, ["conflict"], False, p["basis"])
                    rec["events"][k]["review"] = True
    kept = []
    for r in all_rows:
        if "into" in r:
            r["out_idx"] = all_rows[r["into"]]["out_idx"]
        else:
            r["out_idx"] = len(kept)
            kept.append(r)
    pairs = check_near(p, kept, values, header)
    for r in all_rows:
        kept[r["out_idx"]].setdefault("from_rows", []).append(r["index"])
    return all_rows, kept, groups, pairs


def probe(p, rows, kept, values):
    """Hand-check both value AND action. References use the physical start line including header."""
    lookup = {(r["source"], r["line"]): r for r in rows}
    passed = []
    for n, test in enumerate(p.get("probes", [])):
        only(
            test,
            "source row field value review reason unit basis decision raw row_digest".split(),
            "probe",
        )
        ref = (test.get("source", p["sources"][0]["path"]), test["row"])
        need(ref in lookup, f"probe {n}: source row {ref} not found")
        r = lookup[ref]
        k = test["field"]
        where = f"probe {n} {ref} {k}"
        need(
            k in r["out"] and test.get("basis") and "value" in test,
            where + ": supply field, expected value and basis",
        )
        if "raw" in test:
            need(r["raw"][k] == test["raw"], where + ": source cell changed")
        expected = test["value"]
        actual = kept[r["out_idx"]]["out"][k]
        equal = actual == expected
        if k in values and actual and expected != "":
            equal = decimal(actual) == decimal(expected)
        need(equal, where + ": value mismatch, got " + repr(actual))
        if "review" in test:
            held = any(rows[j]["issues"] for j in kept[r["out_idx"]]["from_rows"])
            need(held is test["review"], where + ": wrong retained-row review action")
        if "reason" in test:
            need(test["reason"] in r["events"][k]["codes"], where + ": field reason mismatch")
        if "decision" in test:
            need(r["decision"] == test["decision"], where + ": wrong duplicate decision")
        if "unit" in test:
            u = r["events"][k]["trace"]["unit_field"]
            need(kept[r["out_idx"]]["out"][u] == test["unit"], where + ": wrong unit")
        passed.append(
            dict(
                source=ref[0],
                row=ref[1],
                field=k,
                basis=test["basis"],
                checks=sorted(set(test) - {"source", "row", "field", "basis"}),
            )
        )
    return passed
