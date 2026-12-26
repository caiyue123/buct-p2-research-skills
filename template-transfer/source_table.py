"""Transpose verified, rectangular source rows into an editable table on a new slide."""
import re
import math
from deck import ensure
from evidence import VAL,dec

STOP=re.compile(r'^(?:(?:table|figure|fig\.?)\s+[A-Za-z]?\d+|[表图]\s*\d+|(?:[1-9]\d*\.)+\d+\s+[^\W\d_])',re.I)
NOTE=re.compile(r'^(?:notes?[\s.:：]|注[：:]|说明[：:])',re.I)
COUNT=re.compile(r'(?<![\d.,])([1-9][0-9]*(?:,[0-9]{3})*)\s*(?:test\s+|training\s+|validation\s+)?(?:samples?\b|examples?\b|observations?\b|participants?\b|个?(?:测试|训练|验证)?样本|例受试者)',re.I)
VALUE=re.compile(r'([+−-]?[0-9]+(?:\.[0-9]+)?)([%％‰]?)')
def text(s):
    ensure(isinstance(s,str) and s.strip() and '\n' not in s and '\r' not in s,'use a nonempty single-line label')
    return ' '.join(s.split())
def unique(seq,label):
    ensure(len(set(t.casefold()for t in seq))==len(seq),'ambiguous '+label+' in source table')
def prefix(line,anchor):
    if not line.startswith(anchor):return False
    tail=line[len(anchor):]
    if not tail:return True
    if anchor[-1].isdigit() and re.match(r'[.．-]\d',tail):return False
    if re.search(r'\d[.．-]$',anchor) and tail[0].isdigit():return False
    return not tail[0].isalnum() or anchor[-1] in '.。:：'
def locate(doc,b):
    ensure(isinstance(b,dict) and set(b)=={'page','caption','stub','columns'},'block requires page, caption, stub, columns')
    p=b['page']
    ensure(type(p)==int and 1<=p<=len(doc),'source table page outside document')
    cap,stub=text(b['caption']),text(b['stub'])
    ensure(type(b['columns'])==list and b['columns'],'list the complete source header')
    cols=[text(c) for c in b['columns']]
    unique(cols,'column')
    lines=[' '.join(l.split()) for l in doc[p-1].splitlines()]
    name=f'p.{p} {cap}'
    hits=[i for i,line in enumerate(lines) if prefix(line,cap)]
    ensure(len(hits)==1,name+': need one unique caption beginning on this page')
    first=hits[0]
    end=next((i for i in range(first+1,len(lines))if STOP.match(lines[i])),len(lines))
    header=' '.join([stub,*cols])
    positions=[i for i in range(first+1,end) if lines[i]==header]
    ensure(len(positions)==1 and positions[0]-first<=6,name+': check complete, ordered column labels and stub')
    h=positions[0]
    end=min(end,h+81)
    tail=next((i for i in range(h+1,end) if NOTE.match(lines[i])),end)
    return name,p,cols,lines,first,h,tail,end

