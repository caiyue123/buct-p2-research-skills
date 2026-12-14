"""Render from a single validated cohort and reconcile plotted marks with source records."""
import argparse
from pathlib import Path
import warnings
import csv
import math
import statistics
import numpy as np
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from scipy.stats import t
from PIL import Image
from cohort import cohort,get,put,table,sha,save_cohort

COLORS=["#006CA5","#BF4A10","#137754","#853E8C","#A97809","#29456B","#924155","#474747"]
MARKERS=["o","s","^","D","v","P","X","<"]


def reconcile(d,kind,records):
    """Independent readback from exported mark rows using sample statistics."""
    seen=[]
    counts={}
    for group in d["order"]:
        obs={r["record"]:r for r in d["rows"] if r["group"]==group}
        items=[r for r in records if r["group"]==group]
        counts[group]=len(obs)
        if kind=="interval":
            if len(items)!=1:
                raise ValueError("missing or repeated interval")
            row=items[0]
            keys=[int(x) for x in row["source_records"].split(",")]
            if sorted(keys)!=sorted(obs):
                raise ValueError("interval record mismatch")
            y=[v["y"] for v in obs.values()]
            center=statistics.mean(y)
            half=statistics.stdev(y)
            if row["layer"]=="mean_ci95":
                half*=float(t.ppf(.975,len(y)-1))/math.sqrt(len(y))
            elif row["layer"]=="mean_se":
                half/=math.sqrt(len(y))
            elif row["layer"]!="mean_sd":
                raise ValueError("unrecognized interval type")
            for key,wanted in (("y",center),("low",center-half),("high",center+half)):
                if not math.isclose(float(row[key]),wanted,abs_tol=1e-10,rel_tol=1e-10):
                    raise ValueError("interval value mismatch: "+key)
            seen.extend(keys)
        else:
            if kind=="distribution" and sum(row["layer"]=="median_iqr" for row in items)!=1:
                raise ValueError("missing or duplicate group quartiles")
            for row in items:
                if row["layer"]=="median_iqr" and kind=="distribution":
                    y=sorted(r["y"] for r in obs.values())
                    q=statistics.quantiles(y,n=4,method="inclusive") if len(y)>1 else y*3
                    if not all(math.isclose(float(row[k]),v,abs_tol=1e-10) for k,v in zip(["low","y","high"],q)):
                        raise ValueError("quartiles mismatch")
                    continue
                i=int(row["source_records"])
                if i not in obs or float(row["y"])!=obs[i]["y"] or row["layer"]!=kind:
                    raise ValueError("mark source mismatch")
                if kind in ("scatter","trend") and float(row["x"])!=obs[i]["x"]:
                    raise ValueError("x mismatch")
                seen.append(i)
    if sorted(seen)!=sorted(r["record"] for r in d["rows"]) or len(records)!=(
            len(counts) if kind=="interval" else len(seen)+len(counts)*(kind=="distribution")):
        raise ValueError("unexpected mark count")
    return counts


