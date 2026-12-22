"""Surface disagreements between sources separately from errors introduced in slides."""
from collections import Counter
import json,re
from evidence import numeric_fields,dec,clean
from quantities import half

TABLE=re.compile(r"(?:\btable\.?|表)\s*(s?\d+[a-z]?)(?![a-z0-9])",re.I)
CAPTION=re.compile(TABLE.pattern+r"(?:[.：:、]|(?=\s))",re.I)
DISCUSSION=re.compile(r"^\s*(?:shows?|showed|lists?|describes?|illustrates?|summari[sz]es?|gives?|compares?|presents?|reports?|provides?|contains?|demonstrates?|indicates?|reveals?|is|and|in)\b|^\s*(?:显示|列出|表明|所示|给出|中的)",re.I)

def table_context(page,slide,base,docs,log):
    """A literal row on the right page may belong to the wrong table."""
    if base is None or docs is None:return
    visible={n.lower() for s in slide["shapes"] for n in TABLE.findall(s.get("text",""))}
    cited={}
    for ref in page["sources"]:
        hit=TABLE.match(ref["quote"].strip())
        if hit and "row" not in ref:
            cited.setdefault((ref["file"],ref["page"]),set()).add(hit[1].lower())
    cache={}
    for i,a in enumerate(page["sources"]):
        if "row" not in a:continue
        key=a["file"],a["page"]
        label=a.get("label",a["row"])
        given=a.get("table_id",page.get("table_id"))
        direction=a.get("caption_position",page.get("caption_position"))
        if not given and len(cited.get(key,()))!=1:continue
        if given:
            requested=TABLE.fullmatch(str(given).strip())
            if not requested:
                log("sources","table_identifier","review",source=i,requested=given)
                continue
            wanted=requested[1].lower()
            if wanted not in cited.get(key,set()) or (visible and wanted not in visible):
                log("sources","table_citation","review",source=i,label=label,expected=wanted,
                    visible=sorted(visible),cited=sorted(cited.get(key,())))
        else:
            wanted=next(iter(cited[key]))
            if visible and not visible.intersection(cited[key]):
                log("sources","table_citation","review",source=i,label=label,expected=wanted,
                    visible=sorted(visible),cited=sorted(cited[key]))
        if key not in cache:
            lines=[clean(s) for s in docs[base/a["file"]][a["page"]-1].splitlines() if s.strip()]
            caps=[(j,m[1].lower()) for j,s in enumerate(lines)
                  if (m:=CAPTION.match(s)) and not DISCUSSION.match(s[m.end():])]
            cache[key]=lines,caps
        lines,caps=cache[key]
        if len(caps)<2 and not given:continue
        matches=[j for j,s in enumerate(lines) if s.startswith(clean(a["quote"]))]
        repeated=[j for j,s in enumerate(lines) if s.startswith(clean(a["row"])+" ")]
        if len(matches)!=1 or not caps:
            if given:log("sources","table_context_unknown","review",source=i,label=label,expected=wanted)
            continue
        idx=matches[0]
        before=[num for j,num in caps if j<idx]
        after=[num for j,num in caps if j>idx]
        explicit=direction in ("before","after")
        if not explicit:
            if len(repeated)<2:continue
            # Infer caption side only if repeated groups anchor an outer edge.
            above=repeated[-1]>caps[-1][0]
            below=repeated[0]<caps[0][0]
            if above==below:
                log("sources","table_context_unknown","review",source=i,label=label,expected=wanted)
                continue
            direction="before" if above else "after"
        adjacent=(before[-1:] if direction=="before" else after[:1])
        if adjacent!=[wanted]:
            level="conflict" if given and explicit and len(adjacent)==1 and len(set(n for _,n in caps))==len(caps) else "review"
            log("sources","table_context",level,source=i,label=label,expected=wanted,nearest=adjacent,
                caption_position=direction,explicit=bool(explicit),excerpt=a["quote"])
        elif given:
            log("sources","table_context","match",source=i,label=label,expected=wanted,
                caption_position=direction,basis="text extraction order, verify multi-column layouts visually")

