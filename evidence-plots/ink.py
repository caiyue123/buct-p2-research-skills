"""Check the ink and geometry of vector marks. Tolerate authoring backend rounding."""
import math,re
from functools import lru_cache
from records import need

@lru_cache(None)
def glyph(symbol,size_pt):
    from matplotlib.markers import MarkerStyle
    style=MarkerStyle(symbol)
    path=style.get_path().transformed(style.get_transform())
    return tuple((float(x*size_pt),float(-y*size_pt)) for (x,y),code in zip(path.vertices,path.codes) if code!=79)

def svg_use(nodes,used,m,cache):
    target=used.get("{http://www.w3.org/1999/xlink}href",used.get("href",""))
    signature=(target,m["symbol"],m["size_pt"])
    if signature in cache:return
    expected=glyph(m["symbol"],float(m["size_pt"]))
    need(target.startswith("#") and target[1:] in nodes,"Missing marker definition")
    path=nodes[target[1:]]
    need(path.get("transform") is None,"Unexpected marker transform")
    nums=[float(v) for v in re.findall(r"[-+]?(?:[0-9]*\.)?[0-9]+(?:e[-+]?[0-9]+)?",path.get("d",""))]
    need(len(nums)==2*len(expected) and all(math.hypot(x-a,y-b)<.002 for (x,y),a,b in zip(expected,nums[::2],nums[1::2])),
         "SVG marker shape or size changed for "+m["layer"])
    cache.add(signature)

def svg_paint(node,m):
    style=dict(t.strip().split(": ",1) for t in node.get("style","").split(";") if ": " in t)
    prop="fill" if m["geometry"]=="points" else "stroke"
    need(style.get(prop,"#000000").lower()==m["color"],"SVG ink changed for "+m["layer"])
    alpha=float(style.get(prop+"-opacity",1))*float(style.get("opacity",1))
    need(abs(alpha-float(m["opacity"]))<.002,"SVG opacity changed for "+m["layer"])
    if prop=="stroke":
        need(abs(float(style.get("stroke-width",1))-float(m["size_pt"]))<.002,"SVG stroke width changed")

def pdf_paint(item,m):
    prop="fill" if m["geometry"]=="points" else "color"
    alpha="fill_opacity" if prop=="fill" else "stroke_opacity"
    rgb=item.get(prop)
    if not rgb or len(rgb)!=3:return False
    if any(abs(v*255-int(m["color"][i:i+2],16))>.65 for i,v in zip((1,3,5),rgb)):return False
    if abs(float(item[alpha])-float(m["opacity"]))>.004:return False
    if prop=="color":return abs(item["width"]-float(m["size_pt"]))<.025
    return True

def pdf_symbol(item,x,y,m):
    # MuPDF may recognize a closed quadrilateral, or present individual strokes.
    vertices=[]
    for part in item["items"]:
        cmd=part[0]
        if cmd=="re":
            r=part[1]
            vertices.extend([r.bl,r.br,r.tr,r.tl])
        elif cmd=="qu":vertices.extend(list(part[1]))
        elif cmd in ("l","c"):vertices.extend(part[1:])
        else:return False
    expected=glyph(m["symbol"],float(m["size_pt"]))
    # Match all end and control points in both directions, independent of path start.
    norm=set((float(u-x),float(v-y)) for u,v in vertices)
    def covered(a,b):
        return all(any(abs(i-u)<.035 and abs(j-v)<.035 for u,v in b) for i,j in a)
    return covered(expected,norm) and covered(norm,expected)
