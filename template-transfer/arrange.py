"""Content-dependent layouts for native text, tables and figures. Coordinates in inches."""
from itertools import chain
from functools import lru_cache
from math import ceil,floor
import re,unicodedata
import flow,theme,typography
from slide_guard import fit_region
from pptx.util import Inches

def role(s):return s.get('placeholder','').split(' ')[0]
def kind(s):
    for k in ('table','chart','image'):
        if k in s:return k
    return 'text'
def live(slot):
    return slot.get('box') and min(slot['box'][2:])>0 and role(slot) not in ('DATE','HEADER','FOOTER','SLIDE_NUMBER')
def rounded(box):return [round(t,5) for t in box]
def bounds(r):return r[0]+r[2],r[1]+r[3]
@lru_cache(maxsize=8192)
def tokens(text):
    return tuple((t,sum(1.02 if unicodedata.east_asian_width(c) in ('W','F') else
            .31 if c in " .,;:ilI|'!·" else .87 if c in 'MW@→≤≥' else .675 if c.isupper()
            else .59 if c.isdigit() else .555 for c in t)) for t in re.findall(r"[a-zA-Z0-9_./%±−+\-]+|.",text))
@lru_cache(maxsize=4096)
def mixed_span(text):
    """Fallback width in em for a bold Latin number or abbreviation next to CJK."""
    if not re.search(r'[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7a3]',text):return 0.
    if not re.search('[A-Za-z0-9]',text) or re.search(r'[\t\r\n\v]',text):return 0.
    # Font fallback can insert quarter-em gaps even around an existing space.
    span=0.;previous=None
    for c in text:
        east=unicodedata.east_asian_width(c) in ('W','F')
        span+=(1 if east else .70 if c.isdigit() else .36 if c in " .,;:ilI|'!·" else
               .97 if c in 'MW@' else .79 if c.isupper() else .62)
        if c.isalnum():
            if previous is not None and previous!=east:span+=.25
            previous=east
    return span

@lru_cache(maxsize=32000)
def wraps(text,width,pt):
    """Allow Latin word breaks only at boundaries. Keep short mixed scientific labels together."""
    room=max(.5,(width*72-4)/(pt*1.075))
    count=0
    for line in text.splitlines() or ['']:
        count+=1
        used=0
        for t,delta in tokens(line):
            if used and used+delta>room:
                count+=1
                used=0
                if t.isspace():continue
            if delta>room:
                count+=ceil(delta/room)-1
                delta=delta%room
            used+=delta
    return count
def required(s,w,pt):
    return (wraps(s,round(w,3),pt)*pt*1.34+2.2)/72
def avoid_punctuation(t,w,pt,minimum):
    """Keep a closing mark at a likely wrap with its preceding clause."""
    if not re.search(r'[\u4e00-\u9fff]',t):return pt
    cap=w*72-2
    for text in t.splitlines():
        for end in re.finditer(r'[，。、；：？！）】”]',text):
            length=sum(u for _,u in tokens(text[:end.start()]))
            if length<6:continue
            if cap-1.05*pt<length*pt<cap+.46*pt:
                fit=floor(cap/(length+1.04))
                if max(minimum,pt-3)<=fit<pt:pt=fit
    return pt

def title_dest(head,box,slot,prof,page):
    x,y,w,h=box
    text=head['text']
    base=min(34,max(26,round(w*2.85+3)))
    lo=page.get('title_min',19)
    opts=[pt for pt in range(base,lo-1,-1) if required(text,w,pt)<=h+.035]
    if not opts and not slot:
        h=max(h,required(text,w,lo))
        opts=[lo]
    if not opts:return None
    chosen=max(opts)
    if wraps(text,round(w,3),chosen)>1:
        one=[n for n in opts if wraps(text,round(w,3),n)==1]
        if one and max(one)>=chosen*.76:chosen=max(one)
    chosen=avoid_punctuation(text,w,chosen,lo)
    out=dict(style_role='title',bold=True,pt=chosen)
    if wraps(text,w,chosen)>1 and len(text)<46 and '\n' not in text:
        # Reserve a breath after a clause, especially in short, narrow title placeholders.
        widths=[sum(v for _,v in tokens(text[:m.end()])) for m in re.finditer(r'[，。！？：,]',text)]
        for start in widths:
            measure=(start*chosen+chosen*.45+2)/72
            balanced=False
            if (slot and w<=7.4 and h>=.9 and re.search(r'[A-Za-z0-9]',text)
                and re.search(r'[，。！？：]',text)):
                # Estimate each clause separately. Leave script-change room, without adding a break.
                rest=sum(v for _,v in tokens(text))-start
                measure=max(measure,(start*chosen*1.055+2)/72)
                balanced=(.68*start<=rest<=start and (2*1.34*chosen+2.2)/72<=h+.035)
            if .56*w<=measure<w and (balanced or required(text,measure,chosen)<=h+.12):
                out['measure']=round(measure,4)
                break
    if slot:
        out['slot']=slot['slot']
        # Inherit title template alignment, location and color by default.
        if page.get('title_ink') or theme.background(prof,box) and theme.lum(theme.background(prof,box))<.22:
            out['ink']=page.get('title_ink') or theme.choice(prof,box)
    else:
        out.update(box=rounded([x,y,w,h]),ink=theme.choice(prof,box,True),align='LEFT')
    return out

def regions(page,model,head):
    """Enumerate legal target layouts. Never drop an explicit master, layout or exclusion."""
    W,H=model['size']
    layouts=[]
    for l in model['layouts']:
        if any(k in page and page[k]!=l[t] for k,t in [('master','master'),('layout','index')]):continue
        slots=[s for s in l['slots'] if live(s)]
        heads=[s for s in slots if role(s) in ('TITLE','CENTER_TITLE')]
        title=heads[0] if heads else None
        if not head and title:continue
        zones=page.get('keep_clear',[])+l['protected']
        view=l.get('view') if title and head else None
        tb=view['title'] if view else title['box'] if title and head else None
        if tb and (min(tb)<-.01 or bounds(tb)[1]>.425*H or bounds(tb)[0]>W+.01 or tb[2]<.45*W):continue
        try:
            area=flow.body_area(page,l,tb,model['size'],zones)
        except ValueError:continue
        prof=l['profile']
        if not tb and head:
            x,y,w,h=area
            title_h=max(.64,required(head['text'],w,28))
            tb=[x,y,w,min(1.25,title_h)]
        if head:
            first=title_dest(head,tb,title,prof,page)
            if not first:continue
            if view:
                first.update(box=rounded(tb),ink=page.get('title_ink') or theme.choice(prof,tb))
            if not view and title and tb[0]<.025*W and area[0]>tb[0] and tb[2]>.84*W:
                inset=area[0]
                new_box=[inset,tb[1],W-2*inset,tb[3]]
                for alt in range(first['pt'],page.get('title_min',19)-1,-1):
                    if required(head['text'],new_box[2],alt)<=new_box[3]+.035:
                        first.update(box=rounded(new_box),pt=avoid_punctuation(head['text'],new_box[2],alt,page.get('title_min',19)))
                        break
            if not title:
                x,y,w,h=area
                dh=first['box'][3]+.15
                area=[x,y+dh,w,h-dh]
                if area[-1]<.6:continue
        else:first=None
        if not view and tb and .018*W<=tb[0]<=.075*W:
            # Align body with the left edge of the real title where space permits.
            x,y,w,h=area
            if x<=tb[0]<x+.4:area=[tb[0],y,w-2*(tb[0]-x),h]
        main=[s for s in slots if s not in heads]
        score=0
        if head:
            cover=page.get('role')=='cover'
            score+=(40 if title else -12)+first['pt']*.45
            if title and (role(title)=='CENTER_TITLE')!=cover:score-=7
            if title and role(title)=='CENTER_TITLE' and not cover:score-=8
        if view:score+=25+(view['rating']-52)*1.55+(12 if view.get('series') else 0)
        elif any(r.get('view') for r in model['layouts']):score-=25
        score+=7*area[2]*area[3]/(W*H)
        score+=min(2,len(main))*.65
        layouts.append((score,l,first,area,main))
    return sorted(layouts,key=lambda r:-r[0])

@lru_cache(maxsize=4096)
def cell_width(text):
    # A Latin label in a CJK typeface often needs more room than a running-text estimate.
    return sum(1.03 if unicodedata.east_asian_width(c) in ('W','F') else
               .35 if c in ' il.:,|' else .44 if c in '()[]' else
               .98 if c in 'MWmw%' else .715 if c.isupper() else .63 if c.isdigit() else .59 for c in text)

def rebalance_table(s,w,pt):
    widths=s.get('columns')
    if (not widths or not 4<=len(widths)<=9 or s.get('merged_cells') or s.get('weights')
            or len(s['table'])>12 or min(widths)<=0):return
    if any(len(row)!=len(widths) or any('\n' in str(c) or '\v' in str(c) or len(str(c))>25 for c in row) for row in s['table']):return
    available=[w*72*v/sum(widths) for v in widths]
    minimum=[max(cell_width(str(v)) for v in col)*pt+9 for col in zip(*s['table'])]
    need=sum(max(0,a-b) for a,b in zip(minimum,available))
    spare=[max(0,min(.19*b,b-a)) for a,b in zip(minimum,available)]
    if need<1 or need>sum(spare) or any(a>1.27*b for a,b in zip(minimum,available)):return
    return [round(max(a,b)-f*need/sum(spare),4) for a,b,f in zip(minimum,available,spare)]

