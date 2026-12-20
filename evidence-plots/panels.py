"""Complementary views for association, matched change, time and multivariate data."""
from datetime import date
import math
from collections import Counter
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.colors import LinearSegmentedColormap, to_hex
from press import Plate,axis_label,measure,hide,bounds,ticks,INK,BLUE,OCHRE,GREEN,COLORS,SYMBOLS,MUTED,RULE,MM
from groups import ERROR,stack,pack
from records import fmt,need,short

def legend(p,ax,names,x,y):
    rows=[[]]
    for i,n in enumerate(names):
        need("\n" not in n,"Use single-line group names")
        width=measure(n,6.5)+17
        if sum(v[2] for v in rows[-1])+width>p.w and rows[-1]:rows.append([])
        rows[-1].append((i,n,width))
    need(len(rows)<=2 and all(sum(v[2] for v in row)<=p.w for row in rows),"Shorten group labels or widen the legend")
    for j,row in enumerate(rows):
        cursor=x-sum(v[2] for v in row)/2+5
        ypos=y+9.5*((len(rows)-1)/2-j)
        for i,n,width in row:
            p.key(cursor,ypos,i)
            p.text(cursor+6,ypos,n,6.5)
            cursor+=width
def _profile_layout(d,width,h):
    # The lower panels use the very same complete records as the upper scatter and coefficients.
    fields={}
    for key in ("x","y"):
        val=[[r[key] for r in d.groups[g]] for g in d.order]
        data=[v for seq in val for v in seq]
        lo,hi=bounds(data,.075)
        fields[key]=(val,lo,hi)
    allowed=d.s.get("max_height_mm",170)*MM-h-149
    for dia in (3.25,3,2.75,2.5,2.25,2,1.8,1.6,1.4,1.2):
        positions={k:pack(series,lo,hi,width,dia) for k,(series,lo,hi) in fields.items()}
        heights=[max(34,min(48,139/len(d.order)),max((max(v[i],default=0) for v in positions.values()))+dia+14) for i in range(len(d.order))]
        if sum(heights)<=allowed:return fields,positions,heights,dia
    raise ValueError("Marginals cannot be separated at print size. Widen, split or omit them")

def _profile_draw(d,p,plans,left,start,width):
    fields,positions,heights,dia=plans
    zh=d.s.get("lang")=="zh"
    dec=d.s.get("digits",2)
    h=sum(heights)
    d.extra.update(marginal_dot_pt=dia,matched_groups=len(d.order))
    for key,x0,tag,margin in (("x",left,"c",5),("y",start+left,"d",start)):
        series,lo,hi=fields[key]
        name=d.s.get(key+"label",d.s[key])
        group_title=d.s.get("group_label","Group")
        term=group_title[:1].lower()+group_title[1:] if group_title.istitle() else group_title
        title=name+("的分布" if zh else " by "+term)
        p.heading(margin,32+h+23,tag,title)
        p.text(margin+6,32+h+8,d.s.get("group_label","Group"),6.5,True)
        p.text(x0-9,32+h+8,"n",6.5,True,"right")
        edge=x0+width+32
        p.text(edge,32+h+8,"Median",6.5,True,"right")
        ax=p.axis(x0,32,width,h,tag)
        hide(ax)
        ax.set(xlim=(lo,hi),ylim=(0,h),xlabel=axis_label(d,key))
        ticks(ax,"x",7 if key=="x" else 5)
        top=h
        for i,g in enumerate(d.order):
            z=d.stats[i+1]
            y=top-heights[i]/2
            top-=heights[i]
            if i:ax.axhline(top+heights[i],color="#D4DFE3",lw=.35,zorder=0)
            p.text(margin+6,32+y,d.name(g),6.5)
            p.text(x0-9,32+y,z["n"],6.5,False,"right")
            p.text(edge,32+y,fmt(z[key+"_median"],dec),6.5,False,"right")
            if not z["n"]:continue
            ids=[r["row"] for r in d.groups[g]]
            offsets=positions[key][i]
            base=y-(max(offsets)+5)/2
            p.dots(ax,series[i],[base+5+dy for dy in offsets],ids,key+" observations",dia,COLORS[i],alpha=.89)
            if z["n"]>=5:p.line(ax,[z[key+"_q1"],z[key+"_q3"]],[base,base],ids,key+" IQR",INK,1.35,zorder=4)
            p.dots(ax,[z[key+"_median"]],[base],[ids],key+" median",3.95,INK,"D",edgecolors="white",linewidths=.35,zorder=5)

