"""Balance short projected Chinese body text, preserving wording, user breaks, and font size."""
from functools import lru_cache
from pathlib import Path
import math,os,re,shutil,subprocess,unicodedata
from pageflow import measure

# No ink metrics are used as proof that a paragraph fits. Always check the export.
@lru_cache(maxsize=16)
def face(name,bold):
    try:
        from PIL import ImageFont
        if os.name=='nt':
            key={'Microsoft YaHei':('msyh.ttc','msyhbd.ttc'),'SimHei':('simhei.ttf','simhei.ttf'),
                 'Arial':('arial.ttf','arialbd.ttf'),'DengXian':('Deng.ttf','Dengb.ttf')}.get(name)
            if not key:return
            path=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/key[int(bool(bold))]
            return ImageFont.truetype(str(path),128)
        if not (shutil.which('fc-match') and name and re.fullmatch(r"[\w .-]{2,80}",name) and name[0]!='-'):return
        cmd=['fc-match','-f','%{file}\n%{index}',name+(':bold' if bold else '')]
        path,idx=subprocess.run(cmd,capture_output=True,check=True,text=True,timeout=3).stdout.splitlines()
        return ImageFont.truetype(path,128,index=int(idx or 0))
    except (ValueError,ImportError,OSError,TypeError,subprocess.SubprocessError):
        return

@lru_cache(maxsize=4096)
def em(c,name,bold):
    font=face(name,bold)
    if font and hasattr(font,'getlength'):
        try:
            advance=font.getlength(c)/128
            # A Latin-only fallback can report a missing-glyph width for every ideograph.
            if advance<.90 and unicodedata.east_asian_width(c) in 'WF':return 1
            return advance
        except (ValueError,OSError):pass
    return measure(c)

START=set('。，、：；！？”’）】」』》‰%％°℃）,.!?:;)]}±−–—~～×÷/·')
END=set('“‘（【「『《([{±−–—~～×÷/·')
GROUPED=re.compile(r'(?<![0-9])[0-9]{1,3}(?:,[0-9]{3})+(?![0-9])')
RUN=re.compile(r'[A-Za-z0-9_]+(?:[./+\-][A-Za-z0-9_]+)*')
NUM=re.compile(r'(?:[+−\-]?\d+(?:\.\d+)?)(?:\s*(?:±|–|—|~|～|至|到|×|/|:|∶|−|-)\s*[+−\-]?\d+(?:\.\d+)?)*(?:\s*(?:个百分点|[A-Za-zμµπΩ℃°％%‰⊙⊕☉⨁²³⁻¹⁰⁺·/]+|米每秒|厘米|毫米|微米|千米|毫秒|千克|毫升|分钟|小时|个月|人次|[例次对名倍卡秒天张只个年月日时米岁组项种点行档台]))?')
# Protect groups that would be confusing if split, including their spaces.
TERM=re.compile(r'(?:图|表|式|第|每)\s*(?:[A-Za-z]|[0-9.]+[a-z]?|[一二三四五六七八九十两]+)[项行列组次个页张档种]?|[A-Za-zπ]+\s+[A-Za-z]+(?:\s+[a-z]\b)?|[（(][^()（）\n]{1,8}[）)]|百分点|标准差|置信区间|均方根|不确定度|平均值|平均|面对|参与|输入|输出|连续|显著性|显著|纳入|对象|设定|干预|计算|收集|上限|下限|有效|随机|评估|采集|范围内|最大值|最小值|数据|结果|实验|方法|模型|观测|计算值|估计|研究|分析|检验|讨论|图例|附录|区间|测定|单位|大小|推断|训练|测试|假设|样本|变化|变量|比值|测量|信号|描述|读数|系数|范围|统计|差异|偏差|原因|效果|过程|误差|比例|对照|参照|不同|能够|可以|符合|指标|周期|频率|强度|速度|温度|密度|水平|决定|容易|不能|比较|可能|解释|需要|只有|这个|用于|（[^）]{1,10}）')
RANGE=re.compile(r'[+−\-]?\d+(?:\.\d+)?\s*(?:%|％|‰|°[CF]|℃|[µμkm]?m|kg|s)?\s*(?:至|到|–|—|~|～|\bto\b)\s*[+−\-]?\d+(?:\.\d+)?\s*(?:%|％|‰|°[CF]|℃|[µμkm]?m|kg|s)?',re.I)
def stops(text,protected=()):
    avoid=set()
    for term in protected:
        if not isinstance(term,str) or not 2<=len(term)<=24:continue
        start=text.find(term)
        while start>=0:
            avoid.update(range(start+1,start+len(term)))
            start=text.find(term,start+1)
    for p in (RUN,NUM,GROUPED,TERM,RANGE):
        for m in p.finditer(text):avoid.update(range(m.start()+1,m.end()))
    for i in range(1,len(text)):
        if i in avoid or text[i-1].isspace():continue
        a,b=text[:i].rstrip(),text[i:].lstrip()
        if not a or not b or b[0] in START or a[-1] in END or unicodedata.combining(b[0]):continue
        if b[0] in '的了着过吗呢' and a[-1] not in '。！？”':continue
        cost=0 if a[-1] in '。？！；' else .034 if a[-1] in '，：' else .16 if a[-1] in '、）)】》”' else .18 if b.startswith(
            ('只','再','仍','并','更','也','则','但','因此','需要','无法','可以','能够','不','与','和','为','以','在','对','比','从','用','由','将','每','这一','其中','如果','因为','难以','容易','均','都','该','约为','可能','属于','接近')) else .375
        if a[-1] in '把与及但或向约每为到由使从在再和比将以就仅不按而对第该只更也均都则是有':cost+=.22
        yield i,cost

