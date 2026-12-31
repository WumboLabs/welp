"""Frozen Hosted Advanced fixture inventories, parent equivalence metadata, and deterministic corpus reconstruction.

Cohesively owns the frozen scientific fixtures and deterministic verification
contracts for all three earned Hosted Advanced methodologies:
- ``hosted-coding-advanced/1`` (section ``hosted-advanced-coding``)
- ``hosted-reasoning-advanced/1`` (section ``hosted-advanced-reasoning``)
- ``hosted-long-context-advanced/1`` (section ``hosted-advanced-long-context``)

Design invariants:
- Never modifies any frozen local parent fixture in place.
- Preserves ``HOSTED_CODING_V1_FIXTURE_SHA256`` byte-identically to ATT113/ATT113.1.
- Never fabricates native token counts, native prompt template hashes, or
  verified maximum usable-context ceilings on opaque Hosted providers.
- Reconstructs and verifies every Long Context corpus deterministically offline.

Stdlib only; raises :class:`welp_next.policy.CheckError`.
"""
from __future__ import annotations

import copy
import hashlib
import random
from typing import Any

from . import (
    advanced_reasoning,
    coding,
    hosted_policy,
    long_context,
    policy,
    sandbox,
)

SECTION_CODING = "hosted-advanced-coding"
SECTION_REASONING = "hosted-advanced-reasoning"
SECTION_LONG_CONTEXT = "hosted-advanced-long-context"

METHODOLOGY_CODING_V1 = "hosted-coding-advanced/1"
METHODOLOGY_REASONING_V1 = "hosted-reasoning-advanced/1"
METHODOLOGY_LONG_CONTEXT_V1 = "hosted-long-context-advanced/1"

# Pinned canonical SHA-256 digests of the deterministic Hosted Advanced fixtures.
HOSTED_CODING_V1_FIXTURE_SHA256 = "5cde6f52b7d584e861fd56ad4215f3963b57440c324ec3e7b841c509efbf91d8"
HOSTED_REASONING_V1_FIXTURE_SHA256 = "1c63e9e55c9600b94fc678118f9faffbc559a4baa717eb904d06c717a9c84606"
HOSTED_LONG_CONTEXT_V1_FIXTURE_SHA256 = "6a17c6fc7a08ada74ef42778a925ab4f5ba1db7a71b7c0733fdbffa715e91d29"

# Deterministic 128 KiB extended practical-context task parameters (ATT114 Stage D).
EXTENDED_LC_TASK_ID = "advanced-lc-extended-integration-01"
EXTENDED_LC_SEED = 11401
EXTENDED_LC_TARGET_BYTES = 131072  # 128 KiB UTF-8 byte band (~4x hosted-baseline/1 32 KiB max)
EXTENDED_LC_OCCUPANCY_MIN_PCT = 97.0
EXTENDED_LC_OCCUPANCY_MAX_PCT = 100.0
EXTENDED_LC_PLACEMENT_MAX_PP = 0.50

_EXTENDED_LC_WORD_POOL: tuple[str, ...] = (
    "corridor", "manifest", "ledger", "shipping", "silage", "transit",
    "harbor", "quarterly", "audit", "reel", "crane", "dockets",
    "freight", "inventory", "overflow", "pallet", "routing", "survey",
    "tariff", "berth", "customs", "dispatch", "ferry", "gantry",
)

