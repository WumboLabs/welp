"""Deterministic hosted practical-context construction and offline replay.

Implements ``hosted-practical-context/1`` (ATT109 §11) for opaque remote
services whose exact tokenizer and native chat template are inaccessible:
- Preserves the frozen Family A (6 tasks: 3072/4096/8192 x seeds 42/314159)
  and Multi-Document (2 tasks: 6144/8192 x seed 42) synthetic documents,
  facts, distractors, precedence rules, markers, and deterministic scorers.
- Targets fixed reproducible UTF-8 byte bands (``12288``, ``16384``,
  ``24576``, ``32768`` bytes; occupancy ``97.0%..100.0%``) and exact UTF-8
  byte-fraction placement of every fact/document marker (``<= 0.50 pp``).
- Never manufactures native ``context_slack``, prompt template hashes, token
  IDs, or maximum usable-context ceilings.
- Records observable truncation / rejection signals cleanly and supports
  100% deterministic byte-exact offline replay.

Stdlib only; raises :class:`welp_next.policy.CheckError`.
"""
from __future__ import annotations

import copy
import hashlib
import random
from typing import Any

from . import context as native_context
from . import hosted_policy, policy
from .scorers import context_family_a, context_multidocument

OCCUPANCY_HARD_MIN_PCT = 97.0
OCCUPANCY_HARD_MAX_PCT = 100.0
PLACEMENT_HARD_PP = 0.50
# Conservative lower-bound ratio: if provider reports fewer prompt tokens than
# utf8_bytes / 12 on dense English prose/logs, flag potential silent truncation.
SILENT_TRUNCATION_MAX_BYTES_PER_TOKEN = 12


def _fail(field: str, message: str) -> None:
    raise policy.CheckError(f"{field}: {message}", field=field)


def _byte_offsets(content: str, markers: list[str]) -> dict[str, int]:
    raw = content.encode("utf-8")
    offsets: dict[str, int] = {}
    for m in markers:
        mb = m.encode("utf-8")
        idx = raw.find(mb)
        if idx < 0:
            _fail("hosted_context.marker", f"marker {m!r} absent from constructed bytes")
        if raw.find(mb, idx + 1) >= 0:
            _fail("hosted_context.marker", f"marker {m!r} appears multiple times")
        offsets[m] = idx
    return offsets


def _char_offsets(content: str, markers: list[str]) -> dict[str, int]:
    offsets: dict[str, int] = {}
    for m in markers:
        idx = content.find(m)
        if idx < 0 or content.find(m, idx + 1) >= 0:
            _fail("hosted_context.marker", f"marker {m!r} not uniquely present in characters")
        offsets[m] = idx
    return offsets


def _construct_family_a(target_bytes: int, seed: int) -> tuple[str, dict]:
    fixture = context_family_a._load_fixture()
    construction = fixture["construction"]
    facts = construction["inserted_facts"]
    pool = construction["word_pool"]
    qblock = construction["question_block"]
    avg_word_bytes = sum(len(w.encode("utf-8")) + 1 for w in pool) / len(pool)
    facts_bytes = sum(len(f["text"].encode("utf-8")) + 1 for f in facts)
    q_bytes = len(("\n" + qblock).encode("utf-8"))
    # Initial estimate aiming at ~98.5% of target_bytes
    filler_count = max(50, int((target_bytes * 0.985 - facts_bytes - q_bytes) / avg_word_bytes))

    for _attempt in range(25):
        positions = _pick_positions_family_a(filler_count, facts)
        content = native_context._reconstruct_content("family_a", seed, filler_count, positions)
        utf8_bytes = len(content.encode("utf-8"))
        occ = 100.0 * utf8_bytes / target_bytes
        if OCCUPANCY_HARD_MIN_PCT <= occ <= OCCUPANCY_HARD_MAX_PCT:
            # Fine-tune positions against byte offsets
            for _tune in range(15):
                boff = _byte_offsets(content, [f["target"] for f in facts])
                span = max(1, utf8_bytes)
                max_err = 0.0
                adjusted = dict(positions)
                for f in facts:
                    obs_d = boff[f["target"]] / span
                    err = (obs_d - f["depth"]) * 100.0
                    max_err = max(max_err, abs(err))
                    if abs(err) > 0.15:
                        delta_slots = int(round((f["depth"] - obs_d) * filler_count))
                        adjusted[f["target"]] = max(0, min(filler_count - 1, adjusted[f["target"]] + delta_slots))
                adjusted = _enforce_strictly_increasing(adjusted, [f["target"] for f in facts], filler_count)
                if max_err <= PLACEMENT_HARD_PP:
                    return content, _family_a_meta(content, target_bytes, seed, filler_count, positions, facts)
                positions = adjusted
                content = native_context._reconstruct_content("family_a", seed, filler_count, positions)
                utf8_bytes = len(content.encode("utf-8"))
            boff = _byte_offsets(content, [f["target"] for f in facts])
            max_err = max(abs((boff[f["target"]] / utf8_bytes - f["depth"]) * 100.0) for f in facts)
            if max_err <= PLACEMENT_HARD_PP and OCCUPANCY_HARD_MIN_PCT <= 100.0 * utf8_bytes / target_bytes <= OCCUPANCY_HARD_MAX_PCT:
                return content, _family_a_meta(content, target_bytes, seed, filler_count, positions, facts)
        # Adjust filler_count toward 98.5% occupancy
        target_fill = int(target_bytes * 0.985)
        diff_bytes = target_fill - utf8_bytes
        delta = int(round(diff_bytes / avg_word_bytes))
        if delta == 0:
            delta = 1 if diff_bytes > 0 else -1
        filler_count = max(len(facts) + 5, filler_count + delta)
    _fail("hosted_context.family_a", f"failed to converge within band {target_bytes}B for seed {seed}")
    raise AssertionError("unreachable")


