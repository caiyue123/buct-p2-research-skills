"""Resolve field roles and prespecified comparison families, independent of results."""

import re
from pathlib import Path

from rows import get

TWO = {"paired", "welch", "student"}
ASSOC = {"pearson", "spearman", "linear", "ols"}
MULTI = {"welch_anova", "anova", "kruskal"}
OPTIONS = set(
    """input basis table sql params population mirror delimiter encoding key missing numeric_missing
bounds number_format duplicates include design independence_basis method group order y unit x x_unit
pair unit_id replicates replicate_basis incomplete_pairs pair_exclusion_basis equal_variance_basis pool_basis
contrasts pairwise posthoc p_method permutation_basis permutations alpha seed practical_difference
roster_range range_basis title fields figure labels names cluster_by cluster_basis adjust factors covariance
units family family_basis id notes language favorable source_only""".split()
)
SHARED = set(
    "input table sql params population mirror delimiter encoding key duplicates number_format basis fields jobs title figure source_only".split()
)


def quoted(s):
    return '"' + s.replace('"', '""') + '"'


def array(a, label):
    if isinstance(a, str):
        a = [a]
    if (
        not isinstance(a, list)
        or not all(isinstance(u, str) and u.strip() for u in a)
        or len(set(a)) != len(a)
    ):
        raise ValueError(label + " needs distinct, nonempty strings")
    return a


def combine_codes(left, right):
    """Preserve declared missing codes when a job adds a second code or another variable."""
    result = {}
    for d in (left, right):
        if not isinstance(d, dict):
            raise ValueError("missing codes require a field-to-list mapping")
        for name, codes in d.items():
            if not isinstance(codes, list) or any(
                type(k) not in (str, float, int, type(None)) for k in codes
            ):
                raise ValueError("missing codes for " + name + " must be a list of simple values")
            for k in codes:
                if k not in result.setdefault(name, []):
                    result[name].append(k)
    return result


def default_table(c, base, explicit_key):
    """Only one unambiguous table. A declared primary key is a row key, not evidence of independence."""
    import sqlite3
    from contextlib import closing

    if "sql" in c or ("table" in c and explicit_key):
        return
    path = (base / c["input"]).resolve()
    if path.suffix.lower() not in (".db", ".sqlite3", ".sqlite"):
        return
    if not path.is_relative_to(base.resolve()) or not path.is_file() or Path(str(path) + "-wal").exists():
        raise ValueError("check input directory, database filename and consistent SQLite backup")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        if "table" not in c:
            names = [
                t
                for (t,) in db.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('view','table') AND name NOT LIKE 'sqlite_%'"
                )
            ]
            if len(names) != 1:
                raise ValueError("choose the source using --table or --sql. Available: " + str(names[:20]))
            c["table"] = names[0]
        if not explicit_key:
            pk = sorted(
                (v[5], v[1]) for v in db.execute("PRAGMA table_info(" + quoted(c["table"]) + ")") if v[5]
            )
            c["key"] = [k for rank, k in pk]


