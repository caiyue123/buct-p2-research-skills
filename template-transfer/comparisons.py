"""Keep an original heading with its explanation when adapting two to four parallel columns."""
import re
import flow

def plain(profile,area):
    # Reject picture and gradient regions, even when their centres miss the text.
    if profile.get('complex') or not profile.get('base'):return False
    return all(flow.overlap(area,r['box'])<.0001 or r.get('rgb')==profile['base'] for r in profile['plates'])

def safe_cover(page,model,choices):
    """An illustration may cover the artwork of an image-only layout. Prefer a plain variant."""
    from arrange import role,live
    if any(plain(l['profile'],box) for _,l,_,box,_ in choices):return choices
    extra=[]
    for l in model['layouts']:
        if any(k in page and page[k]!=l[t] for k,t in [('master','master'),('layout','index')]):continue
        slots=[s for s in l['slots'] if live(s)]
        titles=[s for s in slots if role(s) in ('TITLE','CENTER_TITLE')]
        if len(titles)!=1:continue
        t=titles[0]
        if t['box'][1]>.39*model['size'][1]:continue
        try:
            box=flow.body_area(page,l,None,model['size'],page.get('keep_clear',[])+l['protected'])
        except ValueError:continue
        if not plain(l['profile'],box):continue
        quality=(l['view']['rating']-30) if l.get('view') else 0
        extra.append((quality+6+6*box[2]*box[3]/(model['size'][0]*model['size'][1]),
                      dict(l,illustration_title=t['slot']),None,box,[s for s in slots if s is not t]))
    return sorted(extra,key=lambda t:-t[0])[:3]+choices

def detect(core):
    """Detect pairs by geometry, never by neighbouring shape IDs, words or data values."""
    from arrange import kind,bounds
    if not 4<=len(core)<=10 or len(core)%2:return
    if any(kind(o)!='text' or o.get('scripts') or o.get('equations') or o.get('rotation') or
           '\v' in o['text'] or '\t' in o['text'] or not o.get('base_pt') for o in core):return
    ordered=sorted(core,key=lambda o:(o['box'][1],o['box'][0]))
    top=[]
    if len(ordered)>=6 and all(o['box'][2]>1.52*max(s['box'][2] for s in ordered[2:]) for o in ordered[:2]):
        top,ordered=ordered[:2],ordered[2:]
        if (not top[0].get('strong') or top[1].get('strong') or top[0]['base_pt']<top[1]['base_pt']+1 or
            abs(top[0]['box'][0]-top[1]['box'][0])>.14 or bounds(top[0]['box'])[1]>top[1]['box'][1]+.025 or
            bounds(top[1]['box'])[1]>ordered[0]['box'][1]+.025):return
    n=len(ordered)//2
    if not 2<=n<=4:return
    labels,notes=[sorted(col,key=lambda s:s['box'][0]) for col in (ordered[:n],ordered[n:])]
    for col in [labels,notes]:
        if (max(t['box'][1] for t in col)-min(t['box'][1] for t in col)>.13 or
            max(t['box'][2] for t in col)>1.20*min(t['box'][2] for t in col) or
            max(t['base_pt'] for t in col)-min(t['base_pt'] for t in col)>1.6):return
        if any(bounds(a['box'])[0]>b['box'][0]+.025 for a,b in zip(col,col[1:])):return
    for l,t in zip(labels,notes):
        x,y,w,h=l['box']
        u,v,s,_=t['box']
        if (abs(x-u)>.14 or abs(x+w-u-s)>.21 or y+h>v+.035 or not l.get('strong') or t.get('strong') or
            l['base_pt']<t['base_pt']*1.09 or len(l['text'].splitlines())!=1 or len(l['text'])>28 or
            not 1<=len(t['text'].splitlines())<=4 or len(t['text'])>150):return
    if n==2 and not top and min(t['base_pt'] for t in labels)<27:return
    return top,labels,notes

