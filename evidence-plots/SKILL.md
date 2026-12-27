---
name: evidence-plots
description: "科研数据可视化与论文图。Create and verify scientific figures from SQLite, CSV, TSV or Excel. Use for distributions, correlations, group differences, uncertainty, paired measurements, time series, editable plots, statistical captions and reproducible exports."
---

# 从原始观测到可复画的论文图

**一张标准图只需一个配置。** 先读任务、case.json、数据字典与真实表头。选下方一种图，替换字段。make.py 负责读全表、处理缺测、统计、绘图和导出，交付绘图源码、独立的 rerun.py、PDF、SVG、PNG、英文图注、CSV 与 result.json。工单只要论文图和 Python 代码也适用。

## 怎样运行

Use the built-in renderer for supported figures. If a JSON job is accepted, supply **one JSON object** from the examples below with the actual fields. The job is an input to the renderer. It produces the complete Python deliverable.

**只收 Python 程序时**，用这个完整脚本，把 job 换成实际配置。程序接收输入目录和空输出目录。交付目录自带引擎，换数据时运行其中的 rerun.py。若离开 Harbor，替换技能路径。[接口说明](guide.md#从脚本调用)。

```python
import sys
sys.path.insert(0, "/skills/weekly-skill")
from make import render_job
job = {"kind":"dist","key":"id","group":"arm","group_label":"Arm","y":"load","ylabel":"Load","unit":"N","width_mm":89}
raise SystemExit(render_job(job, sys.argv[1], sys.argv[2]))
```

## 配置怎么写

以下[模拟示例](guide.md#最小运行)共用声明 input 和 source 的 case.json。没有声明时补相对文件名 `input` 和真实出处 `source`。SQLite 指定 `table`，Excel 指定 `sheet`。

- `key` 用唯一记录键，复合键用数组。group、x、y、before 填原表列名。印刷标签用 group_label、xlabel、ylabel，单位单填，未知写 `"unit":"unit not reported"`。
- `columns` 写指定统计列名和列序。组码的统计列名为 `group`。按字典设置 missing 或 missing_by，明确事件、分母与配对方向。保留同值的不同记录。
- Copy the required width in mm. Keep design and limit specific to the study. Never infer independence, ranges, sample size or completeness from a preview. The renderer writes the caption from the full table. In Python use True and False.

**Distribution · 分布**　原始值、中位数、四分位数。按需标明并列众数或加 `"box":true`。

```json
{"kind":"dist","key":"id","group":"arm","group_label":"Arm","y":"load","ylabel":"Load","unit":"N","modes":true,"columns":["group","n","median"],"width_mm":89,"design":"One test per specimen.","limit":"Only the tested batches are described.","id":"load"}
```

**Mean · 均值**　独立性有依据才设 independent 并选 ci95 或 se。样本标准差用 sd，不画误差线用 none。

```json
{"kind":"mean","key":"id","group":"arm","group_label":"Arm","y":"load","ylabel":"Load","unit":"N","error":"ci95","independent":true,"raw":true,"columns":["group","n","mean","low","high"],"width_mm":183}
```

**Correlation · 相关**　原位散点。秩相关改用 `"corr":"spearman"`。密集时加 `"density":true` 看频数。只算总体时省略 group。

```json
{"kind":"relation","key":"id","x":"gap","xlabel":"Gap","x_unit":"mm","y":"load","ylabel":"Load","unit":"N","corr":"pearson","columns":["n","r"],"width_mm":183}
```

**Paired · 配对**　每行同一对象的先测 before 和后测 y。程序画逐对连线和差值点，mean、sd 均针对 y − before。长表改用 subject、stage、stages。

```json
{"kind":"pair","key":"id","before":"prior","y":"load","ylabel":"Load","unit":"N","error":"none","columns":["n","mean","sd"],"width_mm":183}
```

**Counts and rates · 件数与比例**　event_code 是分子所数的事件。比如合格记 yes，不合格记 no，计算不合格率就数 no。other_code 是另一个有效码，未知列在 missing。核实 hits 为事件数，n 为组内有效总数，pct 为百分数。

```json
{"kind":"rate","key":"id","group":"arm","group_label":"Arm","y":"flag","ylabel":"Failed inspection","event_code":"no","other_code":"yes","compare_counts":true,"columns":["group","hits","n","pct"],"width_mm":183}
```

组间差、阈值与敏感性见[比较方法](comparisons.md)。直方图、矩阵、森林图、趋势见[图形选项](guide.md#图形选项)。超出范围按[定制流程](custom.md)处理。

## 有终端时实际出图并检查

在 /app/work 写 job.json。按现场路径替换目录。默认英文和 600 dpi，中文加 `"lang":"zh"`。依赖及安装见[指南](guide.md)。

```sh
S=/skills/weekly-skill I=/input O=/app/output
python -B "$S/make.py" scan "$I"
python -B "$S/make.py" plan job.json "$I"
python -B "$S/make.py" job.json "$I" "$O"
python -B "$S/make.py" check "$O" "$I"
```

1. 用 scan 的 read_as 核实表和键。plan 核对完整观测、范围、事件方向与有效分母。多图用 [defaults 和 figures](guide.md#多图和来源)。保留 case_id，按 output_contract 逐项查 result.json。特殊字段用顶层 result 映射，例如 `@load.pdf`、`@load.text`、`@load.rows.0.n`，load 换成实际图名，默认 figure。见[交付契约](guide.md#交付契约)。
2. 打开 report.md，按实际尺寸看 PDF、灰度、轴、单位、图例、误差与注释。通过 inspect.html 查原行和分母，独立复算典型与异常读数。逐句核实图注和来源，核对页与快照只限授权分享。
3. 按 audit.md 和 evidence.json 区分材料缺失、无法判断和运行失败，未交齐标 partial。修订在新目录复跑，保留变更，确保最终交付放在规定目录。移交完整输出，用 `python -B "$O/rerun.py" "$I" NEW_DIR` 复画。

