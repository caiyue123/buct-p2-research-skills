"""Propose real master/layout and slot IDs. Review a plan before making the deck."""
from pathlib import Path
from itertools import combinations
import argparse
import flow,slide_guard,arrange,theme,scene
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


def infer_titles(original):
    """Accept one dominant text box at the top or a repeated header style."""
    from collections import Counter
    width,height=original["size"]
    groups=[]
    for page in original["pages"]:
        rows=[]
        for s in page["shapes"]:
            if (s.get("placeholder") or kind(s)!="body" or not s.get("box")
                    or s.get("rotation") or s.get("equations")):continue
            x,y,w,h=s["box"]
            text=s.get("text","").strip()
            pt=s.get("base_pt",0)
            if (len(text)>=2 and len(text.splitlines())<=2 and 0<=y<=.16*height
                    and .05*height<=h<=.27*height and w>=.48*width and pt>=20):
                rows.append((s,(round(x,1),round(y,1),round(w,1),round(pt))))
        groups.append(rows)
    repeated=Counter(sig for rows in groups for _,sig in rows)
    for page,rows in zip(original["pages"],groups):
        if any(role(s) in TITLE and not s.get("empty_placeholder") for s in page["shapes"]):continue
        if len(rows)>1:
            # A subtitle can start near the top of the page. Accept a repeated earlier
            # header only when its frame is separate, has the same width and is larger.
            rows.sort(key=lambda pair:pair[0]["box"][1])
            top,sig=rows[0]
            x,y,w,h=top["box"]
            if (repeated[sig]>=2 and y<=.105*height and w>=.68*width and all(
                 sub["box"][1]>=y+h-.016 and abs(sub["box"][0]-x)<=.04*width and
                 sub["box"][2]<=w+.04*width and top["base_pt"]>=sub["base_pt"]*1.12
                 for sub,_ in rows[1:])):rows=rows[:1]
        if len(rows)!=1:continue
        s,sig=rows[0]
        other=max((a.get("base_pt",0) for a in page["shapes"] if a is not s and a.get("text","").strip()),default=0)
        if repeated[sig]>=2 or s["base_pt"]>=max(24,other+2):page["inferred_title"]=s["id"]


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
    if heads:mapping[str(heads[0]["id"])]=dict(slot=titles[0]["slot"],pt=flow.title_size(heads[0].get("text",""),titles[0]["box"]))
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
        elif role(selected)=="SUBTITLE":
            lines=shape.get("text","").splitlines() or [""]
            w,h=selected["box"][2:]
            pt=min(24,(w-.08)*68/max(1,max(map(flow.measure,lines))),h*72/(1.25*len(lines)))
            if pt<12:return
            dest.update(pt=int(pt),compact=True)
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