def relation(d):
    from facets import related
    small_multiples=related(d)
    if small_multiples:return small_multiples
    st=d.stats
    w=d.width
    need(len(d.order)<=8,"Split into panels with at most 8 groups")
    raw=[r for r in d.rows if r["status"]=="used"]
    xl,yl=axis_label(d,"x"),axis_label(d)
    xs=[r["x"] for r in raw]
    ys=[r["y"] for r in raw]
    grouped="group" in d.s
    digits=d.s.get("digits",2)
    cname="Pearson r" if d.corr=="pearson" else "Spearman ρ"
    groups=[d.name(z["group"]) for z in st]
    names=[d.name(g) for g in d.order]
    labels=max(measure(g,6.5) for g in groups)
    nums=max(measure(str(z["n"]),6.5) for z in st)
    colw=max([measure(fmt(z["r"],digits),6.5) for z in st]+[14])
    colstart=labels+nums+40
    pad=colw+15
    wide=w>=405 and w*.49-colstart-pad>=63
    L=39
    more=d.s.get("summary_panel",grouped)
    bottom=32
    profile=d.s.get("marginals",False)
    if profile:
        need(wide and w>=175*MM and 2<=len(d.order)<=5,"Use 175–230 mm and 2–5 groups for marginals")
    if not more:
        pw=w-L-12
        h=min(215,pw*.77)
        p=Plate(d,h+60)
        ax=p.axis(L,31,pw,h)
        if grouped:legend(p,ax,names,w/2,h+47)
        else:p.text(w/2,h+47,f"{cname} = {fmt(st[0]['r'],digits)}     n = {st[0]['n']}",6.5,False,"center")
    else:
        if wide:
            h=max(134,min(195,len(st)*26+36))
            start=w*.51
            if profile:
                L=colstart=max(colstart,measure(d.s.get("group_label","Group"),6.5,True)+nums+37)
                pad=max(40,pad)
                bw=w-start-colstart-pad
                need(bw>=95,"Shorten group labels for marginal panels")
                plans=_profile_layout(d,bw,h)
                bottom+=sum(plans[2])+76
                p=Plate(d,h+bottom+39)
                p.orientation="grid"
                ax=p.axis(L,bottom,bw,h,"a")
            else:
                p=Plate(d,h+71)
                p.orientation="row"
                ax=p.axis(L,bottom,start-L-22,h,"a")
                bw=w-start-colstart-pad
            sb=p.axis(start+colstart,bottom,bw,h,"b")
            ytop=h+bottom
            btop=ytop
        else:
            hw=min(150,w*.56)
            h=max(85,len(st)*19+10)
            p=Plate(d,h+hw+112)
            p.orientation="column"
            start=6
            xleft=max(L,start+colstart)
            bw=w-xleft-pad
            need(bw>=76,"Shorten group names or widen for correlations")
            ax=p.axis(xleft,h+79,bw,hw,"a")
            sb=p.axis(xleft,32,bw,h,"b")
            btop=h+32
            ytop=h+79+hw
        p.heading(5,ytop+23,"a",d.s.get("left_title","Individual measurements"))
        p.heading(start,btop+23,"b",d.s.get("right_title","Association by group" if grouped else "Association"))
        xmid=sb.get_position().x0*w
        p.text(start+10,btop+8,d.s.get("group_label","Group"),6.5,True)
        p.text(xmid-9,btop+8,"n",6.5,True,"right")
        p.text(w-6,btop+8,"r" if d.corr=="pearson" else "ρ",6.5,True,"right")
        hide(sb)
        sb.set(xlim=(-1.07,1.07),ylim=(0,len(st)),xlabel=cname,xticks=[-1,-.5,0,.5,1])
        sb.axvline(0,color=MUTED,lw=.55,ls=(0,(3,2.5)),zorder=0)
        for i,z in enumerate(st):
            j=i-int(grouped)
            pool=(j<0)
            yy=len(st)-i-.5
            col=INK if pool else COLORS[j]
            symbol="D" if pool else SYMBOLS[j]
            data=raw if pool else d.groups[z["group"]]
            y=bottom+h*yy/len(st)
            p.text(start+10,y,groups[i],6.5,pool)
            p.text(xmid-9,y,z["n"],6.5,pool,"right")
            p.text(w-6,y,fmt(z["r"],digits),6.5,pool,"right")
            if z["r"] is not None:
                p.dots(sb,[z["r"]],[yy],[[r["row"] for r in data]],"correlation",5.35,col,symbol)
            if not pool:p.key(start+4,y,j)
        if grouped:sb.axhline(len(st)-1,color=RULE,lw=.45)
    for axis,values in (("x",xs),("y",ys)):
        if d.s.get(axis+"log"):
            need(all(v>0 for v in values),"Log axes require positive values")
            a,b=bounds([math.log10(v) for v in values])
            getattr(ax,"set_"+axis+"scale")("log",base=10)
            getattr(ax,"set_"+axis+"lim")(10**a,10**b)
            from matplotlib.ticker import FuncFormatter,LogLocator,NullFormatter
            target=getattr(ax,axis+"axis")
            target.set_major_locator(LogLocator(base=10,subs=(1,2,5) if b-a<2 else (1,)))
            target.set_major_formatter(FuncFormatter(lambda x,_:short(x)))
            target.set_minor_formatter(NullFormatter())
        else:
            getattr(ax,"set_"+axis+"lim")(bounds(values,.075))
            ticks(ax,axis,7 if profile and axis=="x" else 4 if w<405 else 5)
    ax.set(xlabel=xl+("   [log10 scale]" if d.s.get("xlog") else ""),
           ylabel=yl+("   [log10 scale]" if d.s.get("ylog") else ""))
    ctr=Counter((r["x"],r["y"]) for r in raw)
    d.extra.update(unique_coordinates=len(ctr),max_multiplicity=max(ctr.values()))
    for i,g in enumerate(d.order):
        gr=d.groups[g]
        p.dots(ax,[r["x"] for r in gr],[r["y"] for r in gr],[r["row"] for r in gr],
               size=3.35 if profile and len(raw)<500 else 3.7 if len(raw)<500 else 2.6,color=COLORS[i],shape=SYMBOLS[i],linewidths=.25,
               edgecolors="white",alpha=.76 if len(raw)<500 else .58)
    if profile:_profile_draw(d,p,plans,L,start,bw)
    return p

