"""Resolve each master separately. Put text on the target theme, never edit its XML."""
from functools import lru_cache
import os,re,shutil,subprocess
from lxml import etree as ET
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.text import MSO_AUTO_SIZE,MSO_ANCHOR,PP_ALIGN
from pptx.util import Pt
from pptx.dml.color import RGBColor

def lum(hexcode):
    cube=[int(hexcode[i:i+2],16)/255 for i in [0,2,4]]
    return sum(k*(v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4) for v,k in zip(cube,(.2126,.7152,.0722)))
def ratio(a,b):
    lo,hi=sorted([lum(a),lum(b)])
    return round((hi+.05)/(lo+.05),2)
def blend(a,b,k):
    return ''.join('%02X'%round(int(a[i:i+2],16)*(1-k)+int(b[i:i+2],16)*k) for i in [0,2,4])

def resolve(ref,colors):
    if ref is None:return
    k=ET.QName(ref).localname
    v=ref.get('val','')
    if k=='schemeClr':v=colors.get(v,'')
    if k=='sysClr':v=ref.get('lastClr','')
    if not re.fullmatch('[a-f0-9A-F]{6}',v):return
    for n in ref:
        tag=ET.QName(n).localname
        m=float(n.get('val',100000))/100000
        if tag=='shade':v=blend(v,'000000',1-m)
        elif tag=='tint':v=blend(v,'FFFFFF',1-m)
        elif tag in ('lumMod','lumOff','alpha','alphaMod') and m!=1:return
    return v.upper()

def palette(master):
    t=ET.fromstring(master.part.part_related_by(RT.THEME).blob,ET.XMLParser(resolve_entities=False,no_network=True))
    colors={}
    for el in t.find('.//{*}clrScheme'):
        val=resolve(el[0],colors) if len(el) else None
        if val:colors[ET.QName(el).localname]=val
    aliases=master._element.find('./{*}clrMap')
    for a,b in (aliases.attrib.items() if aliases is not None else []):
        if b in colors:colors[a]=colors[b]
    fonts={}
    for s in ['major','minor']:
        f=t.find('.//{*}'+s+'Font')
        if f is None:continue
        for key in ['latin','ea']:
            if (e:=f.find('{*}'+key)) is not None:fonts[s+'_'+key]=e.get('typeface','')
        for n in f.findall('{*}font'):
            if n.get('script') in ('Hans','Hant','Jpan'):fonts[s+'_'+n.get('script')]=n.get('typeface')
    return colors,fonts

@lru_cache(maxsize=64)
def installed(name):
    if os.name=='nt' or not name or name.startswith('-') or not shutil.which('fc-match'):return None
    try:return subprocess.check_output(['fc-match','-f','%{family}',name],timeout=.65,stderr=subprocess.PIPE).decode().split(',')[0]
    except (OSError,UnicodeError,subprocess.SubprocessError):return None

def profile(layout):
    colors,fonts=palette(layout.slide_master)
    colors=dict(colors)
    override=layout._element.find('./{*}clrMapOvr/{*}overrideClrMapping')
    if override is not None:
        for alias,key in override.attrib.items():
            if key in colors:colors[alias]=colors[key]
    background=None
    uncertain=False
    for level in (layout,layout.slide_master):
        bg=level._element.find('./{*}cSld/{*}bg')
        if bg is None:continue
        ref=bg.find('./{*}bgRef')
        if ref is None:ref=bg.find('./{*}bgPr/{*}solidFill')
        if ref is not None and len(ref):background=resolve(ref[0],colors)
        if background:break
        if bg.find('./{*}bgPr/{*}noFill') is None:
            uncertain=True
            break
    plates=[]
    levels=([layout.slide_master] if layout._element.get('showMasterSp','1') not in ('0','false') else [])+[layout]
    for layer in levels:
        for s in layer.shapes:
            if s.is_placeholder:continue
            rect=[s.left,s.top,s.width,s.height]
            if None in rect:continue
            fill=s._element.find('./{*}spPr/{*}solidFill')
            rgb=resolve(fill[0],colors) if fill is not None and len(fill) else None
            if rgb or s._element.tag in (qn('p:pic'),qn('p:grpSp')) or s._element.find('./{*}spPr/{*}gradFill') is not None:
                plates.append(dict(box=[round(x/914400,4) for x in rect],rgb=rgb))
    size=layout.part.package.presentation_part.presentation
    W,H=size.slide_width/914400,size.slide_height/914400
    bands=set()
    for layer in plates:
        x,y,w,h=layer['box']
        rgb=layer['rgb']
        if not rgb or w<.74*W or h>.14*H or h<.015*H or min(abs(y),abs(H-y-h))>.05*H:continue
        values=[int(rgb[i:i+2],16) for i in (0,2,4)]
        if max(values)-min(values)>55:bands.add(rgb)
    prof=dict(colors=colors,fonts=fonts,base=background or colors.get('bg1','FFFFFF'),complex=uncertain,
                band=next(iter(bands)) if len(bands)==1 else None,plates=plates)
    # A small coloured badge under a native slide number is often a more accurate accent than an unused default swatch.
    for field in layout.placeholders:
        if not str(field.placeholder_format.type).startswith('SLIDE_NUMBER'):continue
        bounds=(field.left,field.top,field.width,field.height)
        if any(v is None for v in bounds):continue
        x,y,w,h=[v/914400 for v in bounds]
        if min(w,h)<=0 or y<.74*H or w>.19*W:continue
        for p in reversed(plates):
            a,b,c,d=p['box']
            if not(a<=x+w/2<=a+c and b<=y+h/2<=b+d):continue
            if (not p.get('rgb') or min(c,d)<=0 or not .65<=c/d<=1.65 or not .6*h<=d<=1.9*h or
                abs((x+w/2)-(a+c/2))>.13*c or abs((y+h/2)-(b+d/2))>.13*d):break
            prof['number_badge']=p
            if not prof['band'] and not uncertain and ratio(p['rgb'],prof['base'])>=1.6:
                for k in (0,.12,.24,.36,.48,.60):
                    color=blend(p['rgb'],'000000' if lum(prof['base'])>.22 else 'FFFFFF',k)
                    if ratio(color,prof['base'])>=5.5:
                        prof['band']=color
                        break
            break
    return prof

