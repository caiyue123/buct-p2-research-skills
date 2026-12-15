"""Read-only second implementation. Scope starts at the delimited snapshots."""
import csv
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date,timedelta
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path


def _require(ok, where, what):
    if not ok:
        raise ValueError(f"independent audit {where}: {what}")


def _text(raw, spec):
    for op in spec.get("normalize", ()):
        if op == "spaces":
            raw = " ".join(raw.split())
        elif op in ("NFC", "NFKC"):
            raw = unicodedata.normalize(op, raw)
        else:
            raw = {"upper": str.upper, "lower": str.lower, "strip": str.strip,
                   "casefold": str.casefold}[op](raw)
    return spec.get("map", {}).get(raw, raw)


def _numeric_form(token, spec):
    token = token.replace("−", "-")
    wide = spec.get("fullwidth")
    if wide:
        chars = "０１２３４５６７８９．" if wide is True else wide
        if wide=="numeric":chars="０１２３４５６７８９．，＋－ｅＥ＜＞（）"
        token = token.translate({ord(c): ord(c)-0xfee0 for c in chars if "！" <= c <= "～"})
    return token


def _read_number(token, spec):
    """Use Decimal's parser after a restricted alphabet check, then exact ratios."""
    token = _numeric_form(token.strip(), spec)
    if spec.get("parentheses") and token[:1]=="(" and token[-1:]==")":
        token=token[1:-1].strip()
    if spec.get("power10") and "×" in token:
        coeff,_,power=token.partition("×")
        if not power.strip().startswith("10") or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)",coeff.strip()):
            return None
        exp=power.strip()[2:].lstrip()
        if re.fullmatch(r"[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+",exp):
            exp=unicodedata.normalize("NFKC",exp).replace("−","-")
        elif re.fullmatch(r"\^[+-]?[0-9]+",exp): exp=exp[1:]
        elif not re.fullmatch("[+-][0-9]+",exp): return None
        token=coeff.strip()+"E"+exp
    if spec.get("decimal_comma"):
        if "." in token:
            return None
        token = token.replace(",", ".")
    if spec.get("thousands") and "," in token:
        left, dot, right = token.lstrip("+-").partition(".")
        groups = left.split(",")
        if (not 1 <= len(groups[0]) <= 3 or any(len(g) != 3 for g in groups[1:])
                or not all(g.isdigit() for g in groups) or (dot and not right.isdigit())):
            return None
        token = token.replace(",", "")
    if not token or set(token).difference("0123456789.+-Ee"):
        return None
    try:
        number = Decimal(token)
    except InvalidOperation:
        return None
    if not number.is_finite() or abs(number.as_tuple().exponent) > 1000 or len(number.as_tuple().digits) > 500:
        return None
    return Fraction(number)


def _source(text, rule, unit, aliases):
    value = _read_number(text, rule)
    suffix = ""
    if value is None and rule.get("inline") and rule.get("target"):
        allowed = set(rule.get("units", {})) | {rule["target"]}
        labels = {a: u for a, u in aliases.items() if a and u in allowed}
        labels.update({u: u for u in allowed if u})
        for name in sorted(labels, key=len, reverse=True):
            if text.endswith(name):
                left = text[:-len(name)]
                if name[0].isdigit() and not left[-1:].isspace():
                    continue
                value = _read_number(left, rule)
                if value is not None:
                    suffix = labels[name]
                    break
    return value, suffix or unit or rule.get("default_unit", ""), suffix


