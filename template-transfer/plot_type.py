"""Improve native chart type without recalculating, rewriting or hiding any data."""
from math import floor
from hashlib import sha256
import re,unicodedata
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from lxml import etree as ET

AXES={'catAx','dateAx','valAx','serAx'}
def em(s):
    return sum(1.03 if unicodedata.east_asian_width(c) in ('F','W') else
               .31 if c in ' .,:|i' else .64 for c in str(s))
def digest(root,table=False,columns=False):
    # Ignore only font attributes and newly created txPr. With rich labels in c:tx,
    # text, math, point values, formulas, formats, order and axis definitions all count.
    def node(a):
        return [a.tag,sorted((k,v) for k,v in a.attrib.items() if k!='sz'),a.text or '',
            [node(c) for c in a if c.tag!=qn('c:txPr') and not
                (table and c.tag in (qn('c:dTable'),qn('c:dLbls'),qn('c:legend'))) and not
                (columns and c.tag in (qn('c:gapWidth'),qn('c:dLblPos'))) and not
                (c.tag in (qn('a:rPr'),qn('a:defRPr'),qn('a:pPr')) and not len(c) and set(c.attrib)<={'sz'})]]
    return sha256(repr(node(root)).encode()).hexdigest()

def policy(chart,w,h,floor_pt=14):
    # Dimensions in points. Leave room for axes, grid and legend. Never discard ticks.
    names=[s.name or '' for s in chart.series]
    ns=max(1,len(names))
    cats=[x.findtext(qn('c:v'),'') for seq in chart._element.iter(qn('c:cat')) for x in seq.iter(qn('c:pt'))]
    fmt=next((f.get('formatCode','') for p in chart._element.iter(qn('c:dLbls')) for f in p.iter(qn('c:numFmt'))),'')
    if not fmt:
        codes={(n.text or '') for val in chart._element.iter(qn('c:val')) for n in val.iter(qn('c:formatCode'))}
        if len(codes)==1:fmt=codes.pop()
    def display(v):
        if isinstance(v,(int,float)):
            decimals=re.search(r'\.([0#]+)',fmt)
            if '%' in fmt or decimals:
                return format(v*(100 if '%' in fmt else 1),'.'+str(len(decimals[1]) if decimals else 0)+'f')+('%' if '%' in fmt else '')
            return format(v,'.12g')
        return str(v)
    values=[display(v) for s in chart.series for v in s.values if v is not None]
    nc=max([1]+[len(s.values) for s in chart.series])
    horizontal=any(x.get('val')=='bar' for x in chart._element.iter(qn('c:barDir')))
    clustered=any(x.get('val')=='clustered' for x in chart._element.iter(qn('c:grouping')))
    band=(h*.74 if horizontal else w*.80)/nc
    group=band/(ns if clustered else 1)
    digits=max([1.25]+[em(v) for v in values])
    catlen=max([1.5]+[em(t) for t in cats])
    desired=max(floor_pt,min(19,round(min(h/16.4,w/26.5))))
    cap=floor((band-.8)/(1.34 if horizontal else catlen+.19))
    data_cap=floor(group*(.74 if clustered else .87)/(1.22 if horizontal else digits+.22))
    if clustered and not horizontal and ns>=2 and data_cap<floor_pt and len(chart.plots)==1:
        # The actual gap is a percentage of one bar. A short gap permits more legible outside labels.
        bar=chart._element.find('./{*}chart/{*}plotArea/{*}barChart')
        if bar is not None and bar.xpath('./c:dLbls/c:dLblPos[@val="outEnd"]'):
            gap=bar.find(qn('c:gapWidth'))
            if (gap is not None and re.fullmatch(r'\d{1,3}%?',gap.get('val',''))
                and all(q.get('val') in ('0','0%') for q in bar.findall(qn('c:overlap')))):
                pitch=band/(ns+int(gap.get('val').rstrip('%'))/100)
                safe=floor(.94*pitch/(digits+.22))
                data_cap=max(data_cap,min(floor_pt,safe))
    if clustered and horizontal and ns>=2:
        # Horizontal end labels at different x positions may occupy the same vertical band.
        # Only take this allowance if every adjacent pair is separated in value units.
        sers=[s.values for s in chart.series]
        nums=[float(v) for group_values in sers for v in group_values if isinstance(v,(float,int))]
        spread=(max(nums+[0])-min(nums+[0])) or 1
        separated=all(a is None or b is None or abs(a-b)*w*.65/spread>digits*17+4
                       for left,right in zip(sers,sers[1:]) for a,b in zip(left,right))
        if separated:data_cap=max(data_cap,min(17,int(band/(ns+.4))))
    legend_cap=floor(w*.86/max(1,sum(2.2+em(t) for t in names)))
    # For highly crowded plots avoid pushing adjacent labels into one another.
    def constrained(goal,limit):
        return min(goal,max(floor_pt if limit>=floor_pt-1 else 11,limit))
    sizes=dict(tick=desired,category=constrained(desired,cap),title=min(26,desired+3),
               legend=constrained(min(18,desired),legend_cap),unit=desired,
               value=constrained(min(23,desired+3),data_cap))
    return dict(sizes=sizes,series=ns,categories=nc,frame_pt=[round(w),round(h)],
                capacity=dict(category=cap,value=data_cap,legend=legend_cap),
                requested_min=floor_pt,notes='Review label placement, number formats, legend and units on the actual export.')

