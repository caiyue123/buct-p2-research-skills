"""A paired scatter and count display. The scatter never shifts observations.
Every non-empty square has a number, a ledger and a path back to the input rows.
"""
from collections import Counter,defaultdict
from decimal import Decimal,ROUND_FLOOR
from bisect import bisect_right
import math,json
from records import need,fmt,short,read,table
from press import MM,Plate,axis_label,ticks,measure,MUTED,INK

SHADES=("#e1f0f2","#c0e0e3","#98cccf","#69b1ba","#408e9e","#246c82","#145269","#07344e")

def allowed(s):
    return s.get("kind")=="relation" and not any(k in s for k in ("group","left_title","right_title")) and not any(
        s.get(k) for k in ("xlog","ylog","marginals","leave_one_out","facets","summary_panel"))

def observations(d):return [r for r in d.rows if r["status"]=="used"]

def propose(d):
    """Return the reason and approximate overplotting at normal print size. Never infer design."""
    s=d.s
    if not allowed(s) or s.get("density") is False:return None
    a=observations(d)
    force=s.get("density") is True
    if len(a)<250 and not force:return None
    if not force and ("summary_panel" in s or s.get("width_mm",183)<86 or s.get("max_height_mm",170)<150):return None
    unique=[sorted({r[k] for r in a}) for k in ("x","y")]
    if not a or min(map(len,unique))<2:
        need(not force,"density requires at least two different x and y values; use a strip plot for a constant axis")
        return None
    coords=Counter((r["x"],r["y"]) for r in a)
    # A screening grid, independent of the coarser bins used for actual counts.
    w=s.get("width_mm",183)*MM
    scale=[max(60,w-52)/2.6,min(215,(w-52)*.77)/2.6]
    def screen(k,v):
        lo,hi=unique[k][0],unique[k][-1]
        return int((v-lo)/(hi-lo)*scale[k])
    distinct=len({(screen(0,x),screen(1,y)) for x,y in coords})
    crowded=1-distinct/len(a)
    if not force and not (len(unique[0])<=16 or crowded>=.17):return None
    return dict(n=len(a),positions=len(coords),max_multiplicity=max(coords.values()),cells_shared_fraction=round(crowded,5),
                unique_x=len(unique[0]),mode="explicit" if force else "automatic")

def edges(values,maxbins):
    """Short decimal boundaries. Keep margins for the original dots, never truncate a tail."""
    lo,hi=Decimal(str(min(values))),Decimal(str(max(values)))
    span=hi-lo
    for k in range(span.adjusted()-2,span.adjusted()+3):
        for factor in ('1','2','2.5','4','5','8'):
            step=Decimal(factor)*(Decimal(10)**k)
            lower=((lo-span*Decimal(".02"))/step).to_integral_value(rounding=ROUND_FLOOR)*step
            upper=-(((-hi-span*Decimal(".02"))/step).to_integral_value(rounding=ROUND_FLOOR))*step
            n=int((upper-lower)/step)
            if 2<=n<=maxbins:
                x=[float(lower+i*step) for i in range(n+1)]
                need(len(set(x))==len(x) and all(float(short(t))==t for t in x),
                     "Change units or offset before density binning: printed boundaries would be ambiguous")
                return x
    raise ValueError("Set density:false for an unbinned display")

def counts(d,grid,independent=False):
    xs,ys,exact=grid["x"],grid["y"],grid["levels"]
    nx,ny=len(xs)-(not exact),len(ys)-1
    buckets=defaultdict(list)
    def binid(v,limits):
        if independent:
            return next(i for i,(l,h) in enumerate(zip(limits,limits[1:]))
                        if l<=v<h or (i==len(limits)-2 and v==h))
        return min(len(limits)-2,bisect_right(limits,v)-1)
    for r in observations(d):
        x,y=r["x"],r["y"]
        need(xs[0]<=x<=xs[-1] and ys[0]<=y<=ys[-1],"Table extends beyond count grid")
        i=xs.index(x) if exact else binid(x,xs)
        j=binid(y,ys)
        buckets[i,j].append(r["row"])
    rows=[]
    for i in range(nx):
        for j in range(ny):
            ids=buckets[i,j]
            rows.append(dict(column=i+1,band=j+1,x_low=xs[i],x_high=xs[i if exact else i+1],
                x_rule="exact" if exact else "[]" if i==nx-1 else "[)",y_low=ys[j],y_high=ys[j+1],
                y_rule="[]" if j==ny-1 else "[)",n=len(ids),source_rows=ids))
    return rows

