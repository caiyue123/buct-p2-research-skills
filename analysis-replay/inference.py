"""Estimates on explicitly selected units. Statistical routines have no file-system dependencies."""
from __future__ import annotations

from math import fsum, sqrt, isfinite
from decimal import Decimal
from itertools import combinations
from collections import defaultdict, Counter
import warnings
import numpy as np
from scipy import stats

from sources import Gap, need, dec
from cohort import ASSOC


def holm(ps):
    need(all(0 <= p <= 1 for p in ps), "invalid probability")
    out = [0.0] * len(ps)
    last = 0
    for j, i in enumerate(sorted(range(len(ps)), key=ps.__getitem__)):
        last = max(last, min(1.0, ps[i] * (len(ps) - j)))
        out[i] = last
    return out


def checked(t):
    if not np.isfinite(t):
        raise Gap("non-finite estimate: inspect variation, sample size and measurement scale")
    return float(t)


def shapiro(v):
    if not 3 <= len(v) <= 5000 or np.ptp(v) == 0:
        return None
    shifted = np.asarray(v, dtype=float) - v[0]
    return checked(stats.shapiro(shifted).pvalue)


def summary(g, rows):
    v = [r["y"] for r in rows]
    if not v:
        return {"group": g, "n": 0}
    q = np.quantile(v, [.25, .5, .75])
    span = 1.5 * (q[2] - q[0])
    flagged = [r["id"] for r in rows if r["y"] < q[0] - span or r["y"] > q[2] + span]
    return dict(group=g, n=len(v), mean=checked(fsum(v) / len(v)), sd=checked(np.std(np.asarray(v) - v[0], ddof=1)) if len(v) > 1 else None,
                median=float(q[1]), q1=float(q[0]), q3=float(q[2]), minimum=min(v), maximum=max(v),
                shapiro_p=shapiro(v), iqr_review=flagged)


def paired_difference(first, second):
    return float(Decimal(str(first)) - Decimal(str(second)))


def difference(first, second, alpha, paired=False, *, primary_estimate=None):
    n1, n2 = len(first), len(second)
    if min(n1, n2) < 2:
        raise Gap("each group needs at least two units")
    x = np.asarray(first, dtype=float)
    y = np.asarray(second, dtype=float)
    if paired:
        need(n1 == n2, "unmatched pairs")
        changes = np.array([paired_difference(u, v) for u, v in zip(first, second)])
        if np.ptp(changes) == 0:
            raise Gap("constant paired differences, standard error is zero")
        se = checked(np.std(changes - changes[0], ddof=1) / sqrt(n1))
        df = n1 - 1
        est = fsum(changes) / n1
        n = n1
    else:
        origin = x[0]
        x, y = x - origin, y - origin
        a, b = checked(np.var(x, ddof=1) / n1), checked(np.var(y, ddof=1) / n2)
        se = sqrt(a + b)
        if not se:
            raise Gap("both groups constant, standard error is zero")
        weight = a / (a + b)
        df = 1 / (weight**2 / (n1 - 1) + (1 - weight)**2 / (n2 - 1))
        est = fsum(x) / n1 - fsum(y) / n2
        n = n1 + n2
    if not se:
        raise Gap("constant paired differences, standard error is zero")
    if primary_estimate is not None:
        # The exact decimal group contrast already exists for a fixed source comparison.
        # Use it throughout, including an exact tie. The independent float path is still checked.
        est = primary_estimate
    # Use stable means for the point estimate and interval. Check against a separate implementation.
    margin = checked(stats.t.isf(alpha / 2, df) * se)
    return dict(n=n, n1=n1, n2=n2, difference=checked(est), se=se, df=int(df) if paired else checked(df), t=checked(est / se),
                p=checked(2 * stats.t.sf(abs(est / se), df)), low=checked(est - margin), high=checked(est + margin))


