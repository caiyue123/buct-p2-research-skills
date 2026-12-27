"""Signed colours, text contrast and two qualitative print checks in linear sRGB."""
import numpy as np
from records import need

# Machado, Oliveira & Fernandes (IEEE TVCG, 2009), final tables at severity 1.
# DOI 10.1109/TVCG.2009.113. Use matrices with linear RGB, not gamma-encoded 8-bit samples.
TRANSFORMS={
    "protan":[[.152286,1.052583,-.204868],[.114503,.786281,.099216],[-.003882,-.048116,1.051998]],
    "deutan":[[.367322,.860646,-.227968],[.280085,.672501,.047413],[-.011820,.042940,.968881]]
}
Y=[.2126,.7152,.0722]
NEUTRAL="#f5f5f2"
OUTSIDE="#d9dddf"

def linear(rgb):
    rgb=np.asarray(rgb,dtype=np.float32)
    return np.where(rgb<=.04045,rgb/12.92,((rgb+.055)/1.055)**2.4)

def srgb(x):
    a=np.clip(x,0,1)
    a=np.where(a<=.0031308,a*12.92,1.055*a**(1/2.4)-.055)
    return np.round(255*a).astype(np.uint8)

def rgb(c):return np.array([int(c[i:i+2],16) for i in (1,3,5)])/255.

def scale(v):
    if v is None:return OUTSIDE
    need(-1.000000001<=v<=1.000000001,"Signed colour scale is limited to correlations")
    f=abs(v)*2
    triple=[NEUTRAL,"#e8ad7c","#8d391c"] if v<0 else [NEUTRAL,"#83bbd3","#10466a"]
    a=0 if f<=1 else 1
    t=f-a
    u=rgb(triple[a])*(1-t)+rgb(triple[a+1])*t
    return "#"+"".join(f"{x:02x}" for x in np.rint(255*u).astype(int))

def contrast(color):
    value=float(linear(rgb(color))@Y)
    dark=(value+.05)/.05
    light=1.05/(value+.05)
    return ("black",dark) if dark>=light else ("white",light)

def render(image,out):
    """Evaluate at the publication proof size. Limit scratch arrays to small row slices."""
    from PIL import Image
    a=np.asarray(image.convert("RGB"))
    for name,transform in dict(gray=Y,**TRANSFORMS).items():
        matrix=np.array(transform,dtype=np.float32).T
        b=np.empty(a.shape[:2] if name=="gray" else a.shape,np.uint8)
        for i in range(0,len(a),80):
            b[i:i+80]=srgb(linear(a[i:i+80].astype(np.float32)/255.)@matrix)
        Image.fromarray(b).save(out/(name+".png"))

def verify(out):
    from PIL import Image
    with Image.open(out/"preview.png") as im:size=im.size
    for name in ("gray","protan","deutan"):
        with Image.open(out/(name+".png")) as im:
            need(im.size==size and min(im.convert("L").getextrema())<185,"Blank or wrong-size accessibility proof")
    return dict(files=["gray.png","protan.png","deutan.png"],space="linear sRGB",reference="Machado et al. 2009, severity 1 for CVD simulations")

def key(p,x,y,width):
    from matplotlib.patches import Rectangle
    n=49
    slots=[]
    height=5.
    step=width/n
    for j in range(n):
        v=(j-(n-1)/2)/((n-1)/2)
        a=x+j*step
        fill=scale(v)
        gap=.035 if j<n-1 else 0
        patch=Rectangle((a/p.w,y/p.h),(step+gap)/p.w,height/p.h,transform=p.fig.transFigure,
                        linewidth=0,facecolor=fill)
        patch.set_gid("swatch-"+str(j))
        p.fig.add_artist(patch)
        slots.append(dict(gid=patch.get_gid(),fill=fill,box=[a,p.h-y-height,a+step+gap,p.h-y],value=v))
    for j,label in zip([0,12,24,36,48],["−1","−0.5","0","+0.5","+1"]):
        p.text(x+(j+.5)*step,y-6.8,label,6.2,ha="center")
    p.d.extra['swatches']=slots

def verify_key(path,extra,svg):
    import math,re
    count=extra.get("occupancy")
    if count:
        from occupancy import key_steps
        colors=key_steps(count["peak"])
        need(colors==[z["fill"] for z in extra["swatches"]],"Count key and shade function disagree")
    for j,z in enumerate(extra["swatches"]):
        if not count:
            need(z["value"]==j/24-1 or abs(z["value"]-(j/24-1))<1.e-12,"Incorrect signed colour scale")
            need(z["fill"]==scale(z["value"]),"Key disagrees with signed colour scale")
        x0,y0,x1,y1=z["box"]
        if svg:
            el=path[z["gid"]].find("{*}path")
            need("fill: "+z["fill"] in el.get("style","").lower(),"SVG colour scale mismatch")
            pairs=re.findall(r"[ML]\s*([-.0-9e+]+)[,\s]+([-.0-9e+]+)",el.get("d"))
            need(len(pairs)==4 and all(math.hypot(float(u)-x,float(v)-y)<.025 for (u,v),(x,y) in
                zip(pairs,[(x0,y1),(x1,y1),(x1,y0),(x0,y0)])),"SVG colour key moved")
        else:
            found=[r for r in path if r.get("fill") and max(abs(v-w) for v,w in zip(r["rect"],z["box"]))<.06]
            need(len(found)==1 and all(abs(v-w)<.005 for v,w in zip(found[0]["fill"],rgb(z["fill"]))),"PDF colour scale mismatch")
    if not count:need(len(extra["swatches"])==49,"Incomplete colour key")
    return len(extra["swatches"])
def cell_table(d):
    """Enumerate cells separately from vertices. Row and column numbers in this table are one-based."""
    rows=[]
    for cell in d.extra["cells"]:
        i,j=cell["row"],cell["col"]
        ids=[r["row"] for r in d.rows if r["vector"][i] is not None and r["vector"][j] is not None]
        rows.append(dict(id=cell["gid"],row=i+1,column=j+1,feature=cell["feature"],other=cell["other"],
                         statistic=d.corr,n=len(ids),r=cell["r"],printed=cell["text"],fill=cell["fill"],
                         ink=cell["text_colour"],contrast=cell["contrast"],bounds_pt=cell["box"],source_rows=ids))
    return rows

