"""Paired contrasts, scheduled observations and fractions. Long-form row dictionaries."""
import math, statistics as st, tempfile, warnings
import textwrap
from collections import defaultdict
from pathlib import Path
import numpy as np
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
from scipy.stats import t
from cohort import sha, table, put
from draw import inspect_export

def _check(x,why):
    if not x: raise ValueError(why)

def _number(value,codes):
    if value is None or str(value).strip()=="":return None
    x=float(value)
    _check(math.isfinite(x),"nonfinite observation")
    return None if x in codes else x

def _order(names):
    _check(len(names)>0 and len(names)==len(set(names)) and all(str(x).strip() for x in names),"empty or duplicate levels")
    return {g:[] for g in names}

def _unique(seen,k):
    _check(k not in seen,"duplicate key "+str(k))
    seen.add(k)

def halfwidth(sd,n):
    return float(t.ppf(.975,n-1))*(sd/math.sqrt(n)) if n>1 else None

def paired(rows,groups,*,group,subject,stage,levels,y,valid=lambda r:True,codes=(),key=None):
    """Technical replicates within stage, then complete subject contrasts. Key is (group, subject)."""
    _check(len(levels)==2 and len(set(levels))==2,"specify ordered pair")
    start,end=levels
    bins=_order(groups)
    unit=defaultdict(lambda:{start:[],end:[]})
    seen=set()
    for r in rows:
        g,k,p=r[group],r[subject],r[stage]
        if key:_unique(seen,r[key])
        _check(g in bins and p in levels and str(k).strip(),"unknown group, stage or empty subject")
        a=unit[g,k][p]
        if valid(r):
            v=_number(r[y],codes)
            if v is not None:a.append(v)
    trace=[]
    for (g,k),a in sorted(unit.items()):
        ret=[st.mean(a[p]) if a[p] else None for p in levels]
        diff=ret[1]-ret[0] if None not in ret else None
        trace.append(dict(group=g,subject=k,n_first=len(a[start]),n_last=len(a[end]),first=ret[0],last=ret[1],difference=diff))
        bins[g].append(diff)
    values=[]
    for g,items in bins.items():
        x=[v for v in items if v is not None]
        n=len(x)
        m=st.mean(x) if x else None
        half=halfwidth(st.stdev(x) if n>1 else None,n)
        values.append(dict(group=g,n=n,total=len(items),mean=m,
                  low=m-half if n>1 else None,high=m+half if n>1 else None))
    return values,trace

def scheduled(plan,rows,groups,*,group,x,y,valid=lambda r:True,codes=()):
    """The plan is authoritative. One possible measurement per planned group and time."""
    bins=_order(groups)
    seen=set()
    for r in plan:
        g=r[group]
        h=_number(r[x],())
        _check(g in bins and h is not None,"invalid schedule")
        _unique(seen,(g,h))
        bins[g].append(h)
    found={}
    for r in rows:
        g,h=r[group],_number(r[x],())
        _check((g,h) in seen and (g,h) not in found,"unscheduled or repeated observation")
        found[g,h]=_number(r[y],codes) if valid(r) else None
    out=[]
    for g,hours in bins.items():
        _check(hours,"empty schedule")
        prev=None
        for h in sorted(hours):
            v=found.get((g,h))
            state="absent" if (g,h) not in found else ("invalid" if v is None else "observed")
            out.append(dict(group=g,x=h,value=v,previous=prev if v is not None else None,state=state))
            prev=h if v is not None else None
    return out

def fractions(rows,groups,columns,*,group,column,y,valid=lambda r:True,codes=(),key=None):
    """Record-level binary percentages. Preserve all-invalid and structurally empty cells."""
    bins={(g,c):[0,0,0] for g in _order(groups) for c in _order(columns)}
    seen=set()
    for r in rows:
        if key:_unique(seen,r[key])
        k=(r[group],r[column])
        _check(k in bins,"unexpected cell")
        a=bins[k]
        a[0]+=1
        if valid(r):
            v=_number(r[y],codes)
            if v is not None:
                _check(v in (0,1),"binary response expected")
                a[1]+=1
                a[2]+=int(v)
    return [dict(group=g,column=c,total=m,n=n,hits=h,pct=100*h/n if n else None)
            for (g,c),(m,n,h) in bins.items()]

