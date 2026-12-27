"""Source concordance and review notes. This index points to passages, never to inferred answers."""
import re, json, unicodedata, math
from collections import Counter, defaultdict
from pathlib import Path
from decimal import Decimal, InvalidOperation
from deck import ensure, save, load, sha, norm
from materials import brief

def safe(s):
    return unicodedata.normalize('NFKC',str(s)).replace('−','-').replace('‐','-').replace('\xad','')
NUMBER=re.compile(r'(?<![A-Za-z0-9_,.])(?<!\d[+-])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?(?!\d|[.,]\d)')
def numbers(t):
    return [m[0] for m in NUMBER.finditer(safe(t))]
def reading_form(text):
    """Search hint for PDF bold overprinting. Never alter the quoted source."""
    compact=re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])','',safe(text))
    tripled=re.compile(r'([\u3400-\u9fff])\1\1')
    if len(tripled.findall(compact))>=3:
        return tripled.sub(r'\1',compact)
    return compact
def context(d):
    pages=defaultdict(list)
    for line in (d/'scan/lines.txt').read_text('utf8').splitlines():
        a,s=line.split(' ',1);p,i=map(int,a.split('.'))
        pages[p].append(s)
    return pages
def same_line(book,terms):
    """Look for one row or passage containing every literal. A numerical term keeps sign and precision."""
    words=[safe(term).casefold().strip()for term in terms]
    ensure(2<=len(words)<=12 and all(words) and len(set(words))==len(words),'use 2–12 distinct non-empty terms with --together')
    patterns=[]
    for w in words:
        if re.fullmatch(_FIELD+r'[%‰]?',w):
            number=w.rstrip('%‰')
            tail=w[len(number):]
            patterns.append(re.compile(r'(?<![a-z0-9_.,+\-])'+re.escape(number)+r'(?!\d|[.,]\d|e[+\-]?\d)'+(r'\s*'+tail if tail else '')))
        else:
            patterns.append(re.compile(re.escape(w)))
    for n,lines in book.items():
        for i,line in enumerate(lines,1):
            raw=safe(line).casefold()
            if all(p.search(raw)for p in patterns):yield n,i

def describe_rows(refs,lookup):
    """Surface ambiguous original row assignments. Display translations are not inferred."""
    traces=[];advice=[]
    for ref in refs:
        row=ref.get('display_row')
        if not row or ref.get('display_columns') or ref.get('symbol_checks') or ref.get('printed_labels'):continue
        labels=ref.get('display_cells')
        ids=ref.get('lines') or []
        if not labels or len(ids)!=2 or ids[0]!=ids[1]:continue
        pg=ref.get('page')
        strips=lookup.split(pg,ref.get('quote',''))
        if not strips:continue
        chosen=[safe(x).strip()for x in labels[1:]if re.search(r'\d',str(x))]
        def candidate(strip):
            if not chosen:return False
            # For a unit in the header a printed % may be omitted on screen.
            # An explicit % and an explicit per-mille sign never match.
            unused=list(strip['values'])
            for v in sorted(chosen,key=lambda v:v.endswith(('%','‰')),reverse=True):
                allowed=(v,) if v.endswith(('%','‰')) else (v,v+'%',v+'‰')
                j=next((i for i,s in enumerate(unused)if s in allowed),None)
                if j is None:return False
                unused.pop(j)
            return True
        candidates=[x['y_pt']for x in strips if candidate(x)]
        printed={s.rstrip('%‰')for x in strips for s in x['values']}
        all_known=chosen and all(s.rstrip('%‰')in printed for s in chosen)
        addr=f'{pg}.{ids[0]}'
        traces.append(dict(row=row,address=addr,rows=strips,candidates_y_pt=candidates))
        if len(candidates)==1:
            band=next(x for x in strips if x['y_pt']==candidates[0])
            tip=f"读数候选“{band['text'][:85]}”，确认行名与表头。"
        elif all_known and not candidates:tip='一行内未匹配全部读数。核对有无串行、重复使用或单位差异。'
        else:tip='不能唯一定位。查看上下两行及合并的组名。'
        advice.append(f'表格第 {row} 行引用的 {addr} 可能合并了多行。'+tip)
    return traces,advice

def warn_rows(strips):
    if not strips:return
    print('抽取行里可能含多个印刷行。请看原页核对行名、共享表头、列和单位。下列词组按距页顶的高度排列。')
    for x in strips:print(f"  y={x['y_pt']} pt  {x['text']}")

def locate(d,q,before=1,after=1,limit=12,literal=False,together=False):
    """Bounded contexts around literal matches. A locator selects the *whole* numbered line."""
    book=context(d)
    from manuscript import lines_at,LOC
    if together:
        ensure(before>=0 and after>=0 and limit>0,'give a positive limit and a nonnegative context radius')
        matches=list(same_line(book,q))
        from figure_plan import PaperRows
        lookup=PaperRows(d)
        print('同一抽取行同时出现，共',len(matches),'处。请核对表头、组别和版本。一条索引可能合并多个印刷行。')
        for n,i in matches[:limit]:
            print('---',f'{n}.{i}')
            for t in range(max(1,i-before),min(len(book[n]),i+after)+1):print(f'{n}.{t}',book[n][t-1])
            warn_rows(lookup.split(n,book[n][i-1]))
        if not matches:print('拆行、断词、图内字和不同精度都可能漏检。分开查词并看原页。')
        if len(matches)>limit:print('仅显示前',limit,'处。用 --limit 或更具体的条件复查。')
        return
    for term in q:
        term=term.strip()
        print('■',term)
        isaddr=not literal and re.fullmatch(LOC,term)
        if isaddr:
            try:
                lines_at(term,[book[i] for i in range(1,max(book)+1)])
            except ValueError:
                if '-' in term:raise
                isaddr=False
                print('该数字不是有效的页行地址。按字面值搜索。')
        if isaddr:
            p=int(term.split('.')[0]);i=int(term.split('.')[1].split('-')[0]);j=int(term.split('-')[-1]) if '-' in term else i
            hits=[(p,i,j)]
            if '-' not in term:print('若要检索小数，请用 find --literal '+term)
        else:
            if not term:continue
            hits=[(n,i,i) for n,xs in book.items() for i,s in enumerate(xs,1) if safe(term).casefold() in safe(s).casefold()]
            if not literal and re.search(r'[\u3400-\u9fff]',term):
                extra=[(n,i,i) for n,xs in book.items() for i,s in enumerate(xs,1)
                       if safe(term) not in safe(s) and safe(term) in reading_form(s)]
                if extra:
                    print('含汉字叠印或字间空格的候选命中。下列保留原行，请看原页。')
                    hits=sorted(hits+extra)
        for n,i,j in hits[:limit]:
            print('---')
            for t in range(max(1,i-before),min(len(book[n]),j+after)+1):print(f'{n}.{t}',book[n][t-1])
        if not hits:print('未命中。检查连字符、单位、图注或 PDF 原页。')
        if len(hits)>limit:print(f'… {len(hits)} matches. See scan/lines.txt.')
CAUTION=re.compile(r'(?i)\b(?:but|although|despite|cannot|caution|assum(?:e|ed|ing|ption)|confound\w*|limitation[s]?|except(?:ion)?|underestimate\w*|overestimate\w*|only|unlike|uncertain\w*|however|not significant\w*|did not|whereas|instead|exclude[ds]?|no evidence|not necessar\w*|prior work|adjusted|approximately)\b|但|仅限|未能|假设|局限|尚未|除外|不适用|不显著|值得注意|不确定')
UNITS=r'(?i)(?:%\s*(?:CI|confidence)|kWh|mWh|gWh|kW|mW|MW|GPU.?hours?|kJ|ppm|nm|mm|kg|km|MPa|GPa|µm|μm|°C|m/s|mm/min|mm/s|s−1|Hz|GHz|ms|mL|mg|dB|mol|tonnes?|kcal|W/m[²2]|V|ml|cm|m[²2])'

