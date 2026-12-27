"""Small, language-specific prompts for a paper reread. They never certify the science."""
import re,unicodedata
from collections import defaultdict

# A verb-object echo is useful only if exactly one noun recurs in *both* the
# cited text and spoken explanation. Do not rewrite or block a paraphrase.
FAMILY={
 'choose':r'choos(?:e|es|ing)|chos(?:e|en)|select(?:ed|ing|s)?|pick(?:ed|ing|s)?',
 'measure':r'measur(?:e|es|ed|ing)|record(?:ed|ing|s)?',
 'assign':r'assign(?:ed|ing|s)?|allocat(?:e|es|ed|ing)',
 'include':r'includ(?:e|ed|es|ing)|retain(?:ed|ing|s)?',
 'exclude':r'exclud(?:e|es|ed|ing)|discard(?:s|ed|ing)?',
 'estimate':r'estimat(?:e|es|ed|ing)|predict(?:ed|ing|s)?',
 'collect':r'collect(?:ed|ing|s)?|gather(?:ed|ing|s)?',
 'test':r'evaluat(?:e|es|ed|ing)|assess(?:ed|ing|es)?',
}
VERB=re.compile(r'\b(?:'+'|'.join(f'(?P<{name}>{rule})' for name,rule in FAMILY.items())+r')\b',re.I)
MOD=set('the a an its any each every same corresponding all eligible our one two three four five six seven eight nine ten other different candidate initial final measured selected original target new their individual available more than'.split())
IGNORE=set('is was were are with by for and about under at as it in on from out how after before into to using among us which that over whether greater lower higher only between them where why if this these those values value methods method model data results result several additional best most randomly based means when'.split())

def objects(text):
    text=unicodedata.normalize('NFKC',text)
    text=re.sub(r'(?<=[a-z])-\s+(?=[a-z])','',text)
    facts=defaultdict(dict)
    for m in VERB.finditer(text):
        family=m.lastgroup;end=m.end()
        for _ in range(6):
            nxt=re.match(r'\s+([a-z][a-z-]{1,28}|\d+)\b',text[end:],re.I)
            if not nxt:break
            end+=nxt.end();word=nxt[1].lower()
            if word in MOD or word.isdecimal():continue
            if word.endswith('ies'):word=word[:-3]+'y'
            elif word.endswith('s') and not word.endswith('ss'):word=word[:-1]
            if word not in IGNORE and len(word)>2:
                facts[family][word]=text[m.start():end].replace('\n',' ')
            break
    return facts

