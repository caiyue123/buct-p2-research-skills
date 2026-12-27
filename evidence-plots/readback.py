"""Decode printed numeric scales using actual PDF ticks and labels. No Matplotlib transforms."""
from datetime import date
from statistics import mean
import math
from records import need

def _read_ticks(drawings,words,spec):
    """Find major tick strokes at the panel edge. Read the nearest centred text, not the configured limits."""
    l,t,r,b=spec["rect"]
    x=spec["dim"]=="x"
    matches=[]
    for item in drawings:
        box=item["rect"]
        if len(item["items"])!=1 or item["items"][0][0]!="l":continue
        if x:
            if not (l-.07<=box.x0<=r+.07 and abs(box.y0-b)<.06 and abs(box.height-2.4)<.06 and box.width<.03):continue
            pos=box.x0
        else:
            if not (t-.07<=box.y0<=b+.07 and abs(box.x1-l)<.06 and abs(box.width-2.4)<.06 and box.height<.03):continue
            pos=box.y0
        for text,rect in words:
            if x:aligned=abs(.5*(rect.x0+rect.x1)-pos)<1.65 and 2<rect.y0-b<8
            else:aligned=abs(.5*(rect.y0+rect.y1)-pos)<1.65 and 3<l-rect.x1<8
            if not aligned:continue
            try:
                val=date.fromisoformat(text).toordinal() if spec["scale"]=="date" else float(text.replace("−","-"))
            except ValueError:continue
            need(math.isfinite(val),"Non-finite tick")
            matches.append((pos,val,text))
            break
    return sorted(set(matches))

def calibrate(drawings,words,specs,marks,points):
    data=[]
    review=[]
    for spec in specs:
        dim=spec["dim"]
        tag=spec["panel"]+"."+dim
        arr=_read_ticks(drawings,words,spec)
        note=dict(axis=tag,scale=spec["scale"],ticks=[dict(label=s,pt=x) for x,v,s in arr],tested=0)
        data.append(note)
        if len(arr)<2:
            review.append(f"{tag}: fewer than two readable ticks")
            continue
        convert=math.log10 if spec["scale"]=="log" else float
        x=[convert(v) for _,v,_ in arr]
        pos=[p for p,_,_ in arr]
        mid,center=mean(x),mean(pos)
        xx=sum((v-mid)**2 for v in x)
        need(len(set(x))==len(x) and xx>0,"Duplicate printed tick values at "+tag)
        slope=sum((v-mid)*(p-center) for p,v in zip(pos,x))/xx
        need((slope>0 if dim=="x" else slope<0),"Unexpected axis direction at "+tag)
        fit=max(abs((v-mid)*slope+center-p) for v,p in zip(x,pos))
        need(fit<.08,f"Inconsistent printed ticks at {tag}: {fit:.4g} pt")
        worst=0.
        for row,xy in zip(marks,points):
            if row["panel"]!=spec["panel"] or xy is None:continue
            actual=xy[0 if dim=="x" else 1]
            expected=(convert(float(row[dim]))-mid)*slope+center
            err=abs(expected-actual)
            need(err<.10,f"PDF scale mismatch {tag} {row['layer']}/{row['element']} by {err:.4g} pt")
            worst=max(worst,err)
            note["tested"]+=1
        note.update(max_residual_pt=fit,max_offset_pt=worst)
    return dict(axes=data,coordinate_checks=sum(z["tested"] for z in data),review=review)

def grid(drawings,words,cells):
    if not cells:return 0
    for item in cells:
        x0,y0,x1,y1=item["box"]
        candidates=[r for r in drawings if r.get("fill") and max(abs(v-w) for v,w in zip(r["rect"],item["box"]))<.08]
        target=[int(item["fill"][i:i+2],16)/255 for i in (1,3,5)]
        need(len(candidates)==1 and all(abs(v-w)<.005 for v,w in zip(candidates[0]["fill"],target)),"Incorrect cell position or tone in PDF")
        got=[text for text,box in words if x0<(box.x0+box.x1)/2<x1 and y0<(box.y0+box.y1)/2<y1]
        need(sorted(got)==sorted([item["text"],"n="+str(item["n"])]),"Incorrect coefficient or sample size in PDF")
    return len(cells)

def labels(folder):
    import csv
    with (folder/"labels.csv").open(encoding="utf8",newline="") as f:return list(csv.DictReader(f))

