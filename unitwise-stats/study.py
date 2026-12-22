"""Run work-order plans against real input. The output can replay itself with new data."""
import argparse, json, os, platform, shutil, sys, warnings
from pathlib import Path
from collections import Counter
if __name__=='__main__':
    os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
    os.environ.setdefault('OMP_NUM_THREADS','1')
import rows
from rows import get,put,table,sha

TWO={'paired','welch','student'}
ASSOC={'pearson','spearman','linear'}
MULTI={'welch_anova','anova','kruskal'}
OPTIONS=set('''input basis key group unit_id order y unit method x x_unit outcomes design independence_basis
sql params population mirror encoding delimiter duplicates missing numeric_missing bounds number_format
replicates replicate_basis pair incomplete_pairs pair_exclusion_basis contrasts pairwise equal_variance_basis
pool_basis p_method permutation_basis permutations alpha seed practical_difference family_basis
roster_range range_basis title fields figure labels names cluster_by cluster_basis'''.split())


def plans(raw):
    c=dict(raw)
    unknown=set(c)-OPTIONS
    if unknown:raise ValueError('unsupported plan option(s) '+str(sorted(unknown))+'; see methods.md')
    m=c['method']
    if m not in TWO|ASSOC|MULTI|{'describe'}:raise ValueError('unsupported method; use a work-order-specific analysis')
    if isinstance(c.get('key'),str):c['key']=[c['key']]
    if not all(isinstance(c.get(k),str) and c[k].strip() for k in ('input','basis','design')):
        raise ValueError('name input, source basis and design')
    if m!='describe' and not c.get('independence_basis'):raise ValueError('document independence_basis or describe only')
    if m in TWO|MULTI and not c.get('group'):raise ValueError('group column required')
    if m in TWO and len(c.get('order',[]))!=2:raise ValueError('supply order [first,second] for first minus second')
    if m=='paired':
        if not c.get('pair'):raise ValueError('paired needs pair ID')
        c.setdefault('unit_id',c['pair'])
    elif {'pair','incomplete_pairs','pair_exclusion_basis'}&set(c):raise ValueError('pair option without a paired design')
    if m in ASSOC:
        if not c.get('x') or not c.get('x_unit'):raise ValueError('give x and x_unit')
        if c.get('group') and not c.get('pool_basis'):raise ValueError('document why the overall association is relevant')
    elif {'x','x_unit','pool_basis'}&set(c):raise ValueError('unneeded exposure would change the denominator')
    if 'cluster_by' in c or 'cluster_basis' in c:
        keys=c.get('cluster_by')
        if not (isinstance(keys,list) and keys and all(isinstance(k,str) and k.strip() for k in keys)
                and len(set(keys))==len(keys) and c.get('cluster_basis')):
            raise ValueError('cluster_by needs a list of columns and cluster_basis')
        if m not in ('pearson','spearman') or c.get('group') or c.get('p_method','asymptotic')!='asymptotic':
            raise ValueError('block sensitivity is for unstratified correlations without row permutation')
        if set(keys)&{c.get('x'),c.get('y')}:raise ValueError('do not construct blocks from the measurements being correlated')
    if m!='spearman' and {'p_method','permutation_basis','permutations'}&set(c):
        raise ValueError('permutation options are for spearman only')
    if 'seed' in c and (not (m=='spearman' or c.get('cluster_by')) or type(c['seed'])!=int or c['seed']<0):
        raise ValueError('nonnegative integer seed required for Spearman or cluster sensitivity')
    if m in ('student','anova') and not c.get('equal_variance_basis'):raise ValueError('explain the pooled variance assumption')
    if m not in ('anova','welch_anova') and {'contrasts','pairwise'}&set(c):raise ValueError('pairwise options require ANOVA')
    if 'contrasts' in c and (not c['contrasts'] or not c.get('pairwise',True) or
            not isinstance(c['contrasts'],list) or not all(isinstance(i,list) for i in c['contrasts'])):
        raise ValueError('use a nonempty list of contrast pairs and enable pairwise')
    for flag in ('pairwise','figure'):
        if type(c.get(flag,True))!=bool:raise ValueError(flag+' must be true or false')
    if m not in TWO and {'roster_range','practical_difference','range_basis'}&set(c):
        raise ValueError('threshold or bounds need a two-group difference')
    if 'roster_range' in c and not c.get('unit_id'):raise ValueError('full roster needs unit_id')
    if c.get('duplicates')=='retain':raise ValueError('resolve repeated keys or specify a more precise key')
    if c.get('group') and c.get('group') in (c.get('unit_id'),c.get('pair')):raise ValueError('group is not the independent unit')
    c.setdefault('alpha',.05)
    if type(c['alpha']) not in (int,float) or not 0<c['alpha']<1:raise ValueError('0 < alpha < 1 required')
    if 'outcomes' in c:
        if not c['outcomes'] or {'unit','y'}&set(c) or m not in TWO|{'describe'}:
            raise ValueError('outcomes replaces y/unit for contrasts or descriptions')
        if m!='describe' and not c.get('family_basis'):raise ValueError('give family_basis for the Holm family')
        if {'roster_range','practical_difference'}&set(c):raise ValueError('apply endpoint-specific thresholds in separate plans')
        outcomes=c.pop('outcomes')
    else:outcomes={c['y']:c['unit']}
    if not isinstance(outcomes,dict) or not all(isinstance(y,str) and y.strip() and isinstance(u,str) and u.strip() for y,u in outcomes.items()):
        raise ValueError('outcomes must map each outcome field to its unit')
    idcols={c.get(k) for k in ('group','pair','unit_id')}|set(c.get('key',[]))
    if set(outcomes)&idcols:raise ValueError('outcome is also a key or group, please confirm design')
    if c.get('x') and (c['x'] in (c.get('pair'),c.get('unit_id'),c.get('group')) or c.get('key')==[c['x']]):
        raise ValueError('predictor is an identifier, use an independent row key')
    if c.get('x') and (not isinstance(c['x_unit'],str) or not c['x_unit'].strip()):raise ValueError('supply x_unit')
    for opt in ('numeric_missing','missing','bounds'):
        allowed=set(outcomes)|({c['x']} if c.get('x') else set())
        if opt=='missing':allowed |=idcols | set(c.get('cluster_by',[]))
        if set(c.get(opt,{}))-allowed:raise ValueError('not an analysis column in '+opt)
    result=[]
    for y,u in outcomes.items():
        sub=dict(c,y=y,unit=u)
        for opt in ('numeric_missing','missing','bounds'):
            sub[opt]={k:v for k,v in c.get(opt,{}).items() if k not in outcomes or k==y}
        result.append(sub)
    return result


