"""Read a frozen table without inferring identifiers, units or missing codes."""
from __future__ import annotations

import csv
import difflib
import hashlib
import json
import math
import re
import sqlite3
import zipfile
from collections import Counter
from contextlib import closing
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path

DB = {".sqlite", ".sqlite3", ".db", ".db3"}
READ = "input table sql params encoding delimiter sheet header rename".split()


class Gap(Exception):
    """Required material is missing, not usable, or insufficient for this comparison."""


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def keys(obj, allowed, label):
    need(isinstance(obj, dict), f"{label} must be an object")
    extra = obj.keys() - set(allowed)
    if extra:
        k = sorted(extra)[0]
        hint = difflib.get_close_matches(k, allowed, n=1)
        raise ValueError(f"{label}.{k}: unknown field" + (f". Did you mean {hint[0]}?" if hint else ""))


def strict_json(text):
    def unique(pairs):
        need(len(pairs) == len(dict(pairs)), "duplicate JSON key")
        return dict(pairs)

    def finite(v):
        x = float(v)
        need(math.isfinite(x) and (x != 0 or Decimal(v) == 0), "JSON number outside finite range " + v)
        return x
    return json.loads(text, object_pairs_hook=unique, parse_constant=finite, parse_float=finite)


def read(p):
    return strict_json(Path(p).read_text("utf-8-sig"))


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def save(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dump(obj), encoding="utf8", newline="\n")


def write_csv(p, rows, header):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(header), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def digest(p):
    h = hashlib.sha256()
    path = Path(p)
    block = bytearray(max(1, min(65536, path.stat().st_size)))
    view = memoryview(block)
    with path.open("rb") as f:
        while n := f.readinto(block):
            h.update(view[:n])
    return h.hexdigest()


def under(root, name):
    root = Path(root).resolve()
    need(isinstance(name, str) and name and "\\" not in name and ":" not in name,
         f"use a relative POSIX path under the named root: {name!r}")
    rel = Path(name)
    p = (root / name).resolve()
    need(not rel.is_absolute() and ".." not in rel.parts and root in p.parents, f"path escapes root: {name}")
    return p


def text(v):
    return "" if v is None else str(v).strip()


def dec(v):
    if isinstance(v, bool):
        return None
    token = text(v)
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", token):
        return None
    try:
        d = Decimal(token)
        if d.is_finite() and (d == 0 or (abs(d.adjusted()) < 400 and 0 < abs(float(d)) < math.inf)):
            return d
    except (ValueError, InvalidOperation, OverflowError):
        pass
    return None


def missing(v, codes=(), numeric=False):
    if not text(v):
        return True
    for code in codes:
        if type(code) in (float, int) and dec(code) is not None and dec(v) == dec(code):
            return True
        if isinstance(code, str):
            if text(v) == code.strip():
                return True
            if numeric and dec(code) is not None and dec(v) == dec(code):
                return True
    return False


def codes_ok(codes, names):
    keys(codes, names, "missing")
    for k, vals in codes.items():
        need(isinstance(vals, list) and all(isinstance(v, str) or type(v) in (int, float) and dec(v) is not None for v in vals),
             f"missing.{k} needs a list of text or numeric codes")


def scalar(v):
    if isinstance(v, (date, time, datetime)):
        return v.isoformat()
    need(v is None or isinstance(v, (str, float, int, bool)), "select scalar fields only")
    if isinstance(v, float) and not math.isfinite(v):
        return str(v)
    return v


def quote(k):
    return '"' + k.replace('"', '""') + '"'


def database(p):
    p = Path(p)
    if not p.is_file():
        raise Gap(f"{p.name} is unavailable")
    for ext in ("-wal", "-journal"):
        s = Path(str(p) + ext)
        if s.is_file() and s.stat().st_size:
            raise Gap(f"{p.name}: provide a consistent standalone database snapshot first")
    con = sqlite3.connect(p.as_uri() + "?mode=ro&immutable=1", uri=True)
    con.execute("PRAGMA query_only=ON")
    con.execute("PRAGMA trusted_schema=OFF")
    return con


