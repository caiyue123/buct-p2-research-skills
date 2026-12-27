"""Optional annotated histograms with explicit boundaries, row membership and all modal bins."""
from collections import defaultdict
from bisect import bisect_right
from records import need,short
import math,json

DARK="#145b82"
LIGHT="#b4ced7"
EDGE="#50788b"

def bracket(z,last):
    return "["+short(z["left"])+", "+short(z["right"])+("]" if z["right"]==last else ")")

def peaks(d,g):
    rows=[z for z in d.stats if z["group"]==g]
    maximum=max(z["count"] for z in rows)
    return maximum,[bracket(z,d.edges[-1]) for z in rows if maximum and z["count"]==maximum]

def prefix(d,g):
    lab=d.name(g)
    return d.s["group_label"]+" "+lab if d.s.get("group_label") and lab.replace(".","",1).isdigit() else lab

def texts(d,i):
    g=d.order[i]
    label=prefix(d,g)+"    n = "+str(len(d.groups[g]))
    zh=d.s.get("lang")=="zh"
    high,modes=peaks(d,g)
    if not modes:return label,["无有效记录" if zh else "No valid records"]
    peak=("每箱 " if len(modes)>1 else "频数 ")+str(high) if zh else "Peak count "+str(high)+(" each" if len(modes)>1 else "")
    return label,[peak,*modes]

def caption(d):
    zh=d.s.get("lang")=="zh"
    body=[]
    if zh:body.append("深色柱标出每组频数最高的箱，包括全部并列。上方列出箱内原始频数。")
    else:body.append("Dark bars mark the most frequent bins within each group, including ties. Headings report the bin counts.")
    for g in d.order:
        mx,modes=peaks(d,g)
        if not modes:continue
        label=prefix(d,g)
        if zh:
            body.append(label+"的 "+"、".join(modes)+(" 各" if len(modes)>1 else " ")+"有 "+str(mx)+" 条。")
        else:
            groups=", ".join(modes[:-1])+" and "+modes[-1] if len(modes)>1 else modes[0]
            verb=" each contained " if len(modes)>1 else " contained "
            body.append("For "+label+", "+groups+verb+str(mx)+(" observation." if mx==1 else " observations."))
    return "".join(body) if zh else " ".join(body)

def histogram(d):
    from press import Plate,measure,ticks,axis_label,MM
    from matplotlib.patches import Rectangle
    from matplotlib.ticker import FixedLocator,FixedFormatter
    w=d.width
    k=len(d.order)
    need(1<=k<=6,"Split the groups into smaller histogram panels")
    area=d.s.get("scale","percent")
    cols=len(d.edges)-1
    step=(d.edges[-1]-d.edges[0])/cols
    need(all(math.isclose(b-a,step,rel_tol=1e-9,abs_tol=0) for a,b in zip(d.edges,d.edges[1:])),
         "Peak comparisons need equal-width bins. Use scale:density without peak_bins for unequal bins")
    edge_text=[short(e).replace("-","−") for e in d.edges]
    need(len(set(edge_text))==len(d.edges) and all(float(short(e))==e for e in d.edges),
         "Reduce boundary precision or rescale units so the exact bin edges can be printed")
    left=max(39,measure(edge_text[0],6.5)/2+5)
    width=w-left-max(10,measure(edge_text[-1],6.5)/2+4)
    need(width/cols>=6,"Too many bins for this print width")
    def fits(a,b):
        return (b-a)*width/cols>=4+(measure(edge_text[a],6.5)+measure(edge_text[b],6.5))/2
    selected=None
    for stride in range(1,cols+1):
        test=list(range(0,cols,stride))+[cols]
        if all(fits(a,b) for a,b in zip(test,test[1:])):
            selected=test
            break
    need(selected,"Abbreviate or rescale axis edges")
    headers=[]
    for i,g in enumerate(d.order):
        title,parts=texts(d,i)
        start=17 if k>1 else 5
        space=w-5-start
        need(measure(title,7,True)<space,"Shorten the histogram group label or widen")
        available=space-measure(title,7,True)-12
        lines=[""]
        for part in parts:
            item=part.replace("-","−")
            candidate=lines[-1]+"   "+item if lines[-1] else item
            if measure(candidate,6.5,True)>available:
                available=w-5-left
                need(measure(item,6.5,True)<available,"Widen the histogram or use shorter bin labels")
                lines.append(item)
            else:lines[-1]=candidate
        if len(lines)==2 and len(parts)>2:
            detail="   ".join(parts[1:]).replace("-","−")
            if lines[0] and measure(detail,6.5,True)<w-5-left:
                lines=[parts[0],detail]
        headers.append((title,lines))
    overhead=10+12*k+sum(11*(len(a)-1) for _,a in headers)+16*(k-1)+34
    height=min(147,265/k,(d.s.get("max_height_mm",170)*MM-overhead-.1)/k)
    need(height>=43,"Split the figure or shorten bin labels to keep each panel legible")
    p=Plate(d,overhead+k*height)
    if k>1:p.orientation="column"
    cap=max(z["count"] if area=="count" else z["pct"] or 0 for z in d.stats)
    top=10
    d.extra["bin_headers"]=[]
    for i,g in enumerate(d.order):
        title,lines=headers[i]
        if k>1:p.heading(5,p.h-top,chr(97+i),title)
        else:p.text(5,p.h-top,title,7,True)
        d.extra["bin_headers"].append(len(lines))
        for j,txt in enumerate(lines):
            if txt:p.text(w-5,p.h-top-j*11,txt,6.5,True,ha="right")
        top+=(len(lines)-1)*11+12
        y=p.h-top-height
        a=p.axis(left,y,width,height,chr(97+i) if k>1 else None)
        a.set(xlim=(d.edges[0],d.edges[-1]),ylim=(0,cap*1.115),ylabel="Count" if area=="count" else "Share (%)")
        ticks(a,"y",max(3,min(6,int(height/17))),area=="count")
        a.xaxis.set_major_locator(FixedLocator([d.edges[j] for j in selected]))
        a.xaxis.set_major_formatter(FixedFormatter([edge_text[j] for j in selected]))
        if i==k-1:a.set_xlabel(axis_label(d))
        else:a.tick_params(labelbottom=False)
        high,_=peaks(d,g)
        previous=0
        for j in range(cols):
            ix=i*cols+j
            z=d.stats[ix]
            low,upper=z["left"],z["right"]
            v=z["count"] if area=="count" else z["pct"] or 0
            ids=[r["row"] for r in d.groups[g] if low<=r["y"]<upper or upper==d.edges[-1]==r["y"]]
            chosen=bool(high and len(ids)==high)
            colour=DARK if chosen else LIGHT
            rect=Rectangle((low,0),upper-low,v,facecolor=colour,edgecolor="none",linewidth=0)
            rect.set_gid("bin-fill-"+str(ix+1))
            a.add_patch(rect)
            p.line(a,[low,low,upper,upper],[0,v,v,0],ids,"bin",DARK if chosen else EDGE,.66 if chosen else .5)
            # The outline keeps both exact endpoints. A white rule separates equally high neighbours.
            if v and previous:
                a.plot([low,low],[0,min(v,previous)],color="white",lw=.58,zorder=4,solid_capstyle="butt")
            previous=v
        top+=height+16
    return p

