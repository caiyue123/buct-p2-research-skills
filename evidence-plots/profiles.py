"""Two measurements on one ordered grid with supplied pointwise bands. No smoothing."""
from collections import Counter
from decimal import Decimal
from fractions import Fraction
import math,statistics
from records import need,num,fmt,short

def fields(s):
    return ["x","y","other"]+(["low","high","other_low","other_high"] if "low" in s else [])

def validate(s):
    need(not set(s).intersection(["group","order","labels","error","independent"]),"profile is wide: one record per numeric coordinate, two columns in the same units")
    need(all(isinstance(s.get(k),str) for k in ("x","y","other","unit","x_unit")),"profile requires x, y, other, unit and x_unit (empty for a calendar year)")
    opts=["low","high","other_low","other_high","interval"]
    if any(k in s for k in opts):need(all(isinstance(s.get(k),str) and s[k].strip() for k in opts),"Provide both sets of bounds and name their common interval")
    need(len(set(s[k] for k in fields(s)))==len(fields(s)),"Use different columns for each profile field")
    pair=s.get("series_labels")
    need(isinstance(pair,list) and len(pair)==2 and all(isinstance(a,str) and a.strip() for a in pair) and pair[0]!=pair[1],
         "Two different series_labels, in y and other order")
    for k in ("schedule","window"):
        if k not in s:continue
        seq=s[k]
        need(isinstance(seq,list) and len(seq)>=2 and (k!="window" or len(seq)==2) and
             all(type(x) in (int,float) and math.isfinite(x) for x in seq) and all(a<b for a,b in zip(seq,seq[1:])),
             "Use increasing numeric "+k+" values")

def bands(s):
    return [("y","low","high"),("other","other_low","other_high")] if "low" in s else []

def reduction(stats):
    return [z for z in stats if z["delta"] is not None and z["selected"]]

def describe(d):
    s=d.s
    known={}
    for r in d.rows:
        x=r["x"]
        need(x is not None and x not in known,"Each profile row needs a unique, valid x")
        known[x]=r
        for c,lo,hi in bands(s):
            a,b,v=r[lo],r[hi],r[c]
            if a is None and b is None:continue
            need(None not in (a,b,v) and a<=v<=b,f"Profile row {r['row']}: bounds must enclose a recorded value or both be absent")
    seq=s.get("schedule",sorted(known))
    need(len(seq)>=2 and set(known)<=set(seq),"schedule must cover every observed x")
    a,b=s.get("window",[seq[0],seq[-1]])
    need(seq[0]<=a<b<=seq[-1],"window must lie within the scheduled span")
    for x in seq:
        r=known.get(x,{})
        z=dict(x=x,y=r.get("y"),other=r.get("other"),delta=None,row=r.get("row"),selected=a<=x<=b)
        if r:
            if z["y"] is not None and z["other"] is not None:
                source=d.raw[z["row"]-1]
                exact=lambda k:Fraction(Decimal(source[s[k]]))
                z["delta"]=float(exact("other")-exact("y"))
                r["status"]="used"
            elif z["y"] is not None or z["other"] is not None:r["status"]="one series only"
            else:r["status"]="no estimates"
        z["status"]=r.get("status","absent row")
        for k in fields(s)[3:]:z[k]=r.get(k)
        d.stats.append(z)
    need(reduction(d.stats),"No observed pairs within the requested span")
    d.times=seq

def summary(d):
    part=reduction(d.stats)
    ys=[z["delta"] for z in part]
    limits=d.s.get("window",[d.times[0],d.times[-1]])
    return dict(start=limits[0],end=limits[1],n=len(ys),mean=statistics.fmean(ys),
                below=sum(y<0 for y in ys),above=sum(y>0 for y in ys),equal=ys.count(0.),
                rows=[z["row"] for z in part])

