"""Read back actual PDF ink, font names, text extents, and consistency across a presentation."""
import re,shutil,subprocess,io
from collections import Counter,defaultdict
from statistics import median
from pathlib import Path
from lxml import etree as ET
from PIL import Image
import theme,flow,inspection

def symbol_metrics(reader,index):
    """Independent PDF text-matrix measurement of isolated wide symbols, never a font-size guess."""
    from math import hypot
    from unicodedata import category
    pg=reader.pages[index]
    if pg.rotation or pg.get('/UserUnit',1)!=1:return []
    rect=pg.cropbox
    hits=[]
    def visitor(text,cm,tm,font,size):
        s=text.strip()
        if len(s)!=1 or category(s)[0]!='S':return
        dx,dy=tm[0]*cm[0]+tm[1]*cm[2],tm[0]*cm[1]+tm[1]*cm[3]
        vx,vy=tm[2]*cm[0]+tm[3]*cm[2],tm[2]*cm[1]+tm[3]*cm[3]
        if abs(dx-vy)>.01 or abs(dy)+abs(vx)>.01 or dx<=0 or vy<=0:return
        x=tm[4]*cm[0]+tm[5]*cm[2]+cm[4]-float(rect.left)
        base=float(rect.top)-(tm[4]*cm[1]+tm[5]*cm[3]+cm[5])
        hits.append((s,x,base,float(size)*hypot(vx,vy)))
    pg.extract_text(visitor_text=visitor)
    return hits

def reconcile(spans,hits):
    """Poppler may inflate a fallback glyph's em square. Require the same x and baseline twice."""
    from unicodedata import category
    events=[]
    for i,(s,box,pt,name,rgb) in enumerate(spans):
        x,y,w,h=box
        if len(s)!=1 or category(s)[0]!='S' or pt<2.15*w or h<2.6*w:continue
        possible=[(a,b,v) for t,a,b,v in hits if t==s and abs(x-a)<=.9 and abs(y+h*.78-b)<=2
                  and v>=6 and abs(w-v)<=max(.85,v*.033) and pt>2.15*v]
        if len(possible)!=1:continue
        xx,base,actual=possible[0]
        peers=[]
        for t,(a,b,u,v),size,*_ in spans:
            if abs(actual-size)>.6 or abs(base-(b+.78*v))>2.1:continue
            if min(abs(x+w-a),abs(x-a-u))>actual*.65:continue
            if not any(c.isalnum()for c in t):continue
            peers.append((b,v))
        if not peers:continue
        top=median(b for b,v in peers)
        high=median(v for b,v in peers)
        if not top<base<top+high:continue
        observed=[x,top,w,high]
        spans[i]=(s,observed,round(actual,2),name,rgb)
        events.append(dict(symbol=s,raw=box,poppler=pt,matrix_pt=round(actual,3),
                           baseline=round(base,3),measured_row=observed,font=name))
    return events

def read_pdf(path,reconciled=None):
    cmd=shutil.which("pdftohtml")
    if not cmd:
        import pdf_alt
        yield from pdf_alt.spans(path)
        return
    src=subprocess.check_output([cmd,'-xml','-zoom','1','-i','-stdout',str(path)],timeout=45,stderr=subprocess.PIPE)
    doc=ET.fromstring(src,ET.XMLParser(resolve_entities=False,no_network=True,recover=True))
    from unicodedata import category
    fonts={}
    reader=None
    for page_id,p in enumerate(doc.findall('page')):
        for f in p.findall('fontspec'):
            fonts[f.get('id')]=(float(f.get('size')),f.get('family','').split('+')[-1],f.get('color','').lstrip('#').upper())
        spans=[]
        for el in p.findall('text'):
            txt=''.join(el.itertext()).strip()
            if not txt:continue
            rect=[float(el.get(v)) for v in ('left','top','width','height')]
            if min(rect[2:])<=0:continue
            pt,name,rgb=fonts[el.get('font')]
            spans.append((txt,rect,pt,name,rgb))
        if any(len(t)==1 and category(t)[0]=='S' and pt>=2.15*r[2] and r[3]>=2.6*r[2] for t,r,pt,*_ in spans):
            try:
                from pypdf import PdfReader
                if reader is None:reader=PdfReader(path)
                hits=symbol_metrics(reader,page_id)
            except Exception:
                hits=[]  # Keep raw readings and all existing alerts when confirmation is unavailable.
            changes=reconcile(spans,hits)
            if reconciled is not None and changes:reconciled.extend(dict(page=page_id+1,**q)for q in changes)
        yield (float(p.get('width')),float(p.get('height')),spans)

