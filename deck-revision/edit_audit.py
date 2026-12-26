"""Reconstruct authorized native changes from the original deck, independent of result.json."""
from collections import Counter
from lxml import etree as ET
from pptx import Presentation
from pptx.oxml.ns import qn
from revision import require


def _xml(part):
    return ET.tostring(part._element,method="c14n",exclusive=True)


def _links(part):
    return {rid:(r.reltype,r.is_external,r.target_ref) for rid,r in part.rels.items()}


def _masters(prs):
    # Adding the first notes page may legitimately add its own theme. Compare to
    # the replayed deck, including these new parts, rather than to the input ZIP.
    prefixes=("/ppt/slideMasters/","/ppt/slideLayouts/","/ppt/theme/","/ppt/notesMasters/")
    return {str(p.partname):(p.blob,_links(p)) for p in prs.part.package.iter_parts()
            if str(p.partname).startswith(prefixes)}


def _chart_users(prs):
    users=Counter()
    for slide in prs.slides:
        for chart in slide._element.iter(qn("c:chart")):
            part=slide.part.related_part(chart.get(qn("r:id")))
            users[part]+=1
            for rel in part.rels.values():
                if not rel.is_external and rel.reltype.endswith("/package"):
                    users[rel.target_part]+=1
    return users


def audit_scope(start,output,pages):
    """Catch edits hidden by recomputing a file digest, including formatting and off-chart data."""
    from deck import edit,by_id
    src=Presentation(str(start))
    dst=Presentation(str(output))
    require((src.slide_width,src.slide_height,len(src.slides))==
            (dst.slide_width,dst.slide_height,len(dst.slides)) and len(src.slides)==len(pages),
            "edited deck canvas or slide count changed")
    users=_chart_users(src)
    counts=dict(pages=len(pages),edits=0,charts=0)
    for n,(s,t,p) in enumerate(zip(src.slides,dst.slides,pages),1):
        detail=" on slide "+str(n)
        for op in p.get("edits",[]):
            if "series" in op:
                part=by_id(s,op["id"]).chart.part
                require(users[part]==1 and users[part.chart_workbook.xlsx_part]==1,
                        "shared chart or workbook needs separate mapping"+detail)
            edit(s,op)
            counts["edits"]+=1
        if "notes" in p:
            s.notes_slide.notes_text_frame.text=p["notes"]
        require(_xml(s.part)==_xml(t.part),"unplanned slide content or formatting"+detail)
        require(_links(s.part)==_links(t.part),"changed slide links"+detail)
        if s.has_notes_slide:
            require(t.has_notes_slide and _xml(s.notes_slide.part)==_xml(t.notes_slide.part),
                    "unplanned change to notes"+detail)
        for rid,rel in s.part.rels.items():
            if rel.is_external:continue
            ref=rel.reltype.rsplit("/",1)[-1]
            a,b=rel.target_part,t.part.related_part(rid)
            if ref in ("image","package","audio","video","media"):
                require(a.blob==b.blob,"changed embedded media"+detail)
            elif ref=="chart":
                counts["charts"]+=1
                require(_xml(a)==_xml(b) and _links(a)==_links(b),"chart XML or link drift"+detail)
                for r in a.rels.values():
                    if r.is_external:continue
                    require(r.target_part.blob==b.related_part(r.rId).blob,
                            "chart workbook or resource drift"+detail)
    require(_masters(src)==_masters(dst),"unexpected change to masters, layouts or themes")
    return counts


def audit_transfer(start,target,plan,mapping,template):
    """This mode changes template geometry. Compare content and native parts, not pixel equality."""
    from deck import inventory,by_id
    src,dst,model=[inventory(p) for p in (start,target,template)]
    require(len(src['pages'])==len(dst['pages'])==len(plan['pages'])==len(mapping),
            'transfer slide count changed')
    require(dst['size']==model['size'] and all(dst['template_parts'].get(k)==v
           for k,v in model['template_parts'].items()),'transfer template changed')
    a,b=Presentation(str(start)),Presentation(str(target))
    checks=[]
    for i,(before,after,page,entry) in enumerate(zip(src['pages'],dst['pages'],plan['pages'],mapping),1):
        changes=entry['changes']['changes']
        ids=[step['source_id'] for step in changes]
        targets=[step['target_id'] for step in changes]
        live=lambda s:bool(s.get('text','').strip() or any(k in s for k in ('table','chart','image','children')))
        s={o['id']:o for o in before['shapes']}
        t={o['id']:o for o in after['shapes']}
        require(set(str(k) for k in ids)==set(page['map']) and {k for k in s if live(s[k])}<=set(ids)
                and {k for k in t if live(t[k])}<=set(targets) and len(set(ids))==len(set(targets))==len(changes),
                'each content object must be mapped once on slide '+str(i))
        lay=next(d for d in model['layouts'] if d['master']==page.get('master',0) and d['index']==page['layout'])
        require(after['layout']==lay['part'] and before['notes']==after['notes'] and before['hidden']==after['hidden'],
                'layout, notes or visibility drift')
        logs=[]
        for step in changes:
            u,v=step['source_id'],step['target_id']
            old,new=s[u],t[v]
            given=page['map'][str(u)]
            require(given==step['destination'] and step['actual_box']==new['box'] and
                    ('slot' not in given or new.get('slot')==given['slot']),'transferred position or slot drift')
            fields=('chart','table','text','scripts','image','error_bars','interval_hint','axis_label')
            require(all(old.get(f)==new.get(f) for f in fields),'data or text lost in transfer')
            if 'chart' in old:
                x=by_id(a.slides[i-1],u).chart.part
                y=by_id(b.slides[i-1],v).chart.part
                require(_xml(x)==_xml(y) and _links(x)==_links(y),'altered native chart in transfer')
                for rel in x.rels.values():
                    require(not rel.is_external and rel.target_part.blob==y.related_part(rel.rId).blob,
                            'changed chart resource in transfer')
            logs.append(dict(source=u,target=v,source_box=old['box'],destination_box=new['box'],
                             slot=new.get('slot'),chart_checked='chart' in old))
        checks.append(dict(slide=i,from_layout=before['layout'],to_layout=after['layout'],
                           notes_changed=False,relocated=logs))
    return checks