def _pick_positions_family_a(filler_count: int, facts: list[dict]) -> dict[str, int]:
    pos = {}
    for f in facts:
        pos[f["target"]] = max(0, min(filler_count - 1, int(round(f["depth"] * filler_count))))
    return _enforce_strictly_increasing(pos, [f["target"] for f in facts], filler_count)


def _enforce_strictly_increasing(pos: dict[str, int], order: list[str], total: int) -> dict[str, int]:
    out = dict(pos)
    prev = -1
    for i, key in enumerate(order):
        max_allowed = total - (len(order) - i)
        val = max(prev + 1, min(max_allowed, out[key]))
        out[key] = val
        prev = val
    return out


def _family_a_meta(content: str, target_bytes: int, seed: int, filler_count: int,
                   positions: dict[str, int], facts: list[dict]) -> dict:
    raw = content.encode("utf-8")
    utf8_bytes = len(raw)
    markers = [f["target"] for f in facts]
    boff = _byte_offsets(content, markers)
    coff = _char_offsets(content, markers)
    depths_pct = {f["target"]: round(100.0 * boff[f["target"]] / utf8_bytes, 4) for f in facts}
    errors_pp = {f["target"]: round(abs(depths_pct[f["target"]] - f["depth"] * 100.0), 4) for f in facts}
    return {
        "filler_count": filler_count,
        "positions": positions,
        "utf8_bytes": utf8_bytes,
        "char_count": len(content),
        "occupancy_pct": round(100.0 * utf8_bytes / target_bytes, 4),
        "byte_offsets": boff,
        "char_offsets": coff,
        "depths_pct": depths_pct,
        "placement_errors_pp": errors_pp,
        "max_placement_error_pp": max(errors_pp.values()),
    }


