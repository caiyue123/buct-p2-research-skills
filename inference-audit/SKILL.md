---
name: inference-audit
description: "对科研表格或 SQLite 做统计分析与结果解读。支持描述、组间比较、配对、相关、简单回归，以及多指标按各自有效样本估计后整族校正。"
---

# 从研究问题到可复核结论

读实际 task.md、/input/case.json、字典和数据。先列出工单要回答的问题、原始 output_contract 字段、文件和单位。保留 case_id、给定方向、估计目标、显著性水平和比较族。按实际输入选择方法，不能从数据集名称猜题。

## 最短执行路径

先识别比较族。**同一设计、多个指标共同校正**时，若要求双侧 Welch、配对 t 或 Pearson 及 Holm 校正和 Bonferroni 同时区间，用 [endpoints.md](endpoints.md) 替代第 2 步。按工单分族，优先复用 family.json 和 report.md。核对逐单位留一是否改变校正判断。合并报告可直接用 `render(data)`，只补工单缺少的内容。单指标、多组两两比较或其他校正方法用下方路线或另做适配。无需重复运行两套程序。

1. 在 /app/work 建 plan.json，按 [plan.md](plan.md) 首例替换来源、观察键、测量字段、单位、分组和方法。只用实际材料。单表无需额外清单。数据库先查表结构、行数、唯一键、缺失与单位，再运行只读 SQL。若平表与数据库是镜像，按键比对后只分析指定来源。真实关联先核对关联前后的键和基数，显式 JOIN 用独立 population 查询核对预期人群。
2. 执行 `python -B /skills/weekly-skill/estimate.py plan.json run1`，每次换新目录。运行需要 Python 3.10+、NumPy、SciPy。读取 receipt.json、interpretation.md 和 results.json。从 unit-map.csv 回查一组原始记录，核对输入行数等于排除行数加贡献读数。不要用读数总数替代独立样本量。检查脚本已执行的复算范围见 recalculated.json。
3. 用读回的结果生成 /app/output/result.json、中文解释和所需表图。results.json 和 family.json 是中间产物，需按原合同映射字段、类型、精度和 case_id。用未舍入值判断。解释先回答问题，再列单位、逐组 n、诊断、统计量、自由度、效应、区间和校正范围。图按需生成，标清坐标单位、分母与误差定义。将输入定位、规则、版本、适用限制及独立复跑所需脚本一并交付。禁止写死本次数值、方向或结论。
4. 从新目录重跑，确认不依赖 /app/work 的临时文件。执行 `python -B /skills/weekly-skill/verify_result.py /input/case.json /app/output`。这是字段与文件检查，逐条处理 manual_review，并从结果回查每项结论的样本数、正负号、p、区间和图表。打开实际图像确认图例、中文和裁切。遇到限制先交可核对成果并写明缺口。

## 会改变结论的选择

- **谁算一个样本**　先区分重复导入、技术重复和配对。重复测量不可当成独立样本。只有字典授权才折叠同键重复、平均技术读数或排除失伴记录。缺失码按列处理，真实零保留。IQR 提示仅复核。报告缺失带来的选择风险。
- **均值差**　独立两组用 welch，配对用 paired 并查差值分布。多组比较均值可用 welch_anova，方差合并有依据时用 anova。Shapiro 和中位数 Levene 只辅助诊断。复核形态、小样本与影响点，不能根据哪个 p 较小切换方法。按要求解释 Holm 检验与 Bonferroni 同时区间可能出现的分歧。
- **分布与关联**　kruskal 比较分布，不能任意解释成中位数差。pearson、spearman、linear 先核对散点、分层、混杂和极端点。合并方向与组内方向分开讲。回归需查残差与影响点。小样本秩相关只有在可交换时才做置换。
- **证据不足**　缺乏推断依据可用 describe。失败时读错误和已有的 partial.json 或样本表，保留可支持的部分，写清阻碍、待确认字段和恢复办法。非显著不等于等效，统计显著不保证实用价值，观察关联不能单独证明因果。若指定检验、图表、分层模型或交付格式超出脚本能力，在工作目录按工单补写并实跑，交付时保留改动。
