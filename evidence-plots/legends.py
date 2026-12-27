"""Figure-specific descriptions generated from unrounded values, including ties and gaps."""
from collections import Counter
from records import fmt,short
from press import axis_label

METHOD={
    "ci95":"two-sided 95% Student t confidence intervals (n − 1 degrees of freedom) for independent units",
    "sd":"±1 sample standard deviation",
    "se":"±1 standard error of the mean across independent units",
    "none":"no interval"
}
WHY={
    "sensitivity":"A common scale separates group shape from sensitivity to individual observations.",
    "dist":"Stacking shifts points only perpendicular to the measurement axis, preserving ties and tails hidden by a mean bar.",
    "mean":"Aligned intervals show how precisely each group mean is estimated.",
    "forest":"A shared scale keeps subgroup estimates comparable. Re-scaling individual rows could exaggerate small shifts.",
    "rate":"Displaying each denominator alongside its percentage helps compare groups of different sizes.",
    "relation":"The scatter shows overlap and shape. A coefficient alone can conceal different subgroup patterns.",
    "pair":"Linking the same unit at both stages preserves changes lost in marginal averages.",
    "trend":"The spacing reflects actual time. Joining gaps would imply observations or interpolation.",
    "matrix":"The same scale and signed numbers allow comparison without relying on hue.",
    "hist":"Shared bins show shape and tails. Changing the edges across groups would impede comparison."
}

def reason(d):
    if "occupancy" in d.extra:
        return ("原坐标保留数值间距，同批观测的计数格揭示重叠。横向分组不表示连续变化。" if d.s.get("lang")=="zh" else
                "Preserve distances in the scatter and count the same records in a second view. Opacity alone cannot recover a local count.")
    if d.kind=="profile":
        import profiles
        return profiles.rationale(d)
    from comparisons import mode
    if mode(d):
        from study_text import rationale
        return rationale(d)
    if d.s.get("lang")=="zh":
        return {
            "sensitivity":"共用量程，便于区分组间差异和个别观测的影响。",
            "dist":"点只沿垂直方向错开，同值频次和尾部读数都能回到原始量尺上核对。",
            "mean":"在同一量尺上对照各组个体差异和均值。" if d.s.get("raw") else "在同一量尺上比较各组均值。",
            "forest":"各行共用量程，便于对照点估计和区间端点。",
            "rate":"每个比例旁列出分母，便于核对样本量不同的组。",
            "relation":"散点保留了局部形状和极端观测，这些信息无法从单个相关系数读出。",
            "pair":"连接同一单位的两次记录，保留被组均值掩盖的个体变化。",
            "trend":"横向间隔表示实际时间，缺测处断开。",
            "matrix":"色阶固定，直接标注带符号的系数，灰度下仍可读取数值。",
            "hist":"各组使用相同箱界，便于对照形状与尾部频数。"
        }[d.kind]
    if d.kind=="mean":
        if d.s.get("raw"):return "The common scale shows the distribution behind each mean."
        if d.method=="sd":return "The shared axis shows how the mean and spread vary across groups."
        if d.method=="none":return "A common axis allows direct comparison of the means."
    return WHY[d.kind]

def observed_ranges(d):
    from records import pair_extent
    info=pair_extent(d)
    zh=d.s.get("lang")=="zh"
    def limits(key):
        lo,hi=info[key]["minimum"],info[key]["maximum"]
        a,b=(format(v,".4g") for v in (lo,hi))
        if lo!=hi and a==b:a,b=str(lo),str(hi)
        approx=("约 " if zh else "about ") if float(a)!=lo or float(b)!=hi else ""
        unit=d.s.get("x_unit" if key=="x" else "unit","").strip()
        from brief import _unknown
        suffix=(" "+unit) if unit and not _unknown.search(unit) and unit.lower() not in ("unknown","unspecified","unreported") else ""
        if lo==hi:return ("恒为 " if zh else "was constant at ")+approx+a+suffix
        return ("范围为 " if zh else "ranged from ")+approx+a+(" 至 " if zh else " to ")+b+suffix
    if zh:return "在全部有效观测对中，横轴观测值"+limits("x")+"，纵轴观测值"+limits("y")+"。"
    return "Across complete pairs, x "+limits("x")+" and y "+limits("y")+"."

