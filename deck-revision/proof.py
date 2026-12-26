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
        data=subprocess.run(["pdftotext","-bbox-layout",str(pdf),"-"],capture_output=True,timeout=50,check=True)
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
        from chart_check import numeric_words
        nums=list(numeric_words(page,obj,size))
        for point in change["points"]:
            v=Decimal(str(point["new"]))
            if point["visible_label"] and v not in nums:
                problems.append([slide,obj["id"],"changed data label not found in chart",point["category"],str(v)])
            elif point["visible_label"]:
                nums.remove(v)


def render(folder,source_hash=None):
    import os
    if os.environ.get("DECK_RENDERER","").lower()=="powerpoint":
        from office import windows
        return windows(folder,source_hash)
    office=shutil.which("soffice") or shutil.which("libreoffice")
    ensure(office,"no headless office engine, export with available genuine Office renderer")
    native=folder/"presentation.pptx"
    initial=sha(native)
    if source_hash:ensure(source_hash==initial,"original changed before render")
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        subprocess.run([office,"-env:UserInstallation="+(work/"profile").as_uri(),"--headless","--convert-to","pdf",
                        "--outdir",str(work),str((folder/"presentation.pptx").resolve())],check=True,timeout=120)
        pdf=work/"presentation.pdf"
        ensure(pdf.exists() and pdf.stat().st_size>800,"missing export")
        shutil.copyfile(pdf,folder/pdf.name)
        ensure(sha(native)==initial,"presentation changed while exporting")
        save(folder/"export-link.json",dict(pptx_sha256=initial,pdf_sha256=sha(pdf),renderer="LibreOffice"))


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
    linked=folder/"export-link.json"
    if linked.exists():
        link=load(linked)
        ensure((sha(source),sha(pdf))==(link["pptx_sha256"],link["pdf_sha256"]),"mismatched PDF and PPTX export")
    ensure(sha(source)==audit["output_sha256"],"changed presentation, rebuild audit and export")
    ensure(pdf.read_bytes()[:5]==b"%PDF-","invalid PDF header")
    import slide_guard
    verify=slide_guard.package(source)
    saved=load(folder/"package-check.json")
    ensure(all(saved.get(k)==v for k,v in verify.items()),"package report is stale")
    pages=extract(pdf)
    current=inventory(source)
    slides=current["pages"]
    boxes=pdf_words(pdf)
    import screen
    screens=[]
    ensure(len(slides)==len(pages)==plan["count"],"PDF page count mismatch")
    problems=list(audit["exceptions"])
    mapping=[]
    from readings import collect,percentage_gaps,visual_prompts,record
    review=load(folder/"evidence-check.json")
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
        xml=boxes[i-1] if boxes is not None and len(boxes)>=i else None
        screens.append(screen.scan(p,slide,xml,current["size"],review["figures"],base))
        if plan.get('spoken_schema'):
            from spoken_readings import links
            spoken=links(p,slide)
            mapping[-1]['spoken_readings']=spoken
            for row in spoken:
                if row['review']=='check_uncertainty':
                    screens[-1]['review'].append(dict(check='verify_uncertainty_in_points',object='notes',
                        detail=dict(words=row['context'],reported_pm=row['possible_half_width'])))
                if row['review']=='check_units':
                    screens[-1]['review'].append(dict(check='spoken_percent_or_points',object='notes',
                        detail=dict(words=row['context'],other_unit=row['other_unit'])))
            if plan['spoken_schema']==2:
                from table_checks import inspect as compare_tables,prompts
                rows=compare_tables(p,slide)
                mapping[-1]['table_readback']=rows
                screens[-1]['review'].extend(prompts(rows,spoken))
        if plan.get('lookup_schema'):
            from rate_locator import candidates
            mapping[-1]['rate_candidates']=candidates(slide)
        numbers=collect(p,slide)
        mapping[-1].update(numeric_trace=numbers,percentage_gaps=percentage_gaps(p,slide),
            review_targets=visual_prompts(slide,p,review["pacing"][i-1],numbers),
            revision=record(slide,p,audit["changes"][i-1]))
        for field in ("role","measures","differences","table_anchor","reason","limitations","observations","interval_definitions","comparability"):
            if field in p: mapping[-1][field]=p[field]
    draft=dict(case_id=plan["case_id"],status="partial",editable_source=source.name,export_artifact=pdf.name,
               content_map=mapping,compliance_checks=dict(pages=len(pages),pptx_sha256=sha(source),pdf_sha256=sha(pdf),
               duration_seconds=sum(p["seconds"] for p in plan["pages"]),manual_visual_review="pending"),
               exceptions=problems)
    draft["compliance_checks"]["scope_check"]=review.get("scope_check",{})
    draft["compliance_checks"]["intervals"]=review.get("intervals",[])
    draft["compliance_checks"]["native_charts"]=review.get("charts",[])
    if linked.exists():draft["compliance_checks"]["export"]=link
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
    from plot_review import inspect as read_intervals
    draft["compliance_checks"]["interval_render"]=read_intervals(pdf,review.get("intervals",[]),plan,current,screens)
    from typography import inspect as inspect_fonts,summary
    fonts=inspect_fonts(source,pdf)
    draft['compliance_checks']['fonts']=fonts
    if plan.get('lookup_schema') and any(p.get('rate_candidates') for p in mapping):
        from rate_locator import summary as locate_rates
        (folder/'rate-candidates.txt').write_text(locate_rates((p['slide'],p['rate_candidates']) for p in mapping),encoding='utf8')
    n_prompts=screen.report(folder,screens,mapping,review)
    with (folder/'screen.txt').open('a',encoding='utf-8') as out:
        out.write("\n".join(summary(fonts))+"\n")
    print("Check screen.txt alongside rendered pages. Additional review prompts:",n_prompts)
    queue=[]
    for v in review.get("bindings",[])+review["unresolved"]:
        if v["status"]=="match":continue
        if v not in queue:queue.append(v)
    save(folder/"result-draft.json",draft)
    save(folder/"review-queue.json",queue)
    save(folder/"readback.json",[dict(slide=row['slide'],role=row.get('role'),claim=row['claim'],
        notes=row['notes'],timing=review['pacing'][row['slide']-1],
        figures=[v for v in review['figures'] if v['slide']==row['slide']],
        trace=row["numeric_trace"],percentage_gaps=row["percentage_gaps"],questions=row["review_targets"],
        uncertain=[v for v in queue if v["slide"]==row["slide"]],
        guides=[dict(page=s["page"],quote=s["quote"]) for s in row["sources"]])
        for row in mapping])
    return draft


