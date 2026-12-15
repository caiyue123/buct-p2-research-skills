"""Narrow numeric edits and in-place data changes for embedded category charts."""
from io import BytesIO
from zipfile import ZipFile
from decimal import Decimal
from hashlib import sha256
from lxml import etree as ET
import math
import re

NUM = r"[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[Ee][+-]?\d+)?"
NUMERIC = re.compile(NUM)
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def edit_span(text,op):
    old,new=op["old"],op["new"]
    require(isinstance(old,str) and isinstance(new,str) and old and old!=new
            and text.count(old)==1, "expected one nontrivial exact edit")
    i=text.index(old)
    prior,tail=text[:i],text[i+len(old):]
    if op.get("identifier"):
        require(not re.search(r"[A-Za-z0-9_]\Z",prior) and not re.match(r"[A-Za-z0-9_]",tail),
                "partial identifier")
        return
    if re.match(r"[-+−]?\d",old):
        require(not re.search(r"(?:[A-Za-z0-9_.+−-]|\d,|[−+-]\s+)$",prior),
                "incomplete number or identifier")
    if NUMERIC.fullmatch(old):
        require(NUMERIC.fullmatch(new),"supply the complete quantity for a unit change")
        require(not re.match(r"(?:\d|[.,]\d|[Ee][+-]?\d)",tail),"incomplete number")
        unit=op.get("unit","")
        suffix=tail.lstrip()
        if unit:
            require(suffix.startswith(unit),"expected unit missing")
            suffix=suffix[len(unit):]
        require(not re.match(r"[A-Za-z0-9_°%％‰µμΩ·/^²³⁻⁰¹⁴-⁹]|\s*(?:[·/^*]|[A-Za-z]+[⁻²³])",suffix),
                "supply full old and new quantities including unit, or specify unit")
    elif re.search(r"\d",old):
        if old[-1].isdigit():
            require(not re.match(r"[\w%％µμ°/]|[.,]\d",tail),"incomplete numeric phrase")
        elif old[-1].isalnum() or old[-1] in "%％":
            require(not re.match(r"[A-Za-z0-9_/·^²³⁻⁰¹⁴-⁹]|\s*(?:[·/^*]|[A-Za-z]+[⁻²³])",tail),"incomplete unit")
        if re.match(r"[A-Za-z]",old):
            require(not re.search(r"[A-Za-z0-9_]$",prior),"partial identifier")


def coords(formula,n):
    from openpyxl.utils.cell import range_boundaries,get_column_letter
    sheet,sep,area=formula.rpartition("!")
    require(sep and "[" not in sheet and ":" not in sheet,"external or complex reference")
    if sheet.startswith("'") and sheet.endswith("'"):
        sheet=sheet[1:-1].replace("''","'")
    x,y,u,v=range_boundaries(area)
    require(all([x,y,u,v]) and (x==u or y==v) and u>=x and v>=y and (u-x+1)*(v-y+1)==n,
            "chart series must be one contiguous row or column")
    return sheet,[get_column_letter(j)+str(i) for i in range(y,v+1) for j in range(x,u+1)]


def rewrite_book(blob,patches):
    """Keep every non-target XLSX member byte-identical, including other sheets and drawings."""
    target=BytesIO()
    with ZipFile(BytesIO(blob)) as z,ZipFile(target,"w") as out:
        require(len(z.namelist())==len(set(z.namelist())),"duplicate workbook member")
        require(set(patches)<=set(z.namelist()),"workbook part missing")
        out.comment=z.comment
        for item in z.infolist():
            data=z.read(item)
            if item.filename in patches:
                root=ET.fromstring(data,ET.XMLParser(resolve_entities=False,no_network=True))
                cells={c.get("r"):c for c in root.iter(X+"c")}
                for addr,(a,b) in patches[item.filename].items():
                    cell=cells.get(addr)
                    require(cell is not None and cell.get("t","n")=="n" and cell.find(X+"f") is None,
                            "refuse changing formula or non-numeric cell "+addr)
                    val=cell.find(X+"v")
                    require(val is not None and Decimal(val.text)==Decimal(str(a)),"source cell drift "+addr)
                    val.text=str(b)
                data=ET.tostring(root,encoding="UTF-8",xml_declaration=True)
            out.writestr(item,data)
    return target.getvalue()


