"""Offline entry point. Run from any cwd, writing only into a fresh destination."""
import os
os.environ["OPENBLAS_NUM_THREADS"]="1"
os.environ["OMP_NUM_THREADS"]="1"
import sys,shutil,json,re,platform,math,importlib.metadata as metadata
sys.dont_write_bytecode=True
from pathlib import Path
from collections import Counter
from records import Data,read,write,digest,need,table,safe,source
import proof

FILES=("make.py","records.py","groups.py","panels.py","press.py","render.py","proof.py","legends.py","language.py","inspect_page.py","readback.py","ink.py","sensitivity.py","paired_rows.py","arithmetic.py","bindings.py","facets.py","strata.py","histpeaks.py","reference.py")
BUNDLE=Path(__file__).resolve().parent
REPLAY='''"""Portable rebuild. Usage: python -B rerun.py INPUT FRESH_OUTPUT"""
import sys
from pathlib import Path
sys.dont_write_bytecode=True
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here/"engine"))
from make import run
if __name__=="__main__":
    if len(sys.argv)!=3: raise SystemExit("rerun.py INPUT FRESH_OUTPUT")
    sys.exit(run(here/"job.json",Path(sys.argv[1]),Path(sys.argv[2])))
'''
ROLES=set("""kind lang input table sheet sep encoding key row_key missing x y group order labels xlabel ylabel group_label
unit x_unit group_unit independent error title source design reason limit digits width_mm max_height_mm dpi tiff font
facets pair_rows technical subject stage stages stage_labels before delta_title delta_label log xlog ylog corr left_title right_title summary_panel marginals
section count low high outer_low outer_high interval outer_interval reference features date schedule bins scale
highlight raw italic_labels modes require_separation success failure cutoff compare_counts columns peak_bins case_note reference_column""".split())

def validate(s):
    need(isinstance(s,dict),"Set figure options as an object")
    need(not set(s)-ROLES,"Unrecognized figure options "+str(set(s)-ROLES))
    k=s.get("kind","dist")
    need(s.get("lang","en") in ("zh","en"),"Use lang en or zh")
    for opts,allowed in [
        ("log modes italic_labels",["dist"]),("raw",["mean"]),("require_separation",["mean","dist"]),("reference",["dist","mean","forest"]),
        ("pair_rows stage subject stages technical before stage_labels delta_title delta_label",["pair"]),
        ("low high outer_low outer_high section count interval outer_interval reference_column",["forest"]),
        ("features",["matrix"]),("corr",["matrix","relation"]),("scale bins peak_bins",["hist"]),
        ("xlog ylog summary_panel marginals left_title right_title",["relation"]),("schedule date",["trend"]),("facets",["trend","relation"]),
        ("success failure cutoff compare_counts",["rate"]),("x x_unit xlabel",["relation","trend","sensitivity"]),("highlight",["dist","mean","forest"])
    ]:
        need(k in allowed or not set(opts.split()).intersection(s),f"{k}: incompatible field in {opts}")
    for opt in ("row_key","facets","raw","compare_counts","peak_bins","reference_column","independent","italic_labels","modes","require_separation","log","xlog","ylog","summary_panel","marginals","date","tiff"):
        if opt in s:need(type(s[opt]) is bool,opt+" requires true or false")
    need(type(s.get("digits",2)) is int and 0<=s.get("digits",2)<=7,"digits must be 0–7")
    need("key" not in s or not s.get("row_key"),"Use key or row_key, not both")
    if k=="mean" and "require_separation" in s:need(s.get("raw"),"require_separation for mean needs raw:true")
    if s.get("marginals"):
        need(not s.get("facets"),"Choose facets or marginals, not both")
        need("group" in s and s.get("summary_panel",True) and not any(s.get(q) for q in ("xlog","ylog")),
             "Marginals need grouped observations and two linear axes with summary_panel")
    if k=="pair":
        for field in ("stages","stage_labels"):
            if field in s:
                codes=s[field]
                need(isinstance(codes,list) and len(codes)==len(set(map(str,codes)))==2 and
                     all(t is not None and str(t).strip() for t in codes),"Use two distinct values in "+field)
        if "pair_rows" in s:need(s["pair_rows"] in ("index","key"),"pair_rows requires index or key")
        if "before" in s:need(not set(s)&{"technical","stage","subject","stages"},"Choose long or wide pairing")
        else:need("stages" in s and s.get("technical","mean")=="mean","Supply stages and check technical replicates")
    for label in ["labels"]:
        if label in s:need(isinstance(s[label],dict),label+" requires a mapping")
    for a in ["missing","order","highlight","stages","stage_labels","features","schedule"]:
        if a in s:need(isinstance(s[a],list),a+" requires an array")
    if s.get("reference_column"):
        need(type(s.get("reference")) in (int,float) and math.isfinite(s["reference"]),
             "reference_column needs an explicit finite numeric reference")
        from records import short
        need(float(short(s["reference"]))==s["reference"],"Rescale units so the exact reference fits the header")
        if "outer_low" in s:need(s.get("outer_interval")!=s.get("interval"),"Use distinct interval names")
    if s.get("peak_bins"):
        need(s.get("scale","percent") in ("percent","count"),"Peak bins require counts or within-group percentages")
        need(isinstance(s.get("bins"),list) and 2<=len(s["bins"])<=25 and
             all(type(b) in (float,int) and math.isfinite(b) for b in s["bins"]),
             "For peak_bins supply 2–25 numeric edges, including the rightmost boundary")

