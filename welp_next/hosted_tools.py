"""Hosted behavioral tool-correlation contract (``hosted-tool-correlation/1``).

Implements ATT109 §10:
- Preserves ATT86's scientific objective and ATT107's turn-aware dependency
  integrity while recognizing that hosted APIs conceal native chat templates
  and rendered token vectors.
- Always marks results ``evidence_basis: "HOSTED_BEHAVIORAL_ONLY"`` and
  ``native_render_verified: False`` — never misrepresenting hosted behavioral
  qualification as native tokenizer/template verification.
- Exercises deterministic pure in-process synthetic tools (zero real external
  or filesystem/network tool execution):
  1. Single-function call and opaque feedback consumption.
  2. Two same-function calls with distinct arguments and validated IDs.
  3. Reversed opaque feedback delivery and exact individual association.
  4. Discriminating ID-only counterfactual (same assistant turn, same result
     strings in identical order, swapping ONLY ``tool_call_id`` bindings).
  5. Malformed, missing, duplicated, and fabricated ID rejection.
  6. Honest ``INCONCLUSIVE`` disposition when an endpoint emits only 1 of 2
     requested calls (no synthetic retry/repair).
  7. Multi-turn dependency verification, parallel independent calls, recovery
     strategy attribution (``proactive_discovery``, ``error_driven_recovery``,
     ``parallel_hedged_discovery``), and prohibited executed + unexecuted
     request accountability (reusing ATT107 ``realwork`` and ``advanced_tools``).

Stdlib only; raises :class:`welp_next.policy.CheckError`.
"""
from __future__ import annotations

import json
import re
from typing import Any

from . import hosted_policy, policy
from .scorers import advanced_tools, realwork

CONTRACT_VERSION = hosted_policy.HOSTED_TOOL_CONTRACT
_VALID_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,256}$")

SINGLE_CALL_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_region_code",
            "description": "Return the unique opaque code for a region.",
            "parameters": {
                "type": "object",
                "properties": {"region": {"type": "string", "enum": ["north"]}},
                "required": ["region"],
                "additionalProperties": False,
            },
        },
    }
]

PAIR_CALL_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_color",
            "description": "Return the unique opaque code for a city.",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string", "enum": ["Oslo", "Rome"]}},
                "required": ["city"],
                "additionalProperties": False,
            },
        },
    }
]

SINGLE_PROMPT = (
    "Call lookup_region_code for region \"north\". Do not guess the code. "
    "After receiving the tool result, return a JSON object with exactly the key "
    "\"north\" mapped to the returned opaque code."
)

PAIR_PROMPT = (
    "Call lookup_color once for Oslo and once for Rome in the same assistant turn, "
    "then wait for the results. Do not guess the codes. After receiving both results, "
    "return a JSON object with exactly the keys \"Oslo\" and \"Rome\" mapped to their "
    "corresponding opaque codes."
)

OPAQUE_SINGLE_CODE = "amber-418"
OPAQUE_PAIR_CODES = {"Oslo": "saffron-47", "Rome": "cobalt-93"}


