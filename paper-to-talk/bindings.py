"""Bounded checks on the saved deck. Distinguish corroborating evidence from internal consistency."""
from collections import defaultdict
from decimal import Decimal, DecimalException
import re
from evidence import clean, dec, axis, NUM, numeric_fields, unit

ID=re.compile(r'(?<![a-zA-Z0-9_])([a-zA-Z][a-zA-Z_-]{2,35})((?:19|20)\d{2})(?![a-zA-Z0-9_])')
SCOPE=re.compile(r'数据集|测试集|验证集|开发集|训练集|\b(?:data\s*sets?|benchmarks?|development|training|validation|tests?)\b',re.I)
INTERVAL=re.compile(r'置信区间|可信区间|\b(?:confidence|credible)\s+intervals?\b',re.I)
HEDGE=re.compile(r'[?？]|勿|不要|未用|并非|不能|不是|不等于|区别|不同于|误称|而非|例如|\b(?:not|instead|unlike|rather)\b',re.I)
MAG=r'(?:\d+(?:\.\d+)?|\.\d+)'
OFFSET=re.compile(r'^\s*([-+−]?'+MAG+r')\s*([+þ])\s*('+MAG+r')\s*[−-]\s*('+MAG+r')(?![.\dEe])')
LIMITS={"上界":1,"下界":-1,"上限":1,"下限":-1,"upper":1,"lower":-1,"upper bound":1,"lower bound":-1}

def family(name):
    return "credible" if re.search("可信|credible",name,re.I) else "confidence"

def qualifiers(sources,fields,log):
    years=defaultdict(set)
    terms=defaultdict(set)
    for j,src in enumerate(sources):
        quote=src["quote"]
        if SCOPE.search(quote):
            for prefix,year in ID.findall(quote):
                years[prefix.lower()].add(year)
        for m in INTERVAL.finditer(quote):
            terms[family(m[0])].add(j)
    for obj,t in fields:
        for m in ID.finditer(t):
            allowed=years.get(m[1].lower())
            if not allowed or m[2] in allowed:continue
            level="review" if HEDGE.search(t) or len(allowed)!=1 else "conflict"
            log(obj,"dataset_version",level,display=m[0],cited=[m[1]+v for v in sorted(allowed)])
        if len(terms)!=1:continue
        expected=next(iter(terms))
        for m in INTERVAL.finditer(t):
            if family(m[0])==expected:continue
            level="review" if HEDGE.search(t) or len(INTERVAL.findall(t))!=1 else "conflict"
            log(obj,"interval_family",level,shown=m[0],cited=expected,source_indices=sorted(terms[expected]))

def bounds(sources,slide,fields,log):
    spans=defaultdict(list)
    for j,src in enumerate(sources):
        label=src.get("row")
        if not label or not src["quote"].startswith(label):continue
        first=[c for c in src.get("columns",[]) if c["index"]==1]
        if len(first)!=1:continue
        m=OFFSET.match(src["quote"][len(label):])
        if m:spans[clean(src.get("label",label))].append((j,m,unit(first[0].get("unit"))))
    for sh in slide["shapes"]:
        table=sh.get("table")
        if not table:continue
        cols={c:LIMITS.get(clean(re.split(r'[（(]',h)[0])) for c,h in enumerate(table[0])}
        if set(cols.values())-{None}!={1,-1}:continue
        for r,row in enumerate(table[1:],1):
            hits=spans.get(clean(row[0]),[])
            if len(hits)!=1:continue
            j,m,u=hits[0]
            for c,sign in cols.items():
                if not sign or not re.fullmatch(NUM,row[c].strip()):continue
                exp=dec(m[1])+sign*dec(m[3] if sign>0 else m[4])
                actual=dec(row[c])
                detail=dict(source=j,label=row[0],center=m[1],deviations=[m[3],m[4]],expected=str(exp),observed=row[c])
                status="match" if exp==actual else "conflict"
                if m[2]=="þ":
                    # A broken glyph is not proof of a plus sign. Only an independent,
                    # explicit equation in the slide can confirm an internal contradiction.
                    token=re.escape(m[3] if sign>0 else m[4])
                    pat=(r"加" if sign>0 else r"减")+r"\s*"+token+r"\s*(?:得到|得出|为|得)?\s*"+("上界" if sign>0 else "下界")+r"\s*(?:为|是)?\s*("+NUM+r")"
                    explicit={dec(x) for _,t in fields if row[0] in t and not HEDGE.search(t) for x in re.findall(pat,t)}
                    status="conflict" if explicit=={exp} and actual!=exp else "review"
                    detail["reason"]="broken sign in PDF, inspect original; compare any explicit slide calculation"
                if u and axis(table[0][c])!=u:status="review"
                log(f"{sh['id']}[{r},{c}]","asymmetric_bound",status,**detail)

