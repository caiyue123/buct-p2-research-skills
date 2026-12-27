"""Short, source-bound authoring API. From the scanner's desk to a staged, editable PPTX."""
from pathlib import Path
import re, os, sys, math, shutil, unicodedata, subprocess
from copy import deepcopy
from deck import ensure,save,load,sha,norm
from pageflow import lines,measure
import flow, intake, composition
from flow import describe, compare
from evidence import numeric_text
from attribution import complete

def choose_font(lang):
    if lang=='en':return 'Arial' if os.name=='nt' else 'Liberation Sans'
    if os.name=='nt':return 'Microsoft YaHei'
    if sys.platform=='darwin':return 'PingFang SC'
    if shutil.which('fc-list'):
        try:
            names=subprocess.run(['fc-list',':lang=zh','family'],timeout=4,capture_output=True).stdout.decode('utf8','replace')
            for f in ['Noto Sans CJK SC','Source Han Sans SC','WenQuanYi Micro Hei','WenQuanYi Zen Hei','Droid Sans Fallback']:
                if f in names:return f
        except (OSError,subprocess.SubprocessError):pass
    print('Check CJK font availability before final export.')
    return 'Noto Sans CJK SC'

def guarded(boxes):
    result=[]
    for area in boxes:
        item=area if isinstance(area,dict) else {'box':list(area)}
        ensure(len(item.get('box',[]))==4,'reserve [left,top,width,height] in inches')
        result.append({'name':'Reserved',**item})
    return result

def pagestr(ns):
    out=[]
    for n in sorted(set(ns)):
        if out and out[-1][-1]==n-1:out[-1].append(n)
        else:out.append([n])
    return ', '.join(str(a[0]) if len(a)==1 else f'{a[0]}–{a[-1]}' for a in out)

