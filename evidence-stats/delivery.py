"""Create a portable project. Cross-check the saved files and publish only staged results."""

import datetime
import json
import math
import shutil
import sqlite3
import tempfile
import warnings
from pathlib import Path

import analysis
import contract
import crosscheck
import design
import interpret
import projection
import rows

MODULES = "stats.py analysis.py rows.py design.py sources.py estimate.py models.py crosscheck.py projection.py interpret.py charts.py contract.py delivery.py".split()
ID = "evidence-stats/1"
RUN = """# Reproduce from the original input directory, without the installed skill.
import sys
from pathlib import Path
sys.dont_write_bytecode=True
home=Path(__file__).resolve().parent
sys.path.insert(0,str(home/'code'))
from stats import main
if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('python -B run.py INPUT_DIR NEW_OUTPUT_DIR')
    raise SystemExit(main([str(home/'plan.json'),sys.argv[1],sys.argv[2]]))
"""


def jsonstr(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def ledger(folder, f, configs, data, obs):
    records = []
    analysis_values = []
    audits = []
    for c, v, d in zip(configs, f["items"], data, strict=True):
        key = c["id"]
        log = d["log"]
        audit = {
            "id": key,
            **{
                k: log[k]
                for k in (
                    "excluded",
                    "unit_links",
                    "record_map",
                    "duplicate_groups",
                    "group_flow",
                    "empty_groups",
                    "iqr_by_axis",
                    "marginal_x",
                    "marginal_y",
                )
                if k in log
            },
        }
        audits.append(audit)
        if v["method"] == "categorical":
            for z in audit["unit_links"]:
                z["value"] = d["categories"][int(z["value"])]
            for z in audit["record_map"]:
                if z[5] is not None:
                    z[5] = d["categories"][int(z[5])]
        flag = set(v["iqr_flags"])
        for i, g, uid, state, rep, val in audit["record_map"]:
            row = obs[i - 1]
            records.append(
                [
                    key,
                    i,
                    rows.identity(c, row, i),
                    g,
                    uid,
                    state,
                    rep,
                    v["y"],
                    row[c["y"]],
                    val,
                    c.get("x"),
                    row.get(c.get("x")),
                    int(rep in flag),
                ]
            )
        lookup = {z["record"]: z for z in audit["unit_links"]}
        for j, r in enumerate(d["rows"]):
            i = r["record"]
            z = lookup[i]
            fields = dict(zip(c.get("adjust", []) + c.get("factors", []), r["cov"] + r["cat"]))
            diagnostic = []
            for field in ("fitted", "residual", "leverage", "cook", "partial_x", "partial_y"):
                val = d[field][j] if field in d else None
                diagnostic.append(val if val is not None and math.isfinite(val) else None)
            analysis_values.append(
                [
                    key,
                    i,
                    z["unit"],
                    z["group"],
                    jsonstr(z["records"]),
                    len(z["records"]),
                    v["y"],
                    z["value"],
                    v["unit"],
                    c.get("x"),
                    r["x"],
                    c.get("x_unit"),
                    jsonstr(fields),
                    jsonstr(r.get("block")),
                    int(i in flag),
                    *diagnostic,
                ]
            )
    rows.table(
        folder / "records.csv",
        "id row key group unit_id state representative y_field raw_y analysis_y x_field raw_x check_iqr".split(),
        records,
    )
    rows.table(
        folder / "analysis.csv",
        (
            "id representative unit_id group rows readings y_field y y_unit x_field x x_unit controls cluster check_iqr "
            "fitted residual leverage cook partial_x partial_y"
        ).split(),
        analysis_values,
    )
    rows.put(folder / "audit.json", audits)
    return audits


def checklist(folder, case, f, plan, meta):
    errors = []
    notes = []
    if meta["unresolved"]:
        errors.append("Unassigned fields " + str(meta["unresolved"]))
    if case.get("output_contract") and "case_id" in case:
        try:
            notes = contract.contract(folder / "case-input.json", folder)
        except (ValueError, TypeError, OSError, KeyError, OverflowError) as ex:
            errors.append(str(ex))
    if meta["alternatives"]:
        notes.append("Check field semantics against projection.alternatives before handing off.")
    extra = f["source"].get("companion")
    if extra and extra["status"] != "matched":
        notes.append(
            "Possible parallel export differs or is unreadable. Confirm origin and reconcile it before any paired-source claim."
        )
    if "case_id" not in case:
        notes.append("No supplied case_id. Local run uses the input filename.")
    if not case.get("output_contract"):
        notes.append("No machine-readable field list. Inspect the work order.")
    return errors, notes


def verify(folder, src=None, *, sealed=True):
    folder = Path(folder)
    if sealed:
        owned(folder, strict=True)
    f = rows.get(folder / "facts.json")
    case = rows.get(folder / "case-input.json")
    snapshot = rows.get(folder / "snapshot.json")
    log = rows.get(folder / "audit.json")
    c = rows.get(folder / "rules.json")
    plan = rows.get(folder / "plan.json")
    check = crosscheck.require
    check(f["case_id"] == case.get("case_id", plan["input"]), "case id")
    check(f["source"] == rows.get(folder / "sources.json"), "source description")
    if src is not None:
        src = Path(src)
        s = f["source"]
        raw = design.setup(plan, src)
        fresh, source = rows.source(raw, src)
        check(
            len(fresh) == len(snapshot) and jsonstr(fresh) == jsonstr(snapshot),
            "source values, types or row order",
        )
        check(source["sha256"] == s["sha256"], "source file changed")
        check(
            set(s["files"])
            == {k for k in ("task.md", "case.json", "dictionary.json") if (src / k).is_file()},
            "input files added or removed",
        )
        for k, digest in s["files"].items():
            check(rows.sha(src / k) == digest, "changed " + k)
        check(
            contract.equivalent(case, rows.get(src / "case.json") if (src / "case.json").is_file() else {}),
            "case differs from original work order",
        )
        if s.get("mirror"):
            check(rows.sha(src / s["mirror"]["input"]) == s["mirror"]["sha256"], "mirror changed")
        check(design.plans(raw, source["fields"]) == c, "effective analysis rules")
        if s.get("companion") or s.get("mirror"):
            import sources

            source["files"] = s["files"]
            sources.inspect_source(raw, c, src, fresh, source)
            for key in ("mirror", "companion"):
                check(contract.equivalent(source.get(key), s.get(key)), "source comparison changed: " + key)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        evidence = crosscheck.check(f, log, c, snapshot)
    crosscheck.verify_tables(folder, f, log, c, snapshot)
    conclusions = [item["conclusion"] for item in f["items"]]
    expected = interpret.render(plan, f, c)
    check([v["conclusion"] for v in f["items"]] == conclusions, "saved conclusions")
    check((folder / "report.md").read_text("utf-8") == expected, "report differs from the numeric record")
    result, meta = projection.build(f, plan, case)
    check(contract.equivalent(rows.get(folder / "result.json"), result), "field mapping or result")
    if f["figure"]:
        from PIL import Image

        for p in [f["figure"]] + [v["panel"] for v in f["items"] if "panel" in v]:
            with Image.open(folder / p) as im:
                im.load()
                check(
                    im.format == "PNG"
                    and im.width >= 600
                    and im.height >= 260
                    and im.convert("L").getextrema()[0] < 200,
                    "PNG",
                )
    errors, notes = checklist(folder, case, f, plan, meta)
    if any("条件性估计" in (z.get("independence_basis") or "") for z in c):
        notes.append("分析单位、独立性和抽样范围尚需与采集记录核对。")
    if any(any(x in str(z.get(k, "")) for x in ["待核", "未给出"]) for z in c for k in ["x_unit", "unit"]):
        notes.append("存在未确认的单位，仅按原表刻度解释。")
    return dict(
        status=f["status"],
        checks=evidence,
        against_input=src is not None,
        contract_errors=errors,
        review=notes,
        projection=meta,
        figure_error=f.get("figure_error"),
        scope="Raw partition, independent summary / effect checks, applicable analytic inference checks, report regeneration, field projection and PNG decoding. Re-run for resampling. Human review of design, mappings and scientific meaning remains necessary.",
    )


def replay_check(folder, src):
    """Rebuild separately on this machine. Compare rendered pixels too, not just file types."""
    if not src.is_dir():
        raise ValueError("recompute requires the original input directory")
    info = verify(folder, src)
    with tempfile.TemporaryDirectory(prefix="stat-replay-") as temp:
        stage = Path(temp)
        build(rows.get(folder / "plan.json"), src, stage)
        matches = []

        def comparable(a, b):
            if isinstance(a, dict) and isinstance(b, dict):
                return a.keys() == b.keys() and all(comparable(a[k], b[k]) for k in a)
            if isinstance(a, list) and isinstance(b, list):
                return len(a) == len(b) and all(comparable(t, u) for t, u in zip(a, b))
            if type(a) == type(b) == float:
                return math.isclose(a, b, rel_tol=1e-10, abs_tol=1e-300)
            return contract.equivalent(a, b)

        for p in sorted(stage.iterdir()):
            if not p.is_file():
                continue
            saved = folder / p.name
            if p.suffix == ".json":
                same = comparable(rows.get(p), rows.get(saved))
            elif p.suffix == ".png":
                from PIL import Image

                with Image.open(saved) as a, Image.open(p) as b:
                    same = a.size == b.size and a.convert("RGBA").tobytes() == b.convert("RGBA").tobytes()
            else:
                same = p.read_text("utf8") == saved.read_text("utf8")
            if not same:
                raise ValueError(
                    "rebuild differs in "
                    + p.name
                    + ". Check package versions, input, fonts and saved files. Review in a new directory."
                )
            matches.append(p.name)
        for module in MODULES:
            if rows.sha(stage / "code" / module) != rows.sha(folder / "code" / module):
                raise ValueError("different code version: " + module)
        info["recomputed"] = matches
    return info


def save_code(dest, plan):
    folder = Path(__file__).resolve().parent
    (dest / "code").mkdir()
    for name in MODULES:
        shutil.copyfile(folder / name, dest / "code" / name)
    (dest / "run.py").write_text(RUN, encoding="utf8")
    rows.put(dest / "plan.json", plan)


def build(plan, src, dest):
    case = rows.get(src / "case.json") if (src / "case.json").is_file() else {}
    if not isinstance(case, dict):
        raise ValueError("case.json must contain a JSON object")
    f, data, obs, configs = analysis.analyse(plan, src)
    f["case_id"] = case.get("case_id", plan["input"])
    save_code(dest, plan)
    rows.put(dest / "case-input.json", case)
    rows.put(dest / "snapshot.json", obs)
    rows.put(dest / "rules.json", configs)
    rows.put(dest / "sources.json", f["source"])
    f["versions"]["sqlite"] = sqlite3.sqlite_version
    if plan.get("figure", True):
        try:
            import charts
            import matplotlib
            import PIL

            f["versions"].update(matplotlib=matplotlib.__version__, Pillow=PIL.__version__)
            charts.draw(plan, f, data, dest)
        except Exception as ex:
            f.update(figure_error=type(ex).__name__ + " " + str(ex), status="partial", figure=None)
            for v in f["items"]:
                v.pop("panel", None)
            for path in dest.glob("*.png"):
                path.unlink()
    ledger(dest, f, configs, data, obs)
    for _ in range(2):
        text = interpret.render(plan, f, configs)
        (dest / "report.md").write_text(text, encoding="utf8")
        rows.put(dest / "facts.json", f)
        f = rows.get(dest / "facts.json")
        result, meta = projection.build(f, plan, case)
        rows.put(dest / "result.json", result)
        errors, _ = checklist(dest, case, f, plan, meta)
        if not errors:
            break
        f.update(contract_errors=errors, status="partial")
    report = verify(dest, src, sealed=False)
    rows.put(dest / "verification.json", report)
    return report


def allowed(k):
    return k in {
        "case-input.json",
        "run.py",
        "plan.json",
        "snapshot.json",
        "sources.json",
        "rules.json",
        "audit.json",
        "facts.json",
        "records.csv",
        "analysis.csv",
        "report.md",
        "figure.png",
        "result.json",
        "verification.json",
        "failure.json",
    } or (k in {"code/" + s for s in MODULES} or k in {f"panel-{i:02}.png" for i in range(1, 16)})


def owned(dest, strict=False):
    manifest = dest / "manifest.json"
    if not manifest.exists():
        if strict:
            raise ValueError("manifest missing")
        return set()
    if manifest.is_symlink():
        raise ValueError("manifest symlink")
    current = rows.get(manifest)
    if current.get("producer") != ID:
        raise ValueError("another manifest in output directory. Use an empty directory")
    names = set(current["files"])
    if names != {"failure.json"}:
        required = {"code/" + s for s in MODULES} | {
            "run.py",
            "plan.json",
            "case-input.json",
            "snapshot.json",
            "rules.json",
            "sources.json",
            "facts.json",
            "report.md",
            "result.json",
            "records.csv",
            "analysis.csv",
            "audit.json",
            "verification.json",
        }
        if required - names:
            raise ValueError("incomplete manifest " + str(sorted(required - names)))
    for k, h in current["files"].items():
        p = dest / k
        if (
            not allowed(k)
            or p.is_symlink()
            or not p.resolve().is_relative_to(dest.resolve())
            or not p.is_file()
            or rows.sha(p) != h
        ):
            raise ValueError(
                "changed or missing " + k + ". Preserve your edits and use a new output directory"
            )
    return set(current["files"]) | {"manifest.json"}


def publish(stage, out):
    """Check every collision first. Copy on the destination filesystem, roll back on failure."""
    files = {p.relative_to(stage).as_posix(): rows.sha(p) for p in stage.rglob("*") if p.is_file()}
    if not files or not all(allowed(k) for k in files):
        raise ValueError("unknown delivery file")
    rows.put(
        stage / "manifest.json",
        dict(
            producer=ID,
            files=files,
            utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            command="python -B run.py INPUT_DIR NEW_OUTPUT_DIR",
        ),
    )
    out.mkdir(exist_ok=True, parents=True)
    before = owned(out)
    if (out / "code").is_symlink():
        raise ValueError("refuse symlink in output")
    for k in files:
        p = out / k
        if p.is_symlink() or p.exists() and k not in before:
            raise ValueError("preserving existing " + k + "; use a new directory via --out")
    with tempfile.TemporaryDirectory(prefix=".update-", dir=out) as temp:
        temp = Path(temp)
        backup = temp / "backup"
        ready = temp / "ready"
        shutil.copytree(stage, ready)
        moved = []
        done = []
        try:
            for k in sorted(before):
                (backup / k).parent.mkdir(exist_ok=True, parents=True)
                (out / k).replace(backup / k)
                moved.append(k)
            for k in [*files, "manifest.json"]:
                (out / k).parent.mkdir(exist_ok=True, parents=True)
                (ready / k).replace(out / k)
                done.append(k)
            owned(out, strict=True)
        except BaseException:
            for k in done:
                (out / k).unlink(missing_ok=True)
            for k in moved:
                (backup / k).replace(out / k)
            raise


def run(plan, src, out, *, mapping_only=False):
    src = Path(src).resolve()
    out = Path(out).resolve()
    if out == src or src.is_relative_to(out):
        raise ValueError("input and output directories must be separate")
    with tempfile.TemporaryDirectory(prefix="stat-") as tmp:
        stage = Path(tmp)
        try:
            report = build(plan, src, stage)
        except Exception as e:
            # An earlier good delivery is never replaced by a failed attempt.
            if not out.exists() or not any(out.iterdir()):
                with tempfile.TemporaryDirectory(prefix="failure-") as error:
                    error = Path(error)
                    rows.put(
                        error / "failure.json",
                        dict(
                            status="failed",
                            reason=type(e).__name__ + " " + str(e),
                            input=plan.get("input"),
                            method=plan.get("method"),
                            recovery="Inspect the source and correct the plan. Re-run in the same directory.",
                        ),
                    )
                    publish(error, out)
            raise
        if report["contract_errors"] and (out / "verification.json").is_file():
            before = rows.get(out / "verification.json")
            if not before.get("contract_errors") and (out / "case-input.json").is_file():
                same_case = rows.get(out / "case-input.json") == rows.get(stage / "case-input.json")
                if mapping_only or same_case:
                    raise ValueError(
                        "The proposed run would remove or break required fields. Kept the earlier delivery. "
                        "Inspect it with check or use --out for a separate analysis. "
                        + str(report["contract_errors"])[:500]
                    )
        publish(stage, out)
    return report
