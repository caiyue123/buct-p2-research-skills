"""Check individual projections of cited facts. Untested text stays visible as such."""
import io
import re
from collections import defaultdict
from decimal import Decimal

NUM=r"[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[Ee][+-]?\d+)?"
VAL=re.compile(r"(?<![A-Za-z0-9_.])("+NUM+r")(?!\d)")
PAIR=re.compile(r"(?:^|[;；。！？\n,，]|\.\s+)\s*([^;；。！？\n:：=,，]{1,66}?)\s*(?:[:：=]|为|是|\bis\b|\bwas\b)\s*("+NUM+r")\s*(%|％|‰|°C|[A-Za-zµμ]+(?:/[A-Za-zµμ]+)?)?",re.I)
ERRATA=re.compile(r"\b(corrigendum|erratum|correction to|corrected (?:value|from|to)|revised value)\b|勘误|更正为|更正声明",re.I)

# Equal-width OCR substitutions only. Keep subscripts, exponents, decimal
# precision, signs and the original source quotations intact.
_WIDTH={ord(c):ord(c)-0xfee0 for c in '０１２３４５６７８９．＋－％／' +
        ''.join(chr(n) for n in (*range(0xff21,0xff3b), *range(0xff41,0xff5b)))}
def numeric_text(s):
    return str(s).translate(_WIDTH)

def numeric_fields(s):
    return VAL.findall(numeric_text(s))

def dec(x):
    return Decimal(numeric_text(x).replace(",","").replace("−","-"))

def clean(s):
    return " ".join(str(s).casefold().split())

def unit(u):
    return numeric_text(u or "").replace("℃","°C").replace("μ","µ").strip()

def axis(s):
    m=re.search(r"[（(]([^()（）]+)[）)]\s*$",s)
    return unit(m[1]) if m else ""

def pairs(text):
    text=numeric_text(text).replace("℃","°C")
    for m in PAIR.finditer(text):
        if re.match(r"\s*(±|\+/-)",text[m.end():]):continue
        yield clean(re.split(r"\.\s+",m[1])[-1]),dec(m[2]),unit(m[3])

def source_data(page):
    """Explicit row label + ordinal means only literal numeric fields AFTER the row label."""
    facts=defaultdict(set)
    scoped=defaultdict(set)
    locations=[]
    problems=[]
    title=clean(page["claim"])
    for i,a in enumerate(page["sources"]):
        quote=a["quote"]
        if "row" in a:
            row=a["row"]
            txt=re.sub(r"\s+"," ",quote).strip()
            if not txt.startswith(row) or not row.strip() or not a.get("columns"):
                problems.append(("row_locator",quote))
                continue
            nums=list(VAL.finditer(numeric_text(txt[len(row):])))
            for col in a["columns"]:
                ix=col["index"]
                if type(ix)!=int or not 1<=ix<=len(nums):
                    problems.append(("row_index",str(col)))
                    continue
                k=clean(a.get("label",row))
                met=clean(col["metric"])
                val=dec(nums[ix-1][1])
                u=unit(col.get("unit"))
                facts[k,met].add((val,u))
                locations.append(dict(source=i,row=row,label=k,metric=met,column=ix,value=str(val),unit=u,
                                      basis="literal number, column and unit assigned by author"))
            continue
        # A short, isolated section heading can qualify multiple following observations.
        heading=""
        for line in quote.splitlines():
            ps=list(pairs(line))
            if not ps and re.fullmatch(r"[\w -]{2,35}[.:：。]?",line.strip()):
                heading=clean(line).strip(".:：。")
            for k,v,u in ps:
                facts[k,""].add((v,u))
                if heading:
                    scoped[heading,k].add((v,u))
                locations.append(dict(source=i,row=k,label=k,metric="",value=str(v),unit=u,condition=heading))
    chosen=clean(page.get("scope",""))
    opts={h for h,k in scoped if h and re.search(r"(?<!\w)"+re.escape(h)+r"(?!\w)",title)}
    if not chosen and len(opts)==1:
        chosen=opts.pop()
    if chosen:
        if scoped and chosen not in {h for h,k in scoped}:
            problems.append(("scope_unknown",chosen))
        for (h,k),vs in scoped.items():
            if h==chosen:
                facts[k,""]=vs
        if opts and chosen not in opts:
            problems.append(("scope_mismatch",chosen))
    return facts,locations,problems,chosen

