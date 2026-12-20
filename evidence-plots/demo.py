"""Optional six-row example for local users. Explicit destination only. Never uses a real job."""
from pathlib import Path
import os,sys,shutil,subprocess,statistics,csv,tempfile
sys.dont_write_bytecode=True
os.environ.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
from records import need,read,write,digest
from make import run
from proof import verify

def try_example(dst):
    need(not dst.exists(),"Choose a new example folder")
    dst.mkdir(parents=True)
    fields={"input":"data.csv","key":"id","kind":"dist","group":"arm","group_label":"Arm",
            "y":"load","ylabel":"Failure load","unit":"N","width_mm":89,"modes":True,
            "columns":["group","n","median"],"source":"Six-row illustration",
            "design":"One row per specimen.","limit":"Illustrative values only."}
    recipe={"figures":{"load":fields},"result":{"figures":"@_.figures","evidence":"@_.evidence",
        "sources":"@_.sources","code":"@_.code","audit":"@_.audit","limitations":"@_.limitations",
        "highest":"@load.leaders.median","arm_A":'@load.pick["A"].median',"caption":"@load.text"}}
    job=dst/'job.json'
    write(job,recipe)
    report={"purpose":"Six-row illustration. No formal or experimental results.","checks":[]}
    for i,(name,values)in enumerate([("initial",[2,2,5,3,5,6]),("tie",[5,5,5,3,5,6]),("changed",[7,7,5,3,5,6])]):
        folder=dst/name
        src=folder/'input'
        src.mkdir(parents=True)
        out=folder/'output'
        with (src/'data.csv').open('w',encoding='utf8',newline='')as f:
            w=csv.writer(f)
            w.writerow(["id","arm","load"])
            w.writerows((f"{n:02d}","A" if n<=3 else "B",v)for n,v in enumerate(values,1))
        write(src/'case.json',{"case_id":"example-"+name,"output_contract":{"highest":"array","arm_A":"number","caption":"string"}})
        if not i:need(run(job,src,out)==0,"Initial plot needs review")
        else:
            subprocess.run([sys.executable,'-B',dst/'initial/output/rerun.py',src,out],cwd=folder,check=True)
        r=read(out/'result.json')
        median=[statistics.median(values[:3]),statistics.median(values[3:])]
        top=[g for g,v in zip('AB',median)if v==max(median)]
        need(r["highest"]==top and r["arm_A"]==median[0],"Median or tie changed")
        with (out/'load/marks.csv').open(encoding="utf8",newline="")as f:
            marks=[r for r in csv.DictReader(f) if r['role']=='observations']
        obs={int(m['source_rows']):float(m['x'])for m in marks}
        need(len(marks)==len(values) and obs==dict(enumerate(values,1)),"Incorrect measurement position")
        checks=verify(out,src)
        need(checks["result_check"]["bound"]and r['case_id']=="example-"+name,"Result replay failed")
        report["checks"].append(dict(case=name,medians=median,highest=top,points=len(marks),review=checks["review"],
                                     pdf=name+"/output/load/figure.pdf",inspect=name+"/output/load/inspect.html"))
    # Replace one field and refresh its digest only in a temporary copy. Test the semantic check.
    with tempfile.TemporaryDirectory()as tmp:
        test=Path(tmp)/'copy'
        shutil.copytree(out,test)
        z=read(test/'result.json')
        z['highest']=read(dst/'initial/output/result.json')['highest']
        write(test/'result.json',z)
        ev=read(test/'evidence.json')
        ev['hashes']['result.json']=digest(test/'result.json')
        write(test/'evidence.json',ev)
        try:verify(test,src)
        except ValueError as e:
            need('Bound result value changed at result.highest' in str(e),str(e))
            report["old_group_rejected"]=str(e)
        else:raise ValueError("Stale field not identified")
    write(dst/'example-checks.json',report)
    print(dst/'example-checks.json')
    print(dst/'initial/output/load/inspect.html')
if __name__=="__main__":
    if len(sys.argv)!=2:raise SystemExit("python -B demo.py NEW_EXAMPLE_FOLDER")
    try_example(Path(sys.argv[1]).resolve())