def scope_reminders(page,blocks):
    """Review only. Material on the projection and in backup answers may be absent from the main talk."""
    body='。'.join(str(s).replace('\n','') for s in blocks if not re.search(r'\bPDF pp?\.\s*\d',str(s)))
    speech=page.get('speech') or speech_only(page.get('notes',''))
    source=' '.join(v.get('quote','') for v in page.get('sources',[]))
    for field,t in (('screen',body),('speech',speech)):
        text=re.sub(r'\s+','',t)
        for m in re.finditer(r'(?:每(?:个|种|组|项|题|人|次|家|位|台|例|批)|均|全部|一律)[^。！？]{0,18}?(\d{1,4})(种|项|例|组|次|人|个|轮|份|小时|分钟|秒|天|批)',text):
            start=max(0,text.rfind('。',0,m.start())+1)
            first=text[start:m.end()]
            if re.search(r'通常|其余|一般|大多|除.+外|另外|除了|多数|只对|部分|常规|其他|分别',first): continue
            tail=text[m.end():m.end()+75]
            second=re.search(r'(?:仅有|只有|仅|例外|改为|除外|所有|全(?:部)?|只(?:取|测|剩)|则|其余|遍历|穷举).{0,18}?(\d{1,4})'+m[2],tail)
            if second and m[1]!=second[1] and not re.search(r'其余|其他|另外|分组|分别',tail[:second.end()]):
                yield dict(field=field,reason=f'“{m[0]}”与后面的“{second[1]}{m[2]}”适用于同一批对象吗？有例外时先限定前句，再说例外组。')
                break
    pooled=re.search(r'合并|合计|汇总|总体模型|联合(?:分析|模型)|pooled|combined (?:data|sample|model|across)',body+' '+source,re.I)
    universal=re.search(r'(?:[二三四五六七八九\d两]+(?:类|种|组)|各组|所有)[^。！？]{0,21}?(?:都|均)(?:未|没有|有|能|表现|显示|不|显著|增加|减少)',body)
    if pooled and universal and not re.search(r'时间窗|两种(?:解释|机制|假说|假设)|合并|合计|汇总|模型|两次检验',universal[0]):
        yield dict(field='scope',reason='“'+universal[0]+'…”是否有分组检验？同页还有“'+pooled[0]+'”，合并分析不能直接推出每组的结果。')
    # Require the reader to consider the premise rather than just filling in the final number.
    for m in re.finditer(r'(?:假设|按给定|设定|基于|情景估算|外推|取值为|若按|assuming|scenario)[^。！？]{0,15}(?:。)?[^。！？]{0,72}',body,re.I):
        line=m[0]
        if not re.search(r'\d',line) or not re.search(r'估算|估计|推算|换算|预期|预测|情景|外推|assum|estimat|scenario',body+' '+speech,re.I):continue
        if not re.search(r'假设|按作者|给定|若按|如果|前提|采用的参数|取值|设为|设定|在[^。]{2,32}(?:假定|条件)下(?:推算|估算)|assuming|assumptions?|if we|given the',speech,re.I):
            yield dict(field='speech',reason='这项估计依赖哪些条件？“'+line[:54]+'”已经投影。主讲中也需要点明关键假设，备答留给计算细节。')
            break
    if re.search(r'汇报者(?:的)?(?:推断|解释|判断|观点)|个人解释|我们推测',body) and re.search(
            r'(?:authors?|we)\s+(?:propose|speculate|suggest|hypothesize)|could also|alternatively|另一种解释|作者推测',source,re.I):
        if not re.search(r'作者|原文|文中|the authors?',speech,re.I):
            yield dict(field='speech',reason='原文也讨论了可能的原因。标为汇报者判断的内容中，哪些解释已由论文作者提出？')

def reminders(page,blocks):
    title=page['claim']
    if page.get('role')=='cover':return
    yield from scope_reminders(page,blocks)
    # Flag an underspecified outcome even where notes supply the missing noun.
    compact=re.sub(r'\s+','',title)
    head=re.search(r'(?:组|样品|处理|模型|策略|算法|方案|系统|装置|人群|团队|方法|组别|受试者|数据集|条件下|情况下)(?:在[^，。]{1,8}下)?(?:相对|平均|总体|比[^，。]{1,8}组|显著|约|仍|可|较|则|再|已|仅|更|多|少){0,4}(?:高出|低于|高于|低了|高了|提升|提高|上升|下降|减少|增加|低|高|相差|差了|改善|降低|达到)(?:约|了|至|到|近|超过)?[+\-−]?\d',compact)
    if (head and not re.search(r'率|分数|温度|精度|时间|成本|效率|值|风险|含量|成绩|指数|得分|能耗|密度|速度|误差|均值|浓度|耗时|价格|幅度|延迟|性能|系数',compact)):
        yield dict(reason='标题含差值，脱离图表能看出比较的哪项指标吗？把具体结局或测量对象写进去。',field='title')
    elif re.search(r'\b(?:group|model|participants?|method|team|device|subjects?)\b(?: [A-Za-z0-9-]+)? (?:improved|scored|lost|gained|decreased|increased|did better|did worse)(?: by)? [+\-−]?\d',title,re.I):
        yield dict(reason='Check that the title names the measured outcome as well as the group and magnitude.',field='title')
    shown=objects('\n'.join(blocks))
    if not shown:return
    oral=objects(page.get('speech',page.get('notes','')))
    if not oral:return
    refs=defaultdict(dict)
    for src in page.get('sources',[]):
        for family,things in objects(src.get('quote','')).items():
            for word,phrase in things.items():refs[family].setdefault(word,(src['page'],phrase))
    for family,projected in shown.items():
        common=oral.get(family,{}).keys() & refs.get(family,{}).keys()
        if len(common)!=1 or common.intersection(projected):continue
        item=next(iter(common))
        page_no,ref=refs[family][item]
        yield dict(reason='核对动作对象，允许同义改写。屏幕 “'+next(iter(projected.values()))+'” / 口播 “'+oral[family][item]+
                   '” / 原文第 '+str(page_no)+' 页 “'+ref+'”。确认被指定的条件与实际被选、被测的对象。',field='verb-object',paper_page=page_no)


