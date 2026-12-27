"""Compose figure-specific decisions and a portable reading copy. Keep numbers bound.
The input contract is authoritative. Never fill an unknown field with placeholder data.
"""
from records import fmt,short

ALTERNATIVES={
    "dist":("A mean bar would hide unequal spread and tied observations.","均值柱会遮住组内离散和重复测量值。"),
    "mean":("A bar would put more emphasis on area than on the point estimate and its uncertainty.","均值柱占用的面积会分散对估计位置与区间的注意力。"),
    "contrast":("Separate group intervals do not give the uncertainty of a difference.","各组各自的区间不能代替组间差的不确定性。"),
    "relation":("A line through separate observations can suggest an individual trajectory. Association alone establishes neither change within a unit nor causation.","把不同记录连起来容易让人误以为是同一对象的轨迹。相关本身不能证明个体变化或因果关系。"),
    "rate":("Counts alone hide unequal denominators.","只画事件数会隐藏分母差异。"),
    "pair":("Separate stage means discard the matching of individual units.","只比较两期均值会丢失配对关系。"),
    "matrix":("A single pooled coefficient cannot show pair-specific availability.","单个总体相关系数无法交代每对变量的有效样本差异。"),
    "forest":("A ranking without intervals would hide precision and the reference comparison.","仅排点估计的名次会遗漏区间与参照值的关系。"),
    "trend":("Equally spaced categories can distort elapsed time.","把时间当等距分类会歪曲时间跨度。"),
    "profile":("Two marginal intervals cannot be subtracted to obtain an interval for the change.","两条边际区间相减不能给出差值区间。"),
    "hist":("A smooth curve depends on bandwidth and can obscure exact boundary counts.","平滑曲线依赖带宽，不能准确表达箱界及计数。"),
    "sensitivity":("A single coefficient can hide dependence on an influential observation.","只报告全样本系数可能掩盖单条记录的影响。")
}
def summary(s,z,stats,cap):
    """Read actual results, without ranking a pooled sample against its subgroups."""
    k=z["kind"]
    zh=s.get("lang")=="zh"
    tr=lambda en,cn:cn if zh else en
    label=lambda g:str(s.get("labels",{}).get(g,g))
    nfmt=lambda v:tr("undefined","无定义") if v is None else fmt(v,z["layout"]["display_digits"]).replace("-","−")
    unit=s.get("unit")
    suf=" "+unit if unit and unit not in ("unit not reported","unknown","单位未注明") else ""
    tokens=[]
    if k in ("dist","mean"):
        field="median" if k=="dist" else "mean"
        key=tr(field,"中位数" if field=="median" else "均值")
        subset=stats
        if len(stats)>8:
            live=[r for r in stats if r["n"]]
            levels=sorted({r[field] for r in live})
            subset=[r for r in live if r[field] in (levels[0],levels[-1])][:6]
            tokens.append(tr("Selected groups at the extremes, see the table for all groups","以下节选高低两端的组，全部组别见数表"))
        for r in subset:
            info=label(r["group"])+" (n = "+str(r["n"])+")  "+key+" "+nfmt(r[field])+(suf if r[field] is not None else "")
            if k=="dist" and s.get("modes") and r["modes"]:
                info+="  "+tr("modes","众数")+" "+", ".join(short(v)+" × "+str(r["frequency"]) for v in r["modes"][:6])
                if len(r["modes"])>6:info+=" "+tr("(first six shown)","（仅列前六个）")
            if k=="mean" and r.get("low") is not None:
                info+="  "+{"ci95":"95% t CI","se":"± SE","sd":"± SD"}.get(s.get("error","ci95"),"")+" ["+nfmt(r["low"])+", "+nfmt(r["high"])+"]"
            tokens.append(info)
    if k=="relation":
        key="Pearson r" if s.get("corr","pearson")=="pearson" else "Spearman ρ"
        for j,r in enumerate(stats):
            group=tr("Pooled","总体") if j==0 and "group" in s else label(r["group"])
            t=group+" (n = "+str(r["n"])+")  "+key+" = "+nfmt(r["r"])
            if s.get("leave_one_out"):
                t+="  "+tr("leave-one-out","逐一留出")+" ["+nfmt(r["loo_min"])+", "+nfmt(r["loo_max"])+"]"
                if r["undefined"]:t+="  "+tr("undefined","无定义")+" × "+str(r["undefined"])
            tokens.append(t)
        if "occupancy" in z["layout"]:
            from occupancy import location
            g=z["layout"]["occupancy"]
            tokens.append(tr(f'{g["positions"]} distinct coordinates',f'{g["positions"]} 个不同坐标'))
            tokens.append(location(s,g))
    if k=="rate" and len(stats)<=10:
        for r in stats:
            tokens.append(label(r["group"])+"  "+str(r["hits"])+"/"+str(r["n"])+"  "+nfmt(r["pct"])+("%" if r["pct"] is not None else ""))
        valid=[r for r in stats if r["n"]]
        if valid and len(valid)>1:
            for key,word in [("hits",tr("Most events","事件数最多")),("pct",tr("Highest rate","比例最高"))]:
                top=max(r[key] for r in valid)
                tokens.append(word+"  "+", ".join(label(r["group"]) for r in valid if r[key]==top))
    if k=="contrast":
        for r in stats:
            if r["control"] is None:continue
            t=label(r["group"])+" − "+label(r["control"])+"  "+tr(s.get("center","mean"),"中位数" if s.get("center")=="median" else "均值")+" Δ = "+nfmt(r["delta"])
            if r["delta"] is not None:t+=suf
            if s.get("error")=="ci95":
                t+="  95% Welch CI ["+nfmt(r["low"])+", "+nfmt(r["high"])+"]" if r["low"] is not None else "  "+tr("CI unavailable","区间不可估")
            tokens.append(t)
    if k=="pair":
        r=stats[0]
        tokens.append(tr("Complete pairs","完整配对")+" n = "+str(r["n"])+"  "+tr("mean change","平均变化")+" "+nfmt(r["mean"])+suf)
        tokens.append(tr("Positive / zero / negative","增加 / 不变 / 减少")+"  "+" / ".join(str(r[f]) for f in ("positive","zero","negative")))
    return " · ".join(tokens) if tokens else cap.strip().replace("**","")

