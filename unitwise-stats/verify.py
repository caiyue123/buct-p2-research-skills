"""Read-only checks on actual case and result. Does not write or guess any answer."""
import argparse
import json
import math
import xml.etree.ElementTree as ET
import hashlib
import re
from pathlib import Path


def unique(pairs):
    d={}
    for k,v in pairs:
        if k in d:
            raise ValueError("duplicate JSON key "+k)
        d[k]=v
    return d


def finite(v):
    x=float(v)
    if not math.isfinite(x):
        raise ValueError("invalid JSON number "+v)
    return x


def load(p):
    return json.loads(p.read_text(encoding="utf-8-sig"),object_pairs_hook=unique,
                      parse_constant=finite,parse_float=finite)


def equivalent(a,b):
    if isinstance(a,bool) or isinstance(b,bool):return a is b
    if isinstance(a,list) and isinstance(b,list):
        return len(a)==len(b) and all(equivalent(x,y) for x,y in zip(a,b))
    if isinstance(a,dict) and isinstance(b,dict):
        return a.keys()==b.keys() and all(equivalent(a[k],b[k]) for k in a)
    return a==b


def contract(case_file,root):
    case=load(case_file)
    result=load(root/"result.json")
    if not isinstance(result,dict) or "case_id" not in result or not equivalent(result["case_id"],case["case_id"]):
        raise ValueError("case_id mismatch")
    errors=[]
    notes=[]
    fingerprints={}
    def artifact(s,key):
        if not isinstance(s,str) or not s.strip():
            errors.append(key+" must be a file path")
            return
        if "\x00" in s:
            errors.append("invalid path for "+key)
            return
        p=(root/s).resolve()
        if not p.is_relative_to(root.resolve()) or not p.is_file() or not p.stat().st_size:
            errors.append(f"file missing, empty or outside delivery folder: {s}")
            return
        ext=p.suffix.lower()
        fingerprints[str(p.relative_to(root.resolve()))]=hashlib.sha256(p.read_bytes()).hexdigest()
        if ext==".json":
            load(p)
        if ext==".svg":
            if ET.parse(p).getroot().tag.split("}")[-1]!="svg":
                errors.append("not an SVG "+key)
        if ext in (".png",".jpg",".jpeg",".tiff",".tif"):
            try:
                from PIL import Image
            except ImportError:
                notes.append(f"{key} image decoder unavailable")
            else:
                try:
                    with Image.open(p) as im:
                        im.load()
                        if im.format!={".png":"PNG",".jpg":"JPEG",".jpeg":"JPEG",".tif":"TIFF",".tiff":"TIFF"}[ext]:
                            errors.append(key+" image format mismatch")
                except (OSError,ValueError) as exc:
                    errors.append(key+" unreadable image "+str(exc))

    def file_field(k,value):
        if k in ("editable_source","export_artifact"):return True
        return (k in ("figure","plot","report","script","image","chart") or k.endswith("_path")) and (
            isinstance(value,str) and len(value)<512 and
            re.fullmatch(r"[^\r\n]+\.(?:png|jpe?g|svg|tiff?|pdf|csv|xlsx|json|md|py|pptx|docx|txt|tsv|html)",value,re.I))

    def fields(data,spec,path):
        if isinstance(spec,list):
            for item in spec:
                if isinstance(item,str) and item not in data:
                    errors.append("missing "+path+item)
                elif isinstance(item,str) and file_field(item,data[item]):
                    artifact(data[item],path+item)
                elif isinstance(item,dict) and ("name" in item or "key" in item):
                    fields(data,{item.get("name",item.get("key")):item},path)
                elif not isinstance(item,str):
                    notes.append("inspect list clause "+repr(item)[:100])
            return
        if not isinstance(spec,dict):
            notes.append("inspect contract manually "+path)
            return
        schema=isinstance(spec.get("properties"),dict)
        if schema:
            for k in ("oneOf","anyOf","allOf","if","not","$ref","dependentRequired","patternProperties"):
                if k in spec:notes.append("inspect schema clause "+path+k)
        if schema and spec.get("additionalProperties") is False:
            for extra in set(data)-set(spec["properties"]):
                errors.append("undeclared field "+path+extra)
        for name in spec.get("required",[]) if isinstance(spec.get("required"),list) else []:
            if name not in data:
                errors.append("missing "+path+name)
        for k,r in (spec["properties"] if schema else spec).items():
            if not schema and k in ("required","required_fields") and isinstance(r,list):
                fields(data,r,path)
                continue
            loc=path+k
            rule=r if isinstance(r,dict) else {"type":r} if isinstance(r,str) else {}
            if k not in data:
                if rule.get("required",not schema) is True:
                    errors.append("missing "+loc)
                continue
            value=data[k]
            kind=rule.get("type")
            types={"string":(str,),"array":(list,),"object":(dict,),"boolean":(bool,),
                   "number":(int,float),"integer":(int,),"null":(type(None),)}
            # Compact, explicitly typed fixed-length vectors in a human-readable contract.
            vector=re.fullmatch(r"([a-z]+|\([a-z]+(?:\|[a-z]+)+\))\[([0-9]{1,8})\]",kind) if isinstance(kind,str) else None
            if vector:
                choices=vector[1].strip('()').split('|')
                if all(choice in types for choice in choices):
                    kind="array"
                    rule=dict(rule,type=kind,items={"type":choices},minItems=int(vector[2]),maxItems=int(vector[2]))
            if isinstance(kind,list):
                choices=[v for v in kind if isinstance(v,str) and type(value) in types.get(v,())]
                if choices:
                    kind=choices[0]
                elif all(isinstance(t,str) and t in types for t in kind):
                    errors.append("wrong type "+loc)
                    continue
                elif len([x for x in kind if x!="null"])==1:
                    kind=next(x for x in kind if x!="null")
            if kind is None and "properties" in rule:
                kind="object"
            if "enum" in rule and not any(equivalent(value,opt) for opt in rule["enum"]):
                errors.append("unexpected enum "+loc)
            if "const" in rule and not equivalent(value,rule["const"]):
                errors.append("unexpected constant "+loc)
            if kind in ("path","file","file_path"):
                if "value" in rule and value!=rule["value"]:
                    errors.append("wrong filename "+loc)
                artifact(value,loc)
                continue
            if isinstance(kind,str) and kind in types:
                if type(value) not in types[kind]:
                    errors.append("wrong type "+loc)
                elif kind=="object" and ("properties" in rule or "required" in rule):
                    if "properties" not in rule:
                        rule=dict(rule,properties={})
                    fields(value,rule,loc+".")
                elif kind=="array":
                    if not rule.get("minItems",0)<=len(value)<=rule.get("maxItems",math.inf):
                        errors.append("wrong array length "+loc)
                    if rule.get("uniqueItems") is True:
                        def token(v):
                            if isinstance(v,dict):return ("object",tuple(sorted((n,token(t)) for n,t in v.items())))
                            if isinstance(v,list):return ("array",tuple(map(token,v)))
                            return ("bool",v) if isinstance(v,bool) else v
                        if len(set(map(token,value)))!=len(value):errors.append("duplicate array entry "+loc)
                    if "items" in rule and isinstance(rule["items"],(str,dict)):
                        for i,entry in enumerate(value):
                            fields({"item":entry},{"item":rule["items"]},f"{loc}[{i}].")
                elif kind=="string":
                    if not rule.get("minLength",0)<=len(value)<=rule.get("maxLength",math.inf):
                        errors.append("wrong string length "+loc)
                    if "pattern" in rule and not re.search(rule["pattern"],value):
                        errors.append("wrong string pattern "+loc)
                    if rule.get("format") in ("path","file","file_path") or file_field(k,value):
                        artifact(value,loc)
                elif kind in ("number","integer"):
                    if not rule.get("minimum",-math.inf)<=value<=rule.get("maximum",math.inf):
                        errors.append("number out of range "+loc)
                    if any((op=="exclusiveMinimum" and value<=rule[op]) or
                           (op=="exclusiveMaximum" and value>=rule[op])
                           for op in ("exclusiveMinimum","exclusiveMaximum") if type(rule.get(op)) in (int,float)):
                        errors.append("number outside exclusive bound "+loc)
            else:
                if file_field(k,value):artifact(value,loc)
                notes.append("inspect field constraints "+loc)
    fields(result,case["output_contract"],"")
    if errors:
        raise ValueError(" | ".join(errors))
    return notes


