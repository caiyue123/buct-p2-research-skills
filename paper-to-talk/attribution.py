"""Trace named exhibits back to captions. No inferred coordinates or inferred numerical claims."""
from collections import defaultdict
import re
from experiment_plan import EXHIBIT,exhibits
from deck import norm

def index(lines):
    found=defaultdict(list)
    for p,page in enumerate(lines,1):
        for j,text in enumerate(page,1):
            s=re.sub(r'\bT\s+able\b','Table',text,flags=re.I)
            match=EXHIBIT.match(s)
            if not match:continue
            tail=s[match.end():]
            # Do not infer the physical page from "Figure 4 shows ..." or a table of contents.
            if not re.match(r'^\s*[.:：。|–—]\s*\S',tail) or len(tail.strip())<6 or re.search(r'\.{3,}|…{2,}',tail):continue
            label=next(exhibits(s))
            found[label].append((p,j,text))
    return found

def complete(book,credit,refs):
    if not getattr(book,'trace_captions',True):return refs
    if not hasattr(book,'_caption_hits'):book._caption_hits=index(book.lines)
    refs=list(refs)
    for tag in dict.fromkeys(exhibits(credit)):
        hit=book._caption_hits.get(tag,[])
        known={r['page'] for r in refs}
        if not hit or any(p in known for p,j,t in hit):continue
        if len(hit)>1:
            print('Read',len(book.pages)+1,tag,'图表题注可能在',sorted({p for p,j,t in hit}),'，请人工确认原页。')
            continue
        p,j,raw=hit[0]
        quote=raw[:240].strip()
        if norm(quote) and norm(book.doc[p-1]).count(norm(quote))==1:
            refs.append(book.ref(p,quote,caption_candidate=tag))
            print('Read',len(book.pages)+1,tag,f'短出处补入题注候选 {p}.{j}，请看原页确认。',quote[:90])
    return refs

def checks(page):
    """Prompts for a researcher's judgement. No automatic accusations or changes to speech."""
    text=' '.join(str(i.get('text','')) for i in page['items'] if i.get('name')!='citation')+' '+page.get('speech',page['notes'])
    if re.search(r'(我(?:们|的)?(?:提出|建议|首次|首创|开发|设计|完成)|本团队|自主研发|we (?:propose|developed|designed))',text,re.I):
        yield '分清作者原有方案、自己的复算和新增建议。作者已写出的下一步要注明归属。'
    if re.search(r'(?:仅|共|一共|只(?:有)?)?(?:替换|更换|改变|测得|换|改|测)(?:了)?(?:一个|一[次层项组种台]|全部|所有|所有的|全体)',text):
        yield '检查数量词是否改变操作范围。明确处理了哪些对象、多少次、按什么单位计数。'
    if re.search(r'(?:推算|反推|拟合|估计|代理变量|半振幅|derived|inferred|proxy)',text,re.I):
        yield '说清谁被测量、谁被推断，读数是观测量、模型参数还是派生量。'
    if re.search(r'(?:导致|因果|证明|显著|一定|所有场景|首次|首创|causes?|significantly|prov(?:e|es))',text,re.I):
        yield '逐个核查强结论的设计依据、检验或文献范围。缺少支持时用有条件的表述。'

