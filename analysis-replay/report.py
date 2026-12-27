"""Short, data-bound Chinese reports. A source-choice range is not an uncertainty interval."""
from __future__ import annotations
import json
import os


def fmt(x):
    if x is None:
        return "—"
    if isinstance(x, float):
        return f"{x:.6g}"
    return str(x).replace("|", "&#124;").replace("\n", " ").replace("\r", " ")


def pv(x):
    return ("p = " + fmt(x)) if x else "p 极小，超出当前尾概率精度（存储值为 0）"


def line(*vals):
    return "| " + " | ".join(fmt(v) for v in vals) + " |"


def unspecified(unit):
    return str(unit).strip().lower() in {"未知","未注明","未提供","未标注","未说明","无单位","无量纲","原值","单位未提供","未提供单位","未注明单位","单位未知","原始尺度","原值尺度","unknown","unspecified","not reported","unitless","dimensionless","n/a"}


def claim(a, c, s, provisional=False):
    m, t = s['method'], s['test']
    ci = f"{100 * (1 - a['alpha']):g}%"
    level = t.get("p_holm", t.get("p"))
    decision = ""
    if level is not None:
        which = "按 Holm 校正结果，" if "p_holm" in t else ""
        decision = which + ("有组间差异证据" if level < a["alpha"] else "现有证据不足以拒绝零假设，不能据此声称等效")
        if m == "paired" and level < a["alpha"]:
            decision = which + "有平均配对差异的证据"
        if provisional:
            decision = "资料待核，暂不作正式判断"
    if not t:
        return "仅汇总已核实记录。" if s["issues"] else f"纳入 {s['n']} 个分析单元。只作描述。"
    if m in ("paired", "welch"):
        contrast = f"{c['order'][0]} − {c['order'][1]}"
        prefix = (f"{s['n']} 对完整观测，配对 t 检验" if m == "paired" else f"Welch t 检验，两组分别有 {t['n1']}、{t['n2']} 个单元")
        suffix="" if unspecified(s["unit"]) else " "+s["unit"]
        return (f"**{contrast} 的均值差为 {fmt(t['difference'])}{suffix}**，{ci} 置信区间为 "
                f"[{fmt(t['low'])}, {fmt(t['high'])}]{suffix}。{prefix}，"
                f"t = {fmt(t['t'])}，df = {fmt(t['df'])}，双侧 {pv(t['p'])}。{decision}。")
    if m in ("anova", "welch_anova"):
        name = "单因素方差分析" if m == "anova" else "Welch 单因素方差分析"
        size = "样本 η² = " + fmt(t["eta2"]) + "。" if "eta2" in t else ""
        return (f"**{name}**，F({t['df1']}, {fmt(t['df2'])}) = {fmt(t['f'])}，右尾 {pv(t['p'])}。"
                f"{size}{decision}。总体检验不能定位具体组对。")
    if m in ("pearson", "spearman") and t.get("p") == 0 and abs(t.get("rho", t.get("r", 0))) == 1:
        label = "Spearman ρ" if m == "spearman" else "Pearson r"
        return f"**{label} = {fmt(t.get('rho', t.get('r')))}**。在本次精度内呈完全相关。双侧 p 的数值极限为 0，不能由此断言总体完全相关。"
    if m == "spearman":
        return (f"**Spearman 秩相关 ρ = {fmt(t['rho'])}**，双侧 t 近似 {pv(t['p'])}，df = {t['df']}。"
                "并列观测取平均秩。该系数刻画单调关联，不能归因为因果效应。")
    if m == "pearson":
        interval = f"{ci} Fisher 变换置信区间为 [{fmt(t['low'])}, {fmt(t['high'])}]。" if 'low' in t else ''
        direction="正" if t["r"]>0 else "负" if t["r"]<0 else "零"
        return (f"样本呈{direction}相关，**Pearson r = {fmt(t['r'])}**，双侧 {pv(t['p'])}，df = {t['df']}。"
                f"{interval}线性关联不能确立因果关系。")
    return (f"**一元最小二乘斜率为 {fmt(t['slope'])} {s['unit']}/({a['xunit']})**，{ci} 置信区间为 "
            f"[{fmt(t['low'])}, {fmt(t['high'])}]。截距 {fmt(t['intercept'])} {s['unit']}，R² = {fmt(t['r2'])}，"
            f"斜率标准误为 {fmt(t['se'])}，df = {t['df']}，斜率双侧 {pv(t['p'])}。仅描述样本范围内的线性关系。")


