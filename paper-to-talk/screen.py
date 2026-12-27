"""Advisory: use the actual PDF line breaks within matched editable PPTX objects."""
from pathlib import Path
import re,subprocess,unicodedata,shutil
from deck import save
from slide_guard import bbox_xml

def clean(t):
    return re.sub(r'[\s\u00ad\u200b\uFEFF]','',unicodedata.normalize('NFKC',t))

LEFT='（《「“〈【〔({['
RIGHT='。！？；：、，）》」”〉】〕)}]!?;:,.'
# Only evaluate boundaries that really occur in the generated PDF.
# Keep 6 月, 15 分钟, 12:30, and unit symbols together. Do not split
# introductory words such as “时间” from a preceding, unrelated slide number.
_TIME=re.compile(r'(?:毫秒|秒钟|分钟|小时|天数|个月|周年|周岁|年(?!级|代|龄)|月(?!度|均)|日(?!常|平均)|时(?!间|期|候|长|空|序)|秒(?!杀)|天(?!气))')
def _measure_break(a,b):
    if not a[-1:].isdigit():return False
    if _TIME.match(b) or re.match(r'^[:：]\d\d(?=\D|$)',b):return True
    if re.match(r'^(?:[kMG]?Pa|[kMG]?Hz|[numkμ]?m[23]?|[μkmun]?g|mL|kg|ms|mV|[km]?s|kN|MJ)(?![A-Za-z])',b):return True
    return False

def review_lines(lines,original=''):
    """Only return issues on *reconstructed text*, not arbitrary words from the PDF."""
    if len(lines)<2:return
    # A shape may contain several paragraphs, each of which may wrap in Office.
    cuts=set();length=0
    for part in original.splitlines()[:-1]:
        length+=len(clean(part));cuts.add(length)
    # Keep an ASCII thousands separator distinct from a Chinese phrase boundary.
    # NFKC applied to the rendered text would otherwise turn both commas into ','.
    digit_cuts=set()
    for mark in re.finditer(r'(?<=[0-9])(?:,(?=[\n\v]?[0-9]{3}(?![0-9]))|[.．](?=[\n\v]?[0-9]))',original):
        digit_cuts.add(len(clean(original[:mark.end()])))
    for i,(a,b) in enumerate(zip(lines,lines[1:]),1):
        if not a or not b:continue
        # Intentional line boundaries (e.g. rows of results) are not automatic wraps.
        offset=sum(len(part) for part in lines[:i])
        if b[0].isdigit() and a[-1].isdigit() and offset in cuts:continue
        reason=None
        # Manual line wrapping by the authoring engine can also separate 6 from 月.
        if offset in digit_cuts and a.endswith((',','.')) and b[0].isdigit():reason='数字在千位分隔符或小数点后断行'
        elif _measure_break(a,b):reason='数值或计量单位断行'
        elif re.search(r'\d(?:%|％|‰|°[CF]|℃)?(?:至|到|–|—|~|～)$',a) and re.match(r'^[+−\-]?\d',b):reason='区间端点断行'
        elif re.search(r'\d(?:%|％|‰|°[CF]|℃)?$',a) and re.match(r'^(?:至|到|–|—|~|～)[+−\-]?\d',b):reason='区间端点断行'
        elif a[-1] in LEFT:reason='开括号留在上行'
        elif b[0] in RIGHT and not (a[-1].isdigit() and b[0]=='.'):reason='下行以标点开头'
        elif (i==len(lines)-1 or offset+len(b) in cuts) and offset not in cuts and re.fullmatch(
                r'[\u3400-\u9fff]{1,2}[。！？；、，：,.!?）”’」】》]*',b):reason='段尾过短，核对断行'
        elif re.search(r'[0-9]$',a) and re.match(r'^(?:[.%‰±]|[0-9]|℃|°[CF]|μg|mg|cm|mm|kg|厘米|毫米|千米|毫秒|微米|千克|毫升|个百分点)',b):reason='数值或计量单位断行'
        if reason:yield dict(issue=reason,after=i,adjacent=[a[-22:],b[:22]])

