"""Optional single-file rehearsal, generated locally from the matching PDF and speaker notes."""
from pathlib import Path
from deck import ensure,load,sha
import json,subprocess,io,base64,shutil,argparse
from PIL import Image

def previews(folder,total):
    pdf=folder/'presentation.pdf'
    try:import pypdfium2 as pdfium
    except ImportError:pdfium=None
    if pdfium:
        with pdfium.PdfDocument(str(pdf)) as doc:
            ensure(len(doc)==total,'review page count')
            for i in range(total):
                page=doc[i]
                bmp=page.render(scale=min(1650/page.get_width(),1190/page.get_height()))
                try:yield bmp.to_pil().convert('RGB')
                finally:bmp.close();page.close()
    else:
        ensure(shutil.which('pdftoppm'),'install Poppler or pypdfium2 locally')
        for i in range(1,total+1):
            data=subprocess.run(['pdftoppm','-f',str(i),'-l',str(i),'-scale-to','1650','-singlefile','-png',str(pdf)],
                                stdout=subprocess.PIPE,check=True,timeout=50).stdout
            with Image.open(io.BytesIO(data)) as pic:yield pic.convert('RGB')

def build(folder,dst):
    from flow import paths
    from proof import inspect
    from rehearsal import rehearsal
    plan,folder,_=paths(folder)
    rules=load(plan)
    report=inspect(rules,folder,plan.parent,write=False)
    ensure(report['compliance_checks']['export_pair_verified'],'render a verified PDF first')
    ensure(not report['exceptions'],'review export issues before rehearsal')
    rows=rehearsal(rules['pages'],rules['brief'])['pages']
    lang=rules['brief'].get('lang','zh')
    slides=[]
    for row,pic in zip(rows,previews(folder,len(rows))):
        stream=io.BytesIO()
        pic.save(stream,format='JPEG',quality=94,subsampling=0,optimize=True)
        url='data:image/jpeg;base64,'+base64.b64encode(stream.getvalue()).decode('ascii')
        r={k:row[k] for k in ('claim','cue','seconds','start_s','qa','credit')}
        anchors=rules['pages'][row['slide']-1]['sources']
        main=row['evidence']['source_indices']
        order=list(dict.fromkeys(main+list(range(1,len(anchors)+1))))
        refs=[]
        for j in order:
            a=anchors[j-1]
            # Only brief excerpts on the local speaker screen. Do not embed whole papers.
            q=a['quote'].strip()
            place=a.get('original_locator') or ''
            if a.get('lines'):
                u,v=a['lines']
                place=f"{a['page']}.{u}"+(f'-{v}' if u!=v else '')
            refs.append(dict(loc=place or str(a['page']),key=j in main,quote=q[:300]+('…' if len(q)>300 else '')))
        slides.append(dict(r,src=url,refs=refs))
    ensure(len(slides)==len(rows)>0,'check slides')
    data=json.dumps(dict(slides=slides,lang=lang),ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    content=VIEW.replace('___LANG___','en' if lang=='en' else 'zh-CN').replace('___DATA___',data)
    with dst.open('x',encoding='utf-8') as f:f.write(content)
    print(dst,len(rows),'slides','from',sha(folder/'presentation.pdf'))

VIEW=r"""<!doctype html>
<html lang="___LANG___"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; script-src 'unsafe-inline'; base-uri 'none'">
<title>试讲</title><style>
:root{--ink:#142F36;--accent:#00665c;--tone:#476568;--rule:#cbd8d5;--paper:#f4f6f1}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.6 "Segoe UI","Microsoft YaHei","PingFang SC",sans-serif}
main{margin:auto;max-width:1820px;padding:0 clamp(18px,3vw,65px) 28px}
header,nav,.controls,.caption,.row{display:flex;align-items:center;gap:14px}
header{min-height:80px;justify-content:space-between;border-bottom:1px solid var(--rule);flex-wrap:wrap;padding:12px 0}
header strong{font-size:21px;letter-spacing:.06em}header span,#clock,#goal,#num{font-variant-numeric:tabular-nums}
#clock{font-size:27px;font-weight:700;line-height:1.1}.late{color:#b33b21}
button{font:inherit;cursor:pointer;border:1px solid #abbbb8;border-radius:7px;padding:8px 16px;background:transparent;color:var(--ink)}
button:hover:not(:disabled),button:focus-visible{background:#dce8e4}button:disabled{opacity:.36;cursor:default}
#go{background:var(--accent);color:white;border-color:var(--accent)}#go:hover{background:#074c45}
.row{display:grid;grid-template-columns:minmax(0,1.88fr) minmax(340px,1fr);gap:clamp(24px,3.3vw,64px);margin:32px 0 26px;align-items:start}
.caption{justify-content:space-between;font-size:15px;line-height:1.55;color:var(--tone);margin-bottom:13px}
#num{font-weight:bold;letter-spacing:.06em;color:var(--accent)}
#pic{display:block;max-height:69vh;max-width:100%;margin:auto;background:#fff;box-shadow:0 2px 9px #184b3d10;cursor:zoom-in}
#paper{background:#fff;overflow:hidden;border:1px solid var(--rule)}
#source{font-size:14px;color:var(--tone);margin:12px 1px;min-height:18px}
#study{display:flex;flex-wrap:wrap;align-items:center;gap:12px}#study button{padding:5px 11px;font-size:14px}
#evidence{max-width:min(860px,94vw);max-height:88vh;cursor:auto;color:var(--ink);padding:24px clamp(16px,3vw,40px);border-radius:8px;overscroll-behavior:contain}
#evidence p{white-space:pre-wrap;overflow-wrap:anywhere;margin:5px 0 18px}
#evidence h2{font-size:21px;margin:0 0 10px}#evidence h3{font-size:14px;margin:0;color:var(--tone)}
#evidence .key{color:var(--accent)}#evidence button{float:right;margin:0 0 10px 15px}#explain{font-size:14px;color:var(--tone)}
[hidden]{display:none!important}article{min-width:0;overflow-wrap:anywhere}section{min-width:0}
h1{text-wrap:balance;line-break:strict;font-size:clamp(21px,1.95vw,33px);line-height:1.42;margin:0 0 14px}
#cue{font:clamp(18px,1.43vw,24px)/1.85 "Microsoft YaHei","PingFang SC",sans-serif;white-space:pre-line;margin:8px 0 21px}
#kind{display:block;color:var(--accent);font-weight:650;margin:0 0 13px}
#quiz{border-top:1px solid var(--rule);padding-top:18px}#ask{font-size:18px;font-weight:650;line-height:1.55;margin:0 0 12px}
#answer{font-size:17px;line-height:1.75;margin-top:8px;white-space:pre-wrap}
#reveal{font-size:15px;padding:6px 12px}#upcoming{color:var(--tone);font-size:15px;margin:21px 0 0}
nav{border-top:1px solid var(--rule);padding-top:20px;justify-content:space-between}
#dots{display:flex;gap:6px;flex-wrap:wrap;justify-content:center}#dots button{border:none;padding:6px 11px;font-variant-numeric:tabular-nums}
#dots .active{background:var(--ink);color:white}nav>button{white-space:nowrap}footer{color:var(--tone);font-size:13px;margin-top:14px}
dialog{padding:0;border:0;max-width:98vw;max-height:96vh;cursor:zoom-out}dialog::backdrop{background:#061715cf}dialog img{display:block;max-width:98vw;max-height:94vh;margin:auto}
@media(max-width:940px){.row{grid-template-columns:1fr;margin:20px 0}.controls{gap:9px;flex-wrap:wrap}header{gap:10px}header strong{font-size:18px}#clock{font-size:22px}button{padding:7px 11px}#pic{max-height:unset;width:100%}}
@media(max-width:550px){#dots{gap:3px}nav{gap:5px}#dots button{padding:4px 8px}#goal{font-size:13px}.controls button{font-size:14px}#cue{font-size:18px}}

#review{width:min(825px,95vw);padding:20px clamp(15px,3vw,33px);color:var(--ink);cursor:auto;max-height:91vh;border-radius:9px}
#review .tools{display:flex;gap:11px;align-items:center;flex-wrap:wrap}
#report{font-size:21px;margin-right:auto}#summary{margin:13px 0;font-size:18px;font-weight:650}
#review button{padding:5px 12px;font-size:15px}#explainTime{color:var(--tone);font-size:15px;margin:12px 0}
#timeline{margin-top:16px}.entry{break-inside:avoid;border-top:1px solid var(--rule);padding:13px 0 11px;overflow-wrap:anywhere}
.entry strong,.entry span,.entry em{display:block}.entry span{font-size:14px;line-height:1.55;font-variant-numeric:tabular-nums;color:var(--accent)}
.entry .late{color:#a13e20}.entry strong{font-size:17px;margin:4px 0 3px;line-height:1.38}.entry em{font-size:14px;font-style:normal;color:var(--tone)}
.entry p{margin:5px 0 2px;font-size:15px}#handout{display:none}#recap{font-size:14px}
@media print{
 @page{size:A4 portrait;margin:15mm 16mm}
 body{background:white;color:#112c34;line-height:1.35}body:has(#review[open]){overflow:visible}
 main,dialog,.tools{display:none!important}dialog::backdrop{display:none!important;background:transparent!important}
 #handout{display:block!important}#handout>strong{font-size:16pt;line-height:1.3}
 .pageBreak{display:block;break-before:page;break-after:avoid}.single{margin:3mm 0 5mm;white-space:pre-wrap;line-height:1.7;font-size:12pt;orphans:3;widows:3;overflow-wrap:anywhere}
 #handout>p{margin:2mm 0 5mm;font-size:10pt}
 .entry{padding:2.4mm 0}.entry strong{font-size:12pt;line-height:1.25}.entry span{font-size:9.4pt}.entry p{font-size:10pt}.entry em{font-size:9pt}
}
</style></head>
<body><main><header><strong id="name"></strong><div class="controls"><span id="clock"></span><span id="goal"></span><button id="go"></button><button id="reset"></button></div></header>
<div class="row"><section><div class="caption"><span id="num"></span><span id="budget"></span></div>
<div id="paper"><img id="pic" tabindex="0" role="button"></div><p id="source"></p><div id="study"><button id="check"></button><button id="draw"></button><button id="back" hidden></button><button id="recap"></button></div></section>
<article><span id="kind"></span><h1 id="heading"></h1><p id="cue"></p>
<section id="quiz"><p id="ask"></p><button id="reveal" aria-expanded="false"></button><p id="answer" hidden></p></section><p id="upcoming"></p></article></div>
<nav><button id="prev"></button><div id="dots"></div><button id="next"></button></nav>
<footer id="help"></footer></main><dialog id="zoom"><img id="big"></dialog>
<dialog id="evidence" aria-labelledby="refhead"><button id="dismiss"></button><h2 id="refhead"></h2><p id="explain"></p><div id="refs"></div></dialog>
<dialog id="review" aria-labelledby="report"><div class="tools"><strong id="report"></strong><button id="dismissReport"></button></div><p id="summary"></p><p id="explainTime"></p><div class="tools"><button id="saveRun"></button><button id="printRun"></button></div><div id="timeline"></div></dialog>
<div id="handout"></div>
<script id="payload" type="application/json">___DATA___</script><script>
'use strict';
const $=id=>document.getElementById(id),{slides,lang}=JSON.parse($('payload').textContent),
tr=(a,b)=>lang=='en'?b:a,put=(id,s)=>$(id).textContent=s,time=t=>[Math.floor(t/60),Math.floor(t%60)].map(v=>String(v).padStart(2,'0')).join(':');
const end=slides.reduce((a,b)=>a+b.seconds,0);
let idx=0,carried=0,started=null,origin=null,pool=[];
const questions=slides.map((p,i)=>p.qa?i:-1).filter(i=>i>=0);
$('draw').hidden=!questions.length;
put('check',tr('核对原文  E','See evidence  E'));put('dismiss',tr('返回','Close'));
put('draw',tr('抽题练习  D','Practice Q&A  D'));put('back',tr('回到报告','End practice'));
put('explain',tr('先看主要依据，再查上下文。位置按源文件物理页和制稿时提取的行号标注。摘录超过 300 字符会截短，列序、图例与单位请回到原页核实。','Key sources first. Locations refer to the source page and original scan lines. Excerpts stop at 300 characters. Confirm columns, legends and units on the original page.'));
const perSlide=slides.map(()=>0);
function checkpoint(){
 if(started===null)return;
 const now=performance.now(),elapsed=now-started;
 perSlide[idx]+=elapsed;carried+=elapsed;started=now;
}
put('recap',tr('试讲记录  R','Run log  R'));put('report',tr('试讲记录与讲者卡','Timing and cue sheet'));
put('dismissReport',tr('关闭','Close'));put('saveRun',tr('保存记录','Save log'));put('printRun',tr('打印讲者卡','Print cues'));
put('explainTime',tr('只统计本次计时期间的停留时间。多次讲同一页会累加，未计时的页记为横线。打开记录时暂停。归零、刷新或关闭本页会清空，请先保存。','Times cover this session only. Revisits accumulate. A dash means no measured time. The timer pauses here. Save before resetting, refreshing or closing.'));
function addTo(root,tag,str){const e=document.createElement(tag);e.textContent=str;root.appendChild(e);return e}
function collect(){
 if(started!==null)toggle();
 const board=$('timeline'),sheet=$('handout');
 board.replaceChildren();sheet.replaceChildren();
 const count=perSlide.filter(x=>x>0).length,over=slides.filter((s,j)=>perSlide[j]>=1000*(s.seconds+1)).length;
 put('summary',tr('已计时 ','Timed ')+count+' / '+slides.length+tr(' 页　累计 ',slides.length===1?' slide    Total ':' slides    Total ')+time(carried/1000)+' / '+time(end)+tr('　超时 ','    Over time ')+over+tr(' 页',over===1?' slide':' slides'));
 addTo(sheet,'strong',slides[0].claim);addTo(sheet,'p',$('summary').textContent);
 slides.forEach((s,i)=>{
  const row=document.createElement('div');row.className='entry';
  const span=Math.floor(perSlide[i]/1000),delta=span-s.seconds;
  let str=String(i+1).padStart(2,'0')+'   ·   '+time(s.start_s)+' – '+time(s.start_s+s.seconds)+tr('   预算 ','   Plan ')+time(s.seconds)+tr('   实测 ','   Timed ')+(perSlide[i]>0?time(span):'—');
  if(delta>0)str+='   +'+time(delta);
  const t=addTo(row,'span',str);
  if(delta>0)t.classList.add('late');
  addTo(row,'strong',s.claim);
  if(s.qa)addTo(row,'p',tr('追问　','Question   ')+s.qa[0]);
  if(s.credit)addTo(row,'em',s.credit);
  board.appendChild(row);
  const part=row.cloneNode(true);
  if(slides.length===1){
    const script=addTo(sheet,'div',s.cue);script.className='single';
  }else if(i>0&&i%Math.ceil(slides.length/Math.ceil(slides.length/8))===0){
    const head=addTo(sheet,'strong',slides[0].claim);head.className='pageBreak';
    addTo(sheet,'p',tr('从第 ','From slide ')+(i+1)+tr(' 页继续　','    ')+time(s.start_s));
  }
  sheet.appendChild(part);
 });
 addTo(sheet,'p',tr('仅供讲者使用。预算与计时均不含独立的抽题练习。','For the speaker. Random question practice is outside the talk clock.'));
}
function recap(){collect();$('review').showModal();$('review').scrollTop=0}
$('recap').onclick=recap;
$('dismissReport').onclick=()=>$('review').close();
$('saveRun').onclick=()=>{
 const cut=[slides[0].claim,$('summary').textContent,$('explainTime').textContent,...[...$('timeline').children].map(r=>[...r.children].map(n=>n.textContent).join('\n'))];
 const u=URL.createObjectURL(new Blob(['\ufeff',cut.join('\n\n')],{type:'text/plain;charset=utf-8'}));
 const a=document.createElement('a');a.href=u;a.download='rehearsal.txt';a.click();setTimeout(()=>URL.revokeObjectURL(u),30000);
};
$('printRun').onclick=()=>window.print();
window.addEventListener('beforeprint',collect);
function cite(){
 if(started!==null)toggle();
 const s=slides[idx];put('refhead',s.credit||s.claim);
 const area=$('refs');area.replaceChildren();
 s.refs.forEach(r=>{
  const label=document.createElement('h3'),text=document.createElement('p');
  label.textContent=(r.key?tr('主要依据　','Key evidence  '):tr('上下文　','Context  '))+r.loc;
  if(r.key)label.className='key';
  text.textContent=r.quote;area.append(label,text)
 });
 $('evidence').showModal();$('evidence').scrollTop=0;
}
$('dismiss').onclick=()=>$('evidence').close();$('check').onclick=cite;
function draw(){
 if(!questions.length)return;
 if(origin===null){origin=idx;pool=[];if(started!==null)toggle()}
 if(!pool.length)pool=[...questions];
 let pos=Math.floor(Math.random()*pool.length);
 if(pool.length>1&&pool[pos]===idx)pos=(pos+1)%pool.length;
 show(pool.splice(pos,1)[0],true);
}
$('draw').onclick=draw;$('back').onclick=()=>show(origin===null?idx:origin);
put('name',tr('试讲与备答','Speaker rehearsal'));document.title=$('name').textContent+' | '+slides[0].claim;
put('goal',' / '+time(end));put('reset',tr('归零','Reset'));put('prev',tr('上一页','Back'));put('next',tr('下一页','Next'));
put('help',tr('方向键翻页　空格计时或暂停　Q 展开备答　E 查原文　点击画面放大　R 记录与打印。抽题、查原文和打开记录会暂停计时。','Arrows change slides. Space starts or pauses the timer. Q opens the answer. E opens sources. Click the slide to zoom. R for timing and print. Questions, sources and logs pause timing.'));
function tick(){
 const sec=Math.floor((carried+(started===null?0:performance.now()-started))/1000),delta=slides[idx].start_s+slides[idx].seconds;
 put('clock',time(sec));$('clock').classList.toggle('late',sec>delta);
 put('go',started!==null?tr('暂停','Pause'):carried?tr('继续','Resume'):tr('开始试讲','Start'));
}
function toggle(){
 if(started!==null){checkpoint();started=null}else if(origin===null)started=performance.now();
 tick();
}
function reveal(on){
 $('answer').hidden=!on;$('reveal').setAttribute('aria-expanded',String(on));put('reveal',on?tr('收起回答','Hide answer'):tr('查看回答','Show answer'));
}
function show(i,drill=false){
 checkpoint();$('go').disabled=drill;
 if(!drill)origin=null;
 $('back').hidden=!drill;
 $('cue').hidden=drill;$('upcoming').hidden=drill;
 $('heading').hidden=drill;
 put('draw',drill?tr('下一题  D','Another question  D'):tr('抽题练习  D','Practice Q&A  D'));
 idx=Math.max(0,Math.min(slides.length-1,i));const s=slides[idx];
 $('pic').src=s.src;$('pic').alt=s.claim;put('heading',s.claim);put('cue',s.cue);put('source',s.credit||'');
 put('kind',drill?tr('先口头回答，再打开备答核对','Answer aloud before revealing the notes'):tr('这一页怎么讲','Speaking notes'));put('num',String(idx+1).padStart(2,'0')+' / '+String(slides.length).padStart(2,'0'));
 put('budget',time(s.start_s)+' – '+time(s.start_s+s.seconds)+'   ·   '+s.seconds+tr(' 秒',' s'));
 $('quiz').hidden=!s.qa;put('ask',s.qa?s.qa[0]:'');put('answer',s.qa?s.qa[1]:'');reveal(false);
 put('upcoming',idx+1<slides.length?tr('下一页　','Next   ')+slides[idx+1].claim:tr('到此结束，可进入提问。','End of talk. Open the discussion.'));
 $('prev').disabled=idx==0;$('next').disabled=idx==slides.length-1;
 [...$('dots').children].forEach((el,j)=>{el.classList.toggle('active',idx===j);el.setAttribute('aria-current',idx===j?'page':'false')});tick();
}
slides.forEach((s,i)=>{const b=document.createElement('button');b.textContent=i+1;b.title=s.claim;b.onclick=()=>show(i);$('dots').append(b)});
$('go').onclick=toggle;$('reset').onclick=()=>{perSlide.fill(0);carried=0;started=null;tick()};
$('prev').onclick=()=>show(idx-1);$('next').onclick=()=>show(idx+1);$('reveal').onclick=()=>reveal($('answer').hidden);
$('pic').onclick=()=>{$('big').src=slides[idx].src;$('big').alt=slides[idx].claim;$('zoom').showModal()};
$('zoom').onclick=()=>$('zoom').close();
document.addEventListener('keydown',e=>{
 if(e.altKey||e.ctrlKey||e.metaKey||$('zoom').open)return;
 if($('review').open){if(e.key.toLowerCase()==='r')$('review').close();return}
 if($('evidence').open){if(e.key.toLowerCase()==='e')$('evidence').close();return}
 if(e.key.toLowerCase()==='r')recap();else if(e.key.toLowerCase()==='e')cite();else if(e.key.toLowerCase()==='d')draw();
 else if(e.key==='Escape'&&origin!==null)show(origin);else
 if(e.key==='ArrowLeft')show(idx-1);else if(e.key==='ArrowRight')show(idx+1);
 else if(e.key===' '&&!e.repeat)toggle();else if(e.key.toLowerCase()==='q'&&slides[idx].qa)reveal($('answer').hidden);
 else if(e.key==='Enter'&&e.target===$('pic'))$('pic').click();else return;
 e.preventDefault();
});
show(0);setInterval(tick,250);
</script></body></html>"""
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('run',type=Path)
    p.add_argument('--out',type=Path)
    a=p.parse_args()
    build(a.run,a.out or a.run/'practice.html')

