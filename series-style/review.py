"""Bind actual image returns to an approved plan. No generation or image modification."""
import os
import re
import math
from statistics import median
from pathlib import Path
from source_rules import read_json,sha


def sample(path,points):
    from PIL import Image,ImageStat
    with Image.open(path) as image:
        image.load()
        w,h=image.size
        if not isinstance(points,list) or not points or min(w,h)<7:
            raise ValueError("supply normalized points inside clear fill regions")
        samples=[]
        for x,y in points:
            if not (0<x<1 and 0<y<1):
                raise ValueError("sample points must be inside the image")
            i,j=round(x*(w-1)),round(y*(h-1))
            if i<3 or j<3 or i+3>=w or j+3>=h:
                raise ValueError("move the sample away from the edge")
            tile=image.crop((i-3,j-3,i+4,j+4)).convert("RGBA")
            stats=ImageStat.Stat(tile)
            if stats.extrema[3][0]<250 or max(stats.stddev[:3])>6:
                raise ValueError("inspect nonuniform or transparent sample in "+path.name)
            samples.append(stats.median[:3])
    return samples


def bind(plan,base,review):
    """Use an explicit, reviewed image per figure. Never override a fixed swatch."""
    data=read_json(review)
    figures=data["figures"]
    if set(figures)!={f["name"] for f in plan["figures"]} or "embedded" in plan:
        raise ValueError("match review entries to the working plan, one per figure")
    palette=data.get("palette")
    records={}
    colors=[]
    if palette is not None:
        role=palette["role"]
        options=palette["allowed"]
        if not isinstance(options,list) or not options or not all(re.fullmatch(r"#[0-9a-fA-F]{6}",v) for v in options):
            raise ValueError("use the approved hex palette")
        if role not in plan["styles"] or "fill" in plan["styles"][role] or "baseline_sha256" in plan:
            raise ValueError("cannot override an assigned fill or approved baseline")
    for name,info in figures.items():
        file=(review.parent/info["file"]).resolve()
        value=sha(file)
        if info.get("sha256",value)!=value:
            raise ValueError(name+": model return changed since review")
        item=dict(file=Path(os.path.relpath(file,base)).as_posix(),sha256=value,
                  applied=info["applied"],limitations=info.get("limitations",""))
        if palette is not None:
            rgb=sample(file,info["points"])
            colors.append([median(values) for values in zip(*rgb)])
            item["samples"]={"points":info["points"],"rgb":rgb}
        records[name]=item
    if palette is not None:
        def distance(c):
            rgb=tuple(bytes.fromhex(c[1:]))
            return sum(math.dist(rgb,v)**2 for v in colors)
        ordered=sorted(options,key=distance)
        if len(ordered)>1 and math.isclose(distance(ordered[0]),distance(ordered[1])):
            raise ValueError("equally close swatches, review the palette manually")
        choice=ordered[0]
        plan["styles"][role]["fill"]=choice
        for item in records.values():
            item["samples"].update(role=role,allowed=options,selected=choice)
    plan["model_review"]=records
