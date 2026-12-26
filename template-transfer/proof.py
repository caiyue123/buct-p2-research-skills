"""Export and inspect a real presentation. Work on a dedicated, newly created run folder."""
from deck import inventory,load,save,sha,ensure,norm
from pathlib import Path
import argparse
import render_check
import tempfile
import subprocess
import shutil,os


def scratch():
    """Confine LO's deep extension cache to a new temporary directory even under long Windows TEMP."""
    if os.name!='nt':return tempfile.TemporaryDirectory()
    from contextlib import contextmanager
    @contextmanager
    def windows_dir():
        import time
        base=Path(tempfile.gettempdir()).resolve()
        path=Path(tempfile.mkdtemp(dir=base)).resolve()
        ensure(path.parent==base and path!=base,"unexpected temporary export path")
        raw=str(path)
        if not raw.startswith('\\\\?\\'):
            raw='\\\\?\\UNC\\'+raw[2:] if raw.startswith('\\\\') else '\\\\?\\'+raw
        try:
            yield str(path)
        finally:
            for n in range(4):
                try:
                    shutil.rmtree(raw)
                    break
                except FileNotFoundError:
                    if not os.path.exists(raw):break
                    if n==3:raise
                except OSError:
                    if n==3:raise
                time.sleep(.15*(n+1))
    return windows_dir()


def office_pdf(office,work,source):
    """Some office conversions return success despite a resource error or a broken output."""
    import re
    for i in range(2):
        dest=work/('x'+str(i+1))
        dest.mkdir()
        call=subprocess.run([office,"-env:UserInstallation="+(dest/"u").as_uri(),
                             "--headless","--convert-to","pdf","--outdir",str(dest),str(source)],
                            capture_output=True,timeout=120,
                            env={**os.environ,'TMP':str(dest),'TEMP':str(dest)} if os.name=='nt' else None)
        pdf=dest/'presentation.pdf'
        log=(call.stdout+b'\n'+call.stderr).decode('utf8',errors='replace')
        fault=re.search(r'out of memory|std::bad_alloc|failed to allocate|cannot allocate memory|'
                        r'error: libxml2:|xml parser error|failed to write|error: source file could not be loaded|'
                        r'error: please verify input parameters|no space left on device|内存不足|无法分配内存',log,re.I)
        intact=pdf.is_file() and pdf.stat().st_size>800
        if intact:
            with pdf.open('rb') as f:intact=f.read(5)==b'%PDF-'
        if call.returncode==0 and not fault and intact:return pdf,i+1
        reason=fault[0] if fault else ('exit '+str(call.returncode) if call.returncode else 'missing PDF')
    raise ValueError('LibreOffice export failed twice, check available memory and disk space: '+reason)

def render(folder):
    office=shutil.which("soffice") or shutil.which("libreoffice")
    native=os.name=='nt' and os.environ.get('TEMPLATE_RENDERER','').lower()=='powerpoint'
    ensure(office or native,"need LibreOffice, Windows TEMPLATE_RENDERER=powerpoint, or bind an external export")
    before=sha(folder/"presentation.pptx")
    with scratch() as tmp:
        work=Path(tmp)
        slide_file=(folder/'presentation.pptx').resolve()
        attempts=1
        if native:
            from office import export
            export(slide_file,work)
            renderer=load(work/'office.json')['renderer']
            shutil.copyfile(work/'office.json',folder/'office.json')
            pdf=work/'presentation.pdf'
        else:
            renderer=Path(office).name
            pdf,attempts=office_pdf(office,work,slide_file)
        ensure(pdf.exists() and pdf.stat().st_size>800,"missing export")
        ensure(before==sha(folder/"presentation.pptx"),"presentation changed during export")
        shutil.copyfile(pdf,folder/pdf.name)
        record=dict(renderer=renderer,pptx_sha256=before,pdf_sha256=sha(pdf))
        if attempts>1:record['export_attempts']=attempts
        save(folder/"render.json",record)


