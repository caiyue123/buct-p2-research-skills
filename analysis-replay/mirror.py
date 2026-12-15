"""Compare an independently supplied, one-to-one mirror, without stacking it."""
from cohort import source
from decimal import Decimal,InvalidOperation


def decimal(v):
    try:
        n=Decimal(str(v))
    except InvalidOperation as exc:
        raise ValueError(f"expected decimal value, got {v!r}") from exc
    if not n.is_finite():raise ValueError("nonfinite mirror value")
    return n


def reconcile_sources(c,base,rows,meta):
    m=c["mirror"]
    if not isinstance(m,dict) or set(m)-{"input","sql","params","basis","encoding","delimiter","values","append","resolve"}:
        raise ValueError("check mirror keys")
    resolution=m.get("resolve","error")
    if resolution not in ("primary","error") or not str(m.get("basis") or "").strip():
        raise ValueError("mirror requires a basis and resolve error or primary")
    if (base/m["input"]).resolve()==(base/c["input"]).resolve():
        raise ValueError("for the same database use an independent population query")
    secondary,log=source(m,base)
    keys=c.get("key")
    if not isinstance(keys,list) or not keys or len(set(keys))!=len(keys) or not set(keys)<=set(log["fields"])&set(meta["fields"]):
        raise ValueError("mirror requires shared key columns")
    def index(records):
        found={}
        for row in records:
            k=tuple("" if row[f] is None else str(row[f]) for f in keys)
            if any(not x.strip() for x in k) or k in found:raise ValueError(f"mirror comparison needs unique nonblank original IDs {k}")
            found[k]=row
        return found
    left,right=index(rows),index(secondary)
    if left.keys()!=right.keys():
        raise ValueError(f"mirror coverage differs, missing {sorted(left.keys()-right.keys())[:6]}, additional {sorted(right.keys()-left.keys())[:6]}")
    values=m.get("values")
    if not isinstance(values,dict) or not values:raise ValueError("mirror.values requires at least one comparison")
    added=m.get("append",{})
    if not isinstance(added,dict) or any(k in meta["fields"] or not k or field not in log["fields"] for k,field in added.items()):
        raise ValueError("append must map new field names to existing mirror columns")
    conflicts=[]
    for name,spec in values.items():
        if isinstance(spec,str):spec={"ref":spec}
        if not isinstance(spec,dict) or set(spec)-{"ref","numeric","scale","atol","unit"}:
            raise ValueError("invalid mirror rule "+name)
        ref=spec.get("ref",name)
        if name not in meta["fields"] or ref not in log["fields"]:raise ValueError("unknown mirror column "+name+" or "+str(ref))
        numeric=spec.get("numeric",name in (c.get("x"),c.get("y")))
        if not isinstance(numeric,bool) or (not numeric and ("scale" in spec or "atol" in spec)):
            raise ValueError("set numeric=true before using mirror scale or tolerance")
        scale=decimal(spec.get("scale",1))
        tol=decimal(spec.get("atol",0))
        if scale<=0 or tol<0:raise ValueError("invalid scale or tolerance")
        unit=c.get("unit") if name==c.get("y") else c.get("x_unit") if name==c.get("x") else None
        if unit and "unit" in spec and spec["unit"]!=unit:raise ValueError("mirror comparison unit differs from primary")
        for k,a in left.items():
            x,y=a[name],right[k][ref]
            absent=lambda z:z is None or z==""
            if absent(x) or absent(y):equal=absent(x) and absent(y)
            elif numeric:equal=abs(decimal(x)-decimal(y)*scale)<=tol
            else:equal=str(x)==str(y)
            if not equal:conflicts.append(dict(key=list(k),field=name,primary=x,ref=ref,mirror=y,scale=str(scale)))
    if conflicts and resolution=="error":raise ValueError("unresolved mirror discrepancy "+str(conflicts[:5]))
    for k,r in left.items():
        for f,ref in added.items():r[f]=right[k][ref]
    meta["fields"].extend(added)
    affected=sorted({tuple(item["key"]) for item in conflicts})
    meta["mirror"]=dict(source=log,compared=values,checked=len(left),resolution=resolution,append=added,
                        conflicts=conflicts,conflict_ids=[k[0] if len(k)==1 else list(k) for k in affected])
