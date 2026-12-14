---
name: analysis-replay
description: "把科研数据从只读查询、清洗、统计和绘图连接到同源报告，按检查点恢复中断，防止旧版数字混入。"
---

# 可恢复的多步骤分析

## 字典与纳入人群

先读实际工单、字典、材料和案例。确认数据快照、来源版本、观察单位、分析问题、字段类型、量纲与纳入规则。若有 SQLite，先只读查表结构、行数、主键、空值与分组，按需求用指定库执行真实查询。连接前后检查键基数、丢行和重复放大。若与平表并存，按键比较记录差异，不能拼接两份镜像。相同测量不一定是重复样本，不能靠行数猜版本。缺失、无效、越界先按字典明确处置，原值和来源保留。主键冲突先清楚报告。不得硬编码数据库、组别、结论或假定存在标准答案。

在工作区写 plan.json。[配置说明](plan.md)给出输入、示例和适配边界。cohort.py 保留源行、按列的排除原因和清洗后行号。用内置脚本真实执行后，核对输入数=使用数+排除数，按每个组独立抽算一个数和检查一个边界。附运行命令、参数、依赖版本、使用的脚本、来源定位和变更记录。实际工单需要脚本外的方法时在工作区写适配并实测，禁止为迎合默认值擅改问题。

## 统一执行

1. 明确任务依赖图。读取与清洗由 cohort.py 完成，estimate.py 对相同纳入记录做统计，draw.py 生成图和图元记录，run.py 汇总、校验并生成报告。先识别主结果和必须交付的表、SQL、代码、图、证据。多终点或不同纳入条件分开运行，分别报告分母。
2. `python -B /skills/weekly-skill/run.py plan.json work1`。Python 3.10+、NumPy、SciPy、Matplotlib 3.6+、Pillow，可选 PyMuPDF。专用工作区单写入者。先用 `--stop-after cohort` 核对样本，再去掉此选项恢复。只复用输入、规则、代码及版本均匹配并通过摘要检查的步骤。当前版本见 work1/current.json 的 version，失败时查看 stage 和 error。修正输入或规则后重跑，旧版本保留。禁止从历史目录拼出本次成功结果。
3. method 按设计选 describe、welch（order 指定首组减次组）、paired（pair 按受试者匹配）、anova（需 equal_variance_basis）、welch_anova、kruskal 或带 x、x_unit 的 pearson、spearman、linear。推断需 independence_basis，跨组拟合需 pool_basis。检查独立性、Shapiro 与方差诊断、效应和不确定性。成对差看差值分布，多组 Welch 两两比较的 Holm p 和同时区间分开。小样本秩检验、非线性与聚类需另做适配。禁止凭显著性选择结论。
4. plot 给 title、reason、kind。分布用 distribution，独立组均值用 interval（error 为 sd、se 或 ci95），关联用 scatter，明确有序且同组无重复 x 时可用 trend。可设 font、dpi、width_mm、height_mm 和 formats（png、pdf、svg）。按量纲检查 axes、误差线、图注、组别，打开成图检查裁切。必要时调整工作区代码重新跑。
5. 只在 current.json 状态 complete 时复用该版本。核对 summary.csv、results.json、marks.csv 和 report.md 与源表的主键、n、单位和数值。报告是同源底稿，按实际问题补充结论、实际意义、失效条件、异常影响及后续限制，不能由关联断言因果。交付时保留相对引用、运行脚本、版本和首次失败及恢复日志，换文件名后再次核验。

复跑前后对照 `current.json` 与 `history/`。用 `changed_inputs` 查明是否换了数据、规则、代码或依赖，查看各步 `reused`、`reason`、`invalid` 与实测耗时。只使用状态为 complete 的当前版本。续跑时保留原来的记录，报告哪些文件失效、哪些步骤复用，以及关键结论更新前后的数值。没有计时对照时不声称节省比例。

## 最后交付

在 `/app/work` 运行，核对 `/input/case.json` 的 output_contract、task.md、实际材料和环境权限。把要求的真实成品交到 `/app/output`。按原约定写 result.json，包含真实 case_id、全部字段及正确类型。按允许位置保留来源、状态、变更和未决事项。先留可复核版本再迭代。工具失败要说明具体步骤，未执行的测试不能声称通过。执行 `python -B /skills/weekly-skill/verify_result.py /input/case.json /app/output`，修正路径、必填字段和类型，再按原约定检查嵌套内容与含义。这个脚本只做基础检查。
