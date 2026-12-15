"""One manifest, independent figures, checkpoint after each. No model/network calls."""
import argparse
import json
import re
import shutil
import sys
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from collections import Counter
from verify_result import load, check
from cohort import sha, put, source, table

ORDINARY = {"distribution", "interval", "scatter", "trend", "auto"}
STUDIES = {"paired": "subject stage levels", "scheduled": "x schedule",
           "fractions": "column columns"}
INPUT = "input basis key encoding delimiter sql params population"
DATA = set((INPUT+" group order x y pair duplicates missing bounds x_unit unit design").split())
STYLE = "title axis width_mm dpi"


def require(test, message):
    if not test:
        raise ValueError(message)


def only(d, names):
    extra = set(d)-set(names.split())
    require(not extra, "unknown option(s) "+str(sorted(extra)))


def pick(d, names):
    return {k:d[k] for k in names.split() if k in d}


def vector(x, name):
    require(isinstance(x, list) and x and all(isinstance(v,str) and v.strip() for v in x)
            and len(set(x))==len(x), name+" must be a list of distinct nonempty strings")
    return x


def read_table(p, base):
    p=dict(p)
    p.setdefault("basis",Path(p["input"]).name)
    if isinstance(p.get("key"),str):
        p["key"]=[p["key"]]
    require("sql" in p or not ({"params","population"} & p.keys()), "query options need sql")
    rows, meta = source(p,base)
    keys = vector(p["key"], "key") if "key" in p else []
    seen = set()
    for r in rows:
        if keys:
            k = tuple(str(r[f]).strip() if r[f] is not None else "" for f in keys)
            require(all(k) and k not in seen, "duplicate or empty key "+str(k))
            seen.add(k)
    return rows, meta


def matches(v, codes):
    if v is None or not str(v).strip():
        return True
    for x in codes:
        if str(v).strip()==str(x).strip():
            return True
        try:
            if Decimal(str(v))==Decimal(str(x)):
                return True
        except InvalidOperation:
            pass
    return False


def study_plot(p, base, dst):
    import study
    kind = p["kind"]
    only(p, INPUT+" "+STYLE+" kind group order y keep codes note height_mm "+STUDIES[kind]
         +(" unit x_unit" if kind=="scheduled" else ""))
    rows,meta = read_table(p,base)
    group,y = p["group"],p["y"]
    keep,codes = p.get("keep",{}),p.get("codes",[])
    require(isinstance(keep,dict) and all(isinstance(x,str) for x in keep.values()),
            'keep uses exact strings, e.g. {"qc":"ok"}')
    require(isinstance(codes,list), "codes must be a list of missing values for y")
    cols = [p[k] for k in ("group","subject","stage","column","x","y") if k in p]
    require(len(cols)==len(set(cols)), "use different columns for each variable")
    absent = (set(cols)|set(keep))-set(meta["fields"])
    require(not absent, "missing columns "+str(sorted(absent)))
    states = []
    def reason(row):
        failures = [k for k,v in keep.items() if str(row[k])!=v or row[k] is None]
        if failures:
            return "filter:"+",".join(failures)
        return "missing:"+y if matches(row[y],codes) else "usable"
    for r in rows:
        for k in cols:
            if k!=y:
                require(r[k] is not None and str(r[k]).strip(), "empty "+k)
                r[k]=str(r[k])
        states.append(reason(r))
    opts = dict(group=group, y=y, valid=lambda r:reason(r)=="usable")
    trace = None
    origin = p["basis"]
    plan = None
    levels_from = rows
    if kind=="scheduled":
        plan, pm = source({"input":p["schedule"],"basis":"planned slots"},base)
        for r in plan:
            require(r[group] is not None and str(r[group]).strip(),"empty scheduled group")
            r[group]=str(r[group])
        origin+=" and "+Path(p["schedule"]).name
        levels_from=plan
    groups = vector(p.get("order",list(dict.fromkeys(r[group] for r in levels_from))),"order")
    if kind=="paired":
        levels=vector(p["levels"],"levels")
        data,trace=study.paired(rows,groups,subject=p["subject"],stage=p["stage"],levels=levels,**opts)
        detail="Contrast: "+" minus ".join(reversed(levels))+"."
    elif kind=="scheduled":
        data=study.scheduled(plan,rows,groups,x=p["x"],**opts)
        detail="Absent = no row. Invalid = unusable row."
    else:
        data=study.fractions(rows,groups,vector(p["columns"],"columns"),column=p["column"],**opts)
        detail="Success is coded 1."
    # Keep a record-level link, including usable readings in incomplete pairs.
    flags = { (r["group"],r["subject"]):r["difference"] is not None for r in trace or [] }
    audit=[]
    for i,(r,state) in enumerate(zip(rows,states),1):
        if trace and state=="usable" and not flags[r[group],r[p["subject"]]]:
            state="unpaired"
        audit.append([i,state]+[r[f] for f in meta["fields"]])
    rules=[detail]+([f"Keep {k} = {v}." for k,v in keep.items()])
    if codes:
        rules.append("Missing "+y+": "+", ".join(map(str,codes))+".")
    rules.append(p.get("note",""))
    info=study.publish(kind,data,dst,source=origin,note=" ".join(rules).strip(),trace=trace,
                       **pick(p,STYLE+" height_mm x_unit unit"))
    require(not set(meta["fields"]) & {"_record","_use"}, "alias reserved _record or _use column")
    table(dst/"sources.csv",["_record","_use"]+meta["fields"],audit)
    if plan is not None:
        table(dst/"schedule.csv",pm["fields"],[[r[k] for k in pm["fields"]] for r in plan])
    return info, dict(Counter(a[1] for a in audit))


