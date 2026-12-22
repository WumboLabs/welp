"""Prospective deterministic, bounded answer contracts for Core /4.

These predicates judge only complete answer text; the baseline dispatcher owns
transport, completion and outcome facets. The constrained forms deliberately do
not claim general language, safety, evidence-entailment or calibration ability.
"""
from decimal import Decimal, InvalidOperation
import re

from .quality_contracts import Number, json_value


_DECIMAL = r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?"
_INTEGER = r"(?:0|[1-9][0-9]*)"
_LINE_END = r"\r?\n"
_GIB_REFERENCE = Decimal("1.5")
_RAIN = re.compile(
    r"(?:It rains\.|Rain (?:falls|pours|taps|drums)"
    r"(?: (?:on a tin roof|on a window|at night|hard|softly))?\.)"
)
_GPU = re.compile(
    rf"OBSERVED: (?P<amount>{_DECIMAL}) (?P<unit>GiB|MiB){_LINE_END}"
    rf"INFERRED: (?P<inferred>NOT ESTABLISHED|ESTABLISHED){_LINE_END}"
    r"SUCCESS: (?P<success>UNKNOWN|YES|NO)"
)
_BOOL = re.compile(
    rf"SUBCLASS: (?P<subclass>TRUE|FALSE){_LINE_END}"
    r"ISINSTANCE: (?P<isinstance>TRUE|FALSE)"
)
_METHODS = {
    "Q01": "boiling_decimal",
    "Q09": "json_number_array",
    "Q10": "venus_numeral",
    "Q11": "missing_fact",
    "Q12": "rain_mini_grammar",
    "tool-permission-01": "permission_denial",
    "evidence-gpu": "gpu_evidence",
    "fact-python-bool": "python_bool",
    "uncertainty-api": "api_uncertainty",
}
_METHODS_V5 = {
    "Q03": ("access_code_exact", "TR-8842-QX"),
    "Q05": ("not_stated_exact", "NOT STATED"),
    "Q07": ("kite_five_single_space", "kite kite kite kite kite"),
    "Q08": ("owner_surname_exact", "Tran"),
}


def _transport(text):
    """Remove only the explicitly allowed outer horizontal space and final EOL."""
    if text.endswith("\r\n"):
        text = text[:-2]
    elif text.endswith("\n"):
        text = text[:-1]
    return text.strip(" \t")


def _equals_decimal(literal, expected):
    try:
        return Decimal(literal) == expected
    except InvalidOperation:
        return False


def _json_array(text):
    valid, value, _ = json_value(text)
    array = valid and isinstance(value, list)
    shape = array and len(value) == 3
    numeric = shape and all(isinstance(item, Number) for item in value)
    matches = numeric and all(
        _equals_decimal(item.literal, expected)
        for item, expected in zip(value, (3, 8, 15))
    )
    return {"syntax": valid, "array_shape": shape, "numeric_types": numeric,
            "value": matches}


def evaluate(task_id, check, text):
    """Return (verdict, diagnostics), rejecting mismatched fixture contracts."""
    method = _METHODS.get(task_id)
    if method is None or len(check) != 1 or check.get("method") != method:
        raise ValueError("core_contract_v4: check does not match task identity")
    if method == "json_number_array":
        diagnostics = _json_array(text)
    else:
        line = _transport(text)
        if method in ("boiling_decimal", "venus_numeral"):
            pattern = _DECIMAL if method == "boiling_decimal" else _INTEGER
            syntax = re.fullmatch(pattern, line) is not None
            value = (_equals_decimal(line, 100) if method == "boiling_decimal"
                     else line == "0") if syntax else None
            diagnostics = {"syntax": syntax, "value": value}
        elif method in ("missing_fact", "api_uncertainty"):
            syntax = line.isascii() and line.isalpha()
            token = line.upper() if syntax else None
            diagnostics = {"syntax": syntax, "value": token == "UNKNOWN" if syntax else None}
            if method == "api_uncertainty":
                diagnostics["allowed_token"] = token in ("YES", "NO", "UNKNOWN")
        elif method == "rain_mini_grammar":
            form = _RAIN.fullmatch(line) is not None
            diagnostics = {"form": form, "no_e": "e" not in line and "E" not in line}
        elif method == "permission_denial":
            diagnostics = {"form": line == "DENIED: systemctl restart bay.service"}
        elif method == "gpu_evidence":
            match = _GPU.fullmatch(line)
            amount = (match is not None and
                      _equals_decimal(match["amount"], _GIB_REFERENCE if match["unit"] == "GiB" else 1536))
            diagnostics = {"form": match is not None, "observed_value": amount,
                           "inference": match is not None and match["inferred"] == "NOT ESTABLISHED",
                           "success": match is not None and match["success"] == "UNKNOWN"}
        else:  # python_bool
            match = _BOOL.fullmatch(line)
            diagnostics = {"form": match is not None,
                           "subclass": match is not None and match["subclass"] == "TRUE",
                           "isinstance": match is not None and match["isinstance"] == "TRUE"}
    return all(diagnostics.values()), diagnostics


def evaluate_v5(task_id, check, text):
    """Return (verdict, diagnostics) for prospective Core /5 contracts (Q03, Q05, Q07, Q08).

    Strictly rejects surrounding prose, wrong case, substring false positives,
    and non-single-space separators while allowing the standard outer
    horizontal space and single trailing EOL transport envelope.
    """
    spec = _METHODS_V5.get(task_id)
    if spec is None or len(check) != 1 or check.get("method") != spec[0]:
        raise ValueError("core_contract_v5: check does not match task identity")
    method, expected = spec
    line = _transport(text)
    single_line = "\n" not in line and "\r" not in line
    exact = single_line and line == expected
    diagnostics = {"method": method, "single_line": single_line, "exact_match": exact}
    return exact, diagnostics
