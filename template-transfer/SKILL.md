---
name: template-transfer
description: "学术 PPT 模板与格式适配。用户提供目标 PPTX，并要求迁移已有汇报、跨画幅重排，或依据论文新建可编辑学术幻灯片时使用。保留母版、图表、讲稿与逐页证据，核对真实导出。"
---

# 学术 PPT 模板适配

先读实际任务、`case.json`、`task.md`、材料清单及工单。确认听众、语言、页数、时长、可改内容、样例页处理、导出格式和结果字段。已有起始稿时逐页迁移，只有要求新建时才重组织论文。输入保持只读。下面的路径按工单替换。

## 1　识别模板和难页

```sh
S=/skills/weekly-skill
cd /app/work
python -B "$S/start.py" init /input/case.json job
```

核对 `job/scan.json` 中的最密页、最长标题、最多图页、母版、槽位和标识区。查看 `contract.json`。原稿与模板要分清。迁移时核对 `source_fixed_text` 和 `inherit_text`，辨别研究者署名与应去除的旧模板标识。歧义时用 `--source`、`--template`、`--paper`、`--count`、`--seconds`、`--audience` 或 `--build`。依赖问题运行 `python -B "$S/start.py" doctor`。特殊合同、安装和练习见 [使用说明](usage.md)。

## 2　只填写 job/brief.json

保留路径、总时长和页数。每页给一句可验证的 `claim`，分配正整数 `seconds`，合计等于工单。打开 `paper.json` 和论文原页，写入 `"refs":[[3,"该 PDF 第 3 页的连续原文"]]`。图注、表头、单位、数值和适用条件分条引用，使用从 1 开始的文件页码。另有材料时加 `sources`。

- **迁移已有稿**　对照 `source.json` 逐页核实原文、图片可见范围、原生图表、备注和隐藏状态。`"refs":[2,3]` 表示同页 `suggestions.json` 的第 2、3 个候选，逐条核实后方可用。先让脚本试布局。指定槽位、禁改颜色或强制保留标签时按[排版选项](design.md)设置。
- **依据论文新建**　按指定页序讲清问题、方法、结果和局限。先连读各页主张，确认比较基线、结论适用范围和转场。一页集中回答一个问题。每页填 `title`、`body` 字符串数组、`notes`、`refs`，可加 `footer` 和 `visual`。标题讲清这一页的发现或问题，正文交代读图方式、条件与限制，备注解释比较对象和过渡。可编辑表示例如 `"visual":{"kind":"table","rows":[["组别","时长 (s)"],["A","8"],["B","13"]]}`。

图表保留图号、轴名、图例、尺度和精度。按[逐页撰写](usage.md#逐页撰写)用 `paper_figure` 取图。图内文字全为轮廓或像素时，写明可见标签与同页图注，完成原图和导出图的逐项核对。数值有原表且允许改绘时，可从 [source_table 或 source_pair](usage.md#从原始数据行制作可编辑表格) 生成原生表或同刻度双图。无准确读数时保留原图，禁止按柱高估读。论文内部存在冲突时列明两处依据与影响。若工单要求保留矛盾原稿，标出具体位置和复算过程。

## 3　导出并逐页检查

```sh
python -B "$S/start.py" make job --export --stage preview
```

`preview` 是独立目录内可核验的 `partial` 阶段稿。直接打开 `job/v1/review.html`，或逐页打开 `job/v1/pages/*.png` 并对照 `review-queue.json` 和 `result-draft.json`。查看全部页面，包括后半册。遇到导入模板，检查空版式实图测得的标题位置、页码和固定标识，选项见[模板检查](design.md#导入的模板)。先看投影大小，再放大核实小字。检查图例位置、数值与轴的对应、图片、脚注、备注、字体替换及模板标识。数字能从 PDF 提取仍须确认画面可见。完整检查见 [复核说明](review.md)。

需要修改时编辑 `brief.json`，另用 `--rev v2` 和新阶段目录，后续统一采用该版路径与复核表。没有真实导出、素材不足、合同不能满足或错误无法消除时，如实说明具体原因。

## 4　按真实状态交付

逐页核对后填写 `job/v1-review.json`。保留三个摘要，在 `page_review` 逐页记录证据位置、实际检查与限制，处理 `check_source`。若有 `figure_review`，逐项对照图内标签，记录观察结果。仅核实后才填 `facts_reviewed` 和 `render_reviewed` 为 true。填写 `uncertainty`，全部硬要求满足且无未决异常才设 `"status":"completed"`。交付到合同指定的空目录。

```sh
python -B "$S/start.py" finish job /app/output --review job/v1-review.json
python -B "$S/verify_result.py" /input/case.json /app/output --plan job/v1.json
```

尚未完成复核时以 `--partial-reason "页码、未决事项、影响及原因"` 替代 `--review`。区分材料缺失、无法判断与执行失败。交付合同规定的可编辑件、真实导出和 `result.json`，其他检查材料留在工作区。
