# 接口和例子

Python 3.10+。安装 `python -m pip install numpy matplotlib Pillow scipy PyMuPDF openpyxl`。本地试用 Python 3.14、NumPy 2.4.4、Matplotlib 3.10.9、Pillow 12.2、SciPy 1.18.1、PyMuPDF 1.28.2、openpyxl 3.1.5。另在 Ubuntu 的 Python 3.12、NumPy 2.2.6、Matplotlib 3.9.4、Pillow 11.3.0、SciPy 1.15.3、PyMuPDF 1.25.5 和 openpyxl 3.1.5 下试用英文图。建议 Matplotlib ≥3.8、PyMuPDF ≥1.24。数字坐标反查使用 PyMuPDF 的向量与文本接口。只在 t 区间与秩相关需要 SciPy，读 xlsx 才需 openpyxl，缺 PyMuPDF 时 PDF 复核会明确标为未执行。引擎使用离线本地文件，无网络服务。Python 调用加 -B，中文终端需要时加 -X utf8。

## 最小运行

把 `S` 替换为含 SKILL.md 的目录，`INPUT` 替换为放数据的目录。命令中的文件名有空格时加引号。Windows 可用 `py -3 -B` 或虚拟环境的 python.exe。不要在用户任务中运行模拟脚本代替真实分析。

仅在本机体验时可用 `python -B S/demo.py NEW_EXAMPLE_FOLDER`。它自动生成下面六行模拟值、初图、两份换数图和检查清单，另在临时副本中检验陈旧字段。新目录必须不存在。真实制图只运行 make.py。

示例输入 INPUT/data.csv 每行是一件模拟试样。arm 是批次，prior 和 load 是同一试样调整前后的载荷（N），gap 是间隙（mm），flag 记录质检是否合格，NA 表示未知。只有均值区间示例假设同一批次内各试样独立，且可对该组均值使用 t 区间。实际研究须按材料核实这些条件。

```csv
id,arm,load,prior,gap,flag
01,A,2,1,0.8,yes
02,A,2,3,0.9,no
03,A,5,4,1.1,yes
04,B,3,3,0.7,no
05,B,5,6,1.3,NA
06,B,6,4,1.6,yes
```

在同一 INPUT 目录建立 `case.json`，写入 `{"case_id":"demo","input":"data.csv","source":"Simulated bench tests"}`。从 SKILL.md 的五例中任选一例保存为 job.json，用不同空目录分别试用。没有输入清单时，在每个例子内显式加 `"input":"data.csv","source":"Simulated bench tests"`。运行 `python -B S/make.py job.json INPUT OUT`。第一例数表 OUT/load/values.csv 的列为 group,n,median，两行依次是 A,3,2.0 与 B,3,5.0。每个点的横坐标为原值，A 组在 2 N 处有两个点。比例例的有效分母为 3 与 2，对应 2/3 与 1/2。配对例的六个差值为 1、−1、1、0、−1、2。移动输入和交付目录后，运行 `python -B OUT/rerun.py INPUT OUT2`。

还可运行 `python -B S/demo.py NEW_FOLDER --boundaries`。这是需要 PyMuPDF 的独立模拟示例，读取实际生成的 PDF 和图注，检查 2,501 条中有 2,500 条通过是否仍显示 99.96%，接近完全线性的散点是否仍能读出 r 为 0.99995，两个区间下限 1.003 和 0.998 是否仍分处参照值 1 两侧。示例配置在 job.json，汇总在 example-checks.json。两个示例均使用新目录。

还可运行 `python -B S/practice.py NEW_FOLDER`。模拟台架的两次导出顺序不同，程序先逐键比较 SQLite 和 TSV，再用主表出三幅图。程序只带第一次的交付目录和第二份输入复画。按原表的试样编号复查每个格子的记录集、全部并列最大格与列分母。`checks.json` 记录独立核对结果。练习用 9 N 作为含等号的达标线，第一轮比较件数和比例得到不同的最高组，第二轮两者相同。示例有效样本量由 244 变为 223，相关方向翻转。请打开 `first/output/report.md` 和 `second/output/report.md`，核对最高组、缺测数、坐标数和资料来源是否随之更新。

## 从脚本调用

[入口](SKILL.md)里的短程序供要求 Python 调用的工作流使用。在本地把安装路径替换为包含 make.py 的绝对目录，保存后用独立进程执行，例如 `python -B plot.py INPUT OUT`。入口会导入同目录模块并设置单线程环境。命令行可直接用 `python -B S/make.py job.json INPUT OUT`。

`render_job(job, input_dir, output_dir)` 接受可无损转为 JSON 的普通字典，或完整 JSON 文本。传递单位、组别、数值精度等规则与命令行一致。需要检查原始十进制常量时传 JSON 原文，Python 已经舍入的数值无法还原。临时文件会自动清理。返回 0 表示程序完成，2 表示保留了部分交付，应检查失败和复核记录。无效输入、重复键或非空输出目录等前置错误会抛出异常。新目录重画用 OUT 下生成的 rerun.py，不依赖调用者的 plot.py 或原技能。

## 点重叠的对照

可选练习 `python -B S/visibility.py NEW_DIRECTORY` 需要 PyMuPDF。脚本建立一张 115 行模拟载荷表，固定 A、B、C 三组，分别有 21 个分散读数、49 个含重复值的读数和 45 个很接近但不同的读数。先运行 `make.py` 同一绘图流程，在 89 和 183 mm 两种实际栏宽下从 PDF 提取圆点，逐个核对数量、直径、原始记录和测量位置。每种宽度单独固定读数轴与点径，只改变垂直于测量轴的排布。

