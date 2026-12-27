"""Complement the main computation. Reconstruct contributions from source values,
then check moments, directions and inference by separate identities / SciPy APIs."""

import math
import statistics
from collections import Counter, defaultdict

import numpy as np
import rows
import sources
from scipy import stats


def require(cond, where):
    if not cond:
        raise ValueError("verification failed at " + where)


def close(x, y, where):
    if x is None or y is None:
        require(x is None and y is None, where)
    else:
        require(np.allclose(x, y, rtol=3e-7, atol=1e-10), where)


def probability(x, y, where):
    """A small absolute tolerance would accept 0 in place of a very small, positive p."""
    require(math.isfinite(x) and math.isfinite(y) and 0 <= x <= 1 and 0 <= y <= 1, where + " range")
    require(math.isclose(float(x), float(y), rel_tol=5e-6, abs_tol=5e-323), where)


def independent_error(v, a, b, method):
    """Sample variances from scalar sums, independently of the reported t and p."""
    na, nb = len(a), len(b)
    if method == "paired":
        var = statistics.variance([float(x) - float(y) for x, y in zip(a, b, strict=True)]) / na
        df = na - 1
    else:
        va, vb = statistics.variance(map(float, a)), statistics.variance(map(float, b))
        if method == "student":
            df = na + nb - 2
            var = (va * (na - 1) + vb * (nb - 1)) / df * (1 / na + 1 / nb)
        else:
            var = va / na + vb / nb
            df = 1 / ((va / na / var) ** 2 / (na - 1) + (vb / nb / var) ** 2 / (nb - 1))
    require(math.isclose(math.sqrt(var), v["se"], rel_tol=2e-6), "contrast SE from original arms")
    close(v["df"], df, "contrast degrees of freedom")
    if v.get("standardized") is not None:
        sd2 = var * na if method == "paired" else (va * (na - 1) + vb * (nb - 1)) / (na + nb - 2)
        close(v["standardized"], v["estimate"] / math.sqrt(sd2), "standardized contrast denominator")
    if v.get("standardized_ci_method"):
        left, right = v["standardized_ci"]
        require(left <= right, "standardized interval is reversed")
        if method != "welch":
            step = math.sqrt(1 / na if method == "paired" else 1 / na + 1 / nb)
            # Compare the observed t with the endpoint quantiles in probability space.
            tail = v["alpha"] / 2
            require(
                abs(stats.nct.sf(v["t"], df, left / step) - tail) < 2e-7
                and abs(stats.nct.cdf(v["t"], df, right / step) - tail) < 2e-7,
                "standardized interval endpoints",
            )
        else:
            require(1900 <= v["standardized_bootstrap_valid"] <= 2000, "bootstrap effective count")


def t_line(v, alpha):
    if v.get("p") is None or v.get("se") is None:
        return
    t = v["estimate"] / v["se"]
    df = v["df"]
    close(v["t"], t, "statistic / SE")
    probability(v["p"], 2 * stats.t.cdf(-abs(t), df), "two tails")
    close(v["ci"], stats.t.interval(1 - alpha, df, loc=v["estimate"], scale=v["se"]), "ordinary t interval")


def corrected(block, alpha):
    m = len(block)
    counts = Counter(t["p"] for t in block if t.get("p") is not None)
    values = {}
    left = m
    previous = 0.0
    for probability, repeats in sorted(counts.items()):
        previous = min(1.0, max(previous, left * probability))
        values[probability] = previous
        left -= repeats
    for v in block:
        require(v["m"] == m, "planned family size")
        if v.get("p") is None:
            require(v.get("reject") is None, "missing test cannot reject")
            continue
        adj = values[v["p"]]
        require(math.isclose(adj, v["holm_p"], rel_tol=2e-8, abs_tol=1e-300), "Holm p")
        require(bool(v["reject"]) == (v["holm_p"] < alpha), "decision at full precision")
        if None not in v["simultaneous_ci"]:
            close(
                v["simultaneous_ci"],
                stats.t.interval(1 - alpha / m, v["df"], loc=v["estimate"], scale=v["se"]),
                "joint t interval",
            )


