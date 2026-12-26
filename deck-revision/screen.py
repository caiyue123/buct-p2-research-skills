"""Review prompts from actual rendered lines. Never sign off visuals from text extraction."""
import re,statistics,subprocess,shutil
from pathlib import Path
from deck import norm,load,save,pace_message
from anchors import bbox_xml

def get_lines(xml):
    result=[]
    for line in xml.findall(".//{*}line"):
        words=[(w.text or "") for w in line.findall(".//{*}word")]
        if not any(w.strip() for w in words):continue
        x,y,r,b=(float(line.get(v)) for v in ('xMin','yMin','xMax','yMax'))
        result.append((x,y,r,b," ".join(words)))
    return result

def shape_lines(obj,xml,canvas):
    if xml is None or not obj.get('box'):return []
    w,h=float(xml.get('width'))/canvas[0],float(xml.get('height'))/canvas[1]
    x,y,a,b=obj['box']
    inside=[r for r in get_lines(xml) if x*w-1<=(r[0]+r[2])*.5<=(x+a)*w+1 and
            y*h-1<=(r[1]+r[3])*.5<=(y+b)*h+1]
    return sorted(inside,key=lambda z:(z[1],z[0]))

def phrase_alerts(paragraph,lines):
    """Do not flag deliberately short paragraphs as reflow. Both lines must belong to the same paragraph."""
    target=norm(paragraph)
    for a,b in zip(lines,lines[1:]):
        left,right=norm(a[-1]),norm(b[-1])
        if not left or not right or left+right not in target or b[1]-a[1]<(a[3]-a[1])*.45:continue
        if re.search(r'\d$',left) and re.match(r'(?:[.．]\d|\d|[%％‰℃°±]|个?百分点|毫秒|千米|平方|(?:[kKMGTmcdunµμhp]?(?:Jy|Hz|Pa|W|V|A|N|J|s|m|g|t|K|mol|eV|L|F)|ppm|ppb|pp|dB|kWh|px|fps|σ)(?![a-zA-Z]))',right):
            yield ('number_or_unit_split',left[-18:]+' / '+right[:16])
        elif len(left)>5 and target.endswith(right) and len(right.strip("。！？,.，、；:：)）%"))<=2:
            yield ('short_wrapped_last_line',left[-18:]+' / '+right)
        elif re.match(r'^[，。；、！？）\],.:;!)]',right):
            yield ('punctuation_at_line_start',left[-12:]+' / '+right[:12])

def table_alerts(obj,lines):
    # Search near-vertical continuations. Other columns may sit between two fragments in reading order.
    for i,a in enumerate(lines):
        h=a[3]-a[1]
        if h<=0:continue
        for b in lines[i+1:]:
            if b[1]-a[1]>2.15*h:break
            if min(abs(b[0]-a[0]),abs((b[0]+b[2]-a[0]-a[2])/2))>max(4,.30*h):continue
            joined=norm(a[-1]+b[-1])
            if len(joined)<3:continue
            for r,row in enumerate(obj["table"]):
                for c,val in enumerate(row):
                    if joined!=norm(val):continue
                    for tag,text in phrase_alerts(val,[a,b]):
                        yield tag,dict(cell=[r,c],split=text)

def linked_readings(obj,lines):
    """Check the actual text and horizontal order of both rows beneath an interval plot."""
    if not obj.get('interval_hint',{}).get('labels_under'):return
    pairs=[s.rsplit('\n',1) for s in obj['chart']['categories']]
    if not pairs or not all(len(x)==2 for x in pairs):
        yield 'linked_categories_changed',obj['chart']['categories']
        return
    group_y=[]
    for j in (0,1):
        last=-1
        for i,pair in enumerate(pairs):
            candidates=[((l+r)/2,t) for l,t,r,b,txt in lines
                        if norm(txt).replace("−","-")==norm(pair[j]).replace("−","-") and (l+r)/2>last+.5]
            if not candidates:
                yield 'verify_linked_label_in_chart',dict(index=i,label=pair[j])
                if j==0:group_y.append(None)
                continue
            last,top=min(candidates)
            if j==0:group_y.append((last,top))
            elif group_y[i] and (top<=group_y[i][1] or abs(last-group_y[i][0])>11):
                yield 'verify_point_label_alignment',dict(index=i,group=pair[0],reading=pair[1])

