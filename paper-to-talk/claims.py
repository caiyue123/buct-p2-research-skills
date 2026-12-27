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

def mean_error_relation(m,text):
    """A formula relating SD and SE is not an assertion that they are identical."""
    if concept(m[0])!={0,2}:return False
    first_se=bool(re.match(r'(?i)(?:标准误|standard error|SE)',m[0]))
    after=text[m.end():m.end()+90]
    sign=r'(?:/|÷|除以|divided\s+by|over\b)' if first_se else r'(?:[·*×]|乘以?|times\b|multiplied\s+by)'
    root=r'(?:√\s*\(?\s*n\s*\)?|sqrt\s*\(\s*n\s*\)|(?:the\s+)?square\s+root\s+of\s+(?:the\s+)?(?:sample\s+size|n)|(?:样本量|样本数|n)的?平方根)'
    return bool(re.match(r'\s*'+sign+r'\s*'+root+r'(?![a-zA-Z0-9_])',after,re.I))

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

def compare_literal_groups(obj,text,facts,log):
    """A short subject + metric pair is comparable only if metric and unit agree and each has one value."""
    groups=defaultdict(dict)
    for (label,metric),values in facts.items():
        name=label.strip()
        m=re.fullmatch(r'([^，。；：、\n]{1,20}?组)(?:的)?([^，。；：、\n]{1,24})',name)
        if m and not metric and len(values)==1:groups[m[2]][m[1]]=next(iter(values))
    for clause in re.split(r'[；。\n]',text):
        # Only decide the fully delimited, affirmative comparison. Quotes, questions,
        # a changed population, unknown time or negative construction stay for review.
        s=re.sub(r'\s','',clean(clause))
        if CAUTION.search(s) or re.search(r'否|不|未|没|例外|预计|若|拟|假设|比如|据称|误解|可能|能否',s):continue
        for metric,rows in groups.items():
            if not 2<=len(rows)<=24:continue
            labels='(?:'+'|'.join(re.escape(t) for t in sorted(rows,key=len,reverse=True))+')'
            met='的?'+re.escape(metric)
            m=re.fullmatch('('+labels+')'+met+r'(?:明显|显著|略微|稍|略)?(高于|低于|大于|小于)('+labels+')(?:'+met+')?',s)
            if not m or m[1]==m[3]:continue
            a,op,b=m.groups();(v,u),(w,t)=rows[a],rows[b]
            if u!=t:continue
            ok=(v>w if op in ('高于','大于') else v<w)
            log(obj,'literal_group_order','match' if ok else 'conflict',excerpt=clause[:150],metric=metric,
                left=[a,str(v),u],right=[b,str(w),t],operation=op)

def boundaries(obj,text,sources,log):
    """Route ambiguous evidence shifts to a reviewer. No automated causal or population judgement."""
    if not text or not sources:return
    refs=[re.sub(r'\s+',' ',v.get('quote','')) for v in sources]
    def flag(name,pattern,claim,hint):
        if not re.search(claim,text,re.I):return
        idx=[i+1 for i,s in enumerate(refs) if re.search(pattern,s,re.I)]
        if not idx:return
        for sentence in re.split(r'[。\n；;!?！？]',text):
            m=re.search(claim,sentence,re.I)
            if not m:continue
            if re.search(r'并非|不代表|还不能|无法|不能|不可|不是|未能|尚未|没有证据|不宜|不应|难以|不足以|有待|能否|是否|可以说|可能|或许|不一定|仅凭|假如|假设|举例|\b(?:not|no|might|could|may|cannot|if|would)\b',sentence,re.I):continue
            if re.search(r'问[：:]|提问|question\b',sentence,re.I):continue
            log(obj,name,'review',excerpt=sentence[:170],source_indices=idx[:6],reason=hint)
            break
    flag('boundary_causality',r'相关|横断面|观察性|相关联|无法推断因果|\b(?:observational|associat\w*|correlat\w*|cross[- ]sectional)\b',
         r'导致|必然引发|造成|证明.{0,14}因果|\b(?:causes?|caused|results in|leads? to|proves? that)\b',
         '引文讨论相关或观察结果。核对研究设计是否能识别因果。')
    flag('boundary_generalization',r'仅限|排除|未纳入|未包含|不适用|仅招募|限于|仅观察|\b(?:excluded?|did not include|restricted to|limited to|only enrolled|not generaliz\w+)\b',
         r'普遍适用|任何|所有|每一?个.{0,12}都|全体|一概|均适用|均可推广|\b(?:all populations|everyone|universally|applies? to all)\b',
         '核对总体、排除条件和适用范围，主讲须说明外推限制。')
    flag('boundary_illustration',r'流程示意|示意图|概念图|原理图|设想图|\b(?:schematic|conceptual|illustrative|cartoon|hypothetical)\b',
         r'实测|实验证实|图\s*[A-Za-z]?\d+.{0,12}(?:证实|验证|测量结果|观测数据)|\b(?:measured data|experimental evidence|observed values)\b',
         '引文含示意图。请逐图确认哪些对象是实测数据，哪些只说明原理。')
    flag('boundary_uncertainty',r'上限|下限|未检出|未检测出|不显著|\b(?:upper limit|lower limit|non[- ]?detection|not significant|consistent with zero)\b',
         r'(?:显著|确切)(?:增加|降低|检出|测得)|证实.{0,10}为零|等于零|毫无变化|完全稳定|检测到了|\b(?:detected at|proved absent|exactly zero|significantly (?:increased|decreased))\b',
         '检查不显著、未检出或检出限是否被说成了确定的数值或效应。')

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
        compare_literal_groups(obj,text,facts,log)
        boundaries(obj,text,page['sources'],log)
        for m in EQUIV.finditer(text):
            if len(concept(m[0]))<2:continue
            if mean_error_relation(m,text):
                log(obj,'boundary_mean_error','review',excerpt=text[m.start():m.end()+43],
                    reason='均值标准误与标准差有换算关系。检查独立观测单位、组内配对与所用样本量。')
                continue
            before=text[max(0,m.start()-12):m.start()]
            if re.search(r"(?:不要把|不能说|不应说|不代表|并非|并不是|错误说法|not )\s*$",before,re.I):continue
            context=re.split(r"[。！？；\n]",text[:m.start()])[-1]+m[0]+re.split(r"[。！；，,\n]",text[m.end():])[0]
            if re.match(r"\s*(?:[，,]\s*)?(?:这种说法|这样说|这句话|这)?(?:是)?(?:不对|有误|错误|不正确)",text[m.end():]):
                context+="有误"
            ambiguous=CAUTION.search(context) or re.search("有误|误解|错[误的]|不等同|混淆|误以为",context)
            log(obj,"statistic_definition","review" if ambiguous else "conflict",
                excerpt=m[0],reason="spread, estimator uncertainty and confidence interval have different meanings")
