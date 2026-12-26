"""Co-design simple proof figures, explanations and headings inside an already legal body."""
from copy import deepcopy
import re

def simple(row):
    o,b,d,*_=row
    return (d.get('style_role') in ('body','lead','finding') and not any(o.get(k) for k in
             ('scripts','equations','rotation','children','geometry','links','native_list')) and
            not any(d.get(k) for k in ('paired_metric','emphasis','term','estimate','attribution_pt','locked')) and
            not re.search(r'[\v\t\r]',o['text']))

def word_width(text):
    from arrange import tokens
    return sum(delta for _,delta in tokens(text))

def balanced_line(line,cap):
    """Estimate a soft right margin. Never edit the words, units, hard breaks or order."""
    from arrange import tokens
    if not re.search(r'[\u4e00-\u9fff]',line):return
    full=word_width(line)
    if not 1.025*cap<full<1.76*cap:return
    choices=[]
    units=tokens(line)
    before=0
    for i,(word,size) in enumerate(units[:-1]):
        before+=size
        right=full-before
        if not .5<=before/full<=.725 or right<4 or before+.5>cap:continue
        nxt=units[i+1][0]
        if word.isspace() or nxt.isspace() or nxt in '，。！？：；、）》」】”’' or word in '（【《“‘':continue
        a=''.join(t for t,_ in units[:i+1])
        if a.count('（')!=a.count('）') or a.count('(')!=a.count(')'):continue
        if re.search(r'\d[.0-9]*$',a) and re.match(r'[0-9.%％个条组次份项张台页例年步秒人倍度]+',nxt):continue
        merit=4 if word in '，。；：？！' else 3 if re.search(r'\d\s*(?:条|组|项|个|次|份|例|张|台|步|人)$',a) else 0
        # Prefer whole two-character groups after a quantified phrase where both lengths fit.
        after=re.search(r'\d\s*(?:条|组|项|个|次|份|例|张|台|步|人)([\u4e00-\u9fff]{1,6})$',a)
        if after and len(after[1])%2==0:merit+=.95
        if word in ('在','和','与','把','将','第','从','为','另'):merit-=1
        # Estimate CJK in whole em units. Long CJK phrases accumulate more padding in the
        # conservative overflow estimate than a soft break needs, especially at a full stop.
        correction=min(.52,.02*len(re.findall(r'[\u4e00-\u9fff，。；：？！]',a))) if word in '。？！' else 0
        pad=.29 if re.search('[0-9]',a) else .35
        choices.append((merit-abs(before/full-.58)*7,before+pad-correction))
    if choices:return round(max(choices)[1],3)

