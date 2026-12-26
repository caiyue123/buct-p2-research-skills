"""Compose a result slide using real placeholder geometry. No change to masters or existing decks."""
from copy import deepcopy
from math import ceil
import re
from pptx.dml.color import RGBColor
from pptx.oxml.xmlchemy import OxmlElement
from pptx.enum.text import PP_ALIGN,MSO_ANCHOR,MSO_AUTO_SIZE
from pptx.util import Pt
from deck import ensure
from story_style import width,fit_title,paragraphs

def blocks(talk):
    keys=("kicker","lead","lead_pt","text","cite","pt")
    panel={k:talk[k] for k in keys if k in talk}
    if "guide" in talk:
        rows=talk["guide"]
        ensure("text" not in talk and isinstance(rows,list) and 1<=len(rows)<=4,
               "replace text with one to four guide entries")
        lines=[]
        colors=[]
        for g in rows:
            ensure(isinstance(g,dict) and set(g)<={"label","text","color"} and
                   all(isinstance(g.get(k),str) and g[k].strip() and
                       len(g[k].splitlines())==1 and g[k].strip() == g[k] for k in ("label","text")),
                   "guide entries need one label and one explanation without line breaks")
            ensure(g["label"] not in lines[::2],"differentiate each position in the reading guide")
            color=g.get("color","1E4353")
            ensure(isinstance(color,str) and re.fullmatch("#?[a-fA-F0-9]{6}",color),
                   "guide color must be a six-digit RGB value")
            color=color.lstrip("#").upper()
            # Guard foreground colours for the standard light presentation background.
            v=[int(color[i:i+2],16)/255 for i in (0,2,4)]
            lum=sum(w*(x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4)
                    for w,x in zip((.2126,.7152,.0722),v))
            ensure(1.05/(lum+.05)>=4.5,"choose a darker guide color on light slides, or style items explicitly")
            lines.extend((g["label"],g["text"]))
            colors.append(color)
        panel.update(text=lines,guide_colors=colors)
    ensure(panel.get("lead") or panel.get("text"),"write a readout or explanation next to the evidence")
    return panel

def _fit_vis(item,accent):
    kind=item["kind"]
    if kind=="table":
        if 'compare_columns' in item:
            pair=item['compare_columns']
            ensure('focus_row' in item and isinstance(pair,list) and len(pair)==2 and pair[0]!=pair[1]
                   and all(type(j)==int and 0<=j<len(item['rows'][0]) for j in pair),
                   "name a focus_row and two different columns to check a percentage-point comparison")
        if 'focus_row' in item:
            k=item['focus_row']
            ensure(type(k)==int and 0<k<len(item["rows"]), "focus_row must identify a data row, counting the header as 0")
            item.setdefault('highlights',[]).extend([[k,j,accent] for j in range(len(item["rows"][k]))])
        item.update(compact=True,story_style="table",journal=True)
        item.setdefault("accent",accent)
        ensure("reading_style" not in item,"use one table style")
    elif kind=="chart":
        item.setdefault("reading_style",True)
        item.setdefault("colors",[accent,"AD4B1E","634984","305A86"])
        item.setdefault("journal",True)
        ensure(item.get("unit"),"name the plotted metric and unit in the value axis")
        if item["chart"]=="line" and "labels" not in item:item["labels"]=False
    elif kind=="text":
        item.setdefault("accent",accent)
    else:ensure(kind in ("image","paper_figure"),"unsupported illustration")
    return item

