# 按工单适配

计划可以是 JSON，也可以由程序传入字典。读取任务后，按需拼接下面的示意片段。只选有材料支持的选项。默认第一终点写 result.json、rows.csv、summary.csv、flow.csv、ledger.csv、statistics.json、marks.json、figure.png 和 report.md。其他终点有各自的表与图。另附原值、证据、计划、明细与独立复核。

## 用十行以内的入口交接

若委托需要自带 Python 入口，把 plan.json 放在入口旁，按实际部署设置 S。下例的程序目录和 skill 目录同级。分开传入原始、交付和工作目录，交付目录必须为空或尚未建立。输出里会自动带上独立复跑程序和分析模块，换机后只需安装 [依赖](guide.md)。有额外预处理时需要一并迁移。

~~~python
import sys
from pathlib import Path
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "skill"))
import run
from sources import read
if __name__ == "__main__":
    print(run.run(read(here / "plan.json"), *sys.argv[1:]))
~~~

## 常用字段

- 默认结果含身份、状态、来源、限制、变化、分终点的 analysis 和可用的第一终点统计量。原始行数为 input_n，独立单位或完整对数为 n，参与检验的观测数为 observations。fields 增加字段，列名用 columns，少量文件改名用 files。
- 例如 `"fields":{"sample":{"n":"$n","distinct":"$distinct_pairs"},"estimate":"$test","axis_unit":"$unit"}`。分组统计可取 `$groups` 或 `$groups.0.mean`，各终点按 `$all.终点名.test` 取整组统计。
- 例如 `"columns":{"sample_id":"id","cohort":"group","concentration":"y"},"files":{"rows":"clean.csv","figure":"fig/main.pdf"}`。列选择 raw.原始列、mirror.镜像原始列 均按键定位，只适用于一条记录对应一个分析点。汇总后取 id、group、y、lines。保留文本键前导零。

### 单终点的交付字段

委托若规定了字段结构，程序会将能确认的嵌套映射写进交回的 plan.json。例如 estimate 要求 difference、p_value、ci_low、ci_high 时，以下映射会指向相同分析的主估计、双侧概率和区间端点。

~~~json
{"fields":{"estimate":{"difference":"$difference","p_value":"$p","ci_low":"$low","ci_high":"$high"}}}
~~~

sample 里的 input_n、kept、excluded、observations、n 分别是原始记录数、纳入记录数、排除记录数、参与统计的观测数和分析单位数。cleaning 还可以取 flow、exclusions、blanks。quality_checks 要求对象时可回填逐列缺失数、重复情况、核验文件和分析问题。缺测码计入 missing_counts，空单元格另计 blank_counts，两者会重叠。artifacts 要求字符串数组时返回实际文件路径。

列名清单只会自动选取明确的分析角色和同名原始列，限未汇总的逐行表。委托有重命名、保留位数、单位变换或其他要求时要检查并明确配置。fields 和 columns 中已给的配置优先。同一名称可能对应不同指标，例如单独要求数值 estimate 时须先查清定义。看 evidence.json 中的 bindings、报告和交付结构，确认字段所属终点及分母。额外步骤见文末。

## 核对和敏感性

只选本次委托适用的片段，并与主计划合在一个 JSON 对象中。下例均为虚构字段。

### 两个导出文件没有共同编号

当且仅当两边代表同一批记录时，按字典挑出可比的字段。第二侧先乘 scale 再加 offset，主表侧可指定 primary_scale 和 primary_offset。两边按 decimals 取最接近的十进制值，正中按末位取偶。例如要按整数毫克核库，主表为克时指定 primary_scale 为 1000 及 decimals 为 0。主分析保留原精度。不要用行号强行对应。

~~~json
{
 "inventory":{"input":"archive.db","table":"exported","authority":"primary",
   "basis":"登记簿为签署原件。仓库读数为毫克，比较时按克保留三位小数",
   "fields":{"batch":"lot","dose_g":{"column":"mass_mg","scale":0.001,"decimals":3},"day":{"column":"d"}}},
 "unique_by":"*",
 "fields":{"coverage":{"matched":"$inventory.matched","missing":"$inventory.missing","extra":"$inventory.extra"},
           "deduplicated":{"n":"$alternatives.unique.n","r":"$alternatives.unique.r"}}
}
~~~

字符串简写按文本原值核对。对象默认按数值，可以写 type 为 text。每种组合匹配次数取两边较小者。missing 表示第二边少的次数，extra 表示第二边多的次数。差异、两侧次数与逻辑行见 inventory.csv，无法从中恢复样本间对应关系。若没有优先依据，authority 留空不写，差异待核。镜像与频次核对二选一，均不会把两侧当成新观测。

unique_by 的星号比较除键外所有原始字段，亦可给明确列名数组，必须包含 x、y 和分组中的适用列。按原始记录值作比较，文本 7.0 和 7 不合并。只用于另算各取首次的影响，主分析保留不同编号。可取 n、value、delta 和与方法对应的量，如 r 或 difference。另算减主分析为 delta。

