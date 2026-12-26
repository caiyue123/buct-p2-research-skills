# plan.json 速查

普通工单常用 basis（必填，写原件出处）、sources、key、fields（键、分组、单位、标记）、values（量值）。case.json 已正确声明 sources、keys 时可省略对应配置。规则保存为 JSON，倍率和小数写成字符串。

**逐指标长表**可以直接读附表，省去手抄。例中 unit_limits.csv 的表头为 species,unit_to,ceiling，按 species 映射到测量表中规范后的 ion 列。选择明确对应的列，文件名、阈值、空因和授权以实际工单为准。

```json
{
  "basis":"工单 1–3，字典和单位附表",
  "sources":["records.csv"], "key":["site","ion","stat"], "merge":true,
  "compare":["v","u","mark"], "blank_by_reason":true,
  "fields":{"site":{"strip":true},"u":{"map":{"μg":"ug"}},"stat":{"lower":true},"mark":{"review":{"H":"仪器标记，保留待读"}}},
  "values":{"v":{"by":"ion","unit":"u","units":{"mg":1000},
     "role_by":{"stat":{"sd":"sd","se":"se"}},"missing":{"ND":"未检测"},
     "codes":{"ug":{"-999":"登记缺测"}},"min":0,"strip":true,"minus":true}},
  "rule_tables":[{"path":"unit_limits.csv","field":"v","bind":true,
     "rename":{"species":"metric","unit_to":"target_unit","ceiling":"max"}}]
}
```

- `bind:true` 按行生成规则，从附表读取标准列名或 rename 指定的原列→标准列。可绑定 metric、target_unit、min、max、range、role、integer、places、rounding、min_open、max_open、source_unit 配合 scale（可带 pre 和 offset）、missing_code 配合 source_unit 和 missing_reason。与同一指标已写的参数矛盾会停止。未绑定的文字规则要另读。没有此选项时只对照，不自动载入。直接写 `"by":"ion","rules":{"Na":{"target":"ug","max":80}}` 也可以。
- `role_by` 的选择列为规范文本。未匹配时用基础 role（默认 value）。sd、se、error 用基本量倍率绝对值，variance 用其平方，均不平移且负值无效。只有字典明确基本量倍率和对应单位标签时才使用，已给方差专用倍率不要再次平方。条件缺失码先于负值检查。
- 同因登记缺失和同样的结构性不适用均可按含义比较时，用 `"blank_by_reason":true`。此时不适用的离散量不会因相邻值的原单位写法不同而发生冲突。未决坏值仍保留原串比较。质量界限、精确键、双列 checks 和 near 默认看舍入前的规范值。工单若按显示值比较，按需在单个 checks 或 near 写 `"use_display":true`，判重单独用顶层 `compare_rounded`。

先看[可运行的短例](example/plan.json)和[字典模板](example/input/dictionary.csv)。计划为 UTF-8 JSON，键名精确匹配。小数、比例、编号写字符串，常数允许整数，禁止二进制浮点配置。未列出的元数据原样透传，测量列全部放 `values`。例中转换仅在对应工单明示时启用。

**存储解码和质控**。以下均在单个测量列的规则中指定。例中编码名和动作须换成原工单授权的内容。

- 先在规范后的原单位按未换算数值判 `codes`，仅部分指标有此码时放在各自的 rules 子项内。然后 `storage` 解码，再用 `units` 换单位。恒定存储倍率可写 `"storage":"0.01"`。逐行编码可写 `"storage":{"by":"mode","rules":{"raw":1,"x100":"0.01","biased":{"pre":-10,"scale":"1/100"}}}`。以规范后的文本列 mode 选解码式，普通模式也须列出。编码未知留空待核。倍率都指恢复方向，不能同时在 storage 和 units 重复计入。解码可含独立偏移，只有工单明确要求时才对误差分量这样做。逐格表 store_pre、store_scale、store_offset 和 decoded 可反算，分数是精确表示。
- `"invalid_if":{"qc":["FAIL","VOID"]}` 只在规范后的文本质控标记命中时将该格判为无效、留空、复核。多条件须同时成立。此动作优先于登记缺失，仅提示、不作废时改在 fields 的标记列设 review。结构性不适用 `inactive` 先于两者。
- 例如下限违规留空、上限只标记，设 `"min":0,"min_action":"blank","max":"99.5","max_action":"flag"`。min_action 与 max_action 分别优先于通用 range。只对均值和中位数检查上限，可再写 `"max_when":{"stat":["mean","median"]}`。min_when 同理，使用规范后的文本标签。选择条件只限制该侧，避免把估计值的阈值套给离散量。
- JSON 文件路径、数组位置、类型与自定义交付见[适配说明](adapt.md)。非物理条件、分组优先级、从附注取数等规则不能直接表示时保留实际的适配脚本。

