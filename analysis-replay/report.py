"""Cross-check serialized observations, marks and estimates before rendering the report."""
import csv
from collections import Counter
from cohort import get,sha,provenance
from draw import reconcile
from estimate import explain
from recalculate import verify


def build_report(plan,root,version,source):
    def read(name):
        with (root/name).open(encoding="utf-8",newline="") as f:
            return list(csv.DictReader(f))
    data=get(root/"cohort.json")
    log=data["log"]
    result=get(root/"results.json")
    chart=get(root/"plot.json")
    if chart["source"]!=source or log["sha256"]!=source or result["groups"]!=data["summary"]:
        raise ValueError("source or group summaries disagree")
    if any(sha(root/name)!=digest for name,digest in chart["hashes"].items()):
        raise ValueError("plot changed")
    for name,records in [("records.csv",provenance(data)),("analysis.csv",data["rows"]),("summary.csv",data["summary"])]:
        expected=[{k:"" if v is None else str(v) for k,v in row.items()} for row in records]
        if read(name)!=expected:
            raise ValueError("serialized values disagree: "+name)
    n=log["n_input"]
    exclusions=log["excluded"]
    if (sorted(r["record"] for r in data["rows"]+exclusions)!=list(range(1,n+1))
            or len(log["source_rows"])!=n or result["n"]!=log["n_used"] or result["excluded"]!=len(exclusions)):
        raise ValueError("input partition not conserved")
    counts=reconcile(data,chart["kind"],read("marks.csv"))
    if counts!=chart["checked_group_n"] or counts!={g["group"]:g["n"] for g in result["groups"]}:
        raise ValueError("figure denominators disagree")
    if chart["kind"]=="paired":
        from contrasts import match
        links=[[k,b["record"],a["record"]] for k,a,b in match(data["rows"],data["order"])]
        if chart["connections"]!=links:raise ValueError("pair links differ")
    inference=verify(root).get("inference_checked",[])
    labels={"df":"自由度","p":"p 值","ci":"置信区间","welch_pairs":"两两比较及多重校正"}
    checks=("另已复核主检验的"+ "、".join(labels.get(a,a) for a in inference)+"。" if inference else "仅对可用的主估计和样本量做复核。")
    if result["method"]=="spearman" and "ci" in inference:
        checks+="区间沿用同一随机序列，独立计算重抽样秩和分位数。"
    if result["method"] in ("welch","paired"):
        from contrasts import audit_contrast
        audit_contrast(root,result)
        checks="另从观测表调用 SciPy 的 t 检验接口核对双侧 p 值、自由度和置信区间。"
    pop=log.get("population",{})
    if pop.get("status")=="matched":
        scope=f"按 {', '.join(pop['keys'])} 逐键对照独立清单，清洗前 {pop['expected']} 个观测单元，未发现遗漏或额外记录。依据为 {pop['basis']}。"
    elif pop:
        scope="**范围限制**　仅核对 SQL 返回的记录。缺少独立样本清单，无法确认查询前有无遗漏。"
    else:
        scope="按源文件表头后的逻辑记录计数。"
    plot=plan["plot"]
    labels={"welch":"双侧 Welch t 检验","paired":"配对 t 检验","describe":"描述统计","anova":"单因素方差分析",
            "welch_anova":"Welch 方差分析","linear":"一元线性回归","kruskal":"Kruskal–Wallis 检验",
            "pearson":"Pearson 相关分析","spearman":"Spearman 秩相关分析"}
    sections=["# "+plot["title"], f"{plan['design']} · {labels[result['method']]}",
              explain(plan,result).strip(),"## 样本去向",plan["basis"],scope,
              f"输入 **{n}** 条，纳入 **{log['n_used']}** 条，排除 **{len(exclusions)}** 条。"]
    reasons=Counter(s for r in exclusions for s in r["reasons"])
    def identify(i):
        keys=plan.get("key") or pop.get("keys") or []
        return "/".join(str(log["source_rows"][i-1][k]) for k in keys) if keys else f"第 {i} 条"
    def sample_ids(indices):
        names="、".join(identify(i) for i in indices[:6])
        return names+(f" 等 {len(indices)} 条" if len(indices)>6 else "")
    if reasons:
        terms={"outside_scope":"不在指定分析范围","incomplete":"缺少另一条件的合格记录","missing":"缺失","invalid":"无效数值","outside_approved_bounds":"超出约定范围","duplicate":"完全重复"}
        items=[]
        for reason in sorted(reasons):
            field,_,issue=reason.rpartition(":")
            ids=[r["record"] for r in exclusions if reason in r["reasons"]]
            items.append(f"{sample_ids(ids)} 的 {field} {terms.get(issue,issue)}" if field else f"{sample_ids(ids)} 完全重复")
        sections.append("因"+"，".join(items)+"，共排除 "+str(len(exclusions))+" 条记录。")
    sections.append(f"按原始记录比较，完全重复 {log['exact_repeat_rows']} 行，重复观测键 {len(log['duplicate_groups'])} 组。"
                    if plan.get("key") else f"完全重复 {log['exact_repeat_rows']} 行。未指定独立键，无法验证编号唯一性。")
    if "mirror" in log:
        m=log["mirror"]
        scope=f"按键比对 {m['source']['source']} 共 {m['checked']} 条，核对字段为 {', '.join(m['compared'])}。镜像不另计样本。发现 {len(m['conflicts'])} 处字段差异。依据为 {m['source']['basis']}。"
        for field,rule in m["compared"].items():
            if isinstance(rule,dict) and ("scale" in rule or "atol" in rule):
                scope+=f" 镜像 {rule.get('ref',field)} 乘 {rule.get('scale',1)} 后与 {field} 比较，允许绝对误差 {rule.get('atol',0)} {rule.get('unit','')}。"
        if m["conflicts"]:
            scope+="采用主表值。以下列出前 12 处，全部明细见 cohort.json。"
            for item in m["conflicts"][:12]:
                scope+=f"\n\n- {' / '.join(item['key'])} 的 {item['field']}，主表 {item['primary']}，镜像 {item['mirror']}，镜像换算系数 {item['scale']}。"
        sections.append(scope)
    if pop.get("values"):
        sections.append("已按观测键另查来源值，核对字段为 "+"、".join(pop["values"])+"。字段映射及误差范围见 cohort.json。")
    if log.get("rule_audit"):
        sections.append("清洗规则复核（同一条记录可触发多项规则，排除总数按记录去重）\n\n"+
            "\n".join(f"- {a['field']} 的 {a['rule']} 规则命中 {a['hits']} 条，涉及排除 {a['excluded']} 条。" for a in log["rule_audit"]))
    extra=set(log["fields"])-set(plan.get("key",[]))-{plan.get(k) for k in ("x","y","group","pair")}
    included={r["record"] for r in data["rows"]}
    for field in sorted(extra):
        blank=[i for i,v in enumerate(log["source_rows"],1) if v[field] is None or not str(v[field]).strip()]
        if blank:sections.append(f"附加字段 {field} 为空的记录共 {len(blank)} 条（{sample_ids(blank)}），其中纳入 {len(included.intersection(blank))} 条。该字段未作为排除条件。")
    for field in filter(None,(plan.get(k) for k in ("group","pair","x","y"))):
        count=sum(r[field] is None or not str(r[field]).strip() for r in log["source_rows"])
        sections.append(f"{field} 原始空值 {count} 条。")
    if plan.get("x"):
        distinct=len({(r["x"],r["y"]) for r in data["rows"]})
        sections.append(f"纳入观测有 {distinct} 个不同坐标，同一坐标的各条记录分别计入。")
    if log["duplicate_groups"]:
        sections.append(f"发现 {len(log['duplicate_groups'])} 组重复键，采用 {plan.get('duplicates','error')} 规则。")
    flags=log["iqr_review_only"]
    if flags:
        sections.append(f"组内按 1.5 倍四分位距标记 {len(flags)} 条（{sample_ids(flags)}），均保留在分析中。")
    elif any(g["n"]>=4 for g in result["groups"]):
        sections.append("样本数达到 4 的组中，按 1.5 倍四分位距未标出极端值。")
    if "influence" in result:
        s=result["influence"]
        flip="有剔除结果与主估计方向相反" if s["reversal"] else "未观察到与主估计方向相反的结果"
        unit="整对" if result["method"]=="paired" else "独立观测"
        sections.extend(["## 单个样本对结论的影响",
            f"逐一剔除{unit}，共重算 {s['n_units']} 次。剔除 {s['low_unit']} 时均值差最小，为 {s['minimum']:.6g} {plan['unit']}，"
            f"剔除 {s['high_unit']} 时最大，为 {s['maximum']:.6g} {plan['unit']}。{flip}。"
            f"判断方向翻转时，绝对值不超过 {s['zero_atol']:.8g} {plan['unit']} 的差值按零处理。"
            "该范围仅描述对单个样本的敏感性，不能作为置信区间。主分析保留全部合格样本。[逐项结果](sensitivity.csv)"])
    if plan.get("interpretation"):
        sections.extend(["## 解读与局限",plan["interpretation"]])
    formats=plot.get("formats",["png","pdf"])
    ext=next((x for x in ("png","svg") if x in formats),None)
    sections.extend(["## 观测与图形",f"![{plot.get('ylabel',plan['y'])}](figure.{ext})" if ext else "[查看图形](figure.pdf)",
                     (root/"caption.md").read_text(encoding="utf-8").strip()])
    links=" · ".join(f"[{name}]({name})" for name in ("records.csv","analysis.csv","summary.csv","results.json","marks.csv","cohort.json","plan.json"))
    sections.extend(["## 复核依据",links,
                     "已从导出的观测表复算组均值及适用的主估计或检验统计量，核对图中记录和分母。"+checks,
                     "records.csv 保留输入各列、纳入状态和原因。记录号从 1 开始，对应 cohort.json 中 log.source_rows 的顺序。原始字段、查询和排除明细见同一文件。",
                     f"输入 `{log['source']}`，SHA-256 `{source}`。运行版本 `{version}`。"])
    import matplotlib,sqlite3
    sections.append(f"运行环境为 Python {log['python']}，NumPy {log['numpy']}，SciPy {result['scipy']}，Matplotlib {matplotlib.__version__}，SQLite {sqlite3.sqlite_version}。")
    (root/"report.md").write_text("\n\n".join(sections)+"\n",encoding="utf-8")
