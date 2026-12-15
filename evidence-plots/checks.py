import csv
import math
import statistics
from pathlib import Path
from scipy.stats import t
from cohort import cohort,get,sha

def review_pdf(page,minimum=5.0):
    """Screen actual text boxes in the exported page, using points at final size."""
    lines=[]
    hits=[]
    sizes=[]
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines",[]):
            spans=[a for a in line["spans"] if a["text"].strip()]
            if not spans:continue
            sizes.extend(a["size"] for a in spans)
            label="".join(a["text"] for a in spans)
            x,y,r,b=line["bbox"]
            if x<-.25 or y<-.25 or r>page.rect.width+.25 or b>page.rect.height+.25:
                hits.append(["edge",label])
            for other,u,v,w,h in lines:
                intersection=max(0,min(w,r)-max(u,x))*max(0,min(h,b)-max(v,y))
                small=min((w-u)*(h-v),(r-x)*(b-y))
                if small>0 and intersection/small>.20:
                    hits.append(["overlap",label,other,round(intersection/small,3)])
            lines.append((label,x,y,r,b))
    if not sizes:hits.append(["no extractable text"])
    elif min(sizes)<minimum-.01:hits.append(["small",round(min(sizes),2)])
    return dict(lines=len(lines),min_pt=round(min(sizes),3) if sizes else None,issues=hits)


def reconcile(d,kind,records,error=None):
    """Independent readback from exported mark rows using sample statistics."""
    seen=[]
    counts={}
    for index,group in enumerate(d["order"]):
        obs={r["record"]:r for r in d["rows"] if r["group"]==group}
        items=[r for r in records if r["group"]==group]
        counts[group]=len(obs)
        if kind=="interval":
            if len(items)!=1:
                raise ValueError("missing or repeated interval")
            row=items[0]
            if float(row["x"])!=index or (error and row["layer"]!="mean_"+error):
                raise ValueError("interval category or type mismatch")
            keys=[int(x) for x in row["source_records"].split(",")]
            if sorted(keys)!=sorted(obs):
                raise ValueError("interval record mismatch")
            y=[v["y"] for v in obs.values()]
            center=statistics.mean(y)
            half=statistics.stdev(y)
            if row["layer"]=="mean_ci95":
                half*=float(t.ppf(.975,len(y)-1))/math.sqrt(len(y))
            elif row["layer"]=="mean_se":
                half/=math.sqrt(len(y))
            elif row["layer"]!="mean_sd":
                raise ValueError("unrecognized interval type")
            for key,wanted in (("y",center),("low",center-half),("high",center+half)):
                if not math.isclose(float(row[key]),wanted,abs_tol=1e-10,rel_tol=1e-10):
                    raise ValueError("interval value mismatch: "+key)
            seen.extend(keys)
        else:
            if kind=="distribution" and sum(row["layer"]=="median_iqr" for row in items)!=1:
                raise ValueError("missing or duplicate group quartiles")
            for row in items:
                if row["layer"]=="median_iqr" and kind=="distribution":
                    if float(row["x"])!=index+.22:
                        raise ValueError("quartile position mismatch")
                    y=sorted(r["y"] for r in obs.values())
                    q=statistics.quantiles(y,n=4,method="inclusive") if len(y)>1 else y*3
                    if not all(math.isclose(float(row[k]),v,abs_tol=1e-10) for k,v in zip(["low","y","high"],q)):
                        raise ValueError("quartiles mismatch")
                    continue
                i=int(row["source_records"])
                if kind=="distribution" and not abs(float(row["x"])-index)<=.16:
                    raise ValueError("point outside category")
                if i not in obs or float(row["y"])!=obs[i]["y"] or row["layer"]!=kind:
                    raise ValueError("mark source mismatch")
                if kind in ("scatter","trend") and float(row["x"])!=obs[i]["x"]:
                    raise ValueError("x mismatch")
                seen.append(i)
    if sorted(seen)!=sorted(r["record"] for r in d["rows"]) or len(records)!=(
            len(counts) if kind=="interval" else len(seen)+len(counts)*(kind=="distribution")):
        raise ValueError("unexpected mark count")
    return counts


