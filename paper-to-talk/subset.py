"""Check the scope of a short native table against its cited numeric rows."""
import re
from decimal import InvalidOperation
from evidence import VAL,numeric_fields,numeric_text,dec

def scan(p):
    table=next((o.get('rows') for o in p.get('items',[]) if o['kind']=='table'),None)
    if not table:return []
    candidates=[]
    for ref in p['sources']:
        if 'columns' in ref:
            num=numeric_fields(ref['quote'][len(ref['row']):])
            indices=[x['index']-1 for x in ref['columns']]
            label=ref['label']
        elif ref.get('display_row') and ref['display_row']<len(table):
            if ref.get('display_columns'):continue
            r=table[ref['display_row']]
            label=r[0]
            # Restrict inference to unambiguous, contiguous numeric cells in one physical row.
            if '±' in ref['quote'] or ref.get('lines',[1,1])[0]!=ref.get('lines',[1,1])[-1]:continue
            # Ignore a number already printed as part of a literal row label.
            # Only a whole left prefix ending at a field boundary is a safe match.
            line=' '.join(numeric_text(ref['quote']).split())
            name=' '.join(numeric_text(label).split())
            if name and line.startswith(name+' '):
                line=line[len(name)+1:]
            num=numeric_fields(line)
            target=[v.strip() for v in r[1:]]
            if not target or not all(VAL.fullmatch(v) for v in target):continue
            hits=[i for i in range(len(num)-len(target)+1) if num[i:i+len(target)]==target]
            if len(hits)!=1:continue
            indices=list(range(hits[0],hits[0]+len(target)))
        else:continue
        if not indices or len(set(indices))==len(num) or min(indices)<0 or max(indices)>=len(num):continue
        left=[j for j in range(len(num)) if j not in indices]
        item=dict(row=label,pdf_page=ref['page'],lines=ref.get('lines'),shown=[j+1 for j in indices],
                  candidates=[dict(index=j+1,value=num[j]) for j in left[:12]])
        if len(indices)>=3:
            # No unit or baseline is inferred here. A nearer omitted value is a question, never a finding.
            try:
                vals=[dec(v) for v in num]
                if max(abs(v.as_tuple().exponent) for v in vals)>100:raise ValueError('manual')
                refval=vals[indices[0]]
                dist=min(abs(vals[j]-refval) for j in indices[1:])
                alt=min(left,key=lambda k:abs(vals[k]-refval))
                if abs(vals[alt]-refval)<dist:item['closer_if_first_is_reference']=dict(reference=num[indices[0]],value=num[alt],index=alt+1)
                if min(vals)<min(vals[j] for j in indices) or max(vals)>max(vals[j] for j in indices):
                    item['extreme_outside']=True
            except (ArithmeticError,InvalidOperation,ValueError):
                item['manual_review']=True
        candidates.append(item)
    return candidates

def advice(items):
    if not items:return ''
    msg='原文行还有未展示的数值。核对列头与范围，节选表的比较不能直接当作整表排名。'
    for x in items[:5]:
        extras=', '.join(r['value'] for r in x['candidates'][:6])
        msg+=f" {x['row']} 第{x['pdf_page']}页另有 {extras}。"
        c=x.get('closer_if_first_is_reference')
        if c:msg+=f" 若首格 {c['reference']} 是基准且同单位，未展示的第 {c['index']} 项 {c['value']} 可能更接近。"
    return msg
