"""Second calculation from pre-cleaning records, independent of the primary inclusion mask.
This shares the declared plan, table decoder and library distribution functions, not a proof of domain semantics.
"""
from __future__ import annotations
import json
import math
import re
import sqlite3
import statistics as st
from collections import defaultdict, Counter
from contextlib import closing
from decimal import Decimal, InvalidOperation
from math import fsum, sqrt

from sources import need


def same(got, expected, where):
    if expected is None or isinstance(expected, (str, bool, int)):
        need(type(got) == type(expected) and got == expected, f"{where}: {got!r} instead of {expected!r}")
    else:
        small = where.split(".")[-1] in ("p", "p_holm")
        need(type(got) in (float, int) and math.isclose(got, expected, rel_tol=3e-8, abs_tol=0 if small else 1e-10),
             f"{where}: {got!r} instead of {expected!r}")


def omitted(v, codes, numeric=False):
    s = "" if v is None else str(v).strip()
    if not s:
        return True
    for c in codes:
        if isinstance(c, str):
            if s == c.strip():
                return True
            if not numeric or not re.fullmatch(r"[+\-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+\-]?[0-9]+)?", c.strip()):
                continue
        if re.fullmatch(r"[+\-0-9.eE]+", s):
            try:
                if Decimal(s) == Decimal(str(c)):
                    return True
            except InvalidOperation:
                pass
    return False


def rows_again(data, plan, a):
    """Source order -> per-key disposition -> units. Do not look at ledger, skip, analysis or values."""
    groups = defaultdict(list)
    ids = plan.get("key", [])
    if isinstance(ids, str):
        ids = [ids]
    for j, item in enumerate(data["records"], 1):
        v = item["data"]
        parts = [str(v[col]) for col in ids]
        key = (json.dumps(parts, ensure_ascii=False, separators=(",", ":")) if len(parts) > 1 else parts[0]) if parts else str(j)
        groups[key].append((j, item["raw"], v))

    def accepts(column, raw, choices):
        is_number = not isinstance(choices[0], str)
        if omitted(raw, codes.get(column, []), is_number or column in (a["y"], a.get("x"))):
            return False
        token = str(raw).strip()
        if not is_number:
            return token in [z.strip() for z in choices]
        if not re.fullmatch(r"[0-9+eE.\-]+", token):
            return False
        try:
            val = Decimal(token)
            return val.is_finite() and val in [Decimal(str(z)) for z in choices]
        except InvalidOperation:
            return False
    valid = []
    codes = plan.get('missing', {})
    labels = defaultdict(list)
    assigned = defaultdict(set)
    for k, entries in groups.items():
        if len(entries) > 1 and (plan.get("duplicates") != "collapse_exact" or any(e[1] != entries[0][1] for e in entries)):
            continue
        j, _, v = entries[0]
        used = [a[t] for t in ["group", "pair", "subject"] if a.get(t)]
        if any(omitted(v[t], codes.get(t, []), t in (a["y"], a.get("x"))) for t in used):
            continue
        if not all(accepts(t, v[t], vs) for t, vs in a.get("where", {}).items()):
            continue
        g = str(v[a["group"]]).strip() if a.get("group") else "all"
        if "include" in a and g not in a["include"]:
            continue
        if a.get("subject"):
            assigned[str(v[a["subject"]])].add(g)
        if any(omitted(v[a[t]], codes.get(a[t], []), True) for t in ("x", "y") if a.get(t)):
            continue
        numbers = {}
        for role in ["y", "x"]:
            if not a.get(role):
                continue
            col = a[role]
            try:
                token = str(v[col]).strip()
                if any(t not in "0123456789eE.+-" for t in token):
                    break
                value = Decimal(token)
                if not value.is_finite() or not math.isfinite(float(value)) or (value != 0 and float(value) == 0):
                    break
            except (InvalidOperation, ValueError):
                break
            lo, hi = a.get("bounds", {}).get(col, [None, None])
            if (lo is not None and value < Decimal(str(lo))) or (hi is not None and value > Decimal(str(hi))):
                break
            numbers[role] = float(value)
        else:
            uid = a.get("pair") or a.get("subject")
            subject = str(v[uid]) if uid else k
            labels[subject].append((k, subject, g, numbers.get("x"), numbers["y"], (j,)))
    for uid, obs in labels.items():
        if a.get("pair") and Counter(v[2] for v in obs) != Counter(a["order"]):
            continue
        if a.get("subject"):
            if len(assigned[uid]) != 1:
                continue
            reduce = st.mean if a["aggregate"] == "mean" else st.median
            valid.append((uid, uid, obs[0][2], None, reduce(v[4] for v in obs), tuple(v[5][0] for v in obs)))
        else:
            valid.extend(obs)
    return sorted(valid)


