"""Small review index. Nearby numbers and captions are candidates, not a verdict."""
import re
from collections import defaultdict
import unicodedata as ud

def suspicious_text(pages):
    """Flag layout extraction failures before values are used. Never repair a sign by guessing."""
    rows=[]
    lead=re.compile(r'(?<!\S)[,;:]\s?0[.]\d{2,}(?!\d)')
    garbled=re.compile(r'\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]',re.I)
    for i,lines in enumerate(pages,1):
        symbols=[];missing=[]
        for j,t in enumerate(lines,1):
            if lead.search(t):symbols.append((j,t))
            if re.search(r'\d',t) and garbled.search(t):missing.append((j,t))
        if len(symbols)>=2:
            rows.append((i,'数字前反复出现孤立标点。比较符和正负号可能转码错误。',symbols))
        if missing:
            rows.append((i,'数字旁含未知字形。检查指数、单位和运算符。',missing))
    return rows

def print_risks(rows):
    if not rows:return ''
    out=['请先看原页。不同工具可能同时读错同一字形。保留原文短引，另记目视读数及理由，无法辨认时保留缺项。']
    for i,why,locations in rows[:6]:
        spots=', '.join(f'{i}.{j}' for j,_ in locations[:3])
        out.append(f'第 {i} 页　{why}  核查 {spots} 等 {len(locations)} 行。')
    if len(rows)>6:out.append('其他疑点页　'+', '.join(str(x[0]) for x in rows[6:]))
    return '\n'.join(out)

def test_locations(pages):
    """Index explicitly reported test-statistic/p-value pairs. Never pair analyses by topic."""
    stat=re.compile(r'(?i)(?<![\w.])(?:z|t|F|χ2)(?:\s*\([\d ,\.]+\))?\s*=\s*[−+-]?(?:\d*\.)?\d+'
                    r'\s*[,;，、]?\s*p\s*[=<≤>≥]\s*(?:0?\.\d+|1(?:\.0+)?)(?!\d)')
    for i,rows in enumerate(pages,1):
        for j,line in enumerate(rows,1):
            first=ud.normalize('NFKC',line)
            window=ud.normalize('NFKC',' '.join([line]+rows[j:j+2]))
            for m in stat.finditer(window):
                if m.start()>=len(first):break
                left=' '.join(rows[max(0,j-2):j-1]+[window[:m.start()]]).strip()[-72:]
                yield f'{i}.{j}  {left}  {m.group()}'

def exhibit_index(book):
    """Index caption leads and references on physical lines. Do not alter source text or crop IDs."""
    from experiment_plan import LOOKUP,exhibits
    from originals import SERIES,series
    # Paired references are discussion only. Do not invent intervening members of a range.
    number=r'([A-Z]?\d+(?:\.\d+)*)(?:[a-z])?(?![A-Za-z0-9]|\.\d)'
    pair=re.compile(SERIES+r'(?<![a-z])(?P<plural>fig(?:ure)?s|tables|tabs)\.?\s+'+
                    number+r'\s+(?:and|&)\s+'+number,re.I)
    found=defaultdict(list)
    for p,lines in book.items():
        for j,text in enumerate(lines,1):
            norm=re.sub(r'\bT\s+able\b','Table',ud.normalize('NFKC',text).strip(),flags=re.I)
            labels=list(dict.fromkeys(exhibits(norm,LOOKUP)))
            for both in pair.finditer(norm):
                stem=series(both[0])+('图' if both['plural'].lower().startswith('f') else '表')
                for n in both.group(2,3):
                    k=stem+n.upper()
                    if k not in labels:labels.append(k)
            if not labels:continue
            m=LOOKUP.match(norm)
            rank=0
            if m:
                tail=norm[m.end():]
                # Prose can start with the same label. Only the first mention can be the heading.
                if not re.search(r'\.{3,}|…{2,}',tail):
                    if re.match(r'^\s*[.:：。|–—]\s*\S',tail):
                        rank=1 if re.match(r'(?i)^\.\s+(?:In this (?:figure|table)|We (?:also|then|next))\b',tail) else 2
                    elif re.match(r'^\s+[^\s.,;，。；)]',tail) or re.match(r'^[\u3400-\u9fff]',tail):
                        if not re.match(r'(?i)^\s*(?:(?:also|shows?|lists?|has|gives?|reports?|presents?|illustrates?|displays?|depicts?|provides?|compares?|contains?|summari[sz]es?|demonstrates?|describes?|indicates?|uses?|includes?|corresponds?|is|was|and|of|in|for)\b|(?:所示|中|的|为|给出|展示|列[出示]|显示|说明|可见|表明|和|及|与))',tail):
                            rank=1
            for k,label in enumerate(labels):
                found[label].append((p,j,text,rank if k==0 else 0))
    result={}
    for label,hits in found.items():
        peak=max(t[3] for t in hits)
        caps=[t[:3]for t in hits if t[3] and t[3]==peak]
        refs=[t[:3]for t in hits if not t[3] or t[3]<peak]
        result[label]=(caps,refs)
    return result

