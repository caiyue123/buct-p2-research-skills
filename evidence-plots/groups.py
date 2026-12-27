"""Dot stacks, interval plots and proportions with separate, measured text columns."""
from collections import Counter
import math
from press import Plate,INK,BLUE,GREEN,OCHRE,COLORS,MUTED,RULE,MM,axis_label,measure,bounds,ticks,hide
from records import need,short,fmt

ERROR={"ci95":"95% CI","sd":"±1 SD","se":"±1 SE","none":"Mean"}

def stack(xx,size):
    """One-sided circle packing in physical pt. Never move the measured coordinate."""
    offsets=[0.]*len(xx)
    active=[]
    for j in sorted(range(len(xx)),key=lambda i:xx[i]):
        x=xx[j]
        active=[i for i in active if x-xx[i]<size]
        if active:
            occupied=[]
            for i in active:
                r=math.sqrt(max(0,size*size-(x-xx[i])**2))
                occupied.append((offsets[i]-r,offsets[i]+r))
            y=0.
            for low,high in sorted(occupied):
                if low>y+1e-8:break
                y=max(y,high)
            offsets[j]=y
        active.append(j)
    return offsets

def pack(series,lo,hi,width,diam):
    return [stack([(v-lo)*width/(hi-lo) for v in values],diam*1.13) for values in series]

def _width(vals,head,emphasis=None,style="normal"):
    # Reserve the width of the typeset row, including emphasis and species italics.
    return max(measure(head,6.5,True),max(measure(v,6.5,emphasis[i] if emphasis else False,style) for i,v in enumerate(vals)))

def _fields(d):
    st=d.stats
    n=[str(z.get("n","")) for z in st]
    labels=[d.name(z["group"]) for z in st]
    title=d.s.get("group_label",d.s.get("group","Group"))
    return n,labels,title

def _axis(d,p,left,b,w,h,lo,hi,desc):
    a=p.axis(left,b,w,h)
    hide(a)
    a.set(xlim=(lo,hi),ylim=(0,h),xlabel=desc)
    ticks(a,"x",max(3,min(8,round(w/25))))
    return a

def _ref(d,a):
    ref=d.s.get("reference")
    if ref is not None:a.axvline(ref,color=MUTED,lw=.6,ls=(0,(3,2.8)),zorder=0)

def _rule(p,y,dark=False):
    from matplotlib.lines import Line2D
    p.fig.add_artist(Line2D([5/p.w,1-5/p.w],[y/p.h]*2,transform=p.fig.transFigure,
                              color="#9EB2BD" if dark else "#D3DFE4",lw=.43 if dark else .32))

def _list_modes(z):
    ms=z["modes"]
    if not ms:return ["–" if not z["n"] else "No ties"]
    nums=[short(x) for x in ms]
    if len(set(nums))!=len(ms):nums=list(map(str,ms))
    return [v+" ×"+str(z["frequency"]) for v in nums]

def _wrap(values,width):
    lines=[]
    for item in values:
        need(measure(item,6.5)<=width,"Long mode. Widen or use shorter group labels")
        if lines and measure(lines[-1]+",  "+item,6.5)<=width:lines[-1]+=",  "+item
        else:lines.append(item)
    return lines

def _mean_label(z,dec,method,zh=False):
    value=fmt(z["mean"],dec)
    if z["low"] is not None:return value+"  ["+fmt(z["low"],dec)+", "+fmt(z["high"],dec)+"]"
    if z["n"]==1 and method!="none":
        code={"ci95":"CI","se":"SE","sd":"SD"}[method]
        return value+("  无" if zh else "  No ")+code+" (n = 1)"
    return value

def _split_mean(d):
    a=[fmt(z["mean"],d.s["digits"]) for z in d.stats]
    b=[_mean_label(z,d.s["digits"],d.method,d.s.get("lang")=="zh")[len(v):].strip() or "–" for z,v in zip(d.stats,a)]
    title=ERROR[d.method]
    span=_width(b,title)
    gap=10
    width=gap+span+max(measure(s,6.5,True) for s in ["Mean",*a])
    def draw(p,index,right,y):
        p.text(right-span-gap,y,"Mean" if index is None else a[index],6.5,True,"right")
        p.text(right,y,title if index is None else b[index],6.5,index is None,"right")
    return width,draw

