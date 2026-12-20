"""An aligned view of the two observations, each difference and the distribution of differences."""
from records import fmt,need
import json

def ids(d):
    if d.s["pair_rows"]=="key":
        if "before" in d.s:
            return [" · ".join(json.loads(z["subject"])) for z in d.pairs]
        return [z["subject"] for z in d.pairs]
    return [str(i+1) for i in range(len(d.pairs))]

def rows(d):
    # Stable sort by unrounded difference. The displayed index refers to complete-pair input order.
    names=ids(d)
    need(len(set(names))==len(names),"Different keys produce identical display text")
    return sorted(zip(names,d.pairs),key=lambda it:-it[1]["delta"])

def author(d):
    from press import Plate,MM,measure,axis_label,INK,MUTED,OCHRE,GREEN,BLUE,RULE,ticks,hide,bounds
    from groups import stack,_rule
    from matplotlib.lines import Line2D
    w=d.width
    s=d.s
    zh=s.get("lang")=="zh"
    dec=s["digits"]
    labels=[str(v) for v in s.get("stage_labels",s.get("stages",["前","后"] if zh else ["Before","After"]))]
    need(len(labels)==2 and len(set(labels))==2,"Use two distinct stage labels")
    seq=rows(d)
    n=len(seq)
    desc=s.get("delta_label","变化量" if zh else "Change")+(" ("+d.unit+")" if d.unit else "")
    values=[z["delta"] for _,z in seq]
    st=d.stats[0]
    full=[z["rows"] for _,z in seq]
    allrows=[i for li in full for i in li]
    value=lambda v:fmt(v,dec).replace("-","−")
    signed=lambda v:("+" if v>0 else "")+value(v)
    # Give technical averages enough places that printed B − A agrees with the printed change.
    from decimal import Decimal
    row_dec=dec if d.fixed_digits else min(dec,2)
    if not d.fixed_digits:
        for places in range(row_dec,max(4,dec)+1):
            def displayed(v):return Decimal(fmt(v,places))
            if all(displayed(z["after"])-displayed(z["before"])==displayed(z["delta"]) and
                   (v==0 or displayed(v)!=0) for _,z in seq for v in [z["delta"]]):
                row_dec=places
                break
        else:row_dec=max(3,dec)
    row=lambda v:fmt(v,row_dec).replace("-","−")
    d.extra["pair_digits"]=row_dec
    key=("ID" if s["pair_rows"]=="key" else "顺序" if zh else "Order")
    heads=[("A","B")[j] if measure(label,6,True)>23 else label for j,label in enumerate(labels)]
    if len(set(heads))<2:heads=["A","B"]
    ht=["Δ",key,*heads]
    cells=[[("+" if v>0 else "")+row(v) for v in values],[name for name,_ in seq],
           [row(z["before"]) for _,z in seq],[row(z["after"]) for _,z in seq]]
    sizes=[max(measure(title,6,True)+8,max(measure(v,6) for v in col)) for col,title in zip(cells,ht)]
    left=5+sum(sizes[1:])+18
    right=w-sizes[0]-12
    span=right-left-13
    need(span>=102,"Insufficient space for rows. Shorten stage labels, use index, widen or omit pair_rows")
    aw=span*.465
    bw=span-aw
    axb=left+aw+13
    limits=bounds(values+[st["low"],st["high"]],.10,0)
    max_height=d.s.get("max_height_mm",170)*MM
    pad=max(12,max(measure(value(v),6.5) for v in limits)/2+4)
    full_width=w-2*pad
    for dia in [4,3.5,3,2.6,2.25,1.85,1.45]:
        heights=stack([(v-limits[0])*full_width/(limits[1]-limits[0]) for v in values],dia*1.16)
        band=max(32,max(heights)+23)
        rh=min(13,(max_height-band-136)/n)
        if rh>=10:break
    need(rh>=10,"Too many pairs for individual rows. Omit pair_rows or split a separate supplement")
    H=max(29,n*rh)
    rh=H/n
    b=band+95
    p=Plate(d,H+b+41)
    p.orientation="paired"
    a=p.axis(left,b,aw,H,"a")
    c=p.axis(axb,b,bw,H,"b")
    bottom=p.axis(pad,31,full_width,band,"c")
    hide(bottom)
    bottom.set(xlim=limits,ylim=(0,band),xlabel=desc)
    ticks(bottom,"x",7)
    bottom.axvline(0,color=MUTED,ls=(0,(3,2)),lw=.55,zorder=0)
    d.extra.update(pair_rows=d.s["pair_rows"],stage_columns=heads,delta_dot_pt=dia,wide_changes=True)
    for ax,lim,lab in [(a,bounds([z[t] for _,z in seq for t in ("before","after")],.11),axis_label(d)),(c,limits,desc)]:
        hide(ax)
        ax.patch.set_visible(False)
        ax.set(xlim=lim,ylim=(0,H),xlabel=lab)
        ticks(ax,"x",6)
    c.axvline(0,color=MUTED,ls=(0,(3,2)),lw=.55,zorder=0)
    top=b+H
    p.heading(5,top+29,"a","配对观测" if zh else "Paired observations")
    p.heading(axb-6,top+29,"b",s.get("delta_title","配对变化" if zh else "Difference"))
    count="n = 1 pair" if n==1 else f"n = {n} pairs"
    # Keep the sample size with panel a, leaving b free for the difference title.
    p.text(axb-14,top+29,count,6.5,False,"right")
    p.text(5,top+11,key,6,True)
    t1=5+sizes[1]+5+sizes[2]
    t2=t1+5+sizes[3]
    for j,(label,x,sym,col) in enumerate(zip(heads,[t1,t2],["o","^"],[BLUE,OCHRE])):
        p.text(x,top+11,label,6,True,"right")
        k=x-measure(label,6,True)-5
        art=Line2D([k/w],[(top+11)/p.h],transform=p.fig.transFigure,marker=sym,markersize=3.35,
                   color=col,markeredgewidth=.3,linestyle="none")
        gid="guide-"+str(j+1)
        art.set_gid(gid)
        p.fig.add_artist(art)
        d.extra.setdefault("guides",[]).append(dict(layer=gid,element=0,geometry="points",symbol=sym,size_pt=3.35,
                    color=col.lower(),opacity=1.,page_x=k,page_y=p.h-top-11,label=label,label_x=x))
    p.text(left+aw/2,top+11,"两次测量" if zh else "Measurements" if aw>48 else "Values",6.3,True,"center")
    delta=heads[1]+" − "+heads[0]
    if measure(delta,6,True)>=bw-3:delta="后列 − 前列" if zh else "2nd − 1st"
    p.text(axb+bw/2,top+11,delta,6,True,"center")
    p.text(w-5,top+11,"Δ",6,True,"right")
    _rule(p,top+1,True)
    pos=[]
    for j,(label,z) in enumerate(seq):
        y=H-(j+.5)*rh
        pos.append(y)
        p.text(5,y+b,label,6)
        p.text(t1,y+b,cells[2][j],6,False,"right")
        p.text(t2,y+b,cells[3][j],6,False,"right")
        p.text(w-5,y+b,cells[0][j],6,True,"right")
        p.line(a,[z["before"],z["after"]],[y+1.9,y-1.9],z["rows"],"paired values","#607B89",.60)
        if j%5==4 and j+1<n:_rule(p,b+y-rh/2)
    for role,sym,col,off in [("before","o",BLUE,1.9),("after","^",OCHRE,-1.9)]:
        p.dots(a,[z[role] for _,z in seq],[y+off for y in pos],full,role,3.55,col,sym,edgecolors="white",linewidths=.26)
    p.dots(c,values,pos,full,"paired change",3.45,GREEN)
    # A full-width scale keeps the spread legible when the row plot is narrow.
    line=31+band
    _rule(p,line+33,True)
    p.heading(5,line+23,"c","差值分布" if zh else "Distribution of changes")
    counts=(f"{st['positive']} 增加    {st['negative']} 减少    {st['zero']} 不变" if zh else
            f"{st['positive']} increased    {st['negative']} decreased    {st['zero']} unchanged")
    caption="差值分布" if zh else "Distribution of changes"
    if measure(counts,6.3)+measure(caption,7,True)<w-31:
        p.text(w-5,line+23,counts,6.3,False,"right",color=MUTED)
        d.extra["change_counts"]=True
    p.dots(bottom,values,[15+dy for dy in heights],full,"delta",dia,GREEN)
    summary=("均值" if zh else "Mean")+"   "+signed(st["mean"])
    p.text(17,line+9,summary,6.5,True)
    if st["low"] is not None:
        p.line(bottom,[st["low"],st["high"]],[6,6],allrows,"delta interval",INK,1.25)
        for edge in ("low","high"):
            p.line(bottom,[st[edge],st[edge]],[4,8],allrows,"delta "+edge,INK,.72)
        readout="["+value(st["low"])+", "+value(st["high"])+"]"
        method=({"ci95":"95% Student t 区间","sd":"±1 样本标准差","se":"±1 标准误"} if zh else
                {"ci95":"95% Student t CI","sd":"±1 sample SD","se":"±1 SE"})[d.method]
        edge=w-13-measure(readout,6.5)
        need(17+measure(summary,6.5,True)+measure(method,6.5)<edge-6,"Interval readout too long. Widen or omit pair_rows")
        p.text(edge,line+9,method,6.5,False,"right")
        p.text(w-5,line+9,readout,6.5,False,"right")
    p.dots(bottom,[st["mean"]],[6],[allrows],"mean difference",4.45,INK,"D",linewidths=.4,edgecolors="white")
    return p
