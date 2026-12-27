"""Reopen the exported geometry, test individual points/segments and sample definitions."""
from collections import Counter,defaultdict
import ink
import csv,json,math,re,statistics
from xml.etree import ElementTree as ET
from records import read,need,write,digest,safe

def close(a,b,why):
    need(a==b or (a is not None and b is not None and math.isclose(a,b,rel_tol=1e-8,abs_tol=1e-10)),why+f": {a} vs {b}")

def independently(d):
    """Separate reductions on the eligible records. Does not validate eligibility itself."""
    import numpy as np
    k=d.kind
    if k=="profile":
        import profiles
        return profiles.verify_data(d,close)
    if k=="sensitivity":
        import sensitivity
        return sensitivity.independent(d,close)
    if k=="contrast":
        from study_checks import verify_deltas
        return verify_deltas(d,close)
    tests=0
    for z in d.stats:
        if k in ("dist","mean","rate","relation"):
            rows=[r for r in d.rows if r["status"]=="used" and (r["group"]==z["group"] or (k=="relation" and z["group"]=="Pooled"))]
            yy=[r["y"] for r in rows]
            close(len(yy),z["n"],"n")
            tests+=1
            if not yy:continue
            if k=="dist":
                q=statistics.quantiles(yy,n=4,method="inclusive") if len(yy)>1 else yy*3
                for field,v in zip(["q1","median","q3"],q):close(z[field],v,field)
                close(z["frequency"],max(Counter(yy).values()),"frequency")
                freqs=Counter(yy)
                peak=max(freqs.values())
                modes=sorted(k for k,n in freqs.items() if n==peak and n>1)
                need(z["modes"]==modes,"Tied modes differ from observations")
                tests+=5
            if k=="rate":
                close(100*statistics.mean(yy),z["pct"],"percent")
                tests+=1
            if k=="relation" and z["r"] is not None:
                x=[r["x"] for r in rows]
                if d.corr=="spearman":
                    from scipy.stats import spearmanr
                    v=spearmanr(x,yy)[0]
                else:v=statistics.correlation(x,yy)
                close(z["r"],v,"correlation")
                tests+=1
            if k=="relation" and d.s.get("marginals"):
                for key in ("x","y"):
                    values=[r[key] for r in rows]
                    q=statistics.quantiles(values,n=4,method="inclusive") if len(rows)>1 else values*3
                    for name,v in zip(("q1","median","q3"),q):close(z[key+"_"+name],v,"profile "+name)
                    tests+=3
        if k=="pair":
            if "before" in d.s:yy=[r["y"]-r["before"] for r in d.rows if r["status"]=="used"]
            else:
                t=defaultdict(lambda:defaultdict(list))
                for r in d.rows:
                    if r["status"]=="used":t[r["subject"]][r["stage"]].append(r["y"])
                a,b=map(str,d.s["stages"])
                yy=[float(np.mean(v[b])-np.mean(v[a])) for v in t.values()]
            close(z["n"],len(yy),"complete pairs")
            tests+=1
        if k in ("mean","pair"):
            m=float(np.mean(yy))
            close(z["mean"],m,"mean")
            tests+=1
            if len(yy)>1 and d.method!="none":
                h=float(np.std(yy,ddof=1))
                if d.method!="sd":h/=math.sqrt(len(yy))
                if d.method=="ci95":
                    from scipy.special import stdtr
                    # Independent inversion by bisection of the Student t CDF.
                    left,right=0.,16.
                    for _ in range(48):
                        mid=(left+right)/2
                        if stdtr(len(yy)-1,mid)<.975:left=mid
                        else:right=mid
                    h*=(left+right)/2
                close(z["low"],m-h,"lower")
                close(z["high"],m+h,"upper")
                tests+=2
        if k=="hist":
            num=sum(z["left"]<=r["y"]<z["right"] or r["y"]==z["right"]==d.edges[-1] for r in d.groups[z["group"]])
            close(num,z["count"],"bin")
            tests+=1
        if k=="forest":
            src=d.raw[d.groups[z["group"]][0]["row"]-1]
            for name in ("estimate","low","high","outer_low","outer_high"):
                if name in z:
                    close(float(src[d.s["y" if name=="estimate" else name]]),z[name],name)
                    tests+=1
        if k=="matrix":
            i,j=[d.s["features"].index(z[c]) for c in ("feature","other")]
            pairs=[(r["vector"][i],r["vector"][j]) for r in d.rows if None not in (r["vector"][i],r["vector"][j])]
            need(z["n"]==len(pairs),"Pairwise count")
            val=None
            if pairs:
                x,y=zip(*pairs)
                if len(set(x))>1 and len(set(y))>1:
                    if d.corr=="spearman":
                        from scipy.stats import spearmanr
                        val=spearmanr(x,y)[0]
                    else:val=statistics.correlation(x,y)
            close(val,z["r"],"Pairwise coefficient")
            tests+=2
        if k=="trend":
            close(sum(r["status"]=="used" for r in d.rows),sum(r["y"] is not None for r in d.stats),"times")
            tests+=1
            break
    return tests

