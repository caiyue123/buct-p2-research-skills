"""Optional narrow, line-based selection for rehearsal. Leave native notes and declared times intact."""
import re
MAIN=re.compile(r'(?:【\s*)?(?:主讲(?:稿|词)?|讲稿|Talk|Speaker script)(?:\s*(?:[（(｜|]\s*)?(?:约|预计|about)?\s*\d+(?:\.\d+)?\s*(?:秒|s|sec|seconds)[)）]?)?[\s】]*[：:]?',re.I)
END=re.compile(r'(?:【\s*)?(?:(?:现场)?备答|问答备用|核对说明|备用资料|Backup|Q&A|Not for reading)(?:\s*\d+)?(?:\s*[（(｜|][^）)】]{0,36}[)）]?)?[\s】]*[：:]?',re.I)
SOURCE=re.compile(r'(?:出处|核对原文|原文出处|Sources?|References?)(?:[：:]|\s{2,}|\u3000|$)',re.I)

def select(text):
    lines=[v.strip() for v in text.splitlines() if v.strip()]
    start=[i for i,v in enumerate(lines) if MAIN.fullmatch(v)]
    if not lines or (start and start!=[0]):return text,'主讲段不唯一或起点不明，仍计全部备注'
    a=int(bool(start))
    b=next((i for i,v in enumerate(lines) if END.fullmatch(v) or SOURCE.match(v)),len(lines))
    if b<=a:return text,'不能确认主讲正文，仍计全部备注'
    if a==0 and b==len(lines):return text,'没有独立标记，仍计全部备注'
    kept='\n'.join(lines[a:b])
    first=' '.join(kept.split())
    preview=first[:24]+'…'+first[-12:] if len(first)>40 else first
    return kept,f'只计第 {a+1}–{b} 个非空行，共 {len(lines)} 行。请核对所选内容  {preview}'

def for_rehearsal(pages,prior):
    print('按明确的主讲、备答和出处标记试算。检查选中范围，全部备注仍会保存。')
    out=[dict(p) for p in pages]
    old=[dict(p) for p in prior] if prior is not None else None
    for i,p in enumerate(out):
        actual=old[i] if old is not None and "notes" not in p else p
        actual['notes'],info=select(actual.get('notes',''))
        print(f'p{i+1}  {info}')
    return out,old