def arrange(page,layouts):
    from compose import _panels
    t=page.pop("talk")
    ensure(not page.get("items") and not page.get("story"),"supply talk, items or story only once")
    ref=t.get('use_layout',[page.get("master",0),page.get("layout")])
    matches=[lay for lay in layouts if ref==[lay["master"],lay["layout"]] or ref==lay["name"]]
    ensure(len(matches)==1,"select one actual layout by name or [master,index]")
    opt=matches[0]
    ensure(opt["title_slots"] and not opt["caution"],"use explicit items for this layout")
    s=opt["title_slots"][0]
    box=lambda k:opt["boxes"][str(k)]
    slots=sorted(opt["body_slots"],key=lambda k:box(k)[:2])
    page.update(master=opt['master'],layout=opt['layout'])
    title=t.get('title') or page['claim']
    accent=t.get("accent","116766").upper().strip("#")
    ensure(re.fullmatch("[0-9A-F]{6}",accent),"accent needs a 6-digit colour")
    if opt['subtitle_slots']:
        ensure(not slots and t.get("subtitle") and not t.get("visual") and not any(k in t for k in ('text','kicker','lead','guide')),
               "use title and subtitle on a cover, or choose a content layout")
        lines=t["subtitle"]
        if isinstance(lines,str):lines=[lines]
        if t.get('cite'):lines=lines+[t['cite']]
        page['items']=[dict(kind="text",slot=s,text=title),dict(kind="text",slot=opt['subtitle_slots'][0],text=lines)]
        return
    # Bold digits and CJK full-width punctuation differ between Office and Impress.
    room=max(1,width(title)+.105*sum(c.isascii() and c.isalnum() for c in title))
    title_pt=t.get("title_pt",max(22,min(fit_title(title,box(s)),int((box(s)[2]*72-16)/(1.07*room)))))
    spec=dict(title=title,accent=accent,title_pt=title_pt)
    vis=_fit_vis(deepcopy(t['visual']),accent) if t.get('visual') else None
    panel=blocks(t)
    split=t.get("split")
    ensure(isinstance(t.get('text',[]),(list,str)),"text is a short string or list")
    if len(slots)==2:
        ensure(vis and not split,"two body slots need one visual and one explanation, omit split")
        panels=[vis,panel]
        typed=opt['kinds']
        typ={"chart":"CHART","table":"TABLE","paper_figure":"PICTURE","image":"PICTURE"}.get(vis['kind'])
        if t.get("visual_right") or (typ and typed[str(slots[1])]==typ and typed[str(slots[0])]!=typ):
            panels.reverse()
        result=_panels(page,dict(spec,panels=panels),opt)
    elif len(slots)==1 and not vis:
        ensure(not split,"split is for a single slot with a visual")
        result=_panels(page,dict(spec,panels=[panel]),opt)
    else:
        ensure(len(slots)==1 and vis and split and opt["kinds"][str(slots[0])] in ("OBJECT","BODY"),
               "use a real two-column layout or, only if allowed, split a single body with split: 0.60")
        k=slots[0]
        x,y,w,h=box(k)
        ensure(.4<=split<=.73 and w>=7,"choose a usable split (fraction reserved for the visual)")
        gap=min(.42,.036*w)
        vw=(w-gap)*split
        tw=w-gap-vw
        ensure(min(vw,tw)>=2.45,"keep enough space for both reading and evidence")
        left=not t.get("visual_right")
        rx=x if left else x+tw+gap
        tx=x+vw+gap if left else x
        ensure(vis["kind"]!="text","use a dual layout for paired text")
        vis.update(slot=k,slot_region=[rx,y,vw,h])
        vis.setdefault("story_style","bind")
        panel.update(kind="text",box=[tx,y,tw,h],accent=accent)
        paragraphs(panel,panel["box"])
        result=[dict(kind="text",text=title,slot=s,bold=True,pt=title_pt),vis,panel]
    for item in result:
        if item.get("slot")==s:
            item.update(align=t.get('title_align','left'),bold=True,pt=title_pt,headline=True)
        if item.get('story_style')=='text':
            item["journal"]=True
            sizes=item['sizes']
            sizes['lead']=min(sizes['lead'],t.get("lead_pt",min(title_pt,28)))
            sizes['cite']=t.get('cite_pt',13)
            space=(box(item['slot']) if 'slot' in item else item['box'])[2]*72-17
            # Keep a short overrun on a single line when the template permits it.
            # Otherwise wrap at a natural phrase, leaving the literal text intact.
            if 'pt' not in t:
                target=sizes['text']
                for role,line in zip(item['roles'],item['text']):
                    if role!='text' or not line:continue
                    trial=int(space/(1.035*max(1,width(line))))
                    if 16<=trial<target:target=trial
                sizes['text']=target
            body_index=0
            for j,(role,line) in enumerate(zip(item['roles'],item['text'])):
                if role=='text' and item.get('guide_colors'):
                    body_index+=1
                    if body_index%2:continue
                if role in ('text','lead') and t.get('balance',True):
                    item['text'][j]=balance(line,space/(sizes[role]*1.055))
        if item.get("kind") in ("chart","table","paper_figure","image"):
            item.setdefault("name",str(t.get("object_name") or item.get('figure_id') or item.get("unit") or title)[:88])
    # The table keeps the actual placeholder. Sibling photos stay inside that same region.
    page["items"]=[]
    for item in result:
        if 'plates' in item:
            k=item["slot"]
            ensure(opt['kinds'][str(k)] in ('OBJECT','BODY'),"only subdivide a generic content placeholder")
            photos=item.pop('plates')
            ensure(len(photos) in (1,2) and all(p.get("kind")=="paper_figure" for p in photos),
                   "use one or two complete paper panels")
            x,y,w,h=item.get("slot_region",box(k))
            gap=.12
            n=len(photos)
            ensure(2<=len(item['rows'])<=4 and h>=3.15 and w/n>=1.8,"use a short table with room for the original figures")
            if n==2:
                ensure(len(item['rows'][0])==2,"one caption column per panel")
                item["equal_columns"]=True
            body=float(item.pop("plate_share",.65))
            ensure(.4<=body<=.8,"plate_share is the fraction used by the image")
            top=(h-gap)*body
            span=(w-gap*(n-1))/n
            for i,photo in enumerate(photos):
                ensure('slot' not in photo and 'box' not in photo,"plate boxes are defined by the real layout")
                photo.update(box=[x+i*(span+gap),y,span,top])
                photo.setdefault("name",photo['figure_id'])
                page["items"].append(photo)
            item['slot_region']=[x,y+top+gap,w,h-top-gap]
        page["items"].append(item)

