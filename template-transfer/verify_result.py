"""Read-only checks on actual case and result. Does not write or guess any answer."""
import argparse
import json
import math
import zipfile
import xml.etree.ElementTree as ET
import hashlib
from posixpath import normpath
from pathlib import Path
from contract import preflight,keep,rule,project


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


def changes_match(mode,page,pg,record,index):
    if not isinstance(record,dict) or record.get('page')!=index or not isinstance(record.get('changes'),list):
        raise ValueError(f'page {index}: missing object changes')
    items=record['changes']
    shapes={s['id']:s for s in pg['shapes']}
    if mode=='transfer':
        expected=page['map']
        if sorted(m['source_id'] for m in items)!=sorted(map(int,expected)):
            raise ValueError(f'page {index}: incomplete transfer')
        ids=[m['target_id'] for m in items]
        if 'number_field' in page or 'number_field' in record:
            meta=record.get('number_field') or {}
            opt=page.get('number_field') or {}
            field=shapes.get(meta.get('id'))
            if (not field or not field.get('placeholder','').startswith('SLIDE_NUMBER') or meta['id'] in ids or
                field.get('text')!=opt.get('text') or field.get('slot')!=opt.get('slot') or
                any(meta.get(k)!=field.get(k) for k in ('box','slot','text'))):
                raise ValueError(f'page {index}: incorrect target slide number')
        for m in items:
            s=shapes.get(m['target_id'])
            if (not s or m['destination']!=expected[str(m['source_id'])] or
                m['actual_box']!=s['box'] or m['bound_slot']!=s.get('slot')):
                raise ValueError(f'page {index}: incorrect transfer target')
    elif mode=='build':
        ids=[m.get('id') for m in items]
        if len(items)!=len(page['items']) or any(k not in shapes for k in ids):
            raise ValueError(f'page {index}: missing or unknown object')
        if any(shapes[k].get('text')!=m.get('text') or shapes[k].get('name')!=m.get('name') for k,m in zip(ids,items)):
            raise ValueError(f'page {index}: wrong object binding')
    else:
        ids=[m['after']['id'] for m in items]
        if ids!=[op['id'] for op in page.get('edits',[])] or any(k not in shapes for k in ids):
            raise ValueError(f'page {index}: edit target mismatch')
    if any(type(k)!=int for k in ids) or mode!='edit' and len(set(ids))!=len(ids):
        raise ValueError(f'page {index}: bad object IDs')


