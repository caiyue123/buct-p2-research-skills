"""Read explicit comparisons against native table cells. A due-diligence prompt, not a scientific verdict."""
from decimal import Decimal,localcontext
import re,unicodedata
from spoken_readings import matches

def label(s):
    return ' '.join(unicodedata.normalize('NFKC',str(s)).split())

def display(x):
    return format(x.normalize(),'f') if x else '0'

def rate_cells(tables):
    """Two simple layouts: names down the left or across the top. Never read a percentage from a pixel."""
    cells=[]
    for obj in tables:
        rows=obj.get('table') or []
        if len(rows)<2 or not rows[0]:continue
        labels=[label(s) for s in rows[0]]
        for r,row in enumerate(rows[1:],1):
            if not row or len(row)!=len(labels) or not label(row[0]):continue
            rowname=label(row[0])
            for c,raw in enumerate(row[1:],1):
                metric=labels[c]
                m=re.fullmatch(r'([0-9]{1,3}(?:\.[0-9]{1,12})?)\s*(%)?',label(raw))
                if not m or not metric or Decimal(m[1])>100:continue
                stated=any(re.search(r'(?:\(\s*%\s*\)|\[%\]|\s%|^%)$',v) for v in (metric,rowname))
                if not m[2] and not stated:continue
                if not m[2] and 0<Decimal(m[1])<=1:continue
                cells.append(dict(object=obj['id'],r=r,c=c,row=rowname,column=metric,rate=m[1]))
    return cells

def axis(a,b):
    if a['object']!=b['object']:return None
    if a['r']==b['r'] and a['c']!=b['c']:return 'row'
    if a['c']==b['c'] and a['r']!=b['r']:return 'column'
    return None

def spot(c):
    label=str(c['object']) if str(c['object']).startswith('计划项') else '表 '+str(c['object'])
    return f"{label} R{c['r']+1}C{c['c']+1}（{c['row']}，{c['column']}）{c['rate']}%"

def clause(text,start,end):
    """Whole clauses only. Don't confuse a hypothetical comparison or an error width with a measured rate."""
    prefix=re.split(r'[,，。;；!！?？\n]|(?<!\d)\.\s+',text[:start])[-1]
    tail=re.split(r'[,，。;；!！?？\n]|\.(?!\d)',text[end:])[0]
    return label(prefix),label(tail)

HEDGE=re.compile(r'约|大概|大约|接近|不低于|至少|假如|若|如果|并非|预期|预计|可能|近似|大致|假设|±|[≈<>≠]|'
                 r'\b(?:if|would|may|not|roughly|approximately|about|around|expected|possibly|at least)\b',re.I)
UP=r'高|多|更高|高出|提高|增加|上升|升|增长|上调|higher|more|increased|rose|up|gained'
DOWN=r'低|少|更低|降低|减少|下降|降|下调|lower|less|decreased|fell|down|dropped'
VERB=rf'({UP}|{DOWN})'
def sign(verb):
    if not verb:return 0
    return 1 if re.fullmatch(UP,verb,re.I) else -1

def owners(subject,names):
    """Use explicit named measures only. An alias or a longer string is not enough."""
    if subject in names:return [(subject,None)]
    parts=[]
    for m in re.finditer(r"的|'s |’s ",subject):
        name,measure=subject[:m.start()].strip(),subject[m.end():].strip()
        if name in names and measure in names:parts.append((name,measure))
    return parts if len(parts)==1 else []

def named(left,right,unit,names):
    if len(left)>180 or len(right)>180 or HEDGE.search(left+' '+right):return []
    found=[]
    # Capture names verbatim before lookup. Do not search inside longer group names.
    if not right:
        match=re.fullmatch(r'(.{1,70}?)\s*(?:为|是|占|达到|录得|得到|:|=|\s(?:is|was|scored|reached|at|had))',left,re.I)
        if match and unit=='%':
            found.extend((owner,None,0,metric) for owner,metric in owners(match[1].strip(),names))
        m=re.fullmatch(rf'(.{{1,70}}?)\s*(?:比|较|相比于)\s*(.{{1,70}}?)\s*{VERB}(?:了)?',left,re.I)
        if m:
            for a,col in owners(m[1].strip(),names):
                for b,other in owners(m[2].strip(),names):
                    if col and other and col!=other:continue
                    found.append((a,b,sign(m[3]),col or other))
    if right:
        a=re.fullmatch(r'(.{1,70})\s+(?:is|was|scored|performed)',left,re.I)
        b=re.fullmatch(VERB+r'\s+than\s+(.{1,70})',right,re.I)
        if a and b and a[1].strip() in names and b[2].strip() in names:
            found.append((a[1].strip(),b[2].strip(),sign(b[1]),None))
    return found

def group_choices(cells,a,b,metric=None):
    choices=[]
    for typ in ('row','column'):
        for first in cells:
            if first[typ]!=a:continue
            if metric and first['row' if typ=='column' else 'column']!=metric:continue
            if b is None:choices.append([first])
            else:
                for second in cells:
                    if second[typ]==b and axis(first,second) and axis(first,second)!=typ:
                        choices.append([first,second])
                        if len(choices)>=128:return choices
    return choices

