# 接口和示例

## 环境与最小复现

在有标准 sqlite3 模块的 Python 3.10+ 环境中导入下列依赖。离线环境优先使用已安装的版本。需要安装且环境允许时，从 PyPI 或本地镜像执行 `python -m pip install "numpy>=1.24" "scipy>=1.11" "matplotlib>=3.6" "Pillow>=9"`。需要检查 PDF 嵌入字体时另装 PyMuPDF。无需网络服务、密钥或本地数据库服务器。绘制中文应先确认本机有相应字体并给 plot.font 写入字体族名，缺少字体时可用英文标签并附中文图注。

将下列两段分别保存为同目录下的 demo.csv 和 plan.json。自制 demo.csv，例中观测单位是独立试样，工单要求比较载荷。相对输入路径以计划所在目录为基准。

```csv
id,arm,load
A1,A,8
A2,A,10
A3,A,12
B1,B,6
B2,B,7
B3,B,8
```

```json
{"input":"demo.csv","basis":"示例表 1 第三列","key":["id"],"group":"arm","order":["A","B"],"y":"load","unit":"N","design":"independent groups","independence_basis":"示例定义每个 id 为不同试样","method":"welch","plot":{"kind":"distribution","title":"Load by arm","reason":"Separate observed values and group spread."}}
```

把 SKILL 替换为本文件所在目录，在上述两个文件的目录下执行。

```sh
python -B SKILL/run.py plan.json work1 --export delivery
python -B delivery/code/recalculate.py delivery
```

示意结果为 6 条入组、A 均值 10 N、B 均值 7 N，results.json 中 estimate 为 3，图与数值报告见 figure.png、report.md。统计模块使用 method，绘图模块使用 plot，单用途脚本忽略另一项。cohort.json 保存查询结果原值、字段、主键、分组、保留的 IQR 提示和逐行去向。analysis.csv 与 summary.csv 给有效观测和分组汇总。记录号为查询结果顺序或去表头后的逻辑行，从 1 开始。

- SQLite 输入用 input 指向文件，另给 `"sql":"SELECT id, arm, load FROM measurements WHERE batch=? ORDER BY id","params":[1]`。选择必要字段，列重名须起别名。提供稳定排序和源键。只读连接仅用于已经确认的查询。活动数据库先用一致快照。文本表默认 UTF-8，允许声明 encoding 与 delimiter。
- y 和可选 x 按数值读取。unit 和 x_unit 用真实单位，无量纲填 1。group、pair 和 key 用原始列名。order 按清除首尾空白后的组名字符串填写，须覆盖所有有效组。key 是观察键列名数组，可为空。重复键默认中止。仅经工单确认才选 duplicates 为 collapse_exact（仅折叠完全相同的同键行）或 retain（保留并注明依据）。pair 是受试者或配对编号，长表键通常包括该列及条件。
- missing 按列声明。数值列 x、y 的数值缺失码用 JSON 数字，如 `{"load":[-99]}`，同时匹配 -99、-99.00 和 -9.9e1。CSV 中带引号的配置值 `"-99"` 只匹配该文本，按去除首尾空白后的值比较。保留文本编号的前导零。空白和无效数字按本次分析所需字段排除。bounds 为字典明确允许排除时的闭区间，如 `{"load":[0,null]}`。其他极端值按组内 1.5 IQR 仅作复核提示。不得将缺失变成零。若有多终点，各自建计划，不将无关列的缺失带到其他分析。
- 单位转换、数字脚注、复杂 Excel、长宽表重构、分层缺失或特殊排除政策先按工单做适配，保存原件摘要、变换、行对应和依据。输出 JSON 只允许有限数字。遇到全缺失、退化分布或查询失败，先保留日志，区分不可估与真实零。

## 选择方法和图

