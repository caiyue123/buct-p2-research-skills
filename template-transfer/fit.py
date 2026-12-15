"""Reconcile transferred objects and check layout occupancy in the delivered file."""
import argparse
from pathlib import Path
from itertools import combinations
import native,flow
from deck import inventory,load,save,ensure,sha


def check(start,folder):
    old=inventory(start)
    final=folder/"presentation.pptx"
    new=inventory(final)
    audit=load(folder/"audit.json")
    ensure(audit["output_sha256"]==sha(final) and audit["input_sha256"]==sha(start),"stale file")
    ensure(len(old["pages"])==len(new["pages"])==len(audit["changes"]),"incomplete deck")
    result=[]
    for i,(src,page,record) in enumerate(zip(old["pages"],new["pages"],audit["changes"]),1):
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
            if min(w,h)<=0 or min(x,y)<-.01 or x+w>new["size"][0]+.01 or y+h>new["size"][1]+.01:
                issues.append([b["id"],"outside page or invalid extent"])
            if b.get("image") and a["box"] and h and a["box"][3] and abs(w/h-a["box"][2]/a["box"][3])>.01:
                issues.append([b["id"],"aspect changed, inspect source stretch"])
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
                b=after[tid]["box"]
                if b is None:continue
                b=flow.bounds(b,after[tid].get("rotation",0))
                width,height=[max(0,min(zone[j]+zone[j+2],b[j]+b[j+2])-max(zone[j],b[j])) for j in range(2)]
                if width*height>.001:
                    issues.append([tid,"protected template region",keep["name"],round(width*height,3)])
        for left,right in combinations(targets,2):
            a,b=after[left]["box"],after[right]["box"]
            if not a or not b:
                continue
            a=flow.bounds(a,after[left].get("rotation",0))
            b=flow.bounds(b,after[right].get("rotation",0))
            w,h=[max(0,min(a[j]+a[j+2],b[j]+b[j+2])-max(a[j],b[j])) for j in range(2)]
            if w*h>.005:
                issues.append([left,right,"inspect overlap (square inches)",round(w*h,3)])
        if src["notes"]!=page["notes"] or src["hidden"]!=page["hidden"]:
            issues.append(["notes or visibility changed"])
        result.append(dict(page=i,layout=page["layout"],mapped=len(targets),review=issues))
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("start","folder","report"):
        p.add_argument(k,type=Path)
    a=p.parse_args()
    save(a.report,check(a.start,a.folder))
