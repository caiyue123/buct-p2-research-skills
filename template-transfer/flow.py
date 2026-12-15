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
    width=max(measure(l) for l in s.split('\n'))
    ideal=min(31,math.floor((rect[2]-.23)*72/max(1,width)/1.04))
    return ideal if ideal>=23 else 24

def body_area(page,layout,head,size,protected):
    w,h=size
    left=.04*w
    top=.27 if head is None else head[1]+head[3]+.11
    if head and (min(head)<0 or head[0]+head[2]>w+.01 or any(overlap(head,z['box'])>.001 for z in protected)):
        raise ValueError("protected or invalid title")
    box=[left,top,w-2*left,h-top-.16]
    if min(box[2:])<1.1:raise ValueError("no room below title")
    return [v/914400 for v in fit_region([Inches(x) for x in box],protected)]

def reflow(page,source,template):
    from layout import role,TITLE,kind
    shapes=[s for s in source['shapes'] if not s.get('empty_placeholder')]
    heads=[s for s in shapes if (s['id']==page['title_id'] if 'title_id' in page else role(s) in TITLE)]
    if len(heads)>1 or ('title_id' in page and not heads):raise ValueError("ambiguous title")
    body=[s for s in shapes if s not in heads]
    if not body or any(not s['box'] or min(s['box'][2:])<=0 for s in body):raise ValueError("check source bounds")
    sizes=template['size']
    best=None
    for l in template['layouts']:
        if l['index']!=page.get('layout',l['index']) or l['master']!=page.get('master',l['master']):continue
        titles=[t for t in l['slots'] if role(t) in TITLE and t['box']]
        if heads and not titles:continue
        title=titles[0] if heads else None
        rect=title['box'] if title else None
        zones=page.get('keep_clear',[])+l.get('protected',[])
        try:area=body_area(page,l,rect,sizes,zones)
        except ValueError:continue
        if title and (rect[1]+rect[3]>sizes[1]*.40 or rect[3]<.45):continue
        extra=sum(role(t) in ('BODY','OBJECT','SUBTITLE','PICTURE','CHART','TABLE') for t in l['slots'])
        if not heads and titles:continue
        score=(rect[2]*3 if title else 0)+area[2]*area[3]/sizes[0]-extra*.4
        if best is None or score>best[0]:best=(score,l,title,area,zones)
    if best is None:raise ValueError("no legal content area")
    score,l,title,area,zones=best
    mapping={}
    if heads:
        mapping[str(heads[0]['id'])]=dict(slot=title['slot'],pt=title_size(heads[0].get('text',''),title['box']))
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
