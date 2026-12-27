"""Estimate printable regions in inches. Recheck actual font metrics after export."""
import math, re, unicodedata
from functools import lru_cache
from deck import ensure

def clear(rect,zones):
    """Return clear rectangles in descending area, including alternatives around side marks."""
    x,y,w,h=rect
    options=[(x,y,x+w,y+h)]
    for z in zones:
        a,b,u,v=z['box']
        ensure(min(u,v)>0 and all(map(math.isfinite,(a,b,u,v))),'invalid reserved box')
        work=set()
        for l,t,r,d in options:
            if r<=a or d<=b or l>=a+u or t>=b+v:
                work.add((l,t,r,d))
                continue
            for q in ((l,t,a-.08,d),(a+u+.08,t,r,d),(l,t,r,b-.08),(l,b+v+.08,r,d)):
                if q[2]-q[0]>=1 and q[3]-q[1]>=.2:work.add(q)
        options=sorted(work,key=lambda q:(-(q[2]-q[0])*(q[3]-q[1]),q))[:64]
    return [[l,t,r-l,d-t] for l,t,r,d in options]

@lru_cache(maxsize=2048)
def measure(s):
    def advance(c):
        if unicodedata.east_asian_width(c) in 'WF' or c in '“”‘’…—':return 1
        if c in 'il.,:!|/()[] ':return .33
        if c in 'WMwm':return .91
        if c.isdigit():return .59
        return .72 if c.isupper() else .57
    return sum(map(advance,s))

@lru_cache(maxsize=2048)
def lines(s,w,pt):
    limit=w*70/pt
    if limit<=0:return math.inf
    n=0
    for line in s.split('\n'):
        n+=1
        used=0
        for token in re.findall(r'[A-Za-z0-9_.+-]+|.',line):
            a=measure(token)
            if used and used+a>limit:
                n+=1
                used=0
            if a>limit:
                n+=math.ceil(a/limit)-1
                a=a%limit
            used+=a
    return n

def table_height(item,w):
    rows=item['rows']
    style=item.get('table_style',{})
    pt=style.get('pt',16)
    ensure(pt>=12,'table below 12 pt, check brief and select fewer columns')
    ensure(rows and rows[0] and all(len(r)==len(rows[0]) for r in rows),'bad table shape')
    weights=style.get('widths') or [1]*len(rows[0])
    ensure(len(weights)==len(rows[0]) and min(weights)>0,'check table widths')
    count=1
    for col,weight in enumerate(weights):
        width=w*weight/sum(weights)-.20
        for i,row in enumerate(rows):
            s=str(row[col])
            if i and re.fullmatch(r'[−+\-.,\d%]+',s) and measure(s)*pt>width*70:return math.inf
            count=max(count,lines(s,width,pt))
    # Native table rows receive equal heights, even with multi-line headers.
    return len(rows)*(.105+count*pt*1.34/72)

@lru_cache(maxsize=512)
def mixed_width(s):
    """Allow for CJK/Western spacing and wider digits when the renderer substitutes fonts."""
    if not (re.search(r'[\u3400-\u9fff]',s) and re.search(r'[0-9A-Za-z]',s)):return 0
    def em(c):
        if unicodedata.east_asian_width(c) in 'WF' or c in '“”‘’…—':return 1
        if c.isspace() or c in '.,:':return .39
        if c.isdigit():return .71
        return max(measure(c),.75 if c.isupper() else .63)
    runs=re.findall(r'[0-9A-Za-z]+(?:[.,][0-9]+)*',s)
    return sum(em(c) for c in s)+min(.6,.14*len(runs))

def narrow_line(text,width,pt):
    return '\n' not in text and mixed_width(text)*pt>width*70