def probability_cells(sources):
    """Find possible P columns, never assume two tests share one significance value.
    Use a nearby header and an aligned numeric row within the cited page. A flattened
    table may drop trailing blank cells, so candidates always require verification.
    """
    headers=[]
    for s in sources:
        for j,line in enumerate(s['quote'].splitlines()):
            cols=clean(numeric_text(line)).split()
            at=[i for i,c in enumerate(cols) if c in ('p','p-value','pvalue','p值')]
            if len(at)!=1 or not at[0]:continue
            # A multi-line quotation can be flattened to one string. Require actual
            # neighbouring statistic column names, not a sentence defining the terms.
            i=at[0];stats=('se','s.e.','df','t','z','f','χ²','vif','estimate','n','sd','statistic')
            if cols[i-1] not in stats:continue
            if i<len(cols)-1 and (i<2 or cols[i-2] not in stats) and cols[i+1]!='vif':continue
            rest=cols[i+1:i+2] if cols[i+1:i+2]==['vif'] else []
            start=(s.get('lines') or [None])[0]
            headers.append((s.get('page'),start+j if start else None,rest))
    out=defaultdict(list)
    # An article can also have an inline test described as “a P value of …”.
    # Equality is not inferred from a bound or from an unrelated decimal in prose.
    direct=re.compile(r'(?i)(?<![A-Za-z0-9])p(?:[ \t‐‑-]*value|[ \t]*值)\s*(?:of\b|is\b|was\b|为|是|[=:：])\s*('+NUM+r')(?![\d%％]|[.]\d|[ \t]*[×±%％])')
    for s in sources:
        for j,line in enumerate(s['quote'].splitlines()):
            for hit in direct.finditer(numeric_text(line)):
                x=dec(hit[1])
                if not 0<=x<=1:continue
                start=(s.get('lines') or [None])[0]
                span=s.get('lines') or []
                joined=len(span)==2 and span[-1]>span[0] and '\n' not in s['quote']
                rec=dict(page=s.get('page'),line=None if joined else start+j if start else None,
                         excerpt=line[max(0,hit.start()-70):hit.end()+70].strip(),kind='prose')
                if joined:rec['span']=span
                if rec not in out[x]:out[x].append(rec)
    for pg,n,after in headers:
        for s in sources:
            if s.get('page')!=pg:continue
            for j,line in enumerate(s['quote'].splitlines()):
                start=(s.get('lines') or [None])[0]
                loc=start+j if start else None
                if n and loc and not n<loc<=n+28:continue
                a=numeric_text(line).split()
                values=[]
                for token in reversed(a):
                    if not re.fullmatch(NUM,token):break
                    values.insert(0,dec(token))
                if len(values)<3:continue
                offset=-2 if after and values[-1]>=1 and len(values)>3 else -1
                x=values[offset]
                if 0<=x<=1:
                    rec=dict(page=pg,line=loc,excerpt=line.strip()[:170])
                    if rec not in out[x]:out[x].append(rec)
    return out