def omnibus(sets, welch=False):
    m = len(sets)
    if m < 2 or min(map(len, sets)) < 2:
        raise Gap("at least two groups with two units each are required")
    origin = sets[0][0]
    sets = [np.asarray(g, dtype=float) - origin for g in sets]
    sizes = np.array([len(g) for g in sets], float)
    means = np.array([fsum(g) / len(g) for g in sets])
    var = np.array([np.var(g, ddof=1) for g in sets])
    if welch:
        if min(var) <= 0:
            raise Gap("Welch ANOVA requires nonzero variance in each group")
        w = sizes / var
        center = np.average(means, weights=w)
        c = sum((1 - w / w.sum())**2 / (sizes - 1)) / (m * m - 1)
        f = sum(w * (means - center)**2) / (m - 1) / (1 + 2 * (m - 2) * c)
        df2 = 1 / (3 * c)
    else:
        if max(var) <= 0:
            raise Gap("within-group variance is zero")
        center = np.average(means, weights=sizes)
        df2 = int(sizes.sum()) - m
        f = fsum(sizes * (means - center)**2) * df2 / ((m - 1) * fsum((sizes - 1) * var))
    out = dict(f=checked(f), df1=m - 1, df2=checked(df2), p=checked(stats.f.sf(f, m - 1, df2)))
    if not welch:
        out["eta2"] = checked(f * (m - 1) / (f * (m - 1) + df2))
    return out


def relation(rows, method, alpha):
    x, y = (np.array([r[k] for r in rows], float) for k in ("x", "y"))
    n = len(x)
    if n < 3 or min(np.ptp(x), np.ptp(y)) <= 0:
        raise Gap("association requires ≥3 observations and variation in both variables")
    if method == "spearman":
        x, y = stats.rankdata(x, method="average"), stats.rankdata(y, method="average")
    # Remove the common offset first. Near |r|=1 the residual sum of squares
    # retains information lost by subtracting two almost equal variances.

    def centered(v):
        z = v - v[0]
        mean = fsum(z) / n
        return z - mean, v[0] + mean
    xc, mx = centered(x)
    yc, my = centered(y)
    sx, sy = max(abs(xc)), max(abs(yc))
    x0, y0 = xc / sx, yc / sy
    xx, yy = fsum(x0 * x0), fsum(y0 * y0)
    cross = fsum(x0 * y0)
    b = cross / xx
    residual = y0 - b * x0
    ratio = fsum(residual * residual) / yy
    r = max(-1., min(1., cross / sqrt(xx * yy)))
    df = n - 2
    if ratio <= 64 * np.finfo(float).eps**2:
        if method == "linear":
            raise Gap("zero residual variance at input precision, no regular slope inference")
        r = 1. if r > 0 else -1.
        probability = 0.
    else:
        probability = checked(2 * stats.t.sf(abs(r) * sqrt(df / ratio), df))
    if method == "linear":
        slope = checked(b * (sy / sx))
        se = checked(sqrt(yy * ratio / (df * xx)) * (sy / sx))
        width = se * stats.t.isf(alpha / 2, df)
        return dict(slope=slope, intercept=checked(my - mx * slope), r2=checked(r * r), se=se, df=df, p=probability,
                    low=checked(slope - width), high=checked(slope + width))
    out = {("r" if method == "pearson" else "rho"): checked(r), "p": probability, "df": df}
    if method == "pearson" and n > 3 and abs(r) < 1:
        half = stats.norm.isf(alpha / 2) / sqrt(n - 3)
        z = np.arctanh(r)
        out.update(low=checked(np.tanh(z - half)), high=checked(np.tanh(z + half)))
    return out