def overflow(segs,box,text):
    """Look for the whole phrase flowing below its frame. Do not guess from unrelated nearby words."""
    x,y,w,h=box
    lines=[]
    for z in sorted(segs,key=lambda v:(v[1],v[0])):
        if not (x-1.5<(z[0]+z[2])/2<x+w+1.5 and y-1.5<z[1]<y+h+max(40,min(h,96))):continue
        if not lines or z[1]-lines[-1][0][1]>max(1.9,.16*z[3]):lines.append([])
        lines[-1].append(z)
    rows=[(row[0][1],''.join(z[-1] for z in sorted(row)),row[0][3]) for row in lines]
    for k,(cy,line,height) in enumerate(rows):
        if cy>y+h+1.5 or not text.startswith(line):continue
        tail=text
        for mid,part,other in rows[k:]:
            if not tail.startswith(part):
                # A smaller subtitle may be surrounded by two lines of the same overlong title.
                if other<.78*height and mid>y+h:continue
                break
            tail=tail[len(part):]
            if not tail and mid>y+h+1.5:
                return dict(issue='末行中心越出文本框，检查与下方内容是否重叠',adjacent=[part[:38],f'{mid-y-h:.1f} pt'])
            if not tail:break

def right_edge(segs,box,raw,page_width):
    """Check text loss only if the printed prefix ends at the page edge.

    A neighbouring label or a line wrapped inside the page is not a clipped
    title. Require a matching prefix, a common line, a missing suffix and
    page-edge geometry. Keep the full PPTX text unchanged and advise review.
    """
    x,y,w,h=box
    if x+w < .70*page_width:return
    text=clean(raw)
    if len(text)<4 or not any(t[2]>=page_width-1 and y-1.5<t[1]<y+h+1.5 for t in segs):return
    # Include words crossing the frame edge. Bound each row by baseline.
    lines=[]
    for z in sorted(segs,key=lambda z:(z[1],z[0])):
        if z[0]<x-2.5 or not y-1.5<z[1]<y+h+1.5:continue
        if not lines or z[1]-lines[-1][0][1]>max(2.2,z[3]*.42):lines.append([])
        lines[-1].append(z)
    prefix=''
    for row in lines:
        words=sorted(row)
        if words[0][0]>x+w or (words[0][0]+words[0][2])/2<x-1.5:return
        prefix+=''.join(v[4] for v in words)
        if not text.startswith(prefix):return
        if words[-1][2]<page_width-1:continue
        if not (min(6,len(text)-1)<=len(prefix)<len(text)):return
        # A soft line break at the margin can have the rest on the following line.
        if any(t[1]>words[-1][1]+words[-1][3]*.42 and x-1.5<=t[0]<x+w+1.5
               and t[1]<y+h+max(30,min(80,h)) and text[len(prefix):].startswith(t[-1])
               for t in segs):return
        # Preserve spaces in the diagnostic where possible (e.g. a paper title).
        suffix=text[len(prefix):]
        source=re.sub(r'\s+',' ',unicodedata.normalize('NFKC',raw)).strip()
        char_ends=[k for k,ch in enumerate(source) if clean(ch)]
        if len(char_ends)==len(text):suffix=source[char_ends[len(prefix)]:]
        return dict(kind='right_edge',issue='右侧页边疑似截字，核对原文末尾',missing_suffix=suffix,
                    adjacent=[prefix[-22:],suffix[:55]],excerpt='原文末尾“'+source[-40:]+'”，导出页只读到“'+prefix[-16:]+'”',
                    page_width_pt=round(page_width,2),last_word_end_pt=round(words[-1][2],2))