def grid(s,w,scale,minpt=13,spacious=False):
    rows=s['table']
    widths=s.get('weights') or s.get('columns') or [1]*len(rows[0])
    want=max(minpt,min(19,round((17 if w<10 else 18)*scale)))
    if spacious:want=max(want,min(24,round(20*scale)))
    def spans(pt):
        return [max(wraps(str(v),max(.15,round(w*x/sum(widths)-.055,3)),pt)
                    for v,x in zip(row,widths)) for row in rows]
    while want>minpt:
        levels=spans(want)
        if (max(levels)<=2 and sum(levels)<=len(rows)+max(1,len(rows)*.4) and
                (not spacious or want<=19 or max(levels[1:] or [1])==1)):break
        want-=1
    adjustment=rebalance_table(s,w,want)
    if adjustment:widths=adjustment
    ht=[(1.34*n*want+6)/72 for n in spans(want)]
    spec=dict(grid_pt=want,row_weights=ht)
    if adjustment:spec['column_widths_pt']=adjustment
    return sum(ht),spec
def compact_grid(s,w,scale,minimum):
    """Enlarge a short, full-width native table only if every cell still fits on one line."""
    if (len(s.get('columns') or []) not in (3,4) or min(s['columns'])<=0 or
        s.get('weights') or s.get('merged_cells') or len(s['table'])not in (4,5)):return
    if any(len(row)!=len(s['columns']) or any(not isinstance(t,str) or not t.strip() or
            len(t)>27 or re.search(r'[\n\v\t]',t)for t in row)for row in s['table']):return
    em=[max(cell_width(t) for t in col)for col in zip(*s['table'])]
    for pt in range(min(24,round(20*scale)),max(minimum,20)-1,-1):
        widths=[u*pt*1.035+8 for u in em]
        slack=w*72-sum(widths)
        if slack<0:continue
        # Pay for extra space only from other columns' spare width.
        old=[w*72*t/sum(s['columns'])for t in s['columns']]
        extra=[max(0,a-b)for a,b in zip(old,widths)]
        ww=[v+slack*(u/sum(extra) if sum(extra)>0 else 1/len(extra))for u,v in zip(extra,widths)]
        if any(abs(a-b)>.23*b for a,b in zip(ww,old)):continue
        if any(wraps(t,(width-3)/72,pt)>1 for row in s['table']for t,width in zip(row,ww)):continue
        weights=[(1.36*pt+6)/72]*len(s['table'])
        return sum(weights),dict(grid_pt=pt,row_weights=weights,column_widths_pt=ww,
                                  compact_grid=True,single_line_table=True)

def looks_source(obj):
    return bool(re.match(r'^\s*(?:资料|来源|原文|图源|引自|参考|Source\b|Ref\.|doi\b|https?://|\d{1,3}\s*/\s*\d{1,3})',obj.get('text',''),re.I))

def classify(items,size):
    W,H=size
    for obj in items:
        if kind(obj)!='text':continue
        x,y,w,h=obj['box']
        if obj.get('rank'):continue
        text=obj.get('text','')
        font=obj.get('base_pt') or 18
        if (y>=.82*H and font<=14 and h<=.10*H) or (looks_source(obj) and y>=.74*H and font<=15):
            obj['rank']='citation'
        elif font>=24 or (font>=19 and len(text)<34 and re.search(r'个百分点|[±≈=]',text)) or (
            font>=21 and len(text)<38 and '\n' in text):
            obj['rank']='finding'
        elif (font>=19 or obj.get('strong') and font>=18) and len(text)<=34 and not text.endswith(('。','；')):obj['rank']='lead'
        else:obj['rank']='body'

def split(items):
    """Find a persistent gutter, separating full-width lead-ins and the final source row."""
    if len(items)<2:return [(items,[],[],[])]
    best=None
    for cut in sorted({round(s['box'][0],3) for s in items}):
        left=[s for s in items if bounds(s['box'])[0]<=cut+min(.40,.08*s['box'][2]) and s['box'][0]<cut-.1]
        right=[s for s in items if s['box'][0]>=cut-.002]
        if not left or not right:continue
        lo=min(s['box'][1] for s in left+right)
        hi=max(bounds(s['box'])[1] for s in left+right)
        inside=[s for s in items if s not in left+right]
        top=[s for s in inside if bounds(s['box'])[1]<=lo+.095]
        below=[s for s in inside if s['box'][1]>=hi-.095]
        if len(top)+len(below)!=len(inside):continue
        cover=min(max(bounds(s['box'])[1] for s in col) for col in [left,right])-max(min(s['box'][1] for s in col) for col in [left,right])
        if cover<=0:continue
        score=cover+.05*min(len(left),len(right))
        if best is None or score>best[0]:best=(score,(top,left,right,below))
    return [best[1]] if best else [(items,[],[],[])]

def fallback_width(line):
    # A repeated full-width temperature symbol can draw on a wider fallback font.
    symbols=sum(line.count(c) for c in '℃℉')
    return sum(delta for _,delta in tokens(line))+(.88*symbols if symbols>=2 else 0.)

def design(s,w,scale,page):
    k=kind(s)
    if k=='text':
        rank=s['rank']
        base={'citation':12.4,'body':18,'lead':20,'finding':24}[rank]
        if len(s.get('text',''))>48 and rank=='body':base=17
        minimum=page.get('min_pt',15) if rank!='citation' else page.get('source_min',12)
        pt=max(minimum,round(base*scale))
        if rank=='body':pt=min(pt,26)
        if rank=='lead':pt=min(pt,27)
        if rank=='finding':pt=min(pt,29 if page.get('role')=='cover' else 32)
        if page.get('role')=='cover' and rank=='body' and re.search(r'\b(?:19|20)\d{2}\b',s['text']):
            pt=min(pt,max(17,round((s.get('base_pt') or 16)*1.15)))
        if rank=='body' and w>=6.7 and len(s['text'])>=30:pt=min(pt,22)
        if rank=='body' and w<4.0 and '\n' in s['text']:pt=min(pt,19)
        if rank=='citation':pt=max(minimum,min(pt,13))
        if s.get('strong') and rank=='body' and len(s['text'])>40:pt=min(pt,17)
        if rank=='body' and len(s['text'])>56 and re.search('[A-Z][a-z]+ [A-Z][a-z]+,',s['text']):pt=min(pt,16)
        # A short orphan line is costlier than a one- or two-point adjustment.
        shrink=1 if rank=='body' and w>=6.7 and len(s['text'])>=33 else 4
        if rank in ('finding','lead') and not s.get('estimate'):shrink=9
        if page.get('_table') and scale<=1.13 and rank=='body':shrink=4
        for n in range(pt-1,max(minimum-1,pt-shrink-1),-1):
            if wraps(s['text'],round(w,3),n)<wraps(s['text'],round(w,3),pt):
                pt=n
                break
        # Dense bilingual paragraphs often encode meaningful breaks. Prefer a column
        # that keeps the authored lines intact, with room for antialiasing and fallback.
        intact=False
        if rank in ('body','finding') and '\n' in s['text'] and re.search('[\u4e00-\u9fff]',s['text']) and not s.get('estimate'):
            longest=max(fallback_width(line) for line in s['text'].splitlines())
            limit=floor((w*72-4)/max(1,longest))
            if limit>=max(minimum,pt-5):
                pt=min(pt,limit)
                intact=True
        if rank in ('body','finding','lead') and not s.get('estimate') and not s.get('term'):
            text=s['text']
            width=w*72-3
            longest=max((sum(u for _,u in tokens(t)) for t in text.splitlines()),default=0)
            fill=pt*longest/max(width,1)
            if longest and 1<fill<=1.20 and len(text)>13 and re.search(r'[\u4e00-\u9fff]',text):
                pt=max(minimum,min(pt,floor(width/(longest*1.012))))
                if '\n' in text and pt*longest<=width:intact=True
        if rank in ('body','finding','lead') and not s.get('term') and not s.get('estimate'):
            if '→' in s['text'] and '-' in s['text'] and '\n' not in s['text']:
                same=floor((w*72-4)/max(1,sum(v for _,v in tokens(s['text']))))
                if same>=max(minimum,pt-6):pt=min(pt,same)
            pt=avoid_punctuation(s['text'],w,pt,minimum)
        dest=dict(style_role=rank,pt=pt,bold=rank in ('lead','finding'),align='LEFT')
        if intact:dest['authored_lines']=True
        if (rank in ('body','finding') and not s.get('term') and not s.get('estimate') and
                not intact and '\n' not in s['text'] and w>2.7 and len(s['text'])>14):
            text=s['text']
            ratio=sum(u for _,u in tokens(text))*pt/(w*72-3)
            lines=ceil(ratio)
            if 2<=lines<=4 and 0<ratio-lines+1<.64 and re.search(r'[\u4e00-\u9fff]',text):
                measure=max(2,w*(ratio/lines)*1.25)
                if measure<w and wraps(text,measure,pt)<=wraps(text,w,pt):
                    dest['measure']=round(measure,4)
        if rank=='body' and s.get('strong') and w>6.7 and len(s['text'])>45 and re.search(r'\s{2,}[·|｜]\s{2,}',s['text']):
            # Bilingual metadata often ends with a short final field.
            if wraps(s['text'],w,pt)==2:
                for ratio in (.80,.86,.93):
                    if wraps(s['text'],w*ratio,pt)!=2:continue
                    dest['measure']=round(w*ratio,4)
                    break
        # Balance a two-line quotation with a ragged right edge, without inserting breaks.
        if (page.get('role')=='cover' and rank=='finding' and '\n' not in s['text']
            and wraps(s['text'],round(w,3),pt)==2 and w>6):
            n=sum(advance for _,advance in tokens(s['text']))
            if n*pt>w*72:dest['measure']=round(min(w,(n*.62*pt+5)/72),4)
        # Short numerals in narrow footers should stay on one line.
        if rank=='citation' and re.fullmatch(r'\s*\d+\s*/\s*\d+\s*',s['text']):
            dest.update(align='RIGHT',bold=True)
        dest['pt']=pt=max(minimum,pt)
        height=required(s['text'],w,pt)
        if s.get('term') or s.get('estimate'):
            a,b=s['text'].split('\n')
            if s.get('term'):
                sub=max(minimum,min(25,round(19*scale)))
                top=max(sub,round(24*scale))
                while sub>minimum and wraps(b,w,sub)>2:sub-=1
                while top>sub and wraps(a,w,top)>1:top-=1
                dest.update(pt=sub,term=True,emphasis=[dict(start=0,end=len(a),pt=top)])
                height=required(a,w,top)+required(b,w,sub)+.12
            else:
                sub=max(minimum,min(26,pt))
                top=round(sub*1.84)
                if wraps(a,w,sub)>1 or wraps(b,w,top)>1:return 999,dest,0
                dest.update(pt=sub,estimate=True,emphasis=[dict(start=len(a)+1,end=len(a)+1+s['estimate'],pt=top)])
                height=(1.32*sub+1.38*top+4)/72
        elif page.get('inline_emphasis',True) and page.get('theme_emphasis',True):
            top=typography.emphasize(s,dest,w,scale,tokens)
            if top:height=max(height,1.38*top/72+.04)
        return height,dest,0
    if k=='image':
        ideal=w*s['box'][3]/s['box'][2]
        return min(ideal,max(1.25,1.85*scale)),{},max(0,ideal-1.45)
    if k=='table':
        simple=(page.get('_short_table',False) and not page.get('preserve_table_style') and w>=3.85 and
                max(len(str(v)) for row in s['table'] for v in row)<=22)
        need,formatting=grid(s,w,scale,page.get('table_min',13),simple)
        if page.get('preserve_table_style'):formatting={}
        elif (not simple and page.get('editorial',True) and not page.get('_new') and
              w>=8 and w>=.96*page.get('_full_width',w+1)):
            option=compact_grid(s,w,scale,page.get('table_min',13))
            if option:need,formatting=option
        extra=(min(1.86,len(s['table'])*.54) if simple else
               min(1.3,len(s['table'])*(.39 if len(s['table'])<=4 else .22)))
        return need,formatting,extra
    if k=='chart':return max(2.1,2.49*scale),{},2.2
    raise ValueError('unsupported shape')

