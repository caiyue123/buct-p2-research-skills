"""Compile short, editable slide text. Values always come from the author or a cited row.
No rewriting titles, cutting paragraphs, inventing units, or executing authored text."""
import re, math
from pathlib import Path
from deck import load, ensure, norm
from rehearsal import seconds as speaking
from verify_result import load as load_unique

LOC=r'[1-9]\d*\.[1-9]\d*(?:-[1-9]\d*)?'
def fields(t):
    return [v.strip() for v in t.strip().strip('|').split('|')]
class Pages(list):
    saved=None

def lines_at(text,book):
    """A quote locator must identify a single physical occurrence."""
    text=text.strip().strip('[]').replace('–','-').replace('—','-').replace('，',',').strip()
    hit=re.fullmatch(r'(?:p(?:age)?[. ]*)?(\d+)\s*[:：]\s*(.{5,})',text,re.I)
    if hit:
        k=int(hit[1]); q=norm(hit[2].strip('“”"'))
        ensure(1<=k<=len(book) and len(q)>=5,'check source page and quote: '+text)
        if getattr(book,'saved',None) is not None:
            found=[a for a,v in book.saved.items() if a.startswith(str(k)+'.') and q in norm(v)]
            ensure(len(found)==1,'use exact original addresses when importing a quotation')
            return found
        matches=[]
        for i in range(len(book[k-1])):
            for j in range(i,min(i+8,len(book[k-1]))):
                if q in norm(' '.join(book[k-1][i:j+1])):
                    if i==j or q not in norm(' '.join(book[k-1][i+1:j+1])):
                        matches.append(f'{k}.{i+1}'+(f'-{j+1}' if j>i else ''))
                    break
        ensure(len(matches)==1,'quote absent or ambiguous on p.'+str(k)+': '+text[:100]+'; use exact line IDs')
        return matches
    text=re.sub(r'(\d+)\.(\d+)-\1\.(\d+)',r'\1.\2-\3',text)
    out=[]
    for t in re.split(r'[,;\s；、]+',text):
        t=t.strip('@')
        if not t:continue
        ensure(re.fullmatch(LOC,t),'use p.line, p.first-last or page:exact short quote, got '+t)
        p,i,j=map(int,re.split(r'[.-]',t) if '-' in t else [*t.split('.'),t.split('.')[1]])
        if getattr(book,'saved',None) is not None:
            from excerpts import key
            t=key(t)[1]
            ensure(t in book.saved,'address not in the original excerpts: '+t)
        else:
            ensure(1<=p<=len(book) and 1<=i<=j<=len(book[p-1]),f'unknown address {t}; '+(f'p.{p} has {len(book[p-1])} lines' if p<=len(book) else f'{len(book)} physical pages'))
        out.append(t)
    ensure(out,'empty source locator')
    return list(dict.fromkeys(out))

def misplaced(text):
    """Collect unambiguous formatting mistakes. Never manufacture an address, heading, or answer."""
    results={}
    def add(n,word):
        results.setdefault(word,[]).append(n)
    table=False
    for no,raw in enumerate(text.splitlines(),1):
        s=raw.strip().replace('｜','|').replace('＠','@')
        if not s or s.startswith(('~~~',chr(96)*3,'<!--')):continue
        if s.startswith('#'):table=False
        if s.startswith('|'):
            cells=fields(s)
            if not table and len(cells)>1 and re.fullmatch(r'@\s*'+LOC+r'(?:\s+@?'+LOC+r')*',cells[-1]):
                add(no,'表格第一行要写列名和单位，不能从数据行开始。')
            table=True
            continue
        if re.search(r'@\s*(?:页(?:码)?[.．]行(?:号)?|page\.line)(?![a-z])',s,re.I):
            add(no,'把 @页.行 换成数字。正文的 @ 另起一行，多个地址用空格分开，竖线后写实际表号或章节。')
        elif s.startswith(('=','＝','>','》','＞')) and re.search(r'(?:[。.!！ ]|^)@\s*'+LOC+r'(?:\s|$|\|)',s):
            add(no,'主张和主讲中不能夹带行号。把 @ 和地址移到独立一行。')
        if s.startswith(('?','？')):
            pair=fields(s[1:])
            if len(pair)!=2 or not all(pair):
                add(no,'问题和备答写在同一行，用 ? 问题 | 回答。主讲写在单独的 > 行。')
        if s.startswith(('>','》','＞')) and re.search(r'[。！!]\s*\?\s+\S',s):
            add(no,'主讲末尾混入了提问。备答单独写一行 ? 问题 | 回答。')
    return ['第 '+', '.join(map(str,ns[:8]))+' 行　'+k for k,ns in results.items()]


