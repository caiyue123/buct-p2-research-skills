"""Read an actual job ticket. Apply explicit limits only, leaving prose for human review."""
import argparse
import json
import re
from pathlib import Path
from deck import sha, master, ensure


def schema_fields(spec):
    if isinstance(spec,list):
        return {(x if isinstance(x,str) else x.get("name",x.get("key"))):x for x in spec if isinstance(x,(str,dict))}
    return spec.get("properties",spec) if isinstance(spec,dict) else {}


def required(spec):
    if isinstance(spec,list):
        return [x if isinstance(x,str) else x.get("name",x.get("key")) for x in spec
                if isinstance(x,str) or isinstance(x,dict) and x.get("required",True)]
    if not isinstance(spec,dict):return []
    names=required(spec.get("required",spec.get("required_fields",[])))
    for key,r in schema_fields(spec).items():
        if key in ("required","required_fields"):continue
        if (r.get("required","properties" not in spec) if isinstance(r,dict) else "properties" not in spec) is True:
            names.append(key)
    return list(dict.fromkeys(names))


# Each tuple names the measurement, its meaning and the ticket spellings.
RULES=(
 ("pages","exact","count slides pages slide_count page_count exact_slides exact_pages num_slides required_slides fixed_slide_count total_slides total_pages exact_slide_count required_slide_count slide_count_exact"),
 ("pages","max","max_slides max_pages slide_limit page_limit max_slide_count slide_count_max slide_count_limit slide_cap"),
 ("pages","min","min_slides min_pages min_slide_count"),
 ("pages","target","target_slides target_pages"),
 ("duration_seconds","max","seconds_limit time_limit_seconds max_seconds max_duration_seconds duration_limit_seconds time_budget_seconds max_talk_seconds max_speaking_seconds talk_time_seconds_limit"),
 ("duration_seconds","min","min_seconds min_duration_seconds"),
 ("duration_seconds","exact","exact_seconds fixed_seconds duration_seconds talk_seconds total_seconds presentation_seconds"),
 ("duration_seconds","target","target_seconds target_duration_seconds"),
 ("duration_seconds","max","minutes_limit time_limit_minutes max_minutes max_duration_minutes"),
 ("duration_seconds","exact","duration_minutes talk_minutes presentation_minutes"),
 ("duration_seconds","target","target_minutes target_duration_minutes"))


