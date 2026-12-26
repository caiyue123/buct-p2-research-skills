"""Small CLI for real work orders. The agent reads the paper and reviews every actual render."""
import argparse,hashlib,json,shutil,subprocess,sys,re
from pathlib import Path
from deck import load,save,sha,make,ensure,inventory
from brief import prepare
from compose import expand
import revision
from finish import publish
from verify_result import check

HERE=Path(__file__).resolve().parent

def begin(root,dest,documents=()):
    task=root/"artifacts/slide-workorder.json"
    start=root/"artifacts/starting-deck.pptx"
    paper=sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.casefold()==".pdf")
    if documents:
        paper=[(root/p).resolve() for p in documents]
        ensure(all(p.is_relative_to(root.resolve()) and p.is_file() for p in paper),"supply actual input documents")
    material=root/"material.json"
    plan=prepare(root/"case.json",task,root/"artifacts/target-template.pptx",dest,
                 start if start.exists() else None,material if material.exists() else None,paper)
    inv=load(dest/"inventory.json")
    info=dict(order=inv["workorder"],contract=inv["contract"],size=inv["size"],
              paper={k:v["file"] for k,v in plan["bound_inputs"].items() if k.startswith("paper")})
    from workorder import schedule
    brief_text=root/"task.md"
    timing=schedule(inv["workorder"],plan["count"],plan["seconds"],
                    brief_text.read_text("utf-8-sig") if brief_text.is_file() else "")
    info["timing"]=timing
    for p,secs in zip(plan["pages"],timing["seconds"]):p["seconds"]=secs
    save(dest/"plan.json",plan)
    if start.exists():
        info["pages"]=[dict(page=p["page"],notes=p["notes"],objects=[
            {k:x[k] for k in ("id","slot","text","table","chart","axis_label","interval_hint","type") if k in x}
            for x in p["shapes"]]) for p in inv["pages"]]
    if not start.exists() or plan["mode"]=="transfer":
        info["layouts"]=[{k:x[k] for k in ("master","layout","name","title_slots","body_slots","kinds","caution")}
                         for x in inv["layouts"]]
    save(dest/"brief.json",info)
    print(json.dumps(info,ensure_ascii=False)[:4800])
    print("Read the task and actual files. Fill",dest/"plan.json","using inventory.json and paperN-pages.json.")

def substitute(data,values):
    if isinstance(data,list):return [substitute(x,values) for x in data]
    if isinstance(data,dict):return {k:substitute(v,values) for k,v in data.items()}
    if not isinstance(data,str):return data
    def replace(m):
        ensure(m[1] in values,"unknown observation or missing component "+m[1])
        return values[m[1]]
    return re.sub(r"\{\{([a-zA-Z]\w*(?:\.[\w.]+)?)\}\}",replace,data)

def resolve(plan,path):
    """Expand optional compact references, keyed observations, and single-point edits before make."""
    from observations import validate,expand_page,number,series
    series(plan)
    records=plan.get("values",{})
    validate(records)
    values={}
    for k,rec in records.items():
        ensure(re.fullmatch(r"[a-zA-Z]\w*",k),"value ID")
        if 'subtract' in rec:
            a,b=(records[n] for n in rec['subtract'])
            ensure(all(a[f]==b[f]==rec[f] for f in ('unit','metric','condition')),"mixed measurement context")
            val=number(a['value'])-number(b['value'])
            ensure(val.is_finite(),"nonfinite difference")
            values[k]=format(val,'f')
        else:
            v=number(rec['value'])
            values[k]=str(v)
            rec["value"]=values[k]
            if "uncertainty" in rec:
                pm=number(rec['uncertainty']['pm'])
                values[k+'.pm']=format(pm,'f')
                values[k+'.pair']=format(v,'f')+" ± "+values[k+'.pm']
            if "denominator" in rec:
                values[k+'.n']=str(rec['denominator'])
                values[k+'.count']=format(rec['denominator'],',')
    refs=plan.get("bound_inputs",{})
    old=inventory(path/plan["start"])["pages"] if plan["mode"]=="edit" else None
    from readings import attach
    for n,page in enumerate(plan["pages"]):
        expand_page(plan,page,path)
        for op in page.get("edits",[]):
            if "reading" not in op:continue
            ref=op["reading"]
            record=records[ref]
            ensure("point" in op and "new" not in op and "old_pm" in op and record.get('uncertainty'),
                   "reading edits need the point, original mean and old_pm, plus an original ± measurement")
            ensure(record["group"]==op["category"].split("\n")[0] and record["metric"]==op["series_name"],
                   "wrong group or metric for reading")
            u=record["uncertainty"]
            op.update(new=record['value'],band=dict(old=str(number(op['old_pm'])),new=str(number(u['pm'])),
                     kind=u["kind"],unit=record["unit"],reading=ref))
            page.setdefault("use_values",[]).append(ref)
        attach(plan,page)
        if isinstance(page.get('notes'),str) and '.zh_' in page['notes']:
            from spoken_readings import expand_notes
            page['notes']=expand_notes(page['notes'],records,values)
        for s in page["sources"]:
            if 'file' not in s:
                name=s.pop("doc","paper1")
                ensure(name.startswith("paper") and name in refs,"supply source file or known doc name")
                s["file"]=refs[name]["file"]
        for key in ("claim","notes","story","talk","items","must_show","reason","limitations"):
            if key in page:page[key]=substitute(page[key],values)
        story=page.get("story",{})
        for item in page.get("items",[])+[story.get("visual",{}),page.get("talk",{}).get("visual",{})]+story.get("panels",[]):
            if not isinstance(item,dict): continue
            if item.get("kind")=="chart":
                for _,vals in item["series"]:
                    vals[:]=[float(number(x)) if isinstance(x,str) else x for x in vals]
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
        if old is not None:
            page["edits"]=revision.combine_edits(page.get("edits",[]),old[n]["shapes"])
    if plan["mode"]=="build":expand(plan,path)
    return plan

