"""Offline front door. Read-only inputs, editable brief, separate revisions, no inferred sign-off."""
from pathlib import Path
import argparse,os,re,collections,sys

def doctor():
    from importlib.metadata import version,PackageNotFoundError
    import shutil,platform
    print('Python',platform.python_version(),platform.system())
    available={}
    for key in ('python-pptx','lxml','Pillow','openpyxl','pypdf','PyMuPDF','fonttools'):
        try:available[key]=version(key)
        except PackageNotFoundError:available[key]=None
    print('Packages',available)
    tools={n:bool(shutil.which(n)) for n in ('pdftoppm','pdftotext','pdftohtml','fc-match','soffice','libreoffice','pwsh','powershell')}
    print('Tools on PATH',tools)
    ready=(sys.version_info>=(3,10) and all(available[k] for k in ('python-pptx','lxml','Pillow','openpyxl')))
    native=os.name=='nt' and os.getenv('TEMPLATE_RENDERER','').lower()=='powerpoint'
    print('Editable deck dependencies',bool(ready))
    print('PDF extraction',bool(available['pypdf'] or available['PyMuPDF']))
    print('PDF layout + raster tools',bool(available['PyMuPDF'] or all(tools[k] for k in ('pdftoppm','pdftotext','pdftohtml'))))
    print('Export route',('PowerPoint requested. Confirm by exporting a real deck.' if native else
          'LibreOffice found on PATH' if tools['soffice'] or tools['libreoffice'] else 'need local Office export or bind an external PDF'))
    print('This is a dependency inventory. Verify fonts, opening and export with the actual file.')

if __name__=='__main__' and sys.argv[1:]==['doctor']:
    doctor()
    raise SystemExit(0)

import deck,layout,run,compose,intake,polish,reading as pdf_reading
from deck import ensure,load,save

LABEL=re.compile(r'(?:(?<![A-Za-z])(?P<kind>tab(?:le)?|fig(?:ure)?)\.?|(?P<zh>[图表]))\s*(?P<num>[A-Z]?\d+(?:[.．]\d+)*)',re.I)
def labels(s):
    return {('图' if (m['kind'] or '').lower().startswith('fig') or m['zh']=='图' else '表')+
            m['num'].replace('．','.').upper() for m in LABEL.finditer(s)}

def tokens(s):
    # Normalize thousands separators only for ranking. Quotes remain literal.
    s=re.sub(r'(?<=\d)[,，](?=\d{3}(?!\d))','',s.lower())
    return set(re.findall(r'\d+(?:\.\d+)?|[a-z][a-z0-9_-]{2,}',s))

def suggest(pg,docs):
    fields=[s.get('text','')+' '+str(s.get('table',''))+' '+str(s.get('chart','')) for s in pg['shapes']]
    text=' '.join(fields+[pg.get('notes','')])
    pages={int(i) for i in re.findall(r'(?:\bp(?:df)?\.?\s*(?:p\.)?|第)\s*(\d+)',text,re.I)}
    wanted=labels(text)
    keywords={t for t in tokens(text) if len(t)>=2}
    hits=[]
    for i,doc in enumerate(docs,1):
        lines=doc.splitlines()
        for j,line in enumerate(lines):
            if len(line.strip())<4:continue
            words=tokens(line)&keywords
            match=labels(line)&wanted
            if not words and not match:continue
            caption=bool(match and LABEL.match(line.strip()))
            weight=sum(7 if '.' in w else 3 if w.isdecimal() and len(w)>=4 else 1 for w in words)
            points=weight+(5 if i in pages else 0)+(16 if caption else 3 if match else 0)
            if caption:
                end=j+1
                while end<len(lines) and end<j+6 and not LABEL.match(lines[end].strip()):
                    if len('\n'.join(lines[j:end+1]))>370:break
                    end+=1
                start=j
            else:start,end=max(0,j-1),min(len(lines),j+2)
            # Align the extract to the match, even for unwrapped PDF lines.
            block='\n'.join(lines[start:end])
            if len(block)>380:
                pos=next((m.start() for m in re.finditer(r'[0-9,.]+|[a-z][a-z0-9_-]*',line,re.I)
                          if tokens(m.group())&words),0)
                loc=len('\n'.join(lines[start:j]))+int(start<j)+pos
                offset=max(0,min(len(block)-380,loc-110))
                block=block[offset:offset+380]
            hits.append((points,i,j,sorted(words|match),block.strip(),caption))
    chosen=[]
    for score,i,j,words,quote,caption in sorted(hits,reverse=True):
        if any(r['page']==i and (quote in r['quote'] or (abs(j-r['line'])<2 and not caption and not r['caption']))
               for r in chosen):continue
        chosen.append(dict(page=i,line=j,quote=quote,matched=words,caption=caption))
        if len(chosen)==6:break
    return chosen

