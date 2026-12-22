"""Native slide backgrounds and optional bars in editable percent cells. No macros or linked files."""
from pathlib import Path
import re,sys,argparse,unicodedata,math,json
from decimal import Decimal
from lxml import etree as E
from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.dml.color import RGBColor
from palette import contrast

# Cover paper, accent, secondary bar, primary bar. All number labels use dark ink.
PALETTES={
    'conference': ('0F303B','83E4CD','BCD3DF','91D4C2'),
    'competition':('382227','FFC8A2','C7D5DF','F5BE9F'),
    'course':     ('102E4A','9FD8FF','CFD7E6','A9CFF1'),
    'seminar':    ('282A45','D8C6FE','CFD7E6','C5BCE9')}
TRACK='F2F6F8'
LABEL='112F3C'
PREFIX='Percent scale 0-100 | '
PATTERN=re.compile(r'(?:100(?:\.0{1,3})?|[0-9]{1,2}(?:\.[0-9]{1,3})?)\s*%?')
EXCLUDE=re.compile(r'变化|相对|增幅|提升|增减|增长|下降|增量|提高|百分点|差值|差异|误差棒|区间|变化率|置信|范围|标准差|标准误|方差|倍数|累计增|[±Δδ]|(?:^|\W)(?:diff(?:erence)?s?|gains?|lift|ci|s[de]|pp|p[.]p[.]?|change|growth|increase|improvements?|reduction|drop|decrease|relative|points?|delta|range|confidence|interval|variance|std)(?:\W|$)',re.I)

def need(ok,msg):
    if not ok:raise ValueError(msg)
def compact(s):
    return unicodedata.normalize('NFKC',str(s)).strip()
def position(s):
    """DrawingML specifies gradient positions as thousandths of one percent."""
    text=compact(s)
    need(PATTERN.fullmatch(text),'need one literal percentage from 0 to 100 (at most 3 decimals), got '+text[:70])
    return int(Decimal(text.rstrip('%').strip())*1000)

# A number followed by % in a heading can be a test condition or a confidence level.
UNIT=re.compile(r'(?:^%$|[\[(]\s*%\s*[\])]|(?<=[^\d\s])\s*%$)')
OTHER=re.compile(r'(?:[\[(]\s*(?:n|s|ms|min|g|kg|m|km|mm|cm|kwh|usd|pa|mpa|hz|kb|mb|gb|元|米|秒|天|人|次)\s*[\])]|[$€¥℃/]|(?:^|\W)(?:seconds?|minutes?|counts?|dollars?|(?:m|k)?hz|(?:m|k)?g|mm|ms|mpa|usd)(?:$|\W))',re.I)
def configure(item,columns,mode):
    need(item and item.get('kind')=='table','percent_bars requires an editable table')
    rows=item.get('rows');st=item.setdefault('table_style',{})
    need(isinstance(rows,(list,tuple)) and len(rows)>1 and all(isinstance(r,(list,tuple)) and len(r)==len(rows[0])>=2 for r in rows),'need a rectangular table with labels')
    need(isinstance(columns,(list,tuple)) and 1<=len(columns)<=3,'select one to three data columns, e.g. percent_bars=(1,2)')
    need(all(type(c)==int and 1<=c<len(rows[0]) for c in columns) and list(columns)==sorted(set(columns)),'use unique data columns in increasing order, after row labels')
    need(mode in PALETTES,'choose a report mode')
    header=compact(rows[0][0])
    for c in columns:
        title=compact(rows[0][c])
        need(not EXCLUDE.search(header+' '+title),'do not use 0–100 bars for relative gains, uncertainty or differences')
        need(title and not OTHER.search(title) and not re.search(r'\d\s*%|%\s*(?:CI|[/-])',title,re.I),
             f'column {c} may give a condition or a conflicting unit')
        need(UNIT.search(title) or (UNIT.search(header) and not re.search(r'[()\[\]/]|[0-9]',title))
             or all(compact(row[c]).endswith('%') for row in rows[1:]),
             f'column {c} needs a printed percent unit in its heading or every value')
        for r,row in enumerate(rows[1:],1):
            try:position(row[c])
            except ValueError as e:raise ValueError(f'row {r}, data column {c}: {e}') from e
    if st.get('widths'):
        w=list(st['widths'])
        need(len(w)==len(rows[0]) and all(type(a) in (int,float) and math.isfinite(a) and a>0 for a in w),'check table widths')
        widths=[w[c] for c in columns]
        need(max(widths)<=min(widths)*1.20,'make percent columns equally wide, or omit percent_bars')
        for c in columns:w[c]=sum(widths)/len(widths)
        st['widths']=w
    st['percent_bars']=list(columns)
    st['bar_mode']=mode
    return item

