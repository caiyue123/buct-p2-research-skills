"""Respect active template numbering on new pages. A latent slide-number master placeholder alone is not an instruction."""
from copy import deepcopy
from uuid import NAMESPACE_OID,uuid5
import re
from pptx.oxml.ns import qn
import flow

def is_number(s):
    if not s.is_placeholder or not str(s.placeholder_format.type).startswith('SLIDE_NUMBER'):return False
    if s._element.tag!=qn('p:sp') or s.rotation:return False
    if any(key.startswith('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}')
           for el in s._element.iter() for key in el.attrib):return False
    fields=list(s._element.iter(qn('a:fld')))
    return (len(fields)==1 and fields[0].get('type','').lower()=='slidenum'
            and fields[0].find(qn("a:t")) is not None
            and not any(t.text and t.text.strip() for t in s._element.iter(qn('a:t')) if t.getparent()!=fields[0])
            and not any(x.get('hidden') in ('1','true') for x in s._element.iter(qn('p:cNvPr'))))

def detect(pres):
    evidence={}
    for s in pres.slides:
        records=[p.placeholder_format.idx for p in s.placeholders if is_number(p)]
        evidence.setdefault(str(s.slide_layout.part.partname),[]).append(records)
    active={}
    for k,values in evidence.items():
        if len(values[0])!=1 or not all(x==values[0] for x in values):continue
        layout=next(l for m in pres.slide_masters for l in m.slide_layouts if str(l.part.partname)==k)
        slots=[s for s in layout.placeholders if s.placeholder_format.idx==values[0][0]]
        if len(slots)!=1 or not is_number(slots[0]):continue
        elements=[slots[0]._element]
        inherited=[p._element for p in layout.slide_master.placeholders if str(p.placeholder_format.type).startswith('SLIDE_NUMBER')]
        if len(inherited)==1:elements+=inherited
        def attribute(path,name):
            for root in elements:
                el=root.find(path)
                if el is not None and el.get(name):return el.get(name)
        align=attribute('./{*}txBody/{*}p/{*}pPr','algn')
        anchor=attribute('./{*}txBody/{*}bodyPr','anchor')
        rpr='./{*}txBody/{*}p/{*}fld/{*}rPr'
        color=attribute(rpr+'/{*}solidFill/{*}srgbClr','val')
        pt=float(attribute(rpr,'sz') or '1400')/100
        active[k]=(values[0][0],align,anchor,color,pt)
    return active

def position(l,model,active,serial):
    import arrange
    if l['part'] not in active:return
    idx,align,anchor,original,pt=active[l['part']]
    ph=next((s for s in l['slots'] if s['slot']==idx and arrange.role(s)=='SLIDE_NUMBER'),None)
    if not ph or not ph.get('box') or min(ph['box'][2:])<=0:return
    source=ph['box']
    x,y,w,h=source
    W,H=model['size']
    if min(x,y)<0 or w>W or h>.16*H or x>W or y>H:return
    rect=[min(x,W-w-.005),min(y,H-h-.005),w,h]
    if y+h>H and y<H-.255:
        rect=[rect[0],y,w,H-y-.015]
    if align=='r' and w>1.05:
        # The fixed right anchor is what matters. Empty space to its left should not displace citations.
        needed=min(w,max(.68,.23+(len(str(serial))*.85+.55)*pt/72))
        rect[0]+=w-needed
        rect[2]=needed
    return rect,source

def add_plan(page,model,active,serial):
    """Use only a simple, previously displayed number field, with the template's firstSlideNum."""
    import arrange
    if page.get('role')=='cover' or not active:return
    l=next(v for v in model['layouts'] if v['master']==page.get('master',0) and v['index']==page['layout'])
    spot=position(l,model,active,serial)
    if not spot:return
    rect,source=spot
    idx,align,anchor,original,pt=active[l['part']]
    w=source[2]
    if any(a.get('slot')==idx or re.fullmatch(r'\s*\d{1,3}\s*/\s*\d{1,3}\s*',str(a.get('text','')))
           for a in page['items']):return
    if any(('number_parts' in z or flow.overlap(z['box'],rect)>.001 and not z.get('band'))
           for z in l['protected']+page.get('keep_clear',[])):return
    edits=[]
    for a in page['items']:
        b=a.get('box') or next((r.get('box')for r in l['slots'] if r['slot']==a.get('slot')),None)
        if not b or flow.overlap(b,rect)<=.001:continue
        if a.get('style_role')!='citation' or 'box' not in a or 'slot' in a:return
        width=rect[0]-b[0]-.13
        if width<b[2]*.70 or arrange.wraps(a['text'],width,a['pt'])>len(a['text'].splitlines()):return
        edits.append((a,width))
    for a,width in edits:a['box'][2]=round(width,5)
    num=dict(kind='slide_number',style_role='slide_number',slot=idx,text=str(serial))
    if rect!=source:num['box']=arrange.rounded(rect)
    badge=l['profile'].get('number_badge')
    if align=='r' and w>.72:num['right_inset_pt']=max(2,round(pt*.17))
    if not badge and align in ('r','l','ctr') and l.get('blank') is not None:
        badge=number_background(l['blank'],model['size'],rect,align,anchor,serial)
    if badge:
        num['badge']=badge
        if original and not page.get('preserve_number_color'):
            import theme
            candidates=[p['rgb'] for p in l['profile']['plates'] if p['rgb'] and p['box'][2]>rect[2]*5]+['000000','FFFFFF']
            if theme.ratio(original,badge['rgb'])<4.5:
                num['number_ink']=next((c for c in candidates if theme.ratio(c,badge['rgb'])>=4.5),None)
    page['items'].append(num)
    page.setdefault('layout_basis',{})['number_source']='active field in all template samples for this layout'

