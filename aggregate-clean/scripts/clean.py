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
from fractions import Fraction
from pathlib import Path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode("utf-8"))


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
    allowed=rule.get("fullwidth",False)
    if allowed is True:
        allowed="０１２３４５６７８９．"
    elif allowed=="numeric":
        allowed="０１２３４５６７８９．，＋－ｅＥ＜＞（）"
    if allowed is not False:
        if not isinstance(allowed,str) or not allowed or any(c not in "０１２３４５６７８９．，＋－ｅＥ＜＞（）" for c in allowed):
            raise ValueError("fullwidth requires a boolean or explicit fullwidth numeric characters")
        x = "".join(chr(ord(c)-0xfee0) if c in allowed else c for c in x)
    return x.replace("−","-")


def parse_date(x,fmt):
    # strptime accepts a single digit for month/day and can guess the wrong split.
    if re.fullmatch(r"(?:%[YymdjHIMS])+",fmt):
        width=sum({"Y":4,"j":3}.get(c,2) for c in fmt[1::2])
        if len(x)!=width or not x.isascii() or not x.isdigit():
            raise ValueError("wrong compact date width")
    d=datetime.strptime(x,fmt)
    # Strict ordinal dates must round-trip. strptime alone rolls day 366 into January.
    if "%j" in fmt and (not ("%Y" in fmt or "%y" in fmt) or d.strftime(fmt)!=x):
        raise ValueError("invalid ordinal date")
    return d.isoformat() if re.search(r"%[HIMSpfzZXc]",fmt) else d.date().isoformat()


def metric_rules(spec):
    options=spec["rules"] if spec.get("by") else {None:{}}
    for metric,option in options.items():
        yield metric,dict(spec,**option)


def unit_fields(spec):
    return {r["unit"] for _,r in metric_rules(spec) if r.get("unit")}