def apply_ends(pages,brief):
    """Work on the saved copy only. Never repaint a supplied slide master or a one-slide talk."""
    if len(pages)<2:return
    for p in pages:
        items=p['items']
        edges={o.get('name'):o['box'] for o in items if o.get('box') and 'slot' not in o}
        if 'Title' not in edges or 'citation' not in edges:continue
        left,_,span,_=edges['Title']
        if abs(left-edges['citation'][0])>.002:continue
        for o in items:
            if o['kind'] not in ('image','paper_figure') or 'slot' in o or 'box' not in o or o.get('fit_clear'):continue
            if abs(o['box'][0]-left)<=.002 and o['box'][2]<.72*span:
                o.setdefault('snap_near_left',True)
    if not (brief.get('template_generated') and brief.get('dark_ends')):return
    mode=brief['mode']
    for p,k in [(pages[0],'cover'),(pages[-1],'close')]:
        if p.get('role')!=k or any('slot' in obj or obj['kind'] in ('table','chart') for obj in p['items']):continue
        if k=='close' and any(t['kind']!='text' for t in p['items']):continue
        base,accent,*_=PALETTES[mode]
        p['stage_background']=base
        for obj in p['items']:
            if obj.get('kind')!='text':continue
            name=obj.get('name')
            color='FFFFFF' if name=='Title' else 'C7DBE7' if name in ('citation','Attribution') else accent if obj.get('style',{}).get('bold') else 'F6FAFC'
            need(contrast(base,color)>=4.5,'check title or source color')
            obj.setdefault('style',{})['color']=color

def background(slide,p,brief):
    color=p.get('stage_background')
    if color:
        need(brief.get('template_generated') and brief.get('dark_ends') and color==PALETTES[brief['mode']][0] and p.get('role') in ('cover','close'),'preserve source templates')
        fill=slide.background.fill;fill.solid();fill.fore_color.rgb=RGBColor.from_string(color)

def tones(mode,columns,c):
    swatches=PALETTES[mode][2:]
    if len(columns)==2:return swatches[columns.index(c)]
    return swatches[1]

def paint(cell,stop,color):
    need(contrast(color,LABEL)>5 and contrast(TRACK,LABEL)>5,'check bar readability')
    if stop in (0,100000):
        cell.fill.solid()
        cell.fill.fore_color.rgb=RGBColor.from_string(color if stop else TRACK)
        return
    cell.fill.gradient()
    layer=cell._tc.get_or_add_tcPr().find(qn('a:gradFill'))
    layer.clear()
    gs=E.SubElement(layer,qn('a:gsLst'))
    for at,value in [(0,color),(stop,color),(stop+1,TRACK),(100000,TRACK)]:
        node=E.SubElement(gs,qn('a:gs'),pos=str(at))
        E.SubElement(node,qn('a:srgbClr'),val=value)
    E.SubElement(layer,qn('a:lin'),ang='0',scaled='0')

