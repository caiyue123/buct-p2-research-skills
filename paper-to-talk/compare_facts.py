"""Compare displayed point estimates. The author chooses scope, direction and source."""
from collections import Counter
from decimal import Decimal, localcontext
from copy import deepcopy
import re
from evidence import NUM, axis, dec, unit

CELL=re.compile(r"("+NUM+r")\s*(?:±\s*("+NUM+r"))?\s*([^\d\s±.,+−-][^±]*)?")
UNITS=re.compile(r"[%‰]|[kMGµnmcd]?(?:i?B|m[²³]?|s|g|L|l|V|A|Hz|Pa|W|J|N|mol)|°C|K|min|h|天|秒|米|元|分|毫秒|小时")
WORDS={">":"高于","<":"低于","=":"等于"}


def require(value,message):
    if not value:raise ValueError(message)


def read(grid,i,j,u):
    require(type(i)==type(j)==int and 0<i<len(grid) and 0<j<len(grid[0]),"check cell coordinates")
    row,col,raw=[str(x).strip() for x in (grid[i][0],grid[0][j],grid[i][j])]
    require(row and col,"missing header")
    m=CELL.fullmatch(raw)
    require(m,"missing or complex cell at "+str((i,j))+"; transcribe and review manually")
    # Reject trailing footnotes and unlabelled unit conversions. Parentheses may also denote groups.
    require(not m[3] or (u and unit(m[3])==u),"check cell unit "+raw)
    for a in (axis(row),axis(col)):
        if a and (UNITS.fullmatch(a) or "/" in a):
            require(a==u,"check declared unit against "+a)
    v,e=dec(m[1]),dec(m[2] or "0")
    require(e>=0 and max(abs(x.as_tuple().exponent) for x in (v,e))<500,"invalid uncertainty or exponent")
    return dict(at=[i,j],row=row,column=col,raw=raw),v,e


def compute(grid,s):
    require(s["transform"] in ("raw","abs") and s["better"] in ("high","low","none"),"unknown operation")
    require(s["source"].strip() and s["metric"].strip() and s["scope"].strip(),"identify source, metric and scope")
    cases=[]
    seen=set()
    for i,j,k,l in s["pairs"]:
        require((i==k) != (j==l),"compare distinct cells in a shared row or column")
        key=tuple(sorted(((i,j),(k,l))))
        require(key not in seen,"duplicate comparison")
        seen.add(key)
        a,x,ex=read(grid,i,j,s["unit"])
        b,y,ey=read(grid,k,l,s["unit"])
        if s["transform"]=="abs":x,y=x.copy_abs(),y.copy_abs()
        with localcontext() as ctx:
            ctx.prec=1100+sum(len(z.as_tuple().digits) for z in (x,y,ex,ey))
            d=x-y
            overlap=bool(ex or ey) and abs(d)<=ex+ey
        cases.append(dict(target=a,baseline=b,condition=a["row" if i==k else "column"],
                          delta=str(d),op=">" if d>0 else "<" if d<0 else "=",overlap=overlap))
    require(cases,"empty selection")
    return cases


def describe(table,*,metric,scope,source,unit="",better="none",transform="raw",
             rows=None,columns=None,select=None,pairs=None,labels=None,table_index=0,
             rank_column=None,rank_row=None):
    """For existing prose. Coordinates start at 1, skipping the header row and column."""
    grid=table["rows"]
    require(sum(x is not None for x in (rows,columns,pairs,rank_column,rank_row))==1,
            "choose rows, columns, pairs, rank_column or rank_row")
    rank=rank_column is not None or rank_row is not None
    if rank:
        require(better in ("low","high") and labels is None,"ranking needs better and original labels")
        if select is None:select=range(1,len(grid if rank_column is not None else grid[0]))
        cells=[(i,rank_column) if rank_column is not None else (rank_row,i) for i in select]
        require(len(cells)>1 and len(set(cells))==len(cells),"rank at least two distinct groups")
        pairs=[(*cells[0],*other) for other in cells[1:]]
    elif pairs is None:
        a,b=rows if rows is not None else columns
        if select is None:select=range(1,len(grid[0] if rows is not None else grid))
        pairs=[(a,i,b,i) if rows is not None else (i,a,i,b) for i in select]
    else:require(select is None,"pairs already include selection")
    require(type(table_index)==int and table_index>=0,"check table_index")
    s=dict(metric=metric,scope=scope,source=source,unit=unit.replace("％","%").replace("μ","µ").strip(),
           better=better,transform=transform,table_index=table_index,pairs=[list(p) for p in pairs])
    cases=compute(grid,s)
    if rank:
        key="row" if rank_column is not None else "column"
        s["rank"]=key
        labels=[cases[0]["target"][key]]+[x["baseline"][key] for x in cases]
        require(len(set(labels))==len(labels),"ambiguous rank labels")
    elif labels is None:
        names={(a["target"][f],a["baseline"][f]) for a in cases
               for f in ["column" if a["target"]["at"][0]==a["baseline"]["at"][0] else "row"]}
        require(len(names)==1,"supply labels=(target,baseline) for multiple headers")
        labels=[re.sub(r"\s*[（(][^()（）]+[）)]$","",x) if s["unit"] and axis(x)==s["unit"] else x
                for x in names.pop()]
    require((rank or len(labels)==2) and all(x.strip() for x in labels) and labels[0]!=labels[1],"identify both groups")
    return dict(s,labels=[" ".join(x.split()) for x in labels],cells=cases)


