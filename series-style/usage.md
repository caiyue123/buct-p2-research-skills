# 输入与复用

## 从原稿到第一份可检查的稿件

先用 SKILL.md 的三条命令。每份样式表都要逐字段核对。生成的 txt 只作生图草稿。计划改动后以核准的新值更新提示。模型稿不是原表，已固定的参数不得按返回图重新估算。工具不识别时按以下方式处理。

- 普通 SVG 可用 viewBox，或仅有正数宽高的 px 画布。缺 ID 的常见对象会按文档顺序获得 local_ 前缀的工作标识，只在工作树和输出中添加。若图没分组，先清点每个节点包含的图形与文字，按原布局在副本分组并验证。不要把图例、底色、连线或参考图当成节点。
- 平铺表识别 font_family、font_size、font_weight、text_color、node_fill、node_stroke、node_stroke_width、arrow_color、arrow_width，支持对应连字符或驼峰拼写。普通矩形卡片、文字和带标记的连线会提出角色建议。核对标题、对照组、箭头尖端与所有漏标对象。嵌套配色表或另有科学分组时，把每个明确的目标和值转换成下方角色表，逐个确认，不猜近似色。
- 纯文字组将获准的样式落实到子文字。简单原本同色的实心三角形箭头随箭杆更新，如工单要求保留原尖端则关闭该图 sync_matching_tips。共享异色尖端需另行分开。原件指定独立配色的图标会与旧插槽的继承色隔离。若工单明确要借用父层颜色，先确认实际目标并单独处理。
- 个别字体缺字会使整行回退。简单左对齐单行下标可在 isolate_subscripts 列表按文字 ID 分段，延用原基线与 Unicode 字符。必须查看字重、空格和尾部位置。居中、右对齐、公式及已有分段的原稿不要照搬。放大查看无方框、无错位。无字形的环境按工单使用已获准的备选字体并披露。
- 对文字与指定图标另做扩展画布渲染，比较图层独立可见区域与完整预览。覆盖、越界需定位到具体对象。透明度、百分比、裁切、滤镜及复杂变换可能影响估计。无法自动核查的图层应单独目检。允许的文字换行见下文。不要为了放行而删除检查。
- 配置的 node_map 按图和节点列出活字、位置与素材关联。bindings 指向 slots 和 assets，original_groups 供定位原图内沿用的子组。自定义工单的额外字段照常提供。图标路径和模型审阅文件只在允许时随交付物提供。

## 准备原件

prepare.py 接收输入目录、空工作目录及明确选定的图稿文件名。不要把图标、样式参考或已经导出的图当成新原稿。inventory.json 用于查原件，briefs.json 用于填写模型指令，plan.json 是可调整的工作计划。检查 review 提示，重点补齐缺 ID、未绑定角色、图标边界、变换和复杂箭头。没有标注时用工作副本补稳定 ID、分组和语义，保留原始材料并确认标注前后渲染一致。

自动识别以下简单、静态、带 viewBox 的输入。实际合同有其他结构时做无损转换，按原件复核。不要强行套用示例值。

- `style.json` 可为 `{"roles":{"card":{"fill":"#eff6fa","stroke":"#7799af","stroke-width":1.3},"label":{"font-family":"Arial","font-size":16,"fill":"#193e58"}}}`，也接受 styles 或直接角色表。SVG 上以 data-role、唯一同名 class 或相同 ID 标角色。只支持 fill、stroke、stroke-width、stroke-linecap、stroke-linejoin、color、font-family、font-size、font-weight。不能直接更改几何或路径。复杂 CSS 在工作副本中转换为等效属性，外链、动态内容和混合文本需先独立处理。
- `assets_map.json` 可为 `{"a":{"slot":"lamp.svg"},"b":{"slot":"lamp.svg"}}` 或 `{"stage_assets":{"illumination":"lamp.svg"}}`。前者按图名与插槽 ID，后者按原件 data-stage 定位。相对路径基于素材表，省略扩展名默认 .svg。每个图标独占 g，例如 `<g id="slot" data-stage="illumination" data-box="8 6 48 48"/>`。data-box 为局部 x y 宽 高。无此标注时按原图在 slots 下补 box，核对位置。标签和边不能放进图标组。多色素材按原件内容和最终矢量子树核验。
- `terms.csv` 表头 `from,to,scope,id`。scope 和 id 可省，scope 为 all、* 或图名，id 限制单个文字对象。只绑定完整的 text 或单层 tspan，保留空格和大小写。混合公式需逐段复核。通用词表可能有本图未用词条，检查草稿提示。
- 有角色、边界、节点、映射或箭头标记的对象须有稳定 ID。指定图名或对象的词条未命中时，核对拼写和适用范围。边界支持逗号或空格分隔。节点组加 data-node 或使用 node0、node1 等稳定 ID。文字允许边界用 data-frame 标明，顺序为整图 viewBox 的 x y 宽 高。prepare.py 会把同节点内这些文字和插槽列入 separate，合法重叠时按原图修改。
- 直线及单段绝对 M-L、M-H、M-V 的末端箭头可自动登记。核对 edge_checks 的 start、end、tolerance 与原图一致。渲染时分查箭头和线身，单个等腰三角形可辅助判断朝向。direction 为 review 或未登记的变换、折线、回路和曲线箭头须看实际图稿。

