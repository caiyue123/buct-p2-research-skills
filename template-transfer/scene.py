"""A common similarity transform for data drawings. Keep lines, symbols and labels editable."""
import flow,theme,arrange,re,math
from pptx.oxml.ns import qn
from pptx.util import Pt

def eligible(body):
    return any(s['type'].startswith('LINE') or 'children' in s or 'geometry' in s for s in body)

def elastic_grid(body,width,height):
    """Only separable columns, native data frames and strictly repeated cell matrices can flow.
    Curves, data lines, connectors, arbitrary drawings, pictures, math and groups stay uniform.
    """
    dividers=[]
    cells=[]
    native_frames=0
    for s in body:
        if s.get('rotation') or any(k in s for k in ('image','children','equations')):return False
        x,y,w,h=s['box']
        if 'chart' in s or 'table' in s:
            native_frames+=1
        elif s.get('geometry')=='rect' and not s.get('text','').strip():
            if w<.045 and h>height*.50:dividers.append(x+w/2)
            elif h<.045 and w>width*.18:continue
            elif min(w,h)>.12:cells.append((x,y,w,h))
            else:return False
        elif (not s.get('text','').strip() or
            not s['type'].startswith(('TEXT_BOX','PLACEHOLDER'))):return False
    if not dividers or len(dividers)>2 or (not native_frames and not cells):return False
    for split in dividers:
        if any(x+.035<split<x+w-.035 and y<height*.9 and h>.05 for x,y,w,h in
               (s['box'] for s in body) if w<width*.85):return False
    if cells:
        # A filled rectangle representing a bar, an area or a node must not be mistaken for a grid.
        if len(cells)<6 or len({(round(w,2),round(h,2)) for x,y,w,h in cells})!=1:return False
        xs=sorted({round(a,2) for a,_,_,_ in cells})
        ys=sorted({round(a,2) for _,a,_,_ in cells})
        if len(xs)<3 or len(ys)<2 or len(xs)*len(ys)!=len(cells):return False
        if any(b-a<cells[0][2]-.011 for a,b in zip(xs,xs[1:])):return False
        if any(b-a<cells[0][3]-.011 for a,b in zip(ys,ys[1:])):return False
    return True

