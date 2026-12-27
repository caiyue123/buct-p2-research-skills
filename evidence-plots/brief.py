"""Inspect real tabular inputs quickly. Do not guess treatment, units or denominators."""
from pathlib import Path
from collections import Counter
import json
import re
from records import isdb,db,sqlname,source,read,need,safe
from delivery import names

def wording(s):
    """Accept equivalent spellings, but never infer units or observations from a chart title."""
    for a,b in (("y_unit","unit"),("y_label","ylabel"),("x_label","xlabel"),("xunit","x_unit"),("yunit","unit")):
        if a in s:
            need(b not in s or s[a]==s[b],"Conflicting "+a+" and "+b)
            s[b]=s.pop(a)
    for name,unit in (("xlabel","x_unit"),("ylabel","unit")):
        label=s.get(name)
        u=s.get(unit)
        if not isinstance(label,str) or not isinstance(u,str) or not u.strip():continue
        tokens={u.strip()}
        if name=="xlabel":
            for group in (("d","day","days"),("h","hour","hours"),("s","second","seconds"),("min","minute","minutes"),("yr","year","years")):
                if u in group:tokens.update(group)
        # Only remove a redundant unit suffix attached to a nonempty label.
        m=re.fullmatch(r"(.+?)\s*[（(\[]\s*([^()（）\[\]]+)\s*[)）\]]",label.strip())
        if m and m[2].strip() in tokens:s[name]=m[1].strip()
    if s.get("raw") is True and s.get("kind") in ("relation","dist"):
        s.pop("raw")  # These types already display the observations.
    if s.get("kind") in ("mean","dist","forest") and "group" in s and "xlabel" in s and "group_label" not in s:
        s["group_label"]=s.pop("xlabel")
    if "limitations" in s and "limit" not in s:
        notes=s["limitations"]
        if isinstance(notes,str):notes=[notes]
        if isinstance(notes,list) and notes and all(isinstance(x,str) and x.strip() for x in notes):
            s["limit"]=" ".join(v.strip() for v in notes)
            del s["limitations"]
    if "sources" in s and "source" not in s and "case_note" not in s:
        cites=s["sources"]
        if isinstance(cites,list) and len(cites)==1 and isinstance(cites[0],str) and cites[0].strip():
            s["source"]=s.pop("sources")[0]
    if "x" not in s and s.get("x_unit") is None:s.pop("x_unit",None)
    return s

_unknown=re.compile(r"(?i)\b(?:units?\s+(?:(?:is|are|was|were)\s+)?(?:not\s+(?:reported|given|specified|provided)|unknown|unreported|unspecified)|unknown units?|no units? (?:given|reported|provided))\b|单位(?:不详|未知|缺失|未(?:给出|注明|报告|提供))|未(?:给出|注明|报告|提供)单位")
_quantity=re.compile(r"(?i)^(?:(?:[kcmnµμu]?g|[kcmdnµμu]?m|[hkmdnµμu]?s|[mnµμu]?l|[kmg]?pa|[km]?n|[kcm]?hz|[mk]?w|[km]?j|[mnµμu]?mol|°[CF]|min|days?|hours?|years?|%)(?:[²³23])?)(?:[ /·^-].*)?$")

def same_source(s,case):
    """File identity alone does not identify a table or worksheet."""
    if not isinstance(case.get("input"),str) or case["input"]!=s.get("input"):return False
    return all(case.get(k) is None or case[k]==s.get(k) for k in ("table","sheet"))

_simple_units=frozenset("mm cm dm µm μm nm km m mg µg μg g kg mL µL μL L s ms µs μs min h day days year years N kN mN Pa kPa MPa GPa W kW J kJ Hz kHz MHz °C °F mol mmol µmol μmol mm² cm² m² mm³ cm³ m³".split())

def labeled_units(s,obj,case,name,changes):
    """An explicit axis label in the author's job can carry a unit. Never parse a column name."""
    if s.get("kind","dist") not in ("relation","dist","hist","mean","contrast","pair","trend","profile","forest","sensitivity"):return
    # A source declaring unknown units requires an explicit decision, even for another axis.
    if _unknown.search(str(case.get("dictionary",""))):return
    for axis,key in (("x","x_unit"),("y","unit")):
        field=axis+"label"
        label=s.get(field)
        if key in s or axis not in s or not isinstance(label,str):continue
        m=re.fullmatch(r"(.+?)\s*(?:\(\s*([^()（）\[\]]+?)\s*\)|（\s*([^()（）\[\]]+?)\s*）|\[\s*([^()（）\[\]]+?)\s*\])",label.strip())
        if not m:continue
        stem=m[1].strip()
        token=next(v for v in m.groups()[1:] if v is not None)
        if token not in _simple_units or not stem or _unknown.search(stem):continue
        if token=="N" and re.search(r"(?i)\b(?:n|count|number|frequency|sample size|total)\b|数量|频数|样本量",stem):continue
        s[key]=obj[key]=token
        s[field]=obj[field]=stem
        changes.append(f"{name}: {key}={token} was supplied in {field}. Confirm this label against the data dictionary. No conversion applied.")

