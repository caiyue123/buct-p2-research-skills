"""Create a small fictional test in a *new* directory. Does not sign off or modify real cases."""
import argparse,subprocess,sys
from pathlib import Path
from pptx import Presentation
from deck import save,load

def create(folder):
    folder.mkdir(parents=True)
    src=folder/'input'
    src.mkdir()
    job=folder/'job'
    paper='In a fictional exercise, two timers recorded loading times in seconds.\nTimer A recorded 8 s. Timer B recorded 13 s.\nEach timer was read once. No replicate measurements were available.'
    (src/'study.txt').write_text(paper,encoding='utf-8')
    p=Presentation()
    p.slides.add_slide(p.slide_layouts[0]).shapes.title.text='Disposable template example'
    p.save(src/'target.pptx')
    save(src/'case.json',dict(case_id='fictional-timers',task='Template demonstration. Discard the example slide.',
        slide_count=1,duration_seconds=16,audience='methods seminar',
        output_contract=['case_id','status','editable_source','export_artifact','content_map',
                         'compliance_checks','uncertainty','exceptions']))
    subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('start.py')),'init',str(src),str(job)],check=True)
    obj=load(job/'brief.json')
    obj['pages'][0].update(title='Two loading times from one trial',
        body=['One reading per timer limits the comparison.'],footer='Fictional exercise | study.txt',
        visual=dict(kind='table',rows=[['Timer','Loading time (s)'],['A','8'],['B','13']]),
        notes='We measured the loading times with two timers. Timer A recorded eight seconds and timer B recorded thirteen seconds. With one reading each, we cannot estimate the usual variation.',
        refs=[[1,line] for line in paper.splitlines()])
    save(job/'brief.json',obj)
    print('Fictional example only. Inspect',job/'brief.json','then run start.py make on',job)

def plot(folder,curves=False):
    """Create a fictional transfer exercise with tightly spaced editable values."""
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE,XL_LEGEND_POSITION,XL_DATA_LABEL_POSITION
    from pptx.util import Inches,Pt
    from pptx.dml.color import RGBColor
    folder.mkdir(parents=True)
    src=folder/'input'
    src.mkdir()
    job=folder/'job'
    n=12 if curves else 18
    cats=[f'P{k+1:02}' for k in range(n)]
    readings=[('East',[106+(k*7)%19 for k in range(n)]),('West',[135+(k*5)%23 for k in range(n)])]
    if curves:
        values=[106,110,109,116,120,123,126,125,131,137,133,139]
        readings=[('A',values),('B',[v+d for v,d in zip(values,[1,2,-1,1,-2,1,1,-1,0,2,-1,2])])]
    lines=['Two sensors, one reading per position in ms. Simulated exercise only.','Position '+' '.join(cats)]
    lines+=[name+' '+' '.join(map(str,values)) for name,values in readings]
    (src/'study.txt').write_text('\n'.join(lines),encoding='utf8')
    template=Presentation()
    template.slide_width=Inches(13.33333)
    template.slides.add_slide(template.slide_layouts[0]).shapes.title.text='Sample to remove'
    template.save(src/'target.pptx')
    original=Presentation()
    pg=original.slides.add_slide(original.slide_layouts[5])
    pg.shapes.title.text='Sensor readings by position'
    data=CategoryChartData()
    data.categories=cats
    for name,values in readings:data.add_series(name,values)
    kind=XL_CHART_TYPE.LINE_MARKERS if curves else XL_CHART_TYPE.COLUMN_CLUSTERED
    chart=pg.shapes.add_chart(kind,*map(Inches,[.48,1.7,9,4.8]),data).chart
    chart.font.size=Pt(8)
    chart.has_legend=True
    chart.legend.position=XL_LEGEND_POSITION.BOTTOM
    chart.legend.font.size=Pt(8)
    chart.value_axis.has_title=True
    chart.value_axis.axis_title.text_frame.text='Time (ms)'
    for axis in (chart.value_axis,chart.category_axis):axis.tick_labels.font.size=Pt(8)
    chart.value_axis.minimum_scale=95 if curves else 0
    chart.value_axis.maximum_scale=150 if curves else 180
    for i,(line,c) in enumerate(zip(chart.series,['147568','34648F'])):
        if curves:
            from pptx.enum.chart import XL_MARKER_STYLE
            color=RGBColor.from_string(['145D90','B04517'][i])
            line.format.line.color.rgb=color
            line.format.line.width=Pt(2.25)
            line.smooth=False
            line.marker.style=[XL_MARKER_STYLE.CIRCLE,XL_MARKER_STYLE.DIAMOND][i]
            line.marker.size=7
            line.marker.format.fill.solid()
            line.marker.format.fill.fore_color.rgb=color
            line.marker.format.line.color.rgb=color
        else:
            line.format.fill.solid()
            line.format.fill.fore_color.rgb=RGBColor.from_string(c)
    plot=chart.plots[0]
    plot.has_data_labels=True
    plot.data_labels.show_value=True
    plot.data_labels.position=XL_DATA_LABEL_POSITION.ABOVE if curves else XL_DATA_LABEL_POSITION.OUTSIDE_END
    plot.data_labels.font.size=Pt(8)
    foot=pg.shapes.add_textbox(*map(Inches,[.48,6.8,9,.35]))
    foot.text='Simulated exercise | study.txt'
    foot.text_frame.paragraphs[0].font.size=Pt(12)
    pg.notes_slide.notes_text_frame.text='Both sensors use the same positions. Readings are in milliseconds. These simulated readings are for a layout check only. No repeated trials were collected.'
    original.save(src/'source.pptx')
    save(src/'case.json',dict(case_id='fictional-curves' if curves else 'fictional-sensors',slide_count=1,duration_seconds=18,
        task='Move all objects into the template. Permit reformatting with a native chart data table. Remove the sample.',
        audience='methods seminar',output_contract=['case_id','status','editable_source','export_artifact',
            'content_map','compliance_checks','uncertainty','exceptions']))
    subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('start.py')),'init',str(src),str(job)],check=True)
    spec=load(job/'brief.json')
    spec['pages'][0].update(claim='Each sensor was read once at each position.',seconds=18,
        refs=[[1,t]for t in lines],role='content')
    if curves:
        spec['pages'][0]['facts']=[dict(source=i,label=cat,row=name,metric=name,number=k,value=str(v),unit='ms')
            for i,(name,values) in enumerate(readings,3)
            for k,(cat,v) in enumerate(zip(cats,values,strict=True),1)]
    save(job/'brief.json',spec)
    print('Simulated inputs only. Inspect',job/'brief.json','then run start.py make on',job)

