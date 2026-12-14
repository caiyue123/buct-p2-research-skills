"""Workorder-defined analytic population. UTF-8 delimited files or a read-only SQLite query."""
import csv
import re
import hashlib
import json
import math
import platform
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path
import numpy as np


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def get(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def put(p,x):
    path=Path(p)
    raw=json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False,default=lambda x:x.item())+"\n"
    tmp=path.with_suffix(path.suffix+".part")
    tmp.write_text(raw,encoding="utf-8")
    tmp.replace(path)


def table(p,fields,rows):
    with Path(p).open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f,lineterminator="\n")
        w.writerow(fields)
        w.writerows(rows)


def confirm_population(db,plan,fields,records):
    """Reconcile the requested unit of analysis before any exclusions or deduplication."""
    spec=plan.get("population")
    statement=plan.get("sql","")
    # Require a separate denominator for explicit joins. Indirect joins via views
    # and other relational operations still need a workorder-level decision.
    if spec is None:
        if re.search(r"\bjoin\b",statement,re.I):
            raise ValueError("JOIN requires population.sql, key and basis for an independent comparison")
        return {"status":"not supplied","rows_after_query":len(records)}
    query=spec.get("sql","").strip()
    keys=spec.get("key",plan.get("key"))
    if (not spec.get("basis") or not isinstance(keys,list) or not keys or
            len(set(keys))!=len(keys) or not all(isinstance(k,str) and k in fields for k in keys)):
        raise ValueError("population requires an explicit basis and valid key columns")
    if not re.match(r"^(select|with)\b",query,re.I):
        raise ValueError("population check requires a read-only reference query")
    normalize=lambda sql:" ".join(sql.rstrip(" ;").lower().split())
    if normalize(query)==normalize(statement) and spec.get("params",[])==plan.get("params",[]):
        raise ValueError("provide an independent population query, not the analysis query")
    cur=db.execute(query,spec.get("params",[]))
    columns=[v[0] for v in cur.description]
    if len(set(columns))!=len(columns) or set(keys)-set(columns):
        raise ValueError("reference result must expose the same key names exactly once")
    def multiset(rows,cols):
        ix=[cols.index(k) for k in keys]
        ids=Counter()
        for row in rows:
            key=tuple(row[j] for j in ix)
            if any(x is None or isinstance(x,bytes) or not str(x).strip() for x in key):
                raise ValueError("missing or opaque population identifier")
            ids[key]+=1
        return ids
    target=multiset(cur,columns)
    actual=multiset(records,fields)
    if not target:raise ValueError("empty reference population")
    if any(x!=1 for x in target.values()):
        raise ValueError("reference keys are not unique, specify the full observational unit")
    missing=target-actual
    extra=actual-target
    diff=dict(missing=sum(missing.values()),unexpected_or_repeated=sum(extra.values()),
              missing_examples=list(missing)[:4],extra_examples=list(extra)[:4])
    if missing or extra:
        raise ValueError("population mismatch "+json.dumps(diff,ensure_ascii=False))
    return dict(status="matched",keys=keys,expected=len(target),rows_after_query=len(records),
                basis=spec["basis"],sql=query,params=spec.get("params",[]),**diff)


def source(c,base):
    path=(base/c["input"]).resolve()
    digest=sha(path)
    meta=dict(sha256=digest,source=c["input"],basis=c["basis"],python=platform.python_version(),numpy=np.__version__)
    if "sql" in c or path.suffix.lower() in (".db",".sqlite",".sqlite3"):
        if Path(str(path)+"-wal").exists():
            raise ValueError("use a consistent SQLite backup with no external WAL")
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            schema=db.execute("SELECT name,sql FROM sqlite_master WHERE type IN ('table','view') ORDER BY name").fetchall()
            q=c["sql"]
            if q.strip().split()[0].lower() not in ("select","with"):
                raise ValueError("SELECT query required")
            cur=db.execute(q,c.get("params",[]))
            fields=[col[0] for col in cur.description]
            rows=cur.fetchall()
            meta["population"]=confirm_population(db,c,fields,rows)
            meta.update(sql=q,params=c.get("params",[]),schema=schema,sqlite=sqlite3.sqlite_version)
    else:
        with path.open(encoding=c.get("encoding","utf-8-sig"),newline="") as f:
            it=csv.reader(f,delimiter=c.get("delimiter",","),strict=True)
            fields=next(it,[])
            rows=list(it)
    if not fields or not all(fields) or len(set(fields))!=len(fields) or any(len(r)!=len(fields) for r in rows):
        raise ValueError("ambiguous header or ragged rows; alias repeated columns")
    if sha(path)!=digest:
        raise ValueError("input changed while reading")
    meta.update(fields=fields,n_input=len(rows))
    return [dict(zip(fields,r)) for r in rows],meta


