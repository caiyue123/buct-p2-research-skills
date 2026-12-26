"""Measure real slide ink and export per-figure reading views. No image replaces a native object."""
from collections import Counter
from statistics import median
from pathlib import Path
from math import ceil
import hashlib,html,re,shutil,subprocess,io
from PIL import Image

def merge(intervals):
    out=[]
    for a,b in sorted(intervals):
        if b<=a:continue
        if out and a<=out[-1][1]:out[-1][1]=max(out[-1][1],b)
        else:out.append([a,b])
    return out

def caption_offsets(image,parts,style):
    """Measure the actual PDF text centre relative to the original panel's share of the picture."""
    if not image or not parts:return dict(issues=['caption or picture unavailable'])
    x,y,w,h=[v*72 for v in image['box']]
    if w<=0 or not 2<=style.get('panel_count',0)<=5 or not 0<style.get('panel_fraction',0)<1:
        return dict(issues=['invalid panel geometry'])
    per=w/style['panel_count']
    target=x+w*style['panel_fraction']
    lo=min(r[1][0] for r in parts)
    hi=max(r[1][0]+r[1][2] for r in parts)
    delta=(lo+hi)/2-target
    gap=min(r[1][1] for r in parts)-(y+h)
    issues=[]
    if abs(delta)>max(3,.075*per):issues.append('caption not centred under its panel')
    if gap< -2:issues.append('caption on top of the picture')
    if lo<target-.52*per or hi>target+.52*per:issues.append('caption crosses into another panel')
    return dict(offset_pt=round(delta,2),gap_pt=round(gap,2),panel_width_pt=round(per,2),issues=issues)

def plot_ink(box,words,im,page_pt):
    """A uniform bitmap under a whole PDF word suggests invisible chart text.
    A line or another label may also create contrast. Readability is checked separately.
    """
    if im is None or not box or not words:return
    x,y,w,h=[q*72 for q in box]
    sx,sy=im.width/page_pt[0],im.height/page_pt[1]
    checked=numeric=0
    missing=[]
    for row in words:
        for t,a,b,c,d in row:
            if (a<x-1 or b<y-1 or c>x+w+1 or d>y+h+1 or min(c-a,d-b)<4 or
                    not any(u.isalnum()for u in t)):continue
            # Keep only the inside of the word. Allow for the rounding of a rotated baseline.
            dx,dy=(c-a)*.10,(d-b)*.10
            rect=(max(0,round((a+dx)*sx)),max(0,round((b+dy)*sy)),
                  min(im.width,round((c-dx)*sx)),min(im.height,round((d-dy)*sy)))
            if min(rect[2]-rect[0],rect[3]-rect[1])<4:continue
            checked+=1
            if any(u.isdigit()for u in t):numeric+=1
            if all(v-u<=8 for u,v in im.crop(rect).convert('RGB').getextrema()):
                missing.append([t[:30],round(a,1),round(b,1)])
    return dict(tested=checked,with_digits=numeric,no_visible_marks=missing)

def table_ink(frame,im,page_pt):
    """Flag a nonempty native cell with no visible marks on a uniform background.
    Strong rules and shaded cells can conceal missing text, so this is not OCR or proof of correctness.
    """
    if frame is None or not frame.has_table or frame.rotation or im is None:return
    scale_x,scale_y=im.width/page_pt[0],im.height/page_pt[1]
    y=frame.top/12700
    tested=0
    blank=[]
    for i,line in enumerate(frame.table.rows):
        h=line.height/12700
        x=frame.left/12700
        for j,col in enumerate(frame.table.columns):
            w=col.width/12700
            c=frame.table.cell(i,j)
            if (not c.is_spanned and not c.is_merge_origin and c.text.strip() and min(w,h)>=10
                and x>=-.25 and y>=-.25 and x+w<=page_pt[0]+.5 and y+h<=page_pt[1]+.5):
                # Inset avoids keylines even after fractional-coordinate rasterization.
                region=(ceil((x+2.35)*scale_x),ceil((y+2.35)*scale_y),
                        int((x+w-2.35)*scale_x),int((y+h-2.35)*scale_y))
                if region[2]-region[0]>=6 and region[3]-region[1]>=6:
                    tested+=1
                    spans=im.crop(region).convert('RGB').getextrema()
                    if all(stop-start<=8 for start,stop in spans):blank.append([i+1,j+1])
            x+=w
        y+=h
    return dict(tested=tested,no_visible_marks=blank)

