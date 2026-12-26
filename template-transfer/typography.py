"""Semantic emphasis that never rewrites words, paragraphs or scientific notation."""
from copy import deepcopy
import re
from pptx.oxml.ns import qn
from pptx.util import Pt
import theme

# Units or explicit equation results only. Years, model names and table numbers are not metrics.
VALUE=re.compile(r'(?<![\w.\-+−])(?:[+−-])?\d+(?:\.\d+)?(?=\s*(?:[%％‰]|个?百分点|倍\b))',re.ASCII)
RESULT=re.compile(r'(?:=|＝)\s*([+−-]?\d+(?:\.\d+)?)\s*(?:[%％‰]|个?百分点|倍)?\s*[。.]?$')
TERM=re.compile(r'^[A-Za-z][A-Za-z0-9-]{1,18}(?=\s*[\u4e00-\u9fff])')
def lead_value(t):
    if len(t)>48 or '\n' in t or '\v' in t:return
    match=RESULT.search(t)
    if match:return match.span(1)
    m=list(VALUE.finditer(t))
    if len(m)==1 and len(m[0].group())<=9:return m[0].span()
def emphasize(obj,d,w,scale,units):
    """Reserve room for a single prominent estimate, otherwise use weight alone."""
    text=obj.get('text','')
    rank=d['style_role']
    if not text or obj.get('scripts') or obj.get('equations') or rank not in ('body','finding'):return
    if rank=='finding' and (focus:=lead_value(text)):
        a,b=focus
        width=sum(u for _,u in units(text))
        number=sum(u for _,u in units(text[a:b]))
        base=d['pt']
        cap=((w*72-5)/1.07-(width-number)*base)/max(.5,number)
        target=min(int(cap),round((49 if len(text)<=15 else 36)*scale),round(base*1.83),62)
        if target>=base+4:
            d['emphasis']=[dict(start=a,end=b,pt=target)]
            return target
    if rank=='body' and len(text)<=110 and not obj.get('strong'):
        hits=list(VALUE.finditer(text))
        if len(hits)>1 and re.search(r'[=＝]',text):
            # In an equation, keep inputs legible and draw attention to the result.
            rhs=max(text.rfind('='),text.rfind('＝'))
            selected=[m for m in hits if m.start()>rhs or re.match(r'\s*个?百分点',text[m.end():])]
            if selected:hits=selected
        if not 1<=len(hits)<=4:
            term=TERM.match(text)
            hits=[term] if term and any(t.isupper() for t in term[0][1:]) and term[0].isalpha() else []
        if hits:d['emphasis']=[dict(start=m.start(),end=m.end()+int(text[m.end():m.end()+1] in ('%','％'))) for m in hits]
def metric_pair(left,right):
    """Detect like-for-like quantities in two parallel statements, never model IDs or date labels."""
    matches=[]
    for t in (left,right):
        if not 2<=len(t)<=22 or re.search(r'[\t\v\n\r]',t):return
        m=re.fullmatch(r'([^\d+−\-=\s][^\d+−\-=]{0,11}?\s*|)([+−-]?\d{1,6}(?:\.\d{1,3})?)'
                       r'(\s*(?:[%％‰]|个?百分点|倍|张|个|次|组|项|台|人|件|例|笔|条|页|帧|步|分钟|小时|毫秒|秒|'
                       r'ms|s|fps|Hz|GHz|GB|MB|kg|km|km/h|kWh|mL|μm|mm|cm|°C|℃))',t)
        if not m or re.fullmatch(r'(?:19|20)\d\d',m[2]):return
        if re.search(r'[A-Za-z./_]\Z',m[1]) or re.search(r'编号|型号|序号|版本|第\s*$',m[1]):return
        matches.append(m)
    a,b=matches
    if (a[1],a[3])!=(b[1],b[3]) or float(a[2].replace('−','-'))==float(b[2].replace('−','-')):return
    return matches