def read_markdown(text):
    format_issues=misplaced(text)
    if format_issues:raise ValueError('\n'.join(format_issues))
    pages=[];meta={}
    for no,raw in enumerate(text.splitlines(),1):
        s=raw.strip().replace('｜','|')
        if not s or s.startswith('~~~') or s.startswith(chr(96)*3) or s=='---' or s.startswith('<!--') and s.endswith('-->'):continue
        if s.startswith('#'):
            t=s.lstrip('#').strip()
            m=re.fullmatch(r'(.+?)\s*\|\s*(\d+)\s*(?:s|秒)?',t)
            page={'title':m[1].strip() if m else t,'_line':no}
            if m:page['seconds']=int(m[2])
            pages.append(page)
            continue
        if not pages:
            if s.startswith('%'):
                v=s[1:].strip()
                if '=' in v:
                    name,val=v.split('=',1)
                    name,val=name.strip(),val.strip()
                    ensure(name in ('layout','cover_layout','font','lang','mode','byline','master','body_pt','title_pt','footer_pt','accent','ink','title_color','muted','table_head','table_tint','table_body','numbers','audience','cover','seconds'),'unknown setting '+name)
                    if name in ('accent','ink','title_color','muted','table_head','table_tint'):
                        from palette import rgb
                        val=rgb(val.removeprefix('#'))
                        ensure(val,f'line {no}: use six RGB digits for {name}, e.g. 1F497D')
                    if name in ('layout','cover_layout','master','body_pt','title_pt','footer_pt','seconds') and val.isdigit():val=int(val)
                    elif name in ('numbers','cover') and val in ('on','off','false','true'):val=val in ('on','true')
                    meta[name]=val
                else:meta['byline']=v
                continue
            raise ValueError(f'line {no}: begin a slide with # and a short heading')
        flag=s[0]
        body=s[1:].strip()
        def once(k,v):
            ensure(k not in page,f'line {no}: duplicate {k} in {page["title"]}')
            page[k]=v
        if flag in ('>','》','＞'):
            page['talk']=(page.get('talk','')+' '+body).strip()
        elif flag in ('=','＝'):once('point',body)
        elif flag in ('@','＠','+'):
            cols=fields(body)
            ensure(1<=len(cols)<=2,f'line {no}: @ addresses | visible source')
            if flag=='+':page.setdefault('_more',[]).append(cols[0])
            else:page.setdefault('_core',[]).append(cols[0])
            if len(cols)>1 and cols[1]:
                page['credit']=' · '.join(dict.fromkeys(x for x in (page.get('credit',''),cols[1]) if x))
        elif flag in ('-','•','*'):
            cols=fields(body)
            if len(cols)==3:
                name,value,meaning=cols
                ensure(all(cols) and re.search(r'\d',value) and len(value)<=32 and not re.search(r'[@{}*]',value),
                       f'line {no}: - 指标或条件 | 一个短读数和单位 | 说明。普通要点只用一个竖线。')
                page.setdefault('_readings',[]).append([name,value,meaning])
            else:
                ensure(1<=len(cols)<=2,f'line {no}: - heading | explanation or - paragraph')
                page.setdefault('detail',[]).append(cols[0] if len(cols)==1 else cols)
        elif flag in ('?','？'):
            cols=fields(body)
            ensure(len(cols)==2,f'line {no}: ? question | supported answer')
            once('qa',cols)
        elif flag in ('!','！'):
            cols=fields(body)
            ensure(len(cols)>=2,f'line {no}: ! caption address | what to check in the visual')
            page.setdefault('_figs',[]).append(cols)
        elif flag=='|':
            row=fields(s)
            if not all(re.fullmatch(r':?-+:?',cell) for cell in row):
                page.setdefault('_table',[]).append(row)
        elif flag=='←':once('_origin',fields(body))
        elif flag in ('Δ','∆'):
            page.setdefault('_arithmetic',[]).append(fields(body))
        elif flag in ('&','＆'):
            cols=fields(body)
            ensure(len(cols)==3,f'line {no}: & R1C1 | raw PDF token | precise visual evidence')
            page.setdefault('_symbols',[]).append(cols)
        elif flag in (':','：'):
            cols=fields(body)
            ensure(len(cols)==2 and all(cols),f'line {no}: : address | short experimental condition')
            once('_setup',cols)
        elif flag in ('~','～'):once('why',body)
        elif flag=='^':once('decision',body)
        else:
            raise ValueError(f'line {no}: use a slide prefix (# @ = - > ? ! | +). Found {s[:80]}')
    ensure(pages,'no slides found')
    return dict(meta,slides=pages)


def page_note(text):
    """Read a short authored note. Keep words verbatim, reject partial, mixed or duplicate fields."""
    tags=('标题','判断','主讲','问题','回答')
    aliases={'题名':'标题','小标题':'标题','结论':'判断','主张':'判断','讲稿':'主讲','口述':'主讲','提问':'问题','备答':'回答','答案':'回答',
             'title':'标题','claim':'判断','talk':'主讲','question':'问题','answer':'回答'}
    rows=[s.strip() for s in text.splitlines() if s.strip()]
    hint='按顺序写三行 标题、判断、主讲。可再写两行 问题、回答。每项一行，不要抄写表格或格式说明。'
    ensure(len(rows)in(3,5),hint)
    words=[];prefix=[]
    for label,s in zip(tags,rows):
        m=re.fullmatch(r'(?:[-*]\s+)?(?:\*\*)?([a-zA-Z]{3,12}|[\u3400-\u9fff]{2,3})(?:\*\*)?\s*[：:]\s*(?:\*\*)?(.*)',s)
        key=m and aliases.get(m[1].lower(),m[1])
        if key in tags:
            ensure(label==key,hint)
            prefix.append(label)
            s=m[2].strip()
        ensure(s and not re.search(r'[\x00|｜]|^([#@=?<>％%！!？＞]|\x60{3})',s),hint)
        ensure(s not in tags and s not in aliases,hint)
        words.append(s)
    ensure(not prefix or len(prefix)==len(rows),hint)
    return words