def svg(out,marks,extra):
    root=ET.parse(out/"figure.svg").getroot()
    nodes={x.get("id"):x for x in root.iter() if x.get("id")}
    need(len(root.findall(".//{*}text")),"SVG text not editable")
    need(not any("transform" in el.attrib for el in root.iter() if any(n.get("id","").startswith("evidence-") for n in el)),"Unexpected transform")
    import axes_text
    na=axes_text.svg(out,nodes,extra) if "axis_text" in extra else 0
    layers=defaultdict(list)
    for m in marks:layers[m["layer"]].append(m)
    need({k for k in nodes if k.startswith("evidence-")}==set(layers),"Unexpected SVG data layer(s)")
    if extra.get("registered_labels"):
        import readback
        readback.svg_text(out,nodes,extra["registered_labels"])
    if extra.get("reference_line"):
        import reference
        reference.svg(out,extra)
    worst=0
    shapes=set()
    tested=defaultdict(list)
    for m in extra.get("guides",[]):tested[m["layer"]].append(m)
    need({k for k in nodes if k.startswith("guide-")}==set(tested),"Measurement key changed")
    for gid,points in [*layers.items(),*tested.items()]:
        node=nodes[gid]
        need(not any("transform" in el.attrib for el in node.iter()),"SVG transform "+gid)
        if points[0]["geometry"]=="points":
            uses=node.findall(".//{*}use")
            for tag,mark in zip(uses,points):
                ink.svg_paint(tag,mark)
                ink.svg_use(nodes,tag,mark,shapes)
            xy=[(float(i.get("x")),float(i.get("y"))) for i in uses]
        else:
            ink.svg_paint(node.find("{*}path"),points[0])
            path=node.find("{*}path").get("d")
            xy=[(float(a),float(b)) for a,b in re.findall(r"[ML]\s*([-.0-9e+]+)[,\s]+([-.0-9e+]+)",path)]
        need(len(xy)==len(points),f"{gid}: missing marks")
        for (x,y),m in zip(xy,points):
            err=math.hypot(x-float(m["page_x"]),y-float(m["page_y"]))
            need(err<=.025,f"SVG coordinate disagrees at {gid}/{m['element']} by {err:.3g} pt")
            worst=max(err,worst)
    for m in extra.get("keys",[]):
        uses=nodes[m["layer"]].findall(".//{*}use")
        need(len(uses)==1,"Missing or duplicated legend symbol")
        tag=uses[0]
        ink.svg_paint(tag,m)
        ink.svg_use(nodes,tag,m,shapes)
        need(math.dist((float(tag.get("x")),float(tag.get("y"))),(m["page_x"],m["page_y"]))<.025,
             "Legend symbol shifted")
    if "ribbons" in extra:
        import profiles
        profiles.band_ink(nodes,extra,True)
    if "swatches" in extra:
        import palette
        palette.verify_key(nodes,extra,True)
    for r in extra.get("cells",[]):
        el=nodes[r["gid"]].find("{*}path")
        need("fill: "+r["fill"].lower() in el.get("style","").lower(),"Matrix fill changed")
        x0,y0,x1,y1=r["box"]
        observed=[(float(a),float(b)) for a,b in re.findall(r"[ML]\s*([-.0-9e+]+)[,\s]+([-.0-9e+]+)",el.get("d"))]
        need(len(observed)==4 and all(math.hypot(x-u,y-v)<.025 for (x,y),(u,v) in
            zip(observed,[(x0,y0),(x1,y0),(x1,y1),(x0,y1)])),"Cell geometry changed")
        labels=[t.text for t in root.findall(".//{*}text") if x0<float(t.get("x",0))<x1 and y0<float(t.get("y",0))<y1]
        need(sorted(labels)==sorted([r["text"],"n="+str(r["n"])]),"Cell value or n changed")
    return dict(layers=len(layers),axis_labels=na,vertices=len(marks),matched_ink=len(marks),symbol_definitions=len(shapes),max_offset_pt=worst,cells=len(extra.get("cells",[])))

