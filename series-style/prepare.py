"""Build a draft from explicit SVG semantics, plus human-readable model briefs and an inventory."""
import argparse
from copy import deepcopy
from collections import Counter
import json
import os
from pathlib import Path
import re
import series
from plain import index,infer
from source_rules import Sources,local,source_role,box,surface_hints


def profile(root):
    return dict(viewBox=series.view(root),objects=[
        dict(tag=local(e.tag),attr=e.attrib,text="".join(e.itertext()) if local(e.tag)=="text" else "")
        for e in root.iter() if local(e.tag) in {"g","rect","text","path","line","circle","ellipse","use","polyline"}])


def draft(src,work,paths):
    src,work=Path(src).resolve(),Path(work).resolve()
    if work.exists() and any(work.iterdir()):
        raise ValueError("use a fresh work directory")
    work.mkdir(exist_ok=True,parents=True)
    def rel(p):
        return Path(os.path.relpath(p,work)).as_posix()
    if not paths:
        raise ValueError("supply diagram filenames explicitly, excluding icons and reference examples")
    chosen=[(src/p).resolve() for p in paths]
    if len(chosen)<2 or len({p.stem.casefold() for p in chosen})!=len(chosen):
        raise ValueError("select at least two diagrams with distinct names")
    data={p:series.tree(p) for p in chosen}
    files={p.stem:p for p in [src/"style.json",src/"assets_map.json",src/"terms.csv"] if p.is_file()}
    rules=Sources(files)
    auto={}
    for p,(root,idx) in data.items():
        need=rules.flat or any(not n.get("id") and (local(n.tag)=="text" or n.get("marker-end")
            or n.get("marker-start") or n.get("data-stage") or n.get("data-node") or source_role(n,rules.styles)) for n in root.iter())
        auto[p]=index(root,idx) if need else []
    series.save(work/"inventory.json",{p.name:profile(root) for p,(root,idx) in data.items()})
    hints=surface_hints([(p.stem,idx) for p,(_,idx) in data.items()],rules.styles)
    plan=dict(basis="original SVG objects and input requirements",preview=True,
              inputs={k:rel(p) for k,p in files.items()},source_sha256=rules.hashes,
              styles=rules.styles,figures=[],assets={},terms={})
    if rules.stages:
        plan["stage_assets"]={}
        for stage,value in rules.stages.items():
            path=rules.asset_path(value)
            if path.stem in plan["assets"] and plan["assets"][path.stem]!=rel(path):
                raise ValueError("conflicting asset basenames in the stage table")
            plan["assets"][path.stem]=rel(path)
            plan["stage_assets"][stage]=path.stem
    uncertain=[]
    if not rules.styles:
        uncertain.append("Bind confirmed visual roles from the reference before applying.")
    briefs={}
    for p,(root,idx) in data.items():
        name=p.stem
        if not re.fullmatch(r"[\w-]+",name):
            raise ValueError("use a simple output stem for the working copy")
        f=dict(name=name,source=rel(p),roles={},nodes=[],edges=[],slots={},terms={},
               ink_frames={},edge_checks={},separate=[])
        plan["figures"].append(f)
        grouped,suggested,warnings=infer(root,rules.styles,rules.flat)
        if auto[p]:
            f["index_missing"]=True
        uncertain.extend(name+": "+m for m in warnings)
        if rules.flat:
            uncertain.append(name+": check flat style bindings, node count, exceptions and marker colours")
        for node in root.iter():
            key=node.get("id")
            if key is None:continue
            role=suggested.get(key) or source_role(node,rules.styles)
            hint=hints.get(name,{}).get(key)
            if hint:
                role=hint["role"]
                uncertain.append(f"{name}/{key}: "+(f"check proposed {role}" if role else "assign surface role or keep_surface")
                                 +f" against {hint['peers']}")
            if role in rules.styles:
                f["roles"].setdefault(role,[]).append(key)
            if node.get("data-node") or (local(node.tag)=="g" and re.fullmatch(r"node[-_]?\d+",key)) or (key in grouped and (rules.flat or auto[p])):
                f["nodes"].append(key)
            if node.get("data-frame"):
                f["ink_frames"][key]=box(node.get("data-frame"))
            if node.get("marker-end") or node.get("marker-start") or role=="edge":
                f["edges"].append(key)
                if node.get("marker-end") and not node.get("marker-start") and not node.get("transform"):
                    pts=series.endpoints(node)
                    if pts:
                        f["edge_checks"][key]=dict(start=pts[0],end=pts[1],tolerance=0)
        for key,new in rules.expected_terms(f,root).items():
            old=idx[key].text
            binding=next((k for k,v in plan["terms"].items() if v=={"from":[old],"to":new}),None)
            code=binding or "term"+str(len(plan["terms"])+1)
            plan["terms"][code]={"from":[old],"to":new}
            f["terms"][key]=code
        for key,ref in rules.slot_names(f,idx).items():
            if key not in idx:
                raise ValueError(f"{name}: missing slot {key}")
            path=rules.asset_path(ref)
            if path.stem in plan["assets"] and plan["assets"][path.stem]!=rel(path):
                raise ValueError("two assets have the same stem; assign distinct keys manually")
            plan["assets"][path.stem]=rel(path)
            bounds=box(idx[key].get("data-box"))
            if not bounds:
                uncertain.append(f"{name}: enter approved local box for slot {key}")
            f["slots"][key]=dict(asset=path.stem,box=bounds)
            if rules.stages:
                stage=idx[key].get("data-stage")
                if stage not in rules.stages:
                    raise ValueError(f"{name}: confirm the original stage for {key}")
                f.setdefault("stages",{})[key]=stage
        f["expected_assets"]={k:v["asset"] for k,v in f["slots"].items()}
        for key in f["nodes"]:
            inside=[n.get("id") for n in idx[key].iter() if n.get("id") in f["ink_frames"] or n.get("id") in f["slots"]]
            f["separate"].extend([[a,b] for i,a in enumerate(inside) for b in inside[i+1:]])
        if not f["roles"] or not f["nodes"]:
            uncertain.append(f"{name}: inventory needs manual role or node assignment")
        labels=[]
        for n in root.iter():
            if local(n.tag)=="text":
                k=n.get("id")
                label=deepcopy(n)
                for part in label.iter():
                    code=f["terms"].get(part.get("id"))
                    if code:
                        part.text=plan["terms"][code]["to"]
                labels.append([k,"".join(label.itertext())])
                if k and n.get("text-anchor")=="start" and not len(n) and re.search("[₀-₉]",label.text or ""):
                    f.setdefault("isolate_subscripts",[]).append(k)
        if len(f["edges"])!=len(f["edge_checks"]):
            uncertain.append(f"{name}: check complex connectors visually, keep their SVG paths")
        if f["edges"] and not rules.flat and any(idx[k].get("marker-end") for k in f["edges"]):
            f["sync_matching_tips"]=True
        briefs[name]=dict(canvas=series.view(root),node_ids=f["nodes"],directed_lines=f["edge_checks"],
                          surface_matches=hints.get(name,{}),term_matches=rules.matches[name],
                          icons=f["slots"],text_verbatim=labels,roles=f["roles"],style=rules.styles)
        lines=[f"编辑原图 {name}。保持画布 {series.view(root)[2:]}、位置和科学关系。下列对象名、坐标和素材文件名不印在图上。"]
        text_by_id=dict(labels)
        grouped=set()
        for key in f["nodes"]:
            ids=[n.get("id") for n in idx[key].iter() if n.get("id")]
            words=[text_by_id[i] for i in ids if i in text_by_id]
            grouped.update(ids)
            images=[Path(plan["assets"][f["slots"][i]["asset"]]).name for i in ids if i in f["slots"]]
            lines.append(f"{key} {idx[key].get('transform','')}　素材 {images or '沿用原图'}　逐行文字 {words}")
        lines.extend(f"其他文字 {word!r}" for k,word in labels if k not in grouped)
        lines.extend(f"{k} 从 {v['start']} 指向 {v['end']}" for k,v in f["edge_checks"].items())
        lines.append(f"保留全部 {len(f['edges'])} 条连线及方向。依据同一参考图和样式表统一字体、笔画与颜色。")
        lines.append("样式要求 "+json.dumps(rules.styles,ensure_ascii=False))
        (work/(name+".txt")).write_text("\n".join(lines)+"\n",encoding="utf8")
    for f in plan["figures"]:
        counts=Counter(f["expected_assets"].values())
        f["counts"]={name:counts[name] for name in plan["assets"]}
    if not rules.stages and not rules.by_figure and any(n.get("data-stage") for root,_ in data.values() for n in root.iter()):
        uncertain.append("No supplied mapping. Keep original drawings unless a replacement is explicitly requested.")
    unused=[row[-1] for row in rules.rows if row[-1] not in rules.hits]
    if unused:
        uncertain.append(f"Check unused glossary rows {unused} against scope and mixed text.")
    series.save(work/"plan.json",plan)
    series.save(work/"briefs.json",dict(review=uncertain,figures=briefs,style_metadata=rules.metadata))
    return plan,uncertain


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input",type=Path)
    ap.add_argument("work",type=Path)
    ap.add_argument("diagrams",nargs="+")
    args=ap.parse_args()
    plan,notes=draft(args.input,args.work,args.diagrams)
    print(json.dumps({"diagrams":len(plan["figures"]),"review":notes},ensure_ascii=False))
