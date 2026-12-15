"""One planned family, one snapshot, endpoint-specific denominators. See endpoints.md."""
from pathlib import Path
from collections import Counter
import argparse
import math
import numpy as np
import scipy
from scipy import stats
from cohort import cohort, get, put, sha, source, table, saved_plan
from estimate import analyse, normal, interval, unresolved_pairs


def plans(plan):
    for flag in ("influence","allow_empty"):
        if flag in plan and type(plan[flag]) is not bool:
            raise ValueError(flag+" must be a JSON boolean")
    fields=plan["outcomes"]
    method=plan["method"]
    if method not in ("welch","paired","pearson"):
        raise ValueError("Family route supports Welch, paired t or Pearson, one design per family")
    if not isinstance(fields,dict) or not fields or not all(
        isinstance(a,str) and a.strip() and isinstance(b,str) and b.strip() for a,b in fields.items()):
        raise ValueError("outcomes must map distinct column names to nonempty unit strings")
    if not plan.get("family_basis") or not plan.get("independence_basis"):
        raise ValueError("document family scope and sampling units")
    if not 0<float(plan.get("alpha",.05))<1:raise ValueError("invalid alpha")
    if any(k in plan for k in ("y","unit","pairwise","p_method","practical_difference","alternative","adjustment")):
        raise ValueError("use outcomes, two-sided tests, Holm and Bonferroni intervals only")
    if method=="pearson":
        if not plan.get("x") or not plan.get("x_unit") or any(plan.get(k) for k in ("group","order","pair")):
            raise ValueError("Pearson family needs one common x, x_unit and no pooling across groups")
    else:
        order=plan.get("order")
        if plan.get("x") or not plan.get("group") or not isinstance(order,list) or len(order)!=2 or len(set(order))!=2:
            raise ValueError("give one group column and two ordered levels")
        if bool(plan.get("pair"))!=(method=="paired"):raise ValueError("pair column required only for paired tests")
    if not (plan.get("unit_id") or plan.get("pair")):
        raise ValueError("specify the independent unit column (unit_id), or pair for paired t")
    common={plan.get(k) for k in ("unit_id","pair","x","group")} | set(plan.get("key",[]))
    if common.intersection(fields):raise ValueError("outcome reused as a design field")
    for name in ("missing","numeric_missing","bounds"):
        permitted=common if name=="missing" else {plan.get("x")}
        if set(plan.get(name,{}))-permitted-set(fields):raise ValueError("unknown field in "+name)
    for field,unit in fields.items():
        c={k:v for k,v in plan.items() if k!="outcomes"}
        for name in ("missing","numeric_missing","bounds"):
            c[name]={k:v for k,v in c.get(name,{}).items() if k in common or k==field}
        yield dict(c,y=field,unit=unit)


