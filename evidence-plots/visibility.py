"""Optional, simulated print experiment. Usage: python -B visibility.py NEW_DIRECTORY
The skill and two simple strip displays use the same physical scale and circular markers.
PDF paths, not the intended arrays, determine how many observations overlap.
"""
from pathlib import Path
import os,sys,csv,math,random,statistics
from collections import Counter,defaultdict
sys.dont_write_bytecode=True
os.environ.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
from records import write,table,need
from make import run
from proof import verify

EPS=.02  # pt, tolerate vector reader round-off, exclude tangencies
SEED=460
def sample(src):
    src.mkdir()
    sets={
      "A":list(range(21)),
      "B":[4+2*j for j in range(7) for _ in range(7)],
      "C":[round(2+2*j+.16*k,2) for j in range(9) for k in range(-2,3)]}
    rows=[dict(id=f"{group}{i+1}",batch=group,load=x)
          for group,values in sets.items()for i,x in enumerate(values)]
    table(src/'values.csv',rows)
    write(src/'case.json',dict(case_id='illustration',source='Simulated bench readings',input='values.csv',units={'load':'N'}))
    return rows

def read_csv(p):
    with p.open(encoding='utf-8-sig',newline='')as f:return list(csv.DictReader(f))

def circles(pdf):
    try:import pymupdf
    except ImportError:import fitz as pymupdf
    with pymupdf.open(pdf) as doc:
        need(len(doc)==1,"Expected a single page")
        page=doc[0]
        points=[]
        for item in page.get_drawings():
            if not (item["fill"] and abs(item["fill_opacity"]-.94)<.001):continue
            box=item["rect"]
            if not all(seg[0]=="c" for seg in item["items"]) or abs(box.width-box.height)>.005:continue
            points.append(((box.x0+box.x1)/2,(box.y0+box.y1)/2,box.width))
        words=page.get_text("words")
        need(words and all(f[2]!="Type3" and doc.extract_font(f[0])[3]for f in page.get_fonts()),"Check PDF text")
        for x,y,d in points:
            for left,top,right,bottom,*_ in words:
                distance=math.hypot(max(0,left-x,x-right),max(0,top-y,y-bottom))
                need(distance>d/2+.5,"A PDF label is too close to an observation")
        return page.rect.width,points

def compare(actual,target):
    need(len(target)==len(actual),"Wrong observation count in PDF")
    for obs,expected in zip(actual,target):
        need(max(abs(v-u)for v,u in zip(obs,expected))<=EPS,"Read-back mismatch in a circle's position or size")

def overlap(circles,groups):
    """Count each affected observation once. Also retain the number of overlapping pairs."""
    affected=set()
    pairs=0
    for j,(x,y,r) in enumerate(circles):
        for i in range(j):
            # Offset arrays use a separate origin for each group.
            if groups[i]!=groups[j]:continue
            a,b,s=circles[i]
            if math.hypot(x-a,y-b)<.5*(r+s)-EPS:
                pairs+=1
                affected.update((i,j))
    tally=Counter(groups[i] for i in affected)
    return dict(affected=len(affected),pairs=pairs,by_batch={g:tally[g] for g in sorted(set(groups))})

def rows_separate(points,groups):
    # Actual document coordinates. Verify the row bands do not intermingle.
    bands=[]
    for g in sorted(set(groups)):
        ys=[(y-d/2,y+d/2) for (x,y,d),k in zip(points,groups) if k==g]
        bands.append((min(v[0]for v in ys),max(v[1]for v in ys)))
    bands.sort()
    need(all(a[1]<=b[0]+EPS for a,b in zip(bands,bands[1:])),"Overlapping group bands")

def properties(root,original):
    folder=root/'figure'
    marks=[v for v in read_csv(folder/'marks.csv')if v['role']=='observations']
    need(sorted(int(v['source_rows'])for v in marks)==list(range(1,len(original)+1)),"Check membership")
    w,actual=circles(folder/'figure.pdf')
    expected=[tuple(float(m[t])for t in ('page_x','page_y','size_pt'))for m in marks]
    compare(actual,expected)
    groups=[original[int(m['source_rows'])-1]['batch'] for m in marks]
    rows_separate(actual,groups)
    ticks=sorted(set((float(m['tick']),float(m['x'])) for m in read_csv(folder/'axes.csv')
                     if m['role']=='tick' and m['axis']=='x'))
    a,b=ticks[0];c,e=ticks[-1]
    need(c>a and e>b,"Expected horizontal, linear measurements")
    for m,(x,y,d) in zip(marks,actual):
        value=original[int(m['source_rows'])-1]['load']
        need(abs(b+(value-a)*(e-b)/(c-a)-x)<EPS,"Observation moved along the measurement axis")
    per=defaultdict(list)
    for g,(_,y,d) in zip(groups,actual):per[g].append(y)
    mids={g:(min(v)+max(v))/2 for g,v in per.items()}
    diam=statistics.median(q[2]for q in actual)
    need(all(abs(q[2]-diam)<EPS for q in actual),"Expected fixed marker diameter")
    # Give jitter the full vertical packing budget or eight diameters, whichever is greater.
    band=max(8*diam,max(max(v)-min(v)for v in per.values()))
    compact=[(x,y-mids[g],d) for g,(x,y,d)in zip(groups,actual)]
    return w,diam,groups,ticks,actual,compact,band