def background(profile,box):
    x,y,w,h=box
    for layer in reversed(profile['plates']):
        a,b,c,d=layer['box']
        if a<=x+w/2<=a+c and b<=y+h/2<=b+d:
            return layer['rgb']
    return None if profile['complex'] else profile['base']

def choice(prof,box,emphasis=False):
    """Return a theme token or a contrasting shade. Keep scheme references when possible."""
    bg=background(prof,box)
    if bg is None:return dict(key='tx1',review='non-uniform background')
    pal=prof['colors']
    band=prof.get('band')
    if emphasis and band and ratio(band,bg)>=4.5:
        return dict(rgb=band,derived='template band',background=bg,ratio=ratio(band,bg))
    for key in (('accent1','accent2','dk2','tx1','lt1','dk1') if emphasis else ('tx1','dk1','lt1','dk2')):
        if key not in pal:continue
        value=pal[key]
        if ratio(value,bg)>=4.5:return dict(key=key,rgb=value,background=bg,ratio=ratio(value,bg))
        if emphasis and key=='accent1' and ratio(value,bg)>1.18:
            toward='000000' if lum(bg)>.179 else 'FFFFFF'
            for tint in (.16,.27,.38,.5):
                rgb=blend(value,toward,tint)
                if ratio(rgb,bg)>=4.5:
                    return dict(rgb=rgb,background=bg,derived=key,ratio=ratio(rgb,bg))
    rgb='000000' if lum(bg)>.179 else 'FFFFFF'
    return dict(rgb=rgb,background=bg,ratio=ratio(rgb,bg))

KEYS={'tx1':TC.TEXT_1,'dk1':TC.DARK_1,'lt1':TC.LIGHT_1,'dk2':TC.DARK_2,'accent1':TC.ACCENT_1,'accent2':TC.ACCENT_2}
def color(font,ink):
    if ink.get('key') in KEYS:font.color.theme_color=KEYS[ink['key']]
    elif 'rgb' in ink:font.color.rgb=RGBColor.from_string(ink['rgb'])

def text_style(s,opt):
    if not opt.get('style_role'):return
    role=opt['style_role']
    tf=s.text_frame
    head=role=='title'
    tf.word_wrap=True
    tf.auto_size=MSO_AUTO_SIZE.NONE
    tf.margin_left=tf.margin_right=Pt(1)
    if opt.get('measure') and s.width and s.width>opt['measure']*914400:
        tf.margin_right=Pt(max(1,s.width/12700-72*opt['measure']))
    tf.margin_top=tf.margin_bottom=Pt(0)
    tf.vertical_anchor=MSO_ANCHOR.TOP if opt.get('column_note') else MSO_ANCHOR.MIDDLE
    paragraphs=tf.paragraphs
    widths=opt.get('paragraph_em',[])
    for j,p in enumerate(paragraphs):
        if not opt.get('native_list'):
            props=p._p.get_or_add_pPr()
            for tag in ('buAutoNum','buChar','buBlip','buNone'):
                for n in props.findall(qn('a:'+tag)):props.remove(n)
            props.insert_element_before(OxmlElement('a:buNone'),'a:tabLst','a:defRPr','a:extLst')
            props.set('marL','0')
            props.set('indent','0')
            if len(widths)==len(paragraphs) and s.width:
                # marR changes line length without inserting new paragraph boundaries.
                props.set('marR',str(max(0,int(s.width-Pt(2+widths[j]*opt['pt'])))))
        if opt.get('align'):p.alignment=getattr(PP_ALIGN,opt['align'])
        p.font.size=Pt(opt['pt'])
        if 'bold' in opt:p.font.bold=opt['bold']
        p.space_before=p.space_after=Pt(0)
        p.line_spacing=opt.get('leading',1.0)
        if opt.get('term'):
            if p._p is tf.paragraphs[0]._p:p.space_after=Pt(7)
            else:p.line_spacing=1.095
        if opt.get('ink'):color(p.font,opt['ink'])
        if opt.get('attribution_pt') and p._p is tf.paragraphs[-1]._p:
            p.space_before=Pt(13)
            p.font.size=Pt(opt['attribution_pt'])
            p.font.bold=False
            if opt.get('attribution_ink'):color(p.font,opt['attribution_ink'])
        # Link scripts to the theme. Do not pin a local substitute into the presentation.
        if not s.is_placeholder:
            p.font.name='+mj-lt' if head else '+mn-lt'
            props=p._p.get_or_add_pPr().get_or_add_defRPr()
            ea=props.find(qn('a:ea'))
            if ea is None:
                ea=OxmlElement('a:ea')
                props.insert_element_before(ea,'a:cs','a:sym','a:hlinkClick','a:hlinkMouseOver','a:extLst')
            ea.set('typeface','+mj-ea' if head else '+mn-ea')