def verify_data(d,close,record=None):
    s=d.s
    zh=s.get("lang")=="zh"
    missing={str(t).strip() for t in s.get("missing",["","NA","N/A"])}
    seen=set()
    chosen=[]
    total=0
    for z in d.stats:
        i=z["row"]
        x=z["x"]
        if i is None:
            need("schedule" in s and x in s["schedule"] and z["status"]=="absent row","Undeclared missing time")
            continue
        need(i not in seen,"Duplicate profile time")
        seen.add(i)
        from brief import column_codes,masked
        raw=masked(d.raw[i-1],column_codes(s,d.raw[0]))
        def value(k):
            v=raw[s[k]]
            return num(v) if v is not None and v.strip() not in missing else None
        for k in fields(s):close(value(k),z[k],"Profile "+k)
        y,o=value("y"),value("other")
        delta=o-y if y is not None and o is not None else None
        close(delta,z["delta"],"Difference at "+short(x))
        total+=len(fields(s))+1
        if delta is not None and ("window" not in s or s["window"][0]<=x<=s["window"][1]):chosen.append((i,delta))
        if record:
            msg=(s["series_labels"][1]+" − "+s["series_labels"][0]+f" = {short(o)} − ({short(y)}) = {short(z['delta'])}" if delta is not None else "未同时观测两个值，差值缺失。")
            if not zh and delta is None:msg="Missing one or both measurements. No difference is available."
            record(str(x)+" · "+(("无差值" if zh else "no difference") if delta is None else short(z["delta"])),msg,[i],**z)
    need(len(seen)==len(d.raw),"Missing time records")
    part=summary(d)
    need([i for i,x in chosen]==part["rows"],"Averaging window differs from the request")
    close(statistics.mean(x for i,x in chosen),part["mean"],"Mean of paired differences")
    if record:
        msg=f"只对同一位置两个值均有效的 {part['n']} 条记录等权平均。每条先算第二列减第一列。平均差 {short(part['mean'])}，负差 {part['below']} 条，零差 {part['equal']} 条，正差 {part['above']} 条。"
        if not zh:msg=(f"Subtract the first series from the second at each shared position. The {part['n']} complete pairs receive equal weight. "
                       f"Mean difference {short(part['mean'])}. Below zero {part['below']}, zero {part['equal']}, above zero {part['above']}.")
        record(short(part["start"])+"–"+short(part["end"])+(" · 平均差" if zh else " · mean difference"),msg,part["rows"],**part)
    return total+2

def spans(stats,field):
    values=[]
    for z in stats:
        if z[field] is not None:values.append(z)
        else:
            if values:yield values
            values=[]
    if values:yield values

def text(d,en,zh):return zh if d.s.get("lang")=="zh" else en

def parts(d):
    a,b=d.s["series_labels"]
    part=summary(d)
    period=short(part["start"])+"–"+short(part["end"])
    mean=fmt(part["mean"],d.s["digits"]).replace("-","−")
    return b+" − "+a,period,mean+(" "+d.unit if d.unit else ""),part

def rationale(d):
    return text(d,"Both series use the same scale. Differences use positions observed in both series. Gaps are left open.",
                "两条曲线共用量尺，按同一时点计算差值。缺测留空，避免插值。")

