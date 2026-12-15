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
from fractions import Fraction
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


def _number(v):
    # JSON booleans must not silently turn into 0/1.
    return type(v) is int or (type(v) is float and math.isfinite(v))


def _value_rules(plan,fields,columns):
    requested=plan["population"].get("values",{})
    if not isinstance(requested,dict):
        raise ValueError("population.values requires a mapping from analysis to reference columns")
    rules={}
    for field,config in requested.items():
        loc=f"population.values.{field}"
        if field not in fields:
            raise ValueError(f"{loc} is not in analysis columns {fields}")
        if isinstance(config,str):
            config={"ref":config}
        if not isinstance(config,dict) or set(config)-{"ref","atol","rtol","unit","transform"}:
            raise ValueError(f"{loc} expects a reference name or ref, atol, rtol, unit and transform")
        if config.get("ref") not in columns:
            raise ValueError(f"{loc}.ref must name a reference column in {columns}")
        for name in ("atol","rtol"):
            v=config.get(name,0)
            if not _number(v) or v<0:
                raise ValueError(f"{loc}.{name} must be a nonnegative finite number")
        for name in ("unit","transform"):
            if name in config and (not isinstance(config[name],str) or not config[name].strip()):
                raise ValueError(f"{loc}.{name} must be nonempty text")
        unit=plan.get("unit") if field==plan.get("y") else plan.get("x_unit") if field==plan.get("x") else None
        if "unit" in config and unit is not None and config["unit"]!=str(unit):
            raise ValueError(f"{loc}.unit disagrees with analysis unit {unit!r}")
        rules[field]={"atol":0,"rtol":0,**config,"checked":0,"null_pairs":0}
    return rules


def _same_value(actual,expected,rule):
    if actual is None or expected is None:
        return actual is expected
    if isinstance(actual,str) or isinstance(expected,str):
        return actual==expected
    if not _number(actual) or not _number(expected):
        raise ValueError("population.values requires finite numbers, text or NULL")
    if actual==expected:
        return True
    if not (rule["atol"] or rule["rtol"]):
        return False
    # Evaluate decimal tolerance boundaries without first rounding large SQLite integers.
    a,b,t,r=(Fraction(str(x)) for x in (actual,expected,rule["atol"],rule["rtol"]))
    return abs(a-b)<=t+r*abs(b)


def confirm_population(db,plan,fields,records):
    """Reconcile the requested unit of analysis before any exclusions or deduplication."""
    spec=plan.get("population")
    statement=plan.get("sql","")
    if spec is None:
        return dict(status="query_only",rows_after_query=len(records))
    if not isinstance(spec,dict):
        raise ValueError("population must specify sql, key and basis")
    query=spec.get("sql")
    if not isinstance(query,str):
        raise ValueError("population.sql requires a reference query")
    query=query.strip()
    keys=spec.get("key",plan.get("key"))
    if (not spec.get("basis") or not isinstance(keys,list) or not keys or
            not all(isinstance(k,str) and k in fields for k in keys) or len(set(keys))!=len(keys)):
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
    rules=_value_rules(plan,fields,columns)
    expected={}
    def multiset(rows,cols,reference=False):
        ix=[cols.index(k) for k in keys]
        values=[cols.index(r["ref"] if reference else f) for f,r in rules.items()]
        ids=Counter()
        for row in rows:
            key=tuple(row[j] for j in ix)
            if any(x is None or isinstance(x,bytes) or not str(x).strip() or
                   (type(x) is float and not math.isfinite(x)) for x in key):
                raise ValueError("missing or opaque population identifier")
            ids[key]+=1
            if reference and rules:
                expected[key]=[row[j] for j in values]
        return ids
    target=multiset(cur,columns,True)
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
    if rules:
        # Every observed key is unique at this point. Reference order is immaterial.
        ix=[fields.index(k) for k in keys]
        comparisons=[(f,fields.index(f),r) for f,r in rules.items()]
        mismatches=0
        examples=[]
        for i,row in enumerate(records,1):
            key=tuple(row[j] for j in ix)
            for (field,j,rule),ref in zip(comparisons,expected[key]):
                value=row[j]
                rule["checked"]+=1
                if value is None and ref is None:
                    rule["null_pairs"]+=1
                if not _same_value(value,ref,rule):
                    mismatches+=1
                    if len(examples)<4:
                        examples.append(dict(record=i,key=key,field=field,ref=rule["ref"],
                                             expected=ref,actual=value))
        if mismatches:
            detail=dict(mismatches=mismatches,examples=examples)
            raise ValueError("population value mismatch "+json.dumps(detail,ensure_ascii=False))
    return dict(status="matched",keys=keys,expected=len(target),rows_after_query=len(records),
                basis=spec["basis"],sql=query,params=spec.get("params",[]),values=rules,**diff)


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
            q=c.get("sql","").strip()
            if not q or q.split()[0].lower() not in ("select","with"):
                raise ValueError("SELECT query required")
            # Attribute real reads, including views. SQL keywords in data and comments are irrelevant.
            sources=set()
            def trace(action,table,column,database,context):
                if action==sqlite3.SQLITE_READ and table:
                    sources.add(table)
                return sqlite3.SQLITE_OK
            db.set_authorizer(trace)
            cur=db.execute(q,c.get("params",[]))
            fields=[col[0] for col in cur.description]
            rows=cur.fetchall()
            meta["read_relations"]=sorted(sources)
            sources.clear()
            meta["population"]=confirm_population(db,c,fields,rows)
            if meta["population"]["status"]=="matched":
                meta["population"]["read_relations"]=sorted(sources)
            db.set_authorizer(None)
            meta.update(sql=q,params=c.get("params",[]),schema=schema,sqlite=sqlite3.sqlite_version)
    else:
        if "population" in c:
            raise ValueError("population.sql requires a SQLite input")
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