def reading(pages,task):
    from experiment_plan import exhibits,LOOKUP
    indexed=exhibit_index(dict(enumerate(pages,1)))
    counts=defaultdict(lambda:defaultdict(list))
    requested=list(dict.fromkeys(exhibits(task,LOOKUP)))
    kind=re.compile(r'(?i)\b(?P<set>test(?:ing)?|train(?:ing)?|validation|development|control|intervention|evaluation|validation cohort|held.out)\s*(?:data\s*set|sample|set|data|cohort|group|subset|examples?)?\s*(?:[,:;() ]|of|consist(?:ing|s|ed)?|has|had|contains?|include[sd]?|with|compris(?:ed|ing|es)|was|is|n\s*=){0,12}?\s*(?P<n>\d{2,7})\s*(?:paired\s+|test\s+)?(?:cases|records|samples|pairs|patients|observations|instances|questions|examples|images|participants|subjects|measurements)\b')
    chinese=re.compile(r'(?P<set>训练|验证|测试|对照|干预)(?:集|组|数据集)(?:包含|包括|纳入|由|共有?|有|为|取|使用|保留|\s|：){0,7}(?P<n>\d{2,7})\s*(?:个|条|例|名|张|份|组|项)')
    for i,rows in enumerate(pages,1):
        for j,line in enumerate(rows,1):
            key=f'{i}.{j}'
            folded=re.sub(r'\b(T) +able\b',r'\1able',ud.normalize('NFKC',line),flags=re.I)
            text=' '.join([folded]+rows[j:j+1])
            for rx in (kind,chinese):
                for m in rx.finditer(text):
                    if m.start()>=len(folded):continue
                    counts[m['set'].lower()][m['n']].append((key,m.group(0)))
    report=['原文定位提示。样本不同也会出现不同数字。比较前回到物理页，核对标题、标记和方法。']
    tests=list(test_locations(pages))
    if len(tests)>1:
        report.append('同一项检验是否在结果、方法或补充材料中多次报告？逐条核对比较对象、统计量、方向、样本与精度。下列可属于不同分析。')
        report.extend(tests[:14])
        if len(tests)>14:report.append('仅列前 14 处，其余请回全文。')
    for group,values in counts.items():
        if len(values)>1:
            report.append('同名组数目不同，核实是否同一样本　'+group)
            for n,items in list(values.items())[:6]:
                report.append(f'  {n}   '+', '.join(x[0] for x in items[:4])+'   '+items[0][1])
    for tag in (requested or list(indexed))[:15]:
        matches,mentions=indexed.get(tag,([],[]))
        cap=[(f'{p}.{j}',t[:140])for p,j,t in matches]
        refs=[f'{p}.{j}' for p,j,t in mentions]
        report.append(f'{tag}   疑似图表题 '+(', '.join(x[0] for x in cap[:6]) or '需查原页')+
                       '   文中讨论 '+(', '.join(refs[:10]) or '需查原页'))
        if cap:report.append('  '+cap[0][1])
    return '\n'.join(report)