1. 直接叠点使用单一直线。均匀抖动使用 8 个直径和实际堆叠高度中的较大值作为可用中心范围。堆叠方案使用已导出的原图坐标。脚本并列绘制三种方案，再次读取 PDF，检查组行之间的留白、文字与点的距离和图中计数。
2. 当两点中心距小于半径之和减 0.02 pt，判为相交。这个余量避免读图浮点误差把外切当成相交。每个受影响的点只计一次。一个点与多点相交时，另外列出所有相交对数。结果在 `visibility.json`。
3. `jitter.json` 给固定种子 460 到 659 的全部几何计算。每种宽度的 `comparison.pdf`、`comparison.png` 展示最接近中位数的首个种子。只对插图所示的方案读取真实 PDF。其余随机排布是坐标计算。可改变模拟值重试。不能据此推断读者理解速度、所有数据的可分离性或其他绘图库的最佳表现。

## 多图和来源

`python -B S/make.py scan INPUT` 显示环境版本、材料、数据表、SQLite 声明的主键与行数、可能的缺测码及有限预览。每张表的 `read_as` 可复制到单图配置，含相对文件名、实际表名或工作表名、SQLite 声明的主键及匹配的来源字段。先核对原表和字典，确认用的是所需记录层级。`unique_in_preview` 不会自动设成主键。`inspect` 读一个具体文件。缺键时预检会列出可能唯一的列供核对。预览不决定样本量、记录键或数据语义。下列用 `practice.py` 的模拟表，读取一张主表、多种显示，额外导出仅用于核对。

```json
{
  "defaults":{"input":"test.db","table":"samples","key":"sample","y":"load","ylabel":"Load","unit":"N","case_note":"source","design":"One simulated test per sample.","limit":"Simulation only.","width_mm":183},
  "mirrors":[{"first":{"input":"test.db","table":"samples"},"second":{"input":"copy.tsv"},"key":"sample","fields":{"lot":"text","load":"number","distance":"number"},"blank_as_null":true}],
  "figures":{
    "cloud":{"kind":"relation","x":"distance","xlabel":"Distance","x_unit":"mm","density":true},
    "lots":{"kind":"dist","group":"lot","group_label":"Lot","box":true}
  }
}
```

这段示例展示两幅图所需的绘图字段。直接试此片段时另建 INPUT，只复制 `test.db`、`copy.tsv`，并提供 `{"case_id":"local","source":"Simulated example"}` 作为 case.json。原模拟工单另要求分子与比例两项排名，完整三图与结果映射见运行后的 `job.json`。

1. 单图可写成一层对象或放在 `figures` 内。`defaults` 对多图生效，同名字段由各图覆盖，嵌套值整体替换。显式填写数据路径、键、单位和来源最稳妥。数据文件路径相对 INPUT。`group_label` 是分类列标题，`labels` 映射显示名。

对单层对象优先显式写 `kind`。另一种简写是在 `id` 直接填方法名，同时必须给互相印证的字段。例如 `id` 为 `relation`，有 x、y 且输出列含 r。`dist` 需要 median 且不含 mean，`mean` 需要 mean 和明确的 error，`pair` 需要 mean 和配对字段，`contrast` 需要 delta 和参照定义，`rate` 需要 hits 或 pct 和事件定义。省去 kind 时不从任意图名、文件名、领域或数据形状推断方法。简写展开写入 resolved_options，执行同一套校验并保留原配置。
2. `case.json` 的单一字符串 input、与文件相符的 table 或 sheet 可以补充缺省读数路径。省略 key 时只尝试 SQLite 声明的主键，再逐行检查空值和唯一性。未提供来源或来源字面值与同一输入的 case.source 一致时，程序用 `case_note` 绑定这个文本字段。误将同一来源原文填入 `case_note` 时，只有该值不指向现有字段、没有另外填写 source、输入和来源都完全相符，才会改绑来源并记录原配置。匹配的来源按 `match_input:true` 核对输入文件以及清单指定的表名和工作表。换表时若这些标识不同，先核对并重做配置，避免把同一文件中另一张表的出处移给旧图。图内 status 不生效。图内若重复写 case_id，需与清单的编号和类型一致，换表后仍使用新清单。此类处理记在 plan 和 evidence.json 的 `resolved_options`，保留最初的 `requested-job.json` 和重画实际使用的 `job.json`。文字来源可跟随工单更新。省略 limit 且方法已知时，程序只提供该方法的一条解释边界，并记入 resolved_options。例如相关本身不能证明因果。作者给出的限制优先，采样设计、潜在混杂和外推条件需要另行确认。字段、单位、研究问题发生变化时须重新配置。
3. 若 NA 为真实组码，数值列 load 另以 −99 表示缺失，用 `"missing":[""],"missing_by":{"load":[-99]}`。列内 JSON 数字按数值匹配，−99.0 也算缺失。列内字符串按去首尾空格后的文本匹配，"01" 与 "1" 区分。全表 missing 与列专属码取并集。原始读数保存在 source.csv，排除原因见 records.csv。
4. 在两个导出之间只核对 `fields` 指定的列，`text` 区分原文，`number` 采用有限十进制数值比较，键始终按原字符比较。空串与 NULL 仅在明确设 `blank_as_null:true` 时视为相同。两边列名要一致。先单测时把 mirrors 中的一对对象存为 pair.json，运行 `python -B S/make.py compare pair.json INPUT`。返回非零时查看两侧材料和差异。这里不做单位换算、任意补齐或多表合并。
5. 随图配置 mirrors 才能同时复核和重画。核对资料在 `reconciliation.md`、`reconciliation.json`，包括键覆盖、字段差异、示例和文件摘要。默认不一致时只保留指定主表的阶段图并标 partial。若工单专门要求比较两个本来不同的版本，才可在该对内给 `"require_match":false`，差异仍会进入 review。可用 `@_.source_checks`、`@_.reconciliation`、`@_.comparison_data` 引用。

