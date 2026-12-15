"""Build and independently re-read a contract-driven delivery from a dictionary plan."""
import argparse
import csv
import hashlib
import json
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
sys.path.insert(1,str(HERE.parent))
import clean
import independent
import verify_result as contract

FILES=dict(table="cleaned.csv",report="quality.md",review="review.csv",lineage="lineage.csv",
           rules="plan.json",code="code/deliver.py",log="run.json",summary="summary.json")
WORDS={"out_of_range":"超出允许范围","unit_conflict":"单位冲突","unknown_unit":"单位不明",
       "negative_sd":"负标准差","negative_se":"负标准误","key:conflict":"同键冲突，整组保留",
       "invalid_number":"数值无法解析","invalid_date":"日期无效","censored":"限值记录，保留原式",
       "key_incomplete":"主键不完整","unknown_metric":"指标未定义","unrecognized":"未认可的类别",
       "invalid_hour":"整点时刻无法识别","missing:blank":"应有值空缺"}

def require(condition,why):
    if not condition:
        raise ValueError(why)

def read(p):
    with p.open(encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f,strict=True)
        return reader.fieldnames,list(reader)

def starts(path,opts):
    # Keep engine/checkpoint indices logical. Publish physical start lines, including the header.
    with path.open(encoding=opts.get("encoding","utf-8-sig"),newline="") as f:
        it=csv.reader(f,delimiter=opts.get("delimiter",","),strict=True)
        result={}
        while True:
            start=it.line_num+1
            if next(it,None) is None:break
            result[len(result)+1]=start
        return result

def inside(root,name):
    p=(root/name).resolve()
    require(p.is_relative_to(root.resolve()) and p.is_file(),"missing or external input "+str(name))
    return p

def explain(r,labels,events):
    detail=[]
    units=defaultdict(list)
    for item in r["issues"]:
        field,_,reason=item.partition(":")
        if item=="key:conflict":
            detail.append(WORDS[item])
            continue
        if reason=="unknown_unit":
            evidence=events[r["src"],r["record"],field]["evidence"]
            units[evidence.get("unit_field") or "unit"].append(field)
            continue
        if reason.startswith("cross_limit:"):
            check=r["linear_checks"][reason.split(":")[1]]
            text=f"触发跨字段筛查，{r['clean'][field]} {check['op']} {check['limit']}，{check['basis']}，保留原有规范值"
        elif reason.startswith("qc:"):text="质控待核，"+reason[3:]
        elif reason.startswith("missing:"):text=WORDS.get(reason,"缺失，"+reason[8:])
        else:text=WORDS.get(item,WORDS.get(reason,reason))
        desc=labels.get(item,labels.get(reason,text))
        literal=r["raw"].get(field)
        detail.append(f"{field} {desc}"+("，原串 "+repr(literal) if literal is not None else ""))
    for col,fields in units.items():
        detail.append(f"{col} 单位不明或与指标不符，原串 {r['raw'].get(col,'')!r}，影响 {', '.join(fields)}")
    return " | ".join(detail)

