"""Opt-in cell phrases, plus a serialized read-back on *every* native table.
Coordinates are 1-based in the data area. No model, OCR or automatic ranking.
"""
import re
from decimal import Decimal,localcontext
from deck import ensure,norm

CELL=r'R([1-9]\d{0,2})C([1-9]\d{0,2})'
MARK=re.compile(r'\{\{('+CELL+r'(?:-('+CELL+r')|@([1-9]\d{0,8}))?)\}\}',re.I)
ANY=re.compile(r'\{\{\s*[rR]\d')
NUM=re.compile(r'([+\-−]?(?:\d{1,15}(?:\.\d{1,12})?|\.\d{1,12}))(%|‰)?')
def cell(rows,r,c):
    ensure(0<r<len(rows) and 0<c<len(rows[r]) and c<len(rows[0]),f'no table cell R{r}C{c}; exclude header and label column')
    value=str(rows[r][c]).strip()
    ensure(value!='' and '{{' not in value,'empty or ambiguous table cell')
    return dict(at=[r,c],row=str(rows[r][0]),column=str(rows[0][c]),value=value)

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
