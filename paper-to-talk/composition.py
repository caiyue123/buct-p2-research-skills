"""Plan clear reading areas against native template layers. All geometry in inches."""
from pathlib import Path
import math, re
from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER as PH
from deck import box, ensure
from slide_guard import protected
from palette import background
from pageflow import clear, lines, label_lines, measure, table_height, paragraphs, arrange

def frames(template,master=0):
    """Rank content layouts, keep master/title choices visible for the author."""
    p=Presentation(str(template))
    W,H=p.slide_width.inches,p.slide_height.inches
    result=[]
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
                           background=background(layout),check_background=risky or not background(layout),score=round(score,4)))
    return sorted(result,key=lambda r:-r['score'])

def cell_widths(table):
    """Readable natural widths, preserving numeric columns and labels."""
    st=table['table_style']
    if st.get('widths'):return
    pt=st.get('pt',16)
    def length(s):return max(map(measure,str(s).split('\n')))
    st['widths']=[round(.25+max(length(col[0])*.88,max(map(length,col[1:]),default=0))*pt/69,3)
                  for col in zip(*table['rows'])]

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

def spread(blocks,rect,pt,role):
    """Compare two mechanisms in parallel, or a conclusion with its grounds beneath."""
    x,y,w,h=rect
    if len(blocks) not in (2,3) or w<7:return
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
                for r in (fraction,fraction-.03,fraction-.06):
                    if r<.52:continue
                    eh=h*r
                    trial=spread(blocks,[x,y+eh+.17,w,h-eh-.17],pt,'contrast')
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
                    ideal=min(h*.65,max(need*1.22,len(item['rows'])*.62))
                    if side0=='left' and vh>ideal:
                        view[1]+=(vh-ideal)*.34
                        view[3]=vh=ideal
                    score=.55*vw/w+.36*min(1,vh/ideal)-.6*abs(vh-ideal)/h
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
