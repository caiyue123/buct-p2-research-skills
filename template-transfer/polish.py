"""One bounded second render. Prefer unchanged, working decks when there is any doubt."""
from pathlib import Path
from copy import deepcopy
import deck,reading,run,theme

CRITICAL={'overshoot','page_clip','missing_local_text','contrast','plot_overlap','plot_table_check',
          'plot_cluster_check','caption_check','table_check','comparison_check'}

def rank(record,exceptions):
    hard=CRITICAL
    keys=[row[2] for row in record['alerts']]
    return [len(exceptions),sum(k in hard for k in keys),keys.count('small_type'),len(keys)]

def patch(plan,record):
    result=deepcopy(plan)
    changes=[]
    if not record.get('available'):return result,changes
    for n,p in enumerate(result['pages'],1):
        report=record['pages'][n-1]
        for item in report['objects']:
            sid=item['id']
            if item['source'] is None:continue
            ops=p.get('map') if plan['mode']=='transfer' else p.get('items')
            if not ops:continue
            d=ops[item['source']]
            if d.get('locked') or not p.get('layout_basis'):continue
            flags=[k for i,j,k,*_ in record['alerts'] if i==n and j==sid]
            if d.get('plot_text') and set(flags)&{'plot_overlap','plot_table_check'}:
                # Roll back an unsafe chart trial; never delete the original deliverable.
                if item.get('plot_reading',{}).get('mode')=='native data table':
                    d['plot_text']['dense']='labels'
                else:d.pop('plot_text',None)
                changes.append(dict(page=n,target=sid,issue=flags,action='retry with original chart controls'))
            # Native number fields have their own typography. They are not normal point-size text.
            if not d.get('style_role') or d.get('style_role')=='slide_number':continue
            if not flags:continue
            if 'contrast' in flags and item.get('background'):
                bg=item['background']
                ink=max(('000000','FFFFFF'),key=lambda x:theme.ratio(x,bg))
                changes.append(dict(page=n,target=sid,issue='contrast',before=item['contrast'],background=bg,ink=ink))
                d['ink']=dict(rgb=ink,background=bg,ratio=theme.ratio(ink,bg))
            if not set(flags)&{'overshoot','page_clip','short_last_line','punctuation_break'}:continue
            rect=list(item['box'])
            w,h=[v*72 for v in rect[2:]]
            dx,dy=item['overshoot']
            if not d.get('pt'):continue
            pt=d['pt']
            # First grow in place if there is unoccupied space directly below.
            if dy>5 and dx<=4 and 'box' in d and d['style_role']!='title':
                free=p['layout_basis'].get('area',[])
                if free:
                    bottom=free[1]+free[3]
                    others=[o['box'] for o in report['objects'] if o['id']!=sid]
                    obstacles=[b[1] for b in others if b[1]>=rect[1]+rect[3]-.005 and
                               min(b[0]+b[2],rect[0]+rect[2])-max(b[0],rect[0])>.001]
                    room=min([bottom]+obstacles)-rect[1]-rect[3]-.06
                    growth=(dy+3)/72
                    if growth<=room:
                        d['box'][3]+=growth
                        changes.append(dict(page=n,target=sid,issue='overshoot',height_added=round(growth,3)))
                        continue
            floor={'title':19,'citation':12,'body':15,'finding':17,'lead':16}.get(d['style_role'],15)
            key='title_min' if d['style_role']=='title' else 'source_min' if d['style_role']=='citation' else 'min_pt'
            floor=max(floor,p.get(key,plan.get(key,0)))
            step=2 if set(flags)&{'short_last_line','punctuation_break'} else 1
            new=max(floor,min(pt-step,int(pt*min(w/(w+dx),h/(h+dy))*.98)))
            if new<pt:
                d['pt']=new
                changes.append(dict(page=n,target=sid,issue=flags,old_pt=pt,new_pt=new))
        if plan['mode']=='transfer':
            peers=[d for d in p.get('map',{}).values() if d.get('paired_footer') and not d.get('locked')]
            if len(peers)==2:
                common=min(d['pt'] for d in peers)
                for d in peers:d['pt']=common
    return result,changes

def examine(planpath,work,draft,enable=True):
    before=deck.load(planpath)
    rec=reading.audit_render(work,before,True)
    plan,changes=patch(before,rec)
    meta=dict(attempts=1,enabled=enable,accepted=False,recommendations=changes,initial=rank(rec,draft['exceptions']))
    if enable and changes:
        # The initial files stay available if a second render fails.
        trial=work.with_name(work.name+'-trial')
        alt=work.with_name(work.name+'-trial.json')
        old=work.with_name(work.name+'-initial')
        initial=work.with_name(work.name+'-initial.json')
        if any(p.exists() for p in (trial,alt,old,initial)):raise ValueError('choose a fresh revision')
        try:
            deck.save(alt,plan)
            deck.make(alt,trial)
            after=run.inspect(alt,trial,True)
            r2=reading.audit_render(trial,plan,True)
            meta.update(attempts=2,candidate=rank(r2,after['exceptions']))
            hard=CRITICAL|{'axis_contrast','small_type','punctuation_break','background_review','plot_small',
                           'plot_rotated_small','small_labels','position_variation'}
            def faults(x):return {(a,b,k) for a,b,k,*_ in x['alerts'] if k in hard}
            safe=(r2['available'] and faults(r2)<=faults(rec) and
                  all(q in draft['exceptions'] for q in after['exceptions']))
        except Exception as e:
            safe=False
            meta['trial_error']=str(e)[:340]
        if safe and meta['candidate']<meta['initial']:
            # All four names are in the caller's new revision directory.
            work.rename(old)
            try:
                planpath.rename(initial)
                alt.rename(planpath)
                trial.rename(work)
            except Exception:
                if initial.exists():
                    if planpath.exists():planpath.rename(alt)
                    initial.rename(planpath)
                if not work.exists():old.rename(work)
                raise
            meta.update(accepted=True,first_files=old.name)
            draft,rec=after,r2
    deck.save(work/'adjustments.json',meta)
    return draft,rec,meta
