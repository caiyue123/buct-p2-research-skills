"""Make a local case from a single paper; preserve supplied case files verbatim."""
from pathlib import Path
from contextlib import redirect_stdout
import argparse, logging, re, os, subprocess, tempfile, json, sys, math
from slide_guard import bbox_xml
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.util import Inches
import flow
from deck import save,load,ensure,sha,extract
from composition import frames

MODES={
 'conference':('学术会议同行','交代题名、背景和研究目的，按原文介绍思路与方法。结果页比较同一条件下的证据，讨论解释及例外。'),
 'competition':('跨学科评委','按评审要求交代研究背景、目标和方案。用实测结果逐项对照目标，分清已有工作和本项目贡献。'),
 'course':('课程答辩教师与同学','交代课题依据，解释方法选择和验证结果，讨论误差。分清作者工作与本人分析。'),
 'seminar':('课题组成员','先介绍文献和研究背景，再按研究思路讲实验及结果。讨论结论和关键对照，注明哪些是汇报者建议。')}
# A suggestion for writing and colour only. Explicit author and ticket limits win.
FOCUS={
 'conference':'学术会议　先讲需解决的问题。把决定主结论的对照放在同一页，交代改变的条件、效应大小和适用范围。',
 'seminar':'组会导读　从一个难以解释的结果出发，复原比较双方各经历了什么。再说明哪个实验可以区分剩下的解释。',
 'competition':'竞赛展示　说明需求和判据。列出谁实际做了什么、谁测过效果。把原作者的结果、参赛者的工作和下一步计划分开。',
 'course':'课堂报告　先用一个例子教会听众读图，再用同样的读法解释全组结果。让学生在图上指出依据，算一次或作一次判断。'}
_OCCASION=[
 ('competition',r'竞赛|比赛|路演|赛场|(?<![a-z])(?:pitch(?: deck)?|competition|contest|hackathon)(?![a-z])'),
 ('course',r'课堂|课程|结课|答辩|教学汇报|(?<![a-z])(?:classroom|class (?:presentation|talk|report|project)|defen[cs]e|course(?! of\b)|lecture)(?![a-z])'),
 ('seminar',r'组会|研讨|读书会|文献汇报|文献导读|论文导读|(?<![a-z])(?:seminar|journal club|(?:lab|group|research) meeting)(?![a-z])'),
 ('conference',r'会议|学术大会|年会|(?<![a-z])(?:conference|symposium|congress|keynote)(?![a-z])')]
def resolve_mode(text):
    # Earlier signals belong to audience and the main request. References to
    # the paper or examples later in the brief should not change the occasion.
    for line in re.split(r'[。！？\n]|[.!?]\s+',text):
        matches=[]
        for key,pattern in _OCCASION:
            for m in re.finditer(pattern,line,re.I):
                if re.search(r'(?i)(?:不要|不是|不按|勿用|并非|改掉|避免)[^，,。]{0,5}$|'
                             r'\b(?:not|avoid)\s+(?:(?:a|an|the)\s+)?(?:\w+\s+){0,2}$',line[:m.start()]):continue
                if re.match(r'论文|发表|上发表|(?:\s+(?:paper|article|proceedings|dataset|detection|results|between))\b',line[m.end():],re.I):continue
                matches.append((m.start(),key))
        if matches:return min(matches)[1]
    if '评委' in text:return 'competition'
    if '课题组' in text:return 'seminar'
    return 'conference'

def requested_mode(case,limits,brief):
    from materials import bundles,key,walk,SCOPES
    labels=[]
    for _,obj,kind in bundles(case,load(case)):
        if kind!='job':continue
        for path,scope in walk(obj):
            if path and any(key(k) not in SCOPES for k in path.split('.')):continue
            for name,value in scope.items():
                if key(name) in {'mode','occasion','presentation_type','report_type','event_type'} and isinstance(value,str):
                    label=value.strip().casefold()
                    if label in MODES:labels.append(label)
    if len(set(labels))==1:return labels[0]
    return resolve_mode(' '.join(str(x[2]) for x in limits if x[0]=='audience')+'\n'+brief[:320])

def relative(p,d):
    try:return Path(os.path.relpath(Path(p).resolve(),d.resolve())).as_posix()
    except ValueError:return str(Path(p).resolve())

