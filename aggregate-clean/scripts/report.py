"""Write cell lineage, per-retained-row decisions and field-level quality counts."""

import json
from collections import Counter, defaultdict
from fractions import Fraction

from cells import decimal, frac, need, present
from contract import state
from files import read_table, write_json, write_table

LINK = [
    "source",
    "source_row",
    "field",
    "raw",
    "output_row",
    "output_field",
    "output_value",
    "normalized",
    "action",
    "rule",
    "review",
    "basis",
    "metric",
    "raw_unit",
    "source_unit",
    "target_unit",
    "source_number",
    "pre",
    "scale",
    "offset",
    "component",
]
REVIEW = ["source", "source_row", "output_row", "reason", "issues","key","raw_record","clean_record","exact_values","origins"]
WHY = dict(
    unparsed="复合单元格不符合指定结构，需对照原件",
    blank="字段空缺",
    invalid_date="日期无效或歧义",
    invalid_id="编号位宽或字符非法",
    invalid_hour="非有效整点",
    invalid_pattern="格式不符合字典",
    unrecognized="字典未收录的代码",
    incomplete="主键不完整或不合法，未合并",
    invalid_number="数值残损或格式无法确认",
    invalid_qc="工单规定质控失败，本格留空复核",
    unknown_storage="存储编码未定义，本格留空复核",
    out_of_range="数值越界，检查上下限",
    unknown_unit="单位未知或不适用于该指标",
    unknown_metric="指标未定义，无法确定规则",
    unit_conflict="内联单位与分列单位冲突",
    not_integer="整数栏有非整数",
    needs_rounding_rule="缺少非终止小数的取舍规则",
    precision_limit="精确结果超出支持范围",
    unexpected_value="按规则不适用的位置出现实值",
    negative_error="绝对离散量为负",
    negative_sd="负标准差",
    negative_se="负标准误",
    negative_variance="负方差",
    censored="含限值符号，保留原式，不能当作实测",
    duplicate="同键等价，未获授权归并",
    conflict="同键冲突，整组保留",
)


def printable(x):
    return str(x).replace("|", "&#124;").replace("\n", " ").replace("\r", " ").replace("<", "&lt;")


def exact_label(ratio):
    try:
        return present(Fraction(ratio), {})
    except ValueError:
        return ratio


def describe(row, p, out_lines, related):
    why = []
    units = defaultdict(list)
    malformed = set()
    for col, code in row["issues"]:
        if code == "unparsed":
            src = row["names"][col]
            if src not in malformed:
                malformed.add(src)
                fields = [k for k, name in row["names"].items() if name == src]
                why.append(f"{src} 整格结构无法解析，{', '.join(fields)} 全部留空复核，原串 {row['raw'][col]!r}")
            continue
        msg = WHY.get(code, code)
        event = row["events"].get(col, {})
        trace = event.get("trace", {})
        if code == "incomplete":
            msg += "，涉及 " + "、".join(
                f"{k} 原串 {row['raw'][k]!r}" for k in row["invalid_key_fields"]
            )
        elif code == "conflict":
            msg += (
                "，键 "
                + " / ".join(row["key"])
                + "，差异字段 "
                + ", ".join(f"{k}={row['out'][k]!r}" for k in row["disagree"])
            )
            for k in row["disagree"]:
                exact = row["events"][k]["trace"].get("unrounded")
                if exact:
                    msg += f"，{k} 舍入前为 {exact_label(exact)}"
            msg += "。" + related[row["index"]]
        elif code == "out_of_range":
            unit = trace.get("target_unit", "")
            value = trace.get("tested", "")
            tag = trace.get("metric", "")
            action = "留空复核" if not row["out"][col] else "保留复核"
            msg = f"{tag} 数值越界，按目标量纲比较 {value} {trace['relation']} {trace['boundary']} {unit}，{action}".strip()
        elif code in (
            "invalid_number",
            "negative_error",
            "negative_sd",
            "negative_se",
            "negative_variance",
            "not_integer",
            "censored",
            "needs_rounding_rule",
            "precision_limit",
        ):
            if "component" in trace:
                msg += f"，分量 {trace['component']!r}"
            msg += "，本格留空复核"
            unit = trace.get("unit_field")
            if unit and row["out"].get(unit):
                msg += "，已知单位 " + row["out"][unit]
        elif code.startswith("qc:"):
            msg = "质控标记待核，" + code[3:]
        elif code == "invalid_qc":
            msg += "，" + trace["invalid_flags"]
        elif code == "unknown_storage":
            msg += "，编码 " + repr(trace["storage_code"])
        elif code.startswith("missing:"):
            msg = "缺失，" + ("意外空白" if code == "missing:blank" else code[8:])
        elif code == "unknown_unit":
            units[(trace.get("unit_field", "unit"), trace.get("raw_unit", ""))].append(col)
            continue
        elif code == "unit_unresolved":
            continue
        elif code.startswith("cross_limit:"):
            i = code.split(":")[1]
            check = p["checks"][int(i)]
            a, b = check["left"], check["right"]
            x, y = row["out"][a], row["out"][b]
            if not check.get("use_display"):
                x = exact_label(row["events"][a]["trace"].get("unrounded", x))
                y = exact_label(row["events"][b]["trace"].get("unrounded", y))
            if frac(check.get("scale", 1)) == -1:
                total = exact_label(frac(x) + frac(y))
                msg = f"合计超限，{a}+{b} = {x} + {y} = {total} {check['op']} {check.get('offset', 0)}，{check['basis']}"
            else:
                msg = f"跨列筛查触发，{a}={x} {check['op']} {trace['limit' + i]}，参照 {b}={y}，{check['basis']}"
        elif code.startswith("near:"):
            other = int(code.split(":")[1]) - 1
            msg = f"近似候选，详见主表第 {out_lines[other]} 行，仅复核"
        val = f"，原串 {row['raw'][col]!r}" if col in row["raw"] else ""
        if row.get("raw_types",{}).get(row["names"].get(col))=="null":
            val = "，原值为 JSON null"
        why.append(f"{col} {msg}{val}")
    for (u, raw), affected in units.items():
        why.append(f"{u} 单位未知或与指标不符，原串 {raw!r}，影响字段 {', '.join(affected)}")
    return " | ".join(why)


