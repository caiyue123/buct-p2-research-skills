"""One plan from immutable input to portable output. Also usable via import run."""
from __future__ import annotations
import argparse
import csv
import hashlib
import importlib.metadata
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import sys
import tempfile

from cohort import endpoints, reconcile, cohort
from sources import Gap, digest, dump, need, profile, read, save, under
from delivery import filenames, contract_result, tables
from report import render

HERE = Path(__file__).resolve().parent
MODULES = ("run.py", "sources.py", "cohort.py", "inference.py", "recount.py", "report.py", "figures.py", "delivery.py",
           "scope.py", "stability.py", "contract.py", "starter.py", "clauses.py", "derivation.py", "biff_values.py", "projected.py")
ENTRY = '''"""Offline replay. Use new output and work directories."""
from pathlib import Path
import sys
home=Path(__file__).resolve().parent
sys.path.insert(0,str(home/"code"))
import run
if __name__=="__main__":
    if len(sys.argv) not in (3,4):raise SystemExit("python -B solve.py INPUT OUTPUT [WORK]")
    run.main(["run",str(home/"plan.json"),*sys.argv[1:]])
'''


def environment():
    info = ["Python " + platform.python_version(), "SQLite " + sqlite3.sqlite_version]
    for lib in ("numpy", "scipy", "matplotlib", "pillow", "openpyxl", "xlrd"):
        try:
            info.append(lib + " " + importlib.metadata.version(lib))
        except importlib.metadata.PackageNotFoundError:
            pass
    return ", ".join(info)


def index(root):
    return {x.relative_to(root).as_posix(): digest(x) for x in sorted(root.rglob("*")) if x.is_file() and x != root / "manifest.json" and "__pycache__" not in x.parts}


def snapshot(src, plan):
    paths = {"task.md", "case.json", "dictionary.md", plan["input"]}
    for k in ("population", "mirror","inventory"):
        if plan.get(k, {}).get("input"):
            paths.add(plan[k]["input"])
    if (src / "case.json").is_file():
        doc = read(src / "case.json")
        from scope import dictionary_name
        if dictionary_name(doc):
            paths.add(dictionary_name(doc))
    paths.update(k for k in ("README.md","data_dictionary.md") if (src/k).is_file())

    def signature(name):
        p = under(src, name)
        try:
            return digest(p) if p.is_file() else None
        except OSError as error:
            return {"unreadable": type(error).__name__}
    return {f: signature(f) for f in sorted(paths)}


def compute(plan, source, analyses, files):
    # Honor explicit settings. Modest sample sizes need no extra BLAS workers.
    for var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ.setdefault(var, "1")
    from inference import analyse, holm
    from recount import verify
    material = reconcile(source, plan)
    from scope import intent, sql_anchor
    from stability import assess
    intent(source,material,plan,analyses)
    sql_anchor(source,material,plan,analyses)
    results = []
    checks = {}
    for a, f in zip(analyses, files):
        subset = cohort(material, a, plan.get("missing", {}))
        stats = analyse(material, subset, a)
        stats["provisional"] = bool(material["issues"] or stats["issues"])
        checks[a['name']] = verify(material, plan, a, subset, stats)
        if a.get("diagnose",True) and not stats["provisional"]:
            assess(material,plan,a,subset,stats,checks[a['name']])
            stats["provisional"] = bool(material["issues"] or stats["issues"])
        results.append((a, subset, stats, f))
    if plan.get("family") == "holm":
        tests = [s for a, c, s, _ in results if a["method"] != "describe"]
        good = [s for s in tests if not s["issues"] and 'p' in s["test"]]
        # Keep the size of the prespecified family, without fabricating a missing test result.
        if good:
            corrected = holm([s["test"]["p"] for s in good] + [1.0] * (len(tests) - len(good)))
            for s, q in zip(good, corrected):
                s["test"]["p_holm"] = q
            from recount import verify_holm
            verify_holm(good, len(tests), checks)
    from derivation import attach
    attach(results)
    return material, results, checks


