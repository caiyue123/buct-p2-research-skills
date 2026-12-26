"""Native template, evidence and slide tooling. Coordinates are inches. Slide numbers start at 1."""
from pathlib import Path
from copy import deepcopy
import flow,facts,theme,scene
import argparse
import hashlib
import re
import math
import io,logging,unicodedata,functools
import json
from zipfile import ZipFile
from collections import Counter
import native
from pptx import Presentation
from pptx.util import Inches,Pt
from pptx.enum.shapes import MSO_SHAPE_TYPE as ST
from pptx.enum.chart import XL_CHART_TYPE
from pptx.chart.data import CategoryChartData
from pptx.oxml.ns import qn
from PIL import Image
import slide_guard
from evidence import citations,stale,workbook_review


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def save(p,d):
    Path(p).write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")


_LIGATURES=str.maketrans({chr(i):unicodedata.normalize('NFKC',chr(i)) for i in range(0xfb00,0xfb07)})
def norm(text):
    # Normalize typographic ligatures without conflating subscripts, powers, signs or digits.
    return "".join(str(text).translate(_LIGATURES).split()).replace("\u00ad","")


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


def info(s,features=False):
    v=dict(id=s.shape_id,name=s.name,box=box(s),type=str(s.shape_type))
    if s.is_placeholder:
        v.update(slot=s.placeholder_format.idx,placeholder=str(s.placeholder_format.type))
    if s.has_text_frame:
        v["text"]=s.text
        sizes=[p.font.size for p in s.text_frame.paragraphs if p.font.size is not None]
        if not sizes:sizes=[r.font.size for p in s.text_frame.paragraphs for r in p.runs if r.font.size is not None]
        if sizes:v["base_pt"]=max(sizes).pt
        if features and any(p.font.bold or any(r.font.bold for r in p.runs if r.text.strip()) for p in s.text_frame.paragraphs):
            v["strong"]=True
        v["scripts"]=[[i,j,run.text,run._r.rPr.get("baseline")]
          for i,paragraph in enumerate(s.text_frame.paragraphs) for j,run in enumerate(paragraph.runs)
          if run._r.rPr is not None and run._r.rPr.get("baseline") not in (None,"0")]
    if s.has_table:
        v["table"]=[[c.text for c in r.cells] for r in s.table.rows]
        if features:
            v["columns"]=[col.width/914400 for col in s.table.columns]
            if any(c.is_spanned or c.is_merge_origin for row in s.table.rows for c in row.cells):
                v["merged_cells"]=True
        v["grid_size"]=[sum(c.width for c in s.table.columns)/914400,sum(r.height for r in s.table.rows)/914400]
    if s.has_chart:
        chart=s.chart
        if any(True for _ in chart._element.iter(qn("c:dTable"))):v['chart_table']=True
        if (v.get('chart_table') and chart.has_legend and chart._element.find('./{*}chart/{*}plotArea/{*}lineChart') is not None and
            chart._element.xpath('./c:chart/c:legend/c:legendPos[@val="b"]') and
            chart._element.xpath('./c:chart/c:plotArea/c:dTable/c:showKeys[@val="0" or @val="false"]')):
            v['bottom_line_legend']=True
        import column_labels
        if column_labels.detect(chart):v['inside_columns']=True
        v["show_values"]=any(n.get("val","1") in ("1","true") for n in chart._element.iter(qn("c:showVal")))
        try:
            if chart.value_axis.has_title:
                v["axis_label"]=chart.value_axis.axis_title.text_frame.text
        except (ValueError,AttributeError):
            pass
        v["chart"]={"type":str(chart.chart_type),"series":[[t.name,list(t.values)] for t in chart.series]}
        if chart.plots and hasattr(chart.plots[0],"categories"):
            v["chart"]["categories"]=[str(x.label) for x in chart.plots[0].categories]
        if chart._element.xpath('.//c:lineChart/c:ser/c:dLbls/c:dLbl/c:dLblPos[@val="l" or @val="r"]'):
            v['side_annotations']=True
        if v.get('chart_table') or v.get('show_values'):
            from plot_values import profile
            form=profile(chart)
            if form and not form['plain']:v['plot_number_format']=form['format']
        if v.get('show_values') and len(chart.series)>1:
            import cluster_check
            regular=cluster_check.standard(chart,v)
            if regular:v['regular_cluster']=regular
    if s._element.tag==qn("p:pic"):
        v["crop"]=[s.crop_left,s.crop_top,s.crop_right,s.crop_bottom]
        v["image"]=hashlib.sha256(s.image.blob).hexdigest()
    if s.rotation:
        v["rotation"]=s.rotation
    if s.shape_type==ST.AUTO_SHAPE:
        g=s._element.find(".//{*}prstGeom")
        if g is not None:v["geometry"]=g.get("prst")
    if native.signature(s._element):
        v["equations"]=native.signature(s._element)
        v["math_text"]=native.math_values(s._element)
    if native.empty(s):v["empty_placeholder"]=True
    if s.shape_type==ST.GROUP:
        v["children"]=[info(t) for t in s.shapes]
    return v


