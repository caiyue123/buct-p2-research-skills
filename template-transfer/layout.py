"""Propose real master/layout and slot IDs. Review a plan before making the deck."""
from pathlib import Path
from itertools import combinations
import argparse
import flow,slide_guard
from pptx import Presentation
from deck import inventory,load,save,ensure

TITLE={"TITLE","CENTER_TITLE"}
ALLOW={"body":{"OBJECT","BODY","SUBTITLE"},"image":{"OBJECT","PICTURE","BITMAP"},
       "chart":{"OBJECT","CHART"},"table":{"OBJECT","TABLE"},"drawing":{"OBJECT"}}


def role(s):
    return s.get("placeholder","").split(" ")[0]


def kind(s):
    for key in ("image","chart","table"):
        if key in s:return key
    return "drawing" if "children" in s or "geometry" in s else "body"


def collision(a,b):
    return all(min(a[k]+a[k+2],b[k]+b[k+2])-max(a[k],b[k])>.01 for k in (0,1))


def match(page,source,layout,size):
    if any(key in page and page[key]!=layout[key if key=="master" else "index"] for key in ("master","layout")):
        return
    shapes=[s for s in source["shapes"] if not s.get("empty_placeholder")]
    heads=[s for s in shapes if role(s) in TITLE]
    if "title_id" in page:
        heads=[s for s in shapes if s["id"]==page["title_id"] and kind(s)=="body"]
        if len(heads)!=1:return
    if len(heads)>1:return
    body=[s for s in shapes if s not in heads]
    if any(a["box"] is None for a in body):return
    body.sort(key=lambda v:(round(v["box"][1],1),v["box"][0]))
    slots=[s for s in layout["slots"] if s.get("box") and not s["placeholder"].startswith(("DATE","FOOTER","SLIDE_NUMBER","HEADER"))]
    titles=[s for s in slots if role(s) in TITLE]
    items=[s for s in slots if s not in titles]
    if heads and not titles or len(body)>len(items):return
    zones=page.get('keep_clear',[])+layout.get('protected',[])
    def clear(t):
        return not any(flow.overlap(t["box"],z["box"])>.001 for z in zones)
    if heads and not clear(titles[0]):return
    used=titles[:1] if heads else []
    mapping={}
    if heads:mapping[str(heads[0]["id"])]=dict(slot=titles[0]["slot"])
    cover=page.get("role")=="cover" or (heads and role(heads[0])=="CENTER_TITLE")
    score=-12*(len(items)-len(body))
    if used:
        score+=25 if (role(used[0])=="CENTER_TITLE")==bool(cover) else -25
    # Preserve reading order, preferring specialist slots over generic placeholders.
    items.sort(key=lambda v:(round(v["box"][1],1),v["box"][0]))
    for shape in body:
        k=kind(shape)
        choices=[v for v in items if role(v) in ALLOW[k] and (k!="body" or clear(v)) and not any(collision(v["box"],u["box"]) for u in used)]
        if not choices:return
        def quality(v):
            x,y,w,h=v["box"]
            specialist=role(v) not in ("OBJECT","BODY","SUBTITLE")
            return 10*specialist+10*w*h/(size[0]*size[1])+12*(cover is True and role(v)=="SUBTITLE")
        selected=max(choices,key=quality)
        score+=quality(selected)
        used.append(selected)
        items.remove(selected)
        dest=dict(slot=selected["slot"])
        if k!="body":dest["avoid_reserved"]=True
        mapping[str(shape["id"])]=dest
    for slot in used:
        x,y,w,h=slot["box"]
        if min(x,y)<-.01 or min(w,h)<=0 or x+w>size[0]+.01 or y+h>size[1]+.01:return
        if slot in titles and heads:
            score+=3*w/size[0]
            if len(heads[0].get("text",""))>38:score+=min(h,2)
    if any(collision(a["box"],b["box"]) for a,b in combinations(used,2)):return
    return score,dict(master=layout["master"],layout=layout["index"],map=mapping,
                      layout_basis=dict(name=layout["name"],role=page.get("role","content"),
                                        source_order=[s["id"] for s in heads+body],unused_slots=len(items)))


def propose(plan,base):
    if plan["mode"]=="build":
        for i,page in enumerate(plan["pages"],1):
            ensure("layout" in page and page.get("items") and page.get("notes"),f"page {i}: build needs layout, notes and items")
        return plan
    ensure(plan["mode"]=="transfer","build or transfer required")
    original=inventory(base/plan["start"])
    template=inventory(base/plan["template"])
    ensure(len(original["pages"])==len(plan["pages"])==plan["count"],"page count")
    pres=Presentation(base/plan["template"])
    for l in template["layouts"]:
        sample=pres.slides.add_slide(pres.slide_masters[l["master"]].slide_layouts[l["index"]])
        l["protected"]=slide_guard.protected(sample,pres.slide_width,pres.slide_height)
    pending=[]
    plan.pop("pending_pages",None)
    for i,(page,source) in enumerate(zip(plan["pages"],original["pages"]),1):
        try:
            if "map" in page:
                ensure("layout" in page,f"page {i}: supply explicit layout with manual map")
                continue
            options=[q for l in template["layouts"] if (q:=match(page,source,l,template["size"])) is not None]
            n=sum(not s.get("empty_placeholder") for s in source["shapes"])
            strict=page.get("slots_only",plan.get("slots_only",False))
            if options and (strict or n<4):
                choice=max(options,key=lambda a:a[0])[1]
                for shape in source["shapes"]:
                    if role(shape) in TITLE and len(shape.get("text",""))>17:
                        dest=choice["map"].get(str(shape["id"]))
                        l=next(l for l in template["layouts"] if (l["master"],l["index"])==(choice["master"],choice["layout"]))
                        if dest:dest["pt"]=flow.title_size(shape["text"],next(t["box"] for t in l["slots"] if t["slot"]==dest["slot"]))
            elif strict:raise ValueError("no safe automatic slot match")
            else:choice=flow.reflow(page,source,template)
            page.update(choice)
        except (ValueError,KeyError) as e:
            pending.append(dict(page=i,reason=str(e),objects=[s["id"] for s in source["shapes"] if not s.get("empty_placeholder")]))
    if pending:plan["pending_pages"]=pending
    return plan


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("brief",type=Path)
    ap.add_argument("output",type=Path)
    args=ap.parse_args()
    ensure(args.brief.resolve().parent==args.output.resolve().parent,"keep plan beside brief to preserve paths")
    ensure(not args.output.exists(),"use a fresh plan name")
    result=propose(load(args.brief),args.brief.parent)
    save(args.output,result)
    if result.get("pending_pages"):raise SystemExit("Partial plan written. Supply missing mappings and rerun layout.py: "+str(result["pending_pages"]))
