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


def check(case_file,root):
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
        if Path(s).is_absolute() or ".." in Path(s).parts or (root/s).is_symlink() or not p.is_relative_to(root.resolve()) or not p.is_file() or not p.stat().st_size:
            errors.append(f"file missing, empty or outside delivery folder: {s}")
            return
        ext=p.suffix.lower()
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
                    notes.append(key+" verify PDF pages with available renderer")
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
                elif isinstance(item,str) and item in ("editable_source","export_artifact") and isinstance(data[item],str):
                    artifact(data[item],path+item)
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
            if k in ("editable_source","export_artifact") and "value" in rule and rule["value"]!=value:
                errors.append("unexpected file name "+loc)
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
    cc=result.get("compliance_checks")
    cc=cc if isinstance(cc,dict) else {}
    status=str(result.get("status","")).lower()
    complete=status in ("complete","completed","success","locally_reviewed","ok","done","ready")
    for field,filename in (("pptx_sha256","editable_source"),("pdf_sha256","export_artifact")):
        digest=cc.get(field)
        if filename in result and filename not in counts and isinstance(result[filename],str):
            artifact(result[filename],filename)
        if digest and isinstance(result.get(filename),str):
            item=(root/result[filename]).resolve()
            if not item.is_relative_to(root.resolve()) or not item.is_file() or hashlib.sha256(item.read_bytes()).hexdigest()!=digest:
                errors.append("changed after export: "+filename)
    pages=counts.get("editable_source")
    if pages and counts.get("export_artifact",pages)!=pages:errors.append("PDF page count mismatch")
    if pages and cc.get("pages",pages)!=pages:errors.append("PPTX page count mismatch")
    if complete and not errors:
        from contract import assess, schema_fields
        rule=schema_fields(case["output_contract"]).get("compliance_checks")
        def allowed(rule,key):
            return not isinstance(rule,dict) or rule.get("additionalProperties") is not False or key in rule.get("properties",{})
        if result.get("exceptions"):errors.append("completed with unresolved exceptions")
        if allowed(case["output_contract"],"compliance_checks"):
            for field in ("pptx_sha256","pdf_sha256","review_record","export_pair_verified"):
                if allowed(rule,field) and not cc.get(field):errors.append("missing review evidence: "+field)
        review=cc.get("review_record")
        if isinstance(review,dict):
            sub=schema_fields(rule).get("review_record")
            for key in ("pptx_sha256","pdf_sha256"):
                if allowed(sub,key) and (not review.get(key) or
                     (key in cc and review.get(key)!=cc[key])):
                    errors.append("review hash mismatch: "+key)
            for key in ("visual","science","notes"):
                if allowed(sub,key) and review.get(key) is not True:errors.append("pending review: "+key)
            if review.get("blockers"):errors.append("unresolved review blockers")
        elif review is not None:errors.append("invalid review record")
        else:notes.append("review record outside closed schema, check original run")
        if pages and isinstance(result.get("content_map"),list):
            mapping=result["content_map"]
            if len(mapping)!=pages:errors.append("content_map length mismatch")
            if any(isinstance(m,dict) and ('claim_location' in m or 'slide_title' in m) for m in mapping):
                from deck import inventory,norm
                from meaning import point_record
                native=inventory(root/result["editable_source"])["pages"]
                for index,(m,slide) in enumerate(zip(mapping,native),1):
                    if not isinstance(m,dict):continue
                    if type(m.get('slide'))==int and m['slide']!=index:
                        errors.append(f"wrong slide index on slide {index}")
                    if 'notes' in m and isinstance(m['notes'],str) and norm(m['notes'])!=norm(slide['notes']):
                        errors.append(f"notes do not match slide {index}")
                    if 'slide_title' in m:
                        title=m['slide_title']
                        titled=[o for o in slide['shapes'] if o.get('name')=='Title']
                        if not isinstance(title,str) or not norm(title) or not any(
                                norm(o.get('text',''))==norm(title) for o in (titled or slide['shapes'])):
                            errors.append(f"slide_title does not match slide {index}")
                    if 'claim_location' not in m:continue
                    loc=m['claim_location']
                    if not isinstance(loc,dict):
                        errors.append(f"invalid claim location on slide {index}")
                        continue
                    if 'claim' not in m:continue
                    seen=point_record({'point':m['claim']},slide)
                    if not seen or seen.get('error') or any(k in loc and loc[k]!=seen[k] for k in ('on_screen','in_talk')):
                        errors.append(f"claim does not match slide {index}")
                    refs=loc.get('source_indices')
                    if 'sources' in m and 'source_indices' in loc and (not isinstance(m['sources'],list) or not isinstance(refs,list) or not refs or
                        not all(type(j)==int and 1<=j<=len(m['sources']) for j in refs)):
                        errors.append(f"invalid source for claim on slide {index}")
            if all(isinstance(x,dict) and type(x.get("seconds")) in (int,float) for x in mapping):
                seconds=sum(x["seconds"] for x in mapping)
                if cc.get("duration_seconds",seconds)!=seconds:errors.append("duration mismatch")
        if isinstance(cc.get("ticket"),dict):
            from contract import ticket
            current=ticket(case_file)
            if all(k in cc for k in ("pages","duration_seconds","audience","template_sha256","evidence_sha256")):
                report=assess(case_file,cc,root/result["editable_source"] if pages else None)
                errors.extend(report["conflicts"])
            else:notes.append("compare omitted constraints with original run")
            for key in ("case_sha256","task_sha256"):
                if key in cc["ticket"] and cc["ticket"][key]!=current.get(key):
                    errors.append("changed ticket: "+key)
        else:notes.append("compare ticket with original run")
    if errors:
        raise ValueError(" | ".join(errors))
    return {"case_id":case["case_id"],"basic_checks":True,"manual_review":notes,"sha256":fingerprints}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("case",type=Path)
    p.add_argument("root",type=Path)
    a=p.parse_args()
    print(json.dumps(check(a.case,a.root),ensure_ascii=False))