def page_width(s,case,single):
    """Bind an explicit single-figure width to the current case. Never infer mm from a pixel count."""
    if not single:return s,None
    declared=[]
    for key in ("width_mm","figure_width_mm"):
        if key in case:declared.append(case[key])
    value=case.get("width")
    unit=case.get("width_unit")
    if isinstance(value,dict):value,unit=value.get("value"),value.get("unit")
    if isinstance(value,str):
        match=re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(?:mm|毫米)\s*",value,flags=re.I)
        if match:
            need(unit is None or str(unit).strip().lower() in ("mm","毫米"),"Conflicting width units in the case. Verify the requested physical width.")
            value,unit=float(match[1]),"mm"
    if value is not None and str(unit).strip().lower() in ("mm","毫米"):declared.append(value)
    if declared:
        need(all(type(v) in (float,int) and 65<=v<=230 for v in declared),
             "A declared figure width must be a number in millimetres from 65 to 230. Check the case or use a custom layout.")
        need(all(v==declared[0] for v in declared) and ("width_mm" not in s or s["width_mm"]==declared[0]),
             "Conflicting physical widths. Check case.json and the figure width_mm against the task before rendering.")
        return dict(s,width_mm=declared[0]),None
    if value is not None and "width_mm" not in s:
        return s,("清单的 width 未明确以毫米表示。本图暂用默认宽度，请核对工单，明确填写 width_mm 后重画。"
                  if s.get("lang")=="zh" else
                  "The case width is not explicitly in mm. This draft uses the default. Check the task and set width_mm in the job before delivery.")
    return s,None

def input_hint(s,src,missing):
    """Show possible identifiers in an error, without selecting one or revealing any row."""
    if not src or not isinstance(s.get("input"),str):return ""
    try:
        sample=source(safe(src,s["input"]),s,True)
        names=json.dumps(sample["columns"][:24],ensure_ascii=False)[:340]
        msg=". Actual input fields "+names
        if "key" in missing and not sample["truncated"]:
            cols=[k for k,v in sample["profile"].items() if v["distinct_other"]==sample["rows_profiled"]>1]
            if cols:
                msg+=". Unique nonempty columns in preview "+json.dumps(cols[:8],ensure_ascii=False)[:180]+". Choose the identifier from the data dictionary. A unique measurement is not a record key"
        return msg
    except Exception:
        return ". Inspect the input header with scan"