def setup(plan, base):
    c = dict(plan)
    if not isinstance(c.get("input"), str) or not c["input"].strip():
        raise ValueError("input must be a filename under the input directory")
    if type(c.get("source_only", False)) is not bool:
        raise ValueError("source_only must be boolean")
    if c.get("source_only") and c.get("mirror"):
        raise ValueError("source_only and mirror are mutually exclusive")
    c.setdefault("basis", "按实际工单与输入文件核查，来源见 sources.json")
    c.setdefault("design", "按观测记录分析，抽样机制未确认")
    c.setdefault("key", [])
    c["key"] = array(c["key"], "key")
    default_table(c, base, "key" in plan)
    if "table" in c:
        if "sql" in c:
            raise ValueError("select table or sql, not both")
        c["sql"] = "SELECT * FROM " + quoted(c["table"])
        if c["key"]:
            c["sql"] += " ORDER BY " + ", ".join(map(quoted, c["key"]))
    if "population" in c and isinstance(c["population"].get("key"), str):
        c["population"] = dict(c["population"], key=[c["population"]["key"]])
    if c.get("duplicates", "error") not in ("error", "collapse_exact"):
        raise ValueError("resolve duplicate keys or use collapse_exact for confirmed identical re-imports")
    if type(c.get("figure", True)) is not bool:
        raise ValueError("figure must be boolean")
    if c.get("language", "zh") != "zh":
        raise ValueError("built-in text is Chinese. Supply a separate translation for another language.")
    if "key" in c and c.get("duplicates") == "collapse_exact" and not c["key"]:
        raise ValueError("collapse_exact needs a row key")
    dc = base / "dictionary.json"
    if dc.is_file():
        obj = get(dc)
        if isinstance(obj, dict):
            origin = obj.get("source")
            if isinstance(origin, str) and origin.strip() and "basis" not in plan:
                c["basis"] = origin + ("  " + obj["file"] if isinstance(obj.get("file"), str) else "")
            if isinstance(obj.get("design"), str) and obj["design"].strip() and "design" not in plan:
                c["design"] = obj["design"]
            if isinstance(obj.get("units"), dict):
                u = {k: v for k, v in obj["units"].items() if isinstance(v, str) and v.strip()}
                for key, v in c.get("units", {}).items():
                    if key in u and u[key] != v:
                        raise ValueError("unit disagrees with dictionary for " + key)
                c["units"] = {**u, **c.get("units", {})}
            # Apply only an explicit dictionary convention for named numeric fields.
            nums = obj.get("numeric", [])
            tags = obj.get("text_missing", [])
            if (
                isinstance(nums, list)
                and isinstance(tags, list)
                and tags
                and all(isinstance(x, str) for x in nums + tags)
            ):
                c["missing"] = combine_codes({f: tags for f in nums}, c.get("missing", {}))
            for name in ("missing", "numeric_missing"):
                declared = obj.get(name)
                if isinstance(declared, dict) and all(isinstance(tags, list) for tags in declared.values()):
                    c[name] = combine_codes(declared, c.get(name, {}))
    return c


def plans(raw, columns):
    cfg = dict(raw)
    jobs = cfg.pop("jobs", None)
    if jobs is None:
        jobs = [{}]
    if not isinstance(jobs, list) or not jobs:
        raise ValueError("jobs needs a nonempty list")
    result = []
    for job in jobs:
        if SHARED & set(job):
            raise ValueError("source, figure and contract options belong to the entire plan")
        q = {**cfg, **job}
        for opt in ("missing", "numeric_missing"):
            if opt in job:
                q[opt] = combine_codes(cfg.get(opt, {}), job[opt])
        if "units" in job:
            u = cfg.get("units", {})
            if any(k in u and v != u[k] for k, v in job["units"].items()):
                raise ValueError("job unit disagrees with data dictionary or shared plan")
            q["units"] = {**u, **job["units"]}
        if "outcomes" in q:
            if "y" in q or "unit" in q or not isinstance(q["outcomes"], dict) or not q["outcomes"]:
                raise ValueError("outcomes is a mapping from field to unit and replaces y/unit")
            endpoints = q.pop("outcomes")
            if q.get("method") != "describe":
                q.setdefault("family", q.get("id", "endpoints"))
            if "practical_difference" in q or "roster_range" in q:
                raise ValueError("use jobs with endpoint-specific thresholds")
        else:
            if not isinstance(q.get("y"), str):
                raise ValueError("give exactly one y or use outcomes")
            endpoints = {q["y"]: q.get("unit")}
        for y, u in endpoints.items():
            c = dict(q, y=y)
            if u is not None:
                c["unit"] = u
            name = c.get("id", "item" + str(len(result) + 1))
            if len(endpoints) > 1 and "id" in c:
                name += "_" + str(len(result) + 1)
            if (
                not isinstance(name, str)
                or not re.fullmatch(r"[\w-]{1,72}", name)
                or name in {v["id"] for v in result}
            ):
                raise ValueError("each job id must be unique, use letters, digits, - or _")
            c["id"] = name
            result.append(validate(c, columns))
    return result