def export(plan,case,dest,checks):
    run=dest/"evidence"
    rows=contract.load(run/"rows.json")
    events={(e["src"],e["record"],e["field"]):e for e in contract.load(run/"cells.json")}
    sources={t["id"]:t for t in plan["tables"]}
    values=plan.get("values",{})
    options=plan.get("delivery",{})
    labels=options.get("labels",{})
    header,table=read(run/"cleaned.csv")
    physical={src:starts(dest/"input"/t["path"],t) for src,t in sources.items()}
    base=Counter(Path(t["path"]).name for t in sources.values())
    names={s:(Path(t["path"]).name if base[Path(t["path"]).name]==1 else t["path"]) for s,t in sources.items()}
    # Optionally label empty slots by the dimension of the *output* column. Keep source units in lineage.
    unit_edits={}
    if options.get("blank_units")=="target":
        for r in rows:
            if r.get("omit"):continue
            for col,spec in values.items():
                event=events[r["src"],r["record"],col]
                ev=event["evidence"]
                rule=dict(spec,**spec.get("rules",{}).get(ev.get("metric"),{}))
                uc=ev.get("unit_field",rule.get("unit"))
                if not r["clean"][col] and uc and rule.get("target") and "unknown_metric" not in event["rules"]:
                    j=r["output_record"]
                    table[j-2][uc]=rule["target"]
                    unit_edits[j,uc]="target_label_only"
    clean.save(dest/FILES["table"],header,table)
    actual_header,actual=read(dest/FILES["table"])
    out_lines=starts(dest/FILES["table"],{})
    require(header==actual_header and actual==table,"table readback mismatch")
    review,trail=[],[]
    counts=defaultdict(Counter)
    differences={}
    copies=defaultdict(list)
    concerns=defaultdict(list)
    for item in rows:
        if item["issues"]:concerns[item["output_record"]].append(item)
        if item.get("duplicate")=="conflict":
            copies[tuple(item["clean"][k] for k in plan["key"])].append(item)
    for key,members in copies.items():
        changed=[]
        for col in header:
            states=[r["clean"][col] for r in members]
            if len({Decimal(x) if x and col in values else x for x in states})>1:
                changed.append(col)
        for col in values:
            if col not in changed and len({tuple(events[r["src"],r["record"],col]["rules"]) for r in members if not r["clean"][col]})>1:
                changed.append(col+"（空白原因不同）")
        differences[key]=", ".join(changed) or "原串或未决依据"
    for r in rows:
        src,i,j=r["src"],r["record"],r["output_record"]
        origin=sources[src]
        file=names[src]
        renames={v:k for k,v in origin.get("rename",{}).items()}
        decision="merge" if r.get("omit") else "conflict" if r.get("duplicate")=="conflict" else "keep"
        if not r.get("omit") and concerns[j]:
            reasons=[]
            all_issues=[]
            for affected in concerns[j]:
                detail=explain(affected,labels,events)
                if affected is not r:
                    s=affected["src"]
                    detail=f"合并来源 {names[s]} 第 {physical[s][affected['record']]} 行，"+detail
                reasons.append(detail)
                all_issues.extend(affected["issues"])
            reason=" | ".join(reasons)
            if decision=="conflict":
                key=tuple(r["clean"][k] for k in plan["key"])
                reason+="，键 "+" / ".join(key)+"，差异字段 "+differences[key]
            review.append(dict(source=file,source_row=physical[src][i],output_row=out_lines[j],reason=reason,
                               issues="|".join(dict.fromkeys(all_issues))))
        for field in header:
            e=events.get((src,i,field),{})
            ev=e.get("evidence",{})
            rules=list(e.get("rules",["unchanged"]))
            if (j,field) in unit_edits: rules.append(unit_edits[j,field])
            output=actual[j-2][field]
            if not r.get("omit") and (j,field) not in unit_edits:
                require(output==r["clean"][field],"output lineage mismatch")
            if not r.get("omit") and field in values and not output:
                counts[field][clean.empty_reason(e)]+=1
            default=plan.get("fields",{}).get(field,{}).get("basis",plan["basis"])
            trail.append(dict(source=file,source_row=physical[src][i],field=renames.get(field,field),raw=r["raw"][field],
                              output_row=out_lines[j],output_field=field,output_value=output,action=decision,
                              rule="|".join(rules),basis=e.get("basis",default),source_id=src,
                              raw_unit=ev.get("raw_unit") or "",factor=ev.get("factor",""),offset=ev.get("offset",""),
                              pre_offset=ev.get("pre_offset",""),divisor=ev.get("divisor","")))
    clean.save(dest/FILES["lineage"],list(trail[0]) if trail else
               ["source","source_row","field","raw","output_row","output_field","output_value","action","rule","basis"],trail)
    q=contract.load(run/"quality.json")
    n=len(actual)
    metrics={}
    for col in header:
        blank=sum(not r[col].strip() for r in actual)
        require(blank==q["fields"][col]["output_empty"] or any(c==col for _,c in unit_edits),"blank count "+col)
        m=dict(blank=blank,denominator=n,blank_rate=blank/n if n else None)
        if col in values:
            zero=sum(bool(r[col]) and Decimal(r[col])==0 for r in actual)
            require(blank==sum(counts[col].values()) and zero==q["fields"][col]["output_zero"],"field counts "+col)
            m.update(numeric=n-blank,zero=zero,blank_reasons=dict(counts[col]))
        metrics[col]=m
    held={r["output_row"] for r in review}
    require(len(review)==q["review_output_rows"]==len(held),"review mismatch")
    close=contract.load(run/"near-review.json")
    require(len(close)==q["near_review_pairs"],"wrong number of nearby pairs")
    attached={item["output_row"]:item for item in review}
    kept={r["output_record"]:r for r in rows if not r.get("omit")}
    for pair in close:
        a,b=pair["output_records"]
        for j,other in [(a,b),(b,a)]:
            r=kept[j]
            s=r["src"]
            line=out_lines[j]
            record=attached.setdefault(line,dict(source=names[s],source_row=physical[s][r["record"]],
                             output_row=line,reason="",issues=""))
            reason=f"{pair['field']} 与主表第 {out_lines[other]} 行近似，差 {pair['gap']}，仅复核不归并。{pair['basis']}"
            record["reason"]+=(" | " if record["reason"] else "")+reason
            if "near_review" not in record["issues"].split("|"):
                record["issues"]=(record["issues"]+"|near_review").strip("|")
    if close:review=[attached[n] for n in sorted(attached)]
    held=set(attached)
    clean.save(dest/FILES["review"],["source","source_row","output_row","reason","issues"],review)
    require(n+q["omitted"]==len(rows) and len(trail)==len(rows)*len(header),"population mismatch")
    groups=contract.load(run/"duplicates.json")
    conflicts=sum(g["kind"]=="conflict" for g in groups)
    require(q["conflict_groups"]==conflicts,"conflict count")
    warning=[]
    if close:warning.append(f"共 {len(close)} 对近似记录需复核，未按距离归并。详见 review.csv 及 evidence/near-review.json。")
    if not n: warning.append("源表没有可交付的数据行。")
    if held: warning.append(f"{len(held)} 行需对照 review.csv 审核，其中同键冲突 {conflicts} 组。")
    for key,cols in list(differences.items())[:20]:
        warning.append("冲突键 "+repr(key)+"，需核对 "+cols+"。")
    # Known missing codes and structural gaps are part of the denominator, not pending actions.
    remaining=[r for r in review if r["issues"]!="key:conflict"]
    for item in remaining[:30]:
        warning.append(f"{item['source']} 第 {item['source_row']} 行，{item['reason']}。")
    if len(remaining)>30:warning.append(f"其余 {len(remaining)-30} 条非单纯冲突问题见 review.csv。")
    if q["unchecked_columns"]: warning.append("未声明的透传字段 "+", ".join(q["unchecked_columns"]))
    if options.get("uncertainty"): warning.extend(options["uncertainty"])
    status=options.get("status","partial" if warning else "complete")
    require(status!="complete" or not warning,"unresolved issues cannot be marked complete")
    summary=dict(input_rows=len(rows),output_rows=n,merged=q["omitted"],duplicate_groups=len(groups),
                 conflict_groups=conflicts,review_rows=len(held),fields=metrics,
                 unflagged_rows=n-len(held),sources=q["sources"],checks=checks,near_review_pairs=len(close))
    if "summary_pair" in q: summary["pair_counts"]=q["summary_pair"]["counts"]
    clean.dump(dest/FILES["summary"],summary)
    report(plan,summary,groups,review,status,warning,events,dest,rows,physical,out_lines,names)
    return dict(case_id=case["case_id"],status=status,uncertainty=warning,**FILES),summary