def recompute(rows, order, method, alpha):
    """SQL average ranks and independent sums of squares. No reliance on SciPy's test wrappers here."""
    from scipy import special
    by = {g: [] for g in order}
    for r in rows:
        by[r[2]].append(r[4])
    if method == "describe":
        return {}
    if method in ("welch", "anova", "welch_anova"):
        offset = min(r[4] for r in rows)
        by = {g: [y - offset for y in vals] for g, vals in by.items()}
    if method in ("welch", "paired"):
        first, second = by.values()
        if method == "paired":
            z = defaultdict(dict)
            for r in rows:
                z[r[1]][r[2]] = r[4]
            from fractions import Fraction
            d = [float(Fraction(str(v[order[0]])) - Fraction(str(v[order[1]]))) for v in z.values()]
            estimate = st.mean(d)
            se = st.stdev(d) / sqrt(len(d))
            df = len(d) - 1
        else:
            estimate = st.mean(first) - st.mean(second)
            u = st.variance(first) / len(first)
            v = st.variance(second) / len(second)
            df = 1 / ((u / (u + v))**2 / (len(first) - 1) + (v / (u + v))**2 / (len(second) - 1))
            se = sqrt(u + v)
        t = estimate / se
        w = -special.stdtrit(df, alpha / 2) * se
        return dict(difference=estimate, se=se, t=t, df=df if method == "paired" else float(df), p=2 * special.stdtr(df, -abs(t)), low=estimate - w, high=estimate + w)
    if method in ("anova", "welch_anova"):
        n = len(rows)
        k = len(by)
        if method == "anova":
            total = st.mean(x for group in by.values() for x in group)
            between = fsum(len(v) * (st.mean(v) - total)**2 for v in by.values())
            within = fsum((len(v) - 1) * st.variance(v) for v in by.values())
            f = (between / (k - 1)) / (within / (n - k))
            df2 = n - k
        else:
            means = [st.mean(v) for v in by.values()]
            w = [len(v) / st.variance(v) for v in by.values()]
            total = fsum(a * b for a, b in zip(means, w)) / fsum(w)
            df2 = (k * k - 1) / (3 * fsum((1 - weight / fsum(w))**2 / (len(v) - 1) for weight, v in zip(w, by.values())))
            f = fsum(weight * (mean - total)**2 for weight, mean in zip(w, means)) / (k - 1) / (1 + 2 * (k - 2) / (3 * df2))
        result = dict(f=float(f), df1=k - 1, df2=float(df2), p=special.fdtrc(k - 1, df2, f))
        if method == "anova":
            result["eta2"] = between / (between + within)
        return result
    xy = [(r[3], r[4]) for r in rows]
    if method == "spearman":
        with closing(sqlite3.connect(":memory:")) as c:
            c.execute("CREATE TABLE points (x REAL, y REAL)")
            c.executemany("INSERT INTO points VALUES (?,?)", xy)
            xy = c.execute("""SELECT rank() over(order by x)+(count(*) over(partition by x)-1)*0.5,
                                   rank() over(order by y)+(count(*) over(partition by y)-1)*0.5 FROM points""").fetchall()
    ox = min(x for x, y in xy)
    oy = min(y for x, y in xy)
    xy = [(x - ox, y - oy) for x, y in xy]
    xs, ys = zip(*xy)
    mx, my = st.mean(xs), st.mean(ys)
    xx, yy = fsum((v - mx)**2 for v in xs), fsum((v - my)**2 for v in ys)
    cross = fsum((x - mx) * (y - my) for x, y in xy)
    r = min(1., max(-1., cross / (sqrt(xx) * sqrt(yy))))
    df = len(xy) - 2
    slope = cross / xx
    residual = st.variance(y - slope * x for x, y in xy) * (len(xy) - 1)
    rr = residual / yy
    if rr <= 64 * math.ulp(1.)**2:
        rr = 0.
    p = special.betainc(df / 2, 0.5, min(1., rr))
    if method == "linear":
        se = sqrt(residual / xx / df)
        margin = -special.stdtrit(df, alpha / 2) * se
        return dict(slope=slope, intercept=(my + oy) - (mx + ox) * slope, r2=r * r, df=df, p=p, se=se, low=slope - margin, high=slope + margin)
    return {("rho" if method == "spearman" else "r"): r, "df": df, "p": p}


def compare_stats(actual, reference, path):
    for name, target in reference.items():
        if name == "p" and 0 <= min(target, actual[name]) and max(target, actual[name]) < 1e-290:
            continue
        same(actual[name], target, path + "." + name)