def link_row(row, k, actual, out_line):
    ev = row["events"][k]
    info = dict(
        source=row["source"],
        source_row=row["line"],
        field=row["names"][k],
        raw=row["raw"][k],
        output_row=out_line,
        output_field=k,
        output_value=actual[k],
        normalized=row["out"][k],
        action=row["decision"],
        rule="|".join(ev["codes"]),
        review="yes" if ev["review"] else "no",
        basis=ev["basis"],
    )
    for field in LINK:
        info.setdefault(field, ev["trace"].get(field, ""))
    if "unrounded" in ev["trace"]:
        info["unrounded"] = ev["trace"]["unrounded"]
    if "stat_role" in ev["trace"]:
        info["stat_role"] = ev["trace"]["stat_role"]
    for attr in ("storage_code","store_pre","store_scale","store_offset","decoded","invalid_flags"):
        if attr in ev["trace"]:
            info[attr]=ev["trace"][attr]
    if "pointers" in row:
        info["source_pointer"]=row["pointers"][row["names"][k]]
        info["raw_type"]=row["raw_types"][row["names"][k]]
        kind = info["raw_type"]
        info["raw_json"] = ("null" if kind=="null" else
            json.dumps(info["raw"],ensure_ascii=False) if kind=="string" else info["raw"])
    return info


