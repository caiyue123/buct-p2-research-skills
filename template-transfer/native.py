"""Native slide-object transfer. Copy editable OOXML. Never turn a failed object into a snapshot."""
from copy import deepcopy
from hashlib import sha256
from itertools import count
import io
from lxml import etree as ET
from pptx.oxml.ns import qn
from pptx.enum.shapes import MSO_SHAPE_TYPE as ST

MATH="{http://schemas.openxmlformats.org/officeDocument/2006/math}"
REL="{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
MATH_BLOCK="{http://schemas.microsoft.com/office/drawing/2010/main}m"
ALT="{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent"


def signature(element):
    """Prefix-independent comparison, including scripts, operators and limits."""
    def node(e):
        return (e.tag,sorted(e.attrib.items()),e.text or "",[node(k) for k in e])
    return [sha256(repr(node(e)).encode()).hexdigest() for e in element.iter(MATH+"oMath")]


def math_values(element):
    return ["".join(t.text or "" for t in eq.iter(MATH+"t")) for eq in element.iter(MATH+"oMath")]


def empty(shape):
    return (shape.is_placeholder and shape.has_text_frame and not shape.text.strip()
            and not signature(shape._element)
            and not any(x.tag in (qn("a:fld"),ALT) for x in shape._element.iter()))


def text_into(source, target):
    """Keep target paragraph styling and scientific run semantics, including a14:m."""
    if any(e.tag in (qn("a:hlinkClick"),qn("a:hlinkMouseOver"),qn("a:fld"))
           or any(k.startswith(REL) for k in e.attrib) for e in source._element.iter()):
        raise ValueError("field/link requires an explicit native adapter")
    for a,b in zip(source.text_frame.paragraphs,target.text_frame.paragraphs,strict=True):
        b.clear()
        runs=iter(a.runs)
        for child in a._p:
            if child.tag==qn("a:r"):
                old=next(runs)
                new=b.add_run()
                new.text=old.text
                new.font.bold=old.font.bold
                new.font.italic=old.font.italic
                new.font.underline=old.font.underline
                if old._r.rPr is not None:
                    for attr in ("baseline","lang","altLang","strike"):
                        val=old._r.rPr.get(attr)
                        if val is not None:
                            new._r.get_or_add_rPr().set(attr,val)
            elif child.tag==qn("a:br"):
                b.add_line_break()
            elif child.tag==MATH_BLOCK or (child.tag==ALT and signature(child)):
                b._p.insert_element_before(deepcopy(child),"a:endParaRPr")
            elif child.tag not in (qn("a:pPr"),qn("a:endParaRPr")):
                raise ValueError("unrecognized paragraph element "+ET.QName(child).localname)
    if signature(source._element)!=signature(target._element):
        raise ValueError("equation changed in transfer")


def chart_copy(part,slide):
    """Give the target its own chart XML. Retain workbook bytes and the original graph references."""
    from pptx.parts.chart import ChartPart
    from pptx.oxml import parse_xml
    package=slide.part.package
    copy=ChartPart.load(package.next_partname('/ppt/charts/chart%d.xml'),part.content_type,package,part.blob)
    if any(rel.is_external for rel in part.rels.values()):
        raise ValueError('linked chart data requires explicit review')
    targets={}
    for rel in part.rels.values():
        target=rel.target_part
        # A shared .xlsx part can make several otherwise valid charts impossible to open in PowerPoint.
        # Create a byte-for-byte copy, with an independent internal address for each native chart.
        if rel.reltype.endswith('/package') and target.partname.lower().endswith('.xlsx'):
            from pptx.opc.package import Part
            if target.rels:raise ValueError('nested spreadsheet relations require review')
            name=package.next_partname('/ppt/embeddings/Microsoft_Excel_Sheet%d.xlsx')
            value=Part.load(name,target.content_type,package,target.blob)
            if value.blob!=target.blob:raise ValueError('embedded workbook differs')
        else:value=target
        targets[target.partname]=value
    copy.rels.load_from_xml(part.partname.baseURI,parse_xml(part.rels.xml),targets)
    if sorted(copy.rels)!=sorted(part.rels):raise ValueError('chart relationship mismatch')
    return copy

