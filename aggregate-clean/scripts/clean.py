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


def source_dictionary(r):
    """Optional decimal-equivalent sentinels scoped to the resolved *input* unit."""
    declared=r.get("source_codes",{})
    if not isinstance(declared,dict):
        raise ValueError("source_codes must map units to decimal tokens and reasons")
    if not declared:return {}
    if not r.get("target"):raise ValueError("source_codes require a target unit")
    allowed=set(r.get("units",{}))|{r["target"]}
    if not set(declared)<=allowed:raise ValueError("unknown sentinel unit")
    parsed={}
    for unit,lookup in declared.items():
        if not unit or not isinstance(lookup,dict) or not lookup:
            raise ValueError("supply numeric codes and reasons for each source unit")
        parsed[unit]={}
        for token,reason in lookup.items():
            if not isinstance(reason,str) or not reason.strip():raise ValueError("missing sentinel reason")
            value=number(token,r)
            if value in parsed[unit]:raise ValueError("ambiguous equivalent source codes")
            parsed[unit][value]=(token,reason)
    for token in r.get("missing",{}):
        v=canonical(token.strip(),r)
        for unit in ["",*sorted(allowed)]:
            if unit and (not r.get("inline") or not v.endswith(unit)):continue
            try:value=number(v[:-len(unit)] if unit else v,r)
            except ValueError:continue
            if any(value in d for d in parsed.values()):
                raise ValueError("global missing conflicts with source_codes")
    return parsed


def convert(x, r, u, codes=None):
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
        detail["source_number"]=str(val)
        if codes and val in codes.get(u,{}):
            token,reason=codes[u][val]
            detail.update(source_code=token,matched_before_conversion=True)
            return "",u,["missing:"+reason],detail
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


def review_close(plan,actual,data,values,header):
    """Single-link candidates for review only. Never merge on distance."""
    spec=plan.get("near_review")
    if spec is None:return []
    col=spec["field"]
    keys=spec["within"]
    if col not in values or not isinstance(keys,list) or not keys or set(keys)-set(header) or col in keys or not spec.get("basis"):
        raise ValueError("near_review needs a measurement, blocking columns and an approved rationale")
    measure=values[col]
    if measure.get("by") and measure["by"] not in keys:raise ValueError("block by metric before measuring distance")
    if measure.get("unit") and measure["unit"] not in keys:raise ValueError("block by final unit before measuring distance")
    tol=number(str(spec["absolute"]),{})
    if tol<0:raise ValueError("negative tolerance")
    pool=defaultdict(list)
    for item in data:
        if item.get("omit"):continue
        i=item["output_record"]
        row=actual[i-2]
        key=tuple(row[f] for f in keys)
        if not row[col] or any(not k.strip() for k in key):continue
        if any(reason.startswith(f+":") for f in keys+[col] for reason in item["issues"]):continue
        pool[key].append((Decimal(row[col]),i))
    result=[]
    with localcontext() as ctx:
        ctx.prec=6000
        ctx.traps[Inexact]=True
        for key,records in pool.items():
            records.sort()
            for j,(x,a) in enumerate(records):
                for k in range(j+1,len(records)):
                    y,b=records[k]
                    if y-x>tol:break
                    if len(result)>=10000:raise ValueError("narrow near_review blocks before more than 10000 candidate pairs")
                    result.append(dict(field=col,block=dict(zip(keys,key)),output_records=[a,b],
                                       gap=str(y-x),basis=spec["basis"],action="review only"))
    return result


