# 两条独立路径

使用 Python 3.10+、python-pptx 1.0.2、lxml、Pillow、openpyxl 3.1、pypdf 6 或 PyMuPDF。内置 PDF 导出需要 LibreOffice，定位论文原图需要 Poppler 的 pdftotext、pdftoppm。离线运行。预先核实中西文字体可用性，记录导出器和字体替换。计划文件与 brief 放同一目录，路径相对该目录，或使用当前环境绝对路径。S 指向含 SKILL.md 的目录。命令示例假设当前目录是可写工作区。

## 无起始稿

虚构示例。在工作目录准备 paper.txt，首行是 `The observation window was eight days.`。目标 target.pptx 的母版 0、版式 1 有标题槽 0 和内容槽 1。将下列内容保存为 brief.json。

```json
{"mode":"build","template":"target.pptx","count":1,"seconds":8,"case_id":"demo","audience":"lab meeting","pages":[{"claim":"Observation lasted eight days","sources":[{"file":"paper.txt","page":1,"quote":"The observation window was eight days."}],"seconds":8,"layout":1,"items":[{"kind":"text","slot":0,"text":"Observation window"},{"kind":"text","slot":1,"text":"8 days"}],"must_show":["8 days"],"notes":"Observation lasted eight days. The source gives no evidence about subsequent outcomes."}]}
```

其他 items 可用 image 搭配 file、table 搭配矩形 rows，或 chart 搭配 chart（column、line、bar）、categories、series（形如 [["Load",[8,13]]]）、unit、labels，按需启用 reading_style。paper_figure 需给出 PDF 的 file、page、figure_id、condition、clip_pt（以 PDF 左上角为原点的 x、y、宽、高，单位 pt）、retain（必须完整可读的标签列表）及来源。核查裁切未漏图例或单位。

## 有起始稿

同一示例的另一种输入。source.pptx 中已有标题和“8 days”正文，备注由源稿保留。先用 deck.py inspect 读取真实 ID 和槽位。仅在得到许可后移除模板示例页并迁移。以下内容单独保存为另一个工作区中的 brief.json。

```json
{"mode":"transfer","start":"source.pptx","template":"target.pptx","count":1,"seconds":8,"case_id":"demo","audience":"lab meeting","pages":[{"claim":"Observation lasted eight days","sources":[{"file":"paper.txt","page":1,"quote":"The observation window was eight days."}],"seconds":8,"must_show":["8 days"]}]}
```

两种输入都可以使用下列命令。示例输出为一页可编辑 presentation.pptx、同一版 presentation.pdf、逐页核查记录和状态为 partial 的 result-draft.json。

```sh
python -B "$S/deck.py" inspect target.pptx layouts.json
python -B "$S/run.py" plan.json work1 --brief brief.json --export
pdftoppm -scale-to 1440 -png work1/presentation.pdf work1/page
```

- master、layout 从 0 起。页码从 1 起。slot 是占位符 idx。可加 role 为 cover，普通文本框当标题用 title_id。简单页优先选槽位。密集页保留标题槽，按相对位置整体重排，自动避让部分母版和版式元素。额外保留区用 keep_clear，例如 `[{"name":"logo","box":[10,0,1,0.5]}]`。box 使用英寸。theme_emphasis 为 false 时不自动给高层级文本框指定主题强调色。
- 若不允许自由定位，设 slots_only 为 true。此选项约束自动规划，手写映射需自行遵守工单。组合及自选图形使用槽位边界，未必具有占位符身份。检查目标母版、真实绑定和例外。指定页可提供 layout、map，例如 `{"2":{"slot":0},"3":{"box":[1,2,6,3],"pt":20}}`。每个非空对象恰好一次。修改后用 `python -B "$S/layout.py" plan.json repaired.json` 复查，再 `python -B "$S/deck.py" make repaired.json work2`。已完成前缀未改变时可追加 --resume work1。默认每五页检查点，失败后保留已完成页。外链、SmartArt、动画、媒体、特殊公式或连接关系需单独适配。
- 每页 sources 的 file、page、quote 必须能从材料定位，支持 PDF 或 UTF-8 文本。可用 deck.py extract paper.pdf pages.json。扫描材料先按权限 OCR 并核对。对表格行可写 `{"file":"paper.txt","page":1,"quote":"Arm A 8 13","row":"Arm A","label":"A","columns":[{"index":2,"metric":"Load","unit":"N"}]}`。index 是去掉完整 row 前缀后的第几个数，起始值为 1。对应表头或单系列纵轴使用 Load (N)，多系列使用系列名和纵轴单位。需另定位表头、实验条件，复查引文中的脚注和分隔符。数字存在、文本相同或图表与工作簿一致均不能代替语义核对。简单柱图按类别中心核对，复杂图及多系列图另看系列顺序和图例。
- 外部导出时先后核实源文件未变，导出同时写 work1/render.json，含 renderer、pptx_sha256、pdf_sha256。禁止事后伪造配对。工作区保留证据文件。程序不会自动把原始论文复制到交付目录。

