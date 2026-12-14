"""Deterministic dictionary-driven audit of transcribed aggregate tables. Python 3.9+ standard library."""
import argparse
import csv
import hashlib
import io
import json
import re
import shutil
import sys
import tempfile
import unicodedata as ud
from collections import Counter, defaultdict
from decimal import Decimal, localcontext, Inexact
from datetime import datetime
from pathlib import Path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")


def save(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    with path.open(encoding="utf-8", newline="") as f:
        if list(csv.reader(f)) != [fields] + [[str(r[x]) for x in fields] for r in rows]:
            raise ValueError("CSV round-trip mismatch")


def load_table(path, t):
    enc = t.get("encoding", "utf-8-sig")
    text = path.read_bytes().decode(enc, errors="strict")
    if "\x00" in text or "\ufffd" in text:
        raise ValueError(f"check source encoding/damage: {path}")
    it = csv.reader(io.StringIO(text, newline=""), delimiter=t.get("delimiter", ","), strict=True)
    header = next(it,None)
    if not header or len(set(header)) != len(header) or any(not x.strip() for x in header):
        raise ValueError(f"bad/duplicate header: {path}")
    rows = []
    for n, row in enumerate(it, 2):
        if len(row) != len(header):
            raise ValueError(f"{path}: logical record {n} has {len(row)} columns, expected {len(header)}")
        rows.append(dict(zip(header,row)))
    return header,rows


def normal(x, rule):
    for op in rule.get("normalize",[]):
        if op in ("NFC","NFKC"):
            x = ud.normalize(op,x)
        elif op in ("strip","casefold","upper","lower"):
            x = getattr(x,op)()
        elif op == "spaces":
            x = " ".join(x.split())
        else:
            raise ValueError("unknown normalization "+op)
    return rule.get("map",{}).get(x,x)


def canonical(x,rule):
    if rule.get("fullwidth"):
        x = "".join(chr(ord(c)-0xfee0) if "！" <= c <= "～" else c for c in x)
    return x.replace("−","-")


def number(x, rule):
    x = canonical(x.strip(),rule)
    if rule.get("decimal_comma"):
        if "." in x:
            raise ValueError("ambiguous decimal mark")
        x = x.replace(",",".")
    if rule.get("thousands") and re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?",x):
        x = x.replace(",","")
    if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][+-]?\d+)?",x):
        raise ValueError("not a number")
    d = Decimal(x)
    if abs(d.as_tuple().exponent)>1000 or len(d.as_tuple().digits)>500:
        raise ValueError("unsupported precision")
    return d


def convert(x, r, u):
    target = r.get("target")
    conv = r.get("units",{})
    detail = {}
    if target:
        suffix = None
        if r.get("inline"):
            for s in sorted(set(conv)|{target},key=len,reverse=True):
                if s and x.endswith(s):
                    before = x[:-len(s)].strip()
                    try:
                        number(before,r)
                    except ValueError:
                        continue
                    x, suffix = before, s
                    break
        if suffix and u and suffix != u:
            return "",u,["unit_conflict"],{"suffix":suffix}
        u = suffix or u or r.get("default_unit","")
        if u not in conv and u != target:
            return "",u,["unknown_unit"],{}
        spec = conv.get(u,"1")
        if not isinstance(spec,dict):
            spec = {"factor":spec}
        factor,offset = Decimal(str(spec["factor"])), Decimal(str(spec.get("offset","0")))
        if not factor.is_finite() or not offset.is_finite() or not factor or (
                u == target and (factor != 1 or offset)):
            raise ValueError("invalid unit transform")
        detail = dict(source_unit=u, target_unit=target,factor=str(factor),offset=str(offset))
    try:
        val = number(x,r)
    except ValueError:
        return "",u,["invalid_number"],detail
    flags = []
    if target:
        with localcontext() as ctx:
            ctx.prec = 1200
            ctx.traps[Inexact] = True
            val = val*factor + offset if offset else val*factor
        if suffix:
            flags.append("inline_unit")
        if u != target:
            flags.append("unit_conversion")
        u = target
    if ("min" in r and val < Decimal(str(r["min"]))) or ("max" in r and val > Decimal(str(r["max"]))):
        flags.append("out_of_range")
        detail["bounds"] = [r.get("min"), r.get("max")]
        if r.get("range_action","flag") == "null":
            return "", u, flags, detail
    return format(val,"f"),u,flags,detail