def one(c,d,m,alpha):
    log=d["log"]
    method=c["method"]
    ids=sorted({v["unit"] for v in log["unit_links"]})
    n=len(ids)
    r=dict(y=c["y"],unit="1" if method=="pearson" else c["unit"],n=n,unit_ids=ids,groups=d["summary"],
           exclusions=dict(Counter(s for row in log["excluded"] for s in row["reasons"])),
           n_excluded=len(log["excluded"]),n_contributing=log["contributed_readings"],
           iqr_review=log["iqr_review_only"],estimate=None,p=None,holm_p=None,simultaneous_ci=None,
           reject=None,disagreement=None,status="not_estimable")
    def unavailable(reason):
        r["reason"]=reason
        return r
    arms=[[v["y"] for v in d["rows"] if v["group"]==g] for g in d["order"]]
    if method=="paired":
        a,b=[{v["pair"]:v["y"] for v in d["rows"] if v["group"]==g} for g in d["order"]]
        if a.keys()!=b.keys():raise ValueError("incomplete pairs: document policy before testing")
        arms=[[v[i] for i in ids] for v in (a,b)]
        diff=np.subtract(*arms)
        if n:
            r["differences"]=dict(mean=float(diff.mean()),sd=float(diff.std(ddof=1)) if n>1 else None,
                                  median=float(np.median(diff)),positive=int((diff>0).sum()),zero=int((diff==0).sum()))
    if not n:return unavailable("没有可用的完整观测")
    if method=="pearson":
        x=np.array([v["x"] for v in d["rows"]])
        y=np.array([v["y"] for v in d["rows"]])
        if n<4:return unavailable("少于 4 对观测，无法按方案给出 Fisher 区间")
        if not np.ptp(x) or not np.ptp(y):return unavailable("存在常量，相关系数无定义")
        r["x_summary"]=dict(mean=float(x.mean()),sd=float(x.std(ddof=1)))
        r["x_normality_p"]=normal(x)
        # Give a linearity check without imposing a nonlinear threshold or a post-hoc change of method.
        coef=np.polyfit(y,x,1)
        cuts=np.unique(np.quantile(y,[.25,.5,.75]))
        strata=np.searchsorted(cuts,y)
        resid=x-np.polyval(coef,y)
        r["linearity"]=[dict(n=int((strata==j).sum()),lower=float(y[strata==j].min()),
                              upper=float(y[strata==j].max()),mean_residual=float(resid[strata==j].mean()))
                         for j in np.unique(strata)]
        ref=stats.pearsonr(x,y)
    else:
        if min(map(len,arms))<2:return unavailable("至少一组不足 2 个观测")
        if method=="paired":
            if unresolved_pairs(*arms):
                return unavailable("配对差值无变异，或变异无法与浮点舍入误差区分")
            ref=stats.ttest_rel(*arms)
        else:
            if all(not np.ptp(group) for group in arms):return unavailable("两组内均无变异")
            ref=stats.ttest_ind(*arms,equal_var=False)
    z=analyse(c,d)
    if z.get("n_pairs",z["n"])!=n:raise ValueError("unit count mismatch")
    r.update({k:z[k] for k in ("estimate","t","se","df","p","normality_p","levene_median_p",
             "difference_normality_p","standardized","standardized_type") if k in z})
    if method=="pearson":
        coef=z["estimate"]
        half=stats.norm.isf(alpha/(2*m))/math.sqrt(n-3)
        ci=np.tanh(np.arctanh(coef)+np.array([-half,half])).tolist() if abs(coef)<1 else [float(coef)]*2
    else:
        ci=interval(z["estimate"],z["se"],z["df"],alpha/m)
    if not math.isclose(z["p"],float(ref[1]),rel_tol=1e-7) or not all(map(math.isfinite,ci)):
        raise ValueError("p or interval not reproducible")
    if hasattr(ref,"confidence_interval"):
        np.testing.assert_allclose(ci,ref.confidence_interval(confidence_level=1-alpha/m),rtol=1e-7,atol=1e-9)
    r.update(simultaneous_ci=ci,status="ok")
    return r


def adjust(items,alpha):
    m=len(items)
    last=0.
    for i,item in enumerate(sorted((v for v in items if v['p'] is not None),key=lambda v:v['p'])):
        last=max(last,min(1.,(m-i)*item['p']))
        lo,hi=item["simultaneous_ci"]
        item.update(holm_p=last,reject=bool(last<alpha),disagreement=bool((last<alpha)==(lo<=0<=hi)))


def omitted_p(c,d):
    """Map an omitted independent id to its two-sided p. Recompute on intact units."""
    arms=d["order"]
    values={g:{} for g in arms}
    for row,link in zip(d["rows"],d["log"]["unit_links"],strict=True):
        values[row["group"]][link["unit"]]=(row["y"],row["x"])
    keys=sorted({k for group in values.values() for k in group})
    method=c["method"]
    if method=="paired":
        obs=np.array([[values[g][i][0] for g in arms] for i in keys])
    elif method=="pearson":
        obs=np.array([values[arms[0]][i] for i in keys])
    else:
        group=np.array([i in values[arms[0]] for i in keys])
        obs=np.array([values[arms[0] if flag else arms[1]][i][0] for i,flag in zip(keys,group)])
    stats_t,dfs=[],[]
    for i in range(len(keys)):
        a=np.delete(obs,i,axis=0)
        n=len(a)
        tvalue=df=float("nan")
        if method=="paired":
            if n>=2 and not unresolved_pairs(*a.T):
                diff=a[:,0]-a[:,1]
                tvalue,df=diff.mean()/(diff.std(ddof=1)/math.sqrt(n)),n-1
        elif method=="pearson":
            if n>=4 and np.ptp(a[:,0]) and np.ptp(a[:,1]):
                r=np.corrcoef(a.T)[0,1]
                df=n-2
                tvalue=abs(r)*math.sqrt(df/(1-r*r)) if abs(r)<1 else math.inf
        else:
            mask=np.delete(group,i)
            x,y=a[mask],a[~mask]
            if min(len(x),len(y))>=2 and (np.ptp(x) or np.ptp(y)):
                u,v=x.var(ddof=1)/len(x),y.var(ddof=1)/len(y)
                tvalue=(x.mean()-y.mean())/math.sqrt(u+v)
                df=(u+v)**2/(u*u/(len(x)-1)+v*v/(len(y)-1))
        stats_t.append(tvalue)
        dfs.append(df)
    probs=stats.t.sf(np.abs(stats_t),dfs)*2
    return {i:float(p) if math.isfinite(p) else None for i,p in zip(keys,probs)}


