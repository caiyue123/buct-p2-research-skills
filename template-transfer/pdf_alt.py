"""Optional PDF backend for machines without the Poppler command-line tools."""
from contextlib import contextmanager
from collections import OrderedDict
import math

def engine():
    try:
        import pymupdf as fitz
    except ImportError:
        try:import fitz
        except ImportError as exc:raise RuntimeError('need Poppler tools or PyMuPDF for PDF inspection') from exc
        if not hasattr(fitz,'open'):raise RuntimeError('install PyMuPDF or use Poppler')
    return fitz

@contextmanager
def page(path,number,*,crop=False):
    f=engine()
    with f.open(path) as pdf:
        if not 1<=number<=len(pdf):raise ValueError('PDF page number outside document')
        p=pdf[number-1]
        if p.rotation:raise ValueError('rotated PDF requires coordinate review')
        if crop and not same_origin(p):raise ValueError('nonstandard CropBox requires Poppler or explicit review')
        yield f,p

def same_origin(p):
    return all(abs(x-y)<.05 for x,y in zip(p.cropbox,p.mediabox)) and min(p.rect.x0,p.rect.y0)==0

def spans(pdf):
    with engine().open(pdf) as doc:
        for p in doc:
            if p.rotation:raise ValueError('check rotated export')
            rows=[]
            for b in p.get_text('dict',flags=0)['blocks']:
                for line in b.get('lines',[]):
                    for s in line['spans']:
                        t=s['text'].strip()
                        x,y,a,c=map(float,s['bbox'])
                        if t and a>x and c>y:rows.append((t,[x,y,a-x,c-y],float(s['size']),s['font'].split('+')[-1],f"{s['color']:06X}"))
            yield p.rect.width,p.rect.height,rows

def ordered_scripts(trace,text,box):
    """Resolve a mixed-font superscript only if its actual unrotated glyph locations prove the order."""
    from collections import Counter
    left,top,right,bottom=box
    ink=[]
    for span in trace:
        if abs(span['dir'][0]-1)>.001 or abs(span['dir'][1])>.001:continue
        if span.get('type',0) not in (0,1) or span.get('opacity',1)<.99:continue
        for code,gid,(x,y),bounds in span['chars']:
            if not (left-.1<=x<right-.1 and top<y<=bottom+.1) or chr(code).isspace():continue
            if gid<=0 or bounds[0]<left-.6 or bounds[2]>right+.6:return text
            ink.append((x,y,chr(code)))
    if len(ink)!=len(text) or len(ink)<2:return text
    if max(v[1] for v in ink)-min(v[1] for v in ink)>.6:return text
    ink.sort()
    if any(b[0]-a[0]<.3 for a,b in zip(ink,ink[1:])):return text
    result=''.join(r[2] for r in ink)
    if Counter(text)!=Counter(result):return text
    return result

class PageWords(list):
    """Retain a second, physical reading for horizontal cells with mixed fonts."""
    trace=None

def scripted(t):
    return any(c in '⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹₊₋₀₁₂₃₄₅₆₇₈₉' for c in t)

def cell_readback(trace,box,text):
    """Recover words fused across a cell boundary only when every glyph fits one cell."""
    left,top,right,bottom=box
    chars=[]
    for span in trace:
        x0,y0,x1,y1=span['bbox']
        if x1<left or y1<top or x0>right or y0>bottom:continue
        for code,gid,(x,y),bounds in span['chars']:
            if chr(code).isspace():continue
            a,b,c,d=bounds
            if not (left<=(a+c)*.5<right and top<=(b+d)*.5<bottom):continue
            if (abs(span['dir'][0]-1)>.001 or abs(span['dir'][1])>.001 or
                span.get('type',0) not in (0,1) or span.get('opacity',1)<.99 or gid<=0 or
                a<left-1.5 or c>right+1.5 or b<top-4 or d>bottom+4 or c<=a or d<=b):return False
            chars.append((x,y,chr(code)))
    if not chars or max(t[1] for t in chars)-min(t[1] for t in chars)>.6:return False
    chars.sort()
    if any(b[0]-a[0]<.3 for a,b in zip(chars,chars[1:])):return False
    return ''.join(t[2] for t in chars)==''.join(text.split())