def verify_pairs(rows, order, alpha, records):
    """Construct the contrast list anew from the original eligible observations."""
    from itertools import combinations
    by = defaultdict(list)
    for row in rows:
        by[row[2]].append(row)
    size = len(order) * (len(order) - 1) // 2
    same(len(records), size, "number of contrasts")
    pairs = []
    for i, (first, second) in enumerate(combinations(order, 2)):
        left = by[first]
        right = by[second]
        values = recompute(left + right, [first, second], "welch", alpha)
        n1, n2 = len(left), len(right)
        values.update(first=first, second=second, n1=n1, n2=n2, n=n1 + n2)
        compare_stats(records[i], values, f"pairwise.{i}")
        pairs.append(values)
    corrections = adjusted_lookup([v["p"] for v in pairs], size)
    for i, (r, v) in enumerate(zip(records, pairs)):
        v["p_holm"] = corrections[v["p"]]
        compare_stats(r, {"p_holm": v["p_holm"]}, f"pairwise.{i}")
    return {"comparisons": size, "alpha": alpha, "method": "two-sided Welch, Holm", "recomputed": pairs}


def verify_model(rows, s):
    """Read back all plotted residuals by ID. Use a shifted origin and an independent normal quantile."""
    n = len(rows)
    points = s.get("model_rows", [])
    ids = {r[0]: (r[3], r[4]) for r in rows}
    need(len(ids) == n == len(points) and set(ids) == {r["id"] for r in points}, "model observation identity differs")
    slope = s["test"]["slope"]
    ox = min(x for x, y in ids.values())
    oy = min(y for x, y in ids.values())
    delta = {k: (x - ox, y - oy) for k, (x, y) in ids.items()}
    center = st.mean(x for x, y in delta.values())
    offset = st.mean(y - slope * x for x, y in delta.values())
    ss = fsum((x - center)**2 for x, y in delta.values())
    scale = sqrt(fsum(r["residual"]**2 for r in points) / (n - 2))
    same(s["diagnostics"]["residual_se"], scale, "residual scale")
    limit = 64 * math.ulp(1.) * max(max(abs(x * slope), abs(y)) for x, y in delta.values())
    normal = st.NormalDist()
    previous = -math.inf
    for i, p in enumerate(points):
        k = p["id"]
        need((p["x"], p["y"]) == ids[k], "model inputs differ")
        x, y = delta[k]
        target = y - slope * x - offset
        need(math.isclose(p["residual"], target, abs_tol=limit, rel_tol=1e-10), "model residual differs for " + k)
        need(math.isclose(p["fitted"], p["y"] - target, abs_tol=limit, rel_tol=1e-10), "model prediction differs for " + k)
        same(p["leverage"], 1 / n + (x - center)**2 / ss, "leverage")
        same(p["scaled"], p["residual"] / scale, "scaled residual")
        same(p["normal_quantile"], normal.inv_cdf((i + .5) / n), "normal quantile")
        need(p["residual"] >= previous, "quantile order differs")
        previous = p["residual"]
    same(fsum(p["leverage"] for p in points), 2.0, "sum of leverages")
    return {"checked": n, "residual_se": scale, "rank": 2}


def verify_substitution(data, observations, a, order, s):
    """Apply converted values using the comparison table, independently of the main replacement map."""
    result = s["substitution"]
    fields = {a["y"]: 4}
    if a.get("x"):
        fields[a["x"]] = 3
    rows = {u[0]: list(u) for u in observations}
    measured = set()
    extra = set()
    for item in data["comparisons"]:
        if item["reason"] in ("both_missing", "equal"):
            continue
        name = item["column"]
        k = item["id"]
        if name not in fields:
            extra.add(k)
            continue
        measured.add(k)
        if k in rows:
            j = fields[name]
            same(rows[k][j], float(item["primary"]), "primary measurement")
            rows[k][j] = float(item["converted"])
    need(result["retained"] == sorted(measured & rows.keys()) and result["excluded"] == sorted(measured - rows.keys()) and
         result["other_fields_only"] == sorted(extra - measured), "different affected units")
    metric = result["quantity"]
    replacement = recompute(list(rows.values()), order, a["method"], a["alpha"])[metric]
    same(result["substituted"], replacement, "substitution." + metric)
    same(result["primary"], s["test"][metric], "main value." + metric)
    same(result["change"], result["substituted"] - result["primary"], "substitution.change")
    return {"quantity": metric, "replacement": replacement, "units": len(rows)}


