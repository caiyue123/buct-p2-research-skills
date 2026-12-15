"""Read original, independent requirements. Never build acceptance criteria from a candidate."""
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET


def local(tag):
    return tag.rsplit("}", 1)[-1]


def box(value):
    if value is None:
        return None
    if isinstance(value,str):
        value=re.split(r"[,\s]+",value.strip())
    try:
        coords=list(map(float,value))
    except (TypeError,ValueError):
        raise ValueError("expected x y width height") from None
    if len(coords)!=4 or not all(map(math.isfinite,coords)) or min(coords[2:])<=0:
        raise ValueError("expected finite x y and positive width height")
    return coords


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def content_box(slot):
    x,y,w,h=slot["box"]
    pad=float(slot.get("ink_inset",0))
    if not 0<=pad<=0.10*min(w,h):
        raise ValueError("inspect icon ink and viewBox before a larger inset")
    return [x+pad,y+pad,w-2*pad,h-2*pad]


def fit_approved_slot(slot,declared,label):
    """Keep the source frame fixed. A legacy plan may specify a smaller centered inner box."""
    frame=box(declared)
    inside=slot["box"]
    if frame==inside:
        return
    x,y,w,h=frame
    a,b,u,v=inside
    if (box(slot.get("frame"))!=frame or u>w or v>h or
            not math.isclose(2*a+u,2*x+w,abs_tol=1e-7,rel_tol=0) or
            not math.isclose(2*b+v,2*y+h,abs_tol=1e-7,rel_tol=0) or
            "ink_inset" in slot):
        raise ValueError(f"{label}: moved approved slot or conflicting inset")
    # Preserve both dimensions, including a nonsquare frame. Do not silently move or resize the frame.
    if min(u/w,v/h)<.8:
        raise ValueError(f"{label}: confirm large icon reduction in frame")


def unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError("duplicate requirement: "+key)
        result[key]=value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"),object_pairs_hook=unique)


def term_rows(path):
    with path.open(encoding="utf-8-sig",newline="") as fh:
        reader=csv.DictReader(fh)
        names=reader.fieldnames or []
        if len(set(names))!=len(names):
            raise ValueError("duplicate CSV header")
        for line,row in enumerate(reader,2):
            if None in row:
                raise ValueError(f"check extra CSV fields at row {line}")
            def get(*keys):
                return next((row[k] for k in keys if row.get(k)),"")
            old,new=get("from","source","old","原词"),get("to","target","new","目标词")
            scope=get("figure","scope","图名") or "all"
            target=get("id","text_id","对象")
            if not old or not new:
                raise ValueError(f"check terms.csv row {line}: need exact from,to")
            yield old,new,scope,target,line


def lookup(table,name,source):
    keys=list(dict.fromkeys([name,source.name,source.stem]))
    found=[table[k] for k in keys if k in table]
    if found and any(x!=found[0] for x in found):
        raise ValueError(f"{name}: ambiguous source/figure bindings")
    return found[0] if found else None


def source_role(node,styles):
    declared=node.get("data-role")
    if declared:
        return declared if declared in styles else None
    matching=set(node.get("class","").split())&set(styles)
    if len(matching)>1:
        raise ValueError("resolve overlapping roles for "+str(node.get("id")))
    if matching:
        return next(iter(matching))
    return node.get("id") if node.get("id") in styles else None


def surface_hints(drawings,styles):
    """Compare direct, solitary card rectangles across explicitly identified nodes."""
    tagged=[]
    unbound=[]
    for name,idx in drawings:
        for ident,g in idx.items():
            if local(g.tag)!="g" or not (g.get("data-node") or re.fullmatch(r"node[-_]?\d+",ident)):
                continue
            rects=[n for n in g if local(n.tag)=="rect"]
            if len(rects)!=1 or not any(local(n.tag)=="text" for n in g):
                continue
            n=rects[0]
            if n.get("transform") or not n.get("id"):
                continue
            role=source_role(n,styles)
            shape=tuple(n.get(k,"0") for k in ("x","y","width","height","rx","ry"))
            item=(name,n.get("id"),shape,role)
            if role:
                tagged.append(item)
            elif not n.get("data-role") and not n.get("class"):
                unbound.append(item)
    result={}
    for name,key,shape,_ in unbound:
        peers=[p for p in tagged if p[2]==shape]
        labels={p[-1] for p in peers}
        options={k for k in labels if k.lower() in {"panel","card","box","surface"}}
        if not options:
            continue
        strong=(len(labels)==1 and len(peers)>=2 and any(p[0]==name for p in peers)
                and any(p[0]!=name and p[1]==key for p in peers))
        result.setdefault(name,{})[key]=dict(role=next(iter(options)) if strong else None,
            possible=sorted(options),peers=[p[0]+"/"+p[1] for p in peers])
    return result