# A speaker's reading pass. These observations are prompts to re-read adjoining
# sentences, never a score or a licence to add unsupported links between facts.
_CJK=re.compile(r'[\u3400-\u9fff]+')
_STOP='这个 这些 其中 然后 最后 我们 对于 为什么 可以 所以 如何 首先 如果 以及 有了 分别 需要 结果 研究 作者 本文 数据 说明 方法 发现 使用 实验 问题 提高 达到 是否 可能'.split()
_COMMON=set('this that what when with your have these from were than which their should using then about group control data analysis paper results effect method model study experiment show'.split())
_LEADING=re.compile(r'^(?:从|距|离|在|以|用|经过|耗时|历时|沿|约|仅|总长|长|宽|高)?(?:约|大约|将近|接近|不到|超过)?[0-9]+(?:[.．]\d+)?(?:厘米|毫米|公里|英里|千米|秒钟|分钟|小时|米|秒|毫秒|微米|毫升|千克|年|天|公里|[kcmμu]?m|ms|kg|ml|s)\S{0,9}?[，,:：]',re.I)
_EMPTY=re.compile(r'^(?:(?:现在|接下来|下面|然后|首先)[，,]?)?(?:让我们|我们来|我来|我们将|让大家)(?:一起|仔细|深入)?(?:看一看|看看|看一下|了解一下|了解|探讨|介绍一下)(?:这张图|这张表|下一页|实验结果|研究背景|这个问题|具体情况|这个方法)?[。！!，,：:]?$')
_POINT=re.compile(r'^(?:(?:我们|大家)?(?:再|请|先|只|接着)?看(?:一看|一下)?(?:这张[图表]|[左右]图|第[一二三四五六七八九十\d]+[行列](?:数字|数据)?|[图表][一二三四五六七八九十\d]+)|(?:这里|图中|表中)(?:是|展示了?|给出(?:了)?)(?:各组|各步|实验)?(?:结果|数据|成功率|得分))[。！!，,：:]?$')
_EMPTY_EN=re.compile(r"^(?:now[, ]+)?(?:let us|let[’']s|we(?:[’']ll| will)) (?:take a look at|look at|turn to|move on to) (?:the |this |our )?(?:next slide|results|table|figure|chart|methods?)[.!]?$",re.I)
_SEP=re.compile(r'(?<=[。！？!?])\s*|(?<!\b[A-Z]\.)(?<=\.)\s+(?=[A-Z0-9])')
def _tidy(x):
    value=re.sub(r'(?<=[\u3400-\u9fff，。？！、：；）])\s*[\r\n\v]\s*(?=[\u3400-\u9fff])','',str(x or ''))
    return re.sub(r'\s+',' ',value).strip()
def _clause(x):
    return [a.strip() for a in _SEP.split(_tidy(x)) if a.strip()] or ['']
def _terms(x):
    words=set()
    for run in _CJK.findall(x):
        for j in range(len(run)-1):
            pair=run[j:j+2]
            if pair not in _STOP:words.add(pair)
    words.update(w for w in re.findall(r'[a-z]{3,}',x.casefold()) if w not in _COMMON)
    return words
