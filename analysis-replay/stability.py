"""Recompute selected contrasts after one transparent change. Keep all primary observations."""
from __future__ import annotations

from collections import defaultdict
from math import fsum, sqrt, isclose, isfinite
from statistics import mean, median, correlation, quantiles
from decimal import Decimal
from sources import Gap, need, text, dec, missing, write_csv
from inference import difference, omnibus, relation, paired_difference
from cohort import columns, checkcols


def center(seq):
    v0=seq[0]
    z=[x-v0 for x in seq]
    avg=fsum(z)/len(z)
    return [v-avg for v in z],avg+v0


def product(x,y):
    return fsum(a*b for a,b in zip(x,y))


def r_stats(x,y):
    xx,yy,xy=product(x,x),product(y,y),product(x,y)
    if not xx or not yy:
        return None, None
    return max(-1., min(1., xy/sqrt(xx)/sqrt(yy))),xy/xx


def stratify(a,c,s,lookup,codes,check):
    key=a["strata"]
    groups=defaultdict(list)
    unlabelled=[]
    for r in c["values"]:
        raw=lookup[r['lines'][0]][key]
        if missing(raw,codes.get(key,[])):
            unlabelled.append(r["id"])
        else:
            groups[text(raw)].append(r)
    if len(groups)<2 or unlabelled:
        s["issues"].append(f"分层比较需要至少两层且同一分析集的每条记录均有 {key}。缺失 {len(unlabelled)} 条，示例 {unlabelled[:4]}。请核实目标样本")
        return
    # Translate first, preserving precision at large offsets.
    base=c['values'][0]
    raw_x=[v["x"]-base['x'] for v in c["values"]]
    raw_y=[v["y"]-base['y'] for v in c["values"]]
    xc,xmean=center(raw_x);yc,ymean=center(raw_y)
    groups_summary=[]; by_group={}; observed=[]
    xs=[];ys=[];between=[]
    for group, rows in sorted(groups.items()):
        x, mx=center([r["x"]-base["x"] for r in rows])
        y, my=center([r["y"]-base["y"] for r in rows])
        r,b=r_stats(x,y)
        by_group[group]=r
        xs.extend(x);ys.extend(y)
        between.append(len(rows)*(mx-xmean)*(my-ymean))
        groups_summary.append(dict(group=group,n=len(rows),r=r,slope=b,x_mean=mx+base['x'],y_mean=my+base['y'],
                                   x_min=min(v['x'] for v in rows),x_max=max(v['x'] for v in rows)))
        for point,u,v in zip(rows,x,y):
            observed.append(dict(group=group,id=point["id"],x=point["x"],y=point["y"],dx=u,dy=v))
    total=product(xc,yc); within=product(xs,ys); cross=fsum(between)
    denom=sqrt(product(xc,xc))*sqrt(product(yc,yc))
    need(abs(total-within-cross) <= max(denom*1e-10,1e-300),"cross-product decomposition failed")
    pooled=s["test"]["r"]
    r,b=r_stats(xs,ys)
    need(isclose(pooled,total/denom,rel_tol=2e-9,abs_tol=1e-11),"pooled association differs")
    # Distinct path: recompute via exact mean on Python floats, then correlate the residuals.
    independent=[]
    for k,rows in groups.items():
        u=[v["x"]-base["x"] for v in rows];v=[v["y"]-base["y"] for v in rows]
        au=mean(u);av=mean(v)
        if by_group[k] is not None:
            need(isclose(correlation(u,v),by_group[k],rel_tol=1e-8,abs_tol=1e-10),"stratum r differs for "+k)
        independent.extend((a0-au,b0-av) for a0,b0 in zip(u,v))
    if r is not None:
        rx,ry=zip(*independent)
        check["centered_r"]=correlation(rx,ry)
        need(isclose(check["centered_r"],r,rel_tol=1e-8,abs_tol=1e-10),"group-centering check differs")
    else:
        s["issues"].append("组内去均值后至少一个变量为常量，无法计算组内相关")
    s["stratified"]=dict(column=key,pooled_r=pooled,centered_r=r,pooled_slope=total/product(xc,xc),centered_slope=b,
                         by_group=by_group,summary=groups_summary,within_cross=within,between_cross=cross,total_cross=total,
                         within_contribution=within/denom,between_contribution=cross/denom,
                         opposite=bool(r is not None and pooled*r<0))
    c["strata"]=observed