def residuals(rows, t):
    """Model checks are descriptive. Residuals are centered differences, avoiding loss at large intercepts."""
    n = len(rows)
    x = np.array([r["x"] for r in rows], float)
    y = np.array([r["y"] for r in rows], float)
    x0 = x - x[0]
    x0 -= fsum(x0) / n
    y0 = y - y[0]
    e = y0 - fsum(y0) / n - x0 * t["slope"]
    scale = checked(sqrt(fsum(e * e) / (n - 2)))
    if scale <= 0:
        raise Gap("no residual scale for diagnostics")
    order = sorted(range(n), key=lambda i: (e[i], rows[i]["id"]))
    qq = stats.norm.ppf((np.arange(n) + .5) / n)
    leverage = 1 / n + x0**2 / fsum(x0 * x0)
    points = []
    for j, i in enumerate(order):
        points.append(dict(id=rows[i]["id"], x=float(x[i]), y=float(y[i]), fitted=checked(y[i] - e[i]),
                           residual=checked(e[i]), leverage=checked(leverage[i]), scaled=checked(e[i] / scale),
                           normal_quantile=checked(qq[j])))
    out = dict(residual_shapiro_p=shapiro(e), residual_rms=checked(sqrt(fsum(e * e) / n)), residual_se=scale)
    cut = float(np.median(x))
    sides = [e[x <= cut], e[x > cut]]
    if min(map(len, sides)) >= 2:
        out["spread"] = {"cut": cut, "n": [len(z) for z in sides], "sd": [checked(np.std(z, ddof=1)) for z in sides]}
    return points, out


def influence(rows, order, paired, alpha):
    """Leave out each independent unit. Update centered sums, then obtain marginal intervals in one call."""
    scores = defaultdict(dict)
    for r in rows:
        scores[r["group"]][r["unit_id"]] = r["y"]
    a, b = (scores[g] for g in order)
    if min(len(a), len(b)) < 2:
        return []
    if paired:
        groups = [{k: paired_difference(t, b[k]) for k, t in a.items()}]
    else:
        origin = next(iter(a.values()))
        groups = [{k: t - origin for k, t in x.items()} for x in (a, b)]
    means = [fsum(g.values()) / len(g) for g in groups]
    ss = [fsum((v - m)**2 for v in g.values()) for g, m in zip(groups, means)]
    base = means[0] if paired else means[0] - means[1]
    result = []
    intervals = []
    for k in sorted(set(a) | set(b)):
        levels = []
        variance = []
        for g, m, total in zip(groups, means, ss):
            n = len(g) - (k in g)
            avg = m - (g[k] - m) / n if k in g else m
            sse = total - (g[k] - m) * (g[k] - avg) if k in g else total
            levels.append(avg)
            if n > 1:
                if k in g and sse <= 1e-10 * total and total > 0:
                    tmp = [v for name, v in g.items() if name != k]
                    center = fsum(tmp) / n
                    sse = fsum((v - center)**2 for v in tmp)
                variance.append((max(0., sse) / (n * (n - 1)), n - 1))
        est = levels[0] if paired else levels[0] - levels[1]
        record = dict(id=k, estimate=est, change=est - base, low=None, high=None)
        result.append(record)
        var = fsum(x for x, _ in variance)
        if len(variance) == len(groups) and var > 0:
            df = 1 / fsum((x / var)**2 / dfi for x, dfi in variance)
            intervals.append((record, sqrt(var), df))
    if intervals:
        quantiles = stats.t.isf(alpha / 2, [q[2] for q in intervals])
        for t, (record, se, df) in zip(quantiles, intervals):
            record.update(low=checked(record["estimate"] - t * se), high=checked(record["estimate"] + t * se))
    return result


