"""Bind known roles to actual artifacts. Refuse to guess unknown result fields."""

import math
import re
from decimal import Decimal
from pathlib import Path

from cells import need, only, decimal
from files import inside, read_json

PATHS = dict(
    table="cleaned.csv",
    report="quality.md",
    lineage="lineage.csv",
    review="review.csv",
    summary="summary.json",
    rules="plan.json",
    code="code/clean.py",
    log="run.json",
    groups="groups.json",
)
ALIAS = dict(
    cleaned_table="table",
    cleaned_data="table",
    cleaned_csv="table",
    cleaned_records="table",
    cleaned_rows="table",
    cleaned_file="table",
    cleaned_dataset="table",
    clean_table="table",
    quality_report="report",
    data_quality_report="report",
    quality_summary="summary",
    review_list="review",
    review_queue="review",
    manual_review="review",
    review_table="review",
    cell_lineage="lineage",
    cell_mapping="lineage",
    cell_audit="lineage",
    provenance_map="lineage",
    duplicate_groups_file="groups",
    field_quality="field_quality",
    audit_trail="lineage",
    change_log="lineage",
    change_records="lineage",
    changes="lineage",
    provenance_table="lineage",
    script="code",
    run_log="log",
    rule_config="rules",
    uncertainties="uncertainty",
    run_status="status",
    merged_rows="merged",
    n_input="input_rows",
    n_output="output_rows",
    n_review="review_rows",
)
FILE_TYPES = ("path", "file", "file_path")
KINDS = dict(
    string=(str,),
    object=(dict,),
    array=(list,),
    boolean=(bool,),
    integer=(int,),
    number=(float, int, Decimal),
    null=(type(None),),
    path=(str,),
    file=(str,),
    file_path=(str,),
)
STATES = (
    ("partial", "needs_review", "incomplete", "review_required"),
    ("complete", "success", "ok", "completed"),
)


def standard(key):
    k = key.lower()
    if k.endswith("_path"):
        k = k[:-5]
    return ALIAS.get(k, k)


def descriptor(v):
    if isinstance(v, dict):
        return v
    if isinstance(v, str) and v in KINDS:
        return {"type": v}
    if isinstance(v, str) and re.fullmatch(r"[\w./-]+\.(?:csv|md|json|py|txt|tsv)", v):
        return {"type": "path", "value": v}
    return {}


def fields(spec):
    if isinstance(spec, list):
        out = {}
        for item in spec:
            k = (
                item
                if isinstance(item, str)
                else item.get("name", item.get("key"))
                if isinstance(item, dict)
                else None
            )
            need(
                isinstance(k, str) and k and k not in out, "unknown or duplicate field in contract list"
            )
            out[k] = descriptor(item) if isinstance(item, dict) else {}
        return out
    need(isinstance(spec, dict), "unrecognized output_contract, read the actual work order")
    if "properties" in spec:
        return {k: descriptor(v) for k, v in spec["properties"].items()}
    if "fields" in spec and isinstance(spec["fields"], list):
        return fields(spec["fields"])
    out = {}
    for k in ("required", "required_fields"):
        if isinstance(spec.get(k), list):
            out.update(fields(spec[k]))
    for k, v in spec.items():
        if k in (
            "required",
            "required_fields",
            "additionalProperties",
            "$schema",
            "$id",
            "title",
            "description",
            "type",
        ) and (k != "type" or v == "object"):
            continue
        out[k] = descriptor(v)
    return out


def walk(spec):
    for key, d in fields(spec).items():
        yield key, d
        if "properties" in d:
            yield from walk(d)


def destinations(spec, p):
    opts = p.get("paths", {})
    only(opts, ["table", "report", "lineage", "review", "summary", "groups"], "paths")
    paths = {**PATHS, **opts}
    fixed = {}
    for key, d in walk(spec):
        role = standard(key)
        v = d.get("const", d.get("value"))
        if role in paths and isinstance(v, str) and d.get("type", "path") in FILE_TYPES + ("string",):
            need(role not in fixed or fixed[role] == v, "conflicting filenames for " + role)
            fixed[role] = v
            if role not in ("rules", "code", "log") and role not in opts:
                paths[role] = v
            need(v == paths[role], "fixed filename conflicts with " + role)
    need(all(isinstance(s, str) and s for s in paths.values()), "path must be a nonempty string")
    need(len(set(s.casefold() for s in paths.values())) == len(paths), "overlapping output roles")
    for key, v in paths.items():
        inside(Path.cwd(), v, False)
        if key in ("table", "review", "lineage"):
            need(Path(v).suffix.lower() in (".csv", ".tsv"), "need an explicit exporter for " + v)
        if key == "report":
            need(Path(v).suffix.lower() in (".md", ".txt"), "export report in the required format")
        if key in ("summary", "groups"):
            need(Path(v).suffix.lower() == ".json", "JSON required for " + key)
        first = v.split("/")[0].lower()
        need(
            v == PATHS[key]
            or first
            not in ("code", "input", "run.json", "result.json", "plan.json", "verification.json"),
            "reserved path: " + v,
        )
    return paths


