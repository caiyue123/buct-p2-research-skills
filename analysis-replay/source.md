# 核对清洗条件和原始读数

普通单表沿用 [基础计划](plan.md)。先查原字段、单位和缺失码。SQLite 以主查询**返回的列名**配置清洗规则，别名和大小写必须一致。原表和镜像对应同一批样本时，先按键比较，只选一个来源纳入分析。

## 清洗规则

下列片段适用于测量列为 `load`、分组列为 `arm` 的计划。示例工单规定只研究 A 和 B 组，载荷 −99 表示缺失，允许值为 0 至 100，边界可取。

```json
{
  "y": "load",
  "group": "arm",
  "include_groups": ["A", "B"],
  "missing": {"load": [-99]},
  "bounds": {"load": [0, 100]}
}
```

- 不限组别时省略 `include_groups`。指定时须有 `group`，组名用非空字符串，去掉首尾空白后不能重复。范围外的行保留在 records.csv，记为 `arm:outside_scope`，不参与后续判重和清洗。允许某组本批未出现。`order` 仍须与最终有效组一致。
- `missing` 仅用于本次的 y、x、group、pair 或 key 字段，值为文本或有限数字组成的数组。CSV 测量列的数字码 `-99` 也匹配 `-99.00`，文本码 `"-99"` 按去除首尾空白的文本比对。文本编号保留前导零。未配置时仍检查空白和 NULL。分析键缺失会中止，先查清观测身份。
- `bounds` 仅用于 y 和 x。两个端点按下限、上限排列，均包含在内，设为 `null` 表示该端无限制。先识别缺失，再检查数值及范围。工单未授权按范围排除时省略该项。

在 cohort.json 查看 `log.rule_audit`。每项保留规则类型、字段、配置、命中数 `hits`、因该规则排除的条数 `excluded`、记录号 `records` 和对应键 `keys`。键顺序取计划的 key，缺省时沿用 population.key。无键时按记录号定位。自动排除的空白单列为 `blank`，只有显式配置空字符串时才算作缺失码命中。零命中可正常运行。多项命中同一条记录时，按 `log.excluded` 逐条统计总排除数，不能相加各规则的计数。

## SQLite 按键核对关键列

示例中每次访视对应一行，权威表 raw 的主键是文本编号和访视序号。读取原始毫米数时先识别 −99，再换成厘米。附加标签可空，标签表漏行不应让读数消失。以下完整计划可按实际库和工单改写。

```json
{
  "input": "lab.db",
  "basis": "原表 mm 为毫米，-99 为缺失，按次报告厘米读数",
  "key": ["id", "visit"],
  "group": "arm",
  "y": "distance",
  "unit": "cm",
  "design": "每次访视一行，仅描述观测分布",
  "method": "describe",
  "plot": {"kind":"distribution", "title":"Distance by arm", "reason":"Show the observations by visit group."},
  "sql": "SELECT r.id, visit, mm, CASE WHEN mm=-99 THEN NULL ELSE mm/10.0 END AS distance, arm, tag FROM raw r LEFT JOIN tags t ON t.id=r.id ORDER BY r.id,visit",
  "population": {
    "basis": "工单指定 raw 是本批全部访视的原始记录，标签仅用于注释",
    "sql": "SELECT id, visit, NULLIF(mm,-99)*0.1 AS cm, arm AS label FROM raw",
    "key": ["id", "visit"],
    "values": {
      "distance": {"ref":"cm", "unit":"cm", "transform":"mm 除以 10", "atol":1e-10},
      "arm": "label"
    }
  }
}
```

1. 按工单独立写 `population.sql`，可设 `population.params`。与主查询使用同一只读快照和同名键。先对全体键检查遗漏、重复、额外记录，再按键检查指定列，之后才筛组和清洗。两边顺序可以不同。
2. `values` 的键为主查询列，值可直接写权威查询列名，或在对象中以 `ref` 指定。两条 SQL 自行投影为同一单位。`transform` 和 `unit` 记录换算及比较单位，程序不会执行描述文字。若声明单位，须与相应测量列已填的 `unit` 或 `x_unit` 一致。
3. 数值默认精确相等。有依据时显式设置非负有限的绝对容差 `atol` 或相对容差 `rtol`。差的绝对值不得超过 `atol + rtol × |权威值|`。文本逐字比较，`"01"`、`"1"` 和数字 1 各不相同。NULL 只与 NULL 相等。
4. 在 `log.population.values` 核对实际比较的字段、逐字段核查数 `checked` 和两边均为 NULL 的次数 `null_pairs`。发生冲突时流程中止，错误列出冲突单元格总数和最多四例的记录号、键、字段及两侧值。回查原表、版本和换算，先解决差异再运行。

未提供 `values` 时，`matched` 仅说明样本键吻合。没有独立清单时省略整个 population，`query_only` 只说明实际查询行数。两条查询可能共享同一错误，仍需用字典、工单和原始记录核实来源选择及转换。
