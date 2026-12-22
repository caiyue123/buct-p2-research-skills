"""Optional offline tutorial. Uses only invented measurements. Never run on an evaluation job."""
from pathlib import Path
import argparse,os
from deck import ensure,load,save,sha
from intake import open_desk
from podium import Session,describe
from pptx import Presentation

PAPER="""织物遮光层对照试验
教学实验室，虚构示例，2026
在两种入射角下比较遮光层甲和乙。透过率是透射光强与入射光强之比。
\f每种组合测量一次。各试样使用相同光源和探测器，改变入射角。
角度为光线与法线的夹角。遮光用途下希望透过率更低。
\fTable 1. Light transmittance as a percentage
入射角（度） 0 60
A 22.0 27.0
B 23.0 20.0
未测量热负荷、寿命和不同批次的差异。"""
GOLD=[['试样','0','60'],['甲','22.0','27.0'],['乙','23.0','20.0']]
def contrast(folder):
    """Test two comparison directions in two locations using temporary native slides."""
    from deck import inventory
    from tempfile import TemporaryDirectory
    from compare_facts import check_comparison
    from table_voice import count_range
    from anchors import tokens
    original=folder/'presentation.pptx'
    fingerprint=sha(original)
    report=[]
    with TemporaryDirectory(dir=folder) as td:
        for angle,correct in [('0','高于'),('60','低于')]:
            for surface in ('body','speech'):
                for verb in ('高于','低于'):
                    deck=Presentation(original)
                    slide=deck.slides[2]
                    box=next(o for o in slide.shapes if o.has_text_frame and '低 7.0 个百分点' in o.text)
                    sent=f'{angle}° 时，乙的透过率{verb}甲。'
                    box.text=sent if surface=='body' else '两种入射角下的透过率。'
                    slide.notes_slide.notes_text_frame.text=(sent if surface=='speech' else '读数来自同一张表。')+'\n\n备答\n哪一列？'
                    output=Path(td)/'scratch.pptx'
                    deck.save(output)
                    current=inventory(output)['pages'][2]
                    hints=[]
                    def record(obj,test,status,**details):
                        if status!='match':hints.append(dict(object=obj,test=test,detail=details))
                    check_comparison(dict(claim='研究结果'),current,record)
                    wrong=verb!=correct
                    ensure(bool(hints)==wrong,'recheck comparison scope and direction')
                    report.append(dict(sentence=sent,where=surface,reversed=wrong,review=hints))
    ensure(sha(original)==fingerprint,'original changed')
    ensure(count_range('50%',101)==(50,51),'rounding check')
    ensure(tokens('１２．５ ｋＮ')=={'12.5kN'} and tokens('１２．５ ｋＮ')!=tokens('12.5 N'),'unit check')
    save(folder.parent/'contrast.json',dict(fictional=True,
        scope='Two conditions in one teaching table. Title fixed. Compare short sentences, not agents.',
        trials=report,original_unchanged=True,ambiguous_count=[50,51],full_width_unit_checked=True))

