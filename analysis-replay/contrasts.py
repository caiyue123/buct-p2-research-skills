"""Estimate differences from independent units, not technical replicates."""
from math import fsum,isfinite,isclose
from statistics import fmean
import csv
from cohort import table,get


def match(rows,order):
    """Group -> {unit: observation}. Refuse ambiguous or incomplete pairs."""
    if len(order)!=2 or len(set(order))!=2:raise ValueError("two distinct conditions required")
    by={g:{} for g in order}
    for row in rows:
        key=row["pair"]
        if not key or row["group"] not in by:raise ValueError("missing pair or unexpected condition")
        target=by[row["group"]]
        if key in target:raise ValueError("repeated pair and condition: "+str(key))
        target[key]=row
    a,b=map(by.get,order)
    if a.keys()!=b.keys():raise ValueError("unmatched pairs; resolve per protocol")
    return [(k,a[k],b[k]) for k in sorted(a)]


def complete(rows,order,excluded):
    """Apply only a requested complete-pair restriction after record-level exclusions."""
    if len(order)!=2 or len(set(order))!=2:raise ValueError("specify two ordered conditions")
    seen=set()
    for r in rows:
        unit=r["pair"]
        if r["group"] not in order:raise ValueError("unexpected condition "+r["group"])
        k=unit,r["group"]
        if k in seen:raise ValueError("repeated pair and condition: "+str(k))
        seen.add(k)
    keep=[]
    for r in rows:
        if all((r["pair"],g) in seen for g in order):keep.append(r)
        else:excluded[r["record"]-1]=["pair:incomplete"]
    return keep


def tolerance(value,scale):
    if value is None:return 1e-12*scale
    if type(value) not in (int,float) or not isfinite(value) or value<0:
        raise ValueError("zero_atol must be a finite nonnegative number in outcome units")
    return float(value)


def leave_one_out(first,second,paired=False,*,zero_atol=None):
    """Two mappings {unit ID: numerical endpoint}. Signed effects use first minus second.
    Independent group IDs must be unique across arms. Paired IDs must agree.
    Returns every deletion, including ties. zero_atol sets the inclusive neutral band for signs only."""
    a,b=({k:float(x) for k,x in group.items()} for group in (first,second))
    if min(len(a),len(b))<2 or any(not isfinite(x) for g in (a,b) for x in g.values()):
        raise ValueError("need at least two finite observations per condition")
    if paired:
        if a.keys()!=b.keys():raise ValueError("paired keys differ")
        a={k:v-b[k] for k,v in a.items()}
        b={k:0. for k in a}
    elif a.keys() & b.keys():raise ValueError("overlapping independent IDs")
    ma,mb=fmean(a.values()),fmean(b.values())
    full=ma-mb
    deleted={k:full+(ma-x)/(len(a)-1) for k,x in a.items()}
    if not paired:deleted.update({k:full+(x-mb)/(len(b)-1) for k,x in b.items()})
    lo,hi=min(deleted.values()),max(deleted.values())
    # Do not call arithmetic noise a reversal.
    eps=tolerance(zero_atol,max([abs(full),abs(lo),abs(hi)]+[abs(x) for g in (a,b) for x in g.values()]))
    return dict(estimate=full,minimum=lo,maximum=hi,zero_atol=eps,
                reversal=bool((full>eps and lo < -eps) or (full< -eps and hi>eps)),
                deletions=deleted)


def compare(first,second,*,paired=False,alpha=.05,zero_atol=None):
    """Compute + independently check a two-sided t contrast on cleaned unit maps."""
    from estimate import contrast
    from scipy.stats import ttest_rel,ttest_ind
    import numpy as np
    if not 0<alpha<1:raise ValueError("invalid alpha")
    sensitivity=leave_one_out(first,second,paired,zero_atol=zero_atol)
    a=np.array([float(v) for v in first.values()])
    b=np.array([float(second[k]) for k in (first if paired else second)])
    res=contrast(a,b,alpha,paired)
    test=ttest_rel(a,b) if paired else ttest_ind(a,b,equal_var=False)
    check_t(test,res,alpha)
    if not isclose(res["estimate"],sensitivity["estimate"],rel_tol=1e-9,abs_tol=1e-11):
        raise ValueError("mean difference mismatch")
    return {**res,"influence":sensitivity,"n_first":len(a),"n_second":len(b)}


def check_t(check,r,alpha):
    expected=[check.statistic,check.pvalue,check.df,*check.confidence_interval(1-alpha)]
    if not all(isclose(u,v,rel_tol=1e-8,abs_tol=1e-12) for u,v in zip(expected,[r["t"],r["p"],r["df"],*r["ci"]],strict=True)):
        raise ValueError("t, df, p or interval mismatch")


