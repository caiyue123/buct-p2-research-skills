"""Explicit character, identifier and measurement rules. No statistical imputation."""

import re
from datetime import datetime
from decimal import (
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    Decimal,
    InvalidOperation,
    localcontext,
)
from fractions import Fraction

NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?"
SUPER = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻"
SUP_DIGITS = str.maketrans(SUPER, "0123456789+-")
WIDTH = "０１２３４５６７８９"
FOLD = {
    "digits": WIDTH,
    "decimal": WIDTH + "．",
    "numeric": WIDTH + "．，＋－ｅＥ＜＞（）",
    "ascii": "".join(chr(x) for x in range(0xFF01, 0xFF5F)),
}
OPS = {
    "<": lambda a, b: a < b,
    ">": lambda a, b: a > b,
    "<=": lambda a, b: a <= b,
    ">=": lambda a, b: a >= b,
}
FORM = "strip fold minus group comma power parens".split()
TEXT = "upper lower map digits pad tail_digits suffix allowed pattern date hour required review invalid empty_meaning".split()
MEASURE = (
    "unit target units source_unit inline by rules role role_by integer missing review_missing codes storage invalid_if null_reason "
    "min max min_open max_open min_action max_action min_when max_when range blank_unit places rounding inactive inactive_literals levels"
).split()


def need(condition, msg):
    if not condition:
        raise ValueError(msg)


def only(obj, names, label):
    need(isinstance(obj, dict), f"{label} must be an object")
    extra = set(obj) - set(names)
    need(not extra, f"{label}: unknown options {sorted(extra)}")


def decimal(x):
    """Read numbers literally. Decimal accepts underscores and non-ASCII digits, so test first."""
    s = str(x)
    if not isinstance(x, (str, int, Decimal)) or len(s) > 512 or not re.fullmatch(NUMBER, s):
        raise ValueError("use exact decimal text or integer")
    try:
        d = Decimal(s)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal") from exc
    if abs(d.as_tuple().exponent) > 1000:
        raise ValueError("unsupported exponent")
    return d


def frac(x):
    if isinstance(x, str) and "/" in x:
        a, b = x.split("/", 1)
        need(decimal(b) != 0, "zero denominator")
        return Fraction(decimal(a)) / Fraction(decimal(b))
    return Fraction(decimal(x))


def exact_text(value):
    """Bound display size without normalizing in a short Decimal context."""
    fixed = format(value, "f")
    if len(fixed) <= 512:
        return fixed
    mantissa, exp = format(value, "E").split("E")
    if "." in mantissa:
        mantissa = mantissa.rstrip("0").rstrip(".")
    return mantissa + "E" + exp


def present(q, rule, original=None):
    """Return an exact decimal or apply only dictionary-authorized rounding."""
    n = rule.get("places")
    with localcontext() as ctx:
        ctx.prec = max(100, len(str(abs(q.numerator))) + 4 * len(str(q.denominator)) + 100)
        if n is not None:
            need(
                type(n) is int and 0 <= n <= 60 and rule.get("rounding") in ("half_even", "half_up"),
                "specify places 0..60 and rounding half_even/half_up",
            )
            mode = ROUND_HALF_UP if rule["rounding"] == "half_up" else ROUND_HALF_EVEN
            return exact_text(
                (Decimal(q.numerator) / Decimal(q.denominator)).quantize(
                    Decimal(1).scaleb(-n), rounding=mode
                )
            )
        if original is not None and Fraction(original) == q:
            return exact_text(original)
        out = Decimal(q.numerator) / Decimal(q.denominator)
        need(
            Fraction(out) == q,
            "nonterminating unit ratio: use the work order's rounding rule or flag for review",
        )
        return exact_text(out)


def normalize(raw, r):
    val = raw.strip() if r.get("strip") else raw
    if r.get("fold"):
        chars = FOLD[r["fold"]]
        val = val.translate({ord(c): ord(c) - 0xFEE0 for c in chars})
    if r.get("minus"):
        val = val.replace("−", "-")
    return val


def plain(raw, r):
    text = normalize(raw, r)
    if r.get("upper"):
        text = text.upper()
    if r.get("lower"):
        text = text.lower()
    return r.get("map", {}).get(text, text)