def report(plan,s,groups,review,status,warning,events,dest,rows,physical,out_lines,names):
    n=s["output_rows"]
    opt=plan.get("delivery",{})
    out=["# 汇总表清洗质量报告","",plan["basis"],"",
         f"状态 {status}。输入 {s['input_rows']} 行，合并 {s['merged']} 行，输出 {n} 行。"
         f"复核 {s['review_rows']} 行，无复核标记 {s['unflagged_rows']} 行。",
         f"重复 {len(groups)} 组，整组等价 {len(groups)-s['conflict_groups']} 组，冲突 {s['conflict_groups']} 组，冲突行 {sum(len(g['sources']) for g in groups if g['kind']=='conflict')} 行。",
         "按 "+("、".join(plan.get("key",[])) or "无指定键")+" 核对。"+("仅合并整组等价的完整键，保留第一个来源。" if plan.get("duplicates")=="collapse_identical" else "不自动合并。"),
         "", "## 字段核对","",
         "空白率以输出行数为分母。零包含在数值中。元数据空白含合法空注记，具体原因见逐格记录。",
         "", "|字段|实有数值|空白|空白率|真实零|空白原因|","|---|---:|---:|---:|---:|---|"]
    for field,m in s["fields"].items():
        pct=f"{m['blank_rate']:.2%}" if n else "无分母"
        codes=", ".join(f"{k} × {v}" for k,v in m.get("blank_reasons",{}).items())
        out.append(f"|{field.replace('|','&#124;')}|{m.get('numeric','—')}|{m['blank']}|{pct}|{m.get('zero',0)}|{codes}|")
    out+=["","文本代码不作为数值零统计。记录中的 not_applicable 只代表结构性缺位，不能将其当作实测缺失。"]
    if "pair_counts" in s:
        out+=["","成对统计按保留版本计，"+", ".join(f"{k} {v}" for k,v in s["pair_counts"].items())+"。"]
    out+=["","## 来源、转换和重复处置",""]
    for name,m in s["sources"].items():
        out.append(f"- {name} 输入 {m['records']} 行，保留 {m['retained']} 行，合并 {m['merged']} 行。")
    conversions=Counter()
    aliases=Counter()
    for e in events.values():
        v=e["evidence"]
        if "source_number" not in v or "factor" not in v or v.get("matched_before_conversion"):continue
        pre,div=v.get("pre_offset","0"),v.get("divisor","1")
        if Decimal(v["factor"])!=Decimal(div) or Decimal(v.get("offset","0"))!=0 or Decimal(pre):
            conversions[(e["field"],v.get("metric"),v.get("source_unit"),v.get("target_unit"),v.get("factor"),v.get("offset"),pre,div)]+=1
        elif v.get("raw_unit") and v.get("target_unit") and v["raw_unit"]!=v["target_unit"]:
            aliases[(v["raw_unit"],v["target_unit"])]+=1
    out.append(f"- 合并前有 {sum(conversions.values())} 个数值分量经过倍率或偏移换算，另有 {sum(aliases.values())} 个数值分量仅规范单位写法。原串、倍率和依据见 lineage.csv。")
    for (a,b),num in aliases.items():
        out.append(f"- 单位 {a!r} 规范为 {b!r}，不改变数值，共 {num} 格。")
    for (field,metric,a,b,f,o,pre,div),num in conversions.items():
        formula=f"(原值 + {pre}) × {f} / {div} + {o}" if pre!="0" or div!="1" else f"原值 × {f} + {o}"
        out.append(f"- {field} {metric or ''} 从 {a} 到 {b}，{formula}，共 {num} 格。")
    for idx,test in enumerate(plan.get("linear_checks",[])):
        checked=[r["linear_checks"][str(idx)] for r in rows if str(idx) in r.get("linear_checks",{})]
        out.append(f"- {test['basis']}。按规范值筛查 {test['left']} {test['op']} {test['right']} × {test['factor']} + {test.get('offset',0)}。归并前可比 {len(checked)} 行，触发 {sum(v['flag'] for v in checked)} 行，缺项跳过 {len(rows)-len(checked)} 行。")
    if groups:out.append("- 组内来源、归并去向及交付 CSV 的行号均按含表头的物理起始行计。")
    links={(r["src"],r["record"]):out_lines[r["output_record"]] for r in rows}
    for g in groups[:50]:
        refs="、".join(f"{names[src]} 第 {physical[src][i]} 行" for src,i in g["sources"])
        dests="、".join(str(links[tuple(ref)]) for ref in g["kept"])
        kind="同键冲突，全组保留" if g["kind"]=="conflict" else ("整组等价，保留首行" if len(g["kept"])==1 else "整组等价，全部保留")
        out.append(f"- {' / '.join(g['key'])}，{kind}。来源 {refs}，对应主表第 {dests} 行。")
    if len(groups)>50: out.append("其余组见 evidence/duplicates.json。")
    omitted=[r for r in rows if r.get("omit")]
    for r in omitted[:50]:
        out.append(f"- 归并去向　{names[r['src']]} 第 {physical[r['src']][r['record']]} 行 → 主表第 {out_lines[r['output_record']]} 行。")
    if len(omitted)>50:out.append("其余归并去向见 lineage.csv。")
    out+=["","## 限制与复核","",*warning,*opt.get("notes",[]),
          *opt.get("method",[]),
          "汇总行不能当作独立个体。未检出、限值和无效值不得替零。冲突组裁定前不要重复计权。按所需分量和量纲筛选，披露缺失及排除范围。",
          f"第二套规则独立核验 {s['checks']['checked']} 项。覆盖与未覆盖范围见 summary.json。逐字段依据和输入行号见 lineage.csv。"]
    out.append("待核原因按保留行汇总于 review.csv，包含被合并来源的未决问题。全部源行与主表行的对应关系见 lineage.csv。字典已声明无需复核的缺失只计入空白。")
    if plan.get("revision"):
        info=plan["revision"]
        out.append(f"数据已更新。重定位检查点 {info['retained']} 个，撤下无法确认的旧检查点 {info['retired']} 个。已重新核对当前输入与规则，原件限定的文字说明未沿用。")
    out+=["","## 离线复现","","Python 3.9 以上标准库。在交付目录执行 `python -B code/deliver.py plan.json input ../new_output`，目标须为空。"
          "独立复核执行 `python -B code/deliver.py --check .`。版本与输入摘要见 run.json。"]
    (dest/FILES["report"]).write_bytes(("\n".join(out)+"\n").encode())