def _visible(p):
    out=[]
    for o in p.get('items',[]):
        if o.get('name') in ('citation','page_number','Attribution','Title'):continue
        k=o.get('kind')
        if k=='text' and o.get('text'):
            x=_tidy(o['text'])
            out.append((x,bool(o.get('style',{}).get('bold')),o.get('name','text')))
        if k=='table' and o.get('rows'):
            rows=o['rows']
            for row in rows:
                out.append((' / '.join(_tidy(str(t)) if t is not None else '' for t in row),False,'table'))
        if k=='chart':
            out.append((' / '.join(map(str,o.get('categories',[]))),False,'chart'))
    return out

# The author can associate an objective with several pages and one page with several objectives.
# These are internal pointers for checking the outline, never a score or an inferred finding.
_PARTS=('目的','方法','结果','结论')
_SECTION=re.compile(r'^(?:[一二三四五六七八九十\d]+[.．、 ]*)?(?:基本信息|文献信息|研究(?:背景|目的|思路|内容|方法|结果|进展|意义)|背景与意义|实验(?:设计|方法|结果)|数值模型|结果与讨论|结论与讨论|总结与展望|结论|讨论|展望|对.{0,8}的启发|Introduction|Methods?|Results?|Discussion|Conclusions?)(?:[（(]?[一二三四五六七八九十\d]+[)）]?)?$',re.I)
_NARRATOR=re.compile(r'^(?:作者|研究者|研究人员|研究团队|课题组|我们|本研究|本文)(?:在|通过|使用|利用|采用|用|对|将|把|分别|首次|提出了|发现了|设计了|开展了|验证了|比较了|分析了|分[一二三四五六\d])')

def study_index(pages,ask):
    index={}
    for i,p in enumerate(pages,1):
        study=p.get('study')
        if study is None:continue
        if not isinstance(study,dict) or not study:
            ask(i,'study_format','study','按“目的、方法、结果、结论”中的相应部分列出研究内容，可省略此字段。')
            continue
        for part,items in study.items():
            if isinstance(items,str):items=[items]
            if part not in _PARTS or not isinstance(items,(tuple,list)) or not items or not all(isinstance(x,str) and _tidy(x) for x in items):
                ask(i,'study_format',str(part),'键用目的、方法、结果或结论，值用研究内容的名称或名称列表。')
                continue
            for item in items:
                name=_tidy(item)
                slot=index.setdefault(name,{k:[] for k in _PARTS})[part]
                if not slot or slot[-1]!=i:slot.append(i)
    for name,row in index.items():
        missing=[part for part in _PARTS if not row[part]]
        if missing:
            i=min(j for ids in row.values() for j in ids)
            ask(i,'study_gap',name,'对应表未标出'+'、'.join(missing)+'。先核对实际内容及标记，合并页可同时登记多项。原文未涉及的内容无需增补。')
    return index

def _reference_labels(p):
    labels=[]
    for o in p.get('items',[]):
        if o.get('kind') in ('paper_figure','image'):
            tag=_tidy(o.get('figure_id'))
            origin=o.get('origin')
            num=o.get('page') or (origin.get('page') if isinstance(origin,dict) else None)
            if tag and num:labels.append(f'{tag} · PDF p.{num}')
            elif tag:labels.append(tag)
    if p.get('locator'):labels.append(_tidy(p['locator']))
    return list(dict.fromkeys(labels))

# A chapter title or a label is not a scientific assertion. A point is a
# *literal* picked by the author, never inferred from table direction.
def speech_only(notes):
    return re.split(r'(?mi)^\s*(?:(?:备答|discussion|答疑|Q\s*&\s*A)(?=\s*$|[：:])|(?:出处|source)(?=[：:\s]))',str(notes),maxsplit=1)[0].strip()

