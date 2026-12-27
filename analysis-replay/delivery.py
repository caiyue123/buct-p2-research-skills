"""Map outputs to the supplied case. Do not assign unknown measures merely to fill a field."""
from __future__ import annotations
from pathlib import Path
from sources import need, keys, write_csv, under, save, text

DEFAULTS = {"rows": "rows.csv", "ledger": "ledger.csv", "summary": "summary.csv", "figure": "figure.png",
            "marks": "marks.json", "stats": "statistics.json", "report": "report.md", "comparison": "comparison.csv", "flow": "flow.csv", "residuals": "residuals.csv"}
RESERVED = {"result.json", "solve.py", "plan.json", "raw.json", "case.json", "audit.json",
            "conflicts.csv", "checks.json", "manifest.json", "replay", "code", "queries.sql", "impact.csv",
            "inventory.csv","sensitivity.csv","evidence.json","strata.csv","quality.csv","terms.csv","requirements.txt","review.json"}
UNIT_COLS = ["id", "unit_id", "group", "x", "y", "lines"]
LEDGER = ["line", "id", "unit_id", "group", "x_raw", "y_raw", "x", "y", "source_line", "conflict", "reason", "included"]
SUMMARY = ["group", "n", "mean", "sd", "median", "q1", "q3", "minimum", "maximum", "shapiro_p", "iqr_review"]
ROLES = {"n", "n1", "n2", "p", "p_holm", "r", "rho", "f", "t", "df", "df1", "df2", "eta2", "r2", "se",
         "low", "high", "slope", "intercept", "distinct_pairs", "difference", "input_n", "observations"}
MAPPED = {"p_value": "p", "pvalue": "p", "t_statistic": "t", "ci_low": "low", "ci_high": "high",
          "mean_difference": "difference", "f_statistic": "f", "n_total": "n", "raw_n": "input_n",
          "pairs": "n", "n_pairs": "n", "p_raw": "p", "raw_p": "p", "adjusted_p": "p_holm", "holm_p": "p_holm"}


def filenames(plan, analyses, root):
    overrides = plan.get("files", {})
    keys(overrides, DEFAULTS, "files")
    default = {**DEFAULTS, **overrides}
    seen = set(RESERVED)
    items = []
    for i, a in enumerate(analyses):
        files = {}
        for k, path in default.items():
            if i and k in ("report", "comparison"):
                continue
            if k == "comparison" and not plan.get("mirror"):
                continue
            if k == "residuals" and a["method"] != "linear":
                continue
            name = path if not i else "other/" + a['name'] + "/" + path
            dest = under(root, name)
            need(name == dest.relative_to(Path(root).resolve()).as_posix(), f"noncanonical path {name}")
            need(not name.casefold().startswith("code/") and not any(name.casefold() == s or name.casefold().startswith(s + "/")
                 or s.startswith(name.casefold() + "/") for s in seen), f"reserved, conflicting or duplicate name {name}")
            need(dest.suffix in ({".png", ".svg", ".pdf"} if k == "figure" else {Path(DEFAULTS[k]).suffix}),
                 f"unsupported extension for {k}")
            seen.add(name.casefold())
            if k == "figure" and dest.suffix != ".png":
                png = name.rsplit(".", 1)[0] + ".png"
                need(png.casefold() not in seen, "duplicate PNG")
                seen.add(png.casefold())
            files[k] = name
        items.append(files)
    return items


def value(obj, ref):
    x = obj
    for name in ref.split("."):
        if isinstance(x, list) and name.isdecimal():
            x = x[int(name)]
        else:
            x = x[name]
    return x


def contracts(case):
    from contract import shape
    req, files, notes, schema = shape(case)
    return req,list(files),notes