def plan(page,shapes,head,model):
    body=[s for s in shapes if s!=head]
    if not body or not all(s.get('box') for s in body):return
    rects=[flow.bounds(s['box'],s.get('rotation',0)) for s in body]
    # Reclaim the empty band left by extracting a headline into a real template slot.
    # A cut is legal only when no drawing, label or rotated frame crosses it.
    offset=0
    low_ids=set()
    if head and head.get('box') and not head.get('rotation'):
        a,b,c,h=head['box']
        upper=[d for d in rects if d[1]+d[3]<=b+.07]
        lower=[d for d in rects if d[1]>=b+h-.07]
        if upper and lower and len(upper)+len(lower)==len(rects):
            gap=min(d[1] for d in lower)-max(d[1]+d[3] for d in upper)
            offset=max(0,gap-.12)
            low_ids={s['id'] for s,d in zip(body,rects) if d in lower}
            for d in lower:d[1]-=offset
    xmin,ymin=min(d[0] for d in rects),min(d[1] for d in rects)
    width=max(x+w for x,y,w,h in rects)-xmin
    height=max(y+h for x,y,w,h in rects)-ymin
    if min(width,height)<=0:return
    elastic=not page.get('preserve_drawing_style') and elastic_grid(body,width,height)
    best=None
    for priority,l,first,area,slots in arrange.regions(page,model,head):
        x,y,w,h=area
        scale=min(w/width,h/height,1.65)
        sx=min(w/width,scale*1.52) if elastic and w/width>scale*1.1 else scale
        priority+=55*scale+7*(sx-scale)
        if best and best[0]>=priority:continue
        dx=x+(w-width*sx)/2-xmin*sx
        dy=y+(h-height*scale)/2-ymin*scale
        mapping={}
        for s in shapes:
            if s==head:
                mapping[str(s['id'])]=first
                continue
            a,b,c,d=s['box']
            if s['id'] in low_ids:b-=offset
            box=arrange.rounded([dx+a*sx,dy+b*scale,c*sx,d*scale])
            if sx>scale and s.get('geometry')=='rect' and c<.045:
                box[0]+=.5*c*(sx-scale)
                box[2]=round(c*scale,5)
            if any(flow.overlap(flow.bounds(box,s.get('rotation',0)),z['box'])>.001 for z in l['protected']+page.get('keep_clear',[])):
                break
            op=dict(box=box,scene_scale=round(scale,7))
            if s['type'].startswith('LINE'):op['connector']=True
            if (s.get('placeholder') and s.get('text','').strip() and not s.get('rotation') and
                    not s.get('equations') and not page.get('preserve_drawing_style')):
                goal=round((s.get('base_pt') or 18)*min(1.20,.4*sx+.6*scale))
                lo=min(goal,page.get('min_pt',15))
                while goal>lo and arrange.required(s['text'],box[2],goal)>box[3]+.025:goal-=1
                op.update(style_role='lead' if s.get('strong') else 'body',pt=max(1,goal),
                          bold=bool(s.get('strong')),align='LEFT',ink=theme.choice(l['profile'],box))
            if 'chart' in s and not page.get('preserve_chart_style'):
                op['plot_text']=dict(minimum=page.get('chart_min',14),dense=page.get('dense_chart','auto'))
                # A sideways data label assumes a particular slope. When the drawing expands
                # into widescreen, preserve the authored chart aspect within the expanded column.
                if s.get('side_annotations') and sx>1.12*scale:
                    natural=c*scale
                    cats=len(s['chart'].get('categories',[]))
                    if cats and natural*72>=max(260,46*cats+47):
                        op['box']=arrange.rounded([box[0]+(box[2]-natural)/2,box[1],natural,box[3]])
                        op['preserved_label_aspect']=True
            if (not page.get('preserve_drawing_style') and s.get('text','').strip() and
                s['type'].startswith('TEXT_BOX') and not s.get('rotation') and
                not any(s.get(k) for k in ['equations','scripts','placeholder'])):
                numeric=bool(re.fullmatch(r'[\s\d+−.,×%/%:-]+',s['text']))
                compact=(len(s['text'])<22 and box[2]<3.6)
                edge=(box[1]-.03<y or box[1]+box[3]>y+h-.06)
                op['label_goal']=(18 if sx>scale and not compact and not edge else
                                  16 if numeric or compact or not edge else 14)
            mapping[str(s['id'])]=op
        else:
            best=(priority,dict(layout=l['index'],master=l['master'],map=mapping,
                layout_basis=dict(name=l['name'],strategy='native drawing',scale=scale,
                    horizontal_scale=sx,elastic_grid=sx>scale,
                    source_order=[s['id'] for s in shapes],area=area,reclaimed_height=round(offset,4))))
    return best[1] if best else None

def rescale(shape,factor):
    """Scale glyphs, cell insets, and strokes together. Preserve equations, baseline and colors."""
    if shape.shape_type is not None and str(shape.shape_type).startswith('GROUP'):
        return # group coordinates and child transform carry scale
    for e in shape._element.iter():
        if e.tag in (qn('a:rPr'),qn('a:defRPr'),qn('a:endParaRPr')) and 'sz' in e.attrib:
            if any('officeDocument/2006/math' in t.tag for t in e.iterancestors()):continue
            e.set('sz',str(max(100,round(int(e.get('sz'))*factor))))
        if e.tag in (qn('a:tcPr'),qn('a:bodyPr'),qn('a:pPr')):
            for k in ['lIns','tIns','rIns','bIns','marT','marB','marL','marR','indent']:
                if e.get(k) is not None:e.set(k,str(round(int(e.get(k))*factor)))
        if e.tag==qn('a:spcPts') and e.get('val'):e.set('val',str(round(int(e.get('val'))*factor)))
        if e.tag==qn('a:ln') and e.get('w'):e.set('w',str(round(int(e.get('w'))*factor)))

