仅有论文与工单时，先从正文引用查全编号表及附注，展开跨行列并保留原始坐标。对照表格和摘要、结果、结论中具体的最高最低、排序、数值和单位。逐项列明冲突位置和两种说法，保留表内证据。按工单核对原报合计与可读分项，注明排除项和差额方向，不能反填。

## 多层表头和混合统计量

遇到多层表头或单格多行，优先用 [table_cells.py](scripts/table_cells.py) 读取表头路径和格内行，接口见 rules.md。先独立确认整条表头路径、脚注和单位，每次运行校验其含义与跨度。保留空行位置。先按任务范围清点物理格数，再按换行清点片段数，两个分母分别核对。不能直接拼接整格文本。若多行标签与结果不等长、维度不同或只有共享信息，保留完整候选和未决关系，禁止猜配。

按原列、分节与表注区分均值、范围、阈值、标准差、标准误和未定义的伴随量。字典须精确匹配缺失码。保留比较符、符号界限和受限端点，阈值不可当成实测值。清点每类标记、明示零、未决项。对声明样本量、频率分母、范围次序、均值是否落在区间内和正文引用的检验结果做交叉检查，记录可比性与舍入条件。保留冲突原值。

长表传入实际适用分量并检查回连，或对稀疏宽表配置 component_layout 显式声明每类统计量应有的数值列，避免将不适用位置计为缺失。工单允许留空的非关键元数据可按适用范围设置 optional_blank，见 rules.md。

## 先分辨符号作用，再转成数字

表头、行名和表注共同决定格子角色。回归表按同一模型配对系数和下一行，保留模型名、物理列号、父标签位置和脚注。先看表注再决定括号表示标准误、t 值还是其他含义。保留系数负号、显著性星号和交互项名称，不反推精确 p 值。区间端点各占独立分量，标注置信水平，缺一侧仍保留另一侧。明报 p 为零时保留显示精度。见 rules.md 的 regression 接口。

科学计数法先检查原始 XML 的上下标，区分数值自身指数、整列倍率和单位幂次。表头倍率只作用一次，覆盖所有同量纲分量，包括区间端点和伴随量。明确倍率与原始表头一起留证。原子百分比、质量百分比及不同归一化基准须分别核对。表头与正文的指数或单位矛盾时分别记录原始写法和差异，不按经验擅改。


## 可选的论文表格适配

只把实际使用的适配工具随离线脚本交付。scripts/table_cells.py 只依赖标准库。先按论文证据填写列路径和类别映射，再在每次执行时用 XML 原件校验。接口接受 ElementTree 节点。

- header_paths(thead, expected) 返回从父列到子列的字符串列表组成的列表。先用 header_paths(thead) 查看并人工核实，随后把批准的路径写入规则作为 expected。用本次读取结果同时当预期会掩盖表头变更。函数检查跨行、跨列、越界和空洞。表体要另查物理位置及合并范围，不能用逻辑列号冒充物理列号。
- lines(td) 按显式 break 和 br 分开，内联文字保留，连续分隔的空片段有独立序号。align(labels, parts, same_axis=True) 仅在有依据、标签齐全且数量相符时同序配对，否则返回未决。物种、计量条件等不同维度不能按长度强行与组别对齐。
- parse(text, kind, codes=字典) 处理一个已单独保存原串、分离脚注的片段，返回字段字典、状态和问题列表。kind 可为 scalar、range、limits、mean_sd、mean_se、unspecified_pair。limits 只适用于已核实的定量限在前、括号内为检出限的数对。范围两端分别存入 lower 和 upper。未知的 ± 保留 other 并复核。mean_se 的 se 不可移入 sd。无依据的变形标记不做前缀替换。
- 单值的数值界限存入 bound，符号放 operator，符号阈值一起保留。范围两端可有各自的 lower_operator 和 upper_operator，导出须说明限定哪一端。表格的分量列并非每行都适用。若使用长表调用核心，只将实际适用的分量送入数值规则，保留到原条目的唯一外键。核对全部分量回连且没有意外新增数值。拆分字典、限定符和空白原因也必须逐条保留。

若采用宽表而每类统计量只允许部分数值列，在 plan.json 顶层可选配 `"component_layout":{"field":"role","basis":"表头明确分量的适用范围","active":{"point":["v"],"interval":["lo","hi"],"absent":[]}}`。role 在 fields 声明，v、lo、hi 在 values 声明。角色必须来自原表定义和已批准的标记，不能按是否成功解析、是否为零倒推。只对确认无任何数字分量的类型使用空列表。未知角色和非空的非适用列会中止。适用列意外空白仍会复核。与 summary_pair 二选一，不能混配。缺失标记的原文、原因和未决项仍须在报告和变更日志保留。