def selected_columns(d):
    cols=d.s.get("columns")
    if cols is None:return None,None
    if isinstance(cols,list):
        need(len(cols)==len(set(cols)),"Duplicate column names")
        cols={c:c for c in cols}
    need(isinstance(cols,dict) and cols and all(isinstance(k,str) and k for k in cols),"columns is a list or {output_name: statistic}")
    need(all(set(cols.values())<=row.keys() for row in d.stats),"Bad statistic name. Available "+str(list(d.stats[0])))
    return list(cols),[{k:z[v] for k,v in cols.items()} for z in d.stats]

def build(s,src,out):
    validate(s)
    d=Data(s,src)
    from render import draw
    from legends import legend,reason
    cols,rows=selected_columns(d)
    out.mkdir()
    table(out/"values.csv",rows if rows is not None else d.stats,cols)
    write(out/"stats.json",d.stats)
    table(out/"records.csv",d.rows)
    table(out/"source.csv",d.raw)
    if d.kind=="pair":table(out/"pairs.csv",d.pairs)
    if d.kind=="sensitivity":table(out/"leave_one_out.csv",d.deletions)
    counts=dict(Counter(r["status"] for r in d.rows))
    checks=proof.independently(d)
    from arithmetic import reconstruct
    calculations=reconstruct(d)
    write(out/"calculations.json",calculations)
    draw(d,out)
    cap=legend(d)
    (out/"caption.md").write_text(cap,encoding="utf8",newline="\n")
    actual=proof.check(out,d.extra)
    actual["reconciled"]=proof.ledger(d,out)
    from inspect_page import build as trace
    actual["calculation_rows"]=len(calculations)
    actual["selectable"]=trace(d,out,cap,calculations)
    issues=[]
    if not actual["pdf"]["checked"]:issues.append(actual["pdf"]["reason"])
    else:
        issues.extend(actual["pdf"]["readback"]["review"])
        if actual["pdf"]["review"]:issues.append("Review PDF collisions "+repr(actual["pdf"]["review"][:3]))
        if actual["pdf"]["matched_vertices"]!=actual["svg"]["vertices"]:issues.append("Review unmatched PDF vertices")
    if d.extra.get("rounding_review"):
        issues.append("Check rounded medians against axis positions, modes and other groups. Adjust digits or units."
                      if d.kind=="dist" else "Rounding may mask a reference comparison. See unrounded bounds, increase digits or change units."
                      if s.get("reference_column") else "Rounded readouts coincide. Increase digits or choose a more suitable reporting unit.")
    if d.extra.get("overlap"):issues.append("Point overlaps possible. See counts or widen.")
    if "unit" not in s and d.kind not in ("matrix","rate"):issues.append("Unit not specified")
    rules=dict(key=s.get("key","row position"),missing=s.get("missing",["","NA","N/A"]),
               exclusions="Null or listed missing field in required variables. See records.csv for per-row status.",
               duplicates="Keep distinct keys even for identical measurements. Reject repeated keys.",
               fields={c:s[c] for c in ("table","sheet","subject","stage","stages","technical","group","x","y","before","low","high","features","failure","success","cutoff","case_note","peak_bins","reference_column","reference","interval","outer_interval","bins","scale") if c in s},
               method=d.method,independence_asserted=s.get("independent",False))
    summary=dict(rules=rules,input=s["input"],sha256=d.hash,source=s.get("source",s["input"]),records=len(d.raw),states=counts,
                 design=s.get("design",""),kind=d.kind,reason=s.get("reason",reason(d)),
                 limit=s.get("limit",""),layout=d.extra,independent_reductions=checks,checks=actual,review=issues)
    write(out/"check.json",summary)
    return summary,d.stats,cap

