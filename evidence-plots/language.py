"""Localized captions and chart keys. User measurement/condition names are preserved."""
from records import fmt,short
from press import axis_label
ZH={
  "Two-sided 95% Student t CI":"双侧 95% Student t 区间","Two-sided t CI":"双侧 t 区间","Sample SD":"样本标准差",
  "Observations    |    Median and IQR":"观测值    |    中位数与四分位区间",
  "Observations    |    Median":"观测值    |    中位数","Median and IQR":"中位数与四分位区间",
  "Observations":"观测值","Median":"中位数","Modes × count":"众数 × 频数","No ties":"无重复",
  "Two-sided Student t interval":"双侧 Student t 区间","Sample standard deviation":"样本标准差","Standard error":"标准误",
  "Mean":"均值","Mean [95% CI]":"均值 [95% CI]","Mean [±1 SD]":"均值 [±1 SD]","Mean [±1 SE]":"均值 [±1 SE]",
  "Estimate [95% CI]":"估计值 [95% CI]","Events / valid":"事件数 / 有效数",
  "Measurements":"两次测量","Difference":"差值","Individual measurements":"个体观测","Association by group":"分组相关","Association":"相关","Pooled":"总体",
  "Group":"组别","All":"全体","Paired observations":"配对观测","Within-unit change":"个体变化",
  "Change":"变化量","Pairs":"配对差值","Before":"前","After":"后",
  "Filled, recorded     Open, missing value     Cross, absent row":"实心为已观测，空心为读数缺失，叉号为整行缺失",
  "Share (%)":"占比 (%)","Count":"频数","Density":"密度"
}
def translate(fig,d):
    from matplotlib.text import Text
    # Set translations only for annotation strings, never raw values or supplied names.
    keep={d.name(g) for g in d.order}|set(d.s.get("stage_labels",[]))|set(map(str,d.s.get("stages",[])))
    if d.extra.get("pair_rows"):
        from paired_rows import ids
        keep.update(ids(d))
        keep.update(d.extra["stage_columns"])
    for text in fig.findobj(Text):
        v=text.get_text()
        if not v or v in keep:continue
        out=ZH.get(v,v)
        out=out.replace(" (thick)","（粗线）").replace(" (thin)","（细线）").replace("[log10 scale]","[常用对数轴]")
        out=out.replace("unit not reported","单位未注明").replace("Change (","变化量 (")
        if out.startswith("Mean, "):out="均值，"+out[6:]
        if out.startswith("Mean   "):out="均值"+out[4:]
        if out=="n = 1 pair":out="n = 1 对"
        if out.startswith("n = ") and out.endswith(" pairs"):out=out[:-6]+" 对"
        if v!=out:text.set_text(out)