def comparison_note(rows,header,names,title,compare):
    """Make a *reading* of two cells, not an interpretation. Decimal signs stay on the difference."""
    from table_voice import NUM, read
    ensure(isinstance(compare,(tuple,list)) and len(compare)==3 and all(type(i)is int and 0<i<1000 for i in compare),
           'give minuend row, subtrahend row and data column as positive integers')
    a,b,j=compare
    ensure(a!=b and max(a,b)<=len(rows) and j<len(header),'choose distinct displayed rows and a displayed data column')
    ensure(isinstance(title,str)and title.strip() and not re.search(r'[\r\n|｜{}]',title),'give a short --title')
    matrix=[header]+[[n]+row[1:-1]for n,row in zip(names,rows)]
    ensure(all(len(r)==len(header)for r in matrix)and not any(re.search(r'[{}]|\*\*',s)for r in matrix for s in r),
           'check clean row labels and the number of columns')
    left,right=names[a-1],names[b-1]
    vals=[NUM.fullmatch(matrix[n][j])for n in (a,b)]
    ensure(all(vals)and vals[0][2]==vals[1][2],'choose simple values with matching units. Read ±, intervals and bounds directly.')
    h=header[j]
    m=re.fullmatch(r'([^()（）\[\]]+?)\s*(?:\(([^()（）\[\]]{1,18})\)|（([^()（）\[\]]{1,18})）|\[([^()（）\[\]]{1,18})\])\s*',h)
    measure=(m[1]if m else h).strip()
    sym=vals[0][2]
    u=(next(x for x in m.groups()[1:] if x).strip().replace('％','%') if m else sym or '')
    ensure(measure and not re.search(r'[%％‰()（）\[\]]',measure) and u and not(sym and m),
           'give units once. Use literal % in cells or put e.g. （%） or （株） at the end of the header.')
    ensure(u in ('%','‰') or re.fullmatch(r'[a-zA-Zµμ°℃株人个次件份项台枚粒例组只对天年月日分钟小时秒毫瓦克千米升元吨套条架艘块种辆篇本分点]{1,10}',u),
           'use a simple, explicit unit or write the comparison manually')
    ensure(not re.search(r'百分|百分点|千分|(?:^|\W)(?:ci|sd|se|sem|pp|n|log)\b',u,re.I),
           'give measurement units only, not interval designators')
    delta={'%':'个百分点','‰':'个千分点'}.get(u,u)
    suffix='' if sym else (u if u in ('%','‰') else ' '+u)
    x='R'+str(a)+'C'+str(j);y='R'+str(b)+'C'+str(j)
    vx='{{'+x+'}}'+suffix;vy='{{'+y+'}}'+suffix
    diff='{{'+x+'-'+y+'}} '+delta
    def pad(s):
        return (' ' if re.match('[A-Za-z0-9(]',s)else '')+s+(' ' if re.search('[A-Za-z0-9)]$',s)else '')
    aa,bb,what=map(pad,(left,right,measure))
    point=f'{aa.lstrip()}的{what}为 {vx}，{bb.lstrip()}为 {vy}。'
    space='' if suffix and re.search(r'[\u3400-\u9fff]$',suffix) else ' '
    speech=f'看{what}这一列。我按表中读数复算，用{aa}的 {vx}{space}减去{bb}的 {vy}，差值为 {diff}。'
    read(point,matrix,'claim')
    read(speech,matrix,'speech')
    return title.strip(),point,speech


def data_page(rows,header,names,credit,note,cite,book,*,compare=None,title=None):
    """Produce a single Markdown section from a verified row selection and the speaker's own words."""
    def pipe(s):
        ensure(isinstance(s,str)and s.strip() and len(s.splitlines())==1,'one line per option')
        v=fields(s.replace('｜','|'))
        ensure(all(v),'no empty cells');return v
    h=pipe(header)
    ensure(len(h)>=2,'header = label | metric (unit) ...')
    data=[pipe(s)for s in rows]
    labels=pipe(names) if names is not None else [row[0] for row in data]
    ensure(len(labels)==len(data)>0 and len(set(labels))==len(labels),'give an unambiguous --labels value per row in order, separated with |')
    ensure(credit and not re.search(r'[\n\r\x00|｜]',credit) and credit.strip(),'supply a short --credit, e.g. the actual table number')
    if compare is not None or title is not None:
        ensure(note is None,'choose --note or --title with --compare')
        title,point,talk=comparison_note(data,h,labels,title,compare)
        qa=[]
    else:
        ensure(isinstance(note,str),'write a short note')
        title,point,talk,*qa=page_note(note)
    lines=['# '+title,'= '+point,'| '+' | '.join(h)+' |']
    addr=[]
    for n,(name,row) in enumerate(zip(labels,data),1):
        ensure(len(row)==len(h)+1 and row[-1].startswith('@')and not name.startswith('@'),'align the labels, selected readings and header')
        addr.append(row[-1][1:])
        cells=[name]+row[1:]
        if compare is not None and n in compare[:2]:
            j=compare[2]
            cells[j]='**'+cells[j]+'**'
        lines.append('| '+' | '.join(cells)+' |')
    addresses=list(dict.fromkeys([*addr,*(cite or [])]))
    ensure(all(re.fullmatch(LOC,q) for q in addresses),'give physical page.line or page.start-end after --cite')
    lines_at(' '.join(addresses),book)
    lines+=['@ '+' '.join(addresses)+' | '+credit.strip(),'> '+talk]
    if qa:lines.append('? '+' | '.join(qa))
    result='\n'.join(lines)+'\n'
    parsed=read_markdown(result)['slides']
    ensure(len(parsed)==1 and parsed[0]['title']==title,'title parsed as a duration, check title')
    tabulate(parsed[0]['_table'],book)
    return result

