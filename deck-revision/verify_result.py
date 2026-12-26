"""Read-only checks on actual case and result. Does not write or guess any answer."""
import argparse
import json
import math
import zipfile
import xml.etree.ElementTree as ET
import hashlib
from posixpath import normpath
from pathlib import Path


def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d:
            raise ValueError("duplicate JSON key "+k)
        d[k]=v
    return d


def finite(v):
    x=float(v)
    if not math.isfinite(x):
        raise ValueError("invalid JSON number "+v)
    return x


def load(p):
    return json.loads(p.read_text(encoding="utf-8-sig"),object_pairs_hook=unique,
                      parse_constant=finite,parse_float=finite)


def figure_checks(checks,review,n):
    expected=[(f['id'],f['figure']['figure_id'],f['figure']['retain']) for f in checks.get('figures',[])
              if f['slide']==n and f['figure'].get('labels_by')=='visual']
    observed=review.get('figure_checks',[])
    if expected!=[(o['id'],o['figure'],o['retain']) for o in observed] or any(
            not isinstance(o.get('seen'),str) or not o['seen'].strip() for o in observed):
        raise ValueError(f"review original bitmap labels, axes and legend on slide {n}")


def verify_build(plan,native,meta,mapping,base):
    """Bind what survived in the saved package to the actual objects and reviewed paper regions."""
    from deck import ensure,sha
    plates=[]
    for n,(page,slide,record) in enumerate(zip(plan['pages'],native['pages'],mapping),1):
        objects={x["id"]:x for x in slide["shapes"]}
        changes=record['changes']['changes']
        ensure(len(changes)==len(page["items"])==len(set(x["id"] for x in changes)),f"object index differs on slide {n}")
        for spec,change in zip(page["items"],changes):
            obj=objects[change["id"]]
            # python-pptx reports a picture as a placeholder after reopening a bound picture.
            stable=lambda d:{k:v for k,v in d.items() if k!="type" or "image" not in d}
            ensure(stable(change)==stable(obj),f"saved object differs from index on slide {n}: {obj['id']}")
            if spec['kind']=='text':
                content=spec['text']
                if isinstance(content,list):content='\n'.join(t['text'] if isinstance(t,dict) else t for t in content)
                ensure(obj["text"].replace('\v','\n')==content.replace('\v','\n'),f"native text differs from plan on {n}")
            elif spec['kind']=='table':
                expected=[[str(c) for c in row] for row in spec["rows"]]
                ensure(obj["table"]==expected,f"native table differs from plan on {n}")
            elif spec['kind']=='paper_figure':
                ensure(not any(obj["crop"]),"additional image crop")
                plates.append(dict(slide=n,id=obj['id'],claim=page['claim'],source_sha256=sha(base/spec["file"]),
                                   picture_sha256=obj["image"],frame=obj["box"],figure=spec))
    ensure(meta.get("figures",[])==plates,"paper region index differs from native presentation")

def check_timing(pacing,mapping,native,plan=None):
    """Validate all pages, including older four-field timing records, against the native notes."""
    from deck import ensure,speaking_time
    ensure(isinstance(pacing,list) and len(pacing)==len(mapping)==len(native),
           "timing differs from the number of slides")
    old={"slide","budget","approx_speech_seconds","review_timing"}
    legacy=all(isinstance(p,dict) and set(p)==old for p in pacing)
    if plan is not None:
        ensure(len(plan["pages"])==len(mapping),"timing differs from the plan")
        ensure(not legacy or not plan.get("timing_schema"),"timing differs from the plan format")
    for i,(row,page,slide) in enumerate(zip(pacing,mapping,native),1):
        ensure(isinstance(row,dict),"timing differs on slide "+str(i))
        if plan is not None:
            origin=plan["pages"][i-1]
            ensure(origin["seconds"]==page['seconds'],"timing differs from the page budget")
            kept=plan["mode"]!="build" and "notes" not in origin
        else:
            kept=row.get("retained_notes",False)
        expected=speaking_time(i,page["seconds"],slide["notes"],kept)
        if legacy:expected={k:expected[k] for k in old}
        ensure(set(row)==set(expected) and all(type(row[k]) is type(v) and row[k]==v for k,v in expected.items()),
               "timing differs from the notes or page budgets on slide "+str(i))

