"""Recompute the main estimate from serialized CSV. Standard library only."""
from collections import Counter
from statistics import fmean,variance
from math import isclose,fsum,sqrt
import csv,json
from pathlib import Path

def ranks(seq):
    freq=Counter(seq)
    pos=0
    mid={}
    for number,n in sorted(freq.items()):
        mid[number]=pos+(n+1)/2
        pos+=n
    return [mid[v] for v in seq]

def verify(folder):
    with (folder/"analysis.csv").open(encoding="utf8",newline="") as stream:
        raw=list(csv.DictReader(stream))
    read=lambda name:json.loads((folder/name).read_text("utf8"))
    res=read("results.json")
    plan=read("plan.json")
    audit=read("cohort.json")["log"]
    with (folder/"unit-map.csv").open(encoding="utf8",newline="") as fh:
        mapping=list(csv.DictReader(fh))
    if len(raw)!=len(mapping):raise ValueError("incomplete unit map")
    accounted=[v["record"] for v in audit["excluded"]]
    for obs,link in zip(raw,mapping):
        refs=[int(x) for x in link["contributors"].split(",")]
        if obs["record"]!=str(refs[0]) or obs["record"]!=link["record"] or link["group"]!=obs["group"]:
            raise ValueError("independent row mapping mismatch")
        vals=[]
        for j in refs:
            row=audit["source_rows"][j-1]
            text=lambda k:str(row[k]).strip()
            if plan.get("group") and text(plan["group"])!=obs["group"]:raise ValueError("group assignment mismatch")
            if plan.get("pair") and text(plan["pair"])!=obs["pair"]:raise ValueError("mismatched pair")
            if audit.get("unit_column") and text(audit["unit_column"])!=link["unit"]:raise ValueError("wrong unit")
            if plan.get("x") and float(text(plan["x"]).replace("−","-"))!=float(obs["x"]):raise ValueError("predictor mismatch")
            vals.append(float(text(plan["y"]).replace("−","-")))
        if fmean(vals)!=float(obs["y"]) or float(link["value"])!=float(obs["y"]):raise ValueError("unit mean mismatch")
        accounted.extend(refs)
    if sorted(accounted)!=list(range(1,len(audit["source_rows"])+1)):
        raise ValueError("independent population mismatch")
    method=plan["method"]
    names=plan.get("order") or res["order"]
    groups=[[float(v["y"]) for v in raw if v["group"]==k] for k in names]
    means=[fmean(g) for g in groups]
    ns=list(map(len,groups))
    y=[float(v["y"]) for v in raw]
    n,k=len(raw),len(groups)
    if method!=res["method"] or n!=res["n"] or sum(ns)!=n or res["order"]!=names:raise ValueError("independent sample mismatch")
    results={}
    def compare(label,actual,expected):
        if not isclose(actual,expected,rel_tol=1e-8,abs_tol=1e-10):raise ValueError("independent recalculation disagrees: "+label)
        results[label]=actual
    for key,m,count,group in zip(names,means,ns,res["groups"]):
        if group["n"]!=count or group["group"]!=key:raise ValueError("independent group mismatch")
        compare("mean of "+key,m,group["mean"])
    if method in ("paired","welch"):
        compare("estimate",means[0]-means[1],res["estimate"])
        if method=="paired":
            byid=[{v["pair"]:float(v["y"]) for v in raw if v["group"]==key} for key in names]
            if set(byid[0])!=set(byid[1]) or 2*len(byid[0])!=n:raise ValueError("pair mismatch")
            se=sqrt(variance([v-byid[1][i] for i,v in byid[0].items()])/len(byid[0]))
        else:se=sqrt(fsum(variance(g)/len(g) for g in groups))
        compare("se",se,res["se"])
    elif method in ("linear","pearson","spearman"):
        x=[float(v["x"]) for v in raw]
        if method=="spearman":x,y=ranks(x),ranks(y)
        mx,my=fmean(x),fmean(y)
        cov=fsum((u-mx)*(v-my) for u,v in zip(x,y))/(n-1)
        denom=variance(x) if method=="linear" else sqrt(variance(x)*variance(y))
        compare("estimate",cov/denom,res["estimate"])
    elif method=="anova":
        total=variance(y)*(n-1)
        residual=fsum(variance(g)*(len(g)-1) for g in groups)
        compare("estimate",1-residual/total,res["estimate"])
        compare("F",(total/residual-1)*(n-k)/(k-1),res["F"])
    elif method=="welch_anova":
        w=[len(g)/variance(g) for g in groups]
        sw=fsum(w)
        # Express the weighted between-group sum by pairwise contrasts.
        ss=fsum(w[i]*w[j]*(means[i]-means[j])**2 for i in range(k) for j in range(i))/sw
        b=fsum(((sw-v)/sw)**2/(size-1) for v,size in zip(w,ns))
        compare("F",ss/(k-1)/(1+2*(k-2)*b/(k*k-1)),res["F"])
    elif method=="kruskal":
        ranked=ranks(y)
        sums=[fsum(v for v,row in zip(ranked,raw) if row["group"]==key) for key in names]
        adj=1-fsum(m**3-m for m in Counter(y).values())/(n**3-n)
        h=(12*fsum(t*t/m for t,m in zip(sums,ns))/(n*(n+1))-3*(n+1))/adj
        compare("H",h,res["H"])
    return dict(method=method,n=n,recomputed=results,scope="Primary estimates and counts, not p values or confidence intervals")

if __name__=="__main__":
    import sys
    print(json.dumps(verify(Path(sys.argv[1])),ensure_ascii=False,indent=2))