def classify(x, r):
    if x in r.get("missing",{}):
        return "missing:"+r["missing"][x]
    if not x.strip():
        return "missing:blank"
    if r.get("censor",True) and re.match(r"^\s*(?:[<>≤≥]|[Ll][Oo][DdQq]\b)", x):
        return "censored"
    return None


def process(plan, base, out):
    keys = plan.get("key",[])
    cols,values = plan.get("fields",{}),plan.get("values",{})
    tables = plan["tables"]
    if not tables or not plan.get("basis") or not (cols or values):
        raise ValueError("tables, rule basis and field/value rules required")
    if plan.get("duplicates","flag") not in ("flag","collapse_identical"):
        raise ValueError("unknown duplicate policy")
    header = None
    data, events, units, reserved = [], [], {}, set()
    names = [t["id"] for t in tables]
    if len(set(names)) != len(names):
        raise ValueError("use unique table identifiers")
    for t in tables:
        fields, rows = load_table(base/t["path"],t)
        rename = t.get("rename",{})
        if set(rename)-set(fields):
            raise ValueError("unknown source columns")
        fields = [rename.get(k,k) for k in fields]
        if len(set(fields))!=len(fields) or header and set(fields)!=set(header):
            raise ValueError("align table schemas explicitly or run separately")
        header = header or fields
        for n, row in enumerate(rows,2):
            original = {rename.get(k,k):v for k,v in row.items()}
            data.append(dict(src=t["id"], record=n, raw=original, clean=original.copy(), issues=[]))
    if set(cols) & set(values):
        raise ValueError("a value field cannot also be a metadata field")
    for f, spec in values.items():
        if spec.get("by"):
            reserved.add(spec["by"])
        if spec.get("unit"):
            if spec["unit"] in units:
                raise ValueError("shared unit column: split into independent measures in adapter")
            units[spec["unit"]] = f
    required = set(keys)|set(cols)|set(values)|reserved|set(units)
    if required-set(header) or (set(values)&(reserved|set(units))):
        raise ValueError(f"check column mapping: missing {sorted(required-set(header))}")
    if any(set(t.get("rename",{}).values())-set(header) for t in tables):
        raise ValueError("invalid rename")
    counts = {k:Counter() for k in header}
    groups = defaultdict(list)
    for i, row in enumerate(data):
        raw, clean = row["raw"], row["clean"]
        reasons = defaultdict(list)
        details = {}
        bases = {}
        for k,r in cols.items():
            x = normal(raw[k],r)
            bases[k]=r.get("basis",plan["basis"])
            flag = classify(x,dict(r, censor=False))
            if flag:
                reasons[k].append(flag)
                x = ""
            elif "allowed" in r and x not in r["allowed"]:
                reasons[k].append("unrecognized")
            elif "date_in" in r:
                try:
                    d = datetime.strptime(x,r["date_in"])
                    x = d.isoformat() if re.search(r"%[HIMSpfzZXc]",r["date_in"]) else d.date().isoformat()
                except ValueError:
                    reasons[k].append("invalid_date")
                    x = ""
            clean[k]=x
        numeric = set()
        for k,spec in values.items():
            uc = spec.get("unit")
            metric = clean[spec["by"]] if spec.get("by") else None
            r = dict(spec)
            unknown = False
            if metric is not None:
                if metric not in spec["rules"]:
                    unknown = True
                else:
                    r.update(spec["rules"][metric])
            if r.get("decimal_comma") and r.get("thousands"):
                raise ValueError("ambiguous comma policy")
            if "NFKC" in r.get("normalize",[]):
                raise ValueError("NFKC can change footnotes into digits; use fullwidth for numeric fields")
            if r.get("range_action","flag") not in ("flag","null"):
                raise ValueError("invalid range action")
            x = canonical(normal(raw[k],r),r)
            u = clean[uc] if uc else ""
            bases[k]=r.get("basis",plan["basis"])
            if uc:
                bases[uc]=bases[k]
            details[k]={"metric":metric,"raw_unit":raw.get(uc)}
            flag = classify(x,r)
            if unknown:
                reasons[k].append("unknown_metric")
                clean[k]=""
            elif flag:
                reasons[k].append(flag)
                clean[k]=""
                if flag=="censored":
                    details[k]["limit_literal"]=x
            elif uc and not r.get("target"):
                raise ValueError(f"unit field requires target rule: {k}")
            else:
                val, new_u, flags, info = convert(x,r,u)
                clean[k]=val
                if val:
                    numeric.add(k)
                if uc and info.get("target_unit") and val:
                    clean[uc]=new_u
                reasons[k].extend(flags)
                details[k].update(info)
        if keys:
            if any(not clean[k].strip() or any(y in ("invalid_date","unrecognized") for y in reasons[k]) for k in keys):
                for k in keys:
                    if not clean[k].strip() or reasons[k]:
                        reasons[k].append("key_incomplete")
                row["duplicate"]="incomplete_key"
            else:
                groups[tuple(clean[k] for k in keys)].append(i)
        for k in header:
            if not raw[k].strip() and k not in cols and k not in values:
                reasons[k].append("missing:blank")
            if clean[k]!=raw[k]:
                counts[k]["modified"]+=1
                if not reasons[k]:
                    reasons[k].append("normalized")
            for reason in reasons[k]:
                counts[k][reason]+=1
                if reason not in ("unit_conversion","normalized","inline_unit"):
                    row["issues"].append(k+":"+reason)
            if reasons[k] or k in values:
                events.append(dict(src=row["src"],record=row["record"],field=k,raw=raw[k],value=clean[k],
                                   rules=reasons[k] or ["unchanged"],basis=bases.get(k,plan["basis"]),
                                   evidence=details.get(k,{})))
        row["signature"]=tuple(("review",raw[k],clean[k],details.get(k,{}).get("raw_unit"))
                               if any(s.startswith(k+":") for s in row["issues"]) else
                               ("n", Decimal(clean[k])) if k in numeric
                               else ("s", clean[k]) for k in header)
    duplicates=[]
    for key, indexes in groups.items():
        if len(indexes)<2:
            continue
        same = len({data[j]["signature"] for j in indexes})==1
        kind = "equivalent" if same else "conflict"
        drop = same and plan.get("duplicates")=="collapse_identical"
        refs=[]
        for m,j in enumerate(indexes):
            row=data[j]
            row["duplicate"]=kind
            row["omit"]=bool(m and drop)
            refs.append([row["src"],row["record"]])
            if not same:
                row["issues"].append("key:conflict")
        duplicates.append(dict(key=list(key),kind=kind,sources=refs,kept=refs[:1] if drop else refs))
    cleaned=[]
    for row in data:
        row.pop("signature")
        if not row.get("omit"):
            cleaned.append(row["clean"])
            row["output_record"]=len(cleaned)+1
        else:
            row["output_record"]=data[groups[tuple(row["clean"][k] for k in keys)][0]]["output_record"]
    out.mkdir(parents=True,exist_ok=True)
    save(out/"cleaned.csv",header,cleaned)
    save(out/"review.csv",["source","record","output_record","issues"],
         [dict(source=x["src"],record=x["record"],output_record=x["output_record"],issues="|".join(x["issues"]))
          for x in data if x["issues"]])
    dump(out/"rows.json",data)
    dump(out/"cells.json",events)
    dump(out/"duplicates.json",duplicates)
    with (out/"cleaned.csv").open(encoding="utf-8",newline="") as f:
        actual=list(csv.DictReader(f))
    if actual!=cleaned or len(data)!=len(actual)+sum(bool(x.get("omit")) for x in data):
        raise ValueError("row reconciliation failed")
    quality={}
    for k in header:
        nulls=sum(not r[k].strip() for r in actual)
        quality[k]=dict(input_actions=dict(counts[k]),output_empty=nulls,
                        output_empty_fraction=nulls/len(actual) if actual else None,
                        all_empty=nulls==len(actual) if actual else None)
    # Independent reconciliation by source table and by outcome, in their own denominators.
    lineage={}
    for t in names:
        origins=[r for r in data if r["src"]==t]
        lineage[t]=dict(records=len(origins),retained=sum(not r.get("omit") for r in origins),
                        merged=sum(bool(r.get("omit")) for r in origins),
                        review=sum(bool(r["issues"]) for r in origins))
    for col in values:
        obs=[e for e in events if e["field"]==col]
        if len(obs)!=len(data):
            raise ValueError("incomplete measurement trail "+col)
        quality[col]["output_zero"]=sum(bool(row[col]) and Decimal(row[col])==0 for row in actual)
        quality[col]["input_empty_reasons"]=dict(Counter(e["rules"][-1] for e in obs if not e["value"]))
        if sum(quality[col]["input_empty_reasons"].values())!=sum(not r["clean"][col] for r in data):
            raise ValueError("exclusion accounting mismatch")
    quality_summary=dict(basis=plan["basis"],input_rows=len(data),output_rows=len(actual),sources=lineage,
                         omitted=len(data)-len(actual),review_input_rows=sum(bool(x["issues"]) for x in data),
                         duplicate_groups=len(duplicates),conflict_groups=sum(g["kind"]=="conflict" for g in duplicates),
                         empty_input=not bool(data),unchecked_columns=sorted(set(header)-set(cols)-set(values)-set(units)),
                         fields=quality)
    dump(out/"quality.json",quality_summary)
    return quality_summary