def notes(s):
    if s.has_notes_slide and s.notes_slide.notes_text_frame is not None:
        return s.notes_slide.notes_text_frame.text
    return ""


def layout_slots(layout,brief=False):
    """Only expose unambiguous indices as automatic candidates. Some ODP exports omit idx on both title and body."""
    # Reading paragraph.font can create empty XML nodes. Never query it on a live layout.
    all_slots=[dict(id=s.shape_id,slot=s.placeholder_format.idx,placeholder=str(s.placeholder_format.type),box=box(s))
               if brief else info(s) for s in layout.placeholders]
    collisions={}
    for number,count in Counter(s["slot"] for s in all_slots).items():
        if count<2:continue
        group=[s for s in all_slots if s["slot"]==number]
        titles=[s for s in group if s["placeholder"].split(" ")[0] in ("TITLE","CENTER_TITLE") and s["box"]]
        keep=titles[0] if len(titles)==1 else None
        collisions[number]=dict(index=number,roles=[s["placeholder"] for s in group],
            ids=[s["id"] for s in group],selected_title=keep["id"] if keep else None)
    safe=[s for s in all_slots if s["slot"] not in collisions or collisions[s["slot"]]["selected_title"]==s["id"]]
    return dict(slots=safe,**({"repeated_indices":list(collisions.values())} if collisions else {}))


def blank_on(pres,layout,used):
    """Remove ambiguous *empty clones* only on a new slide. Never renumber parts of a target template."""
    slide=pres.slides.add_slide(layout)
    counts=Counter(p.placeholder_format.idx for p in layout.placeholders)
    if not any(i>1 for i in counts.values()):return slide
    chosen=layout_slots(layout,brief=True)
    conflicts={e["index"]:e for e in chosen["repeated_indices"]}
    safe={s["slot"]:s for s in chosen["slots"]}
    for idx in used:
        ensure(idx not in conflicts or idx in safe,
               f"ambiguous template placeholder {idx}: select a different layout or an allowed free frame")
    for p in list(slide.placeholders):
        idx=p.placeholder_format.idx
        if idx not in conflicts:continue
        if idx in safe and str(p.placeholder_format.type)==safe[idx]["placeholder"]:
            # python-pptx resolves inherited geometry by index. Make the intended title bounds explicit.
            p.left,p.top,p.width,p.height=[Inches(x) for x in safe[idx]["box"]]
            continue
        ensure(not p.has_text_frame or not p.text.strip(),"refuse to remove content from duplicate placeholder")
        p._element.getparent().remove(p._element)
    current=[s.placeholder_format.idx for s in slide.placeholders]
    ensure(len(current)==len(set(current)),"unresolved duplicate placeholders")
    return slide


def inventory(path,features=False,credits=False):
    pres=Presentation(str(path))
    pages=[dict(page=i,layout=str(slide.slide_layout.part.partname),shapes=[info(s,features) for s in slide.shapes],notes=notes(slide),
                hidden=slide._element.get("show") in ("0","false"))
           for i,slide in enumerate(pres.slides,1)]
    if credits:
        import inherited
        for slide,page in zip(pres.slides,pages):
            records=[meta for _,_,meta in inherited.collect(slide)]
            if records:page['inherited_text']=records
    def upright(layout):
        return any(e.get('orient')=='vert' or e.get('vert') not in (None,'horz') for s in layout.placeholders for e in s._element.iter())
    layouts=[dict(master=i,index=j,name=l.name,part=str(l.part.partname),vertical=upright(l),**layout_slots(l))
             for i,m in enumerate(pres.slide_masters) for j,l in enumerate(m.slide_layouts)]
    return dict(file_sha256=sha(path),size=[pres.slide_width/914400,pres.slide_height/914400],
                layouts=layouts,pages=pages,template_parts=master(path))


def extract(path):
    path=Path(path)
    return list(_extract(path.resolve(),sha(path)))

@functools.lru_cache(maxsize=8)
def _extract(path,digest):
    if path.suffix.lower()==".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz
            with fitz.open(path) as doc:
                return [page.get_text() for page in doc]
        # Repeated pypdf messages may include entire embedded font dictionaries.
        class FontNotice(logging.Filter):
            def filter(self,rec):
                if 'fontTools is required' in rec.getMessage():
                    rec.msg='PDF font decoding is approximate without fontTools. Verify symbol and ligature extraction.'
                    rec.args=()
                    if self.seen:return False
                    self.seen=True
                return True
        notice=FontNotice()
        notice.seen=False
        loggers=[logging.getLogger(k) for k in ('pypdf._cmap','pypdf._font','pypdf._codecs','pypdf._page','pypdf._text_extraction._layout_mode._font')]
        for log in loggers:log.addFilter(notice)
        try:return [p.extract_text() or "" for p in PdfReader(path).pages]
        finally:
            for log in loggers:log.removeFilter(notice)
    if path.suffix.lower()=='.pptx':
        doc=inventory(path)
        return ['\n'.join([*[s.get('text','') or '\n'.join(' '.join(c for c in r) for r in s.get('table',[]))
                              for s in page['shapes']], page['notes']]) for page in doc['pages']]
    return [path.read_text(encoding="utf-8-sig")]