from functools import lru_cache
@lru_cache(maxsize=20)
def _png(pdf,digest,n,width,exe):
    if not exe:
        import pdf_alt
        return pdf_alt.png(pdf,n,width=width)
    return subprocess.check_output([exe,'-f',str(n),'-l',str(n),'-scale-to',str(width),'-singlefile','-png',str(pdf)],
                                    timeout=30,stderr=subprocess.PIPE)

def raster(pdf,n,width=1050):
    import deck
    data=_png(Path(pdf).resolve(),deck.sha(pdf),n,width,shutil.which('pdftoppm'))
    with Image.open(io.BytesIO(data)) as im:return im.convert('RGB')

def sample(im,box,scale):
    # Sample a dominant paint only. Non-uniform regions need visual inspection.
    x,y,w,h=box
    rect=(max(0,round(x*scale)),max(0,round(y*scale)),min(im.width,round((x+w)*scale)),min(im.height,round((y+h)*scale)))
    if rect[2]<=rect[0] or rect[3]<=rect[1]:return None
    patch=im.crop(rect)
    patch.thumbnail((200,60),Image.Resampling.NEAREST)
    colors=patch.getcolors(15000) or []
    if not colors:return None
    n,rgb=max(colors)
    if n<.46*patch.width*patch.height:return None
    return ''.join('%02X'%k for k in rgb)

def as_rows(spans):
    """Estimate visual rows per text frame. Large inline numbers sit above their neighbours' centres."""
    rows=[]
    for t,(x,y,w,h),pt,font,rgb in sorted(spans,key=lambda r:r[1][1]+r[1][3]*.5):
        cy=y+h*.5
        same=False
        if rows:
            center,top,height,size,parts=rows[-1]
            same=abs(center-cy)<=max(2,min(size,pt)*.36)
            small=min(h,height)
            if not same and max(h,height)>1.24*small:
                overlap=min(y+h,top+height)-max(y,top)
                baseline=abs((y+.8*h)-(top+.8*height))
                separated=all(min(x+w,a+b)-max(x,a)<=1.5 for a,b,_ in parts)
                same=overlap>=.78*small and baseline<=max(2.5,.16*small) and separated
        if not same:rows.append((cy,y,h,pt,[]))
        rows[-1][-1].append((x,w,t))
    return [''.join(t for x,w,t in sorted(row[-1],key=lambda v:v[0])) for row in rows]

def bind(plan,audit,i):
    p=plan['pages'][i]
    ops=audit['changes'][i]['changes']
    if plan['mode']=='transfer':
        dest={m['target_id']:(str(m['source_id']),m['destination']) for m in ops}
        if 'number_field' in p:
            dest[audit['changes'][i]['number_field']['id']]=(None,p['number_field'])
        return dest
    if plan['mode']=='build':return {m['id']:(j,p['items'][j]) for j,m in enumerate(ops)}
    return {}

def locate(obj):
    if 'slot' in obj and 'TITLE' in obj.get('placeholder','') and 'SUBTITLE' not in obj['placeholder']:return 'title'
    if 'table' in obj:return 'table'
    if 'image' in obj:return 'image'
    if 'chart' in obj:return 'chart'
    if not obj.get('text','').strip():return 'other'
    return 'text'

