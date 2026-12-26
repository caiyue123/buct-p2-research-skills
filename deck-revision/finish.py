"""Package the public seven fields. A different runtime contract needs an explicit adapter."""
from pathlib import Path
import argparse
from tempfile import TemporaryDirectory
from shutil import copyfile, copyfileobj
from copy import deepcopy
from deck import ensure,sha
from verify_result import check,load
from deck import save


FILES = ("presentation.pptx", "presentation.pdf", "result.json")


def reviewed(draft,src,review):
    report=load(review)
    ensure(report["draft_sha256"]==sha(src),"review belongs to another draft")
    ensure(not draft["exceptions"],"resolve draft exceptions before completion")
    final=deepcopy(draft)
    checks=final["compliance_checks"]
    if checks["mode"] in ("edit","transfer"):
        ensure(checks.get("differences") and checks.get("before_pdf_sha256"),"compare before PDF first")
    pages=report["pages"]
    ensure(isinstance(pages,list) and len(pages)==checks["pages"],"review every page")
    for i,p in enumerate(pages,1):
        ensure(p["slide"]==i and all(isinstance(p.get(k),str) and p[k].strip()
               for k in ("visual","source_check","preservation")),"incomplete page review")
        from verify_result import figure_checks
        figure_checks(checks,p,i)
        responses=[p[k].strip() for k in ("visual","source_check","preservation")]
        ensure(len(set(responses))>1,"give separate visual, source and preservation observations on page "+str(i))
        unresolved=[v for v in checks.get("measurements",[])+checks.get("semantic_review",[])
                    if v["slide"]==i and v["status"]=="review"]
        page=final["content_map"][i-1]
        if "numeric_trace" in page:
            page["review_record"]=dict(manual_checks=p,flagged_entries=len(unresolved),
                automatic_unresolved=[v['number'] for v in page["numeric_trace"] if v["basis"]=="inspect"])
    checks.update(manual_visual_review="reviewed",page_review=pages)
    final["status"]="completed"
    return final


def publish(case_file,run,dest,review=None,plan=None):
    case=load(case_file)
    src=run/"result-draft.json"
    draft=load(src)
    if draft["compliance_checks"].get("bound_workorder"):
        ensure(plan is not None,"supply --plan for the bound work order")
    keys=case["output_contract"]
    public={"case_id","status","editable_source","export_artifact","content_map","compliance_checks","exceptions"}
    from workorder import contract
    ensure(contract(keys)==set(draft)==public,
           "different contract: adapt field names, types and filenames explicitly")
    ensure(draft["case_id"]==case["case_id"],"wrong case")
    ensure(draft["status"]=="partial" and draft["compliance_checks"]["manual_visual_review"]=="pending",
           "expected an unreviewed proof draft")
    ensure(not dest.is_symlink(),"output must be a real directory")
    dest.mkdir(parents=True,exist_ok=True)
    existing=list(dest.iterdir())
    if existing:
        ensure({p.name for p in existing}==set(FILES)
               and all(not p.is_symlink() and p.is_file() for p in existing),
               "unrelated output files, preserve them and use an empty directory")
        check(case_file,dest,plan)
        ensure(load(dest/"result.json")==draft,"different or completed delivery, preserve it")
    # Some runners mount output writable while its parent is read-only.
    with TemporaryDirectory(dir=dest) as tmp:
        stage=Path(tmp)
        for key,name in [("editable_source","presentation.pptx"),("export_artifact","presentation.pdf")]:
            ensure(draft[key]==name,"unexpected draft path")
            copyfile(run/name,stage/name)
            if existing:
                ensure(sha(stage/name)==sha(dest/name),"different artifacts, preserve existing delivery")
        save(stage/"result.json",draft)
        check(case_file,stage,plan)
        if not existing:
            # Publish the checked partial index last. A failed review must leave it intact.
            placed=[]
            try:
                for name in FILES:
                    with (stage/name).open("rb") as source, (dest/name).open("xb") as target:
                        placed.append(dest/name)
                        copyfileobj(source,target)
            except BaseException:
                for path in reversed(placed):
                    path.unlink(missing_ok=True)
                raise
        if review is not None:
            final=reviewed(draft,src,review)
            save(stage/"result.json",final)
            check(case_file,stage,plan)
            (stage/"result.json").replace(dest/"result.json")
    return check(case_file,dest,plan)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("case","run","dest"):
        p.add_argument(name,type=Path)
    p.add_argument("--review",type=Path)
    p.add_argument("--plan",type=Path)
    a=p.parse_args()
    print(publish(a.case,a.run,a.dest,a.review,a.plan))