def shade(n,peak):
    ix=round((len(SHADES)-1)*math.sqrt(n/peak))
    return SHADES[ix],"#ffffff" if ix>=5 else "#07171c"

def key_steps(peak):
    """Include only shades attainable by a positive integer count."""
    return list(dict.fromkeys(shade(n,peak)[0] for n in range(1,peak+1)))

def count_key(p,right,y,peak,zh):
    from matplotlib.patches import Rectangle
    if peak==1:
        p.text(right,y,"空白为 0   ·   最大值为 1" if zh else "Blank = 0   ·   maximum = 1",6.3,ha="right",color=MUTED)
        return
    colors=key_steps(peak)
    x=right-measure(str(peak),6.3)-5
    size=min(7,40/len(colors))
    p.text(right,y,str(peak),6.3,ha="right",color=MUTED)
    x-=size*len(colors)
    p.text(x-4,y,"空白为 0      1" if zh else "Blank = 0      1",6.3,ha="right",color=MUTED)
    slots=[]
    for j,c in enumerate(colors):
        a=x+j*size
        width=size+(.035 if j+1<len(colors) else 0)
        rect=Rectangle((a/p.w,(y-2.45)/p.h),width/p.w,4.9/p.h,
                       transform=p.fig.transFigure,linewidth=0,facecolor=c)
        rect.set_gid("count-key-"+str(j))
        p.fig.add_artist(rect)
        slots.append(dict(gid=rect.get_gid(),fill=c,box=[a,p.h-y-2.45,a+width,p.h-y+2.45]))
    p.d.extra["swatches"]=slots

def address(s,row,column_only=False):
    def span(axis):
        rule=row[axis+"_rule"]
        a,b=short(row[axis+"_low"]),short(row[axis+"_high"])
        return a if rule=="exact" else "["+a+", "+b+rule[-1]
    def measurement(axis):
        label=s.get(axis+"label",s[axis])
        unit=s.get("x_unit" if axis=="x" else "unit")
        suffix=(" "+unit) if unit and unit not in ("unit not reported","单位未注明","unreported","unknown","unspecified") else ""
        return label+" "+span(axis)+suffix
    if column_only:return measurement("x")
    return measurement("x")+" · "+measurement("y")

def describe(d,row,column_only=False):
    return address(d.s,row,column_only)+("" if column_only else " · n = "+str(row["n"]))

def maxima(tiles):
    """Keep every tie and its own column denominator, irrespective of layout."""
    peak=max(r["n"] for r in tiles)
    totals=Counter()
    for r in tiles:totals[r["column"]]+=r["n"]
    return [dict({k:v for k,v in r.items() if k!="source_rows"},column_n=totals[r["column"]])
            for r in tiles if r["n"]==peak]

def location(s,g):
    zh=s.get("lang")=="zh"
    winners=g["peak_cells"]
    if len(winners)>1:
        return (f"此分箱中有 {len(winners)} 格并列最多，每格 {g['peak']} 条" if zh else
                f"{len(winners)} cells tie for the largest count on this grid ({g['peak']} each)")
    row=winners[0]
    place=address(s,row)
    return (f"此分箱中计数最多的格为 {place}，占该列 {row['column_n']} 条中的 {row['n']} 条" if zh else
            f"The largest count on this grid occurs at {place} ({row['n']} of {row['column_n']} pairs in that column)")