## 结果清单

默认合同字段为 case_id、status、editable_source、export_artifact、content_map、compliance_checks、exceptions、uncertainty。核实工单字段和文件名，若不同，按合同适配后再查。交付目录须为空，可以预创建。父目录只读时将临时文件写在交付目录内。

```sh
python -B "$S/run.py" plan.json work1 --case /input/case.json --output preview
python -B "$S/run.py" plan.json work1 --case /input/case.json --output /app/output --review review.json
python -B "$S/verify_result.py" /input/case.json /app/output --plan plan.json
```

第一条供阶段验收。第二条只在逐页检查后运行。review.json 需含实际配对的 pptx_sha256、pdf_sha256、audit.json 中的 plan_hash、按页序记录真实复核结果的 page_review 字符串数组、uncertainty 和两个布尔确认项 facts_reviewed、render_reviewed。仍有问题时保留 partial，按许可修改后用新目录重建。文件级核验无法代替人对研究结论、字体和视觉质量的确认。

PowerPoint 有时将旋转文字导成轮廓。若 compliance_checks.rotated_text_pending 有记录，放大实际 PDF，逐个对照页码、对象、文字和角度，确认完整可见、方向正确且没有遮挡。只有全部确认后，才可在 review.json 的 rotated_text_visible 中逐项填写核实过的 slide、object、angle、text，保持原顺序。未确认时保留 partial。越界、重叠、缺少要求显示的内容等问题需另外处理。

## 一页合同与入口的完整示范

以下示范适用于前面两例，取其一运行，另一例换全新工作目录。示例 case.json 内容如下。

```json
{"case_id":"demo","slide_count":1,"duration_seconds":8,"output_contract":{"required":["case_id","status","editable_source","export_artifact","content_map","compliance_checks","exceptions","uncertainty"],"properties":{"editable_source":{"type":"file","value":"talk.pptx"},"export_artifact":{"type":"file","value":"talk.pdf"}}}}
```

```sh
python -B "$S/start.py" init case.json job --template target.pptx --paper paper.txt --build
# 迁移时把 --build 改为 --source source.pptx
```

在 job/brief.json 的 pages 中填入对应的对象，保留程序生成的其他顶层字段。新建页例如 `{"seconds":8,"title":"Observation window","body":["The study covered eight days.","Later outcomes were outside the study."],"notes":"The observation window lasted eight days.","refs":[[1,"The observation window was eight days."]]}`。迁移页例如 `{"seconds":8,"claim":"Observation lasted eight days","refs":[[1,"The observation window was eight days."]]}`。正文、路径和引文须改为实际内容。

```sh
python -B "$S/start.py" make job --export
python -B "$S/start.py" finish job preview --partial-reason "Awaiting slide and source review"
# 核实材料，放大导出图逐项检查，按实际情况填写 job/v1-review.json
python -B "$S/start.py" finish job preview --review job/v1-review.json
python -B "$S/verify_result.py" case.json preview --plan job/v1.json
```

preview 中应为 talk.pptx、talk.pdf 和 result.json。受支持的别名见 contract.py。脚本验证常见字段及证据一致性，不能解释所有 JSON Schema 或自然语言。闭合合同未保留升级所需摘要时须另选空目录。运行期间不要跨操作系统切换同一个任务目录中的解释器和 PDF 提取引擎。成果与原稿必须保留相对路径关系，才能在新位置重验原文。