def draw(path,width,diam,band,groups,ticks,views):
    """Three vertical panels. Re-render exactly the measured centres for the third panel."""
    import matplotlib.pyplot as plt
    from matplotlib import rc_context
    from press import INK,MUTED,COLORS
    line=band+diam+7
    labels=sorted(set(groups))
    stride=len(labels)*line+24
    height=stride*len(views)+37
    need(height<=170*72/25.4,"Check height")
    with rc_context({'font.family':'DejaVu Sans','pdf.fonttype':42,'text.usetex':False}):
        f=plt.figure(figsize=(width/72,height/72),facecolor='white')
        ax=f.add_axes([0,0,1,1],xlim=(0,width),ylim=(height,0))
        ax.axis("off")
        def label(x,y,text,pt=6.5,align="left",bold=False,color=INK):
            ax.text(x,y,text,fontsize=pt,ha=align,va="center",weight="bold" if bold else "normal",color=color)
        def hline(y,start=5,end=width-5):
            ax.plot([start,end],[y,y],lw=.4,color='#b9c7cd',zorder=0)
        claims=[]
        for j,(name,points) in enumerate(views):
            top=j*stride
            label(5,top+10,chr(97+j),8,bold=True)
            label(17,top+10,name,7,bold=True)
            n=overlap(points,groups)['affected']
            label(width-5,top+10,f'{n} of {len(points)} overlap',align='right')
            hline(top+19)
            def row(g):return top+20+(labels.index(g)+.5)*line
            for g in labels:
                label(6,row(g),g,bold=True)
                label(16,row(g),"n = "+str(groups.count(g)),color=MUTED)
            drawn=[(x,row(g)+y,diam)for (x,y,d),g in zip(points,groups)]
            ax.scatter([p[0] for p in drawn],[p[1] for p in drawn],s=diam**2,
                       c=[COLORS[labels.index(g)]for g in groups],marker='o',alpha=.94,linewidths=0)
            claims.extend(drawn)
        y=height-36
        ax.plot([ticks[0][1],ticks[-1][1]],[y,y],color=INK,lw=.5)
        for t,x in ticks:
            ax.plot([x,x],[y,y+2.4],color=INK,lw=.5)
            label(x,y+8,format(t,'g'),6.5,'center')
        label((ticks[0][1]+ticks[-1][1])/2,y+22,'Simulated load (N)',7,'center')
        f.savefig(path/'comparison.pdf',bbox_inches=None,metadata={'CreationDate':None})
        f.savefig(path/'comparison.png',dpi=300,bbox_inches=None)
        plt.close(f)
    page_width,actual=circles(path/'comparison.pdf')
    need(abs(page_width-width)<EPS,"Benchmark changed physical width")
    compare(actual,claims)
    n=len(groups)
    rows_separate(actual,[str(j//n)+g for j,g in enumerate(groups*len(views))])
    tests=[overlap(actual[i:i+n],groups) for i in range(0,len(actual),n)]
    need(tests==[overlap(points,groups)for name,points in views],"PDF overlap differs from the labels")
    return tests

def test(path,src,rows,width):
    path.mkdir()
    job=path/'job.json'
    write(job,dict(input='values.csv',key='id',kind='dist',y='load',ylabel='Load',unit='N',group='batch',
           group_label='Set',case_note='source',design='One simulated reading per trial.',limit='Illustrative only.',
           font='DejaVu Sans',width_mm=width,require_separation=True,dpi=300))
    root=path/'output'
    need(run(job,src,root)==0,"Inspect the figure output")
    need(verify(root,src)['status']=='complete',"Check failed")
    w,diam,groups,ticks,actual,packed,band=properties(root,rows)
    def jitter(seed):
        rng=random.Random(seed)
        return [(x,rng.uniform(-.5,.5)*band,d)for x,y,d in packed]
    plain=[(x,0.,d)for x,y,d in packed]
    trials=[dict(seed=seed,**overlap(jitter(seed),groups))for seed in range(SEED,SEED+200)]
    affected=[v['affected'] for v in trials]
    centre=statistics.median(affected)
    # Illustrate the typical result for each width, resolving distance ties by seed.
    chosen=min(trials,key=lambda t:(abs(t["affected"]-centre),t["seed"]))["seed"]
    views=[('On a line',plain),('Uniform jitter',jitter(chosen)),('Packed dots',packed)]
    tests=draw(path,w,diam,band,groups,ticks,views)
    need(tests[2]==overlap(actual,groups),"The demonstration must preserve the actual plot")
    write(path/'jitter.json',trials)
    return dict(width_mm=width,n=len(groups),diameter_pt=round(diam,3),vertical_budget_pt=round(band,3),
        rendered=dict(zip(('line','jitter','packed'),tests)),simulated_jitter=dict(seeds=[SEED,SEED+199],illustrated=chosen,
        minimum=min(affected),median=centre,maximum=max(affected)))
def main(destination):
    destination.mkdir(parents=True,exist_ok=False)
    src=destination/'input'
    rows=sample(src)
    results=[test(destination/str(width),src,rows,width) for width in (89,183)]
    write(destination/'visibility.json',dict(purpose="Simulated physical overlap test, no reader study.",
          overlap="Count a circle once when its centre distance to another is less than their radii sum minus 0.02 pt.",
          conditions="A spaced, B tied, C close but distinct. Common scale within each width. Jitter changes only vertical position.",
          observations="One comparison PDF per width. Jitter shows the first seed closest to the median. Other seeds are calculations, not independent data.",
          results=results))
    for r in results:print(r['width_mm'],'mm',[(k,z['affected']) for k,z in r['rendered'].items()],r['simulated_jitter'])
if __name__=='__main__':
    if len(sys.argv)!=2:raise SystemExit("python -B visibility.py NEW_DIRECTORY")
    main(Path(sys.argv[1]).resolve())