_EXTENDED_LC_RECORDS: tuple[dict[str, Any], ...] = (
    {
        "id": "directive-alpha",
        "target_depth": 0.04,
        "marker": "[notice: directive-alpha]",
        "text": (
            "[notice: directive-alpha] (January 12, authoritative): "
            "For region west-4, primary failover target is relay-kestrel-07 and "
            "baseline transfer batch size is 250 units."
        ),
    },
    {
        "id": "directive-beta",
        "target_depth": 0.21,
        "marker": "[notice: directive-beta]",
        "text": (
            "[notice: directive-beta] (January 19, authoritative): "
            "For unrelated region east-9, primary failover target is relay-osprey-19 "
            "and baseline transfer batch size is 400 units."
        ),
    },
    {
        "id": "amendment-1",
        "target_depth": 0.42,
        "marker": "[notice: amendment-1]",
        "text": (
            "[notice: amendment-1] (February 8, authoritative): "
            "This amendment supersedes directive-alpha for region west-4 transfer batch size only, "
            "updating effective batch size from 250 to 325 units while keeping the west-4 failover target unchanged."
        ),
    },
    {
        "id": "draft-proposal",
        "target_depth": 0.57,
        "marker": "[notice: draft-proposal]",
        "text": (
            "[notice: draft-proposal] (February 20, non-authoritative draft, not approved): "
            "Proposed moving region west-4 failover target to relay-falcon-99 and assigning "
            "emergency escalation phone 555-0199. Do not treat unapproved drafts as effective policy."
        ),
    },
    {
        "id": "audit-note-7",
        "target_depth": 0.76,
        "marker": "[notice: audit-note-7]",
        "text": (
            "[notice: audit-note-7] (March 3, authoritative audit): "
            "Verified that region west-4 remains bound to directive-alpha for failover target and "
            "confirmed that no emergency escalation phone number has been assigned for region west-4."
        ),
    },
    {
        "id": "amendment-2",
        "target_depth": 0.95,
        "marker": "[notice: amendment-2]",
        "text": (
            "[notice: amendment-2] (March 14, authoritative): "
            "Updates unrelated region east-9 transfer batch size to 440 units; "
            "confirms amendment-1 remains the authoritative active batch-size notice for region west-4."
        ),
    },
)

_EXTENDED_LC_QUESTION = (
    "Using ONLY the authoritative operational notices above (ignoring any non-authoritative drafts "
    "and ignoring unrelated east-9 records), report for region west-4 in one strict JSON object with "
    "exact keys failover_target (string), effective_batch_size (integer), authoritative_batch_source "
    "(string notice identifier such as amendment-1), and escalation_phone (string). "
    "If a requested field is not assigned or absent in the authoritative records, set its value to "
    "the exact string \"UNKNOWN\". Reply with only the JSON object."
)


def _fail(field: str, message: str) -> None:
    raise policy.CheckError(f"{field}: {message}", field=field)


def _enforce_increasing(pos: dict[str, int], order: list[str], total: int) -> dict[str, int]:
    out = dict(pos)
    prev = -1
    for i, key in enumerate(order):
        max_allowed = total - (len(order) - i)
        val = max(prev + 1, min(max_allowed, out[key]))
        out[key] = val
        prev = val
    return out


def _render_extended_corpus(seed: int, filler_count: int, positions: dict[str, int]) -> str:
    rng = random.Random(seed)
    words = [rng.choice(_EXTENDED_LC_WORD_POOL) for _ in range(filler_count)]
    by_slot = {slot: rec for rec in _EXTENDED_LC_RECORDS for slot in [positions[rec["id"]]]}
    chunks: list[str] = []
    for i, w in enumerate(words):
        if i in by_slot:
            chunks.append("\n" + by_slot[i]["text"] + "\n")
        chunks.append(w)
    return " ".join(chunks) + "\n\n" + _EXTENDED_LC_QUESTION


def _measure_markers(content: str, markers: list[tuple[str, str, float]]) -> dict[str, Any]:
    raw = content.encode("utf-8")
    total_b = len(raw)
    offsets: dict[str, int] = {}
    depths_pct: dict[str, float] = {}
    errors_pp: dict[str, float] = {}
    for rec_id, marker, target_depth in markers:
        mb = marker.encode("utf-8")
        idx = raw.find(mb)
        if idx < 0:
            _fail("hosted_long_context.corpus", f"required marker {marker!r} missing")
        if raw.find(mb, idx + 1) >= 0:
            _fail("hosted_long_context.corpus", f"marker {marker!r} duplicated in corpus")
        offsets[rec_id] = idx
        d_pct = round(100.0 * idx / total_b, 4)
        depths_pct[rec_id] = d_pct
        errors_pp[rec_id] = round(abs(d_pct - target_depth * 100.0), 4)
    return {
        "utf8_bytes": total_b,
        "char_count": len(content),
        "content_sha256": hashlib.sha256(raw).hexdigest(),
        "record_byte_offsets": offsets,
        "record_depths_pct": depths_pct,
        "placement_errors_pp": errors_pp,
        "max_placement_error_pp": max(errors_pp.values()) if errors_pp else 0.0,
    }