def chronology(slide,fields,log):
    # Bind an explicit earlier/later claim to an independent panel order and a
    # first-arrival side in the actual notes. Never translate proper names by guesswork.
    notes=slide.get("notes","")
    sides=set(re.findall(r'(?:首先|最先|先)(?:到达|传到|到|抵达)\s*([左右])(?:侧|边|图|列)',notes))
    if len(sides)!=1 or HEDGE.search(notes):return
    side=next(iter(sides))
    word=r'([\u3400-\u9fffA-Za-z0-9·-]{1,20})'
    matches=re.findall(r'(两列|左右两列|左右两图|左右两侧|左右两栏)\s*分别(?:对应|为|是|表示)\s*'+word+r'\s*(?:和|、|与|及)\s*'+word+r'(?=[。，；\s]|$)',notes)
    if len(matches)!=1 or "从右" in notes: return
    _,left,right=matches[0]
    if left==right:return
    first,second=(left,right) if side=="左" else (right,left)
    for obj,text in fields:
        if HEDGE.search(text) or obj=="notes":continue
        for x,y in [(first,second),(second,first)]:
            pat=re.escape(x)+r"\s*(?:首先|最先|先)(?:收到|接收|观测到|记录到|检测到|到达|抵达)[^。；，,]{0,25}[，,]\s*"+re.escape(y)+r"\s*(?:约|则|大约)?(?:晚|滞后|迟)"
            if re.search(pat,text):
                log(obj,"event_order","conflict" if x!=first else "match",earlier=x,later=y,
                    notes_order=[left,right],first_panel=side,basis="internal consistency only")

def chart_text(slide,fields,log):
    charts=[s for s in slide["shapes"] if s.get("chart")]
    if len(charts)!=1:return
    sh=charts[0]
    chart=sh["chart"]
    cats=chart["categories"]
    if len(chart["series"])!=1 or len(set(cats))!=len(cats) or len(cats)<2:return
    metric,vals=chart["series"][0]
    u=axis(sh.get("axis_label",""))
    if not u or len(vals)!=len(cats):return
    for obj,text in fields:
        if HEDGE.search(text):continue
        found={}
        for cat in cats:
            if not cat or not isinstance(cat,str):continue
            name=re.escape(cat)
            if cat.isascii():name=r"(?<![A-Za-z0-9_])"+name+r"(?![A-Za-z0-9_])"
            hits=re.findall(name+r"\s*([^\d\s，,。;；、:：+−-]{0,14})\s*[:：]?\s*("+NUM+r")\s*"+re.escape(u)+r"(?![a-zA-Z/%])",text)
            if len(hits)==1:found[cat]=hits[0]
        if len(found)<2 or len({p for p,v in found.values()})!=1:continue
        prefix=next(iter(found.values()))[0]
        if prefix and prefix.rstrip("为是") not in metric:continue
        for label,val in zip(cats,vals):
            if label not in found or val is None:continue
            raw=found[label][1]
            num=dec(raw)
            if abs(num.as_tuple().exponent)>100:continue
            tol=Decimal('0.5').scaleb(num.as_tuple().exponent)
            if abs(num-dec(val))<=tol:continue
            level="review" if re.search("变化|变化率|增长|增加|下降|减少|提高|差值|百分点|过去|预计|此前|分别比",text) else "conflict"
            log(sh["id"],"chart_statement",level,field=str(obj),label=label,metric=metric,unit=u,
                text_value=raw,chart_value=str(val),basis="internal consistency only")

