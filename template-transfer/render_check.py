"""Cross-check actual PDF geometry, chart labels and content. No inferred benchmark scores."""
from decimal import Decimal,InvalidOperation
import re
import unicodedata


def locators(plan,page):
    """Keep the original path in the plan for verification, optionally publish unambiguous filenames."""
    from pathlib import Path
    if not plan.get('source_names_only'):return page['sources']
    names={}
    for p in plan['pages']:
        for s in p['sources']:
            file=s['file']
            if names.setdefault(Path(file).name.casefold(),file)!=file:
                raise ValueError('ambiguous evidence basenames, set source_names_only to false')
    return [dict(a,file=Path(a['file']).name) for a in page['sources']]

def spatial_text(pdf,n):
    """Independent visual reading order for script switches. Never alter geometry or evidence checks."""
    import subprocess,shutil
    cmd=shutil.which('pdftotext')
    if cmd:
        try:
            pages=subprocess.check_output([cmd,'-layout','-enc','UTF-8',str(pdf),'-'],timeout=25).decode('utf8').split('\f')
            if len(pages)==n+1 and not pages[-1].strip():return pages[:-1]
        except (OSError,subprocess.SubprocessError,UnicodeError):pass
    return ['']*n

def read_pages(path):
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        with fitz.open(path) as doc:
            for p in doc:
                spans=[(s["text"].strip(),*s["origin"],s["size"],s["font"])
                       for b in p.get_text("dict")["blocks"] for l in b.get("lines",[]) for s in l["spans"]]
                yield p.rect.width,p.rect.height,p.get_text(),spans,None
        return
    for p in PdfReader(str(path)).pages:
        rect=p.cropbox
        spans=[]
        paint=[]
        pending=[]
        def paint_op(op,args,cm,tm):
            # Only simple rectangular fills following the mark's text. Clipping and opacity
            # can affect the result, so report intersections for visual inspection.
            if op==b"re" and abs(cm[1])+abs(cm[2])<1e-6:
                x,y,w,h=map(float,args)
                xx=sorted([v*cm[0]+cm[4]-float(rect.left) for v in (x,x+w)])
                yy=sorted([float(rect.top)-(v*cm[3]+cm[5]) for v in (y,y+h)])
                pending.append([xx[0],yy[0],xx[1],yy[1]])
            if op in (b"f",b"f*",b"F",b"B",b"B*",b"b",b"b*"):
                if len(pending)==1:
                    paint.append((len(spans),pending[0]))
                pending.clear()
            if op in (b"n",b"S",b"s",b"m",b"l",b"c",b"W",b"W*"):
                pending.clear()
        def visitor(text,cm,tm,font,size):
            if not text.strip():
                return
            x=tm[4]*cm[0]+tm[5]*cm[2]+cm[4]-float(rect.left)
            y=float(rect.top)-(tm[4]*cm[1]+tm[5]*cm[3]+cm[5])
            spans.append((text.strip(),x,y,size,str((font or {}).get("/BaseFont","")).lstrip("/")))
        if p.rotation:
            p.transfer_rotation_to_content()
            rect=p.cropbox
        text=p.extract_text(visitor_text=visitor,visitor_operand_before=paint_op)
        yield float(rect.width),float(rect.height),text,spans,paint


def value(text):
    txt=text.strip().replace("−","-").replace("％","%")
    if not re.fullmatch(r"[-+]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?(?:[eE][+-]?\d+)?%?",txt):
        return None
    try:
        return Decimal(txt.rstrip("%").replace(",",""))/(100 if txt.endswith("%") else 1)
    except InvalidOperation:
        return None


