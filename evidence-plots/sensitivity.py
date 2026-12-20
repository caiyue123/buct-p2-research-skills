"""Matched scatter plots and an explicit omit-one-observation diagnostic on common scales."""
import json,statistics
from records import need,association,fmt

def summarize(d):
    need(1<=len(d.order)<=4,"Leave-one-out view supports one to four groups per page")
    d.deletions=[]
    for g in d.order:
        rr=d.groups[g]
        n=len(rr)
        need(3<=n<=200,"Use 3–200 complete pairs per group for the omit-one diagnostic")
        base=association(rr,"pearson")["r"]
        need(base is not None,"Need nonconstant paired measurements in each full group")
        vals=[]
        for j,r in enumerate(rr):
            v=association(rr[:j]+rr[j+1:],"pearson")["r"]
            vals.append(dict(group=g,index=j+1,row=r["row"],key=r["key"],x=r["x"],y=r["y"],n=n,
                             r=base,r_without=v,change=None if v is None else v-base))
        valid=[z["r_without"] for z in vals if z["r_without"] is not None]
        peak=max((abs(v-base) for v in valid),default=0.)
        count=n-len(valid)
        for z in vals:
            z["focus"]=int(z["r_without"] is None if count else
                           peak>1e-10 and abs(abs(z["change"])-peak)<1e-10)
        d.stats.append(dict(group=g,n=n,r=base,minimum=min(valid,default=None),maximum=max(valid,default=None),
                         undefined=count,indices=[z["index"] for z in vals if z["focus"]],
                         missing=sum(r["group"]==g for r in d.rows)-n))
        d.deletions.extend(vals)

def endpoint(v,dec):
    if 1-0.5*10**(-dec)<=abs(v)<1-1e-12:
        for n in range(dec+1,8):
            if abs(float(fmt(v,n)))<1:return fmt(v,n)
        return (">−1" if v<0 else "<1")
    return fmt(v,dec)

def line_text(z,dec,zh):
    if z["undefined"]==1:
        return ("留出 "+str(z["indices"][0])+" 后未定义" if zh else "Undefined at index "+str(z["indices"][0]))
    if z["undefined"]:
        return ("未定义次数 " if zh else "No estimate for ")+str(z["undefined"])+("" if zh else " indices")
    label=lambda v:endpoint(v,dec)
    return ("范围  " if zh else "Range  ")+label(z["minimum"])+(" 至 " if zh else " to ")+label(z["maximum"])

def highlight_text(z,zh):
    ids=z["indices"]
    if not ids:return ""
    if len(ids)<3:return ("序号 " if zh else "Index ")+", ".join(str(i) for i in ids)
    return str(len(ids))+(" 个标记" if zh else " marked")

