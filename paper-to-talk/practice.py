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
        if not shutil.which('pdftoppm'):
            from slide_guard import local_pages
            seen=0
            for seen,image in enumerate(local_pages(pdf,1650),1):
                ensure(seen<=total,'review page count')
                yield image
            ensure(seen==total,'review page count')
            return
        for i in range(1,total+1):
            data=subprocess.run(['pdftoppm','-f',str(i),'-l',str(i),'-scale-to','1650','-singlefile','-png',str(pdf)],
                                stdout=subprocess.PIPE,check=True,timeout=50).stdout
            with Image.open(io.BytesIO(data)) as pic:yield pic.convert('RGB')

def source_pictures(rules,paper,desk=Path('desk')):
    """Optional, only on request. Use the actual PDF and slide clips. No external images or full pages."""
    from slide_guard import figure
    paper=Path(paper).resolve()
    revision=rules['brief'].get('revision') or {}
    digest=revision.get('source')
    ensure(paper.suffix.lower()=='.pdf' and paper.is_file() and digest and sha(paper)==digest,
           '--figures needs the PDF used to build this run. Keep the original file.')
    indexed=None;images={};size=0;links=[]
    for pg in rules['pages']:
        charts={}
        manual=[r for r in pg['sources'] if 'printed_labels' in r]
        if manual:
            from podium import check_printed,bind_rows
            tables=[o for o in pg['items'] if o.get('kind')=='table']
            photos=[o for o in pg['items'] if o.get('kind')=='paper_figure']
            ensure(len(tables)==len(photos)==1 and not check_printed(manual,photos,None)
                   and all(x['printed_labels']['paper_sha256']==digest for x in manual)
                   and not bind_rows(tables[0]['rows'],pg['sources'])['issues'],
                   'recheck printed labels against the original image and table')
        for ref in pg['sources']:
            for record in ref.get('graph_estimates',{}).values():
                ensure(record['paper_sha256']==digest,'estimate and original PDF disagree')
                addr=record['address']
                if indexed is None:
                    ensure((desk/'figures.json').is_file(),'estimated readings need the matching desk/figures.json')
                    index=load(desk/'figures.json')
                    ensure(index['paper_sha256']==digest,'desk indexes another paper')
                    indexed=index['items']
                hint=indexed.get(addr)
                ensure(hint and hint.get('page')==record['page'] and hint['caption'].strip()==record['caption'].strip(),
                       'check the original figure caption and use the same figure index as in this run')
                chart=charts.setdefault(addr,dict(page=hint['page'],label=hint['figure_id'],series={},item=dict(
                      hint,condition=hint['caption'],retain=[],visual_labels='Check plotted series, units and both axes')))
                chart['series'].setdefault(record['header'],[]).append([record['row'],record['value']])
        for i,item in enumerate(pg['items']):
            if item.get('kind')!='paper_figure':continue
            addr=item.get('caption_address') or ('box'+str(i))
            f=dict(item=item,page=item['page'],label=item['figure_id'],series={})
            if item.get('reading'):f['reading']=item['reading']
            if manual:
                f['transcribed']=tables[0]['rows']
            if addr in charts:
                old=charts[addr]
                if old['series']:
                    ensure(old['page']==item['page'],'figure location changed')
                    # Keep the context crop used for checking readings even if only one panel is on screen.
                    continue
                addr+='-'+str(i)
            charts[addr]=f
        for addr,chart in charts.items():
            item=chart.pop('item')
            ident=str(chart['page'])+'|'+' '.join(map(str,item['clip_pt']))
            if ident not in images:
                x,y,w,h=item['clip_pt']
                ensure(0<w<=1600 and 0<h<=1600 and w*h<=1400000,'choose a smaller source crop')
                raw=figure(dict(item,file=paper.name),paper.parent)
                size+=len(raw)
                ensure(size<=42_000_000,'large rehearsal. Omit --figures and review the source separately.')
                images[ident]='data:image/png;base64,'+base64.b64encode(raw).decode('ascii')
            chart['key']=ident
        links.append(list(charts.values()))
    ensure(sha(paper)==digest,'original changed while extracting figures')
    return images,links

