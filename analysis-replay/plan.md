# 接口和示例

自制 demo.csv，例中观测单位是独立试样，工单要求比较载荷。相对输入路径以计划所在目录为基准。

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

用入口中本题命令执行。示意结果为 6 条入组、A 均值 10 N、B 均值 7 N。统计模块使用 method，绘图模块使用 plot，单用途脚本忽略另一项。cohort.json 保存查询结果原值、字段、主键、分组、保留的 IQR 提示和逐行去向。analysis.csv 与 summary.csv 给有效观测和分组汇总。记录号为查询结果顺序或去表头后的逻辑行，从 1 开始。

- SQLite 输入用 input 指向文件，另给 `"sql":"SELECT id, arm, load FROM measurements WHERE batch=? ORDER BY id","params":[1]`。选择必要字段，列重名须起别名。提供稳定排序和源键。只读连接仅用于已经确认的查询。活动数据库先用一致快照。文本表默认 UTF-8，允许声明 encoding 与 delimiter。
- y 和可选 x 按数值读取。unit 和 x_unit 用真实单位，无量纲填 1。group、pair 和 key 用原始列名。order 按清除首尾空白后的组名字符串填写，须覆盖所有有效组。key 是观察键列名数组，可为空。重复键默认中止。仅经工单确认才选 duplicates 为 collapse_exact（仅折叠完全相同的同键行）或 retain（保留并注明依据）。pair 是受试者或配对编号，长表键通常包括该列及条件。
- missing 按列声明缺失字符串数组，空值和无效数字按本次分析所需字段排除。bounds 为字典明确允许排除时的闭区间，如 `{"load":[0,null]}`。其他极端值按组内 1.5 IQR 仅作复核提示。不得将缺失变成零。若有多终点，各自建计划，不将无关列的缺失带到其他分析。
- 单位转换、数字脚注、复杂 Excel、长宽表重构、分层缺失或特殊排除政策先按工单做适配，保存原件摘要、变换、行对应和依据。输出 JSON 只允许有限数字。遇到全缺失、退化分布或查询失败，先保留日志，区分不可估与真实零。
