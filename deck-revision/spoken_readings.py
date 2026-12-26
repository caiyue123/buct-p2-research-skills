"""Link a spoken percentage to saved notes and native objects. Magnitude hits do not establish meaning."""
import re
from decimal import Decimal
from evidence import fields,unit_key

DIGITS="零一二三四五六七八九"
def whole(n):
    if n==100:return '一百'
    if n<10:return DIGITS[n]
    return (DIGITS[n//10] if n>=20 else '')+'十'+(DIGITS[n%10] if n%10 else '')
LOOKUP={whole(i):str(i) for i in range(101)}
LOOKUP['两']='2'

def chinese(value):
    s=str(value)
    if not re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,12})?',s) or Decimal(s)>100:
        raise ValueError('write this reading by hand: expect a fixed decimal between 0 and 100')
    a,sep,b=s.partition('.')
    return whole(int(a))+('点'+''.join(DIGITS[int(v)] for v in b) if sep else '')

def expand_notes(text,records,values):
    """Only explicit tokens in user-editable notes. Never infer how a fractional workbook is scaled."""
    def fill(m):
        key,mode=m.groups()
        row=records.get(key,{})
        if key not in values or unit_key(row.get('unit',''))!='%':
            raise ValueError('Chinese percentage token needs a reading in percent units: '+key)
        if re.search(r'百分之\s*$',text[:m.start()]) or re.match(r'\s*(?:[%％]|个?百分点|百分之)',text[m.end():]):
            raise ValueError('do not repeat the unit around a spoken token')
        raw=values[key]
        if mode=='zh_rate' and 'subtract' not in row and row.get('source'):
            # A literal 'X 为 {{Y.zh_rate}}' with a different declared group is often a transposition.
            # Limit this check to an unambiguous entire clause. Long names and aliases remain reviewable.
            clause=re.split(r'[，,。；;：:\n]',text[:m.start()])[-1].strip()
            named={str(v.get('group','')).strip() for v in records.values() if v.get('group')}
            owner=re.fullmatch(r'(.{1,48}?)(?:为|是|占|达到)',clause)
            if (owner and owner[1].strip() in named and row.get('group') and
                owner[1].strip() not in {str(row['group']).strip(),*row.get('aliases',[])}):
                raise ValueError('check the subject of the spoken rate: '+key)
            return '百分之'+chinese(raw)
        if mode=='zh_pp' and 'subtract' in row and Decimal(raw)>0 and all(
           records[k].get('source') and 0<=Decimal(values[k])<=100 for k in row['subtract']):
            return chinese(raw)+'个百分点'
        raise ValueError('zh_rate needs a sourced percent; zh_pp needs a positive difference of two sourced rates')
    return re.sub(r'\{\{([a-zA-Z]\w*)\.(zh_rate|zh_pp)\}\}',fill,text)

# Deliberately narrow. No interpretation of loose approximations such as 数十 or 一成.
HAN=r'[零〇一二两三四五六七八九十百]{1,4}(?:点[零〇一二三四五六七八九]{1,12})?'
ARABIC=r'[0-9]+(?:\.[0-9]+)?'
RATE=re.compile(
    rf'(?<![千百十万亿])百分之\s*(?P<rate>{HAN}|{ARABIC})(?![零〇一二两三四五六七八九十百千万亿点\d%％]|\.\d)'
    rf'|(?<![零〇一二两三四五六七八九十百千万亿点\d.])(?P<gap>{HAN}|{ARABIC})\s*(?:个?百分点|percentage\s+points?\b|p\.?p\b)'
    rf'|(?<![\d.,])(?P<digit>{ARABIC})\s*(?:[%％]|percent\b)',re.I)
def parse(x):
    if x[0].isascii():return x
    left,sep,right=x.replace('〇','零').partition('点')
    if left not in LOOKUP:return None
    return LOOKUP[left]+('.'+''.join(str(DIGITS.index(i)) for i in right) if sep else '')

def matches(text):
    for m in RATE.finditer(text):
        value=parse(m[m.lastgroup])
        if value is None:continue
        prefix=text[:m.start()]
        if re.search(r'负\s*$|[-−]\s*$',prefix):value='-'+value
        yield m,value,'pp' if m.lastgroup=='gap' else '%'

def normalize_pp(text):
    """Expose an explicit Chinese point difference only to the existing comparison check."""
    def replace(m):
        value=parse(m['gap']) if m.lastgroup=='gap' else None
        if value is None or m['gap'][0].isascii():return m[0]
        return value+'个百分点'
    return RATE.sub(replace,text)

def normalize_rates(text):
    def replace(m):
        value=parse(m["rate"]) if m.lastgroup=="rate" else None
        if value is None or re.search(r"负\s*$",text[:m.start()]):return m[0]
        return value+"%"
    return RATE.sub(replace,text)