def figure_pairs(core,area,minimum):
    """Grow a single figure without trading away the type size of a parallel comparison."""
    from arrange import kind,required,wraps
    if len(core)!=5:return
    photos=[row for row in core if kind(row[0])=='image']
    if len(photos)!=1:return
    img=photos[0]
    col=sorted((r for r in core if r is not img),key=lambda r:r[1][1])
    if not all(simple(r) for r in col):return
    leads,body=col[::2],col[1::2]
    if not all(o.get('strong') and d['style_role']=='lead' and len(o['text'].splitlines())==1 for o,b,d,*_ in leads):return
    if any(o.get('strong') or d['style_role']!='body' or not 1<=len(o['text'].splitlines())<=2
           or len(o['text'])>82 for o,b,d,*_ in body):return
    if body[0][0].get('base_pt')!=body[1][0].get('base_pt') or body[0][2]['pt']!=body[1][2]['pt']:return
    if max(r[1][0] for r in col)-min(r[1][0] for r in col)>.02:return
    if max(r[1][2] for r in col)-min(r[1][2] for r in col)>.02:return
    x,y,w,h=area
    left=img[1][0]<col[0][1][0]
    if left:gap=col[0][1][0]-img[1][0]-img[1][2]
    else:gap=img[1][0]-col[0][1][0]-col[0][1][2]
    if not .18<=gap<=.06*w:return
    aspect=img[0]['box'][2]/img[0]['box'][3]
    current=min(img[1][2],img[1][3]*aspect)
    possible=min((w-gap)*.64,h*aspect)
    if possible<current*1.065:return
    bp=body[0][2]['pt']
    if bp<minimum:return
    lp=max(max(r[2]['pt'] for r in leads),min(30,round(bp*1.27)))
    for step in range(12):
        iw=possible-step*(possible-current)/12
        if iw<current*1.065:break
        cw=w-gap-iw
        cap=(cw*72-4)/bp
        if any(wraps(o['text'],cw,lp)>1 for o,*_ in leads):continue
        fit=[]
        for obj,b,d,*_ in body:
            measures=[]
            lines=0
            for part in obj['text'].splitlines():
                if not part.strip():break
                if word_width(part)<cap*.94:
                    measures.append(cap)
                    lines+=1
                else:
                    m=balanced_line(part,cap)
                    if not m:break
                    measures.append(m)
                    lines+=2
            else:
                fit.append((measures,(lines*bp*1.39+3)/72))
        if len(fit)!=2:continue
        high=max(required(o['text'],cw,lp) for o,*_ in leads)
        free=h-2*high-sum(v for m,v in fit)
        if free<.64:continue
        ih=iw/aspect
        img[1][:]=[x if left else x+w-iw,y+(h-ih)*.5,iw,ih]
        cx=x+iw+gap if left else x
        inner=min(.145,free*.13)
        middle=min(.62,free*.43)
        top=y+.45*(free-2*inner-middle)
        for (lead,detail),(lengths,rh) in zip(zip(leads,body),fit):
            lead[1][:]=[cx,top,cw,high]
            lead[2].update(pt=lp)
            detail[1][:]=[cx,top+high+inner,cw,rh]
            for key in ['authored_lines','measure','paragraph_em']:detail[2].pop(key,None)
            detail[2].update(leading=1.055,paragraph_em=lengths)
            top+=high+inner+rh+middle
        return 'figure and matched explanations'

def wide_figure(core,area,page):
    """Fit a wide exhibit above a short label column and aligned numerical descriptions."""
    from arrange import kind,paired_rows,wraps
    if len(core) not in (5,7):return
    pics=[r for r in core if kind(r[0])=='image']
    if len(pics)!=1:return
    pic=pics[0]
    px,py,pw,ph=pic[0]['box']
    aspect=pw/ph
    if aspect<2.22:return
    rest=[r for r in core if r is not pic]
    if not all(simple(r) and len(r[0]['text'].splitlines())==1 and r[0]['box'][1]>=py+ph-.015 for r in rest):return
    data=paired_rows([r[0] for r in rest])
    if not data:return
    labels,notes=data
    count=len(labels)
    if any(abs(a['box'][0]-px)>.15 or abs(sum(b['box'][::2])-px-pw)>.32 for a,b in zip(labels,notes)):return
    x,y,w,h=area
    gap=max(.19,.025*w)
    by_id={r[0]['id']:r for r in rest}
    current=min(pic[1][2],pic[1][3]*aspect)
    low=max(page.get('min_pt',15),max(by_id[t['id']][2]['pt'] for t in notes))
    for bp in range(23,low-1,-1):
        lp=bp+3
        lw=max(w*.177,(max(word_width(t['text']) for t in labels)*lp*1.1+5)/72)
        rw=w-gap-lw
        if lw>.32*w or any(wraps(t['text'],rw,bp)>1 for t in notes):continue
        high=(lp*1.37+3)/72
        block=count*high+.082*(count-1)
        iw=min(w,(h-block-.19)*aspect)
        if iw<1.15*current:continue
        ih=iw/aspect
        pad=max(.19,min(.35,h-ih-block))
        dy=y+(h-ih-block-pad)*.5
        pic[1][:]=[x+(w-iw)*.5,dy,iw,ih]
        dy+=ih+pad
        order=[pic]
        for j,(a,b) in enumerate(zip(labels,notes),1):
            for obj,peer,role,box,pt in [(a,b,'label',[x,dy,lw,high],lp),(b,a,'note',[x+lw+gap,dy,rw,high],bp)]:
                r=by_id[obj['id']]
                r[1][:]=box
                r[2].clear()
                r[2].update(style_role='lead' if role=='label' else 'body',bold=role=='label',align='LEFT',pt=pt,
                            group_axis='rows',group_index=j,group_role=role,group_size=count,peer_id=peer['id'])
                order.append(r)
            dy+=high+.082
        core[:]=order
        return 'wide figure over aligned comparisons'