class Session(flow.Talk):
    """Use an actual case. If only a paper is supplied intake prepares a local case."""
    def __init__(self,desk='desk',*,mode=None,layout=None,cover_layout=None,master=0,lang='zh',byline='',terms=None,excerpts=None,balance=True,trace_captions=True,dark_ends=None,**style):
        self.desk=d=Path(desk)
        info,case,p,t=intake.read(d)
        opts=load(d/'layouts.json') if not master else composition.frames(t,master)
        preferred=info.get('layout_choices',{}) if master==0 else {}
        def pick(x):
            matches=[r for r in opts if x in (r['layout'],r['name'])]
            ensure(len(matches)==1,f'choose a unique safe layout from {d}/layouts.json, received {x!r}')
            return matches[0]
        if layout is None:layout=preferred.get('body')
        if layout is None and not master:
            names=[c for c in opts if re.search(r'(?i)正文|主内容|标准内容|报告内容|body slide|main content',c['name'])]
            if len(names)==1:layout=names[0]['layout']
        if cover_layout is None:cover_layout=preferred.get('cover')
        if cover_layout is None and not info['generated_template']:
            title_pages=[o for o in opts if re.fullmatch(r'(?i)Title Slide|封面(?:页)?|论文题名与署名|标题幻灯片',o['name'].strip())]
            if len(title_pages)==1:cover_layout=title_pages[0]['layout']
        frame=pick(layout) if layout is not None else opts[0]
        self.cover_frame=pick(cover_layout) if cover_layout is not None else None
        ensure(frame,'inspect template and choose another layout, or use flow.Talk')
        self.frame=frame
        self.adapt_size='body_pt' not in style
        self.lang=lang
        self.occasion=mode or info['mode']
        ensure(self.occasion in intake.MODES,'choose conference, competition, course or seminar')
        self.brief=dict(mode=self.occasion,lang=lang,terms=terms or {},template_generated=info['generated_template'])
        if dark_ends is None:dark_ends=not any(k in style for k in ('ink','title_color','muted','accent'))
        self.brief['dark_ends']=bool(info['generated_template'] and dark_ends)
        self.auto_heading=bool(info['generated_template'] and 'title_pt' not in style and balance)
        self.byline=byline
        for key in ('title_pt','footer_pt','body_pt','title_slot','area'):style.setdefault(key,frame[key])
        if frame['title_slot'] is not None and style['title_slot'] is None and style['area']==frame['area']:
            x,y,w,h=frame['safe']
            top=y+style['title_pt']*1.53/72+.14
            style['area']=[x,top,w,y+h-top]
        style.setdefault('font',choose_font(lang))
        from palette import styles,contrast,rgb
        default_head=styles(frame,self.occasion,style)
        from palette import table_palette
        body=style.pop('table_body','auto')
        ensure(body in ('auto','light'),'use table_body=auto or table_body=light')
        self.table_palette=table_palette(frame,style.get('ink'),style.get('accent'),body,bool(style.get('table_head')))
        self.table_accent=style.pop('table_head',None) or default_head
        self.table_tint=style.pop('table_tint',None) or ('F8E8DE' if self.occasion=='competition' else 'DAEDF2')
        ensure(rgb(self.table_accent) and rgb(self.table_tint),'table colors need six hexadecimal digits')
        if contrast(self.table_accent,'FFFFFF')<4.5 or contrast(self.table_accent,self.table_tint)<4.5:
            print('Check table readability: white on table_head; table_head on table_tint. Inspect exported PDF.')
        style['keep_clear']=guarded(style.get('keep_clear',[]))+frame['bands']
        if not style.get('audience'):
            role=next((v for k,_,v,_ in flow.job(case,dict(paper=p,template=t))[0]['limits'] if k=='audience'),None)
            if not role:
                style['audience']=intake.MODES[self.occasion][0]
                self.brief['audience_default']=True
        super().__init__(case,layout=frame['layout'],master=master,inputs=dict(paper=p,template=t),**style)
        from excerpts import Selection
        self.selection=Selection(self,excerpts)
        self.balance=balance
        self.trace_captions=trace_captions
        if self.title_slot is None:
            self.title_box=list(frame['title_box']) if frame['title_slot'] is None else [*frame['safe'][:3],self.title_pt*1.53/72]
            self.title_box[3]=max(self.title_box[3],self.title_pt*1.53/72)
        self.brief.update(font=self.font,layout=frame['name'],master=self.master)
        if self.cover_frame:self.brief['cover_layout']=self.cover_frame['name']
        print('Layout',self.layout,self.brief,'body area',self.area)
        if frame['check_background']:print('Verify title area and inherited artwork against actual template.')
    def at(self,key):
        return self.selection.read(self,key,super().at)

    def credit(self,s,pages):
        head=(self.byline+'   ' if self.byline else '')+s.strip()
        if self.path.suffix.lower()!='.pdf':return head
        pages=sorted(set(pages))
        return head+'   PDF '+('p. ' if len(pages)==1 else 'pp. ')+pagestr(pages)

    def set_credit(self,number,credit):
        """Change a short caption on the slide and in its notes. Keep source material and page numbering."""
        ensure(type(number) is int and 1<=number<=len(self.pages),'use a one-based slide number')
        ensure(isinstance(credit,str) and credit.strip() and len(credit.splitlines())==1,'use one short citation')
        p=self.pages[number-1]
        old=p.get('locator')
        boxes=[v for v in p['items'] if v.get('name')=='citation' and v.get('kind')=='text']
        ensure(len(boxes)==1 and old and p['notes'].endswith(old),
               'keep one citation text frame and the original notes ending, or update the three fields together')
        full=self.credit(credit,[r['page'] for r in p['sources']])
        p['notes']=p['notes'][:-len(old)]+full
        boxes[0]['text']=p['locator']=full
        return full

    def _note(self,p,qa,credit):
        spoken=p['notes'].strip()
        ensure(spoken and p['seconds']>0,'supply real speaker notes and positive seconds')
        p['speech']=spoken
        p['locator']=credit
        text=spoken
        if qa:
            ensure(isinstance(qa,(tuple,list)) and len(qa)==2 and all(isinstance(x,str) and x.strip() for x in qa),
                   'qa=(question,answer), supported by this page’s sources')
            p['qa']=list(qa)
            text+='\n\n'+('Discussion' if self.lang=='en' else '备答')+'\n'+qa[0]+'\n'+qa[1]
        # Keep speaker view short. The complete excerpts and detailed checks stay in the map.
        if credit:
            text+='\n\n'+('Source  ' if self.lang=='en' else '出处  ')+credit
        p['notes']=text
        return p

    def cover(self,title,subtitle,authors,notes,refs,credit,seconds=20,*,qa=None,exhibit=None,share=.39,decision=None,why=None):
        """Question or title, original paper or plain-language subtitle, authors and actual edition."""
        refs=complete(self,credit,self.refs(refs))
        ensure(not self.pages and refs and title and authors and credit,'start with identified paper, authors and sources')
        frame=self.cover_frame or self.frame
        x,y,w,h=frame['safe']
        zones=self.zones if not self.cover_frame else frame['bands']
        if zones:
            choices=composition.clear([x,y,w,h],zones)
            ensure(choices,'no clear space for cover')
            x,y,w,h=choices[0]
        foot=self.credit(credit,[v['page'] for v in refs])
        foot_h=lines(foot,w,self.footer_pt)*self.footer_pt*1.54/72
        room=h-foot_h-.24
        full=w
        picture=None
        if exhibit:
            ensure(exhibit['kind'] in ('paper_figure','image') and .28<=share<=.55,'choose one legible image and a .28 to .55 cover width')
            pw=w*share
            w-=pw+.32
            picture=dict(deepcopy(exhibit),box=[x+w+.32,y+room*.07,pw,room*.82])
        if self.balance and subtitle:
            from typeflow import english
            family=choose_font('en') if subtitle.isascii() and self.font in ('Microsoft YaHei','Noto Sans CJK SC','WenQuanYi Zen Hei') else self.font
            subtitle=english(subtitle,w,self.body_pt,family)
        size=43 if full>=10 else 34
        meta=18 if full>=10 else 16
        # A substitute bold sans can move a hyphenated word to a new line.
        # Reserve width for Latin headings even when this host has the requested font.
        from typeflow import latin_heading,title_rows
        latin=latin_heading(title)
        limit=w/1.07 if latin else w
        for titlept in range(size,self.title_pt-1,-1):
            rows=lines(title,limit,titlept)
            if latin:rows=max(rows,title_rows(title,w,titlept))
            heights=[rows*titlept*1.49/72]+[lines(t,w,pt)*pt*1.49/72 if t else 0 for t,pt in [(subtitle,self.body_pt),(authors,meta)]]
            occupied=sum(heights)+.56
            if occupied<room and (rows<=2 or (latin and titlept==self.title_pt and rows==3)):break
        else:raise ValueError('Shorten cover question or move extra attribution to notes')
        def text(name,s,top,height,pt,color,bold):
            return dict(kind='text',name=name,box=[x,top,w,height],text=s,pt=pt,
                        style=dict(font=(choose_font('en') if name=='Subtitle' and s.isascii() and
                                 self.font in ('Microsoft YaHei','Noto Sans CJK SC','WenQuanYi Zen Hei') else self.font),
                           color=color,bold=bold,leading=1.04,flush=True,after=0,align='left'))
        top=y+(room-occupied)*.43
        visible=title
        if self.balance and latin and rows==2:
            from typeflow import heading
            visible=heading(title,w,titlept)
        items=[text('Title',visible,top,heights[0],titlept,self.ink,True)]
        top+=heights[0]+.18
        if subtitle:items.append(text('Subtitle',subtitle,top,heights[1],self.body_pt,self.accent,True))
        items.append(text('Attribution',authors,top+heights[1]+.38,heights[2],meta,self.muted,False))
        if picture:items.append(picture)
        w=full
        items.append(text('citation',foot,y+h-foot_h,foot_h,self.footer_pt,self.muted,False))
        if self.cover_frame:
            from palette import choose
            if frame.get('background'):
                for obj in items:
                    if obj.get('kind')!='text':continue
                    style=obj['style']
                    style['color']=choose(frame['background'],style['color'],'FFFFFF','102D42')
            if frame.get('strips') and not exhibit:
                composition.cover_bands(frame,items,self.size,self.font)
        p=dict(role='cover',master=self.master,layout=frame['layout'],claim=title,notes=notes,sources=refs,items=items,
               seconds=seconds,keep_clear=self.keep_clear if not self.cover_frame else frame['bands'],must_show=[title])
        if decision:p['decision']=decision
        if why:p['why']=why
        self.pages.append(self._note(p,qa,foot))
        return p

    def fig(self,address,check,*,rect=None,part='',retain=()):
        """Use a visually inspected thumbnail by its caption address. Actual image comes from the PDF."""
        row=self.selection.figure(self,address)
        ensure(not part or rect is not None and re.fullmatch(r'[a-zA-Z]',part),'provide explicit panel rectangle and a letter')
        item=self.panel(row['page'],row['figure_id']+part,rect or row['clip_pt'],row['caption'][:85],check=check)
        item['retain']=list(retain)
        item['caption_address']=address
        if 'line_quote' in row:item['split_caption']=row['caption']
        return item

    def panel(self,n,figure_id,rect,condition,*,check):
        """When the figure has no usable text layer, record a visual checklist with the crop."""
        ensure(isinstance(check,str) and len(check.strip())>=6,'specify the visual check needed for this raster panel')
        return dict(self.crop(n,figure_id,rect,condition,[]),visual_labels=check)

    def equation(self,n,number,rect,condition,*,check,retain=()):
        """Preserve the original formula image and record the symbol-level reading to verify."""
        ensure(str(number).strip() and isinstance(check,str) and len(check.strip())>=6,'identify equation and symbols')
        return dict(self.crop(n,'Eq. '+str(number),rect,condition,list(retain)),equation_number=str(number),
                    visual_labels=check)

    def intervals(self,rows,*,measure,interval,axis,derived=None):
        """Source location, label, point, lower bound, upper bound. All observations as literal decimal strings."""
        from projection import range_plot
        return range_plot(self,rows,measure,interval,axis,derived)

    def matrix(self,headers,rows,*,widths=None,pt=17,focus=(),numeric=False,symbols=(),estimates=(),column_sources=(),labelled=(),shown=None):
        """Bind literal cells, including precision and ±, to their physical source rows.
        Each row is (line address, display label, text, text, ...). No implicit substitutions."""
        data=[list(map(str,headers))]
        refs=[]
        for loc,label,*cells in rows:
            ref=self.at(loc)
            vals=[str(v) for v in cells]
            ensure(len(vals)==len(headers)-1 and label,'bad matrix width or row label')
            data.append([label,*vals])
            ref.update(display_row=len(data)-1,display_header=list(data[0]),display_cells=list(data[-1]))
            refs.append(ref)
        ensure(refs,'no rows')
        if labelled:
            import hashlib
            from slide_guard import figure
            ensure(not (estimates or symbols or column_sources),'keep manual printed labels in a separate table')
            ensure(shown and shown.get('kind')=='paper_figure' and not shown.get('equation_number')
                   and Path(shown['file']).resolve()==self.path,'display the original figure next to its transcribed values')
            pg=shown['page']
            view=self.desk/f'p{pg}.view.json';im=self.desk/f'p{pg}.png'
            ensure(view.is_file() and im.is_file(),f'先运行 show {pg}，逐格核对原图上印出的标注。')
            proof=load(view)
            ensure(proof==dict(page=pg,paper_sha256=self.digest,view_sha256=sha(im)),'recreate the original page view')
            image=hashlib.sha256(figure(shown,self.path.parent)).hexdigest()
            for r,loc,reason in labelled:
                ensure(0<r<len(data) and rows[r-1][0]==loc,'figure label row or source changed')
                ref=refs[r-1]
                ensure('printed_labels' not in ref and shown.get('caption_address',loc)==loc,'use the same caption once per row')
                record=dict(address=loc,basis=reason,figure_id=shown['figure_id'],clip_pt=shown['clip_pt'],
                            image_sha256=image,mode='manual figure transcription',values=data[r][:],headers=headers[:],**proof)
                ref['printed_labels']=record
                ensure(label_check(ref),'核查图号、图注首行和同页原图。图上必须清晰印有全部数值，不能用曲线估值。')
            print('Manual figure labels, verify all cells against the adjacent image',shown['figure_id'])
        for r,addresses,reason in estimates:
            ensure(0<r<len(data) and len(addresses) in (1,len(headers)-1),'check estimate row width')
            for c,val in enumerate(data[r][1:],1):
                addr=addresses[c-1] if len(addresses)>1 else addresses[0]
                caption=self.at(addr);pg=caption['page']
                view=self.desk/f'p{pg}.view.json';im=self.desk/f'p{pg}.png'
                ensure(view.is_file() and im.is_file(),f'first run show {pg} and inspect the original plot')
                proof=load(view)
                ensure(proof==dict(page=pg,paper_sha256=self.digest,view_sha256=sha(im)),'recreate the original page view')
                record=dict(value=val,header=headers[c],row=data[r][0],caption=caption['quote'],address=addr,basis=reason,**proof)
                ensure(estimate_check(record,refs[r-1],c),'use a figure caption, labelled ≈ estimate and specific reading basis')
                refs[r-1].setdefault('graph_estimates',{})[str(c)]=record
        for pos,raw,why in symbols:
            m=re.fullmatch(r'R([1-9]\d*)C([1-9]\d*)',pos,re.I)
            ensure(m,'use a table cell like R1C1')
            r,c=map(int,m.groups())
            ensure(r<len(data) and c<len(data[0]),'missing cell '+pos)
            ref=refs[r-1];pg=ref['page']
            view=self.desk/f'p{pg}.view.json';im=self.desk/f'p{pg}.png'
            ensure(view.is_file() and im.is_file(),f'first run show {pg} and verify the actual printed symbol')
            proof=load(view)
            ensure(proof==dict(page=pg,paper_sha256=self.digest,view_sha256=sha(im)),'recreate the original page view')
            records=ref.setdefault('symbol_checks',{})
            ensure(str(c) not in records,'duplicate visual correction '+pos)
            records[str(c)]=dict(raw=raw,printed=str(data[r][c]),evidence=why,**proof)
            ensure(symbol_check(records[str(c)],ref,c),'only transcribe a checked symbol with an unchanged magnitude and a precise row/column locator')
        # Each cited line must support its own columns. Never concatenate a bag of values.
        done=set()
        for r,addresses,reason in column_sources:
            ensure(0<r<len(data) and r not in done and len(addresses)==len(headers)-1,'check column source count')
            done.add(r)
            first=refs[r-1]
            ensure(not first.get('graph_estimates') and not first.get('symbol_checks'),'keep cross-table rows separate from estimates and symbol corrections')
            ensure(addresses[0]==rows[r-1][0] and len(set(addresses))>1 and len(str(reason).strip())>=10,'state the matching conditions')
            for pos,addr in enumerate(dict.fromkeys(addresses)):
                ref=first if pos==0 else self.at(addr)
                ref.update(display_row=r,display_header=list(data[0]),display_cells=list(data[r]),
                           display_columns=[j for j,v in enumerate(addresses,1) if v==addr],join_basis=reason)
                if pos:refs.append(ref)
        check=bind_rows(data,refs)
        ensure(not check['issues'],'verify matrix [row, column, value, page, original]: '+str(check['issues'])+'\n含数字的格子须逐字保留精度、符号和 ±。请把单位放在表头，译写的图号放在图注。')
        return refs,dict(kind='table',rows=data,table_style=dict(font=self.font,head=self.accent,pt=pt,
                         widths=widths,focus=[list(v) for v in focus],numeric=numeric))

    def table(self,labels,columns,*,first='组别',pt=17,widths=None,highlight=(),difference=None):
        """Explicit ordered source fields. Optionally a difference between two compatible columns."""
        from table_voice import across_columns
        rows=self.data(labels,columns)
        ensure(len(set(label for _,_,label in labels))==len(labels) and
               len(set(label for _,label,_ in columns))==len(columns),'supply unique row names and metric names')
        table=self.display(rows,first=first,pt=pt,widths=widths,highlight=highlight)
        if difference:
            a,b,name=difference
            ensure(all(type(j)==int and 1<=j<=len(columns) for j in (a,b)) and a!=b and name,
                   'difference=(displayed column,reference column,label), 1-based, exclude row names')
            unit=columns[a-1][2]
            ensure(unit==columns[b-1][2] and unit,'write both source units and ensure the same measure and scale')
            label=('pp' if self.lang=='en' else '百分点') if unit in ('%','％') else unit
            title=(name+' (derived)' if self.lang=='en' else '复算'+name)+f' ({label})'
            ensure(title not in table['rows'][0],'derived column duplicates an existing header')
            calc=dict(minuend=a,subtrahend=b,unit=unit,header=title,
                      source_headers=list(table['rows'][0]),rows=[])
            for j,row in enumerate(table['rows'][1:],1):
                value=across_columns(row,a,b)
                calc['rows'].append(dict(label=row[0],left=row[a],right=row[b],value=value,
                    page=rows[j-1]['page'],lines=rows[j-1].get('lines')))
                row.append(value)
            table['rows'][0].append(title)
            table['difference']=calc
        return rows,table

    def section(self,title,point,talk,core,credit,seconds,*,detail=(),exhibit=None,pair=None,
                more=(),role=None,qa=None,**kw):
        """Build a report page from the finding, the spoken explanation and source locators.
        The claim is written once. core is its direct evidence. more can support the method or Q&A."""
        ensure(point and talk and credit,'provide a claim, spoken explanation and credit')
        if isinstance(detail,str):detail=[detail]
        if isinstance(detail,dict):detail=list(detail.items())
        if isinstance(exhibit,tuple) and len(exhibit)==2:
            rows,exhibit=exhibit
            more=[more,rows]
            if not core:core=rows
        ensure(core,'supply exact source lines for the main finding')
        if pair:
            ensure(not exhibit and not detail and len(pair) in (2,3) and all(
                   isinstance(e,dict) and e.get('kind') in ('image','paper_figure') and isinstance(t,str) and t.strip()
                   for e,t in pair),'use two or three figures with separate short captions, no additional paragraphs or tables')
            if len(pair)==3:
                ensure(all(e.get('kind')=='paper_figure' and e.get('clip_pt') for e,_ in pair),
                       'the three-panel view needs three original PDF regions')
                ensure(len({(e['page'],tuple(e['clip_pt'])) for e,_ in pair})==3,
                       'choose three distinct regions after checking the original pages')
            kw['paired_exhibits']=pair
            for e,_ in pair:
                if e.get('caption_address'):more=[more,e['caption_address']]
        focus=self.refs(core)
        refs=[]
        side=kw.get('side_figure')
        if side and side.get('caption_address'):more=[more,side['caption_address']]
        for panel in ([e for e,_ in pair] if pair else [exhibit,side]):
            if isinstance(panel,dict) and panel.get('split_caption'):
                refs.append(self.ref(panel['page'],panel['split_caption']))
        for q in focus+self.refs(more):
            if q not in refs:refs.append(q)
        if role is None:
            if re.search(r'结论|讨论|展望|conclusion|discussion',title,re.I):role='close'
            elif re.search(r'思路|方法|设计|实验条件|protocol|methods?|design',title,re.I):role='method'
            elif re.search(r'背景|动机|目的|background|motivation',title,re.I):role='question'
            else:role='result' if exhibit or pair else 'explain'
        p=self.page(title,talk,refs,credit,[point,*detail],seconds,exhibit=exhibit,qa=qa,
                    core=focus,role=role,point=1,report_layout=True,**kw)
        return p

    def page(self,title,notes,refs,credit,blocks,seconds,*,role=None,qa=None,focus=(),core=None,pin=None,percent_bars=None,denominators=None,setup=None,**kw):
        if kw.get('keep_clear'):kw['keep_clear']=guarded(kw['keep_clear'])
        # One source of truth: point=1 means the first full body text, not a retyped sentence.
        if type(kw.get('point')) is int:
            n=kw['point']
            seq=([blocks] if isinstance(blocks,str) else list(blocks.values()) if isinstance(blocks,dict) else list(blocks))
            ensure(1<=n<=len(seq),'point= uses a 1-based body paragraph, never a heading or Q&A')
            unit=seq[n-1]
            kw['point']=unit if isinstance(unit,str) else unit[1]
            ensure(kw['point'].strip(),'empty paragraph for point')
        show=kw.get('exhibit')
        if pin is not None:
            from readout import apply
            title,notes,auto=apply(title,notes,kw,pin,self.lang)
            focus=focus or auto
        ensure('when' not in kw and not any(k in title+notes for k in ('{{gap}}','{{values}}','{{condition}}','{{when}}','{{counter}}')),'specify pin and comparison')
        from table_voice import attach,projection_text
        title,notes,qa,bound=attach(title,notes,qa,show)
        blocks,point,bound=projection_text(blocks,kw.get('point'),show,bound)
        if point is not None:kw['point']=point
        if bound:
            kw['cell_fields']=bound
            # Preserve explicit author highlights. Otherwise expose the first linked cell(s).
            if not focus and not show.get('table_style',{}).get('focus'):
                reading=next((r for r in bound['reads'] if r['field'].startswith('body')),bound['reads'][0])
                focus=[v['at'] for v in reading['cells']]
        if show:show=kw['exhibit']=deepcopy(show)
        if percent_bars is not None:
            from projection import configure
            configure(show,percent_bars,self.occasion)
        role=role or ('result' if show else 'explain')
        if show and show.get('kind')=='table' and show.get('table_style'):
            st=show['table_style']
            st.setdefault('numeric',True)
            if st.get('head')==self.accent:st['head']=self.table_accent
            st.setdefault('emphasis',self.table_accent)
            st.setdefault('tint',self.table_tint)
            if self.table_palette and not st.get('percent_bars'):
                st.setdefault('palette',self.table_palette)
            if focus:st['focus']=[list(v) for v in focus]
            for r,c in st.get('focus',[]):
                ensure(0<r<len(show['rows']) and 0<c<len(show['rows'][0]),'highlight cells are one-based (row,col)')
        refs=complete(self,credit,self.refs(refs))
        if show and show.get('caption_address'):
            caption=self.at(show['caption_address'])
            if not any(v['page']==caption['page'] and norm(caption['quote']) in norm(v['quote']) for v in refs):
                refs.append(caption)
        from table_voice import document_counts
        document_counts(bound,denominators,refs,self.at)
        if show and show.get('ranges'):
            from projection import link_ranges
            link_ranges(show,self,refs,credit,blocks)
        if setup is not None:
            from reading import attach_setup
            notes,kw['setup_note']=attach_setup(self,refs,setup,notes)
            if bound and 'speech' in bound['templates']:
                bound['templates']['speech']=bound['templates']['speech'].replace('{{setup}}',kw['setup_note']['text'])
            if role=='explain' and not show:role='protocol'
        ensure('{{setup}}' not in notes,'supply setup=(source_addresses, short_screen_sentence)')
        if core:
            keys=self.refs(core)
            for k in keys:
                if k not in refs:refs.append(k)
            kw['core_indices']=[refs.index(k) for k in keys]
        try:
            p=super().page(title,notes,refs,credit,blocks,seconds,role=role,**kw)
        except (ValueError,KeyError) as e:
            raise ValueError(f'Slide {len(self.pages)+1} {title}: {e}') from e
        foot=next(o['text'] for o in p['items'] if o.get('name')=='citation')
        return self._note(p,qa,foot)

    @staticmethod
    def sentence(page,template):
        """For a manually placed text box *after* its native table has been added."""
        from table_voice import projection_text
        tables=[o for o in page['items'] if o.get('kind')=='table']
        ensure(len(tables)==1,'one native table is needed for a linked sentence')
        text,_,spec=projection_text(template,None,tables[0],deepcopy(page.get('cell_fields')))
        if spec:page['cell_fields']=spec
        return text

    def draft(self,run='run1',*,stage=None,limit=True,probe=False,export=False):
        from rehearsal import rehearsal
        from contract import preflight
        if not probe:
            from typeflow import finish_text
            finish_text(self)
            composition.add_numbers(self,getattr(self,'numbering',False))
        preview=dict(case_id=self.case_id,pages=self.pages,audience=self.audience,template=str(self.template))
        preflight(preview,Path.cwd(),self.case_file)
        checks=rehearsal(self.pages,self.brief)
        from rehearsal import sync_issues
        faults=[f'第 {i} 页　{issue}' for i,page in enumerate(self.pages,1) for issue in sync_issues(page)]
        if faults:print(*faults,sep='\n')
        print(checks['overview'])
        for notice in checks['review']:print('Read',notice)
        if probe or checks['conflicts']:
            for issue in checks['conflicts']:print('Source mismatch',issue)
        ensure(probe or not checks['conflicts'],'resolve source discrepancies first')
        ppt=super().draft(run,stage=stage,probe=probe,limit=limit)
        if probe:return ppt
        self.selection.write(self,run)
        from rehearsal import handout
        handout(load(Path(run).with_name(Path(run).name+'-plan.json')),Path(run))
        print('Read the projected text and the adjoining spoken sentences in',Path(run)/'story.md')
        if faults:
            save(Path(run)/'source-revisions.json',faults)
            raise ValueError('先保留未验收稿，修订后另存再导出。'+' '.join(faults[:5]))
        if export:
            import proof
            proof.render(Path(run),export if isinstance(export,str) else 'auto')
            flow.review(Path(run),compact=True)
        return ppt

