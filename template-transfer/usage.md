# 模板迁移使用说明

在离线环境用 Python 3.10+、python-pptx 1.0.2、lxml、Pillow。PDF 读取优先 pypdf 6，备选 PyMuPDF。工作簿核查使用 openpyxl 3.1。优先使用指定的导出器，内置 --export 调用 LibreOffice。可选 pdftoppm 输出逐页预览。没有对应软件时记录未验证项，不能用模拟预览替代真实导出。

## 最小 transfer 示例

以下是虚构示例。原稿 source.pptx 含一页，标题对象 2，正文对象 3，备注已经写好。目标 target.pptx 的首个母版有标题和正文内容槽。paper.txt 是 UTF-8 文件，原文含 `The observation window was eight days.`。将以下内容保存为 brief.json，路径相对计划文件。

```json
{
  "mode": "transfer",
  "case_id": "demo",
  "audience": "lab meeting",
  "count": 1,
  "seconds": 20,
  "template": "target.pptx",
  "start": "source.pptx",
  "pages": [{
    "role": "result",
    "claim": "The observation window lasted eight days",
    "sources": [{"file":"paper.txt","page":1,"quote":"The observation window was eight days."}],
    "seconds": 20,
    "must_show": ["Observation window","8 days"]
  }]
}
```

```sh
cd /app/work
S=/skills/weekly-skill
python -B "$S/deck.py" inspect source.pptx source-map.json
python -B "$S/deck.py" inspect target.pptx layouts.json
python -B "$S/layout.py" brief.json plan.json
python -B "$S/deck.py" make plan.json run1
python -B "$S/proof.py" plan.json run1 --export
pdftoppm -scale-to 1400 -png run1/presentation.pdf run1/page
```

示意结果是保留标题、正文和原备注的一页 presentation.pptx、实际导出的 presentation.pdf 以及逐页核查记录。页面计划中的 layout、master 均从 0 开始，slot 是真实 idx，页码从 1 开始。若工单指定版式，可直接在示例页内补充以下字段。自动匹配会保留完整的手工映射，缺少安全匹配时提示页码。

```json
{"master":0,"layout":1,"map":{"2":{"slot":0},"3":{"slot":1}}}
```

- 自动匹配优先用源标题占位符，普通文本框充当标题时可给 title_id。封面可填 role 为 cover。阅读顺序按上到下、左到右估计，复杂分栏务必按原逻辑复核。map 键为源页对象 ID，每个非空对象出现一次。独立位置可用 `{"box":[0.65,1.6,5.7,3.8],"pt":22}`，顺序为左、上、宽、高，单位英寸。pt 仅在模板允许时用于文本。
- 指定标识区可在页内设置 `"keep_clear":[{"name":"logo","box":[10,0,1,0.5]}]`。默认另收集实际版式及可见母版上不超过页面面积 35% 的固定文字、图片、组合和图形框。纯装饰、旋转、页码和页脚占位符另查。图表、表格、图片、组合可用 `{"slot":1,"avoid_reserved":true}` 在边界内调位。原生图片和图表/表格可绑定槽位，组合和自选图形采用槽位几何边界。复制图表时保留原生工作簿，跨包外链和特殊嵌入对象需另行处理。
- 每隔 5 页及遇到可捕获的迁移错误时保存已完成前缀。大稿可按预算设置顶层 checkpoint_every。中断后检查 failure.json、checkpoint.json 和 partial.pptx。修正失败页的映射后运行 `python -B "$S/deck.py" make corrected.json run2 --resume run1`。页数、输入、前缀计划、已引用证据或文件摘要不匹配时重新运行。已有输出目录不复用。
- 使用 `deck.py extract paper.pdf pages.json` 按物理页取短引。扫描件或无可提取文本时先按权限 OCR 并核对原页，必要时保留带页码及原始定位的核验文本摘录。无源稿时可用 build，去掉 start、map，每页提供 layout、notes 和 items。例如 `[{"kind":"text","slot":0,"text":"Observation window"},{"kind":"text","slot":1,"text":["8 days"]}]`。其他常用类型有 image 搭配 file、table 搭配 rows、chart 搭配 chart（column、bar、line）、categories、series 和 unit。不得编造数值。
- 交付前 proof.py 会回读输入、计划及输出，运行 fit.py 复核迁移。独立运行可用 `python -B "$S/fit.py" source.pptx run1 run1/fit.json`。内置导出产生 render.json，外部导出器可在同一次导出前后核对源文件，并写含 renderer、pptx_sha256、pdf_sha256 的配对记录。无记录时明确显示未绑定，勿事后补写虚假导出记录。
- render-check.json 记录 PDF 页幅、字体列表、检测方式和疑点。单系列竖向柱图仅在显示数据标签时做类别与数值邻近检查。复杂刻度、千分位、本地化格式或断字可造成误报。pypdf 可提示文字后绘制的简单矩形覆盖，透明度、裁切、图片及复杂路径仍需看图。检查所有实际图像和特殊公式，关注字体替换、图例和标识。合规清单与正式结果字段以 case.json 为准。