def chart_labels(shape,spans):
    """Check simple single-series, vertical, labelled columns by category, never by axis ticks."""
    c=shape["chart"]
    if not shape.get("show_values"):
        return [],"no visible values requested"
    if len(c["series"])>1 and shape.get("box"):
        from collections import Counter
        x,y,w,h=[72*v for v in shape["box"]]
        shown=Counter(value(t) for t,a,b,*_ in spans if x-2<=a<x+w+2 and y-2<=b<y+h+2 and value(t) is not None)
        needed=Counter(Decimal(str(v)) for _,vs in c["series"] for v in vs if v is not None)
        missing=[str(v) for v in (needed-shown).elements()]
        return ([["inspect missing numeric labels",missing]] if missing else []),"multi-series presence only; confirm order and legend"
    if ("COLUMN" not in c["type"] or len(c["series"])!=1 or not c.get("categories") or
            not shape.get("box") or len(set(c["categories"]))!=len(c["categories"])):
        return [],"review nonstandard labels manually"
    x,y,w,h=[72*v for v in shape["box"]]
    problems=[]
    # Compare estimated text centers; the start of a long tick label can be far to the left.
    def center(t,a,size):
        from flow import measure
        return a+measure(t)*size*.45
    in_box=[(t,center(t,a,size),b) for t,a,b,size,*_ in spans if x-3<=a<=x+w+3 and y-3<=b<=y+h+3]
    for label,v in zip(c["categories"],c["series"][0][1],strict=True):
        if v is None:
            continue
        markers=[(a,b) for t,a,b in in_box if t==label]
        if len(markers)!=1:
            problems.append(["chart category outside expected frame or ambiguous",label])
            continue
        cx,cy=markers[0]
        tol=max(6,min(28,w/len(c["categories"])*.20))
        near=[t for t,a,b in in_box if b<cy-2 and abs(a-cx)<=tol and value(t) is not None]
        if not any(value(t)==Decimal(str(v)) for t in near):
            problems.append(["check category data label, position or number format",label,v,near[:8]])
    return problems,"category-aligned comparison"


def check(pdf,deck,audit,plan):
    pages=list(read_pages(pdf))
    if len(pages)!=len(deck["pages"]) or len(pages)!=plan["count"]:
        raise ValueError("PDF page count mismatch, check hidden slides and export settings")
    issues=[]
    results=[]
    for i,((w,h,text,spans,paint),slide,record) in enumerate(zip(pages,deck["pages"],audit["changes"]),1):
        if any(abs(v*72-r)>1.0 for v,r in zip(deck["size"],(w,h))):
            issues.append([i,"wrong PDF page size in pt",round(w,2),round(h,2)])
        row=dict(page=i,size_pt=[round(w,2),round(h,2)],charts=[],
                 fonts=sorted(set(s[4] for s in spans if s[4])),protected=record.get("keep_clear",[]))
        def flat(txt):
            return "".join(unicodedata.normalize("NFKC",txt).split()).replace("−","-")
        for s in slide["shapes"]:
            for eq in s.get("math_text",[]):
                if flat(eq) and flat(eq) not in flat(text):
                    issues.append([i,s["id"],"inspect rendered equation",eq])
            if s.get("box") and any(t in s.get("placeholder","") for t in ("TITLE","BODY","OBJECT")) and s.get("text","").strip():
                from flow import bounds
                x,y,bw,bh=[z*72 for z in bounds(s["box"],s.get("rotation",0))]
                inside="".join(t for t,a,b,*_ in spans if x-4<=a<=x+bw+4 and y-4<=b<=y+bh+4)
                if any(flat(line) and flat(line) not in flat(inside) for line in s["text"].splitlines()):
                    issues.append([i,s["id"],"review content outside text frame or line wrap"])
            if "chart" in s:
                alerts,method=chart_labels(s,spans)
                row["charts"].append(dict(id=s["id"],method=method,review=alerts))
                issues.extend([i,s["id"],*a] for a in alerts)
            if "table" in s:
                full="".join(text.split())
                for r,cells in enumerate(s["table"]):
                    for k,entry in enumerate(cells):
                        if entry.strip() and "".join(entry.split()) not in full:
                            issues.append([i,s["id"],"review rendered table cell",r,k,entry])
        for zone in row["protected"]:
            x,y,zw,zh=[72*v for v in zone["box"]]
            # Visible chart labels at a protected mark require investigation even when text extracts.
            hits=[k for k,(t,a,b,*_) in enumerate(spans) if x<=a<x+zw and y<=b<y+zh]
            touched=[spans[k][0] for k in hits]
            row["can_check_simple_overpaint"]=paint is not None
            expected=zone.get("text","")
            if "number_parts" in zone:
                expected=str(i-1+zone["first_number"]).join(zone["number_parts"])
            if expected and hits and paint:
                for n,(l,t,r,b) in paint:
                    area=max(0,min(r,x+zw)-max(l,x))*max(0,min(b,y+zh)-max(t,y))
                    if n>hits[0] and area>zw*zh*.05:
                        issues.append([i,"review later fill over protected text",zone["name"],round(area/(zw*zh),3)])
                        break
            actual=flat("".join(touched))
            if "number_parts" in zone:
                if not re.search(r"(?<!\d)"+re.escape(flat(expected))+r"(?!\d)",actual):
                    issues.append([i,"check dynamic slide number",zone["name"],expected,actual])
            elif expected and flat(expected) not in actual:
                issues.append([i,"check protected text position",zone["name"]])
        results.append(row)
    return [p[2] for p in pages],results,issues
