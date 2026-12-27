"""Portable read-back and local restoration. Only restore the inert, line-based Markdown path.
Replaying never transfers approval and never executes bundled instructions."""
from pathlib import Path
from importlib import metadata
from functools import lru_cache
import hashlib,json,os,platform,re,subprocess,shutil,sys
from zipfile import ZipFile
from deck import load,sha,save,ensure,norm

def seal(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

@lru_cache(maxsize=1)
def tools():
    data=dict(platform=platform.system(),python=platform.python_version())
    for k in ['python-pptx','pypdf','Pillow','pypdfium2','PyMuPDF','lxml']:
        try:data[k]=metadata.version(k)
        except metadata.PackageNotFoundError:pass
    if shutil.which('pdftotext'):
        try:
            s=subprocess.run(['pdftotext','-v'],timeout=4,capture_output=True)
            data['poppler']=(s.stderr+s.stdout).decode('utf8','replace').splitlines()[0][:100]
        except (OSError,subprocess.SubprocessError,IndexError):pass
    data['code_sha256']=seal({v.name:sha(v) for v in sorted(Path(__file__).parent.glob('*.py'))})
    return data

def parts(p):
    with ZipFile(p) as z:
        return {k:hashlib.sha256(z.read(k)).hexdigest() for k in z.namelist()
                if k.startswith(('ppt/slideMasters/','ppt/slideLayouts/','ppt/theme/')) and k.endswith(('.xml','.rels'))}

def totals(pages):
    native=[x for p in pages for x in p['shapes']]
    return dict(editable_text_frames=sum(bool(o.get('text')) for o in native),
                tables=sum(bool(x.get('table')) for x in native),
                table_cells=sum(len(row) for o in native for row in o.get('table',[]) if isinstance(row,list)),
                pictures=sum('PICTURE' in x.get('type','') for x in native),
                notes_pages=sum(bool(x.get('notes','').strip()) for x in pages),
                hidden=[i for i,x in enumerate(pages,1) if x.get('hidden')])

def index(excerpts,rows):
    # Avoid duplicating selected quotations. Physical line ids can differ between reader versions.
    available={}
    for i,page in enumerate(rows):
        for j,ref in enumerate(page['sources']):
            available.setdefault((ref.get('page'),ref.get('quote')),[i+1,j+1])
    lookup={};extra={}
    for address,s in excerpts['quotes'].items():
        pos=available.get((int(address.split('.')[0]),s))
        if pos:lookup[address]=pos
        else:extra[address]=s
    return dict(paper_hash=excerpts['paper_hash'],links=lookup,other=extra,figures=excerpts.get('figures',{}))

def record(run,plan,result,audit,base):
    cc=result['compliance_checks']
    if not cc.get('export_pair_verified'):return
    a=parts(base/plan['template']);b=parts(run/'presentation.pptx')
    links=[k for k in a if b.get(k)!=a[k]]
    x=dict(software=tools(),native=totals(audit['slides']),
           template=dict(original_parts=len(a),same_bytes=len(a)-len(links),different_serialization=links),
           sources=sum(len(p['sources']) for p in result['content_map']),
           backup_pages=[p['slide'] for p in result['content_map'] if p.get('talk',{}).get('qa')],
           main_estimate_s=round(sum(p.get('talk',{}).get('estimated_speech_s',0) for p in result['content_map']),1))
    if (run/'bounds.json').is_file():
        y=load(run/'bounds.json')
        x['office']=dict(fonts=y.get('fonts'),bounds_review=y.get('review',[])[:35])
    if (run/'line-review.json').is_file():
        y=load(run/'line-review.json')
        x['rendered_text']={k:y[k] for k in ('eligible','matched','notice') if k in y}
        x['rendered_text'].update(flags=len(y.get('flags',[])),unmatched=len(y.get('unmatched',[])))
    cc['readback']=x
    f=run/'source.md'
    revision=cc.get('brief',{}).get('revision') or {}
    lid=run/'excerpts.json'
    if not (f.is_file() and lid.is_file() and sha(f)==revision.get('manuscript') and f.stat().st_size<=200000):return
    s=f.read_bytes().decode('utf8')
    # The authored Markdown is a work product. It contains no compiled Python or binary inputs.
    meta=dict(format='paper-talk/markdown-1',manuscript_utf8=s,manuscript_sha256=sha(f),
              paper_sha256=revision['source'],template_sha256=cc['template_sha256'],
              audience=cc['audience'],mode=cc['brief']['mode'],selections=index(load(lid),result['content_map']))
    if revision.get('starting_deck'):meta['starting_deck']=revision['starting_deck']
    cc['reproduction']=dict(meta,record_sha256=seal(meta))

def unpack(meta,rows):
    ensure(meta.get('format')=='paper-talk/markdown-1','missing portable Markdown record')
    ensure(meta.get('record_sha256')==seal({k:v for k,v in meta.items() if k!='record_sha256'}),'replay record changed')
    src=meta['manuscript_utf8'].encode('utf8')
    ensure(hashlib.sha256(src).hexdigest()==meta['manuscript_sha256'],'changed manuscript')
    idx=meta['selections'];quotes=dict(idx['other'])
    ensure(idx['paper_hash']==meta['paper_sha256'],'conflicting replay paper')
    for addr,(i,j) in idx['links'].items():
        ensure(1<=i<=len(rows) and 1<=j<=len(rows[i-1].get('sources',[])),'incomplete replay references')
        r=rows[i-1]['sources'][j-1]
        ensure(str(r['page'])==addr.split('.')[0] and r.get('quote'),'invalid page in replay map')
        quotes[addr]=r['quote']
    return src,dict(quotes=quotes,figures=idx['figures'],paper_hash=idx['paper_hash'])

def check_portable(cc,rows,slides,errors,case_file=None):
    snap=cc.get('readback')
    if isinstance(snap,dict) and 'native' in snap and snap['native']!=totals(slides):errors.append('native object inventory changed')
    meta=cc.get('reproduction')
    if not isinstance(meta,dict) or meta.get('format')!='paper-talk/markdown-1':return
    try:
        unpack(meta,rows)
        from manuscript import replicate
        from table_voice import check_rate_links
        for i,row in enumerate(rows,1):
            check_rate_links((row.get('grounding')or {}).get('rate_matches',[]),row.get('sources',[]))
            for c in (row.get('grounding') or {}).get('derived',[]):
                if c.get('kind')!='speaker arithmetic':continue
                actual=replicate(c['formula'])
                ensure(all(c.get(k)==v for k,v in actual.items()),'changed arithmetic, slide '+str(i))
                ensure(c['source_indices'] and all(type(j) is int and 1<=j<=len(row['sources']) for j in c['source_indices']),'calculation source, slide '+str(i))
        log=cc.get('brief',{}).get('revision',{}).get('starting_deck')
        ensure(meta.get('starting_deck')==log,'changed adaptation record')
        if case_file is not None and not log:
            from contract import ticket
            if cc.get('ticket',{}).get('starting_deck') or any(str(k).endswith('.pptx') for k in (cc.get('ticket',{}).get('attachments')or{})):
                ensure(not ticket(case_file).get('starting_deck'),'missing adaptation record')
        if log:
            from materials import adaptation,source_deck,changed_cells
            from manuscript import read_markdown
            ensure(log['source']==cc['ticket']['starting_deck'],'wrong starting deck')
            if case_file is not None:
                expected=adaptation(case_file,log['source'],read_markdown(meta['manuscript_utf8'].lstrip(chr(65279)))['slides'])
                native=[dict(items=[dict(kind='table',rows=x['table'])for x in s['shapes'] if x.get('table')])for s in slides]
                expected['table_changes']=changed_cells(source_deck(case_file,log['source']),native,expected)
                ensure(log==expected,'recheck starting deck and changed cells')
        ensure(meta['template_sha256']==cc['template_sha256'],'incorrect template in replay')
        ensure(meta['paper_sha256'] in cc['evidence_sha256'],'incorrect source in replay')
        if cc.get('brief',{}).get('revision'):
            ensure(meta['manuscript_sha256']==cc['brief']['revision']['manuscript'],'wrong version of manuscript')
    except (TypeError,ValueError,KeyError,AttributeError,IndexError) as ex:
        errors.append('replay: '+str(ex))

def restore(desk,src):
    from verify_result import load as read_json
    import intake
    d=Path(desk)
    info,case,p,t=intake.read(d)
    result=read_json(src)
    meta=result.get('compliance_checks',{}).get('reproduction') or {}
    script,quotes=unpack(meta,result['content_map'])
    ensure(meta['paper_sha256']==sha(p),'different paper, read it again')
    if meta.get('starting_deck'):
        from contract import ticket
        ensure(meta['starting_deck']['source']==ticket(case).get('starting_deck'),'different starting deck, check changes again')
    if meta['template_sha256']!=sha(t):print('Template has changed. Review all layout names and dimensions.')
    ensure(script and not Path('talk.md').exists() and not Path('original.json').exists(),'use a new folder or protect existing drafts')
    # Confirm all excerpts before creating anything. Do not reuse paths or commands from a prior run.
    from deck import extract
    pages=[norm(x) for x in extract(p)]
    for key,text in quotes['quotes'].items():
        k=int(key.split('.')[0])
        ensure(0<k<=len(pages) and norm(text) and norm(text) in pages[k-1],'re-read '+key+' on the physical page')
    with Path('original.json').open('x',encoding='utf8') as out:json.dump(quotes,out,ensure_ascii=False)
    with Path('talk.md').open('xb') as out:out.write(script)
    print('Restored authored text and source locations, not approval. Review task, audience, layouts, original figures and any symbol checks.')
    import re
    visual=sorted(set(re.findall(r'@(?:图|fig[.]?)\s*(\d+)\.\d+',script.decode('utf-8-sig'),flags=re.I)),key=int)
    if visual:print('Reopen the pages and recheck manually transcribed labels before building. Run show',' '.join(visual))
    print('If unchanged, run report.py build --excerpts original.json in this new workspace. Then review again.')