def mark(shape,st):
    columns=st['percent_bars'];mode=st['bar_mode']
    table=shape.table
    widths=[table.columns[c].width for c in columns]
    need(max(widths)-min(widths)<=360,'printed scale columns must have the same width')
    for i,row in enumerate(table.rows):
        if i==0:continue
        for c in columns:
            cell=row.cells[c]
            paint(cell,position(cell.text),tones(mode,columns,c))
            for par in cell.text_frame.paragraphs:
                for run in par.runs:run.font.color.rgb=RGBColor.from_string(LABEL)
    shape.name=PREFIX+mode+' | '+','.join(map(str,columns))
    prop=shape._element.find('.//'+qn('p:cNvPr'))
    msg=('Cell shading encodes 0 to 100 percent. Data columns ' if mode else '')+', '.join(map(str,columns))
    prop.set('descr',msg+'. Read the printed numbers. Recheck shading after edits.')

def actual(cell):
    pr=cell._tc.get_or_add_tcPr()
    f=pr.find(qn('a:solidFill'))
    if f is not None:
        if len(f)!=1 or f[0].tag!=qn('a:srgbClr') or len(f[0]):return ('changed',)
        return ('solid',f[0].get('val'))
    f=pr.find(qn('a:gradFill'))
    if f is None:return ('missing',)
    g=f.find(qn('a:gsLst'));line=f.find(qn('a:lin'))
    if g is None or line is None or line.get('ang','0')!='0':return ('orientation',)
    if any(len(n)!=1 or n[0].tag!=qn('a:srgbClr') or len(n[0]) for n in g):return ('changed',)
    return ('gradient',[(int(node.get('pos')),node[0].get('val')) for node in g])

def inspect(ppt,planned=None):
    """Check persisted PPTX values and scale, including edits made after export."""
    deck=Presentation(str(ppt))
    issues=[];count=0;tables=0;seen=[]
    for n,slide in enumerate(deck.slides,1):
        for shp in slide.shapes:
            if not shp.has_table:continue
            desc=shp._element.find('.//'+qn('p:cNvPr')).get('descr','')
            if not shp.name.startswith(PREFIX):
                if desc.startswith('Cell shading encodes'):issues.append([n,'scale name removed'])
                continue
            tables+=1
            try:
                mode,sel=shp.name[len(PREFIX):].split(' | ')
                cols=list(map(int,sel.split(',')))
                seen.append((n,mode,cols))
                t=shp.table;data=[[v.text for v in row.cells] for row in t.rows]
                configure(dict(kind='table',rows=data),cols,mode)
                widths=[t.columns[c].width for c in cols]
                need(max(widths)-min(widths)<=360,'inconsistent column widths')
                for r in range(1,len(data)):
                    for c in cols:
                        count+=1
                        v=position(t.cell(r,c).text)
                        ink=tones(mode,cols,c)
                        found=actual(t.cell(r,c))
                        want=('solid',ink if v else TRACK) if v in (0,100000) else ('gradient',[(0,ink),(v,ink),(v+1,TRACK),(100000,TRACK)])
                        if found!=want:issues.append([n,r,c,data[r][c],'bar or scale no longer matches the printed value'])
            except (ValueError,TypeError,AttributeError,IndexError,KeyError) as e:issues.append([n,str(e)])
    if planned is not None and seen!=planned:issues.append(['missing or unplanned percent scales',seen,planned])
    return dict(tables=tables,cells=count,issues=issues,marked=[list(t) for t in seen])

def audit_scale(ppt,plan,out):
    planned=[(n,st['bar_mode'],st['percent_bars']) for n,p in enumerate(plan['pages'],1) for obj in p['items']
             for st in [obj.get('table_style') or {}] if st.get('percent_bars')]
    if not planned:return
    import hashlib
    checked=inspect(ppt,planned)
    checked['pptx_sha256']=hashlib.sha256(ppt.read_bytes()).hexdigest()
    (out/'percent-bars.json').write_text(json.dumps(checked,ensure_ascii=False,indent=2)+'\n','utf8')
    need(not checked['issues'],'check printed rate bars '+str(checked['issues'][:2]))