def pile(lst,x,w,scale,page):
    rows=[]
    last=None
    for s in sorted(lst,key=lambda r:r['box'][1]):
        h,d,extra=design(s,w,scale,page)
        gap=0
        if last is not None:
            gap=.055 if last.get('rank') in ('lead','finding') else .105
        if last and s.get('rank') in ('lead','citation'):gap=.16
        rows.append([s,[x,0,w,h],d,extra,gap])
        last=s
    return rows
def height(rows):return sum(r[1][3]+r[4] for r in rows)
def fill(rows,y,h):
    if not rows:return
    free=max(0,h-height(rows))
    weight=sum(r[3] for r in rows)
    add=min(free,weight)
    if weight:
        for row in rows:row[1][3]+=add*row[3]/weight
    spare=free-add
    def breathing(a,b):
        current,following=[r[2].get('style_role') for r in (a,b)]
        if current=='lead' and following=='body':return .16
        if current=='finding':return .35
        if following in ('lead','finding'):return 1
        if current=='body' and following=='body':return .76
        return .49
    weights=[breathing(a,b) for a,b in zip(rows,rows[1:])]
    unit=min(.66,spare/(sum(weights)+.65))
    y+=(spare-unit*sum(weights))*(.51 if rows[0][2].get('term') else .41)
    for i,(_,rect,_,_,gap) in enumerate(rows):
        y+=gap
        rect[1]=y
        y+=rect[3]+(unit*weights[i] if i<len(weights) else 0)

def align_peers(left,right,y,h):
    """Align parallel paragraphs to their partner step without reordering objects."""
    def groups(rows):
        rest=rows[1:]
        if not all(r[2].get('style_role') in ('lead','body') for r in rest):return []
        if not any(r[2]['style_role']=='lead' for r in rest):return [[r] for r in rest]
        groups=[]
        for r in rest:
            if r[2]['style_role']=='lead':groups.append([])
            if not groups:return []
            groups[-1].append(r)
        return groups
    a,b=groups(left),groups(right)
    if not 2<=len(a)==len(b)<=5:return
    base=max(left[0][1][3],right[0][1][3])
    def used(g):return sum(r[1][3] for r in g)+.085*(len(g)-1)
    heights=[max(used(p),used(q)) for p,q in zip(a,b)]
    room=h-base-sum(heights)
    if room<.14*len(a):return
    unit=room/(len(a)+.65)
    y+=unit*.24
    left[0][1][1]=right[0][1][1]=y
    y+=base+unit*.72
    for p,q,rh in zip(a,b,heights):
        for group in (p,q):
            pos=y
            for r in group:
                r[1][1]=pos
                pos+=r[1][3]+.085
        y+=rh+unit

def compare_metrics(left,right,page,room):
    """Fit both values, then align their explanations. Keep the original pair on any uncertainty."""
    if len(left)!=3 or len(right)!=3:return
    if not all(page.get(k,True) for k in ('inline_emphasis','theme_emphasis','editorial')):return
    for group in (left,right):
        if [d.get('style_role') for _,_,d,*_ in group]!=['lead','finding','body']:return
        if any(s.get('scripts') or s.get('equations') or d.get('emphasis') or d.get('measure')
               for s,_,d,*_ in group):return
        if wraps(group[0][0]['text'],group[0][1][2],group[0][2]['pt'])>1:return
    hits=typography.metric_pair(left[1][0]['text'],right[1][0]['text'])
    if not hits:return
    base=max(page.get('min_pt',15),min(26,left[1][2]['pt'],right[1][2]['pt']))
    top=min(55,round(base*2.1))
    for row,hit in zip((left[1],right[1]),hits):
        label=sum(u for _,u in tokens(hit[1]+hit[3]))
        value=sum(u for _,u in tokens(hit[2]))
        top=min(top,floor(((row[1][2]*72-5)/1.1-label*base)/value))
    sub=min(left[2][2]['pt'],right[2][2]['pt'])
    unit=max(required(g[2][0]['text'],g[2][1][2],sub) for g in (left,right))
    fixed=max(g[0][1][3]+sum(r[4] for r in g) for g in (left,right))+unit
    top=min(top,floor(((room-fixed)*72-3)/1.38))
    if top<max(base+7,left[1][2]['pt']+2,right[1][2]['pt']+2):return
    for g,hit in zip((left,right),hits):
        g[1][2].update(pt=base,paired_metric=True,bold=False,
                       emphasis=[dict(start=hit.start(2),end=hit.end(2),pt=top)])
        g[1][1][3]=(top*1.38+3)/72
        g[2][2].update(pt=sub)
        g[2][1][3]=unit
        g[0][1][3]=max(left[0][1][3],right[0][1][3])

@lru_cache(maxsize=4096)
def phrase_measure(t,cap):
    """Find two readable lines without inserting a hard break or splitting scientific tokens."""
    if not re.search(r'[\u4e00-\u9fff]',t) or re.search(r'\t|\v|[\u200b\u3000]',t):return
    units=tokens(t)
    total=sum(u for _,u in units)
    if not 1.12*cap<total<1.73*cap or total<13:return
    left=0
    candidates=[]
    for j,(word,delta) in enumerate(units[:-1]):
        left+=delta
        right=total-left
        nxt=units[j+1][0]
        if not (.525<=left/total<=.705 and left+.38<cap and right>=4.4):continue
        if nxt in '，。、？！：；】）》」”’' or word in '（【《「“‘' or nxt.isspace():continue
        # Prefer the author's boundaries. Keep the short phrase within parentheses together.
        prefix=''.join(v for v,_ in units[:j+1])
        if prefix.count('（')!=prefix.count('）'):continue
        score=1.6-abs(.61-left/total)*5
        if word in '，。；：、':score+=3
        if nxt in '（【「“':score+=2
        if word in '和或与及是':score+=.95
        if word in '（【「“':continue
        margin=.32
        if word in '，。；：、' and re.search(r'[A-Za-z0-9]',prefix):
            margin=.68 if re.search(r'[A-Za-z]',prefix) else .55
        if left+margin<cap:candidates.append((score,left+margin))
    if candidates:return round(max(candidates)[1],3)

def fit_caption(col,page):
    """Evaluate a wider figure and a balanced companion text column together."""
    if (not page.get('editorial',True) or not col or
        any(kind(s)!='text' for s,*_ in col) or not any('\n' in s['text'] for s,*_ in col)):return
    floor=page.get('min_pt',15)
    leads=[d['pt'] for _,_,d,*_ in col if d.get('style_role') in ('lead','finding')]
    if not leads:return
    goal=max(floor,min(19,min(leads)-1))
    for s,b,d,_,_ in col:
        if d.get('style_role')!='body' or d.get('authored_lines') or d.get('emphasis'):continue
        if s.get('scripts') or s.get('equations') or '\v' in s['text']:continue
        parts=s['text'].split('\n')
        if not 1<=len(parts)<=3:continue
        cap=round((b[2]*72-2)/goal,2)
        widths=[phrase_measure(t,cap) for t in parts]
        if not all(widths):continue
        d.pop('measure',None)
        d.update(pt=goal,paragraph_em=widths,leading=1.035)
        b[3]=(2*len(parts)*goal*1.39+2.2)/72

