"""Source-derived symmetric uncertainty as native PowerPoint error bars. No simulated samples."""
from io import BytesIO
from math import isfinite
from decimal import Decimal
from pptx.dml.color import RGBColor
from pptx.oxml.xmlchemy import OxmlElement
from pptx.oxml.ns import qn
from pptx.util import Pt
from openpyxl import load_workbook
from revision import require,coords,_only,_cache,_same_native
C="{http://schemas.openxmlformats.org/drawingml/2006/chart}"

def params(item):
    require(len(item['series'])==1 and item.get("readings") and item.get("error_kind"),
            "native interval plot needs one source-bound series and its interval definition")
    values=item["series"][0][1]
    errors=item["errors"]
    require(not item.get('labels'),"place interval readings beside the chart, not over the whiskers")
    require(len(errors)==len(values)==len(item["categories"]) and
            all(type(n) in (int,float) and isfinite(n) for n in list(values)+list(errors))
            and min(errors)>=0 and max(errors)>0, "check the published uncertainty, one per category")
    lower=min(a-b for a,b in zip(values,errors))
    upper=max(a+b for a,b in zip(values,errors))
    if 'y_scale' in item:
        low,high,step=item['y_scale']
        require(all(isfinite(v) for v in (low,high,step)) and
                low<=lower and high>=upper and 0<step<=high-low,
                'axis must show both ends of every interval')
    return values,errors

def add(parent,tag,**attrs):
    el=OxmlElement(tag)
    for key,val in attrs.items():el.set(key,str(val))
    parent.append(el)
    return el

def annotated(group,value,error):
    """Link printed readings to the workbook without interpolating user text into a formula."""
    def fmt(x):
        places=max(0,-x.as_tuple().exponent)
        require(places<=8,"show excessive precision in a table")
        return "0"+("."+"0"*places if places else "")
    return dict(group=group,mean_format=fmt(value),error_format=fmt(error),
                label=f"{group}\n{value:f}±{error:f}")

def expression(i,rec):
    return f'=D{i}&CHAR(10)&TEXT(B{i},"{rec["mean_format"]}")&"±"&TEXT(C{i},"{rec["error_format"]}")'

def cache_labels(blob,rows):
    """Some readers do not run Excel on first open. Supply the cached string as well."""
    from zipfile import ZipFile
    from lxml import etree as E
    target=BytesIO()
    ns="{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with ZipFile(BytesIO(blob)) as src, ZipFile(target,"w") as dest:
        for info in src.infolist():
            data=src.read(info)
            if info.filename=="xl/worksheets/sheet1.xml":
                xml=E.fromstring(data)
                for i,record in enumerate(rows,2):
                    c=xml.find(f".//{ns}c[@r='A{i}']")
                    c.set("t","str")
                    v=c.find(ns+"v")
                    if v is None:v=E.SubElement(c,ns+"v")
                    v.text=record['label']
                data=E.tostring(xml,encoding='UTF-8')
            dest.writestr(info,data)
    return target.getvalue()