## 读图与模型记录

prepare.py 生成逐图 txt，按实际内容复核标签和分支。运行 series.py 时，`--review review.json` 可记录每图真实模型返回。file 相对 review.json。可写入 sha256 校验指定原件。applied 说明实际采纳的细节，limitations 说明偏差。使用前先看每张图，人工将获准的视觉选择落实到 plan.json。图像记录本身不改变科学文字、布局和指定素材。

```json
{"figures":{
 "a":{"file":"a.png","applied":"采用居中双行层级","limitations":"保留矢量原字形"},
 "b":{"file":"b.png","applied":"沿用相同标题层级","limitations":"保留原箭头"}
}}
```

只有工单明确允许选色且该角色没有指定填色时，才可在 review.json 顶层加 `"palette":{"role":"panel","allowed":["#eaf6f3","#eff4fa"]}`。示例值按工单替换。每图在 figures 条目里填 `"points":[[0.18,0.24],[0.72,0.24]]`，坐标从左上起按宽高归一化，选底板内部、避开字和边。review.py 读取每个 7 × 7 小块的 RGB 中位数，各图等权选出最接近的授权色，结果写入全组样式并留存取样记录。务必复核取样位置与成品。无可用色块时删去选色配置，按实际授权手工确定。已确认的基准不再取色。

同名交付时加 `--sources 原稿目录`，crosscheck.py 从原稿和词表重新逐处查找，核对标签、指定文字、原箭头坐标及常见节点底板。与 --audit 配合检查图稿身份和指定素材。检查 source_coverage 和 manual_review，未归类的底板、混合文本或改名文件需目检。不同填色可能是有意区分的对照组，按工单确认。

## 修改草稿

- 样式表可在顶层注明 units 为 px、pixel 或 pixels，以及 version、description。其他单位先按原图核算，避免直接套用像素数值。若有更多元数据，按原始含义区分角色与说明，将角色放进 roles，并逐项确认额外字段。
- 节点组内有文字、只有一个直接子矩形时，若矩形缺少类别，程序匹配相同位置、尺寸、圆角的底板。至少两个标注同角色的参照，含本图其他节点和别图同 ID 的底板，才填入建议角色。对照 briefs.json 的 surface_matches 逐项确认。证据弱时手动把 ID 加入 roles。若确属图例或例外，移出建议角色并给该图填写 `"keep_surface":{"p1":"原稿中的对照组保留灰底"}`。检查其他未标注的组、文本和不同形状，尤其不要把图例当底板。
- terms.csv 先精确匹配。仅对普通单层 text 尝试去除首尾 ASCII 空白，逐对象检查 term_matches 中 exact 为 false 的原文与新词。混合节点、上下标、有意保留的空白不得自动折叠。确需修改时在工作副本明确对应范围并保留批准的语义和排版。

若自建 plan.json，至少有 styles 和 figures。每图登记 name、source、nodes、edges、roles。所有文件路径基于计划目录，inputs 可指定 style、terms、assets_map 的相对路径。未指定时从计划和原稿目录查找同名表，多份时明确选择。原始表变更要核实后重新建基准。若没有对应输入文件，程序仅能核对显式计划，人工核实原始要求。

```json
{"styles":{"label":{"fill":"#193e58"}},"figures":[
 {"name":"a","source":"a.svg","roles":{"label":["caption"]},"nodes":["n"],"edges":[]},
 {"name":"b","source":"b.svg","roles":{"label":["caption"]},"nodes":["n"],"edges":[]}
]}
```