def inspect(plan,folder,base=None):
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
    ensure(pdf.read_bytes()[:5]==b"%PDF-","invalid PDF header")
    import slide_guard
    verify=slide_guard.package(source)
    saved=load(folder/"package-check.json")
    ensure(all(saved.get(k)==v for k,v in verify.items()),"package report is stale")
    deck=inventory(source)
    slides=deck["pages"]
    pages,checks,issues=render_check.check(pdf,deck,audit,plan)
    problems=list(audit["exceptions"])+issues
    stamp=folder/"render.json"
    binding="not recorded"
    renderer=None
    if stamp.exists():
        pair=load(stamp)
        binding="verified" if pair["pptx_sha256"]==sha(source) and pair["pdf_sha256"]==sha(pdf) else "mismatch"
        if binding=="verified" and isinstance(pair.get("renderer"),str) and pair["renderer"].strip():
            renderer=pair["renderer"].strip()
        if binding!="verified":
            problems.append(["PDF export receipt does not match file pair"])
    if audit["mode"]=="transfer" and base is not None:
        import fit
        review=fit.check(base/plan["start"],folder)
        save(folder/"fit.json",review)
        for row in review:
            for issue in row["review"]:
                if [row["page"],*issue] not in problems:
                    problems.append([row["page"],*issue])
    save(folder/"render-check.json",dict(binding=binding,pages=checks,alerts=issues))
    evidence=load(folder/"evidence-check.json")
    spatial=render_check.spatial_text(pdf,len(pages))
    mapping=[]
    for i,(text,slide,p) in enumerate(zip(pages,slides,plan["pages"]),1):
        labels=[s["text"] for s in slide["shapes"] if s.get("text","").strip()]
        if not labels:
            problems.append([i,"check native editable content"])
        if not norm(text) or "\ufffd" in text:
            problems.append([i,"image-only, broken or unreadable PDF text"])
        expected=p.get("must_show",[])
        positioned=set(checks[i-1].get("confirmed_by_frame_words",[]))
        located=[norm(s["text"]) for s in slide["shapes"] if s["id"] in positioned]
        for key in expected:
            if not norm(key) or (norm(key) not in norm(text) and not any(norm(key) in t for t in located)):
                problems.append([i,"missing render anchor",key])
        for s in slide["shapes"]:
            missing=[line for line in s.get("text","").splitlines() if norm(line) and norm(line) not in norm(text)]
            if missing and s["id"] in positioned:continue
            if missing and all(norm(line) in norm(spatial[i-1]) for line in missing):
                checks[i-1].setdefault("confirmed_by_spatial_read",[]).append(s["id"])
            elif missing:
                problems.append([i,"recheck rendered text against shape",s["id"]])
        mapping.append(dict(slide=i,claim=p["claim"],sources=render_check.locators(plan,p),seconds=p["seconds"],
                            layout=slide["layout"],changes=audit["changes"][i-1],notes=slide["notes"],
                            visible_anchors=expected,rendered_characters=len(text),
                            provenance=[a["sha256"] for a in audit["evidence"] if a["slide"]==i],
                            fact_checks=[v for v in evidence["statements"] if v["slide"]==i],
                            timing=evidence["pacing"][i-1]))
    draft=dict(case_id=plan["case_id"],status="partial",editable_source=source.name,export_artifact=pdf.name,
               content_map=mapping,compliance_checks=dict(plan_sha256=audit["plan_hash"],pages=len(pages),pptx_sha256=sha(source),pdf_sha256=sha(pdf),
               export_binding=binding,duration_seconds=sum(p["seconds"] for p in plan["pages"]),manual_visual_review="pending"),
               exceptions=problems)
    measured=draft["compliance_checks"]
    import slide_guard
    labels=slide_guard.label_checks(plan)
    if labels:measured['visual_labels_pending']=labels
    measured.update(template_sha256=audit["template_sha256"],
                    fonts=sorted({f for page in checks for f in page.get("fonts",[]) if f}))
    if audit.get("input_sha256"):measured["input_sha256"]=audit["input_sha256"]
    if renderer:measured["renderer"]=renderer
    # Some exporters outline angled text. Never infer visibility from the source.
    angled=[]
    for i,slide in enumerate(slides,1):
        for s in slide["shapes"]:
            if s.get("rotation") and [i,"recheck rendered text against shape",s["id"]] in problems:
                angled.append(dict(slide=i,object=s["id"],angle=s["rotation"],text=s["text"]))
    if angled:draft["compliance_checks"]["rotated_text_pending"]=angled
    save(folder/"render-check.json",dict(binding=binding,pages=checks,alerts=issues))
    save(folder/"result-draft.json",draft)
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
