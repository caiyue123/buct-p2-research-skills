"""Layout fallback for dense scientific slides. Preserve groups of aligned boxes."""
import math
import unicodedata
from pptx.util import Inches
from slide_guard import fit_region

def bounds(rect,angle=0):
    x,y,w,h=rect
    a=math.radians(angle)
    nw=abs(w*math.cos(a))+abs(h*math.sin(a))
    nh=abs(h*math.cos(a))+abs(w*math.sin(a))
    return [x+(w-nw)/2,y+(h-nh)/2,nw,nh]

def overlap(a,b):
    return math.prod(max(0,min(a[i]+a[i+2],b[i]+b[i+2])-max(a[i],b[i])) for i in (0,1))

def measure(s):
    return sum(1.0 if unicodedata.east_asian_width(c) in ('W','F') else .30 if c in " .,:ilI'" else .64 for c in s)

def title_size(s,rect):
    lines=s.splitlines() or [""]
    width=max(1,max(map(measure,lines)))
    # Leave room for CJK fallbacks, bold type and end-of-line punctuation.
    horizontal=(rect[2]-.23)*72/width/1.12
    vertical=(rect[3]-.05)*72/(1.25*len(lines))
    return max(16,math.floor(min(31,horizontal,vertical)))

def body_area(page,layout,head,size,protected):
    w,h=size
    left=.04*w
    top=.27 if head is None else head[1]+head[3]+.11
    if head and (min(head)<0 or head[0]+head[2]>w+.01 or any(overlap(head,z['box'])>.001 for z in protected)):
        raise ValueError("protected or invalid title")
    bottom=h-.16
    if head:
        # A title can occupy just part of a dark header. A body line must not straddle its lower edge.
        profile=layout.get("profile",{})
        from theme import ratio
        for part in profile.get('plates',[]):
            a,b,c,d=part['box']
            ink=part.get('rgb')
            if not ink or not profile.get('base') or ratio(ink,profile['base'])<1.25:continue
            if (c>=.76*w and .025*h<=d<=.34*h and b<=.05*h and a<=head[0]+head[2]/2<=a+c
                and b<=head[1]+head[3]/2<=b+d and b+d>head[1]+head[3]-.08):
                top=max(top,b+d+.12)
    box=[left,top,w-2*left,bottom-top]
    if (scan:=layout.get('view')) and (head is None or head==scan['title']):
        box=scan['body'][:]
        if head is None and page.get('role')=='cover' and scan['title_bg']==scan['body_bg']:
            a,b,c,d=scan['title']
            x,y,s,t=box
            # Reuse only the shared clear column. Never span a different coloured header.
            if min(a+c,x+s)-max(a,x)>.73*s and y-b-d<.19:
                box=[max(a,x),b,min(a+c,x+s)-max(a,x),y+t-b]
    if min(box[2:])<1.1:raise ValueError("no room below title")
    area=[v/914400 for v in fit_region([Inches(x) for x in box],protected)]
    if page.get('_credit_gap'):
        area[3]-=page['_credit_gap']
        if area[3]<1.1:raise ValueError("no free row for inherited text")
    return area

