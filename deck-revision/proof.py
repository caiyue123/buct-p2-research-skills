"""Export and inspect a real presentation. Work on a dedicated, newly created run folder."""
from deck import extract,inventory,load,save,sha,ensure,norm
from pathlib import Path
import argparse
import tempfile
import subprocess
import shutil
import re
import xml.etree.ElementTree as ET
from decimal import Decimal


def pdf_words(pdf):
    if not shutil.which("pdftotext"):
        return None
    try:
        data=subprocess.run(["pdftotext","-bbox",str(pdf),"-"],capture_output=True,timeout=50,check=True)
        from anchors import bbox_xml
        return bbox_xml(data.stdout).findall(".//{*}page")
    except (ET.ParseError,subprocess.SubprocessError,OSError):
        return None


def check_labels(changes,boxes,size,slide,problems):
    for change in changes:
        if not change.get("points"):
            continue
        obj=change["after"]
        if boxes is None or len(boxes)<slide or not obj.get("box"):
            problems.append([slide,obj["id"],"review chart labels on PDF manually"])
            continue
        page=boxes[slide-1]
        x,y,w,h=obj["box"]
        nums=[]
        for word in page.findall(".//{*}word"):
            def center(axis,extent,dim):
                return sum(float(word.get(axis+v)) for v in ("Min","Max"))*.5*extent/float(page.get(dim))
            a,b=center("x",size[0],"width"),center("y",size[1],"height")
            if x<=a<=x+w and y<=b<=y+h:
                raw=(word.text or "").replace("−","-").strip()
                if re.fullmatch(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[Ee][+-]?\d+)?%?",raw):
                    nums.append(Decimal(raw.rstrip("%").replace(",",""))/(100 if raw.endswith("%") else 1))
        for point in change["points"]:
            v=Decimal(str(point["new"]))
            if point["visible_label"] and v not in nums:
                problems.append([slide,obj["id"],"changed data label not found in chart",point["category"],str(v)])
            elif point["visible_label"]:
                nums.remove(v)


def render(folder):
    office=shutil.which("soffice") or shutil.which("libreoffice")
    ensure(office,"no headless office engine, export with available genuine Office renderer")
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        subprocess.run([office,"-env:UserInstallation="+(work/"profile").as_uri(),"--headless","--convert-to","pdf",
                        "--outdir",str(work),str((folder/"presentation.pptx").resolve())],check=True,timeout=120)
        pdf=work/"presentation.pdf"
        ensure(pdf.exists() and pdf.stat().st_size>800,"missing export")
        shutil.copyfile(pdf,folder/pdf.name)


def inspect(plan,folder,base=None):
    audit=load(folder/"audit.json")
    if base is not None:
        from brief import enforce
        enforce(plan,base)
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
    ensure(pdf.read_bytes()[:5]==b"%PDF-","invalid PDF header")
    import slide_guard
    verify=slide_guard.package(source)
    saved=load(folder/"package-check.json")
    ensure(all(saved.get(k)==v for k,v in verify.items()),"package report is stale")
    pages=extract(pdf)
    current=inventory(source)
    slides=current["pages"]
    boxes=pdf_words(pdf) if plan["mode"]=="edit" else None
    ensure(len(slides)==len(pages)==plan["count"],"PDF page count mismatch")
    problems=list(audit["exceptions"])
    mapping=[]
    for i,(text,slide,p) in enumerate(zip(pages,slides,plan["pages"]),1):
        labels=[s["text"] for s in slide["shapes"] if s.get("text","").strip()]
        if not labels:
            problems.append([i,"check native editable content"])
        if not norm(text) or "\ufffd" in text:
            problems.append([i,"image-only, broken or unreadable PDF text"])
        expected=p.get("must_show",[])
        check_labels(audit["changes"][i-1]["changes"],boxes,current["size"],i,problems)
        for key in expected:
            if not norm(key) or norm(key) not in norm(text):
                problems.append([i,"missing render anchor",key])
        for s in slide["shapes"]:
            for row in s.get("table",[]):
                for val in row:
                    if norm(val) and norm(val) not in norm(text):
                        problems.append([i,s["id"],"missing rendered table text",val])
            if any(norm(line) and norm(line) not in norm(text) for line in s.get("text","").splitlines()):
                problems.append([i,"recheck rendered text against shape",s["id"]])
        mapping.append(dict(slide=i,claim=p["claim"],sources=p["sources"],seconds=p["seconds"],
                            layout=slide["layout"],changes=audit["changes"][i-1],notes=slide["notes"],
                            visible_anchors=expected,rendered_characters=len(text)))
        for field in ("role","measures","differences","table_anchor"):
            if field in p: mapping[-1][field]=p[field]
    draft=dict(case_id=plan["case_id"],status="partial",editable_source=source.name,export_artifact=pdf.name,
               content_map=mapping,compliance_checks=dict(pages=len(pages),pptx_sha256=sha(source),pdf_sha256=sha(pdf),
               duration_seconds=sum(p["seconds"] for p in plan["pages"]),manual_visual_review="pending"),
               exceptions=problems)
    review=load(folder/"evidence-check.json")
    draft["compliance_checks"].update(bound_workorder="bound_inputs" in plan,measurements=review.get("bindings",[]),
        figures=review.get("figures",[]),source_digests=[dict(slide=x["slide"],sha256=x["sha256"])
                                                         for x in audit["evidence"]])
    draft["compliance_checks"].update(semantic_review=review["unresolved"],pacing=review["pacing"],
                                     previous_values=review["previous_values"],plan_hash=audit["plan_hash"],
                                     start_sha256=audit["input_sha256"],template_sha256=audit["template_sha256"],
                                     mode=plan["mode"],audience=plan["audience"])
    draft["compliance_checks"]["sources_index"]=[
        dict(slide=x["slide"],name=Path(x["locator"]["file"]).name,page=x["locator"]["page"],sha256=x["sha256"])
        for x in audit["evidence"]]
    queue=[]
    for v in review.get("bindings",[])+review["unresolved"]:
        if v["status"]=="match":continue
        if v not in queue:queue.append(v)
    save(folder/"result-draft.json",draft)
    save(folder/"review-queue.json",queue)
    return draft


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("plan",type=Path)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--export",action="store_true")
    parser.add_argument("--before",type=Path,help="start deck PDF made with the same renderer")
    args=parser.parse_args()
    if args.export:
        render(args.folder)
    result=inspect(load(args.plan),args.folder,args.plan.parent)
    if args.before:
        import delta
        diff=delta.check(args.plan,args.before,args.folder)
        save(args.folder/"differences.json",diff)
        result["compliance_checks"].update(differences=diff,before_pdf_sha256=sha(args.before))
        for row in diff:
            for key in ("unexpected","unobserved","no_visible_delta","unexpected_visual_drift","unexpected_notes_change"):
                if row[key]:
                    result["exceptions"].append([row["slide"],key,row[key]])
        save(args.folder/"result-draft.json",result)
    print("manual page review still required; flags:",result["exceptions"])
