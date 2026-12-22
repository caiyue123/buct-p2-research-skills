---
name: unitwise-stats
description: "统计分析与结果解读。科研 CSV、SQLite 的分组描述、均值和配对比较、相关、单因素分析与多指标校正。区分读数和独立对象，生成中文报告、图、逐行证据、按工单映射的 JSON 和可复跑代码。"
---

# 先确定比较谁，再判断能否外推

读真实 task.md、case.json、字典与样本，查表结构、键、单位、缺失码和输出合同。写下独立单位、比较方向、预设指标与校正范围。以指定任务为准，不凭数据集名猜题。判断依据不足时，保留可算的描述，列出需要确认的设计事实。

## 最短路径

在工作区写一个 plan.json。**先填计划，直接生成完整交付。** 目录变量 S 指向本文件所在目录，平台通常为 /skills/weekly-skill。以下命令在工作区运行。

~~~sh
S=/skills/weekly-skill
python -B "$S/study.py" plan.json /input /app/output
~~~

输入文件相对输入目录，输出目录须新建或为空。也支持 `python -B "$S/study.py" --bundle plan.json code` 直接生成可移交的 code/run.py、plan.json 和所需模块，再执行 `python -B code/run.py 输入目录 新输出目录`。无需安装本 Skill。使用 Python 3.10+，NumPy、SciPy、Matplotlib。路径可自定，保留原始输入。

~~~json
{"input":"trial.csv","key":"id","basis":"试件记录第 3 列","design":"两组独立试件","independence_basis":"同一批中每个 id 为独立试件","method":"welch","group":"arm","order":["B","A"],"y":"load","unit":"N","fields":{"counts":"$groups.*.n","difference":"$estimate","interval":"$ci","p":"$p","state":"$status"}}
~~~

`fields` 左侧严格按本次 output_contract，右侧用 `$` 取 facts.json 的值，支持嵌套、从 0 开始的下标和 * 展开。case_id 自动读取。首次不写 fields 可在临时目录看 facts.json 后补映射。不要猜字段或写固定答案。[方法与映射表](methods.md)含最小数据、查询、参数及边界。

把研究问题填入 title，用 names 指明人能读懂的列名（含组、横轴、指标），labels 指定图中短名。报告按数据回答方向、大小、证据和适用范围，含失伴表、权重贡献或合并趋势解释。先核对生成结果，题意已覆盖时可直接交付。措辞或映射有误时，优先改计划并在空目录重跑。需要更多分析时保留新增代码和来源。

## 按设计选择

- **读数**　key 是导入键，重复先核实。只折叠同键完全相同行时设 `duplicates:"collapse_exact"`。技术重复给 unit_id、`replicates:"mean"` 和 replicate_basis。异常标记后保留。SQLite 给 sql，镜像给 mirror，显式 JOIN 给 population。
- **缺失**　把工单明确的缺失码写进配置，不能只写在说明里。即使当前样本只有空白，也要列全获准的写法。例如字典确认文本 NULL 和数值 −99 均缺失时，写 `"missing":{"x":["NULL"],"y":["NULL"]},"numeric_missing":{"y":[-99]}`。改用实际列名。SQL NULL 自动识别，CSV 文本按声明核对。
- **差值**　order 首组减次组。独立均值 welch，配对长表 paired 另给 pair。批准只用完整对时设 `incomplete_pairs:"complete_only"` 和 pair_exclusion_basis。工程阈值用 practical_difference，已知名册物理上下界另给 roster_range 和 range_basis。
- **多指标**　同设计用 outcomes 字段到单位的字典替换 y 与 unit，给 family_basis，各自纳入并保留预定 Holm 族。`$items.*.estimate` 依声明顺序返回。names 提供报告用的中文列名，labels 提供绘图英文别名。自动列出主表、流失名单和权重贡献。多组用 welch_anova 或有合并方差依据的 anova，按要求给 contrasts。总体和指定对比分开解释。
- **关联**　pearson、spearman、linear 加 x 和 x_unit，分组时给 pool_basis。`$groups.*.y_n` 按单列，`$groups.*.n` 按成对记录。分层估计仅描述，合并关联不能证明每层如此或存在因果。只描述用 describe。

- **可能成簇**　无分层的 Pearson 或 Spearman 可加 cluster_by 和 cluster_basis，按整簇重抽检验区间敏感性。簇须有明确来源，不能把重复行号当成独立性依据。不能沿用逐行 p 值作整簇推断。

## 交付前

打开 report.md 和 figure.png，回查分母、单位、图例、方向、区间与原问题。运行 `python -B "$S/verify.py" 输出目录 输入目录` 复核。partial 要说明影响到哪些组，保留 null 和原因。failure.json 指明阶段，在新目录修复。若任务超出内置方法或要求其他格式，在 /app/work 自写适配并实跑，按原合同交付真实文件与代码。不能为了使用脚本而改题、换假设或删除困难样本。