ink="#152F43"
blue="#135F75"
gray="#475963"
def _text(fig,x,y,s,size=8,ha="left",color=ink,bold=False,**kw):
    w,h=fig.get_size_inches()*72
    return fig.text(x/w,1-y/h,str(s),fontsize=size,ha=ha,va="center",color=color,
                    fontweight="bold" if bold else "normal",**kw)

def _axes(fig,left,top,width,height):
    w,h=fig.get_size_inches()*72
    return fig.add_axes([left/w,1-(top+height)/h,width/w,height/h])

def _line(fig,x,y,end):
    w,h=fig.get_size_inches()*72
    fig.add_artist(mpl.lines.Line2D([x/w,end/w],[1-y/h]*2,color="#CBD7DB",lw=.6,transform=fig.transFigure))

def _fmt(v):
    return f"{v:g}"

def _pair(fig,w,h,data,axis,paired=True,group_label=""):
    note="complete pairs over total" if paired else "valid observations"
    _text(fig,10,29,"Mean and 95% t CI   /   n = "+note,7.6,color=gray)
    step=(h-87)/len(data)
    _check(step>=35,"increase height for labels and intervals")
    extent=([0] if paired else [])+[r[k] for r in data for k in ("mean","low","high") if r[k] is not None]
    lo,hi=min(extent),max(extent)
    pad=(hi-lo)*.08 or 1
    a=_axes(fig,14,42,w-28,step*len(data))
    a.set(xlim=(lo-pad,hi+pad),ylim=(len(data),0),yticks=[])
    a.xaxis.set_major_locator(MaxNLocator(5))
    a.set_xlabel(axis,fontsize=8,labelpad=3)
    for j,r in enumerate(data):
        y=j+.72
        m=r["mean"]
        t1=42+j*step
        if paired:
            a.axvline(0,color=gray,lw=.8,ls="--",ymin=1-(j+.92)/len(data),ymax=1-(j+.50)/len(data))
        _text(fig,12,t1+7,(group_label+" "+r["group"]).strip(),8,bold=True)
        count=f'{r["n"]}/{r["total"]}' if paired else f'n = {r["n"]}'
        _text(fig,w*.37,t1+7,count,7.6,ha="center")
        label="No pair" if m is None else f"{m:.2f}  (CI unavailable)"
        if r["n"]>1:
            label=f'{m:.2f}  [{r["low"]:.2f}, {r["high"]:.2f}]'
            a.plot([r["low"],r["high"]],[y,y],color=blue,lw=1.65,marker="|",ms=6)
        _text(fig,w-12,t1+7,label,7.7,ha="right",color=blue,bold=True)
        if m is not None:a.plot(m,y,"o",ms=5,color=ink)
        _line(fig,11,t1-3,w-11)

def _headers(data,w,x_unit,unit):
    result={}
    suffix=lambda u:(" "+u) if u and u!="1" else ""
    for g in dict.fromkeys(r["group"] for r in data):
        block=[r for r in data if r["group"]==g]
        obs=[r for r in block if r["value"] is not None]
        notes=[]
        if obs:
            peak=max(r["value"] for r in obs)
            at=", ".join(_fmt(r["x"]) for r in obs if r["value"]==peak)
            notes.append("Peak "+_fmt(peak)+suffix(unit)+" at "+at+suffix(x_unit))
        else:
            notes.append("No valid readings")
        gap=[]
        for state in ("absent","invalid"):
            at=", ".join(_fmt(r["x"]) for r in block if r["state"]==state)
            if at:gap.append(state+" "+at+suffix(x_unit))
        title=f'{g}    {len(obs)}/{len(block)} valid'
        lines=textwrap.wrap(notes[0],max(16,int((w-24)/5)-len(title)),break_long_words=False)
        gaps=textwrap.wrap("Gaps   "+("     ".join(gap) or "none"),int((w-22)/4.4),break_long_words=False)
        result[g]=(title,lines,gaps)
    return result

