"""CLI: scan INPUT | run PLAN INPUT OUTPUT | verify OUTPUT | contract INPUT OUTPUT."""

import argparse
import csv
import json
import shutil
import sys
import tempfile
from itertools import zip_longest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audit
import contract
import engine
import report
from cells import need
from files import (
    bind_rules,
    compact,
    context,
    declared,
    digest,
    draft_plan,
    evidence_checks,
    files,
    inside,
    pin_inputs,
    preview,
    read_json,
    read_table,
    remember_groups,
    setup,
    source_specs,
    write_json,
)

MODULES = "clean cells files engine contract report audit records".split()


def make_context(case, paths, counts, root):
    ctx = dict(
        paths,
        case_id=case["case_id"],
        stats=counts,
        uncertainty=counts["uncertainty"],
        status=counts["status"],
    )
    roles = {
        contract.standard(k)
        for k, d in contract.walk(case["output_contract"])
        if d.get("type") == "array"
    }
    requested = json.dumps(read_json(root / "plan.json").get("result", {}))
    ctx["source_files"] = list(counts["sources"])
    ctx["source_counts"] = counts["sources"]
    manifest = read_json(root / "run.json").get("inputs")
    need(isinstance(manifest,dict) and set(counts["sources"]) <= set(manifest),
         "runtime manifest missing source hashes")
    ctx["source_manifest"] = [
        dict(file=name, path=name, source=name, sha256=manifest[name], rows=item["input"], **item)
        for name,item in counts["sources"].items()
    ]
    for key in ("review", "lineage", "table", "groups"):
        if key not in roles and "$" + key + "_records" not in requested:
            continue
        if key == "groups":
            ctx["groups_records"] = read_json(root / paths[key])["groups"]
        else:
            ctx[key + "_records"] = [r for _, r in read_table(root / paths[key])[1]]
    return ctx


def build(plan, source, dest, stage=False):
    p = read_json(plan)
    need(p.get("snapshot", "copy") in ("copy", "external"), "snapshot must be copy or external")
    if p.get("snapshot") == "external":
        with tempfile.TemporaryDirectory(prefix="source-", dir=dest) as folder:
            return build_from_source(p, source, dest, stage, Path(folder))
    return build_from_source(p, source, dest, stage, dest / "input")


def build_from_source(p, source, dest, stage, snapshot):
    case = read_json(source / "case.json")
    need(isinstance(case, dict) and "case_id" in case, "provide actual case_id")
    spec = {} if stage else case["output_contract"]
    paths = contract.destinations(spec, p)
    raw = p.get("sources", declared(case))
    need(isinstance(raw, list), "specify sources as an array")
    p["sources"] = source_specs(case, raw)
    names = {*context(source, case, p), *(t["path"] for t in p["sources"])}
    for name in sorted(names):
        f = inside(source, name)
        to = inside(snapshot, name, False)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, to)
        need(digest(to) == digest(f), "source changed during capture")
    need(case == read_json(snapshot / "case.json"), "case changed")
    bind_rules(snapshot, p)
    layout = setup(snapshot, case, p)
    p["key"] = layout[1]
    pin_inputs(p, layout, snapshot)
    inspection = evidence_checks(snapshot, case, p, layout[0])
    if inspection["manual"] and not stage:
        raise ValueError(
            "confirm these passages against the work order; revise plan or document in evidence: "
            + str(inspection["manual"])
        )
    data = engine.execute(p, layout)
    inspection["probes"] = engine.probe(p, *data[:2], layout[2])
    remember_groups(p, *data[:2])
    write_json(dest / "plan.json", p)
    art = report.artifacts(p, layout, data, dest, paths)
    counts = report.write_report(case, p, layout, data, art, dest, paths, inspection, spec)
    observations = audit.reconcile(dest, p, layout, data, paths, snapshot)
    (dest / "code").mkdir()
    for name in MODULES:
        shutil.copyfile(HERE / (name + ".py"), dest / "code" / (name + ".py"))
    write_json(
        dest / "run.json",
        dict(
            python=sys.version,
            inputs=files(snapshot),
            rules=digest(dest / "plan.json"),
            scripts=files(dest / "code"),
            randomness="none",
            case_id=case["case_id"],
            replay="python -B code/clean.py run plan.json "
            + ("ORIGINAL_INPUT" if p.get("snapshot") == "external" else "input")
            + " ../rerun",
            snapshot=p.get("snapshot", "copy"),
            checks=observations,
            stage=stage,
        ),
    )
    if stage:
        return dict(stage=True, manual=inspection["manual"], counts=observations)
    ctx = make_context(case, paths, counts, dest)
    obj = contract.bind(spec, ctx, p.get("result", {}),p.get("exact_result",False))
    write_json(dest / "result.json", obj)
    manual = contract.validate(case, dest, ctx)
    verification = dict(
        case_id=case["case_id"],
        status=counts["status"],
        checks=observations,
        probes=len(inspection["probes"]),
        manual_contract=manual,
        balance={k:counts[k] for k in ("input_rows","output_rows","merged","duplicate_groups","conflict_groups","review_rows","near_pairs")},
        review_causes={k:len(v) for k,v in counts["review_categories"].items()},
        paths=paths,
    )
    write_json(dest / "verification.json", verification)
    return verification


def publish(plan, source, dest, stage=False):
    need(source.is_dir() and not dest.is_relative_to(source), "output must be outside input")
    need(not dest.exists() or dest.is_dir() and not any(dest.iterdir()), "use an empty output directory")
    dest.mkdir(exist_ok=True, parents=True)
    # Use the writable mount itself. Its parent may be read-only.
    with tempfile.TemporaryDirectory(dir=dest, prefix=".check-") as t:
        build_dir = Path(t)
        status = build(plan, source, build_dir, stage)
        expected = files(build_dir)
        for f in sorted(build_dir.iterdir(), key=lambda x: x.name == "result.json"):
            need(not (dest / f.name).exists(), "output changed during write")
            f.rename(dest / f.name)
    need(files(dest) == expected, "published files changed; inspect actual output")
    return status


