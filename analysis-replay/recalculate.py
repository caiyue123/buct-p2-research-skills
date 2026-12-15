"""Audit exported CSV values. Point estimates use only the standard library."""
from collections import Counter
import csv
from itertools import combinations
import json
from math import atanh, fsum, isclose, isfinite, sqrt, tanh
from pathlib import Path
from statistics import fmean, NormalDist, variance


def ranks(seq):
    pos=0
    mid={}
    for number,n in sorted(Counter(seq).items()):
        mid[number]=pos+(n+1)/2
        pos+=n
    return [mid[v] for v in seq]


def bootstrap(x,y,seed,alpha):
    """Replay the planned draws. Rebuild midranks from counts on each draw."""
    import numpy as np
    rng=np.random.default_rng(seed)
    n=len(x)
    codes=[np.unique(a,return_inverse=True)[1] for a in (x,y)]
    samples=[]
    for _ in range(2000):
        idx=rng.integers(n,size=n)
        centered=[]
        for ids in codes:
            selected=ids[idx]
            counts=np.bincount(selected)
            # Twice the centered midrank for each distinct value.
            centered.append((2*counts.cumsum()-counts-n)[selected].astype(float))
        a,b=centered
        scale=sqrt((a@a)*(b@b))
        if scale:
            samples.append(float(a@b)/scale)
    if len(samples)<1800:
        raise ValueError("too many degenerate bootstrap replicates")
    samples.sort()
    def percentile(q):
        position=q*(len(samples)-1)
        i=int(position)
        return samples[i]+(position-i)*(samples[min(i+1,len(samples)-1)]-samples[i])
    return len(samples),[percentile(alpha/2),percentile(1-alpha/2)]


def welch(a,b):
    u,v=variance(a)/len(a),variance(b)/len(b)
    if u+v<=0:
        raise ValueError("no estimable standard error")
    ratio=u/(u+v)
    df=1/(ratio**2/(len(a)-1)+(1-ratio)**2/(len(b)-1))
    return fmean(a)-fmean(b),sqrt(u+v),df


def t_interval(special,estimate,se,df,alpha):
    # Invert the two-sided beta tail rather than the 1-alpha/2 quantile.
    ratio=float(special.betainccinv(.5,df/2,alpha))
    complement=float(special.betaincinv(df/2,.5,alpha))
    if ratio<=0 or complement<=0:
        raise ValueError("interval outside numerical resolution")
    half=se*sqrt(df*ratio/complement)
    return [estimate-half,estimate+half]


def t_check(special,estimate,se,df,alpha):
    if not se>0:
        raise ValueError("zero variance of paired differences")
    t=estimate/se
    p=float(special.betaincc(.5,df/2,t*t/(df+t*t)) if t*t<df
            else special.betainc(df/2,.5,df/(df+t*t)))
    return dict(estimate=estimate,se=se,t=t,df=df,p=p,ci=t_interval(special,estimate,se,df,alpha))


def pairwise(special,groups,names,alpha):
    pairs=[]
    count=len(groups)*(len(groups)-1)//2
    for i,j in combinations(range(len(groups)),2):
        args=welch(groups[i],groups[j])
        item=t_check(special,*args,alpha)
        item.update(first=names[i],second=names[j],bonferroni_ci=t_interval(special,*args,alpha/count))
        pairs.append(item)
    adjusted=0.
    for i,item in enumerate(sorted(pairs,key=lambda v:v["p"])):
        adjusted=max(adjusted,(count-i)*item["p"])
        item["holm_p"]=min(1.,adjusted)
    return pairs