def _series(fig,w,h,data,axis,headers):
    groups=list(dict.fromkeys(r["group"] for r in data))
    xs=[r["x"] for r in data]
    ys=[r["value"] for r in data if r["value"] is not None]
    _check(ys,"no numeric observations")
    dx=(max(xs)-min(xs))*.04 or 1
    dy=(max(ys)-min(ys))*.15 or 1
    step=(h-69)/len(groups)
    extra=max(10*(len(lines)+len(gaps)-2) for title,lines,gaps in headers.values())
    _check(step>=82+extra,"increase height for peak and gap labels")
    _text(fig,10,29,"Crosses above the plots mark scheduled gaps",7.6,color=gray)
    for i,g in enumerate(groups):
        block=[r for r in data if r["group"]==g]
        y=42+i*step
        _line(fig,10,y-4,w-10)
        title,lines,gaps=headers[g]
        _text(fig,10,y+5,title,8.2,bold=True)
        for j,note in enumerate(lines):
            _text(fig,w-10,y+5+10*j,note,8,ha="right",color=blue,bold=True)
        for j,gap in enumerate(gaps):
            _text(fig,10,y+17+10*(j+len(lines)-1),gap,7.5,color=gray)
        body=step-54-extra
        a=_axes(fig,36,y+32+extra,w-50,body)
        a.set(xlim=(min(xs)-dx,max(xs)+dx),ylim=(min(ys)-dy,max(ys)+dy))
        a.xaxis.set_major_locator(MaxNLocator(8,steps=[1,2,2.5,5,10]))
        a.yaxis.set_major_locator(MaxNLocator(3))
        a.grid(axis="y",lw=.45,color="#D2DCE0")
        a.plot([r["x"] for r in block],[r["value"] for r in block],"-o",lw=1.2,ms=3.3,color=blue)
        missing=[r["x"] for r in block if r["value"] is None]
        if missing:
            a.plot(missing,[1+5/body]*len(missing),linestyle="none",marker="x",ms=4.3,
                   color=ink,mew=1.15,transform=a.get_xaxis_transform(),clip_on=False)
    _text(fig,w/2,h-10,axis,8.2,ha="center")

def percent_text(p):
    # Do not turn rare outcomes into absolute zero or certainty.
    if 0<p<=.5:return "<1%"
    if 99.5<=p<100:return ">99%"
    return f"{p:.0f}%"

def _matrix(fig,w,h,data,axis):
    cols=list(dict.fromkeys(r["column"] for r in data))
    groups=list(dict.fromkeys(r["group"] for r in data))
    cell={(r["group"],r["column"]):r for r in data}
    left=min(84,12+max(len(str(g)) for g in groups)*5.4)
    cell_width=(w-left-8)/len(cols)
    _check(cell_width>=32,"increase width or abbreviate categories")
    top=39+4.7*max(len(str(c)) for c in cols)
    _check((h-top-79)/len(groups)>=30,"increase height for matrix")
    a=_axes(fig,left,top,w-left-8,h-top-79)
    a.set(xlim=(0,len(cols)),ylim=(len(groups),0))
    a.set_axis_off()
    cmap=mpl.colors.LinearSegmentedColormap.from_list("rate",["#f0f5f6","#0b4c63"])
    for j,c in enumerate(cols):
        a.text(j+.5,-.12,c,fontsize=7.6,rotation=90,ha="center",va="bottom",color=ink)
    for i,g in enumerate(groups):
        a.text(-.12,i+.5,g,fontsize=7.7,ha="right",va="center",color=ink)
        for j,c in enumerate(cols):
            r=cell[g,c]
            p=r["pct"]
            fc="white" if p is None else cmap(p/100)
            a.add_patch(mpl.patches.Rectangle((j,i),1,1,fc=fc,ec="#B5C3C7" if p is None else "white",lw=.7))
            label="Invalid" if r["total"] else "No rows"
            if p is not None:label=percent_text(p)
            lum=1.0
            if p is not None:
                rgb=np.array(fc[:3])
                lum=np.dot([.2126,.7152,.0722],np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4))
            fg="black" if lum>.179 else "white"
            small=p is None and cell_width<38
            a.text(j+.5,i+.34,label,ha="center",va="center",fontsize=7.1 if small else 8,
                   color=fg,fontweight="normal" if p is None else "bold")
            a.text(j+.5,i+.70,"n="+str(r["n"]),ha="center",va="center",fontsize=7.2,color=fg)
    bar=_axes(fig,27,h-68,w-54,6)
    fig.colorbar(mpl.cm.ScalarMappable(norm=mpl.colors.Normalize(0,100),cmap=cmap),
                 cax=bar,orientation="horizontal",ticks=[0,25,50,75,100]).outline.set_visible(False)
    _text(fig,w/2,h-37,axis,8.1,ha="center")
    _text(fig,9,h-23,"n = valid records.  Invalid = all records excluded.",7.6,color=gray)
    _text(fig,9,h-11,"No rows = empty cell.  0% = no successes with n > 0.",7.6,color=gray)