def render(s,cases):
    metric=s["metric"]+("绝对值" if s["transform"]=="abs" else "")
    hint="结论仅限所选条件，按表中显示精度比较点估计。"
    if any(x["overlap"] for x in cases):hint+="所列误差范围有重叠，不能据此判定优劣。"
    if s.get("rank"):
        key=s["rank"]
        cells=[cases[0]["target"]]+[x["baseline"] for x in cases]
        def value(x):
            v=dec(CELL.fullmatch(x["raw"])[1])
            return v.copy_abs() if s["transform"]=="abs" else v
        best=sorted(cells,key=value,reverse=s["better"]=="high")
        names="、".join(x[key] for x in best if value(x)==value(best[0]))
        op="最高" if s["better"]=="high" else "最低"
        title=names+"的"+metric+("并列" if value(best[1])==value(best[0]) else "")+op
        if any("±" in x["raw"] for x in cells):
            title=metric+"的点估计与误差范围"
            hint+="排名仅指点估计。"
        note=(f"{s['scope']}，{metric}点估计{op}的是{names}。对照前两项，"
              f"{best[0][key]}为 {best[0]['raw']}，{best[1][key]}为 {best[1]['raw']}。"+hint)
        return title,note,dict(ordered=best),hint
    a,b=s["labels"]
    counts=Counter(x["op"] for x in cases)
    n=len(cases)
    common=counts.most_common(1)[0][0]
    focus=max(cases,key=lambda x:(x["overlap"],counts[x["op"]]<counts[common],abs(dec(x["delta"]))))
    if len(counts)==1:
        op="持平" if common=="=" else WORDS[common]+b
        title=(a+"与"+b+"的"+metric if common=="=" else a+"的"+metric)+(
            f"在{n}项中均" if n>1 else "")+op
    else:
        title=a+"与"+b+"相比，"+metric+"、".join(str(counts[k])+"项"+w
            for k,w in zip("><=",("较高","较低","持平")) if counts[k])
    if any(x["overlap"] for x in cases):title=a+"与"+b+"的"+metric+"存在误差范围重叠"
    u=s["unit"]
    du="个百分点" if u=="%" else u
    diff=focus["delta"]+du
    if not any(x["overlap"] for x in cases) and s["better"]!="none":
        win=">" if s["better"]=="high" else "<"
        hint+=f"按数值越{'高' if win=='>' else '低'}越好，{a}在{counts[win]}项占优，{counts['=']}项并列。"
    def quantity(cell):
        return cell["raw"]+("" if CELL.fullmatch(cell["raw"])[3] else u)
    note=(f"{s['scope']}，比较{metric}。看{focus['condition']}，"
          f"{b}为 {quantity(focus['baseline'])}，{a}为 {quantity(focus['target'])}。"
          f"{'取绝对值后，' if s['transform']=='abs' else ''}{a}减去{b}，差值为 {diff}。"+hint)
    return title,note,focus,hint


def compare(table,**kwargs):
    """Unpack into Book.slide(..., **compare(table, ...))."""
    s=describe(table,**kwargs)
    title,note,_,_=render(s,s["cells"])
    return dict(exhibit=deepcopy(table),title=title,notes=note,comparison=dict(s,generated=True))


