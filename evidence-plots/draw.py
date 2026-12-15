"""Report-ready figures from a verified population. Render in a private stage and commit as a unit."""
import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
import tempfile
import textwrap
import warnings

import numpy as np
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import MaxNLocator
from scipy.stats import t
from PIL import Image

from cohort import cohort, get, put, table, sha, save_cohort
from checks import read_csv, reconcile, review_pdf, verify, caption_facts

COLORS=["#12304B","#9E4111","#078F72","#67488F","#957000","#3674A0","#923455","#414141"]
MARKERS=["o","s","^","D","v","P","X","<"]
INTENT={"association":"scatter","distribution":"distribution","mean":"interval","ordered series":"trend"}
ERR={"ci95":"Mean and two-sided 95% Student t confidence interval for independent observations.",
     "sd":"Mean ± one sample standard deviation (SD).","se":"Mean ± one standard error (SE)."}
METHOD={"trend":"Ordered observations are joined within measured runs.",
        "distribution":"Horizontal jitter separates individual observations. Bars span Q1 to Q3 and ticks show medians.",
        "scatter":"Points retain the measured coordinates."}


def options(c,d):
    p=c["plot"]
    if "error" in c:
        raise ValueError("move error to plot.error (sd, se or ci95)")
    allowed=set("title kind intent xlabel ylabel group_label font width_mm height_mm dpi formats seed xlog ylog "
                "error reason density_panel single_panel facets note".split())
    if set(p)-allowed:
        raise ValueError("unknown plot option "+str(sorted(set(p)-allowed)))
    kind=p.get("kind","auto")
    if kind=="auto":
        kind=INTENT.get(p.get("intent"))
    if kind not in INTENT.values() or not p.get("title") or not p.get("reason"):
        raise ValueError("provide plot.title, reason and kind or a supported scientific intent")
    if "intent" in p and kind!=INTENT.get(p["intent"]):
        raise ValueError("plot.kind and intent disagree")
    if kind in ("scatter","trend") and not (c.get("x") and c.get("x_unit")):
        raise ValueError("numeric x and x_unit required")
    if len(d["order"])>8:
        raise ValueError("split over 8 groups into explicit panels with common scales")
    for key in ("xlog","ylog","facets","single_panel","density_panel"):
        if key in p and type(p[key]) is not bool:
            raise ValueError("use true or false for "+key)
    if kind!="interval" and "error" in p:
        raise ValueError("plot.error applies to interval only")
    if kind=="interval":
        what=p.get("error","ci95")
        if what not in ERR:
            raise ValueError("use plot.error sd, se or ci95")
        if c.get("pair") and what!="sd":
            raise ValueError("compute paired differences explicitly before estimating precision")
        if any(g["n"]<2 for g in d["summary"]):
            raise ValueError("interval needs replication")
    for field in ("x","y"):
        if p.get(field+"log") and (any(r[field] is None or r[field]<=0 for r in d["rows"]) or
                                   field=="x" and kind not in ("scatter","trend")):
            raise ValueError("invalid logarithmic axis")
    formats=p.get("formats",["png","pdf"])
    if not isinstance(formats,list) or not formats or set(formats)-{"pdf","svg","png"}:
        raise ValueError("use a list of png, pdf or svg")
    if p.get("dpi",320)<300 and "png" in formats:
        raise ValueError("use at least 300 dpi for PNG")
    if p.get("font"):
        from matplotlib.font_manager import findfont,FontProperties
        findfont(FontProperties(family=[p["font"]]),fallback_to_default=False)
    return kind