def check_units(s,case):
    """Block explicit contradictions without treating a free-text description as a unit conversion rule."""
    if "match_input" in s:
        need(type(s["match_input"]) is bool,"match_input must be a boolean")
        need(not s["match_input"] or same_source(s,case),
             "The manifest no longer identifies the file, table or worksheet used by this figure. Check inputs and the source citation, then prepare a new job.")
    if s.get("kind")=="rate":
        need("event_code" not in s and "other_code" not in s,
             "For a binary rate choose event_code and other_code, or the legacy success and failure pair. Do not submit two definitions.")
    if s.get("kind")=="rate" and "cutoff" not in s and same_source(s,case):
        definitions=case.get("rate_definitions")
        if isinstance(definitions,dict) and type(s.get("y")) is str and s["y"] in definitions:
            coding=definitions[s["y"]]
            need(isinstance(coding,dict) and all(type(coding.get(f)) in (int,str) and str(coding[f]).strip() for f in ("event_code","other_code")),
                 "Use rate_definitions[column] with an explicit event_code and other_code. Check the dictionary.")
            need(all(k in s and str(s[k])==str(coding[f]) for k,f in (("success","event_code"),("failure","other_code"))),
                 "The event or comparison code differs from rate_definitions in case.json. Verify which outcome belongs in the numerator before using this job.")
    def canonical(v):return v.strip().replace("μ","µ").replace("³","3").replace("²","2")
    unknown="单位未注明" if s.get("lang")=="zh" else "unit not reported"
    units=case.get("units")
    for axis,key in (("x","x_unit"),("y","unit")):
        if axis not in s:continue
        label=str(s.get(axis+"label",""))
        given=str(s.get(key,"")).strip()
        unavailable=not given or bool(_unknown.search(given)) or given.lower() in ("unknown","unreported","unspecified")
        match=re.search(r"[（(\[]\s*([^()（）\[\]]+)\s*[)）\]]\s*$",label)
        suffix=match[1].strip() if match else ""
        if suffix and _quantity.fullmatch(suffix) and (unavailable or canonical(given)!=canonical(suffix)):
            raise ValueError(f"{axis}label implies {suffix} but {key} is {given!r}. Remove units from the label, check the dictionary and put the verified unit in {key}. If unknown write '{unknown}'. Do not supply a caption, it is generated.")
        if not unavailable and _unknown.search(label):
            raise ValueError(f"{axis}label declares an unknown unit but {key} gives {given!r}. Check the source.")
        if axis=="y" and not unavailable and _unknown.search(str(s.get("caption",""))):
            raise ValueError("The proposed caption and unit disagree. Check the dictionary, omit caption and use a verified unit.")
        if axis=="y" and not unavailable and "x" not in s and not isinstance(units,dict):
            # Only a standalone, unqualified sentence for a single measurement.
            # Do not infer units from a subject area, numbers, column name or prose.
            text=case.get("dictionary")
            if isinstance(text,str) and same_source(s,case):
                parts=re.split(r"[.?!;。\n！？；]",text)
                declared=any(_unknown.fullmatch(re.sub(r"^(?:(?:the\s+)?(?:source|measurement|response|outcome)\s+|原始|原表|测量|来源|原文)","",phrase.strip(),flags=re.I))
                             for phrase in parts)
                if declared:
                    note=s.get("unit_source")
                    need(isinstance(note,str) and note.strip() and _unknown.search(note) is None,
                         f"Dictionary reports an unknown unit. Never assume {given!r}. Use \"unit\":\"{unknown}\". Remove unsupported units from design, limit and labels. If another document establishes this variable's unit, cite it in unit_source.")
        if axis=="y" and not unavailable and "x" not in s and _unknown.search(str(s.get("limit",""))) and not s.get("unit_source"):
            raise ValueError(f"limit mentions an unspecified unit but unit={given!r}. Verify the source. If unknown use \"unit\":\"{unknown}\" and remove assumptions from annotations.")
        if axis=="y" and unavailable and "x" not in s:
            for field in ("design","limit","reason","title"):
                for word in re.findall(r"(?i)(?:\bassum(?:e|ed|ing)\s+(?:units?\s+(?:of\s+)?)?|\b(?:measured|expressed|reported)\s+in\s+|\bunits?\s+(?:is|are|was|were)\s+|假设单位为|暂按|单位取|单位为)\s*([A-Za-z\d²³μµ%°/·^-]+)",str(s.get(field,""))):
                    need(not _quantity.fullmatch(word),f"{field} assumes {word} for an unknown unit. Remove that assumption from annotations and keep unit={unknown!r}.")
        if isinstance(units,dict) and same_source(s,case) and isinstance(s[axis],str) and s[axis] in units:
            actual=units[s[axis]]
            if isinstance(actual,str) and actual.strip():
                if _unknown.search(actual) or actual.lower() in ("unknown","unspecified","unreported"):
                    need(unavailable and given!="",f"Unit unavailable for {axis}. Set {key} to '{unknown}' explicitly.")
                else:need(canonical(given)==canonical(actual),f"Unit mismatch for {s[axis]}. Use {key}={actual!r} from case.json, or document conversion on a new column.")

def sampling_claims(s):
    if s.get("independent") is True:return []
    core=r"(?:unit|record|test|subject|specimen|replicate|observation|measurement|trial|sample)s?"
    cn=r"(?:试验|实验|样品|样本|重复|观测|个体|测量)"
    claim=re.compile(r"(?i)\b(?:independent\s+(?:biological\s+|experimental\s+)?"+core+r"|"+core+r"\s+(?:are|were|is|was)\s+(?:mutually\s+)?independent)\b|独立(?:的)?"+cn+"|"+cn+"(?:之间|均|相互|互相)?独立")
    negative=re.compile(r"(?i)(?:\b(?:no|not|non[- ]?|cannot assume|may not be|without|do not establish|do not represent|does not imply)\s*(?:necessarily\s+)?|不一定|并非|不能假定|不)$")
    keys=[]
    for field in ("design","reason","title","limit"):
        text=s.get(field,"")
        if isinstance(text,str) and any(not negative.search(text[:m.start()]) for m in claim.finditer(text)):keys.append(field)
    return keys

def design_review(s,constant_group=None):
    """Flag possible unsupported sampling claims. Retain the requested job."""
    if constant_group:
        phrase=" ".join(str(s.get(k,"")) for k in ("design","limit","title","reason"))
        if re.search(r"(?i)\b(?:groups|treatments|between[- ]group|across[- ]group|subgroups|intergroup)\b|各组|多组|组间|不同组|不同处理|不同的组",phrase):
            return ("分组列只有一个非空水平。请核对文字中关于多个组别或处理的说法，区分资料中提及的因素和表中实际比较的组别。"
                    if s.get("lang")=="zh" else
                    "Only one group level was observed. Check references to multiple groups or treatments in the supplied text. Distinguish study context from groups actually compared here.")
    fields=", ".join(sampling_claims(s))
    if fields:
        return (f"核对 {fields} 中的独立性声明。不同记录键不能证明采样独立，请用试验设计确认，或只描述每行的观察单位。"
                if s.get("lang")=="zh" else
                f"Check the independence claim in {fields}. Distinct keys do not establish independent sampling. Confirm from the study design or state only what a row represents.")