def verify(folder):
    folder=Path(folder)
    with (folder/"analysis.csv").open(encoding="utf8",newline="") as stream:
        raw=list(csv.DictReader(stream))
    def read(name):
        return json.loads((folder/name).read_text("utf-8-sig"))
    res=read("results.json")
    plan=read("plan.json")
    method=plan["method"]
    names=plan.get("order") or res["order"]
    groups=[[float(v["y"]) for v in raw if v["group"]==key] for key in names]
    ns=list(map(len,groups))
    y=[float(v["y"]) for v in raw]
    n,k=len(raw),len(groups)
    if (method!=res["method"] or n!=res["n"] or sum(ns)!=n or res["order"]!=names
            or not k or not min(ns) or len(set(names))!=k or len(res["groups"])!=k
            or not all(map(isfinite,y))):
        raise ValueError("independent sample mismatch")
    means=[fmean(g) for g in groups]
    results={}
    checked=[]

    def compare(label,actual,expected,field=None):
        """Never give a probability an absolute tolerance, even near zero."""
        if isinstance(actual,list):
            if isinstance(expected,list) and len(actual)==len(expected):
                for i,(a,b) in enumerate(zip(actual,expected)):
                    compare(f"{label}[{i}]",a,b,field)
                return
        elif isinstance(actual,dict):
            if isinstance(expected,dict):
                for name,val in actual.items():
                    compare(f"{label}.{name}",val,expected.get(name),name)
                return
        elif isinstance(actual,str):
            if actual==expected:return
        elif field in ("valid_bootstrap","n_pairs"):
            if type(expected) is int and actual==expected:return
        elif type(expected) in (int,float) and isfinite(expected) and isfinite(actual):
            probability=field in ("p","holm_p")
            if (not probability or 0<=expected<=1) and isclose(actual,expected,rel_tol=1e-8,abs_tol=0 if probability else 1e-10):
                return
        raise ValueError("independent recalculation disagrees: "+label)

    def check(**items):
        for key,value in items.items():
            compare(key,value,res.get(key),key)
            results[key]=value
            if key in ("p","df","ci","welch_pairs"):
                checked.append(key)

    for key,m,count,group in zip(names,means,ns,res["groups"]):
        if group["n"]!=count or group["group"]!=key:raise ValueError("independent group mismatch")
        label="mean of "+key
        compare(label,m,group["mean"])
        results[label]=m
    alpha=float(plan.get("alpha",.05))
    if not 0<alpha<1 or res.get("alpha")!=alpha:
        raise ValueError("independent recalculation disagrees: alpha")
    special=None
    if method!="describe":
        try:
            from scipy import special
        except ModuleNotFoundError as exc:
            if exc.name!="scipy":raise
    if method in ("welch","paired","anova","welch_anova","kruskal") and (k<2 or min(ns)<2):
        raise ValueError("insufficient replication by group")

    if method in ("paired","welch"):
        if k!=2:raise ValueError("need two groups")
        if method=="paired":
            byid=[{v["pair"]:float(v["y"]) for v in raw if v["group"]==key} for key in names]
            if "" in byid[0] or set(byid[0])!=set(byid[1]) or 2*len(byid[0])!=n:
                raise ValueError("pair mismatch")
            differences=[v-byid[1][i] for i,v in byid[0].items()]
            estimate,se,df=fmean(differences),sqrt(variance(differences)/len(differences)),len(differences)-1
            check(n_pairs=len(differences))
        else:
            estimate,se,df=welch(*groups)
        if not se>0:raise ValueError("zero variance of paired differences")
        if special:
            check(**t_check(special,estimate,se,df,alpha))
        else:
            check(estimate=estimate,se=se)
    elif method in ("linear","pearson","spearman"):
        x=[float(v["x"]) for v in raw]
        if n<4 or not all(map(isfinite,x)):
            raise ValueError("need at least four finite pairs")
        if method=="spearman":
            x,y=ranks(x),ranks(y)
        mx,my=fmean(x),fmean(y)
        dx,dy=[u-mx for u in x],[v-my for v in y]
        xx,yy=fsum(u*u for u in dx),fsum(v*v for v in dy)
        if min(xx,yy)<=0:raise ValueError("constant input")
        xy=fsum(u*v for u,v in zip(dx,dy))
        df=n-2
        if method=="linear":
            slope=xy/xx
            check(estimate=slope,intercept=my-slope*mx)
            if special:
                rss=fsum((v-u*slope)**2 for u,v in zip(dx,dy))
                if not rss>0:raise ValueError("no estimable residual variance for linear inference")
                se=sqrt(rss/df/xx)
                check(r2=1-rss/yy,se=se,df=df,p=float(2*special.stdtr(df,-abs(slope/se))),
                      ci=t_interval(special,slope,se,df,alpha))
        else:
            r=max(-1.,min(1.,xy/sqrt(xx*yy)))
            if method=="pearson" and abs(r)>1-1e-14:
                # An exactly affine data set can round down from |r| = 1.
                from fractions import Fraction
                i=next(i for i,u in enumerate(x) if u!=x[0])
                x0,y0=Fraction(x[0]),Fraction(y[0])
                slope=(Fraction(y[i])-y0)/(Fraction(x[i])-x0)
                if all(Fraction(v)-y0==slope*(Fraction(u)-x0) for u,v in zip(x,y)):
                    r=1. if slope>0 else -1.
            check(estimate=r)
            if special:
                # Exact Pearson null, also the t approximation on tied midranks.
                p=float(special.betaincc(.5,df/2,r*r) if abs(r)<.5
                        else special.betainc(df/2,.5,(1-abs(r))*(1+abs(r))))
                check(df=df,p=p)
                if method=="pearson":
                    z=-NormalDist().inv_cdf(alpha/2)/sqrt(n-3)
                    ci=[tanh(atanh(r)+d) for d in (-z,z)] if abs(r)<1 else [r,r]
                else:
                    seed=plan.get("seed",417)
                    if type(seed) is not int or seed<0 or res.get("seed")!=seed:
                        raise ValueError("bootstrap seed mismatch")
                    valid,ci=bootstrap(x,y,seed,alpha)
                    check(valid_bootstrap=valid)
                check(ci=ci)
    elif method in ("anova","welch_anova"):
        if method=="anova":
            within=fsum(variance(g)*(len(g)-1) for g in groups)
            if not within>0:raise ValueError("no estimable within-group variance")
            weights=ns
            df2=n-k
        else:
            variances=list(map(variance,groups))
            if min(variances)<=0:raise ValueError("Welch weights undefined at zero variance")
            weights=[size/v for size,v in zip(ns,variances)]
            sw=fsum(weights)
            b=fsum(((sw-v)/sw)**2/(size-1) for v,size in zip(weights,ns))
            df2=(k*k-1)/(3*b)
        # Pairwise contrasts avoid subtracting almost equal total and residual sums.
        sw=fsum(weights)
        ss=fsum(weights[i]/sw*weights[j]*(means[i]-means[j])**2 for i,j in combinations(range(k),2))
        if method=="anova":
            f=ss/(k-1)/(within/df2)
            check(estimate=ss/(ss+within))
        else:
            f=ss/(k-1)/(1+2*(k-2)*b/(k*k-1))
        check(F=f)
        if special:
            u=(k-1)*f
            p=float(special.betaincc((k-1)/2,df2/2,u/(df2+u)) if u<df2
                    else special.betainc(df2/2,(k-1)/2,df2/(df2+u)))
            check(df=[k-1,df2],p=p)
            if plan.get("pairwise",True):
                check(welch_pairs=pairwise(special,groups,names,alpha))
            elif "welch_pairs" in res:
                raise ValueError("unexpected pairwise comparisons")
    elif method=="kruskal":
        ranked=ranks(y)
        sums=[fsum(v-(n+1)/2 for v,row in zip(ranked,raw) if row["group"]==key) for key in names]
        adj=1-fsum(m**3-m for m in Counter(y).values())/(n**3-n)
        if adj<=0:raise ValueError("all observations identical")
        h=12*fsum(t*t/m for t,m in zip(sums,ns))/(n*(n+1)*adj)
        check(H=h,estimate=(h-k+1)/(n-k))
        if special:
            check(df=k-1,p=float(special.gammaincc((k-1)/2,h/2)))
    elif method!="describe":
        raise ValueError("unsupported method")
    scope="Group counts, means and applicable primary estimates"
    if checked:
        scope+=", inference checked with SciPy special functions: "+", ".join(checked)
    elif method!="describe":
        scope+=". SciPy unavailable, inference unchecked"
    return dict(method=method,n=n,recomputed=results,scope=scope,inference_checked=checked)


if __name__=="__main__":
    import sys
    print(json.dumps(verify(Path(sys.argv[1])),ensure_ascii=False,indent=2,allow_nan=False))