def rawnum(value):
    return float(str(value).strip().replace("−", "-"))


def recalculate(v, c, audit, obs):
    m = v["method"]
    groups = v["order"]
    links = audit["unit_links"]
    denom = set()
    data = {g: {} for g in groups}
    ix = {}
    by_group = defaultdict(list)
    keyed = {}
    offsets = {}
    for u in links:
        g = u["group"]
        uid = u["unit"]
        lead = u["record"]
        ids = u["records"]
        require(ids and ids[0] == lead and uid not in data[g], "distinct unit/group")
        require(len(ids) == 1 or c.get("replicates") == "mean", "unapproved averaging")
        vals = []
        for i in ids:
            require(1 <= i <= len(obs) and i not in ix, "source partition")
            row = obs[i - 1]
            raw = sources.raw
            unit = raw(row[c["unit_id"]]) if c.get("unit_id") else rows.identity(c, row, i)
            require(
                unit == uid and (not c.get("group") or raw(row[c["group"]]) == g), "group or unit identity"
            )
            require(all(raw(row[k]) in keep for k, keep in c.get("include", {}).items()), "inclusion filter")
            cell = row[v["y"]]
            require(not sources.is_missing(cell, v["y"], c), "missing observation used")
            if m == "categorical":
                vals.append(raw(cell))
            else:
                y = rawnum(cell)
                lo, hi = c["bounds"].get(v["y"], [None, None])
                require((lo is None or y >= lo) and (hi is None or y <= hi), "bounds")
                vals.append(y)
            ix[i] = (g, uid, lead)
        if m == "categorical":
            val = vals[0]
            require(val == u["value"], "category")
        else:
            val = statistics.fmean(vals)
            close(val, u["value"], "arithmetic average")
        if "origin" in v:
            from fractions import Fraction

            raw_values = [Fraction(sources.raw(obs[i - 1][v["y"]]).replace("−", "-")) for i in ids]
            offsets[g, uid] = float(sum(raw_values) / len(ids) - Fraction(v["origin"]))
        data[g][uid] = val
        denom.add(uid)
        row = obs[lead - 1]
        if c.get("x"):
            x = rawnum(row[c["x"]])
            by_group[g].append((x, val))
            require(not sources.is_missing(row[c["x"]], c["x"], c), "missing x")
            keyed[lead] = (x, val, row)
    records = audit["record_map"]
    excluded = {z["record"]: z["reasons"] for z in audit["excluded"]}
    require([r[0] for r in records] == list(range(1, len(obs) + 1)), "record order")
    require(
        len(excluded) == v["excluded"]
        and len(obs) == len(ix) + v["excluded"]
        and len(ix) == v["contributing"],
        "flow",
    )
    for i, g, uid, why, lead, t in records:
        if why == "used":
            require((g, uid, lead) == ix[i] and i not in excluded, "contributing reading")
            if m == "categorical":
                require(t == data[g][uid], "ordered category")
            else:
                close(t, data[g][uid], "linked analysis value")
        else:
            require(i not in ix and why == "|".join(excluded[i]), "excluded reading")
    require(v["n"] == len(denom) and v["n_input"] == len(obs), "n")
    arms = []
    for g, z in zip(groups, v["groups"], strict=True):
        y = [data[g][k] for k in sorted(data[g])]
        require(z["group"] == g and z["n"] == len(y), "group size")
        if m == "categorical":
            freq = Counter(y)
            require(z["counts"] == [freq[t] for t in v["categories"]], "category counts")
            continue
        if y:
            close(z["mean"], statistics.fmean(y), "group mean")
            close(z["median"], statistics.median(y), "median")
        if "origin" in v and y:
            y = [offsets[g, k] for k in sorted(data[g])]
            close(z["centered"]["mean"], statistics.fmean(y), "mean deviation from origin")
            close(z["centered"]["median"], statistics.median(y), "median deviation from origin")
        arms.append(np.asarray(y, float))
        if len(y) > 1:
            close(z["sd"], statistics.stdev(y), "sample SD")
        if c.get("x"):
            for axis in ("x", "y"):
                marginal = [obs[t["record"] - 1] for t in audit["marginal_" + axis] if t["group"] == g]
                require(len(marginal) == z[axis + "_n"], "single-column n")
                if marginal:
                    close(
                        statistics.fmean(rawnum(r[c[axis]]) for r in marginal),
                        z[axis + "_mean"],
                        "single-column mean",
                    )
            if z.get("association") is not None:
                x1, y1 = zip(*by_group[g])
                a = stats.spearmanr(x1, y1).statistic if m == "spearman" else stats.pearsonr(x1, y1).statistic
                if m == "linear":
                    a *= statistics.stdev(y1) / statistics.stdev(x1)
                close(a, z["association"], "within-group association")
    return arms, keyed


