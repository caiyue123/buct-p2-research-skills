---
name: evidence-plots
description: "科研数据可视化。按工单和实际数据字典将 CSV、TSV、SQLite 或 Excel 变成接近 Nature 栏宽和字号的可编辑论文图、独立图注、数表和可复跑代码。适用于分布、组间差异、相关、配对、时间序列、区间和分母的比较，也可从成图反查坐标、统计量与原始记录。"
---

# 从原始数据到可核对的论文图

先读工单、字典和交付要求。确定读者要从每幅图判断什么，再定观察单位、分母、单位、缺失码与方法。用户指定的图型、语言、文件名和统计口径优先。先完成必需图，一项比较用一幅能读出答案的图。不要为凑面板混合不同的问题。

## 先把首稿画出来

S 为本技能目录，INPUT 为原数据，OUT 和 FRESH 是不同的新目录。Harbor 中先看 /input/task.md 与 /input/case.json，S 通常为 /skills/weekly-skill，在 /app/work 写 job.json，用 /input 生成到空的 /app/output。先核对 NumPy、Matplotlib、Pillow 和 PyMuPDF，秩相关及 t 区间另需 SciPy，xlsx 另需 openpyxl。多图可写在同一个 figures 对象中，直接运行。

```sh
python -B S/make.py inspect INPUT/data.csv
python -B S/make.py job.json INPUT OUT
python -B S/make.py check OUT INPUT
python -B OUT/rerun.py INPUT FRESH
```

下面是可直接运行的 job.json，使用[六行演示数据](guide.md#最小运行)。换成真实文件、字段、唯一键、单位、研究设计与限制。SQLite 加 table，Excel 加 sheet。无唯一键且明确按物理行计数时用 row_key:true。需要在两台电脑保持英文版面时可指定共同字体 "font":"DejaVu Sans"。中文设 lang 为 zh，并核对字形。

```json
{"figures":{"load":{"input":"data.csv","key":"id","kind":"dist","group":"arm","group_label":"Arm","y":"load","ylabel":"Failure load","unit":"N","source":"Specimen log","design":"One row per specimen.","limit":"The cohorts differ in composition.","width_mm":89,"modes":true,"columns":["group","n","median"]}}}
```

## 选择最少的必要参数

| 读图任务 | kind 与设置 |
|---|---|
| 典型值、离群、同值、离散龄期 | dist 设 group、y。要并列众数用 modes:true，同值点只沿垂直方向错开。highlight 用原始组名数组。物种名可用 italic_labels:true |
| 均值、离散程度或不确定性 | mean 设 group、y、error（ci95、sd、se 或 none）。有独立性依据才用 independent:true。要看全部观测加 raw:true |
| 现成的估计和一至两档区间 | forest 设 group、y、low、high、interval。需读出是否包含参考值可加 reference 数字及 reference_column:true，优先双栏 |
| 总体和组内相关 | relation 设 x、x_unit、xlabel、y，可加 group。默认 Pearson，秩相关用 corr 为 spearman。双栏 2–5 组可用共同量程分面，逐面印出系数和 n。只要散点与系数图用 facets:false，另需两变量的分布用 marginals:true 和 183 mm |
| 两次测量的差值 | pair 长表设 subject、stage、stages 和 y，宽表设 before 和 y。获准平均技术重复才用 technical 为 mean。小样本逐对展示用 pair_rows 为 index，允许公开的短试样号可用 key |
| 时程与缺口 | trend 设 x、x_unit、y，可加 group 与计划时点 schedule，日期加 date:true。保留未测时点，不跨缺口连线 |
| 事件数、分母、组内占比 | rate 设 group、y 和真实的 success、failure 编码。连续值改用 cutoff（如 {"op":">=","value":5}）及 unit。要并排判断两个排名加 compare_counts:true 和 183 mm |
| 共同分箱与最高频箱 | hist 设 y、bins，可加 group。给定等宽边界时，peak_bins:true 标出最高频数及全部并列箱。scale 可选 percent 或 count |
| 单条观测对相关的影响、多指标关系 | 小样本逐条留出用 sensitivity，相关矩阵用 matrix。见[图形选项](guide.md#图形选项) |

**没有现成组别列时**，一至三列的阈值组合可用 group 的 tests 和 levels 在原表上分组，无需预写派生列。若换表时来源或模拟标记跟着 case.json 变化，用 case_note 指定原文的字段名。见[分组与并列读数](guide.md#分组与并列读数)。

## 把图交给别人前

1. 每个图名对应一个目录。默认有 figure.pdf、figure.svg、figure.png、caption.md、values.csv。用 columns 控制表头与列序，顶层 aliases 改交付路径。result 可绑定 @load.pdf、@load.table、@load.caption、@load.rows、@load.leaders.median 等，保留并列。对照实际 case_id 和 [交付契约](guide.md#交付契约)，避免手填会随输入变化的结论。
2. 读 audit.md、evidence.json 与 result.json，逐图打开成图、灰度图、图注和数表。在成品尺寸检查字号、留白、图例和重合。至少选一个典型组和一个异常组从原表复算，核对分母、缺测、单位及结论。在 inspect.html 点图元或读数查看原行、计算、并列及排除项。labels.csv 记录印刷文字，marks.csv 的 source_rows 对应 records.csv 的 row 和 key。点选页和原表快照包含原列，勿公开敏感信息。
3. 保留 job.json、引擎和 rerun.py，用移动后的交付目录与原始输入重画。check 带 INPUT 会重读源表。仍须人工核对设计假设、单位、图注素材及固定结果字段。报错看 errors，待核看 review，必需图缺损如实标 partial。先修配置，换空目录重跑。当前输出满足工单即可使用。仅在需要复杂转换、拟合、特殊图型或原图修订时看[定制与复核](custom.md)。
