# 使用与复核

把整个目录放在同一位置。Python 3.10+，建议 NumPy 1.26+、SciPy 1.11+、Matplotlib 3.8+、Pillow 10+。SQLite 用 Python 标准库。有网络的准备环境可运行 `python -m pip install numpy scipy matplotlib pillow`。执行阶段离线，不改输入。Linux 和 Windows 桌面均可使用。下列命令从 Skill 所在目录执行，平台改用 /skills/weekly-skill/stats.py。

## 最小示例

新建 demo 目录，保存 UTF-8 的 demo/sample.csv。此处仅为自造示例。表中每行是一枚不同试件的载荷，单位为 N。

~~~csv
id,arm,load
01,A,1
02,A,2
03,A,3
04,B,3
05,B,4
06,B,5
07,B,NA
~~~

~~~sh
python stats.py inspect demo
python stats.py welch --root demo --out demo-out --input sample.csv --key id --group arm --order B A --y load --unit N --missing load=NA --map counts=groups.*.n delta=estimate interval=ci p=p
python stats.py check demo-out demo --recompute
python demo-out/run.py demo demo-replay
~~~

示意输出节选（仅指示例，已四舍五入）为 `{"counts":[3,3],"delta":2,"interval":[-0.267,4.267],"p":0.07048}`。B−A 均值差 2 N。7 次记录中 1 次无有效载荷。区间包含零，数据不足以确定方向，不能声称相等。每组只有 3 个单位，偏态或极端值影响可能很大。单行表头、点号小数、显式字符编码。标识按字符串读，用代码核对前导零。

把 06 的载荷从 5 改为 8，保留其余条件，使用已交付的 run.py 复跑到另一个新目录，差值应从 2 N 变成 3 N，报告与图一起更新。若把 07 改成与 06 相同的编号而载荷仍为 NA，应先停止并确认原始记录。不要把冲突的同号行当成两名受试者。

## 读表时先确定的事

| 要核对的事实 | 决定什么 | 依据缺失时的行动 |
|---|---|---|
| 每行是对象、时间点、访视还是仪器读数 | 计数单位、配对、复测或分簇 | 分别列记录数与已知对象数，暂不声称独立 |
| 连续还是分类，原量纲、精度和缺失码 | 哪些值可以比较、0 是否有效 | 保留原值和未知标记，不擅自换算 |
| 原问题要均值、秩、比例、相关还是调整后斜率 | 估计量、区间和方向 | 给可核对的描述结果，写下需要澄清的问题 |
| 分组顺序、比较族、实际意义阈值 | 哪些比较同属一个决策 | 避免事后更换方向、阈值或校正范围 |
| 两个文件是同次导出还是不同批次 | 逐键核对或另分总体 | 先查来源、时间、单位和完整性，不能只因同列就拼接 |

输入目录可包含 task.md、case.json、dictionary.json 与数据文件。case_id 来自 case.json。缺少该文件时以文件名作本地标识。自动识别的字典键包括字符串 source、design，列名到单位的 units，同一组 numeric 数值列共享的 text_missing 列表，以及按列提供列表的 missing 和 numeric_missing。示例为 `{"units":{"load":"N"},"numeric":["load"],"text_missing":["NA"],"numeric_missing":{"load":[-9]}}`。计划中的额外缺失码会补充字典声明。没有识别到的字典结构必须转成显式参数。字典单位有冲突先停。原有规则和身份说明以实际工单为准。可选的 `--dictionary dictionary.json` 只核对路径，不能用它切换字典。`--source` 和 `--data` 都等同于 `--input`。同一命令中，单值参数连同别名只能给一次。多结局用 `--outcomes 列名=单位 列名=单位`。回归时不能把唯一记录键用作调整项。`--variable`、`--response` 和 `--outcome` 等同于 `--y`，`--groups`、`--group-by` 等同于 `--group`，均只接受一列。`--group-order` 和 `--groups-labels` 等同于 `--order`。`--covariates` 仅指定连续调整变量，等同于 `--adjust`。

