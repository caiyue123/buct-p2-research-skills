# 独立单位、观测日程与格内比例

这些函数适用于长表。若给定的估计量、图型、外观或数据字典不同，请调整实现并检查成品。函数返回未舍入的行字典列表，调用方保留原始文件、数据字典、转换规则和可重跑程序。每次先核对行主键、排除理由与单位。默认不排除任何非空数值，数值缺测码用数值元组，valid 为逐行判断函数。先据调查设计明确分组顺序，不从字母排序推断先后。

```python
import csv, sys
from pathlib import Path
sys.path.insert(0, "/skills/weekly-skill")
from study import paired, scheduled, fractions, publish

def load(file):
    with Path(file).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

rows = load("readings.csv")
ok = lambda r: r["status"] == "kept"
v, units = paired(rows, ["A", "B"], group="arm", subject="plate", stage="visit",
    levels=("before", "after"), y="reading", valid=ok, codes=(-99,), key="record_id")
publish("paired", v, "panel", title="Change in load", axis="After minus before (N)",
    source="readings.csv", trace=units, note="Only kept readings with known load entered each phase.")
```

- `paired` 在每个组内按试件、阶段先取技术重复的均值。后减前，每件等权。完整配对数少于 2 时不计算区间。仅适用不同单位相互独立、均值 t 区间有依据的情形。单位键由组别与试件共同组成，不处理同一受试者跨组依赖。v 含 group,n,total,mean,low,high。units 保存试件级有效次数和差值。
- `v = scheduled(load("plan.csv"), rows, groups, group="station", x="day", y="value", valid=ok, codes=(-99,))`。两表组别与时间列同名，计划表每个数值时点唯一，观测表至多一条。拒绝计划外或多条记录。v 含 group,x,value,previous,state，previous 是上一相连时间，缺测及时点不相连时留空。state 区分 absent、invalid、observed。`publish("scheduled", v, "profile", title="Voltage by station", axis="Time (d)   /   Voltage (V)", x_unit="d", unit="V", source="plan.csv and readings.csv")`。图上方的叉号独立标记计划缺测，标出实测峰值与全部并列时点，跨站用共尺度。计划缺口很多时需另配表。
- `v = fractions(rows, groups, columns, group="type", column="side", y="success", valid=ok, codes=(-99,), key="record_id")`。按给定两轴顺序保留所有组合。v 含 group,column,total,n,hits,pct，pct 为格内有效二元观测的成功百分比。`publish("fractions", v, "matrix", title="Success by type and side", axis="Success (%)", source="readings.csv")`。色标固定 0 至 100，No rows 表示没有记录，Invalid 表示全部被排除。四舍五入会混淆端点时，格内写 <1% 或 >99%，精确值见数表。不能把行级比例直接解释成独立受试者级风险。
- `publish` 默认宽 100 mm，高度自动，508 dpi，同时写 PDF、PNG、SVG、caption.md、values.csv、study.json 和可选的 units.csv。values 参数可传按工单改过列名的行字典列表。用 width_mm、height_mm、dpi 控制尺寸。来源 source、方向与单位 axis 必填，note 补充具体筛选和限制。默认英文，适合少量短标签。先把图上每个核心读数与单位、缺测及分母对应起来，再检查实际导出。数表需另从原件独立复算。`checks.py` 仅用于 draw.py 输出。没有安装 PyMuPDF 时需另验 PDF。