def tabulate(lines,book,decision=""):
    ensure(len(lines)>1,'table needs a header and a source per data row')
    heads=list(lines[0]); rows=[]; from_graph=[]; by_column=[]; focus=[]; labelled=[]
    # A literal citation heading can be discarded only if the same edge of every row has a real locator.
    header_tags=('@','source','来源','出处','行号','证据')
    for side in (-1,0):
        h=heads[side].replace('＠','@').replace('．','.').replace(' ','').lower()
        if h in ('@页.行','@页码.行号','@page.line'):
            ensure(len(heads)>2 and all(len(r)==len(heads) and re.fullmatch(r'@\s*'+LOC+r'(?:\s+'+LOC+r')*',r[side]) for r in lines[1:]),'表头不写 @页.行。每个数据行末尾加 @ 和实际数字地址。')
            heads.pop(side)
            break
    if len(lines[1])==len(heads) and heads[-1].lower() in header_tags:heads.pop()
    if len(lines[1])==len(heads) and heads[0].lower() in header_tags:heads.pop(0)
    ensure(len(heads)>1 and all(heads),'give the table column names, including units')
    for row in lines[1:]:
        a=list(row)
        ensure(len(a)==len(heads)+1, f'expected {len(heads)} cells and one @row: {row}。表头只写展示列，数据行比表头多一格 @实际地址。')
        where=a.pop(0 if a[0].startswith('@') else -1).lstrip('@').strip()
        # Paired Markdown delimiters are visual emphasis only. A trailing significance
        # marker, an operator, a sign and the exact printed precision remain literal.
        for col,cell in enumerate(a):
            marked=re.fullmatch(r'\*\*([^*]+)\*\*',cell)
            if marked and marked[1].strip():
                a[col]=marked[1].strip()
                if col:focus.append([len(rows)+1,col])
        printed=re.fullmatch(r'(?i)(?:图|fig[.]?)\s*([1-9]\d*\.[1-9]\d*)',where)
        if printed:
            where=printed[1]
            ensure(len(decision.strip())>=12,'图中标注须加一行 ^ 说明分图、各行列、单位及标签的读法。')
            ensure(all(re.fullmatch(r'[-−+]?\d+(?:[.]\d+)?[%％]?',s) for s in a[1:]),
                   '图中标注只按原有精度逐字抄录。估读用 ≈ 和普通图注地址，区间或公式另写。')
            labelled.append([len(rows)+1,where,decision])
        addr=lines_at(where,book)
        if len(addr)>1 and len(where.split())==len(a)-1:
            addr=[lines_at(k,book)[0] for k in where.split()]
        if any(x.startswith('≈') for x in a[1:]):
            ensure(all(re.fullmatch(r'≈\s*[-−+]?\d+(?:\.\d+)?%?',s) for s in a[1:]),'keep graph estimates in separate rows, with ≈ on every reading')
            ensure(len(addr) in (1,len(a)-1),'estimate row needs one caption address, or one per data column')
            ensure(len(decision.strip())>=10,'add ^ with exact figure, panel, series, axes and reading basis for graph estimates')
            from_graph.append([len(rows)+1,addr,decision])
        elif len(addr)>1:
            ensure(len(addr)==len(a)-1,'give one source line for the row or one address per displayed data column')
            ensure(all(re.fullmatch(r'[1-9]\d*\.[1-9]\d*',s)for s in addr),'join single lines only, or keep different source rows separate')
            ensure(len(decision.strip())>=10,'add ^ to identify the row key, original tables, conditions and scope of comparison')
            by_column.append([len(rows)+1,addr,decision])
        rows.append([addr[0],*a])
    matrix=dict(headers=heads,rows=rows,numeric=any(re.search(r'\d',v) for row in rows for v in row[2:]))
    if labelled:matrix['labelled']=labelled
    if from_graph:matrix['estimates']=from_graph
    if by_column:matrix['column_sources']=by_column
    if focus:matrix['focus']=focus
    return matrix

