"""Local SVG style pass for permitted editable layers; compare with original geometry."""
import argparse
import copy
import hashlib
import math
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

SVG="http://www.w3.org/2000/svg"
ET.register_namespace("",SVG)
ET.register_namespace("xlink","http://www.w3.org/1999/xlink")
STYLE={"fill","stroke","stroke-width","font-family","font-size","font-weight","stroke-linecap","stroke-linejoin","color"}


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def save(path,x):
    path.write_text(json.dumps(x,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")


def local(t):
    return t.rsplit("}",1)[-1]


def tree(path):
    raw=path.read_text(encoding="utf-8-sig")
    if re.search(r"<!DOCTYPE|<!ENTITY|@import",raw,re.I):
        raise ValueError("use a self-contained simple SVG")
    root=ET.fromstring(raw)
    if local(root.tag)!="svg":
        raise ValueError("expected SVG")
    index={}
    refs=[]
    for item in root.iter():
        if local(item.tag) in ("script","foreignObject","style","animate","animateTransform","set"):
            raise ValueError("resolve dynamic content or stylesheet into static attributes first")
        for k,v in item.attrib.items():
            if local(k).startswith("on"):
                raise ValueError("event attributes not supported")
            if local(k)=="href":
                if not v.startswith("#"):
                    raise ValueError("external reference")
                refs.append(v[1:])
            for ref in re.findall(r"url\(\s*['\"]?([^)'\"\s]+)",v,re.I):
                if not ref.startswith("#"):
                    raise ValueError("nonlocal URL")
                refs.append(ref[1:])
        name=item.get("id")
        if name:
            if name in index:
                raise ValueError("duplicate SVG id "+name)
            index[name]=item
    if set(refs)-set(index):
        raise ValueError("missing definition: "+str(set(refs)-set(index)))
    return root,index


def view(root):
    v=list(map(float,re.split(r"[\s,]+",root.get("viewBox","").strip())))
    if len(v)!=4 or min(v[2:])<=0:
        raise ValueError("positive viewBox required")
    return v


def fingerprint(root):
    # Compare every element and all attributes except styles explicitly authorized below.
    text=root.text or ""
    tail=root.tail or ""
    if local(root.tag) not in ("text","tspan") and not text.strip():
        text=""
    if local(root.tag)!="tspan" and not tail.strip():
        tail=""
    return (root.tag,tuple(sorted(root.attrib.items())),text,tail,
            tuple(fingerprint(e) for e in root))


def paint(node,values):
    if not values or set(values)-STYLE:
        raise ValueError("use supported literal paint/font attributes")
    inline=node.get("style","")
    pairs=[s.strip() for s in inline.split(";") if s.strip()]
    pairs=[s for s in pairs if s.split(":")[0].strip() not in values]
    if pairs:
        node.set("style",";".join(pairs))
    elif "style" in node.attrib:
        del node.attrib["style"]
    for k,v in values.items():
        if any(s in str(v).lower() for s in ["url(","var(","!important",";"]):
            raise ValueError("use literal style values")
        node.set(k,str(v))


def place(node,source,prefix,box):
    if local(node.tag)!="g":
        raise ValueError("asset slot must be a dedicated icon group")
    if any(local(e.tag) in ("text","tspan","marker") or e.get("marker-end") or e.get("marker-start") for e in node.iter()):
        raise ValueError("separate labels and links from the asset slot")
    asset,ids=tree(source)
    left,top,aw,ah=view(asset)
    x,y,w,h=map(float,box)
    if not all(map(math.isfinite,[x,y,w,h])) or min(w,h)<=0:
        raise ValueError("bad slot bounds")
    mapping={k:prefix+"_"+k for k in ids}
    for e in asset.iter():
        for k,v in list(e.attrib.items()):
            if k=="id":
                e.set(k,mapping[v])
            elif local(k)=="href":
                e.set(k,"#"+mapping[v[1:]])
            else:
                e.set(k,re.sub(r"url\(\s*['\"]?#([^)'\"\s]+)['\"]?\s*\)",lambda m:"url(#"+mapping[m[1]]+")",v))
    scale=min(w/aw,h/ah)
    wrapper=ET.Element("{"+SVG+"}g",{"transform":f"translate({x+(w-aw*scale)/2} {y+(h-ah*scale)/2}) scale({scale}) translate({-left} {-top})"})
    asset.tag="{"+SVG+"}g"
    for k in ("x","y","width","height","viewBox","preserveAspectRatio","version"):
        asset.attrib.pop(k,None)
    wrapper.append(asset)
    node[:]=[wrapper]


def render(svg,png):
    import subprocess,shutil
    try:
        import cairosvg
    except (ImportError,OSError):
        if shutil.which("inkscape"):
            subprocess.run(["inkscape",str(svg),"--export-dpi=192","--export-filename="+str(png)],check=True,timeout=45)
            engine="Inkscape"
        elif shutil.which("node") and subprocess.run(["node","-e","require.resolve('@resvg/resvg-js')"],capture_output=True).returncode==0:
            js="const {Resvg}=require('@resvg/resvg-js'),fs=require('fs');const doc=new Resvg(fs.readFileSync(process.argv[1]),{fitTo:{mode:'zoom',value:2}});fs.writeFileSync(process.argv[2],doc.render().asPng())"
            subprocess.run(["node","-e",js,str(svg),str(png)],check=True,timeout=45)
            engine="resvg-js"
        else:
            if "marker" in svg.read_text(encoding="utf-8"):
                raise ValueError("marker preview requires a compatible SVG renderer")
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz
            with fitz.open(stream=svg.read_bytes(),filetype="svg") as doc:
                doc[0].get_pixmap(matrix=fitz.Matrix(2,2),alpha=False).save(png)
            engine="MuPDF"
    else:
        cairosvg.svg2png(url=str(svg),write_to=str(png),scale=2)
        engine="CairoSVG"
    from PIL import Image
    with Image.open(png) as im:
        im.load()
        if all(a==b for a,b in im.convert("RGB").getextrema()):
            raise ValueError("empty preview")
        return dict(engine=engine,size=im.size,sha256=digest(png))


def apply(plan,base,out):
    if len(plan["figures"])<2:
        raise ValueError("provide the series including a retained reference")
    if len({f["name"].casefold() for f in plan["figures"]})!=len(plan["figures"]):
        raise ValueError("duplicate output stem")
    if out.exists() and any(out.iterdir()):
        raise ValueError("use a new destination")
    out.mkdir(parents=True,exist_ok=True)
    catalog={}
    for name,path in plan.get("assets",{}).items():
        src=base/path
        tree(src)
        catalog[name]={"file":path,"sha256":digest(src)}
    pins={k:v["sha256"] for k,v in catalog.items()}
    if "asset_sha256" in plan and pins!=plan["asset_sha256"]:
        raise ValueError("asset set or file content changed since approval")
    report=[]
    for f in plan["figures"]:
        name=f["name"]
        if not re.fullmatch(r"[\w-]+",name):
            raise ValueError("simple output stem required")
        source=base/f["source"]
        root,idx=tree(source)
        candidate=base/f.get("candidate",f["source"])
        other,second=tree(candidate)
        if view(root)!=view(other):
            raise ValueError("changed canvas")
        roles=f["roles"]
        used=set()
        for role,names in roles.items():
            if not names or len(names)!=len(set(names)) or set(names)&used:
                raise ValueError("missing or overlapping style targets")
            used.update(names)
            for target in names:
                for index in [idx,second]:
                    paint(index[target],plan["styles"][role])
        changes=[]
        for ident,key in f.get("terms",{}).items():
            t=plan["terms"][key]
            original=idx[ident]
            if local(original.tag) not in ("text","tspan") or len(original) or original.text not in t["from"]:
                raise ValueError("verify exact source term "+ident)
            if second[ident].text not in list(t["from"])+[t["to"]] or not t["to"]:
                raise ValueError("unconfirmed term "+ident)
            changes.append(dict(id=ident,term=key,old=original.text,new=t["to"]))
            original.text=second[ident].text=t["to"]
        slots=f.get("slots",{})
        if "expected_assets" in f and f["expected_assets"]!={k:v["asset"] for k,v in slots.items()}:
            raise ValueError("wrong asset at slot despite possible count match")
        for ident,s in slots.items():
            if "frame" in s:
                x,y,w,h=map(float,s["box"])
                l,t,a,b=map(float,s["frame"])
                if not (l<=x and t<=y and x+w<=l+a and y+h<=t+b):
                    raise ValueError("asset box outside approved local frame")
            for index in (idx,second):
                node=index[ident]
                if any(e.get("id") in set(f["nodes"]+f["edges"]+list(f.get("terms",{}))) for e in node.iter()):
                    raise ValueError("slot contains a protected object")
                place(node,base/catalog[s["asset"]]["file"],"asset_"+ident,s["box"])
        for required in ["nodes","edges"]:
            ids=f[required]
            if len(set(ids))!=len(ids) or set(ids)-set(idx):
                raise ValueError("incomplete inventory "+required)
        if set(f["nodes"])&set(f["edges"]):
            raise ValueError("ambiguous role")
        if f.get("counts") is not None:
            actual={k:sum(v["asset"]==k for v in slots.values()) for k in catalog}
            if actual!=f["counts"]:
                raise ValueError(f"asset counts do not match: {actual}")
        if fingerprint(root)!=fingerprint(other):
            raise ValueError("non-target structure, text, link or geometry changed")
        svg=out/(name+".svg")
        ET.ElementTree(other).write(svg,encoding="utf-8",xml_declaration=True)
        read,final=tree(svg)
        if fingerprint(root)!=fingerprint(read):
            raise ValueError("serialization drift")
        for role,names in roles.items():
            for ident in names:
                if any(final[ident].get(k)!=str(v) for k,v in plan["styles"][role].items()):
                    raise ValueError("style mismatch "+ident)
        entry=dict(name=name,source=digest(source),candidate=digest(candidate),svg=digest(svg),viewBox=view(root),
                   nodes=f["nodes"],edges=f["edges"],roles=roles,slots=slots,terms=changes)
        if plan.get("preview",True):
            entry["preview"]=render(svg,out/(name+".png"))
        report.append(entry)
    reuse=copy.deepcopy(plan)
    reuse["asset_sha256"]=pins
    for f in reuse["figures"]:
        f["expected_assets"]={k:v["asset"] for k,v in f.get("slots",{}).items()}
    save(out/"reuse.json",reuse)
    save(out/"audit.json",report)
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("plan",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    result=apply(json.loads(a.plan.read_text(encoding="utf-8-sig")),a.plan.parent,a.out)
    print("structural checks only:",[r["name"] for r in result])