def table_rows(frame,parts,words=None):
    """Read back each row and each numeric column of a single-line table. The header can span PDF runs."""
    if frame is None or not frame.has_table or not parts:return dict(issues=['no table text'])
    import unicodedata
    from pptx.enum.text import PP_ALIGN
    def clean(value):return ''.join(unicodedata.normalize('NFKC',str(value)).split())
    x,y=frame.left/12700,frame.top/12700
    edges=[x]
    for col in frame.table.columns:edges.append(edges[-1]+col.width/12700)
    issues=[];count=0;tested=0;reordered=[]
    for index,row in enumerate(frame.table.rows):
        line=row.height/12700
        selected=[part for part in parts if y<=part[1][1]+part[1][3]/2<y+line]
        selected.sort(key=lambda p:p[1][0])
        expected=[clean(c.text) for c in row.cells]
        text=''.join(clean(p[0]) for p in selected)
        heights=[part[1][1]+part[1][3]/2 for part in selected]
        unresolved=text!=''.join(expected)
        confirmed=set()
        if unresolved and words and all(edges[0]<=p[1][0]+p[1][2]/2<edges[-1] for p in selected):
            # A CJK font and a fallback symbol can overlap as Poppler XML runs.
            # Permit only reordering within the same cell. Retain exact signs and exponents.
            from render_check import cell_words
            for j,c in enumerate(row.cells):
                run=''.join(p[0] for p in selected if edges[j]<=p[1][0]+p[1][2]/2<edges[j+1])
                if (clean(run)!=expected[j] and Counter(''.join(run.split()))==Counter(''.join(c.text.split()))
                        and cell_words(words,frame,index,j,c.text)):
                    confirmed.add(j)
                    reordered.append([index+1,j+1])
            unresolved=not confirmed or any(j not in confirmed and ''.join(clean(p[0]) for p in selected if
                       edges[j]<=p[1][0]+p[1][2]/2<edges[j+1])!=v for j,v in enumerate(expected))
        if not selected or unresolved:
            issues.append([index+1,'row text differs or is unavailable'])
        if heights and max(heights)-min(heights)>.48*line:
            issues.append([index+1,'row is split across lines'])
        if index:
            for i,data in enumerate(expected[1:],1):
                runs=[p for p in selected if edges[i]<=p[1][0]+p[1][2]/2<edges[i+1]]
                got=''.join(clean(p[0])for p in runs)
                if got!=data and i not in confirmed:issues.append([index+1,i+1,'value or column mismatch'])
                elif runs:
                    c=row.cells[i]
                    use=c.text_frame.paragraphs[0].alignment
                    near=edges[i]+(c.margin_left or 0)/12700
                    far=edges[i+1]-(c.margin_right or 0)/12700
                    left=min(r[1][0] for r in runs)
                    right=max(r[1][0]+r[1][2] for r in runs)
                    offset=(left-near if use==PP_ALIGN.LEFT else right-far if use==PP_ALIGN.RIGHT
                            else (left+right-near-far)/2 if use==PP_ALIGN.CENTER else None)
                    if offset is not None and abs(offset)>max(4,min(9,(far-near)*.12)):
                        issues.append([index+1,i+1,'numeric alignment differs from paragraph',round(offset,2)])
                tested+=1
        y+=line
        count+=1
    report=dict(rows=count,numeric_cells=tested,issues=issues)
    if reordered:report['confirmed_order_by_cell_words']=reordered
    return report