def decision(s,z,stats,cap):
    zh=s.get("lang")=="zh"
    k=z["kind"]
    scales=[]
    for a in z["layout"].get("read_axes",[]):
        scales.append(dict(panel=a["panel"],axis=a["dim"],scale=a["scale"]))
    paper=z["checks"]["pdf"]
    picture=dict(width_mm=round(z["layout"]["width_mm"],3),height_mm=round(z["layout"]["height_mm"],3),
                 png_dpi=round(z["checks"]["png"]["dpi"],2),pdf_inspected=paper["checked"],
                 font=z["layout"].get("font"),pdf_min_pt=paper.get("min_pt"),pdf_max_pt=paper.get("max_pt"))
    fields={k:s[k] for k in ("input","table","sheet","key","row_key","group","group_label","labels","x","xlabel","x_unit","y","ylabel","unit","features","before","subject","stage","stages","schedule","reference","cutoff","control","blocks","center","error","interval","success","failure") if k in s}
    result=summary(s,z,stats,cap)
    alt=ALTERNATIVES[k][zh]
    method=s.get("error","ci95" if k=="mean" else "none")
    uncertainty={"ci95":("Welch t 95% CI" if k=="contrast" else "Student t 95% CI"),
                 "none":("描述性统计" if zh else "descriptive"),"sd":"±1 sample SD","se":"±1 SE"}[method]
    if s.get("leave_one_out") or k=="sensitivity":uncertainty="逐条留出范围（非置信区间）" if zh else "Leave-one-out range, not a confidence interval"
    if k=="forest":uncertainty=" / ".join(str(s[t]) for t in ("interval","outer_interval") if t in s)
    if k=="profile":uncertainty=s.get("interval","Supplied marginal limits" if "low" in s else uncertainty)
    return dict(kind=k,lang=s.get("lang","en"),reading=result,alternative=alt,reason=z["reason"],mapping=fields,scales=scales,
                uncertainty=uncertainty,design=s.get("design",""),scope=s.get("limit",""),export=picture,
                rows=z["records"],states=z["states"],notes=z["review"],source=z["source"])

def decorate(base,name,s,z,stats,cap):
    item=decision(s,z,stats,cap)
    target=base["findings"][name]
    target.update(item)
    base["uncertainty"][-1]=item["uncertainty"]
    return dict(reading=item["reading"],decision=item,alternative=item["alternative"],mapping=item["mapping"],export=item["export"],
                uncertainty=item["uncertainty"],kind=item["kind"],n_rows=z["records"])

