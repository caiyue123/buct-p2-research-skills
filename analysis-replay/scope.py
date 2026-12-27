"""Compare a plan to independent evidence before calculating. Do not silently rewrite the user's rules."""
from __future__ import annotations
from pathlib import Path
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import json
import re
import sqlite3

from sources import DB, Gap, database, dec, keys, missing, need, quote, read, table, text, under, READ


def dictionary_name(case):
    # Some case packs carry an inline dictionary rather than a filename.
    v = case.get("dictionary")
    if isinstance(v, str) and 0 < len(v) < 300 and "\n" not in v and ":" not in v and "\\" not in v:
        if Path(v).suffix.lower() in (".json", ".csv", ".tsv", ".md", ".txt", ".yaml", ".yml", ".xlsx") and ".." not in Path(v).parts and not Path(v).is_absolute():
            return Path(v).as_posix()


def statements(src):
    paths = {"task.md", "dictionary.md", "data_dictionary.md", "README.md"}
    if (src / "case.json").is_file():
        case = read(src / "case.json")
        for k in ("question", "task", "request", "instruction", "dictionary", "data_dictionary", "constraints"):
            v = case.get(k)
            if v:
                yield "case.json#" + k, v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        name = dictionary_name(case)
        if name:
            paths.add(name)
    for name in sorted(paths):
        try:
            p = under(src, name)
            if p.is_file() and p.suffix.lower() != ".xlsx" and p.stat().st_size <= 500000:
                yield name, p.read_text("utf-8-sig")
        except (OSError, UnicodeError, ValueError):
            continue