def _pdf_matches(drawings,marks):
    # Match distinct centers of filled markers and vertices of path strokes to physical positions.
    targets=defaultdict(list)
    # Count squares may exceed the old 14 pt candidate filter. Keep the full paint, shape,
    # multiplicity and coordinate checks for every candidate.
    bound=max([14.]+[float(m["size_pt"])*1.5+.1 for m in marks if m["geometry"]=="points"])
    for item in drawings:
        b=item["rect"]
        if item.get("fill") is not None and max(b.width,b.height)<bound:
            x,y=(b.x0+b.x1)*.5,(b.y0+b.y1)*.5
            targets[("points",int(x),int(y))].append((x,y,item))
        if item.get("color") is not None:
            for cmd in item["items"]:
                if cmd[0]=="l":points=cmd[1:3]
                elif cmd[0] in ("qu","re"):
                    shape=cmd[1]
                    points=(shape.ul,shape.ur,shape.lr,shape.ll) if cmd[0]=="qu" else (shape.tl,shape.tr,shape.br,shape.bl)
                else:continue
                for x,y in points:
                    targets[("line",int(x),int(y))].append((x,y,item))
    found=[]
    for m in marks:
        x,y=float(m["page_x"]),float(m["page_y"])
        best=(.101,None,None)
        for i in range(int(x)-1,int(x)+2):
            for j in range(int(y)-1,int(y)+2):
                bucket=targets.get((m["geometry"],i,j),[])
                for n,(u,v,item) in enumerate(bucket):
                    err=math.hypot(x-u,y-v)
                    if err>=best[0] or not ink.pdf_paint(item,m):continue
                    if m["geometry"]=="points" and not ink.pdf_symbol(item,u,v,m):continue
                    best=(err,bucket,n)
        if best[1] is not None and best[0]<=.1:
            found.append(best[1][best[2]][:2])
            if m["geometry"]=="points":best[1].pop(best[2])
        elif m["geometry"]=="points":raise ValueError(f"PDF point or encoding not found {m['layer']}/{m['element']} at {x:.2f}, {y:.2f}")
        else:found.append(None)
    return found

def pdf(p,marks=None,extra=None):
    try: import pymupdf as fitz
    except ImportError:
        try:import fitz
        except ImportError:return dict(checked=False,reason="Install PyMuPDF for PDF checks")
    with fitz.open(p) as doc:
        need(len(doc)==1,"Expected a one-page figure")
        page=doc[0]
        fonts=page.get_fonts()
        need(fonts and all(f[2]!="Type3" and doc.extract_font(f[0])[-1] for f in fonts),"PDF has unembedded/Type 3 font")
        trace=page.get_texttrace()
        need(trace and page.get_text().strip(),"PDF text unavailable")
        sizes=[float(a["size"]) for a in trace if a["chars"]]
        need(min(sizes)>=4.98,"Enlarge small type")
        boxes=[]
        flags=[]
        for t in trace:
            chars=[u for u in t["chars"] if chr(u[0]).strip()]
            if not chars:continue
            label="".join(chr(ch[0]) for ch in chars)
            need("\ufffd" not in label and "\x00" not in label,"Unavailable glyph in PDF")
            box=fitz.Rect(chars[0][3])
            for c in chars[1:]:box.include_rect(c[3])
            need(box.x0>=-.25 and box.y0>=-.25 and box.x1<=page.rect.width+.25 and box.y1<=page.rect.height+.25,
                 f"PDF text outside page {label!r}. Increase margins or shorten labels")
            for old,b in boxes:
                r=box & b
                if not r.is_empty and r.width>.55 and r.height>.9 and r.get_area()>.045*min(box.get_area(),b.get_area()):
                    flags.append(["text overlap",old,label])
            boxes.append((label,box))
        paths=page.get_drawings()
        need(paths,"PDF has no vector paths")
        for obj in paths:
            if obj.get("color") is None:continue
            r=fitz.Rect(obj["rect"])+(-.2,-.2,.2,.2)
            for label,b in boxes:
                inside=b+(.6,.7,-.6,-.7)
                if not inside.intersects(r):continue
                for seg in obj["items"]:
                    if seg[0]=="l" and (inside.contains(seg[1]) or inside.contains(seg[2]) or
                        any(inside.contains(seg[1]+(seg[2]-seg[1])*k/20) for k in range(1,20))):
                        flags.append(["stroke over text",label])
                        break
        coords=_pdf_matches(paths,marks) if marks is not None else []
        nv=sum(pt is not None for pt in coords) if marks is not None else None
        decoded={}
        if extra:
            import readback
            decoded=readback.calibrate(paths,boxes,extra.get("read_axes",[]),marks,coords)
            if "axis_text" in extra:
                import axes_text
                decoded["axis_text"]=axes_text.pdf(trace,extra)
            if extra.get("reference_line"):
                import reference
                reference.pdf(paths,extra,decoded)
            if extra.get("bin_headers"):
                import histpeaks
                decoded["bin_fills"]=histpeaks.pdf_fills(paths,marks)
            if extra.get("occupancy"):
                import occupancy
                decoded["count_labels"]=occupancy.read_pdf(trace,paths,marks,extra["occupancy"])
            decoded["group_symbols"]=len(_pdf_matches(paths,extra["keys"])) if extra.get("keys") else 0
            decoded["measurement_key_vertices"]=len(_pdf_matches(paths,extra.get("guides",[])))
            decoded["matrix_cells"]=readback.grid(paths,boxes,extra.get("cells",[]))
            if "ribbons" in extra:
                import profiles
                decoded["band_vertices"]=profiles.band_ink(paths,extra,False)
            if "swatches" in extra:
                import palette
                decoded["scale_steps"]=palette.verify_key(paths,extra,False)
            if extra.get("registered_labels"):
                decoded["labels"]=readback.page_text(p.parent,boxes,decoded)
        return dict(checked=True,width_mm=page.rect.width*25.4/72,height_mm=page.rect.height*25.4/72,
                    min_pt=min(sizes),max_pt=max(sizes),fonts=[f[3] for f in fonts],vectors=len(paths),
                    matched_vertices=nv,review=flags[:20],readback=decoded)

