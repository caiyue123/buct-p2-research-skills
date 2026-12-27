"""Read local tables without type guessing for labels. Keep every selected record."""
import csv, hashlib, json, math, sqlite3, statistics, sys
from itertools import islice
from datetime import date
from decimal import Decimal
from pathlib import Path
from collections import Counter, defaultdict
from contextlib import closing

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def digest(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda:f.read(1<<18), b""):
            h.update(block)
    return h.hexdigest()

def unique(pairs):
    d = dict(pairs)
    if len(d)!=len(pairs):
        repeated=[k for k,v in Counter(k for k,_ in pairs).items() if v>1]
        raise ValueError("Duplicate JSON key(s) "+repr(repeated)+". Keep each key once. table selects a data source, not a CSV output.")
    return d

def read(p):
    return parse_json(p.read_text("utf-8-sig"))

def parse_json(text):
    return json.loads(text,object_pairs_hook=unique,
                      parse_constant=lambda v:need(False,"Non-finite literal "+v))

def write(p,x):
    p.write_text(json.dumps(x,ensure_ascii=False,allow_nan=False,indent=2)+"\n",encoding="utf-8",newline="\n")

def table(p, rows, cols=None):
    cols = cols or list(dict.fromkeys(k for r in rows for k in r))
    with p.open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f,lineterminator="\n")
        w.writerow(cols)
        for r in rows:
            w.writerow([json.dumps(r.get(k),ensure_ascii=False,allow_nan=False) if isinstance(r.get(k),(list,dict))
                        else r.get(k) for k in cols])

def safe(base,name):
    p=(base/name).resolve()
    need(p.is_relative_to(base.resolve()) and p!=base.resolve(), "Use a path under the supplied root")
    return p

def db(p):
    con=sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True)
    con.execute("PRAGMA query_only=1")
    con.execute("PRAGMA trusted_schema=OFF")
    return closing(con)

def sqlname(name):
    return '"'+name.replace('"','""')+'"'

def isdb(p):
    with p.open("rb") as f:
        return f.read(16)==b"SQLite format 3\0"

def describe(fields,rows):
    """Screen candidate field roles. Never alter values or decide which codes are missing."""
    details={}
    for j,name in enumerate(fields[:24]):
        vals=[None if j>=len(r) or r[j] is None else str(r[j]) for r in rows[:5000]]
        codes=Counter(v for v in vals if v is None or v.strip() in ("","NA","N/A"))
        examples=[v for v in vals if v not in codes]
        freq=Counter(examples)
        rec={"null":codes[None],"possible_missing_strings":{k:v for k,v in codes.items() if k is not None},
             "distinct_other":len(freq),"max_count":max(freq.values(),default=0)}
        if 0<len(freq)<=16:rec["counts"]=dict(freq)
        if freq:
            try:
                values=sorted(set(num(t) for t in freq))
                rec["range_if_numeric"]=[values[0],values[-1]]
                if 1<len(values)<=100:
                    rec["min_step"]=min(b-a for a,b in zip(values,values[1:]))
            except (ValueError,OverflowError):pass
        details[name]=rec
    return dict(columns=fields,first=[list(r[:24]) for r in rows[:3]],rows_profiled=min(len(rows),5000),
        truncated=len(rows)>5000 or len(fields)>24,profile=details)