def number_background(im,size,box,align,anchor,serial):
    """Measure near the native number, not across the entire footer placeholder."""
    import backdrop
    x,y,w,h=box
    width=min(w,.21*len(str(serial))+.08)
    height=min(h,.26)
    x+=max(0,w-width-.03) if align=='r' else (w-width)/2 if align=='ctr' else 0
    y+=0 if anchor=='t' else (h-height)/2 if anchor=='ctr' else h-height
    sx,sy=im.width/size[0],im.height/size[1]
    crop=im.crop((round(sx*x),round(sy*y),round((x+width)*sx),round((y+height)*sy)))
    if min(crop.size)<2:return
    levels=sorted((backdrop.light(v),v) for v in (crop.get_flattened_data() if hasattr(crop,'get_flattened_data') else crop.getdata()))
    if levels[int(len(levels)*.9)][0]-levels[int(len(levels)*.1)][0]>.20:return
    return dict(box=[round(a,5) for a in (x,y,width,height)],rgb=backdrop.hexrgb(levels[len(levels)//2][1]))

def create(slide,opt):
    idx=opt['slot']
    ph=[s for s in slide.slide_layout.placeholders if s.placeholder_format.idx==idx]
    if len(ph)!=1 or not is_number(ph[0]) or not str(opt['text']).isdecimal():
        raise ValueError('slide number needs the active native layout field')
    obj=deepcopy(ph[0]._element)
    node=obj.find('./{*}nvSpPr/{*}cNvPr')
    new_id=slide.shapes._next_shape_id
    node.set('id',str(new_id))
    node.set('name','Slide Number '+str(new_id))
    field=next(obj.iter(qn('a:fld')))
    field.set('id','{'+str(uuid5(NAMESPACE_OID,str(slide.part.partname)+'-field-'+str(idx))).upper()+'}')
    field.find(qn('a:t')).text=opt['text']
    if opt.get('number_ink'):
        import theme
        rpr=field.find(qn('a:rPr'))
        if rpr is None:
            from pptx.oxml.xmlchemy import OxmlElement
            rpr=OxmlElement('a:rPr')
            field.insert(0,rpr)
        fills=rpr.find(qn('a:solidFill'))
        if fills is None and not any(str(child.tag).endswith('Fill') for child in rpr):
            from pptx.oxml.xmlchemy import OxmlElement
            fills=OxmlElement('a:solidFill')
            fills.append(OxmlElement('a:srgbClr'))
            rpr.insert(1 if rpr.find(qn('a:ln')) is not None else 0,fills)
        if fills is not None and len(fills)==1 and fills[0].tag==qn('a:srgbClr'):
            fills[0].set('val',opt['number_ink'])
    slide.shapes._spTree.insert_element_before(obj,'p:extLst')
    shape=next(s for s in slide.shapes if s.shape_id==new_id)
    if opt.get('box'):
        from pptx.util import Inches
        shape.left,shape.top,shape.width,shape.height=[Inches(v) for v in opt['box']]
    if opt.get('right_inset_pt'):
        from pptx.util import Pt
        shape.text_frame.margin_right=max(Pt(opt['right_inset_pt']),shape.text_frame.margin_right or 0)
    return shape


def transferred(page,source,l,model,active,serial,plan):
    """Never claim an inherited target field came from a source object."""
    flag=page.get('template_numbers',plan.get('template_numbers'))
    if flag is False or not l.get('view') or l['part'] not in active:return
    badge=l['profile'].get('number_badge')
    if not badge and flag is not True:return
    if page.get('slots_only',plan.get('slots_only')) or page.get('locked'):return
    if any(t.get('locked') for t in page['map'].values()):return
    if any(s.get('placeholder','').startswith('SLIDE_NUMBER') or
           re.fullmatch(r'\s*(?:Page\s*|第\s*)?\d{1,4}(?:\s*/\s*\d{1,4}|\s*页)?\s*',s.get('text',''),re.I)
           for s in source['shapes'] if not s.get('empty_placeholder')):return
    copies=[]
    for key,spec in page['map'].items():
        origin=next((s for s in source['shapes'] if s['id']==int(key)),{})
        copies.append(dict(spec,text=origin.get('text',''),box=spec.get('box',[])[:]))
    target=dict(page,items=copies)
    if badge:target.pop('role',None)
    add_plan(target,model,active,serial)
    if len(copies)!=len(page['map'])+1:return
    num=copies.pop()
    for opt,updated in zip(page['map'].values(),copies):
        if opt.get('box') and opt['box']!=updated.get('box'):opt['box']=updated['box']
    page['number_field']=num
    import backdrop
    backdrop.record(l,dict(items=[num]),model['size'])

