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
def resolve_mode(text):
    for key,pattern in [('competition','竞赛|比赛|路演|pitch|competition'),('course','课程|结课|defen[cs]e|course'),
                        ('conference','会议|学术报告|conference|symposium'),('seminar','组会|研讨|读书会|seminar|journal club'),
                        ('course','答辩'),('competition','评委')]:
        if re.search(pattern,text,re.I):return key
    return 'conference'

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
        p.save(str(template))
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
    ensure(sha(p)==info['paper_hash'] and sha(t)==info['template_hash'] and
           q.get('task_sha256')==info.get('task_hash'),'changed input, scan again')
    return info,ticket,p,t

def open_desk(source,d,*,mode=None,template=None,audience=None,seconds=None,count=None,paper=None):
    local=source.suffix.lower()!='.json'
    if not local:ensure(not any(x is not None for x in (audience,seconds,count)),
                        'case supplied: use its audience and limits unchanged')
    if local:ensure(paper is None,'single document already specified')
    chosen={} if local else dict(paper=paper,template=template)
    d.mkdir(exist_ok=False,parents=True)
    case=standalone(source,d,mode or 'conference',template,audience,seconds,count) if local else source
    ticket,p,t=flow.job(case,chosen)
    brief=case.with_name('task.md')
    brief=brief.read_text('utf-8-sig') if brief.is_file() else ''
    mode=mode or resolve_mode(' '.join(str(x[2]) for x in ticket['limits'] if x[0]=='audience')+' '+brief[:240])
    scan=d/'scan'
    with (d/'scan.log').open('w',encoding='utf-8') as log,redirect_stdout(log):
        flow.start(case,scan,chosen)
    pages=flow.lines_of(p)
    ensure(any(pages),'no readable text: use verified OCR with physical page IDs or report missing evidence')
    index=load(scan/'index.json')
    # Compact navigation list for figure, table, section & appendix candidates.
    locator=re.compile(r'^(?:fig(?:ure)?\.?|tab(?:le)?\.?|图|表)\s*[\dSIVX]+|^(?:\d+(?:[.]\d+)*[. ]\s*)?(?:abstract|conclusion|discussion|method|limitation|supplement|appendix|摘要|讨论|结论|方法|附录|局限)',re.I)
    with (d/'find.txt').open('w',encoding='utf8') as dest:
        for i,page in enumerate(pages,1):
            for j,s in enumerate(page,1):
                if locator.search(re.sub(r'(?i)^t +able','Table',s)):print(f'{i}.{j}',s[:150],file=dest)
    from reading import reading,protocol_cues,protocol_report
    cues=protocol_cues(pages)
    save(d/'conditions.json',cues)
    trace=reading(pages,brief)
    if cues:trace=protocol_report(cues)+'\n\n'+trace
    (d/'evidence.txt').write_text(trace,encoding='utf8')
    print(trace[:760])
    candidates=frames(t)
    if local and template is None:candidates.sort(key=lambda c:c['layout']!=6)
    save(d/'layouts.json',candidates)
    ensure(candidates,'no safe content layout found, inspect scan/index.json and use Book or manual plan')
    b=dict(mode=mode,case=relative(case,d),ticket_hash=sha(case),paper_hash=sha(p),template_hash=sha(t),
           task_hash=ticket.get('task_sha256'),local=local,generated_template=local and template is None)
    b['paths']=dict(paper=relative(p,d),template=relative(t,d))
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
    b['lines_sha256']=hashlib.sha256((scan/'lines.txt').read_text('utf8').encode('utf8')).hexdigest()
    save(d/'job.json',b)
    print(ticket['case_id'],mode,MODES[mode][1])
    print('Limits',ticket['limits'],'required',ticket['required'],'read manually',ticket['manual'])
    empty=[i for i,page in enumerate(pages,1) if len(''.join(page))<40]
    print(reader,len(pages),'pages. Inspect low-text pages:',empty)
    print('Canvas',index['size'],'content layout suggestions:',[(c['layout'],c['name'],c['title_slot']) for c in candidates[:4]])
    if candidates[0]['check_background']:print('Check master artwork/contrast on a rendered page.')
    print('Read task,',d/'find.txt',scan/'lines.txt',scan/'definitions.json','and inspect cited pages with show.')
    return case

def source_page(p,n):
    """Page image at two pixels per PDF point. No annotations inside the original."""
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
