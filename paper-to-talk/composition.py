"""Plan clear reading areas against native template layers. All geometry in inches."""
from pathlib import Path
import math, re
from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER as PH
from deck import box, ensure
from slide_guard import protected
from palette import background,swatches,markings
from pageflow import clear, lines, label_lines, measure, table_height, paragraphs, arrange

def frames(template,master=0):
    """Rank content layouts, keep master/title choices visible for the author."""
    p=Presentation(str(template))
    W,H=p.slide_width.inches,p.slide_height.inches
    result=[]
    theme=swatches(p.slide_masters[master])
    for i,layout in enumerate(p.slide_masters[master].slide_layouts):
        slide=p.slides.add_slide(layout)
        slots=[(s.placeholder_format.idx,box(s)) for s in slide.placeholders
               if s.placeholder_format.type in (PH.TITLE,PH.CENTER_TITLE) and box(s)]
        marks=protected(slide,p.slide_width,p.slide_height)
        bands=[]
        risky=False
        for layer in [layout]+([layout.slide_master] if layout._element.get("showMasterSp","1") not in ("0","false") else []):
            for o in layer.shapes:
                if o.is_placeholder or not box(o):continue
                x,y,w,h=box(o)
                if w*h>W*H*.35:
                    risky=True
                elif w>.65*W and h>.025 and (y<.04*H or y+h>.96*H) and h<.25*H:
                    bands.append(dict(name=o.name,box=[x,y,w,h]))
        zones=marks+bands
        pad=round(W*.049,3)
        safe=clear([pad,.048*H,W-2*pad,H*.911],zones)
        if not safe:continue
        x,y,w,h=safe[0]
        if w<.64*W or h<.45*H:continue
        pts=31 if W>=12 else 26 if H>6 else 24
        head=[x,y,w,pts*1.53/72]
        slot=None
        for n,rect in slots:
            l,t,a,b=rect
            if (l>=0 and t>=0 and l+a<=W+.01 and a>.68*W and .52<b<=.2*H and
                t+b<.28*H and t+b>y and b>=pts*1.4/72+.08 and clear(rect,zones)[:1] and
                all(abs(u-v)<.001 for u,v in zip(clear(rect,zones)[0],rect))):
                head,slot=rect,n
                break
        top=head[1]+head[3]+.14
        area=[x,top,w,y+h-top]
        kind=(layout.name or '').lower()
        score=w*h/(W*H)+.13*(slot is not None)-.24*risky
        if re.search(r'blank|content|正文|空白|标题和内容|title only|仅标题',kind):score+=.14
        if re.search(r'section|divider|title slide|章节|封面|致谢|结束|transition',kind):score-=.55
        if len(list(slide.placeholders))>3:score-=.1
        result.append(dict(layout=i,name=layout.name,title_slot=slot,title_box=head,area=area,safe=safe[0],
                           bands=bands,title_pt=pts,body_pt=21 if W>=12 else 18,footer_pt=11,
                           theme_colors=theme,mark_colors=markings(layout),background=background(layout),check_background=risky or not background(layout),score=round(score,4)))
        from palette import bands as get_bands,stripes
        strips=get_bands(layout,H)
        if strips:
            result[-1]['strips']=strips
            # Require a safe span at the top, clear of inherited marks.
            stripe_base=dict(result[-1])
            stripes(result[-1],H)
            if result[-1].get('header_fill'):
                r=result[-1]['title_box']
                free=clear(r,zones)
                if not free or any(abs(u-v)>.001 for u,v in zip(free[0],r)):
                    result[-1]=stripe_base
    return sorted(result,key=lambda r:-r['score'])

def cover_bands(frame,items,size,font):
    """Place text within measured constant-color bands of a cover layout if all four items fit."""
    from palette import choose,contrast
    x,y,w,h=frame['safe']
    W,H=size
    bars=[(max(t,y),min(b,y+h),c) for t,b,c in frame['strips'] if min(b,y+h)-max(t,y)>.35]
    middle=[v for v in bars if v[1]-v[0]>.25*H and v[0]<H*.6 and v[0]>H*.05]
    if not middle:return False
    keys={o.get('name'):o for o in items}
    for t,b,c in sorted(middle,key=lambda z:-(z[1]-z[0])):
        under=[v for v in bars if v[0]>=b and v[1]-v[0]>.8]
        foot=[v for v in bars if v[0]>=b]
        if not under or not foot:continue
        title=keys['Title']
        sub=keys.get('Subtitle')
        author=keys['Attribution']
        credit=keys['citation']
        at,ab,ac=under[0]
        ct,cb,cc=foot[-1]
        if at==ct:
            ct=cb-.47
            ab=ct-.04
        def height(obj,pt):
            if obj is None:return 0
            text=obj['text']
            return max(lines(text,w*.97,pt),sum(max(1,math.ceil(value_width(z,obj.get('style',{}).get('font',font))*pt/(w*69))) for z in text.splitlines()))*pt*1.49/72
        ah=height(author,author['pt'])
        ch=height(credit,credit['pt'])
        if ah>ab-at-.05 or ch>cb-ct-.03:continue
        for shrink in range(13):
            tp=max(25,title['pt']-shrink)
            sp=max(15,sub['pt']-math.ceil(shrink*.55)) if sub else 0
            th,sh=height(title,tp),height(sub,sp)
            gap=.075 if sub else 0
            if th+gap+sh<b-t-.16:break
        else:continue
        def position(obj,top,height,pt,fill,preferred):
            obj.update(box=[x,top,w,height],pt=pt)
            obj['style'].update(align='center',color=choose(fill,preferred,'FFFFFF','102D42'))
        ty=t+(b-t-th-sh-gap)/2
        position(title,ty,th,tp,c,'FFFFFF' if contrast(c,'FFFFFF')>4.5 else '102D42')
        if sub:position(sub,ty+th+gap,sh,sp,c,'FFDF99' if contrast(c,'FFFFFF')>4.5 else '254B73')
        position(author,at+(ab-at-ah)/2,ah,author['pt'],ac,'102D42')
        position(credit,ct+(cb-ct-ch)/2,ch,credit['pt'],cc,'345264')
        return True
    print('Check cover against background. Shorten subtitle or assign explicit boxes within desk/layouts.json strips.')
    return False


