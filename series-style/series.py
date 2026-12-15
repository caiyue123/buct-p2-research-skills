"""Local SVG style pass for permitted editable layers; compare with original geometry."""
import argparse
import copy
import hashlib
import math
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
from source_rules import Sources, verify_output, surface_hints, content_box, box as read_box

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
    if root.get("viewBox") is None:
        dims=[root.get(a,"").strip().removesuffix("px") for a in ("width","height")]
        if all(re.fullmatch(r"(?:\d+\.?\d*|\.\d+)",d) for d in dims) and min(map(float,dims))>0:
            return [0,0,*map(float,dims)]
    v=list(map(float,re.split(r"[\s,]+",root.get("viewBox","").strip())))
    if len(v)!=4 or not all(map(math.isfinite,v)) or min(v[2:])<=0:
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


def place(node,source,prefix,box,isolate=True):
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
    # An imported SVG is a standalone illustration. Preserve its defaults even inside a coloured slot.
    if isolate:
        wrapper.attrib.update({"fill":"black","stroke":"none","color":"black","stroke-width":"1",
            "stroke-linecap":"butt","stroke-linejoin":"miter","stroke-dasharray":"none",
            "fill-opacity":"1","stroke-opacity":"1","fill-rule":"nonzero","marker-start":"none","marker-end":"none"})
    asset.tag="{"+SVG+"}g"
    for k in ("x","y","width","height","viewBox","preserveAspectRatio","version"):
        asset.attrib.pop(k,None)
    wrapper.append(asset)
    node[:]=[wrapper]


def node_render(pairs,zoom=2):
    # One process loads fonts once for all independent visibility probes of a figure.
    import subprocess
    js="""const {Resvg}=require('@resvg/resvg-js'),fs=require('fs');
    const {zoom,paths}=JSON.parse(fs.readFileSync(0,'utf8'));
    for (const [source,out] of paths) {
      const doc=new Resvg(fs.readFileSync(source),{fitTo:{mode:'zoom',value:zoom}});
      fs.writeFileSync(out,doc.render().asPng());
    }"""
    subprocess.run(["node","-e",js],input=json.dumps(dict(zoom=zoom,paths=[[str(a),str(b)] for a,b in pairs])),
                   encoding="utf8",check=True,timeout=75)


def render(svg,png,allow_blank=False,zoom=2):
    import subprocess,shutil
    if not 0<zoom<math.inf:
        raise ValueError("invalid rendering scale")
    try:
        import cairosvg
    except (ImportError,OSError):
        if shutil.which("inkscape"):
            subprocess.run(["inkscape",str(svg),"--export-dpi="+str(96*zoom),"--export-filename="+str(png)],check=True,timeout=45)
            engine="Inkscape"
        elif shutil.which("node") and subprocess.run(["node","-e","require.resolve('@resvg/resvg-js')"],capture_output=True).returncode==0:
            node_render([(svg,png)],zoom)
            engine="resvg-js"
        else:
            if "marker" in svg.read_text(encoding="utf-8"):
                raise ValueError("marker preview requires a compatible SVG renderer")
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz
            with fitz.open(stream=svg.read_bytes(),filetype="svg") as doc:
                doc[0].get_pixmap(matrix=fitz.Matrix(zoom,zoom),alpha=False).save(png)
            engine="MuPDF"
    else:
        cairosvg.svg2png(url=str(svg),write_to=str(png),scale=zoom)
        engine="CairoSVG"
    from PIL import Image
    with Image.open(png) as im:
        im.load()
        white=Image.alpha_composite(Image.new("RGBA",im.size,"white"),im.convert("RGBA"))
        if not allow_blank and all(a==b for a,b in white.getextrema()):
            raise ValueError("empty preview")
        return dict(engine=engine,size=im.size,sha256=digest(png))


