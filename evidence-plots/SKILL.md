---
name: evidence-plots
description: "用 CSV 或只读 SQLite 批量生成可复核科研图、动态图注和证据表。支持分布、均值区间、散点、趋势、配对、计划缺测、比例矩阵及界限比较。"
---

# 科研图件交付

读实际任务、数据字典、原件与 output_contract。先确定每张图的研究问题、独立单位、纳入规则、量纲与交付尺寸。库与平表若是镜像，核对行数、键与差异后按要求选来源。优先完成所有必交项。

**匹配下表时，直接照 [quick.md](quick.md) 的 JSON 示例改字段。一个进程出整组图，不必新写绘图程序。** 在工作目录保存 recipe.json，路径相对它解析，输出选新目录。任意一图出错，其余结果仍保留。修正后只重画有变化的图。

短预算优先复用。小组数的独立均值与 95% t 区间要直接读数时选 **means**，和 paired 共用横排版式。scheduled 可填 x_unit、unit 给峰值加单位。先逐项核验首版，若满足工单就保留，把余量用于复算、灰度与契约核验。确有缺口时先改清单或用现成的 publish 函数，避免为换风格重写已经合格的图。

```sh
python -B /skills/weekly-skill/quick.py recipe.json run1
# 仅在需修改时运行第二条
python -B /skills/weekly-skill/quick.py recipe.json run2 --reuse run1
```

| 证据与问题 | kind | 决定前核对 |
|---|---|---|
| 观察分布或比较独立组均值 | distribution / means / interval | 个体与四分位数，或均值与区间。interval 区分 sd、se、ci95。区间重叠不能替代检验 |
| 两个量的关系或有序测量 | scatter / trend | 重叠点的次数、类别分面、密度分箱与分母。趋势图只对表中已记录的缺测断线 |
| 技术重复、配对前后 | paired | 每单位阶段内平均，后减前。独立完整配对等权 |
| 排期完整、观测可能整行缺失 | scheduled | 另给计划表，标出缺行和无效，不插值 |
| 分母不同的二元结果 | fractions | 有效次数、零成功、全无效和空格分开 |
| 实测点、区间或可行界与门槛 | range | 需要已计算的值和方法，不给可行范围编造中点 |

**按需深入。** 只给开放问题时读 [估计对象和证据边界](questions.md)，contrast.py 可算单位差值、共同构成与可行界。已有独立计划看 [plan.md](plan.md) 的 draw.py 和 checks.py。要定制统计逻辑可直接将结果传给 [study.publish](study.md) 或 [rangeplot.publish](ranges.md)。指定复杂图型、中文字体、特殊版式或不适用的估计量按工单另做，保留可重跑代码。内置说明用英文。

**检查实际交付。** 打开 batch.json、逐图图注、数表与最终尺寸的 PDF 或 PNG。对照原件抽算样本量和关键读数，在灰度下检查单位、图例、重叠、缺口、区间定义和限制。不能为通过版式检查删数据。缺 PyMuPDF 时未检查 PDF，须如实说明。换数据重跑时同步更新数值与结论。

Harbor 下读 /input/case.json 和 task.md，在 /app/work 执行。保存计划、脚本或调用方式、证据与环境。按原契约将成品、含 case_id 的 result.json 交至 /app/output，写明来源、限制、状态与更改。quick.md 支持按契约填路径和图注。最后运行 `python -B /skills/weekly-skill/verify_result.py /input/case.json /app/output` 并人工逐项核对。部分完成时具体列出未决问题。

