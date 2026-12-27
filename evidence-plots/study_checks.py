"""Independent checks for the three comparison panels and their printed values."""
from collections import Counter,defaultdict
import statistics,math,json
from records import need,fmt,read

def verify_deltas(d,close):
    """Independently invert Student's CDF using both unpooled variances."""
    from comparisons import contrasts
    import numpy as np
    samples={g:np.array([float(d.raw[r["row"]-1][d.s["y"]]) for r in d.rows
            if r["group"]==g and r["status"]=="used"]) for g in d.order}
    stat={z["group"]:z for z in d.stats}
    c=d.s.get("center","mean")
    total=0
    for g,v in samples.items():
        z=stat[g]
        close(len(v),z["n"],"count")
        close(sum(r["group"]==g and r["status"]!="used" for r in d.rows),z["missing"],"missing")
        close((float(np.median(v) if c=="median" else np.mean(v)) if len(v) else None),z[c],"group center")
        close(float(np.std(v,ddof=1)) if len(v)>1 else None,z["sd"],"SD")
        total+=4
    for _,a,b in contrasts(d):
        z=stat[b]
        need(z["control"]==a,"Wrong control")
        x,y=samples[b],samples[a]
        n,m=len(x),len(y)
        v,low,high=None,None,None
        if n and m:
            v=stat[b][c]-stat[a][c]
            if min(n,m)>1 and d.method=="ci95":
                va,vb=float(np.var(x,ddof=1))/n,float(np.var(y,ddof=1))/m
                if len(set(x))==1:va=0.
                if len(set(y))==1:vb=0.
                if va+vb>0:
                    from scipy.special import stdtr
                    df=(va+vb)**2/(va**2/(n-1)+vb**2/(m-1))
                    close(df,z['df'],"degrees of freedom")
                    close(math.sqrt(va+vb),z['se'],"standard error")
                    l,r=0.,16.
                    for _ in range(55):
                        u=(l+r)/2
                        if stdtr(df,u)>.975:r=u
                        else:l=u
                    h=(l+r)/2*math.sqrt(va+vb)
                    low,high=v-h,v+h
                    total+=2
        close(z["delta"],v,"Direction of difference")
        close(z["low"],low,"Lower bound")
        close(z["high"],high,"Upper bound")
        total+=3
    return total

def differences(d,eligible,val,record,close):
    from comparisons import contrasts
    from arithmetic import num
    key=d.s.get("center","mean")
    zh=d.s.get("lang")=="zh"
    source={}
    for z in d.stats:
        g=z["group"]
        ids=source[g]=eligible(g,"y")
        seq=[val(r) for r in ids]
        v=(statistics.fmean(seq) if key=="mean" else statistics.median(seq)) if seq else None
        close(len(seq),z["n"],g)
        close(v,z[key],g)
        title="均值" if key=="mean" else "中位数"
        note=f"有效 n = {len(seq)}。"
        if seq:
            note+=("Σx / n = "+num(math.fsum(seq))+" / "+str(len(seq)) if key=="mean" else "排序后中间值，偶数取中间两项均值")
            note+=" = "+num(v)+"。"
        if not zh:
            title=key
            note=f"Eligible n = {len(seq)}. "
            if seq:
                note+=("Σx / n = "+num(math.fsum(seq))+" / "+str(len(seq)) if key=="mean" else "Middle value or average of the two middle values")
                note+=" = "+num(v)+"."
        record(d.name(g)+" · "+title+" "+num(v),note,ids,group=g,center=key,n=len(ids),value=v)
    rows={z["group"]:z for z in d.stats}
    for label,a,b in contrasts(d):
        z=rows[b]
        both=sorted(source[a]+source[b])
        n,m=len(source[b]),len(source[a])
        text=d.name(b)+" − "+d.name(a)
        msg=f"{num(z[key])} − {num(rows[a][key])} = {num(z['delta'])}。"
        if not (n and m):msg="比较的一侧无有效记录，差值未定义。"
        terms=dict(control=a,group=b,control_rows=source[a],target_rows=source[b],delta=z['delta'],low=z['low'],high=z['high'])
        if z["low"] is not None:
            from records import critical95
            critical=critical95(z["df"])
            terms.update(df=z["df"],se=z["se"],critical=critical,control_sd=rows[a]["sd"],target_sd=z["sd"])
            msg+=f" Welch 双侧 95% 区间。SE = √({num(z['sd'])}²/{n} + {num(rows[a]['sd'])}²/{m}) = {num(z['se'])}，自由度 {num(z['df'])}。差值 ± {num(critical)} × SE 得 [{num(z['low'])}, {num(z['high'])}]。"
        elif d.method=="ci95":msg+=" 区间不可估计。"+z["interval_status"]
        if not zh:
            msg=f"{num(z[key])} − {num(rows[a][key])} = {num(z['delta'])}." if n and m else "Undefined difference because one side has no observations."
            if z["low"] is not None:
                msg+=f" Two-sided 95% Welch interval. SE = √({num(z['sd'])}²/{n} + {num(rows[a]['sd'])}²/{m}) = {num(z['se'])}, df = {num(z['df'])}. Difference ± {num(critical)} × SE gives [{num(z['low'])}, {num(z['high'])}]."
            elif d.method=="ci95":msg+=" Interval unavailable. "+z["interval_status"]
        record(text+" · "+num(z["delta"]),msg,both,source[b],**terms)

