"""Explicit threshold strata on raw measurements. No expression evaluation or added input columns."""
from decimal import Decimal,InvalidOperation
from fractions import Fraction
from itertools import product
import operator
import math,re
from records import need

_OP={"<":operator.lt,"<=":operator.le,">":operator.gt,">=":operator.ge}

def string(v):
    return isinstance(v,str) and v and v==v.strip() and v.isprintable()

def case_info(s,case):
    """Append a named provenance field only when explicitly requested. Keep job.json unchanged."""
    if "case_note" not in s:return s
    key=s["case_note"]
    need(string(key) and key in case and isinstance(case[key],str) and case[key].strip(),
         'case_note must identify a non-empty text field in the current case. Use "case_note":"source" when case.json has source. For literal text use source instead of case_note.')
    text=" ".join(case[key].split())
    need(len(text)<=1500 and not re.search(r"<(?:/|[a-zA-Z]|[!?])[^>]*>",text) and "](" not in text,
         "Use a short plain-text case_note without markup")
    return dict(s,source=(s["source"].rstrip(".。")+" · " if s.get("source") else "")+text)

def parse(x,where):
    try:v=Decimal(str(x).strip())
    except InvalidOperation:raise ValueError("Expected a numeric measurement in "+where) from None
    need(v.is_finite() and (v==0 or -324<=v.adjusted()<=308) and len(v.as_tuple().digits)<=128,
         "Check the numeric range and precision in "+where)
    return v if v else Decimal(0)

def exact_options(original,s):
    """Catch JSON rounding before comparisons, even when the rounded value would validate."""
    if not isinstance(s,dict):return
    def check(a,b):
        if isinstance(a,dict):
            for key,item in a.items():check(item,b[key])
        elif isinstance(a,list):
            for item,x in zip(a,b):check(item,x)
        elif isinstance(a,Decimal):
            need(a==Decimal(str(b)) and a.is_finite(),"JSON rounding changed a grouping threshold, cutoff, reference or boundary. Rescale the inputs")
    for k in ("group","cutoff","reference","bins","schedule","window"):
        if k in s:check(original[k],s[k])

def definition(s,columns,missing):
    spec=s.get("group")
    if not isinstance(spec,dict):
        need("group" not in s or isinstance(spec,str),"Choose a group column or a tests/levels definition")
        return None
    need(s.get("kind","dist") in ("dist","mean","rate","hist","relation"),
         "Threshold groups require dist, mean, rate, hist or relation")
    need(set(spec)=={"tests","levels"},"A derived group requires tests and levels only")
    tests=spec["tests"]
    need(isinstance(tests,list) and 1<=len(tests)<=3,"Use one to three grouping tests")
    rules=[]
    for q in tests:
        need(isinstance(q,dict) and {"field","op","value","unit"}<=q.keys()<=
             {"field","op","value","unit","label"},"Each test needs field, op, value, unit and optional label")
        x=q["field"]
        need(string(x) and x in columns,"Missing source field in grouping test "+str(x))
        need(string(q["unit"]) and string(q.get("label",x)),"Supply each test's unit and a non-empty label")
        need(isinstance(q["op"],str) and q["op"] in _OP,"Use <, <=, > or >= in grouping tests")
        need(type(q["value"]) in (float,int) and math.isfinite(q["value"]),"Use a finite numeric grouping threshold")
        rules.append((x,_OP[q["op"]],parse(q["value"],x)))
    need(len({t.get("label",t["field"]) for t in tests})==len(tests),"Use distinct grouping labels")
    need(len({t[0] for t in rules})==len(rules),"Use one test per field. For a multi-cut variable specify bins or prepare an ordered factor.")
    expected={''.join(b) for b in product("01",repeat=len(rules))}
    lookup=spec["levels"]
    need(isinstance(lookup,dict) and set(lookup)==expected,
         "Give one group name per binary combination "+repr(sorted(expected)))
    need(all(string(v) and v not in missing for v in lookup.values()) and len(set(lookup.values()))==len(lookup),
         "Names for each combination must be distinct, non-empty and not missing codes")
    if "order" in s:
        need(set(map(str,s["order"]))==set(lookup.values()),"Order must cover the declared levels and no extra groups")
    def group(row,i):
        bits=[]
        for field,test,t in rules:
            v=row[field]
            if v is None or v.strip() in missing:bits.append("?")
            else:bits.append("1" if test(parse(v,f"record {i}, {field}"),t) else "0")
        code="".join(bits)
        return lookup.get(code),code
    return group

