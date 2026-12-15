"""Export and inspect a real presentation. Work on a dedicated, newly created run folder."""
from deck import extract,inventory,load,save,sha,ensure,norm
from pathlib import Path
import argparse
import tempfile
import subprocess
import shutil


def render(folder):
    source=folder/"presentation.pptx"
    digest=sha(source)
    ensure(not (folder/"export-link.json").exists(),"start a fresh export directory")
    office=shutil.which("soffice") or shutil.which("libreoffice")
    ensure(office,"no headless office engine, export with available genuine Office renderer")
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        subprocess.run([office,"-env:UserInstallation="+(work/"profile").as_uri(),"--headless","--convert-to","pdf",
                        "--outdir",str(work),str((folder/"presentation.pptx").resolve())],check=True,timeout=120)
        pdf=work/"presentation.pdf"
        ensure(pdf.exists() and pdf.stat().st_size>800,"missing export")
        ensure(sha(source)==digest,"presentation changed during export")
        shutil.copyfile(pdf,folder/pdf.name)
        save(folder/"export-link.json",dict(pptx_sha256=digest,pdf_sha256=sha(pdf),renderer=Path(office).name))


def inspect(plan,folder,base=None,*,write=True,allow_missing=False):
    audit=load(folder/"audit.json")
    if base is not None:
        ensure(sha(base/plan["template"])==audit["template_sha256"],"template changed since generation")
        if audit["input_sha256"]:
            ensure(sha(base/plan["start"])==audit["input_sha256"],"starting deck changed")
        for item in audit["evidence"]:
            ensure(sha(base/item["locator"]["file"])==item["sha256"],
                   "evidence changed for slide "+str(item["slide"]))
    import json,hashlib
    ensure(audit["plan_hash"]==hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest(),
           "plan changed since deck generation")
    source=folder/"presentation.pptx"
    pdf=folder/"presentation.pdf"
    ensure(sha(source)==audit["output_sha256"],"changed presentation, rebuild audit and export")
    rendered=pdf.is_file()
    ensure((allow_missing and not rendered) or (rendered and pdf.read_bytes()[:5]==b"%PDF-"),"missing or invalid PDF header")
    link=folder/"export-link.json"
    if link.exists():
        ensure(rendered,"export receipt without preview")
        pair=load(link)
        ensure(pair.get("pptx_sha256","").lower()==sha(source) and pair.get("pdf_sha256","").lower()==sha(pdf),
               "export mismatch: regenerate PDF and receipt together from the current PPTX")
    else:
        pair={}
    import slide_guard
    verify=slide_guard.package(source)
    saved=load(folder/"package-check.json")
    ensure(all(saved.get(k)==v for k,v in verify.items()),"package report is stale")
    pages=extract(pdf) if rendered else [""]*plan["count"]
    slides=inventory(source)["pages"]
    ensure(len(slides)==len(pages)==plan["count"],"PDF page count mismatch")
    problems=list(audit["exceptions"])
    if not rendered:
        problems.append(["PDF not generated. Review editable source and export before completion."])
    elif not pair:
        problems.append(["unverified export pair: compare source and PDF visually or regenerate together"])
    mapping=[]
    for i,(text,slide,p) in enumerate(zip(pages,slides,plan["pages"]),1):
        labels=[s["text"] for s in slide["shapes"] if s.get("text","").strip()]
        if not labels:
            problems.append([i,"check native editable content"])
        if rendered and (not norm(text) or "\ufffd" in text):
            problems.append([i,"image-only, broken or unreadable PDF text"])
        expected=p.get("must_show",[])
        for key in expected if rendered else ():
            if not norm(key) or norm(key) not in norm(text):
                problems.append([i,"missing render anchor",key])
        for s in slide["shapes"] if rendered else ():
            if any(norm(line) and norm(line) not in norm(text) for line in s.get("text","").splitlines()):
                problems.append([i,"recheck rendered text against shape",s["id"]])
            if s.get("table"):
                for row in s["table"]:
                    for cell in row:
                        if norm(cell) and norm(cell) not in norm(text):
                            problems.append([i,s["id"],"check table text",cell])
        mapping.append(dict(slide=i,claim=p["claim"],sources=p["sources"],seconds=p["seconds"],
                            layout=slide["layout"],changes=audit["changes"][i-1],notes=slide["notes"],
                            visible_anchors=expected,rendered_characters=len(text)))
    draft=dict(case_id=plan["case_id"],status="partial",editable_source=source.name,export_artifact=pdf.name,
               content_map=mapping,compliance_checks=dict(pages=len(pages),pptx_sha256=sha(source),pdf_sha256=sha(pdf) if rendered else None,
               renderer=pair.get("renderer","unverified"),export_pair_verified=bool(pair),
               duration_seconds=sum(p["seconds"] for p in plan["pages"]),manual_visual_review="pending"),
               exceptions=problems,review=audit.get("review",[]),scientific_review=audit.get("science",{}))
    if not rendered:draft.pop("export_artifact")
    if write:save(folder/"result-draft.json",draft)
    return draft


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("plan",type=Path)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--export",action="store_true")
    args=parser.parse_args()
    if args.export:
        render(args.folder)
    result=inspect(load(args.plan),args.folder,args.plan.parent)
    print("manual page review still required; flags:",result["exceptions"])
