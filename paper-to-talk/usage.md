# 运行与复核

Python 3.10+ 和 python-pptx 1.0.2、Pillow、lxml，PDF 用 pypdf 或 PyMuPDF。原文定位和数字列编号应使用同一提取器。原图路径还需 Poppler 的 pdftotext、pdftoppm，简单内嵌工作簿比较用 openpyxl。真实渲染优先按工单指定引擎。环境无预装依赖时仅按权限安装，不能联网时用许可的替代工具并声明遗漏。示意安装为 `python -m pip install python-pptx==1.0.2 Pillow pypdf openpyxl`。所有相对路径以计划文件为基准。

在 /app/work 下按实际案例替换路径。

```sh
S=/skills/weekly-skill
python -B "$S/deck.py" inspect /input/artifacts/target-template.pptx layouts.json
python -B "$S/deck.py" extract /input/paper.pdf pages.json
python -B "$S/deck.py" make plan.json run1
python -B "$S/anchors.py" plan.json run1/presentation.pptx numbers.json
python -B "$S/proof.py" plan.json run1 --export
pdftoppm -r 110 -png run1/presentation.pdf run1/page
# 逐页看图、按实际合同交付后再核验
python -B "$S/verify_result.py" /input/case.json /app/output
```

## 可复现的示例

假设同目录 demo.txt 内容为 `甲组载荷为 8 N。乙组载荷为 12 N。`，template.pptx 第一个母版的版式 1 有标题槽 0 和正文槽 1。以下是示例 plan.json。

```json
{"mode":"build","template":"template.pptx","case_id":"demo","audience":"组会","count":1,"seconds":15,"pages":[{"layout":1,"seconds":15,"claim":"两组试样的载荷","point":"乙组载荷为 12 N，甲组为 8 N。","sources":[{"file":"demo.txt","page":1,"quote":"甲组载荷为 8 N。乙组载荷为 12 N。"}],"items":[{"kind":"text","slot":0,"text":"两组试样的载荷"},{"kind":"chart","slot":1,"chart":"column","categories":["甲组","乙组"],"series":[["载荷",[8,12]]],"unit":"载荷 (N)","labels":true}],"must_show":["两组试样的载荷"],"notes":"乙组载荷为 12 N，甲组为 8 N。没有重复测量记录，暂时无法判断差异是否稳定。"}]}
```

示例输出为一页带备注的原生图表、审计记录和实际导出 PDF。首次运行目录不得已存在。inspect 的 master 与 layout 从 0 开始，slot 是占位符 idx，不等于形状 id。PDF 物理页从 1 开始。每页给 claim、sources、notes、seconds、items 和必显文字 must_show。限时而非目标时长用顶层 `"duration_mode":"limit"`。每分钟 135 英文词、230 汉字只作估计，目标模式低于 72% 或超时提示试讲。

## 有条件使用

- 新建页沿用真实母版。text 可传正文字符串、段落数组，明确允许改样式时用 pt 与 style 的 font、color、bold、after、leading、flush。除 slot 外可用 box 指定英寸 x,y,w,h。chart 支持 column/bar/line、可选 labels、reading_style、number_format。table 用 rows 二维字符串数组，可选 `"table_style":{"pt":16,"widths":[2,1],"highlight":[1]}`。image 用 file。已识别的固定区见 audit 的 keep_clear，必要时另给页面 keep_clear 数组元素 `{"name":"logo","box":[10,6,1,0.5]}`。模板允许时才为图表、表格或图片开启 fit_clear，在框内缩避。不可接受的缩小需另选布局。复杂组、底图、页脚占位符和旋转对象目视核验。
- 引文可直接写“组名：值 单位”。多条件原文保留独立行的短标题并给页级 scope。双组比较可用 order 指明原文两组的顺序，comparison_metric 指定单个比较指标。相对变化以第一组为基准，百分点只对百分数比较。核查反方向、否定句、统计语言和多时点，不可把简单句匹配当作全文语义理解。
- 原始数值表用同一条逐字引文定位行，例如 `{"file":"paper.pdf","page":4,"quote":"Model X 4.5 72.3","row":"Model X","label":"X","columns":[{"index":2,"metric":"准确率","unit":"%"}]}`。row 为该引文前缀，index 是前缀后从 1 起的数值序号，引用文献号也会占位。label 对应图分类或表格第一列，metric 对应系列名或表头去括号单位。同页另引表头与条件，亲自核实列对应和原表舍入。合并行、科学记数、脚注上下标、置信区间与混排提取有歧义时转人工复核。version_policy 记录选历史或更正值的原因。勘误提示不会自动改写论文。
- `{"kind":"paper_figure","slot":1,"file":"paper.pdf","page":4,"figure_id":"Fig. 2","clip_pt":[45,62,460,310],"retain":["A","B","Load"],"condition":"at room temperature"}`。sources 对应相同文件和物理页，含图号和必要条件的图注原句。clip_pt 为 PDF 左上原点的 x,y,宽,高，单位 pt。216 dpi 等比提取，retain 逐词核对。可见出处用另一个文本对象。图号与引文一致仍需目视检查同页邻图、子图与轴范围。扫描或旋转页可在原图逐一比对后以 image 路径插入，记录限制。
- 有两条明确来源时可添加页级 `"calculations":[{"from":"甲组","to":"乙组","metric":"载荷","op":"difference","prefix":"载荷增加"}]`。按原始数值复算“载荷增加 4 N”。difference 为后减前，decrease 为前减后，百分数相减用“个百分点”。arrow 核对带末尾单位的“8 → 12 N”，此时省略 prefix。多条同单位式子须人工区分。列名、方向、行别与计算式须按原表确定。
- 数字未逐字定位时，numbers.json 的 unlocated 保留全部记录。可将页码文本对象命名为 page_number、出处命名为 citation，程序单列待核对。recomputed 仅表示指定算式匹配，value_and_unit_in_mapped_source 只表示值与单位出现于映射，均不证明语义或组别正确。unresolved 仍需查原文，图中数字按图另查。索引时统一全角数字、拉丁字母和摄氏度写法，保留原始引文、正负号、上下标和小数位。locations 仅指在引用页出现，in_cited_passage 进一步列出引文内的命中。值与单位相同也可能属于另一组。
- 每次修改后重建。proof 的 --export 需要可用 LibreOffice，在导出当次写 export-link.json。使用其他引擎时省略 --export，要求导出器以新文件生成 presentation.pdf，在操作前后校验源稿不变，同时写 pptx_sha256、pdf_sha256、renderer。没有同次记录时提示未证实，禁止事后为任意文件补造记录。验收前保持 result-draft.json 为 partial。对规定字段逐项转写，最终检查未验证的嵌套值、PDF 可读性和截图中的字。