对于未给 SQL 的 SQLite 文件，只在有唯一可见表时自动选择，未给记录键时只自动采用表结构声明的主键。多表时指定 --table 或 --sql。主键唯一不足以证明独立，更不能替代配对 ID 和技术复测 ID。自写查询中有重名字段时先显式起别名。保证每条结果可追溯到源记录，未提交的数据库更改先做一致性备份。建议明确给出表、键、方向和核对要求，以便在新数据上复用。缺少输入名或遇到未知选项时，命令行可能列出一条修复草稿。先按工单确认来源，保留所需的单位、设计和分析规则。工单要求交叉核验时务必指定 `--mirror`，差异会中止任务。没有指定时，对有记录键的 SQLite 全表，程序会在输入目录顶层寻找列名集合完全相同且唯一的 CSV 或 TSV。找到后按记录键、全部字段和出现次数做内容核对，在 sources.json 的 companion 中单独记录。比较失败会保留依据与提示，不擅自合并或替换主表。只有经过来源确认才可称为同步导出。使用 `--source-only` 或计划中的 `"source_only":true` 跳过这项辅助比较。inspect 会预览输入目录，请预先隔离无权查看的材料。其中的配对、技术复测、置换和协变量提示依据工单用语显示，可能遗漏或误触发。请按原始采集记录确认对象列、配对条件和可交换性，用真实设计依据替换说明。提示本身不会更改分析单位或检验方法。部分明确写出的两组相减次序、组名的共同前缀、HC3 要求和输入目录冲突也会触发提示。实际计算以显式参数和保存的计划为准。组名有误会停下，请核实完整标签和分组顺序后再运行。

## 方法和可变参数

运行一次新分析时可加 `--summary`，在终端另看分析单位数、效应、区间和至多八组概况。`--n`、`--avg`、`--mean`、`--sd` 同样请求简表。`--ci` 只额外显示区间等核心数值，不接数值，置信水平由 `--alpha` 决定。没有独立性依据时描述分析不接受 `--ci`。连续型 Pearson 相关在没有簇结构时可用 `--fisher` 明确请求显示合并相关的 Fisher z 区间。该选项不会把方法改成 Fisher 精确检验。这些显示选项不改变计算、文件和字段。查看多结局的所有结果请读 facts.json。

方法名可以紧接 stats.py，也可用 `--method` 指定。如调用者另写了包名 evidence-stats，放在 stats.py 之后、其余参数之前。配对的 `--subject` 与 `--pair` 同义，只给一个。匹配由对象编号决定。若已给配对编号和组别顺序，不必再给 `--pairs`，重复说明同一方向时可核对，冲突则停止。

