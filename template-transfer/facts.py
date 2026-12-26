"""Cross-check typed observations against the cited excerpts, not against the exported PDF."""
import re,plot_source
from collections import defaultdict
from evidence import dec,pairs,NUM,VAL,fields
from fact_context import context_checks, raw_rows, normalized_unit, mentioned, direct_header, unit_in, summary
def key(s):return ' '.join(str(s).casefold().split())
def unit(s):return normalized_unit(s)
def refs(s):
    for hit in re.finditer(r'(?i)(\bfig(?:ure)?\.?|\btable|图|表)\s*(\d+)(?!\d)',s):
        # East Asian typefaces often encode the same reference number in full-width digits.
        number=hit[2].translate(str.maketrans('０１２３４５６７８９','0123456789'))
        yield ('figure' if hit[1].lower().startswith('fig') or hit[1]=='图' else 'table'),number
def sentence(text):
    pattern=r'(?i)\b([\w.-]+)\s+and\s+([\w.-]+)\s+(?:were|are|measured)\s+('+NUM+r')\s*([a-z%µμ]+)\s+and\s+('+NUM+r')\s*([a-z%µμ]+),?\s+respectively\b'
    for m in re.finditer(pattern,text):
        yield key(m[1]),dec(m[3]),unit(m[4])
        yield key(m[2]),dec(m[5]),unit(m[6])

