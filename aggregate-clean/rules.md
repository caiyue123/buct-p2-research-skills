# 清洗规则接口

## 分隔表选项速查

### 换算和复核

- 一次精确换算按 `(原值 + pre_offset) × factor / divisor + offset`。平移项默认 0，除数默认 1。例 `"units":{"X":{"pre_offset":"-2","factor":"3","divisor":"7"},"Y":"0.25"}`。同一单位列可供多个字段使用，各自的换算公式独立，目标和可用源单位集合保持一致。读数可能平移，标准差和标准误必须分别标记 `"dispersion":"sd"` 或 `"dispersion":"se"`，只做倍率变换。其他下限规则按字典设置 min 和 range_action。精确除法不能终止时会停止，需单独实现有依据的精度规则，不能偷换为近似倍率。
- 质控只在两列规范数值均有值时触发，零参与。顶层 `"linear_checks":[{"left":"y","op":">","right":"x","factor":"2","offset":"1","basis":"超出字典的上限时复核 y，保留读数"}]`。每条规则在 y 与 x × factor + offset 的关系为 op 时送复核，op 可用 >、>=、<、<=。基于最终量纲，不填补缺项，不改写质控列。阈值和逐行判定见 evidence/rows.json，报告汇总归并前可比较数、触发数和跳过数。按指标混合量纲的行须先确认公式适用于每行。
- `"source_codes":{"cm":{"1":"not_recorded"}},"known_missing":["not_recorded"]` 仅在源单位为 cm 且数值等于 1 时免核留空。缺失原因不同默认保留两行并标冲突。仅当字典明确授权空与空等价才启用顶层 compare_normalized。近似复核结果同时进入复核表和交付状态，不自动合并。
- 日期元数据可用 `"date_in":"%Y%j"`，要求四位年加三位年内日序，日序从 001 起。只在字典确认 24 小时制整点时为 fields 的相应字段设 `"clock_hour":true`。接受 H、HH、H:00、HH:00，输出 HH:00，其他值留空待核。先按允许范围 normalize 和 map，再执行时刻转换。若还设 allowed，它检查时刻转换前的文本。

以下均按当次字典明确授权后启用，配置键使用英文。脚本不替你解释缺失码、括号含义或统计量。用 delivery.method 字符串数组说明可复用的处理口径。报告统计、冲突组、归并去向和未决清单均动态计算，不要将旧数字写入方法。

- 仅当工单允许全角数字与记数符号时用 `"fullwidth":"numeric"`，字符集为 ０１２３４５６７８９．，＋－ｅＥ＜＞（）。true 仅授权数字和小数点。限值仍保留原式，千分组、括号、乘十幂还要分别明确开启。禁止用测量列 NFKC 代替。
- 用交付的 plan.json 处理同一工单更新版时，脚本按来源和原始行摘要重新定位固定检查点。重复或已改变的原行不套用旧预期，报告披露撤下数量。delivery.notes 和 uncertainty 仅适用于原件，更新后自动撤下，新数据继续逐格独立核验。工单、字典或表头变更须重建计划。新增来源、动态状态或特殊合同不要写入固定文字。

- 同一单位列供多个固定量纲的数值字段使用时，在计划顶层写 `"shared_units":["unit"]`，各 values 项仍分别填 unit、target 和 units。须有相同目标、来源单位集合、单位输出策略，不支持共享时混用 by、内联单位和默认单位。每列均从原单位换算一次。独立单位列支持按指标 by 覆盖且可设别名。
- values 项可设 `"unit_output":"target_or_blank"`，使读数损坏时已知单位仍用目标标签，未知单位留空。默认缺数时保留来源单位。原串始终进逐格证据。仅字典认可的缺失且无需人工复核，写 `"missing":{"NA":"not_measured"},"known_missing":["not_measured"]`。默认所有测量缺失均列复核。
- 质控标记等元数据在 fields 对应项写 `"map":{"待查":"HOLD"},"review_on":{"HOLD":"核实所涉读数"}`，按映射后代码触发复核，数值不受影响。空注记允许时用 `"allowed":["","*"]`。正常数字编码列若要统计真零，归入 values。
- values 项可设 `"inactive_when":{"flag":"ABSENT"},"inactive_literals":["","—"]`，条件按源字段原串判断，先于数字转换和空串 map 生效，遇未授权的实值停止。其他行仍可 map 空串到工单允许的合法数字编码。仅当原注允许去掉外围括号时设 `"parentheses":true`，仅当明确支持乘十幂时设 `"power10":true`，接受显式正负指数、插入符及 Unicode 上标，不推测残缺指数。
- 顶层 `"compare_normalized":true` 仅用于工单明确要求按规范化后整行比较且认可空与空相同。否则未决值按原串保守比较。任一分量冲突整组全留。注意不要用此开关掩盖不同的缺失原因。

