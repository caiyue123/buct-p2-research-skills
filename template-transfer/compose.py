"""Concise build pages -> explicit native items. Preserve target masters and protected zones."""
from pptx import Presentation
import deck,layout,flow,slide_guard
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

def expand(plan,base):
    if plan['mode']!='build':return
    template=base/plan['template']
    model=deck.inventory(template)
    pres=Presentation(template)
    for l in model['layouts']:
        sample=pres.slides.add_slide(pres.slide_masters[l['master']].slide_layouts[l['index']])
        l['protected']=slide_guard.protected(sample,pres.slide_width,pres.slide_height)
    for i,page in enumerate(plan['pages'],1):
        if page.get('items'):continue
        ensure(not page.get('slots_only',plan.get('slots_only')),'strict build requires explicit slot items')
        title=page.get('title','').strip()
        lines=page.get('body',[])
        visual=page.get('visual')
        ensure(title and isinstance(lines,list) and (lines or visual) and page.get('notes','').strip(),f'fill title/body or visual/notes on {i}')
        _,l,head,box=choose(page,model['layouts'],model['size'])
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