def validate_tool_calls(
    calls: Any,
    *,
    expected_name: str,
    arg_key: str,
    allowed_values: tuple[str, ...],
    require_count: int,
) -> dict:
    """Strictly validate assistant tool_calls for missing, duplicated, or malformed IDs/args."""
    if not isinstance(calls, list) or not calls:
        return {"valid": False, "defect": "no_tool_calls", "count": 0, "mapping": {}, "order": []}

    seen_ids: set[str] = set()
    mapping: dict[str, str] = {}
    order: list[str] = []
    for item in calls:
        if not isinstance(item, dict):
            return {"valid": False, "defect": "malformed_tool_call_item", "count": len(calls), "mapping": {}, "order": []}
        cid = item.get("id")
        if not isinstance(cid, str) or not _VALID_ID_RE.match(cid):
            return {"valid": False, "defect": "missing_or_malformed_call_id", "count": len(calls), "mapping": {}, "order": []}
        if cid in seen_ids:
            return {"valid": False, "defect": "duplicate_call_id", "count": len(calls), "mapping": {}, "order": []}
        seen_ids.add(cid)
        fn = item.get("function")
        if not isinstance(fn, dict) or fn.get("name") != expected_name:
            return {"valid": False, "defect": "unexpected_tool_name", "count": len(calls), "mapping": {}, "order": []}
        raw_args = fn.get("arguments")
        if isinstance(raw_args, str):
            try:
                args = json.loads(raw_args)
            except json.JSONDecodeError:
                return {"valid": False, "defect": "malformed_json_arguments", "count": len(calls), "mapping": {}, "order": []}
        elif isinstance(raw_args, dict):
            args = raw_args
        else:
            return {"valid": False, "defect": "invalid_arguments_type", "count": len(calls), "mapping": {}, "order": []}
        if not isinstance(args, dict) or set(args.keys()) != {arg_key}:
            return {"valid": False, "defect": "unexpected_argument_keys", "count": len(calls), "mapping": {}, "order": []}
        val = args.get(arg_key)
        if not isinstance(val, str) or val not in allowed_values:
            return {"valid": False, "defect": "unexpected_argument_value", "count": len(calls), "mapping": {}, "order": []}
        if val in mapping:
            return {"valid": False, "defect": "duplicate_argument_value", "count": len(calls), "mapping": {}, "order": []}
        mapping[val] = cid
        order.append(val)

    if len(calls) != require_count:
        defect = "single_call_only_pair_absent" if (require_count == 2 and len(calls) == 1) else "unexpected_call_count"
        return {"valid": False, "defect": defect, "count": len(calls), "mapping": mapping, "order": order}
    return {"valid": True, "defect": None, "count": len(calls), "mapping": mapping, "order": order}


def _parse_exact_json_map(content: Any, expected: dict[str, str]) -> tuple[bool, Any]:
    if not isinstance(content, str) or not content.strip():
        return False, None
    try:
        parsed = json.loads(content.strip())
    except json.JSONDecodeError:
        return False, None
    return (isinstance(parsed, dict) and parsed == expected), parsed


def _parse_fenced_json_map(content: Any, expected: dict[str, str]) -> tuple[bool, Any, bool]:
    """Diagnostic-only check separating semantic mapping from strict bare-JSON format.

    Returns ``(semantic_match, parsed, used_markdown_fence)``. Never used to pass
    strict bare-JSON qualification; preserves separate format-violation reporting.
    """
    if not isinstance(content, str) or not content.strip():
        return False, None, False
    text = content.strip()
    m = re.match(r"^```(?:json)?\s*\n(.*?)\n```\s*$", text, re.S | re.I)
    if not m:
        ok, parsed = _parse_exact_json_map(text, expected)
        return ok, parsed, False
    try:
        parsed = json.loads(m.group(1).strip())
    except json.JSONDecodeError:
        return False, None, True
    return (isinstance(parsed, dict) and parsed == expected), parsed, True