## 核对成图

普通散点图用 `plan` 的 `complete_pair_ranges` 核实两轴最小值、最大值及在端点的条数。纳入条件是同时有这两列及所需分组，计算用原始量尺。图注中范围通常保留四位有效数字，近似值有标记。取值范围随数据更新，分箱边界、前几行预览和坐标轴的留白都不能代替它。程序会将部分手填的单句数值结果（如实测范围、`n = 数字` 或 `r = 数字`）从复用说明里移出。请对照 `requested-job.json` 和 `resolved_options` 检查有无误判，重写必要的背景和设计条件。

宽表配对中 `after` 等同于 `y`，必须和 `before` 不同。若两个写法都给出，须指向同一列。轴单位可用 `"units":{"x":"s","y":"mm"}`，表示 `x_unit` 为 s，`unit` 为 mm。此处键名指轴，数值不换算。遇到列名与轴名交叉或字典冲突时请直接用 `x_unit` 和 `unit` 核对。其他形式的 `units` 字典不在该简写范围内。

`design`、`reason`、`title` 和 `limit` 只写换表后仍成立的背景、方法和解释界限。请勿手填样本数、缺失计数、极值、相关方向或统计结论。预检会将“无缺失值”“no null values”等独立短句从可复用配置中移出，改动见 `resolved_options`，原工单见 `requested-job.json`。每次另核对 `records.csv` 的状态和本次纳入数。这里只识别几种明确说法，不能自动验证任意句意。指定缺测码、排除规则和研究设计仍以原材料为准。

非恒定向量与自身的相关系数为 1。恒定列的相关系数仍未定义。双侧 95% t 区间使用 0.975 分位数，再从另一尾核对概率 0.025。若数值求逆的尾概率误差超过 5×10⁻¹⁶，则用 Brent 法细化临界值。独立复核另外用二分法检查区间端点。这个步骤不改变抽样、分布或独立性假设。

绘图前可运行 `python -B S/make.py plan job.json INPUT`。先查列名、真实组码、分母、缺测及结果字段。该命令没有输出图件。实际渲染后用 axes.csv 查轴文字和刻度，gray.png、protan.png、deutan.png 查静态印刷模拟。PDF 是物理排版校样。新增的原始值与阈值、Welch 差值、留出范围和同轴曲线见[比较方法](comparisons.md)。

跨机器检查旧稿时，在原始输入目录不变的前提下用 `make.py check 输出目录 原表目录`。文件摘要仍须完全相同。两套数值库对重算的相关系数、均值和配对差的区间端点或区间计算项可能给出略有差别的浮点末位。只对 stats.json 和 calculations.json 中这些限定字段同时要求绝对差不超过 1e-10、相对差不超过 1e-12。若有此类差异，核验返回的 recomputed 下逐图列出 roundoff，含文件、行号、字段、原值、新值及绝对差。values.csv 逐格匹配核验后的存档统计量。原表、整数、记录成员、已有模型给定的区间端点、图注和检查页仍须一致。字体或阅读器差异另按实际图面核实。

重复打印同一篇稿中的英文图时，可显式设 `"font":"DejaVu Sans"`，有缺口的短时间序列可另设 `"facets":true`。分布图按行测量粗体和斜体。同一行已登记的单行读数，回读 PDF 字框的垂直中心差小于 0.75 pt 时，若横向净间距小于两者较小字号的 0.30 倍，会在 review 中提醒。最小值见 audit.md 和 check.json 的 minimum_readout_gap_pt。阈值是排版检查的经验值，覆盖范围限于已登记读数。请在实际尺寸下另查坐标刻度、留白、图注与印刷效果。相关矩阵的两个对称单元格使用同一对完整记录和同一份系数，标注变量先后依照 features 顺序。

本地打开 OUT/load/inspect.html 即可点选 SVG 上的观测或汇总量。示例中任选 2 N 的点，可定位到 01 或 02。选择 A 的中位数可同时查到 01、02、03。再点关联的计算项，数值 2 位于按读数和行号排序后的第 2 位。用“取值位置”查原键 02，用“含同值”看同为 2 N 的 01 和 02。“参与计算”恢复三行。定位用的代表行不表示它比同值的其他观测权重更高。列表和前后按钮也可定位到重合的标记。搜索查全部原行，输入 #1 可查首条记录，清空时恢复当前选择。点表格行号可回到相应观测或首个涉及该行的汇总标记。小范围选中时，其他视图中同一记录的定位框用虚线表示。多面板联动参考 [Becker 与 Cleveland](https://doi.org/10.1080/00401706.1987.10488204)。表内序号从第一个数据行起算，Excel 的实际行号还需计入表头。图中的定位框、放大、灰度和色觉模拟仅供检查，不改变导出图。红色觉缺失和绿色觉缺失模拟采用 [Machado 等](https://doi.org/10.1109/TVCG.2009.113) 的严重度 100 矩阵和线性 RGB 变换，浏览器与显示器会影响观感。面向真实读者再核对符号、位置、线型和数字能否区分类别。

inspect.html 内嵌数据与绘图，离线使用，不向外部发送资料。网页、快照和副本可能含无关列。使用敏感表时先在本机按授权只选需要的列，单独保留处理代码。对外发图请按披露范围选文件，勿默认打包整个目录。单纯显示的图例、刻度和缺测指示不一定能点击，用 records.csv、values.csv 和图注核对。

