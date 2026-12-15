---
name: template-transfer
description: "把学术汇报迁入实际 PPTX 模板，保留可编辑图表、公式、备注与图片裁切，逐页检查母版、证据和 PDF。用于整册换模板、版式重排、跨画幅迁移。"
---

# 学术演示稿模板适配

## 先确认约束

1. 读取实际 `/input/case.json`、任务说明、工单、材料和模板。记录 case_id、输出合同、受众、语言、时长、页数、必留内容、禁止修改项、可用工具。原始论文、原图表和正式勘误优先。不能按材料标签推断科学事实。
2. 在 `/app/work` 运行[操作说明](usage.md)。对已有稿使用 transfer，分别 inspect 源稿和目标模板，区分标题、正文、图表、备注、公式、组合、隐藏页和页脚。先确认模板样例页是否允许移除。仅在无起始稿且允许重新组织材料时使用 build。已有稿页数与工单冲突时先按授权范围处理。
3. 按研究问题、方法、关键发现和局限列出页序。每页给出一个有依据的主张、图表或章节定位、原文短引、讲解秒数、必要显示文字和修改原因。讲稿保留样本、条件、单位及不确定性。原稿迁移保持备注原文。正文、图表、讲稿相互矛盾时回查原始材料，单独记录不能判断的项。

## 执行顺序

在工作目录设置 `S=/skills/weekly-skill`，用实际文件路径替换示例。源对象 ID、版式与占位符 idx 由 inspect 取得，不能套用示例编号。

```sh
python -B "$S/deck.py" inspect target.pptx template.json
python -B "$S/deck.py" inspect source.pptx original.json
python -B "$S/layout.py" brief.json plan.json
python -B "$S/deck.py" make plan.json run1
python -B "$S/proof.py" plan.json run1 --export
```

- 手工写全 map 和 layout 时可跳过 layout.py。自动匹配按版式类型、槽位、顺序、面积和相交筛选。先核对最密页、最长标题、多图页及保留区。标题正文优先继承主题，缺槽位可换版式或提供明确的英寸框。长标题先改分行、段间距和版式，禁止靠压到不可读或改写数据来挤进框内。
- `make` 要求新目录。图表和表格保持原生，图片保留原裁切和显示框比例，组合保留子对象。对原生公式同时核对数学节点和导出画面。源稿出现不支持的对象时，读 failure.json，修正映射或按权限补适配器。已有合格前缀时可运行 `python -B "$S/deck.py" make corrected.json run2 --resume run1`。输入或已完成页变更时从头重建。留存实际部分成果和失败页，不把 partial.pptx 当作全稿。
- 检查 audit.json、evidence-check.json、package-check.json。来源短引命中仅表示能定位。核对图号、组别、轴、图注、表格、有效位数、修正前后的值和讲稿。检查 pacing 的粗估，按受众试讲。发生 conflict 或未覆盖的复杂公式、工作簿、单位、数字时查原件。
- 使用真实导出器。缺少 LibreOffice 时用允许的其他引擎导出到 run1/presentation.pdf 后运行 proof.py，省略 --export。核对 fit.json 与 render-check.json，逐页看实际 PDF 或 PNG。重点检查页脚和标识是否被盖住、跨栏溢出、图表标签、字体替换、裁切与公式。标题/图表位置及 PDF 矩形覆盖提示需要结合实际画面判断。每次修正都重建、重导和复核。

## 交付

在预算内尽早保留可恢复结果。将最新可编辑文件、真实预览和结果清单按当次合同放到 `/app/output`。result-draft.json 默认为 partial，仅作字段来源。按原合同写 result.json，保留真实 case_id、状态、证据、逐页改动与例外。若原合同允许，保留主文件与导出件摘要。没有检查的项目要标明。完成后运行以下命令，并核对未自动覆盖的约束和文件内容。

```sh
python -B "$S/verify_result.py" /input/case.json /app/output
```

缺材料、无法判断、运行失败分别说明。不要提交预制答案、替换原数据或编造评测成绩。