def recover_row_label(shape,words,spans):
    """Some Poppler builds merge consecutive table-like text boxes into one font span.
    Recover only an exact, independently positioned single line, never a guessed font or phrase.
    """
    def compact(v):return ''.join(v.split())
    content=compact(shape['text'])
    if not content or '\n' in shape['text'] or shape.get('rotation'):return
    x,y,w,h=[v*72 for v in shape['box']]
    hits=sorted((v for line in words for v in line if x-1.9<=v[1] and v[3]<=x+w+1.9 and
                 y-2.5<=v[2] and v[4]<=y+h+2.5),key=lambda v:v[1])
    if compact(''.join(v[0] for v in hits))!=content:return
    if max(v[2] for v in hits)-min(v[2] for v in hits)>2.6:return
    x0,y0,x1,y1=min(t[1] for t in hits),min(t[2] for t in hits),max(t[3] for t in hits),max(t[4] for t in hits)
    if x1<=x0 or y1<=y0:return
    parents=[(t,f,font,color) for t,(a,b,c,d),f,font,color in spans if content in compact(t) and
             x0>=a-2 and x1<=a+c+2 and y0>=b-3 and y1<=b+d+3 and c>w*1.4]
    if len(parents)!=1:return
    phrase,pt,font,color=parents[0]
    return (''.join(v[0] for v in hits),[x0,y0,x1-x0,y1-y0],pt,font,color),phrase

