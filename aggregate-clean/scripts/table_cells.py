"""Optional offline adapters for published tables. Standard library, Python 3.9+."""
from decimal import Decimal, localcontext
import re


def tag(node):
    return node.tag.rsplit("}",1)[-1]


def lines(cell):
    """Read visible text while retaining all explicit breaks, including empty segments."""
    out=[""]
    def visit(node):
        out[-1]+=node.text or ""
        for child in node:
            if tag(child) in ("br","break"):
                if len(child) or (child.text or "").strip():
                    raise ValueError("unexpected content inside break")
                out.append("")
            else:
                visit(child)
            out[-1]+=child.tail or ""
    visit(cell)
    return [" ".join(x.split()) for x in out]


def header_paths(thead,expected=None):
    """List of full column paths. Parent spans are checked against the first row width."""
    rows=list(thead)
    if not rows or any(tag(r)!="tr" for r in rows):
        raise ValueError("header rows required")
    def span(cell,name):
        n=int(cell.get(name,"1"))
        if not 1<=n<=10000:raise ValueError("unsupported span")
        return n
    width=sum(span(x,"colspan") for x in rows[0])
    if not width or width*len(rows)>1000000:raise ValueError("invalid header dimensions")
    grid=[[None]*width for _ in rows]
    for i,row in enumerate(rows):
        j=0
        for cell in row:
            if tag(cell) not in ("th","td"):raise ValueError("unexpected header element")
            while j<width and grid[i][j] is not None:j+=1
            end_i=i+span(cell,"rowspan")
            end_j=j+span(cell,"colspan")
            if end_i>len(rows) or end_j>width:raise ValueError("header span overflow")
            label=" ".join(" ".join(lines(cell)).split())
            for y in range(i,end_i):
                for x in range(j,end_j):
                    if grid[y][x] is not None:raise ValueError("overlapping header spans")
                    grid[y][x]=(i,label)
            j=end_j
        if None in grid[i]:raise ValueError("incomplete header")
    paths=[[row[j][1] for i,row in enumerate(grid) if row[j][0]==i] for j in range(width)]
    if expected is not None and paths!=expected:
        raise ValueError("header changed, review column meaning and units")
    return paths


def align(labels,parts,*,same_axis=False):
    """Return a label per fragment only when dimensions match and their meaning is verified."""
    if not parts or not labels:raise ValueError("supply the physical blank as one empty line")
    if same_axis and len(labels)==len(parts) and all(labels):
        return list(labels),"aligned"
    return [None]*len(parts),"shared_or_unresolved"


_decimal=r"[+−-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
_term=r"([<>]=?|[≤≥])?\s*("+_decimal+r"|LOD|LOQ)"
_exp=re.compile(r"("+_decimal+r")(?:[Ee]([+−-]?[0-9]{1,3})|\s*×\s*10(?:\s*\^\s*([+−-]?[0-9]{1,3})|([⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]{1,3})))")
_superscript=str.maketrans("⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹","+-0123456789")


def decimal_token(token):
    """Expand unambiguous decimal or scientific text, without floating point or NFKC."""
    s=token.strip()
    if re.fullmatch(_decimal,s):
        return s.replace("−","-")
    m=_exp.fullmatch(s)
    if not m or len(m[1])>501:return None
    exponent=(m[2] or m[3] or m[4]).translate(_superscript).replace("−","-")
    d=Decimal(m[1].replace("−","-")+"e"+exponent)
    if abs(d.as_tuple().exponent)>1000 or len(d.as_tuple().digits)>500:return None
    return format(d,"f")


