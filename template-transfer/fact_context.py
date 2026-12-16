"""Local corroboration. A manuscript row is not evidence for an arbitrary column mapping."""
import re
from collections import Counter
from decimal import Decimal
from evidence import NUM,VAL,dec

UNITS={'秒':'s','毫秒':'ms','微秒':'µs','纳秒':'ns','分钟':'min','千克':'kg','克':'g','米':'m',
       '毫米':'mm','厘米':'cm','百分比':'%','百分数':'%','帧每秒':'fps','赫兹':'Hz','摄氏度':'°C'}
def normalized_unit(s):
    u=str(s).strip().replace('％','%').replace('μ','µ')
    return UNITS.get(u,u)

def mentioned(token,text):
    return bool(token and re.search(r'(?<![A-Za-z0-9])'+re.escape(str(token))+r'(?![A-Za-z0-9])',text,re.I))

def locate(quote,full):
    """Return 1-based source line plus nearby header candidates for a uniquely located excerpt."""
    if not full:return None,[]
    lines=[' '.join(line.split()) for line in full.splitlines()]
    text=' '.join(lines)
    q=' '.join(quote.split())
    i=text.find(q)
    if i<0 or text.count(q)!=1:return None,[]
    n=0
    for j,line in enumerate(lines):
        if n+len(line)>i:break
        n+=len(line)+1
    headers=[]
    for k in range(j-1,max(-1,j-48),-1):
        t=lines[k]
        if re.match(r'(?i)^(table|fig\.?|figure)\s*[0-9]',t):break
        if not t or len(t)>230 or len(VAL.findall(t))>=3 or t.endswith(('.','。')):continue
        if len(t.split())<=2 or re.search(r'[%()↑↓]|(?:[A-Z]{2,})',t) or len(t.split())<=8:
            headers.append((k+1,t))
    return j+1,headers

def signature(text):
    return re.sub(r'[\s.\-_*＊†‡]','',str(text)).casefold()

def direct_header(r,metric):
    """Only a flat, unambiguous header can identify a column. Repeated labels stay undecided."""
    if not metric:return None
    metric=signature(metric)
    if not metric:return None
    stubs=('network','model','models','method','methods','dataset','group','name','variant','模型','方法','组别','数据集')
    for no,text in r['headers']:
        title=re.sub(r'(?<=[A-Za-z])(?:\s+|-)(?=\d+\b)','',text)
        if re.search(r'[,，;；:：]|(?<![A-Za-z])\d+[.%]',title):continue
        parts=title.split()
        words=[signature(x) for x in parts]
        if metric not in words:
            if words[0] in stubs and len(words)>1:return None
            continue
        n=len(r['values'])
        if len(words) not in (n,n+1) or len(set(words))!=len(words):return None
        # Require a missing row-heading or a conventional stub, not an arbitrary lead-in.
        if len(words)==n+1 and words[0] not in stubs:return None
        if metric not in words[-n:]:return None
        return dict(column=words[-n:].index(metric)+1,header_line=no,header=text)
    return None

def unit_in(u,text):
    if not u:return False
    if u in ('%','‰'):return u in text.replace('％','%')
    return bool(re.search(r'(?<![A-Za-z])'+re.escape(u)+r'(?![A-Za-z])',text))

