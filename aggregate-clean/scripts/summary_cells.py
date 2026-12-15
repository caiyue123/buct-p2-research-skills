"""Optional adapter primitives. Call only after checking the paper's definitions."""
from decimal import Decimal
import re


def split_pair(text, *, nd=(), scalar=False):
    """Plain decimal means ± SD. Supply the text without footnote nodes.

    Return value, sd, state, issues. Keep the original text separately.
    The caller must map verified ND codes to both missing fields for clean.py.
    """
    token = text.strip()
    if token and token in nd:
        return "", "", "not_detected", []
    pieces = token.split("±")
    if len(pieces) > 2 or (scalar and len(pieces) != 1):
        return "", "", "review", ["ambiguous_shape"]
    issues = []

    def parse(x, name):
        s = x.strip().replace("−", "-")
        if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)", s):
            issues.append(name + ("_unreadable" if s else "_missing"))
        elif name == "sd" and Decimal(s) < 0:
            issues.append("sd_negative")
        else:
            return s
        return ""

    value = parse(pieces[0], "value")
    sd = "" if scalar else parse(pieces[1] if len(pieces) == 2 else "", "sd")
    return value, sd, "review" if issues else ("total" if scalar else "observed"), issues


def mass_ratio_factor(source, target):
    """Decimal scale for explicit mass/mass units. Do not infer a sample basis."""
    scale = {"kg": "1000", "g": "1", "mg": "0.001", "µg": "0.000001", "ng": "1e-9"}

    def parse(unit):
        literal = " ".join(unit.replace("μ", "µ").split())
        match = re.fullmatch(r"(kg|g|mg|µg|ng)\s*/\s*(1(?:0+)?)?\s*(kg|g|mg)(?: (FW|DW))?", literal)
        if not match:
            raise ValueError("Unrecognized mass ratio: " + unit)
        num, count, denom, basis = match.groups()
        return Decimal(scale[num]) / (Decimal(count or 1) * Decimal(scale[denom])), basis

    a, b = parse(source), parse(target)
    if a[1] != b[1]:
        raise ValueError("Incompatible or unresolved sample basis")
    return a[0] / b[0]