def verify(data, plan, a, c, s):
    expected = rows_again(data, plan, a)
    actual = sorted((v["id"], v["unit_id"], v["group"], v["x"], v["y"], tuple(v["lines"])) for v in c["values"])
    need(len(actual) == len(expected), "independent sample count differs")
    for left, right in zip(actual, expected):
        need(left[:4] == right[:4] and left[5] == right[5] and math.isclose(left[4], right[4], rel_tol=1e-12, abs_tol=0),
             f"unit or value mismatch {left} vs {right}")
    same(s['n'], len({z[1] for z in expected}), "unit n")
    same(s['observations'], len(expected), "observation count")
    need([r["group"] for r in s["groups"]] == c["order"], "missing or reordered group summary")
    if a.get("x"):
        same(s.get("distinct_pairs", 0), len({(r[3], r[4]) for r in expected}), "coordinate count")
    need(Counter(j for r in expected for j in r[5]) == Counter(v["line"] for v in c["ledger"] if v["included"]),
         "retention mask differs")
    for row in s["groups"]:
        v = [q[4] for q in expected if q[2] == row["group"]]
        same(row["n"], len(v), "group n")
        if v:
            same(row["mean"], float(st.mean(v)), "group mean")
            if len(v) > 1:
                same(row["sd"], float(st.stdev(v)), "group SD")
    independent = {}
    if not s["issues"] and s["test"]:
        independent = recompute(expected, c["order"], a['method'], a['alpha'])
        compare_stats(s["test"], independent, "test")
        if a["method"] in ("paired", "welch"):
            sizes = Counter(row[2] for row in expected)
            n1, n2 = (sizes[v] for v in c["order"])
            compare_stats(s["test"], dict(n1=n1, n2=n2, n=n1 if a["method"] == "paired" else n1 + n2), "test")
    check = dict(units=s["n"], rows=len(expected), fields=independent, source_choices=verify_range(data, a, c, s),
                 scope="Recomputed eligibility, key, values, group counts/means/SD and listed fields. Shares input projection, plan and distribution library.")
    if (s.get("substitution") or {}).get("applicable"):
        check["substitution"] = verify_substitution(data, expected, a, c["order"], s)
    if a["method"] == "linear" and s["test"] and not s["issues"]:
        check["residuals"] = verify_model(expected, s)
    if a.get("pairwise") and (not s["issues"] or s["pairwise"]):
        check["pairwise"] = verify_pairs(expected, c["order"], a["alpha"], s["pairwise"])
    return check


def adjusted_lookup(probs, total):
    """For each raw p, count remaining hypotheses at every smaller cutoff, including ties."""
    from bisect import bisect_left
    raw = sorted(probs)
    lookup = {}
    previous = 0.
    for p in sorted(set(raw)):
        previous = min(1., max(previous, p * (total - bisect_left(raw, p))))
        lookup[p] = previous
    return lookup


def verify_holm(good, total, checks):
    lookup = adjusted_lookup([s["test"]["p"] for s in good], total)
    for s in good:
        value = lookup[s["test"]["p"]]
        same(s["test"]["p_holm"], value, "family.p_holm")
        checks[s["name"]]["family"] = {"size": total, "valid": len(good), "p_holm": value}


def verify_range(data, a, c, s):
    """Rebuild the extreme estimates from aligned readings by choosing minima/maxima within each arm."""
    from fractions import Fraction
    v = s.get("versions") or {}
    if not v.get("applicable"):
        return {}
    pairs = {}
    for r in data["comparisons"]:
        if r["column"] == a["y"] and r["reason"] == "different":
            pairs[r["id"]] = (Fraction(str(r["primary"])), Fraction(str(r["converted"])))
    first, second = c["order"]
    values = {first: [], second: []}
    seen = set()
    witness = set(v["smallest_reversal"] or [])
    for row in c["values"]:
        i = row["id"]
        x = Fraction(str(data["records"][row["lines"][0] - 1]["data"][a["y"]]))
        if i in pairs:
            seen.add(i)
        original, alt = pairs.get(i, (x, x))
        need(original == x, "different primary response in comparison")
        values[row["group"]].append((x, alt, x if i not in witness else alt))
    need(seen == {change["id"] for change in v["changes"]}, "missing record-wise influence")
    need(sorted(pairs.keys() - seen) == v["excluded_conflicts"], "excluded conflict mismatch")

    def estimate(g, take):
        return sum(take(r) for r in values[g]) / len(values[g])
    original = lambda pair: pair[0]
    alternative = lambda pair: pair[1]
    which = lambda pair: pair[2]
    lo = lambda pair: min(pair[:2])
    hi = lambda pair: max(pair[:2])
    low = estimate(first, lo) - estimate(second, hi)
    high = estimate(first, hi) - estimate(second, lo)
    ref = estimate(first, original) - estimate(second, original)
    other = estimate(first, alternative) - estimate(second, alternative)
    for name, num in (("min_difference", low), ("max_difference", high), ("primary", ref), ("other", other)):
        same(v[name], float(num), "source range." + name)
    same(v["spans_zero"], bool(low <= 0 <= high), "range crosses or touches zero")
    same(v["opposite_signs"], bool(low < 0 < high), "opposing signs")
    if witness:
        need((estimate(first, which) - estimate(second, which)) * ref < 0, "reversal witness failed")
    return {"lower": float(low), "upper": float(high), "n_conflicts_kept": len(seen)}