1. 用任务、采集记录和字段表确定总体、观察单位、主要估计量、方向与允许的替代分析。不要根据哪个 p 更小改方法。inspect 展示实际表结构、少量观测和材料片段，长文须另读。保留出处和假设依据，可加 --basis、--design、--independence-basis、--title 与 --notes。没有信息时如实标注未知。--names load=载荷 temp=温度 控制结局、解释变量等的文字显示，--labels 字段=英文名 用于图。系统缺字时在图注列出别名。
2. 默认严格检查非空的记录键。相同键冲突先停。仅在导入记录支持时用 --duplicates collapse_exact 合并全字段一致的同键副本。无键只用本次行号定位。数值相同可能是另外一次试验。--unit-id 编号列 定义独立对象，出现多读数默认停止。确为技术重复才加 --replicates mean --replicate-basis "仪器规定每件等权" 并给唯一读数键。结果同时给按读数加权的敏感性对照。不同处理和时间点不能冒充技术复测。
3. SQL NULL、空串和纯空白自动缺失。字符串缺失码按字段给，--numeric-missing y=-9 按十进制数值比较。仅按字典对指定列使用，比如 --numeric-missing batch=-9 会把批次中的 -09.0 也认作缺失，但保留其他批次 01 与 1 的文本区别。记录键、配对编号或纳入分析的簇编号缺失时先核实。多个缺失码按列合并。--number-format decimal 不收字符串科学记数。JSON 的 bounds 可给预先批准的闭区间。越界、语法不合和缺失分别记账。--include site=A,B 筛选范围须有依据。默认每项分别纳入完整观测，x 和 y 还各自保留单列描述。若缺失与结果相关，完整案例可能有偏。组内 1.5 IQR 标记只供复查，至少 4 个单位才标记。核对原值、小数点、单位，不自动删点。
4. describe 给 n、均值、样本标准差、线性分位数、中位数及范围。均值推断用 welch，student 和 anova 需要 --equal-variance-basis。paired 用长表及 --pair id，按 ID 匹配，检验差值。只看完整对需要 --incomplete-pairs complete_only --pair-exclusion-basis "工单理由"。配对缺少对象编号须先核实。标准化差为合并 SD 的 Cohen d 或配对差 SD 的 dz。主要区间在原单位。Shapiro–Wilk 与中位数中心 Levene 属于诊断，不自动替换研究量。
5. welch_anova 允许异方差，描述性 η² 用观测样本的组间平方和除总平方和。普通 anova 估计同样尺度，另给 ω²。默认多组比较做 Welch 两侧 t，再用 Holm 控制族错误率，同时区间另用 Bonferroni。可给 --posthoc games-howell 或在等方差设计用 --posthoc tukey，控制整套两两比较。组别展示次序用 --order，比较另用 --pairs A:B C:B 指定，先写者减后写者。直接调用 anova 或 welch_anova 时，若显式给出组名和排列却没给比较方向，程序会核对 task.md。仅在有一条“按 B−A、C−A、C−B 次序比较”或“Contrasts: B-A, C-A, C-B.”这样的指令，且短标签与全部组别一致、各无序对恰好出现一次时，按该列表计算并在计划与报告标注。遇到不规则文字、限定条件或多个问题务必显式给 --pairs，核对屏幕及报告。其他情况和 JSON 计划缺省方向按 order 的两两组合。--no-pairwise 只报总体。
6. mannwhitney 的秩二列效应为 2U/(n1 n2)−1，平局计半。kruskal 给并列校正 H 和 (H−k+1)/(N−k)，不自动解读为中位数差。categorical 按行给类别频率、未作连续性校正的 χ² 和 Cramér V。稀疏 2×2 用 Fisher 双侧，列联表第一列为事件，附 Newcombe 区间。更大的稀疏表需另行选择推断。
7. pearson 描述线性关系，Fisher z 给近似区间。spearman 用平均秩描述单调性，默认渐近 p。小样本如确认观测可自由配对置换，给 --p-method exact 或 monte_carlo 并写 --permutation-basis。穷举不超过 9 对，随机置换默认 9999 次，双侧比较绝对秩相关。不得在分层、时间依赖或重复观测中套用逐行置换。--group 列出分层描述，组内外方向不同不等于交互成立。
8. linear 是简单线性回归。ols 含截距，--adjust a b 用连续协变量。核对屏幕显示的控制项与工单原句，未进入模型的带单位字段只供排查遗漏，是否调整由研究问题决定。--factors f 将类别按文本排序首项为参照。--covariance classic、HC3 或 cluster 分别对应经典方差、异方差稳健或单层簇稳健 CR1。后者还要 --cluster-by id --cluster-basis "分簇依据"，按簇数减 1 作为 t 参考自由度。前两者按残差自由度。查看残差、共线性、杠杆和影响。HC3 不能修复非线性、混杂或聚类。无分层的相关可把整簇重抽作为敏感性分析，逐行 p 不能解释为簇校正。
9. 默认 α 为 0.05，两侧，随机种子 417。自助法用 2000 次百分位区间，分组时组内重抽，相关时成对整行重抽。有效次数不足或样本过少会限制区间。描述性重抽区间与解析检验不是互逆关系。按未舍入数值判断，普通区间、同时区间和缺测界限分别标明。没有预先定义的实用阈值时仅陈述大小、方向和判断所需背景。

### 标准化差的分母与区间

