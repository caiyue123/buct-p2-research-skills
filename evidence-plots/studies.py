"""Quantitative figure pairs. The second axis asks a distinct comparison question."""
from collections import defaultdict
from math import sqrt, log10, floor, ceil, pi, hypot, sin, cos
from records import need,fmt,short,criterion
from press import INK,MUTED,MM,Plate,ticks,hide,bounds,measure,axis_label
from groups import _draw_legend,_legend_width
from comparisons import contrasts,population

COOL="#286A94"
WARM="#C45428"
SEA="#00594F"
GREY="#8FA2B1"
HUES=[COOL,WARM,SEA,"#805193","#8E354F","#586E39"]
SHAPES=["o","^","s","v","P","X"]
MIX="#263139"

def tr(d,a,b):return b if d.s.get("lang")=="zh" else a

def num(d,value,signed=False):
    if value is None:return "–"
    sign="+" if signed and value>0 else ""
    return sign+fmt(value,d.s["digits"]).replace("-","−")

def rows(d,g):return [v["row"] for v in d.groups[g]]

def gname(d,g):
    if g=="Pooled" and "group" in d.s and d.kind=="relation":return tr(d,"Pooled","合并")
    if g=="All" and "group" not in d.s:return tr(d,"All","全部")
    return d.name(g)

def axis(d,a="y"):
    text=axis_label(d,a)
    return text.replace("unit not reported","单位未注明") if d.s.get("lang")=="zh" else text

def print_value(p,i,field,x,y,value,**kwargs):
    obj=p.text(x,y,value,**kwargs)
    obj._read_from=[i,field]
    return obj

def textwidth(arr,size=6.5,bold=False):return max(measure(v,size,bold) for v in arr)
def tickspace(lo,hi):
    from matplotlib.ticker import MaxNLocator
    marks=MaxNLocator(nbins=6,steps=[1,2,2.5,5,10]).tick_values(lo,hi)
    return max(34,textwidth([short(t).replace("-","−") for t in marks if lo<=t<=hi])+22)

def swarm(x,sep,squares=None,diam=0.):
    """Physical offsets orthogonal to the measured variable.

    Each shape is an axis-aligned box plus a disc. A square has zero
    disc radius, a circle has zero box width. Dilate by the requested
    gap, keeping all centres at their exact measurement.
    """
    active=[]
    result=[0.]*len(x)
    for j in sorted(range(len(x)),key=lambda i:x[i]):
        v=x[j]
        active=[i for i in active if v-x[i]<sep]
        holes=[]
        for i in active:
            dx=v-x[i]
            box_count=(int(squares[i])+int(squares[j])) if squares else 0
            half=.435*diam*box_count
            radius=sep-.5*diam*box_count
            if dx>=half+radius:continue
            a=half+sqrt(max(0.,radius**2-max(0.,dx-half)**2))
            holes.append((result[i]-a,result[i]+a))
        above=below=0.
        for a,b in sorted(holes):
            if a>above+1e-7:break
            above=max(above,b)
        for a,b in sorted(holes,key=lambda t:-t[1]):
            if b<below-1e-7:break
            below=min(below,a)
        result[j]=above if above<-below or above==-below and j%2 else below
        active.append(j)
    return result

def sparse_stack(series,diameter,factor,space,squares=None):
    """Only shrink the mark, never the data or the reporting font."""
    for _ in range(18):
        shifts=[swarm(v,diameter*factor,squares[i] if squares else None,diameter) for i,v in enumerate(series)]
        radii=[max(map(abs,u),default=0)+diameter*.6 for u in shifts]
        if space(radii):return diameter,shifts,radii
        if diameter<=1.05:break
        diameter=max(1.05,diameter*.90)
    raise ValueError("Too many tied observations for this width. Use dist, give the plot more space, or supply justified common bins.")

def headings(d,defaults,widths):
    labels=d.s.get("panel_titles",defaults)
    if "panel_titles" in d.s:
        for text,width in zip(labels,widths):
            need(measure(text,7,True)+16<width,"Shorten the panel heading: "+text)
    return labels

def row_boundary(p,x0,x1,y):
    """A light separator between categorical rows, outside the symbol envelopes."""
    from matplotlib.lines import Line2D
    line=Line2D([x0/p.w,x1/p.w],[y/p.h,y/p.h],transform=p.fig.transFigure,
                color="#d5dde0",linewidth=.34,solid_capstyle="butt",zorder=1)
    p.fig.add_artist(line)

