"""Offline, escaped reading sheet. No external resources, writeback or automatic approval."""
from html import escape
from pathlib import Path
from urllib.parse import quote
import json,os
import deck

CSS="""*{box-sizing:border-box}body{margin:0;color:#172935;background:#edf1f3;font:15px/1.6 system-ui,'Microsoft YaHei',sans-serif}
header,main,nav{max-width:1520px;margin:auto;padding:12px 3vw}
a{color:#07596a;text-underline-offset:.24em}h1{font-size:23px;margin:0}h2{font-size:21px;line-height:1.4;margin:0 0 12px}
nav{display:flex;gap:6px;overflow:auto;background:#f7f9fa;position:sticky;top:0;z-index:1;border-bottom:1px solid #cad5d9}
nav a{padding:3px 10px;font-weight:bold;text-decoration:none;white-space:nowrap;border:1px solid #c8d2d8;border-radius:4px}
nav a:hover,nav a:focus{background:#112f41;color:white}
section{background:white;border-top:3px solid #17686b;margin:0 0 26px;padding:18px;scroll-margin-top:72px}
.panel{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(330px,1fr);gap:24px;align-items:start}
aside{min-width:0}figure{margin:0}img{display:block;width:100%;outline:1px solid #d8dee3}figcaption,small{color:#4c606b;font-size:13px}
strong{color:#0a595f}p{margin:7px 0 12px;white-space:pre-line}li{margin:.4em 0}ol,ul{padding-left:1.65em}
a,b,p,li,td,summary{overflow-wrap:anywhere}details{padding:7px 0;border-top:1px solid #dbe2e6}
summary{cursor:pointer;font-weight:650;color:#154e61}
.flag{background:#fff3e4;color:#823706;padding:6px 10px;border-left:3px solid #ce6c1b}
.bad{color:#95270e;background:#fff0ed}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;border-bottom:1px solid #e0e6ea;padding:5px}th{background:#e9f0f2}
.matrix{overflow:auto}code{overflow-wrap:anywhere;white-space:pre-wrap}header a{margin-right:16px}
@media(max-width:910px){.panel{display:block}aside{margin-top:18px}h2{font-size:18px}main{padding:7px}}
@media print{nav{display:none}section{break-before:page}.panel{display:block}body{background:white}}"""

def e(x):
    return escape(str(x) if not isinstance(x,(list,dict)) else json.dumps(x,ensure_ascii=False))
def link(doc,text):
    return '<a target="_blank" rel="noopener noreferrer" href="'+e(doc)+'">'+e(text)+'</a>'
def source(work,s):
    path=work.parent/s['file']
    name=f"{path.name}　·　第 {s['page']} 页"
    if path.suffix.lower()!='.pdf' or not path.is_file():return e(name)
    try:
        relative=Path(os.path.relpath(path.resolve(),work)).as_posix()
    except ValueError:return e(name)
    return link(quote(relative,safe='/')+'#page='+str(int(s['page'])),name)
