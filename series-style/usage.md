# 输入与复用

## 准备原件

prepare.py 接收输入目录、空工作目录及明确选定的图稿文件名。不要把图标、样式参考或已经导出的图当成新原稿。inventory.json 用于查原件，briefs.json 用于填写模型指令，plan.json 是可调整的工作计划。检查 review 提示，重点补齐缺 ID、未绑定角色、图标边界、变换和复杂箭头。没有标注时用工作副本补稳定 ID、分组和语义，保留原始材料并确认标注前后渲染一致。

自动识别以下简单、静态、带 viewBox 的输入。实际合同有其他结构时做无损转换，按原件复核。不要强行套用示例值。

- `style.json` 可为 `{"roles":{"card":{"fill":"#eff6fa","stroke":"#7799af","stroke-width":1.3},"label":{"font-family":"Arial","font-size":16,"fill":"#193e58"}}}`，也接受 styles 或直接角色表。SVG 上以 data-role、唯一同名 class 或相同 ID 标角色。只支持 fill、stroke、stroke-width、stroke-linecap、stroke-linejoin、color、font-family、font-size、font-weight。不能直接更改几何或路径。复杂 CSS 在工作副本中转换为等效属性，外链、动态内容和混合文本需先独立处理。
- `assets_map.json` 可为 `{"a":{"slot":"lamp.svg"},"b":{"slot":"lamp.svg"}}` 或 `{"stage_assets":{"illumination":"lamp.svg"}}`。前者按图名与插槽 ID，后者按原件 data-stage 定位。相对路径基于素材表，省略扩展名默认 .svg。每个图标独占 g，例如 `<g id="slot" data-stage="illumination" data-box="8 6 48 48"/>`。data-box 为局部 x y 宽 高。无此标注时按原图在 slots 下补 box，核对位置。标签和边不能放进图标组。多色素材按原件内容和最终矢量子树核验。
- `terms.csv` 表头 `from,to,scope,id`。scope 和 id 可省，scope 为 all、* 或图名，id 限制单个文字对象。只绑定完整的 text 或单层 tspan，保留空格和大小写。混合公式需逐段复核。通用词表可能有本图未用词条，检查草稿提示。
- 有角色、边界、节点、映射或箭头标记的对象须有稳定 ID。指定图名或对象的词条未命中时，核对拼写和适用范围。边界支持逗号或空格分隔。节点组加 data-node 或使用 node0、node1 等稳定 ID。文字允许边界用 data-frame 标明，顺序为整图 viewBox 的 x y 宽 高。prepare.py 会把同节点内这些文字和插槽列入 separate，合法重叠时按原图修改。
- 直线及单段绝对 M-L、M-H、M-V 的末端箭头可自动登记。核对 edge_checks 的 start、end、tolerance 与原图一致。渲染时分查箭头和线身，单个等腰三角形可辅助判断朝向。direction 为 review 或未登记的变换、折线、回路和曲线箭头须看实际图稿。

## 修改草稿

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

将确认过的 rules.json、reuse.json 连同相对路径指向的源图、词表和素材保留在独立位置。提交要求的配置应可定位所需素材，文件名与内容按合同调整，不在公开作品包放入位图或运行目录。

- 新增图时令 reference_rules 指向已批准的 rules.json，启用 `"lock_retained":true` 并补充新图，核对所有既有 SVG 摘要。需要新素材或新术语时，先明确规则变化，另存基准。
- 只替换 B 时在上述设置上加 `"replace_figures":["B"]`。保留原有图名清单，把 B 的 source 指向获准的新原稿。锁定其他图，审核 changed 和实际差异。接受本轮后改用新一对 rules.json 与 reuse.json，名单自动清除。只比较 SVG 字节，跨环境序列化可能导致差异。
