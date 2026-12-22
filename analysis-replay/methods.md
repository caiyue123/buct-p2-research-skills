# 分析与交付

## 按研究问题选方法

用 design 说明独立单元、配对和抽样依据，用 limitations 限定结论。两者都应能在更换数据后继续成立。用户只要描述时用 describe。未建立推断条件时，应先给可支持的描述，不自动剔除极端值或检验所有组合。

| method | 特定输入和含义 | 主要结果与检查 |
|---|---|---|
| describe | y、unit，可选 group | n、均值、样本标准差、线性插值四分位数、全距端点 |
| welch | group、两组 order | 两独立组均值差、Welch 自由度、双侧 p 与区间。检查分布与方差，不用前提检验自动切换方法 |
| paired | group、两组 order、pair 列 | 按配对键对齐后做差值 t 检验。只纳入完整对，n 指对数。先确认允许按完整对分析 |
| anova | group，建议明确 order | 经典单因素总体 F 检验，右尾 p、η²，结合组标准差和 Levene 诊断讨论齐性 |
| welch_anova | group | 方差不等、组间独立且适合比较均值时可用 Welch 总体检验 |
| pearson | x、xunit | 线性相关、双侧 p，n 大于 3 时给 Fisher 变换区间 |
| spearman | x、xunit | 平均并列秩的单调相关、双侧大样本近似。小样本需要时按抽样设计另做置换 |
| linear | x、xunit | 有截距一元最小二乘，斜率区间、残差和 R²。不能推断因果或样本外表现 |

全部指定 y、unit。缺单位写明未知，不造单位。组别按原始文本写。order 只规定顺序，include 明确筛选，例如 `"include":["1","2"],"order":["2","1"]` 表示仅比较两组，差值为 2 减 1。配对记录的观测键可写 `"key":["device","phase"],"pair":"device","group":"phase","order":["after","before"]`。

技术复测需已知各单元内部的汇总原则。用 subject 和 aggregate（mean 或 median）对每个单元先合并，再在单元层面比较。单元跨组时停止正式推断。多层嵌套、重复测量模型、有删失结局、复杂抽样、组间权重不同或多个预测变量请走自写路径。

两组比较可加 sensitivity:true，按独立单元逐一留出，比较估计与可计算的单项区间。若同一批试样的响应值存在冲突，固定分组和样本时给出各争议值的贡献。组一的变化量为读数差除以组一样本量，组二取反，配对两侧分母均为完整对数。把所有负贡献和所有正贡献分别加到主表估计，即得到逐条独立选值时的可达两端。该范围用于来源诊断，与抽样置信区间分开。组合还需要服从具体版本规则。方向可翻转时，对相反贡献按绝对值从大到小累加，直到严格反号。固定条数时这个顺序产生最大的反向变化，因此第一次翻转所需的条数最少。只达到零不算反号。分组、人数或适用性可能改变时，不套用这个范围。不得以此选显著结果。

多组方法可用 pairwise:true，对独立样本作全体两两 Welch 比较，各个对比之间可共享组。组对 p 按 Holm 校正。按声明顺序重算组对、方向、n、差值、t、自由度、单项区间和校正概率。当某一组对不可估时，整组比较待核。若可估计的组对不超过 10 个，图中另列差值和单项区间。alpha 默认 0.05，置信区间均为单项区间。多个终点使用 analyses 数组。例为同一批仪器的两个重复测量指标。各自按终点选择完整对，用 family 指定 holm 或有依据的 unadjusted，不能分析结束后挑选家族。

~~~json
{
  "input":"devices.csv","key":["device","phase"],"source":"设备台账第 1 表",
  "design":"不同设备独立，同一设备的两期配对","limitations":"只描述完整配对，需核实失访原因",
  "missing":{"load":[-99],"noise":["ND"]},"family":"holm",
  "analyses":[
    {"name":"load","method":"paired","y":"load","unit":"N","pair":"device","group":"phase","order":["after","before"]},
    {"name":"noise","method":"paired","y":"noise","unit":"dB","pair":"device","group":"phase","order":["after","before"]}
  ],
  "fields":{"load_result":"$all.load.test","noise_result":"$all.noise.test"}
}
~~~

分组方差分析、相关与回归在资料允许时，另做一次来源替换诊断。固定样本、筛选和分组，只把纳入行中确实有争议的 x 或 y 换成已转换的第二来源读数，保留容差内的主表值。报告新旧统计量和未纳入的冲突，见 statistics.json 的 substitution。两侧范围不全、涉及筛选或组别变动、单侧测量缺失、需要复测汇总或核对不完整时放弃该诊断。它只描述一个情景，不代表所有可能取值或主结论。

