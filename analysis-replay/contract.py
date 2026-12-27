"""Read the original case and the actual delivery. Also works with a custom solver, without SciPy."""
from __future__ import annotations
from pathlib import Path
import csv, json, math, re, sys
from sources import read, text, need, under

EXT={".json",".md",".txt",".sql",".csv",".tsv",".xlsx",".svg",".png",".pdf",".jpg",".jpeg",".py",".html",".ipynb",".zip"}
TYPES={"string":(str,), "boolean":(bool,), "integer":(int,), "number":(float,int), "array":(list,), "object":(dict,), "null":(type(None),)}
FILE_KEYS={"required_files","required_artifacts","output_files","filenames","artifact_files"}
FIELD_KEYS={"required_fields","result_fields","required_keys","required_result_fields","result_json_fields","required_result_keys","required_json_fields"}


def filename(name):
    return isinstance(name,str) and len(name)<=240 and "\n" not in name and Path(name).suffix.lower() in EXT


def shape(case):
    c=case.get("output_contract",{})
    files={}; req={}; notes=[]; schema={}
    def normal(name):
        if not isinstance(name,str):return name
        return name.removeprefix("/app/output/").removeprefix("./")
    def add_files(v):
        if isinstance(v,dict):
            for k,rule in v.items():
                if filename(k):
                    files[normal(k)]=rule
                elif filename(rule):
                    files[normal(rule)]={}
                elif isinstance(rule,dict) and filename(rule.get("path",rule.get("filename"))):
                    files[normal(rule.get("path",rule.get("filename")))]=rule
                else:notes.append(f"需核实文件约定 {k}")
        elif isinstance(v,list):
            for entry in v:
                if isinstance(entry,dict):
                    name=entry.get("path",entry.get("filename",entry.get("name")))
                    if filename(name):files[normal(name)]=entry
                    else:notes.append("需核实文件清单 "+str(entry)[:120])
                elif filename(entry):files[normal(entry)]={}
                else:notes.append("需核实文件名 "+str(entry)[:100])
        elif filename(v):files[normal(v)]={}
        else:notes.append("文件约定需按原文检查")
    def fields(v,inside=False):
        nonlocal schema
        if v is None:return
        if isinstance(v,list):
            for entry in v:
                if filename(entry):files[normal(entry)]={}
                elif isinstance(entry,str):
                    if re.fullmatch(r"[\w.\- /]+",entry) and len(entry)<100:req.setdefault(entry,None)
                    else:notes.append("按原文检查结果要求 "+entry[:100])
                elif isinstance(entry,dict) and filename(entry.get("path",entry.get("filename",entry.get("name")))):
                    add_files([entry])
                elif isinstance(entry,dict) and isinstance(entry.get("name",entry.get("key")),str):
                    if entry.get("required",True) is not False:
                        req[entry.get("name",entry.get("key"))]=entry
                else:notes.append("按原文检查字段清单 "+str(entry)[:100])
            return
        if not isinstance(v,dict):
            if v:notes.append("按原文检查结果要求 "+str(v)[:160])
            return
        if (v.get('type')=='object' or 'properties' in v) and isinstance(v.get("properties"),dict):
            schema=v
            for k in v.get("required",[]):req[k]=v['properties'].get(k)
            return
        for k,x in v.items():
            if normal(k)=="result.json":
                files["result.json"]=x
                if isinstance(x,(dict,list)):fields(x,True)
            elif filename(k):
                files[normal(k)]=x
            elif inside and k in ("schema","fields") and isinstance(x,(list,dict)):
                fields(x)
            elif inside and k in ("description","format","type","optional_fields","optional_keys","path","filename") and (set(v)&(FIELD_KEYS|{"schema","fields","required"})):
                continue
            elif k in FILE_KEYS or k in ("artifacts","files","deliverables") and (
                    isinstance(x,list) and any(filename(z) or isinstance(z,dict) and filename(z.get('path',z.get("filename",z.get("name")))) for z in x)
                    or isinstance(x,dict) and any(filename(z) or filename(y) or isinstance(y,dict) and filename(y.get("path",y.get("filename"))) for z,y in x.items())):
                add_files(x)
            elif k in FIELD_KEYS or k=="required" and isinstance(x,list):
                fields(x)
            elif k in ("result_json","result_schema","json_schema","result_json_schema") and isinstance(x,(dict,list)):
                fields(x,True)
            else:req[k]=x
    fields(c)
    if isinstance(files.get('result.json'),dict) and (not isinstance(c,dict) or 'result.json' not in c):
        value=files["result.json"]
        if "schema" in value or "required_fields" in value:fields(value.get("schema",value.get("required_fields")))
    return req,files,notes,schema


