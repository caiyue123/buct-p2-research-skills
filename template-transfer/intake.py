"""Resolve real work orders & materials before generating any slides."""
from pathlib import Path
import json,re
import deck,theme,slide_guard
from pptx import Presentation

def examine(case):
    root=case.parent
    files=sorted((p for p in root.rglob('*') if p.is_file() and not p.is_symlink()
                  and not p.name.startswith(('~$','.'))),key=lambda p:p.as_posix())
    papers=[p for p in files if p.suffix.lower()=='.pdf']
    decks=[p for p in files if p.suffix.lower()=='.pptx']
    orders=[p for p in files if p.name.lower() in ('slide-workorder.json','workorder.json','material.json')]
    cfg=deck.load(case)
    inputs=[cfg]+[deck.load(p) for p in orders]
    def find(keys):
        results=[]
        def walk(d):
            if not isinstance(d,dict):return
            for k,v in d.items():
                if k in ('output_contract','examples','example','expected_output'):continue
                if k in keys and isinstance(v,(str,int)) and v!='':results.append(v)
                if isinstance(v,dict):walk(v)
        for z in inputs:walk(z)
        return results
    def single(keys):
        vals=list(dict.fromkeys(find(keys)))
        return vals[0] if len(vals)==1 else None
    def number(keys):
        vals=single(keys)
        return int(vals) if str(vals).isdigit() else None
    def candidate(paths,keys,expr):
        hints=find(keys)
        match=[p for p in paths if any(p.name.lower()==Path(t).name.lower() for t in hints if isinstance(t,str))]
        if len(match)==1:return match[0]
        match=[p for p in paths if re.search(expr,p.stem,re.I)]
        if len(match)==1:return match[0]
    target=candidate(decks,('target_template','target_pptx','template_file','template','template_path'),
                     r'target|template|master|模板|母版')
    source=candidate(decks,('starting_deck','start_pptx','source_pptx','input_deck','source_deck'),
                     r'source|original|starting.?deck|start$|原稿|原始|待适配')
    if not target and len(decks)==1 and not source:target=decks[0]
    paper=candidate(papers,('paper','paper_pdf','paper_path','fulltext','source_pdf'),r'paper|full.?text|article|论文')
    if not paper and len(papers)==1:paper=papers[0]
    if not papers:
        texts=[p for p in files if p.suffix.lower() in ('.md','.txt') and p.stem.lower() not in ('readme','task','instructions','workorder')]
        if len(texts)==1:paper=texts[0]
        else:paper=candidate(texts,('paper','text_file'),r'paper|full.?text|article|论文')
    count=number(('slide_count','num_slides','total_slides','required_slides','target_slide_count','exact_slides'))
    seconds=number(('duration_seconds','talk_seconds','total_seconds','presentation_seconds','time_budget_seconds'))
    minutes=number(('duration_minutes','talk_minutes','time_minutes'))
    return dict(template=target,source=source,paper=paper,count=count,seconds=seconds or (minutes*60 if minutes else None),
                audience=single(('audience','target_audience')),orders=orders,decks=decks,
                files=[p.relative_to(root).as_posix() for p in files],mode=single(('mode','task_mode')))
def profiles(path):
    doc=Presentation(path)
    out=[]
    for i,m in enumerate(doc.slide_masters):
        for j,l in enumerate(m.slide_layouts):
            sample=doc.slides.add_slide(l)
            data=theme.profile(l)
            slots=deck.layout_slots(l)
            if slots.get('repeated_indices'):data['repeated_indices']=slots['repeated_indices']
            data.update(master=i,layout=j,name=l.name,part=str(l.part.partname),
                        reserved=slide_guard.protected(sample,doc.slide_width,doc.slide_height))
            out.append(data)
    return out

def checklist(brief,original):
    """Surface bottlenecks before the model spends requests working on individual slides."""
    pages=[]
    if original:
        for pg,b in zip(original['pages'],brief['pages']):
            shapes=[s for s in pg['shapes'] if not s.get('empty_placeholder')]
            text=sum(len(s.get('text','')) for s in shapes)
            table=sum(sum(len(r) for r in s.get('table',[])) for s in shapes)
            figs=sum('chart' in s or 'image' in s or 'children' in s for s in shapes)
            pages.append(dict(slide=pg['page'],characters=text,table_cells=table,visuals=figs,objects=len(shapes),
                              title_chars=len(b['claim']),notes_chars=len(pg['notes']),hidden=pg['hidden'],
                              weight=text+6*table+60*figs+12*len(shapes)))
        return dict(pages=pages,densest=max(pages,key=lambda r:r['weight'])['slide'],
                    longest_title=max(pages,key=lambda r:r['title_chars'])['slide'],
                    most_figures=max(pages,key=lambda r:r['visuals'])['slide'])
    return dict(pages=[],requested_pages=brief['count'])
