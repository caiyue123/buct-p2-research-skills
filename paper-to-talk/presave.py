"""Read-only draft checks. The rendered file and its audit remain authoritative."""
import math
import re
from pageflow import measure
from slide_guard import fit_region, protected

def automatic_numbers(slide):
    """Active fields in non-placeholder shapes only. Footer slots alone may be dormant."""
    layout = slide.slide_layout
    layers = [layout]
    if all(obj._element.get('showMasterSp','1').lower() not in ('0','false')
           for obj in (slide,layout)):
        layers.append(layout.slide_master)
    def walk(shapes):
        for obj in shapes:
            props = obj._element.find('./*/{*}cNvPr')
            if props is not None and props.get('hidden','0').lower() in ('1','true'):
                continue
            if obj.is_placeholder:
                continue
            if hasattr(obj,'shapes'):
                yield from walk(obj.shapes)
            elif any(x.get('type','').lower()=='slidenum' for x in obj._element.findall('.//{*}fld')):
                yield obj.name
    return [name for layer in layers for name in walk(layer.shapes)]

def page_marker(item,page,count):
    if item['kind']!='text':return False
    s=''.join(str(item.get('text','')).split()).casefold()
    explicit=re.fullmatch(r'(?:第|p\.?|page)?0*([1-9]\d*)(?:页)?(?:[/／]|of|共)0*([1-9]\d*)页?',s)
    if explicit:return tuple(map(int,explicit.groups()))==(page,count)
    if re.fullmatch(r'(?:第0*'+str(page)+r'页|(?:p\.?|page)0*'+str(page)+r')',s):return True
    return item.get('name','').casefold() in ('page','page_number','slide_number') and bool(re.fullmatch('0*'+str(page),s))


_REPEATS = re.compile(
    r'\b(?:stack(?:s|ed|ing)?|repeat(?:s|ed|ing)?|averag(?:e|ed|ing))\s+'
    r'(?:(?:over|for|of|across|the|a|total|each|independent|repeatedly)\s+){0,4}'
    r'([1-9]\d{0,4})\s+(?:building\s+)?(?:blocks?|layers?|times?|modules?|runs?|trials?|repeats?|iterations?)\b'
    r'|(?:重复|堆叠|叠加|取平均前运行)\s*([1-9]\d{0,4})\s*(?:次|个模块|层)',re.I)