def describe(a, c, s, provisional=False):
    label = a.get('title') or (a.get("ylabel") or a['y'])
    if a.get("x") and not a.get('title'):
        label = (a.get("xlabel") or a['x']) + " 与 " + label
    if provisional:
        label += "（来源待核，暂列主表读数）"
    rows = [f"## {label}", "", claim(a, c, s, provisional or bool(s["issues"])), ""]
    if s["issues"]:
        rows.extend(["**限制**　" + "。".join(s["issues"][:8]), ""])
    arithmetic=s.get("derivation",{})
    if "sum" in arithmetic:
        rows.extend([f"**复算 {arithmetic['quantity']}**　{arithmetic['formula']}在 terms.csv 中选 analysis 为 {a['name']} 的 {arithmetic['rows']} 行，"
                     f"将 term 列求和得到 {fmt(arithmetic['sum'])}。这是固定样本下的计算分解，不能代表逐个删除样本的影响。",""])
    elif "sums" in arithmetic:
        rows.extend([f"各组均值可用 terms.csv 中 analysis 为 {a['name']} 的记录按 group 分别加总 term 列得到。",""])
    elif arithmetic.get("reason"):
        rows.extend(["逐项加和的数值检查未通过，未导出该分解。请核对数值尺度和计算底稿。",""])
    design=a["design"].strip().rstrip("。.")
    rows.append(f"{design}。测量列 {a['y']}（{a['unit']}）。共有 {c['raw_n']} 条输入，"
                f"{c['included_rows']} 条进入计算，排除 {c['raw_n'] - c['included_rows']} 条，归为 {s['n']} 个分析单元。")
    if a.get("subject"):
        rows.append(f"按 {a['subject']} 先用 {a['aggregate']} 汇总合格复测，每个单元等权。")
    if a.get("pair"):
        rows.append(f"按 {a['pair']} 对齐，保留两侧齐全且各一次的配对。")
    if a.get("where"):
        conditions = "，".join(f"{column} 取 " + "/".join(str(v) for v in choices) + ("（按文本）" if isinstance(choices[0], str) else "（按数值）") for column, choices in a["where"].items())
        rows.append("共同满足以下条件的观测进入下一步筛选。" + conditions + "。")
    missing = [f"{k} 缺 {v} 条" for k, v in c["blanks"].items() if v]
    if missing:
        rows.append(f"进入计算的 {c['included_rows']} 条记录中，" + "、".join(missing) + "。这些缺失没有导致排除。")
    if c["flow"]:
        labels = {"input": "原始记录", "keys": "处理重复后", "filter": "按条件筛选后", "group": "选择组别后",
                  "measured": "测量有效", "eligible": "完整且合格", "unit": "复测汇总后"}
        counts = []
        for step in c["flow"]:
            if not counts or counts[-1][1] != step["rows"]:
                counts.append((labels[step["stage"]], step["rows"]))
        if len(counts) > 1:
            rows.append("记录数变化为 " + " → ".join(f"{k} {n}" for k, n in counts) + "。")
    if c["exclusions"]:
        descriptions = {"other_group": "不在指定比较组中", "duplicate": "同键同值重复", "incomplete_pair": "配对不全",
                        "duplicate_pair": "同一配对同侧多条记录", "unresolved_key": "主键待核", "unit_multiple_groups": "同一独立单元跨组",
                        "bounds": "超出允许范围", "missing": "缺失", "invalid": "非法数值", "filter": "未满足筛选条件"}

        def explain(code):
            parts = []
            for word in code.split("|"):
                key, _, field = word.partition(":")
                parts.append((field + " " if field else "") + descriptions.get(key, key))
            return "及".join(parts)
        rows.append("互斥排除原因及条数为 " + "、".join(f"{explain(k)} {v} 条" for k, v in c['exclusions'].items()) + "。原值保存在输入快照中。")
    rows.append("")
    if s["groups"]:
        rows.extend([line(a.get("group", "范围"), "n", "均值", "样本标准差", "中位数", "Q1", "Q3", "IQR 标记"),
                     "|---|---:|---:|---:|---:|---:|---:|---:|"])
        for g in s["groups"]:
            rows.append(line(*(g.get(k) for k in ("group", "n", "mean", "sd", "median", "q1", "q3")), len(g.get("iqr_review", []))))
        units="" if unspecified(a["unit"]) else f"表中测量值的单位为 {a['unit']}。"
        rows.extend(["", units+"低于 Q1 − 1.5 × IQR 或高于 Q3 + 1.5 × IQR 的点仅标记并保留。", ""])
    details = s["diagnostics"]
    if s["test"]:
        if "p_holm" in s["test"]:
            rows.append(f"跨终点 Holm 校正 p = {fmt(s['test']['p_holm'])}，校正后以 α = {a['alpha']:g} 判断。所列区间为单项区间。")
        else:
            rows.append(f"判断阈值 α = {a['alpha']:g}。")
    if "levene_p" in details:
        pp = details["levene_p"]
        note = "组内离散度可能不同。" if pp < a['alpha'] else "未检出明显异方差，不能证明方差相等。"
        rows.append(f"按组中位数计算的 Levene 检验 {pv(pp)}。{note}")
        if a["method"] == "anova" and pp < a["alpha"]:
            rows.append("经典 F 检验依赖方差齐性，本次按既定问题报告，建议用异方差方法复核稳健性。")
    if a.get('pair'):
        if "increase" in details:
            rows.append(f"依次按配对差值计数，正值 {details['increase']} 对，负值 {details['decrease']} 对，零值 {details['equal']} 对。差值的样本标准差为 {fmt(details.get('diff_sd'))} {s['unit']}。")
        if details.get('diff_shapiro_p') is not None:
            rows.append("配对差值的 Shapiro–Wilk " + pv(details["diff_shapiro_p"]) + "。")
        rows.append("检验假定不同配对相互独立，差值的偏斜或强影响点可能影响小样本推断。")
    if a["method"] in ("welch", "anova", "welch_anova"):
        parts = [f"{g['group']} 组 {fmt(g['shapiro_p'])}" for g in s["groups"] if g.get('shapiro_p') is not None]
        if parts:
            rows.append("各组 Shapiro–Wilk p 值为 " + "、".join(parts) + "。")
        rows.append("正态性诊断不能证明分布假设，独立性须由设计支持。" + ("Welch 方法允许组间方差不等。" if 'welch' in a['method'] else "经典 F 检验假定组内误差近似正态且各组方差相等。"))
    if "distinct_pairs" in s:
        xvals = [r['x'] for r in c["values"]]
        rows.append(f"纳入的 {a['x']} 从 {fmt(min(xvals))} 至 {fmt(max(xvals))} {a['xunit']}。")
        if "x_summary" in details:
            xs=details["x_summary"]
            rows.append(f"横轴均值 {fmt(xs['mean'])}，中位数 {fmt(xs['median'])}。按同一四分位距规则，横轴标记 {len(xs['iqr_review'])} 条，编号见统计底稿的 diagnostics.x_summary。")
        rows.append(f"横轴 {a['x']}（{a['xunit']}），纵轴 {a['y']}（{a['unit']}）。"
                    f"共有 {s['distinct_pairs']} 个不同坐标，保留其余 {s['n'] - s['distinct_pairs']} 个重合观测。"
                    f"横、纵轴扣除各自唯一值后的重复数分别为 {details['tied_x']} 和 {details['tied_y']}。")
        if a["method"] == "spearman" and s["n"] <= 500:
            rows.append("样本不大，近似 p 值仅供参考。若设计满足可交换性，宜另做置换检验。")
        if a["method"] == "linear":
            if "residual_rms" in details:
                rows.append(f"残差为观测值减去拟合值。残差均方根为 {fmt(details['residual_rms'])} {s['unit']}，"
                            f"残差标准误 s 为 {fmt(details['residual_se'])} {s['unit']}，后者以 n − 2 为分母计算方差。")
                spread = details.get("spread")
                if spread:
                    n1, n2 = spread["n"]
                    lo, hi = spread["sd"]
                    rows.append(f"按自变量中位数 {fmt(spread['cut'])} {a['xunit']} 分段，"
                                f"不超过中位数的 {n1} 条记录残差标准差为 {fmt(lo)} {s['unit']}，"
                                f"其余 {n2} 条为 {fmt(hi)} {s['unit']}。分段仅用于检查散布，拟合使用连续自变量。")
                if details.get('residual_shapiro_p') is not None:
                    rows.append("残差的 Shapiro–Wilk " + pv(details['residual_shapiro_p']) + "。拟合残差彼此相关，此值仅供诊断。")
            rows.append("经典 t 区间要求条件均值近似线性、误差相互独立且方差相等，精确的小样本推断还依赖正态误差。"
                        "若散布随自变量变化或出现弯曲和高杠杆点，常规区间的覆盖率可能受影响。")
        if a["method"] == "pearson":
            rows.append("推断依赖独立观测与分布条件，需结合散点检查线性和极端点。")
    if details.get("warnings"):
        rows.append("数值诊断　" + "。".join(details["warnings"]))
    if s['pairwise']:
        level = f"{100 * (1 - a['alpha']):g}%"
        size = len(s["pairwise"])
        count = sum(v["p_holm"] < a["alpha"] for v in s["pairwise"])
        decision = "仅作暂算。" if provisional or s["issues"] else f"按未舍入的校正 p < {a['alpha']:g} 判断，有 {count}/{size} 个组对达到阈值。"
        rows.extend(["", f"各组对使用双侧 Welch 检验，组对构成单独的 Holm 校正族。{decision}"
                     f"差值与单项 {level} 置信区间以 {s['unit']} 计，区间未作同时覆盖修正。", "",
                     line("前组 − 后组", "均值差", level + " 区间", "t", "df", "原始 p", "Holm p"), "|---|---:|---:|---:|---:|---:|---:|"])
        for v in s["pairwise"]:
            rows.append(line(f"{v['first']} − {v['second']}", v["difference"], f"[{fmt(v['low'])}, {fmt(v['high'])}]",
                             *(v[t] for t in ('t', 'df', 'p', 'p_holm'))))
    check = s.get("substitution")
    if check and check["applicable"]:
        label = {"f": "总体 F", "slope": "回归斜率", "rho": "Spearman ρ", "r": "Pearson r"}[check["quantity"]]
        changed = check["retained"]
        rows.extend(["", "### 换用对照读数的影响", "", f"在该终点，{len(changed)} 个纳入编号有测量分歧，"
                     f"{len(check['excluded'])} 个测量分歧编号未纳入，另有 {len(check['other_fields_only'])} 个编号仅其他列不一致。"])
        if changed:
            ids = "、".join(changed[:6]) + (" 等" if len(changed) > 6 else "")
            rows.append(f"固定样本、分组与方法，一次性替换有分歧的纳入读数（{ids}），{label} 从 "
                        f"{fmt(check['primary'])} 变为 {fmt(check['substituted'])}，变化为 {fmt(check['change'])}。"
                        "其余读数保持原值。这是一次指定的来源对照，不能给出全部选择的界限，也不参与选择正式版本。")
        else:
            rows.append("这组差异没有改变参与计算的数值。")
        rows.append("")
    elif check:
        rows.extend(["", "未计算整组争议读数的替换影响。" + check["reason"] + "。", ""])
    if s["sensitivity"]:
        worst = max(s["sensitivity"], key=lambda r: abs(r["change"]))
        rows.extend(["", f"逐单元留一复算中，绝对变化最大者之一为 {worst['id']}。略去后估计为 {fmt(worst['estimate'])}，"
                     f"较原值变化 {fmt(worst['change'])} {s['unit']}。仅用于诊断。"])
        intervals = [r for r in s["sensitivity"] if r.get("low") is not None]
        if intervals:
            steps = sum(r["low"] <= 0 <= r["high"] for r in intervals)
            rows.append(f"可重算区间的 {len(intervals)} 次留一分析中，有 {steps} 次的 {100 * (1 - a['alpha']):g}% 区间含零。各次分析共享数据，不能作为独立重复。")
    v = s.get("versions")
    if v and v["applicable"] and not v["changes"] and not v["excluded_conflicts"]:
        sign = "正" if v["primary"] > 0 else "负" if v["primary"] < 0 else "零"
        rows.extend(["", "### 来源选择对均值差的影响", "",
                     f"按规定口径核对，两表在比较范围内无读数分歧。来源选择只有一个结果，"
                     f"均值差的最小值与最大值均为 {fmt(v['primary'])} {s['unit']}，方向为{sign}。"
                     "这不消除抽样不确定性。"])
    elif v and v["applicable"]:
        direction = ("两端异号，组差方向可以反转。" if v["opposite_signs"] else
                     "至少一端为零，无法保证严格同号。" if v["spans_zero"] else "两端同号，选值不会改变差值符号。")
        rows.extend(["", "### 来源选择对均值差的影响", "",
                     f"固定样本和分组，每条争议记录独立取两份记录中的一个值，其余值保持不变。将纳入的争议值全换成第二来源，均值差为 {fmt(v['other'])} {s['unit']}。"
                     f"全部允许组合的最小值和最大值为 **[{fmt(v['min_difference'])}, {fmt(v['max_difference'])}] {s['unit']}**。"
                     + direction + "这是来源选择的两端，不能当作置信区间或认为中间所有值都有对应组合。", ""])
        flip = v["smallest_reversal"]
        if flip:
            example = "、".join(flip[:8]) + (" 等，完整清单见统计底稿" if len(flip) > 8 else "")
            rows.extend([f"从主表出发，至少替换 **{len(flip)} 条**读数才会得到相反方向。可复核的一组编号为 {example}。仅用于定位需查证的记录。", ""])
        if v["excluded_conflicts"]:
            rows.extend([f"另有 {len(v['excluded_conflicts'])} 条争议读数未进入此终点，详见逐行记录。", ""])
        if v["changes"]:
            rows.extend([line("编号", "组", "主表", "第二来源（换算后）", "单独替换对均值差的影响"), "|---|---|---:|---:|---:|"])
        for item in v["changes"][:15]:
            rows.append(line(*(item[t] for t in ("id", "group", "primary", "other", "shift"))))
        if len(v["changes"]) > 15:
            rows.append("\n正文列前 15 处，完整变化见统计底稿。")
    elif v:
        rows.extend(["", "样本、组别、核对范围或读数不满足固定条件，未计算来源替换界限。"])
    if s.get("stratified"):
        v=s["stratified"]
        rows.extend(["","### 总体与分层","",
                     f"按 {v['column']} 分层。总体 r = {fmt(v['pooled_r'])}，两个变量分别减去本层均值后合并，r = {fmt(v['centered_r'])}。"
                     + ("**方向相反，总体趋势不能代表层内关系。**" if v['opposite'] else "分层内的关系需逐层看，去均值结果不是各层系数的算术平均。"),
                     "",line(v["column"],"n","x 均值","y 均值","层内 r"),"|---|---:|---:|---:|---:|"])
        for item in v["summary"][:20]:
            rows.append(line(*(item[k] for k in ("group","n","x_mean","y_mean","r"))))
        if len(v["summary"])>20:
            rows.append("\n前 20 层列于此，全部见统计底稿。")
        if any(g["r"] is None for g in v["summary"]):
            rows.append("\n横线表示该层观测不足或缺少变异，相关不可估。")
        rows.extend(["",f"将两变量的离均差乘积和拆成层内项与层间项，两项均除以总体离均差平方和之积的平方根。"
                     f"层内贡献 {fmt(v['within_contribution'])}，层间贡献 {fmt(v['between_contribution'])}，相加得到总体 r。"
                     "贡献项不同于用层内变异标准化的去均值相关。分层结果只作描述，不能据此推断因果。原始点与去均值坐标见 strata.csv。"])
    if s.get("alternatives"):
        rows.extend(["","### 改变样本口径会怎样","",
                     line("对照规则","n","统计量","主分析","另算","另算减主分析"),"|---|---:|---|---:|---:|---:|"])
        terms={"difference":"均值差","slope":"斜率","f":"F","rho":"ρ","mean":"均值"}
        for z in s["alternatives"].values():
            rows.append(line(z["label"],z["n"],terms.get(z.get("metric"),z.get("metric","—")),z.get("primary"),z.get("value"),z.get("delta")))
        rows.append("")
        for k,z in s["alternatives"].items():
            warning=(" **估计方向反转。**" if z.get("opposite") else "")
            if "reason" in z:
                rows.append(z["label"]+"无法估计，原因是 "+z["reason"]+"。")
            else:
                example="，例如 "+", ".join(z["removed_ids"][:4]) if z["removed_ids"] else ""
                phrase=f"会少 {len(z['removed_ids'])} 个单元{example}。" if z["removed_ids"] else "没有改变纳入名单。"
                if k=="unique" and z["removed_ids"]:
                    phrase+=f"去重依据为 {len(z['columns'])} 个字段。不同编号可能是独立的重复测量，仍按原定口径报告。"
                if k=="observed" and z["removed_ids"]:
                    phrase+="这会改变目标人群或样本构成。附加信息的可得性可能与测量值有关，需考虑选择偏倚。"
                rows.append(f"- {z['label']}"+phrase+warning)
        rows.extend(["","原定样本与主检验保持不变。以上是样本选择的影响，不用于按结果删点或选择更小的 p 值。规则涉及的列、受影响编号及变化见 sensitivity.csv。"])
    if "welch_check" in s:
        w=s["welch_check"]
        if "p" in w:
            rows.extend(["",f"作为方差不等时的核对，Welch F({w['df1']}, {fmt(w['df2'])}) = {fmt(w['f'])}，{pv(w['p'])}。"
                         "它检验同一组均值假设，不改变预定的主检验。"])
        else:rows.append("\n方差不等时的补充核对不可估。"+w["reason"])
    ex=(s.get("stratified") or {}).get("example")
    if ex:
        i,j=ex["records"]
        desc="升高" if j["y"]>i["y"] else "降低"
        rows.extend(["",f"**个体层面的反例**　同属 {ex['group']} 的两条记录在原表第 {i['line']}、{j['line']} 个数据行，编号 {i['id']}、{j['id']}。"
                     f"后者的 {a['x']} 更大（{fmt(j['x'])} 对 {fmt(i['x'])} {a['xunit']}），{a['y']} 却相对前者{desc}（{fmt(j['y'])} 对 {fmt(i['y'])} {s['unit']}）。"
                     "这一对观测与总体相关方向相反。总体趋势不适用于每一对个体。"])
    elif c["values"]:
        example = c["values"][0]
        seq = ", ".join(map(str, example['lines'][:8]))
        rows.extend(["", f"抽查 {example['id']}。该点的原表逻辑记录号为 {seq}" + (" 等" if len(example['lines']) > 8 else "") +
                     (f"，进入 {example['group']} 组" if a.get("group") else "")+
                     (f"，{a['x']} 为 {fmt(example['x'])} {a['xunit']}" if a.get("x") else "")+
                     f"，{a['y']} 为 {fmt(example['y'])}"+("" if unspecified(s["unit"]) else " "+s["unit"])+"。记录号从首个数据行按 1 起算。"])
    rows.extend(["", f"**解释边界**　{a['limitations']}", ""])
    return rows