def label_check(ref):
    """Check a record of a manual transcription. Image contents still require visual inspection."""
    x=ref.get('printed_labels')
    if not isinstance(x,dict) or x.get('mode')!='manual figure transcription':return False
    pg=x.get('page')
    if type(pg)!=int or pg!=ref.get('page') or len(str(x.get('basis','')).strip())<12:return False
    if not all(re.fullmatch('[a-f0-9]{64}',str(x.get(k,''))) for k in ('image_sha256','view_sha256','paper_sha256')):return False
    addr=str(x.get('address',''))
    if not re.fullmatch(str(pg)+r'\.[1-9]\d*',addr):return False
    line=int(addr.split('.')[1])
    if 'lines' in ref and ref['lines']!=[line,line]:return False
    if ref.get('original_locator',addr)!=addr:return False
    m=re.match(r'(?i)^\s*(?:fig(?:ure)?\.?|图)\s*([sA]?\d+(?:\.\d+)*)(?=\s|[.:：。|–—])',ref.get('quote',''))
    if not m or not re.fullmatch(r'(?i)(?:fig(?:ure)?\.?|图)\s*'+re.escape(m[1])+r'[a-z]?',str(x.get('figure_id','')).strip()):return False
    rect=x.get('clip_pt')
    if not (isinstance(rect,list) and len(rect)==4 and all(type(v)in(int,float) and math.isfinite(v) for v in rect)
            and min(rect[:2])>=0 and min(rect[2:])>=10):return False
    values=x.get('values')
    return bool(isinstance(values,list) and len(values)>1 and values==ref.get('display_cells')
                and x.get('headers')==ref.get('display_header') and len(x.get('headers') or [])==len(values)
                and not any(k in ref for k in ('display_columns','graph_estimates','symbol_checks'))
                and all(re.fullmatch(r'[-−+]?\d+(?:[.]\d+)?[%％]?',str(v)) for v in values[1:]))