def artifacts(p, layout, data, dest, paths):
    header, keys, values, _, _ = layout
    rows, kept, groups, pairs = data
    write_table(dest / paths["table"], header, [r["out"] for r in kept])
    head, stored = read_table(dest / paths["table"])
    need(
        header == head and [a for _, a in stored] == [r["out"] for r in kept],
        "cleaned table did not round-trip",
    )
    lines = [i for i, _ in stored]
    table = [v for _, v in stored]

    def links():
        for r in rows:
            i = r["out_idx"]
            for k in header:
                yield link_row(r, k, table[i], lines[i])

    rounded = any("unrounded" in row["events"][k]["trace"] for row in rows for k in values)
    has_roles = any("stat_role" in r["events"][k]["trace"] for r in rows for k in values)
    extra = (["unrounded"] if rounded else []) + (["stat_role"] if has_roles else [])
    if any("pointers" in r for r in rows):
        extra += ["source_pointer","raw_type","raw_json"]
    if any("storage" in rule or "invalid_if" in rule or any("storage" in sub or "invalid_if" in sub for sub in rule.get("rules",{}).values()) for rule in values.values()):
        extra += ["storage_code","store_pre","store_scale","store_offset","decoded","invalid_flags"]
    write_table(dest / paths["lineage"], LINK + extra, links())
    # Build one bounded comparison per group. Avoid quadratic output for large conflict sets.
    related = {}
    for g in groups:
        if g["decision"] != "conflict":
            continue
        samples = []
        for i in g["members"][:5]:
            item = rows[i]
            parts = []
            for k in g["differences"][:5]:
                ev = item["events"][k]
                unit = ev["trace"].get("target_unit", "")
                shown = (
                    (item["out"][k] + " " + unit).strip()
                    if item["out"][k]
                    else "空白（" + blank_label(item, k, p) + "）"
                )
                if ev["trace"].get("unrounded"):
                    shown += "（舍入前 " + exact_label(ev["trace"]["unrounded"]) + "）"
                parts.append(k + "=" + shown)
            samples.append(f"主表第 {lines[item['out_idx']]} 行 " + "、".join(parts))
        if len(g["members"]) > 5 or len(g["differences"]) > 5:
            samples.append("其余差异见 " + paths["groups"] + " 及逐格表")
        comparison = "，".join(samples)
        for i in g["members"]:
            related[i] = comparison
    flagged = []
    def compact(value):
        return json.dumps(value,ensure_ascii=False,separators=(",",":"))
    for i, r in enumerate(kept):
        sources = [rows[j] for j in r["from_rows"] if rows[j]["issues"]]
        if not sources:
            continue
        reasons = []
        issues = []
        for source in sources:
            note = describe(source, p, lines, related)
            if source is not r:
                note = f"合并来源 {source['source']} 第 {source['line']} 行，" + note
            reasons.append(note)
            issues.extend(k + ":" + code for k, code in source["issues"])
        flagged.append(
            dict(
                source=r["source"],
                source_row=r["line"],
                output_row=lines[i],
                key=compact(dict(zip(keys,r["key"]))),
                raw_record=compact({r["names"][k]:v for k,v in r["raw"].items()}),
                clean_record=compact(table[i]),
                exact_values=compact({k:exact_label(r["events"][k]["trace"].get("unrounded",r["out"][k]))
                                     for k in values if r["out"][k]}),
                origins=compact([[rows[j]["source"],rows[j]["line"]] for j in r["from_rows"]]),
                reason=" | ".join(reasons),
                issues="|".join(dict.fromkeys(issues)),
            )
        )
    write_table(dest / paths["review"], REVIEW, flagged)
    groups_out = []
    for g in groups:
        members = [
            dict(
                source=rows[j]["source"],
                source_row=rows[j]["line"],
                output_row=lines[rows[j]["out_idx"]],
                action=rows[j]["decision"],
            )
            for j in g["members"]
        ]
        groups_out.append({**g, "members": members})
    near = [{**pair, "outputs": [lines[j - 1] for j in pair["outputs"]]} for pair in pairs]
    write_json(dest / paths["groups"], dict(key=keys, groups=groups_out, near=near))
    return table, lines, flagged, groups_out, near


def blank_label(row, k, p):
    """A disjoint human-readable reason per blank. Keep full rule codes in the JSON."""
    ev = row["events"][k]
    codes = ev["codes"]
    reasons = []
    raw = row["raw"][k].strip()
    if "split_literal" in codes:
        # A code can govern more than one output from a composite cell.
        others = [x for x in row["names"] if row["names"][x] == row["names"][k]]
        signs = [c[8:] for x in others for c in row["events"][x]["codes"] if c.startswith("missing:")]
        reason = "、".join(dict.fromkeys(signs))
        reasons.append(
            (f"整格 {raw!r}" if raw else "整格空白") + ("（" + reason + "）" if reason else "")
        )
    for code in codes:
        if code == "not_applicable":
            reasons.append("结构性不适用")
        elif code == "json_null":
            reasons.append("JSON null")
        elif code.startswith("missing:") and "split_literal" not in codes:
            reasons.append("意外空白" if code == "missing:blank" else code[8:])
        elif code == "unit_unresolved":
            reasons.append("单位未确定" if ev["review"] else "随空值清除单位")
        elif code in WHY and code != "conflict":
            reasons.append(WHY[code].split("，")[0])
    if not reasons and "split" in codes and not ev["trace"].get("component", "").strip():
        reasons.append(p.get("fields", {}).get(k, {}).get("empty_meaning", "原格未列该分量"))
    if not reasons:
        reasons.append(
            p.get("fields", {})
            .get(k, {})
            .get("empty_meaning", "源字段空白" if not raw else "按字典规范为空")
        )
    return "、".join(dict.fromkeys(reasons))


