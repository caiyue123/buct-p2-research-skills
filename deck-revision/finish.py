"""Package the public seven fields. A different runtime contract needs an explicit adapter."""
from pathlib import Path
import argparse
from tempfile import TemporaryDirectory
from shutil import copyfile
from deck import ensure,sha
from verify_result import check,load
from deck import save


def publish(case_file,run,dest,review=None):
    case=load(case_file)
    src=run/"result-draft.json"
    draft=load(src)
    keys=case["output_contract"]
    ensure(isinstance(keys,list) and all(isinstance(k,str) for k in keys) and set(keys)==set(draft),
           "different contract: adapt field names, types and filenames explicitly")
    ensure(draft["case_id"]==case["case_id"],"wrong case")
    ensure(not dest.exists() or dest.is_dir() and not any(dest.iterdir()),"use fresh empty output")
    checks=draft["compliance_checks"]
    if review is not None:
        report=load(review)
        ensure(report["draft_sha256"]==sha(src),"review belongs to another draft")
        ensure(not draft["exceptions"],"resolve draft exceptions before completion")
        if checks["mode"]=="edit":
            ensure(checks.get("differences") and checks.get("before_pdf_sha256"),"compare before PDF first")
        pages=report["pages"]
        ensure(isinstance(pages,list) and len(pages)==checks["pages"],"review every page")
        for i,p in enumerate(pages,1):
            ensure(p["slide"]==i and all(isinstance(p.get(k),str) and p[k].strip()
                   for k in ("visual","source_check","preservation")),"incomplete page review")
        checks.update(manual_visual_review="reviewed",page_review=pages)
        draft["status"]="completed"
    dest.parent.mkdir(exist_ok=True,parents=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        stage=Path(tmp)
        for key,name in [("editable_source","presentation.pptx"),("export_artifact","presentation.pdf")]:
            ensure(draft[key]==name,"unexpected draft path")
            copyfile(run/name,stage/name)
        save(stage/"result.json",draft)
        check(case_file,stage)
        dest.mkdir(exist_ok=True)
        for name in ["presentation.pptx","presentation.pdf","result.json"]:
            copyfile(stage/name,dest/name)
    return check(case_file,dest)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("case","run","dest"):
        p.add_argument(name,type=Path)
    p.add_argument("--review",type=Path)
    a=p.parse_args()
    print(publish(a.case,a.run,a.dest,a.review))
