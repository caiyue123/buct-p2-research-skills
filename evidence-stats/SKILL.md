---
name: evidence-stats
description: "分析 CSV、TSV 和 SQLite 科研数据，完成描述、比较、相关、回归与统计结果解读。自动交付可核查的数值、中文报告、图和独立运行的代码。"
---

# 统计分析与结果解读

使用已安装的 `/skills/weekly-skill/stats.py` 完成任务。它已经实现数据读取、查询、清洗、计算、出图、写报告和复跑程序。运行它会直接在 /app/output 生成 result.json、report.md、figure.png、run.py 及追踪表。先使用现成程序，避免重复编写。

## 方法选择

读完工单、字典和真实表头再决定分析单位、方向和方法。检查缺失、异常与重复的证据。不要仅凭数值相同去重。不能按 p 值挑检验。对独立性或单位有疑问时标明条件，必要时只做描述。

运行命令的格式是 `python /skills/weekly-skill/stats.py 方法 来源参数 分析参数`。来源参数从 inspect 复制，查库并核对导出表时带上 --mirror。分析参数里的示例全部换成真实字段与组名。

- 描述用 describe 加 --y load --group arm。
- 相关用 pearson 或 spearman 加 --x temp --y load --group site，自动区分单列和成对分母并给出分层结果。
- 两组差用 welch 加 --y load --group arm --order B A，表示 B 减 A。配对改 paired，加 --pair subject。
- 多组用 welch_anova 加 --y load --group arm --order A B C --pairs B:A C:A C:B。--order 管组别排列，--pairs 逐项写明谁减谁。给总体检验、均值差、Holm p 和同时区间。
- 回归用 ols 加 --x 主变量 --y 结局 --adjust 协变量一 协变量二 --covariance HC3。逐一列全题目指定的连续协变量，不给 --group 或编号。一次即给同批样本的简单和调整斜率。类别调整用 --factors。

记录键 --key 与独立对象不同。遇到技术复测先定 --unit-id。仅在有依据时加 --replicates mean 和 --replicate-basis。排除残缺配对、精确秩置换都需明确的研究依据，按 inspect 对应提示核查。

首次运行自动映射字段。遇到复杂 SQL、重复读数、多结局、非参数、额外缺失码或字段不全，查 [methods.md](methods.md)。退出 2 先查原因。仅在统计量已算对时按 facts.json 修字段。字段类型通过不等于统计口径正确。打开图和报告，逐项对照工单。核对方向、效应、区间、实际意义和局限，执行 `python /skills/weekly-skill/stats.py check --recompute`。原任务有额外要求时补齐并接入复跑。

本地使用安装目录下的 stats.py 加 --root 输入目录 --out 新输出目录。Python 3.10+、NumPy、SciPy、Matplotlib、Pillow。

## 现在开始

第一步只运行下面的 bash 命令。等终端返回真实材料再执行分析，不要模拟输出。

```bash
python /skills/weekly-skill/stats.py inspect /input
```