def create(chart,item):
    """Edit only the workbook we just generated, never one from an existing deck."""
    from story_style import trend
    from pptx.enum.chart import XL_TICK_LABEL_POSITION
    values,errors=params(item)
    trend(chart,item)
    chart.has_legend=False
    chart.category_axis.tick_label_position=XL_TICK_LABEL_POSITION.LOW
    chart.category_axis.tick_labels.font.bold=True
    chart.value_axis.has_major_gridlines=False
    for axis in (chart.value_axis,chart.category_axis):
        axis.format.line.color.rgb=RGBColor.from_string("557082")
        axis.format.line.width=Pt(.9)
    color=item.get("colors",["0E6C6A"])[0]
    ser=chart.series[0]
    ser.marker.size=11
    ser.format.line.fill.background()
    book_part=chart.part.chart_workbook.xlsx_part
    wb=load_workbook(BytesIO(book_part.blob),keep_links=False)
    sheet=wb.active
    require(len(wb.worksheets)==1 and sheet.max_column==2 and sheet.max_row==len(values)+1,
            "use a fresh native two-column data area")
    sheet["C1"]=str(item["error_kind"])
    sheet["C1"].data_type='s'
    for row,error in enumerate(errors,2):sheet.cell(row,3,error)
    sheet.column_dimensions["A"].width=24
    sheet.column_dimensions["B"].width=24
    sheet.column_dimensions["C"].width=28
    records=item.get('annotation_rows',[])
    if records:
        require(len(records)==len(values),"label count mismatch")
        chart.category_axis.tick_labels.font.size=Pt(13)
        sheet['D1']='Group'
        for i,rec in enumerate(records,2):
            sheet.cell(i,4,rec["group"]).data_type='s'
            sheet.cell(i,1).value=expression(i,rec)
            sheet.cell(i,2).number_format=rec['mean_format']
            sheet.cell(i,3).number_format=rec['error_format']
    blob=BytesIO()
    wb.save(blob)
    wb.close()
    book_part.blob=cache_labels(blob.getvalue(),records) if records else blob.getvalue()
    bar=OxmlElement("c:errBars")
    for k,v in (("errDir","y"),("errBarType","both"),("errValType","cust"),("noEndCap","0")):
        add(bar,"c:"+k,val=v)
    for name in ("plus","minus"):
        num=add(add(bar,"c:"+name),"c:numRef")
        add(num,"c:f").text="'"+sheet.title.replace("'","''")+"'!$C$2:$C$"+str(1+len(errors))
        cache=add(num,"c:numCache")
        add(cache,"c:formatCode").text="General"
        add(cache,"c:ptCount",val=len(errors))
        for j,v in enumerate(errors):
            add(add(cache,"c:pt",idx=j),"c:v").text=str(v)
    line=add(add(bar,"c:spPr"),"a:ln",w=int(Pt(2.1)))
    add(add(line,"a:solidFill"),"a:srgbClr",val=color)
    node=ser._element
    node.insert(node.index(_only(node,"cat")),bar)
    verify(chart,item)

def verify(chart,item):
    """Round trip both chart sides and the referenced cells, including their definition."""
    values,errors=params(item)
    require(len(chart.series)==1 and list(chart.series[0].values)==values,"interval estimates drifted")
    require([str(c.label) for c in chart.plots[0].categories]==item["categories"],"category order mismatch")
    require(chart.series[0]._element.find("./"+C+"spPr/"+qn("a:ln")+"/"+qn("a:noFill")) is not None,
            "a connecting line would imply interpolation")
    bar=_only(chart.series[0]._element,"errBars")
    for k,v in (("errDir","y"),("errBarType","both"),("errValType","cust"),("noEndCap","0")):
        require(_only(bar,k).get("val")==v,"wrong error bar direction or mode")
    wb=load_workbook(BytesIO(chart.part.chart_workbook.xlsx_part.blob),keep_links=False)
    targets=[]
    try:
        for side in ("plus","minus"):
            ref=_only(_only(bar,side),"numRef")
            name,addresses=coords(_only(ref,"f").text,len(errors))
            require(name in wb.sheetnames and addresses==["C"+str(k+2) for k in range(len(values))],
                    "bad error reference")
            sheet=wb[name]
            require(sheet["C1"].value==item["error_kind"],"uncertainty definition changed")
            for i,rec in enumerate(item.get("annotation_rows",[]),2):
                require(sheet.cell(i,1).value==expression(i,rec) and sheet.cell(i,4).value==rec['group']
                        and sheet.cell(i,4).data_type!='f',"changed source of linked category label")
            for where,cache,value in zip(addresses,_cache(ref,len(errors),True),errors):
                require(cache is not None and sheet[where].data_type=="n" and
                        _same_native(cache.text,value) and _same_native(str(sheet[where].value),value),
                        f"error bar cache or sheet differs at {name}!{where}")
            targets.append(_only(ref,"f").text)
    finally:wb.close()
    require(targets[0]==targets[1],"asymmetric references for a symmetric interval")
    axis=chart.value_axis
    for value,err in zip(values,errors):
        require((axis.minimum_scale is None or axis.minimum_scale<=value-err)
                and (axis.maximum_scale is None or axis.maximum_scale>=value+err),"interval clipped by axis")
    return dict(kind=item["error_kind"],symmetric=True,reference=targets[0],magnitudes=errors,centres=values,
                scale=[axis.minimum_scale,axis.maximum_scale],linked_labels=[v['label'] for v in item.get('annotation_rows',[])])

