"""Render only measured values. Intervals and descriptive stress checks have different encodings."""
import math
from pathlib import Path
import numpy as np

METHOD={'paired':'配对 t','welch':'Welch 两样本 t','student':'等方差两样本 t','anova':'单因素方差分析',
        'welch_anova':'Welch 单因素方差分析','kruskal':'Kruskal–Wallis 秩检验','describe':'分布描述',
        'pearson':'Pearson 相关','linear':'一元线性回归','spearman':'Spearman 秩相关'}
CORR=('pearson','spearman','linear')
TWO=('welch','student','paired')
def fmt(x):
    if x is None:return '—'
    return f'{float(x):.6g}' if x!=0 else '0'
def pv(x):
    if x is None:return '不可估'
    return fmt(x) if x>0 else '数值下溢或边界值（计算返回 0）'
def ci(x):
    return f'[{fmt(x[0])}, {fmt(x[1])}]' if x and x[0] is not None else '不可估'
def direction(x):
    return '正' if x>0 else '负' if x<0 else '零'
def decision(v):
    p=v.get('holm_p',v.get('p'))
    if p is None:return '证据不足，检验未完成'
    if p>=v['alpha']:return '未检出均值差异，不能断言相等'
    return v['order'][0]+(' 高于 ' if v['estimate']>0 else ' 低于 ')+v['order'][1]
def percent(v):return f"{(1-v['alpha'])*100:g}%"
def takeaway(v):
    m=v['method']
    u=v['unit']
    p=v.get('p')
    a=v['alpha']
    val=v.get('estimate')
    if m=='describe':
        return '，'.join(str(g['group'])+(' 均值 '+fmt(g['mean'])+' '+u if g['n'] else ' 无有效值') for g in v['groups'])+'。' if v['groups'] else '没有可描述的组。'
    if m in TWO:
        if val is None:return '无法估计预定的均值差。'
        prefix=f"{'−'.join(v['order'])} 均值差 {fmt(val)} {u}"
        if m=='paired':prefix=f"{v['n']} 个完整对中，"+prefix
        if p is None:return prefix+'，仅作描述。'
        basis='Holm 校正后，' if 'holm_p' in v else ''
        text=f"{prefix}，{percent(v)} 置信区间 {ci(v['ci'])} {u}。{basis}{decision(v)}。"
        if 'target' in v:
            z=v['target'];cut=fmt(z['absolute'])
            goal={'increase':'增加超过 ','decrease':'减少超过 ','absolute':'变化幅度超过 '}[z['direction']]
            lo,hi=v['ci'];size=z['absolute']
            below={'increase':hi<=size,'decrease':lo>=-size,'absolute':lo>=-size and hi<=size}[z['direction']]
            verdict=('区间支持' if v['target_met'] else '区间排除了' if below else '尚不能确认')
            text=verdict+goal+cut+' '+u+'。'+text
        if v.get('reversed'):text+='若按读数加权，方向会反转。'
        if v.get('roster'):
            lo,hi=v['roster']['bounds']
            missing=sum(g['unobserved'] for g in v['roster']['groups'])
            if not missing:text+='登记对象均已测齐，全体的实际均值差已知。'
            elif lo<=0<=hi:text+='把未完成测量的对象也计入时，全体差值不能确定为严格正或严格负。'
            else:text+='考虑未完成测量的对象，全体均值差仍为'+('正' if lo>0 else '负')+'。'
        return text
    if m in CORR:
        if val is None:return '无法判断合并关联方向。'
        label={'pearson':'Pearson r','spearman':'Spearman ρ','linear':'每增加 1 '+v['x_unit']+' 的斜率'}[m]
        item='合并' if len(v['groups'])>1 else '样本'
        sign='正' if val>0 else '负' if val<0 else '零'
        what='线性关联' if m!='spearman' else '单调关联'
        text=f"{item} {label} = {fmt(val)}"+(' '+u if m=='linear' else '')+f"（n = {v['n']}）。"
        if v.get('cluster'):
            w=v['cluster']
            text+=f"记录按 {w['n']} 个簇重抽时，{percent(v)} 探索区间{ci(w['ci'])}。逐行 p 值仅用于独立假设下的对照。"
        elif p is not None:text+=('按独立观测假设，样本支持'+sign+'向'+what if p<a else '尚无充分证据支持非零'+what)+'。'
        if len(v['groups'])>1:
            ok=[g for g in v['groups'] if g['association'] is not None]
            dirs={direction(g['association']) for g in ok}
            if not ok:text+='没有能够估计组内趋势的组。'
            elif len(dirs)>1:text+='各组方向不一致，合并方向不能代表每组。'
            else:
                word=next(iter(dirs))
                text+=f"{len(ok)}/{len(v['groups'])} 组可估，组内估计"+('均' if len(ok)>1 else '')+'为'+word+'。'
                if all(g['association']*val<0 for g in ok):
                    text+='可估组与合并趋势相反，不能按合并方向描述各组。'
            if len(ok)!=len(v['groups']):text+='其余组缺少可判断方向的证据。'
        return text
    if p is None:return '指定的总体检验无法估计，保留下列可用结果。'
    what='分布' if m=='kruskal' else '均值'
    text=f'有证据表明至少两组的{what}不同。' if p<a else f'组间{what}差异证据不足，不能据此认定相同。'
    if v.get('comparisons'):
        hits=[z for z in v['comparisons'] if z['reject']]
        if hits and len(hits)<=4:text+='Holm 校正后，'+'，'.join('−'.join(z['order'])+' 的均值差为 '+fmt(z['estimate'])+' '+u for z in hits)+'。'
        elif hits:text+='Holm 校正后有 '+str(len(hits))+' 项对比检出差异。'
        elif all(z['p'] is not None for z in v['comparisons']):text+='预定对比经 Holm 校正后均未检出差异。'
    return text


