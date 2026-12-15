"""Package only explicitly allowed text inputs. Keep an ordinary plan for editing."""
from pathlib import Path
import hashlib
import json


def references(plan):
    for f in plan["figures"]:
        yield f["source"]
        if "candidate" in f:
            yield f["candidate"]
    yield from plan.get("assets",{}).values()
    yield from plan.get("inputs",{}).values()
    if plan.get("reference_rules"):
        yield plan["reference_rules"]


def check(plan,base):
    paths=set(references(plan))
    if "embedded" not in plan:
        missing=sorted(p for p in paths if not (base/p).is_file())
        if missing:
            raise ValueError("reuse dependencies missing: "+", ".join(missing))
        for refs,pins in (("assets","asset_sha256"),("inputs","source_sha256")):
            for key,p in plan.get(refs,{}).items():
                if key in plan.get(pins,{}) and hashlib.sha256((base/p).read_bytes()).hexdigest()!=plan[pins][key]:
                    raise ValueError("reuse dependency changed: "+p)
        return "linked"
    files=plan["embedded"]
    if not files or set(files)!=paths or plan.get("model_review"):
        raise ValueError("incomplete embedded input list")
    if len({p.casefold() for p in paths})!=len(paths):
        raise ValueError("ambiguous embedded names")
    for p,item in files.items():
        if (not p.startswith("inputs/") or ":" in p or "\\" in p
            or any(part in ("",".","..") or part.endswith((" ",".")) for part in p.split("/"))
            or Path(p).suffix.lower() not in (".svg",".json",".csv")):
            raise ValueError("invalid embedded name "+p)
        if hashlib.sha256(item["text"].encode("utf8")).hexdigest()!=item["sha256"]:
            raise ValueError("embedded input changed: "+p)
    for refs,pins in (("assets","asset_sha256"),("inputs","source_sha256")):
        for key,p in plan.get(refs,{}).items():
            if files[p]["sha256"]!=plan[pins][key]:
                raise ValueError("wrong embedded binding "+p)
    return "portable"


def embed(plan,base,tables,out):
    files={}
    def keep(p,subdir):
        name="inputs/"+subdir
        if p.suffix.lower() not in (".svg",".json",".csv"):
            raise ValueError("use SVG, CSV or JSON inputs for portable reuse")
        raw=p.read_bytes()
        item={"text":raw.decode("utf8"),"sha256":hashlib.sha256(raw).hexdigest()}
        if files.setdefault(name,item)!=item:
            raise ValueError("conflicting input "+name)
        return name
    plan["inputs"]={k:keep(p,"tables/"+p.name) for k,p in tables.items()}
    for i,f in enumerate(plan["figures"]):
        for k in ("source","candidate"):
            if k in f:
                p=base/f[k]
                f[k]=keep(p,f"{k}/{i}/{p.name}")
    for key,value in plan.get("assets",{}).items():
        p=(base/value).resolve()
        if "assets_map" in tables:
            # Preserve relative paths used by the original, unmodified map.
            folder=tables["assets_map"].resolve().parent
            if not p.is_relative_to(folder):
                raise ValueError("portable mapped assets must be under the map directory")
            sub="tables/"+p.relative_to(folder).as_posix()
        else:
            sub="assets/"+hashlib.sha256(str(key).encode()).hexdigest()[:16]+"/"+p.name
        plan["assets"][key]=keep(p,sub)
    if plan.get("reference_rules"):
        p=(out if plan.get("lock_retained") else base)/plan["reference_rules"]
        plan["reference_rules"]=keep(p,"approved/rules.json")
    plan["embedded"]=files
    check(plan,base)


def unpack(plan,dest):
    if check(plan,dest)!="portable":
        raise ValueError("expected a portable plan")
    if dest.exists() and any(dest.iterdir()):
        raise ValueError("unpack into an empty directory")
    for p,item in plan["embedded"].items():
        file=dest/p
        if not file.resolve().is_relative_to(dest.resolve()):
            raise ValueError("invalid input path")
        file.parent.mkdir(parents=True,exist_ok=True)
        with file.open("xb") as f:
            f.write(item["text"].encode("utf8"))
    return {k:v for k,v in plan.items() if k!="embedded"}


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="Extract approved portable inputs and editable plan into a new folder")
    parser.add_argument("config",type=Path)
    parser.add_argument("dest",type=Path)
    a=parser.parse_args()
    plan=unpack(json.loads(a.config.read_text("utf8")),a.dest)
    (a.dest/"plan.json").write_text(json.dumps(plan,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