def ols(v, c, keyed):
    """Centered design, SVD pseudoinverse. Recover the focal coefficient via residualization."""
    x, y, raw = zip(*keyed.values())
    n = len(y)
    x = np.asarray(x)
    y = np.asarray(y)
    zz = [np.array([rawnum(r[f]) for r in raw]) for f in c.get("adjust", [])]
    for f in c.get("factors", []):
        a = np.array([sources.raw(r[f]) for r in raw])
        zz.extend((a == j).astype(float) for j in sorted(set(a))[1:])
    Z = np.column_stack([np.ones(n)] + [(a - np.mean(a)) / np.std(a) for a in zz])
    a = x - x.mean()
    b = y - y.mean()
    r = a - Z @ np.linalg.lstsq(Z, a, rcond=None)[0]
    beta = (r @ b) / (r @ r)
    close(v["estimate"], beta, "adjusted slope")
    close(v["crude"], (a @ b) / (a @ a), "unadjusted slope")
    H = np.column_stack([Z, a / a.std()])
    A = np.linalg.pinv(H)
    e = b - H @ (A @ b)
    df = n - H.shape[1]
    close(v["r2"], 1 - (e @ e) / (b @ b), "R squared")
    if v.get("se") is None:
        return
    w = r / (r @ r)
    if v["covariance"] == "classic":
        se = math.sqrt((e @ e) / (df * (r @ r)))
    if v["covariance"] == "HC3":
        leverage = np.einsum("ij,ji->i", H, A)
        se = np.linalg.norm(w * e / (1 - leverage))
    if v["covariance"] == "cluster":
        t = Counter()
        for i, row in enumerate(raw):
            t[tuple(sources.raw(row[k]) for k in c["cluster_by"])] += w[i] * e[i]
        se = math.sqrt(len(t) / (len(t) - 1) * (n - 1) / df * sum(u * u for u in t.values()))
        df = len(t) - 1
    require(v["df"] == df, "OLS df")
    close(v["se"], se, "OLS uncertainty")
    t_line(v, c["alpha"])


