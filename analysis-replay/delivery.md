# 镜像核对与按合同交付

## 两份独立快照

若主文件为 CSV，另有同一批数据的数据库，将下例并入计划。用 SQL 别名让两边的键名相同。所有复合键需完整、唯一且覆盖相同集合，比较发生在分析范围筛选之前。若只允许关联部分记录，请按工单另做关联和覆盖检查。

```json
{"input":"data.csv","key":["sid"],"group":"arm","y":"response","unit":"mV",
 "mirror":{"input":"second.db","sql":"SELECT sid,arm,volts,label FROM readings",
 "values":{"arm":"arm","response":{"ref":"volts","scale":1000,"atol":1e-8,"unit":"mV"}},
 "append":{"tag":"label"},"basis":"记录本给出每份样品的原始读数，副表可能有转录差异","resolve":"primary"}}
```

mirror.values 的键为主表列。字符串表示同量纲参考列名，x、y 默认按数值，其余按文本，数字编号保留前导零。其他连续变量可显式设 numeric 为 true。比较主值与镜像值乘 scale 后的结果，绝对误差不大于 atol 为一致。默认系数 1、容差 0。空字符串和 NULL 对应缺失。特殊缺失码应先依据字典保持可比。镜像也可为 CSV，此时省略 sql。

默认冲突即停止，告知具体键。仅有明确的主表权威依据时用 resolve 为 primary 保留主值并报告冲突。append 将镜像附注按键补到新列，不覆盖原字段。log.mirror 保留全部差异、键、查询、依据和摘要。主表或镜像内容变化会使缓存失效。想只比较部分组，使用 include_groups 字符串列表，并按求差方向给出 order。

## 为特定工单写 bind.json

对照实际 case.json 的 output_contract，按原字段名和嵌套层级写 fields。字段值来自已验证成品。case_id 自动注入。以下仅示意一个要求差值、计数和文件的合同。

```json
{
  "fields":{
    "status":"$status","n":"$stat.n",
    "effect":{"difference":"$stat.estimate","p":"$stat.p","ci":"$stat.ci"},
    "missing_tags":{"$all_blank_ids":["raw.tag","raw.sid"]},
    "plot":"$png","table":"$table","report":"$report",
    "source":"数据表按 sid 对应记录，每份样品一行",
    "limitations":"独立性取决于取样设计，单项区间不保证同时覆盖"
  },
  "columns":{"id":"raw.sid","arm":"raw.arm","value":"analysis.y"}
}
```

columns 可省略。给出时将 records.csv 已纳入行按指定列投影成 rows.csv，不改变源精度。须逐一检查实际合同中的表头、顺序、排除行范围和数值单位。

| 写法 | 来源 |
|---|---|
| $stat.n、$stat.n_pairs、$stat.groups.0.n | 有效行、完整对、第一组有效行。按工单选择 |
| $stat.F、$stat.estimate、$stat.t、$stat.df、$stat.p、$stat.ci.0、$stat.ci.1 | 按方法读取 results.json。经典 ANOVA 的主 F 用 F，estimate 是效应量 |
| $stat.unit、$stat.direction、$log.n_input、$log.mirror.conflict_ids | 结局单位、方向、清洗前行数、镜像冲突键。也可用其他实际存在的点分路径 |
| $status、$source_hash、$records、$table、$png、$pdf、$svg、$statistics、$report、$audit、$code、$driver | 完成状态、主输入摘要、records.csv、rows.csv、图、统计结果、报告、队列、代码入口和自写入口 |
| {"$blank_count":["raw.tag"]}、{"$blank_ids":["raw.tag","raw.sid"]} | 纳入行空标签数或去重排序的编号。$all_blank_ids 包含排除行 |
| {"$distinct":["analysis.x","analysis.y"]}、{"$flag_ids":["raw.flag","raw.sid"]} | 纳入观测的不同组合数、0/1 标记为 1 的编号 |

## 便携复跑

默认导出包含 code/ 和 plan.json。若工单要求复跑入口，且新输入目录的顶层有 case.json 和各个原文件（各自文件名不重名），按以下方式将模板作为 solve.py 一并导出。无需另写计算程序。保留整份成品目录，包括 code/、run.json、plan.json 和 evidence-map.json。依赖同计划说明，字体须在目标环境可用。

```sh
python -B run.py plan.json work --export out --case INPUT/case.json --bind bind.json --portable
python -B out/solve.py INPUT NEW_OUTPUT NEW_WORK
```

若分析者已在 Python 中构建计划和字段映射，可以直接调用下列函数。参数 src、dest、work 均为 pathlib.Path 对象，plan 和 binding 为字典。该函数调用与 --portable 等效，自动生成新入口，适用于不依赖其他自定义预处理的平铺工单。

```python
import sys
sys.path.insert(0, str(skill_directory))
from run import deliver
deliver(plan, binding, src, dest, work)
```

入口会在新 INPUT 下按文件名寻找主表和镜像，新输出目录必须尚未存在。根据同一合同重算所有数字，解释文字需采用条件性或不随数据变更的表述。字段、任务或输入布局改变时，应重新确认计划与映射。

## 自备入口

运行 `python -B run.py plan.json work --export out --case case.json --bind bind.json`。工单另需自定义复跑入口时可追加 `--driver solve.py`，将给定脚本复制到导出根目录。脚本应可从新目录读取输入和其同级 code/ 下的库。也可在该脚本内直接调用以下接口。

```python
import run
run.run(plan_path, work)
run.export(work, output, case=input_dir/"case.json", bind=binding_path, driver=Path(__file__))
```

先把分析中要使用的插件目录加入 sys.path。上述变量均为 pathlib.Path。计划中的相对路径从计划位置解析。自写入口要保留重建计划与字段映射所需的逻辑。解释来源及局限使用核实的文本，按工单把额外解读放入计划的 interpretation，避免在文字中固定可能变化的数字。未映射的结构、其他文件名、自定义状态、部分交付或敏感数据场景，按合同使用专用脚本处理。

导出后运行 `python -B verify_result.py case.json out`。有 evidence-map.json 时按原始案例和导出文件重建每个绑定值并检查文件摘要。脚本核对映射一致性，不能替你判断映射是否符合科学语义。手工核对单位、字段角色、文字及图。未经检查不要修改已签收的底稿，修正上游配置后重建。没有映射时仅做基础结构和可识别文件检查。
