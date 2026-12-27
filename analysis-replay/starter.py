"""Cheap reconnaissance for scientific tables, and a compact plan form with explicit assumptions."""
from __future__ import annotations
from pathlib import Path
from collections import Counter
from sources import profile,read,need,text,digest,under,save,table,DB,Gap,dec
from contract import shape,headers
from scope import statements,dictionary_name
import copy
import json

def prepare(p,src,case):
    """Complete only mechanical defaults. Never guess a contrast, scientific method or unit."""
    p=copy.deepcopy(p)
    # Harbor's documented /input/ prefix denotes the supplied root, including on a relocated replay.
    for origin in (p,p.get("population"),p.get("mirror"),p.get("inventory")):
        if isinstance(origin,dict) and isinstance(origin.get("input"),str) and origin["input"].startswith("/input/"):
            path=origin["input"][7:]
            need(path and not path.startswith("/"),"give one relative file under /input/")
            under(src,path)
            origin["input"]=path
    name=p.get("input")
    need(isinstance(name,str) and text(name),"input: give the actual path relative to INPUT")
    if "key" not in p and "row_id" not in p and not p.get("population") and not p.get("mirror"):
        p["row_id"]=True
    items=p.get("analyses",[p])
    variables=[a[k] for a in items for k in ("group","pair","subject","x","y") if isinstance(a.get(k),str)]
    p.setdefault("source",name+" · "+", ".join(dict.fromkeys(variables)))
    if not p.get("design"):
        p.setdefault("design","按给定记录作描述。独立性和代表性需由抽样设计另行确认。" if all(a.get('method','describe')=='describe' for a in items)
                     else "以所列分析单元相互独立为推断前提，原始读数本身不能验证这一前提。")
    p.setdefault("limitations","只解释本批有效观测。缺失机制、样本代表性和混杂需结合研究设计核实，不能由关联推断因果。")
    req,files,other,schema=shape(case)
    result=p.setdefault("files",{})
    for key,suffixes in {"figure":(".png",".svg",".pdf"),"report":(".md",),"rows":(".csv",)}.items():
        options=[k for k in files if k.lower().endswith(suffixes) and Path(k).name.lower() not in ("flow.csv","summary.csv","ledger.csv","sensitivity.csv",
                                "quality.csv","comparison.csv","conflicts.csv","impact.csv","inventory.csv","terms.csv","strata.csv","residuals.csv")]
        if len(options)==1 and key not in result and options[0] not in result.values():
            path=options[0]
            if key=="rows" and Path(path).name.lower() not in ("rows.csv","units.csv","clean.csv","cleaned.csv","analysis.csv","cleaned_data.csv","samples.csv","data.csv") and not p.get("columns"):
                continue
            result[key]=path
    if not result:p.pop("files",None)
    return p


