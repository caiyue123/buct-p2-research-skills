"""Read recurring section labels separately from the slide titles they precede."""
from collections import Counter
from copy import deepcopy
import re
import flow,theme

def simple(s):
    return (s.get('text','').strip() and s.get('box') and not any(s.get(k)for k in
            ('placeholder','rotation','geometry','children','scripts','equations','links','locked')) and
            not re.search(r'[\r\n\t\v]',s['text']) and s.get('base_pt'))

def scan(original):
    """Require neighbouring, non-overlapping title parts in the same band on more than one page."""
    from hierarchy import word_width
    width,height=original['size']
    matches={}
    for i,slide in enumerate(original['pages']):
        objects=[s for s in slide['shapes']if not s.get('empty_placeholder')]
        band=[s for s in objects if s.get('box') and s['box'][1]<height*.132]
        if len(band)!=2 or not all(simple(s)and s.get('strong') for s in band):continue
        a,b=sorted(band,key=lambda s:s['box'][0])
        x,y,w,h=a['box']
        u,v,z,d=b['box']
        if not(0<=x<=width*.1 and 0<=y and 0<=v and u+z<=width+.01 and
               .09*width<=w<=.37*width and z>=width*.54 and u+z-x>.81*width and
               -.01<=u-x-w<=.04*width and .04*height<=min(h,d)<=max(h,d)<=.155*height and
               abs(y+h/2-v-d/2)<.025*height and 1.08*b['base_pt']<=a['base_pt']<=1.68*b['base_pt']
               and b['base_pt']>=19 and 2<=len(a['text'])<=18 and len(b['text'])>=3):continue
        if any(s.get('box') and s['box'][1]<max(y+h,v+d)-.02 for s in objects if s not in band):continue
        if any(s.get('placeholder','').split(' ')[0] in ('TITLE','CENTER_TITLE') for s in objects):continue
        signature=tuple(round(k,1) for k in [x,y,v,u+z,a['base_pt'],b['base_pt']])
        matches[i]=(signature,a['id'],b['id'],word_width(a['text']),b['text'])
    freq=Counter(v[0] for v in matches.values())
    families={key:[m for m in matches.values()if m[0]==key]for key,n in freq.items()if n>=2}
    return {i:dict(tag=a,title=b,em=max(m[3]for m in families[key]),titles=tuple(m[4]for m in families[key]))
            for i,(key,a,b,_,_)in matches.items()if key in families}

def series(original):
    """Gather repeated one-line source headings to size a clear target title band as a set."""
    families={}
    width,height=original['size']
    for i,pg in enumerate(original['pages']):
        k=pg.get('inferred_title')
        if k is None:continue
        obj=next((o for o in pg['shapes'] if o['id']==k),None)
        if not obj or not simple(obj) or not obj.get('strong'):continue
        x,y,w,h=obj['box']
        if w<.72*width or y<0 or y+h>.22*height or obj['base_pt']<20:continue
        key=tuple(round(v,1)for v in (x,y,w,h,obj['base_pt']))
        families.setdefault(key,{})[i]=obj['text']
    return {i:tuple(rows.values())for rows in families.values()if len(rows)>=3 for i in rows}

def front(objects,size):
    """Short event name, dominant one-line title, topic line, byline and source below it."""
    if not 5<=len(objects)<=8 or not all(simple(s) for s in objects):return
    from arrange import bounds
    seq=sorted(objects,key=lambda s:s['box'][1])
    W,H=size
    if any(t['box'][2]<.71*W or abs(t['box'][0]+t['box'][2]*.5-W*.5)>.075*W for t in seq):return
    if any(bounds(a['box'])[1]>b['box'][1]+.02 for a,b in zip(seq,seq[1:])):return
    venue,headline,desc=seq[:3]
    if (not venue.get('strong') or not headline.get('strong') or
        not .13*H<=headline['box'][1]<.42*H or venue['box'][1]>.16*H or
        (headline['base_pt']<max(28,1.30*max(o['base_pt']for o in seq if o!=headline))) or
        len(venue['text'])>40 or len(headline['text'])>92 or desc.get('strong') or
        seq[-1]['box'][1]<.79*H or seq[-1]['base_pt']>15):return
    return seq

def clean(l,rect):
    """Allow a uniform area or a subtle solid fill. Do not cover template photos or a logo."""
    p=l['profile']
    if not p.get('base') or p.get('complex'):return False
    for t in p['plates']:
        if flow.overlap(rect,t['box'])<.0001:continue
        if not t.get('rgb') or theme.ratio(p['base'],t['rgb'])>1.16:return False
    return not any(flow.overlap(rect,t['box'])>.0001 for t in l['protected'])