calculations.json 每项都有名称 name、读法 rule、实际计算或判读记录 source_rows、关键记录 focus 和中间量 terms。分位数列出次序、插值及同值行，均值区间列计算量，配对列出两阶段原行和差值，比例区分分母、事件和排除项。散点或矩阵列出本次相关的配对样本，逐条留出另标省去的记录。分布等图可点组名和摘要数字。点并列众数所在的一行会列出该行各众数对应的全部观测，继续点计算可查看各自的次数。逐对列出的两阶段读数只定位该阶段，差值则给两阶段。时间表的缺值能看到原行，缺行没有来源记录。列表可作键盘替代入口。check 另从输入读取字段，核对计算、图元与离线页。相同的读取器和分析定义可能同时出错，关键组请另写独立查询复算。

若未指定 digits，普通散点、矩阵、比例和提供参照值的区间等会在默认精度不足时增加小数位，尽量避免把未达 100% 印作已达，把接近 ±1 印成完全相关，或让区间端点看似刚好接触参考线。相关系数距离绝对值 1 不超过 1e−12 时允许浮点误差。固定 digits 或 7 位以内仍难以辨认时看 review 和原始数表。显示精度不代表测量精度，读数过长可用更恰当量纲、拆图或更宽的版面。

## 字段

`lang` 用 en 或 zh，也可用 English、Chinese、英文、中文或简体中文。`corr` 的 Pearson 和 Spearman 可不分大小写。`error:false` 表示不画误差线，不能代替指定的区间方法。箱体、众数、件数对照、峰值和参照值列在其他图中显式关闭时也会记录。开启不适用的选项会报错。程序在 resolved_options 记录上述等价写法，不翻译用户提供的标签、列名和原表数值。先查列与量纲。未说明单位时英文写 `"unit":"unit not reported"`，中文写 `"unit":"单位未注明"`。不要从数值范围或相似研究猜单位。若同一路径的 `case.json` 给出形如 `"units":{"load":"N"}` 的映射，程序会逐轴核对。单一测量遇到字典中独立成句的无单位说明，也会要求回查。只有能指明另一份原始文档位置和具体证据，才可在 `unit_source` 说明该变量的单位依据。程序不会验证自由文本的真实性或自动换算。分组名与输出列名不作为单位来源。

首选 `xlabel:"Force"` 和 `x_unit:"N"` 分写。若作者在 `xlabel` 或 `ylabel` 末尾用成对括号明确提供了一个常见单位，如 `Force (N)`，而未提供该轴的单位字段，程序可拆成名称和单位，记录拆分并在重跑时核对字典映射。完整词表见 `brief.py` 的 `_simple_units`，区分大小写。不拆列名或标题，不处理复合单位。遇到已填的冲突单位、计数语境里的 N 或字典提示单位未知时须人工核对。拆分不证明原作者的标注正确。

- 输入文件相对 INPUT。SQLite 使用只读连接，读取 table 指定的一张表。xlsx 选 sheet，首行为字段，只读已缓存公式值。公式、日期、跨表连接先核原件。CSV/TSV 默认 UTF-8，可填 encoding、sep。inspect 给字段、前三行预览和前 5000 行、24 列的初步计数，truncated 表示有未覆盖部分。单独列出空值及可能的缺测码，在其余单元格上查看不同值数、重复次数和数值范围。是否属于缺测和数值列仍以字典为准。工作簿和数据库多表时必须明确表。
- key 可以是列名或复合键数组。只有确实一行一个记录且没有主键时才选 row_key:true，重排后行号会变。行键只核验记录身份，不能说明观测彼此独立。design、reason、title 和 limit 中部分明确的独立性字样在未经确认时会触发复核提示。可重画配置与独立图注会在原文前注明抽样假设尚待核实。先按原始研究设计确认或改写，再交稿。相关图省略分组输出且分组列只有一个有效水平时，核查图注中提及多组或处理的依据。independent:true 表示作者已核实前提，禁止仅凭编号不同就填写。一致的数值和不同的键都保留。missing 默认 ["","NA","N/A"]，会对照去空格后的精确文本，null 总作缺测。若 NA 是合法分类，显式改 missing。重复键、非法数字、非有限数不猜测修复。
- 每个图形可设 title（图注起句）、source、design、limit、reason、xlabel、x_unit、ylabel、unit、group_label、group_unit（仅图注）、order、labels、digits（数字标签通常两位小数，百分率一位，常规二面板相关图和留出图默认三位。默认可自动增加显示精度以减少舍入造成的假并列。dist 还检查中位数与同组所列众数的大小关系，以及中位数舍入前后的位置差。默认把位置差限制在共同观测量程的 1/400 内，对数图按对数位置，所有观测相同时检查原值。在 7 位以内没有合适显示或固定精度会影响阅读，保留图和复核提示。这里的容差仅用于排版。报告位数还要结合测量分辨率和研究目的，完整数字见数表。显式设为 0 至 7 时固定，非零极值可用科学计数法。数表保留浮点精度）。order 与 labels 以实际字符串为键，数字列可能保存为 "1.0"。labels 仅改显示。order 须包含全部组，可补入字典给出的空组。按文字或数值排序，forest 默认保持原行序。输出需固定原顺序时务必给 order。
- 按工单填写 width_mm，范围 65 至 230 mm。未指定时取 89 或 183。单图会读取 case.json 中数值型 width_mm、figure_width_mm，或以 mm、毫米明确标识的 width（如 "90 mm"、数值加 width_unit 或含 value 和 unit 的对象）。绘图配置不另定宽度时，换数据按当次清单重画。明确的毫米值冲突则暂停该图。只有无单位的 width 或像素数、且参数中未给 width_mm 时，预检与成图都会提示核实。多图各自填写宽度或共用 defaults。max_height_mm 默认 170。可设 dpi（默认 600）及 tiff:true。额外给可编辑文字 PDF、SVG，检查印刷尺寸用 PDF，SVG 跨机需相同字体。优先 Arial、Liberation Sans、DejaVu Sans。可用 font 给已安装字体名。中文需要覆盖全部字形的字体，例如 Microsoft YaHei、Noto Sans CJK SC。默认内置表头和图注为英文。设 lang 为 zh 时使用中文图注与常用中文图内标目。自填的变量、单位、组名、标题、资料来源和限制仍按原文显示，需要时提供正式译名。其他情况见 [定制](custom.md)。
- 原始数据完整时不擅自去极值、去重、改单位、补点或做检验。统计图仅画 t 区间、样本 SD、SE 或给定区间，不生成星号。组均值区间不能直接回答两组差异显著性。相关性、观察性组间差异不支持因果结论。位置图按样本范围，比例从零起。图注中的 n 表示对应分析有效单位。
- values.csv 默认列见下文。labels.csv 是独立的图面单行读数登记表（不含轴内文字），marks.csv 是图元与原始行映射。symbol、size_pt、color、opacity 逐点记录符号、标称尺寸（线段为线宽）、颜色和不透明度。check.json 中 layout.keys 为分组散点或时间图使用的图例映射。values.csv 可显式选择或改名。stats.json 保留全列，缺数为 null。source.csv 为所读表的文本快照，records.csv 保存规范值、记录顺序、原键和排除原因。注重敏感列及发布权限，必要时先做获准的本地去标识投影并保留生成代码。

