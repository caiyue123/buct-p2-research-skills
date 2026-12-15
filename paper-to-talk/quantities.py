"""Evidence checks on the recorded literal rows. Never edit a quoted source to fit the talk."""
import re
from collections import defaultdict
from decimal import Decimal as D, DecimalException, localcontext
from itertools import product
from evidence import clean,dec,unit,axis,NUM

# A numerator alone must not match a denominator-bearing unit.
ATOM=r"(?:[a-zA-Zµμ°]+[²³]?|%|％|‰)"
MEASURE=ATOM+r"(?:\s*/\s*"+ATOM+r")*"
INTERVAL=re.compile(r"(?<![a-zA-Z0-9_.])("+NUM+r")\s*(?:±|\+/-)\s*("+NUM+r")\s*("+MEASURE+r")?(?![a-zA-Zµμ/])")
def tolerance(text,default=""):
    for m in INTERVAL.finditer(text):
        suffix=m[3] or default
        # Do not interpret 'and', 'at', 'for' as units.
        if suffix.lower() in ("and","or","for","at","in","to","was","is","with"):
            suffix=default
        yield m[0],(dec(m[1]),dec(m[2]),unit(re.sub(r"\s+","",suffix)))

def measurements(page,slide,fields,log):
    pool=defaultdict(list)
    for i,a in enumerate(page["sources"]):
        for _,key in tolerance(a["quote"]):
            pool[key].append(i)
    texts=[(str(obj),text,"") for obj,text in fields]
    for s in slide["shapes"]:
        t=s.get("table")
        if t:
            texts.extend((f"{s['id']}[{i},{j}]",value,axis(t[0][j]))
                         for i,row in enumerate(t[1:],1) for j,value in enumerate(row[1:],1))
    for obj,text,default in texts:
        for literal,(v,e,u) in tolerance(text,default):
            choices=[k for k in pool if k[0]==v]
            key=(v,e,u)
            if key in pool:
                log(obj,"plus_minus","match" if u and len(choices)==1 else "review",
                    expression=literal,sources=pool[key],unit=u,basis="nominal, spread and unit only")
                continue
            candidate=[k for k in choices if k[2]==u or k[1]==e]
            issue="plus_minus"
            state="review"
            if len(candidate)==1 and len(choices)==1:
                _,err,orig=candidate[0]
                if u and orig and u!=orig:
                    issue="compound_unit"
                    state="conflict" if err==e and "/" in u+orig and u.split("/")[0]==orig.split("/")[0] else "review"
                elif u and orig==u and err!=e:
                    issue="spread_value"
                    state="conflict"
            log(obj,issue,state,expression=literal,expected=[[str(x),str(y),z,pool[x,y,z]] for x,y,z in choices])

def role(name):
    text=clean(name)
    if re.search(r"误差|偏差|error|deviation",text):
        if re.search("复算|重算|recalculat|recomput",text):return "computed"
        if re.search("原表|原文|报告|reported|relative|相对",text):return "reported"
        return ""
    if re.search(r"实测|观测|实际值|实验值|measured|observed|actual|experiment|ground truth",text):return "observed"
    if re.search("预测|估计值|modelled|modeled|predicted|prediction|estimated",text):return "predicted"
    return ""

def source_order(page,a):
    """Use paired header tokens independent of the numeric column mapping."""
    pattern=r"(?P<p>predict(?:ed|ive algorithm|ion)|estimated|预测(?:值)?)|(?P<o>experimental (?:tests|values?)|measured|observed|actual|实测(?:值)?|观测(?:值)?|实验值)"
    orders=set()
    for h in page["sources"]:
        if "row" in h or (a["file"],a["page"])!=(h["file"],h["page"]):continue
        if a.get('header') and a['header'] not in h['quote']:continue
        pair=[m.lastgroup for m in re.finditer(pattern,h["quote"],re.I)]
        if "p" in pair and "o" in pair:
            # Repeated labels in titles are not data columns.
            last=pair[-2:]
            if len(set(last))==2:orders.add(tuple(last))
    return orders

def half(v):
    return D('0.5').scaleb(v.as_tuple().exponent)

def interval(p,m):
    """Absolute percentage error, denominator = absolute measurement, with displayed precision."""
    if not m:return None
    f=lambda x,y:abs(x-y)*100/abs(y)
    nominal=f(p,m)
    if abs(m)<=half(m):return nominal,None,None
    corners=[f(p+x,m+y) for x,y in product((-half(p),half(p)),(-half(m),half(m)))]
    low=D(0) if abs(p-m)<=half(p)+half(m) else min(corners)
    return nominal,low,max(corners)