def intent(src, d, plan, analyses):
    """Flag only positive, explicit statements. Do not guess from a dataset or from label similarity."""
    info, findings = [], []
    def negative(pre):
        return bool(re.search(r"(?:不(?:要|应|能|采用|取|是|选|得|可)?|非|勿|排除|禁止|错误(?:示例)?|例如|not|avoid|ignore|instead of)[：:，,\s]*$",pre,re.I))
    columns = set(d["columns"])
    hints = defaultdict(set)
    known = {}
    if len(analyses) == 1:
        a = analyses[0]
        for role in ("y", "x", "group"):
            if a.get(role):
                known[role] = a[role]
        order = a.get("order")
    else:
        order = None
    source = list(statements(Path(src)))
    if len(analyses)==1:
        from clauses import clauses,requested_method,task_text,restricted_use,dictionary_rows
        if "y" in known:
            cautions=list(restricted_use(source,known["y"],columns))
            if cautions:
                info.extend(cautions)
                reason=cautions[0]
                where=reason["source"]+(f" 第 {reason['line']} 行" if reason['line'] else "")
                findings.append(f"任务中的 y 选了 {known['y']}，但 {where} 提到“{reason['claim']}”。请核实主测量列和单位，避免使用仅供核对的读数")
        known["method"]=a["method"]
        for name,line,part in clauses((k,s) for k,s in source if task_text(k)):
            choice=requested_method(part)
            if choice:
                hints["method"].add(choice)
                info.append(dict(source=name,line=line,claim=part,role="method",task=choice,used=a["method"]))
    roles = {"y":r"主测量列|主结果列|主结局列|响应变量|因变量|纵轴|outcome column|response column|y[- ]axis",
             "x":r"横轴|自变量列|predictor column|x[- ]axis",
             "group":r"分组列|分组字段|grouping column|group column"}
    words = r"([\w./-]+)"
    more={}
    if len(analyses)==1:
        for name,line,claim,column,role,unit in dictionary_rows(source):
            if role=="missing" and column in (known.get("y"),known.get("x")):
                declared=plan.get("missing",{}).get(column,[])
                found=any(missing(r["raw"].get(column),[unit],True) and text(r["raw"].get(column)) for r in d["records"] if "raw" in r)
                if found and not missing(unit,declared,True):
                    info.append(dict(source=name,line=line,claim=claim,role="missing",task=unit,used=declared))
                    if not plan.get("missing_basis"):
                        findings.append(f"任务中的 missing 在 {name} 声明“{claim}”，实测列有该值。请核实相应缺测码")
                continue
            if role=="restricted" and column==known.get("y"):
                if not any(i["role"]=="y" and i["task"]=="restricted" for i in info):
                    info.append(dict(source=name,line=line,claim=claim,role="y",task="restricted",used=column))
                    findings.append(f"任务中的 y 选了 {column}，但 {name} 标明“{claim}”。请核对主测量列")
                continue
            if column not in columns or role not in ("x","y","group") or role not in known:continue
            hints[role].add(column)
            info.append(dict(source=name,line=line,claim=claim,role=role,task=column,used=known[role]))
            if unit and role in ("x","y") and known[role]==column:
                dim="unit" if role=="y" else "xunit"
                more[dim]=str(a.get(dim,"")).replace("µ","μ")
                hints[dim].add(unit.replace("µ","μ"))
                info.append(dict(source=name,line=line,claim=claim,role=dim,task=unit,used=a.get(dim)))
    for name, raw in source:
        body = raw.replace(chr(96), "").replace("−","-")
        for role in known:
            if role=="method":continue
            pattern = r"(?<![不非勿])(?:" + roles[role] + r")\s*(?:为|取|是|用|选|：|:|=|\bis\b)\s*['\"“]?" + words
            for m in re.finditer(pattern, body, re.I):
                expected = m.group(1).rstrip(".")
                if expected not in columns or negative(body[max(0,m.start()-20):m.start()]):
                    continue
                hints[role].add(expected)
                info.append(dict(source=name,line=body.count("\n",0,m.start())+1,claim=m.group(), role=role, task=expected, used=known[role]))
        if len(analyses)==1:
            # Compare only direct measurement-unit statements and single, explicit equality filters.
            for role,field in (("unit","y"),("xunit","x")):
                if field not in known:continue
                pat=(r"(?<![A-Za-z0-9_])"+re.escape(known[field])+r"\s*(?:的)?(?:单位|units?)\s*(?:是|为|:|：|=|\bis\b)\s*"
                     r"([a-zA-ZµμΩ°%²³⁻¹0-9⋅·*/^−-]+)\s*(?=[。，,；;\n]|[.](?:\s|$)|$)")
                for m in re.finditer(pat,body):
                    if negative(body[max(0,m.start()-20):m.start()]):continue
                    more[role]=str(a.get(role,"")).replace("µ","μ")
                    hints[role].add(m[1].replace("µ","μ"))
                    info.append(dict(source=name,line=body.count("\n",0,m.start())+1,claim=m[0],role=role,task=m[1],used=a.get(role)))
            if not plan.get("sql") or not re.search(r"\b(?:WHERE|HAVING)\b",plan["sql"],re.I):
                pat=r"(?:仅纳入|只纳入|仅分析|只分析|仅保留|只保留)\s*([A-Za-z_][\w]*)\s*(?:==?|为)\s*([+-]?\d+(?:\.\d+)?)\s*(?=[。；;\n]|$)"
                for m in re.finditer(pat,body):
                    if dec(m[2]) is None or m[1] not in columns or negative(body[max(0,m.start()-20):m.start()]):continue
                    vals=a.get("where",{}).get(m[1],[])
                    # An input that already satisfies the restriction needs no extra filter.
                    all_same=all(dec(r["data"].get(m[1]))==dec(m[2]) for r in d["records"])
                    if not vals and all_same:continue
                    tag="where."+m[1]
                    more[tag]=format(dec(vals[0]).normalize(),'f') if len(vals)==1 and dec(vals[0]) is not None else str(vals)
                    hints[tag].add(format(dec(m[2]).normalize(),'f'))
                    info.append(dict(source=name,line=body.count("\n",0,m.start())+1,claim=m[0],role=tag,task=m[2],used=vals))
        if order and len(order) == 2 and a["method"] in ("welch", "paired"):
            first, second = (re.escape(x) for x in order)
            for i,j in [(second,first),(first,second)]:
                pattern=r"(?<![A-Za-z0-9_])(" + i + r")\s*(?:组(?:均值)?)?\s*(?:减(?:去)?|minus|−|–|-)\s*(" + j + r")(?![A-Za-z0-9_])"
                for m in re.finditer(pattern,body):
                    # Avoid treating a numeric range, date or identifier as a contrast.
                    pre=body[max(0,m.start()-18):m.start()]
                    if negative(pre) or re.search(r"(勿|非|不要|不得|禁止|错误|不采用)(?:按|取|比较|方向|应|使用|写成|用|是|为|[：:，, ]){0,5}$",pre):
                        continue
                    if not ("减" in m[0] or "minus" in m[0] or re.search(r"(方向|contrast|difference|均值差|比较|差值)[：:=为是按 \t]*$", pre,re.I)):
                        continue
                    hints["order"].add(tuple(m.groups()))
                    info.append(dict(source=name,line=body.count("\n",0,m.start())+1,claim=m.group(),role="order", task=list(m.groups()),used=order))
    for role, vals in hints.items():
        used = tuple(order) if role=="order" else more.get(role,known.get(role))
        if len(vals)==1 and used not in vals:
            findings.append(f"任务中的 {role} 是 {next(iter(vals))}，当前计划为 {used}。请回查原文后修订相应字段")
    explicit = plan.get("confirm", {})
    if explicit:
        keys(explicit, ("x","y","group","order","sql","missing","unit","xunit","where","method"), "confirm")
        need(all(isinstance(x,str) and text(x) for x in explicit.values()), "confirm needs a specific reason")
    d["audit"]["task_checks"] = {"matches":info,"findings":findings,"confirmed":explicit}
    for warning in findings:
        if not any(warning.startswith(("任务中的 "+key+" ","任务中的 "+key+".")) for key in explicit):
            d["issues"].append(warning)