def consistency(data,root,plan_path=None,schema=None,cache=None):
    from deck import extract,norm,sha,load,inventory
    from evidence import VAL,dec,citations
    from facts import check as observations
    from render_check import read_pages,locators as delivered_sources
    schema=schema or {}
    row_spec=rule(schema,'content_map').get('items',{})
    if not isinstance(row_spec,dict):row_spec={}
    check_spec=rule(schema,'compliance_checks')
    checks=data.get('compliance_checks',{})
    done=data.get('status')=='completed'
    if data.get('status') not in ('partial','completed'):raise ValueError('unknown status')
    if not isinstance(checks,dict):raise ValueError('invalid compliance checks')
    def expect(k,value):
        if keep(schema,'compliance_checks') and keep(check_spec,k) and checks.get(k)!=value:
            raise ValueError('incorrect compliance_checks.'+k)
    rows=data.get("content_map")
    if not isinstance(rows,list) or not rows or not all(isinstance(r,dict) and 'slide' in r for r in rows):
        raise ValueError('incomplete content map')
    expect('pages',len(rows))
    visual=checks.get('manual_visual_review')
    if not done and visual=='reviewed':
        notes=checks.get('page_review')
        if keep(check_spec,'page_review') and (not isinstance(notes,list) or len(notes)!=len(rows) or
                not all(isinstance(s,str) and s.strip() for s in notes)):
            raise ValueError('incomplete visual review')
        expect('export_binding','verified')
    else:expect('manual_visual_review','reviewed' if done else 'pending')
    if done:
        expect('export_binding','verified')
        if data.get('exceptions') or checks.get('rotated_text_pending') or checks.get('visual_labels_pending'):raise ValueError('unresolved exceptions')
        if keep(schema,'compliance_checks') and keep(check_spec,'page_review'):
            notes=checks.get('page_review')
            if not isinstance(notes,list) or len(notes)!=len(rows) or not all(isinstance(n,str) and n.strip() for n in notes):
                raise ValueError('incomplete page review')
    plan=load(plan_path) if plan_path else None
    refs=plan_path.parent if plan_path else root
    if plan:
        import hashlib
        digest=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()
        expect('plan_sha256',digest)
        expect('template_sha256',sha(refs/plan['template']))
        if plan['mode']!='build':expect('input_sha256',sha(refs/plan['start']))
        expect('duration_seconds',plan['seconds'])
        import slide_guard
        labels=slide_guard.label_checks(plan)
        if labels and keep(schema,'compliance_checks'):
            if done and keep(check_spec,'visual_labels_reviewed'):
                slide_guard.verify_labels(labels,checks.get('visual_labels_reviewed'))
            if not done:expect('visual_labels_pending',labels)
    if any(type(r['slide'])!=int or r['slide']!=j for j,r in enumerate(rows,1)):raise ValueError('incomplete or duplicate page index')
    clocks=[r.get('seconds') for r in rows]
    amount=plan['seconds'] if plan else (data.get('compliance_checks') or {}).get('duration_seconds')
    if keep(row_spec,'seconds') and amount is not None and (not all(type(t)==int and t>0 for t in clocks) or sum(clocks)!=amount):
        raise ValueError('duration mismatch')
    docs={}
    if cache is None:cache={}
    # A cache is local to one finish call. Rehash each readback before reusing a parse.
    def readback(path,kind,parse):
        digest=sha(path)
        if (kind,digest) not in cache:cache[kind,digest]=parse(path)
        return cache[kind,digest],digest
    source=data.get("editable_source")
    pages=None
    if isinstance(source,str) and source.lower().endswith('.pptx'):
        file=(root/source).resolve()
        if not file.is_relative_to(root.resolve()):raise ValueError('source path outside delivery')
        pages,pptx_digest=readback(file,'pptx',lambda p:inventory(p)['pages'])
        if len(pages)!=len(rows):raise ValueError("wrong content_map length")
    if plan and (len(rows)!=plan['count'] or data['case_id']!=plan['case_id']):raise ValueError("wrong case/plan")
    rendered,pdf_digest=readback(root/data['export_artifact'],'pdf',lambda p:list(read_pages(p)))
    if len(rendered)!=len(rows):raise ValueError('wrong PDF page count')
    expect('fonts',sorted({s[4] for p in rendered for s in p[3] if s[4]}))
    expect('pptx_sha256',pptx_digest)
    expect('pdf_sha256',pdf_digest)
    for i,row in enumerate(rows):
        if plan:
            page=plan['pages'][i]
            expected=project(dict(sources=delivered_sources(plan,page),claim=page['claim'],seconds=page['seconds'],
                               visible_anchors=page.get('must_show',[])),row_spec)
            for k,v in expected.items():
                if row.get(k)!=v:raise ValueError(f"page {i+1}: plan mismatch {k}")
            if keep(row_spec,'changes'):changes_match(plan['mode'],page,pages[i],row.get('changes'),i+1)
        locators=page['sources'] if plan else row.get('sources')
        if not locators:raise ValueError('missing page evidence')
        texts=[]
        contexts=[]
        for n,a in enumerate(locators):
            if not isinstance(a,dict) or not all(k in a for k in ('file','quote','page')):
                if plan:raise ValueError("missing locator details")
                continue
            p=(refs/a['file']).resolve()
            if not plan and not p.is_relative_to(root.resolve()):raise ValueError('external evidence needs --plan')
            if not p.is_file():raise ValueError(f"page {i+1}: unknown evidence file")
            if p not in docs:docs[p]=readback(p,p,extract)
            doc,digest=docs[p]
            if type(a['page'])!=int or not 1<=a['page']<=len(doc) or not norm(a['quote']) or norm(a['quote']) not in norm(doc[a['page']-1]):
                raise ValueError(f"page {i+1}: wrong source locator")
            if 'provenance' in row and row['provenance'][n]!=digest:raise ValueError("evidence digest mismatch")
            texts.append(a['quote'])
            contexts.append(doc[a['page']-1])
        if pages:
            pg=pages[i]
            if done:
                # Alternate reading order is admissible only with the exact source text in its own measured frame.
                for anchor in row.get('visible_anchors',[]):
                    value=norm(anchor)
                    if not value:raise ValueError('empty PDF anchor')
                    if value in norm(rendered[i][2]):continue
                    from render_check import positioned_words,frame_words
                    lines,_=readback(root/data['export_artifact'],'words',lambda f:positioned_words(f,len(rows)))
                    if not any(s.get('box') and not s.get('rotation') and value in norm(s.get('text','')) and
                               norm(frame_words(lines[i],s['box']))==norm(s['text']) for s in pg['shapes']):
                        raise ValueError('absent PDF anchor')
            if 'notes' in row and row['notes']!=pg['notes']:raise ValueError("stale notes")
            if 'layout' in row and row['layout']!=pg['layout']:raise ValueError("wrong slide layout")
            if not plan and texts:
                support=' '.join(texts+[pg['notes']]+[s.get('text','') for s in pg['shapes']])
                numbers={dec(m[1]) for m in VAL.finditer(support)}
                if any(dec(m[1]) not in numbers for m in VAL.finditer(row.get('claim',''))):
                    raise ValueError("unsupported numeric claim")
            if plan:
                facts=[dict(slide=i+1,**v) for v in [*citations(page,pg),*observations(page,pg,contexts)]]
                def ordered(values):
                    return sorted(json.dumps(v,sort_keys=True) for v in values)
                if keep(row_spec,'fact_checks') and ordered(row.get('fact_checks',[None]))!=ordered(project(facts,rule(row_spec,'fact_checks'))):
                    raise ValueError(f'page {i+1}: stale or missing fact checks')
                if done and any(v['status']=='conflict' for v in facts):raise ValueError("unresolved factual conflict")

