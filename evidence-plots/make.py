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
FILES+=("comparisons.py","studies.py","study_checks.py","study_text.py","axes_text.py","palette.py","plan.py","profiles.py","occupancy.py","delivery.py","brief.py")
FILES+=("boxes.py","mirrors.py")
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
ROLES=set("""kind lang input table sheet sep encoding key row_key missing missing_by x y group order labels xlabel ylabel group_label
unit x_unit unit_source group_unit independent error title source design reason limit digits width_mm max_height_mm dpi tiff font match_input
facets pair_rows technical subject stage stages stage_labels before delta_title delta_label log xlog ylog corr left_title right_title summary_panel marginals
section count low high outer_low outer_high interval outer_interval reference features date schedule bins scale
highlight raw italic_labels modes require_separation success failure cutoff compare_counts columns peak_bins case_note reference_column
control blocks arm_labels center leave_one_out other other_low other_high series_labels window panel_titles readout density box""".split())

def validate(s,src=None):
    need(isinstance(s,dict),"Set figure options as an object")
    need("case_id" not in s,"Figure case_id differs from the current manifest or the manifest is missing. Check the intended input. Read case_id from case.json.")
    missing=[k for k in ("input","key","y") if k not in s and not (k=="key" and s.get("row_key")) and not (k=="y" and s.get("kind")=="matrix")]
    if "kind" not in s and any(k in s for k in ("x","corr","x_unit","error","control","bins","features")):missing.append("kind")
    unknown=sorted(set(s)-ROLES)
    message=""
    if unknown:
        import difflib
        hints={k:choices[0] for k in unknown if (choices:=difflib.get_close_matches(k,sorted(ROLES),n=1,cutoff=.72))}
        message="Unrecognized figure options "+str(unknown)+(". Possible spellings "+str(hints) if hints else "")
        if set(unknown)&{"interpretation","insight","finding","caption","summary","conclusion","note","notes"}:
            message+=". Remove proposed claims, captions and statistics. Previews are not full data. The renderer computes results from the complete table. Use design for the sampling unit and limit for an interpretation boundary."
        if set(unknown)&set("caption preview code figure pdf png limitations sources result output".split()):
            message+=". Do not put result paths in a figure. Outputs are generated. For a custom contract use top-level result (guide.md)."
    if missing:
        from brief import input_hint
        message+=(" " if message else "")+"Missing "+", ".join(missing)+input_hint(s,src,missing)+"."
        if "input" in missing:message+=" Set input to a relative file name. Check scan."
        if "key" in missing:message+=" Set key to the unique ID column or list. Only use row_key:true if physical row numbers identify valid records."
        if "kind" in missing:message+=" Set kind to the chart type. The figure name does not select it."
        if "y" in missing:message+=" Set y to the measured column, even if ylabel is given."
    if message:raise ValueError(message)
    k=s.get("kind","dist")
    columns=s.get("columns")
    if isinstance(columns,dict):columns=list(columns.values())
    if k=="relation" and isinstance(columns,list) and "mean" in columns:
        raise ValueError("A relation job reports n and r. For group means, use kind=mean with group, y, unit, error and optional raw:true. Remove x, xlabel and x_unit. Only declare independent:true when justified.")
    if k=="dist" and (s.get("error","none")!="none" or isinstance(columns,list) and "mean" in columns):
        raise ValueError("dist gives medians and quartiles. If the task asks for group means use kind=mean with group, y, unit, error and optional raw:true. Omit x and x_unit. Only use independent:true when justified.")
    if "box" in s:need(k=="dist" and type(s["box"]) is bool,"box:true is for dist")
    from brief import narrative
    narrative(s)
    need(s.get("lang","en") in ("zh","en"),"Use lang en or zh")
    for opts,allowed in [
        ("log",["dist","contrast"]),("modes",["dist"]),("italic_labels",["dist","relation"]),("raw",["mean","rate"]),("require_separation",["mean","dist"]),("reference",["dist","mean","forest"]),
        ("control blocks arm_labels center",["contrast"]),("leave_one_out",["relation"]),
        ("pair_rows stage subject stages technical before stage_labels delta_title delta_label",["pair"]),
        ("low high interval",["forest","profile"]),("outer_low outer_high section count outer_interval reference_column",["forest"]),
        ("other other_low other_high series_labels window",["profile"]),
        ("features",["matrix"]),("corr",["matrix","relation"]),("scale bins peak_bins",["hist"]),
        ("xlog ylog summary_panel marginals left_title right_title",["relation"]),("schedule",["trend","profile"]),("date",["trend"]),("facets",["trend","relation"]),
        ("success failure cutoff compare_counts",["rate"]),("x x_unit xlabel",["relation","trend","sensitivity","profile"]),("highlight",["dist","mean","forest"])
    ]:
        extra=sorted(set(opts.split()).intersection(s))
        need(k in allowed or not extra,f"{k}: incompatible {extra}. Applicable to {allowed}. Recheck the requested plot and remove unused fields.")
    if s.get("italic_labels") and k=="relation":
        need(s.get("leave_one_out") and "group" in s,"Italic relation labels require a group with leave_one_out:true.")
    for opt in ("row_key","facets","raw","compare_counts","peak_bins","reference_column","independent","italic_labels","modes","require_separation","log","xlog","ylog","summary_panel","marginals","date","tiff"):
        if opt in s:need(type(s[opt]) is bool,opt+" requires true or false")
    need(type(s.get("digits",2)) is int and 0<=s.get("digits",2)<=7,"digits must be 0–7")
    need("key" not in s or not s.get("row_key"),"Use key or row_key, not both")
    from comparisons import validate as study_validate
    study_validate(s,k)
    need(s.get("readout","auto") in ("auto","column"),"readout must be auto or column")
    if "readout" in s:need(k=="contrast" or k=="rate" and s.get("raw"),"readout is for contrast or rate with raw:true")
    if "density" in s:
        need(type(s["density"]) is bool and k=="relation","density needs a boolean and kind relation")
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
    need(all(isinstance(v,str) for v in cols.values()) and all(set(cols.values())<=row.keys() for row in d.stats),
         "Bad statistic name. Available "+str(list(d.stats[0]))+". In columns use the statistic 'group' for group codes. To rename a statistic, give {output_name: statistic}.")
    return list(cols),[{k:z[v] for k,v in cols.items()} for z in d.stats]

