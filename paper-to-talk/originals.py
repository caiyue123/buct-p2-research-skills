"""Identify intact PDF bitmaps by digest. Caption proximity is a hint, not a source of truth."""
from collections import defaultdict
from hashlib import sha256
import re

# Figure 1, Extended Data Figure 1 and Supplementary Figure 1 may all occur.
# Keep the series through lookup, caption checks and projected Chinese labels.
SERIES=r"(?:(?:(?<![a-z0-9_])(?:extended[\s-]+data|supplementary|supplemental|suppl\.?|appendix)\s+|(?:扩展数据|扩展|扩充数据|补充材料|补充|附录|附)\s*))?"
def series(s):
    prefix=re.match(SERIES,s.strip(),re.I)[0].strip().casefold()
    if prefix.startswith(('extended','扩展','扩充')):return '扩展数据'
    if prefix.startswith(('appendix','附录')):return '附录'
    if prefix:return '补充'
    return ''
def figure_label(tag):
    prefix,n=tag.rsplit("图",1)
    return {'':'','扩展数据':'Extended Data ','补充':'Supplementary ','附录':'Appendix '}[prefix]+'Fig. '+n

NUMBER=r"([sS]?\d+(?:\.\d+)*(?:\([a-zA-Z]\)|[a-zA-Z])?)(?![a-zA-Z0-9]|\.\d)"
FIG=re.compile(SERIES+r"(?:\bfig(?:ure)?\.?|图)\s*"+NUMBER,re.I)
def ids(t):
    out=set()
    for m in FIG.finditer(t):
        prefix=series(m[0])
        out.add(prefix+m[1].casefold())
        pos=m.end()
        while True:
            entry=re.match(r"\s*、\s*"+NUMBER,t[pos:])
            if not entry:break
            out.add(prefix+entry[1].casefold())
            pos+=entry.end()
    return out

def caption_ids(t):
    # A dotted caption may start with the identifier alone. Only a complete
    # leading heading is eligible, never an arbitrary number in prose.
    found=ids(t)
    heading=re.match(r"^\s*([sS]?\d+(?:\.\d+)+)(?:[.:：]|\s)+(?=[A-Za-z\u3400-\u9fff])",t)
    if heading:found.add(heading[1].casefold())
    return found

def image_index(file,n,cache):
    key=(file,n)
    if key in cache:return cache[key]
    if file not in cache:
        from pypdf import PdfReader
        cache[file]=PdfReader(file)
    pg=cache[file].pages[n-1]
    lines=defaultdict(list)
    positions=defaultdict(list)
    def text(s,cm,tm,*rest):
        if cm[:4]==[1,0,0,1] and s.strip():
            lines[round(cm[5]+tm[5],1)].append((cm[4]+tm[4],s.strip()))
    def draw(op,args,cm,tm):
        if op==b"Do" and not cm[1] and not cm[2] and cm[0]>0 and cm[3]>0:
            positions[str(args[0]).lstrip("/")].append(cm)
    raw=pg.extract_text(visitor_text=text,visitor_operand_before=draw)
    # IDs must start a full line, not an inline cross-reference. Some fonts split e.g. 13 into 1 and 3.
    anchors=set()
    for line in raw.splitlines():
        hit=FIG.match(line.strip())
        if hit:anchors.add(series(hit[0])+hit[1].casefold())
    captions=[]
    for y,chunks in lines.items():
        chunks.sort()
        words=" ".join(s for _,s in chunks)
        words=re.sub(r"^((?:fig(?:ure)?\.?|图)\s*[sS]?\d+)\s+(\d+)(?=\s|$)",r"\1\2",words,flags=re.I)
        hit=FIG.match(words)
        if hit and series(hit[0])+hit[1].casefold() in anchors:
            captions.append((chunks[0][0],y,series(hit[0])+hit[1].casefold()))
    index=[]
    for im in pg.images:
        name=im.name
        nearby=set()
        frames=positions[name.rsplit(".",1)[0]]
        if len(frames)==1 and not pg.rotation:
            w,_,_,h,x,y=frames[0]
            nearby={num for tx,ty,num in captions if 0<y-ty<=38 and x-35<=tx<=x+w+35}
        index.append((name,sha256(im.data).hexdigest(),sorted(nearby)))
    cache[key]=index
    return index

def check_pictures(page,slide,base,cache,log):
    items=[a for a in page.get('items',[]) if a['kind'] in ('paper_figure','image')]
    images=[s for s in slide["shapes"] if "image" in s]
    if not any(a['kind']=='image' for a in items):return
    if len(items)!=len(images):
        log("images","image_count","review",expected=len(items),found=len(images))
        return
    visible=ids(" ".join(s.get("text","") for s in slide["shapes"]))
    for a,s in zip(items,images):
        if a["kind"]!="image":continue
        origin=a.get("origin") or {}
        sources=defaultdict(set)
        for ref in page["sources"]:
            key=ref["file"],ref["page"]
            if ref["file"].lower().endswith(".pdf"):
                sources[key].update(caption_ids(ref["quote"]))
        if not sources and not origin:continue
        identified={k:v for k,v in sources.items() if v}
        if identified and not origin:sources=identified
        obj=s["id"]
        if origin:
            key=origin.get("file"),origin.get("page")
            if key not in sources:
                log(obj,"image_origin","conflict",reason="image source page not cited",origin=origin)
                continue
            sources={key:sources[key]}
        hits=[]
        errors=[]
        if base is not None:
            for (f,n),cited in sources.items():
                try:index=image_index(base/f,n,cache)
                except Exception as exc:
                    errors.append([f,n,type(exc).__name__])
                    continue
                for ordinal,(im,h,near) in enumerate(index):
                    if h==s["image"]:
                        hits.append(dict(file=f,page=n,resource=im,image_index=ordinal,near=near,cited=sorted(cited)))
        details=dict(sha256=s["image"],hits=hits,visible=sorted(visible),errors=errors)
        if origin.get("resource"):
            hits=[r for r in hits if r["resource"]==origin["resource"]]
        if "image_index" in origin:
            expected_index=origin["image_index"]
            if type(expected_index)!=int or expected_index<0:
                log(obj,"image_index","review",reason="invalid zero-based index",**details)
                continue
            selected=[r for r in hits if r["image_index"]==expected_index]
            if hits and not selected:
                log(obj,"image_index","conflict",expected_index=expected_index,**details)
                continue
            hits=selected
        if len(hits)!=1:
            forced=base is not None and origin.get("resource") and not hits and not errors
            log(obj,"image_origin","conflict" if forced else "review",**details,
                reason="verify exact embedded image, repeated object, re-encoding or extraction support")
            continue
        ref=hits[0]
        cited=set(ref["cited"])
        declared=ids(origin.get("figure_id",""))
        if declared and (not declared<=cited or not declared<=visible):
            log(obj,"image_reference","conflict",declared=sorted(declared),**details)
            continue
        expected=declared or (visible & cited)
        if len(ref["near"])==1 and expected and not expected.intersection(ref["near"]):
            log(obj,"image_caption","review",expected=sorted(expected),**details,
                reason="different figure immediately below the matching original image; inspect source page")
        elif len(expected)!=1 or len(ref["near"])!=1:
            log(obj,"image_caption_unresolved","review",expected=sorted(expected),**details,
                reason="inspect multi-panel, rotated, ambiguous or absent caption")
        else:
            log(obj,"image_origin","match",**details,basis="identical embedded bytes and caption proximity only")