def source(p,s,preview=False):
    suff=p.suffix.lower()
    if isdb(p):
        with db(p) as c:
            names=[t[0] for t in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            if preview and not s:
                return {k:source(p,{"table":k},True) for k in names}
            name=s.get("table",names[0] if len(names)==1 else None)
            need(name in names,"Choose table from "+repr(names))
            need(s.get("order_by") is None,"Sort results using order, not order_by")
            cur=c.execute("SELECT * FROM "+sqlname(name)+(" LIMIT 5001" if preview else ""))
            fields=[x[0] for x in cur.description]
            body=cur.fetchall()
    elif suff==".xlsx":
        import openpyxl
        book=openpyxl.load_workbook(p,read_only=True,data_only=True)
        try:
            if preview and not s:
                return {k:source(p,{"sheet":k},True) for k in book.sheetnames}
            key=s.get("sheet",book.sheetnames[0] if len(book.sheetnames)==1 else None)
            need(key in book.sheetnames,"Choose sheet from "+repr(book.sheetnames))
            it=book[key].values
            fields=list(next(it))
            body=list(islice(it,5001)) if preview else list(it)
        finally: book.close()
    else:
        sep=s.get("sep","\t" if suff==".tsv" else ",")
        with p.open(encoding=s.get("encoding","utf-8-sig"),newline="") as f:
            it=csv.reader(f,delimiter=sep,strict=True)
            fields=next(it,[])
            body=list(islice(it,5001)) if preview else list(it)
    need(fields and all(isinstance(x,str) and x.strip() for x in fields) and len(fields)==len(set(fields)),
         "Missing/duplicate header. Check encoding and separator")
    if preview:
        return describe(fields,body)
    need(body, "Empty input")
    data=[]
    for i,row in enumerate(body,1):
        need(len(row)==len(fields),f"Wrong column count in record {i}")
        need(not any(isinstance(v,bytes) for v in row),"Binary cell. Select text or numeric columns first")
        data.append({k:str(v) if v is not None else None for k,v in zip(fields,row)})
    return data

def fmt(x,d=2):
    if x is None: return "–"
    if x!=0 and (abs(x)<10**(-d) or abs(x)>=1e12): return f"{x:.{max(d,2)}g}"
    t=f"{Decimal(str(x)):.{d}f}"
    return t[1:] if t.startswith("-") and float(t)==0 else t

def median_placement(rows,s):
    """Test the printed median against the raw measurement scale, including co-printed modes."""
    groups=[z for z in rows if z["median"] is not None]
    if not groups:return lambda digits: True
    log=s.get("log",False)
    if log:need(all(z["minimum"]>0 for z in groups),"Log values must be positive")
    project=math.log10 if log else float
    lo=min(project(z["minimum"]) for z in groups)
    hi=max(project(z["maximum"]) for z in groups)
    # A quarter of one percent of the common measurement span, before axis padding.
    # A wholly constant series has no observed span. Keep at least the recorded value.
    margin=(hi-lo)/400
    def fits(digits):
        for z in groups:
            center=z["median"]
            v=float(fmt(center,digits))
            if log and v<=0:return False
            if abs(project(v)-project(center))>margin:return False
            if s.get("modes"):
                for mode in z["modes"]:
                    if ((center>mode)-(center<mode))!=((v>mode)-(v<mode)):return False
        return True
    return fits

def keeps_boundaries(rows,k,s,dec):
    """A printed number must not make a non-perfect relation look perfect,
    an incomplete rate look complete, or an interval appear to touch a reference.
    Allow roundoff from arithmetic on a truly perfect correlation.
    """
    if k in ("matrix","sensitivity","relation"):
        for z in rows:
            # The dedicated sensitivity plot formats its range separately with endpoint().
            for fld in ("r","loo_min","loo_max"):
                v=z.get(fld)
                if v is not None and 1-abs(v)>1e-12 and abs(float(fmt(v,dec)))>=1:return False
    if k=="rate":
        for z in rows:
            if z["n"] and 0<z["hits"]<z["n"] and not 0<float(fmt(z["pct"],dec))<100:return False
    if s.get("reference") is not None and k in ("forest","mean","dist"):
        ref=Decimal(str(s["reference"]))
        for z in rows:
            for fld in ("estimate","low","high","outer_low","outer_high","mean","median"):
                v=z.get(fld)
                if v is None:continue
                if Decimal(str(v)).compare(ref)!=Decimal(fmt(v,dec)).compare(ref):return False
    return True

def display_digits(rows,k,s):
    """Preserve ordered, visibly different groups and nonzero interval lengths when possible."""
    default=s.get("digits",1 if k=="rate" else 3 if k in ("sensitivity","profile") or k=="relation" and not s.get("marginals") else 2)
    if k=="pair" and "digits" not in s and 0<abs(rows[0]["mean"])<1:default=3
    key={"mean":"mean","dist":"median","pair":"mean","rate":"pct","forest":"estimate","relation":"r"}.get(k)
    if k in ("matrix","sensitivity"):
        for dec in range(default,default+1 if "digits" in s else 8):
            if keeps_boundaries(rows,k,s,dec):return dec,False
        return default,True
    if not key:return default,False
    centers=sorted({z[key] for z in rows if z[key] is not None})
    pairs=list(zip(centers,centers[1:])) if k!="forest" else []
    if k=="relation" and s.get("marginals"):
        for field in ("x_median","y_median"):
            medians=sorted({z[field] for z in rows[1:] if z[field] is not None})
            pairs.extend(zip(medians,medians[1:]))
    for z in rows:
        if z.get("low") is not None:pairs.extend([(z["low"],z[key]),(z[key],z["high"])])
    pairs=[(a,b) for a,b in pairs if a<b and not math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-20)]
    def faithful(dec):
        return keeps_boundaries(rows,k,s,dec)
    placement=median_placement(rows,s) if k=="dist" else lambda digits: True
    fallback=None
    for dec in range(default,default+1 if "digits" in s else 8):
        if faithful(dec) and all(float(fmt(a,dec))<float(fmt(b,dec)) for a,b in pairs):
            if placement(dec):return dec,False
            if fallback is None:fallback=dec
    return default if fallback is None else fallback,True