## 自动交付

以下示例的 demo.csv 置于输入目录，表路径必须在该目录内。case.json 最小示例为 `{"case_id":"demo","output_contract":{"table":"path","report":"path","lineage":"path","review":"path","status":"string","uncertainty":"array"}}`。执行 `python -B scripts/deliver.py plan.json input new_output`，复核 `python -B scripts/deliver.py --check new_output`。不依赖第三方库，不联网。输入目录中的 task.md、dictionary.* 和 case.json 随快照保留，其他字典文件名写入 delivery.context 数组。

plan 可另设 delivery 对象，均为可选。notes 数组补充按工单写出的使用限制，uncertainty 数组列出未决问题，labels 对象把原因码映射为本工单的复核说明，status 仅在工单规定时指定。默认空值保留规范化后的来源单位，若工单明确要求全列标为目标单位可设 blank_units 为 target，逐格记录另保存原始单位和 target_label_only。字段名在多个来源不同时用各表 rename。自动交付的 source_row 和 output_row 均为含表头的物理起始行。检查点 record 和 evidence 仍使用含表头的逻辑行号。归并后复核原因包括所有来源的问题。

清单自动填入已声明的 table、report、review、lineage、summary、rules、code、log、status、uncertainty 和 case_id。自定义合同可用 `"delivery":{"result":{"files":{"data":"$table","details":"$lineage"},"n":"$stats.output_rows","status":"$status","uncertainty":"$uncertainty"}}`，按实际合同补齐所有字段。$ 表示从上述成品字段或 stats 汇总中取原生值。自定义布局须自行编写、保存导出步骤。检查未解析的结构或合同条款。lineage.csv 包含所有输入字段的原串、输出值及去向。review.csv 每个有问题的保留行一条。

每次换原件先核实字典与适用范围。精确 missing 仅匹配显式 normalize/map 后的字面量，数学负号与 ASCII 负号不同。纯数字紧凑日期须满足固定位宽。条件 optional_blank.when 优先于 allowed 内全局空串。逐指标规则可指定不同的实际单位列，未启用单位列透传。固定量纲和转换表相同时可声明 shared_units，其余情形先拆开并记录映射。只有实际量纲下数值等价的编码才写入 source_codes。不可使用成品倒推独立预期。

## 最小演示

以下为自制演示。在同目录保存 demo.csv 和 plan.json。

```csv
id,metric,reading,unit
 A01,dose,0.0020,g
a01,dose,2,mg
a02,dose,ND,mg
a03,dose,0,mg
```

```json
{
  "basis":"示例字典第1行和工单第2条",
  "tables":[{"path":"demo.csv","id":"table1"}],
  "key":["id","metric"],
  "duplicates":"collapse_identical",
  "fields":{"id":{"normalize":["strip","upper"]},"metric":{},"unit":{"normalize":["strip"]}},
  "values":{"reading":{"unit":"unit","by":"metric","normalize":["strip"],
    "missing":{"ND":"not_detected"},
    "rules":{"dose":{"target":"mg","units":{"g":"1000"},"min":"0","basis":"示例剂量规则"}}}}
}
```

运行 `python -B scripts/clean.py plan.json run` 和 `python -B run/clean.py --verify run`。示意结果为 4 行输入、3 行输出，A01 保留第一行换算值 2.0000 mg，A02 留空且带未检测原因，A03 为真实零。只在允许保留首个等价转录时选上述去重模式。

## 可替换的配置

