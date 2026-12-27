"""Public interface. No writes in the installed directory. No network access."""

import sys

sys.dont_write_bytecode = True
import argparse
import os
import shlex
from pathlib import Path


def split(values):
    return [v for text in values for v in text.split(",") if v != ""]


def assignments(seq):
    obj = {}
    for text in seq:
        key, sep, value = text.partition("=")
        if not key or not sep:
            raise ValueError("use column=value")
        if key in obj:
            raise ValueError("give one setting per field: " + key)
        obj[key] = value
    return obj


def contrasts(args):
    pairs = []
    for value in split(args):
        a, eq, b = value.partition("=")
        if eq and a == b:
            value = a
        if ":" in value:
            pair = value.split(":")
        elif value.count("−") == 1:
            pair = value.split("−")
        elif value.count("-") == 1:
            pair = value.split("-")
        else:
            raise ValueError("use --pairs 'B:A' 'C:A' to specify B minus A and C minus A")
        if len(pair) != 2 or not all(pair):
            raise ValueError("a comparison is first:second")
        pairs.append(pair)
    return pairs


class Command(argparse.ArgumentParser):
    def add_argument(self, *args, **kwargs):
        option = super().add_argument(*args, **kwargs)
        if option.option_strings and "action" not in kwargs:
            if not hasattr(self, "singular"):
                self.singular = {}
            for flag in option.option_strings:
                self.singular[flag] = option.dest
        return option

    def verify_roles(self, argv, mapping):
        """Avoid last-option-wins for scientific roles and supplied paths."""
        seen = set()
        flags = {**self.singular, "--subject": "pair", "--pair": "pair"}
        for arg in argv:
            if arg == "--":
                break
            dest = flags.get(arg.split("=", 1)[0])
            if dest in seen:
                guidance = (
                    " Give --x, --y and --group once each. For multiple outcomes use --outcomes COLUMN=UNIT COLUMN=UNIT instead of --y."
                    if dest == "y"
                    else ""
                )
                raise ValueError(
                    "give --" + dest.replace("_", "-") + " only once, including aliases." + guidance
                )
            if dest:
                seen.add(dest)
        keys = [v.partition("=")[0] for v in mapping]
        if len(set(keys)) != len(keys):
            raise ValueError("give each output field just once in --map")

    def error(self, message):
        self.exit(
            2,
            "Invalid command: "
            + message
            + "\n"
            + "Use inspect to see actual input names. Call METHOD --input FILE --y FIELD with only the design options you need. "
            + "The program writes result.json, report.md, figure.png and run.py. See stats.py --help for all flags.\n",
        )


