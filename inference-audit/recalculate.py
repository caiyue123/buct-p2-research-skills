"""Rebuild estimates from serialized CSV. Cross-check t contrasts with SciPy."""
from collections import Counter
from statistics import fmean,variance
from math import isclose,fsum,sqrt
import csv,json,hashlib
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
    with (folder/"record-map.csv").open(encoding="utf-8",newline="") as fh:
        flow=list(csv.DictReader(fh))
    if len(flow)!=len(audit["source_rows"]):raise ValueError("incomplete record map")
    for line in audit["excluded"]:
        item=flow[line["record"]-1]
        if int(item["record"])!=line["record"] or item["status"]!="|".join(line["reasons"]) or item["analysis_value"] or item["analysis_record"]:
            raise ValueError("excluded row mapped to an analysis result")
    accounted=[v["record"] for v in audit["excluded"]]
    for obs,link in zip(raw,mapping):
        refs=[int(x) for x in link["contributors"].split(",")]
        if obs["record"]!=str(refs[0]) or obs["record"]!=link["record"] or link["group"]!=obs["group"]:
            raise ValueError("independent row mapping mismatch")
        vals=[]
        for j in refs:
            row=audit["source_rows"][j-1]
            item=flow[j-1]
            if (int(item["record"])!=j or item["analysis_record"]!=obs["record"] or
                item["status"]!="used" or item["group"]!=obs["group"] or
                (audit.get("unit_column") and item["unit_id"]!=link["unit"]) or
                float(item["analysis_value"])!=float(obs["y"])):
                raise ValueError("source-to-analysis mapping mismatch")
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
    if res["unit"]!=plan["unit"] or res["excluded"]!=len(audit["excluded"]):raise ValueError("wrong unit or exclusions")
    results={}
    def compare(label,actual,expected):
        if type(expected) not in (int,float) or not isclose(actual,expected,rel_tol=1e-8,abs_tol=0 if label=="p" else 1e-10):
            raise ValueError("independent recalculation disagrees: "+label)
        results[label]=float(actual)
    if len(res["groups"])!=len(names):raise ValueError("wrong number of groups")
    for key,m,count,group in zip(names,means,ns,res["groups"]):
        if group["n"]!=count or group["group"]!=key:raise ValueError("independent group mismatch")
        compare("mean of "+key,m,group["mean"])
        if count>1:compare("sd of "+key,sqrt(variance(groups[names.index(key)])),group["sd"])
        elif group["sd"] is not None:raise ValueError("singleton SD")
    if method in ("paired","welch"):
        if method=="paired":
            byid=[{v["pair"]:float(v["y"]) for v in raw if v["group"]==key} for key in names]
            if set(byid[0])!=set(byid[1]) or 2*len(byid[0])!=n:raise ValueError("pair mismatch")
            diff=[v-byid[1][i] for i,v in byid[0].items()]
            se=sqrt(variance(diff)/len(diff))
            compare("estimate",fmean(diff),res["estimate"])
            compare("n_pairs",len(diff),res["n_pairs"])
        else:
            compare("estimate",means[0]-means[1],res["estimate"])
            se=sqrt(fsum(variance(g)/len(g) for g in groups))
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
        grand=fmean(y)
        between=fsum(size*(avg-grand)**2 for avg,size in zip(means,ns))
        compare("F",(between/residual)*(n-k)/(k-1),res["F"])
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
    extra=[]
    alpha=float(plan.get("alpha",.05))
    if alpha!=res["alpha"]:raise ValueError("alpha changed")
    from scipy import stats
    def verify_limits(bounds):
        for label,ref,v in zip(("ci_low","ci_high"),bounds,res["ci"],strict=True):
            compare(label,ref,v)
    if method in ("welch_anova","anova","kruskal"):
        if method=="kruskal":
            compare("df",k-1,res["df"])
            compare("p",stats.chi2.sf(h,k-1),res["p"])
            compare("rank effect",(h-k+1)/(n-k),res["estimate"])
        else:
            df2=(k*k-1)/(3*b) if method=="welch_anova" else n-k
            compare("df1",k-1,res["df"][0])
            compare("df2",df2,res["df"][1])
            compare("p",stats.f.sf(results["F"],k-1,df2),res["p"])
            if method=="welch_anova":
                compare("descriptive_eta2",1-fsum(variance(g)*(len(g)-1) for g in groups)/(variance(y)*(n-1)),res["descriptive_eta2"])
        extra.append("omnibus effect, degrees of freedom and p")
    if method in ("pearson","linear"):
        compare("df",n-2,res["df"])
        if method=="pearson":
            ref=stats.pearsonr(x,y)
            compare("p",ref[1],res["p"])
            if hasattr(ref,"confidence_interval"):
                verify_limits(ref.confidence_interval(confidence_level=1-alpha))
                extra.append("Pearson interval")
        else:
            slope=stats.linregress(x,y)
            compare("intercept",slope.intercept,res["intercept"])
            compare("se",slope.stderr,res["se"])
            compare("r2",slope.rvalue**2,res["r2"])
            compare("p",slope.pvalue,res["p"])
            half=stats.t.isf(alpha/2,n-2)*slope.stderr
            verify_limits((slope.slope-half,slope.slope+half))
        extra.append("association df and p")
    if method=="spearman":
        mode=plan.get("p_method","asymptotic")
        if mode!=res["p_method"]:raise ValueError("wrong p calibration")
        if mode=="asymptotic":compare("p",stats.spearmanr(x,y)[1],res["p"])
        else:
            calibration=res["calibration"]
            adj=int(mode=="monte_carlo")
            compare("p",(calibration["extreme"]+adj)/(calibration["permutations"]+adj),res["p"])
        extra.append("asymptotic p" if mode=="asymptotic" else "p from recorded permutation counts")
    if method in ("anova","welch_anova") and plan.get("pairwise",True) and "welch_pairs" not in res:
        if sum(len(set(g))==1 for g in groups)<2 or not res.get("pairwise_unavailable"):
            raise ValueError("missing comparison family")
    if method in ("welch","paired") or "welch_pairs" in res:
        from scipy import stats
        from itertools import combinations
        def close(label,x,y):
            if not isclose(x,y,rel_tol=1e-7,abs_tol=0 if label.endswith("p") else 1e-9):
                raise ValueError("contrast mismatch "+label)
        checked=set()
        def check(item,a,b,paired=False,m=1):
            test=stats.ttest_rel(a,b) if paired else stats.ttest_ind(a,b,equal_var=False)
            close("p",item["p"],test.pvalue)
            close("t",item["t"],test.statistic)
            close("difference",item["estimate"],fmean(x-y for x,y in zip(a,b,strict=True)) if paired else fmean(a)-fmean(b))
            if hasattr(test,"df"):
                close("df",item["df"],test.df)
            if hasattr(test,"confidence_interval"):
                checked.add("SciPy df and t intervals")
                for key,level in [("ci",1-alpha)]+([("bonferroni_ci",1-alpha/m)] if "first" in item else []):
                    ci=test.confidence_interval(confidence_level=level)
                    for x,y in zip(item[key],ci,strict=True):close(key,x,y)
            return float(test.pvalue)
        if method=="paired":
            aligned=[[d[q] for q in sorted(d)] for d in byid]
            check(res,*aligned,paired=True)
        elif method=="welch":
            check(res,*groups)
        else:
            pairs=res["welch_pairs"]
            count=k*(k-1)//2
            pvals=[]
            for (i,j),item in zip(combinations(range(k),2),pairs,strict=True):
                if (names[i],names[j])!=(item["first"],item["second"]):raise ValueError("contrast order")
                pvals.append(check(item,groups[i],groups[j],m=count))
            ordered=sorted(pvals)
            corrected=[]
            for rank,p in enumerate(ordered):
                corrected.append(min(1,max(corrected[-1] if corrected else 0,(count-rank)*p)))
            lookup=dict(zip(ordered,corrected))
            for item,p in zip(pairs,pvals):
                close("Holm p",item["holm_p"],lookup[p])
                lo,hi=item["bonferroni_ci"]
                flags=(item["holm_p"]<alpha,lo<=0<=hi)
                if flags!=(item["holm_reject"],item["simultaneous_contains_zero"]) or (flags[0]==flags[1])!=item["different_decisions"]:
                    raise ValueError("inconsistent comparison decisions")
            extra.append("all pair directions and Holm adjustments")
        extra.append("SciPy t and two-sided p")
        extra.extend(sorted(checked))
    receipt=folder/"receipt.json"
    if receipt.exists():
        ticket=read("receipt.json")
        for name,digest in ticket["artifacts"].items():
            if Path(name).name!=name or hashlib.sha256((folder/name).read_bytes()).hexdigest()!=digest:
                raise ValueError("artifact changed after estimation: "+name)
    return dict(method=method,n=n,recomputed=results,scope="Primary estimates and counts",also_checked=extra)

if __name__=="__main__":
    import sys
    print(json.dumps(verify(Path(sys.argv[1])),ensure_ascii=False,indent=2))