def draw(d,out,proposal):
    s=d.s
    zh=s.get("lang")=="zh"
    t=lambda en,cn:cn if zh else en
    w=d.width
    wide=w>=160*MM
    need(w>=84*MM,"Use at least 84 mm for two aligned views, or density:false")
    a=observations(d)
    x,y=([r[k] for r in a] for k in ("x","y"))
    ux=sorted(set(x))
    xl,yl=axis_label(d,"x"),axis_label(d)
    pad=38
    span=(w-2*pad-23)/2 if wide else w-pad-10
    # Fit the actual typeset numbers. If necessary, recompute a coarser grid.
    # This never moves scatter positions or modifies paired statistics.
    ceiling=min(185 if wide else 164,(s.get("max_height_mm",170)*MM-(76 if wide else 152))/(1 if wide else 2))
    need(ceiling>=126,"Increase max_height_mm or use density:false")
    cap=min(16,int(span/13.8))
    bands=11
    for attempt in range(5):
        exact=len(ux)<=cap and len({short(v) for v in ux})==len(ux) and all(float(short(v))==v and measure(short(v),5.8)<span/len(ux)-1 for v in ux)
        xs=ux if exact else edges(x,min(13,cap))
        ys=edges(y,bands)
        nx,ny=len(xs)-(not exact),len(ys)-1
        grid=dict(**proposal,x=xs,y=ys,levels=exact)
        tiles=counts(d,grid)
        peak=max(row["n"] for row in tiles)
        total=Counter()
        for row in tiles:total[row["column"]]+=row["n"]
        needed=max(measure(str(row["n"]),5.8,True) for row in tiles)+1.12
        total_width=max(measure(str(t),5.8,True) for t in total.values())+1
        gap=.72 if needed>13 else 1.1
        height=min(ceiling,max(132,ny*15.2,ny*(needed+gap+.04)))
        size=min(21,span/nx-gap,height/ny-gap)
        if size>=needed and span/nx>=total_width:break
        cap=min(cap,int(span/max(needed+gap+.04,total_width)))
        bands=min(bands,int(ceiling/(needed+gap+.04)))
        need(min(cap,bands)>=2,"Counts too wide. Widen, split or set density:false")
    else:raise ValueError("Count does not fit. Widen, split or set density:false")
    grid["fit_passes"]=attempt+1
    grid.update(peak=peak,peak_cells=maxima(tiles),nonempty=sum(r["n"]>0 for r in tiles),palette=SHADES,
                scale="Blank for zero, otherwise shade index round(7 * sqrt(n / peak)) from light to dark")
    y0=33
    y1=y0 if wide else y0+height+76
    need(y1+height+43<=s.get("max_height_mm",170)*MM,"Increase max_height_mm or use density:false")
    xb=pad+span+14+pad if wide else pad
    p=Plate(d,y1+height+43)
    p.orientation="row" if wide else "column"
    ax=p.axis(pad,y1,span,height,"a")
    b=p.axis(xb,y0,span,height,"b")
    ax._numeric="xy"
    b._numeric="y" if exact else "xy"
    if exact:
        dx=(xs[-1]-xs[0])*.045
        ax.set_xlim(xs[0]-dx,xs[-1]+dx)
        b.set_xlim(0,nx)
        b.set_xticks([i+.5 for i in range(nx)],labels=[short(v) for v in xs])
        b.tick_params(axis='x',labelsize=5.8,length=2)
        ticks(ax,"x",6)
    else:
        for aa in (ax,b):
            aa.set_xlim(xs[0],xs[-1])
            labels=xs[::2] if nx>7 else xs
            aa.set_xticks(labels,labels=[short(v) for v in labels])
    lbl=xl+t("   (equal spacing)","（等距排列）") if exact else xl
    if exact and measure(lbl,7)>span+12:lbl=xl+t("   (levels)","（各水平）")
    ax.set_xlabel(xl);b.set_xlabel(lbl)
    for aa in [ax,b]:
        aa.set_ylim(ys[0],ys[-1])
        aa.set_yticks(ys,labels=[short(v) for v in ys])
        aa.set_ylabel(yl)
        aa.set_axisbelow(True)
        aa.grid(axis="y",linewidth=.3,color="#d0dee3",zorder=-1)
    ax.tick_params(axis="y",labelsize=6)
    b.tick_params(axis="y",labelsize=6)
    p.dots(ax,x,y,[r["row"] for r in a],"observations",2.35 if len(a)>500 else 2.9,"#12688a",alpha=.56,edgecolors="white",linewidths=.20)
    k="Pearson r" if d.corr=="pearson" else "Spearman ρ"
    coeff=k+" = "+fmt(d.stats[0]["r"],s["digits"]).replace("-","−")
    heading=t("Observed pairs","原始观测")
    p.heading(5,y1+height+33,"a",heading)
    p.text(pad+span,y1+height+33,"n = "+str(len(a))+"     "+coeff,6.5,ha="right")
    grid["coefficient_id"]="readout-"+str(len(p.fig.texts))
    summary=t(str(grid["positions"])+" distinct positions   ·   up to "+str(grid["max_multiplicity"])+" per position",
              str(grid["positions"])+" 个不同坐标   ·   同坐标最多 "+str(grid["max_multiplicity"])+" 条")
    if grid["max_multiplicity"]==1:summary=t("No exact coordinate repeats","没有完全重合的坐标")
    p.text(pad,y1+height+16,summary,6.3,color=MUTED)
    label=t("Counts by level" if exact else "Counts by bin","各水平计数" if exact else "二维分箱计数")
    p.heading(xb-pad+5,y0+height+33,"b",label)
    count_key(p,xb+span,y0+height+33,peak,zh)
    p.text(xb-5,y0+height+13,"n",6,True,ha="right")
    grid["column_ids"]=[]
    for i in range(nx):
        v=str(total[i+1])
        need(measure(v,5.8,True)<span/nx-.45,"Column count too long, widen or use density:false")
        p.text(xb+span*(i+.5)/nx,y0+height+13,v,5.8,True,ha="center")
        grid["column_ids"].append("readout-"+str(len(p.fig.texts)))
    d.extra["occupancy"]=grid
    grid["size_pt"]=size
    grid["readouts"]={}
    for i,r in enumerate(tiles):
        n=r["n"]
        if not n:continue
        c,j=r["column"]-1,r["band"]-1
        xx=c+.5 if exact else (r["x_low"]+r["x_high"])/2
        yy=(r["y_low"]+r["y_high"])/2
        col,ink=shade(n,peak)
        p.dots(b,[xx],[yy],[r["source_rows"]],"occupancy",size,col,"s")
        p.text(xb+span*(c+.5)/nx,y0+height*(j+.5)/ny,n,5.8,True,ha="center",color=ink)
        grid["readouts"]["readout-"+str(len(p.fig.texts))]=i
    table(out/"occupancy.csv",tiles)
    return p