def sql_anchor(src, d, plan, analyses):
    """For record-level queries, reconnect to the base table, never to a second copy of the same JOIN."""
    if not plan.get("sql"):
        return
    meta = d["audit"]["sql_crosscheck"] = {"state":"not established"}
    key = plan.get("key", [])
    if isinstance(key,str):
        key=[key]
    if not key:
        meta["reason"]="no record key"
        return
    measurements = {a[k] for a in analyses for k in ("x","y","group","subject","pair") if a.get(k)}
    measurements.update(k for a in analyses for k in a.get("where",{}))
    metrics = {a[k] for a in analyses for k in ("x","y") if a.get(k)}
    if not metrics:
        return
    p=under(src,plan["input"])
    try:
        with closing(database(p)) as db:
            # Track actual reads, including views. Ignore string literals and comments containing table names.
            used=set()
            def log(action, one, two, schema, view):
                if action == sqlite3.SQLITE_READ and schema == "main":
                    used.add(one)
                return sqlite3.SQLITE_OK
            db.set_authorizer(log)
            try:
                cur=db.execute("EXPLAIN " + plan["sql"],plan.get("params",[]))
                cur.close()
            finally:
                db.set_authorizer(None)
            meta["read_tables"]=sorted(used)
            potential=[]
            for t, in db.execute("SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name"):
                if t not in used:
                    continue
                schema=list(db.execute("PRAGMA table_info("+quote(t)+")"))
                fields=[v[1] for v in schema]
                if set(key).issubset(fields) and metrics.intersection(fields):
                    potential.append((t,fields))
            if len(potential)!=1:
                meta.update(reason="no unique source for keys and readings",candidates=[t for t,_ in potential])
                return
            name,fields=potential[0]
            other=sorted((measurements & set(fields))-set(key))
            projection=key+other
            sql="SELECT "+",".join(map(quote,projection))+" FROM "+quote(name)
            n=db.execute("SELECT count(*) FROM "+quote(name)).fetchone()[0]
            if n>max(200000,len(d["records"])*25):
                meta.update(reason="large parent table, supply independent population or mirror",n=n)
                return
            orig={}
            for row in db.execute(sql):
                identity=tuple(str(x) for x in row[:len(key)])
                if identity in orig or any(not text(x) for x in row[:len(key)]):
                    meta.update(reason="parent key not unique or incomplete",table=name)
                    return
                orig[identity]=row[len(key):]
    except (sqlite3.Error,OSError,Gap) as exc:
        meta["reason"]=str(exc)
        return
    actual=Counter()
    differences=[]
    for record in d["records"]:
        row=record['raw']
        k=tuple(str(row[f]) for f in key)
        actual[k]+=1
        if k in orig:
            for field,b in zip(other,orig[k]):
                u=row[field]
                if field in metrics and dec(u) is not None and dec(u)==dec(b):
                    continue
                if (u is None)!=(b is None) or str(u)!=str(b):
                    differences.append(dict(id=list(k),column=field,query=u,base=b))
    absent=sorted(set(orig)-actual.keys())
    extra=sorted(actual.keys()-set(orig))
    duplicate=sorted(k for k in actual if actual[k]>1)
    mismatch=bool(extra or duplicate or absent)
    meta.update(state="checked",table=name,query=sql,key=key,columns=other,source_n=n,
                selected_n=len(d["records"]),missing=[list(x) for x in absent],extra=[list(x) for x in extra],
                repeated=[list(x) for x in duplicate],differences=differences)
    # A filter may be intentional. Never fill missing rows or undo conversions on the agent's behalf.
    if plan.get("confirm",{}).get("sql"):
        meta["resolution"]=plan["confirm"]["sql"]
        return
    if differences:
        d["issues"].append(f"按键重读 {name}，与查询输出的同名测量或分组有 {len(differences)} 处不同，如 {differences[0]}。检查旧列、别名和转换")
    if mismatch and "population" not in plan and (len(used)>1 or duplicate or extra):
        d["issues"].append(f"关联后对照底表 {name}，缺 {len(absent)} 键、多 {len(extra)} 键、重复 {len(duplicate)} 键。请核查关联或给出独立 population")