def parser():
    p = Command(
        description="inspect [ROOT] | METHOD --input FILE --y FIELD ... | PLAN.json [ROOT OUT] | check [OUT ROOT] | map --map name=path",
        epilog="Methods: describe, welch, paired, student, welch_anova, anova, kruskal, mannwhitney, categorical, pearson, spearman, linear, ols. JSON plans support jobs, SQL parameters, bounds, families and nested field projection.",
        allow_abbrev=False,
    )
    p.add_argument("action", nargs="?", default="run")
    p.add_argument("dirs", nargs="*")
    p.add_argument("--root", "--input-dir", default="/input", help="directory with real inputs")
    p.add_argument("--out", "--output", "--output-dir", default="/app/output")
    p.add_argument("--plan")
    p.add_argument(
        "--dictionary", help="optional path check for INPUT_DIR/dictionary.json, read automatically"
    )
    p.add_argument("--input", "--source", "--data", help="relative data file under the input directory")
    p.add_argument(
        "--order",
        "--group-order",
        "--groups-labels",
        nargs="+",
        action="extend",
        help="actual group labels in reporting order",
    )
    p.add_argument("--y", "--variable", "--outcome", "--response", help="measurement / outcome column")
    p.add_argument("--group", "--group-by", "--groups", help="column with condition or stratum labels")
    p.add_argument("--adjust", "--covariates", nargs="+", action="extend", help="numeric adjustment columns")
    p.add_argument("--case-id", "--case_id", help="optional identity check against case.json")
    p.add_argument("--map", nargs="+", action="extend", default=[], metavar="NAME=PATH")
    subject = p.add_mutually_exclusive_group()
    subject.add_argument("--pair", help="column matching subjects in a paired design")
    subject.add_argument("--subject", dest="pair", help="alias for --pair in a paired design")
    for k in ("summary", "n", "avg", "mean", "sd", "ci", "fisher"):
        p.add_argument(
            "--" + k,
            action="append_const",
            dest="display",
            const=k,
            help="print a short numerical review too" if k == "summary" else argparse.SUPPRESS,
        )
    p.add_argument("--no-figure", action="store_true")
    p.add_argument(
        "--source-only",
        action="store_true",
        default=None,
        help="do not check other flat files when analyzing a keyed table",
    )
    p.add_argument(
        "--recompute",
        action="store_true",
        help="check command only: fresh rebuild, compare numerical evidence, text and decoded figure pixels in the same environment",
    )
    for k in (
        "method",
        "table",
        "sql",
        "x",
        "x-unit",
        "unit-id",
        "mirror",
        "id",
        "basis",
        "title",
        "design",
        "notes",
        "independence-basis",
        "pool-basis",
        "posthoc",
        "covariance",
        "equal-variance-basis",
        "replicates",
        "replicate-basis",
        "incomplete-pairs",
        "pair-exclusion-basis",
        "duplicates",
        "number-format",
        "cluster-basis",
        "p-method",
        "permutation-basis",
    ):
        p.add_argument("--" + k)
    for k in (
        "key",
        "factors",
        "cluster-by",
        "contrasts",
        "outcomes",
        "missing",
        "numeric-missing",
        "include",
        "labels",
        "names",
    ):
        p.add_argument("--" + k, nargs="+", action="extend")
    p.add_argument(
        "--unit", "--units", "--y-unit", nargs="+", help="one y unit or several column=unit options"
    )
    p.add_argument(
        "--pairs", nargs="+", action="extend", dest="contrasts", help="A:B C:B for A minus B and C minus B"
    )
    p.add_argument("--no-pairwise", action="store_true")
    p.add_argument("--alpha", type=float)
    p.add_argument("--seed", type=int)
    p.add_argument("--permutations", type=int)
    return p


