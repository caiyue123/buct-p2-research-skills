"""Read-only OPC and native geometry checks. No external targets are opened."""
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from urllib.parse import unquote
import posixpath
import hashlib
import math
import re
from functools import lru_cache

def poppler():
    """Use one coordinate system for both the page view and the actual source clip."""
    import shutil
    return bool(shutil.which('pdftoppm') and shutil.which('pdftotext'))

def pdf_package():
    try:
        import pymupdf as reader
    except ImportError as error:
        raise ValueError('原页读图需要 Poppler 的 pdftoppm、pdftotext，或可导入的 PyMuPDF。请核实环境，无法读图时说明限制。') from error
    return reader

def _shown(doc,n):
    if doc.needs_pass:raise ValueError('Request an authorized readable PDF, protected source cannot be inspected.')
    if not 1<=n<=len(doc):raise ValueError('physical PDF page out of range')
    p=doc[n-1]
    if (abs(p.mediabox.width-p.cropbox.width)>.01 or abs(p.mediabox.height-p.cropbox.height)>.01):
        raise ValueError('Different PDF media and crop areas. Use Poppler for a verified full-page frame.')
    return p

def local_boxes(path,n=None):
    """Expose a PyMuPDF word map in the same units as the rendered page, without saving the PDF."""
    reader=pdf_package()
    root=ET.Element('document',reader='PyMuPDF')
    def bounds(node,box):
        for k,v in zip(('xMin','yMin','xMax','yMax'),box):node.set(k,str(v))
    with reader.open(str(path)) as doc:
        for j in (range(1,len(doc)+1) if n is None else [int(n)]):
            p=_shown(doc,j)
            area=p.rect
            pg=ET.SubElement(root,'page',width=str(area.width),height=str(area.height))
            block={};line={};boxes={}
            words=p.get_text('words')
            if len(words)>30000:raise ValueError('Dense PDF text. Inspect the page separately.')
            for x,y,u,v,s,b,l,_ in words:
                if not s.strip():continue
                rect=reader.Rect(x,y,u,v)*p.rotation_matrix
                if rect.is_empty or not all(math.isfinite(a) for a in rect):continue
                if b not in block:block[b]=ET.SubElement(pg,'block')
                if (b,l)not in line:line[b,l]=ET.SubElement(block[b],'line')
                word=ET.SubElement(line[b,l],'word')
                word.text=s
                bounds(word,rect)
                for parent in (line[b,l],block[b]):
                    if parent not in boxes:boxes[parent]=reader.Rect(rect)
                    else:boxes[parent]|=rect
            for node,box in boxes.items():bounds(node,box)
    return root

def local_pixels(path,n,scale=None,long_side=1200,clip=None):
    """Rasterize an actual PDF with the installed library. Clip coordinates are PDF points."""
    reader=pdf_package()
    from PIL import Image
    with reader.open(str(path)) as doc:
        p=_shown(doc,int(n))
        box=p.rect
        if scale is None:scale=long_side/max(box.width,box.height)
        if clip is not None:
            x,y,w,h=clip
            if min(x,y)<0 or min(w,h)<=0 or x+w>box.width+.001 or y+h>box.height+.001:
                raise ValueError('clip outside paper')
            box=reader.Rect(x,y,x+w,y+h)
        if not 0<scale<=48 or math.ceil(box.width*scale)*math.ceil(box.height*scale)>36000000:
            raise ValueError('large PDF area: select a smaller panel')
        pix=p.get_pixmap(matrix=reader.Matrix(scale,scale),clip=box,alpha=False,colorspace=reader.csRGB)
        return Image.frombytes('RGB',(pix.width,pix.height),pix.samples)

def local_pages(path,extent):
    lib=pdf_package()
    with lib.open(str(path)) as doc:total=len(doc)
    for i in range(1,total+1):
        yield local_pixels(path,i,long_side=extent)

@lru_cache(maxsize=3)
def _orientations(path,size,stamp):
    """Poppler can rotate words but leave its XHTML page frame unrotated."""
    try:
        from pypdf import PdfReader
        with open(path,'rb') as f:
            return tuple((p.rotation%180==90,float(p.mediabox.width),float(p.mediabox.height))
                         for p in PdfReader(f,strict=False).pages)
    except Exception:
        return ()

