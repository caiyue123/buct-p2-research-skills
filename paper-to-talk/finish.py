"""Read-only diagnosis or a guarded handoff of one reviewed PPTX and its actual export."""
import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path
from collections import defaultdict
from deck import sha, save, ensure
from verify_result import load, check
import anchors
import proof


def inspect(plan_file, run):
    plan=load(plan_file)
    result=proof.inspect(plan,run,plan_file.parent,write=False,allow_missing=True)
    checks=result["compliance_checks"]
    finding=anchors.check(plan_file, run/"presentation.pptx")
    audit=load(run/"audit.json")
    checks.update(template_sha256=audit["template_sha256"],template=plan["template"],audience=plan["audience"])
    checks["number_review"]=[dict(slide=t["slide"],object=t["object"],token=t["token"])
                             for t in finding["unresolved"]]
    drawn={(r[0],str(r[1]),r[2]) for r in result["exceptions"] if len(r)>=3}
    for c in finding["conflicts"]:
        key=(c["slide"],str(c["object"]),c["test"])
        if key not in drawn:
            result["exceptions"].append([*key,c])
            drawn.add(key)
    return result


def summary(result):
    # Collapse repeated number occurrences, retain the actual locations in the full report.
    pages=defaultdict(lambda:defaultdict(set))
    for category in ("exceptions","review"):
        for row in result[category]:
            if len(row)>=3 and type(row[0]) is int:
                pages[row[0]][category].add(str(row[1])+" / "+str(row[2])[:80])
            else:
                pages[0][category].add(str(row)[:180])
    science=result["scientific_review"]
    cc=result["compliance_checks"]
    for t in cc["number_review"]:
        pages[t["slide"]]["numbers"].add(t["token"])
    return dict(case_id=result["case_id"],slides=cc["pages"],export_pair_verified=cc["export_pair_verified"],
                checks=science.get("checks",{}),per_slide={n:{k:sorted(s) for k,s in pages[n].items()} for n in sorted(pages)},
                review_template=dict(pptx_sha256=cc["pptx_sha256"],pdf_sha256=cc["pdf_sha256"],
                    visual=False,science=False,notes=False,disposition="",uncertainties=[]))


def fields(spec):
    if isinstance(spec,list):
        return {x.get("name",x.get("key")):x for x in spec if isinstance(x,dict)}
    return spec.get("properties",spec) if isinstance(spec,dict) else {}


def project(data,spec):
    """Respect closed JSON schemas, including nested per-slide maps."""
    if not isinstance(spec,dict):return data
    if isinstance(data,list):
        return [project(x,spec.get("items")) for x in data]
    if isinstance(data,dict) and "properties" in spec:
        f=fields(spec)
        return {k:project(v,f.get(k)) for k,v in data.items()
                if spec.get("additionalProperties") is not False or k in f}
    return data


def status_for(rule,done):
    labels=("complete","completed","success","ok","locally_reviewed") if done else ("partial","incomplete")
    if isinstance(rule,dict):
        choices=[rule["const"]] if "const" in rule else rule.get("enum",labels)
        return next((x for x in choices if isinstance(x,str) and x.lower() in labels),labels[0])
    return labels[0]


def prepare(result,spec,review,extra):
    checks=result["compliance_checks"]
    for name in ("pptx_sha256","pdf_sha256"):
        ensure(name not in review or review[name]==checks[name],"review belongs to different files")
    reasons=[]
    for name in ("visual","science","notes"):
        if review.get(name) is not True:reasons.append("pending "+name+" review")
    text=review.get("disposition","")
    if not isinstance(text,str) or not text.strip():reasons.append("record review disposition")
    if not isinstance(review.get("uncertainties"),list):reasons.append("record uncertainties as an array")
    if checks.get("renderer") in ("",None,"unverified"):reasons.append("missing renderer")
    reasons.extend(review.get("blockers",[]))
    result["exceptions"].extend([[s] for s in reasons])
    checks["manual_visual_review"]="reviewed" if review.get("visual") is True else "pending"
    checks["review_record"]=review
    checks["uncertainties"]=review.get("uncertainties",[])
    done=not result["exceptions"] and checks["export_pair_verified"]
    f=fields(spec)
    result["status"]=status_for(f.get("status"),done)
    for key in ("editable_source","export_artifact"):
        if key in result:
            rule=f.get(key,{})
            if isinstance(rule,dict):result[key]=rule.get("const",rule.get("value",result[key]))
    if "uncertainties" in f:result["uncertainties"]=checks["uncertainties"]
    ensure(not set(extra).intersection(set(result)|{"export_artifact"}),"extra cannot replace generated fields")
    for key,val in extra.items():
        if isinstance(val,dict) and set(val)=={"$field"}:
            val=result[val["$field"]]
        result[key]=val
    delivered=project(result,spec)
    if not done:
        ensure("status" in delivered and any(k in delivered for k in ("exceptions","compliance_checks","limitations")),
               "cannot represent partial result safely under this contract")
    return delivered,done


