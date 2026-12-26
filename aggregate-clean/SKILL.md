---
name: aggregate-clean
description: "科研数据清洗与处理。按论文汇总表、清洗工单、字段字典和逐指标单位/QC 规则，修复存储及编码问题，交付可复跑的清洗表、问题明细、修改依据与质量报告。Use for cleaning transcribed scientific tables and auditing their provenance."
---

# 从原始转录到可核对的成品

打开实际的 `/input/case.json`、task.md、工单、字典、单位/QC 表、数据和附带的原文表注。先定每行含义、完整键、应交文件、`output_contract` 的原字段类型及枚举。只读原件。已发表汇总行不能当原始样本，不推断总体，不插补任何缺失或无效量，不假定有答案文件。操作必须有材料依据。

## 一次执行

Python 3.10+ 标准库。先查原串、罕见符号的位置及单位组合。按实际路径替换下例。只在工作区建计划，保留原件。

```sh
cd /app/work
S=/skills/weekly-skill/scripts/clean.py
python -X utf8 -B "$S" scan /input --brief --draft plan.json
# 按实际字典填写计划。草稿只抄明示的列，空 basis 会拒绝执行
python -X utf8 -B "$S" run plan.json /input /app/output --verify
```

- 对齐的 CSV/TSV、JSON 记录和 JSONL 可直接运行。长表参考[带存储编码和逐指标阈值的短例](example/series/plan.json)，宽表按列填 `values`。文本字段放 `fields`。指定完整业务键 `key`，流水号通常只定位。在 `compare` 中列出工单要求比较的字段，排除无关来源标记。有授权才设 `"merge":true`，整组等价留首条，冲突全留。同义缺项和相同结构性空白可按原因比较时加 `"blank_by_reason":true`。
- 先在原单位判缺失码，分清真零、未检测、限值与损坏。只有部分指标涉及的 `codes` 写在对应指标的 `rules` 内。`storage` 先解码，`units` 再换算。逐指标用 `by`，附表可用 `rule_tables` 绑定。用 `role_by` 区分 SD、SE 与方差，`max_when` 可限定上限只查均值。只在授权时用 `invalid_if` 作废。阈值、关系和判重默认按精确量，最后舍入。详见[规则速查](rules.md)。
- 从字典和原表手算少量正反例写入 `probes`。同时验值、单位、待核动作和冲突。核对一项实际换算及其反向，不能从输出反填预期。
- 内嵌数组、异构表、特殊格式或不同裁决规则先看[适配说明](adapt.md)。工单优先。无需为了套工具改材料或删字段。若需自行编程，先落盘可确认的主结果、原串到去向和运行脚本，按原合同逐项补齐。不要只留在 work。

默认复核表含键、原串、规范行、精确值、所有来源和多重原因。报告分列同键组、等价组、冲突组、字段与逐指标口径。需要补充表注或批次结论可用 `rule_notes`、`notes`，无需改安装脚本。遇到无法绑定的合同，先用 `--stage` 保住表格和证据，按[适配说明](adapt.md)另交真实成品。

## 验收

在最终位置重读 result.json、主表、复核清单、逐格表和质量报告。逐项核对 case_id、必填字段、数字/数组/对象、真实路径、行收支、字段分母及每项待核理由。复跑一致不保证选对规则。对照字典解决 manual_contract，分别说明材料缺失、无法裁决、运行失败和影响，按合同标状态。修订用新空目录，保留前份证据。不要覆盖原件。

本机从技能根目录执行 `python -B scripts/clean.py run example/plan.json example/input demo --verify`。合成[最小示例](example/plan.json)输入 10 行，输出 9 行、待核 3 行，40 格有来源。原始 −0.999 V 转成 −999 mV 仍是真值。