def bind(obj,context):
    if isinstance(obj,dict): return {k:bind(v,context) for k,v in obj.items()}
    if isinstance(obj,list): return [bind(v,context) for v in obj]
    if isinstance(obj,str) and obj.startswith("$"):
        item=context
        for k in obj[1:].split("."): item=item[k]
        return item
    return obj

def digest(folder):
    return {p.relative_to(folder).as_posix():clean.sha(p) for p in sorted(folder.rglob("*")) if p.is_file()}

def anchor(plan,inputs):
    """Key fixed assertions to exact records; never transfer an answer to a changed value."""
    raw={}
    formats={}
    for t in plan["tables"]:
        cols,rows=clean.load_table(inputs/t["path"],t)
        formats[t["id"]]=cols
        raw[t["id"]]=[hashlib.sha256(json.dumps(r,ensure_ascii=False,sort_keys=True).encode()).hexdigest() for r in rows]
    files=digest(inputs)
    data={t["path"] for t in plan["tables"]}
    lock=dict(tables={k:v for k,v in files.items() if k in data},context={k:v for k,v in files.items() if k not in data},headers=formats)
    prior=plan.get("input_lock")
    checks=plan.get("checkpoints",[])
    if prior and prior!=lock:
        require(prior.get("context")==lock["context"] and prior.get("headers")==formats and
                prior.get("tables",{}).keys()==lock["tables"].keys(),"source schema or instructions changed; re-read dictionary")
        keep=[]
        for c in checks:
            hashed=raw[c["source"]]
            ref=c.get("original_record_sha256")
            if ref and hashed.count(ref)==1:
                keep.append(dict(c,record=hashed.index(ref)+2))
        plan["checkpoints"]=keep
        plan["revision"]=dict(retained=len(keep),retired=len(checks)-len(keep))
        opt=plan.get("delivery",{})
        for key in ("notes","uncertainty"):opt.pop(key,None)
    for c in plan.get("checkpoints",[]):
        idx=c["record"]-2
        require(0<=idx<len(raw[c["source"]]),"checkpoint source line out of range")
        c["original_record_sha256"]=raw[c["source"]][idx]
    plan["input_lock"]=lock