def narrative(s):
    """Small set of unambiguous conflicts. Author-supplied descriptions still need a reader."""
    kind=s.get("kind","dist")
    for field in ("design","title","source","reason","limit","xlabel","ylabel","unit","x_unit","group_label","unit_source"):
        if field not in s:continue
        v=s[field]
        need(isinstance(v,str) and (field in ("unit","x_unit") or v.strip()),field+" should be plain text")
        if field in ("design","title") and not s.get("box"):
            need(not re.search(r"^\s*(?:(?:horizontal|grouped|vertical|side.by.side)\s+)?(?:box(?:[- ]and[- ]whisker)?[- ]?plots?\b|箱[形线]图)",v,re.I),
                 field+" describes a box plot but the requested geometry has no box. Use kind dist with box:true only if requested. In design state the actual sampling unit, not a chart type.")
        if field=="design" and kind=="mean" and s.get("error","ci95")!="ci95":
            need(not re.search(r"\b95\s*%\s*(?:confidence interval|ci\b)|95\s*%\s*置信区间",v,re.I),
                 "Check uncertainty. design mentions a 95% CI but mean.error requests a different quantity.")

def typed_id(job):
    """A restricted shorthand. Require both an explicit method name and a matching output statistic."""
    tag=job.get("id")
    cols=job.get("columns")
    if type(tag)!=str or not isinstance(cols,(dict,list)) or not isinstance(job.get("y"),str):return
    names=list(cols.values()) if isinstance(cols,dict) else cols
    if not names or not all(type(v) is str for v in names):return
    if tag in ("relation","scatter","scatterplot") and "r" in names and isinstance(job.get("x"),str):return "relation"
    if tag=="mean" and "mean" in names and "error" in job:return "mean"
    if tag in ("dist","distribution") and "median" in names and "mean" not in names:return "dist"
    if tag in ("pair","paired") and "mean" in names and ("before" in job or {"stage","subject","stages"}<=job.keys()):return "pair"
    if tag=="contrast" and "delta" in names and ("control" in job or "blocks" in job):return "contrast"
    if tag=="rate" and any(f in names for f in ("pct","hits")) and ("cutoff" in job or {"success","failure"}<=job.keys() or {"event_code","other_code"}<=job.keys()):return "rate"

def normalize(c,resolved=None):
    """Permit a one-figure spec and optional common fields. Do not guess a default estimator."""
    need(isinstance(c,dict),"The job must be a JSON object.")
    c=dict(c)
    if "figures" not in c and "kind" not in c and ("input" in c or "y" in c):
        kind=typed_id(c)
        need(kind,"Missing kind. Specify the requested method: relation for scatter, dist for quantiles, mean for group means, pair for paired changes, rate for percentages or contrast for differences. input must be a relative file path. Do not add output paths or case_id.")
        c["kind"]=kind
        if resolved is not None:resolved.append(c["id"]+": explicit method ID with matching columns, expanded to kind="+kind)
    if "figures" not in c and "kind" in c:
        keep={k:c.pop(k) for k in ("case","result","aliases","mirrors") if k in c}
        name=c.pop("id","figure")
        need(isinstance(name,str),"Use a short string for the figure id")
        c=dict(**keep,figures={name:c})
    shared=c.pop("defaults",{})
    need(isinstance(shared,dict),"defaults needs an object")
    if isinstance(c.get("figures"),dict):
        result={}
        for n,s in c["figures"].items():
            if isinstance(s,dict):
                s={**shared,**s}
                if type(s.get("kind")) is str:
                    s["kind"]={"scatter":"relation","scatterplot":"relation","histogram":"hist","distribution":"dist","paired":"pair"}.get(s["kind"],s["kind"])
                    if s["kind"] in ("box","boxplot"):
                        need(s.get("box",True) is True,"A box plot requires box:true")
                        s.update(kind="dist",box=True)
                s=wording(s)
            result[n]=s
        c["figures"]=result
    return c

