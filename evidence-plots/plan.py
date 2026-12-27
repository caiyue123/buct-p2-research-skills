"""Read-only data and contract rehearsal. The script never guesses a reference group or unit."""
import json,re
from collections import Counter,defaultdict
from records import Data,need,safe
import bindings

def advice(d):
    s=d.s
    k=d.kind
    zh=s.get("lang")=="zh"
    say=lambda en,cn:cn if zh else en
    tips=[]
    from brief import design_review
    design_note=design_review(s,d.constant_group)
    if design_note:tips.append(design_note)
    used=[r for r in d.rows if r["status"]=="used"]
    stats=d.stats
    fields=[key for key in ("x","y","before","group","subject","stage","unit","x_unit","cutoff","success","failure") if key in s]
    a=dict(fields={key:s[key] for key in fields},rows=len(d.rows),states=dict(Counter(r['status'] for r in d.rows)),
           groups=len(d.order),notes=tips)
    if d.constant_group:
        a["constant_group"]=d.constant_group
        tips.append(say("All records have the same group. The requested table omits group, so the single sample is reported once.",
                        "全部原始行只有一个相同的非空组别。按所选的无分组表头，仅报告该样本一次。"))
    if any(key not in s for key in ("source","design","limit")):
        tips.append(say("Check provenance, the unit of observation and interpretation limits (source, design, limit).",
                        "请核对数据来源、观察单位及解释边界，分别写在 source、design 和 limit。"))
    if k in ("dist","mean","pair","forest","contrast","hist","trend","relation","sensitivity") and "unit" not in s:
        tips.append(say("Measurement unit absent. Check the dictionary. Mark unknown explicitly.", "测量单位未提供。请查字典，无法确认时明示未知。"))
    if k in ("trend","relation","sensitivity") and "x_unit" not in s:
        tips.append(say("Check x_unit separately.", "横轴单位 x_unit 需要单独核对。"))
    if k in ("dist","mean","contrast","relation","rate"):
        a["n_range"]=[min(z["n"] for z in stats),max(z["n"] for z in stats)]
        if k=="relation" and "group" in s:a["n_range"]=[min(z["n"] for z in stats[1:]),max(z["n"] for z in stats[1:])]
    if k=="relation":
        from records import pair_extent
        a["complete_pair_ranges"]=pair_extent(d)
        if any(z["n"]==0 for z in stats):
            tips.append(say("Retain planned groups with n = 0. There is no estimate.", "保留计划空组。n 为零时没有估计值。"))
        if s.get("error") in ("se","ci95") or d.method=="ci95":
            tips.append(say("Check the independent unit behind n and any shared subjects or batches.","核对 n 对应的独立单位以及是否存在重复受试者或共同批次。"))
    if k in ("dist","mean","contrast"):
        tied=Counter((r["group"],r["y"]) for r in used)
        a["largest_tie"]=max(tied.values(),default=0)
        if a["largest_tie"]>1 and k=="dist" and not s.get("modes"):
            tips.append(say("If repeated values are central to the question, modes:true preserves tied peaks and counts.",
                            "若关注同值重复，可用 modes:true 同时标出并列众数与频数。"))
        if k=="mean" and not s.get("raw"):
            tips.append(say("If individual readings matter, use raw:true. A direct difference needs an explicit control and contrast.",
                            "需要展示个体差异时加 raw:true。直接计算组间差时应指定参照和 contrast。"))
        if k=="contrast":
            from comparisons import contrasts
            a["differences"]=[dict(test=g,reference=b) for _,b,g in contrasts(d)]
            if d.method=="ci95" and any(z["control"] is not None and z["low"] is None for z in stats):
                tips.append(say("An interval cannot be estimated. Check interval_status.", "至少一个区间无定义，查看 interval_status。"))
    if k=="rate":
        valid=[z for z in stats if z["n"]]
        if "cutoff" not in s:
            event,other=str(s["success"]),str(s["failure"])
            counts=Counter((r["group"],d.raw[r["row"]-1][s["y"]]) for r in used)
            groups=[]
            for z in stats:
                g=z["group"]
                hits,rest=counts[g,event],counts[g,other]
                need(hits==z["hits"] and hits+rest==z["n"],"Raw outcomes differ from the proposed numerator or denominator")
                groups.append(dict(group=g,event=hits,other=rest,n=z["n"],missing=z["total"]-z["n"]))
            a["event_check"]=dict(column=s["y"],event_code=event,other_code=other,groups=groups[:18],omitted=max(0,len(groups)-18))
            tips.append(say(f"The numerator counts {s['y']} = {event}. The denominator includes both {event} and {other}. Check this direction against the question, especially for adverse events.",
                            f"分子只数 {s['y']} = {event}，分母包含 {event} 和 {other}。请对照问题确认要数的事件，尤其注意不良结局。"))
        for key in ("hits","pct"):
            a["max_"+key]=[z["group"] for z in valid if z[key]==max(r[key] for r in valid)]
        if valid and (all(z["hits"]==0 for z in valid) or all(z["hits"]==z["n"] for z in valid)):
            a["events_total"]=sum(z["hits"] for z in valid)
            a["eligible_total"]=sum(z["n"] for z in valid)
            tips.append(say("Every eligible record has the same outcome. Verify the units, measurement conditions and cutoff. If panels are optional, report the common fraction in the caption and show the raw distribution when available.",
                            "所有有效记录的判定相同。复核单位、测量条件和界值。若不强制画排名，可在图注报总数与分母，主图留给可用的原始分布。"))
        if a["max_hits"]!=a["max_pct"]:
            tips.append(say("Count and percentage have different leaders. Preserve both denominators and all ties.",
                            "事件数与比例的最高组不同。保留分母和全部并列值。"))
            if not s.get("raw") and not s.get("compare_counts"):
                tips.append(say("For both rankings use compare_counts:true at 183 mm or raw:true with a given cutoff.",
                                "需要两种排名时双栏加 compare_counts:true，有数值界值时可加 raw:true。"))
    if k=="relation":
        tips.append(say("An association across records does not by itself establish cause or change within the same unit. Check whether the study followed units over time.",
                        "记录间的相关本身不能证明因果关系或同一对象的变化。请核对是否跟踪了相同对象。"))
        seen=defaultdict(set)
        for r in used:seen[r["x"],r["y"]].add(r["group"])
        a["positions"]=len(seen)
        a["shared_positions"]=sum(len(t)>1 for t in seen.values())
        frequency=Counter((r["x"],r["y"]) for r in used)
        a["repeated_positions"]=sum(v>1 for v in frequency.values())
        a["max_coincident"]=max(frequency.values(),default=0)
        if s.get("leave_one_out") and a["max_coincident"]>8:
            tips.append(say("The size key stops at eight. Keep positions.csv to distinguish counts beyond the cap.",
                            "符号大小在八条封顶。保留 positions.csv，查明超过八条的实际数量。"))
        if len(seen)<len(used):
            tips.append(say("Coincident pairs occur. Count every pair. Show multiplicity or use separate facets where possible.",
                            "存在同坐标记录。保留每对观测，标明重合次数或按组分面。"))
        if stats[0]["r"] and any(z["r"] and stats[0]["r"]*z["r"]<0 for z in stats[1:]):
            tips.append(say("At least one within-group sign differs from the pooled sign. Show them on the same scale.",
                            "至少一组与合并相关方向相反，请在共同量尺上对照。"))
        if s.get("leave_one_out"):
            a["sign_reversals"]={z["group"]:len(z["reversals"]) for z in stats}
            a["undefined_deletions"]={z["group"]:z["undefined"] for z in stats}
    if k=="matrix":
        a["pair_counts"]=sorted(set(z["n"] for z in stats if z["feature"]!=z["other"]))
        a["undefined_cells"]=sum(z["r"] is None for z in stats)
    if k=="profile":
        from profiles import summary
        a["paired_summary"]={k:v for k,v in summary(d).items() if k!="rows"}
        a["missing_pairs"]=sum(z["delta"] is None for z in d.stats)
    if k in ("trend","profile") and "schedule" not in s:
        tips.append(say("Only recorded time points are known. Provide schedule to mark completely absent times.",
                        "仅知道记录中的时点。若存在未落表的计划时点，请提供 schedule。"))
    if d.extra.get("rounding_review"):
        tips.append(say("Rounding may change comparisons. Check digits or rescale.", "取舍小数可能改变比较。核对 digits 或单位。"))
    if k in ("rate","dist","mean","contrast","forest","relation") and len(d.order)<=18:
        a["order"]=d.order
    return a