## 图形选项

### 三种容易误读的图面

总体相关请省略 `group`。表头明确不含组别、原表分组列从头到尾为同一非空值、没有显式分组比较选项时，程序仅报告该样本一次，记录在 `check.json` 的 `rules.constant_group`。重画时重查全部原行。若出现不同组或缺组，先确认是只算总体还是比较分组，选后者应将 `group` 列加入数表。

- **散点重叠**。无分组、双线性轴、至少 250 条有效记录时，若 x 水平最多 16 个，或按成品尺寸估计至少 17% 的点落入已占用的小格，则在常规宽高允许时附加计数视图。这个经验阈值只用于排版。`density:true` 明确要求两个视图，`density:false` 关闭。原图保留每个坐标和数值间距。计数图仅在有限且可读的 x 水平下等距列出实际值，其他情况使用数值分箱。分箱含左端，末箱也含右端。色阶将最大计数归一到 1，取平方根后量化为八档，空格为零，非空格印精确计数。`occupancy.csv` 含空格、界限和源行，图注及 readback.count_labels 分别说明规则与 PDF 回读。不要用格心估计相关，也不要从等距列间距推断实际变化率。特定宽高排不下时，显式要求计数图会报错，自动布局可回退并写明原因。
- **从一格找到分母**。在 `inspect.html` 点原位散点、非空格数字或顶部列合计，可分别查相关计算、格内记录与所属列。横轴等距时一列是同一 x 水平，横轴分箱时是一段区间。纵向分箱后，比色只提供数量提示，读精确值请用格内数字与列合计。`check.json` 的 `layout.occupancy.peak_cells` 保留全部并列最高格、闭开边界、条数 `n` 和各自的列合计 `column_n`。图注报唯一最高格的位置或并列个数。调整宽度可能重分箱，不宜把最高格表述成总体密度的峰值。
- **单一总体还是各组比较**。只需要一个总体关联时在配置中省略 `group`。若显式指定的输出列不含组别，同时原表每行该组列都有值且为同一组，又没有分面等要求，程序只报告一次，并写明这项处理。换表时重新检查。若出现多个组或缺组，需明确指定总体口径或给分组数表增加 `group` 列。
- **箱体与原值**。默认 dist 使用堆点、中位数和四分位线。`"box":true` 或 `"kind":"box"` 明确要求箱线。n ≥ 2 时以线性插值的 Q1、Q3 为箱体边界，须端取距箱体不超过 1.5 倍四分位距的最远观测，等号属于界内。中位数用菱形。须外值仍在原值层，不重复画点。n = 1 只标原值与中位数。相同的边可以重合。额外统计列为 `whisker_low`、`whisker_high` 和 `outside`。少量观测的四分位数不代表总体形状。
- **相关矩阵**。读单元格数字及每对有效 n，单位无关的 r 与有单位的协方差需区分。`cells.csv` 保存从 1 起算的行列、变量对、全精度系数、印刷值、填充色、文字色、对比度、边界与源行。只含色块的图没有点线坐标，marks.csv 仅有表头。未知、零和方向相反的相关必须能区分。

### 配置字段

原始点与事件数、占比对照用 rate 加 raw 与 cutoff。分布和组间差值用 contrast。相关与单条影响用 relation 加 leave_one_out。前面三种版式可用 panel_titles 自定图内小标题。两套测量和原表给定的区间带用 profile。详见[参数与完整定义](comparisons.md)。

下列对象是一个图的字段片段。还需给 input、key 或 row_key、单位、标签和依据。