def threshold(d):
    w=d.width
    st=d.stats
    n=len(st)
    need(n<=16,"Use up to 16 groups on the raw threshold plate. For larger tables use a separate count panel.")
    names=[gname(d,g) for g in d.order]
    group=d.s.get("group_label","")
    if not group:group=tr(d,"Group","组别")
    cut=float(d.s["cutoff"]["value"])
    counts=max((z["hits"] for z in st if z["n"]),default=None)
    need(counts is not None,"No values to compare with the cutoff")
    peak=max(z["pct"] for z in st if z["n"])
    # Keep zero as the baseline. Magnify rare percentages without clipping any observations.
    rate_limit=next((v for v in (.1,.2,.5,1,2,5,10,20,25,50) if 0<peak*1.08<=v),100)
    vv=[[float(r["measurement"]) for r in d.groups[g]] for g in d.order]
    lo,hi=bounds([u for vs in vv for u in vs],.045,cut)
    col1=max(textwidth(names),measure(group,6.5,True))+9
    col2=textwidth(["n"]+[str(z["n"]) for z in st],6.5,True)+7
    countw=max(textwidth([str(z["hits"]) for z in st],6.5,True)+6,14)
    ratew=textwidth([num(d,z["pct"])+"%" for z in st],6.5,True)+6
    left=6+col1+col2+6
    gap=19.
    available=w-left-countw-ratew-2*gap-6
    raw=available*.543
    side=(available-raw)/2
    need(side>=57,"Use double width for a raw threshold panel. Shorten group labels or use compare_counts without raw.")
    cx=left+raw+gap+countw/2
    rx=cx+side+gap+countw/2
    seq=[[(v-lo)*raw/(hi-lo) for v in series] for series in vv]
    top=46
    bottom=32
    room=d.s.get("max_height_mm",170)*MM-top-bottom-1
    def size(radii):
        return [max(24 if n>5 else 33,2*r+10) for r in radii]
    flags=[[bool(r["y"]) for r in d.groups[g]] for g in d.order]
    diam,shift,rr=sparse_stack(seq,3.25 if sum(map(len,vv))<190 else 2.10,1.15,lambda r:sum(size(r))<=room,flags)
    heights=size(rr)
    # Print the count and rate close to their data marks. Keep both count and denominator
    # next to a percentage, including on replacement data with different amounts of missingness.
    def fraction(z):
        return str(z["hits"])+"/"+str(z["n"])+"  ("+num(d,z["pct"])+"%)"
    near_width=(w-left-raw-2*gap-13)/2
    near=(d.s.get("readout")!="column" and min(heights)>=27 and
          textwidth([fraction(z) for z in st if z["n"]],6.5,True)+6<near_width)
    if near:
        side=near_width
        cx=left+raw+gap
        rx=cx+side+gap+4
        d.extra["fraction_readout"]=dict(limits=[max(1,counts)*1.09,rate_limit],offset=8.5,padding={})
    h=sum(heights)
    p=Plate(d,h+bottom+top)
    p.orientation="row"
    aa=p.axis(left,bottom,raw,h,"a")
    ab=p.axis(cx,bottom,side,h,"b")
    ac=p.axis(rx,bottom,side,h,"c")
    for ax,lim,desc,number in [(aa,(lo,hi),axis(d),6),(ab,(0,max(1,counts)*1.09),tr(d,"Events","事件数"),5),
                                (ac,(0,rate_limit),tr(d,"Within group (%)","组内比例 (%)"),5)]:
        ax._numeric="x"
        hide(ax)
        ax.set(xlim=lim,ylim=(0,h),xlabel=desc)
        ticks(ax,"x",number,ax is ab)
    # Label the actual cutoff where a tick fits. Keep the full criterion in the key.
    label=lambda value:short(value).replace("-","−")
    cut_width=measure(label(cut),6.5)
    fixed=[v for v in aa.get_xticks() if lo<=v<=hi and
           abs(v-cut)*raw/(hi-lo)>5+(cut_width+measure(label(v),6.5))/2]
    if len(fixed)>=2 and min(cut-lo,hi-cut)*raw/(hi-lo)+gap/2>cut_width/2+2:
        aa.set_xticks(sorted(fixed+[cut]))
    cut_note=label(cut)+(" "+d.unit if d.unit not in ("","unit not reported","单位未注明") else "")
    anchor=left+raw*(cut-lo)/(hi-lo)
    half=measure(cut_note,6.15,True)/2
    if min(anchor-(left-6),left+raw+gap/2-anchor)>half+1:
        p.text(anchor,bottom+h+6,cut_note,6.15,True,ha="center",color=MUTED)
    p.line(aa,[cut,cut],[0,h],[],"cut",color=MUTED,lw=.57,ls=(0,(3,2.5)),zorder=1)
    labels=headings(d,[tr(d,"Individual observations","逐条观测"),tr(d,"Event count","事件数"),
                       tr(d,"Event rate","组内百分率")],[cx-10,rx-cx,w-rx])
    for x0,tag,label in zip([5,cx-3,rx-3],"abc",labels):p.heading(x0,p.h-8,tag,label)
    desc=criterion(d)
    entries=[("o",[GREY],tr(d,"Outside criterion","未达条件")),("s",[SEA],desc)]
    need(_legend_width(entries,6.5)<raw+14,"Shorten the measurement label")
    _draw_legend(p,entries,left+raw/2,p.h-24,6.5)
    highest=tr(d,"Maximum, including ties","最高值（含并列）")
    if not counts:highest=tr(d,"All valid groups tied at zero","所有有效组均为零")
    _draw_legend(p,[("D",[WARM],highest)],(cx+w-5)/2,p.h-24,6.5)
    p.text(5,p.h-26,group,6.5,True)
    p.text(left-11,p.h-26,"n",6.5,True,ha="right")
    cc=[];yy=h
    for i,(z,vv0,ofs,hh) in enumerate(zip(st,vv,shift,heights)):
        g=z["group"];y=yy-hh/2;yy-=hh
        cc.append(y)
        if i<n-1 and 3<=n<=10:row_boundary(p,5,w-5,bottom+yy)
        print_value(p,i,"name",5,bottom+y,names[i],size=6.5)
        print_value(p,i,"n",left-11,bottom+y,str(z["n"]),size=6.5,ha="right")
        for membership,paint in ((0,GREY),(1,SEA)):
            jj=[j for j,r in enumerate(d.groups[g]) if r["y"]==membership]
            p.dots(aa,[vv0[j] for j in jj],[y+ofs[j] for j in jj],[d.groups[g][j]["row"] for j in jj],
                   role="sample",size=diam*(.87 if membership else 1),color=paint,shape="s" if membership else "o")
        for ax,role,k,maximum,end in ((ab,"event count","hits",counts,cx+side+countw),(ac,"percent","pct",peak,w-5)):
            live=z["n"]>0
            v=z[k]
            top=live and v==maximum
            paint=WARM if top else COOL
            if live:
                if v>0:p.line(ax,[0,v],[y,y],rows(d,g),role,color=paint,lw=.84)
                p.dots(ax,[v],[y],[rows(d,g)],role,size=4.0,color=paint,shape="D" if top else "o",
                       clip_on=False,linewidths=.46,edgecolors="white")
            val="–" if not live else str(v) if k=="hits" else num(d,v)+"%"
            if near:
                if k=="pct" and live:val=fraction(z)
                where=d.extra["fraction_readout"]
                start=cx if k=="hits" else rx
                pad=measure(val,6.5,top)/2+1
                where["padding"][k+str(i)]=pad
                rawpoint=start+side*(v or 0)/where["limits"][int(k=="pct")]
                anchor=min(start+side-pad,max(start+pad,rawpoint))
                print_value(p,i,k,anchor,bottom+y+(where["offset"] if live else 0),val,size=6.5,bold=top,ha="center")
            else:print_value(p,i,k,end,bottom+y,val,size=6.5,bold=top,ha="right")
    d.extra.update(centers_pt=cc,diameter=diam,rows_pt=heights)
    return p