def evidence(plan,base,contexts=None):
    docs={}
    checks=[]
    pages=plan["pages"]
    ensure(pages and len(pages)==plan["count"],"page count mismatch")
    ensure(all(type(p["seconds"]) is int and p["seconds"]>0 for p in pages),"nonpositive time")
    ensure(sum(p["seconds"] for p in pages)==plan["seconds"],"duration mismatch")
    for n,p in enumerate(pages,1):
        ensure(p["claim"].strip() and p["sources"],f"no claim or source on {n}")
        if contexts is not None:contexts.append([])
        for a in p["sources"]:
            path=base/a["file"]
            if path not in docs:
                docs[path]=extract(path)
            page=a["page"]
            ensure(1<=page<=len(docs[path]) and norm(a["quote"]) and norm(a["quote"]) in norm(docs[path][page-1]),
                   f"missing exact evidence anchor on slide {n}: {path.name} p.{page}")
            if contexts is not None:contexts[-1].append(docs[path][page-1])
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
        rect=item.get("box") or box(s)
        ensure(rect is not None,"unresolved placeholder")
        s._element.getparent().remove(s._element)
    else:
        rect=item["box"]
    ensure(len(rect)==4 and (min(rect[2:])>0 or (item.get('connector') and min(rect[2:])>=0
           and max(rect[2:])>0)),"invalid target rectangle")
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