def build(s,src,out,print_note=None):
    validate(s,src)
    d=Data(s,src)
    s=d.s
    from render import draw
    from legends import legend,reason
    cols,rows=selected_columns(d)
    out.mkdir()
    table(out/"values.csv",rows if rows is not None else d.stats,cols)
    write(out/"stats.json",d.stats)
    table(out/"records.csv",d.rows)
    table(out/"source.csv",d.raw)
    if d.kind=="pair":table(out/"pairs.csv",d.pairs)
    if hasattr(d,"deletions"):
        table(out/"leave_one_out.csv",d.deletions)
    if hasattr(d,"locations"):table(out/"positions.csv",d.locations)
    counts=dict(Counter(r["status"] for r in d.rows))
    checks=proof.independently(d)
    from arithmetic import reconstruct
    calculations=reconstruct(d)
    draw(d,out)
    if d.extra.get("occupancy"):
        import occupancy
        occupancy.reductions(d,d.extra["occupancy"],calculations)
    write(out/"calculations.json",calculations)
    cap=legend(d)
    (out/"caption.md").write_text(cap,encoding="utf8",newline="\n")
    actual=proof.check(out,d.extra)
    actual["reconciled"]=proof.ledger(d,out)
    from inspect_page import build as trace
    actual["calculation_rows"]=len(calculations)
    actual["selectable"]=trace(d,out,cap,calculations)
    issues=[]
    if print_note:issues.append(print_note)
    from brief import design_review
    design_note=design_review(s,d.constant_group)
    if design_note:issues.append(design_note)
    if d.extra.get("density_note"):issues.append(d.extra["density_note"])
    if not actual["pdf"]["checked"]:issues.append(actual["pdf"]["reason"])
    else:
        issues.extend(actual["pdf"]["readback"]["review"])
        if actual["pdf"]["review"]:issues.append("Review PDF collisions "+repr(actual["pdf"]["review"][:3]))
        if actual["pdf"]["matched_vertices"]!=actual["svg"]["vertices"]:issues.append("Review unmatched PDF vertices")
    if d.extra.get("rounding_review"):
        issues.append("Check rounded medians against axis positions, modes and other groups. Adjust digits or units."
                      if d.kind=="dist" else "Rounding may mask a reference comparison. See unrounded bounds, increase digits or change units."
                      if s.get("reference") is not None else "Rounding can hide a difference or suggest a boundary value. Check the table and adjust digits or units.")
    if d.extra.get("overlap"):issues.append("Point overlaps possible. See counts or widen.")
    if "unit" not in s and d.kind not in ("matrix","rate"):issues.append("Unit not specified")
    rules=dict(key=s.get("key","row position"),missing=s.get("missing",["","NA","N/A"]),
               exclusions="Null or listed missing field in required variables. See records.csv for per-row status.",
               duplicates="Keep distinct keys even for identical measurements. Reject repeated keys.",
               fields={c:s[c] for c in ("table","sheet","subject","stage","stages","technical","group","x","y","before","low","high","features","failure","success","cutoff","case_note","peak_bins","reference_column","reference","interval","outer_interval","bins","scale") if c in s},
               method=d.method,independence_asserted=s.get("independent",False))
    rules["fields"].update({a:s[a] for a in ("center","control","blocks","arm_labels","leave_one_out","raw","other","other_low","other_high","series_labels","window","schedule","density","readout","missing_by") if a in s})
    if d.constant_group:rules["constant_group"]=d.constant_group
    if "unit_source" in s:rules["unit_source"]=s["unit_source"]
    if s.get("box"):rules["fields"]["box"]="Linear quartiles. Whiskers extend to the most extreme observations within 1.5 IQR from either hinge. Keep all values."
    from plan import advice
    summary=dict(decisions=advice(d),rules=rules,input=s["input"],sha256=d.hash,source=s.get("source",s["input"]),records=len(d.raw),states=counts,
                 design=s.get("design",""),kind=d.kind,reason=s.get("reason",reason(d)),
                 limit=s.get("limit",""),layout=d.extra,independent_reductions=checks,checks=actual,review=issues)
    write(out/"check.json",summary)
    return summary,d.stats,cap

