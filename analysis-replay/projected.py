"""Screen small table pairs for the same marginal counts with or without the same row tuples.

This is a preview, never an authority, a choice of identifier, or an automatic join.
"""
from collections import Counter,defaultdict
from itertools import combinations
import re
from sources import dec,table,Gap

def candidates(files):
    """Only cheap, explicit base tables. A possible headerless text is a separate, labelled hypothesis."""
    for f,meta in files.items():
        if meta["bytes"]>5_000_000 or len(f)>480:continue
        if "if_no_header" in meta:
            width=len(meta['first_record'])
            yield dict(input=f,header=["#"+str(i+1) for i in range(width)]),meta["if_no_header"],width
        elif meta.get("issue"):continue
        elif "tables" in meta:
            for name,t in meta['tables'].items():
                yield dict(input=f,table=name),t['rows'],len(t['columns'])
        elif "sheets" in meta:
            for name,t in meta['sheets'].items():
                yield dict(input=f,sheet=name),(t['rows_including_header'] or 0)-1,len(t["first_row"])
        elif meta.get("columns"):
            yield dict(input=f),meta["n"],len(meta['columns'])

def vectors(root,spec,n,width):
    try:rows,meta=table(root,spec)
    except (Gap,ValueError,OSError,LookupError,TypeError,ImportError):return
    if len(rows)!=n or len(meta["columns"])!=width:return
    arrays={};counts={};modes={}
    for label in meta["columns"]:
        raw=[r[label] for r in rows]
        if (len(label)>180 or any(v is None or isinstance(v,bool) or not str(v).strip()
                                  or len(str(v))>160 for v in raw)):continue
        # Preserve significant zeros, surrounding spaces and the full precision in the supplied spelling.
        values=[str(v) for v in raw]
        numeric=not any(s!=s.strip() or re.match(r"[+-]?0[0-9]",s) for s in values)
        vec=[dec(v) for v in values] if numeric else []
        if vec and None not in vec:values=vec;mode="number"
        else:mode="text"
        counts0=Counter(values)
        if len(counts0)<2:continue
        arrays[label]=values
        counts[label]=frozenset(counts0.items())
        modes[label]=mode
    read={k:v for k,v in spec.items() if k!='header'}
    if "header" in spec:read["assumption"]="首行也作观测，# 后为列序，请核对表头"
    return read,arrays,counts,modes,meta["columns"]

def comparison(left,right):
    ls,a,ca,ma,all_a=left;rs,b,cb,mb,all_b=right
    # Same-name pairs are checked even when the distributions differ.
    named=[(k,k) for k in a if k in b and ma[k]==mb[k]]
    def by_counts(counts,other):
        d=defaultdict(list)
        for k,hist in counts.items():
            if k not in other and len(hist)>=3:d[hist].append(k)
        return d
    lmap=by_counts(ca,cb);rmap=by_counts(cb,ca)
    possible=[]
    for hist,names in lmap.items():
        matched=rmap.get(hist,())
        if len(names)==len(matched)==1 and ma[names[0]]==mb[matched[0]]:
            possible.append((names[0],matched[0]))
    pairs=named+possible
    if len(pairs)<2:return
    lc=Counter(zip(*(a[k] for k,v in pairs)))
    rc=Counter(zip(*(b[v] for k,v in pairs)))
    common=sum((lc&rc).values())
    basis="position" if "assumption" in ls or "assumption" in rs else "name"
    return dict(left=ls,right=rs,scope=dict(paired=len(pairs),left_columns=len(all_a),right_columns=len(all_b)),
                fields=[dict(left=k,right=v,mode=ma[k],basis=basis if k==v else "counts",
                      same_counts=ca[k]==cb[v]) for k,v in pairs],
                match=common,left_only=sum(lc.values())-common,right_only=sum(rc.values())-common,
                same_margins=all(ca[k]==cb[v] for k,v in pairs),
                unpaired_left=[k for k in all_a if k not in {x for x,y in pairs}],
                unpaired_right=[k for k in all_b if k not in {y for x,y in pairs}])

def preview(root,profiles):
    """Bound file count, source size, number of columns and total material read by this extra screen."""
    specs=[(p,n,w) for p,n,w in candidates(profiles) if 4<=n<=6000 and 2<=w<=48 and n*w<=120000]
    if not 2<=len(specs)<=5 or sum(n*w for p,n,w in specs)>240000:return
    tables=[v for p,n,w in specs if (v:=vectors(root,p,n,w))]
    pairs=[z for a,b in combinations(tables,2) if (z:=comparison(a,b))]
    if not pairs:return
    return dict(pairs=pairs,note="只比较 fields 内的字段组合和次数。match 不代表整行一致。查 scope 和未比列。name 同名，position 假定同列序，counts 仅为频数候选。未确认单位、缺测码、同源或同一编号。不得据此自动拼接。按原件用 inventory 或 mirror 复核。")
