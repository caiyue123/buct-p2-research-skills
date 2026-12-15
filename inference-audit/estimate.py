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


def unresolved_pairs(a,b):
    """A shared difference fits every pair within floating point resolution."""
    a,b=np.asarray(a,dtype=float),np.asarray(b,dtype=float)
    diff=a-b
    # Use local spacings, never a fixed tolerance in measurement units.
    err=np.spacing(np.abs(a))+np.spacing(np.abs(b))+np.spacing(np.abs(diff))
    return bool(np.max(diff-err)<=np.min(diff+err))


def contrast(a,b,alpha,paired=False):
    na,nb=len(a),len(b)
    if min(na,nb)<2:
        raise ValueError("need at least two observations per arm")
    delta=float(np.mean(a-b)) if paired else float(a.mean()-b.mean())
    va,vb=a.var(ddof=1),b.var(ddof=1)
    if paired:
        if unresolved_pairs(a,b):
            raise ValueError("zero variance of paired differences or variation below numeric precision")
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


def spearman_test(x,y,c,res):
    """Under independent exchangeable pairings, compare absolute centered rank products."""
    mode=c.get("p_method","asymptotic")
    n=len(x)
    if mode=="asymptotic":
        if n<=500:res["calibration_note"]="Asymptotic p may be unreliable. Review design and exchangeability before using permutations."
        return
    basis=c.get("permutation_basis")
    if mode not in ("exact","monte_carlo") or not basis or len(res["order"])!=1:
        raise ValueError("permutation needs prespecified exchangeability and a single unblocked sample")
    # Twice the centered average ranks are integers even with ties.
    a=(2*stats.rankdata(x)-(n+1)).astype("int64")
    b=(2*stats.rankdata(y)-(n+1)).astype("int64")
    if n>100000:raise ValueError("review permutation cost and arithmetic range")
    observed=abs(int(a@b))
    if mode=="exact":
        if n>9:raise ValueError("exact pairing enumeration is capped at nine items")
        m=math.factorial(n)
        aa,bb=a.tolist(),b.tolist()
        hits=sum(abs(sum(i*j for i,j in zip(aa,arr)))>=observed for arr in itertools.permutations(bb))
        p=hits/m
    else:
        m=c.get("permutations",9999)
        if type(m)!=int or not 999<=m<=1000000 or m*n>100000000:raise ValueError("check Monte Carlo budget")
        rng=np.random.default_rng(c.get("seed",417))
        hits=sum(abs(int(a@rng.permutation(b)))>=observed for i in range(m))
        p=(hits+1)/(m+1)
    res.update(p=p,p_method=mode,calibration=dict(tail="absolute rho, ties included",extreme=hits,
               permutations=m,exchangeability=basis,correction="none" if mode=="exact" else "plus one"))


def stability(arrays,paired,threshold,ci):
    """Delete one independent item or a whole matched pair at a time, never select by significance."""
    a,b=arrays
    if paired:
        changes=(math.fsum(a-b)-(a-b))/(len(a)-1)
    else:
        changes=np.r_[(math.fsum(a)-a)/(len(a)-1)-b.mean(),a.mean()-(math.fsum(b)-b)/(len(b)-1)]
    obs=float(a.mean()-b.mean())
    ans=dict(leave_one_range=[float(min(changes)),float(max(changes))],units_omitted_one_at_a_time=len(changes),
             sign_stable=bool(np.all(np.sign(changes)==np.sign(obs))))
    if threshold is not None:
        size=float(threshold["absolute"])
        if not math.isfinite(size) or size<=0 or not threshold.get("basis"):
            raise ValueError("supply a positive meaningful difference and source")
        state=("above positive threshold" if ci[0]>size else "below negative threshold" if ci[1]<-size
               else "within the threshold band" if -size<ci[0] and ci[1]<size else "overlaps a threshold")
        ans.update(practical_band=[-size,size],threshold_source=threshold["basis"],ci_location=state)
    return ans