def reductions(d,grid,calculations):
    """Link totals, cells and individual source points with explicit inclusion rules."""
    zh=d.s.get("lang")=="zh"
    by_column=defaultdict(list)
    for r in counts(d,grid,True):by_column[r["column"]].append(r)
    columns=[]
    for col,rows in by_column.items():
        source=sorted(i for r in rows for i in r["source_rows"])
        terms=[str(r["n"]) for r in rows if r["n"]]
        equation=" + ".join(terms or ["0"])+" = "+str(len(source))
        label=describe(d,rows[0],True)
        rule=("同一列中各区间的完整观测数相加，" if zh else "Add complete observations across the vertical bins. ")+equation
        calculations.append(dict(name=label+" · n = "+str(len(source)),rule=rule,source_rows=source,focus=None,
                                 terms=dict(x_column=col,n=len(source),counts=[r["n"] for r in rows])))
        columns.extend(source)
        for r in rows:
            if not r["n"]:continue
            ids=r["source_rows"]
            label=describe(d,r)
            rule=label+("。仅计入同时满足两轴边界条件的完整观测。方括号含边界，圆括号不含边界。" if zh else
                        ". Count complete pairs satisfying both axis conditions. A square bracket includes the bound. A parenthesis excludes it.")
            rule+=(f" 该列共 {len(source)} 条，此格 {len(ids)} 条。" if zh else f" Cell count {len(ids)} of {len(source)} pairs in this column.")
            calculations.append(dict(name=label,rule=rule,source_rows=ids,focus=None,
                terms=dict(cell_column=col,column_n=len(source),band=r["band"],n=len(ids),x=[r["x_low"],r["x_high"],r["x_rule"]],y=[r["y_low"],r["y_high"],r["y_rule"]])))
    need(sorted(columns)==sorted(r["row"] for r in observations(d)),"Column totals do not partition the paired sample")

