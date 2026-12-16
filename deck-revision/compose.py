"""Optional, template-aware expansion of a compact brief. Only for unlocked body regions."""
from pathlib import Path
import argparse
from deck import inventory,load,save,ensure
from brief import shortlist,enforce


def expand(plan,base):
    ensure(plan["mode"]=="build","keep original objects for edit jobs")
    enforce(plan,base)
    spec=inventory(base/plan["template"])
    layouts=shortlist(spec["layouts"],spec["size"])
    w,h=spec["size"]
    for i,page in enumerate(plan["pages"],1):
        if "story" not in page: continue
        s=page.pop("story")
        if "panels" in s:
            ref=s.get("use_layout",[page.get("master",0),page.get("layout")])
            opt=next((x for x in layouts if [x["master"],x["layout"]]==ref),None)
            ensure(opt and opt["title_slots"] and not opt["subtitle_slots"],"choose content layout")
            ensure(not opt["caution"],"template slots overlap or exceed canvas, inspect and place items explicitly")
            slots=sorted(opt["body_slots"],key=lambda n:(opt["boxes"][str(n)][0],opt["boxes"][str(n)][1]))
            ensure(len(s["panels"])==len(slots)>0,"supply one panel per actual content slot")
            page.update(master=ref[0],layout=ref[1])
            items=[dict(kind="text",slot=opt["title_slots"][0],text=s["title"])]
            if "title_pt" in s:items[0]["pt"]=s["title_pt"]
            for slot,part in zip(slots,s["panels"]):
                item=dict(part) if isinstance(part,dict) else dict(kind="text",text=part)
                ensure("box" not in item and "slot" not in item,"panels use actual slots")
                ensure(opt["kinds"][str(slot)] in ("OBJECT","BODY") or
                       (opt["kinds"][str(slot)],item["kind"]) in (("PICTURE","image"),("PICTURE","paper_figure"),("TABLE","table"),("CHART","chart")),
                       "check typed placeholder before use")
                items.append(dict(item,slot=slot))
            page["items"]=items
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