def _legend(d,means,show):
    zh=d.s.get("lang")=="zh"
    def tr(en,cn):return cn if zh else en
    groups=d.stats
    selected=set(d.s.get("highlight",[]))
    live=[i for i,z in enumerate(groups) if z["n"]]
    entries=[]
    if show:
        if any(z["modes"] for z in groups):
            entries.append(("s",["#145B82"],tr("Mode","众数")))
            if any(z["n"]>z["frequency"]*len(z["modes"]) for z in groups):
                entries.append(("o",["#96B3C1"],tr("Other values","其他值")))
        else:entries.append(("o",["#96B3C1"],tr("Observation","观测值")))
    elif selected:
        if any(groups[i]["group"] in selected for i in live):
            entries.append(("s",[OCHRE],tr("Highlighted","重点组")))
        if any(groups[i]["group"] not in selected for i in live):
            entries.append(("o",[BLUE],tr("Other groups","其他组")))
    else:
        colors=[COLORS[i] for i in live] if len(groups)<=5 else [BLUE]
        entries.append(("o",colors,tr("Observation","观测值")))
    entries.append(("D",[INK],tr("Mean","均值") if means else tr("Median","中位数")))
    if d.s.get("box") and any(z["n"]>=2 for z in groups):
        entries.append(("line",["#516574"],tr("Box (1.5 IQR rule)","箱线图 (1.5 IQR)")))
    elif not means and any(z["n"]>=5 for z in groups):
        entries.append(("line",[INK],tr("IQR (n ≥ 5)","四分位区间 (n ≥ 5)")))
    if means and d.method!="none" and any(z["n"]>=2 for z in groups):
        entries.append(("line",[INK],{"ci95":tr("95% Student t CI","95% t 区间"),"se":tr("±1 SE","±1 标准误"),"sd":tr("±1 SD","±1 标准差")}[d.method]))
    return entries

def _keypad(shape,colors):
    return 15 if shape=="line" else 8+4.6*(len(colors)-1)

def _legend_width(entries,size):
    return sum(measure(s,size)+_keypad(shape,c)+10 for shape,c,s in entries)-10

def _draw_legend(p,entries,mid,y,size):
    from matplotlib.lines import Line2D
    offset=mid-_legend_width(entries,size)*.5
    guide=p.d.extra.setdefault("guides",[])
    for shape,colors,description in entries:
        line=shape=="line"
        label_x=offset+_keypad(shape,colors)
        for i,color in enumerate(colors):
            gid="guide-"+str(len(guide)+1)
            x=[offset+1,offset+11] if line else [offset+2.1+4.6*i]
            width=1.4 if line else 3.4
            art=Line2D([v/p.w for v in x],[y/p.h]*len(x),transform=p.fig.transFigure,
                       linestyle="-" if line else "none",linewidth=width,solid_capstyle="butt",
                       marker="None" if line else shape,markersize=width,color=color,markeredgewidth=0)
            art.set_gid(gid)
            p.fig.add_artist(art)
            for j,v in enumerate(x):
                guide.append(dict(layer=gid,element=j,geometry="line" if line else "points",
                                 symbol=shape,size_pt=width,color=color.lower(),opacity=1.,
                                 page_x=v,page_y=p.h-y,label=description,label_x=label_x))
        p.text(label_x,y,description,size)
        offset=label_x+measure(description,size)+10