def influence(plan,data,res,out):
    paired=plan["method"]=="paired"
    if not paired and plan["method"]!="welch":raise ValueError("influence requires paired or Welch mean difference")
    order=data["order"]
    rows=data["rows"]
    if paired:
        pairs=match(rows,order)
        a,b=({r[0]:r[i]["y"] for r in pairs} for i in (1,2))
        links={k:[x["record"],y["record"]] for k,x,y in pairs}
    else:
        a,b=({str(r["record"]):r["y"] for r in rows if r["group"]==g} for g in order)
        links={str(r["record"]):[r["record"]] for r in rows}
    info=leave_one_out(a,b,paired,zero_atol=plan.get("zero_atol"))
    entries=info.pop("deletions")
    if not isclose(info["estimate"],res["estimate"],rel_tol=1e-9,abs_tol=1e-11):raise ValueError("contrast mismatch")
    ids=plan.get("key",[])
    raw=data["log"]["source_rows"]
    def label(k):
        if paired or not ids:return k
        return "/".join(str(raw[int(k)-1][col]) for col in ids)
    table(out/"sensitivity.csv",["unit","records","estimate_without","shift"],
          [[label(k),",".join(map(str,links[k])),v,v-info["estimate"]] for k,v in entries.items()])
    info.update(n_units=len(entries),low_unit=label(min(entries,key=entries.get)),high_unit=label(max(entries,key=entries.get)))
    res["influence"]=info


def audit_contrast(folder,r):
    """Read the saved cohort. Reconstruct paired inputs and independently check t, CI and p."""
    from scipy.stats import ttest_rel,ttest_ind
    with (folder/"analysis.csv").open(encoding="utf8",newline="") as f:rows=list(csv.DictReader(f))
    paired=r["method"]=="paired"
    if paired:
        pairs=match(rows,r["order"])
        a,b=([float(t[i]["y"]) for t in pairs] for i in (1,2))
        check=ttest_rel(a,b)
        groups={f"{x['record']},{y['record']}":float(x["y"])-float(y["y"]) for _,x,y in pairs}
    else:
        a,b=([float(v["y"]) for v in rows if v["group"]==g] for g in r["order"])
        check=ttest_ind(a,b,equal_var=False)
        groups={v["record"]:(i,float(v["y"])) for i,g in enumerate(r["order"]) for v in rows if v["group"]==g}
    check_t(check,r,r["alpha"])
    if "influence" not in r:return
    with (folder/"sensitivity.csv").open(encoding="utf8",newline="") as f:items=list(csv.DictReader(f))
    if len(items)!=len(groups) or set(groups)!={v["records"] for v in items}:raise ValueError("deletion units differ")
    sums=[fsum(a),fsum(b)]
    diff=fsum(groups.values()) if paired else None
    for v in items:
        x=groups[v["records"]]
        if paired:value=(diff-x)/(len(a)-1)
        elif x[0]==0:value=(sums[0]-x[1])/(len(a)-1)-sums[1]/len(b)
        else:value=sums[0]/len(a)-(sums[1]-x[1])/(len(b)-1)
        if not isclose(value,float(v["estimate_without"]),abs_tol=1e-10,rel_tol=1e-8) or not isclose(float(v["shift"]),value-r["estimate"],abs_tol=1e-10,rel_tol=1e-8):
            raise ValueError("deletion effect mismatch")
    values=[float(v["estimate_without"]) for v in items]
    info=r["influence"]
    plan=get(folder/"plan.json")
    scale=max([abs(info["estimate"])]+[abs(v) for v in values]+[abs(u) for u in (groups.values() if paired else a+b)])
    eps=tolerance(plan.get("zero_atol"),scale)
    if info["zero_atol"]!=eps:raise ValueError("deletion threshold mismatch")
    flip=(r["estimate"]>eps and min(values)<-eps) or (r["estimate"]<-eps and max(values)>eps)
    if not isclose(info["estimate"],r["estimate"],rel_tol=1e-9,abs_tol=1e-11) or info["reversal"]!=flip:
        raise ValueError("deletion direction mismatch")
    if (info["n_units"]!=len(values) or info["minimum"]!=min(values) or info["maximum"]!=max(values)
            or info["low_unit"]!=items[values.index(min(values))]["unit"] or info["high_unit"]!=items[values.index(max(values))]["unit"]):
        raise ValueError("deletion summary mismatch")