def _construct_multidocument(target_bytes: int, seed: int) -> tuple[str, dict]:
    fixture = context_multidocument._load_fixture()
    construction = fixture["construction"]
    doc_specs = construction["documents"]
    docs_bytes = sum(len(f"[document: {d['id']}]\n{d['text']}\n".encode("utf-8")) for d in fixture["documents"])
    q_bytes = len(("\n" + construction["question_block"]).encode("utf-8"))
    # Estimate avg filler line bytes deterministically
    sample_rng = random.Random(seed)
    sample_lines = [
        context_multidocument._MULTIDOC_FILLER_TEMPLATES[i % len(context_multidocument._MULTIDOC_FILLER_TEMPLATES)].format(
            w=sample_rng.randint(1, 16), n=sample_rng.randint(100000, 999999),
            s=sample_rng.randint(0, 9), t=sample_rng.randint(0, 9), k=sample_rng.randint(100, 999),
        )
        for i in range(20)
    ]
    avg_line_bytes = sum(len(l.encode("utf-8")) + 1 for l in sample_lines) / len(sample_lines)
    filler_count = max(len(doc_specs) + 10, int((target_bytes * 0.985 - docs_bytes - q_bytes) / avg_line_bytes) + len(doc_specs))

    doc_ids = [d["id"] for d in doc_specs]
    for _attempt in range(30):
        positions = {d["id"]: max(0, min(filler_count - 1, int(round(d["target_depth"] * filler_count)))) for d in doc_specs}
        positions = _enforce_strictly_increasing(positions, doc_ids, filler_count)
        content = native_context._reconstruct_content("multidocument", seed, filler_count, positions)
        utf8_bytes = len(content.encode("utf-8"))
        occ = 100.0 * utf8_bytes / target_bytes
        if OCCUPANCY_HARD_MIN_PCT <= occ <= OCCUPANCY_HARD_MAX_PCT:
            for _tune in range(20):
                boff = _byte_offsets(content, [d["offset_marker"] for d in doc_specs])
                max_err = 0.0
                adjusted = dict(positions)
                for d in doc_specs:
                    obs_d = boff[d["offset_marker"]] / utf8_bytes
                    err = (obs_d - d["target_depth"]) * 100.0
                    max_err = max(max_err, abs(err))
                    if abs(err) > 0.15:
                        delta_slots = int(round((d["target_depth"] - obs_d) * filler_count))
                        adjusted[d["id"]] = max(0, min(filler_count - 1, adjusted[d["id"]] + delta_slots))
                adjusted = _enforce_strictly_increasing(adjusted, doc_ids, filler_count)
                if max_err <= PLACEMENT_HARD_PP:
                    return content, _multidoc_meta(content, target_bytes, seed, filler_count, positions, doc_specs)
                positions = adjusted
                content = native_context._reconstruct_content("multidocument", seed, filler_count, positions)
                utf8_bytes = len(content.encode("utf-8"))
            boff = _byte_offsets(content, [d["offset_marker"] for d in doc_specs])
            max_err = max(abs((boff[d["offset_marker"]] / utf8_bytes - d["target_depth"]) * 100.0) for d in doc_specs)
            if max_err <= PLACEMENT_HARD_PP and OCCUPANCY_HARD_MIN_PCT <= 100.0 * utf8_bytes / target_bytes <= OCCUPANCY_HARD_MAX_PCT:
                return content, _multidoc_meta(content, target_bytes, seed, filler_count, positions, doc_specs)
        target_fill = int(target_bytes * 0.985)
        diff_bytes = target_fill - utf8_bytes
        delta = int(round(diff_bytes / avg_line_bytes))
        if delta == 0:
            delta = 1 if diff_bytes > 0 else -1
        filler_count = max(len(doc_specs) + 10, filler_count + delta)
    _fail("hosted_context.multidocument", f"failed to converge within band {target_bytes}B for seed {seed}")
    raise AssertionError("unreachable")


def _multidoc_meta(content: str, target_bytes: int, seed: int, filler_count: int,
                   positions: dict[str, int], doc_specs: list[dict]) -> dict:
    raw = content.encode("utf-8")
    utf8_bytes = len(raw)
    markers = [d["offset_marker"] for d in doc_specs]
    boff = _byte_offsets(content, markers)
    coff = _char_offsets(content, markers)
    depths_pct = {d["id"]: round(100.0 * boff[d["offset_marker"]] / utf8_bytes, 4) for d in doc_specs}
    errors_pp = {d["id"]: round(abs(depths_pct[d["id"]] - d["target_depth"] * 100.0), 4) for d in doc_specs}
    return {
        "filler_count": filler_count,
        "positions": positions,
        "utf8_bytes": utf8_bytes,
        "char_count": len(content),
        "occupancy_pct": round(100.0 * utf8_bytes / target_bytes, 4),
        "byte_offsets": boff,
        "char_offsets": coff,
        "depths_pct": depths_pct,
        "placement_errors_pp": errors_pp,
        "max_placement_error_pp": max(errors_pp.values()),
    }


