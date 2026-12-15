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


def pair_check(root,result,explicit=None):
    """Compare actual SVG content against the delivered PNG; metadata alone is insufficient."""
    from tempfile import TemporaryDirectory
    pairs=set()
    referenced={".svg":set(),".png":set()}
    def collect(x):
        if isinstance(x,dict):
            sv=[v for v in x.values() if isinstance(v,str) and v.lower().endswith(".svg")]
            pn=[v for v in x.values() if isinstance(v,str) and v.lower().endswith(".png")]
            if len(sv)==len(pn)==1:
                pairs.add((sv[0],pn[0]))
            for child in x.values(): collect(child)
        elif isinstance(x,list):
            for child in x: collect(child)
        elif isinstance(x,str) and x.lower().endswith((".svg",".png")):
            referenced[Path(x).suffix.lower()].add(x)
    collect(result)
    for svg in referenced[".svg"]:
        same=[p for p in referenced[".png"] if Path(p).with_suffix("")==Path(svg).with_suffix("")]
        if len(same)==1:
            pairs.add((svg,same[0]))
    if explicit is not None:
        pairs.update((p["svg"],p["png"]) for p in explicit)
    paired={a for a,b in pairs}|{b for a,b in pairs}
    missing=sorted((referenced[".svg"]|referenced[".png"])-paired)
    if not pairs:
        return [],missing
    from PIL import Image,ImageChops
    import series
    checked=[]
    root=root.resolve()
    with TemporaryDirectory() as tmp:
        ref=Path(tmp)/"proof.png"
        for a,b in sorted(pairs):
            svg,png=(root/a).resolve(),(root/b).resolve()
            if not all(x.is_relative_to(root) and x.is_file() for x in [svg,png]):
                raise ValueError(f"missing or outside delivery: {a}, {b}")
            series.tree(svg)
            meta=series.render(svg,ref)
            with Image.open(ref) as proof,Image.open(png) as observed:
                if observed.format!="PNG":
                    raise ValueError("expected PNG "+b)
                if abs(observed.width*proof.height-observed.height*proof.width)>max(proof.size):
                    raise ValueError(f"preview orientation/aspect mismatch for {a}: {b}")
                def white(im):
                    return Image.alpha_composite(Image.new("RGBA",im.size,"white"),im.convert("RGBA")).convert("RGB")
                actual=white(observed)
                expected=white(proof)
                if actual.size!=expected.size:
                    scaled=Path(tmp)/"scaled.png"
                    series.render(svg,scaled,zoom=2*observed.width/proof.width)
                    with Image.open(scaled) as im:
                        expected=white(im)
                    if actual.size!=expected.size:
                        raise ValueError(f"cannot reproduce exact preview dimensions for {a}: {b}")
                delta=ImageChops.difference(actual,expected)
                if delta.getbbox():
                    raise ValueError(f"preview pixels differ for {a}: {b}; regenerate from final SVG with the same renderer and zoom")
                checked.append(dict(svg=a,png=b,size=actual.size,engine=meta["engine"],equal_pixels=True))
    return checked,missing


def audit_files(root,fingerprints,comparisons,audit,pairs):
    rows=load(audit)
    if not isinstance(rows,list) or not rows:
        raise ValueError("empty source audit")
    expected={r["name"]:r["svg"] for r in rows}
    if len(expected)!=len(rows):
        raise ValueError("duplicate source figure in audit")
    aliases={(root/p["svg"]).resolve():p["name"] for p in pairs or [] if "name" in p}
    wanted={"reuse.json":"reuse_sha256","rules.json":"rules_file_sha256"}
    matched=set()
    candidates={(root/p).resolve() for p in fingerprints}
    candidates.update((root/c["svg"]).resolve() for c in comparisons)
    for path in candidates:
        if path.suffix.lower()==".svg":
            name=aliases.get(path,path.stem)
            if name in matched or expected.get(name)!=hashlib.sha256(path.read_bytes()).hexdigest():
                raise ValueError("SVG differs from original run or is duplicated: "+path.name)
            matched.add(name)
        key=wanted.get(path.name)
        if path.suffix.lower()==".json" and not key:
            blob=load(path)
            if isinstance(blob,dict):
                if {"baseline_sha256","figures","styles"}<=blob.keys():
                    key="reuse_sha256"
                elif {"rules","sha256","retained"}<=blob.keys():
                    key="rules_file_sha256"
        if key:
            actual=hashlib.sha256(path.read_bytes()).hexdigest()
            if any(row.get(key)!=actual for row in rows):
                raise ValueError("configuration differs from original run: "+path.name)
    if matched!=set(expected):
        raise ValueError("missing audited figures: "+str(sorted(set(expected)-matched)))
    return sorted(matched)


def check(case_file,root,pairs=None,audit=None,sources=None):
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
                    if rule.get("uniqueItems") is True:
                        distinct={json.dumps(x,sort_keys=True,ensure_ascii=False) for x in value}
                        if len(distinct)!=len(value):
                            errors.append("duplicate array item "+loc)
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
    if errors:
        raise ValueError(" | ".join(errors))
    comparisons,unpaired=pair_check(root,result,pairs)
    audited=audit_files(root,fingerprints,comparisons,audit,pairs) if audit is not None else None
    checked_configs={}
    for rel in fingerprints:
        file=root/rel
        if file.suffix.lower()==".json":
            config=load(file)
            if isinstance(config,dict) and {"baseline_sha256","figures","styles"}<=config.keys():
                from reuse import check as check_inputs
                checked_configs[rel]=check_inputs(config,file.parent)
    if unpaired:
        notes.append("not compared as SVG/PNG pairs: "+", ".join(unpaired))
    coverage={}
    if sources is not None:
        from crosscheck import check_originals
        if not comparisons:
            raise ValueError("source comparison needs paired diagrams")
        coverage=check_originals(sources,root,comparisons,case,notes)
    return {"case_id":case["case_id"],"basic_checks":True,"manual_review":notes,"source_coverage":coverage,
            "verified_previews":comparisons,"sha256":fingerprints,"audited_figures":audited,"reuse_modes":checked_configs}


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("case",type=Path)
    p.add_argument("root",type=Path)
    p.add_argument("--pairs",type=Path,help='additional list of {"svg":path,"png":path} relative to output')
    p.add_argument("--audit",type=Path,help="trusted audit.json for the complete unmodified series")
    p.add_argument("--sources",type=Path,help="independently compare a same-name series with the original folder")
    a=p.parse_args()
    print(json.dumps(check(a.case,a.root,load(a.pairs) if a.pairs else None,a.audit,a.sources),ensure_ascii=False))