# Deliberate departures from what a reader might assume happened by default.
# Match short clauses, including PDF line wraps, in document order. No scientific verdict.
PROTOCOL=[
 ('额外指令',r'\b(?:instructed|asked|required|told)\s+(?:(?:the|our|all|each|a|human|test)\s+)?(?:model|assistant|system|subjects?|participants?|raters?|workers?|patients?|one group)\w*\s+to\b|\b(?:prompt(?:s|ed)?|instruction[s]?)\s+(?:instructed|directed|required|specified|to instruct)|\b(?:participants?|subjects?|models?|raters?|observers?)\s+(?:were|was)\s+(?:instructed|asked|told)\s+to|要求(?:受试者|被试|参与者|模型|评委|患者)|(?:指示|提示词).{0,14}(?:扮演|模仿|回答|使用|按照|担任)'),
 ('人为改变',r'\b(?:sent|presented|delivered|applied|introduced|displayed|added|imposed)\s+(?:with\s+)?(?:an?\s+)?(?:artificial\w*\s+|random\w*\s+|extra\s+|constant\s+|fixed\s+)?(?:delay|noise|mask|offset|bias|perturbation|constraint|latency)\b|\b(?:we|the authors)\s+(?:artificially|deliberately|manually)\s+\w+|\b(?:double[- ]blind(?:ed)?|sham[- ]controlled)\b|人为(?:加入|引入|增加|控制|改变|设定|调整)|(?:额外|加上|设置|随机|模拟|手动)(?:的|干预)?(?:延迟|噪声|扰动|校正|遮挡)|双盲|假处理'),
 ('处理变化',r'\b(?:roll(?:ed)? out to|extended to|made available to|offered to|allow(?:ed|ing)|expanded to)\s+(?:the\s+)?(?:all|both|every|control group)\b|\b(?:switch(?:ed|ing)|cross(?:ed|ing) over)\s+(?:from|to)\s+(?:(?:the|a)\s+)?(?:treatment|intervention|control|placebo|therapy|protocol)\b|(?:扩大|推广|开放|提供)到?(?:给|至|向)?(?:全体|所有|两组|对照组)|(?:试验|实验|干预)(?:提前结束|结束后)|交叉(?:给药|干预|治疗)'),
 ('分步计数',r'\b(?:attempts|trials|sample size|denominator)\s+(?:(?:was|is)\s+)?(?:equals?|corresponds? to|defined as|depends? on|based on)\s+(?:the\s+)?(?:number|success|count)|\bonly (?:those|trials|patients|cases|individuals|participants|users) (?:who|with|that)\b|(?:仅|只有|只计).{0,18}(?:成功|完成|符合).{0,8}(?:后|者|才|进入)|上一步.{0,6}(?:成功|通过)'),
 ('分析分母',r'\b(?:denominator|per[- ]protocol analysis|intention[- ]to[- ]treat|complete[- ]case analysis)\b|(?:/|\bby\s+)\s*#?(?:attempts|trials|eligible (?:participants|cases))\b|\b(?:rate|proportion|accuracy|recall)\s+(?:was|is)\s+(?:defined|calculated|computed|measured)\s+(?:by|as|from|over|using)\b|\b(?:after (?:excluding|removing)|excluded (?:from|due to)|were excluded|met (?:all |the )?(?:eligibility|inclusion) criteria)\b|以.{1,15}为分母|实际(?:纳入|入组|完成|参加|尝试)|排除.{0,15}后|意向性分析|成功率.{0,8}(?:定义|计算)'),
 ('输入与输出',r'\b(?:input|output|observation|control signal|action space|state vector|feature vector)s?\s+(?:(?:is|are|was|were)\s+)?(?:consist(?:s|ing|ed)? of|compris(?:e|ing|es|ed)|include[sd]?|composed of|formed by|concatenat\w*)\b|\b(?:takes?|uses?)\s+(?:only\s+)?(?:as (?:its )?input|[A-Za-z-]+(?:\s+[A-Za-z-]+){0,4}\s+as (?:its )?input)\b|(?:输入|输出|观测|状态|动作)(?:向量|变量|空间|信号|数据)?(?:由|包含|包括|为|仅使用|采用)'),
 ('分析假设',r'\b(?:we (?:therefore )?(?:assum(?:e|ed)|impos(?:e|ed)|constrain(?:ed)?|prespecif(?:y|ied))\b|(?:set|used|adopted|imposed)\s+(?:an? )?(?:weakly informative |uniform |Gaussian |flat |normal |informative )?priors?\b|assum(?:ed|ing) (?:no |an? |that |independ))|(?:采用|设定|假定).{0,12}(?:先验|分布|假设)|我们假设'),
 ('清理与汇总',r'\b(?:we (?:removed|filtered out|discarded|resampled|normalized|standardized|imputed|(?:split|divided) (?:the|our) (?:data|sample|population|group|participants|trials)\w*|averag(?:e|ed) (?:the )?(?:values|results|measurements|scores))|(?:were|was)\s+(?:randomly\s+)?(?:averaged|excluded|discarded|removed|normalized|standardized|imputed|split into|divided into|resampled|transformed by))\b|去除异常|剔除.{0,8}(?:值|记录|样本)|缺失值|按.{0,6}取平均|随机划分'),
 ('测量条件',r'\b(?:we (?:conducted|performed|carried out) (?:the )?(?:measurements?|experiments?|testing|drying|sampling|data collection) (?:at|under|on|in|with|using)|(?:data|samples|measurements|signals|images|readings) (?:were|was) (?:recorded|collected|acquired|measured) (?:using|every|at|in|by|from|with)|at a (?:constant|fixed|sampling|sample) (?:rate|frequency|temperature|speed|interval|pressure))\b|(?:采样|采集)(?:频率|间隔|温度)|(?:恒温|恒压|室温)条件下'),
 ('固定条件',r'\b(?:held|kept|remain(?:ed)?)\s+(?:constant|fixed|the same|unchanged)\b|\b(?:fixed|identical|the same)\s+(?:total |initial |training |test )?(?:budget|number of|hardware|dose|temperature|duration|duration of|seed|protocol|learning rate|batch size|conditions|settings|set of|dataset|configuration)\b|\b(?:not differ(?:ing)? by more than|matched for|matched on|randomly assigned|randomly allocat(?:e|ed))\b|(?:保持|维持|固定|控制).{0,13}(?:不变|一致|相同|恒定)|随机(?:分配|分组)|差异不超过'),
 ('评估设置',r'\b(?:at (?:test|inference|evaluation) time|during (?:inference|evaluation|testing)|for evaluation (?:we|only)|when evaluating|test[- ]time augmentation)\b|\b(?:we|they)\s+(?:trained|evaluat(?:e|ed)|tested|measured)\s+(?:each|only|on|using|with)\b|(?:推理|评估|测试)(?:阶段|期间|时)(?:仅|只|采用|使用|设为|将|固定)'),
 ('适用对象',r'\b(?:we (?:only included|restricted (?:the|our) analysis|enrolled|recruited|included only|limited (?:the|our) (?:sample|analysis|search))|eligibility criteria|inclusion criteria|criteria for admission|restricted to|was limited to|were limited to|only (?:included|eligible) if|eligible if)\b|纳入(?:标准|条件)|入选标准|研究对象为|仅招募|仅纳入|限于.{0,10}(?:样本|对象|场景)')]