# A short single predicate only. Do not resolve negation, indirect speech or complex clauses.
PRED=re.compile(r"有升有降|相反排序|相同排序|并列|持平|独自领先|领先|落后|优于|不及|"
                r"高于|低于|大于|小于|更[大小长短高低]|上升|下降|升高|降低|扩大|缩小|增加|减少")
BLOCK=re.compile(r"并非|不(?:一定|是|都|能|会|再|应|高|低|大|小)|未|无|若|可能|部分|有时|偶尔|[“”「」？?]|据称")


def contradiction(text,cases,better):
    ops=PRED.findall(text)
    if len(ops)!=1 or BLOCK.search(text):return
    verb=ops[0]
    signs={x["op"] for x in cases}
    if verb in ("有升有降","相反排序","相同排序"):
        if "=" in signs or len(cases)<2:return
        if (len(signs)==1)!=(verb=="相同排序"):
            return [cases[0],next((x for x in cases if x["op"]!=cases[0]["op"]),cases[-1])]
        return
    if verb in ("独自领先","领先","优于","落后","不及"):
        if better=="none":
            return [x for x in cases if x["op"]=="="]
        expected=">" if (verb in ("独自领先","领先","优于"))==(better=="high") else "<"
    elif verb in ("并列","持平"):expected="="
    else:expected=">" if verb in ("高于","大于","更大","更长","更高","上升","升高","扩大","增加") else "<"
    failures=[x for x in cases if x["op"]!=expected]
    if len(failures)==len(cases) or re.search("始终|(?<!平)(?<!年)均|都|全部|一直|所有|各项",text):
        return failures[:1]


def position(label,text):
    pat=re.escape(label)
    if label.isascii():pat=r"(?<![a-zA-Z0-9])"+pat+r"(?![a-zA-Z0-9])"
    m=re.search(pat,text,re.I)
    return m.start() if m else -1


def hint(text,grid):
    """Suggest a counterexample only when labels and simple direction narrow the table."""
    if len(PRED.findall(text))!=1 or BLOCK.search(text):return
    if not grid or not grid[0] or any(len(r)!=len(grid[0]) for r in grid):return
    grid=[[str(x).strip() for x in r] for r in grid]
    for transposed in (False,True):
        matrix=list(zip(*grid)) if transposed else grid
        def locate(headers):
            hits=[]
            for i,label in enumerate(headers[1:],1):
                if not label:continue
                # Use full labels, shared metric suffixes and distinctive CJK fragments.
                parts=[label]+re.findall(r"[A-Za-z][A-Za-z0-9-]+|[\u3400-\u9fff]{2,}",label)
                opts=[(position(x,text),x) for x in parts]
                if not any(p>=0 for p,x in opts):
                    opts+=[(position(x,text),x) for x in re.findall(r"(?=([\u3400-\u9fff]{2}))",label)]
                found=[(p,-len(x),x) for p,x in opts if p>=0]
                if found:
                    p,_,x=min(found)
                    hits.append((p,i,x))
            return sorted((p,i,x) for p,i,x in hits if label_match(headers,i,x))
        def label_match(headers,i,x):
            return headers[i]==x or x not in headers[1:]
        named=locate(matrix[0])
        cond=locate([r[0] for r in matrix])
        groups={}
        for p,i,key in named:groups.setdefault(key,[]).append(i)
        pairs=[]
        if len(groups)==2:
            a,b=groups.values()
            if len(a)!=len(b):continue
            for i,j in zip(a,b):
                if len(a)>1 and matrix[0][i].replace(named[0][2],"").strip()!=matrix[0][j].replace(named[-1][2],"").strip():break
                pairs.append((i,j))
            if len(pairs)!=len(a):continue
        elif len(groups)==1 and len(cond)<=1:
            idx,=groups.values()
            if len(idx)==1:
                # One named dataset is not a pair of methods. Do not turn a tied
                # rank within the row into a comparison across unrelated rows.
                if not cond and re.search(r'并列(?:最[高低大小快慢]|第一)',text):continue
                pairs=[(idx[0],j) for j in range(1,len(matrix[0])) if j!=idx[0]]
            elif len(idx)==2:
                years=[re.findall(r"\b(?:19|20)\d\d\b",matrix[0][j]) for j in idx]
                if all(len(y)==1 for y in years) and years[1]>years[0]:pairs=[idx[::-1]]
        elif not groups and transposed and "排序" in text and len(matrix)==len(matrix[0])==3:pairs=[(1,2)]
        indices=[i for _,i,_ in cond] or range(1,len(matrix))
        if not pairs:continue
        candidates=[]
        for a,b in pairs:
            if axis(matrix[0][a])!=axis(matrix[0][b]):break
            cases=[]
            for i in indices:
                m,n=[CELL.fullmatch(str(matrix[i][j]).strip()) for j in (a,b)]
                if not m or not n or m[3]!=n[3]:break
                x,y=dec(m[1]),dec(n[1])
                if re.search("幅度|损失|绝对值",text):x,y=x.copy_abs(),y.copy_abs()
                cases.append(dict(condition=matrix[i][0],target=matrix[0][a],baseline=matrix[0][b],
                    at=[[a,i,b,i] if transposed else [i,a,i,b]],values=[str(x),str(y)],op=">" if x>y else "<" if x<y else "="))
            if len(cases)!=len(indices):break
            bad=contradiction(text,cases,"none")
            if not bad:break
            candidates.extend(bad)
        else:
            if candidates:return candidates