def short(v):
    return format(v,".10g") if isinstance(v,(float,int)) else str(v)

def arr(v):
    return [v] if isinstance(v,str) else list(v)

def sortkey(a):
    try: return (0,float(a),a)
    except ValueError: return (1,0,a)

def num(t):
    try: x=float(t)
    except (TypeError,ValueError): raise ValueError(f"Invalid numeric value {t!r}. Set missing explicitly if justified")
    need(math.isfinite(x),"Non-finite value")
    return x

def criterion(d):
    s=d.s
    if "cutoff" not in s:
        title=str(s.get("ylabel",s.get("y",""))).strip()
        return ((title+"   ·   ") if title else "")+("事件编码 = " if s.get("lang")=="zh" else "Event code = ")+str(s["success"])
    op=s["cutoff"]["op"]
    sign={"<=":"≤",">=":"≥"}.get(op,op)
    return " ".join([s.get("ylabel",s["y"]),sign,str(s["cutoff"]["value"]),s["unit"]]).strip()

def critical95(df):
    """Two-sided 95% t critical value. Check inversion in the smaller tail."""
    from scipy.special import stdtrit,stdtr
    x=float(stdtrit(df,.975))
    need(math.isfinite(x) and x>0,"Undefined t quantile")
    def residual(t):return float(stdtr(df,-t))-.025
    # Some library versions return an inaccurate inverse for selected df.
    # Refine only when needed. Never round coefficients or endpoints to match.
    if abs(residual(x))>5e-16:
        from scipy.optimize import brentq
        x=float(brentq(residual,0.,max(16.,2*x),xtol=2e-15,rtol=1e-15))
    need(abs(residual(x))<5e-14,"Recheck t quantile and degrees of freedom")
    return x

def span(values,method,center=None):
    n=len(values)
    if not n:return dict(n=0,mean=None,low=None,high=None,sd=None)
    m=statistics.mean(values) if center is None else center
    sd=statistics.stdev(values) if n>=2 else None
    h=None
    if n>=2:
        if method=="ci95":
            h=critical95(n-1)*sd/math.sqrt(n)
        elif method=="sd":h=sd
        elif method=="se":h=sd/math.sqrt(n)
    return dict(n=n,mean=m,low=m-h if h is not None else None,high=m+h if h is not None else None,sd=sd)