def _passage(value,text):
    """Match whole thoughts. Excluding a preceding negation or condition changes a claim."""
    from deck import norm
    phrase=norm(value)
    source=norm(text)
    if not phrase:return False
    if phrase==source:return True
    stop='。！？!?；;'
    for hit in re.finditer(re.escape(phrase),source):
        i,j=hit.span()
        before=(not i or source[i-1] in stop or
                (source[i-1]=='.' and not (i>1 and source[i-2].isdigit() and phrase[0].isdigit())))
        after=(j==len(source) or source[j] in stop or phrase[-1] in stop or
               (source[j]=='.' and not (j+1<len(source) and source[j+1].isdigit())) or
               (phrase[-1]=='.' and not source[j].isdigit()))
        if before and after:return True
    return False

def point_record(p,slide=None):
    """Locate a sentence in native text or the main talk, excluding citations and Q&A."""
    from deck import norm
    value=p.get('point')
    if value is None:return None
    if not isinstance(value,str) or not norm(value):
        return dict(error='point must quote a sentence from a slide or its main talk')
    native=slide is not None
    shapes=slide['shapes'] if native else p.get('items',[])
    words=speech_only(slide.get('notes','')) if native else p.get('speech') or speech_only(p.get('notes',''))
    hit=[]
    for i,obj in enumerate(shapes):
        if not native and obj.get('kind')!='text':continue
        if obj.get('name') in ('citation','page_number','Attribution'):continue
        if _passage(value,obj.get('text','')):
            hit.append(obj.get('id') if native else obj.get('name',str(i)))
    said=_passage(value,words)
    if not (hit or said):
        return dict(error='point needs the complete sentence, including its condition, in native text or main talk',text=value)
    if _SECTION.fullmatch(re.sub(r'\s+','',value)):
        return dict(error='point contains only the chapter name',text=value)
    refs=p.get('sources',[])
    indices=p.get('core_indices') or list(range(len(refs)))
    if not all(type(j)==int and 0<=j<len(refs) for j in indices):
        return dict(error='point source outside page references',text=value)
    return dict(text=value.strip(),on_screen=hit,in_talk=said,source_indices=[j+1 for j in indices],
                basis='selected' if p.get('core_indices') else 'page')

# Phrases are prompts for editing a sequence, not a list of forbidden words.
_NAV=re.compile(r'^(?:请|大家|我们)?(?:再|先|接着|首先|现在|下面|接下来)?(?:来|看|看一下|看一看)?(?:[左右上下](?:边|侧|方|图|表|排|列|面)|(?:这)?(?:两|几|一)[幅张组]图|图中|表中|第[一二三四五六\d]+[栏列行]|[图表]\s*[\d一二三四五六])')
_FRAME=re.compile(r'^(?:由[此图表]|从[上这该]?[图表](?:片|格)?中?)(?:我们)?(?:可|可以|能够)(?:清楚地?|明显地?)?(?:看到|发现|看出)[，,:：]?')
_ENDING=re.compile(r'(?:为.{2,18}(?:提供了?|奠定了?)(?:重要|有力|坚实|科学|理论|新的?|有益){1,3}(?:依据|参考|基础|支撑|保障|思路)|具有(?:重要|深远|重大)(?:的)?(?:现实|指导|理论|实践)?意义|未来可期)[。！!]*$')
def _plain(s):
    return re.sub(r'[\s，。？！、：,.:;!?"“”]+','',s).casefold()

def evidence_in_talk(page,spoken):
    """Examples of *shared identifiers*, not proof the right group has been interpreted."""
    from deck import norm
    seen=set()
    for obj in page.get('items',[]):
        k=obj.get('kind')
        if k=='table':
            for row in obj.get('rows',[]):seen.update(str(x) for x in row if x is not None)
        if k=='chart':seen.update(map(str,obj.get('categories',[])))
        if k=='text' and obj.get('name') not in ('citation','Title','page_number','Attribution'):
            seen.add(obj.get('text',''))
        if k in ('image','paper_figure'):
            seen.update(str(x) for x in (obj.get('retain') or []))
    body=' '.join(seen)
    joined=norm(spoken)
    if any(norm(t) and norm(t) in joined and (len(norm(t))>1 or re.fullmatch('[甲乙丙丁]',norm(t))) for t in seen):
        return True
    if len(_terms(body).intersection(_terms(spoken)))>=2:return True
    # Do not let the digit 1 match the 1 in 100.
    def readings(x):
        return set(re.findall(r'(?<![\d.])[+−-]?\d+(?:\.\d+)?(?![\d.])',x))
    return bool(readings(body)&readings(spoken))