def extrema(stats,s):
    """Named groups may change order. Bind result fields to displayed cohorts without pooling twice."""
    kind=s.get("kind","dist")
    if kind not in ("dist","mean","rate","relation","contrast"):return {}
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

def contract(out,case,result,planned=None):
    """Check common field maps, named lists and a small subset of JSON Schema."""
    spec=case.get("output_contract",{})
    notes=[]
    types=dict(string=(str,),number=(int,float),integer=(int,),object=(dict,),array=(list,),boolean=(bool,),null=(type(None),))
    def item(defn,value,path):
        t=defn.get("type") if isinstance(defn,dict) else defn
        if t in ("path","file","artifact"):
            need(isinstance(value,str) and (value in planned if planned is not None else value=="evidence.json" or safe(out,value).is_file()),"Missing result file for "+path)
        elif isinstance(t,str) and t in types:
            need(type(value) in types[t],"Wrong type "+path)
        elif isinstance(t,list) and t and all(isinstance(a,str) and a in types for a in t):
            need(any(type(value) in types[a] for a in t),"Wrong type "+path)
        elif t is not None:notes.append("Check semantics of "+path)
        if not isinstance(defn,dict):return
        if planned is not None and value=="[unrendered]":
            notes.append("Check generated text after rendering: "+path)
            return
        if "enum" in defn:
            need(any(type(value)==type(x) and value==x for x in defn["enum"]),"Value outside enumeration "+path)
        if "const" in defn:need(type(value)==type(defn["const"]) and value==defn["const"],"Unexpected constant "+path)
        size={list:"Items",dict:"Properties",str:"Length"}.get(type(value))
        if size:
            for edge in ("min","max"):
                key=edge+size
                if key not in defn:continue
                n=defn[key]
                need(type(n) is int and n>=0,"Invalid "+key+" for "+path)
                need(len(value)>=n if edge=="min" else len(value)<=n,
                     f"{path} has length {len(value)} but {key} is {n}")
        if type(value) in (int,float):
            for bound,check in (("minimum",lambda x:value>=x),("maximum",lambda x:value<=x),
                                ("exclusiveMinimum",lambda x:value>x),("exclusiveMaximum",lambda x:value<x)):
                if bound in defn:
                    n=defn[bound]
                    need(type(n) in (int,float) and check(n),f"Check {bound}={n} for {path}")
        if "items" in defn and isinstance(value,list):
            for j,child in enumerate(value):item(defn["items"],child,path+"."+str(j))
        if value is not None and ("properties" in defn or "required" in defn or defn.get("additionalProperties") is False):
            fields(defn,value,path+".")
    def fields(req,val,prefix=""):
        if isinstance(req,list):
            names=[x if isinstance(x,str) else x.get("name",x.get("key")) if isinstance(x,dict) else None for x in req]
            if not all(names):notes.append("Inspect unnamed items at "+(prefix or "root"))
            req={k:x if isinstance(x,dict) else None for k,x in zip(names,req) if k}
        if not isinstance(req,dict):
            notes.append("Inspect contract at "+(prefix or "root"))
            return
        schema=isinstance(req.get("properties"),dict) or req.get("additionalProperties") is False or isinstance(req.get("required"),list) and all(isinstance(k,str) for k in req["required"])
        props=req.get("properties",{}) if schema else req
        required=req.get("required",[] if req.get("type")=="object" else list(props)) if schema else list(props)
        need(isinstance(val,dict),"Expected an object at "+(prefix or "root"))
        for k in required:need(k in val,"Missing output_contract field "+prefix+str(k))
        if schema and req.get("additionalProperties") is False:need(set(val)<=set(props),"Unexpected fields at "+prefix+repr(sorted(set(val)-set(props))))
        for k,defn in props.items():
            if k in val:item(defn,val[k],prefix+k)
    if isinstance(spec,dict) and (isinstance(spec.get("properties"),dict) or
            spec.get("type")=="object" and all(k in ("type","required","additionalProperties","minProperties","maxProperties","title","description","$schema") for k in spec)):
        item(spec,result,"result")
    else:fields(spec,result)
    return notes

