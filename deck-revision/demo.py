"""Optional offline example. All observations below are fictional. Never reads a real work order."""
import argparse
from pathlib import Path
from pptx import Presentation
from deck import save,load,inventory
from flow import begin,draft

def demo(folder):
    folder.mkdir(parents=True,exist_ok=False)
    inputs=folder/"input"
    assets=inputs/"artifacts"
    assets.mkdir(parents=True)
    office=Presentation()
    layout=office.slide_layouts[3]
    office.save(str(assets/"target-template.pptx"))
    save(inputs/"case.json",dict(case_id="local-example",
        output_contract=["case_id","status","editable_source","export_artifact","content_map","compliance_checks","exceptions"]))
    save(assets/"slide-workorder.json",dict(mode="create",audience="实验室同学",slide_count=1,seconds=20,
         instructions="演示同一测试集上两种方法的准确率，保留不确定性。",required_layout=layout.name))
    (inputs/"data.txt").write_text("教学用虚构样例，单次测试。\n甲 82.5%\n乙 79.0%\n",encoding="utf8")
    job=folder/"job"
    begin(inputs,job,["data.txt"])
    plan=load(job/"plan.json")
    context=dict(metric="准确率",unit="%",condition="同一测试集")
    plan["values"]={key:dict(context,value=x,group=g,source=dict(page=1,quote=f"{g} {x}%"))
                    for key,g,x in [("A","甲","82.5"),("B","乙","79.0")]}
    plan["values"]["gap"]=dict(context,subtract=["A","B"])
    plan["pages"][0].update(claim="甲比乙高 {{gap}} 个百分点",
        sources=[dict(page=1,quote="教学用虚构样例，单次测试。")],
        story=dict(title="一次测试中，甲的准确率更高",panels=[
            dict(kind="table",rows=[["方法","准确率"],["甲","{{A}}%"],["乙","{{B}}%"]],focus=[1,1]),
            dict(lead="相差 {{gap}} 个百分点",text=["两种方法使用同一测试集。","一次测试无法估计波动。"])],
            cite="虚构示例 · data.txt"),
        notes="请看表格第二列。甲为{{A.zh_rate}}，乙为{{B.zh_rate}}，甲比乙高{{gap.zh_pp}}。这里只测了一次，换一批数据还需要再验证。",
        reason="保留两项原始读数以便复算。",limitations=["演示数据，不能用于研究。"])
    save(job/"plan.json",plan)
    draft(job,folder/"run",folder/"output")
    result=load(folder/"output/result.json")
    if result['exceptions'] or result['status']!="partial":raise ValueError(result['exceptions'])
    page=result["content_map"][0]
    if page["differences"][0]["value"]!="3.5" or not page["percentage_gaps"][0]["same_magnitude"]:
        raise ValueError("Check measured and rendered percentages")
    if not any(s.get("table") for s in inventory(folder/"output/presentation.pptx")["pages"][0]["shapes"]):
        raise ValueError("missing editable table")
    print("Example only. Verify the table and notes in",folder/"output","and inspect",folder/"run/page-1.png")

def example_intervals(folder):
    """Build a class example. Amend one observation from an independent fictional erratum."""
    from shutil import copyfile
    from deck import ensure
    folder.mkdir(parents=True,exist_ok=False)
    raw="教学记录，数值虚构。响应时间的 ± 表示 95% 置信区间半宽。"
    data="甲 12.3 ± 1.2 ms，乙 15.7 ± 2.3 ms，丙 10.4 ± 0.9 ms"
    erratum="勘误后，乙 14.9 ± 1.8 ms。甲和丙的读数不变。"
    spec='case_id status editable_source export_artifact content_map compliance_checks exceptions'.split()
    first=folder/'first'
    change=folder/'revision'
    native=first/'output/presentation.pptx'
    for path,mode in [(first,'build'),(change,'edit')]:
        inputs=path/'input'
        assets=inputs/'artifacts'
        assets.mkdir(parents=True)
        save(inputs/'case.json',dict(case_id='teaching-'+mode,output_contract=spec))
        order=dict(mode=mode,count=1,seconds=22,audience='计量课同学',required_layout=[0,3])
        template=assets/'target-template.pptx'
        if mode=='build':
            Presentation().save(template)
        else:
            copyfile(first/'input/artifacts/target-template.pptx',template)
            copyfile(native,assets/'starting-deck.pptx')
            shape=next(x for x in inventory(native)['pages'][0]['shapes'] if 'chart' in x)
            targets=[dict(slide=1,id=shape['id'],point=[0,1])]
            order.update(allowed_targets=targets,required_targets=targets,notes_pages=[1],required_notes_pages=[1])
        save(assets/'slide-workorder.json',order)
        (inputs/'example.txt').write_text(raw+'\n'+data+('\n'+erratum if mode=='edit' else '')+'\n','utf8')
        job=path/'job'
        begin(inputs,job,['example.txt'])
        plan=load(job/'plan.json')
        page=plan['pages'][0]
        page.update(claim='乙组的响应时间点估计最高，区间也最宽。',limitations=['虚构数据，不得用于科研。'],
                    sources=[dict(page=1,quote=raw),dict(page=1,quote=data)])
        metric=dict(metric='响应时间',unit='ms',condition='同一设备',definition_source=dict(page=1,quote=raw))
        if mode=='build':
            source=dict(page=1,quote=data)
            seq=dict(groups=['甲','乙','丙'],source=source,error_kind='95% 置信区间',**metric)
            page.update(reason='显示全部三组的中心与区间。',notes='看中间的点。乙组为 {{obs1x2.pair}} 毫秒。再看上下两端，乙组的区间比另外两组更宽。要判断组间差异，需要相应的比较检验。',
                talk=dict(title='乙组的估计耗时最长，区间也最宽',kicker='虚构示例  /  同一设备',lead='先看中间的点',
                    text=['竖线表示 95% 置信区间。','区间是否重叠，不能直接判断组间差异是否显著。'],
                    cite='课堂练习 · 虚构测量',visual=dict(kind='chart',pairs=seq,labels_under=True,y_scale=[6,20,2])))
        else:
            plan['values']=dict(amended=dict(group='乙',value='14.9',source=dict(page=1,quote=erratum),
                uncertainty=dict(pm='1.8',kind='95% 置信区间'),**metric))
            page.update(reason='更正乙组的中心与误差，联动数据标签、内嵌表和讲稿。',notes='看中间的点。勘误后的乙组为 {{amended.pair}} 毫秒。中心下移，区间也变窄了，但它在三组中仍然最宽。要判断组间差异，需要相应的比较检验。',
                edits=[dict(id=shape['id'],point=[0,1],series_name=metric['metric'],
                       category=shape['chart']['categories'][1],old=15.7,old_pm=2.3,reading='amended')])
        save(job/'plan.json',plan)
        draft(job,path/'run',path/'output')
        record=load(path/'output/result.json')
        ensure(record['status']=='partial' and not record['exceptions'],str(record['exceptions']))
        interval=record['compliance_checks']['intervals'][0]
        v,e=(15.7,2.3) if mode=='build' else (14.9,1.8)
        ensure(interval['centres']==[12.3,v,10.4] and interval['magnitudes']==[1.2,e,.9]
               and f"{v}±{e}" in interval['linked_labels'][1],"check the changed category")
    print("Fictional exercise. Read both page-1.png previews and revision/run/differences.json. No automatic sign-off.")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path,help="new directory outside the delivery location")
    parser.add_argument("--interval",action="store_true",help="exercise a native chart and its correction")
    args=parser.parse_args()
    (example_intervals if args.interval else demo)(args.directory.resolve())
