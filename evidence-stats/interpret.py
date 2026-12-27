"""Build the report and narrative fields from exactly the same full-precision estimates."""

from design import ASSOC, MULTI, TWO

METHOD = {
    "welch": "独立两组 Welch t",
    "paired": "配对 t",
    "student": "合并方差 t",
    "describe": "描述统计",
    "anova": "单因素方差分析",
    "welch_anova": "Welch 单因素方差分析",
    "kruskal": "Kruskal–Wallis",
    "pearson": "Pearson 相关",
    "spearman": "Spearman 秩相关",
    "linear": "一元线性回归",
    "ols": "最小二乘回归",
    "mannwhitney": "Mann–Whitney U",
    "categorical": "列联分析",
}


def esc(x):
    return (
        str(x)
        .replace("\n", " ")
        .replace("\r", " ")
        .replace("|", "\\|")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def fmt(x):
    if x is None:
        return "—"
    if abs(x) >= 1e5 and abs(x) < 1e18 and abs(x - int(x)) > 0:
        return repr(float(x))
    if abs(x) >= 1e6 and abs(x) < 1e18 and int(x) == x:
        return str(int(x))
    return f"{float(x):.6g}" if x != 0 else "0"


def pv(x, a=0.05):
    if x is None:
        return "不可估"
    if x <= 0:
        return "小于数值分辨率（程序返回 0）"
    if x < 1e-4:
        return f"{x:.4e}"
    t = f"{x:.5g}"
    return repr(float(x)) if (float(t) < a) != (x < a) or (float(t) == a and x != a) else t


def pct(v):
    return f"{100 * (1 - v['alpha']):g}%"


def ci(t):
    if not t or None in t:
        return "不可估"
    return "[" + fmt(t[0]) + ", " + fmt(t[1]) + "]"


def table(headers, entries):
    def line(cells):
        return "| " + " | ".join(esc(s) for s in cells) + " |"

    return "\n".join(
        [line(headers), line(["---"] + ["---:"] * (len(headers) - 1)), *[line(row) for row in entries]]
    )


def effect_name(v):
    m = v["method"]
    if m in TWO:
        return "均值差"
    return {
        "ols": "回归斜率",
        "linear": "回归斜率",
        "pearson": "Pearson r",
        "spearman": "Spearman ρ",
        "anova": "描述性 η²",
        "welch_anova": "描述性 η²",
        "kruskal": "秩效应 (H−k+1)/(N−k)",
        "mannwhitney": "秩二列相关",
        "categorical": "Cramér V",
        "describe": "分组描述",
    }[m]


def sign(t):
    return "正" if t > 0 else "负" if t < 0 else "零"


def hit(v):
    return v.get("holm_p", v.get("p")) is not None and v.get("holm_p", v.get("p")) < v["alpha"]


def takeaway(v):
    m = v["method"]
    u = v["difference_unit"] if m in TWO | {"anova", "welch_anova"} else v["unit"]
    q = pct(v)
    a = v.get("estimate")
    n = v["n"]
    p = v.get("p")
    passed = hit(v)
    if m == "describe":
        return (
            "，".join(
                str(g["group"])
                + " 组 "
                + (
                    f"n={g['n']}，均值 {fmt(g['mean'])}，中位数 {fmt(g['median'])} {u}"
                    if g["n"]
                    else "没有有效值"
                )
                for g in v["groups"][:8]
            )
            + "。"
            if v["groups"]
            else "没有可描述的观测。"
        )
    if a is None:
        return "该项无法估计。" + (v.get("reason") or "请核对有效样本和变异。") + "。"
    caution = "按 Holm 校正，" if "holm_p" in v else ""
    if m in TWO:
        g, h = v["order"]
        size = (
            f"{n} 个完整对"
            if m == "paired"
            else "，".join(f"{b['group']} 组 {b['n']} 个单位" for b in v["groups"])
        )
        s = f"{size}，{g}−{h} 均值差 {fmt(a)} {u}"
        if p is None:
            return s + "，仅作描述，未给 t 推断。"
        kind = "普通 " if "holm_p" in v else ""
        s += f"，{kind}{q} 置信区间 {ci(v['ci'])} {u}。"
        if "target" in v:
            z = v["target"]
            lo, hi = v["ci"]
            cut = z["absolute"]
            direction = z["direction"]
            outer = {"increase": "增加超过", "decrease": "减少超过", "absolute": "变化幅度超过"}[
                direction
            ] + f" {fmt(cut)} {u}"
            fail = {"increase": hi <= cut, "decrease": lo >= -cut, "absolute": lo >= -cut and hi <= cut}[
                direction
            ]
            s += (
                ("区间支持" if v["target_met"] else "区间排除了" if fail else "区间仍不能确认") + outer + "。"
            )
        s += caution + (
            (g + (" 高于 " if a > 0 else " 低于 ") + h + "。")
            if passed
            else "均值差异证据不足，不能据此断言相等。"
        )
        if v.get("reversed"):
            s += "按仪器读数等权时方向反转。"
        if v.get("roster"):
            b = v["roster"]
            lo, hi = b["bounds"]
            if any(g["unobserved"] for g in b["groups"]):
                s += f"计入未测齐者，登记全体的实际差值界限 {ci(b['bounds'])} {u}，" + (
                    "方向仍为正。" if lo > 0 else "方向仍为负。" if hi < 0 else "无法确定严格方向。"
                )
        return s
    if m in ("ols", "linear"):
        u = v["difference_unit"]
        adj = v.get("control_names", v.get("controls", []))
        x = v["x_name"]
        s = (
            f"在 {n} 个完整单位中，"
            + ("控制 " + "、".join(adj) + " 后，" if adj else "")
            + f"{x} 每增加 1 {v['x_unit']}，{v['name']} 的拟合均值变化 {fmt(a)} {u}"
        )
        if v["ci"][0] is not None:
            s += f"（{q} 区间 {ci(v['ci'])} {u}）"
        s += "。"
        if adj and v.get("crude") is not None:
            s += f"同一批记录中，未调整斜率为 {fmt(v['crude'])}，调整后为 {fmt(a)}，单位均为 {u}/({v['x_unit']})。"
            if v["crude"] * a < 0:
                s += "两个估计方向相反，应结合协变量分布解释。"
        if p is not None:
            s += caution + ("有非零线性关联的证据。" if passed else "线性关联证据不足。")
        return s + "不能由此推断干预效果。"
    if m in ("pearson", "spearman"):
        g = v["groups"]
        s = ("合并 " if len(g) > 1 else "样本 ") + f"{effect_name(v)} = {fmt(a)}（n = {n}"
        if v["ci"][0] is not None:
            s += f"，{q} 区间 {ci(v['ci'])}"
        s += "）。"
        if v.get("cluster"):
            z = v["cluster"]
            s += f"按 {z['n']} 个完整簇重抽的探索区间为 {ci(z['ci'])}，逐行 p 仅作独立性假设下的对照。"
        elif p is not None:
            what = "线性关联" if m == "pearson" else "单调关联"
            s += (
                caution
                + ("样本支持" + sign(a) + "向" + what if passed else "尚无充分证据支持非零" + what)
                + "。"
            )
        if not v.get("cluster") and a and v["ci"][0] is not None:
            word = "较低" if a < 0 else "较高"
            if v["ci"][0] < 0 < v["ci"][1]:
                s += f"点估计指向 {v['x_name']} 较大时 {v['name']} 往往{word}，但区间兼容相反的方向。"
            elif passed:
                s += f"在这一取值范围内，{v['x_name']} 较大时 {v['name']} 往往{word}。"
        if len(g) > 1:
            ok = [b for b in g if b["association"] is not None]
            bad = [b["group"] for b in g if b["association"] is None]
            dirs = {sign(b["association"]) for b in ok}
            if len(dirs) == 1:
                s += (
                    f"{len(ok)}/{len(g)} 组可估，组内样本关联"
                    + ("均" if len(ok) > 1 else "")
                    + "为"
                    + next(iter(dirs))
                    + "。"
                )
            if len(dirs) > 1:
                s += "各组样本方向不一致，合并方向不能代表每组。"
            if ok and all(b["association"] * a < 0 for b in ok):
                s += "可估组与合并估计方向相反，不能把总体趋势套到组内。"
            if bad:
                s += f"{'、'.join(bad)} 无法估计组内关联。"
        return s
    if m in MULTI:
        what = "分布" if m == "kruskal" else "均值"
        s = caution + (
            "至少两组的" + what + "有差异证据。"
            if passed
            else "尚无充分证据判定组间" + what + "有差异。"
            if p is not None
            else "总体检验不可估。"
        )
        s += f"{effect_name(v)} = {fmt(a)}"
        if v.get("ci", [None])[0] is not None:
            s += f"（分层重抽 {q} 区间 {ci(v['ci'])}）"
        s += "。"
        if m != "kruskal":
            s += f"组别对应样本总变异的 {100 * a:.2f}%，该比例不作因果解释。"
        trials = v.get("comparisons", [])
        hits = [z for z in trials if z.get("reject")]
        if hits and len(hits) <= 4:
            s += (
                "校正后，"
                + "，".join(
                    z["order"][0]
                    + " 比 "
                    + z["order"][1]
                    + (" 高 " if z["estimate"] > 0 else " 低 ")
                    + fmt(abs(z["estimate"]))
                    for z in hits
                )
                + "（"
                + u
                + "）。"
            )
        elif trials:
            s += f"{len(trials)} 项预定对比中有 {len(hits)} 项达到校正阈值。"
        missed = ["−".join(z["order"]) for z in trials if z.get("reject") is False]
        if 0 < len(missed) <= 4:
            s += "、".join(missed) + " 证据不足，无法据此认定等效。"
        return s
    if m == "mannwhitney":
        return (
            f"按 {'−'.join(v['order'])} 排序，秩二列相关 {fmt(a)}，{q} 探索区间 {ci(v['ci'])}。"
            + caution
            + ("有分布差异证据。" if passed else "分布差异证据不足。")
            + "不能直接解释为中位数差。"
        )
    s = f"共 {n} 个有效单位，Cramér V = {fmt(a)}。"
    if p is not None:
        s += caution + ("类别之间存在关联证据。" if passed else "类别关联证据不足。")
    if "difference" in v:
        s += f"{v['event']} 的比例差（{'−'.join(v['order'])}）为 {fmt(v['difference'] * 100)} 个百分点，{q} 区间 {ci([z * 100 for z in v['difference_ci']])} 个百分点。"
    return s


def test_line(v):
    m = v["method"]
    q = pct(v)
    a = v["alpha"]
    out = []
    if m == "describe":
        return out
    if m in TWO or m in ("ols", "linear"):
        if v.get("t") is not None:
            out.append(
                f"{METHOD[m]}{('，' + v['covariance']) if m == 'ols' else ''}，SE = {fmt(v['se'])}，t({fmt(v['df'])}) = {fmt(v['t'])}，双侧 p = {pv(v['p'], a)}。"
            )
        if v.get("standardized") is not None:
            scale = "配对差值的 SD" if m == "paired" else "两组的合并 SD"
            statistic = "dz" if m == "paired" else "Cohen d"
            detail = f"以{scale} 为分母，{statistic} = {fmt(v['standardized'])}。"
            if v.get("hedges_g") is not None:
                detail += f"小样本校正后 Hedges g = {fmt(v['hedges_g'])}。"
            if v.get("standardized_ci_method"):
                if m == "welch":
                    detail += f"组内重抽的 {q} 百分位区间 {ci(v['standardized_ci'])}，有效 {v['standardized_bootstrap_valid']}/2000，种子 {v['standardized_seed']}。"
                else:
                    basis = "差值正态" if m == "paired" else "正态且方差相同"
                    detail += (
                        f"在{basis}的模型下，总体标准化差的 {q} 非中心 t 区间 {ci(v['standardized_ci'])}。"
                    )
            elif v.get("standardized_note"):
                detail += v["standardized_note"] + "，未给标准化区间。"
            if m == "welch":
                detail += (
                    "异方差时合并尺度受样本量配比影响，仅作描述。推断以原单位均值差及其 Welch 区间为准。"
                )
            out.append(detail)
        if m in ("ols", "linear") and v.get("iqr_contrast"):
            z = v["iqr_contrast"]
            adjust = "，其他协变量保持不变" if v.get("controls") else ""
            unc = f"（{q} 区间 {ci(z['ci'])}）" if z["ci"][0] is not None else ""
            out.append(
                f"以样本中 {v['x_name']} 的第 25、75 百分位为固定比较点 {ci(z['x_range'])} {v['x_unit']}{adjust}，高点相对低点的拟合均值差为 {fmt(z['difference'])} {v['difference_unit']}{unc}。这给出了常见取值跨度下的量级，还需确认比较范围内有足够数据。"
            )
        if m in ("ols", "linear") and v.get("r2") is not None:
            out.append(
                f"截距 {fmt(v['intercept'])}，R² = {fmt(v['r2'])}。斜率只用于观测范围内，置信区间不代表单个新观测的范围。"
            )
    elif m in ("pearson", "spearman"):
        if v.get("p") is not None:
            how = "Fisher z 近似区间" if m == "pearson" else "成对 2,000 次重抽百分位区间"
            base = (
                f"t({fmt(v['df'])}) = {fmt(v.get('t'))}，"
                if m == "pearson" and v.get("t") is not None
                else ""
            )
            out.append(f"{base}双侧 p = {pv(v['p'], a)}，{how}。")
        if m == "spearman" and "p_method" in v:
            out.append(
                f"并列取平均秩。p 值算法 {v['p_method']}，自助样本有效 {v['valid_bootstrap']}/2000，种子 {v['seed']}。"
            )
            if v.get("calibration_note"):
                out.append(v["interpretation_caution"] + "。")
            if "calibration" in v:
                z = v["calibration"]
                out.append(
                    f"绝对秩相关不小于实测值的置换有 {z['extreme']}/{z['permutations']} 次。"
                    + ("蒙特卡洛分子分母各加一。" if v["p_method"] == "monte_carlo" else "穷举全部配对。")
                )
        if v.get("discordance"):
            out.append("检验和区间由不同方法构造，关于零的判断不一致，需谨慎。")
    elif m in MULTI:
        if v.get("p") is not None:
            test = (
                f"H({v['df']}) = {fmt(v['H'])}"
                if m == "kruskal"
                else f"F({', '.join(map(fmt, v['df']))}) = {fmt(v['F'])}"
            )
            out.append(f"{METHOD[m]}，{test}，p = {pv(v['p'], a)}。")
        if m == "kruskal":
            out.append("比较分布秩次，分布形状不同时不宜归结为中位数差。总体检验不指明哪两组不同。")
        elif v.get("eta2") is not None:
            out.append(
                "η² = 组间平方和 / 总平方和，按观测样本比例计算。"
                + (
                    f"按组内独立单位重抽 {v['valid_bootstrap']}/2000 次有效，种子 {v['seed']}，百分位区间仅描述效应大小，不用来反推总体 F 检验。"
                    if v.get("ci_method")
                    else "样本不足或重抽退化，未给该比例区间。"
                )
            )
    elif m == "mannwhitney" and v["U"] is not None:
        out.append(
            f"U = {fmt(v['U'])}，双侧 {v['p_method']} p = {pv(v['p'], a)}。首组优于次组的概率（相等算一半，按数值较大计）为 {fmt(v['probability_superiority'])}。组内百分位自助法 2000 次，种子 {v['seed']}。"
        )
    elif m == "categorical" and v.get("chi2") is not None:
        out.append(
            f"Pearson χ²({v['df']}) = {fmt(v['chi2'])}，最小期望频数 {fmt(min(map(min, v['expected'])))}。主检验 {v['p_method']}，p = {pv(v['p'], a)}。"
        )
        if "difference_ci" in v:
            out.append("比例差使用 Newcombe–Wilson 区间，Fisher 精确检验基于固定边际，二者并非互为反演。")
        if v.get("ci_method"):
            out.append(
                f"V 的组内重抽 {q} 百分位区间 {ci(v['ci'])}，有效 {v['valid_bootstrap']}/2000，种子 {v['seed']}。V 非负，接近零时自助区间可能偏离零，不用它判断独立性。"
            )
    if "holm_p" in v:
        out.append(
            f"预定族 {v['family']} 的 {v['m']} 项主检验按 Holm 控制家族错误率，校正 p = {pv(v['holm_p'], a)}。"
            + (
                f"本项 Bonferroni 同时 {q} 区间 {ci(v['simultaneous_ci'])}。"
                if v.get("simultaneous_ci", [None])[0] is not None
                else ""
            )
        )
        if v.get("discordance"):
            out.append("逐步 Holm 判定与等分错误率的同时区间不一致，按预先指定的规则解释。")
    return out


def ledger(c, v):
    m = v["method"]
    groups = v["groups"]
    u = v["unit"]
    z = []
    if "origin" in v:
        z.append(
            f"读数基数很大。先从每次原读数中减去共同基准 {v['origin']}，再计算离散度与组间差。图中分布按相对基准的偏移量绘制，表中位置统计量已还原，差值单位不变。"
        )
    if v["issues"]:
        z.append("**证据缺口**　" + "。".join(v["issues"]) + "。")
    if m == "categorical":
        z.append(
            table(
                ["组别", "n"] + [str(t) + " n (%)" for t in v["categories"]],
                [
                    [g["group"], g["n"]]
                    + [
                        f"{k} ({100 * p:.1f}%)" if p is not None else "—"
                        for k, p in zip(g["counts"], g["proportions"])
                    ]
                    for g in groups
                ],
            )
        )
    elif m in ASSOC:
        x = v["x_name"]
        z.append(
            table(
                [
                    "字段",
                    "单列 n",
                    "单列均值",
                    "完整 n",
                    "完整均值",
                    "SD",
                    "中位数",
                    "Q1 至 Q3",
                    "最小至最大",
                ],
                [
                    [
                        name + " (" + unit + ")",
                        v[k + "_available"]["n"],
                        fmt(v[k + "_available"]["mean"]),
                        w["n"],
                        fmt(w["mean"]),
                        fmt(w["sd"]),
                        fmt(w["median"]),
                        ci([w["q1"], w["q3"]]),
                        ci([w["min"], w["max"]]),
                    ]
                    for k, name, unit, w in [
                        ("x", x, v["x_unit"], v["x_complete"]),
                        ("y", v["name"], u, v["y_complete"]),
                    ]
                ],
            )
        )
        if len(groups) > 1:
            z.append(
                table(
                    [
                        "分组",
                        "原始行",
                        x + " 有效 n",
                        v["name"] + " 有效 n",
                        v["name"] + " 单列均值",
                        "完整对",
                        "组内估计",
                        "去掉此组后的合并估计",
                    ],
                    [
                        [
                            g["group"],
                            g["raw"],
                            g["x_n"],
                            g["y_n"],
                            fmt(g["y_mean"]),
                            g["n"],
                            fmt(g.get("association")),
                            fmt(g.get("excluding_group")),
                        ]
                        for g in groups
                    ],
                )
            )
            z.append(
                "单列描述各自纳入。组内估计仅描述完整对，方向或显著性不同不能代替交互检验。去组一列用于检查混合比例的影响。"
            )
    elif groups:
        z.append(
            table(
                [
                    "组别",
                    "原始行",
                    "有效读数",
                    "分析 n",
                    "均值",
                    "样本 SD",
                    "中位数",
                    "Q1 至 Q3",
                    "最小至最大",
                ],
                [
                    [
                        g["group"],
                        g["raw"],
                        g["contributing"],
                        g["n"],
                        fmt(g["mean"]),
                        fmt(g["sd"]),
                        fmt(g["median"]),
                        ci([g["q1"], g["q3"]]),
                        ci([g["min"], g["max"]]),
                    ]
                    for g in groups
                ],
            )
        )
        if m == "describe" and any(g["mean_ci"][0] is not None for g in groups):
            z.append(
                "独立单位均值的 "
                + pct(v)
                + " t 区间为 "
                + "、".join(g["group"] + " " + ci(g["mean_ci"]) for g in groups)
                + " "
                + u
                + "。"
            )
    why = {
        "missing": "缺失",
        "duplicate": "同键重入",
        "incomplete_pair": "未配成对",
        "invalid": "数字非法",
        "outside_approved_bounds": "超出许可范围",
        "outside_scope": "不在指定范围",
    }
    causes = "，".join(
        " ".join(why.get(part, part) for part in k.split(":")) + " " + str(count)
        for k, count in v["reasons"].items()
    )
    flow = (
        f"原始 {v['n_input']} 行，排除 {v['excluded']} 行"
        + ("（原因可重叠，" + causes + "）" if causes else "")
        + f"，实际贡献 {v['contributing']} 行。"
    )
    if v["collapsed_readings"]:
        flow += f"按对象内均值汇总，合并减少 {v['collapsed_readings']} 条。"
    if c.get("replicate_basis"):
        flow += "汇总依据为" + c["replicate_basis"] + "。"
    if c.get("pair_exclusion_basis"):
        flow += "配对处理依据为" + c["pair_exclusion_basis"] + "。"
    if c.get("family_basis"):
        flow += "校正范围依据为" + c["family_basis"] + "。"
    if v["reasons"] and any(":missing" in k or ":invalid" in k for k in v["reasons"]):
        flow += "若观测缺失与数值有关，完整记录不一定代表原人群。"
        excluded = [
            (p["group"], p["other_excluded"], p["raw"])
            for p in v["flow"]
            if p["raw"] and p["group"] in v["order"]
        ]
        if len(excluded) > 1:
            flow += (
                "除重复导入外，各组未参与的行占比为"
                + "、".join(
                    str(k) + " " + str(s) + "/" + str(n) + "（" + format(100 * s / n, ".1f") + "%）"
                    for k, s, n in excluded[:12]
                )
                + "。"
            )
        if any(2 * s >= n for _, s, n in excluded):
            flow += "至少一组有一半或更多原始行未参与，外推前应查明原因。"
    z.append(flow)
    return z


def diagnostics(c, v):
    m = v["method"]
    z = []
    a = v["alpha"]
    u = v["difference_unit"] if m in TWO else v["unit"]
    q = pct(v)
    if m == "paired":
        w = v["pairs"]
        g = v["difference_profile"]
        z.append(
            f"登记 {w['total']} 个对象，按指定顺序两侧各有 {w['valid'][0]}、{w['valid'][1]} 个有效对象，{w['complete']} 个完整对。差值 SD 为 {fmt(g['sd'])} {u}，中位数 {fmt(g['median'])} {u}，四分位区间 {ci([g['q1'], g['q3']])}。"
        )
        if w["gaps"]:
            z.append(
                "失伴按缺失侧列示。"
                + "，".join(
                    key + "（" + "、".join(side + " " + ",".join(why) for side, why in arr.items()) + "）"
                    for key, arr in list(w["gaps"].items())[:15]
                )
                + "。完整对结论只适用于两侧都可测者，全部编号见 facts.json。"
            )
        if v.get("roster"):
            roster = v["roster"]
            z.append(
                f"登记对象逐侧保留已知值，将未知值放到物理上下限 {ci(roster['range'])} {v['unit']}，得到差值界限 {ci(roster['bounds'])} {u}。这是有限名册的可行范围，不是置信区间。"
            )
        z.append(
            "针对配对差检查分布，Shapiro–Wilk p = "
            + pv(v["difference_shapiro"], a)
            + "，两侧不作独立样本方差检验。"
        )
        if g["flag_ids"]:
            z.append("差值超过组内四分位距围栏的对象有 " + "、".join(g["flag_ids"][:10]) + "，主分析保留。")
    if m in TWO:
        if v.get("reading_delta") is not None:
            z.append(
                f"同一批有效对象若改按读数等权，两组均值分别为 {fmt(v['groups'][0]['reading_mean'])}、{fmt(v['groups'][1]['reading_mean'])} {v['unit']}，差值为 {fmt(v['reading_delta'])} {u}。"
                + ("组内读数均衡，两个权重相同。" if v["equal_weights"] else "多次测量的对象权重因此加大。")
            )
            if v.get("weight_driver"):
                b = v["weight_driver"]
                z.append(
                    f"其中 {b['group']} 组 {b['unit']} 占 {b['readings']}/{b['all_readings']} 条读数，等权时权重为 1/{b['units']}。它对差值变化的算术贡献为 {fmt(b['contribution'])} {u}。"
                )
        if "leave_one" in v:
            z.append(
                "逐一留出一个独立单位后，差值范围 "
                + ci(v["leave_one"])
                + " "
                + u
                + "。这是影响诊断，不作区间或删样依据。"
            )
        w = v.get("intersection")
        if w and w["changed"]:
            z.append(
                f"若要求所有指标同时完整，各组仅余 {w['n']} 个对象，差值变为 {fmt(w['estimate'])} {u}。这是不同的纳入人群。"
            )
    if m in {"welch", "student", "anova", "welch_anova", "mannwhitney", "kruskal"}:
        s = (
            "按表序各组 Shapiro–Wilk p 为 "
            + "、".join(pv(g["shapiro_p"], a) for g in v["groups"])
            + "。中位数中心 Levene p = "
            + pv(v.get("levene_p"), a)
            + "。"
        )
        if any(0 < g["n"] < 10 for g in v["groups"]):
            s += "部分组样本很少，诊断检验未检出偏离也不能确认分布形状或等方差。"
        if any(g["shapiro_p"] is not None and g["shapiro_p"] < a for g in v["groups"]):
            s += "分布存在偏离正态的迹象，注意偏态、极端点与小样本近似。"
        if v.get("levene_p") is not None and v["levene_p"] < a:
            s += "存在异方差迹象，合并方差时尤其谨慎。"
        if m in ("welch", "welch_anova"):
            s += "目标为均值差异，Welch 允许各组方差不同。"
        if m in ("anova", "student"):
            s += "等方差依据为 " + c["equal_variance_basis"] + "。"
        z.append(s)
        if v.get("variance_check"):
            b = v["variance_check"]
            z.append(
                f"保持同一均值问题，改用 {METHOD[b['method']]}，F({', '.join(map(fmt, b['df']))}) = {fmt(b['F'])}，p = {pv(b['p'], a)}。"
                + (
                    "两项总体检验的原始判断不同，应复查方差条件。"
                    if (b["p"] < a) != (v["p"] < a)
                    else "两项总体检验的原始判断一致。"
                )
            )
    if m in ASSOC:
        if m == "pearson":
            z.append(
                "检查线性趋势与极端值。完整对中两列 Shapiro–Wilk p 为 "
                + pv(v["x_complete"]["shapiro_p"], a)
                + "、"
                + pv(v["y_complete"]["shapiro_p"], a)
                + "。单变量诊断不能证明联合正态。"
            )
        if m in ("pearson", "spearman") and v.get("estimate") is not None and abs(v["estimate"]) >= 1 - 1e-14:
            z.append(
                "相关系数落在或极接近边界，先查字段是否互为换算、排序是否完全重合。边界处的退化区间不能说明总体关系没有不确定性。"
            )
        if m == "spearman":
            z.append("秩相关刻画单调关系，不要求原值服从正态分布。")
        if c.get("pool_basis"):
            z.append(c["pool_basis"].rstrip("。") + "。")
        if "alternative" in v:
            w = v["alternative"]
            z.append(
                "对相同的完整观测对，使用 "
                + METHOD[w["method"]]
                + " 得 "
                + fmt(w["estimate"])
                + "，两种系数刻画不同的关联。"
            )
        if "decomposition" in v:
            b = v["decomposition"]
            text = f"按 n−1 分摊，总协方差 {fmt(b['total'])} = 组内 {fmt(b['within'])} + 组间 {fmt(b['between'])}（{v['x_unit']} × {u}，显示值有舍入）。"
            if b["within"] * b["between"] < 0:
                text += "组间均值的差异" + (
                    "超过组内同变，改变了合并方向。"
                    if abs(b["between"]) > abs(b["within"])
                    else "抵消了部分组内同变。"
                )
            else:
                text += "组间均值差异和组内同变没有形成反向抵消。"
            z.append(text + "各自扣除组均值后，描述性 r = " + fmt(b["centered_r"]) + "。")
        if v.get("cluster"):
            b = v["cluster"]
            z.append(
                f"按 {'、'.join(b['columns'])} 重抽 {b['n']} 个簇，最大簇含 {b['largest']} 条。有效 {b['valid']}/{b['draws']} 次，种子 {b['seed']}。该区间依赖簇间可交换及独立假设。"
            )
        if "influence" in v:
            b = v["influence"]
            z.append(
                f"逐行留一中有 {b['estimable']}/{b['examined']} 次可估，范围 {ci([b['low'], b['high']])}。改变估计最多的是记录 {b['key']}，留出后为 {fmt(b['without'])}，共 {b['sign_changes']} 次严格变号。"
            )
        if m == "linear" and v.get("max_cook") is not None:
            z.append(
                f"残差 Shapiro–Wilk p = {pv(v.get('residual_shapiro'), a)}。最大 Cook 距离 {fmt(v['max_cook'])}，对应查询第 {v['max_cook_record']} 行。"
            )
        if m == "ols":
            b = v["diagnostics"]
            if v["coefficients"]:
                z.append(
                    table(
                        ["模型项", "系数", "SE", "t", "df", "双侧 p", q + " 区间"],
                        [
                            [
                                t["term"],
                                fmt(t["estimate"]),
                                fmt(t["se"]),
                                fmt(t["t"]),
                                fmt(t["df"]),
                                pv(t["p"], a),
                                ci(t["ci"]),
                            ]
                            for t in v["coefficients"]
                        ],
                    )
                )
                if v["reference"]:
                    z.append(
                        "基准类别为 "
                        + "、".join(k + " = " + str(r) for k, r in v["reference"].items())
                        + "。"
                    )
                z.append("焦点变量以外的系数仅作模型说明。其他系数的普通区间不控制整族错误。")
                if "HC3" in v["covariance_checks"]:
                    t = v["covariance_checks"]
                    z.append(
                        f"同一模型经典 SE = {fmt(t['classic']['se'])}，HC3 SE = {fmt(t['HC3']['se'])}。HC3 允许异方差，不解决非线性、遗漏变量或簇内依赖。"
                    )
                if v["covariance"] == "cluster":
                    z.append(
                        f"按 {b['clusters']} 簇做 CR1 小样本修正，t 参考自由度为簇数减一。"
                        + ("簇数较少，推断可能不稳。" if b.get("few_clusters") else "")
                    )
            if "residual_shapiro" in b:
                z.append(
                    f"残差 Shapiro–Wilk p = {pv(b['residual_shapiro'], a)}，Koenker 方差诊断 p = {pv(b.get('bp_p'), a)}。最大杠杆 {fmt(b['max_leverage'])}，最大 VIF {fmt(max(b['vif'].values()))}。"
                    + ("存在异方差迹象。" if b.get("bp_p") is not None and b["bp_p"] < a else "")
                    + "仍需核对残差图中的曲率和异常点。"
                )
            if "slope_driver" in b:
                z.append(
                    f"Cook 距离最大值 {fmt(b['max_cook'])}（查询第 {b['max_cook_record']} 行）。逐行留一斜率范围 {ci(b['leave_one'])}，影响该斜率最大的是 {b['slope_driver_key']}，留出后为 {fmt(b['slope_without_driver'])}。"
                )
        z.append("观察关联本身不能证明因果。")
    return z


def comparisons(v):
    if not v.get("comparisons"):
        return []
    name = {"tukey": "Tukey–Kramer", "games-howell": "Games–Howell", "holm": "Holm"}[v["posthoc"]]
    kind = "Welch 双侧 t，Holm 校正 p，另列 Bonferroni" if name == "Holm" else name + " 全部组对的校正 p 和"
    notes = [
        f"方向均为前组减后组，单位 {v['difference_unit']}。{kind} 同时 {pct(v)} 区间。总体检验本身不指明哪一对有差异。"
    ]
    rows = []
    for z in v["comparisons"]:
        adj = z.get("adjusted_p", z.get("holm_p"))
        where = (
            "不可估"
            if z["reject"] is None
            else ("前组更高" if z["estimate"] > 0 else "前组更低")
            if z["reject"]
            else "证据不足"
        )
        rows.append(
            [
                "−".join(z["order"]),
                fmt(z["estimate"]),
                fmt(z.get("t")),
                fmt(z.get("df")),
                pv(z["p"], v["alpha"]),
                pv(adj, v["alpha"]),
                ci(z["ci"]),
                ci(z["simultaneous_ci"]),
                where,
            ]
        )
    notes.append(
        table(["对比", "差值", "t", "df", "原始 p", name + " p", "普通区间", "同时区间", "校正判断"], rows)
    )
    if any(t.get("discordance") for t in v["comparisons"]):
        notes.append("Holm 逐步法与 Bonferroni 等分错误率的区间可能给出不同判断。按预定的 Holm 校正 p 解释。")
    return notes


def title_for(v, c):
    m = v["method"]
    y = v["name"]
    g = v.get("group_field")
    if g:
        g = c.get("names", {}).get(g, g)
    if m in ASSOC:
        x = c.get("names", {}).get(v["x"], v["x"])
        gap = " " if m in ("pearson", "spearman") else ""
        return x + " 与 " + y + " 的" + ("分层" if len(v["groups"]) > 1 else "") + gap + METHOD[m]
    if m == "describe":
        return y + " 的" + ("分组" if g else "") + "描述统计"
    if m == "categorical":
        return y + " 的类别分布与 " + g + " 的关系"
    if m in TWO:
        return y + " 的" + ("配对" if m == "paired" else "") + "均值差（" + " − ".join(v["order"]) + "）"
    if m in ("anova", "welch_anova"):
        return "不同 " + g + " 组的 " + y + " 均值有何差异？"
    return y + " 的" + METHOD[m] + " 检验"


def combined(d):
    a, b = d["order"]
    e = d["endpoints"]
    k = sum(t["reject"] is True for t in e)
    who = str(a) + " 相对 " + str(b)
    label = esc(d["family"]) + " " if d["family"] not in ("primary", "endpoints") else ""
    headline = (
        "**"
        + label
        + "联合判断**　"
        + who
        + "，"
        + str(len(e))
        + " 项中有 "
        + str(k)
        + " 项达到 Holm 校正阈值。"
    )
    if any(t["reject"] is None for t in e):
        return headline + "存在不可估项，不能断言全部指标改善。"
    if d["all_favorable"] is None:
        return (
            headline
            + ("尚不足以支持全部指标都有差异。" if k < len(e) else "")
            + "未完整指定各指标的有利方向，不作整体获益判断。"
        )
    rule = "、".join(esc(t["name"]) + ("升高" if t["direction"] == "higher" else "降低") for t in e)
    if d["all_favorable"]:
        return headline + "各项均达到预定的有利方向（" + rule + "），按逐项校正规则支持一并改善。"
    against = [esc(t["name"]) for t in e if not t["favorable"] and t["reject"]]
    if against:
        return (
            headline
            + "预定有利方向为"
            + rule
            + "。"
            + "、".join(against)
            + "有证据指向反向变化，不能判为一并改善。"
        )
    adverse = [esc(t["name"]) for t in e if not t["favorable"]]
    return (
        headline
        + "若要求"
        + rule
        + "且各项 Holm p 均小于 "
        + fmt(d["alpha"])
        + "，证据不足以支持一并改善。"
        + ("、".join(adverse) + "的点估计没有朝预定方向变化。" if adverse else "")
    )


def render(plan, f, configs):
    items = f["items"]
    src = f["source"]
    head = []
    details = []
    alerts = []
    notes = []
    for v, c in zip(items, configs):
        title = v["name"]
        heading = c["id"] + " · " + title + "（" + v["unit"] + "）"
        s = takeaway(v)
        basis = c.get("independence_basis")
        if basis and "条件性估计" in basis:
            grouping = "簇间" if c.get("cluster_by") else "对象间" if c.get("unit_id") else "观测间"
            s = f"暂按{grouping}相互独立，" + s
        v["conclusion"] = s
        head.append("**" + esc(title) + "**　" + esc(s))
        if v["issues"]:
            alerts += ["、".join(v["issues"])]
        details.append("## " + esc(heading))
        if len(items) > 4 or any(v.get("family") == d["family"] for d in f.get("joint", [])):
            details.append(head[-1])
        details += test_line(v) + comparisons(v) + ledger(c, v) + diagnostics(c, v)
        if v["method"] != "categorical":
            eligible = [g for g in v["groups"] if g["n"] >= 4]
            flagtext = (
                "组内 1.5 IQR 围栏标记 " + str(len(v["iqr_flags"])) + " 个分析值，未自动删除。"
                if eligible
                else ""
            )
            if len(eligible) < len(v["groups"]):
                flagtext += "有效数不足 4 的组未作 IQR 标记，需逐点核查。"
            if v["source_keys"]:
                flagtext += (
                    "代表记录 "
                    + "、".join(v["source_keys"][:6])
                    + (" 等。" if len(v["source_keys"]) > 6 else "。")
                )
            if "flag_sensitivity" in v:
                r = v["flag_sensitivity"]
                flagtext += (
                    "仅为敏感性对照，暂去掉"
                    + ("差值异常的完整对" if v["method"] == "paired" else "标记单位")
                    + "后，"
                    + effect_name(v)
                    + " 为 "
                    + fmt(r["estimate"])
                    + "。"
                )
                if r["sign_reversed"]:
                    flagtext += "主估计对这些点的方向敏感。"
            details.append(flagtext)
        if v.get("warnings"):
            details.append("计算警示　" + "。".join(v["warnings"][:3]))
        if v["method"] != "describe":
            notes.append(
                c["design"] + "。" + basis + "。" + f"按预定 α = {fmt(v['alpha'])} 和未舍入结果判断。"
            )
        else:
            notes.append(c["design"] + "。")
        if c.get("notes"):
            details.append(str(c["notes"]))
        if len(items) > 1 and v.get("panel"):
            details.append(f"![{esc(title)}]({v['panel']})")
    name = plan.get("title") or (title_for(items[0], configs[0]) if len(items) == 1 else "各项分析结果")
    if any(e.get("p") is not None for e in items):
        notes.append(
            "区间反映给定设计和模型下的参数不确定性。统计证据不能代替实际意义判断。"
            + ("未给定实用阈值的指标需结合领域尺度判断。" if any("target" not in v for v in items) else "")
        )
    if f.get("error"):
        alerts.append(str(f["error"]))
    if f.get("figure_error"):
        alerts.append("图形未完成，" + str(f["figure_error"]))
    if f.get("contract_errors"):
        alerts.append("交付字段仍需复查，见 verification.json。")
    text = ["# " + esc(name)]
    if alerts:
        text.append("**部分完成**　" + "。".join(alerts[:4]))
    for d in f.get("joint", []):
        text.append(combined(d))
        endpoints = [v for v in items if v.get("family") == d["family"]]
        g, h = d["order"]
        text.append(
            table(
                [
                    "指标",
                    g + " 均值 (n)",
                    h + " 均值 (n)",
                    g + "−" + h,
                    "普通 " + pct(endpoints[0]) + " 区间",
                    "原始 p",
                    "Holm p",
                    "读数等权差",
                ],
                [
                    [
                        v["name"] + " (" + v["unit"] + ")",
                        *[fmt(r["mean"]) + " (" + str(r["n"]) + ")" for r in v["groups"]],
                        fmt(v.get("estimate")) + " " + v["difference_unit"]
                        if v.get("estimate") is not None
                        else "不可估",
                        ci(v["ci"]),
                        pv(v["p"], v["alpha"]),
                        pv(v["holm_p"], v["alpha"]),
                        fmt(v.get("reading_delta")),
                    ]
                    for v in endpoints
                ],
            )
        )
        text.append(
            "各行的区间和读数等权差均按该行的差值单位。"
            + (
                "同一对象的多次读数不能用来增加独立样本数。"
                if any("reading_delta" in v for v in endpoints)
                else "未定义复读对照处以横线表示。"
            )
        )
    if len(head) <= 4:
        if not f.get("joint"):
            text += head
        else:
            for v, line in zip(items, head):
                if not any(v.get("family") == d["family"] for d in f["joint"]):
                    text.append(line)
    else:
        text.append(
            table(
                ["问题", "有效 n", "估计", "原始 p", "Holm p", "区间", "状态"],
                [
                    [
                        v["name"],
                        v["n"],
                        fmt(v.get("estimate")),
                        pv(v.get("p")),
                        pv(v.get("holm_p")),
                        ci(v.get("ci")),
                        v["status"],
                    ]
                    for v in items
                ],
            )
        )
    if f["figure"]:
        text.append("![观测与效应估计](" + f["figure"] + ")")
        if f.get("caption"):
            text.append(f["caption"])
    text += details + ["## 数据来源与复算", *dict.fromkeys(notes)]
    source = [src["basis"] + "。", f"以 {src['source']} 的 {src['n_input']} 条原始查询或文件记录为准。"]
    if src.get("sql"):
        source.append("SQLite 已按只读方式实际查询，SQL、参数、表定义和文件摘要见 sources.json。")
        if "sql" not in plan and "table" not in plan:
            source.append("使用唯一可见数据表 " + configs[0]["table"] + "。")
    if src.get("files", {}).get("dictionary.json"):
        source.append("字典与文件指纹已登记。")
    if src.get("population", {}).get("status") == "matched":
        source.append("与独立名册逐键核对通过。")
    additional = src.get("companion")
    if additional:
        if additional["status"] == "matched":
            by = "、".join(additional["key"])
            source.append(
                f"另按 {by} 自动复核同列文件 {additional['input']}，{additional['matched']} 行、{len(additional['columns'])} 列及记录出现次数一致。未重复入组。数值一致不能证明两份文件来自同批导出。"
            )
        elif additional["status"] == "different":
            source.append(
                f"同列文件 {additional['input']} 与查询结果不一致，未参与计算。若它应是同步导出，请暂停采用结论，按 sources.json 复核缺失键、单位与取值。"
            )
        else:
            source.append(
                "未能完成同列文件的自动核对，原因见 sources.json。若任务要求交叉核验，须先补齐证据。"
            )
    if src.get("mirror"):
        b = src["mirror"]
        by = "按 " + "、".join(b["key"]) + " " if b["key"] else "无标识列，按整行及出现次数"
        source.append(
            f"{by}核对 {b['input']}，{b['matched']} 行、{len(b['columns'])} 列一致，未把镜像重复入组。"
        )
    if src["key"]:
        if "key" not in plan and src.get("sql"):
            source.append(
                "采用数据库声明的主键 " + "、".join(src["key"]) + " 定位记录，主键唯一不能证明观测独立。"
            )
        source.append(f"重复键多出 {src['key_excess']} 行。")
    else:
        source.append("没有指定记录键，查询行号仅作定位，无法确认重复导入。")
    if src["extra_copies"] is not None:
        source.append(f"忽略记录键后，全字段相同的额外记录有 {src['extra_copies']} 行。")
        if src["extra_copies"]:
            source.append(
                "数值相同不等于重复导入，不据此合并不同编号。若存在同源测量，逐行独立区间可能过窄。"
            )
    text.append("".join(source))
    text.append(
        "snapshot.json 保存原值。records.csv 逐行记录去向，analysis.csv 给出每项分析的实际取值和来源，facts.json 保存完整精度和软件版本。使用原始材料运行 "
        + chr(96)
        + "python -B run.py 输入目录 新输出目录"
        + chr(96)
        + " 复算。"
    )
    return "\n\n".join(line.replace("。。", "。") for line in text if line) + "\n"
