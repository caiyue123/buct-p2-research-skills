"""Small, auditable statement checks. Unknown scope/metric is not proof of a contradiction."""
import re
from collections import defaultdict
from evidence import axis,clean,dec,NUM

LIMIT=re.compile(
    r"(?:均|都|全部|一律)?\s*(?P<op>不超过|不大于|至多|低于|小于|不低于|高于|大于|"
    r"does? not exceed(?: in any case)?(?: the)?|never exceeds?|at most|at least|below|less than|above|greater than|[<>≤≥]=?)"
    r"\s*(?P<n>"+NUM+r")\s*[%％]",re.I)
ERROR=re.compile(r"误差|\berrors?\b",re.I)
UNIVERSAL=re.compile(r"各组|所有|全部|均|都|一律|每(?:一)?组|任何|无一|不超过|\ball\b|\beach\b|\bnever\b|in any case",re.I)
CAUTION=re.compile(r"未必|并非|不一定|并不|不能|不应|不能说|并未|据称|声称|原文|原表|论文|据报道|作者|引述|所谓|[“”「」？?]|\b(?:not all|reported|claims?|may|might)\b",re.I)
EQUIV=re.compile(r"(?:标准差|standard deviation|\bSD\b|置信区间|confidence interval|\bCI\b|标准误(?:差)?|standard error|\bSE[M]?\b)\s*"
 r"(?:就是|等同于|等于|指的是|代表|即为|是|=|is(?: the same as)?|equals?)\s*(?:均值的|the |a )?(?:\d+(?:\.\d+)?[%％]\s*)?"
 r"(?:标准差|standard deviation|\bSD\b|置信区间|confidence interval|\bCI\b|标准误(?:差)?|standard error|\bSE[M]?\b)",re.I)

def concept(text):
    return {i for i,k in enumerate((r"标准差|standard deviation|\bSD\b",r"置信区间|confidence interval|\bCI\b",r"标准误|standard error|\bSE[M]?\b")) if re.search(k,text,re.I)}

def outside(op,x,n):
    op=op.casefold()
    if op in ("低于","小于","below","less than","<"):return x>=n
    if op in ("不低于","at least","≥",">="):return x<n
    if op in ("高于","大于","above","greater than",">"):return x<=n
    return x>n

def strip(s):
    return re.sub(r"\s+","",clean(s)).removesuffix("组")

def suffixes(s):
    """A short label is legal only within one unambiguous shared prefix."""
    a=s.split()
    yield "",strip(s)
    if len(a)>1:
        yield a[0],strip(" ".join(a[1:]))

def pair_candidates(sentence,labels):
    ops=r"(?:高于|低于|大于|小于)"
    for m in re.finditer(ops,sentence):
        left=sentence[:m.start()]
        right=sentence[m.end():]
        options=[]
        for name in labels:
            for prefix,x in suffixes(name):
                if not x:continue
                m1=re.search(re.escape(x)+r"组?(?:的)?(?:压缩模量|实测值|误差|均值|平均值|准确率|延迟)?(?:略|显著|明显|稍)?$",left)
                if not m1:continue
                if prefix and left[:m1.start()] and not left[:m1.start()].endswith(strip(prefix)):
                    explicit=[k.split()[0] for k in labels if len(k.split())>1 and left[:m1.start()].endswith(strip(k.split()[0]))]
                    if explicit:continue
                for other in labels:
                    if name==other:continue
                    for pre,y in suffixes(other):
                        if y and right.startswith(y) and (not prefix or not pre or pre==prefix):
                            options.append((len(x)+len(y),name,other))
        if options:
            longest=max(x[0] for x in options)
            yield m[0],sorted({(a,b) for score,a,b in options if score==longest})

