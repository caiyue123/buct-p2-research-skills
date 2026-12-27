"""Native template, evidence and slide tooling. Coordinates are inches. Slide numbers start at 1."""
from pathlib import Path
import argparse
import hashlib
import re
import math
import io
import json
import unicodedata
from threading import Lock
from zipfile import ZipFile
from collections import Counter
from copy import deepcopy
from pptx import Presentation
from pptx.util import Inches,Pt
from pptx.enum.shapes import MSO_SHAPE_TYPE as ST
from pptx.enum.chart import XL_CHART_TYPE
from pptx.chart.data import CategoryChartData
from pptx.oxml.ns import qn
from PIL import Image
import slide_guard
from evidence import inspect_page,errata,figure_review,workbook_review


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as src:
        for b in iter(lambda:src.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def save(p,d):
    Path(p).write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")


def norm(text):
    return "".join(str(text).split()).replace("\u00ad","")


def ensure(test,msg):
    if not test:
        raise ValueError(msg)


def master(path):
    from lxml import etree
    def canonical(xml):
        parser=etree.XMLParser(remove_blank_text=True,resolve_entities=False,no_network=True)
        root=etree.fromstring(xml,parser)
        return etree.tostring(root,method="c14n",exclusive=True,with_comments=False)
    with ZipFile(path) as z:
        ensure(z.testzip() is None,"corrupt PPTX")
        return {k:hashlib.sha256(canonical(z.read(k))).hexdigest() for k in sorted(z.namelist())
                if k.startswith(("ppt/slideMasters/","ppt/slideLayouts/","ppt/theme/")) and k.endswith(".xml")}


def box(shape):
    a=[shape.left,shape.top,shape.width,shape.height]
    return [round(v/914400,5) for v in a] if None not in a else None


def info(s):
    v=dict(id=s.shape_id,name=s.name,box=box(s),type=str(s.shape_type))
    if s.is_placeholder:
        v.update(slot=s.placeholder_format.idx,placeholder=str(s.placeholder_format.type))
    if s.has_text_frame:
        v["text"]=s.text
        v["scripts"]=[[i,j,run.text,run._r.rPr.get("baseline")]
          for i,paragraph in enumerate(s.text_frame.paragraphs) for j,run in enumerate(paragraph.runs)
          if run._r.rPr is not None and run._r.rPr.get("baseline") not in (None,"0")]
    if s.has_table:
        v["table"]=[[c.text for c in r.cells] for r in s.table.rows]
        v["grid_size"]=[sum(c.width for c in s.table.columns)/914400,sum(r.height for r in s.table.rows)/914400]
    if s.has_chart:
        chart=s.chart
        try:
            if chart.value_axis.has_title:
                v["axis_label"]=chart.value_axis.axis_title.text_frame.text
        except (ValueError,AttributeError):
            pass
        v["chart"]={"type":str(chart.chart_type),"series":[[t.name,list(t.values)] for t in chart.series]}
        if chart.plots and hasattr(chart.plots[0],"categories"):
            v["chart"]["categories"]=[str(x.label) for x in chart.plots[0].categories]
    if s.shape_type==ST.PICTURE:
        v["crop"]=[s.crop_left,s.crop_top,s.crop_right,s.crop_bottom]
        v["image"]=hashlib.sha256(s.image.blob).hexdigest()
    if s.shape_type==ST.GROUP:
        v["children"]=[info(t) for t in s.shapes]
    return v


def notes(s):
    if s.has_notes_slide and s.notes_slide.notes_text_frame is not None:
        return s.notes_slide.notes_text_frame.text
    return ""


def inventory(path):
    pres=Presentation(str(path))
    pages=[dict(page=i,layout=str(slide.slide_layout.part.partname),shapes=[info(s) for s in slide.shapes],notes=notes(slide),
                hidden=slide._element.get("show") in ("0","false"))
           for i,slide in enumerate(pres.slides,1)]
    layouts=[dict(master=i,index=j,name=l.name,part=str(l.part.partname),slots=[info(s) for s in l.placeholders])
             for i,m in enumerate(pres.slide_masters) for j,l in enumerate(m.slide_layouts)]
    return dict(file_sha256=sha(path),size=[pres.slide_width/914400,pres.slide_height/914400],
                layouts=layouts,pages=pages,template_parts=master(path))


_EXTRACT_LIMIT=16*1024*1024
_EXTRACT_CACHE={}
_EXTRACT_LOCK=Lock()


def _read_pdf(path,data):
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        with (fitz.open(path) if data is None else fitz.open(stream=data,filetype="pdf")) as doc:
            return [page.get_text() for page in doc]
    return [p.extract_text() or "" for p in PdfReader(path if data is None else io.BytesIO(data)).pages]


def extract(path):
    """Cache only bounded, immutable text. Hash and parse the same snapshot on every miss."""
    path=Path(path)
    fmt=path.suffix.lower()
    if path.stat().st_size>_EXTRACT_LIMIT:
        return _read_pdf(path,None) if fmt==".pdf" else path.read_text(encoding="utf-8-sig").split("\f")
    data=path.read_bytes()
    key=(fmt,hashlib.sha256(data).digest())
    with _EXTRACT_LOCK:
        cached=_EXTRACT_CACHE.get(key)
    if cached is not None:return list(cached)
    if fmt==".pdf":
        pages=_read_pdf(path,data)
    else:
        with io.TextIOWrapper(io.BytesIO(data),encoding="utf-8-sig") as f:
            pages=f.read().split("\f")
    if len(data)<=_EXTRACT_LIMIT and len(pages)<=512 and sum(map(len,pages))<=1_000_000:
        with _EXTRACT_LOCK:
            if len(_EXTRACT_CACHE)>=4 and key not in _EXTRACT_CACHE:
                del _EXTRACT_CACHE[next(iter(_EXTRACT_CACHE))]
            _EXTRACT_CACHE[key]=tuple(pages)
    return pages


from originals import SERIES,series
_FIGURE=re.compile(SERIES+r"(?:(?<![a-z0-9_])fig(?:ure)?\.?|图)\s*(s?\d+(?:\.\d+)*)"
                   r"(?:\s*\(\s*([a-z])\s*\)|([a-z]))?(?![a-z0-9_]|\.\d|\s*\(\s*[a-z]\s*\))")


def visible_figure(item,shapes):
    """A visible figure identifier is a locator, never proof that the crop is correct."""
    def clean(s):return unicodedata.normalize("NFKC",s).strip().casefold()
    def parts(m):return series(m[0])+m[1],m[2] or m[3]
    label=clean(item["figure_id"])
    if item.get('equation_number'):
        num=re.escape(clean(item['equation_number']))
        pattern=r'(?i)(?:公式|式|eq\.?|equation)\s*\(?\s*'+num+r'(?![\w.])'
        return any(re.search(pattern,clean(s.get('text',''))) for s in shapes)
    match=_FIGURE.fullmatch(label)
    if not match:return False
    number,panel=parts(match)
    # A panel crop can cite the caption of its parent figure. Do not treat
    # different panels, figure 10 and figure 1, or a table as interchangeable.
    panels={panel} if panel else set()
    for word in item.get("retain",[]):
        m=re.fullmatch(r"\(\s*([a-z])\s*\)",clean(word))
        if m:panels.add(m[1])
    m=re.match(r"\(\s*([a-z])\s*\)",clean(item.get("condition","")))
    if m:panels.add(m[1])
    if len(panels)>1:return False
    wanted=(number,next(iter(panels),None))
    if any(parts(m)==wanted for s in shapes
           for m in _FIGURE.finditer(clean(s.get("text","")))):return True
    if not panels and number.isdigit():
        from manuscript import credited
        return any(credited("Fig. "+number,clean(s.get("text",""))) for s in shapes
                   if not re.search(r'(?i)appendix|supplement|附图|补充|附录',s.get("text","")))
    return False


def evidence(plan,base):
    docs={}
    checks=[]
    pages=plan["pages"]
    ensure(pages and len(pages)==plan["count"],"page count mismatch")
    ensure(all(isinstance(p["seconds"],int) and p["seconds"]>0 for p in pages),"nonpositive time")
    ensure(sum(p["seconds"] for p in pages)==plan["seconds"],"duration mismatch")
    for n,p in enumerate(pages,1):
        ensure(p["claim"].strip() and p["sources"],f"no claim or source on {n}")
        for a in p["sources"]:
            path=base/a["file"]
            if path not in docs:
                docs[path]=extract(path)
            page=a["page"]
            ensure(1<=page<=len(docs[path]) and norm(a["quote"]) and norm(a["quote"]) in norm(docs[path][page-1]),
                   f"missing exact evidence anchor on slide {n}: {path.name} p.{page}")
            checks.append(dict(slide=n,locator=a,sha256=sha(path)))
    return checks,docs


def fill(shape,content):
    ensure(shape.has_text_frame and isinstance(content,(str,list)),"text slot required")
    tf=shape.text_frame
    tf.clear()
    for i,line in enumerate(content if isinstance(content,list) else content.split("\n")):
        p=tf.add_paragraph() if i else tf.paragraphs[0]
        if isinstance(line,dict):
            p.text=line["text"]
            p.level=line.get("level",0)
        else:
            p.text=line
    return shape


def slot(slide,idx):
    return slide.placeholders[int(idx)]


def region(slide,item):
    if "slot" in item:
        s=slot(slide,item["slot"])
        rect=box(s)
        ensure(rect is not None,"unresolved placeholder")
        s._element.getparent().remove(s._element)
    else:
        rect=item["box"]
    ensure(len(rect)==4 and min(rect[2:])>0,"invalid target rectangle")
    return [Inches(z) for z in rect]


def chartdata(item):
    c=CategoryChartData()
    cats=item["categories"]
    ensure(cats and item["series"],"empty chart")
    c.categories=cats
    for name,values in item["series"]:
        ensure(len(values)==len(cats) and all(v is None or (type(v) in (int,float) and math.isfinite(v)) for v in values),
               "chart data length or value")
        c.add_series(name,values,number_format=item.get("number_format","General"))
    return c


def add(slide,item,base,zones=()):
    kind=item["kind"]
    if kind=="text" and "slot" in item:
        s=fill(slot(slide,item["slot"]),item["text"])
    else:
        x,y,w,h=region(slide,item)
        if item.get("fit_clear") and kind in ("table","chart","image","paper_figure"):
            x,y,w,h=slide_guard.fit_region((x,y,w,h),zones)
        if kind=="text":
            s=fill(slide.shapes.add_textbox(x,y,w,h),item["text"])
            s.text_frame.word_wrap=True
            if "pt" in item:
                for p in s.text_frame.paragraphs:
                    p.font.size=Pt(item["pt"])
        elif kind=="row_guide":
            from pptx.enum.shapes import MSO_SHAPE
            from pptx.dml.color import RGBColor
            s=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,x,y,w,h)
            s.fill.solid()
            s.fill.fore_color.rgb=RGBColor.from_string(item['color'])
            s.line.fill.background()
            s.shadow.inherit=False
        elif kind in ("image","paper_figure"):
            raw=slide_guard.figure(item,base) if kind=="paper_figure" else item.get("blob") or (base/item["file"]).read_bytes()
            with Image.open(io.BytesIO(raw)) as im:
                a,b=im.size
            mult=min(w/a,h/b)
            ww,hh=round(a*mult),round(b*mult)
            inset=(w-ww)//2
            if item.get('snap_near_left') and 0<inset<=Pt(8):inset=0
            s=slide.shapes.add_picture(io.BytesIO(raw),x+inset,y+(h-hh)//2,ww,hh)
        elif kind=="table":
            rows=item["rows"]
            ensure(rows and rows[0] and all(len(r)==len(rows[0]) for r in rows),"bad table")
            s=slide.shapes.add_table(len(rows),len(rows[0]),x,y,w,h)
            for i,row in enumerate(rows):
                for j,val in enumerate(row):
                    s.table.cell(i,j).text=str(val)
        elif kind=="chart":
            mode={"line":XL_CHART_TYPE.LINE_MARKERS,"bar":XL_CHART_TYPE.BAR_CLUSTERED,
                  "column":XL_CHART_TYPE.COLUMN_CLUSTERED}[item["chart"]]
            s=slide.shapes.add_chart(mode,x,y,w,h,chartdata(item))
            s.chart.has_legend=len(item["series"])>1
            if item.get("reading_style"):
                # Opt in only for editable charts whose styling is not locked by the template.
                from pptx.dml.color import RGBColor
                chart=s.chart
                chart.has_title=False
                axis=chart.value_axis
                axis.has_major_gridlines=True
                axis.major_gridlines.format.line.color.rgb=RGBColor.from_string("D6E1EA")
                axis.major_gridlines.format.line.width=Pt(.7)
                for ax in (axis,chart.category_axis):
                    ax.tick_labels.font.size=Pt(14)
                    ax.tick_labels.font.color.rgb=RGBColor.from_string("284357")
                if item["chart"] in ("bar","column"):
                    palette=item.get("colors",["226783","CF632E","257D68","674D9F"])
                    chart.plots[0].gap_width=105
                    for j,line in enumerate(chart.series):
                        if len(chart.series)==1:
                            marks=list(enumerate(line.points))
                        else:
                            marks=[(j,line)]
                        for k,mark in marks:
                            mark.format.fill.solid()
                            mark.format.fill.fore_color.rgb=RGBColor.from_string(palette[k%len(palette)])
                    vals=[v for _,row in item["series"] for v in row if v is not None]
                    if vals and min(vals)>=0:
                        axis.minimum_scale=0
            if item.get("labels"):
                plot=s.chart.plots[0]
                plot.has_data_labels=True
                plot.data_labels.show_value=True
                plot.data_labels.font.size=Pt(14)
                if item.get("reading_style") and item["chart"] in ("bar","column"):
                    from pptx.enum.chart import XL_DATA_LABEL_POSITION
                    plot.data_labels.position=XL_DATA_LABEL_POSITION.INSIDE_END
                    plot.data_labels.font.bold=True
                    plot.data_labels.font.color.rgb=RGBColor.from_string("FFFFFF")
                if item.get("number_format"):
                    plot.data_labels.number_format=item["number_format"]
            if "unit" in item:
                s.chart.value_axis.has_title=True
                s.chart.value_axis.axis_title.text_frame.text=item["unit"]
            if item.get('ranges'):
                from projection import style_ranges
                style_ranges(s.chart,item['ranges'])
        else:
            raise ValueError("unsupported object "+kind)
    if kind=="text" and "slot" in item and "pt" in item:
        for para in s.text_frame.paragraphs:
            para.font.size=Pt(float(item["pt"]))
    if kind=="table" and item.get("table_style"):
        style_table(s,item,w,h)
    if kind=="text" and item.get("style"):
        style_text(s,item["style"],item.get("pt"))
    if "name" in item:
        s.name=item["name"]
    if kind=="table" and (item.get("table_style") or {}).get("percent_bars"):
        from projection import mark
        mark(s,item["table_style"])
    return s



def style_text(shape,style,pt=None):
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    tf=shape.text_frame
    from pptx.enum.text import MSO_AUTO_SIZE
    tf.auto_size=MSO_AUTO_SIZE.NONE
    tf.word_wrap=True
    if style.get("flush"):
        tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0
        # PowerPoint can paint a trailing space beyond a flush right paragraph.
        if style.get("align","").lower()=="right" and shape.width:
            tf.margin_right=Pt(min(.32*max(11,float(pt or 12)),.16*shape.width.pt))
    for p in tf.paragraphs:
        if "align" in style:p.alignment=getattr(PP_ALIGN,style["align"].upper())
        if "after" in style:p.space_after=Pt(style["after"])
        if "leading" in style:p.line_spacing=float(style["leading"])
        for run in p.runs:
            if "color" in style:run.font.color.rgb=RGBColor.from_string(style["color"])
            if "bold" in style:run.font.bold=style["bold"]
            if "font" in style:
                run.font.name=style["font"]
                from lxml import etree
                pr=run._r.get_or_add_rPr()
                ea=pr.find(qn("a:ea"))
                if ea is None:
                    ea=etree.SubElement(pr,qn("a:ea"))
                ea.set("typeface",style["font"])

def style_table(shape,item,w,h):
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR,PP_ALIGN
    st=item["table_style"]
    colors=st.get('palette',{})
    rows=colors.get('rows',('F0F4F7','F9FAFB'))
    widths=st.get("widths")
    if widths:
        ensure(len(widths)==len(shape.table.columns) and min(widths)>0,"table column proportions")
        for i,c in enumerate(shape.table.columns):
            c.width=int(w*widths[i]/sum(widths))
    for i,row in enumerate(shape.table.rows):
        for j,cell in enumerate(row.cells):
            highlight=i and (i in st.get("highlight",[]) or [i,j] in st.get("focus",[]))
            cell.fill.solid()
            if not i:
                fill=colors.get('header') or st.get("head","173A50")
                face=colors.get('header_ink','FFFFFF')
            elif highlight:
                fill,face=st.get('tint','DAEFE9'),st.get('emphasis','00695F')
            else:
                fill,face=rows[(i-1)%2],colors.get('letters','19354B')
            cell.fill.fore_color.rgb=RGBColor.from_string(fill)
            if colors.get('grid'):
                from pptx.oxml.xmlchemy import OxmlElement
                pr=cell._tc.get_or_add_tcPr()
                for edge in ('B','T','R','L'):
                    name='a:ln'+edge
                    old=pr.find(qn(name))
                    if old is not None:pr.remove(old)
                    line=OxmlElement(name)
                    line.set('w',str(int(Pt(.55))))
                    solid=OxmlElement('a:solidFill')
                    tint=OxmlElement('a:srgbClr');tint.set('val',colors['grid'])
                    solid.append(tint);line.append(solid);pr.insert(0,line)
            # Leave the row label inset untouched. Mixed headings gain room for a trailing unit.
            if (not i and j and re.search(r'[\u3400-\u9fff]',cell.text)
                    and re.search(r'[0-9A-Za-z]',cell.text)
                    and cell.text.rstrip().endswith(('）',')',']','%','％'))):
                cell.margin_left=cell.margin_right=Inches(.05)
            cell.vertical_anchor=MSO_ANCHOR.MIDDLE
            for p in cell.text_frame.paragraphs:
                narrow=shape.table.columns[j].width < Inches(3.0)
                p.alignment=(PP_ALIGN.CENTER if j else PP_ALIGN.LEFT)
                p.space_after=Pt(0)
                for r in p.runs:
                    r.font.size=Pt(st.get("pt",16))
                    r.font.bold=bool(not i or highlight)
                    r.font.color.rgb=RGBColor.from_string(face)
                    if st.get("font"):
                        r.font.name=st["font"]
                        from lxml import etree
                        pr=r._r.get_or_add_rPr()
                        east=pr.find(qn("a:ea"))
                        if east is None:east=etree.SubElement(pr,qn("a:ea"))
                        east.set("typeface",st["font"])

def notes_link(pres):
    """Link the existing notes master at presentation level so Notes Pages inherit its geometry."""
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.oxml.ns import qn
    rels=[r.rId for r in pres.part.rels.values() if not r.is_external and r.reltype==RT.NOTES_MASTER]
    ensure(len(rels)==1,'check the template notes master relationship')
    root=pres._element
    groups=root.findall(qn('p:notesMasterIdLst'))
    ensure(len(groups)<=1,'duplicate notes master lists')
    if groups:
        group=groups[0]
    else:
        group=OxmlElement('p:notesMasterIdLst')
        after=1 if root.find(qn('p:sldMasterIdLst')) is not None else 0
        root.insert(after,group)
    ids=group.findall(qn('p:notesMasterId'))
    ensure(len(ids)<=1,'ambiguous notes master')
    if ids:
        ensure(ids[0].get(qn('r:id'))==rels[0],'inconsistent notes master id')
        return False
    label=OxmlElement('p:notesMasterId')
    label.set(qn('r:id'),rels[0])
    group.insert(0,label)
    return True


def fresh(template):
    pres=Presentation(str(template))
    for x in list(pres.slides._sldIdLst):
        pres.part.drop_rel(x.rId)
        pres.slides._sldIdLst.remove(x)
    return pres


def make(plan_file,out):
    plan=load(plan_file)
    base=plan_file.parent
    ensure(plan["mode"]=="build","paper-to-talk builds new slides from the supplied template")
    # Explicit paths take precedence. Only autodiscover in a conventional job tree.
    request=base/plan["case_file"] if plan.get("case_file") else None
    if request is None:
        here=base.resolve()
        if here.is_relative_to(Path("/app/work").resolve()) and Path("/input/case.json").is_file():
            request=Path("/input/case.json")
        elif here.name=="work" and (here.parent/"input/case.json").is_file():
            request=here.parent/"input/case.json"
    if request is not None:
        from contract import preflight
        checked=preflight(plan,base,request.resolve())
    anchors,docs=evidence(plan,base)
    template=base/plan["template"]
    pres=fresh(template)
    edits=[]
    for i,p in enumerate(plan["pages"],1):
        layout=pres.slide_masters[p.get("master",0)].slide_layouts[p["layout"]]
        slots=[int(t["slot"]) for t in p["items"] if "slot" in t]
        ensure(len(slots)==len(set(slots)),f"duplicate slot on page {i}")
        slide=pres.slides.add_slide(layout)
        from projection import background
        background(slide,p,plan.get("brief",{}))
        zones=list(p.get("keep_clear",[]))+slide_guard.protected(slide,pres.slide_width,pres.slide_height)
        changes=[]
        for item in p["items"]:
            if item["kind"]=="paper_figure":
                ensure(any(a["file"]==item["file"] and a["page"]==item["page"] for a in p["sources"]),"figure page not cited")
            changes.append(info(add(slide,item,base,zones)))
        ensure(p.get("notes","").strip(),f"supply notes for page {i}")
        slide.notes_slide.notes_text_frame.text=p["notes"]
        edits.append(dict(page=i,changes=changes,keep_clear=zones,notes_changed=True))
    out.mkdir(parents=True,exist_ok=False)
    if request is not None:save(out/"case-check.json",checked)
    file=out/"presentation.pptx"
    # A newly instantiated master can have its relationship but lack the
    # p:notesMasterIdLst entry. Speaker text then reads back but does not print.
    notes_link(pres)
    pres.save(str(file))
    from projection import audit_scale
    audit_scale(file,plan,out)
    from projection import audit_ranges
    audit_ranges(file,plan,out)
    package=slide_guard.package(file)
    save(out/"package-check.json",package)
    actual,expected=inventory(file),inventory(template)
    ensure(len(actual["pages"])==plan["count"],"slide count mismatch")
    ensure(actual["size"]==expected["size"],"slide dimensions differ from template")
    for key,val in expected["template_parts"].items():
        if not key.startswith("ppt/theme/") or key in actual["template_parts"]:
            ensure(val==actual["template_parts"].get(key),"master/layout/theme mismatch")
    reopened=Presentation(str(file))
    ensure(not notes_link(reopened),'notes master reference lost while saving')
    issues=workbook_review(reopened)
    plates,tracked,reviews,detail,pacing=[],[],[],[],[]
    from scope_guard import definition_pairs
    linked=[]
    for path,pages in docs.items():
        for pair in definition_pairs(pages):
            linked.append(dict(document=path.name,**pair))
            reviews.append([0,pair["term"],"Check group definition AND measurement inputs in body and notes. See definitions.json",pair])
    save(out/"definitions.json",linked)
    if linked:print("Review classification and corresponding measurement in definitions.json before handing off.")
    cache={}
    def overlap(a,b):
        return math.prod(max(0,min(a[j]+a[j+2],b[j]+b[j+2])-max(a[j],b[j])) for j in range(2))
    for n,(slide,p,edit) in enumerate(zip(actual["pages"],plan["pages"],edits),1):
        shapes={s["id"]:s for s in slide["shapes"]}
        ensure(len(shapes)==len(slide["shapes"]),"duplicate shape id")
        want=next(l for l in expected["layouts"] if l["master"]==p.get("master",0) and l["index"]==p["layout"])
        ensure(slide["layout"]==want["part"],"wrong layout")
        for item,change in zip(p["items"],edit["changes"]):
            target=shapes[change["id"]]
            for field in ("text","chart","table","image"):
                if field in change:ensure(change[field]==target[field],f"changed {field} during save")
            if item["kind"]!="paper_figure":continue
            ensure(not any(target["crop"]),"additional image crop")
            warnings=figure_review(item,p["sources"])
            if item.get("visual_labels"):warnings.append("verify visually: "+item["visual_labels"])
            for msg in warnings:
                reviews.append([n,change["id"],msg,item["figure_id"],item["condition"]])
            if not visible_figure(item,shapes.values()):
                reviews.append([n,change["id"],"figure id in map only, check visible citation rule"])
            plates.append(dict(slide=n,id=change["id"],claim=p["claim"],source_sha256=sha(base/item["file"]),
                        picture_sha256=target["image"],frame=target["box"],figure=item,warnings=warnings))
        occupied=[]
        for s in shapes.values():
            if not s["box"] or not (s.get("text","").strip() or any(k in s for k in ("chart","table","image"))):continue
            x,y,w,h=s["box"]
            for prev in occupied:
                common=overlap(s["box"],prev["box"])
                if common>.025 and common>.06*min(w*h,prev["box"][2]*prev["box"][3]):
                    reviews.append([n,s["id"],"inspect object overlap",prev["id"],round(common,4)])
            occupied.append(s)
            if min(x,y)<-.015 or x+w>actual["size"][0]+.015 or y+h>actual["size"][1]+.015:
                issues.append([n,s["id"],"object outside slide"])
            for z in edit["keep_clear"]:
                area=overlap(s["box"],z["box"])
                if area>.001:
                    issues.append([n,s["id"],"protected region",z.get("name","reserved"),round(area,4)])
        if plan.get('brief'):
            from rehearsal import verify_lines
            for trouble in verify_lines(p,slide):issues.append([n,"source alignment",trouble])
        result=inspect_page(p,slide,base,cache,docs)
        correction=errata(p,docs,base)
        if correction:
            reviews.append([n,"check source versions",correction])
        detail.append(dict(slide=n,version_policy=p.get("version_policy","unspecified"),corrections=correction,**result))
        for t in result["tests"]:
            tracked.append(dict(slide=n,**t))
            if t["status"] in ("review","conflict"):
                (issues if t["status"]=="conflict" else reviews).append([n,t["object"],t["test"],t])
        ensure(norm(slide["notes"])==norm(p["notes"]),f"notes changed on slide {n}")
        notes_text=p.get("speech",slide["notes"])
        words=len(re.findall(r"[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*",notes_text))
        chars=len(re.findall(r"[\u3400-\u9fff]",notes_text))
        sec=round(60*(words/135+chars/230),1)
        repeat=any(norm(notes_text)==norm(s.get("text","")) for s in shapes.values())
        warn=sec>p["seconds"] or (plan.get("duration_mode")!="limit" and sec<.72*p["seconds"])
        if repeat:reviews.append([n,"notes repeat projection"])
        if warn:reviews.append([n,"rehearse timing",sec,p["seconds"]])
        pacing.append(dict(slide=n,budget=p["seconds"],approx_speech_seconds=sec,review_timing=warn,repeated=repeat))
    from science import summarize
    science=summarize(plan,tracked)
    save(out/"science.json",science)
    print("Inspect science.json before finalizing:",dict(science["counts"]))
    save(out/"evidence-check.json",dict(statements=tracked,figures=plates,pacing=pacing,
          unresolved=[t for t in tracked if t["status"]!="match"],flags=issues,review=reviews,pages=detail,
          scope="A match applies only to one tested expression. Unverified text and row/header choices need source review."))
    save(out/"audit.json",dict(mode="build",audience=plan["audience"],seconds=plan["seconds"],evidence=anchors,
         plan_hash=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest(),
         template_sha256=sha(template),input_sha256=None,output_sha256=sha(file),changes=edits,
         exceptions=issues,review=reviews,science=science,slides=actual["pages"]))
    print("Conflicts or layout issues:",len(issues),"Review:",len(reviews),"Read evidence-check.json including unverified fields.")
    return file

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=["inspect","extract","make"])
    parser.add_argument("source",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    if args.mode=="make":
        print(make(args.source,args.out))
    else:
        save(args.out,inventory(args.source) if args.mode=="inspect" else extract(args.source))