def standalone(doc,d,mode,template,audience,seconds,count):
    """No user-created job ticket needed. Never replace a missing required template."""
    ensure(doc.is_file() and doc.suffix.lower() in ('.pdf','.txt','.md'),'provide PDF or UTF-8 paper text')
    if template is None:
        template=d/'wide.pptx'
        p=Presentation()
        p.slide_width=Inches(13+1/3)
        p.slide_height=Inches(7.5)
        p.core_properties.title='Academic talk'
        p.core_properties.author=''
        p.slide_layouts[6].name='Academic blank'
        # Preserve every XML part. Give repeated, locally generated blank templates a stable identity.
        from io import BytesIO
        from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED
        data=BytesIO();p.save(data)
        with ZipFile(data) as src,ZipFile(template,'x') as dst:
            for name in src.namelist():
                dst.writestr(ZipInfo(name),src.read(name),compress_type=ZIP_DEFLATED)
    ensure(template.is_file(),'missing requested template')
    spec={'case_id':'string','status':{'type':'string','enum':['complete','partial']},
          'editable_source':{'type':'path','value':'presentation.pptx'},
          'export_artifact':{'type':'path','value':'presentation.pdf'},
          'content_map':'array','compliance_checks':'object','exceptions':'array','uncertainties':'array'}
    case=dict(case_id='local-'+sha(doc)[:12],paper=relative(doc,d),template=relative(template,d),
              audience=audience or MODES[mode][0],output_contract=dict(type='object',properties=spec,
                required=list(spec),additionalProperties=False))
    if count is not None:
        ensure(count>0,'count must be positive')
        case['count']=count
    if seconds is not None:
        ensure(seconds>0,'seconds must be positive')
        case['seconds_limit']=seconds
    save(d/'local.json',case)
    return d/'local.json'

def read(d):
    info=load(d/'job.json')
    ticket=(d/info['case']).resolve()
    ensure(sha(ticket)==info['ticket_hash'],'changed case, scan again')
    inputs={k:(d/path).resolve() for k,path in info.get('paths',{}).items()}
    q,p,t=flow.job(ticket,inputs)
    ensure(q.get('attachments',{})==info.get('attachments',{}),'changed work order or material manifest; re-open the case')
    ensure(sha(p)==info['paper_hash'] and sha(t)==info['template_hash'] and
           q.get('task_sha256')==info.get('task_hash'),'changed input, scan again')
    return info,ticket,p,t

def route_layouts(choices,brief):
    """Honor named, unambiguous cover/body layouts in the brief. Do not infer from position."""
    if not brief:return {}
    matches={}
    for item in choices:
        name=item['name'].strip()
        if not name or len(name)<2:continue
        if not re.search('[“「‘"\']'+re.escape(name)+'[”」’"\']',brief,re.I):continue
        match=re.search(r'(?P<where>正文|内容页|主体|封面|首页|cover|content|body|title slide)[^。\n，,;；“"「]{0,28}[“「‘"\']'+re.escape(name)+r'[”」’"\']',brief,re.I)
        if not match or re.search(r'不(?:用|要|得)|避免|禁用|勿|avoid|not\b',match[0],re.I):continue
        kind='cover' if re.fullmatch(r'封面|首页|cover|title slide',match['where'],re.I) else 'body'
        matches.setdefault(kind,[]).append(item['layout'])
    return {k:v[0] for k,v in matches.items() if len(v)==1}