def clone(source,slide,rect,placeholder=None):
    """Transfer one graphic, its in-group connections, and supported relationships."""
    node=deepcopy(source._element)
    for ph in node.findall("./*/{*}nvPr/{*}ph"):
        ph.getparent().remove(ph)
    if placeholder is not None and node.tag in (qn("p:pic"),qn("p:graphicFrame")):
        nv=node.find("./*/{*}nvPr")
        if nv is not None:
            nv.insert(0,deepcopy(placeholder))
    # Assign IDs throughout the group. Only intra-group connectors can be rewired locally.
    ids={}
    fresh=count(slide.shapes._next_shape_id)
    for e in node.iter(qn("p:cNvPr")):
        old=e.get("id")
        if old in ids:
            raise ValueError("duplicate source group identifier")
        ids[old]=str(next(fresh))
        e.set("id",ids[old])
    for e in node.iter():
        if e.tag in (qn("a:stCxn"),qn("a:endCxn")):
            if node.tag==qn('p:cxnSp'):continue # resolve endpoints once all target IDs exist
            if e.get("id") not in ids:
                raise ValueError("cross-object connector needs a page-wide remap")
            e.set("id",ids[e.get("id")])
        if e.tag in (qn("p:oleObj"),qn("a:videoFile"),qn("a:audioFile")):
            raise ValueError("embedded or media object needs a native adapter")
        for key,val in list(e.attrib.items()):
            if not key.startswith(REL):
                continue
            r=source.part.rels[val]
            if r.is_external:
                raise ValueError("external link needs explicit review")
            kind=r.reltype.rsplit("/",1)[-1]
            if kind=="image":
                _,rid=slide.part.get_or_add_image_part(io.BytesIO(r.target_part.blob))
            elif kind=="chart":
                rid=slide.part.relate_to(chart_copy(r.target_part,slide),r.reltype)
            else:
                raise ValueError("unsupported relationship "+kind)
            e.set(key,rid)
    x,y,w,h=rect
    if node.tag in (qn("p:pic"),qn("p:grpSp")):
        if not source.width or not source.height:
            raise ValueError("missing picture or group bounds")
        # Preserve the visible frame ratio and the original crop, not the uncropped raster ratio.
        scale=min(w/source.width,h/source.height)
        nw,nh=round(source.width*scale),round(source.height*scale)
        x,y,w,h=x+(w-nw)//2,y+(h-nh)//2,nw,nh
    slide.shapes._spTree.insert_element_before(node,"p:extLst")
    shape=slide.shapes[-1]
    shape.left,shape.top,shape.width,shape.height=x,y,w,h
    if shape.has_table:
        for seq,attr,total in [(shape.table.columns,"width",w),(shape.table.rows,"height",h)]:
            sizes=[getattr(z,attr) for z in seq]
            if sum(sizes)<=0:
                raise ValueError("empty table extent")
            rest=total
            for j,z in enumerate(seq):
                size=round(total*sizes[j]/sum(sizes)) if j+1<len(sizes) else rest
                setattr(z,attr,size)
                rest-=size
    return shape


def is_native(shape):
    return (shape.has_chart or shape.has_table or shape._element.tag in (qn("p:pic"),qn("p:grpSp"),qn("p:cxnSp"))
            or (not shape.is_placeholder and shape.shape_type in (ST.AUTO_SHAPE,ST.FREEFORM)))


def content(obj):
    keys=("text","image","crop","scripts","equations","chart","axis_label","table","rotation","geometry")
    data={k:obj[k] for k in keys if k in obj}
    if "children" in obj:
        data["children"]=[content(c) for c in obj["children"]]
    return data