def caption(d):
    s=d.s
    direction,period,avg,z=parts(d)
    tr=lambda a,b:text(d,a,b)
    title=s.get("title",tr("Two series and their differences","两组序列及其差值"))
    note=[s.get("design","")]
    labels=s["series_labels"]
    note.append(tr(f"a, {labels[0]} (blue circles) and {labels[1]} (orange squares) share the same scale.",
                   f"a，{labels[0]}（蓝色圆点）与 {labels[1]}（橙色方点）使用相同量尺。"))
    if bands(s):
        note.append(tr(f"Ribbons show the intervals supplied with each series ({s['interval']}).",
                        f"色带使用源表给出的{s['interval']}边界，缺少区间时留空。"))
        if any(len(v)==1 for _,lo,hi in bands(s) for v in spans(d.stats,lo)):
            note.append(tr("Vertical segments show isolated intervals.","单独的区间画为竖线。"))
    note.append(tr(f"b, Differences at matched positions ({direction}). The dashed line marks zero.",
                   f"b，同一位置的差值（{direction}），虚线为零差值。"))
    if "window" in s:note.append(tr("Orange squares mark observed differences within the specified range, taken inclusively.","橙色方点标出选定的闭区间内可计算的差值。"))
    counts=f"{z['below']} were negative, {z['equal']} zero and {z['above']} positive."
    if z["n"]==z["below"]:counts="Every difference was negative."
    if z["n"]==z["above"]:counts="Every difference was positive."
    if z["n"]==z["equal"]:counts="The two values agreed at every paired position."
    note.append(tr(f"Across {period}, the unweighted mean of {z['n']} complete differences was {avg}. "+counts,
                   f"{period} 之间共有 {z['n']} 个完整差值，等权平均为 {avg}，负、零、正差值分别有 {z['below']}、{z['equal']}、{z['above']} 个。"))
    if bands(s):note.append(tr("Separate marginal bounds do not specify uncertainty in the difference.","由两条曲线各自的边界无法推得差值区间。"))
    lost=sum(r["delta"] is None for r in d.stats)
    if lost:note.append(tr(f"No difference was available for {lost} positions. Lines break at missing values.","共有 "+str(lost)+" 个位置无差值。曲线在缺测处断开。"))
    note.extend([s.get("limit",""),tr("Data from ","数据来自 ")+s.get("source",s["input"])+tr(".","。")])
    return "**"+title.rstrip(".。")+tr(".","。")+"** "+" ".join(v for v in note if v)+"\n"

BLUE="#145C8D"
ORANGE="#C35B25"
GREY="#395463"

def draw(d):
    from press import MM,Plate,INK,MUTED,measure,ticks,bounds,axis_label
    from groups import _legend_width,_draw_legend
    from studies import tickspace
    from matplotlib.patches import Polygon
    s=d.s
    st=d.stats
    w=d.width
    delta,period,mean,z=parts(d)
    tr=lambda a,b:text(d,a,b)
    need(w>=150*MM,"Use double width for profiles")
    limits=bounds([z[k] for k in fields(s)[1:] for z in st],.075)
    diffs=bounds([z["delta"] for z in st],.10,0.)
    left=max(tickspace(*limits),tickspace(*diffs))+1
    aw=w-left-12
    b=32
    gutter=46
    h=min(251,s.get("max_height_mm",170)*MM-31-b-gutter)
    need(h>=177,"Increase max_height_mm for profiles")
    ht=h*.59
    hb=h-ht
    p=Plate(d,b+h+gutter+30)
    p.orientation="column"
    a=p.axis(left,b+hb+gutter,aw,ht,"a")
    c=p.axis(left,b,aw,hb,"b")
    xl=bounds(d.times,.013)
    for ax,lim,nb in [(a,limits,6),(c,diffs,4)]:
        ax._numeric="xy"
        ax.set(xlim=xl,ylim=lim)
        ticks(ax,"x",min(10,max(3,len(d.times)-1)),all(float(t).is_integer() for t in d.times))
        ticks(ax,"y",nb)
    unit=(" ("+d.unit+")") if d.unit else ""
    a.set(ylabel=axis_label(d))
    c.set(ylabel=tr("Difference","差值")+unit,xlabel=axis_label(d,"x"))
    a0=tr("Point estimates","估计值")
    if bands(s):a0+=tr(" and ","与")+s["interval"]
    p.heading(5,p.h-10,"a",a0)
    entries=[("o",[BLUE],s["series_labels"][0]),("s",[ORANGE],s["series_labels"][1])]
    length=_legend_width(entries,6.5)
    need(25+measure(a0,7,True)+length<w,"Shorten interval or series_labels")
    _draw_legend(p,entries,w-8-length/2,p.h-10,6.5)
    title=delta
    header=b+hb+15
    p.heading(5,header,"b",title)
    full=period+"     n = "+str(z["n"])+"     "+tr("Mean ","均值 ")+mean
    need(measure(full,6.5)+measure(title,7,True)+34<w,"Shorten labels for difference panel")
    p.text(w-9,header,full,6.5,False,"right")._read_from=[-1,"window"]
    p.line(c,list(xl),[0.,0.],[],"profile zero",color=MUTED,lw=.67,ls=(0,(3,2.7)),zorder=1)
    d.extra["ribbons"]=[]
    for j,(center,low,high) in enumerate(bands(s)):
        shade=[BLUE,ORANGE][j]
        for segment in spans(st,low):
            coords=[(v["x"],v[low]) for v in segment]+[(v["x"],v[high]) for v in segment[::-1]]
            if len(segment)>1:
                patch=Polygon(coords,closed=True,facecolor=shade,alpha=.155,linewidth=0,zorder=1)
                gid="ribbon-"+str(len(d.extra["ribbons"])+1)
                patch.set_gid(gid)
                a.add_patch(patch)
                points=[[(x-xl[0])/(xl[1]-xl[0])*aw+left,p.h-(b+hb+gutter+ht*(y-limits[0])/(limits[1]-limits[0]))] for x,y in coords]
                d.extra["ribbons"].append(dict(id=gid,fill=shade.lower(),opacity=.155,series=center,vertices=points,rows=[z["row"] for z in segment]))
            else:p.line(a,[x for x,y in coords],[y for x,y in coords],[segment[0]["row"]],center+" bounds",color=shade,lw=.74,alpha=.65,zorder=1)
    for key,ax,colour,shape in [("y",a,BLUE,"o"),("other",a,ORANGE,"s"),("delta",c,GREY,"o")]:
        for segment in spans(st,key):
            xs=[row["x"] for row in segment]
            yy=[row[key] for row in segment]
            ids=[row["row"] for row in segment]
            if len(ids)>1:
                art,=ax.plot(xs,yy,color=colour,lw=.78 if key!="delta" else .85,zorder=2,solid_capstyle="butt")
                p.register(ax,art,"line",key+" path",xs,yy,ids)
        for selected in (False,True):
            rows=[row for row in st if row[key] is not None and (key=="delta" and "window" in s and row["selected"])==selected]
            if not rows:continue
            p.dots(ax,[row["x"] for row in rows],[row[key] for row in rows],[row["row"] for row in rows],
                key+" value",size=2.6 if selected else 2.15 if key!="other" else 1.85,color=ORANGE if selected else colour,
                shape="s" if selected else shape,zorder=4,edgecolors="white",linewidths=.18)
    d.extra.update(summary=z)
    return p