def open_desk(source,d,*,mode=None,template=None,audience=None,seconds=None,count=None,paper=None,no_previews=False):
    local=source.suffix.lower()!='.json'
    if not local:ensure(not any(x is not None for x in (audience,seconds,count)),
                        'case supplied: use its audience and limits unchanged')
    if local:ensure(paper is None,'single document already specified')
    chosen={} if local else dict(paper=paper,template=template)
    ensure(not d.exists() or d.is_dir() and not any(d.iterdir()),
           'use an empty desk. To retain an earlier scan, pass --desk desk2 to open, show and podium.py')
    d.mkdir(exist_ok=True,parents=True)
    case=standalone(source,d,mode or 'conference',template,audience,seconds,count) if local else source
    ticket,p,t=flow.job(case,chosen)
    from materials import brief as read_brief
    brief=read_brief(case)
    mode=mode or requested_mode(case,ticket['limits'],brief)
    scan=d/'scan'
    with (d/'scan.log').open('w',encoding='utf-8') as log,redirect_stdout(log):
        flow.start(case,scan,chosen)
    pages=flow.lines_of(p)
    ensure(any(pages),'no readable text: use verified OCR with physical page IDs or report missing evidence')
    index=load(scan/'index.json')
    # Compact navigation list for figure, table, section & appendix candidates.
    locator=re.compile(r'^(?:fig(?:ure)?\.?|tab(?:le)?\.?|图|表)\s*[\dSIVX]+|^(?:\d+(?:[.]\d+)*[. ]\s*)?(?:abstract|conclusion|discussion|method|limitation|supplement|appendix|摘要|讨论|结论|方法|附录|局限)',re.I)
    from experiment_plan import EXHIBIT
    with (d/'find.txt').open('w',encoding='utf8') as dest:
        for i,page in enumerate(pages,1):
            for j,s in enumerate(page,1):
                if EXHIBIT.match(s) or locator.search(re.sub(r'(?i)^t +able','Table',s)):print(f'{i}.{j}',s[:150],file=dest)
    from reading import reading,protocol_cues,protocol_report,suspicious_text,print_risks
    alerts=print_risks(suspicious_text(pages))
    cues=protocol_cues(pages)
    save(d/'conditions.json',cues)
    trace=reading(pages,brief)
    if cues:trace=protocol_report(cues)+'\n\n'+trace
    if alerts:trace=alerts+'\n\n'+trace
    (d/'evidence.txt').write_text(trace,encoding='utf8')
    print(trace[:760])
    candidates=frames(t)
    if local and template is None:candidates.sort(key=lambda c:c['layout']!=6)
    save(d/'layouts.json',candidates)
    ensure(candidates,'no safe content layout found, inspect scan/index.json and use Book or manual plan')
    b=dict(mode=mode,case=relative(case,d),ticket_hash=sha(case),paper_hash=sha(p),template_hash=sha(t),
           task_hash=ticket.get('task_sha256'),local=local,generated_template=local and template is None)
    b['attachments']=ticket.get('attachments',{})
    b['paths']=dict(paper=relative(p,d),template=relative(t,d))
    preferred=route_layouts(candidates,brief)
    if preferred:
        b['layout_choices']=preferred
        print('Named layouts in the brief',preferred,'verify before drafting. Override via layout=, cover_layout=.')
    # Line numbers are local to a particular extraction, even for identical file bytes.
    import hashlib
    reader='text (UTF-8)'
    if p.suffix.lower()=='.pdf':
        try:
            from pypdf import PdfReader
            import pypdf
            reader='pypdf '+getattr(pypdf,'__version__','unknown')
        except ImportError:
            try:import pymupdf as fitz
            except ImportError:import fitz
            reader='PyMuPDF '+str(getattr(fitz,'VersionBind','unknown'))
    b['reader']=reader
    empty=[i for i,page in enumerate(pages,1) if len(''.join(page).strip())<40]
    if p.suffix.lower()=='.pdf':
        from slide_guard import poppler,pdf_package
        try:render_backend='Poppler' if poppler()else 'PyMuPDF '+str(pdf_package().VersionBind)
        except (AttributeError,ValueError,ImportError):render_backend='unavailable'
        b.update(physical_pages=len(pages),low_text_pages=empty,source_view=render_backend)
    b['lines_sha256']=hashlib.sha256((scan/'lines.txt').read_text('utf8').encode('utf8')).hexdigest()
    save(d/'job.json',b)
    if p.suffix.lower()=='.pdf' and not no_previews:
        try:
            from figure_plan import preview_regions
            preview_regions(p,pages,d,b['paper_hash'])
        except Exception as exc:
            print('Optional preview unavailable. Use show to inspect physical pages.',type(exc).__name__)
    print(ticket['case_id'],mode,MODES[mode][1])
    print('Limits',ticket['limits'],'required',ticket['required'],'read manually',ticket['manual'])
    print(reader,len(pages),'pages. Inspect low-text pages:',empty)
    print('Canvas',index['size'],'content layout suggestions:',[(c['layout'],c['name'],c['title_slot']) for c in candidates[:4]])
    if candidates[0]['check_background']:print('Check master artwork/contrast on a rendered page.')
    print('Read task,',d/'find.txt',scan/'lines.txt',scan/'definitions.json','and inspect cited pages with show.')
    print('Author slides in talk.json, then run podium.py talk.json run1 --desk',d,
          '(add --export only for the built-in renderer). Use --probe to check the manuscript first.')
    return case