## 取证与复算

同一 PDF 页上的不同图片有时同名。保留带小数点的完整图号与对应的逐字图注，必要时在 origin 内另给 image_index，取当前 pypdf 版本下该页 page.images 的从零起序号。更换解析器或版本需重新确认序号和原图。数字开头的标题和图下题注仍要对照原页人工复核。

以一个虚构的长度测量示例说明写法。以下是单页计划的字段片段，原页是表头在上的表 2。预测与实测值使用原始精度。同一页内按各自的来源分别写表号和题注位置，多表混用时把 table_id 和 caption_position 放到每条数值来源中。

```json
{
  "table_id":"Table 2","caption_position":"before",
  "relative_error":{"denominator":"observed","predicted":"预测","observed":"实测","reported":"原表误差","computed":"复算误差"},
  "sources":[
    {"file":"paper.pdf","page":3,"quote":"Table 2. Length (mm) Predicted Observed Relative error (%)"},
    {"file":"paper.pdf","page":3,"quote":"A 10.50 10.00 5.00","row":"A","label":"A","columns":[
      {"index":1,"metric":"预测","unit":"mm"},
      {"index":2,"metric":"实测","unit":"mm"},
      {"index":3,"metric":"原表误差","unit":"%"}]}
  ]
}
```

表格可用表头“组、预测 (mm)、实测 (mm)、原表误差 (%)、复算误差 (%)”，一行内容为 A、10.50、10.00、5.00、5.00。原文有相对误差表头且列名清楚时可自动识别。分母按实测值绝对值，计算式为 100 × |预测 − 实测| ÷ |实测|。输入各允许半个末位的舍入，比较原表时另计报告百分数自身的舍入。复算列按已显示输入直接计算。实测为零、单位混用或分母定义不同，保留人工复核。对于使用其他误差定义的论文，在 relative_error 的 denominator 写实际定义以停用此默认公式，另行核实。不要把原文更正、复算和实测值混为一列。

- 表题在数据下方时用 "caption_position":"after"。行与表题都应逐字引。表头序号来自提取文本，列名称来自原页。分栏错序、重复行、同一行跨页要打开原页验证。仅凭最近表题推断时只作提示。
- 条件量保留完整表达，如 2.0 ± 0.1 mm/min。同值、多单位、换算、区间、± 的统计含义需核对方法段。只在相邻且列数一致的明确标准差与方差行检查平方关系。任何样本口径差异都应保留。
- 从 PDF 提取整张内嵌图可使用 pypdf 的 page.images，把对应 image.data 原样写入文件。image 项可增加 "origin":{"file":"paper.pdf","page":3,"resource":"Image7.jpg","figure_id":"Fig. 2"}，其中 resource 取 image.name，另引图注，在幻灯片放可见图号。未指定时尝试匹配所引页面的完整图像摘要及图下题注。匹配只支持相同内嵌字节。重编码、跨栏、旋转、拼图、上置图注或缺 pypdf 时必须目视复核。矢量图与局部截取继续用 paper_figure 流程。
- science.json 把重复的同一原文疑点汇总，locations 中 slide 从 1 起，source_index 从 0 起。paper_review 为需核实的原文疑点。presentation_conflict 为当前数据或声明与可检验证据冲突。presentation_review 指向范围、归属或方法待核处。先查原文，再改计划。完整几何、图表、工作簿与讲稿时长问题还须看 audit.json 和 evidence-check.json。未解析句子、跨页范围、图中坐标、统计显著性不由规则保证。
- 复核稿 result-draft.json 保留 scientific_review。根据工单把相关来源、处置方式及未决影响转入正式结果的允许字段，避免把整个内部报告直接附到严格模式的结果。
