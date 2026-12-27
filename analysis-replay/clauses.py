"""Quote explicit requests for the start screen. These suggestions never enter a calculation automatically."""
from __future__ import annotations
import re
from collections import defaultdict

_ROLES={
    "y":r"主测量列|主结果列|主结局列|响应变量|因变量|纵轴|primary outcome|outcome column|response column|y[- ]axis",
    "x":r"自变量列|自变量|预测变量|横轴|predictor column|x[- ]axis",
    "key":r"主键|唯一(?:文本|记录|样本|观测)?编号(?:列)?|唯一记录键|记录主键|primary key|unique (?:row |sample |record )?id",
    "group":r"分组字段|分组变量|分组列|组别列|分组|组|grouping column|group column|group variable",
    "pair":r"配对编号(?:列)?|配对字段|配对键|配对列|pairing key|pair id",
}
_TESTS={
    "welch":r"(?:双侧\s*)?Welch\s*(?:t\s*检验|t[ -]?test)",
    "paired":r"(?:双侧\s*)?配对\s*t\s*检验|paired t[ -]?test",
    "anova":r"(?:经典)?单因素方差分析|one[ -]way anova",
    "welch_anova":r"Welch\s*(?:单因素方差分析|(?:one[ -]way )?ANOVA)",
    "pearson":r"Pearson\s*(?:相关|correlation)|皮尔逊相关",
    "spearman":r"Spearman\s*(?:秩?相关|(?:rank )?correlation)|斯皮尔曼秩相关",
    "linear":r"(?:含截距的?)?一元(?:最小二乘)?(?:线性)?回归|simple linear regression",
    "describe":r"描述统计|描述性统计|descriptive statistics",
}

def clauses(documents):
    for name,content in documents:
        if len(content)>50000:continue
        if name=="README.md" or name.lower().endswith((".csv",".json",".tsv",".yml",".yaml")):continue
        if any(sign in content for sign in (chr(96)*3,"~~~","例如","示例","样例","假设","假如","如果","不要","不得","禁止",
                                            "不采用","不用","不应","无需","别用","以前","原计划","反例","取消","弃用","作废","多终点","旧稿")):continue
        if re.search(r"若|(?:仅)?当.{0,45}时|否则|在.{0,45}(?:情况下|时)|比如|不再|先前|曾经|可考虑|按需|可选方案|已废止",content):continue
        if re.search(r"\b(?:example|instead|avoid|if|not|never|ignore|hypothetical|superseded|previous|deprecated|obsolete|when|unless|otherwise|historically|prior|old|conditional)\b",content,re.I):continue
        for line,s in enumerate(content.splitlines(),1):
            if re.search(r"[?？]|^ *[>|]",s):continue
            for part in re.split(r"[，,。；;！!]|\.(?=\s|$|[A-Z][a-z]{1,18} )",s.replace(chr(96),"").replace("−","-")):
                part=part.strip()
                if not part or len(part)>180:continue
                yield name,line,part


def task_text(name):
    return name in ("task.md","case.json#task","case.json#request","case.json#instruction","case.json#question")


def requested_method(part):
    """Only match whole imperative clauses. One article or comparison may name several methods."""
    for key,test in _TESTS.items():
        if re.fullmatch(r"(?:用|采用|要求|请使用|使用|进行|检验方法为|方法为|apply |use |run |perform )\s*(?:"+test+")",part,re.I):
            return key


