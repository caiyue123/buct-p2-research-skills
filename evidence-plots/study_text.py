"""Bilingual, data-bound legends. Keep diagnostics separate from statistical uncertainty."""
from records import criterion,fmt
from comparisons import mode,contrasts
from studies import tr,gname,num,axis

def rationale(d):
    return {
      "threshold":tr(d,"The threshold is shown on the measurement scale. Comparing counts and fractions on separate aligned axes exposes changing denominators.",
                    "在原量尺上标出界值，让读者对照原始分布、事件数和组内比例，检查分母的影响。"),
      "influence":tr(d,"A scatter plot retains the joint distribution. The second panel tests whether the direction depends on any single observation.",
                    "保留二维坐标，再检验相关方向是否依赖某一条观测。"),
      "contrast":tr(d,"Plotting the differences against zero makes the size and direction of each contrast explicit while preserving the original distributions.",
                    "保留原始分布，把各组相对参照的差值放在同一零线上，直接比较差值大小和方向。")
    }[mode(d)]

def legend(d):
    s=d.s
    zh=s.get("lang")=="zh"
    def t(en,cn):return cn if zh else en
    def ls(xs):return ("、" if zh else ", ").join(xs)
    rows=d.stats
    k=mode(d)
    names=lambda z:gname(d,z["group"])
    def noun(v):return v[0].lower()+v[1:] if len(v)>1 and v[1].islower() else v
    end=t(".","。")
    caption=[]
    def sentence(text):
        if text:caption.append(text.strip().rstrip(".。")+end)
    units="" if not d.unit or d.unit in ("unit not reported","单位未注明") else " "+d.unit
    title=s.get("title") or {
        "threshold":t("Observations relative to a threshold","界值两侧的观测分布"),
        "influence":t("Sensitivity of the association to individual observations","单条观测对相关的影响"),
        "contrast":t("Distributions and differences between groups","原始分布与组间差值")
    }[k]
    sentence(s.get("design",""))
    if k=="threshold":
        rule=criterion(d)
        sentence(t(f"a, Each symbol represents one measurement. Squares meet the criterion ({noun(rule)}). The dashed line marks the cutoff. Displacement perpendicular to the measurement axis separates observations",
                   f"a，每个点为一条实测值，方形达到条件。虚线对应判定条件 {rule}。点只沿垂直于测量轴的方向避让"))
        sentence(t("b,c, Counts and percentages among valid observations (n) in each group. Diamonds mark all maxima on each axis",
                   "b、c，事件数和在各组有效记录（n）中的百分率。菱形标出各列全部最高值"))
        if d.extra.get("fraction_readout"):
            sentence(t("Each fraction pairs the event count with its own valid denominator",
                       "分数由该组事件数和有效记录数构成"))
        good=[z for z in rows if z["n"]]
        def leaders(field):
            high=max(z[field] for z in good)
            return [z for z in good if z[field]==high]
        nh,ph=leaders("hits"),leaders("pct")
        if nh[0]["hits"]==0:
            total=sum(z["n"] for z in good)
            sentence(t(f"None of the {total:,} valid observations met the criterion. All groups with data tied at zero",
                       f"{total:,} 条有效观测中无一满足条件，所有有数据的组均为零"))
        elif len(nh)+len(ph)<=8:
            sentence(t("Highest count in ","事件数最高的组为 ")+ls(names(z)+" ("+str(z["hits"])+"/"+str(z["n"])+")" for z in nh))
            sentence(t("Highest percentage in ","组内百分率最高的组为 ")+ls(names(z)+" ("+str(z["hits"])+"/"+str(z["n"])+", "+num(d,z["pct"])+"%)" for z in ph))
        else:sentence(t("Maximum count ","最大事件数 ")+str(nh[0]["hits"])+t(" and maximum percentage ","，最高比例 ")+num(d,ph[0]["pct"])+"%")
    elif k=="influence":
        statistic="Pearson r" if d.corr=="pearson" else "Spearman ρ"
        joint=noun(axis(d,"x"))+t(" and "," 与 ")+noun(axis(d))
        sentence(t(f"a, Paired observations of {joint}","a，"+joint+" 的共同有效观测"))
        if d.extra["max_multiplicity"]>1:
            cap=t(", capped at eight", "，超过八条按八条绘制") if d.extra["max_multiplicity"]>8 else ""
            sentence(t("White centres indicate repeated coordinates. Outer symbol area encodes the number of observations at each position"+cap,
                       "白心表示同一坐标有多条记录。符号外轮廓面积表示该坐标的记录数"+cap))
        if d.extra["shared_positions"]:
            m=d.extra["shared_positions"]
            sentence(t(("A dark diamond marks one position" if m==1 else f"Dark diamonds mark {m} positions")+" shared by multiple groups",
                       f"深色菱形为不同组共有的 {m} 个坐标"))
            shared=[z for z in d.locations if sum(k>0 for k in z["counts"].values())>1]
            profiles={tuple(z["counts"].items()) for z in shared}
            if len(profiles)==1 and len(d.order)<=4:
                terms=[gname(d,g)+" × "+str(k) for g,k in next(iter(profiles)) if k]
                sentence(t("Each shared position contains ","每个共有坐标的构成为 ")+ls(terms))
        sentence(t(f"b, Black points indicate {statistic} for all complete pairs in each row (n). Capped segments span the defined estimates after omitting one pair at a time. These are sensitivity ranges, not confidence intervals",
                   f"b，黑点为每行全部 n 对有效观测的 {statistic}。两端有短线的线段表示逐一留出一对后有定义的系数范围，仅表示敏感性，不是置信区间"))
        if d.extra.get("circled"):
            sentence(t("Rings mark coordinates where omitting one observation reverses the sign for at least one row in b",
                       "圆圈标出留出一条记录后使 b 中至少一行系数反号的坐标"))
        if d.corr=="spearman":sentence(t("Ties receive average ranks, recalculated for each omission","每次留出后重新计算并列平均秩"))
        if any(z['undefined'] or z["r"] is None for z in rows):
            sentence(t("A dash indicates insufficient pairs or a constant variable. Undefined deletions are excluded from the ranges",
                       "短横线表示数对不足或至少一列恒定。范围不含无定义的结果"))
        main=rows[0]
        if main["r"] is not None:
            msg=names(main)+f" (n = {main['n']}), "+statistic+" = "+num(d,main["r"],True)
            if main['loo_min'] is not None:
                msg+=t(", omission range ","，留出范围 ")+num(d,main["loo_min"],True)+t(" to "," 至 ")+num(d,main["loo_max"],True)
            sentence(msg)
        else:sentence(t("The first row contains ","第一行有效观测对数为 ")+str(main["n"])+t(" complete pairs",""))
        if len(rows)>1:
            def within(z):
                value=num(d,z["r"],True) if z["r"] is not None else t("undefined","未定义")
                return names(z)+" "+value+" (n = "+str(z["n"])+")"
            sentence(t("Within groups, ","各组的系数为 ")+ls(within(z) for z in rows[1:]))
        if len(rows)>1 and main["r"] and all(z['r'] is not None and z['r']*main['r']<0 for z in rows[1:]):
            sentence(t("Every within-group coefficient has the opposite sign to the pooled coefficient","所有组内系数和合并系数的方向相反"))
        cross=[names(z)+" ("+str(len(z["reversals"]))+"/"+str(z["n"])+")" for z in rows if z["reversals"]]
        if cross:sentence(t("Omissions reversing the sign occurred in ","出现反号的组及相应留出次数为 ")+ls(cross))
        if all(z["stable_direction"] for z in rows):
            sentence(t("No single omission changed a sign or left a coefficient undefined","逐次留出均未改变符号，所有系数均有定义"))
    else:
        median=s.get("center")=="median"
        center=t("medians","中位数") if median else t("means","均值")
        if d.extra.get("contrast_rows"):
            sentence(t("a, Each circle represents one observation of "+noun(axis(d))+". Vertical offsets separate observations. Diamonds mark group "+center+". Each row gives the group size (n) and the corresponding comparison in b",
                       "a，每个圆点为一个 "+axis(d)+" 观测。仅沿竖直方向避让。菱形表示各组"+center+"。每行列出有效观测数 n，并与 b 中的比较对齐"))
        else:
            sentence(t("a, Each point is one observation of "+noun(axis(d))+". Horizontal displacement separates observations. Short black lines and numbers above groups show "+center+", with n valid observations per group",
                       "a，每点为一个 "+axis(d)+" 观测。仅沿水平方向避让。黑短线与上方数值表示"+center+"，n 为各组有效观测数"))
        if "blocks" in s:
            left,right=s["arm_labels"]
            sentence(t(f"Within each condition, {left} appears on the left and {right} on the right",
                       f"每个条件下，左列为 {left}，右列为 {right}"))
        if len(rows)<=8:
            if "blocks" in s:
                groups={z["group"]:z["n"] for z in rows}
                counts=ls(k+" "+str(groups[a])+"/"+str(groups[b]) for k,a,b in contrasts(d))
                sentence(t("Sample sizes (","各条件的样本量（")+"/".join(s["arm_labels"])+t("), ","）为 ")+counts)
            else:
                sentence(t("Group sizes, ","各组样本量为 ")+ls(names(z)+" (n = "+str(z["n"])+")" for z in rows))
        if s.get("log"):sentence(t("The raw axis is logarithmic (base 10). Differences use the original scale","原值轴为 10 为底的对数坐标，差值使用原量尺"))
        if "blocks" in s:
            arm=s["arm_labels"]
            direction=arm[1]+" − "+arm[0]
            sentence(t("b, Differences between group "+center+" within each condition ("+direction+")","b，各条件下的组间"+center+"差（"+direction+"）"))
        else:sentence(t("b, Differences between group "+center+", each comparison group minus the reference group "+gname(d,str(s["control"])),
                        "b，各比较组减去参考组 "+gname(d,str(s["control"]))+" 的"+center+"差"))
        sentence(t("Diamonds show differences and the dashed line marks zero","菱形表示差值，虚线为零差值"))
        if any(not z["n"] for z in rows):sentence(t("Dashes mark estimates unavailable for groups with no valid values","空组及相关比较无法估计，以短横线表示"))
        if d.method=="ci95":
            sentence(t("Bars show two-sided 95% Welch t confidence intervals for independent observations, without adjustment for multiple comparisons",
                       "误差线为独立样本均值差的双侧 95% Welch t 置信区间，未作多重比较校正"))
            if any(z["control"] is not None and z["low"] is None for z in rows):
                sentence(t("Intervals require two or more observations per group and positive estimated standard error","每组至少两条观测且标准误大于零才给出区间"))
        else:sentence(t("Differences are descriptive","仅作描述性比较"))
        examples=[z for z in rows if z['delta'] is not None]
        if examples:
            if len(examples)>4:
                sentence(t(f"Panel b shows {len(examples)} estimable differences","b 中共有 "+str(len(examples))+" 个可估计的差值"))
            written=[]
            for z in examples if len(examples)<=4 else examples[:1]:
                tag=z.get("block") or names(z)+" − "+gname(d,z["control"])
                val=num(d,z["delta"],True)+units
                if z["low"] is not None:val+=t(" (95% CI ","（95% CI ")+num(d,z["low"])+t(" to "," 至 ")+num(d,z["high"])+units+t(")","）")
                if zh:written.append(tag+" 的"+("中位数差" if median else "均值差")+"为 "+val)
                elif "block" in z:written.append(val+" ("+tag+")")
                else:written.append(val+" for "+tag)
            if zh:
                for item in written:sentence(item)
            elif len(written)==1:
                sentence(t("The difference was ","差值为 ")+written[0])
            else:
                subject=t("The median differences were " if median else "The mean differences were ","各中位数差为 " if median else "各均值差为 ")
                sentence(subject+(ls(written) if zh else ", ".join(written[:-1])+" and "+written[-1]))
        else:sentence(t("No contrast can be estimated. Rows read, ","缺少完整比较。读入行数 ")+str(len(d.rows)))
    if isinstance(s.get("group"),dict):
        import strata
        sentence(strata.caption(d))
    removed=sum(r["status"]!="used" for r in d.rows)
    if removed:sentence(t(f"Records omitted for missing required fields, {removed} of {len(d.rows)}",f"{len(d.rows)} 条记录中有 {removed} 条因必要字段缺失排除"))
    sentence(s.get("limit",""))
    sentence(t("Data from ","数据来自 ")+s.get("source",s["input"]))
    return "**"+title.rstrip(".。")+end+"** "+("" if zh else " ").join(caption)+"\n"