def init(a):
    case=a.case.resolve()
    if case.is_dir():case=case/'case.json'
    hints=intake.examine(case)
    cfg=load(case)
    try:spec=run.preflight(case)
    except ValueError as exc:
        if not a.work_only:
            raise ValueError(str(exc)+'; use init --work-only for draft files and a manual schema review') from exc
        ensure(cfg.get('case_id'),'missing case_id')
        spec=dict(case_id=cfg['case_id'],fields={'content_map':'content_map'},schema={'properties':{}},
                  files={},manual_review=[str(exc)],work_only=True)
        print('DRAFT ONLY. Unmapped contract, inspect actual requirements:',str(exc))
    base=a.folder.resolve()
    ensure(not any((base/f).exists() for f in ('brief.json','case-link.json','source.json','contract.json')),
           'job already initialized; edit its brief.json or choose another folder')
    def relative(p):
        ensure(p.is_file(),'missing input '+str(p))
        return Path(os.path.relpath(p.resolve(),base)).as_posix()
    template=a.template or hints['template']
    paper=a.paper or hints['paper']
    start=a.source or hints['source']
    ensure(template,'choose --template from '+str(hints['files'][:30]))
    ensure(paper,'choose --paper PDF or UTF-8 material from '+str(hints['files'][:30]))
    relative(template)
    relative(paper)
    if start:relative(start)
    use=bool(start and not a.build)
    other=[p for p in hints['decks'] if p.resolve()!=template.resolve()]
    ensure(a.build or use or not other,'review additional decks and specify --source or --build')
    if use:ensure(start.resolve()!=template.resolve(),'source and template must be distinct')
    if str(hints['mode']).casefold() in ('adapt','transfer','adaptation','migrate','migration'):
        ensure(use,'work order requests adaptation; locate --source')
    original=deck.inventory(start,credits=True) if use else {}
    if use:layout.infer_titles(original)
    props=spec['schema']['properties']
    rule=props.get(spec['fields']['content_map'],{})
    lo=rule.get('minItems',1)
    hi=rule.get('maxItems')
    task=str(cfg.get('task',''))
    def mentioned(unit):
        ns=set(re.findall(r'(\d+)\s*'+unit,task))
        return int(ns.pop()) if len(ns)==1 else None
    n=a.count or hints['count'] or (lo if lo==hi else None) or (len(original['pages']) if use else mentioned('页'))
    sec=a.seconds or hints['seconds'] or mentioned('秒') or ((mentioned('分钟') or 0)*60)
    ensure(not hints['count'] or n==hints['count'],'slide count conflicts with work order')
    ensure(not hints['seconds'] or sec==hints['seconds'],'time conflicts with work order')
    ensure(type(n)==int and n>=lo and (hi is None or n<=hi) and (not use or n==len(original['pages'])),'set --count matching source and contract')
    ensure(type(sec)==int and sec>=n,'specify --seconds as total integer seconds')
    model=deck.inventory(template)
    brief=dict(source_names_only=True,case_id=spec['case_id'],count=n,seconds=sec,mode='transfer' if use else 'build',
               audience=a.audience or hints['audience'] or cfg.get('audience',''),template=relative(template),paper=relative(paper),pages=[])
    if use:brief['start']=relative(start)
    docs=deck.extract(paper)
    discovered=hints
    hints=[]
    for j in range(n):
        p=dict(seconds=sec//n+int(j<sec%n),refs=[])
        if use:
            pg=original['pages'][j]
            texts=[s for s in pg['shapes'] if s.get('text','').strip()]
            heads=[s for s in texts if layout.role(s) in layout.TITLE or s['id']==pg.get('inferred_title')]
            p['claim']=(heads or texts or [dict(text='')])[0]['text'].strip()
            hints.append(dict(slide=j+1,candidates=suggest(pg,docs)))
        else:p.update(title='',body=[],notes='')
        brief['pages'].append(p)
    path=relative(case)
    base.mkdir(parents=True)
    save(base/'case-link.json',dict(path=path,sha256=deck.sha(case),
        sources=[dict(path=relative(p),sha256=deck.sha(p)) for p in [paper,*discovered['orders']]]))
    scan=intake.checklist(brief,original)
    scan.update(count=n,seconds=sec)
    scan['input_files']=discovered['files']
    scan['workorders']=[relative(p) for p in discovered['orders']]
    scan['templates']=intake.profiles(template)
    inherited_lines=[dict(page=t['page'],ref=v['ref'],text=v['text'],plain=v['plain'])
                     for t in original.get('pages',[]) for v in t.get('inherited_text',[])]
    if inherited_lines:
        import inherited
        orders=[load(p) for p in discovered['orders'] if p.suffix.lower()=='.json']
        scan['source_fixed_text']=inherited_lines
        scan['inherit_default']=inherited.policy(cfg,orders)
        brief['inherit_text']=scan['inherit_default']
        print('CHECK SOURCE MASTER / LAYOUT',len(inherited_lines),'entries in scan.json. inherit_text default:',brief['inherit_text'])
    save(base/'scan.json',scan)
    print('Review',scan['workorders'],'and scan.json. Priority slides:',{k:scan[k] for k in ('densest','longest_title','most_figures') if k in scan})
    save(base/'contract.json',spec)
    save(base/'template.json',model)
    if use:
        save(base/'source.json',original)
        save(base/'suggestions.json',hints)
    save(base/'paper.json',{i:s for i,s in enumerate(docs,1)})
    save(base/'brief.json',brief)
    print(brief['mode'],n,sec,'seconds',len(model['pages']),'sample slides',spec['files'])
    print('Read and complete brief.json. Confirm sample removal is allowed. Suggestions are not reviewed evidence.')

def linked(base):
    ref=load(base/'case-link.json')
    path=base/ref['path']
    ensure(deck.sha(path)==ref['sha256'],'case changed; initialize a new job')
    for f in ref.get('sources',[]):ensure(deck.sha(base/f['path'])==f['sha256'],'source or work order changed: '+f['path'])
    return path

def make(base,rev,export):
    case=linked(base)
    saved=load(base/'contract.json')
    spec=load(case) if saved.get('work_only') else run.preflight(case)
    data=load(base/'brief.json')
    ensure(data['mode']==('transfer' if (base/'source.json').exists() else 'build'),'do not change initialized mode')
    ensure((data['mode']=='transfer') == ('start' in data),'source and mode differ')
    anchor=load(base/'case-link.json')['sources'][0]
    ensure(data.get('paper'),'use the original brief.json with its paper field, not the expanded revision plan')
    ensure(deck.sha(base/data['paper'])==anchor['sha256'],'brief paper differs from initialized material')
    ensure(data['case_id']==spec['case_id'],'wrong case')
    bounds=load(base/'scan.json') if (base/'scan.json').exists() else {}
    if 'count' in bounds:
        ensure((data['count'],data['seconds'])==(bounds['count'],bounds['seconds']),'brief changed required count or time')
    ensure(deck.sha(base/data['template'])==load(base/'template.json')['file_sha256'],'template changed')
    if 'start' in data:ensure(deck.sha(base/data['start'])==load(base/'source.json')['file_sha256'],'source changed')
    if bounds.get('source_fixed_text'):data.setdefault('inherit_text',bounds['inherit_default'])
    paper=data.pop('paper')
    hints=load(base/'suggestions.json') if (base/'suggestions.json').exists() else []
    source_doc=None
    for i,p in enumerate(data['pages']):
        sources=p.setdefault('sources',[])
        for ref in p.pop('refs',[]):
            if type(ref)==int:
                ensure(hints and 1<=ref<=len(hints[i]['candidates']),f'unknown suggestion on {i+1}')
                r=hints[i]['candidates'][ref-1]
                sources.append(dict(file=paper,page=r['page'],quote=r['quote']))
            else:
                page,quote=ref
                sources.append(dict(file=paper,page=page,quote=quote))
        if isinstance(p.get('visual'),dict) and p['visual'].get('kind') in ('source_table','source_pair'):
            ensure(data['mode']=='build','source_table is for new slides only. Keep original figures on a transfer.')
            if p['visual'].get('focus'):
                ensure(not p.get('preserve_table_style',data.get('preserve_table_style')) and p.get('inline_emphasis',data.get('inline_emphasis',True)) and p.get('theme_emphasis',data.get('theme_emphasis',True)),'remove source_table focus when table highlighting is disabled')
            if source_doc is None:source_doc=deck.extract(base/paper)
            if p['visual']['kind']=='source_pair':
                import paired_chart
                paired_chart.expand(p,paper,source_doc)
            else:
                import source_table
                source_table.expand(p,paper,source_doc)
        ensure(sources,f'add checked refs or sources on slide {i+1}')
    compose.expand(data,base,export)
    deck.evidence(data,base)
    src=base/(rev+'-brief.json')
    plan=base/(rev+'.json')
    work=base/rev
    ensure(not any(f.exists() for f in (src,plan,work)),'choose new --rev')
    save(src,data)
    run.prepare(src,plan,work,export=export)
    traces=[dict(slide=i,**p['table_basis']) for i,p in enumerate(data['pages'],1) if p.get('table_basis')]
    if traces:
        save(work/'source-tables.json',dict(paper_sha256=anchor['sha256'],pages=traces))
        for trace in traces:
            for note in trace['review']:print('REVIEW TABLE',trace['slide'],note)
    if export:return inspect(base,rev,True,True)
    else:print('Export',work/'presentation.pptx','and bind render.json before inspect')

def inspect(base,rev,export,generated=False):
    plan=base/(rev+'.json')
    work=base/rev
    draft=run.inspect(plan,work,export)
    allow=generated and load(plan).get('polish',True)
    draft,reading,actions=polish.examine(plan,work,draft,allow)
    print('readability',reading.get('summary',reading.get('error')),'second render accepted',actions['accepted'])
    pdf_reading.delivery_flags(work,draft,reading)
    pdf_reading.queue(work,load(plan),draft,reading,load(base/'scan.json'))
    form=base/(rev+'-review.json')
    attention=[]
    for i,row in enumerate(draft['content_map'],1):
        for note in row['fact_checks']:
            if note['status']=='conflict':print('CONFLICT',i,str(note)[:380])
            if note['status']=='review' and note['label'] in ('aggregation','variability','publication detail','table evidence'):
                print('CHECK SOURCE',i,note['label'],note['value'])
                attention.append([i,note['object'],note['label'],note['value']])
    if not form.exists():
        blank=run.review_template(plan,work,draft)
        if attention:blank['check_source']=attention
        if attention or draft['exceptions']:blank['status']='partial'
        save(form,blank)
    import review_page
    try:
        review_page.write(work,load(plan),draft)
        print('Open',work/'review.html','for actual pages, source positions, notes and checks.')
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print('Optional reading sheet unavailable:',str(exc)[:220],'; use review-queue.json and pages/')
    counts=collections.Counter(x['slide'] for row in draft['content_map'] for x in row['fact_checks'] if x.get('source_position'))
    if counts:print('Cited matrix positions by page (review unit and interpretation):',dict(counts))
    warnings=collections.Counter(x['status'] for row in draft['content_map'] for x in row['fact_checks'])
    print('exceptions',draft['exceptions'],'evidence',dict(warnings),'review form',form)
    return draft,reading

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(required=True,dest='action')
    sub.add_parser('doctor',help='list available local dependencies without modifying files')
    p=sub.add_parser('init')
    p.add_argument('case',type=Path)
    p.add_argument('folder',type=Path)
    for name in ('template','paper','source'):p.add_argument('--'+name,type=Path)
    for name in ('count','seconds'):p.add_argument('--'+name,type=int)
    p.add_argument('--audience')
    p.add_argument('--build',action='store_true')
    p.add_argument('--work-only',action='store_true',help='permit working drafts if a required field cannot be mapped')
    for cmd in ('make','inspect','finish'):
        p=sub.add_parser(cmd)
        p.add_argument('folder',type=Path)
        p.add_argument('--rev',default='v1')
        if cmd=='finish':
            p.add_argument('output',type=Path)
            p.add_argument('--review',type=Path)
            p.add_argument('--partial-reason')
        else:
            p.add_argument('--export',action='store_true')
            if cmd=='make':p.add_argument('--stage',type=Path,help='optional output for this exact draft, partial only')
    a=parser.parse_args()
    if a.action=='doctor':doctor()
    elif a.action=='init':init(a)
    else:
        base=a.folder.resolve()
        rev=a.rev
        if a.action=='finish' or getattr(a,'stage',None):
            ensure(not load(base/'contract.json').get('work_only'),'unmapped contract, manually reconcile draft with actual schema')
        ensure(re.fullmatch(r'v[1-9][0-9]*',rev),'revision format v1, v2, ...')
        if a.action=='finish':print(run.finish(base/(rev+'.json'),base/rev,linked(base),a.output,a.review,a.partial_reason))
        else:
            if getattr(a,'stage',None):ensure(a.export,'--stage needs --export')
            current=globals()[a.action](base,rev,a.export)
            if getattr(a,'stage',None):
                print(run.finish(base/(rev+'.json'),base/rev,linked(base),a.stage,
                                 partial_reason='Awaiting page, source and rendering review',current=current))