def attribution(text):
    """Only the final independent paragraph of a short, attributed subtitle is eligible."""
    if text.count('\n')!=1 or '\v' in text or '\t' in text:return False
    stem,tail=text.split('\n')
    if not stem.strip() or not 4<=len(tail.strip())<=68:return False
    if re.search(r'[%％=±~]|百分点|增长|相比|下降|提高|达到|减少',tail):return False
    if re.search(r'\bet al\b',tail,re.I) and re.search(r'\b[A-Z][a-z]+\b',tail):return True
    if re.search(r'等[，,]',tail) and re.search(r'\b(?:19|20)\d{2}\b|\b[A-Z]{2,}\b',tail):return True
    return bool(re.search(r'\b(?:19|20)\d{2}\b',tail) and
                re.search(r'\b[A-Z][a-z]+\b.*?[,，]|\b[A-Z]{3,}\b|作者[：:]',tail))

def editorial(items,page,area):
    """New briefs only. Break at an existing space. Roll back the entire variant on a tight canvas."""
    if not page.get('editorial',True) or min(area[2:])<3.0:return
    from copy import deepcopy
    import re
    body=deepcopy(items)
    q=[s for s in body if s.get('rank')!='citation']
    if len(q)!=3 or [s.get('rank') for s in q]!=['finding','body','body']:return
    t=q[0]['text']
    if any('\n' in s['text'] or '\v' in s['text'] for s in q):return
    # Two comparable concepts explicitly named in the input.
    pairs=[re.match(r'^([A-Za-z][\w+-]{1,17}) +(?=[\u4e00-\u9fff])',s['text']) for s in q[1:]]
    if (all(pairs) and pairs[0][1]!=pairs[1][1] and
        all(any(ch.isupper() for ch in m[1]) for m in pairs) and
        all(9<=len(z['text'])-m.end()<=31 for z,m in zip(q[1:],pairs))):
        for j,(s,m) in enumerate(zip(q[1:],pairs)):
            s.update(term=True,text=m[1]+'\n'+s['text'][m.end():],box=[5.2*j,1,4.8,.8])
        return body,'parallel concepts'
    match=lead_value(t)
    if match:
        a,b=match
        if (6<=a<=34 and t[a-1]==' ' and '=' not in t and
            re.fullmatch(r'\s*(?:[%％‰]|个?百分点|倍)\s*[。.！!]?',t[b:])):
            q[0].update(text=t[:a].rstrip()+'\n'+t[a:],estimate=b-a)
            return body,'estimate and unit'
def accent(shape,d):
    """Split a:r only within simple native text. Keep breaks, formatting and run attributes."""
    if not d.get('emphasis') or not shape.has_text_frame:return
    before=shape.text
    if any(node.tag in (qn('a:fld'),qn('a:hlinkClick'),qn('a:hlinkMouseOver')) or
           node.get('baseline','0')!='0' for node in shape._element.iter()):return
    i=0
    for par in shape.text_frame.paragraphs:
        for el in list(par._p):
            if el.tag==qn('a:br'):i+=1
            if el.tag!=qn('a:r'):continue
            raw=el.find(qn('a:t'))
            if raw is None or not raw.text:continue
            t=raw.text
            active=[s for s in d['emphasis'] if i<s['end'] and s['start']<i+len(t)]
            if active:
                edges=sorted({0,len(t)}|{k-i for s in active for k in (s['start'],s['end']) if i<k<i+len(t)})
                for a,b in zip(edges,edges[1:]):
                    new=deepcopy(el)
                    new.find(qn('a:t')).text=t[a:b]
                    el.addprevious(new)
                    for span in active:
                        if span['start']<=a+i<span['end']:
                            style=new.get_or_add_rPr()
                            style.set('b','1')
                            if span.get('pt'):style.set('sz',str(round(span['pt']*100)))
                            if d.get('emphasis_ink'):
                                from pptx.text.text import Font
                                theme.color(Font(style),d['emphasis_ink'])
                par._p.remove(el)
            i+=len(t)
        i+=1
    if before!=shape.text:raise ValueError('inline styling changed content')