def analyse(plan,src):
    """Return facts and trace without writing a result. No blind inference from task labels."""
    import estimate, scipy
    configs=plans(plan)
    main=configs[0]
    obs,meta=rows.source(main,src)
    mirror=rows.reconcile(dict(main,outcomes=plan.get('outcomes',{}),missing=plan.get('missing',{}),
        numeric_missing=plan.get('numeric_missing',{})),src,obs,meta)
    data=[];items=[]
    for c in configs:
        d=rows.cohort(c,src,snapshot=(obs,meta),allow_empty=True)
        if c['method'] in MULTI and len(d['order'])<2:raise ValueError('supply at least two planned groups')
        item=estimate.one(c,d)
        if c.get('x'):
            solo=dict(c,method='describe')
            for k in ('x','x_unit','pool_basis','cluster_by','cluster_basis'):solo.pop(k,None)
            for opt in ('missing','bounds','numeric_missing'):
                solo[opt]={k:t for k,t in c[opt].items() if k!=c['x'] and k not in c.get('cluster_by',[])}
            marginal=rows.cohort(solo,src,snapshot=(obs,meta),allow_empty=True)
            for g,y in zip(item['groups'],marginal['summary'],strict=True):
                g['y_n']=y['n'];g['y_mean']=y['mean']
            d['log']['marginal_y_links']=marginal['log']['unit_links']
        item['reasons']=dict(Counter(z for u in d['log']['excluded'] for z in u['reasons']))
        data.append(d);items.append(item)
    if 'outcomes' in plan:
        if main['method'] in TWO:
            estimate.adjust(items,main['alpha'])
            estimate.common_support(items,data)
        facts=dict(items=items,method=main['method'],alpha=main['alpha'],order=items[0]['order'])
    else:facts=dict(items[0])
    facts.update(source={**meta,'mirror':mirror},design=main['design'],independence_basis=main.get('independence_basis'),
                 status='partial' if any(i['issues'] for i in items) else 'complete',
                 versions=dict(python=platform.python_version(),scipy=scipy.__version__,numpy=rows.np.__version__),
                 report='report.md',code='run.py',figure=None,changes='records.csv',evidence='facts.json')
    return facts,data,obs


