"""Read-only diagnosis or a guarded handoff of one reviewed PPTX and its actual export."""
import argparse
import json
import os
import shutil
import tempfile
import re
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from pathlib import Path
from collections import defaultdict
from deck import sha, save, ensure
from verify_result import load, check
from contract import assess, schema_fields as fields
import anchors
import proof


def environment(run,checks):
    """Report declared names separately from PDF font resources. Neither proves substitution."""
    with ZipFile(run/"presentation.pptx") as z:
        declared=sorted({e.get("typeface") for name in z.namelist()
                         if name.startswith(("ppt/slides/slide","ppt/charts/chart")) and name.endswith(".xml")
                         for e in ET.fromstring(z.read(name)).iter() if e.get("typeface")})
    pair=load(run/"export-link.json") if (run/"export-link.json").exists() else {}
    version=re.search(r"\d+(?:\.\d+)+",str(checks["renderer"]))
    checks["renderer_version"]=pair.get("renderer_version") or (version[0] if version else None)
    fonts=checks["fonts"]=dict(declared=declared,pdf_resources=None,substitutions="unverified")
    pdf=run/"presentation.pdf"
    if not pdf.is_file():return
    try:
        try:
            from pypdf import PdfReader
        except ImportError:
            try:import pymupdf as fitz
            except ImportError:import fitz
            with fitz.open(pdf) as doc:
                names={f[3] for pg in doc for f in pg.get_fonts()}
        else:
            names=set()
            for pg in PdfReader(str(pdf)).pages:
                resources=pg.get("/Resources",{}).get_object() if pg.get("/Resources") else {}
                if resources.get("/Font"):
                    for f in resources["/Font"].values():
                        names.add(str(f.get_object().get("/BaseFont","")).lstrip("/"))
        fonts["pdf_resources"]=sorted({re.sub(r"^[A-Z]{6}\+","",s) for s in names if s})
    except Exception as exc:
        fonts["read_error"]=type(exc).__name__


def inspect(plan_file, run,case_file=None):
    plan=load(plan_file)
    result=proof.inspect(plan,run,plan_file.parent,write=False,allow_missing=True)
    checks=result["compliance_checks"]
    finding=anchors.check(plan_file, run/"presentation.pptx")
    audit=load(run/"audit.json")
    checks.update(template_sha256=audit["template_sha256"],template=plan["template"],audience=plan["audience"])
    checks["evidence_sha256"]=sorted({x["sha256"] for x in audit["evidence"]})
    # A delivery may be installed in a different directory from the authoring script.
    # Make each locator resolvable against the case, without copying any research material.
    if case_file:
        def relative_to_case(name):
            src=(plan_file.parent/name).resolve()
            try:return Path(os.path.relpath(src,Path(case_file).resolve().parent)).as_posix()
            except ValueError:return str(src)
        checks['source_files']=[dict(locator=loc,case_path=relative_to_case(loc),sha256=h)
            for loc,h in sorted({(row['locator']['file'],row['sha256']) for row in audit['evidence']})]
    environment(run,checks)
    if case_file:
        report=assess(case_file,checks,run/"presentation.pptx")
        ensure(report["case_id"]==plan["case_id"],"plan/case mismatch")
        checks["ticket"]=report
        result["exceptions"].extend([[error] for error in report["conflicts"]])
    checks["number_review"]=[dict(slide=t["slide"],object=t["object"],token=t["token"])
                             for t in finding["unresolved"]]
    # Recomputed from the saved slide, even when the audit predates these checks.
    decisions=[]
    for t in finding["attribution"]:
        if not (t["test"].startswith(("comparison","boundary_")) or t["test"] in
                ("scope_extension","condition_assignment","direction_across_fields","required_condition")):
            continue
        brief={k:v for k,v in t.items() if k not in ("cases","original","changed")}
        page=result["content_map"][t["slide"]-1]
        brief["page_claim"]=page["claim"]
        decisions.append(brief)
        page.setdefault("claim_review",[]).append(brief)
    checks["claim_review"]=decisions
    drawn={(r[0],str(r[1]),r[2]) for r in result["exceptions"] if len(r)>=3 and isinstance(r[2],str)}
    for c in finding["conflicts"]:
        key=(c["slide"],str(c["object"]),c["test"])
        if key not in drawn:
            result["exceptions"].append([*key,c])
            drawn.add(key)
    if plan.get('brief',{}).get('revision') and (run/'input.json').is_file():
        from reproduce import record
        record(run,plan,result,audit,Path(plan_file).resolve().parent)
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
                claim_review=cc["claim_review"],ticket=cc.get("ticket"),duration_seconds=cc["duration_seconds"],fonts=cc["fonts"],
                renderer=cc["renderer"],renderer_version=cc["renderer_version"],
                checks=science.get("checks",{}),per_slide={n:{k:sorted(s) for k,s in pages[n].items()} for n in sorted(pages)},
                review_template=dict(pptx_sha256=cc["pptx_sha256"],pdf_sha256=cc["pdf_sha256"],
                    visual=False,science=False,notes=False,disposition="",uncertainties=[]))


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