def detail(v):
    """Include the denominator, comparison direction, selection rules and scope next to each claim."""
    m=v['method'];q=percent(v);u=v['unit'];a=v['alpha']
    out=[]
    if v.get('issues'):out.append('**结论范围受限**　'+'。'.join(v['issues'])+'。')
    if m in TWO:
        if v['p'] is not None:
            out.append(f"{METHOD[m]}，双侧 t = {fmt(v['t'])}，df = {fmt(v['df'])}，p = {pv(v['p'])}。"
                f"标准化差 {v['standardized_type']} = {fmt(v['standardized'])}，上面的区间针对原量纲均值差。")
        if 'holm_p' in v:out.append(f"Holm p = {pv(v['holm_p'])}，Bonferroni {q} 同时区间 {ci(v['simultaneous_ci'])} {u}。")
        if v.get('discordance'):out.append('Holm 的逐步检验与 Bonferroni 区间不同步。按预定的 Holm 判定，不能同时断言该区间排除零。')
        if 'holm_p' in v and v['p'] is not None and v['p']<a<=v['holm_p']:
            out.append('单项检验达到阈值，但把预定比较一起考虑后证据不足。普通区间只描述这一项。')
        if 'target' in v:
            t=v['target']
            rule={'increase':'区间下限严格大于 '+fmt(t['absolute']),
                  'decrease':'区间上限严格小于 '+fmt(-t['absolute']),
                  'absolute':'整个区间严格位于 ±'+fmt(t['absolute'])+' 以外'}[t['direction']]
            out.append('实际目标要求'+rule+' '+u+'，依据为'+str(t['basis']).rstrip('。')+'。'
                 '判定使用未舍入值。双侧 p 值检验的是均值差为零，不能单凭该值确认实际目标。')
        if 'pairs' in v:
            p=v['pairs'];g,h=v['order']
            out.append(f"登记 {p['total']} 个编号，{g} 有效 {p['valid'][0]} 个，{h} 有效 {p['valid'][1]} 个，"
                       f"主分析用 {p['complete']} 个完整对。配对 t 推断要求对象间独立，重点检查差值分布。")
            dist=v['difference_profile']
            if dist['n']:
                out.append(f"按对象计算配对差，中位数 {fmt(dist['median'])} {u}，样本 SD {fmt(dist['sd'])} {u}。"+
                           ('差值按 1.5 IQR 标记待查编号 '+'、'.join(dist['flag_ids'][:12])+'，保留在分析中。' if dist['flag_ids'] else
                            '差值按 1.5 IQR 未标记异常。' if dist['n']>=4 else '少于四对，未作差值 IQR 标记。'))
            if p['gaps']:
                labels=dict(absent='无记录',invalid='格式非法',missing='缺失',outside_approved_bounds='超出允许范围')
                lines=[f'|失伴编号|{g} 均值（{u}）或原因|{h} 均值（{u}）或原因|','|---|---|---|']
                for row in p['sides'][:15]:
                    values=[str(row['unit']).replace('|','\\|')]
                    for name,val in zip([g,h],row['values']):
                        if val is not None:values.append(fmt(val))
                        else:
                            reasons=p['gaps'][row['unit']][name]
                            values.append('、'.join(labels.get(w.split(':')[-1],w) for w in reasons))
                    lines.append('|'+'|'.join(values)+'|')
                out+=['\n'.join(lines),('仅列前 15 个编号，完整名单见 facts.json。' if len(p['gaps'])>15 else '')+
                      '失伴对象可能与完整对不同，完整对的结果未必适用于全体。']
        if v.get('roster'):
            z=v['roster'];low,high=z['bounds']
            note='差值始终为正' if low>0 else '差值始终为负' if high<0 else ('差值固定为零' if high==low==0 else '无法确定严格的正负方向')
            first,second=v['order']
            if not sum(g['unobserved'] for g in z['groups']):
                out.append(f"**登记全体均已测齐**　{first}−{second} 的实际均值差为 {fmt(low)} {u}。上下界相同，无需代入缺测值。")
            else:
                out.append(f"**登记全体的可能范围**　{note}，{first}−{second} 均值差的界限为 {ci(z['bounds'])} {u}。"
                           f"两侧的对象均值限于 {ci(z['range'])} {u}（{str(z['basis']).rstrip('。')}）。"
                           f"保留已知侧，下界将未知的 {first} 取 {fmt(z['range'][0])}、{second} 取 {fmt(z['range'][1])}，上界时互换。"
                           "这些界限描述有限名册在缺测条件下的可能取值，不表示抽样置信度。")
        if v.get('reading_delta') is not None and v['collapsed_readings']:
            out.append(f"**权重检查**　相同纳入对象若改为每条有效读数等权，差为 {fmt(v['reading_delta'])} {u}。"
               +('组内各对象的有效读数一样多，两种权重相同。' if v['equal_weights'] else
                 ('方向发生反转。' if v['reversed'] else '未见严格的正负反转。')+'逐条平均会给读数多的对象更大权重，主分析保持对象等权。'))
        inter=v.get('intersection')
        if inter and inter['changed']:
            out.append('若要求所有指标齐全，两组样本量变为 '+ '、'.join(map(str,inter['n']))+'，'
                +('差值不可估' if inter['estimate'] is None else '均值差为 '+fmt(inter['estimate'])+' '+u)+('，方向反转' if inter['reversed'] else '')+'。该子集仅供核对样本构成。')
    elif m in CORR:
        if v['p'] is not None:
            label='，df = '+fmt(v['df']) if v['df'] is not None else ''
            out.append(f"{METHOD[m]}{label}，双侧 p = {pv(v['p'])}，{v['ci_method']} {q} 区间 {ci(v['ci'])}。")
            if m=='linear':
                out.append(f"截距 {fmt(v['intercept'])}，R² = {fmt(v['r2'])}，t = {fmt(v['t'])}。"
                    f"最大 Cook 距离 {fmt(v['max_cook'])}，对应查询记录 {v['max_cook_record']}。还需核查线性、方差和影响点。")
            if m=='spearman':
                out.append(f"p 值方法为 {v['p_method']}。成对自助重采样 {v['valid_bootstrap']}/2000 次有效，种子 {v['seed']}，百分位区间供探索。")
                if 'calibration_note' in v:out.append('样本量有限，渐近 p 可能不可靠。若可交换性有依据，可事先选定置换检验。')
                if 'calibration' in v:
                    z=v['calibration'];out.append(f"按绝对秩相关计双尾，极端排列 {z['extreme']}/{z['permutations']}，{z['correction']}。")
            if v.get('discordance'):out.append('检验与区间计算方法不同，是否越过零与 p 值判定不一致，需复核近似条件。')
        if v.get('cluster'):
            z=v['cluster']
            out.append(f"**整簇重抽**　{z['basis']}。簇键为 "+'、'.join(z['columns'])+
                f"。{z['n']} 簇中有 {z['singletons']} 簇只包含一行，最大簇 {z['largest']} 行。"
                f"整簇有放回抽取，{z['valid']}/{z['draws']} 次有效，种子 {z['seed']}，{q} 百分位区间 {ci(z['ci'])}。"
                "估计量仍按记录加权。此区间依赖簇间独立且可交换的假设，无法证明分组对应真实抽样单位。")
        if v.get('decomposition'):
            z=v['decomposition']
            driver=next((g for g in v['groups'] if g['group']==z.get('largest_group')),None)
            note=''
            if driver:
                note=(f"组间项中绝对贡献最大的是 {driver['group']} 组（{fmt(driver['between_contribution'])}）。"
                      f"该组完整对的两列均值为 {fmt(driver['mean_x'])}、{fmt(driver['mean'])}，"
                      f"全部完整对的对应均值为 {fmt(z['mean_x'])}、{fmt(z['mean_y'])}。")
            out.append(f"**分组如何影响合并方向**　协方差按 n−1 分摊，组内 {fmt(z['within'])}，组间 {fmt(z['between'])}，总和 {fmt(z['total'])} "
                f"({v['x_unit']} × {u})。"+('组间差异抵消并超过组内趋势。' if z['within']*z['total']<0 else '')+
                note+f"扣除各自组均值后的描述性 r = {fmt(z['centered_r'])}。")
        available=sum(g['y_n'] for g in v['groups'])
        if available>v['n']:
            out.append(f"分组内共有 {available} 个有效 {v['y']} 值，其中 {available-v['n']} 个因缺少有效 {v['x']} 值未参与关联估计。")
        out.append(f"单列汇总用全部有效 {v['y']}，关联分析只用 {v['x']}（{v['x_unit']}）与 {v['y']}（{u}）两列完整记录。"
                   +('各组估计只描述样本，不能替代交互检验。' if len(v['groups'])>1 else '')+
                   '观察关联不能证明因果关系。')
    elif m!='describe':
        if v['p'] is not None:
            if m=='kruskal':
                out.append(f"H = {fmt(v['H'])}，df = {v['df']}，p = {pv(v['p'])}，(H−k+1)/(N−k) = {fmt(v['estimate'])}。小组样本有限时渐近 p 可能不稳。秩差不自动等于中位数差。")
            else:
                out.append(f"{METHOD[m]}，F({fmt(v['df'][0])}, {fmt(v['df'][1])}) = {fmt(v['F'])}，p = {pv(v['p'])}，"
                           f"描述性 η² = {fmt(v['eta2'])}。总体检验不指明哪两组有差异。")
        if v.get('comparisons'):
            out+=['预定的 '+str(len(v['comparisons']))+' 个双侧 Welch 对比，差值单位为 '+u+'。按 Holm p 判断，另列 Bonferroni 同时区间。',
                  f'|比较|差值|普通 {q} 区间|同时 {q} 区间|t|df|原始 p|Holm p|判断|\n|---|---:|---|---|---:|---:|---:|---:|---|\n'+
                  '\n'.join('|'+ '|'.join(['−'.join(z['order']),fmt(z['estimate']),ci(z['ci']),ci(z['simultaneous_ci']),fmt(z['t']),fmt(z['df']),pv(z['p']),pv(z['holm_p']),decision(dict(z,alpha=a))])+'|' for z in v['comparisons'])]
            if any(z['discordance'] for z in v['comparisons']):out.append('部分 Holm 判断与同时区间不一致，两者使用不同校正，不能把 Holm 检出写成同时区间排除了零。')
    return out