def extrema(stats,s):
    """Named groups may change order. Bind result fields to displayed cohorts without pooling twice."""
    kind=s.get("kind","dist")
    if kind not in ("dist","mean","rate","relation"):return {}
    rows=stats[1:] if kind=="relation" and "group" in s else stats
    flags={"max":{},"min":{},"leaders":{},"lowest":{},"winner":{},"sum":{}}
    for field in rows[0]:
        entries=[(r["group"],r[field]) for r in rows if type(r[field]) in (int,float)
                 and (r["n"] or field in ("n","missing","total"))]
        if not entries:continue
        high=max(v for _,v in entries)
        low=min(v for _,v in entries)
        flags["min"][field]=low
        flags["max"][field]=high
        flags["leaders"][field]=[g for g,v in entries if v==high]
        flags["lowest"][field]=[g for g,v in entries if v==low]
        if len(flags["leaders"][field])==1:flags["winner"][field]=flags["leaders"][field][0]
        if field in ("n","hits","total"):flags["sum"][field]=sum(r[field] for r in rows)
    return flags

def pointer(t,env):
    if isinstance(t,list):return [pointer(y,env) for y in t]
    if isinstance(t,dict):return {k:pointer(y,env) for k,y in t.items()}
    if not isinstance(t,str) or not t.startswith("@"):return t
    if t.startswith("@@"):return t[1:]
    parts=t[1:].split(".")
    cur=env
    try:
        selected=re.fullmatch(r'@([\w-]+)\.pick\[(.*)\](?:\.(.*))?',t)
        if selected:
            name,raw,field=selected.groups()
            original=json.loads(raw)
            need(isinstance(original,str),"Group needs a JSON string")
            matches=[r for r in env[name]["rows"] if r.get("group")==original]
            need(len(matches)==1,"Pick requires one row per group")
            cur=matches[0]
            parts=field.split(".") if field else []
        for part in parts:
            if isinstance(cur,list):cur=cur[int(part)]
            else:
                need(isinstance(cur,dict),"Invalid reference "+t)
                cur=cur[part]
    except (KeyError,IndexError,TypeError,ValueError):
        raise ValueError("Unknown or ambiguous reference "+t+(". Use leaders for ties" if ".winner." in t else "")) from None
    return cur

