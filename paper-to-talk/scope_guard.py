"""Cross-check explicit scope and pairings. No guessing a chart's y-axis from pixels."""
import re
from collections import defaultdict

DIGITS=dict(zip("零一二三四五六七八九",range(10)),两=2)
def cardinal(s):
    if s.isdigit():return int(s)
    if s in DIGITS:return DIGITS[s]
    if s.count("十")==1:
        a,b=s.split("十")
        if (not a or a in DIGITS) and (not b or b in DIGITS):
            return DIGITS.get(a,1)*10+DIGITS.get(b,0)
def observations(text):
    # Restrict extraction to explicit same-count conditions and one named method.
    digits=r"(?:\d{1,5}|[零一二两三四五六七八九十]{1,3})"
    unit=r"(?:示例|样例|例子|样本|轮次|样品|时点|轮|步|次|分钟|秒|小时|天)"
    condition=rf"(?:({unit})数?(?:为|是|=|达到)\s*({digits}(?:\s*(?:和|或|、|与)\s*{digits})*)|({digits})\s*个?({unit}))"
    suffix=r"\s*(?:时|条件下|下|处)?[，,:： ]*\s*([A-Za-z0-9_\-一-龥]{2,20}?)\s*(领先|落后|最佳|最差|最高|最低)"
    for m in re.finditer(condition+suffix,text):
        subject=m[5].strip()
        if re.search(r'没有|未|并非|未必|不再|不一定|否认|不是|不能',subject):continue
        direction={'领先':1,'落后':-1,'最佳':1,'最差':-1,'最高':1,'最低':-1}[m[6]]
        family='height' if m[6] in ('最高','最低') else 'rank'
        for token in re.findall(digits,m[2] or m[3]):
            n=cardinal(token)
            if n is not None:yield (m[1] or m[4],n,subject,family),direction

def check_scope(page,slide,fields,log):
    citations=page['sources']
    positive=re.compile(r'(?:可(?:以)?|能够|应当|足以|适合|能)(?:直接|合理|普遍|安全|无条件)?(?:把[^。，；]{1,22}|将[^。，；]{1,22})?(?:外推|推广|扩展|泛化)(?:至|到|于)?|(?<!not )\b(?:can|may)\s+be\s+(?:directly\s+)?(?:generalized|extrapolated)',re.I)
    negative=re.compile(r'(?i)(?:problematic|unclear|not|difficult|limited|avoid|cautio\w*|cannot|uncertain|inappropriate).{0,45}(?:extrapolat|generali[zs]|transferab)|(?:不宜|谨慎|难以|限制|不可|不能).{0,18}(?:推广|外推|泛化)')
    limits=[j for j,s in enumerate(citations) if negative.search(" ".join(s['quote'].split()))]
    by_condition=defaultdict(list)
    # Pair explicitly scoped numbers in citations e.g. "L=... for Model ...".
    assignments=defaultdict(set)
    for j,s in enumerate(citations):
        for x in re.finditer(r"(?i)(?:\b[A-Z]\s*=\s*|\b)(\d{1,6})\s*(?:steps?|hours?|samples?)?\s+(?:for|with)\s+([A-Za-z][\w.-]{2,36})",s['quote']):
            name=x[2].split('-')[-1].rstrip('.,s').lower()
            if len(name)>3:assignments[name].add((j,x[1]))
    for obj,t in fields:
        if obj=='claim':continue
        if limits:
            for m in positive.finditer(t):
                if re.search(r"不|难|无|否|尚未|避免|能否|不可|并非|警惕|谨慎|慎重",t[max(0,m.start()-6):m.start()]):continue
                log(obj,"scope_extension","review",shown=m[0],sources=limits,reason="Check external validity against the cited limitation.")
        for condition,sign in observations(t):by_condition[condition].append((obj,sign))
        if re.search(r"历史|回看|窗口|序列长度|输入长度|时长|步长|样本|window|look.back|length",t,re.I):
            shown=re.findall(r"(?i)([a-z][a-z0-9._-]{2,})\s*(?:为|是|采用|用|=|:|：)?\s*(\d{1,6})\s*(?:个?步|时|个?样本|steps?|hours?|samples?)",t)
            for name,val in shown:
                model=name.split('-')[-1].rstrip('s').lower()
                cited=assignments.get(model,set())
                values={a for _,a in cited}
                swapped=sorted({j for k,vs in assignments.items() for j,v in vs if v==val and k!=model})
                if len(values)==1 and val not in values and swapped:
                    log(obj,"condition_assignment","review",model=name,observed=val,source_numbers=list(values),
                        sources=sorted({j for j,_ in cited}),other_sources=swapped,reason="Check entity, window and horizon against the original experiment.")
    for (unit,n,subject,family),obs in by_condition.items():
        if len({d for _,d in obs})!=2:continue
        log("notes" if any(o=="notes" for o,d in obs) else obs[0][0],"direction_across_fields","review",
            unit=unit,at=n,subject=subject,objects=[str(o) for o,d in obs],basis="Internal direction mismatch only. Check the graph and metric.")
    for i,n in enumerate(page.get('guards',[]) if isinstance(page.get('guards'),list) else []):
        if not isinstance(n,dict):continue
        # Optional independent short constraints on indispensable conditions in notes, title or projection.
        target=n.get('field','notes')
        text=slide.get('notes','') if target=='notes' else page.get('claim','') if target=='title' else '\n'.join(t for obj,t in fields if obj not in ('notes','claim'))
        ref=n.get('source')
        term=n.get('require','')
        if not (type(ref)==int and 0<=ref<len(citations) and isinstance(term,str) and term.strip() and term in text):
            log(target,"required_condition","review",guard=i,source=ref,expected=term,reason="Check field against the stated condition; not a semantic check.")

