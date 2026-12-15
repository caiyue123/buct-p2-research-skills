"""Small reusable estimands for open-ended questions. No network or case-specific data."""
from collections import defaultdict
from math import isfinite, fsum, sqrt, isclose
from statistics import mean, stdev
from scipy.stats import t


def number(x):
    val=float(x)
    if not isfinite(val):
        raise ValueError("non-finite input")
    return val


def band(x):
    """Input an exact value or closed lower/upper bounds."""
    lo,hi=map(number,x if isinstance(x,(tuple,list)) else (x,x))
    if lo>hi:raise ValueError("inverted limits")
    return lo,hi


def envelope(items,weights=None):
    """Extrema of a weighted mean. Each value can vary independently within its stated limits."""
    items=list(map(band,items))
    w=[1.]*len(items) if weights is None else [number(x) for x in weights]
    if len(items)!=len(w) or any(x<0 for x in w) or fsum(w)<=0:
        raise ValueError("one nonnegative weight per item and positive total required")
    return tuple(fsum(x*v[i] for x,v in zip(w,items))/fsum(w) for i in range(2))


def difference(a,b):
    """A minus B. Given independent feasible ranges. Do not subtract sampling CI endpoints."""
    la,ha=band(a)
    lb,hb=band(b)
    return la-hb,ha-lb


def compare(limits,reference=0):
    lo,hi=band(limits)
    ref=number(reference)
    if lo>ref:return "above"
    if hi<ref:return "below"
    if hi==lo==ref:return "equal"
    return "touches" if ref in (lo,hi) else "straddles"


def matched(records,levels,confidence=.95):
    """Iterable of (independent ID, condition, reading or None). Contrast second minus first.
    Technical readings are averaged. Independent complete units contribute equally.
    Include null rows for planned units with no usable observations.
    """
    a,b=levels
    if a==b or not 0<confidence<1:raise ValueError("distinct conditions and valid confidence required")
    sums=defaultdict(lambda:{a:[],b:[]})
    for key,side,y in records:
        if key is None or key=="" or side not in (a,b):raise ValueError("unknown unit or condition")
        row=sums[key]
        if y is not None:row[side].append(number(y))
    rows=[]
    for key,v in sums.items():
        one,two=[mean(v[k]) if v[k] else None for k in (a,b)]
        rows.append(dict(id=key,first=one,second=two,n_first=len(v[a]),n_second=len(v[b]),
                         change=None if None in (one,two) else two-one))
    obs=[x["change"] for x in rows if x["change"] is not None]
    n=len(obs)
    m=mean(obs) if n else None
    half=float(t.isf((1-confidence)*.5,n-1))*stdev(obs)/sqrt(n) if n>1 else None
    return dict(estimate=m,n=n,total=len(rows),confidence=confidence,
                low=m-half if n>1 else None,high=m+half if n>1 else None,units=rows)


def standardize(cells,weights):
    """Direct standardization of binary rates. cells maps stratum to (successes, valid trials).
    Weights are desired shares summing to 1. Missing strata get full feasible bounds.
    Fixed observed stratum rates, no sampling uncertainty. Results are fractions.
    """
    w={k:number(v) for k,v in weights.items()}
    if min(w.values(),default=-1)<0 or not isclose(fsum(w.values()),1,abs_tol=1e-9,rel_tol=0):
        raise ValueError("provide complete, normalized target shares")
    if set(cells)-set(w):raise ValueError("unmapped stratum, use explicit weight zero if intentional")
    known=[];holes=[];trace=[];reps=hits=0
    for k,f in w.items():
        a,b=map(number,cells.get(k,(0,0)))
        if not (a.is_integer() and b.is_integer() and 0<=a<=b):raise ValueError("invalid binary counts")
        r=a/b if b else None
        if b:known.append(r*f)
        elif f:holes.append(f)
        trace.append(dict(stratum=k,weight=f,hits=int(a),n=int(b),rate=r))
        hits+=int(a);reps+=int(b)
    low=fsum(known)
    return dict(estimate=None if holes else low,low=low,high=low+fsum(holes),
                pooled=hits/reps if reps else None,unsupported=fsum(holes),cells=trace)