def check(page,slide,contexts=None):
    outputs=[]
    lookup=defaultdict(set)
    bindings=defaultdict(list)
    citations=defaultdict(set)
    rows_by_name=defaultdict(list)
    series=[]
    def track(obj,label,value,state,detail,**more):
        outputs.append(dict(object=str(obj),label=str(label),value=str(value),status=state,detail=detail,**more))
    log=track
    for message in page.get('table_basis',{}).get('review',[]):
        track('source table','table evidence',message,'review','Inspect source-tables.json and the original document')
    raw=raw_rows(page,contexts,track)
    for row in raw:
        rows_by_name[key(row['label'])].append(row)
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
        bindings[label,metric].append(dict(source=index,row=fact.get('row',fact['label']),number=pos,
            value=str(val),unit=fact['unit']))
    def compare(obj,label,value,u,metric=''):
        k=key(label)
        n=dec(value)
        exact=lookup.get((k,key(metric))) or lookup.get((k,''))
        u=unit(u)
        candidates=rows_by_name.get(k,[])
        if not candidates:
            # A verbatim row can still be identified in an unannotated excerpt.
            candidates=[r for r in raw if r['direct'] and mentioned(label,r['row'])]
        if not candidates and not exact and k:
            for index,a in enumerate(page['sources'],1):
                q=a['quote'].strip()
                if key(q).startswith(k+' ') and not a.get('row'):
                    vals=[dec(m[1]) for m in VAL.finditer(q[len(str(label)):])]
                    if vals:candidates.append(dict(values=vals,index=index,direct=False,line=None))
        anchors=[r['index'] for r in candidates]
        certain=len(candidates)==1 and candidates[0]['direct'] and key(candidates[0]['label'])==k
        context=dict(sources=anchors)
        declared=bindings.get((k,key(metric))) or bindings.get((k,''))
        if declared:
            context.update(declared_positions=declared,sources=sorted(set(anchors+[r['source']for r in declared])))
        suspect=any(r.get('warnings',set()) & {metric,'*'} for r in candidates)
        if len(candidates)==1 and candidates[0]['line']:context['source_line']=candidates[0]['line']
        header=direct_header(candidates[0],metric) if certain else None
        if header:context['header']=header
        if not exact and not metric:
            exact={pt for (name,m),pts in lookup.items() if name==k for pt in pts if not u or pt[1]==u}
        inferred=False
        if not exact and header:
            r=candidates[0]
            j=header['column']-1
            v=r['values'][j]
            ut=r['suffix'][j]
            if ut or (unit_in(u,r['excerpt']) and u in ('%','‰')):
                exact={(v,ut or u)}
                inferred=True
        if not exact:
            # Membership in a copied row is necessary, never sufficient to identify a column.
            if candidates:
                found=any(n in r['values'] for r in candidates)
                track(obj,label,value,'conflict' if certain and not found else 'review',
                      ('value absent from cited row' if not found else 'row value present, column or unit unverified')+' / '+str(metric),
                      unit=u,**context)
            else:log(obj,str(label),value,'review','no structured comparison for '+str(metric))
            return
        if not u:
            # A shared unit in the page caption must also be visible in the source.
            opts={ut for _,ut in exact if ut and mentioned(ut,caption) and mentioned(ut,quotes)}
            if len(opts)==1:u=next(iter(opts))
        candidates={n for n,ut in exact if not u or not ut or ut==u}
        same=n in candidates
        status='conflict' if not same else ('match' if not suspect and len(exact)==1 and u and (n,u) in exact else 'review')
        track(obj,label,value,status,dict(metric=metric,unit=u,expected=sorted([str(n),ut] for n,ut in exact)),
              basis='source header' if inferred else 'declared mapping' if anchors else 'attributed value',**context)
    def axis(name):
        m=re.search(r'[（(]([^()（）]+)[）)]\s*$',name)
        return (name[:m.start()].strip(),m[1]) if m else (name,'')
    caption=' '.join(s.get('text','') for s in slide['shapes'])
    quotes=' '.join(a['quote'] for a in page['sources'])
    for s in slide['shapes']:
        if 'chart' in s:
            chart=s['chart']
            measure,units=axis(s.get('axis_label',''))
            categories=chart.get('categories',[])
            block=plot_source.locate(page,contexts,[r[0] for r in chart.get('series',[])],categories)
            for name,values in chart.get('series',[]):
                label=name if len(chart['series'])>1 or not measure else measure
                series.append((s['id'],label,unit(units),list(chart.get('categories',[])),[dec(v) if v is not None else None for v in values]))
                for category,v in zip(chart.get('categories',[]),values):
                    if v is None:continue
                    compare(s['id'],category,v,units,label)
                    plot_source.corroborate(outputs[-1],block,name,category,units,values,categories,
                                            s.get('plot_number_format') or '')
                    # Display text and raw data carry different scales. Keep the original
                    # comparison (and uncertainty) and make the expected surface form visible.
                    if s.get('plot_number_format'):
                        from plot_values import expected
                        outputs[-1].update(number_format=s['plot_number_format'],expected_display=expected(s,v))
        rows=s.get('table',[])
        columns=defaultdict(list)
        block=(plot_source.locate(page,contexts,[t[0] for t in rows[1:]],rows[0][1:]) if rows and
               all(t and len(t)==len(rows[0]) for t in rows) else None)
        for i,row in enumerate(rows[1:],1):
            for j,v in enumerate(row[1:],1):
                m=re.fullmatch(r'\s*('+NUM+r')\s*([%％‰°A-Za-zµμ/]*?)\s*(?:[*＊†‡⁎⁺⁻¹²³⁴⁵⁶⁷⁸⁹⁰]+|\[\d+\])?\s*',str(v))
                if m and j<len(rows[0]):
                    label,u=axis(rows[0][j].rstrip('*＊†‡'))
                    compare(f"{s['id']}[{i},{j}]",row[0],m[1],m[2] or u,label)
                    if block and all(plot_source._TOKEN.fullmatch(str(q)) for q in row[1:]):
                        values=[plot_source._TOKEN.fullmatch(str(q))[1] for q in row[1:]]
                        plot_source.corroborate(outputs[-1],block,row[0],rows[0][j],m[2] or u,values,rows[0][1:])
                    columns[j].append(dec(m[1]))
                elif VAL.search(str(v)):
                    log(f"{s['id']}[{i},{j}]",row[0],v,'review','unparsed cell, check interval, uncertainty or footnote')
        for j,values in columns.items():
            if len(values)==len(rows)-1:
                label,u=axis(rows[0][j])
                series.append((s['id'],label,unit(u),[r[0] for r in rows[1:]],values))
    context_checks(page,slide,series,raw,track)
    texts=[('claim',page['claim']),*fields(slide)]
    for obj,t in texts:
        for kind,no in refs(t):
            ids=citations[kind]
            status='match' if no in ids else ('conflict' if ids else 'review')
            log(obj,kind,no,status,sorted(ids))
        for label in sorted({k[0] for k in lookup if len(k[0])<=55}):
            pat=r'(?i)('+NUM+r')\s*([A-Za-z%µμ]+)\s+for\s+'+re.escape(label)+r'(?!\w)'
            for m in re.finditer(pat,t):compare(obj,label,m[1],m[2])
    if not outputs and any(VAL.search(t) for _,t in texts):
        log('page','numeric content','','review','no independent numeric association')
    return outputs
