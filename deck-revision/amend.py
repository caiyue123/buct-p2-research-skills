"""Conservative corrections of a source-linked symmetric interval from this workflow."""
from io import BytesIO
from decimal import Decimal
from hashlib import sha256
import re
from openpyxl import load_workbook
from intervals import C,verify,cache_labels,expression
from revision import _only,_cache,require,rewrite_book,chart_bindings

def correct(chart,op,bindings):
    """Check every part of the old interval before applying only the authorized coordinates."""
    require(len(bindings)==len(op["series"])==1,"expected one native interval series")
    part=chart.part.chart_workbook.xlsx_part
    name,path,addresses,centre_nodes=bindings[0]
    title,old=op["before"]["series"][0]
    n=len(old)
    require(addresses==[f"B{i+2}" for i in range(n)] and path=="xl/worksheets/sheet1.xml" and
            title==op['series'][0][0]==chart.series[0].name and list(chart.series[0].values)==old,
            "wrong native interval sheet or series")
    new=op["series"][0][1]
    edits={e['index']:e for e in op['interval_edits']}
    require(len(edits)==len(op['interval_edits']) and all(0<=i<n for i in edits)
            and len(new)==n and {i for i in range(n) if new[i]!=old[i]}<=set(edits),"check assigned points")
    wb=load_workbook(BytesIO(part.blob),keep_links=False)
    try:
        sheet=wb.active
        require(len(wb.worksheets)==1 and sheet.title==name and sheet.max_column in (3,4)
                and sheet.max_row==n+1,"custom uncertainty edit needs the original native data area")
        kind=sheet['C1'].value
        errs=[sheet[f'C{j+2}'].value for j in range(n)]
        labels=[]
        for j in range(n):
            i=j+2
            if sheet.max_column==4:
                rec=dict(group=sheet[f'D{i}'].value,mean_format=sheet[f'B{i}'].number_format,
                         error_format=sheet[f'C{i}'].number_format,label=op['categories'][j])
                require(sheet[f'A{i}'].value==expression(i,rec) and
                        all(re.fullmatch(r'0(?:\.0{1,8})?',rec[k]) for k in ('mean_format','error_format')),
                        "foreign formula or format in category label")
                labels.append(rec)
            else:require(sheet[f'A{i}'].data_type!='f',"formula-driven categories need a matching adapter")
    finally:wb.close()
    expected=dict(readings=["original"]*n,series=[[title,old]],categories=op['categories'],errors=errs,
                  error_kind=kind,annotation_rows=labels)
    verify(chart,expected)
    node=chart.series[0]._element
    bar=_only(node,'errBars')
    bars=[_cache(_only(_only(bar,side),'numRef'),n,True) for side in ('plus','minus')]
    cats=_cache(_only(_only(node,'cat'),'strRef'),n,False)
    y=chart.value_axis
    changes=[]
    patches={}
    staged=[]
    updated=list(errs)
    for j,e in edits.items():
        a,b=old[j],new[j]
        err=float(e["new"])
        require(Decimal(str(errs[j]))==Decimal(str(e["old"])) and e["kind"]==kind and
                Decimal(str(err))==Decimal(str(e["new"])) and 0<=err<float("inf") and
                (a!=b or err!=errs[j]),"wrong previous uncertainty, type or unchanged interval")
        require(y.has_title and y.axis_title.text_frame.text==title+" ("+e["unit"]+")","interval unit or axis mismatch")
        require((y.minimum_scale is None or y.minimum_scale<=b-err) and
                (y.maximum_scale is None or y.maximum_scale>=b+err),"new interval would be clipped")
        i=j+2
        if a!=b:
            patches[addresses[j]]=(a,b)
            staged.append((centre_nodes[j],str(b)))
        if err!=errs[j]:
            patches[f'C{i}']=(errs[j],err)
            for side in bars:staged.append((side[j],str(err)))
        updated[j]=err
        label=op["categories"][j]
        if labels:
            r=labels[j]
            def show(value,fmt):
                shown=format(Decimal(str(value)),f".{fmt.count('0')-1}f")
                require(Decimal(shown)==Decimal(str(value)),"correction requires more displayed precision")
                return shown
            label=r["group"]+"\n"+show(b,r["mean_format"])+"±"+show(err,r["error_format"])
            r['label']=label
            staged.append((cats[j],label))
        changes.append(dict(series=title,category=op["categories"][j],updated_label=label,
            sheet=name,cell=addresses[j],old=a,new=b,old_pm=errs[j],new_pm=err,kind=kind,
            error_cell=f'C{i}',reading=e['reading'],visible_label=False))
    require(any(updated),"all intervals would disappear")
    content=rewrite_book(part.blob,{path:patches})
    if labels:content=cache_labels(content,labels)
    old_blob=part.blob
    rollback=[(node,node.text) for node,value in staged]
    try:
        part.blob=content
        for target,value in staged:target.text=value
        chart_bindings(chart)
        expected.update(series=[[title,new]],categories=[x.label for x in chart.plots[0].categories],errors=updated)
        verify(chart,expected)
    except BaseException:
        part.blob=old_blob
        for target,value in rollback:target.text=value
        raise
    return dict(points=changes,xlsx_sha256=sha256(content).hexdigest())
