# 清洗规则接口 v1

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
- values 的宽表每列直接给规则。长表用 by 指定指标列，rules 按清理后的指标名覆盖同名设置，子字典整项替换。缺规则不输出猜测数值。空串按空缺，显式 missing 优先。小于或大于限值保留原式到证据，不能当作等于限值。明确缺失标记在换算前识别。数值支持十进制、科学计数法与数学负号。decimal_comma、thousands、fullwidth、inline（带单位后缀）需有字典依据才开启。小数逗号和千分位不能混用。
- unit 指独立单位列。target 指规范单位，已匹配目标自动按 1，其他单位必须在 units 中明列因子或 `{"factor":"1.8","offset":"32"}`，即目标值 = 源值 × 因子 + 偏移。固定单位才设置 default_unit。单位别名可通过元数据 map 统一。数值、倍率、界限和哨兵在配置中都用字符串。内联单位与独立单位冲突先留空。多个共享单位列、复合区间、均值±离散度需按原语义先拆列，保留来源映射，不将离散度加温度偏移。空值记录不宣称已完成换算。
- min、max 为目标单位的闭区间边界。越界默认保留并复核，明确规定无效置空才给 range_action 设 null 字符串。若原始单位下也有 QC，先做来源专属检查并保留该层证据。
- key 缺省不去重。duplicates 默认 flag。collapse_identical 仅合并同一完整主键的整组等价负载，数字按十进制等值比，未决异常按原串比较，保留输入顺序第一条和所有来源。冲突组全留。近似匹配仅通过已确认的键标准化发生。需特殊优先级、按字段择优或来源互补时，单独写可审计的裁决规则。
- 自带脚本只接受规整分隔表。字段名、标签、缺失代码用精确字符串，勿用二进制浮点数表达规则常数。不解析未声明的脚注、模糊日期或科学记号变体。更改规则后换新目录重跑并比对摘要。

## 输出索引与复算

cleaned.csv 为 UTF-8 结果，review.csv 为待复核输入行。rows.json 给原值、清洗值、去留及到输出逻辑行的映射，cells.json 给逐测量和变更证据。duplicates.json 给组及保留来源。quality.json 来自重新读取的清洗表和输入动作计数，多个标记可重叠，空表分母返回 null。snapshot 保存逐字节输入，original-plan.json 和 rules.json 分别保存原始和可移植计划。manifest.json 含运行版本、文件 SHA-256 及确定性说明。verify 核对文件并在临时目录重新计算和比对结果，不能替代独立查源。