def figure_legend(core,area,page):
    """Use the source's repeated heading/body styles even when several notes contain numbers."""
    from arrange import kind,wraps
    if len(core) not in (5,7):return
    pics=[r for r in core if kind(r[0])=='image']
    if len(pics)!=1:return
    img=pics[0]
    col=sorted((r for r in core if r is not img),key=lambda r:r[1][1])
    if not all(simple(r) for r in col):return
    heads,body=col[::2],col[1::2]
    n=len(heads)
    if n==2 and not all(r[2]['style_role']=='finding' for r in body):return
    if not all(o.get('strong') and d['style_role']=='lead' and len(o['text'].splitlines())==1 for o,b,d,*_ in heads):return
    if not all(not o.get('strong') and 1<=len(o['text'].splitlines())<=3 and len(o['text'])<=85 for o,*_ in body):return
    for group in (heads,body):
        if len({r[0].get('base_pt') for r in group})!=1:return
    for field in (0,2):
        for boxes in ([r[1] for r in col],[r[0]['box'] for r in col]):
            if max(t[field] for t in boxes)-min(t[field] for t in boxes)>.09:return
    if any(a[0]['box'][1]+a[0]['box'][3]>b[0]['box'][1]+.02 for a,b in zip(col,col[1:])):return
    x,y,w,h=area
    left=img[1][0]<col[0][1][0]
    gap=(col[0][1][0]-sum(img[1][::2])) if left else (img[1][0]-sum(col[0][1][::2]))
    if not .17<=gap<=.055*w:return
    aspect=img[0]['box'][2]/img[0]['box'][3]
    old=min(img[1][2],img[1][3]*aspect)
    low=max(page.get('min_pt',15),min(r[2]['pt'] for r in body))
    candidates=[]
    def estimate(o):
        if not (page.get('theme_emphasis',True) and page.get('inline_emphasis',True)):return
        return re.search(r'(?m)^[+\-−]?\d+(?:\.\d+)?[ \t]*±[ \t]*\d+(?:\.\d+)?[ \t]*[A-Za-zµμ/]+(?=[。.]?$)',o['text'])
    for bp in range(22,low-1,-1):
        for lp in range(min(28,bp+5),bp+(1 if n==3 else 0),-1):
            cw=max(.246*w,max((word_width(t)*pt*1.09+5)/72 for pack,pt in ((body,bp),(heads,lp))
                               for o,*_ in pack for t in o['text'].splitlines()))
            if n==2 and cw+gap+old>w:cw=w-gap-old
            iw=min(h*aspect,w-gap-cw,w*.715)
            if iw<old*.99:continue
            cw=w-gap-iw
            def within(o,pt):
                if wraps(o['text'],cw,pt)<=len(o['text'].splitlines()):return True
                # A final full-width stop has no glyph to its right. Leave the other lines intact.
                return n==2 and all((word_width(line)-.29*line.endswith('。'))*pt*1.035+3<=cw*72
                                    for line in o['text'].splitlines())
            if not all(within(o,pt)for pack,pt in ((body,bp),(heads,lp)) for o,*_ in pack):continue
            height=[]
            for j,(o,*_) in enumerate(col):
                levels=(bp if j%2 else lp)*len(o['text'].splitlines())
                if j%2 and estimate(o):levels+=5
                height.append((levels*1.35+2.25)/72)
            free=h-sum(height)
            if free<n*.045+(n-1)*.115:continue
            quality=bp*1.7+lp*.45+35*iw/w
            candidates.append((quality,iw,bp,lp,height,free))
    if not candidates:return
    _,iw,bp,lp,heights,free=max(candidates)
    if n==3 and iw<old*1.04 and bp<=low and not any(r[2]['style_role']=='finding' for r in body):return
    ih=iw/aspect
    img[1][:]=[x if left else x+w-iw,y+.5*(h-ih),iw,ih]
    cx=x+iw+gap if left else x
    small=min(.155,free*.32/n)
    large=min(.59,free*.54/(n-1))
    yy=y+.47*(free-n*small-(n-1)*large)
    for j,(r,rh) in enumerate(zip(col,heights)):
        o,b,d,*_=r
        b[:]=[cx,yy,w-gap-iw,rh]
        d.clear()
        d.update(style_role='body' if j%2 else 'lead',pt=bp if j%2 else lp,align='LEFT',bold=not j%2)
        if j%2 and (match:=estimate(o)):
            # A complete uncertainty expression belongs together, not just its central value.
            span=dict(start=match.start(),end=match.end())
            if wraps(match[0]+'。',b[2],bp+5)==1:span['pt']=bp+5
            d['emphasis']=[span]
        yy+=rh+(large if j%2 else small)
    return 'figure and repeated legend'