def caption(d):
    s=d.s
    dec=s.get("digits",2)
    f=lambda v:fmt(v,dec)
    k=d.kind
    values=d.stats
    pieces=["**"+s.get("title",s.get("ylabel",s.get("y","变量关系"))).rstrip("。")+"。**"]
    err={"ci95":"双侧 95% Student t 置信区间，自由度为独立单位数减一","sd":"均值上下一个样本标准差","se":"均值上下一个标准误","none":"未计算区间"}[d.method]
    def name(z):
        g=z["group"]
        return ("总体" if g=="Pooled" else "全体" if "group" not in s else d.name(g))+s.get("group_unit","")
    axis=axis_label(d).replace("unit not reported","单位未注明")
    if k=="dist":
        pieces.append(f"上方各点表示一条{axis}记录。相近的点只沿垂直方向错开，横向位置保留原值。菱形表示中位数。")
        if s.get("box"):pieces.append("有效观测不少于 2 个时，箱体两端为线性插值的第 25 和第 75 百分位，箱须延至距箱体不超过 1.5 倍四分位距的最远实测值。重合的边合并，须外观测均保留在点图中。")
        elif any(z["n"]>=5 for z in values):pieces.append("有效观测不少于 5 个的组另画第 25 至第 75 百分位，按线性插值计算。")
        if d.extra.get("mode_column"):pieces.append("出现重复测量值时，深色方点表示全部众数，乘号后为该值出现的次数。")
        if s.get("log"):pieces.append("横轴采用以 10 为底的对数刻度，统计量按原值计算。")
        if d.extra.get("overlap"):pieces.append("密集区域有叠点，以有效样本量为准。")
    elif k in ("mean","forest"):
        pieces.append(f"各组{axis}使用共同数轴。")
        if k=="mean":
            pieces.append("上方各点为单次观测，沿垂直方向错开。菱形为均值。" if s.get("raw") else "圆点为均值。")
            if d.method!="none":
                pieces.append("线段表示"+err+"。")
                if any(z["n"]<2 for z in values):pieces.append("样本不足两个时不画区间。")
            if d.method=="ci95" and sum(z["low"] is not None for z in values)>1 and "重叠" not in s.get("limit",""):
                pieces.append("区间是否重叠不能用来检验组间均值差。")
            if d.extra.get("overlap"):pieces.append("密集区域有叠点，以有效样本量为准。")
        else:pieces.append("点表示给定的估计值，"+("粗线" if s.get("outer_interval") else "线段")+"表示 "+s["interval"]+"。")
        if s.get("outer_interval"):pieces.append("细线表示 "+s["outer_interval"]+"。")
    elif k=="relation":
        pieces.append(("a 图显示" if s.get("summary_panel","group" in s) else "散点显示")+axis_label(d,"x")+" 与 "+axis+" 的完整观测。重合点可能遮挡。")
        from legends import observed_ranges
        pieces.append(observed_ranges(d))
        pieces.append("逐组列出相关系数，避免仅用合并值描述不同组的关系。" if "group" in s else "用散点核对相关方向与离群观测。")
        pieces.append("使用原始尺度的 "+("Pearson 相关系数。" if d.corr=="pearson" else "Spearman 秩相关系数，并列取平均秩。"))
        if d.extra.get("relation_panels"):
            pieces.append(f"b 至 {chr(96+len(values))} 图沿用相同的坐标范围，各自显示一个组及其样本量和相关系数。")
            peak=d.extra["max_group_multiplicity"]
            if peak>1:pieces.append("组内坐标相同的观测合为一个符号，面积随次数变化"+("，最多显示 4 次。样本量和系数使用全部完整观测。" if peak>4 else "。"))
        if s.get("marginals"):pieces.append("c、d 图使用与 a、b 相同的成对完整记录，分组显示两个变量的原始分布。点为观测，菱形为中位数，样本数不少于 5 时用横线表示四分位区间。")
        if s.get("xlog") or s.get("ylog"):pieces.append("、".join(a for a in ("x","y") if s.get(a+"log"))+" 轴采用以 10 为底的对数刻度。")
        if len(values)>1 and values[0]["r"] and all(z["r"] is not None and values[0]["r"]*z["r"]<0 for z in values[1:]):pieces.append("合并后的相关方向与各组内部相反。")
    elif k=="pair":
        a,b=s.get("stage_labels",s.get("stages",["前","后"]))
        z=values[0]
        pieces.append(f"a 图连接同一单位的两次{axis}测量，共 {z['n']} 对，另有 {z['incomplete']} 个单位无法配对。")
        if d.extra.get("pair_rows"):pieces.append("按未舍入的差值降序排列，圆点为第一阶段，三角为第二阶段。")
        if s.get("technical"):pieces.append("先在每个单位和阶段内对技术重复取均值。")
        spread=f"，样本标准差为 {f(z['sd'])}" if d.method=="none" and z.get("sd") is not None else ""
        pieces.append(f"b 图按{b}减{a}计算差值，完整配对等权，均值为 {f(z['mean'])}{spread}。"+("仅有一对，无法计算样本区间。" if z["n"]==1 else err+"。"))
        if d.extra.get("wide_changes"):pieces.append("c 图在相同上下限内展开每对差值，菱形表示均值，虚线为零点。")
        if z["low"] is not None:pieces.append(f"范围为 {f(z['low'])} 至 {f(z['high'])}。")
        pieces.append(f"增加 {z['positive']} 对，减少 {z['negative']} 对，持平 {z['zero']} 对。")
    elif k=="rate":
        from records import criterion
        pieces.append("按 "+criterion(d)+" 计入事件，分母仅含有效记录。分母为零时比例未定义。")
        if s.get("compare_counts"):
            eligible=[z for z in values if z["n"]]
            pieces.append("a 图给出各组事件数和有效记录数 n，b 图显示事件数占 n 的百分比。菱形标记各列最大值，包括并列。")
            for field,term in [("hits","事件数"),("pct","组内占比")]:
                peak=max(z[field] for z in eligible)
                top="、".join(name(z) for z in eligible if z[field]==peak)
                pieces.append(top+"的"+term+"最高，为 "+(str(peak) if field=="hits" else f(peak)+"%")+"。")
    elif k=="trend":
        pieces.append(f"{axis} 按{axis_label(d,'x')}真实间距绘制。只连接相邻的有效观测，不插补。")
        if d.extra.get("time_panels"):
            pieces.append("各面板使用相同的时间和读数尺度（"+"、".join(chr(97+i)+" 图为"+d.name(g) for i,g in enumerate(d.order))+"）。")
            if any(z["status"]!="used" for z in values):pieces.append("底纹表示该时点没有读数，宽度不表示持续时长。")
        if d.extra.get("gap_display")=="values":pieces.append("图下按时点列读数，并标出缺行与缺值。")
        if d.extra.get("nested"):pieces.append("大小不同的符号区分两组，嵌套符号表示同一时间的读数重合。")
        for g in d.order:
            group=[z for z in values if z["group"]==g]
            obs=[z for z in group if z["y"] is not None]
            info=f"{d.name(g)} 有 {len(obs)} 次有效观测"
            if obs:info+=f"，峰值为 {f(max(z['y'] for z in obs))}"
            for state,label in [("absent","缺行"),("missing y","缺值")]:
                times=[short(z["x"]) for z in group if z["status"]==state]
                if times:info+="，在 "+"、".join(times)+" "+label
            pieces.append(info+"。")
    elif k=="matrix":
        pieces.append("每对变量按共同非缺失行计算 "+d.corr.title()+" 相关。橙色至白色再至蓝色分别对应 −1、0 和 +1。每格印出系数与该对变量的有效数，灰格短横线表示无定义。")
        pairs=[z for z in values if z["feature"]!=z["other"] and z["r"] is not None]
        if pairs:
            z=max(pairs,key=lambda t:abs(t["r"]))
            pieces.append(f"{d.name(z['feature'])}与{d.name(z['other'])}的相关系数为 {f(z['r'])}，由 {z['n']} 对完整记录计算。")
        if any(t["r"] is None for t in values):pieces.append("横线表示系数未定义。")
    elif k=="hist":
        scale={"percent":"组内占比","density":"密度","count":"频数"}[s.get("scale","percent")]
        pieces.append("各组使用相同分箱，左闭右开，最后一箱包含右界。纵轴表示"+scale+"。")
        pieces.append("各组有效观测数为"+"、".join(name(z)+" "+str(z["n"]) for z in values if z["left"]==d.edges[0])+"。")
    metric=dict(mean="mean",dist="median",rate="pct",forest="estimate",relation="r").get(k)
    if metric:
        rows=[z for z in values if z[metric] is not None]
        if len(rows)>6:
            selected=[z for z in rows if z["group"] in s.get("highlight",[])]
            rows=selected if 0<len(selected)<=3 else [min(rows,key=lambda z:z[metric]),max(rows,key=lambda z:z[metric])]
        for z in rows:
            term={"dist":"中位数","mean":"均值","rate":"比例","relation":"相关系数","forest":"估计值"}[k]
            item=name(z)+(f"（n = {z['n']}）" if "n" in z else "")+term+"为 "+f(z[metric])
            if k=="rate":item+=f"%（{z['hits']}/{z['n']}）"
            if z.get("low") is not None:item+=f" [{f(z['low'])}, {f(z['high'])}]"
            if s.get("modes") and z.get("modes"):item+="，众数 "+"、".join(map(short,z["modes"]))+(" 各" if len(z["modes"])>1 else " ")+f"出现 {z['frequency']} 次"
            pieces.append(item+"。")
    if d.method=="ci95" and any(z.get("low") is not None for z in values):
        pieces.append("区间的精确覆盖依赖于"+("独立配对的差值" if k=="pair" else "组内独立观测")+"服从正态分布的假设。")
    if k in ("dist","mean","rate","relation"):
        empty=[name(z) for z in values if not z["n"]]
        if empty:pieces.append("、".join(empty)+"没有可用记录。")
    if "reference" in s:pieces.append("参考线位于 "+short(s["reference"])+"。")
    m=sum(r["status"]!="used" for r in d.rows)
    if m and (isinstance(s.get("group"),dict) or s.get("peak_bins")):
        lost=sum(r["status"]=="missing group" for r in d.rows)
        reasons=[]
        if lost:reasons.append(f"{lost} 条缺少分组信息")
        if m>lost:reasons.append(f"{m-lost} 条缺少分析所需的测量值")
        pieces.append(f"共 {len(d.rows)} 条原始记录，其中"+"，".join(reasons)+"。")
    elif m:pieces.append(f"共 {len(d.rows)} 条原始记录，其中 {m} 条存在缺失或无法配对，逐行处理见记录表。")
    if s.get("reference_column"):
        from reference import caption as ref_caption
        pieces.append(ref_caption(d))
    if isinstance(s.get("group"),dict):
        from strata import caption as group_caption
        pieces.append(group_caption(d))
    if s.get("peak_bins"):
        from histpeaks import caption as bin_caption
        pieces.append(bin_caption(d))
    pieces.extend(s[key].strip().rstrip("。.")+"。" for key in ("design","reason","limit") if s.get(key))
    pieces.append("数据来自"+s.get("source",s["input"]).rstrip("。")+"。")
    return "".join(dict.fromkeys(pieces))+"\n"