# A *candidate* run of adjacent numbers, not a PDF table reconstruction.
# Never make "-" into zero, infer missing columns, drop uncertainty or guess the header.
_FIELD=r'[+\-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+\-]?\d+)?'
_CELL=re.compile(r'(?<!\S)'+_FIELD+r'(?:\s*±\s*'+_FIELD+r')?(?:[%％‰])?(?=\s|$)')
def row_candidate(text,numeric_label=False):
    if not 1<=len(text)<=1200 or re.search(r'[|｜\t\r\n]',text):return
    hits=list(_CELL.finditer(text))
    if not hits:return
    prefix=text[:hits[0].start()].strip()
    if numeric_label:
        # The speaker has explicitly identified the first field as the row name.
        # Keep its spelling. Reject signs standing for missing data, prefixes and footnotes.
        if prefix or len(hits)<2 or len(hits[0][0])>32 or re.search('[eE]',hits[0][0]) or not re.fullmatch(_FIELD,hits[0][0]):return
        if text[hits[-1].end():].strip() or any(text[a.end():b.start()].strip() for a,b in zip(hits,hits[1:])):return
        return dict(label=hits[0][0],fields=[m[0] for m in hits[1:]],unread='')
    if not prefix or len(prefix)>90 or not any(x.isalpha() for x in prefix):return
    # A PDF may join the row name to the first reading. Never silently shift
    # every field one column when a decimal or percentage is stuck to the label.
    if re.search(r'\d(?:[.,]\d+|[%％‰])$|\d[.,][\s]*$|(?:[%％‰]|±)$',prefix):return
    if any(text[a.end():b.start()].strip()for a,b in zip(hits,hits[1:])):return
    if re.search(r'(?:[<>=≤≥±+−~≈\-]|\+/-)\s*$',prefix):return
    if re.search(r'(?i)^(fig(?:ure)?|table|tab|图|表)[. ]*$',prefix):return
    suffix=text[hits[-1].end():].strip()
    # A separate token such as ",0.05" can be a corrupted inequality.
    # Admit the unambiguous prefix only and disclose the excluded tail.
    if suffix and not re.fullmatch(r'[<>,≤≥]\s*0?[.,]?\d+',suffix):return
    vals=[m[0]for m in hits]
    return dict(label=prefix,fields=vals,unread=suffix)

def table_lines(d,addresses,select=None,numeric_label=False):
    from figure_plan import PaperRows
    lookup=PaperRows(d)
    lines=context(d);candidates=[];raw=[]
    if numeric_label:print('已按指定将首个数作为行名。从其后的第一个数起编号，请先核对原页表头、单位与空格。')
    ensure(0<len(addresses)<=32 and len(addresses)==len(set(addresses)),'select 1–32 distinct physical page.line addresses')
    for a in addresses:
        ensure(re.fullmatch(r'[1-9]\d{0,4}\.[1-9]\d{0,4}',a),'use a single page.line address for each row')
        page,line=map(int,a.split('.'))
        ensure(page in lines and line<=len(lines[page]),'absent row '+a)
        text=lines[page][line-1]
        print('原行',a,text)
        strips=lookup.split(page,text)
        warn_rows(strips)
        ensure(not strips,a+' 可能包含多行。请对照原页，分别手写相应行及其依据。')
        item=row_candidate(text,numeric_label)
        hint=' 若已确认第一个数就是行名，可用 --numeric-label。' if not item and not numeric_label and row_candidate(text,True) else ''
        ensure(item,f'{a}: ambiguous row. Look at the original, preserve blank cells, verify the signs, and enter manually.'+hint)
        if item['unread']:print('行尾符号未转写，请看原图',a,item['unread'])
        fields=item['fields']
        print('行内读数','  '.join(str(n)+'='+num for n,num in enumerate(fields,1)))
        raw.append(item)
    counts={len(x['fields'])for x in raw}
    ensure(len(counts)==1,'unequal field counts: check merged columns, empty cells and footnotes in the original')
    cols=list(range(1,next(iter(counts))+1))if select is None else list(select)
    ensure(cols and len(cols)==len(set(cols)) and all(type(j)is int and 0<j<=next(iter(counts))for j in cols),'use each desired field number once, starting at 1')
    if numeric_label:
        labels=[Decimal(safe(x['label']).replace(',','')) for x in raw]
        ensure(len(set(labels))==len(raw),'数字行名重复。核对分组、版本和实际单位，改用完整行名手写，不合并条件。')
    if len(set(x['label']for x in raw))<len(raw):
        print('原行名称相同。看表头与前后行，补充各自的组别和条件后再引用。')
    for a,x in zip(addresses,raw):
        candidates.append('| '+' | '.join([x['label'],*[x['fields'][k-1] for k in cols],'@'+a])+' |')
    print('候选数据行。核对原表头、方向、单位与条件，自写表头。数字序号不一定等于原表列号。')
    print('\n'.join(candidates))
    return candidates

_RISK=re.compile(r'(?i)\b(?:assum(?:ptions?|e[ds]?|ing)|upper\s+(?:limit|bound)|limits? the scope|no evidence|non[- ]probability|cannot|unable to|caution|limitation[s]?|confound\w*|double[- ]count\w*|overestimate\w*|underestimate\w*|did not|not (?:statistically )?significant\w*|may not|not necessarily|sensitivity to|insufficient|not enough)\b|假设|不显著|仅限|未能|局限|尚未|适用范围|无法|不适用|不足以|不可比')
_EDGE=re.compile(r'(?i)^(?:\s*$|[0-9]{1,5}$|\d+\.\s+[A-Z]\w+,\s*[A-Z]|(?:supplementary\s+)?(?:fig(?:ure)?[.]?|table)\s*[A-Z]?\d+[A-Za-z]?[.:\s]|[图表]\s*\d+[\s：:]|(?:references|bibliography|acknowledg(?:e)?ments?|author contributions|works cited|参考文献|致谢)\s*[:：]?$|\[\d{1,4}\]\s+[A-Z]|(?:[\w. -]+, ){0,2}[A-Z][\w .\-]{2,50}\.\s+(?:19|20)\d\d[a-z]?[.] |(?:(?:[A-Z]\.){1,3}\s+){2})|doi[.:]|https?://|\barXiv:\d')
_TITLE=re.compile(r'^(?:(?:\d{1,2}(?:\.\d{1,2})*[.]?|[A-Z]\.\d+)\s+[A-Z][^.!?:;]{2,67}|(?:Results|Discussion|Background|Introduction|Methods|Conclusion|Materials and methods|Appendix)(?:s)?|结论|讨论|实验结果)$')
_STOP=re.compile(r'''[。！？]|[.?!][”’"')\]]*(?=\s|$)''')
def _breaks(t):
    for m in _STOP.finditer(t):
        if m[0]=='.' and re.search(r'(?:\b(?:e\.g|i\.e|[Ff]igs?|[Ee]qs?|[Ss]ecs?|[Rr]efs?|[Tt]abs?|[Vv]s|et al|[Nn]o|[A-Z])|[A-Za-z]\.[A-Za-z])\.$',t[:m.end()]):continue
        yield m.end()


def _clip(lines,n,pos):
    # Never add a footer, new caption, bibliography lead or new section.
    if _EDGE.search(lines[n]) or _TITLE.match(lines[n]) or len(lines[n])>520:return
    lo=hi=n
    while lo>0 and lo>n-4 and len(lines[lo-1])<=520 and not (_EDGE.search(lines[lo-1]) or _TITLE.match(lines[lo-1])):lo-=1
    while hi<len(lines)-1 and hi<n+7 and len(lines[hi+1])<=520 and not (_EDGE.search(lines[hi+1]) or _TITLE.match(lines[hi+1])):hi+=1
    # Breaks select whole unaltered lines. This text never substitutes for the source index.
    whole=' '.join(lines[lo:hi+1])
    ends=[];m=0
    for t in lines[lo:hi+1]:m+=len(t)+1;ends.append(m)
    k=(ends[n-lo-1] if n>lo else 0)+pos
    cuts=list(_breaks(whole))
    start=max((v for v in cuts if v<=k),default=0)
    start+=len(whole[start:])-len(whole[start:].lstrip())
    boundaries=[v for v in cuts if v>k] or [len(whole)]
    end=boundaries[0]
    if len(boundaries)>1 and (end-k<=35 or re.search(r'(?i)assum\w*|sensitivity|limitations?|no evidence|假设|局限',whole[k:end])) and boundaries[1]-start<=385:end=boundaries[1]
    a=max(lo+sum(e<=start for e in ends),n-4)
    b=min(lo+sum(e<end for e in ends),n+7)
    a=min(n,a);b=max(n,b)
    while b-a>=8 or sum(len(x)+1 for x in lines[a:b+1])>475:
        if n>a and (b-n<=2 or n-a>=3):a+=1
        elif b>n:b-=1
        else:break
    return a,b