def add(slide,item,base,record=None):
    kind=item["kind"]
    if kind=="slide_number":
        import template_fields
        return template_fields.create(slide,item)
    ph=None
    if kind!="text" and "slot" in item:
        ph=deepcopy(slot(slide,item["slot"])._element.find("./*/{*}nvPr/{*}ph"))
    if kind=="text" and "slot" in item:
        s=fill(slot(slide,item["slot"]),item["text"])
        if "box" in item:
            s.left,s.top,s.width,s.height=[Inches(v) for v in item["box"]]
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
                    c=s.table.cell(i,j)
                    c.text=str(val)
                    if item.get("reading_style"):
                        from pptx.enum.text import MSO_ANCHOR,PP_ALIGN
                        from pptx.dml.color import RGBColor
                        from pptx.enum.dml import MSO_THEME_COLOR
                        c.fill.solid()
                        if i==0:c.fill.fore_color.theme_color=MSO_THEME_COLOR.DARK_2
                        else:c.fill.fore_color.rgb=RGBColor.from_string("F0F4F7" if i%2 else "FFFFFF")
                        c.margin_bottom=c.margin_top=Pt(2)
                        c.vertical_anchor=MSO_ANCHOR.MIDDLE
                        for p in c.text_frame.paragraphs:
                            p.font.size=Pt(item.get("pt",16))
                            p.font.bold=not i or not j
                            p.font.color.rgb=RGBColor.from_string("FFFFFF" if not i else "1D3447")
                            p.alignment=PP_ALIGN.CENTER if j else PP_ALIGN.LEFT
            if "weights" in item:
                weights=item["weights"]
                ensure(len(weights)==len(rows[0]) and min(weights)>0,"check column weights")
                for col,weight in zip(s.table.columns,weights):col.width=round(w*weight/sum(weights))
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
                profile=theme.profile(slide.slide_layout)
                if not item.get('use_band',True):profile['band']=None
                style=theme.plot_style(profile,[v/914400 for v in (x,y,w,h)])
                theme.chart_canvas(chart,style)
                palette=item.get('colors') or style['colors']
                tone_keys=(item.get('plot_text') or {}).get('tone_keys') if not item.get('colors') else None
                if tone_keys:
                    import journal
                    bank=journal.tones(style)
                    palette=[bank[k%len(bank)] for k in tone_keys]
                inside=False
                if chart.has_legend:
                    from pptx.enum.chart import XL_LEGEND_POSITION
                    chart.legend.position=XL_LEGEND_POSITION.BOTTOM
                    chart.legend.include_in_layout=False
                    chart.legend.font.size=Pt(14)
                axis=chart.value_axis
                axis.has_major_gridlines=True
                axis.major_gridlines.format.line.color.rgb=RGBColor.from_string(style['grid'])
                axis.major_gridlines.format.line.width=Pt(.7)
                for ax in (axis,chart.category_axis):
                    ax.format.line.color.rgb=RGBColor.from_string(theme.blend(style['base'],style['ink'],.58))
                    ax.tick_labels.font.size=Pt(14)
                    ax.tick_labels.font.color.rgb=RGBColor.from_string(style['ink'])
                if item["chart"]=="line":
                    from pptx.enum.chart import XL_MARKER_STYLE
                    markers=[XL_MARKER_STYLE.CIRCLE,XL_MARKER_STYLE.DIAMOND,XL_MARKER_STYLE.SQUARE,XL_MARKER_STYLE.TRIANGLE]
                    for j,line in enumerate(chart.series):
                        color=RGBColor.from_string(palette[j%len(palette)])
                        line.format.line.color.rgb=color
                        line.format.line.width=Pt(2.3)
                        line.smooth=False
                        line.marker.style=markers[(tone_keys[j] if tone_keys else j)%len(markers)]
                        line.marker.size=7
                        line.marker.format.fill.solid()
                        line.marker.format.fill.fore_color.rgb=color
                        line.marker.format.line.color.rgb=color
                if item["chart"] in ("bar","column"):
                    chart.plots[0].gap_width=105
                    for j,line in enumerate(chart.series):
                        if len(chart.series)==1 and (item.get('vary_colors') or item.get('colors')):
                            marks=list(enumerate(line.points))
                        else:
                            marks=[(j,line)]
                        for k,mark in marks:
                            mark.format.fill.solid()
                            mark.format.fill.fore_color.rgb=RGBColor.from_string(palette[k%len(palette)])
                    vals=[v for _,row in item["series"] for v in row if v is not None]
                    if vals and min(vals)>=0:
                        axis.minimum_scale=0
                        inside=(max(vals)>0 and min(vals)/max(vals)>.36 and
                                all(theme.ratio(c,'FFFFFF')>=4.5 for c in palette))
                        if item.get('labels') and not inside and max(vals)>0:
                            axis.maximum_scale=max(vals)*1.23
            if item.get('pair_axis'):
                import paired_chart
                paired_chart.style(s.chart,item,style)
                inside=False
            if item.get("labels"):
                plot=s.chart.plots[0]
                plot.has_data_labels=True
                plot.data_labels.show_value=True
                plot.data_labels.font.size=Pt(14)
                if item.get("reading_style") and item["chart"] in ("bar","column"):
                    from pptx.enum.chart import XL_DATA_LABEL_POSITION
                    plot.data_labels.position=(XL_DATA_LABEL_POSITION.INSIDE_END if inside else XL_DATA_LABEL_POSITION.OUTSIDE_END)
                    plot.data_labels.font.bold=True
                    plot.data_labels.font.color.rgb=RGBColor.from_string("FFFFFF" if inside else style["ink"])
                if item.get("number_format"):
                    plot.data_labels.number_format=item["number_format"]
            if "unit" in item:
                s.chart.value_axis.has_title=True
                text=s.chart.value_axis.axis_title.text_frame
                text.text=item["unit"]
                if item.get('reading_style'):
                    for p in text.paragraphs:
                        for f in [p.font,*[r.font for r in p.runs]]:
                            f.color.rgb=RGBColor.from_string(style['ink'])
                            f.size=Pt(14)
        else:
            raise ValueError("unsupported object "+kind)
    if kind=="text" and "slot" in item and "pt" in item:
        for para in s.text_frame.paragraphs:
            para.font.size=Pt(float(item["pt"]))
    if ph is not None:
        nv=s._element.find("./*/{*}nvPr")
        if nv is not None:nv.insert(0,ph)
    if item.get("compact") and kind=="text":
        tf=s.text_frame
        tf.margin_top=tf.margin_bottom=Pt(0)
        tf.margin_left=tf.margin_right=Pt(1)
        from pptx.enum.text import MSO_AUTO_SIZE
        tf.auto_size=MSO_AUTO_SIZE.NONE
        for par in tf.paragraphs:
            par.space_after=par.space_before=Pt(0)
            par.line_spacing=1.0
            if item.get("accent"):
                from pptx.enum.dml import MSO_THEME_COLOR
                par.font.color.theme_color=MSO_THEME_COLOR.ACCENT_1
            if "bold" in item:par.font.bold=item["bold"]
            if "color" in item:
                from pptx.dml.color import RGBColor
                par.font.color.rgb=RGBColor.from_string(item["color"])
    if kind=="text":
        theme.text_style(s,item)
        if item.get('emphasis'):
            import typography
            typography.accent(s,item)
    if kind=="table":
        theme.table_style(s,item,True)
        if item.get("table_extrema"):
            import source_table
            source_table.emphasize(s,item)
    if kind=='chart' and item.get('plot_text'):
        import plot_type
        report=plot_type.improve(s,item)
        if report and item.get('reading_style') and item['plot_text'].get('tone_keys'):
            import journal
            journal.chart_paper(s.chart,report,style,item)
            report['series_colours']=[n.get('val') for n in s.chart._element.findall('.//{*}ser/{*}spPr//{*}srgbClr')]
        if record is not None and report:record['chart_typography']=report
    if "name" in item:
        s.name=item["name"]
    return s


def by_id(slide,num):
    found=[s for s in slide.shapes if s.shape_id==num]
    ensure(len(found)==1,"missing or ambiguous shape id "+str(num))
    return found[0]


