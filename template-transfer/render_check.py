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

def positioned_words(pdf,n):
    """A second reader for interleaved CJK font runs. Require the *same frame*, not page presence."""
    import subprocess,shutil
    from lxml import etree as ET
    exe=shutil.which('pdftotext')
    if not exe:
        import pdf_alt
        try:return pdf_alt.words(pdf,n)
        except (RuntimeError,OSError,ValueError):return [[] for _ in range(n)]
    try:
        raw=subprocess.check_output([exe,'-bbox-layout','-enc','UTF-8',str(pdf),'-'],stderr=subprocess.PIPE,timeout=35)
        doc=ET.fromstring(raw,ET.XMLParser(no_network=True,resolve_entities=False,recover=True))
        pages=doc.findall('.//{*}page')
        if len(pages)==n:
            return [[[(v.text or '',*[float(v.get(k)) for k in ('xMin','yMin','xMax','yMax')])
                      for v in line.findall('./{*}word')] for line in p.iterfind('.//{*}line')] for p in pages]
    except (OSError,TypeError,ValueError,AttributeError,subprocess.SubprocessError,ET.XMLSyntaxError):pass
    return [[] for _ in range(n)]

def frame_words(lines,box):
    x,y,w,h=(v*72 for v in box)
    selected=[]
    for line in lines:
        words=[v for v in line if x-4<=v[1] and v[3]<=x+w+4 and y-5<=v[2] and v[4]<=y+h+5]
        if not words:continue
        words.sort(key=lambda v:v[1])
        selected.append((min(t[2] for t in words),words[0][1],''.join(t[0] for t in words)))
    return ''.join(t for _,_,t in sorted(selected))

def cell_words(lines,shape,r,c,entry):
    """Read one unmerged cell from its physical grid. Preserve Unicode indices and signs."""
    if (shape is None or not shape.has_table or shape.rotation or
        len(entry.splitlines())!=1 or not entry.strip()):return False
    grid=shape.table
    if not (0<=r<len(grid.rows) and 0<=c<len(grid.columns)):return False
    cell=grid.cell(r,c)
    if cell.is_spanned or cell.is_merge_origin or cell.text!=entry:return False
    x=(shape.left+sum(t.width for t in list(grid.columns)[:c]))/12700
    y=(shape.top+sum(t.height for t in list(grid.rows)[:r]))/12700
    w,h=grid.columns[c].width/12700,grid.rows[r].height/12700
    if getattr(lines,'trace',None):
        import pdf_alt
        if pdf_alt.scripted(entry):
            return pdf_alt.cell_readback(lines.trace,(x,y,x+w,y+h),entry)
    items=sorted((v for line in lines for v in line
                  if x<=(v[1]+v[3])*.5<x+w and y<=(v[2]+v[4])*.5<y+h),key=lambda v:v[1])
    if not items or any(a<x-1.5 or b<y-4 or d>x+w+1.5 or e>y+h+4 or
                         d<=a or e<=b for _,a,b,d,e in items):return False
    centers=[(v[2]+v[4])*.5 for v in items]
    if max(centers)-min(centers)>min(5,h*.25):return False
    if any(a[3]>b[1]+1 for a,b in zip(items,items[1:])):return False
    return ''.join(''.join(v[0].split()) for v in items)==''.join(entry.split())

def read_pages(path,angles=None):
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        with fitz.open(path) as doc:
            for p in doc:
                if angles is not None:
                    import math
                    angles.append([(s["text"].strip(),*s["origin"],round(s["size"],2),
                                    round(math.degrees(math.atan2(-l["dir"][1],l["dir"][0])),1))
                        for b in p.get_text("dict")["blocks"] for l in b.get("lines",[])
                        if abs(l["dir"][1])>.01 or l["dir"][0]<0
                        for s in l["spans"] if s["text"].strip()])
                spans=[(s["text"].strip(),*s["origin"],s["size"],s["font"])
                       for b in p.get_text("dict")["blocks"] for l in b.get("lines",[]) for s in l["spans"]]
                yield p.rect.width,p.rect.height,p.get_text(),spans,None
        return
    for p in PdfReader(str(path)).pages:
        rect=p.cropbox
        spans=[]
        paint=[]
        pending=[]
        angled=[]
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
            if angles is not None:
                from math import atan2,hypot,degrees
                dx,dy=tm[0]*cm[0]+tm[1]*cm[2],tm[0]*cm[1]+tm[1]*cm[3]
                vx,vy=tm[2]*cm[0]+tm[3]*cm[2],tm[2]*cm[1]+tm[3]*cm[3]
                if abs(dy)>.01*hypot(dx,dy) or dx<0:
                    pt=round(abs(float(size))*hypot(vx,vy),2)
                    if pt:angled.append((text.strip(),x,y,pt,round(degrees(atan2(dy,dx)),1)))
        if p.rotation:
            p.transfer_rotation_to_content()
            rect=p.cropbox
        text=p.extract_text(visitor_text=visitor,visitor_operand_before=paint_op)
        if angles is not None:angles.append(angled)
        yield float(rect.width),float(rect.height),text,spans,paint