线性回归另给 residuals.csv，保存每条记录的拟合值、残差、杠杆值、残差除以残差标准误 s 的结果及正态理论分位数。样本量 n 下，s 用残差平方和除以 n − 2 再开方。按有序残差的序号 i（从 1 起算）取标准正态的 (i − 0.5) / n 分位数。图形只作诊断。按自变量中位数分两段比较残差散布，任一段不足两条则略去。保留原始模型，不按残差自动删除记录。参见 [Nature Methods 回归诊断](https://www.nature.com/articles/nmeth.3854)与 [NIST 说明](https://www.itl.nist.gov/div898/handbook/pmd/section4/pmd44.htm)。

数值计算使用双精度。两组比较先移去共同偏置，配对差由可回写的十进制读数求出。若已按原始十进制读数精确计算固定来源组合的组差，检验和区间沿用其主表估计，另用浮点路径复核。相关检验使用残差平方和与总平方和之比，减少接近完全相关时的减法误差。该比值不超过 64 倍双精度相对间距的平方时按当前精度的完全相关处理，相关检验给出极限值，普通回归斜率推断暂停。极小尾概率可能下溢，报告中不把它解释为绝对不可能。超出双精度或原始精度影响判定时，回到原始字面数另作精确复核。

## 对接真实约定

- fields 是 result.json 的新增字段树，叶节点用 $ 路径。默认第一终点。例 `"fields":{"estimate":"$test.difference","total":"$input_n","counts":{"used":"$n","first":"$groups.0.n"},"conflict_ids":"$audit.conflict_ids","missing_tags":"$blanks.annotation"}`。先看实际结果，再核对语义、方向、分母。不能把 n、p、t、区间两端等保留含义混写。使用 `$all.终点名.test.p_holm` 取多重校正值，原始 p 始终为 `$test.p`。
- columns 设置第一终点纳入表。可用 id、unit_id、group、x、y、lines，或 raw.列名、mirror.列名。配对宽表与自写入口见 [按工单适配](recipes.md)。聚合后不能用单条 raw 值冒充汇总值。后续终点在 other/终点名 下。图中文字使用 xlabel、ylabel，中文先检查字体。建议提供清楚的短轴名。字体不支持或标签过长时使用短码，图注和 marks.json 保留对应关系。
- files 按用途替换默认相对路径，如 `"files":{"rows":"clean.csv","ledger":"decisions.csv","comparison":"alignment.csv","figure":"fig/main.svg","report":"analysis.md"}`。还可替换 summary、stats、flow、marks 和一元回归的 residuals。输出 SVG 或 PDF 时同名 PNG 用于检查。图源表与逐点图元见 marks.json。可以用 python -B S/run.py check OUTPUT INPUT 重算主统计和逐键结果。检查重读输入并核对输出文件和内容，不能证明字段语义选择本身正确。
- case.json 的 output_contract 可按文件名列出，result.json 和 CSV 以嵌套字段说明或表头约定给出，也可直接给结果字段。通用工具核对存在性和常用统计量角色。自然语言、JSON Schema 和自定义类型约束需要另行核对。只允许精确字段集、定制格式、不同语言或额外指标时，用独立入口在输出前适配并自查。不可把计划或脚本路径当成缺失的科学答案填入。
- 可用函数 `run.run(plan_dict, input_dir, out_dir, work_dir)`。在自写入口中传入字典，不要求计划文件位于特定目录。标准交付的 solve.py 读取随附计划，INPUT 必须包含同一结构的原始文件。若先自写预处理，需一起交付该步骤并由顶层入口调用。

## 自写脚本

不强制重写已有工作流。把 S 加入模块搜索路径，按需导入 sources.table 或 audit。不同命名时可只带 audit.py。用原始记录按另一种思路独立复算关键值和每个键，避免两次共用同一份筛选错误的中间表。

~~~python
from pathlib import Path
import audit
out = Path("output")
# recomputed 和 per_id 来自你对实际输入的第二次计算，必须先定义
audit.match(audit.load(out/"result.json"), recomputed)
audit.by_key(out/"rows.csv", "id", per_id)
audit.inspect_case("input/case.json", out)
~~~

recomputed 为要核对的嵌套结果投影，per_id 形如 `{"01":{"arm":"A","load":8.0}}`，须覆盖该表全部键。浮点容差默认以相对误差衡量，极小概率不适用宽泛的绝对误差。单独运行 `python -B S/audit.py INPUT/case.json OUTPUT` 只核文件、字段、表头与部分语法，不能代替独立复算。需要人工核实数据字典冲突、主键含义、研究设计和解读边界。

方法参考 [Nature 报告规范](https://www.nature.com/nature/editorial-policies/reporting-standards)、[Replication](https://doi.org/10.1038/nmeth.3091)、[TARMOS](https://doi.org/10.1016/j.jclinepi.2021.01.008) 与 [FAIR 工作流](https://doi.org/10.1038/s41597-025-04451-9)。本工具的默认选择服从具体任务与研究设计。