def cell_widths(table):
    """Readable natural widths, preserving numeric columns and labels."""
    st=table['table_style']
    if st.get('widths'):return
    pt=st.get('pt',16)
    def length(s):return max(map(measure,str(s).split('\n')))
    def head(s):
        s=str(s)
        # A short CJK header can lose just the closing parenthesis or unit on export.
        if re.search(r'[\u3400-\u9fff]',s) and length(s)<=13 and s.endswith(('）',')',']','%','％')):
            return length(s)+.47*s.count('%')+.18
        return length(s)*.88
    st['widths']=[round(.25+max(head(col[0]),max(map(length,col[1:]),default=0))*pt/69,3)
                  for col in zip(*table['rows'])]

def wrap_cost(table,width):
    """A two-line caption is fine. Prefer another split to a broken short name or stranded CJK character."""
    st=table.get('table_style',{})
    weights=st.get('widths')
    if not weights:return 0.
    pt=st.get('pt',16)
    cost=0.
    for j,(wt,col) in enumerate(zip(weights,zip(*table['rows']))):
        room=(width*wt/sum(weights)-.20)*70/pt
        if room<=0:return .42
        for i,v in enumerate(col):
            s=str(v)
            if '\n'in s or not re.search(r'[\u3400-\u9fff]',s):continue
            n=measure(s)
            if n<=room:continue
            if j==0 and n<=7:cost+=.14
            elif n-room<=1.9:cost+=.055
            elif not i and n<=8:cost+=.035
    return min(.42,cost)


def value_width(text,font=None):
    """Reserve a second metric estimate for bold font substitution on another machine."""
    from typeflow import em
    # A compact Latin face can become a wider bold sans on export. Punctuation,
    # signs and numeral strings use a more conservative advance than body prose.
    def guard(c):
        if c.isdigit():return .71
        if c in '%％‰→←↔':return 1.04 if c not in '‰' else 1.5
        if c in '±+−×≈≥≤=':return .87
        if c in '.,:;':return .4
        if c.isspace():return .36
        if c in '[]()':return .51
        if c in 'mw':return 1.05
        if c.isascii() and c.isalpha():return .80 if c.isupper() else .65
        return max(.72,measure(c))
    bound=sum(guard(c) for c in text)
    if font:bound=max(bound,sum(em(c,font,True) for c in text))
    return max(bound,measure(text))

def measures(blocks,rect,pt,font=None):
    """Keep figures on one baseline. Lend spare column space to longer values."""
    x,y,w,h=rect
    count=len(blocks)
    if not 2<=count<=4 or any(not a or not b for a,b in blocks):return
    gap=min(.44,w*.033)
    room=w-gap*(count-1)
    width=room/count
    if width<2.2:return
    ems=[value_width(a,font) for a,_ in blocks]
    # Prefer near-equal columns. Permit a modest difference when one value is longer.
    hp=min(46,pt*1.92)
    while hp>=pt+3:
        need=[e*hp/66 for e in ems]
        take=sum(max(0,a-width) for a in need)
        spare=[max(0,width-max(.80*width,1.93,n)) for n in need]
        pool=sum(spare)
        if take<=pool+1e-8 and max(need)<=width*1.47:
            widths=[max(n,width)-(take*free/pool if pool else 0) for n,free in zip(need,spare)]
            if all(lines(a,row,hp)==1 for (a,_),row in zip(blocks,widths)):
                headline=hp*1.5/72
                prose=max(lines(b,row,pt) for (_,b),row in zip(blocks,widths))*pt*1.49/72
                if headline+prose+.13<=h:break
        hp-=1
    else:return
    top=y+(h-headline-prose-.13)*.395
    out=[];left=x
    for (value,meaning),row in zip(blocks,widths):
        out.append(([left,top,row,headline],value,hp,True))
        out.append(([left,top+headline+.13,row,prose],meaning,pt,False))
        left+=row+gap
    return out