def metric(a,rows,groups):
    m=a["method"]
    if m in ("spearman","pearson","linear"):
        k={"spearman":"rho","pearson":"r","linear":"slope"}[m]
        if len(rows)<3:
            raise Gap("有效观测不足 3")
        answer=relation(rows,m,a["alpha"])
        # Second path computes an unscaled, independently centered effect. Never compare p to a significance threshold here.
        u=[x["x"]-rows[0]["x"] for x in rows];v=[x["y"]-rows[0]["y"] for x in rows]
        if m=="spearman":
            def ranks(values):
                from itertools import groupby
                q={};i=0
                for value,sequence in groupby(sorted(values)):
                    n=sum(1 for _ in sequence);q[value]=i+(n+1)/2;i+=n
                return [q[t] for t in values]
            ref=correlation(ranks(u),ranks(v))
        elif m=="pearson":
            ref=correlation(u,v)
        else:
            du,_=center(u);dv,_=center(v)
            ref=product(du,dv)/product(du,du)
        need(isclose(answer[k],ref,rel_tol=2e-8,abs_tol=2e-10),"alternative "+k+" differs")
        return k,answer[k]
    if m=="describe":
        if not rows:
            raise Gap("没有观测")
        return "mean",mean(r["y"] for r in rows)
    vals=defaultdict(list)
    for r in rows:
        vals[r["group"]].append(r)
    if any(not vals[g] for g in groups):
        raise Gap("有组没有观测")
    if m in ("anova","welch_anova"):
        sets=[[r["y"] for r in vals[g]] for g in groups]
        return "f",omnibus(sets,m=="welch_anova")['f']
    if m in ("welch","paired"):
        first,second=groups
        if m=="paired":
            u={r["unit_id"]:r["y"] for r in vals[first]}
            v={r["unit_id"]:r["y"] for r in vals[second]}
            need(set(u)==set(v),"partial pair in sensitivity")
            return "difference",mean(paired_difference(u[t],v[t]) for t in u)
        return "difference",float(sum(Decimal(str(v['y'])) for v in vals[first])/len(vals[first])-
                                  sum(Decimal(str(v['y'])) for v in vals[second])/len(vals[second]))
    raise Gap("当前方法未定义替代分析")


def paired_readings(a,c,s):
    """Show when an overall association does not order every pair of observations."""
    points=c["values"]
    if len(points)<2:return
    detail=s["diagnostics"]
    data=[v["x"] for v in points]
    lo,mid,hi=quantiles(data,n=4,method="inclusive")
    span=1.5*(hi-lo)
    detail["x_summary"]=dict(n=len(data),mean=mean(data),median=mid,q1=lo,q3=hi,minimum=min(data),maximum=max(data),
                             iqr_review=[v["id"] for v in points if not lo-span<=v["x"]<=hi+span])
    if not a.get("strata") or not s.get("stratified"):return
    grouped=defaultdict(list)
    loc={r["id"]:r["lines"][0] for r in points}
    for v in c.get("strata",[]):grouped[v["group"]].append(v)
    # At the same x no order is implied. Keep the most informative y within each tie block.
    import itertools
    direction=s["stratified"]["pooled_r"]
    if not direction:return
    sign=1 if direction>0 else -1
    for group,items in grouped.items():
        prior=None
        for x,batch in itertools.groupby(sorted(items,key=lambda t:t['x']),lambda t:t["x"]):
            q=list(batch)
            if prior:
                contrast=next((r for r in q if sign*(r["y"]-prior["y"])<0),None)
                if contrast:
                    s["stratified"]["example"]={"group":group,"records":[dict(id=t["id"],x=t["x"],y=t["y"],line=loc[t["id"]]) for t in (prior,contrast)]}
                    return
            best=max(q,key=lambda r:sign*r["y"])
            if prior is None or sign*best["y"]>sign*prior["y"]:prior=best


