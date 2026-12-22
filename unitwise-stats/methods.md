# 方法、字段与可复算示例

## 一次完整的练习

Python 3.10+，建议 NumPy ≥1.24、SciPy ≥1.11、Matplotlib ≥3.7 及其 Pillow 依赖。SQLite、CSV 为标准库。先在现有环境检查，缺包时仅在允许的独立环境按需安装。无需外部服务。本目录演示，建立 in/trial.csv，示例值如下。

~~~csv
id,arm,load
A1,A,6
A2,A,7
A3,A,8
B1,B,8
B2,B,10
B3,B,12
~~~

复制 SKILL.md 的 JSON 例为 plan.json。运行 `python -B study.py plan.json in out`。示意结果为 counts [3,3]、difference 3 N，普通区间跨零，尚不能排除总体均值差为零。再运行 `python -B out/run.py in out2`，用 `python -B verify.py out2 in` 核对。无 case.json 时使用输入文件名作本地标识。正式运行必读实际 case.json。示例不得当作正式答案。

## 取数

`input` 是源文件，`basis` 写字典或工单定位，`design` 是设计说明，推断需 `independence_basis`。使用 UTF-8 CSV，支持 encoding、delimiter。SQLite 示例为 `"sql":"SELECT rid, id, arm, y FROM obs WHERE batch = ? ORDER BY rid","params":[2]`。标识符按原文本匹配，显式列出字段并为重名列起别名，核对单位和真实类型。

- key 接受列名或复合键数组。无键不自动去重。重复键默认停止，只有明确准许后才选 collapse_exact。同键内容冲突须回查。unit_id 是独立对象列，技术读数先按对象、组别与指标求有效均值时需 key、replicates 为 mean、replicate_basis。配对的 unit_id 默认等于 pair。不同组共用编号若实际指不同对象，先按字典构造唯一标识。不能直接跨组独立检验同一对象。
- `"missing":{"y":["NA","未检出"]},"numeric_missing":{"y":[-99]}` 分别按文本或数值等值比较。空白和数据库空值缺失，零保留。number_format 默认 scientific，decimal 拒绝文本科学记数法。只有获准排除范围外数值才用 `"bounds":{"y":[0,null]}`。组内至少 4 个值时标记超出 Q1−1.5 IQR 至 Q3+1.5 IQR 的记录供查，不自动删除。
- 备份副本不能追加到分析样本。`"mirror":"backup.csv"` 比对同名列和完整键，可改为 `{"input":"copy.csv","columns":["id","arm","y"],"numeric":["y"]}`。多表查询显式 JOIN 须提供独立总体核对，如 `"population":{"sql":"SELECT rid FROM roster","key":["rid"],"basis":"登记全集"}`。要求参照和当前查询的非空键集合、重数均相同。错误的参照、隐藏在视图内的关联和语义错误仍需人工判断。查询用只读连接，需一致快照。
- 计划范围是一个主数据源。需单位换算、复杂宽长表变换、多个分析、特殊排除时，在独立复跑入口先转换并记录原值、公式和键映射，或分计划运行后统一按工单交付。工作目录和交付目录分开。允许额外规则时才补充探索分析。

## 常用映射

下表省略 `$` 前缀。如 `"$groups.0.n"`、`"$items.*.groups.0.n"`。对象、嵌套数组与数值保留 JSON 类型。所有路径相对 facts.json，缺少键会报错。普通字符串为常量，复核会提示。附加字段受限时只选目标字段，证据单列文件。文件名通过 `$figure`、`$report`、`$code` 取得，图失败时 figure 为空值。

