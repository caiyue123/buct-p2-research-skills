"""Reconcile actual files with the source, not just totals printed by the renderer."""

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
    x = Fraction(tr["source_number"])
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
    need(not any(Fraction(k) == x for k in rule.get("codes", {}).get(u, {})), where + " sentinel leaked")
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
        linked += 1
        need(
            expected_lines[key] == line and link["output_value"] == final[line][k],
            where + " wrong target",
        )
        r = actual_rows[key]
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
        need(
            responsible[j] == (f["source"], int(f["source_row"])) and f["reason"].strip(),
            "review origin or reason",
        )
        need("|".join(dict.fromkeys(issues[j])) == f["issues"], "review reasons")
    report = (dest / paths["report"]).read_text("utf8")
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
        independently_parsed_simple_numbers=direct,
        other_numeric_forms_for_spot_checks=numeric - direct,
    )
