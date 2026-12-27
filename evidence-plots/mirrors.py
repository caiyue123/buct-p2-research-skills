"""Read-only comparisons that travel with the plotting program. Never concatenate exports."""
from records import read,write,need,digest,safe
from pathlib import Path
import json
from brief import mirror

def inspect_pair(spec,src):
    need(isinstance(spec,dict) and not set(spec)-{"first","second","key","fields","blank_as_null","require_match"},
         "A mirror needs first, second, key, fields and optionally blank_as_null / require_match")
    need(all(k in spec for k in ("first","second","key","fields")),"Missing mirror settings")
    for k in ("blank_as_null","require_match"):
        need(k not in spec or type(spec[k]) is bool,k+" must be true or false")
    a,b=spec["first"],spec["second"]
    need(all(isinstance(x,dict) and x.get("input") and not set(x)-{"input","table","sheet","sep","encoding"} for x in (a,b)),
         "Give each export as an object with input and optionally table, sheet, sep or encoding")
    keys=spec["key"] if isinstance(spec["key"],list) else [spec["key"]]
    fields=spec["fields"]
    need(keys and all(isinstance(n,str) and n for n in keys) and len(set(keys))==len(keys),"Use one or more unique key fields")
    need(isinstance(fields,dict) and fields and set(fields.values())<={"number","text"},"Map compared fields to number or text")
    files=[safe(src,x["input"]) for x in (a,b)]
    need(files[0]!=files[1] or (a.get("table"),a.get("sheet"))!=(b.get("table"),b.get("sheet")),
         "Select two distinct exports or tables")
    before=[digest(f) for f in files]
    result=mirror(src,a,b,keys,fields,spec.get("blank_as_null",False))
    need(before==[digest(f) for f in files],"Source changed while comparing exports")
    return json.loads(json.dumps(dict(**result,key=keys,first=a,second=b,sha256=before,blank_as_null=spec.get("blank_as_null",False),
          require_match=spec.get("require_match",True)),ensure_ascii=False,allow_nan=False,default=str))

def prose(report,zh):
    tr=lambda en,cn:cn if zh else en
    lines=["# "+tr("Source comparisons","来源逐键核对"),"",
           tr("Only listed fields are compared. The exports are never pooled.",
              "仅核对所列字段。每张图仍从其指定的数据表取数，两份导出不合并。"),""]
    for i,c in enumerate(report,1):
        same=c["matches_on_compared_columns"]
        lines+=["## "+str(i)+". "+(tr("Agreement on selected fields","指定字段一致") if same else tr("Difference found","发现差异")),""]
        for j,side in enumerate(["first","second"]):
            ref=c[side]
            parts=[str(ref[k]) for k in ("input","table","sheet") if k in ref]
            lines+=["- "+" · ".join(parts)+" · "+str(c[side+"_rows"])+" "+tr("rows","行")+" · SHA-256 "+c["sha256"][j]]
        lines+=["",tr("Key","键")+"  "+", ".join(c["key"])+" · "+tr("Compared fields","核对字段")+"  "+", ".join(k+" ("+fmt+")" for k,fmt in c["columns"].items()),"",
                tr("Only in first","仅首表")+" "+str(c["first_only"])+" · "+tr("Only in second","仅次表")+" "+str(c["second_only"])+" · "+
                tr("Matched keys","共同键")+" "+str(c["first_rows"]-c["first_only"])+" · "+tr("Discrepant cells","不一致单元格")+" "+str(sum(c["differences"].values())),"",
                tr("Empty text counts as NULL." if c["blank_as_null"] else "Empty text is distinct from NULL.",
                   "空字符串与 NULL 等同。" if c["blank_as_null"] else "空字符串与 NULL 分开记录。"),""]
    lines+=[tr("[Rules, counts and discrepancy examples](reconciliation.json)","[口径、计数和差异示例](reconciliation.json)"),""]
    return "\n".join(lines)

def attach(config,src,base,out=None,verify=False):
    if "mirrors" not in config:return [],[]
    specs=config["mirrors"]
    need(isinstance(specs,list) and specs,"mirrors expects a nonempty list of pair specifications")
    rows=[inspect_pair(s,src) for s in specs]
    zh=all(s.get("lang")=="zh" for s in config["figures"].values() if isinstance(s,dict))
    text=prose(rows,zh)
    if out:
        j=out/'reconciliation.json'
        m=out/'reconciliation.md'
        if verify:
            need(read(j)==rows and m.read_text('utf8')==text,"Source comparison differs from the declared exports")
        else:
            write(j,rows)
            m.write_text(text,encoding="utf-8",newline="\n")
    base.update(reconciliation="reconciliation.md",comparison_data="reconciliation.json",source_checks=rows)
    disagreements=[i for i,r in enumerate(rows,1) if not r["matches_on_compared_columns"]]
    required=[i for i in disagreements if rows[i-1]["require_match"]]
    return required,disagreements