def metadata(raw, r):
    v = plain(raw, r)
    code = ""
    if v and r.get("suffix") and v.endswith(r["suffix"]):
        # Remove exactly one authorized, literal suffix, never strip a character set.
        v = v[: -len(r["suffix"])]
        if r.get("strip"):
            v = v.rstrip()
        if not v:
            code = "invalid_id"
    if v == "" and r.get("required"):
        code = "blank"
    if v:
        if r.get("tail_digits"):
            tail = re.fullmatch(r"([a-zA-Z]+)([0-9]+)", v)
            width = r["tail_digits"]
            if not tail or len(tail[2]) > width:
                code = "invalid_id"
            else:
                v = tail[1] + tail[2].zfill(width)
        if r.get("pad") and re.fullmatch("[0-9]+", v):
            v = v.zfill(r["pad"])
        if r.get("digits") and (not re.fullmatch("[0-9]+", v) or len(v) != r["digits"]):
            code = "invalid_id"
        if r.get("pattern") and not re.fullmatch(r["pattern"], v, flags=re.ASCII):
            code = "invalid_pattern"
        if r.get("hour"):
            m = re.fullmatch(r"([0-9]{1,2})(?::00)?", v)
            if not m or int(m[1]) > 23:
                code = "invalid_hour"
            else:
                v = f"{int(m[1]):02d}:00"
        if r.get("date"):
            formats = r["date"] if isinstance(r["date"], list) else [r["date"]]
            matches = set()
            for fmt in formats:
                try:
                    if re.fullmatch(r"(?:%[YymdjHMS])+", fmt):
                        size = sum({"Y": 4, "j": 3}.get(c, 2) for c in fmt.split("%")[1:])
                        if len(v) != size or not re.fullmatch("[0-9]+", v):
                            continue
                    d = datetime.strptime(v, fmt)
                    if "%j" in fmt and d.strftime(fmt) != v:
                        continue
                    clock = any(x in fmt for x in ("%H", "%M", "%S", "%z"))
                    has_month = any(x in fmt for x in ("%m", "%b", "%B"))
                    if "%d" not in fmt and "%j" not in fmt:
                        if not clock:
                            matches.add(d.date().isoformat()[: 7 if has_month else 4])
                    elif has_month or "%j" in fmt:
                        matches.add(d.isoformat() if clock else d.date().isoformat())
                except ValueError:
                    continue
            if len(matches) == 1:
                v = matches.pop()
            else:
                code = "invalid_date"
    if "allowed" in r and v not in r["allowed"]:
        code = code or "unrecognized"
    if code:
        return (v if r.get("invalid") == "keep" else ""), code, True
    if v in r.get("review", {}):
        return v, "qc:" + r["review"][v], True
    return v, "normalize" if raw != v else "unchanged", False


def parsed(text, r):
    """No compatibility normalization, suffix deletion, float conversion or partial match."""
    if r.get("parens") and text.startswith("(") and text.endswith(")"):
        text = text[1:-1]
    if r.get("power"):
        match = re.fullmatch(
            r"(.+?)\s*[×x]\s*10\s*(?:\^\s*([+-]?[0-9]+)|([⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)|([+-][0-9]+))", text
        )
        if match:
            text = match[1] + "E" + (match[2] or match[4] or match[3].translate(SUP_DIGITS))
    if r.get("comma") and "," in text and "." not in text:
        text = text.replace(",", ".")
    elif r.get("group") and "," in text:
        if not re.fullmatch(r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]*)?(?:[Ee][+-]?[0-9]+)?", text):
            raise ValueError("malformed grouping")
        text = text.replace(",", "")
    return decimal(text)


def affine(cfg, spread=False):
    e = cfg if isinstance(cfg, dict) else {"scale": cfg}
    only(e, ["pre", "scale", "offset"], "unit conversion")
    f = frac(e.get("scale", "1"))
    need(f != 0, "zero conversion factor")
    return (0, abs(f), 0) if spread else (frac(e.get("pre", 0)), f, frac(e.get("offset", 0)))


def matches(when, row):
    return all(row[k] in (v if isinstance(v, list) else [v]) for k, v in when.items())