def method_counts(page):
    # Cue only. An unrelated occurrence of a number is not a verified match.
    prose=' '.join([str(o.get('text','')) for o in page['items'] if o.get('name')!='citation']+
                   [page.get('notes','')])
    seen=set()
    for source in page.get('sources',[]):
        for m in _REPEATS.finditer(source.get('quote','')):
            num=m[1] or m[2]
            if num in seen:continue
            seen.add(num)
            n=int(num)
            patterns=[r'(?<![\d.])'+num+r'(?![\d.])']
            if 1<=n<100:
                digit='零一二三四五六七八九'
                value=((digit[n//10] if n>=20 else '')+'十' if n>=10 else '')+(digit[n%10] if n%10 else '')
                patterns.append(r'(?<![一二三四五六七八九十百千])'+value)
                if n==2:patterns.append('两')
            if not re.search('(?:'+'|'.join(patterns)+r')\s*(?:个|层|次|组|轮|blocks?\b|times?\b|runs?\b|trials?\b|modules?\b|layers?\b|iterations?\b)',prose,re.I):
                yield f"原文第 {source.get('page','?')} 页有「{m[0]}」，核实该页所讲实验是否应说明重复次数及测量对象。"


def _common(a, b):
    return math.prod(max(0, min(a[j]+a[j+2], b[j]+b[j+2])-max(a[j], b[j]))
                     for j in range(2))


_END = r"[。，、；：？！…）】》」』”’!?;:,.)%]"
_UNIT = re.compile(
    r"\d+(?:\.\d+)?\s*(?:[^\W\d_]{1,4}\s*[/／]\s*[^\W\d_]{1,4}|"
    r"[%％‰℃℉]|°\s*[CF]|毫秒|秒钟|分钟|小时|个月|年(?!级|龄)|月(?!均|度)|日(?!常)|时(?!间|候|长)|千克|公里|毫米|厘米|公斤|摄氏度|"
    r"(?:m?s|[kcmμn]?m|[kmμn]?g|[kMG]?Hz|[kmμn]?L|[KMGT]?B|[GMKT]?FLOPs?)\b)")


def _wrap(item, width, height):
    """Estimated line endings only. Do not rewrite text or infer a rendered error."""
    pt = item.get('pt')
    if not pt or pt <= 0:
        return
    style = item.get('style', {})
    capacity = (width - (0 if style.get('flush') else .2))*72/pt
    if style.get('flush') and style.get('align', '').lower() == 'right':
        capacity -= min(.32*max(11, pt)/pt, .16*capacity)
    if capacity < 1:
        return
    body = item['text']
    parts = body if isinstance(body, list) else body.splitlines()
    # If even two compact lines would exceed the frame, warn on a likely extra wrap.
    # Use a margin so normal font and kerning variation does not trigger a hard stop.
    if (style.get('flush') and len(parts)==1 and isinstance(parts[0],str)
            and height*72 < 2.22*pt and measure(parts[0]) > capacity*1.07):
        yield 'wrap_height', f'文本可能需要两行，但框高不足。先压缩多余空格或扩大正文框，再查导出。核对「{parts[0][:24]}」'
    for part in parts:
        line = (part.get('text', '') if isinstance(part, dict) else part).strip()
        if not line:
            continue
        if re.fullmatch(_END+'+', line):
            yield 'orphan', f'标点独占段落「{line}」'
            continue
        # Proportional Latin advances and font substitution differ between engines.
        # Reserve extra space for rate units; some renderers add gaps at the
        # boundary between Chinese or Latin text and the slash.
        length = measure(line)
        if length < .85*capacity:
            continue
        for match in _UNIT.finditer(line):
            start = measure(line[:match.start()])
            end = start + measure(match[0])
            if start < capacity <= end or (start < capacity and end >= .85*capacity
                    and re.search('[/／]', match[0])) or (length >= .92*capacity and end <= capacity
                    and re.fullmatch(_END + '*', line[match.end():])) or (
                    start >= capacity and int(start/capacity) != int((end-1e-6)/capacity)):
                yield 'unit_wrap', f'数值与单位接近换行处，核对「{match[0]}」'
                break
        remainder = length - round(length/capacity)*capacity
        if -.2 <= remainder <= 1.45 and re.search(_END+'$', line):
            yield 'orphan', f'行尾标点可能孤行，核对「{line[-15:]}」'
            continue
        # A single ideograph at the start of a line before punctuation often
        # belongs with the last few characters of the preceding line.
        for m in re.finditer(r'(?<=[\u3400-\u9fff])[\u3400-\u9fff]'+_END, line):
            left = measure(line[:m.start()])
            if left > .8*capacity and abs(left-round(left/capacity)*capacity) <= .45:
                yield 'phrase_wrap', f'短语可能拆行，核对「{line[max(0,m.start()-5):m.end()]}」'
                break


def inspect(book):
    """Check the final item dictionaries, including edits after Book.slide()."""
    from deck import box
    W, H = book.size
    default = (getattr(book, 'master', 0), getattr(book, 'layout', 0))
    issues, layouts, pres = [], {}, None
    for page, p in enumerate(book.pages, 1):
        def report(test, detail, level='review'):
            issues.append(dict(page=page, level=level, test=test, detail=detail))

        for cue in method_counts(p):report('method_count',cue)
        notes = p.get('speech',p.get('notes',''))
        words = len(re.findall(r'[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*', notes))
        chars = len(re.findall(r'[\u3400-\u9fff]', notes))
        sec = round(60*(words/135+chars/230), 1)
        if p.get('seconds') and sec > p['seconds']:
            report('timing', f'讲稿估时 {sec} 秒，预算 {p["seconds"]} 秒')
        key = p.get('master', default[0]), p.get('layout', default[1])
        zones = list(getattr(book, 'zones', ()))
        slots = {getattr(book, 'title_slot', 0): getattr(book, 'title_box', None)}
        marker = any(page_marker(i,page,len(book.pages)) for i in p['items'])
        if getattr(book, 'template', None) and (marker or key != default or any('slot' in i for i in p['items'])):
            # Alternate layouts may have different title slots and template marks.
            if key not in layouts:
                from pptx import Presentation
                if pres is None:
                    pres = Presentation(str(book.template))
                sl = pres.slides.add_slide(pres.slide_masters[key[0]].slide_layouts[key[1]])
                layouts[key] = ({s.placeholder_format.idx:box(s) for s in sl.placeholders},
                                protected(sl, pres.slide_width, pres.slide_height), automatic_numbers(sl))
            slots, marks, auto = layouts[key]
            if marker and auto:
                report('page_number', '手写页码与模板自动页码同时存在，检查是否重复显示。位置 '+', '.join(auto))
            zones = [z for z in zones if z.get('origin') not in ('master','layout')] + marks
        for z in list(getattr(book, 'keep_clear', ())) + list(p.get('keep_clear', ())):
            if z not in zones:
                zones.append(z)
        occupied = []
        for index, item in enumerate(p['items'], 1):
            kind = item['kind']
            if kind == 'text' and not str(item.get('text', '')).strip():
                continue
            label = f'对象 {index}'
            rect = slots.get(int(item['slot'])) if 'slot' in item else item.get('box')
            if not rect or len(rect) != 4 or not all(map(math.isfinite, rect)) or min(rect[2:]) <= 0:
                report('geometry', label+' 无法确定有效框，请检查槽位和尺寸')
                continue
            emu = [int(t*914400) for t in rect]
            if item.get('fit_clear') and kind in ('image','paper_figure','table','chart'):
                try:
                    emu = fit_region(emu, zones)
                except ValueError:
                    report('geometry', label+' 无可用避让区域，需另选布局')
                    continue
            rect = [round(t/914400, 5) for t in emu]
            x, y, w, h = rect
            # add_picture contains the image proportionally within the requested
            # frame. The frame alone cannot establish that the image hits a mark.
            level = 'review' if kind in ('image', 'paper_figure') else 'error'
            if min(x,y) < -.015 or x+w > W+.015 or y+h > H+.015:
                report('outside', f'{label} 框超出页面 {rect}', level)
            for z in zones:
                area = _common(rect, z['box'])
                if area > .001:
                    report('protected', f'{label} 框与保留区 {z.get("name","reserved")} 相交 {area:.4f} in²', level)
            for other, prev in occupied:
                area = _common(rect, prev)
                if area > .025 and area > .06*min(w*h,prev[2]*prev[3]):
                    report('overlap', f'{label} 与对象 {other} 框相交 {area:.4f} in²，检查可见内容')
            occupied.append((index, rect))
            if kind == 'text':
                for test, detail in _wrap(item, w, h):
                    report(test, label+' '+detail)
    return issues
