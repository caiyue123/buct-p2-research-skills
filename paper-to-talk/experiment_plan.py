"""Plan experiments by exhibit and source. Never synthesize missing conditions or conclusions."""
import re
from pathlib import Path
from decimal import Decimal, InvalidOperation
from collections import defaultdict
from deck import norm

from originals import SERIES,series
def _label(prefix):
    return re.compile(r'(?i)'+SERIES+r'(?<![A-Za-z])(?P<kind>table|tab\.?|fig(?:ure)?\.?|图|表)\s*(?P<n>'+prefix+r'?\d+(?:\.\d+)*)(?!\d|\.\d)')
EXHIBIT=_label('[sA]')
LOOKUP=_label('[A-Z]')  # Broader only in the advisory reading index.
CUES=[
 ('样本与对照',r'\b(?:sample size|excluded?|excluding|subset|matched|pair(?:ed|ing)|baseline|reference (?:set|group|system)|validation set|test set|participants|controls?)\b|样本|配对|入组|剔除|基准组'),
 ('实施条件',r'\b(?:batch size|hardware|inference time|deployed|warm[- ]?up|protocol|trained (?:on|for)|random (?:seed|initial)|\d+ (?:times|runs?|trials?|replications?|iterations?|events?|repeats?|subjects?))\b|(?:测量|重复|试验|运行)\s*\d+\s*(?:次|组)|随机种子'),
 ('量与算法',r'\b(?:defined as|computed (?:as|by|over)|calculated (?:as|by|over)|averag(?:e|ed) (?:across|over)|relative to|denominator|absolute (?:error|difference)|median|percentile|standard deviation|confidence interval)\b|分母|百分位|定义为|中位数|置信区间'),
 ('边界与例外',r'\b(?:except (?:for|that)|cannot|caution|limitation[s]?|in contrast|uncertain(?:ty)?|unlike|not (?:statistically |necessarily |directly )?(?:significant|comparable|imply))\b|例外|不一定|局限|无法判断')]
CUES=[(k,re.compile(p,re.I)) for k,p in CUES]

def exhibits(s,pattern=EXHIBIT):
    for m in pattern.finditer(s):
        table=m['kind'].lower().startswith(('tab','表'))
        yield series(m[0])+('表' if table else '图')+m['n'].upper()

def outline(lines,task):
    """Bounded references into the numbered physical pages. No fabricated page order."""
    requested=list(dict.fromkeys(exhibits(task)))
    idx=defaultdict(list)
    cues=defaultdict(list)
    for p,rows in enumerate(lines,1):
        for i,line in enumerate(rows):
            key=f'{p}.{i+1}'
            for tag in set(exhibits(line)):
                score=2 if EXHIBIT.match(line) else 1
                idx[tag].append((score,key,line[:100]))
    focus=requested or list(idx)[:6]
    targeted={int(key.split('.')[0]) for tag in focus for _,key,_ in idx[tag]}
    out=['先确定要回答的问题和表中真正可比的行。下面是定位线索，核对原页后再采用。']
    for tag in focus[:12]:
        hits=sorted(idx[tag],key=lambda r:-r[0])
        out.append(tag+'　'+('；'.join(k+' '+t for _,k,t in hits[:2]) or '未定位，查标题、补充材料和扫描页'))
    for p,rows in enumerate(lines,1):
        for i,line in enumerate(rows):
            if re.match(r'^\[?\d+[.\]]?\s+[A-Z][a-z]+,',line):continue
            for kind,pattern in CUES:
                m=pattern.search(line)
                if m:
                    score=(3 if p in targeted else 0)+(2 if re.search(r'\d',line) else 0)
                    if re.search(r'we (?:used|use|measur|report)|\bour\b',line,re.I):score+=2
                    text=line[max(0,m.start()-36):m.end()+65]
                    cues[kind].append((score,p,i+1,text))
    for kind,_ in CUES:
        seen=set();chosen=[]
        for _,p,i,text in sorted(cues[kind],key=lambda r:-r[0]):
            if p in seen or text in chosen:continue
            seen.add(p);chosen.append(text)
            out.append(f'{kind}　{p}.{i}　{text}')
            if len(chosen)==3:break
    if len(focus)>1:
        out.append('先为每张图表分别确认受试对象、固定量、变化量和单位。跨图表换样本或换统计量时，直接说明为何切换。')
    return '\n'.join(out)+'\n'

def as_number(s):
    t=str(s).strip().replace('−','-').replace('％','%')
    if not re.fullmatch(r'[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d{1,3})?\s*%?',t):return None
    try:return Decimal(t.rstrip('%').strip())
    except InvalidOperation:return None

def contrasts(table,choices):
    """Read each column separately. Show numeric direction, even if smaller is preferable."""
    rows=table['rows']
    if len(rows)<3 or len(rows[0])<2 or len({len(r) for r in rows})!=1:return []
    i,j=choices
    if not (0<i<len(rows) and 0<j<len(rows) and i!=j):return []
    result=[]
    for a,b,head in zip(rows[i][1:],rows[j][1:],rows[0][1:]):
        x,y=as_number(a),as_number(b)
        if x is None or y is None or (str(a).endswith(('%','％'))!=str(b).endswith(('%','％'))):continue
        op='>' if x>y else '<' if x<y else '='
        result.append((str(head),str(a),op,str(b)))
    return result

