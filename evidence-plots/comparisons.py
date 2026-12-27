"""Direct group differences and sensitivity to a single omission.

Only the supplied design can justify treating rows as independent. Never infer
pairing from group totals, and never use the two marginal intervals as a CI for
a difference. A deletion range is descriptive.
"""
from collections import Counter
from decimal import Decimal
from fractions import Fraction
import math
import statistics
from records import need,fmt

def mode(d):
    if d.kind=="contrast":return "contrast"
    if d.kind=="rate" and d.s.get("raw"):return "threshold"
    if d.s.get("leave_one_out"):return "influence"
    return None

def validate(s,k):
    if "leave_one_out" in s:need(type(s["leave_one_out"]) is bool,"leave_one_out must be true or false")
    if "panel_titles" in s:
        n=3 if k=="rate" and s.get("raw") else 2 if k=="contrast" or s.get("leave_one_out") else 0
        heads=s["panel_titles"]
        need(n and isinstance(heads,list) and len(heads)==n and all(type(t)==str and t.strip() and
             not any(x in t for x in "\r\n\t") for t in heads),
             "panel_titles needs three short headings for raw rate or two for contrast or leave_one_out")
    if s.get("leave_one_out"):
        need(not any(s.get(a) for a in ("marginals","facets","xlog","ylog")) and s.get("summary_panel",True),
             "leave_one_out uses a raw scatter plot on linear axes and a sensitivity panel. Remove facets, log and marginals.")
        need("left_title" not in s and "right_title" not in s,"Use panel_titles for both headings of the deletion diagnostic.")
    if k=="rate" and s.get("raw"):
        need("cutoff" in s,"raw:true on rate requires a numeric y with cutoff. Use compare_counts for binary codes.")
    if k=="contrast":
        need("group" in s and ("control" in s)!=("blocks" in s),"Supply group and either one control code or a blocks mapping")
        need(s.get("center","mean") in ("mean","median"),"contrast center must be mean or median")
        need(s.get("error","none") in ("none","ci95"),"contrast uses error:none or ci95 for Welch mean differences")
        need(s.get("center")!="median" or s.get("error","none")=="none","CI for a mean is not a median interval. Use error:none")
        if "blocks" in s:
            b=s['blocks']
            need(isinstance(b,dict) and b and all(label.strip() and isinstance(pair,list) and len(pair)==2 for label,pair in b.items()),
                 "blocks maps each condition name to [reference group, comparison group]")
            a=s.get('arm_labels')
            need(isinstance(a,list) and len(a)==2 and all(type(x)==str and x.strip() for x in a) and a[0]!=a[1],
                 "Give two distinct arm_labels in reference, comparison order")
        else:need("arm_labels" not in s,"arm_labels is for blocks only. Use labels for individual groups.")

def contrasts(d):
    if "blocks" in d.s:
        pairs=[(name,str(p[0]),str(p[1])) for name,p in d.s["blocks"].items()]
        listed=[g for _,a,b in pairs for g in [a,b]]
        need(sorted(listed)==sorted(d.order),"blocks must cover every group once. Use order to declare planned but empty groups.")
        need("order" not in d.s or listed==d.order,"For blocks, order follows the listed reference and comparison group pairs")
    else:
        base=str(d.s["control"])
        need(base in d.order and len(d.order)>=2,"control must name an existing reference among at least two groups")
        pairs=[(d.name(g),base,g) for g in d.order if g!=base]
    return pairs

def contrast(d):
    """Retain decimal subtraction for centers. Compute the full Welch interval from independent samples."""
    pairs=contrasts(d)
    if "blocks" in d.s:d.order=[g for _,b,g1 in pairs for g in (b,g1)]
    center=d.s.get("center","mean")
    totals=Counter(r['group'] for r in d.rows)
    if d.s.get("log"):need(all(r['y']>0 for g in d.order for r in d.groups[g]),"A logarithmic raw scale requires positive observations")
    data={}
    centers={}
    for g in d.order:
        values=[r['y'] for r in d.groups[g]]
        exact=[Fraction(Decimal(d.raw[r['row']-1][d.s["y"]])) for r in d.groups[g]]
        n=len(values)
        centers[g]=(statistics.mean(exact) if center=="mean" else statistics.median(exact)) if n else None
        sd=statistics.stdev(values) if n>=2 else None
        z=dict(group=g,n=n,missing=totals[g]-n,**{center:float(centers[g]) if n else None},sd=sd,
               control=None,delta=None,low=None,high=None,se=None,df=None,interval_status="reference")
        data[g]=z
        d.stats.append(z)
    need(any(z['n'] for z in d.stats),"No valid observations")
    for label,base,g in pairs:
        cur,ref=data[g],data[base]
        if "blocks" in d.s:
            cur["block"]=ref["block"]=label
        cur.update(control=base,interval_status="not requested")
        if not cur["n"] or not ref["n"]:
            cur["interval_status"]="empty group"
            continue
        cur['delta']=float(centers[g]-centers[base])
        if d.method!="ci95":continue
        if min(cur["n"],ref["n"])<2:
            cur["interval_status"]="n < 2"
            continue
        from records import critical95
        a,b=[z['sd']**2/z['n'] for z in (cur,ref)]
        if a+b==0:
            cur["interval_status"]="zero estimated variance"
            continue
        se=math.sqrt(a+b)
        df=1/((a/(a+b))**2/(cur['n']-1)+(b/(a+b))**2/(ref['n']-1))
        h=critical95(df)*se
        need(h>0 and math.isfinite(h),"Unstable interval. Rescale measurement units.")
        cur.update(se=se,df=df,low=cur['delta']-h,high=cur['delta']+h,interval_status="Welch 95%")