def expand(pg,paper,doc):
    """Build only from the current input text. Do not accept pre-filled output cells."""
    v=pg['visual']
    allowed={'kind','heading','measures','blocks','rename','weights','order','unit_ref','focus'}
    ensure(set(v)<=allowed and not any(k in pg for k in ('items','map','facts','table_basis')),'use a single source_table without a second set of rows or facts')
    head=text(v.get('heading'))
    defs=v.get('measures')
    ensure(type(defs)==list and defs and all(type(x)==list and len(x)==3 and isinstance(x[2],str) for x in defs),'measures must be [source row, display column, unit]')
    measures=[(text(x),text(y),text(u) if u else '') for x,y,u in defs]
    for name,metric,u in measures:
        given=re.search(r'[(（\[]([^()（）\[\]]+)[)）\]]$',name)
        if given:
            ensure(given[1].strip()==u,f'{name}: check source unit against {u!r}, never convert automatically')
        ensure(not re.search(r'[\n\r\t]',u),'unit must be a single line')
    unique([a for a,_,_ in measures],'measure')
    unique([head]+[b for _,b,_ in measures],'display title')
    ensure(all(not re.search(r'[(（][^()（）]+[)）]$',b) for _,b,_ in measures),'put display units in the third field')
    ensure(type(v.get('blocks'))==list and v['blocks'],'supply source blocks')
    aliases=v.get('rename',{})
    ensure(isinstance(aliases,dict),'rename must be an object')
    refs=pg.setdefault('sources',[])
    ref=v.get('unit_ref')
    needs_ref=any(u and u not in ('%','％','‰') for _,_,u in measures)
    if needs_ref or ref is not None:
        ensure(type(ref)==int and 1<=ref<=len(refs),'cite a unit source with unit_ref and check the original axes')
    def cite(p,q):
        refs.append(dict(file=paper,page=p,quote=q))
        return len(refs)
    values={}
    blocks=[]
    spans=set()
    for b in v['blocks']:
        name,p,cols,lines,first,h,tail,end=locate(doc,b)
        ensure((p,h) not in spans,name+': duplicate source block')
        spans.add((p,h))
        address=cite(p,' '.join(' '.join(lines[first:h+1]).split()))
        record=dict(page=p,caption_line=first+1,header_line=h+1,columns=cols,source=address,rows=[],notes=[])
        blocks.append(record)
        for src,metric,u in measures:
            hits=[i for i in range(h+1,tail) if lines[i].startswith(src+' ')]
            ensure(len(hits)==1,f'{name}: missing or ambiguous row {src}')
            i=hits[0]
            line=lines[i]
            cells=line[len(src):].split()
            ensure(len(cells)==len(cols),f'{name} line {i+1}: {src} has {len(cells)} values, expected {len(cols)}')
            pos=cite(p,line)
            record['rows'].append(dict(line=i+1,source=pos,label=src))
            ns=[m[1] for m in VAL.finditer(line)]
            offset=len(list(VAL.finditer(src)))
            ensure(len(ns)==offset+len(cols),f'{name} line {i+1}: check numeric parsing')
            for j,(key,cell) in enumerate(zip(cols,cells,strict=True),1):
                site=f'{name} line {i+1}, {src}, column {j} ({key})'
                m=VALUE.fullmatch(cell)
                ensure(m and m[1]==ns[offset+j-1],site+': unsupported numeric token '+cell)
                ensure((m[2]==u if u in ('%','％','‰') else not m[2]),site+': check literal percent or unit')
                fields=values.setdefault(key,{})
                item=fields.get(metric)
                if item:
                    ensure(item['display']==cell,f"{site}: {cell} differs from {item['display']} at {item['sites'][0]['where']}. Check conditions and precision")
                else:
                    item=dict(display=cell,sites=[])
                    fields[metric]=item
                item['sites'].append(dict(where=site,source=pos,page=p,line=i+1,column=j,number=offset+j,row=src,value=m[1]))
        for i in range(tail,min(tail+4,end)):
            if NOTE.match(lines[i]):record['notes'].append(cite(p,lines[i]))
    order=v.get('order',list(values))
    ensure(isinstance(order,list) and all(isinstance(t,str) for t in order) and len(order)==len(values) and set(order)==set(values),'order must contain each source column once')
    ensure(set(aliases)<=set(order),'rename keys must match actual source columns')
    unique(order,'source group')
    labels=[text(aliases.get(k,k)) for k in order]
    for key,label in zip(order,labels,strict=True):
        ensure(label.casefold()==key.casefold() or label.casefold() not in {t.casefold() for t in order},'rename cannot exchange existing source labels')
    unique(labels,'display row')
    rows=[[head]+[metric+(' ('+u+')' if u and u not in ('%','％','‰') else '') for _,metric,u in measures]]
    facts=[]
    trace=[]
    for idx,(raw,label) in enumerate(zip(order,labels,strict=True),1):
        row=[label]
        for j,(_,metric,u) in enumerate(measures,1):
            entry=values[raw][metric]
            row.append(entry['display'])
            trace.append(dict(target=[idx+1,j+1],row=label,metric=metric,unit=u,**entry))
            for site in entry['sites']:
                facts.append(dict(label=label,metric=metric,unit=u,**{k:site[k] for k in ('source','number','row','value')}))
        rows.append(row)
    warnings=['Check the source header, the transposed row labels and any aliases against the original page.']
    if needs_ref:warnings.append(f'Inspect units in source {ref}, including superscripts. Units are supplied by the author.')
    counts=[]
    for k,q in enumerate(refs,1):
        line=q['quote']
        annot=re.findall(r'(?i)(?:\bn|样本量|样本数|sample size)\s*(?:[=:：＝]|为)\s*([1-9][0-9]*(?:,[0-9]{3})*)(?!\d|[.,]\d|\s*[％%])',line)
        for n in dict.fromkeys(COUNT.findall(line)+annot):
            counts.append(dict(source=k,page=q['page'],value=int(n.replace(',',''))))
    found=sorted(set(item['value']for item in counts))
    if len(found)>1:
        warnings.append('Different sample counts in cited material: '+', '.join(map(str,found))+'. Check cohorts and table notes before comparing.')
    visual=dict(kind='table',rows=rows)
    if 'weights'in v:
        weights=v['weights']
        ensure(type(weights)==list and len(weights)==len(rows[0]) and all(type(t) in (int,float) and 0<t<10000 and math.isfinite(t)for t in weights),'one positive weight per displayed column, including the first')
        visual['weights']=weights
    focus=v.get('focus',{})
    ensure(isinstance(focus,dict) and set(focus)<={m for _,m,_ in measures} and all(k in ('min','max') for k in focus.values()),'focus must map displayed metric names to min or max')
    marked=[]
    for j,(_,metric,u) in enumerate(measures,1):
        if metric not in focus:continue
        nums=[dec(row[j].rstrip('%％‰')) for row in rows[1:]]
        if min(nums)==max(nums):continue
        extreme=(min if focus[metric]=='min' else max)(nums)
        marked.extend([[i,j+1] for i,value in enumerate(nums,2) if value==extreme])
    if marked:visual['table_extrema']=marked
    pg.update(visual=visual,facts=facts,table_basis=dict(blocks=blocks,cells=trace,unit_ref=ref,sample_counts=counts,
        focus=focus,marked_cells=marked,review=warnings))

def emphasize(shape,item):
    """Only explicitly selected extrema, including all ties. Table coordinates are 1-based."""
    from pptx.dml.color import RGBColor
    import theme
    palette=item.get('grid_style')
    if not palette:
        palette=theme.grid_style(theme.profile(shape.part.slide.slide_layout))
    accent=palette['header']
    fill=theme.blend(accent,'FFFFFF',.83)
    ink=accent
    while theme.ratio(fill,ink)<5.6:
        ink=theme.blend(ink,'000000',.14)
    for i,j in item['table_extrema']:
        c=shape.table.cell(i-1,j-1)
        if item.get('journal_table'):
            import journal
            journal.focus(c,item['journal_table'])
            continue
        c.fill.solid()
        c.fill.fore_color.rgb=RGBColor.from_string(fill)
        for p in c.text_frame.paragraphs:
            for f in [p.font,*[r.font for r in p.runs]]:
                f.bold=True
                f.color.rgb=RGBColor.from_string(ink)