- dist 默认按 group 比较 y。可省 group 作为全体。列为 group,n,median,q1,q3,frequency,modes,minimum,maximum,missing。四分位用线性分位数，n < 5 仍给表，图面只标原值和中位数。无重复时 modes 为空。modes:true 在图内提示最高频同值及次数，并列值各自标出次数。require_separation:true 过密时直接报告。log:true 仅用于有依据且全正的测量轴，位置按 log10，刻度与统计保留原尺度。双栏高图在空间允许时于线性轴上下重复刻度，组数多时为上侧刻度预留高度。highlight 为要强调的原始组键数组。组数超过六个时，指定一至三个有值的组可优先让图注报告这些读数。italic_labels:true 可将物种名等组标签排成斜体。reference 给同单位参考值。
- mean 设置 group、y。默认 error 为 ci95，双侧 Student t，df = n−1。独立性及均值估计前提须有依据，SE 和 t 需 independent:true。sd 是样本标准差，se 是 SD/√n，none 只画均值。n < 2 无区间。单条观测保留均值，在该行标明缺少的 CI、SD 或 SE。默认 raw:true，将每个原值排在同组均值与区间上方，点为观测、菱形为均值。只需汇总时显式设 raw:false。组数太多或读数密集时先检查图高、点径和重叠提示，必要时调整尺寸、拆组或另选图型。双栏并排读数，单栏在组名一行给数值。装不下可用 require_separation:true 阻止叠点。列为 group,n,mean,low,high,sd,missing。reference、highlight 可用。forest 给 group、y、low、high、interval（如 "95% CI"），可用 section、count、outer_low、outer_high、outer_interval、reference。每组一条估计，区间嵌套。列为 group,estimate,low,high 及可选 outer_low,outer_high,n,section。无量纲可给 unit:""。
- relation 用 x、y，group 可选，加组默认配套总体与组内比较（summary_panel:false 只画散点）。双栏线性轴的 2–5 个组优先按相同量程分面，总体在 a，各组依次排在 b 以后。组内坐标相同的记录共用一个符号，出现重合时，图下用圆点示意组内的面积比例。若同一位置超过 4 条，图例最高一档为 4+，可以点选记录查具体数目。图例和图形的面积封顶，样本和计算仍保留全部记录。不同组的符号形状不同，面积只用于组内比较。数字可点到相关计算。面板装不下或自定义 left_title、right_title 时采用散点与系数两图。设 facets:true 指定同轴分面，要求 166–230 mm、2–5 组、线性坐标且无自拟左右标题。用 facets:false 固定为散点与系数布局。列为 group,n,r,missing，合并行 Pooled 的 missing 计入缺组记录。spearman 并列取平均秩，r 列此时表示 ρ。xlog/ylog 必须全正，系数仍用原始值。只对完整观测计算，常量和不足两点时无相关。符号冗余编码最多八组。分组字段缺失时本套分组分析统一排除，并记录在 records.csv。若任务要求总体纳入未知组个体，需要单独计算总体，再对照适用样本。
- 若还想比较每个变量的原始分布，不设 facets，改用四面板关系图。例如 {"kind":"relation","group":"family","group_label":"Family","x":"width","xlabel":"Width","x_unit":"mm","y":"depth","ylabel":"Depth","unit":"mm","width_mm":183,"marginals":true}。适用于 2–5 组和 175–230 mm 宽的线性轴。a 画原始点，b 画总体系数和各组系数，c、d 分别给同一批完整记录中两个变量的分组分布，附 x_q1、x_median、x_q3 以及对应的 y 列。这样能同时核对关系方向和组间位置差异。只有一个比较问题时保留简单版。装不下时缩短组标签或拆分，不能按画面删样本。
- sensitivity 示例为 {"kind":"sensitivity","group":"condition","x":"a","xlabel":"Length","x_unit":"mm","y":"b","ylabel":"Width","unit":"mm","width_mm":183}。一至四组，每组 3 至 200 对共同非缺失、全组系数有定义的观测。只给组内 Pearson。上排按共同尺度画全组散点，下排按有效记录顺序一次留出一条再重算，虚线为完整组 r。若有留出后系数未定义的记录，菱形标识这些记录，下排留空。否则用菱形标绝对改变量最大的非零项，按 1e−10 容差保留并列。仅作描述性敏感性检查，不能据此删样本或给出置信区间。重复试验要选择恰当的独立单位。表为 group,n,r,minimum,maximum,undefined,indices,missing，最大和最小只取有定义项。leave_one_out.csv 给逐行索引、原始键、r_without 和有符号差值。marks.csv 中 omission 的 source_rows 列出参与计算的其他记录，omitted_row 指向被留出的记录。核对页点下排标记展示本次被留出的行，联动上排原始点。
- pair 宽表同一物理单位给 before 与 y。长表示例为 {"kind":"pair","subject":"item","stage":"visit","stages":["t0","t1"],"technical":"mean","y":"reading","error":"ci95","independent":true}。key 是原始行键。stage_labels 给两个显示名。按单位每阶段有效读数平均，再计算第二减第一，完整单位等权。差值列见 pairs.csv。短小的模拟试样号或获准披露的单位键用 pair_rows:"key"。长键或敏感编号可用 pair_rows:"index"，按文件中完整配对的先后编号。两种方式都按未舍入差值降序，列头太长会用 A、B 简写。a 给出配对，b 给出逐对差值，c 用同一量程展开差值分布。先按原始十进制数计算技术平均和差值。默认行内位数尽量使显示的后值减前值等于显示的差值，汇总独立舍入，指定 digits 时用指定精度。单栏建议不超过 26 对。过多时去掉 pair_rows，改用简洁连线加差值分布。默认 error 为 none，汇总列 n,mean,low,high,sd,incomplete,positive,negative,zero,median。差值推断取决于完整配对样本的假设。
- trend 例 {"kind":"trend","group":"arm","x":"day","x_unit":"days","y":"response","schedule":[0,1,2,4]}。同组同时间一条值。日期需 date:true，ISO 日期 YYYY-MM-DD，仅到日。无计划时用所有组出现的时间并集。未知的全组缺行无法还原。列为 group,x,y,status，空行 absent，缺值 missing y。线段只连接相邻的已知位置。时间轴有明确计划或缺测，且数值放得下时，在轴下对齐每个时点的读数，用 No row 标缺行，用 NA 标缺读数。2 或 3 组存在重合或缺测，时间标签和数值均放得下时，共用两轴量程分面，灰带只定位未测时点。facets:true 要求 1–4 组、至少两个时点和足够读数空间。用 facets:false 固定叠加。叠加时两组同一时刻同值且间距允许时用嵌套符号。数值放不下时用状态符号。时间太密以致状态符号挤在一起时，在图下分组列出缺测类型和时点。
- rate 的二元编码例 {"kind":"rate","group":"site","y":"pass","event_code":"0","other_code":"1","ylabel":"Rejected units"}。这里模拟 0 为未通过，1 为通过，所问是未通过率。`event_code` 表示分子计数的事件，`other_code` 表示另一个有效结局。沿用 `success` 和 `failure` 也可，各与前两项顺序对应。只写一套。只接受两种显式代码及声明的缺测。列 group,hits,n,total,pct,missing，pct 为 0–100。n 为有效分母，total 包括该组的缺失读数。n=0 时比例未定义，保留该组且不画点。
- `plan` 的 `event_check` 直接从原行核对两种代码的计数和有效分母，显示前 18 组、缺测数和省略组数。核对字典中哪一类该作分子。可在同一输入的 `case.json` 附 `"rate_definitions":{"pass":{"event_code":"0","other_code":"1"}}`，按响应列名指定一对字符串或整数。工单与之相反会报错。此项可选，缺少这个映射时仍应核对文字字典和图注。单凭字母或数字不能判断结果好坏。
- 对原值使用给定的界值，例如 {"kind":"rate","group":"arm","y":"load","ylabel":"Load","unit":"N","cutoff":{"op":">=","value":5},"compare_counts":true,"width_mm":183}。只用任务或研究方事先指定的界值。支持 >、>=、<、<= 四种方向。value 为有限 JSON 数字，明确原单位，无量纲用 "1"。不与二元代码混用。按读取到的原始十进制值与配置数值比较，界值需落在可准确表达的有效位内。不要先舍入。compare_counts 也适用于二元编码。左图看事件数，右图看组内占比，菱形标出各列最大值，含所有并列。结果可引用 @load.leaders.hits 和 @load.leaders.pct。单栏保留默认的分数和占比图。有排除且空间足够时出现 Excluded，点击人数可核对该组排除的行。组别本身缺失的记录另查 records.csv。
- hist 给 y，可加 group、bins（箱数或递增边界）、scale（percent、count、density）。共用箱边，左闭右开，最后含右。非等宽用密度。列 group,left,right,count,n,pct。
- matrix 给 features 列名数组，可用 labels 缩短显示名，按变量对选有效记录。corr 为 pearson 或 spearman。色阶固定 −1 至 +1，以白色附近为零，负值橙色、正值蓝色，逐格给出系数和 n，短横线表示无定义。列 feature,other,n,r。单个矩阵不分组。

