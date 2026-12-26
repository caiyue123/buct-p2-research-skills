"""Validate generated native charts and compare visible data labels with text *inside* the chart."""
from decimal import Decimal,ROUND_HALF_UP
import re
from deck import ensure
from revision import chart_bindings
C='{http://schemas.openxmlformats.org/drawingml/2006/chart}'

def enabled(parent,tag,default):
    if parent is None:return default
    child=parent.find(C+tag)
    return default if child is None else child.get('val','1') not in ('0','false','off')

def check_chart(chart,item):
    """For generated plots only. Never impose these choices on somebody else's presentation."""
    chart_bindings(chart)
    cats=[str(x.label) for x in chart.plots[0].categories]
    ensure(cats==list(map(str,item['categories'])),"native chart categories differ from the plan")
    ensure(len(chart.series)==len(item["series"]),"number of series differs from plan")
    count=0
    for s,(title,row) in zip(chart.series,item['series']):
        ensure(s.name==title and list(s.values)==list(row),'native chart series differ from plan')
        if not item.get('labels'):continue
        el=s._element
        root=el.getparent().find(C+'dLbls')
        loc=el.find(C+'dLbls')
        state=enabled(loc,'showVal',enabled(root,'showVal',False))
        by_index={}
        for group in (root,loc):
            if group is not None:
                for lab in group.findall(C+'dLbl'):
                    by_index[int(lab.find(C+'idx').get('val'))]=lab
        for i,val in enumerate(row):
            if val is None:continue
            tag=by_index.get(i)
            ensure(enabled(tag,'showVal',state) and not enabled(tag,'delete',False),
                   f"required data label disabled on {title}, index {i}")
            count+=1
    return dict(series=len(chart.series),categories=len(cats),labels=count)

def inspect(pres,plan):
    audits=[]
    if plan['mode']!='build':return audits
    for n,(page,slide) in enumerate(zip(plan['pages'],pres.slides),1):
        targets=[x for x in page['items'] if x.get('kind')=='chart']
        charts=[s for s in slide.shapes if s.has_chart]
        ensure(len(charts)==len(targets),f"check native chart count, slide {n}")
        for item,shape in zip(targets,charts):
            audits.append(dict(slide=n,object=shape.shape_id,**check_chart(shape.chart,item)))
    return audits

def numeric_words(page,obj,size):
    x,y,w,h=obj["box"]
    for word in page.findall(".//{*}word"):
        def center(axis,extent,dim):
            return sum(float(word.get(axis+v)) for v in ("Min","Max"))*.5*extent/float(page.get(dim))
        a,b=center("x",size[0],"width"),center("y",size[1],"height")
        if x<=a<=x+w and y<=b<=y+h:
            raw=(word.text or "").replace("−","-").replace('％','%').strip()
            if re.fullmatch(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[Ee][+-]?\d+)?%?",raw):
                yield Decimal(raw.rstrip("%").replace(",",""))/(100 if raw.endswith("%") else 1)

def check_pdf(page,slide,xml,size):
    """Missing numbers need attention. A tick mark can have the same value, so a hit is not proof."""
    if xml is None:return []
    records=[]
    native=[s for s in slide['shapes'] if s.get('chart')]
    specs=[i for i in page.get("items",[]) if i.get('kind')=='chart']
    for spec,obj in zip(specs,native):
        if not spec.get('labels') or not obj.get("box"):continue
        fmt=spec.get('number_format','General')
        simple=re.fullmatch(r"(?:#,##)?0(?:\.([0#]+))?(%)?",fmt)
        if not simple and fmt!='General':continue
        nums=list(numeric_words(xml,obj,size))
        missing=[]
        for name,row in spec['series']:
            for i,value in enumerate(row):
                if value is None:continue
                v=Decimal(str(value))
                if simple:
                    places=len(simple[1] or "")+(2 if simple[2] else 0)
                    v=v.quantize(Decimal(1).scaleb(-places),rounding=ROUND_HALF_UP)
                if v in nums:nums.remove(v)
                else:missing.append([name,spec['categories'][i],str(v)])
        if missing:records.append((obj['id'],missing))
    return records