def draw_checked(stage, work, a, c, s, f, env):
    from figures import draw
    image = stage / f["figure"]
    mark = stage / f["marks"]
    fingerprint = dump([a, c["values"], s["test"], s["groups"], s["issues"], s["provisional"], s.get("versions"),
                        s.get("pairwise"), s.get("model_rows"), c.get("strata"), s.get("stratified"), s.get("alternatives"), c["order"], env, image.suffix,
                        digest(HERE / "figures.py"), digest(HERE / "inference.py"), digest(HERE / "stability.py")])
    key = hashlib.sha256((fingerprint + digest(HERE / "run.py")).encode("utf8")).hexdigest()
    cache = work / "figures" / key
    parts = [image, mark] + ([image.with_suffix(".png")] if image.suffix != ".png" else [])
    entries = [cache / (str(i) + p.suffix) for i, p in enumerate(parts)]
    stamp = cache / "done.json"
    if stamp.is_file():
        try:
            receipt = read(stamp)
            if receipt == [digest(p) for p in entries]:
                marks = read(entries[1])
                if check_marks(marks, c, a, s) and linked_image(marks, entries[0], entries[-1] if len(entries) > 2 else entries[0]):
                    for src, p in zip(entries, parts):
                        p.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(src, p)
                    return "reused"
        except (ValueError, KeyError, TypeError, OSError, IndexError, UnicodeError):
            pass
    marks = draw(image, c, s, a)
    need(check_marks(marks, c, a, s), "observed marks or interval mismatch")
    marks["image_sha256"] = digest(image)
    marks["preview_sha256"] = digest(image.with_suffix(".png"))
    need(linked_image(marks, image, image.with_suffix(".png")), "figure binding mismatch")
    save(mark, marks)
    cache.mkdir(exist_ok=True, parents=True)
    for p, d in zip(parts, entries):
        shutil.copyfile(p, d)
    save(stamp, [digest(p) for p in entries])
    return "rendered"


def linked_image(marks, figure, preview):
    if marks.get("preview_sha256") != digest(preview) or marks.get("image_sha256") != digest(figure):
        return False
    from figures import png_size
    return png_size(preview) == marks.get("size")


def check_marks(marks, c, a, s):
    if marks["drawn_n"] != len(c["values"]) or marks["unit"] != a["unit"] or marks["groups"] != c["order"]:
        return False
    if marks.get("provisional") != s["provisional"]:
        return False
    if (marks.get("variable"), marks.get("x"), marks.get("xunit")) != (a["y"], a.get("x"), a.get("xunit")):
        return False
    pts = marks["marks"]
    style = marks.get("layout")
    intervals = []
    if s.get("pairwise") and len(s["pairwise"]) <= 10 and not s.get("provisional"):
        intervals = [dict(alpha=a["alpha"], **{k: v[k] for k in ("first", "second", "difference", "low", "high")}) for v in s["pairwise"]]
    if marks.get("group_intervals") != intervals:
        return False
    expected_alts=[dict(rule=k,n=v["n"],value=v["value"]) for k,v in s.get("alternatives",{}).items()
                   if k in ("observed","unique") and v.get("metric")=="difference" and v["removed_ids"] and not s["provisional"]]
    if marks.get("alternative_points") != expected_alts:
        return False
    line = None
    if a["method"] == "linear" and "slope" in s["test"]:
        xvalues = [r["x"] for r in c["values"]]
        line = [[x, x * s["test"]["slope"] + s["test"]["intercept"]] for x in (min(xvalues), max(xvalues))]
    if marks.get("fit") != line:
        return False
    trace_fields = ("id", "x", "residual", "normal_quantile", "scaled")
    expected_diagnostics = [{k: r[k] for k in trace_fields} for r in s.get("model_rows", [])]
    if marks.get("diagnostics") != expected_diagnostics:
        return False
    if a.get("x"):
        layered=bool(s.get("stratified") and s["stratified"].get("centered_r") is not None and len(s["stratified"]["summary"])<=6)
        if marks.get("stratified") != (c.get("strata") if layered else None):
            return False
        return (style == "scatter" and len(pts) == s["distinct_pairs"] and len({(m["x"], m["y"]) for m in pts}) == len(pts)
                and all(len(m["ids"]) == m["count"] and m["count"] > 0 for m in pts)
                and sorted((k, m["x"], m["y"]) for m in pts for k in m["ids"]) == sorted((r["id"], r["x"], r["y"]) for r in c["values"]))
    v = s.get("versions") or {}
    disputed = s["provisional"] and v.get("applicable")
    extremes = [v["min_difference"], v["max_difference"]] if disputed else None
    if marks.get("source_extremes") != extremes:
        return False
    if style not in (("paired_rows", "paired_lines") if a.get("pair") else ("distribution", "alternatives")):
        return False
    if style == "alternatives":
        if not disputed:
            return False
        if {r["id"]: r["other"] for r in v["changes"]} != {m["id"]: m["alternative"] for m in pts if "alternative" in m}:
            return False
    if a.get("pair"):
        from decimal import Decimal
        group = {}
        for r in c["values"]:
            group.setdefault(r["unit_id"], {})[r["group"]] = Decimal(str(r["y"]))
        first, second = c["order"]
        if sorted((u, float(g[first] - g[second])) for u, g in group.items()) != sorted((p["id"], p["difference"]) for p in marks["paired_changes"]):
            return False
    expected = s["test"] if "difference" in s["test"] and not s["issues"] and not disputed else None
    return (marks["interval"] == expected and
            sorted((v["id"], v["series"], v["value"], v.get("pair")) for v in pts) ==
            sorted((r["id"], r["group"], r["y"], r["unit_id"] if a.get("pair") else None) for r in c["values"]))


