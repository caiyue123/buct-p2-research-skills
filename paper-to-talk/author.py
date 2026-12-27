"""Optional authoring helpers. All page content comes from the current case."""
from pathlib import Path
import re, argparse, logging
from pageflow import clear,lines,arrange,measure
from copy import deepcopy
from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER
from deck import norm,box,ensure,extract,save,make,inventory
from evidence import numeric_fields,dec
from slide_guard import protected

def scan(paper, template, out):
    out=Path(out)
    out.mkdir(exist_ok=False,parents=True)
    document=extract(Path(paper))
    from scope_guard import definition_pairs
    linked=definition_pairs(document)
    save(out/'definitions.json',linked)
    if linked:
        print('Check both the group rule and how its input is measured. Read definitions.json before drafting.')
        for row in linked[:3]:print(row['term'],row['classification'],row['method'])
    ppt=Presentation(str(template))
    from presave import automatic_numbers
    layouts=[]
    for mi,m in enumerate(ppt.slide_masters):
        for li,l in enumerate(m.slide_layouts):
            sl=ppt.slides.add_slide(l)
            layouts.append(dict(master=mi,layout=li,name=l.name,auto_numbers=automatic_numbers(sl),
                slots=[(s.placeholder_format.idx,str(s.placeholder_format.type),box(s)) for s in sl.placeholders],
                fixed=protected(sl,ppt.slide_width,ppt.slide_height)))
    cues=r"(?i)^(?:(?:fig(?:ure)?\.?|table|tab\.?|图|表)\s*[s\dIVX]+|(?:[0-9.]+\s+)?(?:abstract|introduction|methods?|results?|discussion|limitations?|conclusions?|summary|摘要|结果|讨论|结论|局限))"
    for n,t in enumerate(document,1):
        (out/f"{n}.txt").write_text(" ".join(t.split()),encoding='utf8')
    save(out/'index.json',dict(size=[ppt.slide_width.inches,ppt.slide_height.inches],
        layouts=layouts,pages=[dict(page=i,characters=len(t),cues=[x[:130] for x in map(str.strip,t.splitlines())
        if re.match(cues,x)][:14]) for i,t in enumerate(document,1)]))
    print('Open index.json and physical-page text files. Check order, headings, tables and figures against source renders.')

def fit(s,w,h,pt,minimum):
    """Optional manual size probe. Automatic flow keeps all configured sizes."""
    for size in range(pt,minimum-1,-1):
        if lines(s,w,size)*size*1.47<=h*72:return size
    raise ValueError(f'cannot fit at {minimum} pt: {s[:45]}')

