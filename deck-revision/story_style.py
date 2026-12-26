"""Editable paragraph hierarchy and data tables inside real layout slots."""
from copy import deepcopy
from math import ceil
from unicodedata import east_asian_width
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR, MSO_AUTO_SIZE
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt


def width(text):
    """Approximate ems for planning only. Do not substitute this for inspecting the PDF."""
    return sum(1 if east_asian_width(c) in "WF" else .32 if c in " ilI.," else
               .86 if c in "WM" else .66 if c.isupper() else .57 for c in str(text))


def fit_title(text,box):
    return max(22,min(32,int((box[2]*72-16)/max(1,width(text)*1.05)),int(box[3]*50)))


def paragraphs(item,box):
    """Convert roles to real paragraphs before generation so text stays in the plan."""
    parts=[]
    def push(key,value):
        if not isinstance(value,str):raise ValueError("use short strings for "+key)
        parts.extend((key,line) for line in value.splitlines() if line.strip())
    for key in ("kicker","lead"):
        if key in item:push(key,item[key])
    text=item.get("text",[])
    for line in text if isinstance(text,list) else [text]:
        push("text",line.get("text") if isinstance(line,dict) else line)
    if "cite" in item:push("cite",item["cite"])
    if not parts:raise ValueError("empty panel")
    available=max(1,box[2]*72-18)
    body=item.get("pt",20)
    lead=max((width(t) for k,t in parts if k=="lead"),default=1)
    # Keep a short reading on one line and bound automatic shrinking of main text.
    def sizes(pt):
        return dict(kicker=14,lead=item.get("lead_pt",max(pt+4,min(36,int(available/max(1,lead*1.06))))),
                    text=pt,cite=13)
    def estimate(pt):
        pts=sizes(pt)
        return sum(ceil(width(t)*pts[k]/available)*pts[k]*1.32+10 for k,t in parts)
    if "pt" not in item:
        while body>16 and estimate(body)>box[3]*72-12:body-=1
    item["text"]=[t for k,t in parts]
    item["story_style"]="text"
    item["roles"]=[k for k,t in parts]
    item["sizes"]=sizes(body)
    item["spacing"]=max(3,min(15,(box[3]*72-12-estimate(body))/len(parts)+8))
    used=estimate(body)+len(parts)*(item["spacing"]-10)
    item["top_pt"]=round(max(0,(box[3]*72-used)*.36),2)


def _color(color,accent):
    if accent:color.rgb=RGBColor.from_string(accent)
    else:color.theme_color=MSO_THEME_COLOR.ACCENT_1


def _text(shape,item):
    tf=shape.text_frame
    tf.auto_size=MSO_AUTO_SIZE.NONE
    tf.word_wrap=True
    tf.vertical_anchor=MSO_ANCHOR.TOP
    tf.margin_top=Pt(item["top_pt"])
    for p,k in zip(tf.paragraphs,item["roles"]):
        # Reset the inherited bullet and hanging indent without replacing template fonts.
        pr=p._p.get_or_add_pPr()
        pr.set("marL","0")
        pr.set("indent","0")
        for child in list(pr):
            if child.tag.split("}")[-1].startswith("bu"):pr.remove(child)
        pr.insert_element_before(OxmlElement("a:buNone"),"a:tabLst","a:defRPr","a:extLst")
        p.alignment=PP_ALIGN.LEFT
        p.space_before=Pt(0)
        p.space_after=Pt(item["spacing"] if k!="cite" else 0)
        p.line_spacing=1.1
        p.font.size=Pt(item["sizes"][k])
        p.font.bold=k in ("lead","kicker")
        if k=="lead":_color(p.font.color,item.get("accent"))