def means(p,base,dst):
    """Independent groups on a labelled scale, with the same selection rules as draw."""
    from draw import display_axis
    from checks import caption_facts
    from cohort import cohort, save_cohort
    import study
    only(p,INPUT+" kind design y unit ylabel group group_label order missing bounds duplicates "
            "width_mm height_mm dpi error title reason note")
    require(p.get("error","ci95")=="ci95","means uses 95% t intervals only")
    require("sql" in p or not ({"params","population"} & p.keys()),"query options need sql")
    c={k:v for k,v in p.items() if k in DATA}
    c["plot"]=dict(kind="means",error="ci95")
    d=cohort(c,base)
    data=[]
    for row in d["summary"]:
        n,m=row["n"],row["mean"]
        half=study.halfwidth(row["sd"],n)
        data.append(dict(group=row["group"],n=n,mean=m,
                         low=None if half is None else m-half,high=None if half is None else m+half))
    note=" ".join([caption_facts(c,d,"interval"),p.get("reason",""),p.get("note","")])
    axis=display_axis(p.get("ylabel",p["y"]),p["unit"])
    info=study.publish("means",data,dst,source=p["basis"],note=note,axis=axis,
                       group_label=p.get("group_label",""),**pick(p,"title width_mm height_mm dpi"))
    save_cohort(d,p,dst)
    log=d["log"]
    flags={r["record"]:r["reasons"] for r in log["excluded"]}
    table(dst/"sources.csv",["record","key","reasons"],[
        [i,json.dumps([r[k] for k in c.get("key",[])],ensure_ascii=False),", ".join(flags.get(i,[]))]
        for i,r in enumerate(log["source_rows"],1)])
    return info,dict(n=log["n_used"],groups={r["group"]:r["n"] for r in data})


def produce(p,base,dst):
    kind=p["kind"]
    p=dict(p)
    p.setdefault("basis",Path(p["input"]).name)
    if isinstance(p.get("key"),str):
        p["key"]=[p["key"]]
    require(p["basis"] and p["title"],"specify title and source")
    if kind in ORDINARY:
        import draw
        c={k:v for k,v in p.items() if k in DATA}
        plot={k:v for k,v in p.items() if k not in DATA}
        plot.setdefault("formats",["pdf","png","svg"])
        require(kind!="interval" or "error" in plot,"specify error: sd, se or ci95")
        require("sql" in c or not ({"params","population"} & c.keys()),"query options need sql")
        counts=draw.render_plan(dict(c,plot=plot),base,dst)
        return load(dst/"plot.json"),counts
    if kind in STUDIES:
        return study_plot(p,base,dst)
    if kind=="means":
        return means(p,base,dst)
    require(kind=="range","unknown kind "+str(kind))
    import rangeplot
    params=STYLE+" reference ref_name context digits zero"
    only(p,INPUT+" kind "+params)
    rows,meta=read_table(p,base)
    require(set(meta["fields"])>= {"label","kind"}, "range needs label and kind")
    selected=[{k:v for k,v in r.items() if k in ("kind","label","method","estimate","low","high")
               and v is not None and str(v).strip()} for r in rows]
    info=rangeplot.publish(selected,dst,source=p["basis"],**pick(p,params))
    return info,dict(rows=len(rows))