def welch_global(arrays):
    if any(np.ptp(a)==0 for a in arrays):
        raise ValueError("Welch weights undefined at zero variance")
    k=len(arrays)
    ns=np.array(list(map(len,arrays)))
    w=ns/np.array([a.var(ddof=1) for a in arrays])
    m=np.array([a.mean() for a in arrays])
    b=sum((1-w/w.sum())**2/(ns-1))
    f=sum(w*(m-np.average(m,weights=w))**2)/(k-1)/(1+2*(k-2)*b/(k*k-1))
    df2=(k*k-1)/(3*b)
    return dict(F=f,df=[k-1,df2],p=stats.f.sf(f,k-1,df2))


def strata(rows,names,method,overall):
    """Descriptive only. No additional tests, no inference about interactions."""
    out=[]
    for group in names:
        pairs=[(r["x"],r["y"]) for r in rows if r["group"]==group]
        x,y=np.array(pairs).T
        item=dict(group=group,n=len(x),estimate=None)
        if len(x)>=3 and np.ptp(x) and np.ptp(y):
            if method=="spearman":x,y=stats.rankdata(x),stats.rankdata(y)
            v=np.cov(x,y)
            item["estimate"]=v[0,1]/v[0,0] if method=="linear" else np.corrcoef(x,y)[0,1]
            item["opposite_sign"]=bool(item["estimate"]*overall<0)
        out.append(item)
    return out


def analyse(c,d):
    method=c["method"]
    if "alternative" in c and c["alternative"]!="two-sided":
        raise ValueError("only two-sided contrasts and associations supported; adapt to the requested alternative")
    if "adjustment" in c and not (method in ("anova","welch_anova") and c.get("pairwise",True) and c["adjustment"]=="holm"):
        raise ValueError("unsupported adjustment; adapt the comparison family explicitly")
    if "outcomes" in c:
        raise ValueError("use endpoints.py for a family of outcomes")
    if any(k in c for k in ("equal_var","confidence_level","ci_level","p_adjust","posthoc","covariates","weights")):
        raise ValueError("unsupported analysis option, see plan.md before estimating")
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
    from collections import Counter
    if "p_method" in c and method!="spearman":raise ValueError("p_method option requires Spearman")
    if "practical_difference" in c and method not in ("welch","paired"):raise ValueError("practical_difference requires mean contrast")
    log=d["log"]
    res["sample_audit"]={k:log[k] for k in ("n_input","unit_column","contributed_readings","reduced_readings","n_independent","population") if k in log}
    res["sample_audit"]["exclusion_reasons"]=dict(Counter(z for row in log["excluded"] for z in row["reasons"]))
    res["sample_audit"]["group_flow"]=log["group_flow"]
    if "pairwise" in c and type(c["pairwise"]) is not bool:
        raise ValueError("pairwise must be a JSON boolean")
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
            res.update(effect="Spearman rho",estimate=r,p=p,p_method="asymptotic",effect_unit="1",
                       valid_bootstrap=len(samples),seed=c.get("seed",417))
            spearman_test(x,y,c,res)
            if len(samples)>=1800:
                res.update(ci=np.quantile(samples,[alpha/2,1-alpha/2]).tolist(),ci_method="pairs percentile bootstrap")
                interval_excludes_zero=not (res["ci"][0]<=0<=res["ci"][1])
                res["interval_test_disagreement"]=interval_excludes_zero!=(res["p"]<alpha)
            else:
                res["ci_unavailable"]="too many constant bootstrap samples to report a reliable percentile interval"
        if k>1:
            res["within_group_descriptive"]=strata(rows,names,method,res["estimate"])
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
        res["sensitivity"]=stability(arrays,method=="paired",c.get("practical_difference"),res["ci"])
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
        if all(np.ptp(a)>0 for a in arrays):
            res["welch_sensitivity"]=welch_global(arrays)
    elif method=="welch_anova":
        res.update(welch_global(arrays),effect="pairwise raw differences" if c.get("pairwise",True) else "omnibus mean test")
        values=np.array([r["y"] for r in rows])
        between=sum(len(a)*(a.mean()-values.mean())**2 for a in arrays)
        res["descriptive_eta2"]=float(between/np.sum((values-values.mean())**2))
    elif method=="kruskal":
        h,p=stats.kruskal(*arrays)
        res.update(H=h,df=k-1,p=p,effect="rank effect (H-k+1)/(N-k)",estimate=(h-k+1)/(n-k),
                   caution="rank test, small groups need permutation calibration")
    else:
        raise ValueError("unsupported method; adapt to the requested estimand")
    if method in ("anova","welch_anova") and c.get("pairwise",True):
        family=[]
        for i,j in itertools.combinations(range(k),2):
            if not np.ptp(arrays[i]) and not np.ptp(arrays[j]):
                res["pairwise_unavailable"]="two constant groups, cannot estimate the full Welch family"
                return res
            item=contrast(arrays[i],arrays[j],alpha)
            item.update(first=names[i],second=names[j])
            family.append(item)
        last=0
        for i,item in enumerate(sorted(family,key=lambda x:x["p"])):
            last=min(1,max(last,(len(family)-i)*item["p"]))
            item.update(holm_p=last,bonferroni_ci=interval(item["estimate"],item["se"],item["df"],alpha/len(family)))
            low,high=item["bonferroni_ci"]
            item["holm_reject"]=bool(last<alpha)
            item["simultaneous_contains_zero"]=bool(low<=0<=high)
            item["different_decisions"]=item["holm_reject"]==item["simultaneous_contains_zero"]
        res.update(welch_pairs=family,ci_note="ci marginal; bonferroni_ci simultaneous; Holm adjusts p only")
    return res