def table(head,rows):
    return ('<div class="matrix"><table><thead><tr>'+''.join('<th>'+e(h)+'</th>' for h in head)+
        '</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+e(c)+'</td>' for c in r)+'</tr>' for r in rows)+'</tbody></table></div>')
def fold(heading,body,opened=False):
    return '<details'+(' open' if opened else '')+'><summary>'+e(heading)+'</summary>'+body+'</details>'
def write(work,plan,draft):
    q=deck.load(work/'review-queue.json')
    pages=q['pages'];checks=draft['compliance_checks'];n=len(pages)
    issues=draft['exceptions']
    links=[link('presentation.pptx','可编辑稿'),link('presentation.pdf','导出 PDF'),link('review-queue.json','逐页记录')]
    if (work/'details/index.html').is_file():links.append(link('details/index.html','放大看图'))
    form=work.name+'-review.json'
    parts=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
       '<title>学术汇报逐页复核</title><style>',CSS,'</style><body><header><h1>逐页复核　'+e(draft['case_id'])+'</h1>',
       f'<p>{n} 页　·　{checks["duration_seconds"]} 秒　·　{e(checks.get("renderer","未记录导出器"))}　·　{len(issues)} 项交付异常</p>',
       ' '.join(links),'<p>按投影大小读正文，点击页面查看原尺寸。对照原文、讲稿和图例后，在 <code>'+e(form)+'</code> 记录逐页判断。此处只展示复核前的记录。</p>']
    if issues:parts.append('<div class="flag">'+''.join('<p>'+e(d)+'</p>' for d in issues)+'</div>')
    if n>1:
        outline=[[p['slide'],p['claim'],p['seconds'],r.get('timing',{}).get('approx_speech_seconds','–'),
                  '、'.join(str(k) for k in sorted({s['page'] for s in cfg['sources']})),len(p['check_source']),len(p['visual'])]
                 for p,r,cfg in zip(pages,draft['content_map'],plan['pages'],strict=True)]
        parts.append(fold('通读整册主张与时间分配',table(['页','本页主张','秒','讲稿估时（秒）','材料页码','待判读','版面提示'],outline)))
    if (work.parent/'scan.json').is_file():
        rows=deck.load(work.parent/'scan.json').get('source_fixed_text',[])
        if rows:
            keys=[{v['inherited']['ref'] for v in s.get('map',{}).values() if 'inherited' in v} for s in plan['pages']]
            parts.append(fold('核对原母版和版式上的固定文字',table(['页','来源','原始文字','处置'],
                [[r['page'],r['ref'],r['text'],'已迁入' if r['ref'] in keys[r['page']-1] else '未迁入，确认工单'] for r in rows]),True))
    if not q['pdf_measured']:parts.append('<p class="flag">未获得完整 PDF 测量，请检查导出和依赖。</p>')
    parts.append('</header><nav aria-label="跳到页面">')
    for p in pages:
        i=p['slide']
        high=any(f and f[0]==i for f in issues)
        parts.append(f'<a class="{"bad" if high else ""}" href="#s{i}">{i:02d}{" !" if high else ""}</a>')
    parts.append('</nav><main>')
    for p,r,config in zip(pages,draft['content_map'],plan['pages'],strict=True):
        i=p['slide'];file=f'pages/{i:02d}.png'
        parts.append(f'<section id="s{i}"><h2>{i:02d}　{e(r["claim"])}</h2><div class="panel"><figure>')
        if (work/file).is_file():
            parts.append(f'<a href="{file}" target="_blank" rel="noopener"><img loading="lazy" alt="第 {i} 页实际导出" src="{file}"></a>')
        else:parts.append(link(f'presentation.pdf#page={i}','查看实际 PDF 页面'))
        parts.append('<figcaption>'+e(p['layout'])+f'　·　{i}/{n}　·　{p["seconds"]} 秒　·　'+e(', '.join(p['pdf_fonts']))+'</figcaption>')
        for a in p['visual']:parts.append('<p class="flag">'+e(a)+'</p>')
        for v in checks.get('visual_labels_pending',[]):
            if v['slide']==i:
                parts.append('<p class="flag">原图标签没有可提取文字，请对照原文第 '+e(v['page'])+' 页 '+e(v['figure'])+' 逐项核查　'+e(' · '.join(v['labels']))+'</p>')
        for t in p['figure_review']:
            d=t.get('detail');metric=t.get('reading') or {}
            parts.append('<p><strong>'+('图表检查　' if not d else link(d,'查看细节')+'　')+'</strong>'+e(t['note'])+'</p>')
            if metric.get('pixels'):parts.append('<small>'+e(metric['pixels'])+' px　·　'+e(metric.get('visible_dpi','–'))+' dpi　·　嵌入图分辨率，图中文字需另查</small>')
        parts.append('</figure><aside>')
        signals=[v for v in r['fact_checks'] if v['status']!='match']
        priority=[v for v in signals if v['status']=='conflict' or v['label'] in ('aggregation','variability','publication detail','table evidence')]
        if p['timing_check']:parts.append('<p class="flag">试讲并核对时间分配。</p>')
        for v in priority:parts.append('<p class="flag">'+e(v['label'])+'　'+e(v['value'])+'　'+e(v.get('detail',''))+'</p>')
        parts.append('<strong>演讲者备注</strong><p>'+e(r['notes'] or '未提供')+'</p>')
        cites=config['sources']
        parts.append(fold(f'原文定位　{len(cites)} 条','<ol>'+''.join('<li>'+source(work,c)+'<p>'+e(c['quote'])+'</p></li>' for c in cites)+'</ol>'))
        points=[]
        for v in r['fact_checks']:
            m=v.get('source_position')
            if not m:continue
            points.append([m['row'],m['category'],m['printed'],v['value'],
                f"p.{m['page']} / 行 {m['source_line']} / 列 {m['column']}",
                '需复查' if not m['value_agrees'] else ('数值及单位一致' if m['unit_confirmed'] else '数值一致，另查单位')])
        data=config.get('table_basis',{}).get('cells',[])
        if data:
            sites=sum(len(d['sites']) for d in data)
            points_table=[[d['row'],d['metric'],d['display'],d['unit'],
                           '、'.join(f"p.{q['page']} / 行 {q['line']} / 列 {q['column']}" for q in d['sites'])] for d in data]
            parts.append(fold(f'原始表格　{len(data)} 项　·　{sites} 处定位',table(['行','指标','显示值','单位','原表定位'],points_table)))
        pair=(p.get('composition') or {}).get('paired_columns')
        if pair and 'max_tick_vertical_difference_pt' in pair:
            z=pair['max_tick_vertical_difference_pt']
            locations=[[plot['metric'],v['group'],v['printed'],v['dx_pt']] for plot in pair['panels'] for v in plot['points']]
            parts.append(fold(f'双图刻度最大高度差 {z} pt　·　{len(locations)} 个读数',table(['指标','组别','读数','横向偏差 (pt)'],locations)))
        if points:parts.append(fold(f'行列核对　{len(points)} 个数值',table(['行','类别','原文','原生值','定位','检查'],points)))
        if signals:
            parts.append(fold(f'待判读　{len(signals)} 项',table(['对象','项目','读数','依据'],
                [[v['object'],v['label'],v['value'],v.get('detail',v.get('expected',''))] for v in signals])))
        parts.append('</aside></div></section>')
    parts.append('</main></body></html>')
    (work/'review.html').write_text(''.join(parts),'utf8')

