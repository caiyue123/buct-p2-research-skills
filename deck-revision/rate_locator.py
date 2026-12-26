"""Find possible native cells for percentages spoken in free prose. No inferred approval or automatic correction."""
from collections import defaultdict
from decimal import Decimal
import argparse,hashlib,json,re
from pathlib import Path
from table_checks import rate_cells,label
from spoken_readings import links,whole,DIGITS

MAX_SHOWN=6
MAX_PAIRS=128
PPOINT=r'(?:个?百分点|percentage\s+points?|p\.?p\.?)'

def integer_words(n):
    """One standard reading of a short unsigned integer. No loose, date or range parsing."""
    if n<=100:return whole(n)
    power=100 if n<1000 else 1000
    a,b=divmod(n,power)
    first=DIGITS[a]+('百' if power==100 else '千')
    if not b:return first
    return first+('零' if b<power//10 else '')+('一' if 10<=b<20 else '')+integer_words(b)

def labels(c):
    return [c['row'],c['column'],*[s['text'] for s in c.get('side',[])]]

def row_cues(cells):
    """Collect labels already in the table. Matching a label only changes presentation order."""
    cues={}
    for c in cells:
        for s in labels(c):
            if s in cues:continue
            if re.fullmatch(r'[1-9][0-9]{1,3}',s):
                forms=[s,integer_words(int(s))]
            elif 2<=len(s)<=50 and re.search(r'[\u3400-\u9fffA-Za-z]',s) and not re.fullmatch(PPOINT,s,re.I):forms=[s]
            else:continue
            cues[s]=forms
    return cues

def in_context(cue,text):
    if re.fullmatch(r'[0-9零一二三四五六七八九十百千]+',cue):
        chars='0-9零〇一二两三四五六七八九十百千万亿点.'
        return bool(re.search(fr'(?<!百分之)(?<![{chars}])'+re.escape(cue)+fr'(?![{chars}]|\s*(?:%|％|个?百分点))',text))
    return cue in text

def cells_for(shapes):
    """Accept percent cells and explicit point units; ignore uncertainty, bare fractions and non-rate columns."""
    cells=[]
    native={s['id']:s['table'] for s in shapes if s.get('table')}
    def attach(c):
        rows=native[c['object']]
        r,j=c['r'],c['c']
        c['text']=str(rows[r][j])
        c['header']=str(rows[0][0])
        # Disagreeing row/column units require a human reading of the original table.
        units=(label(c['row']),label(c['column']),label(c['text']))
        if c['unit']=='pp' and any('%' in s for s in units):return
        if c['unit']=='%' and any(re.search(r'(?:百分点|percentage\s+points?|\bp\.?p\b)',s,re.I) for s in units):return
        cells.append(c)
    for c in rate_cells(shapes):
        attach(dict(c,unit='%'))
    # A point can be a printed result or a signed offset. Preserve the printed sign.
    for obj,rows in native.items():
        for r,row in enumerate(rows[1:],1):
            if not row or len(row)!=len(rows[0]) or not label(row[0]):continue
            for j,v in enumerate(row[1:],1):
                h=label(rows[0][j])
                m=re.fullmatch(r'([+\-−]?[0-9]{1,3}(?:\.[0-9]{1,12})?)\s*('+PPOINT+r')?',label(v),re.I)
                if not h or not m:continue
                if not m[2] and not any(re.search(r'(?:^|[(\[\s])'+PPOINT+r'\s*[\])]?\s*$',s,re.I) for s in (h,label(row[0]))):continue
                point=m[1].replace('−','-')
                if abs(Decimal(point))<=100:
                    attach(dict(object=obj,r=r,c=j,row=label(row[0]),column=h,rate=point,unit='pp'))
    # Include short preceding fields so two rows labelled with the same model remain distinguishable.
    limit={}
    for c in cells:
        key=c['object'],c['r']
        limit[key]=min(c['c'],limit.get(key,c['c']))
    for c in cells:
        table=native[c['object']]
        r=c['r']
        c['side']=[dict(c=j,heading=label(table[0][j]),text=label(table[r][j]))
                    for j in range(1,min(limit[c['object'],r],4))
                    if 0<len(label(table[r][j]))<=30 and label(table[0][j])]
    return cells

def candidates(slide):
    """A direct cell or an arithmetic pair in the same row or column. A shared number cannot identify a study."""
    shapes=slide.get('shapes',[])
    if not any(s.get('table') for s in shapes):return []
    cells=cells_for(shapes)
    if not cells:return []
    notes=slide.get('notes','')
    readings=links(dict(claim='',sources=[]),dict(notes=notes,shapes=[dict(id=s['id'],table=s['table']) for s in shapes if s.get('table')]))
    if not readings:return []
    direct=defaultdict(list)
    groups=defaultdict(lambda:defaultdict(list))
    for c in cells:
        n=Decimal(c['rate'])
        direct[c['unit'],n].append(c)
        if c['unit']=='%':
            for k in ('r','c'):groups[c['object'],k,c[k]][n].append(c)
    cues=row_cues(cells)
    def pairs(gap):
        for (_,k,_),values in groups.items():
            for lower,entries in values.items():
                upper=lower+gap
                for a in entries:
                    for b in values.get(upper,()):
                        if not gap and (a['r'],a['c'])>=(b['r'],b['c']):continue
                        yield ('row' if k=='r' else 'column',[a,b])
    result=[]
    for item in readings:
        value=Decimal(item['number'])
        field=item['unit']
        pos=item['start']
        # A percent with ± is never reduced to its central value here.
        if item['written_pm'] is not None or len(item['number'])>18:continue
        if re.match(r'\s*(?:[%％]|个?百分点|±|\+/-)',notes[pos+len(item['phrase']):]):continue
        # Do not silently treat an uncertainty half-width as a free-standing difference.
        if field=='pp' and ((item.get('possible_half_width') and item.get('review')=='check_uncertainty')
                or re.search(r'(?:不确定性|不确定度|误差半宽|误差范围|半宽|uncertainty|half.width|±)\s*(?:为|是|约|有|of|is)?\s*$',notes[max(0,pos-24):pos],re.I)):continue
        context=notes[max(0,pos-112):pos]+notes[pos+len(item['phrase']):pos+len(item['phrase'])+20]
        found={s for s,forms in cues.items() if any(in_context(w,context) for w in forms)}
        options=[]
        def add(mode,refs):
            hints=list(dict.fromkeys(s for c in refs for s in labels(c) if s in found))
            options.append(dict(mode=mode,cells=refs,nearby=hints))
        for c in direct.get((field,value),[])[:MAX_PAIRS+1]:add('cell',[c])
        if field=='pp' and len(options)<=MAX_PAIRS:
            for mode,refs in pairs(abs(value)):
                add(mode,refs)
                if len(options)>MAX_PAIRS:break
        options.sort(key=lambda r:(-len(r['nearby']),r['mode']!='cell'))
        num=len(options)
        result.append(dict(phrase=item['phrase'],start=pos,number=item['number'],unit=field,
                  match=('none' if not num else 'single' if num==1 else 'multiple'),shown=options[:MAX_SHOWN],
                  more=num>MAX_SHOWN,examined=min(num,MAX_PAIRS),capped=num>MAX_PAIRS))
    return result

def place(c):
    side=''.join('，'+r['heading']+' '+r['text'] for r in c.get('side',[]))
    return f"表 {c['object']} R{c['r']+1}C{c['c']+1}（{c['row']}{side}，{c['column']}）{c['text']}"

def lines(page,entries):
    for e in entries:
        intro={'none':'本页原生表未找到候选','single':'一个候选','multiple':'多处可能，逐项核对'}[e['match']]
        yield f"第 {page} 页　「{e['phrase']}」　{intro}"
        for row in e['shown']:
            c=row['cells']
            hint='　邻近文字提到 '+ '、'.join(row['nearby']) if row['nearby'] else ''
            if len(c)==1:yield '  '+place(c[0])+hint
            else:
                axis='同一行' if row['mode']=='row' else '同一列'
                yield '  '+axis+'的绝对差　'+place(c[0])+' 与 '+place(c[1])+hint
        if e['more']:yield '  只列部分候选，请展开原表。'

INTRO='以下位置只供回查。R、C 从 1 起含表头。按原论文核对条件、方向、指标和分母。未命中不代表错误。'
def summary(pages):
    result=[INTRO]
    for n,rows in pages:result.extend(lines(n,rows))
    if len(result)==1:result.append('所选页未同时识别出原生百分率表和可定位的口述比例。请按原图表人工核对。')
    return '\n'.join(result)+'\n'

def standalone(path,selection=None,main_only=False):
    from pptx import Presentation
    deck=Presentation(str(path))
    if selection and not all(1<=i<=len(deck.slides) for i in selection):raise ValueError('requested slide out of range')
    results=[]
    for n,slide in enumerate(deck.slides,1):
        if selection and n not in selection:continue
        shapes=[dict(id=s.shape_id,table=[[c.text for c in row.cells] for row in s.table.rows]) for s in slide.shapes if s.has_table]
        frame=slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        notes=frame.text if frame is not None else ''
        selected='全栏备注'
        if main_only:
            from notes_sections import select
            notes,selected=select(notes)
        slide_data=dict(shapes=shapes,notes=notes)
        results.append(dict(slide=n,range=selected,rate_candidates=candidates(slide_data)))
    return dict(pptx_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),notice=INTRO,pages=results)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('presentation',type=Path)
    ap.add_argument('--slide',type=int,action='append',help='One-based page number. Repeat to inspect several pages.')
    ap.add_argument('--json',action='store_true')
    ap.add_argument('--main-only',action='store_true',help='Only the clearly labeled main talk. Offsets refer to the selected text.')
    args=ap.parse_args()
    d=standalone(args.presentation,args.slide,args.main_only)
    if args.json:print(json.dumps(d,ensure_ascii=False,indent=2))
    else:
        if args.main_only:
            for p in d['pages']:print('第',p['slide'],'页',p['range'])
        print(summary((p['slide'],p['rate_candidates']) for p in d['pages']),end='')