def check_labels(d,out,marks):
    """Match header readings, member sets, palette and rectangles to the actual bin counts."""
    from readback import normalized,labels
    import re,xml.etree.ElementTree as ET
    lines=labels(out)
    remaining=iter(lines)
    root=ET.parse(out/"figure.svg").getroot()
    nodes={x.get("id"):x for x in root.iter() if x.get("id","").startswith("bin-fill-")}
    n=len(d.edges)-1
    from strata import parse
    cuts=[parse(x,"edge") for x in d.edges]
    need(len(marks)==4*len(d.stats) and len(nodes)==len(d.stats),"Histogram bars missing or duplicated")
    def text():
        z=next(remaining,None)
        need(z is not None,"Missing visible histogram label")
        return z
    targets={}
    for i,g in enumerate(d.order):
        entries=defaultdict(list)
        for row in d.groups[g]:
            j=min(n-1,bisect_right(d.edges,row["y"])-1)
            need(0<=j<n and row["y"]<=d.edges[-1],"Unclassified observation")
            original=parse(d.raw[row["row"]-1][d.s["y"]],d.s["y"])
            need(cuts[j]<=original and (original<cuts[j+1] or j==n-1 and original==cuts[-1]),
                 "Float conversion moved a record across a boundary. Rescale values before binning")
            entries[j].append(row["row"])
        high=max([len(v) for v in entries.values()]+[0])
        winners=[j for j in range(n) if high and len(entries[j])==high]
        if len(d.order)>1:need(text()["text"]==chr(97+i),"Panel letter moved")
        heading=text()
        title,parts=texts(d,i)
        need(normalized(heading["text"])==normalized(title),"Wrong group or n on histogram")
        targets[heading["id"]]=(i,False)
        expected="".join(normalized(z)for z in parts)
        actual=""
        label_y=float(heading["y"])
        while len(actual)<len(expected):
            piece=text()
            need(piece["anchor"]=="right" and label_y-.05<=float(piece["y"])<=label_y+11.05,"Wrong peak row")
            actual+=normalized(piece["text"])
            targets[piece["id"]]=(i,True)
            label_y=float(piece["y"])
        need(actual==expected and len(winners)==(len(parts)-1),"Incorrect modal bins or tie counts")
        for j in range(n):
            ix=i*n+j
            row=d.stats[ix]
            vertex=marks[ix*4:(ix+1)*4]
            need([int(m["element"])for m in vertex]==[0,1,2,3] and
                 all(m["role"]=="bin" and m["layer"]=="evidence-"+str(ix+1) for m in vertex),"Unexpected bar vertices")
            need(all(json.loads(m["source_rows"])==entries[j] for m in vertex) and row["count"]==len(entries[j]),"Bar members changed")
            need(all(m["color"]==(DARK if j in winners else EDGE)for m in vertex),"Wrong outlined bins")
            need(min(float(m["page_y"]) for m in vertex)>label_y+3,"Bin overlaps its header")
            node=nodes["bin-fill-"+str(ix+1)]
            path=node.find(".//{*}path")
            need(path is not None and "transform" not in path.attrib and "transform" not in node.attrib,"Bar geometry changed")
            fill=DARK if j in winners else LIGHT
            style={a.strip():b.strip()for a,b in (e.split(":",1)for e in path.get("style","").split(";")if ":" in e)}
            need(style.get("fill")==fill and float(style.get("opacity",1))==1 and float(style.get("fill-opacity",1))==1,"Wrong peak fill")
            nums=[float(v)for v in re.findall(r"-?(?:\d*\.?\d+)(?:[eE][+-]?\d+)?",path.get("d",""))]
            need(len(nums) in (8,10),"Unexpected bin shape")
            xy=list(zip(nums[::2],nums[1::2]))[:4]
            for a,m in zip(xy,[vertex[jj]for jj in (0,3,2,1)]):
                need(math.dist(a,(float(m["page_x"]),float(m["page_y"])))<.025,"Bin fill does not match outline")
    need(next(remaining,None)is None,"Unexpected additional histogram readouts")
    return targets

