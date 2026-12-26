"""Native inside-end labels for narrow but sufficiently tall and contrasting grouped columns."""
from pptx.oxml.ns import qn
from pptx.enum.chart import XL_DATA_LABEL_POSITION as POS
from pptx.dml.color import RGBColor
import re,statistics,theme

def suitable(chart,spec,table,profile=None):
    """Use only after the common plain-chart checks in dense_plot. Change no point or axis values."""
    if table is None or spec['series']!=2:return
    root=chart._element
    w,h=spec['frame_pt']
    pt=max(14,spec['requested_min'])
    pitch=.845*w/spec['categories']
    if profile and not profile['plain']:pt=max(pt,min(16,int(pitch/2.3)))
    # The chart table's legend column can wrap into individual letters on some engines.
    longest=max(len(s.name or '') for s in chart.series)
    if pitch<2.15*pt:return
    # A column key and the series name share a narrow cell. Avoid one-letter wrapping.
    budget=(longest*.57+.48)*pt if profile and profile['plain'] else longest*pt*.57/1.38
    if table and budget<pitch and (not profile or profile['table_safe']):return
    cats=[c.label for c in chart.plots[0].categories]
    if not all(re.fullmatch(r'[a-zA-Z][a-zA-Z0-9._-]{0,8}',str(c)) for c in cats):return
    if not all(re.fullmatch(r'[\w -]{1,23}',s.name or '') for s in chart.series):return
    if max(map(len,cats))*pt*.68>h*.225:return
    area=root.find('./{*}chart/{*}plotArea')
    bar=area.find(qn('c:barChart'))
    if any(n.get('val','0')!='0' for n in bar.findall(qn('c:overlap'))):return
    if any(n.get('val')!='outEnd' for n in bar.findall('./{*}dLbls/{*}dLblPos')):return
    if any(n.get('val') not in ('b','nextTo','low') for n in area.findall('./{*}catAx/{*}axPos')+
           area.findall('./{*}catAx/{*}tickLblPos')):return
    if any(n.get('rot','0')!='0' or n.get('vert','horz')!='horz' for n in area.findall('./{*}catAx/{*}txPr/{*}bodyPr')):return
    for n in bar.findall(qn('c:ser')):
        fill=n.find('./{*}spPr/{*}solidFill/{*}srgbClr')
        if fill is None or len(fill) or not re.fullmatch('[a-fA-F0-9]{6}',fill.get('val','')):return
        if theme.ratio(fill.get('val'),'FFFFFF')<4.5:return
    values=[v for s in chart.series for v in s.values]
    limits=area.find('./{*}valAx/{*}scaling')
    if not min(values)>0 or limits is None or limits.find(qn('c:logBase')) is not None:return
    if any(float(n.get('val','0'))!=0 for n in limits.findall(qn('c:min'))):return
    ceiling=next((float(n.get('val')) for n in limits.findall(qn('c:max'))),max(values)*1.5)
    digits=profile['max_digits'] if profile else max(len(str(int(v))) for v in values)
    if ceiling<max(values) or h*.49*min(values)/ceiling<pt*(digits*.68+1.1):return
    return pt

def install(chart):
    plot=chart.plots[0]
    plot.gap_width=14
    plot.data_labels.position=POS.INSIDE_END
    plot.data_labels.font.color.rgb=RGBColor.from_string('FFFFFF')
    area=chart._element.find('./{*}chart/{*}plotArea')
    for node in (area.find('./{*}barChart/{*}dLbls'),area.find(qn('c:catAx'))):
        body=node.find('./{*}txPr/{*}bodyPr')
        body.set('rot',str(-90*60000))
        body.set('wrap','none')

def legend_clearance(chart):
    from pptx.oxml.xmlchemy import OxmlElement
    legend=chart._element.find('./{*}chart/{*}legend')
    if legend is None:return
    pos=legend.find(qn('c:legendPos'))
    if pos is None:
        pos=OxmlElement('c:legendPos')
        legend.insert(0,pos)
    pos.set('val','t')
    overlay=legend.find(qn('c:overlay'))
    if overlay is None:
        overlay=OxmlElement('c:overlay')
        legend.insert_element_before(overlay,'c:spPr','c:txPr','c:extLst')
    overlay.set('val','0')

def detect(chart):
    root=chart._element
    def turned(n):
        return any(b.get('rot')=='-5400000' for b in root.findall(n+'/{*}txPr/{*}bodyPr'))
    bar='./{*}chart/{*}plotArea/{*}barChart/'
    return (turned(bar+'{*}dLbls') and turned('./{*}chart/{*}plotArea/{*}catAx') and
            any(n.get('val')=='14' for n in root.findall(bar+'{*}gapWidth')) and
            any(n.get('val')=='inEnd' for n in root.findall(bar+'{*}dLbls/{*}dLblPos')))

def check(shape,spans,angles):
    """Combine glyphs along shared baselines. Match each pair to the tick at its midpoint."""
    x,y,w,h=[a*72 for a in shape['box']]
    def inside(a,b):return x-2<=a<=x+w+2 and y-2<=b<=y+h+2
    groups=[]
    for t,a,b,pt,deg in sorted(angles or [],key=lambda s:s[1]):
        if abs(deg-90)>.4 or not inside(a,b):continue
        if not groups or abs(a-groups[-1][0])>.8:groups.append((a,[]))
        groups[-1][1].append((b,t))
    def clean(t):return ''.join(t.split())
    seq=[(a,max(r[0] for r in words),clean(''.join(t for _,t in sorted(words,reverse=True)))) for a,words in groups]
    obj=shape['chart']
    cats=obj.get('categories',[])
    n=len(cats)
    series=obj['series']
    if (not n or len(series)!=2 or any(len(v)!=n for _,v in series) or
        any(v is None for _,values in series for v in values)):return [['inspect rotated column structure']]
    names=clean(''.join(t for t,a,b,*_ in spans if inside(a,b)))
    problems=[['missing legend entry',s] for s,v in series if not s or clean(s) not in names]
    legend=[(a,b,pt,t) for t,a,b,pt,*_ in spans if inside(a,b) and clean(t) in {clean(name) for name,_ in series if name}]
    for label,ax,ay,pt,deg in angles or []:
        if abs(deg-90)>.4 or not inside(ax,ay):continue
        for lx,ly,lp,text in legend:
            if (max(ax-.83*pt,lx)<min(ax+.11*pt,lx+.51*len(text)*lp)-1 and
                max(ay-.54*len(label)*pt,ly-.82*lp)<min(ay,ly+.12*lp)-1):
                problems.append(['legend over rotated label',text,label])
    fits=[]
    for k in range(len(seq)-3*n+1):
        rows=[seq[i:i+3] for i in range(k,k+3*n,3)]
        if [v[1][2] for v in rows]!=[clean(t) for t in cats]:continue
        failures=[]
        pitch=statistics.median([q[1][0]-p[1][0] for p,q in zip(rows,rows[1:])]) if n>1 else 0
        for j,(left,cat,right) in enumerate(rows):
            if (abs((left[0]+right[0])/2-cat[0])>2.5 or cat[1]<=max(left[1],right[1]) or
                not .35*pitch<right[0]-left[0]<.62*pitch or
                abs(cat[0]-rows[0][1][0]-j*pitch)>2.5):
                failures.append(['rotated tick alignment',cats[j]])
            for data,(name,vs) in zip((left,right),series):
                from plot_values import expected
                if data[2]!=expected(shape,vs[j]):failures.append(['rotated column mismatch',cats[j],name])
        fits.append(failures)
    return problems+(fits[0] if len(fits)==1 else [['rotated categories missing or ambiguous']])