PROTOCOL=[(key,re.compile(pattern,re.I)) for key,pattern in PROTOCOL]
def protocol_cues(pages):
    """Retrieve candidate actions. Every printed locator can be opened via Session.at."""
    chosen={}
    for n,rows in enumerate(pages,1):
        for i,line in enumerate(rows):
            left=ud.normalize('NFKC',line).strip()
            if not left or re.match(r'(?i)^(?:https?://|\[\d+\]\s|\d+\.\s+[A-Z][a-z]+,\s)',left):continue
            # Small sliding windows also handle two-column papers with short lines.
            text=left[:900]
            cuts=[len(text)]
            for add in rows[i+1:i+5]:
                if len(text)>840:break
                s=ud.normalize('NFKC',add).strip()
                if not s:break
                if re.search('[a-z]-$',text) and re.match('[a-z]',s):
                    text=text[:-1]+s
                    cuts[-1]-=1
                elif re.search('[\u3400-\u9fff]$',text) and re.match('[\u3400-\u9fff]',s):
                    text+=s
                else:text+=' '+s
                cuts.append(len(text))
            for kind,rx in PROTOCOL:
                m=rx.search(text[:1000])
                if not m or m.start()>=cuts[0]:continue
                end=next(k for k,j in enumerate(cuts) if j>=m.end())
                j=i+end
                # Include enough surrounding text to read what acted on what.
                start=i
                if start and m.start()<14 and not re.search(r'[.!?。？！]$',rows[i-1]) and not re.match(r'[A-Z][a-z]+ (?:did|were|was|sent)',text):
                    start-=1
                if kind=='分步计数' and i and start==i:start-=1
                while j+1<len(rows) and j-start<4 and sum(len(r) for r in rows[start:j+1])<325:
                    offset=m.end()-(cuts[end-1] if end else 0) if j==i+end else 0
                    after=rows[j][max(0,offset-2):]
                    if re.search(r'[.!?。？！][)\]”]?(?:\s|$)',after):break
                    j+=1
                full=' '.join(rows[start:j+1])
                score=2*bool(re.search(r'\b(?:we|our|each|all|experiment|observations?|procedure|trials?|recorded|testing|analysis)\b|实验|试验|测试|本研究|我们',full,re.I))
                score+=bool(re.search(r'\d',full))
                score+=2*bool(re.search(r'\b(?:were|was|instructed|did|is|are|allowed|the number of)\b|要求|设为|定义|分为',full,re.I))
                score-=4*bool(re.search(r'\b(?:future (?:work|studies)|would|could|might|may|should)\b|未来|建议|或许|可以尝试',full,re.I))
                score-=4*bool(re.search(r'(?i)^(?:fig(?:ure)?[. ]|table |图\s*\d|表\s*\d)',left))
                score-=6*bool(re.search(r'https?://|doi\.org|et al\.,? \d{4}|^\d{4}\.',left))
                if re.search(r'\b(?:previous|prior|earlier|preliminary|exploratory) (?:work|study|research|analysis|experiment)\b|前人研究|先前的',text[:m.end()+85],re.I):score-=5
                if re.search(r'\b(?:instructed|assigned|delayed|set|collected|recorded|kept|removed|computed|trial|experiment|allowed|provided|measured|given|carried out|adopt(?:ed)?)\b',text[max(0,m.start()-20):m.end()+40],re.I):score+=2
                if re.search(r'\b(?:we|our|in this study|present work)\b',text[:m.end()],re.I):score+=1
                if re.match(r'(?i)^(?:in |from )?(?:prior|previous|future)|^\d+[.)]\s+[A-Za-z]+,\s',left):score-=5
                if kind in ('分步计数','处理变化'):score+=4
                if re.search(r'\b(?:instructed|told|asked)\s+(?:the\s+)?\w+\s+to\s+[a-z]{2,}|(?:were|was) (?:asked|instructed) to [a-z]+',text[:m.end()+60],re.I):score+=4
                if i and re.search(r'(?:prior,?|previous|earlier) (?:exploratory )?(?:work|study|studies)',rows[i-1],re.I):score-=4
                if score<1 and not re.search('[\u3400-\u9fff]',m[0]):continue
                snippet=' '.join(rows[i:min(j+1,i+5)])
                pos=max(0,m.start()-24)
                snippet=('…' if pos else '')+snippet[pos:pos+180]+('…' if len(snippet)>pos+180 else '')
                snippet=re.sub(r'[\x00-\x1f\x7f-\x9f]',' ',snippet)
                key=f'{n}.{start+1}'+(f'-{j+1}' if start!=j else '')
                if kind not in chosen or score>chosen[kind][0]:
                    chosen[kind]=(score,dict(kind=kind,at=key,page=n,lines=[start+1,j+1],match=[i+1,i+end+1],snippet=snippet))
    out=[]
    for kind,_ in PROTOCOL:
        if kind not in chosen:continue
        t=chosen[kind][1]
        if any(t['page']==v['page'] and t['match']==v['match'] for v in out):continue
        out.append(t)
    return out[:6]