def ticket(case_file):
    from verify_result import load
    case_file=Path(case_file)
    case=load(case_file)
    spec=case["output_contract"]
    fields=schema_fields(spec)
    status=fields.get("status",{})
    limits=[]
    report=dict(case_id=case["case_id"],case_sha256=sha(case_file),required=required(spec),
                artifacts={k:fields[k] for k in ("editable_source","export_artifact") if k in fields},
                status_rule=status,limits=limits,files={},manual=[],conflicts=[])
    manual=report["manual"]
    from materials import read_sections, tighten
    for scope,section in read_sections(case_file,case,report):
        prefix=scope+"." if scope else ""
        for key,kind,names in RULES:
            for name in names.split():
                if name not in section or scope.rsplit(".",1)[-1] in ("input","inputs") and name in ("pages","slides","count"):continue
                val=section[name]
                if isinstance(val,dict) and name in ("slide_count","duration_seconds","duration_minutes"):
                    found=False
                    for label in ("exact","min","max","target"):
                        x=val.get(label)
                        if not re.fullmatch(r"\d+(?:\.\d+)?",str(x)):continue
                        limits.append([key,label,float(x)*(60 if "minute" in name else 1),prefix+name+"."+label])
                        found=True
                    if found:continue
                if not re.fullmatch(r"\d+(?:\.\d+)?",str(val)):
                    manual.append(prefix+name)
                    continue
                value=float(val)*(60 if "minute" in name else 1)
                limits.append([key,kind,value,prefix+name])
        for name in ("audience","target_audience"):
            if isinstance(section.get(name),dict):
                section[name]=next((section[name].get(k) for k in ('description','name','level','type') if isinstance(section[name].get(k),str)),None)
            if isinstance(section.get(name),str) and section[name].strip():
                limits.append(["audience","exact",section[name],prefix+name])
    task=case_file.with_name("task.md")
    if task.is_file():
        report["task_sha256"]=sha(task)
        text=task.read_text(encoding="utf-8-sig")
        # Avoid interpreting a paper page, an experiment duration or a per-slide budget as a deck limit.
        for m in re.finditer(r"(?:恰好|幻灯片共计|总页数(?:为|[：:])?|幻灯片数量[：:])\s*(\d+)\s*(?:页|张幻灯片)",text):
            if re.search(r"论文|原文|PDF",text[max(0,m.start()-6):m.start()],re.I):continue
            limits.append(["pages","exact",int(m[1]),"task.md: "+m[0]])
        for m in re.finditer(r"(exactly|at most|no more than)\s+(\d+)\s+slides?\b",text,re.I):
            limits.append(["pages","exact" if m[1].lower()=="exactly" else "max",int(m[2]),"task.md: "+m[0]])
        for m in re.finditer(r"(?:time limit|talk duration limit|maximum duration)\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(minutes?|seconds?|min|s)\b",text,re.I):
            limits.append(["duration_seconds","max",float(m[1])*(60 if m[2].lower().startswith("m") else 1),"task.md: "+m[0]])
        for m in re.finditer(r"(?:汇报|报告|演讲|讲述|主讲|总时长|时间)(?:时间|时长)?\s*(?:上限|限时|不超过|最多|至多)\s*[为：:]?\s*(\d+(?:\.\d+)?)\s*(分钟|秒)",text):
            if re.search(r"(?:每|单|一)页.{0,8}$",text[max(0,m.start()-10):m.start()]):continue
            limits.append(["duration_seconds","max",float(m[1])*(60 if m[2]=="分钟" else 1),"task.md: "+m[0]])
        for m in re.finditer(r"(?:^|[。\n])\s*(?:受众|听众|audience)\s*[:：]\s*([^。\n；;]+)",text,re.I):
            audience=re.split(r'\.\s+(?=(?:Exactly|At most|Prepare|Use|Include|Main|Total|Deliver|Keep|The |A |Please|Write|Produce|Your |[0-9]+\s+slides)\b)',m[1].strip(),maxsplit=1,flags=re.I)[0].strip()
            limits.append(["audience","exact",audience,"task.md: "+audience])
    tighten(report,spec)
    for i,(key,kind,value,src) in enumerate(limits):
        for k,t,v,s in limits[:i]:
            if k!=key or "target" in (t,kind):continue
            if (kind==t=="exact" and value!=v or kind in ("min","exact") and t in ("max","exact") and value>v
                    or kind in ("max","exact") and t in ("min","exact") and value<v):
                report["conflicts"].append(f"{src} ({value}) conflicts with {s} ({v})")
    return report


def assess(case_file,actual,source=None):
    report=ticket(case_file)
    errors=report["conflicts"]
    for key,kind,value,src in report["limits"]:
        seen=actual.get(key)
        if kind=="target":
            if seen!=value:report["manual"].append(f"{src} target {value}, planned {seen}")
        elif seen is None or (seen!=value if kind=="exact" else seen>value if kind=="max" else seen<value):
            errors.append(f"{src}: {key} {seen}, required {kind} {value}")
    for key,v in report["files"].items():
        if key=="paper":
            if v["sha256"] not in actual.get("evidence_sha256",[]):errors.append("specified paper absent from evidence")
        else:
            if actual.get("template_sha256")!=v["sha256"]:errors.append("template SHA-256 mismatch")
            if source:
                expected=master(Path(case_file).parent/v["file"])
                found=master(source)
                ok=bool(expected) and all(found.get(k)==h for k,h in expected.items()
                                         if not k.startswith("ppt/theme/") or k in found)
                report["template_parts_match"]=ok
                if not ok:errors.append("actual master/layout/theme mismatch")
    return report


def preflight(plan,base,case_file=None):
    if case_file is None:return {}
    base=Path(base)
    pages=plan["pages"]
    sources={base/s["file"] for p in pages for s in p["sources"]}
    actual=dict(pages=len(pages),duration_seconds=sum(p["seconds"] for p in pages),
                audience=plan["audience"],template_sha256=sha(base/plan["template"]),
                evidence_sha256=sorted({sha(p) for p in sources}))
    report=assess(case_file,actual)
    ensure(plan["case_id"]==report["case_id"],"plan/case mismatch")
    ensure(not report["conflicts"]," | ".join(report["conflicts"]))
    return report


if __name__=="__main__":
    from verify_result import load
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case",type=Path)
    parser.add_argument("plan",type=Path,nargs="?")
    args=parser.parse_args()
    report=preflight(load(args.plan),args.plan.parent,args.case) if args.plan else ticket(args.case)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if report["conflicts"]:raise SystemExit(1)