def dictionary_rows(documents):
    """Literal field rows from a referenced data dictionary. Never parse the measurement file as instructions."""
    import csv,io
    from sources import strict_json
    for name,content in documents:
        origin=name.lower()
        inline=origin in ("case.json#dictionary","case.json#data_dictionary")
        if len(content)>50000 or not (inline or origin.endswith((".json",".csv",".tsv"))):continue
        try:
            if origin.endswith((".csv",".tsv")):
                rows=csv.DictReader(io.StringIO(content,newline=""),delimiter="\t" if origin.endswith(".tsv") else ",",strict=True)
                labels=rows.fieldnames or []
                if len(labels)!=len(set(labels)):continue
                items=[(rows.line_num,r) for r in rows]
            else:
                obj=strict_json(content)
                data=obj.get("columns",obj) if isinstance(obj,dict) else obj
                if isinstance(data,dict):
                    data=[dict(d,name=k) for k,d in data.items() if isinstance(d,dict) and d.get("name",k)==k]
                if not isinstance(data,list):continue
                items=[(None,r) for r in data]
        except (ValueError,TypeError,csv.Error,RecursionError):continue
        if len(items)>500:continue
        for line,r in items:
            if not isinstance(r,dict) or None in r:continue
            def one(*keys):
                vals=[r[k] for k in keys if k in r]
                return vals[0].strip() if len(vals)==1 and isinstance(vals[0],str) else ""
            col=one("name","field","column","字段名","列名")
            role=one("role","角色").casefold()
            unit=one("unit","单位")
            if not col or len(col)>120 or len(role)>50:continue
            for key in ("missing_code","missing_codes","缺失码","缺测码"):
                if key not in r:continue
                values=r[key] if isinstance(r[key],list) else [r[key]]
                for token in values:
                    if type(token) not in (str,int,float) or not str(token).strip():continue
                    tok=str(token).strip()
                    if len(tok)<=60:yield name,line,col+" · "+key+"="+tok,col,"missing",tok
            if not re.fullmatch(r"[a-zA-ZµμΩ°%²³⁻¹0-9⋅·*/^−-]{1,36}",unit):unit=""
            tag={"primary_key":"key","key":"key","主键":"key","pair_id":"pair","pair":"pair","配对编号":"pair",
                 "y":"y","response":"y","primary_outcome":"y","主测量列":"y","因变量":"y",
                 "x":"x","predictor":"x","自变量":"x","group":"group","分组":"group",
                 "reference_only":"restricted","audit_only":"restricted","qc_only":"restricted",
                 "validation_only":"restricted","deprecated":"restricted","仅供核对":"restricted","仅供参考":"restricted"}.get(role)
            if tag:
                statement=col+" · "+role+(" · "+unit if unit else "")
                yield name,line,statement,col,tag,unit


def restricted_use(documents,column,columns):
    """Separate explicit 'reference only' directions from an ambiguous name such as value_old."""
    import json
    field=r"(?<![A-Za-z0-9_.-])"+re.escape(column)+r"(?![A-Za-z0-9_-])"
    suffix=(r"\s*(?:列|字段)?\s*(?:为|是|:|：|,|，)?\s*(?:(?:仅|只)(?:供|作|做|用于|保留作|保留做)?"
            r"(?:复核|核查|校验|核对|校对|回看|参考|备查|存档|比对|质控|质量控制|审计)|"
            r"(?:is\s+)?(?:for\s+)?(?:audit|cross[- ]check|quality control|validation|reference|archival)\s+only)\s*(?=[,.;；，。\n]|$)")
    strong=re.compile(field+suffix,re.I)
    paired=re.compile(r"(?:校对值|核对值|备份列|校验列|历史列|旧测量列|旧读数|历史读数|校对列)\s*(?:为|是|:|：)?\s*"+field)
    replacement=re.compile(r"(?:本次|报告|分析|计算)?\s*(?:以|使用|请报告|请用|采用)\s*([\w./-]{1,90})\s*(?:为准|的结果|作为主测量|为主|计算|作为主值)\s*(?=[。；;\n]|$)")
    for name,content in documents:
        if len(content)>50000 or name=="README.md" or column not in content:continue
        if name.endswith(("#dictionary","#data_dictionary",".json")):
            try:obj=json.loads(content)
            except (ValueError,RecursionError):obj=None
            if isinstance(obj,dict):
                items=obj.get('columns',obj)
                rows=items if isinstance(items,list) else ([dict(d,name=k) for k,d in items.items() if isinstance(d,dict)] if isinstance(items,dict) else [])
                for item in rows:
                    if isinstance(item,dict) and item.get('name')==column and item.get('role') in (
                            "reference_only","audit_only","qc_only","validation_only","deprecated"):
                        yield dict(source=name,line=None,claim=column+" role="+item["role"],role="y",task="restricted",used=column)
                continue
        if any(x in content for x in ("例如","假设","示例","如果","假如","旧稿","并非","不再","原计划","作废","反例","若","~~~",chr(96)*3)):continue
        if re.search(r"\b(?:example|unless|if|not|formerly|previously|hypothetical)\b",content,re.I):continue
        for i,raw in enumerate(content.splitlines(),1):
            line=raw.replace(chr(96),"")
            if len(line)>1500 or re.search(r"原先|先前|过去|以前|曾经|不是|不要|本次改|不应|变更为|[?？]|^ *[>|]",line):continue
            m=strong.search(line)
            if m and m[0].startswith(column):
                yield dict(source=name,line=i,claim=m[0],role="y",task="restricted",used=column)
                continue
            m=paired.search(line)
            if m:
                for r in replacement.finditer(line):
                    if r[1] in columns and r[1]!=column and abs(m.start()-r.start())<100:
                        yield dict(source=name,line=i,claim=m[0]+" … "+r[0],role="y",task="restricted",used=column)
                        break


