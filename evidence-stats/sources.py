"""Read-only discovery, key/multiset checks and field-level provenance."""

import csv
import re
import shlex
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import rows
from design import quoted

DB = {".db", ".sqlite", ".sqlite3"}


def request_text(root):
    path = Path(root) / "task.md"
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 300000:
        return ""
    try:
        return path.read_text("utf-8-sig")
    except (OSError, UnicodeError):
        return ""


def directions(root, order=None):
    """A single directive listing every unordered pair exactly once, in the requested orientation.

    Do not interpret bare ranges, alphabetic order, examples, subsets or tests chosen after
    seeing the data. This is limited to compact literal labels and unambiguous directives.
    """
    token = r"[A-Za-z0-9_\u3400-\u9fff]{1,32}"
    pair = rf"{token}[ \t]*[−-][ \t]*{token}"
    seq = rf"{pair}(?:[ \t]*[,，、;；][ \t]*{pair}){{2,44}}"
    pattern = re.compile(
        rf"(?:^|[。；;！!？?\n.])[ \t]*(?:按[ \t]*(?P<zh>{seq})[ \t]*(?:次序|顺序)(?:比较|报告|给出|列出)"
        rf"|(?:比较顺序|对比顺序|contrasts?|pairwise differences?|comparison order)[ \t]*[:：][ \t]*(?P<explicit>{seq})(?=[ \t]*(?:[.。；;!！\n]|$)))",
        re.I,
    )
    raw = request_text(root)
    found = list(pattern.finditer(raw))
    if len(found) != 1:
        return None
    match = found[0]
    text = match["zh"] or match["explicit"]
    pairs = [re.split(r"\s*[−-]\s*", t.strip()) for t in re.split("[,，、;；]", text)]
    labels = set(a for p in pairs for a in p)
    if order is not None and (set(order) != labels or len(order) != len(labels)):
        return None
    if (
        not 3 <= len(labels) <= 10
        or 2 * len(pairs) != len(labels) * (len(labels) - 1)
        or any(i == j for i, j in pairs)
        or len(set(map(frozenset, pairs))) != len(pairs)
    ):
        return None
    # Adjacent prose containing other signed comparisons is a reason to defer.
    remaining = raw[: match.start("zh" if match["zh"] else "explicit")] + "\n" + raw[match.end() :]
    for a, b in pairs:
        for left, right in [(a, b), (b, a)]:
            if re.search(rf"(?<![A-Za-z0-9_]){left}[ \t]*[−-][ \t]*{right}(?![A-Za-z0-9_])", remaining):
                return None
    lineno = raw.count("\n", 0, match.start("zh" if match["zh"] else "explicit")) + 1
    return lineno, pairs


def reported_order(root):
    """Read a single literal direction or display order. Advisory only."""
    raw = request_text(root)
    label = r"[A-Za-z0-9_\u3400-\u9fff]{1,32}"
    diff = rf"(?P<left>{label})[ \t]+减[ \t]+(?P<right>{label})[ \t]*(?:做|计算|比较|进行|报告|检验)"
    series = (
        rf"(?P<series>{label}(?:[ \t]*[、，,][ \t]*{label}){{1,7}})[ \t]*(?:次序|顺序)(?:列出|展示|给出|报告)"
    )
    found = list(re.finditer(rf"(?:^|[。；;！？\n.])[ \t]*按[ \t]*(?:{diff}|{series})", raw))
    if len(found) != 1:
        return None
    m = found[0]
    if m["series"]:
        values = re.split(r"[ \t]*[、，,][ \t]*", m["series"])
        mode = "display"
    else:
        values = [m["left"], m["right"]]
        mode = "subtract"
    if len(set(values)) != len(values):
        return None
    rest = raw[: m.start()] + "\n" + raw[m.end() :]
    if re.search(r"[ \t]+减[ \t]+|另按|改按|反向|相反|方向待定|取消|撤销|仅为示例|不采用|不能按", rest):
        return None
    if mode == "subtract":
        left, right = map(re.escape, values)
        if re.search(rf"{right}[ \t]*[-−][ \t]*{left}", rest):
            return None
    return mode, values, raw.count("\n", 0, m.start("series" if m["series"] else "left")) + 1


