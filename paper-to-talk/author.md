# 从原文制作页级计划

在工作目录运行，S 指向 Skill 目录。扫描只给候选位置，双栏 PDF 的提取顺序要对照原页。

```sh
python -B "$S/author.py" /input/paper.pdf /input/template.pptx scan
```

definitions.json 会找出同一缩写分别出现在阈值定义与测量方法的候选原句。先查两句是否属于同一人群和方法，尤其注意同一缩写可能指不同量。提示经过连字符和字符规范化，不宜直接作为引文。逐字定位请回看对应物理页的原始提取文本。\n\nindex.json 的 size、slots 和 fixed 均以英寸计。实际任务尽量使用 slide 自带的分组与区域避让。若需自设文本框，flush 配合右对齐会留窄边，核对末字是否换行。按物理页看 scan/1.txt 等，正文、图注和表头要分别读。核实目录、正文、方法、讨论与附录，留意标题在表格上方还是下方。另用 pdftoppm 查看图表原页。先列一条完整回答，再选最能检验它的证据和反例。对非实验论文可以展示定义、假设及推导，避免套用数值表。

## 可选的 Python 写法

把 Skill 目录加入 sys.path，以下示意针对虚构双组测量。目录不存在、布局不适用或原文不含引文时，按真实工单替换。表格和柱图可从同一组原文行生成，标题、说明、讲稿中可用双花括号引用数字，仍需自行写明单位。生成的 plan.json 完整可编辑。每次修订保留旧目录。

```python
import sys
sys.path.insert(0,"/skills/weekly-skill")
from author import Book
b=Book("/input/paper.pdf","/input/template.pptx","实际工单编号","中文材料组会",
       layout=5, font="Noto Sans CJK SC", case_file="/input/case.json")
r=b.ref
header=r(4,"Table 1. Tensile strength at 20 °C.")
rows=[b.row(4,"A 8.0 2.1","A","甲组",(1,"抗拉强度","MPa")),
      b.row(4,"B 12.0 3.0","B","乙组",(1,"抗拉强度","MPa"))]
b.slide("两组试样的抗拉强度",
        "在 20 摄氏度下，甲组的抗拉强度为 {{甲组|抗拉强度}} 兆帕，乙组为 {{乙组|抗拉强度}} 兆帕。仅凭这张表无法判断差异是否具有统计显著性。",
        [header,*rows],"表 1 · 20 °C",
        ["试验温度为 20 °C。"],
        exhibit=b.display(rows,first="样品",highlight=[2]),side="auto",seconds=25,table_id="Table 1",caption_position="before")
b.build("plan.json","run1",limit=True)
```

## 先看模板，再选组合

layout、master 从 0 起。Book 默认找真实标题槽并继承颜色，无标题槽时用可编辑文本框。可指定 title_slot=0 或在允许自由布局时用 None。例中仅一页，实际使用要补齐 case_file 规定的页数和时长。工单路径随计划保存。

正文和脚注默认避开识别到的固定图文。背景图里的标识与无字装饰需目视补充。用 Book 或单页 slide 的 `keep_clear=[dict(name="标识",box=[8.8,5.0,1.2,.6])]` 增设禁区。也可用 `area=[左,上,宽,高]` 限定正文与出处的共同区域。深色标题带可设 `title_color="FFFFFF"`，正文用 ink、accent、muted 选六位色值。先查看真实导出再沿用。

以下字典可以直接用作 slide 第五个参数，按原文改写，语言随工单。也可用普通字符串列表和 (小标题,正文) 对混排。

| 用途 | blocks 示例 | 其他参数 |
|---|---|---|
| 研究问题 | `{"问题":"材料变化会影响抗拉强度吗？","设计":"固定温度，比较两组样品。"}` | 省略 exhibit |
| 原图讲解 | `["横轴为温度，纵轴为强度。","同一温度下对照两条曲线。"]` | `exhibit=原图,side="auto"` |
| 原生对照表 | `[("同温比较","两组试样在同一温度下测试。"),"仅限表中测量条件。"]` | `exhibit=b.display(rows),side="top"` |
| 结论和限制 | `{"发现":"乙组测得的强度更高。","限制":"尚未验证其他温度。"}` | 省略 exhibit |

自动排版按预计行数留高。空间紧时试不同比例、标题与正文并排、普通段落和另一种图文方向，保留全文。自动排版接受的最低字号依次为标题 20、正文 15、脚注 11、原生表 12 pt。title_pt、body_pt、footer_pt 和表格 pt 应按工单设定，自动排版不会下调。若工单指定其他字号，可直接编辑计划并验证导出。标题放不进真槽时精炼表述或换布局，表格过宽先调整 widths。估算无法保证字体替换后的结果，导出后逐页检查标识、标题、表头单位、坐标轴和末行。

- b.ref(页,起始短句,结束短句) 截取两端在内的原文片段。只有一个短句时精确定位。忽略空白和软连字符。重名请延长引文，或传 which=0 等明确第几次。b.row(页,完整引文,行前缀,演示行名,(序号,指标,单位),...) 以行前缀之后的数字从 1 编号。文献编号、参数、时间也可能占位。不要将 OCR 乱码或拆散的数字直接当数据。若各行标签重复，加入条件区分后单独制表。
- b.display(rows,["抗拉强度"],chart=True,fmt="0.0",highlight=[2]) 可画原生单系列柱图。默认原生表格可给 widths=[2,1,1]、pt=16。highlight 为从 1 开始的数据行。取图用 b.crop(页,"Fig. 1",[x,y,w,h],"图注中的条件原文",["实际轴标签"])，矩形从 PDF 左上角按 pt 计。若原图坐标是矢量路径，改用验证后的 image 原图方案，见 usage.md。
- b.slide(标题,讲稿,引用列表,短出处,[(小标题,正文),...],exhibit=图表或图片字典,side="left",fraction=.56,seconds=36)。side 还可用 right、top、auto。auto 优先上下放宽表与宽幅原图。无图页省略 exhibit，可用两至三段。保留必要信息，避免每一页布局相同。引用脚注自动加物理页，短出处补作者、图表号或章节。秒数之和符合工单，限时用 limit=True，严格目标用 False。需要精准排版时在 build 前改 b.pages 中对应的 items，原生 text、image、table、chart 格式见 usage.md。
- 正常运行自动保存 numbers.json。出现歧义就打开对应的 scan 文本和论文原页，先修正引文及列映射。修复时可以直接使用 deck.py make 修订计划，连同 anchors.py 重查。工作目录保留输入与每版计划，输出目录只放工单要求的内容。