# Bodies and narration carry the assertion even when the heading is a chapter.
# For these fields only report *possible* counterexamples, never certify science.
_PLAIN=re.compile(r'高于|低于|大于|小于|更高|更低|更大|更小|持平|相同(?=\s*(?:[。；，,.!！]|$))|并列|'
                  r'[高低](?:出|了)?(?=\s*(?:[0-9]|[。；，,.!！]|$))|'
                  r'\b(?:higher|greater|lower|less|smaller|larger|equal|identical|tied)\b',re.I)
_SKIP=re.compile(r'没有|不|不能|未必|未能|尚未|无显著|无明显|或许|假如|若|可能|假设|据称|预计|'
                 r'可望|未见|例如|有望|倾向于|是否|“|”|[?？]|幅度|损失|绝对值|'
                 r'\b(?:not|without|no|if|may|might|would|expect\w*|could|suggest\w*|absolute|loss)\b',re.I)

def _named(labels,text):
    import unicodedata
    # Keep scientific symbols case-sensitive. Drop a final parenthesized unit.
    matches=[]
    for i,original in enumerate(labels[1:],1):
        label=unicodedata.normalize('NFKC',str(original)).strip()
        short=re.sub(r'\s*\([^()]+\)\s*$','',label).strip()
        if not short or short.isnumeric():continue
        pattern=r'\s*'.join(re.escape(x) for x in short.split())
        if short[0].isascii() and short[0].isalnum():pattern=r'(?<![a-zA-Z0-9_.-])'+pattern
        if short[-1].isascii() and short[-1].isalnum():pattern+=r'(?![a-zA-Z0-9_-]|\.[a-zA-Z0-9])'
        # Permit only the conventional initial capital of an ordinary English
        # word. Never fold case on acronyms, chemical symbols or case-only labels.
        if re.fullmatch(r'[A-Z][a-z]{3,}(?: [a-z]+)*',short) and not any(
                str(t).strip().split(' (')[0].casefold()==short.casefold() for n,t in enumerate(labels) if n and n!=i):
            pattern=pattern.replace(re.escape(short.split()[0]),'['+short[0]+short[0].lower()+']'+short.split()[0][1:],1)
        for m in re.finditer(pattern,text):
            matches.append((m.start(),m.end(),i))
    hits=[]
    for a,b,i in sorted(matches):
        if any(x<=a and b<=y and y-x>b-a for x,y,j in matches):continue
        hits.append((a,b,i))
    return hits