def _validate_rules(c,fields,required):
    """Check every rule before touching an observation, including rules with no matches."""
    audit=[]
    measurements={c["y"],c.get("x")}
    for rule in ("missing","bounds"):
        mapping=c.get(rule,{})
        if not isinstance(mapping,dict):
            raise ValueError(f"{rule} requires an object keyed by column name")
        for field,config in mapping.items():
            loc=f"{rule}.{field}"
            if field not in fields:
                raise ValueError(f"{loc} names an unknown column. Available columns {fields}")
            valid=[f for f in fields if f in (required if rule=="missing" else measurements)]
            if field not in valid:
                raise ValueError(f"{loc} does not apply to this analysis. Eligible columns {valid}")
            if rule=="missing":
                if not isinstance(config,list) or not all(isinstance(v,str) or _number(v) for v in config):
                    raise ValueError(f"{loc} expects a list of text or finite numeric codes")
            else:
                if (not isinstance(config,list) or len(config)!=2 or
                        not all(v is None or _number(v) for v in config)):
                    raise ValueError(f"{loc} expects [lower, upper] with finite numbers or null")
                lo,hi=config
                if lo is not None and hi is not None and lo>hi:
                    raise ValueError(f"{loc} lower limit exceeds upper limit")
            audit.append(dict(rule=rule,field=field,config=config))
    return audit