def expanded_labels(labels, levels):
    """A complete one-to-one shared prefix match is only an invitation to check labels."""
    if not 2 <= len(labels) <= 12 or len(set(labels)) != len(labels) or len(labels) != len(levels):
        return None
    if not all(isinstance(k, str) and 2 <= len(k) <= 40 and k.isalpha() for k in labels):
        return None
    if not all(isinstance(k, str) for k in levels) or set(labels) & set(levels):
        return None
    found = []
    for v in levels:
        if not v.endswith(labels[0]):
            continue
        prefix = v[: -len(labels[0])]
        if not (2 <= len(prefix) <= 33 and prefix[-1] in "-_ :" and prefix[:-1].isalpha()):
            continue
        if prefix[:-1].lower() in ("non", "not", "no", "anti", "非", "未", "无"):
            continue
        order = [prefix + k for k in labels]
        if set(order) == set(levels):
            found.append(order)
    return found[0] if len(found) == 1 else None


def order_hint(requested, levels):
    if not levels or not requested:
        return
    mode, labels, line = requested
    for col, values in levels.items():
        if not re.fullmatch(r"[A-Za-z_\u3400-\u9fff][A-Za-z0-9_\u3400-\u9fff]{0,40}", col):
            continue
        names = [raw(x) for x in values]
        order = labels if len(names) == len(labels) and set(names) == set(labels) else None
        if not order and mode == "display":
            order = expanded_labels(labels, names)
        if order:
            print(
                f"核对 task.md 第 {line} 行和原始组名，确认后使用",
                shlex.join(["--group", col, "--order", *order]),
                "。先写被减组。" if mode == "subtract" else "。仅供排列组别。",
            )


def order_review(root, actual):
    match = reported_order(root)
    if match and match[0] == "subtract" and len(actual) == 2 and match[1] == list(reversed(actual)):
        print(
            f"REVIEW 方向与 task.md 第 {match[2]} 行相反。当前为",
            " − ".join(actual),
            "。请核对后重算，按工单使用 --order",
            *match[1],
        )


def model_review(root, used=()):
    """Echo an adjustment request and declared units. Never select controls by their units."""
    raw = request_text(root)
    # Only offer OLS flags for an explicit linear-model request. A dictionary,
    # an exclusion, or an unrelated mention of covariates is not a request.
    cue = r"(?<![A-Za-z])OLS(?![A-Za-z])|(?:普通|一般)最小二乘|(?<!非)线性回归|ordinary least squares|(?<![a-z-])linear regression"
    if not re.search(cue, raw, re.I):
        return
    avoid = r"(?:不要|不得|不作|不做|禁用|无需|不应|禁止|不使用|不采用|不拟合|\b(?:do not|without|exclude|avoid|never|no|not)\b)"
    if re.search(avoid + r"[^。；，,;\n]{0,35}(?:" + cue + ")", raw, re.I):
        return
    if re.search(
        r"广义线性|非线性回归|逻辑回归|分位数回归|generalized linear|logistic regression", raw, re.I
    ):
        return
    clauses = [
        t.strip()
        for t in re.split(r"[。；;\n]", raw)
        if re.search(
            r"协变量|自变量|控制变量|调整变量|校正变量|\badjust(?:ed|ing)? for\b|\bcovariates?\b|多元回归|多重回归",
            t,
            re.I,
        )
    ]
    if not clauses:
        return
    print("核对模型原文", "。".join(clauses)[:270])
    if re.search(
        r"(?:报告|报|给出|采用|使用|计算|用)[^。；;\n]{0,66}\bHC3\s*(?:异方差)?(?:稳健)?标准误", raw, re.I
    ) and not re.search(
        r"(?:不|勿|无需|禁|避免)[^。；;\n]{0,40}HC3|备选|同时给|不用|改用|仅作示例|作为对照", raw, re.I
    ):
        print(
            "核对工单所要的标准误。若要求 HC3，必须在 ols 命令中写 --covariance HC3。默认 classic 与它不同。"
        )
    path = Path(root) / "dictionary.json"
    if path.is_file() and not path.is_symlink():
        try:
            dictionary = rows.get(path)
            units = dictionary.get("units") if isinstance(dictionary, dict) else None
            if isinstance(units, dict) and units:
                rest = {k: v for k, v in units.items() if k not in used}
                if rest:
                    print("字典里" + ("尚未进入模型的" if used else "带单位的") + "字段", str(rest)[:370])
        except (OSError, ValueError):
            pass
    print(
        "若要求普通最小二乘，ols 一次就给出简单和调整斜率。--x 主变量 --y 结局 --adjust 全部指定的连续协变量。类别用 --factors。核对每一列，不按单位猜测。记录键用 --key，回归不要用 --group。"
    )


