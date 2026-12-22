"""One displayed contrast per page. Regenerate the reading from the saved grid."""
import re
from evidence import dec
from copy import deepcopy
from deck import ensure

def relation(spec,case):
    a,b=spec['labels']
    x,y=case['target'],case['baseline']
    measure=spec['unit']
    def printed(raw):return raw if not measure or raw.endswith(measure) else raw+measure
    delta=dec(case['delta'])
    distance=format(delta.copy_abs(),'f')
    suffix='个百分点' if measure=='%' else ('个千分点' if measure=='‰' else measure)
    sign='高' if delta>0 else '低'
    uncertain='±' in x['raw'] or '±' in y['raw']
    if spec.get('lang')=='en':
        unit=('percentage point' if measure=='%' else 'per mille point' if measure=='‰' else measure)
        if measure in ('%','‰') and abs(delta)!=1:unit+='s'
        left=f'The estimate for {a}' if uncertain else a
        right=f'that for {b}' if uncertain else b
        by=' '.join(s for s in (distance,unit) if s)
        gap=f"{left} is {by} {'higher' if delta>0 else 'lower'} than {right}"
        if not delta:gap=f'{a} and {b} tie at the reported precision'
        return gap,f"{b} at {printed(y['raw'])} and {a} at {printed(x['raw'])}"
    subject='点估计' if uncertain else ''
    if spec.get('zh_prose'):
        def join(*parts):
            phrase=''
            for word in parts:
                if not word:continue
                if phrase and not (re.search(r'[\u3400-\u9fff]$',phrase) and re.match(r'[\u3400-\u9fff]',word)):
                    phrase+=' '
                phrase+=word
            return phrase
        if delta:
            gap=join(a,'的点估计' if uncertain else '','比',b,sign,distance,suffix)
        else:
            gap=join(a,'和',b,'的'+(subject or '读数')+'按表中精度持平')
        return gap,join(b,'为',printed(y['raw']))+'，'+join(a,'为',printed(x['raw']))
    # Previously saved plans must still verify against the wording they generated.
    gap=f'{a}{" 的点估计" if uncertain else ""} 比 {b} {sign} {distance} {suffix}'.strip()
    if not delta:gap=f'{a} 和 {b} 的{subject or "读数"}按表中精度持平'
    return gap,f"{b} 为 {printed(y['raw'])}，{a} 为 {printed(x['raw'])}"

def phrases(spec,cases):
    selected=spec['pin']
    ensure(type(selected)==int and 1<=selected<=len(cases),'pin selects one pair in describe(), starting at 1')
    ensure(not spec.get('rank') and spec.get('transform')=='raw','use raw pair for a spoken readout')
    case=cases[selected-1]
    gap,values=relation(spec,case)
    result={'{{gap}}':gap,'{{values}}':values,'{{condition}}':case['condition']}
    # The author supplies a shared qualifier only if all compared measurements are commensurate.
    fmt=spec.get('when','{}')
    ensure(isinstance(fmt,str) and fmt.count('{}')==1,'when must contain one {} for the table condition')
    result['{{when}}']=fmt.replace('{}',case['condition'])
    reverse=[c for c in cases if {case['op'],c['op']}=={'<','>'}]
    if reverse:
        # Collect conditions with the same printed difference, preserving table order.
        groups={}
        for r in reverse:groups.setdefault(relation(spec,r)[0],[]).append(r['condition'])
        if spec.get('lang')=='en':
            result['{{counter}}']='. '.join(fmt.replace('{}',', '.join(names))+', '+phrase for phrase,names in groups.items())
        else:
            result['{{counter}}']='。'.join(fmt.replace('{}','、'.join(names))+'，'+phrase for phrase,names in groups.items())
    return result

def apply(title,notes,kw,pin,lang='zh'):
    s=kw.get('comparison')
    ensure(s and kw.get('exhibit',{}).get('kind')=='table','pin needs exhibit=table and comparison=describe(...)')
    spec=deepcopy(s)
    spec['pin']=pin
    if lang=='en':spec['lang']='en'
    else:spec['zh_prose']=True
    if 'when' in kw:spec['when']=kw.pop('when')
    text=phrases(spec,spec['cells'])
    if '{{counter}}' in title+notes:
        ensure('{{counter}}' in text,'there is no opposite direction in the selected comparison')
    fields={}
    for name,t in [('claim',title),('notes',notes)]:
        fields[name]=[k for k in text if k in t]
    ensure(any(fields.values()),'add {{gap}} or {{values}} to title or speech for pin')
    for k,v in text.items():
        title=title.replace(k,v)
        notes=notes.replace(k,v)
    spec['linked_fields']=fields
    kw['comparison']=spec
    pair=spec['cells'][pin-1]
    return title,notes,[pair[side]['at'] for side in ('target','baseline')]

def confirm(spec,cases,claim,notes,log):
    material=phrases(spec,cases)
    evidence=cases[spec['pin']-1]
    for field,text in [('claim',claim),('notes',notes)]:
        for key in spec['linked_fields'][field]:
            value=material[key]
            log(field,'comparison_readout','match' if value in text else 'conflict',expected=value,
                focus=evidence,source=spec['source'],scope=spec['scope'],metric=spec['metric'],
                unit=spec['unit'],interpretation='Only the linked phrase. Check condition, inference and unit meaning separately.')