def _scaled(seq):
    ratios=[Decimal(str(v)).as_integer_ratio() for v in seq]
    scale=math.lcm(*(t[1] for t in ratios))
    return [a*(scale//b) for a,b in ratios]

def _leave(xs,ys,ranked):
    """Pearson uses exact centered cross-product sums after decimal scaling.
    For Spearman, removal changes the ranks. Rerank every retained sample.
    """
    if ranked:
        from arithmetic import ranks
        need(len(xs)<=2500,"For >2,500 points use Pearson only if scientifically appropriate, or compute a separate rank sensitivity analysis")
        def one(x,y):return _cross(ranks(x),ranks(y),False)
        return one(xs,ys),[one(xs[:i]+xs[i+1:],ys[:i]+ys[i+1:]) for i in range(len(xs))]
    return _cross(xs,ys,True)

def _cross(xs,ys,leave):
    x,y=_scaled(xs),_scaled(ys)
    sx,sy=sum(x),sum(y)
    sxx=sum(a*a for a in x)
    syy=sum(b*b for b in y)
    sxy=sum(a*b for a,b in zip(x,y))
    def coeff(n,a=0,b=0):
        if n<2:return None
        cx,cy=sx-a,sy-b
        xx=n*(sxx-a*a)-cx*cx
        yy=n*(syy-b*b)-cy*cy
        xy=n*(sxy-a*b)-cx*cy
        if xx==0 or yy==0:return None
        return (-1 if xy<0 else 1)*math.sqrt(xy*xy/(xx*yy))
    v=coeff(len(x))
    return (v,[coeff(len(x)-1,a,b) for a,b in zip(x,y)]) if leave else v

def population(d,g):
    return [r for r in d.rows if r["status"]=="used"] if g=="Pooled" and "group" in d.s else d.groups[g]

def influence(d):
    d.deletions=[]
    for z in d.stats:
        rows=population(d,z["group"])
        value,leave=_leave([r["x"] for r in rows],[r["y"] for r in rows],d.corr=="spearman")
        good=[x for x in leave if x is not None]
        low=min(good,default=None)
        high=max(good,default=None)
        z.update(r=value,loo_min=low,loo_max=high,undefined=len(rows)-len(good))
        z["loo_min_rows"]=[r["row"] for r,v in zip(rows,leave) if low is not None and v==low]
        z["loo_max_rows"]=[r["row"] for r,v in zip(rows,leave) if high is not None and v==high]
        z["reversals"]=[r["row"] for r,v in zip(rows,leave) if value and v is not None and v*value<0]
        z["stable_direction"]=None if not value or len(good)<len(rows) else all(v*value>0 for v in good)
        for r,v in zip(rows,leave):
            d.deletions.append(dict(group=z["group"],row=r["row"],key=r["key"],r_without=v,reverses=(v*value<0 if v is not None and value else None)))
    need(d.deletions,"No jointly observed pairs")
    locations={}
    for r in d.rows:
        if r["status"]=="used":locations.setdefault((r["x"],r["y"]),[]).append(r)
    d.locations=[dict(x=x,y=y,n=len(rr),counts={g:sum(v["group"]==g for v in rr) for g in d.order},
                      source_rows=[v["row"] for v in rr]) for (x,y),rr in sorted(locations.items())]

def precision(d):
    """Choose the least precision that keeps printed directions and distinct bounds."""
    if d.kind=="contrast":
        fields=(d.s.get("center","mean"),"delta","low","high")
    else:fields=("r","loo_min","loo_max")
    start=d.s.get("digits",2 if d.kind=="contrast" else 3)
    from records import keeps_boundaries
    def check(v,p):return float(fmt(v,p)) if v is not None else None
    for p in range(start,start+1 if "digits" in d.s else 8):
        ok=keeps_boundaries(d.stats,d.kind,d.s,p)
        for z in d.stats:
            values=[z[k] for k in fields if z[k] is not None]
            if any(v and not check(v,p) for v in values):ok=False
            near=[z[k] for k in fields[1 if d.kind=="contrast" else 0:] if z[k] is not None]
            if any(abs(x-y)>1.e-10 and check(x,p)==check(y,p) for x in near for y in near):ok=False
        for f in fields[:2] if d.kind=="contrast" else fields[:1]:
            v={z[f] for z in d.stats if z[f] is not None}
            if len({check(x,p) for x in v})!=len(v):ok=False
        if d.kind=="contrast" and "digits" not in d.s:
            centers={z["group"]:z[fields[0]] for z in d.stats}
            for z in d.stats:
                if z["delta"] is None:continue
                raw=[z[fields[0]],centers[z["control"]],z["delta"]]
                shown=[Decimal(fmt(v,p)) for v in raw]
                if shown[0]-shown[1]!=shown[2] and p<start+1:ok=False
        if ok:return p,False
    return start,True