def ledger(d,out):
    """Reconstruct numeric coordinates from record references, not artist values."""
    with (out/"marks.csv").open(encoding="utf8") as f:marks=list(csv.DictReader(f))
    if d.extra.get("occupancy"):
        import occupancy
        return occupancy.verify(d,out,marks,close)
    if d.kind=="profile":
        import profiles
        return profiles.check_path(d,out,marks,close)
    if d.kind=="sensitivity":
        import sensitivity
        return sensitivity.confirm(d,marks,close,out)
    if d.extra.get("study"):
        from study_checks import ledger
        return ledger(d,marks,out,close)
    samples=[]
    actual_edges=Counter()
    checked=0
    k=d.kind
    measure="x" if d.extra.get("pair_rows") else "y"
    pairs={tuple(sorted(z["rows"])):z for z in getattr(d,"pairs",[])}
    evidence=defaultdict(list)
    agg=defaultdict(list)
    used_ids=sorted(i for ids in pairs for i in ids)
    keys={m["group"]:m for m in d.extra.get("keys",[])}
    stacked=k=="dist" or k=="mean" and d.s.get("raw")
    if stacked:
        import readback
        from groups import _legend
        from press import COLORS,BLUE,OCHRE
        guides=d.extra.get("guides",[])
        parts=[(m["symbol"],m["color"],m["label"]) for m in guides if m["element"]==0]
        expected=[(shape,c.lower(),txt) for shape,colors,txt in _legend(d,k=="mean",d.s.get("modes",False)) for c in colors]
        need(parts==expected,"Measurement key does not describe this data")
        words=readback.labels(out)
        for m in guides:
            need(any(w["text"]==m["label"] and abs(float(w["x"])-m["label_x"])<.04 and
                     abs(float(w["y"])-m["page_y"])<.04 for w in words),"Measurement key label switched")
        need({(m["symbol"],m["color"]) for m in marks}=={(t,c) for t,c,w in parts},
             "Measurement key has missing or unused symbols")
        palettes={}
        for i,z in enumerate(d.stats):
            col=COLORS[i] if len(d.stats)<=5 and not d.s.get("highlight") else BLUE
            if z["group"] in d.s.get("highlight",[]):col=OCHRE
            palettes[z["group"]]=(col.lower(),set(z.get("modes",[])))
    if d.extra.get("wide_changes"):
        import readback
        from press import BLUE,OCHRE
        words=readback.labels(out)
        parts=d.extra.get("guides",[])
        need(len(parts)==2,"Missing measurement key")
        for sign,label,sym,col,role in zip(parts,d.extra["stage_columns"],("o","^"),(BLUE,OCHRE),("before","after")):
            need(sign["symbol"]==sym and sign["color"]==col.lower() and sign["label"]==label,"Stage key mismatch")
            need(any(w["text"]==label and abs(float(w["x"])-sign["label_x"])<.04 and
                     abs(float(w["y"])-sign["page_y"])<.04 for w in words),"Stage header changed")
            need(all(m["symbol"]==sym and m["color"]==col.lower() for m in marks if m["role"]==role),"Stage mark mismatch")
        need(all(m["panel"]==("a" if m["role"] in ("before","after","paired values") else
                         "b" if m["role"]=="paired change" else "c") for m in marks),"Wrong panel for paired data")
    if keys:
        import readback
        need(list(keys)==d.order,"Legend order changed")
        words=readback.labels(out)
        for group,sign in keys.items():
            need(any(w["text"]==d.name(group) and abs(float(w["x"])-sign["page_x"]-6)<.04 and
                     abs(float(w["y"])-sign["page_y"])<.04 for w in words),"Legend text or group has changed")
    positions=defaultdict(list)
    if d.extra.get("relation_panels"):
        for r in d.rows:
            if r["status"]=="used":positions[r["group"],r["x"],r["y"]].append(r["row"])
        need(len(keys)==len(d.order),"Missing group key")
        from press import MUTED
        maximum=max(map(len,positions.values()))
        expected=min(maximum,4) if maximum>1 else 0
        guides=d.extra.get("guides",[])
        need(len(guides)==expected,"Missing scatter size key")
        diameter=3.5 if sum(map(len,positions.values()))<550 else 2.55
        for i,m in enumerate(guides,1):
            tag="4+" if i==4 and maximum>4 else str(i)
            need(m["label"]==tag and m["symbol"]=="o" and m["color"]==MUTED.lower(),"Scatter size key mismatch")
            close(m["size_pt"],diameter*math.sqrt(i),"scatter key diameter")
            need(any(w["text"]==tag and abs(float(w["x"])-m["page_x"]-7)<.04 and
                     abs(float(w["y"])-m["page_y"])<.04 for w in words),"Scatter size key label switched")
    for m in marks:
        ids=json.loads(m["source_rows"])
        if isinstance(ids,int):ids=[ids]
        need(len(set(ids))==len(ids) and all(type(i)==int and 1<=i<=len(d.rows) for i in ids),"Unresolved source row")
        rr=[d.rows[i-1] for i in ids]
        role=m["role"]
        need(all(r["status"]=="used" for r in rr),"Excluded row shown")
        x,y=float(m["x"]),float(m["y"])
        first=int(m["element"])==0
        if keys and rr and role in ("observations","within observations","correlation","contiguous series","x observations","y observations"):
            if role!="correlation" or not ("group" in d.s and y>len(d.stats)-1):
                sign=keys[rr[0]["group"]]
                need(sign["color"]==m["color"],"Colour disagrees with group key")
                if role in ("observations","within observations","correlation"):need(sign["symbol"]==m["symbol"],"Shape disagrees with group key")
        endpoints=("low","high") if role!="outer interval" else ("outer_low","outer_high")
        if k=="trend":
            need(len(set(r["group"] for r in rr))==1,"Series connects different groups")
            if d.extra.get("time_panels"):
                need(m["panel"]==chr(97+d.order.index(rr[0]["group"])),"Observation on wrong time panel")
        if positions and role in ("observations","within observations"):
            within=role=="within observations"
            r=rr[0]
            g=r["group"]
            need(sorted(ids)==positions[g,r["x"],r["y"]],"Coordinate multiplicity mismatch")
            need(m["panel"]==(chr(98+d.order.index(g)) if within else "a"),"Scatter group in wrong panel")
            close(x,r["x"],"scatter x")
            close(y,r["y"],"scatter y")
            base=3.5 if sum(z["n"]for z in d.stats[1:])<550 else 2.55
            close(float(m["size_pt"]),base*math.sqrt(min(4,len(ids))),"scatter area")
            (evidence["within"] if within else samples).extend(ids)
        elif role=="observations":
            need(len(ids)==1,"One observation per dot")
            r=rr[0]
            if k in ("dist","mean"):
                close(x,r["y"],"raw distribution x")
                col,peaks=palettes[r["group"]]
                if d.s.get("modes"):col="#145b82" if r["y"] in peaks else "#96b3c1"
                emphasized=(r["y"] in peaks if d.s.get("modes") else r["group"] in d.s.get("highlight",[]))
                need(m["color"]==col and m["symbol"]==("s" if emphasized else "o"),"Observation disagrees with colour and symbol key")
            else:
                close(x,r["x"],"raw x")
                close(y,r["y"],"raw y")
            samples.extend(ids)
        elif role=="contiguous series":
            if int(m["element"])>0:
                j=int(m["element"])
                actual_edges[(ids[j-1],ids[j])]+=1
            tv=[r["x"] for r in rr]
            i=d.times.index(tv[0])
            need(d.times[i:i+len(tv)]==tv,"Line bridges gap")
            r=rr[int(m["element"])]
            close(x,r["x"],"time x")
            close(y,r["y"],"time y")
        elif role.startswith("box ") and d.s.get("box"):
            pass  # Checked as a complete set below, including membership and baseline.
        elif role in ("median","IQR","mean","estimate","interval","outer interval","low","high","percent","event count"):
            g=rr[0]["group"]
            z=next(z for z in d.stats if z["group"]==g)
            need(set(ids)=={r["row"] for r in d.groups[g]},"Aggregate covers wrong rows")
            if role=="IQR":v=z["q1" if first else "q3"]
            elif role in ("percent","event count"):
                key="pct" if role=="percent" else "hits"
                v=0 if first and m["geometry"]=="line" else z[key]
                if d.s.get("compare_counts"):
                    from press import OCHRE,BLUE
                    peak=max(row[key] for row in d.stats if row["n"])
                    top=z[key]==peak
                    need(m["panel"]==("a" if key=="hits" else "b"),"Swapped count and percent axes")
                    need(m["color"]==(OCHRE if top else BLUE).lower(),"Wrong leading group")
                    if m["geometry"]=="points":need(m["symbol"]==("D" if top else "o"),"Wrong maximum symbol")
            elif "interval" in role:v=z[endpoints[0 if first else 1]]
            else:v=z[role]
            close(x,v,role)
            if m["geometry"]=="points":agg[role].append(g)
        elif role.startswith(("x ","y ")) and k=="relation":
            key,item=role.split(" ")
            need(m["panel"]==("c" if key=="x" else "d"),"Marginal panel changed")
            if item=="observations":
                need(len(ids)==1,"Marginal value requires one row")
                close(x,rr[0][key],"marginal "+key)
                evidence[key].extend(ids)
            else:
                g=rr[0]["group"]
                need(set(ids)=={r["row"] for r in d.groups[g]},"Marginal uses wrong records")
                z=next(a for a in d.stats if a["group"]==g)
                name="median" if item=="median" else "q1" if first else "q3"
                close(x,z[key+"_"+name],"marginal "+name)
        elif role=="correlation":
            z=d.stats[int(len(d.stats)-y)]
            close(x,z["r"],"correlation")
            need(z["n"]==len(rr) and (z["group"]=="Pooled" or all(r["group"]==z["group"] for r in rr)),"Mixed groups")
        elif role in ("delta","paired change","before","after","paired values"):
            z=pairs[tuple(sorted(ids))]
            field=("before" if first else "after") if role=="paired values" else role
            if role in ("before","after"):
                direct=json.loads(m["measured_rows"])
                expected=ids if "before" in d.s else [r["row"] for r in rr if r["stage"]==str(d.s["stages"][int(role=="after")])]
                need(sorted(direct)==sorted(expected) and len(direct)==z[role+"_n"],"Wrong measurement stage")
            close(float(m[measure]),z["delta" if field=="paired change" else field],"pair")
            if role!="paired values" or first:evidence[role].append(tuple(sorted(ids)))
        elif role in ("mean difference","delta interval","delta low","delta high"):
            need(sorted(ids)==used_ids,"Incorrect sample for changes")
            what={"mean difference":"mean","delta low":"low","delta high":"high"}.get(role,endpoints[0 if first else 1])
            close(float(m[measure]),d.stats[0][what],role)
        elif role=="bin":
            g=d.order[ord(m["panel"])-97] if len(d.order)>1 else d.order[0]
            index=int(m["element"])
            j=int(m["layer"].rsplit("-",1)[-1])-1
            z=d.stats[j]
            need(z["group"]==g and z["count"]==len(ids),"Wrong histogram cohort or count")
            expected=[r["row"] for r in d.groups[g] if z["left"]<=r["y"]<z["right"] or r["y"]==z["right"]==d.edges[-1]]
            need(sorted(expected)==sorted(ids),"Wrong bin records")
            scale=d.s.get("scale","percent")
            height=z["count"] if scale=="count" else (z["pct"] or 0) if scale=="percent" else (z["pct"] or 0)/(100*(z["right"]-z["left"]))
            close(x,z["left" if index<2 else "right"],"histogram edge")
            close(y,height if index in (1,2) else 0,"histogram height")
        else:raise ValueError("Unknown role "+role)
        checked+=1
    if d.s.get("box"):
        from boxes import verify as verify_box
        verify_box(d,marks,close)
    if k=="hist" and d.s.get("peak_bins"):
        from histpeaks import check_labels
        check_labels(d,out,marks)
    if k=="pair":
        for role in ["delta","before","after","paired values"]+(["paired change"] if d.extra.get("pair_rows") else []):
            need(sorted(evidence[role])==sorted(pairs),f"Missing or duplicated {role}")
    if k in ("dist","mean","rate","forest"):
        role={"mean":"mean","rate":"percent","dist":"median","forest":"estimate"}[k]
        need(sorted(agg[role])==sorted(g for g in d.order if d.groups[g]),"Missing or duplicated summary")
        if d.s.get("compare_counts"):need(agg["event count"]==agg["percent"],"Different cohorts between panels")
    if k=="trend":
        target=Counter()
        for g in d.order:
            valid={r["x"]:r["row"] for r in d.groups[g] if r["status"]=="used"}
            target.update((valid[a],valid[b])for a,b in zip(d.times,d.times[1:]) if a in valid and b in valid)
        need(actual_edges==target,"Missing or repeated time segment")
    if positions:need(sorted(samples)==sorted(evidence["within"]),"Scatter panels use different pairs")
    if k in ("dist","relation","trend") or d.s.get("raw"):
        need(sorted(samples)==[r["row"] for r in d.rows if r["status"]=="used"],"Dropped/duplicated observations")
    if d.extra.get("registered_labels"):
        import readback
        route=readback.values(d,out)
        readback.row_check(d,out,marks,route)
        if d.s.get("reference_column"):
            import reference
            reference.read_column(d,out,route)
    if d.s.get("marginals"):
        need(sorted(evidence["x"])==sorted(evidence["y"])==sorted(samples),"Cohorts differ across the four panels")
    if k=="matrix":
        from records import fmt
        from readback import labels,normalized
        words=labels(out)
        cols=d.s["features"]
        import palette
        need([z["text"] for z in words[-5:]]==["−1","−0.5","0","+0.5","+1"],"Signed colour range labels")
        need([normalized(t["text"]) for t in words[1:-5]]==[normalized(d.name(f)) for f in cols for _ in range(2)],"Matrix row or column label")
        need(len(d.extra["cells"])==len(d.stats),"Wrong number of cells")
        verify_table(out/"cells.csv",palette.cell_table(d))
        for seq,(cell,z) in enumerate(zip(d.extra["cells"],d.stats)):
            i,j=divmod(seq,len(cols))
            need(cell["row"]==i and cell["col"]==j and cell["feature"]==cols[i] and cell["other"]==cols[j],"Matrix cell order")
            need(cell["text"]==fmt(z["r"],d.s["digits"]),"Wrong printed correlation")
            need(cell["fill"]==palette.scale(z["r"]) and cell["text_colour"]==palette.contrast(cell["fill"])[0] and cell["contrast"]>=4.5,"Incorrect signed fill or contrast")
            close(cell["r"],z["r"],"matrix value")
            close(cell["n"],z["n"],"matrix n")
            checked+=1
    return checked