def balance(text,rect,pt,name,bold=False,protected=()):
    if (not isinstance(text,str) or not 9<=len(text)<=210 or '\n' in text or '\v' in text or
        not re.search(r'[\u3400-\u9fff]',text) or not pt):return text
    # No added rows outside the already reserved area.
    rows=min(7,int(rect[3]*72/(pt*1.43)+.01))
    if rows<2:return text
    width=rect[2]*72/pt
    prefix=[0]
    for c in text:prefix.append(prefix[-1]+em(c,name,bold))
    total=prefix[-1]
    from pageflow import narrow_line
    if total<.957*width and not narrow_line(text,rect[2],pt):return text
    if total/width>rows:return text
    first=max(2,math.ceil(total/width))
    cuts=[(0,0),*stops(text,protected),(len(text),0)]
    for n in range(first,min(first+1,rows)+1):
        cap=.982
        state={0:(0,())}
        for step in range(n):
            nxt={}
            for end,cost in cuts:
                if (end==len(text))!=(step==n-1):continue
                for start,(loss,path) in state.items():
                    if start>=end:continue
                    part=text[start:end].strip()
                    length=prefix[end]-prefix[start]
                    if start<len(text) and text[start].isspace():length-=em(text[start],name,bold)
                    if length>width*cap or length<min(3,total/n*.62):continue
                    if len(part)<2:continue
                    target=total/n
                    penalty=loss+cost+.68*((length-target)/target)**2
                    if end==len(text) and length>=target*1.20:penalty+=.06
                    if end not in nxt or penalty<nxt[end][0]:nxt[end]=(penalty,path+(part,))
            state=nxt
        if len(text) in state:
            answer='\n'.join(state[len(text)][1])
            if ''.join(answer.split())==''.join(text.split()):return answer
    return text

def finish_text(book):
    """Apply the same wrapping to plain, hand-placed body text. Keep all authored breaks and footers."""
    if not getattr(book,'balance',False):return
    terms=book.brief.get('terms') or ()
    for page in book.pages:
        if page.get('role')=='cover':continue
        for item in page['items']:
            if item.get('kind')!='text' or item.get('name') in ('Title','citation','page_number','Setup'):continue
            if set(item)-{'name','kind','box','pt','style','text'} or 'box' not in item:continue
            style=item.get('style',{})
            if not (style.get('flush') and style.get('align','left')=='left' and
                    style.get('after',0)==0 and 1<=style.get('leading',1)<=1.15):continue
            if not (isinstance(item.get('pt'),(int,float)) and 12<=item['pt']<=28):continue
            text=item.get('text','')
            if '\n' in text or '\r' in text or '\v' in text or '\t' in text:continue
            value=balance(text,item['box'],item['pt'],style.get('font') or book.font,style.get('bold',False),terms)
            if value!=text and ''.join(value.split())==''.join(text.split()):item['text']=value


