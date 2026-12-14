# 操作说明

Python 3.10+，python-pptx 1.0.2、Pillow 及其依赖。读取 PDF 用 pypdf 或 PyMuPDF。实际导出优先使用环境指定的渲染器。若可用 LibreOffice，使用 proof.py 的 --export。离线使用预装依赖，不需要网络或账号。以下路径按案例替换。计划中的路径相对计划文件或使用绝对路径。

```sh
cd /app/work
S=/skills/weekly-skill
python -B "$S/deck.py" inspect /input/artifacts/target-template.pptx layouts.json
# 有原稿时用 inspect 读取原稿到 start.json。读全文可用以下命令
python -B "$S/deck.py" extract /input/paper.pdf pages.json
python -B "$S/deck.py" make plan.json run1
python -B "$S/proof.py" plan.json run1 --export
```

inspect 返回母版、版式、占位符、对象标识、内容和位置。extract 按物理页读取，纯扫描件需另按权限 OCR 并核对原页。make 要求输出目录不存在，返回原生 presentation.pptx 和 audit.json。proof 用已导出文件时省略 --export，读取 run1/presentation.pdf，写 result-draft.json。若有 pdftoppm，可运行 `pdftoppm -r 110 -png run1/presentation.pdf run1/page` 检查所有页面。以合同要求的文件名和字段为准。

## 单页自制示例

假设材料 demo.md 含原文 `Window was 8 days.`，template.pptx 的母版 0、版式 1 有标题槽 0 和正文槽 1。讲解 30 秒。新建时使用以下计划。

```json
{"mode":"build","template":"template.pptx","count":1,"seconds":30,"case_id":"demo","audience":"lab meeting","pages":[{"claim":"The window was eight days","sources":[{"file":"demo.md","page":1,"quote":"Window was 8 days."}],"seconds":30,"layout":1,"items":[{"kind":"text","slot":0,"text":"Observation window"},{"kind":"text","slot":1,"text":["8 days"]}],"must_show":["8 days"],"notes":"Explain when observation began and what falls outside this window."}]}
```

示意输出是带可编辑标题、正文和演讲者备注的 1 页文稿及导出 PDF。文字来源可用 UTF-8 文本或 PDF 的具体页，表格与图片补文件、图号、数据范围和上下文，原文若无精确文字则先做可核验摘录并保留原始坐标，不伪造命中。版式索引、母版序号从 0 开始，slot 是实际占位符 idx。页从 1 开始。坐标 box 为英寸 x、y、宽、高，优先用 slot。不要重复占用。

- build 从真实模板建立新页，移除示例页。items 可选文本、表格 `{"kind":"table","slot":1,"rows":[["Time","Unit"],["8","days"]]}`、原图 `{"kind":"image","slot":1,"file":"panel.png"}`，或图表 `{"kind":"chart","slot":1,"chart":"column","categories":["Window"],"series":[["Duration",[8]]],"unit":"days"}`。图表还支持 bar 和 line。没有数据时不得据图猜数。文本可传带 text、level 的段落对象数组，独立文本框可用 pt。图像和图表按槽位边界布置，原生对象替换内容槽，标题与正文直接继承槽。若工单指定必须保留图片等特殊占位符，按模板用 insert_picture 等适配并查实际 XML。
- edit 保留模板一致的起始稿。把 mode 改为 edit，顶层加 `"start":"starting.pptx"`。每页用 edits 替代 items。示意操作 `{"id":3,"old":"7 days","new":"8 days"}`，表格另加 cell 为从 0 起的行列对。原生分类图传 id、inspect 中完整 chart 对象作为 before、新 categories 和 series。未指定页仍列入计划，edits 为空，省略 notes 保持备注。需换模板时先按工单迁移。
- transfer 从目标模板重新建立完整页序，顶层加 start，每页用 map 替代 items。例如 `"map":{"2":{"slot":0},"3":{"slot":1}}`。键是源页对象 ID，必须覆盖所有非空对象。形状移入目标占位符，图像等比，表格和图表保留原生结构。若有跨包链接、复杂组、动画、嵌入对象、裁剪或特殊文字域，先在工作目录适配，不得静默丢失。PPTX 底层操作依赖 python-pptx 版本。导出前后检查主题、母版、图表工作簿、备注和内容，不能用自动摘要替代视觉验收。
