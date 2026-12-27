"""Additive contributions to a point estimate. These are arithmetic, not leave-one-out effects or causal shares."""
from __future__ import annotations
import csv,json
from collections import Counter, defaultdict
from math import sqrt, fsum, isclose, isfinite, hypot
from pathlib import Path
from statistics import mean
from decimal import Decimal
from sources import read,need,write_csv


def centered(values):
    base=values[0]
    moved=[x-base for x in values]
    mu=fsum(moved)/len(moved)
    return [x-mu for x in moved]


def ranks(values):
    freq=Counter(values)
    scale={};done=0
    for k,n in sorted(freq.items()):
        scale[k]=done+(n+1)/2
        done+=n
    return [scale[x] for x in values]


def components(a,c,s):
    rows=c["values"]
    method=a["method"]
    col="analysis id linked_id source_rows group unit_id x y linked_y left right term".split()
    output=[]
    def add(v,left,right,other=None):
        z=dict(analysis=a["name"],id=v["id"],linked_id=other["id"] if other else "",
               source_rows=" ".join(map(str,v["lines"]+(other["lines"] if other else []))),
               group=v["group"],unit_id=v["unit_id"],x=v.get("x"),y=v["y"],linked_y=other["y"] if other else None,
               left=left,right=right,term=left*right)
        if not all(isfinite(z[k]) for k in ("left","right","term")):raise ArithmeticError("nonfinite term")
        output.append(z)
    counts=Counter(v["group"] for v in rows)
    if not rows or (not s["test"] and method!="describe"):
        return col,[],{"status":"not_estimated"}
    info={}
    if method=="describe":
        for v in rows:add(v,v["y"],1/counts[v["group"]])
        totals={g:fsum(z["term"] for z in output if z["group"]==g) for g in counts}
        for item in s['groups']:
            if item.get("n") and not isclose(totals[item["group"]],item["mean"],rel_tol=2e-8,abs_tol=1e-10):
                raise ArithmeticError("group mean differs")
        return col,output,dict(status="checked",quantity="group_mean",formula="在每组内把 y × (1 / 该组 n) 相加。",sums=totals)
    if method in ("pearson","spearman","linear"):
        x=[r['x'] for r in rows];y=[r['y'] for r in rows]
        if method=="spearman":x,y=ranks(x),ranks(y)
        u,v=centered(x),centered(y)
        nx,ny=hypot(*u),hypot(*v)
        metric={"pearson":"r","spearman":"rho","linear":"slope"}[method]
        for i,r in enumerate(rows):add(r,u[i]/nx,v[i]/(nx if method=="linear" else ny))
        formula=("两列分别转平均秩后，" if method=="spearman" else "")+"将 x 和 y 分别减去各自均值。"
        formula+=("两列都除以 x 的离均差平方和的平方根。" if method=="linear" else "各列除以自身离均差平方和的平方根。")
        formula+="将相同行的两项相乘后求和。"
    elif method=="paired":
        metric="difference";left,right=c["order"]
        pairs=defaultdict(dict)
        for r in rows:pairs[r["unit_id"]][r["group"]]=r
        for v in pairs.values():
            one,two=v[left],v[right]
            add(one,float(Decimal(str(one["y"]))-Decimal(str(two["y"]))),1/len(pairs),two)
        formula=f"每对先算 {left} 减 {right}，乘以完整对数的倒数后相加。"
    elif method=="welch":
        metric="difference";left,right=c["order"]
        u=centered([r["y"] for r in rows])
        for z,r in zip(u,rows):
            add(r,z,(1 if r["group"]==left else -1)/counts[r["group"]])
        formula=f"所有 y 减去相同的总体样本均值，{left} 组乘以该组样本数的倒数，{right} 组取负倒数。相加得到有符号的均值差。"
    else:
        metric="f"
        # Both ANOVAs can be summed on a common scale once the denominator is fixed.
        groups=defaultdict(list)
        offset=rows[0]["y"]
        for r in rows:groups[r["group"]].append(r["y"]-offset)
        means={g:mean(v) for g,v in groups.items()}
        ss={g:fsum((x-means[g])**2 for x in vals) for g,vals in groups.items()}
        k=len(means)
        if method=="welch_anova":
            w={g:counts[g]*(counts[g]-1)/ss[g] for g in counts}
            z=fsum(w.values())
            center=fsum(w[g]/z*means[g] for g in counts)
            correction=fsum((1-w[g]/z)**2/(counts[g]-1) for g in counts)/(k*k-1)
            scale=(k-1)*(1+2*(k-2)*correction)
            formula="每组均值到加权中心的距离平方，乘以该组权重除以该组 n 及校正分母。权重为组 n 除以样本方差。逐行求和。"
        else:
            w=counts
            center=mean(r["y"]-offset for r in rows)
            scale=(k-1)*fsum(ss.values())/(len(rows)-k)
            formula="按行相加该组均值到总体样本均值的距离平方，除以组间自由度与组内均方的乘积。"
        info.update(center=center+offset,weight=dict(w),denominator=scale)
        for r in rows:
            g=r["group"];add(r,(means[g]-center)**2,(w[g]/counts[g])/scale)
    value=fsum(v['term'] for v in output)
    target=s['test'][metric]
    if not isclose(value,target,rel_tol=2e-8,abs_tol=1e-10):raise ArithmeticError(f"{metric} sum differs")
    return col,output,dict(status="checked",quantity=metric,formula=formula,sum=value,target=target,**info)