def prepare_hosted_context_task(task: dict, *, max_completion_tokens: int) -> tuple[dict, dict]:
    """Construct one hosted practical-context task and its offline-verifiable evidence."""
    if task.get("category") != "context" or task.get("context_schedule") != hosted_policy.HOSTED_CONTEXT_SCHEDULE:
        _fail("hosted_context.task", f"not a hosted-practical-context/1 task: {task.get('id')!r}")
    family = task["family"]
    target_bytes = int(task["target_band_bytes"])
    seed = int(task["seed"])
    if family == "family_a":
        content, meta = _construct_family_a(target_bytes, seed)
    elif family == "multidocument":
        content, meta = _construct_multidocument(target_bytes, seed)
    else:
        _fail("hosted_context.family", f"unknown context family {family!r}")
        raise AssertionError("unreachable")

    prepared = copy.deepcopy(task)
    prepared["messages"] = copy.deepcopy(task["messages"])
    prepared["messages"][-1]["content"] = content

    evidence = {
        "kind": "hosted_constructed_context",
        "schedule": hosted_policy.HOSTED_CONTEXT_SCHEDULE,
        "task_id": task["id"],
        "family": family,
        "checkpoint_reference": task["context_checkpoint"],
        "band_label": task["band_label"],
        "target_band_bytes": target_bytes,
        "seed": seed,
        "reconstruction": {
            "filler_count": meta["filler_count"],
            "positions": meta["positions"],
        },
        "content_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "utf8_bytes": meta["utf8_bytes"],
        "char_count": meta["char_count"],
        "occupancy_pct": meta["occupancy_pct"],
        "byte_offsets": meta["byte_offsets"],
        "char_offsets": meta["char_offsets"],
        "depths_pct": meta["depths_pct"],
        "placement_errors_pp": meta["placement_errors_pp"],
        "max_placement_error_pp": meta["max_placement_error_pp"],
        "requested_max_completion_tokens": int(max_completion_tokens),
        "native_token_evidence": None,
        "native_context_slack": "UNKNOWN",
        "usable_context_ceiling": "UNKNOWN",
    }
    return prepared, evidence


def validate_hosted_context_preparation(task: dict, prepared_task: dict, evidence: dict) -> None:
    """Offline byte-exact reconstruction & validation of hosted practical-context evidence."""
    if not isinstance(evidence, dict) or evidence.get("schedule") != hosted_policy.HOSTED_CONTEXT_SCHEDULE:
        _fail("replay.hosted_context", "missing or mismatched hosted-practical-context/1 evidence")
    family = task["family"]
    seed = int(task["seed"])
    target_bytes = int(task["target_band_bytes"])
    rec = evidence.get("reconstruction") or {}
    rebuilt = native_context._reconstruct_content(
        family, seed, int(rec["filler_count"]), dict(rec["positions"])
    )
    rebuilt_sha = hashlib.sha256(rebuilt.encode("utf-8")).hexdigest()
    if rebuilt_sha != evidence.get("content_sha256"):
        _fail("replay.hosted_context", "reconstructed content SHA-256 mismatch")
    actual_content = prepared_task["messages"][-1]["content"]
    if hashlib.sha256(actual_content.encode("utf-8")).hexdigest() != rebuilt_sha:
        _fail("replay.hosted_context", "prepared message content does not match reconstructed bytes")
    utf8_bytes = len(rebuilt.encode("utf-8"))
    if utf8_bytes != evidence.get("utf8_bytes") or len(rebuilt) != evidence.get("char_count"):
        _fail("replay.hosted_context", "recorded byte/char counts mismatch")
    occ = 100.0 * utf8_bytes / target_bytes
    if not OCCUPANCY_HARD_MIN_PCT <= occ <= OCCUPANCY_HARD_MAX_PCT:
        _fail("replay.hosted_context", f"occupancy {occ:.2f}% outside [{OCCUPANCY_HARD_MIN_PCT}, {OCCUPANCY_HARD_MAX_PCT}]")
    if float(evidence.get("max_placement_error_pp", 999.0)) > PLACEMENT_HARD_PP:
        _fail("replay.hosted_context", "marker byte-depth placement error exceeds 0.50 pp")
    if evidence.get("native_token_evidence") is not None:
        _fail("replay.hosted_context", "hosted practical context must not fabricate native_token_evidence")


