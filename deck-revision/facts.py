"""Object-level checks. A number in an excerpt is not proof of a scientific conclusion."""
import re
from collections import defaultdict
from decimal import Decimal
from evidence import NUM, UNIT, dec, compare, unit_key, pairs, fields

VALUE=re.compile(r"("+NUM+r")\s*("+UNIT+r"(?:[/·]"+UNIT+r")*)?")
CAUTIONS=[
    ("inference",r"显著|[pP]\s*[<≤=>]\s*0?\.\d+|significan\w*|因果|导致"),
    ("replication",r"样本量|每组.{0,12}\d+\s*(?:片|人|个|例|次|只)|\bn\s*=\s*\d+|replicates?"),
    ("comparison",r"高于|低于|更高|更低|较高|较低|优于|超过|相差|提升|增加了|降低了|higher|lower|faster|outperform"),
]


def require(ok,msg):
    if not ok: raise ValueError(msg)


def key(s):
    return " ".join(str(s).casefold().split())


def amounts(quote):
    return {dec(v) for v in re.findall(r"(?<![0-9.])("+NUM+r")(?![0-9]|\.[0-9])",quote)}


def references(page):
    """Keep separate conditions and metrics separate, even for the same sample."""
    facts={}
    for row in page.get("measures",[]):
        idx=row["source"]
        require(type(idx)==int and 0<=idx<len(page["sources"]),"measurement source index")
        quote=page["sources"][idx]["quote"]
        group=key(row["group"])
        anchor=key(row.get("source_group",row["group"]))
        # Extractors disagree about spaces around ±. Never join digits, change a sign or merge words.
        joined=lambda s:re.sub(r'\s*±\s*','±',s)
        require(group and anchor and joined(anchor) in joined(key(quote)),"missing measurement group in quote")
        v=dec(row["value"])
        require(v.is_finite() and v in amounts(quote),"missing measurement value in source excerpt")
        unit=unit_key(row["unit"])
        metric,condition=key(row["metric"]),key(row["condition"])
        require(metric and condition and unit,"supply metric, unit and conditions")
        label=(group,metric,condition)
        require(label not in facts,"ambiguous group in measurement context")
        facts[label]=(v,unit,idx)
    return facts


def _spec(page,row):
    return {**(page.get("table_anchor") or {}),**(row.get("anchor") or {})}


def _source(page,row,base):
    """Read without an expected value. Unsupported or non-unique geometry cannot certify a reading."""
    spec=_spec(page,row)
    if not spec:
        return "review","confirm row, header, unit and condition",{}
    from anchors import locate
    from pathlib import Path
    src=page["sources"][row["source"]]
    try:
        require(base is not None,"supply plan directory")
        spec.setdefault("row",row.get("source_group",row["group"]))
        spec.setdefault("metric",row["metric"])
        require("unit" not in spec or unit_key(spec["unit"])==unit_key(row["unit"]),
                "check anchor and measure unit")
        spec["unit"]=row["unit"]
        record=locate(Path(base)/src["file"],src["page"],**spec)
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as e:
        return "review","check original PDF table: "+str(e)[:180],{}
    state="match" if dec(row["value"])==dec(record["value"]) else "conflict"
    return state,"PDF table cell",{"anchor":record}


def _mention(name):
    # Avoid matching a short Latin identifier inside a longer model or sample name.
    return r"(?<![a-zA-Z0-9_])"+re.escape(str(name))+r"(?![a-zA-Z0-9_])"


def _group(row):
    aliases=row.get("aliases",[])
    require(isinstance(aliases,list) and all(isinstance(a,str) and a.strip() for a in aliases),
            "aliases must be a list of group names")
    return "(?:"+"|".join(_mention(n) for n in [row["group"],*aliases])+")"


def _peers(spec,sentence):
    target=spec.get("column")
    if not target:
        return set()
    return {key(n) for n in [target,*spec.get("peers",[])]
            if n and re.search(_mention(n),sentence,re.I)}


HEDGE=re.compile(r"历史|曾经|原始|此前|曾为|旧值|旧版|当初|初测|原为|原稿|误写|误录|并非|不是|未必|不应|"
                 r"不同于|预期|假设|例如|大约|约为|至少|至多|[<>≈±≤≥?？]|"
                 r"\b(?:old|prior|previously|previous|before|initially|not|never|about|approx|reported)\b",re.I)
READING=re.compile(r"(?:的)?\s*(?:耗时|用时|耗费|持续|延迟|时间|电压|压力|读数|测量值|数值|结果|"
                   r"took|takes?|measured|latency|time|value)?\s*(?:为|是|达|[:：=]|is|of|was)?\s*",re.I)


