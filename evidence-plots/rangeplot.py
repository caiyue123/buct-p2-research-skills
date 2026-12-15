"""Small open-ended comparison plot. One quantitative scale, explicit uncertainty semantics."""
from pathlib import Path
from tempfile import TemporaryDirectory
import warnings
import matplotlib as mpl
mpl.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
from matplotlib.font_manager import FontProperties
from contrast import number, band
from cohort import sha, put, table
from draw import inspect_export


def _rows(rows):
    result=[]
    for x in rows:
        label=str(x["label"]).strip()
        kind=x["kind"]
        if kind not in ("interval","point","bounds") or not label:
            raise ValueError("name each row and specify interval, point or bounds")
        m=number(x["estimate"]) if x.get("estimate") is not None else None
        if kind=="point":
            if m is None or x.get("low") is not None or x.get("high") is not None:
                raise ValueError("a point needs only an estimate")
            lo=hi=m
        else:
            lo,hi=band((x["low"],x["high"]))
            if kind=="bounds" and m is not None:
                raise ValueError("do not invent a center for feasible bounds")
            if kind=="interval" and (m is None or not lo<=m<=hi):
                raise ValueError("expected estimate inside the reported interval")
        method=str(x.get("method","")).strip()
        if kind!="point" and not method:raise ValueError("label the range and method")
        result.append(dict(label=label,kind=kind,estimate=m,low=lo,high=hi,method=method))
    if not 1<=len(result)<=6:raise ValueError("use 1-6 rows or split into panels")
    return result


