"""Conservative native data tables for crowded grouped columns and close, labelled lines."""
import re
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from lxml.etree import QName

def close_lines(chart,area,spec,profile):
    """Estimate label collisions from numbers, keeping the series, point positions and scales intact."""
    from math import isfinite
    root=chart._element
    line=area.find(qn('c:lineChart'))
    if line is None or not line.xpath('./c:grouping[@val="standard"]'):return
    if not profile or not profile['table_safe'] or spec['categories']>24:return
    if any(QName(n).localname in {'dispUnits','logBase','dropLines','hiLowLines','upDownBars',
           'pictureOptions','crossesAt','dateAx','dataLabel','externalLink'} for n in root.iter()if isinstance(n.tag,str)):return
    if any(n.get('val','1') not in ('0','false')for n in line.iter(qn('c:smooth'))):return
    if len(area.findall(qn('c:valAx')))!=1 or len(area.findall(qn('c:catAx')))!=1:return
    ax=area.find(qn('c:valAx'))
    cat=area.find(qn('c:catAx'))
    if (ax.xpath('./c:delete[@val="1" or @val="true" or not(@val)]|./c:tickLblPos[@val="none"]') or
        not ax.xpath('./c:axPos[@val="l"]') or not cat.xpath('./c:axPos[@val="b"]')):return
    if any(n.get('val') not in ('nextTo','low') for n in cat.findall(qn('c:tickLblPos'))):return
    if any(n.get('rot','0')!='0' or n.get('vert','horz')!='horz' for n in cat.iter(qn('a:bodyPr'))):return
    if any(n.get('val')=='midCat' for n in ax.findall(qn('c:crossBetween'))):return
    if any(n.get('val') not in ('t','b','ctr') for n in line.findall('./{*}dLbls/{*}dLblPos')):return
    cats=[str(c.label or '')for c in chart.plots[0].categories]
    keys=[s.name or ''for s in chart.series]
    if len(set(cats+keys))!=len(cats)+len(keys) or any(not t.strip() or re.search(r'[\n\r\t]',t) for t in cats+keys):return
    rows=[s.values for s in chart.series]
    if not rows or any(len(row)!=len(cats) for row in rows):return
    for j,s in enumerate(line.findall(qn('c:ser'))):
        idx=s.find(qn('c:idx'))
        if idx is None or idx.get('val')!=str(j):return
        if any(n.tag in (qn('a:noFill'),qn('a:blipFill')) for n in s.findall('./{*}spPr/{*}ln/*')):return
        if len(s.findall('./{*}cat/{*}strRef'))!=1:return
    if any(n.tag==qn('c:externalData') and n.xpath('./c:autoUpdate[@val="1" or @val="true"]')for n in root):return
    vals=[n for row in rows for n in row]
    if not vals or any(not isinstance(x,(float,int)) or not isfinite(x)for x in vals):return
    def limit(tag,default):
        a=ax.find('./{*}scaling/{*}'+tag)
        return float(a.get('val')) if a is not None else default
    try:
        low,high=limit('min',min(vals)),limit('max',max(vals))
    except (ValueError,TypeError):return
    if not isfinite(high-low) or low>min(vals) or high<max(vals) or high<=low:return
    # Two or more categories are predicted to place labels within a line height.
    # Use the observed value range unless the chart specifies the display bounds.
    h=spec['frame_pt'][1]*.72
    gaps=[min(b-a for a,b in zip(v,v[1:]))for v in (sorted(x)for x in zip(*rows))]
    risks=sum(g*h/(high-low)<1.24*spec['sizes']['value'] for g in gaps)
    if risks<max(2,len(cats)//5):return
    spec['close_categories']=risks
    return line

def eligible(chart,spec,profile=None,created=False):
    """Require a rectangular grid of exact values, standard keys and no local annotations."""
    import plot_values
    root=chart._element
    w,h=spec['frame_pt']
    rows,cols=spec['series'],spec['categories']
    if (len(chart.plots)!=1 or not 2<=rows<=4 or cols<3 or
        spec['requested_min']>16 or h<210 or not chart.has_legend):return
    area=root.find('./{*}chart/{*}plotArea')
    if area is None or any(n.tag==qn('c:dTable') for n in area):return
    bar=area.find(qn('c:barChart'))
    line=bar is None
    if not line and (h<242 or (not created and h<270)):return
    if not line and not created and (cols<6 or rows*cols<24):
        # For smaller imported charts demand the full workbook, a visible value axis and ordinary cells.
        if (not profile or profile['plain'] or not profile['table_safe'] or
            len(area.findall(qn('c:valAx')))!=1 or not all(t.find('./{*}cat/{*}strRef') is not None
                 for t in bar.findall(qn('c:ser')))):return
    if line:
        bar=close_lines(chart,area,spec,profile)
        if bar is None:return
    elif (spec['capacity']['value']>=spec['requested_min'] or not bar.xpath('./c:barDir[@val="col"]') or
          not bar.xpath('./c:grouping[@val="clustered"]')):return
    # Exclude filtered, formatted, reversed, partial and custom data representations.
    if any(QName(n).localname in {'dLbl','legendEntry','trendline','errBars','multiLvlStrRef',
           'manualLayout','extLst','tickLblSkip','tickMarkSkip','dPt','dataLabel','sp3d','view3D','pivotSource'}
           for n in root.iter() if isinstance(n.tag,str)):return
    if any(n.get('val')=='maxMin' for n in root.iter(qn('c:orientation'))):return
    if len(list(root.iter(qn('c:dLbls'))))!=1 or len(list(root.iter(qn('c:catAx'))))!=1:return
    ax=area.find(qn('c:catAx'))
    if ax is None or ax.xpath('./c:delete[@val="1" or @val="true" or not(@val)]|./c:tickLblPos[@val="none"]'):return
    if any(len(n.findall(qn('c:cat')))!=1 for n in bar.findall(qn('c:ser'))):return
    if any(n.get('val','1') not in ('0','false') for n in bar.findall(qn('c:varyColors'))):return
    lbl=bar.find(qn('c:dLbls'))
    if lbl is None or not lbl.xpath('./c:showVal[@val="1" or @val="true"]'):return
    for child in lbl:
        k=QName(child).localname
        if k.startswith('show') and k not in ('showVal','showLeaderLines') and child.get('val','1') not in ('0','false'):return
        if k in ('spPr','separator','delete','leaderLines'):return
    profile=profile or plot_values.profile(chart)
    if not profile:return
    if any(int(n.get('sz','0'))>1600 for n in lbl.iter()):return
    legend=root.find('./{*}chart/{*}legend')
    if legend is None or any(QName(n).localname not in ('layout','legendPos','overlay','txPr') for n in legend):return
    if any(n.get('val') not in ('b','r') for n in legend.findall(qn('c:legendPos'))):return
    for control in (legend,lbl):
        if any((n.tag.endswith('Fill') and not (created and control is lbl and n.tag==qn('a:solidFill'))) or n.get('rot','0')!='0' or
               n.get('vert','horz')!='horz' or n.get('baseline','0')!='0' for n in control.iter()):return
    # Reject explicitly painted canvases and series with different category caches.
    for canvas in (root,area):
        if created and canvas is root:continue  # our own uniform canvas, chart ink was set explicitly
        if any(n.tag.endswith('Fill') and not n.tag.endswith('noFill') for node in canvas.findall(qn('c:spPr')) for n in node):return
    caches=[[(v.get('idx'),v.findtext(qn('c:v'),'')) for v in group.iter(qn('c:pt'))] for group in bar.iter(qn('c:cat'))]
    if len(caches)!=rows or any(row!=caches[0] or len(row)!=cols for row in caches):return
    if any(idx!=str(j) for j,(idx,_) in enumerate(caches[0])):return
    keys=[s.name or '' for s in chart.series]
    cats=[str(c.label or '') for c in chart.plots[0].categories]
    if len(cats)!=cols or len(set(cats))!=cols or len(set(keys))!=rows or not all(cats+keys):return
    if any(len(s.values)!=cols for s in chart.series):return
    if not plot_values.matches_workbook(chart,profile,keys_required=created or (not line and (cols<6 or rows*cols<24))):return
    def width(t):
        return sum(.3 if a in ' .ilr-:' or (not profile['plain'] and a in 'ft') else .67 if a.isupper() and a.isascii() else .56 if a.isdigit() else .51 if a.isascii() else 1.0 for a in t)
    widest=max(width(word) for c in cats for word in re.split(r'(?=-)|\s+',c))
    high=max(int(n.get('sz','0')) for ctrl in (lbl,legend,ax) for n in ctrl.iter())
    for pt in range(18 if line else 16,spec['requested_min']-1,-1):
        pitch=(w-(max(map(width,keys))+3)*pt-18)/cols
        numeric_width=profile['max_digits']*.58+.34
        if not profile['plain']:numeric_width=max(numeric_width,max(map(width,profile['labels']))+.55)
        if pitch<numeric_width*pt:continue
        if max(widest*pt*.99,max(map(width,cats))*pt*.475)>pitch:continue
        budget=.50 if line and cols<9 and rows<=3 and h>=228 else .42
        if (line and spec.get('measured_frame') and cols<=12 and rows==4 and h>=270 and
                h-(rows+2.5)*pt*1.38>=141):budget=max(budget,.49)
        if (rows+2.5)*pt*1.38>h*budget:continue
        if high>pt*100:continue
        if line:
            # A chart table is aligned to the actual plot, after the value axis and title.
            # The key of a line without markers can consume a full extra em on LibreOffice.
            pitch=min(pitch,(w-6.5*spec['sizes']['tick'])/cols)
            label=max(map(width,profile['labels']))
            name=max(map(width,keys))
            need=max(label+.37,profile['max_digits']*.56+.17,widest+.24)
            if '%' in profile['format']:
                # Some fonts give % almost a full em. Leave an extra fifth of
                # an em when there is room to step down, keeping the original
                # lower bound at the user's floor. Verify whole labels in PDF.
                reserve=.90 if pt>spec['requested_min'] else .70
                need=max(need,label+reserve)
            if max(need,name+.63)*pt>pitch:continue
            if name>2.85 or any(re.search(r'\s',k) for k in keys):continue
            separate=(name+1.65)*pt>pitch
            if separate:
                if not legend.xpath('./c:legendPos[@val="b"]'):continue
                if legend.xpath('./c:overlay[@val="1" or @val="true" or not(@val)]'):continue
                if (rows+3.5)*pt*1.38>h*.46:continue
            spec['line_key']='bottom legend' if separate else 'row keys'
        elif not profile['plain'] and (max(map(width,keys))+.81)*pt>.95*pitch:continue
        return pt
    # Structural and format checks passed, but the chart table is too narrow.
    # A different, explicit inside-column check may still approve tall, dark columns.
    if not line and not profile['plain'] and high<=1400:return 0

def install(chart,pt,keep_legend=False,ink=None):
    """Move only display controls. The data cache, axis, series, workbook and labels remain native."""
    root=chart._element
    area=root.find('./{*}chart/{*}plotArea')
    labels=area.find('./{*}barChart/{*}dLbls')
    if labels is None:labels=area.find('./{*}lineChart/{*}dLbls')
    labels.getparent().remove(labels)
    if not keep_legend:chart.has_legend=False
    table=OxmlElement('c:dTable')
    for name,val in [('showHorzBorder',1),('showVertBorder',0),('showOutline',0),('showKeys',int(not keep_legend))]:
        n=OxmlElement('c:'+name)
        n.set('val',str(val))
        table.append(n)
    text=OxmlElement('c:txPr')
    text.append(OxmlElement('a:bodyPr'))
    text.append(OxmlElement('a:lstStyle'))
    p=OxmlElement('a:p')
    prop=p.get_or_add_pPr().get_or_add_defRPr()
    prop.set('sz',str(pt*100))
    if ink:
        fill=OxmlElement('a:solidFill')
        color=OxmlElement('a:srgbClr')
        color.set('val',ink)
        fill.append(color);prop.append(fill)
    text.append(p)
    table.append(text)
    area.insert(next((j for j,n in enumerate(area) if n.tag in (qn('c:spPr'),qn('c:extLst'))),len(area)),table)

def check(shape,spans):
    """Read every series row and its actual PDF column centers, including split category names."""
    data=shape['chart']
    x,y,w,h=[v*72 for v in shape['box']]
    items=[(t,a,b,pt) for t,a,b,pt,*_ in spans if x-2<=a<=x+w+2 and y-2<=b<=y+h+2]
    if not data.get('categories'):return [['chart table missing category metadata']]
    cats=data['categories']
    problems=[]
    def clean(t):return ''.join(t.split()).replace('−','-')
    rows=[]
    for t,a,b,pt in sorted(items,key=lambda s:s[2]):
        if not rows or abs(b-rows[-1][0])>max(2,pt*.25):rows.append((b,[]))
        rows[-1][1].append((a,t,pt))
    centers=None
    y0=float('inf')
    prev_y=None
    for name,values in data['series']:
        if not all(isinstance(v,(int,float)) for v in values):return [['chart table check nonnumeric values']]
        from plot_values import expected
        goal=[expected(shape,v) for v in values]
        ok=[]
        for b,parts in rows:
            ordered=sorted(parts)
            n=len(goal)
            if len(ordered)<=n:continue
            if clean(''.join(t for a,t,pt in ordered[:-n]))!=clean(name or ''):continue
            if [clean(t) for a,t,pt in ordered[-n:]]!=goal:continue
            xs=[a+.28*pt*len(t) for a,t,pt in ordered[-n:]]
            if centers and (len(centers)!=len(xs) or max(abs(a-b)for a,b in zip(centers,xs))>4):continue
            ok.append((b,xs))
        if len(ok)!=1:problems.append(['chart table row missing or displaced',name])
        else:
            ypos,centers=ok[0]
            if prev_y is not None and ypos<=prev_y:problems.append(['chart table series order',name])
            prev_y=ypos
            y0=min(y0,ypos)
    if not centers or len(centers)!=len(cats):return problems or [['chart table columns ambiguous']]
    if shape.get('bottom_line_legend'):
        wanted=[clean(k)for k,_ in data['series']]
        actual=[clean(t)for a,t in sorted((a,t)for t,a,b,pt in items
                                         if b>prev_y+2 and clean(t) in wanted)]
        if actual!=wanted:problems.append(['missing or reordered line legend',actual])
    pitch=(centers[-1]-centers[0])/max(1,len(centers)-1)
    if pitch<=0:return problems+[['chart table column order']]
    from plot_type import em
    for pos,(name,cx) in enumerate(zip(cats,centers)):
        if abs(cx-centers[0]-pos*pitch)>max(4.5,min(8,.16*pitch)):
            problems.append(['chart table irregular data column',name])
        # The PDF visitor can also return the entire rotated axis title as a
        # horizontal span at the left edge. Reject by the actual left boundary.
        words=sorted((b,a,t,pt) for t,a,b,pt in items if b<y0-2 and a>=cx-.56*pitch
                     and abs(a+.46*pt*em(t)-cx)<.48*pitch)
        if clean(''.join(t for b,a,t,pt in words))!=clean(name):
            problems.append(['chart table category mismatch',name])
        elif len(words)==1:
            b,a,t,pt=words[0]
            if abs(a+.46*pt*em(t)-cx)>max(4.5,min(8,.19*pitch)):
                problems.append(['chart table category offset',name])
    return problems
