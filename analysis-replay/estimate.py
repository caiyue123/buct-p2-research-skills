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
    half=float(stats.t.isf(alpha/2,df))*se
    return [est-half,est+half]


def collinear(x,y):
    """Check exact equality on the input floats, only near a perfect fit."""
    from fractions import Fraction
    i=int(x.argmin())
    j=int(x.argmax())
    x0,y0=Fraction(float(x[i])),Fraction(float(y[i]))
    dx,dy=Fraction(float(x[j]))-x0,Fraction(float(y[j]))-y0
    return all((Fraction(float(u))-x0)*dy==(Fraction(float(v))-y0)*dx for u,v in zip(x,y))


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
            if not math.isfinite(f.stderr) or f.stderr<=0 or (abs(f.rvalue)>1-1e-14 and collinear(x,y)):
                raise ValueError("no estimable residual variance for linear inference")
            residual=y-f.intercept-x*f.slope
            res.update(effect="OLS slope",estimate=f.slope,intercept=f.intercept,r2=f.rvalue**2,
                       df=n-2,p=f.pvalue,se=f.stderr,ci=interval(f.slope,f.stderr,n-2,alpha),
                       residual_normality_p=normal(residual),effect_unit=c["unit"]+"/"+c["x_unit"])
        elif method=="pearson":
            r,p=stats.pearsonr(x,y)
            if abs(r)>1-1e-14 and collinear(x,y):
                r,p=math.copysign(1.,r),0.
            z=stats.norm.isf(alpha/2)/math.sqrt(n-3)
            ci=np.tanh(np.arctanh(r)+np.array([-z,z])).tolist() if abs(r)<1 else [float(r)]*2
            res.update(effect="Pearson r",estimate=r,df=n-2,p=p,ci=ci,ci_method="Fisher z",effect_unit="1")
        else:
            r,p=stats.spearmanr(x,y)
            # Perfectly ordered ranks can round to 1 - epsilon in corrcoef.
            if abs(r)>1-1e-14:
                rx,ry=stats.rankdata(x),stats.rankdata(y)
                if np.array_equal(rx,ry if r>0 else n+1-ry):
                    r,p=math.copysign(1.,r),0.
            seed=c.get("seed",417)
            if type(seed) is not int or seed<0:
                raise ValueError("bootstrap seed must be a nonnegative integer")
            rng=np.random.default_rng(seed)
            samples=[]
            for _ in range(2000):
                i=rng.integers(n,size=n)
                if np.ptp(x[i]) and np.ptp(y[i]):
                    samples.append(stats.spearmanr(x[i],y[i])[0])
            if len(samples)<1800:
                raise ValueError("too many degenerate bootstrap replicates")
            res.update(effect="Spearman rho",estimate=r,p=p,df=n-2,p_method="asymptotic",effect_unit="1",
                       ci=np.quantile(samples,[alpha/2,1-alpha/2]).tolist(),ci_method="pairs percentile bootstrap",
                       valid_bootstrap=len(samples),seed=seed)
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
    """Report exact comparison direction and scale. Full precision remains in results.json."""
    fmt=lambda z: f"{z:.6g}" if z is not None else "不可估"
    limits=lambda vals:"["+", ".join(map(fmt,vals))+"]"
    pval=lambda p:fmt(p) if p>0 else "低于浮点分辨率"
    unit=c["unit"]
    alpha=r["alpha"]
    method=r["method"]
    rows=r["groups"]
    y_label=c.get("plot",{}).get("ylabel",c["y"])
    x_label=c.get("plot",{}).get("xlabel",c.get("x"))
    lines=[]
    if method=="describe":
        lines.append(f"本次描述 {r['n']} 条记录，分成 {len(rows)} 组，未做推断检验。")
    elif method in ("paired","welch"):
        count=f"{r['n_pairs']} 对匹配样本" if method=="paired" else f"{r['n']} 个观测"
        lines.append(f"{count}，{r['order'][0]} 减 {r['order'][1]} 的均值差为 **{fmt(r['estimate'])} {unit}**。"
                     f" {100*(1-alpha):g}% 置信区间为 {limits(r['ci'])} {unit}。"
                     f" 标准化差异（{r['standardized_type']}）为 {fmt(r['standardized'])}。")
        lo,hi=r["ci"]
        if lo<=0<=hi:lines.append("区间包含零，目前无法确定总体均值差的方向。")
        else:lines.append(f"整个区间都在零的{'上' if lo>0 else '下'}方。")
    elif method in ("linear","pearson","spearman"):
        scale="" if method!="linear" else " "+r["effect_unit"]
        lines.append(f"{x_label} 与 {y_label} 的 {r['effect']} 为 **{fmt(r['estimate'])}{scale}**，"
                     f"{100*(1-alpha):g}% 置信区间为 {limits(r['ci'])}{scale}。")
        if method=="linear":
            lines.append(f"截距为 {fmt(r['intercept'])} {unit}，R² = {fmt(r['r2'])}。")
        if method=="spearman":
            lines.append(f"区间采用成对重抽样百分位法，保留 {r['valid_bootstrap']}/2000 次，种子 {r['seed']}。并列值取平均秩，p 值用双侧大样本 t 近似。")
        if method=="pearson":lines.append("区间使用 Fisher z 变换，完全相关时退化为单点。")
        if r.get("pool_basis"):lines.append("合并组别依据为 "+r["pool_basis"]+"。")
        lines.append("结果限于观测范围。分组构成和重复测量可能改变相关程度。")
    else:
        lines.append(f"总体检验涵盖 {len(rows)} 组、{r['n']} 个观测。")
        if "estimate" in r:lines.append(f"{r['effect']} = {fmt(r['estimate'])}。")
        if "equal_variance_basis" in r:lines.append("合并方差依据为 "+r["equal_variance_basis"]+"。")
        if method=="kruskal":lines.append("这是秩检验，小组样本较少时需再核对置换检验。")
    if "p" in r:
        test=[f"{k} = {fmt(r[k])}" for k in ("t","F","H","se") if k in r]
        if "df" in r:test.append("df = "+(limits(r["df"]) if isinstance(r["df"],list) else fmt(r["df"])))
        test.append("p = "+pval(r["p"]))
        null={"welch":"两组均值相等","paired":"配对均值差为零","anova":"各组均值相等","welch_anova":"各组均值相等","kruskal":"各组分布相同","linear":"斜率为零"}.get(method,"相关系数为零")
        decision=("有证据拒绝" if r["p"]<alpha else "证据不足以拒绝")+f"“{null}”的原假设"
        lines.append("，".join(test)+f"。在 α = {fmt(alpha)} 下，{decision}。")
    def cell(v):return str(v).replace("|","&#124;").replace("\n"," ")
    table=["|组别|纳入数|均值|样本标准差|中位数|Q1 至 Q3|","|---|---:|---:|---:|---:|---:|"]
    for g in rows:
        table.append(f"|{cell(g['group'])}|{g['n']}|{fmt(g['mean'])}|{fmt(g['sd'])}|{fmt(g['median'])}|{fmt(g['q1'])} 至 {fmt(g['q3'])}|")
    lines.extend([f"## 分组结果 · {y_label}（{unit}）","\n".join(table)])
    if "welch_pairs" in r:
        lines.append(f"### 两两比较\n\n差值按前组减后组计算（{unit}），Holm 调整 p 值，Bonferroni 同时置信水平为 {100*(1-alpha):g}%。")
        lines.append("\n".join(f"- {v['first']} 减 {v['second']} 为 {fmt(v['estimate'])}，区间 {limits(v['bonferroni_ci'])}，调整后 p = {pval(v['holm_p'])}。" for v in r["welch_pairs"]))
    if "p" in r:
        lines.append("## 推断条件")
        lines.append(r["independence_basis"].rstrip("。")+"。检验依赖独立性假设，实际意义需结合领域阈值判断，不能据此推断因果。")
        if method=="paired":lines.append("配对差 Shapiro–Wilk p = "+fmt(r["difference_normality_p"])+"。")
        if method=="linear":lines.append("残差 Shapiro–Wilk p = "+fmt(r["residual_normality_p"])+"。")
        if method in ("welch","anova","welch_anova"):
            lines.append("按上表顺序，各组 Shapiro–Wilk p 为 "+"、".join(map(fmt,r["normality_p"]))+"。")
            if "levene_median_p" in r:lines.append("以中位数为中心的 Levene 检验 p = "+fmt(r["levene_median_p"])+"。")
        if method=="anova" and r.get("levene_median_p",1)<alpha:
            lines.append("组间方差差异值得关注。合并方差的前提存疑，建议另做 Welch 方差分析核对稳健性。")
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