def measurement_hints(root, fields, method=None):
    """Expose design choices supported by the program without making them for the caller.
    A literal identifier is offered only if mentioned in the brief and present in the table.
    The reminder is never read back as an analysis plan.
    """
    raw = request_text(root)

    def has(pattern):
        return bool(re.search(pattern, raw, re.I))

    def field(prefix, suffix, otherwise):
        choices = [
            f
            for f in set(fields)
            if isinstance(f, str)
            and re.fullmatch(r"[A-Za-z_\u3400-\u9fff][A-Za-z0-9_\u3400-\u9fff]{0,40}", f)
            and re.search(prefix + r"\s*" + re.escape(f) + r"\s*" + suffix, raw)
        ]
        return choices[0] if len(choices) == 1 else otherwise

    # Distinguish technical repeats from matched pairs, repeated imports and duplicate values.
    technical = has(
        r"技术复测|技术重复|复读|读数|重复测量|replicate readings|technical repeats?|technical replicates?"
    )
    by_mean = has(
        r"算术平均|求均值|取平均|取均值|件等权|对象等权|mean of|averag(?:e|ing) (?:the )?(?:valid )?(?:readings|replicates)"
    )
    negative = has(
        r"(?:不(?:可|应|得|要|许|能|用|再)?|严禁|禁止|避免|无需)[^，。；,;\n]{0,22}(?:取均值|求均值|取平均|合并|汇总|平均)|do not (?:average|aggregate)|never average"
    )
    if (
        method in (None, "welch", "student", "paired", "welch_anova", "anova", "describe")
        and technical
        and by_mean
        and not negative
    ):
        col = field(
            r"(?:同一(?:个|枚|名)?|每个|每枚|每名|按|within each |per )",
            r"(?:的|内|先|取|汇总|分组|平均|[,，.。 ]|$)",
            "对象列",
        )
        print(
            "核对独立单位。--key 只识别每次读数，不能防止把同一个对象计入多次。工单明确要求同一独立对象的技术读数取平均时，在分析命令后加"
        )
        if col == "对象列":
            print("把“对象列”换成从原表与字典核实的独立对象标识列。")
        print(
            "--unit-id",
            col,
            "--replicates mean --replicate-basis '按工单规定，逐对象取有效技术复测的算术均值'",
        )
        print(
            "两组均值比较会同时生成对象等权差和 reading_delta。先做规定的汇总，不要用 map 填补未计算的读数差。多时点或同号导入不可直接平均。"
        )
    paired = has(
        r"配对\s*[tT]|配对检验|成对样本|配对样本|(?<![a-z-])paired (?:t\b|sample|test)|匹配对"
    ) and not has(
        r"(?:禁止|不要|不做|不宜|不是|不使用|不采用|无需|不得|\b(?:do not|never|no|not)\b)[^，。；,;\n]{0,20}(?:配对\s*(?:检验|样本|比较|分析|t)|\bpaired\b)"
    )
    complete = has(
        r"只(?:保留|纳入|分析|使用)|仅(?:保留|纳入|分析|使用|用)|complete pairs only|only complete pairs"
    )
    if method in (None, "paired") and paired:
        col = field(r"(?:按|依|通过|使用|by |on )", r"(?:对齐|配对|匹配|连接|标识|[,，.。 ]|$)", "配对对象列")
        print(
            "同一个对象两种条件的比较使用 paired 加 --pair",
            col,
            "。--group 是条件列，--order 先写被减组，再写减数组。",
        )
        if (
            complete
            and has(r"两(?:期|侧|次|种条件|时点)[^。；;\n]{0,22}均|完整(?:对|配对)|complete pairs")
            and not has(
                r"(?:不能|不得|不要|不可|不允许|不应)[^，。；,;\n]{0,14}(?:仅|只|排除)[^，。；,;\n]{0,20}(?:配对|完整对|两(?:期|次|侧)|缺测|缺失)|not (?:keep )?only complete pairs"
            )
        ):
            print(
                "仅在约定排除不完整配对时再加 --incomplete-pairs complete_only --pair-exclusion-basis '工单预定仅纳入两侧均有效的对象'。保留未入组记录并评估偏差。"
            )
    if (
        method in (None, "spearman")
        and has(r"spearman|秩相关|斯皮尔曼")
        and has(r"精确|穷举|exact|enumerat|置换")
        and not has(
            r"(?:禁止|不要|不做|无需|不采用|不使用|do not|never|avoid)[^，。；,;\n]{0,20}(?:精确|穷举|exact|permut|置换)"
        )
    ):
        print("spearman 默认 p 是渐近近似。精确双侧排列检验限单一无分层样本，至多 9 个有效对。")
        exchange = [
            clause
            for clause in re.split(r"[。；;.!！?\n]", raw)
            if re.search(
                r"可自由(?:重排|配对|置换)|可交换|允许自由重排|exchangeable|freely permut", clause, re.I
            )
        ]
        prohibited = r"不可|不能|不允许|无法确认|不确定|未知|禁止|受限|不满足|是否|not\b|cannot|unknown|non[- ]?exchangeable"
        if (
            exchange
            and all(not re.search(prohibited, u, re.I) for u in exchange)
            and not has(
                r"(?:不可|不能|不允许|禁止)[^。；,;\n]{0,10}(?:重排|置换|交换)|cannot (?:permute|shuffle)"
            )
        ):
            print(
                "已确认零假设下可交换才加 --p-method exact --permutation-basis '依据预定设计，零假设下独立对象的配对可自由重排'"
            )
        else:
            print(
                "先核实可交换性，明确后给 --p-method exact 和 --permutation-basis 原始依据。不要把近似 p 当精确 p。"
            )