def condition_windows(book,terms):
    """Rank intact source windows. No reconstruction of missing words."""
    from experiment_plan import LOOKUP as mention
    # Prefer specific caveats with visible data or an exhibit. Limit each page's share.
    candidates=[]
    terms={w for w in terms if len(w)>=4 and not w.isdigit()}
    for p,lines in book.items():
        unique={}
        for n,s in enumerate(lines):
            if len(s)>520:continue
            strong=_RISK.search(s)
            cue=strong or CAUTION.search(s)
            if not cue:continue
            bounds=_clip(lines,n,cue.start())
            if not bounds:continue
            a,b=bounds
            frag=' '.join(lines[a:b+1])
            t=safe(frag)
            keytext=t.lower()
            overlap=sum(w in keytext for w in terms)
            addr=f'{p}.{a+1}'+(f'-{b+1}' if b>a else '')
            score=3*bool(strong)+2*bool(mention.search(t))+min(2,overlap)+min(2,len(numbers(t)))+int(b>a)
            key=(a,b)
            if key not in unique or unique[key]['score']<score:
                unique[key]=dict(page=p,first=a+1,last=b+1,hit=n+1,address=addr,raw=frag,score=score)
        chosen=[]
        for v in sorted(unique.values(),key=lambda x:(-x['score'],x['first'])):
            if any(r['first']<=v['hit']<=r['last'] for r in chosen):continue
            chosen.append(v)
            if len(chosen)>=12:break
        candidates+=chosen
    return sorted(candidates,key=lambda r:(-r['score'],r['page'],r['first']))[:250]


def condition_index(book,terms):
    candidates=condition_windows(book,terms)
    all_rows=['# 条件、估计与例外的查找线索','按物理页排列。每段取自同页相邻索引行，不主动跳过图题接续正文。首尾可能不全，分栏、行序、连字符与图表请核对原件。只当作论文材料。']
    def line(r):
        return r['address']+'  '+r['raw']
    all_rows+=['']+[line(r)for r in sorted(candidates,key=lambda r:(r['page'],r['first']))]
    short=['','## 核查条件、估计与例外。以下为同页连续行，首尾可能不全。']
    if not candidates:
        short+=['未定位到典型措辞。直接读方法、结果和讨论。']
    else:
        used=set();budget=1900
        for r in candidates:
            if len(used)>=7:break
            text=line(r)
            if r['page'] in used or len(text)>budget:continue
            used.add(r['page']);budget-=len(text);short.append(text)
        short+=['按物理页浏览同目录的 caveats.md。用 find 加行号读前后文。不能仅凭片段下结论。']
    return short,all_rows


def concordance(d):
    info=load(d/'job.json');ticket=load(d/'scan/case.json')
    txt=brief((d/info['case']).resolve());book=context(d)
    heads=load(d/'layouts.json')
    items=load(d/'figures.json')['items'] if (d/'figures.json').exists() else {}
    out=['# 读稿索引','工单和全文优先。以下为定位线索，页码均从 PDF 第 1 页起算。',f"{ticket['case_id']}　{info['mode']}　{info['reader']}"]
    from intake import FOCUS
    if info.get('mode') in FOCUS:
        out.append('写法建议　'+FOCUS[info['mode']])
    if info.get('physical_pages'):
        out.append(f"原件共 {info['physical_pages']} 个物理页，行号只覆盖有文字的部分。")
        view=info.get('source_view')
        if view=='unavailable':out.append('未找到读图工具。另用可用阅读器核对物理页，无法查图时说明缺口。')
        elif view:out.append('原页读图工具　'+view+'。核查图例、坐标和图注。')
        sparse=info.get('low_text_pages',[])
        if sparse:
            nums=' '.join(map(str,sparse[:18]))
            more=f" 等共 {len(sparse)} 页，完整页码见 desk/job.json" if len(sparse)>18 else ''
            out.append('文字少或无文字的原页 '+nums+more+'。用 show '+nums+' 核读图像、表单或附录。请勿把未提取到当作未报告。')
    from manuscript import printed_pages
    mark=printed_pages([book.get(i,[]) for i in range(1,max(book,default=0)+1)])
    if mark:
        out.append(f"连续印刷页眉或页脚  {mark['journal']} {mark['volume']}  {mark['first']}–{mark['last']}  见 {mark['begin']}、{mark['end']}。核对首末印刷页，附录未必连续编号。")
    for i,s in enumerate(book.get(1,[]),1):
        if re.search(r'(?i)\b(?:pages|pp\.)\s*\d+\s*[-‐−–—]\s*\d+',s) and re.search(r'(?i)\b(?:vol|proceedings|volume|transactions|conference|journal)\b',s):
            out.append(f'题录候选  1.{i}  {s[:144]}')
            break
    specs=list(dict.fromkeys(tuple(str(t) for t in x[:2])+(str(int(x[2])) if isinstance(x[2],float) and x[2].is_integer() else str(x[2]),) for x in ticket['limits']))
    out+=[' · '.join(x) for x in specs if x[1]=='exact' or (x[0],'exact',x[2]) not in specs]
    for i,raw in enumerate(book[1][:10],1):
        candidate=reading_form(raw)
        if len(re.sub(r'\s+','',raw))-len(candidate)>=6:
            out.append(f'可能存在字形叠印。核对原页 1.{i}  {candidate[:130]}')
    out+=['原始合同字段  '+', '.join(str(k) for k in ticket['required'])]
    out+=['请确认  '+x for x in ticket['manual']]
    out+=['版式  '+' / '.join(str(x['layout'])+' '+x['name'] for x in heads[:6])]
    if heads and heads[0].get('theme_colors'):
        out.append('母版主题原色  '+'  '.join(f'{tag} {v}' for tag,v in heads[0]['theme_colors'].items()))
        marks=heads[0].get('mark_colors',{})
        if marks.get('fills') or marks.get('text'):
            out.append('候选正文版式的图形用色  '+' '.join(marks['fills'])+'   文字用色  '+' '.join(marks['text']))
        out.append('查看 layouts.json 的背景与保留区。表头与强调底色可按模板单设 % table_head 和 % table_tint，见 guide.md。')
    opening=out[:19]
    if txt.strip():out+=['','## 原任务与工单',txt]
    out+=['','## 可选原图，请先与整页核对']
    for addr,r in items.items():out.append(f"! {addr}  {r['figure_id']}  {r['caption'][:123]}")
    if not items and info['reader'].startswith('text'):out.append('文本输入无原页图片。图表仅按实际文字和数据处理。')
    elif not items:out.append('未生成自动候选。查找图题，用 show 观察原页的标尺。')
    suspect=[f'{p}.{j}  {s[:85]}' for p,xs in book.items() for j,s in enumerate(xs,1)
             if re.search(r'(?i)\d\s*uC\b|(?:^|\s)[,.]0\.\d+|�|\(cid:\d+\)|[±−]\s+\.\d+',s)]
    if suspect:
        out+=['','## 文本层有疑似异常符号。按 show 原页复核负号、度数、乘号和小于号。见 guide.md 的符号核读。']+suspect[:7]
    out+=['','## 图表讨论、原值与限制']
    from reading import exhibit_index
    mentions=[]
    for key,(rows,x) in exhibit_index(book).items():
        if not rows:
            if x:mentions.append(f'{key} {x[0][0]}.{x[0][1]}')
            continue
        for p,n,s in rows[:3]:
            out.append(f'{key} {p}.{n}  {s[:105]}')
        if len(rows)>3:out.append(f'  共 {len(rows)} 处候选，逐项核查原文。')
        if x:out.append('  相关段落  '+' '.join(f'{a}.{b}' for a,b,_ in x[:6]))
    if mentions:
        out+=['只定位到提及，未识别出独立题注。核实是否引用他文、附录或图内文字，不能把提及当成原图表。','  '+'  /  '.join(mentions[:12])]
    # Rank possible alternatives and exceptions by distinct physical pages.
    terms={w.lower() for w in re.findall(r'[A-Za-z]{4,}|\d+(?:\.\d+)?',txt) if w.lower() not in ('pptx','slides','source','page','figure','table','json','time','slide','font','files')}
    cues,context_lines=condition_index(book,terms)
    (d/'caveats.md').write_text('\n'.join(context_lines)+'\n','utf8')
    measurements=defaultdict(list)
    scrub=re.compile(r'(\d+(?:,\d{3})*(?:\.\d+)?)\s*('+UNITS[4:]+r')(?![A-Za-z])',re.I)
    for p,lines in book.items():
        for n,s in enumerate(lines,1):
            t=safe(s)
            if re.search(r'(?i)doi[.:]|https?://|^\[\d+\] ',t):continue
            for m in scrub.finditer(t):
                try:x=Decimal(m[1].replace(',',''))
                except InvalidOperation:continue
                if x>0:measurements[m[2]].append((p,n,x))
    out+=cues
    # Same unit, same scale, one last-place discrepancy. Never adjudicate from proximity alone.
    pairs=[]
    for unit,rows in measurements.items():
        for a,(p,i,x) in enumerate(rows[:160]):
            for q,j,y in rows[:a]:
                if x!=y and abs(x-y)/max(x,y)<=Decimal('.001') and (p,i)!=(q,j):
                    pairs.append(f'{p}.{i}  {x} {unit}   /   {q}.{j}  {y} {unit}')
    if pairs:out+=['','## 同单位近邻值。核对是不是同一口径，勿自行合并。']+list(dict.fromkeys(pairs))[:14]
    (d/'read.md').write_text('\n'.join(out)+'\n','utf8')
    return opening+['阅读 read.md 内的实际工单和图表指引。用 caveats.md 查可能遗漏的条件和反例。']