def ensure_contract(doc, req, prefix=""):
    """Mark unresolved fields explicitly, without populating optional schema properties."""
    from contract import as_schema
    notes=[]
    for key, rule in req.items():
        path=prefix+key
        spec=as_schema(rule)
        child={}
        if spec and isinstance(rule,dict) and "properties" in rule:
            child={k:rule["properties"].get(k) for k in rule.get("required",[])}
        elif spec is None and isinstance(rule,dict) and not any(k in rule for k in ("description","name","example")):
            child=rule
        if key not in doc or doc[key] is None:
            if child:
                doc[key]={}
            else:
                nullable=spec and (spec.get("type")=="null" or isinstance(spec.get("type"),list) and "null" in spec["type"])
                if key not in doc or not nullable:notes.append(path)
                doc[key]=None
                continue
        if child:
            if isinstance(doc[key],dict):notes+=ensure_contract(doc[key],child,path+".")
            else:notes.append(path+" (expected object)")
    return notes


def cells(data, c, plan, custom=True):
    cfg = plan.get("columns") if custom else None
    wide = custom and plan.get("row_unit") == "pairs"
    available = list(UNIT_COLS)
    items = c["values"]
    if wide:
        from collections import defaultdict
        from inference import paired_difference
        first, second = c["order"]
        pairs = defaultdict(dict)
        for r in items:
            pairs[r["unit_id"]][r["group"]] = r
        items = []
        for uid, obs in sorted(pairs.items()):
            one, two = obs[first], obs[second]
            items.append(dict(id=uid, unit_id=uid, first=one["y"], second=two["y"],
                              difference=paired_difference(one["y"], two["y"]), first_id=one["id"], second_id=two["id"],
                              lines=one["lines"] + two["lines"]))
        available = "id unit_id first second difference first_id second_id lines".split()
    defaults = ["id", "first", "second", "difference"] if wide else UNIT_COLS
    cols = cfg if cfg is not None else {k: k for k in defaults}
    need(isinstance(cols, dict) and cols and all(isinstance(v, str) and v and k.strip() for k, v in cols.items()),
         "columns maps output headers to row fields")
    if not wide:
        available += ["raw." + v for v in data["columns"]]
        meta = data["sources"].get("mirror")
        if meta:
            available += ["mirror." + v for v in meta["columns"]]
        elif plan.get("mirror"):
            available += [v for v in cols.values() if v.startswith("mirror.")]
    keys(dict.fromkeys(cols.values()), available, "row selector")
    for k, v in cols.items():
        if k in ("x", "y", "group", "lines", "first", "second", "difference", "unit_id") and k in available:
            need(k == v, "check row role " + k + " vs " + v)
        if k == "id":
            need(v == "id" or (v == "unit_id" and (wide or plan.get("subject") or (plan.get("analyses") or [{}])[0].get("subject"))),
                 "id should identify exactly one output record")

    def get(row, k):
        if k.startswith(("raw.", "mirror.")):
            need(len(row["lines"]) == 1, "raw projection requires one reading per row")
            source = data["records"][row["lines"][0] - 1]
            if k.startswith("raw."):
                return source["data"][k[4:]]
            idx = source["other_line"]
            return data["mirror_rows"][idx - 1][k[7:]] if idx else None
        if k == "lines":
            return ",".join(map(str, row[k]))
        return row[k]
    return [{key: get(r, ref) for key, ref in cols.items()} for r in items], list(cols)


