"""Opt-in cell phrases, plus a serialized read-back on *every* native table.
Coordinates are 1-based in the data area. No model, OCR or automatic ranking.
"""
import re
from decimal import Decimal,localcontext
from deck import ensure,norm

# Only normalize explicit Chinese percent and percentage-point phrases in a review copy.
# Keep the native script, quoted source, marks and rates with a literal '%' unchanged.
_CN='零一二三四五六七八九'
_SCALE='零〇一二三四五六七八九十两百千万亿点'
_WHOLE=r'(?:一百|[二三四五六七八九]?十[一二三四五六七八九]?|[零〇一二三四五六七八九两])'
_CN_RATE=_WHOLE+r'(?:点[零〇一二三四五六七八九]{1,9})?'
_READ=re.compile(
    r'(?<![正负零一二三四五六七八九十百千万亿几数±+−0-9-])百分之\s*('+_CN_RATE+r'|[0-9]{1,3}(?:\.[0-9]{1,9})?)'
    r'(?!['+_SCALE+r'0-9%％‰]|\.\d|\s*个?百分点)'
    r'|(?<!['+_SCALE+r'正负几数第±+−0-9-])(?<!百分之)('+_CN_RATE+r')\s*个?百分点')
def spoken_rates(text):
    """Equivalent written form only. No rounding or attribution by magnitude."""
    variants=[];pieces=[];start=0
    for m in _READ.finditer(text):
        raw=(m[1]or m[2]).replace('〇','零').replace('两','二')
        if raw[0].isascii():v=raw
        else:
            w,_,tail=raw.partition('点')
            if '十'in w:
                a,b=w.split('十')
                n=(_CN.index(a)if a else 1)*10+(_CN.index(b)if b else 0)
            else:n=100 if w=='一百' else _CN.index(w)
            v=str(n)+('.'+''.join(str(_CN.index(x))for x in tail)if tail else '')
        if Decimal(v)>100:continue
        if m[2] and re.search('百分之\\s*$',text[:m.start()]):continue
        u='%'if m[1]else'个百分点'
        nearby=text[max(0,m.start()-14):m.start()]
        down=bool(re.search(r'(?:下降|减少|降低|降|少|低|落后)(?:了|约|近|达|大约|\s)*$',nearby))
        variants.append(dict(phrase=m[0],reading=v,unit=u,downward_word=down))
        pieces.extend((text[start:m.start()],v+u))
        start=m.end()
    return ''.join(pieces)+text[start:],variants

