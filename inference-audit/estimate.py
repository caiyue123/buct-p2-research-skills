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
    from collections import Counter
    if "p_method" in c and method!="spearman":raise ValueError("p_method option requires Spearman")
    if "practical_difference" in c and method not in ("welch","paired"):raise ValueError("practical_difference requires mean contrast")
    log=d["log"]
    res["sample_audit"]={k:log[k] for k in ("n_input","unit_column","contributed_readings","reduced_readings","n_independent","population") if k in log}
    res["sample_audit"]["exclusion_reasons"]=dict(Counter(z for row in log["excluded"] for z in row["reasons"]))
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
        lines.append(f"{test}的 t = {fmt(r['t'])}，自由度为 {fmt(r['df'])}，双侧 p = {prob(r['p'])}。")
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
        suffix=r["effect_unit"] if m=="linear" else ""
        lines.append(f"在 {r['n']} 对观测中，{plan['x']} 与 {plan['y']} 的{name}为 {fmt(r['estimate'])}{suffix}，p = {prob(r['p'])}。")
        zero="斜率为零" if m=="linear" else "总体相关系数为零"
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
        if m=="kruskal":lines.append("分布形态不同时，秩检验不能直接解释成中位数差。小组样本过少时需复核渐近近似。")
        if "welch_pairs" in r:
            pairs=r["welch_pairs"]
            lines.append(f"共 {len(pairs)} 个预设比较，{sum(pair['holm_p']<r['alpha'] for pair in pairs)} 个通过 Holm 校正后的阈值。"
                         "逐对差值与 Bonferroni 同时区间见 summary.md。总体检验无法单独定位具体组别。")
        chart="画分组原始点与区间，标清各组样本数及多重比较范围"
    else:
        lines.append("仅作描述，未进行假设检验。")
        chart="按组显示原始点和分位数，标注离群值"
    if "p" in r:
        verdict="有证据反对" if r["p"]<r["alpha"] else "证据不足以拒绝"
        lines.append(f"在 α = {fmt(r['alpha'])} 下，{verdict}“{zero}”的零假设。"+
                     ("未拒绝不等于已经证实相等或无效。" if r["p"]>=r["alpha"] else "统计证据本身不能确定实际重要性。"))
        lines.append("独立性依据为 "+r["independence_basis"]+"。结论取决于抽样和设计，不能单凭该结果推断因果。")
    lines.extend(["## 分母与复核",f"输入 {a['n_input']} 行，排除 {r['excluded']} 行，{a['contributed_readings']} 条读数形成 {r['n']} 个分析值。"
                  f"保留 {len(r['iqr_review_only'])} 个四分位距复核标记。"])
    if a["reduced_readings"]:lines.append(f"按 {a['unit_column']} 在组内汇总技术重复，每个单位等权。依据为 {plan['replicate_basis']}。")
    if a["exclusion_reasons"]:lines.append("排除原因可重叠，详见 cohort.json。其中 "+", ".join(f"{k} 有 {n} 行" for k,n in a["exclusion_reasons"].items())+"。")
    if "pair_exclusion_basis" in plan:lines.append("仅保留完整配对，需考虑缺失导致的选择偏差。")
    for g in r["groups"]:
        sd=fmt(g["sd"]) if g["sd"] is not None else "不可估计"
        lines.append(f"- {g['group']} 组 n = {g['n']}，均值 {fmt(g['mean'])}{unit}，样本标准差 {sd}，中位数 {fmt(g['median'])}{unit}。")
    lines.append("建议"+chart+"。逐项回查 unit-map.csv 和实际诊断结果。")
    return "\n\n".join(lines)+"\n"