def statistics_check(v, c, arms, keyed):
    alpha = c["alpha"]
    m = v["method"]
    if v.get("p") is not None:
        require(0 <= v["p"] <= 1, "probability")
    if "ci" in v and None not in v["ci"]:
        require(v["ci"][0] <= v["ci"][1], "inverted limits")
    if m in ("welch", "student", "paired"):
        a, b = arms
        if v.get("estimate") is not None:
            close(
                v["estimate"],
                statistics.fmean(a - b) if m == "paired" else statistics.fmean(a) - statistics.fmean(b),
                "contrast sign",
            )
        if v.get("p") is not None:
            test = stats.ttest_rel(a, b) if m == "paired" else stats.ttest_ind(a, b, equal_var=m == "student")
            independent_error(v, a, b, m)
            probability(test.pvalue, v["p"], "two-sample p")
            t_line(v, alpha)
    if m in ("welch_anova", "anova"):
        k = len(arms)
        if v.get("eta2") is not None:
            total = np.hstack(arms)
            ss_total = ((total - total.mean()) ** 2).sum()
            close(v["eta2"], 1 - sum(np.sum((a - a.mean()) ** 2) for a in arms) / ss_total, "variance share")
        if v["F"] is not None:
            if m == "anova":
                test = stats.f_oneway(*arms)
                close(v["df"], [k - 1, sum(map(len, arms)) - k], "ANOVA df")
            else:
                precisions = [len(a) / statistics.variance(map(float, a)) for a in arms]
                sw = sum(precisions)
                pen = sum(((sw - w) / sw) ** 2 / (len(a) - 1) for w, a in zip(precisions, arms, strict=True))
                close(v["df"], [k - 1, (k * k - 1) / (3 * pen)], "Welch denominator df")
                try:
                    test = stats.f_oneway(*arms, equal_var=False)
                except TypeError:
                    test = None
            if test is not None:
                close(v["F"], test.statistic, "omnibus F")
                probability(v["p"], test.pvalue, "omnibus probability")
            probability(v["p"], stats.f.sf(v["F"], *v["df"]), "F probability")
        for line in v["comparisons"]:
            a, b = (arms[v["order"].index(w)] for w in line["order"])
            if line.get("estimate") is not None:
                close(line["estimate"], statistics.fmean(a) - statistics.fmean(b), "pair direction")
            if line.get("p") is not None:
                if v["posthoc"] != "tukey":
                    independent_error(line, a, b, "welch")
                    probability(line["p"], stats.ttest_ind(a, b, equal_var=False).pvalue, "pair p")
                else:
                    den = sum(map(len, arms)) - k
                    mse = sum((len(z) - 1) * statistics.variance(map(float, z)) for z in arms) / den
                    close(line["se"], math.sqrt(mse * (1 / len(a) + 1 / len(b))), "Tukey SE")
                    require(line["df"] == den, "Tukey residual df")
                if line.get("adjusted_p") is not None:
                    require(line["reject"] == (line["adjusted_p"] < alpha), "range decision")
                    lo, hi = line["simultaneous_ci"]
                    close((lo + hi) / 2, line["estimate"], "center of range interval")
                t_line(line, alpha)
        if v["posthoc"] == "holm":
            corrected(v["comparisons"], alpha)
    if m == "categorical" and v["chi2"] is not None:
        a = np.asarray([g["counts"] for g in v["groups"]])
        ex = np.outer(a.sum(axis=1), a.sum(axis=0)) / a.sum()
        close(v["chi2"], np.sum((a - ex) ** 2 / ex), "Pearson chi square")
    if m == "mannwhitney" and v.get("estimate") is not None:
        a, b = arms
        u = stats.rankdata(np.r_[a, b])[: len(a)].sum() - len(a) * (len(a) + 1) / 2
        close(v["estimate"], 2 * u / len(a) / len(b) - 1, "rank effect")
    if m == "kruskal" and v.get("p") is not None:
        close(v["p"], stats.chi2.sf(v["H"], v["df"]), "Kruskal probability")
    if m in ("spearman", "pearson", "linear") and v.get("estimate") is not None:
        x, y, _ = zip(*keyed.values())
        if m == "spearman":
            x, y = stats.rankdata(x), stats.rankdata(y)
        r = np.corrcoef(x, y)[0, 1]
        close(
            r * statistics.stdev(y) / statistics.stdev(x) if m == "linear" else r,
            v["estimate"],
            "pooled association",
        )
        if m == "pearson" and v.get("p") is not None:
            test = stats.pearsonr(x, y)
            close(v["ci"], test.confidence_interval(confidence_level=1 - alpha), "Fisher z limits")
            probability(v["p"], test.pvalue, "Pearson p")
        if m == "spearman" and v.get("p") is not None and v.get("p_method") == "asymptotic":
            probability(v["p"], stats.spearmanr(x, y).pvalue, "Spearman p")
        if m == "linear":
            t_line(v, alpha)
    if m == "ols" and v["estimate"] is not None:
        ols(v, c, keyed)


