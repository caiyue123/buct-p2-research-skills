"""Native projection styles. Styling is downstream of evidence checking. No data edits."""
from __future__ import annotations
import re
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt
from pptx.dml.color import RGBColor
import theme


def _rule(cell,side,ink=None,weight=.50):
    """Explicit borders replace Office table-style defaults without drawing overlays."""
    prop=cell._tc.get_or_add_tcPr()
    order=['lnL','lnR','lnT','lnB','lnTlToBr','lnBlToTr']
    for old in prop.findall(qn('a:'+side)):prop.remove(old)
    line=OxmlElement('a:'+side)
    line.set('w',str(Pt(weight)))
    if ink:
        fill=OxmlElement('a:solidFill')
        color=OxmlElement('a:srgbClr');color.set('val',ink)
        fill.append(color);line.append(fill)
    else:line.append(OxmlElement('a:noFill'))
    wanted={qn('a:'+k) for k in order[:order.index(side)]}
    pos=next((i for i,e in enumerate(prop) if e.tag not in wanted),len(prop))
    prop.insert(pos,line)


def _paint(c,bg,fg,weight):
    c.fill.solid()
    c.fill.fore_color.rgb=RGBColor.from_string(bg)
    for p in c.text_frame.paragraphs:
        for font in (p.font,*(r.font for r in p.runs)):
            font.color.rgb=RGBColor.from_string(fg)
            if weight is not None:font.bold=weight


def table(s,opt,generated):
    """Booktabs-like horizontal rules. Never infer a winning direction or erase source coding."""
    style=opt.get('journal_table')
    if not style or not opt.get('grid_style'):return
    obj=s.table
    allrows=list(obj.rows)
    if len(allrows)<2 or any(c.is_spanned or c.is_merge_origin for row in allrows for c in row.cells):return
    paper=style['paper']
    dark=theme.lum(paper)<.25
    accent=style['accent'];ink=style['ink']
    soft=theme.blend(paper,accent,.11 if dark else .075)
    if theme.ratio(ink,soft)<5:soft=paper
    rail=theme.blend(ink,paper,.74 if dark else .81)
    text=accent if theme.ratio(accent,soft)>=4.5 else ink
    for i,row in enumerate(allrows):
        for j,c in enumerate(row.cells):
            # Preserve actual row order. Do not synthesize a missing-value symbol or change precision.
            _paint(c,soft if i==0 else paper,text if i==0 else ink,True if i==0 else False if generated else None)
            _rule(c,'lnL');_rule(c,'lnR')
            _rule(c,'lnT',accent if i==0 else rail if i>1 else None,1.65 if i==0 else .48)
            _rule(c,'lnB',accent if i in (0,len(allrows)-1) else rail,
                  1.05 if i==0 else 1.35 if i==len(allrows)-1 else .48)
    if generated and opt.get('named_row'):
        idx=opt['named_row']
        for j,c in enumerate(allrows[idx].cells):
            _paint(c,soft,accent if j==0 and theme.ratio(soft,accent)>=4.5 else ink,True)
    # Show the row label when explicitly selected extrema coincide. Where the same row is targeted twice,
    # use the row name as a second (non-colour) cue.
    coords=opt.get('table_extrema',[])
    rows={pair[0] for pair in coords}
    if generated and len(rows)==1 and len(coords)>1:
        i=next(iter(rows))
        if 2<=i<=len(allrows):_paint(obj.cell(i-1,0),paper,accent,True)


def focus(c,style):
    accent=style['accent']
    ink='FFFFFF' if theme.lum(style['paper'])>.55 else '111A23'
    for _ in range(10):
        if theme.ratio(ink,accent)>=6.8:break
        accent=theme.blend(accent,'000000' if ink=='FFFFFF' else 'FFFFFF',.11)
    _paint(c,accent,ink,True)
    for side in ('lnL','lnR'):_rule(c,side,style['paper'],1.0)


