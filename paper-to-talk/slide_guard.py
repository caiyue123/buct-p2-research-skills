"""Read-only OPC and native geometry checks. No external targets are opened."""
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from urllib.parse import unquote
import posixpath
import hashlib
import math
import re

def bbox_xml(raw):
    """Only for Poppler's XHTML. Flag obsolete font control glyphs without altering page geometry."""
    s=raw.decode('utf-8','replace')
    s,n=re.subn(r'[\x00-\x08\x0B\x0C\x0E-\x1F\uFFFE\uFFFF]', '\ufffd',s)
    if n:print('Review',n,'invalid control glyph(s) in bbox text on the original page. The image is unchanged.')
    return ET.fromstring(s)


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
    tree=bbox_xml(invoke(["pdftotext",*args,"-bbox",str(src),"-"]))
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
    crop=["-x",str(math.floor(x*3)),"-y",str(math.floor(y*3)),"-W",str(math.ceil((x+w)*3)-math.floor(x*3)),"-H",str(math.ceil((y+h)*3)-math.floor(y*3))]
    with tempfile.TemporaryDirectory() as td:
        stem=Path(td)/"extract"
        invoke(["pdftoppm",*args,"-singlefile","-r","216",*crop,"-png",str(src),str(stem)])
        return stem.with_suffix(".png").read_bytes()
