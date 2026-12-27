"""Horizontal boxplots with retained observations. Work on a common numeric scale."""
from decimal import Decimal as D
from records import need

def calculate(values,v):
    if not values:return dict(whisker_low=None,whisker_high=None,outside=0)
    # Compute quartiles on decimal readings to avoid dropping an observation exactly at a fence.
    seq=sorted(D(str(x)) for x in values)
    def q(i):
        j,r=divmod(i*(len(seq)-1),4)
        return (seq[j]*(4-r)+seq[min(j+1,len(seq)-1)]*r)/4
    for i,k in enumerate(("q1","median","q3"),1):v[k]=float(q(i))
    edge=(q(3)-q(1))*D("1.5")
    low,high=q(1)-edge,q(3)+edge
    inner=[x for x in seq if low<=x<=high]
    return dict(whisker_low=float(inner[0]),whisker_high=float(inner[-1]),outside=len(seq)-len(inner))

def segments(z):
    mid,lower,upper,z1,z3=[z[k] for k in ("median","whisker_low","whisker_high","q1","q3")]
    if z["n"]<2:return {}
    # Offsets are print points perpendicular to the numeric axis.
    lines={"middle":([mid]*2,[-2.85,2.85])}
    if z1<z3:lines["quartiles"]=([z1,z1,z3,z3,z1],[-2.85,2.85,2.85,-2.85,-2.85])
    for tag,v,edge in (("lower",lower,z1),("upper",upper,z3)):
        if v==edge:continue
        lines[tag]=([v,edge],[0.,0.])
        lines[tag+" cap"]=([v,v],[-1.65,1.65])
    return lines

def render(p,ax,z,a,ids):
    for role,(xs,shift) in segments(z).items():
        p.line(ax,xs,[a+dy for dy in shift],ids,"box "+role,"#516574",
               1.1 if role=="middle" else .73,zorder=4)

def verify(d,marks,close):
    import json
    key=lambda m:tuple(json.loads(m["source_rows"]))
    pieces=[m for m in marks if m["role"].startswith("box ")]
    med={key(m):float(m["y"]) for m in marks if m["role"]=="median"}
    spec={}
    for row in d.stats:
        if not row["n"]:continue
        ids=tuple(r["row"] for r in d.groups[row["group"]])
        need(ids in med,"Box has no group median")
        for name,(xs,yy) in segments(row).items():
            for k,(x,y) in enumerate(zip(xs,yy)):
                spec[ids,"box "+name,k]=(x,y+med[ids])
    for m in pieces:
        address=(key(m),m["role"],int(m["element"]))
        need(address in spec and m["geometry"]=="line","Unmatched box segment or group")
        x,y=spec.pop(address)
        close(float(m["x"]),x,"Box quartile or whisker")
        close(float(m["y"]),y,"Box alignment")
    need(not spec,"Missing box segment")

def audit(ids,val,r,label,record,zh=False):
    # Alternative interpolation and fence classification from the original integer ranks.
    from fractions import Fraction as F
    values={i:F(str(val(i))) for i in ids}
    seq=sorted(values.values())
    def q(p):
        rank=F(len(seq)-1)*p
        ix=int(rank)
        return seq[ix]+(rank-ix)*(seq[min(len(seq)-1,ix+1)]-seq[ix])
    a,b=q(F(1,4)),q(F(3,4))
    margin=(b-a)*F(3,2)
    inside={i:v for i,v in values.items() if a-margin<=v<=b+margin}
    ends=[min(inside.values()),max(inside.values())]
    need([float(v) for v in ends]==[r["whisker_low"],r["whisker_high"]] and len(values)-len(inside)==r["outside"],
         "Wrong whiskers or outside count")
    focus=[i for i,v in values.items() if v in ends or i not in inside]
    if not zh:
        msg=(f"Linear quartiles. The 1.5 IQR fences include {float(a-margin):.8g} and {float(b+margin):.8g}. "
             f"Whiskers reach {float(ends[0]):.8g} and {float(ends[1]):.8g}. Retained observations beyond the fences, {r['outside']}.")
        return record(label+" · whiskers",msg,ids,focus,whiskers=list(map(float,ends)),outside=r["outside"])
    record(label+" · 箱须",f"四分位数线性插值。两侧界限为 {float(a-margin):.8g} 和 {float(b+margin):.8g}，含端点。"
           f"须延伸至界内最远观测 {float(ends[0]):.8g} 和 {float(ends[1]):.8g}，界外 {r['outside']} 条均保留。",
           ids,focus,whiskers=list(map(float,ends)),outside=r["outside"])