def render(plan, data, results, meta, base):
    partial = meta['status'] != "complete"
    provisional = any(r["skip"] == "unresolved_key" for r in data["records"]) or bool(data["issues"])
    title = (results[0][0].get("title") if len(results)==1 else plan.get("title")) or "科研数据分析"
    rows = ["# " + ("部分结果与待核事项" if partial else title), ""]
    if partial:
        v = results[0][2].get("versions") or {}
        if provisional and v.get("applicable"):
            explanation = "来源选择可改变方向" if v["opposite_signs"] else "至少一端为零" if v["spans_zero"] else "来源选择不改变方向"
            rows.extend([f"**{explanation}。** 允许的组差两端为 {fmt(v['min_difference'])} 和 {fmt(v['max_difference'])} {results[0][2]['unit']}。正式差值和检验待核。", ""])
        rows.extend(["**部分交付**　" + "。".join(meta["issues"][:12]), ""])
        if provisional:
            rows.extend(["以下数字仅按可读主表计算。待核实来源和样本范围后方可作最终判断。", ""])
    if plan.get("family") == "holm":
        size = sum(a["method"] != "describe" for a, c, s, f in results)
        valid = sum("p_holm" in s["test"] for a, c, s, f in results)
        rows.extend([f"预设 {size} 个主检验构成一个 Holm 校正族。" +
                     ("未能计算的检验仍计入校正族大小，缺失检验不作判断。" if valid < size else ""), ""])
    if plan.get("family") == "unadjusted":
        rows.extend(["多终点结果为未校正的单项比较，应按预先声明的范围解释。", ""])
    for a, c, s, files in results:
        section=describe(a, c, s, provisional)
        if len(results)==1 and not partial and section[0]=="## "+title:
            section[0]="## 主要结果"
        rows.extend(section)
        rows.extend(["分步行数、组别构成、可解析响应的均值与中位数见 " + files["flow"] + "。筛选中的描述用于核对，最终比较使用上表所列单元。", ""])
        if files.get("figure") and (base / files["figure"]).exists():
            image = files["figure"]
            if not image.endswith(".png"):
                image = image.rsplit(".", 1)[0] + ".png"
            rel = os.path.relpath(base / image, (base / meta["report"]).parent).replace("\\", "/")
            rows.extend([f"![{a['name']} 数据图](<{rel}>)", ""])
            marks = json.loads((base / files["marks"]).read_text("utf8"))
            if marks["layout"] == "paired_rows":
                caption = f"左图按配对编号排列，接近的点在同一行内略微错开。空心圆为 {c['order'][1]}，菱形为 {c['order'][0]}。右图为每对的有符号差值。"
            elif marks["layout"] == "alternatives":
                caption = "两组按编号显示每个样本。圆点为第一来源的值，菱形为有争议的另一读数，同一试样两点用线相连。"
            elif a.get("pair"):
                caption = "左图每条线对应一对，顺序从减数到被减数。右图按配对差值作点。"
            elif marks.get("stratified"):
                caption = "左图是总体观测与总体拟合线，右图按层区分，线段只覆盖各层实测范围。点面积随相同坐标的观测数变化。拟合线仅辅助阅读线性趋势。"
            elif a.get("x"):
                caption = "每个位置为一对数值，重合点的面积与记录数成正比。"
                if a["method"] == "linear" and s["test"]:
                    caption += "实线为含截距的最小二乘拟合。"
                    if marks.get("diagnostics"):
                        caption += "左下图按自变量显示残差，虚线为零。右下图对照标准正态分位数与排序后的残差除以 s，虚线为等值线。逐条拟合和杠杆值见 " + files["residuals"] + "。"
            else:
                caption = "点表示分析单元。纵向错开方便查看，粗线为四分位区间，竖线为中位数。"
            if marks.get("source_extremes"):
                caption += "下部仅标示允许的最小与最大均值差。"
            elif marks.get("group_intervals"):
                caption += f"下图按前组减后组显示差值和单项 {100 * (1 - a['alpha']):g}% 区间。多重比较按表中 Holm 校正 p 判断。"
            elif marks.get("interval"):
                caption += "下部为均值差及其双侧单项置信区间。"
                if marks.get("alternative_points"):
                    caption += "空心菱形只表示另选样本后的点估计，区间仅对应原分析。"
            mapping = marks["displayed"]["mapping"]
            if mapping:
                caption += "图中短码释义为 " + "、".join(f"{k} 对应 {v}" for k, v in mapping.items()) + "。"
            rows.extend([caption + "图形的数值与原始编号见 " + files["marks"] + "。", ""])
    audit = data["audit"]
    rows.extend(["## 数据、处理和复核", "", str(plan["source"]), ""])
    for name, entry in data['sources'].items():
        desc = {"primary": "分析来源", "mirror": "对照来源", "population": "范围核对", "inventory":"无共同编号的转录来源"}[name]
        rows.append(f"- {desc}　{entry['file']}，读取 {entry['n']} 条，SHA-256 前 12 位为 {entry['sha256'][:12]}。")
    rows.extend(["", f"主键重复的额外行数为 {audit['duplicate_rows']}。忽略标识列后，其余字段完全相同的额外记录有 {audit['duplicates_ignoring_key']} 条，不能仅凭数值相同删去不同编号。"])
    for name, entry in data["sources"].items():
        if entry.get("blank_lines"):
            rows.append(f"{name} 有 {len(entry['blank_lines'])} 个物理空行，不作为观测。行号映射见 audit.json。")
        if entry.get("values_only"):
            if entry.get("reader")=="built-in BIFF8":
                rows.append(f"{name} 使用内置 BIFF8 受限读取器取工作表原值。请在原件核实格式、单位与编号。")
            else:
                rows.append(f"{name} 使用 xlrd 读取旧版表格缓存值，请在原件核实公式、格式与编号。")
    missing_cols = [f"{k} {n} 条" for k, n in audit["missing_counts"].items() if n]
    rows.append("按本次字典识别的缺失为 " + ("、".join(missing_cols) or "0 条") + "。原始字段、查询、单位换算和逐条去留可由 raw.json、plan.json、audit.json 和各终点的明细复核。")
    if audit.get("missing_hints") and plan.get("missing_basis"):
        rows.extend(["", f"核实潜在缺失码后的处理依据为 {plan['missing_basis']}。"])
    if "population" in plan:
        pop = audit["population"]
        if isinstance(pop, dict):
            outcome = f"有 {len(pop['mismatch'])} 个键的次数不符，须查阅清单。" if pop["mismatch"] else "键及其出现次数全部一致，未发现关联漏行或额外重复。"
            rows.append(f"范围清单 {pop['expected']} 条，分析查询 {audit['input_n']} 条。" + outcome + "逐键频次核对见 audit.json 的 population。")
        else:
            rows.append("缺少可核实的清单，关联前后覆盖范围待查。")
    elif plan.get("sql"):
        rows.append("样本范围限本次查询返回的记录，未由独立名册证实覆盖全表。")
    anchor=audit.get("sql_crosscheck",{})
    if anchor.get("state")=="checked":
        rows.extend(["",f"用 {', '.join(anchor['key'])} 重读底表 {anchor['table']}。底表 {anchor['source_n']} 行，查询 {anchor['selected_n']} 行。"
                     f"缺 {len(anchor['missing'])} 键，多 {len(anchor['extra'])} 键，重复 {len(anchor['repeated'])} 键。"
                     f"逐键核对 {', '.join(anchor['columns'])}，同名字段有 {len(anchor['differences'])} 处差异。实际 SQL 见 queries.sql。"])
    elif anchor:
        rows.append("\n查询与底表直接复核的限制为 "+anchor.get("reason","无唯一对应字段")+"。")
    if audit.get("inventory"):
        inv=audit["inventory"]
        rows.extend(["","### 没有共同编号的转录核对","",inv["basis"],
                    f"按 {', '.join(inv['fields'])} 形成组合，在每个组合内取两边出现次数的较小者。"
                    f"共匹配 {inv['matched']} 条，第二来源缺少 {inv['missing']} 条、多出 {inv['extra']} 条。"
                    "不能据此指定某个编号与另一表某一行对应。转换、保留位数和各组合的来源行见 plan.json 与 inventory.csv。"])
        dif=[v for v in data['inventory_rows_summary'] if v["delta"]]
        if dif:
            if inv["same_patterns"]:
                rows.append(f"两个来源都有相同的 {inv['distinct_primary']} 种组合，仅比较不同组合的集合会漏掉以上差异。")
            if inv["authority"]=="primary":
                rows.append("按所述来源依据，以主表为准。第二份记录仅用于审查转录完整性。")
            rows.extend(["",line("组合（约定比较单位）","主表","第二来源","第二来源减主表"),"|---|---:|---:|---:|"])
            for item in dif[:20]:rows.append(line(item["signature"],item["primary"],item["other"],item["delta"]))
            if len(dif)>20:rows.append("\n此处列前 20 种差异，全部见 inventory.csv。")
    if audit.get("task_checks",{}).get("confirmed"):
        rows.append("\n已说明的口径差异为 "+"。".join(f"{k} {v}" for k,v in audit["task_checks"]["confirmed"].items())+"。")
    if "mirror" in plan:
        if audit["mirror_state"] == "unavailable":
            rows.extend(["", "第二来源不可用，无法判断匹配数量、差异记录或缺失标签。"])
        else:
            rows.extend(["", f"按键核对第二来源，匹配 {audit['checked']} 条，第二来源缺 {len(audit['missing_ids'])} 个键，"
                         f"另有 {len(audit['extra_ids'])} 个额外键。{len(audit['conflict_ids'])} 个键存在字段分歧。"
                         f"两边均缺失的对照单元格有 {audit['paired_missing']} 个。第二来源不重复计入样本。", audit["basis"]])
        if data['comparisons']:
            rows.append("每条记录在两侧的定位及换算值见 " + results[0][-1]["comparison"] + "。")
        if audit.get("agreement"):
            rows.extend(["", line("核对列", "对照列", "换算乘数", "换算加数", "可比数值对", "最大绝对差", "绝对容差"), "|---|---|---:|---:|---:|---:|---:|"])
            for name, spec in audit["agreement"].items():
                rows.append(line(name, *(spec[k] for k in ("mirror", "scale", "offset", "paired", "max_abs", "tolerance"))))
            rows.extend(["", "先识别各自的缺失码，再将对照读数乘以乘数、加上加数。绝对差及容差均采用主表单位。"])
        if data["conflicts"]:
            rows.extend(["", line("编号", "字段", "主表原值", "第二来源原值", "换算值", "原因", "取值依据"), "|---|---|---:|---:|---:|---|---|"])
            for v in data["conflicts"][:25]:
                rows.append(line(*(v[k] for k in ("id", "column", "primary", "mirror", "converted", "reason", "use"))))
            rows.append("\n全部差异、双方逻辑行及原始列名见 conflicts.csv。")
        if audit.get("unchecked"):
            rows.append("未在镜像核对的列为 " + ", ".join(audit["unchecked"]) + "。" + str(audit.get("scope") or "仅核对声明列，不据此推断其余列一致。"))
        for alias in plan["mirror"].get("append", {}):
            for a, c, s, _ in results:
                missing = c["blanks"][alias]
                rows.append(f"{a['name']} 中附加字段（标签）{alias} " + (f"在纳入记录里缺失 {missing} 条。" if missing is not None else "未完整取得，无法确定缺失总数。"))
    rows.extend(["", "## 复现", "", meta["environment"], "",
                 "在交付目录运行 " + chr(96) + "python -B solve.py INPUT NEW_OUTPUT NEW_WORK" + chr(96) + "，传入同结构原始目录和新目录。"
                 "先按原始记录另算样本清单、关键统计和图点，再对照成品。独立核算仍共享字段定义、数据读取及概率库。若两条路径都理解错研究设计，数值一致也不能证明选择正确。", ""])
    return "\n".join(rows)
