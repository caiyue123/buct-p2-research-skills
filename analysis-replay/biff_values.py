"""Small values-only fallback for trusted BIFF8 worksheets when xlrd is absent.

See MS-CFB and MS-XLS. Accept ordinary v3 FAT, a single Workbook stream, BIFF8 sheet
directories, short in-record shared strings and rectangular worksheets. No formula evaluation.
"""
from __future__ import annotations
from pathlib import Path
from struct import unpack_from,pack,error
import math,re

def require(ok,what):
    if not ok:
        raise ValueError("limited xls reader: "+what+"; use a verified values-only export or xlrd")

def u16(b,p=0):return unpack_from("<H",b,p)[0]
def u32(b,p=0):return unpack_from("<I",b,p)[0]

def workbook_stream(path):
    file=Path(path)
    require(1024<=file.stat().st_size<=7_000_000,"file size")
    data=file.read_bytes()
    require(data[:8]==bytes.fromhex("D0CF11E0A1B11AE1") and len(data)%512==0,"compound document")
    require((u16(data,26),u16(data,28),u16(data,30))==(3,65534,9),"v3 512-byte sectors required")
    require(u32(data,56)==4096 and u32(data,72)==0,"mini-stream threshold or extended allocation table")
    count=u32(data,44)
    require(0<count<=109,"unsupported allocation table")
    ids=unpack_from("<"+"I"*count,data,76)
    size=len(data)//512-1
    def sector(i):
        require(0<=i<size,"sector outside file")
        return data[512*(i+1):512*(i+2)]
    table=b"".join(sector(i) for i in ids)
    require(len(set(ids))==count and len(table)>=4*size and all(u32(table,i*4)==0xFFFFFFFD for i in ids),"allocation sectors")
    used=set(ids)
    def chain(i):
        parts=[]
        while i!=0xFFFFFFFE:
            require(i<size and i not in used,"invalid or shared sector chain")
            used.add(i)
            parts.append(sector(i))
            i=u32(table,i*4)
        return b"".join(parts)
    entries=chain(u32(data,48))
    books=[]
    require(len(entries)>=128 and entries[66]==5,"root directory required")
    for pos in range(0,len(entries),128):
        record=entries[pos:pos+128];kind=record[66]
        if kind==0 or pos==0:continue
        require(kind==2,"nested storage unsupported")
        length=u16(record,64)
        require(2<=length<=64 and length%2==0 and record[length-2:length]==b"\0\0","directory name")
        name=record[:length-2].decode("utf-16le")
        if name=="Workbook":books.append((u32(record,116),u32(record,120)))
    require(len(books)==1 and books[0][1]>=4096,"single regular Workbook stream required")
    start,length=books[0]
    stream=chain(start)
    require(length<=len(stream)<length+512,"workbook stream length")
    return stream[:length]

def chunks(stream,start,kind):
    require(u16(stream,start)==0x809 and u16(stream,start+2)>=4 and u16(stream,start+4)==0x600 and
            u16(stream,start+6)==kind,"expected BIFF8 substream")
    pos=start
    while pos<len(stream):
        typ,n=unpack_from("<HH",stream,pos)
        require(n<=8224 and pos+4+n<=len(stream) and (typ!=0x809 or pos==start),"record length or nested substream")
        require(typ!=47,"encrypted workbook unsupported")
        if typ==10:
            require(n==0,"invalid EOF")
            return
        yield typ,stream[pos+4:pos+4+n]
        pos+=4+n
    require(False,"missing end of stream")

def string(b,pos=0,short=False):
    n=b[pos] if short else u16(b,pos)
    pos+=1 if short else 2
    flags=b[pos];pos+=1
    require(not flags&~13 and (not short or flags<=1),"string flags")
    rich=extra=0
    if flags&8:rich=u16(b,pos);pos+=2
    if flags&4:extra=u32(b,pos);pos+=4
    stop=pos+n*(1+(flags&1))
    end=stop+4*rich+extra
    require(end<=len(b),"continued or incomplete string")
    return b[pos:stop].decode("utf-16le" if flags&1 else "latin-1"),end

def number(bits):
    if bits&2:
        value=(bits-2**32 if bits>=2**31 else bits)>>2
    else:
        value=unpack_from("<d",pack("<II",0,bits&0xFFFFFFFC))[0]
    return value/100 if bits&1 else value

