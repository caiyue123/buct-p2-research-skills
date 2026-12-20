"""Shared axes, separate tracks. A shared maximum must not splice different time series."""
import math
from collections import Counter
from datetime import date
from press import Plate,axis_label,measure,bounds,ticks,INK,BLUE,OCHRE,GREEN,COLORS,SYMBOLS,MUTED,RULE,MM
from records import need,short,fmt

def series(d):
    s=d.s
    request=s.get("facets")
    automatic=request is None
    ts=d.times
    groups=d.order
    count=len(groups)
    obs=[r for r in d.rows if r["status"]=="used"]
    overlap=Counter((r["x"],r["y"]) for r in obs)
    missing=any(z["status"]!="used" for z in d.stats)
    ties=sum(n>1 for n in overlap.values())
    if request is False or not obs or (automatic and (count not in [2,3] or not (missing or ties))):return
    need(1<=count<=4,"Split the series into at most four tracks per figure")
    w=d.width
    cn=s.get("lang")=="zh"
    tr=lambda en,zh:zh if cn else en
    names=[d.name(g) for g in groups]
    times=[date.fromordinal(t).isoformat() if s.get("date") else short(t) for t in ts]
    printed=[]
    for z in d.stats:
        status=z["status"]
        printed.append(short(z["y"]) if status=="used" else tr("No row","缺行") if status=="absent" else tr("NA","缺值"))
    xtext=axis_label(d,"x")
    ytext=axis_label(d)
    key=d.unit or s.get("ylabel",s.get("y","Value"))
    left=max(38,measure(xtext,6.2,True)+9,measure(key,6.2,True)+9)
    span=max(max(measure(t,6.5)for t in times),max(measure(t,6.1,True)for t in printed))
    right=max(9,span/2+3)
    aw=w-left-right
    low,high=bounds(ts,.065)
    pitch=min(((b-a)*aw/(high-low)for a,b in zip(ts,ts[1:])),default=aw)
    steps=[aw*(t-low)/(high-low) for t in ts]
    # A later missing observation may read "No row". It does not need space at time zero.
    first=max(measure(times[0],6.5),max(measure(q,6.1,True) for q in printed[::len(ts)]))
    labelend=min(left-6,left+steps[0]-first/2-5)
    if labelend<max(measure(key,6.2,True),measure(xtext,6.2,True))+3:
        if automatic:return
        need(False,"Shorten the labels or widen the figure to separate the first time point")
    # Keep time horizontal and measured. A dense or irregular schedule needs the compact gap ledger.
    labels_fit=all(steps[j]-steps[j-1]>(measure(times[j],6.5)+measure(times[j-1],6.5))/2+3.3 for j in range(1,len(ts)))
    values_fit=all(steps[j]-steps[j-1]>(measure(printed[i*len(ts)+j],6.1,True)+measure(printed[i*len(ts)+j-1],6.1,True))/2+3.0
                   for i in range(count)for j in range(1,len(ts)))
    if automatic and (not labels_fit or not values_fit or len(ts)<2 or aw<115):return
    need(aw>=104 and labels_fit and values_fit and len(ts)>=2,"Time labels too dense for panels. Use facets:false, shorten labels or widen")
    hh=s.get("max_height_mm",170)*MM
    margin=14 if missing and not cn else 0
    full=min((hh-margin)/count,165 if count<=2 else 145)
    h=full-49
    if automatic and (h<63 or h<measure(ytext,7)+1): return
    need(h>53 and h>=measure(ytext,7)-4,"Shorten the measurement label or use fewer panels")
    hi_y=bounds([r["y"]for r in obs],.115)
    p=Plate(d,margin+count*full)
    p.orientation="column"
    d.extra.update(time_panels=True,gap_display="values",coincident_positions=ties,nested=False)
    for i,g in enumerate(groups):
        letter=chr(97+i)
        y=p.h-(i+1)*full+28
        ax=p.axis(left,y,aw,h,letter)
        ax.set(xlim=(low,high),ylim=hi_y,ylabel=ytext)
        ax.set_xticks(ts,times)
        ticks(ax,"y",4)
        ax.set_axisbelow(True)
        ax.yaxis.grid(True,color="#D7E0E4",linewidth=.35)
        known={r["x"]:r for r in d.groups[g]}
        good=[r for r in known.values() if r["y"] is not None]
        title=y+h+12
        p.text(5,title,letter,8,True)
        p.key(19,title,i)
        p.text(25,title,names[i],6.5)
        desc=tr(f"{len(good)} of {len(ts)} measured",f"有读数 {len(good)} / {len(ts)}")
        need(measure(names[i],6.5)+measure(desc,6.5)<w-36,"Shorten series names")
        p.text(w-5,title,desc,6.5,False,"right",color=MUTED)
        if i:p.fig.add_artist(_rule(p,5,w-5,y+h+20,RULE))
        p.text(labelend,y-8.25,xtext,6.2,True,"right")
        p.text(labelend,y-19,key,6.2,True,"right")
        p.fig.add_artist(_rule(p,5,w-5,y-13.5,"#D7E0E4"))
        run=[]
        for j,t in enumerate(ts+[None]):
            r=known.get(t)
            available=r is not None and r["y"] is not None
            if available:run.append(r)
            else:
                if len(run)>1:
                    p.line(ax,[b["x"] for b in run],[b["y"] for b in run],[b["row"]for b in run],"contiguous series",COLORS[i],1)
                run=[]
            if j==len(ts):continue
            x=left+steps[j]
            val=printed[i*len(ts)+j]
            if not available:
                dx=.39*min(pitch,steps[0]*2 if j==0 else aw,2*(aw-steps[-1]) if j==len(ts)-1 else aw)
                from matplotlib.patches import Rectangle
                # The strip identifies a missing sample, not a duration or imputed value.
                ax.add_patch(Rectangle(((steps[j]-dx)/aw,0),2*dx/aw,1,
                    transform=ax.transAxes,facecolor="#E8EDF0",edgecolor="none",zorder=-1))
            p.text(x,y-19,val,6.1,not available,"center",color=INK if available else "#843C11")
        p.dots(ax,[r["x"]for r in good],[r["y"]for r in good],[r["row"]for r in good],size=4.35,
               color=COLORS[i],shape=SYMBOLS[i],edgecolors="white",linewidths=.37)
    if margin:p.text(w/2,7,"NA = missing reading       No row = absent record",6.25,False,"center",color=MUTED)
    return p