- tables 为表数组，id 唯一，path 相对计划或绝对，encoding 默认 utf-8-sig，delimiter 默认逗号，rename 是源列名到标准列名的映射。每个逻辑记录从表头算作第 1 条。严格解码，不猜分隔符，字段数不符或表头异常需检查来源。多表列集对齐后才能合并。列集不同可分别执行，按实际关系键和基数约束另写连接，报告匹配与未匹配数量。
- fields 为元数据列，values 为测量列，互斥。未列出的字段透传并列在 unchecked_columns 中。通用操作按序执行 normalize 数组（strip、spaces、NFC、NFKC、upper、lower、casefold）和 map 精确串替换，再识别 missing 字典（字符串到原因编码）。只允许有依据的操作，单位不可随意改大小写。日期 date_in 使用 strptime 格式，输出 ISO，带时区输入保留偏移。allowed 为元数据允许的字符串数组。basis 写规则来源，未写继承全局。
- values 的宽表每列直接给规则。长表用 by 指定指标列，rules 按清理后的指标名覆盖同名设置，子字典整项替换。缺规则不输出猜测数值。空串按空缺，显式 missing 优先。小于或大于限值保留原式到证据，不能当作等于限值。明确缺失标记在换算前识别。默认读取 ASCII 数字、科学计数法与数学负号。fullwidth 为 true 只折叠全角数字和小数点，也可给出获准的全角字符组成的字符串。只在 missing 精确匹配后进入数值折叠。decimal_comma、thousands、fullwidth、inline（带单位后缀）需有字典依据才开启。小数逗号和千分位不能混用。
- unit 指独立单位列。target 指规范单位，已匹配目标自动按 1，其他单位必须在 units 中明列因子或 `{"factor":"1.8","offset":"32"}`，即目标值 = 源值 × 因子 + 偏移。固定单位才设置 default_unit。单位别名可通过元数据 map 统一。数值、倍率、界限和哨兵在配置中都用字符串。内联单位与独立单位冲突先留空。多个共享单位列、复合区间、均值±离散度需按原语义先拆列，保留来源映射，不将离散度加温度偏移。空值记录不宣称已完成换算。
- min、max 为目标单位的闭区间边界。越界默认保留并复核，明确规定无效置空才给 range_action 设 null 字符串。若原始单位下也有 QC，先做来源专属检查并保留该层证据。
- key 缺省不去重。duplicates 默认 flag。collapse_identical 仅合并同一完整主键的整组等价负载，数字按十进制等值比，未决异常按原串比较，保留输入顺序第一条和所有来源。冲突组全留。近似复核与同键去重分开。需特殊优先级、按字段择优或来源互补时，单独写可审计的裁决规则。
- 自带脚本只接受规整分隔表。字段名、标签、缺失代码用精确字符串，勿用二进制浮点数表达规则常数。不解析未声明的脚注、模糊日期或科学记号变体。更改规则后换新目录重跑并比对摘要。

## 易错的单位与汇总表

- 单位列的 map 也适用于已开启 inline 的数值后缀。只认本指标允许的目标或来源单位及其显式别名。例如字典确认为同一单位时配置 `"map":{"ug/L":"µg/L","μg/L":"µg/L"}`。别名不能覆盖已有倍率定义。后缀与单位列归一后仍有冲突则留空。完整数值优先，数字开头的后缀须用空白分隔。无量纲标识 1 不会截断 0.01。
- 可空注记可设 `"allowed":["","*"]`。未标星的单元保留空串，物理空白仍计入 output_empty，不报缺失。该约定不适用于主键、指标、测量、日期和单位。显式 missing 优先。
- 若原表一格明确给出均值与标准差，在顶层加入 `"summary_pair":{"mean":"avg","sd":"spread","nd_reason":"not_detected","basis":"表注对两个量的定义"}`。avg 和 spread 换成实际测量列名。两列要用相同的指标划分和目标单位，各有自己的单位列。相同来源单位的倍率绝对值必须一致。标准差倍率为正、偏移为零。负标准差应按工单核实，未经处理的负标准差会中止交付。
- 整格未检出时，两列均在 missing 中把原码映射为 nd_reason 指定的原因。只有两个分量都匹配此原因才计一次未检出。其他双空、单侧可读和双侧可读分别计数。pairs.csv 逐行追踪到来源。冲突的多个版本分别计数，不能当作独立样本。每次仅支持一对均值与标准差。
- 只有原文明确某类记录不附标准差时，在 summary_pair 内增设 `"no_sd_when":{"field":"status","equals":"total","basis":"合计列只列主值"}`。field 取已声明的非单位元数据列。条件成立且 SD 是空白时记录 not_applicable，按主值是否有效分别计入 no_sd_expected 和 no_sd_value_missing。非空 SD 会中止，须查原文。不能仅凭空白或指标含 Total 推定不适用。
- 适配器可复制 scripts/summary_cells.py 随成品交付。split_pair(text, nd=("ND",), scalar=False) 输入去掉上标后的原串，返回主值串、SD 串、状态和问题列表。仅支持十进制和明确的 ±。ND 需有表注，传入引擎前给两列恢复原码。仅在确认只报标量合计时传 scalar=True。保留原格，负 SD 或不可读的分量留空，另一侧可读则保留并标记复核。mass_ratio_factor(source, target) 核对质量比倍率，如 mg/100 g 到 mg/kg，FW 与 DW 不可互换。单位必须由当前来源明确给出，无法确认则保留证据待核。

## 输出索引与复算