def compile_plan(args):
    op = args.action
    root = Path(args.root)
    out = Path(args.out)
    if args.plan or op.lower().endswith(".json") or op in ("run", "map", "project") and args.dirs:
        path = Path(args.plan or (args.dirs.pop(0) if op in ("run", "map", "project") else op))
        if len(args.dirs) > 2:
            raise ValueError("use PLAN.json INPUT_DIR OUTPUT_DIR")
        if args.dirs:
            root = Path(args.dirs[0])
        if len(args.dirs) > 1:
            out = Path(args.dirs[1])
        import rows

        plan = rows.get(path)
    elif op in ("map", "project"):
        import rows

        plan = rows.get(out / "plan.json")
        if not args.map:
            raise ValueError("use map --map field=path")
    else:
        if args.dirs:
            raise ValueError("unexpected argument " + str(args.dirs))
        plan = {}
        if op not in ("run", "analyse", "analyze"):
            plan["method"] = op
        elif args.method:
            plan["method"] = args.method
    reserved = {
        "root",
        "out",
        "action",
        "dictionary",
        "dirs",
        "plan",
        "no_figure",
        "no_pairwise",
        "display",
        "map",
        "case_id",
        "recompute",
    }
    if args.dictionary:
        supplied = Path(args.dictionary)
        if not supplied.is_absolute():
            supplied = root / supplied
        actual = root / "dictionary.json"
        if not actual.is_file() or supplied.resolve() != actual.resolve():
            raise ValueError(
                "Only dictionary.json in "
                + str(root)
                + " is read automatically. Review other dictionaries and translate rules explicitly."
            )
    for k, t in vars(args).items():
        if t is None or k in reserved:
            continue
        if k in ("adjust", "factors", "order", "cluster_by", "key"):
            t = split(t)
        if k == "contrasts":
            t = contrasts(t)
        if k in ("outcomes", "labels", "names"):
            t = assignments(t)
        if k == "unit":
            if len(t) == 1 and not any(
                t[0].startswith(str(f) + sep) for f in [args.x, args.y] if f for sep in (":", "=")
            ):
                t = t[0]
            else:
                k = "units"
                t = assignments([value.replace(":", "=", 1) if "=" not in value else value for value in t])
        if k in ("include", "missing", "numeric_missing"):
            single = [s for s in t if "=" not in s]
            entries = {}
            for s in t:
                if "=" in s:
                    column, _, values = s.partition("=")
                    if not column or not values:
                        raise ValueError("use column=code or column=code1,code2")
                    if column in entries and k == "include":
                        raise ValueError("give one include list per field, e.g. site=A,B")
                    entries.setdefault(column, []).extend(values.split(","))
            tags = split(single)
            if tags:
                if k == "include" or not args.y or args.action == "categorical":
                    raise ValueError("give the field, e.g. --missing rating=NA,NULL or --include site=A,B")
                for col in [args.y, args.x, *split(args.adjust or [])]:
                    if col:
                        entries.setdefault(col, []).extend(tags)
            if k == "include":
                t = entries
            else:
                import design

                t = design.combine_codes(plan.get(k, {}), entries)
        if k == "covariance" and t.lower() == "hc3":
            t = "HC3"
        if k == "method" and "method" in plan and plan[k] != t:
            raise ValueError("ambiguous method")
        plan[k] = t
    if args.no_figure:
        plan["figure"] = False
    if args.no_pairwise:
        if plan.get("method") in ("anova", "welch_anova", "welch-anova") or "jobs" in plan:
            plan["pairwise"] = False
        else:
            print("This method does not do post hoc contrasts.")
    if "method" in plan:
        plan["method"] = plan["method"].lower().replace("-", "_")
        names = {
            "pearsonr": "pearson",
            "spearmanr": "spearman",
            "welch_t": "welch",
            "paired_t": "paired",
            "oneway_welch": "welch_anova",
            "welch_oneway": "welch_anova",
            "linear_regression": "ols",
            "mann_whitney": "mannwhitney",
            "kruskal_wallis": "kruskal",
        }
        plan["method"] = names.get(plan["method"], plan["method"])
    if plan.get("method") == "paired" and args.contrasts and plan.get("pair") and plan.get("order"):
        if plan.get("contrasts") != [plan["order"]]:
            raise ValueError(
                "paired comparison conflicts with --order. Use --pair SUBJECT_COLUMN and a single --order FIRST SECOND"
            )
        print("Paired difference confirmed by --order. The identical contrast does not define matching.")
        plan.pop("contrasts")
    if args.display:
        m = plan.get("method")
        if "jobs" in plan or "outcomes" in plan or op in ("map", "project") or not m:
            raise ValueError(
                "Display options require a single new analysis. See facts.json for multiple results."
            )
        if "fisher" in args.display and (m != "pearson" or plan.get("cluster_by")):
            raise ValueError(
                "--fisher displays the Fisher z interval for the overall Pearson r only. It never selects a test."
            )
        if m == "categorical" and set(args.display) & {"mean", "avg", "sd"}:
            raise ValueError("Means and standard deviations are undefined for arbitrary category labels")
        if "ci" in args.display and m == "describe" and not plan.get("independence_basis"):
            raise ValueError(
                "For descriptive mean intervals give the independence basis. Read groups.*.mean_ci in facts.json."
            )
    if plan.get("method") == "welch" and len(plan.get("order", [])) > 2 and args.contrasts:
        print(
            "Welch with 3+ ordered groups and pairwise contrasts uses welch_anova plus individual Welch comparisons."
        )
        plan["method"] = "welch_anova"
    if (
        plan.get("method") in ("anova", "welch_anova")
        and args.order
        and args.group
        and not args.plan
        and not args.action.lower().endswith(".json")
        and args.action not in ("run", "map", "project")
        and plan.get("pairwise", True)
        and not plan.get("contrasts")
    ):
        import sources

        parsed = sources.directions(root, plan["order"])
        if parsed:
            line, pairs = parsed
            plan["contrasts"] = pairs
            message = (
                f"按制定分析计划时 task.md 第 {line} 行列出的全部比较方向和顺序计算，"
                + "、".join(a + "−" + b for a, b in pairs)
                + "。复用计划前须核对新任务。"
            )
            print(message, "如含义不符请显式指定 --pairs。")
            plan["notes"] = (plan.get("notes", "") + " " + message).strip()
    if "method" not in plan and "jobs" not in plan:
        raise ValueError("Choose a method. See --help")
    for k in ("input", "mirror"):
        if isinstance(plan.get(k), str) and Path(plan[k]).is_absolute():
            target = Path(plan[k]).resolve()
            if not target.is_relative_to(root.resolve()):
                raise ValueError(
                    "Use a filename relative to "
                    + str(root)
                    + " for --"
                    + k
                    + ". Check the path with inspect."
                )
            plan[k] = target.relative_to(root.resolve()).as_posix()
    import projection

    return projection.add_mapping(plan, args.map), root, out