def validate_rule(r, name, number=True):
    only(r, FORM + MEASURE + ["basis"] if number else TEXT + ["strip", "fold", "minus", "basis"], name)
    need(r.get("fold") is None or r["fold"] in FOLD, "unknown fold for " + name)
    for flag in "strip minus upper lower hour required group comma power parens inline integer min_open max_open".split():
        need(flag not in r or type(r[flag]) is bool, f"{name}.{flag} must be boolean")
    if not number:
        need(not (r.get("upper") and r.get("lower")), "choose one case rule")
        for opt in ("digits", "pad", "tail_digits"):
            if opt in r:
                need(type(r[opt]) is int and 0 < r[opt] <= 512, "invalid " + opt)
        need(
            "tail_digits" not in r or not ({"pad", "digits", "date", "hour"} & set(r)),
            name + " tail_digits needs an alphanumeric code",
        )
        if "suffix" in r:
            need(
                isinstance(r["suffix"], str) and r["suffix"].strip() and not r["suffix"][0].isdigit(),
                name + " invalid literal suffix",
            )
        for opt in ("map", "review"):
            need(
                isinstance(r.get(opt, {}), dict)
                and all(isinstance(x, str) for x in r.get(opt, {}).values()),
                opt + " must map strings to strings",
            )
        need(r.get("invalid", "blank") in ("keep", "blank"), "invalid metadata action")
        if "empty_meaning" in r:
            need(
                isinstance(r["empty_meaning"], str)
                and r["empty_meaning"].strip()
                and not r.get("required"),
                "empty_meaning is for optional text fields only",
            )
        if "allowed" in r:
            need(
                isinstance(r["allowed"], list) and all(isinstance(x, str) for x in r["allowed"]),
                "allowed must list text codes",
            )
        if "date" in r:
            fmts = r["date"] if isinstance(r["date"], list) else [r["date"]]
            need(
                fmts and all(isinstance(f, str) and ("%Y" in f or "%y" in f) for f in fmts),
                "date requires explicit year",
            )
        if "pattern" in r:
            re.compile(r["pattern"], flags=re.ASCII)
        return
    need(not (r.get("group") and r.get("comma")), "decimal comma conflicts with thousands grouping")
    if "storage" in r:
        s=r["storage"]
        if isinstance(s,dict) and "by" in s:
            only(s, ["by","rules"], "storage")
            need(isinstance(s["by"],str) and isinstance(s.get("rules"),dict) and s["rules"], "storage needs a text column and decoding rules")
            for opt in s["rules"].values():affine(opt)
        else:
            affine(s)
    for cond in ("invalid_if","min_when","max_when"):
        if cond in r:
            need(isinstance(r[cond],dict) and r[cond] and all(
                isinstance(v,str) or (isinstance(v,list) and v and all(isinstance(x,str) for x in v))
                for v in r[cond].values()),cond+" must map text fields to one or more codes")
    for name2 in ("units", "rules", "missing", "codes", "inactive"):
        need(isinstance(r.get(name2, {}), dict), name + "." + name2 + " must be an object")
    need(all(isinstance(x, dict) for x in r.get("rules", {}).values()), "metric rules must be objects")
    need(
        not r.get("inactive_literals")
        or (r.get("inactive") and isinstance(r["inactive_literals"], list)),
        "inactive_literals also need inactive",
    )
    for bound in ("min", "max"):
        declared = bound in r or bool(r.get("rules"))
        need(not r.get(bound + "_open") or declared, name + " open bound has no limit")
        need(bound+"_when" not in r or declared, name+" conditional bound has no limit")
        need(bound+"_action" not in r or (declared and r[bound+"_action"] in ("flag","blank")),
             name+" specify the bound and action flag or blank")
    need(r.get("range", "flag") in ("flag", "blank"), "range must be flag or blank")
    need(r.get("blank_unit", "target") in ("target", "source", "clear"), "unknown blank_unit")
    roles = ("value", "sd", "se", "error", "variance")
    need(r.get("role", "value") in roles, "invalid role")
    if "role_by" in r:
        sel = r["role_by"]
        need(isinstance(sel,dict) and len(sel)==1 and isinstance(next(iter(sel.values())),dict),
             "role_by expects one text selector mapped to statistic codes and roles")
        need(next(iter(sel.values())) and all(x in roles for x in next(iter(sel.values())).values()),
             "role_by: allowed value, sd, se, error, variance")
    if "levels" in r:
        need(
            isinstance(r["levels"], dict)
            and r.get("basis")
            and not (set(r["levels"]) & set(r.get("missing", {}))),
            "categorical levels require a field-specific basis and distinct missing codes",
        )
        need(
            not any(k in r for k in ("unit", "target", "units", "inline", "source_unit", "codes")),
            "levels are for unitless dictionary categories only",
        )
        need(
            all(decimal(x) == int(decimal(x)) for x in r["levels"].values()),
            "levels must be integer category codes",
        )
    need("rounding" not in r or "places" in r, "rounding without places")
    if "places" in r:
        present(Fraction(1), r)
    need(bool(r.get("by")) == bool(r.get("rules")), name + ": by and rules must appear together")
    if r.get("rules"):
        for metric, over in r["rules"].items():
            need(not ({"by", "rules"} & set(over)), "nested selectors unsupported")
            opt = {**r, **over}
            del opt["by"], opt["rules"]
            validate_rule(opt, name + "." + metric)
        return
    need(not r.get("unit") or r.get("target"), "target unit required for " + name)
    need(not r.get("units") or r.get("target"), "target required with units")
    need(
        not r.get("source_unit") or not r.get("unit"),
        "a source_unit cannot fill or override an actual unit column",
    )
    need(
        not r.get("source_unit") or r["source_unit"] in {r.get("target"), *r.get("units", {})},
        "unknown constant source unit",
    )
    need(not r.get("inline") or r.get("target"), "inline requires target")
    if "min" in r and "max" in r:
        need(frac(r["min"]) <= frac(r["max"]), "min > max")
    for bound in ("min", "max"):
        if bound in r:
            frac(r[bound])
    for u, spec in r.get("units", {}).items():
        t = affine(spec)
        need(u and (u != r.get("target") or t == (0, 1, 0)), "nonidentity target unit")
    for unit, codes in r.get("codes", {}).items():
        need(unit in {r.get("target", ""), *r.get("units", {})}, "unknown unit for missing code " + unit
             + " in " + name + ". Place codes only in the metric rules that use this source unit.")
        need(
            isinstance(codes, dict) and len({decimal(k) for k in codes}) == len(codes),
            "source codes require unique numeric keys per unit",
        )
        for token in r.get("missing", {}):
            try:
                n = parsed(token, r)
            except ValueError:
                continue
            need(
                all(n != decimal(v) for v in codes),
                f"{name}: a unit-independent missing marker masks a unit-specific code for {unit}",
            )
    for codes in [r.get("missing", {}), *r.get("codes", {}).values()]:
        need(
            isinstance(codes, dict) and all(isinstance(t, str) and t for t in codes.values()),
            "missing code needs a reason",
        )
    need(isinstance(r.get("review_missing", []), list), "review_missing is a list of reasons")
    need("null_reason" not in r or (isinstance(r["null_reason"],str) and r["null_reason"].strip()),
         "null_reason needs a stated meaning in the source dictionary")