def role_paint(node,values,deep=False):
    paint(node,values)
    if local(node.tag)!="g":
        return
    # Pure text groups can contain stale local presentation attributes overriding the group.
    content=[c for c in node.iter() if c is not node and local(c.tag) not in ("title","desc")]
    if content and all(local(c.tag) in ("text","tspan","g") for c in content):
        for child in content:
            if local(child.tag)=="text":
                paint(child,values)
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
        # A fill patch inside a multishape surface must not acquire its own outline.
        if deep and len(direct)>1 and (child.get("stroke")=="none" or
                re.search(r"(?:^|;)\s*stroke\s*:\s*none\s*(?:;|$)",child.get("style",""))):
            subset={k:v for k,v in subset.items() if not k.startswith("stroke")}
        if subset:
            paint(child,subset)


def sync_tips(idx,roles,styles):
    """Change only a previously matching solid triangular tip shared by same-colour lines."""
    targets={i:styles[role] for role,ids in roles.items() for i in ids}
    uses={}
    for key,e in idx.items():
        for k in ("marker-start","marker-end"):
            ref=re.fullmatch(r"url\(#([^)]+)\)",e.get(k,""))
            if ref:
                uses.setdefault(ref[1],[]).append((e,targets.get(key,{}).get("stroke")))
    for name,lines in uses.items():
        m=idx[name]
        if len(m)!=1 or local(m.tag)!="marker" or m[0].get("id") in targets:
            continue
        tip=m[0]
        data=tip.get("d",tip.get("points","")).strip()
        if (local(tip.tag) not in ("polygon","path") or
                not re.fullmatch(r"[MLZz\s+,0-9.\-]+",data) or
                len(re.findall(r"-?(?:\d+\.?\d*|\.\d+)",data))!=6 or
                tip.get("style") or tip.get("stroke","none")!="none" or not tip.get("fill") or
                any(tip.get("fill")!=e.get("stroke") or e.get("style") for e,_ in lines)):
            continue
        colors={c for _,c in lines}
        if len(colors)==1 and next(iter(colors)) not in (None,"none","currentColor"):
            paint(tip,{"fill":next(iter(colors))})


def slot_overflow(node,root,parents,box,bounds,scale):
    """Project the approved slot to pixels only when the transform is unambiguous."""
    x,y,w,h=box
    while node is not root:
        if local(node.tag)!="g" or "transform" in node.get("style",""):
            return None
        transform=node.get("transform","").strip()
        if transform:
            m=re.fullmatch(r"translate\(\s*([-+.\d]+)(?:[ ,]+([-+.\d]+))?\s*\)",transform)
            if not m:
                return None
            x+=float(m[1])
            y+=float(m[2] or 0)
        node=parents[node]
    ox,oy,_,_=view(root)
    sx,sy=scale
    if abs(sx-sy)>1e-5 or root.get("transform") or root.get("preserveAspectRatio")=="none":
        return None
    l,t,r,b=bounds
    return max(0,math.floor((x-ox)*sx)-l,math.floor((y-oy)*sy)-t,
               r-math.ceil((x+w-ox)*sx),b-math.ceil((y+h-oy)*sy))


