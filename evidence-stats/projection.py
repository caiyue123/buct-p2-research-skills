"""Name fields without changing statistics. Preserve the exact mapping with the plan."""

import re

import contract


def spec_fields(spec):
    if isinstance(spec, list):
        return {
            contract.descriptor(k): ({} if isinstance(k, str) else k)
            for k in spec
            if contract.descriptor(k) and not (isinstance(k, dict) and k.get("required") is False)
        }
    if not isinstance(spec, dict):
        return {}
    if isinstance(spec.get("properties"), dict):
        props = spec["properties"]
        names = spec.get("required", props)
        return (
            {k: props.get(k, {}) for k in names if isinstance(k, str)}
            if isinstance(names, (list, dict))
            else {}
        )
    out = {}
    for k, v in spec.items():
        if k in ("required", "required_fields") and isinstance(v, list):
            out.update(spec_fields(v))
        elif not (isinstance(v, dict) and v.get("required") is False):
            out[k] = v
    return out


def scope(f):
    e = {
        **f,
        "analysis": "analysis.csv",
        "records": "records.csv",
        "snapshot": "snapshot.json",
        "plan": "plan.json",
        "verification": "verification.json",
        "results": f["items"],
        "by_id": {v["id"]: v for v in f["items"]},
    }
    if len(f["items"]) == 1:
        v = f["items"][0]
        e = {**v, **e}
        if v.get("comparisons"):
            for k in ("simultaneous_ci", "holm_p", "adjusted_p"):
                if k not in e and all(k in row for row in v["comparisons"]):
                    e[k] = [row[k] for row in v["comparisons"]]
            e["raw_p"] = [row["p"] for row in v["comparisons"]]
        if v.get("method") in ("pearson", "spearman"):
            e["r"] = v.get("estimate")
        if v.get("method") in ("ols", "linear"):
            e["slope"] = v.get("estimate")
        if v.get("method") in ("ols",) and v["covariance"] == "HC3":
            e["hc3_se"] = v.get("se")
        if len(v["groups"]) == 1:
            e.update({k: t for k, t in v["groups"][0].items() if k not in e})
    return e