def align_title(page,l,head,first,area,*,family=False):
    """Fit a single title above linked text groups in an unoccupied, uniform band."""
    import headers
    from arrange import wraps,required,rounded,tokens
    if not head or not first or l.get('view') or page.get('role')=='cover' or head.get('scripts') or head.get('equations'):return
    if '\n' in head['text']:return
    slot=next((s for s in l['slots']if s.get('slot')==first.get('slot')),None) if 'slot' in first else None
    source=first.get('box') or (slot and slot.get('box'))
    if not source:return
    x,y,w,h=area
    a,b,c,d=source
    if abs(x-a)>.12 or b+d>y+.02 or h<3.42 or w<5.5 or c>w+.06:return
    if family:
        if c>=.8*w or not slot or not page.get('_title_series') or d<.57:return
        goal=min(35,int((d*72-2.2)/1.34))
        while goal>first['pt'] and any(wraps(s,w,goal)>1 for s in page['_title_series']):goal-=1
    else:goal=min(36,round(28+w*.84),first['pt']+6 if page.get('_title_series') else 36)
    if goal<=first['pt']:return
    for pt in range(goal,first['pt'],-1):
        if wraps(head['text'],w,pt)>1:
            words=head['text']
            if not re.search('[\u4e00-\u9fff]',words) or sum(v for _,v in tokens(words))*pt*1.02+6>w*72:continue
        height=d if family else max(d,(1.34*pt+3)/72)
        if height-d>.32:continue
        rect=rounded([x,b,w,height])
        if not headers.clean(l,rect):continue
        if any(flow.overlap(rect,zone['box'])>.0001 for zone in page.get('keep_clear',[])):continue
        dy=max(0,b+height+.11-y)
        if dy>.058*h or family and dy>.002:continue
        style=dict(first,pt=pt,box=rect,align='LEFT',aligned_title=True)
        style.pop('measure',None)
        if family:
            style['title_series_size']=len(page['_title_series'])
            return style,area
        return style,[x,y+dy,w,h-dy]