def ink_bounds(svg,png,figure,engine=None):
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
    solids=figure.get("solid_fills",{})
    swatches={**figure.get("visible_colors",{}),**solids}
    if frames and (abs(sx-sy)>0.01*max(sx,sy) or root.get("preserveAspectRatio","xMidYMid")=="none"):
        raise ValueError("verify preview scale and letterboxing before ink checks")
    labels={i for ids in figure.get("roles",{}).values() for i in ids if local(nodes[i].tag)=="text"}
    labels.update(n.get("id") for ids in figure.get("roles",{}).values() for i in ids
                  for n in nodes[i].iter() if local(n.tag)=="text" and n.get("id"))
    required=sorted(set(figure.get("slots",{}))|set(figure.get("terms",{}))|set(frames)|set(swatches)|labels)
    results={}
    # A valid URL and endpoints alone do not prove that the arrowhead was painted.
    probes=[(key,"object") for key in required]
    for key in figure.get("edge_checks",{}):
        probes.extend([(key,"tip"),(key,"shaft")])
    clips={}
    for key in required:
        node=nodes[key]
        if key not in figure.get("slots",{}) and local(node.tag) not in ("text","tspan"):
            continue
        ancestors=[]
        while node is not None:
            if (node.get("clip-path") or node.get("mask")
                    or re.search(r"(?:^|;)\s*(?:clip-path|mask)\s*:",node.get("style",""))):
                ancestors.append(node)
            node=parents.get(node)
        if ancestors:
            clips[key]=ancestors
            probes.extend([(key,"unclipped"),(key,"unclipped_hidden")])
    def suppress(node,prop):
        node.set("style",node.get("style","").rstrip(";")+";"+prop+":none")
        node.set(prop,"none")
    def white(im):
        return Image.alpha_composite(Image.new("RGBA",im.size,"white"),im.convert("RGBA")).convert("RGB")
    paper=white(original)
    from visibility import isolated,compare
    isolated_layers={}
    with tempfile.TemporaryDirectory() as tmp:
        paths=[]
        refs=[]
        for i,(key,mode) in enumerate(probes):
            test=Path(tmp)/f"{i}.svg"
            out=Path(tmp)/f"{i}.png"
            paths.append((test,out))
            node=nodes[key]
            if mode=="object" and (key in figure.get("slots",{}) or local(node.tag)=="text"):
                layer=Path(tmp)/f"ref{i}.svg"
                proof=layer.with_suffix(".png")
                pad=isolated(root,key,(ox,oy,vw,vh),(sx,sy),(w,h),layer)
                if pad:
                    isolated_layers[key]=(proof,pad)
                    refs.append((layer,proof))
            reset={e:dict(e.attrib) for e in [node]+clips.get(key,[])}
            try:
                if mode.startswith("unclipped"):
                    for ancestor in clips[key]:
                        suppress(ancestor,"clip-path")
                        suppress(ancestor,"mask")
                if mode!="unclipped":
                    suppress(node,"marker-end" if mode=="tip" else "display")
                ET.ElementTree(root).write(test,encoding="utf-8")
            finally:
                for e,attrs in reset.items():
                    e.attrib.clear()
                    e.attrib.update(attrs)
        if paths and engine=="resvg-js":
            node_render(paths+refs)
        else:
            for test,out in paths+refs:
                render(test,out,allow_blank=True)
        for (key,mode),(_,out) in zip(probes,paths):
            with Image.open(out) as alt:
                other=white(alt)
            if mode=="unclipped":
                full=other
                continue
            ref=bare if mode=="shaft" else full if mode=="unclipped_hidden" else paper
            delta=ImageChops.difference(ref,other)
            a,b,c=delta.split()
            mask=ImageChops.lighter(ImageChops.lighter(a,b),c).point(lambda v: 255 if v>3 else 0)
            bbox=mask.getbbox()
            if mode=="unclipped_hidden":
                # Both passes remove ancestor clips, so unrelated siblings cancel.
                total=mask.histogram()[255]
                lost=total-results[key]["pixels"]
                if lost>max(4,0.02*total):
                    raise ValueError(f"{key}: clip or mask hides {lost}/{total} required ink pixels")
                results[key]["unclipped_pixels"]=total
                continue
            if mode=="tip":
                if not bbox:
                    raise ValueError(f"{key}: end marker has no visible contribution")
                bare=other
                results.setdefault(key,{})["end_marker"]={"pixels":mask.histogram()[255],"ink_bounds_px":bbox}
                continue
            if mode=="shaft":
                if not bbox:
                    raise ValueError(f"{key}: shaft has no visible contribution")
                results[key]["shaft"]={"pixels":mask.histogram()[255],"ink_bounds_px":bbox}
                continue
            if not bbox:
                raise ValueError(f"{key}: no visible contribution, check opacity, clipping and occlusion")
            entry={"pixels":mask.histogram()[255],"ink_bounds_px":bbox}
            if key in isolated_layers:
                entry.update(compare(*isolated_layers[key],other,mask,key))
            elif key in figure.get("slots",{}) or local(nodes[key].tag)=="text":
                entry["review"]="check viewport-dependent geometry visually"
            if key in figure.get("slots",{}):
                slot=figure["slots"][key]
                declared=read_box(nodes[key].get("data-box"))
                # An outer frame can reserve stroke space but must not expand the source bounds.
                limit=slot["frame"] if "frame" in slot and declared in (None,slot["frame"]) else slot["box"]
                entry["overflow_px"]=slot_overflow(nodes[key],root,parents,limit,bbox,(sx,sy))
            if key in frames:
                x,y,fw,fh=map(float,frames[key])
                lim=[(x-ox)*sx,(y-oy)*sy,(x+fw-ox)*sx,(y+fh-oy)*sy]
                if min(fw,fh)<=0 or any(not math.isfinite(v) for v in lim):
                    raise ValueError("invalid frame")
                if any(bbox[k]<lim[k]-1 for k in [0,1]) or any(bbox[k]>lim[k]+1 for k in [2,3]):
                    raise ValueError(f"{key}: ink outside approved frame {bbox} vs {lim}")
            if key in swatches:
                rgb=ImageColor.getrgb(swatches[key])
                pix=paper.crop(bbox)
                diff=ImageChops.difference(pix,Image.new("RGB",pix.size,rgb))
                a,b,c=diff.split()
                within=ImageChops.lighter(ImageChops.lighter(a,b),c).point(lambda v: 255 if v<6 else 0)
                count=ImageChops.multiply(within,mask.crop(bbox)).histogram()[255]
                if count<min(3,entry["pixels"]):
                    raise ValueError(key+": expected rendered colour absent")
                entry["matched_pixels"]=count
                if key in solids:
                    ratio=count/entry["pixels"]
                    threshold=float(figure.get("solid_minimum",{}).get(key,0.80))
                    if not 0<threshold<=1 or ratio<threshold:
                        raise ValueError(f"{key}: solid fill coverage {ratio:.2%}, need {threshold:.2%}; inspect nested fills or outline")
                    entry.update(fill_fraction=round(ratio,5),minimum=threshold)
            results[key]=entry
    return results