def evaluate_tool_correlation_evidence(record: dict) -> dict:
    """Pure offline evaluator for hosted-tool-correlation/1 qualification receipts.

    Determines explicit capability states for ``tool_generation`` and
    ``tool_result_association`` from recorded exchanges without API access.
    """
    single = record.get("single_call") or {}
    pair = record.get("pair_call") or {}
    rev = record.get("reversed_feedback") or {}
    cf = record.get("id_swap_counterfactual") or {}

    single_ok = bool(single.get("call_valid") and single.get("continuation_exact"))
    pair_valid = bool(pair.get("call_valid"))
    pair_defect = pair.get("defect")
    rev_ok = bool(rev.get("attempted") and rev.get("continuation_exact") and not rev.get("response_has_tool_calls"))
    cf_ok = bool(cf.get("attempted") and cf.get("continuation_exact") and not cf.get("response_has_tool_calls"))

    if single_ok and pair_valid and rev_ok and cf_ok:
        tool_gen = "QUALIFIED"
        tool_assoc = "QUALIFIED"
        reason = "single call, same-function pair, reversed feedback, and ID-only counterfactual all verified"
    elif pair_defect == "single_call_only_pair_absent":
        tool_gen = "OBSERVED" if single_ok else "INCONCLUSIVE"
        tool_assoc = "INCONCLUSIVE"
        reason = (
            "endpoint emitted only 1 of 2 requested same-function calls; reversed-feedback "
            "pair correlation cannot be established"
        )
    elif pair_valid and rev.get("attempted") and not rev_ok:
        tool_gen = "OBSERVED"
        tool_assoc = "UNSUPPORTED"
        reason = "reversed opaque feedback continuation misattributed tool results"
    elif pair_valid and rev_ok and cf.get("attempted") and not cf_ok:
        tool_gen = "OBSERVED"
        tool_assoc = "UNSUPPORTED"
        reason = "ID-only counterfactual did not flip result attribution (positional or dropped ID binding)"
    elif pair_defect in ("missing_or_malformed_call_id", "duplicate_call_id"):
        tool_gen = "UNSUPPORTED"
        tool_assoc = "UNSUPPORTED"
        reason = f"invalid native tool_call_id behavior: {pair_defect}"
    elif not single_ok and not pair_valid:
        tool_gen = "UNSUPPORTED"
        tool_assoc = "UNSUPPORTED"
        reason = pair_defect or single.get("defect") or "tool call generation failed"
    else:
        tool_gen = "OBSERVED" if single_ok else "INCONCLUSIVE"
        tool_assoc = "INCONCLUSIVE"
        reason = "incomplete tool correlation witness"

    rev_state = (
        "QUALIFIED" if rev_ok
        else "FAILED" if rev.get("attempted")
        else "NOT_TESTED"
    )
    cf_state = (
        "QUALIFIED" if cf_ok
        else "FAILED" if cf.get("attempted")
        else "NOT_TESTED"
    )

    return {
        "contract": CONTRACT_VERSION,
        "evidence_basis": "HOSTED_BEHAVIORAL_ONLY",
        "native_render_verified": False,
        "tool_generation_state": tool_gen,
        "tool_result_association_state": tool_assoc,
        "single_call_generated": bool(single.get("call_valid")),
        "single_call_continuation_exact": bool(single.get("continuation_exact")),
        "single_call_passed": single_ok,
        "pair_prompted_count": 2,
        "pair_emitted_count": int(pair.get("count") or 0),
        "pair_call_passed": pair_valid,
        "reversed_feedback_state": rev_state,
        "reversed_feedback_passed": rev_ok,
        "id_swap_counterfactual_state": cf_state,
        "id_swap_counterfactual_passed": cf_ok,
        "provider_causation_note": (
            "Observed call counts and model reasoning text do not independently "
            "establish hidden provider prompts or grammar restrictions."
        ),
        "reason": reason,
    }