def style_review(pages,frames,ask):
    starts=[]
    for i,(p,f) in enumerate(zip(pages,frames),1):
        if p.get('role')=='cover':continue
        point=point_record(p)
        if point:
            if point.get('error'):
                ask(i,'point_missing',str(p.get('point')),point['error']+'。从正文或主讲中选原句，不取备答和出处。')
            else:
                f['point']=point
        elif _SECTION.fullmatch(re.sub(r'\s+','',f['title'])) and p.get('role') in ('result','close'):
            ask(i,'section_only',f['title'],'交付映射中只有章名。可用 point 指向本页实际写出或讲到的发现，不必把它塞进标题。')
        first=f['opening']
        spoken=p.get('speech') or speech_only(p.get('notes',''))
        if _NAV.match(first):starts.append((i,first))
        if _FRAME.match(first):
            ask(i,'preface',first,'试从样本、条件或发现说起。如有必要，把图例或坐标的解释留在相应读数旁。')
        for t in dict.fromkeys(f['visible']+_clause(spoken)):
            if _ENDING.search(t):
                ask(i,'general_ending',t,'明确哪项结果会影响哪个判断。原文没有交代用途时，可以止于发现与适用范围。')
        # Exact reuse may be necessary for an operational definition. Review
        # whole clauses, not shared names, units or a short numerical phrase.
        opening=_plain(first)
        if len(opening)>=12 and any(opening in _plain(t) for t in f['visible']) and opening!=_plain((p.get('setup_note') or {}).get('text','')):
            ask(i,'read_aloud',first,'首句已在屏幕上。口头可解释为何选这个对照、怎样判读差异或什么尚不能推出。定义有必要时可照读。')
        if i>1 and len(opening)>=10 and opening==_plain(frames[i-2]['closing']):
            ask(i,'echo',first,'与上一页的末句相同。保留一句即可，下一句解释新证据。')
    # One position cue is often essential, especially on dual-axis figures.
    for j,(i,t) in enumerate(starts):
        nearby=[k for k,_ in starts[:j] if 0<i-k<=2]
        if nearby:
            ask(i,'figure_openings',t,'第'+str(nearby[-1])+'页也从图表位置讲起。必要的指图说明留着，其余先讲比较对象和发现，听众能否直接听懂？')

def _explained_roles(visible):
    """A named academic subsection followed by a sentence is not an abbreviated action."""
    for (label,bold,kind),(body,heavy,after) in zip(visible,visible[1:]):
        if not (bold and kind=='text' and not heavy and after=='text'):continue
        if not re.search(r'(?:范围|前提|假设|依据|启示|启发|结论|局限|限制|背景|动机|意义|目的|思路|问题|目标|现状|贡献|不足|对策|展望|文献|讨论|原理|条件|设计|建议|证据)$',label):continue
        if len(body)>=12 and re.search(r'[。！？]',body):yield label