- method 可选 describe、welch、paired、anova、welch_anova、kruskal、pearson、spearman、linear。推断须写 independence_basis。两组给 order，首组减次组。配对指定 pair，按键匹配，缺对须按工单处理。anova 须给 equal_variance_basis。多组方差分析默认两两比较，若只要总体检验给 pairwise=false。多组关联须给 pool_basis。没有独立性依据时先报告描述结果和限制。
- plot 给 title、reason、kind。distribution 展示分布，interval 展示均值和 error（sd、se 或默认 ci95），scatter 展示关联，trend 用于组内横坐标唯一的有序数据。按需给 xlabel、ylabel、group_label、font（本机可用字体）、width_mm、height_mm、dpi 和 formats 数组（png、pdf、svg）。推断 alpha 与图上固定的 95% 组均值区间分别解释。缺字或刻度重叠时调字体和画布后重跑。
- 运行 `python -B run.py plan.json work1 --export delivery`。新目录 delivery 下有结果、报告、run.json 与 code/。程序从 CSV 复算组均值及主估计或检验量，报告环节另用 SciPy 接口核对 Welch 两组与配对 t 检验的自由度、p 值和区间。SciPy 可用时其他已支持的推断也核对主 p 值和适用的区间，诊断检验和研究设计仍需单查。研究设计须人工核对。复算入口为 `python -B delivery/code/recalculate.py delivery`。重跑时准备原始输入，按 plan.json 所在目录解析相对路径。导出含查询返回行，不复制原数据库。普通平铺输入可用[便携复跑](delivery.md)。导出的 plan.json 逐字节保留运行计划。records.csv 给出原列（raw. 前缀）、纳入状态、数值、排除原因及复核标记。原始空字符串与 SQL NULL 的区分见 cohort.json。

## 关联或有预筛选时

若所有测量都应纳入，标签可缺失，以下片段合入计划。先查看表结构并换成真实表名和键。工单只要交集时用独立的 EXISTS 等表达相应范围。独立查询与主查询应从不同逻辑得到同一目标清单，不能由已筛选结果倒推。

```json
{"input":"study.db","sql":"SELECT m.id, m.arm, m.load, t.label FROM measures m LEFT JOIN tags t ON m.id=t.id ORDER BY m.id","population":{"sql":"SELECT id FROM measures","key":["id"],"basis":"工单要求每个试样一次，标签可空"}}
```

比较发生在排除缺失值之前。键须非空、唯一，复测时用复合键。漏行、额外行和重复会中止并给出示例。查清是关联、筛选还是观测单位错误后修正。没有独立清单时，query_only 仅表示取回行数已知。


## 成对观测与单元影响

```json
{"input":"units.csv","basis":"按记录表只纳入成对终点","pair":"device","key":["device","phase"],"group":"phase","order":["after","before"],"y":"signal","unit":"mV","design":"同一设备前后各一条终点","independence_basis":"不同设备独立","method":"paired","pair_policy":"complete","influence":true,"plot":{"kind":"paired","title":"Signal per device","reason":"Connect readings on the same device."}}
```

先把技术复测按工单归纳为每条件每单元一条。清除不合格行后，complete 会把失去另一端的行标成 pair:incomplete。残留同键同条件多条或出现未声明条件会报错。作图方向从次组连到首组，connections 保存单元、次组记录号与首组记录号。

influence 对 paired 删一整对，对 welch 删一条独立观测。sensitivity.csv 的 records 指向原输入，shift 为新差值减主差值。reversal 只指两者严格异号，近零按浮点容差处理。工单另有口径时，在开启 influence 的计划中增加 `"zero_atol":1e-10`（示例），或以同名参数调用 compare 或 leave_one_out。必须为非负有限数。绝对值小于等于该阈值的主估计或剔除估计视为零，仅影响翻转判断。未指定时取对应观测（配对时用差值）、主估计、各剔除值绝对值的最大值乘 1e-12。结果记录实际阈值。并列极值在报告中举一例，明细保留全部。剔除范围不代替区间，不能据此排除真实观测。仅需统计时可用 SKILL.md 的 compare，字典键在配对设计中两边完全相同，在独立组间互斥。