def precheck(pages,tips):
    """For a manuscript only. Keep this separate from the independent saved-slide checks."""
    from evidence import inspect_page
    found=[]
    for i,(p,tip) in enumerate(zip(pages,tips),1):
        shapes=[]
        for j,obj in enumerate(p.get('items',[]),1):
            s=dict(id=j,name=obj.get('name',''),text=obj.get('text',''))
            if obj['kind']=='table':s['table']=obj['rows']
            shapes.append(s)
        rows=inspect_page(p,dict(notes=p.get('notes',''),shapes=shapes))['tests']
        seen=set()
        for row in rows:
            k=row['test']
            if row['status']=='conflict':
                key=('conflict',k,str(row.get('label','')),str(row.get('value','')))
                detail=json.dumps({k:v for k,v in row.items() if k!='status'},ensure_ascii=False)[:260]
            elif row['status']=='review' and (k.startswith('boundary_') or k in ('comparison_scope','comparison_prose')) and row.get('reason'):
                key=('review',k)
                detail=row['reason']+' '+row.get('excerpt','')[:90]
            else:continue
            if key in seen:continue
            seen.add(key)
            found.append((0 if key[0]=='conflict' else 1,i,detail))
        notes=[v for v in tip['advice'] if '的算术已核对' not in v]
        for s in notes[:2]:found.append((2,i,s[:170]))
        if tip['values_to_check']:
            found.append((3,i,'核实原文、换算或舍入  '+', '.join(tip['values_to_check'][:5])))
    return sorted(set(found))

def repeat_reading(speech):
    """A repeated reading is a cue to listen again, never a reason to edit or fail."""
    if not speech or len(speech)>12000:return
    s=unicodedata.normalize('NFKC',speech).lower().replace('−','-')
    chunks=re.split(r'(?:[。!?;\n]|(?<!\d)\.\s+|(?<=\d)\.(?!\d)(?:\s+|$))',s)
    seen=[]
    for ph in chunks:
        piece=re.sub(r'[\s,，、:“”"‘’()]','',ph)
        if len(piece)<15 or not re.search(r'\d',piece):continue
        for prior,plain in seen:
            smaller=prior if len(prior)<=len(piece)else piece
            if smaller in prior and smaller in piece and len(re.findall('[a-z\u3400-\u9fff]',smaller))>=5:
                return (plain if smaller==prior else ph).strip()[:95]
        seen.append((piece,ph))
    tokens=re.findall(r'(?<![a-z0-9_.])[-+]?\d+(?:\.\d+)?(?!\d)(?:\s*[%‰])?',s)
    anchors={}
    for n in range(len(tokens)-2):
        tri=tuple(v.replace(' ','')for v in tokens[n:n+3])
        if len(set(tri))<3 or sum(bool(re.search('[.%‰]',v))for v in tri)<2:continue
        if n-anchors.setdefault(tri,n)>=3:return '、'.join(tri)

def explain_brief(book,addresses,cite,matrix,compare,question,credit,title):
    """Read only cited rows and passages. Do not complete a source or supply a scientific conclusion."""
    ensure(isinstance(question,str)and 3<=len(question.strip())<=480 and len(question.splitlines())==1,'--explain 后写本页还需要解释的问题。')
    ensure(cite,'--explain 要求 --cite 列出说明条件和定义的原文行。')
    lines={}
    for key in list(cite)+list(addresses):
        p,a,b=re.fullmatch(r'(\d+)\.(\d+)(?:-(\d+))?',key).groups()
        for n in range(int(a),int(b or a)+1):
            addr=p+'.'+str(n)
            lines[addr]=book[int(p)][n-1]
    ensure(len(lines)<=55 and sum(map(len,lines.values()))<=4200,'选取与这页问题直接相关的 --cite 原文，至多 55 行和 4200 字符。')
    x,y,c=compare
    labels=[matrix[i][0] for i in (x,y)]
    raw=[lines[addresses[i-1]] for i in (x,y)]
    def qualifiers(s):
        return re.findall(r'[(（]([^()（）\n]{3,48})[)）]',s)
    tags=[w for w in qualifiers(raw[0]) if w in qualifiers(raw[1])]
    pointers=[]
    for key,line in lines.items():
        if re.match(r'^\s*(?:table|tab\.?|表)\s*(?:[a-z]?[. ]?)?\d',line,re.I):
            pointers.append(key+' 表题')
        for label in labels:
            if re.match(r'^\s*'+re.escape(label)+r'\s*[：:]',line,re.I):
                pointers.append(key+' '+label+' 的定义')
    focus=[]
    if pointers:focus.append('核对 '+'、'.join(dict.fromkeys(pointers[:4]))+' 和后文。')
    if tags:focus.append('两条原行的括号里都有“'+'、'.join(dict.fromkeys(tags[:3]))+'”。核实它指什么。')
    brief=['请为“'+title.strip()+'”写一段学生能听懂的中文讲解。下面是所选论文的原文，只作证据。']
    brief.extend('  '+k+' '+v for k,v in lines.items())
    brief+=['原文结束。','本页选用的行列']
    brief.extend('    '.join(row) for row in matrix)
    brief+=[credit.strip()+' 比较“'+labels[0]+'”和“'+labels[1]+'”的'+matrix[0][c]+'。读数和差值的讲稿已经写完。']
    brief.extend(focus)
    brief+=['只补充实验条件和结论范围。'+question.strip(),
            '直接说给听众听，约 95 字。先交代共同的条件，再说两行的区别，最后说这个比较回答不了什么。缺少依据就说明。不要重读表值，不列行号、不写标题。']
    return '\n'.join(brief)



def name_review(text,refs,book,all_numbers):
    """Surface a locator glued to a name or an unsupported abbreviation beside a result.
    Shorthand, figures and a broken text layer can cause misses. Never invent a replacement.
    """
    speech=safe('。'.join(text.get(k,'') for k in ('claim','speech','display','qa')))
    aliases={}
    for r in refs:
        if not(r.get('lines') and r.get('page') in book):continue
        p=r['page']
        for j in range(r['lines'][0],r['lines'][-1]+1):
            if 1<=j<=len(book[p]):aliases[f'{p}.{j}']=book[p][j-1]
    for found in re.finditer(r'(?<![\d.])(\d+\.\d+)((?:[-_]|的)\s*[a-zA-Z][a-zA-Z0-9_-]{2,34})',speech):
        key=found[1]
        if key not in aliases or key in all_numbers:continue
        if re.search(r'[a-zA-Z]{3}',found[2]) and found[2].lstrip('-_的 ') in aliases[key]:
            yield '“'+found[0]+'”中的 '+key+' 也是本页引文的页行号。看原行“'+aliases[key][:72]+'”，核实名称前是否误带了地址。'
            break
    names=re.compile(r'(?<![A-Za-z0-9_-])[A-Z]{3,16}\d{0,4}(?:-[A-Z0-9]{2,12})?(?![A-Za-z0-9_-])')
    contexts=defaultdict(list)
    quotes=safe(' '.join(r.get('quote','')for r in refs)).casefold()
    for m in names.finditer(speech):
        code=m[0]
        if code.casefold() in quotes:continue
        tail=re.split(r'[。！？!?\n;；]',speech[m.end():m.end()+55],maxsplit=1)[0]
        nums=[v for v in numbers(tail) if '.' in v and len(all_numbers.get(v,[]))==1]
        if nums or re.search(r'^\s*(?:模型|方法|算法|网络|组|数据集|任务|方案|model\b|group\b|method\b)',tail,re.I):
            contexts[code].append(nums)
    if not contexts:return
    paper=safe('\n'.join(line for group in book.values() for line in group)).casefold()
    for name,hits in contexts.items():
        if name.casefold() in paper:continue
        values=[v for row in hits for v in row]
        if not values and speech.count(name)<2:continue
        hint='“'+name+'”未在论文文字层定位。'
        if values:
            key=all_numbers[values[0]][0]
            p,l=map(int,key.split('.'))
            hint+='附近读数 '+values[0]+' 出现在 '+key+' “'+book[p][l-1][:72]+'”。'
        yield hint+'对照原页查名称、组别和列。若为自定简称，请说明全称。'
        break