def contextual(choices,text,start):
    """Where the adjacent clause names a particular unambiguous setting, keep that setting.
    Do not use the observed number itself to choose a row or column."""
    if not 1<len(choices)<128:return choices,None
    sentence=re.split(r'[。;；!！?？\n]|(?<!\d)\.\s+',text[:start])[-1]
    parts=re.split(r'[,，]',sentence)
    if len(parts)<2:return choices,None
    hint=label(parts[-2])
    if not hint or len(hint)>94 or HEDGE.search(hint):return choices,None
    picked=[]
    for option in choices:
        loc=option[0]
        for s in (loc['row'],loc['column']):
            if not s or len(s)>60:continue
            if len(s)==1 and not s.isdigit() and s!=hint:continue
            if re.search(r'(?<![a-zA-Z0-9.])'+re.escape(s)+r'(?![a-zA-Z0-9.])',hint):
                picked.append(option)
                break
    return (picked,hint) if len(picked)==1 else (choices,None)

def record(where,fragment,kind,choices,observed,direction=0):
    """Keep signed points and relative growth distinct. Assume no denominator on a standalone percent change."""
    rec=dict(where=where,phrase=fragment[:260],kind=kind,observed=observed,direction=direction,
             candidates=choices[:4],status='check_axis')
    if len(choices)!=1:return rec
    row=choices[0]
    a=Decimal(row[0]['rate'])
    if len(row)==1:
        rec.update(expected=str(a),status='consistent' if a==Decimal(observed) else 'check_owner')
        return rec
    b=Decimal(row[1]['rate'])
    diff=(b-a if kind=='transition' else a-b)
    rec.update(axis=axis(*row),points=display(diff))
    if kind=='relative':
        with localcontext() as ctx:
            ctx.prec=48
            rec['relative_percent']=format(diff*100/b,'.2f') if b else None
        rec['status']='check_denominator'
    elif direction and diff*direction<=0:rec['status']='check_direction'
    elif observed is not None and abs(diff)!=Decimal(observed):rec['status']='check_difference'
    else:rec['status']='consistent'
    return rec

def condition(text,start,cells,pairs):
    """Check claims such as 'At 288 pixels, accuracy rose from ...'.
    One literal label on a single table can identify a setting. Never infer which of several tables to use."""
    if not pairs or len({c['object'] for c in cells})!=1:return None
    sentence=re.split(r'[。;；!！?？\n]|(?<!\d)\.\s+',text[:start])[-1]
    parts=re.split(r'[,，]',sentence)
    for raw in reversed(parts[-2:]):
        hint=label(raw)
        if not hint or len(hint)>94 or HEDGE.search(hint):continue
        if not re.search(r'同为|固定在|条件下|测试|在|使用|保持|设为|当|下$|时$|\b(?:at|for|in|on|under|with)\b',hint,re.I):continue
        marked=set()
        for cell in cells:
            for side in ('row','column'):
                s=cell[side]
                if not 1<len(s)<=55:continue
                if re.search(r'(?<![a-zA-Z0-9.])'+re.escape(s)+r'(?![a-zA-Z0-9.])',hint):
                    marked.add((side,s))
        if not marked:continue
        if len(marked)!=1:return None
        side,name=next(iter(marked))
        specific=[c for c in cells if c[side]==name]
        if len(specific)<2 or len({c[side[0]] for c in specific})>1:return None
        chosen=[p for p in pairs if axis(*p)==side and p[0][side]==name]
        return dict(hint=hint,matching=chosen,targets=specific[:4])
    return None

def transitions(tokens,text,where,cells,by_value):
    for i,((m,a,u),(n,b,v)) in enumerate(zip(tokens,tokens[1:])):
        if u!=v or u!='%' or len(a)>18 or len(b)>18:continue
        prefix=clause(text,m.start(),m.end())[0]
        bridge=label(text[m.end():n.start()])
        if HEDGE.search(prefix) or not re.search(r'(?:从|由|\bfrom)$',prefix,re.I):continue
        move=re.fullmatch(rf'(?:{VERB}\s*)?(?:至|到|为|to)',bridge,re.I)
        if not move:continue
        verb=move[1]
        en=re.search(rf'\b{VERB}\s+from$',prefix,re.I)
        direction=sign(verb or (en[1] if en else ''))
        x,y=Decimal(a),Decimal(b)
        first=by_value.get(x,[])
        second=by_value.get(y,[])
        if not first or not second:continue
        pairs=[]
        for l in first:
            for r in second:
                if axis(l,r):pairs.append([l,r])
                if len(pairs)>=4:break
            if len(pairs)>=4:break
        scope=condition(text,m.start(),cells,pairs)
        if scope and scope['matching']:pairs=scope['matching']
        stop=n.end()
        gap=None
        following=0
        if i+2<len(tokens):
            q,number,unit=tokens[i+2]
            connection=label(text[n.end():q.start()])
            follow=re.fullmatch(rf'[,，。;；.]\s*(.{{0,16}}?)(?:{VERB}|相差|差值是|a difference of)(?:了|幅度为| by)?',connection,re.I)
            if follow and unit=='pp' and len(number)<=18 and pairs:
                hint=follow[1].strip()
                if not hint or (len(hint)>1 and len(pairs)==1 and hint in (pairs[0][1]['row']+' '+pairs[0][1]['column'])):
                    following=sign(follow[2])
                    gap=number
                    stop=q.end()
        item=record(where,text[m.start():stop],'transition',pairs,gap,direction or following)
        if direction and following and direction!=following:item['status']='check_direction'
        if scope:
            item.update(condition=scope['hint'],condition_cells=scope['targets'])
            if not scope['matching']:
                item['status']='check_condition'
                if len(pairs)==1 and len(scope['targets'])==2:
                    targets=scope['targets']
                    first,second=pairs[0]
                    common=axis(first,second)
                    key='c' if common=='row' else 'r'
                    anchors={c[key]:c for c in targets}
                    if axis(*targets)==common and {first[key],second[key]}==set(anchors):
                        seq=[anchors[v[key]] for v in (first,second)]
                        item['condition_cells']=seq
                        item['condition_points']=display(Decimal(seq[1]['rate'])-Decimal(seq[0]['rate']))
        if not pairs:item.update(endpoints=[first[:2],second[:2]],status='check_axis')
        yield item