def normalized(text):return "".join(text.split()).replace("−","-")

def svg_text(folder,nodes,n):
    arr=labels(folder)
    need(len(arr)==n,"Missing label registrations")
    for z in arr:
        label=nodes[z["id"]].find("{*}text")
        need(label is not None and normalized(label.text or "")==normalized(z["text"]),"SVG label mismatch "+z["id"])
        need(abs(float(label.get("x"))-float(z["x"]))<.04 and abs(float(label.get("y"))-float(z["y"]))<.7*float(z["pt"]),
             "SVG label moved "+z["id"])

def page_text(folder,words,report=None):
    pending=list(words)
    arr=labels(folder)
    matched=[]
    for z in arr:
        x,y=float(z["x"]),float(z["y"])
        for i,(txt,box) in enumerate(pending):
            if normalized(txt)!=normalized(z["text"]):continue
            anchor={"left":box.x0,"right":box.x1,"center":(box.x0+box.x1)/2}[z["anchor"]]
            if abs(anchor-x)<1.9 and abs((box.y0+box.y1)/2-y)<1.9:
                del pending[i]
                matched.append((txt,box,float(z["pt"])))
                break
        else:raise ValueError("PDF label missing or moved: "+z["text"])
    if report is not None:
        # Compare separate readouts on the same baseline, excluding intra-string kerning.
        minimum=None
        for i,(txt,box,size) in enumerate(matched):
            for prev,b,other_size in matched[:i]:
                if abs((b.y0+b.y1-box.y0-box.y1)/2)>=.75:continue
                gap=max(box.x0-b.x1,b.x0-box.x1)
                minimum=gap if minimum is None else min(minimum,gap)
                if gap<.30*min(size,other_size):
                    report["review"].append(f"Adjacent PDF readouts {prev!r}, {txt!r}: {gap:.2f} pt. Shorten labels or widen.")
        report["minimum_readout_gap_pt"]=minimum
    return len(arr)