def dispersion(page,base,docs,log):
    """Only use an adjacent explicit Variance row on the same cited page."""
    if docs is None or base is None:return
    seen=set()
    for i,a in enumerate(page["sources"]):
        if not re.fullmatch(r"(?:std\.?\s*deviation|standard deviation|标准差|sd)",a.get("row","").strip(),re.I):continue
        key=a["file"],a["page"],a["quote"]
        if key in seen:continue
        seen.add(key)
        text=docs[base/a["file"]][a["page"]-1]
        lines=[clean(t) for t in text.splitlines() if t.strip()]
        refs=[j for j,t in enumerate(lines[:-1]) if t==clean(a["quote"])]
        if len(refs)!=1:continue
        nxt=lines[refs[0]+1]
        if not re.match(r"^(?:variance\b|方差)\s*",nxt,re.I):continue
        sd=[dec(x) for x in numeric_fields(a["quote"])]
        var=[dec(x) for x in numeric_fields(nxt)]
        if len(sd)!=len(var) or not sd:continue
        mismatches=[]
        for j,(x,y) in enumerate(zip(sd,var),1):
            if max(0,x-half(x))**2>y+half(y) or (x+half(x))**2<y-half(y):
                mismatches.append(dict(index=j,sd=str(x),squared=str(x*x),variance=str(y)))
        if mismatches:
            log("sources","source_dispersion","review",source=i,adjacent=nxt,mismatches=mismatches,
                reason="compare SD squared with variance, verify same units, convention, population and alignment")

ACTIONS={
    "table_context":"核对同页各表的题注位置、样本、测试条件和行名。确认提取顺序与原页一致。",
    "table_citation":"对照投影上的表号、原文表题与数据行标注的表号。",
    "source_relative_error":"按行核实分母、列序和精度。保留原值，复算值另列，不能自行认定作者笔误。",
    "source_dispersion":"核对相邻行含义与单位，查清标准差与方差是否使用相同的样本和分母。",
    "source_bound":"查原文上限的适用范围，逐一说明超出阈值的组别。避免把局部结论扩展到全部条件。",
    "spread_value":"核对 ± 两侧的数字、实验条件与单位。",
    "compound_unit":"同时核对分子和分母，换算单位时须同步换算数值和容差。",
    "header_order":"逐列对照论文表头与行内数字序号。不能用同一份错误映射自证正确。",
    "recomputed_error":"使用指定行和实测分母复算。原表值和派生值应分开标注。",
    "universal_bound":"逐个回查反例的范围与分组。调整标题或讲稿中的全称断言。",
    "scoped_direction":"同一条件、同一指标下核对比较方向。需要时补全组别前缀。",
    "image_caption":"打开原页对照图注、邻图和分图，不能仅根据图片文件名判断。",
    "image_origin":"核实 PDF 页码、内嵌图片和图号。重编码、裁图或重复图像需人工比对。",
    "statistic_definition":"区分样本离散度、估计量的标准误和置信区间，检查备注中的解释。",
    "inference_limit":"核对显著性检验、样本和适用范围。没有统计证据时只陈述数值差异。"
}

def summarize(plan,tracked):
    entries={}
    for t in tracked:
        if t["status"] not in ("review","conflict"):continue
        p=plan["pages"][t["slide"]-1]
        kind=t["test"]
        source=kind.startswith("source_")
        index=t.get("source")
        if t["object"].startswith("source:"):index=int(t["object"].split(":")[1])
        refs=[p["sources"][index]] if type(index)==int else p["sources"]
        where=sorted({(s["file"],s["page"]) for s in refs})
        detail={k:v for k,v in t.items() if k not in ("object","source","status","slide","test")}
        key=json.dumps([kind,t["status"],where,detail] if source else t,sort_keys=True)
        if key not in entries:
            entries[key]=dict(kind=kind,status=t["status"],category="paper" if source else "presentation",
                locations=[],pages=where,detail=detail,action=ACTIONS.get(kind,"回到证据页核实原句、数值和条件。"))
        entries[key]["locations"].append(dict(slide=t["slide"],object=t["object"],source_index=index))
    return dict(counts=Counter(x["category"]+"_"+x["status"] for x in entries.values()),
                checks=Counter(t["status"] for t in tracked),findings=list(entries.values()),
                scope="Counts cover recorded checks only. Inspect unparsed fields, raw images and output PDF separately. Source index is zero based within each slide.")