def body(p):
    return ' '.join(str(o.get('text','')) for o in p['items'] if o['kind']=='text'
                    and o.get('name') not in ('citation','page_number'))

def plan(book):
    pages=book.pages
    roots=defaultdict(list)
    flags=[];report=[]
    def add(n,test,text):
        flags.append(dict(page=n,test=test,level='review',detail=text))
    case=getattr(book,'case_file',None)
    file=Path(case).with_name('task.md') if case else None
    required=list(dict.fromkeys(exhibits(file.read_text('utf-8-sig')))) if file and file.exists() else []
    for n,p in enumerate(pages,1):
        names=list(dict.fromkeys(exhibits(' '.join(str(o.get('text','')) for o in p['items'] if o['kind']=='text'))))
        for name in names:roots[name].append(n)
        locs=sorted({r['page'] for r in p['sources']})
        report.append(f"{n}　{p['claim']}　{p['seconds']}s　{' '.join(names)}　原文 {locs}")
    missing=[tag for tag in required if not roots[tag]]
    if missing:add(0,'exhibit_locator','工单提到但可编辑文字未定位 '+ '、'.join(missing)+'。核实是否要求及其图表号。')
    for tag,indices in roots.items():
        if indices:report.append(tag+' → 页 '+','.join(map(str,indices)))
    from reading import review_context
    book.context_review=review_context(book)
    for v in book.context_review[:2]:
        if v['priority']>2:continue
        slide_ids=','.join(str(n) for n in v['citing'])
        intro=('第 '+slide_ids+' 页已引，核对实际讲法。') if slide_ids else '未与现有引句行号对齐。仅相关时补充。'
        add(v['citing'][0] if v['citing'] else 0,'method_context',intro+v['question']+' '+v['at']+' '+v['snippet'])
    notes=' '.join(p['notes'] for p in pages)
    text=' '.join(body(p) for p in pages)
    guard=r'不能|无法|不(?:足|等于|意味|代表|能据|应|宜)|未(?:报告|提供|验证|给出)|限于|仅在|局限|仍需|尚需|does not|cannot|limited to|not necessarily'
    if len(pages)>=3 and not re.search(guard,text+' '+notes,re.I):
        add(len(pages),'scope','未定位明确限制。核实哪一项判断需要独立证据，避免把观察差异当成因果、显著性或普遍结论。')
    for n,p in enumerate(pages,1):
        tables=[o for o in p['items'] if o['kind']=='table']
        comparison=p.get('comparison') or {}
        for ti,t in enumerate(tables):
            q=comparison if comparison.get('table_index',0)==ti else {}
            pair=None
            if q.get('cells') and not q.get('rank'):
                c=q['cells'][0];i,k=c['target']['at'];j,l=c['baseline']['at']
                if k==l and i!=j:pair=(i,j)
            if not pair and len(t['rows'])>=3:pair=(1,2)
            read=contrasts(t,pair) if pair else []
            if not read:continue
            left,right=(str(t['rows'][x][0]) for x in pair)
            report.append(f"第{n}页 {left} 对 {right}，逐列原值，仅表内数值大小。"+
                '；'.join(f'{h} {a}{op}{b}' for h,a,op,b in read[:10]))
            if len({x[2] for x in read})>1:
                report.append('存在方向变化或并列。按列解释优劣与指标口径，勿合成总排名。')
            if q.get('cells'):
                tags=[tag for tag,v in roots.items() if tag.startswith('表') and n in v]
                where=sorted({n}|{v for tag in tags for v in roots[tag]})
                scope=norm(' '.join(pages[i-1]['notes'] for i in where))
                # No automatic judgment on spoken numbers, rounding or free paraphrases.
                def mentioned(s):
                    return re.search(r'(?<![\d.])'+re.escape(norm(s).rstrip('%％'))+r'(?![\d.])',scope)
                if not any(mentioned(a) and mentioned(b) for _,a,_,b in read):
                    add(n,'paired_reading','同表讲稿未同时定位一组对照原值。核实口头读数、对象、单位和跨页指代。中文数字、约数或另选对比请人工判断。')
            if len(p['notes'])<24:
                add(n,'talk','结果页讲稿较短。说明从哪行读起、基准、反例及下一步。')
        for o in p['items']:
            if o['kind'] not in ('image','paper_figure'):continue
            if not re.search(r'图|横轴|纵轴|颜色|照片|画面|中间|方块|箭头|左|右|上方|下方|曲线|节点|色标|散点|axis|figure|panel|photo|frame',p['notes'],re.I):
                add(n,'figure_reading','检查讲稿是否带领读者看图，交代关键图例、参照关系与读图顺序。')
            break
    return report,flags