def inspect_page(page,slide,base=None,cache=None,docs=None):
    facts,rows,problems,scope=source_data(page)
    probability=None
    out=[]
    def log(obj,code,status,**details):
        out.append(dict(object=str(obj),test=code,status=status,**details))
    for code,detail in problems:
        log("sources",code,"review",excerpt=detail)
    def expected(label,metric):
        k=clean(label)
        candidates=[m for a,m in facts if a==k]
        if (k,clean(metric)) in facts:
            return facts[k,clean(metric)]
        if "" in candidates:
            return facts[k,""]
        if not metric and len(candidates)==1:
            return facts[k,candidates[0]]
        return set()
    def compare(obj,label,v,u,metric="",kind="pair"):
        target=expected(label,metric)
        if (kind in ("table","chart") and (clean(label),"") in facts and
                metric and page.get("comparison_metric") and clean(metric)!=clean(page["comparison_metric"])):
            log(obj,"metric_mismatch","review",label=label,observed=metric,expected=page["comparison_metric"])
            return
        nonlocal probability
        u=unit(u)
        possible={x for x,uv in target if not uv or not u or u==uv}
        if kind=="pair" and not u and clean(label) in ("p","p-value","p value","p值","p 值"):
            if probability is None:probability=probability_cells(page['sources'])
            if probability and (v in probability or v in possible):
                places=probability.get(v,[])
                locs=", ".join(str(p['page'])+("."+str(p['line']) if p['line'] else
                                  "."+"-".join(map(str,p['span'])) if p.get('span') else "") for p in places[:5])
                hint=("候选来源 "+locs if places else "该值出现在正文")
                log(obj,"boundary_test_assignment","review",value=str(v),candidates=places[:6],
                    other_values=sorted(str(x) for x in set(probability)|possible if x!=v),
                    reason="P = "+str(v)+"，"+hint+"。核对检验、尺度、表头和比较组。不要套用另一项检验的 P 值。")
                return
        state="review"
        if target and v not in possible:
            state="conflict"
        elif len(target)==1 and (v,u) in target:
            state="match"
        log(obj,kind,state,label=label,value=str(v),unit=u,metric=metric,expected=sorted((str(x),uv) for x,uv in target))

    text_fields=[("claim",page["claim"]),("notes",slide["notes"])]
    title_ids=[]
    for sh in slide["shapes"]:
        obj=sh["id"]
        if sh.get("text"):
            text_fields.append((obj,sh["text"]))
            if sh.get("slot")==0 or sh["text"]==page["claim"]:
                title_ids.append(obj)
        chart=sh.get("chart",{})
        for metric,vs in chart.get("series",[]):
            for label,val in zip(chart.get("categories",[]),vs):
                if val is not None:
                    compare(obj,label,dec(val),axis(sh.get("axis_label","")),metric,"chart")
        table=sh.get("table")
        if table:
            for i,row in enumerate(table[1:],1):
                for j,s in enumerate(row[1:],1):
                    header=table[0][j]
                    name=f"{obj}[{i},{j}]"
                    m=re.fullmatch(r"\s*("+NUM+r")\s*([a-zA-Z%％µμ/°‰]*)\s*",s)
                    if m:
                        met=re.split(r"[（(]",header)[0].strip()
                        compare(name,row[0],dec(m[1]),m[2] or axis(header),met,"table")
                        if m[2] and axis(header) and unit(m[2])!=axis(header):
                            log(name,"header_unit","conflict",cell=m[2],header=header)
                    elif re.search(r"\d",s):
                        log(name,"complex_cell","review",excerpt=s)
    metric=page.get("comparison_metric","")
    labels=page.get("order") or list(dict.fromkeys(k for k,m in facts if (not metric or not m or m==clean(metric))))
    groups=[clean(k) for k in labels]
    if len(groups)>2 and not page.get("order"):
        before=[k for k in groups if k.endswith("前") and k[:-1]+"后" in groups]
        if len(before)==1:
            groups=[before[0],before[0][:-1]+"后"]
    targets=[expected(k,metric) for k in groups]
    two=len(groups)==2 and all(len(t)==1 for t in targets)
    if two:
        (v1,u1),(v2,u2)=[next(iter(t)) for t in targets]
        two=u1==u2
    source_text="\n".join(a["quote"] for a in page["sources"])
    counts=re.findall(r"([\w-]{1,24}?)(?:抽取|抽查|纳入|共计|共)\s*(\d+)\s*(件|人|例|项|个|台|份|组)",source_text)
    for obj,text in text_fields:
        begin=len(out)
        for k,v,u in pairs(text):
            if re.search(r"\d\s*[×x]\s*\d",text) and not expected(k,metric):
                continue
            if "分别" in k:
                continue
            compare(obj,k,v,u,metric)
        for prefix,total,measure in counts:
            pat=re.escape(prefix)+r"(?:的|共|共计|抽取|抽查|纳入|\s)*(\d+)\s*"+measure
            for val in re.findall(pat,text):
                log(obj,"denominator","match" if val==total else "conflict",label=prefix,value=val,expected=total)
        if re.search(r"significantly|all (?:conditions|datasets|devices|populations)|always (?:better|faster)|显著(?:优于|高于|低于|提升|改善)|任何条件|证明了因果|(?:必定|一定|必然)(?:最|更|优于)|(?:所有|任何|每一?种)(?:未测试|未见|其他)?(?:设备|样本|病例|平台|人群|场景|数据集|任务)",text,re.I):
            log(obj,"inference_limit","review",excerpt=text[:120],reason="check population, design and uncertainty in full paper")
        def dimensions(s):
            return [tuple(map(int,re.split(r"\s*[×xX]\s*",x))) for x in re.findall(r"\d{2,}(?:\s*[×xX]\s*\d{2,})+",s)]
        displayed=dimensions(text)
        if displayed:
            original=set(dimensions(source_text))
            if original and set(displayed)-original:
                log(obj,"dimensions_not_cited","review",shown=displayed,source=sorted(original))
            elif len(original)>1 and len(displayed)>1 and len(set(displayed))==1:
                log(obj,"repeated_condition","review",shown=displayed,source=sorted(original),
                    reason="Check which input dimension belongs to each group. Equal values can also be intentional.")
            else:
                log(obj,"dimensions","unverified",excerpt=text[:90])
        if two:
            a,b=map(re.escape,groups)
            line=clean(text)
            for k1,k2 in ((a,b),(b,a)):
                seq=re.search(k1+r"\s*(?:和|与|、|及)\s*"+k2+r"\s*分别[^\d]{0,8}?("+NUM+r")\s*([a-z%％µμ/]*)\s*(?:和|与|、|及)\s*("+NUM+r")\s*([a-z%％µμ/]*)",text,re.I)
                if seq:
                    x,y=groups if k1==a else groups[::-1]
                    compare(obj,x,dec(seq[1]),seq[2] or seq[4],metric,"respectively")
                    compare(obj,y,dec(seq[3]),seq[4],metric,"respectively")
            # Only explicit two-group comparisons. Never infer clinical superiority from a number.
            for i,(g,other) in enumerate(((a,b),(b,a))):
                name=(r"(?<![a-z0-9_])"+g+r"(?![a-z0-9_])") if g.isascii() else g
                subject=name
                if "厚度" in metric or "厚度" in source_text:
                    for mm in re.finditer(name+r"(?:的?样品)?(?:比"+other+r"(?:的?样品)?|更)(?:更)?(厚|薄)(?=[。？！、，；\s]|$)",line):
                        left,right=(v1,v2) if i==0 else (v2,v1)
                        ok=(left>right if mm[1]=="厚" else left<right)
                        state="review" if re.search("不|非|未",line[max(0,mm.start()-2):mm.start()]) else ("match" if ok else "conflict")
                        log(obj,"direction",state,excerpt=mm[0],label=groups[i],left=str(left),right=str(right),metric=metric)
                if page.get("order") or ("one" in line or "panel" in line):
                    subject=r"(?:"+subject+"|"+("first" if i==0 else "second")+r" (?:panel|group|sample|arm))"
                qualifier=r"(?:的?\s*"+re.escape(clean(metric))+r"\s*)?" if metric else ""
                for m in re.finditer(subject+r"\s*"+qualifier+r"(?:(?:carried|has|was|is|showed|had) (?:the )?|(?:比\s*"+other+r"\s*))?(higher|lower|larger|smaller|高于|低于|更高|更低|更大|更小|最大|最小|更快|更慢)",line):
                    if re.search(r"(?:未|并非|不|not)\s*$",line[:m.start()]):
                        log(obj,"negation","review",excerpt=m[0])
                        continue
                    if m[1] in ("高于","低于") and not re.match(r"\s*"+other,line[m.end():]):
                        log(obj,"other_comparator","review",excerpt=m[0])
                        continue
                    if "更快" in m[1] or "更慢" in m[1]:
                        log(obj,"direction_metric","review",excerpt=m[0])
                        continue
                    left,right=(v1,v2) if i==0 else (v2,v1)
                    gt=m[1] in ("higher","larger","高于","更高","更大","最大")
                    log(obj,"direction","match" if (left>right if gt else left<right) else "conflict",
                        excerpt=m[0],label=groups[i],left=str(left),right=str(right),metric=metric,scope=scope)
            if u1=="%" and (page.get("order") or (groups[0].endswith("前") and groups[1].endswith("后"))):
                for pat,delta,code in [(r"相对(?:增长|提高|增加)(?:了)?\s*("+NUM+r")\s*[%％]",(v2-v1)*100/v1 if v1 else None,"relative_percent"),
                                     (r"(?:提高|增长|增加)(?:了)?\s*("+NUM+r")\s*个百分点",v2-v1,"percentage_points")]:
                    for raw in re.findall(pat,text):
                        tol=Decimal("0.5")*Decimal(10)**dec(raw).as_tuple().exponent
                        ok="review" if delta is None else ("match" if abs(dec(raw)-delta)<=tol else "conflict")
                        log(obj,code,ok,value=raw,expected=str(delta))
        if len(out)==begin:
            log(obj,"unparsed","unverified",excerpt=text[:120])
    for c in page.get("calculations",[]):
        label=c["metric"]
        origin=expected(c["from"],label)
        dest=expected(c["to"],label)
        if len(origin)!=1 or len(dest)!=1:
            log("calculation","ambiguous_inputs","review",request=c)
            continue
        x,u=next(iter(origin))
        y,v=next(iter(dest))
        basis=dict(metric=label,source_order=[c["from"],c["to"]],source_values=[str(x),str(y)],unit=u)
        if u!=v or not u:
            log("calculation","unit_mismatch","review",**basis)
            continue
        op=c.get("op","difference")
        suffix="个百分点" if u=="%" else u
        if op=="arrow":
            tail=r"\s*%?" if u=="%" else ""
            pat="("+NUM+")"+tail+r"\s*→\s*("+NUM+r")\s*"+re.escape(u)
        elif op in ("difference","decrease"):
            if not c.get("prefix"):
                log("calculation","missing_prefix","review",**basis)
                continue
            pat=re.escape(c["prefix"])+r"\s*("+NUM+r")\s*"+re.escape(suffix)
        else:
            log("calculation","unsupported_operation","review",**basis)
            continue
        hits=0
        for obj,text in text_fields:
            for m in re.finditer(pat,text):
                hits+=1
                if op=="arrow":
                    ok=(dec(m[1]),dec(m[2]))==(x,y)
                else:
                    delta=x-y if op=="decrease" else y-x
                    ok=abs(dec(m[1])-delta)<Decimal("0.5")*Decimal(10)**dec(m[1]).as_tuple().exponent
                log(obj,"calculation","match" if ok else "conflict",expression=m[0],operation=op,**basis)
        if not hits:
            log("calculation","expected_expression_absent","review",request=c)
    from quantities import measurements,relative
    from claims import verify_claims
    from originals import check_pictures
    from science import dispersion,table_context
    from compare_facts import check_comparison
    check_comparison(page,slide,log)
    table_context(page,slide,base,docs,log)
    dispersion(page,base,docs,log)
    measurements(page,slide,text_fields,log)
    calculated=relative(page,slide,rows,log)
    verify_claims(page,slide,text_fields,facts,calculated,log)
    from bindings import check_bindings
    check_bindings(page,slide,text_fields,facts,log)
    check_pictures(page,slide,base,cache if cache is not None else {},log)
    # Replace an indeterminate simple-cell comparison only with its specific derived test.
    derived={t["object"] for t in out if t["test"]=="asymmetric_bound" or
             (t["test"]=="recomputed_error" and t["status"]!="review")}
    out=[t for t in out if not (t["object"] in derived and t["test"]=="table" and t["status"]=="review")]
    return dict(scope=scope,source_rows=rows,tests=out,title_objects=title_ids,
                note="Only listed tests were performed. Read the rest including surrounding qualifiers manually.")

