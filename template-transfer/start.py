"""Offline front door. Read-only inputs, editable brief, separate revisions, no inferred sign-off."""
from pathlib import Path
import argparse,copy,json,os,re,collections
import deck,layout,run,compose
from deck import ensure,load,save

def suggest(pg,docs):
    fields=[s.get('text','')+' '+str(s.get('table',''))+' '+str(s.get('chart','')) for s in pg['shapes']]
    text=' '.join(fields+[pg['notes']])
    pages={int(i) for i in re.findall(r'(?:\bp(?:df)?\.?\s*(?:p\.)?|第)\s*(\d+)',text,re.I)}
    token=r'\d+(?:\.\d+)?|[a-z][a-z0-9_-]{3,}'
    keywords={t for t in re.findall(token,text.lower()) if len(t)>=2}
    hits=[]
    for i,doc in enumerate(docs,1):
        lines=doc.splitlines()
        for j,line in enumerate(lines):
            if len(line.strip())<7:continue
            words=set(re.findall(token,line.lower()))&keywords
            if not words:continue
            rank=sum(3 if '.' in w else 1 for w in words)+(3 if i in pages else 0)
            hits.append((rank,i,j,sorted(words),'\n'.join(lines[max(0,j-1):j+2]).strip()[:330]))
    chosen=[]
    for score,i,j,words,quote in sorted(hits,reverse=True):
        if any(r['page']==i and abs(j-r['line'])<4 for r in chosen):continue
        chosen.append(dict(page=i,line=j,quote=quote,matched=words))
        if len(chosen)==4:break
    return chosen

def init(a):
    case=a.case.resolve()
    spec=run.preflight(case)
    cfg=load(case)
    base=a.folder.resolve()
    def relative(p):
        ensure(p.is_file(),'missing input '+str(p))
        return Path(os.path.relpath(p.resolve(),base)).as_posix()
    def find(value,name):return value or case.parent/name
    template=find(a.template,'target.pptx')
    paper=find(a.paper,'paper.pdf')
    start=find(a.source,'source.pptx')
    if a.source:relative(start)
    use=start.is_file() and not a.build
    original=deck.inventory(start) if use else {}
    if use:layout.infer_titles(original)
    props=spec['schema']['properties']
    rule=props.get(spec['fields']['content_map'],{})
    lo=rule.get('minItems',1)
    hi=rule.get('maxItems')
    task=str(cfg.get('task',''))
    def mentioned(unit):
        ns=set(re.findall(r'(\d+)\s*'+unit,task))
        return int(ns.pop()) if len(ns)==1 else None
    n=a.count or cfg.get('slide_count') or (lo if lo==hi else None) or (len(original['pages']) if use else mentioned('页'))
    sec=a.seconds or cfg.get('duration_seconds') or mentioned('秒')
    ensure(type(n)==int and n>=lo and (hi is None or n<=hi) and (not use or n==len(original['pages'])),'set --count matching source and contract')
    ensure(type(sec)==int and sec>=n,'specify --seconds as total integer seconds')
    model=deck.inventory(template)
    brief=dict(source_names_only=True,case_id=spec['case_id'],count=n,seconds=sec,mode='transfer' if use else 'build',
               audience=a.audience or cfg.get('audience',''),template=relative(template),paper=relative(paper),pages=[])
    if use:brief['start']=relative(start)
    docs=deck.extract(paper)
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
    save(base/'case-link.json',dict(path=path,sha256=deck.sha(case)))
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
    return path

def make(base,rev,export):
    case=linked(base)
    spec=run.preflight(case)
    data=load(base/'brief.json')
    ensure(data['case_id']==spec['case_id'],'wrong case')
    ensure(deck.sha(base/data['template'])==load(base/'template.json')['file_sha256'],'template changed')
    if 'start' in data:ensure(deck.sha(base/data['start'])==load(base/'source.json')['file_sha256'],'source changed')
    paper=data.pop('paper')
    hints=load(base/'suggestions.json') if (base/'suggestions.json').exists() else []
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
        ensure(sources,f'add checked refs or sources on slide {i+1}')
    compose.expand(data,base)
    deck.evidence(data,base)
    src=base/(rev+'-brief.json')
    plan=base/(rev+'.json')
    work=base/rev
    ensure(not any(f.exists() for f in (src,plan,work)),'choose new --rev')
    save(src,data)
    run.prepare(src,plan,work)
    if export:inspect(base,rev,True)
    else:print('Export',work/'presentation.pptx','and bind render.json before inspect')

def inspect(base,rev,export):
    plan=base/(rev+'.json')
    work=base/rev
    draft=run.inspect(plan,work,export)
    form=base/(rev+'-review.json')
    if not form.exists():save(form,run.review_template(plan,work))
    warnings=collections.Counter(x['status'] for row in draft['content_map'] for x in row['fact_checks'])
    print('exceptions',draft['exceptions'],'evidence',dict(warnings),'review form',form)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(required=True,dest='action')
    p=sub.add_parser('init')
    p.add_argument('case',type=Path)
    p.add_argument('folder',type=Path)
    for name in ('template','paper','source'):p.add_argument('--'+name,type=Path)
    for name in ('count','seconds'):p.add_argument('--'+name,type=int)
    p.add_argument('--audience')
    p.add_argument('--build',action='store_true')
    for cmd in ('make','inspect','finish'):
        p=sub.add_parser(cmd)
        p.add_argument('folder',type=Path)
        p.add_argument('--rev',default='v1')
        if cmd=='finish':
            p.add_argument('output',type=Path)
            p.add_argument('--review',type=Path)
            p.add_argument('--partial-reason')
        else:p.add_argument('--export',action='store_true')
    a=parser.parse_args()
    if a.action=='init':init(a)
    else:
        base=a.folder.resolve()
        rev=a.rev
        ensure(re.fullmatch(r'v[1-9][0-9]*',rev),'revision format v1, v2, ...')
        if a.action=='finish':print(run.finish(base/(rev+'.json'),base/rev,linked(base),a.output,a.review,a.partial_reason))
        else:globals()[a.action](base,rev,a.export)