def stratum(col, ev):
    tr = ev["trace"]
    return (col, tr.get("metric", ""), tr.get("target_unit", ""), tr.get("stat_role","value"))


def metrics(p, layout, data, art, inspection):
    header, key, values, _, tables = layout
    rows, kept, groups, _ = data
    table, lines, flagged, groups_out, near = art
    counts = {}
    for s, _, raw in tables:
        name = s["path"]
        n = sum(r["source"] == name for r in kept)
        counts[name] = dict(input=len(raw), retained=n, merged=len(raw) - n)
    fields = {}
    by_metric = defaultdict(Counter)
    total = len(table)
    for col in header:
        blank = sum(r[col] == "" for r in table)
        before = sum(r["raw"][col] == "" for r in rows)
        zero = sum(bool(r[col]) and decimal(r[col]) == 0 for r in table) if col in values else 0
        rounded_zero = 0
        edits = sum(r["raw"][col] != r["out"][col] for r in rows)
        events = Counter(code for r in rows for code in r["events"][col]["codes"])
        causes = Counter()
        before_labels = Counter(blank_label(r, col, p) for r in rows if not r["out"][col])
        after_labels = Counter()
        inactive = 0
        if col in values:
            for r in rows:
                ev = r["events"][col]
                g = by_metric[stratum(col,ev)]
                g["source_rows"] += 1
                g["source_decoded"] += "decode_storage" in ev["codes"]
                g["source_converted"] += "convert" in ev["codes"]
                g["source_invalid_qc"] += "invalid_qc" in ev["codes"]
                g["source_out_of_range"] += "out_of_range" in ev["codes"]
                g["source_review"] += bool(ev["review"])
                g["source_blank"] += not r["out"][col]
        for i, r in enumerate(kept):
            ev = r["events"][col]
            inactive += bool({"not_applicable","unexpected_value"}.intersection(ev["codes"]))
            if not table[i][col]:
                causes["|".join(ev["codes"])] += 1
                after_labels[blank_label(r, col, p)] += 1
            if col in values:
                label = stratum(col, ev)
                by_metric[label]["retained"] += 1
                if not table[i][col]:
                    by_metric[label]["blank"] += 1
                elif decimal(table[i][col]) == 0:
                    by_metric[label]["zero"] += 1
                    if "unrounded" in ev["trace"]:
                        rounded_zero += 1
                        by_metric[label]["rounded_to_zero"] += 1
        counts_review = sum(any(rows[j]["events"][col]["review"] for j in r["from_rows"]) for r in kept)
        fields[col] = dict(
            input_blank=before,
            changed_before_merge=edits,
            input_events=dict(events),
            blank=blank,
            zero=zero,
            rounded_to_zero=rounded_zero,
            exact_zero=zero - rounded_zero,
            denominator=total,
            blank_rate=blank / total if total else None,
            numeric=total - blank if col in values else None,
            blank_reasons=dict(causes),
            before_merge_reasons=dict(before_labels),
            after_merge_reasons=dict(after_labels),
            review=counts_review,
            applicable=total - inactive,
            applicable_blank=blank - inactive,
            applicable_blank_rate=(blank - inactive) / (total - inactive) if total > inactive else None,
        )
    masked = []
    for group in groups:
        for col in group["differences"]:
            if col not in values:
                continue
            members = [rows[i] for i in group["members"]]
            if not all(r["out"][col] for r in members):
                continue
            shown = {decimal(r["out"][col]) for r in members}
            if len(shown) != 1:
                continue
            details = []
            precise = set()
            for item in members:
                trace = item["events"][col]["trace"]
                q = trace.get("unrounded", item["out"][col])
                precise.add(Fraction(q))
                details.append(
                    dict(
                        output_row=lines[item["out_idx"]],
                        exact=exact_label(q),
                        unit=trace.get("target_unit", ""),
                    )
                )
            if len(precise) > 1:
                masked.append(
                    dict(key=group["key"], field=col, display=members[0]["out"][col], members=details)
                )
    categories = defaultdict(set)
    for row in rows:
        for _, code in row["issues"]:
            reason = code.split(":", 1)[0]
            if reason == "unit_unresolved":
                reason = "unknown_unit"
            categories[reason].add(lines[row["out_idx"]])
    qc = []
    for j, c in enumerate(p.get("checks", [])):
        agg = Counter(r["checks"][j] for r in rows)
        qc.append(
            dict(
                rule=c,
                compared=agg["pass"] + agg["flag"],
                flagged=agg["flag"],
                missing=agg["missing"],
                inactive=agg["not_applicable"],
            )
        )
    return dict(
        input_rows=len(rows),
        output_rows=total,
        merged=len(rows) - total,
        review_rows=len(flagged),
        review_categories={k: sorted(v) for k, v in sorted(categories.items())},
        duplicate_groups=len(groups),
        exact_duplicate_groups=sum(g["decision"] != "conflict" for g in groups),
        merged_groups=sum(g["decision"] == "merge" for g in groups),
        conflict_groups=sum(g["decision"] == "conflict" for g in groups),
        conflict_rows=sum(r["decision"] == "conflict" for r in rows),
        rounding_conflicts=masked,
        near_pairs=len(near),
        sources=counts,
        fields=fields,
        relation_checks=qc,
        inspection=inspection,
        metrics=[
            dict(
                field=k[0],
                metric=k[1],
                unit=k[2],
                role=k[3],
                source_rows=v["source_rows"],
                source_decoded=v["source_decoded"],
                source_converted=v["source_converted"],
                source_invalid_qc=v["source_invalid_qc"],
                source_out_of_range=v["source_out_of_range"],
                source_review=v["source_review"],
                source_blank=v["source_blank"],
                retained=v["retained"],
                blank=v["blank"],
                zero=v["zero"],
                rounded_to_zero=v["rounded_to_zero"],
                exact_zero=v["zero"] - v["rounded_to_zero"],
            )
            for k, v in sorted(by_metric.items())
        ],
    )