def continuity(pages):
    """Collect exactly what a reader can infer without Q&A, plus the two sides of every page turn."""
    pages=list(pages)
    frames=[];turns=[];review=[];consecutive=0
    def ask(i,kind,s,detail):
        review.append(dict(slide=i,kind=kind,wording=s,check=detail))
    study=study_index(pages,ask)
    for i,p in enumerate(pages,1):
        title=_tidy(p.get('claim'))
        visible=_visible(p)
        screen=[v for v,b,k in visible]
        spoken=_tidy(p.get('speech') or re.split(r'\n\s*(?:备答|Discussion|出处 |Source )',str(p.get('notes','')))[0])
        clauses=_clause(spoken)
        frame=dict(slide=i,title=title,visible=screen,opening=clauses[0],closing=clauses[-1],
                   reference=_reference_labels(p))
        if p.get('topic'):frame['topic']=_tidy(p['topic'])
        compact=re.sub(r'\s+','',title)
        if i==1 and p.get('role')=='cover' and re.search(r'[?？]$',title):
            ask(i,'cover_question',title,'核对论文原题和场合。原题或用户要求可保留问句。常规文献汇报先给题名与出处，疑问留到背景交代之后。')
        if i>1:
            prior=frames[-1]
            reason=_tidy(p.get('why')) if isinstance(p.get('why'),str) else ''
            left=prior['title']+' '+' '.join(prior['visible'])
            right=title+' '+' '.join(screen)
            a=_terms(left);b=_terms(right)
            turns.append(dict(before=i-1,after=i,previous_end=prior['closing'],next_start=clauses[0],reason=reason))
            if (len(a)>=4 and len(b)>=4 and not a.intersection(b)
                    and not _SECTION.fullmatch(compact) and not _SECTION.fullmatch(prior['title'])
                    and not _terms(prior['closing']).intersection(_terms(clauses[0]))):
                ask(i,'new_topic',prior['title']+' → '+title,'相邻两页屏幕没有明显的共同用词。若换了对象、指标或任务，读者从哪里知道为什么换？同义表述可以保留。')
            if _NARRATOR.match(compact) and (re.search(r'[，。；]|了|从而|进而',compact) or title.rstrip('。')==clauses[0].rstrip('。')):
                ask(i,'spoken_title',title,'这句更像讲稿吗？原题和指定标题可保留。方法页通常用章名或具体方法名，把操作、分组和条件写进正文。')
            if title==prior['title'] and screen and prior['visible']==screen and not any(o.get('kind') in ('image','paper_figure','chart') for pg in (p,pages[i-2]) for o in pg.get('items',[])):
                ask(i,'repeated_content',title,'两页的标题和正文都相同。若有新证据，指出它对应的对象或条件。章名可以重复。')
            if _LEADING.match(compact):
                ask(i,'detail_first',title,'这个数值决定结论吗？如果只是场景条件，先说本页解决什么问题，把参数放到相关图片旁或备答里。')
            first=re.sub(r'\s+','',clauses[0])
            if _EMPTY.match(first) or _POINT.match(first) or _EMPTY_EN.match(clauses[0]):
                ask(i,'empty_open',clauses[0],'删掉这句试读，直接解释对象、条件或发现。')
            if re.match(r'^(?:这说明|这表明|由此可见|因此|所以|可见|显然)',compact) and not a.intersection(_terms(title)):
                ask(i,'unstated_subject',title,'标题依赖前页的指代。用章名或研究对象定位，把推论放在相应证据旁。')
            bold=[t for t,bold,kind in visible if kind=='text' and bold and re.fullmatch(r'[\u3400-\u9fff]{3,6}',t)]
            context=title+' '+' '.join(v for v,is_bold,k in visible if not is_bold)
            roles=set(_explained_roles(visible))
            labels=[t for t in bold if t not in roles and t not in context and not _terms(t).intersection(_terms(context)) and not t.startswith(('如何','什么','怎样','何时','为何','哪些','是否')) and not re.search(r'(组|法|性能|作用|特性|密度|强度|能力|稳定性|原理|模型|机制|响应|分析|系数|率|量|度|性|因素|假设|方案|条件|原因|解释|建议|局限|结果|数据|复算|比较|对照|来源|步骤|变量|对象|设计|方法|目的|实验|过程|指标|样本|成本|时间|风险|标准|次数|数量|人数|样本量|频次|剂量|阶段|之前|之后|期间|时|前|后)$',t)]
            if len(labels)>=2:
                ask(i,'compressed_labels',' / '.join(labels),'只读投影，能把每个短语对应到具体对象和动作吗？过程图可分步说明，图名、学科术语和分组名称可以保留。')
            if reason and (reason in (title,prior['title']) or re.fullmatch(r'(?:承上启下|引出下文|介绍方法|继续|展示结果|补充说明|过渡|承接上页|下一步)[。.]?',reason)):
                ask(i,'empty_reason',reason,'标明本页对应的研究目的、图表或比较需要的条件。')
        consecutive=consecutive+1 if re.search(r'[？?][”’"]?$',spoken) else 0
        if consecutive==3:
            ask(i,'question_chain',' / '.join([f['closing'] for f in frames[-2:]]+[clauses[-1]]),'连续三页靠提问收尾。保留真正的追问，其余用结果、不确定性或具体需要解释的现象衔接。')
        frames.append(frame)
    if len(frames)>=3:
        top=frames[0];end=frames[-1]
        subject=_terms(top['title']+' '+' '.join(top['visible']))
        conclusion=_terms(end['title']+' '+' '.join(end['visible']))
        if len(subject)>=4 and len(conclusion)>=4 and not subject.intersection(conclusion):
            ask(len(frames),'return',top['title']+' → '+end['title'],'回看结论所在页，逐项对照前面的研究目的。题录、致谢和备答页无需重复结论。')
    style_review(pages,frames,ask)
    return dict(pages=frames,transitions=turns,review=review,study=study)