def read_csv(path):
    with path.open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def caption_facts(c,d,kind):
    """Rebuild the quantitative part of a caption from the cohort, even after a data refresh."""
    from collections import Counter
    log=d["log"]
    rows=d["rows"]
    pieces=[f"Included {len(rows)} of {log['n_input']} records."]
    if c.get("group"):
        pieces.append("Samples: "+", ".join(f"{r['group']} (n={r['n']})" for r in d["summary"])+".")
    if log["excluded"]:
        flags=Counter(x for xs in log["excluded"] for x in xs["reasons"])
        pieces.append("Exclusion flags: "+", ".join(f"{r} ({n})" for r,n in flags.items())+".")
    if kind=="trend":
        points=sorted((g["group"],g["x"]) for g in log["gaps"])
        if points and len(points)<=8:
            unit=" "+c["x_unit"] if c["x_unit"]!="1" else ""
            pieces.append("Recorded gaps at "+", ".join(f"{g} {x:g}{unit}" for g,x in points)+".")
    elif kind=="interval":
        pieces.append("Group means: "+", ".join(f"{r['group']} {r['mean']:.5g}" for r in d["summary"])+".")
        if c["plot"].get("error","ci95")=="ci95":
            pieces.append("These intervals do not test pairwise differences.")
    elif kind=="scatter":
        freq=Counter((r["group"],r["x"],r["y"]) for r in rows)
        if max(freq.values())>1:
            pieces.append(f"{len(freq)} distinct within-group positions, up to {max(freq.values())} observations per position.")
        by_x=Counter(r["x"] for r in rows)
        if 2<=len(by_x)<=30 and not c.get("group") and len(rows)>len(by_x):
            pieces.append("Sample sizes by x level: "+", ".join(f"{x:g} (n={by_x[x]})" for x in sorted(by_x))+".")
            if len(set(by_x.values()))>1:
                pieces.append("Unequal sampling affects absolute counts.")
    return " ".join(pieces)


def verify(out,base=None):
    """Cross-check the saved observations, statistics, and figure bundle against one another."""
    from collections import Counter
    from bisect import bisect_right
    out=Path(out)
    c=get(out/"plan.json")
    cached=get(out/"cohort.json")
    d=cohort(c,Path(base)) if base is not None else cached
    meta=get(out/"plot.json")
    if base is not None:
        for k in ("source_rows","sha256","gaps","excluded","fields"):
            if d["log"][k]!=cached["log"][k]:
                raise ValueError("source differs: "+k)
        if d["rows"]!=cached["rows"] or d["order"]!=cached["order"]:
            raise ValueError("saved population differs")
    if meta["source"]!=d["log"]["sha256"]:
        raise ValueError("input digest mismatch")
    kind=meta["kind"]
    marks=read_csv(out/"marks.csv")
    counts=reconcile(d,kind,marks,c["plot"].get("error","ci95"))
    if counts!=meta["checked_group_n"] or len(marks)!=meta["marks"]:
        raise ValueError("wrong legend counts")
    if meta.get("dynamic_caption"):
        facts=caption_facts(c,d,kind)
        if facts not in (out/"caption.md").read_text("utf8"):
            raise ValueError("data-derived caption differs from the observation set")
    if kind=="scatter":
        for name in d["order"]:
            sub=[r for r in d["rows"] if r["group"]==name]
            freq=Counter((r["x"],r["y"]) for r in sub)
            info=meta["scatter"][name]
            repeated={(e["x"],e["y"]):e["n"] for e in info["repeated"]}
            if (info["records"]!=len(sub) or info["distinct"]!=len(freq) or
                    repeated!={xy:n for xy,n in freq.items() if n>1}):
                raise ValueError("frequency mismatch")
            if meta["density_panel"]:
                levels=sorted(set(r["x"] for r in sub))
                edges=info["edges"]
                expected=[[0]*len(levels) for _ in edges[1:]]
                if levels!=info["levels"] or not all(a<b for a,b in zip(edges,edges[1:])):
                    raise ValueError("density scale mismatch")
                for r in sub:
                    if not edges[0]<=r["y"]<=edges[-1]:
                        raise ValueError("unaccounted measurement")
                    j=min(len(expected)-1,bisect_right(edges,r["y"])-1)
                    expected[j][levels.index(r["x"])]+=1
                if info["counts"]!=expected:
                    raise ValueError("cell count mismatch")
    elif kind=="trend":
        for name in d["order"]:
            gaps=[r["x"] for r in d["log"]["gaps"] if r["group"]==name]
            obs=sorted((r["x"],r["record"]) for r in d["rows"] if r["group"]==name)
            edges=[[i,j] for (x,i),(y,j) in zip(obs,obs[1:]) if not any(x<t<y for t in gaps)]
            if meta["connections"][name]!=edges:
                raise ValueError("unexpected segment")
    required={"plan.json","cohort.json","summary.csv","analysis.csv","marks.csv","caption.md","sources.csv"}
    required.update("figure."+ext for ext in c["plot"].get("formats",["png","pdf"]))
    if set(meta["hashes"])!=required:
        raise ValueError("incomplete manifest")
    for name,checksum in meta["hashes"].items():
        if sha(out/name)!=checksum:
            raise ValueError("changed artifact: "+name)
    return dict(n=sum(counts.values()),groups=counts,checked_original=base is not None)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--base",type=Path,help="directory relative to which plan.input resolves")
    args=parser.parse_args()
    print(verify(args.folder,args.base))