def paired(d):
    if d.s.get("pair_rows"):
        from paired_rows import author
        return author(d)
    w=d.width
    s=d.s
    st=d.stats[0]
    vs=[z["delta"] for z in d.pairs]
    ids=[z["rows"] for z in d.pairs]
    n=len(vs)
    dec=s.get("digits",2)
    labels=s.get("stage_labels",s.get("stages",["Before","After"]))
    need(len(labels)==2,"Supply two stage_labels")
    limits=bounds(vs+[st["low"],st["high"]],.11,0)
    h=145 if w<380 else 174
    p=Plate(d,h+76)
    p.orientation="row"
    L=33
    between=45
    aw=(w-L-between-8)*.51
    bw=w-L-between-8-aw
    a=p.axis(L,28,aw,h,"a")
    b=p.axis(L+aw+between,28,bw,h,"b")
    p.heading(5,h+62,"a","Paired observations")
    p.heading(L+aw+12,h+62,"b",s.get("delta_title","Within-unit change"))
    p.text(L+aw*.5,h+44,"n = 1 pair" if n==1 else f"n = {n} pairs",6.5,False,"center")
    title=ERROR[d.method]
    label=("Mean, "+title if st["low"] is not None else "Mean")+"   "+fmt(st["mean"],dec)
    p.text(w-8-bw/2,h+48,label,6.5,False,"center")
    if st["low"] is not None:
        p.text(w-8-bw/2,h+38,"["+fmt(st["low"],dec)+", "+fmt(st["high"],dec)+"]",6.5,False,"center")
    a.set(xlim=(-.25,1.25),ylim=bounds([z[t] for t in ("before","after") for z in d.pairs],.08),ylabel=axis_label(d))
    a.set_xticks([0,1],labels)
    b.set(xlim=(0,bw),ylim=limits,ylabel=s.get("delta_label","Change")+(" ("+d.unit+")" if d.unit else ""))
    b.set_xticks([bw*.33,bw*.82],["Pairs","Mean"])
    b.axhline(0,ls=(0,(3,2)),lw=.6,color=MUTED,zorder=0)
    for ax in (a,b):ticks(ax,"y",5)
    for z in d.pairs:
        p.line(a,[0,1],[z["before"],z["after"]],z["rows"],"paired values","#90A3AC",.55,alpha=.72)
    for i,(field,col,sym) in enumerate([("before",BLUE,"o"),("after",OCHRE,"^")]):
        p.dots(a,[i]*n,[z[field] for z in d.pairs],ids,field,3.55,col,sym,edgecolors="white",linewidths=.34)
    for size in [3.6,3,2.5,2,1.5,1.15]:
        offsets=stack([(v-limits[0])*h/(limits[1]-limits[0]) for v in vs],size*1.18)
        if max(offsets)<.56*bw:break
    need(max(offsets)<.56*bw,"Too many differences to separate. Widen or use a distribution panel")
    p.dots(b,[bw*.33+v-max(offsets)*.5 for v in offsets],vs,ids,"delta",size,GREEN)
    allrows=[j for idx in ids for j in idx]
    if st["low"] is not None:p.line(b,[bw*.82]*2,[st["low"],st["high"]],allrows,"delta interval",INK,1.25)
    p.dots(b,[bw*.82],[st["mean"]],[allrows],"mean difference",5.6,INK,"D",linewidths=.42,edgecolors="white")
    return p