def _readings(page,slide,add):
    """Only simple, explicit group + value statements can be contradicted without interpretation."""
    measures=page.get("measures",[])
    if not measures:
        return
    for obj,text in [("claim",page["claim"]),*fields(slide)]:
        if obj not in ("notes","claim") and "[" in obj:
            continue
        if obj=='notes' and '百分之' in text:
            from spoken_readings import normalize_rates
            text=normalize_rates(text)
        for sentence in re.split(r"[。；;\n]|\.\s+",text):
            for phrase in re.split(r"，|,(?!\d)",sentence):
                for hit in re.finditer(r"(?<![a-zA-Z0-9.])("+NUM+r")\s*("+UNIT+r"(?:[/·]"+UNIT+r")*)(?![a-zA-Z0-9/·^])",phrase):
                    if re.match(r"\s*(?:less|more|lower|higher|faster|slower)\b",phrase[hit.end():],re.I):
                        continue
                    v,u=dec(hit[1]),unit_key(hit[2])
                    possible=[]
                    for row in measures:
                        for m in re.finditer(_group(row),phrase[:hit.start()],re.I):
                            if READING.fullmatch(phrase[m.end():hit.start()]):
                                possible.append(row)
                    if not possible:
                        if any(_spec(page,r) and unit_key(r["unit"])==u and re.search(_group(r),phrase,re.I)
                               for r in measures) and not re.search(
                                   r"多用|少用|相差|差值|多耗|少耗|高了|低了|higher|lower|less|more",phrase,re.I):
                            add(obj,"review","confirm measurement wording",excerpt=phrase[:200])
                        continue
                    targets={(dec(row["value"]),unit_key(row["unit"])) for row in possible}
                    state=compare(v,u,targets)
                    row=possible[0]
                    spec=_spec(page,row)
                    peers=_peers(spec,sentence)
                    if (len(possible)!=1 or HEDGE.search(sentence) or re.search(r"比|相比|than\b",phrase,re.I) or
                        (peers and peers!={key(spec["column"])}) or
                        (state=="conflict" and not (spec or row.get("aliases")))):
                        state="review"
                    add(obj,state,"spoken or written measurement",excerpt=phrase[:200],group=row["group"],
                        value=str(v),unit=u,expected=sorted([str(n),s] for n,s in targets))


def _comparison(rows,delta,unit,where,text,add):
    """Check an explicitly targeted comparison, including its subject, direction and stated context."""
    low=r"少用|少耗时|少耗|缩短了?|更低|减少了?|低了?|少了?|less|lower"
    high=r"多用|多耗时|多耗|延长了?|更高|增加了?|高了?|多了?|more|higher"
    amount=r"(?<![0-9.])("+NUM+r")\s*"+re.escape(unit)+r"(?![a-zA-Z0-9/·^])"
    for line in re.split(r"[。；;\n]|\.\s+",text):
        if not any(abs(dec(m[1]))==abs(delta) for m in re.finditer(amount,line)):
            continue
        ambiguous=bool(HEDGE.search(line)) or len(list(re.finditer(amount,line)))>1
        spec=rows[0][1]
        markers=_peers(spec,line)
        if markers and markers!={key(spec["column"])}:
            state="review" if ambiguous or len(markers)>1 else "conflict"
            add(where,state,"comparison column",expected=spec["column"],observed=sorted(markers),excerpt=line[:200])
        found=False
        for i,(row,_) in enumerate(rows):
            subject=_group(row)
            comparator=_group(rows[1-i][0])
            prefix=subject+r"\s*(?:(?:比|较)\s*"+comparator+r")?\s*(?:(?:的)?(?:延迟|耗时|用时|数值|读数)|is|was|took|takes?)?\s*"
            for direction,sign in ((low,-1),(high,1)):
                m=re.search(prefix+r"(?:"+direction+r")\s*(?:by\s*)?"+amount,line,re.I)
                if not m:
                    m=re.search(prefix+amount+r"\s*(?:"+direction+r")\b",line,re.I)
                if not m or re.search(r"(?:比|较|than)\s*$",line[:m.start()],re.I):
                    continue
                found=True
                value=dec(m[1])
                expected=-delta if i else delta
                state="match" if sign*value==expected and expected!=0 else "conflict"
                if (ambiguous or value<0 or len(markers)>1 or abs(value)!=abs(delta)
                        or any(re.fullmatch(_group(rows[1-i][0]),a,re.I)
                               for a in [row["group"],*row.get("aliases",[])])):
                    state="review"
                add(where,state,"comparison direction and magnitude",subject=row["group"],
                    expected_signed=str(expected),observed_signed=str(sign*value),unit=unit,excerpt=line[:200])
        if not found and re.search(r"少用|多用|更高|更低|缩短|延长|更快|更慢|\b(?:less|more|higher|lower|faster|slower)\b",line,re.I):
            add(where,"review","confirm comparison subject and direction",excerpt=line[:200])