def extract(folder,plan=None,deck=None,audit=None,previews=False):
    import deck as engine
    if deck is None:deck=engine.inventory(folder/'presentation.pptx')
    if audit is None:audit=engine.load(folder/'audit.json')
    pdf=folder/'presentation.pdf'
    try:
        corrections=[]
        data=list(read_pdf(pdf,corrections))
        if len(data)!=len(deck['pages']):raise ValueError('PDF page count')
    except (OSError,RuntimeError,ValueError,KeyError,subprocess.SubprocessError,ET.XMLSyntaxError) as err:
        return dict(available=False,error=str(err)[:160],pages=[],alerts=[])
    manifest={'available':True,'pdf_sha256':engine.sha(pdf),'pages':[],'alerts':[],'images':[],
      'method':'Poppler XML at 72 pt/in, dominant local raster background. Chart labels are measured as horizontal spans. Angled text, image interiors and outliers require review.'}
    fallback=not shutil.which('pdftohtml')
    if fallback:manifest['method']=manifest['method'].replace('Poppler XML at 72 pt/in','PyMuPDF text spans at 72 pt/in')
    if corrections:manifest['symbol_metrics']=corrections
    if any('image' in s or 'table' in s for pg in deck['pages'] for s in pg['shapes']):
        from pptx import Presentation
        source=Presentation(folder/'presentation.pptx')
    else:source=None
    chart_pages=None
    word_pages=None
    angles=[]
    if any(s.get('chart') for pg in deck['pages'] for s in pg['shapes']):
        import render_check
        try:chart_pages=list(render_check.read_pages(pdf,angles))
        except Exception as e:manifest['chart_check_error']=str(e)[:170]
    native=folder/'office.json'
    metrics=engine.load(native)['pages'] if native.exists() else []
    title_styles=defaultdict(list)
    for i,((width,height,spans),pg) in enumerate(zip(data,deck['pages'])):
        page=i+1
        try:
            im=raster(pdf,page,1360)
        except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as err:
            manifest['raster_error']=str(err)[:160]
            im=None
        if previews and im:
            dest=folder/'pages'
            dest.mkdir(exist_ok=True)
            target=dest/f'{page:02}.png'
            im.save(target)
            manifest['images'].append(dict(page=page,path=target.relative_to(folder).as_posix(),sha256=engine.sha(target)))
        mapping=bind(plan,audit,i) if plan else {}
        actual={r['id']:r for r in metrics[i]['text']} if i<len(metrics) else {}
        shapes=[s for s in pg['shapes'] if s.get('box') and not s.get('empty_placeholder')]
        lookup={t.shape_id:t for t in source.slides[i].shapes} if source else {}
        assigned=defaultdict(list)
        for part in spans:
            txt,rect,*_=part
            x,y,w,h=rect
            choices=[]
            for s in shapes:
                box=[v*72 for v in s['box']]
                hit=flow.overlap(box,rect)/(w*h)
                if hit<=.27:continue
                bonus=0 if txt.replace(' ','') not in s.get('text','').replace(' ','') else .4
                choices.append((hit+bonus,s['id']))
            if choices:assigned[max(choices)[1]].append(part)
        groups=[]
        for s in shapes:
            sid=s['id']
            label,style=mapping.get(sid,(None,{}))
            typ=style.get('style_role',locate(s))
            row=dict(id=sid,kind=typ,slot=s.get('slot'),source=label,box=s['box'],editable=typ!='image')
            groups.append(row)
            parts=assigned[sid]
            if not parts and s.get('text','').strip():
                import render_check
                if word_pages is None:word_pages=render_check.positioned_words(pdf,len(data))
                located=recover_row_label(s,word_pages[i],spans)
                if located:
                    fragment,phrase=located
                    parts.append(fragment)
                    row['measured_from_words']=dict(method='bbox and exact local text',span=phrase[:170])
            if parts and s.get('text') and fallback and not s.get('rotation'):
                if engine.norm(''.join(as_rows(parts)))!=engine.norm(s['text']):
                    import render_check
                    if word_pages is None:word_pages=render_check.positioned_words(pdf,len(data))
                    recovered=render_check.frame_words(word_pages[i],s['box'])
                    if engine.norm(recovered)==engine.norm(s['text']):
                        row['confirmed_frame_text']=recovered
            if style.get('panel_caption'):
                pictures=[q for q in shapes if 'image' in q]
                report=inspection.caption_offsets(pictures[0] if len(pictures)==1 else None,parts,style)
                row['panel_reading']=report
                if report['issues']:manifest['alerts'].append([page,sid,'caption_check',report['issues']])
            if typ=='table' and im:
                cells=inspection.table_ink(lookup.get(sid),im,(width,height))
                if cells:
                    row['table_ink']=cells
                    if cells['no_visible_marks']:
                        manifest['alerts'].append([page,sid,'invisible_table_text',cells['no_visible_marks'][:8]])
            if style.get('single_line_table'):
                report=inspection.table_rows(lookup.get(sid),parts)
                if report['issues']:
                    import render_check
                    if word_pages is None:word_pages=render_check.positioned_words(pdf,len(data))
                    report=inspection.table_rows(lookup.get(sid),parts,word_pages[i])
                row['table_reading']=report
                if report['issues']:manifest['alerts'].append([page,sid,'table_check',report['issues'][:3]])
            if typ=='image':
                row.update(area=round(s['box'][2]*s['box'][3],3),crop=s.get('crop'))
                inspection.picture_report(row,lookup.get(sid))
            if typ=='chart':
                report=inspection.chart_report(row,s,parts,style)
                if im:
                    if word_pages is None:word_pages=render_check.positioned_words(pdf,len(data))
                    marks=inspection.plot_ink(s['box'],word_pages[i],im,(width,height))
                    if marks:
                        report['label_ink']=marks
                        if marks['no_visible_marks']:
                            manifest['alerts'].append([page,sid,'invisible_chart_text',marks['no_visible_marks'][:8]])
                if i<len(angles):
                    x,y,w,h=[v*72 for v in s['box']]
                    rotated=[dict(text=t[:120],pt=pt,angle=deg) for t,a,b,pt,deg in angles[i]
                             if x-2<=a<=x+w+2 and y-2<=b<=y+h+2]
                    if rotated:
                        small=min(r['pt'] for r in rotated)
                        report.update(rotated=rotated,rotated_min_pt=small)
                        if small<report['goal_pt']-.15:
                            manifest['alerts'].append([page,sid,'plot_rotated_small',small])
                            row['visual_review']+=' 有倾斜或竖排文字小于目标字号，核查单位和类别。'
                if report['overlap_pairs']:manifest['alerts'].append([page,sid,'plot_overlap',report['overlap_pairs'][:3]])
                if report['below_goal']:manifest['alerts'].append([page,sid,'plot_small',report['min_pt']])
                if s.get('regular_cluster'):
                    import cluster_check
                    issues=cluster_check.positions(s,chart_pages[i][3]) if chart_pages and i<len(chart_pages) else [['missing PDF chart verification']]
                    report.update(cluster_check=issues)
                    row['visual_review']+=' 核对各组数据标签的位置、图例色键和单位。'
                    if issues:manifest['alerts'].append([page,sid,'plot_cluster_check',issues[:2]])
                if s.get('inside_columns'):
                    import column_labels
                    issues=column_labels.check(s,chart_pages[i][3],angles[i]) if chart_pages and i<len(angles) else [['missing PDF chart verification']]
                    report.update(mode='inside columns',column_check=issues)
                    row['visual_review']+=' 核实柱内数字与下方类别的对应关系、条宽和对比度。'
                    if issues:manifest['alerts'].append([page,sid,'plot_table_check',issues[:2]])
                if s.get('chart_table') and not s.get('show_values'):
                    import dense_plot
                    issues=dense_plot.check(s,chart_pages[i][3]) if chart_pages and len(chart_pages)>i else [['missing PDF chart verification']]
                    report['table_check']=issues
                    if issues:manifest['alerts'].append([page,sid,'plot_table_check',issues[:2]])
            if typ=='title':title_styles[pg['layout']].append((page,s['box'][:2],style.get('pt')))
            if typ in ('other','image') or s.get('rotation'):continue
            if not parts:
                if s.get('text','').strip():manifest['alerts'].append([page,sid,'missing_local_text'])
                continue
            sizes=[a[2] for a in parts if a[2]>0]
            row.update(points=sorted(set(sizes)),fonts=sorted(set(a[3] for a in parts)))
            if typ in ('table','chart'):
                if min(sizes or [99])<10:manifest['alerts'].append([page,sid,'small_labels',min(sizes)])
                if typ=='chart' and im:
                    rect=[v*72 for v in s['box']]
                    bg=sample(im,rect,im.width/width)
                    targets=set((s['chart'].get('categories') or [])+[s.get('axis_label','')])-{''}
                    checks=[]
                    for label,coords,pt,_,c in parts:
                        if label.strip() not in targets or not bg or not re.fullmatch('[a-fA-F0-9]{6}',c):continue
                        cr=theme.ratio(c,bg)
                        checks.append(dict(text=label,contrast=cr,pt=pt,color=c,background=bg))
                        if cr<(3 if pt>=18 else 4.5):manifest['alerts'].append([page,sid,'axis_contrast',label,cr])
                    row['axis_samples']=checks
                    if s.get('axis_label') and not any(r['text']==s['axis_label'] for r in checks):
                        row['visual_review']+=' 轴标题或单位可能经过旋转，需对照成图。'
                continue
            lines=as_rows(parts)
            if len(lines)==1 and row.get('confirmed_frame_text'):lines=[row['confirmed_frame_text']]
            row.update(lines=len(lines),tail=lines[-1][:20],sample=s.get('text','')[:45])
            # Evaluate reconstructed lines, not font runs. Mixed Chinese/Latin
            # text often splits at punctuation in PDF extraction.
            for left,right in zip(lines,lines[1:]):
                if re.search(r'[（【《「『“‘]$',left.rstrip()) or re.match(r'^[，。、！？：；）】》」』”’]',right.lstrip()):
                    manifest['alerts'].append([page,sid,'punctuation_break',left[-8:],right[:8]])
                    break
            box=[v*72 for v in s['box']]
            a,b,w,h=box
            extents=[t[1] for t in parts]
            dx=max(0,a-min(q[0] for q in extents),max(q[0]+q[2] for q in extents)-a-w)
            dy=max(0,b-min(q[1] for q in extents),max(q[1]+q[3] for q in extents)-b-h)
            if sid in actual:
                row['office_bound']=actual[sid]
                dx,dy=actual[sid]['overX'],actual[sid]['overY']
            row['overshoot']=[round(dx,1),round(dy,1)]
            if dx>4 or dy>5:manifest['alerts'].append([page,sid,'overshoot',row['overshoot']])
            if any(x<-.9 or y<-2 or x+cw>width+1 or y+ch>height+2 for x,y,cw,ch in extents):
                manifest['alerts'].append([page,sid,'page_clip'])
            if len(lines)>len(s.get('text','').splitlines()) and len(lines[-1].strip())<=3:
                manifest['alerts'].append([page,sid,'short_last_line',lines[-1]])
            target_min=11 if typ=='citation' else 18 if typ=='title' else 14
            if sizes and median(sizes)<target_min:manifest['alerts'].append([page,sid,'small_type',median(sizes)])
            patch=box
            if typ=='slide_number' and style.get('badge'):
                x0,y0,bw,bh=[72*v for v in style['badge']['box']]
                # Read the actual centre of the badge, not an average of the footer, white page and circle.
                patch=[x0+bw*.16,y0+bh*.16,bw*.68,bh*.68]
            bg=sample(im,patch,im.width/width) if im else None
            foreground=[c for *_,c in parts if re.fullmatch(r'[a-fA-F0-9]{6}',c)]
            if style.get('blank_sample') and im and foreground:
                import backdrop
                ref=style['blank_sample']
                sample_rect=patch
                verified=backdrop.match_ink(im,sample_rect,im.width/width,ref,set(foreground))
                if verified:
                    row['background_evidence']=dict(method='blank layout range checked against final frame',limits=ref['tones'])
                    if not bg or min(theme.ratio(c,verified) for c in foreground)<min(theme.ratio(c,bg) for c in foreground):
                        bg=verified
            if bg and foreground:
                row['background']=bg
                row['colors']=sorted(set(foreground))
                row['contrast']=min(theme.ratio(c,bg) for c in set(foreground))
                if row['contrast']<(3 if sizes and min(sizes)>=18 else 4.5):
                    manifest['alerts'].append([page,sid,'contrast',row['contrast'],bg])
            elif not bg:manifest['alerts'].append([page,sid,'background_review'])
        basis=plan['pages'][i].get('layout_basis',{}) if plan else {}
        metric=inspection.coverage(basis,groups,assigned)
        if plan and basis.get('composition')=='paired native columns':
            import paired_chart
            import render_check
            if word_pages is None:word_pages=render_check.positioned_words(pdf,len(data))
            info=paired_chart.rendered(plan['pages'][i]['items'],spans,word_pages[i])
            metric['paired_columns']=info
            if info and info['issues']:manifest['alerts'].append([page,'columns','pair_scale_check',info['issues']])
            if not info or info['review']:manifest['alerts'].append([page,'columns','pair_review',info and info['review']])
        if any(d.get('group_index') for _,d in mapping.values()):
            import comparisons
            rec=comparisons.check(groups,mapping,assigned,shapes)
            if rec:
                metric['comparison_reading']=rec
                if rec['issues']:manifest['alerts'].append([page,'groups','comparison_check',rec['issues'][:4]])
        manifest['pages'].append(dict(page=page,layout=pg['layout'],objects=groups,composition=metric))
    manifest['title_series']={k:v for k,v in title_styles.items()}
    manifest['cover_title_changes']=[]
    for layout,rows in title_styles.items():
        if len(rows)>1 and plan:
            covers=[r for r in rows if plan['pages'][r[0]-1].get('layout_basis',{}).get('composition') in ('short academic cover','illustrated cover')]
            regular=[r for r in rows if r not in covers]
            if regular:
                for n,pos,pt in covers:
                    manifest['cover_title_changes'].append(dict(page=n,layout=layout,cover_position=pos,body_position=regular[0][1]))
                rows=regular
        if len(rows)>1:
            for n,pos,pt in rows:
                if max(abs(a-b) for a,b in zip(pos,rows[0][1]))>.10:
                    manifest['alerts'].append([n,'title','position_variation',layout])
    manifest['summary']=dict(Counter(r[2] for r in manifest['alerts']))
    if previews:inspection.details(folder,manifest,plan)
    return manifest

