---
name: analysis-replay
description: "多步骤科研数据分析。读取真实表格、数据字典和 SQLite，按样本核对两份来源、清洗、统计检验、制图、撰写报告，追踪冲突对结论的影响，交付能换数据复跑的代码与证据。适合实验记录、统计复核和接管旧分析。"
---

# 多步骤科研数据分析

读真实任务、字典和原表。先确定样本键、组别顺序、单位、筛选、缺失码、重复处理和需要交付的文件。特别核对原表和数据库是同一批记录的不同版本、补充资料，还是不同批次。不得用记忆值、同名示例数据或预制答案替代输入。

## 优先跑通原始数据

S 表示本文件所在目录。Harbor 通常将它放在 /skills/weekly-skill。读 /input/task.md 和 /input/case.json，使用 /app/work，交付到 /app/output。常见工单先用一份计划生成可读初稿。程序生成中文报告、图、逐行账本、结果与可移交的 solve.py。使用新目录调试，最终用核实过的计划生成交付。

~~~sh
python -B S/run.py inspect INPUT
python -B S/run.py run plan.json INPUT OUTPUT WORK
python -B S/run.py check OUTPUT INPUT
~~~

模拟独立试样的 plan.json 如下，按实物更换列名和依据。差值一律为 order 第一组减第二组。用 include 明确选择部分组。

~~~json
{"input":"measure.csv","key":"id","group":"arm","order":["A","B"],"y":"load","unit":"N","method":"welch","source":"字段说明第 2 节，载荷列","design":"每个编号是一份独立试样","limitations":"结论限本批试样","missing":{"load":[-99]}}
~~~

## 选择计划字段

| 问题 | 最少需要改什么 |
|---|---|
| 多组均值 | method 填 anova 或 welch_anova。若指定全部两两 Welch 与 Holm，加 `"pairwise":true,"alpha":0.01` 等实际阈值，组对用 `$pairwise` |
| 两个连续变量 | 去掉 group 和 order。指定 x、xunit、y、unit。按问题选 spearman、pearson 或 linear，拟合会附残差图及逐点诊断 |
| 只取某时点 | `"where":{"day":[28]}` 按数值核对，`["028"]` 按文本。按条件取样前先核对全表 |
| 两份对应记录 | mirror 指定另一文件、键和字段。单位换算用 scale 和 atol。额外测量列可显式给 type 为 number。只有字典明确才指定 authority 为 primary |
| 关联可选资料 | 以名册为主，筛选辅助表的条件放入 LEFT JOIN 的 ON 中。population 查名册并核对键和频次。纳入后标签缺失可取 `$blanks.label` |

交付字段可直接用 `"fields":{"estimate":"$test","used":"$n"},"columns":{"sample":"id","value":"y"},"files":{"rows":"data/units.csv","figure":"chart.png","report":"analysis.md"}`。按实际要求调整，原 case_id 自动保留。具体见以下短例。

- [按原工单适配](recipes.md)含可直接调用的 Python 入口、交付字段、配对宽表、复测、多终点、同批次双来源和单位换算。对照 output_contract 逐项检查。若调用方要求另写入口，在入口里调用 run.run 即可。
- [完整小例与取数](guide.md)涵盖 CSV、Excel、JSON、SQLite、主键、缺测、只读查询与恢复。主表和镜像不叠加。无优先依据时保留争议并给出可支持的部分。
- [方法与边界](methods.md)涵盖描述、独立或配对检验、方差分析、相关、回归、多重比较和敏感性。按照设计与工单选方法，不能从显著性反推清洗规则。缺乏依据时先给描述。

## 交付前

逐项核实结果要求，打开 result.json、report.md 和图，检查分母、单位、方向、图点、区间与术语。查看 flow.csv 和 ledger.csv，用 `python -B S/run.py trace OUTPUT 编号` 追踪一条会改变结论的记录。用 `python -B OUTPUT/solve.py INPUT NEW_OUTPUT NEW_WORK` 换路径复算。保留已有成果。失败先看 WORK/run.json 的阶段和具体原因。部分结果须说明哪些结论待定及需要补齐什么。

工单超出覆盖范围时，仅对未覆盖的部分补程序，按需调用 [独立核验工具](methods.md#自写脚本) 或读取函数。入口一并带齐查询、必要依赖和复核证据。不要把字段存在性检查当成科研判断。
