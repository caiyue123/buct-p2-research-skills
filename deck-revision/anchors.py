"""Locate one number by the geometry of an original PDF table, independently of its expected value."""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import argparse
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from evidence import NUM, unit_key


@dataclass(frozen=True)
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def x(self):
        return (self.x0+self.x1)/2

    @property
    def y(self):
        return (self.y0+self.y1)/2

    @property
    def height(self):
        return self.y1-self.y0

    def record(self):
        return dict(text=self.text,box=[round(a,2) for a in (self.x0,self.y0,self.x1,self.y1)])


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def bbox_xml(data):
    # Poppler may emit an XML 1.0 control for an unmapped glyph. Preserve its
    # position with a visible marker so e.g. 1<control>2 never becomes 12.
    return ET.fromstring(re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]","\ufffd".encode("utf8"),data))


@lru_cache(maxsize=12)
def _read(path,page,mtime,size):
    # Pass a local, resolved path. Parse only the requested physical page.
    cmd=["pdftotext","-f",str(page),"-l",str(page),"-bbox",str(path),"-"]
    try:
        data=subprocess.run(cmd,timeout=25,check=True,capture_output=True).stdout
        found=bbox_xml(data).findall(".//{*}page")
        require(len(found)==1,"missing physical page")
        return tuple(Word((node.text or "").strip(),*[float(node.attrib[k]) for k in
                   ("xMin","yMin","xMax","yMax")]) for node in found[0].findall(".//{*}word"))
    except (ET.ParseError,subprocess.SubprocessError,OSError,KeyError) as exc:
        raise ValueError("unavailable PDF word boxes: "+type(exc).__name__) from exc


def words(pdf,page,box=None):
    pdf=Path(pdf).resolve()
    require(type(page)==int and page>=1 and pdf.suffix.lower()==".pdf","need PDF and physical page")
    stat=pdf.stat()
    data=_read(pdf,page,stat.st_mtime_ns,stat.st_size)
    if box is not None:
        x0,y0,x1,y1=map(float,box)
        require(x0<x1 and y0<y1,"box uses x0 y0 x1 y1 in PDF points")
        data=[w for w in data if x0<=w.x<=x1 and y0<=w.y<=y1]
    require(data,"empty table region or image-only page")
    return data


def aligned(a,b):
    return abs(a.y-b.y)<=max(1.2,.38*min(a.height,b.height))


def lines(data):
    rows=[]
    for w in sorted(data,key=lambda t:(t.y,t.x)):
        if not rows or not aligned(w,rows[-1][0]):
            rows.append([])
        rows[-1].append(w)
    return [sorted(row,key=lambda t:t.x) for row in rows]


def labels(data,text,strict=False):
    # Adjacent words on one line only. Keep units case-sensitive.
    def norm(s):
        s=re.sub(r"\s+","",s)
        return s if strict else s.casefold()
    target=norm(text)
    require(bool(target),"empty table label")
    for line in lines(data):
        for i,start in enumerate(line):
            phrase=""
            last=start
            for w in line[i:]:
                if w.x0-last.x1>max(w.height,last.height)*.9:
                    break
                phrase+=norm(w.text)
                if not target.startswith(phrase):
                    break
                if phrase==target:
                    yield Word(text,start.x0,start.y0,w.x1,start.y1)
                    break
                last=w


def only(seq,reason):
    found=list(seq)
    require(len(found)==1,f"{reason}: {len(found)} candidates")
    return found[0]


def nearest(seq,target,axis,reason):
    choices=sorted(seq,key=lambda w:abs(getattr(w,axis)-target))
    require(choices,"missing "+reason)
    first=choices[0]
    gap=abs(getattr(first,axis)-target)
    if len(choices)>1:
        separation=min(abs(getattr(first,axis)-getattr(w,axis)) for w in choices[1:])
        require(gap<.48*separation,"ambiguous "+reason)
    return first


