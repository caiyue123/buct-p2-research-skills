# 科研数据、图稿与学术汇报工具

九个可单独使用的 Skill。每个目录的 `SKILL.md` 是操作入口，`SUBMISSION.md` 解释适用条件、验证样例和限制。按实际任务选一个目录即可。公开示例来自合成材料和公开数据，不包含评测输入或正式答案。

| 任务与入口 | 可核查的输出 | 说明 |
|---|---|---|
| [数据清洗](aggregate-clean/SKILL.md) | 原值、单位换算、空值原因和合并行 | [示例](aggregate-clean/rules.md) |
| [统计分析](inference-audit/SKILL.md) | 观察单位、效应量、区间和多重比较 | [配置](inference-audit/plan.md) |
| [科研数据可视化](evidence-plots/SKILL.md) | 从图中读数追溯原始记录，核对换表后的统计与印刷尺寸 | [绘图配置与示例](evidence-plots/guide.md) |
| [多步骤分析](analysis-replay/SKILL.md) | 检查点、失效文件和重跑记录 | [配置](analysis-replay/plan.md) |
| [系列图一致性](series-style/SKILL.md) | 素材与插槽、箭头方向和复用计划 | [验证](series-style/SUBMISSION.md) |
| [科研图标签校对](figure-label-guard/SKILL.md) | 局部差异、保护区与逐字回读 | [验证](figure-label-guard/SUBMISSION.md) |
| [论文转学术 PPT](paper-to-talk/SKILL.md) | 逐页主张与原文、原生表格、讲稿和实际导出画面 | [制稿手册](paper-to-talk/session.md) · [改稿示例](paper-to-talk/craft.md) |
| [演示稿局部编辑](deck-revision/SKILL.md) | 原生对象、备注和框外像素变化 | [示例](deck-revision/usage.md) |
| [模板迁移](template-transfer/SKILL.md) | 逐对象去向、版式和表格网格 | [示例](template-transfer/usage.md) |

## 本地试用

使用 Python 3.10 或以上版本。在仓库根目录运行 `python -B check_examples.py`。此检查只需标准库。科研数据可视化检查结果中的图件引用和统计值能否与登记值一致，其他目录检查嵌套清单和损坏文档。科学结论和图件可读性需要结合数据另行复核。

### 试做一份学术报告

[论文转学术 PPT 6.2.4](paper-to-talk/SKILL.md)适用于组会、学术会议、结课答辩和竞赛评议。将论文全文、指定模板、听众、页数和时长交给加载该目录的 Agent。先看[中文写法和页序](paper-to-talk/craft.md)，或用下面的虚构数据检查本机能否生成和导出可编辑幻灯片。

按[制稿手册](paper-to-talk/session.md)安装演示文稿依赖，准备中文字体、Poppler 和 PowerPoint 或 LibreOffice。在仓库根目录运行，使用尚不存在的输出目录。

```sh
python -B paper-to-talk/workshop.py example-talk --checks --engine auto
```

打开 `example-talk/talk/presentation.pptx` 和同名 PDF。第 3 页比较两种织物在不同入射角下的透过率。换一个角度，两种织物的遮光效果排名会互换。对照备注和 `example-talk/contrast.json` 查看正文与口头表述是否说反了。[方法与实测边界](paper-to-talk/SUBMISSION.md)列出了开发中发现的问题。

### 复现科研数据可视化示例

在安装好[绘图依赖](evidence-plots/guide.md)的环境里运行下面的命令。请指定一个尚不存在的输出目录。

```sh
python -B evidence-plots/demo.py example-plots
```

打开 `example-plots/initial/output/load/inspect.html` 点选观测，或查看同目录的 PDF、SVG、PNG 和图注。另两套模拟数据位于 `tie` 和 `changed`，用于检查并列与最高组发生变化时的处理。方法、实测结果和局限见[可视化说明](evidence-plots/SUBMISSION.md)。

### 用自己的材料

要运行具体任务，把入口中的 `/skills/weekly-skill` 换成所选目录，将 `/input`、`/app/work` 和 `/app/output` 对应到本地材料、独立工作目录和结果目录。原件保留只读。遵循每题入口中的示例建立计划并按文件路径复核实际输出。

- 数据分析使用 NumPy 和 SciPy，绘图还需 Matplotlib、Pillow 及相应的渲染工具。
- 图稿处理需 Pillow 及可用字体。系列图的箭头预览可用 CairoSVG、Inkscape 或 resvg。生图步骤需任务环境允许并提供相应服务，仓库不包含账号或密钥。
- 演示稿使用 python-pptx、Pillow、pypdf 或 PyMuPDF。导出用 PowerPoint 或 LibreOffice，像素对照需要 Poppler 的 pdftoppm。

文件与数据结构通过检查后，仍须依据原文核对语义、实验设计、图面和最终排版。不得把本地样例结果当成平台得分。
