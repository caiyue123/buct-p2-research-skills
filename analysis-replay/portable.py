"""Explicit flat-source mode: export as solve.py next to plan.json, evidence-map.json and code/."""
from pathlib import Path
import sys,json,hashlib


def main(src,out,work):
    home=Path(__file__).resolve().parent
    def load(name):return json.loads((home/name).read_text("utf-8-sig"))
    config=load("plan.json")
    spec=load("evidence-map.json")
    run_info=load("run.json")
    def filehash(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    if filehash(home/"plan.json")!=run_info["inputs"]["plan"] or filehash(home/"run.json")!=spec["run_hash"]:
        raise ValueError("source analysis receipt or replay plan changed")
    for name,digest in run_info["inputs"]["code"].items():
        if Path(name).name!=name or filehash(home/"code"/name)!=digest:raise ValueError("check replay module "+name)
    sys.path.insert(0,str(home/"code"))
    import run
    sources=[config]+([config["mirror"]] if "mirror" in config else [])
    for item in sources:
        name=item["input"].replace("\\","/").split("/")[-1]
        if not name or not (src/name).is_file():raise ValueError("expected original filename under INPUT: "+name)
        item["input"]=str((src/name).resolve())
    work.mkdir(parents=True,exist_ok=True)
    run.put(work/"request.json",config)
    run.put(work/"binding.json",spec["binding"])
    run.run(work/"request.json",work)
    run.export(work,out,case=src/"case.json",bind=work/"binding.json",driver=home/"solve.py")


if __name__=="__main__":
    if len(sys.argv)!=4:raise SystemExit("python -B solve.py INPUT OUTPUT WORK")
    main(*(Path(arg).resolve() for arg in sys.argv[1:]))