def multiset(src, plan, d):
    """Compare occurrence counts over a declared projection. A common key is NOT presumed."""
    m=plan["inventory"]
    keys(m,READ+["fields","missing","basis","authority"],"inventory")
    need("mirror" not in plan,"choose keyed mirror or unkeyed inventory")
    need(text(m.get("basis")) and m.get("authority","review") in ("review","primary"), "inventory needs a scope/basis and authority primary or review")
    fields=m.get("fields")
    need(isinstance(fields,dict) and fields,"inventory.fields maps primary names to other columns")
    try:
        other, meta=table(src,m)
    except Gap as exc:
        d["issues"].append("无法取得按次数核对的第二份原件 "+str(exc))
        return
    from sources import codes_ok
    codes_ok(m.get("missing",{}),meta["columns"])
    specs=[]
    for k,v in fields.items():
        if isinstance(v,str):
            v={"column":v,"type":"text"}
        keys(v,["column","type","scale","offset","primary_scale","primary_offset","decimals"],"inventory."+k)
        j=v.get("column",k)
        need(k in d["sources"]["primary"]["columns"] and j in meta["columns"], "inventory columns "+k+" or "+j+" not present")
        typ=v.get('type','number')
        places=v.get("decimals")
        mul=dec(v.get("scale",1));off=dec(v.get("offset",0))
        source_mul=dec(v.get("primary_scale",1));source_add=dec(v.get("primary_offset",0))
        need(typ in ("text","number") and mul and off is not None and source_mul and source_add is not None,"invalid inventory type or conversion")
        need(places is None or type(places) is int and -12<=places<=20,"inventory decimals must be integer -12..20")
        need(typ=="number" or mul==1 and off==0 and places is None and source_mul==1 and source_add==0, "text fields cannot use numeric rules")
        specs.append((k,j,typ,places,mul,off,source_mul,source_add))

    def signature(row,right):
        v=[]
        for k,j,typ,places,mul,off,source_mul,source_add in specs:
            col=j if right else k
            raw=row[col]
            codes=(m if right else plan).get("missing",{}).get(col,[])
            if missing(raw,codes,typ=="number"):
                v.append(None)
            elif typ=="text":
                v.append(str(raw))
            else:
                x=dec(raw)
                if x is None:
                    raise Gap(f"inventory {col} has nonnumeric value {str(raw)[:80]}")
                with localcontext() as ctx:
                    ctx.prec=1350
                    x=x*mul+off if right else x*source_mul+source_add
                    if places is not None:
                        x=x.quantize(Decimal(1).scaleb(-places),rounding=ROUND_HALF_EVEN)
                    v.append(format(x.normalize(),'f') if x else '0')
        return json.dumps(v,ensure_ascii=False,separators=(',',':'))
    d['sources']['inventory']=meta
    d["inventory_rows"]=other
    first=defaultdict(list);second=defaultdict(list)
    try:
        for rec in d["records"]:first[signature(rec["raw"],False)].append(rec["line"])
        for i,r in enumerate(other,1):second[signature(r,True)].append(i)
    except Gap as exc:
        d["issues"].append(str(exc))
        return
    rows=[]
    for sig in sorted(first.keys()|second.keys()):
        a,b=first.get(sig,[]),second.get(sig,[])
        rows.append(dict(signature=sig,primary=len(a),other=len(b),matched=min(len(a),len(b)),delta=len(b)-len(a),
                         primary_lines=" ".join(map(str,a)),other_lines=" ".join(map(str,b))))
    ok=sum(v["matched"] for v in rows)
    miss=sum(max(0,-v["delta"]) for v in rows)
    plus=sum(max(0,v["delta"]) for v in rows)
    need(ok+miss==len(d["records"]) and ok+plus==len(other),"inventory accounting failed")
    d['inventory_rows_summary']=rows
    d['audit']['inventory']=dict(fields=list(fields),rules=fields,matched=ok,missing=miss,extra=plus,distinct_primary=len(first),
                               authority=m.get("authority","review"),same_patterns=(first.keys()==second.keys()),
                               distinct_other=len(second),patterns_different=sum(v['delta']!=0 for v in rows),basis=m['basis'])
    if (miss or plus) and m.get('authority')!='primary':
        d['issues'].append("两份投影的出现次数不符，需核实主来源与适用范围")