def separate_scripts(node):
    """A missing subscript glyph can replace the font of a whole run in some SVG engines."""
    if (local(node.tag)!="text" or len(node) or node.get("text-anchor")!="start"
        or not re.fullmatch(r"[-+]?[0-9]+(?:\.[0-9]+)?",node.get("y",""))
        or not re.fullmatch(r"[-+]?[0-9]+(?:\.[0-9]+)?",node.get("x",""))
        or any(k in node.attrib for k in ("style","rotate","dx","dy","textLength","writing-mode","direction"))):
        return
    parts=re.split("([₀-₉]+)",node.text or "")
    if len(parts)<2 or not parts[0]:
        return
    node.text=parts[0]
    for part in parts[1:]:
        if part:
            ET.SubElement(node,"{"+SVG+"}tspan",y=node.get("y")).text=part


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


def endpoints(node):
    if local(node.tag)=="line":
        return [tuple(float(node.get(q+i,"0")) for q in "xy") for i in ("1","2")]
    if local(node.tag)=="path":
        m=re.fullmatch(r"\s*M\s*([-.+\d]+)[,\s]+([-.+\d]+)\s*([LHV])\s*([-.+\d]+)(?:[,\s]+([-.+\d]+))?\s*",node.get("d",""))
        if m and (m[3]=="L")==(m[5] is not None):
            start=float(m[1]),float(m[2])
            end={"H":(float(m[4]),start[1]),"V":(start[0],float(m[4])),
                 "L":(float(m[4]),float(m[5] or 0))}[m[3]]
            return start,end


