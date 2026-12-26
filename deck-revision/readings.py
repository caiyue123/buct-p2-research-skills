"""Trace what actually appears on screen and in the notes, including unregistered numbers."""
from collections import defaultdict
import re
from evidence import fields, NUM, dec

numeric=re.compile(r'(?<![A-Za-z0-9_.])('+NUM+r')(?!\d|\.\d)')
def values(text):
    for m in numeric.finditer(str(text)):
        yield dec(m[1])

def collect(page,slide):
    """A hit means only the same number occurs. Never infer the correct row from co-occurrence."""
    quoted=defaultdict(list)
    for j,src in enumerate(page['sources']):
        for val in set(values(src['quote'])):quoted[val].append(j)
    objects=defaultdict(list)
    for key,text in [('claim',page['claim']),*fields(slide)]:
        for val in dict.fromkeys(values(text)):objects[val].append(key)
    for shape in slide['shapes']:
        for j,(_,row) in enumerate(shape.get('chart',{}).get('series',[])):
            for i,v in enumerate(row):
                if v is not None:objects[dec(v)].append(f"{shape['id']}.series[{j},{i}]")
        for k,err in enumerate(shape.get("interval_hint",{}).get("errors",[])):
            objects[dec(err)].append(f"{shape['id']}.error[{k}]")
    calculated={abs(dec(op['value'])) for op in page.get('differences',[])}
    rows=[]
    for value,where in objects.items():
        kind=('calculated_difference' if abs(value) in calculated else 'excerpt_hit' if value in quoted else 'inspect')
        rows.append(dict(number=str(value),locations=where,source_indices=quoted.get(value,[]),basis=kind))
    return rows

def attach(plan,page):
    """Using a cited variable anywhere imports the source and both operands of a difference."""
    import json
    refs=plan.get('values',{})
    if not refs:return
    used=set(re.findall(r"\{\{([a-zA-Z]\w*)(?:\.[\w.]+)?\}\}",json.dumps(page,ensure_ascii=False)))
    used.update(page.get("use_values",[]))
    if not used<=set(refs):raise ValueError('unknown measurement '+str(used-set(refs)))
    for k in sorted(used):
        if "subtract" not in refs[k]:continue
        left,right=refs[k]["subtract"]
        if not all("source" in refs[n] for n in (left,right)):continue
        used.update((left,right))
        if not any(m.get('ref')==k for m in page.get('differences',[])):
            page.setdefault('differences',[]).append(dict(ref=k,left=refs[left]['group'],right=refs[right]['group'],
                show_in=[f for f in ('claim','notes') if '{{'+k+'}}' in page.get(f,'') or '{{'+k+'.zh_pp}}' in page.get(f,'')]))
    from observations import metadata
    metadata(page,refs,used)
    for key in refs:
        if key not in used or "source" not in refs[key]:continue
        row=refs[key]
        src=dict(row['source'])
        srcs=page.setdefault('sources',[])
        if src not in srcs:srcs.append(src)
        if not any(m.get('ref')==key for m in page.get('measures',[])):
            measure=dict(ref=key,source=srcs.index(src))
            if 'source_group' in row:measure['source_group']=row['source_group']
            page.setdefault('measures',[]).append(measure)