def prose_width(text,cap):
    """Prefer an existing sentence or clause boundary before asking for an arbitrary wrap."""
    size=sum(u for _,u in tokens(text))
    if re.search('[\u4e00-\u9fff]',text):
        possible=[]
        for m in re.finditer(r'[，。；？！]|(?=[与和或])',text):
            prefix=text[:m.end()]
            left=sum(v for _,v in tokens(prefix))
            if not .502*size<=left<=.75*size or left+.4>=cap:continue
            if m.end()<len(text) and text[m.end()] in '，。；？！':continue
            margin=.20 if re.search(r'[a-zA-Z0-9]',prefix) else .32
            possible.append(((2 if m[0] else 0)-abs(.6-left/size),left+margin))
        if possible:return round(max(possible)[1],3)
    return phrase_measure(text,min(cap,size/1.29))

def panels(core):
    """Recognise one wide image with a source-aligned row of short captions.
    Centres and order are taken from the author, never inferred from the image pixels.
    """
    images=[s for s in core if kind(s)=='image']
    if len(images)!=1 or not 3<=len(core)<=8:return
    im=images[0]
    x,y,w,h=im['box']
    if w<1.75*h:return
    rest=[s for s in core if s is not im]
    if any(kind(s)!='text' or s.get('scripts') or s.get('equations') for s in rest):return
    labels=sorted([s for s in rest if -.025<=s['box'][1]-(y+h)<=.45 and s['box'][2]<=w*.51],
                  key=lambda s:s['box'][0])
    count=len(labels)
    if not 2<=count<=5:return
    if max(t['box'][1] for t in labels)-min(t['box'][1] for t in labels)>.10:return
    for j,t in enumerate(labels):
        bx,by,bw,bh=t['box']
        if (abs((bx+bw/2-x)/w*count-j-.5)>.085 or not .68<=bw*count/w<=1.03
                or j and bounds(labels[j-1]['box'])[0]>bx+.01 or len(t['text'])>70 or
                len(t['text'].splitlines())>2):return
    bottom=max(bounds(t['box'])[1] for t in labels)
    extra=[s for s in rest if s not in labels]
    if any(t['box'][2]<.74*w or t['box'][1]<bottom-.035 for t in extra):return
    return im,labels,extra

def place_panels(group,area,scale,page):
    im,labels,extra=group
    x,y,w,h=area
    n=len(labels)
    lower=page.get('min_pt',15)
    target=max(lower,min(24,round(21*scale)))
    after=pile(extra,x,w,scale,page)
    for obj,b,d,*_ in after:
        if obj.get('strong') and not d.get('emphasis'):
            goal=max(lower,min(30,round(25*scale)))
            free=(h-w*im['box'][3]/im['box'][2]-.82)
            while goal>max(lower,19) and (wraps(obj['text'],w,goal)>2 or required(obj['text'],w,goal)>free):goal-=1
            d.update(pt=goal,bold=True,style_role='lead')
            d.pop('measure',None)
            b[3]=required(obj['text'],w,goal)
            size=sum(u for _,u in tokens(obj['text']))
            cap=(w*72-5)/goal
            if wraps(obj['text'],w,goal)==2 and size<1.55*cap and '\n' not in obj['text']:
                length=prose_width(obj['text'],cap) or size*.66
                d['measure']=min(w,(length*goal+4)/72)
    # Use the source fraction for every caption centre and allow two lines at most.
    aspect=im['box'][2]/im['box'][3]
    for ratio in (1,.96,.92,.87,.82):
        width=w*ratio
        ih=width/aspect
        orig=im['box']
        centers=[(t['box'][0]+t['box'][2]/2-orig[0])/orig[2] for t in labels]
        edges=[centers[0]*2,2*(1-centers[-1])]+[b-a for a,b in zip(centers,centers[1:])]
        cw=min(edges)*width-.075
        if cw<.65:return
        pt=target
        def lines(pt):return max(wraps(t['text'],cw,pt) for t in labels)
        while pt>max(lower,target-5) and lines(pt)>max(len(t['text'].splitlines()) for t in labels):pt-=1
        if lines(pt)>2:continue
        ch=max(required(t['text'],cw,pt) for t in labels)
        gap=.105 if n>3 else .145
        leftover=h-ih-gap-ch-height(after)
        if leftover<(.18 if after else 0):continue
        top=y+leftover*(.32 if after else .40)
        rows=[[im,[x+(w-width)/2,top,width,ih],{},0,0]]
        for s,center in zip(labels,centers):
            left=x+(w-width)/2+center*width-cw/2
            box=[left,top+ih+gap,cw,ch]
            d=dict(style_role='body',pt=pt,bold=bool(s.get('strong')),align='CENTER',
                   panel_caption=True,panel_fraction=round(center,6),panel_count=n)
            rows.append([s,box,d,0,0])
        if after:
            start=top+ih+gap+ch+max(.16,leftover*.4)
            fill(after,start,y+h-start)
        return rows+after,scale*24+ratio*25+pt-cw*.005

def paired_rows(core):
    """Preserve short labels and their definitions as rows instead of equal-width essays."""
    if not 4<=len(core)<=10 or len(core)%2:return
    if any(kind(t)!='text' or t.get('scripts') or t.get('equations') for t in core):return
    cols=sorted(core,key=lambda s:s['box'][0])
    n=len(core)//2
    groups=[sorted(c,key=lambda s:s['box'][1]) for c in (cols[:n],cols[n:])]
    if any(max(t['box'][0] for t in group)-min(t['box'][0] for t in group)>.14 for group in groups):return
    for i,(a,b) in enumerate(zip(*groups)):
        u,v=a['box'],b['box']
        if (u[0]+u[2]>v[0]+.02 or u[2]>.57*v[2] or abs(u[1]-v[1])>.18 or
                len(a['text'].splitlines())!=1 or len(a['text'])>23 or len(b['text'])<=len(a['text'])
                or a.get('rank') not in ('lead','finding') or not a.get('strong')
                or b.get('strong') or len(b['text'])>170):return
        if i and min(u[1],v[1])<max(bounds(g[i-1]['box'])[1] for g in groups)-.055:return
    return groups

def place_rows(groups,area,scale,page):
    x,y,w,h=area
    labels,detail=groups
    lo=page.get('min_pt',15)
    lp=max(lo,min(25,round(21*scale)))
    bp=max(lo,min(24,round(17.5*scale)))
    gap=max(.18,.031*w)
    tw=max(sum(u for _,u in tokens(a['text'])) for a in labels)
    lw=max(w*.21,(tw*lp*1.09+5)/72)
    if lw>w*.38 or any(wraps(t['text'],lw,lp)>1 for t in labels):return
    rw=w-lw-gap
    # Balance short Chinese overhangs at clause boundaries without editing the text.
    def lengths(t,pt):
        full=(rw*72-3)/pt
        out=[]
        for line in t.splitlines():
            size=sum(u for _,u in tokens(line))
            m=prose_width(line,full) if .97*full<=size<=1.60*full else None
            out.append(m or full)
        return out
    def detail_height(t,pt):
        count=sum(wraps(line,min(rw,(m*pt+4)/72),pt) for line,m in zip(t.splitlines(),lengths(t,pt)))
        return (max(1,count)*pt*1.34+2.6)/72
    # Keep each pair in the same row. Refuse candidates that fit only by misaligning pairs.
    def height_for(pt):
        return [max(required(a['text'],lw,lp),detail_height(b['text'],pt)) for a,b in zip(labels,detail)]
    while bp>max(lo,17):
        if sum(height_for(bp))+len(labels)*.19<=h:break
        bp-=1
    heights=height_for(bp)
    free=h-sum(heights)
    if free<.11*(len(heights)-1):return
    step=min(.99,free/(len(heights)-.28))
    y+=(free-(len(heights)-1)*step)*.42
    rows=[]
    for a,b,high in zip(labels,detail,heights):
        d=dict(style_role='body',bold=False,align='LEFT',pt=bp,paired_row=True)
        measures=lengths(b['text'],bp)
        if any(v*bp+6<rw*72 for v in measures):d.update(paragraph_em=measures)
        lead=dict(style_role='lead',bold=True,align='LEFT',pt=lp,paired_row=True)
        rows.append([a,[x,y,lw,high],lead,0,0])
        rows.append([b,[x+lw+gap,y,rw,high],d,0,0])
        y+=high+step
    return rows,scale*12+bp*2.3+lp*.6

def numeric_table(s):
    if (kind(s)!='table' or s.get('merged_cells') or not s.get('columns')
            or min(s['columns'])<=0 or s.get('weights')):return False
    rows=s['table']
    n=len(s['columns'])
    if not 2<=n<=7 or not 4<=len(rows)<=12 or any(len(row)!=n for row in rows):return False
    if any(not str(v).strip() or len(str(v))>40 or re.search('[\n\v\t]',str(v)) for row in rows for v in row):return False
    return all(re.fullmatch(r'[\d ,.%％±−+–\-]+',str(v)) for row in rows[1:] for v in row[1:])