def parallel_headers(core,page,area):
    """Signal parallel section names separated by an actual divider already in both headings."""
    if (not 6<=len(core)<=14 or not page.get('inline_emphasis',True) or not page.get('theme_emphasis',True)
        or not all(r[2].get('style_role') in ('body','lead') for r in core)):return
    starts=sorted({round(r[1][0],3) for r in core})
    if len(starts)!=2:return
    columns=[sorted((r for r in core if round(r[1][0],3)==x),key=lambda r:r[1][1]) for x in starts]
    if min(map(len,columns))<3:return
    heads=[c[0] for c in columns]
    if abs(heads[0][1][1]-heads[1][1][1])>.015:return
    if not all(simple(r) and r[2]['style_role']=='lead' and r[0].get('strong') for r in heads):return
    markers=[re.fullmatch(r'([^\d|｜\s]{2,9})(\s*[|｜]\s*)(\S[^\n|｜]{3,38})',r[0]['text']) for r in heads]
    if not all(markers) or markers[0][1]==markers[1][1] or markers[0][2].strip()!=markers[1][2].strip():return
    bp=heads[0][2]['pt']
    if heads[1][2]['pt']!=bp:return
    start=heads[0][1][1]
    stop=min(c[1][1][1] for c in columns)-.12
    for pt in range(min(round(bp*1.52),30),bp+3,-1):
        h=(pt*1.4+3)/72
        if stop-start<h:continue
        if any(word_width(m[1])*pt+word_width(m[2]+m[3])*bp>r[1][2]*72*.93-3 for m,r in zip(markers,heads)):continue
        for r,m in zip(heads,markers):
            r[1][3]=h
            r[2].pop('measure',None)
            r[2].update(keyword=True,emphasis=[dict(start=0,end=len(m[1]),pt=pt)])
        return 'parallel section headings'

def full_pairs(core,area,title):
    from arrange import required,wraps,fill,height
    if not 4<=len(core)<=8 or len(core)%2 or not title or not title.get('pt'):return
    x,y,w,h=area
    rows=sorted(core,key=lambda r:r[1][1])
    heads,body=rows[::2],rows[1::2]
    if any(abs(r[1][2]-w)>.015 for r in rows):return
    if any(not simple(r) or r[2]['style_role']!='lead' or not r[0].get('strong') for r in heads):return
    if any(r[2].get('style_role')!='body' or r[0].get('strong') for r in body):return
    largest=max(r[2]['pt'] for r in body)
    previous=max(r[2]['pt'] for r in heads)
    for pt in range(min(31,round(title['pt']*.94),round(largest*1.34)),previous,-1):
        if not all(wraps(o['text'],w,pt)==1 for o,*_ in heads):continue
        diff=sum(required(o['text'],w,pt)-b[3] for o,b,*_ in heads)
        if height(rows)+diff+.17*len(heads)>h:continue
        for o,b,d,*_ in heads:
            d.update(pt=pt)
            d.pop('measure',None)
            b[3]=required(o['text'],w,pt)
        fill(rows,y,h)
        return 'stacked explanations'