def measure(raw, r, unit, unit_rule, row, json_null=False):
    """Return (cell, output-unit, events, review, conversion-evidence)."""
    token = normalize(raw, r)
    target = r.get("target", "")
    rules = {**r.get("units", {}), target: "1"}
    if not r.get("unit"):
        unit = r.get("source_unit", "" if r.get("inline") else target)
    doc = dict(source_unit=unit, target_unit=target)
    if r.get("role", "value") != "value":
        doc["stat_role"] = r["role"]
    missing = r.get("missing", {})
    codes = []
    review = False

    def blank(reason, flag=True):
        nonlocal review
        codes.append(reason)
        review = review or flag
        mode = r.get("blank_unit", "target")
        label = unit if mode == "source" else (target if mode == "target" and unit in rules else "")
        return "", label, codes, review, doc

    def absent(why):
        return blank("missing:" + why, why in r.get("review_missing", []))

    if r.get("inactive") and all(row.get(k) == v for k, v in r["inactive"].items()):
        if token in r.get("inactive_literals", [""]):
            return blank("not_applicable", False)
        return blank("unexpected_value")
    if json_null:
        if unit not in rules:
            codes.append("unknown_unit")
            review = True
        if r.get("invalid_if") and matches(r["invalid_if"],row):
            doc["invalid_flags"]=", ".join(k+"="+row[k] for k in r["invalid_if"])
            return blank("invalid_qc")
        return absent(r["null_reason"]) if "null_reason" in r else blank("missing:JSON null")
    if token in r.get("levels", {}):
        doc["level"] = token
        token = str(r["levels"][token])
        codes.append("category")
    elif "levels" in r and token not in missing:
        return blank("invalid_number")
    x = None
    if token and token not in missing:
        try:
            x = parsed(token, r)
        except ValueError:
            if r.get("inline"):
                names = set(rules) | set(unit_rule.get("map", {}))
                for suffix in sorted(names, key=lambda y: (-len(y), y)):
                    if not suffix or not token.endswith(suffix):
                        continue
                    left = token[: -len(suffix)]
                    if suffix[0].isdigit() and not left.endswith(" "):
                        continue
                    try:
                        x = parsed(left.rstrip(), r)
                    except ValueError:
                        continue
                    suffix = plain(suffix, unit_rule)
                    doc["inline_unit"] = suffix
                    if unit and unit != suffix:
                        return blank("unit_conflict")
                    unit = suffix
                    doc["source_unit"] = unit
                    break
    if unit not in rules:
        codes.append("unknown_unit")
        review = True
    invalid=r.get("invalid_if",{})
    if invalid and matches(invalid,row):
        doc["invalid_flags"]=", ".join(k+"="+row[k] for k in invalid)
        return blank("invalid_qc")
    if token in missing:
        return absent(missing[token])
    if not token:
        return blank("missing:blank")
    if x is None:
        if token.startswith(("<", ">", "≤", "≥")):
            return blank("censored")
        return blank("invalid_number")
    if unit not in rules:
        return "", unit if r.get("blank_unit") == "source" else "", codes, review, doc
    doc["source_number"] = str(x)
    for literal, why in r.get("codes", {}).get(unit, {}).items():
        if x == decimal(literal):
            doc["code"] = literal
            return absent(why)
    decoded = Fraction(x)
    if "storage" in r:
        transform = r["storage"]
        if isinstance(transform,dict) and "by" in transform:
            marker = row[transform["by"]]
            doc["storage_code"] = marker
            if marker not in transform["rules"]:
                return blank("unknown_storage")
            transform = transform["rules"][marker]
        d,e,f = affine(transform)
        decoded=(decoded+d)*e+f
        doc.update(store_pre=str(d),store_scale=str(e),store_offset=str(f),decoded=str(decoded))
        if (d,e,f)!=(0,1,0):
            codes.append("decode_storage")
    spread = r.get("role", "value") != "value"
    a, b, c = affine(rules[unit], spread)
    if r.get("role") == "variance":
        b = b * b
    doc.update(pre=str(a), scale=str(b), offset=str(c))
    if spread:
        doc["stat_role"] = r["role"]
    exact = (decoded + a) * b + c
    if spread and decoded < 0:
        return blank("negative_" + r["role"])
    if r.get("integer") and exact.denominator != 1:
        return blank("not_integer")
    low = "min" in r and matches(r.get("min_when",{}),row) and (
        exact < frac(r["min"]) or (r.get("min_open") and exact == frac(r["min"])))
    high = "max" in r and matches(r.get("max_when",{}),row) and (
        exact > frac(r["max"]) or (r.get("max_open") and exact == frac(r["max"])))
    if low or high:
        bound = "min" if low else "max"
        doc["boundary"] = str(r[bound])
        doc["relation"] = (
            ("≤" if r.get("min_open") else "<") if low else ("≥" if r.get("max_open") else ">")
        )
        try:
            doc["tested"] = present(exact, {})
        except ValueError:
            doc["tested"] = str(exact)
        if r.get(bound+"_action",r.get("range")) == "blank":
            return blank("out_of_range")
        codes.append("out_of_range")
        review = True
    try:
        out = present(exact, r, x)
    except ValueError:
        return blank("needs_rounding_rule")
    try:
        written = Fraction(decimal(out))
    except ValueError:
        return blank("precision_limit")
    if written != exact:
        doc["rounded"] = r["rounding"]
        doc["unrounded"] = str(exact)
        codes.append("rounded")
    if (a, b, c) != (0, 1, 0):
        codes.append("convert")
    elif token != raw or out != raw or unit != target:
        codes.append("normalize")
    return out, target, codes or ["unchanged"], review, doc