def picture(cols,crops,book):
    a,check,*extra=cols
    a=a.strip().lstrip('@')
    if a not in crops:
        byid=[x for x,v in crops.items() if re.sub(r'\D','',v['figure_id'])==re.sub(r'\D','',a)
              and re.fullmatch(r'(?i)(?:Fig(?:ure)?\.?|图)\s*\d+',a)]
        if len(byid)==1:a=byid[0]
    rect=None
    if extra and extra[0]:
        nums=re.split('[,， ]+',extra[0].strip('[]'))
        ensure(len(nums)==4,'crop uses left top width height, in PDF points')
        rect=[float(x) for x in nums]
        ensure(all(math.isfinite(x) for x in rect),'invalid crop')
    ensure(len(extra)<=2,'after check: optional x y w h | panel letter or figure number')
    if a in crops:
        tag=crops[a]['figure_id']
        part=extra[1].strip() if len(extra)>1 else ''
        if part and not re.fullmatch('[a-zA-Z]',part):
            compact=lambda t:re.sub(r'(?i)^(?:fig(?:ure)?\.?|图)\s*','',t).strip().lower()
            val=compact(part);base=compact(tag)
            ensure(val==base or val.startswith(base) and re.fullmatch('[a-z]',val[len(base):]),f'figure mismatch: {tag} and {part}')
            part=val[len(base):]
        ref=[a,check]
        ensure(not part or rect,'panel letter needs a precise crop')
        if rect:ref.extend([rect,part])
        return ref,a,tag+part
    ensure(rect and len(extra)>1, f'no verified crop candidate {a}; inspect desk/figures.png or use ! p.line | check | x y w h | Fig. N')
    loc=lines_at(a,book)[0]
    p,j=map(int,loc.split('-')[0].split('.'))
    fid=extra[1]
    phrase=book.saved[loc] if getattr(book,'saved',None) is not None else book[p-1][j-1]
    entry=dict(n=p,rect=rect,condition=phrase[:110],check=check)
    if re.match(r'(?i)^(?:eq(?:uation)?\.?|式)\s*',fid):
        entry['equation']=re.sub(r'(?i)^(?:eq(?:uation)?\.?|式)\s*','',fid)
    else:entry['figure_id']=fid
    return entry,loc,fid

def credited(tag,credit):
    """Allow short citation lists, but do not guess a panel or expand ranges."""
    identifier=re.sub(r'(?i)^(?:fig(?:ure)?\.?|图|eq(?:uation)?\.?|式)\s*','',tag)
    prefix=r'(?:式|eq(?:uation)?s?\.?)' if re.match(r'(?i)式|eq',tag) else r'(?:图|fig(?:ure)?s?\.?)'
    previous=r'(?:\s*[sA]?\d+(?:\.\d+)*[a-z]?\s*(?:[,，、]\s*(?:and\b)?|和|与|及|and\b))*'
    return bool(re.search(prefix+previous+r'\s*'+re.escape(identifier)+r'(?![a-z0-9]|\.\d)',credit,re.I))

def arithmetic(text):
    """Bounded decimal arithmetic. The only input language is numbers, parentheses,
    +, -, *, /, ^ and sqrt. Walk expressions directly, never eval the manuscript."""
    import ast,decimal
    D=decimal.Decimal
    s=text.strip().replace('×','*').replace('÷','/').replace('−','-').replace('^','**')
    ensure(len(s)<=170 and re.fullmatch(r'[0-9esqrtE.+*/() -]+',s),'use only decimal numbers, + - * / ^ sqrt() and parentheses. No units inside formula.')
    values=[]
    def visit(a,depth=0):
        ensure(depth<=12,'shorten the calculation')
        def sub(x):return visit(x,depth+1)
        if isinstance(a,ast.Constant) and type(a.value) in (int,float):
            literal=ast.get_source_segment(s,a)
            ensure(len(literal)<=28 and re.fullmatch(r'(?:\d+\.?\d*|\.\d+)(?:[Ee][-+]?\d{1,2})?',literal),'use decimal notation')
            values.append(literal)
            x=D(literal)
        elif isinstance(a,ast.UnaryOp) and type(a.op) in (ast.UAdd,ast.USub):
            x=sub(a.operand)
            if isinstance(a.op,ast.USub):x=-x
        elif isinstance(a,ast.BinOp):
            l,r=sub(a.left),sub(a.right)
            if isinstance(a.op,ast.Add):x=l+r
            elif isinstance(a.op,ast.Sub):x=l-r
            elif isinstance(a.op,ast.Mult):x=l*r
            elif isinstance(a.op,ast.Div):x=l/r
            elif isinstance(a.op,ast.Pow):
                ensure(abs(r)<=40,'exponent out of range')
                x=l**r
            else:raise ValueError('unsupported arithmetic operator')
        elif isinstance(a,ast.Call) and isinstance(a.func,ast.Name) and a.func.id=='sqrt' and len(a.args)==1 and not a.keywords:
            x=sub(a.args[0]).sqrt()
        else:raise ValueError('only arithmetic expressions are accepted')
        ensure(x.is_finite() and abs(x.adjusted())<=90,'outside supported number range')
        return x
    try:
        with decimal.localcontext() as ctx:
            ctx.prec=45;ctx.Emin=-500;ctx.Emax=500
            return visit(ast.parse(s,mode='eval').body),values
    except (decimal.DecimalException,SyntaxError,OverflowError) as e:raise ValueError('check arithmetic, sign, domain and divisor') from e

def replicate(formula):
    from decimal import Decimal as D,localcontext
    f=re.fullmatch(r'(.+?)\s*(≈|=|~)\s*([+−-]?(?:\d{1,24}(?:\.\d{1,16})?|\.\d{1,16})(?:[eE][+−-]?\d{1,2})?)',formula.strip())
    ensure(f,'write expression = result or expression ≈ rounded value; put unit and assumptions in the explanation')
    x,values=arithmetic(f[1])
    v=f[3].replace('−','-')
    expected=D(v)
    with localcontext() as ctx:
        ctx.prec=45
        ok=x==expected if f[2]=='=' else abs(x-expected)<=D('.5')*D(10)**expected.as_tuple().exponent
        ensure(ok and (expected==0 or x*expected>0),f'{formula} gives {x:.12g}; check substitution or use ≈ with correct rounding')
    return dict(kind='speaker arithmetic',formula=formula,value=v,checked_value=str(x),
                magnitude_tokens=values,approximate=f[2]!='=')