def reflow(page,source,template):
    from layout import role,TITLE,kind
    shapes=[s for s in source['shapes'] if not s.get('empty_placeholder')]
    heads=[s for s in shapes if (s['id']==page['title_id'] if 'title_id' in page else role(s) in TITLE)]
    if len(heads)>1 or ('title_id' in page and not heads):raise ValueError("ambiguous title")
    body=[s for s in shapes if s not in heads]
    if not shapes or any(not s['box'] or min(s['box'][2:])<=0 for s in body):raise ValueError("check source bounds")
    sizes=template['size']
    best=None
    for l in template['layouts']:
        if l['index']!=page.get('layout',l['index']) or l['master']!=page.get('master',l['master']):continue
        titles=[t for t in l['slots'] if role(t) in TITLE and t['box']]
        title=titles[0] if heads and titles else None
        if heads and not title and page.get("slots_only"):continue
        rect=title['box'] if title else None
        zones=page.get('keep_clear',[])+l.get('protected',[])
        try:area=body_area(page,l,rect,sizes,zones)
        except ValueError:continue
        if title and (rect[1]+rect[3]>sizes[1]*.40 or rect[3]<.45):continue
        extra=sum(role(t) in ('BODY','OBJECT','SUBTITLE','PICTURE','CHART','TABLE') for t in l['slots'])
        if not heads and titles:continue
        score=(rect[2]*3+100 if title else 0)+area[2]*area[3]/sizes[0]-extra*.4
        if title and page.get("role")=="cover" and role(title)=="CENTER_TITLE":score+=5
        if best is None or score>best[0]:best=(score,l,title,area,zones)
    if best is None:raise ValueError("no legal content area")
    score,l,title,area,zones=best
    mapping={}
    if heads:
        text=heads[0].get('text','')
        if title:
            dest=dict(slot=title['slot'],pt=title_size(text,title['box']))
        else:
            # No title slot in the eligible layouts. Reserve an editable, independent row.
            x,y,w,h=area
            th=min(h*.30,max(.65,.58*len(text.splitlines())))
            rect=[x,y,w,th]
            dest=dict(box=rect,pt=title_size(text,rect),compact=True,accent=page.get("theme_emphasis",True))
            area=[x,y+th+.12,w,h-th-.12]
        mapping[str(heads[0]['id'])]=dest
    if not body:
        return dict(master=l["master"],layout=l["index"],map=mapping,
                    layout_basis=dict(name=l["name"],strategy="editable title",source_order=list(map(int,mapping))))
    # One transformation per page keeps figures next to their captions and rows aligned.
    records=[(s,bounds(s['box'],s.get('rotation',0))) for s in body]
    left=min(b[0] for s,b in records)
    top=min(b[1] for s,b in records)
    sw=max(b[0]+b[2] for s,b in records)-left
    sh=max(b[1]+b[3] for s,b in records)-top
    x0,y0,w,h=area
    sx,sy=min(1.6,w/sw),min(1.25,h/sh)
    x0+=(w-sw*sx)/2
    y0+=(h-sh*sy)/2
    boxes={}
    for s,b in records:
        x,y,bw,bh=s['box']
        r=[x0+(x-left)*sx,y0+(y-top)*sy,bw*sx,bh*sy]
        if s.get('rotation'):
            m=min(sx,sy)
            r=[r[0]+(r[2]-bw*m)/2,r[1]+(r[3]-bh*m)/2,bw*m,bh*m]
        boxes[s['id']]=r
    # Small overlaps in the source often come from automatic text-box growth.
    for s,_ in records:
        r=boxes[s['id']]
        if s.get('rotation'):continue
        for other,_ in records:
            b=boxes[other['id']]
            # Trim a little unoccupied space at the right edge of a left-aligned caption.
            if (kind(s)=='body' and s.get('text','').strip() and not other.get('rotation')
                and r[0]<b[0] and overlap(r,b)>.001 and r[0]+r[2]-b[0]<min(.50,.12*r[2])
                and max(map(measure,s['text'].splitlines()))*(s.get('base_pt') or 18)*1.12/72 < b[0]-r[0]-.12):
                r[2]=b[0]-r[0]-.055
            if r[1]<b[1] and overlap(r,b)>.001 and r[1]+r[3]-b[1]<min(.18,.25*r[3]):
                r[3]=b[1]-r[1]-.025
    for s,b in records:
        r=boxes[s['id']]
        visible=bounds(r,s.get('rotation',0))
        if any(overlap(visible,z['box'])>.001 for z in zones):raise ValueError("reserved area collision")
        dest=dict(box=[round(v,5) for v in r])
        if kind(s)=='body' and s.get('text','').strip():
            pt=s.get('base_pt') or 18
            n=max(1,len(s['text'].splitlines()))
            limit=(r[3]*72-1)/(1.23*n)
            chosen=min(32,pt*min(1.04,sx,sy),limit)
            dest.update(pt=round(max(12,chosen),1),compact=True,accent=bool(pt>=20 and pt<28 and page.get("theme_emphasis",True)))
        mapping[str(s['id'])]=dest
    return dict(master=l['master'],layout=l['index'],map=mapping,
                layout_basis=dict(name=l['name'],strategy='grouped reflow',content_region=area,
                    source_order=[s["id"] for s in shapes],scale=[sx,sy],reserved=zones))