def source_page(p,n):
    """Page image at two pixels per PDF point. No annotations inside the original."""
    from slide_guard import poppler,local_pixels,local_boxes
    if not poppler():
        tree=local_boxes(p,n)
        words=[[w.text or '',*[float(w.get(k))for k in ['xMin','yMin','xMax','yMax']]] for w in tree.findall('.//{*}word')]
        print('PyMuPDF page view. Verify the selected figure boundary visually.')
        return local_pixels(p,n,scale=2),words
    with tempfile.TemporaryDirectory() as td:
        dest=Path(td)/'source'
        args=['-f',str(n),'-l',str(n)]
        subprocess.run(['pdftoppm',*args,'-r','144','-singlefile','-png',str(p),str(dest)],check=True,timeout=50)
        with Image.open(dest.with_suffix('.png')) as im:page=im.convert('RGB')
        data=subprocess.run(['pdftotext',*args,'-bbox',str(p),'-'],check=True,capture_output=True,timeout=25)
        root=bbox_xml(data.stdout)
        words=[]
        for w in root.findall('.//{*}word'):
            a,b,c,e=[float(w.get(m)) for m in ['xMin','yMin','xMax','yMax']]
            words.append([w.text or '',a,b,c,e])
    return page,words

def show(d,nums):
    info,case,p,t=read(d)
    ensure(p.suffix.lower()=='.pdf','show requires PDF')
    for n in nums:
        ensure(n>0,'physical pages start at 1')
        page,words=source_page(p,n)
        w,h=page.size
        dst=Image.new('RGB',(w+66,h+55),'#e3edf3')
        dst.paste(page,(0,0))
        brush=ImageDraw.Draw(dst)
        try:font=ImageFont.load_default(size=18)
        except TypeError:font=ImageFont.load_default()
        for pos in range(0,w,50):
            brush.line((pos,h,pos,h+10),fill='#164667',width=2)
            if pos%100==0:brush.text((pos,h+14),str(pos//2),font=font,fill='#164667')
        for pos in range(0,h,50):
            brush.line((w,pos,w+10,pos),fill='#164667',width=2)
            if pos%100==0:brush.text((w+14,pos),str(pos//2),font=font,fill='#164667')
        dst.save(d/f'p{n}.png')
        save(d/f'p{n}.view.json',dict(page=n,paper_sha256=info['paper_hash'],view_sha256=sha(d/f'p{n}.png')))
        with (d/f'p{n}.tsv').open('w',encoding='utf8') as f:
            for row in words:print(*row,sep='\t',file=f)
        print(d/f'p{n}.png',w/2,h/2,'pt. Right/bottom rulers in pt. TSV fields: text x0 y0 x1 y1.')
        print('Caption anchors:',[(w[0],round(w[1]),round(w[2])) for w in words if re.fullmatch(r'(?i)fig(?:ure)?\.?|table|表|图',w[0])][:15])

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest='cmd',required=True)
    a=sub.add_parser('open')
    a.add_argument('source',type=Path)
    a.add_argument('--template',type=Path)
    a.add_argument('--paper',type=Path)
    a.add_argument('--no-previews',action='store_true')
    a.add_argument('--audience')
    a.add_argument('--mode',choices=list(MODES))
    for k in ('seconds','count'):a.add_argument('--'+k,type=int)
    b=sub.add_parser('show')
    b.add_argument('pages',type=int,nargs='+')
    for s in (a,b):s.add_argument('--desk',type=Path,default=Path('desk'))
    opt=vars(ap.parse_args())
    cmd,d=opt.pop('cmd'),opt.pop('desk')
    try:
        if cmd=='open':open_desk(d=d,**opt)
        else:show(d,opt['pages'])
    except Exception as exc:
        print(type(exc).__name__,str(exc)[:650],file=sys.stderr)
        if 'decrypt' in str(exc).lower() or 'password' in str(exc).lower():
            print('Obtain a readable, authorized copy. Keep missing evidence explicit.',file=sys.stderr)
        raise SystemExit(2)
