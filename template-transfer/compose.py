"""Concise build pages -> explicit native items. Preserve target masters and protected zones."""
from pptx import Presentation
import deck,layout,flow,slide_guard,arrange,theme
from deck import ensure
import math

def choose(page,layouts,size):
    w,h=size
    picks=[]
    for l in layouts:
        if any(k in page and page[k]!=l[q] for k,q in [('layout','index'),('master','master')]):continue
        slots=[s for s in l['slots'] if layout.role(s) in layout.TITLE and s.get('box')]
        slot=slots[0] if slots else None
        head=slot['box'] if slot else None
        if head and (head[1]+head[3]>.4*h or head[3]<.46):continue
        try:box=flow.body_area(page,l,head,size,page.get('keep_clear',[])+l['protected'])
        except ValueError:continue
        if not head:
            x,y,b,c=box
            head=[x,y,b,min(.8,c*.22)]
            box=[x,head[1]+head[3]+.16,b,c-head[3]-.16]
        if min(box[2:])<1.55:continue
        pt=flow.title_size(page['title'],head)
        if flow.measure(page['title'])*pt>head[2]*72*1.03:continue
        dest=dict(slot=slot['slot']) if slot else dict(box=head,compact=True,bold=True,accent=True)
        score=(100 if slot else 0)+box[2]*box[3]/w+pt*.6-len(l['slots'])*.27
        picks.append((score,l,dict(kind='text',text=page['title'],pt=pt,**dest),box))
    ensure(picks,'no safe layout for '+page['title']+'; shorten heading or specify layout and items')
    return max(picks,key=lambda t:t[0])

def auto(page,plan,model,base):
    import copy
    from PIL import Image
    title=page["title"]
    head=dict(text=title,id=0,kind="text")
    objects=[]
    def write(s,rank):
        ensure(isinstance(s,str) and s.strip(),"supply a non-empty body line")
        objects.append(dict(kind='text',text=s,rank=rank,id=len(objects)+1,box=[0,len(objects),10,.8]))
    for i,s in enumerate(page.get('body',[])):
        write(s,'finding' if i==0 and not page.get('visual') else 'lead' if i==0 else 'body')
    visual=page.get("visual")
    if visual:
        k=visual['kind']
        obj=dict(kind=k,id=len(objects)+1,generated=True,box=[0,len(objects),10,1])
        if k=='table':
            obj.update(table=visual['rows'],weights=visual.get('weights'))
        elif k=='chart':obj['chart']=True
        elif k in ('image','paper_figure'):
            if k=='image':
                with Image.open(base/visual['file']) as im:w,h=im.size
            else:w,h=visual['clip_pt'][2:]
            obj.update(image=True,box=[0,len(objects),10,h/w*10])
        else:raise ValueError("unsupported visual "+k)
        objects.append(obj)
    if page.get("footer"):write(page["footer"],'citation')
    options={**{key:plan[key] for key in ('min_pt','title_min','source_min','table_min','theme_emphasis','use_band','inline_emphasis','chart_min','preserve_chart_style','dense_chart','preserve_table_style','journal_tables','dual_lines') if key in plan},**page}
    options['_new']=True
    options.setdefault('editorial',plan.get('editorial',True))
    import projection
    options.setdefault('projection',plan.get('projection',True))
    if options['projection'] and options.get('role')!='cover':
        titles=model.get('new_titles',[])
        if titles:options['_title_series']=titles
    pair=bool(visual and visual.get('_mate'))
    forced=None
    if pair:
        import paired_chart
        forced=paired_chart.prefer(model,options)
    if any(l.get('preview') for l in model['layouts']):
        import backdrop
        model=dict(model,layouts=[backdrop.use(options,l) for l in model['layouts']])
    result=arrange.optimize(forced or options,objects,head,model,(10,7.5))
    if not result and forced:result=arrange.optimize(options,objects,head,model,(10,7.5))
    if not result:return False
    mapping=result.pop('map')
    items=[]
    for obj in [head]+objects:
        cfg=mapping[str(obj['id'])]
        if obj['kind']=='text':
            text=cfg.pop('flow_text',obj['text'])
            ensure(text.split()==obj['text'].split(),'layout changed source terms')
            cfg.update(kind='text',text=text)
        else:
            cfg.update(reading_style=True)
            cfg.update(copy.deepcopy(visual))
        items.append(cfg)
    if visual and visual.get('kind')=='table':
        import journal
        journal.lead(items,options)
    if pair:paired_chart.place(items,options,result,model)
    else:projection.compose(items,options,result,model,base)
    if result.get('layout_basis',{}).get('empty_render') and visual and visual.get('kind') in ('image','paper_figure'):
        import re
        # Do not introduce a third semantic colour when the text already decodes a figure's colour scale.
        if re.search(r'[红橙黄绿青蓝紫黑白灰](?:色|线|点|柱|条|格|框|带)|\b(?:red|blue|green|black|yellow|purple)\b',
                     ' '.join(page.get('body',[])+[page.get('footer') or '']),re.I):
            bg=result['layout_basis']['empty_render']['body_bg']
            fg=max(('000000','FFFFFF'),key=lambda c:theme.ratio(bg,c))
            for item in items:
                if item.get('style_role') not in ('lead','body','finding'):continue
                item['ink']=dict(rgb=fg,background=bg,ratio=theme.ratio(fg,bg))
                if item.get('emphasis_ink'):item['emphasis_ink']=item['ink']
    if result.get('layout_basis',{}).get('empty_render') and not any(k in page for k in ('layout','master','keep_clear')):
        chosen=next(l for l in model['layouts'] if l['master']==result['master'] and l['index']==result['layout'])
        if chosen.get('preview') and not any(l.get('preview',{}).get('series') for l in model['layouts']):
            chosen['preview']['series']=True
    page.update(**result,items=items)
    page.setdefault('claim',title)
    page.setdefault('must_show',[title])
    for key in ('title','body','footer','visual'):page.pop(key,None)
    return True