cleaned.csv 为 UTF-8 结果，review.csv 为待复核输入行。rows.json 给原值、清洗值、去留及到输出逻辑行的映射，cells.json 给逐测量和变更证据。duplicates.json 给组及保留来源。quality.json 来自重新读取的清洗表和输入动作计数，多个标记可重叠，空表分母返回 null。snapshot 保存逐字节输入，original-plan.json 和 rules.json 分别保存原始和可移植计划。manifest.json 含运行版本、文件 SHA-256 及确定性说明。verify 核对文件并在临时目录重新计算和比对结果，不能替代独立查源。

若 result.json 的顶层 table 和 report 分别指向原样交付的表和报告，先用 --verify 复算原目录，再核对最终路径实际内容。下例须按合同替换字段，可重复 --match。

```sh
python -B /skills/weekly-skill/verify_result.py /input/case.json /app/output --manifest /app/work/run1/manifest.json --match table=cleaned.csv --match report=quality.md
```

仅比较明确绑定的文件。不要用交付副本重新生成校验清单。格式变化的文件必须另做逐格核对。无 --match 的入口检查只验证结构、文件与常见类型，无法证明数值正确。

## 单位限定、独立预期和近似复核

以下是可合并入顶层的示例片段。假设字典 D1 仅把原始 mV 下的 −999 及其数值等价写法视作缺失。表 s 的逻辑记录 2 为 −999 µV，记录 3 为 −999 mV，首行是表头。检查点按原表定位，即使同一条记录随后被折叠也会回查它指向的最终值。

```json
{
  "values":{"reading":{"unit":"unit","target":"mV","inline":true,
    "units":{"V":"1000","µV":"0.001"},"missing":{"ND":"not_detected"},
    "source_codes":{"mV":{"-999":"sentinel"}}}},
  "checkpoints":[
    {"source":"s","record":2,"field":"reading","expected":"-0.999","unit":"mV","basis":"D1 另一量纲前缀"},
    {"source":"s","record":3,"field":"reading","expected":"","reason":"missing:sentinel","basis":"D1 原单位码"}
  ],
  "near_review":{"field":"reading","within":["site","unit"],"absolute":"0.01","basis":"D1 同站点容差，单位 mV"}
}
```

- missing 继续按标准化后的字面值匹配。source_codes 是可选的原始量纲数值比较，解析后换算前执行。若只允许固定字符串，不得扩大等价范围。避免同时使用数值 map、全局同码 missing 和分单位规则。不同仪器字典不同，应分批处理或先生成有明确出处的指标键。单位别名按元数据列明确映射，内联单位要在转换规则中列出。
- near_review 使用清洗后的绝对差，按 within 的完整相同值分块，长表须带指标，单位列存在时也必须带上。单次只查一个测量列，不能对不同精度的指标共用一个未经认可的容差。跳过缺失和该字段有未决问题的项。超过一万对暂停，收窄分块。候选不会自动合并。
- profiles.csv 按来源、列、指标与原单位计数。quality.md 按结果行汇总。检查点可核对原始依据对应的预期值、原因与单位。未提供检查点时看不到独立依据。遇到冲突、未知单位、未知指标、异常值、截尾或非法日期，先查 review.csv 与 cells.json。提交前必须有本次成功的 manifest.json 并完成 verify。

## 单位来源与复核计数的可复现实验

以下为另一组自制示例。将两段分别存为 raw.csv 和 plan.json，按上方命令运行到新目录。示例工单允许带单位的数值和分列数值，按完整 id 合并等价项，超过 1000 mg 仅标记，未授权全角转换。

```csv
id,v,u
A,1 g,
A,1000,mg
B,1001,mg
C,12,mg
C,13,mg
D,１２,mg
E,0,mg
```

```json
{
  "basis":"示例工单 D7，内联单位与单位列等价，普通半角数字，超过 1000 mg 仅标记",
  "tables":[{"id":"p","path":"raw.csv"}],
  "key":["id"],"duplicates":"collapse_identical",
  "fields":{"id":{},"u":{}},
  "values":{"v":{"unit":"u","target":"mg","inline":true,"units":{"g":"1000"},"max":"1000"}}
}
```

示例应输出 A、B、C、C、D、E 共 6 行。A 记 1000 mg，原单位列的空白保留在证据中，unit_from_inline 记录后缀 g 的来源。B 和两行 C 待复核。D 读数留空，在字典另行授权 fullwidth 后才读为 12。E 保留零。若将 duplicates 改为 flag，A 的两行都保留并标记。内联后缀和非空单位列冲突时不猜单位，原串保留在 cells.json。

quality.json 中 output_numeric 是该列实际非空数值数，numeric_on_review_rows 是其中所在行带复核标记的数值数。其余列的问题也可能触发标记。review_output_rows 按实际保留行去重计数。近似候选由 near-review.json 单独报告。零值与复核标记可能重叠，均不另加到总数。