def update_chart(chart,op):
    from openpyxl import load_workbook
    before=op["before"]
    cats=before["categories"]
    require(cats==op["categories"] and len(set(cats))==len(cats) and len(cats)>0,
            "category changes or duplicate labels require explicit remapping")
    require(len(chart.plots)==1 and len(op["series"])==len(before["series"]),
            "combination plot or changed series count")
    part=chart.part.chart_workbook.xlsx_part
    require(part is not None,"no native embedded workbook")
    blob=part.blob
    wb=load_workbook(BytesIO(blob),read_only=True,data_only=False)
    changes=[]
    cells={}
    patches={}
    labels=chart._chartSpace.findall(".//"+C+"dLbls/"+C+"showVal")
    visible=any(e.get("val","1") not in ("0","false") for e in labels)
    try:
        for j,(name,values) in enumerate(op["series"]):
            orig_name,old=before["series"][j]
            require(name==orig_name and len(values)==len(old)==len(cats),"series structure changed")
            series=chart.series[j]._element
            cat=series.find(C+"cat")
            ref=series.find(C+"val/"+C+"numRef")
            require(cat is not None and ref is not None,"only native category data supported")
            cf=cat.find(".//"+C+"f")
            require(cf is not None,"cannot identify categories")
            label_sheet,addresses=coords(cf.text,len(cats))
            require([str(wb[label_sheet][a].value) for a in addresses]==list(map(str,cats)),
                    "workbook category order differs from chart")
            for a in addresses:
                cells[(label_sheet,a)]="category"
            sf=series.find(C+"tx/"+C+"strRef/"+C+"f")
            if sf is not None:
                title_sheet,addr=coords(sf.text,1)
                require(str(wb[title_sheet][addr[0]].value)==name,"series heading mismatch")
                cells[(title_sheet,addr[0])]="heading"
            sheet,addresses=coords(ref.findtext(C+"f",""),len(old))
            ws=wb[sheet]
            path=ws._worksheet_path.lstrip("/")
            points={int(pt.get("idx")):pt.find(C+"v") for pt in ref.findall(C+"numCache/"+C+"pt")}
            for k,(a,b,coord) in enumerate(zip(old,values,addresses)):
                require((sheet,coord) not in cells,"overlapping workbook references")
                cells[(sheet,coord)]="data"
                if b is not None:
                    require(type(b) in (int,float) and math.isfinite(b),"invalid numerical value")
                if a==b:
                    actual=ws[coord].value
                    require(actual==a or isinstance(actual,str) and actual.startswith("="),
                            "existing chart and workbook disagree at "+coord)
                    continue
                require(a is not None and b is not None,"blank point needs a separate plan")
                val=points.get(k)
                require(val is not None and Decimal(val.text)==Decimal(str(a)),"chart cache drift")
                patches.setdefault(path,{})[coord]=(a,b)
                val.text=str(b)
                changes.append(dict(series=name,category=cats[k],sheet=sheet,cell=coord,
                                    old=a,new=b,visible_label=visible))
        require(changes,"no change to chart data")
        for change in changes:
            require(cells[change["sheet"],change["cell"]]=="data","shared heading or category")
    finally:
        wb.close()
    part.blob=rewrite_book(blob,patches)
    return dict(points=changes,xlsx_sha256=sha256(part.blob).hexdigest())


def overlaps(slide,zones,allowed):
    """Only flag substantial intersections. Empty placeholders do not occlude anything."""
    items=[v for v in slide["shapes"] if v.get("box") and
           (str(v.get("text","")).strip() or any(k in v for k in ("chart","image","table","children")))]
    for i,a in enumerate(items):
        for b in items[i+1:]+zones:
            if "id" in b and any(set(pair)=={a["id"],b["id"]} for pair in allowed):
                continue
            x,y,w,h=a["box"]
            u,v,m,n=b["box"]
            area=max(0,min(x+w,u+m)-max(x,u))*max(0,min(y+h,v+n)-max(y,v))
            if area>.01 and area>.08*min(w*h,m*n):
                yield [slide["page"],a["id"],"review overlap",b.get("id",b.get("name","reserved")),round(area,4)]