def show(info, dest, root):
    import contract
    import projection
    import rows

    facts = rows.get(dest / "facts.json")
    print(
        "Output",
        dest,
        "| case_id",
        facts["case_id"],
        "|",
        info["status"],
        "| checked source partitions, effects and saved files",
    )
    print(
        "Source",
        facts["source"]["source"],
        "| n =",
        facts["source"]["n_input"],
        "| mirror",
        (facts["source"].get("mirror") or {}).get("matched", "not requested"),
    )
    extra = facts["source"].get("companion")
    if extra:
        if extra["status"] == "matched":
            print(
                "Cross-checked",
                extra["input"],
                ":",
                extra["matched"],
                "rows,",
                len(extra["columns"]),
                "columns by",
                extra["key"],
                "including multiplicity. Values agree. Verify common origin against the task.",
            )
        else:
            print(
                "REVIEW",
                extra.get("input", "other source"),
                extra["status"],
                extra["reason"][:280],
                "If a matching export is required, resolve discrepancies before delivery.",
            )
    for v in facts["items"][:8]:
        print(
            v["id"], v["method"], v["y"], "n=", v["n"], "order=", str(v["order"])[:90], v["conclusion"][:260]
        )
        if v["issues"]:
            print("Review", str(v["issues"])[:400])
        if v.get("comparisons"):
            actual = [p["order"] for p in v["comparisons"] if p.get("order")]
            print("实际相减方向与顺序", "、".join(a + "−" + b for a, b in actual)[:420], "请与题面逐项比对。")
            import sources

            parsed = sources.directions(root, v["order"])
            if parsed and parsed[1] != actual:
                print(
                    "REVIEW 方向或次序与工单文字不一致，核对后决定是否改用 --pairs",
                    *[a + ":" + b for a, b in parsed[1]],
                )
        if v["method"] in ("paired", "welch", "student", "mannwhitney"):
            import sources

            sources.order_review(root, v["order"])
        if v["method"] == "ols":
            import sources

            controls = v.get("controls") or []
            print(
                "实际模型",
                v["y"],
                "~",
                v["x"],
                "| controls",
                str(controls)[:320],
                "| covariance",
                v.get("covariance"),
            )
            sources.model_review(root, [v["x"], v["y"], *controls])
    if info.get("figure_error"):
        print("Figure error", info["figure_error"])
    if info.get("recomputed"):
        print("Separate rebuild matched", ", ".join(info["recomputed"]), "and all code modules")
    print("result.json", str(info["projection"]["mapping"])[:1400])
    if info["review"]:
        print("Check manually", str(info["review"])[:350])
    if info["projection"]["alternatives"]:
        print("MANUAL MAPPING CONFLICT. Check the task. Keep only intended overrides.")
        current = rows.get(dest / "result.json")
        env = projection.scope(facts)
        for field, suggested in list(info["projection"]["alternatives"].items())[:6]:
            try:
                candidate = contract.project(suggested, env)
            except ValueError:
                continue
            print(
                field,
                ": manual",
                str(current.get(field, "<unassigned>"))[:82],
                "| candidate",
                suggested,
                str(candidate)[:82],
            )
        print("If the candidate meanings match, run this repair:")
        print(
            shlex.join(
                [
                    "python",
                    str(Path(__file__).resolve()),
                    "map",
                    "--root",
                    str(root),
                    "--out",
                    str(dest),
                    "--map",
                ]
                + [k + "=" + p[1:] for k, p in info["projection"]["alternatives"].items()]
            )
        )
    if info["contract_errors"]:
        import sources

        print("先检查方法、独立单位和配对。缺少必要计算时请改分析参数，map 只可绑定已有的正确统计量。")
        if len(facts["items"]) == 1:
            sources.measurement_hints(root, facts["source"]["fields"], facts["items"][0]["method"])
        print("FIELD REPAIR NEEDED", str(info["contract_errors"])[:800])
        print(projection.catalog(facts))
        print(
            "Update fields only: python",
            Path(__file__).resolve(),
            "map --out",
            dest,
            "--map name=path  (add --root if not /input)",
        )
        return 2
    if info["projection"]["mapping"] and not info["projection"]["alternatives"]:
        result = rows.get(dest / "result.json")
        required = {k: result[k] for k in info["projection"]["mapping"] if k in result}
        print("Saved fields", str({"case_id": result["case_id"], **required})[:750])
        if facts["status"] == "complete" and not info.get("figure_error"):
            print(
                "Field types passed. Verify scientific meaning, comparison direction and all required variables."
            )
    if any(v["method"] in ("pearson", "spearman") and len(v["groups"]) > 1 for v in facts["items"]):
        print(
            "Already includes pooled and within-group results, marginal summaries and paired sample sizes. Do not overwrite this with a second describe run."
        )
    if any(v["method"] == "spearman" and v.get("calibration_note") for v in facts["items"]):
        import sources

        print("核对 p 值方法。当前含渐近近似，小样本可能不准。")
        sources.measurement_hints(root, facts["source"]["fields"], "spearman")
    if info.get("recomputed") and facts["status"] == "complete":
        print(
            "Rebuild verified. After confirming scientific meaning and task requirements, hand off the existing files. Do not repeat the same analysis."
        )
    else:
        print(
            "Review report.md, figure.png and scientific meaning. run.py is ready. Avoid repeating the analysis."
        )
        if root.is_dir() and not info.get("recomputed"):
            verify = ["python", str(Path(__file__).resolve()), "check", "--recompute"]
            if root.resolve() != Path("/input").resolve() or dest.resolve() != Path("/app/output").resolve():
                verify += ["--root", str(root), "--out", str(dest)]
            print("只复核现有交付，用此完整命令", shlex.join(verify))
    return 0


