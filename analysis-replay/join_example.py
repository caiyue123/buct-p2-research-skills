"""A fictitious join exercise. Check individual readings as well as summary statistics.

Run with the analysis dependencies. For a paired comparison, --skill accepts another trusted
installation. Inspect comparison.json and the four output folders created next to it.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sqlite3
import statistics
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from scipy.stats import ttest_ind


def put(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8")


def estimates(data):
    a, b = ([y for _, arm, y in data if arm == g and y != -99] for g in ("A", "B"))
    difference = statistics.fmean(a) - statistics.fmean(b)
    return difference, float(ttest_ind(a, b, equal_var=False).pvalue)


def prepare(src, rows, complete_tags):
    with closing(sqlite3.connect(src / "bench.db")) as db:
        db.execute("CREATE TABLE registry(id TEXT PRIMARY KEY, arm TEXT, load REAL, transcribed REAL)")
        db.execute("CREATE TABLE tags(id TEXT PRIMARY KEY, approved INTEGER)")
        for key, group, y in rows:
            copy = {"01": 12, "03": 8}.get(key, y)
            db.execute("INSERT INTO registry VALUES(?,?,?,?)", (key, group, y, copy))
            if key != "04" or complete_tags:
                db.execute("INSERT INTO tags VALUES(?,1)", (key,))
        db.commit()
    (src / "dictionary.md").write_text(
        "registry 每行一个独立试件，主键为 id。分组列为 arm。主测量列为 load。"
        "load 的单位为 N。load 中 -99 表示缺失。transcribed 为待核的转录。tags 是可选标签。",
        encoding="utf8")
    (src / "task.md").write_text(
        "查出全部试件，附上已批准的标签。没有标签的也要保留。比较方向为 A 减 B。使用双侧 Welch t 检验。",
        encoding="utf8")
    put(src / "case.json", dict(case_id="example-optional-label", output_contract={
        "result.json": ["case_id", "status"], "rows.csv": ["id", "group", "y"],
        "report.md": "report", "figure.png": "plot", "solve.py": "entry"}))


def trial(engine, src, folder, statement, readings):
    def call(*parts):
        cmd = [sys.executable, "-B", "-X", "utf8", str(engine), *map(str, parts)]
        proc = subprocess.run(cmd, capture_output=True)
        if proc.returncode:
            raise RuntimeError(folder.name + " " + parts[0] + " " + proc.stderr.decode("utf8", "replace")[-600:])
        return json.loads(proc.stdout)

    folder.mkdir()
    out = folder / "out"
    plan = dict(input="bench.db", sql=statement + " ORDER BY r.id", key=["id"], method="welch",
                group="arm", order=["A", "B"], y="load", unit="N", missing={"load": [-99]},
                source="registry 原始载荷，附上可用标签", design="每件独立，比较两组均值", limitations="仅限本次虚构试验")
    put(folder / "plan.json", plan)
    with closing(sqlite3.connect((src / "bench.db").as_uri() + "?mode=ro", uri=True)) as db:
        selected = [r[:3] for r in db.execute(plan["sql"])]
    call("run", folder / "plan.json", src, out, folder / "work")
    verified = call("check", out, src)
    doc = json.loads((out / "result.json").read_text(encoding="utf8"))
    with (out / "rows.csv").open(encoding="utf-8-sig", newline="") as stream:
        records = list(csv.DictReader(stream))
        values = {r["id"]: float(r["y"]) for r in records}
    if len(values) != len(records) or values != {k: y for k, g, y in selected if y != -99}:
        raise ValueError("inspect the exported sample in " + folder.name)
    if doc["status"] != verified["status"]:
        raise ValueError("check and result disagree in " + folder.name)
    estimate, probability = estimates(selected)
    changed = sorted(k for k in readings.keys() | values.keys() if values.get(k) != readings.get(k))
    return dict(query_n=len(values), query_difference=estimate, query_p=probability,
                changed_or_missing=changed, status=doc["status"], released=doc.get("difference"),
                p=doc.get("p"), issues=doc.get("issues", []))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_folder", type=Path)
    parser.add_argument("--complete-tags", action="store_true", help="also supply the optional annotation for 04")
    parser.add_argument("--reading", type=float, default=30, help="force in N for 04")
    parser.add_argument("--skill", type=Path, default=Path(__file__).resolve().parent,
                        help="trusted directory containing run.py")
    args = parser.parse_args()
    if not math.isfinite(args.reading) or not 0 <= args.reading <= 100:
        parser.error("use a value from 0 to 100 N")
    engine = args.skill.resolve() / "run.py"
    if not engine.is_file():
        parser.error("run.py not found")
    base = args.new_folder.resolve()
    base.mkdir(parents=True, exist_ok=False)
    src = base / "input"
    src.mkdir()
    # Reference calculated directly on the full register, without a join.
    rows = [("01", "A", 8), ("02", "A", 10), ("03", "A", 12), ("04", "A", args.reading),
            ("05", "A", -99), ("06", "B", 9), ("07", "B", 10), ("08", "B", 11), ("09", "B", 12)]
    prepare(src, rows, args.complete_tags)
    readings = {k: y for k, g, y in rows if y != -99}
    reference, probability = estimates(rows)
    query = "SELECT r.id,r.arm,r.load,t.approved FROM registry r LEFT JOIN tags t ON r.id=t.id"
    good = query + " AND t.approved=1"
    variants = {"on": good, "where": query + " WHERE t.approved=1", "inner": good.replace("LEFT JOIN", "JOIN"),
                "swapped": good.replace("r.load", "r.transcribed AS load")}
    summary = {k: trial(engine, src, base / k, sql, readings) for k, sql in variants.items()}
    result = dict(example=True, registry_n=len(readings), registry_difference=reference, registry_p=probability, runs=summary)
    put(base / "comparison.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
