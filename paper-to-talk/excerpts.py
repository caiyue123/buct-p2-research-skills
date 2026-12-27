"""Move an authoring script without treating local PDF line numbers as stable.
Every selection is rechecked in its original physical page of the unchanged paper.
No approximate matches or fallback to a nearby page. No copy of the full article.
"""
from pathlib import Path
import re
from deck import norm,load,save,ensure

def address(i,a,b):
    return f'{i}.{a}' + (f'-{b}' if a!=b else '')

def key(s):
    m=re.fullmatch(r'([1-9]\d*)\.([1-9]\d*)(?:-([1-9]\d*))?',s)
    ensure(m,'invalid locator '+s)
    i,a,b=map(int,(m[1],m[2],m[3] or m[2]))
    ensure(a<=b,'reversed locator '+s)
    return i,address(i,a,b)

class Selection:
    def __init__(self,book,stored):
        self.src=Path(stored) if stored is not None else None
        self.used={}
        self.saved_frames={}
        self.frames={}
        if self.src is not None:
            lock=load(self.src)
            ensure(lock.get('paper_hash')==book.digest,'source changed since original selection, re-read the paper')
            self.saved=lock['quotes']
            self.saved_frames=lock.get('figures',{})
            ensure(isinstance(self.saved,dict) and isinstance(self.saved_frames,dict),'invalid selection record')
            print('Using original scan addresses. Rechecking every quoted passage in the same physical page.')
    def read(self,book,s,ordinary):
        i,k=key(s)
        if self.src is None:
            ref=ordinary(k)
        else:
            ensure(k in self.saved,f'{k} absent from original selections. Read the new scan and update the script.')
            q=self.saved[k]
            ensure(isinstance(q,str) and norm(q) and 1<=i<=len(book.doc) and norm(q) in norm(book.doc[i-1]),
                   f'Cannot confirm {k} on physical page {i}. Re-read this page before using the selection.')
            ref=dict(file=str(book.path),page=i,quote=q,original_locator=k)
        self.used[k]=ref['quote']
        return ref
    def figure(self,book,k):
        # A reflowed address can hit another object. Only reuse the original
        # coordinates together with its original caption from the verified PDF.
        if self.src is not None:
            ensure(k in self.saved_frames,f'No saved figure {k}. Check the original page and supply explicit panel bounds.')
            row=self.saved_frames[k]
        else:
            gallery=book.desk/'figures.json'
            ensure(gallery.is_file(),'open the paper first, or use a panel with manually verified bounds')
            saved=load(gallery)
            ensure(saved.get('paper_sha256')==book.digest,'recreate preview from the same paper')
            row=saved['items'].get(k)
        ensure(row,f'Figure {k} not in the gallery. Check desk/figures.png and the page. If moving an earlier talk use --excerpts with its original excerpts.json.')
        exact=book.at(k)
        literal=row.get('line_quote',row['caption'])
        ensure(exact['page']==row['page'] and norm(exact['quote'])==norm(literal)
               and norm(literal).endswith(norm(row['caption'])),'changed caption selection')
        if self.src is not None:
            from experiment_plan import exhibits
            label=list(exhibits(row['figure_id']))
            ensure(label and next(exhibits(row['caption']),None)==label[0],'verify saved figure number against caption')
        self.frames[k]=row
        return row
    def write(self,book,run):
        if self.used:
            save(Path(run)/'excerpts.json',dict(paper_hash=book.digest,quotes=self.used,figures=self.frames))
