"""Native template, evidence and slide tooling. Coordinates are inches. Slide numbers start at 1."""
from pathlib import Path
import argparse
import hashlib
import re
import math
import io
import json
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


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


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
    if s.has_table:
        v["table"]=[[c.text for c in r.cells] for r in s.table.rows]
        v["grid_size"]=[sum(c.width for c in s.table.columns)/914400,sum(r.height for r in s.table.rows)/914400]
    if s.has_chart:
        chart=s.chart
        v["chart"]={"type":str(chart.chart_type),"series":[[t.name,list(t.values)] for t in chart.series]}
        if chart.plots and hasattr(chart.plots[0],"categories"):
            v["chart"]["categories"]=[str(x.label) for x in chart.plots[0].categories]
    if s.shape_type==ST.PICTURE:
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
        return [p.extract_text() or "" for p in PdfReader(path).pages]
    return [path.read_text(encoding="utf-8-sig")]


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
        elif kind=="image":
            raw=item.get("blob") or (base/item["file"]).read_bytes()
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
            mode={"line":XL_CHART_TYPE.LINE_MARKERS,"bar":XL_CHART_TYPE.BAR_CLUSTERED,
                  "column":XL_CHART_TYPE.COLUMN_CLUSTERED}[item["chart"]]
            s=slide.shapes.add_chart(mode,x,y,w,h,chartdata(item))
            s.chart.has_legend=len(item["series"])>1
            if "unit" in item:
                s.chart.value_axis.has_title=True
                s.chart.value_axis.axis_title.text_frame.text=item["unit"]
        else:
            raise ValueError("unsupported object "+kind)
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


def transplant(slide,source,mapping,base):
    old={s.shape_id:s for s in source.shapes}
    needed={i for i,s in old.items() if not (s.is_placeholder and s.has_text_frame and not s.text.strip())}
    ensure(set(mapping)=={str(i) for i in needed},"every nonempty source object must have a destination")
    moved=[]
    for k,dest in mapping.items():
        s=old[int(k)]
        if s.has_chart or s.has_table:
            x,y,w,h=region(slide,dest)
            element=deepcopy(s._element)
            for e in element.iter():
                for a,val in list(e.attrib.items()):
                    if a.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"):
                        rel=source.part.rels[val]
                        ensure(not rel.is_external,"resolve external link before transfer")
                        e.set(a,slide.part.relate_to(rel.target_part,rel.reltype))
            element.find(".//"+qn("p:cNvPr")).set("id",str(slide.shapes._next_shape_id))
            slide.shapes._spTree.insert_element_before(element,"p:extLst")
            new=slide.shapes[-1]
            new.left,new.top,new.width,new.height=x,y,w,h
            if new.has_table:
                for sequence,attr,total in [(new.table.columns,"width",w),(new.table.rows,"height",h)]:
                    sizes=[getattr(cell,attr) for cell in sequence]
                    ensure(sum(sizes)>0,"table has no extent")
                    remaining=total
                    for j,cell in enumerate(sequence):
                        val=round(total*sizes[j]/sum(sizes)) if j+1<len(sizes) else remaining
                        setattr(cell,attr,val)
                        remaining-=val
        elif s.shape_type==ST.PICTURE:
            ensure(not any([s.crop_left,s.crop_right,s.crop_top,s.crop_bottom,s.rotation]),"inspect source image crop")
            new=add(slide,dict(dest,kind="image",blob=s.image.blob),base)
        elif s.has_text_frame and (s.shape_type==ST.TEXT_BOX or s.is_placeholder):
            ensure(not any(n.tag in (qn("a:hlinkClick"),qn("a:fld")) for n in s._element.iter()),
                   "preserve fields and links with a dedicated adapter")
            lines=[dict(text=p.text,level=p.level) for p in s.text_frame.paragraphs]
            new=add(slide,dict(dest,kind="text",text=lines),base)
            for oldp,newp in zip(s.text_frame.paragraphs,new.text_frame.paragraphs):
                if "".join(r.text for r in oldp.runs)!=oldp.text:
                    continue
                newp.clear()
                for source_run in oldp.runs:
                    rr=newp.add_run()
                    rr.text=source_run.text
                    rr.font.bold=source_run.font.bold
                    rr.font.italic=source_run.font.italic
                    if source_run._r.rPr is not None and source_run._r.rPr.get("baseline"):
                        rr._r.get_or_add_rPr().set("baseline",source_run._r.rPr.get("baseline"))
        else:
            raise ValueError(f"map unsupported object {k} with native adapter")
        old_info,new_info=info(s),info(new)
        for field in ("chart","image","text","table"):
            if field in old_info:
                ensure(old_info[field]==new_info.get(field),"content lost in transfer")
        moved.append(dict(source_id=int(k),target_id=new.shape_id,destination=dest))
    return moved


def fresh(template):
    pres=Presentation(str(template))
    for x in list(pres.slides._sldIdLst):
        pres.part.drop_rel(x.rId)
        pres.slides._sldIdLst.remove(x)
    return pres


def make(plan_file,out):
    base=plan_file.parent
    plan=load(plan_file)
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
        if mode=="edit":
            slide=pres.slides[i]
            changes=[edit(slide,op) for op in p.get("edits",[])]
        else:
            layout=pres.slide_masters[p.get("master",0)].slide_layouts[p["layout"]]
            requested=p["map"].values() if mode=="transfer" else p["items"]
            slots=[int(t["slot"]) for t in requested if "slot" in t]
            ensure(len(slots)==len(set(slots)),"duplicate slot on page "+str(i+1))
            slide=pres.slides.add_slide(layout)
            if mode=="transfer":
                changes=transplant(slide,original.slides[i],p["map"],base)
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
        edits.append(dict(page=i+1,changes=changes,notes_changed=("notes" in p)))
    out.mkdir(parents=True,exist_ok=False)
    file=out/"presentation.pptx"
    pres.save(str(file))
    with ZipFile(file) as z:
        ensure(len(z.namelist())==len(set(z.namelist())),"part collision, inspect chart and media relationships")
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
    issues=[]
    for i,(slide,p) in enumerate(zip(actual["pages"],plan["pages"])):
        ensure(len(set(s["id"] for s in slide["shapes"]))==len(slide["shapes"]),"duplicate shape ID")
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
            ensure(slide["hidden"]==initial["pages"][i]["hidden"],"hidden slide status lost")
        for s in slide["shapes"]:
            if s["box"]:
                x,y,w,h=s["box"]
                if min(x,y)<-.015 or x+w>actual["size"][0]+.015 or y+h>actual["size"][1]+.015:
                    issues.append([i+1,s["id"],"object outside slide"])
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