def edit(slide,op):
    s=by_id(slide,op["id"])
    before=info(s)
    if "series" in op:
        ensure(s.has_chart and before["chart"]==op["before"],"chart precondition failed")
        ensure(len(op["series"])==len(s.chart.series),"unexpected series count change")
        s.chart.replace_data(chartdata(op))
    else:
        tf=s.table.cell(*op["cell"]).text_frame if "cell" in op else s.text_frame
        old,new=op["old"],op["new"]
        ensure(old and tf.text.count(old)==1 and old!=new,"expected one nontrivial exact edit")
        hit=False
        for para in tf.paragraphs:
            if old not in para.text:
                continue
            runs=list(para.runs)
            text="".join(r.text for r in runs)
            ensure(text==para.text and old in text,"adapt rich fields and line breaks explicitly")
            start=text.index(old)
            end=start+len(old)
            pos=0
            for run in runs:
                length=len(run.text)
                if pos<end and pos+length>start:
                    run.text=run.text[:max(0,start-pos)]+(new if pos<=start else "")+run.text[max(0,end-pos):]
                pos+=length
            ensure(para.text==text.replace(old,new),"edit drift")
            hit=True
        ensure(hit,"multiline or field edit requires explicit handling")
    return dict(before=before,after=info(s))


def rotate_text(source,target):
    # An angle-only xfrm may drop the inherited position in PowerPoint. Always write
    # both off and ext. Keep the native placeholder and fit the rotated corners in it.
    if target.is_placeholder:
        x,y,w,h=target.left,target.top,target.width,target.height
        sw,sh=source.width,source.height
        ensure(all(v is not None for v in (x,y,w,h,sw,sh)) and min(w,h,sw,sh)>0,"invalid rotated frame")
        _,_,bw,bh=flow.bounds([0,0,sw,sh],source.rotation)
        scale=min(w/bw,h/bh,1.35)
        rw,rh=round(sw*scale),round(sh*scale)
        target.left,target.top=x+(w-rw)//2,y+(h-rh)//2
        target.width,target.height=rw,rh
        from pptx.enum.text import MSO_VERTICAL_ANCHOR
        target.text_frame.vertical_anchor=MSO_VERTICAL_ANCHOR.MIDDLE
    target.rotation=source.rotation


def transplant(slide,source,mapping,base,zones=()):
    old={s.shape_id:s for s in source.shapes}
    ensure(len(old)==len(source.shapes),"duplicate source ID")
    import inherited
    old.update(inherited.resolve(source,mapping))
    needed={str(i) for i,s in old.items() if not native.empty(s)}
    ensure(set(mapping)==needed,"every nonempty source object must have a destination, missing "
           +str(sorted(needed-set(mapping)))+", extra "+str(sorted(set(mapping)-needed)))
    moved=[]
    for k,dest in mapping.items():
        s=old[int(k)]
        report=None
        try:
            if native.is_native(s) or ('scene_scale' in dest and s.shape_type==ST.TEXT_BOX and
                                       not s.is_placeholder and not native.signature(s._element)):
                ph=None
                if "slot" in dest:
                    ph=slot(slide,dest["slot"])._element.find("./*/{*}nvPr/{*}ph")
                bounds=region(slide,dest)
                if dest.get("avoid_reserved"):
                    bounds=slide_guard.fit_region(bounds,zones)
                new=native.clone(s,slide,bounds,ph)
                if 'scene_scale' in dest:
                    scene.rescale(new,dest['scene_scale'])
                    if dest.get('label_goal'):scene.grow_label(new,dest['label_goal'])
                if new.has_table:theme.table_style(new,dest)
                if new.has_chart and dest.get('plot_text'):
                    import plot_type
                    report=plot_type.improve(new,dest)
            elif s.has_text_frame and (s.shape_type==ST.TEXT_BOX or s.is_placeholder):
                lines=[dict(text=p.text,level=p.level) for p in s.text_frame.paragraphs]
                params=dict(dest,kind="text",text=lines)
                params.pop('emphasis',None)
                new=add(slide,params,base)
                native.text_into(s,new)
                if dest.get("bold"):
                    for par in new.text_frame.paragraphs:
                        for run in par.runs:run.font.bold=True
                if dest.get('attribution_pt'):
                    for run in new.text_frame.paragraphs[-1].runs:run.font.bold=False
                if dest.get('emphasis'):
                    import typography
                    typography.accent(new,dest)
                if s.rotation:rotate_text(s,new)
            else:
                raise ValueError("unsupported object "+str(s.shape_type)+" requires a native adapter")
            ensure(native.content(info(s))==native.content(info(new)),"content changed in transfer")
        except Exception as ex:
            raise ValueError(f"source object {k} ({s.name}): {ex}") from ex
        moved.append(dict(source_id=int(k),target_id=new.shape_id,destination=dest,actual_box=box(new),
                          bound_slot=new.placeholder_format.idx if new.is_placeholder else None))
        if report:moved[-1]['chart_typography']=report
    scene.reconnect(slide,moved)
    return moved


def _fingerprint(plan,n,source,template,anchors):
    key=[sha(source),sha(template),plan.get("case_id"),plan["pages"][:n],
         [e for e in anchors if e["slide"]<=n]]
    return hashlib.sha256(json.dumps(key,sort_keys=True).encode()).hexdigest()