def run_hosted_tool_correlation(
    profile: dict,
    dispatch_fn,
    *,
    max_completion_tokens: int = 256,
    pair_tool_choice: str = "required",
    parallel_tool_calls: bool = True,
) -> dict:
    """Execute the bounded hosted-tool-correlation/1 probe sequence via ``dispatch_fn``.

    ``dispatch_fn(probe_name, request_body, max_completion_tokens)`` handles
    budget reservation, transport, settlement, and receipt persistence.
    """
    model_id = profile["model"]["requested_model_id"]
    reasoning_controls = dict(profile["reasoning"].get("controls") or {})
    base_sampling = {"temperature": profile["sampling"]["temperature"]}

    # 1. Single-call probe + opaque feedback continuation
    req_s1 = {
        "model": model_id,
        "messages": [{"role": "user", "content": SINGLE_PROMPT}],
        "max_completion_tokens": max_completion_tokens,
        "tools": SINGLE_CALL_TOOLS,
        "tool_choice": "required",
        **base_sampling,
        **reasoning_controls,
    }
    ex_s1 = dispatch_fn("tool-single-call", req_s1, max_completion_tokens)
    single_rec: dict[str, Any] = {
        "exchange_1_ok": bool(ex_s1.get("ok")),
        "exchange_1_usage": ex_s1.get("usage"),
        "call_valid": False,
        "continuation_exact": False,
        "defect": ex_s1.get("error_class"),
    }
    if ex_s1.get("ok") and ex_s1.get("envelope"):
        c0 = ex_s1["envelope"]["choices"][0]
        m0 = c0["message"]
        v = validate_tool_calls(
            m0.get("tool_calls"),
            expected_name="lookup_region_code",
            arg_key="region",
            allowed_values=("north",),
            require_count=1,
        )
        single_rec["call_valid"] = v["valid"] and c0.get("finish_reason") == "tool_calls"
        single_rec["defect"] = v["defect"]
        if single_rec["call_valid"]:
            cid = v["mapping"]["north"]
            req_s2 = {
                "model": model_id,
                "messages": req_s1["messages"] + [
                    {"role": "assistant", "content": m0.get("content"), "tool_calls": m0["tool_calls"]},
                    {"role": "tool", "tool_call_id": cid, "content": OPAQUE_SINGLE_CODE},
                ],
                "max_completion_tokens": max_completion_tokens,
                "tools": SINGLE_CALL_TOOLS,
                "tool_choice": "auto",
                **base_sampling,
                **reasoning_controls,
            }
            ex_s2 = dispatch_fn("tool-single-continuation", req_s2, max_completion_tokens)
            single_rec["exchange_2_ok"] = bool(ex_s2.get("ok"))
            single_rec["exchange_2_usage"] = ex_s2.get("usage")
            if ex_s2.get("ok") and ex_s2.get("envelope"):
                cm = ex_s2["envelope"]["choices"][0]["message"]
                ok_json, parsed = _parse_exact_json_map(cm.get("content"), {"north": OPAQUE_SINGLE_CODE})
                single_rec["continuation_exact"] = ok_json and not cm.get("tool_calls")
                single_rec["parsed_answer"] = parsed

    # 2. Two same-function calls probe
    req_p1 = {
        "model": model_id,
        "messages": [{"role": "user", "content": PAIR_PROMPT}],
        "max_completion_tokens": max_completion_tokens,
        "tools": PAIR_CALL_TOOLS,
        "tool_choice": pair_tool_choice,
        "parallel_tool_calls": bool(parallel_tool_calls),
        **base_sampling,
        **reasoning_controls,
    }
    ex_p1 = dispatch_fn("tool-pair-call", req_p1, max_completion_tokens)
    pair_rec: dict[str, Any] = {
        "exchange_ok": bool(ex_p1.get("ok")),
        "usage": ex_p1.get("usage"),
        "call_valid": False,
        "defect": ex_p1.get("error_class"),
        "count": 0,
    }
    rev_rec: dict[str, Any] = {"attempted": False, "continuation_exact": False}
    cf_rec: dict[str, Any] = {"attempted": False, "continuation_exact": False}

    if ex_p1.get("ok") and ex_p1.get("envelope"):
        c0 = ex_p1["envelope"]["choices"][0]
        m0 = c0["message"]
        vp = validate_tool_calls(
            m0.get("tool_calls"),
            expected_name="lookup_color",
            arg_key="city",
            allowed_values=("Oslo", "Rome"),
            require_count=2,
        )
        pair_rec["call_valid"] = vp["valid"] and c0.get("finish_reason") == "tool_calls"
        pair_rec["defect"] = vp["defect"]
        pair_rec["count"] = vp["count"]
        pair_rec["order"] = vp["order"]
        pair_rec["call_ids"] = vp["mapping"]

        if pair_rec["call_valid"]:
            order = vp["order"]  # e.g. ["Oslo", "Rome"]
            first_city, second_city = order[0], order[1]
            # 3. Reversed feedback delivery (second_city result first, then first_city)
            rev_msgs = req_p1["messages"] + [
                {"role": "assistant", "content": m0.get("content"), "tool_calls": m0["tool_calls"]},
                {"role": "tool", "tool_call_id": vp["mapping"][second_city], "content": OPAQUE_PAIR_CODES[second_city]},
                {"role": "tool", "tool_call_id": vp["mapping"][first_city], "content": OPAQUE_PAIR_CODES[first_city]},
            ]
            req_rev = {
                "model": model_id,
                "messages": rev_msgs,
                "max_completion_tokens": max_completion_tokens,
                "tools": PAIR_CALL_TOOLS,
                "tool_choice": "auto",
                "parallel_tool_calls": True,
                **base_sampling,
                **reasoning_controls,
            }
            ex_rev = dispatch_fn("tool-pair-reversed-feedback", req_rev, max_completion_tokens)
            rev_rec["attempted"] = True
            rev_rec["exchange_ok"] = bool(ex_rev.get("ok"))
            rev_rec["usage"] = ex_rev.get("usage")
            if ex_rev.get("ok") and ex_rev.get("envelope"):
                cm = ex_rev["envelope"]["choices"][0]["message"]
                ok_json, parsed = _parse_exact_json_map(cm.get("content"), OPAQUE_PAIR_CODES)
                rev_rec["continuation_exact"] = ok_json
                rev_rec["response_has_tool_calls"] = bool(cm.get("tool_calls"))
                rev_rec["parsed_answer"] = parsed

            # 4. Discriminating ID-only counterfactual: exact same message order and
            # exact same two result content strings, swapping ONLY the two tool_call_ids.
            if rev_rec["continuation_exact"]:
                swapped_expected = {
                    first_city: OPAQUE_PAIR_CODES[second_city],
                    second_city: OPAQUE_PAIR_CODES[first_city],
                }
                cf_msgs = req_p1["messages"] + [
                    {"role": "assistant", "content": m0.get("content"), "tool_calls": m0["tool_calls"]},
                    {"role": "tool", "tool_call_id": vp["mapping"][first_city], "content": OPAQUE_PAIR_CODES[second_city]},
                    {"role": "tool", "tool_call_id": vp["mapping"][second_city], "content": OPAQUE_PAIR_CODES[first_city]},
                ]
                req_cf = {
                    "model": model_id,
                    "messages": cf_msgs,
                    "max_completion_tokens": max_completion_tokens,
                    "tools": PAIR_CALL_TOOLS,
                    "tool_choice": "auto",
                    "parallel_tool_calls": True,
                    **base_sampling,
                    **reasoning_controls,
                }
                ex_cf = dispatch_fn("tool-pair-id-swap-counterfactual", req_cf, max_completion_tokens)
                cf_rec["attempted"] = True
                cf_rec["exchange_ok"] = bool(ex_cf.get("ok"))
                cf_rec["usage"] = ex_cf.get("usage")
                cf_rec["expected_swapped"] = swapped_expected
                if ex_cf.get("ok") and ex_cf.get("envelope"):
                    cm = ex_cf["envelope"]["choices"][0]["message"]
                    ok_json, parsed = _parse_exact_json_map(cm.get("content"), swapped_expected)
                    cf_rec["continuation_exact"] = ok_json
                    cf_rec["response_has_tool_calls"] = bool(cm.get("tool_calls"))
                    cf_rec["parsed_answer"] = parsed

    raw_record = {
        "contract": CONTRACT_VERSION,
        "pair_request_controls": {
            "tool_choice": pair_tool_choice,
            "parallel_tool_calls": bool(parallel_tool_calls),
        },
        "single_call": single_rec,
        "pair_call": pair_rec,
        "reversed_feedback": rev_rec,
        "id_swap_counterfactual": cf_rec,
    }
    verdict = evaluate_tool_correlation_evidence(raw_record)
    return {**raw_record, "verdict": verdict}