## 1　先对齐输入和键

`scan 输入目录 --brief --draft draft.json` 在输入目录外独占新建规则草稿，可省略草稿选项。先看工单清单与警告。列样值只展示出现频率最高的几项，低频符号需回看原表。读取优先级为本次计划逐文件设置、case.json 逐文件声明、全局声明、后缀默认值。字典单独按自身 CSV 或 TSV 读取，默认 UTF-8。

- `basis` 写工单和字典具体位置。若 case.json 提供 sources、keys、numeric、columns，会自动采用文件顺序和键，核对数值列集合与表头。缺省时用 `"sources":["a.csv",{"path":"b.tsv","encoding":"gb18030","rename":{"读数":"v"}}],"key":["id","metric"]`。相对输入目录，默认 UTF-8 可带 BOM，TSV 用 Tab，其他用逗号。可设 delimiter。其他依赖的字典或说明填 `"context":["附注.txt"]`。
- `fields` 处理文本列。示例 `"id":{"strip":true,"fold":"digits","digits":4}` 只折叠全角数字并要求恰好四位。仅允许补前导零时另设 `pad:4`。还可用 `pattern` 做整串 ASCII 正则校验。不要对上标或编号做宽泛 Unicode 兼容转换。
- 文本先 strip、fold、minus，再 upper 或 lower，再 map 精确别名，最后 allowed 枚举和 review。`"qc":{"map":{"核对":"H"},"allowed":["OK","H"],"review":{"H":"核查 v，保留有效量"}}`。非法文本默认留空待核，`"invalid":"keep"` 保留待核。必填列设 required。日期 `"date":"%Y%m%d"` 或格式数组，转 ISO，歧义待核。`"hour":true` 将 H、HH、H:00、HH:00 转 HH:00。
- 带前缀编号可用 `"upper":true,"tail_digits":3` 把 x7 变成 X007。只接受英文字母和末尾数字，不截断过宽编号。`"strip":true,"suffix":"kg","digits":3` 只去一次字典授权的固定后缀再校验三位代码。`"date":["%Y-%m-%d","%d/%m/%Y"]` 明确日月顺序，只有年、月的日期不补日。年内日序按三位 %j 校验。
- 完整键同组全留并复核。工单允许合并时才写 `"merge":true`，整组全列等价才保留第一条。数字按换算后、舍入前的精确值比，空因默认参与比较。若明确空与空等价用 `"blank_equal":true`。只在工单限定比较列时用 `"compare":["v","unit","qc"]`。不完整或非法键隔离，不归并。编号应设文本，明确是数值的键按数值比较。

## 2　每个量按原表语义配置

```json
{
  "basis":"工单与字典的具体位置",
  "sources":["a.csv"], "key":["site","metric"], "merge":true,
  "fields":{"site":{"strip":true},"unit":{"strip":true,"map":{"μg":"µg"}}},
  "format":{"strip":true,"minus":true,"fold":"numeric","power":true},
  "values":{"v":{"by":"metric","unit":"unit","rules":{
    "mass":{"target":"mg","units":{"g":1000,"µg":"0.001"},"min":0,"range":"blank","missing":{"ND":"未检测"}},
    "temperature":{"target":"°C","units":{"K":{"offset":"-273.15"},"°F":{"pre":-32,"scale":"5/9"}}}
  }}}
}
```