def _decimal(s):
    need(type(s) is str and re.fullmatch(r'[+−-]?(?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,6})?',s),
         'intervals: use literal decimal strings with the source precision and without unit symbols')
    return Decimal(s.replace('−','-'))

def _labels(s):
    need(isinstance(s,str) and s and s==s.strip() and len(s)<=80 and not re.search(r'[\x00-\x1f\x7f]|^[=+@]|^[-−](?:\D|$)|^(?:www[.]|https?:|mailto:)',s,re.I),
         'intervals: use short plain chart labels with no links or expressions')
    return s

def _triplet(rec):
    center,low,high=[_decimal(rec[key]) for key in ('center','low','high')]
    need(low<center<high,'intervals: supply the estimate, then the lower and upper endpoints (not error widths)')
    return low,high,center

def _printed(rec,refs):
    """Require all three exact number tokens in the same passage. Labels and interpretation remain manual."""
    from collections import Counter
    expected=Counter(str(rec[k]).replace('−','-') for k in ('center','low','high'))
    for v in refs:
        original=compact(v['quote']).replace('−','-').replace('‐','-')
        nums=re.findall(r'(?<![\d+.eE−-])(?<!\d,)[+-]?(?:0|[1-9]\d*)(?:\.\d+)?(?!\d|\.\d|[eE][+-]?\d|,\d{3}\b)',original)
        if not (expected-Counter(nums)):return True
    return False

def range_plot(book,rows,measure,interval,axis,derived=None):
    """Explicit intervals on one linear scale. Original endpoints or a transparently labelled recalculation."""
    need(isinstance(rows,(list,tuple)) and 2<=len(rows)<=6,'use 2–6 comparable ranges')
    _labels(measure);_labels(interval)
    if derived is not None:
        need(isinstance(derived,str) and 8<=len(derived.strip())<=400,
             'describe your calculation and assumptions. Supply the original data locations in each row')
    need(isinstance(axis,(list,tuple)) and len(axis)==3 and all(type(x) in (float,int) and math.isfinite(x) and abs(x)<=1e9 for x in axis),
         'axis=(minimum, maximum, step) in the displayed unit')
    bottom,top,step=[Decimal(str(v)) for v in axis]
    need(top>bottom and step>=Decimal('0.000001') and 3<=(top-bottom)/step<=10 and (top-bottom)%step==0,
         'use three to ten equal major intervals')
    places=max(0,*[-s.normalize().as_tuple().exponent for s in (bottom,top,step)])
    need(places<=6,'rescale to readable units')
    config=dict(ylabel=measure,interval=interval,axis=list(axis),ticks='0'+('.'+'0'*places if places else ''),lang=book.lang,
                font=book.font,derived=derived,rows=[],dark=False)
    bg=book.frame.get('background')
    if bg:config['dark']=contrast('000000',bg)<4.5
    from pageflow import measure as width
    cats=[];data=[[],[],[]]
    for row in rows:
        need(isinstance(row,(tuple,list)) and len(row)==5,'each row needs source address, label, estimate, low, high')
        key,name,center,low,high=row
        need(isinstance(key,str) and key.strip(),'each range needs a paper location')
        _labels(name)
        need(width(name)<=13 and compact(name).casefold() not in {compact(c).casefold() for c in cats},'use distinct short labels')
        rec=dict(at=key,label=name,center=center,low=low,high=high)
        values=_triplet(rec)
        need(bottom<values[0] and top>values[1],'leave room above and below the endpoints')
        refs=book.refs(key)
        if derived is None:need(_printed(rec,refs),'check printed precision and row at '+key+'. Do not infer limits from ±, SE, SD or image pixels.')
        for c,v in zip(data,values):c.append(float(v))
        cats.append(name);config['rows'].append(rec)
    labels=['下限','上限','中心值'] if book.lang=='zh' else ['Lower','Upper','Center']
    return dict(name='Interval plot',kind='chart',chart='line',categories=cats,unit=measure,
                series=[[k,v] for k,v in zip(labels,data)],ranges=config)