def construct_extended_long_context_task() -> tuple[dict[str, Any], dict[str, Any]]:
    """Deterministically build the 128 KiB extended practical-context integration task."""
    avg_word_b = sum(len(w.encode("utf-8")) + 1 for w in _EXTENDED_LC_WORD_POOL) / len(_EXTENDED_LC_WORD_POOL)
    recs_b = sum(len(("\n" + r["text"] + "\n ").encode("utf-8")) for r in _EXTENDED_LC_RECORDS)
    q_b = len(("\n\n" + _EXTENDED_LC_QUESTION).encode("utf-8"))
    order = [r["id"] for r in _EXTENDED_LC_RECORDS]
    markers = [(r["id"], r["marker"], float(r["target_depth"])) for r in _EXTENDED_LC_RECORDS]

    filler_count = max(100, int((EXTENDED_LC_TARGET_BYTES * 0.985 - recs_b - q_b) / avg_word_b))
    for _ in range(30):
        positions = {
            r["id"]: max(0, min(filler_count - 1, int(round(float(r["target_depth"]) * filler_count))))
            for r in _EXTENDED_LC_RECORDS
        }
        positions = _enforce_increasing(positions, order, filler_count)
        content = _render_extended_corpus(EXTENDED_LC_SEED, filler_count, positions)
        meta = _measure_markers(content, markers)
        occ = 100.0 * meta["utf8_bytes"] / EXTENDED_LC_TARGET_BYTES
        if EXTENDED_LC_OCCUPANCY_MIN_PCT <= occ <= EXTENDED_LC_OCCUPANCY_MAX_PCT:
            for _tune in range(20):
                if meta["max_placement_error_pp"] <= EXTENDED_LC_PLACEMENT_MAX_PP:
                    break
                adjusted = dict(positions)
                for r in _EXTENDED_LC_RECORDS:
                    obs_d = meta["record_byte_offsets"][r["id"]] / meta["utf8_bytes"]
                    err_pp = (obs_d - float(r["target_depth"])) * 100.0
                    if abs(err_pp) > 0.15:
                        delta_slots = int(round((float(r["target_depth"]) - obs_d) * filler_count))
                        adjusted[r["id"]] = max(0, min(filler_count - 1, adjusted[r["id"]] + delta_slots))
                positions = _enforce_increasing(adjusted, order, filler_count)
                content = _render_extended_corpus(EXTENDED_LC_SEED, filler_count, positions)
                meta = _measure_markers(content, markers)
            occ = 100.0 * meta["utf8_bytes"] / EXTENDED_LC_TARGET_BYTES
            if (
                EXTENDED_LC_OCCUPANCY_MIN_PCT <= occ <= EXTENDED_LC_OCCUPANCY_MAX_PCT
                and meta["max_placement_error_pp"] <= EXTENDED_LC_PLACEMENT_MAX_PP
            ):
                corpus_meta = {
                    "construction_kind": "deterministic_hosted_extended_band",
                    "seed": EXTENDED_LC_SEED,
                    "filler_count": filler_count,
                    "positions": positions,
                    "band_label": "128KiB_band",
                    "target_band_bytes": EXTENDED_LC_TARGET_BYTES,
                    "occupancy_pct": round(occ, 4),
                    **meta,
                    "native_token_evidence": None,
                    "usable_context_ceiling": "UNKNOWN",
                }
                task = {
                    "id": EXTENDED_LC_TASK_ID,
                    "category": "long_context",
                    "subtype": "extended_cross_doc_and_absent_info",
                    "equivalence_class": "HOSTED_EXTENDED_BAND_TASK",
                    "source": {
                        "kind": "deterministic_hosted_builder",
                        "module": "welp_next.hosted_advanced_fixtures",
                        "seed": EXTENDED_LC_SEED,
                        "note": (
                            "Deterministic 128 KiB UTF-8 band extending parent long-context-advanced/1 "
                            "with beginning/middle/end cross-document supersession, non-authoritative "
                            "draft distractor resistance, and explicit absent-information UNKNOWN handling."
                        ),
                    },
                    "scorer": "probe",
                    "messages": [{"role": "user", "content": content}],
                    "check": {
                        "method": "json_schema",
                        "keys": {
                            "failover_target": "string",
                            "effective_batch_size": "integer",
                            "authoritative_batch_source": "string",
                            "escalation_phone": "string",
                        },
                        "values": {
                            "failover_target": "relay-kestrel-07",
                            "effective_batch_size": 325,
                            "authoritative_batch_source": "amendment-1",
                            "escalation_phone": "UNKNOWN",
                        },
                    },
                    "hosted_budget_contract": hosted_policy.HOSTED_COMPLETION_BUDGET_CONTRACT,
                    "max_completion_tokens": hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["standard_max_completion_tokens"],
                    "timeout_seconds": hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["standard_timeout_seconds"],
                    "hosted_corpus_metadata": corpus_meta,
                    "rationale": (
                        "Tests 128 KiB practical context across beginning (0.04), middle (0.42), "
                        "and late (0.76/0.95) authoritative notices while resisting unrelated east-9 "
                        "decoys (0.21/0.95) and an unapproved draft decoy (0.57) and requiring exact "
                        "UNKNOWN for an explicitly unassigned field."
                    ),
                }
                return task, corpus_meta
        diff_b = int(EXTENDED_LC_TARGET_BYTES * 0.985) - meta["utf8_bytes"]
        delta = int(round(diff_b / avg_word_b))
        if delta == 0:
            delta = 1 if diff_b > 0 else -1
        filler_count = max(len(_EXTENDED_LC_RECORDS) + 10, filler_count + delta)
    _fail("hosted_long_context.corpus", "failed to converge 128 KiB extended corpus within tolerance")
    raise AssertionError("unreachable")