def versions(data, cohort, a):
    """Record-wise choices, under fixed inclusion and grouping. Exact decimal sums avoid flips at zero."""
    from fractions import Fraction
    audit = data["audit"]
    if a["method"] not in ("paired", "welch"):
        return None
    if not audit["conflict_ids"]:
        # After a correction both sources can agree. Only a fully covered, measured
        # response can give a single-point choice range. An absent mirror cannot.
        if (audit.get("mirror_state") != "aligned" or a["y"] not in audit.get("agreement", {})
                or audit.get("checked") != audit.get("input_n") or audit.get("unchecked")):
            return None

    def stop(why): return {"applicable": False, "reason": why}
    if (a.get("subject") or cohort["issues"] or audit["missing_ids"] or audit["extra_ids"]
            or audit.get("mirror_duplicates") or audit.get("unchecked") or audit.get("duplicate_ids")
            or (data.get("issues") and not audit.get("only_value_disputes"))):
        return stop("coverage, identity, unchecked fields or aggregation")
    first, second = cohort["order"]
    obs = cohort["values"]
    n = Counter(r["group"] for r in obs)
    if not n[first] or not n[second]:
        return None
    y = a["y"]
    if a.get("bounds") or y in a.get("where", {}):
        return stop("selection may depend on response")
    if any(t["column"] != y or t["reason"] != "different" or dec(t["converted"]) is None for t in data["conflicts"]):
        return stop("not a finite response-only conflict")
    changes = []
    base = Fraction()
    deltas = {}
    for r in obs:
        rec = data["records"][r["lines"][0] - 1]
        primary = Fraction(dec(rec["data"][y]))
        weight = Fraction(1 if r["group"] == first else -1, n[r["group"]])
        base += primary * weight
        if not rec["changed"]:
            continue
        val = Fraction(dec(rec["alt"][y]))
        shift = deltas[r["id"]] = (val - primary) * weight
        changes.append(dict(id=r["id"], group=r["group"], primary=r["y"], other=float(val), shift=float(shift)))
    below = sorted(k for k, v in deltas.items() if v < 0)
    above = sorted(k for k, v in deltas.items() if v > 0)
    lo = base + sum(deltas[k] for k in below)
    hi = base + sum(deltas[k] for k in above)
    # Fixed weights make the largest opposing movements optimal at each cardinality.
    flip = []
    if base and lo < 0 < hi:
        current = base
        for k in sorted((below if base > 0 else above), key=lambda key: (-abs(deltas[key]), key)):
            current += deltas[k]
            flip.append(k)
            if current * base < 0:
                break
        need(current * base < 0, "invalid direction witness")
    return dict(applicable=True, primary=checked(float(base)), other=checked(float(base + sum(deltas.values()))),
                min_difference=checked(float(lo)), max_difference=checked(float(hi)), changes=changes,
                spans_zero=lo <= 0 <= hi, opposite_signs=lo < 0 < hi, min_ids=below, max_ids=above,
                smallest_reversal=flip or None, excluded_conflicts=sorted(set(audit["conflict_ids"]) - deltas.keys()))


def substitution(data, c, a, original):
    """One joint replacement of all disputed measurements. Never used to choose the primary version."""
    method = a["method"]
    audit = data["audit"]
    if method not in ASSOC | {"anova", "welch_anova"} or not audit["conflict_ids"]:
        return None
    if (a.get("subject") or c["issues"] or audit["missing_ids"] or audit["extra_ids"] or audit.get("duplicate_ids")
            or audit.get("mirror_duplicates") or audit.get("unchecked")
            or (data["issues"] and not audit.get("only_value_disputes"))):
        return {"applicable": False, "reason": "覆盖、记录身份或核对范围不足"}
    controls = {a.get("group"), *a.get("where", {})}
    metrics = {a[k]: k for k in ("x", "y") if a.get(k)}
    if a.get("bounds") or set(metrics) & controls:
        return {"applicable": False, "reason": "选样规则可能受读数影响"}
    changes = {}
    for item in data["conflicts"]:
        name = item["column"]
        if name in controls:
            return {"applicable": False, "reason": "分组或筛选字段存在分歧"}
        if name not in metrics:
            continue
        z = dec(item["converted"])
        if item["reason"] != "different" or z is None or dec(item["primary"]) is None:
            return {"applicable": False, "reason": "测量存在单侧缺失或无法解析"}
        changes.setdefault(item["id"], {})[metrics[name]] = float(z)
    eligible = {r["id"] for r in c["values"]}
    changed = sorted(eligible & changes.keys())
    ignored = sorted(set(audit["conflict_ids"]) - changes.keys())
    key = {"anova": "f", "welch_anova": "f", "linear": "slope", "spearman": "rho", "pearson": "r"}[method]
    result = dict(applicable=True, quantity=key, retained=changed, excluded=sorted(changes.keys() - eligible),
                  other_fields_only=ignored, primary=original[key])
    if not changed:
        return dict(result, substituted=original[key], change=0.0)
    alt = [{**r, **changes.get(r["id"], {})} for r in c["values"]]
    try:
        if method in ASSOC:
            z = relation(alt, method, a["alpha"])[key]
        else:
            groups = defaultdict(list)
            for r in alt:
                groups[r["group"]].append(r["y"])
            z = omnibus([groups[g] for g in c["order"]], method == "welch_anova")[key]
        return dict(result, substituted=z, change=checked(z - original[key]))
    except (Gap, ZeroDivisionError, OverflowError, FloatingPointError):
        return {"applicable": False, "reason": "替换后统计量不可稳定估计"}