def links(page,slide):
    """Compare explicit units and preserve the sentence for a reviewer. No guesses from image pixels."""
    utterances=list(matches(slide['notes']))
    if not utterances:return []
    evidence=[]
    half=[]
    def add(label,text):
        for m,value,unit in matches(text):
            pm=re.search(r'(?<![\d.,])([+−-]?\d+(?:\.\d+)?)\s*[%％]?\s*(?:±|\+/-)\s*$',text[:m.start()])
            if pm and unit=='%':
                evidence.append((label,Decimal(pm[1].replace('−','-')),'%'))
                half.append((label,Decimal(value)))
            else:evidence.append((label,Decimal(value),unit))
    add('claim',page['claim'])
    for name,text in fields(slide):
        if name!='notes':add(name,text)
    adjacent=[]
    for s in slide.get('shapes',[]):
        if '%' not in unit_key(s.get('axis_label') or ''):continue
        chart=s.get('chart',{})
        for j,(_,series) in enumerate(chart.get('series',[])):
            vals=[None if x is None else Decimal(str(x)) for x in series]
            if not any(x is not None and x>1 for x in vals):continue
            for i,num in enumerate(vals):
                if num is None or not 0<=num<=100:continue
                evidence.append((f"{s['id']}.series[{j},{i}]",num,"%"))
                if i and vals[i-1] is not None and 0<=vals[i-1]<=100:
                    adjacent.append((f"{s['id']}.series[{j}] {i-1}→{i}",abs(num-vals[i-1])))
    for i,row in enumerate(page.get('differences',[])):
        if unit_key(row.get('unit',''))=='%':
            evidence.append((f'difference[{i}]',abs(Decimal(str(row['value']))),'pp'))
    for i,row in enumerate(page.get('sources',[])):
        add(f'source[{i}]',row['quote'])
    report=[]
    for m,value,unit in utterances:
        start=m.start()
        pm=re.search(r'(?<![\d.,])([+−-]?\d+(?:\.\d+)?)\s*(?:±|\+/-)\s*$',slide['notes'][:start]) if unit=='%' else None
        width=value if pm else None
        if pm:
            start=pm.start()
            value=pm[1].replace('−','-')
        num=Decimal(value)
        def hits(same):
            return list(dict.fromkeys(label for label,v,u in evidence if v==num and (u==unit)==same))
        matched,other=hits(True),hits(False)
        direct=[k for k in matched if not k.startswith('source[')]
        conflict=not direct and any(not k.startswith('source[') for k in other)
        half_hits=[k for k,v in half if v==Decimal(width or value)]
        candidates=[k for k,v in adjacent if v==abs(num)] if unit=='pp' else []
        review='magnitude_only' if matched else 'verify_context'
        if pm or half_hits and not matched:review='check_uncertainty'
        doubled=unit=='%' and re.match(r'\s*(?:个?百分点|[%％]|percentage\s+points?\b)',slide['notes'][m.end():],re.I)
        if conflict or doubled:review='check_units'
        if num<0:
            sign=re.search(r'[负−-]\s*$',slide['notes'][:start])
            if sign:start=sign.start()
        report.append(dict(phrase=slide['notes'][start:m.end()],start=start,number=value,unit=unit,locations=matched[:12],
            other_unit=other[:12],written_pm=width,possible_half_width=half_hits[:12],adjacent_gaps=candidates[:6],review=review,
            context=slide['notes'][max(0,start-14):m.end()+14]))
    return report

def digit_cost(match,original):
    """Approximate spoken length of a decimal in running Chinese. It never changes the text."""
    s=match[0].strip()
    total=int(s[0] in '+-−')
    if s[-1] in '%％':
        total+=3
        s=s[:-1].strip()
    a,dot,b=s.lstrip('+-−').replace(',','').partition('.')
    if len(a)<=2:total+=len(whole(int(a)))
    elif len(a)==4 and original[match.end():].lstrip().startswith('年'):total+=4
    elif len(a)<=4 and not a.startswith('0'):
        total+=2*sum(i!='0' for i in a)-(a[-1]!='0')+len(re.findall('0+(?=[1-9])',a))
    else:total+=len(a)
    return total+(1+len(b) if dot else 0)

def spoken_length(text):
    """Use numeral reading lengths only in Chinese-dominant phrases. Other languages need timed rehearsal."""
    han=len(re.findall(r'[\u3400-\u9fff]',text))
    plain=len(re.findall(r'[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*',text))
    if not han or (han<5 and plain>5*han):return han,plain
    for m in re.finditer(r'[+\-−]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?(?:\s*[%％])?',text):
        han+=digit_cost(m,text)
    han+=len(re.findall('[±×÷]',text))*2
    words=0
    for token in re.findall('[A-Za-z]+',text):
        if token.isupper():words+=max(1,min(5,len(token))*.6)
        else:words+=max(1,len(token)/6)
    return han,words