def words(pdf,n):
    pages=[]
    with engine().open(pdf) as doc:
        if len(doc)!=n:raise ValueError('PDF page count')
        for p in doc:
            if p.rotation:raise ValueError('check rotated export')
            groups=OrderedDict()
            trace=None
            for x,y,a,b,t,block,line,w in p.get_text('words'):
                if scripted(t) and hasattr(p,'get_texttrace'):
                    if trace is None:trace=p.get_texttrace()
                    if len(t)>1:t=ordered_scripts(trace,t,(x,y,a,b))
                groups.setdefault((block,line),[]).append([t,x,y,a,b])
            # Interleaved script runs can have different PDF line IDs on the same baseline.
            # Keep the words themselves, with their exact bounding boxes and superscripts.
            rows=[]
            for word in sorted((w for g in groups.values() for w in g),key=lambda w:(w[4]+w[2],w[1])):
                cy=(word[4]+word[2])/2;h=word[4]-word[2]
                if not rows or abs(cy-rows[-1][0])>max(1.2,.18*min(h,rows[-1][1])):
                    rows.append((cy,h,[]))
                rows[-1][2].append(word)
            ordered=PageWords(sorted(w,key=lambda t:t[1]) for _,_,w in rows)
            ordered.trace=trace
            pages.append(ordered)
    return pages

def figure_words(path,n,clip):
    x,y,w,h=clip
    with page(path,int(n),crop=True) as (_,p):
        if x+w>p.rect.width or y+h>p.rect.height:raise ValueError('clip outside paper')
        return [(t,a,b,c,d) for a,b,c,d,t,*more in p.get_text('words') if x<=a and y<=b and c<=x+w and d<=y+h]

def script_label(path,n,clip,key):
    """A smaller raised or lowered label can share one extracted word with its symbol."""
    if not any(c.isalpha() for c in key) or len(key)<2 or any(c.isspace() for c in key):return False
    x,y,w,h=clip
    def inside(box):
        a,b,c,d=box
        return x<=a<c<=x+w and y<=b<d<=y+h
    with page(path,int(n),crop=True) as (_,p):
        if not hasattr(p,'get_texttrace'):return False
        # A complete joined word and its full text run must fit. Never accept a
        # substring of a longer label, a decimal fragment, or a detached mark.
        words=[(t,b) for *b,t,block,line,index in p.get_text('words')
               if len(t)>len(key) and t.endswith(key) and inside(b)]
        if not words:return False
        for block in p.get_text('dict',flags=0)['blocks']:
            for line in block.get('lines',[]):
                spans=line['spans']
                if len(spans)<2 or not inside(line['bbox']):continue
                base,script=spans[-2:]
                if script['text']!=key or not base['text'].strip():continue
                if not .40*base['size']<=script['size']<=.88*base['size']:continue
                if not inside(script['bbox']) or not inside(base['bbox']):continue
                a,b=base['origin'];u,v=script['origin']
                dx,dy=line['dir']
                lift=abs((v-b)*dx-(u-a)*dy)/base['size']
                if not .10<=lift<=.80:continue
                total=''.join(s['text'] for s in spans).rstrip()
                if not any(total.endswith(t) and box[0]-.05<=u<=box[2]+.05 and
                           box[1]-.05<=v<=box[3]+.05 for t,box in words):continue
                for r in p.get_texttrace():
                    if r.get('type') not in (0,1) or r.get('opacity',1)<.99:continue
                    glyphs=r.get('chars',[])
                    if len(glyphs)!=len(key) or not glyphs:continue
                    if math.dist(glyphs[0][2],(u,v))>.05 or math.dist(r['dir'],(dx,dy))>.001:continue
                    if all(code==ord(c) and gid>0 and inside(rect) for c,(code,gid,_,rect) in zip(key,glyphs)):
                        return True
    return False

def png(pdf,n,*,width=None,sample=None,rect=None,crop=False):
    with page(pdf,n,crop=crop) as (f,p):
        mult=sample or width/max(p.rect.width,p.rect.height)
        b=p.rect if rect is None else f.Rect(rect[0],rect[1],rect[0]+rect[2],rect[1]+rect[3]) & p.rect
        if b.is_empty or b.width*b.height*mult**2>24000000:raise ValueError('empty or oversized PDF area')
        return p.get_pixmap(matrix=f.Matrix(mult,mult),clip=b,alpha=False).tobytes('png')

