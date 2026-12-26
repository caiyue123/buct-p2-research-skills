"""Native, editable chart annotations. Geometry is a first pass, never a substitute for a render."""
from math import isfinite
from pptx.enum.chart import XL_DATA_LABEL_POSITION as Position, XL_MARKER_STYLE
from pptx.dml.color import RGBColor
from pptx.util import Pt
from deck import ensure

POSITIONS={'above':Position.ABOVE,'below':Position.BELOW,'left':Position.LEFT,'right':Position.RIGHT}
def font(labels,focus=False):
    labels.font.bold=True
    labels.font.size=Pt(14)
    labels.font.color.rgb=RGBColor.from_string('984116' if focus else '163949')

def style(chart,item):
    rows=[row for _,row in item['series']]
    values=[v for row in rows for v in row if v is not None]
    ensure(values and all(isfinite(x) for x in values),'chart requires finite observations')
    axis=chart.value_axis
    ticks=item.get('y_scale')
    if ticks and all(float(x).is_integer() for x in ticks):
        axis.tick_labels.number_format='0'
    if item.get('axis_format'):axis.tick_labels.number_format=item['axis_format']
    if 'grid' in item:axis.has_major_gridlines=bool(item['grid'])
    if item['chart'] in ('bar','column'):
        if ticks:
            lo,hi,step=ticks
            ensure(lo<=min(0,min(values)) and hi>=max(0,max(values)) and 0<step<=hi-lo,
                   "bar scale must include zero and all values")
            axis.minimum_scale,axis.maximum_scale,axis.major_unit=lo,hi,step
        if item.get('labels') and item.get('journal'):
            labels=chart.plots[0].data_labels
            # Short, light or negative bars are poor backgrounds for white text.
            labels.position=Position.OUTSIDE_END
            font(labels)
        return
    if item["chart"]!='line':return
    special=item.get("focus_point")
    if special is not None:
        if type(special)==int:special=[0,special]
        ensure(len(special)==2 and all(type(x)==int and x>=0 for x in special)
               and special[0]<len(rows) and special[1]<len(rows[special[0]])
               and rows[special[0]][special[1]] is not None,"focus_point should identify an actual value")
        marker=chart.series[special[0]].points[special[1]].marker
        marker.style=XL_MARKER_STYLE.DIAMOND if special[0]%4!=2 else XL_MARKER_STYLE.CIRCLE
        marker.size=11
        marker.format.fill.solid()
        marker.format.fill.fore_color.rgb=RGBColor.from_string("9C451C")
        marker.format.line.color.rgb=RGBColor.from_string("9C451C")
    baseline=item.get("reference_point")
    if baseline is not None:
        if type(baseline)==int:baseline=[0,baseline]
        ensure(len(baseline)==2 and all(type(x)==int and x>=0 for x in baseline) and baseline!=special
               and baseline[0]<len(rows) and baseline[1]<len(rows[baseline[0]])
               and rows[baseline[0]][baseline[1]] is not None,"reference_point must identify a different observation")
        marker=chart.series[baseline[0]].points[baseline[1]].marker
        marker.style=XL_MARKER_STYLE.SQUARE
        marker.size=10
        marker.format.fill.solid()
        marker.format.fill.fore_color.rgb=RGBColor.from_string("FFFFFF")
        marker.format.line.color.rgb=RGBColor.from_string("0C5556")
        marker.format.line.width=Pt(2)
    if not item.get('labels'):return
    # A custom point label can disable the series' showVal. Reassert it *after*
    # all point styles. Keep the sibling labels even when only one is highlighted.
    custom=item.get('label_positions')
    labels=chart.plots[0].data_labels
    font(labels)
    labels.position=Position.ABOVE
    if custom and len(rows)==1 and isinstance(custom[0],str):custom=[custom]
    if custom is not None:
        ensure(len(custom)==len(rows) and all(isinstance(a,list) and len(a)==len(b) for a,b in zip(custom,rows)),
               'supply a position per category, one row per series')
    low,high=ticks[:2] if ticks else (min(values),max(values))
    # Avoid the right-hand default through a plateau. At a steep end of a
    # series favour the free side. Place the lower of two series below.
    span=max(1e-12,high-low)
    for j,(series,row) in enumerate(zip(chart.series,rows)):
        for i,v in enumerate(row):
            if v is None:continue
            side='above'
            if len(rows)>1:
                peers=[a[i] for a in rows if a[i] is not None]
                if v<max(peers):side='below'
            elif i and i<len(row)-1 and all(x is not None and x>v for x in (row[i-1],row[i+1])):
                side='below'
            if i==0 and len(row)>1 and row[1] is not None and abs(v-row[1])>.21*span:side='right'
            if i==len(row)-1 and i and row[i-1] is not None and abs(v-row[i-1])>.21*span:side='left'
            if 0<i<len(row)-1 and None not in (row[i-1],row[i+1]) and len(rows)==1:
                a,b=(v-row[i-1])/span,(row[i+1]-v)/span
                if a*b>0 and min(abs(a),abs(b))>.09:side='right' if abs(a)>abs(b) else 'left'
            if custom:side=custom[j][i]
            ensure(side in POSITIONS,'use above, below, left or right and inspect the PDF')
            pt=series.points[i].data_label
            pt.position=POSITIONS[side]
            font(pt,special==[j,i])
        s=series.data_labels
        s.show_value=True
        s.position=Position.ABOVE
        if item.get('number_format'):s.number_format=item['number_format']
