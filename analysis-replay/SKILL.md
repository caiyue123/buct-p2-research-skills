---
name: analysis-replay
description: "按科研工单把 CSV、SQLite 数据核对、清洗、统计、制图和中文报告串成可复跑流程。适用于多份来源按键核查、按交付约定回填结果、接手旧分析及更正后重算。"
---

# 多步骤科研数据分析

先读实际任务、数据字典和输出约定。确认独立观测单位、目标总体、原始标识、缺失码、单位、分组顺序和主问题。查表头、样本、版本与 SQL 表结构。按工单确定权威来源，不把镜像叠加成新样本。

## 先选最短的可行路径

需要读 CSV 或 SQLite、作图、中文报告和可移交入口时，先看 [plan.md](plan.md) 和 [delivery.md](delivery.md)。常规工单只需按实际数据编写 plan 和 binding 两个字典。平铺输入下用下面的调用可一次生成 result.json、按列投影的 rows.csv、figure.png、report.md、复核明细、代码和 solve.py。目录参数用 pathlib.Path，输出选新目录。先确认工单允许额外文件。

```python
# 导入本文件同级模块。skill_dir 为技能路径，src 下含 case.json 和原始文件。
import sys
sys.path.insert(0, str(skill_dir))
from run import deliver
deliver(plan, binding, src, dest, work)
```

- plan 中 mirror 用于独立快照逐键核对，append 连接可空附注，include_groups 限定范围，interpretation 填写经核查的解释和局限。成品会报告核查范围、样本流向、统计量、冲突及软件版本。
- binding 中 fields 按实际合同嵌套。columns 可将 `raw.列名` 投影为指定表头。先看[字段对应表](delivery.md)。不要写死可能随输入变化的样本量、冲突名单或结论。
- 输出中的 solve.py 是独立复跑入口。保留整套依赖即可在新路径以同样布局更换输入。自写特殊报告时，SQLite 版本用 `sqlite3.sqlite_version` 直接取字符串，不能加括号。Python 版本才用 `platform.python_version()`。自写入口与底稿要一并迁移验证。

## 从命令行运行

1. 按 [计划示例](plan.md) 写 plan.json。Python 3.10+，依赖 NumPy、SciPy 1.11+、Matplotlib 3.6+ 和 Pillow，PDF 可选 PyMuPDF。路径按实际安装调整。
2. 对照工单逐个列出必交值与文件，若要求 result.json，优先按 [交付映射](delivery.md) 把字段绑定到结果、观测表或文件。无需它时，省略 --case 和 --bind。仅导出默认文件时 results.json 是统计底稿。
3. 从当前计划生成成品。指定新的导出目录，保留 work1 可断点续跑。在 Python 中也可直接用 `from run import deliver` 和 `deliver(plan, binding, src, dest, work)` 生成含 solve.py 的成品，见[接口说明](delivery.md)。

```sh
python -B /skills/weekly-skill/run.py plan.json work1 --export delivery --case /input/case.json --bind bind.json --portable
python -B /skills/weekly-skill/verify_result.py /input/case.json delivery
```

平铺输入且工单要求 `python -B solve.py INPUT OUTPUT WORK` 时保留 `--portable`。其余情况省略，或按交付映射自备入口。示例路径 `/skills/weekly-skill/` 应替换为本文件所在目录。

4. 回读最终文件，抽查原始读数到样本、分母、差值方向、单位、p 值、图上的点和报告表述。检查实际图像和标注。按研究背景补充解释、局限和来源，完成工单的其他产物。换一个路径复跑。字段映射由分析者决定，结构检查通过不能证明选列和研究设计正确。

## 按需求选用

- **清洗与关联**　数值缺失码用 JSON 数字。先识别原单位下的缺失码再换算。用 [来源核验](source.md) 检查规则命中、独立清单、复合键与对应读数。两个独立文件用 [镜像与交付示例](delivery.md)。缺乏覆盖依据时明确范围，只有任务要求且无法证明全量才报告相应缺口。
- **统计与解释**　方法和权重由设计决定。不要把技术复测当独立样本，未拒绝不代表等效。配对、整对剔除、零阈值与逐一删除见 [计划示例](plan.md)。复杂设计或定制图形可另写入口，只复用合适模块。独立单元到数值的两个字典可用 `from contrasts import compare` 后调用 `compare(first,second,paired=True)`，方向为首组减次组。
- **旧分析与数据修订**　缺少签收证据、分层汇总、配对或多重校正见 [设计复核](review.md)。需要保留已有程序、处理更正单或恢复失败步骤时见 [接管与复用](handoff.md)。更正有精确绝对阈值时，从十进制原文逐级精确汇总。每次重新核查共同依赖的结论。
- **中断**　检查 work1/current.json 中的 stage、error 和 recovery，查看 history/ 及每步摘要。纠正原因后用同一专用工作区重试。仅完整流程可原子导出。若要求阶段性交付，另存已核实的部分证据及缺口，勿用旧成品填补空缺。

## 平台交付

读 /input/case.json 和 task.md，按实际输入运行，工作区在 /app/work。输出放 /app/output。若目录已存在，在新目录完成核对后按合同复制指定成品和所需依赖，保持相对路径。result.json 应含原 case_id、实际 output_contract 所有字段、诚实状态与依据。不能自动映射时按工单编写并验证。区分材料缺失、无法判断和程序故障。尽早保留可复核部分，严禁提前标记成功。最后在实际输出目录重新检查。