def tables(root, plan, data, results):
    save(root / "raw.json", {"sources": data['sources'], "primary": [r['raw'] for r in data['records']],
                             "mirror": data['mirror_rows'], "inventory":data.get("inventory_rows",[])})
    if "inventory_rows_summary" in data:
        write_csv(root/"inventory.csv",data["inventory_rows_summary"],"signature primary other matched delta primary_lines other_lines".split())
    from stability import evidence_tables
    from derivation import terms
    terms(root,results)
    evidence_tables(root, data, results)
    save(root / "audit.json", dict(data['audit'], sources=data['sources'], issues=data['issues']))
    hdr = "id primary_line mirror_line reason column mirror_column primary mirror converted use".split()
    write_csv(root / "conflicts.csv", data["conflicts"], hdr)
    if plan.get("mirror"):
        write_csv(root / results[0][-1]["comparison"], data["comparisons"], hdr)
    import json
    sql = []
    for k, m in data["sources"].items():
        if "sql" in m:
            params = json.dumps(m.get("params", []), ensure_ascii=True, allow_nan=False)
            sql.extend(["-- " + k + " / parameters in execution order: " + params, m["sql"].rstrip().rstrip(";") + ";", ""])
    base_query=data["audit"].get("sql_crosscheck",{}).get("query")
    if base_query:
        sql.extend(["-- independent base record check",base_query+";",""])
    if sql:
        (root / "queries.sql").write_text("\n".join(sql), encoding="utf8")
    shifts = []
    for i, (a, c, s, f) in enumerate(results):
        rows, header = cells(data, c, plan, i == 0)
        write_csv(root / f["rows"], rows, header)
        write_csv(root / f["ledger"], c['ledger'], LEDGER)
        write_csv(root / f["flow"], [dict(r, groups=json.dumps(r["groups"], ensure_ascii=False, sort_keys=True)) for r in c["flow"]],
                  ["stage", "rows", "units", "valid_y", "mean_y", "median_y", "groups"])
        summary = [{k: (", ".join(g[k]) if k == "iqr_review" and k in g else g.get(k)) for k in SUMMARY} for g in s['groups']]
        write_csv(root / f["summary"], summary, SUMMARY)
        save(root / f["stats"], dict(s, exclusions=c["exclusions"], included_rows=c["included_rows"],
                                     semantics=a, blank_counts=c["blanks"]))
        if s.get("model_rows"):
            write_csv(root / f["residuals"], s["model_rows"], "id x y fitted residual leverage scaled normal_quantile".split())
        if (s.get("versions") or {}).get("applicable"):
            for z in s["versions"]["changes"]:
                shifts.append(dict(analysis=a["name"], **z))
    if shifts:
        write_csv(root / "impact.csv", shifts, "analysis id group primary other shift".split())