def unnamed_pair(text,grid):
    """Two groups are compared, but their names cannot both be mapped to literal row keys."""
    import unicodedata
    if len(grid)!=3 or len(grid[0])<2 or any(len(r)!=len(grid[0])for r in grid):return
    text=unicodedata.normalize('NFKC',text).strip()
    if _SKIP.search(text) or re.search(r'凭|不能|而非|不应|拟议|请问|或是|为例|建议|想象|\b(?:example|hypothetical|rather|suppose)\b',text,re.I):return
    found=list(re.finditer(r'高于|低于|大于|小于|等于|相比|(?:比(?!例|率|值|重|较|如|方|对|赛|拼)|相较).{1,20}?(?:更高|更低|更大|更小|高|低|相同)|\b(?:higher|greater|lower|smaller|larger|less)\s+than\b',text,re.I))
    if len(found)!=1:return
    if not (len(re.findall(r'(?<![每两二分划])组(?![间内别合成织])',text))>=2 or len(re.findall(r'\bgroup\b',text,re.I))>=2):return
    labels=[str(r[0]).strip()for r in grid]
    if len({r for _,_,r in _named(labels,text)})>=2:return
    flat=re.sub(r'\s+','',text)
    anchors=[re.sub(r'\s+','',unicodedata.normalize('NFKC',s))for s in labels[1:]]
    if all(a and a in flat for a in anchors):return
    # Conditions may be the two column labels instead.
    if len({i for _,_,i in _named(grid[0],text)})>=2:return
    concepts=[]
    for c,title in enumerate(grid[0][1:],1):
        term=re.sub(r'\s*\([^()]+\)\s*$','',unicodedata.normalize('NFKC',str(title))).strip()
        if len(term)>=2 and term in text:concepts.append(c)
    if len(concepts)!=1:return
    j=concepts[0]
    a,b=[str(row[j])for row in grid[1:]]
    if not all(re.fullmatch(r'[−+-]?\d+(?:\.\d+)?[%‰]?',v)for v in (a,b)):return
    return ('比较句中的组名未能与两行一一对应。请说明 '+labels[1]+'、'+labels[2]+' 各是哪组。'
            +str(grid[0][j])+' 的原行顺序为 '+a+'、'+b+'，不能据简称自动判定方向。')



def _opposite(sentence,grid):
    import unicodedata
    text=unicodedata.normalize('NFKC',sentence).strip()
    if _SKIP.search(text):return
    verbs=list(_PLAIN.finditer(text))
    if len(verbs)!=1:return
    m=verbs[0]
    v=m[0].casefold()
    op='>' if v in ['高于','大于','更高','更大','高','高出','高了','higher','greater','larger'] else '<' if v in ['低于','小于','更低','更小','低','低出','低了','smaller','lower','less'] else '='
    if not grid or not grid[0] or any(len(r)!=len(grid[0]) for r in grid):return
    for down in (False,True):
        matrix=list(zip(*grid)) if down else grid
        labels=matrix[0]
        pair=_named(labels,text)
        if len(pair)!=2:continue
        (start,end,a),(other,finish,b)=pair
        if a==b or end>other or end>m.start():continue
        if m.end()<=other:
            if v in ('更高','更低','更大','更小','高','低','高出','低出','高了','低了'):continue
            if v.isascii() and not re.search(r'\b(?:than|to|with)\b',text[m.end():other],re.I):continue
        elif finish<=m.start():
            if re.search(r'(与|和|同|较|相对|相比|compared (?:with|to))\s*$',text[:start],re.I) and re.search('相比|比较|较|compared',text[:other],re.I):
                a,b=b,a
            elif op!='=' and not re.search('(?<!相)比',text[end:other]):continue
        else:continue
        metrics=_named([r[0] for r in matrix],text)
        if len(metrics)==1:i=metrics[0][2]
        elif not metrics and len(matrix)==2:i=1
        else:continue
        if axis(str(labels[a]))!=axis(str(labels[b])):continue
        x,y=(str(matrix[i][j]).strip() for j in (a,b))
        # Both operands must be simple estimates on the same written scale.
        pair_values=[re.fullmatch('('+NUM+r')\s*([%％‰]?)',v) for v in (x,y)]
        if not all(pair_values) or pair_values[0][2]!=pair_values[1][2]:continue
        u,w=(dec(val[1]) for val in pair_values)
        actual='>' if u>w else '<' if u<w else '='
        if op!=actual:
            return dict(condition=matrix[i][0],target=labels[a],baseline=labels[b],
                        at=[[a,i,b,i] if down else [i,a,i,b]],values=[x,y],op=actual,stated=op)
        return False  # exactly scoped and consistent

def _scope_hint(text,grid):
    # Short standalone rankings often name a condition or a group but not both.
    # Do not infer a direction from sign, significance, negation or a partial sentence.
    if len(text)>62 or len(PRED.findall(text))!=1:return
    bare=re.sub(r'(?:净?损失|幅度|绝对值)','',text)
    if (_SKIP.search(bare) or BLOCK.search(text)
        or re.search(r'[。；].+|相比|比较之下|相对于|显著|预测值|对照实验|增幅|降幅|比例差|组间差|相对变化|相对下降|相对升高|'
                     r'(?:降低|增加|减少|提高|下降|上升|更[高低大小长短])了?\s*[约近超一二三四五六七八九十百千万两半\d]',text)):
        return
    return hint(text,grid)