def method_limit(s):
    """What the plot alone cannot establish. This never supplies a study-specific design."""
    if s.get("kind")=="mean" and s.get("error","ci95")=="ci95":
        return ("区间是否重叠不能用来检验组间均值差。" if s.get("lang")=="zh" else
                "Overlap of group confidence intervals does not test a difference between means.")
    bounds={
        "relation":("An association across records does not establish causality or change within an individual.",
                    "记录间的相关不能证明因果关系或同一个体的变化。"),
        "dist":("The observed distribution need not represent the population.",
                "样本分布未必代表总体。"),
        "hist":("Peaks can change with bin edges and widths.",
                "分箱边界和宽度会影响峰的位置与个数。"),
        "mean":("Group means alone do not test between-group differences.",
                "组均值本身不能检验组间差异。"),
        "pair":("Changes describe complete pairs and need not represent units with missing measurements.",
                "差值描述完整配对，未必代表缺测的对象。"),
        "rate":("Rates among records with known outcomes may differ from rates among all records.",
                "已知结局记录中的比例未必代表全部记录。"),
        "contrast":("A group difference alone does not identify a treatment effect.",
                    "仅凭组间差值无法确定处理效应。"),
        "matrix":("Pairwise associations do not adjust for other variables.",
                  "两两相关未调整其他变量。"),
        "trend":("Observed changes do not establish a trend outside the measured period.",
                 "已观测的变化不能确定测量期以外的趋势。"),
        "profile":("Differences between curves alone do not quantify uncertainty in the difference.",
                   "仅凭两条曲线的差值无法量化该差值的不确定性。"),
        "sensitivity":("Omitting one record at a time does not test the influence of whole groups of records.",
                       "逐条留出不能检验多条记录共同产生的影响。"),
        "forest":("Interpretation of the supplied intervals depends on how they were constructed.",
                  "解读原表区间需要了解其构造方法。")
    }
    key=s.get("kind")
    if type(key) is str and key in bounds:return bounds[key][s.get("lang")=="zh"]

_zero_missing=re.compile(r"""
    (?:(?:there\s+(?:are|were)\s+)?(?:no|zero|0)\s+
       (?:nulls|(?:missing|null|na)\s+(?:data|values?|entries|observations?|readings?|records?|cells?))
       (?:\s+(?:(?:were|are)\s+)?(?:found|observed|detected|present))?
      |no\s+(?:data|values?|records?)\s+(?:are\s+|were\s+)?missing
      |(?:(?:missing|null)\s+(?:data|values?|entries|records?)|nulls?)\s*[:=]\s*(?:none|0)
      |(?:无|没有|未发现|不存在|0\s*个?)\s*(?:缺失|缺测|空值|空白|NULL)(?:值|数据|记录|项)?
      |(?:缺失值?|缺测|空值)\s*[:：=]\s*(?:无|0))
    """,re.I|re.X)

def fixed_finding(sentence):
    """Recognize literal results, preserving planned ranges and procedures."""
    if not any(c.isdigit() for c in sentence):return False
    if re.search(r"(?i)\b(?:aim|allowed|assum\w*|eligib\w*|expected|if|instrument|nominal|planned|possible|pre-?specified|protocol|reference|require\w*|scale|simulat\w*|target|theoretical|threshold|unless|when|null hypothesis)\b|\bfor\s+n\s*=|若|当|预计|要求|计划|目标|规定|预设|理论|阈值|量程|仪器|参照|模拟",sentence):return False
    number=r"[-+−]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
    if re.search(r"(?i)(?:\b(?:n|p|r|rho|mean|median|minimum|maximum|correlation)|ρ|样本量|均值|中位数|最大值|最小值|相关系数)\s*(?:=|≈|为|是|\bwas\b|\bis\b)\s*"+number,sentence):return True
    interval=number+r"\s*(?:[a-zA-Z%°µμ]{1,7}|[\u4e00-\u9fff]{1,2})?\s*(?:to|through|and|[-–—~至到])\s*"+number
    return bool(re.search(r"(?i)(?:\brang(?:e[ds]?|ing)\b\s*(?:is|was|from|between|of|:)?|\b(?:observed|actual)\b[^,.;]{0,60}\b(?:from|between)|范围(?:是|为|在|从|[:：])?|介于)\s*"+interval,sentence))

def portable_notes(s,exact,name,changes):
    """Keep fixed observations out of a reusable description.

    Match whole statements and standalone final clauses only. This is a narrow
    safeguard, not a semantic check of protocols or study-specific claims.
    Both the requested job and a change record remain available to the reader.
    """
    for key in ("design","reason","limit","title"):
        text=s.get(key)
        if not isinstance(text,str):continue
        parts=re.split(r"([。；;]|\.(?=\s|$))",text)
        omitted=0
        findings=0
        for i in range(0,len(parts),2):
            clause=parts[i].strip()
            if fixed_finding(clause):
                parts[i]=""
                if i+1<len(parts):parts[i+1]=""
                findings+=1
                continue
            if _zero_missing.fullmatch(clause):
                parts[i]=""
                if i+1<len(parts):parts[i+1]=""
                omitted+=1
                continue
            tail=re.fullmatch(r"(.+)[，,]\s*([^,，]+)",parts[i],re.S)
            if tail and _zero_missing.fullmatch(tail[2].strip()):
                if re.search(r"(?i)\b(if|unless|assuming|require[sd]?|expect(?:ed)?|except|must|should|ideally)\b|如果|若|要求|假设|应当|必须",tail[1]):continue
                parts[i]=tail[1].rstrip()
                omitted+=1
        if not (omitted or findings):continue
        value="".join(parts).strip()
        if value:s[key]=exact[key]=value
        else:s.pop(key);exact.pop(key)
        what="a fixed zero-missing statement" if omitted else "a fixed numerical finding"
        if omitted and findings:what+=" and a fixed numerical finding"
        changes.append(f"{name}: {key} contained {what}. Left it out of the reusable description. Check the source, records.csv and stats.json for each input. Review original wording in requested-job.json.")