def guarded_space(node,parents):
    while node is not None:
        if (node.get("{http://www.w3.org/XML/1998/namespace}space")=="preserve"
            or node.get("white-space") or "white-space" in node.get("style","").lower()):
            return True
        node=parents.get(node)
    return False


class Sources:
    def __init__(self,files):
        self.files=files
        self.hashes={k:sha(v) for k,v in files.items()}
        style=read_json(files["style"]) if "style" in files else {}
        if not isinstance(style,dict):
            raise ValueError("style.json needs a role table")
        meta={k:v for k,v in style.items() if k in {"units","version","description","$schema"} and not isinstance(v,dict)}
        if "units" in meta and str(meta["units"]).strip().lower() not in ("px","pixel","pixels"):
            raise ValueError("convert style units to SVG user coordinates explicitly before applying")
        if "roles" in style and "styles" in style and style["roles"]!=style["styles"]:
            raise ValueError("conflicting roles and styles in style.json")
        self.styles=style.get("roles",style.get("styles",{k:v for k,v in style.items() if k not in meta}))
        self.metadata=meta
        self.flat=isinstance(self.styles,dict) and bool(self.styles) and all(not isinstance(v,dict) for v in self.styles.values())
        if self.flat:
            from plain import style_roles
            self.styles=style_roles(self.styles)
        if not isinstance(self.styles,dict) or any(not isinstance(v,dict) for v in self.styles.values()):
            raise ValueError("normalize style.json to {roles:{role:{SVG attribute:value}}}")
        self.rows=list(term_rows(files["terms"])) if "terms" in files else []
        self.hits=set()
        self.matches={}
        self.hints={}
        raw=read_json(files["assets_map"]) if "assets_map" in files else {}
        self.stages=raw.get("stage_assets",{})
        self.by_figure=raw.get("figures",{} if "stage_assets" in raw else raw)
        if not isinstance(self.by_figure,dict) or not isinstance(self.stages,dict):
            raise ValueError("normalize assets_map.json to stage_assets or per-figure slot maps")
        if self.by_figure and all(isinstance(v,str) for v in self.by_figure.values()):
            self.stages,self.by_figure=self.by_figure,{}
        self.used_figures=set()
        self.used_styles=set()
        self.stage_hits=False

    @classmethod
    def discover(cls,base,plan):
        dirs={(base/f["source"]).resolve().parent for f in plan["figures"]}
        files={}
        for key,ext in [("terms","csv"),("assets_map","json"),("style","json")]:
            explicit=plan.get("inputs",{}).get(key)
            found={(d/(key+"."+ext)).resolve() for d in dirs|{base} if (d/(key+"."+ext)).is_file()}
            if explicit:
                files[key]=(base/explicit).resolve()
            elif len(found)>1:
                raise ValueError("multiple "+key+" files: specify inputs."+key)
            elif found:
                files[key]=found.pop()
        obj=cls(files)
        if "source_sha256" in plan and obj.hashes!=plan["source_sha256"]:
            raise ValueError("requirements changed or missing since confirmation")
        return obj

    def expected_terms(self,f,root):
        expected={}
        evidence=self.matches[f["name"]]=[]
        parents={child:n for n in root.iter() for child in n}
        src=Path(f["source"])
        for old,new,scope,ident,line in self.rows:
            if scope not in ("*","all",f["name"],src.name,src.stem):
                continue
            for node in root.iter():
                if local(node.tag) not in ("text","tspan") or (ident and node.get("id")!=ident):
                    continue
                raw="".join(node.itertext())
                exact=raw==old
                if not exact:
                    if raw.strip(" \t\r\n")!=old:
                        continue
                    if len(node) or local(node.tag)!="text" or guarded_space(node,parents):
                        raise ValueError(f"{f['name']}/{node.get('id')}: check protected whitespace in terms row {line}")
                if len(node) or not node.get("id"):
                    raise ValueError(f"terms row {line}: confirm mixed or unindexed text {old!r}")
                key=node.get("id")
                if key in expected and expected[key]!=new:
                    raise ValueError(f"conflicting terms for {key}")
                self.hits.add(line)
                evidence.append(dict(row=line,id=key,original=raw,approved=new,exact=exact))
                expected[key]=new
        return expected

    def slot_names(self,f,idx):
        src=Path(f["source"])
        explicit=lookup(self.by_figure,f["name"],src)
        slots={}
        if explicit is not None:
            self.used_figures.update(k for k in (f["name"],src.name,src.stem) if k in self.by_figure)
            slots.update(explicit)
        for ident,node in idx.items():
            stage=node.get("data-stage")
            if stage and self.stages and (node.get("data-box") or stage in self.stages):
                if stage not in self.stages:
                    raise ValueError(f"no approved icon for stage {stage}")
                want=self.stages[stage]
                if ident in slots and slots[ident]!=want:
                    raise ValueError(f"conflicting stage and slot mapping at {ident}")
                slots[ident]=want
                self.stage_hits=True
        if self.stages and not slots and f.get("slots"):
            raise ValueError("stage mapping needs independent data-stage attributes or per-figure slots")
        return slots

    def asset_path(self,value):
        ref=Path(str(value))
        if not ref.suffix:
            ref=ref.with_suffix(".svg")
        if ref.is_absolute() or ".." in ref.parts:
            raise ValueError("use a local asset path relative to the original map")
        p=(self.files["assets_map"].parent/ref).resolve()
        if not p.is_file():
            raise ValueError("cannot resolve approved asset "+str(value))
        return p

    def expect(self,f,root,idx,plan,base,pins):
        name=f["name"]
        for node in root.iter():
            if node.get("id","").strip():
                continue
            if (source_role(node,self.styles) or node.get("data-node") or node.get("data-frame")
                or (node.get("data-stage") and (self.stages or node.get("data-box")))
                or node.get("marker-end") or node.get("marker-start")):
                raise ValueError(f"{name}: assign stable id to {local(node.tag)} {node.get('data-role') or node.get('data-stage') or ''}")
        for key,slot in f.get("slots",{}).items():
            if key not in idx:
                raise ValueError(f"{name}: missing slot {key}")
            bounds=box(slot.get("box"))
            if bounds is None:
                raise ValueError(f"{name}: supply approved local box for {key} before applying")
            slot["box"]=bounds
            if "frame" in slot:
                slot["frame"]=box(slot["frame"])
                if slot["frame"] is None:
                    raise ValueError(f"{name}/{key}: expected outer frame")
        targets={i:role for role,ids in f["roles"].items() for i in ids}
        for ident,hint in self.hints.get(name,{}).items():
            if ident not in targets and not str(f.get("keep_surface",{}).get(ident,"")).strip():
                raise ValueError(f"{name}/{ident}: confirm surface role {hint['possible']} or document keep_surface")
        for ident,node in idx.items():
            role=source_role(node,self.styles)
            if role and targets.get(ident)!=role:
                raise ValueError(f"{name}: unassigned source role {role} at {ident}")
            if node.get("marker-end") and local(node.tag) in ("line","path","polyline") and ident not in f["edges"]:
                raise ValueError(f"{name}: unlisted directed edge {ident}")
            if node.get("data-node") and ident not in f["nodes"]:
                raise ValueError(f"{name}: unlisted node {ident}")
        for ident,role in targets.items():
            values=plan["styles"][role]
            if self.styles and (role not in self.styles or
                any(str(values.get(k))!=str(v) for k,v in self.styles[role].items())):
                raise ValueError(f"{name}: style.json disagrees at {role}/{ident}")
            self.used_styles.add(role)
            # Restrict coverage tests to single-colour surfaces, never icons or glyphs.
            if role.casefold() in {"card","panel","background","surface","box"} and str(values.get("fill","")).lower()!="#ffffff" and re.fullmatch(
                    r"#[0-9a-fA-F]{6}",str(values.get("fill",""))):
                f.setdefault("solid_fills",{})[ident]=values["fill"]
        wanted=self.expected_terms(f,root)
        if "terms" in self.files:
            planned={i:plan["terms"][k]["to"] for i,k in f.get("terms",{}).items()}
            if planned!=wanted:
                raise ValueError(f"{name}: terms.csv mismatch; need {wanted}, got {planned}")
        approved=self.slot_names(f,idx)
        slots=f.get("slots",{})
        checked={}
        if "assets_map" in self.files:
            if set(slots)!=set(approved):
                raise ValueError(f"{name}: assets_map.json slot coverage mismatch")
            for key,value in approved.items():
                path=self.asset_path(value)
                if pins.get(slots[key]["asset"])!=sha(path):
                    raise ValueError(f"{name}: assets_map.json disagrees at {key}; need {path.name}")
                if idx[key].get("data-box"):
                    fit_approved_slot(slots[key],idx[key].get("data-box"),name+"/"+key)
                checked[key]=(path,content_box(slots[key]))
        evidence=None
        if name in plan.get("model_review",{}):
            from PIL import Image
            review=plan["model_review"][name]
            p=base/review["file"]
            if not review.get("applied") or not str(review["applied"]).strip():
                raise ValueError("document the actual model contribution")
            with Image.open(p) as im:
                size=im.size
                im.verify()
            from series import view
            vb=view(root)
            scale_error=abs(size[0]*vb[3]/(size[1]*vb[2])-1)
            evidence=dict(file=p.name,sha256=sha(p),size=size,viewBox=vb,
                          aspect_delta=round(scale_error,6),check_canvas=scale_error>0.01,
                          applied=review["applied"],limitations=review.get("limitations",""))
            if review.get("sha256",evidence["sha256"])!=evidence["sha256"]:
                raise ValueError(f"{name}: model return changed since review")
            if "samples" in review:
                evidence["samples"]=review["samples"]
        return dict(terms=wanted,slots=checked,refs=self.hashes,model=evidence,
                    term_matches=self.matches[name],surface_matches=self.hints.get(name,{}),metadata=self.metadata,
                    styles={k:plan["styles"][role] for k,role in targets.items()})

    def finish(self):
        missed=[line for _,_,scope,target,line in self.rows
                if line not in self.hits and (target or scope not in ("all","*"))]
        if missed:
            raise ValueError(f"unmatched targeted terms.csv rows {missed}: verify figure, id and exact source text")
        missing=set(self.by_figure)-self.used_figures
        if missing:
            raise ValueError("unmatched figure keys in assets_map.json: "+str(sorted(missing)))
        if self.stages and not self.used_figures and not self.stage_hits:
            raise ValueError("no independent stage bindings found")
        if self.styles and not self.used_styles:
            raise ValueError("no targets bound to style.json")


