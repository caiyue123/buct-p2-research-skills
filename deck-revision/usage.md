# 操作示例

Python 3.10+，python-pptx 1.0.2、Pillow、lxml、openpyxl 3.1、pypdf 或 PyMuPDF。PDF 核查使用 Poppler 的 pdftotext、pdftoppm。优先使用实际环境已安装的工具，不依赖联网。以下为本地示意，路径与字段必须按本次合同替换。

## 从模板新建

在 /app/work 下准备 plan.json。示例假定研究记录 log.txt 含短句“每种薄膜各测一次。”，实际模板的母版 0、版式 1 含标题槽 0 和正文槽 1。

```json
{"case_id":"example","mode":"build","template":"/input/artifacts/target-template.pptx","count":1,"seconds":15,"audience":"组会","pages":[{"claim":"每种薄膜只有一个读数","sources":[{"file":"log.txt","page":1,"quote":"每种薄膜各测一次。"}],"seconds":15,"layout":1,"items":[{"kind":"text","slot":0,"text":"一次读数不能估计组内变异"},{"kind":"text","slot":1,"text":["每种薄膜各测一次。","下一步需制备独立样片。"]}],"must_show":["组内变异"],"notes":"先说明每种薄膜都只测了一次。我们可以比较两个样片的读数，暂时无法判断能否推广到其他样片。"}]}
```

```sh
cd /app/work
S=/skills/weekly-skill
python -B "$S/deck.py" inspect /input/artifacts/target-template.pptx layouts.json
python -B "$S/deck.py" make plan.json run1
python -B "$S/proof.py" plan.json run1 --export
pdftoppm -scale-to 1300 -png run1/presentation.pdf run1/page
```

示意结果为一页带讲稿的原生 presentation.pptx、实际 presentation.pdf 和逐页 result-draft.json。make 要求全新目录。--export 使用 LibreOffice，其他渲染器先自行导出同名文件，再运行 proof 时省略 --export。

- 计划中的路径相对计划文件或用绝对路径。每页必填 claim、sources、seconds。秒数为正整数，合计等于总时长。用 deck.py extract paper.pdf pages.json 读取物理页。文本文件按第 1 页定位。扫描件按权限 OCR 后核对原图，保留摘录、原页与坐标，不虚构引文。
- layout、master 从 0 开始。slot 是实际占位符 idx。也可用英寸 box 数组指定 x、y、宽、高。文本可传段落列表，模板允许时可设 pt、bold、align、color。对有意叠放的对象，经确认可在该页 allow_overlap 列出 ID 对。
- 表格使用 `{"kind":"table","slot":1,"rows":[["组","电压"],["J","48 mV"]]}`。图表使用 `{"kind":"chart","slot":1,"chart":"column","categories":["J","K"],"series":[["Voltage",[48,61]]],"unit":"Voltage (mV)","labels":true}`。支持 bar、column、line。模板允许时可选 reading_style。若模板要求保留特殊占位符 XML 或复杂图表，另行适配。
- 图片使用 `{"kind":"image","slot":1,"file":"panel.png"}`。引用 PDF 原图可改用 paper_figure，补 file、page、figure_id、condition、clip_pt 和 retain（必须可提取的标签字符串数组）。clip_pt 为从页面左上角起算的 x、y、宽、高，单位为点。页级引文必须定位到同份文件同一物理页。标签位于位图时应人工核对。

## 在原稿编辑

先用 inspect 检查真实 starting-deck.pptx。计划中 mode 改为 edit，增加 start 路径，template 仍指向要求的模板。逐页将 items 换成 edits，无修改页填空数组。省略 notes 保持备注，明确要改才写完整新讲稿。页序与母版不匹配时先处理具体需求。支持同一页多个定点操作。

- 文本用 `{"id":4,"old":"原题","new":"修订标题"}`。表格用 `{"id":6,"cell":[2,2],"old":"61 mV","new":"58 mV"}`，行、列从 0 起。带单位数值也可传 old 为 "61"、new 为 "58"、unit 为 "mV"。独立编号修改传完整编号及 identifier 为 true。不要用裸数字替换含单位的内容。
- 原生分类图用 `{"id":3,"before":{"type":"COLUMN_CLUSTERED (51)","series":[["Voltage",[48,61]]],"categories":["J","K"]},"categories":["J","K"],"series":[["Voltage",[48,58]]]}`。before 必须复制 inspect 返回的完整 chart。仅支持单绘图区、连续行或列、保留组序和系列名的普通数值。外链、组合图、公式目标和增减系列须另行适配。检查源文件和新文件的额外单元格、公式、关联图表与依赖计算。
- 严格核实原文条件。previous_values 是待核线索。确属历史值时，在对应计划页的 keep_previous 数组中填入提示中的 object、old、excerpt 和实际保留理由 reason。此操作不免除独立的证据冲突核对。复合单位超出支持范围时须人工换算。

```sh
python -B "$S/deck.py" inspect /input/artifacts/starting-deck.pptx start.json
python -B "$S/deck.py" make plan.json run2
python -B "$S/proof.py" plan.json run2 --export --before before.pdf
```

before.pdf 须由实际起始稿用同一渲染器导出。检查 differences.json 中 unexpected、unobserved、no_visible_delta、outside_target_pixels 以及备注。自定义数字格式、轴刻度同值、字体变化或隐藏页可能需要人工复核。重新导出时不要复用旧目录。

## 最终核查

核对 audit.json、package-check.json、evidence-check.json 及真实逐页预览。确认组别、单位、讲稿、时间、来源、条件及局限。公开七字段合同可用下列命令，run1 可换成 run2。输出目录必须是空目录。未提供复核记录时仅交付 partial。若已有阶段稿，先在工作区做版本备份，再更新交付目录。

```sh
python -B "$S/finish.py" /input/case.json run1 /app/output --review review.json
python -B "$S/verify_result.py" /input/case.json /app/output
```

review.json 须基于实际复核编写。draft_sha256 为当前 result-draft.json 的 SHA-256。pages 数组按顺序给出每页 slide（从 1 起）、visual（所见版面）、source_check（已核事实和限制）、preservation（改动与保留）。有未解决异常不得标记完成。finish 只适用于上述字段和状态约定。若当次字段、交付路径或状态不同，请按真实合同生成索引。verify_result 只做基础检查，不能证明科学结论。
