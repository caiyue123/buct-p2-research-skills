"""Bind each printed axis title and tick to an editable SVG node and a PDF baseline."""
import re,math,xml.etree.ElementTree as ET
from records import need,table

def clean(t):
    return " ".join(str(t).split()).replace("−","-")

def register(plate):
    data=[]
    for ax in plate.axes:
        if not ax.axison or not ax.get_visible():continue
        for dim,a in (("x",ax.xaxis),("y",ax.yaxis)):
            if not a.get_visible():continue
            def add(t,role,at=None):
                value=t.get_text()
                if not t.get_visible() or not value.strip():return
                gid="axis-text-"+str(len(data)+1)
                t.set_gid(gid)
                data.append(dict(id=gid,panel=ax._panel,axis=dim,role=role,text=value,
                                 tick=at,rotation=float(t.get_rotation()),pt=float(t.get_fontsize())))
            add(a.label,"title")
            add(a.get_offset_text(),"offset")
            lo,hi=sorted(a.get_view_interval())
            eps=(hi-lo)*1.e-11
            for tick in a.get_major_ticks()+a.get_minor_ticks():
                loc=float(tick.get_loc())
                if lo-eps<=loc<=hi+eps and tick.get_visible():
                    add(tick.label1,"tick",loc)
                    add(tick.label2,"tick",loc)
    return data

def unpack(nodes,goals):
    need({gid for gid in nodes if gid.startswith("axis-text-")}=={q["id"] for q in goals},"Changed SVG axis labels")
    rows=[]
    for z in goals:
        g=nodes[z["id"]]
        group=g.findall(".//{*}text")
        label=clean(" ".join(t.text or "" for t in group))
        need(group and "transform" not in g.attrib and label==clean(z["text"]),"SVG axis text mismatch: "+z["text"])
        for item in group:
            style=item.get("style","")
            anchor=re.search(r"text-anchor:\s*(\w+)",style)
            size=re.search(r"([0-9.]+)px",style)
            transform=item.get("transform","")
            rotation=re.fullmatch(r"rotate\(([-+.0-9]+)\s+([-+.0-9]+)\s+([-+.0-9]+)\)",transform)
            x,y=float(item.get("x")),float(item.get("y"))
            need(anchor and size and abs(float(size[1])-z['pt'])<.025,"SVG axis font size mismatch")
            need((rotation and abs(float(rotation[1])+z["rotation"])<.02 and
                  max(abs(float(rotation[2])-x),abs(float(rotation[3])-y))<.02)
                 or (not transform and not z["rotation"]),"SVG axis rotation changed")
            rows.append(dict(**z,label=item.text or "",anchor=anchor[1],x=x,y=y))
    return rows

def collect(out,d,declared):
    root=ET.parse(out/"figure.svg").getroot()
    nodes={x.get("id"):x for x in root.iter() if x.get("id")}
    items=unpack(nodes,declared)
    d.extra["axis_text"]=items
    d.extra["quantities"]={k:d.s[k] for k in ("x","y","unit","x_unit","xlabel","ylabel","group_label","group_unit") if k in d.s}
    table(out/"axes.csv",items,["id","panel","axis","role","text","tick","rotation","pt","label","anchor","x","y"])

def svg(out,nodes,extra):
    from proof import verify_table
    items=extra["axis_text"]
    if items:verify_table(out/"axes.csv",items)
    goals={z["id"]:{k:v for k,v in z.items() if k not in ("label","anchor","x","y")} for z in items}
    need(unpack(nodes,list(goals.values()))==items,"Moved or restyled SVG axis text")
    return len(items)

def pdf(trace,extra):
    """Each line may match once. Compare physical anchors, angle, size and content."""
    free=list(trace)
    worst=0.
    for z in extra["axis_text"]:
        if not clean(z["label"]):continue
        expected=math.radians(z["rotation"])
        direction=math.cos(expected),-math.sin(expected)
        candidates=[]
        for i,t in enumerate(free):
            if abs(t["size"]-z["pt"])>.04 or math.dist(direction,t["dir"])>.005:continue
            if clean("".join(chr(v[0]) for v in t["chars"]))!=clean(z["label"]):continue
            l,u,r,b=t["bbox"]
            x,y=t["chars"][0][2]
            alpha={"middle":.5,"start":0,"end":1}[z["anchor"]]
            if abs(direction[0])>.99:x=l+(r-l)*(alpha if direction[0]>0 else 1-alpha)
            elif abs(direction[1])>.99:y=u+(b-u)*(alpha if direction[1]>0 else 1-alpha)
            else:raise ValueError("Use horizontal or vertical axis labels")
            candidates.append((math.hypot(x-z["x"],y-z["y"]),i))
        distance,index=min(candidates,default=(math.inf,-1))
        need(distance<1.2,"PDF axis text, size or position mismatch: "+z["label"]+f" ({distance:.2f} pt)")
        del free[index]
        worst=max(worst,distance)
    return dict(labels=len(extra["axis_text"]),max_offset_pt=worst)

def quantities(d):
    fields={k:d.s[k] for k in ("x","y","unit","x_unit","xlabel","ylabel","group_label","group_unit") if k in d.s}
    need(fields==d.extra["quantities"],"Declared axis labels or units changed")