# The same digits can refer to a table number, a count, a rate or a difference.
# Keep these optional candidates separate from literal occurrences in the source.
_UNITS='zero one two three four five six seven eight nine'.split()
_CARD={v:str(i) for i,v in enumerate(_UNITS+'ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split())}
for _n,_name in enumerate('twenty thirty forty fifty sixty seventy eighty ninety'.split(),2):
    _CARD[_name]=str(10*_n)
    for _i in range(1,10):_CARD[_name+' '+_UNITS[_i]]=str(10*_n+_i)
_CARD['one hundred']='100'
_WORDS='|'.join(sorted({w for k in _CARD for w in k.split()},key=len,reverse=True))
_SEP=r'(?:[ \t]*[-‐‑][ \t]*|[ \t]+)'
_HEAD=r'(?:'+_WORDS+r')'
_PREVIOUS=re.compile(r'(?:\b(?:'+_WORDS+r'|point|thousand|million|billion|minus|negative|plus|half|quarter|per)[ ‐‑-]+(?:and +)?|(?:[0-9]+|[+\-−±/]|负|正)\s*)$',re.I)
_WRITTEN=re.compile(
    r'(?<![a-z0-9_.+\-−±/])(?<![0-9],)(?:(?P<number>[0-9]{1,3}(?:\.[0-9]{1,9})?)|'
    r'(?P<words>'+_HEAD+'(?:'+_SEP+_HEAD+r')?(?: +point(?: +(?:'+'|'.join(_UNITS)+r')){1,9})?))'
    r'(?:\s*(?P<pct>[%％])(?![%％‰]|[ \t-]*(?:p\b|points?\b|个?百分点))|\s*(?P<cn>个?百分点)|'
    r'(?:[ \t-]+)(?:(?P<pt>(?:percentage|per ?cent)[ \t-]+points?)|(?P<en>per ?cent))\b(?![ \t-]+points?\b))',re.I)

def rate_phrases(s):
    """Unsigned, explicit rates only. Preserve raw spelling, unit, precision and character offsets."""
    if not re.search(r'[%％]|cent|百分',s,re.I):return
    hits=[]
    for m in _READ.finditer(s):
        if _PREVIOUS.search(s[max(0,m.start()-52):m.start()]):continue
        u=spoken_rates(m[0])[1]
        if u:hits.append((m.start(),m.end(),u[0]['reading'],u[0]['unit']))
    for m in _WRITTEN.finditer(s):
        prev=s[max(0,m.start()-48):m.start()]
        if _PREVIOUS.search(prev)or re.search(r'百分之\s*$',prev):continue
        digits=m['number']
        if not digits:
            a,_,tail=re.sub(_SEP,' ',m['words'].lower()).partition(' point ')
            if a not in _CARD:continue
            digits=_CARD[a]+('.'+''.join(_CARD[x] for x in tail.split())if tail else '')
        if re.match(r'0[0-9]',digits) or Decimal(digits)>100:continue
        hits.append((m.start(),m.end(),digits,'个百分点' if m['pt'] or m['cn'] else '%'))
    edge=0
    for i,j,value,unit in sorted(hits):
        if i<edge:continue
        edge=j
        yield dict(phrase=s[i:j],reading=value,unit=unit,at=i)

def rate_links(text,refs):
    """Align a displayed or spoken rate with same-precision, same-unit forms in *its own* cited passages."""
    keys={}
    for field,s in text.items():
        for x in rate_phrases(s):
            k=(x['reading'],x['unit'])
            v=keys.setdefault(k,dict(reading=k[0],unit=k[1],where=[],candidates=[]))
            if field not in v['where']:v['where'].append(field)
    if not keys:return []
    for j,r in enumerate(refs,1):
        for x in rate_phrases(r.get('quote','')):
            k=x['reading'],x['unit']
            if k in keys:
                keys[k]['candidates'].append(dict(source_index=j,phrase=x['phrase'],at=x['at']))
    return [x for x in keys.values() if x['candidates']]



def check_rate_links(rows,refs):
    cache={}
    for pair in rows:
        ensure(pair['candidates'],'empty rate locator')
        for hit in pair['candidates']:
            j=hit['source_index']
            ensure(type(j)is int and 1<=j<=len(refs),'invalid rate source index')
            if j not in cache:cache[j]=list(rate_phrases(refs[j-1]['quote']))
            check=dict(phrase=hit['phrase'],at=hit['at'],unit=pair['unit'],reading=pair['reading'])
            ensure(type(hit['at'])is int and check in cache[j],'changed percentage, unit or source wording')


def excerpt_marks(pairs,j,raw,limit=300):
    """Show brief, unaltered source fragments at the start and around later rate matches."""
    spans=[]
    for pair in pairs:
        for hit in pair['candidates']:
            if hit['source_index']!=j:continue
            a=hit['at'];b=a+len(hit['phrase'])
            if 0<=a<b<=len(raw) and raw[a:b]==hit['phrase']:
                spans.append((a,b,pair['reading'],pair['unit']))
    spans=sorted(set(spans))
    def clip(at,floor=0):
        if at>=len(raw):return raw[floor:]
        fragment=raw[floor:at]
        # Bound the gap without breaking an English word or removing a matched value.
        cuts=[m.end() for m in re.finditer(r'[.?!。？！](?=\s|[\u3400-\u9fff])',fragment)]
        if cuts and cuts[-1]>=len(fragment)-95:return fragment[:cuts[-1]]
        if re.search(r'[\w.-]$',fragment) and raw[at].isascii() and raw[at].isalnum():
            last=fragment.rfind(' ')
            if last>len(fragment)-28 and last>0:fragment=fragment[:last]
        return fragment
    if not spans:return clip(limit)+('…' if len(raw)>limit else ''),[]
    end=limit;cursor=0;parts=[]
    for a,b,value,unit in spans:
        if a<cursor:continue
        prefix=''
        if a>end+65:
            prefix=clip(end,cursor)+' … '
            cursor=max(end,a-86)
            starts=[m.end() for m in re.finditer(r'[.?!。？！](?:\s+|(?=[\u3400-\u9fff]))',raw[cursor:a])]
            if starts:cursor+=starts[-1]
            elif raw[cursor].isascii() and ' ' in raw[cursor:a-18]:cursor=raw.index(' ',cursor)+1
        parts.append([prefix+raw[cursor:a],raw[a:b],value,unit])
        cursor=b;end=max(end,b+54)
    parts.append([clip(end,cursor)+('…' if end<len(raw) else ''),'','',''])
    return ''.join(bit[0]+bit[1]for bit in parts),parts


def spoken_delta(row,variants):
    """A possible location of a recorded point difference, not proof of its meaning."""
    if '百分点' not in row.get('explanation',''):return None
    value=Decimal(row['value'])
    for v in variants:
        if v['unit']=='个百分点' and Decimal(v['reading'])==abs(value) and (value<0)==v['downward_word']:
            return v['phrase']

CELL=r'R([1-9]\d{0,2})C([1-9]\d{0,2})'
MARK=re.compile(r'\{\{('+CELL+r'(?:-('+CELL+r')|@([1-9]\d{0,8}))?)\}\}',re.I)
ANY=re.compile(r'\{\{\s*[rR]\d')
NUM=re.compile(r'([+\-−]?(?:\d{1,15}(?:\.\d{1,12})?|\.\d{1,12}))(%|‰)?')
def cell(rows,r,c):
    ensure(0<r<len(rows) and 0<c<len(rows[r]) and c<len(rows[0]),f'no table cell R{r}C{c}; exclude header and label column')
    value=str(rows[r][c]).strip()
    ensure(value!='' and '{{' not in value,'empty or ambiguous table cell')
    return dict(at=[r,c],row=str(rows[r][0]),column=str(rows[0][c]),value=value)


def across_columns(row,a,b):
    """Numerical difference from two plain, displayed, equal-precision values. No inferential statistics."""
    values=[NUM.fullmatch(str(row[i]).strip()) for i in (a,b)]
    ensure(all(m and not m[2] for m in values),'need plain numbers with units in the header. Keep intervals intact.')
    x,y=(Decimal(m[1].replace('−','-')) for m in values)
    ensure(x.as_tuple().exponent==y.as_tuple().exponent,'mixed precision. Explain rounding separately.')
    with localcontext() as ctx:
        ctx.prec=40
        return format(x-y,'f')


def audit_difference(data,calc):
    if data[0]!=calc['source_headers']+[calc['header']] or len(data)!=len(calc['rows'])+1:
        return ['changed column headings or row count for derived difference']
    errors=[]
    a,b=calc['minuend'],calc['subtrahend']
    for j,(row,spec) in enumerate(zip(data[1:],calc['rows']),1):
        try:
            if (row[0]!=spec['label'] or row[a]!=spec['left'] or row[b]!=spec['right'] or
                row[-1]!=spec['value'] or row[-1]!=across_columns(row,a,b)):errors.append(f'check derived data row {j}')
        except (ValueError,TypeError,IndexError):errors.append(f'check derived data row {j}')
    return errors

def count_range(percent,n):
    """Inclusive feasible range for one unweighted percentage, nearest half up.
    No enumeration or re-rounding of intermediate percentages. None if impossible.
    Use only with a documented assumption and denominator, never to infer an average.
    """
    from projection import compact
    x=compact(percent).strip()
    ensure(re.fullmatch(r'(?:0|[1-9]\d{0,2})(?:\.\d{1,12})?%',x) and type(n) is int and 0<n<10**9,
           'state the printed simple percentage and positive integer denominator')
    t=Decimal(x[:-1])
    ensure(0<=t<=100,'rate must be in [0,100]')
    scale=10**(-t.as_tuple().exponent)
    value=int(t*scale)
    step=200*scale
    lo=max(0,((2*value-1)*n+step-1)//step)
    hi=min(n,((2*value+1)*n-1)//step)
    return (lo,hi) if lo<=hi else None

def unique_count(percent,n):
    """Single unweighted binomial proportion. Reject rounding ties and ambiguous or impossible counts."""
    from projection import compact,position
    s=compact(percent).rstrip('%').strip()
    position(s)
    ensure(type(n) is int and 0<n<1_000_000_000,'need a positive integer trial count')
    scale=10**len(s.partition('.')[2])
    ticks=int(Decimal(s)*scale)
    lower=(ticks*2-1)*n;upper=(ticks*2+1)*n;step=200*scale
    lo=max(0,(lower+step-1)//step);hi=min(n,upper//step)
    ensure(lo==hi and lower<lo*step<upper,
           'rounded percentage and denominator do not determine a unique count away from rounding ties. Keep the original rate.')
    return lo

def step_counts(n,steps,overall=None):
    """Only for a simple sequence where every success reaches the next step, once."""
    ensure(type(n) is int and 0<n<10**9 and isinstance(steps,(tuple,list)) and 0<len(steps)<=100,
           'give total trials and one or more percentages for a simple chain')
    def count(x,base):
        ensure(base>0,'no trials left at this step. Never identify 0/0 with a zero rate.')
        ensure(isinstance(x,str)and re.fullmatch(r'(?:100(?:\.0{1,3})?|0|[1-9][0-9]?|(?:0|[1-9][0-9]?)\.[0-9]{1,3})[%％]?',x.strip()),
               'give percentages as printed (0 to 100, at most three decimals, optional %)')
        return unique_count(x.strip().rstrip('%％'),base)
    m=n;parts=[]
    for x in steps:
        k=count(x,m)
        parts.append(f'{k}/{m}')
        m=k
    if overall is not None:
        ensure(m==count(overall,n),'final count disagrees with the stated overall rate. Check denominators and cohort.')
    return parts,f'{m}/{n}'


def integer_quoted(n,source):
    """Literal occurrence is a necessary check only. It does not verify the meaning of n."""
    from projection import compact
    return re.search(r'(?<![A-Za-z_0-9.+\-−])(?<![0-9] )(?<![0-9],)'+str(n)+r'(?![A-Za-z_0-9]|[.,][0-9]|\s*[%‰])',compact(source)) is not None

def document_counts(spec,denominators,refs,lookup):
    required={t['denominator'] for t in (spec or {}).get('reads',[]) if 'denominator' in t}
    if not required and denominators is None:return
    ensure(required and isinstance(denominators,dict) and all(type(n) is int for n in denominators)
           and required==set(denominators),'map each declared trial count to its own passage, e.g. denominators={20:"4.8-9"}')
    for n,key in denominators.items():
        ref=lookup(key)
        ensure(integer_quoted(n,ref['quote']),'trial count not printed as a separate integer in '+str(key))
        if ref not in refs:refs.append(ref)
        spec.setdefault('trial_sources',[]).append(dict(n=n,source=refs.index(ref)+1,page=ref['page'],quote=ref['quote']))

def valid_counts(page):
    spec=page.get('cell_fields') or {}
    needed={t['denominator'] for t in spec.get('reads',[]) if 'denominator' in t}
    for item in spec.get('trial_sources',[]):
        i=item.get('source',0)
        if type(i) is not int or not 1<=i<=len(page.get('sources',[])):return False
        ref=page['sources'][i-1];n=item.get('n')
        if (n not in needed or item.get('page')!=ref.get('page') or item.get('quote')!=ref.get('quote')
            or not integer_quoted(n,ref['quote'])):return False
        needed.remove(n)
    return not needed

def read(template,rows,where):
    track=[]
    def expand(m):
        first=cell(rows,int(m[2]),int(m[3]))
        trace=dict(field=where,marker=m[0],cells=[first],kind='literal')
        raw=first['value']
        if m[7]:
            from projection import configure
            ensure(where in ('speech','answer'),'derived counts belong in spoken text or an answer')
            ensure(re.search(r'复算|推算|折算|换算|按[表原].{0,8}算|implied|derived|recalculat|reconstruct|calculat|infer(?:red)?\b',template,re.I),
                   'clearly label counts reconstructed from rounded rates')
            ensure(not re.match(r'\s*[%％‰]',template[m.end():]),'do not append % to a fraction')
            configure(dict(kind='table',rows=rows),[first['at'][1]],'conference')
            ensure(not re.search(r'加权|均值|平均|中位|估计|校正|调整后|汇总量|\b(?:weighted|average|averaged|mean|median|estimated|adjusted|macro|micro|aggregated)\b',
                                 ' '.join([str(rows[0][0]),first['column'],first['row']]),re.I),
                   'never convert an average, estimate or weighted rate to a simple count')
            n=int(m[7]);k=unique_count(raw,n);raw=f'{k}/{n}'
            trace.update(kind='implied count from a simple rate',numerator=k,denominator=n)
        elif m[4]:
            other=cell(rows,int(m[5]),int(m[6]))
            ensure(first['at'][1]==other['at'][1] and first['at'][0]!=other['at'][0],
                   'subtract distinct rows of one measure only. Use two literal references for unlike columns.')
            pair=[NUM.fullmatch(o['value']) for o in (first,other)]
            ensure(all(pair) and pair[0][2]==pair[1][2],'use plain values of like unit. Do not subtract intervals, censored values or ±.')
            a,b=[Decimal(x[1].replace('−','-')) for x in pair]
            ensure(a.as_tuple().exponent==b.as_tuple().exponent,'different printed precision; show the two observations and justify rounding')
            with localcontext() as ctx:
                ctx.prec=50
                v=a-b
                raw=format(v if v else abs(v),'f')
            trace['cells'].append(other)
            trace['kind']='difference of printed values'
            trace['printed_unit']=pair[0][2] or None
            suffix=template[m.end():].lstrip()
            pct=pair[0][2] or ('%' if re.search(r'[%％]',first['column']) else None)
            if pct:
                label=r'(?:个?百分点|percentage points?\b|pp\b)' if pct=='%' else r'(?:个?千分点|per mille points?\b)'
                ensure(re.match(label,suffix,re.I),'state percentage points (or per mille points) for a difference of rates')
        elif raw.endswith(('%','‰')) and template[m.end():].lstrip().startswith(('%','‰','％')):
            raise ValueError('the displayed cell already includes a unit')
        trace['printed']=raw
        track.append(trace)
        return raw
    text=MARK.sub(expand,template)
    ensure(not ANY.search(text),'invalid table field. Try {{R1C1}}, counted from the first data cell.')
    return text,track

def spoken_order(page):
    """Compare three linked expressions in one direct subtraction. Do not infer group aliases."""
    points=(page.get('cell_fields') or {}).get('templates',{})
    pairs=[];hints=[]
    end=re.compile(r'[。！？!?；;\n]|(?<=[a-zA-Z0-9])\.(?=\s|$)')
    caution=re.compile(r'绝对值|不应|不能|请勿|不要|而非|反向|取反|相反数|如果|假定|假如|假设|怎么|如何|是否|换算|相对|除以|乘以|[+×÷=<>*/]|(?i:\b(?:absolute|reverse|rather|instead|not|never|relative|whether|if|multiply|divide|suppose|negate)\b)')
    direct=re.compile(r'^\s*(?:[%％‰]|[\u4e00-\u9fff]{1,4}|[a-zA-Zµμ°]{1,6})?\s*(?:[−－-]|减去|减掉|减(?!少|为|低|至|到|幅|小|弱|半|轻)|扣除|\bminus\b|\bless\b|\bsubtract(?:ing)?\b)(?P<who>.*)$',re.I)
    result=re.compile(r'得|结果|相差|差值|差为|等于|即|是|为|=|≈|\b(?:is|equals?|gives?|yields?|leaves?|get|difference|result)\b',re.I)
    def name(m):return f'R{m[2]}C{m[3]}'
    for part,text in points.items():
        if part=='question' or not isinstance(text,str):continue
        refs=list(MARK.finditer(text))
        for a,b,diff in zip(refs,refs[1:],refs[2:]):
            if any(c[4] or c[7] for c in (a,b))or not diff[4]:continue
            if a[3]!=b[3] or name(a)==name(b):continue
            gap=text[a.end():b.start()].strip()
            tail=text[b.end():diff.start()].strip()
            if len(gap)>35 or len(tail)>35 or end.search(gap+tail):continue
            if not result.search(tail)or tail.count('=')>1:continue
            lead=end.split(text[max(0,a.start()-40):a.start()])[-1]
            after=end.split(text[diff.end():diff.end()+22])[0]
            if (caution.search(lead+gap+tail.replace('=','')) or re.search(r'[0-9]',tail)
                    or re.search(r'绝对值|取反|相反数|相对|[+*/×÷]|\b(?:absolute|relative|multiplied by|times)\b',after,re.I)):continue
            # "subtract A from B" and "B minus A" use a different surface order.
            if (re.search(r'\bsubtract(?:ing)?\s*$',lead,re.I)
                 and re.fullmatch(r'(?:[%‰％]|[a-zµμ°]{1,6})?\s*from\b.{0,22}',gap,re.I)):
                x,y=name(b),name(a)
            elif (direct.match(gap)and not re.search(r'[,，:：]|\d\s*[%％‰]|\bless than\b',gap,re.I)):
                x,y=name(a),name(b)
            else:continue
            if re.search(r'比率|比例差的|平方|倍|大小顺序|百分之|[−－-]|\b(?:times|ratio|percent of)\b',tail,re.I):continue
            expected=x+'-'+y
            written=diff[1].upper()
            pairs.append(dict(field=part,read=expected,formula=written,same=written==expected))
            if written!=expected:
                h=f'{part} 文字中的减法为 {expected}，差值公式为 {written}。核对组别、列名和相减顺序，先确认哪一项是参照。'
                if h not in hints:hints.append(h)
    return pairs,hints




def paired_literals(page,rows):
    """Check a direct numeric predicate between two literal, same-column references."""
    from compare_facts import _SKIP
    points=(page.get('cell_fields')or{}).get('templates',{})
    hints=[]
    for part,text in points.items():
        if part=='question' or not isinstance(text,str):continue
        refs=list(MARK.finditer(text))
        for a,b in zip(refs,refs[1:]):
            if a[4]or a[7]or b[4]or b[7]or a[3]!=b[3]or a[2]==b[2]:continue
            middle=text[a.end():b.start()]
            if len(middle)>40 or re.search(r'[。！？；;!?,，\n]|[\d<>≤≥=±]|倍|差值|之差|比值|乘|除|减|增长|下降',middle):continue
            tokens=list(re.finditer(r'高于|大于|低于|小于|等于|\b(?:higher than|larger than|lower than|greater than|smaller than|less than|equal to|equals)\b',middle,re.I))
            if len(tokens)!=1:continue
            link=tokens[0]
            if not re.fullmatch(r'\s*(?:[%‰％]|[a-zA-Zµμ°]{1,7}|[\u4e00-\u9fff]{1,3})?\s*(?:is|was|是|就|也|则)?\s*',middle[:link.start()],re.I):continue
            pre=re.split(r'[。！？!?；;\n]',text[max(0,a.start()-46):a.start()])[-1]
            post=re.split(r'[。；;\n]',text[b.end():b.end()+20])[0]
            immediate=re.split(r'[,，：:]',post)[0]
            if (_SKIP.search(pre+middle+post)
                    or re.search(r'如果|假定|假使|设想|为例|预计|推测|是否|假如|倘若|约为|并非|未能|怎么|如何|why|how|suppos',pre,re.I)
                    or re.search(r'取反|的平方|次方|平方根|绝对|相对|不等|并非|尚|为什么|怎么|大致|近似|约|几乎|接近|增幅|降幅|涨幅|倍|乘|除|[×*+=/÷±−-]|\d|(?i:\b(?:roughly|approximately|about|almost|times|inverted|why|how|multiplied|divided)\b)',middle+immediate)):continue
            x,y=[cell(rows,int(m[2]),int(m[3]))for m in (a,b)]
            first,second=[NUM.fullmatch(r['value']) for r in (x,y)]
            if not(first and second and first[2]==second[2]):continue
            v,w=[Decimal(m[1].replace('−','-'))for m in (first,second)]
            op=link[0].lower()
            sense=(1 if op in ('高于','大于','higher than','greater than','larger than') else
                   -1 if op in ('低于','小于','lower than','smaller than','less than')else 0)
            if sense!=((v>w)-(v<w)):
                s=f"{part} 中的“{link[0]}”与同一列的两个读数可能不符。{x['column']}，{x['row']} 为 {x['value']}，{y['row']} 为 {y['value']}。复核比较方向。"
                if s not in hints:hints.append(s)
    return hints



def attach(title,speech,qa,table):
    fields={'claim':title,'speech':speech}
    if qa and isinstance(qa,(list,tuple)) and len(qa)==2:fields.update(question=qa[0],answer=qa[1])
    if not any(isinstance(s,str) and ANY.search(s) for s in fields.values()):return title,speech,qa,None
    ensure(table and table.get('kind')=='table','cell fields belong to one native table')
    spec=dict(templates={},reads=[])
    for where,t in list(fields.items()):
        if ANY.search(t):
            fields[where],track=read(t,table['rows'],where)
            spec['templates'][where]=t
            spec['reads'].extend(track)
    if 'question' in fields:qa=(fields['question'],fields['answer'])
    return fields['claim'],fields['speech'],qa,spec

def projection_text(blocks,point,table,spec=None):
    """Bind body sentences before line wrapping. A point only selects an existing passage."""
    spec=spec or dict(templates={},reads=[])
    def convert(t,register=True):
        if isinstance(t,dict):return {convert(a):convert(b) for a,b in t.items()}
        if isinstance(t,(list,tuple)):return type(t)(convert(s) for s in t)
        if not isinstance(t,str) or not ANY.search(t):return t
        ensure(table and table.get('kind')=='table','body cell references require one native table')
        key='body'+str(len(spec['templates'])+1)
        text,trace=read(t,table['rows'],key)
        if register:
            spec['templates'][key]=t
            spec['reads'].extend(trace)
        return text
    expanded=convert(blocks)
    return expanded,convert(point,False),spec if spec['reads'] else None

def verify(page,slide,rows):
    """Re-expand *all* fields using saved objects. Compare the full clause, including direction and unit."""
    spec=page.get('cell_fields')
    if not spec:return []
    faults=[];tracks=[]
    if not valid_counts(page):faults.append('verify source passage and denominator of every implied count')
    actual=slide.get('notes',page.get('notes',''))
    head=[s.get('text','') for s in slide.get('shapes',[]) if s.get('name','').lower()=='title']
    by_name={'claim':page['claim'],'speech':page.get('speech','')}
    if page.get('qa'):by_name.update(question=page['qa'][0],answer=page['qa'][1])
    try:
        for name,t in spec['templates'].items():
            value,track=read(t,rows,name)
            tracks.extend(track)
            if name.startswith('body'):
                saved='notes' in slide
                shapes=slide.get('shapes',[]) if saved else page.get('items',[])
                matches=[x for x in shapes if x.get('name') not in ('Title','citation','page_number','Attribution')
                         and norm(x.get('text',''))==norm(value)]
                if not matches:faults.append(['projected wording differs from table',name,value])
                continue
            if norm(value)!=norm(by_name.get(name,'')):faults.append(['field differs from table',name,value])
            if name=='claim':
                if 'notes' in slide and not any(norm(value)==norm(x) for x in head):
                    faults.append(['saved title differs from table',value])
            elif norm(value) not in norm(actual):faults.append(['saved notes differ from table',name,value])
    except (ValueError,TypeError,IndexError,KeyError) as exc:
        faults.append(['cell fields',str(exc)])
    if tracks!=spec.get('reads'):faults.append('bound table heading, label, coordinate or raw value changed')
    return faults

def outline(rows,focus):
    """Show literal column headers with each data row, even if no live phrase was requested."""
    if len(rows)<2 or len(rows[0])<2:return {}
    grid=[]
    for i,row in enumerate(rows[1:],1):
        grid.append(dict(label=row[0],cells=list(row[1:])))
    return dict(headers=list(rows[0]),rows=grid,focus=focus,scope='Visible native cells only. Confirm comparability, source and omissions.')