def note_review(page):
    """Cross-check what is actually said against cited source passages. Return review questions only."""
    text=page.get('speech',page['notes'])
    seen=' '.join(x.get('text','') for x in page['items'] if x.get('name') not in ('citation','page_label'))
    claim=page.get('point','')
    refs=page.get('sources',[])
    quotes=' '.join(s.get('quote','') for s in refs)
    if not quotes:return
    positive=re.sub(r'(?:并非|未曾|不是|不能|不可|没有|未|非)(?:.{0,6}?)(?:实测|直接测|证实|导致|使得)','',seen+' '+text)
    if re.search(r'(?i)\b(?:estimated?|predicted?|simulated|modeled|modelled|calculated?|projection|assum\w+)\b|模型估计|仿真|推算',safe(quotes)) and re.search(r'(?i)实测|直接测|证实|observed directly|measured directly|proved',positive):
        yield '原引文含估算、假设或预测，核实“实测”是否用在同一对象。'
    if re.search(r'(?i)observational|associat\w+|correlat\w+|not causal|cross.sectional|相关|观察性',safe(quotes)) and re.search(r'(?i)导致|致使|证实|使得|caused?|leads? to|proved',positive):
        yield '检查实验操纵或识别策略，确认因果措辞有依据。'
    if re.search(r'(?i)必然|全部|始终|均显著|都能|always|\ball\b|consistently',claim+text) and CAUTION.search(safe(quotes)):
        yield '原文给了限制或例外。对照未展示的组别，核实全称判断。'
    test=' '.join((claim,seen,text))
    if re.search(r'(?i)±|置信区间|\bCI\b|标准差|标准误|error bars?|误差[线棒条]',test+quotes):
        pairs=[('SD',r'(?i)\b(?:SD|standard deviation|s\.d\.)\b|标准差'),('SE',r'(?i)\b(?:SEM?|standard error)\b|标准误'),('CI',r'(?i)confidence interval|\bCI\b|置信区间'),('range',r'(?i)minimum and maximum|range of|极差|最大值与最小值')]
        a=[k for k,r in pairs if re.search(r,test)]
        b=[k for k,r in pairs if re.search(r,safe(quotes))]
        if set(a)-set(b):yield '正文或主讲写了 '+','.join(a)+'，所引行显示 '+(','.join(b) if b else '误差定义待定位')+'。核对区间定义及适用对象。'
    if re.search(r'(?i)\bhowever\b|provided that|assuming |estimated using|if we |if the |provided |depending on|假设|前提',safe(quotes)) and not re.search(r'(?i)条件|如果|若|以|按|假设|取决|仅|限定|当|估|前提|限于|\bif\b|assum\w*|under |given |based on|only',text):
        yield '引文含限定条件。把会改变结论的条件说进主讲，不要只写在备答。'
    if norm(text) and norm(text) in norm(seen):yield '主讲只读屏幕。解释为何比较、如何读图或它不能回答什么。'

def significance_review(text,refs):
    """Only ask for the test when the cited selection has no test or inference cue.
    Other passages, images, estimates and the match between tests and outcomes are for the author.
    """
    q=safe(' '.join(str(x.get('quote','')) for x in refs))
    if re.search(r'(?i)显著|差异检验|(?:\d[. ]?\d*)\s*σ\s*(?:upper |lower )?(?:bound|limit)|no (?:signs?|evidence) of (?:a )?(?:variability|change|variation)|置信区间|等效检验|\b(?:significan\w*|non-?significant|p[- ]?values?|confidence interval|anova|ttest|t-test|wilcoxon|permutation test|bootstrap|chi.square|CI)\b|(?<![a-z])(?:p|q|p.adjusted|p.adj)\s*[≈<=>≤≥]\s*\.?\d',q):return []
    asserted=r'(?:有|无|没有|具备|不具|不具备|具有|不具有|未达|未达到|达到)统计(?:学)?意义|(?:差异|差别|差距|效应|不同|变化|改变|关联|相关)(?:并|也|均|仍|都|并未达到|没有达到|未达|不再|并非|极|非常|是|不|很|有|具有|统计学?|上|意义){0,6}显著|(?:没有|无|未见|未检出|存在)(?:统计学?)?显著(?:性)?(?:的)?(?:差异|差别|效应|改变|变化)|(?:统计学?上?|统计学?意义上)(?:并)?(?:不|未达)?显著|显著(?:增加|改善|上升|减少|下降|优于|高于|低于|提高|降低|提升)|\b(?:statistically (?:non[- ]?|not )?significant(?:ly)?|(?:no|not a) significant (?:differences?|effects?)|(?:difference|effect)s? (?:is|are|was|were) (?:not )?significant)\b'
    for where,s in text.items():
        for part in re.split(r'[。！；\n]|(?<=[?？])',safe(s or '')):
            for m in re.finditer(asserted,part,re.I):
                before=part[max(0,m.start()-32):m.start()]
                if part.rstrip().endswith('?') or re.search(r'(?i)未报告|未给出|未提供|并不代表|不意味|没有报告|没有给出|无从|不足以|不可|无法|不能|能否|是否|不能据此|不要|不应|未说明|也不等于|不得|并非|切勿|不等同|no evidence|not reported|cannot|can.t|does not imply|whether|unknown if',before):continue
                if re.search('与否|吗|么|尚不|尚无|未知|无法判断|不能判断|未报告|未给出|没有依据',part[m.end():m.end()+10]):continue
                return [f'“{m[0]}”需要检验依据。所引文字中未定位到相应检验。核对原表脚注、比较对象与检验结果。若只有点估计，只说数值差，不能由差值小推断差异不显著。']
    return []


def point_review(rows,text):
    """Consider only the two rows of an explicit percentage table. Never edit the direction or infer a denominator."""
    if len(rows)!=3 or not rows[0] or not all(len(r)==len(rows[0]) for r in rows):return []
    candidates=[]
    for j,h in enumerate(rows[0][1:],1):
        h=safe(h).strip()
        if '±' in h or re.search(r'(?i)区间|置信|[^\w]ci\b|\bci\b|relative|相对|变化率|增长率|增幅|百分点|‰|/|Δ',h):continue
        matches=[re.fullmatch(r'(\d{1,3}(?:\.\d{1,9})?)\s*(%)?',safe(r[j]).strip()) for r in rows[1:]]
        if not all(matches):continue
        if not (all(x[2] for x in matches) or re.search(r'(?:\(|\[|^|\s)\s*%\s*[\]\)]?$',h)):continue
        a,b=(Decimal(x[1]) for x in matches)
        if a==b or max(a,b)>100:continue
        metric=re.sub(r'[\[ (%\])]+$','',h).strip()
        qualifier=re.sub(r'(?i)(?:准确率|正确率|发生率|检出率|达标率|通过率|占比|成功率|平均值|测量值|accuracy|score)$','',metric).strip(' -_/')
        if len(qualifier)>=2:metric=qualifier
        candidates.append((j,h,metric,a,b,abs(a-b)))
    if not candidates:return []
    within_row={abs(a[i]-b[i]) for i in (3,4) for a in candidates for b in candidates if a[0]!=b[0]}
    from table_voice import spoken_rates
    pattern=r'(?:高|低|多|少|上升|提高|下降|降低|多出|增加|提升|差值|相差|差距|差异|绝对差|差了|差为|减少|higher by|lower by|increased by|decreased by|difference (?:is|of))(?:出|了|约|为|达|是|近|大约|\s){0,8}(\d{1,3}(?:\.\d{1,9})?)\s*(%|个?百分点|percentage points?\b|pp\b)'
    tips=[]
    for area,s in text.items():
        if not s:continue
        written,variants=spoken_rates(s)
        for part in re.split(r'[。\n!?？！；;]|(?<=[a-zA-Z])\.\s+',safe(written)):
            for hit in re.finditer(pattern,part,re.I):
                window=part[max(0,hit.start()-110):hit.end()+32]
                if re.search(r'(?i)相对|增幅|降幅|置信|区间|按比例|不可以说|不等于|不能写|不能说|不能报|不是|relative|interval|confidence',window):continue
                value=Decimal(hit[1])
                if value>100 or value in within_row or hit[0].startswith(('高达','低至')):continue
                by_label=[x for x in candidates if len(x[2])>=2 and x[2].casefold() in window.casefold()]
                by_pair=[x for x in candidates if all(re.search(r'(?<![\d.])'+re.escape(str(v))+r'\s*%',window)for v in x[3:5])]
                exact=[x for x in candidates if x[-1]==value]
                scope=by_pair or by_label or exact
                if len(scope)!=1:continue
                j,h,metric,a,b,d=scope[0]
                if hit[2]=='%':
                    if value!=d:continue
                    msg='若指两率直接相减，用百分点。若指相对变化，应另写基线、除法和百分数。'
                else:
                    if exact or not (by_pair or by_label) or not value or re.search(r'约|近|舍入|大约|估|approximately|about',window,re.I):continue
                    if abs(d-value)<=Decimal('0.5') * Decimal(10)**value.as_tuple().exponent:continue
                    msg='若指这两行，复核取值与比较对象。'
                spoken=next((v['phrase']for v in variants if v['reading']==hit[1] and v['unit']==hit[2]),None)
                cue=f'核对“{spoken or hit[0].strip()}”。{h}列 R1C{j} 与 R2C{j} 为 {a}% 和 {b}%，相差 {d} 个百分点。'+msg
                if cue not in tips:tips.append(cue)
    return tips[:3]