def raw_rows(page,contexts,log):
    rows=[]
    for idx,a in enumerate(page['sources'],1):
        name=a.get('row','').strip()
        q=a['quote'].strip()
        if not name or not q.startswith(name):continue
        label=a.get('label',name)
        line=q[len(name):]
        nums=list(VAL.finditer(line))
        if not nums:continue
        units=[]
        for m in nums:
            u=re.match(r'([%％‰°A-Za-zµμ/]+)',line[m.end():])
            units.append(normalized_unit(u[1]) if u else '')
        line_no,headers=locate(q,contexts[idx-1] if contexts else '')
        excerpt=' '.join(b['quote'] for b in page['sources'] if (b.get('file'),b.get('page'))==(a.get('file'),a.get('page')))
        rows.append(dict(index=idx,label=label,row=name,values=[dec(m[1]) for m in nums],warnings=set(),
                         direct=mentioned(label,name),suffix=units,line=line_no,headers=headers,
                         excerpt=excerpt+' '+' '.join(t for _,t in headers)))
    warned=set()
    for r in rows:
        idx=r['index']
        a=page['sources'][idx-1]
        def alert(label,value,reason,state='review'):
            key=(a.get('file'),a.get('page'),label,value,reason)
            if key not in warned:log('source '+str(idx),label,value,state,reason,sources=[idx])
            warned.add(key)
        if not r['direct']:
            other=[t for t in rows if mentioned(r['label'],t['row'])]
            swapped=any(mentioned(t['label'],r['row']) and not t['direct'] for t in other)
            if swapped:r['warnings'].add('*')
            alert(r['label'],r['row'],'row aliases point to each other' if swapped else 'row alias needs original header',
                  'conflict' if swapped else 'review')
        for col in a.get('columns',[]):
            pos=col['index']
            if type(pos)!=int or not 1<=pos<=len(r['values']):continue
            u=normalized_unit(col['unit'])
            suffix=r['suffix'][pos-1]
            header=direct_header(r,col['metric'])
            if header and header['column']!=pos:
                r['warnings'].add(col['metric'])
                alert(col['metric'],pos,'source header line '+str(header['header_line'])+' suggests column '+str(header['column']))
            if suffix and u and u!=suffix:
                r['warnings'].add(col['metric'])
                alert(col['metric'],u,'source value carries '+suffix,'conflict')
            elif u and not suffix and not unit_in(u,r['excerpt']):
                alert(col['metric'],u,'unit not independently located in cited row or header')
    return rows

def summary(records):
    counts=Counter(r['status'] for r in records)
    points=[r for r in records if r['status']=='match' and isinstance(r.get('detail'),dict)]
    unique={(r['label'],r['detail']['metric'],r['detail']['unit'],dec(r['value'])) for r in points}
    return dict(match=counts['match'],conflict=counts['conflict'],review=len(records)-counts['match']-counts['conflict'],
                numeric_locations=len(points),distinct_label_metric_unit_values=len(unique),
                with_flat_header=sum(bool(r.get('header')) for r in points))

CH='零一二三四五六七八九'
def spoken(s):
    a,b=s.split('点')
    n=part=0
    for c in a:
        if c in CH:part=part*10+CH.index(c)
        else:
            n+=(part or 1)*{'十':10,'百':100,'千':1000}[c]
            part=0
    return Decimal(str(n+part)+'.'+''.join(str(CH.index(c)) for c in b))

