"""Native template, evidence and slide tooling. Coordinates are inches. Slide numbers start at 1."""
from pathlib import Path
import argparse
import hashlib
import re
import math
import io
import json
from functools import lru_cache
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
import revision
from evidence import citations,stale,workbook_review


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(p):
    from verify_result import load as strict
    return strict(Path(p))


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
        ns="{http://schemas.openxmlformats.org/drawingml/2006/chart}"
        bars=chart._chartSpace.findall(".//"+ns+"errBars")
        if bars:
            v["error_bars"]=[{side:[pt.text for pt in bar.findall(ns+side+"//"+ns+"pt/"+ns+"v")]
                               for side in ("plus","minus")} for bar in bars]
            from intervals import hint
            preview=hint(chart)
            if preview:
                v['interval_hint']=dict(error_kind=preview['error_kind'],errors=preview['errors'],
                                        labels_under=bool(preview['annotation_rows']))
        if chart.plots and hasattr(chart.plots[0],"categories"):
            v["chart"]["categories"]=[str(x.label) for x in chart.plots[0].categories]
    if s.shape_type==ST.PICTURE or s._element.tag==qn("p:pic"):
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


def extract(path):
    # A digest, not the path or a frozen page cache, binds the text to this file.
    path=Path(path).resolve()
    return list(_parse(path,sha(path)))


@lru_cache(maxsize=5)
def _parse(path,digest):
    if path.suffix.lower()==".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            try:
                import pymupdf as fitz
            except ImportError:
                try:
                    import fitz
                except ImportError:
                    import subprocess
                    out=subprocess.run(["pdftotext","-enc","UTF-8",str(path),"-"],check=True,
                                       capture_output=True,timeout=45).stdout.decode("utf8")
                    return out.removesuffix("\f").split("\f")
            with fitz.open(path) as doc:
                return [page.get_text() for page in doc]
        return [p.extract_text() or "" for p in PdfReader(path).pages]
    return [path.read_text(encoding="utf-8-sig")]


def evidence(plan,base):
    from workorder import sources_allowed
    approved=sources_allowed(plan,base)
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
            ensure(approved is None or path.resolve() in approved,
                   "source not bound to research input on slide "+str(n)+": "+path.name)
            if path not in docs:
                docs[path]=extract(path)
            page=a["page"]
            ensure(1<=page<=len(docs[path]) and norm(a["quote"]) and norm(a["quote"]) in norm(docs[path][page-1]),
                   f"missing exact evidence anchor on slide {n}: {path.name} p.{page}")
            checks.append(dict(slide=n,locator=a,sha256=sha(path)))
    return checks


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
        if "slot_region" in item:
            x,y,w,h=item["slot_region"]
            a,b,c,d=rect
            ensure(min(w,h)>0 and x>=a-.001 and y>=b-.001 and x+w<=a+c+.001 and y+h<=b+d+.001,
                   "visual extends outside the real template slot")
            rect=item["slot_region"]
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


