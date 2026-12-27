"""Resolve simple Office background colors. Image/gradient/template art still needs a render."""
import re
from pptx.oxml.ns import qn
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from xml.etree import ElementTree as ET

def luminosity(hexvalue):
    def linear(n):
        v=int(n,16)/255
        return v/12.92 if v<.04045 else ((v+.055)/1.055)**2.4
    return sum(a*linear(hexvalue[i:i+2]) for i,a in [(0,.2126),(2,.7152),(4,.0722)])

def contrast(a,b):
    x,y=sorted([luminosity(v) for v in (a,b)])
    return (y+.05)/(x+.05)

def rgb(v):return v.upper() if v and re.fullmatch('[a-fA-F0-9]{6}',v) else None

def swatches(master):
    """List the template theme's base colors, without inventing tints or inferring brand rules."""
    try:
        root=ET.fromstring(master.part.part_related_by(RT.THEME).blob)
        scheme=root.find('.//'+qn('a:clrScheme'))
        pairs={}
        for tag in ('dk1','lt1','dk2','lt2','accent1','accent2','accent3','accent4','accent5','accent6'):
            block=scheme.find(qn('a:'+tag))
            if block is not None and len(block) and not len(block[0]):
                v=rgb(block[0].get('lastClr') or block[0].get('val'))
                if v:pairs[tag]=v
        return pairs
    except (AttributeError,KeyError,ValueError,ET.ParseError):return {}

def markings(layout):
    """Take explicit colors only from visible template ornaments and their labels.
    Skip placeholders, theme references with transformations, and embedded pictures."""
    from collections import Counter
    fills=Counter();words=Counter()
    layers=[layout]
    if layout._element.get('showMasterSp','1') not in ('false','0'):layers.append(layout.slide_master)
    for part in layers:
        for shape in part.shapes:
            if shape.is_placeholder:continue
            root=shape._element
            prop=root.find('./'+qn('p:nvSpPr')+'/'+qn('p:cNvPr'))
            if prop is None or prop.get('hidden','0')in ('1','true'):continue
            def take(path,out):
                for node in root.findall(path+'/'+qn('a:solidFill')+'/'+qn('a:srgbClr')):
                    c=rgb(node.get('val'))
                    if c and not len(node):out[c]+=1
            take('./'+qn('p:spPr'),fills)
            take('./'+qn('p:spPr')+'/'+qn('a:ln'),fills)
            for tag in ('rPr','defRPr'):
                take('./'+qn('p:txBody')+'//'+qn('a:'+tag),words)
    return {'fills':dict(fills.most_common(8)),'text':dict(words.most_common(8))}

def background(layout):
    master=layout.slide_master
    for layer in (layout,master):
        bg=layer._element.find('./'+qn('p:cSld')+'/'+qn('p:bg'))
        if bg is not None:break
    if bg is None:return None
    fill=bg.find('./'+qn('p:bgPr')+'/'+qn('a:solidFill'))
    if fill is None:
        fill=bg.find(qn('p:bgRef'))
        if fill is None or fill.get('idx')!='1001':return None
    if not len(fill) or len(fill[0]):return None
    c=fill[0]
    if c.tag==qn('a:srgbClr'):return rgb(c.get('val'))
    if c.tag!=qn('a:schemeClr'):return None
    name=c.get('val')
    mapping=layout._element.find('./'+qn('p:clrMapOvr')+'/'+qn('a:overrideClrMapping'))
    if mapping is None:mapping=master._element.find(qn('p:clrMap'))
    if mapping is not None:name=mapping.get(name,name)
    if not name:return None
    try:
        theme=ET.fromstring(master.part.part_related_by(RT.THEME).blob)
        block=theme.find('.//'+qn('a:clrScheme')+'/'+qn('a:'+name))
        if block is not None and len(block) and not len(block[0]):
            return rgb(block[0].get('lastClr') or block[0].get('val'))
    except (AttributeError,KeyError,ValueError,ET.ParseError):return None

def choose(color,preference,*alternatives):
    if not color or contrast(preference,color)>=4.5:return preference
    for c in alternatives:
        if contrast(c,color)>=4.5:return c
    return max(('000000','FFFFFF'),key=lambda v:contrast(v,color))

def bands(layout,H):
    """Identify only horizontal, constant sRGB strips in a true vertical step fill.
    A continuous gradient or a picture is not an analyzable text band."""
    for level in (layout,layout.slide_master):
        bg=level._element.find('./'+qn('p:cSld')+'/'+qn('p:bg'))
        if bg is not None:break
    if bg is None:return []
    grad=bg.find('./'+qn('p:bgPr')+'/'+qn('a:gradFill'))
    if grad is None or grad.get('flip','none')!='none':return []
    axis=grad.find(qn('a:lin'))
    if axis is None or axis.get('ang') not in ('5400000','16200000'):return []
    stops=[]
    for gs in grad.findall('./'+qn('a:gsLst')+'/'+qn('a:gs')):
        if len(gs)!=1 or len(gs[0]) or gs[0].tag!=qn('a:srgbClr'):return []
        c=rgb(gs[0].get('val'))
        if not c or not str(gs.get('pos')).isdigit():return []
        t=int(gs.get('pos'))/100000
        if t>1:return []
        stops.append((t if axis.get('ang')=='5400000' else 1-t,c))
    if axis.get('ang')!='5400000':stops.reverse()
    if not stops or stops[0][0]>.002 or stops[-1][0]<.998:return []
    out=[]
    for (a,c),(b,d) in zip(stops,stops[1:]):
        if b<a or c!=d and b-a>.002:return []
        if c==d and b-a>.002:out.append([round(H*a,4),round(H*b,4),c])
    return out if len(out)>=2 else []