def checkpoint_replace(source,target):
    # Checkpoints stay atomic. Retry brief Windows sharing conflicts only, never an unrelated error.
    import time,os
    for delay in (.04,.09,.18,.36,.72,None):
        try:
            source.replace(target)
            return
        except PermissionError as exc:
            if os.name!='nt' or getattr(exc,'winerror',None) not in (5,32,33) or delay is None:raise
            time.sleep(delay)

def migrate(plan,base,source,template,anchors,pres,original,out,resume):
    """Commit only complete, verified page prefixes. Resume always goes into a fresh output."""
    edits=[]
    if resume is not None:
        state=load(resume/"checkpoint.json")
        n=len(state["changes"])
        saved=resume/"partial.pptx"
        ensure(0<n<=plan["count"] and sha(saved)==state["sha256"] and
               state["prefix"]==_fingerprint(plan,n,source,template,anchors),"stale checkpoint")
        pres=Presentation(str(saved))
        ensure(len(pres.slides)==n,"incomplete checkpoint")
        edits=state["changes"]
    out.mkdir(parents=True,exist_ok=False)
    def checkpoint():
        if not edits:
            return
        tmp=out/"partial.tmp"
        pres.save(str(tmp))
        digest=slide_guard.package(tmp)["sha256"]
        ensure(len(Presentation(str(tmp)).slides)==len(edits),"wrong checkpoint length")
        checkpoint_replace(tmp,out/"partial.pptx")
        save(out/"checkpoint.tmp",dict(status="partial",sha256=digest,changes=edits,
             prefix=_fingerprint(plan,len(edits),source,template,anchors)))
        checkpoint_replace(out/"checkpoint.tmp",out/"checkpoint.json")
    interval=plan.get("checkpoint_every",5)
    ensure(type(interval) is int and interval>=1,"checkpoint_every requires a positive integer")
    for i in range(len(edits),len(plan["pages"])):
        page=plan["pages"][i]
        src=original.slides[i]
        try:
            m,j=page.get("master",0),page["layout"]
            ensure(all(type(x) is int and x>=0 for x in (m,j)),"invalid master or layout")
            layout=pres.slide_masters[m].slide_layouts[j]
            slots=[int(t["slot"]) for t in page["map"].values() if "slot" in t]
            ensure(len(slots)==len(set(slots)),"duplicate slot")
            if page.get('slots_only',plan.get('slots_only')):
                ensure(len(slots)==len(page['map']) and all('box' not in x for x in page['map'].values()),'strict mapping requires native slots only')
            ensure("notes" not in page or page["notes"]==notes(src),"preserve source notes")
            slide=blank_on(pres,layout,slots)
            zones=list(page.get("keep_clear",[]))+slide_guard.protected(slide,pres.slide_width,pres.slide_height)
            if any(el.tag==native.ALT for el in src.shapes._spTree):
                raise ValueError("review top-level AlternateContent before migration")
            moves=transplant(slide,src,page["map"],base,zones)
            number={}
            if opt:=page.get('number_field'):
                import template_fields
                ensure(not page.get('slots_only',plan.get('slots_only')),'extra field in strict transfer')
                ensure(opt.get('text')==str(i+int(pres._element.get('firstSlideNum','1'))),'wrong page number')
                ensure(opt['slot'] not in slots,'duplicate slide number')
                field=template_fields.create(slide,opt)
                pos=box(field)
                ensure(not any(flow.overlap(pos,v['actual_box'])>.001 for v in moves if v.get('actual_box')),'page number overlaps a source object')
                ensure(not any(flow.overlap(pos,z['box'])>.001 and not z.get('band') for z in zones),'page number conflicts with template')
                number['number_field']=dict(id=field.shape_id,slot=opt['slot'],text=field.text,box=pos)
            if page.get('slots_only',plan.get('slots_only')):
                ensure(all(m['bound_slot']==m['destination']['slot'] for m in moves),'strict binding missing')
            if src._element.get("show") is not None:
                slide._element.set("show",src._element.get("show"))
            if src.has_notes_slide and native.signature(src.notes_slide._element):
                raise ValueError("notes contain native math, adapt separately")
            if notes(src):
                slide.notes_slide.notes_text_frame.text=notes(src)
            ensure(sorted(native.signature(src._element))==sorted(native.signature(slide._element)),
                   "unmapped equation, check math containers")
            ensure(notes(src)==notes(slide),"notes mismatch")
            edits.append(dict(page=i+1,changes=moves,notes_supplied="notes" in page,
                              notes_changed=False,keep_clear=zones,**number))
        except Exception as exc:
            while len(pres.slides)>len(edits):
                last=pres.slides._sldIdLst[-1]
                pres.part.drop_rel(last.rId)
                pres.slides._sldIdLst.remove(last)
            save(out/"failure.json",dict(status="partial" if edits else "failed",failed_page=i+1,
                 completed=len(edits),reason=str(exc),next_step="Correct the failing page, resume into a new directory."))
            checkpoint()
            raise ValueError(f"slide {i+1}: {exc}") from exc
        if (i+1)%interval==0 and i+1<len(plan["pages"]):
            checkpoint()
    return pres,edits