def quantity_table(s):
    """Read two-column measurement lists, possibly with names and units in the cells."""
    if (kind(s)!='table' or s.get('merged_cells') or s.get('weights') or
        len(s.get('columns',[]))!=2 or min(s['columns'])<=0):return False
    rows=s['table']
    if not 4<=len(rows)<=9 or not all(len(row)==2 for row in rows):return False
    if any(not isinstance(c,str) or not c.strip() or len(c)>32 or re.search('[\n\v\t]',c)for row in rows for c in row):return False
    if max(cell_width(row[0]) for row in rows)>12 or max(cell_width(row[1]) for row in rows)>19:return False
    return sum(bool(re.search(r'\d\s*(?:[A-Za-zµμΩ℃%]|毫米|厘米|千克|毫秒|纳米)',r[1]))for r in rows[1:])>=len(rows)-2

def quantity_notes(other,scale,page):
    """Choose one subhead and one body size for comparable notes in a narrow column."""
    if not page.get('editorial',True) or len(other) not in (4,6,8):return 0
    if any(o.get('scripts') or o.get('equations') or d.get('emphasis') or d.get('paragraph_em')
           or d.get('style_role')!=('body' if i%2 else 'lead') or (i%2 and o.get('strong'))
           for i,(o,_,d,*_) in enumerate(other)):return 0
    if any(len({r[0].get('base_pt') for r in other[i::2]})!=1 for i in range(2)):return 0
    if any('\n' in r[0]['text'] for r in other[::2]):return 0
    def limit(col):
        return min(floor((rect[2]*72-4)/max(1,1.02*max(fallback_width(t) for t in obj['text'].splitlines())))
                   for obj,rect,*_ in col)
    minimum=page.get('min_pt',15)
    body=min(limit(other[1::2]),max(minimum,min(20,round(18*scale))))
    head=min(limit(other[::2]),body+4)
    if body<minimum or head<body+2:return -12
    for i,(o,box,d,*_) in enumerate(other):
        pt=body if i%2 else head
        d.pop('measure',None)
        d.pop('authored_lines',None)
        d.update(pt=pt,leading=1.04)
        box[3]=(1.39*pt*len(o['text'].splitlines())+3)/72
    return 4+2.5*(body-16)+.45*(head-body)

def side_grid(left,right,scale,page):
    """For a numeric table beside prose measure the entire grid before trading away figure width."""
    if not page.get('_side_grid'):return 0
    for col,other in ((left,right),(right,left)):
        if len(col)!=1 or not (numeric_table(col[0][0]) or quantity_table(col[0][0])) or not other:continue
        if any(kind(r[0])!='text' for r in other):continue
        s,rect,d,_,_=col[0]
        body=s['table']
        em=[max(cell_width(str(v)) for v in col) for col in zip(*body)]
        # White space between numbers, units and chemical names can widen in a CJK fallback.
        # Pay for it before choosing the font size, so a unit cannot drop to a separate line.
        if quantity_table(s):
            def measured(value):
                extra=.18*value.count(' ') if re.search(r'[\u3400-\u9fff]',value) and re.search(r'\d\s*[A-Za-z]',value) else 0
                return cell_width(value)+extra
            em=[max(measured(v) for v in col) for col in zip(*body)]
        cap=rect[2]*72
        small=len(body)<=5 and len(em)<=3
        goal=round((20 if small else 17)*scale)
        minimum=page.get('table_min',13)
        for pt in range(max(minimum,min(23 if small else 19,goal)),minimum-1,-1):
            widths=[v*pt*1.04+9 for v in em]
            padding=cap-sum(widths)
            if padding<0:continue
            # Preserve original column ratios where possible and use the surplus for real content.
            slack=[max(0,cap*v/sum(s['columns'])-need) for v,need in zip(s['columns'],widths)]
            widths=[round(need+padding*(extra/sum(slack) if sum(slack)>0 else 1/len(widths)),4) for need,extra in zip(widths,slack)]
            rh=(pt*1.34+5.4)/72
            d.update(column_widths_pt=widths,grid_pt=pt,row_weights=[rh]*len(body),single_line_table=True)
            rect[3]=rh*len(body)
            note_score=0
            if quantity_table(s):
                d.update(quantities=True)
                note_score=quantity_notes(other,scale,page)
            # Keep adjacent explanatory sentences at the same level, even if manual breaks were supplied.
            if all(r[2].get('style_role')=='finding' and not r[0].get('strong')
                   and '\n' in r[0]['text'] and not r[2].get('emphasis') for r in other):
                target=max(page.get('min_pt',15),min(23,round(19*scale)))
                while target>page.get('min_pt',15) and any(wraps(o['text'],box[2],target)>len(o['text'].splitlines()) for o,box,*_ in other):target-=1
                for o,box,sty,*_ in other:
                    box[3]=required(o['text'],box[2],target)
                    sty.update(pt=target,style_role='body',bold=False)
                    sty.pop('measure',None)
                    sty.pop('authored_lines',None)
            balance=min(pt,*[r[2]['pt'] for r in other])
            return 12+2.25*(pt-14)+3*(balance-14)+note_score
        return -10

def cover_with_image(core,page,head):
    if head or len(core) not in (3,4) or page.get('role')!='cover':return
    photos=[s for s in core if kind(s)=='image']
    if len(photos)!=1:return
    words=sorted([s for s in core if s not in photos],key=lambda s:s['box'][1])
    if any(kind(s)!='text' or s.get('scripts') or s.get('equations') for s in words):return
    title=words[0]
    if (not title.get('strong') or (title.get('base_pt') or 0)<26
        or any((s.get('base_pt') or 0)>.84*title['base_pt'] for s in words[1:])):return
    if not all(bounds(a['box'])[1]<=b['box'][1]+.035 for a,b in zip(words,words[1:])):return
    if any(len(t['text'])>175 for t in words):return
    photo=photos[0];p=photo['box']
    if all(bounds(t['box'])[0]<=p[0]+.025 for t in words):side='right'
    elif all(t['box'][0]>=bounds(p)[0]-.025 for t in words):side='left'
    else:return
    return photo,words,side

def plate_edge(profile,x,y,w,h,side):
    # Identify a plain column beside an unmeasurable picture or gradient.
    if profile['complex']:return
    for layer in reversed(profile['plates']):
        a,b,c,d=layer['box']
        if layer.get('rgb') or b>y+.02 or b+d<y+h-.02:continue
        if side=='right' and a+c>=x+w-.02 and x+.35*w<=a<=x+.69*w:return a
        if side=='left' and a<=x+.02 and x+.31*w<=a+c<=x+.65*w:return a+c

def cover_blocks(data,area,page,fraction,scale):
    x,y,w,h=area
    photo,words,side=data
    gap=w*.038
    tw=(w-gap)*fraction
    pw=w-gap-tw
    if not .435<=fraction<=.62:return
    tx,px=(x,x+tw+gap) if side=='right' else (x+pw+gap,x)
    edge=page.get('_plate_edge')
    if edge and (tx+tw>edge-.045 if side=='right' else tx<edge+.045):return
    ratio=photo['box'][2]/photo['box'][3]
    stacked=not edge and w/h<1.68 and ratio>1.26
    if not stacked and not edge and w/h>2.02 and fraction>.55:return
    fw=min(pw,h*ratio)
    ph=fw/ratio
    if ph<1.08 or fw<2.05:return
    floor_pt=page.get('min_pt',15)
    title_floor=max(floor_pt,page.get('title_min',19))
    point=max(title_floor,min(43,round((36 if stacked else 30)*scale)))
    rows=[]
    uneven=0
    for j,o in enumerate(words):
        txt=o['text']
        if not j and stacked:
            while point>title_floor and wraps(txt,w,point)>len(txt.splitlines()):point-=1
            rh=required(txt,w,point)+.07
            title_row=[o,[x,y,w,rh],dict(style_role='title',pt=point,align='LEFT',bold=True,cover_block=True),0,0]
            y+=rh+.32
            h-=rh+.32
            if h<1.5:return
            fw=min(pw,h*ratio)
            ph=fw/ratio
            continue
        flag=j==len(words)-1 and bool(re.search(r'(?:\b(?:19|20)\d{2}\b|作者|University|机构)',txt))
        goal=point if j==0 else min(20,round(point*.60)) if flag else min(25,round(point*.73))
        low=title_floor if j==0 else floor_pt
        aim=len(txt.splitlines())
        pt=max(low,goal)
        while pt>low and wraps(txt,tw,pt)>aim:pt-=1
        if pt==low and wraps(txt,tw,pt)>aim:
            pt=max(low,goal)
            while pt>low and wraps(txt,tw,pt)>aim+1:pt-=1
        if wraps(txt,tw,pt)>min(4,aim+1):return
        additions=wraps(txt,tw,pt)-aim
        uneven+=max(0,additions)*(6 if flag else 4)
        if j==0:point=pt
        if j and pt>=point:return
        rh=required(txt,tw,pt)+.075
        style=dict(style_role='title' if j==0 else 'body',pt=pt,align='LEFT',bold=j==0 or not flag and bool(o.get('strong')),cover_block=True)
        rows.append([o,[tx,0,tw,rh],style,0,.19 if rows else 0])
    free=h-height(rows)
    if free<0:return
    more=min(.32,free/(len(words)+.45))
    top=y+(free-more*(len(words)-1))*.455
    for o,r,d,_,gap_before in rows:
        if gap_before:top+=gap_before+more
        r[1]=top
        top+=r[3]
    rows.append([photo,[px+(pw-fw)*.5,y+(h-ph)*.455,fw,ph],{},0,0])
    if stacked:rows.insert(0,title_row)
    return rows,point+sum(r[2].get('pt',0) for r in rows)*.30+fw/w*34+ph/h*18-uneven

