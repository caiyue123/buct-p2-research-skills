---
name: template-transfer
description: "按指定 PPTX 模板迁移学术报告，或从论文、数据和目标模板新建可编辑汇报。核对原生对象、备注、科学证据、真实导出及逐页例外。"
---

# 学术汇报模板适配

读取实际 case.json、任务说明、工单和所有输入文件。先记下 case_id、交付字段、受众、语言、时长、页数、不可改动项、允许的版式与工具。按合同决定输出名称和位置。原论文及正式勘误优先。示例数据只演示接口。

## 先选路径

- 已有源 PPTX 时选 transfer。确认是否必须逐页保留、是否允许移除模板样例页。保留备注、隐藏属性、页内对象及数据。必要的内容更正须单独授权并留证。
- 只有论文和模板时选 build。按研究问题、方法、主要发现、适用边界编排。为每页写有来源的标题、讲稿和时间，分别核对载荷、分母、条件、图号及单位。正文只放能解释该页主张的图表和文字。禁止整页截图。
- 模板必须保留原生占位符时使用 slots_only 并逐项核实实际绑定。遇到不兼容的占位符需另做适配。没有授权时不可删掉未匹配的内容。

## 最短流程

在可写的工作目录操作。S 为本作品目录，使用实际路径。按[两种最小示例](usage.md)准备 brief.json。先检查模板及源稿，给密集页、公式、图注、长标题和页脚留出空间。禁止把示例 ID 直接套到未知文稿。

```sh
python -B "$S/deck.py" inspect target.pptx template.json
python -B "$S/run.py" plan.json work1 --brief brief.json --export
```

没有 LibreOffice 时去掉 --export。用授权的真实导出器打开 work1/presentation.pptx，导出 work1/presentation.pdf，记录两文件摘要及引擎，再执行 `python -B "$S/run.py" plan.json work1`。若输入、计划、文件变化则重做，禁止用旧 PDF 补齐本次交付。

- 有 pending_pages 时只修补清单中页面，保留其余映射。使用 layout.py 重新规划。内容阶段异常检查 failure.json 和 checkpoint.json，允许时从已核准前缀恢复。
- 逐页打开 PDF 或 PNG，比对可编辑源文件与原材料。检查标题分行、字号、强调色、表格行高、标识、备注、页序、公式、坐标轴和图号。优先换版式和重排，不能靠压小字号、剪掉图注、调换标签或更改科学结论来消除告警。
- 阅读 audit.json、evidence-check.json、fit.json（迁移）、render-check.json。区分已匹配、冲突和需核实。逐条回查论文，尤其检查跨语言、复杂公式、多系列图和衍生统计量。空的告警列表不能代替检查。

## 交付

使用实际 output_contract。按 usage.md 写入工作单要求的 PPTX、真实 PDF 和 result.json。仅在材料、渲染与例外都已复核时确认完成。缺少来源、无法判断或工具故障要分别标记并保留可用部分。内容仍待核对时保留 partial。不要在工作目录外寻找本机测试文件。