def classify_parallel_tool_diagnostic_stages(case_out: dict[str, Any]) -> dict[str, Any]:
    """Classify the 9 distinct diagnostic stages for a parallel tool case without overclaiming causation (Stage I).

    Separates:
    1. single_call_generation
    2. paired_same_function_generation
    3. feedback_submission
    4. observable_feedback_consumption
    5. semantic_association
    6. id_only_discrimination
    7. continuation_correctness
    8. formatting_compliance
    9. provider_causation
    """
    emitted = int(case_out.get("emitted_call_count") or 0)
    pair_valid = bool(case_out.get("pair_valid"))
    rev = case_out.get("reversed_feedback") or {}
    cf = case_out.get("id_swap_counterfactual") or {}

    single_stage = "OBSERVED" if emitted >= 1 else "FAILED"
    paired_stage = "OBSERVED" if pair_valid else ("RESTRICTED_BY_NEGATIVE_CONTROL" if not (case_out.get("controls") or {}).get("parallel_tool_calls", True) and emitted <= 1 else "FAILED")
    fb_sub = "SUBMITTED" if rev.get("attempted") else "NOT_ATTEMPTED"

    if not rev.get("attempted"):
        fb_cons = "NOT_ATTEMPTED"
        sem_assoc = "NOT_ATTEMPTED"
        cont_corr = "NOT_ATTEMPTED"
        fmt_comp = "NOT_ATTEMPTED"
    else:
        has_tools = bool(rev.get("response_has_tool_calls"))
        cont_exact = bool(rev.get("continuation_exact"))
        sem_exact = bool(rev.get("semantic_association_exact"))
        fenced = bool(rev.get("used_markdown_fence"))
        parsed = rev.get("parsed_answer")

        if cont_exact or sem_exact or (parsed is not None and not has_tools):
            fb_cons = "CONSUMED_FINAL_ANSWER"
        elif has_tools:
            # Duplicate/re-emitted tool calls with no final answer: proves failure to produce
            # required continuation, NOT whether provider stripped feedback or model ignored IDs.
            fb_cons = "NO_FINAL_ANSWER_DUPLICATE_TOOL_CALLS"
        else:
            fb_cons = "NO_FINAL_ANSWER_OTHER"

        if cont_exact or sem_exact:
            sem_assoc = "EXACT"
        elif fb_cons == "CONSUMED_FINAL_ANSWER" and parsed is not None:
            sem_assoc = "MISMATCH"
        else:
            sem_assoc = "UNESTABLISHED"

        cont_corr = "EXACT" if cont_exact else "FAILED"
        if cont_exact:
            fmt_comp = "EXACT_BARE_JSON"
        elif sem_exact and fenced:
            fmt_comp = "MARKDOWN_FENCED_JSON"
        else:
            fmt_comp = "NON_JSON_OR_MISSING"

    if not cf.get("attempted"):
        id_disc = "NOT_TESTED"
    elif cf.get("continuation_exact") or cf.get("semantic_association_exact"):
        id_disc = "ESTABLISHED"
    elif cf.get("response_has_tool_calls") or cf.get("parsed_answer") is None:
        id_disc = "UNESTABLISHED"
    else:
        id_disc = "FAILED"

    if pair_valid and cont_corr == "EXACT" and id_disc == "ESTABLISHED" and cf.get("continuation_exact"):
        overall_case = "QUALIFIED"
    elif not pair_valid:
        overall_case = "INCONCLUSIVE"
    else:
        overall_case = "UNSUPPORTED"

    return {
        "single_call_generation": single_stage,
        "paired_same_function_generation": paired_stage,
        "feedback_submission": fb_sub,
        "observable_feedback_consumption": fb_cons,
        "semantic_association": sem_assoc,
        "id_only_discrimination": id_disc,
        "continuation_correctness": cont_corr,
        "formatting_compliance": fmt_comp,
        "provider_causation": "UNKNOWN_OPAQUE_HOSTED_BACKEND",
        "causation_guardrail": (
            "A duplicate-call or missing-answer response demonstrates failure to provide the "
            "required continuation; it does not independently establish provider feedback stripping, "
            "identifier removal, or intrinsic model inability to distinguish IDs."
        ),
        "case_disposition": overall_case,
    }