def caption(d):
    s=d.s
    grid=d.extra["occupancy"]
    x,y=grid["x"],grid["y"]
    xstep=short(x[1]-x[0])
    ystep=short(y[1]-y[0])
    xname,yname=axis_label(d,"x"),axis_label(d)
    heading=s.get("title",yname+" × "+xname)
    method="Pearson r" if d.corr=="pearson" else "Spearman ρ"
    r=d.stats[0]["r"]
    txt=fmt(r,s["digits"]).replace("-","−")
    missing=len(d.rows)-grid["n"]
    n=grid["n"]
    pos=grid["positions"]
    peak=grid["peak"]
    if s.get("lang")=="zh":
        xrule="横轴按原始水平等距列出，列距不表示数值距离" if grid["levels"] else "横向箱宽为 "+xstep
        body=(f"a，{n} 对有效观测按原坐标绘制，横轴为{xname}，纵轴为{yname}。{pos} 个不同坐标，未平移或删除重合点。"
              f"按原始观测计算 {method} = {txt}。b，同一批记录的计数，{xrule}，纵向箱宽为 {ystep}。"
              f"格内数字为条数，空白为零。底色按计数平方根分级，深色表示计数较多，最大为 {peak}。顶部 n 为各列合计。分箱左闭右开，最末箱含右端。"
              f"未纳入 {missing} 条。分箱仅用于显示，不改变相关系数。")
        if r is None:body+="常量或有效记录不足时相关系数无定义。"
    else:
        xrule="equally spaced columns denote distinct x levels" if grid["levels"] else "x bins have width "+xstep
        body=(f"a, {n} complete pairs on the original {xname} and {yname} scales occupy {pos} positions. Overlapping observations are retained. "
              f"{method} = {txt} uses the original pairs. b, Counts of the same pairs. Here {xrule}. The y bin width is {ystep}. "
              f"Cell labels give counts. Shading follows the square root of the count, with the darkest shade at {peak}. Blank cells indicate zero. The top row gives column totals. "
              f"Bins include their lower edge and only the last includes its upper edge. Excluded records, {missing}.")
        if r is None:body+=" A dash indicates an undefined correlation."
    zh=s.get("lang")=="zh"
    point="。" if zh else "."
    from legends import observed_ranges
    pieces=[body,observed_ranges(d),location(s,grid)+point]+[str(s[k]).strip().rstrip("。.")+point for k in ("design","limit") if s.get(k)]
    pieces.append(("数据来自 " if zh else "Source — ")+s.get("source",s["input"]).rstrip("。.")+point)
    return "**"+heading.rstrip("。.")+point+"** "+("" if zh else " ").join(pieces)+"\n"

