"""Optional readback of rendered vertical error bars. Limited to straight PDF paths on a linear axis."""
from math import isfinite

def lines(page):
    """Extract vertical strokes only. Unsupported forms go to manual review, never a false certificate."""
    if page.get('/Rotate',0) or float(page.mediabox.left) or float(page.mediabox.bottom):
        return []
    segments=[]
    current=[]
    last=None
    for xy,operator in page.get_contents().operations:
        if operator==b'cm':return []
        if operator==b'm':last=tuple(map(float,xy))
        elif operator==b'l':
            end=tuple(map(float,xy))
            if last and abs(end[0]-last[0])<.22 and abs(end[1]-last[1])>.35:
                current.append((end[0],last[1],end[1]))
            last=end
        elif operator in (b'c',b'v',b'y',b'h',b're'):last=None
        elif operator in (b'S',b's',b'B',b'B*',b'b',b'b*',b'f',b'f*',b'F',b'n'):
            if operator in (b'S',b's',b'B',b'B*',b'b',b'b*'):segments.extend(current)
            last=None
            current=[]
    return segments

def match(segments,frame,axis,values,errors,tolerance=1.2):
    """Require the actual axis, points and both error endpoints in order, within the chart."""
    if not axis or len(axis)<2 or any(t is None for t in axis[:2]) or not all(errors):return None
    lo,hi=axis[:2]
    if hi<=lo or not all(isfinite(x) for x in [lo,hi,*values,*errors]):return None
    x0,y0,x1,y1=frame
    paths={}
    for x,a,b in sorted(segments):
        if x0-1<=x<=x1+1 and y0-1<=min(a,b)<=max(a,b)<=y1+1:
            key=round(x,1)
            paths.setdefault(key,set()).update([a,b])
    # Generated charts have an explicit vertical scale, not a floating/hidden axis.
    for x,ticks in paths.items():
        # A short category tick may continue the axis. Only use the long, continuous shaft.
        axes=[sorted((a,b)) for u,a,b in segments if round(u,1)==x and a in ticks and b in ticks and abs(b-a)>=(y1-y0)*.45]
        if not axes:continue
        low,high=max(axes,key=lambda z:z[1]-z[0])
        curves=[(u,sorted(pts)) for u,pts in paths.items() if u>x+.6 and len(pts)>=3]
        if len(curves)!=len(values):continue
        factor=(high-low)/(hi-lo)
        points=[]
        for (u,ys),v,e in zip(curves,values,errors):
            targets=[v-e,v,v+e]
            pred=[low+(t-lo)*factor for t in targets]
            seen=[min(ys,key=lambda a:abs(a-p)) for p in pred]
            if len(set(seen))<3:return None
            points.append(dict(x_pt=u,expected=targets,
                readback=[round(lo+(p-low)/factor,3) for p in seen],
                max_deviation_pt=round(max(abs(p-s) for p,s in zip(pred,seen)),4)))
        worst=max(p['max_deviation_pt'] for p in points)
        return dict(status='aligned' if worst<=tolerance else 'inspect',max_deviation_pt=worst,
                    tolerance_pt=tolerance,axis=[lo,hi],points=points)
    return None

def inspect(pdf,index,plan,native,screens):
    if not index:return []
    result=[]
    try:
        from pypdf import PdfReader
        doc=PdfReader(pdf)
    except Exception:doc=None
    for rec in index:
        num,ident=rec["slide"],rec["object"]
        check=None
        if doc:
            try:
                s=next(v for v in native['pages'][num-1]['shapes'] if v['id']==ident)
                page=doc.pages[num-1]
                w,h=float(page.mediabox.width),float(page.mediabox.height)
                x,y,a,b=s["box"]
                sx,sy=native["size"]
                frame=[x*w/sx,h-(y+b)*h/sy,(x+a)*w/sx,h-y*h/sy]
                check=match(lines(page),frame,rec.get('scale'),rec['centres'],rec['magnitudes'])
            except Exception:check=None
        summary=dict(slide=num,object=ident,**(check or dict(status='manual')))
        result.append(summary)
        if summary['status']!='aligned':
            screens[num-1]['review'].append(dict(check='compare_interval_endpoints',object=ident,
                detail='Inspect both whiskers, scale and caps. Automatic vector readback was inconclusive or outside tolerance.'))
    return result
