"""Cross-check typed observations against the cited excerpts, not against the exported PDF."""
import re
from decimal import Decimal
from collections import defaultdict
from evidence import dec,pairs,NUM,VAL,fields
def key(s):return ' '.join(str(s).casefold().split())
def unit(s):return str(s).replace('％','%').replace('μ','µ').strip()
def refs(s):
    for hit in re.finditer(r'(?i)(\bfig(?:ure)?\.?|\btable|图|表)\s*(\d+)(?!\d)',s):
        yield ('figure' if hit[1].lower().startswith('fig') or hit[1]=='图' else 'table'),hit[2]
def sentence(text):
    pattern=r'(?i)\b([\w.-]+)\s+and\s+([\w.-]+)\s+(?:were|are|measured)\s+('+NUM+r')\s*([a-z%µμ]+)\s+and\s+('+NUM+r')\s*([a-z%µμ]+),?\s+respectively\b'
    for m in re.finditer(pattern,text):
        yield key(m[1]),dec(m[3]),unit(m[4])
        yield key(m[2]),dec(m[5]),unit(m[6])

def check(page,slide):
    outputs=[]
    lookup=defaultdict(set)
    citations=defaultdict(set)
    def log(obj,label,value,state,detail):
        outputs.append(dict(object=str(obj),label=label,value=str(value),status=state,detail=detail))
    for a in page['sources']:
        for label,value,u in [*pairs(a['quote']),*sentence(a['quote'])]:
            lookup[(label,'')].add((value,u))
        if 'columns' in a:
            row=a.get('row','').strip()
            q=a['quote'].strip()
            if not row or not q.startswith(row):raise ValueError("source row prefix mismatch")
            ns=[dec(m[1]) for m in VAL.finditer(q[len(row):])]
            for col in a['columns']:
                i=col['index']
                if type(i)!=int or not 1<=i<=len(ns):raise ValueError("missing numeric column")
                lookup[(key(a.get('label',row)),key(col['metric']))].add((ns[i-1],unit(col['unit'])))
        for kind,no in refs(a['quote']):citations[kind].add(no)
    for fact in page.get('facts',[]):
        index=fact['source']
        if type(index)!=int or not 1<=index<=len(page['sources']):raise ValueError("invalid source index")
        q=page['sources'][index-1]['quote']
        val=dec(fact['value'])
        label=key(fact['label'])
        metric=key(fact['metric'])
        row=key(fact.get('row',label))
        numbers=[dec(m[1]) for m in VAL.finditer(q)]
        pos=fact.get('number')
        if not row or row not in key(q) or val not in numbers or (pos is not None and
               (type(pos)!=int or not 1<=pos<=len(numbers) or numbers[pos-1]!=val)):
            raise ValueError("source row/value not found for "+label+" "+metric)
        lookup[(label,metric)].add((val,unit(fact['unit'])))
    def compare(obj,label,value,u,metric=''):
        k=key(label)
        exact=lookup.get((k,key(metric))) or lookup.get((k,''))
        u=unit(u)
        if not exact and not metric:
            exact={pt for (name,m),pts in lookup.items() if name==k for pt in pts if not u or pt[1]==u}
        if not exact:
            log(obj,str(label),value,'review','no structured comparison for '+str(metric));return
        candidates={n for n,ut in exact if not u or not ut or ut==u}
        same=dec(value) in candidates
        status='conflict' if not same else ('match' if len(exact)==1 and u and (dec(value),u) in exact else 'review')
        log(obj,str(label),value,status,dict(metric=metric,unit=u,expected=sorted([str(n),ut] for n,ut in exact)))
    def axis(name):
        m=re.search(r'[（(]([^()（）]+)[）)]\s*$',name)
        return (name[:m.start()].strip(),m[1]) if m else (name,'')
    for s in slide['shapes']:
        if 'chart' in s:
            chart=s['chart']
            measure,units=axis(s.get('axis_label',''))
            for name,values in chart.get('series',[]):
                label=name if len(chart['series'])>1 or not measure else measure
                for category,v in zip(chart.get('categories',[]),values):
                    if v is not None:compare(s['id'],category,v,units,label)
        rows=s.get('table',[])
        for i,row in enumerate(rows[1:],1):
            for j,v in enumerate(row[1:],1):
                m=re.fullmatch(r'\s*('+NUM+r')\s*([%％A-Za-zµμ]*)\s*',v)
                if m:
                    label,u=axis(rows[0][j])
                    compare(f"{s['id']}[{i},{j}]",row[0],m[1],m[2] or u,label)
    texts=[('claim',page['claim']),*fields(slide)]
    for obj,t in texts:
        for kind,no in refs(t):
            ids=citations[kind]
            status='match' if no in ids else ('conflict' if ids else 'review')
            log(obj,kind,no,status,sorted(ids))
        for label in set(k[0] for k in lookup if len(k[0])<=55):
            pat=r'(?i)('+NUM+r')\s*([A-Za-z%µμ]+)\s+for\s+'+re.escape(label)+r'(?!\w)'
            for m in re.finditer(pat,t):compare(obj,label,m[1],m[2])
    if not outputs and any(VAL.search(t) for _,t in texts):
        log('page','numeric content','','review','no independent numeric association')
    return outputs