def companion_text(column,page):
    """Line breaks in twin explanations do not make either one a headline."""
    if not page.get('editorial',True) or page.get('_new') or len(column) not in (2,4):return 0
    if any(kind(o)!='text' or o.get('scripts') or o.get('equations') for o,*_ in column):return 0
    if len(column)==4 and not all(r[0].get('strong') and r[2].get('style_role')=='lead' for r in column[::2]):return 0
    body=column[1::2] if len(column)==4 else column
    if any(o.get('strong') or d.get('emphasis') or d.get('paragraph_em') for o,_,d,*_ in body):return 0
    if not any(d['style_role']=='finding' and '\n'in o['text'] for o,_,d,*_ in body):return 0
    if any(o.get('base_pt')!=body[0][0].get('base_pt') for o,*_ in body):return 0
    if any(re.search(r'(?:=|→|±|≈|个百分点)',o['text']) for o,*_ in body):return 0
    minimum=page.get('min_pt',15)
    top=max(minimum,min(22,round((body[0][0].get('base_pt') or 18)*1.03)))
    for pt in range(top,minimum-1,-1):
        if all(wraps(o['text'],b[2],pt)<=max(2,len(o['text'].splitlines())) for o,b,*_ in body):break
    else:return -7
    for obj,rect,d,*_ in body:
        d.update(pt=pt,bold=False,style_role='body',authored_lines=True)
        d.pop('measure',None)
        if '\n' not in obj['text'] and wraps(obj['text'],rect[2],pt)==2:
            length=prose_width(obj['text'],(rect[2]*72-5)/pt)
            if length:d['measure']=min(rect[2],(length*pt+4)/72)
            d.pop('authored_lines',None)
        rect[3]=required(obj['text'],rect[2],pt)
        if page.get('inline_emphasis',True) and page.get('theme_emphasis',True):
            m=typography.emphasize(obj,d,rect[2],1,tokens)
            if m:rect[3]=max(rect[3],1.38*m/72+.04)
    if len(column)==4:
        for o,b,style,*_ in column[::2]:
            if not style.get('emphasis') and wraps(o['text'],b[2],pt+3)==1:
                style.update(pt=pt+3)
                b[3]=required(o['text'],b[2],pt+3)
    return min(10,2*(pt-16))

def broad_photo(image,texts,area,scale,page):
    """On a near-square canvas a landscape photo can read better above its two explanations."""
    x,y,w,h=area
    if (w/h>1.95 or len(image)!=1 or kind(image[0])!='image' or len(texts)!=2
            or page.get('_new') or not page.get('editorial',True) or page.get('role')=='cover'):return
    photo=image[0]
    aspect=photo['box'][2]/photo['box'][3]
    if not 1.3<aspect<2.5:return
    ordered=sorted(texts,key=lambda t:t['box'][1])
    if any(kind(t)!='text' or t.get('strong') or t.get('scripts') or t.get('equations')
            or len(t['text'].splitlines())!=2 or len(t['text'])>83 for t in ordered):return
    if ordered[1]['box'][1]<bounds(ordered[0]['box'])[1]-.04:return
    if abs(ordered[0]['box'][0]-ordered[1]['box'][0])>.12:return
    cw=w*.479
    pt=max(page.get('min_pt',15),min(25,round(20*scale)))
    while pt>page.get('min_pt',15) and any(wraps(t['text'],cw,pt)>2 for t in ordered):pt-=1
    if any(wraps(t['text'],cw,pt)>2 for t in ordered):return
    ch=max(required(t['text'],cw,pt) for t in ordered)+.07
    iw=min(w,aspect*(h-.27-ch))
    if iw<w*.72:return
    ih=iw/aspect
    margin=h-ih-ch-.22
    top=y+margin*.34
    rows=[[photo,[x+(w-iw)/2,top,iw,ih],{},0,0]]
    for j,t in enumerate(ordered):
        rect=[x+j*(w-cw),top+ih+.22+margin*.35,cw,ch]
        d=dict(style_role='body',bold=False,pt=pt,align='LEFT',broad_photo=True)
        if page.get('inline_emphasis',True) and page.get('theme_emphasis',True):
            typography.emphasize(t,d,cw,scale,tokens)
            if any(e.get('pt') for e in d.get('emphasis',[])):d.pop('emphasis',None)
        rows.append([t,rect,d,0,0])
    return rows,32*scale+34*iw/w+18*ih/h+.82*pt

def stack(page,items,area,fraction,scale):
    x,y,w,h=area
    footer=[s for s in items if s.get('rank')=='citation']
    if len(footer)>2:
        # Preserve preceding bibliographic lines as their own full-width rows.
        end=sorted(footer,key=lambda s:s['box'][1])[-2:]
        if abs(end[0]['box'][1]-end[1]['box'][1])<.15:footer=end
    body=[s for s in items if s not in footer]
    tail=[]
    if 1<=len(footer)<=2:
        # Keep a page counter alongside, never under a full-width source line.
        if len(footer)==2 and abs(footer[0]['box'][1]-footer[1]['box'][1])<.15:
            a,b=sorted(footer,key=lambda s:s['box'][0])
            cut=max(1.06,min(w*.34,w*b['box'][2]/(a['box'][2]+b['box'][2])+.14))
            tail=pile([a],x,w-cut-.07,scale,page)+pile([b],x+w-cut,cut,scale,page)
            # Both text frames are vertically centred. Match their heights and type
            # even when the caption wraps and the page number fits on one line.
            common=min(r[2]['pt'] for r in tail)
            # Reclaim surplus width from a simple counter next to a long source.
            if (re.fullmatch(r' *[0-9]{1,4} */ *[0-9]{1,4} *',b['text']) and
                wraps(a['text'],tail[0][1][2],common)>1 and not any(
                    s.get('scripts') or s.get('native_list') or s.get('equations') for s in (a,b))):
                counter=sum(.71 if c.isdigit() else .38 for c in b['text'])
                span=sum(width for _,width in tokens(a['text']))
                # A publisher line within one point of a single row is fragile
                # across fonts. Keep the page counter and citation the same size.
                available=(w-.07)*72-counter*common-9
                if ('\n' not in a['text'] and .99*available<span*common and
                    (common-1)*span<=1.06*available and common>max(12,page.get('source_min',12))):
                    common-=1
                reserve=(counter*common+5)/72
                if cut>reserve+.04 and wraps(b['text'],reserve,common)==1:
                    tail[0][1][2]=w-reserve-.07
                    tail[1][1][0]=x+w-reserve
                    tail[1][1][2]=reserve
            th=max(required(r[0]['text'],r[1][2],common) for r in tail)
            for r in tail:
                r[1][1],r[1][3]=y+h-th,th
                r[2].update(pt=common,paired_footer=True)
        else:
            ox,ow=x,w
            if page.get('_plate_edge') and len(footer)==1:
                edge=page['_plate_edge']
                if page['_cover_image'][2]=='right':ow=edge-x-.12
                else:ox,ow=edge+.12,x+w-edge-.12
            tail=pile(footer,ox,ow,scale,page)
            if page.get('_plate_edge') and len(tail)==1:
                a,rect,style,*_=tail[0]
                n=style['pt']
                content=a['text']
                if wraps(content,ow,n)==2 and '\n' not in content:
                    # Preserve a page range as a unit when only the plain part of a cover is usable.
                    mark=re.search(r'\s+(?:PDF\b|pp?\.?\s*\d|第\s*\d+\s*页)',content,re.I)
                    target=sum(v for _,v in tokens(content[:mark.start()]))*.905 if mark else sum(v for _,v in tokens(content))*.68
                    length=min(ow,(target*n+4)/72)
                    if length>=ow*.56 and wraps(content,length,n)==2:style['measure']=round(length,4)
            th=height(tail)
            fill(tail,y+h-th,th)
        h-=th+.12
    else:body=items
    if min(w,h)<=.05:return
    if page.get('_cover_image'):
        spec=cover_blocks(page['_cover_image'],(x,y,w,h),page,fraction,scale)
        if spec:return spec[0]+tail,spec[1]
        return
    if page.get('_comparisons'):
        if fraction!=.5:return
        import comparisons
        spec=comparisons.place(page['_comparisons'],(x,y,w,h),scale,page)
        if spec:return spec[0]+tail,spec[1]
        return
    if page.get('_panels') or page.get('_pairs'):
        if fraction!=.5:return
        spec=(place_panels(page['_panels'],(x,y,w,h),scale,page) if page.get('_panels')
              else place_rows(page['_pairs'],(x,y,w,h),scale,page))
        if spec:return spec[0]+tail,spec[1]
        return
    top,left,right,bottom=split(body)[0]
    if not left and fraction!=.5:return
    if fraction==.50 and left and right and not top and not bottom:
        for photo,explanation in ((left,right),(right,left)):
            wide=broad_photo(photo,explanation,(x,y,w,h),scale,page)
            if wide:return wide[0]+tail,wide[1]
    before=pile(top,x,w,scale,page)
    after=pile(bottom,x,w,scale,page)
    gutter=max(.23,w*(.026 if any(kind(s)=='image' for s in left+right) else .035))
    a,b=(w-gutter)*fraction,(w-gutter)*(1-fraction)
    c1=pile(left,x,a,scale,page)
    c2=pile(right,x+a+gutter,b,scale,page)
    table_score=side_grid(c1,c2,scale,page)
    if len(left)==1 and kind(left[0])=='image' and fraction>.57:fit_caption(c2,page)
    if len(right)==1 and kind(right[0])=='image' and fraction<.43:fit_caption(c1,page)
    if len(left)==1 and kind(left[0])=='image':table_score+=companion_text(c2,page)
    if len(right)==1 and kind(right[0])=='image':table_score+=companion_text(c1,page)
    # A pair of top headings belongs to a different level from a sequence of subheads.
    if c1 and c2 and c1[0][2].get('style_role')==c2[0][2].get('style_role')=='lead':
        for col in (c1,c2):
            for obj,rect,d,_,_ in col[1:]:
                if d.get('style_role')=='lead' and len(obj['text'])<16 and '→' not in obj['text']:
                    d.update(subheading=True,pt=max(page.get('min_pt',15),min(20,d['pt'])))
                    rect[3]=required(obj['text'],rect[2],d['pt'])
    offsets=bool(before and left)*.14+bool(after and left)*.14
    compare_metrics(c1,c2,page,h-height(before)-height(after)-offsets)
    mh=height(before)+height(after)+offsets+max(height(c1),height(c2))
    if mh>h+.0001:return
    if left:
        # A full-width table above parallel notes was previously stuck at its minimum height.
        for obj,rect,d,*_ in before:
            if d.get('compact_grid'):
                rect[3]+=min(.20*rect[3],.40*max(0,h-mh))
        ch=h-height(before)-height(after)-offsets
        cy=y+height(before)+(.14 if before else 0)
        fill(before,y,height(before))
        fill(c1,cy,ch)
        fill(c2,cy,ch)
        # Align the two opening headers. Reuse their original baseline when objects are peers.
        if c1 and c2 and c1[0][2].get('style_role')==c2[0][2].get('style_role')=='lead':
            first,second=c1[0],c2[0]
            point=min(first[2]['pt'],second[2]['pt'])
            common=min(first[1][1],second[1][1])
            for row in [first,second]:
                row[2]['pt']=point
                row[1][3]=required(row[0]['text'],row[1][2],point)
                row[1][1]=common
            align_peers(c1,c2,cy,ch)
        fill(after,y+h-height(after),height(after))
    else:fill(before,y,h)
    rows=before+c1+c2+after+tail
    if any(min(r[1][2:])<=0 for r in rows):return
    reward=table_score
    if left and right:
        for col in [c1,c2]:
            for obj,rect,d,_,_ in col:
                if kind(obj)=='text':
                    if d.get('authored_lines'):
                        reward+=3.6 if any(kind(s)=='image' for s in left+right) else 1.1
                        reward-=.65*max(0,16-d['pt'])
                    elif d.get('paragraph_em'):reward+=2.0 if len(d['paragraph_em'])>1 else .5
                    else:reward-=.6*max(0,wraps(obj['text'],round(rect[2],3),d['pt'])-len(obj['text'].splitlines()))
    for s,rect,d,_,_ in rows:
        if kind(s)=='image':
            ratio=s['box'][2]/s['box'][3]
            fw=min(rect[2],rect[3]*ratio)
            reward+=34*fw/w+18*min(rect[3],rect[2]/ratio)/h
        if kind(s)=='chart':
            reward+=23*min(.595,rect[2]/w)+6*min(1,rect[3]/h)
        if d.get('emphasis') and d['emphasis'][0].get('pt'):reward+=1.8
        if left and d.get('authored_lines') and re.search(r'[℃℉]',s.get('text','')):
            if any(fallback_width(t)*d['pt']+4>rect[2]*72 for t in s['text'].splitlines()):reward-=4
        if d.get('paired_metric'):reward+=.35*min(c1[2][2]['pt'],c2[2][2]['pt'])
        if d.get('grid_pt'):
            reward+=.6*d['grid_pt']
            if left and len(s['table'][0])>=2:reward+=min(.57,rect[2]/w)*5
        if d.get('style_role') in ('finding','lead') and wraps(s['text'],round(rect[2],3),d['pt'])>1:reward-=3.5
    return rows,scale*33+reward-abs(fraction-.5)*4