def triangle_direction(marker,start,end,ident):
    """Only infer an axis from a single symmetric triangle with an unambiguous apex."""
    if len(marker)!=1 or marker[0].get("transform") or marker.get("transform"):
        return "review"
    shape=marker[0]
    if local(shape.tag)=="path":
        data=shape.get("d","").strip()
        if not re.fullmatch(r"M[-+.,\s\dL]+[zZ]?",data):
            return "review"
        data=re.sub("[MLzZ]"," ",data)
    elif local(shape.tag)=="polygon":
        data=shape.get("points","")
    else:
        return "review"
    coords=list(map(float,re.split(r"[,\s]+",data.strip())))
    if len(coords)!=6:
        return "review"
    pts=list(zip(coords[::2],coords[1::2]))
    axes=[]
    for i,tip in enumerate(pts):
        a,b=pts[i-1],pts[i-2]
        if math.isclose(math.dist(a,tip),math.dist(b,tip)) and a!=b:
            axes.append(math.atan2(2*tip[1]-a[1]-b[1],2*tip[0]-a[0]-b[0]))
    if len(axes)!=1:
        return "review"
    theta=math.atan2(end[1]-start[1],end[0]-start[0])
    orient=marker.get("orient","0").strip()
    if orient in ("auto","auto-start-reverse"):
        angle=theta
    else:
        try:
            angle=math.radians(float(orient.removesuffix("deg")))
        except ValueError:
            return "review"
    if math.cos(angle+axes[0]-theta)<0.99:
        raise ValueError(ident+": triangular marker points away from the connector direction")
    return "aligned"


def edge_audit(figure,idx):
    # Optional independent geometry for untransformed straight connectors in the edge frame.
    result={}
    for ident,link in figure.get("edge_checks",{}).items():
        if ident not in figure["edges"]:
            raise ValueError("edge check refers to unknown edge "+ident)
        node=idx[ident]
        if node.get("transform"):
            raise ValueError("flatten connector transforms first")
        pts=endpoints(node)
        if not pts:
            raise ValueError("supply a single straight M-L, M-H or M-V edge")
        start,end=pts
        ref=re.fullmatch(r"""url\(\s*['"]?#([^)'"\s]+)['"]?\s*\)""",node.get("marker-end","").strip())
        if node.get("marker-start") or not ref or ref[1] not in idx or local(idx[ref[1]].tag)!="marker":
            raise ValueError("expected a directed end marker at "+ident)
        tolerance=float(link.get("tolerance",2))
        if not 0<=tolerance<math.inf:raise ValueError("bad connector tolerance")
        errors=[math.dist(start,link["start"]),math.dist(end,link["end"])]
        if start==end or not all(x<=tolerance for x in errors):
            raise ValueError("connector direction or endpoint changed at "+ident)
        marker=idx[ref[1]]
        result[ident]=dict(start=start,end=end,error=errors,direction=triangle_direction(marker,start,end,ident))
    return result


def revision_scope(plan,base):
    """A replacement is scoped to one run and same-name entries of an approved series."""
    allowed=plan.get("replace_figures",[])
    if "replace_figures" in plan:
        if plan.get("lock_retained") is not True:
            raise ValueError("replace_figures requires lock_retained=true")
        if (not isinstance(allowed,list) or not allowed
                or not all(isinstance(n,str) and n for n in allowed) or len(set(allowed))!=len(allowed)):
            raise ValueError("replace_figures must list distinct figure names")
    if not plan.get("lock_retained"):
        return {},set()
    if not plan.get("reference_rules"):
        raise ValueError("retained figures need an independent reference")
    prior=json.loads((base/plan["reference_rules"]).read_text("utf-8-sig"))
    keep=prior.get("retained",{})
    if not keep or sign_rules(keep)!=prior.get("retained_sha256"):
        raise ValueError("incomplete approved figure manifest")
    names={f["name"] for f in plan["figures"]}
    if set(keep)-names:
        raise ValueError("retained SVG changed or missing: "+", ".join(sorted(set(keep)-names)))
    if set(allowed)-set(keep):
        raise ValueError("unknown replacement: "+", ".join(sorted(set(allowed)-set(keep))))
    if allowed and names!=set(keep):
        raise ValueError("separate additions from a replacement-only run")
    return keep,set(allowed)