def check(case_file,root,plan_path=None,*,cache=None):
    info=preflight(case_file)
    result=load(root/"result.json")
    if not isinstance(result,dict) or result.get("case_id")!=info["case_id"]:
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
    fields(result,info['schema'],"")
    schema=dict(info['schema'],properties={k:rule(info['schema'],name) for k,name in info['fields'].items()})
    result={k:result[name] for k,name in info['fields'].items() if name in result}
    for k,n in info['files'].items():
        if result.get(k)!=n:errors.append("wrong filename "+k)
        elif n not in fingerprints:artifact(n,k)
    checks=result.get("compliance_checks")
    if isinstance(checks,dict):
        for k in ('renderer','template_sha256','input_sha256','fonts','duration_seconds','plan_sha256','pptx_sha256','pdf_sha256'):
            if k in checks and k in result and checks[k]!=result[k]:
                errors.append("inconsistent "+k)
        for key,artifact_key in (("pptx_sha256","editable_source"),("pdf_sha256","export_artifact")):
            rel=result.get(artifact_key)
            if key in checks and isinstance(rel,str) and fingerprints.get(Path(rel).as_posix())!=checks[key]:
                errors.append("artifact digest mismatch "+artifact_key)
        if checks.get("export_binding")=="mismatch":
            errors.append("stale export binding")
    if errors:
        raise ValueError(" | ".join(errors))
    consistency(result,root,plan_path,schema,cache)
    return {"case_id":info["case_id"],"basic_checks":True,"manual_review":notes,"sha256":fingerprints}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("case",type=Path)
    p.add_argument("root",type=Path)
    p.add_argument("--plan",type=Path)
    a=p.parse_args()
    print(json.dumps(check(a.case,a.root,a.plan),ensure_ascii=False))