## 分组与并列读数

以下字段都写在单幅图的设置中，按问题选用。未给出的条件不作推断。下面各段可合并进相应的图形设置。

### 由原始测量确定组别

比如按温度与孵育时长两个预先规定的条件比较四组。以左起第一个条件为首位，1 表示成立，0 表示不成立。若为 30 °C、4 h，编码为 10。阈值与方向都应来自工单、方案或字典，用原始单位比较。无量纲给 unit 为 "1"。

```json
{
  "group": {
    "tests": [
      {"field":"temp","label":"temperature","op":">=","value":30,"unit":"°C"},
      {"field":"duration","label":"duration","op":">","value":4,"unit":"h"}
    ],
    "levels": {"00":"Standard","10":"Warm","01":"Long","11":"Warm and long"}
  },
  "order":["Standard","Warm","Long","Warm and long"],
  "group_label":"Condition"
}
```

- dist、mean、relation、hist 和 rate 都可用。tests 接受 1–3 个不同数值列，运算符为 >、>=、< 或 <=。levels 要给出全部组合的不同名称，包括未出现的组合。order 可省略，默认按 levels 的书写顺序。若同时做 rate，分组条件与判定事件的 cutoff 各自使用自己的单位。hist 最多画 6 组。
- 不改输入。source.csv 保存所读列，records.csv 增加 group 与 group_code。任何一项缺失都在编码中记 ?，行状态为 missing group，不进分组分析。打开 inspect.html，选择组别计算，比较该组全部记录与实际用于分析的记录。n=0 与有观测但事件数为 0 需区分。
- CSV 中分组测量值按原始十进制文本比较，并独立按分数复算。数据库、Excel 的精度受原始存储限制。若配置中的阈值、箱界或参考值读入后失去精度，会拒绝该图。按科学依据换单位或预先作精确变换，记录步骤。
- 若本次工单的 case.json 有 case_id 和来源说明，如 source_note，设 `"case_note":"source_note"`。运行时将该纯文本附加到 source。模拟或更新标记可随新文件变化。字段缺失、为空或带标记时需检查。不要把固定结论写在 design、reason、limit 或 source 中。

### 标出并列的最高频箱

```json
{"kind":"hist","group":"arm","y":"time","unit":"s","bins":[0,5,10,15,20],"scale":"percent","peak_bins":true,"width_mm":89}
```

