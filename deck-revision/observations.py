"""Short, source-bound comparisons. A number match is never evidence of comparable estimands."""
import re
from decimal import Decimal
from deck import ensure, norm
from facts import amounts

BASE = ('metric','unit','condition')
EXTRA = ('baseline','denominator','population','statistic','horizon','protocol','scale')
def number(x):
    raw=str(x).strip().replace('−','-')
    ensure(re.fullmatch(r'[+-]?(?:\d+(?:,\d{3})*(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',raw)
           and (',' not in raw or re.fullmatch(r'[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?',raw)),
           "use a decimal point and put units in a separate field")
    value=Decimal(raw.replace(',',''))
    ensure(value.is_finite(),"read the original finite value")
    return value

# Match contiguous symmetric readings only. Never assemble pairs from separate columns.
QUANTITY=r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[Ee][+\-]?\d+)?'
PAIR=re.compile(r'(?<![\d.,+\-−])([+\-−]?'+QUANTITY+r')\s*±\s*('+QUANTITY+
                r')(?!\d|[.,]\d|[Ee][+\-−]?\d|[\s)]*[×·x]\s*10(?:\b|[\^⁻⁺⁰¹²³⁴⁵⁶⁷⁸⁹]))')

def document(row):
    src=row.get('source',{})
    return src.get("file") or src.get("doc","paper1")

def meaning(text):
    """Recognise only explicit, unambiguous definitions in a short methods excerpt."""
    terms={'SD':r'\bSDs?\b|\bstandard deviations?\b|标准差',
           'SE':r'\bSEMs?\b|\bSEs?\b|\bstandard errors?\b|标准误',
           'CI':r'\bCIs?\b|\bconfidence intervals?\b|置信区间',
           'CrI':r'\bCrIs?\b|\bcredible intervals?\b|可信区间'}
    kinds={k for k,v in terms.items() if re.search(v,text,re.I)}
    levels=set(re.findall(r'(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*[%％]',text))
    return kinds,{number(s) for s in levels}

def series(plan):
    """Expand a quoted sequence in source order. The author must establish what each group means."""
    for n,page in enumerate(plan['pages'],1):
        visual=page.get("talk",{}).get('visual',{})
        if not isinstance(visual,dict) or 'pairs' not in visual:continue
        ensure('readings' not in visual,"choose pairs or readings, never both")
        spec=visual.pop('pairs')
        keys={'groups','source','error_kind',*BASE}
        ensure(keys<=set(spec)<=keys|set(EXTRA)|{'definition_source','denominator_source'},
               "pairs requires groups, source, metric, unit, condition, error_kind")
        records=plan.setdefault('values',{})
        pairs=list(PAIR.finditer(spec['source']['quote']))
        groups=spec['groups']
        ensure(isinstance(groups,list) and 0<len(groups)==len(pairs) and
               all(isinstance(g,str) and g.strip() for g in groups) and len(set(groups))==len(groups),
               f"slide {n}: name each of {len(pairs)} successive ± readings exactly once in original order")
        visual['readings']=[]
        for i,(g,m) in enumerate(zip(groups,pairs)):
            key=f"obs{n}x{i+1}"
            ensure(key not in records,"generated key already used: "+key)
            row={k:v for k,v in spec.items() if k not in ('groups','error_kind')}
            records[key]=dict(row,group=g,value=str(number(m[1])),source_group=m[0],pair_index=i,
                              uncertainty=dict(kind=spec['error_kind'],pm=str(number(m[2]))))
            visual["readings"].append(key)

