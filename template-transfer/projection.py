"""Source-aware layouts on the existing master. No inference from simulated scientific values."""
import math,re
import arrange,theme

def family(plan,pages):
    return [p.get('title','') for p in pages if not p.get('items') and p.get('role')!='cover' and p.get('title')]

def relation(text, keys):
    """Require distinct terms in both the prose and retained source labels."""
    hits=[]
    for s in text:
        m=re.match(r'^([A-Za-z][A-Za-z0-9_-]{1,16})(?=[\s，,：（(\u4e00-\u9fff])',s)
        if not m:return
        where=[i for i,q in enumerate(keys) if re.search(r'(?<![A-Za-z0-9])'+re.escape(m[1])+r'(?![A-Za-z0-9])',q)]
        if len(where)!=1:return
        if m[1][0].islower() and (len(m[1])<3 or keys[where[0]].strip()!=m[1]):return
        hits.append((where[0],m[1]))
    if hits[0][0]>=hits[1][0]:return
    return [v for _,v in hits]

def locate_labels(figure,keys,base):
    """Use actual PDF word positions. A mere matching letter in the caption is not a binding."""
    import slide_guard
    x,y,w,h=figure['clip_pt']
    points=[]
    words=slide_guard.pdf_words(base/figure['file'],figure['page'],figure['clip_pt'])
    for k in keys:
        label=next(t for t in figure['retain'] if re.search(r'(?<![A-Za-z0-9])'+re.escape(k)+r'(?![A-Za-z0-9])',t))
        parts=label.split()
        hits=[]
        for j in range(len(words)-len(parts)+1):
            row=words[j:j+len(parts)]
            if [v[0] for v in row]!=parts:continue
            if max(v[2] for v in row)-min(v[2] for v in row)>h*.03:continue
            ax=(min(v[1] for v in row)+max(v[3] for v in row))/2-x
            ay=(min(v[2] for v in row)+max(v[4] for v in row))/2-y
            if ay<.18*h:hits.append((ax,ay))
        if len(hits)!=1:return
        points.append(hits[0])
    if (not (.16*w<points[0][0]<.34*w and .66*w<points[1][0]<.84*w)
        or abs(points[0][1]-points[1][1])>h*.04):return
    return points

def beside_figure(fig,texts,area,basis):
    """More room for a moderately wide paper figure. Keep the speaker's line breaks."""
    x,y,w,h=area
    ratio=fig['clip_pt'][2]/fig['clip_pt'][3]
    if not 1.05<=ratio<1.90 or w<2.05*h or h<3.15:return False
    if any(t.get('measure') or t.get('emphasis') or t.get('leading') for t in texts):return False
    if any(len(t['text'].splitlines())>2 for t in texts):return False
    gutter=max(.30,min(.46,.036*w))
    occupied=min(fig['box'][2],fig['box'][3]*ratio)
    demand=0.;heights=[]
    for t in texts:
        pt=t['pt']
        for line in t['text'].splitlines():
            if not line.strip():return False
            ordinary=sum(delta for _,delta in arrange.tokens(line))
            units=max(ordinary*1.10,arrange.mixed_span(line))
            demand=max(demand,(units*pt+7)/72)
        heights.append((pt*1.41*len(t['text'].splitlines())+3)/72)
    gap=max(.17,.055*h)
    total=sum(heights)+gap
    if total>h*.80:return False
    fw=min(w-gutter-max(demand,.26*w),h*ratio)
    if fw<max(.51*w,1.12*occupied):return False
    fh=fw/ratio;cw=w-gutter-fw
    if any(arrange.wraps(t['text'],cw,t['pt'])>len(t['text'].splitlines()) for t in texts):return False
    fig['box']=arrange.rounded([x,y+(h-fh)*.5,fw,fh])
    top=y+(h-total)*.42
    for t,th in zip(texts,heights):
        t.update(box=arrange.rounded([x+fw+gutter,top,cw,th]),align='LEFT')
        top+=th+gap
    basis.update(composition='figure with side explanation',
                 figure_width_gain=round(fw/max(.01,occupied)-1,4))
    return True