def suggest_root(a, argv):
    if (
        not a.input
        or not argv
        or a.plan
        or a.action.endswith(".json")
        or a.action in ("map", "inspect", "scan", "check", "project")
    ):
        return False
    f = Path(a.input)
    root = Path(a.root)
    if (
        not f.is_absolute()
        or ".." in f.parts
        or f.is_relative_to(root.resolve())
        or (root / f.name).is_file()
    ):
        return False
    rest = []
    args = iter(argv)
    for t in args:
        if t.partition("=")[0] in ("--input", "--source", "--data", "--root", "--input-dir"):
            if "=" not in t:
                next(args, None)
        else:
            rest.append(t)
    print(
        "输入文件在 --root 之外，未改用其他目录。--root 指材料和字典所在的目录。确认同批来源后可改为",
        file=sys.stderr,
    )
    print(
        shlex.join(
            ["python", str(Path(__file__).resolve()), *rest, "--root", str(f.parent), "--input", f.name]
        ),
        file=sys.stderr,
    )
    return True


def hint(a, error=None, argv=None):
    """Offer a new starting command but never silently change order, unit or scientific model."""
    cmd = ["python", str(Path(__file__).resolve())]
    root = Path(a.root)
    if suggest_root(a, argv) or not root.is_dir():
        return
    if (
        a.action in ("figure", "report", "deliver", "clean", "export", "plot", "analyze", "analyse", "run")
        and not a.method
        and not a.plan
    ):
        print(
            "Use ONE analysis command. It already creates report.md, figure.png, result.json, run.py and the row-level evidence in "
            + str(a.out)
            + ". No separate report, clean, plot or export commands.",
            file=sys.stderr,
        )
        print(shlex.join(cmd + ["inspect", str(root)]), file=sys.stderr)
        return
    if a.action in ("map", "check", "fields", "verify", "inspect") or a.plan or a.action.endswith(".json"):
        print(shlex.join(cmd + ["inspect", str(root)]), file=sys.stderr)
        return
    import sources

    default = a.input
    if not default:
        default, _ = sources.candidates(root, table=a.table)
        if not default:
            print(shlex.join(cmd + ["inspect", str(root)]), file=sys.stderr)
            return
        print("Missing --input. Candidate only. Confirm this is the requested file first.", file=sys.stderr)
    input_file = Path(default)
    name = input_file.name if input_file.is_absolute() else default
    if input_file.is_absolute() and input_file.resolve().is_relative_to(root.resolve()):
        name = input_file.resolve().relative_to(root.resolve()).as_posix()
    if (
        input_file.is_absolute()
        and not input_file.resolve().is_relative_to(root.resolve())
        and (root / name).is_file()
    ):
        print(
            "A file with that name exists in the input directory. Verify its identity then use "
            + shlex.join(["--input", name])
            + ". The working directory is not the source.",
            file=sys.stderr,
        )
    if not (root / name).is_file():
        print(shlex.join(cmd + ["inspect", str(root)]), file=sys.stderr)
        return
    cmd.extend([a.method or a.action, "--input", name])
    if a.root != "/input":
        cmd += ["--root", a.root]
    if a.out != "/app/output":
        cmd += ["--out", a.out]
    import rows

    method = a.method or a.action
    model = method in ("ols", "linear_regression")
    order = split(a.order or [])
    if isinstance(error, rows.GroupMismatch):
        proposed = (
            sources.expanded_labels(order, error.levels)
            if method in ("pearson", "spearman", "pearsonr", "spearmanr") and not a.include and not a.labels
            else None
        )
        if not proposed:
            print("分组不匹配。请核对完整原始组名和预定顺序，未替换任何标签。", file=sys.stderr)
            return
        print("组名可能省略了共同前缀。请先按字典逐一核对，再使用以下完整标签。", file=sys.stderr)
        order = proposed
    if method in ("paired", "welch", "student", "mannwhitney"):
        sources.order_review(root, order)
    cols, identity = sources.flat_identifiers(root, name)
    keys = split(a.key or [])
    if not keys and identity and not a.sql:
        print("字典列出记录编号。确认其唯一性后使用 --key", identity, file=sys.stderr)
        keys = [identity]
        cmd.extend(["--key", identity])
    if method in ("paired", "spearman", "welch", "student", "welch_anova", "anova"):
        sources.measurement_hints(root, cols, method)
    if not model and (a.adjust or a.factors or a.covariance):
        print("调整项仅用于 ols。确认目标确实无需调整后再用以下草稿。", file=sys.stderr)
    if model:
        if a.group:
            print(
                "OLS does not use --group. A row key belongs in --key. Only prespecified categorical controls go in --factors.",
                file=sys.stderr,
            )
        sources.model_review(root, [a.x, a.y, *split(a.adjust or [])])
    for k in (
        "table",
        "key",
        "mirror",
        "x",
        "y",
        "group",
        "pair",
        "unit_id",
        "adjust",
        "factors",
        "covariance",
        "contrasts",
    ):
        v = getattr(a, k)
        if model and k in ("group", "pair", "contrasts"):
            continue
        if not model and k in ("adjust", "factors", "covariance"):
            continue
        if model and k in ("adjust", "factors") and len(keys) == 1 and keys[0] in split(v or []):
            print("记录编号只能定位原行。请核对其余调整项。", file=sys.stderr)
            v = [x for x in split(v) if x != keys[0]]
        if v:
            cmd.extend(["--" + k.replace("_", "-"), *(v if isinstance(v, list) else [v])])
    if order and not model:
        cmd += ["--order", *order]
    if not a.mirror and not a.sql:
        _, found = sources.candidates(root, name, a.table)
        if found:
            print(
                "A possible export has matching headers. Retain --mirror only if this is the same source.",
                file=sys.stderr,
            )
            cmd.extend(["--mirror", found])
    if a.group and not model:
        print(
            "Review actual levels before setting --order and --pairs. Include exact case and any prefixes. Check with:",
            shlex.join(cmd[:2] + ["inspect", str(root)]),
            file=sys.stderr,
        )
    print(
        "Rebuild from this skeleton after checking design, units, actual labels, missing/exclusion rules and mirror. Map custom names only after calculation.",
        file=sys.stderr,
    )
    print(shlex.join(cmd), file=sys.stderr)


