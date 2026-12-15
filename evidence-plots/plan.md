# 接口与最小示例

示例输入 demo.csv，每个 id 是一个独立试样。

```csv
id,arm,load
A1,A,8
A2,A,10
A3,A,12
B1,B,6
B2,B,7
B3,B,8
```

保存如下计划为 plan.json，在同一目录运行 `python -B draw.py plan.json run1` 和 `python -B checks.py run1 --base .`。使用其他目录的脚本时写出路径。示例预期图中 A 组均值 10 N，样本 SD 区间 8–12 N，B 组为 7 N 和 6–8 N。两组各 3 件。

```json
{
 "input":"demo.csv","basis":"Bench file, load column",
 "key":["id"],"group":"arm","order":["A","B"],"y":"load","unit":"N",
 "design":"independent test pieces",
 "plot":{"kind":"interval","error":"sd","title":"Load by arm","group_label":"Arm",
         "ylabel":"Load","reason":"Compare means while showing specimen-to-specimen variation.",
         "width_mm":96,"formats":["png","pdf","svg"]}
}
```

## 输入与分母

- input、basis、y、unit、design 和 plot 必填。UTF-8 表可改 encoding 与 delimiter。SQLite 用一致的静态库，设 sql 与可选 params。明确 SELECT 字段、别名和稳定排序。只执行已确认的只读查询。例如 `"sql":"SELECT id,arm,load FROM samples WHERE lot=? ORDER BY id","params":[1]`。
- key 是原始观察键列名数组。group、pair、x 是原始列名。按清除首尾空白后的分组字符串指定 order，必须覆盖所有有效组。键重复默认停止。仅工单确认后使用 duplicates 为 collapse_exact（相同键且整行相同）或 retain（明确说明理由）。多终点分别建计划，避免无关字段导致排除。不要把不同观测的相同读数去重。
- SQL 显式 JOIN 要额外声明顶层 `"population":{"sql":"SELECT id FROM samples WHERE lot=?","params":[1],"key":["id"],"basis":"Each sample once, including unlabelled samples"}`。基准键须独立、非空且唯一。若只要交集，按规则用 EXISTS 等独立构建交集。视图、子查询、逗号连接和预筛选也可能漏行，必要时主动给参照。若非空清单不一致，检查主键粒度和关联条件，保留未解决的问题。
- 例 `"missing":{"load":["-999","NA"]},"bounds":{"load":[0,null]}`。数值轴按数值等价识别缺失码，文本分类和编号按字符串识别。界限仅在字典明确允许时排除，闭区间。空值与非有限数排除，1.5 IQR 异常只标记。若单位未知可填 unknown 并说明，无量纲可填 1。原始值、缺失与排除另存，禁止自动把缺失转零。

## 可重复执行

在工作区编写短脚本调用，plans 为自己按工单编制的计划目录。计划中的相对路径从各自 JSON 所在位置解析。只有独立任务使用同一循环，逐图记录失败和未决原因。替换输入后重新执行，勿沿用旧的图注或旧哈希。

```python
from pathlib import Path
import draw, checks

for path in sorted(Path("plans").glob("*.json")):
    target = Path("build") / path.stem
    draw.run(path, target)
    print(path.stem, checks.verify(target, path.parent))
```

## 图形配置

- plot 必需 title、reason 和 kind。kind 支持 distribution、interval、scatter、trend。auto 要明确 intent 为 distribution、mean、association 或 ordered series。区间默认 ci95，建议总是显式指定 plot.error，不能写到计划顶层。
- 关联与趋势要求计划顶层 x 和 x_unit。例如增加 `"x":"duration","x_unit":"min"`，并将 plot 替换为 `{"kind":"trend","title":"Readings over time","xlabel":"Duration","ylabel":"Load","reason":"Show the observed sequence.","note":"Missing visits interrupt each line."}`。非数值日期应先按明确基准转成有单位的经过时间并记录转换。
- 关联图的 plot 可写 `{"kind":"scatter","title":"Signal by level","reason":"Show absolute counts and the measured positions.","xlabel":"Concentration","ylabel":"Response","density_panel":true,"width_mm":89,"formats":["pdf","png","svg"]}`。副图适用于 2–30 个不同 x、至少两个不同 y 的单组线性轴。默认在 n≥150、有 2–16 个 x 且至少 6 个 y 时启用。宽度小于 145 mm 或 x 水平超过 16 个时上下排版。分箱左闭右开，最后一箱含右端点，空白为零。facets 可强制多组散点分面。single_panel 强制单面板。
- plot 可选 xlabel、ylabel、group_label、font、width_mm、height_mm、dpi、formats、seed、xlog、ylog、note。默认输出 PNG 和 PDF，PNG 320 dpi，SVG 文字依赖系统字体。对数轴只接受正值，零或负值需按工单处理。默认最多 8 组。注释与单位需按任务填写。
- 输出从 sources.csv 的查询行号和源键，经 analysis.csv 到 marks.csv 的 source_records。区间记录用逗号列出源行，分布图的四分位条对应同组全部有效行。plot.json 的 hashes 校验静态文件变化。checks.py 可重算分母、图元和频数，不能识别所有手工编辑、证明研究设计或取代目视检查。
- 环境示例为 Python 3.14、NumPy 2.4、SciPy 1.18、Matplotlib 3.10、Pillow 12、PyMuPDF 1.28。需要时在允许的环境安装 `python -m pip install numpy scipy "matplotlib>=3.6" pillow pymupdf`。全部脚本为本地文本，运行无需联网。