def versions():
    data={"python":platform.python_version()}
    for lib in ("numpy","scipy","matplotlib","Pillow","PyMuPDF","openpyxl"):
        try:data[lib]=metadata.version(lib)
        except metadata.PackageNotFoundError:continue
    return data

def settings(job,src):
    from decimal import Decimal
    from records import parse_json
    full_text=job.read_text("utf-8-sig")
    from brief import normalize
    changes=[]
    config=normalize(parse_json(full_text),changes)
    exact=normalize(json.loads(full_text,parse_float=Decimal))
    extra=set(config)-{"figures","case","result","aliases","mirrors"}
    need(not extra,"Unexpected top-level keys "+repr(sorted(extra))+". Use one flat figure with kind, input, key and y or a figures mapping. Generated file paths go in result, never beside figures.")
    need(isinstance(config.get("figures"),dict) and config["figures"],"Supply a figures object")
    need(isinstance(config.get("aliases",{}),dict),"aliases maps destination filenames to @figure.artifact references")
    casefile=config.get("case","case.json")
    casepath=safe(src,casefile)
    case=read(casepath) if casepath.exists() or "case" in config else {}
    if casepath.exists():need(isinstance(case,dict) and "case_id" in case,"case_id missing from supplied case")
    from brief import resolve_declared
    changes.extend(resolve_declared(config,exact,case,src))
    if changes:
        # Keep exact thresholds. Never turn a rejected decimal into a different, accepted one.
        portable=json.dumps(config,ensure_ascii=False,allow_nan=False,indent=2)+"\n"
        need(json.loads(portable,parse_float=Decimal)==exact,"Automatic fields would change a precise decimal. Specify every key and source explicitly.")
        full_text=portable
    return full_text,config,exact,casepath,case,changes

