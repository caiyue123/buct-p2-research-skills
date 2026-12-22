"""Optional stand-alone checks for custom work. Python 3.10+, standard library only.
This checks concrete controls, not the scientific assumptions behind them.
"""
from __future__ import annotations
import argparse
import csv
from decimal import Decimal
import json
import math
from pathlib import Path


def load(path):
    def pairs(items):
        if len(dict(items)) != len(items):
            raise ValueError("duplicate JSON name")
        return dict(items)

    def number(s):
        f = float(s)
        if not math.isfinite(f) or (f == 0 and Decimal(s) != 0):
            raise ValueError("JSON value outside finite range")
        return f
    return json.loads(Path(path).read_text("utf-8-sig"), object_pairs_hook=pairs, parse_float=number, parse_constant=number)


def match(actual, expected, path="result", *, rtol=1e-8, atol=0.0):
    """Compare a specified projection, preserving count types, nesting, signs and list length."""
    def check(x, y, k):
        if isinstance(y, dict) and isinstance(x, dict):
            for key, value in y.items():
                if key not in x:
                    raise ValueError(f"{k}.{key} missing")
                check(x[key], value, k + "." + str(key))
            return
        if isinstance(y, list) and isinstance(x, list) and len(x) == len(y):
            for i, (a, b) in enumerate(zip(x, y)):
                check(a, b, f"{k}[{i}]")
            return
        if type(y) == float and type(x) in (float, int):
            if math.isfinite(x) and math.isfinite(y) and math.isclose(x, y, rel_tol=rtol, abs_tol=atol):
                return
        elif type(x) == type(y) and x == y:
            return
        raise ValueError(f"{k}: got {str(x)[:96]}, expected {str(y)[:96]}")
    check(actual, expected, path)


def by_key(path, key, expected, *, rtol=1e-9, atol=0.0):
    """Compare actual CSV to {text_key: {name: numeric_or_string}} from another computation."""
    with Path(path).open("r", encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f, strict=True)
        names = rd.fieldnames or []
        if not names or len(names) != len(set(names)) or key not in names:
            raise ValueError("ambiguous header")
        seen = set()
        for i, row in enumerate(rd, 1):
            sid = row[key]
            if None in row or None in row.values() or not sid.strip() or sid not in expected or sid in seen:
                raise ValueError(f"row {i}: missing, duplicate or unexpected key {sid!r}")
            seen.add(sid)
            for column, want in expected[sid].items():
                val = row[column]
                if type(want) == float:
                    val = float(val)
                if type(want) == int:
                    val = int(val)
                match(val, want, f"{sid}.{column}", rtol=rtol, atol=atol)
        missing = expected.keys() - seen
        if missing:
            raise ValueError(f"{len(missing)} missing keys: {sorted(missing)[:6]}")
    return len(seen)


def required(path, spec, doc, partial=False):
    if isinstance(spec, list) and all(isinstance(k, str) for k in spec):
        spec = dict.fromkeys(spec)
    if not isinstance(spec, dict):
        raise ValueError("supply nested field names or a supported contract")
    for k, desc in spec.items():
        if not isinstance(doc, dict) or k not in doc:
            raise ValueError(f"{path}.{k} missing")
        v = doc[k]
        if v is None:
            if not partial:
                raise ValueError(f"{path}.{k} null")
        elif isinstance(desc, dict) and desc:
            required(path + "." + k, desc, v, partial)


def inspect_case(case_path, output):
    """Check field presence, not arbitrary natural-language instructions or full JSON Schema."""
    folder = Path(output).resolve()
    case = load(case_path)
    doc = load(folder / "result.json")
    if "case_id" not in case:
        raise ValueError("no original case_id supplied")
    match(doc, {"case_id": case["case_id"]})
    req = case["output_contract"]
    if isinstance(req, list) and all(isinstance(k, str) for k in req):
        req = dict.fromkeys(req, {})
    if not isinstance(req, dict) or req.get("type") == "object":
        raise ValueError("adapt this checker to the supplied contract")
    isfiles = "result.json" in req or any(Path(k).suffix in (".csv", ".svg", ".png", ".md", ".json", ".py", ".pdf", ".sql") for k in req)
    payload = req.get("result.json", {}) if isfiles else req
    if isinstance(payload, dict) and set(payload) == {"required_fields"}:
        payload = payload["required_fields"]
    if isfiles:
        required("result", {k: v for k, v in req.items() if not Path(k).suffix}, doc, doc.get("status") == "partial")
    required("result", payload, doc, doc.get("status") == "partial")
    seen = []
    if isfiles:
        for name, definition in req.items():
            if not Path(name).suffix:
                continue
            p = (folder / name).resolve()
            if folder not in p.parents or not p.is_file() or not p.stat().st_size:
                raise ValueError("missing or invalid artifact: " + name)
            if p.suffix == ".csv" and isinstance(definition, (dict, list)):
                with p.open(encoding="utf-8-sig", newline="") as f:
                    head = next(csv.reader(f), [])
                    if len(head) != len(set(head)) or not set(definition) <= set(head):
                        raise ValueError("ambiguous or missing columns in " + name)
            if p.suffix == ".png":
                with p.open("rb") as im:
                    if im.read(8) != bytes.fromhex("89504e470d0a1a0a"):
                        raise ValueError("not a PNG file " + name)
            if p.suffix == ".json":
                load(p)
            if p.suffix == ".py":
                compile(p.read_text("utf-8-sig"), name, "exec")
            seen.append(name)
    return {"case_id": doc["case_id"], "files": seen, "scope": "presence, listed CSV headers, JSON and Python syntax only"}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("case")
    ap.add_argument("output")
    args = ap.parse_args()
    print(json.dumps(inspect_case(args.case, args.output), ensure_ascii=False))
