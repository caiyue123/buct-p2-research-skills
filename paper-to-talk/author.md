# 从原文制作页级计划

在工作目录运行，S 指向 Skill 目录。扫描只给候选位置，双栏 PDF 的提取顺序要对照原页。

```sh
python -B "$S/author.py" /input/paper.pdf /input/template.pptx scan
```

index.json 的 size、slots 和 fixed 均以英寸计。按物理页看 scan/1.txt 等，正文、图注和表头要分别读。核实目录、正文、方法、讨论与附录，留意标题在表格上方还是下方。另用 pdftoppm 查看图表原页。先列一条完整回答，再选最能检验它的证据和反例。对非实验论文可以展示定义、假设及推导，避免套用数值表。

## 可选的 Python 写法

把 Skill 目录加入 sys.path，以下示意针对虚构双组测量。目录不存在、布局不适用或原文不含引文时，按真实工单替换。表格和柱图可从同一组原文行生成，标题、说明、讲稿中可用双花括号引用数字，仍需自行写明单位。生成的 plan.json 完整可编辑。每次修订保留旧目录。

```python
import sys
sys.path.insert(0,"/skills/weekly-skill")
from author import Book
b=Book("/input/paper.pdf","/input/template.pptx","实际工单编号","中文材料组会",
       layout=5, title_slot=0, font="Noto Sans CJK SC")
r=b.ref
header=r(4,"Table 1. Tensile strength at 20 °C.")
rows=[b.row(4,"A 8.0 2.1","A","甲组",(1,"抗拉强度","MPa")),
      b.row(4,"B 12.0 3.0","B","乙组",(1,"抗拉强度","MPa"))]
b.slide("同温下，乙组的抗拉强度为 {{乙组|抗拉强度}} MPa",
        "先看相同温度下的两组测量。甲组是 {{甲组|抗拉强度}} 兆帕，乙组更高。仅凭这张表无法判断差异是否具有统计显著性。",
        [header,*rows],"表 1 · 20 °C",
        [("同温比较","两组都在 20 °C 下测量。"),("解释边界","两组比较仅适用于这一温度。")],
        exhibit=b.display(rows,first="样品",highlight=[2]),seconds=25,table_id="Table 1",caption_position="before")
b.build("plan.json","run1",limit=True)
```

- Book 的 layout、master 从 0 起。title_slot 用真实标题占位符。允许的空白版式可用 title_slot=None。area=[左,上,宽,高] 包含正文和引用脚注，避开母版装饰。标题默认继承模板颜色。可设置 title_color、title_pt、accent、ink、muted、body_pt、footer_pt 六位色值或字号。字体按工单及可用字体选择。程序不会重画母版。
- b.ref(页,起始短句,结束短句) 截取两端在内的原文片段。只有一个短句时精确定位。忽略空白和软连字符。重名请延长引文，或传 which=0 等明确第几次。b.row(页,完整引文,行前缀,演示行名,(序号,指标,单位),...) 以行前缀之后的数字从 1 编号。文献编号、参数、时间也可能占位。不要将 OCR 乱码或拆散的数字直接当数据。若各行标签重复，加入条件区分后单独制表。
- b.display(rows,["抗拉强度"],chart=True,fmt="0.0",highlight=[2]) 可画原生单系列柱图。默认原生表格可给 widths=[2,1,1]、pt=16。highlight 为从 1 开始的数据行。取图用 b.crop(页,"Fig. 1",[x,y,w,h],"图注中的条件原文",["实际轴标签"])，矩形从 PDF 左上角按 pt 计。若原图坐标是矢量路径，改用验证后的 image 原图方案，见 usage.md。
- b.slide(标题,讲稿,引用列表,短出处,[(小标题,正文),...],exhibit=图表或图片字典,side="left",fraction=.56,seconds=36)。side 还可用 right、top。无图页省略 exhibit，可用两至三段。保留必要信息，避免每一页布局相同。引用脚注自动加物理页，短出处补作者、图表号或章节。秒数之和符合工单，限时用 limit=True，严格目标用 False。需要精准排版时在 build 前改 b.pages 中对应的 items，原生 text、image、table、chart 格式见 usage.md。
- 正常运行自动保存 numbers.json。出现歧义就打开对应的 scan 文本和论文原页，先修正引文及列映射。修复时可以直接使用 deck.py make 修订计划，连同 anchors.py 重查。工作目录保留输入与每版计划，输出目录只放工单要求的内容。