def options(name,s,case,exact,src=None):
    need(re.fullmatch(r"[\w-]+",name) and name!="_" and name.lower()!="engine","Use letters, numbers, underscores or hyphens for figure IDs")
    from strata import case_info,exact_options
    exact_options(exact["figures"][name],s)
    if src is not None and isinstance(s.get("input"),str) and not safe(src,s["input"]).is_file():
        hint={k:case[k] for k in ("input","table","sheet") if isinstance(case.get(k),str) and len(case[k])<=240}
        note=" The manifest lists "+json.dumps(hint,ensure_ascii=False)+"." if "input" in hint else ""
        raise ValueError("No input file "+repr(s["input"])+"."+note+" Run scan on the input directory and copy read_as for the requested table. Use relative paths.")
    from brief import check_units
    check_units(s,case)
    return case_info(s,case)

def run(job,src,out):
    src=src.resolve()
    out=out.resolve()
    need(src.is_dir() and src!=out,"Specify source directory and separate output")
    full_text,config,exact,casepath,case,changes=settings(job,src)
    casefile=config.get("case","case.json")
    need(not out.exists() or (out.is_dir() and not any(out.iterdir())),"Choose a fresh output directory. Existing files protected")
    out.mkdir(parents=True,exist_ok=True)
    # A rejected long decimal must not turn into a different accepted threshold on replay.
    (out/"job.json").write_text(full_text,encoding="utf8",newline="\n")
    if changes:
        shutil.copyfile(job,out/"requested-job.json")
        for note in changes:print(note,flush=True)
    engine=out/"engine"
    engine.mkdir()
    for file in FILES:shutil.copyfile(BUNDLE/file,engine/file)
    (out/"rerun.py").write_text(REPLAY,encoding="utf8",newline="\n")
    import bindings
    base=bindings.blank(case)
    info=dict(case=casefile,case_sha256=digest(casepath) if casepath.is_file() else None,environment=versions(),figures={},errors={},review=[])
    info["resolved_options"]=changes
    info["literal_result_fields"]=bindings.pending(config.get("result",{}))
    if info["literal_result_fields"]:print("Review literal result fields on data changes",info["literal_result_fields"],flush=True)
    ref={}
    def checkpoint(status):
        base["status"]=status
        write(out/"result.json",base)
        write(out/"evidence.json",info)
    checkpoint("partial")
    if "mirrors" in config:
        try:
            from mirrors import attach
            required,changed=attach(config,src,base,out)
            if changed:info["review"].append("Differences in compared exports "+str(changed)+". See reconciliation.md.")
            if required:info["errors"]["source_comparison"]="Required agreement failed in comparisons "+str(required)
        except Exception as e:info["errors"]["source_comparison"]=str(e)
        checkpoint("partial")
    for name,s in config["figures"].items():
        try:
            s=options(name,s,case,exact,src)
            from brief import page_width
            s,print_note=page_width(s,case,len(config["figures"])==1)
            summary,stats,cap=build(s,src,out/name,print_note)
            info["figures"][name]=summary
            ref[name]=bindings.add(base,name,out,s,summary,stats,cap,extrema)
            paths=base["figures"][name]
            for warning in summary["review"]:info["review"].append(name+": "+warning)
            print(name,paths["pdf"],summary["states"],summary["review"],flush=True)
        except Exception as e:
            info["errors"][name]=f"{type(e).__name__}: {e}"
            print(name,info["errors"][name],file=sys.stderr,flush=True)
        checkpoint("partial")
        import gc
        gc.collect()
    for alias,request in config.get("aliases",{}).items():
        try:
            original=safe(out,pointer(request,ref))
            target=safe(out,alias)
            need(target.suffix==original.suffix and not target.exists() and target.parts[len(out.parts)] not in ("engine","audit.md","report.md"),"Alias must be new, same format and outside engine")
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(original,target)
        except Exception as e:info["errors"]["alias:"+alias]=str(e)
    if info["errors"]:base["limitations"].extend(f"{k}: {v}" for k,v in info["errors"].items())
    if info["review"]:base["limitations"].extend(info["review"])
    base["status"]="partial" if info["errors"] or any("Review PDF collisions" in t for t in info["review"]) else "complete"
    from readback import report
    report(out,info,base,config)
    from delivery import markdown
    def reading():
        (out/"report.md").write_text(markdown(base),encoding="utf8",newline="\n")
    reading()
    result=dict(base)
    try:
        result=bindings.resolve(config,base,ref,pointer,case)
        info["contract_notes"]=contract(out,case,result)
    except Exception as e:
        info["errors"]["contract"]=f"{type(e).__name__}: {e}"
        base["status"]="partial"
        base["limitations"].append(info["errors"]["contract"])
        result=dict(base,contract_error=info["errors"]["contract"])
        reading()
        report(out,info,base,config)
    write(out/"result.json",result)
    info["hashes"]={p.relative_to(out).as_posix():digest(p) for p in sorted(out.rglob("*")) if p.is_file() and p!=out/"evidence.json"}
    write(out/"evidence.json",info)
    if set(info["errors"])-{"contract","source_comparison"}:
        print("Repair figure inputs/options first. File references can only be created after rendering. Do not add filenames to a figure spec.")
    print(json.dumps({"status":result["status"],"errors":info["errors"],"review":info["review"]},ensure_ascii=False))
    return 0 if result["status"]=="complete" else 2

