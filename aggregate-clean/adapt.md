# 交付适配与边界

## JSON 原件与输出

原件为对象数组时可用 `"sources":["rows.json","rest.jsonl"]`。数组在文件内部时用 `"sources":[{"path":"data.json","records":"/payload/measurements"}]`，records 是 RFC 6901 指针，键名的 ~、/ 分别写 ~0、~1。数据在 case.json 内同理。按字典选数组，scan 的 json_arrays 只列线索。位置数组或空表加 `"header":["id","reading"]`。各记录须有相同字段，复杂嵌套另写可复跑的展开程序。

- 行号和 probe.row 在 JSON 数组从 1 开始，JSONL 取物理行，分隔表是含表头的起始物理行。来源表另带原生指针 source_pointer、原类型 raw_type 及保留类型的标量 raw_json。量值 null 在表格中留空并保留 json_null 标志，默认待核，与文本空串分别处理。若字典明确 null 为登记缺项，可在量值规则里设 `"null_reason":"未检测"`，按 review_missing 决定是否送核。复核清单的 key、raw_record、clean_record、exact_values、origins 都是 JSON 文本，其他字段可直接读。
- 若 output_contract 把 cleaned_records、cleaned_rows 或 cleaned_table 声明为 array，自动嵌入主表。items.properties 指定列类型时按 number、integer 或含 null 的数值类型生成原生数值和空值。未声明类型的格保留字符串。统计以实际落盘文件为准。多余列在 items.additionalProperties 为 false 时按 properties 投影，主表 CSV 仍保留全部列。任意嵌套结构或强制特殊数组须按工单复核。
- summary 的 duplicate_groups 为同键多行的组数，含冲突。exact_duplicate_groups 为其中整组等价数，merged_groups 为已合并组数，merged 为少掉的行数。review_rows 按成品行去重。field_quality 若明确为对象或数组，按字段输出汇总。工单用词不同，按其定义改导出器。

## 先看实际 output_contract

默认路径按交付根目录解析。table 对应 cleaned.csv，lineage 对应 lineage.csv，review 对应 review.csv，report 对应 quality.md，summary、groups、rules、log 分别对应 summary.json、groups.json、plan.json、run.json，code 对应 code/clean.py。原件副本在 input/，代码可独立复跑。snapshot 中只应包含工单允许交付的文件。若限制原件复制、输出数量或目录，用下面的自定义流程。

默认 `"snapshot":"copy"` 保留逐字节副本。要求所有交付文件均为 UTF-8 且包含其他编码的原件时，若允许原件另存，设顶层 `"snapshot":"external"`。运行只临时复制输入，在 run.json 保留摘要清单。既有交付须执行 `python -B code/clean.py verify . --against ORIGINAL_INPUT`，将 ORIGINAL_INPUT 换为原件目录。只要原件缺失或内容变化就停止。逐格表仍含原串，此选项不提供匿名化。编码字节往返能检验转换的一致性，编码的选择还要对照原件语义。

支持字段名列表、name/type 列表、扁平对象、required_fields、properties 及常见嵌套。会按声明为数组的表、来源或复核记录填入实际数组，单元格类型按前述规则处理。已声明的对象型 summary 载入实际汇总。具体类型、缺失表示、路径与附带证据要求须核对原文。脚本不是完整的 JSON Schema 实现。

- 用 `"paths":{"table":"tables/clean.csv","review":"audit/hold.csv","report":"report.md"}` 指定相对文件名，禁止重叠、绝对路径和父级引用。主表、来源与复核可为 CSV 或 TSV。声明固定路径时会采用实际合同。若另有状态枚举，可用 `"status":{"partial":"待核","complete":"完成"}`，只映射工单认可的状态。数据待核与程序未执行要分清。
- 自定义 result 字段例 `"result":{"bundle":{"data":"$table","audit":"$lineage"},"n":"$stats.output_rows","fields":"$stats.fields","issues":"$review_records","input_files":"$source_files","status":"$status","uncertainty":"$uncertainty"}`。其余常见字段自动填入。可引用上段路径角色、$table_records、$lineage_records、$source_counts、$stats、$case_id 等。不能用空数组抹去未决记录或把复核表映射为主表。若工作要求更复杂，请实际生成并验证专用结果，禁止用原始工单描述冒充处理结果。

当允许额外字段时，程序补齐状态、来源、待核说明与变更依据。change_log、changes、change_records 默认引用保留全部动作的逐格表，声明为数组时嵌入各条记录。工单若只要发生变化的子集，应另建导出器。sources 为字符串数组时列出来源文件，明确要求对象数组时可给出 file、path、source、sha256、rows、input、retained、merged。按原工单核实类型和指代。封闭的 JSON Schema 只交指定键。扁平清单也要求禁止额外字段时，加顶层 `"exact_result":true`，另在报告中列清其余证据。case_id 必须保留。若封闭结构排除这个字段，先确认真正的 result.json 层次。

## 何时直接写适配脚本

1. 适用于中小型、单表头、对齐后列集相同的分隔表，默认每个源格对应一个输出列。键、单位和角色由执行者按原表选择。原始编码错误应从字节检查，严格解码并验证往返。禁止忽略非法字节。对于多层表头、转置、合并格、锚点、异构文档、数据库、Excel 或论文图表，先查原材料，不按文件名猜内容。另写可复跑提取程序，建立“原文件和表页、行列或 JSON 路径、原串、指标、统计量、分量、结果位置”的对应。把该映射接回最终清洗表。若只能看到表的部分区域，标明范围。
2. 遇到平均值 ± 离散度、区间端点、检出限和脚注，先按表注识别各自角色。SD 和 SE 不可互换。受损一侧不能抹掉另一侧。原式与比较符存档，未授权不以端点或零代入。不确定的指数、量纲、换算方向和必填项都列待核。把抽取、修复、业务判定和导出写成可单独重跑的步骤，按实际来源和完整键核对连接基数，防止多表笛卡尔扩张。
3. 若只需使用中间证据，在工作目录运行 `python -B "$S" run plan.json INPUT new-stage --stage`。此命令不生成最终 result.json。对需要专用导出的文件，连同实际适配脚本、环境、规则和命令一并交付。从最终成品重算行数、单位、空值、异常、分母、原始坐标及归并去向。运行 `python -B "$S" contract ORIGINAL_INPUT FINAL_OUTPUT` 只核对入口结构和文件，另按工单逐项验证语义。禁止把工作稿的验证结果当作适配后成品通过。
4. 文件损坏、字段不齐、编码或权限错误时，保留原件和失败位置，改用可写的工作目录和新目标。材料缺失或未决项仅在合同允许时报告部分结果。空表只写表头，空白率无分母。无法说明依据时不得编造记录、填补或宣称完成。
