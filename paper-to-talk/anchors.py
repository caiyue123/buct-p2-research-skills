"""Index displayed numbers against cited source pages; not a semantic verifier."""
import argparse
import re
from pathlib import Path
from deck import load,save,extract,ensure,inventory

TOKEN=re.compile(r"(?<![A-Za-z0-9_.])[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?(?:\s*(?:%|％|‰|°C|GPa|kPa|MPa|Pa|kg|mg|µg|μg|cm|mm|μm|µm|mL|mV|N|Hz|m|g|ms|s)(?:\s*/\s*[A-Za-zµμ]+[²³]?)*(?![A-Za-z/]))?")

def tokens(text):
    return {re.sub(r"[\s,]","",x).replace("−","-").replace("％","%") for x in TOKEN.findall(str(text))}


def number(t):
    return re.match(r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?",t).group()


def check(plan_path,deck_path):
    plan=load(plan_path)
    pages=inventory(deck_path)["pages"]
    ensure(len(pages)==plan["count"]==len(plan["pages"]),"count mismatch")
    docs={}
    findings=[]
    for i,(p,slide) in enumerate(zip(plan["pages"],pages),1):
        locations={}
        for a in p["sources"]:
            f=plan_path.parent/a["file"]
            if f not in docs:
                docs[f]=extract(f)
            for k in tokens(docs[f][a["page"]-1]):
                locations.setdefault(k,[]).append([a["file"],a["page"]])
        from evidence import axis
        def literal(value,header):
            u=axis(header)
            if u and re.fullmatch(TOKEN,str(value)) and tokens(str(value)+u)=={str(value)+u}:
                return str(value)+u
            return value
        fields=[("claim",p["claim"]),("notes",slide["notes"])]
        for shape in slide["shapes"]:
            key=shape["id"]
            if "text" in shape:
                fields.append((key,shape["text"]))
            if "table" in shape:
                rows=shape["table"]
                fields.extend((key,literal(v,rows[0][j]) if i and j else v) for i,row in enumerate(rows) for j,v in enumerate(row))
            if "chart" in shape:
                for label,values in shape["chart"]["series"]:
                    fields.extend((key,literal(format(v,".15g"),shape.get("axis_label",""))) for v in values if v is not None)
        for ident,text in fields:
            for t in sorted(tokens(text)):
                other=[k for k in locations if k!=t and number(k)==number(t)]
                findings.append(dict(slide=i,object=ident,token=t,locations=locations.get(t,[]),
                                     check_units=sorted(other)))
    from evidence import citations
    cache={}
    checks=[dict(slide=i,**f) for i,(page,slide) in enumerate(zip(plan["pages"],pages),1)
           for f in citations(page,slide,plan_path.parent,cache,docs)]
    # Keep every literal miss for reproducibility, but separate its context before asking for a decision.
    from evidence import source_data,dec
    for i,(p,sl) in enumerate(zip(plan["pages"],pages),1):
        facts,_,_,_=source_data(p)
        named={s["id"]:s for s in sl["shapes"]}
        for v in (x for x in findings if x["slide"]==i and not x["locations"]):
            obj=v["object"]
            sh=named.get(obj,{})
            t=v["token"]
            num=number(t)
            v["category"]="unresolved"
            if sh.get("name") in ("page_number","citation"):
                v["category"]="page_or_reference_review"
            elif any(a["slide"]==i and str(obj)==a["object"] and a["test"]=="calculation" and
                     a["status"]=="match" and t in tokens(a["expression"]) for a in checks):
                v["category"]="recomputed"
            elif t[len(num):] and any((dec(num),t[len(num):]) in pairs for pairs in facts.values()):
                v["category"]="value_and_unit_in_mapped_source"
    return dict(attribution=checks,conflicts=[a for a in checks if a["status"]=="conflict"],matches=findings,unlocated=[v for v in findings if not v["locations"]],
                unresolved=[v for v in findings if v.get("category")=="unresolved"],
                limit="Same token may refer to another condition. Check table headers, formulae, images, units and context manually.")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("plan","pptx","report"):
        p.add_argument(k,type=Path)
    a=p.parse_args()
    save(a.report,check(a.plan,a.pptx))