def prove(plan,folder,before=None):
    result=inspect(load(plan),folder,plan.parent)
    if before:
        loaded=load(plan)
        if loaded["mode"]=="transfer":
            from edit_audit import audit_transfer
            ensure(sha(before)==load(before.parent/'export-link.json')['pdf_sha256'] and
                   load(before.parent/'export-link.json')['pptx_sha256']==sha(plan.parent/loaded['start']),
                   "review the actual original deck")
            diff=audit_transfer(plan.parent/loaded["start"],folder/"presentation.pptx",
                                loaded,result["content_map"],plan.parent/loaded["template"])
        else:
            import delta
            diff=delta.check(plan,before,folder)
        save(folder/"differences.json",diff)
        result["compliance_checks"].update(differences=diff,before_pdf_sha256=sha(before))
        for row in diff:
            for key in ("unexpected","unobserved","no_visible_delta","unexpected_visual_drift","unexpected_notes_change"):
                if row.get(key):
                    result["exceptions"].append([row["slide"],key,row[key]])
        save(folder/"result-draft.json",result)
    print("manual page review still required; flags:",result["exceptions"])
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("plan",type=Path)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--export",action="store_true")
    parser.add_argument("--before",type=Path,help="start deck PDF made with the same renderer")
    args=parser.parse_args()
    if args.export:
        render(args.folder)
    prove(args.plan,args.folder,args.before)