def tokens(prof,box):
    paper=theme.background(prof,box)
    if not paper or .15<theme.lum(paper)<.56:return
    accent=theme.choice(prof,box,True).get('rgb')
    ink=theme.choice(prof,box).get('rgb')
    if not ink or not accent:return
    if theme.lum(paper)>.56:ink=theme.blend(ink,'1C2F40',.68)
    if theme.ratio(ink,paper)<5:ink=max(('FFFFFF','172433','000000'),key=lambda v:theme.ratio(v,paper))
    return dict(paper=paper,accent=accent,ink=ink)


def line_style(chart,config,spec,generated):
    """Give close labelled lines a second visual encoding, keeping markers, data, order and axes."""
    if not config.get('dual',False):return
    root=chart._element
    lines=root.findall('./{*}chart/{*}plotArea/{*}lineChart')
    if len(lines)!=1 or len(chart.plots)!=1:return
    line=lines[0]
    if not line.xpath('./c:grouping[@val="standard"]'):return
    if not generated and not (spec.get('close_categories') and spec.get('presentation')=='native data table'):return
    if any(line.find('.//{*}'+x) is not None for x in ('errBars','trendline','dPt','extLst','dropLines','upDownBars','hiLowLines')):return
    if any(n.get('val','1') not in ('0','false') for n in line.iter(qn('c:smooth'))):return
    series=line.findall(qn('c:ser'))
    if not 2<=len(series)<=4:return
    strokes=[]
    for s in series:
        ink=s.find('./{*}spPr/{*}ln')
        if ink is None or [e.tag for e in ink]!=[qn('a:solidFill')]:return
        if ink.find('./{*}solidFill/{*}srgbClr') is None:return
        if int(ink.get('w','0'))<Pt(1.3) or int(ink.get('w','0'))>Pt(3.5):return
        strokes.append(ink)
    if len({s.get('w') for s in strokes})>1:return
    # Do not open gaps in a line on request to preserve a semantic code.
    patterns=['solid','dash','sysDot','lgDashDot']
    codes=[patterns[k] for k in config.get('tone_keys',range(len(series)))]
    for n,(node,code) in enumerate(zip(strokes,codes)):
        if code!='solid':
            d=OxmlElement('a:prstDash');d.set('val',code);node.append(d)
    return dict(patterns=codes,reason='native line key; series order, colour, points and scale unchanged')


def bar_position(table,pt):
    """Select one shared reading position clear of the sharp stops in existing horizontal data bars."""
    from arrange import cell_width
    zones=[]
    for j,col in enumerate(table.columns):
        if not j:continue
        cells=[r.cells[j] for r in list(table.rows)[1:]]
        width=col.width/12700
        cuts=set()
        for c in cells:
            fill=c._tc.find('./{*}tcPr/{*}gradFill')
            if fill is None:continue
            direction=fill.find('{*}lin')
            if direction is None or direction.get('ang','0') not in ('0','10800000'):return False
            stops=[float(q.get('pos'))/100000 for q in fill.findall('./{*}gsLst/{*}gs') if q.get('pos','').isdigit()]
            for a,b in zip(stops,stops[1:]):
                if 0<a<1 and 0<=b-a<.0002:
                    cuts.add(1-a if direction.get('ang')=='10800000' else a)
        if cuts:zones.append((width,max(cell_width(c.text)*pt for c in cells),cuts))
    if not zones:return
    # Reserve space for bold digits. Use the same fractional column position for comparable data.
    def distance(x):
        return min(min(abs(cut-x)*w-size*.55 for cut in {0.,1.,*cuts}) for w,size,cuts in zones)
    candidates=[c/100 for c in range(48,83) if distance(c/100)>2.5]
    return max(candidates,key=lambda c:(min(distance(c),9),-abs(c-.52))) if candidates else False