def declared_fields(s,exact,name,changes):
    """Equivalent spellings with unambiguous roles. Never change a measurement or infer a code."""
    if s.get("kind")=="pair" and "before" in s and "after" in s and not ({"stage","stages","subject"} & s.keys()):
        after=s["after"]
        need(isinstance(after,str) and after.strip() and s.get("y",after)==after,"In a wide pair, after and y must identify the same column.")
        need(s["before"]!=after,"Use distinct before and after columns.")
        for job in (s,exact):job["y"]=job.pop("after")
        changes.append(name+": wide pair. Used the stated after column as y. The change is after minus before.")
    u=s.get("units")
    if isinstance(u,dict) and u and u.keys()<={"x","y"} and u.keys()<=s.keys():
        for axis,unit in u.items():
            need(isinstance(unit,str) and unit.strip(),"Put the unit for each axis in a non-empty string.")
            need(s.get(axis)!=("y" if axis=="x" else "x"),"Ambiguous units mapping. Supply x_unit and unit for the actual axes.")
            key="unit" if axis=="y" else "x_unit"
            need(s.get(key,unit)==unit,"Conflicting units and "+key+". Check the dictionary and any conversion.")
            s[key]=exact[key]=unit
        del s["units"],exact["units"]
        changes.append(name+": copied the supplied axis units into x_unit or unit. No conversion.")

