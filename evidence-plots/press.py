"""Physical composition, editable export and a ledger in PDF points (origin top left)."""
import math, sys, warnings
from pathlib import Path
import matplotlib as mpl
mpl.use("Agg")
from matplotlib import pyplot as plt, font_manager as fm
from matplotlib.backends.backend_agg import RendererAgg
from matplotlib.ticker import MaxNLocator, FuncFormatter
import numpy as np
from records import need, short, write, table

INK="#18232A"
MUTED="#45525B"
RULE="#BBC6CA"
BLUE="#226788"
GREEN="#007B72"
OCHRE="#C25C29"
COLORS=[BLUE,OCHRE,GREEN,"#805A96","#9C455E","#5A6D30","#42546C","#86532F"]
SYMBOLS=["o","^","s","D","v","P","X","h"]
MM=72/25.4
MEASURE=RendererAgg(1,1,144)
_EXTERNAL_ALIGNMENT=None

def configure(d):
    available={f.name for f in fm.fontManager.ttflist}
    font=d.s.get("font")
    need(not font or font in available,"Requested font unavailable: "+str(font))
    wanted=[font] if font else ["Arial","Liberation Sans","DejaVu Sans"]
    sample=str(d.s)+str(d.order)
    if d.s.get("lang")=="zh" or any("\u3400"<=c<="\u9fff" for c in sample):
        wanted=([font] if font else [])+["Microsoft YaHei","Noto Sans CJK SC","Source Han Sans SC","WenQuanYi Zen Hei","SimHei","DengXian","Noto Sans CJK JP"]+wanted
    face=next(v for v in wanted if v in available)
    mpl.rcParams.update({"font.family":[face],"pdf.fonttype":42,"ps.fonttype":42,"svg.fonttype":"none",
        "svg.hashsalt":"evidence-plates-10","font.size":7,"axes.labelsize":7,"xtick.labelsize":6.5,
        "ytick.labelsize":6.5,"text.color":INK,"axes.labelcolor":INK,"xtick.color":INK,"ytick.color":INK,
        "axes.spines.top":False,"axes.spines.right":False,"axes.linewidth":.55,"axes.edgecolor":INK,
        "axes.grid":False,"xtick.major.width":.5,"ytick.major.width":.5,"xtick.major.size":2.4,
        "ytick.major.size":2.4,"xtick.major.pad":2.7,"ytick.major.pad":2.7,"legend.frameon":False,
        "savefig.facecolor":"white","figure.facecolor":"white","axes.facecolor":"white",
        "text.parse_math":False,"path.simplify":False,"pdf.compression":6})
    d.extra["font"]=face

def measure(t,size=7,bold=False,style="normal"):
    f=fm.FontProperties(size=size,weight="bold" if bold else "normal",style=style)
    return max([MEASURE.get_text_width_height_descent(x,f,False)[0]/2 for x in str(t).split("\n")]+[0])

def axis_label(d,which="y"):
    x=which=="x"
    label=d.s.get(which+"label",d.s.get(which,"Value"))
    unit=d.s.get("x_unit","单位未注明" if d.s.get("lang")=="zh" else "unit not reported") if x else d.unit
    return label+(" ("+str(unit)+")" if unit else "")

def bounds(values,pad=.065,include=None):
    vs=[v for v in values if v is not None]
    if include is not None:vs.append(include)
    need(vs,"No finite values for axis")
    a,b=min(vs),max(vs)
    gap=(b-a)*pad if b>a else max(.08*abs(a),.5)
    return a-gap,b+gap

def ticks(ax,axis,n=5,whole=False):
    a=ax.xaxis if axis=="x" else ax.yaxis
    low,high=a.get_view_interval()
    unit=abs(high-low)*1e-12
    label=lambda v:short(v).replace("-","−") if abs(v)>unit else "0"
    span=ax.get_position().width*ax.figure.get_figwidth()*72
    for count in range(max(n,3),1,-1):
        loc=MaxNLocator(nbins=count,steps=[1,2,2.5,5,10],integer=whole)
        vals=[v for v in loc.tick_values(low,high) if low<=v<=high]
        if axis!="x" or all((b-a0)*span/(high-low)>4+(measure(label(a0),6.5)+measure(label(b),6.5))/2 for a0,b in zip(vals,vals[1:])):break
    a.set_major_locator(loc)
    a.set_major_formatter(FuncFormatter(lambda v,_:label(v)))

def hide(ax,axis="y"):
    (ax.yaxis if axis=="y" else ax.xaxis).set_visible(False)
    ax.spines["left" if axis=="y" else "bottom"].set_visible(False)

