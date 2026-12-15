"""Optional authoring helpers. All page content comes from the current case."""
from pathlib import Path
import re, math, argparse, unicodedata, logging
from copy import deepcopy
from pptx import Presentation
from pptx.enum.shapes import PP_PLACEHOLDER
from deck import norm,box,ensure,extract,save,make,inventory
from evidence import VAL,dec
from slide_guard import protected

def scan(paper, template, out):
    out=Path(out)
    out.mkdir(exist_ok=False,parents=True)
    document=extract(Path(paper))
    ppt=Presentation(str(template))
    layouts=[]
    for mi,m in enumerate(ppt.slide_masters):
        for li,l in enumerate(m.slide_layouts):
            sl=ppt.slides.add_slide(l)
            layouts.append(dict(master=mi,layout=li,name=l.name,
                slots=[(s.placeholder_format.idx,str(s.placeholder_format.type),box(s)) for s in sl.placeholders],
                fixed=protected(sl,ppt.slide_width,ppt.slide_height)))
    cues=r"(?i)^(?:(?:fig(?:ure)?\.?|table|tab\.?|图|表)\s*[s\dIVX]+|(?:[0-9.]+\s+)?(?:abstract|introduction|methods?|results?|discussion|limitations?|conclusions?|summary|摘要|结果|讨论|结论|局限))"
    for n,t in enumerate(document,1):
        (out/f"{n}.txt").write_text(" ".join(t.split()),encoding='utf8')
    save(out/'index.json',dict(size=[ppt.slide_width.inches,ppt.slide_height.inches],
        layouts=layouts,pages=[dict(page=i,characters=len(t),cues=[x[:130] for x in map(str.strip,t.splitlines())
        if re.match(cues,x)][:14]) for i,t in enumerate(document,1)]))
    print('Open index.json and physical-page text files. Check order, headings, tables and figures against source renders.')

def measure(s):
    return sum(1.02 if unicodedata.east_asian_width(c) in 'WFA' else .34 if c.isspace() else .64 for c in s)

def fit(s,w,h,pt,minimum):
    for size in range(pt,minimum-1,-1):
        lines=sum(max(1,math.ceil(measure(line)*size/(w*69))) for line in s.splitlines())
        if lines*size*1.32<=h*72:return size
    print('Review text fit, shorten or resize:',s[:45])
    return minimum

class Book:
    def __init__(self,paper,template,case_id,audience,*,layout,master=0,font=None,
                 accent='006967',ink='132E43',muted='345264',area=None,title_slot=0,title_color=None,
                 title_pt=27,body_pt=18,footer_pt=12):
        self.path=Path(paper).resolve()
        self.template=Path(template).resolve()
        self.case_id,self.audience=case_id,audience
        self.doc=[' '.join(t.split()) for t in extract(self.path)]
        self.pages=[]
        self.layout,self.master=layout,master
        self.font,self.accent,self.ink,self.muted=font,accent,ink,muted
        self.title_slot=title_slot
        self.title_color=title_color
        self.title_pt,self.body_pt,self.footer_pt=title_pt,body_pt,footer_pt
        p=Presentation(str(template))
        self.size=w,h=p.slide_width.inches,p.slide_height.inches
        l=p.slide_masters[master].slide_layouts[layout]
        sample=p.slides.add_slide(l)
        zones=protected(sample,p.slide_width,p.slide_height)
        if title_slot is not None:
            slots=[s for s in sample.placeholders if s.placeholder_format.idx==title_slot]
            ensure(slots and box(slots[0]),'choose an available title slot or use title_slot=None on a blank layout')
            self.title_box=box(slots[0])
        else:self.title_box=[.053*w,.065*h,.894*w,.124*h]
        top=max(.205*h,self.title_box[1]+self.title_box[3]+.11)
        bottom=min([h*.94]+[z['box'][1]-.11 for z in zones if z['box'][1]>=.72*h])
        self.area=area or [.055*w,top,.89*w,bottom-top]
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
        hits=VAL.findall(quote[len(prefix):])
        ensure(all(type(i)==int and 1<=i<=len(hits) for i,_,_ in columns),f'check row {quote}, tokens={hits}')
        return dict(r,row=prefix,label=label,columns=[dict(index=i,metric=m,unit=u) for i,m,u in columns])

    @staticmethod
    def values(rows):
        vals={}
        for r in rows:
            if not r.get('columns'):continue
            tokens=VAL.findall(r['quote'][len(r['row']):])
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
        """blocks are (heading, text) pairs. A blank heading gives a plain paragraph."""
        refs=list(refs)
        vals=self.values(refs)
        def sub(s):
            return re.sub(r'\{\{([^|{}]+)\|([^|{}]+)\}\}',lambda m:vals[m[1],m[2]][0],s)
        title,notes,credit=map(sub,(title,notes,credit))
        blocks=[(sub(a),sub(b)) for a,b in blocks]
        def text(r,s,pt,bold=False,color=None,name=None,align='left'):
            style=dict(bold=bold,color=color or self.ink,flush=True,leading=1.09,after=0,align=align)
            if self.font:style['font']=self.font
            item=dict(kind='text',box=r,text=s,pt=pt,style=style)
            if name:item['name']=name
            return item
        head=text(self.title_box,title,self.title_pt,True,self.title_color)
        head['pt']=fit(title,self.title_box[2]-.21,self.title_box[3]-.05,self.title_pt,20)
        if self.title_slot is not None:
            head.pop('box')
            head['slot']=self.title_slot
            if not self.title_color:head['style'].pop('color')
            head['style'].pop('align')
            head['style'].pop('flush')
        else:
            head['style']['align']='left'
        items=[head]
        x,y,w,h=self.area
        footer=[x,y+h-.34,w,.34]
        h-=.60
        ensure(h>=1.4 and blocks and all(a or b for a,b in blocks),'increase usable area or supply text')
        if exhibit:
            ensure(side in ('left','right','top') and .25<=fraction<=.77,'invalid exhibit split')
            exhibit=deepcopy(exhibit)
            if side=='top':
                eh=h*fraction
                exhibit['box']=[x,y,w,eh]
                y+=eh+.22
                h-=eh+.22
            else:
                ew=w*fraction
                exhibit['box']=[x if side=='left' else x+w-ew,y,ew,h]
                if side=='left':x+=ew+.35
                w-=ew+.35
            items.append(exhibit)
        step=h/len(blocks)
        for i,(label,body) in enumerate(blocks):
            b=y+step*i
            if label:
                lh=min(.58,step*.44) if body else step-.05
                r=[x,b,w,lh]
                items.append(text(r,label,fit(label,w,lh,self.body_pt+3,15),True,self.accent))
                b+=lh+.055
            if body:
                ht=y+(i+1)*step-b-.09
                ensure(ht>.24,'too many blocks for area')
                items.append(text([x,b,w,ht],body,fit(body,w,ht,self.body_pt,15)))
        pages=sorted({r['page'] for r in refs})
        footer_text=credit+"   ·   PDF p. "+", ".join(map(str,pages))
        items.append(text(footer,footer_text,fit(footer_text,w=footer[2],h=.34,pt=self.footer_pt,minimum=11),
                          color=self.muted,name='citation'))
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