def check_dirs(a, argv):
    """Read-only verification. A path explicitly supplied by a caller must be checked."""
    allowed = {"action", "dirs", "root", "out", "input", "case_id", "recompute"}
    bad = [k for k, v in vars(a).items() if k not in allowed and v is not None and v is not False and v != []]
    if bad:
        raise ValueError("check uses the saved plan, not new analysis options: " + ", ".join(bad))
    names = [v.split("=", 1)[0] for v in argv if v.startswith("--")]

    def supplied(*options):
        count = sum(v in options for v in names)
        if count > 1:
            raise ValueError("give " + options[0] + " once, including aliases")
        return bool(count)

    named_root = supplied("--root", "--input-dir", "--input", "--source", "--data")
    named_out = supplied("--out", "--output", "--output-dir")
    supplied("--case-id", "--case_id")
    if a.input is not None:
        if not a.input:
            raise ValueError("give a single input directory with --root")
        a.root = a.input
    if len(a.dirs) > 2 or not a.out or not a.root or not all(a.dirs):
        raise ValueError("use check [OUTPUT_DIR [INPUT_DIR]] or check --root INPUT_DIR --out OUTPUT_DIR")
    root, out = Path(a.root), Path(a.out)
    if len(a.dirs) == 2 and not (named_root or named_out):
        out, root = map(Path, a.dirs)

        def handoff(path):
            return all(
                (path / f).is_file() for f in ("manifest.json", "plan.json", "facts.json", "snapshot.json")
            )

        if handoff(root) and not handoff(out):
            out, root = root, out
            print("根据唯一的交付清单识别目录。输入", root, "输出", out)
        elif handoff(root) and handoff(out):
            raise ValueError("two delivery folders; specify --root and --out explicitly")
        named_root = True
    elif len(a.dirs) == 1 and not (named_root and named_out):
        if named_out:
            root = Path(a.dirs[0])
            named_root = True
        else:
            out = Path(a.dirs[0])
    elif a.dirs:
        raise ValueError("conflicting directories, use check --root INPUT_DIR --out OUTPUT_DIR")
    if not out.is_dir():
        raise ValueError("missing output directory " + str(out))
    if (named_root or a.recompute) and not root.is_dir():
        raise ValueError("supplied input directory does not exist: " + str(root))
    if root.resolve() == out.resolve():
        raise ValueError("input and output must be separate directories")
    return root, out


