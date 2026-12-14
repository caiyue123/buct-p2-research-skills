"""Inspect and optionally localize a real image-model edit. Coordinates are half-open xyxy."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from functools import lru_cache
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps


def read(path):
    with Image.open(path) as im:
        im.load()
        return im.convert("RGBA")


def rect(b, w, h):
    if len(b) != 4 or not all(type(x) is int for x in b) or not (
            0 <= b[0] < b[2] <= w and 0 <= b[1] < b[3] <= h):
        raise ValueError(f"bad rectangle {b} on {(w,h)}")
    return tuple(b)


def intersects(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def changed(a, b):
    d = ImageChops.difference(a, b)
    m = d.getchannel(0)
    for c in d.split()[1:]:
        m = ImageChops.lighter(m, c)
    return m


def count(m):
    return m.width * m.height - m.histogram()[0]


@lru_cache(16)
def charset(font, index):
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        return None
    with TTFont(font, fontNumber=index) as f:
        return set(f.getBestCmap() or {})


def fit(t, text, width, height):
    """Manual lines preserve formula groups. Balance automatic lines with dynamic programming."""
    font = t["font"]
    index = t.get("index", 0)
    cmap = charset(font, index)
    if cmap is not None:
        missing = sorted(set(c for c in text if not c.isspace() and ord(c) not in cmap))
        if missing:
            raise ValueError(f"{t['id']} missing glyphs: {missing}")
    for px in range(t["px"], t["min_px"] - 1, -1):
        f = ImageFont.truetype(font, px, index=index)
        def size(s):
            x, y, r, b = f.getbbox(s)
            return r-x, b-y
        lines = []
        for p in text.split("\n"):
            if not p.strip():
                raise ValueError("empty line")
            if size(p)[0] <= width or not t.get("wrap", False):
                lines.append(p)
                continue
            tokens = re.findall(r"[\u3400-\u9fff]|[^\s\u3400-\u9fff]+|\s+", p)
            best = {0: (0, [])}
            for i in range(len(tokens)):
                if i not in best:
                    continue
                for j in range(i+1, len(tokens)+1):
                    s = "".join(tokens[i:j]).strip()
                    if not s or s[0] in "，。；：）】、" or s[-1] in "（【":
                        continue
                    tail = "".join(tokens[j:]).lstrip()
                    if s[-1].isdigit() and re.match(r"[a-zA-Zμµ°%‰ΩÅ/]",tail):
                        continue
                    w = size(s)[0]
                    if w > width:
                        break
                    cost = best[i][0] + width**2 + (width-w)**2
                    if j not in best or best[j][0] > cost:
                        best[j] = (cost, best[i][1] + [s])
            lines.extend(best.get(len(tokens), (0, [p]))[1])
        sizes = [size(s) for s in lines]
        gap = max(2, round(px * t.get("leading", .22)))
        block = sum(h for w, h in sizes) + gap * (len(lines)-1)
        if max(w for w, h in sizes) <= width and block <= height and len(lines) <= t.get("max_lines", 5):
            return f, lines, sizes, block, gap, cmap is not None
    raise ValueError(f"{t['id']} cannot fit at permitted size, re-plan the box or choose explicit lines")


def typeset(im, t):
    pad = t.get("pad", 2)
    if pad < 0 or t["min_px"] <= 0 or t.get("align","center") not in ("left","right","center"):
        raise ValueError("bad layout limits")
    w, h = im.width - 2*pad, im.height - 2*pad
    f, lines, sizes, block, gap, checked = fit(t, t["target"], w, h)
    layer = Image.new("RGBA", im.size)
    draw = ImageDraw.Draw(layer)
    y = (im.height-block)//2
    for s, (sw, sh) in zip(lines, sizes):
        x = {"center": (im.width-sw)//2, "left": pad, "right": im.width-pad-sw}[t.get("align","center")]
        l, top = f.getbbox(s)[:2]
        draw.text((x-l,y-top), s, fill=t.get("color","#161616"), font=f)
        y += sh + gap
    im.alpha_composite(layer)
    return dict(lines=lines, px=f.size, ink_box=layer.getbbox(), cmap_checked=checked)


def run(plan, source, candidate, out, mode, review=None, sheet=None):
    dests = [Path(x).resolve() for x in (out,sheet) if x]
    if len(set(dests)) != len(dests) or set(dests) & {Path(source).resolve(),Path(candidate).resolve()}:
        raise ValueError("output paths must be distinct from inputs and each other")
    source_sha = hashlib.sha256(Path(source).read_bytes()).hexdigest()
    plan_sha = hashlib.sha256(json.dumps([source_sha,plan],sort_keys=True).encode()).hexdigest()
    a, b = read(source), read(candidate)
    if a.size != b.size:
        raise ValueError(f"registration required: {a.size} != {b.size}")
    boxes, rows, ids = [], [], set()
    locked = [rect(r, *a.size) for r in plan.get("protected", [])]
    allowed = Image.new("L", a.size)
    final = a.copy() if mode == "compose" else b.copy()
    if not plan["labels"]:
        raise ValueError("empty edit plan")
    for t in plan["labels"]:
        key = t["id"]
        zone = rect(t["box"], *a.size)
        if not isinstance(key,str) or not key or key in ids or any(intersects(zone, r) for r in boxes+locked):
            raise ValueError(f"{key}: nonunique id or overlapping/protected box")
        if not isinstance(t["target"],str) or not t["target"].strip() and t["target"] != "":
            raise ValueError(f"{key}: invalid target")
        ids.add(key)
        boxes.append(zone)
        allowed.paste(255, zone)
        patch = b.crop(zone)
        layout = {}
        if mode == "compose":
            if t.get("typeset"):
                if not t["target"]:
                    raise ValueError("deletion must use model background without typesetting")
                layout = typeset(patch, t)
            final.paste(patch, zone)
        rows.append(dict(id=key, box=zone, original=t["old"], expected=t["target"],
                         operation="replace" if t["target"] else "delete", layout=layout))
    out = Path(out)
    if out.resolve() in (Path(source).resolve(),Path(candidate).resolve()):
        raise ValueError("output must be separate")
    if mode == "compose":
        out.parent.mkdir(exist_ok=True, parents=True)
        final.save(out, format="PNG")
        final = read(out)
    diff = changed(a, final)
    outside = count(ImageChops.subtract(diff, allowed))
    protected = Image.new("L", a.size)
    for r in locked:
        protected.paste(255,r)
    danger = count(ImageChops.multiply(diff,protected))
    if review is not None and set(review.get("observed", {})) != ids:
        raise ValueError("review must cover each and only each planned id")
    ok = outside == 0 and danger == 0
    for row in rows:
        zone = row["box"]
        obs = (review or {}).get("observed",{}).get(row["id"])
        pixels = count(diff.crop(zone))
        match = obs == row["expected"]
        row.update(observed=obs, exact=match if obs is not None else None, changed_pixels=pixels)
        ok = ok and match and (pixels > 0 or row["original"] == row["expected"])
    if sheet:
        board = Image.new("RGB",(1016, 184*len(rows)), "#eef1f5")
        for i, zone in enumerate(boxes):
            for j, im in enumerate((a,final)):
                tile = ImageOps.contain(im.crop(zone),(496,170))
                board.paste(tile, (6+j*508, 7+i*184),tile)
        board.save(sheet)
    sha = hashlib.sha256(Path(out if mode=="compose" else candidate).read_bytes()).hexdigest()
    visual = bool(review and review.get("sha256") == sha and review.get("plan_sha256") == plan_sha
                  and review.get("legible") is True
                  and review.get("structure_preserved") is True and review.get("language_correct") is True)
    if mode == "audit":
        out.parent.mkdir(exist_ok=True, parents=True)
    report = dict(language=plan["language"], size=a.size, source_sha256=source_sha, sha256=sha, plan_sha256=plan_sha, labels=rows,
                  outside_changed_pixels=outside, protected_changed_pixels=danger,
                  review=review, review_bound_to_file=visual, all_pass=bool(ok and visual))
    if mode == "audit":
        out.write_text(json.dumps(report,ensure_ascii=False,indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode",choices=["compose","audit"])
    for k in ("plan","source","candidate","out"):
        p.add_argument(k,type=Path)
    p.add_argument("--review", type=Path)
    p.add_argument("--sheet", type=Path)
    a = p.parse_args()
    if {x.resolve() for x in (a.plan, a.review) if x} & {x.resolve() for x in (a.out, a.sheet) if x}:
        p.error("do not overwrite plan or review")
    load = lambda path: json.loads(path.read_text(encoding="utf-8-sig"))
    report = run(load(a.plan),a.source,a.candidate,a.out,a.mode,
                 load(a.review) if a.review else None,a.sheet)
    print(json.dumps({k:v for k,v in report.items() if k not in ("labels","review")}))
