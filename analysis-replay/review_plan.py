"""Compare an existing short single-table draft with a fresh reading of the source.

The default is a read-only comparison. The user of the tool decides whether
the extracted instructions actually cover the research question.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

from sources import Gap, need, read, strict_json
from starter import compact_overview, overview


def canonical(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))


def hold(reason, **info):
    return dict(comparison="review", can_reuse=False, note=reason, **info), None


def compare(src, work):
    """Read one file, never search for a replacement and never edit the existing work."""
    src, work = Path(src).resolve(), Path(work).resolve()
    need(src.is_dir(), "INPUT must contain the original files")
    need(work != src and work not in src.parents and src not in work.parents, "keep INPUT and WORK separate")
    if not work.is_dir():
        return hold("尚无工作目录。先执行 run.py start 并核查原件。")
    # Build the expected file in a separate, short-lived directory. Do not
    # overwrite the previous file, including when the stored name is stale.
    with tempfile.TemporaryDirectory(prefix="compare-", dir=work) as isolated:
        answer = strict_json(compact_overview(overview(src, isolated)))
        name = answer.get("draft")
        evidence = answer.get("plan_evidence") or {}
        if (not name or answer.get("review") or answer.get("truncated") or
                evidence.get("conflicts") or evidence.get("review")):
            return hold("原件没有给出可直接比对的单表草稿。查看 start 的依据，另写完整计划。",
                        details=answer.get("review", [])[:3])
        need(re.fullmatch(r"draft-[0-9a-f]{12}\.json", name), "unexpected file name")
        expected = read(Path(isolated) / name)
    existing = work / name
    if existing.is_symlink() or not existing.is_file() or existing.resolve().parent != work:
        return hold("没有找到本批原件所对应的普通文件。保留旧稿，重新执行 start。", file=name)
    if existing.stat().st_size > 64 * 1024:
        return hold("该文件超过单表草稿大小限制。请单独核对。", file=name)
    try:
        actual = strict_json(existing.read_text(encoding="utf-8-sig"))
        if not isinstance(actual, dict):
            return hold("草稿顶层应为一个 JSON 对象。", file=name)
        canonical(actual)
    except (ValueError, RecursionError, OverflowError):
        return hold("草稿格式、编码、键的唯一性或数值有误。另存修订版，保留原稿。", file=name)
    differences = []
    fields = sorted(set(actual) | set(expected))
    for k in fields:
        if k in expected and k in actual and canonical(actual[k]) == canonical(expected[k]):
            continue
        item = {"field": k, "change": "added" if k not in expected else "omitted" if k not in actual else "changed"}
        if k in actual:
            item["in_file"] = actual[k]
        if k in expected:
            item["from_source"] = expected[k]
        differences.append(item)
    title = actual.get("title")
    title_only = (len(differences) == 1 and differences[0]["field"] == "title" and
                  "title" not in expected and isinstance(title, str) and
                  0 < len(title.strip()) <= 160 and title.isprintable() and len(title) <= 160)
    common = dict(file=name, changed_count=len(differences), differences=differences[:16],
                  quotes=evidence.get("quotes", {}), source_plan=expected)
    if differences and not title_only:
        return hold("参数与原件摘录有差异。请查清是必要修订还是错项，另存计划后用 run.py run。", **common)
    return dict(comparison="title_only" if title_only else "same", can_reuse=True, **common,
                note="只确认参数与本次摘录相符。按原文另核标题、筛选、缺测、独立性和交付要求，通过后才可复用。"), actual


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input")
    parser.add_argument("--output", default="/app/output")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--use-reviewed", action="store_true",
                        help="Run the matching file only after checking the task, source and plan.")
    args = parser.parse_args(args)
    stage = "compare"
    try:
        src, work, out = (Path(p).resolve() for p in (args.input, args.work, args.output))
        result, plan = compare(src, work)
        code = 0
        if args.use_reviewed:
            if plan is None:
                code = 2
            else:
                need(not out.exists() or (out.is_dir() and not any(out.iterdir())), "use an empty OUTPUT directory")
                stage = "run"
                import run
                # Use the values actually compared, not a fresh read of an editable path.
                result["delivery"] = run.run(plan, src, out, work)
                if result["delivery"]["status"] == "complete":
                    stage = "check"
                    result["verification"] = run.check(out, src)
                else:
                    result["note"] = "已有部分结果。核查 issues 和原始材料后订正。"
        if sys.stdout.encoding and hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8", "backslashreplace").decode("utf-8"))
        return code
    except (Gap, ValueError, TypeError, OSError, RuntimeError, ImportError, RecursionError, OverflowError) as exc:
        print(json.dumps(dict(stage=stage, error=type(exc).__name__, reason=str(exc)[:350], can_reuse=False)))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