def first_difference(ref, actual):
    """Locate the earliest mismatch without logging raw research values."""
    try:
        if ref.suffix.lower() in (".csv", ".tsv"):
            h0, r0 = read_table(ref)
            h1, r1 = read_table(actual)
            if h0 != h1:
                return "header or column order"
            for a, b in zip_longest(r0, r1):
                if a is None or b is None:
                    return f"row count, first unmatched physical row {(a or b)[0]}"
                for k in h0:
                    if a[1][k] != b[1][k]:
                        return f"physical row {b[0]}, column {k}"
        if ref.suffix.lower() == ".json":

            def locate(a, b, prefix):
                if type(a) != type(b):
                    return prefix + " type"
                if isinstance(a, dict):
                    for k in sorted(set(a) | set(b)):
                        loc = prefix + "." + k
                        if k not in a or k not in b:
                            return loc + " missing or unexpected"
                        x = locate(a[k], b[k], loc)
                        if x:
                            return x
                elif isinstance(a, list):
                    if len(a) != len(b):
                        return prefix + " length"
                    for j, (x, y) in enumerate(zip(a, b, strict=True)):
                        point = locate(x, y, prefix + f"[{j}]")
                        if point:
                            return point
                elif a != b:
                    return prefix
                return ""

            at = locate(read_json(ref), read_json(actual), "$")
            if at:
                return at
        with ref.open("rb") as a, actual.open("rb") as b:
            for n, (x, y) in enumerate(zip_longest(a, b), 1):
                if x != y:
                    return f"file line {n} (including exact formatting)"
    except (ValueError, csv.Error, RecursionError) as e:
        return "malformed file: " + str(e)[:120]
    return "byte comparison"


def verify(dest, against=None):
    p = read_json(dest / "plan.json")
    log = read_json(dest / "run.json")
    need(not log.get("stage"), "staged artifacts require a task-specific exporter")
    external = p.get("snapshot") == "external"
    need(not external or against is not None, "external snapshot: pass --against ORIGINAL_INPUT")
    source = against if external else dest / "input"
    if against:
        for k, v in log["inputs"].items():
            need(digest(inside(against, k)) == v, "original source differs: " + k)
    case = read_json(inside(source, "case.json"))
    need(
        (not (dest / "input").exists() if external else files(dest / "input") == log["inputs"])
        and files(dest / "code") == log["scripts"]
        and digest(dest / "plan.json") == log["rules"],
        "input, code or plan differs",
    )
    paths = contract.destinations(case["output_contract"], p)
    actual = read_json(dest / paths["summary"])
    notes = contract.validate(case, dest, make_context(case, paths, actual, dest))
    with tempfile.TemporaryDirectory() as t:
        other = Path(t)
        result = build(dest / "plan.json", source, other)
        expected = files(other)
        for name, h in expected.items():
            if name == "run.json":
                continue
            actual_file = inside(dest, name)
            if h != digest(actual_file):
                raise ValueError(
                    "replay differs: " + name + ", " + first_difference(other / name, actual_file)
                )
        fresh = read_json(other / "run.json")
        for info in (fresh, log):
            info.pop("python", None)
        need(log == fresh, "runtime manifest differs")
    extra = sorted(set(files(dest)) - set(expected))
    return dict(
        replay_equal=True,
        verified_files=len(expected),
        unverified_extras=extra,
        manual_contract=notes,
        probes=result["probes"],
        checks=result["checks"],
    )


def main():
    a = argparse.ArgumentParser(description=__doc__)
    cmds = a.add_subparsers(dest="cmd", required=True)
    scan = cmds.add_parser("scan")
    scan.add_argument("input", type=Path)
    scan.add_argument("--draft", type=Path, help="new, incomplete plan outside input")
    scan.add_argument("--brief", action="store_true", help="compact field samples and file warnings")
    run = cmds.add_parser("run")
    run.add_argument("plan", type=Path)
    run.add_argument("input", type=Path)
    run.add_argument("out", type=Path)
    run.add_argument(
        "--stage", action="store_true", help="intermediate tables only, no valid result.json"
    )
    run.add_argument(
        "--verify", action="store_true", help="immediately replay delivered files against actual input"
    )
    check = cmds.add_parser("verify")
    check.add_argument("out", type=Path)
    check.add_argument("--against", type=Path)
    custom = cmds.add_parser("contract")
    custom.add_argument("input", type=Path)
    custom.add_argument("out", type=Path)
    args = a.parse_args()
    if args.cmd == "scan":
        info = preview(args.input)
        if args.draft:
            draft_plan(args.input, info, args.draft)
        return compact(info) if args.brief else info
    if args.cmd == "run":
        need(not (args.stage and args.verify), "verify requires a final delivery")
        result = publish(args.plan.resolve(), args.input.resolve(), args.out.resolve(), args.stage)
        if args.verify:
            validation = verify(args.out.resolve(), args.input.resolve())
            result.update(
                {k: validation[k] for k in ("replay_equal", "verified_files", "unverified_extras")}
            )
        return result
    if args.cmd == "verify":
        return verify(args.out.resolve(), args.against)
    notes = contract.validate(read_json(args.input / "case.json"), args.out)
    return dict(
        scope="structure only, verify artifact semantics and work order separately", manual=notes
    )


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=None if "--brief" in sys.argv else 2))
    except (ValueError, KeyError, OSError, TypeError, ArithmeticError, csv.Error) as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