def relative(page,slide,records,log):
    opts=page.get("relative_error") or {}
    if opts and (not isinstance(opts,dict) or opts.get("denominator","observed")!="observed"):
        log("sources","unknown_error_definition","review",request=opts)
        return {}
    roles={clean(opts[k]):k for k in ("predicted","observed","reported","computed") if k in opts}
    classify=lambda n: roles.get(clean(n),role(n))
    eligible=bool(opts or any(re.search(r"relative\s+error|相对误差",x["quote"],re.I) for x in page["sources"]))
    if eligible:
        for obj,text in [("notes",slide["notes"])]+[(s["id"],s["text"]) for s in slide["shapes"] if s.get("text")]:
            expression=re.search(r"(?:相对误差|relative error)\s*[=＝][^\n。；]{1,85}?(?:÷|/)\s*(预测值?|实测值?|观测值?|predicted|observed|measured)",text,re.I)
            if expression and role(expression[1])=="predicted":
                log(obj,"error_denominator","conflict" if opts else "review",expression=expression[0],
                    reason="displayed denominator differs from measured baseline; check paper's definition")
    rows=defaultdict(dict)
    for x in records:
        if "column" in x:
            tag=classify(x["metric"])
            if tag:
                rows[x["source"],x["label"]].setdefault(tag,[]).append(x)
    results=defaultdict(list)
    for (i,label),r in rows.items():
        if not {"predicted","observed"}<=r.keys():continue
        if any(len(x)!=1 for x in r.values()):
            log("sources","ambiguous_columns","review",label=label,source=i)
            continue
        a=page["sources"][i]
        p,m=r["predicted"][0],r["observed"][0]
        order=source_order(page,a)
        mapped=("p","o") if p["column"]<m["column"] else ("o","p")
        if p["column"]==m["column"]:
            log("sources","duplicate_column","conflict",label=label,source=i)
            continue
        if order and (len(order)>1 or mapped not in order):
            log("sources","header_order","review",source=i,label=label,header=sorted(order),
                mapped=mapped,reason="Check original table header coordinates independently of assigned columns.")
            continue
        if not order:
            log("sources","header_unverified","review",source=i,label=label,
                reason="cite a unique original header for the observed and predicted columns")
        if not eligible:continue
        if not p["unit"] or p["unit"]!=m["unit"]:
            log("sources","relative_units","review",source=i,label=label,units=[p["unit"],m["unit"]])
            continue
        try:
            with localcontext() as c:
                c.prec=36
                calc=interval(dec(p["value"]),dec(m["value"]))
        except DecimalException:
            calc=None
        if calc is None or calc[1] is None:
            log("sources","unstable_denominator","review",label=label,source=i,measured=m["value"])
            continue
        pct,lo,hi=calc
        basis=dict(source=i,label=label,predicted=p["value"],observed=m["value"],unit=p["unit"],
                   formula="100*abs(predicted-observed)/abs(observed)",percent=str(pct),interval=[str(lo),str(hi)])
        results[label].append((pct,basis))
        if "reported" in r and r["reported"][0]["unit"]=="%":
            val=dec(r["reported"][0]["value"])
            ok=lo<=val+half(val) and hi>=val-half(val)
            log("sources","source_relative_error","match" if ok else "review",**basis,
                reported_percent=str(val),reason="compatible with display rounding" if ok else "verify formula, denominator and source row; preserve original")
    computed={}
    for lab,values in results.items():
        if len(values)==1:computed[lab]=values[0]
        else:log("sources","ambiguous_error_inputs","review",label=lab)
    for x in slide["shapes"]:
        t=x.get("table")
        if not t:continue
        for j,head in enumerate(t[0]):
            field=re.split(r"[（(]",head)[0].strip()
            if classify(field)!="computed":continue
            for i,row in enumerate(t[1:],1):
                lab=clean(row[0])
                obj=f"{x['id']}[{i},{j}]"
                v=re.fullmatch(r"\s*("+NUM+r")\s*([%％]?)\s*",row[j])
                if lab not in computed or not v or unit(v[2] or axis(head))!="%":
                    log(obj,"recomputed_error","review",label=lab,expression=row[j],reason="verify denominator, input row and % unit")
                    continue
                expected,basis=computed[lab]
                val=dec(v[1])
                ok=abs(val-expected)<=half(val)
                log(obj,"recomputed_error","match" if ok else "conflict",**basis,displayed_percent=str(val))
    return {k:v for k,(v,_) in computed.items()}