def cohort(c,base):
    rows,meta=source(c,base)
    if "mirror" in c:
        from mirror import reconcile_sources
        reconcile_sources(c,base,rows,meta)
    y,x,g=c["y"],c.get("x"),c.get("group")
    pair=c.get("pair")
    keys=c.get("key",[])
    if not isinstance(keys,list) or not all(isinstance(k,str) for k in keys):
        raise ValueError("key must be a list of columns")
    for role in ("y","x","group","pair"):
        if (role=="y" or c.get(role) is not None) and (not isinstance(c[role],str) or not c[role]):
            raise ValueError(f"{role} requires a column name from {meta['fields']}")
    needed=set(keys+[k for k in [y,x,g,pair] if k])
    if needed-set(meta["fields"]):
        raise ValueError(f"unknown columns {needed-set(meta['fields'])}. Available columns {meta['fields']}")
    audit=_validate_rules(c,meta["fields"],needed)
    if not c["basis"] or not c.get("unit") or not c.get("design"):
        raise ValueError("document workorder, outcome unit and design")
    if c.get("duplicates","error") not in ("error","collapse_exact","retain"):
        raise ValueError("unknown duplicate policy")
    def raw(v):
        return "" if v is None else str(v).strip()
    excluded={}
    if "include_groups" in c:
        labels=c["include_groups"]
        if (not g or not isinstance(labels,list) or not labels or
                not all(isinstance(v,str) and v.strip() for v in labels)):
            raise ValueError("include_groups requires group and a nonempty list of group names")
        scope={raw(v) for v in labels}
        if len(scope)!=len(labels):
            raise ValueError("include_groups has repeated names after trimming")
        for i,r in enumerate(rows):
            if raw(r[g]) not in scope:
                excluded[i]=[g+":outside_scope"]
    def missing(field,v):
        if not raw(v):
            return True
        for m in c.get("missing",{}).get(field,[]):
            if raw(m)==raw(v):
                return True
            # CSV cells arrive as text. Match numeric sentinels on measurements
            # by value; keep literal text codes and identifiers lexical.
            if isinstance(v,(int,float)) or (field in (x,y) and type(m) in (int,float)):
                try:
                    if Decimal(str(v))==Decimal(str(m)):
                        return True
                except InvalidOperation:
                    pass
        return False
    ids=defaultdict(list)
    if keys:
        for i,r in enumerate(rows):
            if i in excluded:
                continue
            k=tuple(raw(r[f]) for f in keys)
            if any(missing(f,r[f]) for f in keys):
                raise ValueError(f"incomplete key at query record {i+1}")
            ids[k].append(i)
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
        value=raw(r[f])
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
            # Compare the recorded decimals before conversion to binary floats loses precision.
            v=Decimal(value)
            if (lo is not None and v<Decimal(str(lo))) or (hi is not None and v>Decimal(str(hi))):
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
            excluded[i]=list(dict.fromkeys(issues))
        else:
            keep.append(dict(record=i+1,group=level,x=b,y=a,pair=block))
    policy=c.get("pair_policy","strict")
    if policy not in ("strict","complete"):raise ValueError("unknown pair_policy")
    if policy=="complete":
        if not pair or not g or not c.get("order"):raise ValueError("complete requires pair, group and order")
        from contrasts import complete
        keep=complete(keep,c["order"],excluded)
    if not keep:
        counts=Counter(reason for causes in excluded.values() for reason in causes)
        raise ValueError(f"no eligible records out of {len(rows)}: {dict(counts)}. Inspect units, query and exclusions")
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
    audit_keys=keys or meta.get("population",{}).get("keys",[])
    for entry in audit:
        field=entry["field"]
        is_missing=entry["rule"]=="missing"
        reason=field+(":missing" if is_missing else ":outside_approved_bounds")
        hits=[i for i in sorted(excluded) if reason in excluded[i]]
        if is_missing:
            # Automatic blanks are not evidence that a configured sentinel occurred.
            if not any(raw(m)=="" for m in entry["config"]):
                nonempty=[i for i in hits if raw(rows[i][field])]
                entry["blank"]=len(hits)-len(nonempty)
                hits=nonempty
            else:
                entry["blank"]=0
        entry.update(hits=len(hits),excluded=len(hits),records=[i+1 for i in hits],
                     keys=[[rows[i][k] for k in audit_keys] for i in hits] if audit_keys else [])
    meta.update(rule_audit=audit,duplicate_groups=duplicate_groups,excluded=[dict(record=i+1,reasons=excluded[i]) for i in sorted(excluded)],
                n_used=len(keep),iqr_review_only=flagged,
                exact_repeat_rows=len(rows)-len({tuple(r.values()) for r in rows}),
                source_rows=rows)
    if len(keep)+len(excluded)!=len(rows):
        raise ValueError("row accounting mismatch")
    return dict(log=meta,rows=keep,summary=summaries,order=order)


def provenance(data):
    """Each queried record appears once, including exclusions and optional joined fields."""
    log=data["log"]
    used={r["record"]:r for r in data["rows"]}
    dropped={r["record"]:r["reasons"] for r in log["excluded"]}
    flags=set(log["iqr_review_only"])
    fields=log["fields"]
    for i,source in enumerate(log["source_rows"],1):
        row=used.get(i,{})
        yield {"record":i,**{"raw."+k:source[k] for k in fields},
               "included":int(i in used),"analysis.x":row.get("x"),"analysis.y":row.get("y"),
               "exclusion":" | ".join(dropped.get(i,[])),"iqr_review":int(i in flags)}


def save_cohort(data,c,out):
    put(out/"cohort.json",data)
    put(out/"plan.json",c)
    trace=list(provenance(data))
    table(out/"records.csv",list(trace[0]),(r.values() for r in trace))
    table(out/"analysis.csv",["record","group","x","y","pair"],
          [[r[k] for k in ("record","group","x","y","pair")] for r in data["rows"]])
    keys=list(data["summary"][0])
    table(out/"summary.csv",keys,[[s[k] for k in keys] for s in data["summary"]])