def bbox_xml(raw,source=None,first=1):
    """Only for Poppler's XHTML. Flag obsolete font control glyphs without altering page geometry."""
    s=raw.decode('utf-8','replace')
    s,n=re.subn(r'[\x00-\x08\x0B\x0C\x0E-\x1F\uFFFE\uFFFF]', '\ufffd',s)
    if n:print('Review',n,'invalid control glyph(s) in bbox text on the original page. The image is unchanged.')
    tree=ET.fromstring(s)
    if source is not None:
        from pathlib import Path
        path=Path(source).resolve()
        st=path.stat()
        measures=_orientations(str(path),st.st_size,st.st_mtime_ns)
        for i,node in enumerate(tree.findall('.//{*}page'),int(first)-1):
            if not 0<=i<len(measures):continue
            sideways,w,h=measures[i]
            a,b=node.get('width'),node.get('height')
            if sideways and abs(float(a)-w)<.05 and abs(float(b)-h)<.05:
                node.set('width',b)
                node.set('height',a)
    return tree


def package(path):
    ids={}
    external=[]
    links=[]
    crops=[]
    errors=[]
    ns="{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    with ZipFile(path) as z:
        names=set(z.namelist())
        if len(names)!=len(z.namelist()) or z.testzip():raise ValueError("broken or duplicate OPC member")
        for f in sorted(names):
            if not f.endswith(".rels"):continue
            owner="" if f=="_rels/.rels" else posixpath.join(posixpath.dirname(posixpath.dirname(f)),posixpath.basename(f)[:-5])
            if owner and owner not in names:errors.append([owner,"missing relationship owner"])
            ids[owner]=set()
            for rel in ET.fromstring(z.read(f)):
                key=rel.attrib["Id"]
                if key in ids[owner]:errors.append([owner,key,"duplicate relationship"])
                ids[owner].add(key)
                kind=rel.attrib["Type"].split("/")[-1]
                if rel.get("TargetMode")=="External":
                    external.append([owner,key,kind])
                    continue
                raw=rel.attrib["Target"].split("#")[0]
                ref=posixpath.normpath(posixpath.join(posixpath.dirname(owner),raw)).lstrip("/") if raw else owner
                if ref not in names and unquote(ref) not in names:errors.append([owner,key,ref,"missing part"])
                links.append([owner,key,kind,ref])
        for f in sorted(names):
            if not f.startswith("ppt/") or not f.endswith(".xml"):continue
            root=ET.fromstring(z.read(f))
            for node in root.iter():
                for name,rid in node.attrib.items():
                    if name.startswith(ns) and rid and rid not in ids.get(f,()):
                        errors.append([f,rid,"unbound id"])
                if node.tag.endswith("}pic"):
                    src=node.find(".//{*}srcRect")
                    if src is None:continue
                    def fraction(k):
                        value=src.get(k,"0")
                        return float(value[:-1])/100 if value.endswith("%") else float(value)/100000
                    crop=[fraction(k) for k in "ltrb"]
                    if any(crop):
                        desc=node.find(".//{*}cNvPr")
                        crops.append(dict(part=f,id=desc.get("id") if desc is not None else None,
                                          ltrb=crop,review=max(map(abs,crop))>=.2 or crop[0]+crop[2]>=.25 or crop[1]+crop[3]>=.25))
        if errors:raise ValueError("invalid package relationships "+str(errors[:6]))
    return dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),links=links,external=external,crops=crops)

def protected(slide,width,height):
    layout=slide.slide_layout
    levels=[("layout",layout)]
    if all(e._element.get("showMasterSp","1") not in ("0","false") for e in [layout,slide]):
        levels.append(("master",layout.slide_master))
    out=[]
    for name,level in levels:
        for obj in level.shapes:
            props=obj._element.find(".//{*}cNvPr")
            if props is not None and props.get("hidden") in ("1","true"):continue
            if obj.is_placeholder:continue
            dims=[obj.left,obj.top,obj.width,obj.height]
            if None in dims or min(dims[2:])<=0 or obj.width*obj.height>.35*width*height:continue
            if obj.has_text_frame and obj.text.strip() or obj._element.tag.endswith(("}pic","}grpSp","}graphicFrame")):
                out.append(dict(name=obj.name,origin=name,box=[round(v/914400,5) for v in dims]))
    return out