原单位差及其区间直接回答均值问题。配对差值的 SD 用于 dz，独立组的合并 SD 用于 Cohen d。配对 t 及等方差独立组 t 在各自正态模型下反演非中心 t 分布，给总体标准化差的等尾区间。非中心参数分别乘以 √(1/n对) 和 √(1/n₁ + 1/n₂) 得区间端点。只有等方差独立组另报 Hedges g 点估计，校正因子 J 用 Gamma 函数计算。这里的区间估计总体参数，不对端点重复做样本偏差校正。算法参考 [Kelley 的区间推导](https://doi.org/10.18637/jss.v020.i08) 与[标准化差的偏差校正](https://pmc.ncbi.nlm.nih.gov/articles/PMC6916299/)。

Welch 分析保留描述性合并尺度，异方差下它受两组样本量配比影响。若两组各至少 10 个独立单位、组内均有变异，且合计不超过 20000，另做 2000 次组内重抽。至少 1900 次有效且区间不退化时才给探索性百分位区间。以上是本实现的稳定性与资源限额，不表示达到这个样本量就能保证覆盖率。多终点的这些标准化区间不作同时覆盖承诺。

对于基数很大而组内差异很小的单结局描述、均值和秩比较，程序在原十进制读数上先减同一基准，再转浮点计算。此时 facts.json 中 origin 和 centered 记录基准与偏移，图中注明基准。位置统计量恢复原尺度。若原表或数据库本身已丢失低位，无法凭空复原。相关和回归遇到相同问题时应在工作区按原始精度写明变换后再建模。

## 计划文件

较复杂时，保存实际 plan.json 并执行 `python stats.py plan.json 输入目录 新输出目录`。平台示例命令为 `python /skills/weekly-skill/stats.py /app/work/plan.json /input /app/output`。键名用下划线。示例展示同一原始表、按结局分别纳入和同时校正。

~~~json
{"input":"readings.db","table":"measure","key":"reading","method":"welch",
 "group":"batch","order":["new","old"],"unit_id":"sample",
 "replicates":"mean","replicate_basis":"每件多次仪器读数取均值",
 "outcomes":{"force":"N","deflection":"mm"},"family_basis":"两项预设质量指标",
 "numeric_missing":{"force":[-9]},"bounds":{"deflection":[0,null]},
 "fields":{"delta":"$items.*.estimate","adjusted":"$items.*.holm_p","raw":"$items.*.p"}}
~~~

- input 相对输入目录。文本可设 delimiter 和 encoding。数据库给 table 或 sql、params，只做 SELECT。连接查询另需 population，如 `{"sql":"SELECT reading FROM registry","key":["reading"],"basis":"独立名册"}`，对计数与键逐项核验。视图、逗号连接、筛选和聚合要主动给名册，不靠关键词确定总体。镜像可给 `"mirror":{"input":"backup.csv","key":["id"],"columns":["id","score"],"numeric":["score"]}`。默认比较全部列，数字用十进制比较，不做单位猜测或近似匹配。无键按整行和出现次数核对。
- 复杂工单用 `"jobs":[{"id":"a","method":"describe","y":"load","unit":"N"},{"id":"b","method":"pearson","x":"day","x_unit":"d","y":"load","unit":"N"}]`。源、映射、图选项放顶层。按问题覆盖默认参数。若嵌套对象的键和 job 的 id 一致，程序会尝试为其子字段取值。仍需逐一核对。同名 family 的终点做 Holm，预定项即使不可估也保留家族大小。另给探索性 BH q，需核对依赖假设。每个终点内部的多组比较另算一家族，不等于跨全部对比控制。
- 同一族、同一组序的两组均值比较可以在每个 job 里预设 "favorable":"higher" 或 "favorable":"lower"。只有预定方向全部有利且每项 Holm 校正 p 均低于 α，才按此规则支持全部改善。它比只问联合原假设更保守，不代替单独预设的联合检验。缺少方向时仅报告差异。均值单位为 % 时差值用百分点。
- 两组均值差可设 `"practical_difference":{"absolute":2,"direction":"increase","basis":"预设阈值"}`。direction 还有 decrease 和 absolute，按普通双侧区间判断是否整体越过阈值。仅在已知单位名册与物理上下界时给 `"roster_range":[0,50],"range_basis":"说明上下界来源"`。用极端允许值界定未测单位对全体差值的影响，不作插补。名册之外的对象无法覆盖。
- fields 支持嵌套对象和数组，字符串以 $ 起始时取值，如 `{"key":{"diff":"$by_id.a.estimate"},"json":"$evidence","message":"$conclusion"}`。不要手写固定数值或结论。以本次字段、层级、类型、舍入和文件命名规则为准。支持直接列出字段、带 name、key 或 field 的字段对象列表，以及 required_fields 内的列表。标准 JSON Schema 的 required 用字符串列表。简写可用 int、float、str、bool、number[]、(number|null)[3]。合同检查只覆盖常用类型、定长数组、嵌套、路径与部分 JSON Schema 约束。自然语言或未支持的子句要人工核对。

## 结果映射速查

用 `python stats.py fields 输出目录` 查本次路径。一个任务有多个结局时，优先给每个问题唯一 id，并用 by_id 取值。组内均值、合并值和完整对的均值可以不同，不能仅按名称相似填入。例如结果需要原始行数时用 source.n_input，独立单位数用 n，完整读数行数用 contributing，成对变量在各组的单列个数用 groups.*.x_n 或 groups.*.y_n。重复行另区分 key_excess、identical_full_rows 与 extra_copies。

例如 `python stats.py map --root demo --out demo-out --map diff=estimate lower=ci.0 upper=ci.1`。仅在确认统计口径时使用。默认规则根据字段名、方法和标量或数组类型建议映射，可能存在歧义，逐项检查 verification.json 中的 mapping 和 alternatives。`--map` 会优先采用明确指定的取值。数组顺序按 order、contrasts 或 jobs 的实际顺序。

| 含义 | 路径 |
|---|---|
| 有效 n、估计、检验、普通区间 | n　estimate　t　F　df　p　ci |
| 两组或配对标准化差、区间，等方差独立组校正值 | standardized　standardized_ci　hedges_g |
| 分组 n、均值、样本 SD、四分位数 | groups.*.n　groups.*.mean　groups.*.sd　groups.*.q1　groups.*.q3 |
| 分组 y 单列可用数、均值，完整对数与组内相关 | groups.*.y_n　groups.*.y_mean　groups.*.n　groups.*.association |
| η²、两两差、原始和 Holm 调整 p | eta2　comparisons.*.estimate　comparisons.*.p　comparisons.*.holm_p |
| 同时区间的上下界 | comparisons.*.simultaneous_ci.0　comparisons.*.simultaneous_ci.1 |
| 未调整斜率、主斜率、指定 SE、R² | crude　estimate　se　r2 |
| 键外全同的额外行、镜像核对行数、结论 | source.extra_copies　source.mirror.matched　conclusion |
| 报告、图、复跑入口、实际分析表、原始行去向 | report　figure　code　cleaned　changes |

## 文件、失败和交接

report.md 面向读者，facts.json 保留精度与版本。records.csv 逐原行追踪，analysis.csv 每个有效对象与条件一行，rows 是从 1 起的原始查询或文件记录序号。snapshot.json 保留原值，audit.json 追踪各项及单列分析的使用情况。电子表格导入文本列时禁用自动执行和类型转换。sources.json 记录字段画像、文件散列与查询。plan.json 和 rules.json 分别保存用户计划、实际规则。verification.json 记录独立复算范围、映射和待核事项。manifest.json 是交付字节检查，不代表科学判断已获确认。

退出 0 表示程序执行成功，仍须查看 status 是否 partial。退出 2 且提示 Invalid command 时先更正参数。若已产生阶段文件并提示 FIELD REPAIR，表示字段或文件约束尚未满足，读 facts.json 后重跑 map 或修订计划。退出 1 先看真实错误及 failure.json，检查查询、键、单位和环境。复跑失败时旧结果不变，不能当作本次结果。更新会保护改过的交付文件。同一工单已有满足字段要求的交付时，不用缺字段的新结果覆盖它。单独探索其他模型请用新的输出目录。检查可运行 `python stats.py check 输出目录 输入目录`。复核命令也可以显式给 --out 输出目录 --root 输入目录。两个不带选项的目录中，只有一个含完整交付清单时可识别反序，届时会显示实际路径。提供的输入路径缺失、重复选项、混入新分析参数或目录有歧义会停止。省略输入目录且默认 /input 不存在时，普通 check 只核对本地快照。要确认原表与交付一致请明确提供输入目录。数字复核另从贡献记录算均值、离散度、方向与适用的标准误、自由度和 p。调整斜率还用残差化验算，族内校正用排序计数核对。另加 --recompute 将在临时目录从头复跑，再比较记录、字段、代码、报告、数值文件和解码后的图像像素。要在相同软件版本、字体和环境下使用此项。跨机时在新目录单独复跑，先比实质数值与结论，字体差异会改变像素。摘要与复算无法证明原始采集真实、选择的模型合适或外推成立。把整个结果目录交接，在其他机器只需原始输入和同版依赖，执行 `python -B 输出目录/run.py 输入目录 新输出目录`。

边界包括日期和单位转换、复杂抽样权重、纵向混合模型、生存分析、因果识别及隐私脱敏。不要将日期、类别和样本号自动视为连续测量。需要额外转换时在工作区写可复算步骤并保留原始映射。图默认展示前 15 项，多组图仅预览部分水平，全文和数表保留所有分析。若题面另要过渡文件、代码格式或模型，按实际要求扩展，并在新目录重新验证。

## 复核记录模板

复制下表到自己的工作记录，补上项目、版本、数据摘要、复核人和日期。每行标为“通过”“待核”或“失败”，并附实际文件与定位。依赖软件缺失写明模块和报错，输入材料缺失列出所需文件或字段，尚无法判定时保留不同解释及其后果。任何一处失败都先缩小结论或更正再交付。

| 复核项 | 本项目的独立依据 | 接受范围或失败示例 |
|---|---|---|
| 来源和单位 | 登记表编号、字段原文、SQL 和单位出处 | 核对键集合与重复次数。缺一个编号就不能把子集称为全体 |
| 计数与方向 | 从原始记录独立列出纳入、排除、复测和完整对 | 计数和次序逐项相等。示例中读入 7 行，按 B、A 各纳入 3 行 |
| 数值与区间 | 指定公式或独立软件、版本、自由度与精度 | 示例中两组 SD 均为 1，t = √6，df = 4。未舍入双精度量可先比较相对误差 10⁻⁶，小概率另查相对精度。先按项目规定的容差验收 |
| 解读与图 | 任务原句、对照方向、事前阈值、诊断与图中标记 | 示例中差值为正且区间跨零。写成已证实改善或等效均不通过 |
| 重放与改值 | 独立目录的命令、程序版本、改值前后两份记录 | 示例把一条读数改为 8 后差值为 3 N。仍输出旧数值、旧图或旧结论则失败 |

比较两个工作流程时让双方从空目录使用同一工单、数据、依赖和预算，保留每次原始输出。分别记录数值正确、全量交付、换数据后仍可用，另记人为修订次数。按同题配对列出改善与退步，未完成也保留。不能只在成功的那一组上估计节时。

## 判读依据和维护

- [Nature Methods 的嵌套设计示例](https://www.nature.com/articles/nmeth.3137)说明读数与实验单位的区别。本工具把记录键和独立单位分开，并让每个汇总值对应原始读数。
- [Nature Methods 的估计图讨论](https://www.nature.com/articles/s41592-019-0470-3)与 [PLOS Biology 的作图研究](https://doi.org/10.1371/journal.pbio.1002128)支持展示观测分布与效应区间。配对结果还需检查同一对象两侧的对应关系。
- [异常值判断](https://www.nature.com/articles/nmeth.3812)与[相关和因果的区别](https://www.nature.com/articles/nmeth.3587)是复核原始值、区分组内外趋势和保留敏感性分析的依据。1.5 IQR、留一诊断和数值阈值是本实现约定，不能当成学科统一的剔除标准。
- [稳健标准误的假设与限制](https://doi.org/10.1093/ije/dyaa260)、[多重比较调整](https://stat.ethz.ch/R-manual/R-devel/RHOME/library/stats/html/p.adjust.html)和 [SciPy 的秩相关说明](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.spearmanr.html)给出进一步核查方向。无法保证可交换性时不要做随机置换。

**维护**　接口版本 1。实测环境包括 Linux 的 Python 3.12.3、NumPy 2.5.1、SciPy 1.18.0、Matplotlib 3.11.1、Pillow 12.3.0，以及 Windows 的 Python 3.14.0、NumPy 2.4.4、SciPy 1.18.1、Matplotlib 3.10.9、Pillow 12.2.0。初次移植先按最小示例验证。程序从 stats.py 进入，口径在 design.py 与 rows.py，计算在 estimate.py 和 models.py，结果对应在 projection.py，复核在 crosscheck.py 与 delivery.py。升级依赖或修改口径后，至少复测原示例、改值和冲突编号，在新目录生成工件。反馈问题时提供去标识的最小输入、计划、报错与版本。不要共享真实个人记录。
