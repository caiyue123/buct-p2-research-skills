"""A cohort per question. Keep different denominators explicit and trace decisions to the raw source."""

import math
import platform
import warnings
from collections import Counter, defaultdict
from pathlib import Path

import design
import estimate
import numpy as np
import rows
import scipy
import sources
from scipy import stats


def describe_array(a):
    a = np.asarray(a, float)
    z = dict(n=len(a), mean=None, sd=None, min=None, q1=None, median=None, q3=None, max=None, shapiro_p=None)
    if len(a):
        z.update(
            mean=math.fsum(a) / len(a),
            sd=(float(a.std(ddof=1)) if np.ptp(a) else 0.0) if len(a) > 1 else None,
            shapiro_p=estimate.normal(a),
        )
        z.update(
            zip(("min", "q1", "median", "q3", "max"), map(float, np.percentile(a, [0, 25, 50, 75, 100])))
        )
    return z


def label_encode(c, src, obs, meta):
    """Encode observed category labels solely to reuse the row inclusion ledger."""
    k = c["y"]
    if c["bounds"].get(k):
        raise ValueError("numeric bounds are not defined for categories")
    labels = sorted({sources.raw(r[k]) for r in obs if not sources.is_missing(r[k], k, c)})
    if len(labels) > 100:
        raise ValueError("too many categories. Check whether this is a continuous variable")
    codes = {v: i for i, v in enumerate(labels)}
    data = [{**r, k: None if sources.is_missing(r[k], k, c) else codes[sources.raw(r[k])]} for r in obs]
    # Only the outcome has been encoded. Its missing entries are already None.
    cf = dict(
        c, **{rule: {f: v for f, v in c[rule].items() if f != k} for rule in ("missing", "numeric_missing")}
    )
    if k in c.get("include", {}):
        raise ValueError("filtering the categorical outcome itself would bias proportions")
    if c.get("duplicates") == "collapse_exact":
        seen = {}
        for r in obs:
            key = tuple(sources.raw(r[h]) for h in c["key"])
            if key in seen and seen[key] != r:
                raise ValueError("conflicting repeated keys")
            seen[key] = r
    d = rows.cohort(cf, src, snapshot=(data, meta), allow_empty=True)
    d["categories"] = labels
    return d


def marginal(c, src, obs, meta, col):
    h = {
        k: v
        for k, v in c.items()
        if k not in ("x", "x_unit", "adjust", "factors", "cluster_by", "cluster_basis", "pool_basis")
    }
    h.update(method="describe", y=col, unit=c["x_unit"] if col == c["x"] else c["unit"])
    allowed = {col, c.get("group"), c.get("unit_id"), *c["key"], *c.get("include", {})}
    for opt in ("missing", "bounds", "numeric_missing"):
        h[opt] = {k: v for k, v in c[opt].items() if k in (allowed if opt != "bounds" else {col})}
    return rows.cohort(h, src, snapshot=(obs, meta), allow_empty=True)


def evidence_id(c, d, i):
    r = d["log"]["source_rows"][i - 1]
    return rows.identity(c, r, i)