def values(d,folder):
    """Rebuild key row labels from statistical records, independent of the drawing artists."""
    from records import fmt
    k=d.kind
    rows=d.stats
    arr=labels(folder)
    strip=k=="dist" or k=="mean" and d.s.get("raw")
    if strip:
        _,top,_,bottom=d.extra["read_axes"][0]["rect"]
        arr=[z for z in arr if top<=float(z["y"])<=bottom]
    text=[normalized(z["text"]) for z in arr]
    label=lambda v:fmt(v,d.extra["display_digits"])
    requests,targets={},{}
    def route(index,role,ids):
        if ids:requests[index]=(role,tuple(sorted(ids)))
    def sequence(words):
        start=0
        for offset,opts in enumerate(words):
            if isinstance(opts,dict):
                need(start<len(text),"Missing mode readout")
                tokens=[]
                while start<len(text) and len(tokens)<len(opts["values"]):
                    pos=len(tokens)
                    tokens.extend(text[start].split(","))
                    targets[arr[start]["id"]]=("modes",opts["group"],pos,len(tokens))
                    start+=1
                need(tokens==opts["values"],"Mode or count readout mismatch")
                continue
            options=[normalized(str(v)) for v in opts]
            stop=min(len(text),start+1) if strip else len(text)
            pos=next((j for j in range(start,stop) if text[j] in options),None)
            need(pos is not None,"Readout mismatch or wrong group order "+str(options))
            if offset in requests:targets[arr[pos]["id"]]=requests[offset]
            start=pos+1
        if strip:need(start==len(text),"Extra readout after final group")
    expected=[]
    if d.extra.get("relation_panels"):
        key="r" if d.corr=="pearson" else "ρ"
        for j,z in enumerate(rows):
            expected.append([chr(97+j)])
            r=z["r"]
            val="–" if r is None else ("+" if r>0 else "")+label(r)
            for item in ([d.name(z["group"])] if j else ["Pooled","总体"],[f"n = {z['n']}"],[key+" = "+val]):
                requests[len(expected)]=("slot",j)
                expected.append(item)
        sequence(expected)
        return targets
    summary=d.s.get("summary_panel","group" in d.s)
    for z in rows:
        if k in ("dist","mean","forest","rate") or k=="relation" and summary:
            g=z["group"]
            if k=="relation":
                refs=[r["row"] for r in d.rows if r["status"]=="used" and (g=="Pooled" or r["group"]==g)]
                if z["r"] is None:refs=[]
                role="correlation"
            else:
                refs=[r["row"] for r in d.groups[g]]
                role={"dist":"median","mean":"mean","rate":"percent","forest":"estimate"}[k]
            route(len(expected),role,refs)
            if k=="rate" and not refs:requests[len(expected)]=("slot",d.order.index(g))
            expected.append([d.name(g),"总体"] if g=="Pooled" else [d.name(g)])
            if "n" in z and k!="rate":
                route(len(expected),role,refs)
                expected.append([z["n"],"n="+str(z["n"])])
            route(len(expected),role,refs)
            if k=="dist":
                expected.append([label(z["median"])])
                if d.s.get("modes"):
                    if z["modes"]:
                        from records import short
                        nums=list(map(short,z["modes"]))
                        if len(set(nums))<len(nums):nums=list(map(str,z["modes"]))
                        expected.append({"group":g,"values":[x+"×"+str(z["frequency"]) for x in nums]})
                    else:expected.append(["No ties","无重复"] if z["n"] else ["–"])
            if k=="relation":expected.append([label(z["r"])])
            if k=="rate":
                val=label(z["pct"])+"%" if z["n"] else "–"
                if d.s.get("compare_counts"):
                    if refs:route(len(expected),"event count",refs)
                    else:requests[len(expected)]=("slot",d.order.index(g))
                    expected.append([z["n"]])
                    for offset,kind in enumerate(("event count","percent")):
                        if refs:route(len(expected)+offset,kind,refs)
                        else:requests[len(expected)+offset]=("slot",d.order.index(g))
                    expected.extend([[str(z["hits"]) if refs else "–"],[val]])
                    continue
                if not refs:requests[len(expected)]=("slot",d.order.index(g))
                expected.append([str(z["hits"])+"/"+str(z["n"])])
                if d.extra.get("loss_column"):
                    requests[len(expected)]=("loss",d.order.index(g))
                    expected.append([str(z["total"]-z["n"])])
                if not refs:requests[len(expected)]=("slot",d.order.index(g))
                else:route(len(expected),role,refs)
                expected.append([val])
            if k in ("mean","forest"):
                val=label(z["mean" if k=="mean" else "estimate"])
                no_ci="–"
                if k=="mean" and d.method!="none" and z["n"]==1:
                    code="CI" if d.method=="ci95" else d.method.upper()
                    no_ci=("无" if d.s.get("lang")=="zh" else "No ")+code+" (n = 1)"
                if d.extra.get("split_mean"):
                    expected.append([val])
                    route(len(expected),role,refs)
                    expected.append(["["+label(z["low"])+","+label(z["high"])+"]" if z["low"] is not None else no_ci])
                    continue
                if z["low"] is not None:val+="["+label(z["low"])+","+label(z["high"])+"]"
                elif k=="mean" and d.method!="none" and z.get("n")==1:val+=no_ci
                expected.append([val])
                if k=="forest" and d.s.get("reference_column"):
                    from reference import word
                    route(len(expected),"estimate",refs)
                    expected.append([word(d.s,z)])
    if k=="trend" and d.extra.get("gap_display")=="values":
        from records import short
        for g in d.order:
            expected.append([d.name(g)])
            if d.extra.get("time_panels"):
                good=sum(q["group"]==g and q["status"]=="used" for q in rows)
                expected.append([f"{good} of {len(d.times)} measured",f"有读数 {good} / {len(d.times)}"])
            for index,r in enumerate(rows):
                if r["group"]!=g:continue
                requests[len(expected)]=("slot",index)
                expected.append([short(r["y"])] if r["y"] is not None else
                                ["No row","缺行"] if r["status"]=="absent" else ["NA","缺值"])
    if k=="pair":
        z=rows[0]
        all_ids=sorted(i for pair in d.pairs for i in pair["rows"])
        route(len(expected),"mean difference",all_ids)
        expected.append(["n="+str(z["n"])+("pair" if z["n"]==1 else "pairs"),"n="+str(z["n"])+"对"])
        if d.extra.get("pair_rows"):
            from paired_rows import rows as ordered_pairs
            item=lambda v:fmt(v,d.extra["pair_digits"])
            for name,q in ordered_pairs(d):
                for j,what in enumerate(["paired values","before","after","paired change"]):route(len(expected)+j,what,q["rows"])
                expected.extend([[name],[item(q["before"])],[item(q["after"])],[("+" if q["delta"]>0 else "")+item(q["delta"])]])
            if d.extra.get("change_counts"):
                route(len(expected),"mean difference",all_ids)
                up,down,same=(z[x] for x in ("positive","negative","zero"))
                expected.append([f"{up} 增加 {down} 减少 {same} 不变", f"{up} increased {down} decreased {same} unchanged"])
        sign="+" if d.extra.get("wide_changes") and z["mean"]>0 else ""
        mean_readout=[q for q,v in zip(arr,text) if v.endswith(sign+label(z["mean"])) and v.startswith(("Mean","均值"))]
        need(mean_readout,"Mean change label mismatch")
        targets[mean_readout[-1]["id"]]=("mean difference",tuple(all_ids))
        if z["low"] is not None:
            route(len(expected),"delta interval",all_ids)
            expected.append(["["+label(z["low"])+","+label(z["high"])+"]"])
    if d.s.get("marginals"):
        for key in ("x","y"):
            for z in rows[1:]:
                for j in range(3):route(len(expected)+j,key+" median",[r["row"] for r in d.groups[z["group"]]])
                expected.extend([[d.name(z["group"])],[z["n"]],[label(z[key+"_median"])]])
    sequence(expected)
    return targets