def dbread(p, spec):
    with closing(database(p)) as con:
        sql = spec.get("sql")
        need(not (sql and spec.get("table")), "choose a SQLite table or SELECT")
        if not sql:
            tables = [r[0] for r in con.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            t = spec.get("table") or (tables[0] if len(tables) == 1 else "")
            need(t in tables, f"choose a base table for {p.name}: {tables}")
            sql = "SELECT * FROM " + quote(t)
        need(isinstance(sql, str) and sql.strip() and sql.lstrip().split(None, 1)[0].lower() in ("select", "with"), "provide a read-only SELECT")
        params = spec.get("params", [])
        cur = con.execute(sql, params)
        need(cur.description, "the query returned no column metadata")
        return [s[0] for s in cur.description], list(cur), {"sql": sql, "params": params, "sqlite": sqlite3.sqlite_version}


def legacy_engine(p):
    """Use the restricted offline reader only for a missing package, never to override an xlrd error."""
    try:
        import xlrd
    except ModuleNotFoundError as exc:
        if exc.name!="xlrd":raise
        from biff_values import read_tables
        try:return None,read_tables(p)
        except ValueError as err:raise Gap("xlrd unavailable. "+str(err)) from err
    return xlrd,None


def legacy_workbook(p, spec):
    """Read only the selected sheet from a trusted values-only BIFF workbook."""
    xlrd,data=legacy_engine(p)
    if data is not None:
        names=list(data)
        sheet=spec.get("sheet") or (names[0] if len(names)==1 else None)
        need(sheet in data, "choose sheet: " + str(names))
        cells=data[sheet]
        return (cells[0] if cells else []),cells[1:],sheet,"built-in BIFF8"
    try:
        book = xlrd.open_workbook(str(p), on_demand=True)
    except (xlrd.XLRDError, ValueError, IndexError) as exc:
        raise Gap("unreadable legacy workbook: " + str(exc)) from exc
    try:
        names = book.sheet_names()
        sheet = spec.get("sheet") or (names[0] if len(names) == 1 else None)
        need(sheet in names, "choose sheet: " + str(names))
        sh = book.sheet_by_name(sheet)

        def get(c):
            if c.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                return None
            if c.ctype == xlrd.XL_CELL_ERROR:
                raise Gap("legacy workbook has error cells")
            if c.ctype == xlrd.XL_CELL_DATE:
                return xlrd.xldate_as_datetime(c.value, book.datemode)
            if c.ctype == xlrd.XL_CELL_BOOLEAN:
                return bool(c.value)
            if c.ctype == xlrd.XL_CELL_NUMBER and c.value.is_integer():
                return int(c.value)
            return c.value
        cells = [[get(c) for c in sh.row(i)] for i in range(sh.nrows)]
        return (cells[0] if cells else []), cells[1:], sheet, "xlrd"
    finally:
        book.release_resources()


def table(root, spec):
    p = under(root, spec["input"])
    if not p.is_file():
        raise Gap(f"missing input {spec['input']}")
    ext = p.suffix.lower()
    meta = {"file": spec["input"]}
    db = ext in DB or "sql" in spec or "table" in spec
    need("sheet" not in spec or ext in (".xls", ".xlsx"), "sheet applies only to workbooks")
    need("params" not in spec or spec.get("sql"), "params require sql")
    if db or ext in (".json", ".jsonl", ".ndjson", ".xls", ".xlsx"):
        need(not set(spec).intersection({"header", "encoding", "delimiter"}), "header, encoding and delimiter are for delimited text")
    try:
        meta["sha256"] = digest(p)
        if db:
            header, rows, info = dbread(p, spec)
            meta.update(info)
        elif ext in (".json", ".jsonl", ".ndjson"):
            if ext == ".json":
                records = read(p)
            else:
                records = [strict_json(s) for s in p.read_text("utf-8-sig").splitlines() if s.strip()]
            need(isinstance(records, list) and all(isinstance(r, dict) for r in records),
                 "use an array of records or a JSON lines file")
            header = list(dict.fromkeys(k for r in records for k in r))
            rows = [[r.get(k) for k in header] for r in records]
        elif ext == ".xls":
            header, rows, meta["sheet"], meta["reader"] = legacy_workbook(p, spec)
            meta["values_only"] = "BIFF cached values only: verify formulas and display formats independently"
        elif ext == ".xlsx":
            import openpyxl
            with closing(openpyxl.load_workbook(p, read_only=True, data_only=False)) as book:
                sheet = spec.get("sheet") or (book.sheetnames[0] if len(book.sheetnames) == 1 else None)
                need(sheet in book.sheetnames, f"choose sheet: {book.sheetnames}")
                cells = book[sheet].iter_rows()
                first = next(cells, [])
                if any(c.data_type in ("f", "e") for c in first):
                    raise Gap("verified header required")
                header = [c.value for c in first]
                rows = []
                for row in cells:
                    if any(c.data_type in ("f", "e") for c in row):
                        raise Gap("formula/error cells present: supply a checked values-only export or handle separately")
                    rows.append([c.value for c in row])
                meta["sheet"] = sheet
        else:
            delimiter = spec.get("delimiter", "\t" if ext == ".tsv" else ",")
            with p.open("r", encoding=spec.get("encoding", "utf-8-sig"), newline="") as f:
                r = csv.reader(f, delimiter=delimiter, strict=True)
                header = spec["header"] if "header" in spec else next(r, [])
                rows = []
                skips = []
                order = []
                for row in r:
                    if not row:
                        skips.append(r.line_num)
                    else:
                        rows.append(row)
                        order.append(r.line_num)
                if skips or (order and order[-1] != len(rows) + int("header" not in spec)):
                    meta.update(blank_lines=skips, record_end_lines=order)
                meta.update(encoding=f.encoding, delimiter=delimiter, has_header="header" not in spec)
    except (sqlite3.Error, UnicodeError, LookupError, OSError, csv.Error, ImportError, zipfile.BadZipFile) as e:
        raise Gap(f"{spec['input']}: {type(e).__name__} {e}") from e
    if not header or not rows:
        raise Gap(f"empty input or query: {spec['input']}")
    need(isinstance(header, (list, tuple)) and all(isinstance(k, str) and k.strip() for k in header)
         and len(header) == len(set(header)), f"unique nonempty columns required: {header}")
    if "rename" in spec:
        names = spec["rename"]
        keys(names, header, "rename")
        meta["original_columns"] = header
        header = [names.get(k, k) for k in header]
        need(all(isinstance(k, str) and k.strip() for k in header) and len(set(header)) == len(header), "invalid or repeated new names")
    out = []
    for i, row in enumerate(rows, 1):
        if not row:
            row = [None] * len(header)
        need(len(row) == len(header), f"{p.name} logical record {i}: expected {len(header)} fields, got {len(row)}")
        out.append(dict(zip(header, map(scalar, row))))
    if meta["sha256"] != digest(p):
        raise Gap(f"{p.name} changed during analysis")
    meta.update(n=len(out), columns=header)
    return out, meta


def profile(root):
    """Only names, counts and column characteristics. No suggestions based on dataset names."""
    root = Path(root).resolve()
    need(root.is_dir(), "inspect requires the input directory")
    out = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.is_symlink() or root not in p.resolve().parents:
            continue
        name = p.relative_to(root).as_posix()
        ext = p.suffix.lower()
        item = out[name] = {"bytes": p.stat().st_size}
        try:
            if name == "case.json":
                obj = read(p)
                item.update({k: obj[k] for k in ("case_id", "question", "output_contract", "inputs", "dictionary") if k in obj})
            elif ext in DB:
                with closing(database(p)) as c:
                    names = [t[0] for t in c.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
                    item["tables"]={}
                    for t in names:
                        cols=list(c.execute("PRAGMA table_info("+quote(t)+")"))
                        item["tables"][t]={"rows":c.execute("SELECT COUNT(*) FROM "+quote(t)).fetchone()[0],
                            "columns":[[v[1],v[2]] for v in cols],
                            "primary_key":[r[1] for r in sorted(cols,key=lambda z:z[5]) if r[5]],
                            "references":[{"from":x[3],"table":x[2],"to":x[4]} for x in c.execute("PRAGMA foreign_key_list("+quote(t)+")")]}
                    item["views"]=[r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='view' ORDER BY name")]
            elif ext == ".xlsx":
                import openpyxl
                with closing(openpyxl.load_workbook(p, read_only=True)) as book:
                    item['sheets'] = {sh.title: {"rows_including_header": sh.max_row, "first_row": [scalar(c.value) for c in next(sh.iter_rows(), [])][:80]} for sh in book}
            elif ext == ".xls":
                xlrd,data=legacy_engine(p)
                if data is not None:
                    item["reader"]="built-in BIFF8"
                    item["sheets"]={k:{"rows_including_header":len(v),"first_row":v[0][:80] if v else []}
                                    for k,v in data.items()}
                    continue
                item["reader"]="xlrd"
                book = xlrd.open_workbook(str(p), on_demand=True)
                try:
                    item["sheets"] = {}
                    for title in book.sheet_names():
                        sh = book.sheet_by_name(title)
                        item["sheets"][title] = {"rows_including_header": sh.nrows, "first_row": sh.row_values(0)[:80] if sh.nrows else []}
                finally:
                    book.release_resources()
            elif ext in (".csv", ".tsv", ".data", ".jsonl", ".ndjson") and p.stat().st_size <= 20_000_000:
                if ext in (".csv",".tsv",".data"):
                    with p.open("r", encoding="utf-8-sig", newline="") as fh:
                        reader=csv.reader(fh,delimiter="\t" if ext==".tsv" else ",",strict=True)
                        header=next(reader,[])
                        if any(dec(h) is not None for h in header):
                            item["inspect_header"]="首行含数字。查字典核实是否有表头，无表头时必须按原顺序给 header 列名数组。"
                            item["first_record"]=header[:50]
                            item["if_no_header"]=1+sum(bool(row) for row in reader)
                rows, meta = table(root, {"input": name})
                item.update(n=len(rows), columns={})
                for k in meta['columns']:
                    vals = Counter(text(r[k]) for r in rows)
                    item['columns'][k] = {"blank": vals[""], "distinct": len(vals), "numeric": sum(v for t, v in vals.items() if dec(t) is not None)}
                    if len(vals) <= 6:
                        item["columns"][k]["counts"] = {str(a)[:72]: n for a, n in vals.items()}
        except Exception as e:
            item["issue"] = str(e)[:250]
    return out