def page_names(rows,schema):
    """Populate clearly equivalent per-slide fields when a case specifies different names.
    Unknown criteria or scoring fields must not be inferred from the existence of a slide."""
    if not isinstance(schema,dict) or not isinstance(schema.get('items'),dict):return rows
    from contract import required
    items=schema['items'];keys=required(items);rules=fields(items)
    def aliases(raw,candidates,keys,rules):
        for k in keys:
            if k in raw or k not in candidates:continue
            v=candidates[k]
            spec=rules.get(k,{})
            kind=spec.get('type') if isinstance(spec,dict) else spec
            if v is None:continue
            if kind=='string' and isinstance(v,int):v=str(v)
            if kind=='string' and not isinstance(v,str):continue
            raw[k]=v
    for row in rows:
        refs=row['sources'];spoken=row.get('talk',{})
        nums=sorted({r['page'] for r in refs})
        idx=row['slide'];heading=row.get('slide_title',row['claim'])
        loc=spoken.get('credit')
        ev=spoken.get('evidence',{})
        names=dict(title=heading,heading=heading,slide_title=heading,slide_number=idx,slide_no=idx,page=idx,page_number=idx,page_no=idx,
                   main_claim=row['claim'],key_claim=row['claim'],slide_claim=row['claim'],takeaway=row['claim'],
                   source_page=nums[0] if len(nums)==1 else None,source_pages=nums,physical_pages=nums,
                   source_locator=loc,citation=loc,reference=loc,short_source=loc,evidence=refs,references=refs,
                   source_refs=refs,source_locations=refs,notes_location=f'PowerPoint notes, slide {idx}',
                   speaker_notes=row['notes'],main_speech=spoken.get('cue'),qa=spoken.get('qa'),
                   template_layout=row.get('layout_name',row['layout']),slide_layout=row['layout'],
                   duration_seconds=row['seconds'],estimated_seconds=row['seconds'],speaking_seconds=row['seconds'],
                   main_seconds=row['seconds'],time_seconds=row['seconds'],figure_id=ev.get('figure'))
        aliases(row,names,keys,rules)
        for key in ('sources','source_refs','evidence','references','source_locations'):
            rule=rules.get(key)
            if not isinstance(rule,dict) or not isinstance(rule.get('items'),dict):continue
            for ref in row.get(key,[]):
                aliases(ref,dict(physical_page=ref['page'],page_number=ref['page'],pdf_page=ref['page'],
                                 source_page=ref['page'],excerpt=ref['quote'],source_quote=ref['quote'],
                                 path=ref['file'],source_file=ref['file']),required(rule['items']),fields(rule['items']))
    return rows

def status_for(rule,done):
    labels=("complete","completed","success","ok","locally_reviewed","done","ready") if done else ("partial","incomplete","draft","pending")
    if isinstance(rule,dict):
        choices=[rule["const"]] if "const" in rule else rule.get("enum",labels)
        return next((x for x in choices if isinstance(x,str) and x.lower() in labels),labels[0])
    return labels[0]