def computations(page,lang):
    """Display recorded arithmetic without attributing it to the paper."""
    result=[]
    for x in (page.get('lineage')or {}).get('derived',[]):
        if x.get('kind')=='speaker arithmetic':
            part=[x['formula'],x['explanation']]
        elif 'left'in x and 'right'in x:
            a,why,first,_=x['left']
            b,_,other,_=x['right']
            unit=x.get('unit') or ''
            if unit=='pp':unit='percentage points' if lang=='en' else '个百分点'
            if unit=='per mille points':unit='per mille points' if lang=='en' else '个千分点'
            if a.endswith(('%','‰'))and b.endswith(('%','‰')) and unit not in ('个千分点','个百分点','percentage points','per mille points'):
                continue
            def num(t):
                mark='%' if x.get('unit')=='pp' else '‰' if x.get('unit')=='per mille points' else ''
                t+=mark if mark and not t.endswith(('%','‰')) else ''
                return '('+t+')'if t.startswith(('−','-','+')) else t
            part=[num(a)+' − '+num(b)+' = '+x['value']+' '+unit,why+'   ·   '+first+' − '+other]
        else:continue
        if part not in result:result.append(part)
    return result


def build(folder,dst,paper=None,desk=Path("desk")):
    from flow import paths
    from proof import inspect
    from rehearsal import rehearsal
    from table_voice import check_rate_links,excerpt_marks
    plan,folder,_=paths(folder)
    rules=load(plan)
    report=inspect(rules,folder,plan.parent,write=False)
    ensure(report['compliance_checks']['export_pair_verified'],'render a verified PDF first')
    ensure(not report['exceptions'],'review export issues before rehearsal')
    rows=rehearsal(rules['pages'],rules['brief'])['pages']
    lang=rules['brief'].get('lang','zh')
    images,charts=source_pictures(rules,paper,desk) if paper else ({},[[]for _ in rows])
    slides=[]
    for row,pic in zip(rows,previews(folder,len(rows))):
        stream=io.BytesIO()
        pic.save(stream,format='JPEG',quality=94,subsampling=0,optimize=True)
        url='data:image/jpeg;base64,'+base64.b64encode(stream.getvalue()).decode('ascii')
        r={k:row[k] for k in ('claim','cue','seconds','start_s','qa','credit')}
        pg=rules['pages'][row['slide']-1]
        anchors=pg['sources']
        rates=(pg.get('lineage')or {}).get('rate_matches',[])
        check_rate_links(rates,anchors)
        main=row['evidence']['source_indices']
        order=list(dict.fromkeys(main+list(range(1,len(anchors)+1))))
        refs=[]
        for j in order:
            a=anchors[j-1]
            # Only brief excerpts on the local speaker screen. Do not embed whole papers.
            q=a['quote']
            place=a.get('original_locator') or ''
            if a.get('lines'):
                u,v=a['lines']
                place=f"{a['page']}.{u}"+(f'-{v}' if u!=v else '')
            shown,marks=excerpt_marks(rates,j,q)
            refs.append(dict(loc=place or str(a['page']),key=j in main,quote=shown,marks=marks))
        slides.append(dict(r,src=url,refs=refs,charts=charts[row['slide']-1],math=computations(pg,lang),scope=pg.get('decision') or ''))
    ensure(len(slides)==len(rows)>0,'check slides')
    data=json.dumps(dict(slides=slides,lang=lang,images=images),ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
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
#evidence{width:min(910px,94vw);max-width:min(910px,94vw);max-height:88vh;cursor:auto;color:var(--ink);padding:0;border-radius:8px;overflow:hidden}
#evidence[open]{display:flex;flex-direction:column}
#readerTop{display:flex;align-items:center;gap:10px 16px;flex-wrap:wrap;padding:14px clamp(16px,3vw,40px);border-bottom:1px solid var(--rule)}
#readerTop #dismiss{margin-left:auto;flex:none;padding:6px 12px}#readerTop select{max-width:100%;min-width:0;font:inherit;font-size:15px;padding:6px 10px;color:var(--accent);background:white;border:1px solid #8aa49c;border-radius:5px}
#sourceView{min-height:0;overflow:auto;padding:12px clamp(16px,3vw,40px) 22px;overscroll-behavior:contain}
@media(max-width:650px){#readerTop{padding-block:10px}#rateJump{order:3;flex-basis:100%}}
#evidence p{white-space:pre-wrap;overflow-wrap:anywhere;margin:5px 0 18px}
#evidence h2{font-size:19px;margin:0;min-width:0;flex:1;line-height:1.3;overflow-wrap:anywhere}#evidence h3{font-size:14px;margin:0;color:var(--tone)}
#refs mark{background:#ffe5a8;color:#3e2a00;border-radius:2px}#evidence .key{color:var(--accent)}#refs mark.selected{background:#075e57;color:white;outline:2px solid #075e57}#refs .unclear{font-size:14px;color:#803d00}
#refs h4{font-size:16px;border-top:1px solid var(--rule);margin:17px 0 8px;padding-top:12px;color:var(--accent)}
#refs figure{display:grid;grid-template-columns:minmax(0,1fr);gap:5px;align-items:start;margin:8px 0 20px}
#refs figcaption{display:flex;gap:8px 16px;align-items:baseline;flex-wrap:wrap;overflow-wrap:anywhere}
#refs figcaption span{font-size:15px;color:var(--tone)}#refs .eq{font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
#refs .values{flex:1 0 100%;min-width:0;max-width:100%;overflow-x:auto}
#refs table{border-collapse:collapse;width:100%;font-size:15px;font-variant-numeric:tabular-nums}
#refs th,#refs td{padding:4px 8px;border-bottom:1px solid var(--rule);text-align:right;white-space:nowrap}
#refs th:first-child{text-align:left}#refs tr:first-child th{color:var(--accent);background:var(--paper,#f5f8f7)}
@media(max-width:510px){#refs th,#refs td{padding:4px}#refs table{font-size:14px}}
#refs .crop{display:block;width:100%;max-width:100%;border-radius:0;background:white;padding:5px 0;cursor:zoom-in;border-color:var(--rule)}
#refs .crop img{height:auto;max-width:100%;max-height:52vh;object-fit:contain}#refs .crop:hover{border-color:var(--accent)}
#refs strong{overflow-wrap:anywhere}#zoom #big{object-fit:contain;max-height:94vh}
#zoom.actual{overflow:auto;overscroll-behavior:contain;max-width:96vw;max-height:93vh;background:white}
#zoom.actual #big{max-width:none;max-height:none;width:auto;height:auto;margin:0 auto}
#zoomhead{display:none}#zoom.actual #zoomhead{display:flex;gap:15px;align-items:center;justify-content:space-between;position:sticky;top:0;left:0;background:white;border-bottom:1px solid var(--rule);padding:8px 14px;color:var(--ink);font-size:14px}
#hidecrop{padding:4px 10px;white-space:nowrap}
#explain{font-size:14px;color:var(--tone)}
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
<footer id="help"></footer></main><dialog id="zoom"><div id="zoomhead"><strong id="zname"></strong><button id="hidecrop"></button></div><img id="big"></dialog>
<dialog id="evidence" aria-labelledby="refhead"><div id="readerTop"><h2 id="refhead"></h2><select id="rateJump" hidden></select><button id="dismiss" autofocus></button></div><div id="sourceView" tabindex="0"><p id="explain"></p><div id="refs"></div></div></dialog>
<dialog id="review" aria-labelledby="report"><div class="tools"><strong id="report"></strong><button id="dismissReport"></button></div><p id="summary"></p><p id="explainTime"></p><div class="tools"><button id="saveRun"></button><button id="printRun"></button></div><div id="timeline"></div></dialog>
<div id="handout"></div>
<script id="payload" type="application/json">___DATA___</script><script>
'use strict';
const $=id=>document.getElementById(id),{slides,lang,images}=JSON.parse($('payload').textContent),
tr=(a,b)=>lang=='en'?b:a,put=(id,s)=>$(id).textContent=s,time=t=>[Math.floor(t/60),Math.floor(t%60)].map(v=>String(v).padStart(2,'0')).join(':');
const end=slides.reduce((a,b)=>a+b.seconds,0);
let idx=0,carried=0,started=null,origin=null,pool=[];
const questions=slides.map((p,i)=>p.qa?i:-1).filter(i=>i>=0);
$('draw').hidden=!questions.length;
put('check',tr('核对原文  E','See evidence  E'));put('dismiss',tr('返回','Close'));
put('draw',tr('抽题练习  D','Practice Q&A  D'));put('back',tr('回到报告','End practice'));
put('explain',tr('位置按源文件物理页和制稿时提取的行号标注。长摘录保留开头和部分读数附近的原句。请回原页核实列序、图例与单位。','Locations refer to the source page and original scan lines. Long quotations are shortened to the opening and selected readings. Confirm columns, legends and units on the original page.'));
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
 const area=$('refs'),picker=$('rateJump'),anchors=[];
 area.replaceChildren();picker.replaceChildren();
 const prompt=tr('按读数查原句','Find matching readings');
 picker.setAttribute('aria-label',prompt);
 addTo(picker,'option',prompt).value='';
 if(s.scope){
  addTo(area,'h4',tr('解读范围','Scope of the reading'));
  addTo(area,'p',s.scope)
 }
 if(s.charts.length){
  addTo(area,'h4',tr('论文原图局部　点击可放大','Source crops   ·   Click to enlarge'));
  s.charts.forEach(f=>{
   const frame=addTo(area,'figure',''),tag=addTo(frame,'figcaption','');
   const title=f.label+tr('　原文第 ','   p. ')+f.page+tr(' 页','');
   addTo(tag,'strong',title);
   if(f.reading)addTo(tag,'span',f.reading);
   if(f.transcribed){
    addTo(tag,'span',tr('据图人工转录，请逐行核对原图','Manual transcription. Check each row against the figure.'));
    const rail=addTo(tag,'div','');rail.className='values';
    const table=addTo(rail,'table','');
    table.setAttribute('aria-label',title+' '+tr('逐行核对','Check rows'));
    f.transcribed.forEach((cells,row)=>{
     const tr=addTo(table,'tr','');
     cells.forEach((v,col)=>{
      const cell=addTo(tr,row&&col?'td':'th',v);
      if(!row||!col)cell.scope=row?'row':'col';
     });
    });
   }
   for(const [label,items] of Object.entries(f.series)){
    addTo(tag,'span',label+'  '+items.map(t=>t.join(' ')).join('   ·   '))
   }
   const button=addTo(frame,'button','');button.className='crop';
   const im=addTo(button,'img','');im.alt=title;im.src=images[f.key];
   button.onclick=()=>{
    const z=$('zoom');z.classList.add('actual');
    put('zname',title+tr('　可滚动查看','   ·   Scroll to inspect'));put('hidecrop',tr('返回','Back'));
    $('big').src=im.src;$('big').alt=title;z.showModal();z.scrollTo(0,0)
   }
  })
 }
 if(s.math.length){
  addTo(area,'h4',tr('讲者复算','Presenter calculations'));
  for(const [rel,reason] of s.math){
   addTo(area,'strong',rel).className='eq';addTo(area,'p',reason)
  }
 }
 if(s.math.length||s.charts.length||s.scope)addTo(area,'h4',tr('原文摘录','Source excerpts'));
 if(s.refs.some(r=>r.marks.length))addTo(area,'p',tr('底色标出与本页读数和单位相同的片段。请核实组别、分母和条件。','Matching values and units are highlighted. Check the group, denominator and conditions.'));
 s.refs.forEach(r=>{
  const label=document.createElement('h3'),text=document.createElement('p');
  label.textContent=(r.key?tr('主要依据　','Key evidence  '):tr('上下文　','Context  '))+r.loc;
  if(r.key)label.className='key';
  if(!r.marks.length)text.textContent=r.quote;
  else for(const [raw,hit,value,unit] of r.marks){
   text.append(document.createTextNode(raw));if(!hit)continue;
   const suffix=unit==='%'?'%':tr(' 个百分点',' pp');
   addTo(picker,'option',value+suffix+'   ·   '+r.loc).value=String(anchors.length);
   anchors.push(addTo(text,'mark',hit))
  }
  area.append(label,text);
  if(r.quote.includes('\uFFFD'))addTo(area,'p',tr('文字层有未识别的字符，请核对原页符号。','The text layer has unreadable characters. Check the original glyphs.')).className='unclear'
 });
 picker.hidden=!anchors.length;
 picker.onchange=()=>{
  for(const mark of anchors)mark.classList.remove('selected');
  if(!picker.value){$('sourceView').scrollTop=0;return}
  const mark=anchors[Number(picker.value)];mark.classList.add('selected');
  mark.scrollIntoView({block:'center',inline:'nearest'})
 };
 $('evidence').showModal();$('sourceView').scrollTop=0;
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
$('pic').onclick=()=>{
 const z=$('zoom');z.classList.toggle('actual',window.innerWidth<960);
 put('zname',$('num').textContent+tr('　可滚动查看','   ·   Scroll to inspect'));put('hidecrop',tr('返回','Back'));
 $('big').src=slides[idx].src;$('big').alt=slides[idx].claim;z.showModal();z.scrollTo(0,0)
};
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
    p.add_argument('--figures',type=Path,metavar='PAPER.pdf',help='add referenced PDF regions to the local rehearsal')
    p.add_argument('--desk',type=Path,default=Path('desk'))
    a=p.parse_args()
    build(a.run,a.out or a.run/'practice.html',a.figures,a.desk)