def grow_label(shape,goal):
    """Only change ordinary single-line glyphs within the source's transformed frame."""
    if not goal or not shape.has_text_frame:return
    tf=shape.text_frame
    if len(tf.paragraphs)!=1 or len(shape.text.splitlines())!=1:return
    p=tf.paragraphs[0]
    if p.level or any(n.get('baseline','0')!='0' or
        n.tag in (qn('a:fld'),qn('a:buChar'),qn('a:buAutoNum'),qn('a:normAutofit'))
        for n in shape._element.iter()):return
    if not p.runs:return
    fonts=[r.font.size or p.font.size for r in p.runs if r.text]
    if not all(fonts) or len(set(fonts))!=1:return
    old=fonts[0].pt
    if old>=goal or old<7:return
    w=(shape.width-tf.margin_left-tf.margin_right)/12700
    h=(shape.height-tf.margin_top-tf.margin_bottom-(p.space_after or 0)-(p.space_before or 0))/12700
    if not w or not h:return
    denom=sum(v for _,v in arrange.tokens(shape.text))
    if denom<=0:return
    if denom>24:
        # Space inserted at script changes differs between engines, especially in long citations.
        edges=re.findall(r'(?<=[\u4e00-\u9fff])\s*[0-9a-zA-Z]|[0-9a-zA-Z]\s*(?=[\u4e00-\u9fff])',shape.text)
        if len(edges)>=5:denom+=.20*len(edges)
    if denom>15 and re.fullmatch(r'[\x20-\x7e\u2010-\u2015]+',shape.text) and len(p.runs)==1:
        # Only use loadable regular faces, avoiding any input-derived file path.
        run=p.runs[0]
        face={'Arial':'arial.ttf','Calibri':'calibri.ttf','Times New Roman':'times.ttf',
              'Liberation Sans':'LiberationSans-Regular.ttf','DejaVu Sans':'DejaVuSans.ttf'}.get(run.font.name)
        if face and not (run.font.bold or run.font.italic or p.font.bold or p.font.italic):
            try:
                from PIL import ImageFont
                measured=ImageFont.truetype(face,256).getlength(shape.text)/256
                if .83*denom<=measured<=denom:denom=measured
            except (ImportError,AttributeError,OSError,ValueError):pass
    spacing=p.line_spacing or 1.0
    if not isinstance(spacing,float):return
    # Keep a conservative font and leading allowance, including edges between tight tick cells.
    fontsize=min(goal,(w-3.2)/(denom*1.055),(h-.5)/(1.26*max(1,spacing)))
    fontsize=math.floor(fontsize*2)/2
    if fontsize<=old+.24:return
    for run in p.runs:run.font.size=Pt(fontsize)
    return dict(before=round(old,2),after=fontsize)

def reconnect(slide,moves):
    ids={str(m['source_id']):str(m['target_id']) for m in moves}
    byid={s.shape_id:s for s in slide.shapes}
    for m in moves:
        s=byid[m['target_id']]
        if s._element.tag!=qn('p:cxnSp'):continue
        ends=[]
        for e in s._element.iter():
            if e.tag in (qn('a:stCxn'),qn('a:endCxn')):
                before=e.get('id')
                if before not in ids:raise ValueError('connector endpoint outside transferred page')
                e.set('id',ids[before])
                ends.append([before,ids[before]])
        if ends:m['connections']=ends

def keep_overlay(before,after,order,lid,rid,area):
    """Only record overlap as inherited for the same ordered pair and same normalized area."""
    a,b=order[lid],order[rid]
    x,y=before[a],before[b]
    if not x.get('box') or not y.get('box'):return False
    if not any('geometry' in s or s['type'].startswith('LINE') or 'image' in s for s in [x,y]):return False
    if x.get('text','').strip() and y.get('text','').strip():return False
    if (list(before).index(a)<list(before).index(b))!=(list(after).index(lid)<list(after).index(rid)):return False
    rects=[flow.bounds(s['box'],s.get('rotation',0)) for s in (x,y,after[lid],after[rid])]
    orig=flow.overlap(*rects[:2])
    if orig<.0001:return False
    f=[r[2]*r[3] for r in rects]
    if min(f)<=0:return False
    r1,r2=f[2]/f[0],f[3]/f[1]
    return abs(r1-r2)<.002 and abs(orig*r1-area)<.002
