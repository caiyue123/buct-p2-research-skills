"""Prespecified analysis, not significance-driven method selection."""
from cohort import cohort,get,put,save_cohort
import numpy as np
import scipy
from scipy import stats
import math
import itertools
from pathlib import Path
import argparse


def normal(a):
    if len(a)<3 or len(a)>5000 or np.ptp(a)==0:
        return None
    return float(stats.shapiro(a).pvalue)


def interval(est,se,df,alpha):
    half=float(stats.t.ppf(1-alpha/2,df))*se
    return [est-half,est+half]


def contrast(a,b,alpha,paired=False):
    na,nb=len(a),len(b)
    if min(na,nb)<2:
        raise ValueError("need at least two observations per arm")
    delta=float(np.mean(a-b)) if paired else float(a.mean()-b.mean())
    va,vb=a.var(ddof=1),b.var(ddof=1)
    if paired:
        sd=float(np.std(a-b,ddof=1))
        se,df=sd/math.sqrt(na),na-1
    else:
        aa,bb=va/na,vb/nb
        if aa+bb==0:
            raise ValueError("no estimable standard error")
        se=math.sqrt(aa+bb)
        df=(aa+bb)**2/(aa**2/(na-1)+bb**2/(nb-1))
        sd=math.sqrt(((na-1)*va+(nb-1)*vb)/(na+nb-2))
    if not se:
        raise ValueError("zero variance of paired differences")
    t=delta/se
    return dict(effect="mean difference",estimate=delta,se=se,t=t,df=df,
                standardized_type="dz" if paired else "pooled Cohen d",standardized=delta/sd,
                p=float(2*stats.t.sf(abs(t),df)),ci=interval(delta,se,df,alpha))


def analyse(c,d):
    method=c["method"]
    alpha=float(c.get("alpha",.05))
    if not 0<alpha<1:
        raise ValueError("alpha must be between zero and one")
    names=d["order"]
    rows=d["rows"]
    n=len(rows)
    k=len(names)
    arrays=[np.array([r["y"] for r in rows if r["group"]==g]) for g in names]
    res=dict(method=method,scipy=scipy.__version__,design=c["design"],unit=c["unit"],order=names,
             n=n,alpha=alpha,groups=d["summary"],normality_p=[normal(a) for a in arrays],
             excluded=len(d["log"]["excluded"]),iqr_review_only=d["log"]["iqr_review_only"])
    if method=="describe":
        return res
    if not c.get("independence_basis"):
        raise ValueError("document independent sampling units or pairs first")
    res["independence_basis"]=c["independence_basis"]
    if c.get("pair") and method!="paired":
        raise ValueError("paired design cannot use independent observations")
    if method in ("pearson","spearman","linear"):
        if not c.get("x") or not c.get("x_unit") or n<4 or (k>1 and not c.get("pool_basis")):
            raise ValueError("need x, x_unit, at least 4 pairs, explicit basis if pooling groups")
        x=np.array([r["x"] for r in rows])
        y=np.array([r["y"] for r in rows])
        if min(np.ptp(x),np.ptp(y))==0:
            raise ValueError("constant input")
        res.update(x=c["x"],x_unit=c["x_unit"],pool_basis=c.get("pool_basis"))
        if method=="linear":
            f=stats.linregress(x,y)
            residual=y-f.intercept-x*f.slope
            res.update(effect="OLS slope",estimate=f.slope,intercept=f.intercept,r2=f.rvalue**2,
                       df=n-2,p=f.pvalue,se=f.stderr,ci=interval(f.slope,f.stderr,n-2,alpha),
                       residual_normality_p=normal(residual),effect_unit=c["unit"]+"/"+c["x_unit"])
        elif method=="pearson":
            r,p=stats.pearsonr(x,y)
            z=stats.norm.ppf(1-alpha/2)/math.sqrt(n-3)
            ci=np.tanh(np.arctanh(r)+np.array([-z,z])).tolist() if abs(r)<1 else [float(r)]*2
            res.update(effect="Pearson r",estimate=r,df=n-2,p=p,ci=ci,ci_method="Fisher z",effect_unit="1")
        else:
            r,p=stats.spearmanr(x,y)
            rng=np.random.default_rng(c.get("seed",417))
            samples=[]
            for _ in range(2000):
                i=rng.integers(n,size=n)
                if np.ptp(x[i]) and np.ptp(y[i]):
                    samples.append(stats.spearmanr(x[i],y[i])[0])
            if len(samples)<1800:
                raise ValueError("too many degenerate bootstrap replicates")
            res.update(effect="Spearman rho",estimate=r,p=p,p_method="asymptotic",effect_unit="1",
                       ci=np.quantile(samples,[alpha/2,1-alpha/2]).tolist(),ci_method="pairs percentile bootstrap",
                       valid_bootstrap=len(samples),seed=c.get("seed",417))
        return res
    if k<2 or min(map(len,arrays))<2:
        raise ValueError("insufficient replication by group")
    if method=="paired":
        if k!=2 or not c.get("pair"):
            raise ValueError("two levels and a subject column required")
        links=[{r["pair"]:r["y"] for r in rows if r["group"]==g} for g in names]
        if set(links[0])!=set(links[1]) or sum(map(len,links))!=n:
            raise ValueError("unmatched or repeated pairs; resolve explicitly")
        arrays=[np.array([link[id] for id in sorted(link)]) for link in links]
        res.update(n_pairs=len(links[0]),difference_normality_p=normal(arrays[0]-arrays[1]))
    elif all(len(a)>=3 for a in arrays) and any(np.ptp(a)>0 for a in arrays):
        dist=[np.abs(a-np.median(a)) for a in arrays]
        if any(np.ptp(z) for z in dist):
            res["levene_median_p"]=stats.levene(*arrays,center="median").pvalue
    if method in ("welch","paired"):
        if k!=2 or "order" not in c:
            raise ValueError("give exactly two ordered groups")
        res.update(contrast(*arrays,alpha,method=="paired"))
        res.update(direction=f"{names[0]} minus {names[1]}",effect_unit=c["unit"])
    elif method=="anova":
        if not c.get("equal_variance_basis"):
            raise ValueError("state basis for pooled variance or use Welch ANOVA")
        grand=np.mean([r["y"] for r in rows])
        within=sum(float(np.sum((a-a.mean())**2)) for a in arrays)
        between=sum(len(a)*(a.mean()-grand)**2 for a in arrays)
        if not within:
            raise ValueError("no estimable within-group variance")
        f=between/(k-1)/(within/(n-k))
        res.update(F=f,df=[k-1,n-k],p=stats.f.sf(f,k-1,n-k),effect="eta squared",estimate=between/(between+within),
                   equal_variance_basis=c["equal_variance_basis"])
    elif method=="welch_anova":
        if any(np.ptp(a)==0 for a in arrays):
            raise ValueError("Welch weights undefined at zero variance")
        ns=np.array(list(map(len,arrays)))
        w=ns/np.array([a.var(ddof=1) for a in arrays])
        m=np.array([a.mean() for a in arrays])
        b=sum((1-w/w.sum())**2/(ns-1))
        f=sum(w*(m-np.average(m,weights=w))**2)/(k-1)/(1+2*(k-2)*b/(k*k-1))
        df2=(k*k-1)/(3*b)
        res.update(F=f,df=[k-1,df2],p=stats.f.sf(f,k-1,df2),effect="pairwise raw differences")
    elif method=="kruskal":
        h,p=stats.kruskal(*arrays)
        res.update(H=h,df=k-1,p=p,effect="epsilon squared (H-k+1)/(N-k)",estimate=(h-k+1)/(n-k),
                   caution="rank test, small groups need permutation calibration")
    else:
        raise ValueError("unsupported method; adapt to the requested estimand")
    if method in ("anova","welch_anova") and c.get("pairwise",True):
        family=[]
        for i,j in itertools.combinations(range(k),2):
            item=contrast(arrays[i],arrays[j],alpha)
            item.update(first=names[i],second=names[j])
            family.append(item)
        last=0
        for i,item in enumerate(sorted(family,key=lambda x:x["p"])):
            last=min(1,max(last,(len(family)-i)*item["p"]))
            item.update(holm_p=last,bonferroni_ci=interval(item["estimate"],item["se"],item["df"],alpha/len(family)))
        res.update(welch_pairs=family,ci_note="ci marginal; bonferroni_ci simultaneous; Holm adjusts p only")
    return res


