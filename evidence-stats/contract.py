"""Read-only checks on actual case and result. Does not write or guess any answer."""

import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET


def unique(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError("duplicate JSON key " + k)
        d[k] = v
    return d


def finite(v):
    x = float(v)
    if not math.isfinite(x):
        raise ValueError("invalid JSON number " + v)
    return x


def load(p):
    return json.loads(
        p.read_text(encoding="utf-8-sig"), object_pairs_hook=unique, parse_constant=finite, parse_float=finite
    )


def equivalent(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(equivalent(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(equivalent(a[k], b[k]) for k in a)
    return a == b


def descriptor(item):
    """Field lists may contain plain names or individually typed specifications."""
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for key in ("name", "key", "field"):
            if isinstance(item.get(key), str) and item[key].strip():
                return item[key]
    return None


def compact_type(value):
    simple = {"int": "integer", "float": "number", "bool": "boolean", "str": "string"}
    if isinstance(value, list):
        return [simple.get(k, k) if isinstance(k, str) else k for k in value]
    if not isinstance(value, str):
        return value
    if re.fullmatch(r"[a-z]+(?:\|[a-z]+)+", value):
        return compact_type(value.split("|"))
    return simple.get(value, value)


def contract(case_file, root):
    case = load(case_file)
    result = load(root / "result.json")
    if (
        not isinstance(result, dict)
        or "case_id" not in result
        or not equivalent(result["case_id"], case["case_id"])
    ):
        raise ValueError("case_id mismatch")
    errors = []
    notes = []
    fingerprints = {}

    def artifact(s, key):
        if not isinstance(s, str) or not s.strip():
            errors.append(key + " must be a file path")
            return
        if "\x00" in s:
            errors.append("invalid path for " + key)
            return
        p = (root / s).resolve()
        if not p.is_relative_to(root.resolve()) or not p.is_file() or not p.stat().st_size:
            errors.append(f"file missing, empty or outside delivery folder: {s}")
            return
        ext = p.suffix.lower()
        fingerprints[str(p.relative_to(root.resolve()))] = hashlib.sha256(p.read_bytes()).hexdigest()
        if ext == ".json":
            load(p)
        if ext == ".svg":
            if ET.parse(p).getroot().tag.split("}")[-1] != "svg":
                errors.append("not an SVG " + key)
        if ext in (".png", ".jpg", ".jpeg", ".tiff", ".tif"):
            try:
                from PIL import Image
            except ImportError:
                notes.append(f"{key} image decoder unavailable")
            else:
                try:
                    with Image.open(p) as im:
                        im.load()
                        if (
                            im.format
                            != {
                                ".png": "PNG",
                                ".jpg": "JPEG",
                                ".jpeg": "JPEG",
                                ".tif": "TIFF",
                                ".tiff": "TIFF",
                            }[ext]
                        ):
                            errors.append(key + " image format mismatch")
                except (OSError, ValueError) as exc:
                    errors.append(key + " unreadable image " + str(exc))

    def file_field(k, value):
        if k in ("editable_source", "export_artifact"):
            return True
        return (k in ("figure", "plot", "report", "script", "image", "chart") or k.endswith("_path")) and (
            isinstance(value, str)
            and len(value) < 512
            and re.fullmatch(
                r"[^\r\n]+\.(?:png|jpe?g|svg|tiff?|pdf|csv|xlsx|json|md|py|pptx|docx|txt|tsv|html)",
                value,
                re.I,
            )
        )

    def fields(data, spec, path):
        if isinstance(spec, list):
            for item in spec:
                if isinstance(item, str) and item not in data:
                    errors.append("missing " + path + item)
                elif isinstance(item, str) and file_field(item, data[item]):
                    artifact(data[item], path + item)
                elif isinstance(item, dict) and descriptor(item):
                    fields(data, {descriptor(item): item}, path)
                elif not isinstance(item, str):
                    notes.append("inspect list clause " + repr(item)[:100])
            return
        if not isinstance(spec, dict):
            notes.append("inspect contract manually " + path)
            return
        schema = isinstance(spec.get("properties"), dict)
        if schema:
            for k in (
                "oneOf",
                "anyOf",
                "allOf",
                "if",
                "not",
                "$ref",
                "dependentRequired",
                "patternProperties",
            ):
                if k in spec:
                    notes.append("inspect schema clause " + path + k)
        if schema and spec.get("additionalProperties") is False:
            for extra in set(data) - set(spec["properties"]):
                errors.append("undeclared field " + path + extra)
        if schema and isinstance(spec.get("required"), list):
            for name in spec["required"]:
                if not isinstance(name, str):
                    errors.append("schema required must contain strings " + path)
                elif name not in data:
                    errors.append("missing " + path + name)
        for k, r in (spec["properties"] if schema else spec).items():
            if not schema and k in ("required", "required_fields") and isinstance(r, list):
                fields(data, r, path)
                continue
            loc = path + k
            rule = r if isinstance(r, dict) else {"type": r} if isinstance(r, str) else {}
            if k not in data:
                if rule.get("required", not schema) is True:
                    errors.append("missing " + loc)
                continue
            value = data[k]
            kind = compact_type(rule.get("type"))
            types = {
                "string": (str,),
                "array": (list,),
                "object": (dict,),
                "boolean": (bool,),
                "number": (int, float),
                "integer": (int,),
                "null": (type(None),),
            }
            # Compact, explicitly typed fixed-length vectors in a human-readable contract.
            vector = (
                re.fullmatch(r"([a-z]+|\([a-z]+(?:\|[a-z]+)+\))\[([0-9]{0,8})\]", kind)
                if isinstance(kind, str)
                else None
            )
            if vector:
                choices = compact_type(vector[1].strip("()").split("|"))
                if all(choice in types for choice in choices):
                    kind = "array"
                    rule = dict(rule, type=kind, items={"type": choices})
                    if vector[2]:
                        rule.update(minItems=int(vector[2]), maxItems=int(vector[2]))
            if isinstance(kind, list):
                choices = [v for v in kind if isinstance(v, str) and type(value) in types.get(v, ())]
                if choices:
                    kind = choices[0]
                elif all(isinstance(t, str) and t in types for t in kind):
                    errors.append("wrong type " + loc)
                    continue
                elif len([x for x in kind if x != "null"]) == 1:
                    kind = next(x for x in kind if x != "null")
            if kind is None and "properties" in rule:
                kind = "object"
            if "enum" in rule and not any(equivalent(value, opt) for opt in rule["enum"]):
                errors.append("unexpected enum " + loc)
            if "const" in rule and not equivalent(value, rule["const"]):
                errors.append("unexpected constant " + loc)
            if kind in ("path", "file", "file_path"):
                if "value" in rule and value != rule["value"]:
                    errors.append("wrong filename " + loc)
                artifact(value, loc)
                continue
            if isinstance(kind, str) and kind in types:
                if type(value) not in types[kind]:
                    errors.append("wrong type " + loc)
                elif kind == "object" and ("properties" in rule or "required" in rule):
                    if "properties" not in rule:
                        rule = dict(rule, properties={})
                    fields(value, rule, loc + ".")
                elif kind == "array":
                    if not rule.get("minItems", 0) <= len(value) <= rule.get("maxItems", math.inf):
                        errors.append("wrong array length " + loc)
                    if rule.get("uniqueItems") is True:

                        def token(v):
                            if isinstance(v, dict):
                                return ("object", tuple(sorted((n, token(t)) for n, t in v.items())))
                            if isinstance(v, list):
                                return ("array", tuple(map(token, v)))
                            return ("bool", v) if isinstance(v, bool) else v

                        if len(set(map(token, value))) != len(value):
                            errors.append("duplicate array entry " + loc)
                    if "items" in rule and isinstance(rule["items"], (str, dict)):
                        for i, entry in enumerate(value):
                            fields({"item": entry}, {"item": rule["items"]}, f"{loc}[{i}].")
                elif kind == "string":
                    if not rule.get("minLength", 0) <= len(value) <= rule.get("maxLength", math.inf):
                        errors.append("wrong string length " + loc)
                    if "pattern" in rule and not re.search(rule["pattern"], value):
                        errors.append("wrong string pattern " + loc)
                    if rule.get("format") in ("path", "file", "file_path") or file_field(k, value):
                        artifact(value, loc)
                elif kind in ("number", "integer"):
                    if not rule.get("minimum", -math.inf) <= value <= rule.get("maximum", math.inf):
                        errors.append("number out of range " + loc)
                    if any(
                        (op == "exclusiveMinimum" and value <= rule[op])
                        or (op == "exclusiveMaximum" and value >= rule[op])
                        for op in ("exclusiveMinimum", "exclusiveMaximum")
                        if type(rule.get(op)) in (int, float)
                    ):
                        errors.append("number outside exclusive bound " + loc)
            else:
                if file_field(k, value):
                    artifact(value, loc)
                notes.append("inspect field constraints " + loc)

    fields(result, case["output_contract"], "")
    if errors:
        raise ValueError(" | ".join(errors))
    return notes


def project(template, data):
    """$a.b.0 and $a.*.b select keys. Missing keys never silently become null."""

    def path(obj, tokens):
        if not tokens:
            return obj
        key, *rest = tokens
        if isinstance(obj, list) and key == "*":
            return [path(row, rest) for row in obj]
        if isinstance(obj, list) and key.isdecimal() and int(key) < len(obj):
            return path(obj[int(key)], rest)
        if isinstance(obj, dict) and key in obj:
            return path(obj[key], rest)
        raise ValueError("unresolved result field " + key)

    if isinstance(template, dict):
        return {k: project(v, data) for k, v in template.items()}
    if isinstance(template, list):
        return [project(v, data) for v in template]
    if isinstance(template, str) and template.startswith("$"):
        return path(data, template[1:].split("."))
    return template