def portrait(fig,texts,items,model,result,base,options):
    """Enlarge a narrow figure by keeping its panels together beside the reading notes."""
    if not (2<=len(texts)<=4) or fig.get('kind') not in ('image','paper_figure'):return False
    if 'slot' in fig and (not options.get('_new') or options.get('slots_only') or not fig.get('box')):return False
    if any(not t.get('box') or any(k in t for k in ('slot','measure','term','paragraph_em','estimate','leading')) for t in texts):return False
    if any(t.get('locked') or t.get('ink',{}).get('review') for t in texts):return False
    if len(items)!=len(texts)+2+sum(t.get('style_role')=='citation' for t in items):return False
    if fig['kind']=='paper_figure':a,b=fig['clip_pt'][2:]
    else:
        from PIL import Image
        with Image.open(base/fig['file']) as img:a,b=img.size
    ratio=a/b
    if not .37<=ratio<1.05:return False
    basis=result['layout_basis']
    x,y,w,h=basis['area']
    foot=next((t for t in items if t.get('style_role')=='citation'),None)
    if foot:h=min(h,foot['box'][1]-y-.14)
    if h<3.1 or w<6.4 or w/h<(1.34 if basis.get('empty_render') else 1.48):return False
    layout=next(l for l in model['layouts'] if l['master']==result['master'] and l['index']==result['layout'])
    import headers
    if not headers.clean(layout,[x,y,w,h]):return False
    full=h*ratio
    old=min(fig['box'][2],fig['box'][3]*ratio)
    if full<max(1.45,old*1.16) or full>.52*w:return False
    gap=max(.26,min(.48,.045*w))
    pad=max(0,min(.075*w,(w-full-gap-.61*w)*.45))
    desired=max(max(arrange.mixed_span(t['text']),sum(u for _,u in arrange.tokens(t['text']))*1.085)*t['pt']/72+.12 for t in texts)
    pad=min(pad,max(0,(w-gap-full-desired)/2))
    cw=w-gap-full-2*pad
    if cw<3.05:return False
    sizes=[]
    styles=[]
    for t in texts:
        pt=t['pt'];label=t['text']
        span=max(arrange.mixed_span(label),sum(u for _,u in arrange.tokens(label))*1.08)
        best=math.floor((cw*72-5)/max(1,span))
        floor=max(options.get('min_pt',15),20 if t.get('style_role')=='lead' else 18)
        style={}
        if floor<=best<pt and pt-best<=3 and len(label.splitlines())==1:
            pt=best
            style['pt']=pt
        lines=arrange.wraps(label,cw,pt)
        if lines>2:return False
        if lines==2 and len(label.splitlines())==1 and span*pt<1.38*cw*72:
            # Reserve a balanced second line rather than a dangling final glyph.
            width=min(cw,(span*pt*.71+5)/72)
            if width<cw-.06 and arrange.wraps(label,width,pt)==2:style['measure']=round(width,4)
        styles.append(style)
        sizes.append((1.44*lines*pt+5)/72)
    sep=max(.12,min(.3,h*.055))
    total=sum(sizes)+sep*(len(sizes)-1)
    if total>h*.92:return False
    top=y+(h-total)*.42
    for t,ht,style in zip(texts,sizes,styles):
        t.update(box=arrange.rounded([x+pad+full+gap,top,cw,ht]),align='LEFT',**style)
        top+=ht+sep
    fig['box']=arrange.rounded([x+pad,y,full,h])
    basis.update(composition='portrait figure beside evidence',figure_width_gain=round(full/max(.01,old)-1,4))
    return True