def table_source(folder):
    """Exercise the opt-in conversion without distributing paper extracts or prepared slides."""
    folder.mkdir(parents=True)
    src=folder/'input'
    src.mkdir()
    job=folder/'job'
    header='A simulated exercise reports delay in ms, energy in J and success as a percentage.'
    data=[header,
          'Table 1. First comparison','Mode Original A','Delay 10.0 9.0','Energy 5.00 4.80',
          'Success 87.5% 87.5%','Note: 24 observations.',
          'Table 2. Second comparison','Mode Original B','Delay 10.0 8.0','Energy 5.00 4.90',
          'Success 87.5% 100.0%','Note: 24 observations.']
    (src/'study.txt').write_text('\n'.join(data),encoding='utf8')
    p=Presentation()
    p.slides.add_slide(p.slide_layouts[0]).shapes.title.text='Sample to remove'
    p.save(src/'target.pptx')
    save(src/'case.json',dict(case_id='fictional-table',task='Create an editable table. Discard the sample.',
        slide_count=1,duration_seconds=20,audience='methods seminar',
        output_contract=['case_id','status','editable_source','export_artifact','content_map',
                         'compliance_checks','uncertainty','exceptions']))
    subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('start.py')),'init',str(src),str(job)],check=True)
    plan=load(job/'brief.json')
    plan['pages'][0].update(title='Delay and energy use',role='content',
        claim='The lowest delay and the lowest energy use occur in different modes.',
        body=['B has the shortest delay. A uses the least energy.'],
        visual=dict(kind='source_table',heading='Mode',unit_ref=1,focus={'Delay':'min','Energy':'min'},
            measures=[['Delay','Delay','ms'],['Energy','Energy','J'],['Success','Success','%']],
            blocks=[dict(page=1,caption=f'Table {i}.',stub='Mode',columns=['Original',mode])
                    for i,mode in enumerate(('A','B'),1)]),
        notes='The original mode appears in both tables. Read down the second column to find the shortest delay, then compare energy use. These figures are simulated.',
        refs=[[1,header]],footer='Simulated exercise  /  Table 1 and Table 2')
    save(job/'brief.json',plan)
    print('Simulated source rows. Check',job/'brief.json','and study.txt before using start.py make.')

def paired(folder):
    """Build from a complete synthetic header. No reusable numeric answers for actual cases."""
    folder.mkdir(parents=True)
    src=folder/'input';src.mkdir();job=folder/'job'
    head='Times are in ms. Synthetic example, one observation per phase and method.'
    data=[head,'Table 1. Simulated phase timings','Mode Ref A B C',
          'Read 11.60 6.90 5.10 5.10','Write 14.30 9.10 8.70 9.50']
    (src/'study.txt').write_text('\n'.join(data),encoding='utf8')
    p=Presentation()
    p.slides.add_slide(p.slide_layouts[0]).shapes.title.text='Example slide to remove'
    p.save(src/'target.pptx')
    save(src/'case.json',dict(case_id='practice-pair',task='Compare the phases in two editable charts. Discard the sample.',
        slide_count=1,duration_seconds=20,audience='methods seminar',
        output_contract=['case_id','status','editable_source','export_artifact','content_map',
                         'compliance_checks','uncertainty','exceptions']))
    subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('start.py')),'init',str(src),str(job)],check=True)
    plan=load(job/'brief.json')
    plan['pages'][0].update(title='Modes B and C tie for the shortest read time',role='content',
        claim='B and C share the shortest read time. B has the shortest write time.',
        body=['Only B also records the shortest write time.'],
        visual=dict(kind='source_pair',heading='Mode',unit_ref=1,focus={'Read':'min','Write':'min'},
            measures=[['Read','Read','ms'],['Write','Write','ms']],
            captions={'Read':'Read time','Write':'Write time'},
            blocks=[dict(page=1,caption='Table 1.',stub='Mode',columns=['Ref','A','B','C'])]),
        notes='Read time is lowest for both B and C. The right chart shows write time on the same scale. This simulated example has a single observation in each cell.',
        refs=[[1,head]],footer='Simulated exercise  /  Table 1')
    save(job/'brief.json',plan)
    print('Simulated source rows. Compare the two charts with study.txt.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    group=p.add_mutually_exclusive_group()
    group.add_argument('--chart',action='store_true',help='use the two-sensor column chart example')
    group.add_argument('--lines',action='store_true',help='use the two close sensor curves')
    group.add_argument('--source-table',action='store_true',help='read two fictional source tables into one native table')
    group.add_argument('--source-pair',action='store_true',help='build a pair of charts from fictional rows')
    args=p.parse_args()
    if args.source_pair:paired(args.folder.resolve())
    elif args.source_table:table_source(args.folder.resolve())
    elif args.chart or args.lines:plot(args.folder.resolve(),args.lines)
    else:create(args.folder.resolve())