def demo(dest,engine,checks=False):
    dest=dest.resolve()
    dest.mkdir(parents=True,exist_ok=False)
    here=Path.cwd()
    try:
        os.chdir(dest)
        Path('experiment.txt').write_text(PAPER,'utf8')
        open_desk(Path('experiment.txt').resolve(),Path('desk'),mode='course',count=4,seconds=115)
        b=Session(byline='教学实验室 · 虚构数据')
        b.cover('织物遮光层对照试验','两种入射角下的透过率','教学实验室，虚构示例，2026',
                '这次实验比较两种窗用织物的遮光效果。阳光照到窗上的角度会随时间改变，所以两种织物都分别测了垂直入射和斜入射。',
                '1.1-3','实验目的',18)
        b.page('研究目的与方法',
               '实验只改变织物和入射角，光源和探测器都保持不变。透过率是透射光强与入射光强的比值。它越低，织物挡住的光就越多。',
               '1.3 2.1-2 3.1-2','方法与表 1',
               [('研究目的','比较两种织物在不同入射角下的遮光效果。'),('测量条件','光线与织物法线的夹角为 0° 或 60°，每种组合各测一次。')],26,role='method',
               study={'目的':'织物透过率','方法':'织物透过率'},
               why='直射和斜射都要测，两种织物才能在相同条件下比较。')
        r=b.data([('3.3','A','甲'),('3.4','B','乙')],[(1,'0',''),(2,'60','')])
        grid=b.display(r,first='试样',pt=21)
        cmp=describe(grid,rows=(2,1),metric='透过率',unit='%',better='low',scope='同一光源，两种入射角',source='表 1')
        b.page('研究结果',
               '遮光效果随入射角改变。看两种织物的透过率，{{when}}，{{gap}}。{{counter}}。如果只在垂直入射时测量，就会错过这个变化。',
               ['3.1-2',r,'2.1-2'],'表 1，原值整理',
               [('不同入射角下的透过率','列标题为入射角（°），表内数值为百分比。60° 时，乙的透过率比甲低 {{R1C2-R2C2}} 个百分点。')],35,
               study={'结果':'织物透过率'},core='3.1-4',point='60° 时，乙的透过率比甲低 {{R1C2-R2C2}} 个百分点。',
               why='按两种入射角分别比较，才能看出两种织物的遮光效果顺序发生了变化。',
               exhibit=grid,comparison=cmp,pin=2,when='{}° 入射时',table_id='Table 1',caption_position='before',
               qa=('能说乙有显著优势吗？','斜射时甲为 {{R1C2}}%，乙为 {{R2C2}}%。两者各测一次，无法估计重复测量的波动。'))
        b.page('结论与讨论',
               '给窗户选遮光层，要考虑一天中阳光从哪些角度照进来。两种织物的透过率在垂直入射时差得很小，换一批织物重复试验，排序可能会变。',
               ['2.1-2','3.1-5'],'表 1 与讨论，补测为汇报者建议',
               [('遮光效果','垂直入射时甲的透过率较低，60° 入射时乙的透过率较低。'),
                ('测量局限','每种条件只测了一次，尚无法判断差异是否稳定。')],29,role='close',study={'结论':'织物透过率'},
               point='每种条件只测了一次，尚无法判断差异是否稳定。',
               why='两次比较给出不同选择，要求补测的条件必须和选材直接有关。')
        b.draft(probe=True)
        b.draft('talk',export=engine if engine!='none' else False)
        folder=Path('talk')
        doc=Presentation(folder/'presentation.pptx')
        ensure(len(doc.slides)==4,'expected 4 slides')
        third=doc.slides[2]
        table=next(s.table for s in third.shapes if s.has_table)
        observed=[[c.text for c in row.cells] for row in table.rows]
        title=next(s.text for s in third.shapes if s.name=='Title')
        notes=third.notes_slide.notes_text_frame.text
        ensure(observed==GOLD and title=='研究结果' and '低 7.0 个百分点' in notes and '高 1.0 个百分点' in notes,'unexpected precision or direction')
        if checks:contrast(folder)
        if engine!='none':
            from finish import inspect
            review=inspect(Path('talk-plan.json').resolve(),folder.resolve(),Path('desk/local.json').resolve())
            ensure(not review['exceptions'],str(review['exceptions']))
            pg=review['content_map'][2]
            ensure(pg['slide_title']==title and pg['claim_location']['on_screen'] and
                   '低 7.0 个百分点' in pg['claim'],'actual statement must survive export')
            from practice import build
            build(folder,folder/'practice.html')
        save(Path('answer.json'),dict(fictional=True,table=GOLD,actual=observed,title=title,
             seconds=108,primary='At 60 degrees B is lower by 7.0 percentage points.',
             reversal='At 0 degrees B is higher by 1.0 percentage point.',
             prompt='Explain why a single observation in each condition cannot show statistical significance.',
             checked_pptx=sha(folder/'presentation.pptx'),exported=engine!='none',visual_review='pending'))
        print('Inspect',dest/'answer.json','and open the presentation. No manual review performed.')
    finally:os.chdir(here)

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('new_folder',type=Path)
    a.add_argument('--engine',choices=['none','auto','powerpoint','libreoffice'],default='none')
    a.add_argument('--checks',action='store_true',help='also compare temporary correct and reversed examples')
    args=a.parse_args()
    demo(args.new_folder,args.engine,args.checks)

