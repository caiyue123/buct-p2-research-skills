"""Small CLI for real work orders. The agent reads the paper and reviews every actual render."""
import argparse,copy,json,shutil,subprocess,sys,re
from decimal import Decimal
from pathlib import Path
from deck import load,save,sha,make,ensure,inventory
from brief import prepare
from compose import expand
from proof import render
from finish import publish
from verify_result import check

HERE=Path(__file__).resolve().parent

def begin(root,dest):
    task=root/"artifacts/slide-workorder.json"
    start=root/"artifacts/starting-deck.pptx"
    paper=sorted(root.rglob("*.pdf"))
    material=root/"material.json"
    plan=prepare(root/"case.json",task,root/"artifacts/target-template.pptx",dest,
                 start if start.exists() else None,material if material.exists() else None,paper)
    inv=load(dest/"inventory.json")
    info=dict(order=inv["workorder"],contract=inv["contract"],size=inv["size"],
              paper={k:v["file"] for k,v in plan["bound_inputs"].items() if k.startswith("paper")})
    if start.exists():
        info["pages"]=[dict(page=p["page"],notes=p["notes"],objects=[
            {k:x[k] for k in ("id","slot","text","table","chart","axis_label","type") if k in x}
            for x in p["shapes"]]) for p in inv["pages"]]
    else:
        info["layouts"]=[{k:x[k] for k in ("master","layout","name","title_slots","body_slots","kinds","caution")}
                         for x in inv["layouts"]]
    save(dest/"brief.json",info)
    print(json.dumps(info,ensure_ascii=False)[:4800])
    print("Read the task and actual files. Fill",dest/"plan.json","using inventory.json and paperN-pages.json.")

def substitute(data,values):
    if isinstance(data,list):return [substitute(x,values) for x in data]
    if isinstance(data,dict):return {k:substitute(v,values) for k,v in data.items()}
    if not isinstance(data,str):return data
    return re.sub(r"\{\{([a-zA-Z]\w*)\}\}",lambda m:values[m[1]],data)

def resolve(plan,path):
    """Expand optional compact references, keyed observations, and single-point edits before make."""
    records=plan.get("values",{})
    values={}
    for k,rec in records.items():
        ensure(re.fullmatch(r"[a-zA-Z]\w*",k),"value ID")
        if 'subtract' in rec:
            a,b=(records[n] for n in rec['subtract'])
            ensure(all(a[f]==b[f]==rec[f] for f in ('unit','metric','condition')),"mixed measurement context")
            val=Decimal(str(a['value']))-Decimal(str(b['value']))
            ensure(val.is_finite(),"nonfinite difference")
            values[k]=format(val,'f')
        else:
            ensure(Decimal(str(rec['value'])).is_finite(),"nonfinite measurement")
            values[k]=str(rec['value'])
    refs=plan.get("bound_inputs",{})
    old=inventory(path/plan["start"])["pages"] if plan["mode"]=="edit" else None
    for n,page in enumerate(plan["pages"]):
        for s in page["sources"]:
            if 'file' not in s:
                name=s.pop("doc","paper1")
                ensure(name.startswith("paper") and name in refs,"supply source file or known doc name")
                s["file"]=refs[name]["file"]
        for key in ("claim","notes","story","items","must_show"):
            if key in page:page[key]=substitute(page[key],values)
        for item in page.get("items",[])+([page["story"]["visual"]] if "visual" in page.get("story",{}) else []):
            if item.get("kind")=="chart":
                for _,vals in item["series"]:
                    vals[:]=[float(x) if isinstance(x,str) else x for x in vals]
        for row in page.get("measures",[])+page.get("differences",[]):
            if 'ref' not in row:continue
            k=row.pop('ref')
            for field in ("metric","unit","condition","group","aliases","anchor"):
                if field in records[k]:
                    ensure(field not in row or row[field]==records[k][field],"conflicting ref "+field)
                    row[field]=records[k][field]
            ensure("value" not in row or str(row["value"])==values[k],"conflicting measurement value")
            row['value']=values[k]
        for op in page.get('edits',[]):
            if "new" in op:op["new"]=substitute(op["new"],values)
            if "point" not in op:continue
            j,k=op.pop("point")
            ensure(type(j)==type(k)==int and min(j,k)>=0 and old is not None,"zero-based chart point required")
            chart=next(s["chart"] for s in old[n]["shapes"] if s["id"]==op["id"])
            ensure(Decimal(str(chart["series"][j][1][k]))==Decimal(str(op.pop("old"))),"check old chart point")
            ensure(op.pop("category")==chart["categories"][k],"wrong chart category")
            ensure(op.pop("series_name")==chart["series"][j][0],"wrong chart series")
            op.update(before=chart,series=copy.deepcopy(chart["series"]),categories=chart["categories"])
            op["series"][j][1][k]=float(op.pop("new"))
    if plan["mode"]=="build":expand(plan,path)
    return plan

def draft(job,run,output):
    plan=resolve(load(job/"plan.json"),job)
    ensure(not run.exists(),"use a fresh run directory")
    # The compiled plan stays beside the original, preserving all relative source paths.
    file=job/(run.name+".resolved.json")
    ensure(not file.exists(),"use a fresh run name")
    save(file,plan)
    make(file,run)
    before=[]
    if plan["mode"]=="edit":
        folder=run/"before"
        folder.mkdir()
        shutil.copyfile(job/plan["start"],folder/"presentation.pptx")
        render(folder)
        before=["--before",folder/"presentation.pdf"]
    subprocess.run([sys.executable,"-B",HERE/"proof.py",file,run,"--export",*before],check=True)
    case=Path(plan["bound_inputs"]["case"]["file"])
    dest=output
    if output.exists() and any(output.iterdir()):
        dest=run/"candidate"
        print("Existing output preserved. Inspect new candidate at",dest,"before replacing any prior version.")
    publish(case,run,dest,plan=file)
    data=load(run/"result-draft.json")
    review=dict(draft_sha256=sha(run/"result-draft.json"),pages=[
        dict(slide=i,visual="",source_check="",preservation="") for i in range(1,plan['count']+1)])
    save(run/"review.json",review)
    save(run/"paths.json",dict(plan=str(file.resolve()),output=str(dest.resolve())))
    subprocess.run(["pdftoppm","-scale-to","1100","-png",str(run/"presentation.pdf"),str(run/"page")],check=True)
    print("Partial saved at",dest,". Check every page against the paper and renders. Exceptions:",data["exceptions"])
    print("Inspect",run/"review-queue.json","and fill",run/"review.json")

def complete(run):
    refs=load(run/"paths.json")
    file=Path(refs["plan"])
    output=Path(refs["output"])
    case=Path(load(file)["bound_inputs"]["case"]["file"])
    publish(case,run,output,run/"review.json",file)
    check(case,output,file)
    print("Reviewed and reread",output.resolve())

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["init","draft","finish"])
    parser.add_argument("--input",type=Path,default=Path("/input"))
    parser.add_argument("--output",type=Path,default=Path("/app/output"))
    parser.add_argument("--job",type=Path,default=Path("job"))
    parser.add_argument("--run",type=Path,default=Path("run"))
    args=parser.parse_args()
    if args.action=="init":begin(args.input,args.job)
    elif args.action=="draft":draft(args.job,args.run,args.output)
    else:complete(args.run)