def number(x, rule):
    x = canonical(x.strip(),rule)
    if rule.get("parentheses") and x.startswith("(") and x.endswith(")"):
        x=x[1:-1].strip()
    if rule.get("power10") and "×" in x:
        m=re.fullmatch(r"([+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+))\s*×\s*10\s*(?:\^([+-]?[0-9]+)|([+-][0-9]+)|([⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+))",x)
        if not m: raise ValueError("ambiguous exponent")
        exp=(m[2] or m[3] or m[4]).translate(str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻","0123456789+-"))
        x=m[1]+"e"+exp
    # Decimal and Unicode \d accept fullwidth digits even without a conversion rule.
    if not x.isascii():
        raise ValueError("numeric script not enabled by the dictionary")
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


def unit_tokens(r, field_rule):
    """Only declared aliases of a unit allowed for this metric may be suffixes."""
    if not r.get("target"):
        return {}
    mapping = {u:u for u in [*r.get("units", {}), r["target"]]}
    allowed = set(mapping)
    for literal, target in field_rule.get("map", {}).items():
        if literal in allowed and target != literal:
            raise ValueError("unit alias shadows a conversion rule")
        if literal and target in allowed:
            mapping[literal] = target
    return dict(sorted(mapping.items(),key=lambda p: (-len(p[0]),p[0])))


def split_unit(x, r, tokens):
    if not r.get("inline"):
        return x, None, None
    try:
        number(x, r)
    except ValueError:
        pass
    else:
        return x, None, None
    for suffix, unit in tokens.items():
        if not suffix or not x.endswith(suffix):
            continue
        prefix = x[:-len(suffix)]
        # Numeric unit labels must have an explicit token boundary.
        if suffix[0].isdigit() and not prefix[-1:].isspace():
            continue
        try:
            number(prefix, r)
        except ValueError:
            continue
        return prefix.strip(), unit, suffix
    return x, None, None


def source_dictionary(r, tokens):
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
        literal, _, _ = split_unit(v,r,tokens)
        try:value=number(literal,r)
        except ValueError:continue
        if any(value in d for d in parsed.values()):
            raise ValueError("global missing conflicts with source_codes")
    return parsed


def check_dispersion(rule):
    """Only explicitly identified SD/SE are nonnegative and scale-only."""
    if "dispersion" not in rule:
        return
    if rule["dispersion"] not in ("sd","se"):
        raise ValueError("dispersion must be sd or se")
    for unit, transform in rule.get("units",{}).items():
        spec=transform if isinstance(transform,dict) else {"factor":transform}
        factor=Decimal(str(spec["factor"]))
        offset=Decimal(str(spec.get("offset",0)))
        div=Decimal(str(spec.get("divisor",1)))
        if (not factor.is_finite() or factor<=0 or not div.is_finite() or div<=0 or offset or
                Decimal(str(spec.get("pre_offset",0))) or (unit==rule.get("target") and factor!=div)):
            raise ValueError("dispersion requires positive scale, zero offset and identity at target")


def convert(x, r, u, codes=None, tokens=None):
    target = r.get("target")
    conv = r.get("units",{})
    detail = {}
    if target:
        x, suffix, literal = split_unit(x,r,tokens if tokens is not None else unit_tokens(r,{}))
        if suffix and u and suffix != u:
            return "",u,["unit_conflict"],{"suffix":suffix,"inline_literal":literal,"column_unit":u}
        u = suffix or u or r.get("default_unit","")
        if u not in conv and u != target:
            return "",u,["unknown_unit"],{}
        spec = conv.get(u,"1")
        if not isinstance(spec,dict):
            spec = {"factor":spec}
        factor,offset = Decimal(str(spec["factor"])), Decimal(str(spec.get("offset","0")))
        before,div = Decimal(str(spec.get("pre_offset","0"))), Decimal(str(spec.get("divisor","1")))
        if not before.is_finite() or not div.is_finite() or div<=0 or not factor.is_finite() or not offset.is_finite() or not factor or (
                u == target and (factor != div or offset or before)):
            raise ValueError("invalid unit transform")
        detail = dict(source_unit=u, target_unit=target,factor=str(factor),offset=str(offset))
        if div!=1 or before:detail.update(pre_offset=str(before),divisor=str(div))
        if suffix:
            detail["inline_literal"]=literal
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
            if before:val+=before
            val*=factor
            if div!=1:
                try:val/=div
                except Inexact as err:raise ValueError("inexact quotient: specify a justified rounding rule in an adapter") from err
            if offset:val+=offset
        if suffix:
            flags.append("inline_unit")
        if u != target:
            flags.append("unit_conversion")
        u = target
    # Scoped missing codes take priority. Never turn an invalid spread into a usable number.
    if r.get("dispersion") and val < 0:
        detail.update(dispersion=r["dispersion"],rejected_number=str(val))
        return "",u,flags+["negative_"+r["dispersion"]],detail
    if ("min" in r and val < Decimal(str(r["min"]))) or ("max" in r and val > Decimal(str(r["max"]))):
        flags.append("out_of_range")
        detail["bounds"] = [r.get("min"), r.get("max")]
        if r.get("range_action","flag") == "null":
            return "", u, flags, detail
    return format(val,"f"),u,flags,detail


def linear_limits(plan,values):
    prepared=[]
    for spec in plan.get("linear_checks",[]):
        left,right=spec["left"],spec["right"]
        if left==right or not {left,right}<=values.keys() or spec["op"] not in {">","<",">=","<="} or not spec.get("basis"):
            raise ValueError("linear_checks require two distinct measurements, an inequality and basis")
        factor=number(str(spec["factor"]),{})
        offset=number(str(spec.get("offset",0)),{})
        prepared.append((left,right,spec["op"],factor,offset,spec["basis"]))
    return prepared

def classify(x, r):
    if x in r.get("missing",{}):
        return "missing:"+r["missing"][x]
    if not x.strip():
        return "missing:blank"
    if r.get("censor",True) and re.match(r"^\s*(?:[<>≤≥]|[Ll][Oo][DdQq]\b)", canonical(x,r)):
        return "censored"
    return None


def empty_reason(event):
    # A missing key is a consequence, not the cause of a blank measurement.
    return next(reason for reason in event["rules"]
                if reason not in {"key_incomplete", "inline_unit", "unit_conversion"})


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
    units=unit_fields(measure)
    if units-set(keys):raise ValueError("block by final unit before measuring distance")
    metric_units={m:r.get("unit") for m,r in metric_rules(measure)}
    tol=number(str(spec["absolute"]),{})
    if tol<0:raise ValueError("negative tolerance")
    pool=defaultdict(list)
    for item in data:
        if item.get("omit"):continue
        i=item["output_record"]
        row=actual[i-2]
        uc=metric_units.get(row.get(measure.get("by")))
        block=[f for f in keys if f not in units or f==uc]
        key=tuple((f,row[f]) for f in block)
        if not row[col] or any(not v.strip() for _,v in key):continue
        if any(reason.startswith(f+":") for f in block+[col] for reason in item["issues"]):continue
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
                    result.append(dict(field=col,block=dict(key),output_records=[a,b],
                                       gap=str(y-x),basis=spec["basis"],action="review only"))
    return result


def validate_pair(pair, values, fields):
    """Only paired columns from the same aggregate cell, in matching target units."""
    if pair is None:
        return
    if not isinstance(pair,dict) or not pair.get("basis"):
        raise ValueError("summary_pair requires the source definition of the paired columns")
    a,b = pair.get("mean"),pair.get("sd")
    if a == b or a not in values or b not in values:
        raise ValueError("summary_pair needs two distinct measurement fields")
    mean,sd=values[a],values[b]
    if "no_sd_when" in pair:
        cond=pair["no_sd_when"]
        if (not isinstance(cond,dict) or set(cond)!={"field","equals","basis"}
                or not all(isinstance(s,str) and s.strip() for s in cond.values())
                or cond["field"] not in fields or any(cond["field"] in unit_fields(v) for v in values.values())):
            raise ValueError("no_sd_when requires a metadata field, nonblank equals and a basis")
        allowed=fields[cond["field"]].get("allowed")
        if allowed is not None and cond["equals"] not in allowed:
            raise ValueError("no_sd_when conflicts with allowed metadata")
    if mean.get("by") != sd.get("by") or (mean.get("by") and set(mean["rules"]) != set(sd["rules"])):
        raise ValueError("inconsistent metric definitions for summary_pair")
    for metric in (mean["rules"] if mean.get("by") else [None]):
        left = dict(mean,**mean["rules"][metric]) if metric is not None else mean
        right = dict(sd,**sd["rules"][metric]) if metric is not None else sd
        if "dispersion" in left or right.get("dispersion","sd")!="sd":
            raise ValueError("dispersion contradicts summary_pair")
        if left.get("target") != right.get("target"):
            raise ValueError("mean and SD must have matching target units")
        for unit,transform in right.get("units",{}).items():
            t = transform if isinstance(transform,dict) else {"factor":transform}
            if (Decimal(str(t.get("offset","0"))) or Decimal(str(t.get("pre_offset","0")))
                    or Decimal(str(t["factor"])) <= 0 or Decimal(str(t.get("divisor",1)))<=0):
                raise ValueError("SD requires a positive scale and zero offset")
            source = left.get("units",{}).get(unit)
            if source is not None:
                src=source if isinstance(source,dict) else {"factor":source}
                if (abs(Fraction(str(src["factor"]))/Fraction(str(src.get("divisor",1)))) !=
                        Fraction(str(t["factor"]))/Fraction(str(t.get("divisor",1)))):
                    raise ValueError("mean and SD scales disagree for the same unit")


def pair_report(pair, data, actual, bycell, summary, out):
    a,b = pair["mean"],pair["sd"]
    nd = "missing:"+pair["nd_reason"] if pair.get("nd_reason") else None
    counts=Counter(dict(both_numeric=0,mean_only=0,sd_only=0,both_empty=0,not_detected=0))
    rows=[]
    for link in data:
        if link.get("omit"):
            continue
        n=link["output_record"]
        entry=actual[n-2]
        key=link["src"],link["record"]
        x,y = entry[a],entry[b]
        if y and Decimal(y)<0:
            raise ValueError("negative SD retained: check QC rules for "+str(key))
        why_a = "" if x else empty_reason(bycell[(*key,a)])
        why_b = "" if y else empty_reason(bycell[(*key,b)])
        if why_b=="not_applicable":
            state="no_sd_expected" if x else "no_sd_value_missing"
        elif x and y:
            state="both_numeric"
        elif x or y:
            state="mean_only" if x else "sd_only"
        else:
            state="not_detected" if why_a == why_b == nd else "both_empty"
        counts[state]+=1
        rows.append(dict(output_record=n,source=key[0],record=key[1],state=state,
                         mean_reason=why_a,sd_reason=why_b,conflict=link.get("duplicate")=="conflict"))
    empty = counts["both_empty"]+counts["not_detected"]+counts["no_sd_value_missing"]
    if (sum(counts.values()) != len(actual)
            or empty+counts["sd_only"] != summary["fields"][a]["output_empty"]
            or empty+counts["mean_only"]+counts["no_sd_expected"] != summary["fields"][b]["output_empty"]):
        raise ValueError("summary pair counts do not reconcile")
    save(out/"pairs.csv",["output_record","source","record","state","mean_reason","sd_reason","conflict"],rows)
    summary["summary_pair"]=dict(definition=pair,counts=dict(counts),conflicting_versions=sum(r["conflict"] for r in rows))
    notes=[]
    if "no_sd_when" in pair:
        notes.append(f"按{pair['no_sd_when']['basis']}，另有 {counts['no_sd_expected']} 行只报告主值、标准差不适用，"
                     f"{counts['no_sd_value_missing']} 行标准差不适用且主值缺失。上述不适用格计入物理空白，单独列出。")
    return ["## 均值和标准差按汇总单元核对",
            f"依据为 {pair['basis']}。每个保留版本计一次。{a} 与 {b} 均为数值的有 {counts['both_numeric']} 行，仅有均值 {counts['mean_only']} 行，仅有标准差 {counts['sd_only']} 行。"
            f"两列同时标为未检出的有 {counts['not_detected']} 行，其他双空 {counts['both_empty']} 行。",
            *notes,
            f"以上包含同键冲突的 {summary['summary_pair']['conflicting_versions']} 个版本。冲突未裁决前不能把它们当作独立观测。按 pairs.csv 查回分量原因。"]


def validate_layout(layout,cols,values,pair):
    if layout is None:
        return
    if not isinstance(layout,dict) or not isinstance(layout.get("basis"),str) or not layout["basis"].strip():
        raise ValueError("component_layout needs evidence")
    field=layout.get("field")
    if (not isinstance(field,str) or field not in cols or pair is not None
            or any(field in unit_fields(v) for v in values.values())):
        raise ValueError("component_layout needs a non-unit metadata field and no summary_pair")
    kinds=layout.get("active")
    if not isinstance(kinds,dict) or not kinds:
        raise ValueError("component_layout requires explicit active fields")
    for name,fields in kinds.items():
        if (not name.strip() or not isinstance(fields,list) or not all(isinstance(x,str) for x in fields)
                or len(fields)!=len(set(fields)) or set(fields)-set(values)):
            raise ValueError("invalid component_layout role or field")
    if set(values)!={k for fields in kinds.values() for k in fields}:
        raise ValueError("component_layout has an unused measurement column")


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
            unit_col=event.get("evidence",{}).get("unit_field")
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
            reasons[empty_reason(item)]+=1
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
          f"输入中带复核标记的有 {summary['review_input_rows']} 行，保留后有 {summary['review_output_rows']} 行。同键冲突 {summary['conflict_groups']} 组。近似候选 {len(close)} 对另列，不自动合并。",
          f"独立预期检查通过 {len(checks)} 项。" if checks else "本次未提供独立预期值，复算仅能验证执行一致性。",
          "## 交付表中的数值列",
          "按清洗表逐列计数。零值和带复核标记行的数值都包含在数值总数中，两者可能重合。复核标记来自 review.csv，可能涉及同一行的其他字段。能读出数字不代表可直接用于分析。"]
    for f in values:
        a=summary["fields"][f]
        rate=f"{a['output_empty_fraction']:.2%}" if actual else "空表，无分母"
        lines.append(f"- {f} 共 {a['output_numeric']} 个数值，含零 {a['output_zero']} 个。带复核标记的行中有 {a['numeric_on_review_rows']} 个数值。空白 {a['output_empty']} 个（{rate}）。")
    for reason,label in (("negative_sd","标准差"),("negative_se","标准误")):
        if reasons.get(reason):
            lines.append(f"- 负{label}隔离 {reasons[reason]} 格，数值留空，原串与依据见 cells.json。")
    if plan.get("summary_pair") is not None:
        lines.extend(pair_report(plan["summary_pair"],data,actual,bycell,summary,out))
    if plan.get("component_layout") is not None:
        layout=plan["component_layout"]
        active=Counter({f:0 for f in values})
        for row in actual:
            active.update(layout["active"][row[layout["field"]]])
        inactive=len(actual)*len(values)-sum(active.values())
        if inactive!=reasons["not_applicable"]:
            raise ValueError("component_layout accounting mismatch")
        summary["component_layout"]=dict(applicable=dict(active),not_applicable=inactive)
        lines.append(f"按{layout['basis']}，适用的测量位置共 {sum(active.values())} 个，另有 {inactive} 个不适用位置。逐列物理空白包含不适用位置。")
        for k,n in active.items():
            kept=summary["fields"][k]["output_numeric"]
            lines.append(f"- {k} 适用 {n} 个，实有数值 {kept} 个，适用但空白 {n-kept} 个。")
    lines.extend(["## 输出空白的原因（按测量单元格计）",", ".join(f"{k} × {v}" for k,v in reasons.items()) or "无",
                  "## 复核路径","先查 profiles.csv 各来源和单位的收支，再由 rows.json 的 output_record 返回原表。"
                  "查阅 cells.json 的原值和规则，分别核对 duplicates.json 与 near-review.json。"])
    (out/"quality.md").write_bytes(("\n\n".join(lines)+"\n").encode("utf8"))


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
    pair=plan.get("summary_pair")
    validate_pair(pair,values,cols)
    layout=plan.get("component_layout")
    validate_layout(layout,cols,values,pair)
    no_sd=(pair or {}).get("no_sd_when")
    codebook, tokens, effective = {}, {}, {}
    shared=set(plan.get("shared_units",[]))
    limits=linear_limits(plan,values)
    unit_specs={}
    for k,spec in values.items():
        if spec.get("by"):
            reserved.add(spec["by"])
        for metric,merged in metric_rules(spec):
            if merged.get("by")!=spec.get("by"):
                raise ValueError("metric override cannot change by")
            effective[k,metric]=merged
            uc=merged.get("unit")
            if uc and units.setdefault(uc,k)!=k and uc not in shared:
                raise ValueError("shared unit column: authorize in shared_units after checking common dimension")
            if uc in shared:
                declaration=(merged.get("target"),sorted(merged.get("units",{})),merged.get("unit_output"))
                if (spec.get("by") or merged.get("inline") or merged.get("default_unit") or
                    unit_specs.setdefault(uc,declaration)!=declaration):
                    raise ValueError("shared units require the same fixed target, source labels and output policy, no suffix")
            if merged.get("unit_output") not in (None,"target_or_blank"):
                raise ValueError("unknown unit_output")
            canonical("",merged)
            for symbol,transform in merged.get("units",{}).items():
                cfg=transform if isinstance(transform,dict) else {"factor":transform}
                if "factor" not in cfg or set(cfg)-{"factor","divisor","pre_offset","offset"}:
                    raise ValueError("use factor, divisor, pre_offset and offset for unit conversions")
                a,b,c,d=(number(str(cfg.get(k,v)),{}) for k,v in [("factor",1),("divisor",1),("pre_offset",0),("offset",0)])
                if not a or b<=0 or (symbol==merged.get("target") and (a!=b or c or d)):
                    raise ValueError("invalid transform for "+str(symbol))
            check_dispersion(merged)
            if merged.get("source_codes") and merged.get("map"):
                raise ValueError("do not remap measurement literals before scoped codes")
            tokens[k,metric]=unit_tokens(merged,cols.get(uc,{}))
            codebook[k,metric]=source_dictionary(merged,tokens[k,metric])
    # An overridden parent unit present in the input is still an inactive unit slot.
    if shared-set(units):raise ValueError("undeclared shared unit")
    unit_slots=set(units)|{v["unit"] for v in values.values() if v.get("unit") in header}
    if unit_slots & (reserved|set(values)):
        raise ValueError("unit columns cannot double as metrics or measurements")
    required_keys = set(keys)|reserved|set(units)
    protected=required_keys|({layout["field"]} if layout else set())|({no_sd["field"]} if no_sd else set())
    for k,r in cols.items():
        if "optional_blank" not in r:continue
        opt=r["optional_blank"]
        if (not isinstance(opt,dict) or set(opt)-{"basis","when"} or not isinstance(opt.get("basis"),str)
                or not opt["basis"].strip() or k in protected or "date_in" in r or "" in r.get("missing",{})
                or ("allowed" in r and "" not in r["allowed"])):
            raise ValueError("optional_blank needs a non-required metadata field and a basis")
        if "when" in opt:
            cond=opt["when"]
            if (not isinstance(cond,dict) or not cond or any(col==k or col not in cols or
                    not isinstance(val,str) or not val.strip() for col,val in cond.items())):
                raise ValueError("optional_blank requires explicit nonempty raw metadata conditions")
    required = required_keys|set(cols)|set(values)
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
        # Normalize metric labels first. Only the selected unit field may be rewritten.
        def resolve(k):
            by=values[k].get("by")
            metric=clean[by] if by else None
            if by and (not metric.strip() or "unrecognized" in reasons[by]):
                return metric,None
            return metric,effective.get((k,metric))

        inactive=set(unit_slots)
        for k in sorted(cols,key=unit_slots.__contains__):
            if k in unit_slots:
                owner=units.get(k)
                if not owner or (resolve(owner)[1] or {}).get("unit")!=k:
                    continue
                inactive.discard(k)
            r=cols[k]
            x = normal(raw[k],r)
            bases[k]=r.get("basis",plan["basis"])
            flag = classify(x,dict(r, censor=False))
            opt=r.get("optional_blank")
            if (opt and raw[k]==x=="" and all(raw[col]==val for col,val in opt.get("when",{}).items())):
                flag=None
                details[k]={"optional_blank":opt}
                reasons[k].append("optional_blank")
            elif (not opt and x == "" and "" in r.get("allowed", []) and "" not in r.get("missing", {})
                    and k not in required_keys and "date_in" not in r):
                flag = None
            if flag:
                reasons[k].append(flag)
                x = ""
            elif "allowed" in r and x not in r["allowed"]:
                reasons[k].append("unrecognized")
            elif r.get("clock_hour"):
                if re.fullmatch(r"(?:[01]?[0-9]|2[0-3])(?::00)?",x):
                    x=x.split(":")[0].zfill(2)+":00"
                else:
                    reasons[k].append("invalid_hour")
                    x=""
            elif "date_in" in r:
                try:
                    x = parse_date(x,r["date_in"])
                except ValueError:
                    reasons[k].append("invalid_date")
                    x = ""
            if x in r.get("review_on",{}):
                reasons[k].append("qc:"+r["review_on"][x])
            clean[k]=x
        if layout:
            field=layout["field"]
            if reasons[field] or clean[field] not in layout["active"]:
                raise ValueError(f"unknown component_layout role at {row['src']} record {row['record']}")
            active=layout["active"][clean[field]]
        numeric = set()
        original_units={u:clean[u] for u in units}
        exempt=set()
        for k,spec in values.items():
            metric,r=resolve(k)
            unknown=r is None
            if unknown:
                r={}
            uc=r.get("unit")
            if uc:
                inactive.discard(uc)
            if r.get("decimal_comma") and r.get("thousands"):
                raise ValueError("ambiguous comma policy")
            if "NFKC" in r.get("normalize",[]):
                raise ValueError("NFKC may turn footnotes into digits. If authorized use fullwidth='numeric' for fullwidth scientific notation or true for digits and point only.")
            if r.get("range_action","flag") not in ("flag","null"):
                raise ValueError("invalid range action")
            # Exact codes see only explicit normalize/map, never numeric folding.
            x = normal(raw[k],r)
            u = original_units[uc] if uc else ""
            bases[k]=r.get("basis",plan["basis"])
            if uc:
                bases[uc]=bases[k]
            details[k]={"metric":metric,"unit_field":uc,"raw_unit":raw.get(uc)}
            if "dispersion" in r:
                details[k]["dispersion"]=r["dispersion"]
            flag = classify(x,r)
            if not flag and r.get("fullwidth"):
                form=canonical(x,r)
                if r.get("censor",True) and re.match(r"^\s*[<>≤≥]",form):
                    flag="censored"
            cond=r.get("inactive_when")
            if cond and all(raw[c]==literal for c,literal in cond.items()):
                if raw[k] not in r.get("inactive_literals",[""]):
                    raise ValueError("unexpected data in structurally absent component "+k)
                clean[k]=""
                reasons[k].append("not_applicable")
                details[k]["inactive_when"]=cond
                continue
            structural=(no_sd and k==pair["sd"] and clean[no_sd["field"]]==no_sd["equals"]
                        and not reasons[no_sd["field"]])
            if layout and k not in active:
                if raw[k].strip() or x.strip():
                    raise ValueError(f"nonempty inactive field {k} at {row['src']} record {row['record']}")
                reasons[k].append("not_applicable")
                details[k]["component_layout"]={"field":field,"role":clean[field],"basis":layout["basis"]}
                clean[k]=""
                continue
            if structural and (raw[k].strip() or x.strip()):
                raise ValueError(f"unexpected SD for no_sd_when at {row['src']} record {row['record']}")
            if unknown:
                reasons[k].append("unknown_metric")
                clean[k]=""
            elif structural:
                reasons[k].append("not_applicable")
                details[k]["no_sd_when"]=no_sd
                clean[k]=""
            elif flag:
                reasons[k].append(flag)
                clean[k]=""
                if flag=="censored":
                    details[k]["limit_literal"]=x
            elif uc and not r.get("target"):
                raise ValueError(f"unit field requires target rule: {k}")
            else:
                val, new_u, flags, info = convert(x,r,u,codebook[k,metric],tokens[k,metric])
                clean[k]=val
                if val:
                    numeric.add(k)
                if uc and info.get("target_unit") and val:
                    clean[uc]=new_u
                    if ("inline_unit" in flags and not raw[uc].strip() and not u
                            and reasons[uc] in ([], ["missing:blank"])
                            and "" not in cols.get(uc,{}).get("missing",{})):
                        # A declared suffix supplies the unit, even with an empty unit column.
                        # Preserve the empty source and the unit evidence without a false conflict.
                        reasons[uc]=["unit_from_inline"]
                        details[uc]=dict(source_field=k,source_unit=info["source_unit"],
                                         target_unit=new_u,raw_unit=raw[uc])
                reasons[k].extend(flags)
                details[k].update(info)
            if uc and r.get("unit_output")=="target_or_blank" and not clean[k]:
                known=u==r.get("target") or u in r.get("units",{})
                clean[uc]=r.get("target","") if known else ""
                if not known and "unknown_unit" not in reasons[k]:
                    reasons[k].append("unknown_unit")
                details.setdefault(uc,{})["unit_label_only"]=True
            for code in r.get("known_missing",[]):
                if "missing:"+code in reasons[k] and (code in r.get("missing",{}).values()
                        or details[k].get("matched_before_conversion")):
                    exempt.add((k,"missing:"+code))
        if keys:
            if any(not clean[k].strip() or any(y in ("invalid_date","unrecognized") for y in reasons[k]) for k in keys):
                for k in keys:
                    if not clean[k].strip() or reasons[k]:
                        reasons[k].append("key_incomplete")
                row["duplicate"]="incomplete_key"
            else:
                groups[tuple(clean[k] for k in keys)].append(i)
        for k in header:
            if not raw[k].strip() and k not in inactive and k not in cols and k not in values and "unit_from_inline" not in reasons[k]:
                reasons[k].append("missing:blank")
            if clean[k]!=raw[k]:
                counts[k]["modified"]+=1
                if not reasons[k]:
                    reasons[k].append("normalized")
            for reason in reasons[k]:
                counts[k][reason]+=1
                if (k,reason) not in exempt and reason not in ("unit_conversion","normalized","inline_unit","unit_from_inline","not_applicable","optional_blank"):
                    row["issues"].append(k+":"+reason)
            if reasons[k] or k in values:
                events.append(dict(src=row["src"],record=row["record"],field=k,raw=raw[k],value=clean[k],
                                   rules=reasons[k] or ["unchanged"],basis=bases.get(k,plan["basis"]),
                                   evidence=details.get(k,{})))
        row["signature"]=tuple(("review",raw[k],clean[k],details.get(k,{}).get("raw_unit"))
                               if not plan.get("compare_normalized") and any(s.startswith(k+":") for s in row["issues"]) else
                               ("absent",tuple(reasons[k])) if not plan.get("compare_normalized") and not clean[k] and k in values else
                               ("n", Decimal(clean[k])) if k in numeric
                               else ("s", clean[k]) for k in header)
        for idx,(left,right,op,fac,add,basis) in enumerate(limits):
            if not clean[left] or not clean[right]:continue
            with localcontext() as ctx:
                ctx.prec=6000
                ctx.traps[Inexact]=True
                val=Decimal(clean[left])
                bound=Decimal(clean[right])*fac+add
            flag={">":val>bound,"<":val<bound,">=":val>=bound,"<=":val<=bound}[op]
            row.setdefault("linear_checks",{})[str(idx)]=dict(left=left,right=right,op=op,limit=str(bound),flag=flag,basis=basis)
            if flag:row["issues"].append(left+":cross_limit:"+str(idx))
    duplicates=[]
    for key, indexes in groups.items():
        if len(indexes)<2:
            continue
        same = len({data[j]["signature"] for j in indexes})==1
        kind = "equivalent" if same else "conflict"
        invalid_date=any(any(issue.endswith(":invalid_date") for issue in data[j]["issues"]) for j in indexes)
        drop = same and not invalid_date and plan.get("duplicates")=="collapse_identical"
        refs=[]
        for m,j in enumerate(indexes):
            row=data[j]
            row["duplicate"]=kind
            row["omit"]=bool(m and drop)
            refs.append([row["src"],row["record"]])
            if not same:
                row["issues"].append("key:conflict")
            elif not drop:
                row["issues"].append("key:equivalent_retained")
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
    # An unresolved source may have merged into an earlier row with the same normalized blanks.
    review_records={r["output_record"] for r in data if r["issues"]}
    for col in values:
        obs=[e for e in events if e["field"]==col]
        if len(obs)!=len(data):
            raise ValueError("incomplete measurement trail "+col)
        quality[col]["output_zero"]=sum(bool(row[col]) and Decimal(row[col])==0 for row in actual)
        quality[col]["output_numeric"]=sum(bool(row[col]) for row in actual)
        quality[col]["numeric_on_review_rows"]=sum(bool(actual[n-2][col]) for n in review_records)
        quality[col]["input_empty_reasons"]=dict(Counter(empty_reason(e) for e in obs if not e["value"]))
        if sum(quality[col]["input_empty_reasons"].values())!=sum(not r["clean"][col] for r in data):
            raise ValueError("exclusion accounting mismatch")
    quality_summary=dict(basis=plan["basis"],input_rows=len(data),output_rows=len(actual),sources=lineage,
                         omitted=len(data)-len(actual),review_input_rows=sum(bool(x["issues"]) for x in data),
                         review_output_rows=len(review_records),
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