def raise_existing(body,goal):
    changes=0
    for node in body.iter():
        if node.tag not in (qn('a:rPr'),qn('a:defRPr'),qn('a:endParaRPr')):continue
        if any('officeDocument/2006/math' in p.tag for p in node.iterancestors()):continue
        if node.get('baseline','0')!='0':continue
        size=int(node.get('sz','0'))
        if size and size<goal*100:
            node.set('sz',str(goal*100))
            changes+=1
    return changes

def update(node,after,goal):
    """Insert only in the schema location. Point-level overrides retain all non-size styling."""
    body=node.find(qn('c:txPr'))
    if body is None:
        body=OxmlElement('c:txPr')
        body.append(OxmlElement('a:bodyPr'))
        body.append(OxmlElement('a:lstStyle'))
        body.append(OxmlElement('a:p'))
        pos=next((i for i,n in enumerate(node) if ET.QName(n).localname in after),len(node))
        node.insert(pos,body)
    changes=raise_existing(body,goal)
    for p in body.findall(qn('a:p')):
        props=p.get_or_add_pPr().get_or_add_defRPr()
        if props.get('sz') is None:
            props.set('sz',str(goal*100))
            changes+=1
    for rich in node.findall('./{*}tx/{*}rich'):
        changes+=raise_existing(rich,goal)
        # A title with a bare rich-text run inherits chart defaults in some PDF exporters.
        # Supply a run size there as well, without overriding a larger local size or a script.
        for p in rich.findall(qn('a:p')):
            local=p.find('./{*}pPr/{*}defRPr')
            base=int(local.get('sz','0')) if local is not None else 0
            for r in p.findall(qn('a:r')):
                props=r.get_or_add_rPr()
                if props.get('baseline','0')=='0' and props.get('sz') is None:
                    props.set('sz',str(max(base,goal*100)))
                    changes+=1
    return changes
def axis_ink(root,axis,ink):
    # Keep explicit local colors. Set an inherited axis color on plain transparent canvases only.
    if not ink or not ink.get('rgb') or not ink.get('background'):return
    for node in root.findall('./{*}spPr'):
        if any(n.tag.endswith('Fill') and not n.tag.endswith('noFill') for n in node):return
    from pptx.text.text import Font
    import theme
    for p in axis.findall('./{*}txPr/{*}p'):
        pr=p.get_or_add_pPr().get_or_add_defRPr()
        if any(a.tag.endswith('Fill') for a in pr):continue
        for n in root.findall('./{*}txPr/{*}p/{*}pPr/{*}defRPr'):
            if any(a.tag.endswith('Fill') for a in n):return
        theme.color(Font(pr),ink)