def regression(text, role, *, stars=()):
    """Call only after verifying the row, column and note. Return fields, state, issues."""
    if role not in ("coefficient","parenthesized_se","parenthesized_t","interval","p_value","count"):
        raise ValueError("unknown regression role")
    s=text.strip()
    if not s:return {},"blank",[]
    if role=="interval":
        m=re.fullmatch(r"\[\s*([^,\[\]]*)\s*,\s*([^,\[\]]*)\s*\]",s)
        if not m:return {},"review",["unrecognized_interval"]
        fields={}
        issues=[]
        for key,t in zip(("lower","upper"),m.groups()):
            n=decimal_token(t)
            if n is None:issues.append(key+"_unreadable")
            else:fields[key]=n
        if not issues and Decimal(fields["lower"])>Decimal(fields["upper"]):
            issues.append("interval_reversed")
        return fields,"review" if issues else "interval",issues
    fields={}
    issues=[]
    if role=="coefficient":
        match=re.search(r"(\*+)$",s)
        if match:
            mark=match[1]
            fields["stars"]=mark
            s=s[:match.start()].strip()
            if isinstance(stars,str):raise ValueError("supply a collection of exact star tokens")
            if mark not in stars:issues.append("undefined_stars")
    elif role.startswith("parenthesized_"):
        m=re.fullmatch(r"\(([^()]+)\)",s)
        if not m:return {},"review",["missing_parentheses"]
        s=m[1].strip()
    values,kind,flags=parse(s,"se" if role=="parenthesized_se" else "scalar")
    if kind=="bound" and role=="p_value":
        if Decimal(0)<=Decimal(values["bound"])<=1:return values,"bound",[]
        return {},"review",["invalid_p_bound"]
    if kind!="scalar":return fields,"review",issues+(flags or ["not_a_point"])
    num=Decimal(values["value"])
    if role=="count" and (num<0 or num!=num.to_integral_value()):return {},"review",["invalid_count"]
    if role=="p_value" and not 0<=num<=1:return {},"review",["invalid_p_value"]
    fields.update(values)
    return fields,"review" if issues else "scalar",issues


def parse(text,kind,*,codes=None):
    """Parse one annotation-free fragment. Return only supported slots, status and issues.

    Do not infer the kind from its magnitude or transfer a threshold to an observed value.
    The caller provides a verified codebook, metadata, units and scope, and keeps the raw text.
    """
    if kind not in {"scalar","sd","se","range","limits","mean_sd","mean_se","unspecified_pair"}:
        raise ValueError("unknown statistic")
    x=text.strip()
    if not x:return {},"blank",[]
    if x in (codes or {}):return {},codes[x],[]
    def clean(s):return s.replace("−","-")
    if kind=="limits":
        m=re.fullmatch(r"("+_decimal+r")?\s*(?:\(\s*("+_decimal+r")\s*\))?",x)
        issue=[]
        if m:
            d={k:clean(v) for k,v in zip(("loq","lod"),m.groups()) if v}
        else:
            # Keep an intact side only when the parentheses and field roles are unambiguous.
            parts=re.fullmatch(r"([^()]*)\(([^()]*)\)",x)
            if not parts:return {},"review",["unrecognized_limits"]
            d={}
            for k,token in zip(("loq","lod"),parts.groups()):
                token=token.strip()
                if re.fullmatch(_decimal,token):d[k]=clean(token)
                elif token or k=="lod":issue.append(k+"_unreadable")
        if any(Decimal(v)<0 for v in d.values()):issue.append("negative_limit")
        if len(d)==2 and Decimal(d["lod"])>Decimal(d["loq"]):issue.append("limits_reversed")
        return d,"review" if issue else "limits",issue
    if kind in {"mean_sd","mean_se","unspecified_pair"}:
        pieces=x.split("±")
        if len(pieces)>2:return {},"review",["ambiguous_pair"]
        right={"mean_sd":"sd","mean_se":"se","unspecified_pair":"other"}[kind]
        d={}
        issue=[]
        for name,s in zip(("value",right),pieces+[""]):
            s=clean(s.strip())
            n=decimal_token(s)
            if n is None:issue.append(name+"_unreadable" if s else name+"_missing")
            elif name in ("sd","se") and Decimal(n)<0:issue.append(name+"_negative")
            else:d[name]=n
        if right=="other":issue.append("dispersion_undefined")
        return d,"review" if issue else kind,issue
    if kind in ("scalar","sd","se"):
        match=re.match(r"([<>]=?|[≤≥])\s*",x)
        op=match[1] if match else ""
        v=x[match.end():] if match else x
        if op and v in ("LOD","LOQ"):return {"operator":op+v},"symbolic_bound",[]
        n=decimal_token(v)
        if n is not None:
            if kind in ("sd","se") and Decimal(n)<0:return {},"review",[kind+"_negative"]
            if op:return {"operator":op,"bound":n},"bound",[]
            return {"value":n},"scalar",[]
        return {},"review",["unrecognized_scalar"]
    m=re.fullmatch(_term+r"\s*(?:–|—|-)\s*"+_term,x)
    d={}
    issue=[]
    if m:
        endpoints=[m.groups()[:2],m.groups()[2:]]
    else:
        # Never interpret an isolated minus or an exponent as a separator.
        pieces=re.split(r"[–—]|\s+-\s+|(?<=\?)-(?=[0-9])|(?<=[0-9])-(?=\?)",x)
        if len(pieces)!=2:return {},"review",["unrecognized_range"]
        endpoints=[]
        for s in pieces:
            item=re.fullmatch(_term,s.strip())
            endpoints.append(item.groups() if item else None)
    for key,endpoint in zip(("lower","upper"),endpoints):
        if endpoint is None:
            issue.append(key+"_unreadable")
            continue
        op,v=endpoint
        if v in ("LOD","LOQ"):
            if not op:issue.append(key+"_symbol_without_operator")
            d[key+"_operator"]=(op or "")+v
        else:
            if op:d[key+"_operator"]=op
            d[key]=clean(v)
    if set(d)=={"lower","upper"} and Decimal(d["lower"])>Decimal(d["upper"]):
        issue.append("range_reversed")
    return d,"review" if issue else ("bounded_range" if any(k.endswith("_operator") for k in d) else "range"),issue


