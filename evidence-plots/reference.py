"""Optional reference column for supplied estimates. Inclusion is tested on unrounded bounds."""
from decimal import Decimal
from fractions import Fraction
import re,xml.etree.ElementTree as ET
from records import need,short

def add(s,z,row):
    from strata import parse
    t=s["reference"]
    raw={k:parse(row[s[k]],s[k]) for k in ("low","y","high","outer_low","outer_high") if k in s}
    need(raw["low"]<=raw["y"]<=raw["high"],"Check the unrounded estimate and interval bounds")
    if "outer_low" in raw:
        need(raw["outer_low"]<=raw["low"] and raw["high"]<=raw["outer_high"],"Check unrounded nesting")
    for k,v in raw.items():
        shown=Decimal(str(z["estimate" if k=="y" else k]))
        need(v.compare(Decimal(str(t)))==shown.compare(Decimal(str(t))),
             "A value is too close to the reference for this numeric scale. Rescale the original measurements")
    for pref in [""]+(["outer_"] if "outer_low" in s else []):
        value=raw[pref+"low"]<=Decimal(str(t))<=raw[pref+"high"]
        need(value==(z[pref+"low"]<=t<=z[pref+"high"]),
             "Printed numeric scale cannot preserve the reference comparison. Rescale the original values")
        z[pref+"contains_reference"]=value
    if "outer_low" in s:need(not z["contains_reference"] or z["outer_contains_reference"],"Non-nested reference statuses")

def word(s,z):
    zh=s.get("lang")=="zh"
    if "outer_low" in s:
        if z["contains_reference"]:return "两者" if zh else "Both"
        if z["outer_contains_reference"]:return ("仅 "+s["outer_interval"] if zh else s["outer_interval"]+" only")
        return "均不含" if zh else "Neither"
    if z["contains_reference"]:return "是" if zh else "Yes"
    return "否" if zh else "No"

def head(s):
    return ("包含 " if s.get("lang")=="zh" else "Includes ")+short(s["reference"])

def caption(d):
    s=d.s
    t=short(s["reference"])
    n=len(d.stats)
    inside=sum(z["contains_reference"] for z in d.stats)
    zh=s.get("lang")=="zh"
    msg="按未舍入的闭区间判断，端点等于参考值也计入。" if zh else "Inclusion uses unrounded bounds and includes equality."
    if "outer_low" in s:
        wider=sum(z["outer_contains_reference"] for z in d.stats)
        if zh:return f"在 {n} 行估计中，{inside} 行的两档区间均包含 {t}，{wider-inside} 行仅较宽区间包含，{n-wider} 行均不包含。"+msg
        return (f"Of {n} rows, {inside} include {t} in both intervals, {wider-inside} in the wider interval only "
                f"and {n-wider} in neither. "+msg)
    if zh:return f"在 {n} 行估计中，{inside} 行的区间包含 {t}。"+msg
    return f"The reference value {t} falls within {inside} of the {n} intervals. "+msg

def recalc(s,z,row,terms):
    from strata import parse
    t=Fraction(str(s["reference"]))
    terms["reference"]=s["reference"]
    for pref in [""]+(["outer_"] if "outer_low" in s else []):
        a,b=[Fraction(parse(row[s[pref+k]],k))for k in ("low","high")]
        active=not (a>t or b<t)
        need(z[pref+"contains_reference"]==active,"Reference membership disagrees with input bounds")
        terms[pref+"contains_reference"]=active
    if s.get("lang")!="zh":
        relation=lambda value:" includes " if value else " excludes "
        ref=short(s["reference"])
        msg=" Check unrounded bounds, including both endpoints. "+s["interval"]+relation(terms["contains_reference"])+ref+"."
        if "outer_low" in s:msg+=" "+s["outer_interval"]+relation(terms["outer_contains_reference"])+ref+"."
        return msg
    result="包含" if terms["contains_reference"] else "不含"
    note=f"按未舍入端点判断是否包含 {short(s['reference'])}，端点相等也算包含。"+s["interval"]+" "+result
    if "outer_low" in s:note+="，"+s["outer_interval"]+" "+("包含" if terms["outer_contains_reference"] else "不含")
    return note+"。"

