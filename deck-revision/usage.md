# 操作示例

优先从 [SKILL.md](SKILL.md) 执行 init、draft、finish。新建页面先看 [图表与叙事](present.md)，锁定模板时看 [原有槽位](story.md)，原稿修订见 [editing.md](editing.md)。有重复数字时优先使用 [values.md](values.md) 中的带来源变量。以下是底层接口和补充示例，按需读取。

## 环境和输入

优先使用本地已有依赖。在允许安装的独立环境可用 `python3 -m pip install python-pptx==1.0.2 openpyxl==3.1.5 Pillow lxml pypdf`。需 Python 3.10+。Linux 另备 LibreOffice Impress、Poppler（pdftoppm、pdftotext、pdffonts）及所需中西文字体。先用 `fc-match` 看预计替代，再用实际 PDF 复查字形与换行。PDF 直线核验需 pypdf。以实际合同的页数与秒数为准，本工具没有额外的整稿页数上限。注意超长文档、扫描图和推导密集时的时间与内存。

有本地 Windows 桌面 PowerPoint 的可信原稿可在 PowerShell 设置 `$env:DECK_RENDERER="powerpoint"`，以 python 替代下方 python3，仍需 Poppler。默认使用无界面 LibreOffice。相同回合前后稿用同一引擎。run/screen.txt 与 compliance_checks.fonts 区分主题字体示例、直接声明和 PDF 实际字体。名称差异可能是别名或替代。注意检查中英文、上下标、希腊字母与负号。没有字体清单时必须直接看图。

## 在出稿前试讲

计划写好后运行 `python3 -B "$S/flow.py" pace --job job`。它不改计划，也不导出文件。依次读标题或主张、试讲预算、表头和重点行。先看指定的重点行或重点单元格所在行，再找高亮单元格多的行。宽表最多读四列，优先保留首列和重点列。编辑时出现的原表仅供对照，尚未执行的修改以导出后核查为准。表头提示只是提醒，真正的分子、分母和指向需要对照原文。

- 无测量时，按中文每分钟 210 字、英文 135 词估算。中文讲稿中的小数和百分数按近似口读字数计算，长英文词和大写缩写按长度增加用时。英文整页仍按词数估计。专名读音、日期、单位、范围和复杂算式都可能误估。含图片、图表或表格的页另留 4 秒，普通页另留 3 秒，默认停顿不超过该页时长的 15%。可选 `--cpm 190 --wpm 130 --pause 3.5` 自定语速和统一停顿秒数。紧张时先删屏幕上已经能读到的次要数字。
- 有三页且已试讲其中两页，可运行 `python3 -B "$S/flow.py" pace --elapsed 23.8 - 31.4`。数值必须是包含指图、转场和停顿的实际秒数。中间一页用估算。全部计时填齐才会显示实记合计。长数字、缩写、数学符号和混合语言尤其需要试讲。命令不会收音，不会自动修改备注或核准时长。
- 讲稿与备答混在同一备注栏时，可在 pace 后加 --main-only。只对单独成行的“主讲（约 20 秒）”“备答”“出处  作者”等明确标签试作切分。核对屏幕上的非空行范围、开头和结尾。标记不清、多段主讲、标题和正文同一行时，直接对照完整备注并实记。程序不删原文，交付记录仍保留整栏。另见[中文百分率和百分点](values.md)。
- 为便于旧稿回查，交付记录中的 pacing 仍用原生备注计算基本估计（每分钟 230 个汉字或 135 个英文词）和放慢 10% 加停顿的情形。上面的试讲安排是单独的排练工具，不写入成稿。页面预算始终由实际工单决定。同时提供计划时，核验程序连同保留备注标记逐项重算。limited_room 提示演练可能偏紧，retained_notes 标出沿用原稿的页。见[图表与叙事](present.md)。

如有百分率表，连读讲稿中的对象和比较方向。pace 会将部分常见句式放回计划表中检查。出稿后的依据是 PPTX 里的实际内容，见 [讲稿与表格](values.md)。建议先在虚构练习里把“甲比乙高”改读成“甲比乙低”，保持两项原数不动。用 pace 看行名、格子和减法，复核后恢复正确讲稿。

手头只有旧稿时，在工作目录运行 `python3 -B "$S/rate_locator.py" old.pptx --slide 2 --slide 4`。它只读文件，不要求计划或导出环境。页码从 1 起，不指定时看全部页。默认查整栏备注。加 --main-only 时确认实际选中的主讲行。加 --json 可取文件摘要、页号和候选位置，start 从所选文字的第 0 个字符算起。表号按 PPTX 对象编号，R、C 从 1 起含表头，JSON 的 r、c 从 0 起。用多处候选检查讲稿有没有说清固定条件，见 [自由讲解](values.md)。

## 最小离线示例

仅在单独的练习目录使用。例如在 /app/work 执行 `python3 -B /skills/weekly-skill/demo.py local-demo`。程序创建虚构的单次测试数据和默认模板。示例输出是 local-demo/output 内一页可编辑演示稿、导出的 PDF 和状态为 partial 的 result.json。查看 local-demo/run/page-1.png、原生表格与备注，可核对 82.5% 减 79.0% 为 3.5 个百分点。打开 PPTX 备注查看中文口述，再看 content_map 第一页的 spoken_readings 是否同时指向两格原读数与差值。该练习不能代替工单或人工复核。

试用本轮的原生误差图和勘误，可在新目录执行 `python3 -B /skills/weekly-skill/demo.py --interval teaching`。依次查看 teaching/first 与 teaching/revision 各自的 run/page-1.png、output/presentation.pptx 和 result.json。教学材料中的乙组 15.7 ± 2.3 ms 订正为 14.9 ± 1.8 ms。检查署名为“响应时间”的原生系列、内嵌工作表 B3/C3、A3 的标签公式以及备注。双侧端点应从 13.4 和 18.0 变成 13.1 和 16.7。revision/run/differences.json 给出改动区外像素数。两稿均保留待复核状态。