def sensitivity(c, d, v):
    """Effects under a diagnostic change of rows. Never replace the planned estimate."""
    method = v["method"]
    if v.get("estimate") is None or method in ("categorical", "ols"):
        return
    idx = [r["record"] for r in d["rows"]]
    arms = estimate.grouped_arrays(d)
    group = v["order"]

    def simple(vals):
        if not all(len(a) for a in vals):
            return None
        if method in design.TWO:
            return float(np.mean(vals[0]) - np.mean(vals[1]))
        if method in ("anova", "welch_anova"):
            z = np.concatenate(vals)
            ss = float(np.sum((z - z.mean()) ** 2))
            return None if not ss else sum(len(a) * (a.mean() - z.mean()) ** 2 for a in vals) / ss
        if method == "kruskal":
            z = np.concatenate(vals)
            n = len(z)
            k = len(vals)
            if n <= k or min(map(len, vals)) < 2 or not np.ptp(z):
                return None
            return (stats.kruskal(*vals).statistic - k + 1) / (n - k)
        if method == "mannwhitney":
            a, b = vals
            return 2 * stats.mannwhitneyu(a, b, method="asymptotic").statistic / (len(a) * len(b)) - 1

    def changed(omit):
        if method in design.ASSOC:
            pairs = [(r["x"], r["y"]) for r in d["rows"] if r["record"] not in omit]
            if not pairs:
                return None
            return estimate.association(*np.asarray(pairs, float).T, method)[0]
        links = d["log"]["unit_links"]
        bad = {t["unit"] for t in links if t["record"] in omit}
        return simple(
            [
                np.asarray(
                    [estimate.coordinate(d, t) for t in links if t["group"] == g and t["unit"] not in bad]
                )
                for g in group
            ]
        )

    flags = set(v["iqr_flags"])
    if method == "paired":
        ids = v["difference_profile"]["flag_ids"]
        flags = {z["record"] for z in d["log"]["unit_links"] if z["unit"] in ids}
        v["paired_difference_flags"] = ids
    if flags:
        z = changed(flags)
        v["flag_sensitivity"] = dict(
            excluded_representatives=sorted(flags),
            estimate=z,
            sign_reversed=None if z is None else bool(z * v["estimate"] < 0),
            basis="exclude IQR flags for sensitivity only",
        )
    if method in ("pearson", "linear") and v["n"] > 4:
        x, y = np.array([(r["x"], r["y"]) for r in d["rows"]], float).T
        x = x - x.mean()
        y = y - y.mean()
        n = len(x)
        w = n / (n - 1)
        xx = x @ x - w * x * x
        yy = y @ y - w * y * y
        xy = x @ y - w * x * y
        valid = (xx > 1e-12 * (x @ x)) & (yy > 1e-12 * (y @ y))
        arr = np.full(n, np.nan)
        if method == "pearson":
            arr[valid] = np.clip(xy[valid] / np.sqrt(xx[valid] * yy[valid]), -1, 1)
        else:
            arr[valid] = xy[valid] / xx[valid]
        if valid.any():
            peak = int(np.nanargmax(abs(arr - v["estimate"])))
            v["influence"] = dict(
                examined=n,
                estimable=int(valid.sum()),
                record=idx[peak],
                key=evidence_id(c, d, idx[peak]),
                without=float(arr[peak]),
                low=float(np.nanmin(arr)),
                high=float(np.nanmax(arr)),
                sign_changes=int(np.sum(arr[valid] * v["estimate"] < 0)),
            )
    if method in ("anova", "welch_anova") and min(map(len, arms)) >= 2:
        if all(np.ptp(a) for a in arms):
            if method == "anova":
                other = estimate.welch_global(arms)
                name = "welch_anova"
            else:
                z = stats.f_oneway(*arms)
                other = dict(F=z.statistic, p=z.pvalue, df=[len(arms) - 1, sum(map(len, arms)) - len(arms)])
                name = "anova"
            v["variance_check"] = dict(method=name, **other)
        if "comparisons" in v and flags:
            # Compare the same planned effects rather than selecting a post hoc family.
            for pair in v["comparisons"]:
                means = [
                    estimate.conditional_mean(
                        [
                            estimate.coordinate(d, z)
                            for z in d["log"]["unit_links"]
                            if z["group"] == g and z["record"] not in flags
                        ]
                    )
                    for g in pair["order"]
                ]
                pair["excluding_flags"] = None if None in means else means[0] - means[1]
    if method in ("pearson", "spearman") and len(group) > 1:
        other = "pearson" if method == "spearman" else "spearman"
        v["alternative"] = dict(
            method=other,
            estimate=estimate.association(*np.asarray([(r["x"], r["y"]) for r in d["rows"]], float).T, other)[
                0
            ],
        )
        for g in v["groups"]:
            omitted = {r["record"] for r in d["rows"] if r["group"] == g["group"]}
            g["excluding_group"] = changed(omitted)
    if method == "spearman" and v.get("calibration_note"):
        v["interpretation_caution"] = "小样本渐近 p 可能不准，需先确认置换可交换性"


