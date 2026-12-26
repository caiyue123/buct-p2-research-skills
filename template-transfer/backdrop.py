"""Measure *empty* layouts when an imported theme cannot be safely read from its XML.
Use only the original renderer. Never paste a master bitmap or draw over artwork.
"""
from collections import Counter
from functools import lru_cache
from math import ceil,floor
from pathlib import Path
from PIL import Image
import arrange,deck,flow,theme

X,Y=96,60

def candidates(model,plan):
    pages=[p for p in plan['pages'] if not p.get('items') and not p.get('map')
           and p.get('adaptive',plan.get('adaptive',True)) and not p.get('slots_only',plan.get('slots_only'))]
    if not pages:return []
    def eligible(l):
        return any(('layout' in p or not l.get('vertical')) and all(
            k not in p or p[k]==l[a] for k,a in (('master','master'),('layout','index'))) for p in pages)
    W,H=model['size']
    picks=[l for l in model['layouts'] if eligible(l) and any('TITLE' in s.get('placeholder','')
           and arrange.live(s) for s in l['slots'])]
    def unclear(l):
        t=l['profile']
        return (l.get('repeated_indices') or t['complex'] or
                any(not p['rgb'] and p['box'][2]*p['box'][3]>.35*W*H for p in t['plates']))
    if not plan.get('template_preview',True):return []
    if plan.get('template_preview') is not True and not any(unclear(l) for l in picks):return []
    return picks[:24]

def render(template,layouts):
    import proof,reading
    with proof.scratch() as tmp:
        path=Path(tmp)
        pres=deck.fresh(template)
        for v in layouts:
            l=pres.slide_masters[v['master']].slide_layouts[v['index']]
            slide=pres.slides.add_slide(l)
            for s in list(slide.placeholders):
                deck.ensure(not s.has_text_frame or not s.text.strip(),'layout preview needs empty clones')
                s._element.getparent().remove(s._element)
        pres.save(path/'presentation.pptx')
        proof.render(path)
        return [reading.raster(path/'presentation.pdf',i+1,648) for i in range(len(layouts))]

def hexrgb(rgb):return '%02X%02X%02X'%rgb

@lru_cache(maxsize=16384)
def light(pixel):return theme.lum(hexrgb(pixel))

def matrix(im,protect,size):
    # Only small cells of a consistent tone. Edges and gutters are not free space.
    W,H=size
    grid=im.convert('RGB').resize((X,Y),Image.Resampling.BOX)
    values=list(grid.get_flattened_data() if hasattr(grid,'get_flattened_data') else grid.getdata())
    valid=[1]*len(values)
    for p in protect:
        a,b,c,d=p['box']
        left=max(0,floor((a-.065)*X/W));right=min(X,ceil((a+c+.065)*X/W))
        if right<=left:continue
        for j in range(max(0,floor((b-.065)*Y/H)),min(Y,ceil((b+d+.065)*Y/H))):
            valid[j*X+left:j*X+right]=[0]*(right-left)
    # Thin rules may average away on a coarse grid. Detect them before reducing the vertical resolution.
    raster=im.convert('L').resize((224,im.height),Image.Resampling.BOX)
    row=raster.width
    samples=raster.tobytes()
    delta=max(2,round(.007*raster.height))
    rules=[]
    for y in range(delta,raster.height-delta):
        accents=[min(abs(samples[j]-samples[j-delta*row]),abs(samples[j]-samples[j+delta*row]))
                 for j in range(y*row,(y+1)*row) if abs(samples[j]-samples[j-delta*row])>34 and abs(samples[j]-samples[j+delta*row])>34]
        if len(accents)>=.25*row:
            fine=len(accents)>.8*row and sum(accents)/len(accents)<53
            rules.append((y,fine))
    # Regular faint raster seams or background ruling can cover a whole gradient.
    # Only repeated, dispersed and subdued full-width lines qualify. Preserve all stronger borders.
    fine_rows={floor(y*Y/raster.height) for y,fine in rules if fine}
    texture=len(fine_rows)>=7 and max(fine_rows)-min(fine_rows)>.42*Y
    for y,fine in rules:
        if fine and texture:continue
        offset=floor(y*Y/raster.height)*X
        valid[offset:offset+X]=[0]*X
    common=Counter(p for i,p in enumerate(values) if valid[i]).most_common(3)
    fields=[(1.,lambda c,v:v>.86),(1.,lambda c,v:v<.04)]
    for rgb,n in common:
        if n<X*Y*.065 or light(rgb)>.86 or light(rgb)<.04:continue
        fields.append((1.,lambda c,v,r=rgb:max(abs(t-s) for t,s in zip(c,r))<23))
    fields.extend([(.96,lambda c,v:v>=.205 and max(c)-min(c)>110),
                   (.91,lambda c,v:v>=.66),(.86,lambda c,v:v>=.335),(.9,lambda c,v:.32<=v<.70),
                   (.85,lambda c,v:.19<=v<.46),(.91,lambda c,v:v<=.16),
                   (.64,lambda c,v:v>=.186),(.66,lambda c,v:v<=.18)])
    levels=[light(c) for c in values]
    tables=[]
    for weight,pick in fields:
        mask=[bool(ok and pick(c,v)) for ok,c,v in zip(valid,values,levels)]
        if sum(mask)>=X*Y*.041:tables.append((weight,mask))
    return values,levels,tables