| 情形 | 取值 |
|---|---|
| 通用 | status、source、changes、evidence、conclusion、versions。source.mirror 为逐键比对结果 |
| 单项描述 | n 独立单位数，n_input 原始行数，contributing 贡献读数、excluded 未入组行、collapsed_readings 合并减少行、iqr_flags 待核行、flow 分组去向。groups.*.n、mean、sd、median、q1、q3、min、max、iqr、skewness、shapiro_p，顺序由字符串 order 指定 |
| 两组 | estimate、ci 或 ci.0 与 ci.1、df、t、se、p、standardized、reading_delta（声明技术均值时）、leave_one（可估时） |
| 配对 | n 和 pairs.complete 均为完整对数。pairs.total 是两侧原始编号并集。pairs.gaps 每个失伴 ID 与原因。groups.*.mean 为完整对两条件均值 |
| 工程阈值 | `"practical_difference":{"absolute":1.5,"direction":"increase","basis":"预定阈值"}`。用 target_met。increase 要求区间下限严格超过正阈值，decrease 要求上限严格低于负阈值，absolute 满足任一。只比较预定阈值，未做等效性检验 |
| 全体范围 | `"roster_range":[0,100],"range_basis":"该名册的每侧单位均值物理限值"`。用 roster.bounds。必须有 unit_id，目标为数据中出现的全体独立对象，已知侧固定，只对缺侧取极端值。完全未登记者不在内。不能凭样本极差设定 |
| 多指标 | `"outcomes":{"load":"N","depth":"mm"},"family_basis":"预定两个终点"`，删掉 y、unit。仅限两组均值或 describe。items.*.estimate、items.*.p、items.*.ci.0、items.*.holm_p、items.*.simultaneous_ci、items.*.reject，items.0.reading_delta 等。intersection.n、intersection.estimate 为要求所有终点都有值时的敏感性描述 |
| 单因素 | F、df（两自由度）、p、eta2。`"contrasts":[["B","A"],["C","A"]]` 默认全对，用 `"pairwise":false` 关闭。comparisons.0.estimate、comparisons.0.simultaneous_ci、comparisons.0.holm_p。kruskal 为 H、df、p 与 estimate |
| 关联 | estimate、ci、p，groups.*.association 是分组描述性系数，groups.*.n 为对数，groups.*.y_n 与 groups.*.y_mean 为单列。pearson 多组另有 decomposition.centered_r、within、between 和 total。linear 为斜率，另给 intercept、r2、se、t 与影响点诊断 |

多指标报告支持 `"names":{"load":"载荷","depth":"深度"}`。同组同一批纳入对象中，若读数数目不同，计算每个对象从 1/n 改成其有效读数占比后，权重变化乘以该对象相对本组均值的偏离。第二组贡献取负。所有贡献之和等于读数等权差减对象等权差。weight_driver 记绝对贡献最大的对象及权重。每一项见 audit.json。仅说明算术敏感性，不作因果归因。

## 何时需要补查

对镜像先按键检查原始记录。若报 mirror mismatch，先核对复本是不是同一次导出，再检查前导零、单位、文本缺失码、SQL NULL 与空白。用 `missing` 按变量声明文字缺失，用 `numeric_missing` 声明同值的数值写法。文字代码需有依据，不能通过忽略冲突行或把任意差异改记缺失来强行匹配。只把缺失码写在 basis 或 design 中不会改变解析。每次换数据或换代码后重新运行核对。

配对报告以 difference_profile 记录配对差的样本标准差、中位数、四分位数及 flag_ids，名册中只测单侧的值在 pairs.sides。两组使用技术读数均值时，equal_weights 为真表示每一组内各对象的有效读数数目相同，组间可不同。权重相同或没有严格反转时仍给出对照值。

## 复核交付