def bind(rows,l,slots,page):
    """Preserve actual ph idx. Resized frame overrides geometry, not the master or text role."""
    prof=l['profile'] if page.get('use_band',True) else dict(l['profile'],band=None)
    mapping={}
    chosen=set()
    compatible={'text':('BODY','OBJECT','SUBTITLE'),'chart':('CHART','OBJECT'),
                'table':('TABLE','OBJECT'),'image':('PICTURE','BITMAP','OBJECT')}
    for s,box,d,_,_ in rows:
        rank=d.get('style_role')
        if rank:
            d['ink']=theme.choice(prof,box,(rank in ('finding','lead') or rank=='title' and d.get('cover_block')) and page.get('theme_emphasis',True))
            if rank=='body' and d.get('authored_lines') and box[2]<6 and box[3]*72>d['pt']*2.8:
                d['leading']=1.10
            if rank=='citation' or d.get('subheading'):d['ink']=theme.choice(prof,box)
            if l.get('view') and rank in ('lead','body') and not any(k in d for k in
                ('group_axis','measure','subheading','emphasis','term','native_list','locked','paired_metric')):
                pt=d['pt'];span=mixed_span(s['text'])
                if span and not s.get('scripts') and box[3]*72<pt*1.95:
                    cap=floor((box[2]*72-6)/span)
                    if max(page.get('min_pt',15),pt-3)<=cap<pt:d['pt']=cap
            if rank=='body' and d.get('emphasis'):d['emphasis_ink']=theme.choice(prof,box,True)
            if d.get('keyword'):
                d['ink']=theme.choice(prof,box)
                d['emphasis_ink']=theme.choice(prof,box,True)
            if d.get('attribution_pt'):d['attribution_ink']=theme.choice(prof,box)
            if d.get('estimate') or d.get('paired_metric'):
                d['ink']=theme.choice(prof,box)
                d['emphasis_ink']=theme.choice(prof,box,True)
        if d.get('cover_block') and rank=='title' and l.get('illustration_title') is not None:
            d['slot']=l['illustration_title']
            chosen.add(s['id'])
        if kind(s)=='chart':
            if s.get('generated'):d['use_band']=page.get('use_band',True)
            if not page.get('preserve_chart_style'):
                d['plot_text']=dict(minimum=page.get('chart_min',14),dense=page.get('dense_chart','auto'),
                                    ink=theme.choice(prof,box),dual=page.get('dual_lines',True))
                if l.get('view') and not s.get('generated'):
                    d['plot_text']['measured_paper']=True
        if d.get('grid_pt') and not s.get('generated') and not page.get('preserve_table_style'):
            d['numeric_spacing']=page.get('numeric_spacing',True)
        if d.get('grid_pt') and d.get('row_weights'):
            wt=d['row_weights']
            if (len(wt)>1 and wt[0]>1.38*min(wt[1:]) and box[3]>sum(wt)*1.2):
                wt[0]*=.80
        if d.get('grid_pt') and (s.get('generated') or page.get('restyle_tables')):
            d['grid_style']=theme.grid_style(prof)
            if page.get('journal_tables',True) and not page.get('preserve_table_style'):
                import journal
                style=journal.tokens(prof,box)
                if style:d['journal_table']=style
        d['box']=rounded(box)
        mapping[str(s['id'])]=d
    for ph in slots:
        possible=[]
        for s,box,d,_,_ in rows:
            k=kind(s)
            if s['id'] in chosen or role(ph) not in compatible[k] or d.get('style_role')=='citation':continue
            hit=flow.overlap(box,ph['box'])/(box[2]*box[3])
            if hit<.28 or box[2]>ph['box'][2]*1.52:continue
            merit=hit+min(1,box[2]*box[3]/12)+(1.6 if k!='text' else 0)
            possible.append((merit,s['id'],d))
        if possible:
            _,sid,d=max(possible,key=lambda t:t[0])
            d['slot']=ph['slot']
            chosen.add(sid)
    return mapping

def cover_space(page,l,head,first,area,rows):
    """Use a uniform, unoccupied cover canvas to keep the title and a short subtitle together."""
    if not head or not first or page.get('role')!='cover' or page.get('editorial') is False:return
    text=[r for r in rows if r[2].get('style_role')!='citation']
    if not 1<=len(text)<=3 or any(kind(r[0])!='text' or r[2].get('emphasis') for r in text):return
    short_author=(len(text)==1 and typography.attribution(text[0][0]['text']) and
                  not text[0][0].get('scripts') and not text[0][0].get('equations'))
    if short_author:
        s,rect,d,*_=text[0]
        sub=max(page.get('min_pt',15),round(d['pt']*.68))
        if sub<d['pt'] and (d['pt']+sub)*1.28+13<=rect[3]*72:d['attribution_pt']=sub
    x,y,w,h=area
    if any(r[1][2]<.94*w for r in text) or h<3.6:return
    bottom=min([y+h]+[r[1][1]-.1 for r in rows if r[2].get('style_role')=='citation'])
    if height(text)>.59*(bottom-y):return
    tb=first.get('box') or next((s['box'] for s in l['slots'] if s['slot']==first.get('slot')),None)
    if not tb:return
    bg=theme.background(l['profile'],area)
    if not bg or theme.background(l['profile'],tb)!=bg:return
    if len(head['text'].splitlines())!=1:return
    cap=w*3.85+5 if first.get('box') and short_author else w*3.25+6
    pts=[n for n in range(min(46,round(cap)),first['pt'],-1) if wraps(head['text'],w,n)==1]
    if not pts:return
    title=pts[0]
    ht=required(head['text'],w,title)+.065
    origin=tb[1]
    stack=[]
    for i,(s,b,d,_,_) in enumerate(text):
        stem=s['text']
        mark=d.get('style_role') in ('finding','lead')
        goal=round(title*(.82 if mark else .70))
        pt=max(d['pt'],min(36 if mark else 30,goal))
        lines=wraps(stem,w,pt)
        if lines>2:return
        if lines>len(stem.splitlines()) and not mark:
            pt=avoid_punctuation(stem,w,pt,d['pt'])
        if lines>len(stem.splitlines()) and mark:
            while pt>d['pt'] and wraps(stem,w,pt)>len(stem.splitlines()):pt-=1
        rh=required(stem,w,pt)+(.23 if short_author else .07)
        stack.append((b,d,pt,rh,short_author))
    free=bottom-origin-ht-sum(t[3] for t in stack)
    if free<.25*(len(text)+1):return
    gap=min(.58,free/(len(text)+1.65))
    start=origin+(free-gap*len(text))*(.485 if short_author else .40 if len(text)==1 else .32)
    r=[x,start,w,ht]
    zones=l['protected']+page.get('keep_clear',[])
    if any(flow.overlap(zone['box'],r)>.0001 for zone in zones):return
    if start+ht+gap<y:return
    first.update(box=rounded(r),pt=title)
    first.pop('measure',None)
    top=start+ht+gap
    for b,d,pt,rh,author in stack:
        b[:]=[x,top,w,rh]
        d.update(pt=pt,leading=1.06)
        d.pop('measure',None)
        if author:d['attribution_pt']=max(page.get('min_pt',15),round(pt*.72))
        top+=rh+gap
    return 'short academic cover'