def coverage(basis,groups,assigned):
    if not basis.get('area'):return {}
    x,y,w,h=[v*72 for v in basis['area']]
    top=[r['box'][1]*72 for r in groups if r['kind']=='citation' and r['box'][1]*72>y+.6*h]
    if top:h=min(top)-y
    if w<=0 or h<=0:return {}
    spans=[];text=[];graphics=0
    for g in groups:
        if g['kind'] in ('title','citation','other'):continue
        if g['kind'] in ('chart','image','table'):
            spans.append([v*72 for v in g['box']])
            graphics+=1
        else:
            for t,rect,pt,*_ in assigned[g['id']]:
                spans.append(rect)
                if pt>0:text.append(pt)
    intervals=merge([(max(y,b),min(y+h,b+d)) for a,b,c,d in spans if a<x+w and a+c>x])
    edges=[[y,y]]+intervals+[[y+h,y+h]]
    blanks=[b[0]-a[1] for a,b in zip(edges,edges[1:])]
    empty=sum(blanks)/h
    gap=max(blanks)/h
    flags=[]
    if not graphics and basis.get('strategy')!='native drawing' and len(text)>=3:
        if empty>.56 or gap>.29:flags.append('大段空白。核对是否能并排比较，或将读数与单位作为同一组。')
        if max(text)<1.13*median(text):flags.append('正文同级。检查是否有确实需要突出的主张或分析条件。')
    return dict(empty_height_pct=round(100*empty,1),largest_band_pct=round(100*gap,1),
        type_range_pt=[min(text),max(text)] if text else [],graphics=graphics,review=flags,
        method='Union of vertical text spans and graphic frames within the body. Intentional space is permitted.')

def chart_report(row,shape,parts,style):
    from flow import overlap
    positive=[p for t,b,p,*_ in parts if p>0]
    obj=shape['chart']
    collisions=[]
    # Compare compact text boxes only. PDF may merge an entire row of a chart data table.
    for j,(t,b,p,*_) in enumerate(parts[:250]):
        for u,r,q,*_ in parts[j+1:250]:
            if overlap(b,r)>.17*min(b[2]*b[3],r[2]*r[3]):
                collisions.append([t[:24],u[:24]])
    floor=style.get('plot_text',{}).get('minimum',14)
    table=bool(shape.get('chart_table'))
    check=dict(mode='native data table' if table else 'native chart',visible_spans=len(parts),
        min_pt=min(positive) if positive else None,median_pt=median(positive) if positive else None,
        below_goal=sum(p<floor for p in positive),goal_pt=floor,overlap_pairs=collisions[:8],
        categories=len(obj.get('categories',[])),series=len(obj.get('series',[])),
        caveat='Visible horizontal PDF spans only. A table row may be merged. Rotated or outlined text requires separate review.')
    row['plot_reading']=check
    row['visual_review']='核对图例、轴标题、单位、首尾刻度和数据标签。'
    if table:row['visual_review']+=' 逐列核实图下数据表的类别、行名、数值和色键，并核对与柱组或折线点位的对应。'
    if not positive or check['below_goal']:row['visual_review']+=' 仍有小字或文字转为轮廓，请核对局部放大图。'
    if collisions:row['visual_review']+=' 检查相邻标签是否相互遮挡。'
    return check

def picture_report(row,shape):
    row['visual_review']='原图保留。图中文字无法直接改字号，需检查图例、脚注与局部清晰度。'
    result=dict(mode='embedded image',size_pt=[round(72*v,1) for v in row['box'][2:]],text_pt=None)
    if shape is not None:
        try:
            w,h=shape.image.size
            l,t,r,b=row.get('crop') or (0,0,0,0)
            result.update(pixels=[w,h],visible_dpi=round(min(w*(1-l-r)/row['box'][2],h*(1-t-b)/row['box'][3])))
        except (ValueError,TypeError,AttributeError,OSError,ZeroDivisionError,KeyError):pass
    row['picture_reading']=result