def verify(d,folder,marks,close):
    from proof import verify_table
    from readback import labels
    g=d.extra["occupancy"]
    rows=counts(d,g,True)
    verify_table(folder/"occupancy.csv",rows)
    direct={r["row"]:r for r in observations(d)}
    need(g["n"]==len(direct)==sum(r["n"] for r in rows),"Count grid and scatter have different populations")
    peak=max(r["n"] for r in rows)
    need(maxima(rows)==g["peak_cells"],"Peak cells or column denominators disagree with source pairs")
    need(peak==g["peak"] and g["positions"]==len(set((r["x"],r["y"]) for r in direct.values())),"Incorrect density legend")
    need((peak>1)==bool(d.extra.get("swatches")),"Count key missing or unexpected")
    need(g["max_multiplicity"]==max(Counter((r["x"],r["y"]) for r in direct.values()).values()),"Coincident count mismatch")
    found=[]
    cells={tuple(r["source_rows"]):r for r in rows if r["n"]}
    where={}
    counts_seen=Counter()
    for m in marks:
        ids=json.loads(m["source_rows"])
        if m["role"]=="observations":
            need(m["panel"]=="a" and type(ids) is int and ids in direct and m["symbol"]=="o","Invalid raw observation")
            found.append(ids)
            for key in ("x","y"):close(float(m[key]),direct[ids][key],"Raw "+key)
        else:
            need(m["panel"]=="b" and m["role"]=="occupancy" and m["symbol"]=="s","Invalid count mark")
            key=tuple(ids)
            need(key in cells and key not in where,"Repeated, absent or mixed count cell")
            r=cells[key]
            where[key]=m
            need(m["color"].lower()==shade(r["n"],peak)[0],"Count fill differs from legend")
            close(float(m["size_pt"]),g["size_pt"],"Square width")
            close(float(m["x"]),r["column"]-.5 if g["levels"] else (r["x_low"]+r["x_high"])/2,"Count column")
            close(float(m["y"]),(r["y_low"]+r["y_high"])/2,"Count band")
            counts_seen[r["column"]]+=r["n"]
    need(sorted(found)==sorted(direct) and set(where)==set(cells),"Missing or repeated records")
    words=labels(folder)
    byid={v["id"]:v for v in words}
    need(set(g["readouts"].values())=={i for i,r in enumerate(rows) if r["n"]},"Incomplete count annotations")
    for gid,i in g["readouts"].items():
        word=byid[gid];r=rows[i];m=where[tuple(r["source_rows"])]
        need(str(r["n"])==word["text"] and all(abs(float(word[dim])-float(m["page_"+dim]))<.025 for dim in ("x","y")),
             "Count or cell position mismatch")
    rect=read(folder/"alignment.json")["rects"][1]
    nx=len(g["x"])-(not g["levels"])
    need(len(g["column_ids"])==nx,"Column labels missing")
    coeff=("Pearson r" if d.corr=="pearson" else "Spearman ρ")+" = "+fmt(d.stats[0]["r"],d.s["digits"]).replace("-","−")
    need(byid[g["coefficient_id"]]["text"]=="n = "+str(g["n"])+"     "+coeff,"Count panel association label disagrees with data")
    for i in range(nx):
        x=rect[0]+(i+.5)*(rect[2]-rect[0])/nx
        y=d.extra["height_mm"]*MM-rect[3]-13
        w=byid[g["column_ids"][i]]
        need(abs(float(w["x"])-x)<.03 and abs(float(w["y"])-y)<.03 and w["text"]==str(counts_seen[i+1]),
             "Count total lost alignment")
    return len(found)+len(cells)

def read_pdf(trace,paths,marks,grid):
    """Measure type and background inside each actual PDF square, including three digit labels."""
    from palette import linear,rgb,Y
    painted=[]
    for a in paths:
        box=a["rect"]
        if a.get("fill") is not None and max(box.width,box.height)<=grid["size_pt"]+.12 and min(box.width,box.height)>=grid["size_pt"]-.12:
            painted.append((box,a["fill"]))
    def triplet(v):
        if isinstance(v,(int,float)):return [v]*3
        return list(v)*3 if len(v)==1 else list(v)
    def matches(a,b):return len(a)==3 and all(abs(x-y)<.005 for x,y in zip(a,b))
    def center(rect,x,y):return max(abs((rect[0]+rect[2])/2-x),abs((rect[1]+rect[3])/2-y))
    ratios=[]
    gaps=[]
    for m in marks:
        if m["role"]!="occupancy":continue
        x,y=float(m["page_x"]),float(m["page_y"])
        n=len(json.loads(m["source_rows"]))
        fill,ink=shade(n,grid["peak"])
        backgrounds=[(b,triplet(c)) for b,c in painted if center(b,x,y)<.08]
        labels=[a for a in trace if a["chars"] and center(a["bbox"],x,y)<1.55]
        need(len(backgrounds)==len(labels)==1,"Count square or numeral not isolated in the PDF")
        bg,c=backgrounds[0]
        label=labels[0]
        letters="".join(chr(k[0]) for k in label["chars"]).strip()
        need(letters==str(n),"PDF count differs from its source rows")
        fg=triplet(label["color"])
        need(matches(c,rgb(fill)) and matches(fg,rgb(ink)),"Count label or fill changed colour")
        light,dark=sorted([float(linear(fg)@Y),float(linear(c)@Y)],reverse=True)
        ratios.append((light+.05)/(dark+.05))
        a,b,w,h=label["bbox"]
        gaps.append(min(a-bg.x0,b-bg.y0,bg.x1-w,bg.y1-h))
    need(len(ratios)==grid["nonempty"] and min(ratios)>=4.5,"Low contrast or missing count in PDF")
    need(min(gaps)>.03,"Count protrudes from its PDF square. Widen or use density:false")
    return dict(verified=len(ratios),minimum_contrast=round(min(ratios),2),minimum_clearance_pt=round(min(gaps),3))