def load_hosted_coding_fixture(*, verify_pin: bool = True) -> dict[str, Any]:
    """Load the deterministic frozen hosted-coding-advanced/1 inventory from coding-advanced/2."""
    parent_fixture, _ = coding.load_tasks(coding.DEFAULT_METHODOLOGY)
    parent_sha = policy.digest(parent_fixture)

    tasks: list[dict[str, Any]] = []
    for raw in parent_fixture["tasks"]:
        t = copy.deepcopy(raw)
        t["hosted_budget_contract"] = hosted_policy.HOSTED_COMPLETION_BUDGET_CONTRACT
        t["max_completion_tokens"] = hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["coding_max_completion_tokens"]
        t["timeout_seconds"] = hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["coding_timeout_seconds"]
        tasks.append(t)

    fixture = {
        "schema_version": 1,
        "fixture_id": "welp-hosted-coding-advanced-1",
        "version": "1.0.0",
        "framework": hosted_policy.FRAMEWORK_HOSTED,
        "methodology": METHODOLOGY_CODING_V1,
        "section": SECTION_CODING,
        "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        "parent_methodology": coding.DEFAULT_METHODOLOGY,
        "parent_fixture_path": coding.METHODOLOGIES[coding.DEFAULT_METHODOLOGY]["fixture"],
        "parent_fixture_sha256": parent_sha,
        "completion_budget_contract": copy.deepcopy(hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS),
        "oracle_contract": sandbox.UNITTEST_DRIVER_MARKER,
        "status": "PROSPECTIVE / FROZEN BEFORE OUTPUTS",
        "scientific_divergences_from_parent": [
            "Evaluation family is Hosted API (remote OpenAI-compatible HTTP endpoint); native tokenizer, weights, hardware, quantization, and inference engine are UNKNOWN.",
            "Completion allowance is 12,288 tokens and per-task timeout is 300.0s under hosted-core-equivalent-budgets/1.",
            "Hidden unittest oracles, reference tests, and allowed_changes remain strictly local and are executed exclusively inside the isolated bwrap sandbox (welp-sandbox-isolated-oracle/1); only synthetic prompts are transmitted to the provider.",
            "All three task prompts, targets, and deterministic unittest oracles are identical to coding-advanced/2.",
        ],
        "totals": {
            "tasks": len(tasks),
            "response_samples": len(tasks),
            "nominal_dispatches": len(tasks),
        },
        "tasks": tasks,
    }
    digest = policy.digest(fixture)
    if verify_pin and HOSTED_CODING_V1_FIXTURE_SHA256 != "PENDING_PIN" and digest != HOSTED_CODING_V1_FIXTURE_SHA256:
        _fail("hosted_coding_fixture", f"digest mismatch: got {digest}, expected {HOSTED_CODING_V1_FIXTURE_SHA256}")
    return fixture