def inspect(folder,audit):
    verdict=dict(matched=0,eligible=0,unmatched=[],flags=[])
    if shutil.which('pdftotext'):
        xml=subprocess.run(['pdftotext','-bbox-layout',str(folder/'presentation.pdf'),'-'],check=True,
                           capture_output=True,timeout=35).stdout
        root=bbox_xml(xml)
    else:
        from slide_guard import local_boxes
        try:
            root=local_boxes(folder/'presentation.pdf')
            verdict['reader']='PyMuPDF'
        except Exception as e:
            verdict['notice']='Inspect the PDF line breaks manually. '+str(e)[:170]
            return verdict
    pages=root.findall('.//{*}page')
    if len(pages)!=len(audit['slides']):raise ValueError('page count mismatch in secondary line review')
    for i,(slide,page) in enumerate(zip(audit['slides'],pages),1):
        segs=[]
        for line in page.findall('.//{*}line'):
            for v in line.findall('.//{*}word'):
                s=clean(v.text or '')
                if not s:continue
                l,t,r,b=[float(v.get(k)) for k in ('xMin','yMin','xMax','yMax')]
                segs.append((l,(t+b)/2,r,b-t,s))
        for sh in slide['shapes']:
            if not sh.get('text','').strip() or not sh.get('box'):continue
            text=clean(sh['text'])
            if len(text)<3:continue
            verdict['eligible']+=1
            x,y,w,h=[72*a for a in sh['box']]
            words=[z for z in segs if x-1.5<(z[0]+z[2])/2<x+w+1.5 and y-1.5<z[1]<y+h+1.5]
            lines=[]
            for word in sorted(words,key=lambda z:(z[1],z[0])):
                if not lines or word[1]-lines[-1][0][1]>max(2.2,word[3]*.42):lines.append([])
                lines[-1].append(word)
            visible=[''.join(z[-1] for z in sorted(row)) for row in lines]
            if text!=''.join(visible):
                where=dict(slide=i,shape=sh.get('name'))
                edge=right_edge(segs,[x,y,w,h],sh['text'],float(page.get('width')))
                verdict['unmatched'].append(dict(**where,excerpt=text[:42],**({'diagnosed':True} if edge else {})))
                issue=edge or overflow(segs,[x,y,w,h],text)
                if issue:verdict['flags'].append(dict(**where,**issue))
                continue
            verdict['matched']+=1
            for issue in review_lines(visible,sh['text']):
                verdict['flags'].append(dict(slide=i,shape=sh.get('name'),**issue))
    try:
        from projector import titles
        other=[]
        verdict['title_samples']=titles(folder,audit,pages,secondary=other)
        verdict['text_samples']=other
        for s in verdict['title_samples']:
            if s.get('ratio',10)<3.0 or s['status'] in ('no clear ink','outside','tiny area'):
                verdict['flags'].append(dict(slide=s['slide'],shape=s.get('shape','Title'),issue='题头实图对比偏低或缺字，查看背景并调整标题颜色或位置',
                    adjacent=[str(s.get('ratio',s['status'])),s.get('background','')]))
        for s in other:
            if s.get('ratio',10)<3.0 or s['status']=='no clear ink':
                verdict['flags'].append(dict(slide=s['slide'],shape=s['shape'],shape_id=s['shape_id'],
                    issue='文字框实图对比偏低或缺字，复核文字颜色与背景',excerpt=s['excerpt'],
                    adjacent=[str(s.get('ratio',s['status'])),s.get('background','')]))
    except Exception as exc:
        verdict['contrast_notice']='Check title and body colors visually: '+str(exc)[:200]
    return verdict


def _runs(values,minimum,skip=0):
    intervals=[]
    for n,x in enumerate(values):
        if x<minimum:continue
        if not intervals or n-intervals[-1][1]>skip+1:intervals.append([n,n])
        else:intervals[-1][1]=n
    return intervals