def validate(values):
    """Fill only logically implied fields. Keep both original readings and their population."""
    for key,r in values.items():
        if "subtract" in r:continue
        if not ('denominator' in r or 'uncertainty' in r):continue
        source=r.get('source',{})
        q=source.get('quote','')
        ensure(q and all(str(r.get(k,'')).strip() for k in BASE+('group',)),f'{key}: give group, metric, unit, condition and a short source')
        ensure(number(r['value']) in amounts(q),f'{key}: value absent from the selected excerpt')
        if "denominator" in r:
            n=r['denominator']
            ensure(type(n) is int and n>0,f"{key}: denominator must be the actual positive integer count")
            qn=r.get("denominator_source",source)["quote"]
            ensure(number(n) in amounts(qn),f'{key}: denominator absent from the selected excerpt')
        if 'uncertainty' in r:
            u=r["uncertainty"]
            ensure(isinstance(u,dict) and str(u.get("kind","")).strip(),f"{key}: give the definition of the published uncertainty")
            ensure("pm" in u and not any(k in u for k in ('minus','plus','low','high')),f'{key}: only published symmetric ± errors here; preserve asymmetric intervals in a table')
            expected=meaning(str(u["kind"]))
            described=meaning(str(r.get('definition_source',source).get("quote","")))
            for i,field in enumerate(("type","level")):
                if i and (not expected[0]&described[0]&{'CI','CrI'}):continue
                if len(expected[i])==len(described[i])==1:
                    ensure(expected[i]==described[i],f"{key}: interval {field} differs from the source definition")
            e=number(u["pm"])
            ensure(e>=0 and e in amounts(q),f"{key}: uncertainty absent from the selected excerpt")
            # Require adjacency, not just a hit in a long paragraph or in another column.
            pairs=PAIR.findall(q)
            if 'pair_index' in r:
                j=r['pair_index']
                ensure(type(j)==int and 0<=j<len(pairs),"pair_index outside source quote")
                pairs=[pairs[j]]
            ensure((number(r['value']),e) in [(number(a),number(b)) for a,b in pairs],
                   f"{key}: preserve the original sign and ± pair (do not borrow a neighbouring interval)")
    for key,r in values.items():
        if "subtract" not in r:continue
        pair=r["subtract"]
        ensure(isinstance(pair,list) and len(pair)==2 and len(set(pair))==2 and all(k in values and 'value' in values[k] for k in pair),
               f"{key}: select two different, original observations")
        left,right=(values[k] for k in pair)
        for field in BASE+EXTRA:
            if field in BASE or any(field in v for v in (left,right,r)):
                ensure(field in left and field in right and left[field]==right[field]==r.get(field,left[field]),
                    f"{key}: incompatible {field}. Show separately or establish a common comparison from the paper.")
                r[field]=left[field]
        ensure(not r.get("uncertainty"),"a difference needs its own uncertainty from the source")
        ensure(not (('uncertainty' in left or 'uncertainty' in right) and not r.get("estimates_only")),
               "do not infer precision or significance from overlapping intervals; use estimates_only for a descriptive difference")
        ls,rs=document(left),document(right)
        if ls!=rs:
            ensure(isinstance(r.get("comparable_because"),str) and r['comparable_because'].strip(),
                   f"{key}: different documents. State a verified common protocol or keep estimates separate.")

