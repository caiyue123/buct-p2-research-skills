# 操作示例

## 源表核对与复用

在 /app/work 执行 flow.py 的 init、draft、finish。默认目录可用 --input、--job、--run、--output 指定。需 Python 3.10+、python-pptx、openpyxl、Pillow、lxml、pypdf 或 PyMuPDF、LibreOffice、Poppler 和相应字体。检查原始工单后才使用生成的计划，保留所有原始输入。工单允许时用 duration_minutes 指定可换为整数秒的时长，用 required_layout 指定唯一的版式名称或 [母版,版式]。

遇到同一行多个指标，先看原表，再用 `python3 /skills/weekly-skill/anchors.py paper.pdf 6 --box 50 80 530 260` 按 PDF 物理页、左上起算的点坐标列出表区文字与坐标。追加 `--row B --column Test --metric Load --unit N` 试取独立单元格。若存在跨行组名，再用 --subrow 指定同组中的目标条件。以实际文字替换示例。只适用于文本可提取、行列清晰、子表头注明单位或数据格紧跟完整单位的常规数值表。不可唯一定位时回看原图，记录人工依据，不得把待核当成已验证。

在实际页计划中加 table_anchor，例如 `{"box":[50,80,530,260],"column":"Test","peers":["Test","Control"]}`。与下文的 measures 同时用，measure.anchor 可指定单条的 box、column、subrow、row、metric 等。aliases 可列正文或讲稿使用的同义组名。程序从 PDF 独立取数，并将比较对象、方向和同层条件与已声明的 differences.show_in 对照。必须核实表区、指标、条件和单位本身选得正确。原表不适配或没有表格时，不要伪造锚点，保留精确引文和人工判断。

同一个值多处使用时，可在计划根部加 values 字典，键为英文字母开头的标识，条目按顺序提供 value、unit、condition、metric，可带 group。差值条目用 subtract 数组指定两个同条件同单位的键，计算前者减去后者。正文、claim、讲稿、表格、图表数值、edits.new 中使用 {{键名}} 引用，按目标写出单位。每页 measures 可用 {"source":0,"ref":"键名"}，差值 differences 同样可用 ref 并显式写 left、right、show_in。原文引文不展开变量。看不到的原字形会保留替代字符，单元格含不可辨字符时必须回看原文。单点图表 point 表示 [系列序号,类目序号]。多点编辑用后文的完整 chart 写法。

同稿补复核可直接 finish。修订内容后若候选稿存到 run2/candidate，确认复核完毕再把旧输出完整备份到工作区，确认旧文件归属后按工单交付新稿。用相同的 job/run2.resolved.json 和 verify_result.py 回读。检查 compliance_checks.sources_index 的原件名、物理页及摘要，迁移时按摘要找回原件。


Python 3.10+，python-pptx 1.0.2、Pillow、lxml、openpyxl 3.1、pypdf 或 PyMuPDF。PDF 核查使用 Poppler 的 pdftotext、pdftoppm。以下命令在同一个 shell 中运行，路径与字段按本次合同替换。先查依赖，优先使用环境中已有工具。

```sh
cd /app/work
S=/skills/weekly-skill
PY=$(command -v python3 || command -v python) || exit 1
"$PY" -B -c 'import sys,pptx,PIL,lxml,openpyxl,importlib.util as u; assert sys.version_info >= (3,10) and (u.find_spec("pypdf") or u.find_spec("pymupdf"))'
command -v soffice || command -v libreoffice
command -v pdftotext
command -v pdftoppm
```

## 从真实工单开始

先确认真实文件位置和用户允许修改的范围，以下以新建为例。编辑时再加 --start 指向真实起始稿。论文可重复传 --paper。所有相对证据路径按计划文件所在目录解释。

~~~sh
"$PY" -B "$S/brief.py" /input/case.json /input/artifacts/slide-workorder.json /input/artifacts/target-template.pptx job --material /input/material.json --paper /input/paper.pdf
~~~

检查 job/inventory.json 的工单、原始输出约定、材料、版式槽和原稿对象，以及 job/paper1-pages.json 的物理页文本。回看图表原页。补全 job/plan.json 中的空白主张、引文、讲稿、各页时长、版式与内容。默认均分时间只供起步。不要改动 bound_inputs。

入口识别 mode（build、edit 或 notes）、count 或 slide_count、seconds 或 duration_seconds、audience 或 target_audience。可选 roles 按页给出，notes_pages 使用从 1 起的页码，allowed_objects 按页码字符串指定可改对象 ID 数组。notes 模式禁止画面编辑。没有结构化授权时仍要遵守原始自然语言约束。工单为其他格式时先在工作区显式转换，保留原件及映射，切勿虚构字段值。亦可按下文直接手写计划。