def prepare(result,spec,review,extra):
    checks=result["compliance_checks"]
    for name in ("pptx_sha256","pdf_sha256"):
        if review:
            ensure(review.get(name) and review[name]==checks[name],"missing or stale review digest: "+name)
    reasons=[]
    if review.get('visual') is not True and any('printed_labels' in r for page in result.get('content_map',[]) for r in page.get('sources',[])):
        reasons.append('manual figure transcription needs visual review against the actual print and table')
    for name in ("visual","science","notes"):
        if name=='visual' and review.get('method')=='text-and-geometry' and review.get('geometry') is True:continue
        if review.get(name) is not True:reasons.append("pending "+name+" review")
    text=review.get("disposition","")
    if not isinstance(text,str) or not text.strip():reasons.append("record review disposition")
    if not isinstance(review.get("uncertainties"),list):reasons.append("record uncertainties as an array")
    if checks.get("renderer") in ("",None,"unverified"):reasons.append("missing renderer")
    reasons.extend(review.get("blockers",[]))
    result["exceptions"].extend([[s] for s in reasons])
    checks["manual_visual_review"]="reviewed" if review.get("visual") is True else ("text_and_geometry_only" if review.get("geometry") else "pending")
    checks["review_record"]=review
    checks["uncertainties"]=review.get("uncertainties",[])
    done=not result["exceptions"] and checks["export_pair_verified"]
    f=fields(spec)
    result["status"]=status_for(f.get("status"),done)
    for key in ("editable_source","export_artifact"):
        if key in result:
            rule=f.get(key,{})
            if isinstance(rule,dict):result[key]=rule.get("const",rule.get("value",result[key]))
    if "uncertainties" in f or "uncertainties" in checks.get("ticket",{}).get("required",[]):
        result["uncertainties"]=checks["uncertainties"]
    # Supply the same real records under explicitly requested names when the contract uses them.
    from contract import required
    rows=result['content_map']
    additions=dict(changes=[p['changes'] for p in rows],change_log=[p['changes'] for p in rows],
                   sources=[dict(slide=p['slide'],sources=p['sources']) for p in rows],
                   speaker_notes=[p.get('notes','') for p in rows],duration_seconds=checks['duration_seconds'],
                   slide_count=len(rows),audience=checks.get('audience'),page_map=rows,
                   uncertainty=checks['uncertainties'],limitations=checks['uncertainties'])
    for k in required(spec):
        if k in result or k in extra or k not in additions:continue
        val=additions[k]
        hint=f.get(k,{})
        kind=hint.get('type') if isinstance(hint,dict) else hint
        if kind in ('string','text') and isinstance(val,list):
            val='\n'.join(str(s) for s in val) if all(isinstance(s,str) for s in val) else json.dumps(val,ensure_ascii=False)
        if val is not None and kind!='path':result[k]=val
    ensure(not set(extra).intersection(set(result)|{"export_artifact"}),"extra cannot replace generated fields")
    for key,val in extra.items():
        if isinstance(val,dict) and set(val)=={"$field"}:
            val=result[val["$field"]]
        result[key]=val
    page_names(result['content_map'],f.get('content_map'))
    delivered=project(result,spec)
    # These hashes are only a transit check on retained fields, never a claim of scientific correctness.
    check_rule=fields(f.get('compliance_checks',{}))
    cc=delivered.get('compliance_checks')
    rule=f.get('compliance_checks',{})
    # A closed page schema can omit source lines. Do not emit unusable reconstruction links.
    if isinstance(cc,dict) and 'reproduction' in cc:
        rows=delivered.get('content_map') or []
        if (not rows or not all(isinstance(m,dict) and m.get('sources') and
            all(isinstance(r,dict) and {'page','quote'}<=set(r) for r in m['sources']) for m in rows) or
            not {'template_sha256','evidence_sha256'}<=set(cc)):
            if 'reproduction' not in check_rule:cc.pop('reproduction')
    if done and isinstance(delivered.get('content_map'),list) and isinstance(cc,dict) and (
        not isinstance(rule,dict) or rule.get('additionalProperties') is not False or 'page_records' in check_rule):
        from verify_result import records
        cc['page_records']=records(delivered['content_map'])
    if not done and not ("status" in delivered and "exceptions" in delivered and
                          "editable_source" in delivered and "pptx_sha256" in delivered.get("compliance_checks",{})):
        # A closed schema may have no representation for a recoverable draft.
        # Keep its identity and limitations explicit. It will fail validation until upgraded.
        delivered=result
    return delivered,done