def check(job,src):
    from make import settings,options,validate,selected_columns,versions,extrema,pointer,contract
    from render import width
    from legends import reason
    src=src.resolve()
    _,cfg,exact,_,case,changes=settings(job,src)
    report=dict(stage="plan",case_id=case.get("case_id"),libraries=versions(),figures={},errors={},
                literal_fields=bindings.pending(cfg.get("result",{})))
    env={}
    report["resolved_options"]=changes
    future={"rerun.py","job.json","evidence.json","audit.md","report.md"}
    base=bindings.blank(case)
    if "mirrors" in cfg:
        try:
            from mirrors import attach
            required,changed=attach(cfg,src,base)
            future.update(("reconciliation.md","reconciliation.json"))
            report["source_checks"]=base["source_checks"]
            if required:report["errors"]["source_comparison"]="Required agreement failed in comparisons "+str(required)
        except Exception as e:report["errors"]["source_comparison"]=str(e)
    for name,s in cfg["figures"].items():
        try:
            s=options(name,s,case,exact,src)
            from brief import page_width
            s,print_note=page_width(s,case,len(cfg["figures"])==1)
            validate(s,src)
            d=Data(s,src)
            s=d.s
            cols,_=selected_columns(d)
            view=advice(d)
            if print_note:view["notes"].append(print_note)
            view.update(kind=d.kind,width_mm=width(d),digits=d.s["digits"],columns=cols or list(dict.fromkeys(k for z in d.stats for k in z)))
            view["why"]=s.get("reason",reason(d))
            report["figures"][name]=view
            optional={"pairs":d.kind=="pair","omissions":hasattr(d,"deletions"),"positions":hasattr(d,"locations"),"tiff":s.get("tiff")}
            from occupancy import propose
            density=propose(d)
            optional["occupancy"]=bool(density)
            optional["cells"]=d.kind=="matrix"
            if density:view["occupancy"]=density
            paths={k:f"{name}/{file}" for k,file in bindings.ART.items() if optional.get(k,True)}
            future.update(paths.values())
            base["figures"][name]=paths
            base["sources"].append(dict(input=s["input"],records=len(d.raw),sha256=d.hash,states=view["states"],source=s.get("source",s["input"])))
            if s.get("limit"):base["limitations"].append(s["limit"])
            base["uncertainty"].append(s.get("interval",s.get("error","ci95" if d.kind=="mean" else "descriptive only")))
            base["findings"][name]=dict(text="[unrendered]",stats=paths["stats"],calculations=paths["calculations"])
            future_meta=dict(kind=d.kind,reading="[unrendered]",alternative="[unrendered]",reason=view["why"],mapping=view["fields"],
                             uncertainty=base["uncertainty"][-1],export={"width_mm":width(d),"png_dpi":s.get("dpi",600)},rows=len(d.rows),
                             states=view["states"],design=s.get("design",""),scope=s.get("limit",""),source=s.get("source",s["input"]))
            base["findings"][name].update(future_meta)
            env[name]=dict(**paths,**extrema(d.stats,s),rows=d.stats,text="[unrendered]",states=view["states"],reason=view["why"],n_input=len(d.rows),
                           kind=d.kind,reading="[unrendered]",decision=future_meta,alternative="[unrendered]",mapping=view["fields"],
                           export=future_meta["export"],uncertainty=future_meta["uncertainty"],n_rows=len(d.rows))
        except Exception as e:report["errors"][name]=f"{type(e).__name__}: {e}"
    try:
        from pathlib import PurePosixPath
        for alias,request in cfg.get("aliases",{}).items():
            orig=pointer(request,env)
            target=PurePosixPath(alias)
            need(orig in future and not target.is_absolute() and ".." not in target.parts and target.parts[0]!="engine" and
                 not re.search(r"[\\:]",alias) and alias not in future and target.suffix==PurePosixPath(orig).suffix,"Bad alias "+alias)
            future.add(alias)
        result=bindings.resolve(cfg,base,env,pointer,case)
        report["contract_notes"]=contract(None,case,result,future)
        report["result_keys"]=list(result)
    except Exception as e:report["errors"]["contract"]=str(e)
    print(json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2))
    return 2 if report["errors"] else 0