def report(out,info,base,config,verify=False):
    """Write a short, relocatable, human-readable audit. Raw columns stay in per-figure files."""
    zh=all(isinstance(s,dict) and s.get("lang")=="zh" for s in config["figures"].values())
    def tr(a,b):return b if zh else a
    lines=["# "+tr("Data and print checks","数据与印刷核对"),"",
           tr("Input ID","输入编号")+"  "+str(base["case_id"] or "—"),"",
           tr("Use [the job](job.json) to check source fields and assumptions. See [the manifest](result.json) for delivery status and [the evidence](evidence.json) for file digests and versions.",
              "按[制图配置](job.json)核对字段和假设。[交付清单](result.json)记录完成状态，[逐项证据](evidence.json)含文件摘要和环境版本。"),""]
    if info.get("literal_result_fields"):
        lines+=[tr("Check these fixed result fields after replacing data. A literal will not recompute.",
                   "换数后请人工复核下列固定字段。直接填写的值不会重新计算。"),"",", ".join(info["literal_result_fields"]),""]
    for k,f in info["figures"].items():
        checks=f["checks"]
        paper=checks["pdf"]
        links=[("PDF","figure.pdf"),("PNG","figure.png"),(tr("Grayscale","灰度"),"gray.png"),
               (tr("Protan","红色弱模拟"),"protan.png"),(tr("Deutan","绿色弱模拟"),"deutan.png"),(tr("Axes","坐标文字"),"axes.csv"),
               (tr("Readout","读数"),"values.csv"),(tr("Type positions","文字位置"),"labels.csv"),(tr("Caption","图注"),"caption.md"),
               (tr("Inspect","选点回查"),"inspect.html"),(tr("Calculation inputs","数值依据"),"calculations.json"),(tr("Detailed checks","检查明细"),"check.json")]
        if "occupancy" in f["layout"]:links.append((tr("Count grid","分箱计数"),"occupancy.csv"))
        if f.get("kind")=="matrix":links.append((tr("Cell ledger","矩阵格明细"),"cells.csv"))
        lines+=["## "+k,""," · ".join(f"[{t}]({k}/{p})" for t,p in links),"",str(f["source"]),"",
                tr("Input rows","输入记录")+f" {f['records']}  ·  "+", ".join(f"{status} {v}" for status,v in f["states"].items()),"",
                tr("Recomputed statistics and counts","另算的统计量与计数")+f" {f['independent_reductions']}  ·  "+
                tr("Verified source-to-mark links","已核对来源的顶点与单元格")+f" {checks['reconciled']}  ·  "+
                tr("Selectable objects","可选择对象")+f" {checks['selectable']}  ·  "+tr("Calculation records","计算记录")+f" {checks.get('calculation_rows',0)}",""]
        if f.get("design"):lines+=[tr("Design","研究设计")+"　"+str(f["design"]),""]
        if f["rules"].get("unit_source"):
            lines+=[tr("Measurement unit source","单位依据")+"  "+f["rules"]["unit_source"],""]
        if f.get("reason"):lines+=[tr("Choice of display","图形选择")+"　"+str(f["reason"]),""]
        for signal in f.get("decisions",{}).get("notes",[]):lines+=["- "+signal]
        if f.get("decisions",{}).get("notes"):lines.append("")
        if f.get("limit"):lines+=[tr("Scope","适用范围")+"　"+str(f["limit"]),""]
        if paper["checked"]:
            rb=paper["readback"]
            lines+=[f"{paper['width_mm']:.2f} × {paper['height_mm']:.2f} mm  ·  {paper['min_pt']:.1f}–{paper['max_pt']:.1f} pt  ·  {checks['png']['dpi']:.0f} dpi  ·  "+
                    tr("Embedded fonts","已嵌入字体")+" "+", ".join(paper["fonts"]),"",
                    tr("PDF vertices matched","PDF 顶点匹配")+f" {paper['matched_vertices']} / {checks['svg']['vertices']}  ·  "+
                    tr("PDF matrix cells verified","PDF 矩阵核对格数")+f" {rb['matrix_cells']}  ·  "+
                    tr("PDF group symbols","PDF 分组图例符号")+f" {rb['group_symbols']}  ·  "+
                    tr("Measurement key vertices","观测及统计图例顶点")+f" {rb.get('measurement_key_vertices',0)}  ·  "+
                    tr("Axis titles and ticks","读回轴标题与刻度")+f" {rb.get('axis_text',{}).get('labels',0)}  ·  "+
                    tr("Single-line labels matched","已匹配的单行文字")+f" {rb.get('labels',0)}",""]
            if rb.get("minimum_readout_gap_pt") is not None:
                lines+=[tr("Smallest gap between registered readouts on the same line",
                           "同一行已登记读数的最小净间距")+f" {rb['minimum_readout_gap_pt']:.2f} pt",""]
            if "count_labels" in rb:
                box=rb["count_labels"]
                lines+=[tr("Count labels checked","已核对格内计数")+f" {box['verified']}  ·  "+
                        tr("Minimum contrast","最小对比度")+f" {box['minimum_contrast']:.2f}  ·  "+
                        tr("Minimum label clearance","文字距格边最小值")+f" {box['minimum_clearance_pt']:.2f} pt",""]
            if "scale_steps" in rb:
                lines+=[tr("Colour key steps checked","已核对色阶数")+f" {rb['scale_steps']}",""]
            ink=checks["png"]["ink"]
            lines+=[tr("Nearby ink at 144 dpi within two pixels","144 dpi 下两像素内有对应墨迹的比例")+f"  ·  PDF → PNG {ink['pdf_in_png']:.2%}  ·  PNG → PDF {ink['png_in_pdf']:.2%}",""]
            for a in rb["axes"]:
                row="- "+a["axis"]+"  ·  "+a["scale"]+"  ·  "+", ".join(t["label"] for t in a["ticks"])
                if a["tested"]:row+=f"  ·  {a['tested']} "+tr("coordinates, max error","个坐标，最大偏差")+f" {a['max_offset_pt']:.5f} pt"
                else:row+="  ·  "+tr("No numeric coordinates checked","未核对数值坐标")
                lines.append(row)
            lines+=[""]
        lines+=[tr(f"Follow source_rows in [marks]({k}/marks.csv) to row and key in [records]({k}/records.csv), then to the [input snapshot]({k}/source.csv). Matrix cells list pairwise records in the inspection page.",
                   f"按[标记表]({k}/marks.csv)的 source_rows 找到[记录表]({k}/records.csv)中的 row 与 key，再核对[输入快照]({k}/source.csv)。矩阵格的入选行见选点回查页。"),""]
        for warn in f["review"]:lines+=["- "+str(warn)]
        if f["review"]:lines+=[""]
    for k,msg in info["errors"].items():lines+=["- "+str(k)+"  "+str(msg)]
    lines+=["",tr("Numeric checks share the selected fields and missing-value rules. Confirm those choices, units and independence against the data dictionary. Inspect the page at print size. Geometry checks cover registered marks, not every label or scientific interpretation.",
                   "复算共用字段与缺失规则。请按字典确认选列、单位和独立性，并按印刷尺寸看图。几何检查覆盖登记图元，未逐字验证所有标注或科学解释。")]
    text="\n".join(lines).strip()+"\n"
    if verify:need((out/"audit.md").read_text("utf8")==text,"Audit text differs from the checked figures")
    else:(out/"audit.md").write_text(text,encoding="utf8",newline="\n")