def link_ranges(plot,book,refs,caption,blocks):
    """A source must travel with each plotted group. Keep the inference visible."""
    from deck import norm
    config=plot['ranges']
    text=(str(blocks) if not isinstance(blocks,dict) else str(list(blocks.items())))
    printed=norm(text+caption)
    need(norm(config['interval']) in printed,'put the interval type and level in a visible caption or reading instruction')
    if config['derived']:
        need(re.search(r'试算|推算|复算|重算|示例|举例|汇报人|recomput|recalculat|illustrat|my estimate|our estimate|derived|example',printed,re.I),
             'mark derived ranges in the visible caption or text')
    for r in config['rows']:
        selected=book.refs(r['at'])
        if not config['derived']:need(_printed(r,selected),'check original estimate and endpoints')
        r['locations']=[]
        for src in selected:
            if src not in refs:refs.append(src)
            r['locations'].append(dict(source=refs.index(src)+1,page=src['page'],quote=src['quote']))
    return config

def range_passages(page):
    issues=[]
    for item in page['items']:
        spec=item.get('ranges')
        if not spec:continue
        observed=''.join(x['text'] for x in page['items'] if x['kind']=='text')
        need(''.join(spec['interval'].split()) in ''.join(observed.split()),'project interval method or level')
        for i,r in enumerate(spec['rows']):
            selected=[]
            for loc in r.get('locations',[]):
                k=loc['source']
                if type(k)!=int or not 1<=k<=len(page['sources']):
                    issues.append([i+1,'missing interval source'])
                    continue
                s=page['sources'][k-1]
                if (s['page'],s['quote'])!=(loc['page'],loc['quote']):issues.append([i+1,'changed interval provenance'])
                selected.append(s)
            if not selected or (not spec['derived'] and not _printed(r,selected)):issues.append([i+1,'missing or mismatched limits'])
    return issues

def style_ranges(chart,meta):
    """Native point intervals, custom errors with cached and workbook values: no connection across conditions, three workbook series."""
    from pptx.util import Pt
    from pptx.enum.chart import XL_MARKER_STYLE as Marker, XL_TICK_LABEL_POSITION as Label, XL_TICK_MARK as Tick
    from pptx.oxml.ns import qn
    from pptx.dml.color import RGBColor
    from lxml import etree
    rgb=RGBColor.from_string
    chart.has_legend=False
    chart.has_title=False
    light=not meta['dark']
    ink='19384D' if light else 'EAF5FB'
    accent='006860' if light else '8FE2D4'
    rail='336987' if light else 'A7C9EB'
    grid='D8E4EC' if light else '375671'
    # Work with one measure only. No inferred log axes and no y-axis break.
    lower,upper,step=meta['axis']
    axis=chart.value_axis
    axis.minimum_scale=lower;axis.maximum_scale=upper;axis.major_unit=step
    axis.has_major_gridlines=True
    axis.major_gridlines.format.line.color.rgb=rgb(grid)
    axis.major_gridlines.format.line.width=Pt(.8)
    axis.tick_labels.number_format=meta['ticks']
    for ax in (axis,chart.category_axis):
        ax.tick_labels.font.size=Pt(16)
        ax.tick_labels.font.name=meta['font']
        ax.tick_labels.font.color.rgb=rgb(ink)
        ax.tick_label_position=Label.LOW
        ax.major_tick_mark=Tick.NONE
        ax.minor_tick_mark=Tick.NONE
        ax.format.line.width=Pt(.9)
        ax.format.line.color.rgb=rgb(grid)
    axis.has_title=True
    tf=axis.axis_title.text_frame
    tf.text=meta['ylabel']
    for para in tf.paragraphs:
        para.font.name=meta['font'];para.font.size=Pt(16);para.font.bold=True
        para.font.color.rgb=rgb(ink)
        for r in para.runs:
            r.font.name=meta['font'];r.font.size=Pt(16);r.font.bold=True;r.font.color.rgb=rgb(ink)
    for j,series in enumerate(chart.series):
        series.format.line.fill.background()
        series.smooth=False
        title=j==2
        marker=series.marker
        marker.style=Marker.CIRCLE if title else Marker.DASH
        marker.size=12 if title else 17
        color=rgb(accent if title else rail)
        marker.format.fill.solid()
        marker.format.fill.fore_color.rgb=color
        marker.format.line.color.rgb=color
        marker.format.line.width=Pt(1.5)
    for a in chart._chartSpace.iter():
        if a.tag in (qn('a:defRPr'),qn('a:rPr')) and a.find(qn('a:latin')) is not None:
            face=a.find(qn('a:ea'))
            if face is None:face=etree.SubElement(a,qn('a:ea'))
            face.set('typeface',meta['font'])
    _interval_series(chart,meta,rail)

