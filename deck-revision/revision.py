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
    """Resolve exactly one local A1 range. A quoted sheet can contain ! or doubled apostrophes."""
    from openpyxl.utils.cell import range_boundaries,get_column_letter
    require(isinstance(formula,str) and type(n) is int and n>0,"missing chart reference or size")
    sheet,sep,area=formula.strip().removeprefix("=").rpartition("!")
    require(sep and sheet and not any(s in sheet for s in "[]:/\\*?"),"external or complex reference")
    if sheet.startswith("'"):
        require(re.fullmatch(r"'(?:[^']|'')+'",sheet),"malformed quoted sheet name")
        sheet=sheet[1:-1].replace("''","'")
    else:
        require(not re.search(r"[\s!',;()=]",sheet),"unquoted complex sheet name")
    cell=r"\$?[A-Za-z]{1,3}\$?[1-9][0-9]{0,6}"
    require(re.fullmatch(cell+"(?::"+cell+")?",area),"invalid chart reference")
    x,y,u,v=range_boundaries(area)
    require((x==u or y==v) and x<=u<=16384 and y<=v<=1048576 and (u-x+1)*(v-y+1)==n,
            "chart series must be one contiguous row or column")
    return sheet,[get_column_letter(j)+str(i) for i in range(y,v+1) for j in range(x,u+1)]


def _only(parent,name):
    nodes=parent.findall(C+name)
    require(len(nodes)==1,"missing or repeated chart "+name)
    return nodes[0]


def _cache(ref,n,numeric):
    cache=_only(ref,"numCache" if numeric else "strCache")
    require(int(_only(cache,"ptCount").get("val","-1"))==n,"chart cache length mismatch")
    points={}
    for pt in cache.findall(C+"pt"):
        index=int(pt.get("idx","-1"))
        require(0<=index<n and index not in points,"invalid or repeated chart point index")
        points[index]=_only(pt,"v")
    return [points.get(i) for i in range(n)]


def chart_bindings(chart):
    """Read the actual category, title and value references for every series, including unchanged ones."""
    from contextlib import ExitStack,closing
    from openpyxl import load_workbook
    from openpyxl.utils.cell import range_boundaries
    require(len(chart.plots)==1 and len(chart.series)>0,"only one nonempty category plot supported")
    part=chart.part.chart_workbook.xlsx_part
    require(part is not None,"no native embedded workbook")
    blob=part.blob
    with ZipFile(BytesIO(blob)) as z:
        require(len(z.namelist())==len(set(z.namelist())),"duplicate workbook member")
    with ExitStack() as stack:
        def load(cached):
            return stack.enter_context(closing(load_workbook(BytesIO(blob),read_only=True,
                                                             data_only=cached,keep_links=False)))
        book=load(False)
        formulas=None
        used={}
        def match(parent,role,expected):
            nonlocal formulas
            n=len(expected)
            refs=[e for e in parent if e.tag in (C+"numRef",C+"strRef")]
            require(len(refs)==1 and len(parent)==1,"unsupported "+role+" reference")
            ref=refs[0]
            numeric=ref.tag==C+"numRef"
            require(role!="value" or numeric,"numeric series reference required")
            sheet,addresses=coords(_only(ref,"f").text,n)
            titles=[s for s in book.sheetnames if s.casefold()==sheet.casefold()]
            require(len(titles)==1,"missing or ambiguous worksheet "+sheet)
            sheet=titles[0]
            ws=book[sheet]
            path=ws._worksheet_path.lstrip("/")
            points=_cache(ref,n,numeric)
            x,y,u,v=range_boundaries(addresses[0]+":"+addresses[-1])
            cells=[cell for row in ws.iter_rows(min_row=y,max_row=v,min_col=x,max_col=u) for cell in row]
            require(len(cells)==n,"incomplete worksheet range")
            for addr,cell,pt,want in zip(addresses,cells,points,expected):
                key=(path,addr)
                location=sheet+"!"+addr
                require(key not in used or (used[key]==role and role!="value"),
                        "overlapping workbook references at "+location)
                used[key]=role
                if cell.data_type=="f":
                    if formulas is None:
                        formulas=load(True)
                    cell=formulas[sheet][addr]
                    require(cell.value is not None,"missing cached formula result at "+location)
                actual=cell.value
                require(cell.data_type!="e","workbook error at "+location)
                message=role+" cache and workbook disagree at "+location
                if pt is None:
                    require(role=="value" and want is None and actual is None,message)
                elif numeric:
                    require(type(actual) in (int,float) and math.isfinite(actual)
                            and pt.text and want is not None,message)
                    require(Decimal(pt.text)==Decimal(str(actual))==Decimal(str(want)),message)
                else:
                    require((pt.text or "")==("" if actual is None else str(actual))==str(want),message)
            return sheet,path,addresses,points

        categories=[str(c.label) for c in chart.plots[0].categories]
        require(categories,"missing categories")
        rows=[]
        for series in chart.series:
            node=series._element
            match(_only(node,"cat"),"category",categories)
            if node.find(C+"tx") is not None:
                tx=_only(node,"tx")
                if tx.find(C+"strRef") is not None:
                    match(tx,"heading",[series.name])
                else:
                    require(len(tx)==1 and (_only(tx,"v").text or "")==series.name,"invalid series title")
            values=list(series.values)
            require(len(values)==len(categories),"category and point count differ")
            rows.append(match(_only(node,"val"),"value",values))
        return rows