def raster_agreement(path,im):
    """Detect substituted or displaced PNG files, allowing for backend antialiasing differences."""
    try:import pymupdf as fitz
    except ImportError:import fitz
    from PIL import Image,ImageChops,ImageFilter
    with fitz.open(path) as doc:
        pix=doc[0].get_pixmap(matrix=fitz.Matrix(2,2),alpha=False,colorspace=fitz.csRGB)
        gray=Image.frombytes("RGB",(pix.width,pix.height),pix.samples).convert("L")
    if "A" in im.getbands():need(im.getchannel("A").getextrema()==(255,255),"Transparent PNG")
    raster=im.convert("L").resize(gray.size,Image.Resampling.LANCZOS)
    def nearby(a,b):
        dark=a.point(lambda v:255 if v<183 else 0)
        ref=b.point(lambda v:255 if v<215 else 0).filter(ImageFilter.MaxFilter(5))
        return ImageChops.multiply(dark,ref).histogram()[-1]/max(1,dark.histogram()[-1])
    scores=[nearby(gray,raster),nearby(raster,gray)]
    need(min(scores)>=.985,"PDF and PNG ink locations disagree. Check scale and rerun")
    return dict(reference_dpi=144,radius_px=2,pdf_in_png=scores[0],png_in_pdf=scores[1])