def write_report(case, p, layout, data, art, dest, paths, inspection, spec):
    table, lines, review, groups, near = art
    counts = metrics(p, layout, data, art, inspection)
    n = counts["output_rows"]
    limitations = []
    if not n:
        limitations.append("没有可供下游分析的数据行。")
    if review:
        limitations.append(
            f"{len(review)} 行待核，其中同键冲突 {counts['conflict_groups']} 组。逐行理由见 {paths['review']}。"
        )
        for r in review[:60]:
            limitations.append(f"主表第 {r['output_row']} 行，来源 {r['source']} 第 {r['source_row']} 行，{r['reason']}。")
        if len(review) > 60:
            limitations.append(f"另有 {len(review) - 60} 行，详见完整复核表。")
    limitations.extend(inspection["manual"])
    for name, fmt in inspection["formats"].items():
        if not fmt["byte_roundtrip"]:
            limitations.append(f"{name} 按指定编码重新编码后与原始字节不符，需回查原件及编码。")
    limitations.extend(p.get("limitations", []))
    status = state(spec, p, bool(limitations))
    counts.update(status=status, uncertainty=limitations)
    write_json(dest / paths["summary"], counts)
    keys = layout[1]
    text = [
        "# 汇总表清洗核对单",
        "",
        f"工单 {case['case_id']}　状态 {status}。{p['basis']}",
        "",
        f"输入 {counts['input_rows']} 行，合并 {counts['merged']} 行，输出 {n} 行，复核 {counts['review_rows']} 行。",
        f"重复 {len(groups)} 组，冲突 {counts['conflict_groups']} 组，冲突行 {counts['conflict_rows']} 行。近似候选 {len(near)} 对。",
        f"重复组按完整键出现多次计，含等价 {counts['exact_duplicate_groups']} 组和上述冲突组。实际归并 {counts['merged_groups']} 组，少 {counts['merged']} 行。",
        "",
        "## 处理依据和去向",
        "",
    ]
    for file, m in counts["sources"].items():
        text.append(f"- {file} 输入 {m['input']} 行，保留 {m['retained']} 行，合并 {m['merged']} 行。")
        fmt = inspection["formats"][file]
        separator = "Tab" if fmt["delimiter"] == "\t" else repr(fmt["delimiter"])
        result = "一致" if fmt["byte_roundtrip"] else "有差异"
        text.append(
            f"  解码 {fmt['encoding']}，BOM {fmt['bom'] or '无'}，分隔符 {printable(separator)}，字节往返{result}。"
        )
    if keys:
        text.append(
            "- 按 "
            + ", ".join(keys)
            + " 联合核对，键缺失不合并，冲突保留所有版本。"
            + ("整组等价才保留首条，所有来源可回查。" if p.get("merge") else "未自动归并。")
        )
    else:
        text.append("- 未指定主键，不据此判重。")
    if p.get("compare"):
        text.append("- 归并比较字段为 " + ", ".join(p["compare"]) + "，其他字段保留首条并在来源表存档。")
    if p.get("blank_by_reason"):
        text.append("- 已登记且无需复核的空值按空因比较，未决空值保留原因和原串。")
    elif p.get("blank_equal"):
        text.append("- 按工单授权，比较时不同空因可等同。各自原串和空因仍见逐格记录。")
    if any(m["input_events"].get("rounded") for m in counts["fields"].values()):
        mode = "工单指定按舍入后的数值判重" if p.get("compare_rounded") else "按舍入前的精确值判重"
        text.append(
            "- " + mode + "。逐格表 unrounded 列仅在舍入改变数值时列出原精确值，分数按分子/分母表示。跨列与近似筛查默认用舍入前的规范量，只有逐条指定 use_display 才改用显示值。"
        )
    text += ["- " + x for x in p.get("rule_notes", [])]
    text += ["- " + x for x in p.get("notes", [])]
    for raw, split in p.get("split", {}).items():
        text.append(
            f"- 复合格 {raw} 依 {split['basis']} 拆分。逐格表保留每个去向的完整原串、分量和输出列。"
        )
    text += [
        "",
        "## 逐字段检查",
        "",
        f"输入端统计合并前的空串与规范变更数，拆分字段与原格逐列比较。各列空白率以保留的 {n} 行为分母，结构性空缺仍占原表位置。真实零计入数值，文本代码的零值数记 0。字段待核可重合，含冲突差异字段。空因按保留行计，各来源另见逐格表。",
        "",
        "|字段|源空串|规范变更|空白|空白率|真实零|字段待核|空因|",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for k, m in counts["fields"].items():
        pct = f"{m['blank_rate']:.2%}" if n else "无分母"
        kinds = "，".join(f"{key} × {v}" for key, v in m["after_merge_reasons"].items())
        text.append(
            f"|{printable(k)}|{m['input_blank']}|{m['changed_before_merge']}|{m['blank']}|{pct}|{m['exact_zero']}|{m['review']}|{printable(kinds)}|"
        )
    for k, m in counts["fields"].items():
        if m["applicable"] != n:
            rate = f"{m['applicable_blank_rate']:.2%}" if m["applicable"] else "无分母"
            text += ["", f"- {printable(k)} 全表空白 {m['blank']}/{n}。排除 {n-m['applicable']} 个结构性不适用位置后，适用 {m['applicable']} 行，空白 {m['applicable_blank']} 行（{rate}）。"]
        if m["rounded_to_zero"]:
            text += [
                "",
                f"- {printable(k)} 写出零值 {m['zero']} 个，其中真实零 {m['exact_zero']} 个，非零经舍入变为零 {m['rounded_to_zero']} 个。",
            ]
    details = []
    for k, m in counts["fields"].items():
        for cause, num in m["before_merge_reasons"].items():
            left = m["after_merge_reasons"].get(cause, 0)
            if num != left:
                details.append(
                    f"- {printable(k)} 的{printable(cause)}，合并前 {num} 行，合并后 {left} 行。"
                )
    if details:
        text += ["", "### 归并影响的空白项", "", *details]
    text += ["", "## 数值、单位与质量控制", ""]
    if counts["metrics"]:
        text += [
            "按字段、指标、量值角色和目标单位分列。前七项按合并前的来源格计。解码只计非恒等的存储恢复，换算只计量值成功写出且物理转换非恒等。作废只计质控码触发。越界含保留与留空，待核含字段冲突，事件可重合。末三项按成品计。全部分组见 " + paths["summary"] + "。",
            "",
            "|字段 / 指标 / 角色 / 目标标签|源格|解码|换算|作废|越界|待核|规范空白|保留|成品空白|真实零|",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for g in counts["metrics"][:80]:
            label = " / ".join(printable(g[k] or "—") for k in ("field","metric","role","unit"))
            cols = ("source_rows","source_decoded","source_converted","source_invalid_qc","source_out_of_range","source_review","source_blank","retained","blank","exact_zero")
            text.append("|"+label+"|"+"|".join(str(g[k]) for k in cols)+"|")
        if len(counts["metrics"]) > 80:
            text.append("仅展示前 80 组，共 " + str(len(counts["metrics"])) + " 组。")
        if any(g["role"]=="variance" for g in counts["metrics"]):
            text += ["", "variance 的实际量纲是基础量的平方。表中目标标签遵循工单，方差按基础倍率平方换算。"]
        text.append("")
    ops = Counter()
    for r in data[0]:
        for k in layout[2]:
            ev = r["events"][k]
            tr = ev["trace"]
            if (
                "scale" in tr
                and r["out"][k]
                and (
                    "convert" in ev["codes"]
                    or tr["source_unit"] != tr["target_unit"]
                    or (tr.get("raw_unit") and tr["raw_unit"] != tr["target_unit"])
                )
            ):
                ops[
                    k,
                    tr.get("metric", ""),
                    tr.get("stat_role","value"),
                    tr["source_unit"],
                    tr["target_unit"],
                    tr["pre"],
                    tr["scale"],
                    tr["offset"],
                ] += 1
    text.append(
        f"换算和单位归一计 {sum(ops.values())} 个可读源数值，按合并前逐分量统计。完整规则见 {paths['rules']}，分指标计数见 {paths['summary']}。"
    )
    for (field, metric, role, u, target, a, b, c), num in ops.items():
        def term(t):
            return "" if Fraction(t)==0 else (" − "+t[1:] if t.startswith("-") else " + "+t)
        expression = "解码后的原单位读数" + term(a)
        if Fraction(b) != 1:
            expression = ("("+expression+")" if term(a) else expression) + " × " + b
        text.append(
            f"- {(field + ' ' + metric).strip()}（{role}）从 {u} 至 {target}，{expression}{term(c)}，共 {num} 格。"
        )
    for k, base in layout[2].items():
        for m, sub in base.get("rules", {"": {}}).items():
            r = {**base, **sub}
            detail = []
            if r.get("integer"):
                detail.append("须为整数")
            if "storage" in r:
                detail.append("先按原单位识别缺失码，再按 " + json.dumps(r["storage"],ensure_ascii=False) + " 解码存储值，随后统一单位")
            if "invalid_if" in r:
                detail.append("质控 " + json.dumps(r["invalid_if"],ensure_ascii=False) + " 时留空待核")
            if r.get("role", "value") != "value":
                detail.append(r["role"] + " 不平移，负值留空复核")
            if r.get("role_by"):
                for selector, roles in r["role_by"].items():
                    desc = "、".join(f"{selector}={name} 按 {role} 处理" for name, role in roles.items())
                    detail.append(desc + "，离散量不加偏移，负值留空待核" + ("，方差乘倍率平方" if "variance" in roles.values() else ""))
            elif r.get("role") == "variance":
                detail.append("方差按基本量倍率的平方换算")
            for b, label in (("min", "下限"), ("max", "上限")):
                if b in r:
                    detail.append(
                        label + " " + str(r[b]) + ("，不含端点" if r.get(b + "_open") else "，含端点")
                        + ("，仅用于 " + json.dumps(r[b+"_when"],ensure_ascii=False) if b+"_when" in r else "")
                    )
            if "min_action" in r or "max_action" in r:
                for b, name in (("min","下限侧"),("max","上限侧")):
                    if b in r:
                        detail.append(name+("越界留空复核" if r.get(b+"_action",r.get("range"))=="blank" else "越界保留复核"))
            elif "max" in r or "min" in r:
                detail.append("越界留空复核" if r.get("range") == "blank" else "越界保留复核")
            if r.get("missing"):
                detail.append(
                    "缺失标记 " + "、".join(f"{x!r} 表示 {reason}" for x, reason in r["missing"].items())
                )
            if r.get("codes"):
                detail.append(
                    "仅在原单位下识别 "
                    + "、".join(
                        f"{x} {unit} 表示 {reason}"
                        for unit, codes in r["codes"].items()
                        for x, reason in codes.items()
                    )
                )
            if r.get("levels"):
                detail.append(
                    "按字典转写类别 "
                    + "、".join(f"{x!r} 对应 {code}" for x, code in r["levels"].items())
                )
            if r.get("inactive"):
                detail.append(
                    "仅在 "
                    + " 且 ".join(f"{f} 为 {v}" for f, v in r["inactive"].items())
                    + " 时记不适用"
                )
            if r.get("places") is not None:
                detail.append(f"按 {r['rounding']} 保留 {r['places']} 位小数")
            if detail:
                text.append(f"- {(k + ' ' + m).strip()} " + "，".join(detail) + "。")
    for m in counts["relation_checks"]:
        c = m["rule"]
        text.append(
            f"- {c['basis']}。{c['left']} {c['op']} {c['right']} × {c.get('scale', 1)} + {c.get('offset', 0)}。合并前可比 {m['compared']} 行，触发 {m['flagged']} 行，缺失跳过 {m['missing']} 行，不适用 {m['inactive']} 行。"
        )
    if groups:
        text += ["", "## 重复组和来源", ""]
        for g in groups[:60]:
            kind = {"conflict": "冲突，全留", "merge": "等价归并", "duplicate": "等价，未归并"}[
                g["decision"]
            ]
            refs = "，".join(
                f"{x['source']} 第 {x['source_row']} 行 → 主表第 {x['output_row']} 行"
                for x in g["members"]
            )
            diffs = "，差异 " + ", ".join(g["differences"]) if g["differences"] else ""
            text.append(f"- {' / '.join(g['key'])}，{kind}{diffs}。{refs}。")
        if len(groups) > 60:
            text.append("其余各组在 " + paths["groups"] + " 中逐条列出。")
    if counts["review_categories"]:
        labels = {
            **WHY,
            "qc": "质控批注",
            "near": "近似候选",
            "cross_limit": "跨字段筛查",
            "missing": "缺失需确认",
        }
        text += [
            "",
            "## 待核原因分布",
            "",
            "按主表物理行号去重。同一行可以命中多类，分类数不能相加作为复核行数。",
            "",
        ]
        for issue, positions in counts["review_categories"].items():
            sample = "、".join(map(str, positions[:30]))
            tail = (
                f"，这里只列前 30 个位置，完整行号见 {paths['summary']}" if len(positions) > 30 else ""
            )
            text.append(
                f"- {labels.get(issue, issue)}，共 {len(positions)} 行。主表第 {sample} 行{tail}。"
            )
    masked = counts["rounding_conflicts"]
    if masked:
        text += [
            "",
            "## 显示相同但舍入前有分歧",
            "",
            f"共 {len(masked)} 个组内字段。以下出自逐格记录，按规范量纲列出精确数值。",
        ]
        for item in masked[:30]:
            detail = "、".join(
                f"第 {r['output_row']} 行 {r['exact']} {r['unit']}".rstrip()
                for r in item["members"][:12]
            )
            if len(item["members"]) > 12:
                detail += "，其余见 " + paths["summary"]
            text.append(
                "- "
                + printable(" / ".join(item["key"]))
                + " 的 "
                + printable(item["field"])
                + " 均显示为 "
                + item["display"]
                + "。舍入前依次为主表"
                + printable(detail)
                + "。"
            )
        if len(masked) > 30:
            text.append("- 其余组见 " + paths["summary"] + " 中的 rounding_conflicts。")
    external = p.get("snapshot") == "external"
    src = "ORIGINAL_INPUT" if external else "input"
    against = " --against ORIGINAL_INPUT" if external else ""
    origin = (
        "原件另存，须将 ORIGINAL_INPUT 替换为原件目录。"
        if external
        else "input 内是逐字节保留的原件，保留源编码。"
    )
    locators = []
    for fmt in inspection["formats"].values():
        label = fmt.get("delimiter")
        if label == "JSON":
            locators.append("JSON 数组按 1 起算的记录号和 0 起算的 source_pointer 定位。")
        elif label in ("JSONL","NDJSON"):
            locators.append("JSONL 用物理行号和行内指针定位。")
        else:
            locators.append("分隔表行号为含表头的物理起始行。")
    if any("pointers" in r for r in data[0]):
        locators.append("raw_json 以有类型的 JSON 标量表示原值。raw 中的空串和 null 需结合 raw_type 区分，原始转义以快照为准。")
    text += [
        "",
        "## 复核和使用限制",
        "",
        *(["- " + s for s in limitations] or ["未发现需另行裁决的问题。"]),
        "",
        f"逐格记录见 {paths['lineage']}。{''.join(dict.fromkeys(locators))}所有未决项见 {paths['review']} 和 {paths['summary']}。空值不替零，不反推原值。汇总行不能作为独立个体，冲突版本不得重复计权。",
        f"程序对照了 {len(inspection['checked'])} 条结构化约束和 {len(inspection['probes'])} 个预设检查点。文字条款及未自动覆盖的约束须结合工单和 {paths['rules']} 复核，复跑一致不保证规则选择正确。"
        "",
        "## 复现",
        "",
        f"Python 3.10+ 标准库，无网络、无随机步骤。{origin}进入交付目录，执行 \x60python -B code/clean.py run plan.json {src} ../rerun\x60 写到新目录。用 \x60python -B code/clean.py verify .{against}\x60 复核本次交付。输入和代码摘要见 run.json。",
    ]
    target = dest / paths["report"]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(("\n".join(text) + "\n").encode())
    return counts