def study_table(visual,page,values,inputs=None,base=None):
    """Side-by-side columns from original records. This view never computes an effect."""
    ids=visual.pop('studies')
    ensure(visual.get('kind')=='table' and not any(k in visual for k in
          ('rows','readings','compare_columns','categories','series','errors','comparable_because')),
           "studies makes separate original columns only. Do not rank or subtract these columns")
    ensure(isinstance(ids,list) and 2<=len(ids)<=3 and all(isinstance(i,str) and i in values for i in ids)
           and len(set(ids))==len(ids),"use two or three distinct study records")
    cols=[values[i] for i in ids]
    cells={}
    for rid,c in zip(ids,cols):
        ensure(not ('subtract' in c or 'uncertainty' in c) and isinstance(c.get('source'),dict) and
               isinstance(c['source'].get('quote'),str) and c['source']['quote'].strip() and 'value' in c and
               all(isinstance(c.get(k),str) and c[k].strip() for k in BASE+('group',)),
               rid+": use an original scalar with a source and full context. Use explicit rows for intervals")
        ensure(number(c['value']) in amounts(c['source']['quote']),rid+": reading missing in the cited source")
        if 'source_columns' in c:
            from pathlib import Path
            from anchors import paired_columns
            spec=c['source_columns']
            src=c['source']
            ensure(c['unit'] in ('无量纲','dimensionless','1') and 'baseline' in c and
                   isinstance(spec,dict) and set(spec)=={'box','row','value','baseline'},
                   rid+": source_columns needs a unitless pair, a table box, a row and two header names")
            f=src.get('file') or (inputs or {}).get(src.get('doc','paper1'),{}).get('file')
            ensure(f and src.get("page"),rid+": select a bound PDF and physical page")
            actual=paired_columns(Path(base or '.')/f,src['page'],**spec)
            for role in ('value','baseline'):
                ensure(number(c[role])==number(actual[role]['number']),rid+": mismatched PDF "+role+" column")
            cells[rid]=actual
    groups=[c["group"] for c in cols]
    ensure(len(set(map(norm,groups)))==len(cols),"name study columns distinctly")
    labels=visual.pop("row_labels",{})
    names=dict(group="研究",metric="指标",condition="条件",baseline="对照",denominator="分母",
               population="样本",statistic="统计量",protocol="方法",scale="尺度",horizon="时效",value="读数")
    ensure(isinstance(labels,dict) and set(labels)<=set(names) and
           all(isinstance(v,str) and v.strip() for v in labels.values()),"check study row labels")
    names.update(labels)
    rows=[[names["group"],*groups]]
    varying=[]
    for k in ('metric','condition')+EXTRA:
        if not any(k in c for c in cols):
            ensure(k not in labels,"study row label without data: "+k)
            continue
        ensure(all((type(c.get(k))==int and k=='denominator' and c[k]>0) or
                   (k!='denominator' and isinstance(c.get(k),str) and c[k].strip()) for c in cols),
               "state "+k+" for each column. Use explicit rows if the study did not report it")
        if len({c[k] for c in cols})>1:varying.append(k)
        rows.append([names[k]]+[format(c[k],',') if k=='denominator' else c[k] for c in cols])
    if len({c['unit'] for c in cols})>1:varying.append('unit')
    def cell(c):
        u=c['unit']
        return str(c['value'])+('' if u in ('1','无量纲','dimensionless') else u if u in ('%','％') else ' '+u)
    rows.append([names['value']]+[cell(c) for c in cols])
    ensure(len({norm(r[0]) for r in rows})==len(rows),"study row labels must be distinct")
    visual["rows"]=rows
    page.setdefault("use_values",[]).extend(ids)
    page.setdefault("comparability",[]).append(dict(studies=ids,differing_fields=varying,pdf_cells=cells,
         interpretation="Separate descriptions. Confirm definitions and sampling before any inference."))

