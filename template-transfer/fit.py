"""Reconcile transferred objects and check layout occupancy in the delivered file."""
import argparse
from pathlib import Path
from itertools import combinations
import native,flow,scene
from deck import inventory,load,save,ensure,sha


def check(start,folder):
    old=inventory(start,credits=True)
    final=folder/"presentation.pptx"
    new=inventory(final)
    audit=load(folder/"audit.json")
    ensure(audit["output_sha256"]==sha(final) and audit["input_sha256"]==sha(start),"stale file")
    ensure(len(old["pages"])==len(new["pages"])==len(audit["changes"]),"incomplete deck")
    result=[]
    office=load(folder/'office.json')['pages'] if (folder/'office.json').exists() else []
    ink={}
    actual_deck=None
    if not office and (folder/'presentation.pdf').is_file():
        import reading
        try:
            for n,(w,h,parts) in enumerate(reading.read_pdf(folder/'presentation.pdf'),1):ink[n]=parts
        except Exception:ink={}
    for i,(src,page,record) in enumerate(zip(old["pages"],new["pages"],audit["changes"]),1):
        import inherited
        inherited.include(src,{str(m['source_id']):m['destination'] for m in record['changes']})
        before={s["id"]:s for s in src["shapes"]}
        after={s["id"]:s for s in page["shapes"]}
        targets=[]
        issues=[]
        needed={k for k,s in before.items() if not s.get("empty_placeholder")}
        seen=[m["source_id"] for m in record["changes"]]
        ensure(len(seen)==len(set(seen)) and set(seen)==needed,"incomplete or duplicate source mapping")
        ensure(page["layout"]==audit["slides"][i-1]["layout"],"layout differs from tracked transfer")
        for m in record["changes"]:
            a,b=before[m["source_id"]],after[m["target_id"]]
            targets.append(b["id"])
            left_fields,right_fields=native.content(a),native.content(b)
            for key in sorted(set(left_fields)|set(right_fields)):
                if left_fields.get(key)!=right_fields.get(key):
                    issues.append([b["id"],key+" changed"])
            if "slot" in m["destination"] and ("chart" in b or "table" in b or "image" in b or "slot" in b):
                if b.get("slot")!=int(m["destination"]["slot"]):
                    issues.append([b["id"],"target placeholder binding missing"])
            if not b["box"]:
                issues.append([b["id"],"missing geometry"])
                continue
            x,y,w,h=flow.bounds(b["box"],b.get("rotation",0))
            line=a['type'].startswith('LINE') and b['type'].startswith('LINE') and max(w,h)>0
            if min(w,h)<0 or min(w,h)==0 and not line or min(x,y)<-.01 or x+w>new["size"][0]+.01 or y+h>new["size"][1]+.01:
                issues.append([b["id"],"outside page or invalid extent"])
            if b.get("image") and a["box"] and h and a["box"][3] and abs(w/h-a["box"][2]/a["box"][3])>.01:
                issues.append([b["id"],"aspect changed, inspect source stretch"])
        field=record.get('number_field')
        if field:
            import template_fields
            from pptx import Presentation
            if actual_deck is None:actual_deck=Presentation(final)
            number=after[field['id']]
            ph=next(v for v in actual_deck.slides[i-1].shapes if v.shape_id==field['id'])
            first=int(actual_deck._element.get('firstSlideNum','1'))
            ensure(template_fields.is_number(ph) and number.get('text')==field.get('text')==str(i+first-1) and
                   number.get('slot')==field['slot'] and number['box']==field['box'],'invalid template number')
            targets.append(field['id'])
        ensure(len(set(targets))==len(targets),"overwritten target")
        for k,s in after.items():
            if k not in targets and (s.get("text","").strip() or any(x in s for x in ("table","chart","image"))):
                issues.append([k,"unexpected unmapped content"])
            if "table" in s and s["box"]:
                if any(abs(a-b)>.001 for a,b in zip(s["grid_size"],s["box"][2:])):
                    issues.append([k,"grid differs from table bounds"])
        # Keep the template's explicit exclusions, including master objects invisible to slide.shapes.
        for keep in record.get("keep_clear",[]):
            zone=keep["box"]
            ensure(len(zone)==4 and min(zone[2:])>0,"bad protected region")
            for tid in targets:
                if field and tid==field['id'] and keep.get('band'):continue
                b=after[tid]["box"]
                if b is None:continue
                b=flow.bounds(b,after[tid].get("rotation",0))
                width,height=[max(0,min(zone[j]+zone[j+2],b[j]+b[j+2])-max(zone[j],b[j])) for j in range(2)]
                if width*height>.001:
                    issues.append([tid,"protected template region",keep["name"],round(width*height,3)])
        overlays=[]
        order={m['target_id']:m['source_id'] for m in record['changes'] if 'scene_scale' in m['destination']}
        actual={r['id']:r.get('bounds') for r in office[i-1]['text']} if i<=len(office) else {}
        inherited_text=[]
        def ink_clear(a,b):
            # Only classify pre-existing text-box padding as such, never a new intersection.
            if not (a in order and b in order):return False
            x,y=before[order[a]],before[order[b]]
            if not x.get('text','').strip() or not y.get('text','').strip():return False
            if x.get('rotation') or y.get('rotation') or flow.overlap(x['box'],y['box'])<.0001:return False
            if any('geometry' in s or 'equations' in s or 'children' in s for s in (x,y)):return False
            if actual.get(a) and actual.get(b):
                return flow.overlap(actual[a],actual[b])<.01
            if i not in ink:return False
            groups=[]
            from deck import norm
            for k in (a,b):
                text=norm(after[k]['text'])
                frame=[v*72 for v in after[k]['box']]
                hits=[(t,r) for t,r,*_ in ink[i] if norm(t) in text and flow.overlap(frame,r)>.7*r[2]*r[3]]
                if not hits or norm(''.join(t for t,r in hits))!=text:return False
                groups.append([r for t,r in hits])
            return all(flow.overlap(a1,b1)<.01 for a1 in groups[0] for b1 in groups[1])
        for left,right in combinations(targets,2):
            a,b=after[left]["box"],after[right]["box"]
            if not a or not b:
                continue
            a=flow.bounds(a,after[left].get("rotation",0))
            b=flow.bounds(b,after[right].get("rotation",0))
            w,h=[max(0,min(a[j]+a[j+2],b[j]+b[j+2])-max(a[j],b[j])) for j in range(2)]
            if w*h>.005:
                if left in order and right in order and scene.keep_overlay(before,after,order,left,right,w*h):
                    overlays.append([left,right,round(w*h,4)])
                elif ink_clear(left,right):
                    inherited_text.append([left,right,round(w*h,4),'PowerPoint' if actual.get(left) and actual.get(right) else 'Poppler'])
                else:issues.append([left,right,"inspect overlap (square inches)",round(w*h,3)])
        if src["notes"]!=page["notes"] or src["hidden"]!=page["hidden"]:
            issues.append(["notes or visibility changed"])
        result.append(dict(page=i,layout=page["layout"],mapped=len(targets),review=issues,source_overlays=overlays,
                           inherited_padding=inherited_text))
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("start","folder","report"):
        p.add_argument(k,type=Path)
    a=p.parse_args()
    save(a.report,check(a.start,a.folder))
