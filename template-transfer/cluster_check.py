"""Check clear grouped bar and column labels against category anchors on the rendered page."""
from pptx.oxml.ns import qn
from statistics import median
from lxml.etree import QName
import re
import unicodedata

def standard(chart,meta):
    """Read-only classifier. Reject custom placement, stacked bars, ordered overrides and wrapped keys."""
    data=meta['chart']
    if (not meta.get('show_values') or meta.get('chart_table') or meta.get('inside_columns') or
        not meta.get('box') or len(chart.plots)!=1 or
        data['type'].split()[0] not in ('BAR_CLUSTERED','COLUMN_CLUSTERED')):return
    names=[name or '' for name,_ in data['series']]
    keys=data.get('categories') or []
    n,m=len(keys),len(names)
    if not 2<=m<=4 or not 3<=n<=32 or len(set(keys+names))!=m+n:return
    if not all(re.fullmatch(r'[^\W\d_][\w .-]{0,22}',v) for v in names+keys):return
    if not all(len(vs)==n and all(isinstance(v,(int,float)) and 0<v<=99999
               for v in vs) for _,vs in data['series']):return
    root=chart._element
    area=root.find('./{*}chart/{*}plotArea')
    if area is None:return
    plot=area.find(qn('c:barChart'))
    axis=area.find(qn('c:catAx'))
    legend=root.find('./{*}chart/{*}legend')
    if plot is None or axis is None or legend is None:return
    if any(QName(v).localname in {'dLbl','legendEntry','dTable','trendline','errBars','multiLvlStrRef','sp3d',
           'manualLayout','extLst','tickLblSkip','tickMarkSkip','dPt','pivotSource','dispUnits'}
           for v in root.iter() if isinstance(v.tag,str)):return
    if any(t.get('val')=='maxMin' for t in root.iter(qn('c:orientation'))):return
    if any(t.get('val','0') not in ('0','0%') for t in plot.findall(qn('c:overlap'))):return
    if not plot.xpath('./c:grouping[@val="clustered"]') or len(list(root.iter(qn('c:dLbls'))))!=1:return
    if axis.xpath('./c:delete[@val="1" or @val="true" or not(@val)]|./c:tickLblPos[@val!="nextTo"]'):return
    lbl=plot.find(qn('c:dLbls'))
    if lbl is None or not lbl.xpath('./c:dLblPos[@val="outEnd"]'):return
    if any(QName(v).localname.startswith('show') and QName(v).localname not in ('showVal','showLeaderLines')
           and v.get('val','1') not in ('0','false') for v in lbl):return
    import plot_values
    profile=plot_values.profile(chart)
    if not profile or (not profile['plain'] and meta.get('plot_number_format')!=profile['format']):return
    if any(v.get('rot','0')!='0' or v.get('vert','horz')!='horz' for c in (lbl,axis,legend)
           for v in c.iter(qn('a:bodyPr'))):return
    rows=plot.findall(qn('c:ser'))
    for j,r in enumerate(rows):
        if not r.xpath('./c:order') or r.xpath('./c:order')[0].get('val')!=str(j):return
        cat=r.find(qn('c:cat'))
        if cat is None or [v.findtext(qn('c:v'),'') for v in cat.iter(qn('c:pt'))]!=keys:return
    if len(rows)!=m:return
    if min(meta['box'][2:])<=0:return
    gap=plot.find(qn('c:gapWidth'))
    if gap is None or not re.fullmatch(r'\d{1,3}%?',gap.get('val','')):return
    gap=int(gap.get('val').rstrip('%'))
    if gap>500:return
    return {'horizontal':data['type'].startswith('BAR_'),'gap':gap/100}

def positions(shape,spans):
    """Project onto the category axis. Ignore numeric axis ticks and require one value per series slot."""
    meta=shape['regular_cluster']
    horizontal=meta['horizontal']
    data=shape['chart']
    cats=data['categories']
    series=data['series']
    m=len(series)
    x,y,w,h=[72*v for v in shape['box']]
    local=[(t.strip(),a,b,pt) for t,a,b,pt,*_ in spans if x-2<=a<x+w+2 and y-2<=b<y+h+2]
    def norm(t):return ''.join(t.split())
    def coord(t,a,b,pt):
        # PDF text origins run from the upper left. Default horizontal-bar order is bottom to top.
        if horizontal:return -b
        em=sum(1.0 if unicodedata.east_asian_width(ch) in ('W','F') else
               .28 if ch in " iIl.,'" else .36 if ch in 'frt-' else
               .56 if ch.isdigit() else .85 if ch=='%' else .66 if ch.isupper() else .51 for ch in t)
        return a+pt*em*.5
    failures=[]
    anchors=[]
    for label in cats:
        matches=[part for part in local if norm(part[0])==norm(label)]
        if len(matches)!=1:return [['inspect missing or ambiguous cluster category',label]]
        anchors.append(matches[0])
    ticks=[coord(*a) for a in anchors]
    pitch=median(r-l for l,r in zip(ticks,ticks[1:]))
    if pitch<=0 or any(abs(t-ticks[0]-j*pitch)>max(4,pitch*.08) for j,t in enumerate(ticks)):
        return [['inspect irregular category spacing or order']]
    step=pitch/(m+meta['gap'])
    tolerance=min(step*.33,max(3.6,min(9,step*.21)))
    for label,_ in series:
        if not any(norm(t)==norm(label) for t,*_ in local):
            failures.append(['inspect cluster legend entry',label])
    for j,(key,tick,anchor) in enumerate(zip(cats,ticks,anchors)):
        matches=[]
        for t,a,b,pt in local:
            if not re.fullmatch(r'\d{1,5}(?:\.\d{1,5})?%?',t):continue
            if (horizontal and a<=anchor[1]) or (not horizontal and b>=anchor[2]):continue
            v=coord(t,a,b,pt)
            if abs(v-tick)<pitch*.49:matches.append((v,t))
        if len(matches)!=m:
            failures.append(['inspect cluster label count',key,len(matches),m])
            continue
        for i,((location,actual),(name,values)) in enumerate(zip(sorted(matches),series)):
            expected=tick+(i-(m-1)/2)*step
            if abs(location-expected)>tolerance:
                failures.append(['inspect cluster position',key,name,round(location-expected,2)])
            from plot_values import expected as formatted
            target=formatted(shape,values[j])
            if actual!=target:
                failures.append(['inspect cluster value',key,name,target,actual])
    return failures