def targets(d,out):
    from readback import labels
    title,period,mean,part=parts(d)
    expected=period+"     n = "+str(part["n"])+"     "+text(d,"Mean ","均值 ")+mean
    ln=d.extra["study_labels"]
    need(len(ln)==1,"Missing summary")
    need(any(t["text"]==expected and t["id"] in ln for t in labels(out)),"Window summary changed")
    need(any(t["text"]==title for t in labels(out)),"Subtraction order missing")
    return next(iter(ln))

def check_path(d,out,marks,close):
    import json
    from records import read
    byrow={z["row"]:z for z in d.stats if z["row"]}
    layer={}
    for m in marks:layer.setdefault(m["layer"],[]).append(m)
    dkeys=("y","other","delta")
    counts=Counter()
    series=Counter()
    for group in layer.values():
        role=group[0]["role"]
        if role=="profile zero":
            need(len(group)==2 and all(m["panel"]=="b" and not json.loads(m["source_rows"]) and float(m["y"])==0. for m in group),"Zero changed")
            counts[("zero",0)]+=1
            continue
        key,kind=role.split(" ")
        need(key in dkeys and kind in ("path","value","bounds"),"Unknown profile item")
        ids=[]
        for i,m in enumerate(group):
            rid=json.loads(m["source_rows"])
            if kind=="bounds":rid=rid[0]
            row=byrow[rid]
            ids.append(rid)
            field=key if kind!="bounds" else ("other_" if key=="other" else "")+("low" if i==0 else "high")
            close(row[field],float(m["y"]),"Curve height")
            close(row["x"],float(m["x"]),"Curve position")
            need(m["panel"]==("b" if key=="delta" else "a"),"Curve in wrong panel")
            selected=key=="delta" and kind=="value" and "window" in d.s and row["selected"]
            color=ORANGE if selected or key=="other" else BLUE if key=="y" else GREY
            symbol="line" if kind!="value" else "s" if key=="other" or selected else "o"
            need(color.lower()==m["color"] and symbol==m["symbol"],"Series colour or shape disagrees with legend")
            if kind=="value":counts[(key,rid)]+=1
        if kind=="path":series[(key,tuple(ids))]+=1
        if kind=="bounds":series[(key+" bounds",tuple(ids))]+=1
    expected=Counter((k,z["row"]) for k in dkeys for z in d.stats if z[k] is not None)
    expected[("zero",0)]=1
    edges=Counter((k,tuple(z["row"] for z in rows)) for k in dkeys for rows in spans(d.stats,k) if len(rows)>1)
    expected_ribbons=[]
    from press import bounds
    limits=read(out/"alignment.json")["rects"][0]
    xlim=bounds(d.times,.013)
    ylim=bounds([z[k] for k in fields(d.s)[1:] for z in d.stats],.075)
    for key,lo,hi in bands(d.s):
        for rows in spans(d.stats,lo):
            if len(rows)==1:edges[(key+" bounds",(rows[0]["row"],)*2)]+=1
            else:expected_ribbons.append((key,[z["row"] for z in rows],lo,hi))
    need(counts==expected and series==edges,"Missing data, duplication or a bridge over a gap")
    need(len(expected_ribbons)==len(d.extra["ribbons"]),"Missing band")
    for (key,ids,low,high),band in zip(expected_ribbons,d.extra["ribbons"]):
        need(band["series"]==key and ids==band["rows"] and band["fill"]==(BLUE if key=="y" else ORANGE).lower(),"Ribbon group changed")
        l,b,r,t=limits
        height=d.extra["height_mm"]*72/25.4
        need(len(band["vertices"])==2*len(ids),"Incorrect band length")
        for j,(x,y) in enumerate(band["vertices"]):
            row=byrow[ids[j if j<len(ids) else 2*len(ids)-j-1]]
            close(xlim[0]+(x-l)/(r-l)*(xlim[1]-xlim[0]),row["x"],"Band time")
            close(ylim[0]+(height-y-b)/(t-b)*(ylim[1]-ylim[0]),row[low if j<len(ids) else high],"Band limit")
    need(d.extra["summary"]==summary(d),"Wrong summary")
    targets(d,out)
    return len(marks)+sum(len(band["vertices"]) for band in d.extra["ribbons"])

