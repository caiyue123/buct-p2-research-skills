"""Self-contained local data viewer. Select real SVG objects. No service, fonts or JS libraries."""
import csv,json
from xml.etree import ElementTree as ET
from records import need

TEMPLATE="""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:">
<title>查看图与来源</title>
<style>
*{box-sizing:border-box} body{background:#f4f6f5;color:#182c32;font:14px/1.65 Arial,"Microsoft YaHei",sans-serif;margin:0}
main{width:min(1400px,96%);margin:28px auto}h1,h2,p{margin:.25em 0} h1{font:500 26px/1.25 Georgia,"Microsoft YaHei",serif}
h2{font-size:16px}small,.meta{color:#49616a}section,aside{background:#fff;border:1px solid #d8e2e2;padding:20px;min-width:0}
article{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(320px,1fr);gap:18px;margin:20px 0;align-items:start}
#view{position:relative;overflow:auto;padding:10px 0}#view svg{display:block;width:100%;height:auto;margin:auto}
#view.mono svg{filter:grayscale(1)}.actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
button,input,select{border:1px solid #acbfc3;border-radius:4px;color:#1d414a;background:white;padding:7px 9px;min-width:0;max-width:100%}
button:hover,button:focus-visible{border-color:#15645f;background:#edf6f2;cursor:pointer}
#view [data-i],#view [data-c]{cursor:crosshair}#view [id^=readout-][data-i]:hover,#view [data-c]:hover{text-decoration:underline;cursor:pointer} #spot,.peer{fill:none;stroke:#af3906;stroke-width:.9;pointer-events:none}
.peer{stroke-dasharray:2 1;stroke-width:1.15} .go{border:0;padding:1px;color:#065a5d;text-decoration:underline}
output{display:block;padding:10px 0;color:#085d5a;font-weight:bold;overflow-wrap:anywhere}
.scroll{overflow:auto;max-height:53vh}table{font-size:13px;white-space:nowrap;width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{padding:6px 8px;text-align:left;border-bottom:1px solid #e1e6e5} th{background:#e9f2f1;position:sticky;top:0;z-index:1}
#caption{border-top:1px solid #d4dfdc;padding-top:14px;line-height:1.5} #hint{margin:12px 0}
aside .actions{margin:9px 0}
form{padding:10px 0;margin:6px 0;border-top:1px solid #cfdfdc;border-bottom:1px solid #cfdfdc}
form label{font-weight:bold;color:#11645f} #calcs{width:100%;margin-top:5px}
#formula{overflow-wrap:anywhere;white-space:pre-line;line-height:1.55;font-variant-numeric:tabular-nums;color:#123235}
#operand-buttons,#related{display:flex;flex-wrap:wrap;gap:4px;margin-top:7px}
#related:empty{display:none}#related button{max-width:100%;overflow-wrap:anywhere;text-align:left;color:#0c5b60;padding:4px 7px}
#operand-buttons:empty{display:none}#operand-buttons button{padding:4px 7px}
#operand-buttons button[aria-pressed=true]{background:#126259;color:white}
.arrange{margin-top:6px}#how{margin:.6em 0 0;color:#4d6769;font-size:12px}
 #scope{width:100%;flex:1}#query{width:100%}
@media(max-width:870px){article{grid-template-columns:1fr}main{margin-top:12px}section,aside{padding:13px}}
</style>
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>
<filter id="green" color-interpolation-filters="linearRGB"><feColorMatrix type="matrix" values=".367322 .860646 -.227968 0 0 .280085 .672501 .047413 0 0 -.011820 .042940 .968881 0 0 0 0 0 1 0"/></filter>
<filter id="red" color-interpolation-filters="linearRGB"><feColorMatrix type="matrix" values=".152286 1.052583 -.204868 0 0 .114503 .786281 .099216 0 0 -.003882 -.048116 1.051998 0 0 0 0 0 1 0"/></filter></defs></svg>
<main><small>科研数据可视化　/　原始记录核对</small><h1 id="title"></h1><div class="meta" id="meta"></div>
<article><section><div class="actions"><button id="mono">切换灰度</button><select aria-label="色觉模拟" id="vision"><option value="">原色</option><option value="red">红色觉缺失模拟</option><option value="green">绿色觉缺失模拟</option></select><button id="zoom">放大图面</button><span class="meta">点选观测或读数，也可从列表和行号查找</span></div>
<div id="view">%%FIG%%</div><p id="caption"></p></section>
<aside><h2>从图到数据</h2>
<div class="actions"><button id="prev" aria-label="上一个图元">‹</button><select id="scope" aria-label="图元列表"></select><button id="next" aria-label="下一个图元">›</button></div>
<form><label for="calcs">这个数怎么算？</label>
<div id="related"></div><select id="calcs"><option value="">按组别或指标查看计算过程</option></select>
<p id="formula" aria-live="polite"></p><div id="operand-buttons"></div>
<p id="how">选中图元后可点上方关联的计算项，也可从列表切换。表中保留源文件的记录键。</p></form>
<input id="query" type="search" placeholder="输入 #行号、主键或原始值" aria-label="查找记录">
<output id="read" aria-live="polite"></output><div class="scroll"><table id="raw"></table></div>
<p class="meta" id="hint">行号从表头之后的第 1 条记录算起。点击表格中的行号回到图上。实线框为当前选择，虚线框为同一记录在其他位置的观测。计算过程按输入数据重新取值。分位数用原始行序区分同值记录，另列相同数值的所有行。定位标记不会进入出图文件。精确重合的记录可逐项选择。色觉模拟采用 Machado 等（2009）的线性 RGB 矩阵，仅供辅助检查。</p>
<details><summary>所有记录与处理状态</summary><div class="scroll"><table id="all"></table></div></details></aside></article>
</main><script id="payload" type="application/json">%%DATA%%</script>
<script>
const $=id=>document.getElementById(id), data=JSON.parse($('payload').textContent), {items,rows}=data, view=$('view'), scope=$('scope');
$('title').textContent=data.title; $('caption').textContent=data.caption; $('meta').textContent=data.source+'   ·   '+rows.length+' 条输入   ·   '+items.length+' 个可选标记';
const svg=view.querySelector('svg'), spot=document.createElementNS('http://www.w3.org/2000/svg','rect');
const peers=document.createElementNS(svg.namespaceURI,'g'),index=new Map();
peers.id='peers';svg.appendChild(peers);spot.setAttribute('id','spot');svg.appendChild(spot);
for(const [i,o] of items.entries())if(o[3])for(const row of o[1]){
 if(!index.has(row))index.set(row,[]);index.get(row).push(i)
}
function frame(node,box,pad){
 const [x,y,w,h]=box;
 for(const [k,v] of Object.entries({x:x-pad,y:y-pad,width:w+2*pad,height:h+2*pad,rx:2}))node.setAttribute(k,v);
}
function linked(ids,i){
 peers.replaceChildren();const hits=new Set();
 if(ids.length<=12)for(const key of ids)for(const j of index.get(key)||[])if(i!==j)hits.add(j);
 if(hits.size>18)return;
 for(const j of hits){
  const rect=document.createElementNS(svg.namespaceURI,'rect');
  rect.setAttribute('class','peer');frame(rect,items[j][2],3.5);peers.appendChild(rect)
 }
}
function locate(key){
 const group=index.get(key);
 const i=group?.[0]??items.findIndex(o=>o[1].includes(key));
 if(i>=0){pick(i);$('read').textContent='第 '+key+' 行　·　'+$('read').textContent}
 else{$('query').value='#'+key;$('query').dispatchEvent(new Event('input'));$('read').textContent='第 '+key+' 行没有对应的数值标记，请查看处理状态'}
}
function render(id,keys){
 const tbl=$(id); tbl.replaceChildren();const head=tbl.createTHead().insertRow();
 for(const s of data.cols){const th=document.createElement('th'); th.textContent=s; head.appendChild(th)}
 const body=tbl.createTBody();
 for(const key of keys){
  const row=body.insertRow(),btn=document.createElement('button');btn.className='go';btn.textContent=key;
  btn.setAttribute('aria-label','在图中定位第 '+key+' 行');btn.onclick=()=>locate(key);row.insertCell().appendChild(btn);
  for(const val of rows[key-1].slice(1))row.insertCell().textContent=val??'∅'
 }
}
const drop=$('calcs'), actions=$('operand-buttons'), details=$('formula');
for(const [i,z] of data.calculations.entries())drop.add(new Option(z.name,String(i)));
function clearCalculation(){
 drop.value='';details.textContent='';actions.replaceChildren();$('related').replaceChildren();
}
function lookup(z,ids,mode){
 const group=ids||[];
 $('query').value='';
 linked(group,-1);
 spot.style.visibility='hidden';
 $('read').textContent=mode+'　·　'+group.length+' 条来源记录';
 render('raw',group);
 document.querySelector('.scroll').scrollTop=0;
 for(const b of actions.children)b.setAttribute('aria-pressed',String(b.textContent===mode))
}
function suggest(i){
 for(const n of data.links[i]||[]){
   const c=data.calculations[n], b=document.createElement('button');
   b.type='button';b.textContent='查看 '+c.name;
   b.onclick=()=>{drop.value=String(n);drop.onchange()};
   $('related').appendChild(b);
 }
}
drop.onchange=()=>{
 if(drop.value===''){pick(+scope.value);return}
 const z=data.calculations[Number(drop.value)];
 if(!(data.links[scope.value]||[]).includes(Number(drop.value)))$('related').replaceChildren();
 details.textContent=z.rule;
 actions.replaceChildren();
 const add=(title,ids)=>{
  if(!Array.isArray(ids))return;
  const b=document.createElement('button');
  b.type='button';b.textContent=title+' ('+ids.length+')';
  b.onclick=()=>lookup(z,ids,b.textContent);actions.appendChild(b);
 };
 if(z.focus!==null){
   add(z.terms.level!==undefined?'用于分析':z.terms.ranks?'取值位置':z.terms.hits!==undefined?'事件':z.terms.frequency?'同值记录':'区间内',z.focus);
   if(z.terms.tied_rows?.length>z.focus.length)add('含同值',z.terms.tied_rows)
 }
 add(z.terms.level!==undefined?'该组全部':z.terms.unclassified?'未分组':'参与计算',z.source_rows);
 if(z.terms.before_rows){add('首阶段',z.terms.before_rows);add('次阶段',z.terms.after_rows)}
 if(z.terms.omit!==undefined)add('本次留出',[z.terms.omit]);
 if(z.terms.excluded_rows)add('该组排除',z.terms.excluded_rows);
 actions.firstElementChild.click()
};
function pick(i){
 if(!items[i])return;
 clearCalculation();
 const [msg,ids,box]=items[i]; scope.value=i;suggest(i);
 document.querySelector('.scroll').scrollTop=0;
 $('query').value='';frame(spot,box,3);
 linked(ids,i);
 spot.style.visibility='visible';$('read').textContent=msg+'　·　'+ids.length+' 条来源记录';render('raw',ids);
}
for(const [i,o] of items.entries()){const option=new Option((i+1)+' / '+items.length+'　'+o[0],String(i));scope.add(option)}
view.addEventListener('click',ev=>{
 const sel='[data-i],[data-c]';
 const q=ev.target.closest(sel)||ev.composedPath().find(el=>el.matches?.(sel));
 if(!q)return;
 $('query').value='';
 if(q.dataset.c!==undefined){drop.value=q.dataset.c;drop.onchange();if(q.dataset.loss)actions.lastElementChild.click()}else pick(+q.dataset.i)
});
scope.onchange=()=>pick(+scope.value);
$('prev').onclick=()=>pick((+scope.value+items.length-1)%items.length);
$('next').onclick=()=>pick((+scope.value+1)%items.length);
$('mono').onclick=()=>{svg.style.filter='';$('vision').value='';view.classList.toggle('mono')};
$('vision').onchange=e=>{view.classList.remove('mono');svg.style.filter=e.target.value?'url(#'+e.target.value+')':''};
$('zoom').onclick=()=>{svg.style.width=svg.style.width==='180%'?'100%':'180%'};
$('query').oninput=ev=>{
 clearCalculation();
 const v=ev.target.value.trim().toLowerCase();
 if(!v)return pick(+scope.value);
 const keys=rows.filter(r=>v.startsWith('#')?String(r[0])===v.slice(1):r.some(x=>String(x??'').toLowerCase().includes(v))).map(r=>r[0]);
 linked(keys,-1);spot.style.visibility='hidden';$('read').textContent='符合条件的记录　'+keys.length+' 条';render('raw',keys);
};
document.querySelector('details').ontoggle=e=>{if(e.target.open&&!$('all').rows.length)render('all',rows.map(r=>r[0]))};
pick(0);
</script></html>"""

