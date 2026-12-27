# 分析与交付

## 按研究问题选方法

**同一个 p 值可能在回答两个问题。** 同一批完整观测上，带截距的一元最小二乘回归采用通常的同方差标准误时，斜率为零的双侧 t 检验与 Pearson 总体相关为零的常规双侧检验有相同的 p 值。相关系数无量纲，斜率有量纲，数值和解释不能互换。核对变量角色、统计对象、单位与研究设计，不能仅对 p 值。见[爱荷华州立大学的统计讲义](https://pdixon.stat.iastate.edu/stat587/notes/week%2010.pdf#page=5)。可用 [第二个运行练习](guide.md#同一个概率对应两个问题)复核。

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

## 从结果字段回到原始行

每个分析在 evidence.json 留下读取、选择、估计、制图和报告的输入、规则、输出位置与状态。先看其中的 analysis、bindings、issues。字段有特别映射时，按计划里的分析名和引用查找，不能凭两个数字恰好相等确定来源。

~~~sh
python -B S/run.py explain OUTPUT
python -B S/run.py explain OUTPUT estimate.difference
python -B S/run.py explain OUTPUT --endpoint noise
python -B S/run.py trace OUTPUT 07
~~~

第一行复算首个终点的主估计。第二行适用于把 estimate 绑定到 $test 的均值差。第三行按分析名选择终点。第四行按实际编号查看原始读数、规则、去留、图点和可用的敏感性记录。编号含前导零时按文本传入。组合键按紧凑 JSON 数组传入。

terms.csv 一行对应一个分析点或一对，保留编号 id、另一侧编号 linked_id、原表逻辑记录号 source_rows、组别、单元号、读数以及因子 left 和 right。两者乘积为 term。用足够精度把同一 analysis 的 term 相加，可重建下列数值。各组描述则在组内相加。

| 主估计 | 每行怎样进入加和 |
|---|---|
| 两组均值差 | 全体读数先减同一中心。第一组乘本组样本数倒数，第二组取负倒数。相减消去共同中心 |
| 配对均值差 | 每对按规定方向做差，再除以完整对数 |
| Pearson r、Spearman ρ | x、y 分别减均值，再除以各自离均差平方和的平方根，将两项相乘。秩相关先取平均并列秩 |
| 回归斜率 | 两列离均差乘积除以 x 离均差平方和 |
| 经典 F | 每条记录取本组均值与总均值之差的平方，除以组间自由度乘组内均方 |
| Welch F | 对组均值差平方按精度权重加权并分摊给本组各行。权重、加权中心和校正分母保存在统计底稿的 derivation |

每行是固定样本及固定分母下的一项算术分解。删去样本会同时改变中心、标准差、权重与分母，因此不把最大项解读成最有影响力的样本。p、区间和校正概率在 checks.json 中另算。分解只用于可加的主估计。临时估计标明 provisional，未估计或加和数值不稳定时不输出相应明细。

### 主口径与敏感性

- 分层时分别将 x、y 减去同层均值，合并这些余量计算相关。总体离均差乘积和等于各层内部乘积和，再加各层人数乘层均值对总均值的偏差乘积。两项除以总体标准化分母才可相加。去均值相关使用组内标准化分母，不能与层间项直接相加。程序另算余量相关和各层相关。两个变量都须有变异，缺分层码时待核。图最多分色显示六层，更多层看表和总体图。层内一对反例只用于核实“每条都成立”的说法。参见[分组与总体的解释](https://pmc.ncbi.nlm.nih.gov/articles/PMC3740239/)。
- 主分析仅按已有规则筛选。quality.csv 逐列记录空白、按字典识别的缺失、非空唯一值与原值可读数。横轴和响应值的四分位距异常只标记。默认另算一次不计响应值有标记的分析单元时的变化，有配对则移除整对。有多组的纯描述不做这次合并比较。
- 经典方差分析另核 Welch 总体检验。明确要求的去重或附加列完整子集通过 unique_by、observed_only 指定。详见[核对和敏感性](recipes.md#核对和敏感性)。不可据结果挑样本、挑显著检验或暗示缺失随机。设 `"diagnose":false` 可关闭默认补充诊断，此时不要同时指定分层或特别子集。
- 观测编号与独立分析单元可能不同。不能从唯一编号、残差形状或统计检验反推独立性。委托若要求更多检查、其他误差结构或精确检验，按研究设计另写程序。低样本量时强调区间及原始数据，避免把未显著写成相同。参见[多组估计图](https://www.nature.com/articles/s41592-026-03187-7)和[多种可行分析的比较](https://www.nature.com/articles/s41562-020-0912-z)。

## 对接真实约定

- fields 是 result.json 的新增字段树，叶节点用 $ 路径。默认第一终点。例 `"fields":{"estimate":"$test.difference","total":"$input_n","counts":{"used":"$n","first":"$groups.0.n"},"conflict_ids":"$audit.conflict_ids","missing_tags":"$blanks.annotation"}`。先看实际结果，再核对语义、方向、分母。不能把 n、p、t、区间两端等保留含义混写。使用 `$all.终点名.test.p_holm` 取多重校正值，原始 p 始终为 `$test.p`。
- columns 设置第一终点纳入表。可用 id、unit_id、group、x、y、lines，或 raw.列名、mirror.列名。配对宽表与自写入口见 [按工单适配](recipes.md)。聚合后不能用单条 raw 值冒充汇总值。后续终点在 other/终点名 下。图中文字使用 xlabel、ylabel，中文先检查字体。建议提供清楚的短轴名。字体不支持或标签过长时使用短码，图注和 marks.json 保留对应关系。
- files 按用途替换默认相对路径，如 `"files":{"rows":"clean.csv","ledger":"decisions.csv","comparison":"alignment.csv","figure":"fig/main.svg","report":"analysis.md"}`。还可替换 summary、stats、flow、marks 和一元回归的 residuals。输出 SVG 或 PDF 时同名 PNG 用于检查。图源表与逐点图元见 marks.json。可以用 python -B S/run.py check OUTPUT INPUT 重算主统计和逐键结果。检查重读输入并核对输出文件和内容，不能证明字段语义选择本身正确。
- case.json 的 output_contract 可按文件名列出，result.json 和 CSV 以嵌套字段说明或表头约定给出，也可直接给结果字段。也支持 required_fields、required_files、嵌套字段清单和常用 JSON Schema。严格对象可用 additionalProperties 为 false，仅投影声明字段，原始 case_id 始终保留，完整证据另见 evidence.json。`python -B S/contract.py INPUT OUTPUT` 独立检查字段、常见类型、CSV 结构与文件可读性。未安装 jsonschema 时只核常用约束。未解析的要求、自然语言、自定义格式和额外指标须独立对照原文适配。不可把计划或脚本路径当成缺失的科学答案填入。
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

recomputed 为要核对的嵌套结果投影，per_id 形如 `{"01":{"arm":"A","load":8.0}}`，须覆盖该表全部键。浮点容差默认以相对误差衡量，极小概率不适用宽泛的绝对误差。单独运行 `python -B S/audit.py INPUT/case.json OUTPUT` 适用于按文件名列出字段和表头的简单清单，其他形式优先用 contract.py。两者只核文件、字段、表头与部分语法，不能代替独立复算。需要人工核实数据字典冲突、主键含义、研究设计和解读边界。

方法参考 [Nature 报告规范](https://www.nature.com/nature/editorial-policies/reporting-standards)、[Replication](https://doi.org/10.1038/nmeth.3091)、[TARMOS](https://doi.org/10.1016/j.jclinepi.2021.01.008) 与 [FAIR 工作流](https://doi.org/10.1038/s41597-025-04451-9)。本工具的默认选择服从具体任务与研究设计。
