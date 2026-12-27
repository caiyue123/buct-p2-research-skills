"""Advisory checks for small repeated labels in original PDF figure crops."""
import math
import re
import subprocess
import time
import unicodedata
from collections import defaultdict,Counter
from deck import ensure
from pathlib import Path
from xml.etree import ElementTree as ET
from slide_guard import bbox_xml,poppler,local_boxes,local_pixels


def preview_regions(pdf, lines, desk, digest, *, pages=None, limit=12):
    """Propose crops only where an independent page layout and text extraction agree on a caption.
    Each key is the physical line address of the caption. Candidates require visual selection.
    This optional shortcut never prevents normal manual extraction."""
    from PIL import Image, ImageFont, ImageDraw
    import tempfile, json
    from attribution import index
    from experiment_plan import EXHIBIT,exhibits
    from originals import figure_label
    raw=index(lines)
    # Some PDF readers concatenate the last word of a diagram and its caption.
    # Only use a single unambiguous caption and confirm it independently below.
    fused={}
    for n,page in enumerate(lines,1):
        for j,row in enumerate(page,1):
            if EXHIBIT.match(row):continue
            candidates=list(re.finditer(r'(?i)fig(?:ure)?\.?\s+[SA]?\d+(?:\.\d+)*\s*[.:：]\s+\S',row))
            if len(candidates)!=1 or candidates[0].start()==0:continue
            offset=candidates[0].start()
            if re.search(r'(?i)(?:extended\s+data|supplementary|appendix|supplemental)\s*$',row[:offset]):continue
            cue=row[offset:]
            if len(cue)<12:continue
            tag=next(exhibits(cue),None)
            if tag and not row[offset-1].isspace() and not any(
                    where==n and (where,idx) not in fused for where,idx,_ in raw.get(tag,[])):
                raw[tag].append((n,j,cue))
                fused[n,j]=row
    def title(s):
        return re.sub(r'^\d+\s+|\s+\d+$','',s.strip()).casefold()
    running=defaultdict(int)
    for page in lines:
        for k in set(title(x) for x in page[:5]+page[-5:] if len(x)>=15):
            running[k]+=1
    by_page=defaultdict(dict)
    for tag,matches in raw.items():
        if '图' not in tag:continue
        for n,j,caption in matches:
            if pages and n not in pages:continue
            # Ambiguous captions on the same page require the full-page view.
            if sum(other==n for other,_,_ in matches)==1:
                by_page[n][tag]=(j,caption)
    if not by_page:return {}
    values={}
    choices=[]
    started=time.monotonic()
    def block_box(item):
        return [float(item.get(k)) for k in ('xMin','yMin','xMax','yMax')]
    def string(item):
        return ' '.join(w.text or '' for w in item.findall('.//{*}word')).strip()
    def page_candidates(document,n):
        W,H=float(document.get('width')),float(document.get('height'))
        blocks=document.findall('.//{*}block')
        if min(W,H)<100 or max(W,H)>1800:return
        for block in blocks:
            row=block.find('.//{*}line')
            if row is None:continue
            text=string(row)
            if tree.get('reader')=='PyMuPDF':
                # Justified captions may store the word Figure and its number as
                # different lines, but still share a block and a baseline.
                x0,y0,x1,y1=block_box(row)
                if re.fullmatch(r'(?i)(?:extended data )?fig(?:ure)?[.]?|图',text):
                    fragments=[]
                    for part in block.findall('.//{*}line'):
                        xx,yy,end,bot=block_box(part)
                        if abs(yy+bot-y0-y1)<.6*(y1-y0):fragments.append((xx,string(part)))
                    text=' '.join(label for xx,label in sorted(fragments))
            m=EXHIBIT.match(text)
            if not m or not re.match(r'^\s*[.:：。|–—]',text[m.end():]):continue
            tag=next(exhibits(text))
            if tag not in by_page[n]:continue
            j,cue=by_page[n][tag]
            a,t,b,_=block_box(block)
            if t<88 or b-a<.18*W:continue
            # Some journals run a single caption in two matching columns BELOW a wide
            # figure. Match top, type size, baseline span and continuation, not only
            # the presence of an object in the right column.
            lo,hi=.034*W,.966*W
            spans=False
            if b-a<=.466*W:
                if a>W*.50:lo=W*.5+.6
                elif b<W*.50:
                    _,r0,_,r1=block_box(row)
                    for other in blocks:
                        x,y,u,v=block_box(other)
                        if not (x>W*.50 and x-b<.075*W and u-x>.25*W and abs(y-t)<2.1 and
                                abs(v-block_box(block)[3])<max(15,H*.02)):continue
                        rr=other.find('.//{*}line')
                        if rr is None:continue
                        _,p0,_,p1=block_box(rr)
                        if abs((r1-r0)-(p1-p0))>1.25:continue
                        text2=string(other)
                        if len(text2)<28 or EXHIBIT.match(text2):continue
                        # Two independent short captions must not be joined by guessing.
                        if not (re.match(r'^[a-z(（,，0-9]',text2) or
                                (abs(v-block_box(block)[3])<1.35 and len(text2)>105 and len(string(block))>105) or
                                not string(block).endswith(('.','。','!','！','?','？'))):continue
                        spans=True
                        break
                    if spans:
                        lo,hi=max(lo,a-4),min(hi,max(u+8,W-a+10))
                    else:hi=W*.5-.6
            # A centered caption may be much narrower than the full-width plot.
            bottom=t-.8
            top=.022*H
            text_ends=[]; previous_table=False
            for other in blocks:
                if other is block:continue
                x,y,u,v=block_box(other)
                if v>=t or min(hi,u)-max(lo,x)<(12 if spans else 30):continue
                s=string(other)
                if n==1 and v<.42*H and re.search(r'\S+@[^\s.]+[.]\w+|https?://',s):
                    top=max(top,v+1)
                    continue
                if spans and v<.075*H and re.fullmatch(r'(?i)article|research article|brief communication|review',s):
                    top=max(top,v+1)
                if v<.092*H and running.get(title(s),0)>=3 and len(title(s))>=12:
                    top=max(top,v+1.5)
                if (v<.13*H and tag.startswith('扩展数据') and
                    re.fullmatch(r'(?i)extended data|扩展数据',s)):
                    top=max(top,v+1.5)
                if re.match(r'(?i)^(?:table|tab\.?|表)\s*[SA]?\d+[.:：]',s):previous_table=True
                if v>top and len(s)>3 and min(hi,u)-max(lo,x)>18:text_ends.append((x,y,u,v,s))
                # Rotated categorical tick labels often form one wide text block.
                # Do not mistake its bottom for the end of the preceding paragraph.
                if spans and v-y<.14*H and u-x>.32*(hi-lo):
                    runs=[block_box(q) for q in other.findall('.//{*}line')]
                    if len(runs)>=5 and sum(d-b>1.5*(c-a) for a,b,c,d in runs)>.65*len(runs):continue
                if tree.get('reader')=='PyMuPDF' and not EXHIBIT.match(s):
                    # Some readers group short, horizontally dispersed figure
                    # labels into a single block. Their combined text is not prose.
                    lines_in_box=other.findall('.//{*}line')
                    widths=[block_box(q)[2]-block_box(q)[0] for q in lines_in_box]
                    # Keep a running title set apart from a short journal name.
                    if (len(widths)>1 and max(widths)<.57*(u-x)
                            and not any(len(string(q))>43 and len(string(q).split())>=6 for q in lines_in_box)):
                        continue
                    if (len(s.split())>=4 and not re.search(r'[a-zA-Z\u4e00-\u9fff]',s)
                            and not previous_table):
                        continue
                if not (len(s)>28 and u-x>(hi-lo)*.35 and (len(s.split())>=5 or len(re.findall('[\u4e00-\u9fff]',s))>=12)
                        or s.startswith(('https://','http://'))):continue
                if t-v<6:continue
                top=max(top,v+.8)
            # A paragraph may finish with a short line. Keep small figure annotations on the image.
            for x,y,u,v,s in sorted(text_ends,key=lambda row:row[1]):
                if top-1<=y<=top+18 and y>H*.075 and v-y>10 and abs(x-a)<15 and s.endswith(('.','。')):
                    top=max(top,v+.8)
            if bottom-top>=57:
                yield (j,cue,tag,[lo,top,hi,bottom],previous_table)
    with tempfile.TemporaryDirectory() as tmp:
        for n in sorted(by_page)[:limit]:
            if time.monotonic()-started>12:break
            args=['-f',str(n),'-l',str(n)]
            try:
                if poppler():
                    tree=bbox_xml(subprocess.run(['pdftotext',*args,'-bbox-layout',str(pdf),'-'],
                        capture_output=True,timeout=6,check=True).stdout,pdf,n)
                else:tree=local_boxes(pdf,n)
                boxes=list(page_candidates(tree.find('.//{*}page'),n))
                if not boxes:continue
                if poppler():
                    stem=Path(tmp)/str(n)
                    subprocess.run(['pdftoppm',*args,'-scale-to','1200','-singlefile','-png',str(pdf),str(stem)],
                                   timeout=8,check=True,capture_output=True)
                    with Image.open(stem.with_suffix('.png')) as im:pic=im.convert('RGB')
                else:pic=local_pixels(pdf,n)
                pg=tree.find('.//{*}page')
                dx=pic.width/float(pg.get('width'))
                dy=pic.height/float(pg.get('height'))
                for j,cue,tag,(l,t,r,b),previous_table in boxes:
                    if (r-l)*(b-t)<6500:continue
                    box=(round(l*dx),round(t*dy),round(r*dx),round(b*dy))
                    cropped=pic.crop(box)
                    mask=cropped.convert('L').point([255]*218+[0]*38)
                    # Ignore a running header rule separated by a blank gap from the plotted data.
                    if t<.09*pic.height/dy:
                        first=mask.getbbox()
                        if first and first[1]<12*dy and mask.height>80*dy:
                            edge=first[1]
                            row=mask.crop((0,edge,mask.width,edge+1))
                            if row.histogram()[255]>.68*mask.width and not mask.crop(
                                    (0,edge+int(4*dy),mask.width,edge+int(10*dy))).getbbox():
                                mask.paste(0,(0,0,mask.width,edge+int(6*dy)))
                    if previous_table and mask.height>134*dy:
                        # A table above a plotted panel can survive text clipping. Seek its
                        # bottom rule after a numeric row, separated from the plot by whitespace.
                        span=mask.width
                        bits=mask.tobytes()
                        rows=[bits[q:q+span].count(255) for q in range(0,len(bits),span)]
                        for q in range(int(32*dy),len(rows)-int(72*dy)):
                            if rows[q]<.44*span:continue
                            stop=q+1
                            while stop<q+int(3*dy)+2 and rows[stop]>.20*span:stop+=1
                            if not any(rows[stop:stop+int(8*dy)]) and max(rows[q-int(14*dy):q-int(2*dy)])>.035*span:
                                mask.paste(0,(0,0,span,stop))
                                break
                    bounds=mask.getbbox()
                    if bounds is None:continue
                    u,v,w,z=bounds
                    if w-u<90*dx or z-v<41*dy:continue
                    x=max(l,l+u/dx-5)
                    y=max(t,t+v/dy-5)
                    ex=min(r,l+w/dx+5)
                    ey=min(b,t+z/dy+5)
                    rect=[round(num,2) for num in (x,y,ex-x,ey-y)]
                    address=f'{n}.{j}'
                    label=figure_label(tag)
                    if address in values:continue
                    values[address]=dict(page=n,figure_id=label,clip_pt=rect,caption=cue)
                    if (n,j) in fused:values[address]['line_quote']=fused[n,j]
                    tile=pic.crop((round(x*dx),round(y*dy),round(ex*dx),round(ey*dy)))
                    tile.thumbnail((424,234))
                    choices.append((f'{address}    {label}    (candidate)',tile))
            except (OSError,ValueError,subprocess.SubprocessError,ET.ParseError,AttributeError) as exc:
                print('Use manual page view',n,type(exc).__name__)
    if not choices:return {}
    width,height=452,280
    canvas=Image.new('RGB',(2*width,math.ceil(len(choices)/2)*height),'#EAF0F4')
    pen=ImageDraw.Draw(canvas)
    try:font=ImageFont.load_default(size=17)
    except TypeError:font=ImageFont.load_default()
    for i,(line,img) in enumerate(choices):
        x,y=i%2*width,i//2*height
        pen.rectangle((x+3,y+3,x+width-3,y+height-3),fill='white')
        pen.text((x+12,y+9),line,font=font,fill='#102D42')
        canvas.paste(img,(x+(width-img.width)//2,y+34+(234-img.height)//2))
    canvas.save(desk/'figures.png')
    (desk/'figures.json').write_text(json.dumps(dict(paper_sha256=digest,items=values),ensure_ascii=False,indent=2)+'\n','utf8')
    print('Inspect',desk/'figures.png','against original(s). Use b.fig(address, check) only for a verified frame.',
          'Keys:',', '.join(values))
    return values


def _words(source, page, timeout):
    if not poppler():
        return [(unicodedata.normalize('NFKC', w.text or ''),*(float(w.get(k)) for k in ('xMin','yMin','xMax','yMax'))) for w in local_boxes(source,page).findall('.//{*}word')]
    data = subprocess.run(['pdftotext', '-f', str(page), '-l', str(page), '-bbox',
                           str(source), '-'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          check=True, timeout=timeout).stdout
    if len(data) > 2_000_000:
        raise ValueError('oversized page')
    return [(unicodedata.normalize('NFKC', node.text or ''),
             *(float(node.attrib[k]) for k in ('xMin', 'yMin', 'xMax', 'yMax')))
            for node in bbox_xml(data).findall('.//{*}word')]


# A text extractor can concatenate adjacent data rows. Look for two complete
# strings in one line which Poppler places at different heights in the original.
# Never use a word box to replace a source quote or invent a missing cell.
_TABLE_VALUE=re.compile(r'[-+−]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.\d+)?[%‰]?')
def _joined(text):
    return ''.join(unicodedata.normalize('NFKC',text).split()).replace('−','-').casefold()

def row_strips(words):
    """Collect full-width word groups. Conservative for spans, multi-column and rotated text."""
    if len(words)>6000:return []
    ordered=[]
    for word,x,y,u,v in words:
        if not word.strip() or x>=u or v<=y or not all(math.isfinite(k)for k in (x,y,u,v)):continue
        ordered.append(((y+v)/2,v-y,x,u,word))
    groups=[]
    for w in sorted(ordered):
        prev=groups[-1][0] if groups else None
        if not prev or w[0]-prev[0]>.32*min(prev[1],w[1]):
            groups.append([])
        groups[-1].append(w)
    out=[]
    for band in groups:
        if not 3<=len(band)<=50:continue
        band.sort(key=lambda w:w[2])
        nums=[w for w in band if _TABLE_VALUE.fullmatch(w[4])]
        if len(nums)<2 or not any('.' in w[4] or '%' in w[4] for w in nums):continue
        if not any(re.search(r'[A-Za-z\u3400-\u9fff]',w[4]) for w in band):continue
        text=' '.join(w[4]for w in band)
        if len(text)>280:continue
        out.append(dict(y=round(sum(w[0] for w in nums)/len(nums),1),text=text,
                        positions=[(w[2]+w[3])/2 for w in nums],
                        values=[_joined(w[4])for w in nums],
                        h=max(w[1] for w in nums),key=_joined(text)))
    return out

def merged_rows(line,strips):
    """Only distinct literal runs, neighboring y levels and at least two aligned columns."""
    s=_joined(line)
    if not strips or len(s)>1100:return []
    parts=[x for x in strips if s.count(x['key'])==1]
    found=[]
    for a,b in zip(parts,parts[1:]):
        size=max(a['h'],b['h'])
        if not .63*size<b['y']-a['y']<3.1*size:continue
        if a['key']+b['key'] not in s:continue
        if sum(x['key']==a['key'] for x in parts)!=1 or sum(x['key']==b['key'] for x in parts)!=1:return []
        if len(a['positions'])!=len(b['positions']):continue
        if sum(abs(x-y)<=size for x,y in zip(a['positions'],b['positions']))<2:continue
        if found and found[-1] is not a:return []
        if not found:found.append(a)
        found.append(b)
    if not 2<=len(found)<=6 or s.count(''.join(x['key']for x in found))!=1:return []
    return [dict(y_pt=x['y'],text=x['text'],values=x['values']) for x in found]

class PaperRows:
    """Short, bounded, per-command PDF lookup. Without a position reader only the text index remains."""
    def __init__(self,desk):
        self.desk=Path(desk)
        self.cache={};self.remaining=2.5;self.path=None
    def split(self,n,line):
        if type(n)is not int or not 0<n<100000 or not isinstance(line,str) or len(line)>1500 or len(re.findall(r'\d+(?:\.\d+|%)',line))<2:return []
        if n not in self.cache:
            if len(self.cache)>=8 or self.remaining<.05:return []
            self.cache[n]=[]
            start=time.monotonic()
            try:
                if self.path is None:
                    from deck import load,sha
                    job=load(self.desk/'job.json')
                    f=(self.desk/job['paths']['paper']).resolve()
                    self.path=f if f.suffix.lower()=='.pdf' and f.is_file() and sha(f)==job['paper_hash'] else False
                if self.path:
                    self.cache[n]=row_strips(_words(self.path,n,min(1.1,self.remaining)))
            except (OSError,ValueError,KeyError,TypeError,IndexError,ArithmeticError,ET.ParseError,subprocess.SubprocessError):
                pass
            finally:self.remaining-=time.monotonic()-start
        return merged_rows(line,self.cache[n])

def _visible(page):
    """Count editable labels only. Speaker notes and credits are not a visual key."""
    text = []
    for obj in page['items']:
        if obj.get('kind') != 'text' or obj.get('name') in ('citation', 'page_number'):
            continue
        value = obj.get('text', '')
        for line in value if isinstance(value, list) else [value]:
            text.append(str(line.get('text', '') if isinstance(line, dict) else line))
    return set(re.findall(r'[a-z0-9]+', unicodedata.normalize('NFKC', ' '.join(text)).casefold()))


def _scale(book, page, item):
    x, y, w, h = item['clip_pt']
    box = item['box']
    if item.get('fit_clear'):
        from slide_guard import fit_region
        zones = list(getattr(book, 'zones', []))
        zones.extend(z for z in page.get('keep_clear', []) if z not in zones)
        box = [v / 914400 for v in fit_region([int(u * 914400) for u in box], zones)]
    if min(w, h, *box[2:]) <= 0 or not all(map(math.isfinite, (x, y, w, h, *box))):
        raise ValueError('invalid placement')
    # slide_guard.figure renders a 216 dpi crop; deck.add preserves its aspect ratio.
    px = math.ceil((x + w) * 3) - math.floor(x * 3)
    py = math.ceil((y + h) * 3) - math.floor(y * 3)
    return min(216 * box[2] / px, 216 * box[3] / py)


def _small(words, rect, scale, visible):
    x, y, w, h = rect
    positions = defaultdict(dict)
    found = False
    for token, a, b, c, d in words:
        if not (x <= a < c <= x + w and y <= b < d <= y + h and token.strip()):
            continue
        found = True
        size = (d - b) * scale
        if (size >= 9 or not re.fullmatch('[a-zA-Z]{2,8}', token)
                or sum(ch.isupper() for ch in token) < 2 or token.casefold() in visible):
            continue
        # Overprinted text at the same location is not a second occurrence.
        positions[token][round(a), round(b)] = size
    if not found:
        return None
    return [(label, max(obs.values())) for label, obs in positions.items() if len(obs) >= 2]


def figure_tips(book):
    """One advisory per slide. No editing, OCR or extra PDF rendering."""
    cache, tips = {}, []
    deadline = time.monotonic() + 2.0
    for n, page in enumerate(book.pages, 1):
        crops = [ob for ob in page['items'] if ob.get('kind') == 'paper_figure']
        if not crops:
            continue
        visible, missing, unreadable = _visible(page), {}, False
        for item in crops:
            try:
                key = ((Path(getattr(book, 'base', '.')) / item['file']).resolve(), int(item['page']))
                scale = _scale(book, page, item)
                if key not in cache:
                    left = deadline - time.monotonic()
                    if len(cache) >= 8 or left < .05 or key[1] < 1:
                        unreadable = True
                        continue
                    cache[key] = None
                    cache[key] = _words(*key, timeout=min(1.2, left))
                if cache[key] is None:
                    unreadable = True
                    continue
                labels = _small(cache[key], item['clip_pt'], scale, visible)
                if labels is None:
                    unreadable = True
                for label, height in labels or ():
                    missing[label] = min(height, missing.get(label, height))
            except (OSError, ValueError, TypeError, KeyError, IndexError, ArithmeticError,
                    ET.ParseError, subprocess.SubprocessError):
                unreadable = True
        messages = []
        if missing:
            names = '、'.join(f'{s}（约 {h:.1f} pt）' for s, h in sorted(missing.items(), key=lambda v:v[1])[:3])
            messages.append(f'图中重复小字 {names}。按词框估高，请核实正文是否已用可编辑文字解释。')
        if unreadable:
            messages.append('部分分图未能估算文字大小，请目视核对图例与标签。')
        if messages:
            tips.append(dict(page=n, test='figure_labels', level='review', detail=''.join(messages)))
    return tips


def integer_pairs(pages):
    """Conservative row browsing. Exact, adjacent, centred standalone positive/zero integers only."""
    out=defaultdict(list)
    limits={}
    for page,words in pages.items():
        ensure(0<len(words)<=9000,'无法可靠读到词框，请对照原表逐行核对。')
        bands=[]
        for token,x,y,u,z in words:
            ensure(0<=x<u and 0<=y<z and all(math.isfinite(q) for q in (x,y,u,z)),'原文词框无法定位。')
            bands.append(((y+z)/2,z-y,x,u,token))
        grouped=[]
        for box in sorted(bands):
            last=grouped[-1][0]if grouped else None
            if not last or box[0]-last[0]>.30*min(last[1],box[1]):grouped.append([])
            grouped[-1].append(box)
        limits[page]=grouped
        for pos,band in enumerate(grouped):
            band.sort(key=lambda b:b[2])
            for index,(a,b) in enumerate(zip(band,band[1:])):
                if not all(re.fullmatch(r'0|[1-9][0-9]{0,7}',o[4])for o in (a,b)):continue
                if b[2]-a[3]<max(4,.55*max(a[1],b[1])):continue
                if (index and a[2]-band[index-1][3]<.48*a[1])or(index+2<len(band) and band[index+2][2]-b[3]<.48*b[1]):continue
                if any(max(w[2],a[2]-1)<min(w[3],b[3]+1)for j,w in enumerate(band)if j not in (index,index+1)):continue
                xy=tuple(round((w[2]+w[3])/2)for w in (a,b))
                entry=dict(page=page,y=round((a[0]+b[0])/2,1),band=pos,
                           values=(int(a[4]),int(b[4])),lead=' '.join(w[4]for w in band[:index])[:75],
                           line=' '.join(w[4] for w in band)[:180])
                out[xy].append(entry)
    return dict(out),limits

def sum_pairs(section,limits,coords,expect,pages):
    ensure(2<=expect<=400 and len(section)==expect,'原页记录数与匹配对数不符，请核对缺失、列位置和跨页表头。')
    for page in pages:
        loc=[r['band']for r in section if r['page']==page]
        ensure(loc and len(loc)==len(set(loc)),'至少有一页未选中数据，或一行命中多次。')
        for i in range(min(loc),max(loc)+1):
            if i in loc:continue
            overlap=[w[4]for w in limits[page][i]if any(w[2]-3<=v<=w[3]+3 for v in coords)]
            ensure(not any(re.search(r'[0-9%±<>≤≥−]',s) for s in overlap),
                   '记录间还有未识别的数字或符号，请看第 '+str(page)+' 页 y='+str(round(limits[page][i][0][0],1))+' 附近，暂不加总。')
    return tuple(sum(row['values'][i] for row in section)for i in (0,1))


def pair_audit(records,limits,coords,expect,pages,printed=None):
    """Never subtract a guessed duplicate. A row sum and a distinct head count are different claims."""
    if printed is not None:
        ensure(len(printed)==2 and all(isinstance(v,int)and 0<=v<=10**11 for v in printed),'请按列给出原文两组总数。')
    sums=sum_pairs(records,limits,coords,expect,pages)
    totalwords=re.compile(r'合计|共计|小计|总计|总和|总数|汇总|\b(?:sub[- ]?totals?|totals?|overall|all|sum)\b',re.I)
    labels=[i for i,r in enumerate(records)if totalwords.search(r['lead'])]
    same=[i for i,r in enumerate(records)if tuple(2*k for k in r['values'])==sums]if len(records)>=3 and all(sums)else []
    summary=dict(n=len(records))
    if labels or same:
        summary['review']=[dict(index=i+1,explicit=i in labels,equals_rest=i in same,
                      others=[s-v for s,v in zip(sums,records[i]['values'])])for i in sorted(set(labels+same))]
        return summary
    summary['sums']=sums
    repeated=defaultdict(list)
    for i,r in enumerate(records,1):repeated[r['values']].append(i)
    summary['duplicates']=[dict(values=pair,indices=indices)for pair,indices in repeated.items()if len(indices)>1]
    if printed is not None:
        gap=[v-n for v,n in zip(sums,printed)]
        summary['gap']=gap
        for group in summary['duplicates']:
            if max(gap)>0 and all(value*(len(group['indices'])-1)==v for value,v in zip(group['values'],gap)):
                group['match']=True
    return summary


def pair_formulas(records,book,labels):
    """Bind both column sums to the same list of source lines, only under an exact monotone match."""
    from manuscript import replicate
    ensure(len(labels)==2 and len(set(labels))==2 and all(t==t.strip()and re.fullmatch(r'[^|\r\n{}｜]{2,45}',t) for t in labels),
           '请分别说明左右两列的名称和单位，不含竖线。')
    keys=defaultdict(list)
    for r in records:keys[r['page']].append(r['values'])
    addresses=[]
    for p,expected in keys.items():
        numbers=set(expected);observed=[]
        for i,s in enumerate(book[p],1):
            matches=[(int(a),int(b)) for a,b in re.findall(r'(?<![\d.,\-+−])(?=([0-9]{1,8})\s+([0-9]{1,8})(?!\d|[.,]\d|[%％]))',s)
                     if (int(a),int(b))in numbers]
            if not matches:continue
            ensure(len(matches)==1,'一行中有多个候选数对，无法自动对应原始行号，请逐行核对。')
            observed+=matches
            addresses.append(str(p)+'.'+str(i))
        ensure(observed==expected,'文本行与坐标中的数对顺序或数量不同。请对照原页，手写必要的行号与复算。')
    out=[]
    for col,label in enumerate(labels):
        integers=[r['values'][col]for r in records]
        groups=['+'.join(map(str,integers[j:j+6]))for j in range(0,len(integers),6)]
        expr='+'.join('('+v+')' if len(groups)>1 and '+'in v else v for v in groups)
        ensure(len(expr)<=170 and len(groups)<=8,'式子太长。请分表或分段记录复算。')
        formula=expr+' = '+str(sum(integers))
        check=replicate(formula)
        ensure([int(v)for v in check['magnitude_tokens']]==integers,'复算读数未能逐项对应。')
        out.append('Δ '+formula+' | '+' '.join(addresses)+' | '+label+'按选中原行逐项相加，未去重。')
    return out


def tally(desk,nums,cols=None,expect=None,printed=None,proof=None):
    import intake,atlas
    ensure(1<=len(nums)<=12 and sorted(set(nums))==nums and nums[0]>0,'按顺序指定 1 到 12 个不重复的物理页。')
    ensure((cols is None and expect is None and printed is None and proof is None)or(cols and expect is not None),
           '先用 tally 页码 查两列横坐标。再一起给 --cols 和 --expect，按原表数行，包含合计行。')
    _,_,pdf,_=intake.read(desk)
    book=atlas.context(desk)
    ensure(pdf.suffix.lower()=='.pdf' and all(n in book for n in nums),'仅支持能定位文本的 PDF 原页。')
    data,bands=integer_pairs({n:_words(pdf,n,25)for n in nums})
    print('以下按词框初选相邻两列整数。用 show 核实表头、单位、记录数、漏行、符号和脚注。位置以 pt 计。')
    if not cols:
        groups=sorted(((k,records)for k,records in data.items()if len(records)>=2),key=lambda c:-len(c[1]))
        for key,group in groups[:24]:
            count=Counter(r['page']for r in group)
            print('--cols',*key,'各页行数',' '.join(str(n)+'页 '+str(count[n])+'行'for n in nums),'例',group[0]['line'][:100])
        if groups:print('再给 --cols 两个横坐标 --expect 原表行数。可加 --against 正文两个总数。只合计能相加的同口径计数。')
        else:print('没有找到成组的相邻整数列，请对照原表逐行核对。')
        return
    key=tuple(cols)
    ensure(key in data,'未匹配指定两列，请以此次本机预览给出的横坐标为准。')
    records=data[key]
    ensure(len(records)<=400,'每次核对至多 400 行。')
    for index,r in enumerate(records,1):
        a,b=r['values'];p=r['page']
        pat=rf'(?<![\d.,\-+]){a}\s+{b}(?!\d|[.,]\d|[%％])'
        lines=[str(p)+'.'+str(i) for i,line in enumerate(book[p],1) if re.search(pat,line)]
        print(index,'p'+str(p),'y='+str(r['y']),a,b,'同读数候选',' '.join(lines[:5])or'对照原页',r['line'])
    result=pair_audit(records,bands,key,expect,nums,printed)
    if result.get('review'):
        print('疑含汇总行，暂停整列加总。核实同一表内是否有小计、总计或其他分组。')
        for hit in result['review']:
            print('候选行',hit['index'],'含汇总字样'if hit['explicit']else'','其余行之和',*hit['others'],
                  '与该行两个数均相同。' if hit['equals_rest'] else '请查表头与口径。')
        return
    print('所选',len(records),'行分别加总',*result['sums'])
    print('包含全部入选的行，未去重。')
    if len(nums)>1:
        for n in nums:
            entries=[v['values']for v in records if v['page']==n]
            print('物理页',n,'共',len(entries),'行，两列小计',*(sum(c)for c in zip(*entries)))
    if 'gap'in result:print('行和减去所给正文数',*result['gap'])
    for rec in result['duplicates']:
        print('同值行',*rec['indices'],'读数',*rec['values'],'。',end='')
        if rec.get('match'):print('这组若只计一次，差额恰好抵消。仅供回查研究编号、对象和测量次数。')
        else:print()
    print('同值不能证明样本重叠。未经核对，不把行和认作独立样本数，不据此删行或重算论文效应。')
    if proof:
        formulas=pair_formulas(records,book,proof)
        print('核实原表行序、列名与单位后，可将两行复算写在对应页的 talk.md 中。')
        for item in formulas:print(item)