def numeric_spacing(shape,opt):
    """Right tabular alignment, with a safe distance from the next column.
    Retain row fills, data bars, cell flags, typeface, embedded symbols and source order.
    """
    from pptx.enum.text import PP_ALIGN
    from arrange import cell_width
    if not opt.get('numeric_spacing') or not opt.get('grid_pt') or opt.get('locked'):return
    table=shape.table
    cols=list(table.columns)
    rows=list(table.rows)
    if len(rows)<2 or len(cols)<2:return
    if any(c.is_merge_origin or c.is_spanned for row in rows for c in row.cells):return
    pt=opt['grid_pt']
    anchor=bar_position(table,pt)
    for j,col in enumerate(cols):
        cells=[row.cells[j] for row in rows]
        if any(len(c.text_frame.paragraphs)!=1 or '\v' in c.text for c in cells):continue
        available=col.width/12700
        lengths=[pt*cell_width(c.text) for c in cells]
        if j==0:
            if all(c.text_frame.paragraphs[0].alignment==PP_ALIGN.LEFT for c in cells):
                gap=min(pt*.57,(available-max(lengths)-8)*.68)
                if gap>=5:
                    for c in cells:c.margin_left=Pt(gap)
            continue
        if not all(re.fullmatch(r'[-−+]?\d[0-9,]*(?:\.\d+)?[%‰％]?',c.text.strip()) for c in cells[1:]):continue
        if not all(c.text_frame.paragraphs[0].alignment==PP_ALIGN.RIGHT for c in cells[1:]):continue
        suffix={re.search(r'([%‰％]?)$',c.text.strip())[1] for c in cells[1:]}
        decimals={len(c.text.split('.',1)[-1].rstrip('%‰％')) if '.' in c.text else 0 for c in cells[1:]}
        if len(suffix)>1 or len(decimals)>1:continue
        # Align the right edges of the values; center their maximum width within the column.
        inset=min(.43*available,(available-max(lengths[1:]))*.47)
        if anchor is False:continue
        if anchor is not None:
            inset=(1-anchor)*available-.5*max(lengths[1:])
        if inset<5:continue
        head=cells[0]
        if head.text_frame.paragraphs[0].alignment in (PP_ALIGN.RIGHT,PP_ALIGN.CENTER) and lengths[0]+6<=available:
            head.text_frame.paragraphs[0].alignment=PP_ALIGN.CENTER
        else:continue
        for c in cells[1:]:c.margin_right=Pt(inset)


def lead(items,options):
    """Match lead text against actual table entries only. Never estimate or infer an optimum."""
    if not options.get('theme_emphasis',True) or not options.get('inline_emphasis',True):return
    body=next((o for o in items if o.get('style_role')=='lead' and o.get('kind')=='text'),None)
    tab=next((o for o in items if o.get('journal_table')),None)
    if not body or not tab or not tab.get('rows') or body.get('emphasis'):return
    phrase=body.get('text','')
    style=tab['journal_table']
    if not phrase or body.get('ink',{}).get('background')!=style['paper']:return
    anchors=[]
    table=tab['rows']
    if not tab.get('table_extrema'):
        matches=[]
        for i,row in enumerate(table[1:],1):
            key=str(row[0]).strip()
            if len(key)<3 or len(key)>32:continue
            match=re.search(r'(?<![A-Za-z0-9_\-])'+re.escape(key)+r'(?![A-Za-z0-9_\-])',phrase)
            if match:matches.append((i,match))
        if len(matches)==1 and len(table)>2 and options.get('editorial',True):
            index,m=matches[0]
            tab['named_row']=index
            anchors.append(dict(start=m.start(),end=m.end()))
    else:
        exact={str(table[i-1][j-1]) for i,j in tab['table_extrema']}
        for m in re.finditer(r'(?<![A-Za-z0-9.\-+−])[-−+]?\d+(?:\.\d+)?[%‰％]?(?![\d.%‰％])',phrase):
            if m[0] in exact:anchors.append(dict(start=m.start(),end=m.end()))
    if anchors:
        body.update(bold=False,ink=dict(rgb=style['ink'],background=style['paper']),emphasis=anchors,
                    emphasis_ink=dict(rgb=style['accent'],background=style['paper']))



def lightness(rgb):
    y=theme.lum(rgb)
    return 116*(y**(1/3))-16 if y>(6/29)**3 else (29/3)**3*y