def trend(d):
    from facets import series
    separated=series(d)
    if separated:return separated
    w=d.width
    names=[d.name(g) for g in d.order]
    need(len(names)<=8,"Split series")
    ts=d.times
    avail=[r for r in d.rows if r["status"]=="used"]
    need(avail,"No observed y")
    extra=len(names)*11 if d.s.get("schedule") or any(z["status"]!="used" for z in d.stats) else 0
    h=min(205,max(116,w*.46))
    left=max([38]+[measure(t,6.5)+18 for t in names] if extra else [38])
    aw=w-left-13
    lo,hi=bounds(ts,.04)
    gap=min(((b-a)*aw/(hi-lo) for a,b in zip(ts,ts[1:])),default=aw)
    small=gap<5.2
    lines=[]
    if extra and small:
        zh=d.s.get("lang")=="zh"
        for g in d.order:
            status=[]
            for code,txt in (("absent","缺行" if zh else "absent"),("missing y","缺值" if zh else "missing value")):
                dates=[short(z["x"]) for z in d.stats if z["group"]==g and z["status"]==code]
                if dates:status.append(txt+"  "+", ".join(dates))
            msg=d.name(g)+"    "+("     ".join(status) if status else "完整" if zh else "complete")
            line=""
            for word in msg.split(" "):
                trial=(line+" "+word).strip() if word else line+" "
                if measure(trial,6.5)>w-15:
                    lines.append(line)
                    line=word
                else:line=trial
            lines.append(line)
        extra=0
    zh=d.s.get("lang")=="zh"
    readings=[short(z["y"]) if z["status"]=="used" else ("缺行" if zh else "No row") if z["status"]=="absent" else ("缺值" if zh else "NA") for z in d.stats]
    span=max(measure(t,6.1,True) for t in readings)
    time_labels=[date.fromordinal(t).strftime("%Y-%m-%d") if d.s.get("date") else short(t) for t in ts]
    table_ok=extra and gap>max(span+2.6,max(measure(t,6.5) for t in time_labels)+6) and span/2<11+.035*aw
    define=bool(table_ok and not zh and any(z["status"]!="used" for z in d.stats))
    reserve=12 if define else 0
    bottom=32+extra+(6 if table_ok else 13 if extra else 0)+len(lines)*10+reserve
    d.extra["gap_display"]="list" if lines else "values" if table_ok else "symbols" if extra else "none"
    overlap=Counter((r["x"],r["y"]) for r in avail)
    d.extra["coincident_positions"]=sum(z>1 for z in overlap.values())
    d.extra["nested"]=bool(d.extra["coincident_positions"] and len(names)==2 and gap>=7)
    p=Plate(d,bottom+h+24)
    ax=p.axis(left,bottom,aw,h)
    ax.set(xlim=bounds(ts,.04),ylim=bounds([r["y"] for r in avail],.10),ylabel=axis_label(d),xlabel=axis_label(d,"x"))
    ticks(ax,"y",5)
    labels=time_labels
    dx=max(measure(x,6.5) for x in labels)+6
    idx=[0]
    for i in range(1,len(ts)-1):
        if min(ts[i]-ts[idx[-1]],ts[-1]-ts[i])*aw/(ax.get_xlim()[1]-ax.get_xlim()[0])>=dx:idx.append(i)
    if len(ts)>1:idx.append(len(ts)-1)
    ax.set_xticks([ts[i] for i in idx],[labels[i] for i in idx])
    if table_ok:need(len(idx)==len(ts),"Schedule labels do not fit")
    if "group" in d.s:legend(p,ax,names,w/2,bottom+h+12)
    elif not extra:
        p.text(left,bottom+h+12,d.s.get("title",d.s["y"]),7,True)
    for i,g in enumerate(d.order):
        known={r["x"]:r for r in d.groups[g]}
        batch=[]
        for j,t in enumerate(ts+[None]):
            r=known.get(t)
            if r and r["y"] is not None:
                batch.append(r)
            else:
                if len(batch)>1:p.line(ax,[v["x"] for v in batch],[v["y"] for v in batch],[v["row"] for v in batch],
                                        "contiguous series",COLORS[i],1.1,ls=["-","--","-.",":"][i%4])
                batch=[]
        points=[r for r in known.values() if r["y"] is not None]
        dia=([5.8,3.75][i] if d.extra["nested"] else max(1.3,min(4,.78*gap)))
        p.dots(ax,[r["x"] for r in points],[r["y"] for r in points],[r["row"] for r in points],
               size=dia,color=COLORS[i],shape=SYMBOLS[i],edgecolors="white",linewidths=.28 if small else .38)
        if extra:
            yy=extra+(1 if table_ok else 11)-i*11+reserve
            p.text(left-7,yy,names[i],6.5,False,"right")
            for j,t in enumerate(ts):
                r=known.get(t)
                x=left+aw*(t-ax.get_xlim()[0])/(ax.get_xlim()[1]-ax.get_xlim()[0])
                if table_ok:
                    p.text(x,yy,readings[len(ts)*i+j],6.1,r is None or r["y"] is None,"center")
                    continue
                marker="x" if r is None else "o"
                p.fig.add_artist(Line2D([x/w],[yy/p.h],transform=p.fig.transFigure,marker=marker,linestyle="none",
                            markerfacecolor=INK if r and r["y"] is not None else "white",markersize=3.1,
                            markeredgewidth=.63,markeredgecolor=INK))
    if define:p.text(w/2,6,"NA = missing value      No row = absent record",6.1,False,"center",color=MUTED)
    if extra and not table_ok:p.text(w/2,7,"Filled, recorded     Open, missing value     Cross, absent row",6.5,False,"center")
    for i,t in enumerate(lines):p.text(7,6+(len(lines)-i-1)*10,t,6.5,color=MUTED)
    return p

