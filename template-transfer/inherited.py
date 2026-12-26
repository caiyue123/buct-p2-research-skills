"""Track static text inherited from the starting layout and master separately from template branding."""
import re
from pptx.enum.shapes import MSO_SHAPE_TYPE as ST
from pptx.oxml.ns import qn


def visible(root):
    return root._element.get('showMasterSp','1') not in ('0','false','off')


def collect(slide):
    """Do not treat template hints, dates, page fields or a hidden master as live text boxes."""
    layout=slide.slide_layout
    layers=[('layout',layout)]
    if visible(slide) and visible(layout):layers.append(('master',layout.slide_master))
    for role,owner in layers:
        for s in owner.shapes:
            if s.is_placeholder or not s.has_text_frame or not s.text.strip():continue
            e=s._element
            if any(t.get('hidden') in ('true','1') for t in e.iter(qn('p:cNvPr'))):continue
            fields=any(t.tag==qn('a:fld') for t in e.iter())
            if fields or re.fullmatch(r'[\s~‹›#<>/–·\-—]*',s.text):continue
            ref=f'{role}:{s.shape_id}'
            safe=(s.shape_type==ST.TEXT_BOX and not s.rotation and len(s.text.splitlines())==1 and
                  not any(t.tag in (qn('a:hlinkClick'),qn('a:hlinkMouseOver')) for t in e.iter()))
            from deck import info
            yield ref,s,dict(shape=info(s),ref=ref,part=str(owner.part.partname),source_id=s.shape_id,name=s.name,
                             text=s.text,plain=safe)


def policy(cfg,orders):
    """Conservative default. The editor can specify the exact text references per page."""
    materials=[cfg,*orders]
    value=' '.join(str(d.get(k,'')) for d in materials if isinstance(d,dict)
                   for k in ('task','requirements','constraints','instructions'))
    if re.search(r'(?:原|旧|源|起始).{0,6}(?:母版|品牌|标识|页脚).{0,12}(?:不|去除|移除|删)|'
                 r'(?:舍弃|排除|移除|删除|不要|不保留|不迁移|去除).{0,12}(?:母版|品牌|标识|页脚)|'
                 r'(?:remove|drop|exclude|do not (?:include|keep|transfer)).{0,32}(?:master|branding|logo|footer)',value,re.I):
        return False
    return bool(re.search(r'(?:保留|保全|保有).{0,4}(?:所有|全部|一切).{0,5}(?:文本|文字|文句|字句|署名)|'
                          r'(?:逐字|完整).{0,5}保留.{0,10}(?:文字|文本|署名)|'
                          r'\b(?:preserve|keep|retain)\s+all\s+(?:existing\s+|original\s+)?(?:text|wording|credits)\b',value,re.I))


def choose(page,plan,source,context):
    from deck import ensure
    found=source.get('inherited_text',[])
    value=page.get('inherit_text',plan.get('inherit_text',False))
    if isinstance(value,list):
        ensure(all(isinstance(v,str) for v in value) and len(value)==len(set(value)) and
               set(value)<={s['ref'] for s in found},'check inherit_text keys for each source page')
        chosen=[s for s in found if s['ref'] in value]
    else:
        ensure(type(value)==bool,'inherit_text needs a boolean or a per-page list of source references')
        chosen=found if value else []
    if not chosen:return []
    ensure(not page.get('slots_only',plan.get('slots_only')),'static source credits need an authorized text slot or explicit mapping')
    ensure(all(s['plain'] for s in chosen),'check complex fixed source text before transfer')
    ensure(len(chosen)<=3,'adapt multiple source credit lines explicitly')
    pt=max(12,context.get('source_min',plan.get('source_min',12)))
    context['_credit_pt']=pt
    context['_credit_gap']=(1.43*pt+3)/72+.045
    return chosen


def attach(context,choice,chosen,eligible):
    import theme,arrange
    from deck import ensure
    basis=choice['layout_basis']
    area=basis.get('area') or basis.get('content_region')
    ensure(area,'cannot locate a free row for static source credits')
    x,y,w,h=area
    pt=context['_credit_pt']
    step=context['_credit_gap']
    profile=next(l['profile'] for l in eligible['layouts'] if
                 (l['master'],l['index'])==(choice.get('master',0),choice['layout']))
    sizes=[(arrange.cell_width(s['text'])*pt*1.07+6)/72 for s in chosen]
    free=w-sum(sizes)-.14*(len(sizes)-1)
    ensure(free>=0,'source credits too long for a single safe line')
    for i,(src,width) in enumerate(zip(chosen,sizes)):
        r=-(i+1) # Local source key only. Actual target shape IDs remain native positive integers.
        width+=free/len(chosen)
        box=arrange.rounded([x,y+h+.045,width,step-.045])
        dest=dict(style_role='citation',pt=pt,align='LEFT' if i==0 else 'RIGHT' if i==len(chosen)-1 else 'CENTER',
                  ink=theme.choice(profile,box),box=box,inherited=src)
        choice['map'][str(r)]=dest
        basis.setdefault('source_order',[]).append(r)
        x+=width+.14
    basis['static_credits']=[s['ref'] for s in chosen]


def resolve(slide,mapping):
    from deck import ensure
    selected={int(i):s['inherited'] for i,s in mapping.items() if 'inherited' in s}
    if not selected:return {}
    found={ref:(obj,meta) for ref,obj,meta in collect(slide)}
    ensure(len({s['ref'] for s in selected.values()})==len(selected),'duplicate inherited source')
    out={}
    for k,record in selected.items():
        loc=record['ref']
        ensure(k<0 and loc in found and record==found[loc][1] and record['plain'],'stale source master or layout credit')
        out[k]=found[loc][0]
    return out


def include(page,mapping):
    """Include just the chosen, verified inherited text in a source-side inventory for comparisons."""
    from deck import ensure
    for key,dest in mapping.items():
        if 'inherited' not in dest:continue
        record=dest['inherited']
        ensure(int(key)<0 and record in page.get('inherited_text',[]),'invalid fixed-text origin')
        page['shapes'].append(dict(record['shape'],id=int(key)))