def check_printed(refs,panels,shapes):
    """Require the recorded crop, without further cropping, beside the transcribed table."""
    faults=[]
    for ref in refs:
        if 'printed_labels' not in ref:continue
        if not label_check(ref):
            faults.append('invalid manual label record')
            continue
        x=ref['printed_labels']
        if shapes is not None:
            pics=[s for s in shapes if s.get('image')==x['image_sha256']]
            if len(pics)!=1 or any(abs(c)>.0001 for c in pics[0].get('crop',[])):
                faults.append('missing or modified original image next to transcribed labels')
        if panels is not None and not any(p.get('kind')=='paper_figure' and all(
                p.get(k)==x[k] for k in ('page','clip_pt','figure_id')) for p in panels):
            faults.append('wrong figure, source page or bounds for transcribed labels')
    return list(dict.fromkeys(faults))

def estimate_check(x,ref,c):
    """Validate the record of a visual estimate, not the unknown true value."""
    if not isinstance(x,dict) or len(x.get('basis','').strip())<10:return False
    if not all(re.fullmatch('[a-f0-9]{64}',x.get(k,'')) for k in ['view_sha256','paper_sha256']):return False
    if not re.match(r'(?i)^\s*(?:Fig(?:ure)?\.?|图)\s*[sA]?\d',x.get('caption','')):return False
    if not x.get('address','').startswith(str(x.get('page'))+'.'):return False
    return bool(re.fullmatch(r'≈\s*[-−+]?\d+(?:\.\d+)?%?',x.get('value','')) and
                x.get('value')==str(ref['display_cells'][c]) and x.get('row')==ref['display_cells'][0] and
                x.get('header')==ref['display_header'][c])

