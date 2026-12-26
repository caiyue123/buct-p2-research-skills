"""Keep the editable work after a failed render. Never certify an absent or stale PDF."""
from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import copyfile,copyfileobj
from deck import load,save,sha,ensure
from brief import enforce
from proof import render

NATIVE='presentation.pptx'
PDF='presentation.pdf'
INDEX='result.json'

def exclusive(source,dest):
    with source.open("rb") as stream,dest.open("xb") as target:
        try:copyfileobj(stream,target)
        except BaseException:
            target.close()
            dest.unlink(missing_ok=True)
            raise

def render_pair(file,run,placed=None):
    if placed is None:placed=[]
    plan=load(file)
    audit=load(run/'audit.json')
    ensure(sha(run/NATIVE)==audit['output_sha256'],"native file changed during export")
    before=[]
    with TemporaryDirectory(dir=run) as tmp:
        work=Path(tmp)
        jobs=[(work,run,run/NATIVE,audit['output_sha256'])]
        if plan['mode'] in ('edit','transfer'):
            b=work/'before'
            b.mkdir()
            jobs.insert(0,(b,run/'before',file.parent/plan['start'],audit['input_sha256']))
            before=['--before',run/'before'/PDF]
        for loc,dest,source,digest in jobs:
            copyfile(source,loc/NATIVE)
            render(loc,digest)
            ensure(sha(source)==digest and (loc/PDF).is_file(),"changed source or missing export")
        for loc,dest,source,digest in jobs:
            dest.mkdir(exist_ok=True)
            for name in ([NATIVE] if dest!=run else [])+[PDF,'export-link.json','bounds.json']:
                if (loc/name).is_file():
                    exclusive(loc/name,dest/name)
                    placed.append((dest/name,sha(dest/name)))
    return before

def save_partial(file,run,dest,exc):
    from workorder import contract
    plan=load(file)
    enforce(plan,file.parent)
    audit=load(run/'audit.json')
    ensure(sha(run/NATIVE)==audit['output_sha256'],"native changed")
    contract(load(file.parent/plan['bound_inputs']['case']['file'])['output_contract'])
    ensure(not dest.is_symlink(),"invalid destination")
    dest.mkdir(exist_ok=True,parents=True)
    ensure(not any(dest.iterdir()),"keep previous work")
    pages=[dict(slide=i,claim=p["claim"],seconds=p["seconds"],sources=p["sources"],
                notes=s["notes"],changes=d,limitations=p.get('limitations',[]))
        for i,(p,s,d) in enumerate(zip(plan["pages"],audit["slides"],audit["changes"]),1)]
    msg=f"PDF export interrupted ({type(exc).__name__}): {str(exc)[:350]}"
    rescue=dict(case_id=plan['case_id'],status='partial',editable_source=NATIVE,export_artifact=None,
        content_map=pages,exceptions=[*audit['exceptions'],msg],
        compliance_checks=dict(pptx_sha256=audit['output_sha256'],plan_hash=audit['plan_hash'],
            manual_visual_review='pending',export_status='not verified',duration_seconds=plan["seconds"]))
    save(run/'unexported.json',rescue)
    exclusive(run/NATIVE,dest/NATIVE)
    exclusive(run/'unexported.json',dest/INDEX)
    save(run/'retry.json',dict(dest=str(dest.resolve()),plan=str(file.resolve()),
        compiled=sha(file),index=sha(dest/INDEX),native=sha(dest/NATIVE)))
    print("No verified PDF. Native and incomplete index only at",dest,
          "Fix the renderer, then run flow.py retry --run",run,"and inspect before finish.")

def original(run):
    data=load(run/'retry.json')
    file,dest=Path(data['plan']),Path(data['dest'])
    ensure(sha(file)==data['compiled'] and sha(run/NATIVE)==data['native'],"changed run: start a new draft")
    ensure(not dest.is_symlink() and {p.name for p in dest.iterdir()}=={INDEX,NATIVE} and
           all(p.is_file() and not p.is_symlink() for p in dest.iterdir()),"preserve other delivery")
    ensure(sha(dest/INDEX)==data['index']==sha(run/'unexported.json') and sha(dest/NATIVE)==data['native'],
           'incomplete delivery changed since export failed')
    enforce(load(file),file.parent)
    return file,dest

def restore(case,file,run,dest):
    from finish import publish
    from verify_result import check
    ensure(original(run)==(file,dest),"wrong recovery directory")
    with TemporaryDirectory(dir=dest) as tmp:
        stage=Path(tmp)
        publish(case,run,stage,plan=file)
        ensure(sha(dest/NATIVE)==sha(stage/NATIVE) and sha(dest/INDEX)==sha(run/'unexported.json'),"recovery changed")
        exclusive(stage/PDF,dest/PDF)
        try:
            (stage/INDEX).replace(dest/INDEX)
            check(case,dest,file)
        except BaseException:
            copyfile(run/'unexported.json',stage/INDEX)
            (stage/INDEX).replace(dest/INDEX)
            (dest/PDF).unlink(missing_ok=True)
            raise
