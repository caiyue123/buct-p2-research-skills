"""Index displayed numbers against cited source pages; not a semantic verifier."""
import argparse
import re
from pathlib import Path
from deck import load,save,extract,ensure,inventory

TOKEN=re.compile(r"(?<![A-Za-z0-9_.])[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?(?:\s*(?:%|％|‰|°C|kPa|MPa|kg|mg|cm|mm|μm|µm|mL|mV|N|Hz)(?![A-Za-z]))?")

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
        fields=[("claim",p["claim"]),("notes",slide["notes"])]
        for shape in slide["shapes"]:
            key=shape["id"]
            if "text" in shape:
                fields.append((key,shape["text"]))
            if "table" in shape:
                fields.extend((key,v) for row in shape["table"] for v in row)
            if "chart" in shape:
                for label,values in shape["chart"]["series"]:
                    fields.extend((key,format(v,".15g")) for v in values if v is not None)
        for ident,text in fields:
            for t in sorted(tokens(text)):
                other=[k for k in locations if k!=t and number(k)==number(t)]
                findings.append(dict(slide=i,object=ident,token=t,locations=locations.get(t,[]),
                                     check_units=sorted(other)))
    from evidence import citations
    checks=[dict(slide=i,**f) for i,(page,slide) in enumerate(zip(plan["pages"],pages),1)
           for f in citations(page,slide)]
    return dict(attribution=checks,conflicts=[a for a in checks if a["status"]=="conflict"],matches=findings,unlocated=[v for v in findings if not v["locations"]],
                limit="Same token may refer to another condition. Check table headers, formulae, images, units and context manually.")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("plan","pptx","report"):
        p.add_argument(k,type=Path)
    a=p.parse_args()
    save(a.report,check(a.plan,a.pptx))
