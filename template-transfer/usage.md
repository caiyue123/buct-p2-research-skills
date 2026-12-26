# 接口与故障处理

## 离线使用

V8.0 的主入口是 `start.py`。先运行 `python -B "$S/start.py" doctor` 检查 Python、可用库与导出路线。清单只表示依赖可见，实际渲染仍以文件和日志为准。脚本从所在目录导入模块，只对指定的工作目录和交付目录写入。不要把工作目录放在源材料目录内。输入 PPTX 需为可信的本地文件。Python 3.10+，测试版本为 3.12。Python 包来自 PyPI。环境准备示例如下，离线评测使用已有依赖，无需在线操作。

```sh
python -m pip install python-pptx==1.0.2 'lxml>=4.9' Pillow 'openpyxl>=3.1' 'pypdf>=6,<7'
```

- Linux 导出依赖系统的 libreoffice-impress、poppler-utils 和所需中英文字体。请在评测前检查 `soffice` 或 `libreoffice`、`pdftotext`、`pdftohtml`、`pdftoppm` 是否在 PATH。fontconfig 可选。LibreOffice 使用隔离配置目录。
- Windows 可用已安装并激活的桌面 PowerPoint 及 PowerShell。运行前设置 `$env:TEMPLATE_RENDERER="powerpoint"`。office.py 用系统 COM 接口只读打开生成稿、采集字框边界、导出 PDF 并关闭该稿。实际渲染器以 render.json 为准。
- 没有 pypdf 时可用已有 PyMuPDF 读取 PDF。若缺少 Poppler 命令，可选装 PyMuPDF，测试过 1.28.2，用于正常朝向页面的位置读取、渲染、细节图和简单裁图。异形 CropBox、旋转页或特殊字体要另查。仍需真实的 Office 导出器。PDF 跨版本提取可能出现连字和编码差异，同一任务保持同一提取环境。扫描件先取得获准的文字识别材料，再与原图核对。
- Windows PowerShell 可先设 `$S=(Resolve-Path .\template-transfer).Path`，指定渲染器后照下文使用。在 Bash 下将 S 设为绝对路径。保留每个任务的独立目录，初始化命令会拒绝覆盖已有提纲。不得将受限论文、模板、原稿或中间审核页随代码公开。

## 可复现的虚构示例

令 S 为解压后含 SKILL.md 的目录。在可写目录执行以下命令，demo 须尚不存在。

```sh
python -B "$S/example.py" demo
python -B "$S/start.py" make demo/job --export --stage demo/output
python -B "$S/verify_result.py" demo/input/case.json demo/output --plan demo/job/v1.json
```

示例输入是两个计时器各测一次的英文练习、默认版式和 16 秒工单。示例输出为 demo/output 下的一页 presentation.pptx、presentation.pdf 和 result.json。表格含 8 秒与 13 秒两个读数。阶段稿标记 partial。检查原文、备注、数值和实际页面后填写 demo/job/v1-review.json，再执行以下命令。

```sh
python -B "$S/start.py" finish demo/job demo/output --review demo/job/v1-review.json
python -B "$S/verify_result.py" demo/input/case.json demo/output --plan demo/job/v1.json
```

真实任务直接 init，勿运行示例生成器。先读具体的 task.md、case.json、材料清单、工单及其 output_contract。每次使用独立工作区。文件路径由 brief 所在目录解析。若合同要求原始相对路径，检查 source_names_only 和导出的 file 字段。默认仅在材料文件名唯一时发布文件名。

第二个练习用模拟传感器数据迁移一张密集柱图。原稿的两台传感器各有 18 个读数。检查图内字号、轴单位、图例和 36 个读数与位置的对应关系。若渲染器对图表的支持不同，查看实际导出和 adjustments.json。所有练习均使用程序生成的虚构材料。

```sh
python -B "$S/example.py" chart-demo --chart
python -B "$S/start.py" make chart-demo/job --export --stage chart-demo/output
python -B "$S/verify_result.py" chart-demo/input/case.json chart-demo/output --plan chart-demo/job/v1.json
```