def _rule(p,x0,x1,y,color):
    from matplotlib.lines import Line2D
    return Line2D([x0/p.w,x1/p.w],[y/p.h]*2,color=color,lw=.38,transform=p.fig.transFigure)

def coefficient(d,r):
    key="r" if d.corr=="pearson" else "ρ"
    value=fmt(r,d.s["digits"]).replace("-","−") if r is not None else "–"
    return key+" = "+("+" if r is not None and r>0 else "")+value

def related(d):
    """Pooled sample and its constituent groups, with a matched scale for every panel."""
    from collections import defaultdict
    s=d.s
    n=len(d.order)
    w=d.width
    cn=s.get("lang")=="zh"
    tr=lambda en,zh:zh if cn else en
    possible=("group" in s and not any(s.get(k) for k in ("marginals","xlog","ylog"))
              and s.get("summary_panel",True) and 2<=n<=5 and w>=166*MM)
    if "facets" not in s:
        if not possible or "left_title" in s or "right_title" in s:return
    if s.get("facets") is False:return
    need(possible,"Use 166–230 mm, 2–5 groups, two linear axes and the summary for scatter panels")
    need(not s.get("left_title") and not s.get("right_title"),"Dual titles apply only to the two-panel view. Use facets:false or remove them.")
    raw=[r for r in d.rows if r["status"]=="used"]
    need(raw,"No complete pairs")
    bins={g:defaultdict(list) for g in d.order}
    for z in raw:bins[z["group"]][(z["x"],z["y"])].append(z["row"])
    highest=max(len(ids)for pool in bins.values()for ids in pool.values())
    coords=Counter((z["x"],z["y"])for z in raw)
    names=[d.name(g)for g in d.order]
    group_names=[tr("Pooled","总体"),*names]
    nr=1 if n==2 else 2
    nc=2 if n==3 else 3
    step=w/nc
    indent=38
    aw=step-indent-9
    labels=[coefficient(d,z["r"])for z in d.stats]
    label_n=[f"n = {z['n']}"for z in d.stats]
    split=nc==3 or any(measure(a,6.5)+measure(b,6.5)+measure(c,6.5,True)>step-52 for a,b,c in zip(group_names,label_n,labels))
    if max(measure(t,6.5)for t in group_names)>step-32:
        if "facets" not in s:return
        need(False,"Shorten group labels")
    xlab=axis_label(d,"x")
    ylab=axis_label(d)
    lowx,highx=bounds([z["x"]for z in raw],.065)
    lowy,highy=bounds([z["y"]for z in raw],.09)
    bh=max(103,min(153,aw*.72),measure(ylab,7)+4)
    heading=35 if split else 23
    grid=bh+heading+35
    foot=19
    if "facets" not in s and (grid*nr+foot>MM*s.get("max_height_mm",170)or measure(xlab,7)>aw+15):return
    p=Plate(d,grid*nr+foot)
    p.orientation="grid" if nr>1 else "row"
    p.columns=nc
    base=3.5 if len(raw)<550 else 2.55
    d.extra.update(relation_panels=True,unique_coordinates=len(coords),max_multiplicity=max(coords.values()),
                   max_group_multiplicity=highest,symbol_size=base)
    for j,z in enumerate(d.stats):
        row,col=divmod(j,nc)
        left=col*step
        b=foot+grid*(nr-1-row)+31
        top=b+bh
        label_y=top+heading-6
        ax=p.axis(left+indent,b,aw,bh,chr(97+j))
        ax.set(xlim=(lowx,highx),ylim=(lowy,highy),xlabel=xlab,ylabel=ylab)
        ax.set_axisbelow(True)
        ax.yaxis.grid(True,color="#D9E1E3",linewidth=.36)
        ticks(ax,"x",5 if nc==2 else 4)
        ticks(ax,"y",5)
        p.text(left+5,label_y,chr(97+j),8,True)
        if j:p.key(left+19,label_y,j-1)
        p.text(left+(25 if j else 16),label_y,group_names[j],6.5,not j)
        y=top+12 if split else label_y
        tx=left+indent if split else left+step-17-max(measure(t,6.5,True)for t in labels)
        p.text(tx,y,label_n[j],6.5,False,"left" if split else "right")
        p.text(left+step-8,y,labels[j],6.5,True,"right")
        for i,g in enumerate(d.order):
            if j and j!=i+1:continue
            tiers=defaultdict(list)
            for (x,y),ids in bins[g].items():tiers[min(4,len(ids))].append((x,y,ids))
            for m,blocks in sorted(tiers.items(),reverse=True):
                points=[b[2][0] if len(b[2])==1 else b[2]for b in blocks]
                p.dots(ax,[b[0] for b in blocks],[b[1] for b in blocks],points,
                   "within observations" if j else "observations",size=base*math.sqrt(m),shape=SYMBOLS[i],
                   color=COLORS[i],linewidths=.29,edgecolors="white",alpha=.83)
        if not z["n"]:
            ax.text(.5,.5,tr("No complete pairs","无完整数对"),size=6.5,ha="center",va="center",color=MUTED,transform=ax.transAxes)
    method=tr("Pearson r","Pearson 相关系数 r") if d.corr=="pearson" else tr("Spearman ρ","Spearman 秩相关系数 ρ")
    p.fig.add_artist(_rule(p,5,w-6,foot,RULE))
    p.text(5,foot/2,method,6.5,True)
    note=tr("Each symbol denotes one complete pair","每个符号代表一条完整观测")
    right=w-6
    if highest>1:
        # Keep the example circle sizes identical to the area encoding in all scatter panels.
        from matplotlib.lines import Line2D
        note=tr("Observations at the same position within a group (circle example)","同组、同一位置的观测数（以圆点为例）")
        tiers=min(4,highest)
        right-=tiers*22+7
        for count in range(1,tiers+1):
            tag="4+" if count==4 and highest>4 else str(count)
            gid="guide-size-"+str(count)
            x=right+13+22*(count-1)
            size=base*math.sqrt(count)
            art=Line2D([x/w],[foot/(2*p.h)],transform=p.fig.transFigure,marker="o",markersize=size,
                       linestyle="none",color=MUTED,markeredgewidth=0)
            art.set_gid(gid)
            p.fig.add_artist(art)
            p.text(x+7,foot/2,tag,6.5)
            d.extra.setdefault("guides",[]).append(dict(layer=gid,element=0,geometry="points",symbol="o",
                size_pt=size,color=MUTED.lower(),opacity=1.,page_x=x,page_y=p.h-foot/2,label=tag,label_x=x+7))
    if any(z["r"] is None for z in d.stats):
        p.text(17+measure(method,6.5,True),foot/2,tr("– undefined","– 无法计算"),6.35,color=MUTED)
    p.text(right,foot/2,note,6.35,False,"right",color=MUTED)
    return p