@lru_cache(maxsize=2048)
def label_lines(text,width,pt):
    """Allow bold fallback faces to wrap inside the label, before placing its explanation."""
    normal=lines(text,width,pt)
    if not text or width<=0:return normal
    # Latin labels can widen in a substituted sans font. Use the normal
    # word-aware line breaker so a whole word moving down takes a full row.
    ratio=min(1.0, sum(c.isascii() and c.isalnum() for c in text)/max(1,len(text.replace(' ',''))))
    return max(normal,lines(text,width/(1+.20*ratio),pt),
               2 if normal==1 and narrow_line(text,width,pt) else 1)

def paragraphs(blocks,rect,pt,mode):
    x,y,w,h=rect
    groups=[]
    for label,body in blocks:
        if mode=='inline' and label and body:
            lw=max(measure(label)*pt/69+.1,mixed_width(label)*pt/67+.11)
            if lw>w*.36:return
            pair=[(0,lw,label,True),(lw+.12,w-lw-.12,body,False)]
            groups.append([pair])
        else:
            groups.append([[(0,w,s,bold)] for s,bold in [(label,True),(body,False)] if s])
    rows=[]
    for group in groups:
        for j,pair in enumerate(group):
            cells=[]
            for dx,width,s,bold in pair:
                size=pt+2 if bold and mode=='stack' and measure(s)* (pt+2)<width*68 else pt
                rows_needed=label_lines(s,width,size) if bold else lines(s,width,size)
                if rows_needed==1 and not bold and narrow_line(s,width,size):rows_needed=2
                cells.append((dx,width,s,bold,size,rows_needed*size*1.47/72))
            rows.append((j==0,max(c[-1] for c in cells),cells))
    spare=h-sum(height for _,height,_ in rows)
    if spare<.055*(len(rows)-1):return
    gap=min(.38,spare/(len(groups)+.6))
    y+=max(0,spare-gap*(len(groups)-1)-.055*(len(rows)-len(groups)))*.32
    out=[]
    for i,(first,height,cells) in enumerate(rows):
        if i:y+=gap if first else .055
        for dx,width,s,bold,size,_ in cells:out.append(([x+dx,y,width,height],s,size,bold))
        y+=height
    if y<=rect[1]+h+.0001:return out

def arrange(areas,blocks,pt,footer,fpt,item,side,fraction):
    kind=item and item['kind']
    if item:
        ensure(side in ('left','right','top','auto') and .25<=fraction<=.77,'invalid exhibit split')
        if side=='auto':
            side='top' if kind=='table' else 'left'
            if kind=='paper_figure' and item['clip_pt'][2]>2*item['clip_pt'][3]:side='top'
    for x,y,w,h in areas:
        fh=max(.31,lines(footer,w,fpt)*fpt*1.52/72)
        foot=[x,y+h-fh,w,fh]
        h-=fh+.13
        if h<=0:continue
        for orientation in ([side,'left' if side=='top' else 'top'] if item else [None]):
            for mode in ('stack','inline','plain'):
                for ratio in (fraction,.52,.6,.47,.65,.42,.7,.36,.31) if item else [1]:
                    rect=[x,y,w,h]
                    figure=None
                    if orientation=='top':
                        eh=h*ratio
                        figure=[x,y,w,eh]
                        rect=[x,y+eh+.16,w,h-eh-.16]
                    elif orientation:
                        ew=w*ratio
                        figure=[x if orientation=='left' else x+w-ew,y,ew,h]
                        rect=[x+w*ratio+.26 if orientation=='left' else x,y,w-ew-.26,h]
                    if rect[2]<1.8 or rect[3]<=0:continue
                    if figure:
                        ew,eh=figure[2:]
                        if kind=='table':
                            if table_height(item,ew)>eh:continue
                        elif kind=='chart':
                            if ew<max(3.8,.7*len(item['categories'])) or eh<2.35:continue
                        elif ew<2.6 or eh<1.5:continue
                    parts=paragraphs(blocks,rect,pt,mode)
                    if parts:return figure,parts,foot
    raise ValueError('No legible layout at requested sizes. Check table widths, shorten text or choose another layout.')
