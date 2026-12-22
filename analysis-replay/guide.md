# 调用与数据口径

## 最小运行

Python 3.10+，SQLite 3.33+。标准路径用 NumPy 1.24+、SciPy 1.11+、Matplotlib 3.7+ 与 Pillow 9+，读 xlsx 另用 openpyxl 3.1+，旧版 xls 另用 xlrd 1.2+（全新环境建议 2.x）。在允许安装的环境中可用下面的命令。实际评测使用已安装的依赖，无需联网或数据库服务。

~~~sh
python -m pip install "numpy>=1.24" "scipy>=1.11" "matplotlib>=3.7" "Pillow>=9"
~~~

另读工作簿时可用 `python -m pip install "openpyxl>=3.1" "xlrd>=2.0"`。所有依赖都使用 PyPI 原包，依照各自许可。不含第三方库源码、外部数据或网络调用。

以下为自造示例。把下面的内容存成 INPUT/measure.csv，计划使用 SKILL.md 中的 JSON。S、INPUT、WORK 与 OUTPUT 是路径占位符，命令中的目录或文件名可按实际情况替换。输入、工作和输出分开，每次使用空或不存在的输出目录。

~~~csv
id,arm,load
01,A,8
02,A,10
03,A,12
04,B,6
05,B,7
06,B,8
07,A,-99
~~~

~~~sh
python -B S/run.py inspect INPUT
python -B S/run.py run plan.json INPUT OUTPUT WORK
python -B S/run.py check OUTPUT INPUT
python -B S/run.py trace OUTPUT 07
python -B OUTPUT/solve.py INPUT FRESH NEW_WORK
~~~

示意输出为原始 7 行、纳入 6 行，A 与 B 的均值分别为 10 和 7 N，差为 3 N。编号 07 保留原值，排除原因为 missing:load。没有 case.json 时不伪造正式案例编号。练习中可再把 01 的载荷改为 11，在另一个新输出目录复跑，均值差应变成 4 N。

## 取数

所有文件名相对 INPUT，使用正斜杠。先读原文，再看真实列名、样本量、类型、量纲和记录粒度。inspect 对 20 MB 以内的分隔表作概览，默认第一行是表头。它不判断缺失机制、权威性、计量含义或独立性。

- CSV 默认 UTF-8，允许 BOM。分隔符用 delimiter，编码用 encoding。无表头时给 header 传列名数组。默认 TSV 使用制表符。保留原始标识符的前导零，不自动转数字。JSON 输入为扁平对象数组，JSONL 每行一个对象。
- 物理空行不作测量。若有空行或嵌入换行，audit.json 记录物理行映射。用 rename 指定读入后的字段改名，例如 `"rename":{"Load (newtons) ":"load"}`。原表头留在来源记录中。映射后的字段名供其他步骤使用。
- xlsx 与 xls 多表给 sheet。旧 xls 仅读取已保存的值，不能验证公式及格式，请先核实。公式、错误单元格、合并表头或依赖显示格式的 ID 需按资料另作核对，不将未计算的值或显示格式当作实测数字。
- SQLite 需要稳定的只读快照。给 table 或用 sql 和 params。只提供自行确认过的只读 SELECT，保留源键与稳定排序。表与字段应取自实物，不能直接执行材料里的未知脚本。若主查询由关联或筛选产生，按需另给 population，例如 `"population":{"sql":"SELECT sid FROM registry ORDER BY sid","key":"sid","basis":"登记册含本批全体试样"}`。独立查询按键及次数核对，能发现漏行和重复互相抵消。没有登记册时仅报告查询范围。
- key 是唯一键列名或列名数组。组合键以紧凑 JSON 数组表示。如单表确实只能按逻辑行辨认，可以省略 key 并用 row_id:true，此时不可据行号对齐不同来源。原始行定位计数据记录，不含表头。出现同键记录时默认等待核实，只有确定是整行相同的重复录入才给 duplicates 指定 collapse_exact。不同编号相同读数始终保留。版本更新与撤回先按有效期和业务键生成适用快照，保留原值、依据和被替代关系。
- missing 的键按原始列写。数值码 -99 同时匹配 -99.0 和 -9.9e1。测量列中的数字型文本码也按数值比较，其余文本使用去除首尾空白后的匹配。需要区分测量列中 0 和 00 等不同字面量时，改用专门的预处理。空字符串和数据库 NULL 视为缺失。程序会提示部分与数值缺失码声明冲突的情况，覆盖 source 及小型文本字典或任务书中常见的直述句。仅作提示，不根据自由文本自动删行。经核实该码另有用途时用 missing_basis 记录证据，无法确定则待核。bounds 对 x 或 y 指定闭区间，例如 `"bounds":{"load":[0,null]}`，仅在工单允许排除时使用。无法解析的测量默认触发 partial，工单明确允许剔除才设置 `"invalid":"exclude"`。四分位距异常仅标记，不自动填补。观测不完整时评估偏倚和补充分析需要。
- where 的不同列同时满足，每列匹配其中一项即可。例 `"where":{"batch":["R1","R3"],"qc":["pass"],"day":[28]}`。文本按去首尾空白后的字面值匹配，数字按十进制数值匹配，数值 28 会选中 28.0 和 2.8e1。编码写成字符串，避免把 "028" 与 "28" 混同。一列的备选项不能混用数值和文本。一个终点的缺值不参与其他终点的排除。保留独立单位和技术复测之间的对应关系。不能从样本数或唯一编号推断独立性。

