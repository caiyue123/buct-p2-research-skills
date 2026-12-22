"""Index displayed numbers against cited source pages; not a semantic verifier."""
import argparse
import re
from pathlib import Path
from evidence import numeric_text
from deck import load,save,extract,ensure,inventory

TOKEN=re.compile(r"(?<![A-Za-z0-9_.])[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?(?:\s*(?:%|％|‰|°C|[kMG]?Pa|[mknµμ]?g|[mkcnµμ]?m[²³]?|mL|mV|[mkM]?N|[kMG]?Hz|[kM]?J|[kM]?W|ms|s|nm)(?:\s*/\s*[A-Za-zµμ]+[²³]?)*(?![A-Za-z/]))?")

def tokens(text):
    return {re.sub(r"[\s,]","",x).replace("−","-").replace("％","%") for x in TOKEN.findall(numeric_text(text).replace("℃","°C"))}


def number(t):
    return re.match(r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?",t).group()


def _credit_only(page,notes):
    """Identify only a generator-supplied trailing locator, never the Q&A."""
    stamp=page.get("locator")
    if not stamp:return set()
    text=notes.replace("\r\n","\n").strip()
    for marker in ("\n\n出处  ","\n\nSource  "):
        author,sep,credit=text.rpartition(marker)
        if sep and credit==stamp.strip() and author.strip():
            # A citation can include scientific conditions. Separate only
            # identifiers and page spans, not measurements or free-form notes.
            spans=r"\d+(?:\.\d+)?(?:\s*(?:[、,，\-–—]|至|与|及)\s*\d+(?:\.\d+)?)*"
            plain=re.sub(r"\bPDF\s+pp?\.\s*"+spans+r"\s*$"," ",credit,flags=re.I)
            plain=re.sub(r"(?:[图表]|第(?=\s*\d+(?:\.\d+)?\s*节)|\b(?:fig(?:ure)?\.?|table|section)\s+)\s*"+spans," ",plain,flags=re.I)
            return tokens(credit)-tokens(author)-tokens(plain)
    return set()

def check(plan_path,deck_path):
    plan=load(plan_path)
    pages=inventory(deck_path)["pages"]
    ensure(len(pages)==plan["count"]==len(plan["pages"]),"count mismatch")
    docs={}
    page_tokens={}
    passage_tokens=[]
    findings=[]
    lookup_count=0
    for i,(p,slide) in enumerate(zip(plan["pages"],pages),1):
        locations={}
        passages={}
        quoted=[];passage_tokens.append(quoted)
        for a in p["sources"]:
            f=plan_path.parent/a["file"]
            if f not in docs:
                docs[f]=extract(f)
            loc=[a["file"],a["page"]]
            quoted.append(tokens(a["quote"]))
            for k in quoted[-1]:
                if loc not in passages.setdefault(k,[]):passages[k].append(loc)
            # Cache immutable page facts only for this call. Each distinct
            # quotation and slide retains its own source and unit checks.
            key=(f,a["page"])
            lookup_count+=1
            if key not in page_tokens:page_tokens[key]=tokens(docs[f][a["page"]-1])
            for k in page_tokens[key]:
                if loc not in locations.setdefault(k,[]):locations[k].append(loc)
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
                                     in_cited_passage=passages.get(t,[]),check_units=sorted(other)))
    from evidence import citations
    cache={}
    checks=[dict(slide=i,**f) for i,(page,slide) in enumerate(zip(plan["pages"],pages),1)
           for f in citations(page,slide,plan_path.parent,cache,docs)]
    # Keep every literal miss for reproducibility, but separate its context before asking for a decision.
    from evidence import source_data,dec
    for i,(p,sl) in enumerate(zip(plan["pages"],pages),1):
        facts,_,_,_=source_data(p)
        locator_only=_credit_only(p,sl["notes"])
        quoted=passage_tokens[i-1]
        named={s["id"]:s for s in sl["shapes"]}
        for v in (x for x in findings if x["slide"]==i and not x["locations"]):
            obj=v["object"]
            sh=named.get(obj,{})
            t=v["token"]
            num=number(t)
            v["category"]="unresolved"
            if sh.get("name") in ("page_number","citation"):
                v["category"]="page_or_reference_review"
            elif obj=="notes" and t in locator_only:
                v["category"]="page_or_reference_review"
                v["in_locator_only"]=True
            elif any(a["slide"]==i and str(obj)==a["object"] and a["test"]=="calculation" and
                     a["status"]=="match" and t in tokens(a["expression"]) for a in checks):
                v["category"]="recomputed"
            elif t[len(num):] and any((dec(num),t[len(num):]) in pairs for pairs in facts.values()):
                v["category"]="value_and_unit_in_mapped_source"
            if v["category"]=="unresolved" and t[len(num):]:
                # A row or column may carry units separately. Do not turn a
                # numeric coincidence into a verified quantity.
                other_refs=[j for j,seen in enumerate(quoted,1) if num in seen]
                if other_refs:v["same_number_without_unit_in_sources"]=other_refs
    return dict(page_token_queries=lookup_count,unique_pages_indexed=len(page_tokens),
                attribution=checks,conflicts=[a for a in checks if a["status"]=="conflict"],matches=findings,unlocated=[v for v in findings if not v["locations"]],
                unresolved=[v for v in findings if v.get("category")=="unresolved"],
                limit="Full-width digits/Latin units and ℃ are normalized for indexing only. A page hit outside the cited passage may refer to another condition. same_number_without_unit_in_sources is a one-based search hint only. Locator-only misses remain in unlocated under page_or_reference_review. Check table headers, formulae, images, units and context manually.")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("plan","pptx","report"):
        p.add_argument(k,type=Path)
    a=p.parse_args()
    save(a.report,check(a.plan,a.pptx))