def write_continuity(plan,folder):
    from deck import save
    data=continuity(plan['pages'])
    save(folder/'story.json',data)
    out=['# 论文与汇报的对应关系','','先核对研究目的、方法、结果和结论，再看同一章节内各页讲了什么。章名可以重复。','']
    if data['study']:
        out+=['下表为制作者标注的汇报页码。空格表示尚未登记。请逐项回看原文和图表。','',
              '| 研究内容 | 目的 | 方法 | 结果 | 结论 |','| --- | --- | --- | --- | --- |']
        for name,row in data['study'].items():
            cells=[name.replace('|',r'\|')]+['、'.join(map(str,row[part])) for part in _PARTS]
            out.append('| '+' | '.join(cells)+' |')
        out.append('')
    if any('point' in x for x in data['pages']):
        out+=['## 连读每页要点','','按实际顺序读一遍。条件变了，或从观察转到解释时，听众能从哪一句听出来？','']
        for x in data['pages']:
            pt=x.get('point',{})
            if not pt:
                out.append(f"{x['slide']}. {x['title']}"+('　'+x['topic'] if x.get('topic') else ''))
                continue
            at='正文' if pt.get('on_screen') else '讲稿'
            out.append(f"{x['slide']}. {x['title']}（{at}）　{pt.get('text','')}")
        out.append('')
    out+=['## 逐页核对','','引用位置单独列出。原图需对照实际页面查看。','']
    for x in data['pages']:
        out.append(f"{x['slide']}. **{x['title']}**")
        for v in x['visible']:out.append('   - '+v)
        if x['reference']:out.append('   - 原文定位　'+'，'.join(x['reference']))
    if data['transitions']:
        out+=['','## 翻页时实际会说什么','','先读前页末句，紧接着读下页首句。写给自己的理由不能代替投影和讲稿。']
        for t in data['transitions']:
            out+=['',f"### 第 {t['before']} 页接第 {t['after']} 页",'',t['previous_end'],'',t['next_start']]
            if t['reason']:out+=['','编排理由（不上屏）　'+t['reason']]
    out+=['','## 需要重读的位置','','提示只看字面，可能误报或漏报。主语、因果关系、反例和答案要回到全文判断。']
    for c in data['review']:out+=['',f"- 第 {c['slide']} 页　{c['wording']}　{c['check']}"]
    (folder/'story.md').write_text('\n'.join(out)+'\n',encoding='utf8')