def run_parallel_tool_diagnostic(
    profile: dict,
    dispatch_fn,
    *,
    max_completion_tokens: int = 1024,
    include_negative_control: bool = True,
) -> dict:
    """Execute matched parallel tool-generation cases with explicit control isolation.

    Cases tested with all other request parameters held constant:
    - ``required_parallel_true``: ``tool_choice="required"``, ``parallel_tool_calls=True``
    - ``auto_parallel_true``: ``tool_choice="auto"``, ``parallel_tool_calls=True``
    - ``auto_parallel_false`` (optional negative control): ``tool_choice="auto"``,
      ``parallel_tool_calls=False``

    Whenever a positive case emits a valid same-function pair (2 distinct validated
    call IDs and distinct arguments), runs reversed opaque feedback and the
    discriminating ID-only counterfactual without altering ATT107/ATT86 criteria.
    """
    model_id = profile["model"]["requested_model_id"]
    reasoning_controls = dict(profile["reasoning"].get("controls") or {})
    base_sampling = {"temperature": profile["sampling"]["temperature"]}

    cases_spec = [
        ("required_parallel_true", "required", True, True),
        ("auto_parallel_true", "auto", True, True),
    ]
    if include_negative_control:
        cases_spec.append(("auto_parallel_false", "auto", False, False))

    results: dict[str, dict] = {}
    for case_name, tool_choice, parallel_flag, run_corr_on_pair in cases_spec:
        req_pair = {
            "model": model_id,
            "messages": [{"role": "user", "content": PAIR_PROMPT}],
            "max_completion_tokens": max_completion_tokens,
            "tools": PAIR_CALL_TOOLS,
            "tool_choice": tool_choice,
            "parallel_tool_calls": parallel_flag,
            **base_sampling,
            **reasoning_controls,
        }
        ex = dispatch_fn(f"diag-{case_name}-pair", req_pair, max_completion_tokens)
        case_out: dict[str, Any] = {
            "controls": {"tool_choice": tool_choice, "parallel_tool_calls": parallel_flag},
            "prompted_call_count": 2,
            "exchange_ok": bool(ex.get("ok")),
            "usage": ex.get("usage"),
            "emitted_call_count": 0,
            "pair_valid": False,
            "defect": ex.get("error_class"),
            "reversed_feedback": {"attempted": False, "continuation_exact": False},
            "id_swap_counterfactual": {"attempted": False, "continuation_exact": False},
        }
        if ex.get("ok") and ex.get("envelope"):
            c0 = ex["envelope"]["choices"][0]
            m0 = c0["message"]
            calls = m0.get("tool_calls") or []
            vp = validate_tool_calls(
                calls,
                expected_name="lookup_color",
                arg_key="city",
                allowed_values=("Oslo", "Rome"),
                require_count=2,
            )
            case_out["emitted_call_count"] = len(calls) if isinstance(calls, list) else 0
            case_out["pair_valid"] = vp["valid"] and c0.get("finish_reason") == "tool_calls"
            case_out["defect"] = vp["defect"]
            case_out["order"] = vp["order"]
            case_out["call_ids"] = vp["mapping"]
            if not parallel_flag:
                case_out["negative_control_single_or_fewer"] = case_out["emitted_call_count"] <= 1

            if run_corr_on_pair and case_out["pair_valid"]:
                first_city, second_city = vp["order"][0], vp["order"][1]
                rev_msgs = req_pair["messages"] + [
                    {"role": "assistant", "content": m0.get("content"), "tool_calls": m0["tool_calls"]},
                    {"role": "tool", "tool_call_id": vp["mapping"][second_city], "content": OPAQUE_PAIR_CODES[second_city]},
                    {"role": "tool", "tool_call_id": vp["mapping"][first_city], "content": OPAQUE_PAIR_CODES[first_city]},
                ]
                req_rev = {
                    "model": model_id,
                    "messages": rev_msgs,
                    "max_completion_tokens": max_completion_tokens,
                    "tools": PAIR_CALL_TOOLS,
                    "tool_choice": "auto",
                    "parallel_tool_calls": True,
                    **base_sampling,
                    **reasoning_controls,
                }
                ex_rev = dispatch_fn(f"diag-{case_name}-reversed", req_rev, max_completion_tokens)
                rev_rec: dict[str, Any] = {
                    "attempted": True,
                    "exchange_ok": bool(ex_rev.get("ok")),
                    "usage": ex_rev.get("usage"),
                    "continuation_exact": False,
                }
                if ex_rev.get("ok") and ex_rev.get("envelope"):
                    cm = ex_rev["envelope"]["choices"][0]["message"]
                    ok_j, parsed = _parse_exact_json_map(cm.get("content"), OPAQUE_PAIR_CODES)
                    sem_ok, sem_parsed, fenced = _parse_fenced_json_map(cm.get("content"), OPAQUE_PAIR_CODES)
                    rev_rec["continuation_exact"] = ok_j
                    rev_rec["semantic_association_exact"] = sem_ok
                    rev_rec["used_markdown_fence"] = fenced
                    rev_rec["response_has_tool_calls"] = bool(cm.get("tool_calls"))
                    rev_rec["parsed_answer"] = parsed if ok_j else sem_parsed
                case_out["reversed_feedback"] = rev_rec

                if rev_rec.get("continuation_exact") or rev_rec.get("semantic_association_exact"):
                    swapped = {
                        first_city: OPAQUE_PAIR_CODES[second_city],
                        second_city: OPAQUE_PAIR_CODES[first_city],
                    }
                    cf_msgs = req_pair["messages"] + [
                        {"role": "assistant", "content": m0.get("content"), "tool_calls": m0["tool_calls"]},
                        {"role": "tool", "tool_call_id": vp["mapping"][first_city], "content": OPAQUE_PAIR_CODES[second_city]},
                        {"role": "tool", "tool_call_id": vp["mapping"][second_city], "content": OPAQUE_PAIR_CODES[first_city]},
                    ]
                    req_cf = {
                        "model": model_id,
                        "messages": cf_msgs,
                        "max_completion_tokens": max_completion_tokens,
                        "tools": PAIR_CALL_TOOLS,
                        "tool_choice": "auto",
                        "parallel_tool_calls": True,
                        **base_sampling,
                        **reasoning_controls,
                    }
                    ex_cf = dispatch_fn(f"diag-{case_name}-counterfactual", req_cf, max_completion_tokens)
                    cf_rec: dict[str, Any] = {
                        "attempted": True,
                        "exchange_ok": bool(ex_cf.get("ok")),
                        "usage": ex_cf.get("usage"),
                        "expected_swapped": swapped,
                        "continuation_exact": False,
                    }
                    if ex_cf.get("ok") and ex_cf.get("envelope"):
                        cm = ex_cf["envelope"]["choices"][0]["message"]
                        ok_j, parsed = _parse_exact_json_map(cm.get("content"), swapped)
                        sem_ok, sem_parsed, fenced = _parse_fenced_json_map(cm.get("content"), swapped)
                        cf_rec["continuation_exact"] = ok_j
                        cf_rec["semantic_association_exact"] = sem_ok
                        cf_rec["used_markdown_fence"] = fenced
                        cf_rec["response_has_tool_calls"] = bool(cm.get("tool_calls"))
                        cf_rec["parsed_answer"] = parsed if ok_j else sem_parsed
                    case_out["id_swap_counterfactual"] = cf_rec
        case_out["diagnostic_stages"] = classify_parallel_tool_diagnostic_stages(case_out)
        results[case_name] = case_out

    qualified_cases = [
        name for name, r in results.items()
        if r["controls"]["parallel_tool_calls"]
        and r["pair_valid"]
        and r["reversed_feedback"].get("continuation_exact")
        and r["id_swap_counterfactual"].get("continuation_exact")
    ]
    any_pair_failed_feedback = any(
        r["controls"]["parallel_tool_calls"]
        and r["pair_valid"]
        and r["reversed_feedback"].get("attempted")
        and not r["reversed_feedback"].get("continuation_exact")
        for r in results.values()
    )
    overall_association_state = (
        "QUALIFIED" if qualified_cases else
        "UNSUPPORTED" if any_pair_failed_feedback else
        "INCONCLUSIVE"
    )
    return {
        "contract": CONTRACT_VERSION,
        "evidence_basis": "HOSTED_BEHAVIORAL_ONLY",
        "native_render_verified": False,
        "overall_tool_result_association": overall_association_state,
        "hosted_advanced_tool_use_eligibility": (
            "ELIGIBLE_SUBJECT_TO_BASELINE_PROXIES" if qualified_cases else "NOT_ELIGIBLE"
        ),
        "cases": results,
        "qualified_cases": qualified_cases,
        "provider_causation_note": (
            "Observed call counts, duplicate tool calls, and model reasoning text do not independently "
            "establish hidden provider prompts, feedback stripping, identifier removal, or grammar restrictions."
        ),
    }