def measure_plot(pdf,page,box,spec):
    """Independent read on a rendered crop, without trusting embedded chart values.
    Calibrate with gridlines. Require dots, end caps AND the connecting stroke.
    Return a warning on ambiguous paint; never infer missing values from the paper.
    """
    import tempfile,math
    from PIL import Image,ImageChops
    x,y,w,h=[round(z*216) for z in box]
    if min(x,y)<0 or min(w,h)<200 or w*h>16000000:raise ValueError('inspect the chart bounds')
    if not shutil.which('pdftoppm'):
        from slide_guard import local_pixels
        im=local_pixels(pdf,page,scale=3,clip=(x/3,y/3,w/3,h/3))
    else:
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)/'measure'
            cmd=['pdftoppm','-png','-singlefile','-r','216','-f',str(page),'-l',str(page),
                 '-x',str(x),'-y',str(y),'-W',str(w),'-H',str(h),str(pdf),str(d)]
            subprocess.run(cmd,check=True,timeout=50,capture_output=True)
            with Image.open(d.with_suffix('.png')) as source:im=source.convert('RGB')
    def mask(color):
        vals=ImageChops.difference(im,Image.new('RGB',im.size,'#'+color)).split()
        delta=ImageChops.lighter(vals[0],ImageChops.lighter(*vals[1:]))
        return delta.point([255 if t<=9 else 0 for t in range(256)])
    dot,stem,grid=('8FE2D4','A7C9EB','375671') if spec['dark'] else ('006860','336987','D8E4EC')
    dots,stems,levels=[mask(c) for c in (dot,stem,grid)]
    boxfilter=getattr(Image,'Resampling',Image).BOX
    rails=_runs(levels.resize((1,im.height),boxfilter).tobytes(),94,1)
    low,high,step=spec['axis'];n=round((high-low)/step)
    ticks=[(l+r)/2 for l,r in rails]
    if len(ticks)!=n+1:raise ValueError('grid levels '+str(len(ticks))+' of '+str(n+1))
    start,end=ticks[0],ticks[-1];pitch=(end-start)/n
    if pitch<12 or any(abs((v-start)-k*pitch)>3 for k,v in enumerate(ticks)):
        raise ValueError('non-uniform grid scale')
    peaks=_runs(dots.resize((im.width,1),boxfilter).tobytes(),max(1,round(255*6/im.height)),14)
    if len(peaks)!=len(spec['rows']):raise ValueError('review number of visible markers')
    measures=[]
    for (left,right),r in zip(peaks,spec['rows']):
        col=round((left+right)/2);strip=(col-32,0,col+33,im.height)
        bounds=dots.crop(strip).getbbox()
        if not bounds or not 20<=right-left<=55:raise ValueError('review marker size')
        center=(bounds[1]+bounds[3]-1)/2
        band=stems.crop(strip)
        thick=_runs(band.resize((1,im.height),boxfilter).tobytes(),108,1)
        if len(thick)!=2:raise ValueError(r['label']+' check both interval caps')
        top,bottom=[(a+b)/2 for a,b in thick]
        rail=stems.crop((col-6,0,col+7,im.height)).resize((1,im.height),boxfilter).tobytes()
        visible=[v>25 for i,v in enumerate(rail) if top+3<i<bottom-3 and abs(i-center)>23]
        if len(visible)<5 or sum(visible)<len(visible)*.91:
            raise ValueError(r['label']+' check connecting line or limits too close to resolve')
        errors={};actual={}
        for name,loc in [('low',bottom),('center',center),('high',top)]:
            value=float(r[name].replace('−','-'))
            actual[name]=round(high-(loc-start)*step/pitch,10)
            errors[name]=round(abs(start+(high-value)*pitch/step-loc),3)
        if max(errors.values())>4:raise ValueError(r['label']+' check endpoint or estimate at '+str(errors))
        measures.append(dict(label=r['label'],read=actual,absolute_pixel_error=errors,line_fraction=round(sum(visible)/len(visible),4)))
    return dict(dpi=216,ticks=ticks,plots=measures)

def measured_plots(folder,audit,ans):
    from deck import load
    if not (folder/'intervals.json').exists():return
    ans['intervals']=[]
    for expected in load(folder/'intervals.json')['plots']:
        page=expected['page']
        try:
            s=next(x for x in audit['slides'][page-1]['shapes'] if 'chart' in x)
            result=measure_plot(folder/'presentation.pdf',page,s['box'],expected['spec'])
            ans['intervals'].append(dict(page=page,**result))
        except Exception as err:
            ans['flags'].append(dict(slide=page,shape='Interval plot',issue='复查可编辑区间图的刻度、点、端点和竖线',adjacent=[str(err)[:160]]))