def symbol_check(x,ref,c):
    """Never guess PDF font encoding. Permit a documented symbol read from a rendered original only."""
    if not isinstance(x,dict) or x.get('page')!=ref.get('page') or len(x.get('evidence','').strip())<8:return False
    if not all(re.fullmatch('[a-f0-9]{64}',x.get(k,'')) for k in ['view_sha256','paper_sha256']):return False
    raw=x.get('raw','').strip()
    if not raw or not re.search(r'(?<![\d.+\-−])'+re.escape(raw)+r'(?![\d]|\.\d)',ref['quote']):return False
    val=x.get('printed','')
    if not val or str(ref['display_cells'][c])!=val:return False
    # Some math fonts extract a printed minus as 2, < as comma, and > as period.
    a=raw.replace(' ','');b=val.replace(' ','').replace('−','-')
    return bool(re.fullmatch(r'[-<>≤≥]\d+(?:\.\d+)?',b) and a!=b and
                (a==b[1:] or (a[1:]==b[1:] and (a[0],b[0]) in
                 (('2','-'),(',','<'),('.','>'),('#','≤'),('$','≥')))))

def bind_rows(data,refs):
    """Do not claim semantic agreement from numeric matches. Keep the exact chosen rows visible."""
    checked,issues=[],[]
    split={};versions={}
    for ref in refs:
        if 'display_columns' not in ref:continue
        i=ref.get('display_row')
        if type(i)!=int or not 0<i<len(data):
            issues.append(['invalid joined row',i])
            continue
        cols=ref['display_columns']
        if not isinstance(cols,list) or not cols or not all(type(c)is int and 0<c<len(data[0]) for c in cols):
            issues.append([i,'invalid column mapping'])
            continue
        split.setdefault(i,[]).extend(cols)
        # Conservative literal row key. Refuse partial model names, translated labels and multirow ranges.
        import unicodedata
        key=unicodedata.normalize('NFKC',str(data[i][0]).strip())
        quote=unicodedata.normalize('NFKC',ref.get('quote','').strip())
        if not key or not re.match(re.escape(key)+r'(?=$|\s|[(:\[|])',quote):
            issues.append([i,'exact row key must begin each source line',key,quote[:100]])
        suffix=quote[len(key):].lstrip()
        tag=re.match(r'\(([^()]{1,90})\)',suffix)
        if tag:
            versions.setdefault(i,set()).add(' '.join(tag[1].split()))
        span=ref.get('lines')
        if (span and span[0]!=span[1]) or len(str(ref.get('join_basis','')).strip())<10:
            issues.append([i,'specify one original line per column and explain the shared conditions'])
    for i,cols in split.items():
        if len(versions.get(i,[]))>1:issues.append([i,'changed qualifier after shared row key',sorted(versions[i])])
        if sorted(cols)!=list(range(1,len(data[0])))or any(
                r.get('display_row')==i and 'display_columns'not in r for r in refs):
            issues.append([i,'each data column needs exactly one source line'])
    for ref in refs:
        if 'display_row' not in ref:continue
        i=ref['display_row']
        if i<1 or i>=len(data):
            issues.append([i,'row absent'])
            continue
        if ref.get('display_header') and ref['display_header']!=data[0]:
            issues.append([i,'header changed',ref['display_header'],data[0]])
        if ref.get('display_cells') and ref['display_cells']!=data[i]:
            issues.append([i,'row changed',ref['display_cells'],data[i]])
        if 'printed_labels' in ref:
            if not label_check(ref):issues.append([i,'changed manually transcribed figure labels'])
            continue
        def canonical(s):
            t=' '.join(numeric_text(s).split()).replace('−','-').replace('％','%')
            t=re.sub(r'\s*±\s*','±',t)
            t=re.sub(r'(?<=\d)\s+%',r'%',t)
            return re.sub(r'(?<=\d),(?=\d{3}(?:\D|$))','',t)
        original=canonical(ref['quote'])
        # Some TeX PDFs expose a thin space before the decimal point.
        original=re.sub(r'(?<=\d) +\.(?=\d)','.',original)
        for j,value in enumerate(data[i][1:],1):
            if 'display_columns' in ref and j not in (ref['display_columns'] or []):continue
            est=ref.get('graph_estimates',{}).get(str(j))
            if est is not None:
                if not estimate_check(est,ref,j):issues.append([i,j,value,'changed plot estimate'])
                continue
            visual=ref.get('symbol_checks',{}).get(str(j))
            if visual is not None:
                if not symbol_check(visual,ref,j):issues.append([i,j,value,'verify the recorded sign against the rendered PDF'])
                else:print('Manual symbol transcription; inspect original',ref['page'],visual['raw'],value)
                continue
            v=canonical(str(value))
            if not re.search(r'\d',v):continue
            # Units with superscripts may use a distinct TeX text layer. Check the value here, units separately.
            if re.fullmatch(r'(?i)单位|量纲|units?',str(data[0][j]).strip()) and re.match(r'[A-Za-zµμΩ℃°]',v):
                continue
            # Check literal, non-truncated numeric tokens. A longer value is not a match.
            left=r'(?<![0-9.+\-])' if re.match(r'[+\-\d]',v) else ''
            right=r'(?![0-9]|\.\d|[eE][+\-]?\d)' if re.search(r'\d$',v) else ''
            if '±' in original and '±' not in v and re.fullmatch(r'[+\-]?\d+(?:\.\d+)?',v):
                if re.search(left+re.escape(v)+r'±',original) and not any('误差' in str(h) or '不确定' in str(h) or str(h).lower() in ('sd','se','uncertainty') for h in data[0][2:]):
                    print('Check separately reported ± uncertainty for',v,'at p.',ref['page'])
            if not re.search(left+re.escape(v)+right,original):
                issues.append([i,j,value,ref['page'],ref['quote'][:145]])
            else:checked.append([i,j,value,ref['page'],ref.get('lines')])
    return dict(cells=checked,issues=issues)