def propose(plan,base,*,export=False):
    if plan["mode"]=="build":
        for i,page in enumerate(plan["pages"],1):
            ensure("layout" in page and page.get("items") and page.get("notes"),f"page {i}: build needs layout, notes and items")
        return plan
    ensure(plan["mode"]=="transfer","build or transfer required")
    import inherited
    original=inventory(base/plan["start"],features=True,credits=True)
    infer_titles(original)
    import headers
    sections=headers.scan(original)
    series=headers.series(original)
    template=inventory(base/plan["template"])
    ensure(len(original["pages"])==len(plan["pages"])==plan["count"],"page count")
    pres=Presentation(base/plan["template"])
    import template_fields
    fields=template_fields.detect(pres) if export else {}
    first=int(pres._element.get("firstSlideNum","1"))
    for l in template["layouts"]:
        sample=pres.slides.add_slide(pres.slide_masters[l["master"]].slide_layouts[l["index"]])
        l["protected"]=slide_guard.protected(sample,pres.slide_width,pres.slide_height)
        l["profile"]=theme.profile(sample.slide_layout)
    if export:
        import backdrop
        backdrop.enrich(template,base/plan['template'],plan)
    pending=[]
    plan.pop("pending_pages",None)
    for i,(page,source) in enumerate(zip(plan["pages"],original["pages"]),1):
        try:
            context=dict(page)
            credits=inherited.choose(page,plan,source,context)
            if "map" in page:
                ensure({d['inherited']['ref'] for d in page['map'].values() if 'inherited' in d}=={x['ref'] for x in credits},
                       'manual map needs selected inherited credits, expand the automatic proposal first')
                ensure("layout" in page,f"page {i}: supply explicit layout with manual map")
                continue
            if "title_id" not in context and "inferred_title" in source:context["title_id"]=source["inferred_title"]
            if i==1 and plan["count"]>1:context.setdefault("role","cover")
            can_read=("title_id" not in page and not page.get('slots_only',plan.get('slots_only',False))
                      and page.get('adaptive',plan.get('adaptive',True)) and page.get('editorial',plan.get('editorial',True)))
            section=sections.get(i-1) if can_read and context.get('role')!='cover' else None
            if section:context['title_id']=section['title']
            elif can_read and context.get('role')!='cover' and i-1 in series:
                context['_title_series']=series[i-1]
            eligible=dict(template,layouts=[l for l in template['layouts'] if not l.get('vertical') or 'layout' in page])
            if (export and page.get('adaptive',plan.get('adaptive',True))
                and not page.get('slots_only',plan.get('slots_only'))
                and any(t.get('preview') for t in eligible['layouts'])):
                eligible['layouts']=[backdrop.use(context,t) for t in eligible['layouts']]
            options=[q for l in eligible["layouts"] if (q:=match(context,source,l,template["size"])) is not None]
            n=sum(not s.get("empty_placeholder") for s in source["shapes"])
            strict=page.get("slots_only",plan.get("slots_only",False))
            choice=None
            shapes=[dict(s) for s in source['shapes'] if not s.get('empty_placeholder')]
            heads=[s for s in shapes if (s["id"]==context["title_id"] if "title_id" in context else role(s) in TITLE)]
            body=[s for s in shapes if s not in heads]
            if context.get("title_id") is not None:ensure(len(heads)==1,"check title_id")
            for k in ("min_pt","table_min","source_min","title_min","restyle_tables","preserve_table_style","theme_emphasis","use_band","inline_emphasis","editorial","chart_min","preserve_chart_style","preserve_drawing_style","dense_chart","dual_lines","journal_tables","numeric_spacing"):
                if k in plan:context.setdefault(k,plan[k])
            # A dash pattern may already mean a forecast, subgroup or measurement.
            import re
            annotated=' '.join([source.get('notes',''),str(page.get('claim',''))]+[s.get('text','') for s in shapes])
            if re.search(r'虚线|实线|点线|点划线|\b(?:dotted|solid|dashed|dashes|dotted|dash-dot)\b',annotated,re.I):
                context['dual_lines']=False
            if not strict and len(heads)<=1 and page.get('adaptive',plan.get('adaptive',True)):
                if scene.eligible(body):
                    choice=scene.plan(context,shapes,heads[0] if heads else None,eligible)
                else:
                    if section and heads:
                        choice=headers.numbered(context,body,heads[0],eligible,original['size'],section)
                    if can_read and context.get('role')=='cover':
                        seq=headers.front(shapes,original['size'])
                        if seq:
                            choice=headers.cover(context,eligible,seq)
                            if choice:context['title_id']=seq[1]['id']
                    if not choice:choice=arrange.optimize(context,body,heads[0] if heads else None,eligible,original['size'])
            if not choice:
                if options and not credits and (strict or n<4):choice=max(options,key=lambda a:a[0])[1]
                elif strict:raise ValueError("no safe automatic slot match")
                else:choice=flow.reflow(context,source,eligible)
            if credits:inherited.attach(context,choice,credits,eligible)
            basis=choice["layout_basis"]
            basis["role"]=context.get("role","content")
            if "title_id" in context:
                basis.update(title_id=context["title_id"],title_source="explicit" if "title_id" in page else "inferred")
            page.update(choice)
            if export:
                used=next(t for t in eligible['layouts'] if t['master']==choice['master'] and t['index']==choice['layout'])
                if used.get('view'):
                    basis['empty_render']=used['view']
                    if (context.get('role')!='cover' and not any(k in context for k in ('layout','master','keep_clear'))
                        and not any(l.get('preview',{}).get('series') for l in template['layouts'])):
                        used['preview']['series']=True
                    template_fields.transferred(page,source,used,template,fields,i+first-1,plan)
                    backdrop.record(used,page,template['size'])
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
