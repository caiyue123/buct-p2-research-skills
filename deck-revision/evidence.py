"""Conservative checks for cited facts and revised values. Never rewrite a historical record."""
import re
import io
from decimal import Decimal
from collections import defaultdict

NUM = r"[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[Ee][+-]?\d+)?"
VAL = re.compile(r"(?<![A-Za-z0-9_.])("+NUM+r")(?!\d)")
UNIT = r"[A-Za-z%％‰°µμΩÅ]+(?:\^?[−+-]?\d+|[⁻⁺⁰¹²³⁴⁵⁶⁷⁸⁹]+)?"
PAIR = re.compile(r"(?:^|[;；。！？\n,，]|\.\s+)\s*([^;；。！？\n:：=,，]{1,66}?)\s*(?:[:：=]|为|是|\bis\b|\bwas\b)\s*("+NUM+r")\s*("+UNIT+r"(?:\s*[*/·⋅]\s*"+UNIT+r")*)?",re.I)


def unit_key(u):
    return re.sub(r"\s+","",u).replace("％","%").replace("μ","µ").replace("⋅","·")


def canonical(n,u):
    # Only exact conversions for this closed vocabulary. Never guess from a unit prefix.
    scales={"N":("N",1),"kN":("N",1000),"mN":("N",".001"),"V":("V",1),
            "mV":("V",".001"),"µV":("V",".000001"),"m²":("m²",1),"m³":("m³",1),
            "m^2":("m²",1),"m^3":("m³",1),"mg/L":("mg/L",1),"mg·L⁻¹":("mg/L",1),
            "mg/mL":("mg/L",1000),"mg·mL⁻¹":("mg/L",1000)}
    if u in scales:
        dim,factor=scales[u]
        return n*Decimal(factor),dim
    if u in {"BLEU","fps","G/s","GFlop/s","%","‰","°C","K","s","ms","min","h","Pa","kPa","MPa","Hz","kg","g","mg","µg",
             "m","mm","nm","µm","km","L","mL","µL","W","A","mA","J","mol","M","mM","Ω"}:
        return n,u
    return None


def compare(v,u,targets):
    if not targets or not u:
        return "review"
    found=canonical(v,u)
    refs=[canonical(n,s) for n,s in targets]
    if found is None or None in refs:
        return "review"
    if found not in refs:
        return "conflict"
    return "match" if len(targets)==1 else "review"

def dec(v):
    return Decimal(str(v).replace(",","").replace("−","-"))

def pairs(text):
    for m in PAIR.finditer(str(text)):
        # Do not absorb an introductory sentence before the first attributed value.
        key=" ".join(re.split(r"\.\s+",m[1])[-1].casefold().split())
        u=unit_key(m[3] or "")
        if re.match(r"\s*(?:[/·⋅*^]|[A-Za-zµμ]+[⁻⁺⁰¹²³⁴⁵⁶⁷⁸⁹])",str(text)[m.end():]):
            u+="?"
        yield key,dec(m[2]),u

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
            tested.append(dict(object=obj,label=k,value=str(v),unit=u,
                expected=sorted((str(n),s) for n,s in targets),
                status=compare(v,u,targets)))
    for shape in slide["shapes"]:
        chart=shape.get("chart",{})
        for label,values in chart.get("series",[]):
            for group,v in zip(chart.get("categories",[]),values):
                if v is None:
                    continue
                key=str(group).casefold().strip()
                expect=expectations.get(key,set())
                axis=shape.get("axis_label","").replace("μ","µ")
                unit=re.search(r"[（(]([^()（）]+)[）)]\s*$",axis)
                state=compare(dec(v),unit_key(unit[1] if unit else axis),expect)
                tested.append(dict(object=shape["id"],label=group,series=label,value=str(v),
                    expected=sorted((str(x),u) for x,u in expect),axis=axis,status=state))
    if not any(t["object"]=="claim" for t in tested):
        tested.append(dict(object="claim",status="review",reason="verify meaning and scope",excerpt=page["claim"]))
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
        for sp in slide["shapes"]:
            chart=sp.get("chart",{})
            for name,values in chart.get("series",[]):
                for category,value in zip(chart.get("categories",[]),values):
                    for old,new,group,source,field in sorted(changes):
                        if value is None or dec(value)!=old or (group and category!=group):
                            continue
                        findings.append(dict(slide=slide["page"],object=sp["id"],from_slide=source,
                            field=field,group=category,old=str(old),new=str(new),excerpt=f"{name} / {category}: {value}"))
        for key,text in fields(slide):
            for m in VAL.finditer(text):
                for old,new,group,source,field in sorted(changes):
                    if dec(m[1])!=old:
                        continue
                    findings.append(dict(slide=slide["page"],object=key,from_slide=source,field=field,
                                  group=group,old=str(old),new=str(new),excerpt=text[max(0,m.start()-36):m.end()+36]))
    return list({(f["slide"],f["object"],dec(f["old"]),dec(f["new"]),f["excerpt"]):f
                 for f in findings}.values())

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