def distribution(vals):
    import numpy as np
    if not vals:
        return dict(n=0,median=None,q1=None,q3=None,frequency=0,modes=[],minimum=None,maximum=None)
    q1,m,q3=map(float,np.quantile(vals,[.25,.5,.75]))
    counts=Counter(vals)
    f=max(counts.values())
    return dict(n=len(vals),median=m,q1=q1,q3=q3,frequency=f,
                modes=sorted(x for x in counts if counts[x]==f) if f>1 else [],
                minimum=min(vals),maximum=max(vals))

def pair_extent(d):
    """Original marginal ranges on the joint sample, before any ranks or bins."""
    rows=[r for r in d.rows if r["status"]=="used"]
    need(d.kind=="relation" and rows and len(rows)==d.stats[0]["n"],"Recheck complete pairs for axis ranges")
    bounds={"n":len(rows)}
    for key in ("x","y"):
        lo=min(r[key] for r in rows)
        hi=max(r[key] for r in rows)
        bounds[key]=dict(minimum=lo,maximum=hi,at_minimum=sum(r[key]==lo for r in rows),at_maximum=sum(r[key]==hi for r in rows))
    return bounds

def association(rows,method):
    import numpy as np
    xs=[r["x"] for r in rows]
    ys=[r["y"] for r in rows]
    value=None
    if len(set(xs))>1 and len(set(ys))>1:
        if method=="spearman":
            from scipy.stats import rankdata
            xs,ys=rankdata(xs),rankdata(ys)
        # Nonconstant identical vectors have exactly unit correlation.
        value=1. if np.array_equal(xs,ys) else float(np.corrcoef(xs,ys)[0,1])
        need(math.isfinite(value),"Unstable correlation scale")
    return dict(n=len(rows),r=value)

def ordered(actual,requested):
    if requested is None:return sorted(actual,key=sortkey)
    result=list(map(str,requested))
    need(len(set(result))==len(result) and set(actual)<=set(result),
         "Order must include every observed category exactly once. Observed "+repr(list(actual)[:30]))
    return result