def strips(mask,start,end,left,right):
    """Enumerate maximal free rectangles ending at each row, O(rows*cols)."""
    hist=[0]*(X+1)
    for j in range(start,end):
        run=[];off=j*X
        for i in range(left,right+1):
            h=hist[i]+1 if i<right and mask[off+i] else 0
            hist[i]=h
            x=i
            while run and run[-1][1]>h:
                x,v=run.pop()
                if i-x>=.46*X:yield x,j+1-v,i,j+1
            if h and (not run or run[-1][1]<h):run.append((x,h))

def measured(l,im,size):
    W,H=size
    s=next(s for s in l['slots'] if 'TITLE' in s.get('placeholder','') and arrange.live(s))
    x,y,w,h=s['box']
    if y>.38*H or y+h<0:return
    values,levels,tables=matrix(im,l['protected']+l.get('field_zone',[]),size)
    def box(rect):
        a,b,c,d=rect
        return arrange.rounded([a*W/X,b*H/Y,(c-a)*W/X,(d-b)*H/Y])
    def rgb(rect):
        a,b,c,d=rect
        loc=[j*X+i for j in range(b,d) for i in range(a,c)]
        ix=sorted(loc,key=levels.__getitem__)
        # Choose the least favourable 1% end, not the brightest pixel.
        mid=levels[ix[len(ix)//2]]
        pick=ix[int((len(ix)-1)*(.01 if mid>=.179 else .99))]
        return hexrgb(values[pick]),round(levels[ix[-1]]-levels[ix[0]],3)
    center=max(.06,min(.213,(y+.5*h)/H))*Y
    candidates={}
    band=min(.84,max(.60,h))
    for quality,mask in tables:
        for a,b,c,d in strips(mask,1,round(.31*Y),4,X-4):
            if c-a<X*.49 or d-b<.48*Y/H:continue
            high=min(d-b,round(band*Y/H))
            top=max(b,min(d-high,round(center-high/2)))
            if top>.211*Y:continue
            # Keep the horizontal alignment of existing wide titles where possible.
            if .68*W<=w<=W and x>=0 and x+w<=W+.01:
                left,right=max(a,round(x/W*X)),min(c,round((x+w)/W*X))
                if right-left>.74*X and c-a-(right-left)<=6:a,c=left,right
            key=(a,top,c,top+high)
            merit=(9*(c-a)/X+min(1.0,high*H/Y/.64)*3-abs(top+.5*high-center)*.24-
                   max(0,top-.085*Y)*.32-abs((a+c-X)/X)*1.3+quality*12-max(0,.18*Y/H-top)*.85)
            if merit>candidates.get(key,-1):candidates[key]=merit
    for key in candidates:
        a,b,c,d=key
        tone=sorted(values[j*X+i] for j in range(b,d) for i in range(a,c))
        channels=[sorted(col) for col in zip(*tone)]
        chroma=max(col[int(.99*len(tone))]-col[int(.01*len(tone))] for col in channels)
        candidates[key]-=min(6,max(0,chroma-38)/26)
        # A thin high-contrast frame can disappear in a downsample, notably in a native export.
        stripe=light_range(im,[a*im.width/X,b*im.height/Y,(c-a)*im.width/X,(d-b)*im.height/Y])
        if stripe and theme.lum(stripe[0])<.16 and theme.lum(stripe[-1])>.28:
            candidates[key]-=24
    ribbon=None
    # A compact centred title with darker or lighter edges on both sides may be a dedicated ribbon.
    # Reuse only if the empty artwork and the native title slot independently mark the same region.
    if .48*W<=w<.66*W and abs(x+w/2-W/2)<.035*W and .65<=h<=1.28 and y>=0:
        from statistics import median
        a,b,c,d=floor(x*X/W),ceil(y*Y/H),ceil((x+w)*X/W),floor((y+h)*Y/H)
        if 5<=a<c<=X-5 and 0<=b<d<.27*Y and (d-b)*H/Y>=.49:
            inside=range(a+1,c-1)
            region=[levels[t*X+i] for t in range(b,d) for i in inside]
            mid=median(region)
            sides=[median(levels[t*X+i] for t in range(b,d) for i in cols) for cols in
                   (range(a-5,a-2),range(c+2,c+5))]
            if (min(sides)-mid>.043 or mid-max(sides)>.043) and max(region)-min(region)<.105:
                if any(all(mask[t*X+i] for t in range(b,d) for i in range(a,c)) for _,mask in tables):
                    ribbon=(a,b,c,d)
                    candidates[ribbon]=max(candidates.values(),default=20)+9
    if not candidates:return
    body={}
    for quality,mask in tables:
        for a,b,c,d in strips(mask,1,Y-2,4,X-4):
            if c-a<X*.51 or d-b<Y*.385:continue
            if d<.61*Y or b>.4*Y:continue
            rect=a,b,c,d
            body[rect]=max(body.get(rect,0),quality)
    best=None
    for r,score in sorted(candidates.items(),key=lambda item:-item[1])[:16]:
        for (a,b,c,d),q in body.items():
            b=max(b,r[3]+max(1,round(.115*Y/H)))
            if r==ribbon:b=max(b,ceil((y+h+.28)*Y/H))
            if d-b<.40*Y:continue
            merit=(score+q*18+26*(c-a)*(d-b)/(X*Y)+4*(c-a)/X
                   -abs((a+c-X)/X)*1.3-abs(a-r[0])*.05)
            if best is None or merit>best[0]:best=merit,r,(a,b,c,d)
    if not best:return
    merit,head,area=best
    bg,span=rgb(area)
    fg,spread=rgb(head)
    # Inset the reading area slightly from the edges of a hard frame.
    a,b,c,d=area
    if span>.36 and (a<6 or c>X-6):
        area=(max(a,7),b,min(c,X-7),min(d,Y-3))
        bg,span=rgb(area)
    preference=merit-5*span-2.5*spread
    if w<.48*W and head[2]-head[0]>.8*X:preference-=5.0
    # Penalise medium-value panels when the same master also offers clear high-contrast body pages.
    value=max(theme.ratio(bg,'000000'),theme.ratio(bg,'FFFFFF'))
    preference-=min(13,4.4*max(0,7.9-value))
    if head[2]-head[0]<.72*(area[2]-area[0]):preference-=4
    if head[0]>.31*X and head[0]-area[0]>.22*X:preference-=3
    return dict(title=box(head),body=box(area),title_bg=fg,body_bg=bg,span=[spread,span],
                rating=round(preference,3))

def enrich(model,template,plan):
    layouts=candidates(model,plan)
    if not layouts:return
    pictures=render(template,layouts)
    for l,im in zip(layouts,pictures):
        l['surveyed']=True
        l['blank']=im
        result=measured(l,im,model['size'])
        if not result:continue
        l['preview']=result
        prof=dict(l['profile'],base=result['body_bg'],complex=False,
                  plates=[dict(box=result['title'],rgb=result['title_bg'])])
        use_swatch(prof,im)
        l['measured_profile']=prof

def use_swatch(prof,im):
    # Choose the recurring master colour when Office's generic accent has no visible counterpart.
    if prof.get('band'):return
    small=im.resize((96,60),Image.Resampling.BOX)
    paints=small.quantize(colors=12).convert('RGB').getcolors()
    if not paints:return
    base=prof['base']
    toward='000000' if theme.lum(base)>.179 else 'FFFFFF'
    for n,c in sorted(paints,reverse=True):
        if n<40 or max(c)-min(c)<28:continue
        for amount in (0,.1,.22,.34,.46,.58,.7):
            ink=theme.blend(hexrgb(c),toward,amount)
            if theme.ratio(ink,base)>=5.7:
                prof['band']=ink
                return
    prof['band']=toward

def use(page,l):
    if not l.get('preview'):return l
    return dict(l,profile=l['measured_profile'],view=dict(l['preview']))


def light_range(im,rect):
    """Luminance references under real text frames. Tight quantiles tolerate raster seams."""
    if min(rect[2:])<=0:return
    x,y,w,h=rect
    a,b,c,d=round(x),round(y),round(x+w),round(y+h)
    if c-a<2 or d-b<2 or min(a,b)<0 or c>im.width or d>im.height:return
    patch=im.crop((a,b,c,d))
    patch.thumbnail((220,74),Image.Resampling.NEAREST)
    values=patch.get_flattened_data() if hasattr(patch,'get_flattened_data') else patch.getdata()
    ordered=sorted(values,key=light)
    return [hexrgb(ordered[round((len(ordered)-1)*q)]) for q in (.005,.5,.995)]

def record(l,page,size):
    im=l.get('blank')
    if im is None:return
    sx,sy=im.width/size[0],im.height/size[1]
    for item in (page['items'] if 'items' in page else page['map'].values()):
        if item.get('kind','text') not in ('slide_number','text') or not item.get('style_role'):continue
        rect=(item.get('badge') or {}).get('box') or item.get('box')
        if not rect:continue
        x,y,w,h=rect
        if item.get('badge'):
            # Skip the corners of a circular badge and use its central lettering area.
            rect=[x+w*.16,y+h*.16,w*.68,h*.68]
            x,y,w,h=rect
        sample=light_range(im,[x*sx,y*sy,w*sx,h*sy])
        if sample:item['blank_sample']=dict(box=rect[:],tones=sample)

def match_ink(im,frame,scale,ref,colors):
    """Require agreement with visible paint before using an empty-layout estimate.
    No assumption that glyphs are always darker than the background.
    """
    if not im or not colors or not ref or not ref.get('tones'):return
    if any(abs(v-r*72)>.22 for v,r in zip(frame,ref['box'])):return
    current=light_range(im,[v*scale for v in frame])
    if not current:return
    paper=ref['tones']
    lo,mid,hi=map(theme.lum,paper)
    ink=list(map(theme.lum,colors))
    if min(ink)>hi:
        visible=theme.lum(current[0])
        if abs(visible-lo)>.075:return
        return paper[2]
    if max(ink)<lo:
        visible=theme.lum(current[-1])
        if abs(visible-hi)>.075:return
        return paper[0]