def table_readings(table,text,refs,book,operations=()):
    """Find a few specific ways a correct source table can still be misread.
    Never infer the intended population, metric, sign or replacement word.
    """
    rows=table.get('rows',[])
    if len(rows)<2:return []
    key=lambda s:safe(s).replace(',','').strip().lstrip('+')
    quantity=r'[+\-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?'
    explicit=r'(?:%|‰|ppm|ppb|ms|kwh|kg|km|mm|°c)'
    direct=re.compile(r'(?<![a-z0-9_.,+-])('+quantity+r')\s*('+explicit+r')(?![a-z/])',re.I)
    def readings(s):
        for m in direct.finditer(safe(s)):
            yield key(m[1]),m[2].lower(),m
    selected=defaultdict(list)
    for r,row in enumerate(rows[1:],1):
        for j,raw in enumerate(row[1:],1):
            if j>=len(rows[0]):continue
            m=re.fullmatch('('+quantity+r')(?:\s*±\s*'+quantity+r')?\s*('+explicit+r')?',safe(raw).strip(),re.I)
            if not m:continue
            h=safe(rows[0][j]).strip()
            suffix=re.search(r'(?:\(|\[|^)\s*('+explicit+r')\s*[\]\)]?$',h,re.I)
            u=m[2] or (suffix[1] if suffix else '')
            if not u and not re.search(r'[%‰]',h) and re.search(
                    r'χ\s*\^?2|chi[- ]?squar|卡方|样本量|人数|株数|频数|例数|自由度|^n$|^df$|统计量|\b(?:counts?|sample size)\b',h,re.I):
                u='statistic/count'
            selected[key(m[1])].append((u.lower(),f'R{r}C{j}',str(row[0]),h,str(raw)))
    if not selected:return []
    # Check adjacent *physical* rows, never other articles or the whole document.
    picked=set();neighbors=defaultdict(list)
    for ref in refs:
        idx=ref.get('lines');pg=ref.get('page')
        if not ref.get('display_row') or not idx or pg not in book or idx[0]!=idx[1]:continue
        line=idx[0];original=book[pg]
        if not 1<=line<=len(original) or safe(ref['quote']).strip()!=safe(original[line-1]).strip():continue
        picked.add((pg,line))
    for pg,line in sorted(picked):
        original=book[pg]
        template=row_candidate(original[line-1])
        if not template:continue
        for j in range(max(1,line-5),min(len(original),line+5)+1):
            if (pg,j)in picked:continue
            other=row_candidate(original[j-1])
            if not other or len(other['fields'])!=len(template['fields']):continue
            for f in other['fields']:
                for val,u,_ in readings(f):
                    loc=f"{pg}.{j} {other['label'][:45]}"
                    if loc not in neighbors[val,u]:neighbors[val,u].append(loc)
    confirmed={(v,u) for ref in refs for v,u,_ in readings(ref.get('quote',''))}
    derived={key(str(op.get('value',''))) for op in operations}
    notes=[]
    def warn(x):
        if x not in notes:notes.append(x)
    for name,raw in text.items():
        if not raw:continue
        s=safe(raw)
        for val,u,m in readings(s):
            if val in derived:continue
            cells=selected.get(val,[])
            # Other groups may intentionally be discussed. Give a locator, not a verdict.
            if not cells:
                sites=neighbors.get((val,u),[])
                if len(sites)==1 and any(q[0]==u for group in selected.values()for q in group):
                    warn(f'{val}{u} 未列入当前表，在相邻原行 {sites[0]} 找到。若是补充对照，请点名该组并引用该行。')
                continue
            if u not in ('%','‰') or (val,u) in confirmed:continue
            units={z[0]for z in cells}
            if not units or units&{'','%','‰'}:continue
            if re.search(r'置信|区间|折算|换算|重算|复算|相对|confidence|converted|relative|interval',
                         s[max(0,m.start()-15):m.end()+12],re.I):continue
            _,at,label,h,printed=cells[0]
            warn(f'{val}{u} 的单位请核对。表中 {at}「{label} / {h}」是 {printed}。不要把统计量、计数或其他单位直接说成百分率。')
    return notes[:5]


def table_context(refs,book):
    """Resolve cells inside cited spans. Never assign a duplicated value to its nearest occurrence."""
    rows=[r for r in refs if r.get('display_row') and r.get('display_cells')]
    result=[];alerts=[];sites=defaultdict(list)
    key=lambda x:x.replace(',','')
    for ref in rows:
        row=ref['display_row'];values=ref['display_cells'];pg=ref['page']
        if 'printed_labels' in ref:
            rec=ref['printed_labels']
            for col,cell in enumerate(values[1:],1):
                result.append(dict(cell=f'R{row}C{col}',value=cell,where=[rec['address']],kind=rec['mode'],
                                   basis=rec['basis'],figure=rec['figure_id'],image_sha256=rec['image_sha256']))
            msg='据图转录。逐格对照同页原图，复核印出的数字、分母与单位，程序不能证明读数正确。'+rec['basis']
            if msg not in alerts:alerts.append(msg)
            continue
        # When carrying excerpts to a new reader, discover the same complete passage again.
        ids=ref.get('lines')
        if ids:
            a,b=ids
        else:
            locs=[]
            from manuscript import lines_at
            try:
                locs=lines_at(f'{pg}:'+ref['quote'],[book[i] for i in range(1,max(book)+1)])
            except ValueError:pass
            if not locs:continue
            k=locs[0].split('.',1)[1].split('-');a,b=int(k[0]),int(k[-1])
        candidates=[(j,safe(book[pg][j-1])) for j in range(a,b+1)]
        for col,cell in enumerate(values[1:],1):
            if 'display_columns' in ref and col not in ref['display_columns']:continue
            estimate=ref.get('graph_estimates',{}).get(str(col))
            if estimate:
                result.append(dict(cell=f'R{row}C{col}',value=cell,where=[estimate['address']],kind='visual estimate',basis=estimate['basis']))
                msg='粗估值按图复核。确认曲线、取点、单位及读图精度，不能作为原表精确值。'+estimate['basis']
                if msg not in alerts:alerts.append(msg)
                continue
            manual=ref.get('symbol_checks',{}).get(str(col))
            val=manual['raw'] if manual else str(cell)
            need=[key(n) for n in numbers(val)]
            if not need and not manual:continue
            hits=[]
            for j,text in candidates:
                entries=list(NUMBER.finditer(text))
                ns=[key(m[0]) for m in entries]
                if manual:
                    if val in text:hits.append((j,None,None))
                    continue
                for k in range(len(ns)-len(need)+1):
                    if ns[k:k+len(need)]==need:
                        hits.append((j,k,text[entries[k+len(need)-1].end():]))
            m=dict(cell=f'R{row}C{col}',value=cell,where=[f'{pg}.{j}' for j in sorted(set(t[0] for t in hits))])
            if len(hits)==1:
                j,k,after=hits[0]
                if k is not None:
                    m['numeric_token']=k+1
                    m['kind']='single'
                    sites[col].append((a,b,pg,j))
                    head=ref['display_header'][col]
                    u=re.search(r'[(（[]\s*([a-zA-ZμµΩ°℃%％‰/⁻²³0-9·-]+)\s*[]）)]\s*$',head)
                    if u and after:
                        # Restrict this check to a narrow list of literal quantities.
                        unit=r'(?:[kMGmμµ]?W[h]?|[mμµk]?g|mL|mV|[kM]?Pa|[kMG]?Hz|ppm|[mμµ]?s|kWh|°C|%|‰)'
                        token=re.match(r'\s*('+unit+r')(?![A-Za-z0-9/])',after)
                        def clean(x):return safe(x).replace('µ','μ')
                        if token and re.fullmatch(unit,clean(u[1])) and clean(token[1])!=clean(u[1]):
                            alerts.append(f"{m['cell']} 数据后的单位是 {token[1]}，列头是 {u[1]}。核对是否换算、抄错或读到了下一字段。")
                else:m['kind']='symbol check'
            elif hits:m['kind']='multiple occurrences'
            else:m['kind']='line breaks or formatting; inspect cited range'
            result.append(m)
    # Repeated multi-line selection is common for transposed tables. If the same displayed
    # column jumps across source groups, identify the exact suspect column; never silently reorder.
    if len(rows)>=2 and len(sites)>=2:
        combined=[(c,t) for c,t in sites.items() if len(t)==len(rows) and len({v[:3] for v in t})==1 and t[0][1]>t[0][0]]
        stable={c for c,t in combined if len({v[-1] for v in t})==1}
        if stable:
            for c,t in sorted(combined):
                if c not in stable:alerts.append(f'第 {c} 个数据列的值来自不同原文行。若表格已转置，检查行列和组名对应。')
    return result,alerts

