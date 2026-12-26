"""Find exact excerpts or inspect the crop of a PDF page before preparing a slide."""
import argparse,json,re
from pathlib import Path
from deck import load,norm,sha,ensure,extract
from anchors import words

def find(text,phrase,radius):
    """Return original substrings even when a PDF font puts spaces between glyphs."""
    positions=[i for i,c in enumerate(text) if not c.isspace() and c!='\xad']
    raw=''.join(text[i] for i in positions)
    for m in re.finditer(re.escape(norm(phrase)),raw,re.I):
        a=positions[max(0,m.start()-radius)]
        b=positions[min(len(positions)-1,m.end()-1+radius)]+1
        yield ' '.join(text[a:b].split())

def paper(job,doc):
    refs=load(job/'plan.json')['bound_inputs']
    ensure(re.fullmatch(r'paper[1-9]\d*',doc) and doc in refs,'use a paperN from this job')
    file=job/refs[doc]['file']
    ensure(sha(file)==refs[doc]['sha256'],'document changed since init')
    return file

def native(job,terms,page=None,radius=35):
    """List matches, never decide whether a number in another condition should change."""
    from deck import inventory
    from decimal import Decimal
    from evidence import NUM,dec
    plan=load(job/'plan.json')
    ensure(terms and all(norm(q) for q in terms) and 'start' in plan,"use --native with a search term and a starting deck")
    file=job/plan['start']
    ensure(sha(file)==plan['bound_inputs']['start']['sha256'],'starting deck changed since init')
    def hits(text):
        seen=set()
        for q in terms:
            for excerpt in find(text,q,radius):
                if excerpt not in seen:
                    seen.add(excerpt)
                    yield excerpt
    def shapes(s):
        for item in s:
            yield item
            yield from shapes(item.get('children',[]))
    for s in inventory(file)['pages']:
        if page and s['page']!=page:continue
        for v in hits(s['notes']):yield dict(slide=s['page'],notes=v)
        for x in shapes(s['shapes']):
            where=dict(slide=s['page'],id=x['id'])
            for v in hits(x.get('text','')):yield dict(where,text=v)
            for r,row in enumerate(x.get('table',[])):
                for col,cell in enumerate(row):
                    if any(hits(cell)):
                        yield dict(where,cell=[r,col],old=cell,header=x['table'][0][col],row=row[0])
            c=x.get('chart',{})
            for j,(name,vals) in enumerate(c.get('series',[])):
                for k,val in enumerate(vals):
                    if val is None:continue
                    label=c['categories'][k]
                    query=[dec(q.rstrip("%％")) for q in terms if re.fullmatch(NUM+'[%％]?',q)]
                    v=Decimal(str(val))
                    raw=v in query
                    possible=v*100 in query and abs(v)<=1
                    band=x.get('interval_hint')
                    meta=dict(old_pm=band['errors'][k],error_kind=band['error_kind']) if band else {}
                    if raw or possible or (band and dec(meta['old_pm']) in query) or any(hits(label)) or any(hits(name)):
                        yield dict(where,point=[j,k],category=label,series_name=name,old=val,
                                   check_percent_scale=possible and not raw,**meta)

def main(a):
    if a.native:
        for match in native(a.job,a.terms,a.page,a.radius):print(json.dumps(match,ensure_ascii=False))
        print("Inspect condition, worksheet number format and unindexed images or spoken numbers manually.")
        return
    path=paper(a.job,a.doc)
    if a.clip:
        ensure(a.page and a.page>0 and path.suffix.lower()=='.pdf','give --page for this PDF')
        x,y,w,h=a.clip
        try:selected=words(path,a.page,[x,y,x+w,y+h])
        except ValueError:
            if not a.visual:raise ValueError("no usable text: compare the original and rerun with --visual --keep AXIS LEGEND for a bitmap")
            selected=[]
        data=[z.text for z in selected if x<=z.x0 and z.x1<=x+w and y<=z.y0 and z.y1<=y+h]
        print("Words fully inside this region (inspect the original too):", ' '.join(data)[:950])
        if not a.keep:return
        from slide_guard import figure
        obj=dict(kind="paper_figure",file=str(path.resolve()),page=a.page,clip_pt=a.clip,
                 retain=a.keep,figure_id="preview only",condition="preview only",
                 labels_by="visual" if a.visual else "text")
        if a.crop_renderer:obj["crop_renderer"]=a.crop_renderer
        out=a.preview or a.job/f'{a.doc}-p{a.page}-crop.png'
        ensure(out.suffix.lower()==".png" and not out.exists(),"supply --preview with a fresh PNG path")
        out.write_bytes(figure(obj,a.job))
        del obj['file'],obj['condition'],obj['figure_id']
        obj['doc']=a.doc
        print(out,'\nAdd actual figure_id and condition, plus a same-page source.\n',json.dumps(obj,ensure_ascii=False))
        return
    ensure(a.terms and all(norm(term) for term in a.terms) and 0<=a.radius<=300 and a.limit>0,"specify a phrase or a clip")
    pages=load(a.job/(a.doc+'-pages.json'))
    for term in a.terms:
        count=0
        for i,page in enumerate(pages,1):
            if a.page and a.page!=i:continue
            for quote in find(page,term,a.radius):
                print(json.dumps(dict(doc=a.doc,page=i,quote=quote),ensure_ascii=False))
                count+=1
                if count>=a.limit:break
            if count>=a.limit:break
        if not count:print("No exact hit for",term,"— check the original figure or page, including hyphenation.")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('terms',nargs='*')
    p.add_argument('--job',type=Path,default=Path('job'))
    p.add_argument('--doc',default='paper1')
    p.add_argument('--native',action='store_true',help='find an original shape, table cell, category or speaker note')
    p.add_argument('--radius',type=int,default=48)
    p.add_argument('--limit',type=int,default=4)
    p.add_argument('--page',type=int)
    p.add_argument('--clip',type=float,nargs=4,metavar=('X','Y','WIDTH','HEIGHT'))
    p.add_argument('--keep',nargs='+')
    p.add_argument('--visual',action="store_true",help="for bitmap labels; compare against the original manually")
    p.add_argument('--crop-renderer',choices=('poppler','pdfium'))
    p.add_argument('--preview',type=Path)
    main(p.parse_args())