def read_column(d,out,targets):
    from readback import labels,normalized
    words=labels(out)
    title=head(d.s)
    expected=d.s["reference"]
    data=d.extra.get("reference_line")
    need(data and data["value"]==expected,"Reference guide missing or changed")
    need(any(normalized(t["text"])==normalized(title) and abs(float(t["x"])-data["column_pt"])<.03 for t in words),
         "Reference heading missing")
    got={}
    for row in words:
        route=targets.get(row["id"])
        if not route or route[0]!="estimate":continue
        source=route[1][0]
        if abs(float(row["x"])-data["column_pt"])<.03:
            need(source not in got,"Repeated interval status")
            got[source]=row
    need(len(got)==len(d.stats),"Missing reference judgement")
    for z in d.stats:
        i=d.groups[z["group"]][0]["row"]
        entry=got[i]
        need(normalized(entry["text"])==normalized(word(d.s,z)),"Reference label differs from the original intervals")
        other=[q for q in words if targets.get(q["id"])==("estimate",(i,)) and abs(float(q["x"])-5)<.03]
        need(len(other)==1 and abs(float(other[0]["y"])-float(entry["y"]))<.03,"Reference judgement on the wrong row")

def svg(out,extra):
    guide=extra["reference_line"]
    elem=ET.parse(out/"figure.svg").getroot().find(".//*[@id='reference-guide']")
    need(elem is not None,"Missing reference guide in SVG")
    path=elem.find(".//{*}path")
    need(path is not None and not any("transform" in e.attrib for e in (elem,path)),"Reference transformed")
    style=path.get("style","").replace(" ","").lower()
    need("stroke:#45525b" in style and "stroke-dasharray:" in style and "stroke-width:0.6" in style,"Reference changed in SVG")
    points=[float(t)for t in re.findall(r"-?(?:\d*\.?\d+)(?:[eE][+-]?\d+)?",path.get("d",""))]
    left,top,right,bottom=extra["read_axes"][0]["rect"]
    expect=[guide["x_pt"],bottom,guide["x_pt"],top]
    need(len(points)==4 and all(abs(a-b)<.025 for a,b in zip(points,expect)),"Reference line misplaced in SVG")

def pdf(paths,extra,decoded):
    guide=extra["reference_line"]
    ticks=decoded["axes"][0]["ticks"]
    if len(ticks)<2:
        decoded["review"].append("Verify reference against ticks")
        return
    lo,hi=ticks[0],ticks[-1]
    a,b=[float(t["label"].replace("−","-")) for t in (lo,hi)]
    expected=lo["pt"]+(guide["value"]-a)/(b-a)*(hi["pt"]-lo["pt"])
    rect=extra["read_axes"][0]["rect"]
    lines=[]
    for ob in paths:
        if not ob.get("color") or not ob.get("dashes") or not ob.get("width"):continue
        box=ob["rect"]
        if abs(box.x0-expected)>.10 or box.width>.03:continue
        if max(abs(box.y0-rect[1]),abs(box.y1-rect[3]))>.1:continue
        if abs(ob["width"]-.6)>.01 or abs(ob["stroke_opacity"]-1)>.005 or not any(i.isdigit()for i in ob["dashes"].split(']')[0]):continue
        if tuple(round(255*v)for v in ob["color"])==(69,82,91):lines.append(box.x0)
    need(len(lines)==1 and abs(lines[0]-guide["x_pt"])<.03,"Reference guide absent or off the reconstructed axis")
    decoded["reference"]=dict(value=guide["value"],point=lines[0],error_pt=abs(expected-lines[0]))