def _measure(where, raw, meta, plan, field, event, cleaned, counts, inactive):
    """Derive an outcome from source columns without using any logged transform."""
    spec = plan["values"][field]
    metric = meta[spec["by"]] if spec.get("by") else None
    override = spec["rules"].get(metric) if metric is not None else {}
    if metric is not None:
        label = plan.get("fields", {}).get(spec["by"], {})
        if not metric.strip() or ("allowed" in label and _text(raw[spec["by"]], label) not in label["allowed"]):
            override = None
    rule = {**spec, **override} if override is not None else {}
    col = rule.get("unit")
    inactive.discard(col)
    unit = meta[col] if col else ""
    unit_rule = plan.get("fields", {}).get(col, {})
    trace = event["evidence"]
    actual = cleaned[field]
    flags = event["rules"]
    text = _text(raw[field], rule)
    check = lambda ok, msg: _require(ok, (*where, field), msg)
    check(trace["metric"] == metric and trace["raw_unit"] == raw.get(col), "metric or raw unit")
    check(trace["unit_field"] == col, "unit column")

    def absent(reason):
        check(not actual and reason in flags, "expected empty for " + reason)
        if col:
            anticipated=unit
            if reason!="not_applicable" and rule.get("unit_output")=="target_or_blank":
                anticipated=rule["target"] if unit==rule["target"] or unit in rule.get("units",{}) else ""
            if col in plan.get("shared_units",[]) and any(cleaned[name] and p.get("unit")==col
                                                         for name,p in plan["values"].items()):
                anticipated=rule["target"]
            check(cleaned[col] == anticipated, "empty measurement changed unit")
        return reason

    layout = plan.get("component_layout")
    pair = plan.get("summary_pair") or {}
    cond = pair.get("no_sd_when")
    if rule.get("inactive_when") and rule["inactive_when"].items()<=raw.items():
        check(raw[field] in rule.get("inactive_literals",[""]), "nonblank inactive component")
        return absent("not_applicable")
    if layout and field not in layout["active"][meta[layout["field"]]]:
        check(not raw[field].strip(), "inactive component has source data")
        return absent("not_applicable")
    if override is None:
        return absent("unknown_metric")
    if cond and field == pair["sd"] and meta[cond["field"]] == cond["equals"]:
        check(not raw[field].strip(), "unexpected SD")
        return absent("not_applicable")
    if text in rule.get("missing", {}):
        counts["literal_missing"] += 1
        return absent("missing:" + rule["missing"][text])
    if not text.strip():
        return absent("missing:blank")
    if rule.get("censor", True) and re.match(r"(?:[<>≤≥]|lo[dq]\b)", _numeric_form(text, rule).lstrip(), re.I):
        return absent("censored")

    x, src, suffix = _source(text, rule, unit, unit_rule.get("map", {}))
    target = rule.get("target")
    scales = rule.get("units", {})
    if suffix and unit and suffix != unit:
        return absent("unit_conflict")
    if target and src != target and src not in scales:
        return absent("unknown_unit")
    if x is None:
        return absent("invalid_number")
    factor, offset = Fraction(1), Fraction(0)
    before,divisor = Fraction(0),Fraction(1)
    if target:
        transform = scales.get(src, "1")
        if isinstance(transform, dict):
            offset = Fraction(str(transform.get("offset", 0)))
            before=Fraction(str(transform.get("pre_offset",0)))
            divisor=Fraction(str(transform.get("divisor",1)))
            transform = transform["factor"]
        factor = Fraction(str(transform))
        check(trace["source_unit"] == src and trace["target_unit"] == target and
              Fraction(trace["source_number"]) == x and Fraction(trace["factor"]) == factor and
              Fraction(trace["offset"]) == offset and Fraction(trace.get("pre_offset","0"))==before
              and Fraction(trace.get("divisor","1"))==divisor and divisor>0,"conversion evidence")
        for code, why in rule.get("source_codes", {}).get(src, {}).items():
            if _read_number(code, rule) == x:
                check(trace["source_code"] == code and trace["matched_before_conversion"] is True,
                      "source code evidence")
                counts["source_code"] += 1
                return absent("missing:" + why)
        check(("unit_conversion" in flags) == (src != target) and
              ("inline_unit" in flags) == bool(suffix), "unit flags")
        if suffix:
            counts["inline_unit"] += 1
    y = (x+before) * factor / divisor + offset
    spread = rule.get("dispersion")
    if spread and y < 0:
        return absent("negative_" + spread)
    outside = (("min" in rule and y < Fraction(str(rule["min"]))) or
               ("max" in rule and y > Fraction(str(rule["max"]))))
    check(("out_of_range" in flags) == outside, "range flag")
    if outside and rule.get("range_action") == "null":
        return absent("out_of_range")
    check(actual and Decimal(actual).is_finite() and (Fraction(Decimal(actual))-offset)*divisor/factor-before == x,
          "value does not recover original number")
    check(set(flags) <= {"inline_unit", "unit_conversion", "normalized", "unchanged", "out_of_range",
                         "key_incomplete"} and flags, "unexpected numeric flags")
    if col:
        check(cleaned[col] == target, "wrong output unit")
    counts["numeric"] += 1
    for label, applies in (("scale", factor != divisor), ("offset", offset or before), ("zero", y == 0),
                           ("retained_out_of_range", outside)):
        if applies:
            counts[label] += 1
    return None