def context_checks(page,slide,series,raw,log):
    if not slide['shapes'] and not slide['notes']:return
    snippets=[('claim',page['claim']),('notes',slide['notes'])]
    snippets.extend((str(s['id']),s['text']) for s in slide['shapes'] if s.get('text'))
    excerpts=' '.join(a['quote'] for a in page['sources'])
    pages={str(a['page']) for a in page['sources'] if 'page' in a}
    present={n for _,_,_,_,ys in series for n in ys if n is not None}
    values={n for r in raw for n in r['values']}
    data=[(o,m,u,x,y) for o,m,u,x,y in series if len(y)==2 and None not in y]
    axis_units={u for _,_,u,_,_ in series if u}
    gaps={abs(y[1]-y[0]) for _,_,u,_,y in data if u=='%'}
    percentages={}
    for r in raw:
        for col in page['sources'][r['index']-1].get('columns',[]):
            if normalized_unit(col['unit'])=='%':
                percentages.setdefault(col['metric'],[]).append(r['values'][col['index']-1])
    gaps.update(abs(y[1]-y[0]) for y in percentages.values() if len(y)==2)
    for obj,t in snippets:
        def issue(label,value,detail,state='review'):
            log(obj,label,value,state,detail)
        if re.search(r'论文|原文|PDF|[图表]\s*\d+|\b(?:Fig|Table)',t,re.I):
            for m in re.finditer(r'第\s*(\d+(?:\s*[、,，]\s*\d+)*)\s*页|\bPDF\s*p{1,2}\.\s*(\d+(?:\s*[,，]\s*\d+)*)',t,re.I):
                for p in re.findall(r'\d+',m[1] or m[2]):
                    if pages and str(int(p)) not in pages:
                        issue('source page',p,'cited physical pages '+', '.join(sorted(pages)),'conflict' if '第' in m[0] and len(pages)==1 else 'review')
        if not series:continue
        for m in re.finditer('单位(?:为|是|[:：])?\\s*('+'|'.join(sorted(UNITS,key=len,reverse=True))+r'|[A-Za-zµμ/]+|[%％])',t):
            u=normalized_unit(m[1])
            if axis_units and u not in axis_units:
                issue('unit',u,'visible units '+', '.join(sorted(axis_units)),'conflict' if len(axis_units)==1 else 'review')
        for m in re.finditer(r'(?<![A-Za-z0-9_.])('+NUM+r')\s*([%％]?)\s*(?:→|->|⇒)\s*('+NUM+r')\s*([%％A-Za-zµμ/]*)',t):
            first,last=dec(m[1]),dec(m[3])
            u=normalized_unit(m[4] or m[2])
            choices={tuple(y) for _,_,ut,_,y in data if (not u or not ut or ut==u) and (first==y[0] or last==y[1])}
            if choices and (first,last) not in choices:
                issue('comparison',m[0],'visible pair '+str(sorted(tuple(map(str,v)) for v in choices)),'conflict' if len(choices)==1 and (first not in values or last not in values) else 'review')
            elif not choices and any(y==[first,last] for _,_,_,_,y in data):
                issue('comparison unit',m[0],'pair found, check unit')
            elif not choices and not {first,last}<=values:
                issue('comparison',m[0],'pair not anchored to a two-point series')
        chinese='['+CH+'十百千]+点['+CH+']+'
        for m in re.finditer('('+NUM+'|'+chinese+r')\s*个百分点',t):
            v=spoken(m[1]) if '点' in m[1] else dec(m[1])
            if gaps and abs(v) not in gaps:
                issue('percentage-point difference',v,'paired absolute gaps '+str(sorted(map(str,gaps))))
        for m in re.finditer('('+chinese+')',t):
            v=spoken(m[1])
            if v not in present|values and not t[m.end():].lstrip().startswith('个百分点'):
                issue('spoken value',v,'value absent from chart, table and cited rows')
        # A direction-only edit makes otherwise identical claim and slide text inconsistent.
        for left,right in (('更高','更低'),('更短','更长'),('更快','更慢'),('增加','减少'),('上升','下降'),('高于','低于'),('大于','小于')):
            if obj=='claim':break
            a,b=page['claim'].strip('。 '),t.strip('。 ')
            if any(a.count(x)==1 and a.replace(x,y)==b for x,y in ((left,right),(right,left))):
                issue('claim direction',b,'opposite to '+a,'conflict')
        if data:
            moves=[(y[1]>y[0])-(y[1]<y[0]) for _,_,_,_,y in data]
            if len(set(moves))==1:
                for m in re.finditer(r'(?:均|都)(高于|低于|大于|小于)',t):
                    if moves[0]!=(1 if m[1] in ('高于','大于') else -1):
                        issue('comparison order',m[0],'check subject order against displayed series')
            trends=re.findall(r'上升|下降|升高|降低|增加|减少',t)
            if len(trends)==len(data)==2 and set(moves)=={-1,1} and len(set(trends))==1:
                issue('comparison direction',t,'two displayed columns move in opposite directions')
        # Experimental identifiers must use a value observed for the same key.
        for pattern in (r'(?<!\w)(\d+)-([A-Za-z]{2,})(?![A-Za-z])',r'\b([A-Z][a-z]{2,})\s+(\d+)(?![.\d])'):
            for m in re.finditer(pattern,t):
                k=1 if m[1].isalpha() else 2
                if m[k].lower() in ('fig','figure','table'):continue
                valid={z[3-k] for z in re.finditer(pattern,excerpts) if z[k]==m[k]}
                if valid and m[3-k] not in valid:
                    issue('test condition',m[0],'source variants '+str(sorted(valid)))
        # A translated language-pair label can disagree with the actual selected series.
        codes={'英':'EN','德':'DE','法':'FR','中':'ZH','西':'ES','日':'JA','俄':'RU','韩':'KO','意':'IT'}
        names={m.upper() for _,m,_,_,_ in series if m and re.fullmatch('[a-zA-Z]{2}-[a-zA-Z]{2}',m)}
        if names:
            for a,b in re.findall('(['+''.join(codes)+'])(['+''.join(codes)+'])翻译',t):
                if codes[a]+'-'+codes[b] not in names:
                    issue('language pair',a+b,'visible series '+str(sorted(names)))