第三个练习包含两条相近的曲线。每个系列有 12 个仿真读数，逐项绑定到 study.txt 的行和位置。P09 两条线均为 131 ms，P12 分别为 139 和 141 ms。示例输出为原生折线图和内嵌工作簿。复核读数、图例、纵轴单位及证据定位。阶段稿仍为 partial。

```sh
python -B "$S/example.py" line-demo --lines
python -B "$S/start.py" make line-demo/job --export --stage line-demo/output
python -B "$S/verify_result.py" line-demo/input/case.json line-demo/output --plan line-demo/job/v1.json
```

## 从原始数据行制作可编辑表格

用于获准新建汇报、图内标签过小且作者给出相应数据表的情况。必须核对原图、原表、条件和单位。已有稿迁移时保留原图。扫描件、不规则多行表头、误差区间、公式、缺项及行列关系不清的原表须人工核对。证据不足时不要转录。

第四个练习从两张模拟表提取三个指标，重复的 Original 列有两处出处。制作过程不需要重填每个数值。

```sh
python -B "$S/example.py" table-demo --source-table
python -B "$S/start.py" make table-demo/job --export --stage table-demo/output
python -B "$S/verify_result.py" table-demo/input/case.json table-demo/output --plan table-demo/job/v1.json
```

在新建页的 visual 中填写下列结构。示例中的第一条引文为模板练习的单位说明。实际任务按 paper.json 和论文原页填写表题、完整列名、指标和单位。程序会从绑定的原始文件重新提取数据，拒绝使用预填输出行。

```json
{
  "kind":"source_table","heading":"Mode","unit_ref":1,
  "measures":[["Delay","Delay","ms"],["Energy","Energy","J"],["Success","Success","%"]],
  "blocks":[
    {"page":1,"caption":"Table 1.","stub":"Mode","columns":["Original","A"]},
    {"page":1,"caption":"Table 2.","stub":"Mode","columns":["Original","B"]}
  ],
  "focus":{"Delay":"min","Energy":"min"}
}
```

1. 每个 block 指定从 1 起的物理页码、页内唯一的表题行开头、左上角表头 stub 和按原顺序的全部数据列。表头须为完整一行，位于表题后六行内。列名会转为新表行名。只在条件、样本和指标一致时合并，重名的原列须逐值连同小数位完全一致。核对原始列边界，防止多词列名拆分错误。
2. measures 每项依次填原行名、汇报列名、单位。无单位用空串。每个原数据行须独占一行，可为普通有符号十进制数或逐值带百分号的百分数。不要自行换算或舍入。物理单位需指定 unit_ref，指向原页 sources 和 refs 依次合并后的第几条引文，从 1 起计。该定位不能证明单位正确，需对照表头或原图轴名。遇到带括号的原行单位会核对是否一致。
3. 可用 rename 将原列名改为汇报用名，如 `{"Original":"原始值"}`。order 列出全部原列名以改变行序。weights 按汇报表从左到右给出正权重，含首列。需要强调时才用 focus 指定汇报列名与 min 或 max。相同极值全部标出，整列相同不标。高亮只表示数值大小，不能据此宣称统计显著性。模板要求固定格式时省略 focus。
4. 查看 source-tables.json 的 cells、sites、marked_cells 和 sample_counts，再核对 review-queue.json。目标单元格从 1 开始计表头和行名，原表 column 从 1 开始计数据列。保留表题、数据行和能定位的脚注。程序只提示若干常见样本量写法。不同组别可以有不同样本量，必须查明口径。缺少单位、表头或样本依据时保存可复核的部分结果。
5. 若程序无法确认所选数据，保留报错，先检查 PDF 行和页码。经人工核对后可改用普通原生 table 和逐条 facts。若原始数值仍不确定，保留论文原图、说明限制。不要补齐未知值。

### 从同一组读数制作两张同刻度柱图

