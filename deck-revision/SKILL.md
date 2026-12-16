---
name: deck-revision
description: "根据真实论文和汇报工单新建原生 PPTX、修订局部图表和讲稿，保护模板与未授权区域，核对来源并实际导出 PDF。"
---

# 先做一份可核的稿件

读 /input/task.md、case.json、material.json、artifacts/slide-workorder.json 及真实附件。只做工单授权的任务。先看论文原页、图表及限定条件。预算紧张时优先保住实际稿件、导出件和诚实的交付索引。

## 最短操作

对公开七字段工单，进入 /app/work，运行 `python3 /skills/weekly-skill/flow.py init`。查看 job/brief.json、job/inventory.json 和 job/paper1-pages.json。使用 Python 更新已生成的 job/plan.json，保留 bound_inputs。逐页填 claim、sources、seconds 和所需的 notes。秒数合计等于工单总时长。sources 可写为 `[{"page":2,"quote":"物理页里的精确原文短引"}]`，默认第一篇 PDF，其他材料指定 doc 或 file。短引需足以核对主张，引用图表要看标题、行列、单位和脚注。按任务只读下列一段。

- **新建**。按受众组织问题、方法、结果与边界。核对工单指定的母版与版式编号，标题写出主张。正文槽从左到右放一个或多个原生内容，例如 page.story 填 `{"use_layout":[0,3],"title":"可核对的结论","title_pt":24,"panels":[{"kind":"table","rows":[["组","读数"],["A","8 N"]],"reading_style":true,"pt":16},{"kind":"text","text":["解释证据","限定条件"],"pt":18}]}`。编号、槽数和内容须从本次材料确定。正文里保留来源定位。复杂槽位直接填 items。保留页脚和安全区，禁止整页截图。按讲述时间挑出能读清的原图或子图，标明选择范围，保留图例、轴与比较条件。
- **局部编辑**。先定位获准对象、历史值和不变项。填 edits，未改页用 []。文本和表格用 `{"id":4,"old":"原文","new":"更正后"}`，表格另加 cell（零基行列）。完整匹配单位。原生图表单点用 `{"id":3,"point":[0,1],"series_name":"Load","category":"B","old":12,"new":13}`，序号从零起。按真实引用更新单元格和图表缓存，不重建工作簿。检查讲稿、表格、标题与图表的所有关联处。公式、外链和复杂图表须保留原件并按授权单独处理。
- **只改讲稿**。edits 始终留空。仅给获准页写完整 notes。面向新受众解释关键读数与范围，保留历史值和不确定性，口述长度按实际节奏复核。所有可见对象和前后渲染必须不变。

数值表先用 `python3 /skills/weekly-skill/anchors.py /input/paper.pdf 页码 --box 左 上 右 下` 查看候选列（PDF 点坐标，可先不加 --box），对照渲染原页。表头含单位或数值后带单位时，在页计划里用 table_anchor 和 measures 绑定关键格，见[源表核对与复用](usage.md)。复杂表头或合并行不能唯一匹配时改用原页图逐格复核，写明原因和定位。按原文确认比较主体、条件、方向和单位，同一数字不能证明引用了正确列。定性证据不要猜数。对歧义、推断与缺项如实标注。

## 交付与复核

运行 `python3 /skills/weekly-skill/flow.py draft`，会实际生成并导出，比较编辑前后、保存 partial、回读并渲染 run/page-*.png。查看实图、run/evidence-check.json、run/review-queue.json 和 result-draft.json，核对科学主张、可见标签和原生备注、讲解时间、裁切、遮挡及未授权变化。按每页实际所见填 run/review.json 的 visual、source_check 和 preservation，明确处置具体疑点。未核实不得签完稿。

运行 `python3 /skills/weekly-skill/flow.py finish`，finish 已自动回读实际对象和解析后的计划。若需再验，用 `python3 /skills/weekly-skill/verify_result.py /input/case.json /app/output --plan job/run.resolved.json`（按实际运行名替换 run）。不要传入未展开的草案或直接修改输出索引。检查 /app/output 里的 presentation.pptx、presentation.pdf 和 result.json。修正计划后用 --run run2 指定新目录。旧交付存在时新稿在 run2/candidate，确认正确后备份原交付并将三件套一起交付，最后用 verify_result.py 回读。不要丢失可用阶段稿。实际路径、字段、状态不同或命令失败时，依真实合同和[分步方法](usage.md)适配，不能编造要求或默认完成。
