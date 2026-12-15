"""Assign reproducible working IDs without touching the original. Support explicit flat style keys."""
import re

def tag(n):
    return n.tag.split("}")[-1]

def index(root,idx):
    added=[]
    for i,n in enumerate(root.iter()):
        if n.get("id") or not (tag(n) in {"g","text","rect","line","path","polyline","polygon","circle","ellipse"}
                               or n.get("data-role") or n.get("data-frame")):
            continue
        key=f"local_{tag(n)}_{i}"
        while key in idx:
            key+="_"
        n.set("id",key)
        idx[key]=n
        added.append(key)
    return added

def style_roles(style):
    """Translate literal keys only. Do not infer scientific roles or treat an unknown palette as permission."""
    fields={
        "font_family":("label","font-family"),"font_size":("label","font-size"),
        "font_weight":("label","font-weight"),"text_color":("label","fill"),
        "node_fill":("panel","fill"),"node_stroke":("panel","stroke"),
        "node_stroke_width":("panel","stroke-width"),"arrow_color":("edge","stroke"),
        "arrow_width":("edge","stroke-width"),"arrow_stroke_width":("edge","stroke-width")}
    out={}
    for k,v in style.items():
        key=re.sub(r"(?<=[a-z])([A-Z])",r"_\1",k).lower().replace("-","_")
        if key not in fields or type(v) not in (float,int,str):
            raise ValueError(f"normalize style.json: confirm {k!r} then convert to roles with SVG attributes")
        role,attr=fields[key]
        if out.setdefault(role,{}).setdefault(attr,v)!=v:
            raise ValueError("conflicting style: "+key)
    if "stroke" in out.get("edge",{}):
        out["arrowhead"]={"fill":out["edge"]["stroke"]}
    return out

def infer(root,styles,flat):
    """Match only unambiguous objects. Keep the drawing order, existing IDs and transforms."""
    nodes=[]
    proposals={}
    notes=[]
    defs={n for d in root.iter() if tag(d) in {"defs","marker","clipPath","mask","symbol"} for n in d.iter()}
    for n in root.iter():
        if n in defs:
            continue
        ident=n.get("id")
        kind=tag(n)
        if kind=="g":
            cards=[c for c in n if tag(c)=="rect"]
            if len(cards)==1 and any(tag(c)=="text" for c in n):
                nodes.append(ident)
                if flat and "panel" in styles:
                    proposals[cards[0].get("id")]="panel"
        if not flat:
            continue
        if kind=="text" and "label" in styles:
            proposals[ident]="label"
        if n.get("marker-end") or n.get("marker-start"):
            if "edge" in styles:
                proposals[ident]="edge"
        if kind=="rect" and "panel" in styles and set(n.get("class","").split())&{"panel","node","card","box"}:
            proposals[ident]="panel"
    if flat and "arrowhead" in styles:
        markers={n.get("id"):n for n in root.iter() if tag(n)=="marker"}
        for n in root.iter():
            for k in ["marker-end","marker-start"]:
                ref=re.fullmatch(r"url\(#([^)]+)\)",n.get(k,""))
                if not ref:continue
                m=markers.get(ref[1])
                if m is not None and len(m)==1 and tag(m[0]) in {"path","polygon"} and m[0].get("fill")!="none" and "style" not in m[0].attrib:
                    proposals[m[0].get("id")]="arrowhead"
                else:
                    notes.append("check marker colour "+ref[1])
    return set(nodes),proposals,notes
