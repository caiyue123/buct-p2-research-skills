"""File-granular, restartable updates for deterministic external analyses (one writer).
All dependencies and adopted digests must have an independent trusted basis.
Never load executable objects from a history folder.
"""
from __future__ import annotations
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile


def digest(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda:f.read(1<<20),b""):
            h.update(block)
    return h.hexdigest()


def differences(before,after):
    """For keyed snapshots whose values have already been normalized to the contract."""
    return sorted(k for k in before.keys() | after.keys()
                  if k not in before or k not in after or before[k]!=after[k])


def _member(root,name):
    root=Path(root).resolve()
    p=Path(name)
    if p.anchor or ".." in p.parts or not p.parts:raise ValueError("unsafe relative file name")
    target=root/p
    if not target.resolve().is_relative_to(root) or target.is_symlink():
        raise ValueError("external or linked target")
    return target


def inspect_files(root,expected):
    """Check *listed* relative files. A missing or changed file does not invalidate siblings."""
    issues={}
    for name,want in expected.items():
        p=_member(root,name)
        if not p.is_file():issues[name]="missing"
        elif digest(p)!=want:issues[name]="modified"
    return issues


def _encode(value):
    # Keys are strings so 1 and "1" cannot alias.
    if isinstance(value,dict):
        if not all(isinstance(k,str) for k in value):raise TypeError("use string keys")
        for v in value.values():_encode(v)
    elif isinstance(value,(tuple,list)):
        for v in value:_encode(v)
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


@contextmanager
def delivery(target):
    """Stage a complete output tree next to its target and publish on normal exit only."""
    target=Path(target).absolute()
    if target.exists() or target.is_symlink():raise FileExistsError(target)
    target.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as d:
        ready=Path(d)/"draft"
        ready.mkdir()
        yield ready
        if target.exists() or target.is_symlink():raise FileExistsError(target)
        ready.rename(target)


class Session:
    """Single-process build. Reuse only when recipe, inputs and artifact bytes agree.

    'previous' is optional: (path, trusted sha256, prior dependencies). Supply it only
    for a verified, compatible recipe. Dependency dictionaries contain JSON values,
    including digests of direct upstream files. Do not put path names in place of hashes.
    """
    def __init__(self,work,recipe):
        self.cache=Path(work)/"handoff-v1"
        self.cache.mkdir(parents=True,exist_ok=True)
        self.recipe=hashlib.sha256(_encode(recipe)).hexdigest()
        self.log=[]

    def build(self,name,target,deps,writer,*,previous=None):
        """writer(path) creates exactly this one file. Returns its SHA-256."""
        target=Path(target)
        if target.exists() or target.is_symlink():raise FileExistsError(target)
        target.parent.mkdir(parents=True,exist_ok=True)
        key=hashlib.sha256(_encode([self.recipe,name,deps])).hexdigest()
        folder=self.cache/key
        folder.mkdir(exist_ok=True)
        blob=folder/"artifact"
        state=folder/"state.json"
        event=dict(name=name,key=key,action="pending")
        self.log.append(event)
        def use(path,want,action):
            path=Path(path)
            if path.is_symlink() or not path.is_file() or digest(path)!=want:return False
            shutil.copyfile(path,target)
            if digest(target)!=want:raise ValueError("source changed while copying "+name)
            event.update(action=action,sha256=want)
            return True
        if previous is not None:
            path,want,prior=previous
            if _encode(prior)==_encode(deps) and use(path,want,"adopt"):return want
        try:
            entry=json.loads(state.read_text(encoding="utf8"))
            if isinstance(entry,dict) and entry.get("key")==key and use(blob,entry.get("sha256"),"cache"):
                return entry["sha256"]
        except (ValueError,FileNotFoundError):pass
        event["action"]="failed"
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            # Preserve the extension for plot libraries. Never expose partial bytes.
            p=Path(tmp)/"out"/target.name
            p.parent.mkdir()
            writer(p)
            if not p.is_file() or p.is_symlink():raise ValueError("missing stage output "+name)
            h=digest(p)
            receipt=Path(tmp)/"receipt"
            receipt.write_bytes(_encode(dict(key=key,sha256=h)))
            os.replace(p,blob)
            os.replace(receipt,state)
            if not use(blob,h,"build"):raise ValueError("cache content changed "+name)
        return h
