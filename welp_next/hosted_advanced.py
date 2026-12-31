"""Shared Hosted Advanced lifecycle, historical baseline advancement, deployment continuity, and all three earned Hosted Advanced sections.

Implements:
- Historical & prospective Hosted baseline advancement gate
  (``welp.hosted-advancement-gate/1``) independently recomputing
  ``hosted-advancement-witness/1`` from replayed baseline evidence without
  mutating sealed historical campaigns or forcing baseline reruns.
- Five-class provider & deployment continuity assessment
  (``VERIFIED_REVISION_CONTINUITY``, ``OBSERVED_INTERFACE_CONTINUITY``,
  ``MATERIAL_CONFIGURATION_DIFFERENCE``, ``CONFIRMED_REVISION_DRIFT``,
  ``UNRESOLVED_IDENTITY``) plus mid-section identity-drift halting.
- Shared Hosted Advanced planning (single-section and consolidated multi-section
  suite), contractual pre-dispatch financial enforcement, crash recovery
  (including multi-turn turn boundaries), reconciliation, execution, blinded
  15-case v2 qualitative review support, sealing, and 100% offline replay with
  explicit acceptance-grade replay assurance.
- Three frozen earned Hosted Advanced methodologies:
  1. ``hosted-coding-advanced/1`` (``hosted-advanced-coding``) — isolated
     ``bwrap`` ``welp-sandbox-isolated-oracle/1`` execution.
  2. ``hosted-reasoning-advanced/1`` (``hosted-advanced-reasoning``) — exact
     ``reasoning-advanced/1`` tasks with multi-turn follow-up threading and
     deterministic exact-token oracles (no ``bwrap`` required; CoT never scored).
  3. ``hosted-long-context-advanced/1`` (``hosted-advanced-long-context``) —
     three parent ``long-context-advanced/1`` bands plus deterministic 128 KiB
     extended integration band, honest ``TECHNICAL_INFEASIBLE_NOT_RUN`` partial
     coverage when a provider's declared context cannot fit larger bands, and
     offline corpus reconstruction (no ``bwrap`` required).

Stdlib only; raises :class:`welp_next.policy.CheckError`.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from . import (
    baseline,
    hosted_advanced_fixtures,
    hosted_budget,
    hosted_context,
    hosted_policy,
    hosted_publication,
    hosted_runner,
    hosted_transport,
    policy,
    review,
    sandbox,
    store,
)

SECTION_CODING = hosted_advanced_fixtures.SECTION_CODING
SECTION_REASONING = hosted_advanced_fixtures.SECTION_REASONING
SECTION_LONG_CONTEXT = hosted_advanced_fixtures.SECTION_LONG_CONTEXT

HOSTED_ADVANCED_SECTION_ORDER: tuple[str, ...] = (
    SECTION_CODING,
    SECTION_REASONING,
    SECTION_LONG_CONTEXT,
)

METHODOLOGY_CODING_V1 = hosted_advanced_fixtures.METHODOLOGY_CODING_V1
METHODOLOGY_REASONING_V1 = hosted_advanced_fixtures.METHODOLOGY_REASONING_V1
METHODOLOGY_LONG_CONTEXT_V1 = hosted_advanced_fixtures.METHODOLOGY_LONG_CONTEXT_V1

GATE_SCHEMA = "welp.hosted-advancement-gate/1"
SECTION_SUMMARY_SCHEMA = "welp.hosted-advanced-summary/1"
SECTION_MANIFEST_SCHEMA = "welp.hosted-section-manifest/1"

HOSTED_CODING_V1_FIXTURE_SHA256 = hosted_advanced_fixtures.HOSTED_CODING_V1_FIXTURE_SHA256
HOSTED_REASONING_V1_FIXTURE_SHA256 = hosted_advanced_fixtures.HOSTED_REASONING_V1_FIXTURE_SHA256
HOSTED_LONG_CONTEXT_V1_FIXTURE_SHA256 = hosted_advanced_fixtures.HOSTED_LONG_CONTEXT_V1_FIXTURE_SHA256

CONTINUITY_CLASSES = (
    "VERIFIED_REVISION_CONTINUITY",
    "OBSERVED_INTERFACE_CONTINUITY",
    "MATERIAL_CONFIGURATION_DIFFERENCE",
    "CONFIRMED_REVISION_DRIFT",
    "UNRESOLVED_IDENTITY",
)
ADMISSIBLE_CONTINUITY_CLASSES = (
    "VERIFIED_REVISION_CONTINUITY",
    "OBSERVED_INTERFACE_CONTINUITY",
)

# Section-specific mandatory acceptance-grade replay assurances (ATT114 Stage A2).
REQUIRED_REPLAY_ASSURANCE_BY_SECTION: dict[str, str] = {
    SECTION_CODING: "INDEPENDENT_SANDBOX_ORACLE_EXECUTED",
    SECTION_REASONING: "INDEPENDENT_DETERMINISTIC_SCORER_EXECUTED",
    SECTION_LONG_CONTEXT: "INDEPENDENT_CORPUS_AND_ORACLE_RECONSTRUCTED",
}

# Section registry for all supported Hosted Advanced methodologies.
HOSTED_ADVANCED_SECTIONS: dict[str, dict[str, Any]] = {
    SECTION_CODING: {
        "methodology": METHODOLOGY_CODING_V1,
        "witness_route": "coding",
        "budget_category": "coding",
        "exchange_kind": "advanced_coding",
        "default_max_completion_tokens": hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["coding_max_completion_tokens"],
        "default_timeout_seconds": hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["coding_timeout_seconds"],
        "requires_sandbox": True,
        "supports_multi_turn": False,
        "supports_partial_context_infeasibility": False,
        "requires_qualitative_review": False,
        "required_replay_assurance": REQUIRED_REPLAY_ASSURANCE_BY_SECTION[SECTION_CODING],
    },
    SECTION_REASONING: {
        "methodology": METHODOLOGY_REASONING_V1,
        "witness_route": "reasoning",
        "budget_category": "reasoning",
        "exchange_kind": "advanced_reasoning",
        "default_max_completion_tokens": hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["reasoning_max_completion_tokens"],
        "default_timeout_seconds": hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["standard_timeout_seconds"],
        "requires_sandbox": False,
        "supports_multi_turn": True,
        "supports_partial_context_infeasibility": False,
        "requires_qualitative_review": False,
        "required_replay_assurance": REQUIRED_REPLAY_ASSURANCE_BY_SECTION[SECTION_REASONING],
    },
    SECTION_LONG_CONTEXT: {
        "methodology": METHODOLOGY_LONG_CONTEXT_V1,
        "witness_route": "long-context",
        "budget_category": "long_context",
        "exchange_kind": "advanced_long_context",
        "default_max_completion_tokens": hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["standard_max_completion_tokens"],
        "default_timeout_seconds": hosted_policy.HOSTED_CORE_EQUIVALENT_BUDGETS["standard_timeout_seconds"],
        "requires_sandbox": False,
        "supports_multi_turn": False,
        "supports_partial_context_infeasibility": True,
        "requires_qualitative_review": False,
        "required_replay_assurance": REQUIRED_REPLAY_ASSURANCE_BY_SECTION[SECTION_LONG_CONTEXT],
    },
}


def _fail(field: str, message: str) -> None:
    raise policy.CheckError(f"{field}: {message}", field=field)


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _section_dir(campaign_root: Path, section: str) -> Path:
    return Path(campaign_root) / "sections" / section


def _write_json_atomic(path: Path, payload: Any, *, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp-{os.getpid()}")
    tmp.write_text(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    try:
        os.chmod(tmp, mode)
    except OSError:
        pass
    os.replace(tmp, path)


def _write_bytes_atomic(path: Path, data: bytes, *, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp-{os.getpid()}")
    tmp.write_bytes(data)
    try:
        os.chmod(tmp, mode)
    except OSError:
        pass
    os.replace(tmp, path)


def load_hosted_coding_fixture(*, verify_pin: bool = True) -> dict[str, Any]:
    return hosted_advanced_fixtures.load_hosted_coding_fixture(verify_pin=verify_pin)


def load_hosted_reasoning_fixture(*, verify_pin: bool = True) -> dict[str, Any]:
    return hosted_advanced_fixtures.load_hosted_reasoning_fixture(verify_pin=verify_pin)


def load_hosted_long_context_fixture(*, verify_pin: bool = True) -> dict[str, Any]:
    return hosted_advanced_fixtures.load_hosted_long_context_fixture(verify_pin=verify_pin)


def load_hosted_advanced_fixture(section: str, *, verify_pin: bool = True) -> dict[str, Any]:
    if section not in HOSTED_ADVANCED_SECTIONS:
        _fail(
            "hosted.advanced.section",
            f"unsupported Hosted Advanced section {section!r}; supported: {list(HOSTED_ADVANCED_SECTION_ORDER)}",
        )
    return hosted_advanced_fixtures.load_hosted_advanced_fixture(section, verify_pin=verify_pin)


def require_acceptance_grade_replay(val: dict[str, Any], section: str) -> None:
    """Enforce mandatory section-specific acceptance-grade replay assurance (ATT114 Stage A2).

    Refuses diagnostic/reduced-assurance replays (such as
    ``MANIFEST_AND_STORED_SCORER_ONLY`` or ``execute_oracle=False``) from
    entering scientific acceptance, disclosure preparation/validation, public
    export, combined export, or derivative verification.
    """
    expected = REQUIRED_REPLAY_ASSURANCE_BY_SECTION.get(section)
    if expected is None:
        _fail("hosted.advanced.replay_assurance", f"unsupported section {section!r}")
    if not isinstance(val, dict) or val.get("verified") is not True:
        _fail("hosted.advanced.replay_assurance", f"{section} replay did not pass verification")
    actual = val.get("replay_assurance")
    if actual != expected or val.get("acceptance_grade_replay") is not True:
        _fail(
            "hosted.advanced.replay_assurance",
            f"{section} requires acceptance-grade replay assurance {expected!r} "
            f"(got {actual!r}, acceptance_grade_replay={val.get('acceptance_grade_replay')!r}); "
            "reduced/diagnostic manifest-only replay cannot support acceptance, disclosure, or publication",
        )
    if section == SECTION_CODING and val.get("oracle_independently_executed") is not True:
        _fail(
            "hosted.advanced.replay_assurance",
            "hosted-advanced-coding requires oracle_independently_executed=true via isolated bwrap",
        )


def _task_budget_for_section(profile: dict[str, Any], section: str) -> tuple[int, float]:
    spec = HOSTED_ADVANCED_SECTIONS[section]
    b = profile["budgets"]
    by_cat = (b.get("by_category") or {}).get(spec["budget_category"]) or {}
    max_tok = int(by_cat.get("max_completion_tokens", b.get("max_completion_tokens", spec["default_max_completion_tokens"])))
    timeout_s = float(by_cat.get("timeout_seconds", b.get("timeout_seconds", spec["default_timeout_seconds"])))
    return max_tok, timeout_s


def assess_deployment_continuity(
    source_profile: dict[str, Any],
    source_observed_identity: dict[str, Any] | None,
    prospective_profile: dict[str, Any],
    prospective_observed_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify provider & deployment continuity between historical Hosted baseline and prospective section."""
    sp = source_profile
    pp = prospective_profile
    s_obs = source_observed_identity or {}
    p_obs = prospective_observed_identity or {}

    differences: list[str] = []
    legitimate_section_deltas: list[str] = []
    warnings: list[str] = []

    if sp.get("campaign_id") != pp.get("campaign_id"):
        legitimate_section_deltas.append("campaign_id")
    if sp.get("profile_id") != pp.get("profile_id"):
        legitimate_section_deltas.append("profile_id")
    if sp.get("pricing") != pp.get("pricing"):
        legitimate_section_deltas.append("pricing_schedule")
    if sp.get("authorization") != pp.get("authorization"):
        legitimate_section_deltas.append("financial_authorization")
    if sp.get("budgets") != pp.get("budgets"):
        legitimate_section_deltas.append("section_budgets")
    if sp.get("credentials") != pp.get("credentials"):
        legitimate_section_deltas.append("credential_reference")

    if sp["provider"]["id"] != pp["provider"]["id"]:
        differences.append(f"provider.id mismatch: source={sp['provider']['id']!r} != prospective={pp['provider']['id']!r}")
    if sp["provider"]["endpoint_origin"] != pp["provider"]["endpoint_origin"]:
        differences.append(
            f"endpoint_origin mismatch: source={sp['provider']['endpoint_origin']!r} != prospective={pp['provider']['endpoint_origin']!r}"
        )
    if sp["provider"]["protocol"] != pp["provider"]["protocol"]:
        differences.append(f"protocol mismatch: source={sp['provider']['protocol']!r} != prospective={pp['provider']['protocol']!r}")
    if sp["model"]["requested_model_id"] != pp["model"]["requested_model_id"]:
        differences.append(
            f"requested_model_id mismatch: source={sp['model']['requested_model_id']!r} != prospective={pp['model']['requested_model_id']!r}"
        )
    if sp["model"]["model_key"] != pp["model"]["model_key"]:
        differences.append(
            f"model_key mismatch: source={sp['model']['model_key']!r} != prospective={pp['model']['model_key']!r}"
        )

    obs_was_provided = prospective_observed_identity is not None
    if obs_was_provided:
        raw_p_ret = p_obs.get("returned_model")
        if not isinstance(raw_p_ret, str) or not raw_p_ret.strip():
            differences.append("observed returned_model is missing or malformed")
        else:
            exp_model = pp["model"].get("expected_returned_model_id") or pp["model"]["requested_model_id"]
            if exp_model and raw_p_ret != exp_model:
                differences.append(
                    f"observed returned_model {raw_p_ret!r} disagrees with requested/expected model {exp_model!r}"
                )

    if differences:
        return {
            "classification": "UNRESOLVED_IDENTITY",
            "admissible": False,
            "requires_uncertainty_disclosure": True,
            "differences": differences,
            "legitimate_section_deltas": legitimate_section_deltas,
            "warnings": warnings,
            "source_identity": {
                "provider_id": sp["provider"]["id"],
                "endpoint_origin": sp["provider"]["endpoint_origin"],
                "requested_model_id": sp["model"]["requested_model_id"],
                "returned_model": s_obs.get("returned_model"),
                "exposed_revision": s_obs.get("exposed_revision"),
                "system_fingerprint": s_obs.get("system_fingerprint"),
            },
            "prospective_identity": {
                "provider_id": pp["provider"]["id"],
                "endpoint_origin": pp["provider"]["endpoint_origin"],
                "requested_model_id": pp["model"]["requested_model_id"],
                "returned_model": p_obs.get("returned_model"),
                "exposed_revision": p_obs.get("exposed_revision"),
                "system_fingerprint": p_obs.get("system_fingerprint"),
            },
            "reason": "Provider, endpoint origin, protocol, or model identity is unresolved or mismatched.",
        }

    s_ret = s_obs.get("returned_model") or sp["model"].get("expected_returned_model_id")
    p_ret = p_obs.get("returned_model") or pp["model"].get("expected_returned_model_id")
    s_rev = s_obs.get("exposed_revision") or (sp["model"].get("exposed_revision") or {}).get("value")
    p_rev = p_obs.get("exposed_revision") or (pp["model"].get("exposed_revision") or {}).get("value")
    s_fp = s_obs.get("system_fingerprint") or (sp["model"].get("backend_fingerprint") or {}).get("value")
    p_fp = p_obs.get("system_fingerprint") or (pp["model"].get("backend_fingerprint") or {}).get("value")

    drift_reasons: list[str] = []
    if s_ret and p_ret and s_ret != p_ret:
        drift_reasons.append(f"returned_model drifted: source={s_ret!r} != prospective={p_ret!r}")
    if s_rev and p_rev and s_rev != p_rev:
        drift_reasons.append(f"exposed_revision drifted: source={s_rev!r} != prospective={p_rev!r}")
    if drift_reasons:
        return {
            "classification": "CONFIRMED_REVISION_DRIFT",
            "admissible": False,
            "requires_uncertainty_disclosure": True,
            "differences": drift_reasons,
            "legitimate_section_deltas": legitimate_section_deltas,
            "warnings": warnings,
            "source_identity": {
                "provider_id": sp["provider"]["id"],
                "endpoint_origin": sp["provider"]["endpoint_origin"],
                "requested_model_id": sp["model"]["requested_model_id"],
                "returned_model": s_ret,
                "exposed_revision": s_rev,
                "system_fingerprint": s_fp,
            },
            "prospective_identity": {
                "provider_id": pp["provider"]["id"],
                "endpoint_origin": pp["provider"]["endpoint_origin"],
                "requested_model_id": pp["model"]["requested_model_id"],
                "returned_model": p_ret,
                "exposed_revision": p_rev,
                "system_fingerprint": p_fp,
            },
            "reason": "Demonstrably different returned model or exposed model revision detected; automatic advancement blocked.",
        }

    cfg_diffs: list[str] = []
    if sp["reasoning"].get("arm") != pp["reasoning"].get("arm"):
        cfg_diffs.append(f"reasoning.arm mismatch: source={sp['reasoning'].get('arm')!r} != prospective={pp['reasoning'].get('arm')!r}")
    if (sp["reasoning"].get("controls") or {}) != (pp["reasoning"].get("controls") or {}):
        cfg_diffs.append(
            f"reasoning.controls mismatch: source={sp['reasoning'].get('controls')!r} != prospective={pp['reasoning'].get('controls')!r}"
        )
    if float(sp["sampling"]["temperature"]) != float(pp["sampling"]["temperature"]):
        cfg_diffs.append(
            f"sampling.temperature mismatch: source={sp['sampling']['temperature']} != prospective={pp['sampling']['temperature']}"
        )
    if float(sp["sampling"]["top_p"]) != float(pp["sampling"]["top_p"]):
        cfg_diffs.append(
            f"sampling.top_p mismatch: source={sp['sampling']['top_p']} != prospective={pp['sampling']['top_p']}"
        )
    if sp["sampling"].get("seed") != pp["sampling"].get("seed"):
        cfg_diffs.append(
            f"sampling.seed mismatch: source={sp['sampling'].get('seed')!r} != prospective={pp['sampling'].get('seed')!r}"
        )
    if sp.get("system_prompt") != pp.get("system_prompt"):
        cfg_diffs.append("system_prompt differs between source baseline and prospective profile")
    s_so = (sp.get("structured_output") or {}).get("response_format_mode")
    p_so = (pp.get("structured_output") or {}).get("response_format_mode")
    if s_so and p_so and s_so != p_so:
        cfg_diffs.append(f"structured_output.response_format_mode mismatch: source={s_so!r} != prospective={p_so!r}")
    if cfg_diffs:
        return {
            "classification": "MATERIAL_CONFIGURATION_DIFFERENCE",
            "admissible": False,
            "requires_uncertainty_disclosure": True,
            "differences": cfg_diffs,
            "legitimate_section_deltas": legitimate_section_deltas,
            "warnings": warnings,
            "source_identity": {
                "provider_id": sp["provider"]["id"],
                "endpoint_origin": sp["provider"]["endpoint_origin"],
                "requested_model_id": sp["model"]["requested_model_id"],
                "returned_model": s_ret,
                "exposed_revision": s_rev,
                "system_fingerprint": s_fp,
            },
            "prospective_identity": {
                "provider_id": pp["provider"]["id"],
                "endpoint_origin": pp["provider"]["endpoint_origin"],
                "requested_model_id": pp["model"]["requested_model_id"],
                "returned_model": p_ret,
                "exposed_revision": p_rev,
                "system_fingerprint": p_fp,
            },
            "reason": "Material reasoning, sampling, system-prompt, or response-format controls differ from the accepted baseline.",
        }

    if s_fp and p_fp and s_fp != p_fp:
        warnings.append(
            f"Opaque system_fingerprint differed (source={s_fp!r}, prospective={p_fp!r}); "
            "fingerprint semantics are provider-defined and do not independently establish immutable weight equality or confirmed revision drift."
        )

    rev_visibility_note = "BOTH_OPAQUE"
    if s_rev and p_rev and s_rev == p_rev:
        cls = "VERIFIED_REVISION_CONTINUITY"
        uncertain = False
        rev_visibility_note = "MATCHING_IMMUTABLE_REVISION"
        reason = (
            f"Provider exposed matching immutable revision {s_rev!r} alongside compatible "
            "endpoint, model identifier, reasoning, and sampling controls."
        )
    elif s_rev and not p_rev:
        cls = "OBSERVED_INTERFACE_CONTINUITY"
        uncertain = True
        rev_visibility_note = "PREVIOUSLY_EXPOSED_REVISION_DISAPPEARED" if obs_was_provided else "PROSPECTIVE_REVISION_NOT_YET_OBSERVED"
        if obs_was_provided:
            warnings.append(
                f"Previously exposed baseline revision {s_rev!r} disappeared in prospective observation; "
                "revision continuity cannot be verified and uncertainty disclosure is mandatory."
            )
        reason = (
            "Previously exposed model revision is absent in prospective identity; admitted strictly under "
            "OBSERVED_INTERFACE_CONTINUITY with mandatory uncertainty disclosure."
        )
    elif not s_rev and p_rev:
        cls = "OBSERVED_INTERFACE_CONTINUITY"
        uncertain = True
        rev_visibility_note = "NEWLY_EXPOSED_REVISION_AFTER_OPAQUE_BASELINE"
        warnings.append(
            f"Prospective window newly exposed revision {p_rev!r} following an opaque baseline; "
            "continuity with the historical window remains OBSERVED_INTERFACE_CONTINUITY."
        )
        reason = (
            "Prospective window newly exposed a model revision after an opaque baseline; admitted under "
            "OBSERVED_INTERFACE_CONTINUITY with mandatory uncertainty disclosure."
        )
    else:
        cls = "OBSERVED_INTERFACE_CONTINUITY"
        uncertain = True
        reason = (
            "Provider, model identifier, HTTPS endpoint, reasoning, and sampling controls match, "
            "while immutable backend revision identity is unavailable/opaque; separate evaluation-window "
            "attribution and backend-change uncertainty disclosures are mandatory."
        )

    return {
        "classification": cls,
        "admissible": True,
        "requires_uncertainty_disclosure": uncertain,
        "revision_visibility": rev_visibility_note,
        "differences": [],
        "legitimate_section_deltas": legitimate_section_deltas,
        "warnings": warnings,
        "source_identity": {
            "provider_id": sp["provider"]["id"],
            "endpoint_origin": sp["provider"]["endpoint_origin"],
            "requested_model_id": sp["model"]["requested_model_id"],
            "returned_model": s_ret,
            "exposed_revision": s_rev,
            "system_fingerprint": s_fp,
        },
        "prospective_identity": {
            "provider_id": pp["provider"]["id"],
            "endpoint_origin": pp["provider"]["endpoint_origin"],
            "requested_model_id": pp["model"]["requested_model_id"],
            "returned_model": p_ret,
            "exposed_revision": p_rev,
            "system_fingerprint": p_fp,
        },
        "reason": reason,
    }