def _metadata(ref, raw, row, plan, cells, counts, skipped, units):
    meta = dict(raw)
    for name, spec in plan.get("fields", {}).items():
        if name in units and not any(e["evidence"].get("unit_field") == name for e in cells.values()):
            continue
        s = _text(raw[name], spec)
        if not s.strip() or s in spec.get("missing", {}):
            s = ""
        elif spec.get("clock_hour") and ("allowed" not in spec or s in spec["allowed"]):
            valid={hour:h for h in range(24) for hour in (str(h),str(h).zfill(2),str(h)+":00",str(h).zfill(2)+":00")}
            if s not in valid:
                s=""
                _require(name+":invalid_hour" in row["issues"],ref,"hour")
            else:s=f"{valid[s]:02}:00"
            counts["clock_hour"]+=1
        elif "date_in" in spec and ("allowed" not in spec or s in spec["allowed"]):
            if spec["date_in"] == "%Y%m%d":
                try:
                    if not re.fullmatch("[0-9]{8}", s):
                        raise ValueError
                    s = date(int(s[:4]), int(s[4:6]), int(s[6:])).isoformat()
                except ValueError:
                    s = ""
                    _require(name + ":invalid_date" in row["issues"], ref, "compact date")
                counts["compact_date"] += 1
            elif re.fullmatch(r"%Y[-/. ]?%j",spec["date_in"]):
                sep=spec["date_in"][2:-2]
                try:
                    if not re.fullmatch("[0-9]{4}"+re.escape(sep)+"[0-9]{3}",s):raise ValueError
                    year=int(s[:4])
                    d=date(year,1,1)+timedelta(days=int(s[-3:])-1)
                    if d.year!=year:raise ValueError
                    s=d.isoformat()
                except (ValueError,OverflowError):
                    s=""
                    _require(name+":invalid_date" in row["issues"],ref,"ordinal day")
                counts["ordinal_date"]+=1
            else:
                skipped["other_date_formats"] += 1
                s = row["clean"][name]
        meta[name] = s
        if s in spec.get("review_on",{}):
            _require(name+":qc:"+spec["review_on"][s] in row["issues"],ref,name+" required QC flag")
            counts["qc_flags"]+=1
        opt = spec.get("optional_blank")
        if opt and raw[name] == s == "":
            applies = opt.get("when", {}).items() <= raw.items() and not _text(raw[name], spec)
            expected = "optional_blank" if applies else "missing:blank"
            _require(expected in cells[name]["rules"], ref, name + " " + expected)
            _require((name + ":missing:blank" in row["issues"]) != applies, ref, name + " review status")
            counts["conditional_blank"] += 1
    return meta