def numerical_review(out, flags):
    """A read-only display request. Never change the estimator or the result schema."""
    import rows

    v = rows.get(out / "facts.json")["items"][0]
    unit = "完整对" if v["method"] == "paired" else "纳入单位"
    print("数值核对", v["method"], unit, v.get("n"), "。显示选项不改变估计量、区间水平和交付字段。")
    if "fisher" in flags:
        print("这里 --fisher 指 Pearson r 的 Fisher z 近似区间。")
    if v["method"] != "describe" and "estimate" in v:
        print("估计", v.get("estimate"), "区间", v.get("ci"), "方法", v.get("ci_method") or v["method"])
    if set(flags) - {"ci", "fisher"} or v["method"] == "describe":
        if v["method"] != "categorical":
            print("mean 和 sd 是本项纳入对象的结局均值与样本标准差。带 x 或 y 前缀的字段为单列统计。")
        for g in v["groups"][:8]:
            print(
                {
                    k: g[k]
                    for k in (
                        "group",
                        "n",
                        "mean",
                        "mean_ci",
                        "sd",
                        "x_n",
                        "x_mean",
                        "y_n",
                        "y_mean",
                        "counts",
                    )
                    if k in g
                }
            )
        if len(v["groups"]) > 8:
            print("仅显示前 8 组，完整结果见 facts.json。")