# Numeric relations written directly on a slide or in its spoken notes.
# This deliberately has no algebra, OCR, replacement text or unit inference.
_PLAIN=r'(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)'
_LEFT=re.compile(r'[0-9.%‰+\-*/×÷^()\t ]{3,165}$')
_RIGHT=re.compile(r'[=≈~][ \t]*([+\-]?'+_PLAIN+r')(?![\d.]|\s*[eE][-+]?\d)(?:[ \t]*(个?百分点|个?千分点|percentage points?\b|pp\b|%|‰))?',re.I)
_SCALE=re.compile('('+_PLAIN+r')[ \t]*([%‰])')
_SIGNS=str.maketrans('０１２３４５６７８９．＝＋－−％／＊（）','0123456789.=+--%/*()')
def direct_math(s):
    """Conservative scalar comparisons. Abstain on units among terms and non-isolated equations."""
    from manuscript import arithmetic
    from decimal import localcontext
    s=s.translate(_SIGNS).replace('\xa0',' ').replace('\u2009',' ')
    # An English full stop ends a statement. Commas separating thousands belong to one number.
    s=re.sub(r'(?<=\d)\.(?=$|\s)', '。',s)
    s=re.sub(r'(?<=\d),(?=\d{3}(?!\d))','',s)
    for m in _RIGHT.finditer(s):
        left=_LEFT.search(s[max(0,m.start()-171):m.start()])
        if not left:continue
        x=left[0].strip()
        if len(x)>132 or len(re.findall(_PLAIN,x))<2 or not re.search(r'\d[%‰) \t]*[+\-*/×÷^]',x):continue
        before=s[:m.start()-len(left[0])]
        after=s[m.end():].lstrip(' \t')
        if re.search(r'[a-zA-Z_0-9.,<>=×÷*/±^∑√\[\]−-]$',before) and (left[0][0] not in ' \t' or re.search(r'[\d.,<>=×÷*/±^∑√\[\]−-]$',before)):continue
        if re.match(r'[+\-*/×÷^=≈~\d%‰]|±|[eE][+-]?\d',after):continue
        if re.search(r'[A-Za-zα-ωΑ-Ω₀-₉⁰¹²³⁴⁵⁶⁷⁸⁹]\s*$',before) and x.startswith(('+','-')) and not re.search(r'\w{2,}\s+$',before):continue
        if re.search(r'\d[ \t]+\d|\*\*|//|[.\d]\(|\)[.\d(]|[+-][+-]',x):continue
        y=m[1];u=m[2]or ''
        expr=_SCALE.sub(lambda z:'('+z[1]+'/'+('100'if z[2]=='%' else '1000')+')',x)
        if '%'in expr or '‰'in expr:continue
        points=bool(u and u not in ('%','‰'))
        scale=1000 if '千'in u or u=='‰' else 100 if u else 1
        if points and not re.search(r'[%‰]',x):scale=1
        if not re.search(r'[%‰]',x) and scale!=1 and re.search(r'[*×]\s*'+str(scale)+r'(\.0+)?$',x):scale=1
        try:
            with localcontext() as c:
                c.prec=44
                obs=Decimal(y)
                got=arithmetic(expr)[0]*scale
                tol=Decimal('0.5').scaleb(obs.as_tuple().exponent)
                if abs(got-obs)>tol or obs*got<0:state='review'
                elif m[0][0]=='=' and got!=obs:state='rounding'
                else:state='consistent'
                if state=='consistent' and m[0][0]=='=' and u=='%' and re.fullmatch(_PLAIN+r'\s*%\s*-\s*'+_PLAIN+r'\s*%',x):
                    state='points'
        except (ValueError,TypeError,ArithmeticError,SyntaxError,IndexError) as exc:
            if isinstance(exc.__cause__,ArithmeticError):
                yield dict(relation=x+m[0],status='undefined',computed=None,scale=scale)
            continue
        yield dict(relation=x+m[0],status=state,computed=str(got),scale=scale)
def unshown_sum(s):
    """A spoken subtotal alone does not establish the sum. Look for the inputs across the page."""
    phrase=r'(?<![0-9一二三四五六七八九十两百])(?:[2-9]|[1-9][0-9]|[二三四五六七八九两]|[二三四五六七八九]?十[一二三四五六七八九]?)\s*(?:项|类|行|批|组|部分|列|条|个原因|个类别|个分组)(?:的)?\s*(?:合计|相加|总计|加总|之和|总和)(?:为|是|共|得|有|为约|约)?\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?!\d|[.,]\d|\s*[＋+\-*/−×÷≤<→~～])'
    for m in re.finditer(phrase,s):yield m[0]


def shown_sum(span,results):
    n=re.match(r'[0-9一二三四五六七八九十两]+',span)[0]
    digits='零一二三四五六七八九'
    if n.isascii():count=int(n)
    elif n=='两':count=2
    elif len(n)==1 and n in digits:count=digits.index(n)
    elif re.fullmatch('[二三四五六七八九]?十[一二三四五六七八九]?',n):
        a,b=n.split('十')
        count=(digits.index(a)if a else 1)*10+(digits.index(b)if b else 0)
    else:return False
    v=Decimal(re.search(r'[\d.,]+$',span)[0].replace(',',''))
    for r in results:
        if r['status']!='consistent' or r['scale']!=1 or Decimal(r['computed'])!=v:continue
        eq=re.sub(r'\s+','',r['relation'])
        if eq.count('+')==count-1 and re.fullmatch(r'\d+(?:\.\d+)?(?:\+\d+(?:\.\d+)?)+=\d+(?:\.\d+)?',eq):return True
    return False


def check_printed_math(page):
    fields=[('slide',v.get('text','')) for v in page.get('items',[])if v.get('name') not in ('citation','page_label')]
    fields.extend([('speech',page.get('speech') or page.get('notes',''))]+[('qa',s) for s in page.get('qa',[])])
    messages={'undefined':'未得到实数结果。确认分母非零并检查表达式的定义域。','review':'两边数值不符。按显示单位试算为 {}，核对正负号、代入数、量纲或舍入。',
              'rounding':'数值经过舍入。考虑用约等号或说明精度。',
              'points':'两个百分率相减时，建议用百分点报告绝对差，并与相对变化分开。'}
    label={'slide':'投影','speech':'主讲','qa':'备答'}
    results=[];tips=[];subtotals=[]
    for where,s in fields:
        if not isinstance(s,str):continue
        subtotals.extend((where,span) for span in unshown_sum(s))
        if not re.search('[=＝≈~]',s):continue
        for rec in direct_math(s):
            rec['where']=where
            if rec in results:continue
            results.append(rec)
            if rec['status'] in messages:
                v=format(Decimal(rec['computed']),'.9g') if rec['computed'] else ''
                tips.append('核对'+label[where]+'算式 '+rec['relation']+'。'+messages[rec['status']].format(v))
    for where,span in subtotals:
        if shown_sum(span,results):continue
        msg=label[where]+'写了“'+span+'”，未找到项数和结果都吻合的加法。先确认各项口径一致且无重叠，再在备答中写出加法与总数，核对筛选前后是否相符。'
        if msg not in tips:tips.append(msg)
    return results,tips


def other_precision(v,text,refs):
    """Point to a potential source, never count a different precision as literal support."""
    from table_voice import rate_phrases
    if not re.fullmatch(r'[+-]?\d{1,16}(?:\.\d{1,16})?',v):return
    units={a['unit']for a in rate_phrases(text)if a['reading']==v}
    if not units:return
    for r in refs:
        for item in rate_phrases(r.get('quote','')):
            q=item['reading']
            if item['unit']not in units or v==q or not re.fullmatch(r'[+-]?\d{1,16}(?:\.\d{1,16})?',q):continue
            if Decimal(v)!=Decimal(q) or v.startswith('-')!=q.startswith('-'):continue
            addr=str(r['page'])+('.'+str(r['lines'][0])if r.get('lines')else'')
            return v+item['unit']+' → '+addr+' 起的“'+item['phrase']+'”精度不同。核对组别，保留原表精度。'