def distribution(d):
    n,labels,title=_fields(d)
    groups=d.stats
    dec=d.s.get("digits",2)
    means=d.kind=="mean"
    heading=("Mean"+(" ["+ERROR[d.method]+"]" if d.method!="none" else "")) if means else "Median"
    mids=[_mean_label(z,dec,d.method,d.s.get("lang")=="zh") if means else fmt(z["median"],dec) for z in groups]
    show=d.s.get("modes",False)
    modes=[_list_modes(z) for z in groups] if show else []
    w=d.width
    sy=[[r["y"] for r in d.groups[g]] for g in d.order]
    ref=d.s.get("reference")
    transformed=sy
    log=d.s.get("log",False)
    if log:
        need(all(v>0 for ys in sy for v in ys) and (ref is None or ref>0),"Log values and reference must be positive")
        transformed=[[math.log10(v) for v in ys] for ys in sy]
    domain=[v for ys in transformed for v in ys]
    if means:domain.extend(z[t] for z in groups for t in ("low","high"))
    lo,hi=bounds(domain,.042,math.log10(ref) if log and ref is not None else ref)
    emphasis=[z["group"] in d.s.get("highlight",[]) for z in groups]
    style="italic" if d.s.get("italic_labels",False) else "normal"
    L=6+_width(labels,title,emphasis,style)
    N=8+_width(n,"n",emphasis)
    split=means and d.method!="none"
    if split:span,write=_split_mean(d)
    R=7+(span if split else _width(mids,heading,emphasis))
    modehead="Modes × count"
    M=10+_width([",  ".join(t) for t in modes],modehead) if show else 0
    left=L+N+10
    right=w-R-M-10
    # At single-column width the readout occupies its own band, away from the points.
    strips=(show or means) and (w<355 or right-left<140)
    compact=right-left<112 and not strips
    if strips:
        left,right=9,w-9
        nc=L+N+11
        if means:
            mc=w-5
            need(mc-nc>R+3,"Mean readout too wide. Shorten labels or widen")
        else:
            mc=nc+R+13
            room=w-mc-18
            need(room>measure(modehead,6.5,True),"Mode header is too wide. Shorten labels or widen")
            modes=[_wrap(row,room) for row in modes]
    elif compact:
        left=L+9
        right=w-R-9
    near=(not compact and not strips and not show and not means and w>=390)
    if near:
        mc=L+N+R+5
        left,right=mc+14,w-12
    pw=right-left
    need(pw>=79,"Labels or mode list too wide. Use short labels or widen")
    extra=[len(t)*8.7+4 for t in modes] if strips and show else [13. if strips else 0.]*len(n)
    box=d.s.get("box",False)
    reserve_box=6 if box else 0
    def layout(diam):
        dots=pack(transformed,lo,hi,pw,diam)
        ht=[max(24 if compact else 16,min(52,136/len(n)),max(v,default=0)+diam+14+reserve_box)+e for v,e in zip(dots,extra)]
        return dots,ht
    entries=_legend(d,means,show)
    keysize=6.5
    own_line=strips or pw<_legend_width(entries,keysize)+7
    if own_line:
        while _legend_width(entries,keysize)>w-10 and keysize>5.6:keysize-=.2
        need(_legend_width(entries,keysize)<=w-10,"Legend too long. Widen the page")
    keyspace=13 if own_line else 0
    less=means and d.method!="none" and any(not z["n"] for z in groups)
    # Reserve the top axis before laying out many rows so it survives data updates.
    reserve=near and not log and len(groups)>=8
    limit=d.s.get("max_height_mm",170)*MM-55-keyspace-(12 if less else 0)-(12.1 if reserve else 0)
    peak=max((max(Counter(vals).values(),default=0) for vals in sy),default=0)
    dia=None
    for x in [3,2.65,2.3,2,1.8,1.6,1.4,1.25,1.1]:
        if (peak-1)*x*1.13>limit:continue
        positions,heights=layout(x)
        if sum(heights)<=limit:
            dia=x
            break
    dense=dia is None
    if dense:
        need(not d.s.get("require_separation"),"Point packing infeasible at this width. Split groups or allow overlap")
        dia=1.22
        positions,heights=[],[]
        for ys,e in zip(transformed,extra):
            cnt=Counter()
            vals=[]
            for v in ys:
                band=round(1.05*pw*(v-lo)/(hi-lo))
                vals.append((cnt[band]%10)*1.38)
                cnt[band]+=1
            positions.append(vals)
            heights.append(max(24 if compact else 16,max(vals,default=0)+16+reserve_box)+e)
    d.extra.update(overlap=dense,dot_diameter_pt=dia,mode_column=show,strip_layout=strips)
    h=sum(heights)
    b=42 if less else 30
    d.extra.update(adjacent=near,split_mean=split,compact=compact)
    mirror=near and not log and h>193 and h+b+37+keyspace<=d.s.get("max_height_mm",170)*MM
    p=Plate(d,h+b+23+keyspace+(14 if mirror else 0))
    d.extra["top_scale"]=mirror
    if less:
        msg="n = 0 时无均值" if d.s.get("lang")=="zh" else "No estimate for n = 0."
        p.text(w/2,7,msg,6.3,False,"center",color=MUTED)
    ax=_axis(d,p,left,b,pw,h,lo,hi,axis_label(d)+("   [log10 scale]" if log else ""))
    if log:
        from matplotlib.ticker import FuncFormatter,LogLocator,NullFormatter
        ax.set_xscale("log")
        ax.set_xlim(10**lo,10**hi)
        ax.xaxis.set_major_locator(LogLocator(base=10,subs=(1,2,5) if hi-lo<2 or (pw>270 and hi-lo<4) else (1,)))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v,_:short(v)))
        ax.xaxis.set_minor_formatter(NullFormatter())
    _ref(d,ax)
    ax.patch.set_visible(False)
    if near and len(groups)>=6:
        if not log:ticks(ax,"x",max(4,min(10,int(pw/36))))
    if mirror:
        ax.tick_params(axis="x",which="major",top=True,labeltop=True)
        ax.spines["top"].set_visible(True)
        ax.spines["top"].set_color(MUTED)
        ax.spines["top"].set_linewidth(.45)
    head=b+h+10+(14 if mirror else 0)
    p.text(5,head,title,6.5,True)
    if not compact:p.text(nc if strips else L+N,head,"n",6.5,True,"right")
    if M:p.text(w-5,head,modehead,6.5,True,"right")
    if split:write(p,None,w-5,head)
    else:p.text(mc if strips or near else w-M-5,head,heading,6.5,True,"right")
    _draw_legend(p,entries,w/2 if own_line else left+pw/2,head+keyspace,keysize)
    if own_line:_rule(p,head+6.6)
    _rule(p,b+h+(16 if mirror else 2),True)
    top=h
    for i,(z,vs,delta,rh) in enumerate(zip(groups,sy,positions,heights)):
        bold=emphasis[i]
        col=COLORS[i%len(COLORS)] if len(groups)<=5 and not d.s.get("highlight") else BLUE
        if bold:
            col=OCHRE
        if i and (len(groups)>5 or strips):_rule(p,b+top)
        y=top-(rh+extra[i])/2
        pos=b+top-6.8 if strips else b+y
        top-=rh
        p.text(5,pos+4.7 if compact else pos,labels[i],6.5,bold,fontstyle=style)
        if compact:p.text(5,pos-4.7,"n = "+n[i],6.5,color=MUTED)
        else:p.text(nc if strips else L+N,pos,n[i],6.5,bold,"right")
        if split:write(p,i,w-5,pos)
        else:p.text(mc if strips or near else w-M-5,pos,mids[i],6.5,bold,"right")
        if show:
            for j,line in enumerate(modes[i] if strips else [",  ".join(modes[i])]):
                p.text(w-5,pos-j*8.7,line,6.5,False,"right")
        ids=[r["row"] for r in d.groups[z["group"]]]
        if not vs:continue
        usebox=box and len(vs)>1
        a=y-(max(delta)+5)/2-.075 if usebox else y-(max(delta)+5)/2
        peaks=set(z.get("modes",[]))
        for marked in [False,True]:
            chosen=[j for j,x in enumerate(vs) if (x in peaks if show else bold)==marked]
            shade=("#145B82" if marked else "#96B3C1") if show else col
            p.dots(ax,[vs[j] for j in chosen],[a+(8 if usebox else 5)+delta[j] for j in chosen],[ids[j] for j in chosen],
                   size=dia*(.8 if marked else 1.),shape="s" if marked else "o",color=shade,alpha=.55 if dense else .94)
        if means:
            if z["low"] is not None:p.line(ax,[z["low"],z["high"]],[a,a],ids,"interval",INK,1.4,zorder=4)
            p.dots(ax,[z["mean"]],[a],[ids],"mean",3.8,INK,"D",edgecolors="white",linewidths=.38,zorder=5)
            continue
        if usebox:
            from boxes import render
            render(p,ax,z,a,ids)
        elif len(vs)>=5:
            p.line(ax,[z["q1"],z["q3"]],[a,a],ids,"IQR",INK,1.45,zorder=4)
        p.dots(ax,[z["median"]],[a],[ids],"median",3.8,INK,"D",edgecolors="white",linewidths=.38,zorder=5)
    return p

