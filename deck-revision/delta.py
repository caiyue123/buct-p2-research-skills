"""Compare native content plus actual page renderings made by the same renderer."""
from deck import inventory,load,save,ensure
from pathlib import Path
import argparse
import math
import hashlib
import subprocess
import tempfile
from PIL import Image, ImageChops


def pixels(path,page):
    with tempfile.TemporaryDirectory() as td:
        stem=Path(td)/"page"
        subprocess.run(["pdftoppm","-r","110","-f",str(page),"-l",str(page),"-singlefile","-png",str(path),str(stem)],
                       check=True,timeout=40,capture_output=True)
        with Image.open(stem.with_suffix(".png")) as im:
            return im.convert("RGB")


def check(plan_path,original_pdf,folder):
    plan=load(plan_path)
    a=inventory(plan_path.parent/plan["start"])
    b=inventory(folder/"presentation.pptx")
    ensure(a["size"]==b["size"] and len(a["pages"])==len(b["pages"])==len(plan["pages"]),"page count or canvas changed")
    result=[]
    for i,(old,new,p) in enumerate(zip(a["pages"],b["pages"],plan["pages"]),1):
        targets={x["id"] for x in p.get("edits",[])}
        before={s["id"]:s for s in old["shapes"]}
        after={s["id"]:s for s in new["shapes"]}
        changed={k for k in set(before)|set(after) if before.get(k)!=after.get(k)}
        source=pixels(original_pdf,i)
        dest=pixels(folder/"presentation.pdf",i)
        ensure(source.size==dest.size,"rendered dimensions differ")
        diff=ImageChops.difference(source,dest)
        m=ImageChops.lighter(ImageChops.lighter(*diff.split()[:2]),diff.getchannel("B"))
        bounds=m.getbbox()
        count=m.width*m.height-m.histogram()[0]
        other=m.copy()
        missing=[]
        sx,sy=m.width/a["size"][0],m.height/a["size"][1]
        for key in sorted(targets & changed):
            box=after[key].get("box")
            if box:
                x,y,w,h=box
                region=(max(0,math.floor(x*sx)),max(0,math.floor(y*sy)),
                        min(m.width,math.ceil((x+w)*sx)),min(m.height,math.ceil((y+h)*sy)))
                if region[2]<=region[0] or region[3]<=region[1] or not m.crop(region).getbbox():
                    missing.append(key)
            else:
                missing.append(key)
        for group in (before,after):
            for key in targets:
                box=group.get(key,{}).get("box")
                if box:
                    x,y,w,h=box
                    other.paste(0,(math.floor(x*sx)-2,math.floor(y*sy)-2,math.ceil((x+w)*sx)+2,math.ceil((y+h)*sy)+2))
        outside=m.width*m.height-other.histogram()[0]
        result.append(dict(slide=i,changed=sorted(changed),unexpected=sorted(changed-targets),unobserved=sorted(targets-changed),
                           different_pixels=count,review_box=bounds,unexpected_visual_drift=bool(outside),
                           no_visible_delta=missing,notes_changed=old["notes"]!=new["notes"],
                           outside_target_pixels=outside,outside_review_box=other.getbbox(),
                           unexpected_notes_change=("notes" not in p and old["notes"]!=new["notes"])))
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("plan","original_pdf","folder","report"):
        p.add_argument(k,type=Path)
    a=p.parse_args()
    save(a.report,check(a.plan,a.original_pdf,a.folder))
