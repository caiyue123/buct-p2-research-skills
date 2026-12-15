"""Prepare, inspect and finish one local deck. No network, no replacement of an existing delivery."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse,shutil,os
import deck,layout,proof,verify_result

def prepare(brief,plan,work):
    deck.ensure(plan.parent.resolve()==brief.parent.resolve() and not plan.exists(),"fresh plan beside brief required")
    proposal=layout.propose(deck.load(brief),brief.parent)
    deck.save(plan,proposal)
    deck.ensure(not proposal.get('pending_pages'),"partial plan saved; supply missing mappings and rerun layout.py")
    return deck.make(plan,work)

def inspect(plan,work,export=False):
    if export:proof.render(work)
    draft=proof.inspect(deck.load(plan),work,plan.parent)
    return draft

def finish(plan,work,case,dest,review=None):
    """Default field names only. Other contracts require explicit adaptation."""
    obj=deck.load(plan)
    draft=inspect(plan,work)
    cfg=deck.load(case)
    deck.ensure(cfg['case_id']==draft['case_id'],'case_id mismatch')
    checks=draft["compliance_checks"]
    if review:
        r=deck.load(review)
        for k in ('pptx_sha256','pdf_sha256'):
            deck.ensure(r[k]==checks[k],'wrong reviewed version')
        deck.ensure(r['plan_hash']==deck.load(work/'audit.json')['plan_hash'],'wrong reviewed plan')
        deck.ensure(checks['export_binding']=='verified','unverified export')
        pending=checks.get('rotated_text_pending')
        if pending:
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
        deck.ensure(not draft['exceptions'],'unresolved delivery exceptions')
        notes=r['page_review']
        deck.ensure(isinstance(notes,list) and len(notes)==obj['count'] and all(isinstance(x,str) and x.strip() for x in notes),'page review incomplete')
        deck.ensure(r.get('facts_reviewed') is True and r.get('render_reviewed') is True,'confirm facts and actual rendering')
        checks.update(manual_visual_review='reviewed',page_review=notes)
        draft.update(status='completed',uncertainty=r['uncertainty'])
    else:draft['uncertainty']='Pending source and rendering review'
    # Only keep fields allowed by closed contracts. Never fabricate required fields.
    contract=cfg['output_contract']
    if isinstance(contract,dict) and contract.get('additionalProperties') is False:
        for key in list(draft):
            if key not in contract['properties']:del draft[key]
    for k in ('editable_source','export_artifact','case_id','status','content_map'):
        deck.ensure(k in draft,'adapt contract explicitly before delivery: '+k)
    dest.mkdir(exist_ok=True,parents=True)
    deck.ensure(not any(dest.iterdir()),'use an empty output directory')
    with TemporaryDirectory(dir=dest) as name:
        tmp=Path(name)
        files=[draft['editable_source'],draft['export_artifact']]
        for n in files:shutil.copyfile(work/n,tmp/n)
        deck.save(tmp/'result.json',draft)
        verify_result.check(case,tmp,plan)
        for n in files+['result.json']:
            deck.ensure(not (dest/n).exists(),'concurrent changes')
            (tmp/n).rename(dest/n)
    verify_result.check(case,dest,plan)
    return draft['status']

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument("plan",type=Path)
    p.add_argument("work",type=Path)
    p.add_argument("--brief",type=Path)
    p.add_argument("--export",action="store_true")
    p.add_argument("--case",type=Path)
    p.add_argument("--output",type=Path)
    p.add_argument("--review",type=Path)
    a=p.parse_args()
    if a.brief:print(prepare(a.brief,a.plan,a.work))
    if a.export:proof.render(a.work)
    if a.case or a.output:
        if not a.case or not a.output:p.error("supply both --case and --output")
        print(finish(a.plan,a.work,a.case,a.output,a.review))
    elif not a.brief or a.export:print(inspect(a.plan,a.work)['exceptions'])