def hashes(folder):
    return {f.name:sha(f) for f in sorted(folder.iterdir()) if f.is_file()}


def build(name,p,base,root,previous):
    dst=root/name
    inputs={p[k]:sha(base/p[k]) for k in ("input","schedule") if k in p}
    old=previous.get("figures",{}).get(name,{})
    def unchanged():
        require(all(sha(base/k)==v for k,v in inputs.items()),"source changed during rendering")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage=Path(tmp)/"bundle"
        if (old and json.dumps(old["config"],sort_keys=True)==json.dumps(p,sort_keys=True)
                and old["inputs"]==inputs and old.get("files")):
            old_dir=previous["path"]/name
            if old_dir.is_dir() and hashes(old_dir)==old["files"]:
                stage.mkdir()
                for f in old["files"]:
                    shutil.copyfile(old_dir/f,stage/f)
                require(hashes(stage)==old["files"],"changed during copy")
                unchanged()
                stage.rename(dst)
                return dict(old,reused=True)
        info,counts=produce(p,base,stage)
        unchanged()
        item=dict(config=p,inputs=inputs,counts=counts,reused=False,files=hashes(stage),
                  pdf_check=info.get("pdf_readability"),embedded=info.get("embedded"))
        stage.rename(dst)
        return item


def fill(x,items,root):
    if isinstance(x,dict):
        return {k:fill(v,items,root) for k,v in x.items()}
    if isinstance(x,list):
        return [fill(v,items,root) for v in x]
    if not isinstance(x,str) or not x.startswith("@"):
        return x
    name,_,field=x[1:].partition(".")
    require(name in items,"unknown figure "+name)
    if field=="caption":
        return (root/name/"caption.md").read_text("utf8").strip()
    if field=="counts":
        return items[name]["counts"]
    file="figure."+field if field in ("pdf","png","svg") else field
    require(file in items[name]["files"],"missing artifact "+x)
    return name+"/"+file


def run(path,out,reuse=None):
    path=path.resolve()
    cfg=load(path)
    only(cfg,"defaults figures case result")
    figs=cfg["figures"]
    require(isinstance(figs,dict) and figs and isinstance(cfg.get("defaults",{}),dict),
            "figures must be a nonempty object")
    require(all(re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}",k) for k in figs)
            and len(set(k.lower() for k in figs))==len(figs),"use distinct simple figure IDs")
    code={f.name:sha(f) for f in Path(__file__).resolve().parent.glob("*.py")}
    previous={}
    if reuse:
        old=load(reuse/"batch.json")
        if old.get("code")==code:
            previous=dict(old,path=reuse)
    out.mkdir(parents=True,exist_ok=False)
    items,errors={},{}
    report=dict(status="partial",code=code,manifest=sha(path),figures=items,errors=errors,
                pending=list(figs),python=sys.version.split()[0])
    put(out/"recipe.json",cfg)
    def save():
        put(out/"batch.json",report)
    save()
    for name,spec in figs.items():
        try:
            p={**cfg.get("defaults",{}),**spec}
            item=build(name,p,path.parent,out,previous)
            items[name]=item
            print(name,"reused" if item["reused"] else "rendered",item["counts"],
                  "pdf_checked" if item["pdf_check"] else "PDF not checked",flush=True)
        except Exception as e:
            errors[name]=f"{type(e).__name__}: {e}"
            print(name,errors[name],file=sys.stderr,flush=True)
        report["pending"].remove(name)
        save()
    if not errors and ("case" in cfg or "result" in cfg):
        try:
            require("case" in cfg and isinstance(cfg.get("result"),dict),"supply case and result together")
            case=path.parent/cfg["case"]
            result=fill(cfg["result"],items,out)
            result.setdefault("case_id",load(case)["case_id"])
            put(out/"result.json",result)
            report["contract"]=check(case,out)
        except Exception as e:
            if (out/"result.json").exists():
                (out/"result.json").rename(out/"result.draft.json")
            errors["$contract"]=str(e)
            print("contract",e,file=sys.stderr)
    if not errors:
        report["status"]="rendered"
    save()
    return not errors


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path)
    parser.add_argument("out",type=Path,help="new directory")
    parser.add_argument("--reuse",type=Path,help="your own trusted prior batch directory")
    args=parser.parse_args()
    try:
        sys.exit(0 if run(args.manifest,args.out,args.reuse) else 1)
    except Exception as e:
        parser.error(str(e))