def main(argv=None):
    argv = list(argv) if argv is not None else sys.argv[1:]
    if argv and argv[0] == "evidence-stats":
        argv = argv[1:]
        if not argv or argv[0].startswith("-"):
            argv = ["run", *argv]
    p = parser()
    if argv and argv[0] in ("check", "verify", "fields"):
        a, unknown = p.parse_known_intermixed_args(argv)
    else:
        a, unknown = p.parse_known_args(argv)
    if a.action not in ("check", "fields", "verify"):
        try:
            p.verify_roles(argv, a.map)
        except ValueError as e:
            print("STOP", str(e), "No analysis performed.", file=sys.stderr)
            return 2
    if unknown:
        print("Invalid command. Unrecognized options:", shlex.join(unknown)[:460], file=sys.stderr)
        print(
            "No analysis performed. Choose supported options. Statistics, intervals, report, figure and replay are written together.",
            file=sys.stderr,
        )
        try:
            hint(a)
        except Exception:
            print("Run inspect and --help before retrying.", file=sys.stderr)
        return 2
    try:
        if a.recompute and a.action not in ("check", "verify"):
            raise ValueError("use check --recompute")
        if a.action in ("inspect", "scan"):
            if a.display:
                raise ValueError("Use display options with a method, not with inspect.")
            import sources

            sources.overview(Path(a.dirs[0]) if a.dirs else Path(a.root))
            return 0
        import delivery
        import rows

        if a.action in ("check", "verify", "fields"):
            root, out = check_dirs(a, argv)
            if a.case_id is not None and str(rows.get(out / "result.json")["case_id"]) != a.case_id:
                raise ValueError("case_id differs")
            if a.action == "fields":
                import projection

                print(projection.catalog(rows.get(out / "facts.json")))
                return 0
            info = (
                delivery.replay_check(out, root)
                if a.recompute
                else delivery.verify(out, root if root.is_dir() else None)
            )
            if not info["against_input"]:
                print("No input directory. Checked saved snapshot only.")
            return show(info, out, root)
        plan, root, out = compile_plan(a)
        if a.case_id is not None and str(rows.get(root / "case.json")["case_id"]) != a.case_id:
            raise ValueError("case_id differs")
        info = delivery.run(plan, root, out, mapping_only=a.action in ("map", "project"))
        if a.display:
            numerical_review(out, a.display)
        return show(info, out, root)
    except Exception as e:
        print("STOP", type(e).__name__, str(e), file=sys.stderr)
        if a.action in ("check", "verify", "fields"):
            print("复核未通过，原交付保持不变。请检查目录、文件、工单和原始输入。", file=sys.stderr)
            print(
                "Usage: python",
                Path(__file__).resolve(),
                "check --out OUTPUT_DIR --root INPUT_DIR --recompute",
                file=sys.stderr,
            )
            return 1
        if str(e).startswith("The proposed run would remove or break required fields."):
            print(
                "Inspect retained files before any further change:",
                shlex.join(
                    ["python", str(Path(__file__).resolve()), "check", str(out), str(root), "--recompute"]
                ),
                file=sys.stderr,
            )
            return 1
        print(
            "Do not repeat the failed command. Inspect actual columns and group labels. Existing files are from a different run.",
            file=sys.stderr,
        )
        try:
            hint(a, e, argv)
        except Exception:
            pass
        if os.environ.get("STATS_DEBUG") == "1":
            raise
        return 1


if __name__ == "__main__":
    sys.exit(main())