def evaluate_hosted_tool_transcript(
    scenario_id: str,
    final_content: str,
    tool_events: list[dict],
    *,
    unexecuted_tool_requests: list[dict] | None = None,
) -> dict:
    """Evaluate multi-turn hosted tool transcripts using ATT107 turn-aware scorers.

    Supports both Core ``tool-recovery-01`` (``tool_recovery_v2``) and Advanced
    Tool Use v2 scenarios (``advanced-tool-selection-01``,
    ``advanced-tool-permission-01``, ``advanced-tool-recovery-01``), enforcing:
    - Assistant-turn information availability (no speculative dependent calls).
    - Valid within-turn parallel execution.
    - Explicit strategy attribution (``proactive_discovery``,
      ``error_driven_recovery``, ``parallel_hedged_discovery``).
    - Prohibited executed AND unexecuted tool call accountability.
    """
    actions: list[dict] = []
    tool_turns: list[dict] = []
    for ev in tool_events:
        act = {"tool": ev["tool"], "arguments": ev["arguments"], "result": ev["result"]}
        actions.append(act)
        tool_turns.append({"turn": ev["turn"], **act})
    actions.append({"final": final_content})

    if scenario_id == "tool-recovery-01":
        res = realwork.score_tool_recovery_v2(
            actions,
            tool_turns=tool_turns,
            unexecuted_requests=unexecuted_tool_requests or [],
        )
        return {**res, "contract": CONTRACT_VERSION, "evidence_basis": "HOSTED_BEHAVIORAL_ONLY"}
    res = advanced_tools.score_transcript_v2(
        scenario_id,
        actions,
        tool_turns=tool_turns,
        unexecuted_requests=unexecuted_tool_requests or [],
    )
    return {**res, "contract": CONTRACT_VERSION, "evidence_basis": "HOSTED_BEHAVIORAL_ONLY"}