def _interval_series(chart,meta,rail):
    from pptx.oxml.ns import qn
    from pptx.util import Pt
    from lxml import etree
    from decimal import Decimal as D
    import xlsxwriter,io
    data=[list(s.values) for s in chart.series]
    names=[s.name for s in chart.series]
    categories=[x.label for x in chart.plots[0].categories]
    centers=data[2]
    buf=io.BytesIO()
    plus=[];minus=[]
    labels=['上端差值','下端差值'] if meta.get('lang','zh')=='zh' else ['Upper distance','Lower distance']
    with xlsxwriter.Workbook(buf,{'in_memory':True,'strings_to_formulas':False,'strings_to_urls':False}) as wb:
        tab=wb.add_worksheet('Sheet1')
        tab.set_column('A:A',24);tab.set_column('B:F',18)
        tab.freeze_panes(1,1)
        fmt=wb.add_format(dict(bold=True,font_color='#FFFFFF',bg_color='#174257'))
        for col,header in enumerate([meta.get('xlabel','类别'),*names,*labels]):
            tab.write_string(0,col,header,fmt)
        for n,cat in enumerate(categories,1):
            k=n+1
            tab.write_string(n,0,cat)
            for j,row in enumerate(data,1):
                source=meta['rows'][n-1][('low','high','center')[j-1]] if meta.get('rows') else str(row[n-1])
                places=len(source.partition('.')[2])
                fmt=wb.add_format(dict(num_format='0'+('.'+'0'*places if places else '')))
                tab.write_number(n,j,row[n-1],fmt)
            lo,hi,ctr=(D(str(row[n-1])) for row in data)
            plus.append(float(hi-ctr));minus.append(float(ctr-lo))
            tab.write_formula(n,4,'=C%d-D%d'%(k,k),None,plus[-1])
            tab.write_formula(n,5,'=D%d-B%d'%(k,k),None,minus[-1])
    chart.part.chart_workbook.xlsx_part.blob=buf.getvalue()
    points=chart.series[2]._element
    err=etree.Element(qn('c:errBars'))
    sub=lambda node,key,**attr:etree.SubElement(node,qn(key),**attr)
    for key,val in [('errDir','y'),('errBarType','both'),('errValType','cust'),('noEndCap','1')]:sub(err,'c:'+key,val=val)
    for mode,col,amounts in [('plus','E',plus),('minus','F',minus)]:
        num=sub(sub(err,'c:'+mode),'c:numRef')
        sub(num,'c:f').text='Sheet1!$'+col+'$2:$'+col+'$'+str(len(centers)+1)
        cache=sub(num,'c:numCache');sub(cache,'c:formatCode').text='General'
        sub(cache,'c:ptCount',val=str(len(amounts)))
        for i,v in enumerate(amounts):sub(sub(cache,'c:pt',idx=str(i)),'c:v').text=str(v)
    line=sub(sub(err,'c:spPr'),'a:ln',w=str(int(Pt(2.5))))
    sub(sub(line,'a:solidFill'),'a:srgbClr',val=rail)
    points.find(qn('c:cat')).addprevious(err)