仅在工单允许重绘，且两个指标的单位、测量条件与比较对象可比时使用 `source_pair`。先按原文确认共用刻度有意义。两列必须为相同非空物理单位，完整无缺，非负且至少有一个正数，不能使用带百分号的读数。支持 2 至 8 个短组名、相同精度的整数或小数，最多四位整数和四位小数。区间、混合精度、有符号数、不同量纲或复杂脚注用可编辑表或原图。使用第五个模拟练习检验两个并列最小值是否都突出。

```sh
python -B "$S/example.py" pair-demo --source-pair
python -B "$S/start.py" make pair-demo/job --export --stage pair-demo/output
python -B "$S/verify_result.py" pair-demo/input/case.json pair-demo/output --plan pair-demo/job/v1.json
```

模拟数据中的 `visual` 配置如下。`captions` 的键对应汇报指标名，每个标题须含对应名称。两幅图都采用完整的类别顺序、零基线、相同上限与刻度间隔。支持与上节相同的 `rename`、`order` 和 `focus`，不填 `weights`。工单不准改绘或要求全占位符时直接指定原生对象与布局。

```json
{
  "kind":"source_pair","heading":"Mode","unit_ref":1,
  "measures":[["Read","Read","ms"],["Write","Write","ms"]],
  "captions":{"Read":"Read time","Write":"Write time"},
  "blocks":[{"page":1,"caption":"Table 1.","stub":"Mode","columns":["Ref","A","B","C"]}],
  "focus":{"Read":"min","Write":"min"}
}
```

核对 `source-tables.json` 的 `panel`、`category` 和 `sites`。每个点可回到材料所在页、提取文本的行号与原表数据列。`readability.json` 的 `composition.paired_columns` 记录实际 PDF 刻度高度与数据标签横向位置。`review` 存在时，要打开图核对缺字、折行或数字位置。模板上真实双内容槽可用时优先两槽并排，其他布局按授权使用自由框，保持标题槽。标签太长或有效空间太小时先简化获准的显示名并在备注解释，或改回表格。

## 逐页撰写

`init` 保存材料指纹、模板结构、版心避让区、可复查的 PDF 文字和工单。需要手动消歧时可用以下形式。

```sh
python -B "$S/start.py" init input/case.json job --template input/target.pptx --paper input/study.pdf --source input/start.pptx --count 8 --seconds 300
```

新建用 --build 代替 --source。若工单只提供原稿并允许以其为依据，可明确用 --paper 指向原稿 PPTX，按原页码核对可提取的文本、表格或备注，声明无法独立核查论文。禁止用原稿证明未提供的论文细节。初始化后只编辑 job/brief.json。来源路径用真实路径，PDF 页从 1 起。refs 可用物理页和连续原文，也可用同一页 suggestions.json 中从 1 起的候选号。图表题名与数字共同参与排序，候选覆盖不足时查 paper.json 和原页。来源含多个文件时在页内添加 sources。

迁移页示例保留原稿内容。claims 放在每页的 claim 字段，页序保持不变。

```json
{"seconds":16,"claim":"两台计时器各记录一次，尚不能估计波动。","refs":[[1,"Timer A recorded 8 s. Timer B recorded 13 s."],[1,"Each timer was read once."]]}
```

新建页至少填写 title、body 或 visual、notes、seconds、refs 或 sources。内容页以发现或读图说明开头。claim 缺省时使用标题，若标题是问题，应另写能被引文支持的陈述。示例以秒为单位创建可编辑柱图。

```json
{"title":"一次测试中的两条计时记录","claim":"两台计时器各记录一次。","seconds":16,"body":["单次读数无法反映通常波动。"],"visual":{"kind":"chart","chart":"column","categories":["A","B"],"series":[["Time",[8,13]]],"unit":"Time (s)","labels":true},"footer":"练习材料 study.txt","notes":"横轴是两台计时器，纵轴是秒。两次读数分别为八秒和十三秒。每台只记录一次，不能据此判断长期表现。","refs":[[1,"Timer A recorded 8 s. Timer B recorded 13 s."],[1,"Each timer was read once."]]}
```