- 宽表每列直接在 values 下填规则。长表以规范后的 by 列选择 rules，子项覆盖同名整项。未定义指标留空复核。单位列放 fields。只写 `"n":{"integer":true,"min":0,"range":"blank"}` 即可表示非负整数。format 为各数值列通用选项，局部可覆盖。
- ASCII 十进制和 E 默认允许。按需启用 strip 去外围空白、minus 数学负号、power 显式乘十幂、group 逗号三位分组、comma 小数逗号、parens 去不表示负号的外括号。group 和 comma 互斥。fold 可选 digits（全角数字）、decimal（加小数点）、numeric（再加常用数值符号与 E）、ascii（全角 ASCII）。任何未知字符不得直接删除。
- `"missing":{"—":"登记缺项","ND":"未检测"}` 按规范后的字面标记识别。`"codes":{"mV":{"-999":"仪器码"}}` 按原单位和精确数值识别。已知缺失免核，需核时加 `"review_missing":["仪器码"]`。意外空白、非法值、限值默认空并复核，原串进来源表。结构性不适用用 `"inactive":{"qc":"OUT"},"inactive_literals":["","—"]`，先于编码执行。仅在字典将无标记明确定义为类别时才能使用无量纲 `"levels":{"":0,"*":1,"1":1},"basis":"表注的完整类别表"`。须列全合法类别，不能用来填补读数。
- 换算式为 (原值 + pre) × scale + offset。units 中标量代表 scale，目标单位内置恒等。无单位列的固定来源设 source_unit 和 target。允许数值后缀时加 inline，若分列和后缀冲突则待核。缺数时已知单位仍写目标，未知单位留空，blank_unit 可改 source 或 clear。共享一个单位列的各分量都从原单位读取，要求输出标签一致。SD、SE、绝对误差各设 role 为 sd、se、error，忽略平移，负离散量留空待核。有限小数精确换算。无穷小数需按工单给出 `"places":3,"rounding":"half_up"` 或 half_even，否则待核。
- 目标量纲 min、max 默认闭区间，min_open、max_open 可排除端点。越界保留待核，工单规定剔除该格才设 `"range":"blank"`。若有舍入，单列范围检查用舍入前值。不同统计量不要共用未经确认的边界。
- 舍入使数值改变时，逐格表加 `unrounded` 列保留精确分数。汇总 JSON 的 `zero` 为写出零数，`exact_zero` 为规范量纲下的真实零，`rounded_to_zero` 为非零经舍入变成零的个数。只有工单明确按显示精度归并时才设顶层 `"compare_rounded":true`，在 basis 写出依据。用温度等平移换算时，原单位的零与目标单位的零含义不同。

## 3　关系与验收

以下顶层字段均按需使用。

- 两个量的和与阈值比较时设 `"checks":[{"left":"x","right":"y","scale":-1,"offset":"1.2","op":">","basis":"两量合计超过 1.2"}]`。等价于 x > 1.2 − y。原值均保留，触发时报告显示精确和。

- `"checks":[{"left":"p","op":">","right":"g","scale":"0.01","offset":"0.01","basis":"工单的筛查依据"}]`。比较规范量 p 与 g × scale + offset。任一为空跳过，零正常参与，触发仅标记。可用 >、>=、<、<=，选用 `"when":{"metric":"M"}` 限定范围。若要检查源量纲请单独适配。
- 近似复核用 `"near":{"field":"v","within":["site","metric","unit"],"distance":"0.01","basis":"同指标容差"}`。按块比较绝对差，双向标记，不自动合并。超过一万对需分块。
- `"probes":[{"source":"a.csv","row":2,"field":"v","value":"0","unit":"mg","review":false,"basis":"原始零"}]`。来自独立手算，不写标准答案。row 按含表头的物理起始行，source 默认首文件。review 判断归并后整行，reason 判断源字段的规则码，如 invalid_number、out_of_range、missing:未检测。decision 可以检查 keep、merge、duplicate 或 conflict。替换数据时交付版计划按原行内容重定位检查点，无法唯一定位则撤下并记录。字典和工单变更须从未绑定的新计划开始。
- `rule_notes` 仅写长期有效的规则。`notes` 写当批说明，`limitations` 列明待核问题，三者均为字符串数组。使用交付计划重跑而数据文件变动时，上批说明与未决项转存至 lock.previous_batch。此前的未决项仍提示重新核对。不要把行号、单项数值或计数写进长期规则。
- 脚本检查部分显式字典约束。文本规则只提供有限提示，若提示不适用，回读原文后在 evidence 数组逐条写提示开头的文件、行号、字段和判断依据。不得无依据跳过。文件角色、路径和状态定制见[交付适配](adapt.md)。