def make_panel(d):
    from press import Plate,measure,axis_label,bounds,ticks,BLUE,OCHRE,MUTED
    w=d.width
    cols=len(d.stats)
    space=w/cols
    need(space>108,"Use a wider page or fewer groups for the scatter and leave-one-out rows")
    left=36
    aw=space-left-9
    h=min(134,max(80,aw*.73))
    bh=min(105,max(66,aw*.60))
    y0=33
    y1=bh+97
    top=y1+h
    p=Plate(d,top+34)
    p.orientation="grid"
    p.columns=cols
    zh=d.s.get("lang")=="zh"
    by=d.deletions
    xx=bounds([z["x"] for z in by],.105)
    yy=bounds([z["y"] for z in by],.115)
    rv=[z[k] for k in ("r","r_without") for z in by if z[k] is not None]
    if max(rv)-min(rv)<.08:rv+=[min(rv)-.04,max(rv)+.04]
    rr=bounds(rv,.12)
    N=max(z["n"] for z in d.stats)
    dec=d.s.get("digits",3)
    axes=[]
    for j in range(2):
        for i,z in enumerate(d.stats):
            panel=chr(97+j*cols+i)
            x0=space*i
            ax=p.axis(x0+left,y1 if j==0 else y0,aw,h if j==0 else bh,panel)
            axes.append(ax)
            desc=d.name(z["group"])
            if j==0:
                need(measure(desc,7,True)<space-18,"Shorten displayed group names")
                p.heading(x0+5,top+23,panel,desc)
                highlight=highlight_text(z,zh)
                if highlight and measure(highlight,6.5)+measure(desc,7,True)<space-34:
                    p.text(x0+space-9,top+23,highlight,6.5,False,"right",color=MUTED)
                p.text(x0+17,top+10,f"n = {z['n']}     r = {fmt(z['r'],dec)}",6.5)
                ax.set(xlim=xx,ylim=yy,xlabel=axis_label(d,"x"),ylabel=axis_label(d))
                ticks(ax,"x",4)
                ticks(ax,"y",4)
            else:
                p.heading(x0+5,y0+bh+23,panel,desc)
                label=line_text(z,dec,zh)
                need(measure(label,6.5)<space-22,"Shorten numeric labels or widen for omission results")
                p.text(x0+17,y0+bh+10,label,6.5)
                ax.set(xlim=(.35,N+.65),ylim=rr,xlabel="留出序号" if zh else "Omitted index",ylabel="留出后 r" if zh else "Leave-one-out r")
                ax.set_xticks(sorted(set(round(1+(N-1)*j/3) for j in range(4))))
                ticks(ax,"y",4)
    for i,z in enumerate(d.stats):
        rows=[r for r in by if r["group"]==z["group"]]
        ids=[q["row"] for q in rows]
        ax,b=axes[i],axes[i+cols]
        p.line(b,[1,z["n"]],[z["r"],z["r"]],ids,"full r",MUTED,.58,ls=(0,(3,2)),zorder=0)
        size=3.85 if z["n"]<=24 else 3 if z["n"]<=80 else 2
        for focus in (0,1):
            sel=[q for q in rows if q["focus"]==focus]
            good=[q for q in sel if q["r_without"] is not None]
            kw=dict(shape="D" if focus else "o",color=OCHRE if focus else BLUE,size=size+.45*focus,edgecolors="white",linewidths=.26)
            p.dots(ax,[q["x"] for q in sel],[q["y"] for q in sel],[q["row"] for q in sel],"observations",**kw)
            if good:
                dots=p.dots(b,[q["index"] for q in good],[q["r_without"] for q in good],
                            [[r for r in ids if r!=q["row"]] for q in good],"omission",**kw)
                dots._omitted=[q["row"] for q in good]
    return p

def independent(d,close):
    """Recompute Pearson coefficients by a different algorithm using the cleaned complete row IDs."""
    def corr(rr):
        if len({r["x"] for r in rr})<2 or len({r["y"] for r in rr})<2:return None
        return statistics.correlation([r["x"] for r in rr],[r["y"] for r in rr])
    steps=0
    for z in d.stats:
        rr=[q for q in d.rows if q['status']=='used' and q['group']==z["group"]]
        rows=[r for r in d.deletions if r["group"]==z["group"]]
        need(len(rr)==z["n"]==len(rows),"Incomplete deletion series")
        full=corr(rr)
        close(full,z["r"],"r")
        values=[]
        for i,(r,q) in enumerate(zip(rr,rows)):
            need(q["index"]==i+1 and q["row"]==r["row"],"Omitted the wrong observation")
            v=corr([a for a in rr if a['row']!=r['row']])
            close(v,q["r_without"],"leave-one-out r")
            if v is not None:values.append(v)
        close(min(values,default=None),z["minimum"],"omission minimum")
        close(max(values,default=None),z["maximum"],"omission maximum")
        close(len(rr)-len(values),z["undefined"],"undefined omissions")
        steps+=len(rows)+5
    return steps