- visual 还支持 line、bar 等 chart 类型，可设 number_format、colors 和 vary_colors。表格为 kind=table，rows 是二维数组，可选 weights 指明各列相对宽度。图为 kind=image，file 是原图。图表与数据表均用原生对象。多系列检查图例次序、零点、负号、误差线、短柱数值及单位。
- 从 PDF 取图使用 kind=paper_figure。提供 file、page、figure_id、condition、clip_pt 和 retain。clip_pt 从 PDF 左上角量取，依次为 x、y、宽、高，单位为磅。retain 列出必须完整保留的可提取轴名、图例、比例尺等。缺字时先扩大范围并核对图注，原图不可识别时另行取证。不可把整页论文当图表。使用 PyMuPDF 读取原图时，若较小的上下标与主体被连读，只在完整词、字号、基线偏移和逐字形边界都能核实的情况下接受独立的上下标名称。标签缺失时回到原图核对，避免用局部字符串冒充完整标识。
- 仅当裁取区域内完全没有可提取的文字且能看清标签时，使用 `visual_labels` 代替 `retain`，至少列出两个不同的可见标签。要逐项列出分图号、关键轴名、单位、图例及比例尺。另写 `caption_quote`，与本页 `refs` 或 `sources` 中同一文件同一物理页的连续图注原文完全一致。`figure_id`、`condition`、`clip_pt` 仍须提供。不能与 `retain` 并用。部分文字可提取时继续用 `retain`，其余标签写在逐页检查里。
- 例如，假设一份模拟报告的 A、B 分图均无文字层，且第 4 页确有对应图注，可在本页的 `refs` 加上 `[4,"Fig. 3. Sensor response."]`，并在 `paper_figure` 中加入 `"caption_quote":"Fig. 3. Sensor response.","visual_labels":["A Heating","B Cooling","Probe A","Probe B","Temperature (°C)","Time (s)"]`。按实际文件核对坐标和标签。无对应图注时另行取证，保留待审状态。
- 两块上下排列的完整分图可按[并排展示](design.md#将同一幅图中的上下两块并排展示)设置 `panel_split`。仅在工单允许、子图能独立阅读且经核对无裁断时使用。
- 可用结构化 sources 复查表格列。例如真实材料的原始行确为 `Arm A 8 13` 时，可写 `{"file":"../input/study.txt","page":1,"quote":"Arm A 8 13","row":"Arm A","label":"A","columns":[{"index":2,"metric":"Load","unit":"N"}]}`。去掉 row 前缀后从 1 起计数。表头或系列名称、单位、对照条件和统计口径需分别定位。自动校验只覆盖部分可解读的结构。原文、复算和解释分开写。

检查 evidence-check.json 时，声明过的行列定位可在 declared_positions 找到。source 是该页 sources 中从 1 起的序号，number 是引文内第几个数。小数或百分比图可对照原始 value、number_format 和 expected_display。引文用百分数、工作簿存小数时，保留两者并核实换算与单位。不要把百分数直接写进原来的小数数据列。格式核验通过后仍可能需要人工确认统计口径。

若原文行名与结果表的显示语言或方向不同，可在页内写 facts。例如引文确为 `Method A 3.2 4.1`，且原表第二个数是条件乙的秒数，演示表将方法放在列首、条件放在行首。可用以下结构。

```json
{"facts":[{"source":1,"label":"条件乙","metric":"Method A","row":"Method A","number":2,"value":"4.1","unit":"s"}]}
```

source 是 v1.json 中 sources 的序号，number 是整条 quote 中的数值序号，都从 1 起。与上面的 columns.index 不同，number 会考虑引文中的数字前缀。先核原表行名、表头、单位与方向，再填写 label 和 metric。不能为了消掉警报而凭演示稿中的数值倒填依据。

## 必要时指定版式和坐标

master、layout 从 0 起。slot 是占位符 idx。读取 template.json 布局及 scan.json 的 reserved。title_id 可指定普通文本标题。role 可设 cover 或 content。use_band 默认为 true，允许采用模板边缘唯一的大面积彩色横条作为强调色。只许使用主题色时设为 false。restyle_tables 仅用于确认无语义配色且获准重设的表。表格样式不许改动时设 preserve_table_style，并核对输出字号。

- 迁移时优先自动规划。若需要局部调整，把 job/v1.json 中该页的 master、layout、map 复制到 brief 对应页并修改目标对象。例为 `"map":{"2":{"slot":0},"3":{"box":[1,2,6,3],"pt":20}}`。每个非空对象 ID 恰好出现一次。手动控制的项可设 locked 为 true。变更后另起 --rev v2。竖排版式应显式指定并逐页核实方向。slots_only 为 true 时只允许真实槽位，无法满足需写明缺少的槽位。
- 新建多图页可显式给 master、layout、claim、items、seconds、notes 和 refs。例为 `"items":[{"kind":"text","slot":0,"text":"两种观测条件","pt":26},{"kind":"image","file":"../input/a.png","box":[0.6,1.8,4.2,3]},{"kind":"image","file":"../input/b.png","box":[5.1,1.8,4.2,3]}]`。单页显式 items 取代简写内容。图题、单位、页脚也要作为对象写入或由现有版式提供。坐标单位为英寸。图间间距与可用画幅按实际模板重算。严格槽位模式需显式指定槽位。
- 额外避让区域可在页内设置 `"keep_clear":[{"name":"logo","box":[8.6,0,1.4,0.7]}]`。原生连接图与坐标图按整组等比变换，内部标签仍需逐个检查。原稿中不可迁移的动画、媒体、复杂外链、SmartArt 或特殊公式需单独处理。保留原文和公式优先，不能静默转成截图。

普通版式、标签、图表数据表、绘图及关闭自动调整的选项见 [图文排版与小字处理](design.md)。

## 故障恢复与交付

| 现象 | 下一步 |
|---|---|
| 特殊必填字段无法映射 | 读 contract.py 和真实字段，用 init 的 --work-only 先做工作稿。此模式不代填未知项。按原合同逐项映射 result-draft.json、核验实际文件，另行校验后交付。 |
| 引文无法定位 | 查 paper.json 对应物理页，核对连字、表头、编号和原始语种。不要为通过检查而改论文数字。 |
| pending_pages 或文字越界 | 看部分方案和 source.json，纠正 title_id，换布局、列宽或 map。多图、长公式、复杂绘图必须看成品。修改 brief 后换版本再 make。 |
| 导出器不可用 | make 不加 --export 先生成可编辑件。使用可信外部导出程序，同一操作记录 render.json 中 renderer、pptx_sha256、pdf_sha256。将实际 PDF 放入该版工作目录，运行 start.py inspect job --rev v1。没有实际导出不可填已完成。 |
| 发现冲突 | 工单要求忠实迁移时保留原稿。写清原页、对象、依据、影响和建议。工单允许改稿时先核对授权边界，再重建和导出。 |
| 需要留阶段稿 | make --export 可加 --stage 指向空目录。也可 finish 加 --partial-reason。已留稿仅允许同一版、已核实完成的成果在原处升级。修订稿、带复核说明的 partial 或合同缺少校验摘要时使用新的空目录，核对文件后再按实际要求交付。 |

`job/v1/review.html` 是本地工作区内的逐页复核页。先通读整册主张和用时，再查原始表格的行列、导出图和逐页讲稿。它链接原文和细节图，不会写回复核表。移动文件夹时保持相对路径。review-queue.json 按页汇总证据位置、统计用语、实际字体和渲染疑点。check_source 标出缺少直接支持的统计或出版信息，出现时复核表预设 partial。只有找到依据并在 page_review 中说明，且合同全部满足时才填 completed。事实核验和视觉检查分开记录。verify_result.py 检查常见合同和可复验的一致性，无法证明全部自然语言要求均已满足。保留计划、输入和版本目录的相对路径供重验。