def citations(page,slide,base=None,cache=None,docs=None):
    return inspect_page(page,slide,base,cache,docs)["tests"]


def errata(page,docs,base):
    alerts=[]
    for a in page["sources"]:
        cited=dict((k,(v,u)) for k,v,u in pairs(a["quote"]))
        doc=docs[base/a["file"]]
        for n,txt in enumerate(doc,1):
            if n==a["page"] or not ERRATA.search(txt):
                continue
            m=ERRATA.search(txt)
            window=txt[max(m.start()-80,0):m.end()+230]
            for k,v,u in pairs(window):
                if k in cited and cited[k][0]!=v and cited[k][1]==u:
                    alerts.append(dict(file=a["file"],from_page=a["page"],other_page=n,label=k,
                        cited=str(cited[k][0]),alternative=str(v),unit=u,excerpt=window))
            if (cited or a.get("row")) and not any(x["file"]==a["file"] and x["other_page"]==n for x in alerts):
                alerts.append(dict(file=a["file"],other_page=n,excerpt=window,scope="inspect applicability"))
    return alerts

def figure_review(item,sources):
    from originals import ids,caption_ids
    def normalized(values):
        return {v.replace("(","").replace(")","") for v in values}
    quotes=[a["quote"] for a in sources if (a["file"],a["page"])==(item["file"],item["page"])]
    if item.get('equation_number'):
        here=' '.join(quotes)
        issues=[]
        if clean(item["condition"]) not in clean(here):issues.append("check equation context against physical page")
        if str(item['equation_number']) not in here:issues.append('visually check equation number and source page')
        return issues
    matched=[t for t in quotes if normalized(ids(item["figure_id"])) & normalized(caption_ids(t))]
    issues=[]
    if not matched:
        issues.append("figure_id not anchored in cited caption")
    if clean(item["condition"]) not in clean(" ".join(matched)):
        issues.append("check condition against cited caption, use literal excerpt if possible")
    return issues