def tones(style):
    """Four stable positions for small, new charts. Tint or shade actual theme swatches."""
    from colorsys import rgb_to_hsv
    paper=style['base'];L=lightness(paper)
    if 28<L<84:return style['colors']
    pool=list(dict.fromkeys(style['colors']))
    if not pool:return [style['ink']]
    def hue(t):
        h,s,v=rgb_to_hsv(*(i/255 for i in bytes.fromhex(t)))
        return h*360 if s>.17 else None
    def choose(t,d):
        toward='FFFFFF' if lightness(t)<d else '000000'
        opts=[theme.blend(t,toward,i/100) for i in range(101)]
        eligible=[x for x in opts if theme.ratio(x,paper)>=3.35]
        return min(eligible,key=lambda x:abs(lightness(x)-d)) if eligible else t
    def distance(x,y):
        return min(abs(x-y),360-abs(x-y))
    def cost(t,peers):
        h=hue(t)
        if h is None:return 25
        others=[hue(p) for p in peers if hue(p) is not None]
        if not others:return 0
        red=lambda k:k<20 or k>335
        green=lambda k:75<k<161
        rg=any((red(h) and green(k)) or (green(h) and red(k)) for k in others)
        return (90 if rg else 0)+max(0,48-min(distance(h,k) for k in others))
    # Fixed levels, independent of series count. The graphic still carries marker or positional keys.
    chosen=[]
    for target in ([31,55,18,43] if L>=84 else [65,88,53,77]):
        if not chosen:base=pool.pop(0)
        elif pool:
            base=min(pool,key=lambda t:cost(t,chosen))
            pool.remove(base)
            if cost(base,chosen)>65:base=style['ink']
        else:base=style['ink']
        chosen.append(choose(base,target))
    return chosen

def assign_series(plan):
    """An exact, repeated series name keeps its colour and symbol, even when the order changes."""
    selections=[]
    for p in plan['pages']:
        if not p.get('journal_colors',plan.get('journal_colors',True)):continue
        if p.get('preserve_chart_style',plan.get('preserve_chart_style')):continue
        for v in p.get('items',[]):
            if v.get('kind')!='chart' or not v.get('plot_text') or not v.get('reading_style') or v.get('colors'):continue
            names=[r[0] for r in v['series']]
            if 2<=len(names)<=4 and all(isinstance(n,str) and n.strip() for n in names) and len(names)==len(set(names)):
                selections.append((v,names))
    union=list(dict.fromkeys(n for v,names in selections for n in names))
    for item,names in selections:
        keys=union if len(union)<=4 else names
        item['plot_text']['tone_keys']=[keys.index(n) for n in names]

def chart_paper(chart,spec,style,item):
    """Use a light plotting surface only when a native data table has a forced white backdrop on export."""
    from pptx.dml.color import RGBColor
    cfg=item['plot_text'];keys=cfg.get('tone_keys')
    if not keys or item.get('colors') or spec.get('presentation')!='native data table':return
    if theme.lum(style['base'])>=.32:return
    # Change only our generated styles. In particular, do not touch a migrated source workbook.

    paper='F8FAFC'
    alt=dict(base=paper,ink='233546',grid='D1D9E0',colors=style['colors'])
    theme.chart_canvas(chart,alt)
    ink=RGBColor.from_string(alt['ink'])
    fill=tones(alt)
    for j,series in enumerate(chart.series):
        rgb=RGBColor.from_string(fill[keys[j]])
        if item['chart']=='line':
            series.format.line.color.rgb=rgb
            series.marker.format.fill.fore_color.rgb=rgb
            series.marker.format.line.color.rgb=rgb
        else:series.format.fill.fore_color.rgb=rgb
    chart.value_axis.major_gridlines.format.line.color.rgb=RGBColor.from_string(alt['grid'])
    for ax in (chart.value_axis,chart.category_axis):
        ax.format.line.color.rgb=RGBColor.from_string('91A0AC')
        ax.tick_labels.font.color.rgb=ink
        if ax.has_title:
            for p in ax.axis_title.text_frame.paragraphs:
                for f in [p.font,*[r.font for r in p.runs]]:f.color.rgb=ink
    # dTable style, axis captions, inherited row keys. Fixed label contrast on either Office engine.
    for node in chart._element.findall('.//{*}dTable//{*}srgbClr'):node.set('val',alt['ink'])
    if chart.has_legend:chart.legend.font.color.rgb=ink
    spec.update(canvas=paper,canvas_reason='prevent white native table text on white export backgrounds')