def contract(out,case,result):
    """Check common field maps, named lists and a small subset of JSON Schema."""
    spec=case.get("output_contract",{})
    notes=[]
    types=dict(string=(str,),number=(int,float),integer=(int,),object=(dict,),array=(list,),boolean=(bool,),null=(type(None),))
    def item(defn,value,path):
        t=defn.get("type") if isinstance(defn,dict) else defn
        if t in ("path","file","artifact"):
            need(isinstance(value,str) and (value=="evidence.json" or safe(out,value).is_file()),"Missing result file for "+path)
        elif isinstance(t,str) and t in types:
            need(type(value) in types[t],"Wrong type "+path)
        elif isinstance(t,list) and t and all(isinstance(a,str) and a in types for a in t):
            need(any(type(value) in types[a] for a in t),"Wrong type "+path)
        elif t is not None:notes.append("Check semantics of "+path)
        if not isinstance(defn,dict):return
        if "enum" in defn:
            need(any(type(value)==type(x) and value==x for x in defn["enum"]),"Value outside enumeration "+path)
        if "const" in defn:need(type(value)==type(defn["const"]) and value==defn["const"],"Unexpected constant "+path)
        if "items" in defn and isinstance(value,list):
            for j,child in enumerate(value):item(defn["items"],child,path+"."+str(j))
        if "properties" in defn and value is not None:fields(defn,value,path+".")
    def fields(req,val,prefix=""):
        if isinstance(req,list):
            names=[x if isinstance(x,str) else x.get("name",x.get("key")) if isinstance(x,dict) else None for x in req]
            if not all(names):notes.append("Inspect unnamed items at "+(prefix or "root"))
            req={k:x if isinstance(x,dict) else None for k,x in zip(names,req) if k}
        if not isinstance(req,dict):
            notes.append("Inspect contract at "+(prefix or "root"))
            return
        schema=isinstance(req.get("properties"),dict) or isinstance(req.get("required"),list) and all(isinstance(k,str) for k in req["required"])
        props=req.get("properties",{}) if schema else req
        required=req.get("required",[] if req.get("type")=="object" else list(props)) if schema else list(props)
        need(isinstance(val,dict),"Expected an object at "+(prefix or "root"))
        for k in required:need(k in val,"Missing output_contract field "+prefix+str(k))
        if schema and req.get("additionalProperties") is False:need(set(val)<=set(props),"Unexpected fields at "+prefix+repr(sorted(set(val)-set(props))))
        for k,defn in props.items():
            if k in val:item(defn,val[k],prefix+k)
    fields(spec,result)
    return notes

def versions():
    data={"python":platform.python_version()}
    for lib in ("numpy","scipy","matplotlib","Pillow","PyMuPDF","openpyxl"):
        try:data[lib]=metadata.version(lib)
        except metadata.PackageNotFoundError:continue
    return data

