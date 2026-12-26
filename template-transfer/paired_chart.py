"""Two editable column plots with one source order, physical unit and zero-based scale."""
from copy import deepcopy
from decimal import Decimal,ROUND_CEILING
import math,re
import arrange,theme
from deck import ensure

def expand(page,paper,doc):
    import source_table
    v=page['visual']
    captions=v.pop('captions',None)
    require=v.get('measures',[])
    ensure(len(require)==2 and all(isinstance(s,list) and len(s)==3 for s in require),'source_pair needs exactly two measures')
    units=[s[2] for s in require]
    ensure(units[0] and units[0]==units[1] and units[0] not in ('%','％','‰'),'use identical physical units without conversions or percent scaling')
    ensure(not v.get('weights') and type(captions)==dict and set(captions)=={s[1] for s in require},
           'supply a short caption per measure, without table widths')
    v['kind']='source_table'
    source_table.expand(page,paper,doc)
    rows=page['visual']['rows']
    labels=[row[0] for row in rows[1:]]
    ensure(2<=len(labels)<=8,'source_pair supports 2 to 8 groups')
    matrix=[str(val) for row in rows[1:] for val in row[1:]]
    formats={len(v.partition('.')[2]) for v in matrix}
    ensure(len(formats)==1 and all(re.fullmatch(r'(?:0|[1-9]\d{0,3})(?:\.\d{1,4})?',v) for v in matrix),
           'use source_table for mixed precision, signed, exponential or annotated values')
    data=[Decimal(v) for v in matrix]
    top=max(data)
    ensure(top>0,'no nonzero range for paired columns')
    target=top*Decimal('1.16')
    step=Decimal(10)**(target/5).adjusted()
    step=next(step*k for k in (1,2,Decimal('2.5'),5,10) if step*k>=target/6)
    bound=step*(target/step).to_integral_value(rounding=ROUND_CEILING)
    axis=dict(minimum=0,maximum=float(bound),step=float(step))
    digits=formats.pop()
    fmt='0'+('.'+'0'*digits if digits else '')
    plots=[]
    tags=[]
    for j,(_,key,u) in enumerate(require,1):
        title=source_table.text(captions[key])
        ensure(key in title,'include the exact measure '+key+' in its caption')
        tags.append(title)
        points=[float(row[j]) for row in rows[1:]]
        ensure(all(f'{v:.{digits}f}'==row[j] for v,row in zip(points,rows[1:],strict=True)),'loss of source precision')
        marker=[r-2 for r,c in page['table_basis']['marked_cells'] if c==j+1]
        plots.append(dict(kind='chart',chart='column',labels=True,unit=f'{key} ({u})',series=[[key,points]],
                         categories=labels,number_format=fmt,pair_axis=axis,pair_focus=marker))
    source_table.unique(tags,'panel caption')
    page['table_basis'].update(display='paired columns',axis=axis,labels=labels,captions=tags)
    for r in page['table_basis']['cells']:
        r.update(panel=r['target'][1]-1,category=r['target'][0]-1)
    page['table_basis']['review'][0]='Verify both captions, category order, shared scale, paired rows and any aliases against the original page.'
    page['visual']=dict(plots[0],_mate=plots[1],_captions=tags)

def twin(layout):
    slots=[s for s in layout['slots'] if s.get('box') and arrange.role(s) in ('OBJECT','CHART') and min(s['box'][2:])>1.2]
    if len(slots)!=2:return
    left,right=sorted(slots,key=lambda s:s['box'][0])
    x,y,w,h=left['box'];a,b,u,v=right['box']
    if x+w<=a+.03 and min(w,u)>=.86*max(w,u) and abs(b-y)<.23 and abs(h-v)<.28:
        return [left,right]

def prefer(model,opts):
    """Prefer horizontal chart or object placeholders, keeping explicit layout choices."""
    if 'layout' in opts:return
    proposals=[(s,l) for s,l,*other in arrange.regions(opts,model,dict(text=opts['title'])) if twin(l)]
    if proposals:
        l=max(proposals,key=lambda v:v[0])[1]
        return dict(opts,master=l['master'],layout=l['index'])

