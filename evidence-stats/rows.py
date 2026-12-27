"""Workorder-defined analytic population. UTF-8 delimited files or a read-only SQLite query."""

import csv
import hashlib
import json
import math
import platform
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path

import numpy as np

# Scientific notation allowed, but Python-only literal syntax (1_00, etc.) is invalid.
DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


class GroupMismatch(ValueError):
    """Retain actual levels for display. Never infer or alter group identities."""

    def __init__(self, levels):
        super().__init__(f"missing or unexpected group, observed {levels}")
        self.levels = levels


def check_missing_codes(codes):
    if not isinstance(codes, dict) or any(
        not isinstance(v, list)
        or not all(DECIMAL.fullmatch(str(k)) and Decimal(str(k)).is_finite() for k in v)
        for v in codes.values()
    ):
        raise ValueError(
            "numeric_missing requires finite numeric codes by column. For text codes use missing."
        )


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def get(p):
    def exact_object(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError("duplicate JSON key: " + key)
            obj[key] = value
        return obj

    def reject_number(token):
        raise ValueError("nonfinite JSON number: " + token)

    return json.loads(
        Path(p).read_text(encoding="utf-8-sig"),
        object_pairs_hook=exact_object,
        parse_constant=reject_number,
        parse_float=lambda x: float(x) if math.isfinite(float(x)) else reject_number(x),
    )


def put(p, x):
    path = Path(p)
    raw = json.dumps(x, ensure_ascii=False, indent=2, allow_nan=False, default=lambda x: x.item()) + "\n"
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(raw, encoding="utf-8")
    tmp.replace(path)


def table(p, fields, rows):
    with Path(p).open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(fields)
        w.writerows(rows)


def sql_code(sql):
    """Blank SQLite comments, quoted tokens and named bindings for keyword checks only."""
    token = r"""--[^\n]*|/\*.*?(?:\*/|\Z)|'(?:''|[^'])*'|"(?:""|[^"])*"|\x60(?:\x60\x60|[^\x60])*\x60|\[[^\]]*\]|[:@$][\w$]+"""
    return re.sub(token, " ", sql, flags=re.S).strip()


def confirm_population(db, plan, fields, records):
    """Reconcile the requested unit of analysis before any exclusions or deduplication."""
    spec = plan.get("population")
    statement = plan.get("sql", "")
    # Require a separate denominator for explicit joins. Indirect joins via views
    # and other relational operations still need a workorder-level decision.
    if spec is None:
        if re.search(r"(?<![\w$])join(?![\w$])", sql_code(statement), re.I):
            raise ValueError("JOIN requires population.sql, key and basis for an independent comparison")
        return {"status": "not supplied", "rows_after_query": len(records)}
    query = spec.get("sql", "").strip()
    keys = spec.get("key", plan.get("key"))
    if (
        not spec.get("basis")
        or not isinstance(keys, list)
        or not keys
        or len(set(keys)) != len(keys)
        or not all(isinstance(k, str) and k in fields for k in keys)
    ):
        raise ValueError("population requires an explicit basis and valid key columns")
    if not re.match(r"^(select|with)\b", sql_code(query), re.I):
        raise ValueError("population check requires a read-only reference query")
    normalize = lambda sql: " ".join(sql.rstrip(" ;").lower().split())
    if normalize(query) == normalize(statement) and spec.get("params", []) == plan.get("params", []):
        raise ValueError("provide an independent population query, not the analysis query")
    cur = db.execute(query, spec.get("params", []))
    columns = [v[0] for v in cur.description]
    if len(set(columns)) != len(columns) or set(keys) - set(columns):
        raise ValueError("reference result must expose the same key names exactly once")

    def multiset(rows, cols):
        ix = [cols.index(k) for k in keys]
        ids = Counter()
        for row in rows:
            key = tuple(row[j] for j in ix)
            if any(x is None or isinstance(x, bytes) or not str(x).strip() for x in key):
                raise ValueError("missing or opaque population identifier")
            ids[key] += 1
        return ids

    target = multiset(cur, columns)
    actual = multiset(records, fields)
    if not target:
        raise ValueError("empty reference population")
    if any(x != 1 for x in target.values()):
        raise ValueError("reference keys are not unique, specify the full observational unit")
    missing = target - actual
    extra = actual - target
    diff = dict(
        missing=sum(missing.values()),
        unexpected_or_repeated=sum(extra.values()),
        missing_examples=list(missing)[:4],
        extra_examples=list(extra)[:4],
    )
    if missing or extra:
        raise ValueError("population mismatch " + json.dumps(diff, ensure_ascii=False))
    return dict(
        status="matched",
        keys=keys,
        expected=len(target),
        rows_after_query=len(records),
        basis=spec["basis"],
        sql=query,
        params=spec.get("params", []),
        **diff,
    )


def source(c, base):
    path = (base / c["input"]).resolve()
    if Path(c["input"]).is_absolute() or not path.is_relative_to(base.resolve()):
        raise ValueError("use a relative file within the input directory")
    digest = sha(path)
    meta = dict(
        sha256=digest,
        source=c["input"],
        basis=c["basis"],
        python=platform.python_version(),
        numpy=np.__version__,
    )
    if "sql" in c or path.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
        if Path(str(path) + "-wal").exists():
            raise ValueError("use a consistent SQLite backup with no external WAL")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            schema = db.execute(
                "SELECT name,sql FROM sqlite_master WHERE type IN ('table','view') ORDER BY name"
            ).fetchall()
            q = c.get("sql", "")
            if not re.match(r"^(select|with)\b", sql_code(q), re.I):
                raise ValueError("SELECT query required")
            cur = db.execute(q, c.get("params", []))
            fields = [col[0] for col in cur.description]
            rows = cur.fetchall()
            meta["population"] = confirm_population(db, c, fields, rows)
            meta.update(sql=q, params=c.get("params", []), schema=schema, sqlite=sqlite3.sqlite_version)
    else:
        if "population" in c:
            raise ValueError("population.sql requires a SQLite input")
        with path.open(encoding=c.get("encoding", "utf-8-sig"), newline="") as f:
            it = csv.reader(
                f, delimiter=c.get("delimiter", "\t" if path.suffix.lower() == ".tsv" else ","), strict=True
            )
            fields = next(it, [])
            rows = list(it)
    if (
        not fields
        or not all(f.strip() for f in fields)
        or len(set(fields)) != len(fields)
        or any(len(r) != len(fields) for r in rows)
    ):
        raise ValueError("ambiguous header or ragged rows; alias repeated columns")
    if sha(path) != digest:
        raise ValueError("input changed while reading")
    if any(
        isinstance(v, bytes) or isinstance(v, float) and not math.isfinite(v) for row in rows for v in row
    ):
        raise ValueError("resolve BLOB/non-finite fields in the source query before analysis")
    meta.update(fields=fields, n_input=len(rows))
    return [dict(zip(fields, r)) for r in rows], meta


def units(c, keep, excluded, rows, meta, raw, missing, allow_empty=False):
    """Preserve all contributors. A technical repeat and a duplicate import are different."""
    uid = c.get("unit_id")
    pair = c.get("pair")
    if "replicates" in c and not uid:
        raise ValueError("replicates require unit_id")
    if "incomplete_pairs" in c and (not pair or c.get("method") != "paired"):
        raise ValueError("incomplete_pairs requires a paired test")
    if c.get("incomplete_pairs", "error") not in ("error", "complete_only"):
        raise ValueError("unknown pair policy")
    if uid and pair and uid != pair:
        raise ValueError("resolve nested pairing before estimating")
    policy = c.get("replicates", "error")
    if policy not in ("error", "mean"):
        raise ValueError("unknown technical replicate policy")
    if policy == "mean" and (
        not c.get("replicate_basis") or not c.get("key") or c.get("x") or c.get("duplicates") == "retain"
    ):
        raise ValueError(
            "technical averaging needs a row key, approved basis, one outcome and resolved duplicate imports"
        )
    if pair and c.get("method") == "paired" and any(missing(pair, row[pair]) for row in rows):
        raise ValueError("unknown subject identifier, reconcile the pair roster first")
    if pair and c.get("method") == "paired" and any(missing(c["group"], row[c["group"]]) for row in rows):
        raise ValueError("missing paired condition, reconcile source assignments first")
    if uid and not pair and c.get("group"):
        all_arms = defaultdict(set)
        for i, row in enumerate(rows, 1):
            unit = raw(row[uid])
            if missing(uid, row[uid]):
                raise ValueError(f"missing independent unit at record {i}")
            arm = row[c["group"]]
            if not missing(c["group"], arm):
                all_arms[unit].add(raw(arm))
        if any(len(v) > 1 for v in all_arms.values()):
            raise ValueError("same unit spans different arms, check paired or repeated design")
    members = defaultdict(list)
    for entry in keep:
        record = entry["record"]
        original = rows[record - 1]
        if uid and missing(uid, original[uid]):
            raise ValueError("missing unit identifier")
        # Trace by source key, not by a new consecutive row number after filtering.
        item = raw(original[uid]) if uid else identity(c, original, record)
        members[item, entry["group"]].append(entry)
    if any(len(seq) > 1 for seq in members.values()) and policy != "mean":
        raise ValueError(
            "repeated readings per experimental unit, resolve technical repeats before inference"
        )
    # Single observed sides still constrain the full-roster contrast.
    meta["available"] = [
        dict(
            unit=u,
            group=g,
            value=math.fsum(r["y"] for r in seq) / len(seq),
            records=[r["record"] for r in seq],
        )
        for (u, g), seq in members.items()
    ]
    if pair and c.get("incomplete_pairs") == "complete_only":
        if not c.get("pair_exclusion_basis") or len(c.get("order", [])) != 2:
            raise ValueError("complete pairs require prespecified group order and exclusion basis")
        if any(g not in c["order"] for unit, g in members):
            raise ValueError("unexpected condition")
        complete = {u for u, g in members if all((u, a) in members for a in c["order"])}
        for key in list(members):
            if key[0] not in complete:
                for obs in members.pop(key):
                    excluded[obs["record"] - 1] = ["incomplete_pair"]
    links = []
    reduced = []
    for (item, arm), seq in members.items():
        ids = [v["record"] for v in seq]
        y = math.fsum(v["y"] for v in seq) / len(seq) if len(seq) > 1 else seq[0]["y"]
        reduced.append(dict(seq[0], y=y))
        links.append(dict(record=ids[0], unit=item, group=arm, records=ids, value=y))
    used = [i for link in links for i in link["records"]]
    if sorted(used + [i + 1 for i in excluded]) != list(range(1, len(rows) + 1)):
        raise ValueError("source records do not partition into included and excluded")
    # Track records that disappeared entirely and units that still contributed other readings.
    by_record = {i: link for link in links for i in link["records"]}
    column = uid or pair
    group = c.get("group")
    original, retained, affected = (defaultdict(set) for _ in range(3))
    counts = defaultdict(Counter)
    flow = []
    for i, row in enumerate(rows, 1):
        arm = (None if missing(group, row[group]) else raw(row[group])) if group else "all"
        item = raw(row[column]) if column and not missing(column, row[column]) else None
        if not column:
            item = identity(c, row, i)
        if item is not None:
            original[arm].add(item)
        link = by_record.get(i)
        reasons = excluded.get(i - 1, [])
        counts[arm]["raw"] += 1
        if link:
            counts[arm]["contributing"] += 1
            if item is not None:
                retained[arm].add(item)
        elif reasons == ["duplicate"]:
            counts[arm]["duplicate"] += 1
        else:
            counts[arm]["other_excluded"] += 1
            if item is not None:
                affected[arm].add(item)
        flow.append(
            [
                i,
                arm,
                item,
                "used" if link else "|".join(reasons),
                link["record"] if link else None,
                link["value"] if link else None,
            ]
        )
    flows = []
    for arm, count in counts.items():
        part = dict(
            group=arm, **{k: count[k] for k in ("raw", "contributing", "duplicate", "other_excluded")}
        )
        if column:
            part.update(
                known_units=len(original[arm]),
                retained_units=len(retained[arm]),
                excluded_units=len(original[arm] - retained[arm]),
                partially_excluded_units=len(affected[arm] & retained[arm]),
            )
        flows.append(part)
    meta.update(record_map=flow, group_flow=flows)
    meta.update(
        unit_column=uid or pair,
        unit_links=links,
        n_independent=len({item for item, g in members}),
        contributed_readings=len(used),
        reduced_readings=len(used) - len(reduced),
    )
    if not reduced and not allow_empty:
        raise ValueError("no eligible records after pair policy")
    return reduced


def identity(c, r, i):
    cols = c.get("key", [])
    if not cols:
        return str(i)
    keys = [str(r[k]).strip() for k in cols]
    return keys[0] if len(keys) == 1 else json.dumps(keys, ensure_ascii=False, separators=(",", ":"))


def cohort(c, base, *, snapshot=None, allow_empty=False):
    rows, meta = source(c, base) if snapshot is None else snapshot
    meta = dict(meta)
    y, x, g = c["y"], c.get("x"), c.get("group")
    if x and x == y:
        raise ValueError("x and y must reference distinct measurements")
    if x and c.get("method") not in ("pearson", "spearman", "linear", "describe", "ols"):
        raise ValueError("unused x could silently remove rows; omit x for this analysis")
    pair = c.get("pair")
    keys = c.get("key", [])
    if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
        raise ValueError("key must be a list of columns")
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate column in key")
    if c.get("duplicates") == "collapse_exact" and not keys:
        raise ValueError("collapse_exact requires an explicit record key")
    covars = c.get("adjust", [])
    factors = c.get("factors", [])
    needed = set(
        keys
        + [k for k in [y, x, g, pair, c.get("unit_id")] if k]
        + c.get("cluster_by", [])
        + covars
        + factors
        + list(c.get("include", {}))
    )
    numeric = c.get("numeric_missing", {})
    for name in ("missing", "bounds"):
        spec = c.get(name, {})
        if not isinstance(spec, dict) or set(spec) - (needed if name == "missing" else {x, y, *covars}):
            raise ValueError(name + " must only reference fields used in this analysis")
        for field, values in spec.items():
            if not isinstance(values, list):
                raise ValueError(name + " requires a list per field")
            if name == "bounds":
                if len(values) != 2 or any(
                    v is not None and (type(v) not in (int, float) or not math.isfinite(v)) for v in values
                ):
                    raise ValueError("bounds require two finite numbers or null limits")
                if None not in values and values[0] > values[1]:
                    raise ValueError("bounds reversed for " + field)
    if set(numeric) - needed:
        raise ValueError("numeric_missing must reference a field used in this analysis")
    syntax = c.get("number_format", "scientific")
    if syntax not in ("decimal", "scientific"):
        raise ValueError("number_format must be decimal or scientific")
    check_missing_codes(numeric)
    if needed - set(meta["fields"]):
        raise ValueError("unknown columns " + str(needed - set(meta["fields"])))
    if not c["basis"] or not c.get("unit") or not c.get("design"):
        raise ValueError("document workorder, outcome unit and design")
    if c.get("duplicates", "error") not in ("error", "collapse_exact", "retain"):
        raise ValueError("unknown duplicate policy")

    def raw(v):
        return "" if v is None else str(v).strip()

    def missing(field, v):
        if not raw(v):
            return True
        if field in numeric and DECIMAL.fullmatch(raw(v).replace("−", "-")):
            try:
                val = Decimal(raw(v).replace("−", "-"))
                if any(val == Decimal(str(m)) for m in numeric[field]):
                    return True
            except InvalidOperation:
                pass
        for m in c.get("missing", {}).get(field, []):
            if raw(m) == raw(v):
                return True
            if isinstance(v, (int, float)) and DECIMAL.fullmatch(raw(m).replace("−", "-")):
                try:
                    if Decimal(str(v)) == Decimal(raw(m).replace("−", "-")):
                        return True
                except InvalidOperation:
                    pass
        return False

    ids = defaultdict(list)
    if keys:
        for i, r in enumerate(rows):
            k = tuple(raw(r[f]) for f in keys)
            if any(missing(f, r[f]) for f in keys):
                raise ValueError(f"incomplete key at query record {i + 1}")
            ids[k].append(i)
    excluded = {}
    duplicate_groups = []
    for key, seq in ids.items():
        if len(seq) < 2:
            continue
        equal = all(rows[j] == rows[seq[0]] for j in seq)
        duplicate_groups.append(dict(key=key, records=[j + 1 for j in seq], identical=equal))
        policy = c.get("duplicates", "error")
        if policy == "retain":
            continue
        if policy != "collapse_exact" or not equal:
            raise ValueError(
                f"resolve repeated key before inference: {key}, query rows {[j + 1 for j in seq]}"
            )
        for j in seq[1:]:
            excluded[j] = ["duplicate"]

    def parse(r, f, issues):
        value = raw(r[f]).replace("−", "-")
        if missing(f, r[f]):
            issues.append(f + ":missing")
            return
        if (
            syntax == "decimal"
            and isinstance(r[f], str)
            and "e" in value.lower()
            and DECIMAL.fullmatch(value)
            and value not in c.get("missing", {}).get(f, [])
        ):
            issues.append(f + ":invalid")
            return
        try:
            if not DECIMAL.fullmatch(value):
                raise ValueError()
            z = float(value)
            if not math.isfinite(z) or (z == 0 and not Decimal(value).is_zero()):
                raise ValueError()
        except (ValueError, InvalidOperation):
            issues.append(f + ":invalid")
            return
        if f in c.get("bounds", {}):
            lo, hi = c["bounds"][f]
            if (lo is not None and z < lo) or (hi is not None and z > hi):
                issues.append(f + ":outside_approved_bounds")
        return z

    keep = []
    for i, r in enumerate(rows):
        if i in excluded:
            continue
        issues = []
        for f, allowed in c.get("include", {}).items():
            if missing(f, r[f]) or raw(r[f]) not in allowed:
                issues.append(f + ":outside_scope")
        if issues:
            excluded[i] = issues
            continue
        a = parse(r, y, issues)
        b = parse(r, x, issues) if x else None
        cov = [parse(r, f, issues) for f in covars]
        cat = [raw(r[f]) for f in factors]
        for f in factors:
            if missing(f, r[f]):
                issues.append(f + ":missing")
        level = raw(r[g]) if g else "all"
        block = raw(r[pair]) if pair else None
        for f, v in [(g, level), (pair, block)]:
            if f and missing(f, r[f]):
                issues.append(f + ":missing")
        if issues:
            excluded[i] = issues
        else:
            keep.append(dict(record=i + 1, group=level, x=b, y=a, pair=block, cov=cov, cat=cat))
    if not keep and not allow_empty:
        raise ValueError("no eligible records; inspect units, query and exclusions")
    keep = units(c, keep, excluded, rows, meta, raw, missing, allow_empty)
    if c.get("cluster_by"):
        for r in keep:
            vals = rows[r["record"] - 1]
            if any(missing(k, vals[k]) for k in c["cluster_by"]):
                raise ValueError("missing cluster key among eligible pairs, resolve grouping first")
            r["block"] = tuple(raw(vals[k]) for k in c["cluster_by"])
    if x and keys:
        keep.sort(key=lambda v: tuple(raw(rows[v["record"] - 1][k]) for k in keys))
    # Recover the population before filtering on any endpoint. An empty group
    # must neither disappear from the report nor shrink a pre-specified family.
    levels = sorted({r["group"] for r in meta["group_flow"] if r["group"] is not None}) if g else ["all"]
    if g in c.get("include", {}):
        levels = c["include"][g]
    order = c.get("order", levels)
    if (
        not isinstance(order, list)
        or not all(isinstance(v, str) and v.strip() for v in order)
        or len(set(order)) != len(order)
        or set(levels) - set(order)
    ):
        raise GroupMismatch(levels)
    flags = {"x": [], "y": []}
    summaries = []
    for grp in order:
        sub = [r for r in keep if r["group"] == grp]
        if not sub:
            summaries.append(
                dict(group=grp, n=0, mean=None, sd=None, min=None, q1=None, median=None, q3=None, max=None)
            )
            continue
        arr = np.array([r["y"] for r in sub])
        q1, med, q3 = np.percentile(arr, [25, 50, 75])
        if len(sub) >= 4:
            for axis in ("x", "y") if x else ("y",):
                lo, hi = np.percentile([r[axis] for r in sub], [25, 75])
                span = 1.5 * (hi - lo)
                flags[axis].extend(r["record"] for r in sub if not lo - span <= r[axis] <= hi + span)
        summaries.append(
            dict(
                group=grp,
                n=len(arr),
                mean=math.fsum(arr) / len(arr),
                sd=(float(arr.std(ddof=1)) if np.ptp(arr) else 0.0) if len(arr) > 1 else None,
                min=float(arr.min()),
                q1=q1,
                median=med,
                q3=q3,
                max=float(arr.max()),
            )
        )
    meta.update(
        duplicate_groups=duplicate_groups,
        excluded=[dict(record=i + 1, reasons=excluded[i]) for i in sorted(excluded)],
        n_used=len(keep),
        iqr_review_only=sorted(set(flags["x"] + flags["y"])),
        iqr_by_axis=flags,
        empty_groups=[r["group"] for r in summaries if not r["n"]],
        exact_repeat_rows=len(rows) - len({tuple(r.values()) for r in rows}),
        source_rows=rows,
    )
    if len(keep) + len(excluded) + meta["reduced_readings"] != len(rows):
        raise ValueError("row accounting mismatch")
    return dict(log=meta, rows=keep, summary=summaries, order=order)


def paired_flow(c, d):
    """Classify the union of IDs before pair exclusion. Invalid records do not count as observations."""
    log = d["log"]
    seen = set()
    valid = {name: set() for name in c["order"]}
    for rec, group, unit, status, *_ in log["record_map"]:
        if unit is None or group not in valid:
            continue
        seen.add(unit)
        if status in ("used", "incomplete_pair"):
            valid[group].add(unit)
    left, right = (valid[name] for name in c["order"])
    complete = left & right
    gaps = {}
    available = {(r["unit"], r["group"]): r["value"] for r in log["available"]}
    sides = []
    for uid in sorted(seen - complete):
        gaps[uid] = {}
        for group in c["order"]:
            if uid in valid[group]:
                continue
            states = {
                state
                for _, g, u, state, *_ in log["record_map"]
                if uid == u and group == g and state != "duplicate"
            }
            gaps[uid][group] = sorted(states or {"absent"})
        sides.append(dict(unit=uid, values=[available.get((uid, g)) for g in c["order"]]))
    return dict(
        total=len(seen),
        order=c["order"],
        valid=[len(left), len(right)],
        complete=len(complete),
        gaps=gaps,
        sides=sides,
        only_first=sorted(left - right),
        only_second=sorted(right - left),
        neither=sorted(seen - left - right),
        paired_ids=sorted(complete),
    )