def enrich(c, d, v, src, obs, meta):
    v["reasons"] = dict(Counter(z for u in d["log"]["excluded"] for z in u["reasons"]))
    v["source_keys"] = [evidence_id(c, d, i) for i in v["iqr_flags"]]
    v["group_field"] = c.get("group")
    v["unit_field"] = c.get("unit_id")
    v["name"] = c.get("names", {}).get(c["y"], c["y"])
    v["difference_unit"] = (
        "百分点" if v["unit"].strip() in ("%", "％", "百分比", "percent", "percentage") else v["unit"]
    )
    if c.get("favorable"):
        v["favorable"] = c["favorable"]
    if c.get("x"):
        v["x_name"] = c.get("names", {}).get(c["x"], c["x"])
        if v.get("controls"):
            v["control_names"] = [c.get("names", {}).get(k, k) for k in v["controls"]]
        for col, axis in [(c["y"], "y"), (c["x"], "x")]:
            subset = marginal(c, src, obs, meta, col)
            for g, a in zip(v["groups"], subset["summary"], strict=True):
                assert g["group"] == a["group"]
                g[axis + "_n"] = a["n"]
                g[axis + "_mean"] = a["mean"]
            d["log"]["marginal_" + axis] = subset["log"]["unit_links"]
            v[axis + "_available"] = describe_array([r["y"] for r in subset["rows"]])
        v["x_complete"] = describe_array([r["x"] for r in d["rows"]])
        v["y_complete"] = describe_array([r["y"] for r in d["rows"]])
        if c["method"] in ("ols", "linear") and v.get("estimate") is not None:
            qa, qb = v["x_complete"]["q1"], v["x_complete"]["q3"]
            if qb > qa:
                v["iqr_contrast"] = dict(
                    x_range=[qa, qb],
                    difference=v["estimate"] * (qb - qa),
                    ci=[t * (qb - qa) if t is not None else None for t in v["ci"]],
                    basis="fixed observed exposure quartiles, same covariate values, linear mean",
                )
        if c["method"] in ("pearson", "spearman", "linear"):
            for g in v["groups"]:
                if g["association"] is None and len(v["groups"]) > 1:
                    issue = str(g["group"]) + " 组" + str(g["reason"])
                    if issue not in v["issues"]:
                        v["issues"].append(issue)
            if c["method"] == "pearson" and v.get("p") is not None and abs(v["estimate"]) < 1:
                r = v["estimate"]
                v["t"] = r * math.sqrt((v["n"] - 2) / ((1 - r) * (1 + r)))
    if c["method"] in design.TWO:
        for g in v["groups"]:
            avail = [z for z in d["log"]["unit_links"] if z["group"] == g["group"]]
            g["reading_mean"] = (
                math.fsum(z["value"] * len(z["records"]) for z in avail) / g["contributing"]
                if g["contributing"]
                else None
            )
    if c["method"] == "describe":
        for g in v["groups"]:
            g["mean_ci"] = [None, None]
            if g["n"] >= 2 and g["sd"] and c.get("independence_basis"):
                g["mean_ci"] = estimate.interval(
                    g["mean"], g["sd"] / math.sqrt(g["n"]), g["n"] - 1, v["alpha"]
                )
    if c["method"] == "ols" and v["diagnostics"].get("slope_driver"):
        dg = v["diagnostics"]
        dg["slope_driver_key"] = evidence_id(c, d, dg["slope_driver"])
    sensitivity(c, d, v)
    v.update(status="partial" if v["issues"] else "complete")
    return v