def pdf_fills(paths,marks):
    """Match actual PDF rectangles to the audited outlines, independently of the SVG palette."""
    def rgb(hexcode):return tuple(bytes.fromhex(hexcode[1:]))
    expected=[]
    for j in range(0,len(marks),4):
        bar=marks[j:j+4]
        need(len(bar)==4 and all(m["role"]=="bin" for m in bar),"Malformed bin outline")
        xs=[float(m["page_x"]) for m in bar]
        ys=[float(m["page_y"]) for m in bar]
        # Some PDF readers discard degenerate zero-height fills.
        if max(ys)>min(ys):
            expected.append(((min(xs),min(ys),max(xs),max(ys)),rgb(DARK if bar[0]["color"]==DARK else LIGHT)))
    count=len(expected)
    for ob in paths:
        if not ob.get("fill"):continue
        color=tuple(round(v*255) for v in ob["fill"])
        if color not in (rgb(DARK),rgb(LIGHT)) or ob["rect"].height==0:continue
        matches=[i for i,(box,rgb_) in enumerate(expected) if color==rgb_ and
                 max(abs(a-b) for a,b in zip(box,ob["rect"]))<.025]
        need(len(matches)==1 and ob.get("fill_opacity",1)>.999 and
             len(ob["items"])==1 and ob["items"][0][0]=="re","Unexpected PDF bin fill or geometry")
        expected.pop(matches[0])
    need(not expected,"Missing or recoloured PDF bars")
    return count

def register(d,out,marks,items,elements,links,calculations):
    """Whole bars and group or peak headers select the same raw rows as their outlines."""
    zh=d.s.get("lang")=="zh"
    need(len(items)==len(d.stats),"Histogram bins and marks differ")
    n=len(d.edges)-1
    for j,z in enumerate(d.stats):
        fill=elements["bin-fill-"+str(j+1)]
        fill.set("data-i",str(j))
        fill.set("data-role","bin")
        name=prefix(d,z["group"])
        label=name+" · "+bracket(z,d.edges[-1])+" · "+str(z["count"])+(" 条" if zh else " observations")
        if z["pct"] is not None:label+=" / "+str(z["n"])+" ("+format(z["pct"],".2f")+"%)"
        else:label+=" · 无有效分母" if zh else " · no denominator"
        fill.set("aria-label",label)
        items[j][0]=label
    entries={}
    for gid,(i,subset) in check_labels(d,out,marks).items():
        if (i,subset) not in entries:
            g=d.order[i]
            high,intervals=peaks(d,g)
            indices=[j for j in range(i*n,(i+1)*n) if not subset or (high and d.stats[j]["count"]==high)]
            members=sorted(x for j in indices for x in items[j][1])
            need(len(set(members))==len(members),"Observation in multiple bins")
            need(members==sorted(x for j in indices for x in calculations[j]["focus"]),"Histogram label selection")
            if not subset:need(members==sorted(r["row"] for r in d.groups[g]),"Group members missing")
            if subset and high:need(len(members)==high*len(intervals),"Peak rows missing")
            boxes=[items[j][2] for j in indices or [i*n]]
            x=min(z[0]for z in boxes)
            y=min(z[1]for z in boxes)
            box=[x,y,max(t[0]+t[2] for t in boxes)-x,max(t[1]+t[3]for t in boxes)-y]
            label=prefix(d,g)+" · "+("最高频箱 "+"、".join(intervals) if subset and high else "全部有效观测" if high else "无有效观测")
            if not zh:label=prefix(d,g)+" · "+("Peak bins "+", ".join(intervals) if subset and high else "All eligible observations" if high else "No eligible observations")
            idx=len(items)
            entries[i,subset]=idx
            items.append([label,members,box,False])
            links[idx]=indices
        elements[gid].set("data-i",str(entries[i,subset]))