def confirm(d,marks,close,folder):
    from readback import labels,normalized
    words=[normalized(s["text"]) for s in labels(folder)]
    dec=d.s.get("digits",3)
    index={q["row"]:q for q in d.deletions}
    n=len(d.order)
    seen=[]
    focus=[]
    for i,z in enumerate(d.stats):
        name=d.name(z["group"])
        need(normalized(name) in words,"Missing group label")
        need(normalized(f"n = {z['n']}     r = {fmt(z['r'],dec)}") in words,"Missing n or r")
        need(normalized(line_text(z,dec,d.s.get("lang")=="zh")) in words,"Wrong range or undefined count")
    for m in marks:
        ids=json.loads(m["source_rows"])
        role=m["role"]
        x,y=float(m["x"]),float(m["y"])
        panel=ord(m["panel"])-97
        z=d.stats[panel%n]
        g=z["group"]
        cohort=[v["row"] for v in d.groups[g]]
        if role=="full r":
            need(panel>=n and ids==cohort,"Wrong baseline")
            close(z["r"],y,"baseline")
            close(1 if int(m["element"])==0 else len(cohort),x,"baseline span")
            focus.append(g)
            continue
        if role=="observations":
            q=index[ids]
            need(panel<n,"Raw data in wrong panel")
            close(q["x"],x,"scatter x")
            close(q["y"],y,"scatter y")
        else:
            need(panel>=n and role=="omission","Unrecognized deletion layer")
            q=index[int(m["omitted_row"])]
            need(ids==[r for r in cohort if r!=q['row']],"Wrong omission cohort")
            close(q["index"],x,"omitted index")
            close(q["r_without"],y,"omitted coefficient")
        need(q["group"]==g and m["symbol"]==("D" if q["focus"] else "o"),"Omission key mismatch")
        seen.append((role,q["row"]))
    want=[("observations",i) for i in index]+[("omission",i) for i,z in index.items() if z["r_without"] is not None]
    need(sorted(seen)==sorted(want) and sorted(focus)==sorted(d.order*2),"Omitted or repeated marks")
    return len(marks)

def caption(d):
    from press import axis_label
    dec=d.s.get("digits",3)
    zh=d.s.get("lang")=="zh"
    s=d.s
    words=[]
    head=s.get("title","单条观测对相关性的影响" if zh else "Sensitivity of Pearson correlations")
    if zh:
        words.append("上排按共同尺度显示"+axis_label(d,"x")+" 和 "+axis_label(d)+" 的完整观测。下排依次留出组内一条观测后重算 Pearson r，横轴序号按组内有效记录原序从 1 开始。虚线为全组相关。")
        words.append("若留出后系数无法定义，下排不画该点，上排菱形标记相应观测。其余组若有变化，用菱形标记使相关系数绝对改变量最大的观测，并列均保留。下排标题下方标出有定义的范围或未定义次数。")
    else:
        words.append(f"Upper panels show {axis_label(d)} versus {axis_label(d,'x')} for complete pairs on common axes. Lower panels omit one observation at a time and recompute Pearson r. Indices start at 1 in each group’s complete-record order. Dashed lines show the full-group correlations.")
        words.append("If an omission makes r undefined, the upper diamond identifies that record and the lower panel leaves a gap. For groups without gaps, diamonds mark the largest nonzero absolute change, including ties. Lower labels report the range or the number of undefined values.")
    for z in d.stats:
        info=d.name(z["group"])+f" (n = {z['n']}, r = {fmt(z['r'],dec)})"
        if z["undefined"]:
            ids=", ".join(map(str,z["indices"]))
            info+=("，留出序号 "+ids+" 后无法计算" if zh else " had undefined r after omitting "+("index " if z["undefined"]==1 else "one of the indices ")+ids)
        else:
            info+=("，留出后的范围为 " if zh else " had leave-one-out estimates from ")+endpoint(z["minimum"],dec)+(" 至 " if zh else " to ")+endpoint(z["maximum"],dec)
        words.append(info+("。" if zh else "."))
    dropped=len(d.rows)-len(d.deletions)
    if dropped:words.append(f"缺测排除 {dropped} 条。" if zh else "Excluded one incomplete record." if dropped==1 else f"Excluded {dropped} incomplete records.")
    words.append("这只是稳定性检查。原分析保留所有完整记录。范围不能用作置信区间。" if zh else "These descriptive ranges measure sensitivity to individual observations. All complete pairs remain in the primary analysis. No confidence intervals are shown.")
    words.extend([s.get("design",""),s.get("reason",""),s.get("limit",""),("来源为 " if zh else "Source — ")+s.get("source",s["input"]).rstrip(".。")+("。" if zh else ".")])
    return "**"+head.rstrip(".。")+("。** " if zh else ".** ")+" ".join(t for t in words if t)+"\n"
