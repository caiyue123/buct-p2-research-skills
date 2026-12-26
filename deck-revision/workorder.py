"""Normalize equivalent formats. Contradictions and unknown constraints remain visible."""
from decimal import Decimal
from pathlib import Path
import re

PUBLIC={"case_id","status","editable_source","export_artifact","content_map","compliance_checks","exceptions"}
def require(test,msg):
    if not test:raise ValueError(msg)

def contract(spec):
    """Field names only. The full original specification is still checked at publication."""
    if isinstance(spec,list):
        keys=[k if isinstance(k,str) else k.get('name',k.get('key')) if isinstance(k,dict) else None for k in spec]
    elif isinstance(spec,dict):
        if 'properties' in spec:
            keys=list(spec['properties'])
            require(set(spec.get("required",[]))<=set(keys),"missing required fields in schema")
        elif set(spec)&PUBLIC:
            keys=[k for k in spec if k not in ('required','required_fields')]
        else:keys=spec.get("required_fields",spec.get("required",[]))
    else:keys=[]
    require(len(keys)==len(PUBLIC) and set(keys)==PUBLIC,
            "Nonstandard result contract. Inspect original fields and adapt before publishing.")
    return set(keys)

ALIASES={'transfer':'transfer','retemplate':'transfer','更换模板':'transfer','build':'build','generate':'build','create':'build','new':'build','generation':'build',
         'edit':'edit','revise':'edit','revision':'edit','modify':'edit','editing':'edit',
         'notes':'notes','notes_only':'notes','speaker_notes_only':'notes','edit_notes':'notes',
         '新建':'build','生成':'build','编辑':'edit','仅改讲稿':'notes'}

def normalized(raw):
    order=dict(raw)
    # Only read explicitly named fields. Leave prose, selectors and other requirements intact.
    names={'mode':('mode','task_mode','operation'),'count':('count','slide_count','total_slides','total_slide_count'),
           'seconds':('seconds','total_seconds','duration_seconds','time_budget_seconds','total_duration_seconds'),
           'duration_minutes':('duration_minutes','time_budget_minutes','total_minutes'),
           'slide_seconds':('slide_seconds','seconds_per_slide','slide_durations_seconds','page_seconds'),
           'audience':('audience','target_audience'),'roles':('roles','slide_roles'),
           **{k:(k,) for k in ('required_layout','required_layouts','allowed_objects','notes_only','notes_pages',
                              'required_notes_pages','notes_char_range','allowed_pages','required_targets','allowed_targets')}}
    sources=[raw]+[raw[x] for x in ('constraints','requirements','presentation') if isinstance(raw.get(x),dict)]
    for name,keys in names.items():
        matches=[o[k] for o in sources for k in keys if k in o]
        if name=='mode':
            matches=[ALIASES.get(str(v).casefold().replace('-','_').strip(),v) for v in matches]
        if matches:
            require(all(v==matches[0] for v in matches),"inconsistent "+name)
            order[name]=matches[0]
    if 'mode' in order:order.pop('task_mode',None)
    if order.get("notes_only") is True:
        require(order.get("mode","notes") in ("edit","notes"),"conflicting notes-only instruction")
        order["mode"]="notes"
    if "duration_minutes" in order:
        t=Decimal(str(order['duration_minutes']))*60
        require(t.is_finite() and t==int(t) and t>0,'require whole seconds')
        require(order.get("seconds",int(t))==int(t),'inconsistent duration units')
        order['seconds']=int(t)
        del order['duration_minutes']
    return order

