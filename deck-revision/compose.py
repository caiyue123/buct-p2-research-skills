"""Fill real template placeholders, or lay out a free body where explicitly allowed."""
from pathlib import Path
import argparse
from deck import inventory,load,save,ensure
from brief import shortlist,enforce


def _panels(page,s,layout):
    from story_style import paragraphs,fit_title
    get=lambda slot:layout["boxes"][str(slot)]
    slots=sorted(layout["body_slots"],key=lambda n:get(n)[:2])
    ensure(len(s["panels"])==len(slots)>0,"supply one panel per actual content slot")
    panels=[dict(part) if isinstance(part,dict) else dict(text=part) for part in s["panels"]]
    for item in panels:item.setdefault("kind","text")
    if s.get("cite"):
        recipient=next((x for x in reversed(panels) if x["kind"]=="text" and not x.get("cite")),None)
        ensure(recipient is not None,"put the citation in an available text panel or use explicit items")
        recipient["cite"]=s["cite"]
    title_slot=layout["title_slots"][0]
    title=dict(kind="text",slot=title_slot,text=s.get("title") or page["claim"])
    if "title_pt" in s:title["pt"]=s["title_pt"]
    if any(part.get(k) for part in panels for k in ("lead","kicker","compact","focus","cite")):
        title.setdefault("pt",fit_title(title["text"],get(title_slot)))
        title["bold"]=True
    items=[title]
    for slot,item in zip(slots,panels):
        ensure("box" not in item and "slot" not in item,"panels use actual slots")
        kind=item["kind"]
        typ=layout["kinds"][str(slot)]
        ensure(typ in ("OBJECT","BODY") or (typ,kind) in
               (("PICTURE","image"),("PICTURE","paper_figure"),("TABLE","table"),("CHART","chart")),
               f"slot {slot} is {typ}, cannot fill with {kind}")
        if kind=="text" and (item.get("lead") or item.get("kicker") or item.get("cite") or item.get("guide_colors")):
            paragraphs(item,get(slot))
        elif kind!="text":
            ensure(not any(item.get(k) for k in ("cite","lead","kicker")),"place captions in a text panel")
            item["story_style"]="bind"
            if kind=="table" and (item.get("compact") or "focus" in item or item.get("heading_rows") or item.get("highlights")):
                item["story_style"]="table"
        if "accent" in s:item.setdefault("accent",s["accent"])
        items.append(dict(item,slot=slot))
    # Equal-height text slots on the same row share their first baseline.
    lines={}
    for part in items:
        if part.get("story_style")=="text":
            x,y,w,h=get(part["slot"])
            lines.setdefault((round(y,2),round(h,2)),[]).append(part)
    for row in lines.values():
        margin=min(p["top_pt"] for p in row)
        for part in row:part["top_pt"]=margin
    return items


def expand(plan,base):
    ensure(plan["mode"]=="build","keep original objects for edit jobs")
    enforce(plan,base)
    spec=inventory(base/plan["template"])
    layouts=shortlist(spec["layouts"],spec["size"])
    w,h=spec["size"]
    for i,page in enumerate(plan["pages"],1):
        if "talk" in page:
            from talk import arrange
            arrange(page,layouts)
            continue
        if "story" not in page: continue
        s=page.pop("story")
        if "panels" in s:
            ref=s.get("use_layout",[page.get("master",0),page.get("layout")])
            opt=next((x for x in layouts if [x["master"],x["layout"]]==ref),None)
            ensure(opt and opt["title_slots"] and not opt["subtitle_slots"],"choose content layout")
            ensure(not opt["caution"],"template slots overlap or exceed canvas, inspect and place items explicitly")
            page.update(master=ref[0],layout=ref[1])
            page["items"]=_panels(page,s,opt)
            continue
        options=[x for x in layouts if x["title_slots"] and not x["body_slots"] and not x["subtitle_slots"]]
        if "use_layout" in s:
            options=[x for x in options if [x["master"],x["layout"]]==s["use_layout"]]
        ensure(options,"choose an actual layout and explicit items for this template")
        layout=options[0]
        page.update(master=layout["master"],layout=layout["layout"])
        title=layout["title_slots"][0]
        tx,ty,tw,th=layout["boxes"][str(title)]
        left=max(.48,tx)
        width=w-2*left
        top=max(ty+th+.15,.215*h)
        bottom=h-.96
        height=bottom-top
        ensure(width>=8.5 and height>=3.7,"use explicit placement for this canvas")
        ink=s.get("ink","17334C")
        accent=s.get("accent","126B68")
        muted=s.get("muted","405870")
        items=[dict(kind="text",slot=title,text=s["title"],bold=True,pt=s.get("title_pt",29),
                    align="left",color=ink)]
        def text(x,y,bw,bh,value,pt,color,bold=False,align="left"):
            items.append(dict(kind="text",box=[x,y,bw,bh],text=value,pt=pt,color=color,
                              align=align,bold=bold))
        if "visual" in s:
            visual=s["visual"]
            ratio=s.get("fraction",.60)
            ensure(.36<=ratio<=.70,"unsafe split")
            vw=width*ratio
            items.append(dict(visual,box=[left,top,vw,height]))
            x=left+vw+.34
            bw=width-vw-.34
            text(x,top+.10,bw,.52,s["label"],16,accent,True)
            text(x,top+.82,bw,1.66,s["message"],s.get("size",23),ink,True)
            text(x,top+2.68,bw,height-2.72,s["detail"],s.get("detail_pt",17),muted)
        else:
            rows=s["steps"]
            ensure(2<=len(rows)<=4,"split or shorten this section")
            step=height/len(rows)
            for j,(term,meaning) in enumerate(rows):
                y=top+j*step
                text(left,y,width*.31,step-.10,term,s.get("size",22),accent,True)
                text(left+width*.33,y,width*.67,step-.10,meaning,s.get("detail_pt",20),ink)
        text(left,h-.72,width-1.55,.48,s["cite"],13,muted)
        text(w-left-1.45,h-.72,1.45,.48,f'{i:02d}   /   {plan["count"]:02d}',13,muted,False,"right")
        page["items"]=items
    return plan


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("brief",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    ensure(a.brief.parent.resolve()==a.out.parent.resolve() and not a.out.exists(),
           "write a fresh plan next to the brief so paths keep their meaning")
    save(a.out,expand(load(a.brief),a.brief.parent))