def render_job(job,input_dir,output_dir):
    """Render from a plain mapping or literal JSON in a short standalone Python program.

    Return the CLI status and leave the same self-contained replay directory.
    Preflight errors raise. A partial delivery is retained with status 2.
    """
    import tempfile
    from records import parse_json
    need(isinstance(job,(dict,str)),"render_job needs a plain dict or literal JSON. For a file use make.py JOB.json INPUT_DIR NEW_DIR.")
    text=job if isinstance(job,str) else json.dumps(job,ensure_ascii=False,allow_nan=False)
    obj=parse_json(text)
    need(isinstance(obj,dict) and (isinstance(job,str) or obj==job),"Use JSON-compatible values, string keys and lists in render_job")
    with tempfile.TemporaryDirectory(prefix="evidence-plots-") as folder:
        spec=Path(folder)/"job.json"
        spec.write_text(text+"\n",encoding="utf8",newline="\n")
        return run(spec,Path(input_dir),Path(output_dir))

def main(argv):
    if len(argv)==2 and argv[0]=="scan":
        from brief import scan
        return scan(argv[1])
    elif len(argv)==3 and argv[0]=="compare":
        from brief import compare
        return compare(argv[1],argv[2])
    elif len(argv)==2 and argv[0]=="inspect":
        p=Path(argv[1])
        print(json.dumps(source(p,{},True),ensure_ascii=False,indent=2,default=str))
    elif len(argv) in (2,3) and argv[0]=="check":
        obj=proof.verify(Path(argv[1]),Path(argv[2]) if len(argv)==3 else None)
        print(json.dumps(obj,ensure_ascii=False))
        return 2 if obj["errors"] or obj["status"]!="complete" else 0
    elif len(argv)==3 and argv[0]=="plan":
        from plan import check
        return check(Path(argv[1]),Path(argv[2]))
    elif len(argv)==2 and argv[0]=="pdf":
        print(proof.pdf(Path(argv[1])))
    elif len(argv)==3:return run(*(Path(x) for x in argv))
    else:raise ValueError("make.py JOB.json INPUT_DIR NEW_DIR | scan INPUT_DIR | inspect TABLE | compare PAIR.json INPUT_DIR | plan JOB.json INPUT_DIR | check OUTPUT [INPUT_DIR] | pdf FILE.pdf")

if __name__=="__main__":
    try:sys.exit(main(sys.argv[1:]))
    except Exception as e:print(f"{type(e).__name__}: {e}",file=sys.stderr);sys.exit(2)
