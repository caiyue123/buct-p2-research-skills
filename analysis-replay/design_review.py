"""Protocol-driven checks for nested measurements, paired designs and inherited claims.

Requires an independently documented design. A repeated ID alone cannot identify the
experimental unit. No automatic inference of missingness, randomization or causality.
"""
from collections import defaultdict
from math import isfinite,isclose
from statistics import fmean,median,mean
from decimal import Decimal,InvalidOperation
from fractions import Fraction


def _number(x):
    if isinstance(x,bool):raise ValueError("boolean is not a measurement")
    y=float(x)
    if not isfinite(y):raise ValueError("nonfinite number")
    return y


def _exact(x):
    """Use original decimal inputs. A binary float has already lost information."""
    if isinstance(x,Fraction):return x
    if type(x) is int:return Fraction(x)
    if not isinstance(x,(str,Decimal)):
        raise TypeError("exact comparison requires decimal text, Decimal, integer or Fraction")
    try:
        decimal=Decimal(x)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal") from exc
    if not decimal.is_finite():raise ValueError("nonfinite decimal")
    return Fraction(decimal)


def _key(row,names):
    key=tuple(row[field] for field in names)
    if not key or any(v is None or not str(v).strip() for v in key):
        raise ValueError("missing key in "+str(names))
    return key


def collapse(rows,*,keys,value,minimum=1,method="mean",identity=None,exact=False):
    """One row per group, at one declared level. Apply again to aggregate nested levels.

    Input has already been filtered for the relevant endpoint and converted to one unit.
    Optional identity fields identify retransmissions, which must agree in every field.
    Returns (accepted, short_groups, duplicate_occurrences). Output has keys, value, count.
    Pass exact=True at every level for rational endpoints from decimal strings.
    Use floats separately for inference and figure serialization.
    """
    if isinstance(keys,str) or not keys or len(keys)!=len(set(keys)) or value=="count" or {value,"count"} & set(keys):
        raise ValueError("give distinct grouping fields, separate from value and count")
    if type(minimum) is not int or minimum<1:raise ValueError("invalid minimum")
    if identity is not None and (not identity or isinstance(identity,str)):raise ValueError("identity must list the full observation key")
    if method not in ("mean","median"):raise ValueError("specify mean or median")
    seen={}; bins=defaultdict(list);duplicates=[]
    for n,row in enumerate(rows,1):
        if identity is not None:
            k=_key(row,identity)
            if k in seen:
                old,i=seen[k]
                if row!=old:raise ValueError(f"conflicting key {k} at {i} and {n}")
                duplicates.append(dict(key=k,first=i,repeat=n))
                continue
            seen[k]=(dict(row),n)
        bins[_key(row,keys)].append(_exact(row[value]) if exact else _number(row[value]))
    valid=[];short=[]
    aggregate=(mean if exact else fmean) if method=="mean" else median
    for k,vals in bins.items():
        row=dict(zip(keys,k))
        row["count"]=len(vals)
        if len(vals)<minimum:short.append(row)
        else:
            row[value]=aggregate(vals)
            valid.append(row)
    return valid,short,duplicates


def align(rows,*,unit,condition,value,order,design,incomplete="error"):
    """Prepare first minus second maps after aggregation. Pair only by the full key."""
    if design not in ("paired","independent") or incomplete not in ("error","complete"):
        raise ValueError("explicit design and incomplete-pair handling required")
    if isinstance(order,str) or len(order)!=2 or len(set(order))!=2:raise ValueError("two ordered conditions required")
    if not unit or isinstance(unit,str) or condition in unit:raise ValueError("list the independent unit columns")
    if design=="independent" and incomplete!="error":raise ValueError("only pairs can have missing partners")
    groups={g:{} for g in order}
    for row in rows:
        key=_key(row,unit)
        name=row[condition]
        if name not in groups:raise ValueError(f"unplanned condition {name}")
        if key in groups[name]:raise ValueError(f"more than one endpoint per unit and condition {key} {name}")
        groups[name][key]=_number(row[value])
    first,second=(groups[g] for g in order)
    dropped=[]
    if design=="independent":
        if first.keys() & second.keys():raise ValueError("shared IDs across independent arms; verify allocation unit")
    else:
        for local,other,missing in [(first,second,order[1]),(second,first,order[0])]:
            for k in list(local):
                if k not in other:
                    if incomplete=="error":raise ValueError(f"unmatched {k}")
                    dropped.append(dict(unit=k,missing=missing))
                    del local[k]
        second={k:second[k] for k in first}
    if min(len(first),len(second))<2:raise ValueError("insufficient independent units")
    return first,second,dropped


def changed_endpoints(before,after,*,unit,condition,value,atol,complete=None):
    """Keys with membership changes or an absolute endpoint delta strictly above atol.

    Use original decimal values / exact aggregates for both input tables. Optional
    complete names the required conditions for a matched design. No t-test required.
    """
    if not unit or isinstance(unit,str) or len(set(unit))!=len(unit) or condition in unit or value in unit or condition==value:
        raise ValueError("distinct unit, condition and endpoint fields required")
    tol=_exact(atol)
    if tol<0:raise ValueError("negative absolute tolerance")
    if complete is not None:
        if isinstance(complete,str) or len(complete)<2 or len(set(complete))!=len(complete):
            raise ValueError("list the distinct required conditions")
        complete=set(complete)
    def index(rows):
        result=defaultdict(dict)
        for row in rows:
            k=_key(row,unit)
            c=_key(row,[condition])[0]
            if complete is not None and c not in complete:raise ValueError(f"unplanned condition {c}")
            if c in result[k]:raise ValueError(f"duplicate endpoint {k} {c}")
            result[k][c]=_exact(row[value])
        return {k:v for k,v in result.items() if complete is None or v.keys()==complete}
    a,b=index(before),index(after)
    return {k for k in a.keys()|b.keys() if k not in a or k not in b or a[k].keys()!=b[k].keys()
            or any(abs(v-b[k][c])>tol for c,v in a[k].items())}


def holm(pvalues):
    """Adjusted p-values for one prespecified family of valid two-sided or one-sided tests."""
    if not pvalues:raise ValueError("empty family")
    pairs=[(k,_number(v)) for k,v in pvalues.items()]
    if any(p<0 or p>1 for _,p in pairs):raise ValueError("invalid p")
    high=0.;out={}
    for i,(name,p) in enumerate(sorted(pairs,key=lambda pair:pair[1])):
        high=min(1.,max(high,(len(pairs)-i)*p))
        out[name]=high
    return out


def check_claim(recorded,replayed,reference,*,fields,rel_tol=1e-8,abs_tol=1e-10):
    """Fieldwise comparison only. Unknown means unavailable, never an attribution of intent.
    Reference must come from independent reconstruction against the archived inputs.
    For rounded claims use tolerances justified by their printed precision.
    """
    def result(left,right,k):
        if left is None or right is None or k not in left or k not in right:return "unknown"
        a,b=left[k],right[k]
        if a is None or b is None:return "unknown"
        if type(a) in (int,float) and type(b) in (int,float):
            if not (isfinite(a) and isfinite(b)):return "invalid"
            same=isclose(a,b,rel_tol=rel_tol,abs_tol=abs_tol)
        else:same=type(a)==type(b) and a==b
        return "match" if same else "differ"
    return {k:dict(record_vs_replay=result(recorded,replayed,k),
                   replay_vs_reference=result(replayed,reference,k),
                   record_vs_reference=result(recorded,reference,k)) for k in fields}