def project(template, data):
    """$a.b.0 and $a.*.b select keys. Missing keys never silently become null."""
    def path(obj, tokens):
        if not tokens:return obj
        key,*rest=tokens
        if isinstance(obj,list) and key=="*":
            return [path(row,rest) for row in obj]
        if isinstance(obj,list) and key.isdecimal() and int(key)<len(obj):
            return path(obj[int(key)],rest)
        if isinstance(obj,dict) and key in obj:return path(obj[key],rest)
        raise ValueError("unresolved result field "+key)
    if isinstance(template,dict):return {k:project(v,data) for k,v in template.items()}
    if isinstance(template,list):return [project(v,data) for v in template]
    if isinstance(template,str) and template.startswith("$"):
        return path(data,template[1:].split("."))
    return template


def checked_path(root,name):
    if not isinstance(name,str) or not name or Path(name).is_absolute():raise ValueError("need a relative artifact path")
    p=(root/name).resolve()
    if not p.is_relative_to(root.resolve()) or not p.is_file() or not p.stat().st_size:
        raise ValueError("missing or unsafe artifact "+name)
    return p


def compare(a,b,key):
    if type(a)!=type(b) or a!=b:
        raise ValueError('incorrect bound value '+key)


def recompute(out,facts,plan):
    """Second calculation from serialized analysis values. No calls to the estimators."""
    import csv
    import numpy as np
    from scipy import stats
    from collections import defaultdict
    def read(name):
        with (out/name).open(encoding='utf8',newline='') as fh:return list(csv.DictReader(fh))
    def close(a,b,field):
        if a is None or b is None:
            if a is not b:raise ValueError(field+' missing')
        elif not np.allclose(a,b,rtol=2e-7,atol=1e-10,equal_nan=False):
            raise ValueError('recalculation differs for '+field)
    def probability(a,b,field):
        if not (0<=a<=1 and math.isclose(a,b,rel_tol=2e-6,abs_tol=1e-298)):
            raise ValueError('recalculation differs for '+field)
    def family(seq):
        for row in seq:
            if row['p'] is None:
                compare(row['holm_p'],None,'unestimated Holm')
                continue
            # Maximum over all thresholds up to this p, including ties.
            ps=[v['p'] if v['p'] is not None else 1 for v in seq]
            target=min(1,max(z*sum(k>=z for k in ps) for z in ps if z<=row['p']))
            probability(row['holm_p'],target,'Holm')
            compare(row['reject'],target<plan.get('alpha',.05),'Holm decision')
    def pair(row,arr,m,alpha):
        a,b=arr
        if len(a) and len(b):
            close(row['estimate'],np.mean(a-b) if m=='paired' else np.mean(a)-np.mean(b),'mean difference')
        if row['p'] is None:return
        z=stats.ttest_rel(a,b) if m=='paired' else stats.ttest_ind(a,b,equal_var=m=='student')
        if m=='paired':
            sd=np.std(a-b,ddof=1)
            se=sd/math.sqrt(len(a))
        else:
            x=np.var(a,ddof=1) if np.ptp(a) else 0.
            y=np.var(b,ddof=1) if np.ptp(b) else 0.
            sd=math.sqrt(((len(a)-1)*x+(len(b)-1)*y)/(len(a)+len(b)-2))
            se=sd*math.sqrt(1/len(a)+1/len(b)) if m=='student' else math.hypot(math.sqrt(x/len(a)),math.sqrt(y/len(b)))
        close(row['se'],se,'standard error')
        close(row['standardized'],row['estimate']/sd,'standardized difference')
        close(row['t'],z.statistic,'t')
        probability(row['p'],float(z.pvalue),'t p')
        if hasattr(z,'df'):
            close(row['df'],z.df,'df')
            close(row['ci'],list(z.confidence_interval(1-alpha)),'t interval')
            if 'm' in row:close(row['simultaneous_ci'],list(z.confidence_interval(1-alpha/row['m'])),'family t interval')
        if row.get('target'):
            z=row['target'];num=z['absolute'];lo,hi=row['ci']
            a=lo>num;b=hi < -num
            compare(row['target_met'],{'increase':a,'decrease':b,'absolute':a or b}[z['direction']],'practical target')
    source=load(out/'snapshot.json')
    if len(source)!=facts['source']['n_input']:raise ValueError('source count')
    analysis,records,logs=read('analysis.csv'),read('records.csv'),load(out/'audit.json')
    checks=[]
    items=facts.get('items',[facts])
    for v,log in zip(items,logs,strict=True):
        key=v['y'];alpha=v['alpha'];m=v['method']
        rows=[r for r in analysis if r['outcome']==key]
        paths=[r for r in records if r['outcome']==key]
        if len(paths)!=len(source) or [int(r['record']) for r in paths]!=list(range(1,len(source)+1)):
            raise ValueError('source map is not one row per original')
        ids={g:{} for g in v['order']}
        used=[]
        for z in rows:
            ix=[int(i) for i in z['source_records'].split(',')]
            for i in ix:
                if i<1 or i>len(paths):raise ValueError('bad row reference')
                record=paths[i-1]
                if record['group']!=z['group'] or record['unit_id'] and record['unit_id']!=z['unit_id']:
                    raise ValueError('changed subject/group')
                close(float(record['analysis_value']),float(z['y']),'mapped value')
            y=[float(str(source[i-1][key]).strip().replace('−','-')) for i in ix]
            close(float(z['y']),math.fsum(y)/len(y),'source mean')
            if z['x']:close(float(z['x']),float(str(source[ix[0]-1][v['x']]).replace('−','-')),'source x')
            used+=ix
            g=ids[z['group']]
            if z['unit_id'] in g:raise ValueError('repeated unit')
            g[z['unit_id']]=float(z['y'])
        if sorted(used)!=[int(r['record']) for r in paths if r['status']=='used']:raise ValueError('inconsistent contributors')
        compare(v['n'],len(set().union(*(set(g) for g in ids.values()))),'n units')
        compare(v['excluded']+len(used),len(source),'source partition')
        arrays={g:np.array([rows0[k] for k in sorted(rows0)]) for g,rows0 in ids.items()}
        for grp in v['groups']:
            a=arrays[grp['group']]
            compare(grp['n'],len(a),'n')
            if len(a):
                close(grp['mean'],a.mean(),'mean')
                close([grp[k] for k in ('min','q1','median','q3','max')],np.percentile(a,[0,25,50,75,100]),'percentiles')
            if len(a)>1:close(grp['sd'],a.std(ddof=1),'SD')
            if 'y_n' in grp:
                vals=[q['value'] for q in log['marginal_y'] if q['group']==grp['group']]
                compare(grp['y_n'],len(vals),'marginal n')
                close(grp['y_mean'],np.mean(vals) if vals else None,'marginal mean')
            if grp.get('association') is not None:
                pairs=[(float(z['x']),float(z['y'])) for z in rows if z['group']==grp['group']]
                xx,yy=np.asarray(pairs).T
                r=stats.spearmanr(xx,yy)[0] if m=='spearman' else np.polyfit(xx,yy,1)[0] if m=='linear' else stats.pearsonr(xx,yy)[0]
                close(grp['association'],r,'stratum')
        arms=list(arrays.values())
        if m in ('welch','student','paired'):
            if m=='paired':
                if set(ids[v['order'][0]])!=set(ids[v['order'][1]]):raise ValueError('complete pair mismatch')
                compare(v['pairs']['complete'],v['n'],'pairs')
                known={(z['unit'],z['group']):z['value'] for z in log['available']}
                registered={x['unit_id'] for x in paths}
                pending=registered-set(ids[v['order'][0]])
                compare(v['pairs']['total'],len(registered),'all pairs')
                profile=v['difference_profile']
                delta=arms[0]-arms[1]
                compare(profile['n'],len(delta),'difference n')
                if len(delta):
                    q1,med,q3=np.percentile(delta,[25,50,75])
                    close([profile['q1'],profile['median'],profile['q3']],[q1,med,q3],'difference quartiles')
                    if len(delta)>1:close(profile['sd'],np.std(delta,ddof=1),'difference SD')
                    flagged=(delta<q1-1.5*(q3-q1))|(delta>q3+1.5*(q3-q1))
                    uid=sorted(ids[v['order'][0]])
                    compare(profile['flag_ids'],[uid[j] for j in np.flatnonzero(flagged)] if len(delta)>=4 else [],'unusual differences')
                compare(v['pairs']['sides'],[dict(unit=u,values=[known.get((u,g)) for g in v['order']])
                           for u in sorted(pending)],'retained single sides')
            pair(v,arms,m,alpha)
            if v.get('reading_delta') is not None:
                av=[np.mean([float(str(source[i-1][key]).replace('−','-')) for i in used if paths[i-1]['group']==g]) for g in v['order']]
                close(v['reading_delta'],av[0]-av[1],'equal reading delta')
                weight_terms=[]
                counts=[{t['readings'] for t in log['weight_decomposition'] if t['group']==g} for g in v['order']]
                compare(v['equal_weights'],all(len(s)==1 for s in counts),'equal weights')
                for entry in log['weight_decomposition']:
                    g=entry['group']
                    count=entry['readings']
                    delta=(count/entry['all_readings']-1/len(ids[g]))*(entry['y']-np.mean(arrays[g]))
                    if g==v['order'][1]:delta=-delta
                    close(entry['contribution'],delta,'unit weight contribution')
                    weight_terms.append(delta)
                close(math.fsum(weight_terms),v['reading_delta']-v['estimate'],'weight identity')
            if v.get('roster'):
                known={(z['unit'],z['group']):z['value'] for z in log['available']}
                low,high=plan['roster_range']
                def extreme(i,x):
                    g=v['order'][i]
                    uids={r['unit_id'] for r in paths if r['group']==g or m=='paired'}
                    return np.mean([known.get((u,g),x) for u in uids])
                for h,g in zip(v['roster']['groups'],v['order'],strict=True):
                    uids={r['unit_id'] for r in paths if r['group']==g or m=='paired'}
                    compare(h,dict(group=g,n=len(uids),unobserved=sum((u,g) not in known for u in uids)),'roster accounting')
                close(v['roster']['bounds'],[extreme(0,low)-extreme(1,high),extreme(0,high)-extreme(1,low)],'roster bounds')
        elif m in ('pearson','spearman','linear') and v['estimate'] is not None:
            x,y=np.array([(float(z['x']),float(z['y'])) for z in rows]).T
            if plan.get('cluster_by'):
                from collections import Counter
                tags=Counter(tuple(str(source[int(z['source_records'])-1][k]).strip() for k in plan['cluster_by']) for z in rows)
                w=v['cluster']
                compare([len(tags),max(tags.values()),sum(n==1 for n in tags.values())],
                        [w['n'],w['largest'],w['singletons']],'cluster composition')
                if w['ci'][0] is not None and not (-1<=w['ci'][0]<=w['ci'][1]<=1 and 1800<=w['valid']<=2000):
                    raise ValueError('invalid cluster interval')
            if m=='linear':
                fit=np.polyfit(x,y,1);close(v['estimate'],fit[0],'slope')
                if v['p'] is not None:
                    se=np.sqrt(np.sum((y-np.polyval(fit,x))**2)/((len(y)-2)*np.sum((x-x.mean())**2)))
                    close(v['se'],se,'slope se')
                    probability(v['p'],2*stats.t.sf(abs(fit[0]/se),len(y)-2),'slope p')
            elif m=='pearson':
                close(v['estimate'],np.corrcoef(x,y)[0,1],'r')
                if 'decomposition' in v:
                    z=v['decomposition']
                    within=between=0.
                    for g in v['groups']:
                        if not g['n']:continue
                        subset=np.array([i for i,r in enumerate(rows) if r['group']==g['group']])
                        a,b=x[subset],y[subset]
                        cg=np.cov(a,b,ddof=0)[0,1]*len(a)/(len(x)-1)
                        bg=(a.mean()-x.mean())*(b.mean()-y.mean())*len(a)/(len(x)-1)
                        close(g['within_contribution'],cg,'within contribution')
                        close(g['between_contribution'],bg,'between contribution')
                        within+=cg;between+=bg
                    close([z['within'],z['between'],z['total']],[within,between,np.cov(x,y)[0,1]],'pooled covariance')
                if v['p'] is not None:
                    z=stats.pearsonr(x,y)
                    if hasattr(z,'confidence_interval'):close(v['ci'],list(z.confidence_interval(1-alpha)),'Fisher')
                    probability(v['p'],float(z.pvalue),'Pearson p')
            else:
                close(v['estimate'],np.corrcoef(stats.rankdata(x),stats.rankdata(y))[0,1],'rho')
                if 'calibration' in v:
                    z=v['calibration'];a=int(z['correction']=='plus one')
                    probability(v['p'],(z['extreme']+a)/(z['permutations']+a),'permutation arithmetic')
        elif m in ('anova','welch_anova','kruskal'):
            if v['p'] is not None:
                if m=='kruskal':z=stats.kruskal(*arms)
                elif m=='anova':z=stats.f_oneway(*arms)
                else:
                    try:z=stats.f_oneway(*arms,equal_var=False)
                    except TypeError:z=(v['F'],stats.f.sf(v['F'],*v['df']))
                close(v.get('H') if m=='kruskal' else v['F'],z[0],'omnibus statistic')
                probability(v['p'],float(z[1]),'omnibus p')
            for z in v.get('comparisons',[]):pair(z,[arrays[g] for g in z['order']],'welch',alpha)
            family(v.get('comparisons',[]))
        checks.append(dict(outcome=key,units=v['n'],records=len(paths),method=m,status=v['status']))
    if 'items' in facts and facts['method']!='describe':family(items)
    return checks


