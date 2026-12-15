# 同一数轴比较点、区间和可行范围

当问题是比较量值与门槛，或同一量在不同假设下怎样改变，可导入 rangeplot.publish。默认使用英文、105 mm 宽、508 dpi。依赖与 draw.py 相同。要求观察轨迹、分布、原始点或多面板时按工单选择相应画法。不同单位不能共用这一比较轴。

以下只演示接口，数值不代表真实实验。每个元素表示一个独立试件的两个读数。用自己的源数据替换示例。

```python
from contrast import matched
from rangeplot import publish

pairs = [(2, 4), (4, 5), (5, 8), (3, 5)]
data = [(i, k, v) for i, p in enumerate(pairs) for k, v in zip(("A", "B"), p)]
r = matched(data, ("A", "B"))
publish([dict(kind="interval", label="Mean change", method="95% paired t CI",
              estimate=r["estimate"], low=r["low"], high=r["high"])],
        "new_figure", title="Load change", axis="B minus A (N)",
        context=[f'{r["n"]} independent pairs.', "Each pair contributes one difference."],
        source="Illustrative paired values", reference=1, ref_name="Target (N)", zero=True)
```

示例会在新目录生成 figure.pdf、figure.svg、figure.png、caption.md、values.csv 和 range.json。均值差为 2 N，四个独立差值，图上 1 N 为虚线参照，0 为实线。区间是否跨过门槛应按原值核对。图注汇总展示信息，任务特有的筛选依据、结论及局限请通过 context 说明，另存独立单位表、排除记录与脚本。自定义图的交付仍须满足原始输出契约。

- kind 为 point 时给 estimate，不给两端。图上只画点。values.csv 为方便数轴回读将其 low 和 high 记为该点本身，不表示误差为零。
- interval 给区间内的 estimate 和 low、high，method 说明区间的定义。使用点和端帽。若差值分布或设计不支持 t 区间，换用有依据的方法，必要时只作描述。
- bounds 只给 low、high 与 method。不自动插入中点。使用粗线和端帽。比如同一记录有多个容许值，明确写出限制来自检测界还是构成缺口。禁止把未观察到的中心值当成点估计。
- context 传入 1 至 4 行简短说明。将真正影响判断的样本量、目标构成、限制及方向写进图。不应用固定句子声称某种结论总成立。标题或数值过长会停下提示缩短或增加 width_mm。最多六行，实际高度取决于行数。检查 PDF 物理高度与工单约束，另核对灰度图、字号、符号、来源和未舍入值。PyMuPDF 缺失时 PDF 信息留空，不表示合格。