def semantic(name, vector, e):
    """Common statistical notation, restricted to the selected measure and shape.
    Every generated binding is printed for review. Never infer a design or comparison order."""
    k = re.sub("[^a-z0-9]+", "_", name.lower()).strip("_")
    m = e["method"]
    if not vector:
        if k in ("p_adjusted", "adjusted_p", "p_adj", "adj_p") and "holm_p" in e:
            return "$holm_p"
        if k in ("delta_per_reading", "reading_difference", "raw_reading_delta") and "reading_delta" in e:
            return "$reading_delta"
        if m == "spearman" and k in ("rho", "spearman_r", "spearman_rho"):
            return "$estimate"
        if m == "pearson" and k in ("pearson_r", "pearson"):
            return "$estimate"
        if m in ("welch", "student", "paired") and k in (
            "diff",
            "delta",
            "mean_difference",
            "mean_diff",
            "difference",
        ):
            return "$estimate"
        if m in ("welch", "student") and k in ("cohen_d", "cohens_d", "pooled_d"):
            return "$standardized"
        if m == "paired" and k in ("dz", "cohen_dz", "cohens_dz"):
            return "$standardized"
        if m == "ols":
            if k in ("unadjusted", "unadjusted_slope", "crude_slope", "slope_unadjusted"):
                return "$crude"
            if k in ("beta", "adjusted_slope", "slope_adjusted"):
                return "$estimate"
            if k in ("hc3", "se_hc3", "hc3_se") and e.get("covariance") == "HC3":
                return "$se"
        if m in ("anova", "welch_anova") and e.get("df"):
            if k in ("df1", "df_between", "df_numerator"):
                return "$df.0"
            if k in ("df2", "df_within", "df_denominator"):
                return "$df.1"
        if k in ("ci_low", "ci_lower", "ci_min") and "ci" in e:
            return "$ci.0"
        if k in ("ci_high", "ci_upper", "ci_max") and "ci" in e:
            return "$ci.1"
        return None
    if m in ("welch", "student") and k in ("cohen_d_ci", "cohens_d_ci", "pooled_d_ci"):
        return "$standardized_ci"
    if m == "paired" and k in ("dz_ci", "cohen_dz_ci"):
        return "$standardized_ci"
    if e.get("groups") and m in ("pearson", "spearman", "linear", "ols"):
        if k in (
            "pair_n",
            "n_pair",
            "n_pairs",
            "n_paired",
            "paired_n",
            "n_complete",
            "valid_pairs",
            "complete_n",
            "n_by_group",
        ):
            return "$groups.*.n"
        if k in (
            "within",
            "within_r",
            "group_r",
            "r_by_group",
            "r_within",
            "stratum_r",
            "within_group_r",
        ) and m in ("pearson", "spearman"):
            return "$groups.*.association"
        terms = {}
        for axis in ("x", "y"):
            title = re.sub("[^a-z0-9]+", "_", e[axis].lower()).strip("_")
            if title:
                for label in {axis, title, title.split("_")[-1]}:
                    terms.setdefault(label, set()).add(axis)
        for word, axes in terms.items():
            if len(axes) != 1:
                continue
            for stat, key in [("mean", "mean"), ("avg", "mean"), ("n", "n"), ("count", "n")]:
                if k in (word + "_" + stat, stat + "_" + word):
                    return "$groups.*." + next(iter(axes)) + "_" + key
    if e.get("comparisons"):
        opt = {
            "delta": "estimate",
            "diff": "estimate",
            "mean_diff": "estimate",
            "differences": "estimate",
            "estimates": "estimate",
            "raw_p": "p",
            "p_raw": "p",
            "p_holm": "holm_p",
            "holm": "holm_p",
            "p_adj": "adjusted_p" if e.get("posthoc") != "holm" else "holm_p",
            "lower": "simultaneous_ci.0",
            "upper": "simultaneous_ci.1",
            "simultaneous_lower": "simultaneous_ci.0",
            "simultaneous_upper": "simultaneous_ci.1",
            "bonferroni_lower": "simultaneous_ci.0",
            "bonferroni_upper": "simultaneous_ci.1",
        }
        token = k.removeprefix("pairwise_").removeprefix("pair_")
        if token in opt and opt[token].split(".")[0] in e["comparisons"][0]:
            if token.startswith("bonferroni") and e.get("posthoc") != "holm":
                return None
            return "$comparisons.*." + opt[token]


def select(k, rule, env):
    type_ = rule if isinstance(rule, str) else rule.get("type") if isinstance(rule, dict) else None
    vector = (
        type_ == "array"
        or (isinstance(type_, str) and "[" in type_)
        or (isinstance(type_, list) and "array" in type_)
    )
    if isinstance(rule, dict) and "properties" in rule and k in env["by_id"]:
        item = env["by_id"][k]
        sub = {}
        for field, subrule in spec_fields(rule).items():
            child = {"items": [item], **item, "by_id": {}, "source": {}}
            route = select(field, subrule, child)
            if field == "slope" and item.get("method") in ("linear", "ols"):
                route = "$estimate"
            if field in ("r", "correlation") and item.get("method") in ("spearman", "pearson"):
                route = "$estimate"
            if not isinstance(route, str) or route[1:].split(".")[0] not in item:
                return None
            sub[field] = "$by_id." + k + "." + route[1:]
        if sub:
            return sub
    if k in env and (not vector or isinstance(env[k], list)):
        return "$" + k
    if k.endswith("_path") and k[:-5] in env and isinstance(env[k[:-5]], str):
        return "$" + k[:-5]
    if k in env["source"] and k in ("n_input", "extra_copies", "key_excess", "sql", "sha256", "profile"):
        return "$source." + k
    aliases = {
        "p_value": "p",
        "pvalue": "p",
        "confidence_interval": "ci",
        "ci95": "ci",
        "interpretation": "conclusion",
        "plot": "figure",
        "plot_path": "figure",
        "script": "code",
        "code_path": "code",
        "cleaned_data": "cleaned",
        "group_order": "order",
        "group_stats": "groups",
        "summary_stats": "groups",
        "correlation": "r",
        "standard_error": "se",
        "r_squared": "r2",
        "adjusted_r_squared": "adjusted_r2",
        "n_total": "n",
        "f_statistic": "F",
        "t_statistic": "t",
        "coefficient": "estimate",
        "eta_squared": "eta2",
    }
    if k == "ci95" and env.get("alpha") != 0.05:
        return None
    if k in aliases and aliases[k] in env and (not vector or isinstance(env[aliases[k]], list)):
        return "$" + aliases[k]
    if len(env["items"]) == 1:
        alias = semantic(k, vector, env)
        if alias:
            return alias
    if "groups" in env and env["groups"]:
        field = k.removeprefix("group_")
        field = {
            "means": "mean",
            "sds": "sd",
            "medians": "median",
            "ns": "n",
            "counts": "n",
            "std": "sd",
            "stds": "sd",
            "correlations": "association",
            "rs": "association",
        }.get(field, field)
        if field in env["groups"][0] and (
            vector or k.startswith("group_") or k in ("means", "sds", "counts", "medians")
        ):
            return "$groups.*." + field
    if vector and env.get("comparisons"):
        field = k.removeprefix("pairwise_")
        field = {"differences": "estimate", "deltas": "estimate", "raw_p": "p", "holm": "holm_p"}.get(
            field, field
        )
        if field in env["comparisons"][0]:
            return "$comparisons.*." + field
    if vector and len(env["items"]) > 1 and all(k in row for row in env["items"]):
        return "$items.*." + k