def state(spec, p, pending):
    mode = "partial" if pending else "complete"
    enums = [d["enum"] for key, d in walk(spec) if standard(key) == "status" and "enum" in d]
    selected = p.get("status", {}).get(mode)
    allowed = STATES[0 if pending else 1]
    if not selected:
        selected = next((x for x in allowed if all(x in e for e in enums)), None)
    need(
        isinstance(selected, str) and all(selected in e for e in enums),
        "map plan.status to the actual status enum",
    )
    need(selected.lower() not in STATES[1 if pending else 0], "status conflicts with unresolved issues")
    return selected


def resolve_value(value, ctx):
    if isinstance(value, dict):
        return {k: resolve_value(v, ctx) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_value(v, ctx) for v in value]
    if isinstance(value, str) and value.startswith("$"):
        v = ctx
        for key in value[1:].split("."):
            need(isinstance(v, dict) and key in v, "unbound reference " + value)
            v = v[key]
        return v
    return value


def same(a,b):
    if type(a) in (float,Decimal,int) and type(b) in (float,Decimal,int):
        return Decimal(str(a))==Decimal(str(b))
    if type(a)!=type(b):
        return False
    if isinstance(a, dict):
        return set(a)==set(b) and all(same(a[k],b[k]) for k in a)
    if isinstance(a, list):
        return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
    return a==b


def cast(v, d, name):
    kind = d.get("type")
    allowed = kind if isinstance(kind,list) else [kind]
    if isinstance(v,dict):
        props=d.get("properties",{})
        if d.get("additionalProperties") is False:
            v={k:x for k,x in v.items() if k in props}
        return {k:cast(x,descriptor(props.get(k,{})),name+"."+k) for k,x in v.items()}
    if isinstance(v,list):
        return [cast(x,descriptor(d.get("items",{})),name) for x in v]
    if type(v) is not str or not kind:
        return v
    if v=="" and "null" in allowed and "string" not in allowed:
        return None
    if "string" in allowed:
        return v
    if "number" in allowed:
        return decimal(v)
    if "integer" in allowed:
        z=decimal(v)
        need(z==int(z), "non-integer "+name)
        return int(z)
    return v


def expected(k, d, ctx):
    role = standard(k)
    kind = d.get("type")
    if role == "sources":
        item = descriptor(d.get("items", {}))
        if kind == "object":
            return cast(ctx["source_counts"],d,k)
        if kind == "array" and item.get("type") == "object":
            return cast(ctx["source_manifest"],d,k)
        if kind in (None, "array"):
            return ctx["source_files"]
    if role == "uncertainty" and kind == "string":
        return "\n".join(ctx["uncertainty"])
    if role == "summary" and (kind == "object" or "properties" in d):
        if d.get("properties"):
            obj = dict(ctx["stats"])
            for name in d["properties"]:
                mapped=standard(name)
                if name not in obj and mapped in ctx["stats"]:
                    obj[name]=ctx["stats"][mapped]
            return cast(obj,d,k)
        return ctx["stats"]
    if role=="field_quality" and kind in ("object","array"):
        cols=ctx["stats"]["fields"]
        return cast(cols if kind=="object" else [{"field":c,**x} for c,x in cols.items()],d,k)
    if role in ("review", "lineage", "table", "groups") and kind == "array":
        return cast(ctx[role + "_records"],d,k)
    if role in ctx:
        return ctx[role]
    if role in ctx["stats"] and type(ctx["stats"][role]) in (int, float):
        return ctx["stats"][role]
    return None


