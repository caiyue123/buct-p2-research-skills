"""Populate a user-specific contract from verified artifacts. No guessed field names."""
import csv
import math
import shutil
from pathlib import Path
from cohort import sha,put,table
from verify_result import load
from recalculate import verify as recalculate


def path_value(data,path):
    for k in path.split("."):
        if isinstance(data,dict) and k in data:
            data=data[k]
        elif isinstance(data,list) and k.isdecimal() and int(k)<len(data):
            data=data[int(k)]
        else:
            raise ValueError("unresolved evidence path "+path)
    return data


def same(actual,want,path="result"):
    if type(actual)!=type(want):
        raise ValueError("type differs from evidence at "+path)
    if isinstance(want,dict):
        if actual.keys()!=want.keys():raise ValueError("fields differ from evidence at "+path)
        for k in want:same(actual[k],want[k],path+"."+k)
    elif isinstance(want,list):
        if len(actual)!=len(want):raise ValueError("length differs from evidence at "+path)
        for i,v in enumerate(want):same(actual[i],v,f"{path}[{i}]")
    elif actual!=want or (type(actual) is float and not math.isfinite(actual)):
        raise ValueError("value differs from evidence at "+path)


def receipt(root):
    run=load(root/"run.json")
    if run.get("status")!="complete" or run.get("owner")!="analysis-replay":
        raise ValueError("only complete analysis exports can be bound")
    for sub,entries in [("",run["artifacts"]),("code",run["inputs"]["code"])]:
        for name,digest in entries.items():
            file=root/sub/name
            if Path(name).name!=name or not file.resolve().is_relative_to(root.resolve()) or sha(file)!=digest:
                raise ValueError("artifact changed since analysis: "+name)
    return run


def evaluate(root,case,spec,write=False):
    """Rebuild the entire expected result, including lists and path roles."""
    run=receipt(root)
    recalculate(root)
    stat=load(root/"results.json")
    data=load(root/"cohort.json")
    log=data["log"]
    if log["sha256"]!=run["inputs"]["source"] or sha(root/"plan.json")!=run["inputs"]["plan"]:
        raise ValueError("source or plan fingerprint mismatch")
    if log.get("mirror",{}).get("source",{}).get("sha256")!=run["inputs"].get("mirror"):
        raise ValueError("mirror fingerprint mismatch")
    if not isinstance(spec,dict) or set(spec)-{"fields","columns"} or not isinstance(spec.get("fields"),dict):
        raise ValueError("bindings must provide fields and optionally columns")
    with (root/"records.csv").open("r",encoding="utf-8-sig",newline="") as f:
        reader=csv.DictReader(f)
        names=set(reader.fieldnames)
        allrows=list(reader)
    rows=[r for r in allrows if r["included"]=="1"]
    if len(rows)!=stat["n"] or len(allrows)!=log["n_input"]:
        raise ValueError("row count changed")
    ctx=dict(case_id=case["case_id"],status=run["status"],stat=stat,log=log,
             report="report.md",records="records.csv",code="code/run.py",
             plan="plan.json",statistics="results.json",audit="cohort.json",
             summary="summary.csv",marks="marks.csv",source_hash=log["sha256"])
    for ext in ("png","pdf","svg"):
        if "figure."+ext in run["artifacts"]:ctx[ext]="figure."+ext
    if (root/"solve.py").is_file():ctx["driver"]="solve.py"
    selected=spec.get("columns")
    if selected is not None:
        if not isinstance(selected,dict) or not selected or any(not n.strip() for n in selected) or not set(selected.values())<=names:
            raise ValueError("columns must map nonempty output headers to records.csv headers")
        dest=root/"rows.csv"
        body=[[row[k] for k in selected.values()] for row in rows]
        if write:table(dest,list(selected),body)
        with dest.open("r",encoding="utf-8-sig",newline="") as f:
            if list(csv.reader(f))!=[list(selected)]+body:raise ValueError("rows.csv disagrees with included records")
        ctx["table"]="rows.csv"
    used=[]
    def resolve(v,loc):
        if isinstance(v,dict):
            ops=[k for k in v if k.startswith("$")]
            if not ops:return {k:resolve(x,loc+"."+k) for k,x in v.items()}
            if len(v)!=1:raise ValueError("one operation expected at "+loc)
            op=ops[0]; args=v[op]
            if not isinstance(args,list) or not args or not all(isinstance(a,str) and a in names for a in args):
                raise ValueError("unknown records.csv field at "+loc)
            used.append(loc)
            if op=="$distinct":return len({tuple(r[k] for k in args) for r in rows})
            if op in ("$blank_ids","$flag_ids","$all_blank_ids") and len(args)==2:
                a,key=args
                scope=allrows if op=="$all_blank_ids" else rows
                if op=="$flag_ids":
                    if any(r[a].strip() not in ("0","1") for r in scope):raise ValueError("flag must be 0/1: "+a)
                    return sorted({r[key] for r in scope if r[a].strip()=="1"})
                return sorted({r[key] for r in scope if not r[a].strip()})
            if op=="$blank_count" and len(args)==1:return sum(not r[args[0]].strip() for r in rows)
            if op=="$values" and len(args)==1:return [r[args[0]] for r in rows]
            raise ValueError("unsupported records operation "+loc)
        if isinstance(v,list):return [resolve(x,f"{loc}[{i}]") for i,x in enumerate(v)]
        if isinstance(v,str) and v.startswith("$"):
            used.append(loc)
            return path_value(ctx,v[1:])
        if isinstance(v,str) and v.strip():return v
        raise ValueError("bind numeric values to evidence, or supply verified text at "+loc)
    fields=spec["fields"]
    if "case_id" in fields and fields["case_id"]!="$case_id":
        raise ValueError("case_id is taken from the actual case")
    if "status" in fields and fields["status"]!="$status":
        raise ValueError("use $status for standard complete status")
    result=resolve(dict(fields,case_id="$case_id"),"result")
    return result,used


def publish(root,case_file,bind_file,driver=None):
    from verify_result import check
    case=load(case_file)
    spec=load(bind_file)
    if driver is not None:
        if driver.suffix!=".py" or not driver.is_file():raise ValueError("provide a runnable Python driver")
        compile(driver.read_text(encoding="utf-8-sig"),"solve.py","exec")
        shutil.copyfile(driver,root/"solve.py")
    result,fields=evaluate(root,case,spec,write=True)
    put(root/"result.json",result)
    special={f:sha(root/f) for f in ("solve.py","rows.csv") if (root/f).exists()}
    put(root/"evidence-map.json",dict(schema=1,case_hash=sha(case_file),run_hash=sha(root/"run.json"),
        binding=spec,fields=fields,additional=special))
    return check(case_file,root)


def verify(root,case_file,actual):
    record=load(root/"evidence-map.json")
    if (record["schema"]!=1 or record["case_hash"]!=sha(case_file) or
            record["run_hash"]!=sha(root/"run.json")):
        raise ValueError("case or run changed since delivery")
    for k,h in record["additional"].items():
        if k not in ("rows.csv","solve.py") or sha(root/k)!=h:raise ValueError("changed "+k)
    expected,fields=evaluate(root,load(case_file),record["binding"])
    same(actual,expected)
    if fields!=record["fields"]:raise ValueError("inconsistent binding record")
    return fields