def safe(name,suffix):
    ensure(isinstance(name,str) and name and not any(c in name for c in (":","\\","\x00")),
           "use a relative output path with forward slashes")
    p=Path(name)
    ensure(not p.anchor and ".." not in p.parts and p.suffix.lower()==suffix,"unsafe or invalid artifact path")
    return p


def deliver(plan,run,case_file,out,review=None,extra=None):
    case=load(case_file)
    ensure(load(plan)["case_id"]==case["case_id"],"plan/case mismatch")
    result=inspect(plan,run)
    delivered,done=prepare(result,case["output_contract"],review or {},extra or {})
    ensure(not out.is_symlink() and run.resolve()!=out.resolve(),"use a distinct output folder")
    out.mkdir(parents=True,exist_ok=True)
    files=[]
    for key,src,ext in (("editable_source","presentation.pptx","pptx"),("export_artifact","presentation.pdf","pdf")):
        if key in result:
            files.append((src,safe(result[key],"."+ext),result["compliance_checks"][ext+"_sha256"]))
    with tempfile.TemporaryDirectory(prefix=".finish-",dir=out) as tmp:
        stage=Path(tmp)
        for src,p,h in files:
            ensure((out/p).resolve().is_relative_to(out.resolve()),"artifact outside output folder")
            (stage/p).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(run/src,stage/p)
            ensure(sha(stage/p)==h,"files changed while staging")
        save(stage/"result.json",delivered)
        verification=check(case_file,stage)
        # Install result last. Roll back on a failed replacement, even on a read-only parent.
        paths=[p for _,p,_ in files]+[Path("result.json")]
        targets=[p for p in paths if (out/p).exists() or (out/p).is_symlink()]
        for p in paths:
            ensure((out/p).resolve().is_relative_to(out.resolve()) and not (out/p).is_symlink(),
                   "refuse linked destination")
        if targets:
            old=load(out/"result.json")
            same=all((out/p).is_file() and sha(out/p)==sha(stage/p) for p in paths)
            if same:return dict(status=result["status"],verified=verification,unchanged=True)
            ensure(old.get("case_id")==case["case_id"] and str(old.get("status")).lower() in ("partial","incomplete")
                   and done,"existing delivery protected, use a fresh output directory")
            for src,p,h in files:
                if p in targets:
                    key="pptx_sha256" if src.endswith(".pptx") else "pdf_sha256"
                    ensure(sha(out/p)==old.get("compliance_checks",{}).get(key),"untracked artifact protected")
        backup=stage/".previous"
        installed=[]
        try:
            for p in paths:
                (out/p).parent.mkdir(parents=True,exist_ok=True)
                if p in targets:
                    (backup/p).parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(out/p,backup/p)
                os.replace(stage/p,out/p)
                installed.append(p)
            ensure(check(case_file,out)==verification,"delivery changed during handoff")
        except Exception:
            for p in reversed(installed):
                if p in targets:os.replace(backup/p,out/p)
                else:(out/p).unlink(missing_ok=True)
            raise
    return dict(status=result["status"],verified=verification,exceptions=len(result["exceptions"]))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan",type=Path)
    parser.add_argument("run",type=Path)
    parser.add_argument("case",type=Path,nargs="?")
    parser.add_argument("output",type=Path,nargs="?")
    parser.add_argument("--review",type=Path)
    parser.add_argument("--extra",type=Path)
    args=parser.parse_args()
    if args.case is None and args.output is None:
        res=summary(inspect(args.plan,args.run))
    elif args.case is None or args.output is None:
        parser.error("provide both CASE and OUTPUT, or neither for diagnostics")
    else:
        res=deliver(args.plan,args.run,args.case,args.output,
                    load(args.review) if args.review else {},load(args.extra) if args.extra else {})
    print(json.dumps(res,ensure_ascii=False,indent=2))