def check(out,extra):
    from PIL import Image
    with (out/"marks.csv").open(encoding="utf8") as f:marks=list(csv.DictReader(f))
    shape=svg(out,marks,extra)
    paper=pdf(out/"figure.pdf",marks,extra)
    if paper["checked"]:
        need(abs(paper["width_mm"]-extra["width_mm"])<.05,"PDF width changed")
        need(abs(paper["height_mm"]-extra["height_mm"])<.05,"PDF height changed")
    with Image.open(out/"figure.png") as im:
        im.load()
        dpi=im.info["dpi"][0]
        need(dpi>=299.95 and abs(im.width-extra["width_mm"]*dpi/25.4)<1.5 and abs(im.height-extra["height_mm"]*dpi/25.4)<1.5,"PNG physical size or dpi")
        need(min(im.convert("L").getextrema())<185,"Blank PNG")
        png=dict(dpi=dpi,px=list(im.size))
        if paper["checked"]:png["ink"]=raster_agreement(out/"figure.pdf",im)
    import palette
    return dict(svg=shape,pdf=paper,png=png,proofs=palette.verify(out))

def verify_table(path,source,cols=None):
    cols=cols or list(dict.fromkeys(k for r in source for k in r))
    with path.open(encoding="utf8",newline="") as f:
        rows=csv.reader(f)
        need(next(rows,None)==cols,"Column name or order changed: "+path.name)
        for i,item in enumerate(source,1):
            row=next(rows,[])
            need(len(row)==len(cols),"Missing or malformed row "+str(i))
            for t,c in zip(row,cols):
                val=item.get(c)
                label=f"{path.name}, row {i}, field {c}"
                text=json.dumps(val,ensure_ascii=False,allow_nan=False) if isinstance(val,(list,dict)) else "" if val is None else str(val)
                need(t==text,label)
        need(not next(rows,None),"Unexpected rows in "+path.name)
    return len(source)