def ready_draft(clues):
    if not clues or clues["conflicts"] or clues.get("review"):return
    p=clues["fields"]
    if not all(p.get(k) for k in ("key","y","method","unit")):return
    m=p["method"]
    if m in ("welch","anova","welch_anova","paired") and "group" not in p:return
    if m in ("welch","paired") and "order" not in p:return
    if m=="paired" and "pair" not in p:return
    if m in ("pearson","spearman","linear") and not ("x" in p and "xunit" in p):return
    return dict(clues["read"],**p)


def explicit_plan(root,overview,metadata,documents):
    """Return a reviewable draft from literal instructions for one unambiguous, small table."""
    from sources import Gap,table,text,dec
    options=overview["source_options"]
    tables=set(overview["tables"])-{overview.get("dictionary_file")}
    if len(options)!=1 or len(tables)!=1 or overview.get("views"):return
    if overview.get("dictionary_file") and overview["dictionary_file"] not in documents:return
    raw=options[0]
    f=raw["input"]
    meta=metadata[f]
    n=meta.get("n",overview['tables'][f].get("n",0))
    if "table" in raw:n=meta['tables'][raw['table']]['rows']
    if "sheet" in raw:n=meta['sheets'][raw['sheet']]['rows_including_header']
    if not n or n>15000 or meta["bytes"]>10_000_000:return
    if not documents or sum(map(len,documents.values()))>50000:return
    width=len(meta.get('columns',[]))
    if 'table' in raw:width=len(meta['tables'][raw['table']]['columns'])
    if 'sheet' in raw:width=len(meta['sheets'][raw['sheet']]['first_row'])
    if width>200 or n*width>350000:return
    try:rows,info=table(root,raw)
    except (OSError,ValueError,TypeError,KeyError,ImportError,Gap):return
    cols=set(info["columns"])
    evidence=defaultdict(dict)
    label=r"([\w./-]{1,90})"
    sep=r"\s*(?:是|为|选用|取|:|：|=| is | equals )\s*"
    def add(key,value):
        evidence[key].setdefault(value,[name,line,part])
    restrictions=set()
    for name,line,part,column,role,unit in dictionary_rows(documents.items()):
        if column not in cols:continue
        if role=="missing":add("missing."+column,unit)
        elif role=="restricted":restrictions.add(column)
        else:
            add(role,column)
            if unit and role in ("x","y"):add("units."+column,unit)
    for name,line,part in clauses(documents.items()):
        for key,prefix in _ROLES.items():
            role="(?:"+prefix+")"
            m=re.fullmatch(role+sep+label,part,re.I) or re.fullmatch(label+sep+role,part,re.I)
            if m and m[1] in cols:add(key,m[1])
        m=re.fullmatch(r"(?:同一|每个|每一)\s*"+label+r"\s*在\s*"+label+r"\s*(?:和|与|及|、)\s*"+label+
                       r"\s*各(?:有一次读数|测一次|一次|测量一次)",part)
        if m and m[1] in cols and m[2]!=m[3]:add("visits",(m[1],m[2],m[3]))
        if task_text(name):
            method=requested_method(part)
            if method:add("method",method)
            m=re.fullmatch(r"(?:均值差|比较方向|差值方向|方向|mean difference|contrast)\s*(?:为|是|按|取|:|：|=|is)\s*"+label+
                           r"\s*(?:组(?:均值)?)?\s*(?:减去|减|minus|–|-)\s*"+label,part,re.I)
            if m:add("contrast",(m[1],m[2]))
            m=re.fullmatch(r"(?:(?:只|仅)比较|compare only )\s*"+label+r"\s*(?:与|和|及|、| and )\s*"+label,part,re.I)
            if m and m[1]!=m[2]:add("subset",tuple(sorted((m[1],m[2]))))
        m=re.fullmatch(label+r"\s*(?:的)?(?:单位|units?)"+sep+r"([a-zA-ZµμΩ°%²³⁻¹0-9⋅·*/^−-]{1,36})",part,re.I)
        if m and m[1] in cols:add("units."+m[1],m[2])
        m=re.fullmatch(label+r"\s*(?:中|列中|:|：)\s*([+-]?\d+(?:\.\d+)?)\s*(?:表示|代表|为|means)\s*(?:缺失|缺测|未测|missing)",part,re.I)
        if m and m[1] in cols and dec(m[2]) is not None:add("missing."+m[1],m[2])
    hints={};refs={};conflict=[]
    def copy(key,target=None,valid=lambda v:True,convert=lambda v:v):
        target=target or key
        vals=evidence.get(key,{})
        if len(vals)>1:conflict.append(target)
        if len(vals)!=1:return
        v,origin=next(iter(vals.items()))
        if not valid(v):return
        hints[target]=convert(v)
        refs[target]=origin
    def values(c):return [text(v[c]) for v in rows]
    def unique(c):
        v=values(c)
        return all(v) and len(set(v))==len(rows)
    copy("key",valid=unique)
    copy("method")
    method=hints.get("method")
    copy("y")
    if method in ("welch","paired","anova","welch_anova"):
        copy("group")
        if hints.get("group") and method in ("welch","paired"):
            levels=set(values(hints["group"]))
            copy("contrast","order",lambda both:len(set(both))==2 and set(both)<=levels,list)
        if evidence.get("subset") and hints.get("order"):
            if set(evidence["subset"])!={tuple(sorted(hints["order"]))}:conflict.append("include")
            elif set(hints["order"])!=levels-{""}:
                copy("subset","include",convert=lambda selected:list(hints["order"]))
        if method=="paired":
            if "order" in hints:
                for (pair,u,v),origin in evidence.get("visits",{}).items():
                    repeated=defaultdict(list)
                    for pid,level in zip(values(pair),values(hints["group"])):
                        if level in hints["order"]:repeated[pid].append(level)
                    if ({u,v}==set(hints["order"]) and "" not in repeated and len(repeated)>=2 and
                        all(sorted(group)==sorted([u,v]) for group in repeated.values())):
                        evidence["pair"].setdefault(pair,origin)
                    else:conflict.append("pair")
            copy("pair",valid=lambda c:all(values(c)) and not unique(c))
    if method in ("pearson","spearman","linear"):copy("x")
    for axis,measure in (("x","xunit"),("y","unit")):
        if axis in hints:
            c=hints[axis]
            copy("units."+c,measure)
            k="missing."+c
            if k in evidence:
                if len(evidence[k])==1:
                    marker,origin=next(iter(evidence[k].items()))
                    if any(v==marker or dec(marker) is not None and dec(v)==dec(marker) for v in values(c)):
                        hints.setdefault("missing",{})[c]=[marker];refs[k]=origin
                else:conflict.append(k)
    if not hints and not conflict:return
    roles=[hints[k] for k in ("key","x","y","group","pair") if k in hints]
    if len(set(roles))!=len(roles):return
    review=[]
    if hints.get("y") and (hints["y"] in restrictions or next(restricted_use(documents.items(),hints["y"],cols),None)):
        review.append("待核测量在材料中另有限定用途，请回查权威字段。")
    if hints.get("order") and "include" not in hints and set(hints["order"])!=levels-{""}:
        review.append("指定方向只涉及部分组。先核定样本范围，需要时给 include。")
    def requirements(body):
        # A literal instruction to skip follow-up comparisons is compatible with the omnibus-only default.
        if method not in ("anova","welch_anova"):return body
        return re.sub(r"(^|[，,。；;\n])\s*(?:无|不做|不进行)(?:后续)?两两(?:检验|比较)\s*(?=[，,。；;\n]|$)",r"\1",body)
    if any(re.search(r"(?:仅|只)(?:纳入|保留|筛选|分析|取用)|筛选|过滤|剔除|限定|排除|技术复测|插补|去重|分层|两两|事后比较|"
                     r"\b(?:filter|include only|restrict|exclude|subset|impute|aggregate|post[ -]hoc|stratify|deduplicate|pairwise)\b",requirements(v),re.I)
           for k,v in documents.items() if k!="README.md"):
        review.append("另有筛选、预处理或分析要求。按原文写完整计划。")
    return dict(read=raw,fields=hints,quotes=refs,conflicts=conflict,review=review,
                check="原文片段仅供核对，须补齐任务要求。核准独立性、组序、缺测规则和筛选，不自动运行。")