def save_trace(out,data,obs,items):
    put(out/'snapshot.json',obs)
    records=[];values=[];diagnostics=[]
    for d,v in zip(data,items,strict=True):
        log=d['log']
        for row in log['record_map']:records.append([v['y'],*row])
        exposure={r['record']:r['x'] for r in d['rows']}
        for z in log['unit_links']:
            values.append([v['y'],z['group'],z['unit'],z['value'],exposure[z['record']],','.join(map(str,z['records']))])
        diagnostics.append(dict(y=v['y'],iqr_by_axis=log['iqr_by_axis'],duplicate_groups=log['duplicate_groups'],
                                available=log['available'],marginal_y=log.get('marginal_y_links',[]),
                                weight_decomposition=log.get('weight_decomposition',[]),
                                repeated_rows=log['exact_repeat_rows']))
    table(out/'records.csv',['outcome','record','group','unit_id','status','first_record','analysis_value'],records)
    table(out/'analysis.csv',['outcome','group','unit_id','y','x','source_records'],values)
    put(out/'audit.json',diagnostics)


def runner(out,plan):
    folder=out/'code'
    folder.mkdir()
    for n in ('study.py','rows.py','estimate.py','report.py','verify.py'):
        shutil.copyfile(Path(__file__).with_name(n),folder/n)
    put(out/'plan.json',plan)
    script="""from pathlib import Path
import sys,os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'code'))
import study
study.run(study.get(root/'plan.json'),Path(sys.argv[1]),Path(sys.argv[2]))
"""
    (out/'run.py').write_text(script,encoding='utf8')


def run(plan,src,out):
    """Run in an empty destination. A failure writes its phase and preserves intermediate results."""
    src,out=Path(src).resolve(),Path(out).resolve()
    if out==src or out in src.parents:raise ValueError('select a separate output directory')
    out.mkdir(exist_ok=True,parents=True)
    if any(out.iterdir()):raise FileExistsError('choose an empty output directory, existing products protected')
    phase='read case and plan';case={}
    try:
        if (src/'case.json').exists():
            case=get(src/'case.json')
            if 'case_id' not in case:raise ValueError('missing case_id in input')
            put(out/'case-input.json',case)
        runner(out,plan)
        phase='population and estimation'
        with warnings.catch_warnings(record=True) as notes:
            warnings.simplefilter('always')
            facts,data,obs=analyse(plan,src)
        facts['warnings']=list(dict.fromkeys(str(w.message) for w in notes))
        facts['case_id']=case.get('case_id',plan['input'])
        items=facts.get('items',[facts])
        facts['input_files']={s:sha(src/s) for s in ['case.json','task.md'] if (src/s).is_file()}
        phase='data provenance'
        save_trace(out,data,obs,items)
        put(out/'facts.json',facts)
        phase='figure'
        import report,verify
        if plan.get('figure',True):
            try:
                report.draw(plan,items,data,out/'figure.png')
                facts['figure']='figure.png'
                import matplotlib
                facts['versions']['matplotlib']=matplotlib.__version__
            except (ImportError,OSError,RuntimeError,ValueError,MemoryError) as e:
                facts.update(status='partial',figure_error=type(e).__name__+' '+str(e))
        phase='report'
        facts['conclusion']=report.write(plan,facts,items,out)
        put(out/'facts.json',facts)
        phase='map result fields'
        clean=get(out/'facts.json')
        answer=verify.project(plan['fields'],clean) if 'fields' in plan else clean
        if not isinstance(answer,dict):raise ValueError('fields must map output keys to evidence paths')
        answer['case_id']=facts['case_id']
        put(out/'result.json',answer)
        phase='read back and recompute'
        files={p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file()}
        put(out/'manifest.json',dict(files=files,status=facts['status']))
        proof=verify.check(out,src)
        put(out/'verification.json',proof)
        print(json.dumps(dict(status=facts['status'],case_id=facts['case_id'],out=str(out),manual_review=proof['manual_review']),ensure_ascii=False))
        return clean
    except Exception as exc:
        put(out/'failure.json',dict(status='failed',case_id=case.get('case_id'),phase=phase,error=str(exc)))
        raise


def bundle(plan,target):
    dest=Path(target)
    dest.mkdir(parents=True,exist_ok=True)
    if any(dest.iterdir()):raise ValueError('bundle needs an empty folder')
    runner(dest,plan)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('plan',type=Path)
    p.add_argument('input_or_code_dir',type=Path)
    p.add_argument('output',nargs='?',type=Path)
    p.add_argument('--bundle',action='store_true',help='write a portable program to an empty code directory')
    args=p.parse_args()
    if args.bundle and args.output is None:bundle(get(args.plan),args.input_or_code_dir)
    elif not args.bundle and args.output is not None:run(get(args.plan),args.input_or_code_dir,args.output)
    else:p.error('study.py PLAN INPUT OUT or study.py --bundle PLAN CODE_DIR')