- 默认生成 report.md、figure.png、result.json、facts.json、plan.json、run.py 和 code 子目录。多项两组比较另写 details.md。无需图则关闭 figure。case_id 从 case.json 原样带入。fields 可包括 `"status":"$status","summary":"$conclusion","report":"$report","figure":"$figure","evidence":"$evidence","changes":"$changes","source":"$source","code":"$code"`，只按工单允许的结构交付。检查区间和其他不确定性字段是否已经绑定。
- snapshot.json 保存查询或读取时的原值与行序。records.csv 逐终点逐原行记载状态、组、对象编号和贡献去向。analysis.csv 是最终分析值与原行编号。audit.json 保存可用单侧、技术重复、异常、单列纳入和权重明细。IQR 标记为代表行号，完整原行号见分析表。重复测量先按对象聚合再标记。
- verification.json 回读结果、校验工单字段、计算主要统计量并比对文件摘要。complete 表示执行完成，partial 表示有不可估结果或图未完成。二者均可能需要人工查 verification.json 的 manual_review。读取失败、查询矛盾、映射错误或无权决定的处理方式会保留 failure.json，核对 phase 和 error 后用原始输入另建目录重跑。命令行参数错误、目录非空及计划本身无法解析时，直接看终端报错。
- 新增文件或手改报告后须在复跑程序中记录相同操作，并比对生成的最终版本。manifest.json 用于发现交付后发生的变化，不能证明作者的解释正确。不要仅修改摘要跳过检查。版本迁移时把所有模块放在同一目录，旧配置在小样本上重跑并核对缺失值、顺序和三处交付（结构化结果、报告、图）。

## 推断边界

- 默认 alpha 0.05，均值与关联检验均为双侧。先根据估计目标和设计定方法，检查分布、异常、独立性。Shapiro–Wilk 限 3–5000 个有变异值，配对看差，回归看残差。Levene 以中位数为中心。诊断不能证明独立性或自动决定换方法。重复、聚类、加权、非随机缺失或时间趋势可能使推断失真。
- welch 为独立两样本，paired 为两条件长表配对，student 与 anova 需 equal_variance_basis。配对不全只在预定允许时给 `"incomplete_pairs":"complete_only","pair_exclusion_basis":"依据"`。置信区间对应原始差，标准化 d 用组内合并 SD，配对 dz 用差值 SD，仅作描述。均值比较若无可估方差，保留描述与不可估原因。
- welch_anova 不合并组内方差，anova 为经典等方差模型。η² 用组间与总平方和比，作描述。两两均用 Welch，Holm 控制整族错误率，Bonferroni 区间按 1−α/m。预定 m 包含不可估项。不同判定需分开说明。kruskal 用秩比较分布，未做事后检验。特定交互、其他校正、秩事后比较或效应量的特殊区间需另算。
- pearson 用 Fisher z 近似区间，独立观测及双变量分布条件须核实。至少 3 对且有变异才给描述，至少 4 对才给相关推断。合并与各组中心化 r 回答不同问题。linear 仅一元带截距最小二乘，经典 t 区间。spearman 用平均秩，默认渐近 p。小样本优先核查可交换性，有依据的单组可加 `"p_method":"exact","permutation_basis":"理由"`（≤9 对）或 monte_carlo（默认 permutations 为 9999，分子分母加一）。按绝对 ρ 计双尾。成对百分位自助区间用 2000 次，至少 1800 次有效，seed 默认 417，仅供探索。
- 有重复采集或可疑簇时，可在不分层且不用逐行置换的 Pearson 或 Spearman 计划中加入 `"cluster_by":["site","lot"],"cluster_basis":"站点与批号共同标识一批"`。簇键逐列剥离首尾空格后按文本比较，不接受缺失。簇间独立且可交换时，抽取相同数目的完整簇，保留原始行权重，重算相关及并列秩。cluster.n、cluster.ci、cluster.valid 为簇数、百分位区间与有效次数。少于 20 簇或 2000 次中少于 1800 次有效时暂不提供区间。这是本流程的保护阈值，不能保证覆盖率。未给簇键不自动猜分组。若需正式聚类推断、层次模型或按簇等权的效应，按工单另算。
- 适合中小型静态科研表。原始查询快照与样本表保存在输出，按数据使用权限管理。制图默认开启，工单无需图时可用 `"figure":false`。缺中文字库时用 `"labels":{"列名":"English name","组名":"Group A"}` 提供对应显示名。报告的 title 可用研究问题，勿把预判结论写进标题。
- 复算校验用分析值与部分源值重算，不能证明选列、设计、单位、缺失规则或自由文字正确。对复杂 JSON Schema 和自然语言约束按 verification.json 提示检查。未支持的类别、单侧、专门回归或多层设计按工单另写代码，不以本脚本限制改题。