def front_table(c,f,items):
    """Multi-endpoint work orders: one compact decision table plus denominator accounting."""
    def name(i):return str(c.get('names',{}).get(i['y'],i['y'])).replace('|','\\|')
    a,b=f['order']
    hits=[f"{a} 的{name(v)}比 {b} 平均"+('高' if v['estimate']>0 else '低')+
          f" {fmt(abs(v['estimate']))} {v['unit']}" for v in items if v['reject']]
    unavailable=[name(v) for v in items if v['reject'] is None]
    summary=('，'.join(hits) if hits else '可检验的指标均未检出差异' if len(items)>len(unavailable) else '没有可检验的指标')
    text=f"**对预定的 {len(items)} 个指标做 Holm 校正后，{summary}。**"
    if unavailable:text+='　'+'、'.join(unavailable)+' 无法检验，仍保留在校正族中。'
    lines=[text,f'差值按 {a}−{b} 计算。正值表示 {a} 较高。采用双侧 {METHOD[f["method"]]}，判定采用 Holm p < {fmt(f["alpha"])}。']
    tab=[f'|指标|{a} 均值|{b} 均值|均值差|单项 {percent(f)} 区间|p|Holm p|判断|','|---|---:|---:|---:|---|---:|---:|---|']
    for v in items:
        g,h=v['groups']
        tab.append('|'+ '|'.join([name(v)+' ('+v['unit']+')',fmt(g['mean']),fmt(h['mean']),fmt(v['estimate']),ci(v['ci']),
                    pv(v['p']) if v['p'] is not None else '—',pv(v['holm_p']) if v['holm_p'] is not None else '—',
                    ('不可估' if v['reject'] is None else decision(v) if v['reject'] else '证据不足')])+'|')
    lines.append('\n'.join(tab))
    raw=[name(v) for v in items if v['p'] is not None and v['p']<f['alpha']<=v['holm_p']]
    if raw:lines.append('、'.join(raw)+'的单项检验达到阈值，但在预定比较族中证据不足。单项区间未对多个比较同时校正。')
    if len(hits)<len(items)-len(unavailable):
        lines.append('未检出差异不能证明相等。'+('不同指标的显著性有别也不能证明效应不同。' if hits else ''))
    weighted=[v for v in items if v.get('weight_driver')]
    if weighted:
        lines.append('## 改按读数等权，结论会怎样变化')
        for v in sorted(weighted,key=lambda z:not z['reversed']):
            z=v['weight_driver']
            lines.append(f"**{name(v)}**　对象等权为 {fmt(v['estimate'])} {v['unit']}，读数等权为 {fmt(v['reading_delta'])} {v['unit']}，"
              +('方向反转。' if v['reversed'] else '没有正负反转。')
              +f"绝对贡献最大的是 {z['group']} 组 {z['unit']}，其均值为 {fmt(z['y'])} {v['unit']}。组内权重从 1/{z['units']} 变为 "
              +f"{z['readings']}/{z['all_readings']}，对差值变化贡献 {fmt(z['contribution'])} {v['unit']}。")
        lines.append('逐条平均会增加多次测量对象的权重。主分析保持对象等权。贡献按各组均值中心化，只解释算术变化。')
    for v in items:
        if v.get('reading_delta') is not None and v['weight_driver'] is None:
            why='每组内各对象的有效读数一样多，两种权重相同。' if v['equal_weights'] else '各对象改变权重的贡献接近零。'
            lines.append(f"**{name(v)}**　读数等权差为 {fmt(v['reading_delta'])} {v['unit']}，对象等权差为 {fmt(v['estimate'])} {v['unit']}。"+why)
    flags=[name(v) for v in items if v['iqr_flags']]
    if flags:lines.append('、'.join(flags)+'有组内分布偏离值，主分析保留。小样本的区间需结合影响检查解读。')
    lines.append('## 每项有多少个独立对象')
    first=items[0]
    tidy=f"原始 {first['n_input']} 行"
    if first['duplicates']:tidy+=f"，去除同键同内容的重复导入 {first['duplicates']} 行，余 {first['n_input']-first['duplicates']} 行"
    if c.get('replicate_basis'):tidy+='。'+str(c['replicate_basis']).rstrip('。')
    lines.append(tidy+'。')
    tab=['|指标|组|原始行|重复导入|贡献读数|纳入数|组内未纳入编号|','|---|---|---:|---:|---:|---:|---|']
    for v in items:
        for g in v['groups']:
            lost=g.get('missing_ids')
            label=('、'.join(lost[:8])+('等 '+str(len(lost))+' 个' if len(lost)>8 else '') if lost else '无') if lost is not None else '未提供对象键'
            tab.append('|'+ '|'.join([name(v),g['group'],str(g['raw']),str(g['reimports']),str(g['contributing']),
                       str(g['n'])+(' / '+str(g['registered']) if 'registered' in g else ''),label])+'|')
    lines.append('\n'.join(tab))
    lines.append('各指标分别纳入，分母为相应组中出现的对象数。'+
        ('不同指标的样本构成有别，缺失若与测量值有关，结论的外推会受限。' if any(v['intersection']['changed'] for v in items) else '各指标纳入的对象相同。'))
    if f.get('figure'):lines.append('![独立单位与区间](figure.png)')
    if f.get('figure_error'):lines.append('图未完成。'+f['figure_error'])
    lines.append('预定范围依据为'+c['family_basis'].rstrip('。')+'。'+c['independence_basis'].rstrip('。')+'。')
    lines.append('统计量、自由度、同时区间、未纳入原因、诊断和复跑方法见[计算说明](details.md)。')
    return lines,summary+'。'+' '.join(name(v)+' '+takeaway(v) for v in items)


