"""Read a real case and build an editable skeleton. No inferred scientific answers."""
import argparse
from pathlib import Path
from workorder import normalized,schedule
from deck import inventory, load, save, sha, ensure, extract


def read_field(order, names, required=True):
    values=[order[k] for k in names if k in order]
    ensure(not required or values, "confirm work order field "+names[0])
    if values:
        ensure(all(v==values[0] for v in values), "inconsistent "+names[0])
        return values[0]


def parse(order):
    order=normalized(order)
    mode=read_field(order,("mode","task_mode"))
    ensure(mode in ("build","edit","notes","transfer"),"map this mode explicitly before execution")
    n=read_field(order,("count","slide_count","total_slides"))
    seconds=read_field(order,("seconds","total_seconds","duration_seconds"),False)
    if "duration_minutes" in order:
        minutes=order["duration_minutes"]
        ensure(type(minutes) in (int,float) and minutes>0 and int(minutes*60)==minutes*60,"confirm duration")
        ensure(seconds is None or seconds==minutes*60,"inconsistent duration units")
        seconds=int(minutes*60)
    audience=read_field(order,("audience","target_audience"))
    ensure(type(n)==int and n>0 and type(seconds)==int and seconds>=n,"invalid count or duration")
    ensure(isinstance(audience,str) and audience.strip(),"missing audience")
    roles=order.get("roles")
    if roles is not None:
        ensure(isinstance(roles,list) and len(roles)==n,"page role count")
    if "required_layouts" in order:
        ensure('required_layout' not in order and isinstance(order['required_layouts'],list) and
               len(order['required_layouts'])==n,"use one layout rule or one entry per slide")
    if mode=='transfer':
        ensure(not any(k in order for k in ('required_targets','allowed_targets','allowed_objects',
                   'allowed_pages','required_notes_pages','notes_only') if order.get(k) is not None),
               "full transfer with partial locks needs explicit handling")
    return mode,n,seconds,audience

def layout_rule(order,i):
    return order['required_layouts'][i] if "required_layouts" in order else order.get("required_layout")


def shortlist(layouts,size=None):
    rows=[]
    for layout in layouts:
        slots=[p for p in layout["slots"] if p.get("box") and
               not p.get("placeholder","").startswith(("DATE","FOOTER","SLIDE_NUMBER","HEADER"))]
        titles=[p for p in slots if p.get("placeholder","").startswith(("TITLE ","CENTER_TITLE "))]
        subtitles=[p for p in slots if p.get("placeholder","").startswith("SUBTITLE ")]
        body=[p for p in slots if p not in titles and p not in subtitles]
        caution=[]
        for i,a in enumerate(slots):
            x,y,w,h=a["box"]
            if size and (x<-.015 or y<-.015 or x+w>size[0]+.015 or y+h>size[1]+.015):
                caution.append(["bounds",a["slot"]])
            for b in slots[:i]:
                l,t,u,v=b["box"]
                inter=max(0,min(x+w,l+u)-max(x,l))*max(0,min(y+h,t+v)-max(y,t))
                if inter>.01 and inter>.08*min(w*h,u*v):caution.append(["overlap",b["slot"],a["slot"]])
        rows.append(dict(master=layout["master"],layout=layout["index"],name=layout["name"],caution=caution,
            title_slots=[p["slot"] for p in titles],body_slots=[p["slot"] for p in body],
            subtitle_slots=[p["slot"] for p in subtitles],
            kinds={str(p["slot"]):p.get("placeholder","").split(" ")[0] for p in slots},
            boxes={str(p["slot"]):p["box"] for p in slots}))
    return rows


def choose(layouts,role="",required=None):
    if required is not None:
        found=[a for a in layouts if required in (a["name"],[a["master"],a["layout"]])]
        ensure(len(found)==1,"confirm layout name or [master,layout]")
        return found[0]
    candidates=[a for a in layouts if a["title_slots"] and a["body_slots"] and not a["subtitle_slots"] and not a["caution"]]
    if not candidates:return None
    dual=any(s in role.lower() for s in ("比较","对照","对比","compare","comparison","versus"))
    def score(layout):
        slots=layout["body_slots"]
        boxes=[layout["boxes"][str(s)] for s in slots]
        regular=all(layout["kinds"][str(s)] in ("BODY","OBJECT") for s in slots)
        return (regular,len(slots)==(2 if dual else 1),min(w*h for x,y,w,h in boxes))
    return max(candidates,key=score)


def bind(path):
    return dict(file=str(path.resolve()),sha256=sha(path))


