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
        if self.src is not None:
            lock=load(self.src)
            ensure(lock.get('paper_hash')==book.digest,'source changed since original selection, re-read the paper')
            self.saved=lock['quotes']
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
    def write(self,book,run):
        if self.used:
            save(Path(run)/'excerpts.json',dict(paper_hash=book.digest,quotes=self.used))