def evaluate(page,slide,base=None):
    results=[]
    def add(obj,state,reason,**details):
        results.append(dict(object=obj,status=state,reason=reason,**details))
    facts=references(page)
    named=defaultdict(set)
    for source in page["sources"]:
        for group,val,unit in pairs(source["quote"]):
            if unit: named[key(group)].add((val,unit))
    rows_by_id={(key(m["group"]),key(m["metric"]),key(m["condition"])):m for m in page.get("measures",[])}
    for (group,metric,condition),(val,unit,idx) in facts.items():
        named[group].add((val,unit))
        state,reason,record=_source(page,rows_by_id[group,metric,condition],base)
        add("source",state,reason,group=group,metric=metric,condition=condition,
            source=idx,value=str(val),unit=unit,**record)
    _readings(page,slide,add)

    def check(obj,group,value,unit,metric=None):
        subset=[(v,u) for (g,m,c),(v,u,idx) in facts.items() if
                g==group and (not metric or m==key(metric))]
        refs=set(subset) if subset else named.get(group,set())
        if len(refs)!=1 or len(subset)>1 or not unit:
            state="review"
        else:
            state=compare(value,unit,refs)
        add(obj,state,"group and measurement",group=group,value=str(value),unit=unit,
            expected=sorted([str(a),b] for a,b in refs))

    for item in slide["shapes"]:
        rows=item.get("table",[])
        if rows:
            options=page.get("table_map",{}).get(str(item["id"]),{})
            group_column=options.get("group",0)
            for i,row in enumerate(rows[1:],1):
                group=key(row[group_column])
                for j,cell in enumerate(row):
                    if j==group_column: continue
                    mat=VALUE.fullmatch(cell.strip())
                    if not mat: continue
                    head=rows[0][j].strip()
                    label=re.search(r"[（(]([^()（）]+)[）)]\s*$",head)
                    unit=unit_key(mat[2] or (label[1] if label else ""))
                    if not unit and not options: continue
                    metric=options.get("metrics",{}).get(str(j))
                    if not metric and len(row)>2 and len([c for c in row if VALUE.fullmatch(c.strip())])>1:
                        add(f'{item["id"]}[{i},{j}]',"review","map numeric columns to metrics",header=head)
                        continue
                    check(f'{item["id"]}[{i},{j}]',group,dec(mat[1]),unit,metric)
        chart=item.get("chart",{})
        if chart and facts:
            axis=item.get("axis_label","")
            unit=re.search(r"[（(]([^()（）]+)[）)]\s*$",axis)
            for metric,values in chart["series"]:
                for group,value in zip(chart["categories"],values):
                    if value is not None:
                        check(item["id"],key(group),dec(value),unit_key(unit[1] if unit else axis),metric)

    for op in page.get("differences",[]):
        metric=key(op["metric"])
        condition=key(op["condition"])
        a,b=(facts.get((key(op[k]),metric,condition)) for k in ("left","right"))
        require(a and b and a[1]==b[1]==unit_key(op["unit"]),"difference needs same condition, metric and unit")
        pair=[rows_by_id[key(op[k]),metric,condition] for k in ("left","right")]
        bound=[(row,_spec(page,row)) for row in pair]
        different=any(bound[0][1].get(k)!=bound[1][1].get(k) for k in ("column","subrow","metric"))
        if different:
            add("claim","review","check different source conditions for this comparison")
        delta=a[0]-b[0]
        add("claim","match" if dec(op["value"])==delta else "conflict",
            "left minus right",computed=str(delta),unit=a[1],left=op["left"],right=op["right"])
        for where in op.get("show_in",[]):
            text=page["claim"] if where=="claim" else dict(fields(slide))[str(where)]
            if where=='notes' and a[1]=='%':
                from spoken_readings import normalize_pp
                text=normalize_pp(text)
            # Subtracting rates reported in percent gives percentage points, not a relative change.
            display_unit=(r"(?:个百分点|百分点|percentage\s+points?|p\.?p\.?)" if a[1]=="%" else re.escape(a[1]))
            hits=list(re.finditer(r"(?<![0-9.])("+NUM+r")\s*("+display_unit+r")(?![A-Za-z])",text,
                re.I if a[1]=="%" else 0))
            seen={(dec(m[1]),a[1]) for m in hits}
            if (abs(delta),a[1]) not in seen and (delta,a[1]) not in seen:
                add(where,"conflict","recheck displayed difference",computed=str(delta),unit=a[1])
            elif not different:
                for display in sorted({m[2] for m in hits if abs(dec(m[1]))==abs(delta)}):
                    _comparison(bound,delta,display,where,text,add)
    # Flag the precise passage, not a generic warning on every slide. A human checks direction,
    # scope, uncertainty, negative statements and comparisons against the actual passage.
    for obj,text in [("claim",page["claim"]),*fields(slide)]:
        for line in re.split(r"[。；！？\n]",text):
            for reason,pattern in CAUTIONS:
                if re.search(pattern,line,re.I):
                    add(obj,"review",reason,excerpt=line[:200])
    return results