def verify_tables(folder, f, audits, configs, obs):
    import csv
    import json

    def read(name):
        with (folder / name).open(encoding="utf8", newline="") as file:
            return list(csv.DictReader(file, strict=True))

    records = read("records.csv")
    units = read("analysis.csv")
    count = 0

    def literal(z):
        return "" if z is None else str(z)

    by_id = {(r["id"], int(r["row"])): r for r in records}
    analysis = {(r["id"], int(r["representative"])): r for r in units}
    require(len(by_id) == len(records) == len(obs) * len(configs), "records.csv row count or repeated ID")
    for v, c, a in zip(f["items"], configs, audits, strict=True):
        flag = set(v["iqr_flags"])
        for i, g, uid, why, lead, t in a["record_map"]:
            line = by_id[c["id"], i]
            r = obs[i - 1]
            want = dict(
                key=rows.identity(c, r, i),
                group=g,
                unit_id=uid,
                state=why,
                representative=lead,
                y_field=c["y"],
                raw_y=r[c["y"]],
                analysis_y=t,
                x_field=c.get("x"),
                raw_x=r.get(c.get("x")),
                check_iqr=int(lead in flag),
            )
            require(all(line[k] == literal(val) for k, val in want.items()), "records.csv row " + str(i))
        for u in a["unit_links"]:
            count += 1
            i = u["record"]
            record = obs[i - 1]
            line = analysis[c["id"], i]
            wanted = dict(
                unit_id=u["unit"],
                group=u["group"],
                readings=len(u["records"]),
                y_field=c["y"],
                y_unit=c["unit"],
                x_field=c.get("x"),
                x_unit=c.get("x_unit"),
                check_iqr=int(i in flag),
            )
            require(
                all(line[k] == literal(val) for k, val in wanted.items()),
                "analysis.csv identification " + str(i),
            )
            require(json.loads(line["rows"]) == u["records"], "analysis.csv contributors")
            if c["method"] == "categorical":
                require(line["y"] == u["value"], "analysis.csv category")
            else:
                require(float(line["y"]) == u["value"], "analysis.csv value at " + str(i))
            if c.get("x"):
                require(float(line["x"]) == rawnum(record[c["x"]]), "analysis.csv x")
            controls = {k: rawnum(record[k]) for k in c.get("adjust", [])}
            controls.update({k: sources.raw(record[k]) for k in c.get("factors", [])})
            require(controls == json.loads(line["controls"]), "analysis.csv control values")
            if c.get("cluster_by"):
                require(
                    json.loads(line["cluster"]) == [sources.raw(record[k]) for k in c["cluster_by"]],
                    "cluster values",
                )
            if v["method"] == "ols" and v["estimate"] is not None:
                close(float(line["fitted"]) + float(line["residual"]), u["value"], "fitted + error")
    require(len(analysis) == len(units) == count, "analysis.csv row count or duplicate ID")


def check(f, audits, configs, obs):
    checked = []
    families = defaultdict(list)
    for v, c, a in zip(f["items"], configs, audits, strict=True):
        require(v["id"] == c["id"] == a["id"] and v["method"] == c["method"], "analysis identity")
        arms, keyed = recalculate(v, c, a, obs)
        statistics_check(v, c, arms, keyed)
        if "family" in c:
            families[c["family"]].append(v)
        checked.append(
            dict(
                id=v["id"],
                method=v["method"],
                raw=len(obs),
                contributed=v["contributing"],
                excluded=v["excluded"],
                units=v["n"],
                status=v["status"],
                inferential_p=v.get("p") is not None,
            )
        )
    for family in families.values():
        corrected(family, family[0]["alpha"])
    return checked