def split_stack(fig,texts,items,result,model,base):
    """Opt-in only. Reflow two consecutive sections of a complete PDF rectangle at equal scale."""
    import copy,io,headers,slide_guard
    from PIL import Image
    from deck import ensure
    spec=fig['panel_split']
    ensure(fig['kind']=='paper_figure' and isinstance(spec,dict),'panel_split needs a paper figure')
    ensure('slot' not in fig and len(texts)<=2 and not any(t.get('locked') or 'slot' in t
        or t.get('term') or t.get('paragraph_em') or t.get('estimate') or t.get('ink',{}).get('review')
        for t in texts),'use a free figure and at most two unlocked, simple statements')
    ensure(len(items)==len(texts)+2+sum(t.get('style_role')=='citation' for t in items),
           'use one plate and no additional objects')
    x0,y0,pw,ph=fig['clip_pt']
    cut=spec.get('y_pt')
    ensure(type(cut) in (float,int) and y0+.25*ph<=cut<=y0+.75*ph,'use the absolute PDF y coordinate between two panels')
    halves=spec.get('parts')
    field='visual_labels' if 'visual_labels' in fig else 'retain'
    ensure(isinstance(halves,list) and len(halves)==2 and all(isinstance(v,dict)
        and set(v)=={'figure_id',field} and isinstance(v[field],list) and v[field] and
        isinstance(v['figure_id'],str) and v['figure_id'].strip() for v in halves)
        and halves[0]['figure_id'].strip()!=halves[1]['figure_id'].strip(),'identify each panel in top to bottom order')
    ensure(set(fig.get(field,[]))==set(halves[0][field]+halves[1][field]),'keep all original labels in the two panels')
    # Verify the parent clip first. There is no erasure, gap or extension across the seam.
    original=copy.deepcopy(fig)
    original.pop('panel_split')
    raw=slide_guard.figure(dict(original,project_clip=False),base)
    with Image.open(io.BytesIO(raw)) as full:
        seam=(cut-y0)*full.height/ph
        lines=max(2,math.ceil(full.height/ph))
        ensure(lines+1<seam<full.height-lines-1,'figure too short for safe split')
        band=full.convert('RGB').crop((0,math.floor(seam)-lines,full.width,math.ceil(seam)+lines))
        ensure(min(channel[0] for channel in band.getextrema())>=248,'ink crosses or approaches selected split')
    basis=result['layout_basis']
    x,y,w,h=basis['area']
    foot=next((t for t in items if t.get('style_role')=='citation'),None)
    if foot:h=min(h,foot['box'][1]-y-.13)
    layout=next(l for l in model['layouts'] if l['master']==result['master'] and l['index']==result['layout'])
    ensure(headers.clean(layout,[x,y,w,h]) and not layout['profile']['complex'],'split needs a clear layout area')
    for t in texts:
        ensure(arrange.wraps(t['text'],w,t['pt'])==1,'shorten the panel reading note or keep original arrangement')
        th=(t['pt']*1.42+4)/72
        t.pop('measure',None)
        t.update(box=arrange.rounded([x,y,w,th]),align='LEFT')
        y+=th+.075
        h-=th+.075
    hh=(cut-y0,y0+ph-cut)
    gutter=max(.22,.03*w)
    scale=min(h/max(hh),(w-gutter)/(2*pw))
    width=scale*pw
    unsplit=min(w,(h+.1)*pw/ph)
    ensure(width>=max(1.9,1.15*unsplit),'no useful enlargement on this layout, keep original arrangement')
    gutter=min(max(gutter,.055*w),w-2*width)
    left=x+(w-2*width-gutter)/2
    panels=[]
    for n,position in enumerate((y0,cut)):
        p=dict(original,**halves[n])
        p['clip_pt']=[x0,position,pw,hh[n]]
        p['box']=arrange.rounded([left+n*(width+gutter),y,width,scale*hh[n]])
        panels.append(p)
    j=items.index(fig)
    items[j:j+1]=panels
    basis.update(composition='two source panels at common scale',unsplit_figure=original['figure_id'],
                 unsplit_clip_pt=fig['clip_pt'],split_y_pt=cut,panel_width=round(width,4))