def derivation(cols,book):
    ensure(len(cols)==3 and len(cols[2].strip())>=5,'Δ expression ≈ value | source addresses | units, assumptions and comparison')
    row=replicate(cols[0])
    loc=lines_at(cols[1],book)
    row.update(source_addresses=loc,explanation=cols[2],field='speaker calculation')
    return row

def cell_math(p):
    """Apply one calculation rule to the manuscript and reopened native table."""
    from table_voice import read,ANY
    matrix=p['matrix'];rows=matrix['rows']
    data=[matrix['headers']]+[r[1:] for r in rows]
    audit=[]
    def compute(x,field):
        if isinstance(x,str):
            x=re.sub(r'\{\{\s*(R\d+C\d+)\s*[-−]\s*(R\d+C\d+)\s*\}\}',r'{{\1-\2}}',x,flags=re.I)
            if not ANY.search(x):return x
            _,track=read(x,data,field)
            for t in track:
                if t['kind']!='difference of printed values':continue
                a,b=t['cells']
                def item(c):
                    r,j=c['at']
                    line=next((addr[j-1] for n,addr,_ in matrix.get('column_sources',[]) if n==r),rows[r-1][0])
                    return [c['value'],c['column'],c['row'],line]
                header=a['column']
                u=re.search(r'(?:\(([^()]+)\)|（([^（）]+)）|\[([^\]]+)\])\s*$',header)
                unit=t.get('printed_unit') or ('%' if re.search('[%％]',header) else next((v for v in u.groups() if v),'') if u else '')
                audit.append(dict(formula=t['marker'],field=field,left=item(a),right=item(b),value=t['printed'],
                                  unit={'%':'pp','‰':'per mille points'}.get(unit,unit)))
            return x
        if isinstance(x,list):return [compute(v,field) for v in x]
        if isinstance(x,dict):return {k:compute(v,field) for k,v in x.items()}
        return x
    for k in ('title','point','detail','talk','qa'):
        if k in p:p[k]=compute(p[k],k)
    return audit

def allocate(pages,limits,total):
    fixed=[i for i,p in enumerate(pages) if 'seconds' in p]
    for i in fixed:ensure(type(pages[i]['seconds']) is int and pages[i]['seconds']>0,'give positive whole seconds')
    exact=next((int(n) for k,t,n,s in limits if k=='duration_seconds' and t=='exact'),None)
    cap=min([int(n) for k,t,n,s in limits if k=='duration_seconds' and t in ('exact','max')] or [10**7])
    target=next((int(n) for k,t,n,s in limits if k=='duration_seconds' and t=='target'),None)
    need=max([int(n) for k,t,n,s in limits if k=='duration_seconds' and t=='min'] or [1])
    def spoken(p):
        words=p['talk']
        if p.get('setup') and len(p['setup'])==2:words=words.replace('{{setup}}',p['setup'][1])
        return speaking(words)
    guessed=[math.ceil(spoken(p)+ (5 if p.get('matrix') or p.get('fig') else 2)) for p in pages]
    left=[i for i in range(len(pages)) if i not in fixed]
    used=sum(pages[i]['seconds'] for i in fixed)
    spoken=sum(guessed[i] for i in left)
    want=exact or total or target or (min(math.floor(cap*.95),round(spoken*1.10)+used) if cap<10**7 else spoken+used)
    want=max(need,min(want,cap))
    if not left:
        ensure(used<=cap and used>=need,f'planned {used}s; limit {cap}s; omit per-slide times to allocate automatically')
        return
    rest=want-used
    ensure(rest>=len(left),f'{rest}s left for {len(left)} slides; check duration')
    frac=[(rest-len(left))*guessed[i]/sum(guessed[k] for k in left) for i in left]
    alloc=[1+int(x) for x in frac]
    for j in sorted(range(len(left)),key=lambda j:frac[j]%1,reverse=True)[:rest-sum(alloc)]:alloc[j]+=1
    for i,n in zip(left,alloc):pages[i]['seconds']=n

def printed_pages(book):
    """Read printed journal markers, not the PDF length. Supplements may start after the print issue."""
    if not book:return None
    def edge(rows):
        for j,s in enumerate(rows,1):
            if j>4 and j<=len(rows)-4:continue
            bars=[p.strip() for p in re.split('[|｜]',s)]
            if not 3<=len(bars)<=6:continue
            left=bool(re.fullmatch(r'\d{1,6}',bars[0]))
            right=bool(re.fullmatch(r'\d{1,6}',bars[-1]))
            if left==right:continue
            num=int(bars.pop(0 if left else -1))
            if not (num and re.fullmatch(r'[\w][\w&.,:/\-\s]{1,75}',bars[0])):continue
            vol=re.fullmatch(r'(?i)(?:vol(?:ume)?\.?\s*|第\s*)(\d{1,5})(?:\s*卷)?',bars[1])
            if vol:return bars[0],vol[1],num,j
    rows=[]
    for i,raw in enumerate(book,1):
        cell=edge(raw)
        if not cell or rows and (cell[:2]!=rows[0][:2] or cell[2]!=rows[-1][2]+1):break
        rows.append(cell)
    if len(rows)<3:return None
    title,volume,start,line=rows[0]
    return dict(journal=title,volume=volume,first=start,last=rows[-1][2],begin=f'1.{line}',end=f'{len(rows)}.{rows[-1][3]}')