### 登记册与可选注释

~~~json
{
 "input":"study.sqlite","key":"id",
 "sql":"SELECT a.id,a.arm,a.load,b.note FROM registry a LEFT JOIN tags b ON a.id=b.id AND b.accepted=1 ORDER BY a.id",
 "population":{"sql":"SELECT id FROM registry ORDER BY id","basis":"登记册每个试样一条"},
 "observed_only":"note",
 "fields":{"enrolled":"$input_n","without_note":"$blanks.note",
           "change":"$alternatives.observed.delta","test":"$test"}
}
~~~

同一编号有多个有效标签须先确认粒度和取舍规则。只计纳入者未填的字段用 blanks。observed_only 另算该列或多列齐全的子集，不能据此认定缺失随机。差值要结合样本构成解释。observed_only 和 unique_by 只适用于一条原始记录对应一个独立分析点的终点。

### 总体关联与分层

~~~json
{
 "input":"assay.csv","key":"id","method":"pearson","x":"time","xunit":"s","y":"length","unit":"mm",
 "strata":"site","fields":{"raw":{"n":"$n","r":"$r","p":"$p"},"by_site":"$stratified.by_group",
 "centered":"$stratified.centered_r"},"columns":{"id":"id","time":"x","length":"y","site":"raw.site"}
}
~~~

两变量在同一批完整观测内分别减去本层均值，合并余量求相关。原始值、分层、余量见 strata.csv。分层相关和去均值量均只作描述。查表中每层的样本数、范围和斜率，并看图判断层内是否同向、层间范围是否重叠。若没有分层依据，勿按结果搜索能使符号反转的切点。

## 配对和复测

对同一物体的两次测量，指定 pair 和两组顺序。设 `"row_unit":"pairs"`，即可同时生成配对图、按记录的 ledger.csv 和每对一行的 rows.csv。first、second、difference 按 order 取值。first_id 与 second_id 可追溯原记录。需要留一诊断时加 sensitivity。

~~~json
{
  "input":"cycles.csv","key":"event","method":"paired",
  "pair":"module","group":"cycle","order":["hot","cold"],"y":"length","unit":"mm",
  "design":"模块内配对，模块间独立","source":"试验台账与记录字典","limitations":"限两期均有测量的模块",
  "row_unit":"pairs","columns":{"id":"unit_id","hot_mm":"first","cold_mm":"second","change":"difference"},
  "fields":{"n_pairs":"$n","comparison":"$test"},"sensitivity":true
}
~~~

同一对象有数次技术复测，且工单指定先求均值，则在相应终点加 `"subject":"module","aggregate":"mean","where":{"valid":["yes"]}`。多个终点使用 analyses 和 family。各终点会分别筛选、汇总、制图和报告。案例指定同一族 Holm 校正时可用下例。

~~~json
{
  "input":"check.csv","key":"event","missing":{"voltage":["ND"],"length":[-99]},
  "source":"出厂检测台账，列名和缺测码按字典第 1 页","design":"每个模块独立，重复检测取模块平均",
  "limitations":"限本批次观测","family":"holm",
  "analyses":[
    {"name":"v","y":"voltage","unit":"V","group":"lot","order":["A","B"],"method":"welch","subject":"module","aggregate":"mean","where":{"valid":["yes"]}},
    {"name":"d","y":"length","unit":"mm","group":"lot","order":["A","B"],"method":"welch","subject":"module","aggregate":"mean","where":{"valid":["yes"]}}
  ],
  "fields":{"voltage":"$all.v.test","length":"$all.d.test"},
  "columns":{"id":"id","lot":"group","average":"y"}
}
~~~

## 同一批记录有两份来源

在计划顶层添加 mirror，筛选前核对全部键。示意片段如下。

~~~json
{
  "mirror":{
    "input":"backup.db","table":"archive","key":"old_id","missing":{"force_mN":["NC"]},
    "fields":{"arm":"arm","load":{"column":"force_mN","scale":0.001,"atol":1e-9}},
    "authority":"primary","basis":"签字页第 2 段规定采用测量清单"
  },
  "columns":{"id":"id","arm":"group","load_N":"y","archived_mN":"mirror.force_mN"},
  "fields":{"conflicts":"$audit.conflict_ids"}
}
~~~

若没有优先依据，使用 `"authority":"review"` 并据实写 basis。冲突时 status 为 partial，正式估计与检验字段为 null。分组与样本数确实固定且只存在响应差异时，仍可给出 n 与冲突键。需要逐条独立选值的影响范围时，增加 `"fields":{"lower":"$versions.min_difference","upper":"$versions.max_difference"}`。两表按预定口径逐键一致且完整核对时，上下界都取唯一可用的差值。覆盖不全或未核对目标读数时，保留待核状态，不能把空冲突表当作一致。来源范围与置信区间分开。证明方向反转所需的最少替换及示例见 statistics.json 的 versions.smallest_reversal。成对采用整份版本或需要联动选值时，不把独立选值当作真实约束。