def row_check(d,folder,marks,targets):
    """Check that the *printed* rows and the graphical comparisons agree vertically."""
    import json
    from collections import defaultdict
    rows=labels(folder)
    if d.kind=="pair" and d.extra.get("wide_changes"):
        top={}
        for v in rows:
            t=targets.get(v["id"])
            if not t or t[0] not in ("paired values","before","after","paired change"):continue
            y=float(v["y"])
            if t[0]=="paired values":top[t[1]]=y
            need(t[1] in top and abs(y-top[t[1]])<.05,"Paired number in a different row")
        need(len(top)==len(d.pairs) and list(top.values())==sorted(set(top.values())),"Overlapping or unordered pair labels")
        for m in marks:
            if m["panel"]=="c":continue
            ids=tuple(sorted(json.loads(m["source_rows"])))
            role=m["role"]
            if role=="paired values":role=("before","after")[int(m["element"])]
            shift={"before":-1.9,"after":1.9,"paired change":0}[role]
            need(abs(float(m["page_y"])-top[ids]-shift)<.09,"Wrong pair row")
        return
    if d.kind not in ("dist","mean","rate","forest"):return
    stacked=d.kind=="dist" or d.s.get("raw")
    t,b=d.extra["read_axes"][0]["rect"][1::2]
    label_y={}
    for z in rows:
        y=float(z["y"])
        tag=targets.get(z["id"])
        if not (t-.01<=y<=b+.01 and tag and abs(float(z["x"])-5)<.1):continue
        if tag[0] not in ("median","mean","estimate","percent","slot"):continue
        g=d.order[tag[1]] if tag[0]=="slot" else d.rows[tag[1][0]-1]["group"]
        if normalized(z["text"])==normalized(d.name(g)) and g not in label_y:label_y[g]=y
    by=defaultdict(list)
    for m in marks:
        source=json.loads(m["source_rows"])
        index=source if type(source)==int else source[0]
        by[d.rows[index-1]["group"]].append(m)
    need(all(k in label_y for k in by),"Missing label for a group of marks")
    centers=[label_y[g] for g in d.order if g in label_y]
    need(centers==sorted(set(centers)),"Group labels overlap or are out of order")
    previous=-1e9
    for g in d.order:
        if g not in by:continue
        center=label_y[g]
        marks_g=by[g]
        bottom=max(float(m["page_y"]) for m in marks_g)
        top=min(float(m["page_y"]) for m in marks_g)
        need(top>previous,"Two plotted groups share a row")
        if stacked:
            obs=[m for m in marks_g if m["role"]=="observations"]
            stats=[float(m["page_y"]) for m in marks_g if m["role"]!="observations" and not m["role"].startswith("box ")]
            need(obs and stats and max(stats)-min(stats)<.03,"Summary does not share a baseline")
            gap=8 if d.s.get("box") and len(obs)>1 else 5
            need(abs(max(float(m["page_y"])for m in obs)+gap-stats[0])<.04,"Disconnected summary")
            if d.extra["strip_layout"]:
                need(previous<center-2 and center+3.2<top,"Raw points outside their printed band")
            else:need(abs((bottom+top)/2-center-(4.7 if d.extra.get("compact") else 0))<.05,"Raw group aligned to a different row")
            if not d.extra.get("overlap"):
                grid=defaultdict(list)
                size=d.extra["dot_diameter_pt"]
                for q in obs:
                    x,y=map(float,(q["page_x"],q["page_y"]))
                    i,j=math.floor(x/size),math.floor(y/size)
                    for u in (i-1,i,i+1):
                        for v in (j-1,j,j+1):
                            need(all(math.hypot(x-a,y-c)>size-.01 for a,c in grid[u,v]),"Raw dots overlap")
                    grid[i,j].append((x,y))
        elif d.kind=="rate":
            need(all(abs(float(m["page_y"])-center)<.05 for m in marks_g),"Rate on wrong row")
        else:
            c=center+(4.5 if d.extra.get("compact") else 0)-(5 if not d.extra["numeric_column"] else 0)
            for m in marks_g:
                shift=float(m["page_y"])-c
                need(abs(abs(shift)-(1.8 if m["role"] in ("low","high") else 0.))<.06,"Interval on wrong row")
        previous=bottom