def rank_reading(phrase,grid,page):
    """Only suggest a counterexample. 'Better' needs explicit evidence of a preferred direction."""
    import unicodedata
    text=unicodedata.normalize('NFKC',phrase).strip()
    if len(text)>92 or _SKIP.search(text.replace('不及','')) or BLOCK.search(text):return
    if re.search(r'显著|幅度|优于或|约等于|统计|上下限|差异|改善量|速率变化|[。；;].+|\bsignifican',text,re.I):return
    pair=list(re.finditer(r'优于|不及|领先|落后|\b(?:outperforms?|worse than|better than|trails)\b',text,re.I))
    if len(pair)!=1 or len(PRED.findall(text))>1:return
    op=pair[0]
    if len(grid)<3 or len(grid[0])<2 or any(len(r)!=len(grid[0])for r in grid):return
    matrix=[[unicodedata.normalize('NFKC',str(v)).strip()for v in row]for row in grid]
    # Resolve the metric by its full column name, never by a value that happens to match.
    hit=_named(matrix[0],text)
    if len(hit)==1:j=hit[0][2]
    elif not hit and len(matrix[0])==2:j=1
    else:return
    header=matrix[0][j]
    def preference(s):
        high=re.search(r'准确率|正确率|召回率|精确率|命中率|\b(?:accurac(?:y|ies)|recall|precision|F1(?:[\s-]score)?|AUROC|AUC)\b',s,re.I)
        low=re.search(r'错误率|误差|延迟|时延|损失|\b(?:RMSE|MSE|MAE|error|loss|latency)\b',s,re.I)
        if bool(high)!=bool(low):return 'high' if high else 'low'
        return 'mixed' if high else ''
    source=header
    if not preference(header):
        pattern=r'(?:表|Table)\s*([A-Za-z]?\d+(?:\.\d+)*)(?![a-z0-9])'
        tags={v.casefold() for v in re.findall(pattern,page.get('table_id') or page.get('locator') or '',re.I)}
        captions=set()
        for r in page.get('sources',[]):
            raw=r.get('quote','').strip()
            m=re.match(pattern,raw,re.I)
            if m and {m[1].casefold()}==tags:captions.add(raw[:240])
        if len(captions)!=1:return
        source=captions.pop()
        if preference(' '.join(matrix[0])+' '+source)!=preference(source):return
    better=preference(source)
    if better not in ('high','low') or preference(text+' '+source)!=better:return
    # Keep acronyms case sensitive. A partial label is only considered if all
    # the remaining rows would also contradict the ranking.
    labels=[r[0] for r in matrix]
    def resolve(fragment):
        ids={i for _,_,i in _named(labels,fragment)}
        for k,label in enumerate(labels[1:],1):
            abbr=re.search(r'\(([A-Za-z][A-Za-z0-9-]{1,13})\)$',label)
            if not abbr or UNITS.fullmatch(abbr[1]) or not re.search('[A-Z]',abbr[1]):continue
            if _named(['',abbr[1]],fragment):ids.add(k)
        if ids:return (next(iter(ids)),True)if len(ids)==1 else (0,False)
        frag=re.sub(r'[\s。，,:]+$','',fragment.lstrip())
        part={k for k,t in enumerate(labels[1:],1)if re.match(r'[\u3400-\u9fff]{2}',t) and frag.startswith(t[:2])}
        return (next(iter(part)),False)if len(part)==1 else (0,False)
    first,complete=resolve(text[:op.start()])
    other,exact=resolve(text[op.end():])
    if not first or not complete or not other or first==other:return
    if re.search(r'相对|相比|与|较之|[<>≈≤≥]',text):return
    ends=[axis(labels[i]) for i in (first,other)]
    if any(UNITS.fullmatch(x)for x in ends) and ends[0]!=ends[1]:return
    def value(i):
        m=re.fullmatch('('+NUM+r')\s*(%|‰)?',matrix[i][j])
        if m:return dec(m[1]),m[2]
    a=value(first);b=value(other)
    if not a or not b or a[1]!=b[1] or a[0]==b[0]:return
    wanted=(re.fullmatch(r'优于|领先|outperforms?|better than',op[0],re.I)is not None)==(better=='high')
    if (a[0]>b[0])==wanted:return
    if not exact:
        for i in range(1,len(matrix)):
            if i==first:continue
            v=value(i)
            if not v or v[1]!=a[1] or v[0]==a[0] or (a[0]>v[0])==wanted:return
    return dict(condition=header,target=labels[first],baseline=labels[other],values=[str(a[0]),str(b[0])],
                at=[[first,j,other,j]],basis=source[:125],abbreviated=not exact,preference=better)