def references(d,calculations):
    """Match printed marks to recomputed quantities by row membership and statistic."""
    from collections import defaultdict
    grouped=defaultdict(list)
    mode={}
    omit={}
    for n,c in enumerate(calculations):
        grouped[tuple(sorted(c["source_rows"]))].append(n)
        t=c["terms"]
        if "frequency" in t:
            for i in c["focus"] or []:mode[i]=n
        if "omit" in t:omit[t["omit"]]=n
    def related(mark,ids):
        role=mark["role"]
        if d.extra.get("relation_panels"):
            if role=="observations":return [0]
            if role=="within observations":return [d.order.index(d.rows[ids[0]-1]["group"])+1]
        if role=="observations" and d.kind=="dist":
            return [mode[ids[0]]] if ids[0] in mode else []
        if role=="observations" and d.kind!="trend":return []
        if role=="omission":return [omit[ids[0]]]
        if role=="bin":
            i=ord(mark["panel"])-97 if len(d.order)>1 else 0
            j=d.edges.index(float(mark["x"]))
            n=i*(len(d.edges)-1)+j
            need(sorted(calculations[n]["focus"])==sorted(ids),"Bin membership differs")
            return [n]
        if role=="contiguous series":
            return [n for i in ids for n in grouped[(i,)]]
        result=[]
        for n in grouped[tuple(sorted(ids))]:
            t=calculations[n]["terms"]
            if role.endswith(("IQR","median")):
                key=role[0] if role[1:2]==" " else "y"
                if t.get("field")!=d.s[key] or t["quantile"] not in ((.5,) if role.endswith("median") else (.25,.75)):continue
            elif role in ("correlation","full r"):
                if "method" not in t or "omit" in t:continue
            elif d.kind=="pair":
                aggregate=role.startswith("delta ") or role=="mean difference"
                if ("mean" in t)!=aggregate:continue
            result.append(n)
        return result
    return related