def soften_grid(root,config):
    """On plain light grouped charts with labels, lower the prominence of unstyled value grids."""
    from pptx.util import Pt
    import theme
    ink=config.get('ink') or {}
    bg=ink.get('background')
    color=ink.get('rgb')
    if not color or not bg or theme.lum(bg)<.7 or theme.ratio(color,bg)<4.5:return
    if any(n.tag in (qn('c:style'),qn('c:spPr')) or str(n.tag).endswith('}AlternateContent') for n in root):return
    area=root.find('./{*}chart/{*}plotArea')
    if area is None or area.find(qn('c:spPr')) is not None:return
    is_line=bool(area.xpath('./c:lineChart/c:grouping[@val="standard"]')) and (
        area.find(qn('c:dTable')) is not None or bool(area.xpath('./c:lineChart/c:dLbls/c:showVal[@val="1" or @val="true"]')))
    if not is_line and not area.xpath('./c:barChart/c:grouping[@val="clustered"]'):return
    tag=qn('c:lineChart' if is_line else 'c:barChart')
    if any(n.tag.split('}')[-1].endswith('Chart') and n.tag!=tag for n in area if isinstance(n.tag,str)):return
    if len(area.findall(tag))!=1:return
    if not is_line and not area.xpath('./c:barChart/c:dLbls/c:showVal[@val="1" or @val="true"]') and area.find(qn('c:dTable')) is None:return
    grids=area.findall('./{*}valAx/{*}majorGridlines')
    if len(grids)!=1 or len(grids[0]) or grids[0].attrib:return
    rgb=theme.blend(color,bg,.82)
    sp=OxmlElement('c:spPr')
    stroke=OxmlElement('a:ln')
    stroke.set('w',str(Pt(.75)))
    paint=OxmlElement('a:solidFill')
    tint=OxmlElement('a:srgbClr')
    tint.set('val',rgb)
    paint.append(tint)
    stroke.append(paint)
    sp.append(stroke)
    grids[0].append(sp)
    return rgb

def line_units(root,ink,fresh):
    """Some PDF writers ignore default text color in a rich axis title. Preserve any explicit paint."""
    import theme
    from pptx.text.text import Font
    from pptx.dml.color import RGBColor
    bg=ink.get('background')
    if not bg or not ink.get('rgb') or theme.lum(bg)<.7 or theme.ratio(ink['rgb'],bg)<4.5:return 0
    area=root.find('./{*}chart/{*}plotArea')
    if area is None or any(node.find(qn('c:spPr')) is not None for node in (root,area)):return 0
    if root.find(qn('c:style')) is not None:return 0
    if any(n.tag.endswith('Fill') for node in root.findall(qn('c:txPr')) for n in node.iter() if isinstance(n.tag,str)):return 0
    changes=0
    for axis in area:
        if not isinstance(axis.tag,str) or ET.QName(axis).localname not in AXES:continue
        for unit in axis.findall(qn('c:title')):
            if unit not in fresh or unit.find(qn('c:spPr')) is not None:continue
            rich=unit.find('./{*}tx/{*}rich')
            if rich is None:continue
            if any(n.tag.endswith('Fill') or n.get('baseline','0')!='0' or ET.QName(n).localname in
               {'hlinkClick','hlinkMouseOver','fld','extLst','sym','br'} for n in rich.iter() if isinstance(n.tag,str)):continue
            # Only copy a default which this run of improve just established.
            properties=unit.find('./{*}txPr/{*}p/{*}pPr/{*}defRPr')
            if properties is None or properties.find(qn('a:solidFill')) is None:continue
            for run in rich.findall('./{*}p/{*}r'):
                if run.find(qn('a:t')) is None:continue
                Font(run.get_or_add_rPr()).color.rgb=RGBColor.from_string(ink['rgb'])
                changes+=1
    return changes