def bind_case(plan,case,data,results):
    """Expand only declared projections. Persist them with the run's replayable plan."""
    from delivery import MAPPED,UNIT_COLS
    from contract import as_schema
    req,files,_,_=shape(case)
    a,c,s,f=results[0]
    rule=files.get(f['rows'])
    cols=headers(rule)
    exact=isinstance(rule,dict) and rule.get('exact_columns') is True
    if cols and all(isinstance(k,str) and k.strip() for k in cols) and len(cols)==len(set(cols)) and 'columns' not in plan and plan.get("row_unit")!='pairs' and not a.get("subject"):
        # Observed values by role, and other requested columns verbatim. No fuzzy column matching.
        roles={k:k for k in UNIT_COLS}
        for k in ("x","y","group"):
            if a.get(k) and a[k] not in roles:roles[a[k]]=k
        if isinstance(plan.get("key"),str):roles.setdefault(plan["key"],"id")
        for k in data["columns"]:roles.setdefault(k,"raw."+k)
        if set(cols)<=roles.keys() and (exact or not set(cols)<=set(UNIT_COLS)):
            plan["columns"]={k:roles[k] for k in cols}
    if len(results)!=1:return
    counts={"input_n","kept","excluded","n","observations"} | ({"n1","n2"} & set(s["test"]))
    measured=set(s["test"]) | {"method","unit","groups","order"}
    if {"low","high"}<=set(s["test"]):measured.add("ci")
    allowed={"sample":counts,"cleaning":counts|{"exclusions","flow","blanks"}}
    allowed.update({k:measured|counts for k in ("estimate","test","results","main_result","key_results","statistics")})
    explicit=plan.get("fields",{})
    additions={}
    for k,rule in req.items():
        if k in explicit:continue
        spec=as_schema(rule) or {}
        kind=spec.get("type")
        if k in ("quality","quality_checks") and kind in ("object",None):additions[k]="$quality"
        if k=="cleaning_log" and kind=="array":additions[k]="$changes"
        if k=="assumptions" and kind=="array":additions[k]="$assumptions_list"
        item=spec.get("items",{})
        if k=="artifacts" and kind=="array" and isinstance(item,dict) and item.get("type","string")=="string":
            additions[k]="$deliverables"
        if k not in allowed or not isinstance(rule,dict):continue
        parts=spec.get('required',[]) if spec else list(rule)
        out={}
        for attr in parts:
            ref=MAPPED.get(attr,attr)
            if ref in allowed[k] and (attr not in ("n_pairs","pairs") or a["method"]=="paired"):
                out[attr]="$"+ref
        if out:additions[k]=out
    if additions:plan.setdefault("fields",{}).update(additions)


def leaves(requirements,prefix=""):
    from contract import as_schema
    for key,rule in requirements.items():
        path=prefix+key
        nested={}
        spec=as_schema(rule)
        if spec:
            nested={k:spec.get("properties",{}).get(k) for k in spec.get("required",[])}
        elif isinstance(rule,dict) and not set(rule)&{"description","example","name"}:
            nested=rule
        if nested:yield from leaves(nested,path+".")
        else:yield path