def fresh(template):
    pres=Presentation(str(template))
    for x in list(pres.slides._sldIdLst):
        pres.part.drop_rel(x.rId)
        pres.slides._sldIdLst.remove(x)
    return pres


def save_template(pres,file,template):
    """Validate before first creation. Never rename a file over a newly scanned presentation."""
    from tempfile import SpooledTemporaryFile
    from shutil import copyfileobj
    source=master(template)
    with SpooledTemporaryFile(max_size=16*1024*1024) as raw:
        pres.save(raw)
        current=master(raw)
        wrong=[k for k,v in source.items() if current.get(k)!=v]
        ensure(not wrong,"template part differs or missing: "+str(wrong[:4]))
        with ZipFile(template) as a,ZipFile(raw) as b:
            restore={p for p in source if a.read(p)!=b.read(p)}
            with file.open("xb") as stream:
                if not restore:
                    raw.seek(0)
                    copyfileobj(raw,stream,1024*1024)
                else:
                    with ZipFile(stream,"w") as output:
                        for part in b.infolist():
                            name=part.filename
                            output.writestr(part,a.read(name) if name in restore else b.read(part))
    with ZipFile(file) as result,ZipFile(template) as original:
        ensure(all(result.read(name)==original.read(name) for name in source),"template serialization changed")