def cover(page,model,seq):
    from arrange import live,role,required,wraps,rounded,tokens
    best=None
    for l in model['layouts']:
        if any(k in page and page[k]!=l[t]for k,t in [('master','master'),('layout','index')]):continue
        titles=[o for o in l['slots']if live(o) and role(o) in ('TITLE','CENTER_TITLE')]
        if len(titles)>1:continue
        if titles and titles[0]['box'][1]>.38*model['size'][1]:continue
        try:area=flow.body_area(page,l,None,model['size'],page.get('keep_clear',[])+l['protected'])
        except ValueError:continue
        if not clean(l,area):continue
        x,y,w,h=area
        if w<5.6 or h<3.7:continue
        lo=page.get('min_pt',15)
        tf=page.get('title_min',19)
        sf=page.get('source_min',12)
        for scale in [1.15,1.08,1.,.94,.88]:
            sizes=[20,39,25]+[20]+[18]*(len(seq)-5)+[13]
            heights=[];points=[]
            for i,(obj,goal) in enumerate(zip(seq,sizes,strict=True)):
                low=tf if i==1 else sf if i==len(seq)-1 else lo
                point=max(low,min(round(goal*scale),46 if i==1 else 14 if i==len(seq)-1 else 28))
                while point>low and wraps(obj['text'],w,point)>1:point-=1
                if wraps(obj['text'],w,point)>1:break
                # A long CJK title should remain distinct from the line below it.
                # Use the measured mixed-script width for a small adjustment, still on one line.
                if i==1 and len(re.findall('[\u4e00-\u9fff]',obj['text']))>=10:
                    em=sum(u for _,u in tokens(obj['text']))
                    allowed=int((w*72-6)/max(1,em*1.01))
                    point=max(point,min(allowed,46,round(goal*scale),point+2))
                points.append(point)
                heights.append(((point*1.34+2.2)/72 if i==1 else required(obj['text'],w,point))+.045)
            if len(heights)!=len(sizes) or points[1]<max(points[0],points[2])+3:continue
            gaps=[.40,.13,.55]+[.08]*(len(seq)-5)+[.40]
            spare=h-sum(heights)-sum(gaps)
            if spare<0:continue
            start=y+spare*.235
            mapping={}
            for i,obj in enumerate(seq):
                if i==len(seq)-1:start=y+h-heights[i]
                kind='title' if i==1 else 'citation' if i==len(seq)-1 else 'body'
                box=rounded([x,start,w,heights[i]])
                emph=page.get('theme_emphasis',True) and i==1
                style=dict(style_role=kind,align='LEFT',pt=points[i],bold=i in (0,1),box=box,
                           ink=theme.choice(l['profile'],box,emph))
                if i==1:
                    if titles:style['slot']=titles[0]['slot']
                    if page.get('title_ink'):style['ink']=page['title_ink']
                mapping[str(obj['id'])]=style
                if i<len(gaps):start+=heights[i]+gaps[i]+spare*{0:.138,1:.035,2:.19}.get(i,0)
            basis=dict(name=l['name'],area=rounded(area),strategy='hierarchy and columns',scale=scale,
                       bindings=int(bool(titles)),role='cover',composition='short academic cover',
                       title_id=seq[1]['id'],title_source='inferred',source_order=list(map(int,mapping)),
                       cover_choice='event, title, subtitle and attribution on a clear background')
            score=points[1]+points[2]*.55+sum(points)*.055+9*bool(titles)
            if best is None or best[0]<score:
                best=score,dict(master=l['master'],layout=l['index'],map=mapping,layout_basis=basis)
            break
    if best:return best[1]

def numbered(page,items,head,model,source_size,section):
    """Keep recurring section text in the title band, outside the subsequent comparison rows."""
    import arrange
    from arrange import role,live,wraps,required,rounded
    tag=next(o for o in items if o['id']==section['tag'])
    body=[o for o in items if o is not tag]
    area_data={}
    layouts=[]
    for l in model['layouts']:
        if any(k in page and page[k]!=l[t]for k,t in [('master','master'),('layout','index')]):continue
        heads=[s for s in l['slots']if live(s)and role(s)in ('TITLE','CENTER_TITLE')]
        if len(heads)!=1:continue
        t=heads[0]
        if t['box'][1]>.21*model['size'][1]:continue
        regions=arrange.regions(page,dict(model,layouts=[l]),head)
        if not regions:continue
        _,_,first,area,_=regions[0]
        if not first or 'slot'not in first:continue
        x,w=area[0],area[2]
        _,y,_,h=l['view']['title'] if l.get('view') else t['box']
        if not clean(l,[x,y,w,h]) or any(flow.overlap([x,y,w,h],z['box'])>.0001 for z in page.get('keep_clear',[])):continue
        lp=max(page.get('min_pt',15),min(21,round(w*1.95)))
        gutter=max(.21,.022*w)
        sw=max(w*.19,((section['em']+.36)*1.06*lp+4)/72)
        tw=w-gutter-sw
        if (sw>.34*w or wraps(tag['text'],sw,lp)>1 or required(tag['text'],sw,lp)>h+.03):continue
        title=arrange.title_dest(head,[x+sw+gutter,y,tw,h],t,l['profile'],page)
        if not title or title['pt']<lp+1:continue
        # Select a shared size against every member of this title family on the same layout.
        limit=min(36,round(2.4*w+10))
        for pt in range(limit,title['pt'],-1):
            if all(wraps(t,tw,pt)==1 and required(t,tw,pt)<=h+.02 for t in section['titles']):
                title.update(pt=pt)
                title.pop('measure',None)
                break
        title.update(box=rounded([x+sw+gutter,y,tw,h]),align='LEFT')
        box=rounded([x,y,sw,h])
        label=dict(section_label=True,style_role='lead',box=box,pt=lp,align='LEFT',bold=True,
                   ink=theme.choice(l['profile'],box,page.get('theme_emphasis',True)))
        area_data[(l['master'],l['index'])]=(title,label)
        layouts.append(l)
    if not layouts:return
    choice=arrange.optimize(page,deepcopy(body),head,dict(model,layouts=layouts),source_size)
    if not choice:return
    key=choice['master'],choice['layout']
    title,label=area_data[key]
    main=choice['map']
    main[str(head['id'])]=title
    if len(main)!=len(body)+1:return
    choice['map']={str(tag['id']):label,**main}
    basis=choice['layout_basis']
    basis.update(section_id=tag['id'],source_order=list(map(int,choice['map'])))
    return choice