def intervals(d):
    if d.s.get("raw"):return distribution(d)
    n,labels,title=_fields(d)
    est=d.kind=="forest"
    metric="estimate" if est else "mean"
    st=d.stats
    both="outer_low" in d.s
    dec=d.s.get("digits",2)
    domain=[z.get(t) for z in st for t in (metric,"low","high","outer_low","outer_high")]
    lo,hi=bounds(domain,.07,d.s.get("reference"))
    lab=d.s["interval"] if est else ERROR[d.method]
    rows=[fmt(z[metric],dec)+("  ["+fmt(z["low"],dec)+", "+fmt(z["high"],dec)+"]" if z["low"] is not None else "") for z in st]
    if not est:rows=[_mean_label(z,dec,d.method,d.s.get("lang")=="zh") for z in st]
    term=("估计值" if d.s.get("lang")=="zh" else "Estimate") if est else "Mean"
    head2=term+(" ["+lab+"]" if lab!="Mean" else "")
    w=d.width
    L=6+_width(labels,title)
    N=7+_width(n,"n") if any(n) else 0
    split=not est and d.method!="none"
    if split:span,write=_split_mean(d)
    reference_column=d.s.get("reference_column")
    extra=0
    if reference_column:
        from reference import head as heading,word
        ref_labels=[word(d.s,t) for t in st]
        ref_header=heading(d.s)
        extra=11+_width(ref_labels,ref_header)
    R=7+(span if split else _width(rows,head2))+extra
    left=L+N+8
    right=w-R-8
    compact=right-left<92
    if reference_column:
        need(not compact,"Use double-column width or abbreviate labels to include the reference column")
        if both:need(measure(lab+" (thick)    "+d.s["outer_interval"]+" (thin)",6.5,True)<right-left-4,
                     "Abbreviate interval names or widen the forest plot")
    if compact:
        left=L+7
        if w-left-R-9>=77:right=w-R-9
        else:
            R=0
            right=w-9
    if R and right-left<3.1*measure(short((lo+hi)/2),6.5) and not est:
        R=0
        compact=True
        left=L+7
        right=w-9
    if not R:right=w-max(10,max(measure(short(v),6.5) for v in (lo,(lo+hi)/2,hi))/2+4)
    pw=right-left
    need(pw>=70,"Interval plot too narrow. Abbreviate display labels or use double column")
    if not R:need(max(measure(v,6.5) for v in rows)<pw-2,"Numeric readout too wide. Shorten labels or widen")
    rh=max(26 if not R else 22 if compact and N else 14,min(32,110/len(n)))
    gaps=[12 if "section" in z and (i==0 or st[i-1]["section"]!=z["section"]) else 0 for i,z in enumerate(st)]
    h=rh*len(n)+sum(gaps)
    less=not est and d.method!="none" and any(not z["n"] for z in st)
    b=42 if less else 30
    p=Plate(d,h+b+23)
    if less:
        msg="n = 0 时无均值" if d.s.get("lang")=="zh" else "No estimate for n = 0."
        p.text(w/2,7,msg,6.3,False,"center",color=MUTED)
    a=_axis(d,p,left,b,pw,h,lo,hi,axis_label(d))
    if reference_column:
        v=d.s["reference"]
        guide=a.axvline(v,color=MUTED,lw=.6,ls=(0,(3,2.8)),zorder=0)
        guide.set_gid("reference-guide")
        d.extra["reference_line"]=dict(value=v,column_pt=w-5,x_pt=left+pw*(v-lo)/(hi-lo))
    else:_ref(d,a)
    head=b+h+10
    p.text(5,head,title,6.5,True)
    if N and not compact:p.text(L+N,head,"n",6.5,True,"right")
    split=bool(split and R)
    d.extra["split_mean"]=split
    if split:write(p,None,w-5,head)
    elif R:p.text(w-5-extra,head,head2,6.5,True,"right")
    if reference_column:p.text(w-5,head,ref_header,6.5,True,"right")
    band=lab+" (thick)    "+d.s["outer_interval"]+" (thin)" if both else head2
    if not R or both:p.text(left+pw/2,head,band,6.5,True,"center")
    elif not est and d.method!="none":
        guides={"ci95":["Two-sided 95% Student t CI","Two-sided t CI","Student t"],"sd":["Sample standard deviation","Sample SD"],"se":["Standard error","SE"]}[d.method]
        for guide in guides:
            if measure(guide,6.5)<pw-5:
                p.text(left+pw/2,head,guide,6.5,False,"center")
                break
    d.extra["numeric_column"]=bool(R)
    d.extra["compact"]=bool(compact and N)
    _rule(p,b+h+2,True)
    top=h
    for i,z in enumerate(st):
        if i and not est:_rule(p,b+top)
        if gaps[i]:
            p.text(5,b+top-6,z["section"],6.5,True)
            top-=gaps[i]
        y=top-rh/2
        top-=rh
        pos=y+b
        p.text(5,pos+4.5 if compact and N else pos,labels[i],6.5)
        if N:
            if compact:p.text(5,pos-4.5,"n = "+n[i],6.5,color=MUTED)
            else:p.text(L+N,pos,n[i],6.5,False,"right")
        if split:write(p,i,w-5,pos)
        elif R:
            p.text(w-5-extra,pos,rows[i],6.5,False,"right")
            if reference_column:p.text(w-5,pos,ref_labels[i],6.5,False,"right")
        else:
            p.text(left+pw/2,pos-5,rows[i],6.5,False,"center")
            y+=5
        if z[metric] is None: continue
        ids=[r["row"] for r in d.groups[z["group"]]]
        groups=list(dict.fromkeys(row.get('section') for row in st))
        col=([INK,BLUE,GREEN,"#78588C",OCHRE][groups.index(z["section"])%5] if "section" in z else BLUE)
        if z["group"] in d.s.get("highlight",[]):col=OCHRE
        if both:p.line(a,[z["outer_low"],z["outer_high"]],[y,y],ids,"outer interval",INK,.55)
        if z["low"] is not None:
            p.line(a,[z["low"],z["high"]],[y,y],ids,"interval",col,1.85 if both else 1.15,zorder=3)
            if not both:
                for edge in ("low","high"):p.line(a,[z[edge]]*2,[y-1.8,y+1.8],ids,edge,col,.75)
        p.dots(a,[z[metric]],[y],[ids],metric,4.65,col,"o",edgecolors="white",linewidths=.45,zorder=5)
    return p