def neutral_paper(chart,config):
    """Unpainted native chart with explicitly dark lines or bars on a measured background."""
    import theme
    root=chart._element
    bg=config.get('ink',{}).get('background')
    area=root.find('./{*}chart/{*}plotArea')
    if not bg or theme.lum(bg)>=.79 or area is None or len(chart.plots)!=1:return False
    if root.find(qn('c:style')) is not None or any(c.find(qn('c:spPr')) is not None for c in (root,area)):return False
    if any(x.tag in (qn('c:dPt'),qn('c:dLbl'),qn('c:extLst'),qn('c:trendline'),qn('c:pivotSource'),
                     qn('c:errBars'),qn('c:manualLayout'),qn('c:legendEntry')) for x in root.iter()):return False
    if area.find(qn('c:barChart')) is None and area.find(qn('c:lineChart')) is None:return False
    for elem in root.iter():
        if not isinstance(elem.tag,str) or not elem.tag.endswith('Fill'):continue
        if elem.tag!=qn('a:solidFill') or len(elem)!=1 or elem[0].tag!=qn('a:srgbClr') or len(elem[0]):return False
        if not any(p.tag==qn('c:ser') for p in elem.iterancestors()):return False
        if theme.ratio(elem[0].get('val'),'FFFFFF')<3.2:return False
    return bool(chart.series) and all(s.find('./{*}spPr//{*}srgbClr') is not None for s in area.iter(qn('c:ser')))

def white_paper(root):
    node=OxmlElement('c:spPr')
    fill=OxmlElement('a:solidFill')
    color=OxmlElement('a:srgbClr')
    color.set('val','FFFFFF')
    fill.append(color)
    node.append(fill)
    root.insert_element_before(node,'c:txPr','c:externalData','c:printSettings','c:userShapes','c:extLst')