def compare(text,where,cells):
    if not cells or not text:return []
    names={c[k] for c in cells for k in ('row','column')}
    by_value={}
    for c in cells:by_value.setdefault(Decimal(c['rate']),[]).append(c)
    tokens=list(matches(text))
    results=[]
    for m,value,unit in tokens:
        if len(value)>18 or value.startswith('-'):continue
        left,right=clause(text,m.start(),m.end())
        for a,b,direction,metric in named(left,right,unit,names):
            if a==b:continue
            possible=group_choices(cells,a,b,metric)
            if not possible:continue
            mode='reading' if b is None else 'points' if unit=='pp' else 'relative'
            possible,hint=contextual(possible,text,m.start())
            rec=record(where,' '.join([left,m[0],right]).strip(),mode,possible,value,direction)
            if hint:rec['condition']=hint
            results.append(rec)
    if len(tokens)>1:results.extend(transitions(tokens,text,where,cells,by_value))
    return results

def inspect(page,slide):
    cells=rate_cells(slide.get('shapes',[]))
    if not cells:return []
    results=compare(slide.get('notes',''),'notes',cells)+compare(page.get('claim',''),'claim',cells)
    for obj in slide.get('shapes',[]):
        if obj.get('text'):results.extend(compare(obj['text'],str(obj['id']),cells))
    return results

WHY=dict(check_condition='这两个数可能来自另一实验条件',check_owner='核对组名与读数',check_direction='核对升降方向',check_difference='核对相差的百分点',
         check_axis='核对同一行或列的比较条件',check_denominator='区分百分点与相对增幅，核对基准')
def message(rec):
    if rec['status']=='consistent':return ''
    choices=rec['candidates'] or rec.get('endpoints',[])
    locations=' / '.join('、'.join(spot(c) for c in group) for group in choices[:2])
    text=WHY[rec['status']]+'。'+rec['phrase']+'。回看'+locations
    def subtract(pair,points):
        return f"，{pair[0]['rate']} − {pair[1]['rate']} = {points} 个百分点"
    if 'points' in rec:
        pair=rec['candidates'][0]
        text+=subtract(pair[::-1] if rec['kind']=='transition' else pair,rec['points'])
    if rec['status']=='check_condition':
        targets=rec['condition_cells']
        text+='。原句条件为「'+rec['condition']+'」，请核对'+'、'.join(spot(c) for c in targets)
        if 'condition_points' in rec:text+=subtract(targets[::-1],rec['condition_points'])
    if 'relative_percent' in rec:
        pct=rec['relative_percent']
        text+=('，以后者为分母约 '+pct+'%' if pct is not None else '，后者为零，无法求相对变化')
    return text

def prompts(records,readings):
    items=[]
    for r in records:
        if r['status']=='consistent':continue
        items.append(dict(check='table_'+r['status'],object=r['where'],detail=message(r)))
    for row in readings:
        if row['review']!='verify_context':continue
        if any(r['where']=='notes' and row['phrase'] in r['phrase'] and r['status']!='consistent' for r in records):continue
        if row['adjacent_gaps']:
            items.append(dict(check='check_adjacent_points',object='notes',
                detail=dict(words=row['context'],possible_pairs=row['adjacent_gaps'])))
        else:
            items.append(dict(check='check_spoken_source',object='notes',detail=row['context']))
    return items

def rehearsal(page,text,original=None):
    tables=[dict(id=f'计划项 {i}',table=it.get('rows')) for i,it in enumerate(page.get('items',[]),1) if it.get('kind')=='table']
    if original is not None and not page.get('edits'):
        tables=[s for s in original.get('shapes',[]) if s.get('table') and 'id' in s]
    for rec in inspect(page,dict(shapes=tables,notes=text)):
        if rec['status']!='consistent':
            yield '讲稿' if rec['where']=='notes' else '主张',message(rec)