def build(planfile,root,dest):
    plan=contract.load(planfile)
    case=contract.load(root/"case.json")
    opt=plan.get("delivery",{})
    require(all(isinstance(opt.get(k,[]),list) for k in ["notes","method","uncertainty","context"]),"array required for delivery notes, method, uncertainty, context")
    inputs=dest/"input"
    inputs.mkdir()
    files={"case.json",*(x.name for x in root.iterdir() if x.is_file() and
                       (x.name=="task.md" or x.stem=="dictionary")),*opt.get("context",[])}
    for t in plan["tables"]:
        name=inside(root,t["path"]).relative_to(root.resolve()).as_posix()
        t["path"]=name
        t.setdefault("id",Path(name).name)
        files.add(name)
    for name in files:
        original=inside(root,name)
        frozen=inputs/original.relative_to(root.resolve())
        frozen.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(original,frozen)
        require(clean.sha(original)==clean.sha(frozen),"input changed during capture")
    require(case==contract.load(inputs/"case.json"),"case changed during capture")
    anchor(plan,inputs)
    clean.dump(dest/"plan.json",plan)
    run=dest/"evidence"
    local=dest/"replay-plan.json"
    resolved=contract.load(dest/"plan.json")
    for t in resolved["tables"]:t["path"]="input/"+t["path"]
    clean.dump(local,resolved)
    clean.execute(local,run)
    clean.verify(run)
    checks=json.loads(json.dumps(independent.audit(run),sort_keys=True))
    default,s=export(plan,case,dest,checks)
    code=dest/"code"
    code.mkdir()
    for module in [clean,independent,contract,sys.modules[__name__]]:
        f=Path(module.__file__)
        shutil.copyfile(f,code/f.name)
    clean.dump(dest/"run.json",dict(python=sys.version,inputs=digest(inputs),code=digest(code),
               case_id=case["case_id"],randomness="none",independent=checks,engine_replay="passed"))
    if "result" in opt:
        result=bind(opt["result"],dict(default,stats=s))
        result.setdefault("case_id",case["case_id"])
    else:
        spec=case["output_contract"]
        wanted=spec.get("properties",spec) if isinstance(spec,dict) else spec
        result={k:v for k,v in default.items() if k=="case_id" or k in wanted}
    clean.dump(dest/"result.json",result)
    check=contract.check(inputs/"case.json",dest)
    check["sha256"]={Path(k).as_posix():v for k,v in check["sha256"].items()}
    clean.dump(dest/"verification.json",check)
    return check