def explain(c,r):
    lines=[f"{c['y']} ({c['unit']}) | {c['design']} | {r['method']}",
           f"Analyzed {r['n']} rows, excluded {r['excluded']}. IQR flags retained {len(r['iqr_review_only'])}."]
    for item in r["groups"]:
        lines.append(f"{item['group']}  n={item['n']}  mean={item['mean']:.6g}  median={item['median']:.6g}")
    if "p" in r:
        if "estimate" in r:
            lines.append(f"{r.get('direction',r['effect'])} = {r['estimate']:.8g} {r.get('effect_unit','')}")
        for key in ("t","F","H","df","n_pairs","standardized","se","r2"):
            if key in r:
                label=r["standardized_type"] if key=="standardized" else key
                lines.append(f"{label} = {r[key]}")
        lines.append("Independent units / pairs per plan: "+r["independence_basis"])
        if "difference_normality_p" in r:
            lines.append("Shapiro p on paired differences = "+str(r["difference_normality_p"]))
        else:
            lines.append("Shapiro p by group = "+str(r["normality_p"]))
        if "levene_median_p" in r:
            lines.append("Median Levene p = "+str(r["levene_median_p"]))
        if "residual_normality_p" in r:
            lines.append("Shapiro p on regression residuals = "+str(r["residual_normality_p"]))
        if r.get("pool_basis"):
            lines.append("Pooling basis = "+r["pool_basis"])
        if "ci_method" in r:
            lines.append("Interval method = "+r["ci_method"])
        if "welch_pairs" in r:
            lines.append(f"Welch pairwise estimates with Holm adjusted p and {100*(1-r['alpha']):g}% Bonferroni simultaneous intervals.")
            for pair in r["welch_pairs"]:
                lines.append(f"{pair['first']} minus {pair['second']} = {pair['estimate']:.8g} {c['unit']}, "
                             f"Holm p = {pair['holm_p']:.6g}, simultaneous CI {pair['bonferroni_ci']}")
        if "ci" in r:
            lines.append(f"{100*(1-r['alpha']):g}% CI {r['ci']}")
        p="below floating-point resolution" if r["p"]==0 else f"{r['p']:.6g}"
        lines.append(f"p={p}. "+("Evidence against" if r["p"]<r["alpha"] else "Insufficient evidence against")+
                     f" the prespecified null at alpha={r['alpha']}.")
        if "ci" in r:
            lo,hi=r["ci"]
            lines.append("The interval "+("includes zero." if lo<=0<=hi else
                         "is above zero." if lo>0 else "is below zero."))
        lines.append("Conditional on the design and assumptions. Assess magnitude against a domain threshold. No causal claim.")
    return "\n\n".join(lines)+"\n"


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("plan",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    c=get(a.plan)
    d=cohort(c,a.plan.parent)
    a.out.mkdir(parents=True,exist_ok=False)
    save_cohort(d,c,a.out)
    r=analyse(c,d)
    put(a.out/"results.json",r)
    (a.out/"summary.md").write_text(explain(c,r),encoding="utf-8")