def readings(blocks,rect,pt,font=None):
    """Align the label, the reported value and its interpretation in separate native text areas."""
    x,y,w,h=rect
    if not 2<=len(blocks)<=3 or any(not a or b.count('\n')!=1 for a,b in blocks):return
    values=[b.split('\n',1)for a,b in blocks]
    for rows in (1,2):
        cap=rows*pt*1.53/72
        gap=.09
        parts=measures(values,[x,y+cap+gap,w,h-cap-gap],pt,font)
        if not parts:continue
        result=[]
        for i,(label,_) in enumerate(blocks):
            big,explain=parts[2*i:2*i+2]
            left,top,width,_=big[0]
            if max(lines(label,width,pt),math.ceil(value_width(label,font)*pt/(width*67)))>rows:break
            if lines(explain[1],width,pt)>5:break
            result.extend([([left,top-gap-cap,width,cap],label,pt,True),big,explain])
        else:return result

def spread(blocks,rect,pt,role):
    """Compare two mechanisms in parallel, or a conclusion with its grounds beneath."""
    x,y,w,h=rect
    if len(blocks) not in (2,3) or w<7:return
    if role=='contrast' and len(blocks)==3 and all(a and b for a,b in blocks):
        # Two results first, then a common interpretation or calculation.
        label,body=blocks[-1]
        hp=pt+2
        hdr=label_lines(label,w,hp)*hp*1.5/72
        bh=lines(body,w-.1,pt)*pt*1.52/72
        gap=.18
        available=h-hdr-bh-gap-.10
        if available<1.15:return
        above=spread(blocks[:2],[x,y,w,available],pt,'contrast')
        if not above:return
        yy=y+available+gap
        return above+[([x,yy,w,hdr],label,hp,True),([x,yy+hdr+.10,w,bh],body,pt,False)]
    base=0
    intro=[]
    if len(blocks)==3:
        if role not in ('close','question','method') and blocks[0][0]:return
        a,b=blocks[0]
        if a and b and len(b)>38:return
        base=1
        title_pt=pt+4
        prefix=a or b
        hh=label_lines(prefix,w,title_pt)*title_pt*1.48/72
        intro=[([x,y,w,hh],prefix,title_pt,True)]
        if a and b:
            ht=lines(b,w,pt)*pt*1.47/72
            intro.append(([x,y+hh+.065,w,ht],b,pt,False))
            hh+=ht+.065
        y+=hh+.30
        h-=hh+.30
    elif role not in ('method','contrast','question','close'):return
    if h<1:return
    left,right=blocks[base:]
    if not (left[0] and right[0] and left[1] and right[1]):return
    from typeflow import RANGE
    shares=[.50,.55,.45,.60,.40]
    # Give a numeric range enough room to stay together in a caption.
    if RANGE.search(right[1]) and measure(right[1])>1.14*measure(left[1]):shares=[.45,.40,.50,.55,.60]
    elif RANGE.search(left[1]) and measure(left[1])>1.14*measure(right[1]):shares=[.55,.60,.50,.45,.40]
    for share in shares:
        lw=(w-.38)*share
        rw=w-.38-lw
        hp=pt+3 if min(lw,rw)>4.6 else pt+2
        lh=max(label_lines(z[0],width,hp) for z,width in ((left,lw),(right,rw)))
        if lh>2:continue
        first=lh*hp*1.48/72
        second=max(lines(z[1],width,pt) for z,width in ((left,lw),(right,rw)))*pt*1.5/72
        if first+second+.12>h:continue
        top=y+(h-first-second-.12)*(.22 if base else .36)
        out=list(intro)
        for l,width,block in ((x,lw,left),(x+lw+.38,rw,right)):
            out+= [([l,top,width,first],block[0],hp,True),
                   ([l,top+first+.12,width,second],block[1],pt,False)]
        return out

def protocol(blocks,rect,pt,font=None):
    """Aligned short labels to scan, longer clauses to speak. Keep native text in reading order."""
    x,y,w,h=rect
    if not (2<=len(blocks)<=4 and w>=6.4 and all(a and b for a,b in blocks)):return
    for size in (pt+1,pt):
        lsize=size+1
        widths=[(value_width(a,font)+.17)*lsize/68 for a,b in blocks]
        label=max(.202*w,max(widths))
        if label>.361*w:continue
        gap=max(.24,.024*w)
        col=w-label-gap
        if col<4:continue
        heights=[max(lines(b,col,size)*size*1.5,lsize*1.51)/72 for a,b in blocks]
        spare=h-sum(heights)
        if spare<.16*(len(heights)-1):continue
        sep=min(.58,spare/(len(blocks)+.4))
        pos=y+(spare-sep*(len(blocks)-1))*.42
        result=[]
        for (a,b),height in zip(blocks,heights):
            result.append(([x,pos,label,lsize*1.51/72],a,lsize,True))
            result.append(([x+label+gap,pos+.012,col,height-.012],b,size,False))
            pos+=height+sep
        return result