def units(c,keep,excluded,rows,meta,raw,missing):
    """Preserve all contributors. A technical repeat and a duplicate import are different."""
    uid=c.get("unit_id")
    pair=c.get("pair")
    if "replicates" in c and not uid:raise ValueError("replicates require unit_id")
    if "incomplete_pairs" in c and (not pair or c.get("method")!="paired"):
        raise ValueError("incomplete_pairs requires a paired test")
    if c.get("incomplete_pairs","error") not in ("error","complete_only"):
        raise ValueError("unknown pair policy")
    if uid and pair and uid!=pair:raise ValueError("resolve nested pairing before estimating")
    policy=c.get("replicates","error")
    if policy not in ("error","mean"):raise ValueError("unknown technical replicate policy")
    if policy=="mean" and (not c.get("replicate_basis") or not c.get("key") or c.get("x") or c.get("duplicates")=="retain"):
        raise ValueError("technical averaging needs a row key, approved basis, one outcome and resolved duplicate imports")
    if uid and not pair and c.get("group"):
        all_arms=defaultdict(set)
        for i,row in enumerate(rows,1):
            unit=raw(row[uid])
            if missing(uid,row[uid]):raise ValueError(f"missing independent unit at record {i}")
            arm=row[c["group"]]
            if not missing(c["group"],arm):all_arms[unit].add(raw(arm))
        if any(len(v)>1 for v in all_arms.values()):
            raise ValueError("same unit spans different arms, check paired or repeated design")
    members=defaultdict(list)
    for entry in keep:
        record=entry["record"]
        original=rows[record-1]
        if uid and missing(uid,original[uid]):raise ValueError("missing unit identifier")
        item=raw(original[uid]) if uid else (entry["pair"] if pair else str(record))
        members[item,entry["group"]].append(entry)
    if any(len(seq)>1 for seq in members.values()) and policy!="mean":
        raise ValueError("repeated readings per experimental unit, resolve technical repeats before inference")
    if pair and c.get("incomplete_pairs")=="complete_only":
        if not c.get("pair_exclusion_basis") or len(c.get("order",[]))!=2:
            raise ValueError("complete pairs require prespecified group order and exclusion basis")
        if any(g not in c["order"] for unit,g in members):raise ValueError("unexpected condition")
        complete={u for u,g in members if all((u,a) in members for a in c["order"])}
        for key in list(members):
            if key[0] not in complete:
                for obs in members.pop(key):excluded[obs["record"]-1]=["incomplete_pair"]
    links=[]
    reduced=[]
    for (item,arm),seq in members.items():
        ids=[v["record"] for v in seq]
        y=math.fsum(v["y"] for v in seq)/len(seq) if len(seq)>1 else seq[0]["y"]
        reduced.append(dict(seq[0],y=y))
        links.append(dict(record=ids[0],unit=item,group=arm,records=ids,value=y))
    used=[i for link in links for i in link["records"]]
    if sorted(used+[i+1 for i in excluded])!=list(range(1,len(rows)+1)):
        raise ValueError("source records do not partition into included and excluded")
    meta.update(unit_column=uid or pair,unit_links=links,n_independent=len({item for item,g in members}),
                contributed_readings=len(used),reduced_readings=len(used)-len(reduced))
    if not reduced:raise ValueError("no eligible records after pair policy")
    return reduced