def as_schema(rule):
    if isinstance(rule,dict) and any(k in rule for k in ("type","properties","enum","const","items","$ref","anyOf","oneOf")):
        return rule
    # Plain words are frequently descriptions. Only exact, unambiguous type names are types.
    if isinstance(rule,str) and rule.lower() in TYPES:
        return {"type":rule.lower()}
    return None


def validate(v,rule,path,issues):
    schema=as_schema(rule)
    if schema is None:
        if v is None:
            issues.append(path+" 为空")
        elif isinstance(rule,dict) and rule and not any(k in rule for k in ("description","example","name")):
            if not isinstance(v,dict):
                issues.append(path+" 应为对象")
            else:
                for k,r in rule.items():
                    if k not in v:issues.append(path+"."+k+" 缺失")
                    else:validate(v[k],r,path+"."+k,issues)
        return
    if "type" in schema:
        choices=schema["type"] if isinstance(schema["type"],list) else [schema["type"]]
        if all(t in TYPES for t in choices) and not any(type(v) in TYPES[t] for t in choices):
            issues.append(f"{path} 类型应为 {choices}，实际 {type(v).__name__}")
            return
    if "enum" in schema and v not in schema["enum"]:issues.append(path+" 不在允许值中")
    if "const" in schema and v!=schema["const"]:issues.append(path+" 不符合常量约定")
    if isinstance(v,dict):
        props=schema.get("properties",{})
        for k in schema.get("required",[]):
            if k not in v:issues.append(path+"."+k+" 缺失")
        for k,r in props.items():
            if k in v:validate(v[k],r,path+"."+k,issues)
        if schema.get('additionalProperties') is False:
            for k in v.keys()-props.keys():issues.append(path+"."+k+" 不允许额外字段")
    if isinstance(v,list):
        if len(v)<schema.get("minItems",0) or len(v)>schema.get("maxItems",math.inf):issues.append(path+" 数组长度不符")
        if isinstance(schema.get("items"),dict):
            for j,x in enumerate(v):validate(x,schema["items"],f"{path}[{j}]",issues)
    if type(v) in (float,int):
        if v<schema.get("minimum",-math.inf) or v>schema.get("maximum",math.inf):issues.append(path+" 超出范围")
    if isinstance(v,str):
        if len(v)<schema.get("minLength",0) or len(v)>schema.get("maxLength",math.inf):issues.append(path+" 字符串长度不符")


def project(value,schema):
    if not schema:return value
    if isinstance(value,dict):
        props=schema.get("properties",{})
        return {k:project(v,props.get(k,{})) for k,v in value.items() if schema.get("additionalProperties") is not False or k in props}
    if isinstance(value,list) and isinstance(schema.get("items"),dict):
        return [project(v,schema["items"]) for v in value]
    return value


def public_result(case,doc):
    req,files,notes,schema=shape(case)
    public=dict(project(doc,schema))
    if "case_id" in case:public["case_id"]=case["case_id"]
    status=schema.get("properties",{}).get("status",req.get("status"))
    if isinstance(status,dict) and "status" in public:
        allowed=status.get("enum",[])
        options=("ok","success","completed") if doc["status"]=="complete" else (("partial","incomplete") if doc["status"]=="partial" else ())
        if allowed and public["status"] not in allowed:
            for label in options:
                if label in allowed:
                    public["status"]=label
                    break
    return public