def _near(a,b):
    return type(a) in (float,int) and type(b) in (float,int) and math.isfinite(a) and math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-11)

def _check_plot(chart,meta):
    """Compare the outer chart, its cached error lengths, and the editable Excel cells separately."""
    import io
    from openpyxl import load_workbook
    from pptx.enum.chart import XL_MARKER_STYLE as Marker
    from pptx.oxml.ns import qn
    issues=[]
    def flag(condition,*reason):
        if not condition:issues.append(list(reason))
    vals=[_triplet(r) for r in meta['rows']]
    cats=[r['label'] for r in meta['rows']]
    data=[[float(v) for v in a] for a in zip(*vals)]
    data+=[[float(h-c) for l,h,c in vals],[float(c-l) for l,h,c in vals]]
    names=['下限','上限','中心值'] if meta['lang']=='zh' else ['Lower','Upper','Center']
    axis=chart.value_axis
    flag(axis.has_title and axis.axis_title.text_frame.text==meta['ylabel'],'axis label or unit')
    flag(all(_near(a,b) for a,b in zip((axis.minimum_scale,axis.maximum_scale,axis.major_unit),meta['axis'])),'axis limits or ticks')
    flag(axis.tick_labels.number_format==meta['ticks'],'axis display format')
    flag(len(chart.plots)==1 and len(chart.series)==3,'chart layout or series')
    flag([x.label for x in chart.plots[0].categories]==cats,'category names or order')
    plot=chart.plots[0]._element
    flag(plot.tag==qn('c:lineChart') and plot.find(qn('c:hiLowLines')) is None,'chart type')
    for a in (axis,chart.category_axis):
        el=a._element
        scale=el.find(qn('c:scaling'))
        flag(scale is not None and scale.find(qn('c:logBase')) is None and
             (scale.find(qn('c:orientation')) is None or scale.find(qn('c:orientation')).get('val')=='minMax'),'inverted or nonlinear scale')
    def formula(v):
        return (v.text if v is not None else '').replace("'Sheet1'!","Sheet1!")
    def ref(col):return 'Sheet1!$'+col+'$2:$'+col+'$'+str(len(vals)+1)
    for i,series in enumerate(chart.series):
        flag(series.name==names[i] and len(series.values)==len(vals) and all(_near(a,b) for a,b in zip(series.values,data[i])),'chart values or names',i+1)
        flag(series.marker.style==(Marker.CIRCLE if i==2 else Marker.DASH) and series.marker.size>=6,'marker shape or size',i+1)
        element=series._element
        flag(element.find('./'+qn('c:spPr')+'/'+qn('a:ln')+'/'+qn('a:noFill')) is not None,'unwanted line across groups',i+1)
        flag(formula(element.find('{*}val/{*}numRef/{*}f'))==ref('BCD'[i]),'series reference',i+1)
        flag(formula(element.find('{*}cat/{*}strRef/{*}f'))==ref('A'),'category reference',i+1)
        flag([z.text for z in element.findall('{*}cat/{*}strRef/{*}strCache/{*}pt/{*}v')]==cats,'cached category order',i+1)
        flag(len(element.findall(qn('c:errBars')))==int(i==2),'unexpected error bar count',i+1)
    bar=chart.series[2]._element.find(qn('c:errBars'))
    if bar is None:issues.append(['error bars missing'])
    else:
        for tag,value in [('errBarType','both'),('errValType','cust')]:
            node=bar.find(qn('c:'+tag));flag(node is not None and node.get('val')==value,'error bar type',tag)
        s=bar.find(qn('c:errDir'));flag(s is None or s.get('val')=='y','wrong interval direction')
        line=bar.find('{*}spPr/{*}ln')
        flag(line is not None and line.find(qn('a:noFill')) is None and int(line.get('w',12700))>=12700,'error bar hidden or too thin')
        for j,(side,col) in enumerate([('plus','E'),('minus','F')],3):
            flag(formula(bar.find('{*}'+side+'/{*}numRef/{*}f'))==ref(col),'error bar reference',side)
            points=bar.findall('{*}'+side+'/{*}numRef/{*}numCache/{*}pt')
            flag(len(points)==len(cats) and all(z.get('idx')==str(k) and _near(float(z.findtext(qn('c:v'))),data[j][k]) for k,z in enumerate(points)),
                 'cached error widths',side)
    blob=chart.part.chart_workbook.xlsx_part.blob
    for cached in (True,False):
        book=load_workbook(io.BytesIO(blob),read_only=True,data_only=cached)
        try:
            flag(book.sheetnames==['Sheet1'],'embedded worksheet')
            cells=list(book['Sheet1'].iter_rows(max_row=1+len(vals),max_col=6,values_only=True))
            flag(list(cells[0][1:4])==names,'embedded series headers')
            for row,cat in enumerate(cats,2):
                values=cells[row-1]
                flag(values[0]==cat,'worksheet order','A'+str(row))
                for i in range(5):
                    coord='BCDEF'[i]+str(row)
                    if i<3 or cached:flag(_near(values[i+1],data[i][row-2]),'worksheet data',coord)
                    else:flag(values[i+1]==(('=C%d-D%d' if i==3 else '=D%d-B%d')%(row,row)),'worksheet formula',coord)
        finally:book.close()
    return issues