def read_tables(path):
    """Return {(sheet title): rows}. Unknown cell types and unsupported numeric formats are refused."""
    try:return _tables(workbook_stream(path))
    except (error,IndexError,UnicodeError) as e:
        raise ValueError("incomplete or unsupported xls record; use xlrd or a verified export") from e

def _tables(blob):
    directory={};shared=[];formats={};styles=[]
    for typ,body in chunks(blob,0,5):
        if typ==0x85:
            require(body[5]==0 and body[4]==0 and len(directory)<32,"only visible worksheets supported")
            name,end=string(body,6,True)
            require(name.strip() and name not in directory and end==len(body),"invalid sheet name")
            directory[name]=u32(body)
        elif typ==0xFC:
            n=u32(body,4);offset=8
            require(not shared and n<=3000 and n<=u32(body),"shared string table")
            for _ in range(n):
                value,offset=string(body,offset);shared.append(value)
            require(offset==len(body),"shared strings span multiple records")
        elif typ==0x41E:
            code=u16(body)
            formats[code],end=string(body,2)
            require(end==len(body),"number format")
        elif typ==0xE0:
            styles.append(u16(body,2))
    require(directory and len(set(directory.values()))==len(directory),"sheet directory")
    def numeric(style,x):
        key=styles[style]
        fmt=formats.get(key,"")
        require((key in (0,1,2,3,4,11,48) and not fmt) or fmt.lower()=="general" or
                re.fullmatch(r"[#0,]+(?:\.[0#]+)?(?:_ )?",fmt),"date or nonstandard numeric format")
        require(math.isfinite(x),"invalid numeric value")
        return int(x) if int(x)==x else x
    out={};budget=350000
    for sheet,start in directory.items():
        cells={};limits=None
        def put(r,c,value):
            require(limits is not None and r<limits[0] and c<limits[1] and (r,c) not in cells,"cell position")
            cells[r,c]=value
        for typ,b in chunks(blob,start,16):
            if typ==0x200:
                require(len(b)==14 and limits is None,"worksheet dimensions")
                nr,nc=u32(b,4),u16(b,10)
                require(nr<=65536 and nc<=256 and nr*nc<=budget,"large worksheet")
                budget-=nr*nc
                limits=(nr,nc)
            elif typ in (0x203,0x27E,0xFD,0x205,0x204):
                r,c,index=unpack_from("<HHH",b)
                if typ==0x203:
                    require(len(b)==14,"floating point cell")
                    v=numeric(index,unpack_from("<d",b,6)[0])
                elif typ==0x27E:
                    require(len(b)==10,"compact number")
                    v=numeric(index,number(u32(b,6)))
                elif typ==0xFD:
                    require(len(b)==10,"shared cell")
                    v=shared[u32(b,6)]
                elif typ==0x205:
                    require(len(b)==8 and b[7]==0 and b[6]<=1,"error cell")
                    v=bool(b[6])
                else:
                    v,end=string(b,6)
                    require(end==len(b),"label")
                put(r,c,v)
            elif typ==0xBD:
                r,first=unpack_from("<HH",b)
                n=u16(b,len(b)-2)-first+1
                require(0<n<=256 and len(b)==6+6*n,"compact cell run")
                for j in range(n):
                    offset=4+6*j
                    put(r,first+j,numeric(u16(b,offset),number(u32(b,offset+2))))
            elif typ in (0x6,0x206,0x406,0x4BC,0x221,0x207):require(False,"formula cell or array")
            elif typ not in _SHEET_METADATA:require(False,"unsupported worksheet record "+hex(typ))
        require(limits is not None,"absent dimensions")
        height,width=limits
        used=(1+max((r for r,c in cells),default=-1),1+max((c for r,c in cells),default=-1))
        require(used==limits,"ambiguous empty margins")
        out[sheet]=[[cells.get((i,j)) for j in range(width)] for i in range(height)]
    return out

# BOF, calculation settings, print layout, row/column and view records, explicit blank cells.
_SHEET_METADATA={
    0x809,0x20B,0xD,0xC,0xF,0x11,0x10,0x5F,0x2A,0x2B,0x82,0x80,0x225,0x81,0x14,0x15,0x83,0x84,
    0x4D,0xA1,0x55,0x7D,0x208,0xD7,0xEC,0x23E,0x1D,0x99,0xEF,0x201,0xBE,0x12,0xDD,0x19,0x63,0x13,
    0x26,0x27,0x28,0x29,0x1B,0x1A,0xA0,0x41
}