def band_ink(items,layout,svg):
    import re
    total=0
    for band in layout["ribbons"]:
        expected=band["vertices"]
        def aligned(observed):
            return len(observed)==len(expected) and all(math.dist(a,b)<.06 for a,b in zip(observed,expected))
        if svg:
            node=items[band["id"]]
            path=node.find("{*}path")
            need("transform" not in node.attrib and "transform" not in path.attrib,"SVG ribbon moved")
            paint=path.get("style","").lower()
            need("fill: "+band["fill"] in paint and "opacity: 0.155" in paint,"Wrong ribbon ink")
            points=[(float(x),float(y)) for x,y in re.findall(r"[ML]\s*([-.0-9e+]+)[,\s]+([-.0-9e+]+)",path.get("d"))]
            need(aligned(points),"SVG bounds differ from supplied coordinates")
        else:
            rgb=[int(band["fill"][j:j+2],16)/255 for j in [1,3,5]]
            for obj in items:
                if not obj.get("fill") or abs(obj["fill_opacity"]-band["opacity"])>.003 or math.dist(obj["fill"],rgb)>.008:continue
                cmd=obj["items"]
                if not all(v[0]=="l" for v in cmd):continue
                points=[tuple(cmd[0][1])]+[tuple(v[2]) for v in cmd]
                if len(points)>len(expected) and math.dist(points[0],points[-1])<.02:points.pop()
                if aligned(points):break
            else:raise ValueError("PDF bounds differ from supplied coordinates")
        total+=len(expected)
    return total