def influence(f,configs,samples,out):
    """Hold the planned family fixed. A changed rank can affect even an untouched outcome."""
    items=f["items"]
    pool=sorted({key for item in items for key in item["unit_ids"]})
    if not pool:return
    if len(items)*len(pool)>50000 or sum(z['n']**2 for z in items)>16000000:
        f["influence_skip"]="超出逐单位重算的默认规模，未做留一分析。"
        return
    drops=[omitted_p(c,d) if v["p"] is not None else {} for c,d,v in zip(configs,samples,items,strict=True)]
    full=np.array([[lookup.get(k,v["p"]) for v,lookup in zip(items,drops)] for k in pool],dtype=float)
    # Rows represent independent units, columns represent planned tests.
    order=np.argsort(full,axis=1)
    ranked=np.take_along_axis(full,order,axis=1)
    adjusted=np.minimum(1.,np.maximum.accumulate(ranked*np.arange(len(items),0,-1),axis=1))
    corrected=np.take_along_axis(adjusted,order.argsort(axis=1),axis=1)
    rows=[]
    for j,v in enumerate(items):
        if v["p"] is None:continue
        changed=[]
        indirect=[]
        lost=[]
        finite=[]
        direct_p=[]
        for i,key in enumerate(pool):
            p=corrected[i,j]
            valid=bool(np.isfinite(p))
            changed_here=valid and bool(p<f["alpha"])!=v["reject"]
            direct=key in drops[j]
            if valid:finite.append(float(p))
            else:lost.append(key)
            if direct and valid:direct_p.append(float(p))
            if changed_here:(changed if direct else indirect).append(key)
            rows.append([key,v['y'],direct,full[i,j] if valid else None,p if valid else None,
                         "unavailable" if not valid else "changed" if changed_here else "unchanged"])
        v["influence"]=dict(union_n=len(pool),direct_decision_changes=changed,
                            indirect_decision_changes=indirect,unavailable=lost,
                            direct_estimable=len(direct_p),
                            direct_holm_range=[min(direct_p),max(direct_p)] if direct_p else None,
                            holm_range=[min(finite),max(finite)] if finite else None)
    if rows:
        table(out/"influence.csv",["omitted_unit","outcome","contributed","p","holm_p","decision"],rows)


