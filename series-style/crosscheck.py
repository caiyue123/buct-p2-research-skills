"""Inspect the delivered diagrams against the raw files without using draft bindings."""
from pathlib import Path
from source_rules import term_rows,read_json,local
from series import tree,digest,view


def check_originals(src,root,pairs,case,notes):
    rows=list(term_rows(src/"terms.csv")) if (src/"terms.csv").is_file() else []
    from plain import index,infer
    from source_rules import Sources,source_role
    rules=Sources({"style":src/"style.json"} if (src/"style.json").is_file() else {})
    styles=rules.styles
    files=[Path(p["svg"]).name for p in pairs]
    if not files or len(set(files))!=len(files):
        raise ValueError("source check requires distinct original SVG filenames")
    if "diagrams" in case and all(isinstance(p,str) for p in case["diagrams"]):
        if sorted(files)!=sorted(Path(p).name for p in case["diagrams"]):
            raise ValueError("source diagram list differs from delivery")
    report={}
    palette={}
    hits=set()
    for pair in pairs:
        path=root/pair["svg"]
        name=path.stem
        raw,before=tree(src/path.name)
        final,after=tree(path)
        if any(k.startswith("local_") and k not in before for k in after):
            index(raw,before)
        _,suggested,_=infer(raw,styles,rules.flat)
        if view(raw)!=view(final):
            raise ValueError(name+": changed canvas")
        changed=[]
        labels=0
        cards=0
        def validate_text(node):
            nonlocal labels
            key=node.get("id")
            old="".join(node.itertext())
            if not key or key not in after:
                if key:
                    raise ValueError(f"{name}/{key}: missing label")
                notes.append(name+": inspect unindexed label "+old)
                return
            labels+=1
            desired=set()
            for a,b,scope,target,line in rows:
                if scope not in ("all","*",name,path.name) or target and key!=target:
                    continue
                if old==a or (not len(node) and local(node.tag)=="text" and old.strip(" \t\r\n")==a):
                    desired.add(b)
                    hits.add(line)
                elif old!=a and old.strip()==a:
                    notes.append(f"{name}/{key}: inspect special spacing in glossary row {line}")
            shown="".join(after[key].itertext())
            if desired:
                rendered={shown}
                if len(after[key]) and all(local(c.tag)=="tspan" for c in after[key]):
                    rendered.add(" ".join("".join(c.itertext()) for c in after[key]))
                if len(desired)!=1 or not desired & rendered:
                    raise ValueError(f"{name}/{key}: expected glossary {sorted(desired)}, got {shown!r}")
                changed.append(key)
            elif shown!=old and (not len(node) or not rows):
                raise ValueError(f"{name}/{key}: unexpected text change {old!r} to {shown!r}")
            role=suggested.get(key) or source_role(node,styles)
            if role and tag=="text":
                for prop,value in styles[role].items():
                    inline=dict(t.split(":",1) for t in after[key].get("style","").split(";") if ":" in t)
                    actual={**after[key].attrib,**{k.strip():v.strip() for k,v in inline.items()}}
                    if actual.get(prop)!=str(value):
                        raise ValueError(f"{name}/{key}: expected text style {prop}={value}")
        for node in raw.iter():
            tag=local(node.tag)
            key=node.get("id")
            if tag=="text" or (tag=="tspan" and key):
                validate_text(node)
            if node.get("marker-end") or node.get("marker-start"):
                if not key or key not in after or any(after[key].get(k)!=node.get(k) for k in
                      ("x1","y1","x2","y2","d","points","marker-start","marker-end","transform")):
                    raise ValueError(f"{name}/{key}: directed geometry changed")
            if tag!="g" or not any(local(ch.tag)=="text" for ch in node):
                continue
            plates=[ch for ch in node if local(ch.tag)=="rect"]
            if len(plates)!=1:
                continue
            plate=plates[0]
            ident=plate.get("id")
            if not ident or ident not in after:
                notes.append(f"{name}/{key}: inspect unindexed or missing card")
                continue
            roles=[r for r in ("panel","surface","card","box") if isinstance(styles.get(r),dict)]
            assigned=plate.get("data-role") or plate.get("class","")
            roles=[r for r in roles if r in assigned.split()] if assigned else roles
            if len(roles)!=1:
                continue
            cards+=1
            if "fill" not in styles[roles[0]]:
                colors=palette.setdefault(roles[0],{})
                colors.setdefault(after[ident].get("fill"),[]).append(name+"/"+ident)
            for k,v in styles[roles[0]].items():
                if after[ident].get(k)!=str(v):
                    message=f"{name}/{ident}: verify {roles[0]} {k} against style.json"
                    if assigned:
                        raise ValueError(message)
                    notes.append(message+" or confirm intentional exception")
                    break
        report[name]=dict(source=digest(src/path.name),labels=labels,card_checks=cards,glossary=changed)
    for role,colors in palette.items():
        if len(colors)>1:
            notes.append(f"inspect different fills for {role}: {colors}")
    for _,_,scope,ident,line in rows:
        if line not in hits and (ident or scope not in ("all","*")):
            raise ValueError(f"unmatched targeted glossary row {line}")
    return report