def counts_and_rates(d):
    """Two linear axes and the same rows. Only measured denominators can have maxima."""
    from records import criterion
    st,w=d.stats,d.width
    n,labels,title=_fields(d)
    cn=d.s.get("lang")=="zh"
    tr=lambda en,zh:zh if cn else en
    need(w>=155*MM,"Use at least 155 mm for the count and rate panels")
    valid=[z for z in st if z["n"]]
    need(valid,"No eligible records")
    peaks=[max(z[key] for z in valid) for key in ("hits","pct")]
    dec=d.s["digits"]
    ylab=criterion(d)
    v=[fmt(z["pct"],dec)+"%" if z["n"] else "–" for z in st]
    hits=[str(z["hits"]) if z["n"] else "–" for z in st]
    nh=tr("Events","事件数")
    ph=tr("Rate","占比")
    nm=14+_width(labels,title)+_width(n,"n")
    x0=nm+13
    cg=18+_width(hits,nh)
    rg=18+_width(v,ph)
    leftspan=(w-x0-cg-rg-30)/2
    need(leftspan>86,"Shorten group names or use a wider figure")
    ng=x0+leftspan+cg-5
    second=ng+23
    h=max(15,min(27,158/len(n)))*len(n)
    b=31
    top=h+b
    p=Plate(d,top+56)
    p.orientation="row"
    a=p.axis(x0,b,leftspan,h,"a")
    r=p.axis(second,b,w-5-rg-second,h,"b")
    for axis in (a,r):
        hide(axis)
        axis.set_ylim(0,h)
    a.set(xlim=(0,max(1,peaks[0]*1.07)),xlabel=tr("Number of events","事件数"))
    if peaks[0]<=5:a.set_xticks(list(range(max(peaks[0]+1,2))))
    else:ticks(a,"x",5,True)
    r.set(xlim=(0,100),xlabel=tr("Share of eligible records (%)","占有效记录的比例 (%)"),xticks=[0,25,50,75,100])
    reminder=tr("Diamonds mark maxima, including ties","菱形表示各列最大值，保留并列")
    need(measure(ylab,7,True)+measure(reminder,6.5)<w-28,"Shorten the event definition or widen the figure")
    p.text(5,top+45,ylab,7,True)
    p.text(w-5,top+45,reminder,6.5,False,"right",color=MUTED)
    _rule(p,top+37,True)
    p.heading(5,top+26,"a",tr("Event count","事件数量"))
    p.heading(second-5,top+26,"b",tr("Within-group percentage","组内占比"))
    p.text(5,top+10,title,6.5,True)
    p.text(nm,top+10,"n",6.5,True,"right")
    p.text(ng,top+10,nh,6.5,True,"right")
    p.text(w-5,top+10,ph,6.5,True,"right")
    _rule(p,top+2,True)
    d.extra.update(compare_counts=True)
    for i,z in enumerate(st):
        y=h*(1-(i+.5)/len(st))
        if i:_rule(p,b+h*(1-i/len(st)))
        pos=y+b
        p.text(5,pos,labels[i],6.5)
        p.text(nm,pos,n[i],6.5,False,"right")
        ids=[row["row"] for row in d.groups[z["group"]]]
        for j,(ax,role,q,number,loc) in enumerate(((a,"event count",z["hits"],hits[i],ng),(r,"percent",z["pct"],v[i],w-5))):
            leader=bool(ids) and q==peaks[j]
            p.text(loc,pos,number,6.5,leader,"right")
            if not ids:continue
            co=OCHRE if leader else BLUE
            if q>0:p.line(ax,[0,q],[y,y],ids,role,co,1.05)
            p.dots(ax,[q],[y],[ids],role,4.6 if leader else 3.95,co,"D" if leader else "o",clip_on=False)
    return p

