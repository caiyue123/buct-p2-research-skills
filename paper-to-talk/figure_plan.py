"""Advisory checks for small repeated labels in original PDF figure crops."""
import math
import re
import subprocess
import time
import unicodedata
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
from slide_guard import bbox_xml


def _words(source, page, timeout):
    data = subprocess.run(['pdftotext', '-f', str(page), '-l', str(page), '-bbox',
                           str(source), '-'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          check=True, timeout=timeout).stdout
    if len(data) > 2_000_000:
        raise ValueError('oversized page')
    return [(unicodedata.normalize('NFKC', node.text or ''),
             *(float(node.attrib[k]) for k in ('xMin', 'yMin', 'xMax', 'yMax')))
            for node in bbox_xml(data).findall('.//{*}word')]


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
