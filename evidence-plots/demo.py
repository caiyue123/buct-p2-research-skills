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
            w.writerow(["id","arm","load","prior","gap","flag"])
            others=[(1,0.8,"yes"),(3,0.9,"no"),(4,1.1,"yes"),(3,0.7,"no"),(6,1.3,"NA"),(4,1.6,"yes")]
            w.writerows((f"{n:02d}","A" if n<=3 else "B",v,*others[n-1])for n,v in enumerate(values,1))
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
def boundary_example(dst):
    """Small optional print-proof exercise. Every data row is synthetic."""
    try:import pymupdf as pdf
    except ImportError:import fitz as pdf
    need(not dst.exists(),"Choose a new example folder")
    src=dst/"input";out=dst/"output"
    src.mkdir(parents=True)
    def save_rows(file,heads,rows):
        with (src/file).open('w',encoding='utf8',newline='') as f:
            w=csv.writer(f)
            w.writerow(heads)
            w.writerows(rows)
    x=list(range(1,13))
    y=[v+(.12 if v==6 else 0)for v in x]
    save_rows("series.csv",["time","distance"],zip(x,y))
    save_rows("events.csv",["id","arm","state"],
              ((g+str(i),g,int(i<n-1)) for g,n in (("A",2501),("B",23)) for i in range(n)))
    save_rows("ranges.csv",["arm","lower","estimate","upper"],[("A",1.003,1.21,1.44),("B",.998,1.18,1.41)])
    base=dict(source="Generated illustration",width_mm=183,limit="Simulated data only.")
    cfg=dict(figures=dict(
        assoc=dict(base,input="series.csv",key="time",kind="relation",x="time",x_unit="s",xlabel="Time",
                   y="distance",ylabel="Distance",unit="m",design="One measurement per instant."),
        fraction=dict(base,input="events.csv",key="id",kind="rate",group="arm",group_label="Arm",success="1",failure="0",
                      y="state",ylabel="Pass",compare_counts=True,design="One observation per row."),
        bounds=dict(base,input="ranges.csv",key="arm",kind="forest",group="arm",group_label="Arm",
                    low="lower",high="upper",y="estimate",unit="",ylabel="Ratio",reference=1,
                    interval="Given bounds",design="One supplied estimate per row.")))
    write(src/"case.json",{"case_id":"simulated-rounding"})
    write(dst/"job.json",cfg)
    need(run(dst/"job.json",src,out)==0,"Example needs review")
    checks=verify(out,src)
    need(checks["result_check"]["bound"] and not checks["review"],"Inspect the example PDF")
    must_read={"assoc":[format(statistics.correlation(x,y),".5f")],
               "fraction":[format(2500/2501,".2%")],"bounds":["1.003","0.998"]}
    for name,values in must_read.items():
        with pdf.open(out/name/"figure.pdf") as doc:
            printed=doc[0].get_text()
        caption=(out/name/"caption.md").read_text(encoding='utf8')
        need(all(s in printed and s in caption for s in values),"Boundary value missing in "+name)
    write(dst/"example-checks.json",dict(purpose="Simulated boundary checks only",pdf_and_caption=must_read))
    print(dst/"example-checks.json")

if __name__=="__main__":
    if len(sys.argv)==2:try_example(Path(sys.argv[1]).resolve())
    elif len(sys.argv)==3 and sys.argv[2]=="--boundaries":boundary_example(Path(sys.argv[1]).resolve())
    else:raise SystemExit("python -B demo.py NEW_EXAMPLE_FOLDER [--boundaries]")
