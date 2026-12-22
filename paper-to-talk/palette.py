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

def styles(frame,occasion,style):
    color=frame.get('background')
    primary={'conference':'006960','course':'204F84','competition':'942F24','seminar':'544277'}[occasion]
    pastel={'conference':'75F0D0','course':'A5D1FF','competition':'FFC89B','seminar':'E6C8FF'}[occasion]
    style.setdefault('accent',choose(color,primary,pastel))
    style.setdefault('ink',choose(color,'102D42','F9FBFC'))
    style.setdefault('muted',choose(color,'465D6D','D5E3EE'))
    if color:
        # Placeholders sometimes inherit black theme text even over a dark solid fill.
        # Preserve an explicit choice (including None when exact theme inheritance is required).
        if contrast('000000',color)<4.5 and not frame.get('check_background'):
            style.setdefault('title_color',choose(color,'F9FBFC','FFFFFF'))
        for k in ('accent','ink','muted','title_color'):
            v=style.get(k)
            if v and rgb(v) and contrast(v,color)<3.8:
                print('Check contrast on actual master:',k,v,'on',color)
    return choose('FFFFFF',style['accent'],primary)


