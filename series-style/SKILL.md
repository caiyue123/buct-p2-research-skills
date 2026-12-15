---
name: series-style
description: "按给定素材、术语和样式调用指定生图模型，统一、增补或替换系列科研图。保留各图的科学关系和可编辑对象，交付图稿、预览和可复用配置。"
---

# 统一一组科研图

先读实际 case.json、task.md、output_contract 和所有输入。列出每幅必交图、尺寸、文件名、配置字段和允许的修改。原图决定科学内容和布局，样式表与参考图决定画法，素材映射及词表决定用什么。冲突按工单优先级解决，未授权的内容保持不变。

## 先看全组，再画第一张

按图登记画布方向、节点顺序和数量、每条边的起点和终点、分支、数值、单位、上下标和图例。逐个标出原图标与指定素材的关系，包括重复出现和应为零的数量。把每个要改的术语及例外定位到具体图和对象。检查同一类底板是否有漏标，逐图比对标题和标签数量。

静态 SVG 先运行下方 prepare.py。核对 briefs.json 的复核项、原稿与每幅图的同名 txt。补全复杂连线、素材位置与例外。选信息最全的图先做，实际调用指定模型，提供本图预览、统一参考和允许使用的素材。逐图使用同一参考，避免逐代模仿。可按核对后的 txt 编辑下列指令。

> 编辑第一张原图，保留[长宽比、方向、节点位置与数量]，沿[逐条起点→终点及分支]连接。只改[对象和区域]。依次放入[各位置的指定原图标、比例和次数]，按参考应用[底色、轮廓、字体和层级]。各节点文字逐行使用[完整终稿]。保留[数值、符号、单位和上下标]。不印对象编号，不添加标题、额外节点或解释。

并排核对返回图和原稿。先纠正事实、素材与方向，再看颜色、字形和留白。错一处就定位该处修订，保留其余正确部分。记录实际采纳的模型贡献和偏差。无法调用时如实说明。要求原生模型图时交符合合同的模型产物。若超宽原稿超出模型支持比例，作参考时要求内容等比居中，额外区域留白。核对返回尺寸与原画布，不能直接拉伸。要求可编辑时将已确认画法落实到原矢量图层，保留活字、路径、分组和指定原件，禁止整图贴位图。

## 在工作目录做一遍完整交付

先保证每幅必交图有可检查的版本，再对失败的图返工。以下命令用于静态 SVG，路径换成工单实值。工具需 Python 3.10+、Pillow 和 CairoSVG、Inkscape 或 Node 的 @resvg/resvg-js。脚本不调用模型。

```sh
S=/skills/weekly-skill
cd /app/work
python -B "$S/prepare.py" /input/inputs/series draft a.svg b.svg
# 核对计划，逐图调用模型、看返回图。按 usage.md 记录 review.json，文件引用相对该记录
python -B "$S/series.py" draft/plan.json run1 --review review.json --linked-at /app/output
# 检查 run1 下的图稿、预览及配置。按合同整理到 /app/output 并写 result.json
python -B "$S/verify_result.py" /input/case.json /app/output --audit run1/audit.json --sources /input/inputs/series
```

有固定色值时遵循原表。只有获准从模型稿选色时才填写 palette。无返回稿时省略 --review，如实注明模型环节未完成。原图与终稿同名时用 --sources 从原件重查文字、底板和箭头。改名或部分交付时按合同另查。

原件可随配置交付时可把 `--linked-at /app/output` 换成 `--portable`，把生成的 reuse.json 单独移到空目录，运行 `python -B "$S/series.py" reuse.json replay`。外部引用模式应在交付位置复跑，确保原件可达。

自动识别不全时读 [输入与复用](usage.md)。可在工作副本中补稳定 ID，标注前后渲染应一致。陌生表头先核实含义，按原要求转换。以下为可手填的最小计划，假设 a、b 原图均有节点 n 和独立图标组 slot，只有 b 的文字 t 需修改。若有原表，绑定要与其逐项一致。

```json
{"styles":{"stage":{"fill":"#dbeaf4","stroke":"#205975"}},"assets":{"sensor":"sensor.svg"},"terms":{"read":{"from":["Readout"],"to":"Signal"}},"figures":[
{"name":"a","source":"a.svg","nodes":["n"],"edges":[],"roles":{"stage":["n"]},"slots":{"slot":{"asset":"sensor","box":[10,10,24,24]}}},
{"name":"b","source":"b.svg","nodes":["n"],"edges":[],"roles":{"stage":["n"]},"slots":{"slot":{"asset":"sensor","box":[20,10,24,24]}},"terms":{"t":"read"}}]}
```

## 交付前

- 看每张最终预览，对原图核查节点数、素材身份和次数、箭头、重复术语、公式、越界、裁切和遮挡。再横看同类对象的颜色、字号、笔画和图标比例。核对 audit.json 中的 ink_corrections，图标连同描边应在框内，复杂变换需目检。图稿有误时修正相关层并在新目录重跑。工具不适配时用等效方式检查，记录未验证项。
- 增补时沿用确认过的 rules.json 与 reuse.json，启用 lock_retained。只替换指定图时再加一次性 replace_figures 名单。确认其他图未变。
- 只交合同要求的文件。result.json 使用真实 case_id、字段名、类型和路径。由最终 SVG 导出对应 PNG。全组原样 SVG 可使用上面的 --audit，改名时在配对表注明原名，交子集或变换格式时按合同另验。检查 manual_review 和配置依赖，不能把格式通过当成内容已正确。