def evaluate_hosted_advancement_gate(
    prospective_profile: dict[str, Any],
    *,
    section: str,
    source_baseline_campaign: Path,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    prospective_observed_identity: dict[str, Any] | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Independently verify historical Hosted baseline eligibility, acceptance, and continuity."""
    if section not in HOSTED_ADVANCED_SECTIONS:
        _fail("hosted.advanced.section", f"unsupported Hosted Advanced section {section!r}")
    sec_spec = HOSTED_ADVANCED_SECTIONS[section]
    hosted_policy.validate_hosted_profile(prospective_profile, canaries=canaries)

    src_root = Path(source_baseline_campaign)
    if not (src_root / "sections" / hosted_runner.SECTION_NAME / "manifest.json").is_file():
        _fail("hosted.advanced.baseline", "source Hosted baseline section is not finalized (manifest.json missing)")

    prosp_root = Path(prospective_profile["campaign_root"])
    if prosp_root.resolve() == src_root.resolve():
        _fail(
            "hosted.advanced.continuation",
            "prospective Hosted Advanced section must use a separate continuation campaign_root "
            "to preserve the sealed historical baseline and its original authorization/ledger boundary",
        )

    val = hosted_runner.validate_hosted_campaign(src_root, canaries=canaries)
    sdir = src_root / "sections" / hosted_runner.SECTION_NAME
    src_profile = store.read_json(sdir / "profile.json")
    src_summary = store.read_json(sdir / "summary.json")
    src_fixture = store.read_json(sdir / "fixture.json")
    src_manifest = store.read_json(sdir / "manifest.json")
    src_qual = store.read_json(src_root / "qualification" / "qualification.json")

    src_ek = src_profile["evidence_kind"]
    prosp_ek = prospective_profile["evidence_kind"]
    if src_ek != prosp_ek:
        _fail(
            "hosted.advanced.evidence_kind",
            f"cannot advance from {src_ek!r} baseline into {prosp_ek!r} section (synthetic and authentic lanes are strictly isolated)",
        )

    if prospective_profile["campaign_id"] == src_profile["campaign_id"]:
        _fail("hosted.advanced.continuation", "continuation must use a distinct campaign_id from source baseline")
    if prospective_profile["profile_id"] == src_profile["profile_id"]:
        _fail("hosted.advanced.continuation", "continuation must use a distinct profile_id from source baseline")
    src_auth = src_profile.get("authorization") or {}
    prosp_auth = prospective_profile.get("authorization") or {}
    src_auth_ref = str(src_auth.get("authorization_ref") or "").strip()
    prosp_auth_ref = str(prosp_auth.get("authorization_ref") or "").strip()
    if not prosp_auth_ref:
        _fail("hosted.advanced.authorization", "prospective section requires non-empty authorization_ref")
    if src_auth_ref and prosp_auth_ref.lower() == src_auth_ref.lower():
        _fail(
            "hosted.advanced.authorization",
            f"prospective section cannot reuse historical baseline authorization_ref {prosp_auth_ref!r}; "
            "separate prospective financial authorization is required",
        )
    src_auth_core = {k: v for k, v in src_auth.items() if k != "authorization_ref"}
    prosp_auth_core = {k: v for k, v in prosp_auth.items() if k != "authorization_ref"}
    src_settled = Decimal(str(val.get("budget_settled_usd") or "0"))
    if (
        src_auth_core == prosp_auth_core
        and src_settled > Decimal("0")
        and not prosp_auth.get("credit_pool_path")
        and prosp_auth.get("credit_allowance_usd") == src_auth.get("credit_allowance_usd")
    ):
        _fail(
            "hosted.advanced.authorization",
            "prospective authorization duplicates stale pre-spend historical credit_allowance_usd without "
            "a shared credit_pool_path or updated contemporary credit allowance",
        )

    acc_sha: str | None = None
    if src_ek == "HOSTED_API":
        if source_acceptance is None or source_review_source is None:
            _fail(
                "hosted.advanced.acceptance",
                "authentic HOSTED_API baseline advancement requires validated welp-hosted-scientific-acceptance/1 "
                "receipt and review_source (private acceptance suffices; public disclosure is not required)",
            )
        acc_res = hosted_publication.validate_hosted_acceptance(
            src_root, source_acceptance, Path(source_review_source), canaries=canaries, _validated=val
        )
        acc_sha = acc_res["acceptance_receipt_sha256"]
    else:
        if source_acceptance is not None:
            _fail("hosted.advanced.acceptance", "SYNTHETIC_HOSTED_TEST baseline cannot carry authentic scientific acceptance")

    units_map = hosted_runner._inventory_units_for_review(sdir)
    effective_scores = hosted_runner._effective_hosted_scores(sdir, src_fixture, units_map)
    recomputed_adv = hosted_policy.hosted_advancement_eligibility(
        effective_scores, src_qual["capabilities"], src_fixture
    )
    route_key = sec_spec["witness_route"]
    route_dec = recomputed_adv["decisions"].get(route_key) or {}
    saved_dec = ((src_summary.get("advancement_eligibility") or {}).get("decisions") or {}).get(route_key) or {}
    if saved_dec.get("decision") != route_dec.get("decision"):
        _fail(
            "hosted.advanced.witness",
            f"recomputed witness decision {route_dec.get('decision')!r} disagrees with sealed summary {saved_dec.get('decision')!r}",
        )
    if route_dec.get("decision") != "ADVANCE_ELIGIBLE":
        _fail(
            "hosted.advanced.witness",
            f"route {route_key!r} is {route_dec.get('decision')!r} ({route_dec.get('reason')}); requires ADVANCE_ELIGIBLE",
        )

    continuity = assess_deployment_continuity(
        src_profile,
        src_qual.get("observed_identity"),
        prospective_profile,
        prospective_observed_identity,
    )
    if not continuity["admissible"]:
        _fail(
            "hosted.advanced.continuity",
            f"continuity classification {continuity['classification']!r} blocks automatic advancement: "
            f"{'; '.join(continuity['differences']) or continuity['reason']}",
        )

    target_fixture = load_hosted_advanced_fixture(section)
    target_fixture_sha = policy.digest(target_fixture)
    src_attr = hosted_publication.extract_implementation_attribution(src_root)
    rev_bindings = hosted_publication.extract_review_bindings(src_root)

    gate_body = {
        "schema": GATE_SCHEMA,
        "section": section,
        "target_methodology": sec_spec["methodology"],
        "target_fixture_id": target_fixture["fixture_id"],
        "target_fixture_sha256": target_fixture_sha,
        "prospective_campaign_id": prospective_profile["campaign_id"],
        "prospective_profile_id": prospective_profile["profile_id"],
        "prospective_profile_revision": policy.digest(prospective_profile),
        "prospective_authorization_ref": prosp_auth_ref,
        "evidence_kind": prosp_ek,
        "grants_spending_authority": False,
        "grants_publication_authority": False,
        "source_baseline": {
            "campaign_id": src_profile["campaign_id"],
            "profile_id": src_profile["profile_id"],
            "profile_revision": src_summary["profile_revision"],
            "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
            "fixture_sha256": src_summary["fixture_sha256"],
            "qualification_manifest_sha256": src_manifest["qualification_manifest_sha256"],
            "section_manifest_sha256": val["manifest_sha256"],
            "budget_ledger_sha256": src_manifest["budget_ledger_sha256"],
            "review_binding_sha256": rev_bindings["review_binding_sha256"],
            "review_package_sha256s": rev_bindings["review_package_sha256s"],
            "acceptance_receipt_sha256": acc_sha,
            "execution_implementation": hosted_publication._expected_execution_binding(src_attr),
            "effective_outcomes": hosted_publication._extract_effective_outcomes(src_summary),
            "original_publication_disposition": src_profile["publication_disposition"],
        },
        "witness": {
            "methodology": recomputed_adv["methodology"],
            "based_on": recomputed_adv["based_on"],
            "route": route_key,
            "target_route": route_dec["route"],
            "decision": route_dec["decision"],
            "reason": route_dec["reason"],
            "witness_sha256": policy.digest(recomputed_adv),
        },
        "continuity": continuity,
    }
    return {**gate_body, "gate_sha256": policy.digest(gate_body)}


def _documented_context_inputs(profile: dict[str, Any]) -> tuple[int | None, int | None]:
    pricing = profile["pricing"]
    doc_combined = pricing.get("documented_combined_context_tokens")
    doc_max_in = pricing.get("documented_max_input_tokens")
    if doc_combined is None and doc_max_in is None:
        adv_ctx = (profile.get("model") or {}).get("advertised_context_tokens") or {}
        if isinstance(adv_ctx.get("value"), int) and adv_ctx.get("provenance") in ("PROVIDER_REPORTED", "INDEPENDENTLY_VERIFIED"):
            doc_max_in = adv_ctx["value"]
    return doc_combined, doc_max_in


def plan_hosted_advanced(
    prospective_profile: dict[str, Any],
    *,
    section: str = SECTION_CODING,
    source_baseline_campaign: Path,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    prospective_observed_identity: dict[str, Any] | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """100% offline planning, continuity, sandbox, context-geometry, and contractual financial preflight."""
    gate = evaluate_hosted_advancement_gate(
        prospective_profile,
        section=section,
        source_baseline_campaign=source_baseline_campaign,
        source_acceptance=source_acceptance,
        source_review_source=source_review_source,
        prospective_observed_identity=prospective_observed_identity,
        canaries=canaries,
    )
    sec_spec = HOSTED_ADVANCED_SECTIONS[section]
    fixture = load_hosted_advanced_fixture(section)
    max_tok, timeout_s = _task_budget_for_section(prospective_profile, section)

    req_floor = sec_spec["default_max_completion_tokens"]
    if max_tok < req_floor:
        b = prospective_profile["budgets"]
        if b.get("budget_limitation_disposition") != "PROVIDER_CAP_BELOW_CORE_EQUIVALENT":
            _fail(
                "hosted.advanced.budgets",
                f"{section} requires at least {req_floor} max_completion_tokens under "
                f"{hosted_policy.HOSTED_COMPLETION_BUDGET_CONTRACT} (got {max_tok}); "
                "lower provider hard caps must be explicitly declared",
            )

    sb_available: bool | None = None
    sb_readiness: dict[str, Any] | None = None
    if sec_spec["requires_sandbox"]:
        prot_roots = (Path(prospective_profile["campaign_root"]), Path(source_baseline_campaign))
        sb_ok, sb_reason, sb_readiness = sandbox.coding_sandbox_readiness(protected_roots=prot_roots)
        sb_available = bool(sb_ok)
        if not sb_available:
            _fail("hosted.advanced.sandbox", f"isolated coding sandbox preflight failed ({sb_reason})")

    auth = prospective_profile["authorization"]
    pricing = prospective_profile["pricing"]
    model_id = prospective_profile["model"]["requested_model_id"]
    reasoning_controls = dict(prospective_profile["reasoning"].get("controls") or {})
    doc_combined, doc_max_in = _documented_context_inputs(prospective_profile)
    max_reas = prospective_profile["budgets"].get("max_reasoning_tokens")
    per_req_max = hosted_policy.parse_decimal(auth["per_request_max_usd"], "authorization.per_request_max_usd")
    spendable = hosted_budget.effective_spendable_limit(auth)
    max_requests = int(auth["max_requests"])

    planned_units: list[dict[str, Any]] = []
    context_admissions: dict[str, dict[str, Any]] = {}
    max_contractual_req = Decimal("0")
    combined_nominal_contractual_max = Decimal("0")
    all_contractual_known = True
    total_operational = Decimal("0")
    total_nominal_dispatches = 0
    admitted_units = 0
    infeasible_units: list[str] = []
    effective_bound_class = None

    for task in fixture["tasks"]:
        followups = list(task.get("followups") or [])
        turn_message_sets: list[list[dict[str, Any]]] = [list(task["messages"])]
        for fu in followups:
            turn_message_sets.append(list(task["messages"]) + [{"role": "assistant", "content": ""}, fu])

        auth_toks = None
        if isinstance(prospective_profile.get("context_authoritative_counts"), dict):
            raw_ac = prospective_profile["context_authoritative_counts"].get(task["id"])
            if isinstance(raw_ac, int) and raw_ac >= 0:
                auth_toks = raw_ac

        ctx_adm = hosted_context.assess_hosted_context_admission(
            prospective_profile,
            turn_message_sets[-1],
            requested_completion_allowance=max_tok,
            authoritative_input_tokens=auth_toks,
        )
        context_admissions[task["id"]] = ctx_adm

        if not ctx_adm["admitted"]:
            if sec_spec["supports_partial_context_infeasibility"]:
                skip_status = (
                    "TECHNICAL_INFEASIBLE_NOT_RUN"
                    if ctx_adm.get("demonstrable_technical_infeasibility")
                    else "ESTIMATED_HEADROOM_NOT_RUN"
                )
                infeasible_units.append(task["id"])
                planned_units.append({
                    "unit_id": task["id"],
                    "category": task["category"],
                    "subtype": task.get("subtype"),
                    "plan_status": skip_status,
                    "demonstrable_technical_infeasibility": bool(ctx_adm.get("demonstrable_technical_infeasibility")),
                    "proves_provider_incapability": bool(ctx_adm.get("proves_provider_incapability")),
                    "infeasibility_basis": ctx_adm.get("infeasibility_basis"),
                    "block_reasons": list(ctx_adm.get("block_reasons") or []),
                    "max_completion_tokens": max_tok,
                    "timeout_seconds": timeout_s,
                    "nominal_dispatches": 0,
                    "contractual_ceiling_usd": "0.0000000",
                    "operational_reserve_usd": "0.0000000",
                    "bound_class": "NOT_APPLICABLE",
                    "context_admission_status": ctx_adm["admission_status"],
                })
                continue
            _fail(
                "hosted.advanced.context",
                f"{task['id']}: {'; '.join(ctx_adm['block_reasons'])}",
            )

        admitted_units += 1
        unit_contractual_sum = Decimal("0")
        unit_contractual_known = True
        unit_op_sum = Decimal("0")
        unit_max_single = Decimal("0")
        unit_bound_class = None
        for t_idx, msgs in enumerate(turn_message_sets, start=1):
            req_body = {
                "model": model_id,
                "messages": msgs,
                "max_completion_tokens": max_tok,
                "temperature": prospective_profile["sampling"]["temperature"],
                "top_p": prospective_profile["sampling"]["top_p"],
                **reasoning_controls,
            }
            hosted_policy.validate_external_input_safety(req_body, field=f"plan.{task['id']}.turn{t_idx}", canaries=canaries)
            bound = hosted_budget.compute_worst_case_reserve(
                pricing,
                req_body,
                max_completion_tokens=max_tok,
                max_reasoning_tokens=max_reas,
                documented_combined_context_tokens=doc_combined,
                documented_max_input_tokens=doc_max_in,
                provider_enforced_request_max_usd=auth.get("provider_enforced_request_max_usd"),
            )
            c_usd = Decimal(bound["contractual_ceiling_usd"]) if bound["contractual_ceiling_usd"] is not None else None
            op_usd = Decimal(bound["operational_reserve_usd"])
            if c_usd is None:
                all_contractual_known = False
                unit_contractual_known = False
                if prospective_profile["evidence_kind"] == "HOSTED_API" and auth["credit_only_required"]:
                    _fail("hosted.advanced.budget", f"{task['id']}: UNKNOWN_MAXIMUM_EXPOSURE blocks credit-only HOSTED_API")
            req_reserve = c_usd if c_usd is not None else op_usd
            if req_reserve > per_req_max:
                _fail(
                    "hosted.advanced.budget",
                    f"{task['id']} turn {t_idx}: contractual per-request ceiling ${hosted_budget.format_usd(req_reserve)} "
                    f"exceeds authorization.per_request_max_usd (${hosted_budget.format_usd(per_req_max)})",
                )
            if req_reserve > spendable:
                _fail(
                    "hosted.advanced.budget",
                    f"{task['id']} turn {t_idx}: contractual per-request ceiling ${hosted_budget.format_usd(req_reserve)} "
                    f"exceeds authorized spendable campaign limit (${hosted_budget.format_usd(spendable)})",
                )
            if req_reserve > max_contractual_req:
                max_contractual_req = req_reserve
            if req_reserve > unit_max_single:
                unit_max_single = req_reserve
            unit_contractual_sum += req_reserve
            combined_nominal_contractual_max += req_reserve
            unit_op_sum += op_usd
            total_operational += op_usd
            unit_bound_class = bound["contractual_bound_class"] if c_usd is not None else bound["operational_bound_class"]
            effective_bound_class = unit_bound_class

        n_disp = len(turn_message_sets)
        total_nominal_dispatches += n_disp
        planned_units.append({
            "unit_id": task["id"],
            "category": task["category"],
            "subtype": task.get("subtype"),
            "plan_status": "ADMITTED",
            "max_completion_tokens": max_tok,
            "timeout_seconds": timeout_s,
            "nominal_dispatches": n_disp,
            "conditional_followups": len(followups),
            "per_dispatch_contractual_ceiling_usd": (
                hosted_budget.format_usd(unit_max_single) if unit_contractual_known else None
            ),
            "contractual_ceiling_usd": (
                hosted_budget.format_usd(unit_contractual_sum) if unit_contractual_known else None
            ),
            "operational_reserve_usd": hosted_budget.format_usd(unit_op_sum),
            "bound_class": unit_bound_class,
            "context_admission_status": ctx_adm["admission_status"],
        })

    if admitted_units == 0:
        _fail(
            "hosted.advanced.context",
            f"zero {section} tasks fit the provider's declared context geometry; all {len(infeasible_units)} bands infeasible",
        )

    if max_requests < total_nominal_dispatches:
        _fail(
            "hosted.advanced.budget",
            f"authorization.max_requests ({max_requests}) is below planned dispatches ({total_nominal_dispatches})",
        )

    guaranteed_nominal_coverage = bool(all_contractual_known and spendable >= combined_nominal_contractual_max)

    return {
        "schema": "welp.hosted-advanced-plan/1",
        "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        "section": section,
        "methodology": sec_spec["methodology"],
        "evidence_kind": prospective_profile["evidence_kind"],
        "profile_id": prospective_profile["profile_id"],
        "profile_revision": policy.digest(prospective_profile),
        "fixture_id": fixture["fixture_id"],
        "fixture_sha256": policy.digest(fixture),
        "completion_budget_contract": hosted_policy.HOSTED_COMPLETION_BUDGET_CONTRACT,
        "requires_sandbox": sec_spec["requires_sandbox"],
        "sandbox_available": sb_available,
        "required_replay_assurance": sec_spec["required_replay_assurance"],
        "planned_count": len(planned_units),
        "admitted_count": admitted_units,
        "technical_infeasible_units": infeasible_units,
        "partial_technical_infeasibility": bool(infeasible_units),
        "nominal_dispatches": total_nominal_dispatches,
        "planned_units": planned_units,
        "context_admission": {
            "requested_completion_allowance": max_tok,
            "units": context_admissions,
            "estimation_note": (
                "Input token counts are UTF-8 byte-band heuristics unless an authoritative provider counter "
                "was supplied; they do not establish exact rendered native token occupancy or usable context."
            ),
        },
        "gate": gate,
        "financial_plan": {
            "currency": "USD",
            "effective_bound_class": effective_bound_class,
            "max_single_request_contractual_usd": hosted_budget.format_usd(max_contractual_req),
            "combined_nominal_contractual_max_usd": (
                hosted_budget.format_usd(combined_nominal_contractual_max) if all_contractual_known else None
            ),
            "operational_estimate_total_usd": hosted_budget.format_usd(total_operational),
            "per_request_max_usd": hosted_budget.format_usd(per_req_max),
            "authorized_spendable_limit_usd": hosted_budget.format_usd(spendable),
            "guaranteed_nominal_completion_coverage": guaranteed_nominal_coverage,
            "nominal_dispatches": total_nominal_dispatches,
            "max_requests": max_requests,
            "contingency_requests": max_requests - total_nominal_dispatches,
            "sequential_settlement_required": True,
            "ceiling_semantics_note": (
                "authorized_spendable_limit_usd is a hard enforced spending ceiling under sequential settlement; "
                "it guarantees all nominal dispatches can complete at simultaneous contractual maxima ONLY when "
                "guaranteed_nominal_completion_coverage is true."
            ),
        },
    }


def plan_hosted_advanced_suite(
    section_profiles: dict[str, dict[str, Any]],
    *,
    source_baseline_campaign: Path,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    prospective_observed_identity: dict[str, Any] | None = None,
    include_shared_continuity_probe: bool = False,
    continuity_probe_max_completion_tokens: int = 64,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Consolidated offline planning across multiple earned Hosted Advanced sections.

    Keeps each section's denominator and plan independent while aggregating
    exact contractual financial maxima and counting any optional continuity
    probe ONCE for the evaluation window (never multiplied per section).
    """
    if not section_profiles:
        _fail("hosted.advanced.suite_plan", "at least one section profile is required")
    ordered_sections = [s for s in HOSTED_ADVANCED_SECTION_ORDER if s in section_profiles]
    unknown = sorted(set(section_profiles) - set(HOSTED_ADVANCED_SECTION_ORDER))
    if unknown:
        _fail("hosted.advanced.suite_plan", f"unsupported section(s): {unknown}")

    plans: dict[str, dict[str, Any]] = {}
    total_tasks = 0
    total_admitted = 0
    total_dispatches = 0
    total_contractual = Decimal("0")
    all_contractual_known = True
    total_operational = Decimal("0")
    max_single_req = Decimal("0")

    for sec in ordered_sections:
        p = plan_hosted_advanced(
            section_profiles[sec],
            section=sec,
            source_baseline_campaign=source_baseline_campaign,
            source_acceptance=source_acceptance,
            source_review_source=source_review_source,
            prospective_observed_identity=prospective_observed_identity,
            canaries=canaries,
        )
        plans[sec] = p
        total_tasks += p["planned_count"]
        total_admitted += p["admitted_count"]
        total_dispatches += p["nominal_dispatches"]
        fp = p["financial_plan"]
        if fp["combined_nominal_contractual_max_usd"] is None:
            all_contractual_known = False
        else:
            total_contractual += Decimal(fp["combined_nominal_contractual_max_usd"])
        total_operational += Decimal(fp["operational_estimate_total_usd"])
        sreq = Decimal(fp["max_single_request_contractual_usd"])
        if sreq > max_single_req:
            max_single_req = sreq

    shared_probe_info: dict[str, Any] | None = None
    probe_contractual = Decimal("0")
    probe_op = Decimal("0")
    if include_shared_continuity_probe:
        first_prof = section_profiles[ordered_sections[0]]
        doc_combined, doc_max_in = _documented_context_inputs(first_prof)
        probe_req = {
            "model": first_prof["model"]["requested_model_id"],
            "messages": [{"role": "user", "content": "Reply with the exact word OK."}],
            "max_completion_tokens": int(continuity_probe_max_completion_tokens),
            "temperature": first_prof["sampling"]["temperature"],
            "top_p": first_prof["sampling"]["top_p"],
            **dict(first_prof["reasoning"].get("controls") or {}),
        }
        pbound = hosted_budget.compute_worst_case_reserve(
            first_prof["pricing"],
            probe_req,
            max_completion_tokens=int(continuity_probe_max_completion_tokens),
            max_reasoning_tokens=first_prof["budgets"].get("max_reasoning_tokens"),
            documented_combined_context_tokens=doc_combined,
            documented_max_input_tokens=doc_max_in,
            provider_enforced_request_max_usd=first_prof["authorization"].get("provider_enforced_request_max_usd"),
        )
        if pbound["contractual_ceiling_usd"] is not None:
            probe_contractual = Decimal(pbound["contractual_ceiling_usd"])
        else:
            all_contractual_known = False
        probe_op = Decimal(pbound["operational_reserve_usd"])
        shared_probe_info = {
            "count": 1,
            "max_completion_tokens": int(continuity_probe_max_completion_tokens),
            "contractual_ceiling_usd": pbound["contractual_ceiling_usd"],
            "operational_reserve_usd": pbound["operational_reserve_usd"],
            "note": "Shared single continuity/drift check across the evaluation window; never multiplied per section.",
        }

    # Check shared suite pool policy & remaining headroom when configured (ATT115 Stage A3)
    pool_paths = {
        str((section_profiles[s].get("authorization") or {}).get("credit_pool_path") or "").strip()
        for s in ordered_sections
    }
    pool_paths.discard("")
    shared_pool_summary: dict[str, Any] | None = None
    if len(pool_paths) > 1:
        _fail("hosted.advanced.suite_plan", f"conflicting credit_pool_path values across suite sections: {sorted(pool_paths)}")
    elif len(pool_paths) == 1:
        pdir = Path(next(iter(pool_paths)))
        ppol_path = pdir / "pool-policy.json"
        ppol = store.read_json(ppol_path) if ppol_path.is_file() else None
        first_auth = section_profiles[ordered_sections[0]]["authorization"]
        pst = hosted_budget.reconstruct_credit_pool(pdir / "pool-ledger.jsonl", first_auth, pool_policy=ppol)
        comb_disp = total_dispatches + (1 if include_shared_continuity_probe else 0)
        comb_max_usd = (total_contractual + probe_contractual) if all_contractual_known else None
        pool_rem_usd = Decimal(pst["pool_remaining_spendable_usd"])
        pool_max_req = pst["pool_max_requests"]
        pool_rem_req = pst["pool_remaining_requests"]
        if pool_max_req is not None and comb_disp > pool_rem_req:
            _fail(
                "hosted.advanced.suite_plan.budget",
                f"combined nominal dispatches ({comb_disp}) exceed shared suite pool remaining requests ({pool_rem_req})",
            )
        if max_single_req > pool_rem_usd:
            _fail(
                "hosted.advanced.suite_plan.budget",
                f"max single-request contractual ceiling (${hosted_budget.format_usd(max_single_req)}) exceeds shared pool remaining (${pst['pool_remaining_spendable_usd']})",
            )
        shared_pool_summary = {
            "credit_pool_path": str(pdir),
            "policy_sha256": pst["policy_sha256"],
            "suite_authorization_ref": pst["suite_authorization_ref"],
            "suite_max_usd": pst["suite_max_usd"],
            "suite_per_request_max_usd": pst["suite_per_request_max_usd"],
            "pool_max_requests": pool_max_req,
            "pool_request_count": pst["pool_request_count"],
            "pool_remaining_requests": pool_rem_req,
            "pool_committed_usd": pst["pool_committed_usd"],
            "pool_remaining_spendable_usd": pst["pool_remaining_spendable_usd"],
            "protected_reserve_usd": pst["protected_reserve_usd"],
            "guaranteed_nominal_suite_coverage": bool(
                comb_max_usd is not None and pool_rem_usd >= comb_max_usd
            ),
        }

    return {
        "schema": "welp.hosted-advanced-suite-plan/1",
        "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        "sections": ordered_sections,
        "section_plans": plans,
        "shared_continuity_probe": shared_probe_info,
        "shared_suite_pool": shared_pool_summary,
        "consolidated_totals": {
            "sections": len(ordered_sections),
            "planned_tasks": total_tasks,
            "admitted_tasks": total_admitted,
            "scientific_nominal_dispatches": total_dispatches,
            "shared_continuity_probes": 1 if include_shared_continuity_probe else 0,
            "combined_nominal_dispatches": total_dispatches + (1 if include_shared_continuity_probe else 0),
            "max_single_request_contractual_usd": hosted_budget.format_usd(max_single_req),
            "scientific_combined_contractual_max_usd": (
                hosted_budget.format_usd(total_contractual) if all_contractual_known else None
            ),
            "total_with_probe_contractual_max_usd": (
                hosted_budget.format_usd(total_contractual + probe_contractual) if all_contractual_known else None
            ),
            "operational_estimate_total_usd": hosted_budget.format_usd(total_operational + probe_op),
            "denominator_note": "Per-section scientific denominators remain strictly independent and are never pooled.",
        },
    }


def run_hosted_continuity_probe(
    prospective_profile: dict[str, Any],
    *,
    source_baseline_campaign: Path,
    probe_dir: Path,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    max_completion_tokens: int = 64,
    timeout_seconds: float = 60.0,
    credential_provider: hosted_transport.CredentialProvider | None = None,
    inprocess_handler=None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Execute one bounded shared technical continuity probe through the exact same ExpenditureLedger & suite pool (ATT115 Stage A3/G)."""
    if not isinstance(max_completion_tokens, int) or not (1 <= max_completion_tokens <= 64):
        _fail("hosted.continuity_probe", "continuity probe max_completion_tokens must be in [1, 64]")
    if timeout_seconds <= 0 or timeout_seconds > 60.0:
        _fail("hosted.continuity_probe", "continuity probe timeout_seconds must be in (0, 60.0]")

    gate = evaluate_hosted_advancement_gate(
        prospective_profile,
        section=SECTION_CODING,
        source_baseline_campaign=source_baseline_campaign,
        source_acceptance=source_acceptance,
        source_review_source=source_review_source,
        canaries=canaries,
    )
    pdir = Path(probe_dir)
    pdir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(pdir, 0o700)
    except OSError:
        pass

    ledger = hosted_budget.ExpenditureLedger(pdir / "budget", prospective_profile)
    cp = credential_provider or hosted_transport.CredentialProvider()
    transport = hosted_transport.HostedTransport(
        prospective_profile,
        credential_provider=cp,
        inprocess_handler=inprocess_handler,
    )
    req_body = _build_outbound_request(
        prospective_profile,
        [{"role": "user", "content": "Reply with the exact word OK."}],
        max_completion_tokens=max_completion_tokens,
    )
    hosted_policy.validate_external_input_safety(req_body, field="continuity_probe", canaries=canaries)
    _write_json_atomic(pdir / "probe-request.json", req_body)

    res_id = f"continuity-probe-{prospective_profile['campaign_id']}-0001"
    res = ledger.reserve(
        res_id,
        unit_id="continuity-probe",
        exchange_kind="continuity_probe",
        request_body=req_body,
        max_completion_tokens=max_completion_tokens,
        max_reasoning_tokens=prospective_profile["budgets"].get("max_reasoning_tokens"),
    )
    req_sha = policy.digest(req_body)
    ledger.mark_dispatched(res_id, request_sha256=req_sha)

    ex = transport.send_chat(req_body, timeout_seconds=timeout_seconds, stream=False)
    ex_meta = {k: v for k, v in ex.items() if k not in ("envelope", "raw_text", "sse_events")}
    ex_meta["reservation_id"] = res_id
    _write_json_atomic(pdir / "probe-exchange.json", ex_meta)
    if ex.get("envelope") is not None:
        _write_json_atomic(pdir / "probe-response.json", ex["envelope"])
    if ex.get("usage") is not None:
        _write_json_atomic(pdir / "probe-usage.json", ex["usage"])
    if ex.get("timings") is not None:
        _write_json_atomic(pdir / "probe-timings.json", ex["timings"])

    settlement_rec = _settle_exchange(ledger, res_id, ex, prospective_profile)
    _write_json_atomic(pdir / "probe-financial.json", {
        "reservation_id": res_id,
        "reserved_usd": res["reserved_usd"],
        "reservation_basis": res["reservation_basis"],
        "settlement": settlement_rec,
    })

    src_profile = store.read_json(Path(source_baseline_campaign) / "sections" / hosted_runner.SECTION_NAME / "profile.json")
    src_qual = store.read_json(Path(source_baseline_campaign) / "qualification" / "qualification.json")
    obs_id = ex.get("observed_identity") if ex.get("ok") else None
    continuity = assess_deployment_continuity(
        src_profile,
        src_qual.get("observed_identity"),
        prospective_profile,
        obs_id,
    ) if obs_id is not None else {"classification": "UNRESOLVED_IDENTITY", "admissible": False, "reason": "probe transport failed"}

    record = {
        "schema": "welp.hosted-continuity-probe/1",
        "utc": _now_utc(),
        "reservation_id": res_id,
        "ok": bool(ex.get("ok")),
        "http_status": ex.get("http_status"),
        "observed_identity": obs_id,
        "usage": ex.get("usage"),
        "timings": ex.get("timings"),
        "settlement": settlement_rec,
        "continuity": continuity,
        "source_baseline_manifest_sha256": gate["source_baseline"]["section_manifest_sha256"],
        "non_scored": True,
    }
    _write_json_atomic(pdir / "continuity-probe.json", record)
    return record


def _next_attempt_id(sdir: Path, unit_id: str) -> str:
    udir = sdir / "evidence" / unit_id
    if not udir.is_dir():
        return "0001"
    existing = sorted(p.name for p in udir.iterdir() if p.is_dir() and p.name.isdigit())
    if not existing:
        return "0001"
    return f"{int(existing[-1]) + 1:04d}"


def _completed_advanced_units(sdir: Path) -> dict[str, dict[str, Any]]:
    upath = sdir / "units.jsonl"
    out: dict[str, dict[str, Any]] = {}
    if not upath.is_file():
        return out
    for line in upath.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        uid = row.get("unit_id")
        if uid:
            out[uid] = row
    return out


def _append_unit_row(sdir: Path, row: dict[str, Any]) -> None:
    upath = sdir / "units.jsonl"
    upath.parent.mkdir(parents=True, exist_ok=True)
    with upath.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def _build_outbound_request(
    profile: dict[str, Any],
    messages: list[dict[str, Any]],
    *,
    max_completion_tokens: int,
) -> dict[str, Any]:
    """Serialize ONLY approved synthetic prompt messages and controls — NEVER hidden oracle/tests."""
    req: dict[str, Any] = {
        "model": profile["model"]["requested_model_id"],
        "messages": copy.deepcopy(messages),
        "max_completion_tokens": int(max_completion_tokens),
        "temperature": profile["sampling"]["temperature"],
        "top_p": profile["sampling"]["top_p"],
    }
    if profile["sampling"].get("seed") is not None:
        req["seed"] = profile["sampling"]["seed"]
    for k, v in (profile["reasoning"].get("controls") or {}).items():
        req[k] = v
    return req


def _score_hosted_section_attempt(
    section: str,
    task: dict[str, Any],
    exchange: dict[str, Any],
    profile: dict[str, Any],
    *,
    max_completion_tokens: int,
    sandbox_timeout_s: float,
    edir: Path,
    outbound_messages: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Classify termination and apply section-specific deterministic scoring (bwrap ONLY for coding)."""
    if not exchange.get("ok"):
        err_cls = exchange.get("error_class") or "transport_error"
        if err_cls == "ambiguous_timeout":
            return {
                **policy.derive_outcome("INVALID", "INCOMPLETE", "NOT_SCOREABLE", "BUDGET"),
                "reason": "AMBIGUOUS_TIMEOUT",
                "termination_class": "UNKNOWN",
                "error_class": err_cls,
                "evidence_kind": profile["evidence_kind"],
            }
        return {
            **policy.derive_outcome("INVALID", "INCOMPLETE", "NOT_SCOREABLE", "NONE"),
            "reason": f"TRANSPORT_ERROR:{err_cls}",
            "termination_class": "UNKNOWN",
            "error_class": err_cls,
            "evidence_kind": profile["evidence_kind"],
        }

    env = copy.deepcopy(exchange["envelope"])
    if exchange.get("provider_termination") and "provider_termination" not in env:
        env["provider_termination"] = exchange["provider_termination"]
    usage = exchange.get("usage") or {}
    term = hosted_runner.classify_completion_termination(
        profile,
        env,
        usage,
        max_completion_tokens,
    )
    tclass = term["termination_class"]
    if tclass in (
        "PROVIDER_TRUNCATION_CONFIRMED",
        "CREDIT_EXHAUSTION_CONFIRMED",
        "CONTEXT_CAPACITY_EXHAUSTION",
        "UNEXPECTED_EARLY_LENGTH_TERMINATION",
    ):
        return {
            **policy.derive_outcome("INVALID", "INCOMPLETE", "NOT_SCOREABLE", "NONE"),
            "reason": tclass,
            "termination_class": tclass,
            "termination_detail": term,
            "evidence_kind": profile["evidence_kind"],
        }
    if tclass == "LEGITIMATE_BUDGET_LIMITED":
        return {
            **policy.derive_outcome("VALID", "INCOMPLETE", "NOT_SCOREABLE", "BUDGET"),
            "reason": "BUDGET_LIMITED",
            "termination_class": tclass,
            "termination_detail": term,
            "evidence_kind": profile["evidence_kind"],
        }

    if section == SECTION_CODING:
        content = (env["choices"][0]["message"].get("content") or "")
        check_block = task.get("check") or {}
        sb_record = sandbox.execute_probe(
            check_block,
            content,
            timeout_seconds=sandbox_timeout_s,
        )
        sub_sha = hashlib.sha256(content.encode("utf-8")).hexdigest() if content.strip() else None
        _write_json_atomic(edir / "sandbox-execution.json", {
            "schema": "welp.hosted-sandbox-execution/1",
            "oracle_contract": sandbox.UNITTEST_DRIVER_MARKER,
            "check_sha256": policy.digest(check_block),
            "check": check_block,
            "submission_sha256": sub_sha,
            "record": sb_record,
        })
        env_for_score = dict(env)
        env_for_score["sandbox_execution"] = sb_record
        scored = baseline.score_response(task, env_for_score)
        scored["termination_class"] = tclass
        scored["evidence_kind"] = profile["evidence_kind"]
        return scored

    if section == SECTION_LONG_CONTEXT:
        msgs = outbound_messages if outbound_messages is not None else task["messages"]
        corpus_check = hosted_advanced_fixtures.verify_long_context_corpus_integrity(task, msgs)
        _write_json_atomic(edir / "corpus-verification.json", {
            "schema": "welp.hosted-corpus-verification/1",
            **corpus_check,
        })
        scored = baseline.score_response(task, env)
        scored["termination_class"] = tclass
        scored["evidence_kind"] = profile["evidence_kind"]
        return scored

    # SECTION_REASONING (and any non-sandbox deterministic or rubric task):
    # Strictly evaluates observable final visible content; never requires or scores CoT.
    scored = baseline.score_response(task, env)
    scored["termination_class"] = tclass
    scored["evidence_kind"] = profile["evidence_kind"]
    return scored


def _persist_response_files(edir: Path, envelope: dict[str, Any], *, prefix: str = "") -> None:
    _write_json_atomic(edir / f"{prefix}response.json", envelope)
    if not prefix:
        _write_bytes_atomic(edir / "response.raw", policy.canonical(envelope) + b"\n")


def _settle_exchange(
    ledger: hosted_budget.ExpenditureLedger,
    res_id: str,
    ex: dict[str, Any],
    profile: dict[str, Any],
) -> dict[str, Any]:
    s_class = ex.get("settlement_class")
    if ex.get("ok") and ex.get("usage"):
        return ledger.settle(
            res_id,
            usage=ex["usage"],
            provider_request_id=ex.get("provider_request_id"),
        )
    if s_class == "USAGE_REPORTED" and ex.get("usage"):
        return ledger.settle(
            res_id,
            usage=ex["usage"],
            provider_request_id=ex.get("provider_request_id"),
        )
    if s_class in ("CONFIRMED_ZERO_NON_TRANSMITTED", "DOCUMENTED_NON_BILLABLE_ERROR"):
        return ledger.release_zero_charge(
            res_id,
            reason=ex.get("error_class") or s_class,
            settlement_basis="never_transmitted" if s_class == "CONFIRMED_ZERO_NON_TRANSMITTED" else "documented_non_billable_error",
            provenance="MEASURED" if s_class == "CONFIRMED_ZERO_NON_TRANSMITTED" else profile["pricing"].get("billing_policy", {}).get("provenance", "PROVIDER_REPORTED"),
            http_status=ex.get("http_status"),
            provider_request_id=ex.get("provider_request_id"),
        )
    return ledger.mark_unresolved(
        res_id,
        reason=ex.get("error_class") or "unknown_billing",
        settlement_class=s_class or "UNRESOLVED_UNKNOWN_BILLING",
        http_status=ex.get("http_status"),
        provider_request_id=ex.get("provider_request_id"),
    )


def run_hosted_advanced(
    prospective_profile: dict[str, Any],
    *,
    section: str = SECTION_CODING,
    source_baseline_campaign: Path,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    prospective_observed_identity: dict[str, Any] | None = None,
    credential_provider: hosted_transport.CredentialProvider | None = None,
    inprocess_handler=None,
    canaries: tuple[str, ...] = (),
    stop_after_units: int | None = None,
    inject_crash_stage: str | None = None,
) -> dict[str, Any]:
    """Execute or resume a Hosted Advanced section with atomic ledger, multi-turn crash recovery, and drift detection."""
    croot = Path(prospective_profile["campaign_root"])
    sdir = _section_dir(croot, section)
    if (sdir / "manifest.json").is_file():
        return status_hosted_advanced(croot, section=section)

    planned = plan_hosted_advanced(
        prospective_profile,
        section=section,
        source_baseline_campaign=source_baseline_campaign,
        source_acceptance=source_acceptance,
        source_review_source=source_review_source,
        prospective_observed_identity=prospective_observed_identity,
        canaries=canaries,
    )
    sec_spec = HOSTED_ADVANCED_SECTIONS[section]
    fixture = load_hosted_advanced_fixture(section)
    tasks_by_id = {t["id"]: t for t in fixture["tasks"]}
    planned_by_id = {u["unit_id"]: u for u in planned["planned_units"]}
    max_tok, timeout_s = _task_budget_for_section(prospective_profile, section)
    sandbox_timeout = min(timeout_s, float(sandbox.MAX_TIMEOUT_SECONDS))

    croot.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(croot, 0o700)
    except OSError:
        pass
    sdir.mkdir(parents=True, exist_ok=True)

    with store.locked(croot):
        ledger = hosted_budget.ExpenditureLedger(croot / "budget", prospective_profile)
        recovery = ledger.recover_after_crash(evidence_root=sdir / "evidence")

        cfg_path = sdir / "config.json"
        if cfg_path.is_file():
            saved_cfg = store.read_json(cfg_path)
            saved_gate_file = store.read_json(sdir / "gate.json") if (sdir / "gate.json").is_file() else None
            frozen_prof_file = store.read_json(croot / "frozen-profile.json") if (croot / "frozen-profile.json").is_file() else None
            if (
                saved_cfg.get("profile_revision") != planned["profile_revision"]
                or saved_cfg.get("methodology") != planned["methodology"]
                or saved_cfg.get("fixture_sha256") != planned["fixture_sha256"]
                or (saved_cfg.get("gate") or {}).get("gate_sha256") != planned["gate"]["gate_sha256"]
                or (saved_cfg.get("oracle_contract") not in (None, fixture.get("oracle_contract")))
            ):
                _fail("hosted.advanced.resume", "changed profile, methodology, fixture, oracle contract, or advancement gate on resume")
            if saved_gate_file is None or saved_gate_file != saved_cfg.get("gate"):
                _fail("hosted.advanced.resume", "saved gate.json was altered or substituted on resume")
            if frozen_prof_file is not None and policy.digest(frozen_prof_file) != planned["profile_revision"]:
                _fail("hosted.advanced.resume", "frozen-profile.json was altered or substituted on resume")
            config = saved_cfg
        else:
            impl_id = hosted_publication.current_implementation_identity()
            config = {
                "schema": "welp.hosted-advanced-config/1",
                "section": section,
                "methodology": planned["methodology"],
                "evaluation_family": hosted_policy.EVALUATION_FAMILY,
                "evidence_kind": prospective_profile["evidence_kind"],
                "campaign_id": prospective_profile["campaign_id"],
                "profile_id": prospective_profile["profile_id"],
                "profile_revision": planned["profile_revision"],
                "fixture_id": planned["fixture_id"],
                "fixture_sha256": planned["fixture_sha256"],
                "oracle_contract": fixture.get("oracle_contract"),
                "required_replay_assurance": sec_spec["required_replay_assurance"],
                "unit_ids": [u["unit_id"] for u in planned["planned_units"]],
                "technical_infeasible_units": list(planned["technical_infeasible_units"]),
                "started_utc": _now_utc(),
                "execution_provenance": impl_id,
                "gate": planned["gate"],
                "source_baseline_campaign_hint": str(Path(source_baseline_campaign).name),
            }
            if not (croot / "frozen-profile.json").exists():
                _write_json_atomic(croot / "frozen-profile.json", prospective_profile)
            _write_json_atomic(sdir / "profile.json", prospective_profile)
            _write_json_atomic(sdir / "fixture.json", fixture)
            _write_json_atomic(sdir / "gate.json", planned["gate"])
            _write_json_atomic(sdir / "config.json", config)

        cur_state = ledger.state()
        if cur_state.get("unresolved_ids"):
            return {
                "state": "HALTED_UNRESOLVED_FINANCIAL",
                "section": section,
                "methodology": planned["methodology"],
                "unresolved_ids": cur_state["unresolved_ids"],
                "unresolved_usd": cur_state["unresolved_usd"],
                "recovery": recovery,
            }

        cp = credential_provider or hosted_transport.CredentialProvider()
        transport = hosted_transport.HostedTransport(
            prospective_profile,
            credential_provider=cp,
            inprocess_handler=inprocess_handler,
        )
        completed = _completed_advanced_units(sdir)
        drifts_path = sdir / "identity-drift.json"
        drifts: list[dict[str, Any]] = store.read_json(drifts_path) if drifts_path.is_file() else []
        warnings_path = sdir / "identity-warnings.json"
        id_warnings: list[dict[str, Any]] = store.read_json(warnings_path) if warnings_path.is_file() else []
        baseline_obs: dict[str, Any] | None = (
            dict(prospective_observed_identity)
            if prospective_observed_identity
            else dict(planned["gate"]["continuity"]["source_identity"])
        )
        expected_model_id = (
            prospective_profile["model"].get("expected_returned_model_id")
            or prospective_profile["model"]["requested_model_id"]
        )
        section_first_obs_path = sdir / "observed-identity.json"
        section_first_obs: dict[str, Any] | None = (
            store.read_json(section_first_obs_path) if section_first_obs_path.is_file() else None
        )

        def _check_runtime_identity(uid_: str, attempt_id_: str, obs_: dict[str, Any] | None) -> list[dict[str, Any]]:
            nonlocal section_first_obs
            new_d: list[dict[str, Any]] = []
            if not isinstance(obs_, dict) or not isinstance(obs_.get("returned_model"), str) or not obs_["returned_model"].strip():
                new_d.append({
                    "unit_id": uid_,
                    "attempt_id": attempt_id_,
                    "reference": "runtime_response",
                    "field": "returned_model",
                    "expected": expected_model_id,
                    "observed": obs_.get("returned_model") if isinstance(obs_, dict) else None,
                    "reason": "missing_or_malformed_returned_model",
                    "utc": _now_utc(),
                })
                return new_d
            if expected_model_id and obs_["returned_model"] != expected_model_id:
                new_d.append({
                    "unit_id": uid_,
                    "attempt_id": attempt_id_,
                    "reference": "planned_profile",
                    "field": "returned_model",
                    "expected": expected_model_id,
                    "observed": obs_["returned_model"],
                    "utc": _now_utc(),
                })
            if section_first_obs is None:
                section_first_obs = dict(obs_)
                _write_json_atomic(section_first_obs_path, section_first_obs)
            for ref_label, ref_map in (("section_initial", section_first_obs), ("source_baseline", baseline_obs)):
                if not ref_map:
                    continue
                for field in ("returned_model", "exposed_revision"):
                    rval = ref_map.get(field)
                    oval = obs_.get(field)
                    if rval and oval and rval != oval:
                        new_d.append({
                            "unit_id": uid_,
                            "attempt_id": attempt_id_,
                            "reference": ref_label,
                            "field": field,
                            "expected": rval,
                            "observed": oval,
                            "utc": _now_utc(),
                        })
                    elif field == "exposed_revision" and ref_label == "section_initial" and rval and not oval:
                        new_d.append({
                            "unit_id": uid_,
                            "attempt_id": attempt_id_,
                            "reference": "section_initial",
                            "field": "exposed_revision",
                            "expected": rval,
                            "observed": None,
                            "reason": "exposed_revision_disappeared_mid_section",
                            "utc": _now_utc(),
                        })
                rfp = ref_map.get("system_fingerprint")
                ofp = obs_.get("system_fingerprint")
                if rfp and ofp and rfp != ofp:
                    id_warnings.append({
                        "unit_id": uid_,
                        "attempt_id": attempt_id_,
                        "reference": ref_label,
                        "field": "system_fingerprint",
                        "previous": rfp,
                        "observed": ofp,
                        "note": "Opaque system_fingerprint changed without confirmed model revision drift.",
                        "utc": _now_utc(),
                    })
                    _write_json_atomic(warnings_path, id_warnings)
            return new_d

        # Zero-duplicate-inference crash recovery for finalized attempts (single-turn or multi-turn final turn).
        res_map = cur_state.get("reservations") or {}
        for uid in config["unit_ids"]:
            if uid in completed:
                continue
            udir = sdir / "evidence" / uid
            if not udir.is_dir():
                continue
            task = tasks_by_id[uid]
            followups = list(task.get("followups") or [])
            for adir in sorted(p for p in udir.iterdir() if p.is_dir() and p.name.isdigit()):
                aid = adir.name
                rid = f"{section}-{uid}-{aid}" if not followups else f"{section}-{uid}-{aid}-t{1 + len(followups)}"
                rrec = res_map.get(rid)
                if not rrec or rrec.get("status") not in ("SETTLED", "RECONCILED"):
                    continue
                if not ((adir / "exchange.json").is_file() and (adir / "response.json").is_file()):
                    continue
                ex_saved = store.read_json(adir / "exchange.json")
                if not ex_saved.get("ok"):
                    continue
                if not (adir / "response.raw").is_file():
                    _persist_response_files(adir, store.read_json(adir / "response.json"))
                if not (adir / "financial.json").is_file():
                    _write_json_atomic(adir / "financial.json", {
                        "reservation_id": rid,
                        "reserved_usd": rrec.get("reserved_usd"),
                        "reservation_basis": rrec.get("reservation_basis"),
                        "settlement": {
                            "event": "settle",
                            "settled_usd": rrec.get("settled_usd"),
                            "recovered_on_resume": True,
                        },
                    })
                drift_hits = _check_runtime_identity(uid, aid, ex_saved.get("observed_identity"))
                if drift_hits:
                    drifts.extend(drift_hits)
                    _write_json_atomic(drifts_path, drifts)
                    return {
                        "state": "HALTED_IDENTITY_DRIFT",
                        "section": section,
                        "methodology": planned["methodology"],
                        "unit_id": uid,
                        "attempt_id": aid,
                        "drifts": drift_hits,
                        "completed_units": len(completed),
                    }
                if (adir / "score.json").is_file():
                    score = store.read_json(adir / "score.json")
                else:
                    req_saved = store.read_json(adir / "request.json") if (adir / "request.json").is_file() else {}
                    ex_full = {
                        **ex_saved,
                        "envelope": store.read_json(adir / "response.json"),
                        "usage": store.read_json(adir / "usage.json") if (adir / "usage.json").is_file() else None,
                    }
                    score = _score_hosted_section_attempt(
                        section,
                        task,
                        ex_full,
                        prospective_profile,
                        max_completion_tokens=max_tok,
                        sandbox_timeout_s=sandbox_timeout,
                        edir=adir,
                        outbound_messages=req_saved.get("messages"),
                    )
                    score["attempt_id"] = aid
                    _write_json_atomic(adir / "score.json", score)
                    if req_saved and not (adir / "context-observation.json").is_file():
                        _write_json_atomic(
                            adir / "context-observation.json",
                            hosted_context.build_general_context_observation(
                                prospective_profile, req_saved, ex_full, score
                            ),
                        )
                row = {
                    "unit_id": uid,
                    "attempt_id": aid,
                    "outcome": score["outcome"],
                    "reason": score["reason"],
                    "execution": score["execution"],
                    "completion": score["completion"],
                    "scoring": score["scoring"],
                    "limits": score["limits"],
                    "termination_class": score.get("termination_class"),
                    "utc": _now_utc(),
                }
                _append_unit_row(sdir, row)
                completed[uid] = row
                break

        executed_this_call = 0
        for uid in config["unit_ids"]:
            if uid in completed:
                continue
            if stop_after_units is not None and executed_this_call >= stop_after_units:
                return {
                    "state": "INTERRUPTED",
                    "section": section,
                    "methodology": planned["methodology"],
                    "completed_units": len(completed),
                    "total_units": len(config["unit_ids"]),
                    "recovery": recovery,
                }

            task = tasks_by_id[uid]
            pinfo = planned_by_id[uid]

            # Honest zero-dispatch NOT_RUN for oversized Long Context bands:
            # strictly distinguishes demonstrable TECHNICAL_INFEASIBLE_NOT_RUN from
            # operational-heuristic ESTIMATED_HEADROOM_NOT_RUN (never proving incapability from a byte heuristic!)
            if pinfo.get("plan_status") in ("TECHNICAL_INFEASIBLE_NOT_RUN", "ESTIMATED_HEADROOM_NOT_RUN"):
                skip_reason = str(pinfo["plan_status"])
                attempt_id = _next_attempt_id(sdir, uid)
                edir = sdir / "evidence" / uid / attempt_id
                edir.mkdir(parents=True, exist_ok=True)
                ctx_adm = planned["context_admission"]["units"][uid]
                _write_json_atomic(edir / "geometry-infeasible.json", {
                    "schema": "welp.hosted-context-infeasible/1",
                    "unit_id": uid,
                    "section": section,
                    "outcome": "NOT_RUN",
                    "reason": skip_reason,
                    "demonstrable_technical_infeasibility": bool(ctx_adm.get("demonstrable_technical_infeasibility")),
                    "proves_provider_incapability": bool(ctx_adm.get("proves_provider_incapability")),
                    "infeasibility_basis": ctx_adm.get("infeasibility_basis"),
                    "block_reasons": ctx_adm.get("block_reasons") or [],
                    "context_admission": ctx_adm,
                    "utc": _now_utc(),
                })
                score = {
                    **policy.derive_outcome("NOT_RUN", "NOT_APPLICABLE", "NOT_APPLICABLE", "NONE"),
                    "reason": skip_reason,
                    "termination_class": "NOT_APPLICABLE",
                    "evidence_kind": prospective_profile["evidence_kind"],
                    "attempt_id": attempt_id,
                }
                _write_json_atomic(edir / "score.json", score)
                row = {
                    "unit_id": uid,
                    "attempt_id": attempt_id,
                    "outcome": score["outcome"],
                    "reason": score["reason"],
                    "execution": score["execution"],
                    "completion": score["completion"],
                    "scoring": score["scoring"],
                    "limits": score["limits"],
                    "termination_class": "NOT_APPLICABLE",
                    "utc": _now_utc(),
                }
                _append_unit_row(sdir, row)
                completed[uid] = row
                executed_this_call += 1
                continue

            followups = list(task.get("followups") or [])

            # Check if a multi-turn unit has an already-settled Turn 1 waiting for Turn 2 (zero duplicate inference!)
            resumed_edir: Path | None = None
            resumed_aid: str | None = None
            if followups:
                udir = sdir / "evidence" / uid
                if udir.is_dir():
                    for cand in sorted(p for p in udir.iterdir() if p.is_dir() and p.name.isdigit()):
                        t1_rid = f"{section}-{uid}-{cand.name}-t1"
                        t1_rec = res_map.get(t1_rid)
                        if (
                            t1_rec
                            and t1_rec.get("status") in ("SETTLED", "RECONCILED")
                            and (cand / "turn-01-exchange.json").is_file()
                            and (cand / "turn-01-response.json").is_file()
                            and not (cand / "turn-02-dispatch.json").is_file()
                        ):
                            resumed_edir = cand
                            resumed_aid = cand.name
                            break

            attempt_id = resumed_aid if resumed_aid is not None else _next_attempt_id(sdir, uid)
            edir = resumed_edir if resumed_edir is not None else (sdir / "evidence" / uid / attempt_id)
            edir.mkdir(parents=True, exist_ok=True)

            if not followups:
                # Single-turn execution path (Coding, single-turn Reasoning, Long Context)
                res_id = f"{section}-{uid}-{attempt_id}"
                req_body = _build_outbound_request(
                    prospective_profile, task["messages"], max_completion_tokens=max_tok
                )
                hosted_policy.validate_external_input_safety(req_body, field=f"dispatch.{uid}", canaries=canaries)
                _write_json_atomic(edir / "request.json", req_body)

                if inject_crash_stage == f"before_reserve:{uid}":
                    return {"state": "INTERRUPTED", "section": section, "crash_stage": inject_crash_stage, "completed_units": len(completed)}

                res = ledger.reserve(
                    res_id,
                    unit_id=uid,
                    exchange_kind=sec_spec["exchange_kind"],
                    request_body=req_body,
                    max_completion_tokens=max_tok,
                    max_reasoning_tokens=prospective_profile["budgets"].get("max_reasoning_tokens"),
                )
                if inject_crash_stage == f"after_reserve:{uid}":
                    return {"state": "INTERRUPTED", "section": section, "crash_stage": inject_crash_stage, "completed_units": len(completed)}

                req_sha = policy.digest(req_body)
                ledger.mark_dispatched(res_id, request_sha256=req_sha)
                _write_json_atomic(edir / "dispatch.json", {
                    "reservation_id": res_id,
                    "unit_id": uid,
                    "attempt_id": attempt_id,
                    "request_sha256": req_sha,
                    "dispatched_utc": _now_utc(),
                })
                if inject_crash_stage == f"after_dispatch:{uid}":
                    return {"state": "INTERRUPTED", "section": section, "crash_stage": inject_crash_stage, "completed_units": len(completed)}

                ex = transport.send_chat(req_body, timeout_seconds=timeout_s, stream=False)
                if inject_crash_stage == f"after_response_before_evidence:{uid}":
                    return {"state": "INTERRUPTED", "section": section, "crash_stage": inject_crash_stage, "completed_units": len(completed)}

                ex_meta = {k: v for k, v in ex.items() if k not in ("envelope", "raw_text", "sse_events")}
                ex_meta["reservation_id"] = res_id
                _write_json_atomic(edir / "exchange.json", ex_meta)
                if ex.get("envelope") is not None:
                    _persist_response_files(edir, ex["envelope"])
                if ex.get("usage") is not None:
                    _write_json_atomic(edir / "usage.json", ex["usage"])
                if ex.get("timings") is not None:
                    _write_json_atomic(edir / "timings.json", ex["timings"])

                if inject_crash_stage == f"after_response_before_settle:{uid}":
                    return {"state": "INTERRUPTED", "section": section, "crash_stage": inject_crash_stage, "completed_units": len(completed)}

                settlement_rec = _settle_exchange(ledger, res_id, ex, prospective_profile)
                if inject_crash_stage == f"after_settle_before_financial:{uid}":
                    return {"state": "INTERRUPTED", "section": section, "crash_stage": inject_crash_stage, "completed_units": len(completed)}

                _write_json_atomic(edir / "financial.json", {
                    "reservation_id": res_id,
                    "reserved_usd": res["reserved_usd"],
                    "reservation_basis": res["reservation_basis"],
                    "settlement": settlement_rec,
                })
                if settlement_rec.get("event") == "unresolved":
                    return {
                        "state": "HALTED_UNRESOLVED_FINANCIAL",
                        "section": section,
                        "methodology": planned["methodology"],
                        "unit_id": uid,
                        "attempt_id": attempt_id,
                        "reservation_id": res_id,
                        "unresolved_usd": ledger.state()["unresolved_usd"],
                    }
                if ex.get("ok"):
                    new_drifts = _check_runtime_identity(uid, attempt_id, ex.get("observed_identity"))
                    if new_drifts:
                        drifts.extend(new_drifts)
                        _write_json_atomic(drifts_path, drifts)
                        return {
                            "state": "HALTED_IDENTITY_DRIFT",
                            "section": section,
                            "methodology": planned["methodology"],
                            "unit_id": uid,
                            "attempt_id": attempt_id,
                            "drifts": new_drifts,
                            "completed_units": len(completed),
                        }
                final_req_body = req_body
                final_ex = ex
            else:
                # Multi-turn execution path (e.g. advanced-revision-01 in hosted-reasoning-advanced/1)
                conversation = copy.deepcopy(task["messages"])
                turn_financials: list[dict[str, Any]] = []
                total_turns = 1 + len(followups)
                final_req_body = None
                final_ex = None

                for t_idx in range(1, total_turns + 1):
                    t_prefix = f"turn-{t_idx:02d}-"
                    t_rid = f"{section}-{uid}-{attempt_id}-t{t_idx}"

                    if t_idx == 1 and resumed_edir is not None:
                        # Reuse already-settled Turn 1 without re-dispatching
                        t1_req = store.read_json(edir / "turn-01-request.json")
                        t1_ex_meta = store.read_json(edir / "turn-01-exchange.json")
                        t1_env = store.read_json(edir / "turn-01-response.json")
                        t1_usage = store.read_json(edir / "turn-01-usage.json") if (edir / "turn-01-usage.json").is_file() else None
                        t1_ex = {**t1_ex_meta, "envelope": t1_env, "usage": t1_usage}
                        t1_fin = (
                            store.read_json(edir / "turn-01-financial.json")
                            if (edir / "turn-01-financial.json").is_file()
                            else {"reservation_id": t_rid, "settlement": {"event": "settle", "recovered_on_resume": True}}
                        )
                        turn_financials.append({"turn": 1, **t1_fin})
                        new_drifts = _check_runtime_identity(uid, attempt_id, t1_ex.get("observed_identity"))
                        if new_drifts:
                            drifts.extend(new_drifts)
                            _write_json_atomic(drifts_path, drifts)
                            return {
                                "state": "HALTED_IDENTITY_DRIFT",
                                "section": section,
                                "methodology": planned["methodology"],
                                "unit_id": uid,
                                "attempt_id": attempt_id,
                                "drifts": new_drifts,
                                "completed_units": len(completed),
                            }
                        final_req_body = t1_req
                        final_ex = t1_ex
                        t1_term = hosted_runner.classify_completion_termination(
                            prospective_profile, t1_env, t1_usage or {}, max_tok
                        )
                        if t1_term["termination_class"] != "NORMAL_STOP":
                            break
                        asst_text = (t1_env["choices"][0]["message"].get("content") or "")
                        conversation.append({"role": "assistant", "content": asst_text})
                        conversation.append(copy.deepcopy(followups[0]))
                        continue

                    t_req = _build_outbound_request(
                        prospective_profile, conversation, max_completion_tokens=max_tok
                    )
                    hosted_policy.validate_external_input_safety(t_req, field=f"dispatch.{uid}.t{t_idx}", canaries=canaries)
                    _write_json_atomic(edir / f"{t_prefix}request.json", t_req)

                    t_res = ledger.reserve(
                        t_rid,
                        unit_id=uid,
                        exchange_kind=f"{sec_spec['exchange_kind']}_t{t_idx}",
                        request_body=t_req,
                        max_completion_tokens=max_tok,
                        max_reasoning_tokens=prospective_profile["budgets"].get("max_reasoning_tokens"),
                    )
                    t_sha = policy.digest(t_req)
                    ledger.mark_dispatched(t_rid, request_sha256=t_sha)
                    _write_json_atomic(edir / f"{t_prefix}dispatch.json", {
                        "turn": t_idx,
                        "reservation_id": t_rid,
                        "unit_id": uid,
                        "attempt_id": attempt_id,
                        "request_sha256": t_sha,
                        "dispatched_utc": _now_utc(),
                    })

                    t_ex = transport.send_chat(t_req, timeout_seconds=timeout_s, stream=False)
                    t_meta = {k: v for k, v in t_ex.items() if k not in ("envelope", "raw_text", "sse_events")}
                    t_meta["reservation_id"] = t_rid
                    t_meta["turn"] = t_idx
                    _write_json_atomic(edir / f"{t_prefix}exchange.json", t_meta)
                    if t_ex.get("envelope") is not None:
                        _persist_response_files(edir, t_ex["envelope"], prefix=t_prefix)
                    if t_ex.get("usage") is not None:
                        _write_json_atomic(edir / f"{t_prefix}usage.json", t_ex["usage"])
                    if t_ex.get("timings") is not None:
                        _write_json_atomic(edir / f"{t_prefix}timings.json", t_ex["timings"])

                    t_settle = _settle_exchange(ledger, t_rid, t_ex, prospective_profile)
                    t_fin = {
                        "turn": t_idx,
                        "reservation_id": t_rid,
                        "reserved_usd": t_res["reserved_usd"],
                        "reservation_basis": t_res["reservation_basis"],
                        "settlement": t_settle,
                    }
                    _write_json_atomic(edir / f"{t_prefix}financial.json", t_fin)
                    turn_financials.append(t_fin)

                    if t_settle.get("event") == "unresolved":
                        return {
                            "state": "HALTED_UNRESOLVED_FINANCIAL",
                            "section": section,
                            "methodology": planned["methodology"],
                            "unit_id": uid,
                            "attempt_id": attempt_id,
                            "reservation_id": t_rid,
                            "unresolved_usd": ledger.state()["unresolved_usd"],
                        }

                    if t_ex.get("ok"):
                        new_drifts = _check_runtime_identity(uid, attempt_id, t_ex.get("observed_identity"))
                        if new_drifts:
                            drifts.extend(new_drifts)
                            _write_json_atomic(drifts_path, drifts)
                            return {
                                "state": "HALTED_IDENTITY_DRIFT",
                                "section": section,
                                "methodology": planned["methodology"],
                                "unit_id": uid,
                                "attempt_id": attempt_id,
                                "drifts": new_drifts,
                                "completed_units": len(completed),
                            }

                    final_req_body = t_req
                    final_ex = t_ex

                    if t_idx < total_turns:
                        if not t_ex.get("ok"):
                            break
                        t_env = copy.deepcopy(t_ex["envelope"])
                        if t_ex.get("provider_termination") and "provider_termination" not in t_env:
                            t_env["provider_termination"] = t_ex["provider_termination"]
                        t_term = hosted_runner.classify_completion_termination(
                            prospective_profile, t_env, t_ex.get("usage") or {}, max_tok
                        )
                        if t_term["termination_class"] != "NORMAL_STOP":
                            break
                        if inject_crash_stage == f"after_turn1_before_turn2:{uid}":
                            return {
                                "state": "INTERRUPTED",
                                "section": section,
                                "crash_stage": inject_crash_stage,
                                "completed_units": len(completed),
                            }
                        asst_text = (t_env["choices"][0]["message"].get("content") or "")
                        conversation.append({"role": "assistant", "content": asst_text})
                        conversation.append(copy.deepcopy(followups[t_idx - 1]))

                # Persist final-turn canonical files for uniform scoring, review packet, and replay
                assert final_req_body is not None and final_ex is not None
                _write_json_atomic(edir / "request.json", final_req_body)
                f_meta = {k: v for k, v in final_ex.items() if k not in ("envelope", "raw_text", "sse_events")}
                f_meta["reservation_id"] = turn_financials[-1]["reservation_id"]
                f_meta["turns_executed"] = len(turn_financials)
                _write_json_atomic(edir / "exchange.json", f_meta)
                if final_ex.get("envelope") is not None:
                    _persist_response_files(edir, final_ex["envelope"])
                if final_ex.get("usage") is not None:
                    _write_json_atomic(edir / "usage.json", final_ex["usage"])
                if final_ex.get("timings") is not None:
                    _write_json_atomic(edir / "timings.json", final_ex["timings"])
                _write_json_atomic(edir / "financial.json", {
                    "reservation_id": turn_financials[-1]["reservation_id"],
                    "turns": turn_financials,
                })

            score = _score_hosted_section_attempt(
                section,
                task,
                final_ex,
                prospective_profile,
                max_completion_tokens=max_tok,
                sandbox_timeout_s=sandbox_timeout,
                edir=edir,
                outbound_messages=final_req_body.get("messages"),
            )
            score["attempt_id"] = attempt_id
            _write_json_atomic(edir / "score.json", score)
            _write_json_atomic(
                edir / "context-observation.json",
                hosted_context.build_general_context_observation(prospective_profile, final_req_body, final_ex, score),
            )

            if inject_crash_stage == f"after_score_before_units:{uid}":
                return {"state": "INTERRUPTED", "section": section, "crash_stage": inject_crash_stage, "completed_units": len(completed)}

            row = {
                "unit_id": uid,
                "attempt_id": attempt_id,
                "outcome": score["outcome"],
                "reason": score["reason"],
                "execution": score["execution"],
                "completion": score["completion"],
                "scoring": score["scoring"],
                "limits": score["limits"],
                "termination_class": score.get("termination_class"),
                "utc": _now_utc(),
            }
            _append_unit_row(sdir, row)
            completed[uid] = row
            executed_this_call += 1

        return {
            "state": "COMPLETED_PARTIAL" if config.get("technical_infeasible_units") else "COMPLETED",
            "section": section,
            "methodology": planned["methodology"],
            "completed_units": len(completed),
            "total_units": len(config["unit_ids"]),
            "technical_infeasible_units": list(config.get("technical_infeasible_units") or []),
            "recovery": recovery,
        }


def resume_hosted_advanced(
    campaign_root: Path,
    *,
    section: str = SECTION_CODING,
    source_baseline_campaign: Path,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    prospective_observed_identity: dict[str, Any] | None = None,
    credential_provider: hosted_transport.CredentialProvider | None = None,
    inprocess_handler=None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    croot = Path(campaign_root)
    sdir = _section_dir(croot, section)
    if not (sdir / "profile.json").is_file():
        _fail("hosted.advanced.resume", f"no resumable {section} profile found in {croot}")
    profile = store.read_json(sdir / "profile.json")
    return run_hosted_advanced(
        profile,
        section=section,
        source_baseline_campaign=source_baseline_campaign,
        source_acceptance=source_acceptance,
        source_review_source=source_review_source,
        prospective_observed_identity=prospective_observed_identity,
        credential_provider=credential_provider,
        inprocess_handler=inprocess_handler,
        canaries=canaries,
    )


def status_hosted_advanced(campaign_root: Path, *, section: str = SECTION_CODING) -> dict[str, Any]:
    croot = Path(campaign_root)
    sdir = _section_dir(croot, section)
    if not (sdir / "config.json").is_file():
        return {"section": section, "state": "NOT_STARTED", "completed_units": 0}
    cfg = store.read_json(sdir / "config.json")
    prof = store.read_json(sdir / "profile.json")
    completed = _completed_advanced_units(sdir)
    ledger_state = hosted_budget.reconstruct_ledger(
        croot / "budget" / "ledger.jsonl", prof["authorization"], prof["pricing"]
    )
    finalized = (sdir / "manifest.json").is_file()
    drifts = store.read_json(sdir / "identity-drift.json") if (sdir / "identity-drift.json").is_file() else []
    infeasible = list(cfg.get("technical_infeasible_units") or [])
    if finalized:
        st = "FINALIZED"
    elif drifts:
        st = "HALTED_IDENTITY_DRIFT"
    elif ledger_state.get("unresolved_ids"):
        st = "HALTED_UNRESOLVED_FINANCIAL"
    elif len(completed) >= len(cfg["unit_ids"]):
        st = "COMPLETED_PARTIAL_UNSEALED" if infeasible else "COMPLETED_UNSEALED"
    else:
        st = "IN_PROGRESS"
    return {
        "section": section,
        "methodology": cfg["methodology"],
        "state": st,
        "finalized": finalized,
        "completed_units": len(completed),
        "total_units": len(cfg["unit_ids"]),
        "technical_infeasible_units": infeasible,
        "pending_units": [u for u in cfg["unit_ids"] if u not in completed],
        "budget_settled_usd": ledger_state["settled_usd"],
        "budget_unresolved_usd": ledger_state["unresolved_usd"],
        "identity_drifts": drifts,
    }


# ---------------------------------------------------------------------------
# Blinded 15-case v2 qualitative review support for Hosted Advanced sections
# ---------------------------------------------------------------------------

def _advanced_pending_packets(sdir: Path) -> list[dict[str, Any]]:
    fixture = store.read_json(sdir / "fixture.json")
    completed = _completed_advanced_units(sdir)
    packets: list[dict[str, Any]] = []
    for task in fixture["tasks"]:
        uid = task["id"]
        row = completed.get(uid)
        if not row:
            continue
        edir = sdir / "evidence" / uid / row["attempt_id"]
        if not (edir / "score.json").is_file():
            continue
        score = store.read_json(edir / "score.json")
        if review.required(task, score):
            if not (edir / "response.raw").is_file() and (edir / "response.json").is_file():
                _persist_response_files(edir, store.read_json(edir / "response.json"))
            target = review.packet(sdir, task, score)
            packets.append({
                "unit_id": uid,
                "task": task,
                "packet_sha256": policy.digest(target),
                "packet": target,
            })
    return packets


def _advanced_identity_markers(sdir: Path) -> set[str]:
    profile = store.read_json(sdir / "profile.json")
    terms = {
        sdir.name,
        sdir.parent.parent.name,
        profile["campaign_id"],
        profile["profile_id"],
        profile["provider"]["id"],
        profile["provider"]["name"],
        profile["model"]["model_key"],
        profile["model"]["requested_model_id"],
    }
    return {t for t in terms if isinstance(t, str) and len(t) >= 4}


def export_hosted_advanced_reviews(
    campaign_root: Path,
    destination: Path,
    *,
    section: str = SECTION_REASONING,
) -> dict[str, Any]:
    """Export anonymous blinded reviewer transport packets for a Hosted Advanced section (15-case v2 calibration)."""
    sdir = _section_dir(Path(campaign_root), section)
    if not (sdir / "config.json").is_file():
        _fail("hosted.advanced.review_export", f"section {section!r} not initialized")
    targets = _advanced_pending_packets(sdir)
    markers = _advanced_identity_markers(sdir)
    projected = []
    attribution = {}
    ctx_defs: dict[str, dict[str, Any]] = {}
    task_defs: dict[str, dict[str, Any]] = {}

    for target in targets:
        proj = review.projection(target, markers=tuple(markers))
        rid = proj["review_id"]
        projected.append(proj)
        attribution[rid] = {
            "unit_id": target["unit_id"],
            "attempt_id": target["packet"]["binding"]["attempt_id"],
            "packet_sha256": target["packet_sha256"],
        }
        task = target["task"]
        cdef = review._definitions_for_task(task)
        if cdef is not None:
            c_sha = policy.digest(cdef)
            ctx_defs[rid] = {**cdef, review.DEFINITIONS_DIGEST_KEY: c_sha}
            attribution[rid][review.DEFINITIONS_DIGEST_KEY] = c_sha
        tdef = review._task_review_definitions_for_task(task)
        if tdef is not None:
            t_sha = policy.digest(tdef)
            task_defs[rid] = {**tdef, review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY: t_sha}
            attribution[rid][review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY] = t_sha

    transport_doc: dict[str, Any] = {
        "schema_version": 1,
        "rubric_contract": review.RUBRIC,
        "qualification_fixture": "fixtures/review/qualitative-qualification-v2.json",
        "qualification_fixture_sha256": policy.file_sha(review.QUALIFICATION_V2),
        "evidence_review_criteria": list(review.EVIDENCE_REVIEW_CRITERIA),
        "operating_instruction": review.OPERATING_INSTRUCTION,
        "packets": projected,
    }
    if ctx_defs:
        transport_doc[review.DEFINITIONS_KEY] = ctx_defs
    if task_defs:
        transport_doc[review.TASK_REVIEW_DEFINITIONS_KEY] = task_defs

    dest = Path(destination)
    store.put_json(dest, transport_doc)
    try:
        os.chmod(dest, 0o600)
    except OSError:
        pass
    return {
        "section": section,
        "transport": str(dest),
        "pending_count": len(projected),
        "attribution": attribution,
    }


def _validate_hosted_advanced_review_packages(sdir: Path, accepting: dict[str, Any] | None = None) -> dict[str, list[dict[str, Any]]]:
    targets = _advanced_pending_packets(sdir)
    by_ref = {review.reference(t["packet_sha256"]): t for t in targets}
    by_unit = {t["unit_id"]: t for t in targets}

    expected_ctx_sha: dict[str, str] = {}
    expected_task_sha: dict[str, str] = {}
    for target in targets:
        task = target["task"]
        uid = target["unit_id"]
        cdef = review._definitions_for_task(task)
        if cdef is not None:
            expected_ctx_sha[uid] = policy.digest(cdef)
        tdef = review._task_review_definitions_for_task(task)
        if tdef is not None:
            expected_task_sha[uid] = policy.digest(tdef)

    rev_dir = sdir / "reviews"
    packages = [store.read_json(p) for p in sorted(rev_dir.glob("*.json"))] if rev_dir.is_dir() else []
    if accepting is not None:
        packages.append(accepting)

    judgments: dict[str, list[dict[str, Any]]] = {}
    for pkg in packages:
        if not isinstance(pkg, dict) or pkg.get("schema_version") != 1:
            _fail("review.package", "schema_version 1 object required")
        reviewer = pkg.get("reviewer")
        review.validate_reviewer(reviewer, require_v2=True)
        entries = pkg.get("reviews")
        if not isinstance(entries, list) or not entries:
            _fail("review.package", "non-empty reviews list required")
        for j in entries:
            if not isinstance(j, dict):
                _fail("review.entry", "review judgment must be an object")
            review._reject_private(
                j, "review.submission", review.SUBMISSION_KEYS,
                content_keys=review.REVIEW_CONTENT_KEYS,
            )
            rid = j.get("review_id")
            uid = j.get("unit_id")
            target = by_ref.get(rid) if rid else by_unit.get(uid)
            if target is None or j.get("packet_sha256") != target["packet_sha256"]:
                _fail("review.bound", "judgment does not match a pending packet_sha256")
            tuid = target["unit_id"]
            if tuid in expected_ctx_sha and j.get(review.DEFINITIONS_DIGEST_KEY) != expected_ctx_sha[tuid]:
                _fail("review.definitions", f"{tuid!r} missing exact {review.DEFINITIONS_DIGEST_KEY}")
            if tuid in expected_task_sha and j.get(review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY) != expected_task_sha[tuid]:
                _fail("review.definitions", f"{tuid!r} missing exact {review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY}")
            review._verdict(j, target["packet"]["visible_answer"])
            judgments.setdefault(tuid, []).append({**j, "reviewer_id": reviewer["id"]})
    return judgments


def extract_advanced_review_bindings(campaign_root: Path, section: str) -> dict[str, Any]:
    """Extract canonical anonymized review package & calibration bindings from a Hosted Advanced section."""
    sdir = _section_dir(Path(campaign_root), section)
    targets = _advanced_pending_packets(sdir)
    required_units = sorted(t["unit_id"] for t in targets)
    rev_dir = sdir / "reviews"
    pkg_files = sorted(rev_dir.glob("*.json")) if rev_dir.is_dir() else []
    pkg_shas = [policy.file_sha(p) for p in pkg_files]
    cal_shas: set[str] = set()
    for p in pkg_files:
        pkg = store.read_json(p)
        q = (pkg.get("reviewer") or {}).get("qualification") or {}
        if isinstance(q.get("fixture_sha256"), str):
            cal_shas.add(q["fixture_sha256"])

    judgments = _validate_hosted_advanced_review_packages(sdir) if pkg_files else {}
    packet_bindings: dict[str, dict[str, Any]] = {}
    for uid in required_units:
        decs = judgments.get(uid) or []
        if not decs:
            continue
        last = decs[-1]
        entry: dict[str, Any] = {
            "packet_sha256": last.get("packet_sha256"),
            "disposition": last.get("disposition"),
        }
        if last.get(review.DEFINITIONS_DIGEST_KEY) is not None:
            entry[review.DEFINITIONS_DIGEST_KEY] = last[review.DEFINITIONS_DIGEST_KEY]
        if last.get(review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY) is not None:
            entry[review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY] = last[review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY]
        packet_bindings[uid] = entry

    pending_units = [u for u in required_units if u not in packet_bindings]
    cal_sha: str | None = sorted(cal_shas)[0] if len(cal_shas) == 1 else (
        policy.digest(sorted(cal_shas)) if cal_shas else None
    )
    binding_payload = {
        "required_units": required_units,
        "review_package_sha256s": pkg_shas,
        "calibration_fixture_sha256": cal_sha,
        "packet_bindings": packet_bindings,
    }
    return {
        "required_units": required_units,
        "pending_units": pending_units,
        "review_complete": len(pending_units) == 0,
        "review_package_sha256s": pkg_shas,
        "calibration_fixture_sha256": cal_sha,
        "packet_bindings": packet_bindings,
        "review_binding_sha256": policy.digest(binding_payload),
    }


def _apply_review_to_score(task: dict[str, Any], score: dict[str, Any], judgments: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    eff = dict(score)
    if review.required(task, score):
        decs = judgments.get(task["id"], [])
        disp = decs[0]["disposition"] if decs else "NOT_EVALUABLE"
        if len(decs) == 2:
            disp = decs[1]["disposition"] if (
                decs[0]["disposition"] == "NOT_EVALUABLE" or decs[0]["disposition"] == decs[1]["disposition"]
            ) else "NOT_EVALUABLE"
        mechanical = (score.get("record") or {}).get("mechanical_pass", True)
        if disp == "PASS" and mechanical is False:
            disp = "FAIL"
        facets = policy.derive_outcome(
            "VALID", "COMPLETE",
            {"PASS": "SCORED_PASS", "FAIL": "SCORED_FAIL", "NOT_EVALUABLE": "NOT_SCOREABLE"}[disp],
            "NONE",
        )
        eff.update(facets)
        eff["reason"] = "REVIEWED_" + disp if decs else "RUBRIC_INDETERMINATE"
    return eff


def _aggregate_section_usage(sdir: Path) -> dict[str, Any]:
    """Sum token usage across all unique API dispatches (avoiding double-counting multi-turn final copies)."""
    pt = ct = rt = cached = 0
    exchanges = 0
    ev_root = sdir / "evidence"
    if ev_root.is_dir():
        for udir in sorted(p for p in ev_root.iterdir() if p.is_dir()):
            for adir in sorted(p for p in udir.iterdir() if p.is_dir() and p.name.isdigit()):
                turn_usages = sorted(adir.glob("turn-*-usage.json"))
                targets = turn_usages if turn_usages else ([adir / "usage.json"] if (adir / "usage.json").is_file() else [])
                for upath in targets:
                    u = store.read_json(upath)
                    if not u or u.get("prompt_tokens") is None:
                        continue
                    exchanges += 1
                    pt += int(u.get("prompt_tokens") or 0)
                    ct += int(u.get("completion_tokens") or 0)
                    cached += int(u.get("cached_tokens") or 0)
                    if isinstance(u.get("reasoning_tokens"), int):
                        rt += u["reasoning_tokens"]
    non_reas = max(0, ct - rt)
    return {
        "metered_exchanges": exchanges,
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "total_tokens": pt + ct,
        "cached_tokens": cached,
        "reasoning_tokens": rt,
        "derived_non_reasoning_completion_tokens": non_reas,
        "derived_non_reasoning_completion_provenance": "DERIVED",
        "provenance": "PROVIDER_REPORTED",
    }


def _section_limitations(section: str, cfg: dict[str, Any], gate: dict[str, Any], not_run_tech: int) -> list[str]:
    base = [
        f"Section {section} ({cfg['methodology']}) is an independent Hosted API Advanced section; outcomes are never merged into the 58-capability hosted-baseline/1 denominator.",
        f"Deployment continuity classification: {gate['continuity']['classification']} — {gate['continuity']['reason']}",
        "Backend hardware, weights, parameter count, quantization, inference engine, and tokenizer remain UNKNOWN.",
    ]
    if section == SECTION_CODING:
        base.append(
            "Untrusted model submissions are evaluated strictly inside the isolated bwrap sandbox (welp-sandbox-isolated-oracle/1); hidden tests are never transmitted to the provider."
        )
    elif section == SECTION_REASONING:
        base.append(
            "Reasoning tasks score ONLY the observable final answer on the scored exchange; internal reasoning traces or chain-of-thought are never required or scored."
        )
    elif section == SECTION_LONG_CONTEXT:
        base.append(
            "Long-context task sizes are deterministic UTF-8 byte bands (48/48/72/128 KiB); native rendered token occupancy and maximum usable context ceiling remain UNKNOWN unless independently verified."
        )
        if not_run_tech > 0:
            base.append(
                f"Partial technical infeasibility: {not_run_tech} band(s) exceeded the provider's declared context geometry and are explicitly recorded as TECHNICAL_INFEASIBLE_NOT_RUN rather than model FAIL."
            )
    return base


def report_hosted_advanced(
    campaign_root: Path,
    *,
    section: str = SECTION_CODING,
    reviews: Path | None = None,
    finalize: bool = True,
) -> dict[str, Any]:
    """Generate section summary, Markdown report, optional blinded review import, and immutable SHA-256 manifest."""
    croot = Path(campaign_root)
    sdir = _section_dir(croot, section)
    if not (sdir / "config.json").is_file():
        _fail("hosted.advanced.report", f"section {section!r} has not been initialized")
    if reviews is not None:
        if (sdir / "manifest.json").exists():
            _fail("hosted.advanced.reviews", f"section {section!r} is already finalized; cannot import reviews")
        pkg = store.read_json(Path(reviews))
        _validate_hosted_advanced_review_packages(sdir, accepting=pkg)
        rev_dir = sdir / "reviews"
        rev_dir.mkdir(parents=True, exist_ok=True)
        dest = rev_dir / f"{policy.digest(pkg)}.json"
        if not dest.exists():
            store.put_json(dest, pkg)

    cfg = store.read_json(sdir / "config.json")
    profile = store.read_json(sdir / "profile.json")
    fixture = store.read_json(sdir / "fixture.json")
    gate = store.read_json(sdir / "gate.json")
    completed = _completed_advanced_units(sdir)
    judgments = _validate_hosted_advanced_review_packages(sdir) if (sdir / "reviews").is_dir() else {}

    p_cnt = f_cnt = bl_cnt = ind_cnt = inv_cnt = nrt_cnt = nre_cnt = 0
    unit_summaries: dict[str, dict[str, Any]] = {}
    for task in fixture["tasks"]:
        uid = task["id"]
        row = completed.get(uid)
        if row is None:
            unit_summaries[uid] = {
                **policy.derive_outcome("NOT_RUN", "NOT_APPLICABLE", "NOT_APPLICABLE", "NONE"),
                "reason": "NOT_ATTEMPTED",
                "attempt_id": None,
            }
            continue
        edir = sdir / "evidence" / uid / row["attempt_id"]
        sc = _apply_review_to_score(task, store.read_json(edir / "score.json"), judgments)
        unit_summaries[uid] = {
            "attempt_id": row["attempt_id"],
            "outcome": sc["outcome"],
            "reason": sc["reason"],
            "execution": sc["execution"],
            "completion": sc["completion"],
            "scoring": sc["scoring"],
            "limits": sc["limits"],
            "termination_class": sc.get("termination_class"),
        }
        out = sc["outcome"]
        if out == "PASS":
            p_cnt += 1
        elif out == "FAIL":
            f_cnt += 1
        elif out == "NOT_RUN" and sc.get("reason") == "TECHNICAL_INFEASIBLE_NOT_RUN":
            nrt_cnt += 1
        elif out == "NOT_RUN" and sc.get("reason") == "ESTIMATED_HEADROOM_NOT_RUN":
            nre_cnt += 1
        elif out == "NOT_EVALUABLE" and sc.get("reason") == "BUDGET_LIMITED":
            bl_cnt += 1
        elif out == "NOT_EVALUABLE":
            ind_cnt += 1
        else:
            inv_cnt += 1

    ledger_state = hosted_budget.reconstruct_ledger(
        croot / "budget" / "ledger.jsonl", profile["authorization"], profile["pricing"]
    )
    usage = _aggregate_section_usage(sdir)
    obs_id = store.read_json(sdir / "observed-identity.json") if (sdir / "observed-identity.json").is_file() else None
    drifts = store.read_json(sdir / "identity-drift.json") if (sdir / "identity-drift.json").is_file() else []
    id_warnings = store.read_json(sdir / "identity-warnings.json") if (sdir / "identity-warnings.json").is_file() else []
    ctx_obs: dict[str, Any] = {}
    for task in fixture["tasks"]:
        uid = task["id"]
        row = completed.get(uid)
        if row:
            cpath = sdir / "evidence" / uid / row["attempt_id"] / "context-observation.json"
            if cpath.is_file():
                ctx_obs[uid] = store.read_json(cpath)
            elif (sdir / "evidence" / uid / row["attempt_id"] / "geometry-infeasible.json").is_file():
                ctx_obs[uid] = store.read_json(sdir / "evidence" / uid / row["attempt_id"] / "geometry-infeasible.json")

    rev_bindings = extract_advanced_review_bindings(croot, section)
    prov_conf_avail = bool(ledger_state.get("provider_confirmed_billing_available"))
    planned_n = len(fixture["tasks"])
    measured_n = sum(1 for u in unit_summaries.values() if u.get("execution") == "VALID")
    if len(completed) < planned_n:
        coverage_status = "INCOMPLETE"
    elif nre_cnt > 0:
        coverage_status = "PARTIAL_ESTIMATED_HEADROOM"
    elif nrt_cnt > 0:
        coverage_status = "PARTIAL_TECHNICAL_INFEASIBLE"
    else:
        coverage_status = "COMPLETE"

    summary = {
        "schema": SECTION_SUMMARY_SCHEMA,
        "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        "section": section,
        "methodology": cfg["methodology"],
        "evidence_kind": profile["evidence_kind"],
        "publication_disposition": profile["publication_disposition"],
        "campaign_id": profile["campaign_id"],
        "profile_id": profile["profile_id"],
        "profile_revision": cfg["profile_revision"],
        "fixture_id": cfg["fixture_id"],
        "fixture_sha256": cfg["fixture_sha256"],
        "oracle_contract": fixture.get("oracle_contract"),
        "required_replay_assurance": HOSTED_ADVANCED_SECTIONS[section]["required_replay_assurance"],
        "completion_budget_contract": fixture.get("completion_budget_contract"),
        "execution_provenance": cfg.get("execution_provenance"),
        "provider": {
            "id": profile["provider"]["id"],
            "name": profile["provider"]["name"],
            "protocol": profile["provider"]["protocol"],
        },
        "model": {
            "model_key": profile["model"]["model_key"],
            "requested_model_id": profile["model"]["requested_model_id"],
            "observed_identity": obs_id,
            "backend_properties": profile["model"]["backend_properties"],
            "advertised_context_tokens": profile["model"]["advertised_context_tokens"],
        },
        "reasoning": profile["reasoning"],
        "evaluation_window": {
            "started_utc": cfg.get("started_utc"),
            "reported_utc": _now_utc(),
        },
        "advancement_gate": {
            "gate_sha256": gate["gate_sha256"],
            "witness": gate["witness"],
            "source_baseline": gate["source_baseline"],
            "continuity": gate["continuity"],
        },
        "identity_drifts": drifts,
        "identity_warnings": id_warnings,
        "context_observations": ctx_obs,
        "coverage_status": coverage_status,
        "review_bindings": {
            "required_units": rev_bindings["required_units"],
            "pending_units": rev_bindings["pending_units"],
            "review_complete": rev_bindings["review_complete"],
            "review_package_sha256s": rev_bindings["review_package_sha256s"],
            "calibration_fixture_sha256": rev_bindings["calibration_fixture_sha256"],
            "review_binding_sha256": rev_bindings["review_binding_sha256"],
        },
        "totals": {
            "planned": planned_n,
            "measured": measured_n,
            "scored": p_cnt + f_cnt,
            "pass": p_cnt,
            "fail": f_cnt,
            "budget_limited": bl_cnt,
            "indeterminate": ind_cnt,
            "invalid": inv_cnt,
            "not_run_technical": nrt_cnt,
            "not_run_estimated_headroom": nre_cnt,
        },
        "units": unit_summaries,
        "token_usage": usage,
        "financial": {
            "currency": "USD",
            "pricing_schedule_version": profile["pricing"]["schedule_version"],
            "pricing_effective_date": profile["pricing"]["effective_date"],
            "pricing_provenance": profile["pricing"]["provenance"],
            "reasoning_billing": profile["pricing"]["reasoning_billing"],
            "section_expenditure_usd": ledger_state["estimated_settled_usd"],
            "calculated_expenditure_usd": ledger_state["estimated_settled_usd"],
            "calculated_expenditure_provenance": "DERIVED",
            "settled_usd": ledger_state["settled_usd"],
            "provider_confirmed_usd": ledger_state["provider_confirmed_usd"],
            "provider_confirmed_billing_available": prov_conf_avail,
            "unresolved_usd": ledger_state["unresolved_usd"],
            "request_count": ledger_state["request_count"],
            "enforcement_bound_class": (
                (ledger_state.get("protections") or {}).get("campaign_limit", {}).get("bound_class")
            ),
            "note": "Section expenditure is isolated to this continuation campaign; historical baseline spend is never double-counted.",
        },
        "limitations": _section_limitations(section, cfg, gate, nrt_cnt),
    }
    _write_json_atomic(sdir / "summary.json", summary)

    md_lines = [
        f"# WELP Hosted API — `{section}` (`{cfg['methodology']}`)",
        "",
        f"- **Evidence Kind:** `{profile['evidence_kind']}` (`{profile['publication_disposition']}`)",
        f"- **Provider / Model:** `{profile['provider']['name']}` / `{profile['model']['requested_model_id']}`",
        f"- **Source Baseline:** `{gate['source_baseline']['campaign_id']}` (`{gate['source_baseline']['section_manifest_sha256']}`)",
        f"- **Continuity:** `{gate['continuity']['classification']}`",
        f"- **Coverage Status:** `{coverage_status}`",
        f"- **Totals:** `{p_cnt} PASS / {f_cnt} FAIL / {bl_cnt} BUDGET_LIMITED / {ind_cnt} INDETERMINATE / {inv_cnt} INVALID / {nrt_cnt} NOT_RUN_TECHNICAL` (of `{planned_n}`)",
        f"- **Section Expenditure (DERIVED):** `${ledger_state['estimated_settled_usd']}` USD (`unresolved: ${ledger_state['unresolved_usd']}`)",
        "",
    ]
    (sdir / "SECTION-REPORT.md").write_text("\n".join(md_lines), encoding="utf-8")

    manifest_sha = None
    if finalize and not (sdir / "manifest.json").exists():
        files: dict[str, str] = {}
        for p in sorted(sdir.rglob("*")):
            if p.is_file() and p.name != "manifest.json":
                files[p.relative_to(sdir).as_posix()] = policy.file_sha(p)
        manifest = {
            "schema": SECTION_MANIFEST_SCHEMA,
            "section": section,
            "methodology": cfg["methodology"],
            "sealed_utc": _now_utc(),
            "profile_revision": cfg["profile_revision"],
            "fixture_sha256": cfg["fixture_sha256"],
            "gate_sha256": gate["gate_sha256"],
            "source_baseline_manifest_sha256": gate["source_baseline"]["section_manifest_sha256"],
            "budget_ledger_sha256": policy.file_sha(croot / "budget" / "ledger.jsonl"),
            "file_count": len(files),
            "files": files,
        }
        store.put_json(sdir / "manifest.json", manifest)
        manifest_sha = policy.file_sha(sdir / "manifest.json")
    elif (sdir / "manifest.json").exists():
        manifest_sha = policy.file_sha(sdir / "manifest.json")

    return {
        "disposition": "PASS",
        "section": section,
        "methodology": cfg["methodology"],
        "coverage_status": coverage_status,
        "summary_path": str(sdir / "summary.json"),
        "manifest_sha256": manifest_sha,
        "summary": summary,
    }


def validate_hosted_advanced(
    campaign_root: Path,
    *,
    section: str = SECTION_CODING,
    source_baseline_campaign: Path | None = None,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    execute_oracle: bool = True,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """100% offline independent reconstruction, section-specific oracle verification, and integrity replay.

    Emits explicit ``replay_assurance`` and ``acceptance_grade_replay``:
    - ``hosted-advanced-coding``: ``INDEPENDENT_SANDBOX_ORACLE_EXECUTED`` (requires ``bwrap``).
    - ``hosted-advanced-reasoning``: ``INDEPENDENT_DETERMINISTIC_SCORER_EXECUTED`` (no ``bwrap``).
    - ``hosted-advanced-long-context``: ``INDEPENDENT_CORPUS_AND_ORACLE_RECONSTRUCTED`` (no ``bwrap``).
    - Diagnostic ``execute_oracle=False``: ``MANIFEST_AND_STORED_SCORER_ONLY`` with
      ``acceptance_grade_replay=False`` (refused by acceptance/disclosure/publication).
    """
    croot = Path(campaign_root)
    sdir = _section_dir(croot, section)
    mpath = sdir / "manifest.json"
    if not mpath.is_file():
        _fail("replay.hosted_advanced", f"{section} manifest.json missing (section not finalized)")
    manifest = store.read_json(mpath)
    sec_spec = HOSTED_ADVANCED_SECTIONS.get(section)
    if sec_spec is None:
        _fail("replay.hosted_advanced", f"unsupported Hosted Advanced section {section!r}")

    recorded_files = manifest.get("files") or {}
    actual_files: dict[str, str] = {}
    for p in sorted(sdir.rglob("*")):
        if p.is_file() and p.name != "manifest.json":
            actual_files[p.relative_to(sdir).as_posix()] = policy.file_sha(p)
    if actual_files != recorded_files:
        _fail("replay.hosted_advanced", f"{section} manifest hash/file mismatch (tampered or modified evidence)")

    profile = store.read_json(sdir / "profile.json")
    hosted_policy.validate_hosted_profile(profile, canaries=canaries)
    fprof_path = croot / "frozen-profile.json"
    if fprof_path.is_file():
        fprof = store.read_json(fprof_path)
        if policy.digest(fprof) != policy.digest(profile):
            _fail("replay.hosted_advanced.provenance", "frozen-profile.json differs from section profile.json")
    fixture = store.read_json(sdir / "fixture.json")
    expected_fixture = load_hosted_advanced_fixture(section)
    if policy.digest(fixture) != policy.digest(expected_fixture):
        _fail("replay.hosted_advanced", f"stored fixture digest differs from pinned {section} inventory")
    cfg = store.read_json(sdir / "config.json")
    gate = store.read_json(sdir / "gate.json")
    gate_copy = {k: v for k, v in gate.items() if k != "gate_sha256"}
    if gate.get("gate_sha256") != policy.digest(gate_copy) or manifest.get("gate_sha256") != gate.get("gate_sha256"):
        _fail("replay.hosted_advanced", "advancement gate SHA-256 mismatch")

    sandbox_oracle_executed = False
    if execute_oracle and sec_spec["requires_sandbox"]:
        prot_roots = (croot,) + ((Path(source_baseline_campaign),) if source_baseline_campaign is not None else ())
        sb_ok, sb_reason, _ = sandbox.coding_sandbox_readiness(protected_roots=prot_roots)
        if not sb_ok:
            _fail(
                "replay.hosted_advanced.sandbox_unavailable",
                f"isolated coding sandbox unavailable ({sb_reason}); cannot independently execute "
                "frozen coding oracle (refusing silent downgrade to manifest-only replay)",
            )
        sandbox_oracle_executed = True

    source_verified = False
    if source_baseline_campaign is not None:
        re_gate = evaluate_hosted_advancement_gate(
            profile,
            section=section,
            source_baseline_campaign=source_baseline_campaign,
            source_acceptance=source_acceptance,
            source_review_source=source_review_source,
            prospective_observed_identity=(
                store.read_json(sdir / "observed-identity.json")
                if (sdir / "observed-identity.json").is_file() else None
            ),
            canaries=canaries,
        )
        if re_gate["source_baseline"]["section_manifest_sha256"] != gate["source_baseline"]["section_manifest_sha256"]:
            _fail("replay.hosted_advanced", "source baseline manifest mismatch")
        if re_gate["witness"]["witness_sha256"] != gate["witness"]["witness_sha256"]:
            _fail("replay.hosted_advanced", "advancement witness decision mismatch")
        source_verified = True

    ledger_path = croot / "budget" / "ledger.jsonl"
    if manifest.get("budget_ledger_sha256") != policy.file_sha(ledger_path):
        _fail("replay.hosted_advanced", "budget ledger SHA-256 mismatch against section manifest")
    ledger_state = hosted_budget.reconstruct_ledger(
        ledger_path, profile["authorization"], profile["pricing"]
    )
    pool_raw = (profile.get("authorization") or {}).get("credit_pool_path")
    if pool_raw:
        pool_ledger_path = Path(pool_raw) / "pool-ledger.jsonl"
        if pool_ledger_path.is_file():
            hosted_budget.verify_campaign_pool_consistency(
                profile["campaign_id"],
                ledger_path,
                pool_ledger_path,
                profile["authorization"],
                profile["pricing"],
            )
    if (croot / "budget" / "state.json").is_file():
        saved_state = store.read_json(croot / "budget" / "state.json")
        for key in ("settled_usd", "estimated_settled_usd", "unresolved_usd", "remaining_spendable_usd", "request_count"):
            if saved_state.get(key) != ledger_state.get(key):
                _fail("replay.hosted_advanced", f"budget state.json mismatch on {key}")

    judgments = _validate_hosted_advanced_review_packages(sdir) if (sdir / "reviews").is_dir() else {}

    expected_tasks_by_id = {t["id"]: t for t in expected_fixture["tasks"]}
    max_tok, timeout_s = _task_budget_for_section(profile, section)
    sandbox_timeout = min(timeout_s, float(sandbox.MAX_TIMEOUT_SECONDS))
    completed = _completed_advanced_units(sdir)
    summary = store.read_json(sdir / "summary.json")
    replayed_units = 0
    unit_oracle_verifications: dict[str, dict[str, Any]] = {}
    recomputed_counts = {
        "pass": 0, "fail": 0, "budget_limited": 0, "indeterminate": 0,
        "invalid": 0, "not_run_technical": 0, "not_run_estimated_headroom": 0, "measured": 0, "scored": 0,
    }

    for uid in cfg["unit_ids"]:
        row = completed.get(uid)
        if row is None:
            _fail("replay.hosted_advanced", f"missing completed row for planned unit {uid!r}")
        edir = sdir / "evidence" / uid / row["attempt_id"]
        saved_score = store.read_json(edir / "score.json")
        task = expected_tasks_by_id[uid]

        # Handle NOT_RUN Long Context units (strictly distinguishing demonstrable TECHNICAL_INFEASIBLE_NOT_RUN
        # from operational-heuristic ESTIMATED_HEADROOM_NOT_RUN!)
        if row.get("outcome") == "NOT_RUN" and row.get("reason") in ("TECHNICAL_INFEASIBLE_NOT_RUN", "ESTIMATED_HEADROOM_NOT_RUN"):
            skip_reason = str(row["reason"])
            if not sec_spec["supports_partial_context_infeasibility"]:
                _fail("replay.hosted_advanced", f"section {section!r} does not permit {skip_reason} on {uid!r}")
            if not (edir / "geometry-infeasible.json").is_file():
                _fail("replay.hosted_advanced.context", f"missing geometry-infeasible.json on {uid!r}")
            if (edir / "dispatch.json").is_file() or (edir / "exchange.json").is_file():
                _fail("replay.hosted_advanced.context", f"unexpected dispatch/exchange evidence on {skip_reason} unit {uid!r}")
            auth_toks = None
            if isinstance(profile.get("context_authoritative_counts"), dict):
                raw_ac = profile["context_authoritative_counts"].get(uid)
                if isinstance(raw_ac, int) and raw_ac >= 0:
                    auth_toks = raw_ac
            re_ctx = hosted_context.assess_hosted_context_admission(
                profile, task["messages"], requested_completion_allowance=max_tok, authoritative_input_tokens=auth_toks
            )
            if re_ctx["admitted"]:
                _fail(
                    "replay.hosted_advanced.context",
                    f"{uid!r} was marked {skip_reason} but is actually admissible under frozen profile context geometry",
                )
            expected_skip = (
                "TECHNICAL_INFEASIBLE_NOT_RUN"
                if re_ctx.get("demonstrable_technical_infeasibility")
                else "ESTIMATED_HEADROOM_NOT_RUN"
            )
            if skip_reason != expected_skip:
                _fail(
                    "replay.hosted_advanced.context",
                    f"{uid!r} claimed {skip_reason} but context admission basis establishes {expected_skip} "
                    f"(proves_provider_incapability={re_ctx.get('proves_provider_incapability')!r})",
                )
            recomputed = {
                **policy.derive_outcome("NOT_RUN", "NOT_APPLICABLE", "NOT_APPLICABLE", "NONE"),
                "reason": skip_reason,
            }
            for facet in ("outcome", "reason", "execution", "completion", "scoring", "limits"):
                if recomputed.get(facet) != saved_score.get(facet):
                    _fail("replay.hosted_advanced", f"infeasible score mismatch on {uid}.{facet}")
            if (summary.get("units") or {}).get(uid, {}).get("outcome") != "NOT_RUN":
                _fail("replay.hosted_advanced", f"summary outcome mismatch on infeasible unit {uid!r}")
            if skip_reason == "TECHNICAL_INFEASIBLE_NOT_RUN":
                recomputed_counts["not_run_technical"] += 1
            else:
                recomputed_counts["not_run_estimated_headroom"] += 1
            unit_oracle_verifications[uid] = {
                "oracle_executed": False,
                "context_infeasibility_reverified": True,
                "demonstrable_technical_infeasibility": bool(re_ctx.get("demonstrable_technical_infeasibility")),
                "proves_provider_incapability": bool(re_ctx.get("proves_provider_incapability")),
                "reason": skip_reason,
            }
            replayed_units += 1
            continue

        # Secret/canary scan & exchange provenance verification across all attempt files
        for f in sorted(edir.iterdir()):
            if f.is_file() and f.suffix in (".json", ".jsonl", ".txt", ".raw"):
                hosted_policy.scan_for_secrets(
                    f.read_text(encoding="utf-8", errors="replace"),
                    field=f"evidence.{uid}.{f.name}",
                    canaries=canaries,
                )
                if f.name.endswith("exchange.json"):
                    hosted_policy.verify_hosted_exchange_provenance(
                        profile, store.read_json(f), field=f"replay.hosted_advanced.{uid}.{f.name}"
                    )

        req = store.read_json(edir / "request.json")
        if "check" in req or "tests" in req or "allowed_changes" in req:
            _fail("replay.hosted_advanced", f"hidden oracle material leaked into outbound request for {uid!r}")

        # Verify multi-turn conversation threading when task defines followups
        followups = list(task.get("followups") or [])
        if followups:
            if not (edir / "turn-01-request.json").is_file() or not (edir / "turn-01-exchange.json").is_file():
                _fail("replay.hosted_advanced.multiturn", f"missing turn-01 evidence on multi-turn unit {uid!r}")
            t1_req = store.read_json(edir / "turn-01-request.json")
            if t1_req.get("messages") != task["messages"]:
                _fail("replay.hosted_advanced.multiturn", f"turn-01 messages differ from pinned fixture on {uid!r}")
            if (edir / "turn-02-request.json").is_file():
                t1_resp = store.read_json(edir / "turn-01-response.json")
                t2_req = store.read_json(edir / "turn-02-request.json")
                expected_asst = t1_resp["choices"][0]["message"].get("content") or ""
                expected_t2_msgs = list(task["messages"]) + [
                    {"role": "assistant", "content": expected_asst},
                    followups[0],
                ]
                if t2_req.get("messages") != expected_t2_msgs:
                    _fail("replay.hosted_advanced.multiturn", f"turn-02 conversation threading mismatch on {uid!r}")
                if req != t2_req:
                    _fail("replay.hosted_advanced.multiturn", f"final request.json disagrees with turn-02-request.json on {uid!r}")
        else:
            if req.get("messages") != task["messages"]:
                _fail("replay.hosted_advanced.request", f"outbound messages differ from pinned fixture on {uid!r}")

        # Independent Long Context corpus & context-admission reconstruction
        corpus_verif: dict[str, Any] | None = None
        if section == SECTION_LONG_CONTEXT:
            re_ctx = hosted_context.assess_hosted_context_admission(
                profile, req["messages"], requested_completion_allowance=max_tok
            )
            if not re_ctx["admitted"]:
                _fail("replay.hosted_advanced.context", f"executed Long Context unit {uid!r} violates profile context admission")
            if execute_oracle:
                corpus_verif = hosted_advanced_fixtures.verify_long_context_corpus_integrity(task, req["messages"])
                if (edir / "corpus-verification.json").is_file():
                    saved_cv = store.read_json(edir / "corpus-verification.json")
                    if saved_cv.get("content_sha256") != corpus_verif["content_sha256"]:
                        _fail("replay.hosted_advanced.corpus", f"stored corpus-verification.json hash mismatch on {uid!r}")

        ex_saved = store.read_json(edir / "exchange.json") if (edir / "exchange.json").is_file() else {"ok": True}
        if not ex_saved.get("ok"):
            err_cls = ex_saved.get("error_class") or "transport_error"
            if err_cls == "ambiguous_timeout":
                recomputed = {**policy.derive_outcome("INVALID", "INCOMPLETE", "NOT_SCOREABLE", "BUDGET"), "reason": "AMBIGUOUS_TIMEOUT"}
            else:
                recomputed = {**policy.derive_outcome("INVALID", "INCOMPLETE", "NOT_SCOREABLE", "NONE"), "reason": f"TRANSPORT_ERROR:{err_cls}"}
            unit_oracle_verifications[uid] = {"oracle_executed": False, "reason": "transport_error"}
        else:
            env = dict(store.read_json(edir / "response.json"))
            if ex_saved.get("provider_termination") and "provider_termination" not in env:
                env["provider_termination"] = ex_saved["provider_termination"]
            usage = store.read_json(edir / "usage.json") if (edir / "usage.json").is_file() else {}
            re_term = hosted_runner.classify_completion_termination(profile, env, usage, max_tok)
            tclass = re_term["termination_class"]
            if saved_score.get("termination_class") not in (None, tclass):
                _fail(
                    "replay.hosted_advanced.termination",
                    f"termination_class mismatch on {uid}: recomputed={tclass!r} != saved={saved_score.get('termination_class')!r}",
                )
            if tclass in (
                "PROVIDER_TRUNCATION_CONFIRMED",
                "CREDIT_EXHAUSTION_CONFIRMED",
                "CONTEXT_CAPACITY_EXHAUSTION",
                "UNEXPECTED_EARLY_LENGTH_TERMINATION",
            ):
                recomputed = {**policy.derive_outcome("INVALID", "INCOMPLETE", "NOT_SCOREABLE", "NONE"), "reason": tclass}
                unit_oracle_verifications[uid] = {"oracle_executed": False, "reason": tclass}
            elif tclass == "LEGITIMATE_BUDGET_LIMITED":
                recomputed = {**policy.derive_outcome("VALID", "INCOMPLETE", "NOT_SCOREABLE", "BUDGET"), "reason": "BUDGET_LIMITED"}
                unit_oracle_verifications[uid] = {"oracle_executed": False, "reason": "BUDGET_LIMITED"}
            elif section == SECTION_CODING:
                if not (edir / "sandbox-execution.json").is_file():
                    _fail("replay.hosted_advanced.sandbox", f"missing sandbox-execution.json on {uid}")
                sb = store.read_json(edir / "sandbox-execution.json")
                if sb.get("oracle_contract") != sandbox.UNITTEST_DRIVER_MARKER:
                    _fail("replay.hosted_advanced.sandbox", f"unexpected oracle_contract on {uid}: {sb.get('oracle_contract')!r}")
                expected_check = task.get("check") or {}
                expected_check_sha = policy.digest(expected_check)
                if sb.get("check_sha256") is not None and sb["check_sha256"] != expected_check_sha:
                    _fail("replay.hosted_advanced.sandbox", f"stored check_sha256 disagrees with frozen oracle on {uid}")
                if sb.get("check") is not None and sb["check"] != expected_check:
                    _fail("replay.hosted_advanced.sandbox", f"stored check definition disagrees with frozen oracle on {uid}")
                sub = env["choices"][0]["message"].get("content") or ""
                exp_sha = hashlib.sha256(sub.encode("utf-8")).hexdigest() if sub.strip() else None
                if sb.get("submission_sha256") != exp_sha:
                    _fail("replay.hosted_advanced.sandbox", f"sandbox submission digest mismatch on {uid}")
                saved_rec = sb.get("record")
                if not isinstance(saved_rec, dict):
                    _fail("replay.hosted_advanced.sandbox", f"corrupt or missing sandbox record on {uid}")
                expected_extract = sandbox.extract_code(sub)
                if saved_rec.get("extracted") != expected_extract:
                    _fail("replay.hosted_advanced.sandbox", f"sandbox extraction mismatch on {uid}")
                if expected_extract.get("found") and isinstance(saved_rec.get("harness"), dict):
                    if saved_rec["harness"].get("code") != expected_extract.get("code"):
                        _fail("replay.hosted_advanced.sandbox", f"extracted code vs harness code mismatch on {uid}")

                if sandbox_oracle_executed:
                    fresh_rec = sandbox.execute_probe(expected_check, sub, timeout_seconds=sandbox_timeout)
                    if not fresh_rec.get("available"):
                        _fail("replay.hosted_advanced.sandbox_unavailable", f"bwrap execution failed during replay of {uid}")
                    if sandbox.no_code_found(fresh_rec) != sandbox.no_code_found(saved_rec):
                        _fail("replay.hosted_advanced.oracle", f"no-code-block verdict mismatch on {uid}")
                    if bool(fresh_rec.get("timed_out")) != bool(saved_rec.get("timed_out")):
                        _fail("replay.hosted_advanced.oracle", f"sandbox timeout attribution mismatch on {uid}")
                    if sandbox.tests_pass(fresh_rec) != sandbox.tests_pass(saved_rec):
                        _fail(
                            "replay.hosted_advanced.oracle",
                            f"independent bwrap oracle verdict mismatch on {uid}: "
                            f"fresh={sandbox.tests_pass(fresh_rec)!r} != stored={sandbox.tests_pass(saved_rec)!r}",
                        )
                    if isinstance(fresh_rec.get("harness"), dict) and isinstance(saved_rec.get("harness"), dict):
                        if fresh_rec["harness"].get("files_sha256") != saved_rec["harness"].get("files_sha256"):
                            _fail("replay.hosted_advanced.oracle", f"supplied repository/test file hash mismatch on {uid}")
                    env["sandbox_execution"] = fresh_rec
                    unit_oracle_verifications[uid] = {
                        "oracle_executed": True,
                        "oracle_contract": sandbox.UNITTEST_DRIVER_MARKER,
                        "tests_pass": sandbox.tests_pass(fresh_rec),
                        "timed_out": bool(fresh_rec.get("timed_out")),
                        "no_code_found": sandbox.no_code_found(fresh_rec),
                    }
                else:
                    env["sandbox_execution"] = saved_rec
                    unit_oracle_verifications[uid] = {"oracle_executed": False, "reason": "caller_disabled_oracle_execution"}
                recomputed = baseline.score_response(task, env)
            else:
                # Reasoning / Long Context deterministic scorer replay (zero bwrap dependency)
                if execute_oracle:
                    recomputed = baseline.score_response(task, env)
                    unit_oracle_verifications[uid] = {
                        "oracle_executed": True,
                        "oracle_contract": expected_fixture.get("oracle_contract"),
                        "outcome": recomputed.get("outcome"),
                        "corpus_reconstructed": corpus_verif is not None,
                        "multi_turn_verified": bool(followups),
                    }
                else:
                    recomputed = dict(saved_score)
                    unit_oracle_verifications[uid] = {"oracle_executed": False, "reason": "caller_disabled_oracle_execution"}

        # Compare pre-review deterministic score against stored score.json
        for facet in ("outcome", "reason", "execution", "completion", "scoring", "limits"):
            if recomputed.get(facet) != saved_score.get(facet):
                _fail(
                    "replay.hosted_advanced",
                    f"score replay mismatch on {uid}.{facet}: {recomputed.get(facet)!r} != {saved_score.get(facet)!r}",
                )

        # Apply any imported blinded qualitative reviews to compare against summary.json
        eff = _apply_review_to_score(task, recomputed, judgments)
        if (summary.get("units") or {}).get(uid, {}).get("outcome") != eff.get("outcome"):
            _fail("replay.hosted_advanced", f"summary outcome mismatch on {uid}")
        if eff.get("execution") == "VALID":
            recomputed_counts["measured"] += 1
        out = eff.get("outcome")
        if out == "PASS":
            recomputed_counts["pass"] += 1
            recomputed_counts["scored"] += 1
        elif out == "FAIL":
            recomputed_counts["fail"] += 1
            recomputed_counts["scored"] += 1
        elif out == "NOT_EVALUABLE" and eff.get("reason") == "BUDGET_LIMITED":
            recomputed_counts["budget_limited"] += 1
        elif out == "NOT_EVALUABLE":
            recomputed_counts["indeterminate"] += 1
        else:
            recomputed_counts["invalid"] += 1
        replayed_units += 1

    s_tot = summary.get("totals") or {}
    for k, v in recomputed_counts.items():
        if k in ("not_run_technical", "not_run_estimated_headroom") and k not in s_tot and v == 0:
            # Backward compatibility with sealed ATT113/ATT113.1 summaries that omitted zero not_run counts
            continue
        if s_tot.get(k) != v:
            _fail("replay.hosted_advanced.summary", f"summary.totals.{k} mismatch: saved={s_tot.get(k)!r} != recomputed={v!r}")

    req_assurance = sec_spec["required_replay_assurance"]
    if execute_oracle:
        replay_assurance = req_assurance
        acceptance_grade = True
    else:
        replay_assurance = "MANIFEST_AND_STORED_SCORER_ONLY"
        acceptance_grade = False

    return {
        "verified": True,
        "section": section,
        "methodology": cfg["methodology"],
        "manifest_verified": True,
        "stored_scorer_reconstructed": True,
        "oracle_independently_executed": bool(sandbox_oracle_executed if section == SECTION_CODING else execute_oracle),
        "replay_assurance": replay_assurance,
        "acceptance_grade_replay": acceptance_grade,
        "financial_reconstructed": True,
        "manifest_sha256": policy.file_sha(mpath),
        "gate_sha256": gate["gate_sha256"],
        "source_baseline_verified": source_verified,
        "continuity_classification": gate["continuity"]["classification"],
        "coverage_status": summary.get("coverage_status", "COMPLETE"),
        "units_replayed": replayed_units,
        "unit_oracle_verifications": unit_oracle_verifications,
        "budget_settled_usd": ledger_state["settled_usd"],
        "budget_unresolved_usd": ledger_state["unresolved_usd"],
        "reproducibility_note": (
            "Offline replay verifies manifest byte integrity, exchange provenance, outbound oracle isolation, "
            "completion termination, independent section-specific oracle/corpus/multi-turn reconstruction, "
            "gate/continuity bindings, and ledger arithmetic; it does not imply reproducibility of an opaque "
            "remote provider backend."
        ),
    }
