# 科研数据、图稿与学术汇报工具

下表列出九类任务的当前入口。每个目录都可独立使用，`SKILL.md` 说明操作步骤，`SUBMISSION.md` 解释适用条件、验证样例和限制。公开示例来自合成材料和公开数据，不包含评测输入或正式答案。

| 任务与入口 | 可核查的输出 | 说明 |
|---|---|---|
| [科研数据清洗](aggregate-clean/SKILL.md) | 按原单位识别缺失码，分别还原存储倍率和物理单位，核对舍入前冲突与逐格去向 | [合成示例](aggregate-clean/example/series/plan.json) · [规则](aggregate-clean/rules.md) · [方法与验证](aggregate-clean/SUBMISSION.md) |
| [统计分析与结果解读](unitwise-stats/SKILL.md) | 从独立对象和原始读数重算差值、区间、分组相关与多重比较 | [计算示例](unitwise-stats/methods.md) · [适用范围与对照](unitwise-stats/SUBMISSION.md) |
| [科研数据可视化](evidence-plots/SKILL.md) | 从图中读数追溯原始记录，核对换表后的统计与印刷尺寸 | [绘图配置与示例](evidence-plots/guide.md) |
| [多步骤数据分析](analysis-replay/SKILL.md) | 逐条核对来源、样本与图点，判断争议读数会否改变组差方向 | [最小示例](analysis-replay/guide.md) · [按任务配置](analysis-replay/recipes.md) |
| [系列图一致性](series-style/SKILL.md) | 素材与插槽、箭头方向和复用计划 | [验证](series-style/SUBMISSION.md) |
| [科研图标签校对](figure-label-guard/SKILL.md) | 局部差异、保护区与逐字回读 | [验证](figure-label-guard/SUBMISSION.md) |
| [论文转学术 PPT](paper-to-talk/SKILL.md) | 逐页主张与原文、原生表格、讲稿和实际导出画面 | [制稿手册](paper-to-talk/session.md) · [改稿示例](paper-to-talk/craft.md) |
| [学术 PPT 生成与编辑 7.5](deck-revision/SKILL.md) | 论文与模板制稿、讲稿查表、原生图与误差线联动勘误、授权区外画面对比 | [试用示例](deck-revision/usage.md) · [逐格核对](deck-revision/values.md) · [开发与实测](deck-revision/SUBMISSION.md) |
| [学术 PPT 模板与格式适配 8.0](template-transfer/SKILL.md) | 母版与占位符迁移、可编辑图表、论文分图与逐页证据 | [五个练习](template-transfer/usage.md) · [版式与图表](template-transfer/design.md) · [导出复核](template-transfer/review.md) · [方法与实测](template-transfer/SUBMISSION.md) |

## 本地试用

使用 Python 3.10 或以上版本。在仓库根目录运行 `python -B check_examples.py`。此检查只需标准库，包含[统计历史版](inference-audit/SKILL.md)和当前统计版的字段检查。清洗示例核对来源、真零和缺测码，并逐一检出六种被改动的交付内容。科研数据可视化检查结果中的图件引用和统计值能否与登记值一致，多步骤分析检查样本键、差值方向与记录对应关系，其余目录检查嵌套清单和损坏文档。科学结论和图件可读性需要结合数据另行复核。

### 复核一份论文汇总表

同一列出现两个 −999 mV，一个来自 −0.999 V 换算，另一个在原表里代表缺测。如何保住第一项，又不把第二项算作实验结果？运行下面的[合成练习](aggregate-clean/example/input/task.md)，程序会先依据[数据字典](aggregate-clean/example/input/dictionary.csv)在原单位下识别缺失码，再换算和比对整组记录。

```sh
python -B aggregate-clean/scripts/clean.py run aggregate-clean/example/plan.json aggregate-clean/example/input clean-demo --verify
```

请使用新的输出目录。打开 `clean-demo/cleaned.csv`，前三条的读数依次为 −999、空白和 0。10 行转录合并成 9 行，`review.csv` 列出两条冲突和一条编号损坏的记录。`lineage.csv` 可追溯全部 40 个原始格。`quality.md` 说明哪些值仍需核实。处理新表时先读[入口说明](aggregate-clean/SKILL.md)，按工单调整[规则计划](aggregate-clean/example/plan.json)，不要用本例的缺测码套用其他来源。

#### 当两条记录都显示为 20.00

[第二个合成练习](aggregate-clean/example/series/input/task.md)把温度均值、标准差和长度放在同一张转录表里。运行后打开 `clean-series/quality.md`，在“显示相同但舍入前有分歧”一节找到长度 20.004 与 20。两条都应保留。再查 `clean-series/lineage.csv`，检查华氏温度的标准差为什么不减 32。

```sh
python -B aggregate-clean/scripts/clean.py run aggregate-clean/example/series/plan.json aggregate-clean/example/series/input clean-series --verify
```

### 从原始读数复算一个均值差