def compare_groups(obj,text,facts,calculated,log):
    if not re.search(r"高于|低于|大于|小于",text):return
    labels=sorted({k for k,m in facts if k})
    if len(labels)<3 and not calculated:return
    for part in re.split(r"[；。！？\n]",text):
        for op,pairs in pair_candidates(re.sub(r"\s+","",clean(part)),labels):
            if len(pairs)!=1:
                log(obj,"scoped_direction","review",excerpt=part,candidates=pairs)
                continue
            a,b=pairs[0]
            terms=[]
            if "复算" in part or "重算" in part:
                if a in calculated and b in calculated:
                    terms=[("computed %",calculated[a],calculated[b])]
            else:
                for (k,met),vals in facts.items():
                    if k!=a or len(vals)!=1 or len(facts.get((b,met),()))!=1:continue
                    if re.search(r"标准差|方差|标准误|\bsd\b|deviation|variance",met) and met not in part:continue
                    (v,u),=vals
                    (w,t),=facts[b,met]
                    if u==t:terms.append((met,v,w))
                named=[r for r in terms if r[0] and r[0] in clean(part)]
                if named:terms=named
            if len(terms)!=1 or CAUTION.search(part) or re.search("不是|未|无|不|若|如果",part):
                log(obj,"scoped_direction","review",excerpt=part,labels=[a,b],reason="confirm metric, polarity and scope")
                continue
            met,v,w=terms[0]
            ok=v>w if op in ("高于","大于") else v<w
            log(obj,"scoped_direction","match" if ok else "conflict",excerpt=part,metric=met,
                labels=[a,b],values=[str(v),str(w)],relation=op)

def verify_claims(page,slide,fields,facts,calculated,log):
    errors=defaultdict(list)
    for (label,met),vals in facts.items():
        if ERROR.search(met) and len(vals)==1:
            (v,u),=vals
            if u=="%":errors[met].append((label,v))
    if not errors:
        for s in slide["shapes"]:
            if not ERROR.search(s.get("axis_label","")) or axis(s["axis_label"])!="%":continue
            chart=s.get("chart",{})
            for k,values in chart.get("series",[]):
                errors[k].extend((lab,dec(v)) for lab,v in zip(chart.get("categories",[]),values) if v is not None)
    def limit(obj,text,source):
        for clause in re.split(r"[。；;\n]|\.\s+(?=[A-Za-z])",text):
            if not ERROR.search(clause):continue
            for m in LIMIT.finditer(clause):
                if not UNIVERSAL.search(clause) or not errors:continue
                if "复算" in clause and calculated:
                    pool={"computed":list(calculated.items())}
                else:pool=errors
                known={k.split()[0] for values in pool.values() for k,_ in values if len(k.split())>1}
                specified=[k for k in known if re.search(r"(?<![a-z0-9])"+re.escape(k)+r"(?![a-z0-9])",clean(clause))]
                if len(specified)==1:
                    pool={key:[(lab,val) for lab,val in vs if lab.startswith(specified[0]+" ")] for key,vs in pool.items()}
                n=dec(m["n"])
                counter=[dict(metric=met,label=lab,value=str(v)) for met,vs in pool.items() for lab,v in vs if outside(m['op'],v,n)]
                if not counter:continue
                # An inferred source statement or an unclear subset is never a deck failure.
                broad=re.search(r"全部|所有|各组|每(?:一)?组|任何|\ball\b|\beach\b|\bnever\b",clause,re.I)
                hedged=CAUTION.search(clause) or re.search(r"仅|除了|除外|以外|部分|其中|并非|并不是|未超过|分组|子集|subset|except",clause,re.I)
                named=any(strip(lab) in strip(clause) for vs in pool.values() for lab,v in vs if len(strip(lab))>1)
                conditional=re.search(r"方向|条件下|时点|子组|within|among|when|except",clause,re.I)
                uncertain=source or len(pool)>1 or not broad or hedged or named or (conditional and not specified)
                log(obj,"source_bound" if source else "universal_bound","review" if uncertain else "conflict",
                    excerpt=clause[:280],bound=m[0],counterexamples=counter)
    for i,a in enumerate(page["sources"]):limit("source:"+str(i),a["quote"],True)
    for obj,text in fields:
        limit(obj,text,False)
        compare_groups(obj,text,facts,calculated,log)
        for m in EQUIV.finditer(text):
            if len(concept(m[0]))<2:continue
            before=text[max(0,m.start()-12):m.start()]
            if re.search(r"(?:不要把|不能说|不应说|不代表|并非|并不是|错误说法|not )\s*$",before,re.I):continue
            context=re.split(r"[。！？；\n]",text[:m.start()])[-1]+m[0]+re.split(r"[。！；，,\n]",text[m.end():])[0]
            if re.match(r"\s*(?:[，,]\s*)?(?:这种说法|这样说|这句话|这)?(?:是)?(?:不对|有误|错误|不正确)",text[m.end():]):
                context+="有误"
            ambiguous=CAUTION.search(context) or re.search("有误|误解|错[误的]|不等同|混淆|误以为",context)
            log(obj,"statistic_definition","review" if ambiguous else "conflict",
                excerpt=m[0],reason="spread, estimator uncertainty and confidence interval have different meanings")