def matrix(d):
    w=d.width
    names=[d.labels.get(z,z) for z in d.s["features"]]
    n=len(names)
    dec=d.s.get("digits",2)
    left=max(measure(t,6.5) for t in names)+11
    cell=min((w-left-12)/n,(d.s.get("max_height_mm",170)*MM-60)/n,54)
    need(cell>=max(21,measure(fmt(-.88,dec),6.5)+4),"Matrix too dense. Reduce precision, use wider layout or split")
    total=cell*n
    L=(w-total+left-8)/2
    p=Plate(d,total+54)
    a=p.axis(L,10,total,total)
    a.set(xlim=(0,n),ylim=(n,0))
    a.axis("off")
    # Single-hue strength scale. Signs and exact n are printed, including for grayscale.
    cm=LinearSegmentedColormap.from_list("strength",["#F2F6F8","#B6D6DF","#4789A3","#114059"])
    head="Pearson r" if d.corr=="pearson" else "Spearman ρ"
    p.text(w/2,total+43,head+"    |    Shading by magnitude (0–1)    |    Pairwise n",6.5,True,"center")
    cells=[]
    for i,t in enumerate(names):
        p.text(L-5,10+total-cell*(i+.5),t,6.5,False,"right")
        need(measure(t,6.5)<cell-1,"Shorten column labels with labels")
        p.text(L+(i+.5)*cell,total+23,t,6.5,False,"center")
        for j in range(n):
            z=d.stats[i*n+j]
            r=z["r"]
            color=to_hex(cm(abs(float(r)))) if r is not None else "#e3e3e3"
            rgb=np.array(mpl_rgb(color))
            lum=np.dot(np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4),[.2126,.7152,.0722])
            fg="white" if lum<.18 else "black"
            patch=Rectangle((j,i),1,1,facecolor=color,edgecolor="white",linewidth=.8)
            patch.set_gid(f"cell-{i}-{j}")
            a.add_patch(patch)
            cells.append(dict(gid=patch.get_gid(),row=i,col=j,fill=color,text=fmt(r,dec),
                              box=[L+j*cell,44+i*cell,L+(j+1)*cell,44+(i+1)*cell],**z))
            a.text(j+.5,i+.5-4.2/cell,fmt(r,dec),ha="center",va="center",fontsize=6.5,color=fg)
            a.text(j+.5,i+.5+4.2/cell,"n="+str(z["n"]),ha="center",va="center",fontsize=5.5,color=fg)
    d.extra["cells"]=cells
    return p