def read_cell(data,row,metric,unit,column=None,subrow=None,peers=()):
    """One unique row, optionally a repeated subrow. Numeric cells must be centered under a labeled header."""
    group=only(labels(data,row),"row label")
    line=group
    if subrow:
        subs=[w for w in labels(data,subrow) if w.x>group.x]
        line=nearest(subs,group.y,"y","subrow")
        require(abs(line.y-group.y)<=4*line.height,"subrow too far from row label")
        # Reject a nearby label belonging to another block, including a missing target row.
        require(all(abs(w.x-line.x)<line.height for w in subs),"subrow in several columns")
        if not aligned(group,line):
            require(len(subs)>=2,"unverified span of row label")
    head=[w for w in data if w.y<line.y-.6*line.height and w.x>line.x]
    u=unit_key(unit)
    require(u and metric,"metric and unit required")
    headers=[]
    for name in (metric+"("+u+")",metric+"["+u+"]",metric+"（"+u+"）"):
        headers.extend(labels(head,name,strict=True))
    headers=[w for w in headers if w.x>line.x]
    suffix_only=not headers
    if suffix_only:
        # A bare header is usable only when the selected value bears its own
        # exact printed unit, not one borrowed from the plan or another row.
        headers=[w for w in labels(head,metric,strict=True) if w.x>line.x]
    # A planner may use the same printed field for both column and metric
    # in a one-tier table. Only collapse the duplicate when the field occurs
    # once and the selected data cell itself must carry the complete unit.
    if column==metric and suffix_only and not peers and len(headers)==1:
        column=None
    parent=None
    if column:
        parent=only(labels(head,column),"column group")
        children=[w for w in headers if w.y>parent.y+.4*parent.height]
        header=nearest(children,parent.x,"x","column metric and unit")
        require(abs(header.x-parent.x)<=max(header.x1-header.x0,3*parent.height),
                "metric outside column group")
        for other in peers:
            if other.casefold()==column.casefold():
                continue
            sibling=only((w for w in labels(head,other) if aligned(w,parent)),"peer header")
            require(abs(sibling.x-header.x)>abs(parent.x-header.x)+.25*parent.height,
                    "metric closer to another column")
    else:
        header=only(headers,"metric and unit")
    if not subrow:
        # A centered label may actually span several rows. Adjacent data on an
        # unlabeled row is a reason to ask which condition belongs to this cell.
        for w in data:
            if (header.x0<=w.x<=header.x1 and 0.6*line.height<abs(w.y-line.y)<2.1*line.height
                    and re.fullmatch(NUM+"(?:"+re.escape(u)+")?",w.text)):
                require(any(t.x0<group.x1 and t.x1>group.x0 and aligned(t,w) for t in data),
                        "possible merged row: identify the subrow")
    # A missing cell must not borrow the nearest number from an adjacent column.
    candidates=[w for w in data if aligned(line,w) and header.x0<=w.x<=header.x1]
    cell=only(candidates,"cell under header")
    require(cell.x0>=line.x1-.5,"cell overlaps row label")
    value=cell.text.replace("−","-")
    if suffix_only:
        require(value.endswith(u),"bare metric header requires exact printed unit in the cell")
    if value.endswith(u):
        value=value[:-len(u)]
    require(re.fullmatch(NUM,value),"cell contains text, uncertainty, or footnotes")
    boxes=dict(row=group.record(),metric=header.record(),cell=cell.record())
    if subrow:
        boxes["subrow"]=line.record()
    if column:
        boxes["column"]=parent.record()
    return dict(value=value,unit=u,boxes=boxes)


def paired_columns(pdf,page,box,row,value,baseline):
    """Read two named, unitless columns of the same PDF row, before seeing the expected numbers."""
    data=words(pdf,page,box)
    label=only(labels(data,row),"study row")
    heads=[w for w in data if w.x>label.x1 and w.y<label.y-.6*label.height]
    def heading(parts):
        # Single header, or a symbol with an adjacent, possibly lowered qualifier.
        if isinstance(parts,str):parts=[parts]
        require(isinstance(parts,list) and 1<=len(parts)<=2 and
                all(isinstance(k,str) and k.strip() for k in parts),"specify one header or a symbol and qualifier")
        candidates=list(labels(heads,parts[0],strict=True))
        if len(parts)==2:
            tails=list(labels(heads,parts[1],strict=True))
            candidates=[Word(' '.join(parts),a.x0,min(a.y0,b.y0),b.x1,max(a.y1,b.y1))
                      for a in candidates for b in tails
                      if -.4<=b.x0-a.x1<=.6*a.height and abs(a.y-b.y)<=.6*max(a.height,b.height)]
        return only(candidates,"study header")
    def cell(parts):
        head=heading(parts)
        beneath=[w for w in data if aligned(w,label) and head.x0<=w.x<=head.x1]
        target=only(beneath,"study cell under "+head.text)
        require(target.x0>label.x1 and target.x0<=head.x<=target.x1,"off-centre or split study cell")
        require(not any(w!=target and aligned(w,target) and w.x0<=target.x1+.35*target.height
                        and w.x1>=target.x0-.35*target.height for w in data),"inspect nearby unit, sign or annotation")
        token=target.text.replace("−","-")
        require(re.fullmatch(NUM,token),"only bare dimensionless numbers can be paired")
        return dict(header=head.record(),cell=target.record(),number=token)
    a=cell(value)
    b=cell(baseline)
    require(a["cell"]["box"]!=b["cell"]["box"],"expected two distinct columns")
    return dict(page=page,row=label.record(),value=a,baseline=b)

def locate(pdf,page,**spec):
    data=words(pdf,page,spec.pop("box",None))
    return dict(page=page,**read_cell(data,**spec))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("pdf",type=Path)
    p.add_argument("page",type=int,help="physical PDF page, first is 1")
    p.add_argument("--box",nargs=4,type=float,metavar=("X0","Y0","X1","Y1"),help="points from upper left")
    for k in ("row","subrow","column","metric","unit"):
        p.add_argument("--"+k)
    p.add_argument("--peers",nargs="+",default=[])
    args=vars(p.parse_args())
    try:
        if not any(args[k] for k in ("row","metric","unit")):
            for line in lines(words(args["pdf"],args["page"],args["box"])):
                print(f"y={line[0].y:.1f}","  ".join(f"{w.x:.1f}={w.text}" for w in line))
        else:
            require(all(args[k] for k in ("row","metric","unit")),"provide --row, --metric, --unit")
            print(json.dumps(locate(**args),ensure_ascii=False))
    except (ValueError,OSError) as e:
        p.exit(2,"Review table: "+str(e)+"\n")