def stripes(frame,H):
    """Match a header, a reading area and (optionally) a thin footer, without drawing over them."""
    bars=frame.get('strips',[])
    if not bars:return
    x,y,w,h=frame['safe']
    top=[b for b in bars if b[0]<=H*.04 and H*.087<=b[1]-b[0]<=H*.22]
    body=[b for b in bars if b[1]-b[0]>=H*.59 and b[0]<H*.25]
    if not top or not body or top[0][1]>body[0][0] or y>top[0][1]-.53:return
    a,b,c=top[0]
    lo,hi,col=body[0]
    low=max(lo+.14,y)
    high=min(hi-.09,y+h)
    footer=[s for s in bars if s[0]>=hi and s[1]-s[0]>.43]
    if footer and contrast(footer[-1][2],col)<1.5: high=min(y+h,footer[-1][1]-.11)
    # Do not put a native title in a different physical band.
    if frame['title_slot'] is not None:
        _,ty,_,th=frame['title_box']
        if ty<a or ty+th>b:return
    else:
        ht=min(frame['title_pt']*1.53/72,b-a-.08)
        if ht<.47:return
        frame['title_pt']=min(frame['title_pt'],int(72*ht/1.47))
        if frame['title_pt']<20:return
        frame['title_box']=[x,(a+b-ht)/2,w,ht]
    frame.update(header_fill=c,background=col,area=[x,low,w,high-low])
    if contrast(c,col)>1.5:frame['header_ink']=choose(c,'FFFFFF','102D42')

def table_palette(frame,ink,accent,mode,header_set):
    """Match a simple dark background without guessing the colors of gradients or images."""
    field=frame.get('background')
    if (mode=='light' or frame.get('check_background') or not rgb(field)
            or contrast(field,'FFFFFF')<7):return {}
    def blend(fg,alpha):
        return ''.join('%02X'%round((1-alpha)*int(field[i:i+2],16)+alpha*int(fg[i:i+2],16)) for i in (0,2,4))
    letter=ink if rgb(ink) and contrast(ink,field)>=8.5 else 'FFFFFF'
    shade=accent if rgb(accent) and contrast(accent,field)>=5.0 else letter
    a,b=blend(shade,.10),blend(shade,.025)
    if min(contrast(letter,c) for c in (a,b))<5.0:letter='FFFFFF'
    if min(contrast(letter,c) for c in (a,b))<4.5:return {}
    result=dict(rows=[a,b],letters=letter,grid=blend(letter,.23))
    if not header_set and contrast(field,shade)>=6:
        result.update(header=shade,header_ink=field)
    return result

def styles(frame,occasion,style):
    color=frame.get('background')
    primary={'conference':'006960','course':'204F84','competition':'942F24','seminar':'544277'}[occasion]
    pastel={'conference':'75F0D0','course':'A5D1FF','competition':'FFC89B','seminar':'E6C8FF'}[occasion]
    marks=frame.get('mark_colors',{})
    fills=marks.get('fills',{})
    words=marks.get('text',{})
    theme=frame.get('theme_colors',{})
    if color and not frame.get('check_background') and marks:
        # Use a repeated, legible accent. Respect all author choices and native title inheritance.
        accents=[c for c,n in fills.items() if n>=2 and contrast(c,color)>=4.0]
        inks=[c for c in words if contrast(c,color)>=4.5]
        if len(accents)==1:style.setdefault('accent',accents[0])
        if len(inks)==1:
            style.setdefault('ink',inks[0])
            style.setdefault('muted',inks[0])
    style.setdefault('accent',choose(color,primary,pastel))
    style.setdefault('ink',choose(color,'102D42','F9FBFC'))
    style.setdefault('muted',choose(color,'465D6D','D5E3EE'))
    if frame.get('header_ink'):
        style.setdefault('title_color',frame['header_ink'])
    if color:
        # Placeholders sometimes inherit black theme text even over a dark solid fill.
        # Preserve an explicit choice (including None when exact theme inheritance is required).
        if contrast('000000',color)<4.5 and not frame.get('check_background'):
            style.setdefault('title_color',choose(color,'F9FBFC','FFFFFF'))
        for k in ('accent','ink','muted','title_color'):
            v=style.get(k)
            field=frame.get('header_fill',color) if k=='title_color' else color
            if v and rgb(v) and contrast(v,field)<3.8:
                print('Check contrast on actual master:',k,v,'on',color)
    if fills and words:
        # Dark table faces also work when the main design has pale letters on a dark slide.
        for v in [*words,*[theme[k] for k in ('dk2','dk1') if k in theme]]:
            if contrast(v,'FFFFFF')>=4.5 and contrast(v,'DAEDF2')>=4.5:return v
    return choose('FFFFFF',style['accent'],primary)