def interpret(plan,r):
    """Write a bounded interpretation from the values reloaded from disk."""
    fmt=lambda v:f"{v:.6g}"
    def prob(p):return fmt(p) if p>0 else "低于浮点计算精度"
    m=r["method"]
    a=r["sample_audit"]
    unit="" if r["unit"]=="1" else " "+r["unit"]
    lines=["# "+plan["y"]+" 的统计解读"]
    if m in ("welch","paired"):
        first,second=r["order"]
        count=(str(r["n_pairs"])+" 个完整配对" if m=="paired" else
               "两组分别有 "+" 和 ".join(str(v["n"]) for v in r["groups"])+" 个分析单位")
        lines.append(f"{first} 减 {second} 的均值差为 {fmt(r['estimate'])}{unit}，{count}。"
                     f"{100*(1-r['alpha']):g}% 置信区间为 {fmt(r['ci'][0])} 至 {fmt(r['ci'][1])}{unit}。")
        test="配对 t 检验" if m=="paired" else "独立两组 Welch t 检验"
        lines.append(f"{test}的 t = {fmt(r['t'])}，自由度为 {fmt(r['df'])}，双侧 p = {prob(r['p'])}。"
                     f"标准化差异 {r['standardized_type']} = {fmt(r['standardized'])}。区间针对原量纲均值差。")
        s=r["sensitivity"]
        lo,hi=s["leave_one_range"]
        direction="方向保持一致" if s["sign_stable"] else "方向受单个单位影响"
        lines.append(f"每次去掉一个独立单位或一对，差值范围为 {fmt(lo)} 至 {fmt(hi)}{unit}，{direction}。这是敏感性检查，主分析保留原观测。")
        if "practical_band" in s:
            location={"above positive threshold":"整体超过正向阈值","below negative threshold":"整体低于负向阈值",
                      "within the threshold band":"落在两个阈值之间","overlaps a threshold":"与至少一个阈值相交"}[s["ci_location"]]
            lines.append(f"预设实际差异阈值为 ±{fmt(s['practical_band'][1])}{unit}，区间{location}。依据为 {s['threshold_source']}。未据此作等效检验。")
        else:lines.append("没有给出实际意义阈值，无法判断差异是否达到使用要求。")
        zero="两组总体均值相同" if m=="welch" else "配对差的总体均值为零"
        chart="画配对连线和差值分布，保留方向" if m=="paired" else "画独立单位散点和组均值区间，区分技术读数与分析单位"
    elif m in ("linear","pearson","spearman"):
        name={"linear":"线性回归斜率","pearson":"Pearson 相关系数","spearman":"Spearman 秩相关系数"}[m]
        suffix=(" "+r["effect_unit"]) if m=="linear" else ""
        lines.append(f"在 {r['n']} 对观测中，{plan['x']} 与 {plan['y']} 的{name}为 {fmt(r['estimate'])}{suffix}，p = {prob(r['p'])}。")
        zero="斜率为零" if m=="linear" else "总体相关系数为零"
        if "df" in r:lines.append(f"自由度为 {r['df']}。")
        if m=="linear":
            lines.append(f"截距 {fmt(r['intercept'])}{unit}，R² = {fmt(r['r2'])}。须用残差图复核线性、异方差和高影响点。")
        if "within_group_descriptive" in r:
            entries=r["within_group_descriptive"]
            lines.append("合并依据为 "+r["pool_basis"]+"。各组单独计算的描述性估计为 "+
                         "，".join(f"{e['group']}（n = {e['n']}）"+(fmt(e['estimate'])+suffix if e['estimate'] is not None else "样本不足或常量，未估计") for e in entries)+"。")
            opposite=[e['group'] for e in entries if e.get("opposite_sign")]
            if opposite:lines.append("**方向不同。** "+ "、".join(opposite)+" 组内估计与合并方向相反。检查组间构成，不把合并趋势套到各组。")
            lines.append("分组结果仅描述方向和大小。没有检验交互作用。")
        if "calibration" in r:
            v=r["calibration"]
            label="穷举" if r["p_method"]=="exact" else "随机置换并作加一校正"
            lines.append(f"采用{label}。{v['permutations']} 种配对中，绝对秩相关至少同样大的有 {v['extreme']} 种。前提为 {v['exchangeability']}。")
            zero="两变量独立且配对可交换"
        if r.get("calibration_note"):lines.append("小样本的渐近概率可能不稳，须先核查能否在独立单位间置换。")
        if "ci" in r:
            label="探索性自助法区间" if m=="spearman" else "置信区间"
            lines.append(f"{100*(1-r['alpha']):g}% {label}为 {fmt(r['ci'][0])} 至 {fmt(r['ci'][1])}{suffix}。")
        elif "ci_unavailable" in r:lines.append("自助样本中常量序列过多，未报告不可靠的区间。")
        if r.get("interval_test_disagreement"):
            lines.append("**需复核。** 自助法区间与预设检验对零值的判断不同。该区间并非检验的反演，检验结论以预设方法为准。")
        chart="画原始散点，核查非线性、并列值、重叠和异常点"
    elif m in ("anova","welch_anova","kruskal"):
        name={"anova":"单因素方差分析","welch_anova":"Welch 方差分析","kruskal":"Kruskal–Wallis 秩检验"}[m]
        key="H" if m=="kruskal" else "F"
        df=r["df"]
        dims=", ".join(fmt(i) for i in df) if isinstance(df,list) else fmt(df)
        lines.append(f"{name}得到 {key} = {fmt(r[key])}，自由度为 {dims}，p = {prob(r['p'])}。")
        zero="各组总体分布相同" if m=="kruskal" else "各组总体均值相同"
        if m=="anova":lines.append(f"η² = {fmt(r['estimate'])}。合并方差的依据为 {r['equal_variance_basis']}。")
        if m=="kruskal":lines.append(f"秩效应 (H−k+1)/(N−k) = {fmt(r['estimate'])}。分布形态不同时，秩检验不能直接解释成中位数差。小组样本过少时需复核渐近近似。")
        if m=="welch_anova":
            lines.append(f"样本中组间平方和占总平方和的 {100*r['descriptive_eta2']:.3g}%（描述性 η²）。该比例未按 Welch 权重调整，不代表因果贡献。")
        if "welch_sensitivity" in r:
            w=r["welch_sensitivity"]
            agree="一致" if (w["p"]<r["alpha"])==(r["p"]<r["alpha"]) else "不同，结论依赖方差假设"
            lines.append(f"另作不要求等方差的 Welch 敏感性分析，F({fmt(w['df'][0])}, {fmt(w['df'][1])}) = {fmt(w['F'])}，"
                         f"p = {prob(w['p'])}。两种方法对零假设的判断{agree}。保留原定主分析。")
        if "pairwise_unavailable" in r:
            lines.append("两个组内均无变异，无法完成整族 Welch 比较。只报告总体结果，未缩小校正范围。")
        if "welch_pairs" in r:
            pairs=r["welch_pairs"]
            lines.append(f"全部 {len(pairs)} 对采用双侧 Welch 检验，{sum(v['holm_reject'] for v in pairs)} 对达到 Holm 校正阈值。"
                         f"均值差按前组减后组计算。下列 Bonferroni 同时区间的族置信水平为 {100*(1-r['alpha']):g}%。")
            for v in pairs:
                lo,hi=v["bonferroni_ci"]
                verdict="差异证据不足"
                if v["holm_reject"]:verdict="前组均值较高" if v["estimate"]>0 else "前组均值较低"
                lines.append(f"- {v['first']} − {v['second']} 的差为 {fmt(v['estimate'])}{unit}，同时区间 [{fmt(lo)}, {fmt(hi)}]{unit}，"
                             f"t({fmt(v['df'])}) = {fmt(v['t'])}，原始 p = {prob(v['p'])}，Holm p = {prob(v['holm_p'])}。"
                             f"按 Holm 判断，{verdict}。"+("**两种校正判断不同。**" if v["different_decisions"] else ""))
            if any(v["different_decisions"] for v in pairs):
                lines.append("Holm 按原始 p 从小到大逐步校正，Bonferroni 为每个区间分配相同的错误概率。"
                             "二者并非互相反演，检验按指定的 Holm 校正解读，同时区间照实保留。")
        chart="画分组原始点与区间，标清各组样本数及多重比较范围"
    else:
        lines.append("仅作描述，未进行假设检验。")
        chart="按组显示原始点和分位数，标注离群值"
    if "p" in r:
        verdict="有证据反对" if r["p"]<r["alpha"] else "证据不足以拒绝"
        lines.append(f"在 α = {fmt(r['alpha'])} 下，{verdict}“{zero}”的零假设。"+
                     ("未拒绝不等于已经证实相等或无效。" if r["p"]>=r["alpha"] else "统计证据本身不能确定实际重要性。"))
        lines.append("独立性依据为 "+r["independence_basis"]+"。结论取决于抽样和设计，不能单凭该结果推断因果。")
    if m in ("welch","paired","anova","welch_anova","kruskal","linear"):
        lines.append("## 假设诊断")
        if m=="paired":checks=[("配对差值",r["difference_normality_p"])]
        elif m=="linear":checks=[("残差",r["residual_normality_p"])]
        else:checks=list(zip(r["order"],r["normality_p"]))
        lines.append("Shapiro–Wilk 结果为 "+"，".join(str(name)+(" p = "+prob(p) if p is not None else " 无法检验（常量或 n 超出 3 至 5000）") for name,p in checks)+"。")
        if any(p is not None and p<r["alpha"] for _,p in checks):
            lines.append("存在偏离正态的迹象。核对分布形态、尾部和影响点，尤其留意小样本近似。")
        if "levene_median_p" in r:
            p=r["levene_median_p"]
            msg="各组方差可能不同。" if p<r["alpha"] else "尚不足以判定方差不同。"
            lines.append(f"以中位数为中心的 Levene 检验 p = {prob(p)}，{msg}"+
                         ("Welch 方法允许组间方差不同。" if m in ("welch","welch_anova") else ""))
        elif m in ("welch","anova","welch_anova","kruskal"):
            lines.append("部分组样本不足或绝对偏差无变异，未报告 Levene 检验。")
        lines.append("以上诊断不能证明假设成立，也不用于事后挑选检验。")
    lines.extend(["## 分母与复核",f"输入 {a['n_input']} 行，排除 {r['excluded']} 行，{a['contributed_readings']} 条读数形成 {r['n']} 个分析值。"
                  f"保留 {len(r['iqr_review_only'])} 个四分位距复核标记。"])
    if a["reduced_readings"]:lines.append(f"按 {a['unit_column']} 在组内汇总技术重复，每个单位等权。依据为 {plan['replicate_basis']}。")
    if a["exclusion_reasons"]:
        labels={"duplicate":"同键重复","incomplete_pair":"无法配对","missing":"缺失","invalid":"无效数值","outside_approved_bounds":"超出约定范围"}
        reason=lambda key:" ".join(labels.get(s,s) for s in key.split(":"))
        lines.append("排除原因可重叠，详见 record-map.csv。其中 "+"，".join(f"{reason(k)}有 {n} 行" for k,n in a["exclusion_reasons"].items())+"。")
        for g in a["group_flow"]:
            if not (g["duplicate"] or g["other_excluded"]):continue
            label=("组别缺失" if g["group"] is None else g["group"]+" 组") if plan.get("group") else "全样本"
            info=f"{label}共 {g['raw']} 行，折叠重复 {g['duplicate']} 行，另排除 {g['other_excluded']} 行，贡献 {g['contributing']} 条读数。"
            if "known_units" in g:
                info+=f"有编号的 {g['known_units']} 个单位中，{g['excluded_units']} 个未贡献读数，{g['partially_excluded_units']} 个单位部分读数被排除后仍纳入。"
            lines.append(info)
        if any(g["other_excluded"] for g in a["group_flow"]):
            lines.append("若排除与测量结果有关，估计可能偏移。请复核缺失机制和各组的排除比例。")
    if "pair_exclusion_basis" in plan:lines.append("仅保留完整配对，需考虑缺失导致的选择偏差。")
    for g in r["groups"]:
        sd=fmt(g["sd"]) if g["sd"] is not None else "不可估计"
        label=g["group"]+" 组" if plan.get("group") else "全样本"
        lines.append(f"- {label} n = {g['n']}，均值 {fmt(g['mean'])}{unit}，样本标准差 {sd}{unit if g['sd'] is not None else ''}，中位数 {fmt(g['median'])}{unit}，四分位数 [{fmt(g['q1'])}, {fmt(g['q3'])}]{unit}。")
    lines.append("建议"+chart+"。逐项回查 unit-map.csv 和实际诊断结果。")
    return "\n\n".join(lines).replace("。。","。").replace(".。","。")+"\n"