def verify_imprint(authors,book):
    """Reject a bibliographic range that cuts off a verified later printed page.
    A bare PDF number is not a journal page. No inference from general reference lists."""
    z=printed_pages(book)
    if not z:return
    record=r'(?i)'+re.escape(z['journal'])+r'[\s,，.]+(?:(?:vol(?:ume)?\.?|第)\s*)?'+re.escape(z['volume'])
    record+=r'(?:\s*卷)?(?:\s*[（(]\d+[)）])?[\s:：,，.]+(?:pp?\.?\s*|pages?\s*)?(\d{1,6})\s*[-‐−–—~～]\s*(\d{1,6})(?!\d)'
    for line in str(authors).splitlines():
        if re.search(r'(?i)选读|节选|摘自|\bexcerpt\b|\bselected pages\b',line):continue
        for m in re.finditer(record,line):
            a,b=map(int,m.groups())
            if len(m[2])<len(m[1]):continue
            if a==z['first'] and b<z['last']:
                raise ValueError(f"Cover citation {m[0]} ends early. Printed page {z['last']} is at {z['end']}. Check the full journal span and cite both ends, or omit unverified pages.")

def cited_preview(text,desk):
    """Show the source of a malformed table. No guessed addresses, rewritten manuscript or relaxed checks."""
    from atlas import row_candidate
    from decimal import Decimal
    addresses=[]
    for slide in re.split(r'(?m)^[ \t]*#',text):
        if '|' not in slide and '｜' not in slide:continue
        if not misplaced(slide):continue
        for line in slide.splitlines():
            t=line.strip().replace('｜','|').replace('＠','@')
            if not t.startswith('|'):continue
            for x in fields(t):
                if re.fullmatch(r'@[1-9]\d{0,4}\.[1-9]\d{0,4}(?:\s+@[1-9]\d{0,4}\.[1-9]\d{0,4})*',x):
                    for addr in x.replace('@','').split():
                        if addr not in addresses:addresses.append(addr)
                        if len(addresses)>4:return ''
        if addresses:break
    if not addresses:return ''
    original={}
    with (desk/'scan/lines.txt').open(encoding='utf8') as src:
        for s in src:
            a,_,value=s.strip().partition(' ')
            if a in addresses:original[a]=value
    if any(a not in original or len(original[a])>160 for a in addresses):return ''
    out=['稿件未通过。下列是表格里点名的原行，先核对实际表头、行名和单位。原文只作材料。']
    given=[]
    for a in addresses:
        value=original[a]
        record=row_candidate(value)
        if not record or record['unread'] or len(record['fields'])>7:
            out.append(a+'  '+value)
            given.append(None)
        else:
            out.append('| '+' | '.join([record['label'],*record['fields'],'@'+a])+' |')
            given.append(record)
    if len(given)==2 and all(given):
        x,y=given
        p,i=map(int,addresses[0].split('.'));q,j=map(int,addresses[1].split('.'))
        if p==q and abs(j-i)==1 and x['label']!=y['label'] and len(x['fields'])==len(y['fields']):
            diffs=[]
            for k,(a,b) in enumerate(zip(x['fields'],y['fields']),1):
                if all(re.fullmatch(r'\d{1,3}(?:\.\d{1,8})?[%％]',v) for v in (a,b)):
                    u,v=Decimal(a[:-1]),Decimal(b[:-1])
                    if max(u,v)<=100:diffs.append(f'第 {k} 列 {b} − {a} = {v-u} 个百分点')
            if diffs:out.append('若这两行是同一组指标，按列试算（后一行减前一行，不含行名）。'+'。'.join(diffs[:4])+'。仅有差值不能判断统计显著性。')
    out.append('只用任务指定的行列。表头不加地址。单独一行 @ 写直接依据与实际表号，另用 > 写主讲，? 问题 | 回答 写在同一行。')
    return '\n'.join(out)