def sequence(areas,blocks,pt,footer,fpt,item,font):
    """Align sentences to two to four equally spaced panels of ONE verified horizontal source strip."""
    ensure(item and item.get('kind')=='paper_figure','sequence needs one intact horizontal paper figure')
    count=len(blocks)
    ensure(2<=count<=4 and all(not a and b.strip() for a,b in blocks),
           'give one plain caption per source panel in order (2–4), without headings')
    # slide_guard expands this PDF rectangle to whole pixels at 216 dpi.
    l,t,a,b=item['clip_pt']
    ensure(a>0 and b>0,'invalid source strip')
    aspect=(math.ceil((l+a)*3)-math.floor(l*3))/(math.ceil((t+b)*3)-math.floor(t*3))
    ensure(.8<=aspect/count<=2.65,'check the actual source panels, or choose the regular image layout')
    for x,y,w,h in areas[:8]:
        fh=max(.31,lines(footer,w,fpt)*fpt*1.52/72)
        foot=[x,y+h-fh,w,fh]
        h-=fh+.13
        gap=max(.17,.018*w)
        fig_w=min(w, (h-.18-pt*1.55/72)*aspect)
        if fig_w<=0:continue
        for step in range(15):
            width=fig_w-step*.12
            height=width/aspect
            col=(width+gap)/count-gap
            if col<1.65 or height<1.34:break
            needed=max(max(lines(t,col,pt), math.ceil(value_width(t,font)*pt/(col*68))) for _,t in blocks)
            if needed>2:continue
            ch=needed*pt*1.56/72
            spare=h-height-.17-ch
            if spare<0:continue
            left=x+(w-width)*.5
            top=y+spare*.44
            entries=[([left+i*(col+gap),top+height+.17,col,ch],t,pt,False) for i,(_,t) in enumerate(blocks)]
            return [left,top,width,height],entries,foot
    raise ValueError('Panel captions need room. Shorten them, split the figure or use regular prose.')

def add_numbers(book,mode):
    """The number uses only the unused end of a known footer. Respect active master fields and manual numbering."""
    from presave import page_marker
    from deck import load
    if not mode:return
    n=len(book.pages)
    spec=load(book.desk/'scan'/'index.json')
    auto={(x['master'],x['layout']) for x in spec['layouts'] if x.get('auto_numbers')}
    if mode=='auto':
        brief=Path(book.case_file).with_name('task.md')
        if brief.exists() and re.search(r'(?i)(?:无|不要|禁用|禁止|不加|去掉|不显示|不得|隐藏|取消|不需要|省略|不添加|不含).{0,6}页码|(?:omit|without|no|remove)\s+(?:slide|page)\s+number',brief.read_text('utf-8-sig')):return
    candidates=[]
    for i,page in enumerate(book.pages,1):
        if i==1 and mode=='auto' and (n==1 or page.get('role')=='cover'):continue
        if (page.get('master',0),page['layout']) in auto:continue
        if any(page_marker(o,i,n) or o.get('name')=='page_number' for o in page['items']):continue
        foot=next((o for o in page['items'] if o.get('name')=='citation'),None)
        if not foot or 'box' not in foot:return
        x,y,w,h=foot['box']
        pt=foot['pt']
        s=f'{i} / {n}'
        room=max(.72,measure(s)*pt/60+.14)
        available=w-room-.18
        # If any footer is full, prefer complete citations throughout.
        if (available<1 or pt*1.42/72>h+.005
          or max(value_width(t,book.font) for t in foot['text'].split('\n'))*pt>available*66):
            print('Footer occupied on slide',i,'retaining full citations. Shorten credits or number manually.')
            return
        style=dict(foot['style'],align='right',bold=True,leading=1.0,flush=True)
        marker=dict(kind='text',box=[x+w-room,y,room,h],name='page_number',text=s,pt=pt,style=style)
        candidates.append((page,foot,available,marker))
    for page,foot,width,marker in candidates:
        foot['box']=[*foot['box'][:2],width,foot['box'][3]]
        page['items'].append(marker)

