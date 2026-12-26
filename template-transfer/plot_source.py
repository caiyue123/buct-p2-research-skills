"""Locate the two coordinates of an observed point in a cited matrix.
A local check of literal labels and printed values, never a citation inferred from the chart.
"""
from __future__ import annotations
from collections import Counter,defaultdict
import re
from evidence import dec
from fact_context import normalized_unit

_TOKEN=re.compile(r'([-+−]?\d+(?:\.\d+)?)([%％‰]?)')
_CAPTION=re.compile(r'^(?:T\s*able\s*[A-Za-z]?\d+|表\s*[A-Za-z]?\d+)(?![.\-]\d|\d)',re.I)
_UNIT=re.compile(r'[(（]\s*(%|％|‰|s|ms|min|h|µs|μs|mm|cm|kg|W|kW|mV|Hz|°C|fps)\s*[)）]')

def norm(v):return ' '.join(str(v).split())

def _unit(lines,h,last,quotes):
    """Only a nearby, cited unit. No unit guessed from value ranges."""
    options=[]
    for j in (h-2,h-1,last+1,last+2):
        if j<0 or j>=len(lines) or not _CAPTION.match(lines[j]):continue
        if j==last+2 and not re.match(r'^(?:△|Δ|∆|diff\.?|difference)\s',lines[last+1],re.I):continue
        # Stop at a new figure, table or heading. Require the unit in the cited caption itself.
        line=lines[j]
        if j+1<len(lines) and j+1!=h and not _CAPTION.match(lines[j+1]) and not re.match(r'(?i)^fig',lines[j+1]):
            line+=' '+lines[j+1]
        for u in _UNIT.finditer(line):
            ids=[idx for idx,t in quotes if line[:u.end()] in t]
            if ids:options.append((normalized_unit(u[1]),ids[0],j+1))
    if len(options)==1:return options[0]
    return '',None,None

def locate(page,contexts,rows,cols):
    """Require unique keys, adjacent source lines and exact excerpts on one real source page."""
    if not contexts or len(contexts)!=len(page.get('sources',())):return
    if not 3<=len(cols)<=60 or not 2<=len(rows)<=24:return
    rows=[norm(x) for x in rows];cols=[norm(x) for x in cols]
    if (len(set(x.casefold() for x in rows))!=len(rows) or len(set(x.casefold() for x in cols))!=len(cols)
        or any(' ' in c or not c for c in cols) or any(not r or len(r)>56 for r in rows)):return
    groups=defaultdict(list)
    for k,s in enumerate(page['sources'],1):
        groups[s['file'],s['page']].append((k,norm(s['quote'])))
    blocks=[]
    for (file,p),quotes in groups.items():
        lines=[norm(s) for s in contexts[quotes[0][0]-1].splitlines()]
        def cited(line):
            # No substring match on a final truncated value (e.g. 4.1 in 4.11).
            for idx,q in quotes:
                if (' '+line+' ') in (' '+q+' '):return idx
        n=len(cols)
        for h,title in enumerate(lines):
            words=title.split()
            if not n<len(words)<=n+5 or set(words[-n:])!=set(cols):continue
            stub=' '.join(words[:-n])
            if not re.search(r'[^\W\d_]',stub) or re.search(r'[,，。;；:：]',stub):continue
            header=cited(title)
            if not header:continue
            ix={name:j for j,name in enumerate(words[-n:])}
            region={}
            for i in range(h+1,min(len(lines),h+len(rows)+4)):
                if not lines[i]:continue
                cells=lines[i].split()
                r=' '.join(cells[:-n])
                if r not in rows:break
                ref=cited(lines[i])
                matches=[_TOKEN.fullmatch(t) for t in cells[-n:]]
                if not ref or r in region or not all(matches):
                    region.clear()
                    break
                region[r]=(i,ref,matches)
            if len(region)!=len(rows):continue
            suffixes={normalized_unit(m[2]) for _,_,vals in region.values() for m in vals}
            if len(suffixes)!=1:continue
            suffix=suffixes.pop()
            end=max(i for i,_,_ in region.values())
            unit,unit_ref,caption_line=_unit(lines,h,end,quotes)
            if suffix and unit and suffix!=unit:continue
            source_unit=suffix or unit
            block={}
            for name,(i,source,vals) in region.items():
                for cat in cols:
                    j=ix[cat];value=vals[j][1]
                    block[(name,cat)]=dict(file=file,page=p,header_line=h+1,source_line=i+1,
                        header_source=header,row_source=source,stub=stub,column=j+1,category=cat,
                        row=name,printed=vals[j][0],value=value,unit=source_unit,
                        unit_source=source if suffix else unit_ref,caption_line=caption_line)
            blocks.append(block)
    return blocks[0] if len(blocks)==1 else None

def corroborate(point,matrix,row,col,unit,values,categories,fmt=''):
    """Annotate a raw association. An unresolved unit or scale never becomes a match."""
    if not matrix:return
    row=norm(row);col=norm(col)
    record=matrix.get((row,col))
    if not record:return
    record=dict(record)
    raw=dec(point['value']);expected=dec(record['value'])
    cat=[norm(c) for c in categories]
    if any((row,c) not in matrix for c in cat):return
    source=[dec(matrix[row,c]['value']) for c in cat]
    if len(values)!=len(source) or any(t is None for t in values):return
    rendered=[dec(t) for t in values]
    u=normalized_unit(unit);unit_equal=bool(u and record['unit']==u)
    if fmt.endswith('%'):
        # Stored fractions, displayed percentages. Only literal % labels fix the raw scale.
        if record['printed'].endswith(('%','％')):
            raw*=100
            rendered=[t*100 for t in rendered]
            unit_equal=u in ('','%')
        else:unit_equal=False
    record.update(value_agrees=raw==expected,unit_confirmed=unit_equal)
    point['source_position']=record
    if point['status']=='conflict':return  # a separate check takes precedence
    if raw!=expected:
        swapped=Counter(rendered)==Counter(source)
        if swapped or unit_equal:
            point.update(status='conflict',basis='cited matrix',
                         position_issue='value in another category' if swapped else 'different value at cited coordinates')
        else:point.update(status='review',position_issue='check scaling and source unit at cited coordinates')
    elif unit_equal and point['status']=='review' and str(point.get('detail','')).startswith('no structured comparison'):
        point.update(status='match',basis='cited matrix',
            sources=sorted(set([record['header_source'],record['row_source'],record['unit_source']])),
            detail=dict(metric=row,unit=record['unit'],expected=[[record['value'],record['unit']]]))

