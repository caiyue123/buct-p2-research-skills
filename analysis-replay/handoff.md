# 接管已有分析

先读工单、原代码、旧输入、签收时的清单和现存副本。签收摘要能证明文件是否相同，不能证明旧科学方法正确。核查版本、统计方向、纳入分母和结论标准。若旧方法错误或版本不可信，放弃受影响部分的历史复用。只有旧副本没有签收清单时，明确无法区分手工改动和初始错误。

## 拆分诊断

1. 文件完整性。用独立保存的旧摘要核对现存副本。区分缺失、被改动、原本有效但因新输入过时。旧摘要不能从可疑副本重新生成。
2. 数据修订。按工单的复合键比较新旧输入，分清撤回、新增、修改、重复与仅排序变动。保留原始标识。把源行变化与最终受影响的观测单元分开。核对旧值和版本，遇到互相矛盾的更正先中止。
3. 影响范围。读各阶段实际使用的字段。把输入、代码版本、参数、外部权重和显示文字映射到直接使用它们的文件。按上游**产物内容**传播，修复后恢复原摘要时可以继续使用其完好的下游。避免用全局批号、路径、大小或修改时间代替内容。
4. 复核。把新样本量、差值、区间、检验、敏感性和最终措辞与旧记录对照。区分统计证据、效应方向和实际决策。确认跨表摘要、图中文字和报告均更新。列出实际重算、复用、被修复但结果未变的文件。失败时保留已验证的中间结果，无完整交付才可继续重试。

搬迁时保留旧报告和原始日志，在新说明中标出每次运行的版本、摘要及当前对应位置。核对旧文件相对链接的目标摘要，防止编号重用后指向新结果。保持历史原件不变，另写导航表或制作检查过链接的阅读副本。

## 复用外部程序

原分析适合继续使用时保留其统计和绘图函数。下例演示一个确定性文件，所有路径由调用方传入。按实际依赖扩展，旧数据用可信历史摘要，当前数据用 build 返回的摘要。无历史时省略 previous。即使完全不使用本技能的内置统计程序，也能使用此模块。

```python
from handoff import Session, delivery, digest, inspect_files, differences
issues = inspect_files(old_dir, accepted)
changed = differences(old_by_key, new_by_key)
s = Session(work, recipe=[digest(program), environment_version])
with delivery(output) as tmp:
    h = s.build("table", tmp/"table.csv",
                [digest(data), scale], lambda dest: make_table(data, scale, dest),
                previous=(old_dir/"table.csv", accepted["table.csv"], [old_input_hash, old_scale]))
    s.build("plot", tmp/"chart.png", [h, title],
            lambda dest: draw_table(tmp/"table.csv", title, dest),
            previous=(old_dir/"chart.png", accepted["chart.png"], [accepted["table.csv"], old_title]))
    # 此处核对并写入工单的其他必交文件。s.log 记录 adopt、cache、build 或 failed。
```

每个输出使用唯一的逻辑名称及其全部直接依赖。参数必须可转为 JSON，字典键为字符串。writer 仅生成指定文件，不吞掉异常。重试时用同一专用工作区。缓存只供本地可信环境的单写入者使用。签收清单外文件需另查。内容摘要无法发现输入本身有误、隐藏依赖、外部副作用或缓存及凭证同时被篡改。
