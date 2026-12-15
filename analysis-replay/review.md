# 没有可信历史清单时的科研复核

## 先拆分三个问题

1. 哪些资料可作为设计依据？优先使用工单、实验记录和分配表。标出处理分配在哪一级、每个单位多少次读数、重复是否等权、配对靠什么、哪些检验属于同一家族。工单缺失时，不凭数据行数推定随机化层级。
2. 旧记录与旧程序是否相符？区分当时的原始数据和本次修订。先检查旧代码、运行范围和副作用。只对已确认可运行的代码做隔离复现，否则用可检查的独立表达式复现或标记未知。固定输入快照与依赖版本，记录差异字段及误差容限。
3. 旧方法是否符合实验设计？从原始记录另算一次，比较分析单位、匹配键、分母、差值方向、标准误、自由度、区间、校正与结论。错误配对可能不影响均值差，仍会改变标准误。记录与程序一致也可能同时有错。没有可信证明时，只说明差异与证据范围，不断言篡改、责任人或历史原因。历史审计只对历史数据做一次，当前数据修订单独解释。

调用 `design_review.check_claim(recorded, replayed, reference, fields=[...])` 获取三种两两比较。缺字段、未复现和文本舍入须区分。置信界和很小的 p 值用足够精度，不要用统一的过大绝对容差掩盖差异。

## 从读数到推断

按任务字典核对冲突与重传，再筛选有效记录并统一单位。每个被剔除的层级保留键和原因。以下示例假定片内读数先平均，片等权形成独立批次终点。每级键和最低数量按真实工单替换。若数据没有嵌套层级，跳过多余聚合。不要把同一批次的多个读数当成独立重复。

```python
from design_review import collapse, align, holm
from contrasts import compare
sheets, short1, duplicates = collapse(rows, keys=["batch","arm","sheet"],
    value="y", minimum=2, identity=["batch","arm","sheet","rep"])
lots, short2, _ = collapse(sheets, keys=["batch","arm"], value="y")
a,b,lost = align(lots, unit=["batch"], condition="arm", value="y",
    order=["new","ref"], design="independent")
r = compare(a,b,paired=False)
```

完整配对须有工单依据，按全键使用 `design="paired", incomplete="complete"` 并传 `paired=True`。align 返回的键为元组，序列化要显式保留各字段。聚合后无任何合格行的样本需从独立清单核对，不能从有效表反推。嵌套模型、交叉随机效应、加权、缺失机制和因果设计需另行分析。

若工单指定 Holm，使用 `holm({名称: 原始p})` 输入预先定义的整组检验。任何一个终点修订后重排整个家族。分开解释单项区间、多重校正和实际差异标准。不得把单项区间说成同时置信区间，也不要将未拒绝解释为等效。

## 精确判断更正影响

若约定“绝对差不超过阈值视为相同”，从原始十进制文本分开重建前、后两张终点表。每一层 `collapse` 都传 `exact=True`，中间结果为精确分数。二进制浮点数相减、手工加宽阈值或先四舍五入都可能误分类。下例为按设备取完整对，两次输入均已独立做完质控。

```python
from design_review import collapse, changed_endpoints
def endpoints(rows):
    return collapse(rows, keys=["site","sensor","arm"], value="y", exact=True)[0]
changed = changed_endpoints(endpoints(old_rows), endpoints(new_rows),
    unit=["site","sensor"], condition="arm", value="y",
    complete=["new","ref"], atol="1e-10")
```

独立组省略 `complete`。输出为元组键集合，成员或组别变更也计入。输入数字可用原文、整数、Decimal 或 Fraction。浮点输入须回查源表。按工单检查没改值的更正行、抵消、刚好等于阈值和阈值两侧。必要时把终点另转浮点数用于推断或输出，不将差异清单直接当作图表复用凭据。

## 给下一位接手者

保存原件与脚本摘要、输入版本、完整命令、独立单位表、丢失配对、历史差异和当前结论。明确哪些文件可独立验证，哪些只能重建。[交接工具](handoff.md) 可在独立重建以后开始记录可信的本地缓存。无凭据旧件不能仅凭自己算出的摘要参与复用。移动工作目录后检查同一任务能否在新路径重试。只有成功完成、输入兼容且摘要一致的步骤才能复用，切勿把未完成稿当作已交付。