def render(f):
    def val(x):
        if x is None:return '不可估'
        return f'{x:.6g}'
    def prob(x):return '低于计算精度' if x==0 else val(x)
    method=f["method"]
    label={"paired":"配对 t","welch":"独立样本 Welch t","pearson":"Pearson 相关"}[method]
    info=f['direction']
    m=f['m']
    level=100*(1-f['alpha'])
    items=f['items']
    hit=sum(v['reject'] is True for v in items)
    unavailable=sum(v['reject'] is None for v in items)
    lines=[f"## {label} · {info}",
        f"预定 {m} 项，{hit} 项达到 Holm 校正阈值，{unavailable} 项不可估。不可估项保留在校正分母内。"
        f"双侧 α = {val(f['alpha'])}，Bonferroni 同时区间的目标族置信水平为 {level:g}%。"
        f"比较范围依据为{f['family_basis']}。",
        f"来源为{f['basis'].rstrip('。，')}。查询或输入共 {f['n_input']} 行。各指标分别按所需字段排除，不因其他指标缺失而删除整行。"
        f"独立性依据为{f['independence_basis']}。"]
    def esc(x):return str(x).replace("|","&#124;").replace("\n"," ")
    head="相关系数 r" if method=="pearson" else "均值差"
    grid=[f"| 指标 | n | {head} | {level:g}% 同时区间 | 原始 p | Holm p | 校正判断 |",
          "|---|---:|---:|---|---:|---:|---|"]
    for v in items:
        row=[esc(v["y"]),str(v["n"])]
        if v["reject"] is None:
            row+=["—"]*4+["不可估"]
        else:
            a,b=v['simultaneous_ci']
            u=" "+esc(v['unit']) if v['unit']!="1" else ""
            decision="拒绝" if v['reject'] else "未拒绝"
            if method=="paired" and v["n"]==2:decision+="，仅 2 对"
            if v.get("influence",{}).get("direct_estimable")==0:
                decision+="，移去任一贡献单位后不可估"
            if v.get("influence",{}).get("direct_decision_changes") or v.get("influence",{}).get("indirect_decision_changes"):
                decision+="，对个别单位敏感"
            if v["disagreement"]:decision+="，与区间判断不同"
            row+=[val(v["estimate"])+u,f"[{val(a)}, {val(b)}]"+u,prob(v["p"]),prob(v["holm_p"]),decision]
        grid.append("| "+" | ".join(row)+" |")
    lines.insert(2,"\n".join(grid))
    if f.get("influence_skip"):lines.append(f["influence_skip"])
    if any('influence' in v for v in items):
        lines.append("敏感性检查每次从整族移去一个独立单位及其全部读数，重新排序并计算 Holm p，保持计划项数不变。"
                     "直接影响只统计该指标的贡献单位。未贡献的单位也可能通过其他指标的排序改变校正判断。"
                     "详见 influence.csv。留一结果只反映稳定性，不是删样本的依据，主分析保持原样。")
    for v in items:
        title=v['y']
        unit=(" "+v["unit"]) if v["unit"]!="1" else ""
        if method=="pearson":title+=f"（{f['outcomes'][v['y']]}）"
        lines.append(f"### {title} · n = {v['n']}"+(" 对" if method=="paired" else ""))
        if v['status']=="ok":
            lo,hi=v['simultaneous_ci']
            judgment="达到校正阈值" if v['reject'] else "未达到校正阈值"
            test=(f"t({val(v['df'])}) = {val(v['t'])}" if method!="pearson" else f"df = {v['df']}")
            if method=="pearson":
                sign="正" if v["estimate"]>0 else "负" if v["estimate"]<0 else "零"
                direction="样本中为"+sign+"相关"
            else:
                sign="高于" if v["estimate"]>0 else "低于" if v["estimate"]<0 else "等于"
                direction=f"样本中 {v['groups'][0]['group']} 的均值{sign} {v['groups'][1]['group']}"
            lines.append(f"{direction}，{test}，{judgment}。"+
                         ("同时区间包含零。" if lo<=0<=hi else "同时区间不含零。"))
            if method=="paired":
                normality=v['difference_normality_p']
                if v['n']==2:
                    diag="仅有 2 对，无法做 Shapiro–Wilk 检验。自由度只有 1，区间和检验高度依赖正态假设，证据有限"
                elif normality is None:
                    diag="未计算配对差值的 Shapiro–Wilk 检验，请核对样本规模和差值变异"
                else:
                    diag="配对差值 Shapiro–Wilk p = "+prob(normality)
                    if normality<f["alpha"]:
                        diag+="，提示差值可能偏离正态。请检查差值分布与极端值，保留预定检验"
            else:
                diag="因变量各组 Shapiro–Wilk p = "+", ".join(map(prob,v['normality_p']))
                if method=="welch":diag+="，中位数 Levene p = "+prob(v.get('levene_median_p'))
                else:
                    diag+=f"，自变量均值 {val(v['x_summary']['mean'])}、标准差 {val(v['x_summary']['sd'])}、Shapiro–Wilk p = "+prob(v['x_normality_p'])
            lines.append(diag+"。")
            if method=="pearson":
                bins="、".join(f"[{val(b['lower'])}, {val(b['upper'])}]（n={b['n']}）{val(b['mean_residual'])}" for b in v['linearity'])
                lines.append(f"按 {v['y']} 的四分位点分段，保留并列值，拟合 {f['x']} 对该指标的直线。各段平均残差分别为 {bins}，单位 {f['x_unit']}。检查是否存在系统弯曲。")
            if "influence" in v:
                a=v["influence"]
                changes=len(a["direct_decision_changes"])
                indirect=len(a["indirect_decision_changes"])
                invalid=len(a["unavailable"])
                direct=a["direct_estimable"]
                if direct:
                    desc=(f"逐一移去本项 {v['n']} 个贡献单位时，{direct} 次仍可估，其中 {changes} 次改变校正判断。"
                          + (f"另有 {invalid} 次变为不可估。" if invalid else "")
                          + "直接留一可估时的 Holm p 范围为 "+" 至 ".join(map(prob,a["direct_holm_range"]))+"。")
                else:
                    desc=f"移去本项任一贡献单位后均不可估（{invalid}/{v['n']}）。无法评估校正判断的稳定性。"
                others=a['union_n']-v['n']
                if others:
                    desc+=f"另有 {others} 次只移去其他指标的单位，其中 {indirect} 次改变本项判断。"
                lines.append(desc+("**判断对单个单位敏感。**" if changes+indirect else ""))
        else:lines.append("不可估，"+v['reason']+"。不作拒绝判断。")
        if v.get("differences"):
            d=v['differences']
            lines.append(f"配对差值的样本标准差 {val(d['sd'])}，中位数 {val(d['median'])}。正差 {d['positive']} 对，零差 {d['zero']} 对，负差 {v['n']-d['positive']-d['zero']} 对。")
        parts=[f"{g['group']+' 组' if method!='pearson' else '有效观测'} n = {g['n']}，均值 {val(g['mean'])}，样本标准差 {val(g['sd'])}，中位数 {val(g['median'])}" for g in v['groups']]
        if parts:lines.append("。".join(parts)+f"。测量单位为 {f['outcomes'][v['y']]}。")
        labels={"duplicate":"完全重复导入","incomplete_pair":"失伴","missing":"缺失","invalid":"无效","outside_approved_bounds":"超出约定范围"}
        reasons="、".join(" ".join(labels.get(z,z) for z in k.split(":"))+f" {n} 行" for k,n in v['exclusions'].items())
        lines.append(f"排除 {v['n_excluded']} 行，保留 {v['n_contributing']} 条读数，组内 IQR 提示 {len(v['iqr_review'])} 个。"
                    +("原因可重叠，包括"+reasons+"。" if reasons else ""))
    if any(v['disagreement'] for v in items):
        lines.append("Holm 按原始概率从小到大逐步校正，同时区间对每项使用相同的 α/m，因而 Holm 达标时区间仍可能含零。检验按预定 Holm 解释。")
    if method=="pearson":
        lines.append("r 无量纲，区间采用 Fisher z 近似。检查散点的线性、极端点与分层，边际正态性不能验证联合正态或线性。检验和区间的校准依赖独立性及联合分布假设。")
    elif method=="welch":
        lines.append("Welch 允许组间方差不同。小样本需复核组内分布与极端点。Shapiro–Wilk 或 Levene 的小 p 分别提示正态性或等方差假设存疑。")
    else:
        lines.append("n 为完整对数，配对 t 关注差值的分布和不同单位间的独立性。Shapiro–Wilk 的小 p 提示差值正态性存疑。")
    lines.append("1.5 倍四分位距仅标记供复核。诊断无法证明假设成立。缺失若与结果相关可能引入偏差，各项分析人群可能不同。"
                 "统计显著性不能替代实际意义，未达阈值不能证明相等，相关或组间差异本身不能证明因果。")
    return "\n\n".join(lines).replace("。。","。")+"\n"


