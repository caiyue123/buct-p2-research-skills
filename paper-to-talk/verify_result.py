"""Read-only checks on actual case and result. Does not write or guess any answer."""
import argparse
import json
import math
import zipfile
import xml.etree.ElementTree as ET
import hashlib
import logging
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


def records(mapping):
    return [hashlib.sha256(json.dumps(page,ensure_ascii=False,sort_keys=True,
            separators=(',',':')).encode('utf8')).hexdigest() for page in mapping]


def read_back(case_file,cc,mapping,native,errors,notes):
    """Recheck the unmodified source and the editable file, even for an unsigned legacy map."""
    from contract import ticket
    from deck import norm,extract,sha
    from meaning import speech_only
    spec=ticket(case_file)
    if 'page_records' in cc:
        before=cc['page_records']
        after=records(mapping)
        if before!=after:
            changed=[i for i,h in enumerate(after,1) if not isinstance(before,list) or i>len(before) or before[i-1]!=h]
            errors.append('changed page records: '+str(changed))
    case_dir=case_file.resolve().parent
    assigned=spec.get('files',{}).get('paper')
    known=(case_dir/assigned['file']).resolve() if assigned else None
    source_files={r.get('locator'):r for r in cc.get('source_files',[]) if isinstance(r,dict)}
    docs={}
    rows={}
    def original(loc):
        if loc in docs:return docs[loc]
        if loc in source_files:
            item=source_files[loc]
            p=(case_dir/item['case_path']).resolve()
            if p!=known and not p.is_relative_to(case_dir):
                notes.append('verify external paper in authoring workspace: '+p.name)
                docs[loc]=None
                return None
            if not p.is_file() or p.suffix.lower() not in ('.pdf','.md','.txt') or sha(p)!=item['sha256'] or (
                    cc.get('evidence_sha256') and item['sha256'] not in cc['evidence_sha256']):
                errors.append('changed source: '+p.name)
                docs[loc]=None
                return None
        elif source_files:
            errors.append('unknown source in page map: '+str(loc))
            return None
        elif known and Path(loc).name==known.name:
            p=known
        elif known and len(cc.get('evidence_sha256',[]))==1:
            errors.append('wrong paper name: '+str(loc))
            return None
        else:
            notes.append('legacy locator needs original working folder: '+str(loc))
            docs[loc]=None
            return None
        raw=extract(p)
        docs[loc]=[norm(s) for s in raw]
        rows[loc]=[[norm(s) for s in t.splitlines() if s.strip()] for t in raw]
        return docs[loc]
    for i,(row,page) in enumerate(zip(mapping,native),1):
        if not isinstance(row,dict):continue
        def problem(msg):errors.append(f'slide {i}: {msg}')
        if 'layout' in row and row['layout']!=page['layout']:problem('wrong layout')
        if 'notes' in row and norm(row['notes'])!=norm(page['notes']):problem('wrong notes')
        refs=row.get('sources',[])
        if 'sources' in row and not refs:problem('missing sources')
        if any(isinstance(z,dict) and 'display_columns' in z for z in refs):
            from podium import bind_rows
            tables=[o['table'] for o in page['shapes'] if 'table' in o]
            if len(tables)!=1 or bind_rows(tables[0],refs)['issues']:problem('joined column sources differ from the native table')
        if any(isinstance(r,dict) and 'printed_labels' in r for r in refs):
            from podium import bind_rows,check_printed
            tables=[o['table'] for o in page['shapes'] if 'table' in o]
            if len(tables)!=1 or bind_rows(tables[0],refs)['issues']:problem('figure labels differ from the native table')
            meta=row.get('talk') or {}
            ev=meta.get('evidence') if isinstance(meta,dict) else None
            if ev and not isinstance(ev,dict):problem('invalid figure evidence')
            panels=ev.get('panels',[]) if isinstance(ev,dict) and ev else None
            for issue in check_printed(refs,panels,page['shapes']):problem(issue)
            for r in refs:
                if 'printed_labels' not in r:continue
                x=r['printed_labels']
                if not isinstance(x,dict):continue
                if known and sha(known)!=x.get('paper_sha256'):problem('wrong PDF for manually read labels')
                notes.append(f"slide {i}, PDF p.{r.get('page')}: check manually copied labels {x.get('values')} against {x.get('figure_id')}")
        originals={}
        for j,r in enumerate(refs,1):
            if not isinstance(r,dict) or not {'file','page','quote'}<=r.keys():continue
            if not isinstance(r['file'],str) or not isinstance(r['quote'],str):
                problem(f'invalid source {j}')
                continue
            if r.get('graph_estimates'):
                from podium import estimate_check
                for c,x in r['graph_estimates'].items():
                    if not str(c).isdigit() or not 0<int(c)<len(r.get('display_cells',[])) or not estimate_check(x,r,int(c)):
                        problem('invalid plot estimate')
                    elif known and sha(known)!=x['paper_sha256']:problem('wrong PDF for plot estimate')
                    elif not any(z.get('page')==x['page'] and z.get('quote')==x['caption'] and z.get('file')==r['file'] for z in refs):problem('missing caption for plot estimate')
                    else:notes.append(f"slide {i}, PDF p.{x['page']}: verify graph estimate {x['value']} ({x['row']}, {x['header']})")
            if r.get('symbol_checks'):
                from podium import symbol_check
                for c,x in r['symbol_checks'].items():
                    if not str(c).isdigit() or not 0<int(c)<len(r.get('display_cells',[])) or not symbol_check(x,r,int(c)):
                        problem('invalid symbol transcription')
                    elif known and sha(known)!=x['paper_sha256']:problem('wrong PDF for symbol transcription')
                    else:notes.append(f"slide {i}, PDF p.{r['page']}: recheck printed symbol {x['printed']} against {x['raw']}")
            doc=original(r['file'])
            if doc is None:continue
            n=r['page']
            if type(n)!=int or n<1 or n>len(doc) or not norm(r['quote']) or norm(r['quote']) not in doc[n-1]:
                problem(f'quote {j} not found at {r["file"]} p.{n}')
                continue
            originals.setdefault(n,[]).append(doc[n-1])
            if 'lines' in r:
                span=r['lines']
                lines=rows[r['file']][n-1]
                if not isinstance(span,list) or len(span)!=2 or not all(type(v)==int for v in span) or not (
                        1<=span[0]<=span[1]<=len(lines)):
                    problem(f'invalid line range in quote {j} on p.{n}')
                elif norm(r['quote']) not in ''.join(lines[span[0]-1:span[1]]):
                    notes.append(f'slide {i}: literal quote {j} found on p.{n}, check extractor line breaks')
        claimed=row.get('changes',{})
        shapes={s['id']:s for s in page['shapes']}
        for obj in claimed.get('changes',[]) if isinstance(claimed,dict) else []:
            if not isinstance(obj,dict) or 'id' not in obj:continue
            actual=shapes.get(obj['id'],{})
            for k in ('image','text','table','name','slot'):
                if k in obj and obj[k]!=actual.get(k):problem(f'wrong {k} for native object {obj["id"]}')
        talk=row.get('talk') or {}
        if not isinstance(talk,dict):continue
        credit=talk.get('credit')
        if credit and norm(credit) not in norm(' '.join(s.get('text','') for s in page['shapes'])):
            problem('credit does not match editable slide')
        if credit and norm(credit) not in norm(page['notes']):
            problem('credit missing from speaker notes')
        if 'cue' in talk and norm(talk['cue'])!=norm(speech_only(page['notes'])):
            # Extra lines supplied by the speaker (e.g., full bibliographic details) may follow the cue.
            if not norm(page['notes']).startswith(norm(talk['cue'])):problem('wrong speaker cue')
        for q in talk.get('qa') or []:
            if norm(q) not in norm(page['notes']):problem('Q&A missing from speaker notes')
        ev=talk.get('evidence') or {}
        if not isinstance(ev,dict):continue
        panels=ev.get('panels')
        if not isinstance(panels,list):panels=[]
        for fig in [ev,*panels]:
            if not isinstance(fig,dict) or fig.get('kind')!='paper_figure':continue
            if 'clip_pt' in fig:
                clip=fig['clip_pt']
                if not isinstance(clip,list) or len(clip)!=4 or not all(
                        type(v) in (int,float) and math.isfinite(v) for v in clip) or min(clip[:2])<0 or min(clip[2:])<=0:
                    problem('invalid source crop')
            if fig.get('equation_number'):continue
            number=fig.get('figure') or fig.get('figure_id')
            if not number:continue
            from deck import visible_figure
            if not visible_figure({'figure_id':number},page['shapes']):
                notes.append(f'slide {i}: confirm figure identifier {number} on the actual slide')
            if 'page' in fig and refs and not any(isinstance(r,dict) and r.get('page')==fig['page'] for r in refs):
                problem('missing source for figure')
            caption=fig.get('caption_key') or fig.get('condition','')
            sources=originals.get(fig.get('page'),[])
            if caption and sources:
                from originals import FIG
                # A figure label can be followed by a descriptive gloss. Only a verbatim
                # source fragment has a literal-match requirement, not an author's gloss.
                if FIG.match(str(caption).strip()) and not any(norm(caption) in s for s in sources):
                    notes.append(f'slide {i}: inspect figure caption against p.{fig["page"]} for {number}')
        native_table=ev.get('native_table')
        if isinstance(native_table,dict) and 'headers' in native_table and 'rows' in native_table and all(
            isinstance(r,dict) and 'label' in r and 'cells' in r for r in native_table['rows']):
            table=[native_table['headers']]+[[r['label'],*r['cells']] for r in native_table['rows']]
            if not any(s.get('table')==table for s in page['shapes']):problem('map differs from visible table')
            if ev.get('difference'):
                from table_voice import audit_difference
                for item in audit_difference(table,ev['difference']):problem(item)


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
                if key=='visual' and review.get('method')=='text-and-geometry' and review.get('geometry') is True:continue
                if allowed(sub,key) and review.get(key) is not True:errors.append("pending review: "+key)
            if review.get("blockers"):errors.append("unresolved review blockers")
        elif review is not None:errors.append("invalid review record")
        else:notes.append("review record outside closed schema, check original run")
        if pages and isinstance(result.get("content_map"),list):
            mapping=result["content_map"]
            if len(mapping)!=pages:errors.append("content_map length mismatch")
            from deck import inventory,norm
            native=inventory(root/result["editable_source"])["pages"]
            read_back(case_file,cc,mapping,native,errors,notes)
            if cc.get('readback') or cc.get('reproduction'):
                from reproduce import check_portable
                check_portable(cc,mapping,native,errors,case_file)
            if any(isinstance(m,dict) and ('claim_location' in m or 'slide_title' in m) for m in mapping):
                from meaning import point_record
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
            if current.get('starting_deck') and isinstance(cc.get('brief'),dict) and cc['brief'].get('revision'):
                if cc.get('ticket',{}).get('starting_deck')!=current['starting_deck'] or not cc['brief']['revision'].get('starting_deck'):
                    errors.append('changed adaptation record for starting deck')
            if all(k in cc for k in ("pages","duration_seconds","audience","template_sha256","evidence_sha256")):
                report=assess(case_file,cc,root/result["editable_source"] if pages else None)
                errors.extend(report["conflicts"])
            else:notes.append("compare omitted constraints with original run")
            for key in ("case_sha256","task_sha256","attachments"):
                if key in cc["ticket"] and cc["ticket"][key]!=current.get(key):
                    errors.append("changed ticket: "+key)
        else:notes.append("compare ticket with original run")
    if errors:
        raise ValueError(" | ".join(errors))
    return {"case_id":case["case_id"],"basic_checks":True,"manual_review":notes,"sha256":fingerprints}


if __name__=="__main__":
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    p=argparse.ArgumentParser()
    p.add_argument("case",type=Path)
    p.add_argument("root",type=Path)
    a=p.parse_args()
    print(json.dumps(check(a.case,a.root),ensure_ascii=False))