def run(job,src,out):
    src=src.resolve()
    out=out.resolve()
    need(src.is_dir() and src!=out,"Specify source directory and separate output")
    from decimal import Decimal
    from records import parse_json
    full_text=job.read_text("utf-8-sig")
    config=parse_json(full_text)
    exact=json.loads(full_text,parse_float=Decimal)
    need(not set(config)-{"figures","case","result","aliases"},"Unknown top option")
    need(isinstance(config.get("figures"),dict) and config["figures"],"Supply a figures object")
    need(not out.exists() or (out.is_dir() and not any(out.iterdir())),"Choose a fresh output directory. Existing files protected")
    casefile=config.get("case","case.json")
    casepath=safe(src,casefile)
    case=read(casepath) if casepath.exists() or "case" in config else {}
    if casepath.exists():need(isinstance(case,dict) and "case_id" in case,"case_id missing from supplied case")
    out.mkdir(parents=True,exist_ok=True)
    # A rejected long decimal must not turn into a different accepted threshold on replay.
    (out/"job.json").write_text(full_text,encoding="utf8",newline="\n")
    engine=out/"engine"
    engine.mkdir()
    for file in FILES:shutil.copyfile(BUNDLE/file,engine/file)
    (out/"rerun.py").write_text(REPLAY,encoding="utf8",newline="\n")
    import bindings
    base=bindings.blank(case)
    info=dict(case=casefile,case_sha256=digest(casepath) if casepath.is_file() else None,environment=versions(),figures={},errors={},review=[])
    info["literal_result_fields"]=bindings.pending(config.get("result",{}))
    if info["literal_result_fields"]:print("Review literal result fields on data changes",info["literal_result_fields"],flush=True)
    ref={}
    def checkpoint(status):
        base["status"]=status
        write(out/"result.json",base)
        write(out/"evidence.json",info)
    checkpoint("partial")
    for name,s in config["figures"].items():
        try:
            need(re.fullmatch(r"[\w-]+",name) and name!="_" and name.lower()!="engine","Use letters, numbers, underscores or hyphens for figure IDs")
            from strata import case_info,exact_options
            exact_options(exact["figures"][name],s)
            s=case_info(s,case)
            summary,stats,cap=build(s,src,out/name)
            info["figures"][name]=summary
            ref[name]=bindings.add(base,name,out,s,summary,stats,cap,extrema)
            paths=base["figures"][name]
            for warning in summary["review"]:info["review"].append(name+": "+warning)
            print(name,paths["pdf"],summary["states"],summary["review"],flush=True)
        except Exception as e:
            info["errors"][name]=f"{type(e).__name__}: {e}"
            print(name,info["errors"][name],file=sys.stderr,flush=True)
        checkpoint("partial")
    for alias,request in config.get("aliases",{}).items():
        try:
            original=safe(out,pointer(request,ref))
            target=safe(out,alias)
            need(target.suffix==original.suffix and not target.exists() and target.parts[len(out.parts)]!="engine","Alias must be new, same format and outside engine")
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(original,target)
        except Exception as e:info["errors"]["alias:"+alias]=str(e)
    if info["errors"]:base["limitations"].extend(f"{k}: {v}" for k,v in info["errors"].items())
    if info["review"]:base["limitations"].extend(info["review"])
    base["status"]="partial" if info["errors"] or any("Review PDF collisions" in t for t in info["review"]) else "complete"
    from readback import report
    report(out,info,base,config)
    result=dict(base)
    try:
        result=bindings.resolve(config,base,ref,pointer)
        info["contract_notes"]=contract(out,case,result)
    except Exception as e:
        info["errors"]["contract"]=f"{type(e).__name__}: {e}"
        result=dict(base,status="partial",contract_error=info["errors"]["contract"])
        report(out,info,base,config)
    write(out/"result.json",result)
    info["hashes"]={p.relative_to(out).as_posix():digest(p) for p in sorted(out.rglob("*")) if p.is_file() and p!=out/"evidence.json"}
    write(out/"evidence.json",info)
    print(json.dumps({"status":result["status"],"errors":info["errors"],"review":info["review"]},ensure_ascii=False))
    return 0 if result["status"]=="complete" else 2

def main(argv):
    if len(argv)==2 and argv[0]=="inspect":
        p=Path(argv[1])
        print(json.dumps(source(p,{},True),ensure_ascii=False,indent=2,default=str))
    elif len(argv) in (2,3) and argv[0]=="check":
        obj=proof.verify(Path(argv[1]),Path(argv[2]) if len(argv)==3 else None)
        print(json.dumps(obj,ensure_ascii=False))
        return 2 if obj["errors"] or obj["status"]!="complete" else 0
    elif len(argv)==2 and argv[0]=="pdf":
        print(proof.pdf(Path(argv[1])))
    elif len(argv)==3:return run(*(Path(x) for x in argv))
    else:raise ValueError("make.py JOB.json INPUT_DIR NEW_DIR | inspect TABLE | check OUTPUT [INPUT_DIR] | pdf FILE.pdf")

if __name__=="__main__":
    try:sys.exit(main(sys.argv[1:]))
    except Exception as e:print(f"{type(e).__name__}: {e}",file=sys.stderr);sys.exit(2)
