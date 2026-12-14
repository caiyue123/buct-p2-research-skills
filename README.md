# 科研数据、图稿与学术汇报工具

九个可单独使用的 Skill。每个目录的 `SKILL.md` 是操作入口，`SUBMISSION.md` 解释适用条件、验证样例和限制。按实际任务选一个目录即可。公开示例来自合成材料和公开数据，不包含评测输入或正式答案。

| 任务与入口 | 可核查的输出 | 说明 |
|---|---|---|
| [数据清洗](aggregate-clean/SKILL.md) | 原值、单位换算、空值原因和合并行 | [示例](aggregate-clean/rules.md) |
| [统计分析](inference-audit/SKILL.md) | 观察单位、效应量、区间和多重比较 | [配置](inference-audit/plan.md) |
| [数据可视化](evidence-plots/SKILL.md) | 来源行、图元清单和误差端点 | [配置](evidence-plots/plan.md) |
| [多步骤分析](analysis-replay/SKILL.md) | 检查点、失效文件和重跑记录 | [配置](analysis-replay/plan.md) |
| [系列图一致性](series-style/SKILL.md) | 素材与插槽、箭头方向和复用计划 | [验证](series-style/SUBMISSION.md) |
| [科研图标签校对](figure-label-guard/SKILL.md) | 局部差异、保护区与逐字回读 | [验证](figure-label-guard/SUBMISSION.md) |
| [论文转演示稿](paper-to-talk/SKILL.md) | 页级引文、数字和单位核查 | [示例](paper-to-talk/usage.md) |
| [演示稿局部编辑](deck-revision/SKILL.md) | 原生对象、备注和框外像素变化 | [示例](deck-revision/usage.md) |
| [模板迁移](template-transfer/SKILL.md) | 逐对象去向、版式和表格网格 | [示例](template-transfer/usage.md) |

## 本地试用

使用 Python 3.10 或以上版本。在仓库根目录执行 `python -B check_examples.py`。这一步只需标准库，每个目录都会验证一个合法的嵌套清单、四个异常清单和两个损坏的文档，测试文件只写入临时目录。这些测试仅检查交付接口，无法评价科学结论或视觉质量。

要运行具体任务，把入口中的 `/skills/weekly-skill` 换成所选目录，将 `/input`、`/app/work` 和 `/app/output` 对应到本地材料、独立工作目录和结果目录。原件保留只读。遵循每题入口中的示例建立计划并按文件路径复核实际输出。

- 数据分析使用 NumPy 和 SciPy，绘图还需 Matplotlib、Pillow 及相应的渲染工具。
- 图稿处理需 Pillow 及可用字体。系列图的箭头预览可用 CairoSVG、Inkscape 或 resvg。生图步骤需任务环境允许并提供相应服务，仓库不包含账号或密钥。
- 演示稿使用 python-pptx、Pillow、pypdf 或 PyMuPDF。导出用 PowerPoint 或 LibreOffice，像素对照需要 Poppler 的 pdftoppm。

文件与数据结构通过检查后，仍须依据原文核对语义、实验设计、图面和最终排版。不得把本地样例结果当成平台得分。