def queue(folder,plan,draft,record,scan):
    from deck import save
    profiles={p['part']:p for p in scan.get('templates',[])}
    samples=[]
    for row in draft['content_map']:
        n=row['slide']
        pg=record['pages'][n-1] if record.get('available') else {}
        pf=profiles.get(row['layout'],{})
        actual=sorted({name for obj in pg.get('objects',[]) for name in obj.get('fonts',[])})
        signals=[r for r in row['fact_checks'] if r['status']!='match']
        locations=[dict(object=r['object'],label=r['label'],value=r['value'],status=r['status'])
                   for r in signals]
        alerts=[a[1:] for a in record['alerts'] if a[0]==n]
        focus=[dict(id=r['id'],note=r.get('visual_review','检查目标表格的表头、数据行及可编辑性。'),
                    detail=r.get('detail',{}).get('path'),reading=r.get('plot_reading',r.get('picture_reading')))
               for r in pg.get('objects',[]) if r.get('visual_review') or r.get('detail')]
        if pg.get('detail'):focus.append(dict(note='核对组合图形内的坐标、标签、图例和叠放顺序。',detail=pg['detail']['path']))
        groups=pg.get('composition',{}).get('comparison_reading')
        if groups:
            focus.append(dict(note='逐组核对参数、说明、标签和原稿顺序。检查误配、换行及左右或上下对齐。',reading=groups))
        docs=sorted({(r['file'],r['page'])for r in row['sources']})
        basis=plan['pages'][n-1].get('layout_basis',{})
        samples.append(dict(slide=n,claim=row['claim'],evidence_pages=docs,layout=pf.get('name',row['layout']),
                     role=basis.get('role'),bindings=basis.get('bindings'),seconds=row['seconds'],
                     timing_check=row.get('timing',{}).get('review_timing',False),check_source=locations,
                     visual=alerts,composition=pg.get('composition'),figure_review=focus,pdf_fonts=actual,master_fonts=pf.get('fonts',{})))
    faces={name for p in samples for name in p['master_fonts'].values() if name and not name.startswith('+')}
    available={k:theme.installed(k) for k in sorted(faces)}
    save(folder/'review-queue.json',dict(pages=samples,fc_match=available,unresolved=draft['exceptions'],
        pdf_measured=record['available'],notes='Compare PDF fonts to layout overrides, theme and local font matches. Subset names and script aliases vary. Review all figures, source excerpts, conditions, units and notes.'))

def audit_render(folder,plan,previews=False):
    from deck import save
    doc=extract(folder,plan,previews=previews)
    save(folder/'readability.json',doc)
    return doc

def delivery_flags(folder,draft,record):
    """Keep unresolved render defects in the delivered exceptions (not just the work directory).
    Never treat an absent audit as a pass. A failed check still permits an honest partial.
    """
    from deck import save
    issues=[]
    if not record.get('available') or record.get('pdf_sha256')!=draft['compliance_checks']['pdf_sha256']:
        issues.append(['visual inspection unavailable',record.get('error','no current PDF measurements')])
    else:
        if record.get('raster_error'):issues.append(['raster inspection unavailable',record['raster_error']])
        if record.get('chart_check_error'):issues.append(['chart inspection unavailable',record['chart_check_error']])
        for entry in record['alerts']:
            if entry[2] in {'plot_overlap','plot_table_check','plot_cluster_check','page_clip',
                             'table_check','caption_check','comparison_check','pair_scale_check'}:
                issues.append([entry[0],entry[1],entry[2],*entry[3:]])
    for issue in issues:
        if issue not in draft['exceptions']:draft['exceptions'].append(issue)
    save(folder/'result-draft.json',draft)
    return issues