def draw(c,d,out):
    spec=c["plot"]
    if spec.get("font"):
        from matplotlib.font_manager import FontProperties,findfont
        findfont(FontProperties(family=[spec["font"]]),fallback_to_default=False)
    kind=spec["kind"]
    if kind not in ("scatter","distribution","interval","trend"):
        raise ValueError("specify scatter, distribution, interval or trend")
    names=d["order"]
    if len(names)>8:
        raise ValueError("facet or subset explicitly, no silent group dropping")
    if kind in ("scatter","trend") and not (c.get("x") and c.get("x_unit")):
        raise ValueError("an x column and its unit are needed")
    rows=d["rows"]
    for field in ("x","y"):
        if spec.get(field+"log") and (any(r[field] is None or r[field]<=0 for r in rows) or
                field=="x" and kind not in ("scatter","trend")):
            raise ValueError("invalid logarithmic axis")
    dpi=spec.get("dpi",320)
    if dpi<300:
        raise ValueError("publication PNG requires at least 300 dpi")
    width=spec.get("width_mm",156)
    height=spec.get("height_mm",105)
    style={"font.family":spec.get("font","DejaVu Sans"),"font.size":9,"axes.labelsize":10,
           "axes.spines.top":False,"axes.spines.right":False,"axes.edgecolor":"#586471",
           "text.color":"#172635","axes.labelcolor":"#172635","pdf.fonttype":42,"svg.fonttype":"none",
           "axes.linewidth":.8,"axes.titleweight":"bold","axes.titlepad":12,"savefig.bbox":None}
    records=[]
    legend=[]
    err=""
    with mpl.rc_context(style), warnings.catch_warnings(record=True) as notes:
        warnings.simplefilter("always",UserWarning)
        fig,ax=plt.subplots(figsize=(width/25.4,height/25.4),layout="constrained")
        try:
            ax.grid(axis="y",color="#DFE5EB",lw=.6)
            ax.set_axisbelow(True)
            ax.set_ylabel(f"{spec.get('ylabel',c['y'])} ({c['unit']})")
            ax.set_title(spec["title"],loc="left",fontsize=11)
            for i,name in enumerate(names):
                sub=[r for r in rows if r["group"]==name]
                if kind=="trend":
                    sub.sort(key=lambda r:r["x"])
                    if len({r["x"] for r in sub})!=len(sub):
                        raise ValueError("aggregate repeated time explicitly before drawing a line")
                y=np.array([r["y"] for r in sub])
                col,mark=COLORS[i],MARKERS[i]
                label=f"{name} (n={len(y)})"
                legend.append(label)
                if kind in ("scatter","trend"):
                    x=np.array([r["x"] for r in sub])
                    if kind=="trend":
                        line,=ax.plot(x,y,color=col,lw=1.35,marker=mark,markersize=4,label=label)
                        coords=line.get_xydata()
                    else:
                        points=ax.scatter(x,y,s=19,c=col,marker=mark,alpha=.78,edgecolors="white",linewidths=.3,label=label)
                        coords=points.get_offsets()
                elif kind=="distribution":
                    # Horizontal jitter encodes no measurement. Raw y coordinates are untouched.
                    x=i+np.random.default_rng(spec.get("seed",31)+i).uniform(-.16,.16,len(y))
                    points=ax.scatter(x,y,s=17,c=col,marker=mark,alpha=.64,edgecolors="none")
                    coords=points.get_offsets()
                    q1,median,q3=np.quantile(y,[.25,.5,.75])
                    ax.plot([i+.22,i+.22],[q1,q3],lw=3,color=col,solid_capstyle="butt")
                    ax.scatter(i+.22,median,s=42,marker="_",color="#121D29",zorder=5)
                    records.append([name,"median_iqr","",i+.22,median,q1,q3])
                    err="Points are observations with horizontal jitter. Side bars span Q1 to Q3, ticks denote medians."
                else:
                    if len(y)<2:
                        raise ValueError("interval needs replication")
                    what=spec.get("error","ci95")
                    if c.get("pair") and what in ("se","ci95"):
                        raise ValueError("use distribution or compute uncertainty of paired differences explicitly")
                    if what not in ("sd","se","ci95"):
                        raise ValueError("unknown uncertainty measure")
                    s=y.std(ddof=1)
                    e=s if what=="sd" else s/np.sqrt(len(y))*(t.ppf(.975,len(y)-1) if what=="ci95" else 1)
                    center=float(y.mean())
                    if spec.get("ylog") and center-e<=0:
                        raise ValueError("interval crosses log boundary")
                    artist=ax.errorbar(i,center,yerr=e,fmt=mark,ms=6,color=col,capsize=4,lw=1.5)
                    ends=artist.lines[2][0].get_segments()[0][:,1]
                    np.testing.assert_allclose(ends,[center-e,center+e],rtol=1e-12,atol=1e-13)
                    np.testing.assert_allclose(center,d["summary"][i]["mean"])
                    records.append([name,"mean_"+what,",".join(str(r["record"]) for r in sub),i,center,*ends])
                    err={"sd":"Mean ± sample SD.","se":"Mean ± one SE.","ci95":"Means and marginal two-sided 95% t intervals for independent units."}[what]
                    continue
                np.testing.assert_allclose(coords,np.column_stack([x,y]),rtol=0,atol=0)
                for r,(xx,yy) in zip(sub,coords):
                    records.append([name,kind,r["record"],xx,yy,"",""])
            if kind in ("scatter","trend"):
                ax.set_xlabel(f"{spec.get('xlabel',c['x'])} ({c['x_unit']})")
                if c.get("group"):
                    ax.legend(loc="upper left",bbox_to_anchor=(1.01,1),frameon=False,fontsize=8,borderaxespad=0)
            else:
                ax.set_xticks(range(len(names)),[f"{name}\n(n={len([a for a in rows if a['group']==name])})" for name in names])
                ax.set_xlim(-.55,len(names)-.45)
                ax.set_xlabel(spec.get("group_label",c.get("group","")))
            if spec.get("ylog"):
                ax.set_yscale("log")
            if spec.get("xlog"):
                ax.set_xscale("log")
            fig.canvas.draw()
            renderer=fig.canvas.get_renderer()
            if ax.get_position().width<.32:
                raise ValueError("legend too wide, facet or expand")
            for labels in (ax.get_xticklabels(),ax.get_yticklabels()):
                boxes=[x.get_window_extent(renderer) for x in labels if x.get_visible()]
                if any(a.overlaps(b) for a,b in zip(boxes,boxes[1:])):
                    raise ValueError("overlapping ticks; enlarge, wrap or facet")
            rect=fig.get_tightbbox(renderer)
            if min(rect.x0,rect.y0,width/25.4-rect.x1,height/25.4-rect.y1)<-.01:
                raise ValueError("content outside canvas")
            formats=spec.get("formats",["png","pdf"])
            if not formats or set(formats)-{"png","pdf","svg"}:
                raise ValueError("unknown output format")
            for ext in formats:
                fig.savefig(out/("figure."+ext),dpi=dpi,facecolor="white")
            problems=sorted(set(str(w.message) for w in notes if "missing from font" in str(w.message).lower()
                                or "layout not applied" in str(w.message).lower()))
            if problems:
                raise ValueError(problems[:3])
            audit=dict(kind=kind,matplotlib=mpl.__version__,source=d["log"]["sha256"],marks=len(records),
                       xscale=ax.get_xscale(),yscale=ax.get_yscale(),axes=[ax.get_xlabel(),ax.get_ylabel()],
                       encodings=[dict(group=g,color=COLORS[i],marker=MARKERS[i]) for i,g in enumerate(names)])
            if "png" in formats:
                with Image.open(out/"figure.png") as im:
                    im.load()
                    audit.update(pixels=im.size,dpi=im.info.get("dpi"))
                    if abs(im.width-width*dpi/25.4)>1.1 or abs(im.height-height*dpi/25.4)>1.1 or min(audit["dpi"])<dpi-.1:
                        raise ValueError("rendered size/dpi mismatch")
            if "pdf" in formats:
                try:
                    try:
                        import pymupdf as fitz
                    except ImportError:
                        import fitz
                    with fitz.open(out/"figure.pdf") as doc:
                        fonts=doc[0].get_fonts()
                        audit.update(pdf_pages=len(doc),pdf_fonts=[a[3] for a in fonts],
                                     embedded=bool(fonts) and all(a[2]!="Type3" and bool(doc.extract_font(a[0])[-1]) for a in fonts))
                        if not audit["embedded"]:
                            raise ValueError("inspect PDF fonts")
                except ImportError:
                    audit["embedded"]=None
            table(out/"marks.csv",["group","layer","source_records","x","y","low","high"],records)
            with (out/"marks.csv").open(encoding="utf-8",newline="") as stream:
                back=list(csv.DictReader(stream))
            if len(back)!=len(records) or any(float(row["y"])!=r[4] for row,r in zip(back,records)):
                raise ValueError("mark serialization mismatch")
            audit["checked_group_n"]=reconcile(d,kind,back)
            note=f"{spec['title']}. "+", ".join(legend)+". "+err
            note+=f" Horizontal axis {audit['axes'][0] or 'sample group'} ({audit['xscale']}). Vertical axis {audit['axes'][1]} ({audit['yscale']}). "
            note+=f"Excluded {len(d['log']['excluded'])} of {d['log']['n_input']}. Source {c['basis']}. {spec['reason']}"
            (out/"caption.md").write_text(note+"\n",encoding="utf-8")
            audit["hashes"]={p.name:sha(p) for p in out.iterdir() if p.name in ["marks.csv","caption.md"] or p.stem=="figure"}
            put(out/"plot.json",audit)
            return audit
        finally:
            plt.close(fig)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("plan",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    c=get(a.plan)
    d=cohort(c,a.plan.parent)
    a.out.mkdir(parents=True,exist_ok=False)
    save_cohort(d,c,a.out)
    draw(c,d,a.out)