def validate_result(case,doc):
    req,files,notes,schema=shape(case)
    obj=public_result(case,doc)
    problems=[]
    for k,rule in req.items():
        if k not in obj:problems.append(k+" 缺失")
        else:validate(obj[k],rule,k,problems)
    if schema:
        validate(obj,schema,"result",problems)
        try:
            from jsonschema import validators
        except ImportError:
            # Unsupported constraints are visible to the caller if no full validator is installed.
            def special(z):
                if isinstance(z,dict):
                    for key,v in z.items():
                        if key in ("$ref","anyOf","oneOf","allOf","not","if","contains","pattern","patternProperties","uniqueItems","multipleOf","exclusiveMaximum","exclusiveMinimum"):
                            yield key
                        yield from special(v)
                elif isinstance(z,list):
                    for i in z:yield from special(i)
            extra=sorted(set(special(schema)))
            if extra:problems.append("需安装 jsonschema 核验 "+", ".join(extra))
        else:
            try:
                # Never fetch schema references over the network.
                if re.search(r'"\$(?:dynamic|recursive)?[rR]ef"\s*:\s*"(?!#)',json.dumps(schema)):
                    problems.append("外部 Schema 引用需离线核验")
                else:
                    validator=validators.validator_for(schema)
                    validator.check_schema(schema)
                    for err in validator(schema).iter_errors(obj):
                        problems.append(str(list(err.absolute_path))+" "+str(err.message)[:175])
                        if len(problems)>20:break
            except Exception as exc:problems.append("Schema 需核实 "+str(exc)[:160])
    return list(dict.fromkeys(problems))


def headers(rule):
    if isinstance(rule,list) and all(isinstance(a,str) for a in rule):return rule
    if not isinstance(rule,dict):return []
    for key in ("columns","required_columns","header","headers"):
        if isinstance(rule.get(key),(list,dict)):return list(rule[key])
    if not (rule.keys() & {"path","name","format","type","description","filename","schema","required"}):
        return list(rule)
    return []


def file_problems(root,files,skip=()):
    issues=[]
    for k,rule in files.items():
        if k in skip:continue
        try:
            p=under(root,k)
            need(p.is_file() and p.stat().st_size,"文件不存在或为空")
            ext=p.suffix.lower()
            if ext in (".csv",".tsv"):
                with p.open("r",encoding="utf-8-sig",newline="") as fh:
                    it=csv.reader(fh,delimiter="\t" if ext==".tsv" else ",",strict=True)
                    names=next(it,[])
                    need(names and len(set(names))==len(names) and all(text(x) for x in names),"空表头或列名重复")
                    miss=set(headers(rule))-set(names)
                    need(not miss,"缺少列 "+str(sorted(miss)))
                    count=0
                    for i,row in enumerate(it,2):
                        need(len(row)==len(names),f"第 {i} 行列数不符")
                        count+=1
                    if isinstance(rule,dict):
                        need(count>=rule.get("min_rows",0),"记录数不足")
                        if rule.get("exact_columns") is True:need(names==headers(rule),"列顺序或数量不符")
            elif ext=='.json':read(p)
            elif ext=='.py':compile(p.read_text('utf-8-sig'),k,'exec')
            elif ext in ('.png','.pdf','.jpg','.jpeg'):
                with p.open("rb") as f:b=f.read(12)
                need(b.startswith({".png":b"\x89PNG\r\n\x1a\n",".pdf":b"%PDF-",".jpg":b"\xff\xd8\xff",".jpeg":b"\xff\xd8\xff"}[ext]),"文件类型不符")
                if ext!=".pdf":
                    try:from PIL import Image
                    except ImportError:pass
                    else:
                        with Image.open(p) as im:im.verify()
            elif ext in (".md",".txt",".sql"):
                need(text(p.read_text("utf-8-sig")),"空白文档")
        except Exception as exc:issues.append(k+" "+str(exc)[:200])
    return issues


def inspect(case,root):
    req,files,notes,schema=shape(case)
    issues=list(notes)
    issues+=file_problems(root,{"result.json":{},**files})
    try:
        v=read(Path(root)/'result.json')
        need(isinstance(v,dict),"result.json 应为对象")
        need((type(v.get("case_id")),v.get("case_id"))==(type(case.get("case_id")),case.get("case_id")),"case_id 不符")
        if schema:
            validate(v,schema,"result",issues)
        issues+=validate_result(case,v)
        if schema and v!=public_result(case,v):
            issues.append("实际输出与严格 schema 不一致")
    except Exception as e:issues.append("result.json "+str(e)[:200])
    return {"fields":list(req),"files":list(files),"issues":list(dict.fromkeys(issues)),
            "scope":"结构、编码、显式类型和文件检查。需对照原文再核对数值、图面和未结构化要求。"}


if __name__=="__main__":
    if len(sys.argv)!=3:raise SystemExit("python -B contract.py INPUT OUTPUT")
    result=inspect(read(Path(sys.argv[1])/"case.json"),Path(sys.argv[2]))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(1 if result["issues"] else 0)