### 单独的单位或质控表

若工单的 `unit_rules` 或 `qc_rules` 指向 CSV、TSV 或 JSON，或输入中有同名这些后缀的规则表，将独立比对。按 `field` 定位测量列，长表再按规范后的 `metric` 定位。支持 JSON 对象数组或其 `rules` 数组。CSV 行号含表头，JSON 数组下标从 0 开始。可核对以下显式列。

- `source_unit`、`target_unit` 或 `canonical_unit`，源单位下的数值码 `missing_code`。比例 `scale` 与可选的 `pre`、`offset` 采用前述换算式，比较实际斜率与总平移。
- `min`、`max`、`min_open`、`max_open`、`integer`、`role`、`range`、`places` 与 `rounding` 对照上述计划选项。布尔值为 true 或 false，range 取 flag 或 blank。只比对有定义的非空列，未识别的说明与脚注仍需阅读。

不同表头可在计划中指定 `"rule_tables":[{"path":"逐指标.tsv","field":"value","rename":{"指标":"metric","原单位":"source_unit","标准单位":"target_unit","倍率":"scale"}}]`。没有 field 列且整表仅适用一个测量列时才能指定固定 field。可设 encoding、delimiter。默认仅检查，明确加 bind 后才采用支持的参数。若报告不支持某行，回到原件确认语义和单位，补充映射或逐条记录判断。无法唯一确定时保留疑点。

## 4　拆分复合统计格

只有表注明确规定了分量顺序、分隔符和注记含义，才使用以下顶层 `split` 示例。这里规定左为估计值，右为标准误，末尾中括号是等级。按真实表注改写。pattern 用 Python 整串正则，所有捕获组须有名字且名称为输出字段。无法完整匹配时各分量留空并复核，不会截取一段冒充读数。

```json
{
  "split":{"reading":{
    "basis":"示例表注，估计值 ± 标准误 [等级]",
    "pattern":"(?P<estimate>[^±]*)±(?P<se>[^\\[]*)\\[(?P<grade>[A-Z])\\]",
    "literals":{"ND":{"estimate":"ND","se":"ND","grade":""}}
  }},
  "values":{
    "estimate":{"strip":true,"missing":{"ND":"未检测"}},
    "se":{"strip":true,"role":"se","missing":{"ND":"未检测"}}
  }
}
```

`2.1 ± ? [B]` 可保留 2.1 和 B，标准误待查。整格代码须列出所有去向，再按各字段规则处理。原单元格对应多条 lineage，field、raw 标记原列及整段原文，component 为解析片段，output_field 和 output_value 为主表去向。所有同构数据源需含该原列，case.json 的 columns 须为结果列。多级表头、不规则分量或需给源值新增解释时见 adapt.md。

可选文本列在字典中允许无注记时，`"fields":{"grade":{"empty_meaning":"原表未标等级"}}` 可说明其空白含义。不要把该说明用于必填项或遮盖损坏。报告按保留行统计各类空白，列出受归并影响的计数。整格缺失在多个字段中都可能计入，不应跨字段加总当作独立样本。

## 5　读报告和更新

summary.json 中 fields 的 blank_rate 以全部成品行为分母，applicable_blank_rate 只看适用的行，分母为零时给 null。metrics 同时列出各字段、指标、角色与目标标签组合的源格数、解码、换算、质控作废、越界、待核及成品空白与真零数。事件可重叠，不能相加作为受影响行数。review_categories 按具体原因列出主表行号。复合格分拆后来源格数可少于映射条数，按每个应去的列检查。

在交付目录执行 `python -B code/clean.py verify . --against 原输入目录`。核对输入、计划、代码和实际文件，定位首处差异。附加文件若列在 unverified_extras，须另行验证。若仅重排行，旧检查点按原始行内容定位。每个来源的全部记录及出现次数不变时，按原先已核实的等价组更新首条位置。撤下无法唯一定位的检查点会记入报告，需要重选。新增类别、变更单位或变更工单要重新对照原表，不能用一次复跑代替。

适合能装入内存的汇总表，逐格记录回读采用流式处理。精确十进制输入最多 512 个字符，内部十进制指数绝对值至多 1000。超出支持范围时查阅原件，采用工单专用实现。显示单位、限值和小数位的约定须经人工确认。
