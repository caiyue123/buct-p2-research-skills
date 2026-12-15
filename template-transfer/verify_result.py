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


def consistency(data,root,plan_path=None):
    from deck import extract,norm,sha,load,inventory
    from evidence import VAL,dec
    from facts import check as observations
    rows=data.get("content_map")
    if not isinstance(rows,list) or not rows or not all(isinstance(r,dict) and 'slide' in r for r in rows):return
    plan=load(plan_path) if plan_path else None
    refs=plan_path.parent if plan_path else root
    if plan:
        import hashlib
        digest=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()
        if (data.get("compliance_checks") or {}).get("plan_sha256",digest)!=digest:raise ValueError("stale plan")
    if any(type(r['slide'])!=int or r['slide']!=j for j,r in enumerate(rows,1)):raise ValueError('incomplete or duplicate page index')
    clocks=[r.get('seconds') for r in rows]
    amount=plan['seconds'] if plan else (data.get('compliance_checks') or {}).get('duration_seconds')
    if amount is not None and (not all(type(t)==int and t>0 for t in clocks) or sum(clocks)!=amount):
        raise ValueError('duration mismatch')
    docs={}
    source=data.get("editable_source")
    pages=None
    if isinstance(source,str) and source.lower().endswith('.pptx'):
        file=(root/source).resolve()
        if not file.is_relative_to(root.resolve()):raise ValueError('source path outside delivery')
        pages=inventory(file)['pages']
        if len(pages)!=len(rows):raise ValueError("wrong content_map length")
    if plan and (len(rows)!=plan['count'] or data['case_id']!=plan['case_id']):raise ValueError("wrong case/plan")
    for i,row in enumerate(rows):
        if plan:
            for k in ('sources','claim','seconds'):
                if row.get(k)!=plan['pages'][i].get(k):raise ValueError(f"page {i+1}: plan mismatch {k}")
        if not row.get('sources'):raise ValueError('missing page evidence')
        texts=[]
        for n,a in enumerate(row['sources']):
            if not isinstance(a,dict) or not all(k in a for k in ('file','quote','page')):
                if plan:raise ValueError("missing locator details")
                continue
            p=(refs/a['file']).resolve()
            if not plan and not p.is_relative_to(root.resolve()):raise ValueError('external evidence needs --plan')
            if not p.is_file():raise ValueError(f"page {i+1}: unknown evidence file")
            if p not in docs:docs[p]=(extract(p),sha(p))
            doc,digest=docs[p]
            if type(a['page'])!=int or not 1<=a['page']<=len(doc) or not norm(a['quote']) or norm(a['quote']) not in norm(doc[a['page']-1]):
                raise ValueError(f"page {i+1}: wrong source locator")
            if 'provenance' in row and row['provenance'][n]!=digest:raise ValueError("evidence digest mismatch")
            texts.append(a['quote'])
        if pages:
            pg=pages[i]
            if 'notes' in row and row['notes']!=pg['notes']:raise ValueError("stale notes")
            if 'layout' in row and row['layout']!=pg['layout']:raise ValueError("wrong slide layout")
            if not plan and texts:
                support=' '.join(texts+[pg['notes']]+[s.get('text','') for s in pg['shapes']])
                numbers={dec(m[1]) for m in VAL.finditer(support)}
                if any(dec(m[1]) not in numbers for m in VAL.finditer(row.get('claim',''))):
                    raise ValueError("unsupported numeric claim")
            if plan and data.get("status")=="completed" and any(v['status']=='conflict' for v in observations(plan['pages'][i],pg)):
                raise ValueError("unresolved factual conflict")

def check(case_file,root,plan_path=None):
    case=load(case_file)
    result=load(root/"result.json")
    if not isinstance(result,dict) or result.get("case_id")!=case["case_id"]:
        raise ValueError("case_id mismatch")
    errors=[]
    notes=[]
    fingerprints={}
    def artifact(s,key):
        if not isinstance(s,str) or not s.strip():
            errors.append(key+" must be a file path")
            return
        p=(root/s).resolve()
        if not p.is_relative_to(root.resolve()) or not p.is_file() or not p.stat().st_size:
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
                        if not len(doc) or doc.needs_pass:
                            errors.append("inaccessible PDF "+key)
            else:
                if not len(PdfReader(str(p)).pages):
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
    checks=result.get("compliance_checks")
    if isinstance(checks,dict):
        for key,artifact_key in (("pptx_sha256","editable_source"),("pdf_sha256","export_artifact")):
            rel=result.get(artifact_key)
            if key in checks and isinstance(rel,str) and fingerprints.get(Path(rel).as_posix())!=checks[key]:
                errors.append("artifact digest mismatch "+artifact_key)
        if checks.get("export_binding")=="mismatch":
            errors.append("stale export binding")
    if errors:
        raise ValueError(" | ".join(errors))
    consistency(result,root,plan_path)
    return {"case_id":case["case_id"],"basic_checks":True,"manual_review":notes,"sha256":fingerprints}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("case",type=Path)
    p.add_argument("root",type=Path)
    p.add_argument("--plan",type=Path)
    a=p.parse_args()
    print(json.dumps(check(a.case,a.root,a.plan),ensure_ascii=False))