def diagram_quality(plate,base):
    """Estimate visible label sizes by projection, in slide points. Absence of text is inconclusive."""
    f=plate["figure"]
    w,h=plate['frame'][2:]
    scale=min(w*72/f['clip_pt'][2],h*72/f['clip_pt'][3])
    x,y,a,b=f['clip_pt']
    result=dict(figure=f['figure_id'],retained=f['retain'],factor=round(scale,2),
                label_check=f.get('labels_by','text'),crop_renderer=f.get('crop_renderer','poppler'))
    if f.get("labels_by")=="visual":return result
    try:
        from anchors import words
        labels=words(base/f['file'],f['page'],[x,y,x+a,y+b])
        hts=sorted(t.height*scale for t in labels if len(t.text)>1 and t.height>1)
        if hts:
            result['median_glyph_box_pt']=round(statistics.median(hts),1)
            result["small_label_pt"]=round(hts[max(0,int(.1*len(hts))-1)],1)
    except (OSError,ValueError,KeyError):
        pass
    return result

def directions(slide,width):
    """Conservative review hint for explicit left/right references, never a layout constraint."""
    if not width:return []
    warnings=[]
    kinds={'chart':[],'table':[],'picture':[]}
    for sh in slide.get('shapes',[]):
        box=sh.get('box')
        kind='table' if sh.get('table') else 'chart' if sh.get('chart') else 'picture' if sh.get('image') else ''
        if kind and box and box[2]>.095*width:
            left,w=box[0]/width,box[2]/width
            side='left' if left+w<.65 and left+w/2<.43 else 'right' if left>.35 and left+w/2>.57 else 'both'
            kinds[kind].append((side,sh.get('id')))
    notes=slide.get('notes','')
    cue=re.compile(r'([左右])(?:手边|侧|边)?的?(表格|表(?!示|面|达)|图表|曲线图|折线图|柱状图|图(?!例|注)|照片)'
        r'|\b(left|right)(?:-hand)?\s+(chart|graph|table|figure|image|photo|plot)\b'
        r'|\b(chart|graph|table|figure|image|photo|plot)\s+on\s+the\s+(left|right)\b',re.I)
    for m in cue.finditer(notes):
        prefix=notes[:m.start()]
        if re.search(r'上页|上一页|下页|下一页|前页|previous slide|next slide',prefix[-16:],re.I):continue
        target=(m[1] or m[3] or m[6]).lower()
        direction='left' if target in ('left','左') else 'right'
        term=(m[2] or m[4] or m[5]).lower()
        if term in ('table','表','表格'):objects=kinds['table']
        elif term in ('photo','image','照片'):objects=kinds['picture']
        else:objects=kinds['picture']+kinds['chart']
        if not objects or any(side in (direction,'both') for side,_ in objects):continue
        warnings.append(dict(cue=m[0],context=notes[max(m.start()-10,0):m.end()+12],
            objects=[s for _,s in objects],verify='核对是否指图内分栏或其他页面。未获授权的备注保持原文。'))
    return warnings[:4]