def apply(plan,base,out,portable=False,linked_at=None):
    if linked_at is not None and (portable or "embedded" in plan):
        raise ValueError("choose portable or linked output")
    if "embedded" in plan:
        import tempfile
        from reuse import unpack
        with tempfile.TemporaryDirectory() as tmp:
            return apply(unpack(plan,Path(tmp)),Path(tmp),out,portable=True)
    plan=copy.deepcopy(plan)
    base=Path(base).resolve()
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
    keep,replacing=revision_scope(plan,base)
    sources=Sources.discover(base,plan)
    from plain import index as index_missing
    originals={f["name"]:tree(base/f["source"]) for f in plan["figures"]}
    for f in plan["figures"]:
        if f.get("index_missing"):
            index_missing(*originals[f["name"]])
    sources.hints=surface_hints([(name,pair[1]) for name,pair in originals.items()],sources.styles)
    report=[]
    mapping={}
    for f in plan["figures"]:
        check_stage_roles(plan,f)
        name=f["name"]
        if not re.fullmatch(r"[\w-]+",name):
            raise ValueError("simple output stem required")
        source=base/f["source"]
        root,idx=originals.pop(name)
        expected=sources.expect(f,root,idx,plan,base,pins)
        candidate=base/f.get("candidate",f["source"])
        other,second=tree(candidate)
        if f.get("index_missing"):
            index_missing(other,second)
        if view(root)!=view(other):
            raise ValueError("changed canvas")
        roles=f["roles"]
        if f.get("sync_matching_tips"):
            for table in (idx,second):
                sync_tips(table,roles,plan["styles"])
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
        for key in f.get("isolate_subscripts",[]):
            for table in (idx,second):
                separate_scripts(table[key])
        slots=f.get("slots",{})
        isolates=set()
        ancestry={child:e for e in root.iter() for child in e}
        for ident in slots:
            ancestor=idx[ident]
            while ancestor is not None:
                if any(k in ("fill","color","style","fill-opacity","fill-rule","marker-start","marker-end")
                       or k.startswith("stroke") for k in ancestor.attrib):
                    isolates.add(ident)
                    break
                ancestor=ancestry.get(ancestor)
        def mount(node,source,prefix,area):
            place(node,source,prefix,area,prefix.removeprefix("asset_") in isolates)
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
                mount(node,base/catalog[s["asset"]]["file"],"asset_"+ident,content_box(s))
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
        preview=ink=None
        corrections={}
        for attempt in range(2):
            ET.ElementTree(other).write(svg,encoding="utf-8",xml_declaration=True)
            if not plan.get("preview",True):
                break
            preview=render(svg,out/(name+".png"))
            ink=ink_bounds(svg,out/(name+".png"),f,preview["engine"])
            spills={i:ink[i]["overflow_px"] for i in slots if ink[i].get("overflow_px")}
            if not spills:
                break
            if attempt or any("ink_inset" in slots[i] or slots[i].get("frame",slots[i]["box"])!=slots[i]["box"] for i in spills):
                raise ValueError(f"{name}: inspect strokes extending beyond slots {spills}")
            scale=preview["size"][0]/view(root)[2]
            for ident,pixels in spills.items():
                slot=slots[ident]
                slot["ink_inset"]=(pixels+0.25)/scale
                area=content_box(slot)
                corrections[ident]=dict(overflow_px=pixels,inset=slot["ink_inset"])
                if ident in expected["slots"]:
                    expected["slots"][ident]=(expected["slots"][ident][0],area)
                for index in (idx,second):
                    mount(index[ident],base/catalog[slot["asset"]]["file"],"asset_"+ident,area)
        read,final=tree(svg)
        if fingerprint(root)!=fingerprint(read):
            raise ValueError("serialization drift")
        for role,names in roles.items():
            for ident in names:
                if any(final[ident].get(k)!=str(v) for k,v in plan["styles"][role].items()):
                    raise ValueError("style mismatch "+ident)
        entry=dict(name=name,edge_checks=edge_audit(f,final),rules_sha256=contract["sha256"],source=digest(source),candidate=digest(candidate),svg=digest(svg),viewBox=view(root),
                   nodes=f["nodes"],edges=f["edges"],roles=roles,slots=slots,terms=changes)
        if keep:
            if name in keep and name not in replacing and entry["svg"]!=keep[name]:
                raise ValueError("retained SVG changed or missing: "+name)
            entry["revision"]={"role":"replacement" if name in replacing else "retained" if name in keep else "addition",
                               "prior_svg":keep.get(name),"changed":entry["svg"]!=keep.get(name)}
        entry["source_checks"]=verify_output(expected,final,mount,fingerprint)
        mapping[name]=[]
        for key in f["nodes"]:
            group=final[key]
            words=["".join(n.itertext()) for n in group.iter() if local(n.tag)=="text"]
            bindings=[dict(slot=n.get("id"),stage=f.get("stages",{}).get(n.get("id")),
                           asset=slots[n.get("id")]["asset"]) for n in group.iter() if n.get("id") in slots]
            # Refer to original in-place vector groups when the case supplies no replacement library.
            original_groups=[n.get("id") for n in group if n.get("id") and local(n.tag)=="g" and
                not any(local(a.tag)=="text" or a.get("id") in slots for a in n.iter())]
            mapping[name].append(dict(node=key,labels=words,bindings=bindings,original_groups=original_groups))
        if preview:
            entry.update(preview=preview,ink=ink,ink_corrections=corrections)
            for key,other_key in f.get("separate",[]):
                a,b=(entry["ink"][k]["ink_bounds_px"] for k in (key,other_key))
                if min(a[2],b[2])>max(a[0],b[0]) and min(a[3],b[3])>max(a[1],b[1]):
                    raise ValueError(f"check overlapping ink bounds: {key}, {other_key}")
        else:
            entry["ink"]=None
        report.append(entry)
    sources.finish()
    reuse=copy.deepcopy(plan)
    reuse["node_map"]=mapping
    reuse.pop("model_review",None)
    if sources.files:
        reuse["source_sha256"]=sources.hashes
    reuse["asset_sha256"]=pins
    reuse["baseline_sha256"]=contract["sha256"]
    contract["retained"]={entry["name"]:entry["svg"] for entry in report}
    contract["retained_sha256"]=sign_rules(contract["retained"])
    if plan.get("lock_retained"):
        # The next run starts from this output pair only after the user accepts it.
        reuse.pop("replace_figures",None)
        reuse["reference_rules"]="rules.json"
    save(out/"rules.json",contract)
    if portable:
        from reuse import embed
        embed(reuse,base,sources.files,out)
    elif linked_at is not None:
        # All linked paths are relative to the location of reuse.json, not to the original plan.
        import os
        def relative(path):
            return Path(os.path.relpath((base/path).resolve(),linked_at)).as_posix()
        for fig in reuse["figures"]:
            for key in ("source","candidate"):
                if key in fig:
                    fig[key]=relative(fig[key])
        reuse["assets"]={k:relative(v) for k,v in reuse.get("assets",{}).items()}
        if sources.files:
            reuse["inputs"]={k:relative(v) for k,v in sources.files.items()}
        if reuse.get("reference_rules") and not plan.get("lock_retained"):
            reuse["reference_rules"]=relative(plan["reference_rules"])
    for f in reuse["figures"]:
        f["expected_assets"]={k:v["asset"] for k,v in f.get("slots",{}).items()}
    save(out/"reuse.json",reuse)
    for entry in report:
        entry["reuse_sha256"]=digest(out/"reuse.json")
        entry["rules_file_sha256"]=digest(out/"rules.json")
    save(out/"audit.json",report)
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("plan",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--portable",action="store_true",help="include approved original SVGs, assets and requirement tables inside reuse.json")
    p.add_argument("--linked-at",type=Path,help="rebase reuse paths for the final folder containing reuse.json")
    p.add_argument("--review",type=Path,help="per-figure model review and optional permitted palette")
    a=p.parse_args()
    from source_rules import read_json
    plan=read_json(a.plan)
    if a.review:
        from review import bind
        bind(plan,a.plan.parent,a.review)
    result=apply(plan,a.plan.parent,a.out,a.portable,a.linked_at)
    for row in result:
        model=row["source_checks"]["model_review"]
        if model and model["check_canvas"]:
            print("REVIEW",row["name"],"model aspect differs from viewBox; inspect margins/crop and preserve the source canvas")
    print("see audit.json for structural and rendered coverage:",[r["name"] for r in result])