def publish(rows,out,*,title,axis,context,source,reference=0,ref_name="Reference",digits=2,
            width_mm=105,dpi=508,zero=False):
    """Write figure, exact quantities and description. Use one unit throughout."""
    records=_rows(rows)
    out=Path(out)
    if out.exists():raise FileExistsError(out)
    if not (85<=width_mm<=220 and dpi>=300 and 0<=digits<=8 and
            all(str(s).strip() for s in (title,axis,ref_name,source))):
        raise ValueError("check output size, resolution, decimals, labels and source")
    ref=number(reference)
    if not isinstance(context,(list,tuple)) or not 1<=len(context)<=4:
        raise ValueError("supply 1-4 short lines on design and limitations")
    w=width_mm*72/25.4
    margin=15
    h=101+len(records)*57+len(context)*13
    ink="#122E3D"; muted="#384F5F"; teal="#006758"; warm="#9B420F"
    extent=[ref]+([0] if zero else [])+[r[k] for r in records for k in ("low","high")]
    scale=max(extent)-min(extent) or max(abs(ref)*.1,1)
    pad=scale*.09
    def num(x):
        # Avoid printing a value on the reference or zero when separated in the data.
        for d in range(digits,11):
            s=f"{x:.{d}f}"
            if all((x==v)==(float(s)==round(v,d)) for v in (0,ref)):return s
        raise ValueError("use a more informative unit near reference")
    def readout(r):
        if r["kind"]=="point":return num(r["estimate"])
        pair=num(r["low"])+" to "+num(r["high"])
        return pair if r["kind"]=="bounds" else num(r["estimate"])+"   ["+pair+"]"
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp, mpl.rc_context({
            "font.family":"DejaVu Sans","text.parse_math":False,"font.size":8,"pdf.fonttype":42,
            "svg.hashsalt":"evidence-scale","axes.spines.top":False,"axes.spines.left":False,
            "axes.spines.right":False,"axes.linewidth":.6,"xtick.labelsize":7.8}):
        dst=Path(tmp)/"bundle"
        dst.mkdir()
        fig=plt.figure(figsize=(w/72,h/72),dpi=144)
        try:
            renderer=fig.canvas.get_renderer()
            def label(x,y,s,size=8,color=ink,align="left",bold=False,space=None):
                if not s:return
                if "\n" in s:raise ValueError("use one line at a time")
                width=space if space is not None else w-margin*2
                font=FontProperties(size=size,weight="bold" if bold else "normal")
                while renderer.get_text_width_height_descent(s,font,False)[0]*72/fig.dpi>width:
                    size-=.2
                    if size<7.15:raise ValueError("shorten label or widen figure: "+s)
                    font.set_size(size)
                fig.text(x/w,1-y/h,s,color=color,va="center",ha=align,fontproperties=font)
            def rule(y):
                fig.add_artist(mpl.lines.Line2D([margin/w,1-margin/w],[1-y/h]*2,lw=.55,
                               color="#BBCCCF",transform=fig.transFigure))
            label(margin,15,title,11.4,bold=True)
            label(margin,31,axis,8.5,muted)
            label(margin,45,"Dashed line   /   "+ref_name+"   "+num(ref),7.9,warm,bold=True)
            start=55
            bottom=start+57*len(records)
            ax=fig.add_axes([margin/w,1-bottom/h,(w-2*margin)/w,(bottom-start)/h])
            ax.set(xlim=(min(extent)-pad,max(extent)+pad),ylim=(bottom,start),yticks=[])
            locator=MaxNLocator(5)
            ax.xaxis.set_major_locator(locator)
            if min(extent)<0<max(extent):
                # Ensure both directions can be read, even for an asymmetric interval.
                left,right=ax.get_xlim()
                ticks=locator.tick_values(left,right)
                step=ticks[1]-ticks[0]
                ax.set_xlim(min(left,-step),max(right,step))
                ax.set_xticks([v for v in ticks if min(left,-step)-1e-10<=v<=max(right,step)+1e-10])
            ax.tick_params(axis="x",length=3,color=ink,pad=3)
            for i,r in enumerate(records):
                y=start+i*57
                rule(y)
                label(margin,y+10,r["label"],8.8,ink,bold=True)
                label(margin,y+23,r["method"] or "Point estimate",7.6,muted,space=(w-2*margin)*.42)
                label(w-margin,y+23,readout(r),8.6,teal,"right",True,(w-2*margin)*.56)
                cy=y+40
                if zero and ref:ax.plot([0,0],[cy-9,cy+9],lw=.8,color=muted)
                ax.plot([ref,ref],[cy-11,cy+11],color=warm,ls="--",lw=1.1,zorder=1)
                if r["kind"]=="bounds":
                    ax.plot([r["low"],r["high"]],[cy,cy],lw=4,color=teal,marker="|",ms=9,mew=1.3,
                            solid_capstyle="butt",zorder=2)
                elif r["kind"]=="interval":
                    ax.plot([r["low"],r["high"]],[cy,cy],lw=1.5,color=teal,marker="|",ms=7,zorder=2)
                if r["estimate"] is not None:
                    ax.plot(r["estimate"],cy,marker="o",ms=6,mfc=ink,mec="white",mew=.6,zorder=3)
            rule(bottom+23)
            for j,s in enumerate(context):label(margin,bottom+35+13*j,s,8,muted)
            with warnings.catch_warnings():
                warnings.filterwarnings("error",message="Glyph .* missing.*")
                fig.savefig(dst/"figure.pdf",metadata={"CreationDate":None,"ModDate":None})
                fig.savefig(dst/"figure.svg",metadata={"Date":None})
                fig.savefig(dst/"figure.png",dpi=dpi)
        finally:plt.close(fig)
        meta=dict(size_mm=[width_mm,h*25.4/72],rows=records,axis=axis,source=source,reference=ref,context=context)
        inspect_export(dst,meta,dpi)
        table(dst/"values.csv",list(records[0]),[list(r.values()) for r in records])
        cap=[title,axis,ref_name+" "+num(ref)]
        cap.extend(r["label"]+" "+readout(r)+" "+r["method"] for r in records)
        cap.extend(context)
        cap.append("Calculations use the input values before display rounding.")
        cap.append("Source "+source)
        (dst/"caption.md").write_text("\n\n".join(cap)+"\n",encoding="utf8")
        meta["hashes"]={p.name:sha(p) for p in dst.iterdir()}
        put(dst/"range.json",meta)
        dst.rename(out)
    return meta