非关键元数据在工单中允许为空，可在对应 fields 项填写 `"optional_blank":{"basis":"无备注时留空"}`。若只在特定范围允许，可加 `"when":{"table":"2"}`，按其他元数据的原串逐项精确匹配。仅原串与规范串都为空才生效，仍保留 optional_blank 事件。主键、指标分组、关联单位、角色、日期和显式空缺失码不适用。不可为了消除提示将尚未解析的值、原始证据或有歧义的样品标签设为可选。

## 独立离散量和表文核对

长表的 values 内可用以下测量规则。宽表直接在标准差或标准误的数值列声明 dispersion。该声明要求倍率为正且无偏移。先按原单位匹配缺失码，再处理负标准差、负标准误。保留原串，结果留空并标记 negative_sd 或 negative_se。与一般越界保留规则分开。单格适配可用 parse(text, "sd") 或 parse(text, "se")，返回格式同 scalar，负值返回 review。将原串和标记传入后续审计，不能把 review 隐去。

```json
{"reading":{"unit":"unit","by":"statistic","target":"µg/kg","units":{"mg/kg":"1000"},
 "rules":{"mean":{},"sd":{"dispersion":"sd"},"se":{"dispersion":"se"}}}}
```

下例在已从原文核实统计量、对象和单位后调用 scripts/table_cells.py。header_scale 只查显式给定的正倍率，包括目标单位自身。仅用于通过量纲审查、没有偏移的单位。遇到未知单位应保留原文、列位和错误依据，暂停受影响的变换与比较，勿自动补倍率。不同分组分别取当次表头单位。独立的单位列仍按核心的每行检查处理。

```python
from table_cells import compare_claim, header_scale
scale = header_scale("mg/kg", {"mg/kg":"1000","µg/kg":"1"})
assert compare_claim("detection", "not_detected", "unknown")[0] == "unresolved"
assert compare_claim("detection", "not_detected", "detected")[0] == "conflict"
assert compare_claim("number", "120", "number", value="120.4",
    statistic="mean", claim_statistic="mean", unit="µg/kg",
    claim_unit="µg/kg", tolerance="0.5")[0] == "consistent"
```

参数依次为判断类型、正文主张和表格证据状态，返回判定和原因。检测类只接受有证据的 detected / not_detected。仅在原文明确报告检出或方法足以证明时给 detected。数值类只对状态 number 的点值比较。先核实统计量名称，转换为相同规范单位，两侧都用十进制字符串。无量纲用 1 表示。tolerance 为目标单位下有原文依据的绝对容差，默认 0，示例按正文取整给半个单位。保留未舍入值和容差依据。缺材料、不可比或仅有界限的数值传入 unknown。未参与比较的格子不可计为一致或冲突。排序还须核对覆盖、并列和缺组。

## 科学计数和回归表

适配器可调用 table_cells.py。decimal_token 对单个数字支持有符号十进制、e/E、乘号搭配明确的 10^指数或 Unicode 上标，返回十进制串。无法确认返回 None。parse 的单值、单列 SD/SE、均值及其伴随量也识别这些格式。先在原单位按字典辨认缺失码。裸连字符、未知千分位和被压平的上标不可猜。送核心前保留原串与位置，读取结果用规范化数字。范围、阈值组合仍须分别核对。

JATS 中遇到单值如 `2.1 × 10<sup>−3</sup>`，用 scientific_cell(td) 读取完整物理格。含其他注号、多行或结构不清返回 None。整列表头有明确的乘十幂时，先核对完整列路径、脚注及量纲，再用 printed_power(th) 读与乘号直接关联的整数上标。它拒绝缺失或多个倍率，不能用单位自身的平方代替倍率。确认表头是印刷乘数还是已对量做变换后才能选择换算方向，规则中应写清所用倍率，禁止重复乘算。

regression(text, role, stars=()) 返回分量字典、状态和问题列表。role 需来自已确认的表头或表注。coefficient 的 stars 只给表注有定义的完整星号序列，未知星级保留并复核。parenthesized_se 和 parenthesized_t 区分标准误和带符号检验统计量。interval 只读方括号、逗号分隔、小数点记数的两个端点，反序保留待核。p_value 按 [0,1] 检查，count 要求非负整数。比较界限单列 operator、bound，不移入点值。括号含义不明时保留原文待核。每行以原始物理列定位，跨行表头要同时保存其逻辑列，不能用逻辑列号回查原格。

```python
from table_cells import decimal_token, regression
assert decimal_token("−2.3e−1") == "-0.23"
assert regression("−0.04 **","coefficient",stars=("**","***"))[0] == {"value":"-0.04","stars":"**"}
assert regression("(−2.4)","parenthesized_t")[0] == {"value":"-2.4"}
assert regression("(−2.4)","parenthesized_se")[1] == "review"
assert regression("[−0.09, ?]","interval")[0] == {"lower":"-0.09"}
assert regression("<0.01","p_value")[0] == {"operator":"<","bound":"0.01"}
```