def reconstruct(d,index,known):
    """Independently compare exact rational differences and verify each stored label and bit."""
    cfg=d.s["group"]
    columns=cfg["tests"]
    back={}
    for i,r in index.items():
        bits=[]
        for t in columns:
            x=r[t["field"]]
            if not known(x):
                bits.append("?")
                continue
            # Bound exponents before constructing fractions from outside data.
            v=parse(x,t["field"])
            b=Fraction(v)-Fraction(str(t["value"]))
            code={"<":b<0,"<=":b<=0,">":b>0,">=":b>=0}[t["op"]]
            bits.append(str(int(code)))
        signature="".join(bits)
        target=None if "?" in signature else cfg["levels"][signature]
        rec=d.rows[i-1]
        need(rec["group_code"]==signature and rec["group"]==target and
             (rec["status"]=="missing group")== (target is None),
             "Grouping or missing condition differs at record "+str(i))
        back[i]=target
    return back

def rule(d,code):
    tests=d.s["group"]["tests"]
    flips={">":"<=",">=":"<","<":">=","<=":">"}
    signs={"<=":"≤",">=":"≥"}
    mark=[]
    for bit,t in zip(code,tests):
        op=t["op"] if bit=="1" else flips[t["op"]]
        suffix=" "+t["unit"] if t["unit"]!="1" else ""
        mark.append(t.get("label",t["field"])+" "+signs.get(op,op)+" "+str(t["value"])+suffix)
    return (" 且 " if d.s.get("lang")=="zh" else " and ").join(mark)

def caption(d):
    s=d.s
    zh=s.get("lang")=="zh"
    levels=s["group"]["levels"]
    tests=s["group"]["tests"]
    true=rule(d,"1"*len(tests))
    if len(tests)==1:
        return ("分组条件为" if zh else "Groups were defined by ")+(
            "，" if zh else ", ").join(d.name(g)+" ("+rule(d,b)+")" for b,g in levels.items())+("。" if zh else ".")
    names=", ".join(d.name(g)+" ("+b+")" for b,g in levels.items())
    if zh:return "分组依次判断 "+true+"。1 表示成立，0 表示不成立。各组为 "+names+"。"
    if len(tests)==2:
        a,b=[t.get("label",t["field"]) for t in tests]
        names=[d.name(levels[code]) for code in ("00","10","01","11")]
        return ("The criteria were "+true+". The four groups met neither criterion ("+names[0]+"), the "+
                a+" criterion alone ("+names[1]+"), the "+b+" criterion alone ("+names[2]+") or both ("+names[3]+").")
    return "Grouping used the following criteria in order ("+true+"). Each digit records whether the criterion was met (1) or unmet (0). Groups were "+names+"."

def accounts(d,derived,record):
    by_code=d.s["group"]["levels"]
    for c,g in by_code.items():
        ids=[i for i,v in derived.items()if v==g]
        chosen=[i for i in ids if d.rows[i-1]["status"]=="used"]
        text=rule(d,c)+f"。分组原始行 {len(ids)} 条，分析采用 {len(chosen)} 条。"
        zh=d.s.get("lang")=="zh"
        if not zh:text=rule(d,c)+f". Of {len(ids)} rows in this group, {len(chosen)} entered the analysis."
        record(d.name(g)+(" · 组别 " if zh else " · group ")+c,text,ids,chosen,level=g,code=c,tests=d.s["group"]["tests"])
    lost=[i for i,v in derived.items()if v is None]
    if lost:
        if d.s.get("lang")=="zh":record("分组条件缺失","至少一项未测，未把缺测判作不成立。",lost,unclassified=len(lost))
        else:record("Unknown group","At least one grouping condition is unknown. These records remain unclassified.",lost,unclassified=len(lost))