def contract_result(case, plan, data, results, env, root, issues):
    req, paths, notes = contracts(case)
    problems = list(issues) + notes
    audit = data['audit']
    # A point from a disputed membership or source can be shown as provisional, never as an established result.
    uncertain = bool(data["issues"])
    all_context = {}
    for a, c, s, files in results:
        available = {key: f for key, f in files.items() if key == "report" or (root / f).is_file()}
        ctx = {**s, **s["test"], "blanks": c["blanks"], "input_n": c['raw_n'], "files": available,
               "kept":c["included_rows"],"excluded":c["raw_n"]-c["included_rows"],"flow":c["flow"],"exclusions":c["exclusions"],
               "order":c["order"],"by_group":{g["group"]:g for g in s["groups"]}}
        if len(s["groups"])==1:
            for role in ("mean","sd","median","minimum","maximum","q1","q3","iqr_review"):
                if role in s["groups"][0]:ctx[role]=s["groups"][0][role]
        if "low" in s["test"] and "high" in s["test"]:ctx["ci"]=[s["test"]["low"],s["test"]["high"]]
        all_context[a["name"]] = ctx
    main = next(iter(all_context.values()), {})
    context = {**main, "audit": audit, "all": all_context, "inventory":audit.get("inventory",{})}
    names = main.get("files", {})
    doc = {"case_id": case.get("case_id"), "source": plan["source"],
           "limitations": " ".join(dict.fromkeys(a["limitations"] for a, _, _, _ in results)) or plan.get("limitations", "证据不完整"),
           "artifacts": names, "status": "complete", "issues": [], "changes": [],
           "evidence": {"source": "raw.json", "rules": "plan.json", "audit": "audit.json", "verification": "checks.json",
                        "source_files": {t: {"file": m["file"], "sha256": m["sha256"]} for t, m in data["sources"].items()}},
           "environment": env}
    if results:
        doc["changes"] = [dict(endpoint=a["name"], input_rows=c["raw_n"], kept=c["included_rows"], n=s["n"],
                               reasons=c["exclusions"], stage_table=f["flow"]) for a, c, s, f in results]
        doc["analysis"] = {k: {"n": ctx["n"], "method": ctx["method"], "test": None if uncertain or ctx["issues"] else ctx["test"],
                               "files": ctx["files"]} for k, ctx in all_context.items()}
        if not uncertain:
            doc.update({k: main[k] for k in sorted(ROLES) if k in main and not main.get("issues")})
        if not main.get("issues") and (not uncertain or (audit.get("only_value_disputes") and (main.get("versions") or {}).get("applicable"))):
            doc["n"] = main["n"]
        if audit.get("mirror_state") in ("aligned", "unequal coverage"):
            doc["conflict_ids"] = audit["conflict_ids"]
    doc["evidence"]["stages"]="evidence.json"
    if (root/"terms.csv").is_file():doc["evidence"]["calculation"]="terms.csv"
    doc["uncertainty"] = doc["limitations"]
    context["changes"]=doc["changes"]
    context["quality"]={k:audit[k] for k in ("input_n","duplicate_rows","duplicate_ids","duplicates_ignoring_key",
        "missing_counts","blank_counts","mirror_state") if k in audit}
    context["quality"].update(checks="checks.json",fields="quality.csv",audit="audit.json",analysis_issues={key:z["issues"] for key,z in all_context.items()})
    context["assumptions_list"]=list(dict.fromkeys(a["design"] for a,c,s,f in results))
    context["deliverables"]=list(dict.fromkeys([v for ctx in all_context.values() for v in ctx["files"].values()]
        +[n for n in ("solve.py","plan.json","checks.json","quality.csv","audit.json","queries.sql","terms.csv",
            "sensitivity.csv","comparison.csv","inventory.csv","impact.csv","strata.csv") if (root/n).is_file()]))
    if results and not uncertain and not main.get("issues"):
        from report import claim
        a,c,s,f=results[0]
        summary=claim(a,c,s).replace("**","")
        stable=s.get("stratified")
        if stable and stable["centered_r"] is not None:
            summary+=f" 按 {stable['column']} 去均值后 r = {stable['centered_r']:.6g}。"+("层内与总体方向相反。" if stable["opposite"] else "")
        context["summary"]=summary
        doc["summary"]=summary
        for k in ("main_result","results","key_results","findings","answer","conclusion","method","groups","diagnostics","assumptions","sample_size","limitations","unit","group_stats","statistics","test","cleaning","input_id","sources","change_log"):
            if k not in req or k in doc:continue
            rule=req[k]
            kind=rule.get("type") if isinstance(rule,dict) else rule
            auto={"method":a["method"],"groups":s["groups"],"diagnostics":s["diagnostics"],"unit":s["unit"],
                  "group_stats":s["groups"],"sample_size":s["n"],"test":s["test"],"assumptions":a["design"],
                  "input_id":plan["input"],"sources":list(v["file"] for v in data["sources"].values()),"change_log":doc["changes"]}
            if k in auto:doc[k]=auto[k]
            elif k in ("answer","conclusion","findings","main_result","results","key_results","statistics"):
                if kind=="array":doc[k]=[summary]
                elif kind=="object" or isinstance(rule,dict) and rule.keys()-{"description","type","name"} or k in ("statistics","results","key_results","main_result") and kind!="string":
                    doc[k]={"n":s['n'],"method":s['method'],**s["test"],"groups":s["groups"]}
                else:doc[k]=summary
    if case and (type(case.get("case_id")) not in (str, int) or not text(case["case_id"])):
        problems.append("case.json 缺有效 case_id")
    if not case:
        doc.pop("case_id")
    fields = plan.get('fields', {})
    need(isinstance(fields, dict) and not fields.keys() & {"case_id", "status", "issues", "changes", "source", "limitations", "environment"},
         "reserved result field or invalid fields mapping")

    def resolve(x, path):
        if isinstance(x, dict):
            return {k: resolve(v, path + "." + k) for k, v in x.items()}
        if isinstance(x, list):
            return [resolve(v, path + "." + str(i)) for i, v in enumerate(x)]
        need(isinstance(x, str) and x.startswith("$"), "bind fields to $paths, not to constants: " + path)
        role = path.split(".")[-1].lower()
        role = MAPPED.get(role, role)
        ref = x[1:]
        pathref = ref
        if ref.startswith("all."):
            parts = ref.split(".", 2)
            need(len(parts) == 3 and parts[1] in all_context, f"unknown endpoint in {x}")
            pathref = parts[2]
            endpoint = all_context[parts[1]]
        else:
            endpoint = main
        if role in ROLES and not (role == "n" and pathref == "pairwise" and path.split(".")[-1].lower() == "pairs"):
            allowed = {role, "test." + role}
            if role == "input_n":
                allowed.add("audit.input_n")
            if pathref.startswith(("alternatives.","groups.","by_group.","welch_check.")) and "." in path:
                if pathref.rsplit(".",1)[-1]==role:
                    allowed.add(pathref)
            need(pathref in allowed, f"role mismatch at {path}: expected {role}, got {x}")
            if path.split(".")[-1].lower() in ("pairs", "n_pairs"):
                need(endpoint.get("method") == "paired", "pair count requires paired method")
        if not results:
            return None
        if ref.startswith("audit.") and ref.split(".")[1] in ("conflict_ids", "checked", "missing_ids", "extra_ids", "paired_missing"):
            if audit["mirror_state"] not in ("aligned", "unequal coverage"):
                return None
        verified = pathref.startswith("files.") or ref.startswith(("audit.","inventory.")) or pathref in ("input_n","deliverables","quality","assumptions_list","changes")
        v = endpoint.get("versions") or {}
        if pathref in ("versions.min_difference", "versions.max_difference", "versions.spans_zero") and not v.get("applicable"):
            problems.append("无法确定来源选择范围 " + path + "，请核对样本、读数和两侧覆盖")
            return None
        if v.get("applicable") and audit.get("only_value_disputes") and not endpoint["issues"]:
            verified = verified or pathref in ("n", "n1", "n2", "observations", "versions.min_difference", "versions.max_difference", "versions.spans_zero")
        if (uncertain or endpoint.get("issues")) and not verified:
            return None
        try:
            return value(context, ref)
        except (KeyError, IndexError, TypeError):
            problems.append("未解析 "+path+" 对应的 "+x+"，请查统计底稿或改 fields")
            return None
    for k, v in fields.items():
        doc[k] = resolve(v, k)
    if not uncertain and results:
        for k in sorted(req.keys() - doc.keys()):
            role = MAPPED.get(k.lower(), k.lower())
            if k.lower() in ("pairs", "n_pairs") and main["method"] != "paired":
                continue
            if role in ROLES | {"mean","sd","median","q1","q3","ci","minimum","maximum","kept","excluded","order","exclusions"} and role in main and not main["issues"]:
                doc[k] = main[role]
            if role not in doc and k in ("figure","plot","chart","report","rows","table","code","sql"):
                role={"chart":"figure","plot":"figure","table":"rows"}.get(k,k)
                ref={"code":"solve.py","sql":"queries.sql"}.get(role,names.get(role))
                if ref and (ref==names.get("report") or (root/ref).is_file()):doc[k]=ref
    if uncertain and main:
        doc["provisional"] = {"scope": "主表可读取的记录，未获最终确认", "analysis": {k: ctx["test"] for k, ctx in all_context.items()}}
    missing = ensure_contract(doc, req)
    if missing:
        problems.append("待确认结果字段 " + "、".join(missing))
    from contract import shape, file_problems, validate_result
    problems.extend(file_problems(root,shape(case)[1],skip={names.get("report"),"result.json"}))
    doc["status"]="partial" if problems else "complete"
    problems.extend(validate_result(case,doc))
    problems = list(dict.fromkeys(problems))
    doc["issues"] = problems
    doc["status"] = "partial" if problems else "complete"
    return doc