def verify(dest):
    contract.check(dest/"input/case.json",dest)
    clean.verify(dest/"evidence")
    with tempfile.TemporaryDirectory() as temp:
        rebuilt=Path(temp)
        build(dest/"plan.json",dest/"input",rebuilt)
        expected=digest(rebuilt)
        for name,sha in expected.items():
            if name in ("run.json","evidence/manifest.json"):continue
            require(clean.sha(inside(dest,name))==sha,"rebuild differs "+name)
        for name in ("run.json","evidence/manifest.json"):
            a,b=contract.load(dest/name),contract.load(rebuilt/name)
            a.pop("python",None)
            b.pop("python",None)
            require(a==b,"rebuild differs "+name)
    return {"verified":True,"files":len(expected)}

def publish(plan,root,dest):
    require(not dest.exists() or not any(dest.iterdir()),"use an empty delivery directory")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        temp=Path(td)
        result=build(plan,root,temp)
        dest.mkdir(exist_ok=True)
        for p in sorted(temp.iterdir(),key=lambda x:x.name=="result.json"):
            if p.is_dir():shutil.copytree(p,dest/p.name)
            else:shutil.copyfile(p,dest/p.name)
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--check",type=Path)
    parser.add_argument("paths",nargs="*",type=Path)
    a=parser.parse_args()
    if a.check and not a.paths: answer=verify(a.check.resolve())
    elif not a.check and len(a.paths)==3: answer=publish(*(p.resolve() for p in a.paths))
    else: parser.error("PLAN INPUT_DIR EMPTY_OUTPUT or --check OUTPUT")
    print(json.dumps(answer,ensure_ascii=False))
