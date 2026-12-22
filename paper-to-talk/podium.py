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
    def __init__(self,desk='desk',*,mode=None,layout=None,master=0,lang='zh',byline='',terms=None,excerpts=None,balance=True,trace_captions=True,dark_ends=None,**style):
        self.desk=d=Path(desk)
        info,case,p,t=intake.read(d)
        opts=load(d/'layouts.json') if not master else composition.frames(t,master)
        frame=next((r for r in opts if layout is None or r['layout']==layout),None)
        ensure(frame,'inspect template and choose another layout, or use flow.Talk')
        self.frame=frame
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
        from palette import styles
        self.table_accent=styles(frame,self.occasion,style)
        style['keep_clear']=guarded(style.get('keep_clear',[]))+frame['bands']
        super().__init__(case,layout=frame['layout'],master=master,inputs=dict(paper=p,template=t),**style)
        from excerpts import Selection
        self.selection=Selection(self,excerpts)
        self.balance=balance
        self.trace_captions=trace_captions
        if self.title_slot is None:
            self.title_box=list(frame['title_box']) if frame['title_slot'] is None else [*frame['safe'][:3],self.title_pt*1.53/72]
            self.title_box[3]=max(self.title_box[3],self.title_pt*1.53/72)
        self.brief.update(font=self.font,layout=frame['name'],master=self.master)
        print('Layout',self.layout,self.brief,'body area',self.area)
        if frame['check_background']:print('Verify title area and inherited artwork against actual template.')
    def at(self,key):
        return self.selection.read(self,key,super().at)

    def credit(self,s,pages):
        head=(self.byline+'   ' if self.byline else '')+s.strip()
        if self.path.suffix.lower()!='.pdf':return head
        pages=sorted(set(pages))
        return head+'   PDF '+('p. ' if len(pages)==1 else 'pp. ')+pagestr(pages)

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

    def cover(self,title,subtitle,authors,notes,refs,credit,seconds=20,*,qa=None,exhibit=None,share=.39):
        """Question or title, original paper or plain-language subtitle, authors and actual edition."""
        refs=complete(self,credit,self.refs(refs))
        ensure(not self.pages and refs and title and authors and credit,'start with identified paper, authors and sources')
        x,y,w,h=self.frame['safe']
        if self.zones:
            choices=composition.clear([x,y,w,h],self.zones)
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
        p=dict(role='cover',master=self.master,layout=self.layout,claim=title,notes=notes,sources=refs,items=items,
               seconds=seconds,keep_clear=self.keep_clear,must_show=[title])
        self.pages.append(self._note(p,qa,foot))
        return p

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

    def matrix(self,headers,rows,*,widths=None,pt=17,focus=(),numeric=False):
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
        check=bind_rows(data,refs)
        ensure(not check['issues'],'verify matrix source precision, labels or ± values: '+str(check['issues']))
        return refs,dict(kind='table',rows=data,table_style=dict(font=self.font,head=self.accent,pt=pt,
                         widths=widths,focus=[list(v) for v in focus],numeric=numeric))

    def page(self,title,notes,refs,credit,blocks,seconds,*,role=None,qa=None,focus=(),core=None,pin=None,percent_bars=None,denominators=None,setup=None,**kw):
        if kw.get('keep_clear'):kw['keep_clear']=guarded(kw['keep_clear'])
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
                focus=[v['at'] for v in bound['reads'][0]['cells']]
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
            st.setdefault('tint','F8E8DE' if self.occasion=='competition' else 'DAEDF2')
            if focus:st['focus']=[list(v) for v in focus]
            for r,c in st.get('focus',[]):
                ensure(0<r<len(show['rows']) and 0<c<len(show['rows'][0]),'highlight cells are one-based (row,col)')
        refs=complete(self,credit,self.refs(refs))
        from table_voice import document_counts
        document_counts(bound,denominators,refs,self.at)
        if show and show.get('ranges'):
            from projection import link_ranges
            link_ranges(show,self,refs,credit,blocks)
        if setup is not None:
            from reading import attach_setup
            notes,kw['setup_note']=attach_setup(self,refs,setup,notes)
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
        preview=dict(case_id=self.case_id,pages=self.pages,audience=self.audience,template=str(self.template))
        preflight(preview,Path.cwd(),self.case_file)
        checks=rehearsal(self.pages,self.brief)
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
        if export:
            import proof
            proof.render(Path(run),export if isinstance(export,str) else 'auto')
            flow.review(Path(run),compact=True)
        return ppt

def bind_rows(data,refs):
    """Do not claim semantic agreement from numeric matches. Keep the exact chosen rows visible."""
    checked,issues=[],[]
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
        canonical=lambda s:re.sub(r'\s*±\s*','±',' '.join(numeric_text(s).split())).replace('−','-')
        original=canonical(ref['quote'])
        # Some TeX PDFs expose a thin space before the decimal point.
        original=re.sub(r'(?<=\d) +\.(?=\d)','.',original)
        for j,value in enumerate(data[i][1:],1):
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
