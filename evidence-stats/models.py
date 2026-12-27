"""OLS and rank alternatives. No model search, implicit imputation or silent variable selection."""

import math

import numpy as np
from estimate import interval, normal
from scipy import stats


def range_test(arms, v, alpha):
    """Studentized range controls the full all-pairs family, even for displayed subsets."""
    k = len(arms)
    groups = v["order"]
    n = sum(map(len, arms))
    pooled = v["posthoc"] == "tukey"
    denominator = n - k
    valid = min(map(len, arms)) >= 2 and v["F"] is not None
    ssw = v.get("ss_within")
    for row in v["comparisons"]:
        for key in ["holm_p", "discordance", "m", "reject", "simultaneous_ci"]:
            row.pop(key, None)
        row.update(m=k * (k - 1) // 2, adjusted_p=None, simultaneous_ci=[None, None], reject=None)
        if not valid:
            if pooled:
                row.update(p=None, df=None, se=None, t=None, ci=[None, None], standardized=None)
            row["reason"] = "总体条件不足，未计算学生化极差"
            continue
        a, b = [arms[groups.index(g)] for g in row["order"]]
        if pooled:
            se = math.sqrt((ssw / denominator) * (1 / len(a) + 1 / len(b)))
            t = row["estimate"] / se
            row.update(
                t=t,
                se=se,
                df=denominator,
                ci=interval(row["estimate"], se, denominator, alpha),
                p=float(2 * stats.t.sf(abs(t), denominator)),
                reason=None,
            )
        elif row["p"] is None:
            continue
        df = row["df"]
        q = abs(row["t"]) * math.sqrt(2)
        pv = float(stats.studentized_range.sf(q, k, df))
        delta = stats.studentized_range.ppf(1 - alpha, k, df) * row["se"] / math.sqrt(2)
        if not math.isfinite(delta) or not math.isfinite(pv):
            row.update(reason="极差分布数值计算不稳定，未给校正结果")
            continue
        row.update(
            q=q,
            adjusted_p=pv,
            reject=pv < alpha,
            simultaneous_ci=[row["estimate"] - delta, row["estimate"] + delta],
        )


def fit(c, d, v):
    rs = d["rows"]
    n = len(rs)
    x, y = np.array([(r["x"], r["y"]) for r in rs], float).reshape(-1, 2).T
    p = c.get("adjust", [])
    g = c.get("factors", [])
    vals = [x] + [np.array([r["cov"][i] for r in rs]) for i in range(len(p))]
    names = [c["x"]] + p
    reference = {}
    kind = c.get("covariance", "classic")
    v.update(
        x=c["x"],
        x_unit=c["x_unit"],
        estimate=None,
        crude=None,
        se=None,
        p=None,
        df=None,
        ci=[None, None],
        r2=None,
        intercept=None,
        t=None,
        coefficients=[],
        covariance=kind,
        controls=p + g,
        reference=reference,
        effect="OLS slope",
        diagnostics={},
        reason=None,
    )

    def fail(msg):
        v["reason"] = msg

    if len(x) < 3:
        return fail("不足三个完整单位，只保留描述")
    if not np.ptp(x) or not np.ptp(y):
        return fail("自变量或因变量恒定，未作斜率推断")
    v["crude"] = float(stats.linregress(x, y).slope)
    for j, col in enumerate(g):
        levels = sorted({r["cat"][j] for r in rs})
        if len(levels) < 2:
            return fail(col + " 仅有一个类别，指定模型不可辨识")
        if len(levels) > 65:
            return fail("分类项超过 65 个水平，需核对是否误用了编号")
        reference[col] = levels[0]
        for lvl in levels[1:]:
            vals.append(np.array([r["cat"][j] == lvl for r in rs], dtype=float))
            names.append(f"{col}={lvl}")
    k = len(vals) + 1
    if n <= k or k > 200:
        return fail("完整单位不足或模型列数超过本工具上限")
    if len(set(names)) != len(names) or "(Intercept)" in names:
        raise ValueError("ambiguous model term label")
    if any(not np.ptp(a) for a in vals):
        return fail("至少一列协变量为常数，未擅自移除")
    z = np.column_stack(vals)
    means = z.mean(axis=0)
    scales = z.std(axis=0)
    X = np.column_stack([np.ones(n), (z - means) / scales])
    Q, R = np.linalg.qr(X, mode="reduced")
    cond = float(np.linalg.cond(R))
    if not np.isfinite(cond) or cond > 1e10 or np.linalg.matrix_rank(X) < k:
        return fail("模型矩阵秩亏或病态，无法可靠区分各项效应")
    # Work on a centered response. Transform coefficients/covariances back to source units.
    back = np.diag(np.r_[1.0, 1 / scales])
    back[0, 1:] = -means / scales
    A = back @ np.linalg.solve(R, Q.T)
    yc = y - y.mean()
    beta = A @ yc
    beta[0] += y.mean()
    e = yc - Q @ (Q.T @ yc)
    yhat = y - e
    sse = float(e @ e)
    sst = float(yc @ yc)
    resid_df = n - k
    h = (Q * Q).sum(axis=1)
    mse = sse / resid_df
    r2 = 1 - sse / sst
    cuts = 1 - h
    largest = int(np.argmax(h))
    v.update(
        estimate=float(beta[1]),
        intercept=float(beta[0]),
        r2=r2,
        adjusted_r2=1 - (1 - r2) * (n - 1) / resid_df,
        residual_df=resid_df,
        model_df=k - 1,
        rmse=math.sqrt(sse / n),
    )
    dg = v["diagnostics"]
    dg.update(
        condition_scaled=cond,
        max_leverage=float(h[largest]),
        leverage_record=rs[largest]["record"],
        leverage_threshold=2 * k / n,
        vif={name: float(n * scales[j] ** 2 * (A[j + 1] @ A[j + 1])) for j, name in enumerate(names)},
    )
    d["fitted"] = yhat
    d["residual"] = e
    d["leverage"] = h
    d["partial_x"] = x.copy()
    d["partial_y"] = y.copy()
    if k > 2:
        other = np.delete(X, 1, axis=1)
        U = np.linalg.qr(other, mode="reduced")[0]
        d["partial_x"] = (x - x.mean()) - U @ (U.T @ (x - x.mean()))
        d["partial_y"] = yc - U @ (U.T @ yc)
    if sse <= sst * (np.finfo(float).eps * max(n, k) * 12) ** 2:
        return fail("拟合剩余变异低于数值分辨率，系数仅作描述")
    dg["residual_shapiro"] = normal(e)
    dg["spread_rho"] = (
        float(stats.spearmanr(np.abs(e), yhat)[0]) if np.ptp(yhat) and np.ptp(np.abs(e)) else None
    )
    # Koenker's studentized Breusch-Pagan statistic, using the same nonconstant regressors.
    ee = e**2 - mse * resid_df / n
    if np.ptp(ee) and ee @ ee > 0:
        lm = float(n * min(1.0, np.sum((Q.T @ ee) ** 2) / (ee @ ee)))
        dg.update(bp_lm=lm, bp_df=k - 1, bp_p=float(stats.chi2.sf(lm, k - 1)))
    df = resid_df
    classical = mse * (A @ A.T)
    d["cook"] = np.full(n, np.nan)
    covs = {"classic": classical}
    if min(cuts) > 1e-10:
        cook = (e**2 / (k * mse)) * h / cuts**2
        d["cook"] = cook
        i = int(np.argmax(cook))
        changes = A[1] * e / cuts
        j = int(np.argmax(np.abs(changes)))
        omit = beta[1] - changes
        dg.update(
            max_cook=float(cook[i]),
            max_cook_record=rs[i]["record"],
            cook_over_4n=int(sum(cook > 4 / n)),
            slope_driver=rs[j]["record"],
            slope_without_driver=float(omit[j]),
            leave_one=[float(omit.min()), float(omit.max())],
        )
        ac = A * (e / cuts)
        covs["HC3"] = ac @ ac.T
    if kind == "cluster":
        blocks = [r["block"] for r in rs]
        lookup = {b: j for j, b in enumerate(sorted(set(blocks)))}
        ng = len(lookup)
        dg["clusters"] = ng
        if ng < 2:
            return fail("独立簇不足两个，无法估计簇稳健标准误")
        D = np.zeros((ng, k))
        np.add.at(D, [lookup[b] for b in blocks], (A * e).T)
        covs["cluster"] = (ng / (ng - 1)) * ((n - 1) / resid_df) * (D.T @ D)
        df = ng - 1
        if ng < 30:
            dg["few_clusters"] = True
    if kind not in covs:
        return fail("存在杠杆值接近 1 的记录，HC3 不可估")
    se = np.sqrt(np.maximum(np.diag(covs[kind]), 0))
    v["df"] = df

    def line(label, b, s, f):
        if not math.isfinite(s) or s <= np.finfo(float).eps * abs(b):
            return dict(term=label, estimate=b, se=None, t=None, p=None, ci=[None, None], df=f)
        t = b / s
        return dict(
            term=label,
            estimate=b,
            se=s,
            t=t,
            p=float(2 * stats.t.sf(abs(t), f)),
            ci=interval(b, s, f, c["alpha"]),
            df=f,
        )

    v["coefficients"] = [
        line(label, float(b), float(s), df) for label, b, s in zip(["(Intercept)"] + names, beta, se)
    ]
    v["covariance_checks"] = {
        z: line(
            c["x"], float(beta[1]), math.sqrt(max(0, float(cv[1, 1]))), df if z == "cluster" else resid_df
        )
        for z, cv in covs.items()
    }
    v.update({t: v["coefficients"][1][t] for t in ["se", "t", "p", "ci"]})
    v["ci_method"] = "OLS " + kind + " t"
    if v["se"] is None:
        fail("指定方差估计退化，仅保留系数")


def rank_two(c, arms, v):
    a, b = arms
    v.update(
        estimate=None,
        p=None,
        U=None,
        ci=[None, None],
        df=None,
        reason=None,
        effect="rank-biserial, first vs second",
        ci_method="within-group percentile bootstrap",
        seed=c["seed"],
    )
    if min(len(a), len(b)) < 2 or not np.ptp(np.r_[a, b]):
        v["reason"] = "至少一组少于两例或所有记录相同"
        return
    m, n = len(a), len(b)
    ties = len(set(np.r_[a, b])) < m + n
    mode = "exact" if not ties and min(m, n) <= 8 and m * n < 25000 else "asymptotic"
    u, p = stats.mannwhitneyu(a, b, alternative="two-sided", method=mode, use_continuity=True)
    v.update(
        U=float(u),
        p=float(p),
        estimate=2 * u / (m * n) - 1,
        probability_superiority=u / (m * n),
        ties=ties,
        p_method=mode,
    )
    rng = np.random.default_rng(c["seed"])
    samples = []
    batch = max(1, min(128, 250000 // (m + n)))
    for start in range(0, 2000, batch):
        size = min(2000 - start, batch)
        r = stats.rankdata(np.c_[rng.choice(a, (size, m)), rng.choice(b, (size, n))], axis=1)
        samples.extend(2 * (r[:, :m].sum(axis=1) - m * (m + 1) / 2) / (m * n) - 1)
    if np.ptp(samples) == 0 or min(m, n) < 4:
        v["reason"] = "组太小或重抽退化，未给秩效应区间"
    else:
        v["ci"] = np.quantile(samples, [c["alpha"] / 2, 1 - c["alpha"] / 2]).tolist()


def categorical(c, d, v):
    """Contingency counts, transparent sparse-cell fallback. No ranking of category codes."""
    names = d["categories"]
    counts = np.zeros((len(d["order"]), len(names)), int)
    for r in d["rows"]:
        counts[d["order"].index(r["group"]), int(r["y"])] += 1
    v.update(
        categories=names,
        table=counts.tolist(),
        estimate=None,
        p=None,
        df=None,
        ci=[None, None],
        effect="Cramer V",
        chi2=None,
        ci_method=None,
        reason=None,
    )
    for g, row in zip(v["groups"], counts):
        for key in ("mean", "sd", "q1", "median", "q3", "iqr", "min", "max", "skewness", "shapiro_p"):
            g.pop(key, None)
        g["counts"] = row.tolist()
        g["proportions"] = (row / row.sum()).tolist() if row.sum() else [None] * len(row)
    if min(counts.shape) < 2 or (counts.sum(axis=1) == 0).any() or (counts.sum(axis=0) == 0).any():
        v["reason"] = "缺少可比较的行或列，保留各类别频数"
        return
    chi, p, df, ex = stats.chi2_contingency(counts, correction=False)
    sparse = ex.min() < 1 or np.mean(ex < 5) > 0.2
    v.update(
        estimate=math.sqrt(chi / (counts.sum() * (min(counts.shape) - 1))),
        expected=ex.tolist(),
        chi2=chi,
        df=int(df),
        p_chi2=p,
        sparse=bool(sparse),
        p_method="Pearson chi2 uncorrected",
        p=float(p),
    )
    if counts.shape == (2, 2):
        _, p_fisher = stats.fisher_exact(counts, alternative="two-sided")
        if sparse:
            v.update(p_method="Fisher exact two-sided", p=float(p_fisher))
        # Difference in proportions for the first text-sorted category, Newcombe score CI.
        from scipy.stats import binomtest

        n = counts.sum(axis=1)
        a, b = counts[:, 0] / n
        l1, h1 = binomtest(int(counts[0, 0]), int(n[0])).proportion_ci(1 - c["alpha"], method="wilson")
        l2, h2 = binomtest(int(counts[1, 0]), int(n[1])).proportion_ci(1 - c["alpha"], method="wilson")
        v.update(
            event=names[0],
            difference=float(a - b),
            difference_ci=[
                float(a - b - math.hypot(a - l1, h2 - b)),
                float(a - b + math.hypot(h1 - a, b - l2)),
            ],
            fisher_p=float(p_fisher),
            difference_ci_method="Newcombe-Wilson",
        )
    elif sparse:
        v.update(reason="列联表稀疏，卡方近似仅供诊断，主 p 留空，需按设计精确或模拟推断", p=None)
    if min(counts.sum(axis=1)) >= 5:
        rng = np.random.default_rng(c["seed"])
        reps = np.stack([rng.multinomial(row.sum(), row / row.sum(), size=2000) for row in counts], axis=1)
        reps = reps[(reps.sum(axis=1) > 0).all(axis=1)]
        if len(reps) >= 1800:
            expected = reps.sum(axis=2, keepdims=True) * reps.sum(axis=1, keepdims=True) / counts.sum()
            z = np.sqrt(
                np.sum((reps - expected) ** 2 / expected, axis=(1, 2))
                / (counts.sum() * (min(counts.shape) - 1))
            )
            if np.ptp(z) > 0:
                v.update(
                    ci=np.quantile(z, [c["alpha"] / 2, 1 - c["alpha"] / 2]).tolist(),
                    ci_method="stratified bootstrap",
                    valid_bootstrap=len(z),
                )