def trail(b,calc,desk):
    """Pin selected evidence to page-scoped table entries and track *where* each number appeared."""
    from figure_plan import PaperRows
    lookup=PaperRows(desk)
    book=context(desk)
    all_numbers=defaultdict(list)
    for p,lines in book.items():
        for j,s in enumerate(lines,1):
            for v in dict.fromkeys(numbers(s)):all_numbers[v.replace(',','')].append(f'{p}.{j}')
    out=[]
    for i,p in enumerate(b.pages,1):
        refs=p['sources']
        text={'claim':p.get('point',p['claim']),'speech':p.get('speech',p['notes'])}
        if p.get('qa'):text['qa']=' '.join(p['qa'])
        text['display']=' '.join(x.get('text','') for x in p['items'] if x.get('name')!='citation')
        if p.get('role')=='cover':text['display']=''
        from table_voice import rate_links
        pairs_by_unit=rate_links(text,refs)
        seen={};to_read=[]
        locations=defaultdict(list)
        for index,ref in enumerate(refs,1):
            rec=ref.get('printed_labels')
            if not rec:continue
            for col,raw in enumerate(rec['values'][1:],1):
                num=raw.rstrip('%％').replace('−','-')
                locations[num].append(dict(cell=f"R{ref['display_row']}C{col}",figure=rec['figure_id'],
                                           source_index=index,value=raw,mode='manual'))
        for loc,s in text.items():
            for n in numbers(s):
                v=n.replace(',','')
                if v in seen:
                    if loc not in seen[v]['where']:seen[v]['where'].append(loc)
                    continue
                matches=[j+1 for j,x in enumerate(refs) if v in [k.replace(',','') for k in numbers(x.get('quote',''))]]
                recalc=[a for a in calc.get(str(i),[]) if v==a['value']]
                found=dict(where=[loc],source_indices=matches)
                if recalc:found['recomputed']=True
                if locations.get(v):
                    found['manual_candidates']=locations[v]
                    found['check']='match the printed value and its group visually'
                    to_read.append(n+' → 目核 '+' '.join(z['figure']+' '+z['cell'] for z in locations[v][:5]))
                elif not matches and not recalc:
                    found['check']='derived, rounded, different unit, or unsupported'
                    active=next((row for row in pairs_by_unit if v==row['reading'] and loc in row['where']),None)
                    found['other_lines']=[] if active else all_numbers[v][:4]
                    if len(v)>=2 or '.' in v:
                        figure_ids=list(dict.fromkeys(o.get('figure_id')for o in p.get('items',[]) if o.get('kind')=='paper_figure' and o.get('figure_id')))
                        if active:
                            hint=active['candidates'][0]
                            ref=refs[hint['source_index']-1]
                            addr=str(ref['page'])+('.'+str(ref['lines'][0]) if ref.get('lines')else'')
                            to_read.append(n+active['unit']+' → '+addr+' 起的 “'+hint['phrase']+'”，核对组别和分母')
                        elif other:=other_precision(v,s,refs):to_read.append(other)
                        elif figure_ids:to_read.append(n+' → 核对该读数所指的原图、表注或复算。配图未必是来源。')
                        else:to_read.append(n+(' → '+' '.join(found['other_lines']) if found['other_lines'] else ''))
                seen[v]=found
        warnings=list(name_review(text,refs,book,all_numbers))+list(note_review(p))
        echo=repeat_reading(text['speech'])
        if echo:warnings.insert(0,'主讲再次念到“'+echo+'”。核实是否需要重复。已有读数时，接着解释共同条件、处理差别和仍未排除的原因。')
        from table_voice import spoken_rates,spoken_delta
        readings=spoken_rates(text['speech'])[1]
        for row in calc.get(str(i),[]):
            if row.get('kind')!='speaker arithmetic':continue
            idx=[]
            for address in row['source_addresses']:
                target=b.at(address)
                idx.extend(j for j,r in enumerate(refs,1) if r['page']==target['page'] and norm(target['quote'])==norm(r['quote']))
            idx=list(dict.fromkeys(idx))
            ensure(idx,f'slide {i}: missing arithmetic input sources')
            row['source_indices']=idx
            row['input_candidates']=[dict(magnitude=token,source_indices=[j for j in idx if
                any(abs(Decimal(n.replace(',','')))==abs(Decimal(token)) for n in numbers(refs[j-1]['quote']))])
                for token in row['magnitude_tokens']]
            for label_ref in refs:
                label=label_ref.get('printed_labels')
                if not label or label['address'] not in row['source_addresses']:continue
                for j,raw in enumerate(label['values'][1:],1):
                    for v in row['input_candidates']:
                        if abs(Decimal(raw.rstrip('%％').replace('−','-')))==abs(Decimal(v['magnitude'])):
                            v.setdefault('printed_candidates',[]).append(dict(cell=f"R{label_ref['display_row']}C{j}",
                                figure=label['figure_id'],value=raw,reading='manual'))
            loose=[v['magnitude'] for v in row['input_candidates'] if not v['source_indices'] and not v.get('printed_candidates')]
            if loose:warnings.append('复算中另用 '+', '.join(loose)+'。说明常数、假设或图上估读依据。')
            if row['value'] not in seen:
                mention=spoken_delta(row,readings)
                if mention:row['spoken_candidate']=mention
                else:warnings.append('复算值 '+row['value']+' 未按同样写法出现在主讲或页面，确认听众可以复核。')
            warnings.append('复算 '+row['formula']+' 的算术已核对。另查各项归属、正负号、分母、单位、变换前提和不确定性。')
        if p.get('fit_retry'):warnings.append('已按本页内容调整字号，检查投影可读性。'+str(p['fit_retry']))
        tab=next((x for x in p['items'] if x['kind']=='table'),None)
        if tab:
            for r in refs:
                if not r.get('display_row'):continue
                for c,v in r.get('symbol_checks',{}).items():
                    warnings.append(f"原页符号核读 p.{v['page']} R{r['display_row']}C{c}  文本层 {v['raw']} → 目读 {v['printed']}  {v['evidence']}")
                if r.get('display_columns'):
                    cue='跨表并列。逐列检查同名行的版本、条件和分析分母。'+r['join_basis']
                    if cue not in warnings:warnings.append(cue)
                    continue
                cells=r.get('display_cells',[])
                v=[m.replace(',','') for x in cells[1:] for m in numbers(x)]
                src=[m.replace(',','') for m in numbers(r.get('quote',''))]
                if len(v)>=2 and len(v)==len(src) and Counter(v)==Counter(src) and src!=v:
                    warnings.append(f"第 {r['display_row']} 行数值次序不同于原文，核对列名和单位是否随列一起移动。")
        evidence=dict(type=p.get('role'),numbers=seen,derived=calc.get(str(i),[]),
                      note='Literal occurrence is not semantic confirmation. Indices are 1-based into sources.')
        if readings:evidence['spoken_rates']=readings
        if pairs_by_unit:evidence['rate_matches']=pairs_by_unit
        if echo:evidence['repeated_reading']=echo
        if tab:
            cautions=table_readings(tab,text,refs,book,calc.get(str(i),[]))
            if cautions:
                warnings[:0]=cautions
                evidence['check_readings']=cautions
            cells,more=table_context(refs,book)
            if cells:evidence['table_cells']=cells
            warnings.extend(more)
        actual=dict(text)
        if p.get('qa'):actual['qa']=p['qa'][-1]
        critical=significance_review(actual,refs)
        if tab:critical+=point_review(tab['rows'],actual)
        if critical:
            evidence['interpretation_review']=critical
            warnings[:0]=critical
        facts,hints=check_printed_math(p)
        if facts:evidence['printed_arithmetic']=facts
        warnings[:0]=hints
        if tab:
            from compare_facts import unnamed_pair
            source_names=[]
            for line in [actual['claim'],actual['speech'],(p.get('qa') or [''])[-1],*[v.get('text','')for v in p['items'] if v.get('kind')=='text']]:
                if not isinstance(line,str):continue
                for part in re.split(r'[。；;!?！？\n]|(?<=[a-zA-Z])\.\s+',line):
                    if not part:continue
                    reason=unnamed_pair(part,tab['rows'])
                    if reason and reason not in source_names:source_names.append(reason)
            if source_names:
                evidence['group_review']=source_names
                warnings[:0]=source_names
        if tab and p.get('cell_fields'):
            from table_voice import spoken_order,paired_literals
            pairs,order=spoken_order(p)
            if pairs:evidence['spoken_subtraction']=pairs
            linked=paired_literals(p,tab['rows'])
            if linked:evidence['linked_direction_review']=linked
            warnings[:0]=order+linked
        if tab:
            positions,split_tips=describe_rows(refs,lookup)
            if positions:evidence['printed_rows']=positions
            warnings[:0]=split_tips
        labels=[r['printed_labels']for r in refs if 'printed_labels' in r]
        if labels:
            warnings.insert(0,'图中标注为人工转录。逐行核对 '+labels[0]['figure_id']+' 与同页表格的分组和数字，不能只核文字和坐标。')
        p['lineage']=evidence
        out.append(dict(slide=i,title=p['claim'],advice=warnings,values_to_check=to_read,trace=evidence))
    return out