def value(text):
    txt=text.strip().replace("−","-").replace("％","%")
    if not re.fullmatch(r"[-+]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?(?:[eE][+-]?\d+)?%?",txt):
        return None
    try:
        return Decimal(txt.rstrip("%").replace(",",""))/(100 if txt.endswith("%") else 1)
    except InvalidOperation:
        return None


def chart_labels(shape,spans,angles=None):
    """Use category positions for supported labelled plots and flag uncertain readings for review."""
    c=shape["chart"]
    if shape.get('inside_columns'):
        import column_labels
        return column_labels.check(shape,spans,angles),"inside labels by tick midpoint and series order"
    if shape.get('chart_table') and not shape.get('show_values'):
        import dense_plot
        return dense_plot.check(shape,spans),"series rows and category-aligned native data table"
    if not shape.get("show_values"):
        return [],"no visible values requested"
    if shape.get('regular_cluster'):
        import cluster_check
        return cluster_check.positions(shape,spans),"cluster labels by category, gap and series position"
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


def mixed_footer(zone,number,export_date):
    """Match an actual native English long-date field to the PDF's creation day. Keep every literal."""
    parts=list(zone['number_parts'])
    if not zone.get('date_runs'):return str(number).join(parts)
    if not export_date:return None
    months=('January','February','March','April','May','June','July','August','September','October','November','December')
    visible=f'{months[export_date.month-1]} {export_date.day}, {export_date.year}'
    for r in reversed(zone['date_runs']):
        j=r['part'];i=r['pos'];cached=r['cache']
        if r['field']!='datetime4' or r['language']!='en-US' or not cached or parts[j][i:i+len(cached)]!=cached:return None
        parts[j]=parts[j][:i]+visible+parts[j][i+len(cached):]
    return str(number).join(parts)

def pdf_creation_date(pdf):
    try:
        from pypdf import PdfReader
        t=PdfReader(str(pdf)).metadata.creation_date
        return t.date() if t else None
    except (AttributeError,TypeError,ValueError,OverflowError,OSError):
        return None