def run(plan,base,out):
    """Write auditable results for exactly one family. Return the JSON reloaded from disk."""
    base,out=Path(base),Path(out)
    configs=list(plans(plan))
    m=len(configs)
    alpha=float(plan.get("alpha",.05))
    raw,meta=source(plan,base)
    if not raw and not (plan.get("allow_empty") is True and plan.get("empty_basis")):
        raise ValueError("empty query, check population first or document an authorized empty table")
    method=plan['method']
    direction=(f"与 {plan['x']}（{plan['x_unit']}）的线性关联" if method=="pearson" else " 减 ".join(plan["order"]))
    result=dict(method=method,direction=direction,alpha=alpha,m=m,family_basis=plan['family_basis'],
                x=plan.get("x"),x_unit=plan.get("x_unit"),
                basis=plan['basis'],independence_basis=plan['independence_basis'],outcomes=plan["outcomes"],
                n_input=len(raw),items=[],scipy=scipy.__version__,source_sha256=meta["sha256"])
    out.mkdir(parents=True,exist_ok=False)
    put(out/"plan.json",saved_plan(plan,base,out))
    put(out/"source.json",dict(metadata=meta,records=raw))
    links=[]
    samples=[]
    for c in configs:
        d=cohort(c,base,snapshot=(raw,meta),allow_empty=True)
        samples.append(d)
        item=one(c,d,m,alpha)
        result["items"].append(item)
        links.extend([c["y"],*row] for row in d["log"]["record_map"])
    adjust(result["items"],alpha)
    if plan.get("influence",True):influence(result,configs,samples,out)
    table(out/"records.csv",["outcome","record","group","unit_id","status","analysis_record","value"],links)
    put(out/"family.json",result)
    saved=get(out/"family.json")
    (out/"report.md").write_text(render(saved),encoding="utf8")
    if sha(base/plan['input'])!=meta['sha256']:raise ValueError("input changed while running")
    put(out/"receipt.json",dict(status="complete" if all(v["status"]=="ok" for v in saved['items']) else "partial",
        source=meta['sha256'],files={p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()},
        code={name:sha(Path(__file__).with_name(name)) for name in ("cohort.py","estimate.py","endpoints.py")}))
    return saved


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("plan",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    run(get(args.plan),args.plan.parent,args.out)