宽屏模板有纯标题版式且正文区域允许自由排版时，可为每页填 story，使用下列命令把它展开为原生对象。story 需有 title、cite，可提供 steps（2 至 4 个「小标题、解释」二元数组），或 visual（下文的图片、表格、图表对象）、label、message、detail。可用 use_layout 指定实际母版与版式编号的二元数组。锁定模板、复杂页脚和窄画布应使用实际槽位及显式 items。原稿编辑不经过 compose。

~~~sh
"$PY" -B "$S/compose.py" job/plan.json job/expanded.json
~~~

下面所有 plan.json 须指向实际执行的计划文件，例如 job/expanded.json。make、proof、finish 和 verify_result 使用同一份计划。已有 PDF 仍需核对导出时间、页码与稿件版本。

## 从模板新建

在 /app/work 下准备 plan.json。示例假定研究记录 log.txt 含短句“每种薄膜各测一次。”，实际模板的母版 0、版式 1 含标题槽 0 和正文槽 1。

```json
{"case_id":"example","mode":"build","template":"/input/artifacts/target-template.pptx","count":1,"seconds":15,"audience":"组会","pages":[{"claim":"每种薄膜只有一个读数","sources":[{"file":"log.txt","page":1,"quote":"每种薄膜各测一次。"}],"seconds":15,"layout":1,"items":[{"kind":"text","slot":0,"text":"一次读数不能估计组内变异"},{"kind":"text","slot":1,"text":["每种薄膜各测一次。","下一步需制备独立样片。"]}],"must_show":["组内变异"],"notes":"先说明每种薄膜都只测了一次。我们可以比较两个样片的读数，暂时无法判断能否推广到其他样片。"}]}
```

```sh
"$PY" -B "$S/deck.py" inspect /input/artifacts/target-template.pptx layouts.json
"$PY" -B "$S/deck.py" make plan.json run1
"$PY" -B "$S/proof.py" plan.json run1 --export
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
"$PY" -B "$S/deck.py" inspect /input/artifacts/starting-deck.pptx start.json
"$PY" -B "$S/deck.py" make plan.json run2
"$PY" -B "$S/proof.py" plan.json run2 --export --before before.pdf
```

before.pdf 须由实际起始稿用同一渲染器导出。检查 differences.json 中 unexpected、unobserved、no_visible_delta、outside_target_pixels 以及备注。自定义数字格式、轴刻度同值、字体变化或隐藏页可能需要人工复核。重新导出时不要复用旧目录。

## 关键数字与推导

每页可填 measures 数组。每条如 {"source":0,"group":"K","value":"58","unit":"mV","metric":"Voltage","condition":"同一光照"}。source 是本页 sources 中从 0 开始的索引。原文使用不同组名时另写 source_group。短引应含行名和原始读数。必须查看原表头、列、量纲与条件，程序只能验证片段内出现过这些内容。图表系列名与 metric 对齐。表格默认首列为组名，单位写在数值后或表头括号中。多指标可在 table_map 中按对象 ID 指定 group 列号和 metrics 列号到指标名的映射，均从 0 起。

两组同单位同条件的读数都已绑定时，可填 differences 数组。例如 {"left":"K","right":"J","metric":"Voltage","condition":"同一光照","unit":"mV","value":"10","show_in":["claim","notes"]}。程序检查左减右的有符号差值，show_in 还可列文本对象 ID 字符串。大小方向、历史口径、因果推断和显著性需结合原文核对。核实 review-queue.json 中的具体句子，将结论和保留理由写入逐页复核记录。不要批量确认未知项。

## 最终核查

核对 audit.json、package-check.json、evidence-check.json 及真实逐页预览。确认组别、单位、讲稿、时间、来源、条件及局限。若合同允许公开七字段及 partial、completed 两种状态，run1 可换成 run2。首次输出使用空目录，先交付 partial，再回读。

```sh
"$PY" -B "$S/finish.py" /input/case.json run1 /app/output --plan plan.json
"$PY" -B "$S/verify_result.py" /input/case.json /app/output --plan plan.json
```

查看实际文件并写好 review.json 后再执行下列命令。同一草稿和同一套文件可在原目录升级为 completed。复核失败时保留 partial，检查错误后再处理。若文件已变化，先在工作区完整备份已有交付，换全新目录验证，避免覆盖旧成果。

```sh
"$PY" -B "$S/finish.py" /input/case.json run1 /app/output --plan plan.json --review review.json
"$PY" -B "$S/verify_result.py" /input/case.json /app/output --plan plan.json
```

review.json 须基于实际复核编写。draft_sha256 为当前 result-draft.json 的 SHA-256。pages 数组按顺序给出每页 slide（从 1 起）、visual（所见版面）、source_check（已核事实和限制）、preservation（改动与保留）。有未解决异常不得标记完成。finish 只适用于上述字段和状态约定。若当次字段、交付路径或状态不同，请按真实合同生成索引。verify_result 只做基础检查，不能证明科学结论。