def run(folder):
    from deck import load
    try:
        ans=inspect(folder,load(folder/'audit.json'))
    except Exception as exc:
        ans=dict(notice='Review PDF text manually: '+str(exc)[:200],flags=[])
    if (folder/'intervals.json').exists():measured_plots(folder,load(folder/'audit.json'),ans)
    save(folder/'line-review.json',ans)
    if ans.get('contrast_notice'):print(ans['contrast_notice'])
    if ans.get('notice'):print(ans['notice'])
    else:print('PDF text frames matched',ans['matched'],'of',ans['eligible'],'(no image or table text).')
    for q in [q for q in ans.get('unmatched',[]) if not q.get('diagnosed')][:5]:
        print('Check PDF frame manually',q['slide'],q['shape'],q['excerpt'])
    for f in sorted(ans['flags'],key=lambda v:v.get('kind')!='right_edge')[:12]:
        print('Inspect PDF',f['slide'],f['shape'],f['issue'],f.get('excerpt') or ' | '.join(f['adjacent']))
    return ans

def alternate(source,dest,engine):
    """Export an unchanged generated PPTX on another host, without overwriting the primary export."""
    from deck import load,ensure,sha
    from proof import render
    from pptx import Presentation
    source=Path(source).resolve()
    dest=Path(dest).resolve()
    ensure(engine in ('powerpoint','libreoffice'),'specify a secondary Office renderer')
    ensure(source!=dest and source not in dest.parents,'use an empty sibling folder outside the primary run')
    ppt=source/'presentation.pptx'
    audit=load(source/'audit.json')
    digest=sha(ppt)
    ensure(digest==audit['output_sha256'],'source deck changed, rebuild before the cross-check')
    if (source/'export-link.json').exists():
        link=load(source/'export-link.json')
        ensure(link['pptx_sha256']==digest,'primary receipt does not match the slide file')
        if (source/'presentation.pdf').exists():
            ensure(link['pdf_sha256']==sha(source/'presentation.pdf'),'primary PDF has changed')
    ensure(len(Presentation(ppt).slides)==len(audit['slides']),'slide count changed')
    dest.mkdir(parents=True,exist_ok=False)
    for name in ('presentation.pptx','audit.json','intervals.json'):
        if (source/name).is_file():shutil.copyfile(source/name,dest/name)
    ensure(sha(dest/ppt.name)==digest,'unexpected change during transfer')
    render(dest,engine)
    sec=load(dest/'export-link.json')
    ensure(digest==sha(ppt)==sha(dest/ppt.name)==sec['pptx_sha256'] and
           sec['pdf_sha256']==sha(dest/'presentation.pdf'),'presentation or export mismatch')
    result=run(dest)
    # Low-level mismatches and ambiguous glyphs are review items, not automatic signoff.
    todo=sorted({x['slide'] for x in result.get('unmatched',[])+result['flags']})
    if (dest/'bounds.json').exists():
        todo=sorted(set(todo).union(x['page'] for x in load(dest/'bounds.json')['review']))
    if result.get('notice') or result.get('contrast_notice'):
        todo=list(range(1,len(audit['slides'])+1))
    save(dest/'transfer.json',dict(same_pptx=True,renderer=sec,inspect_first=todo,
         scope='Secondary review only. Check every page visually, including images, overlays and tables.'))
    print('Same PPTX',digest,'Inspect first',todo,'Review all pages in',dest/'presentation.pdf')
    return todo

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='Review a generated run or re-export unchanged slides for another screen.')
    parser.add_argument('runs',type=Path,nargs='+')
    parser.add_argument('--on',choices=['libreoffice','powerpoint'])
    parser.add_argument('--out',type=Path)
    args=parser.parse_args()
    if args.on or args.out:
        if not (args.on and args.out and len(args.runs)==1):parser.error('use one run, --on and --out together')
        alternate(args.runs[0],args.out,args.on)
    else:
        for path in args.runs:run(path)