def mixed_evidence(areas,blocks,pt,footer,fpt,table,photo,font):
    """A single comparison can depend on both a curve and a native table.
    Search figure/table partitions without scaling either axis independently."""
    ensure(table['kind']=='table' and photo['kind']=='paper_figure','use one original figure and one editable table')
    statement=blocks[0][1];details=blocks[1:]
    a,b=photo['clip_pt'][2:];aspect=a/b
    cell_widths(table)
    st=table['table_style'];weights=st['widths']
    rows=table['rows'];sz=st.get('pt',17)
    def needed(width):
        goal=table_height(table,width)
        if not math.isfinite(goal):return goal
        for i,wt in enumerate(weights):
            room=width*wt/sum(weights)-.135
            if room<=0:return math.inf
            for row in rows[1:]:
                s=str(row[i])
                if i and re.fullmatch(r'[\s.,−+\-±%\d]+',s) and value_width(s)*sz/72>room:return math.inf
        return goal
    best=None
    for x,y,w,h in areas[:8]:
        fh=max(.30,lines(footer,w,fpt)*fpt*1.51/72)
        foot=[x,y+h-fh,w,fh]
        for size in (pt+2,pt):
            n=label_lines(statement,w-.13,size)
            if n>2:continue
            sh=n*size*1.51/72
            ht=h-fh-sh-.35
            if ht<2.4:continue
            lead=([x,y+h-fh-.15-sh,w,sh],statement,size,True)
            gap=min(.36,w*.035)
            for r in range(34,67,2):
                left=(w-gap)*r/100;right=w-gap-left
                if left<2.75 or right<3.35:continue
                t=needed(right)
                if t>ht:continue
                th=min(ht,max(t*1.05,min(len(rows)*.59,ht*.67)))
                img_h=min(left/aspect,ht)
                if img_h<1.6 or img_h*aspect<2.35:continue
                x2=x+left+gap
                text=[]
                if details:
                    th=min(th,ht-.69)
                    if th<t:continue
                    text=paragraphs(details,[x2,y+th+.21,right,ht-th-.21],pt,'stack')
                    if not text:text=paragraphs(details,[x2,y+th+.19,right,ht-th-.19],pt,'inline')
                    if not text:continue
                    ty=y
                else:ty=y+(ht-th)*.43
                # Keep source plot as large as possible. Penalize wasted horizontal space.
                score=(img_h**2*aspect+.45*right*th)/(w*ht)-.2*(left-img_h*aspect)/w
                score+=.02*int(size>pt)
                if best is None or score>best[0]:
                    best=score,[x2,ty,right,th],[x,y,left,ht],text+[lead],foot
            if aspect>1.85 and not details and needed(w)<ht-1.73:
                th=max(needed(w),min(.53*len(rows),ht*.44))
                vh=ht-th-.18
                ih=min(w/aspect,vh)
                if ih>=1.62:
                    score=(ih**2*aspect+.41*w*th)/(w*ht)
                    if best is None or score>best[0]:
                        best=score,[x,y+vh+.18,w,th],[x,y,w,vh],[lead],foot
    if best:return best[1:]
    raise ValueError('No legible layout for the paired figure + table. Keep 2 or 3 rows, short column names, one short detail, or split this page.')

def row_guides(pictures,frames,color):
    """Two unobtrusive editable ticks outside a full figure. Never mark unrelated panels."""
    if len(pictures)!=3 or len(frames)!=3:return []
    if not all(p.get('kind')=='paper_figure'and p.get('clip_pt')and not p.get('fit_clear')for p in pictures):return []
    if not all(pictures[0].get(k)and all(p.get(k)==pictures[0][k]for p in pictures)for k in ('figure_id','page','file')):return []
    source=[p['clip_pt']for p in pictures]
    x,y,w,h=source[2]
    fx,fy,fw,fh=frames[2]
    if abs(fw*h/(fh*w)-1)>.001:return []
    if any(fx-a-c<.26 for a,b,c,d in frames[:2]):return []
    if source[0][1]+source[0][3]>=source[1][1]:return []
    if any(abs(source[0][k]-source[1][k])>.25 for k in [0,2]):return []
    markers=[]
    for n,(u,v,a,b) in enumerate(source[:2],1):
        if not(x<=u and y<=v and u+a<=x+w and v+b<=y+h and a>=w*.23 and b<=h*.12 and a/b>=5):return []
        middle=fy+(v+b/2-y)*fh/h
        if not fy+.035<middle<fy+fh-.035:return []
        if markers and middle-markers[0]['box'][1]<.16:return []
        markers.append(dict(kind='row_guide',name='Detail '+str(n)+' row',color=color,
                            box=[fx-.224,middle-.012,.184,.024],source_position=[pictures[2]['page'],v+b/2]))
    return markers