def improve(shape,opt):
    if not shape.has_chart or not opt.get('plot_text') or opt.get('locked'):return
    config=opt['plot_text']
    chart=shape.chart
    root=chart._element
    import dense_plot
    paper=config.get('measured_paper') and neutral_paper(chart,config)
    if paper:config=dict(config,ink=dict(rgb='233546',background='FFFFFF'))
    if not 10<=config.get('minimum',14)<=24:raise ValueError('chart_min must be 10 to 24 pt')
    spec=policy(chart,shape.width/12700,shape.height/12700,int(config.get('minimum',14)))
    if config.get('measured_paper'):spec['measured_frame']=True
    targets=spec['sizes']
    if config.get('dense','auto') not in ('auto','labels','table'):raise ValueError('dense_chart must be auto, table or labels')
    background=(config.get('ink') or {}).get('background')
    import theme
    light=not background or theme.lum(background)>=.32
    import column_labels,plot_values
    line=root.find('./{*}chart/{*}plotArea/{*}lineChart') is not None
    labelled=not line or (len(chart.plots)==1 and bool(root.xpath(
        './c:chart/c:plotArea/c:lineChart/c:dLbls/c:showVal[@val="1" or @val="true"]')))
    own=bool(opt.get('kind')=='chart' and opt.get('reading_style'))
    profile=plot_values.profile(chart) if labelled and config.get('dense','auto')!='labels' and (light or (own and config.get('tone_keys') and not opt.get('colors'))) else None
    table=dense_plot.eligible(chart,spec,profile,created=own) if profile else None
    columns=column_labels.suitable(chart,spec,table,profile) if not line and config.get('dense','auto')=='auto' else None
    if profile and not profile['plain']:
        spec['display_format']=profile['format']
        spec['source_format']=profile['source']
        spec['table_keeps_labels']=profile['table_safe']
    if columns or (profile and not profile['table_safe']):table=None
    old=digest(root,table,columns)
    if columns:
        targets['category']=targets['value']=columns
        spec['presentation']='inside columns'
    if table:
        separate=spec.get('line_key')=='bottom legend'
        ink=None
        if own:
            node=root.find('./{*}spPr/{*}solidFill/{*}srgbClr')
            if node is not None:
                bg=node.get('val')
                ink='233546' if theme.ratio(bg,'233546')>=5 else max(('000000','FFFFFF'),key=lambda c:theme.ratio(c,bg))
        dense_plot.install(chart,table,separate,ink)
        if separate:targets['legend']=table
        targets['category']=targets['value']=table
        spec['presentation']='native data table'
    n=0
    after={'dLblPos','showLegendKey','showVal','showCatName','showSerName','showPercent','showBubbleSize',
           'separator','showLeaderLines','leaderLines','extLst'}
    for obj in list(root.iter()):
        if not isinstance(obj.tag,str):continue
        tag=ET.QName(obj).localname
        if not obj.tag.startswith('{http://schemas.openxmlformats.org/drawingml/2006/chart}'):continue
        if tag in AXES:
            if any(e.get('val')=='none' for e in obj.findall(qn('c:tickLblPos'))):continue
            n+=update(obj,{'crossAx','extLst'},targets['tick' if tag=='valAx' else 'category'])
            axis_ink(root,obj,config.get('ink'))
        elif tag=='legend':
            n+=update(obj,{'extLst'},targets['legend'])
        elif tag in ('dLbl','dLbls') and obj.find(qn('c:delete')) is None:
            if tag=='dLbl' and obj.find(qn('c:txPr')) is None and obj.find(qn('c:tx')) is None:continue
            n+=update(obj,after,targets['value'])
        elif tag=='title':
            kind='unit' if ET.QName(obj.getparent()).localname in AXES else 'title'
            n+=update(obj,{'extLst'},targets[kind])
    # In certain masters a newly inserted data table inherits a light accent
    # even when the axis is dark. Only style text without an explicit fill.
    fresh_units=[]
    if profile and (not profile['plain'] or line or paper) and background and light:
        ink=config.get('ink') or {}
        if ink.get('rgb') and theme.ratio(ink['rgb'],background)>=4.5:
            area=root.find('./{*}chart/{*}plotArea')
            plain_canvas=area is not None and area.find(qn('c:spPr')) is None
            for key in ('dTable','legend','dLbls','title'):
                if not plain_canvas or (columns and key=='dLbls'):continue
                for node in root.iter(qn('c:'+key)):
                    if node.find(qn('c:spPr')) is not None:continue
                    if key=='dLbls' and not (node.xpath('./c:dLblPos[@val="outEnd"]') or
                        (line and node.xpath('./c:dLblPos[@val="t" or @val="b"]'))):continue
                    if key=='title' and ET.QName(node.getparent()).localname not in AXES:continue
                    if any(n.tag.endswith('Fill') for n in node.iter() if isinstance(n.tag,str)):continue
                    axis_ink(root,node,ink)
                    if key=='title' and (line or paper):fresh_units.append(node)
    if columns:column_labels.install(chart)
    if digest(root,table,columns)!=old:raise ValueError('chart internals changed during formatting')
    if columns and config.get('measured_paper'):
        column_labels.legend_clearance(chart)
        spec['legend_clearance']='top, outside plot'
    if fresh_units:
        painted=line_units(root,config.get('ink') or {},fresh_units)
        if painted:spec['axis_title_runs']=painted
    grid=soften_grid(root,config) if not line or (profile and labelled) else None
    if grid:spec['default_grid_color']=grid
    if line and config.get('dual') and (not own or not opt.get('colors')):
        import journal
        secondary=journal.line_style(chart,config,spec,opt.get('kind')=='chart' and opt.get('reading_style'))
        if secondary:spec['line_key_style']=secondary
    if paper:
        white_paper(root)
        spec['local_paper']='white behind unchanged native series'
    return dict(spec,edits=n,structural_digest=old)