def checked_numbers(folder,file,expected,kind,changes):
    """Only allow floating point drift in specific library-derived fields."""
    stored=read(folder/file)
    stats=file=="stats.json"
    label="Statistics JSON" if stats else "Calculation evidence"
    eligible=set()
    if kind in ("relation","matrix","sensitivity") and stats:eligible={"r"}
    if kind=="contrast":eligible={"low","high","df","se"} if stats else {"low","high","df","se","critical"}
    if kind in ("pair","mean"):eligible={"low","high"} if stats else {"half_width","multiplier","low","high"}
    def visit(a,b,path):
        def agree(ok):
            need(ok,label+" disagrees with original input at "+"/".join(map(str,path)))
        agree(type(a) is type(b))
        if isinstance(b,dict):
            agree(a.keys()==b.keys())
            for k,v in b.items():visit(a[k],v,path+(k,))
        elif isinstance(b,list):
            agree(len(a)==len(b))
            for i,v in enumerate(b):visit(a[i],v,path+(i,))
        elif a!=b:
            field=(len(path)==2 if stats else len(path)==3 and path[1]=="terms")
            agree(field and path[-1] in eligible and type(b) is float and
                  abs(a-b)<=1e-10 and math.isclose(a,b,rel_tol=1e-12,abs_tol=0))
            changes.append(dict(file=file,row=path[0]+1,field=path[-1],saved=a,recomputed=b,delta=abs(a-b)))
    visit(stored,json.loads(json.dumps(expected,allow_nan=False)),())
    return stored