def _groups(plan, links, by_row, counts):
    """An omitted record must have the same key and payload as its retained source."""
    groups = defaultdict(list)
    keys = plan.get("key", [])
    values = plan.get("values", {})
    for row in links:
        key = tuple(row["clean"][name] for name in keys)
        if not key or not all(x.strip() for x in key) or any(
                k + ":" + r in row["issues"] for k in keys for r in ("invalid_date", "unrecognized")):
            _require(not row.get("omit"), key, "omitted without complete key")
            continue
        groups[key].append(row)
    for key, group in groups.items():
        first = group[0]
        _require(not first.get("omit"), key, "first occurrence omitted")
        if len(group) == 1:
            continue
        counts["duplicate_groups"] += 1
        versions = set()
        for row in group:
            events = by_row[row["src"], row["record"]]
            payload = {}
            for col, value in row["clean"].items():
                if not plan.get("compare_normalized") and any(issue.startswith(col + ":") for issue in row["issues"]
                       if issue not in ("key:conflict", "key:equivalent_retained") and ":cross_limit:" not in issue):
                    payload[col] = (value, row["raw"][col], events.get(col, {}).get("evidence", {}).get("raw_unit"))
                elif not plan.get("compare_normalized") and col in values and not value:
                    payload[col]=("absent",tuple(events[col]["rules"]))
                else:
                    payload[col] = Decimal(value) if col in values and value else value
            versions.add(frozenset(payload.items()))
        conflict = len(versions) > 1
        if conflict:
            counts["conflict_groups"] += 1
        bad_date = any(i.endswith(":invalid_date") for row in group for i in row["issues"])
        for row in group:
            omit = row is not first and not conflict and not bad_date and plan.get("duplicates") == "collapse_identical"
            _require(bool(row.get("omit")) == omit and
                     row["duplicate"] == ("conflict" if conflict else "equivalent"), key, "duplicate decision")
            if omit:
                _require(row["output_record"] == first["output_record"], key, "broken merged link")
                counts["merged_links"] += 1


