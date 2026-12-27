"""Prespecified contrasts. Independent n comes from rows.py."""

import itertools
import math

import numpy as np
from scipy import stats


def normal(a):
    if len(a) < 3 or len(a) > 5000 or np.ptp(a) == 0:
        return None
    return float(stats.shapiro(a).pvalue)


def interval(est, se, df, alpha):
    half = float(stats.t.isf(alpha / 2, df)) * se
    return [est - half, est + half]


def unresolved_pairs(a, b):
    """A shared difference fits every pair within floating point resolution."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    diff = a - b
    # Use local spacings, never a fixed tolerance in measurement units.
    err = np.spacing(np.abs(a)) + np.spacing(np.abs(b)) + np.spacing(np.abs(diff))
    return bool(np.max(diff - err) <= np.min(diff + err))


def contrast(a, b, alpha, paired=False, pooled=False):
    na, nb = len(a), len(b)
    if min(na, nb) < 2:
        raise ValueError("need at least two observations per arm")
    delta = math.fsum(a - b) / na if paired else math.fsum(a) / na - math.fsum(b) / nb
    if paired:
        if unresolved_pairs(a, b):
            raise ValueError("zero variance of paired differences or variation below numeric precision")
        sd = float(np.std(a - b, ddof=1))
        se, df = sd / math.sqrt(na), na - 1
    else:
        # Subtracting the rounded mean of three identical values such as
        # 0.1 can produce a positive "variance" for an exactly constant arm.
        va, vb = (float(z.var(ddof=1)) if np.ptp(z) else 0.0 for z in (a, b))
        aa, bb = va / na, vb / nb
        if not 0 < aa + bb < math.inf:
            raise ValueError("no estimable standard error")
        se = math.sqrt(aa + bb)
        if 1e-145 < aa + bb < 1e145:
            df = (aa + bb) ** 2 / (aa**2 / (na - 1) + bb**2 / (nb - 1))
        else:
            df = 1 / ((aa / (aa + bb)) ** 2 / (na - 1) + (bb / (aa + bb)) ** 2 / (nb - 1))
        sd = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))
        if pooled:
            se = sd * math.sqrt(1 / na + 1 / nb)
            df = na + nb - 2
    if not se:
        raise ValueError("zero variance of paired differences")
    t = delta / se
    return dict(
        effect="mean difference",
        estimate=delta,
        se=se,
        t=t,
        df=df,
        standardized_type="dz" if paired else "pooled Cohen d",
        standardized=delta / sd,
        p=float(2 * stats.t.sf(abs(t), df)),
        ci=interval(delta, se, df, alpha),
    )


def spearman_test(x, y, c, res):
    """Under independent exchangeable pairings, compare absolute centered rank products."""
    mode = c.get("p_method", "asymptotic")
    n = len(x)
    if mode == "asymptotic":
        if n <= 500:
            res["calibration_note"] = (
                "Asymptotic p may be unreliable. Review design and exchangeability before using permutations."
            )
        return
    basis = c.get("permutation_basis")
    if mode not in ("exact", "monte_carlo") or not basis or len(res["order"]) != 1:
        raise ValueError("permutation needs prespecified exchangeability and a single unblocked sample")
    # Twice the centered average ranks are integers even with ties.
    a = (2 * stats.rankdata(x) - (n + 1)).astype("int64")
    b = (2 * stats.rankdata(y) - (n + 1)).astype("int64")
    if n > 100000:
        raise ValueError("review permutation cost and arithmetic range")
    observed = abs(int(a @ b))
    if mode == "exact":
        if n > 9:
            raise ValueError("exact pairing enumeration is capped at nine items")
        m = math.factorial(n)
        aa, bb = a.tolist(), b.tolist()
        hits = sum(abs(sum(i * j for i, j in zip(aa, arr))) >= observed for arr in itertools.permutations(bb))
        p = hits / m
    else:
        m = c.get("permutations", 9999)
        if type(m) != int or not 999 <= m <= 1000000 or m * n > 100000000:
            raise ValueError("check Monte Carlo budget")
        rng = np.random.default_rng(c.get("seed", 417))
        hits = sum(abs(int(a @ rng.permutation(b))) >= observed for i in range(m))
        p = (hits + 1) / (m + 1)
    res.update(
        p=p,
        p_method=mode,
        calibration=dict(
            tail="absolute rho, ties included",
            extreme=hits,
            permutations=m,
            exchangeability=basis,
            correction="none" if mode == "exact" else "plus one",
        ),
    )


def welch_global(arrays):
    if any(np.ptp(a) == 0 for a in arrays):
        raise ValueError("Welch weights undefined at zero variance")
    k = len(arrays)
    ns = np.array(list(map(len, arrays)))
    w = ns / np.array([a.var(ddof=1) for a in arrays])
    m = np.array([a.mean() for a in arrays])
    b = sum((1 - w / w.sum()) ** 2 / (ns - 1))
    f = sum(w * (m - np.average(m, weights=w)) ** 2) / (k - 1) / (1 + 2 * (k - 2) * b / (k * k - 1))
    df2 = (k * k - 1) / (3 * b)
    return dict(F=f, df=[k - 1, df2], p=stats.f.sf(f, k - 1, df2))


def conditional_mean(values):
    return math.fsum(values) / len(values) if len(values) else None


def effect(arms, alpha, method):
    """Keep descriptions when variance is not sufficient for a t interval."""
    a, b = arms
    out = dict(
        estimate=None, t=None, df=None, p=None, ci=[None, None], se=None, standardized=None, reason=None
    )
    if not len(a) or not len(b):
        out["reason"] = "至少一组无有效分析值"
        return out
    paired = method == "paired"
    delta = conditional_mean(a - b) if paired else conditional_mean(a) - conditional_mean(b)
    out.update(estimate=delta)
    if min(len(a), len(b)) < 2:
        out["reason"] = "每组或完整配对数不足 2"
        return out
    try:
        out.update(contrast(a, b, alpha, paired, method == "student"))
    except ValueError:
        out["reason"] = "配对差变异为零或低于读数分辨率" if paired else "两组均无可估的组内变异"
        return out
    if paired:
        dif = a - b
        omit = (math.fsum(dif) - dif) / (len(a) - 1)
    else:
        omit = np.r_[
            (math.fsum(a) - a) / (len(a) - 1) - conditional_mean(b),
            conditional_mean(a) - (math.fsum(b) - b) / (len(b) - 1),
        ]
    out["leave_one"] = [float(min(omit)), float(max(omit))]
    return out


def standardized_interval(c, arms, v):
    """Infer the standardized population contrast only under its matching model.
    The original-scale interval and the prespecified test remain primary.
    """
    a, b = arms
    m = v["method"]
    n, k = len(a), len(b)
    v.update(standardized_ci=[None, None], standardized_ci_method=None, standardized_note=None)
    if v["standardized"] is None:
        return
    alpha = v["alpha"]
    if m in ("paired", "student"):
        from scipy.optimize import brentq
        from scipy.special import gammaln, nctdtrinc

        t, df = float(v["t"]), int(v["df"])
        if m == "student":
            j = math.exp(gammaln(df / 2) - 0.5 * math.log(df / 2) - gammaln((df - 1) / 2))
            v.update(hedges_g=j * v["standardized"], correction_J=j)
        scale = math.sqrt(1 / n if m == "paired" else 1 / n + 1 / k)
        # T | delta is noncentral t with noncentrality delta / scale.
        # F(t | delta) decreases with delta. Check both fitted tail areas.
        try:
            if abs(t) > 1e4:
                raise ValueError("extreme t")
            limits = []
            for p in (1 - alpha / 2, alpha / 2):

                def residual(ncp):
                    return stats.nct.cdf(t, df, ncp) - p

                # Start near the inverse estimate. Bracketing extremely remote
                # opposite tails can send nct.cdf outside its numeric domain.
                guess = float(nctdtrinc(df, p, t))
                if not math.isfinite(guess):
                    raise ValueError("noncentral t did not converge")
                step = max(0.02, abs(guess) * 0.01)
                for _ in range(5):
                    if residual(guess - step) >= 0 >= residual(guess + step):
                        break
                    step *= 2
                root = brentq(residual, guess - step, guess + step, xtol=1e-11)
                if not abs(residual(root)) <= min(2e-8, alpha / 1000):
                    raise ValueError("unreliable tail probability")
                limits.append(float(root * scale))
            if not limits[0] < limits[1]:
                raise ValueError("unresolved limits")
            v.update(standardized_ci=limits, standardized_ci_method="noncentral t, equal tails")
        except (ArithmeticError, RuntimeError, ValueError):
            v["standardized_note"] = "非中心 t 的区间反演未通过精度检查"
        return

    # Welch does not assume a common population SD. The observed sample-size
    # weights define a descriptive pooled scale, not a common-SD parameter.
    if min(n, k) < 10 or min(np.ptp(a), np.ptp(b)) == 0 or n + k > 20000:
        v["standardized_note"] = "组内不足 10 个单位、存在常数组或超出重抽预算"
        return
    rng = np.random.default_rng(c["seed"])
    # Reversing the contrast should also reverse the computed endpoints.
    vals = []
    X, Y = sorted(zip(v["order"], arms), key=lambda pair: pair[0])
    sign = 1 if X[0] == v["order"][0] else -1
    x, y = np.sort(X[1]), np.sort(Y[1])
    block = max(1, min(128, 250000 // (n + k)))
    for i in range(0, 2000, block):
        size = min(block, 2000 - i)
        l = rng.choice(x, (size, len(x)))
        r = rng.choice(y, (size, len(y)))
        variance = (l.var(axis=1, ddof=1) * (len(x) - 1) + r.var(axis=1, ddof=1) * (len(y) - 1)) / (n + k - 2)
        good = (np.ptp(l, axis=1) > 0) | (np.ptp(r, axis=1) > 0)
        good &= (variance > 0) & np.isfinite(variance)
        vals.extend(sign * (l.mean(axis=1) - r.mean(axis=1))[good] / np.sqrt(variance[good]))
    v.update(standardized_bootstrap_valid=len(vals), standardized_seed=c["seed"])
    if len(vals) < 1900 or not np.isfinite(vals).all() or not np.ptp(vals):
        v["standardized_note"] = "组内重抽退化或无效比例过高"
        return
    limits = np.quantile(vals, [alpha / 2, 1 - alpha / 2]).tolist()
    if not limits[0] < limits[1]:
        v["standardized_note"] = "组内重抽的百分位区间退化"
        return
    v.update(
        standardized_ci=limits,
        standardized_ci_method="descriptive pooled d, within-arm percentile bootstrap",
    )


def adjust(items, alpha):
    """Planned m is invariant. A missing hypothesis contributes no rejection."""
    m = len(items)
    seq = sorted((item["p"], i) for i, item in enumerate(items) if item["p"] is not None)
    running = 0
    for v in items:
        v.update(m=m, holm_p=None, simultaneous_ci=[None, None], reject=None, discordance=None)
    for position, (p, i) in enumerate(seq):
        v = items[i]
        running = min(1.0, max(running, (m - position) * p))
        v.update(holm_p=running, reject=bool(running < alpha))
        if v.get("se") is not None:
            low, high = interval(v["estimate"], v["se"], v["df"], alpha / m)
            v.update(simultaneous_ci=[low, high], discordance=bool((low > 0 or high < 0) != v["reject"]))


def audit_target(v, threshold):
    """Ordinary two-sided interval, as prespecified by the calling study."""
    if not threshold:
        return
    size, direction = threshold["absolute"], threshold["direction"]
    if (
        type(size) not in (float, int)
        or not size > 0
        or not threshold.get("basis")
        or direction not in ("increase", "decrease", "absolute")
    ):
        raise ValueError("practical_difference needs positive absolute, increase/decrease/absolute and basis")
    lo, hi = v["ci"]
    met = None
    if lo is not None:
        met = (
            lo > size
            if direction == "increase"
            else hi < -size
            if direction == "decrease"
            else lo > size or hi < -size
        )
    v.update(target=threshold, target_met=None if met is None else bool(met))


def weighting(d, v):
    """An exact change of weights, holding the set of eligible units fixed.
    Center within each arm so contributions do not depend on the choice of origin.
    """
    links = d["log"]["unit_links"]
    means = []
    changes = []
    for sign, g in zip((1, -1), v["groups"]):
        group = g["group"]
        selected = [t for t in links if t["group"] == group]
        n = g["contributing"]
        means.append(math.fsum(len(t["records"]) * coordinate(d, t) for t in selected) / n if n else None)
        for t in selected:
            r = len(t["records"])
            weight = r / n
            shift = sign * (weight - 1 / len(selected)) * (coordinate(d, t) - g.get("centered", g)["mean"])
            changes.append(
                dict(
                    unit=t["unit"],
                    group=group,
                    y=t["value"],
                    readings=r,
                    all_readings=n,
                    units=len(selected),
                    equal=1 / len(selected),
                    weighted=weight,
                    contribution=shift,
                )
            )
    v.update(reading_delta=None, reversed=None, weight_change=None, weight_driver=None, equal_weights=None)
    if None in means:
        return
    other = means[0] - means[1]
    expected = other - v["estimate"]
    scale = max(1, max(abs(coordinate(d, t)) for t in links))
    if not math.isclose(
        expected, math.fsum(t["contribution"] for t in changes), rel_tol=1e-9, abs_tol=2e-14 * scale
    ):
        raise ArithmeticError("change in weighting could not be reconciled")
    top = max(changes, key=lambda t: (abs(t["contribution"]), t["group"], t["unit"]))
    # The number of readings may be constant within each arm but different across arms.
    balanced = all(t["readings"] * t["units"] == t["all_readings"] for t in changes)
    v.update(
        reading_delta=other,
        reversed=bool(v["estimate"] * other < 0),
        equal_weights=balanced,
        weight_change=expected,
        weight_driver=top if abs(top["contribution"]) > 2e-14 * scale else None,
    )
    d["log"]["weight_decomposition"] = changes


def full_range(c, d):
    """Finite cohort, no distribution assumption. Retain observed sides of incomplete pairs."""
    lo, hi = c["roster_range"]
    if not c.get("range_basis") or any(type(z) not in (float, int) for z in (lo, hi)) or not lo < hi:
        raise ValueError("roster_range needs an ordered, known finite range with range_basis")
    info = d["log"]
    if any(g not in d["order"] or not u for _, g, u, *_ in info["record_map"]):
        raise ValueError("resolve missing unit or group before computing roster bounds")
    series = {g: {} for g in d["order"]}
    for v in info["available"]:
        if not lo <= v["value"] <= hi:
            raise ValueError("observed unit mean outside declared roster range")
        series[v["group"]][v["unit"]] = coordinate(d, v)
    denominators = []
    limits = [lo, hi]
    if "origin" in d:
        from decimal import Decimal

        limits = [float(Decimal(str(z)) - Decimal(d["origin"])) for z in limits]
    parts = []
    for g in d["order"]:
        ids = {u for _, h, u, *_ in info["record_map"] if h == g or c["method"] == "paired"}
        if not ids:
            return None
        n = len(ids)
        denom_unknown = n - len(series[g])
        averages = [(math.fsum(series[g].values()) + denom_unknown * z) / n for z in limits]
        parts.append(averages)
        denominators.append(dict(group=g, n=n, unobserved=denom_unknown))
    return dict(
        range=[lo, hi],
        basis=c["range_basis"],
        groups=denominators,
        bounds=[parts[0][0] - parts[1][1], parts[0][1] - parts[1][0]],
    )


def multi(c, v, arms):
    k = len(arms)
    n = sum(map(len, arms))
    m = c["method"]
    alpha = c["alpha"]
    names = v["order"]
    v.update(
        df=None,
        p=None,
        estimate=None,
        F=None,
        eta2=None,
        ci=[None, None],
        ci_method=None,
        posthoc=c.get("posthoc", "holm"),
    )
    if m == "kruskal":
        if min(map(len, arms)) < 2 or not np.ptp(np.concatenate(arms)):
            v.update(reason="观测数或总体变异不足", H=None)
            return
        h, p = stats.kruskal(*arms)
        v.update(H=h, p=p, df=k - 1, estimate=(h - k + 1) / (n - k), effect="(H−k+1)/(N−k)")
        return
    if min(map(len, arms)) < 2:
        v["reason"] = "部分预定组少于 2 个单位，总体检验不可估"
    else:
        grand = conditional_mean(np.concatenate(arms))
        ssb = math.fsum(len(a) * (conditional_mean(a) - grand) ** 2 for a in arms)
        ssw = math.fsum(float(np.sum((a - conditional_mean(a)) ** 2)) for a in arms if np.ptp(a))
        if ssb + ssw:
            v["eta2"] = ssb / (ssb + ssw)
        if m == "anova" and ssw:
            f = ssb / (k - 1) / (ssw / (n - k))
            v.update(F=f, df=[k - 1, n - k], p=stats.f.sf(f, k - 1, n - k))
        elif m == "welch_anova" and all(np.ptp(a) for a in arms):
            v.update(welch_global(arms))
        else:
            v["reason"] = "组内变异不足，无法计算指定总体检验"
        v["estimate"] = v["eta2"]
        if v["eta2"] is not None:
            v.update(effect="descriptive eta squared", ss_between=ssb, ss_within=ssw)
            if n > k and ssw:
                ms = ssw / (n - k)
                v["omega2"] = (ssb - (k - 1) * ms) / (ssb + ssw + ms)
            # Descriptive variance share at observed group proportions, not a CI for F.
            if min(map(len, arms)) >= 4:
                rng = np.random.default_rng(c["seed"])
                z = []
                batch = max(1, min(200, 360000 // n))
                for start in range(0, 2000, batch):
                    count = min(batch, 2000 - start)
                    sampled = [rng.choice(a, (count, len(a))) for a in arms]
                    mu = [a.mean(axis=1) for a in sampled]
                    gr = sum(b * len(a) for b, a in zip(mu, arms)) / n
                    bss = sum(len(a) * (b - gr) ** 2 for b, a in zip(mu, arms))
                    wss = sum(((a - b[:, None]) ** 2).sum(axis=1) for b, a in zip(mu, sampled))
                    valid = (bss + wss) > 0
                    z.extend(bss[valid] / (bss + wss)[valid])
                v.update(valid_bootstrap=len(z), seed=c["seed"])
                if len(z) >= 1800 and np.ptp(z) > 0:
                    v.update(
                        ci=np.quantile(z, [alpha / 2, 1 - alpha / 2]).tolist(),
                        ci_method="stratified percentile bootstrap",
                    )
    v["comparisons"] = []
    if c.get("pairwise", True):
        pairs = c.get("contrasts", list(itertools.combinations(names, 2)))
        seen = set()
        for pair in pairs:
            if len(pair) != 2 or len(set(pair)) != 2 or set(pair) - set(names) or frozenset(pair) in seen:
                raise ValueError(
                    "planned comparisons require two distinct named groups, once per unordered pair"
                )
            seen.add(frozenset(pair))
            result = effect([arms[names.index(g)] for g in pair], alpha, "welch")
            result["order"] = list(pair)
            v["comparisons"].append(result)
        adjust(v["comparisons"], alpha)
        if v["posthoc"] != "holm":
            from models import range_test

            range_test(arms, v, alpha)


def association(x, y, method):
    if len(x) < 3:
        return None, "无完整观测对" if not len(x) else "不足 3 个有效观测对"
    if not np.ptp(x) or not np.ptp(y):
        return None, "变量恒定，无从判断方向"
    if method == "spearman":
        x, y = stats.rankdata(x), stats.rankdata(y)
    if method == "linear":
        return float(stats.linregress(x, y).slope), None
    return float(np.corrcoef(x, y)[0, 1]), None


def blocks(c, d, x, y):
    """Draw whole clusters with replacement. Frequencies exactly reproduce tied ranks."""
    keys = [r["block"] for r in d["rows"]]
    lookup = {k: i for i, k in enumerate(sorted(set(keys)))}
    k = len(lookup)
    ids = np.asarray([lookup[z] for z in keys], dtype=int)
    counts = np.bincount(ids)
    seed = c.get("seed", 417)
    out = dict(
        columns=c["cluster_by"],
        basis=c["cluster_basis"],
        n=k,
        singletons=int(sum(counts == 1)),
        largest=int(max(counts, default=0)),
        seed=seed,
        valid=0,
        draws=0,
        ci=[None, None],
        reason=None,
    )
    if k < 20:
        out["reason"] = "可重抽的簇少于本流程设定的 20 个，未报整簇区间"
        return out
    if not (np.ptp(x) and np.ptp(y)):
        out["reason"] = "缺少变异，未报整簇区间"
        return out
    rng = np.random.default_rng(seed)
    rank = c["method"] == "spearman"
    if rank:
        x, y = (np.unique(z, return_inverse=True)[1].reshape(-1) for z in (x, y))
    sampled = []

    def center(values):
        if rank:
            tally = np.bincount(values, weights=w)
            return (np.cumsum(tally) - tally * 0.5 - 0.5 * w.sum())[values]
        return values - np.average(values, weights=w)

    for _ in range(2000):
        w = np.bincount(rng.integers(k, size=k), minlength=k)[ids].astype(float)
        a, b = center(x), center(y)
        denom = math.sqrt(float(w @ (a * a))) * math.sqrt(float(w @ (b * b)))
        if denom > 0:
            sampled.append(float(np.clip((w @ (a * b)) / denom, -1, 1)))
    out.update(draws=2000, valid=len(sampled))
    t = c["alpha"] / 2
    if len(sampled) >= 1800:
        out.update(ci=np.quantile(sampled, [t, 1 - t]).tolist())
    else:
        out["reason"] = "整簇重抽有效次数不足 1800/2000，未报区间"
    return out


def correlate(c, d, v):
    x, y = np.array([(r["x"], r["y"]) for r in d["rows"]], float).reshape(-1, 2).T
    method = c["method"]
    alpha = c["alpha"]
    n = len(x)
    group = np.array([r["group"] for r in d["rows"]], dtype=object)
    a, b = x.copy(), y.copy()
    between = []
    xm, ym = conditional_mean(x), conditional_mean(y)
    for z in v["groups"]:
        take = group == z["group"]
        xx, yy = x[take], y[take]
        r, reason = association(xx, yy, method)
        z.update(association=r, reason=reason, mean_x=conditional_mean(xx))
        if len(xx):
            a[take] = xx - z["mean_x"] if np.ptp(xx) else 0.0
            b[take] = yy - z["mean"] if np.ptp(yy) else 0.0
            between.append(len(xx) * (z["mean_x"] - xm) * (z["mean"] - ym))
            if n > 1 and method == "pearson" and len(v["groups"]) > 1:
                z["between_contribution"] = between[-1] / (n - 1)
                z["within_contribution"] = float(a[take] @ b[take]) / (n - 1)
    est, reason = association(x, y, method)
    v.update(estimate=est, reason=reason, p=None, ci=[None, None], df=None, x=c["x"], x_unit=c["x_unit"])
    if c.get("cluster_by"):
        v["cluster"] = blocks(c, d, x, y)
    if reason:
        return
    if method == "pearson" and len(v["groups"]) > 1:
        within = float((a @ b) / (n - 1))
        inter = math.fsum(between) / (n - 1)
        cv = float(np.cov(x, y)[0, 1])
        if not np.isclose(within + inter, cv, rtol=1e-9, atol=1e-10 * max(1, abs(within), abs(inter))):
            raise ArithmeticError("within/between covariance failed to reconcile")
        centered = association(a, b, method)[0]
        v.update(
            decomposition=dict(
                within=within, between=inter, total=cv, centered_r=centered, mean_x=xm, mean_y=ym
            )
        )
        present = [g for g in v["groups"] if g["n"]]
        if len(present) > 1:
            driver = max(present, key=lambda g: abs(g["between_contribution"]))
            if abs(driver["between_contribution"]) > 0:
                v["decomposition"]["largest_group"] = driver["group"]
    if n < 4:
        v.update(reason="仅给描述，区间与推断至少需 4 对")
        return
    if method == "linear":
        reg = stats.linregress(x, y)
        residual = y - (x * reg.slope + reg.intercept)
        if not reg.stderr or abs(reg.rvalue) == 1:
            v.update(reason="拟合无可辨剩余变异，保留斜率描述", intercept=reg.intercept, r2=reg.rvalue**2)
            return
        sxx = (x - x.mean()) @ (x - x.mean())
        h = 1 / n + (x - x.mean()) ** 2 / sxx
        cook = (residual**2 / (2 * (residual @ residual) / (n - 2))) * h / np.maximum(1 - h, 1e-15) ** 2
        v.update(
            intercept=reg.intercept,
            r2=reg.rvalue**2,
            p=reg.pvalue,
            df=n - 2,
            t=reg.slope / reg.stderr,
            se=reg.stderr,
            ci=interval(est, reg.stderr, n - 2, alpha),
            ci_method="OLS t",
            residual_shapiro=normal(residual),
            max_cook=float(max(cook)),
            max_cook_record=d["rows"][int(np.argmax(cook))]["record"],
        )
    elif method == "pearson":
        est, p = stats.pearsonr(x, y)
        gap = stats.norm.isf(alpha / 2) / math.sqrt(n - 3)
        interval_z = (
            np.tanh(np.arctanh(est) + np.array([-gap, gap])).tolist() if abs(est) < 1 else [float(est)] * 2
        )
        v.update(estimate=est, p=p, df=n - 2, ci=interval_z, ci_method="Fisher z")
    else:
        rho, p = stats.spearmanr(x, y)
        v.update(
            estimate=rho,
            p=p,
            p_method="asymptotic",
            seed=c.get("seed", 417),
            ci_method="paired rows bootstrap, percentile",
        )
        spearman_test(x, y, c, v)
        rng = np.random.default_rng(v["seed"])
        draws = []
        # Bound peak memory while avoiding thousands of scipy calls.
        batch = max(1, min(100, 500000 // n))
        for start in range(0, 2000, batch):
            ids = rng.integers(n, size=(min(2000 - start, batch), n))
            xx, yy = [stats.rankdata(z[ids], axis=1) - (n + 1) / 2 for z in [x, y]]
            den = np.sqrt((xx * xx).sum(axis=1) * (yy * yy).sum(axis=1))
            good = den > 0
            draws.extend(((xx * yy).sum(axis=1)[good] / den[good]).tolist())
        v.update(valid_bootstrap=len(draws))
        if len(draws) >= 1800:
            v["ci"] = np.quantile(draws, [alpha / 2, 1 - alpha / 2]).tolist()
        else:
            v["reason"] = "自助样本中有效相关不足 1800/2000，未报区间"
    if v["ci"][0] is not None:
        v["discordance"] = bool((v["p"] < alpha) != (v["ci"][0] > 0 or v["ci"][1] < 0))


def center_response(c, d):
    """Avoid cancellation for one-variable location contrasts with a large common offset.
    The raw readings and the exported measurement column retain their natural scale.
    Subtract before converting the differences to float, not after rounding the means.
    """
    from decimal import Decimal, localcontext

    if c.get("x") or c["method"] == "categorical" or not d["rows"]:
        return
    observed = [r["y"] for r in d["rows"]]
    low, high = min(observed), max(observed)
    span = high - low
    if not low or not high or low < 0 < high or span > max(abs(low), abs(high)) * 1.0e-5:
        return
    log = d["log"]

    def original(i):
        return Decimal(str(log["source_rows"][i - 1][c["y"]]).strip().replace("−", "-"))

    origin = Decimal(str(low))
    with localcontext() as ctx:
        ctx.prec = 60
        deviations = {}
        for z in log["available"]:
            offsets = [original(i) - origin for i in z["records"]]
            deviations[z["records"][0]] = float(sum(offsets) / len(offsets))
        if len(set(deviations.values())) < 2:
            return
        if not span:
            raise ValueError(
                "variation below float precision. Supply a documented reference-subtracted column and retain the original readings"
            )
        d["origin"] = str(origin)
        d["offsets"] = deviations
        marks = []
        for g in d["summary"]:
            if not g["n"]:
                continue
            ids = [z["record"] for z in log["unit_links"] if z["group"] == g["group"]]
            a = np.asarray([deviations[i] for i in ids])
            q1, med, q3 = map(float, np.percentile(a, [25, 50, 75]))
            q = 1.5 * (q3 - q1)
            if len(ids) >= 4:
                marks.extend(i for i, t in zip(ids, a, strict=True) if t < q1 - q or t > q3 + q)
            g["centered"] = dict(q1=q1, median=med, q3=q3, mean=math.fsum(a) / len(a))
            for k, z in g["centered"].items():
                g[k] = float(origin + Decimal(str(z)))
            if len(a) > 1:
                g["sd"] = float(a.std(ddof=1)) if np.ptp(a) else 0.0
        log["iqr_review_only"] = log["iqr_by_axis"]["y"] = sorted(marks)


def coordinate(d, t):
    if "origin" in d:
        return d["offsets"][t["records"][0]]
    return t["value"]


def grouped_arrays(d):
    all_data = {g: {} for g in d["order"]}
    for item in d["log"]["unit_links"]:
        all_data[item["group"]][item["unit"]] = coordinate(d, item)
    return [np.array([m[k] for k in sorted(m)], float) for m in all_data.values()]


def one(c, d):
    """Summarize one endpoint only, preserving the denominator of each operation."""
    from rows import paired_flow

    name = c["method"]
    log = d["log"]
    center_response(c, d)
    arms = grouped_arrays(d)
    groups = d["summary"]
    for g, a in zip(groups, arms):
        g["shapiro_p"] = normal(a)
        level = g.get("centered", g)
        g["iqr"] = level["q3"] - level["q1"] if len(a) else None
        g["skewness"] = float(stats.skew(a, bias=False)) if len(a) >= 3 and np.ptp(a) else None
        g["contributing"] = sum(len(u["records"]) for u in log["unit_links"] if u["group"] == g["group"])
        g["raw"] = sum(s["raw"] for s in log["group_flow"] if s["group"] == g["group"])
        g["reimports"] = sum(1 for r in log["record_map"] if r[1] == g["group"] and r[3] == "duplicate")
        if log["unit_column"]:
            roster = {r[2] for r in log["record_map"] if r[1] == g["group"] and r[2] is not None}
            kept = {r["unit"] for r in log["unit_links"] if r["group"] == g["group"]}
            g.update(registered=len(roster), missing_ids=sorted(roster - kept))
        g["reason"] = None if len(a) else "无有效分析值" if g["raw"] else "无记录"
    v = dict(
        y=c["y"],
        unit=c["unit"],
        method=name,
        alpha=c["alpha"],
        groups=groups,
        order=d["order"],
        n=log["n_independent"],
        n_input=log["n_input"],
        duplicates=sum(len(u["records"]) - 1 for u in log["duplicate_groups"]),
        excluded=len(log["excluded"]),
        iqr_flags=log["iqr_review_only"],
        contributing=log["contributed_readings"],
        collapsed_readings=log["reduced_readings"],
        flow=log["group_flow"],
        reason=None,
    )
    if "origin" in d:
        v["origin"] = d["origin"]
    if name == "categorical":
        from models import categorical

        categorical(c, d, v)
        v["iqr_flags"] = []
        d["log"]["iqr_by_axis"] = {"x": [], "y": []}
    elif name == "ols":
        from models import fit

        fit(c, d, v)
    elif name == "describe":
        if not v["n"]:
            v["reason"] = "无有效分析值"
    elif name in ("pearson", "spearman", "linear"):
        correlate(c, d, v)
    else:
        if name == "paired":
            v["pairs"] = paired_flow(c, d)
            if v["pairs"]["gaps"] and c.get("incomplete_pairs") != "complete_only":
                raise ValueError("unmatched subjects, declare the missing-pair policy")
            if {
                tuple(sorted(g["unit"] for g in log["unit_links"] if g["group"] == k)) for k in d["order"]
            } != {tuple(v["pairs"]["paired_ids"])}:
                raise ValueError("unmatched subjects, declare the missing-pair policy")
            diff = arms[0] - arms[1]
            v["difference_shapiro"] = normal(diff)
            v["difference_profile"] = dict(
                n=len(diff),
                mean=conditional_mean(diff),
                sd=float(np.std(diff, ddof=1))
                if len(diff) > 1 and np.ptp(diff) > 0
                else (0.0 if len(diff) > 1 else None),
                q1=None,
                median=None,
                q3=None,
                flag_ids=[],
            )
            if len(diff):
                q1, med, q3 = np.percentile(diff, [25, 50, 75])
                edge = 1.5 * (q3 - q1)
                ids = v["pairs"]["paired_ids"]
                unusual = (
                    [uid for uid, z in zip(ids, diff) if z < q1 - edge or z > q3 + edge]
                    if len(diff) >= 4
                    else []
                )
                v["difference_profile"].update(q1=q1, median=med, q3=q3, flag_ids=unusual)
        else:
            v["levene_p"] = None
            if min(map(len, arms)) >= 2 and any(np.ptp(abs(x - np.median(x))) for x in arms):
                p = stats.levene(*arms, center="median").pvalue
                v["levene_p"] = float(p) if np.isfinite(p) else None
        if name == "mannwhitney":
            from models import rank_two

            rank_two(c, arms, v)
        elif name in ("welch", "paired", "student"):
            v.update(effect(arms, c["alpha"], name))
            standardized_interval(c, arms, v)
            if c.get("replicates") == "mean":
                weighting(d, v)
            if "roster_range" in c:
                v["roster"] = full_range(c, d)
                if v["roster"] is None:
                    v["reason"] = v["reason"] or "登记名册为空，无法给出界限"
            audit_target(v, c.get("practical_difference"))
        else:
            multi(c, v, arms)
    v["issues"] = [
        s
        for s in [
            v.get("reason"),
            *[str(g["group"]) + " 组" + g["reason"] for g in groups if g["reason"]],
            *["−".join(q["order"]) + " " + q["reason"] for q in v.get("comparisons", []) if q["reason"]],
        ]
        if s
    ]
    v.update(id=c["id"], independence_basis=c.get("independence_basis"), design=c["design"], seed=c["seed"])
    if "family" in c:
        v["family"] = c["family"]
    if v.get("cluster", {}).get("reason"):
        v["issues"].append(v["cluster"]["reason"])
    v["status"] = "partial" if v["issues"] else "complete"
    return v


def common_support(items, samples):
    """Impact of borrowing the intersection of all complete endpoint populations."""
    members = [{(v["group"], v["unit"]): coordinate(d, v) for v in d["log"]["unit_links"]} for d in samples]
    both = set.intersection(*(set(m) for m in members))
    for v, m in zip(items, members):
        values = [[m[k] for k in sorted(both) if k[0] == g] for g in v["order"]]
        delta = conditional_mean(values[0]) - conditional_mean(values[1]) if all(values) else None
        v["intersection"] = dict(
            n=[len(a) for a in values],
            estimate=delta,
            changed=len(m) != len(both),
            reversed=bool(delta * v["estimate"] < 0)
            if v["estimate"] is not None and delta is not None
            else None,
        )