def build(d,out,caption,calculations,verify=False):
    ns="http://www.w3.org/2000/svg"
    ET.register_namespace("",ns)
    ET.register_namespace("xlink","http://www.w3.org/1999/xlink")
    svg=ET.parse(out/"figure.svg").getroot()
    for meta in list(svg.findall("{*}metadata")):svg.remove(meta)
    elements={el.get("id"):el for el in svg.iter() if el.get("id")}
    with (out/"marks.csv").open(encoding="utf8") as f:marks=list(csv.DictReader(f))
    grouped={}
    for m in marks:grouped.setdefault(m["layer"],[]).append(m)
    related=references(d,calculations)
    links={}
    lookup={}
    items=[]
    labels={"observations":"观测","within observations":"组内观测","IQR":"四分位区间","interval":"区间","outer interval":"外层区间",
            "median":"中位数","mean":"均值","estimate":"估计","delta":"差值","before":"前","after":"后",
            "paired values":"配对值","mean difference":"平均差","delta interval":"差值区间","bin":"分箱",
            "paired change":"行内差值","delta low":"差值区间下端","delta high":"差值区间上端","omission":"留出后 r","full r":"完整组 r","event count":"事件数","percent":"百分率","correlation":"相关","contiguous series":"连续观测段","high":"上界","low":"下界"}
    for gid,group in grouped.items():
        elem=elements[gid]
        dot=group[0]["geometry"]=="points"
        kids=elem.findall(".//{*}use") if dot else [elem]
        need(len(kids)==(len(group) if dot else 1),"SVG selection mismatch")
        for i,kid in enumerate(kids):
            vertices=[group[i]] if dot else group
            mark=vertices[0]
            role=mark["role"]
            if role.startswith(("x ","y ")):
                key,item=role.split(" ")
                labels[role]=d.s.get(key+"label",d.s[key])+" · "+labels.get(item,item)
            raw=json.loads(mark["source_rows"])
            ids=raw if type(raw)==list else [raw]
            def fmt(m,q):
                if q=="x" and d.kind=="trend" and d.s.get("date"):
                    from datetime import date
                    return date.fromordinal(round(float(m[q]))).isoformat()
                return format(float(m[q]),".10g")
            field="y" if d.kind in ("pair","trend","sensitivity") and not d.extra.get("pair_rows") else "x"
            if d.kind in ("relation","trend","sensitivity") and role in ("observations","within observations","contiguous series"):
                label="  →  ".join("("+fmt(m,"x")+", "+fmt(m,"y")+")" for m in vertices[:4])
                if len(vertices)>4:label+=" …"
            else:label="  →  ".join(dict.fromkeys(fmt(m,field) for m in vertices))
            if role=="omission":
                ids=[int(mark["omitted_row"])]
                label+=" · 下表为本次留出的记录，其余完整行用于计算"
            if role=="percent":label+="%"
            if role=="bin":
                boundary="]" if float(vertices[-1]["x"])==d.edges[-1] else ")"
                label="["+fmt(mark,"x")+", "+fmt(vertices[-1],"x")+boundary
            if ids and "group" in d.s:
                gs=list(dict.fromkeys(d.rows[v-1]["group"] for v in ids))
                label=(d.name(gs[0]) if len(gs)==1 else "总体")+" · "+label
            xs=[float(m["page_x"]) for m in vertices]
            ys=[float(m["page_y"]) for m in vertices]
            box=[min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys)]
            kid.set("data-i",str(len(items)))
            kid.set("data-role",role)
            kid.set("aria-label",labels.get(role,role)+" "+label)
            lookup[(role,tuple(sorted(ids)))]=len(items)
            individual=role in ("observations","within observations","omission","x observations","y observations","delta","paired change","before","after")
            found=related(mark,ids)
            if found:links[len(items)]=found
            if mark.get("measured_rows"):ids=json.loads(mark["measured_rows"])
            items.append([labels.get(role,role)+"  "+label,ids,box,individual])
    if d.kind in ("dist","mean","rate","forest","relation","pair","trend"):
        from readback import values
        targets=values(d,out)
        for gid,ref in targets.items():
            if ref[0]=="modes":
                _,g,i,j=ref
                values=d.stats[d.order.index(g)]["modes"][i:j]
                records=sorted(r["row"]for r in d.groups[g] if r["y"] in values)
                selected=[items[lookup[("observations",(a,))]][2] for a in records]
                xs,ys=[q[0]for q in selected],[q[1]for q in selected]
                block=[min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys)]
                found=sorted({n for a in records for n in links[lookup[("observations",(a,))]]})
                need([calculations[n]["terms"]["value"] for n in found]==values,"Wrong modes on printed line")
                links[len(items)]=found
                elements[gid].set("data-i",str(len(items)))
                items.append([d.name(g)+" · 众数 "+", ".join(map(str,values)),records,block,False])
                continue
            if ref[0]=="loss":
                elements[gid].set("data-c",str(ref[1]))
                elements[gid].set("data-loss","1")
                continue
            if ref[0]=="slot":
                n=ref[1]
                calc=calculations[n]
                if d.kind!="trend" or calc["terms"].get("status")!="used":
                    elements[gid].set("data-c",str(n))
                    continue
                ref=("observations",tuple(calc["source_rows"]))
            need(ref in lookup,"Readout references an unknown mark "+gid)
            elements[gid].set("data-i",str(lookup[ref]))
    if d.s.get("peak_bins"):
        from histpeaks import register
        register(d,out,marks,items,elements,links,calculations)
    for r in d.extra.get("cells",[]):
        x0,y0,x1,y1=r["box"]
        ids=[row["row"] for row in d.rows if all(row["vector"][i] is not None for i in [r["row"],r["col"]])]
        need(len(ids)==r["n"],"Cell source mismatch")
        idx=str(len(items))
        n=r["row"]*len(d.s["features"])+r["col"]
        need(calculations[n]["source_rows"]==ids,"Matrix calculation mismatch")
        links[len(items)]=[n]
        elements[r["gid"]].set("data-i",idx)
        elements[r["gid"]].set("data-role","cell")
        for t in svg.findall(".//{*}text"):
            if x0<float(t.get("x",0))<x1 and y0<float(t.get("y",0))<y1:t.set("data-i",idx)
        items.append([f"{d.name(r['feature'])} × {d.name(r['other'])}  {r['text']}",ids,[x0,y0,x1-x0,y1-y0]])
    need(items,"No addressable data marks")
    derived=isinstance(d.s.get("group"),dict)
    priority=[t["field"] for t in d.s["group"]["tests"]] if derived else []
    priority+=[d.s[key] for key in ("group","subject","stage","before","x","y","low","high") if key in d.s and isinstance(d.s[key],str)]
    cols=list(dict.fromkeys(priority+list(d.raw[0])))
    rows=[[r["row"]," · ".join(json.loads(r["key"])),r["status"]]+
          ([r["group"],r["group_code"]] if derived else [])+
          [d.raw[r["row"]-1][c] for c in cols] for r in d.rows]
    if derived:cols=["计算分组","条件编码"]+cols
    payload=json.dumps(dict(title=d.s.get("title",d.s["input"]),caption=caption.replace("**",""),
                       source=d.s.get("source",d.s["input"]),cols=["序号","记录键","处理状态"]+cols,
                       rows=rows,items=items,calculations=calculations,links=links),ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    art=ET.tostring(svg,encoding="unicode")
    page=TEMPLATE.replace("%%DATA%%",payload).replace("%%FIG%%",art,1)
    if verify:need((out/"inspect.html").read_text(encoding="utf8")==page,"Inspection page differs from SVG, raw records or calculations")
    else:(out/"inspect.html").write_text(page,encoding="utf8",newline="\n")
    return len(items)