def printed_power(cell):
    """Find exactly one literal ×10 immediately followed by a superscript exponent.

    Requires a JATS/HTML element whose full label, dimension, and columns were
    independently checked. Additional unit exponents do not change the multiplier.
    """
    found=[]
    for parent in cell.iter():
        left=parent.text or ""
        for child in parent:
            if tag(child)=="sup" and re.search(r"×\s*10\s*$",left):
                exp="".join(child.itertext()).strip().replace("−","-")
                if not re.fullmatch(r"[+-]?[0-9]{1,3}",exp):
                    raise ValueError("invalid power of ten in header")
                found.append(int(exp))
            left=child.tail or ""
    if len(found)!=1 or len(re.findall(r"×\s*10","".join(cell.itertext())))!=1:
        raise ValueError("missing or ambiguous power of ten in header")
    return found[0]


def scientific_cell(cell):
    """Convert an entire unannotated XML point, retaining an explicit superscript.

    The raw cell and its header belong in the caller's audit log.
    """
    children=list(cell)
    if not children:
        return decimal_token(cell.text or "")
    if (len(children)!=1 or tag(children[0])!="sup" or len(children[0])
            or (children[0].tail or "").strip()):
        return None
    m=re.fullmatch(r"\s*("+_decimal+r")\s*×\s*10\s*",cell.text or "")
    if not m:return None
    try:power=printed_power(cell)
    except ValueError:return None
    return decimal_token(m[1]+"e"+str(power))


def header_scale(unit, factors):
    """Look up an explicit mass/scale-only header mapping, never default to identity."""
    if not isinstance(unit,str) or not unit.strip() or unit not in factors:
        raise ValueError(f"unverified header unit: {unit!r}")
    scale=str(factors[unit])
    if not re.fullmatch(r"[+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?",scale) or Decimal(scale)<=0:
        raise ValueError(f"invalid header factor: {scale!r}")
    return Decimal(scale)


def compare_claim(kind, claim, state, *, value="", statistic="", claim_statistic="",
                  unit="", claim_unit="", tolerance="0"):
    """Compare already matched evidence. Return (verdict, reason). No inference from blanks.

    Detection requires two independently supported detection states. Numeric comparisons
    require canonical point statistics, units and decimal strings after conversion.
    """
    if kind=="detection":
        known=("detected","not_detected")
        if state not in known or claim not in known:
            return "unresolved","undetermined_detection"
        return ("consistent","same_detection") if state==claim else ("conflict","opposite_detection")
    if kind!="number":
        raise ValueError("unknown comparison kind")
    if state!="number":
        return "unresolved","unavailable_measurement"
    if not isinstance(statistic,str) or not statistic.strip() or statistic!=claim_statistic:
        return "unresolved","incomparable_statistic"
    if not isinstance(unit,str) or not unit.strip() or unit!=claim_unit:
        return "unresolved","incomparable_unit"
    def point(x):
        if isinstance(x,str) and len(x)<=3000 and re.fullmatch(_decimal,x):
            return Decimal(x.replace("−","-"))
        return None
    a,b,delta=map(point,(claim,value,tolerance))
    if delta is None or delta<0:
        raise ValueError("tolerance must be a nonnegative decimal string")
    if a is None or b is None:
        return "unresolved","unreadable_point"
    if statistic.lower() in ("sd","se") and min(a,b)<0:
        return "unresolved","invalid_dispersion"
    with localcontext() as ctx:
        ctx.prec=2*max(len(claim),len(value))+2
        return (("consistent","within_tolerance") if abs(a-b)<=delta
                else ("conflict","outside_tolerance"))