def add(slide,item,base):
    kind=item["kind"]
    if kind=="text" and "slot" in item:
        s=fill(slot(slide,item["slot"]),item["text"])
    else:
        x,y,w,h=region(slide,item)
        if kind=="text":
            s=fill(slide.shapes.add_textbox(x,y,w,h),item["text"])
            s.text_frame.word_wrap=True
            if "pt" in item:
                for p in s.text_frame.paragraphs:
                    p.font.size=Pt(item["pt"])
        elif kind in ("image","paper_figure"):
            raw=slide_guard.figure(item,base) if kind=="paper_figure" else item.get("blob") or (base/item["file"]).read_bytes()
            with Image.open(io.BytesIO(raw)) as im:
                a,b=im.size
            mult=min(w/a,h/b)
            ww,hh=round(a*mult),round(b*mult)
            s=slide.shapes.add_picture(io.BytesIO(raw),x+(w-ww)//2,y+(h-hh)//2,ww,hh)
        elif kind=="table":
            rows=item["rows"]
            ensure(rows and rows[0] and all(len(r)==len(rows[0]) for r in rows),"bad table")
            s=slide.shapes.add_table(len(rows),len(rows[0]),x,y,w,h)
            for i,row in enumerate(rows):
                for j,val in enumerate(row):
                    s.table.cell(i,j).text=str(val)
        elif kind=="chart":
            mode={"interval":XL_CHART_TYPE.LINE_MARKERS,"line":XL_CHART_TYPE.LINE_MARKERS,"bar":XL_CHART_TYPE.BAR_CLUSTERED,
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
            if item.get("x_title"):
                s.chart.category_axis.has_title=True
                s.chart.category_axis.axis_title.text_frame.text=item["x_title"]
            if item["chart"]=="interval":
                from intervals import create
                create(s.chart,item)
            if item["chart"]=="line" and item.get("reading_style"):
                from story_style import trend
                trend(s.chart,item)
            if item.get("reading_style") and item["chart"]!="interval":
                from chart_style import style as style_chart
                style_chart(s.chart,item)
        else:
            raise ValueError("unsupported object "+kind)
    if kind=="text" and "slot" in item and "pt" in item:
        for para in s.text_frame.paragraphs:
            para.font.size=Pt(float(item["pt"]))
    if kind=="text" and any(k in item for k in ("align","bold","color")):
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN
        for para in s.text_frame.paragraphs:
            if "align" in item:
                para.alignment={"left":PP_ALIGN.LEFT,"center":PP_ALIGN.CENTER,"right":PP_ALIGN.RIGHT}[item["align"]]
            if "bold" in item:
                para.font.bold=item["bold"]
            if "color" in item:
                para.font.color.rgb=RGBColor.from_string(item["color"])
    if kind=="table" and item.get("reading_style"):
        from pptx.dml.color import RGBColor
        from pptx.enum.text import PP_ALIGN,MSO_ANCHOR
        for i,row in enumerate(s.table.rows):
            for j,cell in enumerate(row.cells):
                cell.fill.solid()
                cell.fill.fore_color.rgb=RGBColor.from_string("17465C" if not i else ("EEF5F7" if i%2 else "F7FAFB"))
                cell.vertical_anchor=MSO_ANCHOR.MIDDLE
                for para in cell.text_frame.paragraphs:
                    para.alignment=PP_ALIGN.CENTER
                    para.font.size=Pt(item.get("pt",17))
                    para.font.bold=not i
                    para.font.color.rgb=RGBColor.from_string("FFFFFF" if not i else "173E50")
    if "name" in item:
        s.name=item["name"]
    if item.get("story_style"):
        from story_style import style
        style(s,item)
    if item.get("journal"):
        from talk import text_style,table_style
        if kind=="text" and "roles" in item:text_style(s,item)
        if kind=="table":table_style(s,item)
    return s


def by_id(slide,num):
    found=[s for s in slide.shapes if s.shape_id==num]
    ensure(len(found)==1,"missing or ambiguous shape id "+str(num))
    return found[0]


def edit(slide,op):
    s=by_id(slide,op["id"])
    before=info(s)
    result={}
    if "series" in op:
        ensure(s.has_chart and before["chart"]==op["before"],"chart precondition failed")
        result=revision.update_chart(s.chart,op)
    else:
        if "cell" in op:
            ensure(s.has_table and len(op["cell"])==2 and all(type(k) is int and k>=0 for k in op["cell"]),
                   "invalid table coordinates")
            ensure(not s.table.cell(*op["cell"]).is_spanned,"cannot edit covered cell")
        tf=s.table.cell(*op["cell"]).text_frame if "cell" in op else s.text_frame
        result=revision.replace_text(tf,op)
    return dict(before=before,after=info(s),**result)


def transplant(slide,source,mapping,base,zones=()):
    old={s.shape_id:s for s in source.shapes}
    needed={i for i,s in old.items() if not (s.is_placeholder and s.has_text_frame and not s.text.strip())}
    ensure(set(mapping)=={str(i) for i in needed},"every nonempty source object must have a destination")
    moved=[]
    for k,dest in mapping.items():
        s=old[int(k)]
        if s.has_chart or s.has_table:
            x,y,w,h=region(slide,dest)
            if dest.get("avoid_reserved"):
                x,y,w,h=slide_guard.fit_region([x,y,w,h],zones)
            element=deepcopy(s._element)
            for e in element.iter():
                for a,val in list(e.attrib.items()):
                    if a.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"):
                        rel=source.part.rels[val]
                        ensure(not rel.is_external,"resolve external link before transfer")
                        e.set(a,slide.part.relate_to(rel.target_part,rel.reltype))
            for ph in element.findall(".//"+qn("p:ph")):
                ph.getparent().remove(ph)
            element.find(".//"+qn("p:cNvPr")).set("id",str(slide.shapes._next_shape_id))
            slide.shapes._spTree.insert_element_before(element,"p:extLst")
            new=slide.shapes[-1]
            new.left,new.top,new.width,new.height=x,y,w,h
            if "slot" in dest:
                from story_style import style
                style(new,dict(dest,story_style="bind"))
            if new.has_table:
                for sequence,attr,total in [(new.table.columns,"width",w),(new.table.rows,"height",h)]:
                    sizes=[getattr(cell,attr) for cell in sequence]
                    ensure(sum(sizes)>0,"table has no extent")
                    remaining=total
                    for j,cell in enumerate(sequence):
                        val=round(total*sizes[j]/sum(sizes)) if j+1<len(sizes) else remaining
                        setattr(cell,attr,val)
                        remaining-=val
        elif s.shape_type==ST.PICTURE or s._element.tag==qn("p:pic"):
            ensure(not any([s.crop_left,s.crop_right,s.crop_top,s.crop_bottom,s.rotation]),"inspect source image crop")
            new=add(slide,dict(dest,kind="image",blob=s.image.blob,story_style="bind"),base)
            old_meta=s._element.find(".//"+qn("p:cNvPr"))
            new_meta=new._element.find(".//"+qn("p:cNvPr"))
            for attr in ("descr","title"):
                if old_meta.get(attr):new_meta.set(attr,old_meta.get(attr))
        elif s.has_text_frame and (s.shape_type==ST.TEXT_BOX or s.is_placeholder):
            ensure(not any(n.tag in (qn("a:hlinkClick"),qn("a:fld")) for n in s._element.iter()),
                   "preserve fields and links with a dedicated adapter")
            lines=[dict(text=p.text,level=p.level) for p in s.text_frame.paragraphs]
            new=add(slide,dict(dest,kind="text",text=lines),base)
            for oldp,newp in zip(s.text_frame.paragraphs,new.text_frame.paragraphs):
                if dest.get("keep_type"):
                    ensure(not any(k in dest for k in ('pt','color','align','bold')),"choose template type or preserve original paragraphs")
                    newp._p.getparent().replace(newp._p,deepcopy(oldp._p))
                    continue
                newp.clear()
                source_runs=iter(oldp.runs)
                for child in oldp._p:
                    if child.tag==qn("a:br"):
                        newp.add_line_break()
                        continue
                    if child.tag!=qn("a:r"):
                        continue
                    source_run=next(source_runs)
                    rr=newp.add_run()
                    rr.text=source_run.text
                    rr.font.bold=source_run.font.bold
                    rr.font.italic=source_run.font.italic
                    if source_run._r.rPr is not None and source_run._r.rPr.get("baseline"):
                        rr._r.get_or_add_rPr().set("baseline",source_run._r.rPr.get("baseline"))
        else:
            raise ValueError(f"map unsupported object {k} with native adapter")
        old_info,new_info=info(s),info(new)
        for field in ("chart","image","text","table","scripts","error_bars","interval_hint"):
            if field in old_info:
                ensure(old_info[field]==new_info.get(field),"content lost in transfer")
        moved.append(dict(source_id=int(k),target_id=new.shape_id,destination=dest,actual_box=box(new)))
    return moved


def fresh(template):
    pres=Presentation(str(template))
    for x in list(pres.slides._sldIdLst):
        pres.part.drop_rel(x.rId)
        pres.slides._sldIdLst.remove(x)
    return pres


def speaking_time(number,seconds,text,retained=False):
    """Text heuristic plus one slower reading with a short pointing pause. Never a duration lock."""
    ensure(type(seconds) in (int,float) and 0<seconds<float('inf'),"give each page a positive speaking budget")
    ensure(isinstance(text,str),"notes must be a string")
    words=len(re.findall(r"[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*",text))
    chars=len(re.findall(r"[\u3400-\u9fff]",text))
    sec=round(60*(words/135+chars/230),1)
    pause=round(min(3.,seconds*.10),1)
    slower=round(sec*1.10+pause,1)
    return dict(slide=number,budget=seconds,approx_speech_seconds=sec,
                review_timing=sec>seconds or sec<.55*seconds,
                example_pause_seconds=pause,slower_with_pause_seconds=slower,
                limited_room=slower>seconds,retained_notes=bool(retained))

def pace_message(pace):
    if pace['limited_room']:
        action=("Keep inherited notes unless authorized. Report the risk and rehearse a shorter delivery."
                if pace["retained_notes"] else "If tight, trim repeated wording within scope. Allow time to point.")
        return (f"At 10% longer plus {pace['example_pause_seconds']:g} s to point, "
                f"allow {pace['slower_with_pause_seconds']:g} s. {action}")
    if pace['review_timing']:
        return "Check missing or brief notes, non-Chinese languages and actual speaking pace."
    return ""

def make(plan_file,out):
    from brief import enforce
    from facts import evaluate
    base=plan_file.parent
    plan=load(plan_file)
    enforce(plan,base)
    mode=plan["mode"]
    ensure(mode in ("build","edit","transfer"),"invalid mode")
    anchors=evidence(plan,base)
    template=base/plan["template"]
    source=base/plan["start"] if mode!="build" else None
    original=Presentation(str(source)) if source else None
    if original:
        ensure(len(original.slides)==plan["count"],"starting deck count mismatch")
    pres=original if mode=="edit" else fresh(template)
    initial=inventory(source) if source else {}
    edits=[]
    for i,p in enumerate(plan["pages"]):
        zones=list(p.get("keep_clear",[]))
        if mode=="edit":
            slide=pres.slides[i]
            changes=[edit(slide,op) for op in p.get("edits",[])]
        else:
            layout=pres.slide_masters[p.get("master",0)].slide_layouts[p["layout"]]
            requested=p["map"].values() if mode=="transfer" else p["items"]
            slots=[int(t["slot"]) for t in requested if "slot" in t]
            ensure(len(slots)==len(set(slots)),"duplicate slot on page "+str(i+1))
            slide=pres.slides.add_slide(layout)
            if mode=="build":
                zones+=slide_guard.protected(slide,pres.slide_width,pres.slide_height)
            if mode=="transfer":
                zones+=slide_guard.protected(slide,pres.slide_width,pres.slide_height)
                changes=transplant(slide,original.slides[i],p["map"],base,zones)
                if original.slides[i]._element.get("show") is not None:
                    slide._element.set("show",original.slides[i]._element.get("show"))
                if notes(original.slides[i]):
                    slide.notes_slide.notes_text_frame.text=notes(original.slides[i])
            else:
                changes=[info(add(slide,item,base)) for item in p["items"]]
        if "notes" in p:
            ensure(mode!="transfer" or p["notes"]==notes(original.slides[i]),"preserve source notes")
            slide.notes_slide.notes_text_frame.text=p["notes"]
        if mode=="build":
            ensure(notes(slide).strip(),"supply usable speaker notes")
        edits.append(dict(page=i+1,changes=changes,notes_changed=("notes" in p and
                          (mode!="edit" or notes(slide)!=initial["pages"][i]["notes"])),
                          keep_clear=zones))
    out.mkdir(parents=True,exist_ok=False)
    file=out/"presentation.pptx"
    pres.save(str(file))
    with ZipFile(file) as z:
        ensure(len(z.namelist())==len(set(z.namelist())),"part collision, inspect chart and media relationships")
    package=slide_guard.package(file)
    if mode=="edit":
        source_package=slide_guard.package(source)
        package["original_sha256"]=source_package["sha256"]
        def structural(log):
            return Counter((path,role,target) for path,key,role,target in log["links"] if role in ("chart","image","package","notesSlide"))
        package["lost_bindings"]=list((structural(source_package)-structural(package)).elements())
        package["added_bindings"]=list((structural(package)-structural(source_package)).elements())
    save(out/"package-check.json",package)
    actual=inventory(file)
    saved=Presentation(str(file))
    expected=inventory(template)
    ensure(len(actual["pages"])==len(plan["pages"]),"rendered slide count mismatch")
    def core(parts):
        return {k:v for k,v in parts.items() if not k.startswith("ppt/theme/")}
    ensure(core(actual["template_parts"])==core(expected["template_parts"]),"target master/layout mismatch")
    for key,val in expected["template_parts"].items():
        if key.startswith("ppt/theme/") and key in actual["template_parts"]:
            ensure(val==actual["template_parts"][key],"changed theme")
    ensure(actual["size"]==expected["size"],"slide dimensions differ from template")
    issues=[[v["part"],v["id"],"review image crop",v["ltrb"]] for v in package["crops"] if v["review"]]
    if package.get("lost_bindings"):issues.append(["inspect lost chart, image, workbook or notes relations",package["lost_bindings"]])
    plates=[]
    for i,(slide,p) in enumerate(zip(actual["pages"],plan["pages"])):
        ensure(len(set(s["id"] for s in slide["shapes"]))==len(slide["shapes"]),"duplicate shape ID")
        if mode=="build":
            issues.extend(revision.overlaps(slide,edits[i]["keep_clear"],p.get("allow_overlap",[])))
            for item,change in zip(p["items"],edits[i]["changes"]):
                if item["kind"]!="paper_figure":continue
                target=next(v for v in slide["shapes"] if v["id"]==change["id"])
                ensure(target["image"]==change["image"] and not any(target["crop"]),"changed image or additional crop")
                ensure(any((base/a["file"]).resolve()==(base/item["file"]).resolve() and a["page"]==item["page"]
                           for a in p["sources"]),"figure page not cited")
                plates.append(dict(slide=i+1,id=change["id"],claim=p["claim"],source_sha256=sha(base/item["file"]),
                    picture_sha256=target["image"],frame=target["box"],figure=item))
        if "layout" in p:
            want=next(l for l in expected["layouts"] if l["master"]==p.get("master",0) and l["index"]==p["layout"])
            ensure(slide["layout"]==want["part"],"wrong layout")
        if mode=="edit":
            before=initial["pages"][i]
            targets={op["id"] for op in p.get("edits",[])}
            rest=lambda page:[s for s in page["shapes"] if s["id"] not in targets]
            ensure(rest(before)==rest(slide),"untargeted object changed")
            ensure(slide["hidden"]==before["hidden"] and slide["layout"]==before["layout"],"slide metadata changed")
            for change in reversed(edits[i]["changes"]):
                key=change["before"]["id"]
                if key not in targets:
                    continue
                targets.remove(key)
                actual_shape=by_id(saved.slides[i],key)
                ensure(info(actual_shape)==change["after"],"saved object differs from edit")
                if "xlsx_sha256" in change:
                    book=actual_shape.chart.part.chart_workbook.xlsx_part.blob
                    ensure(hashlib.sha256(book).hexdigest()==change["xlsx_sha256"],"saved workbook drift")
            if "notes" in p:
                ensure(slide["notes"]==p["notes"],"saved notes differ from plan")
            if "notes" not in p:
                ensure(before["notes"]==slide["notes"],"notes changed")
        if mode=="transfer":
            issues.extend(revision.overlaps(slide,[],p.get("allow_overlap",[])))
            ensure(slide["notes"]==initial["pages"][i]["notes"],"notes lost")
            ensure(slide["hidden"]==initial["pages"][i]["hidden"],"hidden slide status lost")
            positions={v["id"]:v.get("box") for v in slide["shapes"]}
            for move in edits[i]["changes"]:
                b=positions[move["target_id"]]
                if not b:continue
                for zone in edits[i]["keep_clear"]:
                    a=zone["box"]
                    overlap=math.prod(max(0,min(a[j]+a[j+2],b[j]+b[j+2])-max(a[j],b[j])) for j in range(2))
                    if overlap>.001:
                        issues.append([i+1,move["target_id"],"protected template region",zone["name"],round(overlap,4)])
        for s in slide["shapes"]:
            if s["box"]:
                x,y,w,h=s["box"]
                if min(x,y)<-.015 or x+w>actual["size"][0]+.015 or y+h>actual["size"][1]+.015:
                    issues.append([i+1,s["id"],"object outside slide"])
    tracked=[dict(slide=i,**f) for i,(page,slide) in enumerate(zip(plan["pages"],actual["pages"]),1)
             for f in citations(page,slide)]
    issues.extend([v["slide"],v["object"],"cited value conflicts: "+v["label"]]
                  for v in tracked if v["status"]=="conflict")
    bindings=[dict(slide=i,**v) for i,(p,s) in enumerate(zip(plan["pages"],actual["pages"]),1)
             for v in evaluate(p,s,base=base)]
    issues.extend([v["slide"],v["object"],v["reason"],v.get("group","")]
                  for v in bindings if v["status"]=="conflict")
    previous=stale(initial["pages"],actual["pages"]) if mode=="edit" else []
    for v in previous:
        kept=plan["pages"][v["slide"]-1].get("keep_previous",[])
        reasons=[k["reason"] for k in kept if k.get("object")==v["object"] and
                 k.get("excerpt")==v["excerpt"] and str(k.get("old"))==v["old"]
                 and isinstance(k.get("reason"),str) and k["reason"].strip()]
        if v.get("unchanged_identifier"):
            v["retained_because"]="Unchanged identifier in original object: "+v["unchanged_identifier"]
        elif reasons:
            v["retained_because"]=reasons[0]
        else:
            issues.append([v["slide"],v["object"],"check previous value "+v["old"]+" in "+v["excerpt"]])
    issues.extend(workbook_review(saved))
    from intervals import inspect as interval_report
    intervals=interval_report(saved,plan)
    from chart_check import inspect as native_charts
    charts=native_charts(saved,plan)
    from observations import review as review_science
    for i,(page,native) in enumerate(zip(plan["pages"],actual["pages"]),1):
        issues.extend([i,reason] for reason in review_science(page,native))
    from workorder import completion
    missing,scope=completion(plan,base,actual["pages"],edits)
    issues.extend(missing)
    pacing=[]
    for n,(page,slide) in enumerate(zip(plan["pages"],actual["pages"]),1):
        pacing.append(speaking_time(n,page["seconds"],slide["notes"],mode!="build" and "notes" not in page))
    save(out/"evidence-check.json",dict(scope_check=scope,intervals=intervals,charts=charts,statements=tracked,bindings=bindings,figures=plates,pacing=pacing,previous_values=previous,
            unresolved=[f for f in tracked if f["status"]!="match"],flags=issues,
            scope="Single-plot category references. Check uncertain PDF cells, conditions, units and formula dependencies."))
    save(out/"audit.json",dict(mode=mode,audience=plan["audience"],seconds=plan["seconds"],evidence=anchors,
                               plan_hash=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest(),
                               template_sha256=sha(template),input_sha256=sha(source) if source else None,
                               output_sha256=sha(file),changes=edits,exceptions=issues,slides=actual["pages"]))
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