def explain(c,r):
    lines=[f"{c['y']} ({c['unit']}) | {c['design']} | {r['method']}",
           f"Analyzed {r['n']} rows, excluded {r['excluded']}. IQR flags retained {len(r['iqr_review_only'])}."]
    for item in r["groups"]:
        lines.append(f"{item['group']}  n={item['n']}  mean={item['mean']:.6g}  median={item['median']:.6g}")
    if "p" in r:
        if "estimate" in r:
            unit=r.get("effect_unit","")
            lines.append(f"{r.get('direction',r['effect'])} = {r['estimate']:.8g}"+(" "+unit if unit and unit!="1" else ""))
        for key in ("t","F","H","df","n_pairs","standardized","se","r2"):
            if key in r:
                label=r["standardized_type"] if key=="standardized" else key
                lines.append(f"{label} = {r[key]}")
        lines.append("Independent units / pairs per plan: "+r["independence_basis"])
        if "difference_normality_p" in r:
            lines.append("Shapiro p on paired differences = "+str(r["difference_normality_p"]))
        else:
            lines.append("Shapiro p by group = "+str(r["normality_p"]))
        if any(v is None for v in r["normality_p"]):
            lines.append("A group diagnostic may be unavailable for a constant group or size outside 3 to 5000.")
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
            qualifier="Exploratory bootstrap " if r["method"]=="spearman" else ""
            lines.append(f"{qualifier}{100*(1-r['alpha']):g}% CI [{r['ci'][0]:.7g}, {r['ci'][1]:.7g}]")
        if r.get("ci_unavailable"):
            lines.append("No interval reported. "+r["ci_unavailable"]+".")
        p="below floating-point resolution" if r["p"]==0 else f"{r['p']:.6g}"
        lines.append(f"p={p}. "+("Evidence against" if r["p"]<r["alpha"] else "Insufficient evidence against")+
                     f" the prespecified null at alpha={r['alpha']}.")
        if r.get("interval_test_disagreement"):
            lines.append("Review required. The bootstrap interval and the prespecified test give different zero decisions. "
                         "Use the prespecified p value for the test decision. The interval does not invert that test.")
        elif "ci" in r and r["method"]!="spearman":
            lo,hi=r["ci"]
            lines.append("The interval "+("includes zero." if lo<=0<=hi else
                         "is above zero." if lo>0 else "is below zero."))
        lines.append("Conditional on the design and assumptions. Assess magnitude against a domain threshold. No causal claim.")
    if "sample_audit" in r:
        a=r["sample_audit"]
        lines.append(f"Raw rows {a['n_input']} = {a['contributed_readings']} contributing readings + {r['excluded']} excluded rows. "
                     f"Analysis table: {r['n']} values. See unit-map.csv for every contributing record.")
        if a.get("unit_column"):
            lines.append(f"Distinct units by {a['unit_column']}: {a['n_independent']}.")
        else:lines.append("Independence is assumed from the plan. No separate unit identifier was checked.")
        if a["reduced_readings"]:lines.append("Technical readings averaged within unit and group. Basis: "+c["replicate_basis"])
        if a.get("exclusion_reasons"):lines.append("Reasons can overlap: "+str(a["exclusion_reasons"]))
        if c.get("pair_exclusion_basis"):lines.append("Incomplete pairs: "+c["pair_exclusion_basis"])
        if a.get("population",{}).get("status")=="matched":
            lines.append(f"All {a['population']['expected']} pre-filter reference keys reconciled.")
    if "sensitivity" in r:
        s=r["sensitivity"]
        lo,hi=s["leave_one_range"]
        lines.append(f"Removing one independent unit or pair at a time gives {lo:.6g} to {hi:.6g} {r['unit']}. "
                     +("The direction was stable." if s["sign_stable"] else "Direction depends on individual units. Review influence."))
        lines.append("This diagnostic does not authorize removing observations.")
        if "practical_band" in s:
            lines.append(f"Prespecified range {s['practical_band']} {r['unit']} from {s['threshold_source']}. "
                         f"The interval is classified as {s['ci_location']}. This is descriptive. Equivalence requires its own design.")
    if r.get("n_pairs") and r["sample_audit"].get("exclusion_reasons",{}).get("incomplete_pair"):
        lines.append("Only complete pairs are included. Consider the risk of selection from missing outcomes.")
    if r.get("p_method"):
        lines.append("Primary p method: "+r["p_method"]+".")
        if "calibration" in r:
            val=r["calibration"]
            lines.append(f"{val['extreme']} of {val['permutations']} permutations as extreme in absolute rank correlation. "
                         f"Correction: {val['correction']}. Basis: {val['exchangeability']}.")
        if r.get("calibration_note"):lines.append(r["calibration_note"])
        if r["method"]=="spearman" and "ci" in r:
            lines.append("The bootstrap interval is exploratory and may disagree with the test, especially with few pairs or ties.")
    if r.get("p",0)>=r["alpha"]:lines.append("A non-significant result does not establish equality.")
    if r.get("n_pairs",min(v["n"] for v in r["groups"]))<5:
        lines.append("Very small sample. Check individual observations. A normality diagnostic has limited power.")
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
    put(a.out/"receipt.json",dict(status="complete",artifacts={p.name:sha(p) for p in sorted(a.out.iterdir()) if p.is_file()},
        scripts={p.name:sha(p) for p in sorted(Path(__file__).parent.glob("*.py"))},source=d["log"]["sha256"]))