def derived(page,slide,facts,log):
    """Explicit signed linear combinations of unambiguous same-unit facts. No expressions evaluated."""
    requests=page.get("derived_chart",[])
    if not isinstance(requests,list):
        log("sources","derived_chart","review",reason="expected list")
        return
    for i,c in enumerate(requests):
        try:
            metric,cat,u=c["series"],c["category"],unit(c["unit"])
            choices=[(s["id"],axis(s.get("axis_label","")),v) for s in slide["shapes"] if s.get("chart")
                     for m,vs in s["chart"]["series"] if m==metric
                     for k,v in zip(s["chart"]["categories"],vs) if k==cat]
            obj,shown_unit,shown=choices[0]
            if len(choices)!=1 or shown is None or u!=shown_unit:raise ValueError()
            inputs=[]
            if not isinstance(c["sum"],list) or not all(isinstance(n,str) and n.strip() for n in c["sum"]):raise ValueError()
            for name in c["sum"]:
                (val,source_unit),=facts.get((clean(name),clean(c["metric"])),())
                inputs.append((val,source_unit))
            scale=dec(c.get("scale",1))
            if not inputs or scale not in (-100,-1,1,100):raise ValueError()
            if any(src!=("" if abs(scale)==100 else u) for val,src in inputs):raise ValueError()
            if abs(scale)==100 and u!="%":raise ValueError()
            exp=scale*sum(val for val,src in inputs)
            digits=c.get("digits",6)
            if type(digits)!=int or not 0<=digits<=12:raise ValueError()
            tol=Decimal('0.5').scaleb(-digits)
            log(obj,"derived_chart","match" if abs(dec(shown)-exp)<=tol else "conflict",request=i,
                inputs=[str(v) for v,_ in inputs],scale=str(scale),series=metric,label=cat,
                expected=str(exp),observed=str(shown),unit=u)
        except (KeyError,IndexError,TypeError,ValueError,AttributeError,DecimalException):
            log("sources","derived_chart","review",request=i,reason="check unique inputs, category, metric, unit and scale")

def repeated_metrics(sources,fields,log):
    """Compare a repeating subheader against row-relative indices. Layout is inferred, so request review only."""
    groups=defaultdict(set)
    for src in sources:
        if src.get("row"):continue
        # Require a labelled header. Keep order from the actual cited text.
        for m in re.finditer(r"(?i)(?<![A-Za-z])(?:metrics?|measures?|指标)\s*[:：]?\s+((?:[a-z][a-z0-9_-]{0,14}(?:\s+|$)){4,100})",src["quote"]):
            tokens=m[1].upper().split()
            patterns=[]
            for start in [0,1]:
                for width in (2,3,4):
                    cycle=tokens[start:start+width]
                    if len(set(cycle))!=width:continue
                    n=0
                    while tokens[start+n*width:start+(n+1)*width]==cycle:n+=1
                    if n>=2:patterns.append((n*width,start,tuple(cycle)))
            if patterns:
                groups[src.get("file"),src.get("page")].add(max(patterns))
    for i,src in enumerate(sources):
        if not src.get("columns") or not src.get("row"):continue
        candidates=groups.get((src.get("file"),src.get("page")),())
        if len(candidates)!=1:continue
        total,lead,cycle=next(iter(candidates))
        def mentioned(text):
            return {metric for metric in cycle if re.search(r"(?<![A-Za-z0-9_])"+re.escape(metric)+r"(?![A-Za-z0-9_])",text,re.I)}
        visible=mentioned(" ".join(t for obj,t in fields if obj!="notes"))
        if not visible:continue
        # A standalone percentage may already belong to the row prefix.
        prefix=src['row']
        quote=' '.join(src['quote'].split())
        if not quote.startswith(prefix):continue
        if lead and re.search(r"\d\s*[%％]\s*$",prefix):lead-=1
        nums=numeric_fields(quote[len(prefix):])
        suspect=[]
        for c in src['columns']:
            idx=c['index']
            if type(idx)!=int or not 1<=idx<=len(nums) or not lead<idx<=lead+total:continue
            target=mentioned(c['metric']) or visible
            actual=cycle[(idx-lead-1)%len(cycle)]
            if len(target)==1 and actual not in target:
                suspect.append(dict(index=idx,shown=c['metric'],value=nums[idx-1],intended=next(iter(target)),inferred=actual))
        if suspect:
            log("sources["+str(i)+"]","repeated_metric_column","review",prefix=prefix,cycle=cycle,
                leading_fields=lead,columns=suspect,reason="Check the original header and recount numeric fields AFTER the prefix.")

def check_bindings(page,slide,fields,facts,log):
    from scope_guard import check_scope
    check_scope(page,slide,fields,log)
    fields=[(s,t) for s,t in fields if s!="claim"]
    for sh in slide["shapes"]:
        if sh.get("table"):
            fields.extend((f"{sh['id']}[0,{i}]",v) for i,v in enumerate(sh["table"][0]))
    qualifiers(page["sources"],fields,log)
    repeated_metrics(page["sources"],fields,log)
    bounds(page["sources"],slide,fields,log)
    chronology(slide,fields,log)
    chart_text(slide,fields,log)
    derived(page,slide,facts,log)