def safe(name,suffix):
    ensure(isinstance(name,str) and name and not any(c in name for c in (":","\\","\x00")),
           "use a relative output path with forward slashes")
    p=Path(name)
    ensure(not p.anchor and ".." not in p.parts and p.suffix.lower()==suffix,"unsafe or invalid artifact path")
    return p


def deliver(plan,run,case_file,out,review=None,extra=None,*,previous=None):
    out=Path(os.path.abspath(out))
    case=load(case_file)
    ensure(load(plan)["case_id"]==case["case_id"],"plan/case mismatch")
    result=inspect(plan,run,case_file)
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
        def verify(folder):
            try:return check(case_file,folder)
            except ValueError as exc:
                if done:raise
                return dict(basic_checks=False,error=str(exc))
        verification=verify(stage)
        conflicts=result["compliance_checks"]["ticket"]["conflicts"]
        response=dict(status=result["status"],verified=verification,
                      contract_valid=verification["basic_checks"] and not conflicts,
                      conflicts=conflicts,exceptions=len(result["exceptions"]))
        # Install result last. Roll back on a failed replacement, even on a read-only parent.
        paths=[p for _,p,_ in files]+[Path("result.json")]
        targets=[p for p in paths if (out/p).exists() or (out/p).is_symlink()]
        for p in paths:
            ensure((out/p).resolve().is_relative_to(out.resolve()) and not (out/p).is_symlink(),
                   "refuse linked destination")
        if targets:
            old=load(out/"result.json")
            same=all((out/p).is_file() and sha(out/p)==sha(stage/p) for p in paths)
            if same:return dict(response,unchanged=True)
            owned=bool(previous and old.get("case_id")==case["case_id"] and
                       previous.get("path")==str(out.resolve()) and
                       previous.get("files")=={p.relative_to(out).as_posix():sha(p) for p in out.rglob("*")
                          if p.is_file() and not p.is_relative_to(stage) and not p.is_symlink()})
            ensure(old.get("case_id")==case["case_id"] and str(old.get("status")).lower() in ("partial","incomplete","draft","pending")
                   and (done or owned),"existing delivery protected, use a fresh output directory")
            ensure(old.get("editable_source")==result["editable_source"] and (out/files[0][1]).is_file()
                   and (owned or sha(out/files[0][1])==files[0][2]),"different source protected, use a fresh output directory")
            if owned and old.get("export_artifact"):ensure(old.get("export_artifact")==result.get("export_artifact"),"keep previous complete set while render is unavailable")
            for src,p,h in files:
                if p in targets:
                    key="pptx_sha256" if src.endswith(".pptx") else "pdf_sha256"
                    ensure(sha(out/p)==old.get("compliance_checks",{}).get(key),"untracked artifact protected")
        backup=Path(tempfile.mkdtemp(dir=stage))
        installed=[]
        try:
            for p in paths:
                (out/p).parent.mkdir(parents=True,exist_ok=True)
                if p in targets:
                    (backup/p).parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(out/p,backup/p)
                os.replace(stage/p,out/p)
                installed.append(p)
            ensure(verify(out)==verification and load(out/"result.json")==delivered and
                   all(sha(out/p)==h for _,p,h in files),"delivery changed during handoff")
        except Exception:
            for p in reversed(installed):
                if p in targets:os.replace(backup/p,out/p)
                else:(out/p).unlink(missing_ok=True)
            raise
    return response


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan",type=Path)
    parser.add_argument("run",type=Path)
    parser.add_argument("case",type=Path,nargs="?")
    parser.add_argument("output",type=Path,nargs="?")
    parser.add_argument("--review",type=Path)
    parser.add_argument("--extra",type=Path)
    args=parser.parse_args()
    if args.output is None:
        res=summary(inspect(args.plan,args.run,args.case))
    else:
        res=deliver(args.plan,args.run,args.case,args.output,
                    load(args.review) if args.review else {},load(args.extra) if args.extra else {})
    print(json.dumps(res,ensure_ascii=False,indent=2))