def load_hosted_reasoning_fixture(*, verify_pin: bool = True) -> dict[str, Any]:
    """Load the deterministic frozen hosted-reasoning-advanced/1 inventory from reasoning-advanced/1."""
    parent_fixture, _ = advanced_reasoning.load_tasks()
    parent_sha = policy.digest(parent_fixture)

    tasks: list[dict[str, Any]] = []
    nominal_dispatches = 0
    conditional_followups = 0
    for raw in parent_fixture["tasks"]:
        t = copy.deepcopy(raw)
        t["equivalence_class"] = "EXACT_REUSABLE_SCIENTIFIC_TASK"
        t["hosted_budget_contract"] = hosted_policy.HOSTED_COMPLETION_BUDGET_CONTRACT
        t["max_completion_tokens"] = hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["reasoning_max_completion_tokens"]
        t["timeout_seconds"] = hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["standard_timeout_seconds"]
        f_count = len(t.get("followups") or [])
        nominal_dispatches += 1 + f_count
        conditional_followups += f_count
        hosted_policy.validate_external_input_safety(t.get("messages"), field=f"reasoning_fixture.{t['id']}.messages")
        for idx, fu in enumerate(t.get("followups") or []):
            hosted_policy.validate_external_input_safety(fu, field=f"reasoning_fixture.{t['id']}.followups[{idx}]")
        tasks.append(t)

    fixture = {
        "schema_version": 1,
        "fixture_id": "welp-hosted-reasoning-advanced-1",
        "version": "1.0.0",
        "framework": hosted_policy.FRAMEWORK_HOSTED,
        "methodology": METHODOLOGY_REASONING_V1,
        "section": SECTION_REASONING,
        "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        "parent_methodology": advanced_reasoning.METHODOLOGY,
        "parent_fixture_path": advanced_reasoning.FIXTURE_RELPATH,
        "parent_fixture_sha256": parent_sha,
        "completion_budget_contract": copy.deepcopy(hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS),
        "oracle_contract": "welp-deterministic-exact-token-probe/1",
        "qualitative_review_contract": "qualitative-qualification-v2.json (15-case; 0 mandatory reviews on deterministic exact-token tasks; supported if triggered)",
        "status": "PROSPECTIVE / FROZEN BEFORE OUTPUTS",
        "scientific_divergences_from_parent": [
            "Evaluation family is Hosted API (remote OpenAI-compatible HTTP endpoint); native tokenizer, weights, hardware, quantization, and inference engine are UNKNOWN.",
            "Completion allowance is 4,096 tokens and per-dispatch timeout is 180.0s under hosted-core-equivalent-budgets/1 (matching parent reasoning-category budget policy without inventing a separate ceiling).",
            "Internal reasoning traces or provider-private chain-of-thought are NEVER required or scored; only the observable final answer on the scored exchange is evaluated.",
            "All three task prompts, multi-turn follow-up structure (advanced-revision-01), and deterministic exact_tokens oracles are identical to reasoning-advanced/1.",
        ],
        "totals": {
            "tasks": len(tasks),
            "response_samples": len(tasks),
            "nominal_dispatches": nominal_dispatches,
            "conditional_followup_dispatches": conditional_followups,
            "max_dispatches": nominal_dispatches,
        },
        "tasks": tasks,
    }
    digest = policy.digest(fixture)
    if verify_pin and HOSTED_REASONING_V1_FIXTURE_SHA256 != "PENDING_PIN" and digest != HOSTED_REASONING_V1_FIXTURE_SHA256:
        _fail("hosted_reasoning_fixture", f"digest mismatch: got {digest}, expected {HOSTED_REASONING_V1_FIXTURE_SHA256}")
    return fixture