def write(c,f,items,out):
    title=c.get('title',METHOD[c['method']]+' · '+', '.join(v['y'] for v in items))
    lines=['# '+title]
    head=[]
    for v in items:
        name=c.get('names',{}).get(v['y'],v['y'])
        t=name+'　'+takeaway(v)
        head.append(t)
        lines.append('**'+name+'**　'+takeaway(v))
    if f.get('figure'):
        lines.append('![独立对象与估计结果](figure.png)')
    if f.get('figure_error'):lines.append('图未完成。'+f['figure_error'])
    if c.get('family_basis'):
        lines.append(c['family_basis']+f"。预定 {len(items)} 项，未因不可估缩小校正范围。普通区间逐项计算，"
                     "Holm 控制家族错误率，不能从两项显著性不同推断效应不同。")
    for v in items:
        m=v['method'];a=v['alpha']
        header=c.get('names',{}).get(v['y'],v['y'])
        lines+=['## '+header+'（'+v['unit']+'）',*detail(v)]
        assoc=m in CORR
        names=c.get('names',{})
        if assoc:
            xn=names.get(c['x'],c['x']);yn=names.get(v['y'],v['y'])
            columns=[names.get(c.get('group'),'组别'),'原始行',yn+'有效 n',yn+'均值 ('+v['unit']+')','完整对数',
                     '对内 '+xn+' 均值 ('+v['x_unit']+')','对内 '+yn+' 均值 ('+v['unit']+')',{'linear':'斜率','pearson':'r','spearman':'ρ'}[m]]
        else:columns=['组别','原始行','有效读数','分析 n','均值','样本 SD','中位数','Q1 至 Q3']
        table=['|'+'|'.join(columns)+'|','|---|'+'---:|'*(len(columns)-1)]
        for g in v['groups']:
            cells=[str(g['group']).replace('|','\\|'),str(g['raw'])]
            if assoc:cells+=[str(g['y_n']),fmt(g['y_mean']),str(g['n']),fmt(g['mean_x']),fmt(g['mean']),fmt(g['association'])]
            else:cells+=[str(g['contributing']),str(g['n']),fmt(g['mean']),fmt(g['sd']),fmt(g['median']),fmt(g['q1'])+' 至 '+fmt(g['q3'])]
            table.append('|'+'|'.join(cells)+'|')
        lines.append('\n'.join(table))
        terms={'duplicate':'重复导入','invalid':'非法数字','outside_approved_bounds':'超出预设范围','missing':'缺失','incomplete_pair':'失伴'}
        why='，'.join(' '.join(terms.get(t,t) for t in k.split(':'))+' '+str(n) for k,n in v['reasons'].items())
        lines.append(f"共 {v['n_input']} 行，{v['excluded']} 行未进入主分析"+('（按原因计，可重叠，'+why+'）' if why else '')+
                     f"。其余 {v['contributing']} 行，技术重复合并减少 {v['collapsed_readings']} 条。"
                     f"按组内 1.5 IQR 规则标记 {len(v['iqr_flags'])} 个分析值复核，未据此删除。")
        checks=[]
        if m=='paired':checks.append('配对差 Shapiro–Wilk p = '+fmt(v['difference_shapiro']))
        elif m=='linear':checks.append('残差 Shapiro–Wilk p = '+fmt(v.get('residual_shapiro')))
        elif m not in ('describe','spearman','kruskal','pearson'):
            checks+=['按表序 Shapiro–Wilk p 为 '+ '、'.join(fmt(g['shapiro_p']) for g in v['groups']),'中位数中心 Levene p = '+fmt(v['levene_p'])]
        if checks:
            lines.append('。'.join(checks)+'。')
            norm=[v['difference_shapiro']] if m=='paired' else [v.get('residual_shapiro')] if m=='linear' else [g['shapiro_p'] for g in v['groups']]
            if any(z is not None and z<a for z in norm):lines.append('正态性诊断提示偏离。小样本近似的精度可能受限，需结合分布和影响检查解读。')
            if v.get('levene_p') is not None and v['levene_p']<a:lines.append('组间离散程度可能不同，合并方差的推断需谨慎。')
        if 'leave_one' in v:lines.append('逐一移去一个'+('完整对' if m=='paired' else '独立对象')+'后，差值范围为 '+ci(v['leave_one'])+' '+v['unit']+'。此为影响检查，不用于删样本。')
    lines+=['## 依据与复算',f"{c['design']}。"+str(c.get('independence_basis','仅描述观测，未另假设独立性'))+'。'+
            ('按预定的 α = '+fmt(f['alpha'])+' 解释，不因诊断结果改选检验。' if c['method']!='describe' else '')]
    if not c.get('key'):lines.append('未提供记录键，未按值去重。请核查是否存在重复导入。')
    if f.get('figure'):
        if c['method'] in CORR:
            note='虚线表示整体线性拟合，实线表示可估的组内拟合。' if c['method']!='spearman' and f['estimate'] is not None and len(f['groups'])>1 else ''
            lines.append('左图每点为一对有效观测，重合点可能互相遮挡。'+note+'右图按行显示关联估计。')
        else:lines.append('图中点对应分析单位，重合点可能互相遮挡。区间须按行标注解读，附加的权重或缺测比较只作敏感性分析。')
    for opt in ('replicate_basis','pair_exclusion_basis','equal_variance_basis','pool_basis'):
        if c.get(opt):lines.append(c[opt]+'。')
    src=f['source']
    lines.append(f"{src['basis']}。来源为 `{src['source']}`，字段和实际查询见 facts.json。"+
                 ('已核对查询结果与独立参照键集合。' if src.get('population',{}).get('status')=='matched' else ''))
    if src['mirror']:
        z=src['mirror']
        lines.append(f"按 {', '.join(z['key'])} 核对镜像 {z['input']} 的 {z['matched']} 行、{len(z['columns'])} 列，值一致，镜像未重复入组。")
    if f.get('warnings'):lines.append('运行提示　'+'。'.join(f['warnings']))
    lines.append('各行去向见 records.csv，分析单位和图表数据见 analysis.csv，计算精度与环境见 facts.json。运行 '+
                 '`python -B run.py 输入目录 新输出目录` 可重新生成。')
    lines=[line.replace('。。','。') for line in lines]
    if 'items' in f and f['method'] in TWO:
        (out/'details.md').write_text('\n\n'.join(lines)+'\n',encoding='utf8')
        main,summary=front_table(c,f,items)
        lines=['# '+title,*main]
        head=[summary]
    (out/'report.md').write_text('\n\n'.join(lines)+'\n',encoding='utf8')
    return '\n'.join(head)


