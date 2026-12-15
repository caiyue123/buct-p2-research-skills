# 多指标整族推断

输入是一张宽表，每个指标占一列。一次只处理一个预先指定的检验族。组间 Welch、配对 t 或多列与共同 x 的 Pearson 相关均为双侧。按指标分别建样本。预先固定 m 个假设，原始 p 由小到大逐项 Holm 校正。同时区间按 1−α/m 计算，均值差用 t，相关用 Fisher z 近似。即使某项方差为零等导致不可估也不缩小 m。仅在工单允许这些方法和缺失策略时使用。

### 最小示例

以 [plan.md](plan.md) 的 demo.csv 增加一列 depth，依次填 3、4、7、2、3、空白，另存 demo2.csv。family-plan.json 如下。

```json
{"input":"demo2.csv","basis":"示例试件测量","key":["id"],"unit_id":"id","group":"arm","order":["A","B"],"design":"独立两组","independence_basis":"示例设定各试件相互独立","method":"welch","outcomes":{"load":"N","depth":"mm"},"family_basis":"示例预定同时比较两个指标","alpha":0.05}
```

运行 `python -B /skills/weekly-skill/endpoints.py family-plan.json run1`。示意结果为 load 用 6 件，depth 用 5 件，m 仍为 2。支持在自己的复跑脚本中调用 `from endpoints import run`，再用 `data=run(plan, base, out)`。base 是用于解析 input 的目录，out 必须新建。独立复跑时一同带上 endpoints.py、cohort.py、estimate.py，需要 Python 3.10+、NumPy 和 SciPy。更换数据后重新生成全部报告。

- 单位编号用 unit_id，行键用 key。多指标计划用 outcomes 代替单项的 y 和 unit。缺失、重复、技术平均、SQLite 查询等参数见 [plan.md](plan.md)。missing、numeric_missing 和 bounds 分别按实际列名配置，可在同一个字典中声明多个指标及共同 x。一次查询应包含真实原始字段，勿在 SQL 中预先丢失其他指标有效的记录。
- 配对改 method 为 paired，用 pair 指定配对编号，unit_id 若有必须相同。按 order 首项减次项。仅在工单允许按指标分析完整对时配置 incomplete_pairs 为 complete_only，给出 pair_exclusion_basis。
- 相关分析改 method 为 pearson，移除 group 和 order，填共同变量 x、x_unit。估计值和区间无量纲。检查散点、极端值、线性和分层。需要其他设计、单侧、跨表族、特殊区间或其他校正时单独适配并复算。

### 读回结果

family.json 的 items 每项含 y、n、unit_ids、groups、estimate、p、holm_p、simultaneous_ci、reject、disagreement 和 status。paired 的 n 为完整对数。按工单原字段映射，不直接改名交付。status 为 not_estimable 时保留有效编号、描述和 reason，推断字段为 null。共用记录键冲突、未知列及配对策略未明确会报错，先解决数据定义。receipt.json 的 partial 表示至少一项不可估，保留其他结果并解释原因。

report.md 以实际结果生成。records.csv 的 record 是 source.json 的 1 起算行号，逐项记录读数去向。原始快照只保留一份。分母各自不同，不能用“这项显著、另一项不显著”断言效应不同。按研究设计复查独立性和缺失机制，按原要求给出图表或补充检验。

### 直接复用输出

先查看 report.md 已生成的方向、单位、汇总表、分母、留一影响、配对差值或相关分段诊断。多个族可依次调用 run，合并报告时按工单保留分析依据、文件相对路径和结论。保留原始输出便于复核，只为合同转换或缺少的诊断写适配代码。例如在 Python 中按目的字段选取结果。

```python
from endpoints import run, render
data = run(plan, base, out)
section = render(data)
effects = [{"field": row["y"], "estimate": row["estimate"],
            "adjusted_p": row["holm_p"], "limits": row["simultaneous_ci"]}
           for row in data["items"]]
```

默认执行逐单位留一。每次从整族删去同一编号，包括其所有技术读数和完整配对。重算每项原始概率和整族排序，原本不可估项保留位置。influence.csv 可定位校正判断变化对应的单位，contributed 区分本项直接变化与其他指标排序导致的间接变化。留一范围是影响诊断，不能作置信区间或删值理由。若题目限制额外分析，可设 `"influence":false`。当族大小乘单位并集数超过 50,000，或各指标有效单位数的平方和超过 16,000,000，跳过这项诊断并保留说明。

查询空集默认要求核实。工单明确允许整张表为空时可设 `"allow_empty":true` 并填写 empty_basis，表结构仍须正确。全缺失指标无需此选项。若单个检验不可估，其他指标照常分析。关联数据设计不支持时不要套用独立样本检验。

influence 和 allow_empty 仅接受 JSON 布尔值。influence.direct_estimable 和 direct_holm_range 只统计移去本指标贡献单位后仍可估的次数和校正 p 范围。holm_range 则包括仅移去其他指标单位的情形。若直接留一全部不可估，不能据后者推断稳定。配对差值恒定，或各差值在输入与差值各自浮点间距之和的误差范围内可视为同一数时，保留描述，暂停该项推断并核实原始精度。