def latin_heading(text):
    return sum(c.isascii() and c.isalpha() for c in text)>=max(8,len(text)*.48)

@lru_cache(maxsize=1024)
def wide_bold(text):
    """Conservative advances in em for an ordinary wide sans substitute. No assumed installed fonts."""
    def advance(c):
        if c.isspace():return .35
        if c in 'ijl':return .35
        if c in 'IJ.,:;/':return .40
        if c in 'frt-()':return .49
        if c in 'csz?':return .60
        if c in 'kwxyv':return .92 if c=='w' else .66
        if c in 'mMW':return 1.10 if c=='W' else 1.04
        if c in 'aeo':return .69
        if c in 'ELFT':return .70
        if c in 'DGNHOUQ':return .85
        if c.isascii() and c.isalpha():return .78 if c.isupper() else .72
        if c.isdigit():return .70
        return max(.74,measure(c))
    return sum(advance(c) for c in text)

def title_rows(text,w,pt):
    """Respect authored breaks and intact words; count the full width of each resulting line."""
    room=w*71/pt
    rows=0
    for group in text.split('\n'):
        line=''
        for token in group.split():
            attempt=line+' '+token if line else token
            if line and wide_bold(attempt)>room:
                rows+=max(1,math.ceil(wide_bold(line)/room))
                line=token
            else:line=attempt
        rows+=max(1,math.ceil(wide_bold(line)/room))
    return rows

def heading(text,w,pt):
    """Balance an otherwise long two-line title. Leave deliberate breaks and short questions alone."""
    limit=w*70/pt/1.07
    if '\n' in text or '\v' in text or len(text)>220 or measure(text)<1.44*limit:return text
    choices=[]
    for m in re.finditer(r'(?<=\S) (?=\S)',text):
        a,b=text[:m.start()],text[m.end():]
        longest=max(measure(a),measure(b))
        if longest>limit or max(wide_bold(a),wide_bold(b))*pt>w*71:continue
        # Prefer a natural pause or a complete clause; avoid separating a determiner from its noun.
        weak=a.rsplit(' ',1)[-1].lower() in ('a','an','the','of','for','and','when','to','with','as','in','at','by','on','or')
        cost=longest/limit+(.13 if weak else -.05 if a.endswith((':','?','—')) else 0)
        choices.append((cost,a+'\n'+b))
    return min(choices)[1] if choices else text

def english(text,w,pt,name):
    """Break long Latin-script cover subtitles at whole words. Respect authored breaks."""
    if not text or len(text)>400 or '\n' in text or re.search(r'[\u3400-\u9fff]',text):return text
    width=w*72/pt
    def size(t):
        return sum(em(c,name,True) for c in t)
    if size(text)<.93*width:return text
    words=text.split()
    if len(words)<3 or len(words)>85:return text
    # Leave space for a trailing space or a substituted font in another Office program.
    cut=[0]
    for word in words:cut.append(cut[-1]+size(' '+word))
    limit=.924*width
    best={0:(0,())}
    for j in range(1,len(words)+1):
        for i in range(j-1,-1,-1):
            length=cut[j]-cut[i]-size(' ')
            if length>limit:break
            if i not in best:continue
            score,path=best[i]
            penalty=(1-length/limit)**2
            if i and words[i-1].lower() in ('the','of','a','in','for','on','and','to','with'):penalty+=.065
            if i and words[i-1].endswith((':','?','!')):penalty-=.08
            if j not in best or best[j][0]>score+penalty:
                best[j]=(score+penalty,path+(' '.join(words[i:j]),))
    if len(words) not in best:return text
    return '\n'.join(best[len(words)][1])