# Group labels are never display aliases here. Duplicate values with different keys survive.
class Data:
    def __init__(self,s,root):
        self.s=s
        self.kind=k=s.get("kind","dist")
        need(k in ("dist","mean","pair","relation","trend","forest","matrix","hist","rate","sensitivity","contrast","profile"),"Unknown kind "+str(k))
        self.unit=s.get("unit","单位未注明" if s.get("lang")=="zh" else "unit not reported")
        self.method=s.get("error","ci95" if k=="mean" else "none")
        need(self.method in ("ci95","sd","se","none"),"error must be ci95, sd, se or none")
        if self.method!="none":
            need(k in ("pair","mean","contrast"),"error is only for pair/mean/contrast")
            if self.method in ("ci95","se"):
                need(s.get("independent") is True,"Confirm independent sampling units for SE or t intervals")
        self.corr=s.get("corr","pearson")
        need(self.corr in ("pearson","spearman"),"corr must be pearson or spearman")
        self.labels={str(a):str(b) for a,b in s.get("labels",{}).items()}
        self.p=safe(root,s["input"])
        self.hash=digest(self.p)
        self.raw=source(self.p,s)
        need(digest(self.p)==self.hash,"Input changed while reading")
        key=arr(s.get("key",[]))
        need(key or s.get("row_key") is True,"Set key to a unique column / list, or explicitly use row_key:true for physical row numbers")
        missing={str(x).strip() for x in s.get("missing",["","NA","N/A"])}
        from brief import column_codes,masked
        extra_codes=column_codes(s,self.raw[0])
        def blank(v):return v is None or v.strip() in missing
        need("y" in s or k=="matrix","Choose a y column")
        roles=["y"]
        if k=="profile":
            import profiles
            profiles.validate(s)
            roles=profiles.fields(s)
        if k in ("relation","trend","sensitivity"): roles+=["x"]
        if k=="pair": roles+=["before"] if "before" in s else ["stage","subject"]
        if k=="forest":roles+=["low","high"]+(["outer_low","outer_high"] if "outer_low" in s or "outer_high" in s else [])
        if k=="matrix":
            need(isinstance(s.get("features"),list) and len(s["features"])>=2,"Use at least two features")
            need(len(s["features"])==len(set(s["features"])),"Duplicate features")
            roles=[]
        if k=="rate" and "cutoff" in s:
            spec=s["cutoff"]
            need("success" not in s and "failure" not in s,"Use either cutoff or binary codes")
            need(isinstance(spec,dict) and set(spec)=={"op","value"} and spec["op"] in ("<","<=",">",">="),
                 "Set cutoff with an op (<, <=, > or >=) and a numeric value")
            need(type(spec["value"]) in (float,int) and math.isfinite(spec["value"]) and isinstance(s.get("unit"),str) and s["unit"].strip(),
                 "Give a finite numeric cutoff in the original reported unit")
            from decimal import Decimal
            from operator import le,lt,ge,gt
            threshold=Decimal(str(spec["value"]))
            meets={"<":lt,"<=":le,">":gt,">=":ge}[spec["op"]]
        elif k=="rate":
            need(all(type(s.get(a)) in (str,int,float) and str(s[a]).strip() for a in ("success","failure")) and str(s["success"])!=str(s["failure"]),
                 "Set distinct success/failure codes. Use event_code for the requested numerator and other_code for the other eligible outcome.")
            need(not any(blank(str(s[key])) for key in ("success","failure")),"Outcome codes must be distinct from missing codes")
            need(not any(str(s[key]).strip() in extra_codes.get(s["y"],()) for key in ("success","failure")),
                 "Outcome codes must differ from missing_by for the response")
        if k=="forest":need("group" in s and s.get("interval"),"Supply group and interval definition")
        if k=="pair":need("group" not in s,"Use stage+subject for long pairs, or before+y for wide")
        if k=="matrix":
            need("group" not in s,"Use a separate matrix per group")
            need(len(set(self.name(x) for x in s["features"]))==len(s["features"]),"Display labels merge distinct features")
        if k=="trend":need(self.method=="none","Use precomputed single time-point records")
        need(all(a in s for a in roles),"Required roles "+str(roles))
        from strata import definition
        derived=definition(s,self.raw[0],missing)
        if derived and "group_label" not in s:
            self.s=s=dict(s,group_label="组别" if s.get("lang")=="zh" else "Group")
        cols=key+[s[a] for a in roles]+[s[a] for a in ("group","count","section") if a in s and not (a=="group" and derived)]+s.get("features",[])
        need(all(isinstance(v,str) and v.strip() for v in cols),"Each input field must be an exact, nonempty column name. Use scan to inspect the header.")
        unknown=sorted(set(cols)-self.raw[0].keys())
        if unknown:
            # Quote the header as data. Never assign a field based on a similar spelling.
            fields=list(self.raw[0])
            names=json.dumps(fields[:30],ensure_ascii=False)
            if len(fields)>30 or len(names)>420:names=names[:420]+" ... (scan for the full header)"
            raise ValueError("Unknown column(s) "+json.dumps(unknown,ensure_ascii=False)[:200]+
                ". Actual input columns "+names+". Match key, x, y and group to the dictionary. "+
                "Use display names in xlabel, ylabel or group_label. columns lists output statistics, e.g. group for a grouping field.")
        # An explicit group-free correlation table cannot identify two copies of
        # the same sample. Only collapse a *complete* constant column, never an
        # inferred subset. Repeat the test on every new dataset.
        self.constant_group=None
        requested=s.get("columns")
        if isinstance(requested,dict):requested=list(requested.values())
        if (k=="relation" and isinstance(s.get("group"),str) and isinstance(requested,list)
            and requested and "group" not in requested and not any(field in s for field in
            ("order","labels","marginals","facets","summary_panel","leave_one_out","left_title","right_title","italic_labels"))):
            field=s["group"]
            levels={masked(r,extra_codes)[field] for r in self.raw}
            if len(levels)==1 and not blank(next(iter(levels))):
                self.constant_group=dict(column=field,value=next(iter(levels)))
                self.s=s={a:b for a,b in s.items() if a not in ("group","group_label","group_unit")}
            else:
                need(False,"Grouped correlations require 'group' in columns. For one overall estimate omit group after checking the intended sample and missing group codes.")
        if s.get("density"):
            from occupancy import allowed
            need(allowed(s) and "summary_panel" not in s,
                 "density:true is for one ungrouped linear x,y sample. Check group, summary_panel, facets and log options.")
        self.groups=defaultdict(list)
        self.rows=[]
        self.ids=set()
        seen=set()
        allgroups=set()
        for i,row in enumerate(self.raw,1):
            row=masked(row,extra_codes)
            ident=[row[x] for x in key] or [str(i)]
            need(not any(blank(v) for v in ident),f"Empty key at record {i}")
            uid=json.dumps(ident,ensure_ascii=False,separators=(",",":"))
            need(uid not in seen,f"Repeated key {uid} at record {i}. Resolve the unit or define a composite key")
            seen.add(uid)
            if derived:g,code=derived(row,i)
            else:g=row[s["group"]] if "group" in s else "All"
            r=dict(row=i,key=uid,group=g,status="used")
            if derived:r["group_code"]=code
            self.rows.append(r)
            if blank(g):
                r["status"]="missing group"
                continue
            allgroups.add(g)
            try:
                if k=="matrix":
                    r["vector"]=[None if blank(row[c]) else num(row[c]) for c in s["features"]]
                    if None in r["vector"]:r["status"]="pairwise available"
                for a in roles:
                    v=row[s[a]]
                    if blank(v):r[a]=None
                    elif a in ("subject","stage"):r[a]=v
                    elif a=="x" and s.get("date"):
                        need(len(v)==10 or (len(v)==19 and v[10:] in (" 00:00:00","T00:00:00")),"Expected ISO date without sub-day times")
                        r[a]=date.fromisoformat(v[:10]).toordinal()
                    elif a=="y" and k=="rate" and "cutoff" in s:
                        original=Decimal(v)
                        numeric=num(v)
                        r["measurement"]=numeric if Decimal(str(numeric))==original else v
                        r["y"]=int(meets(original,threshold))
                    elif a=="y" and k=="rate":
                        need(v in (str(s["success"]),str(s["failure"])),"Unexpected outcome code "+v)
                        r[a]=int(v==str(s["success"]))
                    else:r[a]=num(v)
                if k=="forest":
                    for a in ("count","section"):
                        if a in s:r[a]=row[s[a]]
                lacking=[a for a in roles if r[a] is None]
                if lacking:
                    r["status"]="missing "+"+".join(lacking)
                    if not (k=="trend" and r["x"] is not None): continue
                self.groups[g].append(r)
            except ValueError as e: raise ValueError(f"record {i}, key {uid}: {e}") from e
        default=list(s["group"]["levels"].values()) if derived else list(self.groups) if k=="forest" else None
        self.order=ordered(allgroups,s.get("order",default))
        need(self.order,"No usable groups")
        if "highlight" in s:need(set(s["highlight"])<=set(self.order),"Highlight uses original text group IDs")
        if k=="relation" and "group" in s:need(all(self.name(g)!="Pooled" for g in self.order),"Do not alias any group to Pooled")
        need(len(set(self.name(g) for g in self.order))==len(self.order),"Display labels merge distinct groups")
        self.stats=[]
        self.extra={}
        self.summarize()
        need(self.stats,"No analyzable rows")
        import comparisons
        if s.get("leave_one_out"):comparisons.influence(self)
        digits,collision=comparisons.precision(self) if k=="contrast" or s.get("leave_one_out") else display_digits(self.stats,k,s)
        self.s=dict(s,digits=digits)
        self.fixed_digits="digits" in s
        self.extra.update(display_digits=digits,rounding_review=collision)

    def name(self,g):
        return self.labels.get(g,g)

    def summarize(self):
        k,s=self.kind,self.s
        if k=="sensitivity":
            from sensitivity import summarize
            return summarize(self)
        if k=="profile":
            import profiles
            return profiles.describe(self)
        if k=="contrast":
            import comparisons
            return comparisons.contrast(self)
        if k=="pair":return self.paired()
        if k=="matrix":
            # Mirror the same pairwise calculation exactly. Reversing x and y and computing
            # twice can switch the first named variable in captions by one floating-point unit.
            pairs={}
            for i,a in enumerate(s["features"]):
                for j,b in enumerate(s["features"]):
                    if i<=j:
                        both=[dict(x=r["vector"][i],y=r["vector"][j]) for r in self.rows if r["vector"][i] is not None and r["vector"][j] is not None]
                        pairs[i,j]=association(both,self.corr)
                    self.stats.append(dict(feature=a,other=b,**pairs[min(i,j),max(i,j)]))
            return
        if k=="relation" and "group" in s:
            need("Pooled" not in self.order,"Rename group Pooled to distinguish the summary")
            self.stats.append(dict(group="Pooled",**association([r for r in self.rows if r["status"]=="used"],self.corr),
                                   missing=sum(r["status"]!="used" for r in self.rows)))
            if s.get("marginals"):
                for field in ("x","y"):
                    q=distribution([r[field] for r in self.rows if r["status"]=="used"])
                    self.stats[0].update({field+"_"+name:q[name] for name in ("q1","median","q3")})
        if k=="trend":
            scheduled=s.get("schedule",[])
            points=[date.fromisoformat(v).toordinal() if s.get("date") else num(v) for v in scheduled]
            need(len(points)==len(set(points)),"Duplicate planned time")
            recorded={r["x"] for rr in self.groups.values() for r in rr}
            need(not points or recorded<=set(points),"Times outside schedule")
            self.times=sorted(points or recorded)
            need(self.times,"No time points")
        if k=="hist":
            import numpy as np
            ys=[r["y"] for rr in self.groups.values() for r in rr]
            need(ys,"No values")
            self.edges=np.histogram_bin_edges(ys,bins=s.get("bins","auto")).tolist()
            need(all(a<b for a,b in zip(self.edges,self.edges[1:])) and min(ys)>=self.edges[0] and max(ys)<=self.edges[-1],"Bin edges must be increasing and encompass all values")
        totals=Counter(r["group"] for r in self.rows)
        for g in self.order:
            rr=self.groups[g]
            yy=[r["y"] for r in rr if r["y"] is not None]
            if k=="dist":
                st=distribution(yy)
                if s.get("box"):
                    from boxes import calculate
                    st.update(calculate(yy,st))
            elif k=="mean":st=span(yy,self.method)
            elif k=="relation":
                st=association(rr,self.corr)
                if s.get("marginals"):
                    for field in ("x","y"):
                        q=distribution([r[field] for r in rr])
                        st.update({field+"_"+name:q[name] for name in ("q1","median","q3")})
            elif k=="rate":
                n=len(yy)
                st=dict(hits=sum(yy),n=n,total=totals[g],pct=100*sum(yy)/n if n else None)
            elif k=="trend":
                known={r["x"]:r for r in rr}
                need(len(known)==len(rr),f"{g}: duplicate times. Decide how to summarize repeats")
                for t in self.times:
                    r=known.get(t)
                    self.stats.append(dict(group=g,x=date.fromordinal(t).isoformat() if s.get("date") else t,
                                           y=r["y"] if r else None,status=r["status"] if r else "absent"))
                continue
            elif k=="hist":
                counts,_=np.histogram(yy,self.edges)
                for j,n in enumerate(counts):
                    self.stats.append(dict(group=g,left=self.edges[j],right=self.edges[j+1],count=int(n),n=len(yy),
                                           pct=100*int(n)/len(yy) if yy else None))
                continue
            elif k=="forest":
                need(len(rr)==1 and totals[g]==1,f"{g}: one complete estimate per group required")
                z=rr[0]
                need(z["low"]<=z["y"]<=z["high"],"Interval does not contain estimate")
                st=dict(estimate=z["y"],low=z["low"],high=z["high"])
                if "outer_low" in s:
                    need(s.get("outer_interval") and z["outer_low"]<=z["low"]<=z["high"]<=z["outer_high"],"Check outer_interval and nesting")
                    st.update(outer_low=z["outer_low"],outer_high=z["outer_high"])
                if "count" in z:
                    n=num(z["count"])
                    need(n>0 and n.is_integer(),"Invalid count")
                    st["n"]=int(n)
                if "section" in z:st["section"]=z["section"]
                if s.get("reference_column"):
                    from reference import add
                    add(s,st,self.raw[z["row"]-1])
            if k!="forest":st.setdefault("missing",totals[g]-len(yy))
            self.stats.append(dict(group=g,**st))

    def paired(self):
        s=self.s
        self.pairs=[]
        # Average recorded decimals before subtracting. Exact ties must survive unequal repeat counts.
        from fractions import Fraction
        def value(r,field="y"):
            v=Decimal(self.raw[r["row"]-1][s[field]])
            if v==0:return Fraction()
            need(-323<=v.adjusted()<=308,"Paired reading outside representable range")
            return Fraction(v)
        exact=[]
        if "before" in s:
            unpaired=len(self.rows)-len(self.groups["All"])
            for r in self.groups["All"]:
                exact.append(value(r)-value(r,"before"))
                self.pairs.append(dict(subject=r["key"],before=r["before"],after=r["y"],delta=float(exact[-1]),
                                       before_n=1,after_n=1,rows=[r["row"]]))
        else:
            a,b=map(str,s["stages"])
            need(a!=b,"Two distinct stages required")
            units=defaultdict(lambda:defaultdict(list))
            for r in self.rows:
                if r["subject"] is None:continue
                v=units[r["subject"]]
                if r["stage"] is None:continue
                need(r["stage"] in (a,b),f"Unexpected stage at {r['row']}")
                if r["y"] is not None:v[r["stage"]].append(r)
            for ident,v in units.items():
                if not v[a] or not v[b]:
                    for r in v[a]+v[b]:r["status"]="incomplete pair"
                    continue
                need(s.get("technical")=="mean" or len(v[a])==len(v[b])==1,"Confirm technical: mean or resolve repeated measurements")
                x,y=[sum(map(value,v[t]))/len(v[t]) for t in (a,b)]
                exact.append(y-x)
                self.pairs.append(dict(subject=ident,before=float(x),after=float(y),delta=float(exact[-1]),before_n=len(v[a]),after_n=len(v[b]),
                                       rows=[r["row"] for r in v[a]+v[b]]))
            unpaired=len(units)-len(self.pairs)
        need(self.pairs,"No complete pairs")
        vals=[z["delta"] for z in self.pairs]
        summary=span(vals,self.method,float(sum(exact)/len(exact)))
        self.stats=[dict(**summary,incomplete=unpaired,positive=sum(v>0 for v in vals),
                         negative=sum(v<0 for v in vals),zero=sum(v==0 for v in vals),median=statistics.median(vals))]