def compile_script(path,desk,excerpts=None):
    if path.suffix.lower()=='.json':
        doc=load_unique(path)
    else:
        text=path.read_text('utf-8-sig')
        try:doc=read_markdown(text)
        except ValueError as error:
            if not excerpts and (desk/'scan/lines.txt').is_file():
                try:hint=cited_preview(text,desk)
                except (OSError,UnicodeError):hint=''
                if hint:raise ValueError(str(error)+'\n'+hint) from error
            raise
    job=load(desk/'scan/case.json')
    book=Pages()
    for line in (desk/'scan/lines.txt').read_text('utf8').splitlines():
        j,s=line.split(' ',1); n,l=map(int,j.split('.'))
        while len(book)<n:book.append([])
        book[n-1].append(s)
    crops=load(desk/'figures.json')['items'] if (desk/'figures.json').is_file() else {}
    if excerpts:
        locked=load_unique(Path(excerpts))
        ensure(locked.get('paper_hash')==load(desk/'job.json')['paper_hash'],'different paper; read again')
        book.saved=locked['quotes']
        crops=locked.get('figures',{})
    slides=doc['slides']; problems=[];calculations={}
    for kind,op,n,where in job['limits']:
        if kind=='pages' and op in ('exact','min','max') and not {'exact':len(slides)==n,'min':len(slides)>=n,'max':len(slides)<=n}[op]:
            problems.append(f'{len(slides)} slides, require {op} {n:g} ({where})')
    cover=doc.get('cover',True)
    for i,p in enumerate(slides,1):
        line=p.pop('_line',None)
        try:
            if '_readings' in p:
                figures=p.pop('_readings')
                ensure(not (i==1 and cover) and len(figures) in (2,3) and not any(k in p for k in ('detail','_table','_figs','matrix','fig','pair','role')),
                       '读数并排只用于正文，写两或三条 - 条件 | 读数和单位 | 解释。另有普通要点或图表时，请改用 - 条件 | 读数和解释。')
                ensure(len({v[0] for v in figures})==len(figures),'用不同的指标或条件名称，说明各读数的归属。')
                p['detail']=[[a,b+'\n'+c]for a,b,c in figures]
                p['role']='readings'
            for cols in p.pop('_arithmetic',[]):
                row=derivation(cols,book)
                calculations.setdefault(str(i),[]).append(row)
                p.setdefault('_more',[]).extend(row['source_addresses'])
            if '_table' in p:
                p['matrix']=tabulate(p.pop('_table'),book,p.get('decision',''))
                for _,addresses,_ in p['matrix'].get('estimates',[]):
                    p.setdefault('_more',[]).extend(addresses)
            if '_symbols' in p:
                ensure('matrix' in p,'visual transcriptions require a table')
                p['matrix']['symbols']=p.pop('_symbols')
            pics=[]
            if '_figs' in p:
                pics=[picture(x,crops,book) for x in p.pop('_figs')]
                ensure(len(pics)<=3,'use one or two figures, or two examples and a comparison figure')
                if len(pics)==1:p['fig']=pics[0][0]
                else:p['pair']=[[v,v[1] if isinstance(v,list) else v['check']] for v,a,tag in pics]
                for pic,a,tag in pics:
                    p.setdefault('_more',[]).append(a)
                    if not credited(tag,p.get('credit','')):
                        p['credit']=(' · '.join(filter(None,[p.get('credit'),tag])))
            if p.get('matrix',{}).get('labelled'):
                rows=p['matrix']['labelled']
                ensure(len(pics)==1 and p.get('fig') and not p.get('pair'),'表内 @图 需要同页的一幅原图。先 show 原页，再用 ! 图注地址 | 核读要点。')
                ensure(all(where==pics[0][1] for _,where,_ in rows),
                       '表内每个 @图 只能指向本页 ! 所用的同一条图注。')
                ensure(len(pics)==1 and not p['matrix'].get('symbols') and not p['matrix'].get('estimates')
                       and not p['matrix'].get('column_sources'),'图中标注须与符号修正、跨表行、曲线估读分开。')
                ensure(re.search(r'(?i)图中标注|图中读数|据图转录|抄自图|labels from fig|transcribed',p.get('credit','')),
                       '在 @ 的短出处注明“图中标注”或“据图转录”。')
            for key in ['core','more']:
                if '_'+key in p:
                    p[key]=' '.join(dict.fromkeys(a for s in p.pop('_'+key) for a in lines_at(s,book)))
            if '_setup' in p:
                src,sentence=p.pop('_setup')
                ensure(not (i==1 and cover),'use a linked condition on a body slide, not the title page')
                ensure(not (p.get('fig') and p.get('matrix')),'put the condition in the point or body on a figure-plus-table slide')
                ensure(p.get('talk','').count('{{setup}}')==1,'put {{setup}} once in > to say the projected condition')
                ensure('{' not in sentence and '}' not in sentence,'use a literal condition without fields')
                p['setup']=[' '.join(lines_at(src,book)),sentence]
            if '{{setup}}' in p.get('talk',''):ensure(p.get('setup'),'add : address | short experimental condition')
            if i==1 and cover and p.get('more'):
                p['core']=' '.join(filter(None,[p.get('core'),p.pop('more')]))
            if i==1 and cover and line:
                rows=p.pop('detail',[])
                if rows:p['authors']='\n'.join('  '.join(x) if isinstance(x,list) else x for x in rows)
                if p.get('point'):p['subtitle']=p.pop('point')
            if i==1 and cover:verify_imprint(p.get('authors',''),book)
            if 'core' not in p and p.get('more'):p['core']=p.pop('more')
            if 'core' not in p and p.get('matrix'):p['core']=' '.join(r[0] for r in p['matrix']['rows'])
            if not p.get('credit') and p.get('core'):
                p['credit']='原文' if doc.get('lang','zh')!='en' else 'Source'
            need=['title','core','talk']+(['authors'] if i==1 and cover else ['point'])
            missing=[k for k in need if not p.get(k)]
            ensure(not missing,'missing '+', '.join(missing)+' (# title, @ source, = point, - author/detail, > speech)')
            if i>1 or not cover:
                ensure(any(p.get(k) for k in ['detail','matrix','table','fig','pair','intervals']),'add a supporting - detail, original figure or table')
            if p.get('matrix'):
                raw=cell_math(p)
                if raw:calculations.setdefault(str(i),[]).extend(raw)
        except (ValueError,IndexError,TypeError,KeyError) as e:
            problems.append(f'slide {i}'+(f' (line {line})' if line else '')+f': {e}')
    ensure(not problems,'\n'.join(problems))
    allocate(slides,job['limits'],doc.pop('seconds',None))
    return doc,calculations