def notes_below_table(core,area):
    """Where two full-width comments under a table shrink to one line, try two balanced lines."""
    from arrange import kind,fill,height
    rows=sorted(core,key=lambda r:r[1][1])
    x,y,w,h=area
    if not 3<=len(rows)<=5 or any(abs(r[1][2]-w)>.02 for r in rows):return
    table=rows[-3]
    if kind(table[0])!='table' or not table[2].get('grid_pt') or table[0].get('merged_cells'):return
    if not 4<=len(table[0]['table'])<=10:return
    notes=rows[-2:]
    if any(not simple(r) or r[2].get('style_role')!='body' or r[0].get('strong') or
           len(r[0]['text'].splitlines())!=1 for r in notes):return
    if not all(r[2].get('style_role') in ('body','lead','finding') for r in rows[:-3]):return
    high=max(r[2]['pt'] for r in notes)
    old=height(rows)
    for pt in range(min(22,table[2]['grid_pt']+1,high+4),high,-1):
        cap=(w*72-4)/pt
        lengths=[balanced_line(o['text'],cap) for o,*_ in notes]
        if not all(lengths):continue
        rh=(2*pt*1.39+3)/72
        extra=2*rh-sum(r[1][3] for r in notes)
        saved=max(0,table[1][3]-sum(table[2].get('row_weights',[table[1][3]])))
        trim=max(0,extra+old+.16-h)
        if trim>min(saved*.55,table[1][3]*.159):continue
        table[1][3]-=trim
        for r,m in zip(notes,lengths):
            r[2].pop('measure',None)
            r[2].update(pt=pt,leading=1.04,paragraph_em=[m])
            r[1][3]=rh
        for r in rows:r[3]=0
        fill(rows,y,h)
        return 'table with balanced notes'

def cover_heading(page,head,title,layout,rows,area):
    """Let a short opening title lead its subtitle without moving the master or the footer."""
    from arrange import wraps,required,kind
    if (not page.get('editorial',True) or not title or not head or page.get('role')!='cover' or
        page.get('_new') or head.get('scripts') or head.get('equations') or title.get('measure')
        or len(head['text'].splitlines())!=1):return
    core=[r for r in rows if r[2].get('style_role')!='citation']
    if not 1<=len(core)<=6 or any(kind(r[0])!='text' or r[1][2]<.93*area[2] for r in core):return
    tb=title.get('box') or next((s['box'] for s in layout['slots'] if s['slot']==title.get('slot')),None)
    if not tb or tb[1]+tb[3]>min(r[1][1] for r in core)-.06:return
    current=title['pt']
    large=max(r[2]['pt'] for r in core)
    goal=min(48,round(large*1.4),round(4.4*tb[2]))
    # A one-line opening can use otherwise unoccupied height *inside* the title placeholder.
    for pt in range(goal,current+1,-1):
        if wraps(head['text'],tb[2],pt)!=1 or required(head['text'],tb[2],pt)>tb[3]+.01:continue
        title.update(pt=pt)
        break
    if len(core)==1:
        obj,rect,d,*_=core[0]
        if not d.get('attribution_pt'):return
        text,byline=obj['text'].split('\n')
        pt=d['pt']
        cap=min(38,round(title['pt']*.856))
        for size in range(cap,pt,-1):
            credit=max(d['attribution_pt'],round(size*.74))
            if wraps(text,rect[2],size)!=1 or wraps(byline,rect[2],credit)!=1:continue
            h=1.36*(size+credit)/72+.23
            center=rect[1]+rect[3]/2
            if center-h/2<max(area[1],tb[1]+tb[3]+.16) or center+h/2>min([area[1]+area[3]]+
                 [b[1]-.12 for o,b,s,*_ in rows if s.get('style_role')=='citation']):continue
            rect[1]=center-h/2
            rect[3]=h
            d.update(pt=size,attribution_pt=credit)
            break
    return title['pt']>current

def refine(page,original,area,first):
    if not page.get('editorial',True) or page.get('_new') or page.get('role')=='cover':return
    x,y,w,h=area
    rows=deepcopy(original)
    core=[r for r in rows if r[2].get('style_role')!='citation']
    foot=[r[1][1] for r in rows if r[2].get('style_role')=='citation']
    if foot:h=min(h,min(foot)-y-.12)
    if h<2 or len(core)<3:return
    region=x,y,w,h
    tag=(wide_figure(core,region,page) or figure_pairs(core,region,page.get('min_pt',15)) or
         figure_legend(core,region,page) or parallel_headers(core,page,region) or
         full_pairs(core,region,first) or notes_below_table(core,region))
    if not tag:return
    import flow
    for i,(_,b,*_) in enumerate(core):
        if min(b[2:])<.08 or b[0]<x-.001 or b[1]<y-.001 or b[0]+b[2]>x+w+.001 or b[1]+b[3]>y+h+.001:return
        if any(flow.overlap(b,r[1])>.00001 for r in core[i+1:]):return
    if tag=='wide figure over aligned comparisons':rows=core+[r for r in rows if r[2].get('style_role')=='citation']
    return rows,tag