def decide(p,d,kind):
    names=d["order"]
    groups={g:[r for r in d["rows"] if r["group"]==g] for g in names}
    mode="single"
    measure={}
    counts=Counter()
    collisions=[]
    density=False
    if kind=="scatter":
        seen=defaultdict(list)
        for g,sub in groups.items():
            hits=defaultdict(list)
            for r in sub:
                hits[r["x"],r["y"]].append(r["record"])
            for xy in hits:
                seen[xy].append(g)
            measure[g]=hits
            counts.update(map(len,hits.values()))
        collisions=[dict(x=x,y=y,groups=gs) for (x,y),gs in seen.items() if len(gs)>1]
        nx=len({r["x"] for r in d["rows"]})
        can=(len(names)==1 and 2<=nx<=30 and len({r["y"] for r in d["rows"]})>=2
             and not p.get("xlog") and not p.get("ylog"))
        if p.get("density_panel") and (not can or p.get("single_panel")):
            raise ValueError("density panel needs a single linear series with 2–30 distinct x and varying y")
        density=bool(can and not p.get("single_panel") and p.get("density_panel",
                len(d["rows"])>=150 and nx<=16 and len({r["y"] for r in d["rows"]})>=6))
        if p.get("facets") and (len(names)<2 or p.get("single_panel")):
            raise ValueError("facets need multiple groups and permission for multiple panels")
        if len(names)>1 and not p.get("single_panel") and p.get("facets",bool(collisions) or len(names)>4):
            mode="facets"
    elif p.get("density_panel") or p.get("facets"):
        raise ValueError("density_panel and facets require scatter")
    width=p.get("width_mm",186 if density else 156)
    if density:
        mode="stack" if width<145 or nx>16 else "side"
    n=len(names)
    ncol=1
    if mode=="facets" and width>=130:
        ncol=3 if n in (3,6) and width>=152 else 2
    body_rows=math.ceil(n/ncol) if mode=="facets" else (2 if mode=="stack" else 1)
    height=p.get("height_mm",max(105,body_rows*51+36) if body_rows>1 else (91 if mode=="facets" else 105))
    if not (width>0 and height>0):
        raise ValueError("invalid figure dimensions")
    return groups,mode,measure,counts,collisions,width,height,ncol,body_rows


def display_axis(label,unit):
    if str(unit).lower().strip() in ("as recorded","unknown","unspecified"):
        return label+" (unit unspecified)"
    return label if str(unit)=="1" else f"{label} ({unit})"


def length_unit(measure,mode,width,height):
    """Use centered short strokes when x spacing permits and circle areas mask nearby ordinates."""
    if mode not in ("stack","side"):
        return 0
    hits=next(iter(measure.values()))
    xs=sorted(set(x for x,y in hits))
    ys=[y for x,y in hits]
    maximum=max(map(len,hits.values()))
    if maximum<=1 or maximum>10:
        return 0
    # Conservative estimate in points. Check against real rendered distances again below.
    usable_x=(width*.43-17 if mode=="side" else width-28)*72/25.4
    usable_y=(height*.48 if mode=="stack" else height)*72/25.4
    step=min(np.diff(xs))/(xs[-1]-xs[0])*usable_x/1.12
    distances=[p for x in xs for p in np.diff(sorted(y for u,y in hits if x==u))]
    if not distances or min(distances)*usable_y/(max(ys)-min(ys))>4:
        return 0
    unit=min(1.85,step*.85/maximum)
    return unit if unit>=1.05 else 0


def scatter(ax,sub,hits,col,mark,area,unit):
    xy=list(hits)
    ns=[len(hits[k]) for k in xy]
    if unit:
        sizes=(unit*np.array(ns))**2
        points=ax.scatter(*zip(*xy),s=sizes,color=col,marker="_",linewidths=.78,zorder=3)
    else:
        sizes=area*np.array(ns)
        points=ax.scatter(*zip(*xy),s=sizes,color=col,marker=mark,alpha=.88,
                          edgecolors="white",linewidths=.24,zorder=3)
    actual=points.get_offsets()
    np.testing.assert_allclose(actual,xy,atol=0,rtol=0)
    np.testing.assert_allclose(points.get_sizes(),sizes)
    by_xy=dict(zip(xy,actual))
    positions=np.array([by_xy[r["x"],r["y"]] for r in sub])
    return positions,dict(records=len(sub),distinct=len(xy),max_n=max(ns),
        repeated=[dict(x=x,y=y,n=len(ids),ids=ids) for (x,y),ids in hits.items() if len(ids)>1])


