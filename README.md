# 科研数据、图稿与学术汇报工具

下表列出九类任务的当前入口。每个目录都可独立使用，`SKILL.md` 说明操作步骤，`SUBMISSION.md` 解释适用条件、验证样例和限制。公开示例来自合成材料和公开数据，不包含评测输入或正式答案。

| 任务与入口 | 可核查的输出 | 说明 |
|---|---|---|
| [科研数据清洗](aggregate-clean/SKILL.md) | 按原单位识别缺失码，分别还原存储倍率和物理单位，核对舍入前冲突与逐格去向 | [合成示例](aggregate-clean/example/series/plan.json) · [规则](aggregate-clean/rules.md) · [方法与验证](aggregate-clean/SUBMISSION.md) |
| [统计分析与结果解读](evidence-stats/SKILL.md) | 查库、核对读数、计算效应与区间，交付可换表重算的中文报告和图 | [使用示例](evidence-stats/methods.md) · [方法与实测](evidence-stats/SUBMISSION.md) |
| [科研数据可视化](evidence-plots/SKILL.md) | 从图中读数追溯原始记录，核对换表后的统计与印刷尺寸 | [绘图配置与示例](evidence-plots/guide.md) |
| [多步骤数据分析](analysis-replay/SKILL.md) | 从原件核对样本、还原一个估计，比较分层和样本选择的影响 | [七行练习](analysis-replay/guide.md) · [按任务配置](analysis-replay/recipes.md) |
| [系列图一致性](series-style/SKILL.md) | 素材与插槽、箭头方向和复用计划 | [验证](series-style/SUBMISSION.md) |
| [科研图标签校对](figure-label-guard/SKILL.md) | 局部差异、保护区与逐字回读 | [验证](figure-label-guard/SUBMISSION.md) |
| [论文转学术 PPT 8.0](paper-to-talk/SKILL.md) | 一稿生成可编辑幻灯片、原图和逐页讲稿，核对表格与复算，按原始证据复跑 | [制稿手册](paper-to-talk/guide.md) · [四页示例](paper-to-talk/example.md) · [方法与实测](paper-to-talk/SUBMISSION.md) |
| [学术 PPT 生成与编辑 7.5](deck-revision/SKILL.md) | 论文与模板制稿、讲稿查表、原生图与误差线联动勘误、授权区外画面对比 | [试用示例](deck-revision/usage.md) · [逐格核对](deck-revision/values.md) · [开发与实测](deck-revision/SUBMISSION.md) |
| [学术 PPT 模板与格式适配 8.0](template-transfer/SKILL.md) | 母版与占位符迁移、可编辑图表、论文分图与逐页证据 | [五个练习](template-transfer/usage.md) · [版式与图表](template-transfer/design.md) · [导出复核](template-transfer/review.md) · [方法与实测](template-transfer/SUBMISSION.md) |

## 本地试用

使用 Python 3.10 或以上版本。在仓库根目录运行 `python -B check_examples.py`。此检查只需标准库，核对[当前统计工具](evidence-stats/SKILL.md)及历史版 [unitwise-stats](unitwise-stats/SKILL.md)、[inference-audit](inference-audit/SKILL.md) 的字段。清洗示例核对来源、真零和缺测码，并逐一检出六种被改动的交付内容。科研数据可视化检查结果中的图件引用和统计值能否与登记值一致，多步骤分析检查样本键、差值方向与记录对应关系，其余目录检查嵌套清单和损坏文档。科学结论和图件可读性需要结合数据另行复核。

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

下载 [evidence-stats](evidence-stats/) 目录，准备 Python、NumPy、SciPy、Matplotlib 和 Pillow。按[最小示例](evidence-stats/methods.md)将七条试件记录保存到仓库根目录下的 `demo/sample.csv`。在仓库根目录执行以下命令。

```sh
python -B evidence-stats/stats.py inspect demo
python -B evidence-stats/stats.py welch --root demo --out demo-out --input sample.csv --key id --group arm --order B A --y load --unit N --missing load=NA --map counts=groups.*.n delta=estimate interval=ci p=p
python -B evidence-stats/stats.py check demo-out demo --recompute
python -B demo-out/run.py demo demo-replay
```