只在任务给了箱界或能解释其依据时使用。请提供 2–25 个严格递增的共同等距边界。scale 用 percent 表示组内频率，用 count 表示原始频数。深色柱为每组频数最高的所有箱，标题列出箱界及原始条数。左闭右开，末箱也含右界。计数全为零不报告峰值。点柱内查成员，点峰值文字查全部并列箱的并集，用列表查空箱。区分最高频箱与单个取值的众数。非等宽分箱比较密度时关闭 peak_bins。

### 读取已给定的区间

```json
{"kind":"forest","group":"site","y":"ratio","unit":"","low":"lo","high":"hi","interval":"95% CI","outer_low":"lo2","outer_high":"hi2","outer_interval":"99% CI","reference":1,"reference_column":true,"width_mm":183}
```

区间和估计必须来自同一行，外区间须包住内区间。只有一档时删去三个 outer_ 字段。按量纲与研究问题选参考值，例如比值为 1，差值为 0。额外列注明哪些闭区间包含参考值，端点等于参考值也计入。结果保存在 contains_reference 与可选 outer_contains_reference。先检查原精度和显示位数，固定 digits 导致读数含混时看 review。换单位或加宽图面，勿把细线与参考线的接触当成数值相等。区间包含参考值不能证明等效，也不能直接回答两组彼此是否有差异。

## 交付契约

`report.md` 是带预览、读数、选型理由、替代方案、适用范围及关键文件链接的阅读入口。`@_.report` 取相对路径。`@load.reading` 是本次读数，`@load.decision` 是选型、字段和量纲、轴、来源及导出检查对象，`@load.mapping`、`@load.alternative`、`@load.export`、`@load.uncertainty` 可单独取出。`@load.cells` 和 `@load.occupancy` 为相应图型的核对表路径。`@_.changes` 指向实际配置，版本和输入摘要在 evidence.json。

未给 result 时，程序对照实际契约，尝试为单图已知文件字段填路径，如 figure 或 figure_pdf 对应 PDF，preview 对应 PNG，table 对应 CSV，code 对应 rerun.py。caption 要求文件时给路径，明确要求字符串时给正文。若另有规定，以用户工单为准。多图、特殊字段或更严格的结构应显式写 result，核对每个字段的值与类型。程序不会伪造未识别的字段，契约未满足时看 contract_error。误把 SQL 的 table 当作交付 CSV 会导致读取错误，写两个同名键会被拒绝。

默认读取 INPUT/case.json。无契约的独立制图允许没有该文件，此时 case_id 为空。顶层 case 可设其他相对路径。默认 result.json 有 case_id、status、figures、findings、sources、limitations、code、evidence、audit、changes、uncertainty。audit.md 汇总印刷与溯源检查，可通过 @_.audit 引用。契约不同时显式提供顶层 result，程序始终从输入重读 case_id 并按实际运行设置 status。示例顶层补充字段如下。

```json
{"aliases":{"plots/main.pdf":"@load.pdf"},"result":{"figure":"plots/main.pdf","caption":"@load.caption","summary":"@load.table","rows":"@load.rows","sources":"@_.sources","limitations":"@_.limitations","code":"rerun.py"}}
```

@图名.pdf、png、svg、caption、table、records、source、marks、labels、stats、check、gray、protan、deutan、axes、inspect、calculations 和可选 pairs、omissions、positions、occupancy、cells、tiff 返回相对路径。text 为当次完整图注，rows 为未筛列统计行数组，rows.0.n 取第一行 n，states 为用量记录，n_input 为原行数，reason 为选图理由。@_.figures 等取默认结果。若字符串本身以 @ 开头，用 @@ 转义。只替换整个字符串，支持嵌套和数组。aliases 仅复制已生成的同格式文件。对 dist、mean、rate、relation 和 contrast 可用 @load.max.median、@load.min.median 这样的路径取未舍入极值，用 @load.leaders.median、@load.lowest.median 取并列组名数组。@load.winner.median 仅在最高组唯一时有效。没有估计的组不参与估计量排名，计数 n、missing、total 可含零。相关分组排名排除 Pooled。@load.sum.n 对应这些组的有效观测数之和。rate 另有 sum.hits、sum.total。确保工单中的分母可加，分组字段缺失的记录不在组内合计里。只需仿照示例替换 load 和统计量名。复杂内容、排序变化或结构化解释见 [定制](custom.md)。默认 findings 给各图当次图注、完整统计和计算文件的入口。

若要取某个原组的统计结果，用原始组名选择。JSON 示例为 {"arm_a":"@load.pick[\"A\"].median","row":"@load.pick[\"B\"]"}。每个原组必须恰好一条统计行，选择器不看改过的显示名。找不着或有多条就报错。不要以第 1 行代表固定的组。order 可以改变，换表后原组也可能消失。

check 指定 INPUT 后重读原表、核对实际统计并重建引用。完整交付还对照 case_id、状态、别名内容、自定义契约和计算字段。输出的 result_check 中，literal_fields 是配置中不会随数据更新的路径或文字等，extra_keys 是交付方另加的顶层字段，二者需人工复核。没有输入或只完成一部分时 bound 为 false，不能据此声称全部复算过。程序检查常见键表、字段列表和 JSON Schema 中部分必需项、类型、枚举、常量与文件路径，也核对列表条数、文本长度、对象字段数量和数值上下界。预检时尚未生成的图注和读数，要等渲染结束才能判断文本长度等条件。它没有实现全部规范，例如组合规则和模式匹配。共同的配置错误、未绑定的自由文字、图注素材和更复杂约束需要对照工单另查。
