"""Exercise the contract checker in each local work. Python 3.10+, no network."""
from pathlib import Path
from tempfile import TemporaryDirectory
import importlib.util
import json
import sys


def check_clean(entry):
    """Rebuild the example, check the original units, then undo each corruption in isolation."""
    import csv
    import subprocess

    cli = [sys.executable, "-B", "-X", "utf8", str(entry / "scripts/clean.py")]
    source = entry / "example/input"

    def run(*args, expected=0):
        result = subprocess.run([*cli, *args], capture_output=True, timeout=60)
        if result.returncode != expected:
            raise AssertionError((args[0], result.returncode, result.stderr.decode("utf8", "replace")[:200]))
        return result

    with TemporaryDirectory() as td:
        out = Path(td) / "clean"
        run("run", entry / "example/plan.json", source, out, "--verify")
        with (out / "cleaned.csv").open(encoding="utf8", newline="") as f:
            rows = list(csv.DictReader(f))
        if len(rows) != 9 or [r["v"] for r in rows[:3]] != ["-999", "", "0"]:
            raise AssertionError("A converted value, missing code or zero was lost")
        summary = json.loads((out / "summary.json").read_bytes())
        if summary["input_rows"] != 10 or summary["review_rows"] != 3:
            raise AssertionError("Check row counts")
        with (out / "lineage.csv").open(encoding="utf8", newline="") as f:
            if len(list(csv.DictReader(f))) != 40:
                raise AssertionError("Incomplete cell mapping")
        mutations = [
            ("cleaned.csv", b",-999,mV", b",,mV"),
            ("review.csv", b"1201", b"1200"),
            ("lineage.csv", b"one.csv,2,", b"one.csv,3,"),
            ("quality.md", "10 行".encode(), "11 行".encode()),
            ("result.json", b'"partial"', b'"complete"'),
            ("input/one.csv", b"0.999", b"0.998"),
        ]
        for name, old, new in mutations:
            path = out / name
            original = path.read_bytes()
            changed = original.replace(old, new, 1)
            if changed == original:
                raise AssertionError("Mutation missing in " + name)
            try:
                path.write_bytes(changed)
                run("verify", out, "--against", source, expected=2)
            finally:
                path.write_bytes(original)
        run("verify", out, "--against", source)

        second = Path(td) / "series"
        run("run", entry / "example/series/plan.json", entry / "example/series/input", second, "--verify")
        stats = json.loads((second / "summary.json").read_bytes())
        if (stats["input_rows"], stats["output_rows"], stats["review_rows"]) != (11, 10, 5):
            raise AssertionError("Check the storage and QC example")
        if stats["conflict_groups"] != 1 or len(stats["rounding_conflicts"]) != 1:
            raise AssertionError("A real conflict was lost during rounding")
        with (second / "results/measurements.csv").open(encoding="utf8", newline="") as f:
            rows = list(csv.DictReader(f))
        if [r["v"] for r in rows[:4]] != ["20.00", "10.00", "20.00", "20.00"]:
            raise AssertionError("Temperature, spread or duplicate handling")
        if rows[5]["v"] or rows[6]["v"] != "0.00" or rows[-1]["v"] != "25.00":
            raise AssertionError("Missing, true zero or statistic-specific limit")


def check_plots(entry):
    """Exercise real result bindings without loading the rendering dependencies."""
    from bindings import equal_fields
    expected = {"plot": {"file": "sample/figure.pdf", "n": 3}, "medians": [2, 5]}
    equal_fields(expected, json.loads(json.dumps(expected)))
    for changed in [
        {"medians": [2, 5]},
        dict(expected, plot={"file": "other/figure.pdf", "n": 3}),
        dict(expected, plot={"file": "sample/figure.pdf", "n": "3"}),
        dict(expected, plot={"file": "sample/figure.pdf"}),
        dict(expected, medians=[2]),
        dict(expected, medians=[2, 4]),
    ]:
        try:
            equal_fields(expected, changed)
        except ValueError:
            continue
        raise AssertionError("stale plot reference or value accepted")


def check_analysis(entry):
    """Verify keyed readings and a recomputed statistical result using the new API."""
    spec = importlib.util.spec_from_file_location("analysis_replay_audit", entry / "audit.py")
    audit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(audit)
    target = {"test": {"n": 2, "difference": 1.0}}
    by_id = {"01": {"value": 2.0}, "02": {"value": 1.0}}
    valid_rows = "id,value\n02,1\n01,2\n"
    with TemporaryDirectory() as td:
        root = Path(td)
        table = root / "rows.csv"
        case = root / "case.json"
        contract = {"result.json": {"test": ["n", "difference"]}, "rows.csv": ["id", "value"]}
        case.write_text(json.dumps({"case_id": "sample", "output_contract": contract}), encoding="utf8")

        def verify(test, rows):
            data = {"case_id": "sample", "test": test}
            (root / "result.json").write_text(json.dumps(data), encoding="utf8")
            table.write_text(rows, encoding="utf8")
            audit.inspect_case(case, root)
            audit.match(data, target)
            audit.by_key(table, "id", by_id)

        verify(target["test"], valid_rows)
        for test, rows in [
            ({"n": "2", "difference": 1.0}, valid_rows),
            ({"n": 2, "difference": -1.0}, valid_rows),
            ({"n": 2}, valid_rows),
            (target["test"], "id,value\n01,2\n01,1\n"),
            (target["test"], "id,value\n1,2\n02,1\n"),
            (target["test"], "id,value\n01,1\n02,2\n"),
        ]:
            try:
                verify(test, rows)
            except ValueError:
                continue
            raise AssertionError("inconsistent results or sample keys accepted")