def make(plan_file,out,resume=None):
    base=plan_file.parent
    plan=load(plan_file)
    mode=plan["mode"]
    ensure(not plan.get("pending_pages"),"resolve pending page mappings first")
    ensure(mode in ("build","edit","transfer"),"invalid mode")
    fact_contexts=[]
    anchors=evidence(plan,base,fact_contexts)
    for page in plan["pages"]:facts.check(page,{"shapes":[],"notes":""})
    template=base/plan["template"]
    source=base/plan["start"] if mode!="build" else None
    original=Presentation(str(source)) if source else None
    if original:
        ensure(len(original.slides)==plan["count"],"starting deck count mismatch")
    pres=original if mode=="edit" else fresh(template)
    initial=inventory(source,credits=mode=='transfer') if source else {}
    if mode=='transfer':
        import inherited
        for pg,p in zip(initial['pages'],plan['pages']):inherited.include(pg,p['map'])
    ensure(resume is None or mode=="transfer","resume requires transfer")
    edits=[]
    if mode=="transfer":
        pres,edits=migrate(plan,base,source,template,anchors,pres,original,out,resume)
    for i,p in enumerate(plan["pages"] if mode!="transfer" else []):
        zones=list(p.get("keep_clear",[]))
        if mode=="edit":
            slide=pres.slides[i]
            changes=[edit(slide,op) for op in p.get("edits",[])]
        else:
            layout=pres.slide_masters[p.get("master",0)].slide_layouts[p["layout"]]
            requested=p["items"]
            slots=[int(t["slot"]) for t in requested if "slot" in t]
            ensure(len(slots)==len(set(slots)),"duplicate slot on page "+str(i+1))
            if p.get('slots_only',plan.get('slots_only')):
                ensure(len(slots)==len(requested) and all('box' not in it for it in requested),'strict build needs only real slots')
            slide=blank_on(pres,layout,slots)
            changes=[]
            for item in requested:
                record={}
                change=info(add(slide,item,base,record))
                changes.append({**change,**record})
        if "notes" in p:
            slide.notes_slide.notes_text_frame.text=p["notes"]
        if mode=="build":
            ensure(notes(slide).strip(),"supply usable speaker notes")
        edits.append(dict(page=i+1,changes=changes,notes_supplied=("notes" in p),
                          notes_changed=(notes(slide)!=(initial["pages"][i]["notes"] if mode=="edit" else "")),
                          keep_clear=zones))
    if mode!="transfer":out.mkdir(parents=True,exist_ok=False)
    file=out/"presentation.pptx"
    if mode=='edit':pres.save(str(file))
    else:save_template(pres,file,template)
    if mode=='build' and any(any(t.get('pair_axis') for t in p['items']) for p in plan['pages']):
        import paired_chart
        readback=Presentation(file)
        for p,slide in zip(plan['pages'],readback.slides,strict=True):paired_chart.check(p['items'],slide)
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
    slide_guard.label_checks(plan)
    plates=[]
    for i,(slide,p) in enumerate(zip(actual["pages"],plan["pages"])):
        ensure(len(set(s["id"] for s in slide["shapes"]))==len(slide["shapes"]),"duplicate shape ID")
        if mode=="build":
            for item,change in zip(p["items"],edits[i]["changes"]):
                if item["kind"]!="paper_figure":continue
                target=next(v for v in slide["shapes"] if v["id"]==change["id"])
                ensure(target["image"]==change["image"] and not any(target["crop"]),"changed image or additional crop")
                ensure(any(a["file"]==item["file"] and a["page"]==item["page"] for a in p["sources"]),"figure page not cited")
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
            if "notes" not in p:
                ensure(before["notes"]==slide["notes"],"notes changed")
        if mode=="transfer":
            ensure(slide["notes"]==initial["pages"][i]["notes"],"notes lost")
            if 'number_field' in p:
                import template_fields
                marker=edits[i]['number_field']
                ph=next(o for o in pres.slides[i].shapes if o.shape_id==marker['id'])
                ensure(template_fields.is_number(ph) and ph.text==marker['text']==p['number_field']['text'] and
                       ph.placeholder_format.idx==p['number_field']['slot'] and box(ph)==marker['box'],'target page number lost')
            ensure(slide["hidden"]==initial["pages"][i]["hidden"],"hidden slide status lost")
            positions={v["id"]:v.get("box") for v in slide["shapes"]}
            for move in edits[i]["changes"]:
                old=next(s for s in initial["pages"][i]["shapes"] if s["id"]==move["source_id"])
                new=next(s for s in slide["shapes"] if s["id"]==move["target_id"])
                ensure(native.content(old)==native.content(new),f"saved slide {i+1} lost object content")
                b=positions[move["target_id"]]
                if not b:continue
                b=flow.bounds(b,new.get("rotation",0))
                for zone in edits[i]["keep_clear"]:
                    a=zone["box"]
                    overlap=math.prod(max(0,min(a[j]+a[j+2],b[j]+b[j+2])-max(a[j],b[j])) for j in range(2))
                    if overlap>.001:
                        issues.append([i+1,move["target_id"],"protected template region",zone["name"],round(overlap,4)])
        for s in slide["shapes"]:
            if s["box"]:
                x,y,w,h=flow.bounds(s["box"],s.get("rotation",0))
                if min(x,y)<-.015 or x+w>actual["size"][0]+.015 or y+h>actual["size"][1]+.015:
                    issues.append([i+1,s["id"],"object outside slide"])
    if mode=="build":
        from itertools import combinations
        for i,(pg,sl) in enumerate(zip(plan["pages"],actual["pages"]),1):
            for item,change in zip(pg["items"],edits[i-1]["changes"]):
                if "slot" in item:
                    actual_item=next(s for s in sl["shapes"] if s["id"]==change["id"])
                    ensure(actual_item.get("slot")==item["slot"],"missing build slot binding")
            shapes=[s for s in sl["shapes"] if not s.get("empty_placeholder") and s.get("box")]
            for a,b in combinations(shapes,2):
                if flow.overlap(a["box"],b["box"])>.005:
                    issues.append([i,a["id"],b["id"],"inspect build overlap"])
            zones=list(pg.get("keep_clear",[]))+slide_guard.protected(pres.slides[i-1],pres.slide_width,pres.slide_height)
            edits[i-1]["keep_clear"]=zones
            for s in shapes:
                for z in zones:
                    if z.get('band') and s.get('placeholder','').startswith('SLIDE_NUMBER'):continue
                    if flow.overlap(s["box"],z["box"])>.001:issues.append([i,s["id"],"protected template region",z["name"]])
    tracked=[dict(slide=i,**f) for i,(page,slide) in enumerate(zip(plan["pages"],actual["pages"]),1)
             for f in [*citations(page,slide),*facts.check(page,slide,fact_contexts[i-1])]]
    issues.extend([v["slide"],v["object"],"cited value conflicts: "+v["label"]]
                  for v in tracked if v["status"]=="conflict")
    previous=stale(initial["pages"],actual["pages"]) if mode=="edit" else []
    issues.extend([v["slide"],v["object"],"check previous value "+v["old"]+" in "+v["excerpt"]] for v in previous)
    issues.extend(workbook_review(pres))
    pacing=[]
    for n,(page,slide) in enumerate(zip(plan["pages"],actual["pages"]),1):
        notes_text=slide["notes"]
        words=len(re.findall(r"[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*",notes_text))
        chars=len(re.findall(r"[\u3400-\u9fff]",notes_text))
        sec=round(60*(words/135+chars/230),1)
        pacing.append(dict(slide=n,budget=page["seconds"],approx_speech_seconds=sec,
                           review_timing=sec>page["seconds"] or sec<.55*page["seconds"]))
    save(out/"evidence-check.json",dict(statements=tracked,summary=facts.summary(tracked),figures=plates,pacing=pacing,previous_values=previous,
            unresolved=[f for f in tracked if f["status"]!="match"],flags=issues,
            scope="Literal associations, row and header candidates, selected same-slide consistency checks and rectangular workbooks. Review ambiguous aliases, units, comparisons and context."))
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
    parser.add_argument("--resume",type=Path,help="previous transfer folder with a validated partial.pptx")
    args=parser.parse_args()
    if args.mode=="make":
        print(make(args.source,args.out,args.resume))
    else:
        save(args.out,inventory(args.source) if args.mode=="inspect" else extract(args.source))