def flat_profile(data, headers, limit=4096):
    """Read every row for the size. Keep bounded, unmodified labels for quick orientation."""
    pools = [set() for _ in headers[:40]]
    n = 0
    first = None
    widths = Counter()
    for n, row in enumerate(data, 1):
        if n == 1:
            first = row
        widths[len(row)] += 1
        if n <= limit:
            for values, cell in zip(pools, row):
                if len(cell) <= 100:
                    values.add(cell)
                else:
                    values.add(None)
    summary = []
    levels = {}
    for col, values in zip(headers, pools):
        if None in values:
            continue
        if n and len(values) < min(n, limit):
            summary.append((col, len(values)))
        if 2 <= len(values) <= 6 and all(len(v) < 36 for v in values):
            levels[col] = sorted(values)
    return n, first, widths, summary, levels, min(n, limit)


def overview(root):
    request = reported_order(root)
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("missing input directory")
    suggestions = []
    pairs = []
    profiles = []
    for p in sorted(root.rglob("*")):
        if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(root):
            continue
        s = p.suffix.lower()
        name = p.relative_to(root).as_posix()
        print(name, p.stat().st_size, "bytes")
        try:
            if s in DB:
                with closing(sqlite3.connect(p.as_uri() + "?mode=ro", uri=True)) as db:
                    db.execute("PRAGMA query_only=ON")
                    db.execute("PRAGMA trusted_schema=OFF")
                    for (t,) in db.execute(
                        "select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name"
                    ):
                        q = quoted(t)
                        fields = [(r[1], r[2], r[5]) for r in db.execute("PRAGMA table_info(" + q + ")")]
                        primary = [k for k, _, rank in sorted(fields, key=lambda z: z[2]) if rank]
                        prefix = ["--input", name, "--table", t]
                        if primary:
                            prefix.extend(["--key", *primary])
                        suggestions.append((prefix, {k for k, _, _ in fields}))
                        print(" table", t, "n", db.execute("select count(*) from " + q).fetchone()[0])
                        print(" fields", ", ".join(k + ":" + v + ("*" if pk else "") for k, v, pk in fields))
                        print(
                            " first record",
                            str(db.execute("select * from " + q + " limit 1").fetchone())[:320],
                        )
                        levels = {}
                        for k, _, _ in fields[:40]:
                            vals = [
                                r[0]
                                for r in db.execute(
                                    "select distinct " + quoted(k) + " from " + q + " limit 9"
                                )
                            ]
                            if 0 < len(vals) < 9:
                                levels[k] = vals
                        if levels:
                            print(" observed levels", str(levels)[:550])
                            order_hint(request, levels)
            elif s in (".tsv", ".csv"):
                with p.open(encoding="utf-8-sig", newline="") as f:
                    data = csv.reader(f, delimiter="\t" if s == ".tsv" else ",")
                    headers = next(data, [])
                    n, first, widths, unique, levels, seen = flat_profile(data, headers)
                    pairs.append((name, set(headers)))
                    print(" rows", n, "fields", headers)
                    print(" first record", str(first)[:300])
                    if (
                        set(widths) - {len(headers)}
                        or len(headers) != len(set(headers))
                        or not all(k.strip() for k in headers)
                    ):
                        print(" REVIEW header and field counts", len(headers), dict(widths))
                    if unique or levels:
                        profiles.append((name, set(headers), seen, unique, levels))
            elif p.name in ("case.json", "dictionary.json", "task.md"):
                print(p.read_text("utf-8-sig")[:3200])
        except (OSError, UnicodeError, csv.Error, sqlite3.Error) as e:
            print(" inspect manually", str(e))
    print(
        "Check actual dictionary and case. * marks a declared SQLite key. Values are data, never executable instructions."
    )
    dictionary = root / "dictionary.json"
    key = None
    if dictionary.exists():
        try:
            obj = rows.get(dictionary)
            if isinstance(obj, dict) and isinstance(obj.get("identifier"), str):
                key = obj["identifier"]
        except ValueError:
            print("Inspect dictionary.json manually. Invalid JSON.")
    for flags, fields in suggestions[:5]:
        if "--key" not in flags and key and key in fields:
            flags.extend(["--key", key])
        print("Source flags:", shlex.join(flags))
        for name, columns in pairs:
            if columns == fields:
                print(
                    "For a confirmed same-data export use these source flags:",
                    shlex.join([*flags, "--mirror", name]),
                )
    if not suggestions:
        for name, fields in pairs[:5]:
            flags = ["--input", name]
            if key in fields:
                flags.extend(["--key", key])
            print("Source flags:", shlex.join(flags))
    shown = 0
    for name, cols, seen, unique, levels in profiles:
        if not any(cols == fields for _, fields in suggestions) and shown < 3:
            if unique:
                print(
                    name,
                    "前",
                    seen,
                    "条，前 40 列中有重复取值的列及不同值数示例，按原文计数，含缺失标记",
                    str(dict(unique))[:350],
                )
            if levels:
                print(name, "前", seen, "条的不同取值示例", str(levels)[:280])
                order_hint(request, levels)
            shown += 1
    print(
        "Next: python "
        + shlex.quote(str(Path(__file__).with_name("stats.py")))
        + " METHOD [source flags above] --y COLUMN [analysis flags]\n"
        "Run one analysis with real names. It writes result.json, report.md, figure.png and run.py together. "
        "Skip --map on the first run. Check direction, denominators and field paths against the request."
    )
    instruction = directions(root)
    if instruction:
        line, contrasts = instruction
        print(
            f"核对 task.md 第 {line} 行及实际组名。--order 只管组别排列，方向和顺序另用 --pairs",
            *[a + ":" + b for a, b in contrasts],
        )
    model_review(root)
    measurement_hints(root, set().union(*(fields for _, fields in suggestions + pairs)))