def assess(data,plan,a,c,s,check):
    lookup={r["line"]:r['data'] for r in data["records"]}
    codes=plan.get("missing",{})
    for k in ("strata","unique_by","observed_only"):
        if k in a and a[k]!="*":
            checkcols(columns(a[k]),data["columns"],k)
    if a.get("strata"):
        stratify(a,c,s,lookup,codes,check)
    if a.get("x"):
        paired_readings(a,c,s)
    if not s["test"] and a["method"]!="describe":
        return
    rows=c["values"]
    if not rows:
        return
    alternatives={}
    def compare(name,exclude,label,fields,required=False):
        kept=[r for r in rows if r['unit_id'] not in exclude]
        record=dict(label=label,n=len({x["unit_id"] for x in kept}),removed_ids=sorted(exclude),columns=fields)
        alternatives[name]=record
        try:
            k,v=metric(a,kept,c["order"])
            primary=mean(r["y"] for r in rows) if k=="mean" else s["test"][k]
            need(isfinite(v) and isfinite(v-primary),"non-finite alternative")
            record.update(metric=k,primary=primary,value=v,delta=v-primary,opposite=bool(primary*v<0),**{k:v})
        except (Gap,ArithmeticError,ValueError) as exc:
            record['reason']=str(exc)
            if required:
                s["issues"].append(label+"无法计算。"+str(exc))
    if "unique_by" in a:
        fields=columns(a["unique_by"]) if a["unique_by"]!="*" else data["audit"]["content_fields"]
        need(fields and all(k in fields for k in (a["y"],a.get("x"),a.get("group")) if k),
             "unique_by must include all measured and grouping fields in this analysis")
        keys_seen=set(); drop=set()
        for r in sorted(rows,key=lambda v:v["lines"][0]):
            row=lookup[r["lines"][0]]
            # Exact recorded scalar values. Do not equate '02' and '2' or collapse different identifiers in primary analysis.
            sig=tuple(row[k] for k in fields)
            if sig in keys_seen:
                drop.add(r["unit_id"])
            keys_seen.add(sig)
        compare("unique",drop,"指定原始字段相同各取首次",fields,True)
    if "observed_only" in a:
        fields=columns(a["observed_only"])
        drop={r['unit_id'] for r in rows if any(missing(lookup[r["lines"][0]][k],codes.get(k,[])) for k in fields)}
        compare("observed",drop,"仅保留附加字段完整的样本",fields,True)
    flagged={i for g in s['groups'] for i in g.get('iqr_review',[])}
    if flagged and (a["method"]!="describe" or len(c["order"])==1):
        units={r["unit_id"] for r in rows if r["id"] in flagged}
        compare("iqr",units,"暂不计入响应值有 IQR 标记的单元",[a["y"]])
    if a["method"]=="anova":
        grouped=defaultdict(list)
        for row in rows:grouped[row["group"]].append(row["y"])
        try:
            g=omnibus([grouped[k] for k in c["order"]],True)
            s["welch_check"]=g
        except (Gap,ArithmeticError,ValueError) as exc:
            s["welch_check"]={"reason":str(exc)}
    if alternatives:
        s["alternatives"]=alternatives
        check['alternative_counts']={k:v['n'] for k,v in alternatives.items()}
    if a["method"] in ("welch","paired") and len(c["order"])==2:
        first,second=c["order"]
        x=[r['y'] for r in rows if r["group"]==first]
        y=[r['y'] for r in rows if r["group"]==second]
        med=median([paired_difference(i,j) for i,j in zip(x,y)]) if a["method"]=="paired" else paired_difference(median(x),median(y))
        s["diagnostics"]["median_contrast"]=med


def evidence_tables(root,data,results):
    # One row per source column. Values stay in raw.json; only declared missing codes are removed.
    cols=data["sources"]["primary"]["columns"]
    quality=[]
    for k in cols:
        items=[r["raw"][k] for r in data["records"]]
        quality.append(dict(field=k,records=len(items),blank=data["audit"]["blank_counts"][k],
                            missing=data["audit"]["missing_counts"][k],distinct_nonblank=len({x for x in items if text(x)}),
                            parseable_numbers_before_rules=sum(dec(x) is not None for x in items)))
    write_csv(root/"quality.csv",quality,list(quality[0]))
    alts=[];strata=[]
    for a,c,s,f in results:
        for k,v in s.get("alternatives",{}).items():
            alts.append({**v,"analysis":a['name'],"rule":k,"columns":json_list(v["columns"]),"removed_ids":json_list(v["removed_ids"])})
        for v in c.get("strata",[]):
            strata.append(dict(analysis=a['name'],**v))
    if alts:
        keys="analysis rule label columns n metric primary value delta opposite removed_ids reason".split()
        write_csv(root/"sensitivity.csv",[{k:r.get(k) for k in keys} for r in alts],keys)
    if strata:
        write_csv(root/"strata.csv",strata,"analysis id group x y dx dy".split())


def json_list(x):
    import json
    return json.dumps(x,ensure_ascii=False,separators=(",",":"))
