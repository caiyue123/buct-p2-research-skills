---
name: analysis-replay
description: "从科研原表、数据字典和 SQLite 到可复算的统计结果、清洗表、图和报告。处理多步骤数据分析、跨表对账、统计复核、分组比较、相关回归及旧分析交接，追踪样本选择和来源分歧如何改变结论。"
---

# 科研多步骤数据分析

读 /input/task.md、/input/case.json、字典与原件，按本次任务确定分析单元、目标、条件、来源优先级和交付物。平台先执行第一行。核实计划后用第二行生成结果、清洗表、图、报告和复跑程序。仅有 python3 时用它替换 python。

~~~sh
python -B /skills/weekly-skill/run.py start
python -B /skills/weekly-skill/run.py run /app/work/plan.json
~~~

## 从本次原件写计划

计划是一个 JSON 对象。**若 start 给出 draft**，打开 /app/work 下这个文件，按 plan_evidence.quotes 核对原文。特别查筛选、分组、缺测和交付字段。完全符合时，直接把第二行末尾的计划路径换成该文件。有差异时另存 plan.json 补齐。没有草稿可从 source_options 取路径，按下列规则写 /app/work/plan.json。

- input 写实际数据文件名，带后缀，相对输入目录。不要写工作区文件名。数据库另写 table 或只读 sql。无表头按字典给 header 列名数组。key 是记录编号列名，单表无编号用 `"row_id":true`。
- y 是目标列名，unit 是它的单位。写明来源 source、独立性前提 design 和解释限制 limitations。相同读数可来自不同个体。异常值先标记。根据原文用 missing 指定缺测码、where 指定筛选。两者均以列名为键，值分别为缺测码数组和保留值数组。
- method 必须符合委托和研究设计。仅描述用 describe。两独立组用 welch，给 group 和 order。order 第一项减第二项，比较部分组时 include 与 order 相同。配对用 paired，加 pair 指个体编号。
- 多组用 anova 或 welch_anova，给 group。需要两两 Welch 和 Holm 时才设 `"pairwise":true`。两连续量用 pearson、spearman 或 linear，给 x 和 xunit，去掉 group、order。要比较总体和层内趋势，在 pearson 加 strata 指分层列。
- 可缺标签用 LEFT JOIN，附表筛选写入 ON，用 population 对名册。核查旧列与别名。另看标签完整子集用 observed_only。同批来源有共享编号用 mirror，无共享编号用 inventory 核对字段组合和次数，不能直接叠加。去重对照和复测见[配方](recipes.md)。

[七行完整例子](guide.md)供练习。实际调用只沿用结构。按 start 的 result_paths 对照原始 output_contract，逐项保留要求的字段和 case_id。按需用 fields 绑定计算路径、columns 指定交回列、files 调整文件名。[字段表](recipes.md#常用字段)列出可用路径。

## 核对后交付

先打开 /app/output 的 result.json、报告、图和表，核对各项要求、分母、方向、单位和区间。在平台从原件重算，抽查主估计。第三行可换到新目录复跑，已有目录请换名。

~~~sh
python -B /skills/weekly-skill/run.py check /app/output /input
python -B /skills/weekly-skill/run.py explain /app/output
python -B /app/output/solve.py /input /app/work/out2 /app/work/work2
~~~

本地以 S、INPUT、OUTPUT、WORK 代指本目录、原件、空输出目录和工作区。用 `python -B S/run.py start INPUT WORK` 和 `python -B S/run.py run plan.json INPUT OUTPUT WORK`。抽查原始记录用 `python -B S/run.py trace OUTPUT 编号`，填入实际编号。

失败看 WORK/run.json。partial 时按 evidence.json 和 issues 核实并说明缺口。原件未变可用 `python -B S/run.py revise PLAN INPUT OUTPUT WORK` 在完整订正后归档旧稿，否则向新目录 run。超出范围只补所缺步骤，随附代码。自写分析也能用 `python -B S/contract.py INPUT OUTPUT` 查结构，仍须核实科学含义。

[依赖与恢复](guide.md) · [统计方法与限制](methods.md)