def explain(c,r):
    """Compact numerical index. The decision narrative is in interpretation.md."""
    def fmt(x):
        if x is None:return "not available"
        if isinstance(x,(list,tuple)):return "["+", ".join(map(fmt,x))+"]"
        return f"{x:.9g}"
    def pval(x):
        return "below floating-point resolution" if x==0 else fmt(x)
    audit=r["sample_audit"]
    lines=[f"{c['y']} ({c['unit']}) | {c['design']} | {r['method']}",
           f"Source rows {audit['n_input']}, excluded rows {r['excluded']}, contributing readings {audit['contributed_readings']}, analysis values {r['n']}.",
           f"Retained IQR flags {len(r['iqr_review_only'])}. See record-map.csv and unit-map.csv."]
    for g in r["groups"]:
        lines.append(f"{g['group']}  n={g['n']}  mean={fmt(g['mean'])}  SD={fmt(g['sd'])}  median={fmt(g['median'])}")
    if "p" in r:
        lines.append("Independent units or pairs per plan — "+r["independence_basis"])
        if "estimate" in r:
            lines.append(f"{r.get('direction',r['effect'])} = {fmt(r['estimate'])} {r.get('effect_unit','')}")
        for key in ("t","F","H","df","n_pairs","standardized","se","r2","descriptive_eta2"):
            if key in r:
                label=r["standardized_type"] if key=="standardized" else key
                lines.append(f"{label} = {fmt(r[key])}")
        lines.append(f"p = {pval(r['p'])}  alpha = {fmt(r['alpha'])}  "+r.get("p_method",""))
        if "ci" in r:
            method=r.get("ci_method","t")
            label="exploratory " if c["method"]=="spearman" else ""
            lines.append(f"{100*(1-r['alpha']):g}% {label}CI ({method}) = {fmt(r['ci'])}")
        if "ci_unavailable" in r:lines.append(r["ci_unavailable"])
        if r.get("interval_test_disagreement"):lines.append("Bootstrap and test decisions differ. See interpretation.md.")
        if "difference_normality_p" in r:lines.append("Shapiro p on differences = "+fmt(r["difference_normality_p"]))
        elif "residual_normality_p" in r:lines.append("Shapiro p on residuals = "+fmt(r["residual_normality_p"]))
        else:lines.append("Shapiro p by group on outcome = "+fmt(r["normality_p"]))
        if "levene_median_p" in r:lines.append("Median Levene p = "+fmt(r["levene_median_p"]))
        if "welch_pairs" in r:
            lines.append(f"Welch contrasts. Holm adjusted p and {100*(1-r['alpha']):g}% Bonferroni simultaneous intervals.")
            for v in r["welch_pairs"]:
                lines.append(f"{v['first']} minus {v['second']} = {fmt(v['estimate'])} {c['unit']}, "
                             f"Holm p = {pval(v['holm_p'])}, simultaneous CI {fmt(v['bonferroni_ci'])}"+
                             (". Decisions differ." if v["different_decisions"] else ""))
        if "pairwise_unavailable" in r:lines.append(r["pairwise_unavailable"])
    return "\n\n".join(lines)+"\n"


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("plan",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    c=get(a.plan)
    d=cohort(c,a.plan.parent)
    a.out.mkdir(parents=True,exist_ok=False)
    save_cohort(d,c,a.out,a.plan.parent)
    try:
        r=analyse(c,d)
    except ValueError as err:
        put(a.out/"partial.json",dict(status="partial",stage="inference",reason=str(err),
            scope="Population and descriptions only. Check the plan before drawing conclusions.",
            n_values=len(d["rows"]),groups=d["summary"]))
        raise
    put(a.out/"results.json",r)
    from recalculate import verify
    from cohort import sha
    check=verify(a.out)
    put(a.out/"recalculated.json",check)
    r=get(a.out/"results.json")
    (a.out/"interpretation.md").write_text(interpret(c,r),encoding="utf8")
    text=explain(c,r)+"\nCSV cross-check: "+", ".join(f"{k} = {v:.7g}" for k,v in check["recomputed"].items())+".\n"
    (a.out/"summary.md").write_text(text,encoding="utf-8")
    if sha(a.plan.parent/c["input"])!=d["log"]["sha256"] or get(a.plan)!=c:
        raise ValueError("inputs changed during analysis")
    put(a.out/"receipt.json",dict(status="partial" if r.get("pairwise_unavailable") else "complete",artifacts={p.name:sha(p) for p in sorted(a.out.iterdir()) if p.is_file()},
        scripts={p.name:sha(p) for p in sorted(Path(__file__).parent.glob("*.py"))},source=d["log"]["sha256"]))