def rates(d):
    if d.s.get("compare_counts"):return counts_and_rates(d)
    _,labels,title=_fields(d)
    st=d.stats
    w=d.width
    label_span=_width(labels,title)+5
    zh=d.s.get("lang")=="zh"
    fractions=[f"{z['hits']}/{z['n']}" for z in st]
    vals=[fmt(z["pct"],d.s.get("digits",1))+"%" if z["n"] else "–" for z in st]
    counts_header="事件数 / 有效数" if zh else "Events / valid"
    rate_header="比例" if zh else "Rate"
    lost=[str(z["total"]-z["n"]) for z in st]
    lost_header="排除" if zh else "Excluded"
    counts_x=label_span+10+_width(fractions,counts_header)
    excluded=counts_x+8+_width(lost,lost_header)
    right=w-17-max(measure(q,6.5,True) for q in [*vals,rate_header])
    has_loss=right-excluded>=85 and any(z["total"]>z["n"] for z in st)
    left=(excluded if has_loss else counts_x)+12
    d.extra["loss_column"]=has_loss
    need(right-left>=71,"Shorten group labels or widen the rate plot")
    from records import criterion
    ylab=criterion(d) if "cutoff" in d.s else d.s.get("ylabel",d.s["y"])
    h=len(st)*max(16,min(30,92/len(st)))
    p=Plate(d,h+53)
    a=_axis(d,p,left,30,right-left,h,0,100,ylab if "%" in ylab else ylab+" (%)")
    a.set_xticks([0,25,50,75,100])
    p.text(5,h+40,title,6.5,True)
    p.text(counts_x,h+40,counts_header,6.5,True,"right")
    if has_loss:p.text(excluded,h+40,lost_header,6.5,True,"right")
    p.text(w-5,h+40,rate_header,6.5,True,"right")
    _rule(p,h+32,True)
    for i,z in enumerate(st):
        y=h*(1-(i+.5)/len(st))
        if i:_rule(p,30+h*(1-i/len(st)))
        if z["n"]:
            for v in [0,25,50,75,100]:
                a.axvline(v,1-(i+1)/len(st),1-i/len(st),color="#D9E1E3",linewidth=.36,zorder=0)
        p.text(5,y+30,labels[i],6.5)
        p.text(counts_x,y+30,fractions[i],6.5,False,"right")
        if has_loss:p.text(excluded,y+30,lost[i],6.5,False,"right")
        p.text(w-5,y+30,vals[i],6.5,True,"right")
        if not z["n"]:p.text(left,y+30,"无有效记录" if zh else "No valid records",6.3,color=MUTED)
        ids=[r["row"] for r in d.groups[z["group"]]]
        if z["n"]:
            if z["pct"]>0:p.line(a,[0,z["pct"]],[y,y],ids,"percent",BLUE,1.15)
            p.dots(a,[z["pct"]],[y],[ids],"percent",4,BLUE,"o",clip_on=False)
    return p