class Book:
    def __init__(self,paper,template,case_id,audience,*,layout,master=0,font=None,
                 accent='006967',ink='132E43',muted='345264',area=None,title_slot='auto',title_color=None,
                 title_pt=27,body_pt=18,footer_pt=12,case_file=None,keep_clear=()):
        self.case_file=Path(case_file).resolve() if case_file else None
        self.path=Path(paper).resolve()
        self.template=Path(template).resolve()
        self.case_id,self.audience=case_id,audience
        self.doc=[' '.join(t.split()) for t in extract(self.path)]
        self.pages=[]
        self.layout,self.master=layout,master
        self.font,self.accent,self.ink,self.muted=font,accent,ink,muted
        self.title_color=title_color
        self.title_pt,self.body_pt,self.footer_pt=title_pt,body_pt,footer_pt
        p=Presentation(str(template))
        self.size=w,h=p.slide_width.inches,p.slide_height.inches
        ensure(0<=master<len(p.slide_masters) and 0<=layout<len(p.slide_masters[master].slide_layouts),'unknown master or layout')
        ensure(title_pt>=20 and body_pt>=15 and footer_pt>=11,'check sizes against brief, suggested minima 20/15/11 pt')
        sample=p.slides.add_slide(p.slide_masters[master].slide_layouts[layout])
        self.keep_clear=list(keep_clear)
        self.zones=protected(sample,p.slide_width,p.slide_height)+self.keep_clear
        slots={s.placeholder_format.idx:box(s) for s in sample.placeholders
               if s.placeholder_format.type in (PP_PLACEHOLDER.TITLE,PP_PLACEHOLDER.CENTER_TITLE) and box(s)}
        if title_slot=='auto':
            title_slot=next(iter(slots),None)
        self.title_slot=title_slot
        if title_slot is not None:
            ensure(title_slot in slots,'choose a real title slot or title_slot=None')
            self.title_box=slots[title_slot]
        else:
            self.title_box=[.05*w,.044*h,.9*w,max(.10*h,title_pt*1.51/72)]
        top=self.title_box[1]+self.title_box[3]+.17
        self.area=area or [.045*w,top,.91*w,h*.963-top]
        x,y,u,v=self.area
        ensure(min(x,y)>=0 and min(u,v)>0 and x+u<=w+.001 and y+v<=h+.001,'invalid body area')

    def ref(self,n,start,end=None,*,which=None,**meta):
        ensure(1<=n<=len(self.doc),'PDF physical page out of range')
        s=self.doc[n-1]
        # Locate a unique excerpt even when a PDF extractor breaks words across lines.
        positions=[i for i,c in enumerate(s) if not c.isspace() and c!='\u00ad']
        key=''.join(s[i] for i in positions)
        needle=norm(start)
        ensure(needle,f'empty locator p.{n}')
        options=[x.start() for x in re.finditer(re.escape(needle),key)]
        ensure(options and (len(options)==1 or which is not None),f'p.{n} found {len(options)} hits for {start!r}; extend or set which=0,1,...')
        i=options[0 if which is None else which]
        j=i+len(needle)
        if end:
            at=key.find(norm(end),j)
            ensure(at>=0,f'p.{n} missing end {end!r} after {start!r}')
            j=at+len(norm(end))
        quote=s[positions[i]:positions[j-1]+1]
        return dict(file=str(self.path),page=n,quote=quote,**meta)

    def row(self,n,excerpt,prefix,label,*columns,which=None):
        """Each column is (one_based_ordinal_after_prefix, metric, unit)."""
        r=self.ref(n,excerpt,which=which)
        quote=r['quote']
        ensure(quote.startswith(prefix) and prefix and columns,'row prefix or columns missing: '+quote)
        hits=numeric_fields(quote[len(prefix):])
        ensure(all(type(i)==int and 1<=i<=len(hits) for i,_,_ in columns),f'check row {quote}, tokens={hits}')
        return dict(r,row=prefix,label=label,columns=[dict(index=i,metric=m,unit=u) for i,m,u in columns])

    @staticmethod
    def values(rows):
        vals={}
        for r in rows:
            if not r.get('columns'):continue
            tokens=numeric_fields(r['quote'][len(r['row']):])
            for c in r['columns']:
                key=(r['label'],c['metric'])
                ensure(key not in vals,'ambiguous row label and metric: '+repr(key))
                vals[key]=(tokens[c['index']-1],c['unit'])
        return vals

    def display(self,rows,metrics=None,*,chart=False,first='组别',widths=None,highlight=(),pt=16,fmt='General'):
        vals=self.values(rows)
        labs=list(dict.fromkeys(k[0] for k in vals))
        metrics=metrics or list(dict.fromkeys(k[1] for k in vals))
        ensure(metrics and labs,'supply row() sources')
        heads=[first]
        for m in metrics:
            units={vals[l,m][1] for l in labs}
            ensure(len(units)==1,'incompatible units for '+m)
            u=units.pop()
            heads.append(f'{m} ({u})' if u else m)
        if chart:
            ensure(len(metrics)==1,'choose one chart metric')
            m=metrics[0]
            nums=[float(dec(vals[l,m][0])) for l in labs]
            return dict(kind='chart',categories=labs,series=[[m,nums]],unit=heads[1],labels=True,
                colors=[self.accent if not highlight or i in highlight else '506C85' for i in range(1,len(labs)+1)],
                number_format=fmt,chart='column',reading_style=True)
        return dict(kind='table',rows=[heads]+[[l]+[vals[l,m][0] for m in metrics] for l in labs],
            table_style=dict(widths=widths,highlight=list(highlight),font=self.font,head=self.accent,pt=pt))

    def crop(self,n,figure_id,rect,condition,retain):
        return dict(kind='paper_figure',file=str(self.path),page=n,figure_id=figure_id,
            clip_pt=rect,condition=condition,retain=retain)

    def slide(self,title,notes,refs,credit,blocks,*,exhibit=None,side='left',fraction=.56,seconds=36,**metadata):
        """blocks accepts a heading-to-text dict or a sequence of paragraphs and (heading, text) pairs."""
        refs=list(refs)
        vals=self.values(refs)
        def sub(s):
            return re.sub(r'\{\{([^|{}]+)\|([^|{}]+)\}\}',lambda m:vals[m[1],m[2]][0],s)
        title,notes,credit=map(sub,(title,notes,credit))
        if isinstance(blocks,str):blocks=[blocks]
        if isinstance(blocks,dict):blocks=blocks.items()
        pairs=[('',t) if isinstance(t,str) else t for t in blocks]
        blocks=[(sub(a),sub(b)) for a,b in pairs]
        ensure(blocks and all(a or b for a,b in blocks),'supply headings or paragraphs')
        extra=list(metadata.pop('keep_clear',[]))
        if extra or self.keep_clear:metadata['keep_clear']=self.keep_clear+extra
        zones=self.zones+extra
        x,y,w,h=self.title_box
        ensure(min(x,y)>=-.01 and min(w,h)>0 and x+w<=self.size[0]+.01 and y+h<=self.size[1]+.01,'title outside slide')
        choices=clear(self.title_box,zones)
        slotted=self.title_slot is not None
        headbox=next((r for r in choices if lines(title,r[2]-(.20 if slotted else 0),self.title_pt)
                      *self.title_pt*1.4/72<=r[3]-(.08 if slotted else 0)),None)
        ensure(headbox and (not slotted or all(abs(a-b)<1e-5 for a,b in zip(headbox,self.title_box))),
               f'check title slot, protected marks and title length at {self.title_pt} pt: {title}. '
               '正文页标题可先缩成一个短语，把型号和完整结论移到表格或主张中。封面可将长题名分行，保留完整题录。')

        def text(r,s,pt,bold=False,color=None,name=None,align='left'):
            style=dict(bold=bold,color=color or self.ink,flush=True,leading=1.09,after=0,align=align)
            if self.font:style['font']=self.font
            item=dict(kind='text',box=r,text=s,pt=pt,style=style)
            if name:item['name']=name
            return item
        pt=self.title_pt
        if getattr(self,'auto_heading',False) and not slotted and '\n' not in title:
            # Only a default, unslotted title on our own generated canvas can change size.
            from typeflow import latin_heading,wide_bold
            if latin_heading(title):
                recommendation=int(headbox[2]*71/wide_bold(title))
                pt=min(pt,max(26,self.body_pt+5,recommendation))
                if pt<self.title_pt:print('Allowing for bold font substitution on slide',len(self.pages)+1,'at',pt,'pt')
                if pt>recommendation:print('Check long heading in the final renderer; consider shorter wording:',title)
        head=text(headbox,title,pt,True,self.title_color,name="Title")
        head['style']['leading']=1.0
        if self.title_slot is not None:
            head.pop('box')
            head['slot']=self.title_slot
            if not self.title_color:head['style'].pop('color')
            head['style'].pop('align')
            head['style'].pop('flush')
        items=[head]
        pages=sorted({r['page'] for r in refs})
        footer_text=credit+"   ·   PDF p. "+", ".join(map(str,pages))
        if getattr(self,"occasion",None):
            footer_text=self.credit(credit,pages)
        areas=clear(self.area,zones+[dict(box=headbox)])
        mode=metadata.get('arrangement',metadata.get('role',''))
        paired=metadata.pop('paired_exhibits',None)
        companion=metadata.pop('side_figure',None)
        if companion:
            ensure(exhibit and not paired and metadata.get('report_layout') and not metadata.get('setup_note'),
                   'combine an original figure and a small table on a regular result page')
        if metadata.pop('report_layout',False):
            from composition import report
            # If the default frame cannot fit, retry only this page with measured sizes.
            # Do not touch an explicitly set point size, shorten text or hide the citation.
            levels=[(self.body_pt,None)]
            if getattr(self,'adapt_size',False):
                levels.extend((u,None) for u in (19,18,17) if u<self.body_pt)
                if exhibit and exhibit.get('kind')=='table' and exhibit.get('table_style',{}).get('pt')==17:
                    levels.extend([(max(min(self.body_pt,18),17),16),(min(self.body_pt,17),15)])
            for step,(pt,tablept) in enumerate(levels):
                if tablept:exhibit['table_style']['pt']=tablept
                try:
                    if companion:
                        from composition import mixed_evidence
                        figure,panel,parts,footer=mixed_evidence(areas,blocks,pt,footer_text,self.footer_pt,exhibit,companion,self.font)
                    else:
                        figure,parts,footer=report(areas,blocks,pt,footer_text,self.footer_pt,exhibit,side,
                            fraction,mode,self.lang,self.font,[c for _,c in paired] if paired else None,
                            setup=metadata.get('setup_note',{}).get('text'),
                            examples=[e['clip_pt'] for e,_ in paired] if paired and len(paired)==3 else None)
                    if step:
                        metadata['fit_retry']=dict(body_pt=pt,table_pt=tablept)
                        print('Review dense slide',len(self.pages)+1,'retry size',metadata['fit_retry'])
                    break
                except ValueError as e:
                    if step==len(levels)-1 or 'No legible layout' not in str(e):raise
        elif getattr(self,"occasion",None):
            from composition import compose
            figure,parts,footer=compose(areas,blocks,self.body_pt,footer_text,self.footer_pt,exhibit,side,fraction,
                                        mode,self.lang,font=self.font,
                                          setup=metadata.get('setup_note',{}).get('text'))
        else:
            figure,parts,footer=arrange(areas,blocks,self.body_pt,footer_text,self.footer_pt,exhibit,side,fraction)
        if exhibit:
            ensure('slot' not in exhibit,'for a fixed exhibit slot, edit the plan directly')
            items.append(dict(deepcopy(exhibit),box=figure))
        if companion:
            items.append(dict(deepcopy(companion),box=panel))
        if paired:
            ensure(len(paired)==len(figure),'layout must retain every comparison panel')
            for (pic,label),rect in zip(paired,figure):
                items.append(dict(deepcopy(pic),box=rect,reading=label))
            if len(paired)==3:
                from composition import row_guides
                items.extend(row_guides([p for p,_ in paired],figure,self.accent))
        for rect,s,pt,bold in parts:
            if getattr(self,'occasion',None) and getattr(self,'balance',True):
                from typeflow import balance
                s=balance(s,rect,pt,self.font,bold,protected=getattr(self,'brief',{}).get('terms') or ())
            align='center' if mode=='sequence' and not bold else 'left'
            items.append(text(rect,s,pt,bold,self.accent if bold else self.ink,align=align))
        if metadata.get('setup_note') and getattr(self,'occasion',None):
            items[-1]['name']='Setup'
        items.append(text(footer,footer_text,self.footer_pt,color=self.muted,name='citation'))
        page=dict(master=self.master,layout=self.layout,claim=title,notes=notes,sources=refs,items=items,
                  seconds=seconds,must_show=[title],**metadata)
        self.pages.append(page)
        return page

    def build(self,path,run,*,limit=True):
        """Retain the plan for review and allow subsequent correction in a fresh run directory."""
        import anchors,os
        path=Path(path).resolve()
        run=Path(run).resolve()
        ensure(not path.exists() and not run.exists(),'use new paths for plan and run')
        path.parent.mkdir(exist_ok=True,parents=True)
        def rel(f):
            try:return Path(os.path.relpath(Path(f).resolve(),path.parent)).as_posix()
            except ValueError:return str(Path(f).resolve())
        pages=[deepcopy(p) for p in self.pages]
        for pg in pages:
            for obj in pg['items']+pg['sources']:
                if 'file' in obj and Path(obj['file']).is_absolute():obj['file']=rel(obj['file'])
                if 'origin' in obj and Path(obj['origin']['file']).is_absolute():obj['origin']['file']=rel(obj['origin']['file'])
        q=dict(mode='build',case_id=self.case_id,template=rel(self.template),count=len(pages),
            audience=self.audience,pages=pages,seconds=sum(p['seconds'] for p in pages),
            duration_mode='limit' if limit else 'target')
        if self.case_file:q['case_file']=rel(self.case_file)
        if getattr(self,"occasion",None):
            from projection import apply_ends
            q["brief"]=self.brief
            apply_ends(pages,self.brief)
        save(path,q)
        ppt=make(path,run)
        save(run/'numbers.json',anchors.check(path,ppt))
        return ppt

if __name__=='__main__':
    logging.getLogger('pypdf').setLevel(logging.ERROR)
    p=argparse.ArgumentParser()
    for k in ('paper','template','directory'):p.add_argument(k,type=Path)
    a=p.parse_args()
    scan(a.paper,a.template,a.directory)