def analyse(data, cohort, a):
    rows, order = cohort["values"], cohort["order"]
    method = a["method"]
    group = defaultdict(list)
    for r in rows:
        group[r["group"]].append(r)
    out = dict(name=a["name"], method=method, n=cohort["unit_count"], observations=len(rows), unit=a["unit"],
               groups=[summary(g, group[g]) for g in order], test={}, diagnostics={}, issues=list(cohort["issues"]),
               sensitivity=[], pairwise=[])
    if not rows:
        out["issues"].append("无合格观测，核实分组、筛选、缺失和配对规则")
        return out
    sets = [[r["y"] for r in group[g]] for g in order]
    alpha = a["alpha"]
    diagnostics = out["diagnostics"]
    try:
        with warnings.catch_warnings(record=True) as notes:
            warnings.simplefilter("always")
            if method in ASSOC:
                xs = [r["x"] for r in rows]
                ys = [r["y"] for r in rows]
                out["distinct_pairs"] = len(set(zip(xs, ys)))
                diagnostics.update(tied_x=len(xs) - len(set(xs)), tied_y=len(ys) - len(set(ys)))
                out["test"] = relation(rows, method, alpha)
                if method == "linear":
                    out["model_rows"], checks = residuals(rows, out["test"])
                    diagnostics.update(checks)
            if method in ("welch", "anova", "welch_anova") and len(sets) > 1 and min(map(len, sets)) >= 3:
                lev = stats.levene(*sets, center="median")
                if isfinite(lev.pvalue):
                    diagnostics["levene_p"] = float(lev.pvalue)
            if method in ("welch", "paired"):
                if method == "paired":
                    need([r["unit_id"] for r in group[order[0]]] == [r["unit_id"] for r in group[order[1]]], "pair order differs")
                    delta = [paired_difference(u, v) for u, v in zip(*sets)]
                    diagnostics.update(diff_shapiro_p=shapiro(delta), increase=sum(d > 0 for d in delta),
                                       decrease=sum(d < 0 for d in delta), equal=sum(d == 0 for d in delta),
                                       diff_sd=checked(np.std(np.array(delta) - delta[0], ddof=1)) if len(delta) > 1 else None)
                out["versions"] = versions(data, cohort, a)
                out["test"] = difference(*sets, alpha, method == "paired",
                                         primary_estimate=(out["versions"] or {}).get("primary"))
                if a.get("sensitivity"):
                    out["sensitivity"] = influence(rows, order, method == "paired", alpha)
            if method in ("anova", "welch_anova"):
                out["test"] = omnibus(sets, method == "welch_anova")
                if a.get("pairwise"):
                    # Commit the family only once every contrast can be estimated.
                    # Never report unadjusted fragments from an interrupted family.
                    pending = []
                    for i, j in combinations(range(len(order)), 2):
                        try:
                            comparison = difference(sets[i], sets[j], alpha)
                        except Gap as exc:
                            raise Gap(f"组对 {order[i]} 与 {order[j]} 无法估计，整组多重比较暂缓。{exc}") from exc
                        pending.append(dict(first=order[i], second=order[j], **comparison))
                    for row, p in zip(pending, holm([v["p"] for v in pending])):
                        row["p_holm"] = p
                    out["pairwise"] = pending
            if out["test"] and not out["issues"] and data["audit"].get("conflict_ids"):
                change = substitution(data, cohort, a, out["test"])
                if change is not None:
                    out["substitution"] = change
            if notes:
                diagnostics["warnings"] = list(dict.fromkeys(str(w.message) for w in notes))
    except (Gap, OverflowError, FloatingPointError, ZeroDivisionError) as e:
        out["issues"].append(str(e))
    return out
