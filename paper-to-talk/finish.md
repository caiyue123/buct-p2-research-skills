# 核验与交付

在 work 下运行。将 S 指向本 Skill 目录，plan.json 和 run1 分别指向已制稿的计划与本次运行目录。

```sh
python -B "$S/finish.py" plan.json run1 > check.json
```

命令只读。先处理 exceptions，再查 review 和 numbers。每页给出对象编号、检查类型、去重后的未定位数字。第 0 项表示整份文件。详细依据见本次运行的 science.json、audit.json 和 evidence-check.json。检查范围包括实际 PPTX、模板与证据摘要、页级主张、页数、实际 PDF 及同次导出记录。发生冲突时先打开原文判别是制稿错误还是论文矛盾，按影响最大的页面修改计划，到新目录重建、重导。只剩一次导出时间时保留可用版本。不要用空映射、删引文或伪造回执消除提醒。

用 check.json 内的 review_template 作为本次 review.json 的起点，保留 pptx_sha256 和 pdf_sha256。逐页看真实渲染、查文本与图表、核实讲稿及受众时长要求后，分别将 visual、science、notes 设为 true。用 disposition 记录处理过的具体提示、原文定位、计算与必要的版本说明。uncertainties 数组记录保留的学术限制，无则给空数组。仍影响履约的问题逐项写进 blockers 数组，不能用确认值覆盖。不要沿用旧稿的复核记录。

```sh
python -B "$S/finish.py" plan.json run1 /input/case.json /app/output --review review.json
python -B "$S/verify_result.py" /input/case.json /app/output
```

- 命令会重查文件，复制可编辑源稿及真实预览，按实际 output_contract 校验后最后写 result.json。默认文件为 presentation.pptx 和 presentation.pdf。合同若在 editable_source、export_artifact 用 value 或 const 指定相对文件名则按约定命名。默认状态 complete，兼容部分同义枚举。完整结果保留 content_map、compliance_checks、exceptions、review、scientific_review。严格 JSON Schema 会略去禁止的附加字段。
- 遇到额外字段可加 `--extra extra.json`，文件为补充对象。示例 `{"evidence_map":{"$field":"content_map"}}` 将逐页证据复制给别名字段。不能覆盖自动生成的标准字段。严格合同的异构结构、未支持的命名、额外附件或状态约定需根据真实工单转换，转写时保留核查记录、未决事项、来源与同次导出的文件摘要，务必再运行 verify_result.py 并核实语义。检查合格只表示已实现的规则通过。
- 未确认、存在硬错误、缺真实预览或无导出回执时只允许 partial。若合同要求必备 PDF 或其他字段而无法通过，原运行目录仍保留阶段稿。保留诚实的部分交付，说明工具失败、缺失内容和影响，不得把缺失值指向不存在的文件。混配、错案例、越界路径或陈旧摘要均会停止。
- 目标目录可以预先存在。优先使用空交付目录，脚本会保护已完成的交付。上次为本案例 partial 且已存稿件有匹配摘要时，允许用完整结果升级同名交付。不要混用其他工单目录。脚本不会代为上传、发布或向平台提交。
