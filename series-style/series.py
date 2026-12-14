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


def render(svg,png,allow_blank=False):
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
        if not allow_blank and all(a==b for a,b in im.convert("RGB").getextrema()):
            raise ValueError("empty preview")
        return dict(engine=engine,size=im.size,sha256=digest(png))


def role_paint(node,values,deep=False):
    paint(node,values)
    if local(node.tag)!="g":
        return
    shapes={"path","rect","circle","ellipse","polygon","polyline","line"}
    # Only a single simple primitive, or an explicitly approved monochrome group.
    direct=[e for e in node if local(e.tag) in shapes]
    if not deep and (len(node)!=1 or len(direct)!=1):
        return
    for child in direct:
        if local(child.tag)=="line":
            subset={k:v for k,v in values.items() if k.startswith("stroke")}
        else:
            subset={k:v for k,v in values.items() if k=="fill" or k.startswith("stroke")}
        if subset:
            paint(child,subset)


def ink_bounds(svg,png,figure):
    """Compare actual rendered ink with and without each authorized element."""
    import tempfile
    from PIL import Image,ImageChops,ImageColor
    root,nodes=tree(svg)
    ox,oy,vw,vh=view(root)
    with Image.open(png) as im:
        original=im.convert("RGBA")
    w,h=original.size
    sx,sy=w/vw,h/vh
    frames=dict(figure.get("ink_frames",{}))
    # A safe automatic fallback is limited to a single immediate card and pure translations.
    parents={child:e for e in root.iter() for child in e}
    for label in figure.get("terms",{}):
        if label in frames:
            continue
        group=parents.get(nodes[label])
        if group is None or local(group.tag)!="g":continue
        cards=[e for e in group if local(e.tag)=="rect"]
        if len(cards)!=1 or cards[0].get("transform"):continue
        card=cards[0]
        try:
            x,y=float(card.get("x",0)),float(card.get("y",0))
            fw,fh=float(card.get("width")),float(card.get("height"))
            while group is not root:
                if local(group.tag)!="g":raise ValueError
                transform=group.get("transform","").strip()
                if transform:
                    m=re.fullmatch(r"translate\(\s*([-+.\d]+)(?:[ ,]+([-+.\d]+))?\s*\)",transform)
                    if not m:raise ValueError
                    x+=float(m[1])
                    y+=float(m[2] or "0")
                group=parents[group]
            frames[label]=[x,y,fw,fh]
        except (ValueError,TypeError,KeyError):
            pass
    swatches=figure.get("visible_colors",{})
    if frames and (abs(sx-sy)>0.01*max(sx,sy) or root.get("preserveAspectRatio","xMidYMid")=="none"):
        raise ValueError("verify preview scale and letterboxing before ink checks")
    required=sorted(set(figure.get("slots",{}))|set(figure.get("terms",{}))|set(frames)|set(swatches))
    results={}
    with tempfile.TemporaryDirectory() as tmp:
        test=Path(tmp)/"probe.svg"
        out=Path(tmp)/"probe.png"
        for key in required:
            node=nodes[key]
            attrs=dict(node.attrib)
            try:
                node.set("style",node.get("style","").rstrip(";")+";display:none")
                node.set("display","none")
                ET.ElementTree(root).write(test,encoding="utf8")
                render(test,out,allow_blank=True)
            finally:
                node.attrib.clear()
                node.attrib.update(attrs)
            with Image.open(out) as alt:
                other=alt.convert("RGBA")
            def white(im):
                return Image.alpha_composite(Image.new("RGBA",im.size,"white"),im).convert("RGB")
            delta=ImageChops.difference(white(original),white(other))
            a,b,c=delta.split()
            mask=ImageChops.lighter(ImageChops.lighter(a,b),c).point(lambda v: 255 if v>3 else 0)
            bbox=mask.getbbox()
            if not bbox:
                raise ValueError(f"{key}: no visible contribution, check opacity, clipping and occlusion")
            entry={"pixels":mask.histogram()[255],"ink_bounds_px":bbox}
            if key in frames:
                x,y,fw,fh=map(float,frames[key])
                lim=[(x-ox)*sx,(y-oy)*sy,(x+fw-ox)*sx,(y+fh-oy)*sy]
                if min(fw,fh)<=0 or any(not math.isfinite(v) for v in lim):
                    raise ValueError("invalid frame")
                if any(bbox[k]<lim[k]-1 for k in [0,1]) or any(bbox[k]>lim[k]+1 for k in [2,3]):
                    raise ValueError(f"{key}: ink outside approved frame {bbox} vs {lim}")
            if key in swatches:
                rgb=ImageColor.getrgb(swatches[key])
                pix=white(original).crop(bbox)
                diff=ImageChops.difference(pix,Image.new("RGB",pix.size,rgb))
                a,b,c=diff.split()
                within=ImageChops.lighter(ImageChops.lighter(a,b),c).point(lambda v: 255 if v<6 else 0)
                count=ImageChops.multiply(within,mask.crop(bbox)).histogram()[255]
                if count<min(3,entry["pixels"]):
                    raise ValueError(key+": expected rendered colour absent")
                entry["matched_pixels"]=count
            results[key]=entry
    return results