def scan(page,slide,xml,canvas,figures,base):
    prompts=[]
    def warn(tag,obj,text):
        item=dict(check=tag,object=obj,detail=text)
        if item not in prompts:prompts.append(item)
    for detail in directions(slide,canvas[0] if canvas else None):warn('verify_pointing_direction','notes',detail)
    if xml is None:warn('no_pdf_boxes',None,'inspect the rendered slide manually')
    title=""
    objects=[]
    for s in slide['shapes']:
        content=s.get('text','').strip()
        if content and (s.get('placeholder','').startswith(('TITLE ','CENTER_TITLE ')) or not title):
            title=content
        obj=s['id']
        if content and s.get("box") and xml is not None:
            lines=shape_lines(s,xml,canvas)
            runs=[t[-1] for t in lines]
            native=[p for p in content.splitlines() if p.strip()]
            # Bounding-box matching never overrides a missing required term.
            for line in native:
                for tag,piece in phrase_alerts(line,lines):warn(tag,obj,piece)
            if not runs or any(norm(p) not in norm("".join(runs)) for p in native):
                warn("verify_text_in_its_box",obj,content[:65])
            if len(norm(content))>10 and any(t[3]-t[1]<9.5 for t in lines):
                warn("small_rendered_text",obj,content[:44])
            objects.append(dict(id=obj,lines=runs))
        if s.get("table"):
            for code,detail in table_alerts(s,shape_lines(s,xml,canvas)):warn(code,obj,detail)
            dense=[t for row in s['table'] for t in row if len(norm(t))>32]
            if dense:warn('dense_table_cell',obj,dense[0][:50])
        if s.get('chart'):
            for code,detail in linked_readings(s,shape_lines(s,xml,canvas)):warn(code,obj,detail)
            if not s.get('axis_label'):warn("state_chart_unit_or_metric",obj,'see axis, caption or explicit dimensionless scale')
            if len(s['chart']['categories'])>10:warn("many_categories",obj,"check tick visibility at presentation size")
    if re.fullmatch(r'(研究|主要|实验|分析|结果与)?(结果|结论|讨论|结果分析|方法|背景|研究进展)|results?( and discussion)?|conclusions?|discussion',norm(title),re.I):
        warn("topic_heading",None,"if free to edit, give the finding and scope")
    if re.search(r'最[佳优快慢大小好差高低强]|唯一|一贯|始终|所有|\bbest\b|\balways\b|\bonly\b',title,re.I):
        warn("scope_of_comparison",None,"check other tables, ties and exceptions; specify the tested range, population and protocol")
    if len(norm(title))>10 and norm(title) in norm(slide['notes']) and len(norm(slide["notes"]))<1.5*len(norm(title)):
        warn("notes_restate_title",None,"say where to look and what the comparison means")
    for q in page['sources']:
        if re.search(r"(?:[¼½¾]\s*\d|\d[;:]\d{3}(?!\d)|\ufffd)",str(q.get('quote',''))):
            warn("inspect_original_symbols",q.get('page'),"check signs, fractions and separators in the actual PDF")
    for context in page.get('comparability',[]):
        if context.get("studies"):
            warn("separate_study_columns",None,dict(fields=context.get("differing_fields",[]),
                 checked_pdf_pairs=list(context.get('pdf_cells',{}))))
    if len({s['file'] for s in page['sources']})>1:
        warn("different_papers",None,"confirm denominators, populations, scores and baselines before ranking")
    from chart_check import check_pdf
    for ident,missing in check_pdf(page,slide,xml,canvas):warn("check_missing_labels_in_chart",ident,missing)
    image_checks=[]
    for f in figures:
        if f['slide']!=slide['page']:continue
        info=diagram_quality(f,base)
        image_checks.append(info)
        if info.get("small_label_pt",0)<10:warn("inspect_figure_labels",f['id'],info)
    return dict(slide=slide['page'],title=title,rendered_text=objects,figures=image_checks,review=prompts)

def report(folder,results,mapping,review):
    flags=load(folder/'bounds.json').get("review",[]) if (folder/'bounds.json').exists() else []
    text=[]
    for item,page,pace in zip(results,mapping,review['pacing']):
        for flag in flags:
            if flag['page']==item['slide']:item['review'].append(dict(check="office_bounds",object=flag['shape'],detail=flag))
        page['screen_review']=dict(title=item['title'],figures=item['figures'],review=item['review'])
        text.append(f"p{item['slide']}  {item['title']}   ({pace['approx_speech_seconds']} / {page['seconds']} s)")
        advice=pace_message(pace) if 'limited_room' in pace else ('Check pace.' if pace['review_timing'] else '')
        if advice:text.append('  '+advice+' Estimates only.')
        for v in item['review']:text.append(f"  {v['check']}  {v['object']}  {v['detail']}")
    save(folder/'screen.json',results)
    (folder/'screen.txt').write_text('\n'.join(text)+'\n','utf8')
    return sum(len(item["review"]) for item in results)
