"""Inspect rendered text boxes and estimate figure-label scale. Advisory only."""
from pathlib import Path
from collections import Counter
from PIL import Image
import subprocess,shutil,tempfile
from palette import contrast

def images(pdf):
    try:
        import pypdfium2 as pdfium
    except ImportError:
        if not shutil.which('pdftoppm'):
            from slide_guard import local_pages
            yield from local_pages(pdf,980)
            return
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            subprocess.run(['pdftoppm','-scale-to','980','-png',str(pdf),str(out/'p')],check=True,capture_output=True,timeout=140)
            for f in sorted(out.glob('p-*.png'),key=lambda p:int(p.stem.split('-')[-1])):
                with Image.open(f) as im:yield im.convert('RGB')
        return
    with pdfium.PdfDocument(str(pdf)) as doc:
        for page in doc:
            try:
                bm=page.render(scale=980/max(page.get_width(),page.get_height()))
                try:im=bm.to_pil().convert('RGB')
                finally:bm.close()
            finally:page.close()
            yield im

def sample(image,box,pts,*,cap=None):
    x,y,w,h=box
    sx,sy=image.width*72/pts[0],image.height*72/pts[1]
    rect=tuple(round(v) for v in (x*sx+1,y*sy+1,(x+w)*sx-1,(y+h)*sy-1))
    if rect[2]-rect[0]<12 or rect[3]-rect[1]<6:return dict(status='tiny area')
    if min(rect)<0 or rect[2]>image.width or rect[3]>image.height:return dict(status='outside')
    tile=image.crop(rect).convert('RGB')
    n=tile.width*tile.height
    colors=tile.getcolors(maxcolors=min(cap,n) if cap else n)
    if colors is None:return dict(status='mixed')
    bg_count,bg_value=max(colors)
    def hx(c):return '%02X%02X%02X'%c
    bg=hx(bg_value)
    if bg_count<n*.51:return dict(status='mixed',most_common=bg)
    # A few border pixels, anti-aliased crumbs or a template mark should not count as title ink.
    bins=Counter()
    for count,c in colors:
        if c!=bg_value:bins[hx(c)]+=count
    count=0
    for ratio,fg in sorted(((contrast(k,bg),k) for k in bins),reverse=True):
        count+=bins[fg]
        if count>=max(12,int(n*.002)):
            return dict(status='estimated',ink=fg,background=bg,ratio=round(ratio,3),background_share=round(bg_count/n,3))
    return dict(status='no clear ink',background=bg)

def titles(folder,audit,pages,*,secondary=None):
    results=[]
    for n,im in enumerate(images(folder/'presentation.pdf'),1):
        i=n-1; slide=audit['slides'][i]
        head=next((o for o in slide['shapes'] if (o.get('name','').lower()=='title' or 'TITLE' in (o.get('placeholder') or '')) and o.get('box') and o.get('text','').strip()),None)
        pts=[float(pages[i].get(k)) for k in ('width','height')]
        if not head:results.append(dict(slide=n,status='no title shape'))
        else:
            r=sample(im,head['box'],pts)
            results.append(dict(slide=n,shape=head.get('name'),**r))
        if secondary is not None:
            # Same rendered image as the title. A legible title can hide an unreadable subtitle.
            # Skip empty placeholders, very short codes and cells. Do not guess on complex art.
            for sh in slide['shapes']:
                if sh is head or not sh.get('box') or sh.get('table'):continue
                txt=' '.join((sh.get('text') or '').split())
                if len(txt)<2:continue
                v=sample(im,sh['box'],pts,cap=1536)
                secondary.append(dict(slide=n,shape=sh.get('name') or 'text',shape_id=sh.get('id'),
                                      excerpt=txt[:36],**v))
    if len(results)!=len(pages):raise ValueError('rendered page mismatch')
    return results

def image_scale(obj):
    if obj.get('kind')!='paper_figure' or not obj.get('box') or not obj.get('clip_pt'):return
    w,h=obj['box'][2:];a,b=obj['clip_pt'][2:]
    if min(w,h,a,b)<=0:return
    scale=72*min(w/a,h/b)
    return dict(scale=round(scale,3),illustrative_pt=round(8*scale,1),
                actual_inches=[round(v*scale/72,2) for v in [a,b]])