def optimize(page,items,head,model,source_size):
    if any('children' in s or 'geometry' in s or 'rotation' in s or 'equations' in s
           or not s.get('box') or min(s['box'][2:])<=0 or
           (kind(s)=='text' and not s.get('text','').strip()) for s in items):return None
    if not items:return None
    classify(items,source_size)
    placements=regions(page,model,head)
    core=[s for s in items if s.get('rank')!='citation']
    media={kind(s) for s in core}-{'text'}
    small_table=(media=={'table'} and len(core)<=4 and
                 all(len(s['table'])<=4 and len(s['table'][0])<=(4 if model['size'][0]>11 else 3)
                     and not s.get('merged_cells') for s in core if kind(s)=='table'))
    page=dict(page,_table='table' in media,_short_table=small_table)
    if not page.get('_new') and page.get('editorial',True) and len(items)-len(core)<=2:
        if media=={'image'}:
            page['_panels']=panels(core)
            if not page['_panels'] and len(items)-len(core)<=1:page['_cover_image']=cover_with_image(core,page,head)
        elif not media:
            page['_pairs']=paired_rows(core)
            if not page['_pairs']:
                import comparisons
                page['_comparisons']=comparisons.detect(core)
        elif media=={'table'} and not page.get('preserve_table_style') and any(numeric_table(s) or quantity_table(s) for s in core):
            a,b,c,d=split(core)[0]
            page['_side_grid']=bool(b and c and (len(b)==1 and kind(b[0])=='table' or len(c)==1 and kind(c[0])=='table'))
    if page.get('_cover_image'):
        import comparisons
        placements=comparisons.safe_cover(page,model,placements)
    roomy=not media and len(core)<=7
    large=(small_table or 'chart' in media or 'table' in media and len(core)<=4 and model['size'][0]>11)
    options=[]
    for base,l,first,area,slots in placements[:6]:
        page['_full_width']=area[2]
        if page.get('_title_series') and page.get('editorial',True):
            import comparisons
            common=comparisons.align_title(page,l,head,first,area,family=True)
            if common:first,area=common
        if page.get('_comparisons'):
            page['_primary']=first.get('pt') if first else None
            if first and not first.get('title_series_size') and (page['_comparisons'][0] or first['pt']<28):
                alt=comparisons.align_title(page,l,head,first,area)
                if alt:
                    first,area=alt
                    page['_primary']=first['pt']
        best=None
        pattern=None
        if page.get('_cover_image'):
            page['_plate_edge']=plate_edge(l['profile'],*area,page['_cover_image'][2])
        variant=typography.editorial(items,page,area) if page.get('_new') and page.get('theme_emphasis',True) and page.get('inline_emphasis',True) else None
        sizes=([1.40,1.32,1.23] if roomy else [1.27,1.2] if large else [])+[1.13,1.06,1,.94,.88,.82,.76]
        for step in sizes:
            fractions=[.50,.55,.45,.59,.41,.62,.38,.535,.465]
            if page.get('_side_grid'):
                fractions+=[.66,.34,.69,.31,.64,.36]
                if any(quantity_table(s) for s in core):fractions+=[.60,.40,.61,.39]
            if media=={'image'} and any(re.search(r'[℃℉].*[℃℉]',o.get('text','')) for o in core):
                fractions+=[.405,.595]
            for ratio in fractions:
                attempt=stack(page,items,area,ratio,step)
                if not attempt:continue
                rows,score=attempt
                if l.get('view') and page.get('_side_grid'):
                    for source,rect,desc,_,_ in rows:
                        text=source.get('text','')
                        if desc.get('style_role') in ('body','finding') and '\n' in text:
                            score-=8*max(0,wraps(text,rect[2],desc['pt'])-len(text.splitlines()))
                if best is None or score>best[0]:best=(score,rows,step,ratio)
            if best and best[2]-step>.08:break
        if variant:
            for alt in [1.32,1.26,1.20,1.13]:
                result=stack(page,variant[0],area,.50,alt)
                if not result:continue
                rows,quality=result
                if any(d.get('term') and wraps(o['text'].split('\n')[1],r[2],d['pt'])>2 for o,r,d,_,_ in rows):continue
                best=(quality+10,rows,alt,.5)
                pattern=variant[1]
                break
        if not best:continue
        score,rows,step,ratio=best
        if page.get('_panels'):pattern='panel captions'
        if page.get('_cover_image'):pattern='illustrated cover'
        if page.get('_pairs'):pattern='label and explanation rows'
        if page.get('_comparisons'):pattern='comparisons by '+rows[0][2]['group_axis']
        if any(d.get('single_line_table') for _,_,d,*_ in rows):pattern='numeric table with commentary'
        if any(d.get('compact_grid') for _,_,d,*_ in rows):pattern='short full-width table'
        if any(d.get('quantities') for _,_,d,*_ in rows):pattern='quantity table with commentary'
        if any(d.get('broad_photo') for _,_,d,*_ in rows):pattern='photo above explanations'
        if not pattern:pattern=cover_space(page,l,head,first,area,rows)
        import hierarchy
        if pattern in (None,'short academic cover') and hierarchy.cover_heading(page,head,first,l,rows,area):
            pattern='short academic cover'
        if not pattern:
            adjusted=hierarchy.refine(page,rows,area,first)
            if adjusted:rows,pattern=adjusted
        mapping=bind(rows,l,slots,page)
        if pattern:
            for o,_,d,_,_ in rows:
                if o.get('term') or o.get('estimate'):d['flow_text']=o['text']
        if head:
            # Only an automatic single-line heading near its limit. Respect the
            # caller's floor, deliberate breaks and the shared series decision.
            if (first.get('box') and not any(first.get(k) for k in
                    ('measure','locked','title_series_size','cover_block')) and
                not head.get('scripts') and not head.get('equations')):
                t=head['text'];point=first['pt'];wide=first['box'][2]
                if (span:=mixed_span(t)) and wraps(t,wide,point)==1:
                    cap=floor((wide*72-6)/span)
                    if max(point*.9,page.get('title_min',19))<=cap<point:
                        first=dict(first,pt=cap)
            mapping={str(head['id']):first,**mapping}
        used=sum('slot' in d for d in mapping.values())
        score+=base+1.6*used
        if page.get('_cover_image') and not page.get('_plate_edge') and any(
            d.get('ink',{}).get('review') for _,_,d,*_ in rows):score-=18
        if not head or page.get('role')!='cover':
            score-=56*max(0,area[1]/model['size'][1]-.22)
        if slots and not any('slot' in d and d!=first for d in mapping.values()):score-=2.3
        info=dict(name=l['name'],strategy='hierarchy and columns',area=rounded(area),scale=step,
                  split=ratio,bindings=used,role=page.get('role','content'),source_order=list(map(int,mapping)))
        if l.get('view'):info['empty_render']=l['view']
        if pattern:info['composition']=pattern
        if l.get('illustration_title') is not None:
            info['cover_choice']='plain background with repositioned native title placeholder'
        options.append((score,dict(master=l['master'],layout=l['index'],map=mapping,layout_basis=info)))
    if not options and page.get('_comparisons'):
        # Avoid the ordinary two-column split when it would tear three groups apart.
        if len(page['_comparisons'][1])>2:return None
        return optimize({**page,'_comparisons':None,'editorial':False},items,head,model,source_size)
    if not options and (page.get('_panels') or page.get('_pairs') or page.get('_cover_image')):
        # A constrained layout can be too short for the preferred arrangement.
        fallback={k:v for k,v in page.items() if k not in ('_panels','_pairs','_cover_image','_plate_edge')}
        return optimize(dict(fallback,editorial=False),items,head,model,source_size)
    if not options:return None
    options.sort(key=lambda t:-t[0])
    choice=options[0][1]
    choice['layout_basis']['choices']=[dict(master=c['master'],layout=c['layout'],utility=round(u,2),
       bindings=c['layout_basis']['bindings'],scale=c['layout_basis']['scale']) for u,c in options[:3]]
    return choice
