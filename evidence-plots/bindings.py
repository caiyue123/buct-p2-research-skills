"""Bind changeable results to verified figure records and re-check them from disk."""
from records import read,digest,need,safe
import json

ART=dict(pdf="figure.pdf",png="figure.png",svg="figure.svg",caption="caption.md",table="values.csv",
    marks="marks.csv",labels="labels.csv",check="check.json",records="records.csv",source="source.csv",stats="stats.json",
    gray="gray.png",axes="axes.csv",deutan="deutan.png",protan="protan.png",inspect="inspect.html",calculations="calculations.json",pairs="pairs.csv",omissions="leave_one_out.csv",positions="positions.csv",tiff="figure.tiff")

ART["occupancy"]="occupancy.csv"
ART["cells"]="cells.csv"

def blank(case):
    return dict(case_id=case.get("case_id"),status="complete",figures={},sources=[],limitations=[],
                code="rerun.py",evidence="evidence.json",changes="job.json",uncertainty=[],audit="audit.md",report="report.md",findings={})

def add(base,name,out,s,summary,rows,cap,extrema):
    if summary["rules"].get("constant_group"):
        s={k:v for k,v in s.items() if k not in ("group","group_label","group_unit")}
    paths={a:f"{name}/{b}" for a,b in ART.items() if (out/name/b).is_file()}
    need(set(ART)-paths.keys()<={"tiff","pairs","omissions","positions","occupancy","cells"},"Missing figure artifact")
    need(("cells" in paths)==(summary["kind"]=="matrix"),"Missing or stray matrix ledger")
    need(("occupancy" in paths)==("occupancy" in summary["layout"]),"Missing or stale density counts")
    base["figures"][name]=paths
    base["sources"].append({x:summary[x] for x in ("source","input","sha256","records","states")})
    base["findings"][name]=dict(text=cap.strip(),stats=paths["stats"],calculations=paths["calculations"])
    if summary["limit"]:base["limitations"].append(summary["limit"])
    base["uncertainty"].append(s.get("interval",s.get("error","ci95" if s.get("kind")=="mean" else "descriptive only")))
    from delivery import decorate
    extra=decorate(base,name,s,summary,rows,cap)
    return dict(**paths,**extra,**extrema(rows,s),rows=rows,text=cap,reason=summary["reason"],states=summary["states"],n_input=summary["records"])

def pending(t,prefix="result"):
    """List the literal fields, without guessing which represent scientific claims."""
    paths=[]
    if isinstance(t,(dict,list)):
        for k,v in (t.items() if isinstance(t,dict) else enumerate(t)):
            if prefix=="result" and k in ("case_id","status"):continue
            paths.extend(pending(v,prefix+"."+str(k)))
    elif not isinstance(t,str) or not t.startswith("@") or t.startswith("@@"):paths.append(prefix)
    return paths

def resolve(config,base,ref,pointer,case):
    from delivery import auto
    if "result" not in config:return auto(case,base,ref)
    result=pointer(config["result"],{**ref,"_":base})
    need(isinstance(result,dict),"result needs a mapping")
    result["case_id"]=base["case_id"]
    result["status"]=base["status"]
    return result

def equal_fields(registered,actual,path="result"):
    # An extended entry point may add top-level fields. Never drop or change a bound field.
    need(type(registered)==type(actual),"Bound result type changed at "+path)
    if isinstance(registered,dict):
        if path!="result":need(set(registered)==set(actual),"Bound result keys changed at "+path)
        for k,v in registered.items():
            need(k in actual,"Bound result missing at "+path+"."+k)
            equal_fields(v,actual[k],path+"."+k)
    elif isinstance(registered,list):
        need(len(registered)==len(actual),"Bound result length changed at "+path)
        for i,(v,w) in enumerate(zip(registered,actual)):equal_fields(v,w,path+"."+str(i))
    else:need(registered==actual,"Bound result value changed at "+path)

def recheck(out,src,config,evidence,result):
    # Call after verifying every source, cleaned table, statistics, caption and mark.
    from make import contract,pointer,extrema
    casepath=safe(src,evidence["case"])
    case=read(casepath) if casepath.is_file() else {}
    need(result.get("case_id")==case.get("case_id"),"Result case_id differs from input")
    need(result.get("status") in ("complete","partial"),"Invalid status")
    full=not evidence["errors"] and not any("Review PDF collisions" in t for t in evidence["review"])
    need(result["status"]==("complete" if full else "partial"),"Status disagrees with recorded errors")
    if not full:return {"status":"partial","bound":False}
    need(set(config["figures"])==set(evidence["figures"]),"Different figures from the job")
    base=blank(case)
    from readback import report
    report(out,evidence,base,config,verify=True)
    if "mirrors" in config:
        from mirrors import attach
        required,changed=attach(config,src,base,out,verify=True)
        need(not required,"Source comparison no longer agrees")
    ref={}
    for name,s in config["figures"].items():
        folder=safe(out,name)
        summary=read(folder/"check.json")
        need(summary==evidence["figures"][name],"Figure checks differ from evidence")
        rows=read(folder/"stats.json")
        cap=(folder/"caption.md").read_text("utf8")
        ref[name]=add(base,name,out,s,summary,rows,cap,extrema)
    base["limitations"].extend(evidence["review"])
    for alias,request in config.get("aliases",{}).items():
        need(digest(safe(out,alias))==digest(safe(out,pointer(request,ref))),"Alias differs from the verified figure "+alias)
    from delivery import markdown
    need((out/"report.md").read_text("utf8")==markdown(base),"Reading copy disagrees with current figure records")
    expected=resolve(config,base,ref,pointer,case)
    equal_fields(expected,result)
    notes=contract(out,case,result)
    literals=pending(config.get("result",{}))
    need(literals==evidence.get("literal_result_fields",[]),"Static result fields changed")
    return dict(status="complete",bound=True,keys=list(expected),extra_keys=sorted(set(result)-set(expected)),
                literal_fields=literals,contract_notes=notes)
