"""Strict file I/O and the input-side check. Keep raw strings and physical line coordinates."""

import codecs
import csv
import hashlib
import json
import re
from decimal import Decimal
from collections import Counter
from pathlib import PureWindowsPath

from cells import FORM, OPS, affine, frac, need, only, validate_rule
import records as json_records

JSON_TABLE = (".json", ".jsonl", ".ndjson")


def unique(items):
    d = dict(items)
    need(len(d) == len(items), "duplicate JSON key")
    return d


def read_json(p, *, numeric_text=False, precise=False):
    def fail(x):
        raise ValueError("nonfinite JSON number: " + x)

    return json.loads(
        p.read_text("utf-8-sig"),
        object_pairs_hook=unique,
        parse_constant=fail,
        parse_float=str if numeric_text else Decimal if precise else float,
    )


def write_json(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.name == "result.json":
        def emit(v,level=0):
            if isinstance(v, Decimal):
                need(v.is_finite(), "non-finite JSON decimal")
                return str(v)
            if not isinstance(v,(dict,list)):
                return json.dumps(v,ensure_ascii=False,allow_nan=False)
            left, right = ("{","}") if isinstance(v,dict) else ("[","]")
            if not v: return left+right
            parts = [json.dumps(k,ensure_ascii=False)+": "+emit(x,level+1) for k,x in v.items()] if isinstance(v,dict) else [emit(x,level+1) for x in v]
            pad = "\n" + "  "*level
            return left + pad + "  " + (","+pad+"  ").join(parts) + pad + right
        p.write_bytes((emit(value)+"\n").encode("utf8"))
        return
    p.write_bytes(
        (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf8")
    )


def digest(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 256), b""):
            h.update(block)
    return h.hexdigest()


def files(d):
    return {p.relative_to(d).as_posix(): digest(p) for p in sorted(d.rglob("*")) if p.is_file()}


def inside(root, name, must_exist=True):
    need(
        isinstance(name, str)
        and name
        and not PureWindowsPath(name).drive
        and "\\" not in name
        and all(x not in ("", ".", "..") for x in name.split("/")),
        f"invalid relative path {name!r}",
    )
    p = root / name
    need(p.resolve().is_relative_to(root.resolve()), "outside folder: " + name)
    need(not must_exist or p.is_file(), "missing file: " + name)
    return p


def dialect(path, spec):
    enc = spec.get("encoding", "utf-8-sig")
    delim = spec.get("delimiter", "\t" if path.suffix.lower() == ".tsv" else ",")
    need(isinstance(enc, str) and enc.strip(), f"specify encoding for {path.name}")
    try:
        codec = codecs.lookup(enc).name
    except LookupError as ex:
        raise ValueError(f"unknown encoding for {path.name}: {enc}") from ex
    if codec == "utf-8":
        codec = "utf-8-sig"
    need(
        isinstance(delim, str) and len(delim) == 1 and delim not in '\0\r\n"',
        f"specify delimiter for {path.name}",
    )
    return codec, delim


def source_format(path, spec):
    """Check byte round trips under the declared codec. This alone cannot identify the right codec."""
    enc, delimiter = dialect(path, spec)
    raw = path.read_bytes()
    bom = next(
        (
            name
            for name, mark in [
                ("UTF-32LE", codecs.BOM_UTF32_LE),
                ("UTF-32BE", codecs.BOM_UTF32_BE),
                ("UTF-8", codecs.BOM_UTF8),
                ("UTF-16LE", codecs.BOM_UTF16_LE),
                ("UTF-16BE", codecs.BOM_UTF16_BE),
            ]
            if raw.startswith(mark)
        ),
        None,
    )
    codec = enc
    if enc == "utf-8-sig" and not bom:
        codec = "utf-8"
    if enc in ("utf-16", "utf-32") and bom and bom.lower().startswith(enc):
        codec = bom.lower()
    try:
        same = raw.decode(codec).encode(codec) == raw
    except UnicodeError:
        same = False
    if path.suffix.lower() in JSON_TABLE:
        delimiter=path.suffix.lower()[1:].upper()
    return dict(encoding=enc, bom=bom, delimiter=delimiter, byte_roundtrip=same)


def table_stream(path, spec=None):
    """Yield header first, then (physical start line, record)."""
    spec = spec or {}
    enc, delim = dialect(path, spec)
    if path.suffix.lower() in JSON_TABLE:
        yield from json_records.stream(path, spec, enc)
        return
    need("records" not in spec and "header" not in spec,"records and header apply to JSON sources only")
    with path.open(encoding=enc, newline="") as f:
        reader = csv.reader(f, delimiter=delim, strict=True)
        head = next(reader, [])
        need(
            head and all(k.strip() and "\0" not in k for k in head) and len(head) == len(set(head)),
            f"missing, empty or duplicate header: {path.name}",
        )
        yield head
        while True:
            line = reader.line_num + 1
            arr = next(reader, None)
            if arr is None:
                break
            need(
                len(arr) == len(head) and not any("\0" in s for s in arr),
                f"{path.name}:{line} malformed row; verify encoding/columns",
            )
            yield line, dict(zip(head, arr, strict=True))


def read_table(path, spec=None):
    records = table_stream(path, spec)
    return next(records), list(records)


def write_table(path, head, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=head,
            lineterminator="\r\n",
            delimiter="\t" if path.suffix.lower() == ".tsv" else ",",
        )
        w.writeheader()
        w.writerows(rows)


def declared(case):
    expected = case.get("sources")
    if not isinstance(expected, list):
        return []
    names = [x.get("path", x.get("file")) if isinstance(x, dict) else x for x in expected]
    if all(isinstance(x, str) and x.lower().endswith((".csv", ".tsv", ".txt")+JSON_TABLE) for x in names):
        return names
    return []


def source_specs(case, overrides):
    """Explicit plan > per-source declarations > case-wide declarations > file extension."""
    need(isinstance(overrides, list), "specify sources as an array")
    declared_specs = {
        d.get("path", d.get("file")): d for d in (case.get("sources") or []) if isinstance(d, dict)
    }
    sources = []
    for item in overrides:
        s = {"path": item} if isinstance(item, str) else item
        need(isinstance(s, dict) and isinstance(s.get("path"), str), "specify each source path")
        d = declared_specs.get(s["path"], {})
        opts = {}
        for name in ("encoding", "delimiter", "records", "header"):
            if name in ("records","header") and (not isinstance(d.get(name),str if name=="records" else list) or not s["path"].lower().endswith(JSON_TABLE)):
                continue
            setting = d.get(name, case.get(name))
            if setting is not None:
                opts[name] = setting
        sources.append({**opts, **s})
    return sources


def unusual(rows, field):
    """Point a reader at rare encodings; do not infer a missing code or repair."""
    forms = {}
    for line, row in rows:
        raw = row[field]
        shape = []
        if not raw.strip(): shape.append("space" if raw else "empty")
        elif raw.strip() != raw: shape.append("edge_space")
        if any(ord(c) > 127 for c in raw): shape.append("non_ascii")
        if any(c in raw for c in "<>≤≥"): shape.append("limit")
        if "," in raw: shape.append("comma")
        if re.search(r"^(?:[+−-]?0[0-9]|[+−-]?9{2,}(?:\.0*)?$)",raw.strip()): shape.append("code?")
        if re.search(r"[±×]|[0-9][eE]|[0-9]\s*[A-DF-Za-df-z?*]",raw): shape.append("mixed")
        if re.search(r"^[-–—.?/]+$|^(?:ND|NA|N/A|NULL|BDL|N\.D\.|NAN)$",raw.strip(),re.I): shape.append("marker?")
        if not shape:continue
        group = "+".join(shape)
        e = forms.setdefault(group, [0, line, raw[:52]])
        e[0] += 1
    return dict(sorted(forms.items(),key=lambda z:(z[1][0], z[1][1])))


def preview(root):
    case = read_json(root / "case.json")
    names = declared(case)
    specs = {x["path"]: x for x in source_specs(case, names)}
    refs = context(root, case, {})
    info = dict(case=case, tables={}, other_files=[], warnings=[],json_arrays={})
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        name = p.relative_to(root).as_posix()
        if p.suffix.lower()==".json" and not p.is_symlink() and p.stat().st_size < 32_000_000:
            try:
                found = list(json_records.tables(case if name=="case.json" else read_json(inside(root,name),numeric_text=True)))
                if found:
                    info["json_arrays"][name] = found[:12]
            except (OSError,ValueError,UnicodeError) as ex:
                info["warnings"].append(name+": "+str(ex)[:160])
        if (names and name not in names and name not in refs) or (
            p.suffix.lower() not in (".csv", ".tsv",".jsonl",".ndjson") and name not in names
        ):
            info["other_files"].append(name)
            continue
        try:
            spec = specs.get(name, {})
            safe = inside(root, name)
            enc, sep = dialect(p, spec)
            with safe.open("rb") as stream:
                prefix = stream.read(4)
            bom = next(
                (
                    label
                    for label, magic in [
                        ("utf32le", codecs.BOM_UTF32_LE),
                        ("utf32be", codecs.BOM_UTF32_BE),
                        ("utf8", codecs.BOM_UTF8),
                        ("utf16le", codecs.BOM_UTF16_LE),
                        ("utf16be", codecs.BOM_UTF16_BE),
                    ]
                    if prefix.startswith(magic)
                ),
                None,
            )
            h, rows = read_table(safe, spec)
            if p.suffix.lower() == ".tsv" and sep != "\t":
                info["warnings"].append(
                    f"{name}: .tsv suffix differs from declared delimiter {sep!r}. Check the actual header and task."
                )
            if len(h) == 1 and any(x in h[0] for x in (";", ",", "|", "\t")):
                info["warnings"].append(f"{name}: one field contains a separator; confirm delimiter")
            if name in specs and isinstance(case.get("columns"), list) and h != case["columns"]:
                info["warnings"].append(
                    f"{name}: column names/order differ from case; check aliases, dialect and encoding"
                )
            cols = {}
            for field in h:
                counts = Counter(r[field] for _, r in rows)
                cols[field] = dict(
                    unique=len(counts),
                    empty=counts[""],
                    sample=[[v[:60], n] for v, n in counts.most_common(4)],
                    forms=unusual(rows, field),
                )
            info["tables"][name] = dict(
                records=len(rows), header=h, decoder=enc, bom=bom, delimiter=sep, columns=cols
            )
        except (ValueError, UnicodeError, csv.Error, OSError) as e:
            info["tables"][name] = {"check_manually": str(e)}
    info["suggested_sources_to_check"] = names
    for name in names:
        if name not in info["tables"]:
            info["warnings"].append("declared input not seen: " + name)
    return info


def draft_plan(root, info, dest):
    """Construct only a skeleton from explicit names. Missing basis prevents execution."""
    case = info["case"]
    names = declared(case)

    def declared_labels(a):
        return a if isinstance(a, list) and all(isinstance(s, str) for s in a) else []

    cols = declared_labels(case.get("columns"))
    nums = declared_labels(case.get("numeric", case.get("numeric_fields")))
    first = info["tables"].get(names[0], {}) if names else {}
    cols = cols or first.get("header", [])
    keys = declared_labels(case.get("keys", case.get("primary_key", case.get("key"))))
    draft = dict(
        basis="",
        sources=source_specs(case, names),
        key=keys,
        fields={k: {} for k in cols if k not in nums},
        values={n: {} for n in nums},
        format={},
        checks=[],
        probes=[],
        notes=[],
    )
    if not names or not cols:
        info["warnings"].append(
            "Supply the actual sources and fields. The order was not fully declared."
        )
    if not nums:
        info["warnings"].append(
            "Read dictionary before assigning numeric columns and statistical roles."
        )
    need(not dest.resolve().is_relative_to(root.resolve()), "write a new plan outside the input tree")
    with dest.open("x", encoding="utf8", newline="\n") as f:
        json.dump(draft, f, ensure_ascii=False, indent=2)
        f.write("\n")
    info["draft"] = str(dest)
    info["pending"] = (
        "Set basis, numeric and identifier rules, units, missingness, grouping, checks and hand-calculated probes. No processing decisions inferred."
    )
    return info


def compact(info):
    """Short record for tool calls. Keep all warnings but avoid repeating full schemas."""
    case = info["case"]
    shown = {k: case[k] for k in ("case_id", "keys", "primary_key", "numeric", "output_contract") if k in case}
    shown.update({k: v for k, v in info.items() if k not in ("case", "tables")})
    tables = {}
    for name, meta in info["tables"].items():
        if "columns" not in meta:
            tables[name] = meta
            continue
        what = {k: v for k, v in meta.items() if k not in ("header", "columns")}
        what["columns"] = {
            k: [m["unique"], m["empty"], [x[0] for x in m["sample"]]] for k, m in meta["columns"].items()
        }
        what["inspect"] = {k:dict(list(m["forms"].items())[:6]) for k,m in meta["columns"].items() if m.get("forms")}
        tables[name] = what
    shown["tables"] = tables
    shown["columns_key"] = ["distinct", "empty string", "frequent original values"]
    shown["inspect_key"] = ["occurrences of form (hints, not decisions)", "first physical line", "example"]
    return shown


def context(root, case, plan):
    names = {"case.json"}
    for name in (
        "task.md",
        "dictionary.csv",
        "dictionary.tsv",
        "dictionary.json",
        "data_dictionary.json",
        "data_dictionary.csv",
        "data_dictionary.md",
        "metric_rules.csv",
        "metric_rules.json",
        "metric_rules.tsv",
        "cleaning_workorder.md",
        "work_order.md",
        "workorder.md",
        "qc_rules.json",
        "qc_rules.tsv",
        "qc_rules.csv",
        "unit_rules.json",
        "unit_rules.tsv",
        "unit_rules.csv",
    ):
        if (root / name).is_file():
            names.add(name)
    for k in ("dictionary", "data_dictionary", "workorder", "work_order", "unit_rules", "qc_rules", "metric_rules", "cleaning_workorder"):
        name = case.get(k)
        if (
            isinstance(name, str)
            and len(name) < 256
            and "\n" not in name
            and re.search(r"\.(csv|tsv|md|txt|json|yaml|yml)$", name, re.I)
        ):
            names.add(name)
    for spec in plan.get("rule_tables", []):
        only(spec, ["path", "rename", "field", "encoding", "delimiter", "bind"], "rule_tables")
        need(isinstance(spec.get("path"), str), "rule_tables requires path")
        names.add(spec["path"])
    need(isinstance(plan.get("context", []), list), "context must list referenced paths")
    return sorted(names | set(plan.get("context", [])))


def expand(cols, rename, split):
    """Explicit one-to-many header projection. Original records remain unmodified."""
    need(
        isinstance(split, dict) and set(split) <= set(cols) and not set(split) & set(rename),
        "split must address existing unrenamed source fields",
    )
    pairs = []
    for col in cols:
        if col not in split:
            pairs.append((rename.get(col, col), col))
            continue
        spec = split[col]
        only(spec, ["pattern", "literals", "basis"], f"split.{col}")
        need(isinstance(spec.get("basis"), str) and spec["basis"].strip(), f"split.{col} needs basis")
        try:
            pat = re.compile(spec["pattern"])
        except (KeyError, TypeError, re.error) as e:
            raise ValueError(f"invalid split.{col}.pattern") from e
        fields = list(pat.groupindex)
        need(pat.groups == len(fields) >= 2, f"split.{col} needs 2+ named groups and no unnamed groups")
        special = spec.get("literals", {})
        need(
            isinstance(special, dict)
            and all(
                isinstance(parts, dict)
                and set(parts) == set(fields)
                and all(isinstance(v, str) for v in parts.values())
                for parts in special.values()
            ),
            f"split.{col} literals must explicitly map every named group",
        )
        pairs.extend((k, col) for k in fields)
    need(len(dict(pairs)) == len(pairs), "split or rename creates duplicate fields")
    return dict(pairs)


def setup(root, case, p):
    only(
        p,
        "basis sources key merge blank_equal blank_by_reason compare fields values format checks probes paths result context "
        "notes rule_notes limitations status near evidence lock split compare_rounded rule_tables snapshot exact_result".split(),
        "plan",
    )
    need(
        isinstance(p.get("basis"), str) and p["basis"].strip(),
        "set basis to the actual dictionary/work order location",
    )
    expected = declared(case)
    src = p.get("sources", expected)
    need(isinstance(src, list) and src, "specify sources in given order")
    src = source_specs(case, src)
    for item in src:
        only(item, ["path", "encoding", "delimiter", "rename", "records", "header"], "source")
        need("path" in item, "missing source path")
    names = [t["path"] for t in src]
    need(len(set(names)) == len(names), "repeated source path")
    need(not expected or expected == names, "sources or order differ from case.json: " + str(expected))
    out = []
    header = case.get("columns", [])
    if not isinstance(header, list) or not all(isinstance(x, str) for x in header):
        header = []
    for s in src:
        cols, rows = read_table(inside(root, s["path"]), s)
        rename = s.get("rename", {})
        need(set(rename) <= set(cols), "unknown source field in rename")
        source_names = expand(cols, rename, p.get("split", {}))
        h = list(source_names)
        need(len(set(h)) == len(h) and all(isinstance(k, str) and k for k in h), "invalid rename")
        if not header:
            header = h[:]
        need(set(h) == set(header) and len(header) == len(h), "source columns differ: " + str(s["path"]))
        out.append((s, source_names, rows))
    keys = case.get("keys", case.get("primary_key", case.get("key", [])))
    if not isinstance(keys, list) or not all(isinstance(x, str) for x in keys):
        keys = []
    key = p.get("key", keys)
    need(isinstance(key, list) and len(key) == len(set(key)) and set(key) <= set(header), "invalid key")
    need(not keys or keys == key, "key differs from case.json: " + str(keys))
    need(not (p.get("blank_equal") and p.get("blank_by_reason")), "choose one blank comparison rule")
    for name in ["merge", "blank_equal", "blank_by_reason", "compare_rounded", "exact_result"]:
        need(name not in p or type(p[name]) is bool, name + " must be boolean")
    need(not p.get("merge") or key, "merging requires explicit key")
    need(
        "compare" not in p
        or (isinstance(p["compare"], list) and p["compare"] and set(p["compare"]) <= set(header)),
        "invalid compare",
    )
    for opt in ("checks", "probes", "rule_tables"):
        need(
            isinstance(p.get(opt, []), list) and all(isinstance(i, dict) for i in p.get(opt, [])),
            opt + " must list objects",
        )
    for opt in ("result", "status"):
        need(isinstance(p.get(opt, {}), dict), opt + " must be an object")
    only(p.get("status", {}), ["complete", "partial"], "status")
    values = p.get("values", {})
    meta = p.get("fields", {})
    need(
        isinstance(values, dict) and isinstance(meta, dict) and not set(meta) & set(values),
        "fields and values must be disjoint",
    )
    need(
        set(values) | set(meta) <= set(header),
        "unknown columns " + str(sorted((set(meta) | set(values)) - set(header))),
    )
    nums = case.get("numeric", case.get("numeric_fields"))
    if isinstance(nums, list) and all(isinstance(x, str) for x in nums):
        need(set(values) == set(nums), "numeric fields differ from case.json: " + str(nums))
    only(p.get("format", {}), FORM, "format")
    for k, r in meta.items():
        validate_rule(r, k, False)
    for k, r in values.items():
        validate_rule({**p.get("format", {}), **r}, k)
        for over in r.get("rules", {}).values() or [{}]:
            a = {**r, **over}
            store=a.get("storage",{})
            selector=store.get("by") if isinstance(store,dict) else None
            predicates = {f for cond in ("invalid_if","min_when","max_when") for f in a.get(cond,{})}
            for f in [a.get("by"), a.get("unit"), *a.get("inactive", {}), *a.get("role_by", {}),selector,*predicates]:
                need(
                    f is None or f in set(header) - set(values),
                    f"{k}: selector or unit must be a text column: {f}",
                )
            need(a.get("unit") not in key, "unit label in key requires explicit key adaptation")
            need(a.get("unit") not in a.get("role_by", {}), "statistic cannot be the unit field")
            need(not a.get("unit") or a["unit"]!=selector,"use a separate storage marker; never apply the same unit scale twice")
            u = meta.get(a.get("unit"), {})
            for code, mapped in u.get("map", {}).items():
                if code in a.get("units", {}) or code == a.get("target"):
                    need(code == mapped, f"{k}: unit alias masks a declared unit {code}")
            need(
                not (a.get("by") and a.get("by") == a.get("unit")),
                f"{k}: metric and unit must be distinct",
            )
    for c in p.get("checks", []):
        only(c, ("left", "right", "op", "scale", "offset", "basis", "when", "use_display"), "checks")
        need(type(c.get("use_display", False)) is bool, "checks.use_display must be boolean")
        need(
            c.get("left") in values
            and c.get("right") in values
            and c.get("op") in OPS
            and c.get("basis"),
            "checks require two numerical fields, op and basis",
        )
        need(set(c.get("when", {})) <= set(header), "unknown condition field")
        frac(c.get("scale", 1))
        frac(c.get("offset", 0))
    for t in ("limitations", "notes", "rule_notes", "evidence"):
        need(
            isinstance(p.get(t, []), list) and all(isinstance(x, str) and x for x in p.get(t, [])),
            t + " must be a list of strings",
        )
    return header, key, values, meta, out


def row_digest(d):
    if hasattr(d, "kinds"):
        d = [d,d.kinds]
    return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def remember_groups(p, rows, kept):
    """Save only already checked equivalence groups. Do not infer new gold labels."""
    if not p.get("probes"):
        return
    first = p["sources"][0]["path"]
    relevant = {
        (t.get("source", first), t["row"]) for t in p["probes"] if t.get("decision") in ("keep", "merge")
    }
    checked = []
    for row in kept:
        indexes = row["from_rows"]
        if len(indexes) < 2 or not any(
            (rows[i]["source"], rows[i]["line"]) in relevant for i in indexes
        ):
            continue
        group = []
        for i in indexes:
            r = rows[i]
            raw = {r["names"][k]: v for k, v in r["raw"].items()}
            if r.get("raw_types"):
                raw = [raw, r["raw_types"]]
            group.append([r["source"], row_digest(raw)])
        checked.append(group)
    p["lock"]["checked_groups"] = checked


def pin_inputs(p, layout, snapshot):
    """Re-use a probe only when the source row is unchanged and can still be located."""
    source_names = {s["path"] for s, _, _ in layout[-1]}
    first = layout[-1][0][0]["path"]
    hashes = files(snapshot)
    pinned = dict(
        context={k: h for k, h in hashes.items() if k not in source_names},
        inputs={k: h for k, h in hashes.items() if k in source_names},
        columns=layout[0],
    )
    old = p.get("lock")
    if old:
        need(
            old["context"] == pinned["context"]
            and old["columns"] == pinned["columns"]
            and list(old["inputs"]) == list(pinned["inputs"]),
            "work order/dictionary/columns changed: re-read and create a fresh plan",
        )
        if old["inputs"] == pinned["inputs"]:
            if "previous_batch" in old:
                pinned["previous_batch"] = old["previous_batch"]
        elif p.get("notes") or p.get("limitations"):
            # A digest change invalidates unstructured examples and row citations, even on a permutation.
            pinned["previous_batch"] = dict(
                inputs=old["inputs"], notes=p.get("notes", []), limitations=p.get("limitations", [])
            )
            p["notes"] = [
                "原表已更新，上批说明见 plan.json 的 lock.previous_batch，请按本次来源与行号核查。"
            ]
            if p.get("limitations"):
                p["limitations"] = ["上批存在未决事项，请核对其是否仍适用于新原件。旧说明已单独归档。"]
    if p.get("probes"):
        index = {}
        for s, _, rows in layout[-1]:
            index[s["path"]] = {line: row_digest(d) for line, d in rows}
        pinned["row_sets"] = {file: row_digest(sorted(table.values())) for file, table in index.items()}
        shifted = {}
        if old and old.get("row_sets") == pinned["row_sets"] and old["inputs"] != pinned["inputs"]:
            # Only a permutation. Find the first prior member by new *physical* ordering.
            rank = {}
            for order, (file, records) in enumerate(index.items()):
                for number, stamp in records.items():
                    rank.setdefault((file, stamp), (order, number))
            for group in old.get("checked_groups", []):
                keys = [tuple(item) for item in group]
                first_key = min(keys, key=rank.__getitem__)
                for key in keys:
                    shifted[key] = "keep" if key == first_key else "merge"
        active = []
        withdrawn = 0
        changed = 0
        for test in p["probes"]:
            file = test.get("source", first)
            need(file in index, "probe refers to missing source " + file)
            available = index[file]
            if old and old["inputs"][file] != pinned["inputs"][file]:
                match = [i for i, h in available.items() if h == test.get("row_digest")]
                if len(match) != 1:
                    withdrawn += 1
                    continue
                test["row"] = match[0]
            role = shifted.get((file, test.get("row_digest")))
            if role and test.get("decision") in ("keep", "merge") and test["decision"] != role:
                test["decision"] = role
                changed += 1
            need(test.get("row") in available, "probe uses an invalid physical row")
            test["row_digest"] = available[test["row"]]
            active.append(test)
        p["probes"] = active
        if not active:
            pinned.pop("row_sets", None)
        if withdrawn:
            p.setdefault("notes", []).append(
                f"修订后撤下 {withdrawn} 个无法唯一定位的旧检查点，请重新选取核对样本。"
            )
        if changed:
            p.setdefault("notes", []).append(
                f"各文件行内容及重数不变。按原已核实的等价组与本次顺序重算 {changed} 个首条或归并角色，保留原单元格预期。"
            )
    p["lock"] = pinned


def dictionary_rows(lines, header):
    for line, item in lines:
        names = item["field"]
        if names in header:
            yield line, item
            continue
        parts = [k.strip() for k in re.split("[,，]", names)]
        if len(parts) > 1 and all(k in header for k in parts):
            for field in parts:
                yield line, {**item, "field": field}


def rule_rows(path, spec):
    """Read only explicit rule tables. JSON indices below are zero-based, CSV coordinates physical."""
    if path.suffix.lower() == ".json":
        value = read_json(path, numeric_text=True)
        items = value.get("rules") if isinstance(value, dict) else value
        if isinstance(items, list):
            for i, item in enumerate(items):
                if isinstance(item, dict):
                    yield f"[{i}]", item
    elif path.suffix.lower() in (".csv", ".tsv"):
        yield from read_table(path, spec)[1]


def bind_rules(root, p):
    """Opt-in compile structured metric rows. No guessing thresholds from numeric observations.
    Conflict with any hand-written value or prior declaration is fatal, even at first run.
    """
    for spec in p.get("rule_tables", []):
        need(type(spec.get("bind",False)) is bool, "bind must be boolean")
        if not spec.get("bind"):
            continue
        name = spec["path"]
        rename = spec.get("rename", {})
        count = 0
        for line, record in rule_rows(inside(root, name), spec):
            where = f"{name}:{line}"
            need(set(rename) <= set(record), where+" unknown source columns")
            row = {rename.get(k,k):v for k,v in record.items()}
            need(len(row)==len(record), where+" nonunique mapping")
            d = {k:str(v).strip() for k,v in row.items() if isinstance(v, (str,int)) and str(v).strip()}
            key = d.get("field", spec.get("field"))
            need(key in p.get("values",{}), where+" requires a known value field")
            base = p["values"][key]
            label = d.get("metric")
            need(bool(label)==bool(base.get("by")), where+" specify by and map the rule column to metric, or omit both")
            rule = base.setdefault("rules",{}).setdefault(label,{}) if label else base
            if label and "basis" not in rule:
                rule["basis"] = base.get("basis",p.get("basis","")) + " / " + where
            def put(dst,field,val,number=False):
                if field in dst:
                    old = dst[field]
                    equal = frac(old)==frac(val) if number else old==val
                    need(equal,where+" conflicting "+field+" for "+str(label or key))
                else:
                    dst[field] = val
            for k in ("min","max","places","rounding","role","range","target_unit","canonical_unit","integer","min_open","max_open"):
                if k not in d:
                    continue
                val=d[k]
                if k in ("integer","min_open","max_open"):
                    need(val.lower() in ("true","false"),where+" expected true/false for "+k)
                    val=val.lower()=="true"
                if k=="places":
                    need(val.isascii() and val.isdigit(), where+" non-integer decimal places")
                    val=int(val)
                put(rule,"target" if k in ("target_unit","canonical_unit") else k,val,k in ("min","max"))
            if "scale" in d:
                need("source_unit" in d,where+" missing source_unit")
                source=d["source_unit"]
                if "units" not in rule:
                    rule["units"]=dict(base.get("units",{}))
                trans={k:d[k] for k in ("scale","pre","offset") if k in d}
                if source in rule["units"]:
                    a,b,c=affine(trans)
                    x,y,z=affine(rule["units"][source])
                    need(b==y and a*b+c==x*y+z, where+" conflicting conversion for "+source)
                else:
                    rule["units"][source]=trans
            if "missing_code" in d:
                need("source_unit" in d and "missing_reason" in d,where+" bind numeric codes with source_unit and missing_reason")
                if "codes" not in rule:
                    rule["codes"]={k:dict(v) for k,v in base.get("codes",{}).items()}
                put(rule["codes"].setdefault(d["source_unit"],{}),d["missing_code"],d["missing_reason"])
            count+=1
        need(count>0,name+" contains no recognizable rule rows")


def sidecars(root, case, p, checked, manual):
    """Check independently declared field/metric limits and unit transforms without applying them."""
    specs = {}
    sources = {s["path"] for s in p["sources"]}
    for role in ("unit_rules", "qc_rules"):
        name = case.get(role)
        if isinstance(name, str) and name in context(root, case, p):
            specs[name] = {}
        for ext in (".csv", ".tsv", ".json"):
            name = role + ext
            if name not in sources and (root / name).is_file():
                specs.setdefault(name, {})
    bound = set()
    for spec in p.get("rule_tables", []):
        name = spec["path"]
        need(name not in bound and name not in sources, "duplicate or data path in rule_tables")
        bound.add(name)
        specs[name] = spec
    for name, spec in specs.items():
        rename = spec.get("rename", {})
        need(
            isinstance(rename, dict) and all(isinstance(x, str) for x in rename.values()),
            "rule rename must map column names",
        )
        start = len(checked)
        incomplete = []
        for line, row in rule_rows(inside(root, name), spec):
            where = f"{name}:{line}"
            need(set(rename) <= set(row), where + " unknown rule header")
            d = {rename.get(k, k): v for k, v in row.items()}
            need(len(d) == len(row), where + " duplicate rule column")
            field = d.get("field") or spec.get("field")
            if not field or not isinstance(field, str):
                incomplete.append(str(line))
                continue
            need("field" not in spec or spec["field"] == field, where + " cannot override rule field")
            field = field.strip()
            base = p.get("values", {}).get(field)
            if base is None:
                incomplete.append(str(line))
                continue
            d = {k: str(v).strip() for k, v in d.items() if isinstance(v, (str, int)) and str(v).strip()}
            metric = d.get("metric", "")
            where += " " + field + (" " + metric if metric else "")
            if base.get("by"):
                need(metric in base["rules"], where + " missing or unknown metric selector")
                r = {**base, **base["rules"][metric]}
            else:
                r = base
            matched = []

            def same(ok, label, at=where, tags=matched):
                need(ok, at + " disagrees with " + label)
                tags.append(label)

            for key in ("min", "max", "places"):
                if key in d:
                    same(key in r and frac(d[key]) == frac(r[key]), key)
            for key, default in [("role", "value"), ("range", "flag"), ("rounding", "")]:
                if key in d:
                    same(d[key] == r.get(key, default), key)
            for key in ("integer", "min_open", "max_open"):
                if key in d:
                    same(d[key].lower() == str(r.get(key, False)).lower(), key)
            for key in ("target_unit", "canonical_unit"):
                if key in d:
                    same(d[key] == r.get("target"), key)
            if "source_unit" in d:
                u = d["source_unit"]
                options = {**r.get("units", {}), r.get("target", ""): 1}
                same(u in options, "source_unit")
                if "scale" in d:
                    # Compare affine maps by slope and total translation. SD and SE have no offset.
                    spread = r.get("role", "value") != "value"
                    a, b, c = affine(options[u], spread)
                    spec_map = {k: d[k] for k in ("pre", "scale", "offset") if k in d}
                    x, y, z = affine(spec_map, spread)
                    same(b == y and a * b + c == x * y + z, "conversion")
                if "missing_code" in d:
                    codes = r.get("codes", {}).get(u, {})
                    same(any(frac(v) == frac(d["missing_code"]) for v in codes), "source missing_code")
            if (
                not matched
                or ("source_unit" not in d and {"scale", "missing_code"} & set(d))
                or ("scale" not in d and {"pre", "offset"} & set(d))
            ):
                incomplete.append(str(line))
            if matched:
                checked.append(where + " " + ", ".join(matched))
        if incomplete or start == len(checked):
            manual.append(f"{name} check rule table bindings and unsupported rows {incomplete[:6]}")


def evidence_checks(root, case, p, header):
    """Cross-check unambiguous dictionary columns, never infer an edit from free prose."""
    checked, manual = [], []
    sidecars(root, case, p, checked, manual)
    default = next((x for x in ["dictionary.csv", "dictionary.tsv"] if (root / x).is_file()), None)
    path = case.get("dictionary", case.get("data_dictionary", default))
    if isinstance(path, str) and path.lower().endswith((".csv", ".tsv")):
        cols, lines = read_table(inside(root, path))
        if "field" in cols:
            for line, d in dictionary_rows(lines, header):
                field = d["field"]
                if field not in header:
                    continue
                where = f"{path}:{line} {field}"
                r = p.get("values", {}).get(field)
                m = p.get("fields", {}).get(field, {})
                selector = d.get("applies_to", "").strip()
                target = d.get("canonical_unit")
                if r and r.get("by") and selector in r.get("rules", {}):
                    sub = {**r, **r["rules"][selector]}
                    if target:
                        need(sub.get("target") == target, where + " wrong target for " + selector)
                        checked.append(where + " " + selector + " target")
                if field in p.get("fields", {}) and selector and target:
                    for dependent in re.split(r"\s*[,，]\s*", selector):
                        bound = p.get("values", {}).get(dependent)
                        if bound and bound.get("unit") and not bound.get("by"):
                            need(
                                bound["unit"] == field and bound.get("target") == target,
                                where + " mismatched unit binding for " + dependent,
                            )
                            checked.append(where + " unit for " + dependent)
                kind = d.get("type", d.get("dtype", "")).lower()
                if kind in ("integer", "int", "nonnegative_integer", "nonnegative integer"):
                    need(r and r.get("integer"), where + " requires integer=true")
                    if kind.startswith("nonnegative"):
                        need("min" in r and frac(r["min"]) == 0, where + " requires min=0")
                    checked.append(where + " integer")
                if kind in ("id", "digits", "identifier") and d.get("digits", "").isdigit():
                    need(m.get("digits") == int(d["digits"]), where + " check identifier width")
                    checked.append(where + " digits")
                if r is not None and not r.get("by"):
                    if d.get("canonical_unit") and r.get("target"):
                        need(d["canonical_unit"] == r["target"], where + " wrong target")
                        checked.append(where + " target")
                    for b in ("min", "max"):
                        if d.get(b) and re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", d[b]):
                            need(b in r and frac(r[b]) == frac(d[b]), where + " mismatched " + b)
                            checked.append(where + " " + b)
                rule = d.get("rule", "")
                hints = []
                if (
                    r is not None
                    and re.search(r"非负整数|必须是整数|non[- ]?negative integers?", rule, re.I)
                    and not r.get("integer")
                ):
                    hints.append("check integer requirement")
                if (
                    not r
                    and re.search(r"[一二三四五六七八九0-9]+位数字|[0-9]+[- ]digits?\b", rule, re.I)
                    and not (m.get("digits") or m.get("tail_digits") or m.get("pattern"))
                ):
                    hints.append("check identifier width")
                if r is not None and re.search(
                    r"上限|下限|严格超过|超过\s*[0-9]|greater than|less than", rule, re.I
                ):
                    nums = re.findall(
                        r"(?:超过|上限为|下限为|greater than|less than)\s*([+-]?[0-9]+(?:\.[0-9]+)?)",
                        rule,
                        re.I,
                    )
                    for x in nums:
                        if not any(k in r and frac(r[k]) == frac(x) for k in ("min", "max")):
                            hints.append("check threshold " + x)
                if hints:
                    manual.append(where + " " + " / ".join(hints))
    for path in context(root, case, p):
        if not path.lower().endswith((".md", ".txt")):
            continue
        for i, text in enumerate(inside(root, path).read_text("utf-8-sig").splitlines(), 1):
            if re.search(r"筛查上限|跨列筛查|跨字段筛查|cross[- ]field check", text, re.I) and not p.get(
                "checks"
            ):
                manual.append(f"{path}:{i} check relationship between fields")
    for decision in p.get("evidence", []):
        need(
            any(decision.startswith(x.split(" check ")[0]) for x in manual),
            "evidence should identify a current warning: " + decision,
        )
    pending = [
        x for x in manual if not any(v.startswith(x.split(" check ")[0]) for v in p.get("evidence", []))
    ]
    formats = {s["path"]: source_format(inside(root, s["path"]), s) for s in p["sources"]}
    return dict(checked=checked, manual=pending, decisions=p.get("evidence", []), formats=formats)