def manuscript(source,desk='desk',*,excerpts=None):
    """Compile explicit scientific statements, never execute code inside a manuscript."""
    from verify_result import load as read_json
    data=read_json(Path(source))
    ensure(isinstance(data,dict),'supply a JSON object with byline and slides')
    pages=data.pop('slides',None)
    ensure(isinstance(pages,list) and pages,'slides must be a nonempty array, cover first')
    use_cover=data.pop('cover',True)
    ensure(type(use_cover) is bool,'cover must be true or false')
    numbering=data.pop('numbers','auto')
    ensure(numbering=='auto' or isinstance(numbering,bool),'numbers is auto, true or false')
    allowed={'byline','mode','layout','cover_layout','lang','master','font','terms','title_pt','body_pt',
             'footer_pt','ink','title_color','accent','muted','table_head','table_tint','table_body','balance','dark_ends','keep_clear','audience'}
    ensure(set(data)<=allowed,'unknown presentation options: '+str(sorted(set(data)-allowed)))
    b=Session(desk=desk,excerpts=excerpts,**data)
    b.numbering=numbering
    def picture(x):
        if isinstance(x,list):
            ensure(2<=len(x)<=4,'fig=[caption line, visual check, optional crop, optional panel letter]')
            return b.fig(x[0],x[1],rect=x[2] if len(x)>2 else None,part=x[3] if len(x)>3 else '')
        ensure(isinstance(x,dict),'figure must be a list or object')
        if 'address' in x:return b.fig(**x)
        if 'equation' in x:
            x=dict(x)
            return b.equation(number=x.pop('equation'),**x)
        return b.panel(**x)
    def exhibit(q):
        keys=[s for s in ('fig','pair','table','matrix','intervals') if s in q]
        if len(keys)==2 and 'fig' in keys and ('matrix' in keys or 'table' in keys):
            q['side_figure']=picture(q.pop('fig'));keys.remove('fig')
        ensure(len(keys)<=1,'choose one figure and/or a short table, two or three panels, or intervals')
        if not keys:return
        kind=keys[0]
        val=q.pop(kind)
        if kind=='pair':
            ensure(isinstance(val,list) and len(val) in (2,3) and all(isinstance(t,list) and len(t)==2 for t in val),
                   'pair expects two or three [figure, short caption] entries')
            q['pair']=[(picture(pic),caption) for pic,caption in val]
        elif kind=='fig':
            q['exhibit']=picture(val)
        else:
            ensure(isinstance(val,dict),kind+' expects named fields')
            if kind=='matrix':
                ensure('shown' not in val,'use the displayed side figure')
                if val.get('labelled'):val=dict(val,shown=q.get('side_figure'))
            q['exhibit']=getattr(b,kind)(**val)
    for i,entry in enumerate(pages,1):
        try:
            ensure(isinstance(entry,dict),'use a JSON object per slide')
            q=dict(entry)
            common={'title','core','credit','talk','seconds'}
            fields=common|({'authors'} if i==1 and use_cover else {'point'})
            missing=sorted(k for k in fields if not q.get(k))
            ensure(not missing,'required fields: '+', '.join(missing))
            ensure(type(q['seconds']) in (int,float) and q['seconds']>0,'positive main presentation time in seconds')
            allowed=fields|{'fig','qa'}|({'subtitle','share','why','decision'} if i==1 and use_cover else {
                'more','detail','pair','table','matrix','intervals','role','side','fraction','table_id',
                'caption_position','setup','study','why','decision','focus','percent_bars','denominators'})
            ensure(set(q)<=allowed,'unknown fields: '+str(sorted(set(q)-allowed)))
            exhibit(q)
            if i==1 and use_cover:
                b.cover(q.pop('title'),q.pop('subtitle',''),q.pop('authors'),q.pop('talk'),q.pop('core'),
                        q.pop('credit'),q.pop('seconds'),**q)
            else:
                ensure(q.get('detail') or q.get('exhibit') or q.get('pair'),
                       'give a supporting comparison or condition in detail, or add a figure or native table')
                b.section(**q)
        except (ValueError,TypeError,KeyError,AttributeError,IndexError) as exc:
            raise ValueError(f'Slide {i}: {exc}') from exc
    return b


def main():
    import argparse
    ap=argparse.ArgumentParser(description='Build one editable report from authored JSON. No extra template or rendering service.')
    ap.add_argument('source',type=Path)
    ap.add_argument('run',type=Path)
    ap.add_argument('--desk',type=Path,default=Path('desk'))
    ap.add_argument('--stage',type=Path)
    ap.add_argument('--excerpts',type=Path,help='Check a prior run’s literal passages and figure frames on the identical PDF before re-use')
    ap.add_argument('--export',nargs='?',const='auto',default=False,choices=['powerpoint','libreoffice','auto'])
    ap.add_argument('--probe',action='store_true')
    a=ap.parse_args()
    try:
        b=manuscript(a.source,a.desk,excerpts=a.excerpts)
        b.draft(a.run,stage=a.stage,probe=a.probe,export=a.export)
    except Exception as ex:
        print(type(ex).__name__,str(ex)[:1400],file=sys.stderr)
        if (a.run/'presentation.pptx').is_file():
            print('Source exists. Keep this run. Inspect its stage before deciding whether to re-export.',file=sys.stderr)
        raise SystemExit(2)

if __name__=='__main__':main()
