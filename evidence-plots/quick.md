# 一份清单生成一组图

`python -B /skills/weekly-skill/quick.py recipe.json run1`。复制所需的条目，ID 用字母数字、短横线或下划线。defaults 仅放共用字段，单图同名字段整体覆盖。input、schedule、case 相对清单原位置。以下是示意字段，按原件改写。

```json
{
 "defaults":{"input":"tests.csv","key":"id","y":"force","unit":"N","design":"Independent specimens","width_mm":100,"ylabel":"Load"},
 "figures":{
  "groups":{"kind":"distribution","title":"Load by arm","group":"arm","reason":"Show individual readings and spread."},
  "labels":{"kind":"means","title":"Mean load by arm","group":"arm","group_label":"Arm"},
  "mean":{"kind":"interval","title":"Mean load","group":"arm","error":"sd","reason":"Show variability across specimens."},
  "rel":{"kind":"scatter","title":"Load by time","x":"hours","x_unit":"h","xlabel":"Duration","reason":"Retain coordinates and counts."}
 }
}
```

- means 和 interval 依问题择一。means 给出独立组 n、均值、双侧 95% t 区间及端点，与 paired 统一样式，限线性轴、少量短标签。未达到两例时不报区间。写 values.csv、sources.csv、cohort.json、study.json 等，默认三格式、508 dpi。独立性与分布条件需核对。
- distribution、interval、scatter、trend 使用 [plan.md](plan.md) 的字段，把 plot 内字段直接放到单图顶层。trend 同散点，x 在同组内唯一。interval 要给 error 为 sd、se 或 ci95。指定 `"missing":{"force":["NA",-99]}` 处理字典缺失码，bounds 为闭区间。group 可配 order 字符串数组。每个轴单独填名称和单位。不确定单位写 unknown。可设 height_mm、dpi、formats，默认三格式、320 dpi。
- 全部入口可设 key 为单列或数组。SQLite 必写 sql，明确选列与排序，可加 params，JOIN 加 population 参照，见 plan.md。例 `"input":"bench.db","sql":"SELECT id,arm,force FROM samples ORDER BY id","basis":"Bench, samples table"`。basis 默认用文件名。

## 重复、排期与比例

```json
{
 "defaults":{"width_mm":100,"keep":{"qc":"ok"},"codes":[-99,"NA"],"key":"id"},
 "figures":{
  "delta":{"kind":"paired","input":"pairs.csv","group":"arm","subject":"unit","stage":"visit","levels":["pre","post"],"y":"load","title":"Change in load","axis":"Post minus pre (N)"},
  "trace":{"kind":"scheduled","input":"logs.csv","schedule":"plan.csv","group":"site","x":"hour","x_unit":"h","y":"signal","unit":"mV","title":"Signal by site","axis":"Time (h)   /   Signal (mV)"},
  "rate":{"kind":"fractions","input":"checks.csv","group":"line","column":"type","columns":["L","M","H"],"y":"pass","title":"Pass rate","axis":"Success (%)"}
 }
}
```

keep 按字符串精确同时匹配。codes 只用于 y，空值也排除。group 以首次出现顺序或显式 order 排列，组名、levels 和 columns 用字符串。无 key 列时删除该配置。配对键为组和单位，给定两个阶段，跨独立单位给双侧 95% t 区间。排期另给 UTF-8 逗号 CSV，组和数值时间同列名，按计划断线。矩阵只接受 0/1。可设 note、height_mm。默认三格式、508 dpi。详见 [限制](study.md)。

## 已经算好比较量

```json
{"figures":{"comparison":{"kind":"range","input":"estimates.csv","title":"Load change","axis":"Difference (N)","reference":1,"ref_name":"Target (N)","context":["Positive values favor the new method."]}}}
```

源表列 label,kind,estimate,low,high,method。kind 逐行用 point、interval 或 bounds，不适用的值留空。方法和 context 应说明范围来源。见 [示例](ranges.md)。

## 交付和局部修正

每个 ID 目录内有 figure.pdf、figure.png、figure.svg 与 caption.md。普通图给 marks.csv、sources.csv、summary.csv、cohort.json 和 plot.json 等，其余图给 values.csv。三类长表另有 sources.csv，配对还给 units.csv。batch.json 记录输入与产物摘要、失败和未完成项。状态 rendered 只指成图和已请求的基础检查。每次输出到新目录，`--reuse run1` 只用于自己可信的旧批次，核对程序、配置、输入和产物后复用。原清单留在原来的相对路径重跑。依赖 Python 3.10+、NumPy、SciPy、Matplotlib 3.6+、Pillow，PDF 检查用 PyMuPDF。

若实际契约匹配，可在清单最外层与 figures 并列写 `"case":"case.json","result":{"chart":"@delta.pdf","caption":"@delta.caption","evidence":"@delta.values.csv"}`。整串替换，可嵌在数组或对象。@ID.caption 为图注全文，@ID.counts 为计数对象，@ID.文件名 为相对路径。自动读取 case_id。按实际契约补全其余字段和科学结论。结构检查失败时仅保存草稿或错误，命令返回非零。省略 case 和 result 时只产图件和证据。
