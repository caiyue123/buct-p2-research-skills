"""Content-addressed, restartable analysis with a last-step publication receipt."""
from pathlib import Path
import argparse
import hashlib
import time
import platform
import shutil
import re
import tempfile
import sqlite3
import PIL
import scipy
import numpy
import matplotlib
from cohort import get,put,sha,cohort,save_cohort
from estimate import analyse
from draw import draw
from report import build_report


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
                    scipy=scipy.__version__,numpy=numpy.__version__,matplotlib=matplotlib.__version__,
                    sqlite=sqlite3.sqlite_version,pillow=PIL.__version__)
        mirror=None
        if "mirror" in c:
            mirror=plan.parent/c["mirror"]["input"]
            if Path(str(mirror)+"-wal").exists():raise ValueError("use an immutable mirror snapshot")
            inputs["mirror"]=sha(mirror)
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
        statistical={"method","alpha","independence_basis","equal_variance_basis","pool_basis","pairwise","seed","influence","zero_atol"}
        general={k:v for k,v in c.items() if k not in statistical and k!="plot"}
        def signature(obj):
            return hashlib.sha256(json.dumps(obj,sort_keys=True,allow_nan=False).encode()).hexdigest()
        root=signature([common,general])
        dependencies=dict(cohort=root,estimate=signature([root,{k:c[k] for k in statistical if k in c}]),
                          plot=signature([root,c.get("plot")]),report=key)
        info["dependencies"]=dependencies
        prior=previous.get("version","")
        donor=(work/prior if previous.get("status") in ("complete","failed","paused") and re.fullmatch(r"[a-f0-9]{24}",prior)
                 and prior!=key else None)
        def clean():
            d=cohort(c,plan.parent)
            save_cohort(d,c,dest)
            shutil.copyfile(plan,dest/"plan.json")
            if d["log"]["sha256"]!=inputs["source"] or (mirror and d["log"]["mirror"]["source"]["sha256"]!=inputs["mirror"]):
                raise ValueError("source changed")
        def stats():
            d=get(dest/"cohort.json")
            r=analyse(c,d)
            if type(c.get("influence",False)) is not bool:
                raise ValueError("influence requires a JSON boolean")
            if "zero_atol" in c and (not c.get("influence") or c["zero_atol"] is None):
                raise ValueError("zero_atol requires influence and a numeric threshold")
            if c.get("influence"):
                from contrasts import influence
                influence(c,d,r,dest)
            put(dest/"results.json",r)
        def plot():
            draw(c,get(dest/"cohort.json"),dest)
        def report():
            build_report(c,dest,key,inputs["source"])
        stages=[("cohort",clean,["cohort.json","plan.json","summary.csv","analysis.csv","records.csv"]),
                ("estimate",stats,["results.json"]+(["sensitivity.csv"] if c.get("influence") else [])),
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
                    if name=="cohort":shutil.copyfile(plan,dest/"plan.json")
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
            if name=="cohort" and (get(dest/"plan.json")!=c or sha(dest/"plan.json")!=inputs["plan"]):
                raise ValueError("plan no longer describes the current cohort")
            hashes.update(get(receipt))
            info["artifacts"]=hashes.copy()
            info["steps"].append(dict(stage=name,reused=not refresh,reason=reason,invalid=invalid,
                                      seconds=round(time.monotonic()-start,5)))
            if stop==name:
                info.update(status="paused")
                publish()
                return info
        if (mirror and sha(mirror)!=inputs["mirror"]) or sha(source)!=inputs["source"] or sha(plan)!=inputs["plan"] or any(sha(dest/f)!=v for f,v in hashes.items()):
            raise ValueError("input or output changed during run")
        info.update(status="complete",artifacts=hashes)
        publish()
        return info
    except Exception as exc:
        info.update(status="failed",error=f"{type(exc).__name__}: {exc}")
        info["recovery"]={
            "input":"Check plan path, JSON and immutable source.",
            "cohort":"Check field names, units, exclusions and key coverage before changing SQL.",
            "estimate":"Check replication, pair IDs, order, variance and independence. Keep the planned question.",
            "plot":"Check kind, dimensions, labels and fonts. Retry in the same work folder.",
            "report":"Check the inputs and receipts. Do not publish inconsistent results."
        }[info["stage"]]
        publish()
        put(work/("failure-"+str(time.time_ns())+".json"),info)
        raise


def export(work,target,*,case=None,bind=None,driver=None):
    """Publish a new self-contained set of artifacts and code. Never replace an older delivery."""
    if (case is None)!=(bind is None) or (driver is not None and not bind):
        raise ValueError("use --case and --bind together; optional --driver requires both")
    info=get(work/"current.json")
    if (info.get("status")!="complete" or info.get("owner")!="analysis-replay" or
            not re.fullmatch(r"[a-f0-9]{24}",info.get("version",""))):
        raise ValueError("export requires the current completed run")
    root=work/info["version"]
    if target.exists():
        raise FileExistsError("choose a new delivery directory")
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        temp=Path(scratch)/"ready"
        (temp/"code").mkdir(parents=True)
        for src,dst,entries in [(root,temp,info["artifacts"]),
                               (Path(__file__).parent,temp/"code",info["inputs"]["code"])]:
            for name,digest in entries.items():
                if Path(name).name!=name or not name or name in (".",".."):
                    raise ValueError("invalid manifest path")
                shutil.copyfile(src/name,dst/name)
                if sha(dst/name)!=digest:
                    raise ValueError("changed artifact or script: "+name)
        put(temp/"run.json",dict(info,bound_delivery=True) if bind is not None else info)
        if bind is not None:
            from bindings import publish
            publish(temp,Path(case),Path(bind),Path(driver) if driver else None)
        if get(work/"current.json")!=info:
            raise ValueError("run changed during export")
        temp.rename(target)
    return target


def deliver(plan,binding,src,dest,work):
    """Flat input folder + JSON-like plans. Include the portable replay driver."""
    import copy
    c=copy.deepcopy(plan)
    files=set()
    for item in ([c]+([c["mirror"]] if "mirror" in c else [])):
        filename=Path(item["input"])
        if filename.name in files or (src/filename).resolve()!=(src/filename.name).resolve():
            raise ValueError("portable inputs need distinct filenames directly under INPUT")
        files.add(filename.name)
        item["input"]=str((src/filename).resolve())
    work.mkdir(parents=True,exist_ok=True)
    put(work/"request.json",c)
    put(work/"binding.json",binding)
    run(work/"request.json",work)
    return export(work,dest,case=src/"case.json",bind=work/"binding.json",driver=Path(__file__).with_name("portable.py"))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("plan",type=Path)
    p.add_argument("work",type=Path)
    p.add_argument("--stop-after",choices=["cohort","estimate","plot"])
    p.add_argument("--export",type=Path,help="new folder for completed artifacts, run.json and code")
    p.add_argument("--case",type=Path)
    p.add_argument("--bind",type=Path)
    p.add_argument("--driver",type=Path)
    p.add_argument("--portable",action="store_true",help="include a replay driver for flat input folders")
    args=p.parse_args()
    if args.portable:
        if args.driver:p.error("choose --portable or --driver")
        args.driver=Path(__file__).with_name("portable.py")
        cfg=get(args.plan)
        names=[Path(t["input"]).name for t in ([cfg]+([cfg["mirror"]] if "mirror" in cfg else []))]
        if len(set(names))!=len(names):p.error("portable inputs require distinct basenames")
        if not args.case or args.case.name!="case.json":p.error("portable replay requires INPUT/case.json")
    if (args.case or args.bind or args.driver) and not (args.case and args.bind and args.export):
        p.error("contract export needs --case --bind --export")
    if args.export and args.stop_after:p.error("export requires a full run")
    result=run(args.plan,args.work,args.stop_after)
    print(result["status"],args.work/result["version"])
    if args.export:print("exported",export(args.work,args.export,case=args.case,bind=args.bind,driver=args.driver))