def expand_page(plan,page,base=None):
    """Turn ordered source records into an editable native chart or table, without copying values."""
    values=plan.get('values',{})
    story=page.get('story',{})
    talk=page.get('talk',{})
    visuals=[story.get('visual',{}),talk.get('visual',{})]+story.get("panels",[])+page.get("items",[])
    for table in list(visuals):
        if isinstance(table,dict) and 'plates' in table:
            ensure(table.get('kind')=='table' and table is talk.get('visual'),"use plates in talk.visual table only")
            visuals.extend(table['plates'])
    for visual in visuals:
        if not isinstance(visual,dict):continue
        if visual.get("kind")=="paper_figure":
            doc=visual.pop("doc","paper1")
            if "file" not in visual:
                ensure(doc.startswith('paper') and doc in plan.get('bound_inputs',{}),"select a bound paper")
                visual['file']=plan['bound_inputs'][doc]['file']
            continue
        if 'studies' in visual:
            study_table(visual,page,values,plan.get('bound_inputs'),base)
            continue
        if 'readings' not in visual:continue
        ids=visual['readings']
        ensure(isinstance(ids,list) and ids and all(i in values and values[i].get('source') for i in ids),
               "readings lists original, source-bound values")
        rows=[values[k] for k in ids]
        ensure(not any(k in visual for k in ('rows','categories','series','errors')),"readings supplies all data")
        for k in BASE+EXTRA:
            if k in BASE or any(k in r for r in rows):
                ensure(all(k in r and r[k]==rows[0][k] for r in rows),
                       f"readings: different {k}. Compare conditions in a labelled table with separate columns.")
        if len({document(r) for r in rows})>1:
            why=visual.get('comparable_because')
            ensure(isinstance(why,str) and why.strip(),"readings span documents. Explain the shared protocol in comparable_because or use separate columns.")
            page.setdefault("comparability",[]).append(dict(readings=ids,because=why))
        units=rows[0]["unit"]
        axis=rows[0]["metric"]+" ("+units+")"
        groups=[r["group"] for r in rows]
        ensure(len(set(groups))==len(groups),"name each group distinctly")
        kinds=[r.get("uncertainty",{}).get("kind") for r in rows]
        ensure(len(set(kinds))==1,"mixed or missing interval definitions")
        page.setdefault("use_values",[]).extend(ids)
        if visual.get("kind")=="table":
            visual['rows']=[[visual.get('group_title','组别'),axis]]+[
                [r['group'],str(r['value'])+(" ± "+str(r['uncertainty']['pm']) if kinds[0] else '')] for r in rows]
        else:
            ensure(visual.get("kind")=="chart","readings requires kind chart or table")
            ensure(visual.get("unit",axis)==axis,"use metric (unit) from readings")
            visual.update(categories=groups,unit=axis,series=[[rows[0]["metric"],[float(number(r["value"])) for r in rows]]])
            if kinds[0]:
                ensure(visual.get('chart','interval')=='interval',"do not discard uncertainty; use an interval plot or a table")
                visual.setdefault("name","Interval · "+rows[0]["metric"])
                visual.update(chart="interval",errors=[float(number(r["uncertainty"]["pm"])) for r in rows],
                              error_kind=kinds[0],reading_style=True)
                if visual.get("labels_under"):
                    ensure(len(groups)<=7 and all('\n' not in g for g in groups),'use a short sequence of single-line labels')
                    from intervals import annotated
                    visual["annotation_rows"]=[annotated(r["group"],number(r["value"]),number(r["uncertainty"]["pm"])) for r in rows]
                    visual["categories"]=[v['label'] for v in visual["annotation_rows"]]
            else:
                visual.setdefault("chart","column")
                ensure(visual['chart']!='interval',"interval plot needs the reported errors")
        if kinds[0]:
            page.setdefault("interval_definitions",[])
            if kinds[0] not in page["interval_definitions"]:page["interval_definitions"].append(kinds[0])

def metadata(page,refs,used):
    srcs=page.setdefault("sources",[])
    rows=[]
    for k,r in refs.items():
        if k not in used:continue
        extra={field:r[field] for field in EXTRA+('uncertainty','comparable_because','estimates_only','pair_index') if field in r}
        if not extra:continue
        record=dict(key=k,**{field:r[field] for field in BASE+('subtract','value','group') if field in r},**extra)
        for name in ('source','denominator_source','definition_source'):
            if name not in r:continue
            src=dict(r[name])
            if src not in srcs:srcs.append(src)
            record[name]=srcs.index(src)
        rows.append(record)
    if rows:page['observations']=rows

def review(page,slide):
    """Only flag unambiguous literal mismatches. Finer interpretation remains for the reader."""
    from evidence import fields
    here=[("claim",page["claim"]),*fields(slide)]
    text="\n".join(t for k,t in here if k not in ('claim','notes'))
    result=[]
    for kind in page.get('interval_definitions',[]):
        if norm(kind).casefold() not in norm(text).casefold():
            result.append("name the interval on the slide: "+kind)
    for rec in page.get("observations",[]):
        if 'denominator' not in rec or 'value' not in rec or rec['unit']!='%':continue
        v=re.escape(str(rec["value"]))
        patterns=(r'(?<![\d.])'+v+r'\s*[%％]\s*[\(（,，]?\s*[nN]\s*[=＝]\s*([\d,]+)',
                  r'[nN]\s*[=＝]\s*(\d+(?:,\d{3})*)\s*[\)），,]\s*'+v+r'\s*[%％]')
        peers={x.get('denominator') for x in page["observations"] if x.get("value")==rec["value"]}
        if len(peers)>1:continue
        for k,raw in here:
            for pattern in patterns:
                for n in re.findall(pattern,raw):
                    if n.replace(',','').isdigit() and int(n.replace(',',''))!=rec["denominator"]:
                        result.append(f"{k}: {rec['key']} denominator is {rec['denominator']}, found {n}")
    return result