def long_strips(rect,frames,labels,pt):
    """Two horizontal details with their captions above, one full reference at right.
    Keep a common scale for the details. Retain the original extents, including the zero line."""
    ratios=[w/h for _,_,w,h in frames]
    if min(ratios[:2])<3 or max(ratios[:2])<5 or max(ratios[:2])>44:return
    if max(f[2]for f in frames[:2])>1.6*min(f[2]for f in frames[:2]):return
    x,y,w,h=rect
    best=None;gap=min(.34,w*.03)
    for share in (.58,.56,.60,.62,.64,.66,.68,.54,.52):
        left=(w-gap)*share
        right=w-gap-left
        if left<4.35 or right<2.72:continue
        widths=(left,left,right)
        lines=[label_lines(s,width-.22,pt)for s,width in zip(labels,widths)]
        if max(lines)>3:continue
        caps=[k*pt*1.54/72 for k in lines]
        rh=min(h-caps[2]-.1,right/ratios[2])
        rw=rh*ratios[2]
        if min(rh,rw)<2.08:continue
        space=h-caps[0]-caps[1]-.54
        scale=min(left/max(f[2] for f in frames[:2]),space/sum(f[3]for f in frames[:2]))
        if scale*min(f[3]for f in frames[:2])<.18 or scale*min(f[2]for f in frames[:2])<3.66:continue
        views=[];parts=[]
        extra=space-scale*sum(f[3]for f in frames[:2])
        cursor=y+.26*extra
        for j,(_,_,fw,fh) in enumerate(frames[:2]):
            parts.append(([x,cursor,left,caps[j]],labels[j],pt,False))
            cursor+=caps[j]+.105
            views.append([x+(left-scale*fw)/2,cursor,scale*fw,scale*fh])
            cursor+=scale*fh+.33+.48*extra
        top=y+(h-rh-caps[2]-.1)*.5
        views.append([x+left+gap+(right-rw)/2,top,rw,rh])
        parts.append(([x+left+gap,top+rh+.1,right,caps[2]],labels[2],pt,False))
        score=scale*max(f[2]for f in frames[:2])+.93*rw-.55*sum(caps)
        if best is None or score>best[0]:best=score,views,parts
    if best:return best[1:]


def compare_panels(rect,frames,labels,pt):
    """Two labelled examples at left and one reference panel at right.
    Preserve three separate native crops. Choose the most legible fit after containment."""
    x,y,w,h=rect
    ratios=[f[2]/f[3] for f in frames]
    gap=min(.33,w*.03)
    hh=(h-.21)/2
    if hh<1.22:return
    best=None
    for share in (.5,.53,.56,.58,.47,.44):
        left=(w-gap)*share
        right=w-left-gap
        if min(left,right)<2.7:continue
        lines_below=label_lines(labels[2],right-.15,pt)
        if lines_below>3:continue
        cap=lines_below*pt*1.52/72
        rh=h-cap-.12
        if rh<1.8:continue
        big_h=min(rh,right/ratios[2])
        big_w=big_h*ratios[2]
        if min(big_h,big_w)<1.8:continue
        for frac in (.61,.57,.65,.53,.69,.72,.47,.70,.68,.67,.63,.59):
            fw=(left-.14)*frac
            tw=left-fw-.14
            # A full-width blank after a short figure number separates the key
            # from its explanation. Keep the complete reference on one line.
            texts=[];heights=[]
            for s in labels[:2]:
                name,sep,body=s.partition('　')
                if sep and 0<len(name)<=16 and body and re.search(r'[0-9A-Z]',name):
                    if label_lines(name,tw-.07,pt)>1:break
                    s=name+'\n'+body
                    count=1+label_lines(body,tw-.13,pt)
                    # PowerPoint can hang punctuation beyond a tight right edge.
                    if measure(body)<=7 and measure(body)*pt/72+.11>tw:break
                else:count=label_lines(s,tw-.15,pt)
                heights.append(count*pt*1.55/72)
                texts.append(s)
            if len(heights)<2:continue
            if max(heights)>hh or tw<1.22:continue
            views=[];parts=[];areas=[]
            for j,r in enumerate(ratios[:2]):
                row=y+(hh+.21)*j
                ih=min(hh,fw/r)
                iw=ih*r
                if min(ih,iw)<1.15:break
                areas.append(ih*iw)
                views.append([x+(fw-iw)*.5,row+(hh-ih)*.5,iw,ih])
                parts.append(([x+fw+.14,row+(hh-heights[j])*.5,tw,heights[j]],texts[j],pt,False))
            if len(areas)!=2:continue
            # Compare effective image areas. Do not sacrifice either example for unused room.
            score=(min(areas)*2+big_h*big_w)/(w*h)-.045*sum(heights)/hh
            if best and best[0]>=score:continue
            by=y+(rh-big_h)*.48
            views.append([x+left+gap+(right-big_w)*.5,by,big_w,big_h])
            parts.append(([x+left+gap,by+big_h+.12,right,cap],labels[2],pt,False))
            best=score,views,parts
    if best:return best[1:]
    return long_strips(rect,frames,labels,pt)