def compare_time(job,plan):
    if not (job/"brief.json").is_file():return
    timing=load(job/"brief.json").get("timing",{})
    assigned=[p["seconds"] for p in plan["pages"]]
    if timing.get("source")=="slide_seconds":
        ensure(assigned==timing["seconds"],"per-slide seconds differ from work order")
    elif timing.get("source")=="prose_hint" and timing["seconds"]!=assigned:
        print("Check duration list in task text",timing["seconds"],"against planned",assigned)
    if timing.get("check_prose"):
        print("Check conflicting duration lists in the instructions",timing["check_prose"])

def review_pace(job,*,elapsed=None,cpm=210,wpm=135,pause=None,main_only=False):
    """Optional read-only pass over a filled plan, before building or exporting."""
    from deck import speaking_time
    plan=resolve(load(job/"plan.json"),job)
    compare_time(job,plan)
    previous=inventory(job/plan["start"])["pages"] if plan["mode"]!="build" else None
    if previous is not None:ensure(len(previous)==len(plan["pages"]),"confirm page count before estimating")
    results=[]
    for n,page in enumerate(plan["pages"],1):
        kept=previous is not None and "notes" not in page
        text=previous[n-1]["notes"] if kept else page.get("notes","")
        row=speaking_time(n,page["seconds"],text,kept)
        results.append(row)
    total=sum(r['budget'] for r in results)
    ensure(total==plan["seconds"],"slide times do not sum to the assigned duration")
    from rehearse import explain
    pages=plan["pages"]
    if main_only:
        from notes_sections import for_rehearsal
        pages,previous=for_rehearsal(pages,previous)
    explain(pages,previous,elapsed,cpm,wpm,pause)
    return results

def draft(job,run,output):
    plan=resolve(load(job/"plan.json"),job)
    compare_time(job,plan)
    ensure(not run.exists(),"use a fresh run directory")
    plan["timing_schema"]=2
    plan['spoken_schema']=2
    plan['lookup_schema']=1
    # The compiled plan stays beside the original, preserving all relative source paths.
    file=job/(run.name+".resolved.json")
    ensure(not file.exists(),"use a fresh run name")
    save(file,plan)
    make(file,run)
    dest=output
    if output.exists() and any(output.iterdir()):
        dest=run/"candidate"
        print("Existing output preserved. Inspect new candidate at",dest,"before replacing any prior version.")
    export_run(file,run,dest)

def export_run(file,run,dest,retry=False):
    import retry_export
    plan=load(file)
    placed=[]
    try:
        from proof import prove
        before=retry_export.render_pair(file,run,placed)
        prove(file,run,before[-1] if before else None)
    except (OSError,subprocess.SubprocessError,ValueError,RuntimeError) as exc:
        # A second attempt must not reuse one half of a broken export pair.
        for path,digest in reversed(placed):
            if path.is_file() and not path.is_symlink() and sha(path)==digest:path.unlink()
        if not retry:retry_export.save_partial(file,run,dest,exc)
        raise
    case=Path(plan["bound_inputs"]["case"]["file"])
    if retry:retry_export.restore(case,file,run,dest)
    else:publish(case,run,dest,plan=file)
    data=load(run/"result-draft.json")
    review=dict(draft_sha256=sha(run/"result-draft.json"),pages=[
        dict(slide=i,visual="",source_check="",preservation="") for i in range(1,plan['count']+1)])
    for plate in data["compliance_checks"]["figures"]:
        fig=plate['figure']
        if fig.get("labels_by")=="visual":
            rec=review["pages"][plate["slide"]-1]
            rec.setdefault("figure_checks",[]).append(dict(id=plate["id"],figure=fig["figure_id"],
                retain=fig["retain"],seen=""))
            print("Bitmap: compare figure, axes, legend and units with the original; record figure_checks.seen on page",plate["slide"])
    save(run/"review.json",review)
    save(run/"paths.json",dict(plan=str(file.resolve()),output=str(dest.resolve())))
    subprocess.run(["pdftoppm","-scale-to","1100","-png",str(run/"presentation.pdf"),str(run/"page")],check=True)
    print("Partial saved at",dest,". Check every page against the paper and renders. Exceptions:",data["exceptions"])
    if (run/'rate-candidates.txt').exists():print('核对原生表格与备注中的口述比例候选',run/'rate-candidates.txt')
    print("Inspect",run/"screen.txt",run/"readback.json","and rendered pages. Fill",run/"review.json")
    for row in data["content_map"]:
        alerts=[x["displayed"] for x in row.get("percentage_gaps",[]) if x["check_other_conditions"]]
        if alerts:print("Check slide",row["slide"],"against original percentages. No same-size gap in native pairs:",alerts)