def rank_review(page,slide,grid,log):
    from meaning import _clause,speech_only
    roles=[(sh.get('id'),sh['text'])for sh in slide.get('shapes',[])if sh.get('text') and sh.get('name')not in ('citation','page_number','Attribution')]
    roles.append(('speech',speech_only(slide.get('notes',''))))
    for role,text in roles:
        for line in _clause(text):
            cross=rank_reading(line,grid,page)
            if cross:
                log(role,'comparison_scope','review',excerpt=line,possible=[cross],
                    reason='表头或所引表题指向另一种排序，核对指标方向与组名。'+str(cross['target'])+' / '+str(cross['baseline'])+' → '+' / '.join(cross['values']))


def review_words(slide,table,log):
    from meaning import _clause,speech_only
    from deck import norm
    fields=[(s.get('id'),s['text']) for s in slide.get('shapes',[]) if s.get('text')
            and s.get('name') not in ('Title','citation','page_number','Attribution')]
    fields.append(('speech',speech_only(slide.get('notes',''))))
    checked=set()
    for key,text in fields:
        for sent in _clause(text):
            if not (_PLAIN.search(sent) or PRED.search(sent)):continue
            checked.add(norm(sent))
            case=_opposite(sent,table)
            if case:
                log(key,'comparison_prose','review',excerpt=sent,possible=[case],
                    reason='按现有表头和组名找到反向读数。复核条件、原文、比较方向与用词，不按提示自动改判。')
            elif case is None:
                bad=_scope_hint(sent,table)
                if bad:log(key,'comparison_scope','review',excerpt=sent,possible=bad,
                           reason='这句话的比较范围需要确认。下列单元格可能是反例，也可能属于另一种条件。')
    return checked

def _bound_point(page,slide,s,cases,log):
    """A declared comparison can disambiguate 'better' and the two spoken group names.
    Compare only one chosen pair. Do not choose the right metric on behalf of the author.
    """
    if s.get('rank') or len(cases)!=1 or not page.get('point') or page['point']==page.get('claim'):return
    from meaning import point_record
    import unicodedata
    chosen=point_record(page,slide)
    if not chosen or chosen.get('error'):return
    text=unicodedata.normalize('NFKC',chosen['text'])
    if _SKIP.search(text.replace('不及','')) or re.search(r'[。；;].+',text):return
    verbs=list(PRED.finditer(text))
    if len(verbs)!=1 or verbs[0][0] not in ('优于','不及','领先','落后','高于','低于','大于','小于','持平','并列','更高','更低','更小','更大'):return
    hits=_named(['']+s['labels'],text)
    if len(hits)!=2 or {x[2] for x in hits}!={1,2}:return
    (i,j,subject),(k,end,other)=hits
    pred=verbs[0]
    if j>k or j>pred.start():return
    if end<=pred.start():
        if re.search('(?:与|和|较|同)\\s*$',text[:i]) and '相比' in text[j:k]:
            subject=other
        elif '比' not in text[j:k] and pred[0] not in ('持平','并列'):return
    elif pred.end()>k:return
    fact=cases[0]
    if subject==2:
        fact=dict(fact,op={'>':'<','<':'>','=':'='}[fact['op']],
            target=fact['baseline'],baseline=fact['target'],delta=str(dec(fact['delta']).copy_negate()))
    bad=contradiction(text,[fact],s['better'])
    if bad:
        log('point','comparison_bound_point','review',excerpt=chosen['text'],source=s['source'],
            scope=s['scope'],metric=s['metric'],labels=s['labels'],better=s['better'],possible=bad,
            reason='按作者指定的两格、组名和评价方向，这句比较与表中读数不符。先核实条件及别名，再核查表格和讲稿。')