def omission(d,z,ids,x,y,record,close):
    """Cross-check all deletions for modest cohorts, endpoints and undefined cases for large ones."""
    from arithmetic import num
    group=z["group"]
    rows=[r for r in d.deletions if r['group']==group]
    need([r["row"] for r in rows]==ids,"Unknown or duplicated omitted row")
    valid=[r['r_without'] for r in rows if r['r_without'] is not None]
    close(min(valid,default=None),z["loo_min"],"LOO minimum")
    close(max(valid,default=None),z["loo_max"],"LOO maximum")
    close(len(ids)-len(valid),z["undefined"],"Undefined deletions")
    need([r["row"] for r in rows if r["r_without"] is not None and z["r"] and r["r_without"]*z["r"]<0]==z["reversals"],"Wrong sign reversal record")
    need((None if not z["r"] or z["undefined"] else all(u*z["r"]>0 for u in valid))==z["stable_direction"],"Stability status")
    focus=[]
    tested=0
    for i,r in enumerate(rows):
        v=r["r_without"]
        if v is not None and v in (z["loo_min"],z["loo_max"]):focus.append(ids[i])
        elif v is not None and len(ids)>500 and i%max(1,len(ids)//31):continue
        xx=x[:i]+x[i+1:]
        yy=y[:i]+y[i+1:]
        u=None
        if len(set(xx))>1 and len(set(yy))>1:
            if d.corr=="spearman":
                from scipy.stats import rankdata
                xx,yy=rankdata(xx).tolist(),rankdata(yy).tolist()
            u=statistics.correlation(xx,yy)
        close(u,v,"Deletion of row "+str(ids[i]))
        tested+=1
    note=f"逐次去掉一条完整记录，其余点重算。有效范围 [{num(z['loo_min'])}, {num(z['loo_max'])}]，另有 {z['undefined']} 次无定义，{len(z['reversals'])} 次正负反转。各按钮列出触发对应情形的原始记录。详见 leave_one_out.csv。"
    zh=d.s.get("lang")=="zh"
    if not zh:note=(f"Recompute after omitting one complete record at a time. Range [{num(z['loo_min'])}, {num(z['loo_max'])}]. "
                    f"Undefined results {z['undefined']}, sign reversals {len(z['reversals'])}. See leave_one_out.csv for each omission.")
    record(d.name(group)+(" · 留一范围" if zh else " · leave-one-out range"),note,ids,focus,group=group,loo_min=z['loo_min'],loo_max=z['loo_max'],
           omitted_at_min=z["loo_min_rows"],omitted_at_max=z["loo_max_rows"],undefined=z["undefined"],reversals=z["reversals"],
           undetermined=[r["row"] for r in rows if r["r_without"] is None],cross_checked=tested)

def needed(d):
    from comparisons import mode
    k=mode(d)
    for i,z in enumerate(d.stats):
        yield i,"n"
        if k=="threshold":
            for f in ("name","hits","pct"):yield i,f
        elif k=="influence":
            for f in ("r","loo"):yield i,f
            if d.extra.get("sign_column_pt"):yield i,"direction"
        else:
            yield i,"center"
            if not d.s.get("blocks"):yield i,"name"
            if z["control"] is not None:
                yield i,"pair"
                yield i,"delta"
                if d.method=="ci95":yield i,"CI"

def targets(d,out,calculations):
    """Rebuild every dynamic printed value. Test its category and slot, not only its text."""
    from comparisons import mode,population,contrasts
    import readback
    from studies import gname,tr,sign_label
    k=mode(d)
    ln=d.extra["study_labels"]
    need(Counter(tuple(t) for t in ln.values())==Counter(needed(d)),"Missing or repeated printed value")
    texts=readback.labels(out)
    labels={v["id"]:v for v in texts}
    rects=read(out/"alignment.json")["rects"]
    h=d.extra["height_mm"]*72/25.4
    pos=d.extra["centers_pt"]
    def m(v,sign=False):
        return ("+" if sign and v is not None and v>0 else "")+fmt(v,d.s["digits"]).replace("-","−")
    result={}
    for gid,(i,field) in ln.items():
        rec=labels[gid];z=d.stats[i];g=z['group'];n=z["n"]
        v=rec["text"]
        x,y=float(rec["x"]),h-float(rec["y"])
        name=gname(d,g)
        value={"name":name,"n":str(n) if k=="threshold" else "n = "+str(n)}.get(field)
        if k=="threshold":
            shift=0
            if field in ("hits","pct"):
                value=("–" if not n else str(z["hits"]) if field=="hits" else m(z["pct"])+"%")
                if "fraction_readout" in d.extra:
                    a=d.extra["fraction_readout"]
                    j=int(field=="pct")
                    if n and j:value=str(z["hits"])+"/"+str(n)+"  ("+value+")"
                    left,_,right,_=rects[1+j]
                    pad=a["padding"][field+str(i)]
                    raw=left+(right-left)*(z[field] or 0)/a["limits"][j]
                    need(abs(x-min(right-pad,max(left+pad,raw)))<.04,"Count or rate label detached")
                    shift=a["offset"] if n else 0
            need(abs(y-rects[0][1]-pos[i]-shift)<.04,"Unaligned category, count or percentage")
            target=i
        elif k=="influence":
            if field=="r":value="–" if z["r"] is None else m(z["r"],True)
            if field=="loo":
                value="–" if z["loo_min"] is None else "["+m(z["loo_min"],True)+", "+m(z["loo_max"],True)+"]"
                if z["undefined"]:
                    value=(value+"   " if z["loo_min"] is not None else "")+tr(d,str(z["undefined"])+" undefined",str(z["undefined"])+" 次无定义")
            if field=="direction":
                value=sign_label(d,z)
                need(abs(y-rects[1][1]-pos[i])<.04 and x<rects[1][0],"Sign in wrong row or axis")
            else:need(8<y-rects[1][1]-pos[i]<30,"Deletion readout moved to another row")
            target=2*i+(field in ("loo","direction"))
        else:
            if field in ("name","center","n"):
                if field=="center":value=m(z[d.s.get("center","mean")])
                if d.extra.get("contrast_rows"):
                    if field=="n":value=str(n)
                    need(abs(y-rects[0][1]-pos[i])<.04,"Group readout in the wrong row")
                else:need(abs(x-rects[0][0]-pos[i])<.04,"Group annotation moved to another sample")
                target=i
            else:
                all_pairs=contrasts(d)
                j=next(j for j,item in enumerate(all_pairs) if item[2]==g)
                if field=="pair":value=all_pairs[j][0] if d.s.get("blocks") else name+" − "+gname(d,z["control"])
                if field=="delta":value=m(z["delta"],True)
                near="direct_readout" in d.extra
                if field=="CI":value=("["+m(z["low"],near)+", "+m(z["high"],near)+"]" if z["low"] is not None else tr(d,"No CI","无区间"))
                if d.extra.get("contrast_rows"):
                    offset=(-5.1 if field=="CI" else 5.1 if field=="delta" and d.method=="ci95" else 0)
                    if near and field!="pair":
                        offset=10 if field=="delta" else -10
                        where=d.extra["direct_readout"]
                        pt,pad=where["anchors"][str(i)]
                        a,b=where["limits"]
                        left,_,right,_=rects[1]
                        raw=left+((z["delta"] or 0)-a)*(right-left)/(b-a)
                        need(abs(x-pt)<.04 and abs(x-min(right-pad,max(left+pad,raw)))<.04,
                             "Difference label not attached to the corresponding estimate")
                    need(abs(y-rects[1][1]-pos[i]-offset)<.04,"Difference readout in the wrong row")
                else:need(abs(x-rects[1][0]-d.extra["delta_centers_pt"][j])<.04,"Difference annotation moved")
                target=len(d.order)+j
        need(v==value,f"Incorrect printed value for {name} {field}: {v!r}, expected {value!r}")
        observed=sorted(r["row"] for r in population(d,g))
        if k=="contrast" and field in ("pair","delta","CI"):
            observed=sorted(observed+[r["row"] for r in d.groups[z["control"]]])
        need(sorted(calculations[target]["source_rows"])==observed,"Readout refers to the wrong sample")
        result[gid]=target
    return result

def check_spacing(marks):
    """In page coordinates bound distances between printed sample edges.

    A small grid avoids comparing all pairs. Independent of the ordering
    and of the candidate offsets used during placement.
    """
    samples=[r for r in marks if r["role"]=="sample"]
    if not samples:return
    tile=max(float(r["size_pt"]) for r in samples)+.25
    cells=defaultdict(list)
    for r in samples:
        x,y=float(r["page_x"]),float(r["page_y"])
        i,j=math.floor(x/tile),math.floor(y/tile)
        side,rad=(float(r["size_pt"])/2,0.) if r["symbol"]=="s" else (0.,float(r["size_pt"])/2)
        for a in range(i-1,i+2):
            for b in range(j-1,j+2):
                for x0,y0,s0,r0 in cells.get((a,b),()):
                    dx=max(0.,abs(x-x0)-side-s0)
                    dy=max(0.,abs(y-y0)-side-s0)
                    need(math.hypot(dx,dy)>=rad+r0+.115,
                         "Printed samples touch. Increase available space or split by group.")
        cells[i,j].append((x,y,side,rad))

def ledger(d,marks,out,close):
    """Account for every sample, summary, reference, category position and omission."""
    from studies import scatter_style,COOL,WARM,SEA,GREY,INK,gname,HUES,SHAPES
    from comparisons import mode,contrasts,population
    import readback
    k=mode(d)
    need(k==d.extra["study"],"Wrong panel type")
    row_layout=k=="contrast" and d.extra.get("contrast_rows",False)
    targets(d,out,read(out/"calculations.json"))
    count=Counter()
    expected=Counter()
    seen=[]
    pos=d.extra["centers_pt"]
    st=d.stats
    by={z["group"]:i for i,z in enumerate(st)}
    groups={g:sorted(r["row"] for r in population(d,g)) for g in by}
    guides=d.extra.get("guides",[])
    words=readback.labels(out)
    for m in guides:
        need(any(v["text"]==m["label"] and abs(float(v["x"])-m["label_x"])<.04 and
             abs(float(v["y"])-m["page_y"])<.04 for v in words),"Legend or scale key label switched")
    def counter(i,role,n=1):expected[i,role]+=n
    if k=="threshold":
        counter(-1,"cut",2)
        for i,z in enumerate(st):
            if z["n"]:
                counter(i,"percent",3 if z["pct"] else 1)
                counter(i,"event count",3 if z["hits"] else 1)
    if k=="influence":
        coords=defaultdict(list)
        for r in d.rows:
            if r["status"]=="used":coords[r["x"],r["y"]].append(r["row"])
        profiles=set()
        for xy,ids in coords.items():
            if len(ids)>1:counter(-3,xy)
            pieces=Counter(d.rows[i-1]["group"] for i in ids)
            if len(pieces)>1:profiles.add(tuple(pieces[g] for g in d.order))
        scale=[m for m in guides if m.get("scale")=="multiplicity"]
        need(all(m["symbol"]=="o" and abs(d.extra["height_mm"]*72/25.4-m["page_y"]-9)<.04 for m in scale),"Count scale placement")
        max_n=max(map(len,coords.values()))
        swatches=defaultdict(list)
        for m in scale:swatches[m["label"]].append(m)
        if max_n>1:
            end="8+" if max_n>8 else str(max_n)
            need("1" in swatches and end in swatches,"Missing area scale endpoints")
        else:need(not scale,"Unexpected count scale")
        for label,disks in swatches.items():
            number=int(label.rstrip("+"))
            need(1<=number<=min(max_n,8) and len(disks)==(1 if number==1 else 2),"Wrong count swatch")
            close(disks[0]["size_pt"],d.extra["scatter_base"]*math.sqrt(number),"Count key")
            if number>1:
                need(disks[1]["color"]=="#ffffff" and disks[1]["page_x"]==disks[0]["page_x"],"Repeated position key")
                close(disks[1]["size_pt"],min(1.7,.31*disks[0]["size_pt"]),"Centre on count key")
        key=[m for m in guides if abs(m["page_y"]-10)<.05]
        need(bool(profiles)==bool(key),"Shared positions missing or spuriously indicated")
        if profiles:
            need(key[0]["symbol"]=="D" and key[0]["color"]=="#263139","Shared coordinate key")
            if len(key)>1:
                need(len(profiles)==1,"The shared positions have different compositions")
                requested=[(SHAPES[i],HUES[i].lower(),"× "+str(v)) for i,v in enumerate(next(iter(profiles))) if v]
                need([(m["symbol"],m["color"],m["label"]) for m in key[1:]]==requested,"Shared point composition")
        rings=set(d.extra.get("circled",[]))
        if rings:
            need(rings=={r for z in st for r in z["reversals"]},"Wrong omission highlighted")
            for (x,y),ids in coords.items():
                if rings.intersection(ids):counter(-2,tuple(sorted(rings.intersection(ids))),33)
        for i,z in enumerate(st):
            if z["r"] is not None:counter(i,"coefficient")
            if z["loo_min"] is not None:
                bounds={z["loo_min"],z["loo_max"]}
                if len(bounds)==2:counter(i,"range",2)
                for v in bounds:counter(i,("range end",v),2)
            g=z["group"]
            name=gname(d,g)
            if g=="Pooled" and "group" in d.s:
                need(any(v["text"]==name for v in words),"Missing pooled legend")
                continue
            glyph,col=SHAPES[d.order.index(g)],HUES[d.order.index(g)]
            need(any(m["symbol"]==glyph and m["color"]==col.lower() and m["label"]==name and
                 10<d.extra["height_mm"]*72/25.4-m["page_y"]-read(out/"alignment.json")["rects"][1][1]-pos[i]<20
                 for m in guides),"Scatter group legend disagrees with the data")
    if k=="contrast":
        runs=d.extra.get("direct_readout",{}).get("zero_parts")
        if runs:
            zeroes=[float(m["y"]) for m in marks if m["role"]=="zero"]
            need(zeroes==[v for r in runs for v in r] and all(any(a<=y-4 and b>=y+4 for a,b in runs)
                 for y in d.extra["delta_centers_pt"]),"Reference missing at an estimate")
        counter(-1,"zero",2*len(runs) if runs else 2)
        deltas={g:j for j,(_,a,g) in enumerate(contrasts(d))}
        for i,z in enumerate(st):
            if z["n"]:counter(i,"center",1 if row_layout else 2)
            if z["delta"] is not None:counter(i,"difference")
            if z["low"] is not None:
                counter(i,"confidence",2)
                for v in (z["low"],z["high"]):counter(i,("cap",v),2)
    for m in marks:
        ids=json.loads(m["source_rows"])
        ids=[ids] if type(ids)==int else ids
        need(len(set(ids))==len(ids) and all(type(i)==int and 1<=i<=len(d.rows) and d.rows[i-1]["status"]=="used" for i in ids),"Invalid or excluded record")
        role,tag=m["role"],m["panel"]
        x,y=float(m["x"]),float(m["y"])
        # The default contrast layout uses y for the response. Swap only for horizontal rows.
        if row_layout:x,y=y,x
        def style(color,symbol):
            need(m["color"]==color.lower() and m["symbol"]==symbol,"Wrong colour or glyph for "+role)
        first=m["element"]=="0"
        if role in ("cut","zero"):
            need(not ids and (k,role,tag) in (("threshold","cut","a"),("contrast","zero","b")),"Bad reference line")
            close(x if role=="cut" else y,d.s["cutoff"]["value"] if role=="cut" else 0,"Reference")
            count[-1,role]+=1
            continue
        need(ids,"Mark lacks source records")
        if role=="sign reversal":
            need(k=="influence" and tag=="a" and rings.issuperset(ids),"Incorrect location of sensitive observation")
            style(INK,"line")
            i=d.rows[ids[0]-1]
            need(set(ids)==rings.intersection(coords[i['x'],i['y']]),"Reversal rows refer to wrong coordinate")
            count[-2,tuple(sorted(ids))]+=1
            continue
        if role in ("scatter","coincident"):
            need(k=="influence" and tag=="a" and coords[x,y]==ids,"Coincident data lost")
            scope={d.rows[a-1]["group"] for a in ids}
            col,sym,diam=scatter_style(d,next(iter(scope)) if len(scope)==1 else None,len(ids),d.extra["scatter_base"])
            if role=="coincident":
                need(len(ids)>1,"Spurious repeated pair")
                style("#ffffff","o")
                close(min(1.7,diam*.31),float(m["size_pt"]),"Repeat cue size")
                count[-3,(x,y)]+=1
                continue
            style(col,sym)
            close(diam,float(m["size_pt"]),"Duplicate marker area")
            seen.extend(ids)
            continue
        if role=="sample":
            need(k in ("threshold","contrast") and tag=="a" and len(ids)==1,"Raw sample coverage")
            r=d.rows[ids[0]-1]
            i=by[r["group"]]
            reach=d.extra["slot_width"] if k=="contrast" and not row_layout else d.extra["rows_pt"][i]
            need(abs((x if k=="contrast" else y)-pos[i])+d.extra["diameter"]/2<=reach/2+.01,"Raw value in wrong group")
            if k=="threshold":
                close(x,float(r["measurement"]),"Measured coordinate")
                style(SEA if r["y"] else GREY,"s" if r["y"] else "o")
            else:
                close(y,r["y"],"Measured coordinate")
                style(COOL if row_layout or st[i]["control"] is None else WARM,"o")
                if row_layout:
                    need(x-d.extra["diameter"]/2>d.extra["center_points"][i]+3.2,"Sample too close to the summary marker")
            close(float(m["size_pt"]),d.extra['diameter']*(.87 if k=="threshold" and r["y"] else 1),"Sample size")
            seen.extend(ids)
            continue
        if k=="threshold":
            i=by[d.rows[ids[0]-1]["group"]]
            z=st[i]
            need(role in ("event count","percent") and tag==("b" if role=="event count" else "c"),"Count or rate panel changed")
            field="hits" if role=="event count" else "pct"
            top=max(v[field] for v in st if v["n"])==z[field]
            need(sorted(ids)==groups[z["group"]],"Wrong denominator")
            line=m["geometry"]=="line"
            style(WARM if top else COOL,"line" if line else "D" if top else "o")
            close(x,0 if first and line else z[field],role)
            close(y,pos[i],"Threshold row")
        elif k=="contrast":
            if role=="center":
                i=by[d.rows[ids[0]-1]["group"]]
                span=d.extra["rows_pt"][i] if row_layout else d.extra["slot_width"]
                need(tag=="a" and sorted(ids)==groups[st[i]["group"]] and abs(x-pos[i])<=span/2+.001,"Center group mismatch")
                if row_layout:
                    style(SEA,"D")
                    close(x,d.extra["center_points"][i],"Row center marker")
                else:close(x,d.extra["center_lines"][i][0 if first else 1],"Center indicator")
                close(y,st[i][d.s.get("center","mean")],"Center value")
            else:
                need(tag=="b" and role in ("cap","confidence","difference"),"Difference panel changed")
                names={d.rows[j-1]["group"] for j in ids}
                z=next(z for z in st if z["control"] in names and z["group"] in names)
                i=by[z["group"]]
                need(sorted(ids)==sorted(groups[z["group"]]+groups[z["control"]]),"Wrong contrast records")
                bx=d.extra["delta_centers_pt"][deltas[z["group"]]]
                if row_layout:close(bx,pos[i],"Contrast lost alignment with its group")
                if role=="cap":
                    close(x,bx-3 if first else bx+3,"Interval cap position")
                    role=("cap",y)
                else:
                    close(x,bx,"Difference group")
                    close(y,z["delta"] if role=="difference" else z["low" if first else "high"],"Difference value")
                    if role=="difference":style(WARM,"D")
        else:
            need(tag=="b" and role in ("range","range end","coefficient"),"Deletion panel changed")
            i=min(range(len(pos)),key=lambda j:abs(pos[j]-y))
            z=st[i]
            need(sorted(ids)==groups[z["group"]],"Wrong deletion group")
            if role=="range end":
                close(y,pos[i]+(-5.25 if first else -.75),"Range endpoint position")
                role=("range end",x)
            else:
                close(y,pos[i]+(2.35 if role=="coefficient" else -3),"Correlation row")
                close(x,z["r"] if role=="coefficient" else z["loo_min" if first else "loo_max"],"Coefficient")
        count[i,role]+=1
    need(count==expected,"Missing or repeated aggregate, interval or reference")
    if k in ("threshold","contrast"):check_spacing(marks)
    need(sorted(seen)==[r["row"] for r in d.rows if r["status"]=="used"],"Lost or reused observations")
    return len(marks)