def families(configs, items, data):
    families = defaultdict(list)
    for i, c in enumerate(configs):
        if c.get("family"):
            families[c["family"]].append(i)
    outcomes = []
    for family, ix in families.items():
        members = [items[i] for i in ix]
        if len({m["alpha"] for m in members}) != 1:
            raise ValueError("one family requires one alpha")
        alpha = members[0]["alpha"]
        for v in members:
            v.setdefault("p", None)
        # Non-t intervals must not be silently replaced by t intervals.
        seq = [
            dict(
                p=v["p"],
                se=v.get("se") if v["method"] in design.TWO | {"linear", "ols"} else None,
                df=v.get("df"),
                estimate=v.get("estimate"),
            )
            for v in members
        ]
        estimate.adjust(seq, alpha)
        valid = sorted((m["p"], i) for i, m in enumerate(members) if m["p"] is not None)
        q = 1.0
        for row, v in zip(seq, members):
            v.update({k: row[k] for k in ["holm_p", "simultaneous_ci", "reject", "m", "discordance"]})
            v["bh_q"] = None
        for rank in range(len(valid), 0, -1):
            p, i = valid[rank - 1]
            q = min(q, p * len(members) / rank)
            members[i]["bh_q"] = q
        if (
            len(ix) > 1
            and all(v["method"] in design.TWO for v in members)
            and all(
                all(
                    configs[i].get(k) == configs[ix[0]].get(k)
                    for k in ("group", "unit_id", "pair", "order", "method", "include")
                )
                for i in ix
            )
        ):
            estimate.common_support(members, [data[i] for i in ix])
            favorable = all("favorable" in v for v in members)
            evidence = []
            for v in members:
                benefit = None
                if v.get("favorable") and v.get("estimate") is not None:
                    benefit = v["estimate"] * (1 if v["favorable"] == "higher" else -1) > 0
                evidence.append(
                    dict(
                        id=v["id"],
                        name=v["name"],
                        direction=v.get("favorable"),
                        reject=v["reject"],
                        favorable=benefit,
                    )
                )
            complete = all(e["reject"] is not None for e in evidence)
            joint = all(e["reject"] and e["favorable"] for e in evidence) if favorable and complete else None
            outcomes.append(
                dict(
                    family=family,
                    order=members[0]["order"],
                    alpha=alpha,
                    all_favorable=joint,
                    endpoints=evidence,
                    rule="all predeclared directions favorable and all Holm-adjusted p below alpha",
                )
            )
    return outcomes


def analyse(plan, src):
    src = Path(src)
    raw = design.setup(plan, src)
    obs, meta = rows.source(raw, src)
    meta["files"] = {
        p: rows.sha(src / p) for p in ["task.md", "case.json", "dictionary.json"] if (src / p).is_file()
    }
    configs = design.plans(raw, meta["fields"])
    sources.inspect_source(raw, configs, src, obs, meta)
    data = []
    items = []
    for c in configs:
        if c["method"] == "categorical":
            d = label_encode(c, src, obs, meta)
        else:
            d = rows.cohort(c, src, snapshot=(obs, meta), allow_empty=True)
        if c["method"] in design.MULTI and len(d["order"]) < 2:
            raise ValueError("supply the planned group order, at least two levels")
        if c.get("group") and len(d["order"]) > 120:
            raise ValueError("more than 120 levels, check grouping field")
        with warnings.catch_warnings(record=True) as log:
            warnings.simplefilter("always")
            v = estimate.one(c, d)
            enrich(c, d, v, src, obs, meta)
        v["warnings"] = list(dict.fromkeys(str(w.message) for w in log))
        data.append(d)
        items.append(v)
    decisions = families(configs, items, data)
    facts = dict(
        joint=decisions,
        items=items,
        source=meta,
        status="partial" if any(v["issues"] for v in items) else "complete",
        versions=dict(python=platform.python_version(), scipy=scipy.__version__, numpy=np.__version__),
        report="report.md",
        code="run.py",
        figure=None,
        changes="records.csv",
        evidence="facts.json",
        cleaned="analysis.csv",
        sources="sources.json",
    )
    return facts, data, obs, configs