def density_view(fig,ax,heat,sub,info,xlabel,ylabel,stack,width):
    x=np.array([r["x"] for r in sub])
    y=np.array([r["y"] for r in sub])
    levels=np.unique(x)
    edges=np.linspace(min(y),max(y),min(22,max(8,round(len(y)**.5)))+1)
    bins=np.stack([np.histogram(y[x==k],bins=edges)[0] for k in levels],axis=1)
    totals=bins.sum(axis=0)
    if list(totals)!=[np.count_nonzero(x==k) for k in levels]:
        raise ValueError("density counts disagree")
    info.update(levels=levels.tolist(),edges=edges.tolist(),counts=bins.tolist(),per_level=totals.tolist())
    pad=.045*(edges[-1]-edges[0])
    for a in [ax,heat]:
        a.set_ylim(edges[0]-pad,edges[-1]+pad)
    cmap=mpl.colors.LinearSegmentedColormap.from_list("counts",["#d9e7ee","#4e93af","#103a60"])
    mesh=heat.pcolormesh(np.arange(len(levels)+1),edges,np.ma.masked_equal(bins,0),cmap=cmap,
                          vmin=0,vmax=int(bins.max()),edgecolors="white",linewidth=.22)
    scale=fig.colorbar(mesh,ax=heat,shrink=.88,pad=.025,aspect=18)
    scale.locator=MaxNLocator(nbins=4,integer=True)
    scale.update_ticks()
    scale.set_label("Count",fontsize=8)
    scale.ax.tick_params(labelsize=7.5)
    heat.set_title("B   Counts by level",loc="left",fontsize=9)
    labels=[str(float(k)).removesuffix(".0") for k in levels]
    dense=len(levels)>7 or width<82 or max(map(len,labels))>5
    tags=[f"{v} | {n}" if dense else f"{v}\n{n}" for v,n in zip(labels,totals)]
    heat.set_xticks(np.arange(len(levels))+.5,tags,rotation=90 if dense else 0,fontsize=7.5)
    heat.set_xlabel(xlabel+(" | n" if dense else " / sample size"),fontsize=8)
    if stack:
        heat.set_ylabel(ylabel)
    else:
        heat.tick_params(axis="y",left=False,labelleft=False)
    return f"Panel B shows absolute counts in {len(edges)-1} equal-width bins. Blank cells have zero records. The second label at each level is n. Counts depend on sampling effort."


def trend(ax,sub,gaps,col,mark):
    if len({r["x"] for r in sub})!=len(sub):
        raise ValueError("aggregate repeated time explicitly before drawing a line")
    # Break only at known exclusions in the same run. Irregular spacing is not a missing observation.
    xs,ys,links=[],[],[]
    for i,r in enumerate(sub):
        if i:
            prev=sub[i-1]
            if any(prev["x"]<u<r["x"] for u in gaps):
                xs.append(np.nan)
                ys.append(np.nan)
            else:
                links.append([prev["record"],r["record"]])
        xs.append(r["x"])
        ys.append(r["y"])
    artist,=ax.plot(xs,ys,color=col,lw=1.35,marker=mark,markersize=4,zorder=3)
    coords=artist.get_xydata()
    return coords[np.isfinite(coords[:,1])],links


def interval(ax,sub,i,what,col,mark,log):
    y=np.array([r["y"] for r in sub])
    center=float(y.mean())
    half=y.std(ddof=1)
    if what!="sd":
        half/=np.sqrt(len(y))
    if what=="ci95":
        half*=t.ppf(.975,len(y)-1)
    if log and center-half<=0:
        raise ValueError("interval crosses log boundary")
    obj=ax.errorbar(i,center,yerr=half,fmt=mark,ms=5.8,color=col,capsize=4,lw=1.45)
    ends=obj.lines[2][0].get_segments()[0]
    np.testing.assert_allclose(ends,[[i,center-half],[i,center+half]],rtol=1e-12,atol=1e-13)
    return [sub[0]["group"],"mean_"+what,",".join(str(r["record"]) for r in sub),
            float(obj.lines[0].get_xdata()[0]),float(obj.lines[0].get_ydata()[0]),*ends[:,1]]