def check_comparison(page,slide,log):
    tables=[sh for sh in slide["shapes"] if sh.get("table")]
    s=page.get("comparison")
    if not tables and s is None:return
    if len(tables)==1:
        grid=tables[0]['table']
        visited=review_words(slide,grid,log)
        if s is None:rank_review(page,slide,grid,log)
        # Wording picked from an actual shape or main speech is allowed to be
        # more specific than the section heading. No silent Q&A substitutions.
        if page.get('point') and page.get('point')!=page.get('claim'):
            from meaning import point_record
            where=point_record(page,slide)
            if where and not where.get('error'):
                text=where['text']
                from deck import norm
                if norm(text) not in visited and _opposite(text,grid) is None:
                    bad=_scope_hint(text,grid)
                    if bad:log('point','comparison_point','review',excerpt=text,possible=bad,
                               reason='要点与部分可见数据方向不同，可能存在限定条件或未识别的比较范围。')
    title=page["claim"]
    slot=next((it["slot"] for it in page.get("items",[]) if "slot" in it and it.get("text")==title),0)
    head=next((sh for sh in slide["shapes"] if sh.get("slot")==slot and sh.get("text")),None)
    if not head:head=next((sh for sh in slide["shapes"] if sh.get("text")==title),None)
    visible=head["text"] if head else title
    if s is None:
        if len(tables)==1:
            bad=hint(visible,tables[0]["table"])
            if bad:log("claim","comparison_hint","review",excerpt=visible,possible=bad,
                       reason="请核对表中比较对象、指标与条件。未指定比较范围，以下仅为候选反例。")
        return
    try:
        shape=tables[s["table_index"]]
        cases=compute(shape["table"],s)
        _bound_point(page,slide,s,cases,log)
        expected,note,focus,limits=render(s,cases)
        if s.get("pin"):
            from readout import confirm
            confirm(s,cases,visible,slide["notes"],log)
        stale=[a for a,b in zip(cases,s["cells"]) if a!=b]
        if cases!=s["cells"]:
            log(shape["id"],"comparison_cells","conflict",source=s["source"],changed=stale,original=s["cells"])
        log(shape["id"],"comparison","review" if any(x["overlap"] for x in cases) else "match",
            claim=expected,source=s["source"],scope=s["scope"],metric=s["metric"],unit=s["unit"],
            transform=s["transform"],better=s["better"],evidence=note,focus=focus,cases=cases,limits=limits)
        if not s.get("rank") and slide["notes"]==note and cases==s["cells"]:
            log("notes","calculation","match",expression="差值为 "+focus["delta"]+
                ("个百分点" if s["unit"]=="%" else s["unit"]),operation="difference",
                transform=s["transform"],source=s["source"],inputs=[focus["target"],focus["baseline"]])
        if not head or title!=visible:
            log("claim","comparison_visibility","conflict",claim=title,visible=visible if head else None)
        for obj,text,ref in (("claim",visible,expected),("notes",slide["notes"],note)):
            if text==ref:continue
            if obj=="notes" and not s.get("generated") and text==page.get("notes"):continue
            if s.get("generated") and re.sub(NUM,"#",ref)==re.sub(NUM,"#",text):
                log(obj,"comparison_value","conflict",excerpt=text,expected=ref,source=s["source"],focus=focus)
                continue
            if s.get("rank") or ("。" in text.rstrip("。") and obj=="notes"):
                log(obj,"comparison_wording","review",excerpt=text,expected=ref,source=s["source"],focus=focus)
                continue
            a,b=[position(label,text) for label in s["labels"]]
            oriented=cases
            if a>b>=0:
                oriented=[dict(x,op={">":"<","<":">","=":"="}[x["op"]],target=x["baseline"],
                               baseline=x["target"],delta=str(dec(x["delta"]).copy_negate())) for x in cases]
            bad=contradiction(text,oriented,s["better"])
            if bad:
                log(obj,"comparison_direction","conflict",excerpt=text,source=s["source"],counterexample=bad)
            elif s.get("generated") or obj=="notes":
                log(obj,"comparison_wording","review",excerpt=text,expected=ref,source=s["source"],focus=focus)
    except (IndexError,KeyError,ValueError,ArithmeticError,TypeError,AttributeError) as e:
        log("claim","comparison_invalid","conflict",reason=str(e))