def schedule(order,n,seconds,task=""):
    """Honor explicit vectors. Suggest a complete duration list in prose only when unambiguous."""
    data=order.get("slide_seconds")
    valid=lambda xs:isinstance(xs,list) and len(xs)==n and all(type(v)==int and v>0 for v in xs) and sum(xs)==seconds
    if isinstance(data,dict):
        require(set(data)=={str(i) for i in range(1,n+1)},"use a complete one-based slide_seconds map")
        data=[data[str(i)] for i in range(1,n+1)]
    if isinstance(data,list):
        require(valid(data),"slide_seconds must have one positive integer per page and match the total")
    elif data is not None:
        require(type(data)==int and data*n==seconds,"confirm per-slide seconds against total duration")
        data=[data]*n
    prose=str(order.get('instructions',''))+"\n"+task
    # Keep order. Avoid summing stray experimental measurements, ranges or a suffix of a longer list.
    matches=re.findall(r"(?<![\d.])([0-9]{1,6}(?:\s*(?:秒\s*)?[,，、/]\s*[0-9]{1,6})+)\s*(?:秒|seconds?\b|s\b)",prose,re.I)
    candidates={tuple(int(i) for i in re.findall(r"\d+",v)) for v in matches}
    guesses=sorted(list(v) for v in candidates if valid(list(v)))
    default=[seconds//n+int(i<seconds%n) for i in range(n)]
    if data is not None:
        return dict(source="slide_seconds",seconds=data,check_prose=[v for v in guesses if v!=data])
    if len(guesses)==1:
        return dict(source="prose_hint",seconds=guesses[0],check_prose=[])
    return dict(source="even_draft",seconds=default,check_prose=guesses)

def notes_limits(order):
    # A scalar digit in prose is not a limit. Recognize an explicit per-page character range.
    limits=order.get('notes_char_range')
    if limits is None and order.get('mode')=='notes':
        matches=re.findall(r'每页\s*(\d+)\s*(?:至|到|[-–~～])\s*(\d+)\s*个?非空白字符',str(order.get("instructions","")))
        if len(matches)==1:limits=list(map(int,matches[0]))
    if limits is not None:
        require(isinstance(limits,list) and len(limits)==2 and all(type(x)==int for x in limits)
            and 0<=limits[0]<=limits[1],"invalid notes_char_range")
    return limits

def targets(order,pages):
    """Optional explicit coordinates. Reject drift inside an otherwise authorized object."""
    if not any(k in order for k in ('allowed_targets','required_targets')):return
    def target(row):
        require(isinstance(row,dict) and {'slide','id'}<=set(row)<={'slide','id','cell','point'}
                and not ('cell' in row and 'point' in row),"inspect original target selectors: use slide, id and optional cell OR point")
        a,b=row['slide'],row['id']
        require(type(a)==int and type(b)==int and 1<=a<=len(pages) and b>0,"target must name a slide and a shape id")
        kind=next((k for k in ('cell','point') if k in row),None)
        if kind:
            coord=row[kind]
            require(isinstance(coord,list) and len(coord)==2 and all(type(x)==int and x>=0 for x in coord),
                    "use a zero-based pair of indices")
            return (a,b,kind,*coord)
        return (a,b)
    touched=set()
    for i,p in enumerate(pages,1):
        for edit in p.get('edits',[]):
            base=(i,edit['id'])
            if 'series' in edit:
                orig=edit['before']['series']
                for record in edit.get("interval_edits",[]):touched.add(base+("point",0,record['index']))
                for j,(_,vals) in enumerate(edit['series']):
                    for k,v in enumerate(vals):
                        if v!=orig[j][1][k]:touched.add(base+('point',j,k))
            elif 'cell' in edit:touched.add(base+('cell',*edit['cell']))
            elif 'point' in edit:touched.add(base+('point',*edit['point']))
            else:touched.add(base)
    for k in ('allowed_targets','required_targets'):
        if k not in order:continue
        require(isinstance(order[k],list),'inspect target list in work order')
        selectors={target(t) for t in order[k]}
        if k=='allowed_targets':
            for hit in touched:require(hit in selectors or hit[:2] in selectors,f"unauthorized change at {hit}")
        else:
            for wanted in selectors:require(any(x[:len(wanted)]==wanted for x in touched),f"missing required change at {wanted}")

def completion(plan,base,slides,changes):
    """Check obligations separately from permissions. Do not equate an allow-list with a to-do list."""
    if 'bound_inputs' not in plan:return [],{}
    from deck import load
    raw=load(base/plan["bound_inputs"]["order"]["file"])
    o=normalized(raw)
    changed=[c['page'] for c in changes if c['notes_changed']]
    visible=[c['page'] for c in changes if c['changes']]
    needed=o.get('required_notes_pages',[])
    limits=notes_limits(o)
    issues=[]
    if plan['mode']=='edit' and not (changed or visible):
        issues.append(["no actual edit in original deck or speaker notes"])
    if o['mode']=='notes':
        if not changed:issues.append(["no speaker notes changed"])
        if re.search('每页|全部页|所有页|each slide|every slide',str(o.get('instructions','')),re.I):
            needed=o.get('notes_pages',list(range(1,len(slides)+1)))
    for n in needed:
        if n not in changed:issues.append([n,"required notes not changed"])
    counts=[len(''.join(p['notes'].split())) for p in slides]
    if limits:
        for n in set(changed+list(needed)) if plan["mode"]=="edit" else range(1,len(slides)+1):
            if not limits[0]<=counts[n-1]<=limits[1]:
                issues.append([n,"speaker notes character count",counts[n-1],limits])
    return issues,dict(requested_mode=o["mode"],written_pages=visible,notes_changed=changed,
                       required_notes_pages=needed,notes_nonspace=counts,notes_char_range=limits)

def sources_allowed(plan,base):
    if 'bound_inputs' not in plan:return None
    refs=plan['bound_inputs']
    root=(base/refs['case']['file']).resolve().parent
    approved=set()
    for k,rec in refs.items():
        if not re.fullmatch(r'paper[1-9]\d*',k):continue
        p=(base/rec['file']).resolve()
        require(p.is_relative_to(root) and p.suffix.lower() in ('.pdf','.txt','.md','.csv','.tsv','.json'),
                'evidence must be an original research document within the case input')
        require(p not in {(base/q['file']).resolve() for key,q in refs.items() if key in ('order','case','template','start')}
                and p.name not in ('task.md','slide-workorder.json'),"instructions cannot serve as scientific evidence")
        approved.add(p)
    return approved
