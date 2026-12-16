---
name: template-transfer
description: "按指定 PPTX 模板迁移学术报告，或以论文和目标模板新建可编辑汇报。保留原生图表、工作簿与讲稿，按工单复核科学证据、实际渲染和交付清单。"
---

# 学术汇报模板适配

先读完整工单与原始材料，确认受众、语言、时长、页数、版式权限、是否能删除模板样例页、不可改动项、输出目录及字段。以下路径用实际值替换，S 指向本目录。仅在获准后用模板重新生成页面。保持输入只读。先看最长标题、信息最密的一页、页脚与标识在导出中的表现。

## 从工单开始

在同一环境运行下列命令。需要 Python 3.10+、python-pptx、Pillow、lxml、openpyxl、pypdf 或 PyMuPDF，预览 PNG 用 Poppler。自动导出用 LibreOffice。详细依赖和底层接口见 [usage.md](usage.md)。

```sh
python -B "$S/start.py" init input/case.json job --seconds 180
```

按实际时长设置。默认同目录 target.pptx、paper.pdf，有 source.pptx 就迁移。其他路径加 --template、--paper、--source，强制新建用 --build --count N。检查 job/contract.json 和 template.json，未知必填项须按工单另行适配。**只需编辑 job/brief.json 即可生成首稿。** 查看 paper.json 的 PDF 物理页和原文。

- **迁移**。对照 source.json 逐页核对 claim。按原稿保留顺序、正文、备注、隐藏状态、可编辑表格和原生图表。先留空布局选择，由程序自动择版。核实 suggestions.json 里同页从 1 开始的候选后可填 `"refs":[2,3]`。候选来自数字和词语匹配，可能跨行或不相关，须核实上下文和表头。也可直接写原文短引。需要严格匹配占位符时在 brief 顶层设置 slots_only 为 true，逐项核实对象绑定。
- **新建**。每页写 title、body 字符串数组、notes、refs。可写 claim、footer 及一项 visual。按问题、方法、结果和适用边界组织，各页给出具体结论和证据，说明分母、实验条件、指标方向及单位。原生表格示例为 `"visual":{"kind":"table","rows":[["方案","时间 (s)"],["A","8"]],"weights":[2,1]}`。文字配图表时用一句简短导读。首稿采用内容版式和自由正文框，深色底、复杂多栏、严格占位符请用 [显式 items](usage.md)。
- 两种路径均支持 `"refs":[[1,"exact words on physical page 1"]]`。实际填写同一 PDF 里的连续原文。额外文件和行列关系用 sources。不要用数字相同代替主张与来源相符。按实际报告调整逐页秒数，保持总秒数。

## 导出和复核

```sh
python -B "$S/start.py" make job --export
pdftoppm -scale-to 1400 -png job/v1/presentation.pdf job/page
```

先看 job/v1/result-draft.json 的 exceptions、evidence-check.json、fit.json（迁移）、render-check.json。逐页看真实导出图，对照原稿和论文，检查字号层级、行尾、表格、页码、标识、图例和公式。检查讲稿、图表与原文行列的对应关系，特别关注正负号、单位、百分比和百分点。多级表头、跨语言、条件和方向要主动回查。证据状态 match、conflict、review 分别表示局部吻合、冲突、待核。没有告警也需核实。

有问题修正 brief 后重新 make 并加 --rev v2，后续命令也加 --rev v2。若 pending_pages 非空，只补问题页，见 usage.md。无 LibreOffice 时去掉 --export，按 usage.md 用授权导出器配对，执行 `python -B "$S/start.py" inspect job`。无法出图须如实说明。禁止截图替代可编辑对象、回填过期 PDF 或未经许可改写源稿。

## 按实际合同交付

- 审核通过后填写自动生成的 job/v1-review.json。逐页记录事实与视觉复核、剩余限制，保留摘要，核实后才将两项确认改为 true。执行 `python -B "$S/start.py" finish job output --review job/v1-review.json`。
- 尚有冲突或授权不足时使用 `python -B "$S/start.py" finish job output --partial-reason "写清页号、原稿值、证据、影响和待办"`。保持 partial。已看完导出图但仍需保留事实冲突时，可在复核表加 `"status":"partial"`，填写实际视觉复核、逐页记录及 uncertainty 后单独使用 --review。未决项会一并记录在 exceptions。默认清单中的来源为原文件名，需保留路径时在 brief 中把 source_names_only 设为 false。交付只含合同要求的文件，未经复核的普通阶段稿可在复核后原位升级为完全同一稿件的完成版。重做后的新稿另选空目录。
