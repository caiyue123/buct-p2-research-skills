"""Recognize exact, short decimal and percent formats without changing the source data."""
from decimal import Decimal
from io import BytesIO
from pptx.oxml.ns import qn
import re

def number(value,code='general'):
    """No inferred rounding. A mismatch with the source display is a reason to opt out."""
    if not isinstance(value,(int,float)) or not 0<=value<=99999:return
    if code=='general':
        shown=format(value,'.12g')
        if not re.fullmatch(r'\d{1,5}(?:\.\d{1,4})?',shown) or Decimal(shown)!=Decimal(str(value)):return
        return shown
    if not re.fullmatch(r'0(?:\.0{1,4})?%?',code):return
    percent=code.endswith('%')
    if percent and value>1:return
    d=Decimal(str(value))*(100 if percent else 1)
    places=len(code.rstrip('%').partition('.')[2])
    text=f'{d:.{places}f}'
    if Decimal(text)!=d:return
    return text+('%' if percent else '')

def value_plot(chart):
    root=chart._element
    plot=root.find('./{*}chart/{*}plotArea/{*}barChart')
    if plot is None and len(chart.plots)==1:
        plot=root.find('./{*}chart/{*}plotArea/{*}lineChart')
    return plot

def profile(chart):
    """Resolve a uniform label format and the format that a native table would inherit."""
    bar=value_plot(chart)
    if bar is None:return
    rows=bar.findall(qn('c:ser'))
    if not rows or len(rows)!=len(chart.series):return
    codes=set()
    for index,row in enumerate(rows):
        order=row.find(qn('c:order'))
        if order is None or order.get('val')!=str(index):return
        data=row.find(qn('c:val'))
        if data is None or any(v.get('formatCode') is not None for v in data.iter(qn('c:pt'))):return
        pts=list(data.iter(qn('c:pt')))
        if any(n.get('idx')!=str(j) for j,n in enumerate(pts)):return
        ct=next(data.iter(qn('c:ptCount')),None)
        if ct is None or ct.get('val')!=str(len(pts)):return
        fs=list(data.iter(qn('c:formatCode')))
        if len(fs)>1:return
        codes.add((fs[0].text or '').lower() if fs else 'general')
    if len(codes)!=1:return
    source=codes.pop()
    formats=bar.findall('./{*}dLbls/{*}numFmt')
    if len(formats)>1:return
    fmt=source
    if formats:
        fmt=formats[0].get('formatCode','').lower()
        if formats[0].get('sourceLinked') not in ('0','false') and fmt!=source:return
    vals=[v for s in chart.series for v in s.values]
    if not vals:return
    labels=[number(v,fmt) for v in vals]
    cached=[number(v,source) for v in vals]
    if not all(labels+cached):return
    ordinary=fmt in ('general','0') and source in ('general','0') and all(int(v)==v for v in vals)
    if fmt!=source and not ordinary:
        # Only an explicit fraction-to-percent display may differ from source.
        # The table would lose the suffix. Inside labels keep the original numFmt.
        if source!='general' or not fmt.endswith('%') or not any(0<v<1 for v in vals):return
    return dict(format=fmt,source=source,table_safe=(fmt==source or ordinary) and labels==cached,
                plain=ordinary,
                max_digits=max(map(len,labels)),labels=labels)

def matches_workbook(chart,info,keys_required=False):
    """For new formats, require simple, matching series values and cell formats in the embedded sheet."""
    bar=value_plot(chart)
    if bar is None:return False
    line=bar.tag==qn('c:lineChart')
    if info['plain'] and not line and not keys_required:return True
    wb=None
    try:
        from openpyxl import load_workbook
        from openpyxl.utils import column_index_from_string
        parts=[r for r in chart.part.rels.values() if r.reltype.endswith('/package')]
        if len(parts)!=1 or parts[0].is_external:return False
        blob=parts[0].target_part.blob
        if len(blob)>8*1024*1024:return False
        wb=load_workbook(BytesIO(blob),read_only=True,data_only=False,keep_links=False)
        grid=None
        for row,series in zip(bar.findall(qn('c:ser')),chart.series,strict=True):
            ref=row.findtext('./{*}val/{*}numRef/{*}f','')
            m=re.fullmatch(r"('(?:[^']|'')+'|[\w.]+)!\$?([A-Z]{1,3})\$?(\d+):\$?\2\$?(\d+)",ref)
            if not m:return False
            name,letter,start,end=m.groups()
            if name.startswith("'"):name=name[1:-1].replace("''","'")
            col=column_index_from_string(letter)
            if int(end)>5000 or int(start)<1 or int(end)-int(start)+1!=len(series.values) or col>256:return False
            sheet=wb[name]
            if line or keys_required:
                # The table uses string keys. Match their own workbook coordinates, including row order.
                cat=row.findtext('./{*}cat/{*}strRef/{*}f','')
                key=row.findtext('./{*}tx/{*}strRef/{*}f','')
                loc=re.fullmatch(r"('(?:[^']|'')+'|[\w.]+)!\$?([A-Z]{1,3})\$?(\d+):\$?\2\$?(\d+)",cat)
                tag=re.fullmatch(r"('(?:[^']|'')+'|[\w.]+)!\$?([A-Z]{1,3})\$?(\d+)",key)
                if (not loc or not tag or loc[1]!=m[1] or tag[1]!=m[1] or
                    tag[2]!=letter or int(tag[3])!=int(start)-1 or int(start)<2 or
                    loc[3]!=start or loc[4]!=end or column_index_from_string(loc[2])>=col):return False
                first=column_index_from_string(loc[2])
                current=(name,first,start,end,col)
                if grid and (grid[:4]!=current[:4] or grid[4]+1!=col):return False
                grid=current
                lbl=sheet.cell(int(tag[3]),col)
                if lbl.data_type!='s' or lbl.value!=series.name:return False
                parts=sheet.iter_rows(min_col=first,max_col=first,min_row=int(start),max_row=int(end))
                for (cell,),expected in zip(parts,chart.plots[0].categories,strict=True):
                    if cell.data_type!='s' or cell.value!=expected.label:return False
            selections=sheet.iter_rows(min_row=int(start),max_row=int(end),min_col=col,max_col=col)
            for (cell,),expected in zip(selections,series.values,strict=True):
                if (cell.data_type!='n' or cell.value is None or Decimal(str(cell.value))!=Decimal(str(expected)) or
                    cell.number_format.lower()!=info['source']):return False
        return True
    except Exception:
        # Unsupported workbook, missing reader, stale formula or relationship: retain display controls.
        return False
    finally:
        if wb is not None:wb.close()

def expected(shape,v):
    code=shape.get('plot_number_format')
    if code is None:return format(v,'.12g')
    return number(v,code)