def legend(d):
    if "occupancy" in d.extra:
        import occupancy
        return occupancy.caption(d)
    if d.kind=="profile":
        import profiles
        return profiles.caption(d)
    from comparisons import mode
    if mode(d):
        from study_text import legend as study_legend
        return study_legend(d)
    if d.kind=="sensitivity":
        import sensitivity
        return sensitivity.caption(d)
    s=d.s
    if s.get("lang")=="zh":
        from language import caption
        return caption(d)
    st=d.stats
    k=d.kind
    unit=d.unit
    def axis(key="y"):
        text=axis_label(d,key)
        v=s.get(key+"label",s.get(key,""))
        return text[0].lower()+text[1:] if len(v)>1 and v[:1].isupper() and v[1:].islower() else text
    dig=s.get("digits",2)
    label=s.get("title",s.get("ylabel",s.get("y","Measurements")))
    # The default chart rationale belongs in the audit. Keep the author's explicit text.
    why=s.get("reason","")
    m=lambda x:fmt(x,dig)
    def series(items):
        a=list(items)
        if len(a)<3:return " and ".join(a)
        return ", ".join(a[:-1])+" and "+a[-1]
    def named(z):
        name=d.name(z["group"])
        u=s.get("group_unit","")
        if name in ("1","1.0") and u in ("days","years","hours","minutes","seconds"):u=u[:-1]
        return name+" "+u if u else name
    def v(z):
        return named(z)+" (n = "+str(z["n"])+")"
    def subset(rows,field):
        if len(rows)<=6:return rows
        selected=[z for z in rows if z["group"] in s.get("highlight",[]) and z[field] is not None]
        if 0<len(selected)<=3:return selected
        good=[z for z in rows if z[field] is not None]
        if not good:return []
        lo,hi=min(good,key=lambda z:z[field]),max(good,key=lambda z:z[field])
        return [lo,hi] if lo!=hi else [lo]
    method=METHOD[d.method]
    note=[]
    if k=="dist":
        note.append(f"Each symbol above the summary shows one measurement of {axis()}. Only vertical positions are adjusted to reduce overlap. Diamonds mark medians.")
        if s.get("box"):note.append("For n ≥ 2, boxes span the linearly interpolated 25th and 75th percentiles. Whiskers reach the most extreme observations within 1.5 interquartile ranges of the box. Coincident edges collapse. All values beyond the whiskers remain in the dot plot.")
        elif any(z["n"]>=5 for z in st):note.append("Lines span the 25th to 75th percentiles (linear interpolation) for n ≥ 5.")
        if s.get("log"):note.append("The horizontal axis is logarithmic (base 10). Summaries use the original values.")
        if d.extra.get("overlap"):note.append("Dense stacks contain overlapping dots. Use n for sample sizes.")
        if d.extra.get("mode_column"):note.append("Where measurements repeat, the dark squares identify all modes. Each multiplier gives the frequency of the preceding value.")
        zlist=[z for z in subset(st,"median") if z["n"]]
        if zlist:
            key="The median was " if len(zlist)==1 else ("Medians were " if len(zlist)==len(st) else "Selected medians were ")
            note.append(key+series(m(z["median"])+" for "+v(z) for z in zlist)+".")
        if s.get("modes"):
            for z in st[:6]:
                if z["modes"]:
                    names=list(map(short,z["modes"]))
                    modes=series(names if len(set(names))==len(names) else map(str,z["modes"]))
                    note.append(f"For {named(z)}, {modes} occurred {z['frequency']} times"+(" each" if len(z["modes"])>1 else "")+".")
        if s.get("highlight"):
            note.append(("Bold labels" if s.get("modes") else "Squares and bold labels")+" identify "+series(named(z) for z in st if z["group"] in s["highlight"])+".")
    elif k in ("mean","forest"):
        field="estimate" if k=="forest" else "mean"
        method=s["interval"] if k=="forest" else method
        if s.get("raw"):
            note.append(f"Individual observations of {axis()} are stacked above each group mean (diamond) without horizontal displacement.")
            if d.method!="none":note.append("Segments show "+method+".")
            if d.extra.get("overlap"):note.append("Dots overlap in dense groups. Use n for sample sizes.")
        elif k=="forest":
            note.append("Points show supplied estimates of "+axis()+".")
            if "outer_interval" not in s:note.append("Segments show "+method+".")
        else:note.append("Points show means of "+axis()+(" with "+method if d.method!="none" else "")+".")
        if d.method!="none" and any(z["n"]<2 for z in st):
            note.append("No interval is drawn for n < 2.")
            if any(z["n"]==1 for z in st):note.append("A bracketed dash marks a single observation.")
        if "outer_interval" in s:note.append("Thick segments show "+s["interval"]+" and thin segments show "+s["outer_interval"]+".")
        vals=[]
        for z in subset(st,field):
            if z[field] is None:continue
            item=m(z[field])
            if z["low"] is not None:item+=" ["+m(z["low"])+", "+m(z["high"])+"]"
            vals.append(item+" for "+(v(z) if "n" in z else named(z)))
        if vals:
            lead="The estimate was " if len(vals)==1 else ("Selected estimates were " if len(vals)<len(st) else "Estimates were ")
            note.append(lead+series(vals)+".")
            if "outer_interval" in s:note.append("Brackets report the "+s["interval"]+".")
    elif k=="rate":
        from records import criterion
        if "cutoff" in s:note.append("An event was defined as "+criterion(d)+".")
        else:note.append(f"Code {s['success']} marks the event and {s['failure']} its absence.")
        if s.get("compare_counts"):
            note.append("a, The event count uses all eligible observations (n) in each group. b, The percentage divides that count by n. Diamonds mark each maximum, including ties.")
            eligible=[z for z in st if z["n"]]
            for field,term in [("hits","count"),("pct","percentage")]:
                peak=max(z[field] for z in eligible)
                names=[named(z) for z in eligible if z[field]==peak]
                val=str(peak) if field=="hits" else m(peak)+"%"
                note.append(f"The maximum {term} ({val}) was recorded for "+series(names)+".")
        else:note.append("Fractions give events over eligible observations.")
        if d.extra.get("loss_column"):note.append("Excluded records are missing a decision or measurement and do not enter either count.")
        if any(not z["n"] for z in st):note.append("A dash denotes an empty denominator.")
        if s.get("compare_counts") and len(st)>6:
            leaders=[z for z in eligible if any(z[key]==max(a[key] for a in eligible) for key in ("hits","pct"))]
        else:leaders=subset(st,"pct")
        entries=[f"{named(z)} with {z['hits']}/{z['n']} ({m(z['pct'])}%)" for z in leaders if z["n"]]
        if entries:note.append("Counts and percentages include "+series(entries)+".")
        if any(not z["n"] for z in st):note.append("No eligible denominator was available for "+series(named(z) for z in st if not z["n"])+".")
    elif k=="pair":
        a,b=s.get("stage_labels",s.get("stages",["before","after"]))
        z=st[0]
        note.append(f"a, The line links the only complete pair for {axis()}." if z["n"]==1 else f"a, Lines link {z['n']} complete pairs for {axis()}.")
        if d.extra.get("pair_rows"):
            labels=d.extra["stage_columns"]
            keys="IDs refer to the original units." if s["pair_rows"]=="key" else "Numbers identify complete pairs in input order."
            oa,ob=(str(shorter) if str(name).casefold()==shorter.casefold() else f"{name} ({shorter})" for name,shorter in zip([a,b],labels))
            note.append(f"Rows are ordered by unrounded change. Circles mark {oa} and triangles mark {ob}. {keys} Displayed values are rounded independently.")
        if z["incomplete"]:note.append("One incomplete unit was excluded." if z["incomplete"]==1 else f"{z['incomplete']} incomplete units were excluded.")
        if s.get("technical")=="mean":note.append("Technical readings were averaged within unit and stage.")
        method_single=method.replace("confidence intervals","confidence interval")
        note.append(f"b, Dots show individual changes ({b} minus {a}). Each pair has equal weight.")
        if d.extra.get("wide_changes"):note.append("c, The same changes appear on an expanded axis with the same limits. Dashed lines mark zero.")
        note.append("The diamond marks the mean change.")
        if z["low"] is not None:
            note.append("The line shows the "+method_single+"." if d.method=="ci95" else
                        "The line extends one "+("sample standard deviation" if d.method=="sd" else "standard error")+" on either side of the mean.")
        point=m(z["mean"])
        if z["low"] is not None:point+=" ["+m(z["low"])+", "+m(z["high"])+"]"
        spread=" (sample SD "+m(z["sd"])+")" if d.method=="none" and z.get("sd") is not None else ""
        note.append(f"The mean change was {point}"+(" "+unit if unit else "")+spread+".")
        note.append(f"Of {z['n']} complete pairs, {z['positive']} showed an increase, {z['negative']} a decrease and {z['zero']} no change.")
        if z["n"]<2:note.append("Too few pairs for a sample interval.")
    elif k=="relation":
        multi=s.get("summary_panel","group" in s)
        note.append(("a, " if multi else "")+"Points show "+axis()+" versus "+axis("x")+". "+("Symbols identify groups. " if "group" in s else "")+"Observations can overlap.")
        note.append(observed_ranges(d))
        positions=d.extra.get("unique_coordinates")
        if positions is not None and positions<st[0]["n"]:
            note.append(f"{st[0]['n']} observations occupy {positions} distinct coordinate pairs.")
        corr="Pearson r" if d.corr=="pearson" else "Spearman ρ (average ranks)"
        if d.extra.get("relation_panels"):
            note.append(f"b–{chr(96+len(st))}, Each group appears again on the same axes, with its own sample size and coefficient.")
            peak=d.extra["max_group_multiplicity"]
            if peak>1:
                note.append("Within a group, symbol area scales with the number of coincident pairs"+(" up to four per position. The counts and coefficients include all complete pairs." if peak>4 else "."))
        prefix="b, " if multi and not d.extra.get("relation_panels") else ""
        if len(st)>1:
            note.append(prefix+corr+" uses complete pairs on the original scale. The coefficients were "+
                        series(m(z["r"])+" for "+v(z) for z in st)+".")
        else:note.append(prefix+f"{corr} was {m(st[0]['r'])} for {st[0]['n']} complete pairs on the original scale.")
        if s.get("marginals"):
            note.append(f"c, d, Distributions of {axis('x')} and {axis()} use the same complete pairs as a and b. Dots retain the observed values, diamonds mark medians and bars span the middle 50% for n ≥ 5.")
        if any(z["r"] is None for z in st):note.append("A dash indicates insufficient pairs or a constant variable.")
        if any(s.get(f+"log") for f in ("x","y")):
            note.append("Log10 display on "+", ".join(f for f in ("x","y") if s.get(f+"log"))+".")
        if "group" in s and st[0]["r"] and all(z["r"] is not None and z["r"]*st[0]["r"]<0 for z in st[1:]):
            note.append("The pooled association has the opposite sign to every within-group association.")
    elif k=="trend":
        note.append(f"{axis_label(d)} by {axis('x')}. Lines connect observations only at adjacent time points.")
        if d.extra.get("time_panels"):
            panel_names=series(chr(i+97)+", "+d.name(g) for i,g in enumerate(d.order))
            note.append("Panels use the same time and measurement scales ("+panel_names+").")
            if any(z["status"]!="used" for z in st):note.append("Shaded bands identify missing samples, without indicating duration.")
        if d.extra.get("gap_display")=="values":note.append("The rows below the plot distinguish measured values, missing readings (NA) and absent records (No row).")
        if d.extra.get("nested"):note.append("Nested symbols identify coincident observations. Size distinguishes the series.")
        elif d.extra.get("coincident_positions"):note.append("Some observations share the same time and value.")
        note.append(f"Of {len(st)} planned observations, {sum(z['status']=='used' for z in st)} have measured values." if "schedule" in s else f"The combined timeline contains {len(d.times)} distinct times.")
        for g in d.order:
            for code,desc in (("absent","absent rows"),("missing y","missing readings")):
                ts=[short(z["x"]) for z in st if z["group"]==g and z["status"]==code]
                if ts:note.append(f"{d.name(g)} has {desc} at "+", ".join(ts)+(" "+s["x_unit"] if s.get("x_unit") else "")+".")
        if "schedule" not in s:note.append("The displayed schedule is the union of recorded times. Entirely unrecorded times cannot be identified.")
        for g in d.order:
            vs=[z for z in st if z["group"]==g and z["y"] is not None]
            if vs:
                mx=max(z["y"] for z in vs)
                note.append(f"{d.name(g)} (n = {len(vs)} readings) peaked at {m(mx)} {unit} ("+s.get("xlabel",s["x"])+" = "+", ".join(short(z["x"]) for z in vs if z["y"]==mx)+(" "+s["x_unit"] if s.get("x_unit") else "")+").")
    elif k=="hist":
        note.append("Bins include the left edge and exclude the right, except for the final bin which includes both. Scale is "+s.get("scale","percent")+" within group.")
        note.append("Sample counts are "+", ".join(v(next(z for z in st if z["group"]==g)) for g in d.order)+".")
    elif k=="matrix":
        note.append(("Pearson correlations" if d.corr=="pearson" else "Spearman rank correlations")+" use complete records separately for each pair. The scale runs from −1 (orange) through 0 to +1 (blue). Each cell shows the coefficient and its own sample size. A grey cell with a dash indicates an undefined coefficient.")
        vals=[z for z in st if z["feature"]!=z["other"] and z["r"] is not None]
        if vals:
            z=max(vals,key=lambda z:abs(z["r"]))
            names=sorted({tuple(sorted((p["feature"],p["other"]))) for p in vals if abs(abs(p["r"])-abs(z["r"]))<=1e-12})
            how="shared the largest absolute correlation" if len(names)>1 else "showed the largest absolute correlation"
            note.append(f"{d.name(z['feature'])} and {d.name(z['other'])} {how} between distinct variables (coefficient {m(z['r'])}, n = {z['n']}).")
            if len(names)>1:note.append(f"The maximum occurred in {len(names)} distinct pairs.")
        if any(z["r"] is None for z in st):note.append("Dashes indicate undefined correlations.")
    if s.get("reference") is not None:note.append("The reference is "+str(s["reference"])+".")
    if d.method=="ci95" and any(z.get("low") is not None for z in st):note.append("Exact t coverage assumes normal sampling of "+("the differences." if k=="pair" else "each group."))
    if k=="mean" and d.method=="ci95" and sum(z.get("low") is not None for z in st)>1 and "overlap" not in s.get("limit","").lower():
        note.append("Overlap of these intervals does not test a difference between means.")
    exceptions=Counter(r["status"] for r in d.rows if r["status"]!="used")
    if exceptions:
        if k=="trend":
            lost=sum(n for status,n in exceptions.items() if status!="missing y")
            if lost:note.append(f"Input rows without a usable time or group were excluded ({lost} in total).")
        else:
            desc={"incomplete pair":"from incomplete pairs","pairwise available":"with incomplete features",
                  "missing y+x":"missing both coordinates","missing y":"missing the response","missing x":"missing the predictor",
                  "missing y+before":"missing both measurements","missing before":"missing the first measurement",
                  "missing group":"missing the group label"}
            if isinstance(s.get("group"),dict):desc["missing group"]="missing one or more grouping measurements"
            def condition(key,n):
                if key=="pairwise available":return f"{n} had incomplete features"
                return str(n)+(" were " if n!=1 else " was ")+desc.get(key,key)
            note.append(f"Of {len(d.rows)} input rows, "+series(condition(key,n) for key,n in sorted(exceptions.items()))+".")
    if k in ("dist","mean") and any(not z["n"] for z in st):
        note.append("Groups with no valid observations have no estimate.")
    if s.get("reference_column"):
        from reference import caption as ref_caption
        note.append(ref_caption(d))
    if isinstance(s.get("group"),dict):
        from strata import caption as group_caption
        note.append(group_caption(d))
    if s.get("peak_bins"):
        from histpeaks import caption as bin_caption
        note.append(bin_caption(d))
    note.extend([s.get("design",""),why,s.get("limit",""),"Source — "+s.get("source",s["input"]).rstrip(".")+"."])
    body=" ".join(dict.fromkeys(t.strip()+("" if t.strip().endswith((".","!","?","。")) else ".") for t in note if t.strip()))
    return "**"+label.rstrip(".")+".** "+body+"\n"