def report(areas,blocks,pt,footer,fpt,item,side,fraction,role,lang,font=None,pair=None,setup=None,examples=None):
    """One authored sentence set apart from discussion. Keep the image, table or method central."""
    if setup:
        # Set the scope before an exhibit, preserving the original source and bottom baseline.
        for x,y,w,h in areas[:8]:
            rows=label_lines(setup,w-.15,pt)
            if rows>2:continue
            height=rows*pt*1.52/72
            if h-height<2.0:continue
            try:
                figure,parts,foot=report([[x,y+height+.12,w,h-height-.12]],blocks,pt,footer,fpt,item,
                                         side,fraction,role,lang,font,pair,examples=examples)
            except ValueError:continue
            return figure,parts+[([x,y,w,height],setup,pt,False)],foot
        raise ValueError('Shorten setup or reduce the other material on this slide. Keep the study condition in view.')
    statement=blocks[0][1]
    body=blocks[1:]
    ensure(statement.strip(),'write the main sentence')
    if not body and not item and not pair:
        raise ValueError('Give a reason, a comparison, or the limits of this claim in detail=')
    if item and item['kind']=='table' and item.get('table_style'):cell_widths(item)
    for x,y,w,h in areas[:8]:
        fh=max(.29,lines(footer,w,fpt)*fpt*1.51/72)
        foot=[x,y+h-fh,w,fh]
        usable=h-fh-.16
        if usable<1.15:continue
        below=role in ('result','evidence','contrast') and (item or pair or role=='contrast' and len(body)==3)
        for size in (pt+3,pt+1,pt):
            rows=label_lines(statement,w-.13,size)
            if rows>2:continue
            lead=rows*size*1.51/72
            rest=usable-lead-.15
            if rest<1.05:continue
            top=y if below else y+lead+.15
            claim=([x,y+usable-lead if below else y,w,lead],statement,size,True)
            if pair and len(pair)==3:
                ensure(examples and len(examples)==3,'supply each original region')
                choice=compare_panels([x,top,w,rest],examples,pair,pt)
                if choice:
                    views,parts=choice
                    return views,parts+[claim],foot
                continue
            if pair:
                ensure(len(pair)==2,'use a pair of captions')
                gap=min(.34,w*.035)
                cw=(w-gap)/2
                for cpt in (pt,pt-1,max(15,pt-2)):
                    cap=max(label_lines(c,cw,cpt) for c in pair)*cpt*1.53/72
                    vh=rest-cap-.11
                    if vh<1.85:continue
                    views=[[x+i*(cw+gap),top,cw,vh] for i in (0,1)]
                    parts=[([r[0],top+vh+.11,cw,cap],t,cpt,False) for t,r in zip(pair,views)]
                    return views,parts+[claim],foot
                continue
            if not body:
                if item['kind']=='table':
                    needed=table_height(item,w)
                    if needed>rest:continue
                    ht=min(rest,max(needed*1.12,len(item['rows'])*.66))
                    fig=[x,top+(rest-ht)*.41,w,ht]
                else:fig=[x,top,w,rest]
                return fig,[claim],foot
            if role=='readings':
                ensure(not item,'separate a reading comparison from an exhibit')
                parts=readings(body,[x,top,w,rest],pt,font)
                if parts:return None,[claim]+parts,foot
                continue
            if not item:
                if role in ('method','protocol') and len(body)>=3:mode='protocol'
                elif len(body)==2:mode='contrast'
                else:mode=role
            else:mode=role
            # Compose a second reading region, returning its true footer to the original baseline.
            try:
                fig,parts,_=compose([[x,top,w,rest+fh+.15]],body,pt,footer,fpt,item,
                                    side,fraction,mode,lang,font)
                if any(r[1]+r[3]>top+rest+.02 for r,*_ in parts):continue
                if fig and fig[1]+fig[3]>top+rest+.02:continue
            except ValueError:continue
            return fig,(parts+[claim] if below else [claim]+parts),foot
    if role=='readings':raise ValueError('No legible layout for readings. Shorten each label and explanation, or use - label | value and explanation.')
    if pair and len(pair)==3:raise ValueError('No legible layout for three regions. Shorten the captions, keep two figures, or move one to a separate slide.')
    if pair:raise ValueError('Shorten the pair captions or show the panels separately.')
    # Preserve every phrase and every exhibit. A narrow master may require inline emphasis.
    fig,parts,footer=compose(areas,blocks,pt,footer,fpt,item,side,fraction,role,lang,font)
    return fig,[(r,s,z,b or s==statement) for r,s,z,b in parts],footer


