# 从工单到可恢复的交付

在 work 运行，S 指向本 Skill 目录。先读原工单、task.md 和附件。制稿前查看清单，有现成计划时加上第二个参数。

```sh
python -B "$S/contract.py" /input/case.json
python -B "$S/contract.py" /input/case.json plan.json
```

清单列出必填字段、状态、文件规则、模板和论文摘要、页数、受众、时间。识别常见顶层或 constraints 等对象的字段，如 count、slide_count、max_slides、seconds_limit、duration_seconds（固定值）、target_seconds（目标值，偏离提示复核）。页数以实际张数为准，时长是逐页预算之和，需另行试讲。超时应精简讲稿再分配时间，避免只改总数。对 task.md 仅提取少量明确句式，例如“恰好 5 页”“讲述上限 180 秒”。遇到冲突先核对原任务。未知字段、术语别名、语言、指定软件、字号、署名、证据及额外文件要求须人工逐项核对。不要据推测修改输入。

## 保存阶段稿

生成 PPTX 后、尝试导出前执行一次。后续缺件或复核失败时保留它。

```sh
python -B "$S/finish.py" plan.json run1 /input/case.json /app/output
```

脚本把实际 PPTX 和诚实的 partial 记录放到交付目录。已存在的真实 PDF 也会核对，未生成时不填路径。合同强制 PDF、只接受完整状态或禁止必要的阶段字段时，阶段记录仍保留可恢复信息，返回 contract_valid=false 和缺项，verify_result.py 会报错。阶段稿不能当作合格终稿。若问题涉及错工单、越界、混配或无效回执则停止，保留旧稿；在工作区查明原因后重试。

## 修改过原生区间图的文件

保留生成时的 run1/intervals.json，在副本上试改。以下只读命令会对照原记录核对幻灯片、组名、点估计、上下限、轴设置、误差线和内嵌工作簿中的值与公式。

```sh
python -B "$S/projection.py" edited.pptx --reference run1/intervals.json
```

返回 1 时先查提示。工作簿按类别、下限、上限、中心值、正向误差、负向误差排列。不要把置信限填入误差长度列。手改图表后，Excel 缓存、演示文稿中引用的数值、投影及备注可能不同步。需要更改数据时从来源和制稿脚本重建，并保留新版的比较基准。原记录也含引文，应随稿妥善保存。

返回 0 仍须检查实际展现。用 `flow.py check run1 --short` 复核导出件，查看 line-review.json。程序按设定的线条颜色和位置在 PDF 中寻找中心、端点与连线。深浅主题、字体替换、渲染器和人工改动可能干扰识别。不要因“工作簿检查通过”就跳过放大看图。数字与原文同处一段也可能取错单位、行列或组别。

## 修改过有百分率色条的文件

用 `percent_bars` 的稿件会生成 run1/percent-bars.json。PowerPoint 中的色条不会随数字变化。下列只读命令可用保存的表格位置和标记做参照，复查手工修改后的副本。没有原始记录时省略最后两个参数。

```sh
python -B "$S/projection.py" edited.pptx --reference run1/percent-bars.json
```

报告给出幻灯片序号、数据行和数据列。行列从 1 起算，跳过表头与行名。返回 0 表示找到并通过这批标记的检查，1 表示需要复核，2 表示没有找到标记且无其他提示。删除形状名和说明会妨碍识别。仅查原生表的编码、色条方向与等宽，不证明读数来源或文字解释正确。人工改变内容后重新核对原文、标题、口播、备答、映射和导出件。建议回制稿脚本改原始值或去掉色条，用新目录重建。

## 复核并升级

按实际指定软件导出，保存同次导出回执。检查命令只读，末尾的工单参数可选，建议始终提供。

```sh
python -B "$S/finish.py" plan.json run1 /input/case.json > check.json
```

先看 claim_review，再查 per_slide 内的 exceptions、review、numbers。第 0 项适用于整份文件。比较页同时显示投影主张、从回读表格计算的结论、来源、重点单元格、讲解和范围。候选反例和图示、外推提示均需对照原页。完整逐项记录在 evidence-check.json、science.json 和 audit.json。fonts 分别列出 PPTX 幻灯片与图表中显式声明的字体、可读取的 PDF 字体资源。这两份清单不能自动证明替换关系。逐页看真实渲染，核对固定区、裁切、换行和字体，缺失版本信息时保留空值。

从 check.json 复制 review_template 到 review.json。pptx_sha256 与 pdf_sha256 必须齐全且对应本版。完成目视、科学内容、备注复核后分别把 visual、science、notes 设为 true。disposition 写明提示处理、原文位置、复算、观察到的字体替换与版本说明。uncertainties 数组列出保留的限制，无则为空数组。未解决的履约问题写进 blockers 数组。不得复用异稿复核、清空证据或虚构回执。

```sh
python -B "$S/finish.py" plan.json run1 /input/case.json /app/output --review review.json
python -B "$S/verify_result.py" /input/case.json /app/output
```

同一案例且 PPTX 摘要一致、已存附件与旧记录匹配时，完整交付可升级阶段稿。脚本先在目标目录内暂存并核验，最后替换 result.json，写入异常时回滚。完整稿、不同稿、来历不明的同名文件均受保护。修改 PPTX 时在 work 新目录重建和重审，在另一空目录验收完整版本后，归档旧阶段稿到 work，再将该完整版本按工单交付。只留下任务所需文件。

默认文件名为 presentation.pptx 和 presentation.pdf。支持用 editable_source、export_artifact 的 value 或 const 指定相对文件名。严格 JSON Schema 会投影允许字段，完整核查资料留在 work。额外字段用 `--extra extra.json` 补充，例如 `{"evidence_map":{"$field":"content_map"}}`。不能覆盖生成字段。异构命名、特殊状态、附件或未支持的嵌套约束须按工单适配并再查。basic_checks 仅表示已实现的结构和文件检查通过。另查 status、contract_valid、manual_review 和实际交付件；独立检查无法复核严格合同省略的信息。


跨环境重建时先用当前环境从同一原页提取原图，复核资源名、画面、图注和清晰度。不同版本提取的 JPEG 可能重新编码。不要把近似像素当作来源核验通过，也不要移除 origin。已经保存的阶段稿可直接升级为复核完成的同源稿。若还要保存另一份未复核的阶段稿，另用工作目录。