显式逐页时间可在工单中使用 slide_seconds 或 slide_durations_seconds，填与页数对应的正整数秒列表。另兼容 seconds_per_slide 和 page_seconds。总和应等于规定时长。正文中如“分别 25、30、35 秒”的完整列表仅用于提示，不能代替核实约束。

原图的渲染器默认是 Poppler。对照原 PDF 若发现符号缺失，可使用本机已有的 pypdfium2。已测试 Windows 5.13.0，需要时可在获准的独立环境安装 `python3 -m pip install pypdfium2==5.13.0`。只对相关 paper_figure 加 `"crop_renderer":"pdfium"` 或在 locate.py 的裁图预览加 --crop-renderer pdfium。物理页与坐标不变，若页面框不一致即停止。复核真实图形和注释。两套渲染器都缺字时，换用完整可读的来源或说明缺失。

## 源表核对与复用

在 /app/work 执行 flow.py 的 init、draft、finish。默认目录可用 --input、--job、--run、--output 指定。需 Python 3.10+、python-pptx、openpyxl、Pillow、lxml、pypdf 或 PyMuPDF、LibreOffice、Poppler 和相应字体。检查原始工单后才使用生成的计划，保留所有原始输入。工单允许时用 duration_minutes 指定可换为整数秒的时长，用 required_layout 指定唯一的版式名称或 [母版,版式]。

遇到同一行多个指标，先看原表，再用 `python3 /skills/weekly-skill/anchors.py paper.pdf 6 --box 50 80 530 260` 按 PDF 物理页、左上起算的点坐标列出表区文字与坐标。追加 `--row B --column Test --metric Load --unit N` 试取独立单元格。若存在跨行组名，再用 --subrow 指定同组中的目标条件。以实际文字替换示例。只适用于文本可提取、行列清晰、子表头注明单位或数据格紧跟完整单位的常规数值表。不可唯一定位时回看原图，记录人工依据，不得把待核当成已验证。

在实际页计划中加 table_anchor，例如 `{"box":[50,80,530,260],"column":"Test","peers":["Test","Control"]}`。与下文的 measures 同时用，measure.anchor 可指定单条的 box、column、subrow、row、metric 等。aliases 可列正文或讲稿使用的同义组名。程序从 PDF 独立取数，并将比较对象、方向和同层条件与已声明的 differences.show_in 对照。必须核实表区、指标、条件和单位本身选得正确。原表不适配或没有表格时，不要伪造锚点，保留精确引文和人工判断。

同一个值多处使用时，可在计划根部加 values 字典，键为英文字母开头的标识，条目按顺序提供 value、unit、condition、metric，可带 group。差值条目用 subtract 数组指定两个同条件同单位的键，计算前者减去后者。正文、claim、讲稿、表格、图表数值、edits.new 中使用 {{键名}} 引用，按目标写出单位。每页 measures 可用 {"source":0,"ref":"键名"}，差值 differences 同样可用 ref 并显式写 left、right、show_in。原文引文不展开变量。看不到的原字形会保留替代字符，单元格含不可辨字符时必须回看原文。单点图表 point 表示 [系列序号,类目序号]。同图可以逐点写多条 point，见[精准编辑](editing.md)，也可以使用完整 chart。

同稿补复核可直接 finish。修订内容后若候选稿存到 run2/candidate，经逐页复核且属于同一工单，按 [迭代与恢复](values.md) 运行 promote 保留旧版并换稿。用相同的 job/run2.resolved.json 和 verify_result.py 回读。检查 compliance_checks.sources_index 的原件名、物理页及摘要，迁移时按摘要找回原件。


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

入口识别 mode（build、edit、notes 或 transfer）、count 或 slide_count、seconds 或 duration_seconds、audience 或 target_audience。可选 roles 按页给出，notes_pages 使用从 1 起的页码，allowed_objects 按页码字符串指定可改对象 ID 数组。notes 模式禁止画面编辑。没有结构化授权时仍要遵守原始自然语言约束。工单为其他格式时先在工作区显式转换，保留原件及映射，切勿虚构字段值。亦可按下文直接手写计划。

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

## 导出失败后怎么办

若 flow.py draft 缺少可用渲染器，可能只交付原生 PPTX 和标有异常的 partial 索引。export_artifact 为 null 仅用于标明缺件，未满足完整合同。检查 run/retry.json 和终端错误。修复环境后运行 `python3 -B "$S/flow.py" retry --run run`。仅补同稿真实导出，不要删除失败记录、冒用旧 PDF 或手工改状态。输出、输入或锁定计划被改动时，另用新稿目录。完成后还需按真实画面填复核记录并执行 finish。

如果只有逐页预览生成被中断，先核对 run/paths.json 和目标三件文件，用 `pdftoppm -scale-to 1100 -png run/presentation.pdf run/page` 重新生成预览。检查每一页，核对纸面证据、导出和原稿边界后才能完成。原稿是扫描图、有缺页、无法确定来源或权限时，记录具体缺口，保留可以证明的部分。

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

review.json 须基于实际复核编写。draft_sha256 为当前 result-draft.json 的 SHA-256。pages 数组按顺序给出每页 slide（从 1 起）、visual（所见版面）、source_check（已核事实和限制）、preservation（改动与保留）。有未解决异常不得标记完成。finish 只适用于上述字段和状态约定。每页 reason 可写修改理由，limitations 可写保留的限制与疑点。若当次字段、交付路径或状态不同，请按真实合同生成索引。verify_result 只做基础检查，不能证明科学结论。