def compose(areas,blocks,pt,footer,fpt,item,side,fraction,role,lang,font=None,setup=None):
    """Pick the largest usable image after containment, not the largest empty frame."""
    if setup:
        # Reserve a separate line inside the template-safe area, above the real page source.
        for x,y,w,h in areas[:8]:
            size=pt+2
            if value_width(setup,font)*size>w*67:size=pt
            nl=label_lines(setup,w,size)
            if nl>2:continue
            ht=nl*size*1.52/72
            margin=.20
            reserve=ht+2*margin
            if h-reserve<1.4:continue
            try:
                fig,parts,foot=compose([[x,y,w,h-reserve]],blocks,pt,footer,fpt,item,side,fraction,role,lang,font)
            except ValueError:continue
            line=[x,foot[1]+margin,w,ht]
            foot[1]+=reserve
            return fig,parts+[(line,setup,size,True)],foot
        raise ValueError('Shorten the method condition or the page. Keep a separate readable line and citation.')
    if role=='sequence':return sequence(areas,blocks,pt,footer,fpt,item,font)
    if item and item['kind']=='table' and item.get('table_style'):
        cell_widths(item)
    if item and side!='auto':
        # A wide figure and two short reading instructions can share the full width.
        # Avoid a silent 52% fallback for the image when the captions can sit side by side.
        if (side=='top' and .25<=fraction<=.77 and item.get('kind')=='paper_figure'
            and len(blocks)==2 and item['clip_pt'][2] > 1.55*item['clip_pt'][3]):
            for x,y,w,h in areas[:6]:
                fh=max(.31,lines(footer,w,fpt)*fpt*1.52/72)
                foot=[x,y+h-fh,w,fh]
                h-=fh+.13
                if min(w,h)<2.55:continue
                # A single extra line in either caption must not silently halve a wide image.
                # Keep both captions on one baseline. Allow a single point of relief for long labels.
                sizes=(pt,pt-1) if pt>=19 else (pt,)
                for r in (fraction,fraction-.03,fraction-.06,.52):
                    if r<.52 or r>fraction:continue
                    eh=h*r
                    for cap_pt in sizes:
                        trial=spread(blocks,[x,y+eh+.17,w,h-eh-.17],cap_pt,'contrast')
                        if trial:return [x,y,w,eh],trial,foot
        return arrange(areas,blocks,pt,footer,fpt,item,side,fraction)
    best=None
    for x,y,w,h in areas[:8]:
        fh=max(.28,lines(footer,w,fpt)*fpt*1.5/72)
        foot=[x,y+h-fh,w,fh]
        h-=fh+.15
        if min(w,h)<1.0:continue
        if not item:
            if role=='protocol':
                trial=protocol(blocks,[x,y,w,h],pt,font)
                if trial:return None,trial,foot
            trial=measures(blocks,[x,y,w,h],pt,font) if role=='measures' else spread(blocks,[x,y,w,h],pt,role)
            if trial:return None,trial,foot
            for size in ([pt+2,pt] if role in ('close','question') else [pt]):
                for mode in ('stack','inline'):
                    trial=paragraphs(blocks,[x,y,w,h],size,mode)
                    if trial:return None,trial,foot
            continue
        kind=item['kind']
        aspect=None
        if kind=='paper_figure':
            a,b=item['clip_pt'][2:]
            aspect=a/b
        elif kind=='image' and 'file' in item:
            from PIL import Image
            with Image.open(item['file']) as im:aspect=im.width/im.height
        for side0 in ('top','left'):
            for a in range(40,82,2):
                r=a/100
                if side0=='top':
                    view=[x,y,w,h*r]
                    prose=[x,y+h*r+.16,w,h*(1-r)-.16]
                else:
                    view=[x,y,w*r,h]
                    prose=[x+w*r+.33,y,w*(1-r)-.33,h]
                vw,vh=view[2:]
                if min(prose[2],vw)<2.24 or vh<1.25 or prose[3]<.32:continue
                if aspect:
                    scale=min(vw/aspect,vh)
                    if scale<1.25 or scale*aspect<2.05:continue
                    # Source width and height of text labels matter after scaling.
                    used=scale**2*aspect
                    score=used/(w*h)-.15*(vw*vh-used)/(w*h)
                elif kind=='table':
                    need=table_height(item,vw)
                    if need>vh:continue
                    # A two-row table should never be stretched to fill the whole slide.
                    ideal=max(need,min(h*.65,max(need*1.22,len(item['rows'])*.62)))
                    if side0=='left' and vh>ideal:
                        view[1]+=(vh-ideal)*.34
                        view[3]=vh=ideal
                    score=.55*vw/w+.36*min(1,vh/ideal)-.6*abs(vh-ideal)/h
                    score-=wrap_cost(item,vw)
                    if w>12 and len(item['rows'][0])<=3 and side0=='left':score+=.29-1.45*abs(r-.58)
                else:
                    if vw<max(4,.68*len(item['categories'])) or vh<2.4:continue
                    score=vw*vh/(w*h)
                mode='stack'
                trial=spread(blocks,prose,pt,'contrast') if aspect and aspect>1.55 and side0=='top' and len(blocks)==2 else None
                if not trial:trial=paragraphs(blocks,prose,pt,mode)
                if not trial:
                    trial=paragraphs(blocks,prose,pt,'inline')
                    score-=.02
                if not trial:continue
                # Penalize a near-empty last line and the number of lines in a narrow rail.
                for rect,t,sz,_ in trial:
                    load=measure(t)*sz/(rect[2]*70)
                    if '\n' not in t and load>1 and load%1<.18:score-=.04
                    if load>2.2:score-=.024*(load-2)
                    if side0=='left' and load>1.05 and lang=='zh' and '\n' not in t:
                        capacity=rect[2]*72/sz
                        # Guard a usable measure for facts, labels and their units in narrow columns.
                        score-=.016*max(0,min(5,16.0-capacity))
                        if capacity<13.25 and len(t)>18:score-=.052
                if best is None or best[0]<score:best=score,view,trial,foot
    if best:return best[1:]
    return arrange(areas,blocks,pt,footer,fpt,item,side,fraction)