def complete(run):
    refs=load(run/"paths.json")
    file=Path(refs["plan"])
    output=Path(refs["output"])
    case=Path(load(file)["bound_inputs"]["case"]["file"])
    publish(case,run,output,run/"review.json",file)
    check(case,output,file)
    print("Reviewed and reread",output.resolve())

def promote(run,dest):
    """Explicitly replace an earlier local delivery from this job; retain a rollback copy."""
    from finish import FILES
    from tempfile import TemporaryDirectory
    refs=load(run/"paths.json")
    plan=Path(refs["plan"])
    case=Path(load(plan)["bound_inputs"]["case"]["file"])
    source=Path(refs["output"])
    ensure(source.resolve()==(run/"candidate").resolve() and source.resolve()!=dest.resolve(),
           "only promote a separate reviewed candidate")
    for d in (dest,source):
        ensure(d.is_dir() and not d.is_symlink() and {f.name for f in d.iterdir()}==set(FILES)
               and all(f.is_file() and not f.is_symlink() for f in d.iterdir()),"unexpected files or location")
    check(case,source,plan)
    candidate=load(source/"result.json")
    ensure(candidate["status"]=="completed" and not candidate["exceptions"] and
           candidate["compliance_checks"].get("manual_visual_review")=="reviewed","finish review first")
    old=load(dest/"result.json")
    earlier=[f for f in plan.parent.glob("*.resolved.json") if f!=plan and
              hashlib.sha256(json.dumps(load(f),sort_keys=True).encode()).hexdigest()
              ==old.get("compliance_checks",{}).get("plan_hash")]
    ensure(earlier and load(earlier[0])["bound_inputs"]==load(plan)["bound_inputs"],
           "old delivery is not bound to this job; preserve it")
    check(case,dest,earlier[0])
    prior=run/"previous"
    prior.mkdir(exist_ok=False)
    for name in FILES:shutil.copyfile(dest/name,prior/name)
    check(case,prior,earlier[0])
    with TemporaryDirectory(dir=dest) as directory:
        stage=Path(directory)
        for name in FILES:shutil.copyfile(source/name,stage/name)
        check(case,stage,plan)
        ensure(all(sha(dest/n)==sha(prior/n) for n in FILES),"destination changed during backup")
        changed=[]
        try:
            for name in FILES:
                (stage/name).replace(dest/name)
                changed.append(name)
            check(case,dest,plan)
        except BaseException:
            for name in changed:
                shutil.copyfile(prior/name,stage/name)
                (stage/name).replace(dest/name)
            raise
    save(run/"version.json",dict(original=old["compliance_checks"]["plan_hash"],
        delivered=candidate["compliance_checks"]["plan_hash"],backup=str(prior.resolve()),
        files={k:sha(dest/k) for k in FILES}))
    print("Checked revision in",dest,". Original in",prior)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["init","pace","draft","finish","promote","retry"])
    parser.add_argument("--input",type=Path,default=Path("/input"))
    parser.add_argument("--source",type=Path,action="append",help="Research files relative to input. Repeat to set the paper order.")
    parser.add_argument("--output",type=Path,default=Path("/app/output"))
    parser.add_argument("--job",type=Path,default=Path("job"))
    parser.add_argument("--run",type=Path,default=Path("run"))
    parser.add_argument("--elapsed",nargs="+",help="pace only: actual seconds including pauses per slide, or - for untimed")
    parser.add_argument("--cpm",type=float,help="pace rehearsal only: Chinese characters per minute")
    parser.add_argument("--wpm",type=float,help="pace rehearsal only: English words per minute")
    parser.add_argument("--pause",type=float,help="pace rehearsal only: seconds to point, per untimed slide")
    parser.add_argument("--main-only",action="store_true",default=None,help="pace only: rehearse the labeled spoken part, preserving every note")
    args=parser.parse_args()
    options={k:getattr(args,k) for k in ("elapsed","cpm","wpm","pause","main_only") if getattr(args,k) is not None}
    if options and args.action!="pace":parser.error("rehearsal flags are only used by pace")
    if args.action=="init":begin(args.input,args.job,args.source)
    elif args.action=="pace":review_pace(args.job,**options)
    elif args.action=="draft":draft(args.job,args.run,args.output)
    elif args.action=="finish":complete(args.run)
    elif args.action=="retry":
        from retry_export import original
        file,output=original(args.run)
        export_run(file,args.run,output,True)
    else:promote(args.run,args.output)
