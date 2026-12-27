"""A short authoring loop. Keep drafts, citations, visual proofs and the reviewed export together."""
import argparse, contextlib, io, json, os, re, sys, shutil, time, tempfile
from pathlib import Path
from deck import load,save,sha,ensure,norm
import intake, podium, flow, finish, atlas, manuscript, proof
from verify_result import check

def put(path,value):
    temp=path.with_suffix('.new')
    save(temp,value)
    temp.replace(path)
def open_case(a):
    desk=a.desk
    if (desk/'job.json').exists():
        info,case,p,t=intake.read(desk)
        ensure(a.source.resolve()==(p if info['local'] else case),'different source: choose a new --desk')
        ensure(not any((a.paper,a.template,a.mode,a.audience,a.count,a.seconds)),'for new options use another --desk')
        ensure((desk/'scan/lines.txt').is_file(),'incomplete scan; use a new --desk')
    else:
        ensure(not desk.exists() or not any(desk.iterdir()),'use a fresh --desk')
        desk.parent.mkdir(parents=True,exist_ok=True)
        # A failed scan must not poison the next call. Temporary directory lives at the same depth.
        with tempfile.TemporaryDirectory(dir=desk.parent,prefix='.read-') as td:
            scratch=Path(td)/'scan'
            with (Path(td)/'read.log').open('w',encoding='utf8') as stream,contextlib.redirect_stdout(stream):
                intake.open_desk(a.source,scratch,mode=a.mode,template=a.template,audience=a.audience,
                                 seconds=a.seconds,count=a.count,paper=a.paper)
            # Keep paths relative to their logical parent, since the temporary directory will disappear.
            job=load(scratch/'job.json')
            def move(p):
                old=(scratch/p).resolve()
                return desk/old.relative_to(scratch.resolve()) if old.is_relative_to(scratch.resolve()) else old
            if job['local']:
                data=load(scratch/'local.json')
                for k in ('paper','template'):data[k]=intake.relative(move(data[k]),desk)
                save(scratch/'local.json',data)
                job['ticket_hash']=sha(scratch/'local.json')
            job['case']=intake.relative(move(job['case']),desk)
            job['paths']={k:intake.relative(move(p),desk) for k,p in job['paths'].items()}
            save(scratch/'job.json',job)
            shutil.copytree(scratch,desk,dirs_exist_ok=True)
        from contract import ticket
        idx=ticket((desk/job['case']).resolve())
        ensure(not idx['conflicts'],'verify source paths '+str(idx['conflicts']))
        save(desk/'scan/case.json',idx)
    print('\n'.join(atlas.concordance(desk)))
    info=load(desk/'job.json')
    case=(desk/info['case']).resolve()
    from contract import ticket
    old=ticket(case).get('starting_deck') if not info['local'] else None
    if old:
        from materials import draft_index
        draft_index(case,desk,old)
    print(f'Open {desk}/read.md, {desk}/scan/lines.txt and the actual paper. Use find or show to check a page.')
    if (desk/'figures.png').is_file():print('Inspect original crops:',desk/'figures.png')
    print('Write talk.md as in SKILL.md. Use rows <page.line> ... for table candidates. Then run report.py build.')

def out_dir(arg):
    return arg or (Path('/app/output') if os.name!='nt' and Path('/app/work').resolve()==Path.cwd() else Path('output'))
def filemap(d):
    return {p.relative_to(d).as_posix():sha(p) for p in d.rglob('*') if p.is_file() and not p.is_symlink()}
def handoff(d,root,out,review=None,extra=None):
    plan,root,case=flow.paths(root)
    state=d/'pending.json'
    previous=load(state) if state.exists() else None
    info=finish.deliver(plan,root,case,out,review,extra,previous=previous)
    if not review:
        put(state,dict(path=str(out.resolve()),files=filemap(out)))
    return info

