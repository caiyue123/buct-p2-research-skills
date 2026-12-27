"""Reconstruct the operands of published numbers from input fields, separately from plot arrays."""
import math, statistics
from collections import defaultdict,Counter
from datetime import date
from records import need, digest, source

def num(x):
    return '–' if x is None else format(x,'.10g')

def close(x,y,context):
    need(x==y or (x is not None and y is not None and math.isclose(x,y,abs_tol=1e-10,rel_tol=2e-8)),
         f"Calculation differs from the raw rows, {context}, {x} vs {y}")

def ranks(v):
    # Return the mean of every tie's one-based ranks without relying on the renderer.
    weights=Counter(v)
    acc=0
    score={}
    for x in sorted(weights):
        score[x]=acc+(1+weights[x])/2
        acc+=weights[x]
    return [score[x] for x in v]

def reconstruct(d):
    s=d.s
    k=d.kind
    zh=s.get("lang")=="zh"
    tr=lambda en,cn:cn if zh else en
    # Re-open the raw file. The reader and field dictionary are shared with ingestion.
    raw=source(d.p,s)
    need(digest(d.p)==d.hash and raw==d.raw,'Input changed during arithmetic verification')
    from brief import column_codes
    codes=column_codes(s,raw[0])
    index={i:({k:None if v is not None and v.strip() in codes.get(k,()) else v for k,v in r.items()} if codes else r)
           for i,r in enumerate(raw,1)}
    missing={str(t).strip() for t in s.get('missing',['','NA','N/A'])}
    def known(val):return val is not None and val.strip() not in missing
    derived=None
    if isinstance(s.get("group"),dict):
        import strata
        derived=strata.reconstruct(d,index,known)
    def cell(i,role):
        return derived[i] if role=="group" and derived is not None else index[i][s[role]]
    def val(i,role='y'):return float(cell(i,role))
    def scope(group=None):
        for i in index:
            if 'group' in s:
                g=cell(i,'group')
                if not known(g) or group is not None and g!=group:continue
            yield i
    def eligible(group,*roles):
        return [i for i in scope(group) if all(known(cell(i,tag))for tag in roles)]
    def at(g):return str(d.name(g))
    results=[]
    def record(name,rule,ids,focus=None,**terms):
        need(len(set(ids))==len(ids) and set(ids)<=index.keys(),"Invalid source membership")
        if focus is not None:need(set(focus)<=set(ids),"Invalid arithmetic focus")
        results.append(dict(name=name,rule=rule,source_rows=ids,focus=focus,terms=terms))
    def quantile(group,seq,field,p,expected):
        ordered=sorted(seq,key=lambda i:(val(i,field),i))
        t=p*(len(ordered)-1)
        a,b=math.floor(t),math.ceil(t)
        f=t-a
        v,w=[val(ordered[j],field) for j in [a,b]]
        x=(1-f)*v+f*w
        close(x,expected,group)
        positions=[a+1] if a==b else [a+1,b+1]
        focus=[ordered[j-1] for j in positions]
        tied=[i for i in ordered if val(i,field) in (v,w)]
        expression=num(v) if a==b else f"{num(1-f)} × {num(v)} + {num(f)} × {num(w)}"
        rule=f"n = {len(seq)}，从小到大第 {num(t+1)} 位。{expression} = {num(x)}。"
        if len(tied)>len(focus):rule+=f" 取值涉及 {len(tied)} 行同值记录。同值按原始顺序排列。"
        if not zh:
            rule=f"n = {len(seq)}. Position {num(t+1)} in ascending order. {expression} = {num(x)}."
            if len(tied)>len(focus):rule+=f" {len(tied)} rows share these values. Input order breaks ties."
        name={.25:'Q1',.5:tr('median','中位数'),.75:'Q3'}[p]
        record(group+' · '+name+' '+num(x),rule,seq,focus,field=s[field],quantile=p,
               ranks=positions,upper_weight=f,tied_rows=tied,value=x)
    def interval(label,values,ids,r):
        n=len(values)
        close(n,r['n'],label)
        if not n:
            need(r['mean'] is None and r['low'] is None and r['high'] is None,'Expected an empty estimate')
            record(label+' · n = 0',tr('No eligible observations. The mean and interval are unavailable.','没有可用记录，均值和区间均缺失。'),ids,n=0)
            return
        avg=statistics.fmean(values)
        close(avg,r['mean'],label)
        terms=dict(n=n,mean=avg,sum=math.fsum(values),method=d.method)
        name=label+tr(' · mean ',' · 均值 ')+num(avg)
        note=f"Σx / n = {num(terms['sum'])} / {n} = {num(avg)}."
        if k=='pair':note=tr("x is the second minus the first measurement of each complete pair. ","x 取每个完整配对的后一阶段减前一阶段。")+note
        low=high=None
        if n>=2:
            sd=math.sqrt(math.fsum((v-avg)**2 for v in values)/(n-1))
            close(sd,r['sd'],label+' SD')
            terms.update(sd=sd,df=n-1)
            note+=tr(f" Sample SD = {num(sd)}.",f" 样本标准差 SD = {num(sd)}。")
            if d.method!='none':
                multiplier=1.
                spread=sd
                if d.method in ('se','ci95'):
                    spread=sd/math.sqrt(n)
                    note+=f" SE = SD / √n = {num(spread)}."
                    terms['se']=spread
                if d.method=='ci95':
                    from records import critical95
                    multiplier=critical95(n-1)
                    note+=f" t(0.975, {n-1}) = {num(multiplier)}."
                h=multiplier*spread
                low,high=avg-h,avg+h
                note+=f" {num(avg)} ± {num(h)}"+tr(" gives [","，区间为 [")+f"{num(low)}, {num(high)}]"+tr(".","。")
                terms.update(half_width=h,multiplier=multiplier,low=low,high=high)
        elif d.method!='none':note+=tr(' For n = 1 the sample variance is undefined.',' n = 1，无法估计样本方差。')
        close(low,r['low'],label+' lower')
        close(high,r['high'],label+' upper')
        record(name,note,ids,**terms)
    def corr(label,ids,x,y,expected,omit=None):
        need(len(ids)==len(x)==len(y),"Unequal correlation input")
        method=d.corr if k!='sensitivity' else 'pearson'
        if method=='spearman':x,y=ranks(x),ranks(y)
        terms=dict(method=method,n=len(ids))
        pre=tr('Ties receive average ranks. ','相同值取平均秩。') if method=='spearman' else ''
        if omit is not None:
            pre+=tr(f"Omit row {omit}. ",f"留出第 {omit} 行。")
            terms['omit']=omit
        r=None
        if len(set(x))<2 or len(set(y))<2:
            rule=tr('Undefined due to a constant variable or fewer than two complete pairs.','完整数对不足两个或至少一个变量恒定，系数未定义。')
        else:
            a,b=statistics.fmean(x),statistics.fmean(y)
            xx=math.fsum((v-a)**2 for v in x)
            yy=math.fsum((v-b)**2 for v in y)
            xy=math.fsum((u-a)*(v-b) for u,v in zip(x,y))
            r=xy/math.sqrt(xx)/math.sqrt(yy)
            terms.update(mean_x=a,mean_y=b,Sxx=xx,Syy=yy,Sxy=xy)
            rule=tr("Using centred values, Sxy / √(Sxx × Syy) = ","离均差乘积和除以两列离均差平方和乘积的平方根。")+f"{num(xy)} / √({num(xx)} × {num(yy)}) = {num(r)}"+tr(".","。")
        close(r,expected,label)
        record(label+' · '+('ρ' if method=='spearman' else 'r')+' '+num(r),pre+f'n = {len(ids)}. '+rule,ids,value=r,**terms)
    if k=='profile':
        import profiles
        profiles.verify_data(d,close,record)
        return results
    if k=='contrast':
        from study_checks import differences
        differences(d,eligible,val,record,close)
    elif k=='pair':
        changes=[]
        members=[]
        groups=defaultdict(lambda:defaultdict(list))
        if 'before' in s:
            for i in eligible(None,'before','y'):
                uid=d.rows[i-1]['key']
                groups[uid]['before']=[i]
                groups[uid]['after']=[i]
            total=len(raw)
        else:
            for i in index:
                u=cell(i,'subject')
                if not known(u):continue
                phases=groups[u]
                if known(cell(i,'stage')) and known(cell(i,'y')):
                    phases[cell(i,'stage')].append(i)
            total=len(groups)
        aa,bb=('before','after') if 'before' in s else map(str,s['stages'])
        pairs={p['subject']:p for p in d.pairs}
        for u,phase in groups.items():
            before,after=phase[aa],phase[bb]
            if not before or not after:continue
            ids=sorted(set(before+after))
            from decimal import Decimal,localcontext
            with localcontext() as ctx:
                ctx.prec=70
                pre=sum(Decimal(cell(i,'before' if 'before' in s else 'y')) for i in before)/len(before)
                post=sum(Decimal(cell(i,'y')) for i in after)/len(after)
                a,b,delta=float(pre),float(post),float(post-pre)
            item=pairs[u]
            close(a,item['before'],'first reading')
            close(b,item['after'],'second reading')
            close(delta,item['delta'],'paired change')
            need(ids==sorted(item['rows']),"Paired source assignment")
            changes.append(delta)
            members.extend(ids)
            msg=f"前后两阶段的均值分别取自 {len(before)}、{len(after)} 条读数。{num(b)} − {num(a)} = {num(delta)}。"
            if not zh:msg=f"The two stage means use {len(before)} and {len(after)} readings. {num(b)} − {num(a)} = {num(delta)}."
            record(tr("Pair ","配对 ")+f"{len(changes)} · Δ {num(delta)}",msg,ids,before_rows=before,after_rows=after,before=a,after=b,delta=delta)
        close(total-len(changes),d.stats[0]['incomplete'],'incomplete pairs')
        interval(tr('Paired change','配对差值'),changes,sorted(members),d.stats[0])
    elif k=='matrix':
        for r in d.stats:
            a,b=r['feature'],r['other']
            ids=[i for i,z in index.items() if known(z[a]) and known(z[b])]
            close(len(ids),r['n'],a+' × '+b)
            corr(at(a)+' × '+at(b),ids,[float(index[i][a])for i in ids],[float(index[i][b])for i in ids],r['r'])
    elif k=='trend':
        slots={}
        for i in eligible(None,'x'):
            x=date.fromisoformat(cell(i,'x')[:10]).isoformat() if s.get('date') else val(i,'x')
            group=cell(i,'group') if 'group'in s else 'All'
            need((group,x) not in slots,'Duplicate timetable cell')
            slots[group,x]=i
        for r in d.stats:
            g,t=r['group'],r['x']
            i=slots.get((g,t))
            v=None if not i or not known(cell(i,'y')) else val(i)
            status='absent' if not i else 'missing y' if v is None else 'used'
            need(status==r['status'] and v==r['y'],'Time or missingness mismatch')
            msg=('计划在这个时点观测，未找到记录。' if not i else '有记录，测量值缺失。' if v is None else '观测值 = '+num(v)+'。')
            if not zh:msg='Scheduled but no record found.' if not i else 'Record present, value missing.' if v is None else 'Observed value = '+num(v)+'.'
            record(at(g)+' · '+str(t),msg,[] if not i else [i],time=t,status=status,value=v)
    else:
        for r in d.stats:
            g=r['group']
            label=at(g)
            if k in ('relation','sensitivity'):
                ids=eligible(None if k=='relation' and g=='Pooled' else g,'x','y')
                close(len(ids),r['n'],label)
                def relation(seq):return [val(i,'x')for i in seq],[val(i)for i in seq]
                corr(label,ids,*relation(ids),r['r'])
                if s.get('leave_one_out'):
                    from study_checks import omission
                    omission(d,r,ids,*relation(ids),record,close)
                if s.get('marginals') and ids:
                    for key in ('x','y'):
                        for prob,term in [(.5,'_median'),(.25,'_q1'),(.75,'_q3')]:
                            quantile(label+' · '+s[key],ids,key,prob,r[key+term])
                if k=='sensitivity':
                    for z in (z for z in d.deletions if z['group']==g):
                        seq=[i for i in ids if i!=z['row']]
                        need(len(seq)==len(ids)-1,"Unknown deletion key")
                        corr(label+tr(' · omit observation ',' · 留出组内第 ')+str(z['index'])+tr('',' 条'),seq,*relation(seq),z['r_without'],z['row'])
                continue
            ids=eligible(g,'y')
            if k!='forest':close(len(ids),r['n'],label+' denominator')
            if k=='dist':
                if not ids:
                    record(label+' · n = 0',tr('No eligible observations in this group.','该组无有效观测。'),[],n=0)
                    continue
                quantile(label,ids,'y',.5,r['median'])
                for p,field in [(.25,'q1'),(.75,'q3')]:quantile(label,ids,'y',p,r[field])
                if s.get("box"):
                    from boxes import audit as boxaudit
                    boxaudit(ids,val,r,label,record,zh)
                freq=Counter(val(i) for i in ids)
                count=max(freq.values())
                tied=sorted(v for v,t in freq.items() if t==count and count>1)
                need(tied==r['modes'] and count==r['frequency'],'Frequency calculation')
                for v in tied if s.get('modes') else []:
                    examples=[i for i in ids if val(i)==v]
                    record(label+tr(' · mode ',' · 众数 ')+num(v),tr(f"{count} of {len(ids)} eligible rows have value {num(v)}.",f"{len(ids)} 条有效记录中，{num(v)} 出现 {count} 次。"),ids,examples,value=v,frequency=count)
                if s.get('modes') and not tied:record(label+tr(' · no ties',' · 无重复值'),tr('Each value occurs once.','每个观测值仅出现一次。'),ids,frequency=1)
            elif k=='mean':interval(label,[val(i)for i in ids],ids,r)
            elif k=='rate':
                if "cutoff" in s:
                    from fractions import Fraction
                    boundary=Fraction(str(s["cutoff"]["value"]))
                    op=s["cutoff"]["op"]
                    successes=[]
                    for i in ids:
                        x=Fraction(cell(i,"y"))
                        if {"<":x<boundary,"<=":x<=boundary,">":x>boundary,">=":x>=boundary}[op]:successes.append(i)
                else:successes=[i for i in ids if cell(i,'y')==str(s['success'])]
                need(successes==[r["row"] for r in d.groups[g] if r["y"]==1],"Incorrect event membership")
                need(len(successes)==r['hits'] and r['total']==len(list(scope(g))),'Rate numerator or total')
                pct=len(successes)*100/len(ids) if ids else None
                close(pct,r['pct'],label+' rate')
                msg=f"{len(successes)} / {len(ids)} × 100 = {num(pct)}%." if ids else tr('No eligible denominator. The percentage is undefined.','没有有效分母，百分率未定义。')
                from records import criterion
                msg=criterion(d)+tr(". ","。")+msg
                excluded=sorted(set(scope(g))-set(ids))
                record(label+tr(' · events',' · 事件'),msg,ids,successes,hits=len(successes),eligible=len(ids),pct=pct,excluded_rows=excluded)
            elif k=='hist':
                right=r['right']
                keep=[i for i in ids if r['left']<=val(i)<right or val(i)==right==d.edges[-1]]
                close(len(keep),r['count'],label)
                bin_name='['+num(r['left'])+', '+num(right)+(']'if right==d.edges[-1] else ')')
                record(label+' · '+bin_name,tr(f"{len(keep)} of {len(ids)} eligible observations fall in this interval.",f"共 {len(ids)} 条有效记录，{len(keep)} 条落在此区间。"),ids,keep,count=len(keep),n=len(ids))
            elif k=='forest':
                need(len(ids)==1,'Forest row')
                i=ids[0]
                terms={}
                for key in ('y','low','high','outer_low','outer_high'):
                    if key in s:
                        terms[key]=val(i,key)
                        close(terms[key],r['estimate' if key=='y' else key],key)
                msg=tr('Original estimates. ','按原表读取。')+', '.join(s[k]+' = '+num(v)for k,v in terms.items())+tr('. No model was refit.','。未在制图过程中重新拟合模型。')
                if s.get("reference_column"):
                    from reference import recalc
                    msg+=recalc(s,r,index[i],terms)
                record(label,msg,ids,**terms)
    if derived is not None:strata.accounts(d,derived,record)
    need(results,"No calculation rows")
    return results