def compact_overview(data,limit=10500):
    """One JSON document even when a workbook or a result schema has many columns."""
    encode=lambda v:json.dumps(v,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    # A ready file and a manual plan are alternative paths. Never ask the caller to transcribe a checked file.
    if data.get("draft") and not data.get("review"):
        evidence=data.get("plan_evidence") or {}
        if evidence and not evidence.get("review") and not evidence.get("conflicts"):
            method=evidence.get("fields",{}).get("method")
            if method in ("linear","spearman","pearson"):
                focus="核对 x、y 和两个单位，单一关联或回归无需 group、order、pair。"
            elif method=="paired":
                focus="核对 pair 是配对键，order 第一项减第二项，n 计完整对。"
            elif method=="welch":
                focus="核对 group 和 order，差值为第一项减第二项，子集另查 include。"
            else:
                focus="核对分析单位、组别和是否还要其他比较。"
            advice=("先读 WORK 中的 "+data["draft"]+"，对照委托、字典和 quotes。"+focus+
                    "筛选、缺测、设计及交付要求都满足时直接把该文件交给 run，无须重写。否则另写 plan.json 并检查遗漏。")
            full=encode(dict(data,next=advice))
            if len(full)<=limit:return full
    body=encode(data)
    if len(body)<=limit:return body
    out=dict(data,truncated=True,review=["以下为节选，须打开原件和 WORK 概况文件核对全部列、说明与结果约定。"])
    out.pop("plan_evidence",None)
    out.pop("draft",None)
    if out.pop("overlap",None):
        out["review"].append("工作区概况含 overlap。查看参与比较的列和未比列，匹配仅限于相应字段。")
    for key in ("result_keys","result_paths","paths"):
        out[key]=[str(x)[:110] for x in data.get(key,[])[:36]]
    out["source_options"]=[t for t in data.get("source_options",[]) if len(encode(t))<=440][:12]
    for key,width,count in (("instructions",950,4),("tables",500,8),("files",230,11),("views",220,4)):
        out[key]={str(k)[:180]:(v if len(encode(v))<=width else encode(v)[:width]+"…") for k,v in list(data.get(key,{}).items())[:count]}
    for key in ("tables","instructions","files","views","result_keys","result_paths","paths","source_options"):
        val=out[key]
        while len(encode(out))>limit and len(val)>(10 if key in ("result_keys","result_paths") else 1):
            if isinstance(val,dict):val.popitem()
            else:val.pop()
    if len(encode(out))>limit:
        out={k:out[k] for k in ("case_id","detail","truncated","review","next") if k in out}
        if len(encode(out))>limit:out.pop("case_id",None)
    return encode(out)


def overview(src,work=None):
    """Return a bounded map of files and fields, plus full metadata on disk, before any filtering."""
    root=Path(src).resolve()
    files=profile(root)
    case=read(root/"case.json") if (root/"case.json").is_file() else {}
    req,paths,notes,schema=shape(case)
    out={"case_id":case.get("case_id"),"result_keys":list(req),"files":{k:headers(v) if k.endswith((".csv",".tsv")) else None for k,v in paths.items()},
         "review":notes,"tables":{},"result_paths":list(leaves(req))}
    messages={}
    documents=dict(statements(root))
    for name,doc in documents.items():
        if name.startswith("case.json") and isinstance(case.get("dictionary"),str) and doc==case.get("dictionary"):
            if doc in files:continue
        if name=="README.md" and ("task.md" in files or "dictionary.md" in files):continue
        messages[name]=doc[:1900]+("… 请看原文" if len(doc)>1900 else "")
    out["instructions"]=messages
    for f,item in files.items():
        if item.get("issue"):
            out["tables"][f]={"inspect":item['issue'],"header":item.get("first_record",[])[:12]}
        if "columns" in item:
            cols=item["columns"]
            out["tables"][f]=dict(n=item.get("n"),columns=list(cols),blanks={k:v["blank"] for k,v in cols.items() if v["blank"]},
                                  levels={k:v['counts'] for k,v in cols.items() if v.get("counts")},note=item.get('inspect_header'))
        elif item.get("tables") or item.get("views"):
            out["tables"][f]={t:dict(n=v["rows"],columns=[a[0] for a in v['columns']],
                primary_key=v["primary_key"],references=v["references"]) for t,v in item['tables'].items()}
            if item.get("views"):out.setdefault("views",{})[f]=item['views']
        elif item.get("sheets"):
            out["tables"][f]=item['sheets']
        elif f.lower().endswith(".json") and f!="case.json":
            try:
                obj=read(under(root,f))
                if isinstance(obj,list) and obj and isinstance(obj[0],dict):
                    out["tables"][f]={"n":len(obj),"columns":list(obj[0])}
                elif isinstance(obj,dict):
                    out["tables"][f]={"json_keys":list(obj)[:60]}
            except Exception as exc:out["tables"][f]={"issue":str(exc)[:200]}
        if "if_no_header" in item:
            q=out["tables"].setdefault(f,{})
            q.update(first_record=item["first_record"],if_no_header=item["if_no_header"],note=item["inspect_header"])
            if "n" in q:q["if_header"]=q.pop("n")
    out["paths"]=list(files)
    # Copyable paths, base-table names and sheets. No selection of a preferred version or a statistical role.
    options=out["source_options"]=[]
    dictionary=dictionary_name(case)
    if dictionary:
        dictionary=Path(dictionary).as_posix()
        out["dictionary_file"]=dictionary
        if dictionary not in documents:
            out["review"].append("未能按文本读取指定字典，请核对文件位置、权限或工作表。")
    for f,item in files.items():
        if dictionary and f==dictionary:continue
        if "if_no_header" in item:
            out["review"].append(f+" 先确认首行。无表头须另给 header 数组。")
            continue
        if item.get("issue"):continue
        if item.get("tables"):
            options.extend(dict(input=f,table=t) for t,meta in item["tables"].items() if meta["rows"] and meta["columns"])
        elif item.get("sheets"):
            options.extend(dict(input=f,sheet=t) for t,meta in item["sheets"].items() if
                           (meta["rows_including_header"] or 0)>1 and meta["first_row"])
        elif item.get("columns") or f.lower().endswith(".json") and out["tables"].get(f,{}).get("n"):
            options.append(dict(input=f))
    from projected import preview
    overlap=preview(root,{k:v for k,v in files.items() if k!=dictionary})
    if overlap:out["overlap"]=overlap
    from clauses import explicit_plan,ready_draft
    clues=explicit_plan(root,out,files,documents)
    if clues:out["plan_evidence"]=clues
    if work is not None:
        work=Path(work).resolve()
        need(root!=work and root not in work.parents and work not in root.parents,"work must be separate from input")
        work.mkdir(parents=True,exist_ok=True)
        details=dict(files=files,case=case,summary=out)
        stamp=__import__("hashlib").sha256(json.dumps(details,ensure_ascii=False).encode()).hexdigest()[:12]
        name="overview-"+stamp+".json"
        if not (work/name).exists():save(work/name,details)
        out["detail"]=name
        draft=ready_draft(clues)
        if draft:
            from sources import dump
            target=work/("draft-"+stamp+".json")
            data=dump(draft)
            try:
                with target.open("x",encoding="utf8",newline="\n") as fp:fp.write(data)
            except FileExistsError:pass
            if not target.is_symlink() and target.is_file() and target.stat().st_size==len(data.encode("utf8")) and target.read_bytes()==data.encode("utf8"):
                out["draft"]=target.name
            else:
                out["review"].append("工作区有同名改稿，未覆盖。按原始约定另写计划。")
    out["next"]="按原件选择来源。source_options 仅列可参考的路径片段，无表头等需另看原件。给出 key 或 row_id、method、y、unit 和实际所需字段。"
    return out


def proof(plan,data,results,doc,stamp):
    """One line of provenance per analysis and a receipt for its real artifacts."""
    flow=[]
    for a,c,s,f in results:
        row={"name":a["name"],"method":a["method"],"raw_n":c["raw_n"],"included_rows":c["included_rows"],
             "units":s["n"],"selection":c["exclusions"],"order":c["order"],"assumptions":a["design"],
             "filters":{k:a[k] for k in ("where","include","bounds","pair","subject","aggregate") if k in a},
             "measures":{k:a[k] for k in ("x","xunit","y","unit","group","strata") if k in a},
             "status":"provisional" if s["provisional"] else "computed","result":None if s['provisional'] else s["test"],
             "links":{key:name for key,name in f.items() if name in stamp}}
        row["derivation"]=s.get("derivation")
        row["steps"]=[
            dict(step="read",input=plan["input"],rule=plan["source"],output="raw.json",n=c["raw_n"],
                 status="review" if data["issues"] else "read",review=data["issues"]),
            dict(step="select",input="raw.json",rule={k:plan.get(k) for k in ("key","row_id","duplicates","missing") if k in plan}|row["filters"],
                 output=f["ledger"],flow=f["flow"],n=c["included_rows"],units=s["n"],status="review" if data["issues"] or c["issues"] else "counted",
                 excluded=c["exclusions"],review=c["issues"]),
            dict(step="estimate",input=f["rows"],rule=a["method"],parameters=f["stats"]+"#semantics",output=f["stats"],
                 check="checks.json#"+a["name"],n=s["n"],status=row["status"],review=s["issues"]),
            dict(step="draw",input=f["rows"],rule=f["marks"] if f["marks"] in stamp else None,
                 output=f["figure"] if f["figure"] in stamp else None,status="rendered" if f["figure"] in stamp else "unavailable"),
            dict(step="report",input=f["stats"],rule="plan.json#fields",output=[results[0][3]["report"],"result.json"],status=doc["status"])]
        flow.append(row)
    return dict(case_id=doc.get("case_id"),status=doc["status"],input=plan["input"],sources=data["sources"],
                analysis=flow,changes=doc["changes"],bindings=plan.get("fields",{}),verified="checks.json",
                limits=doc["limitations"],issues=doc["issues"],environment=doc["environment"],
                files={k:v for k,v in stamp.items() if k in ("queries.sql","inventory.csv","quality.csv","comparison.csv","sensitivity.csv","strata.csv","terms.csv")})