def place(items,opts,proposal,model):
    chart=next(o for o in items if '_mate' in o)
    mate=chart.pop('_mate');labels=chart.pop('_captions')
    ensure(chart.get('box') and chart.get('plot_text') and not opts.get('preserve_chart_style'),
           'paired charts require an editable full-width content area')
    layout=next(l for l in model['layouts'] if l['index']==proposal['layout'] and l['master']==proposal['master'])
    bank=twin(layout)
    prof=layout['profile']
    if not opts.get('use_band',True):prof=dict(prof,band=None)
    x,y,w,h=chart['box']
    gap=min(.43,w*.038)
    cw=(w-gap)/2
    minimum=max(opts.get('min_pt',15),16)
    captions=['a   '+labels[0],'b   '+labels[1]]
    lead=next((t for t in items if t.get('style_role')=='lead'),None)
    top=min(22,items[0]['pt']-4,lead['pt'] if lead else 22)
    if lead and opts.get('inline_emphasis',True) and opts.get('theme_emphasis',True) and not lead.get('emphasis'):
        pairs=[chart,mate]
        exact={c['display'] for c in opts['table_basis']['cells'] if c['category']-1 in pairs[c['panel']-1]['pair_focus']}
        indices=[dict(start=m.start(),end=m.end()) for m in re.finditer(r'(?<![\d.,+\-−])\d+(?:\.\d+)?(?![\d.%％])',lead['text']) if m[0] in exact]
        if indices:lead.update(ink=theme.choice(prof,lead['box']),bold=False,emphasis=indices,
                               emphasis_ink=theme.choice(prof,lead['box'],True))
    pts=[n for n in range(top,minimum-1,-1) if all(arrange.wraps(s,cw,n)==1 for s in captions)]
    ensure(pts,'shorten the two panel captions')
    pt=pts[0];label_h=(1.4*pt+4)/72
    air=.055;ch=h-label_h-air
    ensure(cw>=3.75 and ch>=2.17,'reserve a wider/taller chart frame, shorten the body or use source_table')
    from plot_type import em
    max_name=max(em(c) for c in chart['categories'])
    pitch=(cw*72-55)/len(chart['categories'])
    ensure(pitch>=max(2.74,max_name+.18)*max(14,opts.get('chart_min',14)),
        'source_pair: provide unambiguous short group names or use source_table')
    pair=[chart,dict(deepcopy(chart),**mate)]
    created=[]
    for j,obj in enumerate(pair):
        left=x+j*(cw+gap)
        rect=arrange.rounded([left,y,cw,label_h])
        obj.update(box=arrange.rounded([left,y+label_h+air,cw,ch]),name=labels[j])
        if j:obj.pop('slot',None)
        if bank:obj['slot']=bank[j]['slot']
        label=dict(kind='text',text=captions[j],style_role='body',bold=True,pt=pt,box=rect,align='LEFT',
                   ink=theme.choice(prof,rect,opts.get('theme_emphasis',True)))
        created.extend([label,obj])
    i=items.index(chart);items[i:i+1]=created
    proposal['layout_basis'].update(composition='paired native columns',axis=chart['pair_axis'],
            bindings=sum('slot' in v for v in items),source_order=list(range(len(items))))
    slots=[v['slot'] for v in items if 'slot' in v]
    ensure(len(slots)==len(set(slots)),'select a layout with two free content slots or a title-only layout')

def style(chart,item,palette):
    """Applied only to fresh single-series charts. Preserve workbook cells and number formats."""
    from pptx.dml.color import RGBColor
    from pptx.util import Pt
    info=item['pair_axis']
    ax=chart.value_axis
    ax.minimum_scale=info['minimum'];ax.maximum_scale=info['maximum'];ax.major_unit=info['step']
    k=max(0,-Decimal(str(info['step'])).normalize().as_tuple().exponent)
    ax.tick_labels.number_format='0'+('.'+'0'*k if k else '')
    accent=palette['colors'][0]
    bg=palette['base'];ink=palette['ink']
    bold=theme.blend(accent,ink,.28)
    for _ in range(15):
        if theme.ratio(bold,bg)>=5.1:break
        bold=theme.blend(bold,ink,.15)
    other=theme.blend(bg,theme.blend(ink,accent,.26),.56 if theme.lum(bg)>.45 else .47)
    while theme.ratio(other,bg)<3.2:other=theme.blend(other,ink,.07)
    chart.plots[0].gap_width=63
    series=chart.series[0]
    series.format.fill.solid()
    series.format.fill.fore_color.rgb=RGBColor.from_string(other if item['pair_focus'] else accent)
    for j in item['pair_focus']:
        point=series.points[j]
        point.format.fill.solid()
        point.format.fill.fore_color.rgb=RGBColor.from_string(bold)
        point.format.line.color.rgb=RGBColor.from_string(ink)
        point.format.line.width=Pt(1.15)