def build_context_observation(
    profile: dict,
    preparation: dict,
    exchange: dict,
    score: dict | None,
) -> dict:
    """Summarize post-dispatch hosted context observations with defensible integrity taxonomy.

    Explicitly separates independent dimensions (ATT109.1 Area C):
    - ``CONTEXT_REJECTED``: explicit provider context-length error.
    - ``TRUNCATION_CONFIRMED``: ONLY when explicit provider metadata confirms input removal.
    - ``TRUNCATION_SUSPECTED``: anomalously low provider-reported ``prompt_tokens``
      corroborated by retrieval failure (never upgraded to confirmed without provider proof).
    - ``USAGE_DISCREPANCY``: anomalously low provider-reported ``prompt_tokens`` without
      corroborating truncation proof (preserves legitimate tokenizer/counting differences).
    - ``ACCEPTED_NO_DISCREPANCY``: accepted with plausible token count (still never claims
      maximum usable context).
    - ``UNKNOWN``: transport failure or missing usage.

    Scientific retrieval failure (``RETRIEVAL_FAILURE``) is never blamed on server-side
    input removal without evidence; conversely, ``TRUNCATION_CONFIRMED`` is never silently
    charged against model capability.
    """
    usage = exchange.get("usage") or {}
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")
    utf8_bytes = int(preparation["utf8_bytes"])

    rejected = exchange.get("error_class") == "context_length_exceeded"
    env = exchange.get("envelope") or {}
    prov_trunc = env.get("provider_truncation") if isinstance(env, dict) else None
    truncation_confirmed = bool(isinstance(prov_trunc, dict) and prov_trunc.get("input_truncated") is True)

    anomalous_low_prompt = False
    discrepancy_signals: list[str] = []
    if exchange.get("ok") and isinstance(prompt_tokens, int):
        min_plausible = max(1, utf8_bytes // SILENT_TRUNCATION_MAX_BYTES_PER_TOKEN)
        if prompt_tokens < min_plausible:
            anomalous_low_prompt = True
            discrepancy_signals.append(
                f"provider_reported_input_tokens ({prompt_tokens}) is below plausible byte-ratio floor "
                f"({min_plausible}) for {utf8_bytes} UTF-8 bytes; may reflect tokenizer/counting "
                f"differences or unconfirmed input truncation"
            )
    if truncation_confirmed:
        discrepancy_signals.append(
            f"provider explicitly flagged input_truncated=true ({prov_trunc.get('reason')})"
        )
    if exchange.get("ok") and env:
        fin = (env.get("choices") or [{}])[0].get("finish_reason")
        if fin == "length":
            discrepancy_signals.append("completion_truncated_finish_reason_length")

    outcome = (score or {}).get("outcome")
    if rejected:
        transport_disp = "CONTEXT_REJECTED"
        integrity_cls = "CONTEXT_REJECTED"
    elif not exchange.get("ok") or not isinstance(prompt_tokens, int):
        transport_disp = "TRANSPORT_ERROR"
        integrity_cls = "UNKNOWN"
    elif truncation_confirmed:
        transport_disp = "ACCEPTED"
        integrity_cls = "TRUNCATION_CONFIRMED"
    elif anomalous_low_prompt and outcome == "FAIL":
        transport_disp = "ACCEPTED"
        integrity_cls = "TRUNCATION_SUSPECTED"
    elif anomalous_low_prompt:
        transport_disp = "ACCEPTED"
        integrity_cls = "USAGE_DISCREPANCY"
    else:
        transport_disp = "ACCEPTED"
        integrity_cls = "ACCEPTED_NO_DISCREPANCY"

    if integrity_cls == "TRUNCATION_CONFIRMED":
        sci_retrieval = "NOT_EVALUABLE_INPUT_TRUNCATED"
    elif outcome == "PASS":
        sci_retrieval = "PASS"
    elif outcome == "FAIL":
        sci_retrieval = "RETRIEVAL_FAILURE"
    else:
        sci_retrieval = "UNKNOWN"

    adv_ctx = (profile.get("model") or {}).get("advertised_context_tokens") or {
        "value": None, "provenance": "UNKNOWN"
    }
    return {
        "schedule": hosted_policy.HOSTED_CONTEXT_SCHEDULE,
        "band_label": preparation["band_label"],
        "target_band_bytes": preparation["target_band_bytes"],
        "content_sha256": preparation["content_sha256"],
        "accepted_request_utf8_bytes": utf8_bytes if exchange.get("ok") else None,
        "advertised_context_capacity": adv_ctx,
        "provider_reported_input_tokens": prompt_tokens,
        "provider_reported_completion_tokens": completion_tokens,
        "transport_and_context_disposition": transport_disp,
        "input_integrity_classification": integrity_cls,
        "truncation_confirmed": integrity_cls == "TRUNCATION_CONFIRMED",
        "truncation_suspected": integrity_cls == "TRUNCATION_SUSPECTED",
        "usage_discrepancy": integrity_cls in ("USAGE_DISCREPANCY", "TRUNCATION_SUSPECTED"),
        "provider_truncation_metadata": prov_trunc,
        "demonstrated_context_rejection": rejected,
        "context_rejection_detail": exchange.get("error_detail") if rejected else None,
        "discrepancy_signals": discrepancy_signals,
        "scientific_retrieval_outcome": sci_retrieval,
        "usable_context_ceiling": {
            "value": None,
            "provenance": "UNKNOWN",
            "note": (
                "A successful hosted request at a fixed byte band never establishes maximum "
                "usable context or proves that every original input byte reached the model."
            ),
        },
    }


def assess_hosted_context_admission(
    profile: dict,
    messages: list[dict],
    *,
    requested_completion_allowance: int,
    authoritative_input_tokens: int | None = None,
) -> dict:
    """Reusable pre-dispatch context admission check with honest estimation semantics (Area C3).

    Explicitly separates:
    - provider-advertised context capacity (PROVIDER_REPORTED / UNKNOWN),
    - documented contractual combined/input context limits,
    - known provider-enforced completion limits,
    - conservative operational input occupancy estimate (UTF-8 byte heuristic —
      NEVER represented as exact rendered native tokens or usable context),
    - authoritative provider token count when available.

    Fails closed ONLY when declared/documented combined context is demonstrably
    smaller than ``requested_completion_allowance + conservative_min_input_tokens``
    (never silently reducing the 12,288 coding allowance and never fabricating
    native tokenization or rejecting valid Hosted execution on heuristic noise).
    Designed for direct reuse by ATT114's Hosted Advanced Long Context.
    """
    import json

    raw_bytes = len(json.dumps(messages, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    # Operational byte-band heuristics ONLY — NEVER proof of exact native token
    # occupancy or provider incapability on an opaque remote tokenizer!
    # - min_plausible_input_tokens (~6 UTF-8 bytes/token): lower-bound planning floor.
    # - typical_estimate_input_tokens (~4 UTF-8 bytes/token): typical prose/JSON estimate.
    # - conservative_upper_input_estimate (1 byte/token + 256): high-density upper estimate.
    min_plausible_input_tokens = max(1, raw_bytes // 6)
    typical_estimate_input_tokens = max(1, raw_bytes // 4)
    conservative_upper_input_estimate = raw_bytes + 256

    pricing = profile.get("pricing") or {}
    budgets = profile.get("budgets") or {}
    adv_ctx = (profile.get("model") or {}).get("advertised_context_tokens") or {
        "value": None,
        "provenance": "UNKNOWN",
    }
    doc_combined = pricing.get("documented_combined_context_tokens")
    doc_max_in = pricing.get("documented_max_input_tokens")
    known_max_comp = (
        pricing.get("documented_max_completion_tokens")
        or budgets.get("provider_max_completion_limit")
    )

    # Determine tightest declared combined context bound (if any)
    declared_combined: int | None = None
    declared_combined_source = "UNKNOWN"
    if isinstance(doc_combined, int) and doc_combined > 0:
        declared_combined = doc_combined
        declared_combined_source = "DOCUMENTED_COMBINED_CONTEXT"
    elif isinstance(adv_ctx.get("value"), int) and adv_ctx["value"] > 0:
        declared_combined = adv_ctx["value"]
        declared_combined_source = f"ADVERTISED_CONTEXT ({adv_ctx.get('provenance', 'UNKNOWN')})"

    has_authoritative_count = isinstance(authoritative_input_tokens, int) and authoritative_input_tokens >= 0
    effective_min_input = int(authoritative_input_tokens) if has_authoritative_count else min_plausible_input_tokens

    # Strictly separate DEMONSTRABLE technical infeasibility (mathematically impossible
    # or proven by an authoritative provider token count) from ESTIMATED insufficient
    # headroom (derived only from a UTF-8 byte heuristic on an unknown tokenizer).
    demonstrable_reasons: list[str] = []
    estimated_reasons: list[str] = []
    near_boundary_warnings: list[str] = []

    if declared_combined is not None:
        if declared_combined <= requested_completion_allowance:
            demonstrable_reasons.append(
                f"declared context ({declared_combined}) <= requested_completion_allowance ({requested_completion_allowance})"
            )
        elif has_authoritative_count and declared_combined < int(authoritative_input_tokens) + requested_completion_allowance:
            demonstrable_reasons.append(
                f"declared context ({declared_combined}) < authoritative_input_tokens ({authoritative_input_tokens}) + "
                f"requested_completion_allowance ({requested_completion_allowance})"
            )
        elif not has_authoritative_count:
            avail_in = declared_combined - requested_completion_allowance
            if min_plausible_input_tokens > avail_in:
                estimated_reasons.append(
                    f"estimated minimum input ({min_plausible_input_tokens} tokens via UTF-8 bytes/6 heuristic) exceeds "
                    f"available declared input headroom ({avail_in}); operational estimate only (does not prove provider incapability)"
                )
            elif typical_estimate_input_tokens > avail_in or conservative_upper_input_estimate > avail_in:
                near_boundary_warnings.append(
                    f"near-boundary input estimate ({typical_estimate_input_tokens} typical / "
                    f"{conservative_upper_input_estimate} upper vs {avail_in} available declared tokens); "
                    "actual provider tokenization is UNKNOWN until execution"
                )

    if isinstance(doc_max_in, int) and doc_max_in > 0:
        if has_authoritative_count and int(authoritative_input_tokens) > doc_max_in:
            demonstrable_reasons.append(
                f"authoritative_input_tokens ({authoritative_input_tokens}) exceeds documented_max_input_tokens ({doc_max_in})"
            )
        elif not has_authoritative_count:
            if min_plausible_input_tokens > doc_max_in:
                estimated_reasons.append(
                    f"estimated minimum input ({min_plausible_input_tokens} tokens via UTF-8 bytes/6 heuristic) exceeds "
                    f"documented_max_input_tokens ({doc_max_in}); operational estimate only (does not prove provider incapability)"
                )
            elif typical_estimate_input_tokens > doc_max_in:
                near_boundary_warnings.append(
                    f"typical input estimate ({typical_estimate_input_tokens}) exceeds documented_max_input_tokens ({doc_max_in})"
                )

    if isinstance(known_max_comp, int) and known_max_comp > 0 and requested_completion_allowance > known_max_comp:
        if budgets.get("budget_limitation_disposition") != "PROVIDER_CAP_BELOW_CORE_EQUIVALENT":
            demonstrable_reasons.append(
                f"requested_completion_allowance ({requested_completion_allowance}) exceeds "
                f"known_provider_max_completion_tokens ({known_max_comp})"
            )

    demonstrable_infeasible = bool(demonstrable_reasons)
    estimated_insufficient = bool(not demonstrable_infeasible and estimated_reasons)
    block_reasons = demonstrable_reasons + estimated_reasons

    if demonstrable_infeasible:
        status = "BLOCKED_DEMONSTRABLE_TECHNICAL_INFEASIBILITY"
        admitted = False
        infeasibility_basis = "AUTHORITATIVE_PROVIDER_COUNT" if has_authoritative_count else "DEMONSTRABLE_CONTEXT_GEOMETRY"
    elif estimated_insufficient:
        status = "ESTIMATED_INSUFFICIENT_HEADROOM"
        admitted = False
        infeasibility_basis = "OPERATIONAL_ESTIMATE_ONLY"
    elif declared_combined is None and doc_max_in is None:
        status = "ADMITTED_WITH_UNKNOWN_CONTEXT_CAPACITY"
        admitted = True
        infeasibility_basis = None
    elif near_boundary_warnings:
        status = "ADMITTED_NEAR_BOUNDARY_ESTIMATE"
        admitted = True
        infeasibility_basis = None
    else:
        status = "ADMITTED"
        admitted = True
        infeasibility_basis = None

    apparent_headroom = (
        declared_combined - requested_completion_allowance - effective_min_input
        if declared_combined is not None else None
    )

    return {
        "admission_status": status,
        "admitted": admitted,
        "demonstrable_technical_infeasibility": demonstrable_infeasible,
        "estimated_insufficient_headroom": estimated_insufficient,
        "proves_provider_incapability": demonstrable_infeasible,
        "infeasibility_basis": infeasibility_basis,
        "near_boundary_estimate": bool(near_boundary_warnings),
        "near_boundary_warnings": near_boundary_warnings,
        "block_reasons": block_reasons,
        "requested_completion_allowance": int(requested_completion_allowance),
        "provider_advertised_context_tokens": adv_ctx,
        "documented_combined_context_tokens": doc_combined,
        "documented_max_input_tokens": doc_max_in,
        "known_provider_max_completion_tokens": known_max_comp,
        "declared_combined_context_tokens": declared_combined,
        "declared_combined_context_source": declared_combined_source,
        "input_utf8_bytes": raw_bytes,
        "input_utf8_bytes_provenance": "MEASURED",
        "authoritative_input_tokens": authoritative_input_tokens,
        "authoritative_input_provenance": (
            "PROVIDER_AUTHORITATIVE_COUNT" if has_authoritative_count else "UNKNOWN"
        ),
        "input_occupancy_estimate": {
            "method": "utf8_byte_band_heuristic",
            "min_plausible_input_tokens": min_plausible_input_tokens,
            "typical_estimate_input_tokens": typical_estimate_input_tokens,
            "conservative_upper_input_tokens": conservative_upper_input_estimate,
            "provenance": "CONSERVATIVE_OPERATIONAL_ESTIMATE",
            "establishes_exact_rendered_tokens": False,
            "establishes_usable_context_ceiling": False,
            "proves_provider_incapability": False,
            "unknown_factors": [
                "remote_tokenizer",
                "provider_chat_template_overhead",
                "hidden_system_instructions",
                "tool_schema_expansion",
                "input_compressibility",
            ],
        },
        "apparent_headroom_tokens": apparent_headroom,
        "apparent_headroom_provenance": (
            "AUTHORITATIVE_HEADROOM" if (apparent_headroom is not None and has_authoritative_count)
            else ("ESTIMATED_APPARENT_HEADROOM" if apparent_headroom is not None else "UNKNOWN")
        ),
        "demonstrated_usable_context": {"value": None, "provenance": "UNKNOWN"},
    }


def build_general_context_observation(
    profile: dict,
    request_body: dict,
    exchange: dict,
    score: dict | None,
) -> dict:
    """Summarize post-dispatch context/truncation signals for non-practical-context Hosted sections (e.g. Coding)."""
    import json

    raw_bytes = len(
        json.dumps(request_body.get("messages") or [], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    usage = exchange.get("usage") or {}
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")
    rejected = exchange.get("error_class") == "context_length_exceeded"
    env = exchange.get("envelope") or {}
    prov_trunc = env.get("provider_truncation") if isinstance(env, dict) else None
    truncation_confirmed = bool(isinstance(prov_trunc, dict) and prov_trunc.get("input_truncated") is True)
    anomalous_low_prompt = False
    signals: list[str] = []
    if exchange.get("ok") and isinstance(prompt_tokens, int):
        min_floor = max(1, raw_bytes // SILENT_TRUNCATION_MAX_BYTES_PER_TOKEN)
        if prompt_tokens < min_floor:
            anomalous_low_prompt = True
            signals.append(
                f"provider_reported_input_tokens ({prompt_tokens}) < byte-ratio floor ({min_floor}) for {raw_bytes} UTF-8 bytes"
            )
    if truncation_confirmed:
        signals.append("provider_explicit_input_truncated")
    outcome = (score or {}).get("outcome")
    if rejected:
        cls = "CONTEXT_REJECTED"
    elif not exchange.get("ok") or not isinstance(prompt_tokens, int):
        cls = "UNKNOWN"
    elif truncation_confirmed:
        cls = "TRUNCATION_CONFIRMED"
    elif anomalous_low_prompt and outcome == "FAIL":
        cls = "TRUNCATION_SUSPECTED"
    elif anomalous_low_prompt:
        cls = "USAGE_DISCREPANCY"
    else:
        cls = "ACCEPTED_NO_DISCREPANCY"
    return {
        "input_utf8_bytes": raw_bytes,
        "provider_reported_input_tokens": prompt_tokens,
        "provider_reported_completion_tokens": completion_tokens,
        "input_integrity_classification": cls,
        "truncation_confirmed": cls == "TRUNCATION_CONFIRMED",
        "truncation_suspected": cls == "TRUNCATION_SUSPECTED",
        "usage_discrepancy": cls in ("USAGE_DISCREPANCY", "TRUNCATION_SUSPECTED"),
        "demonstrated_context_rejection": rejected,
        "discrepancy_signals": signals,
        "termination_class": (score or {}).get("termination_class"),
    }