def protocol_report(cues):
    out=['哪些处理会改变复现结果？下列是候选片段，按编号看上下文。没列出的条件同样要查。']
    for v in cues:out.append(v['kind']+'  '+v['at']+'  '+v['snippet'])
    return '\n'.join(out)

def coverage(lines,pages):
    """Map candidate statements to their slides, including quoted but unexplained experimental details."""
    prompts={
        '额外指令':'对象接到什么额外指令？按默认行为重复，测到的还是同一个效应吗？',
        '人为改变':'哪些操作改变了观察到的行为？先限定实验设置，避免泛化。',
        '处理变化':'分组名没变，后期接受的处理有没有变？解释后续结局时说清时间和人群。',
        '输入与输出':'逐一读完输入和输出。口播漏掉传感量、初态或附加目标了吗？',
        '分步计数':'各阶段的分母是否随前序成功而改变？按顺序说明实际尝试数。',
        '分析分母':'确认计入的观察单位、排除条件和重复记录。',
        '分析假设':'哪个观察量依赖这些假设？换个前提会怎样？'}
    cited=defaultdict(list)
    for num,pg in enumerate(pages,1):
        picked={e['source'] for e in (pg.get('setup_note') or {}).get('sources',[])}
        for location,r in enumerate(pg.get('sources',[]),1):
            if r.get('lines'):cited[r.get('page')].append((*r['lines'],num,location in picked))
            elif r.get('page') and r.get('quote') and 0<r['page']<=len(lines):
                # A saved selection can come from a different extractor. Match on the same physical page only.
                rows=lines[r['page']-1]
                plain=lambda t:''.join(t.split()).replace('\u00ad','')
                body=''.join(plain(row) for row in rows)
                quote=plain(r['quote'])
                if not quote or body.count(quote)!=1:continue
                offset=body.index(quote)
                edges=[];cursor=0
                for index,row in enumerate(rows,1):
                    nextpos=cursor+len(plain(row))
                    if cursor<offset+len(quote) and nextpos>offset:edges.append(index)
                    cursor=nextpos
                if edges:cited[r['page']].append((edges[0],edges[-1],num,location in picked))
    candidates=[]
    for v in protocol_cues(lines):
        a,b=v['match']
        hits=[(sn,picked) for p,q,sn,picked in cited.get(v['page'],[]) if p<=a<=b<=q]
        ids=sorted({sn for sn,_ in hits})
        fixed=any(flag for _,flag in hits)
        important=v['kind'] in list(prompts)[:5]
        question=prompts.get(v['kind'],'按实际研究条件复查，和主线无关时略过。')
        rank=9 if fixed else 0 if important and not hits else 1 if important else 2 if not hits and v['kind'] in prompts else 3
        candidates.append(dict(v,priority=rank,citing=ids,setup_link=fixed,question=question))
    yield from sorted(candidates,key=lambda v:v['priority'])