def definition_pairs(document):
    """Find classification and measurement sentences sharing a named quantity.
    Normalized snippets are reading prompts, never substituted for original quotes.
    """
    import unicodedata
    classify=re.compile(r'(?i)\b(?:classif\w*|defin\w*|threshold\w*|stratifi\w*|we consider|based on|cut.off|divid\w* into|categorized)\b|分组|分为|定义|划分|阈值')
    estimate=re.compile(r'(?i)\b(?:derived|estimated|calculated|obtained|measured|computed|averaged|aggregated|determined)\s+(?:from|by|using|across|over|as|with|based)|(?:由|按|根据).{2,26}(?:计算|估计|求得|确定|测量|汇总)')
    threshold=re.compile(r'(?i)\b(?:below|above|at least|less than|more than|greater than|exceed\w*|lower than|higher than)\s*[−+-]?\d|[<>≤≥]|(?:低于|高于|超过|至少|不足)\s*\d')
    defs=[];sources=[]
    for n,t in enumerate(document,1):
        t=unicodedata.normalize('NFKC',' '.join(t.split()))
        t=re.sub(r'(?<=[a-z])- +(?=[a-z])','',t)
        for x in re.split(r'(?<=[.?!])\s+(?=[A-Z])|(?<=[。？！])',t):
            terms=set(re.findall(r'(?<![a-zA-Z0-9])[A-Z][A-Z0-9]{1,10}(?![a-zA-Z0-9])',x))-{'PDF','DOI','HTTP','URL','FIG','TABLE','THE','AND','OR','IN'}
            if not terms:continue
            rec=(n,x,terms)
            if classify.search(x) and threshold.search(x):defs.append(rec)
            if estimate.search(x):sources.append(rec)
    result=[]
    for n,x,ts in defs:
        for m,y,other in sorted(sources,key=lambda r:abs(r[0]-n)):
            if x==y or not ts.intersection(other):continue
            term=sorted(ts.intersection(other),key=lambda z:(-len(z),z))[0]
            hit=estimate.search(y)
            if not any(0<=hit.start()-m.end()<=35 for m in re.finditer(r'\b'+term+r'\b',y)):continue
            def context(a):
                i=0 if len(a)<=300 else max(0,a.index(term)-100)
                return a[i:i+300]
            result.append(dict(term=term,classification_page=n,classification=context(x),method_page=m,method=context(y)))
            if len(result)==8:return result
    return result