def bind(spec, ctx, manual, exact=False):
    def build(tree, explicit):
        data = dict(explicit)
        for k, d in fields(tree).items():
            e = expected(k, d, ctx)
            if e is not None:
                need(k not in data or same(data[k],e), "inconsistent binding for " + k)
                data[k] = e
            elif "properties" in d:
                data[k] = build(d, data.get(k, {}))
            elif k not in data:
                if "const" in d:
                    data[k] = d["const"]
                elif d.get("required") is not False and not optional(tree,k):
                    raise ValueError("supply plan.result." + k + " or write a task-specific exporter")
        return data

    out = build(spec, resolve_value(manual, ctx))
    out.setdefault("case_id", ctx["case_id"])
    # For an open contract, fill the runtime's provenance fields without duplicating equivalent roles.
    if not exact and not (isinstance(spec,dict) and spec.get("additionalProperties") is False):
        roles = {standard(k) for k,d in walk(spec)} | {standard(k) for k in out}
        for key in ("status","sources","uncertainty","change_log"):
            if standard(key) not in roles:
                out[key] = expected(key,{},ctx)
    return out


def optional(tree,k):
    return isinstance(tree,dict) and "properties" in tree and "required" in tree and isinstance(tree["required"],list) and k not in tree["required"]


def validate(case, root, ctx=None):
    obj = read_json(root / "result.json",precise=True)
    need(
        isinstance(obj, dict)
        and obj.get("case_id") == case["case_id"]
        and type(obj["case_id"]) == type(case["case_id"]),
        "case_id mismatch",
    )
    notes = []

    def value(v, d, loc, key, check_role=True):
        kind = d.get("type")
        kinds = kind if isinstance(kind, list) else [kind]
        if kind is not None and all(t in KINDS for t in kinds):
            need(any(type(v) in KINDS[t] for t in kinds), "wrong type " + loc)
        elif kind is not None:
            notes.append("manual type check " + loc)
        if isinstance(v, float):
            need(math.isfinite(v), "nonfinite " + loc)
        if "enum" in d:
            need(any(same(v,x) for x in d["enum"]), "unexpected enum " + loc)
        if "const" in d:
            need(same(v,d["const"]), "wrong constant " + loc)
        if isinstance(v,str):
            need(d.get("minLength",0) <= len(v) <= d.get("maxLength",len(v)), "string length "+loc)
        if type(v) in (int,float,Decimal):
            for label in ("minimum","maximum","exclusiveMinimum","exclusiveMaximum"):
                if type(d.get(label)) not in (int,float,Decimal):
                    continue
                x,y=Decimal(str(v)),Decimal(str(d[label]))
                need({"minimum":x>=y,"maximum":x<=y,"exclusiveMinimum":x>y,"exclusiveMaximum":x<y}[label],loc+" violates "+label)
        if "properties" in d or (isinstance(v, dict) and "required" in d):
            nested(v, d, loc + ".", check_role and standard(key) not in ("summary","field_quality"))
        if isinstance(v, list) and "items" in d:
            for i, x in enumerate(v):
                value(x, descriptor(d["items"]), loc + f"[{i}]", "", False)
        if isinstance(v, list):
            need(d.get("minItems", 0) <= len(v) <= d.get("maxItems", len(v)), "array length " + loc)
        role = standard(key)
        if ctx is not None and key and check_role:
            exp = expected(key, d, ctx)
            if exp is not None:
                need(
                    same(v,exp),
                    "wrong artifact, action, count or value for " + loc,
                )
        if (
            any(t in FILE_TYPES for t in kinds)
            or key.endswith("_path")
            or (check_role and role in PATHS and isinstance(v, str))
        ) and v is not None:
            need(isinstance(v, str) and v, "empty path " + loc)
            if "value" in d:
                need(v == d["value"], "wrong fixed filename " + loc)
            path = inside(root, v)
            need(path.stat().st_size > 0, "empty artifact " + loc)
            if path.suffix.lower() == ".json":
                read_json(path)
        for clause in (
            "$ref",
            "oneOf",
            "anyOf",
            "allOf",
            "if",
            "pattern",
            "format",
        ):
            if clause in d:
                notes.append(loc + ": inspect " + clause)

    def nested(data, tree, prefix, check_role=True):
        need(isinstance(data, dict), "expected object " + prefix)
        props = fields(tree)
        strict = isinstance(tree, dict) and tree.get("additionalProperties") is False
        if strict:
            need(
                set(data) <= set(props),
                "additional fields " + prefix + str(sorted(set(data) - set(props))),
            )
        req = tree.get("required", []) if isinstance(tree, dict) else []
        if isinstance(req, list):
            for key in req:
                if isinstance(key, str):
                    need(key in data, "missing " + prefix + key)
        for k, d in props.items():
            if k in data:
                value(data[k], d, prefix + k, k, check_role)
            else:
                need(d.get("required") is False or optional(tree,k), "missing " + prefix + k)

    nested(obj, case["output_contract"], "")
    return sorted(set(notes))