def place(data,area,scale,page):
    from arrange import wraps,required,prose_width
    from hierarchy import word_width
    x,y,w,h=area
    top,labels,notes=data
    n=len(labels)
    low=page.get('min_pt',15)
    numeric=all(re.search(r'\d',s['text']) and s['base_pt']>=27 for s in labels)
    goal=max(low,min(31 if numeric and n>=3 and w>11 else 29 if numeric and n>=3 else 27 if top else 26,
                     round((22 if numeric and n>=3 else 20 if top else 19)*scale)))
    hp=max(low,min(48 if numeric else 31,round((36 if numeric else 22)*scale)))
    main=page.get('_primary') or 35
    tight=bool(top and h<3.82)
    if top:hp=min(hp,max(low+4,main-3),max(low+3,26) if tight else hp)
    prefix=[]
    def row(obj,box,kind,pt,**options):
        return [obj,box,dict(style_role=kind,align='LEFT',bold=kind!='body',pt=pt,**options),0,0]
    if top:
        for j,s in enumerate(top):
            pt=max(low,min(round((23 if j==0 else 19)*scale),hp if j==0 else min(hp-3,22 if tight else 26)))
            while pt>low and wraps(s['text'],w,pt)>1:pt-=1
            rh=required(s['text'],w,pt)+.035
            prefix.append(row(s,[x,y,w,rh],'lead' if j==0 else 'body',pt,subheading=True))
            shift=rh+((.056 if j==0 else .14) if tight else (.095 if j==0 else .20))
            y+=shift
            h-=shift
        if h<1.0:return
    def note_sizes(width,point):
        limit=(width*72-4)/point
        items=[]
        for s in notes:
            lines=s['text'].splitlines()
            sizes=[]
            fragile=0
            for txt in lines:
                if not txt.strip():return
                length=word_width(txt)
                # A near miss can leave one CJK glyph or a unit on its own in the other engine.
                if .935*limit<length<1.16*limit and re.search(r'[\u4e00-\u9fff]',txt):fragile+=1
                narrow=prose_width(txt,limit) if length>limit and length<limit*1.62 else None
                sizes.append(narrow or limit)
            count=sum(wraps(t,min(width,(m*point+4)/72),point) for m,t in zip(sizes,lines))
            if count>max(4,len(lines)+1):return
            items.append(((point*1.38*count+3)/72,sizes,count-len(lines)+.42*fragile))
        return items
    def detail(t,box,pt,lens):
        d=row(t,box,'body',pt,leading=1.055)
        if any(m*pt+6<box[2]*72 for m in lens):d[2]['paragraph_em']=lens
        return d
    candidates=[]
    def keep(groups,axis,lp,bp,score):
        import copy
        res=copy.deepcopy(prefix)
        for r in res:r[2]['group_axis']=axis
        for k,(first,second) in enumerate(groups,1):
            for r,role,other in ((first,'label',second),(second,'note',first)):
                r[2].update(group_axis=axis,group_index=k,group_role=role,group_size=n,peer_id=other[0]['id'])
                if axis=='columns' and role=='note':r[2]['column_note']=True
                res.append(r)
        candidates.append((bp*1.65+lp*.49+score+scale*5,res))
    # Preserve horizontal order when columns can hold comparable types and the intended breaks.
    gap=max(.24,min(.46,.036*w))
    cw=(w-(n-1)*gap)/n
    if cw<1.25:return
    lp=hp
    while lp>low and any(wraps(l['text'],cw,lp)>1 for l in labels):lp-=1
    if all(wraps(l['text'],cw,lp)==1 for l in labels):
        lead=max(required(l['text'],cw,lp) for l in labels)+.055
        for bp in range(min(goal,lp-2),low-1,-1):
            if bp<max(low,16) and low<16:continue
            values=note_sizes(cw,bp)
            if not values:continue
            longest=max(v for v,_,_ in values)
            space=h-lead-longest
            if space<.19:continue
            pad=min(.35,space*.35)
            origin=y+(space-pad)*(.37 if top else .43)
            groups=[]
            for j,(l,t,(height,sizes,_)) in enumerate(zip(labels,notes,values)):
                cx=x+j*(cw+gap)
                groups.append((row(l,[cx,origin,cw,lead],'finding' if numeric else 'lead',lp),
                               detail(t,[cx,origin+lead+pad,cw,height],bp,sizes)))
            unused=max(0,space/h-.32) if n>=3 and not top else 0
            keep(groups,'columns',lp,bp,4-(sum(v[2] for v in values))*3.3+(5 if w/h>=2.18 else 0)-92*unused)
    if (n>=3 and not top) or (top and n==2 and h>=2.84):
        # A short closing comparison can also read as two separate rows under its premise.
        from arrange import mixed_span
        units=max(max(word_width(s['text'])*1.09,mixed_span(s['text'])) for s in labels)
        for lp in range(hp,max(20,low)-1,-2):
            lw=max(w*.23,(units*lp+6)/72)
            if lw>.425*w or any(wraps(s['text'],lw,lp)>1 for s in labels):continue
            nw=w-gap-lw
            for bp in range(min(goal,lp-3),low-1,-1):
                values=note_sizes(nw,bp)
                if not values:continue
                heights=[max(rh,required(l['text'],lw,lp)+.04)for l,(rh,_,_)in zip(labels,values)]
                spare=h-sum(heights)
                if spare<.15*n:continue
                pitch=min(.85,spare/(n+.12))
                yy=y+.5*(spare-pitch*(n-1))
                groups=[]
                for l,t,rh,(_,lengths,_) in zip(labels,notes,heights,values):
                    groups.append((row(l,[x,yy,lw,rh],'finding' if numeric else 'lead',lp),
                                   detail(t,[x+lw+gap,yy,nw,rh],bp,lengths)))
                    yy+=rh+pitch
                if top:
                    balance=min(heights)/max(heights)
                    grade=(13 if min(heights)>.755 and balance>=.53 else 1)-sum(v[2] for v in values)*3.3
                else:grade=6 if w/h<1.97 else -2
                keep(groups,'rows',lp,bp,grade)
                break
    if candidates:
        score,res=max(candidates,key=lambda q:q[0])
        return res,score