def check(out,src=None):
    import warnings
    out=Path(out)
    if (out/'failure.json').exists():raise ValueError('failed delivery, see failure.json')
    ticket=load(out/'manifest.json')
    def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    files=ticket['files']
    for s in ('facts.json','plan.json','snapshot.json','records.csv','analysis.csv','audit.json','report.md','result.json','run.py'):
        if s not in files:raise ValueError('missing manifest entry '+s)
    for name,expected in files.items():
        if digest(checked_path(out,name))!=expected:raise ValueError('artifact changed '+name)
    notes=[]
    facts=load(out/'facts.json')
    plan=load(out/'plan.json')
    source=facts['source']
    if source.get('mirror'):
        pending=[field for field in source['mirror'].get('sql_null_columns',[]) if not plan.get('missing',{}).get(field)]
        if pending:notes.append('核对复本的空值写法。'+ '、'.join(pending)+' 在主库含 SQL NULL，未来若以文本 NULL 等导出，须按字典在 missing 中逐列声明。')
    if src is not None:
        src=Path(src)
        links={**facts['input_files'],source['source']:source['sha256']}
        if source.get('mirror'):links[source['mirror']['input']]=source['mirror']['sha256']
        for name,h in links.items():
            p=(src/name).resolve()
            if Path(name).is_absolute() or not p.is_relative_to(src.resolve()):raise ValueError('source outside input directory')
            if digest(p)!=h:raise ValueError('input changed '+name)
    else:notes.append('外部输入摘要未与原件比对')
    if facts['figure']:
        if facts['figure'] not in files:raise ValueError('untracked figure')
        from PIL import Image
        with Image.open(checked_path(out,facts['figure'])) as pic:
            if pic.format!='PNG' or len(set(pic.convert('L').getextrema()))<2:raise ValueError('invalid figure')
            pic.load()
    result=load(out/'result.json')
    if 'fields' in plan:
        spec=plan['fields']
        bound=project(spec,facts)
        def literal(x,path):
            if isinstance(x,dict):
                for k,t in x.items():literal(t,path+'.'+k)
            elif isinstance(x,list):
                for i,t in enumerate(x):literal(t,path+'.'+str(i))
            elif not (isinstance(x,str) and x.startswith('$')):notes.append('核对常量 '+path)
        literal(spec,'result')
    else:bound=dict(facts)
    bound['case_id']=facts['case_id']
    if json.dumps(result,sort_keys=True)!=json.dumps(bound,sort_keys=True):raise ValueError('fields differ from evidence')
    case=out/'case-input.json'
    if case.exists():
        expected=load(case)
        compare(result['case_id'],expected['case_id'],'case_id')
        if 'output_contract' in expected:notes+=contract(case,out)
        else:notes.append('工单未声明 output_contract，请人工核对')
    else:notes.append('未提供 case.json，按本地计划运行')
    with warnings.catch_warnings(record=True) as warn:
        checks=recompute(out,facts,plan)
    return dict(status=facts['status'],hashes=len(files),inputs_checked=src is not None,readback=checks,
                warnings=list(dict.fromkeys(str(w.message) for w in warn)),manual_review=notes,
                limits='核对已交付分析值、主要估计、字段和摘要。原始选列、独立性、未入组理由、自由文字与图意需结合工单复核。')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('input',type=Path,nargs='?')
    args=parser.parse_args()
    print(json.dumps(check(args.output,args.input),ensure_ascii=False,indent=2))