def stageout(plan, src, stage, work, checkpoint, entry=None):
    from contract import public_result
    from starter import prepare, proof, bind_case
    env = environment()
    has_case = (src / "case.json").is_file()
    case = read(src / "case.json") if has_case else {}
    need(isinstance(case, dict), "case.json must be an object")
    plan=prepare(plan,src,case)
    analyses = endpoints(plan)
    files = filenames(plan, analyses, stage)
    inputs = snapshot(src, plan)
    checkpoint("read", inputs=inputs)
    save(stage / "plan.json", plan)
    save(stage / "case.json", case)
    # An optional author-written wrapper recomputes data-dependent plans on every handoff.
    # Accept it through the Python API only, never as an instruction in the input materials.
    driver = ENTRY
    if entry is not None:
        authored = Path(entry).resolve()
        need(authored.is_file() and authored.suffix == ".py", "entry must be your trusted Python wrapper")
        driver = authored.read_text("utf-8-sig")
        need(driver.strip(), "empty wrapper")
        compile(driver, "solve.py", "exec")
    (stage / "solve.py").write_text(driver, encoding="utf8", newline="\n")
    (stage / "code").mkdir()
    for file in MODULES:
        shutil.copyfile(HERE / file, stage / "code" / file)
    try:
        data, results, checks = compute(plan, src, analyses, files)
    except (Gap, ImportError) as exc:
        # Preserve the actual case and the failing operation. Do not simulate a successful analysis.
        doc = {"status": "partial", "issues": [str(exc)], "case_id": case.get('case_id'), "source": plan["source"],
               "limitations": "材料或依赖不足，尚无可核实的统计结论。", "changes": [], "environment": env}
        from delivery import contracts, ensure_contract
        requirements, paths, _ = contracts(case)
        ensure_contract(doc, requirements)
        doc["issues"] += ["未生成 " + p for p in paths if p not in ("result.json", files[0]["report"], "solve.py")]
        save(stage / "result.json", public_result(case,doc))
        save(stage / "evidence.json",doc)
        target = stage / files[0]["report"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# 部分交付\n\n" + str(exc) + "\n\n请先补齐材料，再用随附入口生成新结果。\n", encoding="utf8")
        save(stage / "manifest.json", dict(inputs=inputs, files=index(stage), status="partial"))
        return doc
    checkpoint("statistics", checks=checks)
    bind_case(plan,case,data,results)
    save(stage / "plan.json",plan)
    issues = list(data["issues"])
    if has_case and not case:
        issues.append("case.json 为空，缺案例编号与交付要求")
    if has_case and "output_contract" not in case:
        issues.append("case.json 缺少 output_contract，需按任务原文人工核对")
    from scope import dictionary_name
    if dictionary_name(case) and not under(src, case["dictionary"]).is_file():
        issues.append("未找到 case.json 指定的字典，请核对资料 " + case["dictionary"])
    for a, c, s, f in results:
        issues.extend(s["issues"])
    tables(stage, plan, data, results)
    save(stage / "checks.json", checks)
    checkpoint("tables")
    rendering = {}
    for a, c, s, f in results:
        try:
            rendering[a['name']] = draw_checked(stage, work, a, c, s, f, env)
        except (ImportError, Gap, RuntimeError, OverflowError, MemoryError) as e:
            reason = type(e).__name__ + ": " + str(e)
            issues.append("未完成图形 " + a["name"] + " " + reason)
            for name in (f["figure"], f["marks"], str(Path(f["figure"]).with_suffix(".png"))):
                path = stage / name
                if path.is_file():
                    path.unlink()
    checkpoint("plot", figures=rendering)
    doc = contract_result(case, plan, data, results, env, stage, issues)
    report = stage / files[0]["report"]
    report.parent.mkdir(parents=True, exist_ok=True)
    context = dict(status=doc["status"], issues=doc["issues"], environment=env, report=files[0]['report'])
    report.write_text(render(plan, data, results, context, stage), encoding="utf8", newline="\n")
    public=public_result(case,doc)
    save(stage / "result.json", public)
    need(read(stage / "result.json") == public, "output JSON did not round-trip")
    save(stage / "evidence.json",proof(plan,data,results,doc,index(stage)))
    if inputs != snapshot(src, plan):
        raise ValueError("input has changed while the analysis was running")
    save(stage / "manifest.json", dict(inputs=inputs, files=index(stage), status=doc["status"], issues=issues))
    checkpoint("report")
    return doc


def check(root, src=None):
    """Open saved files and optionally repeat the main checks from untouched inputs."""
    root = Path(root).resolve()
    receipt = read(root / "manifest.json")
    now = index(root)
    changed = sorted(f for f in set(now) | set(receipt["files"]) if now.get(f) != receipt["files"].get(f))
    need(not changed, "incomplete, extra or changed artifacts: " + ", ".join(changed[:12]))
    result = read(root / "result.json")
    plan = read(root / "plan.json")
    case = read(root / "case.json")
    evidence=read(root / "evidence.json")
    need(result.get("case_id") == case.get("case_id") and evidence["status"] == receipt["status"], "case/status mismatch")
    if src:
        src = Path(src).resolve()
        need(src.is_dir(), "supply original INPUT directory")
        need(snapshot(src, plan) == receipt["inputs"], "source or task changed: regenerate from input")
        need(case == (read(src / "case.json") if (src / "case.json").is_file() else {}), "case copy differs")
        need((root / "checks.json").is_file() or (receipt["status"] == "partial" and "analysis" not in evidence),
             "statistical checks missing")
        if (root / "checks.json").exists():
            analyses = endpoints(plan)
            files = filenames(plan, analyses, root)
            data, results, checks = compute(plan, src, analyses, files)
            need(read(root / "checks.json") == checks, "independent values changed")
            with tempfile.TemporaryDirectory() as d:
                fresh = Path(d)
                tables(fresh, plan, data, results)
                for k, h in index(fresh).items():
                    need(h == now.get(k), "recount differs for " + k)
            for a, c, s, f in results:
                if (root / f["marks"]).exists():
                    marks = read(root / f["marks"])
                    need(check_marks(marks, c, a, s), "figure data differ")
                    image = root / f["figure"]
                    need(linked_image(marks, image, image.with_suffix(".png")), "figure and measured marks belong to different exports")
                else:
                    need(receipt["status"] == "partial" and not (root / f["figure"]).exists() and
                         any(t.startswith("未完成图形 " + a["name"] + " ") for t in receipt["issues"]), "missing plot evidence")
            from contract import public_result
            from starter import proof
            doc = contract_result(case, plan, data, results, evidence["environment"], root, receipt["issues"])
            need(public_result(case,doc) == result, "result fields no longer match source values")
            need(proof(plan,data,results,doc,now)==evidence,"evidence differs")
            context = dict(status=doc["status"], issues=doc["issues"], environment=doc["environment"], report=files[0]['report'])
            need(render(plan, data, results, context, root) == (root / files[0]["report"]).read_text("utf8"), "report binding changed")
    return dict(status=receipt["status"], files=len(now), check="recomputed" if src and (root / "checks.json").exists() else "file integrity", issues=evidence.get("issues", []))


def run(plan, src, out, work=None, *, entry=None):
    """Use a fixed plan, or pass your own self-contained driver via entry=__file__."""
    src, out = Path(src).resolve(), Path(out).resolve()
    need(src.is_dir() and out != src and src not in out.parents and out not in src.parents, "separate INPUT and OUTPUT directories")
    need(not out.exists() or (out.is_dir() and not any(out.iterdir())), "use an empty OUTPUT directory")
    if work is None:
        with tempfile.TemporaryDirectory() as d:
            return run(plan, src, out, Path(d), entry=entry)
    work = Path(work).resolve()
    need(all(work != p and p not in work.parents and work not in p.parents for p in (out, src)),
         "use separate INPUT, OUTPUT and WORK directories")
    work.mkdir(exist_ok=True, parents=True)
    state = {"stage": "start", "status": "running", "completed": []}

    def checkpoint(step, **values):
        state["stage"] = step
        state["completed"].append(step)
        state.update(values)
        save(work / "run.json", state)
    try:
        with tempfile.TemporaryDirectory(dir=work, prefix="deliver-") as d:
            stage = Path(d)
            doc = stageout(plan, src, stage, work, checkpoint, entry)
            check(stage)
            out.mkdir(exist_ok=True, parents=True)
            need(not any(out.iterdir()), "output changed during the run")
            # Publish the commit record last, including when OUTPUT is a mount point.
            for f in sorted(stage.iterdir(), key=lambda p: p.name == "manifest.json"):
                if f.is_dir():
                    shutil.copytree(f, out / f.name)
                else:
                    shutil.copyfile(f, out / f.name)
            answer = check(out)
            state["status"] = doc["status"]
            checkpoint("delivered", issues=doc["issues"])
            return answer
    except Exception as e:
        state.update(status="failed", error=type(e).__name__ + ": " + str(e))
        save(work / "run.json", state)
        raise


def revise(plan,src,out,work):
    """Replace only an intact draft of this same case. Keep the first delivery outside OUTPUT."""
    src,out,work=[Path(p).resolve() for p in (src,out,work)]
    need(out.is_dir() and out.name and (out/"manifest.json").is_file(),"revise needs an existing delivery; start with run")
    need(all(p!=q and p not in q.parents and q not in p.parents for p,q in ((src,out),(out,work),(src,work))),
         "use separate INPUT, OUTPUT and WORK directories")
    def intact():
        for file in out.rglob("*"):
            need(not file.is_symlink() and out in file.resolve().parents and (file.is_file() or file.is_dir()),
                 "unmanaged entry in existing output")
            need("__pycache__" not in file.relative_to(out).parts and
                 (not file.is_dir() or any(file.iterdir())),"foreign directory in output; use a new location")
        check(out)
        receipt=read(out/"manifest.json")
        old=read(out/"plan.json")
        need(snapshot(src,old)==receipt["inputs"],"original input changed; use a new output")
        need((read(src/"case.json") if (src/"case.json").exists() else {})==read(out/"case.json"),
             "case changed; use a new output")
        return receipt
    start=intact()
    work.mkdir(exist_ok=True,parents=True)
    root=Path(tempfile.mkdtemp(prefix="revision-",dir=work))
    nextout=root/"candidate"
    backup=root/"previous"
    answer=run(plan,src,nextout,root/"progress")
    check(nextout,src)
    if answer["status"]!="complete":
        answer.update(published=False,retained=start["status"],candidate=str(nextout),
                      next="新版仍有待核事项，保留了先前交付。查 candidate 订正计划后再 revise。")
        return answer
    need(intact()==start,"draft changed while revising")
    backup.mkdir()
    moved=[];installed=[]
    try:
        for f in sorted(out.iterdir(),key=lambda x:x.name!="manifest.json"):
            shutil.move(str(f),str(backup/f.name))
            moved.append(f.name)
        check(backup)
        for f in sorted(nextout.iterdir(),key=lambda x:x.name=="manifest.json"):
            need(not (out/f.name).exists(),"output changed during revision")
            shutil.move(str(f),str(out/f.name))
            installed.append(f.name)
        result=check(out,src)
    except Exception:
        for k in reversed(installed):
            if not (nextout/k).exists():shutil.move(str(out/k),str(nextout/k))
        for k in reversed(moved):
            if not (out/k).exists():shutil.move(str(backup/k),str(out/k))
        raise
    return dict(result,published=True,backup=str(backup))


def trace(root, key, endpoint=None):
    """Follow a supplied observation ID from source position to eligibility, plotted mark and sensitivity."""
    root = Path(root)
    check(root)
    plan = read(root / "plan.json")
    need((root / "raw.json").exists(), "no readable records were delivered, see result.json issues")
    raw = read(root / "raw.json")
    analyses = endpoints(plan)
    files = filenames(plan, analyses, root)

    def rows(filename):
        with (root / filename).open(encoding="utf8", newline="") as fh:
            return list(csv.DictReader(fh))
    found = []
    for a, f in zip(analyses, files):
        if endpoint and a["name"] != endpoint:
            continue
        stats = read(root / f["stats"])
        marks = read(root / f["marks"])["marks"] if (root / f["marks"]).is_file() else []
        for r in rows(f["ledger"]):
            if key not in (r["id"], r["unit_id"]):
                continue
            identity = r["unit_id"] if a.get("subject") else r["id"]
            pts = [v for v in marks if v.get("id") == identity or identity in v.get("ids", [])] if r["included"] == "1" else []
            q = dict(endpoint=a["name"], row=r, primary=raw["primary"][int(r["line"]) - 1],
                     mirror=raw["mirror"][int(r["source_line"]) - 1] if r["source_line"] else None, marks=pts)
            q["leave_one_out"] = [v for v in stats["sensitivity"] if v["id"] == r["unit_id"]]
            q["source_changes"] = [v for v in (stats.get("versions") or {}).get("changes", []) if v["id"] == r["id"]]
            if a["method"] == "linear":
                q["model"] = [v for v in stats.get("model_rows", []) if v["id"] == r["id"] and r["included"] == "1"]
            found.append(q)
    if not found and not endpoint and (root / "conflicts.csv").is_file():
        for r in rows("conflicts.csv"):
            if r["id"] != key or r["reason"] != "not_in_primary":
                continue
            found.append(dict(disposition="absent from primary", id=key, comparison=r,
                              mirror=raw["mirror"][int(r["mirror_line"]) - 1], marks=[]))
    need(found, "ID not present in the requested analysis")
    return found


def main(argv=None):
    if os.name == "nt" and not sys.stdout.isatty() and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("inspect", help="profile files, fields, cases and read-only database metadata").add_argument("input",nargs="?",default="/input")
    start=sub.add_parser("start",help="show the task, fields, levels, and required deliverables")
    start.add_argument("input",nargs="?",default="/input")
    start.add_argument("work",nargs="?",default=None)
    r = sub.add_parser("run", help="create a portable delivery from a plan and original data")
    r.add_argument("plan")
    r.add_argument("input",nargs="?",default="/input")
    r.add_argument("output",nargs="?",default="/app/output")
    r.add_argument("work", nargs="?")
    u=sub.add_parser("revise",help="verify a new plan for the same input, archive the old draft, then publish a complete revision")
    u.add_argument("plan")
    u.add_argument("input",nargs="?",default="/input")
    u.add_argument("output",nargs="?",default="/app/output")
    u.add_argument("work",nargs="?",default="/app/work")
    ch = sub.add_parser("check", help="verify files, plus source and results when INPUT is supplied")
    ch.add_argument("output")
    ch.add_argument("input", nargs="?")
    tr = sub.add_parser("trace", help="find a reading or an independent unit and its provenance")
    tr.add_argument("output")
    tr.add_argument("key")
    tr.add_argument("--endpoint")
    walk=sub.add_parser("explain",help="recover the main estimate from observation-level terms")
    walk.add_argument("output")
    walk.add_argument("field",nargs="?",help="optional dot path to a primary estimate in result.json")
    walk.add_argument("--endpoint")
    args = parser.parse_args(argv)
    if args.action == "start":
        from starter import overview,compact_overview
        ans=overview(args.input,args.work or ("/app/work" if args.input=="/input" else None))
        print(compact_overview(ans))
        return
    if args.action == "trace":
        ans = trace(args.output, args.key, args.endpoint)
    elif args.action=="explain":
        from derivation import explain
        check(args.output)
        ans=explain(args.output,args.endpoint,args.field)
    elif args.action == "revise":
        ans=revise(read(args.plan),args.input,args.output,args.work)
    elif args.action == "run":
        job=args.work or ("/app/work" if args.input=="/input" else None)
        ans = run(read(args.plan), args.input, args.output, job)
        summary=read(Path(args.output)/"result.json")
        if isinstance(summary.get("summary"),str):ans["summary"]=summary["summary"][:650]
        if ans["status"]=="partial":
            ans["next"]="按 issues 核对。查 evidence.json、统计底稿和真实约定，订正计划后用 revise 替换完整性未变的同案初稿，或向新目录 run。"
    elif args.action == "inspect":
        ans = profile(args.input)
    else:
        ans = check(args.output, args.input)
    print(dump(ans), end="")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, IndexError, Gap, TypeError) as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