def table_style(s,opt,generated=False):
    if not opt.get('grid_pt'):return
    nrows=len(s.table.rows)
    pt=opt['grid_pt']
    palette=opt.get('grid_style')
    if (widths:=opt.get('column_widths_pt')) and len(widths)==len(s.table.columns) and min(widths)>0:
        remaining=total=s.width
        for j,(c,v) in enumerate(zip(s.table.columns,widths)):
            c.width=round(total*v/sum(widths)) if j<len(widths)-1 else remaining
            remaining-=c.width
    for i,row in enumerate(s.table.rows):
        for j,c in enumerate(row.cells):
            if c.is_spanned:continue
            c.margin_left=c.margin_right=Pt(3)
            c.margin_bottom=c.margin_top=Pt(1)
            c.vertical_anchor=MSO_ANCHOR.MIDDLE
            if palette:
                c.fill.solid()
                c.fill.fore_color.rgb=RGBColor.from_string(palette['header'] if not i else palette['light'] if i%2 else 'FFFFFF')
            for p in c.text_frame.paragraphs:
                p.space_after=p.space_before=Pt(0)
                p.line_spacing=1.0
                if generated:p.alignment=PP_ALIGN.CENTER if j else PP_ALIGN.LEFT
                for f in [p.font,*[r.font for r in p.runs]]:
                    f.size=Pt(pt)
                    if not i:f.bold=True
                    if palette:f.color.rgb=RGBColor.from_string('FFFFFF' if not i else '172433')
    if (heights:=opt.get('row_weights')) and len(heights)==nrows and min(heights)>0:
        total=remaining=s.height
        for i,(row,f) in enumerate(zip(s.table.rows,heights)):
            row.height=round(total*f/sum(heights)) if i<nrows-1 else remaining
            remaining-=row.height

    if opt.get('numeric_spacing') and not generated:
        import journal
        journal.numeric_spacing(s,opt)
    if opt.get('journal_table'):
        import journal
        journal.table(s,opt,generated)

def plot_style(profile,rect):
    # A fixed canvas also makes charts legible over photographs and gradients.
    base=background(profile,rect) or 'FFFFFF'
    ink=max(('172433','FFFFFF','000000'),key=lambda c:ratio(base,c))
    if ratio(base,'233546')>=5:ink='233546'
    palette=[]
    if profile.get('band') and ratio(profile['band'],base)>=3.35:
        palette.append(profile['band'])
    for i in range(1,7):
        v=profile['colors'].get('accent'+str(i))
        if not v:continue
        while ratio(base,v)<3.35:v=blend(v,ink,.18)
        if v not in palette:palette.append(v)
    return dict(base=base,ink=ink,grid=blend(base,ink,.20),colors=palette or [ink])

def chart_canvas(chart,style):
    root=chart._element
    node=root.find(qn('c:spPr'))
    if node is None:
        node=OxmlElement('c:spPr')
        root.insert_element_before(node,'c:txPr','c:externalData','c:printSettings','c:userShapes','c:extLst')
    # Only called for newly generated charts.
    for el in list(node):
        if ET.QName(el).localname.endswith('Fill'):node.remove(el)
    fill=OxmlElement('a:solidFill')
    rgb=OxmlElement('a:srgbClr')
    rgb.set('val',style['base'])
    fill.append(rgb)
    node.insert(0,fill)
    chart.font.color.rgb=RGBColor.from_string(style['ink'])
    chart.font.size=Pt(14)

def grid_style(profile):
    pal=profile['colors']
    value=profile.get('band') or pal.get('accent1') or pal.get('dk2') or '20364A'
    while ratio(value,'FFFFFF')<4.6:value=blend(value,'000000',.17)
    return dict(header=value,light=blend(value,'FFFFFF',.92))