def log_ticks(ax,low,high):
    from matplotlib.ticker import NullFormatter, NullLocator
    major=[]
    for marks in ((1,),(1,2,5),(1,1.5,2,3,4,5,6,8)):
        major=[i*10.**j for j in range(floor(log10(low)),ceil(log10(high))+1) for i in marks if low<=i*10.**j<=high]
        if len(major)>=4:break
    if len(major)<2:
        major=[float(short(low+(high-low)*j/5)) for j in range(1,5)]
    if len(major)>10:major=major[::ceil(len(major)/10)]
    need(len(set(major))>1,"Log ticks are indistinguishable, rescale or use linear")
    ax.set_yscale("log")
    ax.set_yticks(major,labels=[short(v) for v in major])
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_minor_formatter(NullFormatter())

def aligned_contrast(d,key,center):
    """Read each group and its contrast across one line of the printed page.

    At narrow widths, for long category labels or for blocked designs,
    retain the independent vertical layout below.
    """
    w=d.width
    s=d.s
    if w<165*MM or "blocks" in s or s.get("log"):return
    st=d.stats
    n=len(st)
    ref=next(z for z in st if z["control"] is None)
    refname=gname(d,ref["group"])
    targets=[z for z in st if z["control"] is not None]
    conf=d.method=="ci95"
    names=[gname(d,z["group"]) for z in st]
    name=s.get("group_label") or tr(d,"Group","组别")
    compared=[gname(d,z["group"])+" − "+refname for z in targets]
    values=[[r["y"] for r in d.groups[z["group"]]] for z in st]
    lo,hi=bounds([v for vs in values for v in vs],.06)
    low,high=bounds([z[q] for z in targets for q in ("delta","low","high")],.115,0.)
    # The point stays at its true coordinate. Clamp only the text, never the interval.
    near=s.get("readout","auto")!="column"
    def ci(z):
        if z["low"] is None:return tr(d,"No CI","无区间")
        return "["+num(d,z["low"],near)+", "+num(d,z["high"],near)+"]"
    contrast_name=tr(d,"Contrast","比较")
    delta_name=tr(d,"Difference","差值")
    refword=tr(d,"Reference","参照")
    # Measure the actual print columns. Both axes have identical physical widths.
    namew=textwidth([name]+names,6.5,True)
    nw=max(measure("n",6.5,True),textwidth([str(z["n"]) for z in st]))
    meanw=textwidth([center]+[num(d,z[key]) for z in st],6.5,True)
    pairw=textwidth([contrast_name,refword]+compared,6.5,True)
    readw=textwidth([delta_name]+[num(d,z["delta"],True) for z in targets],6.5,True)
    if conf:readw=max(readw,textwidth([ci(z) for z in targets],6.35),measure("95% CI",6.2))
    nx=6+namew+10+nw
    mx=nx+11+meanw/2
    x0=mx+meanw/2+11
    xend=w-10 if near else w-6-readw-10
    span=(xend-x0-pairw-30)/2
    if near and readw+10>span:return
    if span<106 or measure(axis(d),7)>span+15:return
    x1=xend-span
    px=x0+span+16+pairw/2
    vx=w-6-readw/2
    bottom,top=33,40
    room=s.get("max_height_mm",170)*MM-bottom-top-1
    projected=[[(v-lo)*span/(hi-lo) for v in vs] for vs in values]
    def sizes(rr):return [max(36 if n>4 else 44,2*r+17) for r in rr]
    if sum(sizes([0.]*n))>room:return
    initial=3.3 if sum(map(len,values))<260 else 2.65
    try:
        diam,offsets,rr=sparse_stack(projected,initial,1.16,lambda r:sum(sizes(r))<=room)
    except ValueError:return
    heights=sizes(rr)
    h=sum(heights)
    p=Plate(d,h+top+bottom)
    p.orientation="row"
    a=p.axis(x0,bottom,span,h,"a")
    b=p.axis(x1,bottom,span,h,"b")
    title,titleb=headings(d,[tr(d,"Individual observations","逐条观测"),tr(d,center+" difference","组间"+center+"差")],
                          [x0+span-6,w-x0-span-14])
    xlabel=tr(d,center+" difference","组间"+center+"差")
    if d.unit and d.unit not in ("unit not reported","单位未注明"):xlabel+=" ("+d.unit+")"
    if measure(xlabel,7)>span+10:
        import matplotlib.pyplot as plt
        plt.close(p.fig)
        return
    for ax,limits,label in [(a,(lo,hi),axis(d)),(b,(low,high),xlabel)]:
        ax._numeric="x"
        hide(ax)
        ax.set(xlim=limits,ylim=(0,h),xlabel=label)
        ticks(ax,"x",7)
    gaps=[]
    zero=x1+span*(0-low)/(high-low)
    split=x0+span+13
    p.heading(6,p.h-9,"a",title)
    p.heading(split,p.h-9,"b",titleb)
    header=p.h-26
    headers=[(6,name,"left"),(nx,"n","right"),(mx,center,"center"),(px,contrast_name,"center")]
    if not near:headers.append((vx,delta_name,"center"))
    for x,t,ha in headers:
        p.text(x,header,t,6.5,True,ha=ha,color=MUTED)
    entries=[("o",[COOL],tr(d,"Observation","实测值")),("D",[SEA],center)]
    need(_legend_width(entries,6.5)<span+3,"Shorten the labels or widen the plot.")
    _draw_legend(p,entries,x0+span/2,header,6.5)
    # No example symbol in the control row. Both keys sit above the rule.
    delta_key=[("D",[WARM],tr(d,"Difference","差值"))]
    if conf and any(z["low"] is not None for z in targets):
        delta_key.append(("line",[INK],tr(d,"95% Welch t CI","95% Welch t 区间")))
    if _legend_width(delta_key,6.5)>span:
        delta_key[0]=("D",[WARM],tr(d,"Estimate","差值"))
    sizes_key=[size for size in (6.5,6.25,6.0,5.75) if _legend_width(delta_key,size)<=span+2]
    need(sizes_key,"Difference key exceeds the available width. Use shorter labels.")
    _draw_legend(p,delta_key,x1+span/2,header,sizes_key[0])
    row_boundary(p,5,w-5,h+bottom+3)
    centers=[]
    median_pts=[]
    delta_pts=[]
    if near:d.extra["direct_readout"]={"limits":[low,high],"anchors":{}}
    y=h
    for i,(z,hh,shift) in enumerate(zip(st,heights,offsets)):
        row=y-hh/2
        y-=hh
        if i<n-1:row_boundary(p,5,w-5,bottom+y)
        centers.append(row)
        g=z["group"]
        ids=rows(d,g)
        for field,x,t,ha in (("name",6,names[i],"left"),("n",nx,str(z["n"]),"right"),("center",mx,num(d,z[key]),"center")):
            print_value(p,i,field,x,bottom+row,t,size=6.5,bold=field!="n",ha=ha,color=SEA if field=="center" else INK)
        # Centre the full dot cloud and its separate summary diamond on the category row.
        offlo=min(shift,default=0.)
        offhi=max(shift,default=0.)
        cy=row+3.7-(offlo+offhi)/2
        dy=cy+offlo-diam/2-4.2
        median_pts.append(dy)
        if ids:
            p.dots(a,values[i],[cy+t for t in shift],ids,"sample",size=diam,color=COOL)
            p.dots(a,[z[key]],[dy],[ids],"center",size=4.0,color=SEA,shape="D")
        if z["control"] is None:
            p.text(px,bottom+row,refword,6.5,ha="center",color=MUTED)
            continue
        delta_pts.append(row)
        both=sorted(ids+rows(d,z["control"]))
        if z["low"] is not None:
            p.line(b,[z["low"],z["high"]],[row,row],both,"confidence",color=INK,lw=1.1,zorder=2)
            for endpoint in [z["low"],z["high"]]:
                p.line(b,[endpoint,endpoint],[row-3,row+3],both,"cap",color=INK,lw=.85,zorder=2)
        if z["delta"] is not None:
            p.dots(b,[z["delta"]],[row],[both],"difference",size=5.0,color=WARM,shape="D",linewidths=.5,edgecolors="white")
        print_value(p,i,"pair",px,bottom+row,names[i]+" − "+refname,size=6.5,ha="center")
        if near:
            anchor=x1+span*((z["delta"] if z["delta"] is not None else 0)-low)/(high-low)
            fit=max(measure(num(d,z["delta"],True),6.5,True),measure(ci(z),6.35) if conf else 0)/2+2
            vx=min(xend-fit,max(x1+fit,anchor))
            d.extra["direct_readout"]["anchors"][str(i)]=[vx,fit]
            if abs(zero-vx)<fit+1:
                gaps.append((row+5,row+15))
                if conf:gaps.append((row-15,row-5))
        print_value(p,i,"delta",vx,bottom+row+(10 if near else 5.1 if conf else 0),num(d,z["delta"],True),size=6.5,bold=True,ha="center")
        if conf:print_value(p,i,"CI",vx,bottom+row-(10 if near else 5.1),ci(z),size=6.35,ha="center")
    # Interrupt only the dashed guide, with a 10 pt window for each adjacent readout.
    # Each comparison keeps a visible zero in the same band as its estimate and caps.
    parts=[]
    last=0
    for start,end in sorted(gaps)+[(h,h)]:
        if start>last:
            parts.append([last,start])
            p.line(b,[0,0],[last,start],[],"zero",color=MUTED,lw=.61,ls=(0,(3,2.8)),zorder=1)
        last=max(end,last)
    if near:d.extra["direct_readout"]["zero_parts"]=parts
    d.extra.update(contrast_rows=True,centers_pt=centers,delta_centers_pt=delta_pts,center_points=median_pts,
                   rows_pt=heights,diameter=diam,centers_field=key)
    return p