def wrap_term(node,rules,value):
    lines=rules["lines"]
    if (not lines or any(not t or not isinstance(t,str) for t in lines)
            or value not in ("".join(lines)," ".join(lines))
            or local(node.tag)!="text" or not node.get("x")):
        raise ValueError("wrapping must retain the approved term and original x")
    gap=float(rules["line_height"])
    if not math.isfinite(gap) or gap<=0:
        raise ValueError("invalid line height")
    node.text=None
    for i,line in enumerate(lines):
        span=ET.SubElement(node,"{"+SVG+"}tspan",x=node.get("x"),dy=str(gap if i else -gap*(len(lines)-1)/2))
        span.text=line+(" " if i+1<len(lines) and " ".join(lines)==value else "")


def canonical_rules(plan,pins):
    return dict(version=1,styles=plan["styles"],terms=plan.get("terms",{}),
                asset_sha256=pins,stage_assets=plan.get("stage_assets",{}))


def sign_rules(rules):
    return hashlib.sha256(json.dumps(rules,sort_keys=True,ensure_ascii=False,
                         separators=(",",":"),allow_nan=False).encode("utf8")).hexdigest()


def verify_rules(plan,base,pins):
    rules=canonical_rules(plan,pins)
    digest=sign_rules(rules)
    if plan.get("baseline_sha256",digest)!=digest:
        raise ValueError("series baseline changed: check colours, fonts, terms, assets and stage roles")
    if plan.get("reference_rules"):
        reference=json.loads((base/plan["reference_rules"]).read_text("utf-8-sig"))
        if sign_rules(reference["rules"])!=reference["sha256"]:
            raise ValueError("inconsistent reference rules")
        changed=[k for k,v in rules.items() if reference["rules"].get(k)!=v]
        if changed or reference["sha256"]!=digest:
            raise ValueError("series baseline changed: "+", ".join(changed))
    return dict(rules=rules,sha256=digest)


def check_stage_roles(plan,f):
    expected=plan.get("stage_assets",{})
    if not expected:
        return
    slots=f.get("slots",{})
    stages=f.get("stages",{})
    if set(stages)!=set(slots):
        raise ValueError("assign each asset slot its confirmed semantic stage")
    for ident,stage in stages.items():
        if stage not in expected or expected[stage]!=slots[ident]["asset"]:
            raise ValueError("incorrect asset for semantic stage "+str(stage)+" at "+ident)