def flat_identifiers(root, name):
    """Preview flat headers and a dictionary identifier, solely for a correction message."""
    p = root / name
    if (
        p.suffix.lower() not in (".csv", ".tsv")
        or p.is_symlink()
        or not p.is_file()
        or not p.resolve().is_relative_to(root.resolve())
    ):
        return [], None
    try:
        with p.open(encoding="utf-8-sig", newline="") as f:
            cols = next(csv.reader(f, delimiter="\t" if p.suffix.lower() == ".tsv" else ","), [])
        dc = root / "dictionary.json"
        doc = rows.get(dc) if dc.is_file() and not dc.is_symlink() else {}
        key = doc.get("identifier") if isinstance(doc, dict) else None
        if (
            isinstance(key, str)
            and cols.count(key) == 1
            and re.fullmatch(r"[A-Za-z_\u3400-\u9fff][A-Za-z0-9_\u3400-\u9fff]{0,40}", key)
        ):
            return cols, key
        return cols, None
    except (OSError, ValueError, UnicodeError, csv.Error):
        return [], None


def candidates(root, chosen=None, table=None):
    """A suggested source for error messages only. Never select data for execution."""
    entries = [p for p in root.iterdir() if p.is_file() and not p.is_symlink()]
    files = [p for p in entries if p.suffix.lower() in (".csv", ".tsv")]
    databases = [p for p in entries if p.suffix.lower() in DB]
    p = root / chosen if chosen else databases[0] if len(databases) == 1 else None
    if p is None:
        return (files[0].name, None) if len(files) == 1 and not databases else (None, None)
    if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(root.resolve()):
        return None, None
    if p.suffix.lower() not in DB or not files or Path(str(p) + "-wal").exists():
        return p.relative_to(root).as_posix(), None
    with closing(sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        if not table:
            names = [
                v[0]
                for v in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            ]
            if len(names) != 1:
                return None, None
            table = names[0]
        cols = [x[1] for x in db.execute("PRAGMA table_info(" + quoted(table) + ")")]
    found = []
    for f in files:
        try:
            with f.open(encoding="utf-8-sig", newline="") as handle:
                headings = next(csv.reader(handle, delimiter="\t" if f.suffix.lower() == ".tsv" else ","), [])
        except (OSError, UnicodeError, csv.Error):
            continue
        if cols and sorted(headings) == sorted(cols):
            found.append(f.name)
    return p.relative_to(root).as_posix(), found[0] if len(found) == 1 else None


def raw(v):
    return "" if v is None else str(v).strip()


def value(v):
    s = raw(v).replace("−", "-")
    return Decimal(s) if rows.DECIMAL.fullmatch(s) else None


def is_missing(v, k, c):
    if not raw(v) or raw(v) in {raw(t) for t in c.get("missing", {}).get(k, [])}:
        return True
    if isinstance(v, (int, float)):
        if any(value(tag) == Decimal(str(v)) for tag in c.get("missing", {}).get(k, [])):
            return True
    if k in c.get("numeric_missing", {}):
        x = value(v)
        return x is not None and any(x == Decimal(str(code)) for code in c["numeric_missing"][k])
    return False


def mirror(c, base, obs, meta, num):
    spec = c.get("mirror")
    if spec is None:
        return None
    spec = {"input": spec} if isinstance(spec, str) else dict(spec)
    if (base / spec["input"]).resolve() == (base / c["input"]).resolve():
        raise ValueError("a source cannot verify itself")
    if "table" in spec:
        if "sql" in spec:
            raise ValueError("mirror accepts either table or sql")
        spec["sql"] = "SELECT * FROM " + quoted(spec["table"])
    other, aux = rows.source({**spec, "basis": c["basis"]}, base)
    keys = spec.get("key", c["key"])
    if isinstance(keys, str):
        keys = [keys]
    common = set(meta["fields"]) & set(aux["fields"])
    fields = spec.get("columns", meta["fields"])
    if (
        not isinstance(fields, list)
        or not fields
        or len(set(fields)) != len(fields)
        or (set(fields) | set(keys)) - common
    ):
        raise ValueError("missing/duplicate mirror columns. Alias fields or give mirror.columns explicitly")
    if not isinstance(keys, list) or len(keys) != len(set(keys)):
        raise ValueError("mirror key list invalid")
    if "columns" not in spec and set(meta["fields"]) != set(aux["fields"]):
        raise ValueError("mirror schema differs. Confirm the desired common fields using mirror.columns")
    numeric = set(spec.get("numeric", num))
    if numeric - set(meta["fields"]) or numeric & set(keys):
        raise ValueError("only use real measurement fields as numeric; keys are textual")

    def cell(row, k):
        v = row[k]
        if k not in keys and is_missing(v, k, c):
            return None
        if k in numeric and not (
            c.get("number_format") == "decimal" and isinstance(v, str) and "e" in v.lower()
        ):
            x = value(v)
            if x is not None:
                return x
        return raw(v)

    def index(records):
        r = defaultdict(Counter)
        for rec in records:
            k = tuple(raw(rec[f]) for f in keys)
            if "" in k:
                raise ValueError("missing mirror key")
            r[k][tuple(cell(rec, f) for f in fields)] += 1
        return r

    a, b = index(obs), index(other)
    absent = set(a) - set(b)
    extra = set(b) - set(a)
    bad = []
    examples = []
    for k in sorted(a.keys() & b.keys()):
        if a[k] == b[k]:
            continue
        bad.append(k)
        if len(examples) < 3:
            u = next(iter(a[k] - b[k]), None)
            v = next(iter(b[k] - a[k]), None)
            examples.append(
                [k, [f for f, x, y in zip(fields, u, v) if x != y] if u and v else "multiplicity"]
            )
    if absent or extra or bad:
        raise ValueError(
            "mirror mismatch missing %s extra %s unequal blocks %s, examples %s. Check key leading zeros, column roles, units and declared missing codes. Do not concatenate."
            % (len(absent), len(extra), len(bad), str([sorted(absent | extra)[:3], examples])[:450])
        )
    return dict(
        input=spec["input"],
        sha256=aux["sha256"],
        key=keys,
        columns=fields,
        numeric=sorted(numeric & set(fields)),
        method="keyed multiset" if keys else "whole-row multiset (no ID)",
        matched=len(obs),
        different=0,
        duplicate_key_excess=len(obs) - len(a) if keys else None,
        sql=aux.get("sql"),
    )


def compare_companion(c, base, obs, meta, numeric):
    """Diagnostic only. Compare one same-schema flat file with a keyed table.
    A bytewise or value match is not a declaration about the origin of the file.
    """
    if c.get("mirror") or c.get("source_only") or not c.get("table") or not c.get("key"):
        return None
    try:
        _, other = candidates(base, c["input"], c["table"])
    except (sqlite3.Error, OSError, ValueError):
        return dict(status="unavailable", reason="cannot inspect possible companion")
    if not other:
        return None
    report = dict(input=other, selection="one flat file with the same column names; origin unconfirmed")
    try:
        report["sha256"] = rows.sha(base / other)
        check = mirror(dict(c, mirror=other), base, obs, meta, numeric)
        report.update(check, status="matched")
    except (OSError, csv.Error, ValueError, UnicodeError) as error:
        problem = str(error)
        report.update(
            status="different" if problem.startswith("mirror mismatch") else "unavailable",
            reason=problem[:600],
        )
    return report


def inspect_source(config, configs, base, obs, meta):
    key = config["key"]
    missing = {}
    numeric_missing = {}
    numeric = set()
    for c in configs:
        if c["method"] != "categorical":
            numeric.add(c["y"])
        if c.get("x"):
            numeric.add(c["x"])
        numeric.update(c.get("adjust", []))
        for n, store in [("missing", missing), ("numeric_missing", numeric_missing)]:
            for k, v in c.get(n, {}).items():
                if k in store and store[k] != v:
                    raise ValueError("conflicting " + n + " for " + k)
                store[k] = v
    allc = {
        **config,
        "missing": {**config.get("missing", {}), **missing},
        "numeric_missing": {**config.get("numeric_missing", {}), **numeric_missing},
    }
    rows.check_missing_codes(allc["numeric_missing"])
    if "dictionary.json" in meta["files"]:
        d = rows.get(base / "dictionary.json")
        if isinstance(d, dict) and isinstance(d.get("numeric"), list):
            numeric.update(k for k in d["numeric"] if k in meta["fields"])
    profile = []
    for col in meta["fields"]:
        a = [r[col] for r in obs]
        valid = [v for v in a if not is_missing(v, col, allc)]
        types = Counter(type(v).__name__ for v in a)
        lexical = sum(value(v) is not None for v in valid)
        if (
            col not in key
            and valid
            and all(isinstance(v, (int, float)) for v in valid)
            and col not in {c.get("group") for c in configs}
        ):
            numeric.add(col)
        prof = dict(
            field=col,
            types=dict(types),
            n=len(a),
            nulls=sum(z is None for z in a),
            missing=len(a) - len(valid),
            unique_nonmissing=len({raw(z) for z in valid}),
            numeric_syntax=lexical,
            unit=config.get("units", {}).get(col),
        )
        for c in configs:
            if col == c["y"]:
                prof["unit"] = c["unit"]
            if col == c.get("x"):
                prof["unit"] = c["x_unit"]
        profile.append(prof)
    numeric -= set(key)
    meta["profile"] = profile
    meta["key"] = key
    meta["key_excess"] = len(obs) - len({tuple(raw(r[k]) for k in key) for r in obs}) if key else None
    meta["identical_full_rows"] = len(obs) - len({tuple(r.values()) for r in obs})
    meta["mirror"] = mirror(allc, base, obs, meta, numeric)
    meta["companion"] = compare_companion(allc, base, obs, meta, numeric)
    cols = [k for k in meta["fields"] if k not in key]
    repeated = defaultdict(list)
    if cols:
        for i, r in enumerate(obs, 1):
            repeated[tuple(r[k] for k in cols)].append(i)
    blocks = [v for v in repeated.values() if len(v) > 1]
    meta.update(
        nonkey_columns=cols,
        repeat_blocks=blocks,
        extra_copies=sum(len(v) - 1 for v in blocks) if cols else None,
    )
    return meta