def contrast(d):
    st=d.stats
    w=d.width
    s=d.s
    key=s.get("center","mean")
    center=(tr(d,"Mean","均值") if key=="mean" else tr(d,"Median","中位数"))
    pairs=contrasts(d)
    block="blocks" in s
    n=len(st)
    need(n<=12 and len(pairs)<=7,"Use a maximum of 12 arms and 7 contrasts. Split the question into coherent subsets.")
    aligned=aligned_contrast(d,key,center)
    if aligned is not None:return aligned
    conf=d.method=="ci95"
    both=[z for z in st if z["control"] is not None]
    vv=[[r["y"] for r in d.groups[g]] for g in d.order]
    log=s.get("log",False)
    vals=[(log10(y) if log else y) for v in vv for y in v]
    l,u=bounds(vals,.055)
    lo,hi=(10.**l,10.**u) if log else (l,u)
    vmin,vmax=bounds([z[k] for z in both for k in ("delta","low","high")],.11,0.)
    ml=tickspace(lo,hi) if not log else max(34,textwidth([short(10.**i) for i in range(floor(l),ceil(u)+1)])+22)
    gap=tickspace(vmin,vmax)+9
    available=w-ml-gap-7
    proportion=max(.50,min(.71,n/(n+len(pairs)*1.26)))
    if block and not conf:proportion=.686
    aw=available*proportion
    bx=ml+aw+gap
    bw=available-aw
    maxcols=max([measure("["+num(d,z["low"])+", "+num(d,z["high"])+"]",6.2)+3 for z in both if z["low"] is not None]+[30.])
    stack=w<375 or bw/len(pairs)<maxcols
    if stack:
        ml=bx=max(ml,gap-9)
        bw=aw=w-ml-7
    gap_a=8 if block else 0
    cella=(aw-gap_a*(n//2-1))/n if block else aw/n
    cellb=bw/len(pairs)
    need(cella>=23 and cellb>28,"Use double column for the comparison or split by study")
    top=(56 if conf or block else 44)
    bottom=47 if block else 43
    foot=bottom
    second=55 if conf or block else 42
    room=d.s.get("max_height_mm",170)*MM-top-bottom-1
    if stack:
        height=min(148 if w>400 else 134,(room-second-foot)/2)
        bottom+=second+height+foot
    else:height=min(room,212 if n>5 else 165 if w>410 else 133)
    need(height>=85,"Increase max_height_mm to preserve raw readings")
    p=Plate(d,top+height+bottom)
    p.orientation="column" if stack else "row"
    # Slot coordinates are physical points. Density shifts only on the categorical axis.
    a=p.axis(ml,bottom,aw,height,"a")
    b=p.axis(bx,foot,bw,height,"b")
    for ax in (a,b):ax._numeric="y"
    if log:log_ticks(a,lo,hi)
    a.set(xlim=(0,aw),ylim=(lo,hi),ylabel=axis(d)+(tr(d," [log10 scale]"," [常用对数轴]") if log else ""))
    if not log:ticks(a,"y",6)
    label=tr(d,"Difference","差值")
    unit=d.unit
    if unit and unit not in ("unit not reported","单位未注明"):label+=" ("+unit+")"
    b.set(xlim=(0,bw),ylim=(vmin,vmax),ylabel=label)
    ticks(b,"y",5)
    title,titleb=headings(d,[tr(d,"Observed values","实测分布"),tr(d,center+" difference","组间"+center+"差")],
                          [ml+aw,w-8 if stack else w-ml-aw-10])
    p.heading(4,p.h-10,"a",title)
    if block:
        ref,target=s["arm_labels"]
        direction=target+" − "+ref
    else:
        direction=tr(d,"Relative to ","相对 ")+gname(d,pairs[0][1])
        if s.get("group_label"):direction=tr(d,"Relative to ","相对 ")+s["group_label"]+" "+gname(d,pairs[0][1])
    btop=foot+height+second if stack else p.h
    p.heading(4 if stack else ml+aw+8,btop-10,"b",titleb)
    detail=tr(d,"Two-sided 95% Welch t CI","双侧 95% Welch t 区间") if conf else tr(d,"Descriptive","描述性比较")
    if block:
        entries=[("o",[COOL],ref+tr(d," (left)","（左）")),
                 ("o",[WARM],target+tr(d," (right)","（右）")),("line",[INK],center)]
        if _legend_width(entries,6.5)>=aw+20:
            entries=[("o",[COOL],ref),("o",[WARM],target),("line",[INK],center)]
    else:entries=[("o",[COOL],tr(d,"Reference","参考组")),("o",[WARM],tr(d,"Comparison","比较组")),("line",[INK],center)]
    full=_legend_width(entries,6.5)
    need(full<aw+20 and measure(direction,6.5,True)<bw+gap-10,"Shorten labels or widen the figure for the group key")
    if full+measure(title,7,True)+24<aw+ml:
        _draw_legend(p,entries,ml+aw-full/2,p.h-10,6.5)
    else:_draw_legend(p,entries,ml+aw/2,p.h-23,6.5)
    allowance=w-8 if stack else w-ml-aw-8
    def fits(text):return measure(titleb,7,True)+measure(text,6.5)+25<allowance
    if conf and not fits(detail):detail=tr(d,"95% Welch CI","95% Welch 区间")
    if fits(detail):p.text(w-7,btop-10,detail,6.5,ha="right",color=MUTED)
    elif conf:
        need(not block,"Shorten the difference heading to fit the confidence level")
        p.text(w-7,btop-21,detail,6.5,ha="right",color=MUTED)
    if block:p.text(bx+bw/2,btop-22,direction,6.5,True,ha="center")
    if measure(center,6.2,True)<ml-6:
        p.text(ml-3,bottom+height+10,center,6.2,True,ha="right",color=MUTED)
    side_room=bx if stack else bx-ml-aw
    if conf and max(measure(label,6.2,True),measure("95% CI",6.2))<side_room-6:
        p.text(bx-3,foot+height+21,label,6.2,True,ha="right",color=MUTED)
        p.text(bx-3,foot+height+10,"95% CI",6.2,ha="right",color=MUTED)
    series=[[((log10(v) if log else v)-l)*height/(u-l) for v in vs] for vs in vv]
    initial=min(4.3,cella/9) if n<=5 else 2.8
    def feasible(radii):
        return all(v<=cella/2-.92 for v in radii)
    diam,shift,rad=sparse_stack(series,initial,1.12,feasible)
    lines=[]
    at=[(i+.5)*cella+(i//2*gap_a if block else 0) for i in range(n)]
    bt=[(i+.5)*cellb for i in range(len(pairs))]
    a.set_xticks(at,labels=[""]*n)
    b.set_xticks(bt,labels=[""]*len(bt))
    p.line(b,[0,bw],[0,0],[],"zero",color=MUTED,lw=.62,ls=(0,(3,2.8)),zorder=1)
    for i,z in enumerate(st):
        g=z["group"]
        x=at[i]
        gx=ml+x
        dot=COOL if z["control"] is None else WARM
        ids=rows(d,g)
        if ids:
            # Reserve space for a short centre stroke. No white overpaint over observations.
            y=z[key]
            q=((log10(y) if log else y)-l)*height/(u-l)
            length=min(10.,max(5.0,cella*.14))
            near=[v for v,y0 in zip(shift[i],series[i]) if abs(q-y0)<diam*.5+1.22]
            hi_x=max(near,default=0)
            lo_x=min(near,default=0)
            right=hi_x+diam*.5+1.15+length<cella/2-1 or hi_x<=-lo_x+.01
            start=(hi_x+diam*.5+1.15 if right else lo_x-diam*.5-1.15-length)
            margin=cella*.5-1.0
            move=min(0,margin-start-length) if right else max(0,-margin-start)
            if abs(move)>cella/2-rad[i]-.25:
                side=1 if i%2==1 else -1
                start=side*(cella/2-1.3-length/2)-length/2
                move=0.
            xs=[x+v+move for v in shift[i]]
            a0=x+move+start
            a1=a0+length
            need(all(abs(q-y0)>=diam*.5+.84 or xx<a0-diam*.5-.35 or xx>a1+diam*.5+.35
                     for y0,xx in zip(series[i],xs)),"Insufficient clearance for a group center. Widen or split.")
            p.dots(a,xs,vv[i],ids,"sample",size=diam,color=dot)
            p.line(a,[a0,a1],[y,y],ids,"center",color=INK,lw=1.4,zorder=5)
            lines.append([a0,a1])
        else:lines.append([])
        if not block:
            name=gname(d,g)
            need(measure(name,6.5)<cella-2,"Use shorter display labels or a wider figure.")
            print_value(p,i,"name",gx,bottom-10,name,size=6.5,ha="center")
        label_n="n = "+str(z["n"])
        need(measure(label_n,6.15)<cella-1.2,"Not enough room for group denominators. Widen or split.")
        print_value(p,i,"n",gx,bottom-(10 if block else 20),label_n,size=6.15,ha="center",color=MUTED)
        val=num(d,z[key])
        need(measure(val,6.5,True)<cella-2,"Rescale for shorter readouts")
        print_value(p,i,"center",gx,bottom+height+10,val,size=6.5,bold=True,ha="center")
    if block:
        for i,(name,base,target) in enumerate(pairs):
            centerx=ml+(at[2*i]+at[2*i+1])/2
            need(measure(name,6.5)<cella*2+gap_a-2,"Shorten condition label")
            p.text(centerx,bottom-22,name,6.5,True,ha="center")
    desc=s.get("group_label",tr(d,"Group","组别"))
    if desc:p.text(ml+aw/2,bottom-foot+8,desc,7,ha="center")
    bottom=foot
    for j,(label0,base,g) in enumerate(pairs):
        i=d.order.index(g)
        z=st[i];x=bt[j];gx=bx+x
        ids=sorted(rows(d,g)+rows(d,base))
        if z["low"] is not None:
            p.line(b,[x,x],[z["low"],z["high"]],ids,"confidence",color=INK,lw=1.0,zorder=2)
            for yy in (z["low"],z["high"]):p.line(b,[x-3,x+3],[yy,yy],ids,"cap",color=INK,lw=.9,zorder=2)
        if z["delta"] is not None:
            p.dots(b,[x],[z["delta"]],[ids],"difference",size=5.35,color=WARM,shape="D",linewidths=.55,edgecolors="white")
        text=label0 if block else gname(d,g)+" − "+gname(d,base)
        bold=block
        tb=6.5 if measure(text,6.5,bold)<cellb-1 else 6.0
        need(measure(text,tb,bold)<cellb*1.22,"Use short group labels to show signed differences")
        print_value(p,i,"pair",gx,bottom-(22 if block else 10),text,size=tb,bold=bold,ha="center")
        print_value(p,i,"delta",gx,bottom+height+(21 if conf else 10),num(d,z["delta"],True),size=6.8,bold=True,ha="center")
        if conf:
            txt="["+num(d,z["low"])+", "+num(d,z["high"])+"]" if z["low"] is not None else tr(d,"No CI","无区间")
            need(measure(txt,6.2)<cellb-2,"Shorter intervals cannot fit. Rescale units or use fewer groups per plate.")
            print_value(p,i,"CI",gx,bottom+height+10,txt,size=6.2,ha="center")
    if block:p.text(bx+bw/2,8,desc,7,ha="center")
    else:p.text(bx+bw/2,8,direction,7,ha="center")
    d.extra.update(centers_pt=at,delta_centers_pt=bt,diameter=diam,centers_field=key,slot_width=cella,center_lines=lines)
    return p

def compose(d,kind):
    d.extra["study"]=kind
    return {"threshold":threshold,"contrast":contrast,"influence":influence}[kind](d)

def _circle_scale(p,x,y,diam,label):
    from matplotlib.lines import Line2D
    guide=p.d.extra.setdefault("guides",[])
    p.text(x+7,y,label,6.2)
    disks=[(diam,MUTED)]
    if label!="1":disks.append((min(1.7,.31*diam),"#ffffff"))
    for size,color in disks:
        gid="guide-"+str(len(guide)+1)
        icon=Line2D([x/p.w],[y/p.h],transform=p.fig.transFigure,marker="o",markersize=size,markeredgewidth=0,
                    color=color,linestyle="none")
        icon.set_gid(gid)
        p.fig.add_artist(icon)
        guide.append(dict(layer=gid,element=0,geometry="points",symbol="o",size_pt=size,color=color.lower(),scale="multiplicity",
                          opacity=1.,page_x=x,page_y=p.h-y,label=label,label_x=x+7))

def scatter_style(d,group,count,base):
    if group is None:
        col,shape=MIX,"D"
    else:
        i=d.order.index(group)
        col,shape=HUES[i],SHAPES[i]
    area={"o":pi/4,"^":.5,"s":1,"D":1,"v":.5,"P":5/9,"X":.64}[shape]
    return col,shape,base*sqrt(min(count,8)*pi/4/area)

def scatter_size(d,positions,aw,h,xlim,ylim):
    """Find a common scale using actual distances on paper, including the larger duplicate symbols."""
    base=3.6 if len(positions)<300 else 2.65
    candidates=[]
    for (x,y),rr in positions.items():
        group=rr[0]["group"] if len({r['group'] for r in rr})==1 else None
        _,shape,scale=scatter_style(d,group,len(rr),1.)
        reach=scale*(.50 if shape=="o" else .71)
        candidates.append(((x-xlim[0])*aw/(xlim[1]-xlim[0]),(y-ylim[0])*h/(ylim[1]-ylim[0]),reach,scale*(.71 if shape=="D" else .5)))
    widest=max(r for _,_,r,_ in candidates)
    pts=sorted(candidates)
    for j,(x,y,r,rx) in enumerate(pts):
        for i in range(j-1,-1,-1):
            u,v,s,sx=pts[i]
            if x-u>base*(r+widest)+.32:break
            limit=max((hypot(x-u,y-v)-.3)/(r+s),(max(x-u,abs(y-v))-.3)/(rx+sx))
            base=max(1.65,min(base,limit))
            if base<=1.65:return base
    return base

def circle_influential(d,p,a,positions,base,aw,h,xlim,ylim):
    """Only mark reversals when all circles are legible and clear at print size."""
    flagged=set(i for z in d.stats for i in z["reversals"])
    if not flagged or len(flagged)>6:return
    dx,dy=(xlim[1]-xlim[0])/aw,(ylim[1]-ylim[0])/h
    radii={}
    for (x,y),rr in positions.items():
        group=rr[0]["group"] if len({r['group'] for r in rr})==1 else None
        _,shape,diam=scatter_style(d,group,len(rr),base)
        radii[x,y]=diam*(.5 if shape=="o" else .71)
    rings=[]
    for (x,y),rr in positions.items():
        ids=[r['row'] for r in rr if r['row'] in flagged]
        if not ids:continue
        radius=radii[x,y]+2.15
        if min((x-xlim[0])/dx,(xlim[1]-x)/dx,(y-ylim[0])/dy,(ylim[1]-y)/dy)<radius+.75:return
        if any(hypot((x-u)/dx,(y-v)/dy)<radius+size+3 for (u,v),size in radii.items() if (u,v)!=(x,y)):return
        rings.append((x,y,radius,ids))
    caption=tr(d,"Ring marks a sign reversal","圈出删去后方向改变的坐标")
    anchor=a.get_position().x1*p.w
    if measure(caption,6.3)+measure(p.fig.texts[-2].get_text(),6.5)+8>aw:return
    for x,y,radius,ids in rings:
        p.line(a,[x+dx*radius*cos(j*pi/16) for j in range(33)],[y+dy*radius*sin(j*pi/16) for j in range(33)],
               ids,"sign reversal",color=INK,lw=.68,zorder=4)
    p.text(anchor,p.h-23,caption,6.3,ha="right")
    d.extra["circled"]=sorted(flagged)

def sign_label(d,z):
    n=len(z["reversals"])
    if n:return tr(d,f"{n} reversal"+("s" if n>1 else ""),f"{n} 次反号")
    if z["r"] is None:return tr(d,"Undefined","无定义")
    if z["r"]==0:return tr(d,"Zero","原值为零")
    if z["undefined"]:return tr(d,"Incomplete","部分无定义") if z["loo_min"] is not None else tr(d,"No range","无范围")
    if z["stable_direction"]:return tr(d,"Sign kept","方向不变")
    return tr(d,"Zero reached","可达到零")

def influence(d):
    w=d.width
    n=len(d.stats)
    need(len(d.order)<=4,"For the deletion panel use at most four groups, or use facets for a purely descriptive scatter.")
    need(w>=157*MM,"Give the scatter and deletion range 157–230 mm, preferably 183 mm")
    positions=defaultdict(list)
    for r in d.rows:
        if r["status"]=="used":positions[(r["x"],r["y"])].append(r)
    xlim=bounds([a for a,b in positions],.06)
    ylim=bounds([b for a,b in positions],.06)
    largest=max(map(len,positions.values()))
    colliding=sum(len({v["group"] for v in rr})>1 for rr in positions.values())
    has_sizes=largest>1
    centers=[v for z in d.stats for v in (z["r"],z["loo_min"],z["loo_max"]) if v is not None]
    spread=max(map(abs,centers),default=1.)
    bound=min(1.,max(.2,ceil(spread*5)/5))
    h=max(164,45*n)
    b=50
    has_reversal=any(z["reversals"] for z in d.stats)
    top=43 if has_sizes and has_reversal else 32
    p=Plate(d,top+b+h)
    p.orientation="row"
    left=tickspace(*ylim)
    aw=(w-left-37)*.49
    bx=left+aw+28
    bw=w-bx-12
    a=p.axis(left,b,aw,h,"a")
    a._numeric="xy"
    a.set(xlim=xlim,ylim=ylim,xlabel=axis(d,"x"),ylabel=axis(d))
    ticks(a,"x",6);ticks(a,"y",6)
    status_w=max(measure(sign_label(d,z),6.2,bool(z["reversals"])) for z in d.stats)+10
    status_w=max(status_w,42)
    if bw-status_w<106:status_w=0.
    rax=p.axis(bx+status_w,b,bw-status_w,h,"b")
    d.extra["sign_column_pt"]=status_w
    rax._numeric="x"
    hide(rax)
    stat=tr(d,"Pearson r","皮尔逊 r") if d.corr=="pearson" else tr(d,"Spearman ρ","斯皮尔曼 ρ")
    rax.set(xlim=(-bound*1.06,bound*1.06),ylim=(0,h),xlabel=stat)
    step=bound/4 if bound in (.4,.8) else bound/3 if bound==.6 else bound/2
    span=round(bound/step)
    rax.set_xticks([j*step for j in range(-span,span+1)],labels=[short(j*step).replace("-","−") for j in range(-span,span+1)])
    title,titleb=headings(d,[tr(d,"Observed pairs","原始数对"),tr(d,"Sensitivity to single observations","单条观测的影响")],
                          [left+aw,bw+6])
    p.heading(5,p.h-10,"a",title)
    p.heading(bx-3,p.h-10,"b",titleb)
    data=defaultdict(list)
    base=scatter_size(d,positions,aw,h,xlim,ylim)
    for (x,y),rr in positions.items():
        groups={r["group"] for r in rr}
        g=rr[0]["group"] if len(groups)==1 else None
        style=scatter_style(d,g,len(rr),base)
        data[style].append((x,y,[r["row"] for r in rr]))
    for (col,shape,diam),v in sorted(data.items(),key=lambda q:-q[0][2]):
        xx,yy,ids=zip(*v)
        p.dots(a,xx,yy,ids,"scatter",size=diam,color=col,shape=shape,edgecolors="white",linewidths=.32)
    if has_sizes:
        # White centres are an additional cue, so readers need not estimate area to detect repeats.
        # The outer outline still encodes count and the interior mark refers to the same source rows.
        for (_,_,diam),v in data.items():
            repeats=[item for item in v if len(item[2])>1]
            if not repeats:continue
            xx,yy,ids=zip(*repeats)
            p.dots(a,xx,yy,ids,"coincident",size=min(1.7,diam*.31),color="#ffffff",zorder=3.5)
    d.extra.update(shared_positions=colliding,max_multiplicity=largest,scatter_base=base)
    if colliding:
        legend=[("D",[MIX],tr(d,"Shared by groups","多组同坐标"))]
        compositions={tuple((g,z["counts"][g]) for g in d.order if z["counts"][g])
                      for z in d.locations if sum(v>0 for v in z["counts"].values())>1}
        if len(compositions)==1:
            # Give the exact composition only when it is identical at every shared position.
            key=[("D",[MIX],tr(d,"Each shared point","每个共用坐标"))]
            for group,multiplicity in next(iter(compositions)):
                i=d.order.index(group)
                key.append((SHAPES[i],[HUES[i]],"× "+str(multiplicity)))
            if _legend_width(key,6.5)+measure(title,7,True)+27<left+aw:legend=key
        need(_legend_width(legend,6.5)+measure(title,7,True)+22<left+aw,"Shorten the first panel heading for the shared-point key")
        _draw_legend(p,legend,left+aw-_legend_width(legend,6.5)/2,p.h-10,6.5)
    total=sum(len(rr) for rr in positions.values())
    details=tr(d,f"{total:,} pairs at {len(positions):,} positions",f"{total:,} 条记录，{len(positions):,} 个坐标")
    repeated=sum(len(v)>1 for v in positions.values())
    cue=tr(d,f"White centre = repeat ({repeated:,})",f"白心为重合坐标（{repeated:,} 个）")
    if has_sizes and measure(details,6.5)+measure(cue,6.2)+6>aw:
        details=tr(d,f"{total:,} pairs",f"{total:,} 条记录")
    p.text(left,p.h-23,details,6.5,color=MUTED)
    p.text(bx,p.h-23,tr(d,stat+" and leave-one-out range [min, max]",stat+" 及逐一留出范围 [最小，最大]"),6.5,color=MUTED)
    circle_influential(d,p,a,positions,base,aw,h,xlim,ylim)
    if has_sizes:
        p.text(left+aw,p.h-(34 if has_reversal else 23),cue,6.2,ha="right",color=MUTED)
        s=tr(d,"Records per position","同坐标记录数")
        wid=measure(s,6.2)
        show=list(range(1,min(8,largest)+1))
        if wid+22*len(show)>aw-4:show=sorted({1,2,min(4,largest),min(8,largest)})
        pos=left+aw*.50-(wid+22*len(show))*.5
        p.text(pos,9,s,6.2)
        for j,t in enumerate(show):_circle_scale(p,pos+wid+12+22*j,9,base*sqrt(t),str(t)+("+" if t==8 and largest>8 else ""))
    e=[("o",[INK],tr(d,"Full sample","完整样本")),("line",[MUTED],tr(d,"Range across omissions","逐一留出后的范围"))]
    if centers:_draw_legend(p,e if any(z["loo_min"] is not None for z in d.stats) else e[:1],bx+bw/2,9,6.5)
    else:p.text(bx+bw/2,9,tr(d,"All coefficients undefined","全部系数无定义"),6.5,ha="center")
    points=[]
    for i,z in enumerate(d.stats):
        pooled=z["group"]=="Pooled" and "group" in d.s
        g=z["group"]
        ids=[r["row"] for r in population(d,g)]
        step=h/n
        y=h-(i+.66)*step
        if n>2 and i<n-1:row_boundary(p,bx,w-12,b+h-(i+.90)*step)
        points.append(y)
        if status_w:
            print_value(p,i,"direction",bx+2,b+y,sign_label(d,z),size=6.2,bold=bool(z["reversals"]),
                        color=INK if z["reversals"] else MUTED)
        name=gname(d,g)
        ty=b+y+min(17,step*.395)
        read="–" if z["r"] is None else num(d,z["r"],True)
        span=("["+num(d,z["loo_min"],True)+", "+num(d,z["loo_max"],True)+"]") if z["loo_min"] is not None else "–"
        if z["undefined"]:
            suffix=tr(d,str(z["undefined"])+" undefined",str(z["undefined"])+" 次无定义")
            span=(span+"   " if z["loo_min"] is not None else "")+suffix
        col=INK if pooled else HUES[d.order.index(g)]
        if pooled:
            p.text(bx+6.7,ty,name,6.5,True)
            nx=bx+6.7+measure(name,6.5,True)+6
        else:
            icon=[(SHAPES[d.order.index(g)],[col],name)]
            _draw_legend(p,icon,bx+_legend_width(icon,6.5)/2,ty,6.5)
            nx=bx+_legend_width(icon,6.5)+6
            if d.s.get("italic_labels"):
                p.fig.texts[-1].set_style("italic")
                nx+=max(0.,measure(name,6.5,style="italic")-measure(name,6.5))+1.2
        vals="n = "+str(z["n"])
        wid=measure(span,6.5)
        actual=bx+bw-wid-7
        if actual-measure(read,6.5,True)<nx+measure(vals,6.2)+5:
            need(actual-measure(read,6.5,True)>nx+2,"Use short display labels for the scatter groups.")
            print_value(p,i,"n",bx+bw,ty+9,vals,size=6.2,ha="right",color=MUTED)
        else:print_value(p,i,"n",nx,ty,vals,size=6.2,color=MUTED)
        print_value(p,i,"r",actual,ty,read,size=6.5,bold=True,ha="right")
        print_value(p,i,"loo",bx+bw,ty,span,size=6.5,ha="right")
        if z["r"] is not None:rax.plot([0,0],[y-7,y+7],color=MUTED,linewidth=.6,zorder=1)
        if z["loo_min"] is not None:
            l,u=z["loo_min"],z["loo_max"]
            if l!=u:p.line(rax,[l,u],[y-3,y-3],ids,"range",color=col,lw=1.5,zorder=2)
            for v in sorted({l,u}):
                p.line(rax,[v,v],[y-5.25,y-.75],ids,"range end",color=col,lw=.83,zorder=2)
        if z["r"] is not None:
            p.dots(rax,[z["r"]],[y+2.35],[ids],"coefficient",size=4.4,color=INK,shape="o",
                   edgecolors="white",linewidths=.52,zorder=4)
    d.extra["centers_pt"]=points
    return p
