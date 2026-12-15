"""Independent visibility probe, using an extended transparent page for each layer."""
from copy import deepcopy
import math
import re
import xml.etree.ElementTree as ET

def isolated(root,key,view,scale,size,path):
    """Retain the real transforms, styling and defs. Never change the published canvas."""
    x,y,w,h=view
    sx,sy=scale
    if abs(sx-sy)>1e-5 or root.get("transform") or root.get("preserveAspectRatio")=="none":
        return None
    # Percentage coordinates depend on the original viewport. Reflow would give false alarms.
    test=deepcopy(root)
    parents={c:p for p in test.iter() for c in p}
    node=next(n for n in test.iter() if n.get("id")==key)
    while node is not test:
        group=parents[node]
        group[:]=[n for n in group if n is node or n.tag.split("}")[-1] in {"defs","marker","symbol","clipPath","mask"}]
        node=group
    if any("%" in v for n in test.iter() for k,v in n.attrib.items()
           if k in {"x","y","width","height","x1","x2","y1","y2","transform","font-size"}):
        return None
    if re.search(r"(?:^|;)\s*(?:width|height|background)\s*:",root.get("style","")):
        return None
    pad=2*max(12,min(96,math.ceil(min(w,h)*sx/8)))
    dx=pad/sx
    test.set("width",str((size[0]+2*pad)/2))
    test.set("height",str((size[1]+2*pad)/2))
    test.set("viewBox",f"{x-dx} {y-dx} {w+2*dx} {h+2*dx}")
    ET.ElementTree(test).write(path,encoding="utf8")
    return pad

def compare(path,pad,other,visible,key):
    from PIL import Image,ImageChops,ImageFilter
    w,h=other.size
    with Image.open(path) as im:
        if im.size!=(w+2*pad,h+2*pad) or "A" not in im.getbands():
            return {"review":"inspect non-transparent or scaled probe"}
        overlay=im.convert("RGBA")
    alpha=overlay.getchannel("A")
    bounds=alpha.point(lambda v: 255 if v>=64 else 0).getbbox()
    if not bounds:
        return {"review":"no isolated outline"}
    l,t,r,b=bounds
    if l<pad-1 or t<pad-1 or r>w+pad+1 or b>h+pad+1:
        raise ValueError(f"{key}: ink outside canvas, check margins {tuple(v-pad for v in bounds)} vs {(w,h)}")
    # Contrast with the page without this object. This discounts intentional white interiors.
    crop=(max(pad,l-1),max(pad,t-1),min(w+pad,r+1),min(h+pad,b+1))
    rect=tuple(v-pad for v in crop)
    under=other.crop(rect)
    drawn=Image.alpha_composite(under.convert("RGBA"),overlay.crop(crop)).convert("RGB")
    channels=ImageChops.difference(under,drawn).split()
    expected=ImageChops.lighter(ImageChops.lighter(*channels[:2]),channels[2]).point(lambda v: 255 if v>24 else 0)
    seen=visible.crop(rect).filter(ImageFilter.MaxFilter(3))
    total=expected.histogram()[255]
    lost=ImageChops.subtract(expected,seen).histogram()[255]
    if lost>max(8,total*.04):
        raise ValueError(f"{key}: partial occlusion ({lost}/{total} pixels), inspect later layers")
    return dict(isolated_contrast=total,missing_contrast=lost)