def balance(text,limit):
    if not limit<width(text)<1.94*limit or '\v' in text:return text
    candidates=[]
    for i in range(1,len(text)):
        l,r=text[:i],text[i:]
        if l[-1] in "（《、([" or r[0] in "，。？！：、·；.%)）％℃.,;:!?]":continue
        if re.search(r'(?:[0-9±−.+%]|[≤>≥<])\s*$',l) and re.match(r'^\s*(?:\d|[a-zA-Z%°±]|个?百分点|小时|毫秒|万|千米|年|次|倍|组|个|层|张|米|秒|天)',r):continue
        if re.search(r'\b[A-Za-z0-9./-]+$',l) and r[:1].isascii() and r[:1].isalnum():continue
        if l[-1] in '，。！？、：,.!?;；':credit=4
        elif r[0].isspace() or l[-1].isspace() or r.startswith(('但','而','仍','且','并','可','与','比','判定','得到','说明','判断','估计','达到','需要','更','无法','用于','来自','按','后续','未能','不能','只在','未必','仍需','也','相对','时则','没有','减少','提高','支持','提示','表示')):credit=2
        else:continue
        a,b=width(l),width(r)
        if max(a,b)<=limit and min(a,b)>=max(2.5,.27*limit):
            candidates.append((abs(a-b)-credit-(.8 if a>=b else 0),i))
    if not candidates:return text
    j=min(candidates)[1]
    return text[:j]+'\v'+text[j:]


def line(cell,edge,color=None,weight=.6):
    # Border definitions precede the fill in CT_TableCellProperties.
    p=cell._tc.get_or_add_tcPr()
    e=OxmlElement("a:ln"+edge)
    e.set('w',str(round(weight*12700)))
    if color:
        fill=OxmlElement("a:solidFill")
        c=OxmlElement("a:srgbClr")
        c.set('val',color)
        fill.append(c)
        e.append(fill)
    else:e.append(OxmlElement("a:noFill"))
    p.insert(0,e)

def table_style(shape,item):
    """Ruled header and bottom, light focus with bold type. Tables stay native cells."""
    table=shape.table
    table.first_row=False
    table.horz_banding=False
    data=item['rows']
    nr,nc=len(data),len(data[0])
    mark={tuple(v[:2]):v[2] for v in item.get("highlights",[])}
    if item.get("focus") is not None:mark[tuple(item["focus"])]=item["accent"]
    headings=set(item.get("heading_rows",[]))
    for r,row in enumerate(table.rows):
        for j,c in enumerate(row.cells):
            if c.is_spanned:continue
            sel=mark.get((r,j))
            ink=sel or ("193847" if not r or r in headings else "213743")
            c.fill.solid()
            c.fill.fore_color.rgb=RGBColor.from_string("E3F1EF" if sel else "F1F5F7" if r==0 or r in headings else "FFFFFF")
            line(c,"B","60808C" if r in (0,nr-1) else "D2DEE2",1.25 if r in (0,nr-1) else .55)
            line(c,"T","60808C" if r==0 else None,1.2)
            line(c,"R")
            line(c,"L")
            c.vertical_anchor=MSO_ANCHOR.MIDDLE
            c.margin_left=c.margin_right=Pt(4)
            for p in c.text_frame.paragraphs:
                p.font.bold=bool(r==0 or r in headings or sel)
                p.font.color.rgb=RGBColor.from_string(ink)
                p.space_before=p.space_after=Pt(0)
                p.alignment=PP_ALIGN.LEFT if j==0 and not item.get("equal_columns") else PP_ALIGN.CENTER

def text_style(shape,item):
    tf=shape.text_frame
    n=0
    for p,k in zip(tf.paragraphs,item['roles']):
        if k=='text' and item.get('guide_colors'):
            if n%2==0:
                p.font.color.rgb=RGBColor.from_string(item['guide_colors'][n//2])
                p.font.bold=True
                p.space_after=Pt(1)
            n+=1
        if k=='cite':
            p.font.color.rgb=RGBColor.from_string("435970")
            p.space_before=Pt(5)
        if k=='kicker':
            p.font.color.rgb=RGBColor.from_string("3F5669")
        if k=='lead':p.line_spacing=1.02
    tf.auto_size=MSO_AUTO_SIZE.NONE
    tf.vertical_anchor=MSO_ANCHOR.TOP