def publish(kind,data,out,*,title,axis,source,width_mm=100,height_mm=None,
            values=None,note="",dpi=508,trace=None,x_unit="",unit="",group_label=""):
    """Produce a new directory. axis must state direction or axes and units. English templates."""
    out=Path(out)
    _check(not out.exists() and data and 86<=width_mm<=240 and dpi>=300,"new directory, data, width and dpi required")
    groups=list(dict.fromkeys(r["group"] for r in data))
    w=width_mm*72/25.4
    if kind=="paired":
        paint=_pair
        h=87+len(groups)*43
        facts="Mean of within-unit differences. Usable technical readings are averaged per unit and phase before subtraction. Each complete pair has equal weight. Missing either phase excludes the unit. Two-sided 95% Student t intervals across independent units require at least two pairs. Complete pairs / total units: "+", ".join(f'{r["group"]} {r["n"]}/{r["total"]}' for r in data)+". These intervals do not test group differences."
    elif kind=="means":
        paint=lambda *args:_pair(*args,paired=False,group_label=group_label)
        h=87+len(groups)*43
        facts="Dots show means across independent observations. Capped lines show two-sided 95% Student t intervals, requiring at least two observations per group. Small samples require approximately normal data."
    elif kind=="scheduled":
        headers=_headers(data,w,x_unit,unit)
        paint=lambda *args:_series(*args,headers)
        extra=max(10*(len(lines)+len(gaps)-2) for title,lines,gaps in headers.values())
        h=69+len(groups)*(89+extra)
        facts="Points show valid readings. Lines join adjacent observed slots on each planned schedule without interpolation. Counts (valid/planned): "+", ".join(f'{g} {sum(r["value"] is not None for r in data if r["group"]==g)}/{sum(r["group"]==g for r in data)}' for g in groups)+". Peaks refer only to observed times."
    elif kind=="fractions":
        paint=_matrix
        h=118+max(len(str(r["column"])) for r in data)*4.7+len(groups)*36
        facts=f'Displayed percentages use 100 times successes divided by valid binary observations within each cell. {sum(r["n"] for r in data)} of {sum(r["total"] for r in data)} records valid. Denominators can differ. A simple cell average need not equal the pooled percentage. No rows indicates no records. Invalid means all records were excluded.'
    else:raise ValueError("unsupported study")
    if height_mm is not None:h=height_mm*72/25.4
    _check(h>=100 and title and axis and source,"missing size or labels")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/"run"
        stage.mkdir()
        with mpl.rc_context({"font.family":"DejaVu Sans","font.size":8,"axes.spines.top":False,
             "axes.spines.right":False,"axes.spines.left":kind=="scheduled","axes.linewidth":.65,
             "axes.labelcolor":ink,"xtick.labelsize":7.5,"ytick.labelsize":7.5,"xtick.major.size":2.5,
             "ytick.major.size":2.5,"pdf.fonttype":42,"svg.hashsalt":"study","text.parse_math":False}):
            fig=plt.figure(figsize=(w/72,h/72))
            try:
                _text(fig,10,13,title,10,bold=True)
                paint(fig,w,h,data,axis)
                with warnings.catch_warnings():
                    warnings.filterwarnings("error",message="Glyph .* missing.*")
                    fig.savefig(stage/"figure.pdf",metadata={"CreationDate":None,"ModDate":None})
                    fig.savefig(stage/"figure.png",dpi=dpi)
                    fig.savefig(stage/"figure.svg",metadata={"Date":None})
            finally:plt.close(fig)
        info=dict(size_mm=[width_mm,h*25.4/72],kind=kind,axis=axis,source=source,rows=data)
        inspect_export(stage,info,dpi)
        for name,records in [("values",data if values is None else values),("units",trace)]:
            if records is not None:
                keys=list(records[0])
                table(stage/(name+".csv"),keys,[[r[k] for k in keys] for r in records])
        (stage/"caption.md").write_text(f"{title}. {axis}. {facts} {note} Source: {source}.\n","utf8")
        info["hashes"]={p.name:sha(p) for p in stage.iterdir()}
        put(stage/"study.json",info)
        stage.rename(out)
    return info