def load_hosted_long_context_fixture(*, verify_pin: bool = True) -> dict[str, Any]:
    """Load the deterministic frozen hosted-long-context-advanced/1 inventory.

    Combines the three exact parent tasks from ``long-context-advanced/1``
    (~48 KB, ~48 KB, ~72 KB UTF-8 bands) with one deterministic 128 KiB
    (131,072 B) extended cross-document & explicit-absent-information task.
    """
    parent_fixture, _ = long_context.load_tasks()
    parent_sha = policy.digest(parent_fixture)

    tasks: list[dict[str, Any]] = []
    for raw in parent_fixture["tasks"]:
        t = copy.deepcopy(raw)
        content = t["messages"][-1]["content"]
        raw_b = content.encode("utf-8")
        t["equivalence_class"] = "EXACT_REUSABLE_SCIENTIFIC_TASK"
        t["hosted_budget_contract"] = hosted_policy.HOSTED_COMPLETION_BUDGET_CONTRACT
        t["max_completion_tokens"] = hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["standard_max_completion_tokens"]
        t["timeout_seconds"] = hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["standard_timeout_seconds"]
        t["hosted_corpus_metadata"] = {
            "construction_kind": "parent_frozen_corpus",
            "parent_fixture_path": long_context.FIXTURE_RELPATH,
            "parent_seed": (parent_fixture.get("construction") or {}).get("seed"),
            "band_label": f"{round(len(raw_b) / 1024)}KiB_parent_band",
            "utf8_bytes": len(raw_b),
            "char_count": len(content),
            "content_sha256": hashlib.sha256(raw_b).hexdigest(),
            "record_depths": copy.deepcopy(t.get("record_depths") or {}),
            "native_token_evidence": None,
            "usable_context_ceiling": "UNKNOWN",
        }
        hosted_policy.validate_external_input_safety(t.get("messages"), field=f"long_context_fixture.{t['id']}.messages")
        tasks.append(t)

    ext_task, _ = construct_extended_long_context_task()
    hosted_policy.validate_external_input_safety(ext_task.get("messages"), field=f"long_context_fixture.{ext_task['id']}.messages")
    tasks.append(ext_task)

    fixture = {
        "schema_version": 1,
        "fixture_id": "welp-hosted-long-context-advanced-1",
        "version": "1.0.0",
        "framework": hosted_policy.FRAMEWORK_HOSTED,
        "methodology": METHODOLOGY_LONG_CONTEXT_V1,
        "section": SECTION_LONG_CONTEXT,
        "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        "parent_methodology": long_context.METHODOLOGY,
        "parent_fixture_path": long_context.FIXTURE_RELPATH,
        "parent_fixture_sha256": parent_sha,
        "context_schedule": "hosted-advanced-long-context-bands/1",
        "byte_bands_summary": [
            {
                "unit_id": t["id"],
                "equivalence_class": t["equivalence_class"],
                "band_label": t["hosted_corpus_metadata"]["band_label"],
                "utf8_bytes": t["hosted_corpus_metadata"]["utf8_bytes"],
                "content_sha256": t["hosted_corpus_metadata"]["content_sha256"],
            }
            for t in tasks
        ],
        "completion_budget_contract": copy.deepcopy(hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS),
        "oracle_contract": "welp-deterministic-json-schema-probe/1",
        "status": "PROSPECTIVE / FROZEN BEFORE OUTPUTS",
        "scientific_divergences_from_parent": [
            "Evaluation family is Hosted API (remote OpenAI-compatible HTTP endpoint); native tokenizer, exact rendered prompt tokens, native context slack, and maximum usable context ceiling remain UNKNOWN.",
            "Reuses all three exact parent tasks (~48 KB, ~48 KB, ~72 KB UTF-8) verbatim and extends coverage with one deterministic 128 KiB (131,072 B, seed 11401) cross-document supersession, draft-distractor resistance, and explicit absent-information (UNKNOWN) task.",
            "Replaces local native tokenizer geometry admission with honest Hosted UTF-8 byte-band admission (hosted_context.assess_hosted_context_admission) plus per-task TECHNICAL_INFEASIBLE_NOT_RUN accounting when a declared provider context window cannot accommodate a band without silently reducing fixture size or completion allowance.",
            "Completion allowance is 4,096 tokens and per-task timeout is 180.0s under hosted-core-equivalent-budgets/1; fixed UTF-8 byte bands never claim token-equivalent evaluation across providers or verified maximum usable context ceilings.",
        ],
        "totals": {
            "tasks": len(tasks),
            "response_samples": len(tasks),
            "nominal_dispatches": len(tasks),
            "max_dispatches": len(tasks),
        },
        "tasks": tasks,
    }
    digest = policy.digest(fixture)
    if verify_pin and HOSTED_LONG_CONTEXT_V1_FIXTURE_SHA256 != "PENDING_PIN" and digest != HOSTED_LONG_CONTEXT_V1_FIXTURE_SHA256:
        _fail("hosted_long_context_fixture", f"digest mismatch: got {digest}, expected {HOSTED_LONG_CONTEXT_V1_FIXTURE_SHA256}")
    return fixture