def attach(results):
    for a,c,s,f in results:
        try:
            col,rows,formula=components(a,c,s)
        except ArithmeticError as exc:
            # Do not make a second, unstable display formula supersede the independent statistical check.
            s["derivation"]={"status":"unavailable","reason":str(exc)}
            continue
        s["derivation"]=formula
        if rows:
            formula.update(table="terms.csv",rows=len(rows),provisional=s['provisional'])
            c['parts']=(col,rows)


def terms(root,results):
    rows=[]
    for a,c,s,f in results:
        if 'parts' in c:
            cols,records=c["parts"]
            rows.extend(records)
    if rows:write_csv(root/"terms.csv",rows,cols)


def locate(root,e,field):
    """Follow declared result bindings. Do not infer a source from equality of printed numbers."""
    from delivery import value,MAPPED
    result=read(root/"result.json")
    try:got=value(result,field)
    except (KeyError,IndexError,TypeError):raise ValueError("unknown result field "+field)
    need(type(got) in (float,int),"select an available numeric leaf in result.json")
    parts=field.split(".")
    if parts[0] in e["bindings"]:
        v=e["bindings"]
        for j,k in enumerate(parts):
            if isinstance(v,str):break
            v=v[int(k)] if isinstance(v,list) else v[k]
        else:j=len(parts)
        need(isinstance(v,str) and v.startswith("$"),"cannot resolve numeric binding")
        ref=v[1:].split(".")+parts[j:]
    elif parts[0]=="analysis" and len(parts)>=3:
        ref=["all",*parts[1:]]
    elif parts[0] in ("results","main_result","statistics","key_results","test"):
        ref=parts[1:]
    else:ref=parts
    name=e["analysis"][0]["name"]
    if len(ref)>2 and ref[0]=="all":name,ref=ref[1],ref[2:]
    if ref and ref[0]=="test":ref=ref[1:]
    need(len(ref)==1,"field has its own source scope; see evidence.json bindings and statistics or sensitivity table")
    return name,MAPPED.get(ref[0].lower(),ref[0].lower()),got


def explain(root,name=None,field=None):
    """Select a named analysis from the delivery, without matching equal values by coincidence."""
    root=Path(root)
    e=read(root/"evidence.json")
    endpoints=e.get("analysis",[])
    need(endpoints,"no calculated analysis in this delivery")
    if field:
        selected,role,reading=locate(root,e,field)
        need(name is None or name==selected,"field and requested endpoint differ")
        name=selected
    flow=next((q for q in endpoints if name is None or q['name']==name),None)
    need(flow is not None,"unknown analysis; choose "+str([q["name"] for q in endpoints]))
    a=flow['name'];details=read(root/flow["links"]["stats"])
    x=details.get("derivation",{})
    checks=read(root/"checks.json")[a]
    ans=dict(analysis=a,status=flow["status"],case_id=e.get("case_id"),input=e["input"],method=flow["method"],
             order=flow["order"],measures=flow["measures"],statistics=flow['result'],derivation=x,
             independently_recomputed=checks["fields"],links=flow["links"],bindings=e.get('bindings',{}),
             note="term 是固定样本下的加和项。它不等于删除个体的影响、概率或因果贡献。数值以未舍入的分析底稿为准。")
    if field:
        need(role==x.get("quantity") and (flow.get('result') or {}).get(role)==reading,
             "only the primary additive point estimate is supported; see checks.json for test statistics and probabilities")
        ans["result_field"]={"path":field,"value":reading}
    if not x.get("table"):return ans
    with (root/x["table"]).open("r",encoding="utf8",newline="") as h:
        items=[v for v in csv.DictReader(h) if v['analysis']==a]
    need(len(items)==x["rows"],"wrong term count")
    if "sum" in x:
        total=fsum(float(v['term']) for v in items)
        need(isclose(total,x["sum"],rel_tol=1e-13,abs_tol=1e-12),"wrong term sum")
        ans["recounted"]=total
    else:
        ans["recounted"]={k:fsum(float(v["term"]) for v in items if v["group"]==k) for k in x["sums"]}
        need(ans["recounted"]==x["sums"],"group sums differ")
    ans["example_rows"]=sorted(items,key=lambda x:-abs(float(x["term"])))[:3]
    return ans