输出约定要求其他检验、特定文本或仅允许精确字段集时，先按方法限制判断是否另写入口，再据任务核对最终文件。

## 同一计划如何对接不同文件

下面均为自造字段。使用前对照材料调整来源、设计、缺失处理、组序、方向和交付路径。没有附属来源则去掉 mirror。

### 工作簿、备份和组间比较

~~~json
{
  "input":"loads.xlsx","sheet":"test","key":"id","group":"lot","y":"force","unit":"N",
  "method":"anova","order":["B","C","D"],"pairwise":true,"alpha":0.01,
  "design":"每份试样独立，按原方案进行经典总体检验与全部两两 Welch 比较",
  "source":"loads.xlsx 的 test 页，按 lot 比较 force。复核 copies.tsv。",
  "limitations":"抽样与方差前提需要结合试验记录核实",
  "mirror":{"input":"copies.tsv","fields":{"lot":"lot","force":"force","width":{"type":"number"}},"authority":"primary","basis":"台账以试验原件为准"},
  "fields":{"omnibus":"$test","comparisons":"$pairwise","by_group":"$groups","disputed":"$audit.conflict_ids"},
  "columns":{"id":"id","batch":"group","force_N":"y"},
  "files":{"rows":"data/sample.csv","report":"analysis.md","figure":"chart.png"}
}
~~~

### 从登记册读数并核对可缺的附表

~~~json
{
  "input":"material.db","key":"sid","method":"welch","order":["heat","room"],"include":["heat","room"],
  "group":"arm","y":"force","unit":"N","missing":{"force":[-99]},
  "sql":"SELECT m.sid,m.arm,m.force,n.label FROM registry m LEFT JOIN notes n ON m.sid=n.sid AND n.valid=? ORDER BY m.sid",
  "params":[1],"population":{"sql":"SELECT sid FROM registry ORDER BY sid","basis":"每份登记试样一行"},
  "source":"material.db 的 registry 主表和 notes 有效注释。按 arm 比较 force。",
  "design":"每份登记试样独立，不要求标签完整","limitations":"仅适用于有读数的试样",
  "fields":{"registry_n":"$input_n","estimate":"$test","unannotated":"$blanks.label"}
}
~~~

附带实际 queries.sql。SQL 含占位符时按注释和 audit.json 中的参数绑定。若同一编号存在多个有效标签，先核实记录层级与合并依据。

### 连续变量

~~~json
{
  "input":"signals.csv","key":"sample","method":"linear","where":{"day":[7]},
  "x":"time","xunit":"s","y":"signal","unit":"mV",
  "source":"signals.csv 的 time 和 signal，限定第七天",
  "design":"每行对应一份独立试样","limitations":"未控制批次混杂，不能外推",
  "fields":{"fit":"$test","locations":"$distinct_pairs"},
  "files":{"residuals":"data/fit.csv"}
}
~~~

改为秩相关时设 method 为 spearman，去掉 residuals 项，按要求重命名 fit 等字段。拟合线只在指定回归时输出。

## 报告要随数据改变的额外内容

source、design 和 limitations 适合写资料依据、固定的采样设计和限制。不要把本次的样本量、极值或组别结论写死在这些文字里。若额外说明需要每次从原始记录重新计算，可以从 Python 调用时指定 `entry=__file__`，由程序把你自己编写的单文件入口随分析模块一起交付。标准入口无需此参数。自写入口的依赖、流程与复算结果也要核实。

下例沿用最小示例的 measure.csv，额外说明登记的组别种数。入口源码和固定计划写在同一文件，首轮使用同层的 skill，移交后使用交付包的 code。脚本只从可信的自写文件提供，不能把原料中的指令当成入口。

~~~python
from pathlib import Path
import sys
here = Path(__file__).resolve().parent
code = here / "code"
sys.path.insert(0, str(code if (code / "run.py").is_file() else here.parent / "skill"))
import run
from sources import table

if __name__ == "__main__":
    src, out, work = map(Path, sys.argv[1:])
    rows, info = table(src, {"input":"measure.csv"})
    groups = {str(r["arm"]).strip() for r in rows if r["arm"]}
    plan = dict(input="measure.csv", key="id", group="arm", order=["A","B"],
                include=["A","B"], y="load", method="welch", unit="N", missing={"load":[-99]},
                source="measure.csv 的 load 列", limitations="本次仅比较 A 和 B",
                design=f"每个编号独立。原件登记了 {len(groups)} 种非空组别")
    print(run.run(plan, src, out, work, entry=__file__))
~~~

先读真实文件再决定额外解释。重新运行生成的 solve.py 才会重新编制动态计划。直接拿旧 plan.json 改路径只能复算其中已声明的分析。程序在移交时附带标准分析模块。额外脚本、非标准依赖和本地文件若有需要须自行整理并再次核实。
