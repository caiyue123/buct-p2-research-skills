"""Read-only rehearsal of a resolved plan. No speech synthesis or changes to the delivered notes."""
import math,re
from deck import ensure

def number(value,zero=False):
    ensure(type(value) in (int,float,str),"give finite durations or rates in numbers")
    try:v=float(value)
    except (TypeError,ValueError,OverflowError):v=float('nan')
    ensure(math.isfinite(v) and (v>=0 if zero else v>0),"expected a finite positive rate or time")
    return v

def durations(values,n):
    """Use a dash for an untimed page. Input readings include all pauses and gestures."""
    if values is None:return [None]*n
    ensure(isinstance(values,(list,tuple)) and len(values)==n,"give one elapsed time per slide, using - for missing pages")
    return [None if a=="-" else number(a) for a in values]

def estimate(text,budget,visual,elapsed=None,cpm=210,wpm=135,pause=None):
    budget=number(budget)
    ensure(isinstance(text,str),"read native text or a saved note")
    cpm,wpm=number(cpm),number(wpm)
    hold=number(pause,True) if pause is not None else min(4. if visual else 3.,budget*.15)
    # Report a transparent scenario, not a calibrated transcript or a hard limit.
    from spoken_readings import spoken_length
    cjk,latin=spoken_length(text)
    review=bool(re.search(r'\d|[%±×÷≤≥σμ]|[A-Z]{2,}|[a-z][A-Z]',text))
    assumed=60*(cjk/cpm+latin/wpm)+hold
    use=number(elapsed) if elapsed is not None else assumed
    ensure(math.isfinite(assumed),"check the rates and duration")
    margin=round(budget-use,2)
    return dict(seconds=round(use,2),measured=elapsed is not None,budget=budget,
                margin=margin,over=margin<0,pause=round(hold,2) if elapsed is None else 0.,
                contains_technical_tokens=review,unmodelled=not (cjk or latin))

def plain(v,n=59):
    txt=" ".join(str(v).split())
    return txt if len(txt)<=n else txt[:n-1]+'…'

def table_walk(item):
    """Read one row in context. A baseline can legitimately be the subject. Ask, never relabel."""
    rows=item.get("rows")
    if not isinstance(rows,list) or len(rows)<2 or not isinstance(rows[0],list) or len(rows[0])<2:return []
    head=rows[0]
    usable=[i for i,r in enumerate(rows) if i and isinstance(r,list) and len(r)==len(head)
            and any(plain(x) for x in r[1:])]
    if not usable:return []
    def valid(m):
        return (isinstance(m,(list,tuple)) and len(m)>=2 and type(m[0])==type(m[1])==int
                and m[0] in usable and 0<=m[1]<len(head))
    marks=[m[:2] for m in item.get('highlights',[]) if valid(m)]
    target=item.get('focus')
    if valid(target):marks.insert(0,target[:2])
    focus=item.get('focus_row')
    if type(focus)!=int or focus not in usable:
        marked=[m[0] for m in marks]
        focus=target[0] if valid(target) else max(marked,key=marked.count) if marked else usable[0]
    row=rows[focus]
    cells={i:(plain(a,24),plain(b,30)) for i,(a,b) in enumerate(zip(head,row)) if plain(a) and plain(b)}
    if not cells:return []
    priority=[0]+[c for r,c in marks if r==focus]+list(cells)
    chosen=sorted(list(dict.fromkeys(c for c in priority if c in cells))[:4])
    msg=[f"横读第 {focus+1} 行  "+"  |  ".join(f"{cells[c][0]} → {cells[c][1]}" for c in chosen)
         +("  …（节选）" if len(cells)>4 else "")]
    if re.search(r'对手|参照|基准|对照|比较对象|opponent|baseline|comparator|reference group',str(head[0]),re.I):
        msg.append("列头指向对照方。若数值属于被测版本，用版本作列头，另列对手，结果行写出读数归属。")
    elif len({a for a,_ in cells.values()})<len(cells):
        msg.append("有同名列。用完整列头区分条件，或核对多层表头。")
    return msg

def walk(page,original=None):
    items=page.get("items") or []
    visible=original.get("shapes",[]) if original else items
    seen=any(a.get("kind") in ("table","chart","image","paper_figure") or
             'PICTURE' in str(a.get('type','')) or any(a.get(k) for k in ("chart","table","picture","image")) for a in visible if isinstance(a,dict))
    lines=[]
    for item in items:
        if item.get("kind")=="table":lines+=table_walk(item)
    if original and not lines:
        for shape in visible:
            if shape.get('table'):
                lines+=['原稿，需和修改对照  '+s for s in table_walk({'rows':shape['table']})]
    title=next((item.get('text') for item in items if item.get('headline')),None)
    if not title:title=page.get('claim','')
    return plain(title),seen,lines

def explain(pages,prior,elapsed=None,cpm=210,wpm=135,pause=None):
    measured=durations(elapsed,len(pages))
    results=[]
    print(f"试讲安排  中文 {number(cpm):g} 字/分，英文 {number(wpm):g} 词/分。实记时长须含停顿，原稿保持不变。")
    for i,(page,actual) in enumerate(zip(pages,measured),1):
        prev=prior[i-1] if prior is not None else None
        kept=prev is not None and "notes" not in page
        text=prev["notes"] if kept else page.get("notes","")
        title,vis,lines=walk(page,prev)
        r=estimate(text,page["seconds"],vis,actual,cpm,wpm,pause)
        r.update(slide=i,retained_notes=kept)
        results.append(r)
        source='实记' if r['measured'] else f"试算含 {r['pause']:g} 秒停顿"
        difference=("超出" if r['over'] else "余")+f" {abs(r['margin']):g} 秒"
        print(f"p{i}  {title}  |  {source} {r['seconds']:g}/{r['budget']:g} 秒，{difference}")
        if r["over"]:
            print("  保留未获准修改的讲稿，另备短讲法。" if kept else "  先删重复读数，保留比较对象、必要条件和例外。")
        if not text.strip():print("  没有讲稿，确认本页的备注要求。")
        elif not r["measured"] and r["seconds"]<.55*r["budget"]:print("  估时较短，确认已交代方法、限制和必要过渡。")
        elif not r['measured'] and (r['contains_technical_tokens'] or r['unmodelled']):
            print("  数字、符号、缩写或其他语言可能误估，请照读并计时。")
        for msg in lines[:4]:print("  "+msg)
        from table_checks import rehearsal
        for section,msg in rehearsal(page,text,prev):
            print('  '+section+'与表格，'+msg)
    total=sum(x['seconds'] for x in results)
    assigned=sum(x["budget"] for x in results)
    kind="实记" if all(x['measured'] for x in results) else ("混合" if any(x['measured'] for x in results) else "试算")
    print(f"{kind}合计 {total:.2f}/{assigned:g} 秒。逐页核对超时。连读标题，检查开头的判断是否在结尾得到有条件的回答。")
    return results
