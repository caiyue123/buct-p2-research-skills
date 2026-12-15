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
        require(group and anchor and anchor in key(quote),"missing measurement group in quote")
        v=dec(row["value"])
        require(v.is_finite() and v in amounts(quote),"missing measurement value in source excerpt")
        unit=unit_key(row["unit"])
        metric,condition=key(row["metric"]),key(row["condition"])
        require(metric and condition and unit,"supply metric, unit and conditions")
        label=(group,metric,condition)
        require(label not in facts,"ambiguous group in measurement context")
        facts[label]=(v,unit,idx)
    return facts


def evaluate(page,slide):
    results=[]
    def add(obj,state,reason,**details):
        results.append(dict(object=obj,status=state,reason=reason,**details))
    facts=references(page)
    named=defaultdict(set)
    for source in page["sources"]:
        for group,val,unit in pairs(source["quote"]):
            if unit: named[key(group)].add((val,unit))
    for (group,metric,condition),(val,unit,idx) in facts.items():
        named[group].add((val,unit))
        add("source","review","confirm row, header, unit and condition",group=group,
            metric=metric,condition=condition,source=idx,value=str(val),unit=unit)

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
        delta=a[0]-b[0]
        add("claim","match" if dec(op["value"])==delta else "conflict",
            "left minus right",computed=str(delta),unit=a[1],left=op["left"],right=op["right"])
        for where in op.get("show_in",[]):
            text=page["claim"] if where=="claim" else dict(fields(slide))[str(where)]
            seen={(dec(x),unit_key(u)) for x,u in re.findall(
                r"(?<![0-9.])("+NUM+r")\s*("+re.escape(a[1])+r")(?![A-Za-z])",text)}
            if (abs(delta),a[1]) not in seen and (delta,a[1]) not in seen:
                add(where,"conflict","recheck displayed difference",computed=str(delta),unit=a[1])
    # Flag the precise passage, not a generic warning on every slide. A human checks direction,
    # scope, uncertainty, negative statements and comparisons against the actual passage.
    for obj,text in [("claim",page["claim"]),*fields(slide)]:
        for line in re.split(r"[。；！？\n]",text):
            for reason,pattern in CAUTIONS:
                if re.search(pattern,line,re.I):
                    add(obj,"review",reason,excerpt=line[:200])
    return results