def build(f, plan, case):
    env = scope(f)
    spec = case.get("output_contract", {})
    fields = spec_fields(spec)
    user = plan.get("fields", {})
    if not isinstance(user, dict) or "case_id" in user and user["case_id"] != "$case_id":
        raise ValueError("fields is a mapping. case_id is copied from the case")
    strict = isinstance(spec, dict) and spec.get("additionalProperties") is False
    result = {"case_id": f["case_id"]}
    if not strict:
        result.update(
            status=f["status"],
            report=f["report"],
            figure=f["figure"],
            code=f["code"],
            evidence=f["evidence"],
            sources=f["sources"],
            changes=f["changes"],
            cleaned=f["cleaned"],
            uncertainty=[dict(id=v["id"], ci=v.get("ci"), limitations=v["issues"]) for v in f["items"]],
        )
        if not fields and not user:
            result["items"] = f["items"]
    bind = {}
    missing = {}
    suggestions = {}
    for k in dict.fromkeys([*fields, *user]):
        if k == "case_id":
            continue
        guess = select(k, fields.get(k, {}), env)
        path = user[k] if k in user else guess
        if k in user and isinstance(guess, str) and guess != path:
            try:
                a = contract.project(guess, env)
                b = contract.project(path, env)
                if not contract.equivalent(a, b):
                    suggestions[k] = guess
            except ValueError:
                suggestions[k] = guess
        if path is None and k not in user:
            if k not in result:
                missing[k] = "choose a path"
            continue
        try:
            result[k] = contract.project(path, env)
            bind[k] = path
        except ValueError as exc:
            missing[k] = str(exc)
    return result, dict(
        mapping=bind, unresolved=missing, manual=list(user), strict=strict, alternatives=suggestions
    )


def catalog(f):
    def fields(x):
        return " ".join(
            k
            for k, v in x.items()
            if k
            not in (
                "warnings",
                "design",
                "id",
                "alpha",
                "name",
                "seed",
                "issues",
                "status",
                "independence_basis",
                "flow",
                "source_keys",
            )
        )

    a = f["items"][0]
    lines = ["sources report figure code cleaned changes source.extra_copies items.*.estimate by_id.ID.p"]
    lines.append(("items.0." if len(f["items"]) > 1 else "Single result  ") + fields(a))
    for name in ("groups", "comparisons", "coefficients"):
        if a.get(name):
            lines.append(name + ".*.  " + fields(a[name][0]))
    lines.append(
        "Read facts.json for values. For arrays use e.g. --map count=groups.*.n . For nested fields use plan.fields."
    )
    return "\n".join(lines)


def add_mapping(plan, pairs):
    fields = dict(plan.get("fields", {}))
    for pair in pairs:
        k, sep, t = pair.partition("=")
        if not k or not sep or not t:
            raise ValueError(
                "Use --map output_field=path without a dollar sign. Example: --map counts=groups.*.n . $ is only required inside JSON plans."
            )
        path = t.lstrip("$").lstrip(".")
        fields[k] = "$" + path
    if fields:
        plan["fields"] = fields
    return plan