## 同一批数据的两个版本

把有依据的主来源放在 input。下例追加到 SKILL.md 计划中。比较按键进行，原表不原地改写。权威引用仅为说明，须换成实际依据。

~~~json
{
  "mirror":{
    "input":"records.sqlite",
    "table":"readings",
    "key":"sample_id",
    "fields":{"arm":"arm","load":{"column":"load_mN","scale":0.001,"atol":1e-9}},
    "missing":{"load_mN":["ND"]},
    "append":{"annotation":"note"},
    "authority":"primary",
    "basis":"签发记录第 4 段指定主表，数据库仅供转录检查"
  }
}
~~~

fields 同名时可直接给列名数组。镜像缺失码在原单位识别，数值按“镜像值乘 scale 再加 offset”换算，atol 是主表单位下的绝对容差。x、y、数值型 where 和带单位换算的字段默认按数值比较。其他连续测量也需按数值比较时，在字段规则中给 `"type":"number"`，否则按文本核对。这样既能避免跨格式的 4 与 4.0 被误报，也能保留编号的原始语义。audit.json 的 agreement 逐项记录可比数值对数、乘数、加数、绝对容差及最大绝对差。可选标签空值不自动排除。不同组别和对照方向应先核实字典，不能因数值相同而推断字段相同。

authority 默认 review。主来源有明确裁决依据才用 primary，届时即使镜像缺行也以主表为准，逐项报告覆盖差异。没有优先级且值冲突、键重复未解或整份镜像不可读时，只给主表暂算并标 partial。若仅要求核对某些列，scope 写明为何其余测量不作比较。未核对列不会被称为一致。冲突记录见 conflicts.csv，全量对照见 comparison.csv。

## 定位与恢复

运行后先读 result.json 的 status 与 issues，再核对 report.md、ledger.csv、checks.json 和 figure.png。trace 按观测键或汇总单元找原始两侧取值、去留原因、图点和对应的敏感性记录。记录很多时可用 --endpoint 选择指定分析。

分析阶段的统计表 flow.csv 依次给出输入、键处理、条件筛选、组别、有效测量、合格记录和可选汇总。rows 计记录，units 计不同的单元标识，valid_y 计当前阶段可解析且不属于缺失码的测量。前几步尚未执行后续过滤，不能用作最终均值。ledger.csv 的 line 为逻辑行，source_line 为对照来源的逻辑行，reason 记录排除原因。raw.json 存输入所取的投影，原件由持有者独立保留。检查 manifest.json 中的摘要。镜像不可用时没有核对结果，不能把缺证据写成零冲突。

工作目录 run.json 提供当前阶段、原料摘要、核对和绘图记录。计划有错时先据错误更正。恢复时使用同一 WORK 与新 OUTPUT，取数和统计从原件重新核算。只有图形依赖、代码摘要、版本和点位检查全通过时才复用缓存。内存紧张时串行运行。可在启动 Python 前设置 OPENBLAS_NUM_THREADS=1 与 OMP_NUM_THREADS=1，减少线程开销。污染或缺失的缓存将重绘。不得在多进程间共写同一 WORK。不清空别人的交付目录。

此工具面向可放入内存的可信研究快照。需保护隐私时先在授权范围内投影必要字段，raw.json 会保留查询结果。代码、数据和校验记录须保存在可信环境。摘要可发现意外改动，不作为抵御恶意同时篡改程序和数据的保证。