def _table(shape,item):
    table=shape.table
    data=item["rows"]
    rows,cols=len(data),len(data[0])
    target=item.get("focus")
    if target is not None and not (isinstance(target,(list,tuple)) and len(target)==2 and
            all(type(i)==int and 0<=i<n for i,n in zip(target,(rows,cols)))):
        raise ValueError("focus must identify one table cell [row,column], zero-based")
    highlights={}
    for r,c,color in item.get("highlights",[]):
        if not (type(r)==type(c)==int and 0<=r<rows and 0<=c<cols):
            raise ValueError("highlight index outside table")
        highlights[r,c]=color
    headings=set(item.get("heading_rows",[]))
    if any(type(i)!=int or not 0<=i<rows for i in headings):raise ValueError("heading row outside table")
    for r in headings:
        if any(str(x).strip() for x in data[r][1:]):raise ValueError("heading row must contain only a first cell")
        if cols>1:table.cell(r,0).merge(table.cell(r,cols-1))
    extent=shape.width/12700
    # Weight by actual longest label, cap a long prose column's share. Leave a cell gutter.
    weights=[max(2.5,min(16,max((width(t) for i,t in enumerate(col) if i not in headings),default=1))) for col in zip(*data)]
    if item.get("equal_columns"):weights=[max(weights)]*cols
    scale=max(0,extent-9*cols)/sum(weights)
    pt=item.get("pt",max(14,min(20,int(scale*.95))))
    targets=[9+v*scale for v in weights]
    if item.get("journal") and not item.get("equal_columns") and len(data)>1:
        # Use excess header width to avoid an isolated final glyph in a body cell.
        # Limit a transfer to a fraction of the column. Never resize the whole table.
        import re
        minimum=[]
        for j,col_data in enumerate(zip(*data)):
            label=max(width(x) for x in re.split(r"\s+(?=[(（])|\n",str(col_data[0])))
            need=max([label]+[width(str(x)) for i,x in enumerate(col_data) if i and i not in headings])
            minimum.append(min(10+1.06*pt*need,1.17*targets[j]))
        spare=[max(0,min(v*.14,v-m)) for v,m in zip(targets,minimum)]
        want=[max(0,m-v) for v,m in zip(targets,minimum)]
        take=min(sum(spare),sum(want))
        if take>0:
            targets=[v+take*(w/sum(want)-s/sum(spare)) for v,w,s in zip(targets,want,spare)]
    remaining=shape.width
    for j,col in enumerate(table.columns):
        col.width=Pt(targets[j]) if j<cols-1 else remaining
        remaining-=col.width
    height=shape.height
    desired=[max(1,max(ceil(width(c)*pt/max(1,table.columns[j].width/12700-8))
                       for j,c in enumerate(row)))*pt*1.32+pt*.95 for row in data]
    for r in headings:desired[r]=pt*1.9
    ratio=min(1.3,height/12700/sum(desired))
    for i,row in enumerate(table.rows):row.height=Pt(desired[i]*ratio)
    shape.top+=round((height-shape.height)*.39)
    for i,row in enumerate(table.rows):
        for j,cell in enumerate(row.cells):
            mark=(target is not None and (i,j)==tuple(target)) or (i,j) in highlights
            if cell.is_spanned:continue
            cell.margin_left=cell.margin_right=Pt(3)
            cell.margin_top=cell.margin_bottom=Pt(2)
            cell.vertical_anchor=MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if i==0 or mark or i in headings:_color(cell.fill.fore_color,highlights.get((i,j),item.get("accent")))
            else:cell.fill.fore_color.rgb=RGBColor.from_string("EEF3F6" if i%2 else "F8FAFC")
            for para in cell.text_frame.paragraphs:
                para.alignment=PP_ALIGN.CENTER
                para.font.bold=i==0 or mark or i in headings
                para.font.size=Pt(pt)
                para.font.color.rgb=RGBColor.from_string("FFFFFF" if i==0 or mark or i in headings else "1D2E3D")


def trend(chart,item):
    """Unsmoothed native series. Respect source order, distinguish lines without relying on color."""
    from pptx.enum.chart import XL_MARKER_STYLE,XL_LEGEND_POSITION
    if "y_scale" in item:
        lo,hi,step=item["y_scale"]
        vals=[v for _,row in item["series"] for v in row if v is not None]
        if not (hi>lo and 0<step<=hi-lo and vals and lo<=min(vals) and max(vals)<=hi):
            raise ValueError("line axis would conceal data, check y_scale")
        y=chart.value_axis
        y.minimum_scale=lo
        y.maximum_scale=hi
        y.major_unit=step
    if chart.has_legend:
        chart.legend.position=XL_LEGEND_POSITION.TOP
        chart.legend.include_in_layout=False
        chart.legend.font.size=Pt(15)
        chart.legend.font.bold=True
    colors=item.get("colors",["166C74","AB4A24","6450A1","3D5C90"])
    markers=[XL_MARKER_STYLE.CIRCLE,XL_MARKER_STYLE.SQUARE,XL_MARKER_STYLE.DIAMOND,XL_MARKER_STYLE.TRIANGLE]
    for k,s in enumerate(chart.series):
        s.smooth=False
        s.format.line.width=Pt(2.6)
        color=RGBColor.from_string(colors[k%len(colors)])
        s.format.line.color.rgb=color
        s.marker.style=markers[k%len(markers)]
        s.marker.size=8
        s.marker.format.fill.solid()
        s.marker.format.fill.fore_color.rgb=color
        s.marker.format.line.color.rgb=color
    for axis in (chart.category_axis,chart.value_axis):
        if axis.has_title:
            for p in axis.axis_title.text_frame.paragraphs:
                p.font.size=Pt(14)
                p.font.bold=True


def style(shape,item):
    if item["story_style"]=="text":
        _text(shape,item)
        return
    # add_table/add_chart/add_picture generate free shapes. Reattach the real slot
    # descriptor exactly as insert_table/insert_chart do for typed placeholders.
    if "slot" in item and not shape.is_placeholder:
        source=shape.part.slide_layout.placeholders.get(idx=item["slot"])
        if source is None:raise ValueError("layout placeholder no longer available")
        ph=source._element.find(".//"+qn("p:ph"))
        shape._element._nvXxPr.nvPr._insert_ph(deepcopy(ph))
    if item["story_style"]=="table":_table(shape,item)