def reconcile(data,case_file,root,plan_file=None):
    """Compare the actual native notes and, if supplied, frozen inputs to the public result."""
    from deck import inventory, norm, evidence, ensure, sha
    from brief import enforce
    from facts import evaluate
    native=inventory(root/data["editable_source"])
    mapping=data["content_map"]
    meta=data["compliance_checks"]
    ensure(isinstance(mapping,list) and len(mapping)==len(native["pages"]),"page mapping mismatch")
    ensure(all(type(p.get("seconds"))==int and p["seconds"]>0 for p in mapping),"invalid slide duration")
    ensure(sum(p["seconds"] for p in mapping)==meta["duration_seconds"],"duration mismatch")
    for page,slide in zip(mapping,native["pages"]):
        ensure(page["notes"]==slide["notes"],"native notes mismatch on page "+str(slide["page"]))
        ensure(page["layout"]==slide["layout"],"layout mismatch")
    if data["status"]=="completed":
        reviews=meta.get('page_review',[])
        ensure(meta.get("manual_visual_review")=="reviewed" and len(reviews)==len(mapping),"complete every page review first")
        for i,(record,manual) in enumerate(zip(mapping,reviews),1):
            ensure(manual.get('slide')==i and all(isinstance(manual.get(k),str) and manual[k].strip()
                   for k in ("visual","source_check","preservation")),f"missing manual check on page {i}")
            if 'numeric_trace' in record:
                ensure(record.get('review_record',{}).get('manual_checks')==manual,f"conflicting page review on {i}")
            figure_checks(meta,manual,i)
    if plan_file is None:
        check_timing(meta.get("pacing"),mapping,native["pages"])
        return
    plan=load(plan_file)
    base=plan_file.parent
    enforce(plan,base)
    if "bound_inputs" in plan:
        ensure(sha(case_file)==plan["bound_inputs"]["case"]["sha256"],"case contract changed")
    ensure(meta["plan_hash"]==hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest(),
           "result not based on this plan")
    ensure((data["case_id"],len(mapping),meta["duration_seconds"],meta["audience"],meta["mode"])==
           tuple(plan[k] for k in ("case_id","count","seconds","audience","mode")),"job mismatch")
    check_timing(meta.get("pacing"),mapping,native["pages"],plan)
    current=evidence(plan,base)
    ensure(meta["source_digests"]==[dict(slide=x["slide"],sha256=x["sha256"]) for x in current],
           "original source changed")
    ensure(sha(base/plan["template"])==meta["template_sha256"],"template changed")
    if "start" in plan:
        ensure(sha(base/plan["start"])==meta["start_sha256"],"starting deck changed")
    if plan["mode"]=="build":
        verify_build(plan,native,meta,mapping,base)
    if plan["mode"]=="build" and any(i.get("kind")=="chart" for p in plan["pages"] for i in p["items"]):
        from chart_check import inspect as native_charts
        from pptx import Presentation
        ensure(meta.get("native_charts")==native_charts(Presentation(str(root / data["editable_source"])),plan),"native chart records differ")
    if plan["mode"]=="transfer" or any(it.get("chart")=="interval" or it.get("interval_edits")
           for p in plan["pages"] for it in p.get("items",[])+p.get("edits",[])):
        from intervals import inspect as interval_report
        from pptx import Presentation
        ensure(meta.get("intervals",[])==interval_report(Presentation(str(root/data["editable_source"])),plan),"interval records differ")
    if plan["mode"]=="transfer":
        from edit_audit import audit_transfer
        actual=audit_transfer(base/plan['start'],root/data['editable_source'],plan,mapping,base/plan['template'])
        ensure(meta.get('differences')==actual and meta.get('before_pdf_sha256'),"transfer review mismatch")
    if plan["mode"]=="edit":
        from edit_audit import audit_scope
        audit_scope(base/plan["start"],root/data["editable_source"],plan["pages"])
    for i,(p,record,slide) in enumerate(zip(plan["pages"],mapping,native["pages"]),1):
        for field in ("claim","seconds","sources","role","measures","differences","table_anchor","reason","limitations","observations","interval_definitions","comparability"):
            ensure(p.get(field)==record.get(field),f"plan mismatch on page {i}: {field}")
        if plan.get('spoken_schema') or 'spoken_readings' in record:
            from spoken_readings import links
            ensure(record.get('spoken_readings')==links(p,slide),f"spoken readings differ on {i}")
        if plan.get('spoken_schema')==2 or 'table_readback' in record:
            from table_checks import inspect as compare_tables,prompts
            rows=compare_tables(p,slide)
            ensure(record.get('table_readback')==rows,f"table readings differ on {i}")
            signals=[x for x in record.get('screen_review',{}).get('review',[]) if
                x.get('check','').startswith('table_check_') or x.get('check') in ('check_adjacent_points','check_spoken_source')]
            ensure(signals==prompts(rows,record.get('spoken_readings',[])),f"reading prompts differ on {i}")
        if plan.get('lookup_schema') or 'rate_candidates' in record:
            from rate_locator import candidates
            ensure(record.get('rate_candidates')==candidates(slide),f"native table candidates differ on {i}")
        if "numeric_trace" in record:
            from readings import collect,percentage_gaps
            if "percentage_gaps" in record:
                ensure(record["percentage_gaps"]==percentage_gaps(p,slide),f"gap trace differs on {i}")
            ensure(record["numeric_trace"]==collect(p,slide),f"numeric trace differs on {i}")
        if "notes" in p: ensure(p["notes"]==slide["notes"],"notes disagree with plan")
        if data["status"]=="completed":
            ensure(not any(v["status"]=="conflict" for v in evaluate(p,slide,base=base)),f"measurement conflict on {i}")