def workbook_review(presentation):
    """Check a simple category chart against the embedded native workbook, not just the cache."""
    issues=[]
    for i,slide in enumerate(presentation.slides,1):
        for shape in slide.shapes:
            if not shape.has_chart:
                continue
            try:
                from openpyxl import load_workbook
                chart=shape.chart
                blob=chart.part.chart_workbook.xlsx_part.blob
                wb=load_workbook(io.BytesIO(blob),read_only=True,data_only=True)
                try:
                    ws=wb.worksheets[0]
                    cats=[str(c.label) for c in chart.plots[0].categories]
                    # Only a rectangular first-sheet table can be checked this way.
                    rows=list(ws.iter_rows(max_row=len(cats)+1,max_col=len(chart.series)+1,values_only=True))
                    if ([str(v[0]) for v in rows[1:]]!=cats or len(rows)!=len(cats)+1 or
                        any(str(rows[0][j])!=str(t.name) or list(t.values)!=[v[j] for v in rows[1:]]
                            for j,t in enumerate(chart.series,1))):
                        issues.append([i,shape.shape_id,"review workbook layout, labels or values"])
                finally:
                    wb.close()
            except Exception as exc:
                issues.append([i,shape.shape_id,"workbook check unavailable: "+type(exc).__name__])
    return issues