def hint(chart):
    """Identify our contiguous symmetric layout without inferring what an arbitrary bar means."""
    if len(chart.series)!=1:return {}
    ser=chart.series[0]
    n=len(ser.values)
    if not n:return {}
    try:
        bar=_only(ser._element,"errBars")
        if _only(bar,'errBarType').get('val')!='both' or _only(bar,'errValType').get('val')!='cust':return {}
        sides=[_only(_only(bar,s),'numRef') for s in ('plus','minus')]
        ref=_only(sides[0],'f').text
        name,addresses=coords(ref,n)
        if _only(sides[1],'f').text!=ref or addresses!=[f'C{k+2}' for k in range(n)]:return {}
        book=load_workbook(BytesIO(chart.part.chart_workbook.xlsx_part.blob),keep_links=False)
        try:
            sheet=book[name]
            kind=sheet['C1'].value
            if sheet['C1'].data_type!='s' or not kind:return {}
            rows=[]
            for k in range(n):
                i=k+2
                if sheet.max_column==4:
                    row=dict(group=sheet[f'D{i}'].value,mean_format=sheet[f'B{i}'].number_format,
                             error_format=sheet[f'C{i}'].number_format,label=chart.plots[0].categories[k].label)
                    if sheet[f'A{i}'].value!=expression(i,row):return {}
                    rows.append(row)
                elif sheet.max_column!=3 or sheet[f'A{i}'].data_type=='f':return {}
            errors=[sheet[a].value for a in addresses]
            if any(type(e) not in (float,int) or not isfinite(e) or e<0 for e in errors):return {}
            for side in sides:
                if not all(s is not None and _same_native(s.text,e) for s,e in zip(_cache(side,n,True),errors)):return {}
            return dict(error_kind=kind,errors=errors,annotation_rows=rows)
        finally:book.close()
    except (KeyError,AttributeError,ValueError,TypeError,IndexError):
        return {}

def inspect(pres,plan):
    records=[]
    if plan["mode"]=="transfer":
        for n,slide in enumerate(pres.slides,1):
            for sh in slide.shapes:
                if not sh.has_chart:continue
                chart=sh.chart
                spec=hint(chart)
                if not spec:continue
                # Only interpret the native error chart type whose format this module writes.
                if chart.series[0]._element.find("./"+C+"spPr/"+qn("a:ln")+"/"+qn("a:noFill")) is None:continue
                spec.update(series=[[chart.series[0].name,list(chart.series[0].values)]],
                            readings=[True]*len(spec['errors']),categories=[x.label for x in chart.plots[0].categories])
                records.append(dict(slide=n,object=sh.shape_id,**verify(chart,spec)))
        return records
    if plan["mode"]=="edit":
        from deck import by_id
        for n,(page,slide) in enumerate(zip(plan['pages'],pres.slides),1):
            for op in page.get('edits',[]):
                if not op.get('interval_edits'):continue
                chart=by_id(slide,op['id']).chart
                spec=hint(chart)
                require(spec,"read back uncertainty from native chart and worksheet")
                for edit in op['interval_edits']:
                    require(edit['kind']==spec['error_kind'] and
                            Decimal(str(spec['errors'][edit['index']]))==Decimal(str(edit['new'])),
                            "corrected uncertainty differs from the work order")
                spec.update(series=op['series'],readings=[True]*len(spec['errors']),
                            categories=[x.label for x in chart.plots[0].categories])
                records.append(dict(slide=n,object=op['id'],**verify(chart,spec)))
        return records
    if plan["mode"]!="build":return records
    for n,(page,slide) in enumerate(zip(plan['pages'],pres.slides),1):
        for item in page["items"]:
            if item.get("chart")!="interval":continue
            shapes=[s for s in slide.shapes if s.has_chart and s.name==item["name"]]
            require(len(shapes)==1,"use one unique name for each interval chart")
            shape=shapes[0]
            records.append(dict(slide=n,object=shape.shape_id,**verify(shape.chart,item)))
    return records
