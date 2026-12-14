"""Content-addressed, restartable analysis with a last-step publication receipt."""
from pathlib import Path
import argparse
import hashlib
import sys
import time
import platform
import csv
import scipy
import numpy
import matplotlib
from cohort import get,put,sha,cohort,save_cohort
from estimate import analyse,explain
from draw import draw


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
            figure="figure."+c["plot"].get("formats",["png"])[0]
            text="# "+c["plot"]["title"]+"\n\n"+explain(c,r)
            text+=f"\n![{c['y']}]({figure})\n\n"+(dest/"caption.md").read_text(encoding="utf-8")
            text+=f"\nVersion {key}. See cohort.json for query and exclusions, results.json for assumptions and estimates, marks.csv for figure values.\n"
            (dest/"report.md").write_text(text,encoding="utf-8")
        stages=[("cohort",clean,["cohort.json","plan.json","summary.csv","analysis.csv"]),
                ("estimate",stats,["results.json"]),
                ("plot",plot,["plot.json","marks.csv","caption.md"]+["figure."+x for x in c["plot"].get("formats",["png","pdf"])]),
                ("report",report,["report.md"])]
        refresh=False
        hashes={}
        for name,fn,files in stages:
            info.update(stage=name)
            put(state,info)
            receipt=dest/(name+".done.json")
            start=time.monotonic()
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
            if not ok or refresh:
                refresh=True
                fn()
                put(receipt,{f:sha(dest/f) for f in files})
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
