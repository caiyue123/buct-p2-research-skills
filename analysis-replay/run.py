"""Content-addressed, restartable analysis with a last-step publication receipt."""
from pathlib import Path
import argparse
import hashlib
import sys
import time
from collections import Counter
import platform
import shutil
import re
import csv
import scipy
import numpy
import matplotlib
from cohort import get,put,sha,cohort,save_cohort
from estimate import analyse,explain
from draw import draw
from recalculate import verify


def run(plan,work,stop=None):
    work.mkdir(parents=True,exist_ok=True)
    state=work/"current.json"
    if state.exists() and get(state).get("owner")!="analysis-replay":
        raise ValueError("dedicate a work directory to this workflow")
    previous=get(state) if state.exists() else {}
    info=dict(owner="analysis-replay",status="running",stage="input",steps=[],run_ns=time.time_ns())
    def publish():
        history=work/"history"
        history.mkdir(exist_ok=True)
        put(history/(str(info["run_ns"])+".json"),info)
        put(state,info)
    put(state,info)
    try:
        c=get(plan)
        source=plan.parent/c["input"]
        code={f.name:sha(f) for f in Path(__file__).parent.glob("*.py")}
        inputs=dict(plan=sha(plan),source=sha(source),code=code,python=platform.python_version(),
                    scipy=scipy.__version__,numpy=numpy.__version__,matplotlib=matplotlib.__version__)
        import json
        key=hashlib.sha256(json.dumps(inputs,sort_keys=True).encode()).hexdigest()[:24]
        if Path(str(source)+"-wal").exists():
            raise ValueError("use an immutable database snapshot")
        dest=work/key
        dest.mkdir(exist_ok=True)
        info.update(version=key,inputs=inputs,previous_version=previous.get("version"),
                    changed_inputs=[k for k,v in inputs.items() if previous and previous.get("inputs",{}).get(k)!=v])
        # Plan changes get a new immutable run folder. Copy only stages with identical dependencies.
        common={k:v for k,v in inputs.items() if k!="plan"}
        statistical={"method","alpha","independence_basis","equal_variance_basis","pool_basis","pairwise","seed"}
        general={k:v for k,v in c.items() if k not in statistical and k!="plot"}
        def signature(obj):
            return hashlib.sha256(json.dumps(obj,sort_keys=True,allow_nan=False).encode()).hexdigest()
        root=signature([common,general])
        dependencies=dict(cohort=root,estimate=signature([root,{k:c[k] for k in statistical if k in c}]),
                          plot=signature([root,c.get("plot")]),report=key)
        info["dependencies"]=dependencies
        prior=previous.get("version","")
        donor=(work/prior if previous.get("status")=="complete" and re.fullmatch(r"[a-f0-9]{24}",prior)
                 and prior!=key else None)
        def clean():
            d=cohort(c,plan.parent)
            save_cohort(d,c,dest)
            if d["log"]["sha256"]!=inputs["source"]:
                raise ValueError("source changed")
        def stats():
            put(dest/"results.json",analyse(c,get(dest/"cohort.json")))
        def plot():
            draw(c,get(dest/"cohort.json"),dest)
        def report():
            d=get(dest/"cohort.json")
            r=get(dest/"results.json")
            a=get(dest/"plot.json")
            if a["source"]!=inputs["source"] or r["n"]!=len(d["rows"]) or r["groups"]!=d["summary"]:
                raise ValueError("lineage mismatch")
            with (dest/"summary.csv").open(encoding="utf-8",newline="") as f:
                table=list(csv.DictReader(f))
            if len(table)!=len(r["groups"]) or any(x["group"]!=v["group"] or int(x["n"])!=v["n"] or
                 float(x["mean"])!=v["mean"] for x,v in zip(table,r["groups"])):
                raise ValueError("summary mismatch")
            # Compare the submitted, human-facing table against the query's row population.
            with (dest/"analysis.csv").open(encoding="utf-8",newline="") as csv_in:
                exported=list(csv.DictReader(csv_in))
            observed=Counter(int(x["record"]) for x in exported)
            rejected={v["record"] for v in d["log"]["excluded"]}
            expected=set(range(1,d["log"]["n_input"]+1))
            if (set(observed)|rejected!=expected or set(observed)&rejected or
                    any(k!=1 for k in observed.values())):
                raise ValueError("input partition not conserved")
            if (Counter(x["group"] for x in exported)!=a["checked_group_n"] or
                    {int(x["record"]):(x["group"],float(x["y"]),x["pair"],x["x"]) for x in exported}!=
                    {x["record"]:(x["group"],x["y"],str(x["pair"]) if x["pair"] is not None else "",
                                  str(x["x"]) if x["x"] is not None else "") for x in d["rows"]}):
                raise ValueError("sample membership or value differs between table and plot")
            figure="figure."+c["plot"].get("formats",["png"])[0]
            text="# "+c["plot"]["title"]+"\n\n"+explain(c,r)
            text+=f"\n![{c['y']}]({figure})\n\n"+(dest/"caption.md").read_text(encoding="utf-8")
            text+=f"\n\n## Sample accounting\n\n{len(expected)} input = {len(exported)} included + {len(rejected)} excluded.\n"
            baseline=d["log"].get("population")
            if baseline and baseline["status"]=="matched":
                text+=f"\nPre-filter population: {baseline['expected']} distinct units, checked on {', '.join(baseline['keys'])}. No missing or excess keys. Basis: {baseline['basis']}.\n"
            elif baseline:
                text+="\nNo independent reference query. Counts begin after SQL retrieval.\n"
            verification=verify(dest)
            text+="\nIndependent CSV recalculation passed for "+", ".join(f"{key} = {value:.6g}" for key,value in verification["recomputed"].items())+". P values and intervals require separate review.\n"
            reasons=Counter(reason for row in d["log"]["excluded"] for reason in row["reasons"])
            if reasons:
                text+="Exclusion reasons can overlap. "+", ".join(f"{k} ({v})" for k,v in sorted(reasons.items()))+".\n"
            if a.get("scatter"):
                for group,group_marks in a["scatter"].items():
                    text+=f"\n{group}: {group_marks['records']} observations at {group_marks['distinct']} coordinates. Multiple records at one location remain in the analysis.\n"
            if r.get("method") in ("pearson","spearman","linear"):
                text+="\nThe association is conditional on the observed range. Check group composition and repeated measurements before interpreting it.\n"
            if r.get("method") in ("welch_anova","anova") and r.get("welch_pairs"):
                significant=[p for p in r["welch_pairs"] if p["holm_p"]<r["alpha"]]
                text+=f"\n{len(significant)} of {len(r['welch_pairs'])} prespecified contrasts had Holm-adjusted p below {r['alpha']}. Inspect the effect sizes and simultaneous intervals above.\n"
            text+=f"\nVersion {key}. See cohort.json for query and exclusions, results.json for assumptions and estimates, marks.csv for figure values.\n"
            (dest/"report.md").write_text(text,encoding="utf-8")
        stages=[("cohort",clean,["cohort.json","plan.json","summary.csv","analysis.csv"]),
                ("estimate",stats,["results.json"]),
                ("plot",plot,["plot.json","marks.csv","caption.md"]+["figure."+x for x in c["plot"].get("formats",["png","pdf"])]),
                ("report",report,["report.md"])]
        invalidated=set()
        hashes={}
        for name,fn,files in stages:
            info.update(stage=name)
            put(state,info)
            receipt=dest/(name+".done.json")
            start=time.monotonic()
            refresh="cohort" in invalidated or (name=="report" and bool(invalidated))
            reason="upstream" if refresh else "no receipt"
            invalid=[]
            try:
                saved=get(receipt) if receipt.is_file() else {}
                invalid=[f for f in files if not (dest/f).is_file() or saved.get(f)!=sha(dest/f)]
                ok=not invalid and set(saved)==set(files)
                if not refresh and receipt.is_file():
                    reason="verified" if ok else "artifact mismatch"
            except (OSError,ValueError,AttributeError,TypeError):
                ok=False
                reason="invalid receipt"
            if (not refresh and not receipt.exists() and donor and name!="report"
                    and previous.get("dependencies",{}).get(name)==dependencies[name]):
                # A receipt alone is insufficient. Check the last published hashes again.
                needed=[f for f in files if f!="plan.json"]
                published=previous.get("artifacts",{})
                if all((donor/f).is_file() and published.get(f)==sha(donor/f) for f in needed):
                    for f in needed:
                        shutil.copyfile(donor/f,dest/f)
                        if sha(dest/f)!=published[f]:raise ValueError("stage copy changed: "+f)
                    if name=="cohort":put(dest/"plan.json",c)
                    put(receipt,{f:sha(dest/f) for f in files})
                    ok=True
                    invalid=[]
                    reason="matched stage dependencies and prior hashes"
                else:
                    reason="prior output changed"
            if not ok or refresh:
                refresh=True
                invalidated.add(name)
                fn()
                put(receipt,{f:sha(dest/f) for f in files})
            if name=="cohort" and get(dest/"plan.json")!=c:
                raise ValueError("plan no longer describes the current cohort")
            hashes.update(get(receipt))
            info["steps"].append(dict(stage=name,reused=not refresh,reason=reason,invalid=invalid,
                                      seconds=round(time.monotonic()-start,5)))
            if stop==name:
                info.update(status="paused")
                publish()
                return info
        if sha(source)!=inputs["source"] or sha(plan)!=inputs["plan"] or any(sha(dest/f)!=v for f,v in hashes.items()):
            raise ValueError("input or output changed during run")
        info.update(status="complete",artifacts=hashes)
        publish()
        return info
    except Exception as exc:
        info.update(status="failed",error=f"{type(exc).__name__}: {exc}")
        publish()
        put(work/("failure-"+str(time.time_ns())+".json"),info)
        raise


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("plan",type=Path)
    p.add_argument("work",type=Path)
    p.add_argument("--stop-after",choices=["cohort","estimate","plot"])
    args=p.parse_args()
    result=run(args.plan,args.work,args.stop_after)
    print(result["status"],args.work/result["version"])