def revise(pages,prior):
    out=[]
    for i,p in enumerate(pages):
        if i>=len(prior):
            out.append(dict(slide=i+1,change='created'))
        else:
            r=prior[i]
            changes=sorted(k for k in set(r)|set(p) if p.get(k)!=r.get(k))
            if changes:out.append(dict(slide=i+1,fields=changes))
    if len(pages)<len(prior):out.append(dict(removed_after=len(pages),old_count=len(prior)))
    return out

def render_index(root,desk,trail,result=None):
    plan,root,case=flow.paths(root)
    data=load(plan);result=result or finish.inspect(plan,root,case)
    cc=result['compliance_checks']
    frames=load(root/'line-review.json')
    stats=cc.get('readback') or {}
    if stats:
        m=stats['native'];t=stats['template']
        print(f"Native: {m['editable_text_frames']} text, {m['pictures']} pictures, {m['tables']} tables, {m['table_cells']} cells, {m['notes_pages']} notes. Template {t['same_bytes']}/{t['original_parts']} parts byte-identical.")
        print(f"Readback: {stats['sources']} source passages, {frames.get('matched','?')}/{frames.get('eligible','?')} eligible texts located. See compliance_checks.readback and reproduction after finish.")
    marks=frames.get('flags',[])+[x for x in frames.get('unmatched',[]) if not x.get('diagnosed')]
    if (root/'bounds.json').exists():marks+=load(root/'bounds.json').get('review',[])
    pending=result['exceptions']
    fmt=lambda x:json.dumps(x,ensure_ascii=False)[:330]
    lines=['# Review '+root.name,
           'PPTX + PDF · '+str(cc['pages'])+' pages · '+str(cc['duration_seconds'])+' s · '+str(cc.get('renderer_version')),
           'Estimated speech %.1f s (main only). Do not add Q&A time.'%sum(v['talk']['estimated_speech_s'] for v in result['content_map']),
           'Reopen the original paper, projected pages and native notes. Resolve every conflict before release.']
    lines+=['ERROR '+fmt(x) for x in pending]
    if frames.get('notice'):lines.append('Inspect PDF manually: '+str(frames['notice']))
    lines+=['Layout '+fmt(x) for x in marks[:15]]
    if cc.get('ticket',{}).get('manual'):lines.append('Manual '+fmt(cc['ticket']['manual']))
    history=(data.get('brief',{}).get('revision')or{}).get('starting_deck')
    if history:
        lines.append('旧演示未对应的页码 '+str(history['unmapped'])+'。对照原稿检查取舍，按论文核定数值。')
        for c in history['table_changes'][:12]:
            lines.append('表值发生变化，核对旧表和原文 '+fmt(c))
    short=list(lines)
    if history:
        for t in history['mapping']:lines.append(f"新页 {t['slide']} ← 旧页 {t['from_slides']}  "+t['reason'])
    lines+=['','## 页序与屏幕判断 / What the audience sees','']
    titles=[]
    for j,(page,row) in enumerate(zip(data['pages'],result['content_map']),1):
        title=page['claim']
        point=page.get('point') or next((s.get('text') for s in page.get('items',[]) if s.get('name')=='Subtitle'),None) or row['claim']
        lines.append(f"{j}. {title}"+('  —  '+point if point and title!=point else ''))
        if page.get('setup_note'):
            u=page['setup_note']
            lines.append('   条件'+('（屏幕与主讲）' if u['spoken'] else '（屏幕）')+'  '+u['text'])
        if page.get('role')!='cover' and re.search(r'[\u3400-\u9fff]',title):
            titles.append((j,title))
    if titles:
        checks=[]
        questions=[j for j,t in titles if t.rstrip().endswith(('?','？'))]
        if len(questions)>=max(3,len(titles)//2+1):
            checks.append('多页使用问句作标题。正式报告可把提问移到主讲，标题点明研究对象和比较条件。')
        long=[str(j) for j,t in titles if len(t)>22 and re.search(r'[，。；,]|导致|从而|表明|说明|发现',t)]
        if long:checks.append('第 '+', '.join(long)+' 页的题名较长。保留方法或对象，把完整判断写在 = 行。')
        if checks:lines.extend(['']+checks);short.extend(checks)
    lines+=['','检查开头的问题在结尾是否得到回答。相邻页切换模型、对象、时间或分母时，说清哪些量可以直接比较。' if titles else 'Check that the conclusion answers the opening question. Explain changes of model, population, period or denominator before comparing.']
    def edge(s,last):
        parts=re.split(r'(?<=[。？！!?])\s*|(?<=\.)\s+',s.strip())
        x=next((v for v in (reversed(parts) if last else parts) if v.strip()),'')
        return x if len(x)<=130 else ('…'+x[-130:] if last else x[:130]+'…')
    for i,(page,tip,m) in enumerate(zip(data['pages'],trail,result['content_map']),1):
        text=page.get('speech',page['notes'])
        sec=m['talk']['estimated_speech_s']
        lines+=['',f'## {i}  {page["claim"]}  {sec:g}/{page["seconds"]}s',page.get('point',''),'> '+text]
        if i<len(data['pages']):
            nxt=data['pages'][i].get('speech','')
            lines.append('接续  '+edge(text,True)+'  →  '+edge(nxt,False))
        if page.get('qa'):lines.append('Q/A  '+' / '.join(page['qa']))
        for issue in m.get('claim_review',[]):
            if not issue['test'].startswith('boundary_'):continue
            reason=issue['reason']
            if reason not in tip['advice']:tip['advice'].append(reason)
        lines+=['  '+q for q in tip['advice']]
        if tip['values_to_check']:lines+=['核对原值、单位或复算 '+', '.join(tip['values_to_check'][:14])]
        hits=[]
        for rate in tip['trace'].get('rate_matches',[]):
            pts=[]
            for hit in rate['candidates']:
                r=page['sources'][hit['source_index']-1]
                addr=str(r['page'])+('.'+str(r['lines'][0]) if r.get('lines')else'')
                if addr not in pts:pts.append(addr)
            hits.append(rate['reading']+rate['unit']+' @'+','.join(pts[:4])+('…' if len(pts)>4 else ''))
        if hits:lines.append('同值同单位的摘录起点，需核对组别与分母  '+'  '.join(hits))
        for c in tip['trace']['derived']:
            if c.get('kind')=='speaker arithmetic':
                lines.append('汇报者复算  '+c['formula']+'  '+' '.join(c['source_addresses'])+'  '+c['explanation']+('　主讲候选“'+c['spoken_candidate']+'”，核对所指组别与方向。' if 'spoken_candidate'in c else ''))
            else:lines.append('复算 '+c['formula']+' = '+c['left'][0]+' − '+c['right'][0]+' = '+c['value']+' '+c['unit'])
        for source in page['sources']:
            v=source.get('printed_labels')
            if v:lines.append('目读图中标注  '+v['figure_id']+'　'+'  '.join(str(k)+' '+str(t) for k,t in zip(v['headers'],v['values'])))
        if tip['trace'].get('table_cells'):
            lines.append('逐格核对  '+'  '.join(x['cell']+' '+str(x['value'])+' @'+(','.join(x['where'][:4]) or '见原行') for x in tip['trace']['table_cells'][:32]))
        for rec in tip['trace'].get('printed_rows',[]):
            lines.append('原页同高度词组，须看表头及合并单元格  '+rec['address'])
            lines+=['  y='+str(o['y_pt'])+' pt  '+o['text']for o in rec['rows']]
        if page.get('decision'):lines.append('来源与边界  '+page['decision'])
        from table_voice import excerpt_marks
        for idx,ref in enumerate(page['sources'],1):
            j=ref.get('lines',[])
            fragment,_=excerpt_marks(tip['trace'].get('rate_matches',[]),idx,ref['quote'],245)
            lines.append('  '+str(ref['page'])+('.'+str(j[0]) if j else '')+'  '+fragment)
        if tip['advice'] or tip['values_to_check'] or sec>1.15*page['seconds']:
            short.append(f'{i} {page["claim"]} '+('主讲可能超时。' if sec>1.15*page['seconds'] else '')+' '.join(tip['advice'][:2])+(' 核对 '+', '.join(tip['values_to_check'][:4]) if tip['values_to_check'] else ''))
    (root/'review.md').write_text('\n'.join(lines)+'\n','utf8')
    report=dict(errors=pending,layout=marks,layout_notice=frames.get('notice'),traces=trail)
    save(root/'priority.json',report)
    for l in short[:16]:print(l)
    print('Read',root/'review.md','and',root/'review.txt','; inspect slide previews in',root)
    return report

@contextlib.contextmanager
def buildlog(path):
    try:
        with path.open('w',encoding='utf8') as stream,contextlib.redirect_stdout(stream):
            yield
    except Exception:
        notes=path.read_text('utf8').splitlines()
        issues=[s for s in notes if s.startswith(('error ','Source mismatch','第 ','Check separately','Inspect [','Read {'))]
        for s in issues[-6:]:print(s[:255],file=sys.stderr)
        raise

def compile_deck(a):
    d=a.desk
    info,case,p,t=intake.read(d)
    ensure(a.script.is_file(),'write talk.md or give the file path to build')
    import hashlib
    lines=(d/'scan/lines.txt').read_text('utf8')
    ensure(hashlib.sha256(lines.encode('utf8')).hexdigest()==info['lines_sha256'],'stale line map, open in a fresh desk')
    doc,calc=manuscript.compile_script(a.script,d,a.excerpts)
    job=load(d/'scan/case.json')
    from materials import adaptation,source_deck,changed_cells
    from contract import ticket
    original=ticket(case).get('starting_deck') if not info['local'] else None
    changes=adaptation(case,original,doc['slides'])
    if a.audience:doc['audience']=a.audience
    out=out_dir(a.out)
    root=Path(a.run) if a.run else next(Path('run%02d'%i) for i in range(1,10000) if not Path('run%02d'%i).exists() and not Path('run%02d-plan.json'%i).exists())
    ensure(not root.exists() and not root.with_name(root.name+'-plan.json').exists(),'choose a fresh run folder')
    prior=load(d/'latest.json') if (d/'latest.json').exists() else None
    old=[]
    if prior and Path(prior['root']).is_dir() and (Path(prior['root'])/'input.json').is_file():
        old=load(Path(prior['root'])/'input.json')['slides']
    marker=dict(source=info['paper_hash'],case=info['ticket_hash'],manuscript=sha(a.script),
                changes=revise(doc['slides'],old),version='8')
    folder=d/'logs';folder.mkdir(exist_ok=True)
    path=folder/(root.name+'.json')
    save(path,doc)
    log=folder/(root.name+'.log')
    start=time.monotonic()
    print('Build',root,'log',log,flush=True)
    with buildlog(log):
        b=podium.manuscript(path,d,excerpts=a.excerpts)
        tips=atlas.trail(b,calc,d)
        if changes:
            changes['table_changes']=changed_cells(source_deck(case,original),b.pages,changes)
            marker['starting_deck']=changes
        b.brief['revision']=marker
        if a.probe:
            faults=b.draft(root,probe=True)
        else:
            b.draft(root,export=False)
            save(root/'input.json',doc)
            save(root/'trace.json',tips)
            shutil.copyfile(a.script,root/('source'+a.script.suffix))
            # Save an editable file even if the renderer exits before making the PDF.
            if not a.no_stage and (not out.exists() or not any(out.iterdir())):
                handoff(d,root,out)
            proof.render(root,a.engine)
            inspected=flow.review(root,compact=True)
    if a.probe:
        print('Preflight only. No slides made. See',log)
        if changes:
            print('旧演示未对应的页码',changes['unmapped'])
            for row in changes['table_changes'][:12]:print('与旧表不同，按原文复核',row)
        for msg in (faults or [])[:6]:print(str(msg)[:190])
        review=atlas.precheck(b.pages,tips)
        for rank,n,s in review[:9]:
            print(('Conflict','Review','Review','Check')[rank],n,s)
        for issue in log.read_text('utf8').splitlines():
            if issue.startswith(('Source mismatch','第 ')):print(issue[:240])
        if any(rank==0 for rank,_,_ in review):print('Check cited lines and the intended comparison. The manuscript has possible contradictions.')
        print('This is a draft check only. Run build without --probe and review real slides.')
        return
    report=render_index(root,d,tips,inspected)
    rec=dict(root=str(root.resolve()),case=str(case.resolve()),output=str(out.resolve()),script=str(a.script.resolve()),
        manuscript=marker['manuscript'],pptx=sha(root/'presentation.pptx'),pdf=sha(root/'presentation.pdf'),
        seconds=round(time.monotonic()-start,2))
    put(d/'latest.json',rec)
    if not a.no_stage:
        res=handoff(d,root,out)
        print('Staged',res['status'],out,'(unreviewed). Contract',res['contract_valid'])
        if not res['contract_valid']:print(str(res['verified'])[:600])
    print(f"{rec['seconds']} s build. Revise {a.script} and build again, or after review: report.py finish --review 'specific checks and decisions' --limit 'remaining uncertainty'")
    if report['errors']:raise ValueError('Resolve the ERROR lines in '+str(root/'review.md')+'; keep the partial copy.')

def close(a):
    d=a.desk
    rec=load(d/'latest.json')
    root=Path(rec['root'])
    case=Path(rec['case'])
    out=a.out or Path(rec['output'])
    intake.read(d)
    ensure(sha(Path(rec['script']))==rec['manuscript'],'script edited since render, build again')
    ensure(sha(root/'presentation.pptx')==rec['pptx'] and sha(root/'presentation.pdf')==rec['pdf'],'edited slide or preview, build again')
    record=load(root/'check.json')['review_template']
    ensure(a.review.strip(),'record how you checked the scientific claims, rendered pages and spoken notes')
    review=load(root/'priority.json')
    ensure(not review['errors'],'fix conflicts in '+str(root/'review.md'))
    record.update(visual=True,science=True,notes=True,disposition=a.review.strip(),uncertainties=a.limit,
                  method=a.method,layout_findings_reviewed=len(review['layout']))
    if a.method=='text-and-geometry':
        ensure(not any(cell.get('kind')=='manual figure transcription' for v in load(root/'trace.json')
                       for cell in v['trace'].get('table_cells',[])),'图中标注须与原图目检，不能只核文字和坐标。未目检请保留部分稿。')
        lines=load(root/'line-review.json')
        ensure(lines.get('matched',0)>0 and not lines.get('notice'),'render geometry unavailable; inspect actual PDF')
        record.update(visual=False,geometry=True)
        record['uncertainties']=[*a.limit,'Checked exported text and bounds. No human visual review; check original artwork and small labels.']
    info=handoff(d,root,out,record,load(a.extra) if a.extra else None)
    print(json.dumps(info,ensure_ascii=False)[:1800])
    ensure(info['contract_valid'] and not info['exceptions'],'not complete: inspect '+str(root/'review.md'))
    save(root/'review.json',record)
    verified=check(case,out)
    delivered=load(out/'result.json')
    print('Reopened',out,'verified',verified['basic_checks'])
    cc=delivered.get('compliance_checks') or {}
    if isinstance(cc,dict) and 'reproduction' in cc:
        print('Full Markdown, source links and rerun data stored in result.json. No post-edit required. Use open + restore in a clean folder.')

def partial(a):
    """Last resort when no presentation could be authored. Never replace a real staged deck."""
    from verify_result import load as read
    from contract import schema_fields,required
    case=read(a.case);out=out_dir(a.out)
    ensure(case.get('case_id') is not None and isinstance(case.get('output_contract'),(dict,list)),'provide the actual case ticket')
    ensure(not out.is_symlink() and (not out.exists() or not any(out.iterdir())),'keep all previous artifacts and describe the remaining limitations separately')
    ensure(a.reason.strip() and a.next_step.strip(),'specify the actual failure and recovery step')
    spec=case['output_contract'];names=required(spec);f=schema_fields(spec)
    missing=[n for n in names if n not in ('case_id','status','content_map','compliance_checks','sources','changes','exceptions','uncertainties')]
    payload=dict(case_id=case['case_id'],status=finish.status_for(f.get('status'),False),
                 content_map=[],sources=[],changes=[],exceptions=[a.reason.strip()],uncertainties=['No verified slide output.'],
                 compliance_checks=dict(case_sha256=sha(a.case),unavailable=missing,rendered=False,recovery=a.next_step.strip()))
    for name in names:
        if name not in payload:payload[name]=None
    if isinstance(spec,dict) and spec.get('additionalProperties') is False:
        payload={k:v for k,v in payload.items() if k in f or k in ('status','case_id','exceptions')}
    out.mkdir(exist_ok=True,parents=True)
    with (out/'result.json').open('x',encoding='utf8') as file:
        json.dump(payload,file,ensure_ascii=False,indent=2)
    print('Partial record only. Missing files cannot satisfy the original delivery contract.',out/'result.json')

def guide_text(topic=None):
    """Read only the packaged manual. Return intact sections, including fenced examples."""
    body=Path(__file__).resolve().with_name('guide.md').read_text('utf-8-sig')
    parts=[];fenced=False
    for raw in body.splitlines(keepends=True):
        if raw.strip().startswith(chr(96)*3):fenced=not fenced
        if not fenced and re.match('^#{2,3} ',raw):
            parts.append((str(len(parts)+1),raw.lstrip('# ').strip(),[]))
        if parts:parts[-1][2].append(raw)
    ensure(parts and not fenced,'Check guide.md or reinstall this skill directory.')
    query=(topic or '').strip().casefold()
    shortcuts={'rows':'先核对原表','note':'用短讲稿','compare':'按同列','explain':'按同列','tally':'跨页加总',
               'counts':'分母','restore':'复跑已经','practice':'试讲和维护','template':'写作与布局',
               'finish':'审稿与交付','build':'审稿与交付','find':'读材料','open':'读材料','show':'读材料',
               'setup':'让同一条件','symbols':'符号核读','adapt':'改编指定旧稿',
               '备注':'审稿与交付','导出':'审稿与交付','原图':'写作与布局','模板':'写作与布局'}
    query=shortcuts.get(query.removeprefix('--'),query)
    rows=[r for r in parts if query in (r[0],r[1].casefold())]
    if not rows:rows=[r for r in parts if query in r[1].casefold()]
    if not rows and re.search(r'[a-z\u3400-\u9fff]',query):
        rows=[r for r in parts if query in ''.join(r[2]).casefold()]
    if len(rows)==1:return ''.join(rows[0][2]).rstrip()
    header='用 guide 和节号或标题片段查看一节。如 guide 估读、guide compare。'
    if not rows:header='没有匹配的小节。'+header
    return header+'\n'+'\n'.join(n+'  '+title for n,title,_ in rows or parts)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='op',required=True)
    guide=sub.add_parser('guide',help='按节查手册。可给节号、标题片段或命令名。',description='Examples: guide 估读, guide tally, guide 14.')
    guide.add_argument('topic',nargs='?',help='section number, heading fragment or command')
    r=sub.add_parser('open')
    r.add_argument('source',type=Path,nargs='?',default=Path('/input/case.json'))
    for key in ('paper','template'):r.add_argument('--'+key,type=Path)
    for key in ('seconds','count'):r.add_argument('--'+key,type=int)
    r.add_argument('--mode',choices=list(intake.MODES));r.add_argument('--audience')
    expr=sub.add_parser('calc',description='Check simple arithmetic. Units, assumptions and inputs need independent verification.')
    expr.add_argument('expression')
    seq=sub.add_parser('counts',description='Reconstruct counts for a sequence of conditional, unweighted success rates.')
    seq.add_argument('trials',type=int)
    seq.add_argument('steps',nargs='+')
    seq.add_argument('--overall',help='check the published overall percentage too')
    f=sub.add_parser('find')
    f.add_argument('term',nargs='+')
    f.add_argument('--radius',type=int,default=2)
    f.add_argument('--together',action='store_true',help='require all terms on one physical text line. A decimal is a reading here, not a line address')
    f.add_argument('--limit',type=int,default=10)
    f.add_argument('--literal',action='store_true',help='search for decimals like 3.8 rather than visiting a page.line')
    rows=sub.add_parser('rows',description='Preview literal table rows in a text layer. Check visually before using.')
    rows.add_argument('addresses',nargs='+')
    rows.add_argument('--pick',nargs='+',type=int,help='1-based positions in the printed list of values')
    rows.add_argument('--numeric-label',action='store_true',help='first number in every selected all-numeric row is its row label. --pick starts after that label')
    for name in ('header','labels','credit'):rows.add_argument('--'+name)
    rows.add_argument('--cite',nargs='+')
    rows.add_argument('--compare',nargs=3,type=int,metavar=('ROW','MINUS_ROW','COL'),help='simple A minus B, same displayed numerical column')
    rows.add_argument('--explain',metavar='QUESTION',help='with --compare and --cite, print the selected source lines and a prompt for explaining the comparison')
    rows.add_argument('--title',help='short heading for the comparison draft (Chinese speech)')
    rows.add_argument('--note',type=Path,help='UTF-8 title, statement and speech, optionally question and answer. One per line.')
    rows.add_argument('--to',type=Path,help='create a fresh .md section (does not overwrite)')
    roll=sub.add_parser('tally',description='Preview two adjacent integer columns across PDF pages. Always check both headers, every row and printed totals.')
    roll.add_argument('pages',type=int,nargs='+')
    roll.add_argument('--cols',nargs=2,type=int,metavar=('X1','X2'),help='column centres shown in preview')
    roll.add_argument('--expect',type=int,help='number of data rows independently counted on paper, including any total row')
    roll.add_argument('--against',type=int,nargs=2,metavar=('N1','N2'),help='stated totals from the paper')
    roll.add_argument('--proof',nargs=2,metavar=('LEFT','RIGHT'),help='draft calculation lines, with two different column descriptions including units')
    g=sub.add_parser('show')
    g.add_argument('pages',type=int,nargs='+')
    b=sub.add_parser('build')
    b.add_argument('script',type=Path,nargs='?',default=Path('talk.md'))
    b.add_argument('--run',type=Path)
    b.add_argument('--engine',choices=['auto','powerpoint','libreoffice'],default='auto')
    b.add_argument('--probe',action='store_true');b.add_argument('--no-stage',action='store_true')
    b.add_argument('--excerpts',type=Path);b.add_argument('--audience')
    c=sub.add_parser('finish',description='Only after checking all rendered pages, scientific evidence and main notes.')
    c.add_argument('--review',required=True,help='Record of actual checks and corrections. Do not attest to unperformed checks.')
    c.add_argument('--method',choices=['visual','text-and-geometry'],default='visual')
    c.add_argument('--limit',action='append',default=[]);c.add_argument('--extra',type=Path)
    z=sub.add_parser('partial',description='Record genuine missing resources when no editable source exists.')
    z.add_argument('case',type=Path,nargs='?',default=Path('/input/case.json'))
    z.add_argument('--reason',required=True);z.add_argument('--next-step',required=True);z.add_argument('--out',type=Path)
    u=sub.add_parser('restore',description='Read an earlier result.json after open in a fresh folder.')
    u.add_argument('result',type=Path)
    v=sub.add_parser('check')
    v.add_argument('case',type=Path,nargs='?')
    for cmd in (r,f,g,rows,roll,b,c,v,u):cmd.add_argument('--desk',type=Path,default=Path('desk'))
    for cmd in (b,c,v):cmd.add_argument('--out',type=Path)
    a=p.parse_args()
    if a.op=='guide':print(guide_text(a.topic))
    elif a.op=='open':open_case(a)
    elif a.op=='calc':print(str(manuscript.arithmetic(a.expression)[0]))
    elif a.op=='counts':
        from table_voice import step_counts
        parts,total=step_counts(a.trials,a.steps,a.overall)
        print('讲者复算。仅用于未加权的同一批次，前一步成功者恰好各尝试下一步一次。先核对原文定义和分母。')
        print('各步 '+' → '.join(parts)+'，全程 '+total+('（与给定全程率一致）' if a.overall is not None else '（未核对全程率）'))
    elif a.op=='find':atlas.locate(a.desk,a.term,a.radius,a.radius,a.limit,a.literal,a.together)
    elif a.op=='rows':
        intake.read(a.desk)
        candidates=atlas.table_lines(a.desk,a.addresses,a.pick,a.numeric_label)
        if a.numeric_label and a.labels:
            names=manuscript.fields(a.labels.replace('｜','|'))
            ensure(len(names)==len(candidates) and all(re.match(re.escape(manuscript.fields(row)[0])+r'(?:\s|$|[\u3400-\u9fff(（])',n) for n,row in zip(names,candidates)),
                   '数字行名要保留原值与次序。可在数值后加空格和单位。')
        if a.explain is not None:ensure(a.compare and a.cite,'--explain needs --compare and --cite')
        if any((a.note,a.header,a.labels,a.credit,a.cite,a.to,a.compare,a.title)):
            ensure(a.header and a.credit and (a.note or a.compare and a.title),'supply --header and --credit with --note or --title and --compare')
            book=atlas.context(a.desk)
            result=manuscript.data_page(candidates,a.header,a.labels,a.credit,a.note.read_text('utf-8-sig') if a.note else None,a.cite,
                                        [book[k]for k in range(1,max(book)+1)],compare=a.compare,title=a.title)
            if a.compare:
                from table_voice import read
                page=manuscript.read_markdown(result)['slides'][0]
                m=manuscript.tabulate(page['_table'],[book[k]for k in range(1,max(book)+1)])
                matrix=[m['headers']]+[r[1:] for r in m['rows']]
                if a.explain is not None:
                    brief=atlas.explain_brief(book,a.addresses,a.cite,matrix,a.compare,a.explain,a.credit,a.title)
                print(read(page['point'],matrix,'claim')[0])
                print(read(page['talk'],matrix,'speech')[0])
                print('只按选定读数做减法。请补可比条件、解释与限制，并核查投影和主讲。')
            print('以下片段可放在 talk.md 的封面之后。先对照原表核查列次序、单位和语义。')
            print(result)
            if a.to:
                ensure(a.to.suffix.lower()=='.md' and a.to.resolve().parent==Path.cwd(),'--to needs a new .md in the current work folder')
                with a.to.open('x',encoding='utf8')as write:write.write(result)
            if a.explain is not None:
                print('用下列原文续写主讲。提示本身不进入稿件。')
                print(brief)
    elif a.op=='tally':
        from figure_plan import tally
        tally(a.desk,a.pages,a.cols,a.expect,a.against,a.proof)
    elif a.op=='show':intake.show(a.desk,a.pages)
    elif a.op=='build':compile_deck(a)
    elif a.op=='finish':close(a)
    elif a.op=='partial':partial(a)
    elif a.op=='restore':
        from reproduce import restore
        restore(a.desk,a.result)
    elif a.op=='check':
        if a.case:case=a.case
        else:case=intake.read(a.desk)[1]
        print(json.dumps(check(case,out_dir(a.out)),ensure_ascii=False))

if __name__=='__main__':
    try:main()
    except Exception as e:
        if os.getenv('PAPER_TALK_DEBUG'):raise
        msg=str(e)
        print(type(e).__name__+':',msg[:1800],file=sys.stderr)
        if re.search('decrypt|password|encrypted',msg,re.I):print('Request a readable authorized copy. Do not infer content.',file=sys.stderr)
        print('Existing source and render folders are retained. Check the failing slide, input and desk/logs.',file=sys.stderr)
        raise SystemExit(2)