def mpl_rgb(hexcolor):
    return [int(hexcolor[i:i+2],16)/255 for i in (1,3,5)]

def histogram(d):
    if d.s.get("peak_bins"):
        from histpeaks import histogram as annotated
        return annotated(d)
    w=d.width
    k=len(d.order)
    need(k<=6,"Split the histogram")
    area=d.s.get("scale","percent")
    need(area in ("percent","count","density"),"scale: count, percent or density")
    if area!="density":need(np.allclose(np.diff(d.edges),d.edges[1]-d.edges[0]),"Unequal bin widths require scale:density")
    vals=[(z["pct"] or 0)/(100*(z["right"]-z["left"])) if area=="density" else z["count"] if area=="count" else z["pct"] or 0 for z in d.stats]
    height=min(166,max(48,235/k))
    p=Plate(d,(height+25)*k+25)
    if k>1:p.orientation="column"
    for i,g in enumerate(d.order):
        y=30+(k-i-1)*(height+25)
        a=p.axis(40,y,w-54,height,chr(97+i) if k>1 else None)
        a.set(xlim=(d.edges[0],d.edges[-1]),ylim=(0,max(vals)*1.09),ylabel={"percent":"Share (%)","count":"Count","density":"Density"}[area])
        ticks(a,"x",6)
        ticks(a,"y",3,area=="count")
        if i==k-1:a.set_xlabel(axis_label(d))
        else:a.tick_params(labelbottom=False)
        heading=d.name(g)+"    n = "+str(len(d.groups[g]))
        if k>1:p.heading(5,y+height+9,chr(97+i),heading)
        else:p.text(40,y+height+9,heading,7,True)
        for j,(low,high) in enumerate(zip(d.edges,d.edges[1:])):
            v=vals[i*(len(d.edges)-1)+j]
            ids=[r["row"] for r in d.groups[g] if low<=r["y"]<high or high==d.edges[-1]==r["y"]]
            a.fill_between([low,high],[v,v],0,color=COLORS[i],alpha=.55,lw=0)
            p.line(a,[low,low,high,high],[0,v,v,0],ids,"bin",COLORS[i],.55)
    return p