def check_stats(entry):
    """Check the live statistical field mapper and typed output contract."""
    filename = "contract.py" if entry.name == "evidence-stats" else "verify.py"
    module = importlib.util.spec_from_file_location("statistics_contract", entry / filename)
    v = importlib.util.module_from_spec(module)
    module.loader.exec_module(v)
    fields = {"counts": "$groups.*.n", "difference": "$estimate", "interval": "$ci"}
    source = {"groups": [{"n": 3}, {"n": 4}], "estimate": 1.5, "ci": [-0.25, 3.25]}
    row = dict(v.project(fields, source), case_id="example")
    if row != {"case_id": "example", "counts": [3, 4], "difference": 1.5, "interval": [-0.25, 3.25]}:
        raise AssertionError("incorrect projection")
    spec = {"counts": "integer[2]", "difference": "number", "interval": "number[2]"}
    with TemporaryDirectory() as d:
        work = Path(d)
        case = work / "case.json"
        case.write_text(json.dumps({"case_id": "example", "output_contract": spec}), encoding="utf8")
        def validate(data):
            (work / "result.json").write_text(json.dumps(data), encoding="utf8")
            v.contract(case, work)
        validate(row)
        for damaged in (
            dict(row, case_id="other"), dict(row, counts=[True, 4]),
            dict(row, counts=[3]), dict(row, difference="1.5"),
            dict(row, interval=[-0.25, None]), {k: x for k, x in row.items() if k != "difference"},
        ):
            try:
                validate(damaged)
            except ValueError:
                continue
            raise AssertionError("invalid statistical output accepted")


def check(entry):
    module=importlib.util.spec_from_file_location("delivery",entry/"verify_result.py")
    v=importlib.util.module_from_spec(module)
    module.loader.exec_module(v)
    with TemporaryDirectory() as td:
        work=Path(td)
        output=work/"out"
        output.mkdir()
        case=work/"case.json"
        def accepts(spec,result):
            case.write_text(json.dumps(dict(case_id="lab",output_contract=spec)),encoding="utf8")
            (output/"result.json").write_text(json.dumps(dict(case_id="lab",**result)),encoding="utf8")
            try:
                v.check(case,output)
            except ValueError:
                return False
            return True
        item=dict(type="object",required=["seconds"],properties=dict(seconds=dict(type="integer",minimum=1)))
        spec=dict(properties=dict(pages=dict(type="array",minItems=1,items=item)),required=["pages"])
        if entry.name == "template-transfer":
            # Its current schema expects content_map, plus a real pair of named artifacts.
            case.write_text(json.dumps(dict(case_id="lab", output_contract=dict(
                properties={"content_map":spec["properties"]["pages"]}, required=["content_map"]
            ))), encoding="utf8")
            files = v.preflight(case)["files"]
            for name in files.values():
                (output/name).write_bytes(b"deliberately malformed")
            def problems(rows):
                data = dict(case_id="lab", status="complete", content_map=rows, **files)
                (output/"result.json").write_text(json.dumps(data), encoding="utf8")
                try:
                    v.check(case, output)
                except ValueError as err:
                    return set(str(err).split(" | "))
                raise AssertionError("damaged files accepted")
            broken = {"invalid PPTX container editable_source", "invalid PDF header export_artifact"}
            if problems([{"seconds":1}]) != broken:
                raise AssertionError("expected a valid content_map and two damaged artifacts")
            for rows in ([],[{}],[{"seconds":True}],[{"seconds":0}]):
                if not any("content_map" in message for message in problems(rows) - broken):
                    raise AssertionError("bad content_map accepted")
            return
        if not accepts(spec,dict(pages=[dict(seconds=1)])):
            raise AssertionError("valid example rejected")
        for pages in ([],[{}],[dict(seconds=True)],[dict(seconds=0)]):
            if accepts(spec,dict(pages=pages)):
                raise AssertionError("invalid page accepted")
        for k,name in [("editable_source","invalid.pptx"),("export_artifact","invalid.pdf")]:
            (output/name).write_bytes(b"deliberately malformed")
            if accepts([k],{k:name}):
                raise AssertionError("broken document accepted")


if __name__=="__main__":
    entries=sorted(f.parent for f in Path(__file__).resolve().parent.glob("*/SKILL.md"))
    if len(entries)!=11:
        raise SystemExit("expected nine current entries and two historical entries")
    for folder in entries:
        sys.path.insert(0, str(folder))
        try:
            if folder.name == "aggregate-clean":
                check_clean(folder)
            elif folder.name == "analysis-replay":
                check_analysis(folder)
            elif folder.name in ("unitwise-stats", "evidence-stats"):
                check_stats(folder)
            elif folder.name == "evidence-plots":
                check_plots(folder)
            else:
                check(folder)
        finally:
            sys.path.pop(0)
        print(folder.name,"valid example accepted, 6 invalid examples rejected")
