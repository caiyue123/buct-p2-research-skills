"""Prepare, inspect and finish one local deck. Only an identical partial can be promoted."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse,shutil,os,json
from contract import preflight,adapt,DEFAULTS
import deck,layout,proof,verify_result

def prepare(brief,plan,work,*,export=False):
    deck.ensure(plan.parent.resolve()==brief.parent.resolve() and not plan.exists(),"fresh plan beside brief required")
    proposal=layout.propose(deck.load(brief),brief.parent,export=export)
    deck.save(plan,proposal)
    deck.ensure(not proposal.get('pending_pages'),"partial plan saved; supply missing mappings and rerun layout.py")
    return deck.make(plan,work)

def inspect(plan,work,export=False):
    if export:proof.render(work)
    draft=proof.inspect(deck.load(plan),work,plan.parent)
    return draft

def review_template(plan,work,draft=None):
    checks=(draft or inspect(plan,work))['compliance_checks']
    blank=dict(plan_hash=checks['plan_sha256'],pptx_sha256=checks['pptx_sha256'],pdf_sha256=checks['pdf_sha256'],
               facts_reviewed=False,render_reviewed=False,uncertainty='',page_review=['']*checks['pages'])
    if checks.get('rotated_text_pending'):blank['rotated_text_visible']=[]
    if checks.get('visual_labels_pending'):
        blank['figure_review']=[dict(row,checked_labels=[],observation='') for row in checks['visual_labels_pending']]
    return blank

def finish(plan,work,case,dest,review=None,partial_reason=None,*,current=None):
    info=preflight(case)
    if partial_reason is not None:
        deck.ensure(isinstance(partial_reason,str) and partial_reason.strip(),'partial reason must be nonempty')
        deck.ensure(not review,'partial reason and review are mutually exclusive')
        deck.ensure('uncertainty' in info['fields'] or 'exceptions' in info['fields'],'no field for partial reason')
    obj=deck.load(plan)
    deck.ensure(info['case_id']==obj['case_id'],'case_id mismatch')
    import reading
    if current is not None:
        # Only within this process after make + real inspection. Full file, source and contract verification below.
        deck.ensure(not review and partial_reason,'current inspection is for staging a partial only')
        draft,report=current
        deck.ensure(draft['status']=='partial' and draft['compliance_checks']['export_binding']=='verified','stale preview')
    else:
        draft=inspect(plan,work)
        # Recompute on every separate finish. Never accept alerts from an editable sidecar at sign-off.
        report=reading.extract(work,obj,previews=False)
    reading.delivery_flags(work,draft,report)
    draft['uncertainty']=partial_reason or 'Pending source and rendering review'
    if partial_reason and 'uncertainty' not in info['fields']:draft['exceptions'].append(partial_reason)
    preview=adapt(draft,info) if dest.is_dir() and any(dest.iterdir()) else None
    checks=draft["compliance_checks"]
    if review:
        r=verify_result.load(review)
        for k in ('pptx_sha256','pdf_sha256'):
            deck.ensure(r[k]==checks[k],'wrong reviewed version')
        deck.ensure(r['plan_hash']==deck.load(work/'audit.json')['plan_hash'],'wrong reviewed plan')
        deck.ensure(checks['export_binding']=='verified','unverified export')
        stage=r.get('status','completed')
        deck.ensure(stage in ('partial','completed'),'invalid review status')
        if checks.get('visual_labels_pending') and stage=='completed':
            import slide_guard
            slide_guard.verify_labels(checks['visual_labels_pending'],r.get('figure_review'))
            checks.pop('visual_labels_pending')
            checks['visual_labels_reviewed']=r['figure_review']
        pending=checks.get('rotated_text_pending')
        if pending and stage=='completed':
            # Resolve only extraction warnings for explicitly reviewed angled text.
            # All missing anchors, collisions, clipping and other failures still block.
            deck.ensure(r.get('rotated_text_visible')==pending,'verify angled text on the rendered page')
            alerts=[]
            for item in pending:
                i,k=item['slide'],item['object']
                alerts.extend([[i,"recheck rendered text against shape",k],
                               [i,k,"review content outside text frame or line wrap"]])
            checks['rotated_text_reviewed']=checks.pop('rotated_text_pending')
            checks['reviewed_extraction_alerts']=[q for q in draft['exceptions'] if q in alerts]
            draft['exceptions']=[q for q in draft['exceptions'] if q not in alerts]
        if stage=='completed':deck.ensure(not draft['exceptions'],'unresolved delivery exceptions')
        notes=r['page_review']
        deck.ensure(isinstance(notes,list) and len(notes)==obj['count'] and all(isinstance(x,str) and x.strip() for x in notes),'page review incomplete')
        deck.ensure(r.get('render_reviewed') is True and (stage=='partial' or r.get('facts_reviewed') is True),'confirm facts and actual rendering')
        deck.ensure(isinstance(r.get('uncertainty'),str) and r['uncertainty'].strip(),'record uncertainty')
        checks.update(manual_visual_review='reviewed',page_review=notes)
        draft.update(status=stage,uncertainty=r['uncertainty'])
        if stage=='partial':
            deck.ensure(preview is None,'choose an empty folder for a reviewed partial')
            draft['exceptions'].append(r['uncertainty'])
    # Verify the full evidence before projection, even for closed per-slide schemas.
    cache={}
    verify_result.consistency(draft,work,plan,cache=cache)
    result=adapt(draft,info)
    files=info['files']
    manifest=dest/'result.json'
    dest.mkdir(exist_ok=True,parents=True)
    def unchanged():
        deck.ensure(review and preview and manifest.is_file() and not manifest.is_symlink(),
                    'only an identical partial may be promoted')
        previous=verify_result.load(manifest)
        expected=dict(preview)
        key=info['fields'].get('uncertainty')
        if key and key in preview:
            reason=previous.get(key)
            seq=reason if isinstance(reason,list) else [reason]
            deck.ensure(seq and all(isinstance(s,str) and s.strip() for s in seq),'missing prior uncertainty')
            expected[key]=reason
        deck.ensure(json.dumps(previous,sort_keys=True)==json.dumps(expected,sort_keys=True),
                    'only an identical partial may be promoted')
        old=preview.get('compliance_checks',{})
        deck.ensure(all(old.get(k)==checks[k] for k in ('plan_sha256','pptx_sha256','pdf_sha256')),
                    'upgrade requires all three digests')
        for k,n in files.items():
            deck.ensure(not (dest/n).is_symlink() and deck.sha(dest/n)==deck.sha(work/DEFAULTS[k]),
                        'delivery changed; choose a fresh directory')
    if preview is not None:
        deck.ensure({p.name for p in dest.iterdir()}=={*files.values(),'result.json'},'unexpected delivery files')
        original_hash=deck.sha(manifest)
        unchanged()
    with TemporaryDirectory(dir=dest) as name:
        tmp=Path(name)
        for k,n in files.items():shutil.copyfile(work/DEFAULTS[k],tmp/n)
        deck.save(tmp/'result.json',result)
        verify_result.check(case,tmp,plan,cache=cache)
        if preview is not None:
            unchanged()
            deck.ensure(deck.sha(manifest)==original_hash,'delivery changed during verification')
            os.replace(tmp/'result.json',manifest)
        else:
            for n in [*files.values(),'result.json']:
                # Exclusive creation even on systems where rename can clobber.
                with (tmp/n).open('rb') as src,(dest/n).open('xb') as dst:shutil.copyfileobj(src,dst)
    verify_result.check(case,dest,plan,cache=cache)
    return draft['status']

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument("plan",type=Path)
    p.add_argument("work",type=Path)
    p.add_argument("--brief",type=Path)
    p.add_argument("--export",action="store_true")
    p.add_argument("--case",type=Path)
    p.add_argument("--output",type=Path)
    phase=p.add_mutually_exclusive_group()
    phase.add_argument("--review",type=Path)
    phase.add_argument("--partial-reason")
    p.add_argument("--review-template",type=Path)
    a=p.parse_args()
    if (a.partial_reason is not None or a.review) and not (a.case and a.output):
        p.error('review or partial reason requires --case and --output')
    if a.case:preflight(a.case)
    if a.brief:print(prepare(a.brief,a.plan,a.work))
    if a.export:proof.render(a.work)
    if a.review_template:
        blank=review_template(a.plan,a.work)
        with a.review_template.open('x',encoding='utf-8') as f:json.dump(blank,f,ensure_ascii=False,indent=2)
    if a.case or a.output:
        if not a.case or not a.output:p.error("supply both --case and --output")
        print(finish(a.plan,a.work,a.case,a.output,a.review,a.partial_reason))
    elif not a.review_template and (not a.brief or a.export):print(inspect(a.plan,a.work)['exceptions'])