def legends(kind,groups,mode,counts,area,unit):
    keys=[]
    if kind in ("scatter","trend") and mode!="facets" and len(groups)>1:
        for i,(g,sub) in enumerate(groups.items()):
            keys.append(Line2D([],[],color=COLORS[i],marker=MARKERS[i],lw=1.4 if kind=="trend" else 0,
                              markersize=4.4,label=f"{g} (n={len(sub)})"))
    if counts and max(counts)>1:
        ns=sorted(set([1,*counts])) if len(counts)<=4 else sorted(set([1,round(math.sqrt(max(counts))),max(counts)]))
        for n in ns:
            keys.append(Line2D([],[],marker="_" if unit else "o",lw=0,color="#24435a",markeredgewidth=.8,
                               markersize=unit*n if unit else math.sqrt(area*n),label=f"×{n}"))
    return keys


def layout(mode,width,height,body_rows,ncol,keys,n,title):
    # The key has its own row. Its frame and labels cannot cover the title or observations.
    cols=2 if mode=="side" else ncol
    rows=body_rows
    fig=plt.figure(figsize=(width/25.4,height/25.4),layout="constrained")
    fig.get_layout_engine().set(w_pad=.055,h_pad=.055,hspace=.045,wspace=.035)
    fig.suptitle(textwrap.fill(title,max(17,int(width*.425)),break_long_words=False),fontsize=10 if width<110 else 11,
                 fontweight="bold")
    nkey=min(len(keys),max(1,int(width/(max((len(k.get_label()) for k in keys),default=1)*1.5+10))))
    keylines=math.ceil(len(keys)/nkey) if nkey else 0
    keyheight=keylines*5.2+1.7 if keys else 0
    heights=([keyheight] if keys else [])+[max(10,(height-keyheight-10)/rows)]*rows
    gs=fig.add_gridspec(len(heights),cols,height_ratios=heights)
    legend=None
    if keys:
        legax=fig.add_subplot(gs[0,:])
        legax.set_axis_off()
        legend=legax.legend(handles=keys,loc="center",fontsize=7.6,ncol=nkey,
                     frameon=False,borderaxespad=0,borderpad=.15,columnspacing=1.2,handletextpad=.45,handlelength=1.4)
    axes=[]
    for i in range(n if mode=="facets" else 1):
        common=axes[0] if i else None
        axes.append(fig.add_subplot(gs[int(bool(keys))+i//cols,i%cols],sharex=common,sharey=common))
    heat=fig.add_subplot(gs[-1,-1],sharey=axes[0]) if mode in ("stack","side") else None
    return fig,axes,heat,legend


def render(c,d,out):
    p=c["plot"]
    kind=options(c,d)
    groups,mode,measure,counts,collisions,width,height,ncol,body_rows=decide(p,d,kind)
    names=d["order"]
    rows=d["rows"]
    xlabel=(display_axis(p.get("xlabel",c["x"]),c["x_unit"]) if kind in ("scatter","trend")
            else p.get("group_label",c.get("group","Group")))
    ylabel=display_axis(p.get("ylabel",c["y"]),c["unit"])
    err=p.get("error","ci95")
    explanation=ERR[err] if kind=="interval" else METHOD[kind]
    unit=length_unit(measure,mode,width,height)
    if counts and max(counts)>1:
        scale="Centered mark length" if unit else "Marker area within a series"
        explanation+=f" {scale} encodes count at identical coordinates (× = observations)."
    if collisions:
        explanation+=f" {len(collisions)} positions occur in multiple groups."
        if mode!="facets":
            explanation+=" Some groups overlap at those positions."
    if kind=="trend" and d["log"]["gaps"]:
        explanation+=" Recorded missing or excluded readings interrupt the line. No values were interpolated."
    area=min(9 if len(rows)>300 else 18,280/max(counts,default=1))
    keys=legends(kind,groups,mode,counts,area,unit)
    compact=width<120 or mode!="single"
    style={"font.family":p.get("font","DejaVu Sans"),"font.size":8 if compact else 9,
           "axes.labelsize":8.5 if compact else 10,"axes.labelpad":4,"axes.spines.top":False,
           "axes.spines.right":False,"axes.edgecolor":"#536575","text.color":"#152F42","axes.labelcolor":"#152F42",
           "xtick.color":"#1A3547","ytick.color":"#1A3547","pdf.fonttype":42,"svg.fonttype":"none",
           "axes.linewidth":.75,"axes.titleweight":"bold","axes.titlepad":6,"savefig.bbox":None}
    records=[]
    info=dict(kind=kind,layout=mode,matplotlib=mpl.__version__,source=d["log"]["sha256"],
              density_panel=mode in ("side","stack"),cross_group=collisions,scatter={},connections={},
              axes=[xlabel,ylabel],encodings=[],decision=p["reason"],size_mm=[width,height],
              xscale="categorical" if kind in ("interval","distribution") else ("log" if p.get("xlog") else "linear"),
              yscale="log" if p.get("ylog") else "linear")
    if kind=="interval":
        info["error"]=err
    if kind=="scatter":
        info["frequency_scale"]=dict(channel="length" if unit else "area",unit_pt=unit or None,
                                      unit_pt2=None if unit else area)
    with mpl.rc_context(style),warnings.catch_warnings(record=True) as notes:
        warnings.simplefilter("always",UserWarning)
        fig,axes,heat,legend=layout(mode,width,height,body_rows,ncol,keys,len(names),p["title"])
        try:
            for i,(name,sub) in enumerate(groups.items()):
                ax=axes[i] if mode=="facets" else axes[0]
                color=COLORS[i]
                marker="_" if unit else ("o" if mode=="facets" else MARKERS[i])
                info["encodings"].append(dict(group=name,color=color,marker=marker))
                if mode=="facets":
                    label=textwrap.fill(f"{chr(65+i)}   {name} (n={len(sub)})",
                                        max(12,int((width/ncol-9)*.49)),break_long_words=True)
                    ax.set_title(label,loc="left",fontsize=8.5)
                if kind=="interval":
                    records.append(interval(ax,sub,i,err,color,marker,p.get("ylog")))
                    continue
                if kind=="trend":
                    sub=sorted(sub,key=lambda r:r["x"])
                    gaps=[r["x"] for r in d["log"]["gaps"] if r["group"]==name]
                    coords,info["connections"][name]=trend(ax,sub,gaps,color,marker)
                    x=[r["x"] for r in sub]
                elif kind=="scatter":
                    coords,info["scatter"][name]=scatter(ax,sub,measure[name],color,marker,area,unit)
                    x=[r["x"] for r in sub]
                    if heat is not None:
                        ax.set_title("A   Observations",loc="left",fontsize=9)
                        explanation+=" "+density_view(fig,ax,heat,sub,info["scatter"][name],xlabel,ylabel,mode=="stack",width)
                else:
                    y=np.array([r["y"] for r in sub])
                    x=i+np.random.default_rng(p.get("seed",31)+i).uniform(-.16,.16,len(y))
                    marks=ax.scatter(x,y,s=15,c=color,marker=marker,alpha=.92,edgecolors="white",linewidths=.22)
                    coords=marks.get_offsets()
                    q1,median,q3=np.quantile(y,[.25,.5,.75])
                    ax.plot([i+.22,i+.22],[q1,q3],lw=3,color=color,solid_capstyle="butt")
                    ax.scatter(i+.22,median,s=42,marker="_",color="#121D29",zorder=5)
                    records.append([name,"median_iqr","",i+.22,median,q1,q3])
                np.testing.assert_allclose(coords,np.column_stack([x,[r["y"] for r in sub]]),rtol=0,atol=0)
                records.extend([name,kind,r["record"],xx,yy,"",""] for r,(xx,yy) in zip(sub,coords))
            for i,ax in enumerate(axes):
                ax.set_axisbelow(True)
                ax.grid(axis="y",color="#DFE6EA",lw=.55)
                if i%ncol==0:
                    ax.set_ylabel(ylabel)
                if mode!="facets" or i+ncol>=len(axes):
                    ax.set_xlabel(xlabel)
                if kind in ("interval","distribution"):
                    nch=max(4,int((width-18)*.56/len(names)))
                    labels=["\n".join(textwrap.fill(part,nch,break_long_words=True) for part in name.splitlines())+
                            f"\n(n={len(groups[name])})" for name in names]
                    ax.set_xticks(range(len(names)),labels)
                    ax.set_xlim(-.55,len(names)-.45)
                if p.get("xlog"):
                    ax.set_xscale("log")
                if p.get("ylog"):
                    ax.set_yscale("log")
                elif mode in ("stack","facets"):
                    ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
                for field,axis in [("xlog",ax.xaxis),("ylog",ax.yaxis)]:
                    if p.get(field):
                        axis.set_major_formatter(mpl.ticker.FuncFormatter(lambda z,_: f"{z:g}"))
                        axis.set_minor_formatter(mpl.ticker.NullFormatter())
                if kind=="interval":
                    ax.text(.99,.985,{"sd":"Mean ± SD","se":"Mean ± SE","ci95":"Mean · 95% CI"}[err],
                            transform=ax.transAxes,ha="right",va="top",fontsize=8)
                    ax.margins(y=.16)
            fig.canvas.draw()
            if mode=="stack":
                # Compare the two rotated titles at their actual size. Prefer a shared label
                # to making the measurement text smaller or changing the requested dimensions.
                renderer=fig.canvas.get_renderer()
                upper=axes[0].yaxis.label.get_window_extent(renderer)
                lower=heat.yaxis.label.get_window_extent(renderer)
                if (upper.y0-lower.y1)*72/fig.dpi < 8:
                    axes[0].set_ylabel("")
                    heat.set_ylabel("")
                    fig.supylabel(ylabel,fontsize=8.5)
                    fig.canvas.draw()
            renderer=fig.canvas.get_renderer()
            if heat is not None:
                dist=info["scatter"][names[0]]
                values=np.asarray(dist["counts"])
                dx=heat.get_window_extent(renderer).width*72/fig.dpi/values.shape[1]
                dy=heat.get_window_extent(renderer).height*72/fig.dpi/values.shape[0]/1.09
                info["cell_labels"]=bool(dx>=5*len(str(values.max()))+2 and dy>=10.2)
                if info["cell_labels"]:
                    mesh=heat.collections[0]
                    for j,i in zip(*np.nonzero(values)):
                        v=values[j,i]
                        rgb=np.asarray(mesh.cmap(mesh.norm(v))[:3])
                        luminance=np.dot(np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4),
                                         [.2126,.7152,.0722])
                        y=(dist["edges"][j]+dist["edges"][j+1])/2
                        heat.text(i+.5,y,str(v),fontsize=7.1,ha="center",va="center",clip_on=True,
                                  color="#ffffff" if luminance<.18 else "#071118")
                if unit:
                    px=axes[0].transData.transform([(x,0) for x in dist["levels"]])[:,0]
                    if min(np.diff(px))*72/fig.dpi<=max(counts)*unit:
                        raise ValueError("frequency strokes too wide; increase width")
            if legend:
                keybox=legend.get_window_extent(renderer)
                if keybox.overlaps(fig._suptitle.get_window_extent(renderer)) or any(
                        keybox.overlaps(ax.get_tightbbox(renderer)) for ax in axes+([heat] if heat else [])):
                    raise ValueError("key obstructs panel or title; increase height or shorten labels")
            for ax in axes+([heat] if heat else []):
                if ax.get_window_extent(renderer).height/fig.dpi<.65:
                    raise ValueError("panel too short, increase height_mm")
                for labels in (ax.get_xticklabels(),ax.get_yticklabels()):
                    boxes=[v.get_window_extent(renderer) for v in labels if v.get_visible() and v.get_text()]
                    if any(a.overlaps(b) for a,b in zip(boxes,boxes[1:])):
                        raise ValueError("overlapping ticks; enlarge, wrap or facet")
            rect=fig.get_tightbbox(renderer)
            if min(rect.x0,rect.y0,width/25.4-rect.x1,height/25.4-rect.y1)<-.01:
                raise ValueError("content outside canvas; adjust title, width or height")
            dpi=p.get("dpi",320)
            for ext in p.get("formats",["png","pdf"]):
                fig.savefig(out/("figure."+ext),dpi=dpi,facecolor="white")
            problems=sorted(set(str(w.message) for w in notes if "missing from font" in str(w.message).lower()
                                or "layout not applied" in str(w.message).lower()))
            if problems:
                raise ValueError(problems[:3])
        finally:
            plt.close(fig)
    inspect_export(out,info,dpi)
    table(out/"marks.csv",["group","layer","source_records","x","y","low","high"],records)
    info["marks"]=len(records)
    info["checked_group_n"]=reconcile(d,kind,read_csv(out/"marks.csv"),err)
    log=d["log"]
    excluded={r["record"]:r["reasons"] for r in log["excluded"]}
    table(out/"sources.csv",["source_record","source_key","status","reasons"],[
        [i,json.dumps({k:r[k] for k in c.get("key",[])},ensure_ascii=False),
         "excluded" if i in excluded else "included",", ".join(excluded.get(i,[]))]
        for i,r in enumerate(log["source_rows"],1)])
    info["dynamic_caption"]=True
    parts=[p["title"].rstrip(".")+".",explanation,caption_facts(c,d,kind),
           f"Axes: {xlabel} ({info['xscale']}) and {ylabel} ({info['yscale']})."]
    parts.extend(["Source: "+c["basis"].rstrip(".")+".",p["reason"],p.get("note","")])
    if p.get("xlog") or p.get("ylog"):
        parts.append("Logarithmic scales use base 10 and require positive displayed values.")
    (out/"caption.md").write_text(" ".join(str(s).strip() for s in parts if s)+"\n",encoding="utf8")
    info["hashes"]={f.name:sha(f) for f in sorted(out.iterdir())}
    put(out/"plot.json",info)
    return info


def inspect_export(out,info,dpi):
    width,height=info["size_mm"]
    if (out/"figure.png").exists():
        with Image.open(out/"figure.png") as im:
            im.load()
            info.update(pixels=im.size,dpi=im.info.get("dpi"))
            if (abs(im.width-width*dpi/25.4)>1.1 or abs(im.height-height*dpi/25.4)>1.1
                    or not info["dpi"] or min(info["dpi"])<dpi-.1):
                raise ValueError("rendered size/dpi mismatch")
    if (out/"figure.pdf").exists():
        try:
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz
        except ImportError:
            info.update(embedded=None,pdf_readability=None)
            return
        with fitz.open(out/"figure.pdf") as doc:
            page=doc[0]
            box=page.rect
            if len(doc)!=1 or max(abs(box.width*25.4/72-width),abs(box.height*25.4/72-height))>.1:
                raise ValueError("incorrect PDF page size")
            info["pdf_readability"]=review_pdf(page,7)
            if info["pdf_readability"]["issues"]:
                raise ValueError("PDF requires reflow: "+str(info["pdf_readability"]["issues"][:3]))
            fonts=page.get_fonts()
            info.update(pdf_pages=len(doc),pdf_fonts=[a[3] for a in fonts],
                        embedded=bool(fonts) and all(a[2]!="Type3" and bool(doc.extract_font(a[0])[-1]) for a in fonts))
            if not info["embedded"]:
                raise ValueError("inspect PDF fonts")


def run(plan,out):
    plan=Path(plan).resolve()
    return render_plan(get(plan),plan.parent,out)


def render_plan(c,base,out):
    """Use an in-memory plan while keeping its input paths relative to the original base."""
    out=Path(out).absolute()
    if out.exists():
        raise FileExistsError("choose a new output folder")
    d=cohort(c,base)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent,prefix=".render-") as tmp:
        stage=Path(tmp)/"bundle"
        stage.mkdir()
        save_cohort(d,c,stage)
        render(c,d,stage)
        result=verify(stage)
        if sha(base/c["input"])!=d["log"]["sha256"]:
            raise ValueError("source changed before delivery")
        stage.rename(out)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("plan",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    print(json.dumps(run(args.plan,args.out),ensure_ascii=False))