def resolve_declared(c,exact,case,src):
    """Resolve explicit manifest fields, method scope and SQLite PRIMARY KEY. Do not guess the sampling design."""
    changes=[]
    if not isinstance(c.get("figures"),dict):return changes
    for name,s in c["figures"].items():
        if not isinstance(s,dict):continue
        obj=exact["figures"][name]
        declared_fields(s,obj,name,changes)
        labeled_units(s,obj,case,name,changes)
        portable_notes(s,obj,name,changes)
        for field in sampling_claims(s):
            prefix="尚待核实的抽样假设，" if s.get("lang")=="zh" else "Unverified sampling assumption — "
            if not s[field].startswith(prefix):
                s[field]=obj[field]=prefix+s[field].strip()
                changes.append(f"{name}: qualified a sampling claim in {field}. Verify independence from the study design before publication.")
        if s.get("kind")=="rate":
            for alias,key in (("event_code","success"),("other_code","failure")):
                if alias in s and key not in s:
                    s[key]=s.pop(alias)
                    obj[key]=obj.pop(alias)
                    changes.append(f"{name}: {alias} supplied as {key}. Count the event even when it is the adverse outcome.")
        # Disabled optional decorations do not change an unrelated plot. Never drop a requested layer.
        for flag,scope in (("box","dist"),("modes","dist"),("compare_counts","rate"),("peak_bins","hist"),("reference_column","forest")):
            if s.get(flag) is False and s.get("kind","dist")!=scope:
                del s[flag],obj[flag]
                changes.append(name+": "+flag+" is off. This option applies only to "+scope+".")
        # Resolve literal spellings, without translating any source values or user labels.
        for field,forms in (("lang",{"en":"en","english":"en","英文":"en","zh":"zh","chinese":"zh","中文":"zh","简体中文":"zh","zh-cn":"zh"}),
                            ("corr",{"pearson":"pearson","spearman":"spearman"})):
            old=s.get(field)
            if not isinstance(old,str):continue
            form=forms.get(old.strip().lower())
            if form and form!=old:
                s[field]=obj[field]=form
                changes.append(name+": "+field+" "+old+" uses "+form)
        if s.get("error") is False:
            if s.get("kind") in ("mean","pair","contrast"):
                s["error"]=obj["error"]="none"
                changes.append(name+": error false requests no error bars")
            elif s.get("kind") in ("relation","dist","matrix","rate","hist"):
                del s["error"],obj["error"]
                changes.append(name+": error false agrees with a plot without error bars")
        if s.get("kind")=="mean" and "raw" not in s:
            s["raw"]=obj["raw"]=True
            changes.append(name+": group means include observed values. Set raw:false for a summary-only plot.")
        if "limit" not in s and "limitations" not in s:
            scope=method_limit(s if "kind" in s else {"kind":"dist","lang":s.get("lang")})
            if scope:
                s["limit"]=obj["limit"]=scope
                changes.append(name+": supplied a method limitation only. Check the study design and add study-specific limits before publication.")
        if "case_id" in s:
            ident=s["case_id"]
            if type(ident) in (int,str) and type(ident) is type(case.get("case_id")) and ident==case["case_id"]:
                del s["case_id"],obj["case_id"]
                changes.append(name+": verified the supplied case_id against the manifest. Read it from the current manifest on each run.")
        if "status" in s and s["status"] in ("complete","partial"):
            del s["status"],obj["status"]
            changes.append(name+": ignored proposed status. Only the actual run determines completion.")
        if s.get("preview") is True:
            del s["preview"],obj["preview"]
            changes.append(name+": PNG, lower-resolution and grayscale previews are included by default.")
        entry=case.get("input")
        declared=type(entry) is str and bool(entry)
        if declared and "input" not in s:
            s["input"]=obj["input"]=entry
            changes.append(name+": input from case.json")
        if not isinstance(s.get("input"),str):continue
        if declared and s.get("input")==entry:
            for k in ("table","sheet"):
                if k not in s and isinstance(case.get(k),str):
                    s[k]=obj[k]=case[k]
                    changes.append(name+": "+k+" from case.json")
            ref=case.get("source")
            if (same_source(s,case) and "source" not in s and isinstance(ref,str) and 0<len(ref.strip())<=1500
                    and s.get("case_note")==ref and ref not in case):
                # Exact duplicate of the active citation, not a manifest field. Preserve the request.
                s["case_note"]=obj["case_note"]="source"
                changes.append(name+": the literal citation in case_note exactly matched case.json source. Using the source field on replay.")
            if same_source(s,case) and "case_note" not in s and isinstance(ref,str) and 0<len(ref.strip())<=1500 and s.get("source",ref)==ref:
                s.pop("source",None)
                obj.pop("source",None)
                s["case_note"]=obj["case_note"]="source"
                changes.append(name+": source now follows the matching input manifest on replay")
            if same_source(s,case) and s.get("case_note")=="source" and "match_input" not in s:
                s["match_input"]=obj["match_input"]=True
                changes.append(name+": recheck file and table identity before rebinding the source citation")
        if "key" in s or "row_key" in s:continue
        # Leave missing or unreadable tables to the per-figure error handler.
        try:
            p=safe(src,s["input"])
            if not isdb(p):continue
            with db(p) as con:
                tabs=[r[0] for r in con.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%'")]
                table=s.get("table",tabs[0] if len(tabs)==1 else None)
                if table not in tabs:continue
                pk=sorted((r[5],r[1]) for r in con.execute("pragma table_info("+sqlname(table)+")") if r[5])
        except Exception:continue
        if pk:
            s["key"]=obj["key"]=[col for i,col in pk]
            changes.append(name+": key from declared SQLite primary key "+repr(s["key"]))
    return changes

class Codes:
    """Text sentinels are literal. Numeric sentinels also match SQLite REAL and padded decimal cells."""
    def __init__(self,items):
        from decimal import Decimal
        self.text={x.strip() for x in items if isinstance(x,str)}
        self.numeric={Decimal(str(v)) for v in items if type(v) in (int,float)}
        need(all(v.is_finite() for v in self.numeric),"Nonfinite numeric missing code")
    def __contains__(self,value):
        from decimal import Decimal,InvalidOperation
        if value in self.text:return True
        if not self.numeric:return False
        try:
            n=Decimal(value)
            return n.is_finite() and n in self.numeric
        except InvalidOperation:return False

def column_codes(spec,fields):
    mapping=spec.get("missing_by",{})
    need(isinstance(mapping,dict) and not set(mapping)-set(fields),"missing_by needs actual columns mapped to arrays")
    need(all(isinstance(v,list) and all(type(t) in (int,float,str) for t in v) for v in mapping.values()),
         "Each missing_by value must be an array of documented text or numeric codes")
    return {k:Codes(items) for k,items in mapping.items()}

def masked(row,codes):
    if not codes:return row
    view=dict(row)
    for k,vals in codes.items():
        if view[k] is not None and view[k].strip() in vals:view[k]=None
    return view

def scan(root):
    from make import versions
    root=Path(root).resolve()
    need(root.is_dir(),"scan expects the input directory, inspect expects one table")
    info=dict(versions=versions(),case_id=None,contract=[],documents=[],tables=[],issues=[])
    case={}
    if (root/"case.json").is_file():
        case=read(safe(root,"case.json"))
        info.update(case_id=case.get("case_id"),contract=list(names(case.get("output_contract",{}))))
        info["case_fields"]=list(case)
    files=sorted(p for p in root.rglob("*") if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root))
    for p in files:
        rel=p.relative_to(root).as_posix()
        suffix=p.suffix.lower()
        try:
            if suffix in (".md",".json",".txt",".pdf",".yaml",".sql",".yml"):
                info["documents"].append(rel)
                continue
            is_sql=isdb(p)
            if not is_sql and suffix not in (".csv",".tsv",".xlsx"):continue
            if is_sql:
                with db(p) as con:
                    tabs=[u[0] for u in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            elif suffix==".xlsx":
                import openpyxl
                book=openpyxl.load_workbook(p,read_only=True,data_only=True)
                tabs=book.sheetnames
                book.close()
            else:tabs=[None]
            for name in tabs:
                options={"table" if is_sql else "sheet":name} if name is not None else {}
                hint=dict(input=rel,**options)
                try:
                    profile=source(p,options,True)
                    table_item=dict(**hint,profiled=profile["rows_profiled"],truncated=profile["truncated"],columns={})
                    if is_sql:
                        with db(p) as con:
                            count=con.execute("SELECT count(*) FROM "+sqlname(name)).fetchone()[0]
                            pk=sorted((row[5],row[1]) for row in con.execute("PRAGMA table_info("+sqlname(name)+")") if row[5])
                            table_item["rows"]=count
                            if pk:table_item["primary_key"]=[x[1] for x in pk]
                    possible_key=[]
                    for col,f in profile["profile"].items():
                        v=dict(distinct=f["distinct_other"])
                        if f["null"]:v["null"]=f["null"]
                        if f["possible_missing_strings"]:v["check_codes"]=f["possible_missing_strings"]
                        if "range_if_numeric" in f:v["range"]=f["range_if_numeric"]
                        if "counts" in f and len(f["counts"])<=8 and all(len(k)<=60 for k in f["counts"]):v["counts"]=f["counts"]
                        if not profile["truncated"] and f["distinct_other"]==profile["rows_profiled"]>1:possible_key.append(col)
                        table_item["columns"][col]=v
                    table_item["unique_in_preview"]=possible_key
                    if profile["truncated"]:table_item["headers"]=profile["columns"]
                    # Include actual read keys only. A unique preview column can be a measurement.
                    fragment=dict(hint)
                    pk=table_item.get("primary_key")
                    if pk:fragment["key"]=pk[0] if len(pk)==1 else pk
                    if same_source(hint,case) and isinstance(case.get("source"),str) and 0<len(case["source"].strip())<=1500:
                        fragment["case_note"]="source"
                        fragment["match_input"]=True
                    table_item["read_as"]=fragment
                    info["tables"].append(table_item)
                except Exception as e:
                    info["issues"].append(dict(**hint,problem=str(e)))
        except Exception as e:
            info["issues"].append(dict(input=rel,problem=str(e)))
    if not info["tables"]:info["issues"].append("No directly usable tabular input. Read task.md and locate or prepare the requested materials.")
    info["next"]="Read the dictionary and contract. Copy read_as from the requested table into the plot job. Verify the key and source. Unique preview values need not be IDs. Do not union duplicate exports."
    print(json.dumps(info,ensure_ascii=False,default=str,allow_nan=False))
    return 0 if info["tables"] else 2

def mirror(src,a,b,key,fields,blank_as_null=False):
    """Compare actual column values by key, allowing only explicitly declared numeric equivalence."""
    from decimal import Decimal,InvalidOperation
    def indexed(spec):
        data=source(safe(src,spec["input"]),spec)
        need(all(f in data[0] for f in key+list(fields)),"A key or compared column is absent")
        result={}
        for r in data:
            uid=tuple(r[k] for k in key)
            need(all(k is not None and k.strip() for k in uid) and uid not in result,"Missing or duplicate mirror key "+str(uid))
            result[uid]=r
        return result
    da,dbb=indexed(a),indexed(b)
    left=set(da);right=set(dbb)
    differences=Counter()
    examples=[]
    for uid in sorted(left&right):
        for k,fmt in fields.items():
            x,y=da[uid][k],dbb[uid][k]
            if blank_as_null:
                if x=="":x=None
                if y=="":y=None
            if fmt=="number" and x is not None and y is not None:
                try:
                    x,y=Decimal(x),Decimal(y)
                    need(x.is_finite() and y.is_finite(),"Nonfinite number "+k)
                except InvalidOperation:raise ValueError("Non-numeric "+k+" at key "+str(uid)) from None
            if x!=y:
                differences[k]+=1
                if len(examples)<6:examples.append(dict(key=uid,field=k,first=x,second=y))
    return dict(first_rows=len(left),second_rows=len(right),matches_on_compared_columns=left==right and not differences,columns=fields,
                first_only=len(left-right),second_only=len(right-left),examples_first_only=sorted(left-right)[:5],
                examples_second_only=sorted(right-left)[:5],differences=dict(differences),examples=examples)

def compare(job,src):
    s=read(Path(job))
    from mirrors import inspect_pair
    z=inspect_pair(s,Path(src).resolve())
    print(json.dumps(z,ensure_ascii=False,default=str))
    return 0 if z["matches_on_compared_columns"] else 2