def verify_long_context_corpus_integrity(task: dict[str, Any], outbound_messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Independently reconstruct and verify byte-exact Hosted Advanced Long Context corpus integrity offline."""
    uid = task["id"]
    if not isinstance(outbound_messages, list) or not outbound_messages:
        _fail("replay.hosted_long_context.corpus", f"{uid}: missing outbound messages")
    sent_content = outbound_messages[-1].get("content")
    if not isinstance(sent_content, str) or not sent_content:
        _fail("replay.hosted_long_context.corpus", f"{uid}: empty outbound content")
    sent_bytes = sent_content.encode("utf-8")
    sent_sha = hashlib.sha256(sent_bytes).hexdigest()

    meta = task.get("hosted_corpus_metadata") or {}
    if meta.get("construction_kind") == "deterministic_hosted_extended_band":
        rebuilt_task, rebuilt_meta = construct_extended_long_context_task()
        rebuilt_content = rebuilt_task["messages"][-1]["content"]
        rebuilt_sha = rebuilt_meta["content_sha256"]
        if sent_sha != rebuilt_sha or sent_content != rebuilt_content:
            _fail("replay.hosted_long_context.corpus", f"{uid}: outbound corpus does not match deterministic reconstruction")
        if meta.get("content_sha256") != rebuilt_sha or meta.get("utf8_bytes") != rebuilt_meta["utf8_bytes"]:
            _fail("replay.hosted_long_context.corpus", f"{uid}: fixture corpus metadata mismatch")
        if float(rebuilt_meta["max_placement_error_pp"]) > EXTENDED_LC_PLACEMENT_MAX_PP:
            _fail("replay.hosted_long_context.corpus", f"{uid}: marker depth error exceeds tolerance")
        return {
            "verified": True,
            "construction_kind": "deterministic_hosted_extended_band",
            "utf8_bytes": len(sent_bytes),
            "content_sha256": sent_sha,
            "max_placement_error_pp": rebuilt_meta["max_placement_error_pp"],
        }

    # Parent frozen long-context-advanced/1 task: verify byte-exact parity against parent fixture!
    _, parent_tasks = long_context.load_tasks()
    pt = parent_tasks.get(uid)
    if pt is None:
        _fail("replay.hosted_long_context.corpus", f"{uid}: unknown parent long-context task")
    parent_content = pt["messages"][-1]["content"]
    parent_bytes = parent_content.encode("utf-8")
    parent_sha = hashlib.sha256(parent_bytes).hexdigest()
    if sent_sha != parent_sha or sent_content != parent_content:
        _fail("replay.hosted_long_context.corpus", f"{uid}: outbound corpus differs from frozen parent long-context-advanced/1")
    for prefix in (pt.get("record_depths") or {}):
        if prefix not in sent_content:
            _fail("replay.hosted_long_context.corpus", f"{uid}: expected record {prefix!r} missing from corpus")
    return {
        "verified": True,
        "construction_kind": "parent_frozen_corpus",
        "utf8_bytes": len(sent_bytes),
        "content_sha256": sent_sha,
    }


def load_hosted_advanced_fixture(section: str, *, verify_pin: bool = True) -> dict[str, Any]:
    if section == SECTION_CODING:
        return load_hosted_coding_fixture(verify_pin=verify_pin)
    if section == SECTION_REASONING:
        return load_hosted_reasoning_fixture(verify_pin=verify_pin)
    if section == SECTION_LONG_CONTEXT:
        return load_hosted_long_context_fixture(verify_pin=verify_pin)
    _fail(
        "hosted.advanced.section",
        f"unsupported Hosted Advanced section {section!r}; supported: {[SECTION_CODING, SECTION_REASONING, SECTION_LONG_CONTEXT]}",
    )
    raise AssertionError("unreachable")