def markdown(base):
    data=base["findings"]
    zh=bool(data) and all(v["lang"]=="zh" for v in data.values())
    t=lambda x,y:y if zh else x
    parts=["# "+t("Figure report","图件与读数"),"",t("Input","输入")+"  "+str(base["case_id"] or "—")+"  ·  "+str(base["status"]),"",
           t("[Rebuild](rerun.py) · [Settings](job.json) · [Checks](audit.md) · [File and source information](evidence.json)",
             "[复画程序](rerun.py) · [配置](job.json) · [成品检查](audit.md) · [文件和数据来源](evidence.json)"),""]
    if "source_checks" in base:
        parts+=[t("[Compare sources by key](reconciliation.md)","[来源逐键核对](reconciliation.md)"),""]
    for i,(name,v) in enumerate(data.items(),1):
        p=base["figures"][name];e=v["export"]
        title=v["text"].split("**")[1] if v["text"].startswith("**") else name
        parts+=["## "+str(i)+". "+title.strip().rstrip("。."),"","!["+name+"]("+name+"/preview.png)","",
                "**"+t("Reading","读数")+"**  "+v["reading"],"",
                " · ".join("["+label+"]("+p[f]+")" for label,f in [("PDF","pdf"),("SVG","svg"),("PNG","png"),(t("Caption","图注"),"caption"),
                      (t("Data","数表"),"table"),(t("Check a mark","点图查原行"),"inspect"),(t("Row ledger","逐行去向"),"records"),(t("Checks","检查"),"check")]),"",
                str(v["reason"])+" "+v["alternative"],"",
                t("Input","输入")+"  "+v["source"]+" · "+str(v["rows"])+" "+t("records","行")+" · "+
                " / ".join(f"{k} {n}" for k,n in v["states"].items()),"",
                " · ".join(x for x in (v["design"],v["uncertainty"],v["scope"]) if x),"",
                f'{e["width_mm"]:.2f} × {e["height_mm"]:.2f} mm · PNG {e["png_dpi"]:.0f} dpi · {e["font"]} · '+
                (f'PDF {e["pdf_min_pt"]:.1f}–{e["pdf_max_pt"]:.1f} pt' if e["pdf_inspected"] else t("PDF not inspected","未检查 PDF")),""]
        for note in v["notes"]:parts.extend(["> "+note,""])
    if base.get("limitations"):
        parts+=["## "+t("Scope and open issues","边界与待核项"),""]
        parts+=["- "+str(lim) for lim in dict.fromkeys(base["limitations"])]
    return "\n".join(parts).rstrip()+"\n"

def names(spec):
    if isinstance(spec,list):
        return {k if type(k)==str else k.get("name",k.get("key")):k for k in spec if type(k) in (str,dict)}
    if not isinstance(spec,dict):return {}
    if isinstance(spec.get("properties"),dict):
        return {k:spec["properties"].get(k) for k in spec.get("required",list(spec["properties"])) if isinstance(k,str)}
    if isinstance(spec.get("required"),list) and all(isinstance(k,str) for k in spec["required"]):
        return {k:None for k in spec["required"]}
    return spec

def auto(case,base,ref):
    """Bind literal, unambiguous single-figure results. No label-based guessing of quantities."""
    spec=case.get("output_contract",{})
    keys=names(spec)
    result=dict(base)
    one=next(iter(ref.values())) if len(ref)==1 else {}
    paths={"figure":"pdf","pdf":"pdf","png":"png","preview":"png","svg":"svg","chart":"pdf","table":"table",
        "figure_pdf":"pdf","figure_png":"png","figure_svg":"svg","figure_path":"pdf","plot_path":"pdf",
        "caption_path":"caption","table_path":"table","source_data":"source","statistics_path":"stats"}
    for k,rule in keys.items():
        if k in result:continue
        kind=rule.get("type") if isinstance(rule,dict) else rule
        if k in ("report","report_path"):result[k]="report.md"
        elif k in ("script","code_path","reproduce"):result[k]="rerun.py"
        elif k in ("quality_checks","audit_path") and kind in ("file","path","artifact"):result[k]="audit.md"
        elif one:
            if k in paths and kind not in ("array","object","integer","number"):result[k]=one[paths[k]]
            elif k=="caption":result[k]=one["text"].strip() if kind=="string" else one["caption"]
            elif k in ("insight","main_finding","finding","summary") and kind=="string":result[k]=one["reading"]
            elif k=="caption_text":result[k]=one["text"].strip()
            elif k=="chart_type":result[k]=one["kind"]
            elif k in ("rationale","reason"):result[k]=one["reason"]
            elif k in ("data","statistics") and kind=="array":result[k]=one["rows"]
    if isinstance(spec,dict) and spec.get("additionalProperties") is False and isinstance(spec.get("properties"),dict):
        result={k:v for k,v in result.items() if k in spec["properties"] or k in ("case_id","status")}
    return result