def check(case_file,root,plan_file=None):
    case=load(case_file)
    result=load(root/"result.json")
    if not isinstance(result,dict) or result.get("case_id")!=case["case_id"]:
        raise ValueError("case_id mismatch")
    errors=[]
    notes=[]
    fingerprints={}
    counts={}
    def artifact(s,key):
        if not isinstance(s,str) or not s.strip():
            errors.append(key+" must be a file path")
            return
        p=(root/s).resolve()
        if not p.is_relative_to(root.resolve()) or not p.is_file() or not p.stat().st_size:
            errors.append(f"file missing, empty or outside delivery folder: {s}")
            return
        ext=p.suffix.lower()
        if key=="editable_source" and ext!=".pptx" or key=="export_artifact" and ext!=".pdf":
            errors.append(key+" unexpected artifact format")
            return
        fingerprints[str(p.relative_to(root.resolve()))]=hashlib.sha256(p.read_bytes()).hexdigest()
        if ext==".json":
            load(p)
        if ext==".svg":
            if ET.parse(p).getroot().tag.split("}")[-1]!="svg":
                errors.append("not an SVG "+key)
        if ext==".pdf":
            with p.open("rb") as f:
                if not f.read(8).startswith(b"%PDF-"):
                    errors.append("invalid PDF header "+key)
                    return
            try:
                from pypdf import PdfReader
            except ImportError:
                try:
                    import pymupdf
                except ImportError:
                    errors.append(key+" cannot check page count, install pypdf or PyMuPDF")
                else:
                    with pymupdf.open(p) as doc:
                        counts[key]=len(doc)
                        if not len(doc) or doc.needs_pass:
                            errors.append("inaccessible PDF "+key)
            else:
                counts[key]=len(PdfReader(str(p)).pages)
                if not counts[key]:
                    errors.append("empty PDF "+key)
        if ext==".pptx":
            if not zipfile.is_zipfile(p):
                errors.append("invalid PPTX container "+key)
                return
            with zipfile.ZipFile(p) as z:
                files=set(z.namelist())
                if z.testzip() or not {"ppt/presentation.xml","[Content_Types].xml"}<=files:
                    errors.append("corrupt PPTX "+key)
                else:
                    slides=ET.fromstring(z.read("ppt/presentation.xml")).findall(".//{*}sldId")
                    counts[key]=len(slides)
                    relfile="ppt/_rels/presentation.xml.rels"
                    if not slides or relfile not in files:
                        errors.append("empty presentation "+key)
                    else:
                        refs={r.get("Id"):r.get("Target","") for r in ET.fromstring(z.read(relfile))
                              if r.get("Type","").endswith("/slide") and r.get("TargetMode")!="External"}
                        for slide in slides:
                            rid=next((v for k,v in slide.attrib.items() if k.endswith("}id")),None)
                            ref=refs.get(rid,"")
                            part=normpath(ref.lstrip("/") if ref.startswith("/") else "ppt/"+ref)
                            if part not in files or ET.fromstring(z.read(part)).tag.split("}")[-1]!="sld":
                                errors.append("unreadable slide "+key)
                                break
        if ext in (".png",".jpg",".jpeg",".tiff",".tif"):
            try:
                from PIL import Image
            except ImportError:
                notes.append(f"{key} image decoder unavailable")
            else:
                with Image.open(p) as im:
                    im.load()
                    if im.format!={".png":"PNG",".jpg":"JPEG",".jpeg":"JPEG",".tif":"TIFF",".tiff":"TIFF"}[ext]:
                        errors.append(key+" image format mismatch")

    def fields(data,spec,path):
        if isinstance(spec,list):
            for item in spec:
                if isinstance(item,str) and item not in data:
                    errors.append("missing "+path+item)
                elif isinstance(item,str) and item in ("editable_source","export_artifact"):
                    artifact(data[item],path+item)
                elif isinstance(item,str) and item=="content_map" and (not isinstance(data[item],(list,dict)) or not data[item]):
                    errors.append("empty or invalid page evidence")
                elif isinstance(item,dict) and ("name" in item or "key" in item):
                    fields(data,{item.get("name",item.get("key")):item},path)
                elif not isinstance(item,str):
                    notes.append("inspect list clause "+repr(item)[:100])
            return
        if not isinstance(spec,dict):
            notes.append("inspect contract manually "+path)
            return
        schema=isinstance(spec.get("properties"),dict)
        if schema and spec.get("additionalProperties") is False:
            for extra in set(data)-set(spec["properties"]):
                errors.append("undeclared field "+path+extra)
        for name in spec.get("required",[]) if isinstance(spec.get("required"),list) else []:
            if name not in data:
                errors.append("missing "+path+name)
        for k,r in (spec["properties"] if schema else spec).items():
            if not schema and k in ("required","required_fields") and isinstance(r,list):
                fields(data,r,path)
                continue
            loc=path+k
            rule=r if isinstance(r,dict) else {"type":r} if isinstance(r,str) else {}
            if k not in data:
                if rule.get("required",not schema) is True:
                    errors.append("missing "+loc)
                continue
            value=data[k]
            kind=rule.get("type")
            types={"string":(str,),"array":(list,),"object":(dict,),"boolean":(bool,),
                   "number":(int,float),"integer":(int,),"null":(type(None),)}
            if isinstance(kind,list):
                choices=[v for v in kind if isinstance(v,str) and type(value) in types.get(v,())]
                if choices:
                    kind=choices[0]
                elif all(isinstance(t,str) and t in types for t in kind):
                    errors.append("wrong type "+loc)
                    continue
                elif len([x for x in kind if x!="null"])==1:
                    kind=next(x for x in kind if x!="null")
            if kind is None and "properties" in rule:
                kind="object"
            if "enum" in rule and value not in rule["enum"]:
                errors.append("unexpected enum "+loc)
            if "const" in rule and value!=rule["const"]:
                errors.append("unexpected constant "+loc)
            if kind in ("path","file","file_path"):
                if "value" in rule and value!=rule["value"]:
                    errors.append("wrong filename "+loc)
                artifact(value,loc)
                continue
            if isinstance(kind,str) and kind in types:
                if type(value) not in types[kind]:
                    errors.append("wrong type "+loc)
                elif kind=="object" and ("properties" in rule or "required" in rule):
                    if "properties" not in rule:
                        rule=dict(rule,properties={})
                    fields(value,rule,loc+".")
                elif kind=="array":
                    if not rule.get("minItems",0)<=len(value)<=rule.get("maxItems",math.inf):
                        errors.append("wrong array length "+loc)
                    if "items" in rule and isinstance(rule["items"],(str,dict)):
                        for i,entry in enumerate(value):
                            fields({"item":entry},{"item":rule["items"]},f"{loc}[{i}].")
                elif kind=="string":
                    if not rule.get("minLength",0)<=len(value)<=rule.get("maxLength",math.inf):
                        errors.append("wrong string length "+loc)
                    if rule.get("format") in ("path","file","file_path") or k in ("editable_source","export_artifact"):
                        artifact(value,loc)
                elif kind in ("number","integer"):
                    if not rule.get("minimum",-math.inf)<=value<=rule.get("maximum",math.inf):
                        errors.append("number out of range "+loc)
            else:
                notes.append("inspect field constraints "+loc)
    fields(result,case["output_contract"],"")
    for field in ("editable_source","export_artifact"):
        if field in result and field not in counts:
            artifact(result[field],field)
    n=counts.get("editable_source")
    public=set(("case_id","status","editable_source","export_artifact","content_map","compliance_checks","exceptions"))
    if public<=set(result):
        if result.get("status")=="partial" and not result.get("export_artifact"):
            errors.append("incomplete PDF export, keep the native draft and recover its renderer")
        if not isinstance(result.get("compliance_checks"),dict) or not result["compliance_checks"]:
            errors.append("missing compliance checks")
        if not case.get("case_id") or not isinstance(result.get("status"),str) or not result["status"].strip():
            errors.append("invalid case_id or status for seven-field delivery")
        if result.get("status")=="completed" and result.get("exceptions"):
            errors.append("unresolved exceptions in completed result")
        if not isinstance(result.get("exceptions"),list):
            errors.append("exceptions must be a list for this interface")
    if n and counts.get("export_artifact",n)!=n:
        errors.append("source and PDF page counts differ")
    mapping=result.get("content_map")
    if n and isinstance(mapping,list):
        if len(mapping)!=n or not all(isinstance(x,dict) and x for x in mapping):
            errors.append("incomplete content_map")
        elif any("slide" in x for x in mapping) and [x.get("slide") for x in mapping]!=list(range(1,n+1)):
            errors.append("content_map order or coverage mismatch")
        elif any("sources" in x or "claim" in x for x in mapping):
            for i,entry in enumerate(mapping,1):
                if not entry.get("sources") or not str(entry.get("claim") or "").strip():
                    errors.append("missing evidence or claim on page "+str(i))
    checks=result.get("compliance_checks")
    if isinstance(checks,dict):
        for name,field in [("editable_source","pptx_sha256"),("export_artifact","pdf_sha256")]:
            if field in checks and (not isinstance(result.get(name),str) or
                                    checks[field]!=fingerprints.get(result[name])):
                errors.append("stale "+field)
            if "export" in checks and (not isinstance(checks["export"],dict) or checks["export"].get(field)!=checks.get(field)):
                errors.append("stale export link "+field)
    if errors:
        raise ValueError(" | ".join(errors))
    if isinstance(checks,dict) and "plan_hash" in checks and "duration_seconds" in checks:
        reconcile(result,case_file,root,plan_file)
    elif plan_file is not None:
        raise ValueError("plan verification requires a generated proof index")
    return {"case_id":case["case_id"],"basic_checks":True,"manual_review":notes,"sha256":fingerprints}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("case",type=Path)
    p.add_argument("root",type=Path)
    p.add_argument("--plan",type=Path,help="also reread the source material and frozen work order")
    a=p.parse_args()
    print(json.dumps(check(a.case,a.root,a.plan),ensure_ascii=False))