def execute(plan_path,out):
    plan=json.loads(plan_path.read_text(encoding="utf-8-sig"))
    if out.exists() and any(out.iterdir()):
        raise ValueError("use an empty destination")
    out.mkdir(parents=True,exist_ok=True)
    raw=out/"snapshot"
    raw.mkdir()
    for i,t in enumerate(plan["tables"]):
        source=plan_path.parent/t["path"]
        dest=raw/f"input-{i}.dat"
        shutil.copyfile(source,dest)
        if sha(source)!=sha(dest):
            raise ValueError("input changed during snapshot")
        t["path"]=dest.relative_to(out).as_posix()
    shutil.copyfile(plan_path,out/"original-plan.json")
    dump(out/"rules.json",plan)
    shutil.copyfile(__file__,out/"clean.py")
    report=process(plan,out,out)
    dump(out/"manifest.json",dict(python=sys.version,randomness="none",files={
        p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob("*")) if p.is_file()}))
    return report


def verify(out):
    manifest=json.loads((out/"manifest.json").read_text(encoding="utf-8"))
    for name,expected in manifest["files"].items():
        if sha(out/name)!=expected:
            raise ValueError(f"checksum mismatch: {name}")
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        plan=json.loads((out/"rules.json").read_text(encoding="utf-8"))
        summary=process(plan,out,work)
        for file in work.iterdir():
            if sha(file)!=sha(out/file.name):
                raise ValueError(f"replay mismatch: {file.name}")
    return summary


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("plan_or_run",type=Path)
    p.add_argument("out",nargs="?",type=Path)
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    if a.verify == bool(a.out):
        p.error("clean.py PLAN OUT or clean.py --verify RUN")
    result=verify(a.plan_or_run) if a.verify else execute(a.plan_or_run,a.out)
    print(json.dumps({k:v for k,v in result.items() if k!="fields"},ensure_ascii=False))