def check(groups,mapping,assigned,shapes):
    """Check text, actual side-by-side coordinates and optical alignment in the exported PDF."""
    from deck import norm
    from reading import as_rows
    ids={s['id']:s.get('text','') for s in shapes}
    pairs={}
    issues=[]
    rows=[]
    def alert(obj,reason):
        issues.append([obj,reason])
    for obj in groups:
        sid=obj['id']
        _,d=mapping.get(sid,(None,{}))
        if not d.get('group_role'):continue
        part=d['group_role']
        index=d['group_index']
        if part in pairs.setdefault(index,{}):
            alert(sid,'duplicate comparison role')
            continue
        ink=assigned.get(sid,[])
        if not ink or norm(''.join(as_rows(ink)))!=norm(ids.get(sid,'')):
            alert(sid,'missing or changed comparison text')
        if not ink:continue
        box=[v*72 for v in obj['box']]
        x=min(b[0] for _,b,*_ in ink)
        y=min(b[1] for _,b,*_ in ink)
        x2=max(b[0]+b[2] for _,b,*_ in ink)
        y2=max(b[1]+b[3] for _,b,*_ in ink)
        if (abs(x-box[0])>5 or x2>box[0]+box[2]+4 or y<box[1]-5 or
            y2>box[1]+box[3]+5 or (abs(y-box[1])>6 if d.get('column_note') else
                                   abs(y+y2-2*box[1]-box[3])>14)):
            alert(sid,'ink outside intended position')
        visual=as_rows(ink)
        if part=='label' and len(visual)!=1:alert(sid,'wrapped comparison heading')
        if part=='note' and len(visual)>len(ids.get(sid,'').splitlines()) and any(
            re.fullmatch(r'[\u4e00-\u9fff，。？！：；、]',ln.strip()) for ln in visual):
            alert(sid,'isolated character after wrapping')
        pairs[index][part]=(obj,d,[x,y,x2,y2])
    limits=[d for sid,(_,d) in mapping.items() if d.get('group_index')]
    if not limits:return
    axis=limits[0]['group_axis']
    expected=limits[0]['group_size']
    if (axis not in ('rows','columns') or sorted(pairs)!=list(range(1,expected+1)) or
        len(limits)!=2*expected or any(d['group_axis']!=axis or d['group_size']!=expected for d in limits)):
        alert('page','incomplete comparison groups')
    for index,pair in sorted(pairs.items()):
        if set(pair)!={'label','note'}:
            alert(index,'label and explanation must stay together')
            continue
        a,d,p=pair['label']
        b,e,q=pair['note']
        if str(d.get('peer_id'))!=str(b.get('source')) or str(e.get('peer_id'))!=str(a.get('source')):
            alert(index,'changed comparison partner')
        center=abs(p[1]+p[3]-q[1]-q[3])*.5 if axis=='rows' else abs(p[0]-q[0])
        if center>(6 if axis=='rows' else 4.5):alert(index,'label and explanation misaligned')
        if axis=='rows':
            if p[2]>=q[0]-1:alert(index,'label not to the left')
            if rows and rows[-1]['end']>min(p[1],q[1])-1:alert(index,'row order or overlap')
        else:
            if p[3]>=q[1]-1:alert(index,'label not above explanation')
            if rows and rows[-1]['end']>min(p[0],q[0])-1:alert(index,'column order or overlap')
        rows.append(dict(index=index,source_label=a['source'],source_note=b['source'],offset_pt=round(center,2),
                         end=max(p[3],q[3]) if axis=='rows' else max(p[2],q[2]),label_mid=.5*(p[1]+p[3]),note_top=q[1]))
    if axis=='columns' and rows:
        for key in ('label_mid','note_top'):
            if max(r[key] for r in rows)-min(r[key] for r in rows)>6:
                alert('page','check shared '+key+' alignment')
    return dict(axis=axis,expected=expected,pairs=rows,issues=issues)
