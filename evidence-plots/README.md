# 科研数据可视化 · Evidence Plots

把 SQLite、CSV、TSV 或 Excel 中的观测画成可编辑论文图。读者可点选图中的数字、数据点或线段，核对它来自哪些记录。换一份同结构数据，图、统计、图注和勾选的结果字段一起重算。

[Agent 入口](SKILL.md)　[输入与示例](guide.md)　[比较方法](comparisons.md)　[特殊工单与维护](custom.md)　[设计依据与实测](SUBMISSION.md)

## 先看一个可以亲手核对的例子

需要 Python 3.10 或更高版本。下载整个 `evidence-plots` 目录，在该目录运行以下命令。示例使用模拟数据，输出目录必须是新目录。依赖已安装时可以全程离线操作。

```sh
python -m pip install numpy scipy matplotlib Pillow PyMuPDF openpyxl
python -B practice.py bench
python -B make.py check bench/first/output bench/first/input
```

1. 看 `bench/first/output/reconciliation.md`。数据库和 TSV 顺序相反，按试样号逐键比较。确定口径一致后只画主表一次。
2. 打开 `bench/first/output/levels/inspect.html`。在右侧计数图选一个数字，查看这格的原始试样、边界和整列分母。回到散点图，确认相同读数的不同试样没有被删去。
3. 载荷达到 9 N 的试样，哪一批件数最多，哪一批比例最高？看 `bench/first/output/rate/figure.pdf` 的 b、c 两栏。South 有 74 件达标，West 的 70 件全部达标。再看第二轮，North 的件数和比例都排第一。
4. 比较 `bench/first/output/report.md` 与 `bench/second/output/report.md`。第二轮只调用首次交付的 `rerun.py`。两份输入的有效样本量分别为 244 和 223，相关方向相反。`bench/checks.json` 保存重算结果、最高格和列分母。

以上数字只属于这个模拟例。更短的例子见[六行输入](guide.md#最小运行)。在 Windows 上可将 `python` 换为 `py -3`。

## 怎样判断点有没有互相遮住

运行 `python -B visibility.py marks`，打开 `marks/89/comparison.pdf` 和 `marks/183/comparison.pdf`。程序用相同测量值、栏宽和点径，依次画出直接叠点、均匀随机错开、按纸面距离堆叠。图中 A 组读数分散，B 组有同值，C 组相邻读数很近。比较右上方的重叠点数，再看横坐标是否改变。[计数方法和局限](guide.md#点重叠的对照)。

## 真实图怎样选

| 读者的问题 | 合适的起点 | 要回查的内容 |
|---|---|---|
| 数据都落在几个相同的读数上吗 | `dist` 原位点、四分位数，可加并列众数或箱线图 | 记录精度、尾部和同值的个数 |
| 两变量有关系吗 | `relation` 散点与同一批观测的计数视图，或相同量尺的分组图 | 总体和组内方向，重合及缺测记录 |
| 两组相差多少 | `contrast` 组中心及相对参照的差值 | 减法方向、参照组、区间针对的量 |
| 同一批对象前后是否一致 | `pair` 成对记录和个体差值分布 | 完整配对、失访、技术重复的层级 |
| 事件数最多的组比例也最高吗 | `rate` 对齐事件数与组内比例 | 有效分母、阈值等号和并列项 |

先读数据字典和任务，再按 [SKILL.md](SKILL.md) 写 `job.json`。用 `scan` 看原表，用 `plan` 检查配置。所需图型、方法和交付名以工单为准。调整尺寸后重新输出，避免用缩放改变印刷字号。

## 交付与复画

- `report.md` 索引全部实际图件。`figure.pdf` 供核对尺寸和投稿前校样，`figure.svg` 保留可编辑文字，`figure.png` 默认 600 dpi。按目标期刊逐项核对，优先查看最终尺寸和灰度效果。
- `values.csv` 保留统计量，`records.csv` 说明各行用在何处。`audit.md`、`evidence.json` 和 `result.json` 分别记录检查、文件证据和交付状态。图注中的研究设计与限制须由作者核实。
- 移交包含 `rerun.py`、`engine` 和 `job.json` 的完整输出目录。另行提供获准使用的原数据和依赖环境。用 `python -B OUT/rerun.py NEW_INPUT NEW_OUTPUT` 重画。输出目录和核对页可能含全部输入列，只向获授权者提供。
- 字体、版本、可选依赖、文件映射与失败处理见[接口说明](guide.md)。多表连接、设计判断、模型选择、任意显著性检验和特殊期刊版式需要另行处理。改列名、单位或采样设计后须复核配置。

## 维护

从目录上方的提交记录查看版本。报告问题时请附最小合成表、配置、库版本、期望读数和实际报错，去掉敏感数据。测试更新时运行 `demo.py SMALL`、`demo.py NEW --boundaries` 和 `practice.py BENCH`，分别使用不同的新目录。模块分工及迁移步骤见[维护说明](custom.md#维护和迁移)。