- candidate 指同构的候选 SVG。无此项时按源图套用已确认的视觉参数。位图不得传入 candidate。若有真实位图返回，可在顶层登记 `"model_review":{"a":{"file":"model/a.png","applied":"与返回图对应的具体改动","limitations":"保留源字形的原因"}}`。该记录只保存摘要和实际复核说明，不证明调用。复用计划不沿用旧模型记录。
- 有返回位图时，check_canvas 提示宽高比相对原稿 viewBox 偏差超过 1% 的图。此阈值用于提醒检查裁切、黑边及拉伸。检查原画布和留白，只把已核准的视觉细节放回原位。不要把模型图强行拉满。若任务要求原生模型图，按要求局部重试并如实说明仍有的偏差。
- 术语换行可给单图加 `"wrap":{"caption":{"lines":["Signal","intensity"],"line_height":16}}`。要求原 text 有 x，分行后仍是原词。裁切和遮挡优先查原因。确有权限时才开槽内 restore_visibility，或把纯色组 ID 放进 monochrome。
- card、panel、box、background、surface 的非白六位十六进制填充按纯色区域检测。可用 solid_fills 指定其他纯色对象的 ID 和色值。默认至少 80% 的可见变化像素接近目标色，每通道差小于 6。属于本地检查阈值。底板很小或描边较粗时按原图证据设置该图 solid_minimum 的逐 ID 比例。多色图标使用 visible_colors 核对色样存在及实际素材绑定，不以主色替代身份。与背景同色、全透明、轻微遮挡及复杂字体需另看真实渲染。
- preview 默认开启。关闭后没有像素证据。用相同渲染器及缩放生成交付预览。verify_result.py 对同名路径或同一对象内单一 SVG/PNG 配对并重渲染，白底合成后逐像素比较。其他命名用 `--pairs pairs.json` 补充 `[{"svg":"source/a.svg","png":"preview/1.png"}]`。指定非默认导出器或特殊尺寸时按合同复核实际预览，不能为通过检查擅改规格。

- 对登记的文字及插槽，临时解除本层和祖先的剪裁与蒙版，比较同一对象的可见像素。缺失超过 4 个像素且超过 2% 时停下复核。该阈值仅用于本地排错。图标内部造型、画布边缘截断、局部遮挡仍需目检，保留原稿有意设置的剪裁。
- 整组原样交付时加 `--audit run1/audit.json`。该文件应独立留在工作目录。逐一核对同名 SVG、约定的 reuse.json 与 rules.json 文件摘要，避免两张图和预览一起放错或配置串版。若 SVG 改名，在 pairs.json 的对应项加 name 写明原图名。预览支持同渲染器按比例导出，按实际尺寸重渲染。仅交子集、转其他格式或重写配置时，按实际要求另验内容并省略 --audit，核查记录会显示 audited_figures 为空。此时仅靠配对不能证明图稿身份。

## 增补或替换

旧计划可以用 frame 指明与原件 data-box 完全相同的外框，用 box 指明居中的实际图标框，宽高各至少为外框的 80%。不再叠加 ink_inset。用 --linked-at 指定最终配置的父目录，可自动按该位置计算原稿、素材、要求表的相对路径。使用锁定模式时同时带走生成的 rules.json。原件将不可达时应按合同采用可移植配置或单独配套提供素材。

有尖端描边的素材可能在 viewBox 之外留下像素。预览开启时，对纯平移插槽按实际可见范围检查。发现越界只在原框内等比缩小一次，记录 ink_corrections 和 ink_inset，保留原始 box 和素材。单侧内缩超过短边 10% 或再次越界时停止复核。此值是本地保护阈值。复杂变换下 overflow_px 为空，按实际预览人工检查。需要严格固定图标尺寸时设置 ink_inset 为 0，越界时由人工决定如何处理。

如果工单允许把源稿、指定素材及原始要求表随配置交付，执行 series.py 时可加 `--portable`。生成的 reuse.json 内含这些输入的完整 UTF-8 文本和摘要。只在允许分发且大小满足约定时使用。不会包含模型返回位图。单独复制配置到空目录，用 series.py 直接复跑，并对比输出图稿。需要改稿时先用 `python -B /skills/weekly-skill/reuse.py reuse.json edit` 展开成 edit/plan.json 和 inputs，再修改并重新生成。

默认配置保留相对引用。按原计划的目录关系携带所需素材，若改变文件位置则重新计算相对路径并核对摘要。verify_result.py 返回 reuse_modes，linked 表示需要原件，portable 表示内含输入。检查原件存在不代表重跑能成功，实际运行并打开成品。合同要求自定义配置时，明确提供角色、字体、色值、线宽、图标到阶段的映射、术语范围与所需素材位置。

将确认过的 rules.json、reuse.json 连同相对路径指向的源图、词表和素材保留在独立位置。提交要求的配置应可定位所需素材，文件名与内容按合同调整，不在公开作品包放入位图或运行目录。

- 新增图时令 reference_rules 指向已批准的 rules.json，启用 `"lock_retained":true` 并补充新图，核对所有既有 SVG 摘要。需要新素材或新术语时，先明确规则变化，另存基准。
- 只替换 B 时在上述设置上加 `"replace_figures":["B"]`。保留原有图名清单，把 B 的 source 指向获准的新原稿。锁定其他图，审核 changed 和实际差异。接受本轮后改用新一对 rules.json 与 reuse.json，名单自动清除。只比较 SVG 字节，跨环境序列化可能导致差异。