def percentage_gaps(page,slide):
    """For native pairs, check displayed magnitudes even without author-supplied variables.
    This cannot establish which condition a caption refers to. Leave ambiguous cases for review."""
    pairs=[]
    def pair(a,b,desc):
        if a is None or b is None or min(a,b)<0 or max(a,b)>100:return
        pairs.append(dict(object=desc,values=[str(a),str(b)],gap=str(abs(a-b))))
    def selected(sh,kind):
        hits=[x for x in page.get('items',[]) if x.get('kind')==kind and x.get('name') and x.get('name')==sh.get('name')]
        return hits[0] if len(hits)==1 else {}
    for sh in slide["shapes"]:
        rows=sh.get("table",[])
        if len(rows)>=2:
            parsed=[]
            for row in rows[1:]:
                cells=[]
                for j,x in enumerate(row):
                    m=re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([%％])?\s*",x)
                    cells.append(dec(m[1]) if m and (m[2] or re.search("[%％]",rows[0][j])) else None)
                parsed.append(cells)
            # Comparing across columns needs a selected pair of comparable treatments.
            focus=selected(sh,'table')
            if 'compare_columns' in focus:
                i=focus['focus_row']
                j,k=focus['compare_columns']
                pair(parsed[i-1][j],parsed[i-1][k],f"table {sh['id']} row {i} columns {j},{k}")
            # By default adjacent columns may represent different metrics.
            if len(parsed)==2:
                for j,(a,b) in enumerate(zip(*parsed)):
                    pair(a,b,f"table {sh['id']} column {j}")
        chart=sh.get("chart",{})
        if chart and re.search("[%％]",sh.get("axis_label","")):
            series=chart["series"]
            focus=selected(sh,'chart')
            if all(k in focus for k in ('reference_point','focus_point')) and '%' not in focus.get('number_format',''):
                def mark(key):
                    x=focus[key]
                    return [0,x] if type(x)==int else x
                j,u=mark('reference_point')
                k,v=mark('focus_point')
                if j==k and len(series[j][1])>2:
                    a,b=series[j][1][u],series[j][1][v]
                    if a is not None and b is not None and max(a,b)>1:
                        pair(dec(a),dec(b),f"chart {sh['id']} series {j} categories {u},{v}")
            if len(series)==2:
                for j,(a,b) in enumerate(zip(series[0][1],series[1][1])):
                    if a is not None and b is not None and max(a,b)>1:
                        pair(dec(a),dec(b),f"chart {sh['id']} category {j}")
            elif len(series)==1 and len(series[0][1])==2:
                a,b=series[0][1]
                if a is not None and b is not None and max(a,b)>1:pair(dec(a),dec(b),f"chart {sh['id']}")
    if not pairs:return []
    records=[]
    for obj,text in [('claim',page['claim']),*fields(slide)]:
        for m in re.finditer(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:个百分点|百分点|percentage\s+points?|pp\b)",text,re.I):
            candidates=[p for p in pairs if dec(p['gap'])==dec(m[1])]
            records.append(dict(object=obj,displayed=m[1],unit="percentage points",
                same_magnitude=candidates,check_other_conditions=not bool(candidates),
                alternatives=pairs if not candidates else []))
    return records

def visual_prompts(slide,page,timing,numbers):
    """Return a short set of review targets, never a machine aesthetic score."""
    flags=[]
    if timing['review_timing']:flags.append('check speaking pace against time')
    if timing.get('limited_room'):flags.append('rehearse the explanation and allow a pause to read the figure')
    if any(x['basis']=='inspect' for x in numbers):
        flags.append('trace uncited numbers, calculations or identifiers')
    if any(len(''.join(s.get('text','').split()))>125 for s in slide['shapes']):
        flags.append('check dense text at presentation size')
    if any(len(''.join(s['quote'].split()))<6 for s in page['sources']):
        flags.append('short locator, verify actual context')
    if len(slide['notes'])>20 and any(slide['notes'].strip() in s.get('text','') for s in slide['shapes']):
        flags.append('notes repeat visible wording')
    return flags

def record(slide,p,changes):
    def small(v):
        keys=('id','name','box','slot','text','table','chart','image')
        return {k:v[k] for k in keys if k in v}
    result=[]
    for change in changes["changes"]:
        if 'before' in change:
            result.append(dict(id=change['before']['id'],was=small(change['before']),now=small(change['after'])))
    return dict(role=p.get('role',''),reason=p.get('reason',''),limitations=p.get("limitations",[]),
                notes_changed=changes['notes_changed'],modified=result)
