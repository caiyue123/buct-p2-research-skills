"""Conservative checks for cited facts and revised values. Never rewrite a historical record."""
import re
import io
from decimal import Decimal
from collections import defaultdict

NUM = r"[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[Ee][+-]?\d+)?"
VAL = re.compile(r"(?<![A-Za-z0-9_.])("+NUM+r")(?!\d)")
PAIR = re.compile(r"(?:^|[;；。！？\n,，]|\.\s+)\s*([^;；。！？\n:：=,，]{1,66}?)\s*(?:[:：=]|为|是|\bis\b|\bwas\b)\s*("+NUM+r")\s*(%|％|‰|°C|[A-Za-zµμ]+(?:/[A-Za-zµμ]+)?)?", re.I)

def dec(v):
    return Decimal(str(v).replace(",","").replace("−","-"))

def pairs(text):
    for m in PAIR.finditer(str(text)):
        # Do not absorb an introductory sentence before the first attributed value.
        key=" ".join(re.split(r"\.\s+",m[1])[-1].casefold().split())
        yield key,dec(m[2]),(m[3] or "").replace("％","%").replace("μ","µ")

def fields(slide):
    yield "notes",slide["notes"]
    for shape in slide["shapes"]:
        name=str(shape["id"])
        if "text" in shape:
            yield name,shape["text"]
        for i,row in enumerate(shape.get("table",[])):
            for j,cell in enumerate(row):
                yield f"{name}[{i},{j}]",cell

def citations(page,slide):
    """Compare short attributed statements against exact, previously located source excerpts."""
    expectations=defaultdict(set)
    for a in page["sources"]:
        for key,value,unit in pairs(a["quote"]):
            expectations[key].add((value,unit))
    tested=[]
    for obj,text in [("claim",page["claim"]),*fields(slide)]:
        for k,v,u in pairs(text):
            targets=expectations.get(k,set())
            match=(len(targets)==1 and (v,u) in targets)
            tested.append(dict(object=obj,label=k,value=str(v),unit=u,
                expected=sorted((str(n),s) for n,s in targets),
                status="match" if match else ("conflict" if targets and (v,u) not in targets else "review")))
    for shape in slide["shapes"]:
        chart=shape.get("chart",{})
        for label,values in chart.get("series",[]):
            for group,v in zip(chart.get("categories",[]),values):
                if v is None:
                    continue
                key=str(group).casefold().strip()
                expect=expectations.get(key,set())
                if expect:
                    axis=shape.get("axis_label","").replace("μ","µ")
                    unit=re.search(r"[（(]([^()（）]+)[）)]\s*$",axis)
                    available=[u for x,u in expect if x==dec(v)]
                    state="conflict" if not available else "check units"
                    if available and unit and all(available):
                        state=("match" if len(expect)==1 else "review") if unit[1].strip() in available else "conflict"
                    tested.append(dict(object=shape["id"],label=group,series=label,value=str(v),
                        expected=sorted((str(x),u) for x,u in expect),
                        axis=axis,status=state))
    return tested

def stale(initial,slides):
    """Search the whole deck for exact old values. Return candidates with context for review."""
    changes=set()
    for old,new in zip(initial,slides):
        before={s["id"]:s for s in old["shapes"]}
        for sp in new["shapes"]:
            origin=before.get(sp["id"],{})
            def points(shape):
                c=shape.get("chart",{})
                return {(name,group):v for name,values in c.get("series",[])
                                       for group,v in zip(c.get("categories",[]),values)}
            left,right=points(origin),points(sp)
            for key in set(left)&set(right):
                x,y=left[key],right[key]
                if x is not None and y is not None and dec(x)!=dec(y):
                    changes.add((dec(x),dec(y),str(key[1]),old["page"],str(key[0])))
        previous=dict(fields(old))
        for key,text in fields(new):
            a=VAL.findall(previous.get(key,""))
            b=VAL.findall(text)
            if len(a)==len(b):
                for x,y in zip(a,b):
                    if dec(x)!=dec(y):
                        changes.add((dec(x),dec(y),"",old["page"],key))
    findings=[]
    for slide in slides:
        for key,text in fields(slide):
            for m in VAL.finditer(text):
                for old,new,group,source,field in sorted(changes):
                    if dec(m[1])!=old:
                        continue
                    findings.append(dict(slide=slide["page"],object=key,from_slide=source,field=field,
                                  group=group,old=str(old),new=str(new),excerpt=text[max(0,m.start()-36):m.end()+36]))
    return findings

def workbook_review(presentation):
    """Check a simple category chart against the embedded native workbook, not just the cache."""
    issues=[]
    for i,slide in enumerate(presentation.slides,1):
        for shape in slide.shapes:
            if not shape.has_chart:
                continue
            try:
                from openpyxl import load_workbook
                chart=shape.chart
                blob=chart.part.chart_workbook.xlsx_part.blob
                wb=load_workbook(io.BytesIO(blob),read_only=True,data_only=True)
                try:
                    ws=wb.worksheets[0]
                    cats=[str(c.label) for c in chart.plots[0].categories]
                    # Only a rectangular first-sheet table can be checked this way.
                    rows=list(ws.iter_rows(max_row=len(cats)+1,max_col=len(chart.series)+1,values_only=True))
                    if ([str(v[0]) for v in rows[1:]]!=cats or len(rows)!=len(cats)+1 or
                        any(str(rows[0][j])!=str(t.name) or list(t.values)!=[v[j] for v in rows[1:]]
                            for j,t in enumerate(chart.series,1))):
                        issues.append([i,shape.shape_id,"review workbook layout, labels or values"])
                finally:
                    wb.close()
            except Exception as exc:
                issues.append([i,shape.shape_id,"workbook check unavailable: "+type(exc).__name__])
    return issues
