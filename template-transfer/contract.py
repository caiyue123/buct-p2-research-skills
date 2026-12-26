"""Plan the contract before creating files. Map only known evidence and safe basenames."""
import argparse,json,re
from pathlib import Path

DEFAULTS={'editable_source':'presentation.pptx','export_artifact':'presentation.pdf'}
BASE=('case_id','status',*DEFAULTS,'content_map','compliance_checks','exceptions','uncertainty')
ALIASES={'content_map':('evidence_map','slide_map','page_map'),'editable_source':('pptx_path','source_pptx','pptx_file'),
         'export_artifact':('pdf_path','export_pdf','pdf_file'),'renderer':('render_engine',),
         'uncertainty':('uncertainties',)}
EXTRA=('renderer','template_sha256','input_sha256','fonts','duration_seconds','plan_sha256','pptx_sha256','pdf_sha256')
ROW='slide claim sources seconds layout changes notes visible_anchors rendered_characters provenance fact_checks timing'.split()
CHECKS=(*EXTRA,'pages','export_binding','manual_visual_review','page_review','rotated_text_pending',
        'rotated_text_reviewed','reviewed_extraction_alerts')

def normalize(spec):
    if isinstance(spec,dict) and 'properties' in spec:
        if not isinstance(spec['properties'],dict):raise ValueError('expected contract properties')
        return spec
    props={}
    required=[]
    def add(item):
        if isinstance(item,str):key,rule=item,{}
        elif isinstance(item,dict):
            key=item.get('key',item.get('name'))
            rule=item
        else:raise ValueError('unsupported contract entry')
        if not isinstance(key,str) or not key:raise ValueError('missing contract field name')
        if rule.get('required') is not False:required.append(key)
        props.setdefault(key,rule)
    if isinstance(spec,list):
        for item in spec:add(item)
    elif isinstance(spec,dict):
        for key,val in spec.items():
            if key in ('required','required_fields') and isinstance(val,list):
                for item in val:add(item)
            elif key not in ('type','additionalProperties','description'):
                rule=val if isinstance(val,dict) else {'type':val}
                add(dict(rule,name=key))
                props[key]=rule
    else:raise ValueError('unsupported output_contract')
    return dict(properties=props,required=required,additionalProperties=not isinstance(spec,dict) or spec.get('additionalProperties',True))

def rule(schema,name):
    item=schema.get('properties',{}).get(name,{})
    return item if isinstance(item,dict) else {}

def keep(spec,key):
    return spec.get('additionalProperties') is not False or key in spec.get('properties',{})

def project(value,spec):
    if not isinstance(spec,dict):return value
    if isinstance(value,list) and 'items' in spec:
        return [project(v,spec['items']) for v in value]
    if isinstance(value,dict):
        return {k:project(v,rule(spec,k)) for k,v in value.items() if keep(spec,k)}
    return value

def preflight(case):
    from verify_result import load
    c=case if isinstance(case,dict) else load(Path(case))
    if not isinstance(c,dict) or not c.get('case_id'):raise ValueError('missing case_id')
    spec=normalize(c.get('output_contract'))
    props=spec['properties']
    def requirements(schema,available,path):
        req=schema.get('required',[])
        # Flat field lists can use "required": true to mark the field itself.
        if isinstance(req,bool):req=[]
        if not isinstance(req,list) or not all(isinstance(k,str) for k in req):raise ValueError('invalid required '+path)
        for key in req:
            if key not in available or not keep(schema,key):raise ValueError('unsupported required field '+path+key)
        return req
    fields={}
    for k in (*BASE,*EXTRA):
        hits=[x for x in (k,*ALIASES.get(k,())) if x in props]
        if len(hits)>1:raise ValueError('ambiguous fields '+str(hits))
        if hits:fields[k]=hits[0]
        elif k in BASE and keep(spec,k):fields[k]=k
    required=requirements(spec,fields.values(),'')
    for k in ('case_id','status',*DEFAULTS,'content_map'):
        if k not in fields:raise ValueError('missing contract mapping '+k)
    if rule(spec,'case_id').get('const',c['case_id'])!=c['case_id']:raise ValueError('case_id mismatch')
    row=rule(spec,fields['content_map']).get('items',{})
    if isinstance(row,dict):requirements(row,ROW,'content_map[].')
    requirements(rule(spec,'compliance_checks'),CHECKS,'compliance_checks.')
    files={}
    for key,default in DEFAULTS.items():
        r=rule(spec,fields[key])
        opts=r.get('enum',[])
        n=r.get('value',r.get('const',opts[0] if len(opts)==1 else default))
        if (not isinstance(n,str) or not n.strip() or n!=n.strip() or n.startswith('.') or
            re.search(r'[\\/:*?"<>|\x00-\x1f]',n) or Path(n).suffix.lower()!=Path(default).suffix or
            re.match(r'(?i)^(?:con|prn|aux|nul|com\d|lpt\d)\.',n) or n!=r.get('const',n) or opts and n not in opts):
            raise ValueError('unsafe or inconsistent output filename '+key)
        files[key]=n
    return dict(case_id=c['case_id'],fields=fields,files=files,required=required,manual_review=[],schema=spec)

def adapt(draft,info):
    data={**draft,**info['files']}
    data.update({k:draft['compliance_checks'][k] for k in EXTRA if k in draft['compliance_checks']})
    uncertainty=info['fields'].get('uncertainty')
    if uncertainty and 'uncertainty' in data:
        t=rule(info['schema'],uncertainty).get('type')
        if t=='array' or (uncertainty=='uncertainties' and not t):
            msg=data['uncertainty']
            data['uncertainty']=[] if msg.strip().casefold() in ('无','none') else [msg]
    result=project({name:data[k] for k,name in info['fields'].items() if k in data},info['schema'])
    for k in info['required']:
        if k not in result:raise ValueError('missing measured value '+k)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('case')
    print(json.dumps(preflight(p.parse_args().case),ensure_ascii=False,indent=2))