下载 [unitwise-stats](unitwise-stats/) 目录，在装有 NumPy、SciPy、Matplotlib 和 Pillow 的环境中，按[最小示例](unitwise-stats/methods.md)准备 `in/trial.csv` 和 `plan.json`。以仓库根目录为工作目录，在尚未使用的输出路径运行以下命令。

```sh
python -B unitwise-stats/study.py plan.json in out
python -B out/run.py in out2
python -B unitwise-stats/verify.py out2 in
```

示例中每组有三个试件，B 组比 A 组平均高 3 N，95% 置信区间约为 [−1.16, 7.16] N。先读 `out/report.md`，再从 `out/analysis.csv` 的 `source_records` 回查 `out/records.csv` 和 `out/snapshot.json`。第二条命令仅使用已交付的程序重算，适合收到新一批同结构数据时复核。

使用自己的数据时，按字典填写缺失码和独立对象编号。读数多的试件可能被过度加权，合并的相关方向也可能和每组相反。方法说明列出了如何核对权重、组内外贡献和失伴对象。抽样结构、变量含义及适用范围仍需研究者确认。

### 复算一份科研记录

[多步骤数据分析](analysis-replay/SKILL.md)用一个计划连接原表、只读 SQLite、统计、图表与中文报告。它能按编号追溯读数、去留原因和图点。两份材料有分歧时，先查签发依据，再判断哪些读数足以让两组均值差反向。来源选择的影响和抽样置信区间分别报告。

按[最小示例](analysis-replay/guide.md)安装依赖，创建 `INPUT/measure.csv`，把[入口里的 JSON](analysis-replay/SKILL.md)存为仓库根目录的 `plan.json`。在根目录使用新的输出路径。

```sh
python -B analysis-replay/run.py inspect INPUT
python -B analysis-replay/run.py run plan.json INPUT OUTPUT WORK
python -B analysis-replay/run.py check OUTPUT INPUT
python -B analysis-replay/run.py trace OUTPUT 07
python -B OUTPUT/solve.py INPUT FRESH NEW_WORK
```

示例共 7 条记录。编号 07 的载荷是约定缺失码，保留在记录表，6 条有效记录进入比较，A 减 B 为 3 N。将原表示例中 01 的载荷由 8 改为 11 后，用交付的 `solve.py` 在另一个新目录复算，差值变为 4 N。对照 `report.md`、`ledger.csv` 和 `figure.png` 检查变化。实际研究请重新核实键、单位、检验前提和缺失码。[方法范围](analysis-replay/methods.md)和[复核记录](analysis-replay/SUBMISSION.md)说明了结论的适用条件。

### 试做一份学术报告

[论文转学术 PPT 6.2.4](paper-to-talk/SKILL.md)适用于组会、学术会议、结课答辩和竞赛评议。将论文全文、指定模板、听众、页数和时长交给加载该目录的 Agent。先看[中文写法和页序](paper-to-talk/craft.md)，或用下面的虚构数据检查本机能否生成和导出可编辑幻灯片。

按[制稿手册](paper-to-talk/session.md)安装演示文稿依赖，准备中文字体、Poppler 和 PowerPoint 或 LibreOffice。在仓库根目录运行，使用尚不存在的输出目录。

```sh
python -B paper-to-talk/workshop.py example-talk --checks --engine auto
```

打开 `example-talk/talk/presentation.pptx` 和同名 PDF。第 3 页比较两种织物在不同入射角下的透过率。换一个角度，两种织物的遮光效果排名会互换。对照备注和 `example-talk/contrast.json` 查看正文与口头表述是否说反了。[方法与实测边界](paper-to-talk/SUBMISSION.md)列出了开发中发现的问题。

### 复现科研数据可视化示例

在安装好[绘图依赖](evidence-plots/guide.md)的环境里运行下面的命令。请指定一个尚不存在的输出目录。

```sh
python -B evidence-plots/demo.py example-plots
```

打开 `example-plots/initial/output/load/inspect.html` 点选观测，或查看同目录的 PDF、SVG、PNG 和图注。另两套模拟数据位于 `tie` 和 `changed`，用于检查并列与最高组发生变化时的处理。方法、实测结果和局限见[可视化说明](evidence-plots/SUBMISSION.md)。

### 用自己的材料

要运行具体任务，把入口中的 `/skills/weekly-skill` 换成所选目录，将 `/input`、`/app/work` 和 `/app/output` 对应到本地材料、独立工作目录和结果目录。原件保留只读。遵循每题入口中的示例建立计划并按文件路径复核实际输出。

- 数据分析使用 NumPy 和 SciPy，绘图还需 Matplotlib、Pillow 及相应的渲染工具。
- 图稿处理需 Pillow 及可用字体。系列图的箭头预览可用 CairoSVG、Inkscape 或 resvg。生图步骤需任务环境允许并提供相应服务，仓库不包含账号或密钥。
- 演示稿使用 python-pptx、Pillow、pypdf 或 PyMuPDF。导出用 PowerPoint 或 LibreOffice，像素对照需要 Poppler 的 pdftoppm。

文件与数据结构通过检查后，仍须依据原文核对语义、实验设计、图面和最终排版。不得把本地样例结果当成平台得分。