class Plate:
    def __init__(self,d,h):
        self.d=d
        self.w=d.width
        self.h=h
        need(45<h<=d.s.get("max_height_mm",170)*MM+.01,f"Height {h/MM:.1f} mm. Split groups, widen or set max_height_mm if allowed")
        self.fig=plt.figure(figsize=(self.w/72,h/72),dpi=300)
        self.axes=[]
        self.layers=[]
        self.orientation=None
        self.columns=2
    def axis(self,x,b,w,h,tag=None):
        need(min(w,h)>14 and x>=0 and b>=0 and x+w<=self.w+.02 and b+h<=self.h+.02,"Insufficient space for plot. Shorten labels or widen")
        ax=self.fig.add_axes([x/self.w,b/self.h,w/self.w,h/self.h])
        ax._panel=tag or "main"
        self.axes.append(ax)
        return ax
    def text(self,x,y,t,size=7,bold=False,ha="left",**kwargs):
        return self.fig.text(x/self.w,y/self.h,str(t),size=size,ha=ha,va="center",
                             weight="bold" if bold else "normal",**kwargs)
    def heading(self,x,y,letter,t):
        self.text(x,y,letter,8,True)
        self.text(x+12,y,t,7,True)
    def key(self,x,y,i):
        """Associate the printed symbol next to the group name with the source group."""
        from matplotlib.lines import Line2D
        gid="key-"+str(i+1)
        color=COLORS[i]
        shape=SYMBOLS[i]
        icon=Line2D([x/self.w],[y/self.h],transform=self.fig.transFigure,marker=shape,
                    markersize=3.55,markeredgewidth=.35,color=color,linestyle="none")
        icon.set_gid(gid)
        self.fig.add_artist(icon)
        g=self.d.order[i]
        self.d.extra.setdefault("keys",[]).append(dict(layer=gid,element=0,geometry="points",symbol=shape,
            size_pt=3.55,color=color.lower(),opacity=1.,page_x=x,page_y=self.h-y,group=g,label=self.d.name(g)))
    def register(self,ax,artist,kind,role,x,y,rows):
        gid="evidence-"+str(len(self.layers)+1)
        artist.set_gid(gid)
        self.layers.append((ax,gid,kind,role,x,y,rows,artist))
        return artist
    def dots(self,ax,x,y,rows,role="observations",size=3,color=BLUE,shape="o",**kw):
        if not len(x):return
        need(len(x)==len(y)==len(rows),"Mark count mismatch")
        obj=ax.scatter(x,y,s=size**2,c=color,marker=shape,linewidths=kw.pop("linewidths",0),
                       zorder=kw.pop("zorder",3),**kw)
        obj._ink_symbol=shape
        return self.register(ax,obj,"points",role,x,y,rows)
    def line(self,ax,x,y,rows,role,color=INK,lw=.8,**kw):
        obj,=ax.plot(x,y,color=color,lw=lw,solid_capstyle="butt",**kw)
        return self.register(ax,obj,"line",role,x,y,[rows]*len(x))
    def export(self,out):
        d=self.d
        f=self.fig
        if d.s.get("lang")=="zh" and not d.extra.get("study"):
            import language
            language.translate(f,d)
        f.canvas.draw()
        import axes_text
        axis_goals=axes_text.register(self)
        dims=np.array([self.w,self.h,self.w,self.h])
        rects=np.array([ax.get_position().extents*dims for ax in self.axes])
        if len(self.axes)>1:
            if self.orientation=="paired":
                need(len(self.axes)==3 and np.max(abs(rects[0,[1,3]]-rects[1,[1,3]]))<=1.5 and
                     rects[2,3]<rects[0,1],"Misaligned measurements and changes")
            elif self.orientation=="grid":
                k=self.columns
                pairs=[(a,a+1) for a in range(len(self.axes)-1) if (a+1)%k]
                for pairs,cols in [(pairs,[1,3]), ([(a,a+k) for a in range(len(self.axes)-k)],[0,2])]:
                    for a,b in pairs:
                        need(np.max(abs(rects[a,cols]-rects[b,cols]))<=1.5,"Misaligned grid")
            else:
                cols=[1,3] if self.orientation=="row" else [0,2]
                need(np.max(np.ptp(rects[:,cols],axis=0))<=1.5,"Misaligned panels")
        align=dict(orientation=self.orientation,columns=self.columns if self.orientation=="grid" else None,rects=rects.tolist(),units="pt from bottom left")
        write(out/"alignment.json",align)
        # Only declare the orientation, axis type and panel bounds. Recover scale from the printed PDF.
        d.extra["read_axes"]=[]
        for i,ax in enumerate(self.axes):
            dims={"sensitivity":"xy","trend":"xy","hist":"xy","matrix":"","pair":"x" if d.extra.get("pair_rows") else "y",
                  "relation":"xy" if i==0 or d.extra.get("relation_panels") else "x"}.get(d.kind,"x")
            if hasattr(ax,"_numeric"):dims=ax._numeric
            for dim in dims:
                j=-1 if d.kind=="hist" and dim=="x" else i
                x0,y0,x1,y1=rects[j]
                scale="date" if dim=="x" and d.s.get("date") else getattr(ax,"get_"+dim+"scale")()
                d.extra["read_axes"].append(dict(panel=ax._panel,dim=dim,scale=scale,rect=[x0,self.h-y1,x1,self.h-y0]))
        if _EXTERNAL_ALIGNMENT is not None:
            _EXTERNAL_ALIGNMENT(self,out)
        # Keep the composed labels separate from data vertices. Coordinates use the top-left origin.
        labels=[]
        for t in f.texts:
            val=t.get_text()
            if not val.strip() or "\n" in val:continue
            gid="readout-"+str(len(labels)+1)
            t.set_gid(gid)
            if hasattr(t,"_read_from"):
                d.extra.setdefault("study_labels",{})[gid]=t._read_from
            x,y=t.get_position()
            labels.append(dict(id=gid,text=val,x=x*self.w,y=(1-y)*self.h,
                               anchor=t.get_horizontalalignment(),pt=t.get_fontsize()))
        table(out/"labels.csv",labels,["id","text","x","y","anchor","pt"])
        d.extra["registered_labels"]=len(labels)
        marks=[]
        for ax,gid,kind,role,x,y,ids,obj in self.layers:
            if kind=="points":
                colors=obj.get_facecolors()
                symbol=obj._ink_symbol
                size=float(math.sqrt(obj.get_sizes()[0]))
            else:
                colors=[mpl.colors.to_rgba(obj.get_color(),obj.get_alpha())]
                symbol="line"
                size=float(obj.get_linewidth())
            omitted=getattr(obj,"_omitted",None)
            xy=ax.transData.transform(np.column_stack([x,y]))*(72/f.dpi)
            clip=rects[self.axes.index(ax)]
            for i,((xx,yy),a,b,src) in enumerate(zip(xy,x,y,ids)):
                need(np.all(np.isfinite([xx,yy])) and clip[0]-.01<=xx<=clip[2]+.01 and clip[1]-.01<=yy<=clip[3]+.01,
                     f"Clipped {role} at {a}, {b}")
                color=colors[i%len(colors)]
                direct={}
                if d.kind=="pair" and role in ("before","after"):
                    rows=src
                    if "stages" in d.s:
                        phase=str(d.s["stages"][int(role=="after")])
                        rows=[rid for rid in src if d.rows[rid-1]["stage"]==phase]
                    direct=dict(measured_rows=rows)
                marks.append(dict(layer=gid,element=i,panel=ax._panel,geometry=kind,role=role,source_rows=src,
                                  x=float(a),y=float(b),page_x=float(xx),page_y=float(self.h-yy),
                                  **direct,**({"omitted_row":omitted[i] if omitted else None} if d.kind=="sensitivity" else {}),
                                  symbol=symbol,size_pt=size,color=mpl.colors.to_hex(color),opacity=float(color[3])))
        table(out/"marks.csv",marks,None if marks else
              "layer element panel geometry role source_rows x y page_x page_y symbol size_pt color opacity".split())
        if d.kind=="matrix":
            import palette
            table(out/"cells.csv",palette.cell_table(d))
        d.extra["registered_vertices"]=len(marks)
        d.extra["height_mm"]=self.h/MM
        dpi=d.s.get("dpi",600)
        need(isinstance(dpi,int) and 300<=dpi<=1200,"Use 300–1200 dpi")
        with warnings.catch_warnings():
            warnings.filterwarnings("error",message="Glyph .* missing.*")
            f.savefig(out/"figure.pdf",metadata={"CreationDate":None,"ModDate":None})
            f.savefig(out/"figure.svg",metadata={"Date":None})
            # Match the spaces used by the vector and print backends. Browsers
            # otherwise collapse runs of spaces in editable SVG text.
            svg=out/"figure.svg"
            raw=svg.read_text("utf8")
            if 'xml:space="preserve"' not in raw:
                raw=raw.replace('<text ','<text xml:space="preserve" ')
                svg.write_text(raw,encoding="utf8",newline="\n")
            f.savefig(out/"figure.png",dpi=dpi)
            if d.s.get("tiff"):f.savefig(out/"figure.tiff",dpi=dpi,pil_kwargs={"compression":"tiff_lzw"})
        axes_text.collect(out,d,axis_goals)
        plt.close(f)
        from PIL import Image
        with Image.open(out/"figure.png") as im:
            im.thumbnail((round(self.w*2.5),round(self.h*2.5)),Image.Resampling.LANCZOS)
            im.convert("RGB").save(out/"preview.png")
            import palette
            palette.render(im,out)