def verify_output(expected,idx,place,fingerprint):
    """Rebuild each approved icon from its own file and compare the actual serialized subtree."""
    for ident,value in expected["terms"].items():
        if ident not in idx or "".join(idx[ident].itertext())!=value:
            raise ValueError("output does not contain approved term at "+ident)
    assets={}
    for key,(path,box) in expected["slots"].items():
        dummy=ET.Element("{http://www.w3.org/2000/svg}g")
        place(dummy,path,"asset_"+key,box)
        if len(idx[key])!=1 or fingerprint(dummy[0])!=fingerprint(idx[key][0]):
            raise ValueError("wrong final asset geometry or paint at "+key)
        assets[key]=dict(file=path.name,sha256=sha(path))
    typography={}
    for key,paint in expected["styles"].items():
        node=idx[key]
        if local(node.tag)!="text":
            continue
        typography[key]={attr:node.get(attr) for attr in ("font-family","font-size","font-weight","fill") if attr in paint}
        for sub in node.iter():
            if sub is node or local(sub.tag)!="tspan":
                continue
            inline=dict(t.split(":",1) for t in sub.get("style","").split(";") if ":" in t)
            attrs={**sub.attrib,**{k.strip():v.strip() for k,v in inline.items()}}
            for attr,value in typography[key].items():
                if attr in attrs and attrs[attr] not in (value,"inherit"):
                    raise ValueError(f"{key}: conflicting {attr} on tspan; isolate intentional script/style exceptions")
    return dict(requirements=expected["refs"],terms=expected["terms"],assets=assets,
                term_matches=expected["term_matches"],surface_matches=expected["surface_matches"],style_metadata=expected["metadata"],
                text_attributes=typography,model_review=expected["model"])