def reconcile(plan,data,events,actual,values,header,out,summary):
    rowmap={(x["src"],x["record"]):x for x in data}
    bycell={(x["src"],x["record"],x["field"]):x for x in events}
    checks=[]
    for check in plan.get("checkpoints",[]):
        key=(check["source"],check["record"])
        field=check["field"]
        if key not in rowmap or field not in header or not check.get("basis") or not isinstance(check["expected"],str):
            raise ValueError("invalid checkpoint reference, basis or expected string")
        link=rowmap[key]
        target=actual[link["output_record"]-2]
        event=bycell.get((*key,field),{})
        found=target[field]
        same=found==check["expected"]
        if not same and field in values and found and check["expected"]:
            same=Decimal(found)==number(check["expected"],{})
        if "reason" in check:same=same and check["reason"] in event.get("rules",[])
        if "unit" in check:
            unit_col=values.get(field,{}).get("unit")
            same=same and bool(unit_col) and target[unit_col]==check["unit"]
        checks.append(dict(check=check,output_record=link["output_record"],observed=found,passed=bool(same)))
    dump(out/"checkpoints.json",checks)
    if any(not c["passed"] for c in checks):raise ValueError("dictionary checkpoint mismatch, see checkpoints.json")
    profiles=defaultdict(Counter)
    reasons=Counter()
    for item in events:
        if item["field"] not in values:continue
        v=item["evidence"]
        key=(item["src"],item["field"],v.get("metric"),v.get("source_unit") or v.get("raw_unit") or "")
        row=rowmap[item["src"],item["record"]]
        counter=profiles[key]
        counter["input"]+=1
        if row.get("omit"):counter["merged"]+=1
        elif not item["value"]:
            counter["empty"]+=1
            reasons[item["rules"][-1]]+=1
        else:
            counter["numeric"]+=1
            if Decimal(item["value"])==0:counter["zero"]+=1
    records=[]
    for (source,field,metric,unit),q in profiles.items():
        if q["input"]!=q["merged"]+q["empty"]+q["numeric"]:raise ValueError("bad profile")
        records.append(dict(source=source,field=field,metric=metric or "",source_unit=unit,
                            **{k:q[k] for k in ["input","merged","empty","numeric","zero"]}))
    for field in values:
        part=[a for a in records if a["field"]==field]
        if (sum(a["numeric"]+a["empty"] for a in part)!=len(actual)
              or sum(a["empty"] for a in part)!=summary["fields"][field]["output_empty"]
              or sum(a["zero"] for a in part)!=summary["fields"][field]["output_zero"]):
            raise ValueError("profiles do not match output")
    save(out/"profiles.csv",["source","field","metric","source_unit","input","merged","empty","numeric","zero"],records)
    close=review_close(plan,actual,data,values,header)
    dump(out/"near-review.json",close)
    summary.update(checkpoints_passed=len(checks),near_review_pairs=len(close),retained_empty_reasons=dict(reasons))
    lines=["# 清洗核对",f"依据为 {plan['basis']}",f"输入 {len(data)} 行，合并 {summary['omitted']} 行，输出 {len(actual)} 行。",
          f"有疑点的输入行共 {summary['review_input_rows']} 行。同键冲突 {summary['conflict_groups']} 组。近似候选 {len(close)} 对，仅供核查。",
          f"独立预期检查通过 {len(checks)} 项。" if checks else "本次未提供独立预期值，复算仅能验证执行一致性。",
          "## 交付表中的数值列"]
    for f in values:
        a=summary["fields"][f]
        lines.append(f"- {f} 有效数值 {len(actual)-a['output_empty']} 个，含零 {a['output_zero']} 个，空白 {a['output_empty']} 个。")
    lines.extend(["## 输出空白的原因（按测量单元格计）",", ".join(f"{k} × {v}" for k,v in reasons.items()) or "无",
                  "## 复核路径","先查 profiles.csv 各来源和单位的收支，再由 rows.json 的 output_record 返回原表。"
                  "查阅 cells.json 的原值和规则，分别核对 duplicates.json 与 near-review.json。"])
    (out/"quality.md").write_text("\n\n".join(lines)+"\n",encoding="utf8")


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
    codebook={}
    for k,spec in values.items():
        options=spec["rules"] if spec.get("by") else {None:{}}
        for metric,option in options.items():
            merged=dict(spec,**option)
            if merged.get("source_codes") and merged.get("map"):
                raise ValueError("do not remap measurement literals before scoped codes")
            codebook[k,metric]=source_dictionary(merged)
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
                val, new_u, flags, info = convert(x,r,u,codebook[k,metric])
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
    reconcile(plan,data,events,actual,values,header,out,quality_summary)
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