def inspect_ranges(file,expected):
    deck=Presentation(str(file));issues=[];seen=0
    need(expected,'no reference intervals')
    for item in expected:
        page=item['page']
        try:
            plots=[s for s in deck.slides[page-1].shapes if s.has_chart]
            need(len(plots)==1,'one chart required')
            for row in _check_plot(plots[0].chart,item['spec']):issues.append([page,*row])
            seen+=len(item['spec']['rows'])
        except Exception as err:
            issues.append([page,'recheck native chart and workbook',str(err)[:180]])
    return dict(intervals=seen,issues=issues)

def audit_ranges(ppt,plan,out):
    expected=[dict(page=n,spec=t['ranges']) for n,p in enumerate(plan['pages'],1) for t in p['items'] if t.get('ranges')]
    if not expected:return
    import hashlib
    rec=inspect_ranges(ppt,expected)
    rec.update(pptx_sha256=hashlib.sha256(ppt.read_bytes()).hexdigest(),plots=expected)
    (out/'intervals.json').write_text(json.dumps(rec,ensure_ascii=False,indent=2)+'\n','utf8')
    need(not rec['issues'],'check interval plot '+str(rec['issues'][:3]))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Read-only check of interval plots or marked percent bars. Never updates numbers or a source deck.')
    parser.add_argument('presentation',type=Path)
    parser.add_argument('--reference',type=Path,help='original intervals.json or percent-bars.json')
    args=parser.parse_args()
    before=json.loads(args.reference.read_text('utf-8-sig')) if args.reference else {}
    if 'plots' in before:
        result=inspect_ranges(args.presentation,before['plots'])
        print('Intervals:',result['intervals'])
        for issue in result['issues']:print('Check slide, plot or workbook:',issue)
        print('Compare all text, sources and intervals visually after editing.')
        sys.exit(int(bool(result['issues'])))
    result=inspect(args.presentation)
    if args.reference:
        if (before.get('marked'),before.get('cells'))!=(result['marked'],result['cells']):
            result['issues'].append(['table positions, marked columns or count changed since the original'])
    print('Use data row and column numbers, starting at 1 after the heading and the row labels.')
    if not result['tables'] and not result['issues']:
        print('No marked percent columns found. No shading was verified.');sys.exit(2)
    print('Native tables:',result['tables'],'Rate cells:',result['cells'])
    for issue in result['issues']:print('Check slide / row / column:',issue)
    print('Always check original units, references, nonnumeric meaning and all edited captions.')
    sys.exit(int(bool(result['issues'])))