def check(pdf,deck,audit,plan):
    angles=[]
    pages=list(read_pages(pdf,angles))
    if len(pages)!=len(deck["pages"]) or len(pages)!=plan["count"]:
        raise ValueError("PDF page count mismatch, check hidden slides and export settings")
    issues=[]
    results=[]
    words=None
    tables=None
    export_day=None
    for i,((w,h,text,spans,paint),slide,record) in enumerate(zip(pages,deck["pages"],audit["changes"]),1):
        if any(abs(v*72-r)>1.0 for v,r in zip(deck["size"],(w,h))):
            issues.append([i,"wrong PDF page size in pt",round(w,2),round(h,2)])
        row=dict(page=i,size_pt=[round(w,2),round(h,2)],charts=[],
                 fonts=sorted(set(s[4] for s in spans if s[4])),protected=record.get("keep_clear",[]))
        visual_bitmap=None
        def flat(txt):
            from deck import norm
            return norm(txt).replace("−","-")
        for s in slide["shapes"]:
            for eq in s.get("math_text",[]):
                if flat(eq) and flat(eq) not in flat(text):
                    issues.append([i,s["id"],"inspect rendered equation",eq])
            if s.get("box") and s.get("text","").strip() and not s.get('rotation'):
                unresolved=any(flat(line) and flat(line) not in flat(text) for line in s['text'].splitlines())
                if unresolved:
                    if words is None:words=positioned_words(pdf,len(pages))
                    if flat(frame_words(words[i-1],s['box']))==flat(s['text']):
                        row.setdefault('confirmed_by_frame_words',[]).append(s['id'])
            if s.get("box") and any(t in s.get("placeholder","") for t in ("TITLE","BODY","OBJECT")) and s.get("text","").strip():
                from flow import bounds
                x,y,bw,bh=[z*72 for z in bounds(s["box"],s.get("rotation",0))]
                inside="".join(t for t,a,b,*_ in spans if x-4<=a<=x+bw+4 and y-4<=b<=y+bh+4)
                if any(flat(line) and flat(line) not in flat(inside) for line in s["text"].splitlines()):
                    if s["id"] not in row.get('confirmed_by_frame_words',[]):
                        issues.append([i,s["id"],"review content outside text frame or line wrap"])
            if s.get("box") and s.get("placeholder","").startswith("SLIDE_NUMBER") and s.get("text","").strip().isdecimal():
                if words is None:words=positioned_words(pdf,len(pages))
                written=flat(frame_words(words[i-1],s['box']))
                if written!=flat(s['text']):issues.append([i,s["id"],"check native page number",s['text'],written])
                else:row.setdefault('native_page_numbers',[]).append(written)
            if "chart" in s or "table" in s:
                import reading,inspection,subprocess
                if visual_bitmap is None and not row.get('raster_unavailable'):
                    try:visual_bitmap=reading.raster(pdf,i,1360)
                    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError):
                        row['raster_unavailable']=True
            if "chart" in s:
                if words is None:words=positioned_words(pdf,len(pages))
                ink=inspection.plot_ink(s.get("box"),words[i-1],visual_bitmap,(w,h))
                if ink:
                    row.setdefault('chart_ink',[]).append(dict(id=s["id"],**ink))
                    for sample in ink['no_visible_marks'][:8]:
                        issues.append([i,s["id"],"no visible ink at chart label",*sample])
                alerts,method=chart_labels(s,spans,angles[i-1] if len(angles)>=i else [])
                row["charts"].append(dict(id=s["id"],method=method,review=alerts))
                issues.extend([i,s["id"],*a] for a in alerts)
            if "table" in s:
                if tables is None:
                    from pathlib import Path
                    from pptx import Presentation
                    from deck import sha
                    tables={}
                    file=Path(pdf).with_suffix('.pptx')
                    if (file.is_file() and sha(file)==audit.get('output_sha256')==deck.get('file_sha256')):
                        tables={(j,t.shape_id):t for j,sl in enumerate(Presentation(file).slides,1)
                                for t in sl.shapes if t.has_table}
                frame=tables.get((i,s['id']))
                if frame is not None:
                    ink=inspection.table_ink(frame,visual_bitmap,(w,h))
                    if ink:
                        row.setdefault('table_ink',[]).append(dict(id=s['id'],**ink))
                        for y,x in ink['no_visible_marks']:
                            issues.append([i,s['id'],'no visible ink inside nonempty table cell',y,x])
                full="".join(text.split())
                for r,cells in enumerate(s["table"]):
                    for k,entry in enumerate(cells):
                        if entry.strip() and "".join(entry.split()) not in full:
                            if words is None:words=positioned_words(pdf,len(pages))
                            if (not s.get('merged_cells') and
                                cell_words(words[i-1],tables.get((i,s["id"])),r,k,entry)):
                                row.setdefault('confirmed_by_cell_words',[]).append([s["id"],r,k,entry])
                            else:
                                issues.append([i,s["id"],"review rendered table cell",r,k,entry])
        for zone in row["protected"]:
            x,y,zw,zh=[72*v for v in zone["box"]]
            # Visible chart labels at a protected mark require investigation even when text extracts.
            hits=[k for k,(t,a,b,*_) in enumerate(spans) if x<=a<x+zw and y<=b<y+zh]
            touched=[spans[k][0] for k in hits]
            row["can_check_simple_overpaint"]=paint is not None
            expected=zone.get("text","")
            if "number_parts" in zone:
                seq=i-1+zone["first_number"]
                if zone.get('date_runs') and export_day is None:export_day=pdf_creation_date(pdf)
                expected=mixed_footer(zone,seq,export_day)
                if zone.get('date_runs'):
                    row.setdefault('dated_footers',[]).append(dict(name=zone['name'],slide_number=seq,
                        pdf_creation_day=export_day.isoformat() if export_day else None,expected=expected))
                if expected is None:
                    issues.append([i,'check date and slide number in protected footer',zone['name']])
                    expected=str(seq).join(zone['number_parts'])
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