def review_context(book):
    if not getattr(book,'lines',None) or not getattr(book,'occasion',None) or len(book.pages)<2:return []
    return list(coverage(book.lines,book.pages))

def attach_setup(book,refs,value,speech):
    """Record a short statement once; project it and optionally place it in the oral explanation."""
    from deck import ensure
    ensure(isinstance(value,(tuple,list)) and len(value)==2 and all(isinstance(v,str) and v.strip() for v in value),
           'setup=(reference addresses, condition)')
    sources,sentence=[s.strip() for s in value]
    ensure('{' not in sentence and '\n' not in sentence and '}' not in sentence,'use a plain short method condition')
    records=[]
    for r in book.refs(sources):
        if r not in refs:refs.append(r)
        i=refs.index(r)+1
        if any(t['source']==i for t in records):continue
        records.append(dict(source=i,page=r['page'],quote=r['quote']))
    marker='{{setup}}'
    ensure(speech.count(marker)<=1,'use setup once')
    return speech.replace(marker,sentence),dict(text=sentence,spoken=marker in speech,sources=records)

def check_setup(page,slide):
    from deck import norm
    tag=page.get('setup_note')
    if not tag:return []
    if not (tag.get('sources') and norm(tag.get('text',''))):return ['missing condition source']
    for r in tag['sources']:
        i=r.get('source')
        if type(i) is not int or not 1<=i<=len(page['sources']):return ['missing condition citation']
        src=page['sources'][i-1]
        if r.get('page')!=src.get('page') or r.get('quote')!=src.get('quote'):return ['verify original condition passage']
    text=norm(tag['text'])
    if [norm(s.get('text','')) for s in slide['shapes'] if s.get('name')=='Setup']!=[text]:
        return ['the projected condition differs from the signed text']
    if tag.get('spoken') and (text not in norm(slide['notes']) or text not in norm(page.get('speech',''))):
        return ['the spoken condition differs from the signed text']
    return []