def estimate_bands(png,width_pt):
    """Estimate repeated bands of dark ink in light-background panels, never assign a font size."""
    with Image.open(io.BytesIO(png)) as raw:
        if raw.width*raw.height>14000000:return
        im=raw.convert('L')
    im.thumbnail((980,980))
    px=im.width/width_pt
    if px<.6:return
    w,h=im.size
    light=im.histogram()
    if sum(light[206:])<.5*w*h:return
    b=im.point([int(k<143) for k in range(256)]).tobytes()
    windows=[]
    for j in range(5):
        left,right=round(j*w/5),round((j+1)*w/5)
        values=[sum(b[y*w+left:y*w+right]) for y in range(h)]
        limit=max(3,int(.025*(right-left)),sorted(values)[len(values)//5]+2)
        bands=[];start=None
        for y,val in enumerate(values+[0]):
            if val>=limit and start is None:start=y
            if val<limit and start is not None:
                ink=(y-start)/px
                if 2.4<=ink<=17.5:bands.append(round(ink,1))
                start=None
        if len(bands)>=3:windows.append(bands)
    all_rows=sorted(r for group in windows for r in group)
    if len(all_rows)>=9:return dict(samples=len(all_rows),lower_quartile_pt=all_rows[len(all_rows)//4],
        median_pt=round(median(all_rows),1),caveat='Repeated ink heights, not type sizes. Gridlines and illustrations may contaminate this estimate.')

def zoom(folder,page,sid,rect):
    exe=shutil.which('pdftoppm')
    x,y,w,h=rect
    if min(w,h)<.2:return
    dpi=max(60,min(310,round(2200/max(w,h))))
    crop=[max(0,round(x*dpi)),max(0,round(y*dpi)),max(1,round(w*dpi)),max(1,round(h*dpi))]
    if crop[2]*crop[3]>14000000:return
    args=[exe,'-f',str(page),'-l',str(page),'-singlefile','-r',str(dpi)]
    for flag,value in zip(['-x','-y','-W','-H'],crop):args.extend([flag,str(value)])
    if exe:raw=subprocess.check_output([*args,'-png',str(folder/'presentation.pdf')],timeout=30,stderr=subprocess.PIPE)
    else:
        import pdf_alt
        try:raw=pdf_alt.png(folder/'presentation.pdf',page,sample=dpi/72,rect=[v*72 for v in rect])
        except RuntimeError:return
    dest=folder/'details'
    dest.mkdir(exist_ok=True)
    img=dest/f'p{page:02}-{sid}.png'
    img.write_bytes(raw)
    return dict(path=img.relative_to(folder).as_posix(),sha256=hashlib.sha256(raw).hexdigest(),dpi=dpi),raw

def details(folder,manifest,plan):
    if not plan:return
    views=[]
    cnt=0
    for n,pg in enumerate(manifest['pages'],1):
        p=plan['pages'][n-1]
        if not p.get('detail_previews',plan.get('detail_previews',True)):continue
        basis=p.get('layout_basis',{})
        jobs=[(r,r['id'],r['box'],r['kind']) for r in pg['objects'] if r['kind'] in ('image','chart','table')]
        if basis.get('strategy')=='native drawing' and basis.get('area'):
            jobs.append((pg,'drawing',basis['area'],'drawing'))
        elif p.get('map') and not basis.get('strategy'):
            # A hand-adjusted map may no longer have its original solver metadata.
            scene=[d['box'] for d in p['map'].values() if d.get('box') and d.get('scene_scale')]
            if len(scene)>=4:
                x=min(b[0] for b in scene);y=min(b[1] for b in scene)
                w=max(b[0]+b[2] for b in scene)-x;h=max(b[1]+b[3] for b in scene)-y
                if w>0 and h>0:jobs.append((pg,'drawing',[x,y,w,h],'drawing'))
        for r,sid,region,kind in jobs:
            if cnt>=plan.get('detail_limit',36):
                manifest['detail_limit_reached']=True
                break
            try:
                data=zoom(folder,n,sid,region)
                if not data:continue
                ref,raw=data
                r['detail']=ref
                if kind=='image':
                    estimate=estimate_bands(raw,72*region[2])
                    if estimate:
                        r['picture_reading']['ink_bands']=estimate
                        if estimate['median_pt']<10:
                            r['visual_review']+=' 重复墨迹偏小。放大检查图例、单位与注释，不能据此推定字体磅值。'
                views.append((n,sid,kind,Path(ref['path']).name,r))
                cnt+=1
            except (OSError,ValueError,subprocess.SubprocessError,Image.DecompressionBombError) as exc:
                r['detail_error']=str(exc)[:130]
    if not views:return
    body=[]
    title={'image':'原图','chart':'原生图表','drawing':'组合图形','table':'原生表格'}
    for n,sid,kind,f,obj in views:
        info=[]
        if kind=='image':
            s=obj['picture_reading']
            if 'pixels' in s:info.append('%s × %s 像素，显示约 %s dpi'%(*s['pixels'],s['visible_dpi']))
            info.append('放大用于辨认，细节受原始像素限制')
        if kind=='chart':
            s=obj['plot_reading']
            if s['min_pt']:info.append('横排最低 %g 磅'%s['min_pt'])
            if s.get('rotated'):info.append('旋转文字最低约 %g 磅'%s['rotated_min_pt'])
            if 'table_check' in s:info.append('需核对图内数据表' if s['table_check'] else '已核对图内数据表的类别、行名和值')
            if 'column_check' in s:info.append('需核对柱内读数' if s['column_check'] else '已按横轴位置与系列顺序核对柱内数字')
        if kind=='table' and obj.get('points'):info.append('可提取横排最低 %g 磅'%min(obj['points']))
        body.append('<section><h2>第 %s 页 · %s · 对象 %s</h2><p>%s</p>'%(
            n,title[kind],html.escape(str(sid)),html.escape('　'.join(info)))+
            '<nav><button data-scale="1" aria-pressed="true">全图</button> <button data-scale="1.6">1.6 倍</button> '
            '<button data-scale="2.3">2.3 倍</button> <button data-cx="0">左侧</button> '
            '<button data-cx="0.5">中间</button> <button data-cx="1">右侧</button> '
            '<a href="%s">查看原始导出尺寸</a></nav><div tabindex="0" aria-label="可滚动的图表细节">'%f+
            '<img loading="lazy" src="%s" alt="第 %s 页%s局部"></div></section>'%(f,n,title[kind]))
    markup="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>图表核对</title><style>*{box-sizing:border-box}body{font:16px/1.5 system-ui,sans-serif;background:#eef3f4;color:#15313b;margin:auto;max-width:1220px;padding:1em}
h1{font-size:25px;margin:5px 0}h2{font-size:18px;margin:6px 0}p{margin:0;color:#3f595f}section{margin:24px 0 38px}
nav{position:sticky;top:0;background:#eef3f4;padding:9px 0;z-index:1}div{overflow:auto;background:white;max-height:74vh}
img{width:100%;display:block;cursor:zoom-in}button,a{font:inherit;font-size:14px;line-height:1.5}
a{color:#115569;margin-left:8px}button{padding:6px 12px;margin:2px;border:1px solid #71878d;border-radius:5px;color:#123a45;background:white;cursor:pointer}
button:hover,button[aria-pressed=true]{background:#154855;color:white}button:focus-visible,div:focus-visible{outline:3px solid #8b4612}</style>
<h1>图表核对</h1>按实际导出的 PDF 定位。点击细节可放大到 3 倍，再点回到全图。用方向键或滚动条查看其他区域。
<main>""" + ''.join(body) + """</main><script>
for (const section of document.querySelectorAll('section')){
  const pane=section.querySelector('div'),img=pane.firstElementChild
  const buttons=section.querySelectorAll('button')
  let scale=1
  function set(f,cx,cy,active){
    scale=f
    img.style.width=(f*100)+'%'
    img.style.cursor=f===1?'zoom-in':'zoom-out'
    pane.scrollLeft=cx*img.clientWidth-pane.clientWidth/2
    pane.scrollTop=cy*img.clientHeight-pane.clientHeight/2
    buttons.forEach(b=>b.setAttribute('aria-pressed',b===active))
  }
  for(const b of buttons)b.onclick=()=>{
    const x=(pane.scrollLeft+pane.clientWidth/2)/(img.clientWidth||1)
    const y=(pane.scrollTop+pane.clientHeight/2)/(img.clientHeight||1)
    if(b.dataset.cx!==undefined)set(3,Number(b.dataset.cx),.5,b)
    else set(Number(b.dataset.scale),x,y,b)
  }
  img.onclick=e=>set(scale===1?3:1,e.offsetX/img.clientWidth,e.offsetY/img.clientHeight,scale===1?null:buttons[0])
}
</script></html>"""
    (folder/'details'/'index.html').write_text(markup,encoding='utf8')
    manifest['detail_index']='details/index.html'