B 组减 A 组的均值差为 2 N，95% 置信区间约为 [−0.267, 4.267] N。每组只有三枚有效试件，证据不足以确认方向。先看 `demo-out/report.md` 和图，再由 `analysis.csv` 的 rows 回查 `records.csv` 和 `snapshot.json`。把 06 的载荷改为 8，执行最后一条命令并换用新输出目录，均值差会变成 3 N。原报告保留，新报告和图随输入重算。

换成真实材料时，请先核实独立单位、技术重复、缺失定义和单位。多结局、分层相关、只读 SQL 与调整后斜率可参照[方法说明](evidence-stats/methods.md)。[上一版统计工具](unitwise-stats/SKILL.md)保留原入口和原计划格式。

### 复算一份科研记录

[多步骤数据分析](analysis-replay/SKILL.md)从科研表格和 SQLite 生成清洗表、统计结果、图、报告和复跑代码。可以沿着一个结果字段回到各行计算项，也能查到一条测量为何被排除。原表与转录库没有共同编号时，按指定单位和精度对照各组合的出现次数。

先按[使用说明](analysis-replay/guide.md)安装依赖，在仓库根目录运行下列练习。目录 tutorial、coating、copies、trial 和 annotated 须尚不存在。

~~~sh
python -B analysis-replay/example.py tutorial
python -B analysis-replay/run.py explain tutorial/output difference
python -B analysis-replay/run.py trace tutorial/output 07
python -B analysis-replay/run.py check tutorial/output tutorial/input
python -B analysis-replay/example.py coating --method
python -B analysis-replay/example.py copies --copies
python -B analysis-replay/join_example.py trial
python -B analysis-replay/join_example.py annotated --complete-tags
~~~

第一份虚构练习先识别反向初稿，再归档和修正。七条记录中，编号 07 的载荷为字典声明的缺测码 −99，其余六条纳入比较。将 tutorial/output/terms.csv 的 term 列求和，可得到 A 减 B 的差值 3 N。用另一份读数重新运行交付程序，差值更新为 4 N。可分别打开 tutorial/output 和 tutorial/second-output 下的报告、清洗表和图。coating 与 copies 分别展示相同的 p 值为何可能回答不同问题，以及逐列分布完全相同的两张表怎样产生相反的相关方向。打开对应目录的 comparison.json 即可核对。

已有候选稿时，按[接手说明](analysis-replay/guide.md#接手已有单表草稿)读原文，再用 `python -B analysis-replay/run.py start tutorial/input trial-work` 和 `python -B analysis-replay/review_plan.py --input tutorial/input --work trial-work --output trial-result` 试用文件核对。选择新的工作和输出目录。先查组序、缺测与交付要求，通过后才在后一条命令末尾加 `--use-reviewed`，由程序采用刚才核实的参数并复算。

[关联实验](analysis-replay/guide.md#同一份登记册的四个查询)在同一登记册上运行四个查询，再给缺少标签的试件补标签。对照 trial 与 annotated 中的 comparison.json。留心 04 是否被漏掉，01 和 03 有没有被调换。

实际研究需按[字段与取数配方](analysis-replay/recipes.md)重新核实单位、编号、方法和缺失规则。[方法边界](analysis-replay/methods.md)与[实测说明](analysis-replay/SUBMISSION.md)列出可独立检查的内容。

### 试做一份学术报告

[论文转学术 PPT 8.0](paper-to-talk/SKILL.md)适用于组会、学术会议、课堂和竞赛。先按[制稿手册](paper-to-talk/guide.md)准备 Python 依赖、字体和 Office 环境。可从[虚构的幼苗实验](paper-to-talk/example.md)开始，试做四页报告。再把自己的论文、模板、听众、页数与时长交给 Agent。用 `report.py open` 读取原件，将页级主张、原文行号、图表和讲稿写进 `talk.md`。用 `build` 出稿，核对实际投影、原图与备注后再用 `finish` 和 `check` 定版。

还有一个可选的自动演示。在仓库根目录运行下列命令，使用尚不存在的输出目录。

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