def prepare(case_path,order_path,template,out,start=None,material=None,papers=()):
    case=load(case_path)
    order=normalized(load(order_path))
    mode,n,seconds,audience=parse(order)
    ensure(case["case_id"] and case["output_contract"],"read the actual case contract")
    ensure(order.get("case_id",case["case_id"])==case["case_id"],"wrong work order")
    ensure((mode=="build")== (start is None),"check starting deck and mode")
    template_info=inventory(template)
    layouts=shortlist(template_info["layouts"],template_info["size"])
    original=inventory(start) if start else None
    if original:
        ensure(len(original["pages"])==n,"starting slide count differs")
    inputs=dict(case=bind(case_path),order=bind(order_path),template=bind(template))
    if start: inputs["start"]=bind(start)
    if material: inputs["material"]=bind(material)
    for i,path in enumerate(papers,1):
        inputs[f"paper{i}"]=bind(path)
    plan=dict(case_id=case["case_id"],mode="edit" if mode=="notes" else mode,count=n,
              seconds=seconds,audience=audience,template=inputs["template"]["file"],
              pages=[],bound_inputs=inputs)
    if start: plan["start"]=inputs["start"]["file"]
    timing=schedule(order,n,seconds)
    for i in range(n):
        page=dict(claim="",sources=[],seconds=timing["seconds"][i])
        if order.get("roles"): page["role"]=order["roles"][i]
        if start and mode!='transfer':
            page["edits"]=[]
        else:
            choice=choose(layouts,str(page.get("role","")),layout_rule(order,i))
            if choice:
                page.update(master=choice["master"],layout=choice["layout"])
            if mode=='transfer':page['map']={}
            else:page.update(items=[],notes="")
        plan["pages"].append(page)
    out.mkdir(parents=True,exist_ok=False)
    save(out/"plan.json",plan)
    save(out/"inventory.json",dict(size=template_info["size"],layouts=layouts,pages=original["pages"] if original else [],
         workorder=order,contract=case["output_contract"],material=load(material) if material else None))
    for i,path in enumerate(papers,1):
        save(out/f"paper{i}-pages.json",extract(path))
    return plan


def enforce(plan,base):
    refs=plan.get("bound_inputs")
    if refs is None: return
    for item in refs.values():
        ensure(sha(base/item["file"])==item["sha256"],"bound input changed: "+Path(item["file"]).name)
    case=load(base/refs["case"]["file"])
    order=normalized(load(base/refs["order"]["file"]))
    mode,n,seconds,audience=parse(order)
    ensure((case["case_id"],n,seconds,audience)==tuple(plan[k] for k in ("case_id","count","seconds","audience")),
           "case, count, duration or audience differs from work order")
    ensure(plan["mode"]==("edit" if mode=="notes" else mode),"changed task mode")
    for key in ("template","start"):
        if key in refs:
            ensure((base/plan[key]).resolve()==(base/refs[key]["file"]).resolve(),"changed "+key)
    ensure(len(plan["pages"])==n,"verify the number of planned slides")
    timing=schedule(order,n,seconds)
    if timing["source"]=="slide_seconds":
        ensure([p["seconds"] for p in plan["pages"]]==timing["seconds"],"per-slide seconds differ from work order")
    layouts=None
    for i,page in enumerate(plan["pages"],1):
        required=layout_rule(order,i-1)
        if mode in ("build","transfer") and required is not None:
            if layouts is None:layouts=shortlist(inventory(base/refs["template"]["file"])["layouts"])
            lock=choose(layouts,required=required)
            ensure([page.get("master",0),page.get("layout")]==[lock["master"],lock["layout"]],"wrong required layout")
        if order.get("roles"):
            ensure(page.get("role")==order["roles"][i-1],"wrong page role")
        edits=page.get("edits",[])
        if mode=="transfer":
            ensure(isinstance(page.get('map'),dict) and page['map'] and
                   not any(k in page for k in ('talk','story','items','edits','notes')),
                   "transfer requires an explicit object map. Keep original speaker notes and content.")
        if mode=="notes" or order.get("notes_only") is True:
            ensure(not edits,"notes-only mode forbids visual edits")
        if mode!="build" and "notes" in page and "notes_pages" in order:
            ensure(i in order["notes_pages"],"notes outside authorized pages")
        if mode!="build" and "allowed_pages" in order and (edits or "notes" in page):
            ensure(i in order["allowed_pages"],"page outside authorized range")
        if mode!="build" and "allowed_objects" in order:
            allowed=order["allowed_objects"].get(str(i),[])
            ensure(all(op["id"] in allowed for op in edits),"object outside authorized range")
    if mode!="build":
        from workorder import targets
        targets(order,plan["pages"])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("case","order","template","out"): parser.add_argument(name,type=Path)
    for name in ("start","material"): parser.add_argument("--"+name,type=Path)
    parser.add_argument("--paper",type=Path,action="append",default=[])
    a=parser.parse_args()
    p=prepare(a.case,a.order,a.template,a.out,a.start,a.material,a.paper)
    print(p["mode"],p["count"],p["seconds"],"inspect inventory and complete plan.json before make")