def validate(c, columns):
    unknown = set(c) - OPTIONS
    if unknown:
        raise ValueError("unknown option " + str(sorted(unknown)) + ", see methods.md")
    m = c["method"]
    if m not in TWO | ASSOC | MULTI | {"describe", "mannwhitney", "categorical"}:
        raise ValueError("unsupported method. Keep the study question and adapt in work directory")
    for opt in ("input", "basis", "design"):
        if not isinstance(c.get(opt), str) or not c[opt].strip():
            raise ValueError("specify " + opt)
    c.setdefault("alpha", 0.05)
    c.setdefault("seed", 417)
    if type(c["alpha"]) not in (int, float) or not 0 < c["alpha"] < 1:
        raise ValueError("0 < alpha < 1 required")
    if type(c["seed"]) != int or c["seed"] < 0:
        raise ValueError("seed must be a nonnegative integer")
    if "family" in c and (not isinstance(c["family"], str) or not c["family"].strip() or m == "describe"):
        raise ValueError("give a nonempty family name for inferential endpoints")
    if m != "describe":
        if m == "paired":
            basis = "按对象之间相互独立作条件性估计，配对关系及对象间独立性待确认"
        elif c.get("cluster_by"):
            basis = "按簇间相互独立作条件性估计，实际分簇与抽样结构待确认"
        elif c.get("unit_id"):
            basis = "按分析单位之间相互独立作条件性估计，对象编号与抽样结构待确认"
        else:
            basis = "按记录相互独立作条件性估计，实际独立单位和抽样结构待确认"
        c.setdefault("independence_basis", basis)
        if not isinstance(c["independence_basis"], str) or not c["independence_basis"].strip():
            raise ValueError("explain independence or use describe")
    if "favorable" in c and (m not in TWO or c["favorable"] not in ("higher", "lower")):
        raise ValueError("favorable requires a two-arm difference and higher or lower")
    if m in TWO | MULTI | {"mannwhitney", "categorical"} and not c.get("group"):
        raise ValueError("group column required")
    if "order" in c:
        if not c.get("group") or not isinstance(c["order"], list):
            raise ValueError("order needs group and an array")
        c["order"] = array([str(g) for g in c["order"]], "order")
    if m in TWO | {"mannwhitney"} and len(c.get("order", [])) != 2:
        raise ValueError("supply order [first,second], contrast = first minus second")
    if m == "paired":
        if not c.get("pair"):
            raise ValueError("paired needs a subject ID in pair")
        c.setdefault("unit_id", c["pair"])
    elif {"pair", "incomplete_pairs", "pair_exclusion_basis"} & c.keys():
        raise ValueError("pair option without a paired design")
    if m in ASSOC:
        if not c.get("x") or c["x"] == c["y"]:
            raise ValueError("give distinct x and y")
        if m == "ols" and c.get("group"):
            raise ValueError("use factors in ols to adjust for categories")
        if c.get("group"):
            c.setdefault("pool_basis", "合并估计描述混合样本，分层结果另列")
    elif {"x", "x_unit", "pool_basis"} & c.keys():
        raise ValueError("unneeded exposure would change n")
    if m != "ols" and {"adjust", "factors", "covariance"} & c.keys():
        raise ValueError("choose ols for adjustment or a covariance estimator")
    if m == "ols":
        c.setdefault("covariance", "classic")
        if c["covariance"] not in ("classic", "HC3", "cluster"):
            raise ValueError("covariance must be classic, HC3 or cluster")
        if (c["covariance"] == "cluster") != bool(c.get("cluster_by")):
            raise ValueError("cluster covariance requires cluster_by and vice versa")
    for k in ("adjust", "factors", "cluster_by"):
        if k in c:
            c[k] = array(c[k], k)
    if "cluster_by" in c or "cluster_basis" in c:
        keys = c.get("cluster_by")
        if not keys or not c.get("cluster_basis"):
            raise ValueError("cluster_by requires cluster_basis")
        if (
            m not in ("pearson", "spearman", "ols")
            or c.get("group")
            or c.get("p_method", "asymptotic") != "asymptotic"
        ):
            raise ValueError(
                "blocks are supported for OLS or unstratified correlations without row permutation"
            )
        if {c["x"], c["y"]} & set(keys):
            raise ValueError("do not construct clusters from x or y")
    if m != "spearman" and {"p_method", "permutation_basis", "permutations"} & c.keys():
        raise ValueError("permutation options require spearman")
    if m in ("student", "anova") and not c.get("equal_variance_basis"):
        raise ValueError("explain the pooled variance assumption")
    if m not in ("anova", "welch_anova") and {"posthoc", "contrasts", "pairwise"} & c.keys():
        raise ValueError("pairwise options require ANOVA")
    if "contrasts" in c:
        if (
            not c["contrasts"]
            or not c.get("pairwise", True)
            or not isinstance(c["contrasts"], list)
            or not all(isinstance(z, list) for z in c["contrasts"])
        ):
            raise ValueError("contrasts must be a nonempty list of pairs")
        c["contrasts"] = [[str(z) for z in pair] for pair in c["contrasts"]]
    if type(c.get("pairwise", True)) != bool:
        raise ValueError("pairwise must be boolean")
    if c.get("posthoc", "holm") not in ("holm", "tukey", "games-howell") or (
        "posthoc" in c and not c.get("pairwise", True)
    ):
        raise ValueError("posthoc requires pairwise and a supported method")
    if c.get("posthoc") == "tukey" and m != "anova":
        raise ValueError("Tukey requires an equal variance design here")
    if m not in TWO and {"practical_difference", "roster_range", "range_basis"} & c.keys():
        raise ValueError("a target or bounds require a two-group mean difference")
    if "roster_range" in c and not c.get("unit_id"):
        raise ValueError("roster requires unit_id")
    if "roster_range" in c and c.get("include"):
        raise ValueError("define the actual roster before exclusions in a separate input")
    if m == "categorical" and c.get("replicates"):
        raise ValueError("categorical outcomes cannot be averaged")
    if set(c.get("units", {})) - set(columns):
        # A dictionary may cover columns omitted by a deliberate SELECT.
        if "sql" not in c and not c.get("units", {}).keys() & set(columns):
            raise ValueError("units use no known column")
    role = (
        [c[k] for k in ("y", "x", "group", "unit_id") if c.get(k)]
        + c.get("adjust", [])
        + c.get("factors", [])
    )
    array(role, "distinct analysis roles")
    if c["y"] in c["key"] or (c.get("x") and c["key"] == [c["x"]]):
        raise ValueError("do not treat an identifier as a measurement")
    if len(c["key"]) == 1 and c["key"][0] in c.get("adjust", []) + c.get("factors", []):
        raise ValueError("A record key cannot be an OLS control. Use --key for row identity only.")
    if "include" in c:
        c["include"] = {
            k: array([str(z) for z in a] if isinstance(a, list) else str(a), "levels")
            for k, a in c["include"].items()
        }
        if m == "paired" and c["group"] in c["include"] and set(c["include"][c["group"]]) != set(c["order"]):
            raise ValueError("the two paired conditions in include and order must agree")
    needed = set(role + c["key"] + c.get("cluster_by", []) + list(c.get("include", {})))
    if needed - set(columns):
        raise ValueError("unknown fields " + str(needed - set(columns)) + "; actual columns " + str(columns))
    for y, opt in [("y", "unit"), ("x", "x_unit")]:
        if y not in c:
            continue
        u = c.get("units", {}).get(c[y])
        if u and c.get(opt) and c[opt] != u:
            raise ValueError("unit disagrees for " + c[y] + ", check units in dictionary")
        c.setdefault(opt, u or ("类别" if m == "categorical" else "原表刻度（单位待核）"))
        if not isinstance(c[opt], str) or not c[opt].strip():
            raise ValueError("invalid " + opt)
    for opt in ("missing", "numeric_missing", "bounds"):
        # A declared numeric code is a sentinel, not a request to recode the whole column.
        # Identifiers and levels remain text after checking that code.
        allowed = needed if opt != "bounds" else {c["y"], c.get("x"), *c.get("adjust", [])}
        x = c.get(opt, {})
        if not isinstance(x, dict) or set(x) - set(columns):
            raise ValueError("use actual input field names in " + opt)
        c[opt] = {f: v for f, v in x.items() if f in allowed}
    return c