def check(items,slide):
    """Ensure the saved OOXML still has both prescribed axis limits, keys and exact displays."""
    orders=[i for i,t in enumerate(items) if t.get('pair_axis')]
    if not orders:return
    ensure(len(orders)==2,'missing paired chart')
    boxes=[]
    pairs=[shape for shape in slide.shapes if shape.has_chart]
    ensure(len(pairs)==2,'use one pair per slide')
    for i,obj in zip(orders,pairs,strict=True):
        item=items[i];ref=item['pair_axis']
        ch=obj.chart;ax=ch.value_axis
        boxes.append((obj.top,obj.width,obj.height))
        ensure(all(math.isclose(v,ref[k]) for v,k in [(ax.minimum_scale,'minimum'),(ax.maximum_scale,'maximum'),(ax.major_unit,'step')]),'axis bounds changed')
        ensure([v.label for v in ch.plots[0].categories]==item['categories'] and
               list(ch.series[0].values)==item['series'][0][1] and ch.series[0].name==item['series'][0][0],'paired labels or values changed')
        ensure(ch.plots[0].data_labels.number_format==item['number_format'],'paired number format changed')
    a,b=(items[i] for i in orders)
    ensure(a['pair_axis']==b['pair_axis'] and a['categories']==b['categories'] and boxes[0]==boxes[1],
           'use equal panel widths, positions, categories and scale')



def rendered(items,spans,lines=None):
    """Read the two value axes, category centres and individual values back from the real PDF."""
    from plot_values import number
    def compact(s):return ''.join(str(s).split())
    pair=[q for q in items if q.get('pair_axis')]
    if len(pair)!=2:return
    out=dict(panels=[],issues=[],review=[])
    for item in pair:
        x,y,w,h=[a*72 for a in item['box']]
        a=item['pair_axis']
        metric,values=item['series'][0]
        tokens=[(compact(t),l+u/2,b+v/2,l+u) for t,(l,b,u,v),_,_,_ in spans
                if x-1<=l+u/2<=x+w+1 and y-2<=b+v/2<=y+h+2]
        # A PDF exporter can merge adjacent numeric labels into one text span.
        # Use independent individual words for values, without splitting a string on guessed coordinates.
        locations=[(compact(t),(l+r)/2,(b+d)/2,r) for line in (lines or []) for t,l,b,r,d in line
                   if x-1<=(l+r)/2<=x+w+1 and y-2<=(b+d)/2<=y+h+2]
        # The value axis is a left-aligned sequence of right-justified ticks, including zero.
        ticks=[format(Decimal(str(a['step']))*j,'f') for j in range(1+round(a['maximum']/a['step']))]
        expected=[t.rstrip('0').rstrip('.') if '.' in t else t for t in ticks]
        coords=[]
        log=dict(metric=metric,expected_ticks=expected,points=[])
        out['panels'].append(log)
        for value in expected:
            options=[(right,cy) for text,cx,cy,right in tokens if text==value and cx<x+.32*w]
            if not options:break
            coords.append(min(options))
        if len(coords)!=len(ticks) or max(t for t,u in coords)-min(t for t,u in coords)>3.2:
            out['review'].append([metric,'confirm y-axis labels on export']);continue
        yy=[u for t,u in coords]
        log['tick_centres_pt']=yy
        if yy[-1]>=yy[0] or max(abs(v-yy[0]-(yy[-1]-yy[0])*j/(len(yy)-1)) for j,v in enumerate(yy))>2.4:
            out['issues'].append([metric,'tick spacing'])
        xx=[]
        for name in item['categories']:
            xs=[cx for text,cx,cy,_ in tokens if text==compact(name) and cy>yy[0]+1]
            if len(xs)!=1:break
            xx.append(xs[0])
        if len(xx)!=len(values):
            out['review'].append([metric,'confirm wrapped or missing category names']);continue
        if any(u<=t for t,u in zip(xx,xx[1:])):
            out['issues'].append([metric,'category order']);continue
        for j,(name,val,cx) in enumerate(zip(item['categories'],values,xx)):
            text=number(val,item['number_format'])
            opts=[(abs(cx-u),u,v) for t,u,v,_ in tokens if t==text and v<yy[0] and u>max(t for t,b in coords)+3]
            if not opts and locations:
                opts=[(abs(cx-u),u,v) for t,u,v,_ in locations if t==text and v<yy[0] and u>max(t for t,b in coords)+3]
                if opts:log['individual_words']=True
            if not opts:
                out['review'].append([metric,name,'inspect printed value',text]);continue
            dx,u,v=min(opts)
            log['points'].append(dict(group=name,printed=text,category_x_pt=cx,value_x_pt=u,dx_pt=round(dx,2)))
            if dx>max(4.,(xx[-1]-xx[0])/(len(xx)-1)*.12):
                out['issues'].append([metric,name,'value not above category',text,round(dx,1)])
    if all(t.get('tick_centres_pt') for t in out['panels']):
        y0,y1=[o['tick_centres_pt'] for o in out['panels']]
        if len(y0)!=len(y1):out['issues'].append(['different tick counts'])
        else:
            out['max_tick_vertical_difference_pt']=max(abs(a-b) for a,b in zip(y0,y1))
            if out['max_tick_vertical_difference_pt']>2.5:out['issues'].append(['paired plots vertically misaligned'])
    return out

