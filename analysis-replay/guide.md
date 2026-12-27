# 调用与数据口径

## 最小运行

工作区已有单表草稿时，先用 `python -B /skills/weekly-skill/review_plan.py` [逐项比对草稿和本批原件](#接手已有单表草稿)。从头开始则先运行 SKILL.md 中的 start。

以下命令中的 S 表示技能的安装目录。若环境只有 python3，请用它替换 python。直接试用可在安装依赖后执行 `python -B S/example.py NEW_DIRECTORY`。使用一个不存在的目录。程序创建虚构输入，演示组序写反被标记为 partial，校正后交付，最后读另一批记录复算。示意结果是 3 N 和 4 N。该目录还保留前一稿，便于比较。

Python 3.10+，SQLite 3.33+。标准路径用 NumPy 1.24+、SciPy 1.11+、Matplotlib 3.7+ 与 Pillow 9+，读 xlsx 另用 openpyxl 3.1+，旧版 xls 优先用 xlrd 1.2+（全新环境建议 2.x）。在允许安装的环境中可用下面的命令。实际评测使用已安装的依赖，无需联网或数据库服务。

~~~sh
python -m pip install "numpy>=1.24" "scipy>=1.11" "matplotlib>=3.7" "Pillow>=9"
~~~

另读工作簿时可用 `python -m pip install "openpyxl>=3.1" "xlrd>=2.0"`。若原案例提供完整 JSON Schema，可用 `python -m pip install "jsonschema>=4.20"` 补足约束验证。有外部引用时只提示离线核实，不访问引用地址。所有依赖都使用 PyPI 原包，依照各自许可。不含第三方库源码、外部数据或网络调用。

以下为自造示例。把下面的内容存成 INPUT/measure.csv，把随后的 JSON 存成 plan.json。S、INPUT、WORK 与 OUTPUT 是路径占位符，命令中的目录或文件名可按实际情况替换。输入、工作和输出分开，每次使用空或不存在的输出目录。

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

~~~json
{"input":"measure.csv","key":"id","group":"arm","order":["A","B"],"y":"load","unit":"N","method":"welch","missing":{"load":[-99]},"source":"练习中 load 是有效载荷，-99 表示缺测","design":"每个编号一件独立试样","limitations":"结论只适用于本批"}
~~~

~~~sh
python -B S/run.py start INPUT WORK
python -B S/run.py run plan.json INPUT OUTPUT WORK
python -B S/run.py check OUTPUT INPUT
python -B S/run.py trace OUTPUT 07
python -B S/run.py explain OUTPUT difference
python -B OUTPUT/solve.py INPUT FRESH NEW_WORK
~~~

示意输出为原始 7 行、纳入 6 行，A 与 B 的均值分别为 10 和 7 N，差为 3 N。编号 07 保留原值，排除原因为 missing:load。没有 case.json 时不伪造正式案例编号。练习中可再把 01 的载荷改为 11，在另一个新输出目录复跑，均值差应变成 4 N。

## 接手已有单表草稿

想核对同事留下的候选文件，或避免再次手抄文件名和参数时，先读任务全文、字典和清洗要求。平台上运行 `python -B /skills/weekly-skill/review_plan.py`。它从原件临时重做一次 start，按本批摘要只查看工作区里对应的那份草稿，保留已有文件。先看以下三项。

- `source_plan` 和 `quotes` 指出程序读到了哪些条件。回看原文，特别查有没有漏掉子集、配对、单位、缺测、交付字段等要求。
- `differences` 逐字段对照文件内容与本次摘录，最多列出 16 项。`comparison=review` 时不能直接沿用。必要的人工修订也可能有差异。保留原稿，把确认后的计划另存为 plan.json，按常规命令 run。
- `same` 表示两份计划字段相同。`title_only` 只允许增加一个单行短标题，也要核对它的含义。确认委托、独立性和交付约束后，才能用 `python -B /skills/weekly-skill/review_plan.py --use-reviewed`。该命令重做比较，再用核过的参数运行。若不符合复用条件，退出码为 2，不写结果。运行后查 delivery.status、实际文件与报告，只有 complete 才会自动执行原件重算并返回 verification.check。遇到 partial 要检查 issues。

**在本地试用。** 先在技能目录运行 `python -B example.py tutorial`。使用两个尚不存在的目录 trial-work、trial-result。运行 `python -B run.py start tutorial/input trial-work`，再执行 `python -B review_plan.py --input tutorial/input --work trial-work --output trial-result`。这一步只返回比较结果。打开 tutorial/input 的原件和候选文件，确认要算 A 减 B，-99 是缺测码。在上一条命令末尾加空格和 `--use-reviewed`。示例应得到 6 条有效记录、3 N 和 recomputed。仅在本练习中，试着把 trial-work 下草稿里的组序反过来，再用不带 `--use-reviewed` 的命令，可看到 order 的差异。

该工具只比较能从短单表委托中重建的草稿，文件须为普通 JSON 且不超过 64 KiB。遇到多来源、没有草稿、摘录被截短、任务含糊或另有要求时，按[取数说明](#取数)另写计划。两次摘录可能一起漏掉同一项要求。任何时候都不能用 can_reuse 代替读原文。

## 同一个概率对应两个问题

在本目录运行 `python -B example.py coating --method`，使用一个不存在的练习目录 coating。八件虚构试片分别对应一个时间和一个涂层厚度。打开 input/task.md 和 overview.json，确认委托要求斜率。draft.json 记录了故意选错的相关分析，工作区保留实际初稿。plan.json 是核对后的回归计划。

打开 coating/comparison.json。示例中的 Pearson r 约为 0.9351，按委托应交斜率约为 2.2143 µm/min。两次双侧 p 都约为 0.0006503。查看 output/report.md 中的斜率、区间及残差检查，再从 output/terms.csv 重建估计。使用不同检验、样本、权重、误差模型或无截距回归时，不要套用这里的等式。见[方法说明](methods.md#按研究问题选方法)。

## 逐列分布相同的台账为何得出相反方向

在本目录运行 `python -B example.py copies --copies`，目录 copies 须尚不存在。虚构的签字表与本地转录数据库均有 12 条，每列各取值出现次数也相同。调换两次厚度后，Pearson r 从签字表的 +0.196 变为转录表的 −0.720。看 copies/overview.json 中的 overlap，配对的两列组合只匹配 10 条。打开 copies/output/inventory.csv，核对少两条、多两条及两边行号。重复读数保留，图上共有 11 个位置。没有共同编号时不能唯一恢复哪两件试片应当配对。正式取数只依据示例字典中的签字表，转录表的 r 另列在 copies/comparison.json 中。

## 取数

input、mirror.input、population.input、inventory.input 等文件名相对 INPUT，使用正斜杠。计划里精确的 /input/ 前缀也会按所给原件目录解释，落盘为相对路径以便移机。禁止父目录跳转、任意绝对路径或盘符。start 返回单一 JSON。result_paths 列出能识别的交付字段路径。tables 给出真实列名、少数类别的计数、空值和数据库声明的主外键。声明不保证实际完整性。views 仅列出视图名。instructions 是任务和字典预览。truncated 为真时还有未展示的内容，根据 detail 打开 WORK 中的概况，再对照原件。inspect INPUT 仅作详细文件巡检。

source_options 给出可复制到计划的取数片段，只含实际相对文件名、非空底表名或有数据的工作表名。原件可能有多个版本，先按研究要求确定权威来源。该清单不选择主表、不为测量指派统计角色，也不会执行片段。首行含数字的文本须先查看首行并核对字典，因此不列入片段。若无表头，提供完整的 header 列名数组。清单为空或被截短时仍要读原件。

**字典与观测表分开。** 如果 case.json 的 dictionary 是文件路径，start 的取数选项会排除该文件。可从指定的 UTF-8 CSV、TSV、JSON 以及内嵌 JSON 字典中提取明确的角色。表头可用 name、role、unit 或字段名、角色、单位。JSON 可给行数组，或 columns 下按列名组织。仅识别明确声明，如 primary_key、response、predictor、group、pair_id、reference_only，对应主键、因变量、自变量、分组、配对编号、仅供核对。数值列可标明 missing_code 或缺测码。使用单一字面值。多个码或多种表示需逐项配置和复核。自由描述、复杂格式、电子表格字典和超出预览范围的规则请查原件处理。不要把代码本当一批观测。

**多表预查。** 看到 overlap 就先查 scope。它分别列出参与对照的列数和左右表总列数。fields 标明具体列。name 代表同名，position 代表暂按无表头的列序解释，counts 代表两列在表内各取值频数相同形成的候选。哪怕 same_margins 为真，这些列在同一行的组合也可能不同。match、left_only 和 right_only 按组合出现次数计算。unpaired_left 与 unpaired_right 没有参加比较。只有部分列参与时，match 等于总行数也不能判为整表一致。

预查限 2 至 5 个符合条件的小表，每份文件不超过 5 MB，每表 4 至 6,000 行、2 至 48 列、至多 12 万格，合计至多 24 万格。空值列、常数列、过长字段等跳过。可清楚解析的数值按十进制比较，保留前导零的文本按原字串，尚未处理字典缺测码或单位换算。仅凭频数挑出的对应关系可能偶然相同。必须按字典确认列、粒度、权威性与单位，再用[正式对账](recipes.md#两个导出文件没有共同编号)。没有预查结果不表示两表无关。

对于来源唯一、规模较小的单表，plan_evidence 会摘出任务或字典中的部分明确要求。配对说明中若给出同一编号在两个水平各一次的安排，还要逐个核对编号和水平。指定部分组时只有原文明确只比较这两组且与估计方向相符，草稿才附 include。模糊、矛盾或另有筛选的任务须逐条核对。read 是取数片段，fields 是候选参数，conflicts 与 review 列出尚需判断的地方。quotes 给出出处和可用的行号。文字要求附原文短句，结构化字典按列名、角色、单位或缺测码显示摘要，JSON 的行号可以为空。核对列名、键值唯一性、分组水平、单位和缺测码。程序不按数值分布选择检验。条件语句、多个来源、未说明的列或歧义可能使其留空，也可能漏掉约束。抽取只用于提示，不能据此判断整项研究设计。

只在识别出记录键、主测量、单位、明确要求的方法及该方法的必要字段，且未发现冲突或需要另行确定的子集等要求时，start 才可能在 WORK 写出 draft 指向的候选 JSON。它不会自动执行。next 在完整预览中会提示当前方法应核对的关键字段。逐项核对委托。可直接执行满足要求的草稿。若需补齐筛选、设计前提、局限、跨表口径或交付要求，另存为 plan.json 再运行。工作区已有同名改稿时会保留原稿。原件有任何变化，均需重新核对候选。

分隔表的概览限 20 MB 以内的文件。遇首行有数字时，先看 first_record，再用字典核实 if_no_header 或 if_header 对应的读法。例如首行 001,9.5,A 是观测且字典指定列依次为编号、测量、组别时，加 `"header":["sid","load","arm"]`，核对 ledger.csv 确实保留了编号 001。含年份的合法列名也可能触发提示。运行时默认第一行是表头。概览不能判断缺失机制、权威性、计量含义或独立性。

- CSV 默认 UTF-8，允许 BOM。分隔符用 delimiter，编码用 encoding。无表头时给 header 传列名数组。默认 TSV 使用制表符。保留原始标识符的前导零，不自动转数字。JSON 输入为扁平对象数组，JSONL 每行一个对象。
- 物理空行不作测量。若有空行或嵌入换行，audit.json 记录物理行映射。用 rename 指定读入后的字段改名，例如 `"rename":{"Load (newtons) ":"load"}`。原表头留在来源记录中。映射后的字段名供其他步骤使用。
- xlsx 与 xls 多表给 sheet。旧 xls 仅读取已保存的值，不能验证公式及格式，请先核实。公式、错误单元格、合并表头或依赖显示格式的 ID 需按资料另作核对，不将未计算的值或显示格式当作实测数字。
- 仅在未安装 xlrd 时，旧 xls 才尝试 [内置读取器](biff_values.py)。它参照 [MS-CFB](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-cfb/05060311-bfce-4b12-874d-71fd4ce63aea) 和 [MS-XLS](https://learn.microsoft.com/en-us/openspecs/office_file_formats/ms-xls/) 独立实现，限可信、未加密、值已核实的 BIFF8 矩形表。仅支持普通 v3 容器、普通 Workbook 流、最多 32 张可见工作表、合计 35 万格且原文件不超过 700 万字节。适用于短字符串、常见数字格式和布尔值。单元格公式、日期格式、错误值、超出单条记录的共享字符串及未覆盖的记录类型会中止。表饰、形状、显示格式和批注不当作数据。遇到不支持的格式，请在可信环境用原软件核实后导出值表，并保留原件、字段和转换记录。xlrd 已报告读取错误时不会另换解析器掩盖故障。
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

## 原件与计划冲突

程序核对任务与字典中部分直述的测量列、轴、组序、分析方法、单位、等值筛选与缺失码。任务或字典明确写明仅做校对的读数，或字段角色明确为 reference_only、audit_only、qc_only、validation_only、deprecated 时，会提示核对主测量。单看列名带有 old 或名称相近不会判错。核对结果和文字位置见 audit.json。它不会从文本自动推定研究目的。多终点、自由表述、复杂筛选及否定句仍需逐项辨认。遇到冲突先改计划并重跑。若原文确有歧义，核实后可在 confirm 给对应项写明依据，例如 `"confirm":{"unit":"附表的原始单位已由查询按字典第 2 段转换" }`。可说明 x、y、group、order、method、unit、xunit、where、missing、sql。不得仅为了消除警告而填写。

只读 SQL 会尝试按实际被读取的表定位一个含同名键和读数的底表。能唯一定位且粒度允许时，逐键对照同名组别、筛选字段和读数。查不到唯一底表会记明限制。条件查询、改名、换算、聚合、非唯一主键、大表及多个候选来源需要单独核对。仅凭这一检查不能断言没有漏联。即使结果行数相等，也应另查原始名册，用 population 或 mirror 比对。

## 定位与恢复

运行后先读 result.json 的 status 与 issues，再核对 report.md、ledger.csv、checks.json 和 figure.png。trace 按观测键或汇总单元找原始两侧取值、去留原因、图点和对应的敏感性记录。记录很多时可用 --endpoint 选择指定分析。

分析阶段的统计表 flow.csv 依次给出输入、键处理、条件筛选、组别、有效测量、合格记录和可选汇总。rows 计记录，units 计不同的单元标识，valid_y 计当前阶段可解析且不属于缺失码的测量。前几步尚未执行后续过滤，不能用作最终均值。ledger.csv 的 line 为逻辑行，source_line 为对照来源的逻辑行，reason 记录排除原因。raw.json 存输入所取的投影，原件由持有者独立保留。检查 manifest.json 中的摘要。镜像不可用时没有核对结果，不能把缺证据写成零冲突。

`python -B S/run.py revise PLAN INPUT OUTPUT WORK` 仅用于本工具刚生成的同案初稿。必须能核实原件和交付摘要。发现多余文件、修改或来源变化会拒绝。修订尚不完整时旧稿不动，新结果留在 WORK 的 revision 子目录供检查。完成后旧稿保存在该子目录的 previous。用自写入口、改换原件或接管其他人的结果时改用新目录。单进程操作，跨文件移动无法保证断电时原子替换。计划要放在 OUTPUT 以外。

工作目录 run.json 提供当前阶段、原料摘要、核对和绘图记录。计划有错时先据错误更正。恢复时使用同一 WORK 与新 OUTPUT，取数和统计从原件重新核算。只有图形依赖、代码摘要、版本和点位检查全通过时才复用缓存。内存紧张时串行运行。可在启动 Python 前设置 OPENBLAS_NUM_THREADS=1 与 OMP_NUM_THREADS=1，减少线程开销。污染或缺失的缓存将重绘。不得在多进程间共写同一 WORK。不清空别人的交付目录。

此工具面向可放入内存的可信研究快照。需保护隐私时先在授权范围内投影必要字段，raw.json 会保留查询结果。代码、数据和校验记录须保存在可信环境。摘要可发现意外改动，不作为抵御恶意同时篡改程序和数据的保证。

## 同一份登记册的四个查询

在本目录运行。每条命令都使用一个新建的练习目录。

~~~sh
python -B join_example.py trial
python -B join_example.py annotated --complete-tags
python -B join_example.py changed --reading 6
~~~

[练习程序](join_example.py)写入九条虚构测力记录，05 缺测，04 的读数为 30 N，缺少一条可选标签。每个查询都经 run 计算后再经 check 复算。打开 trial/comparison.json。registry_difference 从完整登记册直接计算。query_difference 和 query_p 由实际查询得到的样本另算。released 和 p 是工具正式交出的字段。changed_or_missing 列出变化或丢失的有效编号。

| 查询 | 初次查询中实际发生的事 | 应怎样处理 |
|---|---|---|
| on | 限定标签的条件放在 ON。8 个有效试件，A 减 B 为 +4.5 N | 如实纳入 04，结果完成 |
| where | 同一个 LEFT JOIN 后写 WHERE t.approved=1。缺失标签无法满足该条件，04 消失，差值为 −0.5 N | 对照登记册发现少了 04，退回核实 |
| inner | 直接用内连接，也丢掉了 04 | 同样退回 |
| swapped | 转录列与主读数列混淆，01 与 03 的读数互换。它们同在 A 组，均值、标准差、样本量和 p 都没有改变 | 根据编号回查原件，找出两处不一致 |

打开每个查询子目录的 plan.json 和 out/queries.sql。对照 out/rows.csv、out/audit.json 的 sql_crosscheck、out/report.md 以及 out/result.json。检查异常时，已计算的统计量保留在 out/statistics.json，不能把它们当成获准交付的结果。再看 annotated 文件夹。给 04 补上标签后，前三个查询在这一批数据上得到一致结果，但后两种写法仍可能在新批次漏行。最后看 changed，04 改为 6 N 后完整登记册的差为 −1.5 N，即使没有发生方向反转也要核对漏行。

若需复查版本差异，可在上面的命令后加 `--skill 另一份可信目录`。该选项执行指定目录的 run.py，只能使用自己信任的安装。复查时应确保接口兼容，比较同一组原件、查询、编号和读数。四个查询刻意省略独立名册，用于单独观察程序能否从底表发现问题。实际有登记册时应按[配方](recipes.md#登记册与可选注释)显式提供 population。底表不唯一或查询已经汇总时不能指望自动核实。

## 维护与兼容

本版日期为 2026-12-27。对比前一版，保留文件、计划和自写入口，新增 start、revise、explain 及可选的分层、来源次数和样本选择核对。review_plan.py 用于单表草稿交接。跨版本复核请使用同一份交付附带的 code 和 solve.py，避免混用模块。新增方法要同步修改计算、独立校验、图表定义和报告。改动后用全新目录跑 example.py，复核示例差值、编号 07 和改数复跑结果。另跑 --method 和 --copies，核对估计量、转录差异和图上的观测次数。查询相关改动还应重跑上面的四个查询及补标签对照。改动草稿生成规则时，按[交接示例](#接手已有单表草稿)核查正常草稿和反序草稿。提交问题时附最小虚构原件、脱敏计划、版本和运行阶段，避免上传受限研究材料。