def draw(c,items,data,target):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib import rc_context, font_manager
    from matplotlib.ticker import MaxNLocator
    import textwrap
    from estimate import grouped_arrays
    ink='#193044'; muted='#485E70'
    palette=['#006F78','#BA490D','#395998','#845392','#596E18','#896322']
    markers=['o','^','s','D','P','X']
    names={i.name for i in font_manager.fontManager.ttflist}
    cjk=next((n for n in ('Noto Sans CJK SC','Microsoft YaHei','SimHei','WenQuanYi Zen Hei','PingFang SC') if n in names),None)
    def label(s):
        val=str(c.get('labels',{}).get(s,s))
        if any(ord(ch)>12000 for ch in val) and not cjk:
            raise ValueError('当前环境缺中文字体，请在 labels 中给出相应字段、单位或组的英文显示名')
        return '\n'.join(textwrap.wrap(val,32)) or val
    def tick(s):return label(s).replace('\n',' ') if len(label(s))<20 else label(s)
    sizes=[max(2.65,.48*(2+max(len(v['groups']),len(v.get('comparisons',[]))))) for v in items]
    if sum(sizes)>68:raise ValueError('分组或指标过多，请拆分图并保留全部预定组')
    with rc_context({'font.size':10,'text.color':ink,'axes.labelcolor':ink,'xtick.color':muted,'ytick.color':ink,
                     'font.family':['DejaVu Sans']+([cjk] if cjk else []),'axes.unicode_minus':True,
                     'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,
                     'axes.edgecolor':'#AABAC2','text.parse_math':False,'axes.formatter.useoffset':False}):
        fig=Figure(figsize=(10.2,sum(sizes)+.55*len(sizes)+.18),facecolor='white',constrained_layout=True)
        FigureCanvasAgg(fig)
        axes=fig.subplots(len(items),2,squeeze=False,gridspec_kw={'width_ratios':[1.04,1],'height_ratios':sizes})
        fig.get_layout_engine().set(w_pad=.12,h_pad=.13,wspace=.07,hspace=.08)
        for (left,right),v,d in zip(axes,items,data):
            for ax in (left,right):
                ax.tick_params(axis='both',length=0,pad=7)
                ax.grid(axis='x',color='#DDE6EA',lw=.7)
                ax.set_axisbelow(True)
                ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
            m=v['method'];q=percent(v);unit=label(v['unit'])
            labels=[tick(s) for s in v['order']]
            groups=v['groups'];arms=grouped_arrays(d)
            left.set_title(label(v['y'])+'  ·  '+unit,loc='left',pad=12,fontsize=12,fontweight='bold')
            points=[]
            def add(key,z,bounds=None,color=ink,mark='D'):
                points.append((key,z,bounds,color,mark))
            if m in CORR:
                raw=d['rows']
                left.set_xlabel(label(v['x'])+'  ('+label(v['x_unit'])+')')
                if m!='spearman' and v['estimate'] is not None:
                    x=np.array([r['x'] for r in raw])
                    y=np.array([r['y'] for r in raw])
                    ends=np.array([x.min(),x.max()])
                    slope=np.cov(x,y)[0,1]/np.var(x,ddof=1)
                    left.plot(ends,y.mean()+slope*(ends-x.mean()),'--',lw=1.7,c=ink,zorder=4)
                add(('Rows   n=' if 'cluster' in v else 'Overall   n=')+str(v['n']),v['estimate'],v['ci'])
                if 'cluster' in v:
                    block=v['cluster']
                    add('Clusters   k='+str(block['n']),v['estimate'] if block['ci'][0] is not None else None,block['ci'],palette[1],'o')
                for i,g in enumerate(groups):
                    col=palette[i%len(palette)];mark=markers[i%len(markers)]
                    sub=[r for r in raw if r['group']==g['group']]
                    x=np.array([r['x'] for r in sub])
                    y=np.array([r['y'] for r in sub])
                    left.scatter(x,y,s=26 if len(raw)<300 else 12,marker=mark,color=col,alpha=.63,lw=0)
                    if len(groups)>1:
                        if m!='spearman' and g['association'] is not None:
                            x0=np.array([x.min(),x.max()])
                            slope=np.cov(x,y)[0,1]/np.var(x,ddof=1)
                            left.plot(x0,y.mean()+slope*(x0-x.mean()),lw=1.8,c=col)
                        key=labels[i]+'   n='+str(len(x))
                        if g['association'] is None:key+=('  (constant)' if len(x)>=3 else '  (too few)')
                        add(key,g['association'],None,col,mark)
                if m!='spearman':
                    left.text(0,1.014,'Dashed line = overall linear fit' if v['estimate'] is not None else 'No overall fit',transform=left.transAxes,color=muted,fontsize=8)
                kind={'pearson':'Pearson r','spearman':'Spearman ρ','linear':'Slope  ('+unit+'/'+label(v['x_unit'])+')'}[m]
                right.set_title(kind,loc='left',pad=12,fontsize=12,fontweight='bold')
                if m!='linear':right.set_xlim(-1.06,1.06)
                right.set_xlabel('Overall '+q+' CI only  ·  subgroup points descriptive' if len(groups)>1 else 'Overall estimate and '+q+' CI')
                if 'cluster' in v:
                    right.set_xlabel('Same estimate  ·  '+q+' intervals')
                    bands=[z for _,_,r,_,_ in points if r for z in r if z is not None]
                    if len(bands)>=4:
                        pad=max(.02,.25*(max(bands)-min(bands)))
                        right.set_xlim(max(-1.05,min(bands)-pad),min(1.05,max(bands)+pad))
            else:
                left.set_yticks(range(len(arms)),[f"{g}   n={len(a)}" for g,a in zip(labels,arms)])
                left.set_ylim(max(len(arms)-.38,.65),-.62)
                if m=='paired':
                    for value in zip(*arms):
                        left.plot(value,[0,1],color='#8B9FA8',lw=.9,alpha=max(.1,min(.75,45/max(len(arms[0]),1))))
                for i,arm in enumerate(arms):
                    n=len(arm)
                    if not n:
                        left.text(.5,i,'No observations',transform=left.get_yaxis_transform(),ha='center',va='center',color=muted)
                        continue
                    # Spread categorical coordinates only. No jitter on the measured scale.
                    pos=i if m=='paired' else i+(((np.arange(n)*.61803399+.5)%1)-.5)*.54
                    left.scatter(arm,np.broadcast_to(pos,(n,)),s=24 if n<120 else 13,marker=markers[i%6],color=palette[i%6],alpha=.72,lw=0,zorder=3)
                    left.vlines(np.mean(arm),i-.29,i+.29,color=ink,lw=2.3,zorder=4)
                left.set_xlabel(('Matched units  ·  ' if m=='paired' else 'Unit values  ·  ')+'vertical marks = means')
                left.margins(x=.1)
                if m in TWO:
                    key=labels[0]+' − '+labels[1]
                    level=q+(' pointwise CI' if 'holm_p' in v else ' CI')
                    add(key+('   '+level if v['ci'][0] is not None else ''),v['estimate'],v['ci'])
                    if v.get('roster'):
                        add('Roster bounds',None,v['roster']['bounds'],palette[2],None)
                    if 'reading_delta' in v and v['collapsed_readings']:
                        add('By reading',v['reading_delta'],None,palette[1],'X')
                    if v.get('intersection',{}).get('changed'):
                        add('Shared units',v['intersection']['estimate'],None,palette[2],'s')
                    if v.get('target'):
                        t=v['target'];val=t['absolute']
                        thresholds={'increase':[val],'decrease':[-val],'absolute':[-val,val]}[t['direction']]
                        for z in thresholds:right.axvline(z,c=palette[1],lw=1.4,ls='--')
                        right.set_xlabel('Dashed target  '+', '.join(fmt(z) for z in thresholds)+' '+unit)
                        status='supported' if v['target_met'] else 'uncertain' if v['target_met'] is None else 'unconfirmed'
                        right.set_xlabel(right.get_xlabel()+'  ·  '+status)
                    elif 'holm_p' in v:
                        if v['holm_p'] is None:note='Holm test unavailable'
                        else:
                            n=fmt(v['holm_p']) if v['holm_p']>0 else 'below precision'
                            note='Holm p = '+n+'   ·   '+('evidence of a difference' if v['reject'] else 'insufficient evidence')
                        right.set_xlabel(note,fontsize=9,color=palette[0] if v['reject'] else ink)
                    else:right.set_xlabel('Other rows show sensitivity' if len(points)>1 else 'Two-sided t interval')
                    right.set_title('Mean difference  ('+unit+')',loc='left',pad=12,fontsize=12,fontweight='bold')
                elif v.get('comparisons'):
                    for z in v['comparisons']:add(' − '.join(tick(i) for i in z['order']),z['estimate'],z['simultaneous_ci'])
                    right.set_title('Mean differences  ('+unit+')',loc='left',pad=12,fontsize=12,fontweight='bold')
                    right.set_xlabel('Bonferroni '+q+' simultaneous CIs')
                else:
                    for i,g in enumerate(groups):add(labels[i],g['median'],[g['q1'],g['q3']],palette[i%6],markers[i%6])
                    right.set_title('Median and quartiles  ('+unit+')',loc='left',pad=12,fontsize=12,fontweight='bold')
                    right.set_xlabel('Point = median  ·  line = Q1 to Q3')
            if (m in CORR and 'cluster' not in v) or m in TWO or v.get('comparisons'):
                right.axvline(0,color='#6D7F88',lw=1.05)
            right.set_ylim(max(len(points)-.35,.65),-.65)
            def lab(entry):
                name,value,bounds,_,mark=entry
                if value is not None and bounds and bounds[0] is not None and (m in TWO or m in CORR or v.get('comparisons')):
                    if 'cluster' in v:return name+f"\n{value:+.3f}  [{bounds[0]:.3f}, {bounds[1]:.3f}]"
                    return name+f"\n{value:+.3g}  [{bounds[0]:.3g}, {bounds[1]:.3g}]"
                return name+'\n'+(f'{value:+.3g}' if value is not None else
                                  f'{bounds[0]:.3g} to {bounds[1]:.3g}' if mark is None else 'Not estimable')
            right.set_yticks(range(len(points)),[lab(e) for e in points],fontsize=9)
            for j,(key,z,b,col,mark) in enumerate(points):
                if b and b[0] is not None:
                    right.plot(b,[j,j],lw=2.25,c=col,marker='|' if mark else 's',ms=10 if mark else 5,mew=1.6,ls='-' if mark else ':')
                if z is not None:right.plot(z,j,marker=mark,ms=8,c=col,linestyle='none')
            right.margins(x=.12)
        fig.savefig(target,dpi=180,facecolor='white')
        fig.clear()