def replay_values(folder,src,s,layout):
    # Regenerate selections and tables from the original bytes even when file digests agree.
    from records import Data
    from make import selected_columns
    d=Data(s,src)
    n=verify_table(folder/"source.csv",d.raw)
    changes=[]
    saved=checked_numbers(folder,"stats.json",d.stats,d.kind,changes)
    from types import SimpleNamespace
    cols,selected=selected_columns(SimpleNamespace(s=d.s,stats=saved))
    verify_table(folder/"records.csv",d.rows)
    if d.kind=="pair":verify_table(folder/"pairs.csv",d.pairs)
    if hasattr(d,"deletions"):
        verify_table(folder/"leave_one_out.csv",d.deletions)
    if hasattr(d,"locations"):verify_table(folder/"positions.csv",d.locations)
    rows=verify_table(folder/"values.csv",selected if selected is not None else saved,cols)
    from arithmetic import reconstruct
    calculations=reconstruct(d)
    if layout.get("occupancy"):
        import occupancy
        occupancy.reductions(d,layout["occupancy"],calculations)
    operands=checked_numbers(folder,"calculations.json",calculations,d.kind,changes)
    d.extra=layout
    if "quantities" in layout:
        import axes_text
        axes_text.quantities(d)
    from legends import legend
    cap=legend(d)
    need((folder/"caption.md").read_text("utf8")==cap,"Generated caption disagrees with input and job")
    from inspect_page import build
    build(d,folder,cap,operands,verify=True)
    result=dict(records=n,summary_rows=rows,reductions=independently(d),reconciled=ledger(d,folder),calculations=len(operands))
    if d.constant_group:result["constant_group"]=d.constant_group
    if changes:result["roundoff"]=dict(differences=changes,max_delta=max(v["delta"] for v in changes))
    return result

def verify(out,src=None):
    evidence=read(out/"evidence.json")
    from make import BUNDLE,FILES,REPLAY
    driver=safe(out,"rerun.py")
    need(driver.is_file() and driver.read_text("utf8")==REPLAY,"Rebuild driver differs from this version. Verify with the generating engine.")
    for file in FILES:
        code=safe(out,"engine/"+file)
        need(code.is_file() and digest(code)==digest(BUNDLE/file),
             "Different engine file "+file+". Check the delivered code against the version used for this figure.")
    same=safe(out,"engine").resolve()==BUNDLE.resolve()
    from brief import normalize
    job=normalize(read(out/"job.json"))
    configs=job["figures"]
    rebuilt={}
    review=list(evidence["review"])
    for path,h in evidence["hashes"].items():
        need(digest(safe(out,path))==h,"File changed or stale: "+path)
    for name,rec in evidence["figures"].items():
        folder=safe(out,name)
        got=check(folder,rec["layout"])
        need(got["svg"]==rec["checks"]["svg"],"Registration mismatch")
        # Preserve original warnings and surface any new readout issues on this machine.
        paper=got["pdf"]
        findings=paper["readback"]["review"] if paper["checked"] else [paper["reason"]]
        for message in findings:
            issue=name+": "+message
            if issue not in review:review.append(issue)
        if src:
            need(digest(safe(src,rec["input"]))==rec["sha256"],"Input changed: rerun")
            need(configs[name]["input"]==rec["input"],"Job input changed")
            s=configs[name]
            from brief import check_units,page_width
            manifest=read(safe(src,evidence["case"])) if evidence.get("case_sha256") else {}
            check_units(s,manifest)
            s,_=page_width(s,manifest,len(configs)==1)
            if "width_mm" in s:need(abs(rec["layout"]["width_mm"]-s["width_mm"])<.05,"Width differs from requested mm")
            if "case_note" in s:
                from strata import case_info
                s=case_info(s,read(safe(src,evidence["case"])))
                need(s["source"]==rec["source"],"Source note differs from current case")
            rebuilt[name]=replay_values(folder,src,s,rec["layout"])
            need(rebuilt[name].get("constant_group")==rec["rules"].get("constant_group"),"Group scope changed")
            need(rebuilt[name]["records"]==rec["records"],"Source count changed")
            with (folder/"records.csv").open(encoding="utf8",newline="")as f:
                need(dict(Counter(r["status"]for r in csv.DictReader(f)))==rec["states"],"Source state counts changed")
    if src and evidence.get("case_sha256"):
        need(digest(safe(src,evidence["case"]))==evidence["case_sha256"],"Case changed: rerun")
    result=read(out/"result.json")
    if src and not evidence.get("case_sha256"):
        need(not safe(src,evidence["case"]).exists(),"Case added: rerun")
    from bindings import recheck
    fields=recheck(out,src,job,evidence,result) if src else {"bound":False}
    return dict(result_check=fields,verified_files=len(evidence["hashes"]),engine_files=len(FILES),
                engine_check="self" if same else "separate copy",figures=len(evidence["figures"]),status=result["status"],errors=evidence["errors"],review=review,recomputed=rebuilt)