def edge_audit(figure,idx):
    # Optional independent geometry for untransformed straight connectors in the edge frame.
    result={}
    for ident,link in figure.get("edge_checks",{}).items():
        if ident not in figure["edges"]:
            raise ValueError("edge check refers to unknown edge "+ident)
        node=idx[ident]
        if node.get("transform"):
            raise ValueError("flatten connector transforms first")
        if local(node.tag)=="line":
            start,end=[tuple(float(node.get(q+i,"0")) for q in "xy") for i in ("1","2")]
        elif local(node.tag)=="path":
            m=re.fullmatch(r"\s*M\s*([-.+\d]+)[,\s]+([-.+\d]+)\s*([LHV])\s*([-.+\d]+)(?:[,\s]+([-.+\d]+))?\s*",node.get("d",""))
            if not m or (m[3]=="L")!=(m[5] is not None):
                raise ValueError("supply a single straight M-L, M-H or M-V edge")
            start=float(m[1]),float(m[2])
            end={"H":(float(m[4]),start[1]),"V":(start[0],float(m[4])),
                 "L":(float(m[4]),float(m[5] or 0))}[m[3]]
        else:
            raise ValueError("unsupported edge geometry")
        if node.get("marker-start") or not (node.get("marker-end") or "").startswith("url(#"):
            raise ValueError("expected a directed end marker at "+ident)
        tolerance=float(link.get("tolerance",2))
        if not 0<=tolerance<math.inf:raise ValueError("bad connector tolerance")
        errors=[math.dist(start,link["start"]),math.dist(end,link["end"])]
        if start==end or not all(x<=tolerance for x in errors):
            raise ValueError("connector direction or endpoint changed at "+ident)
        result[ident]=dict(start=start,end=end,error=errors)
    return result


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
    contract=verify_rules(plan,base,pins)
    report=[]
    for f in plan["figures"]:
        check_stage_roles(plan,f)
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
                    role_paint(index[target],plan["styles"][role],target in f.get("monochrome",[]))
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
            if ident in f.get("wrap",{}):
                for index in (idx,second):
                    wrap_term(index[ident],f["wrap"][ident],t["to"])
        if set(f.get("wrap",{}))-set(f.get("terms",{})):
            raise ValueError("wrap requires a confirmed term")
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
                if s.get("restore_visibility") is True:
                    for prop,val in [("opacity","1"),("visibility","visible"),("display","inline")]:
                        node.set(prop,val)
                    if node.get("style"):
                        node.set("style",";".join(t for t in node.get("style").split(";")
                                if t.split(":")[0].strip() not in ("opacity","visibility","display")))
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
        entry=dict(name=name,edge_checks=edge_audit(f,final),rules_sha256=contract["sha256"],source=digest(source),candidate=digest(candidate),svg=digest(svg),viewBox=view(root),
                   nodes=f["nodes"],edges=f["edges"],roles=roles,slots=slots,terms=changes)
        if plan.get("preview",True):
            entry["preview"]=render(svg,out/(name+".png"))
            entry["ink"]=ink_bounds(svg,out/(name+".png"),f)
        else:
            entry["ink"]=None
        report.append(entry)
    reuse=copy.deepcopy(plan)
    reuse["asset_sha256"]=pins
    reuse["baseline_sha256"]=contract["sha256"]
    contract["retained"]={entry["name"]:entry["svg"] for entry in report}
    contract["retained_sha256"]=sign_rules(contract["retained"])
    if plan.get("lock_retained"):
        if not plan.get("reference_rules"):raise ValueError("retained figures need an independent reference")
        prior=json.loads((base/plan["reference_rules"]).read_text("utf-8-sig"))
        keep=prior.get("retained",{})
        if not keep or sign_rules(keep)!=prior.get("retained_sha256"):
            raise ValueError("incomplete approved figure manifest")
        drift=[name for name,v in keep.items() if contract["retained"].get(name)!=v]
        if drift:raise ValueError("retained SVG changed or missing: "+", ".join(drift))
    save(out/"rules.json",contract)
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
    print("see audit.json for structural and rendered coverage:",[r["name"] for r in result])