def cohort(c,base):
    rows,meta=source(c,base)
    y,x,g=c["y"],c.get("x"),c.get("group")
    pair=c.get("pair")
    keys=c.get("key",[])
    if not isinstance(keys,list) or not all(isinstance(k,str) for k in keys):
        raise ValueError("key must be a list of columns")
    needed=set(keys+[k for k in [y,x,g,pair,c.get("unit_id")] if k])
    numeric=c.get("numeric_missing",{})
    if set(numeric)-{y,x}:raise ValueError("numeric_missing applies to numeric measurements only")
    if any(not isinstance(v,list) or not all(Decimal(str(k)).is_finite() for k in v) for v in numeric.values()):
        raise ValueError("use finite numeric missing codes")
    if needed-set(meta["fields"]):
        raise ValueError("unknown columns "+str(needed-set(meta["fields"])))
    if not c["basis"] or not c.get("unit") or not c.get("design"):
        raise ValueError("document workorder, outcome unit and design")
    if c.get("duplicates","error") not in ("error","collapse_exact","retain"):
        raise ValueError("unknown duplicate policy")
    def raw(v):
        return "" if v is None else str(v).strip()
    def missing(field,v):
        if not raw(v):
            return True
        if field in numeric:
            try:
                val=Decimal(raw(v).replace("−","-"))
                if any(val==Decimal(str(m)) for m in numeric[field]):return True
            except InvalidOperation:pass
        for m in c.get("missing",{}).get(field,[]):
            if raw(m)==raw(v):
                return True
            if isinstance(v,(int,float)):
                try:
                    if Decimal(str(v))==Decimal(str(m)):
                        return True
                except InvalidOperation:
                    pass
        return False
    ids=defaultdict(list)
    if keys:
        for i,r in enumerate(rows):
            k=tuple(raw(r[f]) for f in keys)
            if any(missing(f,r[f]) for f in keys):
                raise ValueError(f"incomplete key at query record {i+1}")
            ids[k].append(i)
    excluded={}
    duplicate_groups=[]
    for key,seq in ids.items():
        if len(seq)<2:
            continue
        equal=all(rows[j]==rows[seq[0]] for j in seq)
        duplicate_groups.append(dict(key=key,records=[j+1 for j in seq],identical=equal))
        policy=c.get("duplicates","error")
        if policy=="retain":
            continue
        if policy!="collapse_exact" or not equal:
            raise ValueError(f"resolve repeated key before inference: {key}, query rows {[j+1 for j in seq]}")
        for j in seq[1:]:
            excluded[j]=["duplicate"]
    def parse(r,f,issues):
        value=raw(r[f]).replace("−","-")
        if missing(f,r[f]):
            issues.append(f+":missing")
            return
        try:
            z=float(value)
            if not math.isfinite(z):
                raise ValueError()
        except ValueError:
            issues.append(f+":invalid")
            return
        if f in c.get("bounds",{}):
            lo,hi=c["bounds"][f]
            if (lo is not None and z<lo) or (hi is not None and z>hi):
                issues.append(f+":outside_approved_bounds")
        return z
    keep=[]
    for i,r in enumerate(rows):
        if i in excluded:
            continue
        issues=[]
        a=parse(r,y,issues)
        b=parse(r,x,issues) if x else None
        level=raw(r[g]) if g else "all"
        block=raw(r[pair]) if pair else None
        for f,v in [(g,level),(pair,block)]:
            if f and missing(f,r[f]):
                issues.append(f+":missing")
        if issues:
            excluded[i]=issues
        else:
            keep.append(dict(record=i+1,group=level,x=b,y=a,pair=block))
    if not keep:
        raise ValueError("no eligible records; inspect units, query and exclusions")
    keep=units(c,keep,excluded,rows,meta,raw,missing)
    levels=list(dict.fromkeys(r["group"] for r in keep))
    order=c.get("order",sorted(levels))
    if len(set(order))!=len(order) or set(order)!=set(levels):
        raise ValueError(f"missing or unexpected group, observed {levels}")
    flagged=[]
    summaries=[]
    for grp in order:
        sub=[r for r in keep if r["group"]==grp]
        arr=np.array([r["y"] for r in sub])
        q1,med,q3=np.percentile(arr,[25,50,75])
        iqr=q3-q1
        if len(sub)>=4:
            flagged.extend(r["record"] for r in sub if r["y"]<q1-1.5*iqr or r["y"]>q3+1.5*iqr)
        summaries.append(dict(group=grp,n=len(arr),mean=math.fsum(arr)/len(arr),
                              sd=float(arr.std(ddof=1)) if len(arr)>1 else None,
                              min=float(arr.min()),q1=q1,median=med,q3=q3,max=float(arr.max())))
    meta.update(duplicate_groups=duplicate_groups,excluded=[dict(record=i+1,reasons=excluded[i]) for i in sorted(excluded)],
                n_used=len(keep),iqr_review_only=flagged,
                exact_repeat_rows=len(rows)-len({tuple(r.values()) for r in rows}),
                source_rows=rows)
    if len(keep)+len(excluded)+meta["reduced_readings"]!=len(rows):
        raise ValueError("row accounting mismatch")
    return dict(log=meta,rows=keep,summary=summaries,order=order)


def save_cohort(data,c,out):
    put(out/"cohort.json",data)
    put(out/"plan.json",c)
    table(out/"analysis.csv",["record","group","x","y","pair"],
          [[r[k] for k in ("record","group","x","y","pair")] for r in data["rows"]])
    table(out/"unit-map.csv",["record","unit","group","contributors","value"],
          [[v["record"],v["unit"],v["group"],",".join(str(i) for i in v["records"]),v["value"]]
           for v in data["log"]["unit_links"]])
    keys=list(data["summary"][0])
    table(out/"summary.csv",keys,[[s[k] for k in keys] for s in data["summary"]])
