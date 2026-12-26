"""Strict row-oriented JSON input. Retain numeric lexemes and RFC 6901 pointers."""
from __future__ import annotations
import json, re
from cells import need


class Number(str):
    pass


class SourceRow(dict):
    """Mapping values are raw strings for the tabular engine. Side metadata preserves JSON types."""


def encode(segment):
    return str(segment).replace("~", "~0").replace("/", "~1")


def decode(text):
    def unique(items):
        obj = dict(items)
        need(len(obj) == len(items), "duplicate JSON key in source")
        return obj

    def reject(value):
        raise ValueError("nonfinite JSON number " + value)
    return json.loads(text, object_pairs_hook=unique, parse_int=Number, parse_float=Number, parse_constant=reject)


def select(doc, pointer):
    need(isinstance(pointer, str) and (not pointer or pointer.startswith("/")), "records: use a JSON pointer like /data/rows")
    for key in pointer.split("/")[1:]:
        need(not re.search("~(?![01])", key), "bad JSON pointer escape")
        key = key.replace("~1","/").replace("~0","~")
        if isinstance(doc, list):
            need(re.fullmatch("0|[1-9][0-9]*",key) and int(key)<len(doc), "JSON array index: "+key)
            doc = doc[int(key)]
        else:
            need(isinstance(doc, dict) and key in doc, "missing JSON path component: "+key)
            doc = doc[key]
    return doc


def tables(doc, pointer="", depth=0):
    """Show candidate arrays, never pick an unknown one on the user's behalf."""
    if depth > 5:
        return
    if isinstance(doc, list):
        if doc and isinstance(doc[0], dict):
            yield {"records":pointer,"n":len(doc),"first_keys":list(doc[0])[:24]}
        return
    if isinstance(doc, dict):
        for k, v in list(doc.items())[:80]:
            if isinstance(v,(list,dict)):
                yield from tables(v,pointer+"/"+encode(k),depth+1)


def stream(path, spec, encoding):
    pointer = spec.get("records","")
    lines = path.suffix.lower() in (".jsonl",".ndjson")
    head = spec.get("header")
    if head is not None:
        need(isinstance(head,list) and len(head)==len(set(head)) and head and all(isinstance(k,str) and k.strip() for k in head), "invalid source header")
    if lines:
        need(not pointer, "only one object per JSONL line is supported")
        with path.open(encoding=encoding) as f:
            items = [(i, "line:"+str(i)+"#", decode(line)) for i,line in enumerate(f,1) if line.strip()]
    else:
        entries = select(decode(path.read_text(encoding)),pointer)
        need(isinstance(entries, list), path.name+" select the row array using records, e.g. /rows")
        items = [(i+1,pointer+"/"+str(i),item) for i,item in enumerate(entries)]
    if not head:
        need(items and isinstance(items[0][2],dict), "empty or positional JSON rows require header")
        head = list(items[0][2])
    need(head and all(x.strip() and "\0" not in x for x in head), "missing JSON field names")
    yield head
    for n, coordinate, obj in items:
        positional = isinstance(obj,list)
        need(isinstance(obj,(dict,list)) and len(obj)==len(head) and (positional or set(obj)==set(head)), f"{path.name} {coordinate}: inconsistent fields; adapt absent fields explicitly")
        row = SourceRow()
        row.loc = {}
        row.kinds = {}
        for ix,k in enumerate(head):
            key = ix if positional else k
            raw = obj[key]
            need(raw is None or isinstance(raw,(str,bool)), f"{path.name} {coordinate} {k}: nested value requires explicit projection")
            tp = "null" if raw is None else ("boolean" if type(raw)==bool else "number" if isinstance(raw,Number) else "string")
            row[k] = "" if raw is None else str(raw).lower() if tp=="boolean" else str(raw)
            need("\0" not in row[k], "null byte in "+coordinate)
            row.loc[k]=coordinate+"/"+encode(key)
            row.kinds[k]=tp
        yield n,row