def compose(items,options,result,model,base):
    basis=result['layout_basis']
    if not options.get('editorial',True) or options.get('role')=='cover':return
    if not options.get('projection',True) or any(t.get('locked') for t in items):return
    fig=next((s for s in items if s.get('kind') in ('chart','paper_figure','image')),None)
    if not fig or 'box' not in fig:return
    texts=[t for t in items if t.get('style_role') in ('lead','body','finding')]
    if 'panel_split' in fig:
        split_stack(fig,texts,items,result,model,base)
        return
    if portrait(fig,texts,items,model,result,base,options):return
    if len(texts)!=2 or any(not t.get('box') or t.get('term') or t.get('estimate') or
                            t.get('paragraph_em') for t in texts):return
    if any('slot' in t for t in texts):return
    x,y,w,h=basis['area']
    if h<3.2 or w<6.7:return
    foot=next((t for t in items if t.get('style_role')=='citation'),None)
    if foot:h=min(h,foot['box'][1]-y-.13)
    a,b=texts
    layout=next(l for l in model['layouts'] if l['master']==result['master'] and l['index']==result['layout'])
    prof=layout['profile'] if options.get('use_band',True) else dict(layout['profile'],band=None)
    if prof['complex'] or any(s.get('ink',{}).get('review') for s in texts):return
    if any(not obj.get('box') or abs(obj['box'][0]-x)>.05 for obj in texts+[fig]):return
    import headers
    if not headers.clean(layout,[x,y,w,h]):return
    if fig['kind']=='paper_figure' and beside_figure(fig,texts,[x,y,w,h],basis):return
    if any('\n' in t['text'] for t in texts):return
    color=theme.choice(prof,[x,y,w,h])
    accent=theme.choice(prof,[x,y,w,h],options.get('theme_emphasis',True))
    lines=[t['text'] for t in texts]
    key=relation(lines,fig.get('retain',[])) if fig['kind']=='paper_figure' else None
    points=locate_labels(fig,key,base) if key else None
    single=all(arrange.wraps(t['text'],w,t['pt'])==1 for t in texts)
    if points and options.get('inline_emphasis',True):
        # Corresponding captions appear under, and within, their own half of the original plate.
        ratio=fig['clip_pt'][2]/fig['clip_pt'][3]
        if ratio<1.5:return
        for pt in range(min(max(a['pt'],b['pt']),items[0]['pt']-3),max(15,options.get('min_pt',15))-1,-1):
            cap=(1.39*pt+2)/72
            available=h-cap-.135
            fw=min(w,available*ratio)
            old=min(fig['box'][2],fig['box'][3]*ratio)
            if fw+.01<old or min(fw,available)<1.6:continue
            cw=(fw-.26)*.5
            if not all(arrange.wraps(t,cw,pt)==1 for t in lines):continue
            gap=max(0,(available-fw/ratio)*.37)
            fig['box']=arrange.rounded([x,y+gap,w,fw/ratio])
            for j,t in enumerate(texts):
                t.update(bold=False,pt=pt,ink=color,style_role='body',align='CENTER',
                    emphasis=[dict(start=0,end=len(key[j]))],emphasis_ink=accent,
                    panel_caption=True,panel_fraction=.25+j*.5,panel_count=2,
                    box=arrange.rounded([x+(w-fw)/2+j*(cw+.26),y+gap+fw/ratio+.11,cw,cap]))
                t.pop('measure',None)
            basis.update(composition='paired source captions',panel_keys=key,source_centres_pt=points)
            return
    if not single:return
    if fig['kind']=='chart' and w>=10.5:
        # One lead and a shorter boundary condition, kept on the same baseline when both fit.
        def demand(t,pt):return ((sum(v for _,v in arrange.tokens(t))*1.085+.15)*pt+5)/72
        pts=[min(a['pt'],items[0]['pt']-2),min(b['pt'],a['pt']-2,items[0]['pt']-3)]
        while True:
            if min(pts)<max(options.get('min_pt',15),19,b['pt']-4):return
            left,right=[demand(t,p) for t,p in zip(lines,pts)]
            if left+right+.34<=w:break
            pts=[p-1 for p in pts]
        if left+right+.34>w:return
        th=(max(pts)*1.38+3)/72
        if h-th-.105<=fig['box'][3]+.15:return
        for j,t in enumerate(texts):
            t.update(pt=pts[j],box=arrange.rounded([x if not j else x+w-right,y,w-right-.29 if not j else right,th]),
                     align='LEFT' if not j else 'RIGHT')
        fig.update(box=arrange.rounded([x,y+th+.105,w,h-th-.105]))
        basis['composition']='chart and aligned conditions'
    elif fig['kind']=='paper_figure' and fig['clip_pt'][2]>=1.9*fig['clip_pt'][3]:
        # The second explanatory sentence becomes a caption, never a crop.
        gap=.105
        ht=a['box'][3]+b['box'][3]+gap*2
        k=fig['clip_pt'][2]/fig['clip_pt'][3]
        if min(w,(h-ht)*k)+.02<min(w,fig['box'][3]*k):return
        a['box'][1]=y
        b['box'][1]=round(y+h-b['box'][3],5)
        fig['box']=arrange.rounded([x,y+a['box'][3]+gap,w,h-ht])
        basis['composition']='source between statement and caption'