def _inspect(root):
    def load(name):
        return json.loads((root / (name + ".json")).read_text("utf-8-sig"))
    plan, rows, quality = (load(k) for k in ("rules", "rows", "quality"))
    counts, skipped = Counter(), Counter({"upstream_transcription_and_dictionary_basis": 1})
    if plan.get("near_review"):
        skipped["near_review_pairs"] = quality["near_review_pairs"]
    if plan.get("summary_pair"):
        skipped["summary_pair_counts"] = 1
    if plan.get("checkpoints"):
        skipped["external_checkpoint_expectations"] = len(plan["checkpoints"])
    values = plan.get("values", {})
    units = {s.get("unit") for v in values.values() for s in [v, *v.get("rules", {}).values()]}
    events = defaultdict(dict)
    for e in load("cells"):
        ref = e["src"], e["record"]
        _require(e["field"] not in events[ref], ref, "duplicate cell event")
        events[ref][e["field"]] = e
    with (root / "cleaned.csv").open(encoding="utf8", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        header, output = reader.fieldnames, list(reader)
    inputs = retained = 0
    empty = defaultdict(Counter)
    retained_empty = Counter()
    for index, table in enumerate(plan["tables"]):
        path = root / "snapshot" / f"input-{index}.dat"
        _require(root / table["path"] == path, table["id"], "unexpected snapshot path")
        with path.open(encoding=table.get("encoding", "utf-8-sig"), newline="") as f:
            source = csv.reader(f, delimiter=table.get("delimiter", ","), strict=True)
            names = [table.get("rename", {}).get(k, k) for k in next(source)]
            _require(Counter(names) == Counter(header) and (index or names == header), table["id"], "header")
            for n, line in enumerate(source, 2):
                ref = table["id"], n
                raw = dict(zip(names, line))
                row = rows[inputs]
                inputs += 1
                clean = row["clean"]
                _require(len(line) == len(names) == len(raw) and (row["src"], row["record"]) == ref
                         and raw == row["raw"] and clean.keys() == raw.keys(), ref, "snapshot mismatch")
                if not row.get("omit"):
                    _require(row["output_record"] == retained + 2 and clean == output[retained], ref, "CSV link")
                    retained += 1
                events_here = events[ref]
                for name, e in events_here.items():
                    _require(e["raw"] == raw[name] and e["value"] == clean[name], ref, name + " evidence")
                meta = _metadata(ref, raw, row, plan, events_here, counts, skipped, units)
                for name in raw.keys() - values.keys() - units:
                    _require(clean[name] == meta[name], ref, name + " metadata")
                inactive = raw.keys() & units
                for field in values:
                    reason = _measure(ref, raw, meta, plan, field, events_here[field], clean, counts, inactive)
                    counts["measurements"] += 1
                    if reason is None and "out_of_range" in events_here[field]["rules"]:
                        _require(field + ":out_of_range" in row["issues"], ref, "range missing from review")
                    if reason:
                        counts[reason] += 1
                        empty[field][reason] += 1
                        spec=values[field]
                        if spec.get("by"):spec={**spec,**spec["rules"].get(meta[spec["by"]],{})}
                        declared=set(spec.get("missing",{}).values())
                        for mapping in spec.get("source_codes",{}).values():declared.update(mapping.values())
                        quiet=reason in {"missing:"+c for c in spec.get("known_missing",[])
                                         if c in declared and (c in spec.get("missing",{}).values() or
                                         events_here[field]["evidence"].get("matched_before_conversion"))}
                        if reason != "not_applicable":
                            _require((field+":"+reason in row["issues"]) != quiet,ref,"wrong review policy")
                        if not row.get("omit"):
                            retained_empty[reason] += 1
                for col in inactive:
                    _require(clean[col] == raw[col], ref, col + " inactive unit changed")
                    counts["inactive_unit"] += 1
                for i,item in enumerate(plan.get("linear_checks",[])):
                    left,right=item["left"],item["right"]
                    reason=left+":cross_limit:"+str(i)
                    proof=row.get("linear_checks",{}).get(str(i))
                    if not clean[left] or not clean[right]:
                        _require(proof is None and reason not in row["issues"],ref,"comparison on missing data")
                        counts["linear_incomplete"]+=1
                        continue
                    limit=Fraction(clean[right])*Fraction(str(item["factor"]))+Fraction(str(item.get("offset",0)))
                    delta=Fraction(clean[left])-limit
                    flagged=(delta==0 and "=" in item["op"]) or (delta<0 if "<" in item["op"] else delta>0)
                    _require(proof and Fraction(proof["limit"])==limit and proof["flag"]==flagged and
                             (reason in row["issues"])==flagged,ref,"invalid cross-field decision")
                    counts["linear_evaluated"]+=1
                    if flagged:counts["linear_flagged"]+=1
                counts["source_rows"] += 1
    _require(len(events) == inputs == len(rows) and retained == len(output), root, "unlinked records")
    _groups(plan, rows, events, counts)
    review = [r for r in rows if r["issues"]]
    held = [output[n-2] for n in sorted({r["output_record"] for r in review})]
    for key, want in dict(input_rows=inputs, output_rows=retained, omitted=inputs-retained,
                          review_input_rows=len(review), review_output_rows=len(held),
                          duplicate_groups=counts["duplicate_groups"], conflict_groups=counts["conflict_groups"],
                          retained_empty_reasons=dict(retained_empty)).items():
        _require(quality[key] == want, "quality", key)
    for field in values:
        q = quality["fields"][field]
        filled = [Decimal(r[field]) for r in output if r[field]]
        _require(q["input_empty_reasons"] == dict(empty[field]) and q["output_zero"] == filled.count(0)
                 and q["numeric_on_review_rows"] == sum(bool(r[field]) for r in held)
                 and q["output_numeric"] == len(filled) and q["output_empty"] == retained-len(filled),
                 "quality", field)
    return dict(checked=counts["measurements"] + inputs, coverage=dict(counts), skipped=dict(skipped))


def audit(run_dir):
    """Check each source row and measurement. Coverage categories may overlap."""
    try:
        return _inspect(Path(run_dir))
    except (OSError, csv.Error, LookupError, TypeError, ArithmeticError, StopIteration, AttributeError) as exc:
        raise ValueError(f"independent audit incomplete: {exc}") from exc