def rewrite_book(blob,patches):
    """Keep every non-target XLSX member byte-identical, including other sheets and drawings."""
    from openpyxl.utils.cell import coordinate_to_tuple,range_boundaries
    target=BytesIO()
    with ZipFile(BytesIO(blob)) as z,ZipFile(target,"w") as out:
        require(len(z.namelist())==len(set(z.namelist())),"duplicate workbook member")
        require(set(patches)<=set(z.namelist()),"workbook part missing")
        out.comment=z.comment
        for item in z.infolist():
            data=z.read(item)
            if item.filename in patches:
                root=ET.fromstring(data,ET.XMLParser(resolve_entities=False,no_network=True))
                cells={}
                for cell in root.iter(X+"c"):
                    addr=cell.get("r")
                    require(addr not in cells,"duplicate worksheet cell")
                    cells[addr]=cell
                # Array and shared formulas may mark only the first cell of a whole output range.
                targets={addr:coordinate_to_tuple(addr) for addr in patches[item.filename]}
                for formula in root.iter(X+"f"):
                    if not formula.get("ref"):
                        continue
                    left,top,right,bottom=range_boundaries(formula.get("ref"))
                    require(all((left,top,right,bottom)) and left<=right and top<=bottom,
                            "ambiguous formula output range")
                    for addr,(row,col) in targets.items():
                        require(not (left<=col<=right and top<=row<=bottom),
                                "refuse changing formula range at "+addr)
                for addr,(a,b) in patches[item.filename].items():
                    cell=cells.get(addr)
                    require(cell is not None and cell.get("t","n")=="n" and cell.find(X+"f") is None,
                            "refuse changing formula or non-numeric cell "+addr)
                    values=cell.findall(X+"v")
                    require(len(values)==1 and Decimal(values[0].text)==Decimal(str(a)),"source cell drift "+addr)
                    values[0].text=str(b)
                data=ET.tostring(root,encoding="UTF-8",xml_declaration=True)
            out.writestr(item,data)
    return target.getvalue()


def update_chart(chart,op):
    before=op["before"]
    cats=before["categories"]
    require(cats==op["categories"]==[str(c.label) for c in chart.plots[0].categories]
            and len(set(cats))==len(cats) and len(cats)>0,
            "category changes or duplicate labels require explicit remapping")
    require(len(op["series"])==len(before["series"])==len(chart.series),"changed series count")
    rows=chart_bindings(chart)
    changes=[]
    patches={}
    staged=[]
    labels=chart._chartSpace.findall(".//"+C+"dLbls/"+C+"showVal")
    visible=any(e.get("val","1") not in ("0","false") for e in labels)
    for j,(name,values) in enumerate(op["series"]):
        orig_name,old=before["series"][j]
        require(name==orig_name==chart.series[j].name and len(values)==len(old)==len(cats)
                and list(chart.series[j].values)==old,"series structure or previous values changed")
        sheet,path,addresses,points=rows[j]
        for k,(a,b,addr) in enumerate(zip(old,values,addresses)):
            require(b is None or type(b) in (int,float) and math.isfinite(b),"invalid numerical value")
            if a==b:
                continue
            require(a is not None and b is not None,"blank point needs a separate plan")
            patches.setdefault(path,{})[addr]=(a,b)
            staged.append((points[k],str(b)))
            changes.append(dict(series=name,category=cats[k],sheet=sheet,cell=addr,
                                old=a,new=b,visible_label=visible))
    require(changes,"no change to chart data")
    part=chart.part.chart_workbook.xlsx_part
    # Validate every cell before touching the live cache. A late formula error must leave it intact.
    updated=rewrite_book(part.blob,patches)
    part.blob=updated
    for point,value in staged:
        point.text=value
    return dict(points=changes,xlsx_sha256=sha256(updated).hexdigest())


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