def fit_region(rect,zones):
    """Trim a chart/table inside its slot. Fail rather than making it unreadably small."""
    x,y,w,h=[a/914400 for a in rect]
    options=[(x,y,x+w,y+h)]
    for zone in zones:
        a,b,c,d=zone["box"]
        if not all(math.isfinite(t) for t in (a,b,c,d)) or min(c,d)<=0:raise ValueError("invalid master zone")
        work=set()
        for l,t,r,u in options:
            if r<=a or u<=b or l>=a+c or t>=b+d:
                work.add((l,t,r,u))
                continue
            for nxt in ((l,t,a-.10,u),(a+c+.10,t,r,u),(l,t,r,b-.10),(l,b+d+.10,r,u)):
                left,top,right,bottom=nxt
                if right-left>=max(2,w*.52) and bottom-top>=max(1.15,h*.52):
                    work.add(nxt)
        if not work:raise ValueError("no clear legible region, select another layout")
        options=sorted(work,key=lambda q:(-(q[2]-q[0])*(q[3]-q[1]),q))[:128]
    l,t,r,u=options[0]
    return [round(v*914400) for v in (l,t,r-l,u-t)]

def figure(item,base):
    """Render the cited PDF region itself. Refuse to lose specified text such as units and legends."""
    import subprocess
    import tempfile
    from pathlib import Path
    src=base/item["file"]
    p=str(item["page"])
    if int(p)<1 or not item["figure_id"].strip() or not item["condition"].strip():raise ValueError("missing figure metadata")
    x,y,w,h=item["clip_pt"]
    if min(x,y)<0 or min(w,h)<=0 or not all(math.isfinite(v) for v in [x,y,w,h]):raise ValueError("invalid PDF clip")
    args=["-f",p,"-l",p]
    def invoke(args):
        return subprocess.run(args,check=True,timeout=40,capture_output=True).stdout
    primary=poppler()
    tree=bbox_xml(invoke(["pdftotext",*args,"-bbox",str(src),"-"]),src,p) if primary else local_boxes(src,p)
    page=tree.find(".//{*}page")
    if page is None or x+w>float(page.get("width")) or y+h>float(page.get("height")):raise ValueError("clip outside paper")
    words=[]
    for word in page.findall(".//{*}word"):
        a,b,c,d=[float(word.attrib[k]) for k in ("xMin","yMin","xMax","yMax")]
        if x<=a and y<=b and c<=x+w and d<=y+h:words.append(word.text or "")
    required=item["retain"]
    if not isinstance(required,list) or (not required and not item.get('visual_labels','').strip()):
        raise ValueError("specify required labels, axes or scales")
    if not required:
        print("Visual verification required for this panel",item["figure_id"],item['visual_labels'])
    found=" ".join(words).split()
    for key in required:
        tokens=key.split()
        if not tokens or not any(found[i:i+len(tokens)]==tokens for i in range(len(found))):
            possible=[t for t in found if any(token in t for token in tokens)][:8]
            raise ValueError(f"missing or clipped figure label {key!r} on page {p}. Inspect the crop and TSV tokens {possible}")
    # For an enlarged single row keep fine ticks and the zero line. Limit the higher
    # resolution to small strips and keep the precise physical clip unchanged.
    scale=5 if h<=22 and w<=360 and w>=5*h else 3
    if not primary:
        from io import BytesIO
        data=BytesIO()
        local_pixels(src,p,scale=scale,clip=(x,y,w,h)).save(data,format='PNG')
        return data.getvalue()
    crop=["-x",str(math.floor(x*scale)),"-y",str(math.floor(y*scale)),"-W",str(math.ceil((x+w)*scale)-math.floor(x*scale)),"-H",str(math.ceil((y+h)*scale)-math.floor(y*scale))]
    with tempfile.TemporaryDirectory() as td:
        stem=Path(td)/"extract"
        invoke(["pdftoppm",*args,"-singlefile","-r",str(72*scale),*crop,"-png",str(src),str(stem)])
        return stem.with_suffix(".png").read_bytes()