def expand(plan,base,export=False):
    if plan['mode']!='build':return
    template=base/plan['template']
    model=deck.inventory(template)
    pres=Presentation(template)
    import template_fields
    active=template_fields.detect(pres)
    start=int(pres._element.get("firstSlideNum","1"))
    for l in model['layouts']:
        sample=pres.slides.add_slide(pres.slide_masters[l['master']].slide_layouts[l['index']])
        l['protected']=slide_guard.protected(sample,pres.slide_width,pres.slide_height)
        l['profile']=theme.profile(sample.slide_layout)
        if export and plan.get('template_numbers',True):
            spot=template_fields.position(l,model,active,start+len(plan['pages'])-1)
            if spot and spot[0][1]<.893*model['size'][1]:l['field_zone']=[dict(box=spot[0])]
    if export:
        import backdrop
        backdrop.enrich(model,template,plan)
    import projection
    model['new_titles']=projection.family(plan,plan['pages'])
    for i,page in enumerate(plan['pages'],1):
        if page.get('items'):continue
        page['_automatic_build']=True
        ensure(not page.get('slots_only',plan.get('slots_only')),'strict build requires explicit slot items')
        title=page.get('title','').strip()
        lines=page.get('body',[])
        visual=page.get('visual')
        ensure(title and isinstance(lines,list) and (lines or visual) and page.get('notes','').strip(),f'fill title/body or visual/notes on {i}')
        eligible=dict(model,layouts=[l for l in model['layouts'] if not l.get('vertical') or 'layout' in page])
        if page.get('adaptive',plan.get('adaptive',True)) and auto(page,plan,eligible,base):continue
        ensure(not (visual and visual.get('_mate')),'source_pair needs adaptive layout. Choose a wider template or source_table.')
        _,l,head,box=choose(page,eligible['layouts'],model['size'])
        x,y,w,h=box
        items=[head]
        def text(s,y0,ht,pt,**kw):
            ensure(flow.measure(s)*pt<=w*72*.96*max(1,math.floor(ht*72/pt/1.37)),f'page {i}: split long line or specify items')
            items.append(dict(kind='text',box=[x,y0,w,ht],text=s,pt=pt,compact=True,**kw))
        if page.get('footer'):
            rows=sum(max(1,math.ceil(flow.measure(s)*12/(w*66))) for s in page['footer'].splitlines())
            ensure(rows<4,f'page {i}: shorten footer')
            fh=.31*rows
            text(page['footer'],y+h-fh,fh,12,color=page.get('footer_color','435365'))
            h-=fh+.13
        if visual:
            ensure(visual['kind'] in ('table','chart','image','paper_figure'),'unsupported visual')
            if lines:
                each=.6 if len(lines)==1 else .52
                for j,s in enumerate(lines):text(s,y+j*each,each-.035,18,bold=j==0)
                y+=each*len(lines)+.07
                h-=each*len(lines)+.07
            ensure(h>1.2,f'page {i}: reserve more space for visual')
            if visual['kind']=='table':
                rows=visual['rows']
                ensure(rows and h/len(rows)>.33,f'page {i}: split tall table')
                h=min(h,max(2,len(rows)*.72))
                visual.setdefault('pt',min(18,math.floor(h/len(rows)*44)))
            items.append(dict({'reading_style':True},**visual,box=[x,y,w,h]))
        else:
            pitch=h/len(lines)
            ensure(pitch>.54,f'page {i}: too many paragraphs')
            for j,s in enumerate(lines):
                pt=min(24 if j==0 else 20,math.floor(pitch*40))
                needed=sum(max(1,math.ceil(flow.measure(t)*pt/(w*66))) for t in s.splitlines())
                while pt>16 and needed*pt*1.44/72>pitch-.04:
                    pt-=1
                    needed=sum(max(1,math.ceil(flow.measure(t)*pt/(w*66))) for t in s.splitlines())
                ensure(needed*pt*1.38/72<=pitch-.04,f'page {i}: shorten paragraph or specify items')
                ht=min(pitch-.04,max(.55,needed*pt*1.45/72))
                text(s,y+j*pitch+.24*(pitch-ht),ht,pt,bold=j==0,accent=j==0)
        page.update(items=items,master=l['master'],layout=l['index'],layout_basis=dict(name=l['name'],area=box))
        page.setdefault('claim',title)
        page.setdefault('must_show',[title])
        for k in ('body','visual','footer','title'):page.pop(k,None)
    import journal
    journal.assign_series(plan)
    for n,p in enumerate(plan['pages'],start):
        if p.pop('_automatic_build',False) and p.get('template_numbers',plan.get('template_numbers',True)):
            template_fields.add_plan(p,model,active,n)
        if p.get('layout_basis',{}).get('empty_render'):
            import backdrop
            target=next(t for t in model['layouts'] if t['master']==p['master'] and t['index']==p['layout'])
            backdrop.record(target,p,model['size'])
