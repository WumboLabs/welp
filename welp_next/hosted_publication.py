"""Hosted API scientific acceptance, disclosure authorization, and public-safe derivatives.

Implements the append-only, evidence-bound Hosted publication lifecycle without
mutating sealed campaigns, weakening local ``publication.py`` invariants, or
allowing ``SYNTHETIC_HOSTED_TEST`` evidence to become scientifically publishable.

Design invariants:
1. Technical verification, independent review, owner scientific acceptance,
   disclosure eligibility, explicit disclosure authorization, and publication
   state are six distinct states and are never conflated.
2. An authentic Hosted evaluation may remain privately accepted indefinitely
   (``ACCEPTED_PRIVATE``) and may serve as an accepted historical baseline for
   future Hosted Advanced advancement without requiring public disclosure.
3. Scientific acceptance (``welp-hosted-scientific-acceptance/1``) NEVER
   implies or grants disclosure authority.
4. Disclosure authorization (``welp-hosted-disclosure-authorization/1``) is
   separate, binds the validated acceptance receipt, classifies the original
   hold (rejecting binding/irrevocable/synthetic/ambiguous holds fail-closed),
   requires verified external rights-review evidence, enforces disclosure scope
   conflicts fail-closed, and binds the exact deterministic canonical
   ``derivative_content_sha256``.
5. Public derivatives (``welp.hosted-public-export/2``) enforce explicit
   allowlisting, strict Hosted private-data isolation on both AST and final
   canonical JSON bytes, explicit provenance labels, and distinct original
   execution / scoring / verification / export implementation attribution.
6. Plain ``export_hosted_derivative(campaign_root)`` with no authorization
   inputs ALWAYS remains held (``NOT_FOR_PUBLICATION`` / ``HELD_PRIVATE``).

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
import re
import subprocess
from typing import Any

from . import (
    hosted_budget,
    hosted_policy,
    hosted_qualify,
    hosted_runner,
    policy,
    publication,
    review,
    runner,
    store,
)

ACCEPTANCE_SCHEMA = "welp-hosted-scientific-acceptance/1"
DISCLOSURE_SCHEMA = "welp-hosted-disclosure-authorization/1"
EXPORT_SCHEMA = "welp.hosted-public-export/2"

RESOLVABLE_HOLD_CLASSES = (
    "DEFAULT_DEVELOPMENT_HOLD",
    "PENDING_SCIENTIFIC_REVIEW",
    "DISCRETIONARY_OWNER_HOLD",
    "QUALIFICATION_PRIVATE_HOLD",
)
NON_RESOLVABLE_HOLD_CLASSES = (
    "BINDING_EXTERNAL_RESTRICTION",
    "IRREVOCABLE_PRIVATE_RESTRICTION",
    "SYNTHETIC_EXCLUSION",
    "AMBIGUOUS_AUTHORITY",
)
ALL_HOLD_CLASSES = RESOLVABLE_HOLD_CLASSES + NON_RESOLVABLE_HOLD_CLASSES

RIGHTS_REVIEW_CLEARED_STATUSES = ("CLEARED", "CLEARED_WITH_RESTRICTIONS")
RIGHTS_REVIEW_ALL_STATUSES = (
    "CLEARED",
    "CLEARED_WITH_RESTRICTIONS",
    "PENDING",
    "DENIED",
    "UNKNOWN",
)

# Explicit allowlist of top-level public scientific content fields selectable
# under disclosure_scope.authorized_public_fields. Any field outside this set
# is rejected fail-closed.
HOSTED_PUBLIC_ALLOWED_FIELDS = frozenset((
    "evaluation_family",
    "methodology",
    "evidence_kind",
    "synthetic",
    "implementation_attribution",
    "provider",
    "model",
    "reasoning",
    "evaluation_window",
    "fixture_id",
    "fixture_sha256",
    "manifest_sha256",
    "qualification_manifest_sha256",
    "capability_qualification",
    "capability_totals",
    "performance_totals",
    "categories",
    "hosted_sections",
    "context_summary",
    "context_observations",
    "api_performance",
    "dispatch_accounting",
    "token_usage",
    "financial",
    "advancement_eligibility",
    "limitations_and_comparability",
    "supplemental_evidence",
))

# Mandatory structural fields that must always remain present in any valid
# Hosted public derivative (to prevent stripping comparability guardrails or
# methodology denominators).
HOSTED_PUBLIC_REQUIRED_FIELDS = frozenset((
    "evaluation_family",
    "methodology",
    "evidence_kind",
    "synthetic",
    "implementation_attribution",
    "provider",
    "model",
    "reasoning",
    "evaluation_window",
    "fixture_id",
    "fixture_sha256",
    "manifest_sha256",
    "qualification_manifest_sha256",
    "capability_qualification",
    "capability_totals",
    "performance_totals",
    "categories",
    "hosted_sections",
    "advancement_eligibility",
    "limitations_and_comparability",
))

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")

# Hosted-specific private key names that must NEVER appear anywhere in a
# Hosted public derivative or public-safe receipt.
_HOSTED_PRIVATE_KEYS = frozenset((
    "api_key",
    "apikey",
    "access_token",
    "auth_token",
    "authorization",
    "authorization_ref",
    "authorized_by",
    "bearer",
    "credential",
    "credentials",
    "password",
    "passwd",
    "private_key",
    "secret",
    "token",
    "project_id",
    "account_id",
    "organization_id",
    "org_id",
    "credit_allowance_usd",
    "protected_reserve_usd",
    "minimum_starting_credit_usd",
    "remaining_spendable_usd",
    "derived_remaining_credit_lower_bound_usd",
    "campaign_max_usd",
    "per_request_max_usd",
    "observed_balances",
    "credit_pool_path",
    "provider_enforced_request_max_usd",
    "provider_request_id",
    "request_id",
    "outgoing_messages",
    "messages",
    "prompt",
    "prompts",
    "visible_answer",
    "raw_response",
    "raw_request",
    "reasoning_content",
    "tool_calls",
    "tool_arguments",
    "tool_results",
    "tool_events",
    "observed_actions",
    "sse_events",
    "raw_headers",
    "reviewer_id",
    "reviewer",
    "conversation_id",
    "rationale",
    "review_source_text",
    "authorization_source_text",
    "rights_record_text",
    "campaign_root",
    "summary_path",
    "report_path",
))

# Hosted-specific private value patterns caught on every string leaf and on
# the final canonical serialized JSON output.
_HOSTED_PRIVATE_VALUE_RE = re.compile(
    r"\bproj_[A-Za-z0-9_-]{8,}\b|"
    r"\borg_[A-Za-z0-9_-]{8,}\b|"
    r"\bacct_[A-Za-z0-9_-]{8,}\b|"
    r"\breq_[A-Za-z0-9_-]{8,}\b|"
    r"\bcall_[0-9a-f]{16,}\b|"
    r"\b(?:WumboJetsII|WumboServer|WumboMobile|HiveMindVault)\b|"
    r"wumbolabs-nipux-private|"
    r"\.local/state/|"
    r"file://",
    re.I,
)


def _fail(field: str, message: str) -> None:
    raise policy.CheckError(f"{field}: {message}", field=field)


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_sha256(val: Any) -> bool:
    return isinstance(val, str) and bool(_SHA256_RE.fullmatch(val))


def _is_date(val: Any) -> bool:
    return isinstance(val, str) and bool(_DATE_RE.fullmatch(val))


def _is_nonempty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


def hosted_public_safe(value: Any, *, field: str = "hosted_derivative",
                       canaries: tuple[str, ...] = ()) -> None:
    """Strict Hosted private-data isolation check across nested structures and canonical JSON."""
    publication.public_safe(value)
    hosted_policy.scan_for_secrets(value, field=field, canaries=canaries)

    def _walk(obj: Any, path: str) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(k, str):
                    kl = k.lower()
                    if kl in _HOSTED_PRIVATE_KEYS:
                        _fail(
                            f"{path}.{k}",
                            f"private Hosted field {k!r} is prohibited in public-safe output",
                        )
                    if _HOSTED_PRIVATE_VALUE_RE.search(k):
                        _fail(f"{path}.{k}", "private Hosted identifier in key name")
                _walk(v, f"{path}.{k}")
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                _walk(item, f"{path}[{idx}]")
        elif isinstance(obj, str):
            if _HOSTED_PRIVATE_VALUE_RE.search(obj):
                _fail(path, "private Hosted identifier/path/hostname detected in public-safe output")
            for canary in canaries:
                if canary and canary in obj:
                    _fail(path, "canary value detected in public-safe output")

    _walk(value, field)

    # Final serialized JSON check ensures no cross-key or serialization leak.
    serialized = policy.canonical(value).decode("utf-8")
    if _HOSTED_PRIVATE_VALUE_RE.search(serialized):
        _fail(field, "private Hosted identifier detected in final canonical serialized output")
    for canary in canaries:
        if canary and canary in serialized:
            _fail(field, "canary value detected in final canonical serialized output")


_CACHED_IMPL_IDENTITY: dict[str, Any] | None = None


def current_implementation_identity(*, refresh: bool = False) -> dict[str, Any]:
    """Return immutable on-disk source/fixture digests and clean-vs-dirty Git identity.

    Reuses ``runner.observed_inventory()`` so clean archive checkouts (without
    ``.git``) still carry exact immutable source and fixture SHA-256 digests,
    and uncommitted Development trees are NEVER misrepresented as their clean
    base commit.
    """
    global _CACHED_IMPL_IDENTITY
    if _CACHED_IMPL_IDENTITY is not None and not refresh:
        return copy.deepcopy(_CACHED_IMPL_IDENTITY)

    inv = runner.canonical_implementation_inventory()
    source_sha = inv["source"]["snapshot_sha256"]
    fixtures_sha = inv["fixtures"]["snapshot_sha256"]

    git_commit: str | None = None
    working_tree_clean: bool | None = None
    release_tag: str | None = None
    attr_class = "SOURCE_INVENTORY_ONLY"

    root = policy.PROJECT_ROOT
    if (root / ".git").exists():
        git_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        try:
            head = subprocess.check_output(
                ["git", "-C", str(root), "rev-parse", "HEAD"],
                text=True, stderr=subprocess.DEVNULL, env=git_env, timeout=5,
            ).strip()
            if _COMMIT_RE.fullmatch(head):
                git_commit = head
                tracked_dirty = subprocess.check_output(
                    ["git", "-C", str(root), "status", "--porcelain=v1", "--untracked-files=no"],
                    text=True, stderr=subprocess.DEVNULL, env=git_env, timeout=5,
                ).strip()
                working_tree_clean = not bool(tracked_dirty)
                if working_tree_clean:
                    try:
                        tag = subprocess.check_output(
                            ["git", "-C", str(root), "describe", "--exact-match", "--tags", "HEAD"],
                            text=True, stderr=subprocess.DEVNULL, env=git_env, timeout=5,
                        ).strip()
                        if tag:
                            release_tag = tag
                    except (OSError, subprocess.SubprocessError):
                        pass
                    attr_class = "RELEASED_COMMIT" if release_tag else "CLEAN_GIT_COMMIT"
                else:
                    attr_class = "UNCOMMITTED_DEVELOPMENT"
        except (OSError, subprocess.SubprocessError):
            pass

    identity = {
        "attribution_class": attr_class,
        "framework_version": hosted_policy.FRAMEWORK_HOSTED,
        "inventory_basis": inv["basis"],
        "source_sha256": source_sha,
        "fixtures_sha256": fixtures_sha,
        "git_commit": git_commit,
        "working_tree_clean": working_tree_clean,
        "release_tag": release_tag,
        "provenance": "MEASURED",
    }
    _CACHED_IMPL_IDENTITY = copy.deepcopy(identity)
    return identity


def extract_implementation_attribution(campaign_root: Path) -> dict[str, Any]:
    """Extract distinct executing, scoring, verifying, and export implementation identities.

    Preserves historical source-snapshot attribution (e.g. ATT110 immutable
    source snapshot) and never retroactively attributes historical runs to
    later releases.
    """
    croot = Path(campaign_root)
    sdir = croot / "sections" / hosted_runner.SECTION_NAME
    config = store.read_json(sdir / "config.json") if (sdir / "config.json").is_file() else {}
    manifest = store.read_json(sdir / "manifest.json") if (sdir / "manifest.json").is_file() else {}
    snap_inv_path = croot / "source-snapshot" / "source-inventory.json"

    executed_by: dict[str, Any]
    if snap_inv_path.is_file():
        inv = store.read_json(snap_inv_path)
        archive_name = inv.get("source_archive")
        archive_sha = inv.get("source_archive_sha256")
        # Verify archive file on disk if present (fail closed on mismatch).
        if isinstance(archive_name, str) and archive_name:
            archive_path = croot / "source-snapshot" / archive_name
            if archive_path.is_file() and archive_sha:
                actual_sha = policy.file_sha(archive_path)
                if actual_sha != archive_sha:
                    _fail(
                        "hosted.attribution",
                        "source-snapshot archive SHA-256 mismatch against source-inventory.json",
                    )
        executed_by = {
            "attribution_class": "IMMUTABLE_SOURCE_SNAPSHOT",
            "base_commit": inv.get("base_commit"),
            "source_archive": archive_name,
            "source_archive_sha256": archive_sha,
            "inventory_manifest_sha256": inv.get("manifest_sha256"),
            "inventory_file_sha256": policy.file_sha(snap_inv_path),
            "file_count": inv.get("file_count"),
            "created_utc": inv.get("created_utc"),
            "provenance": "MEASURED",
        }
    elif isinstance(config.get("execution_provenance"), dict):
        ep = config["execution_provenance"]
        executed_by = {
            "attribution_class": ep.get("attribution_class", "RECORDED_PROVENANCE"),
            "base_commit": ep.get("commit") or ep.get("base_commit") or ep.get("git_commit"),
            "source_sha256": ep.get("source_sha256"),
            "fixtures_sha256": ep.get("fixtures_sha256"),
            "working_tree_clean": ep.get("working_tree_clean"),
            "release_tag": ep.get("release_tag"),
            "source_archive": None,
            "source_archive_sha256": ep.get("source_archive_sha256"),
            "inventory_manifest_sha256": ep.get("inventory_manifest_sha256"),
            "inventory_file_sha256": None,
            "file_count": ep.get("file_count"),
            "created_utc": ep.get("created_utc"),
            "provenance": "MEASURED",
        }
    else:
        executed_by = {
            "attribution_class": "UNRECORDED_EXECUTION_PROVENANCE",
            "base_commit": None,
            "source_archive": None,
            "source_archive_sha256": None,
            "inventory_manifest_sha256": None,
            "inventory_file_sha256": None,
            "file_count": None,
            "created_utc": None,
            "provenance": "UNKNOWN",
        }

    scored_and_finalized_by = {
        "attribution_class": executed_by["attribution_class"],
        "source_archive_sha256": executed_by["source_archive_sha256"],
        "base_commit": executed_by["base_commit"],
        "manifest_schema": manifest.get("schema"),
        "sealed_utc": manifest.get("sealed_utc"),
        "provenance": executed_by["provenance"],
    }
    if executed_by.get("source_sha256"):
        scored_and_finalized_by["source_sha256"] = executed_by["source_sha256"]
        scored_and_finalized_by["fixtures_sha256"] = executed_by.get("fixtures_sha256")

    cur_impl = current_implementation_identity()
    verified_by = {
        **cur_impl,
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "verifier": "welp_next.hosted_runner.validate_hosted_campaign",
    }

    derivative_prepared_by = {
        **cur_impl,
        "exporter_schema": EXPORT_SCHEMA,
        "prepared_utc": _now_utc(),
    }

    return {
        "executed_by": executed_by,
        "scored_and_finalized_by": scored_and_finalized_by,
        "verified_by": verified_by,
        "derivative_prepared_by": derivative_prepared_by,
    }


def extract_review_bindings(campaign_root: Path) -> dict[str, Any]:
    """Extract canonical, anonymized review package & definition bindings from a sealed Hosted section."""
    croot = Path(campaign_root)
    sdir = croot / "sections" / hosted_runner.SECTION_NAME
    fixture = store.read_json(sdir / "fixture.json")
    units_map = hosted_runner._inventory_units_for_review(sdir)
    required_units: list[str] = []
    for task in fixture["tasks"]:
        uid = task["id"]
        score = hosted_runner._resolved_hosted_attempt(units_map.get(uid, []))
        if score is not None and review.required(task, score):
            required_units.append(uid)
    required_units.sort()

    rev_dir = sdir / "reviews"
    pkg_files = sorted(rev_dir.glob("*.json")) if rev_dir.is_dir() else []
    pkg_shas = [policy.file_sha(p) for p in pkg_files]
    cal_shas: set[str] = set()
    for p in pkg_files:
        pkg = store.read_json(p)
        q = (pkg.get("reviewer") or {}).get("qualification") or {}
        if isinstance(q.get("fixture_sha256"), str):
            cal_shas.add(q["fixture_sha256"])

    judgments = hosted_runner._validate_hosted_review_packages(sdir) if pkg_files else {}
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


def extract_expenditure_breakdown(campaign_root: Path, profile: dict[str, Any]) -> dict[str, Any]:
    """Reconstruct phase-split expenditure from budget/ledger.jsonl using exact Decimal."""
    croot = Path(campaign_root)
    ledger_path = croot / "budget" / "ledger.jsonl"
    ledger_state = hosted_budget.reconstruct_ledger(
        ledger_path, profile["authorization"], profile["pricing"]
    )

    qual_req = 0
    qual_usd = Decimal("0")
    cap_req = 0
    cap_usd = Decimal("0")
    perf_req = 0
    perf_usd = Decimal("0")
    other_req = 0
    other_usd = Decimal("0")

    for rid, rec in (ledger_state.get("reservations") or {}).items():
        status = rec.get("status")
        settled = Decimal(str(rec.get("settled_usd") or "0")) if status == "SETTLED" else Decimal("0")
        ek = rec.get("exchange_kind") or ""
        if ek == "qualification_probe" or rid.startswith("qual-"):
            qual_req += 1
            qual_usd += settled
        elif ek == "performance_stream" or rid.startswith("perf-"):
            perf_req += 1
            perf_usd += settled
        elif ek in ("capability", "multi_turn_1", "multi_turn_2", "consistency_repeat"):
            cap_req += 1
            cap_usd += settled
        else:
            other_req += 1
            other_usd += settled

    sci_req = cap_req + perf_req
    sci_usd = cap_usd + perf_usd
    total_req = qual_req + sci_req + other_req
    total_usd = qual_usd + sci_usd + other_usd

    return {
        "currency": "USD",
        "qualification_requests": qual_req,
        "qualification_expenditure_usd": hosted_budget.format_usd(qual_usd),
        "scientific_capability_requests": cap_req,
        "scientific_capability_expenditure_usd": hosted_budget.format_usd(cap_usd),
        "scientific_performance_requests": perf_req,
        "scientific_performance_expenditure_usd": hosted_budget.format_usd(perf_usd),
        "scientific_requests": sci_req,
        "scientific_expenditure_usd": hosted_budget.format_usd(sci_usd),
        "other_requests": other_req,
        "other_expenditure_usd": hosted_budget.format_usd(other_usd),
        "campaign_total_requests": total_req,
        "campaign_total_expenditure_usd": hosted_budget.format_usd(total_usd),
        "calculated_expenditure_provenance": "DERIVED",
        "provider_confirmed_usd": ledger_state["provider_confirmed_usd"],
        "provider_confirmed_billing_available": bool(ledger_state.get("provider_confirmed_billing_available")),
        "unresolved_usd": ledger_state["unresolved_usd"],
        "enforcement_bound_class": (
            (ledger_state.get("protections") or {}).get("campaign_limit", {}).get("bound_class")
        ),
        "ledger_sha256": policy.file_sha(ledger_path),
    }


def _extract_effective_outcomes(summary: dict[str, Any]) -> dict[str, Any]:
    ct = summary["capability_totals"]
    pt = summary["performance_totals"]
    units = summary.get("units") or {}
    failed_units = sorted(
        uid for uid, row in units.items()
        if isinstance(row, dict) and row.get("outcome") == "FAIL"
    )
    return {
        "capability_identities": int(ct["capability_identities"]),
        "pass": int(ct["pass"]),
        "fail": int(ct["fail"]),
        "indeterminate": int(ct["indeterminate"]),
        "budget_limited": int(ct["budget_limited"]),
        "invalid": int(ct["invalid"]),
        "performance_workloads": int(pt["workloads"]),
        "performance_complete": int(pt["complete"]),
        "failed_unit_ids": failed_units,
    }


def _expected_execution_binding(attr: dict[str, Any]) -> dict[str, Any]:
    ex = attr["executed_by"]
    return {
        "attribution_class": ex["attribution_class"],
        "source_archive_sha256": ex["source_archive_sha256"],
        "inventory_manifest_sha256": ex["inventory_manifest_sha256"],
        "base_commit": ex["base_commit"],
    }


def _public_unit_outcomes(summary: dict[str, Any], fixture: dict[str, Any]) -> list[dict[str, Any]]:
    units = summary.get("units") or {}
    rows: list[dict[str, Any]] = []
    for task in fixture["tasks"]:
        uid = task["id"]
        rec = units.get(uid) or {}
        rows.append({
            "unit_id": uid,
            "category": task["category"],
            "outcome": rec.get("outcome"),
            "reason": rec.get("reason"),
            "execution": rec.get("execution"),
            "completion": rec.get("completion"),
            "scoring": rec.get("scoring"),
            "limits": rec.get("limits"),
        })
    return rows


def _public_capability_qualification(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    caps = summary.get("capabilities") or {}
    out: dict[str, dict[str, Any]] = {}
    for cname in sorted(caps):
        val = caps[cname]
        if isinstance(val, dict):
            out[cname] = {
                "state": val.get("state", "UNKNOWN"),
                "provenance": val.get("provenance", "UNKNOWN"),
            }
        else:
            out[cname] = {"state": str(val), "provenance": "UNKNOWN"}
    return out


def _default_disclosure_scope() -> dict[str, Any]:
    return {
        "include_pricing_and_expenditure": True,
        "include_exposed_revision": True,
        "include_unit_outcomes": True,
        "include_api_performance": True,
        "include_context_observations": True,
        "include_supplemental_references": False,
        "authorized_public_fields": sorted(HOSTED_PUBLIC_ALLOWED_FIELDS - {"supplemental_evidence"}),
    }


def _validate_disclosure_scope(scope: Any) -> dict[str, Any]:
    if not isinstance(scope, dict):
        _fail("hosted.disclosure.scope", "disclosure_scope object required")
    bool_keys = (
        "include_pricing_and_expenditure",
        "include_exposed_revision",
        "include_unit_outcomes",
        "include_api_performance",
        "include_context_observations",
        "include_supplemental_references",
    )
    for k in bool_keys:
        if not isinstance(scope.get(k), bool):
            _fail(f"hosted.disclosure.scope.{k}", "boolean required")
    fields = scope.get("authorized_public_fields")
    if not isinstance(fields, list) or not fields or not all(isinstance(f, str) for f in fields):
        _fail("hosted.disclosure.scope.authorized_public_fields", "non-empty list of allowed public field names required")
    field_set = set(fields)
    unknown = sorted(field_set - HOSTED_PUBLIC_ALLOWED_FIELDS)
    if unknown:
        _fail(
            "hosted.disclosure.scope.authorized_public_fields",
            f"unauthorized public field(s) requested: {unknown}",
        )
    missing_req = sorted(HOSTED_PUBLIC_REQUIRED_FIELDS - field_set)
    if missing_req:
        _fail(
            "hosted.disclosure.scope.authorized_public_fields",
            f"mandatory scientific/comparability field(s) cannot be omitted: {missing_req}",
        )
    if scope["include_pricing_and_expenditure"] and "financial" not in field_set:
        _fail("hosted.disclosure.scope", "include_pricing_and_expenditure=true conflicts with omitting 'financial'")
    if scope["include_api_performance"] and "api_performance" not in field_set:
        _fail("hosted.disclosure.scope", "include_api_performance=true conflicts with omitting 'api_performance'")
    if scope["include_context_observations"] and not ({"context_summary", "context_observations"} <= field_set):
        _fail(
            "hosted.disclosure.scope",
            "include_context_observations=true requires both 'context_summary' and 'context_observations'",
        )
    if scope["include_supplemental_references"] and "supplemental_evidence" not in field_set:
        _fail(
            "hosted.disclosure.scope",
            "include_supplemental_references=true requires 'supplemental_evidence' in authorized_public_fields",
        )
    return {
        **{k: scope[k] for k in bool_keys},
        "authorized_public_fields": sorted(field_set),
    }


def _validate_supplemental_evidence(items: Any) -> list[dict[str, Any]]:
    if items is None:
        return []
    if not isinstance(items, list):
        _fail("hosted.supplemental", "supplemental_evidence must be a list of attributed records")
    cleaned: list[dict[str, Any]] = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            _fail(f"hosted.supplemental[{idx}]", "object required")
        required = ("record_id", "date", "scope", "manifest_sha256", "summary")
        for k in required:
            if not _is_nonempty_str(item.get(k)):
                _fail(f"hosted.supplemental[{idx}].{k}", "non-empty string required")
        if not _is_date(item["date"]):
            _fail(f"hosted.supplemental[{idx}].date", "YYYY-MM-DD required")
        if not _is_sha256(item["manifest_sha256"]):
            _fail(f"hosted.supplemental[{idx}].manifest_sha256", "64-hex SHA-256 required")
        entry: dict[str, Any] = {
            "record_id": item["record_id"],
            "date": item["date"],
            "scope": item["scope"],
            "manifest_sha256": item["manifest_sha256"],
            "summary": item["summary"],
            "alters_original_scientific_score": False,
            "alters_original_qualification_record": False,
        }
        if "calculated_expenditure_usd" in item and item["calculated_expenditure_usd"] is not None:
            dec = hosted_policy.parse_decimal(
                item["calculated_expenditure_usd"],
                f"hosted.supplemental[{idx}].calculated_expenditure_usd",
            )
            entry["calculated_expenditure_usd"] = hosted_budget.format_usd(dec)
            entry["calculated_expenditure_provenance"] = "DERIVED"
        hosted_public_safe(entry, field=f"hosted.supplemental[{idx}]")
        cleaned.append(entry)
    return cleaned


def prepare_hosted_acceptance_receipt(
    campaign_root: Path,
    *,
    reviewed_at: str,
    basis: str,
    review_source: Path,
    limitations: list[str] | tuple[str, ...] = (),
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Construct a schema-valid, evidence-bound Hosted scientific acceptance receipt draft.

    Replays the campaign offline and refuses synthetic, unverified, invalid,
    unresolved-review, or unresolved-financial campaigns. Never invents dates
    or private decision sources.
    """
    croot = Path(campaign_root)
    val = hosted_runner.validate_hosted_campaign(croot, canaries=canaries)
    sdir = croot / "sections" / hosted_runner.SECTION_NAME
    summary = store.read_json(sdir / "summary.json")
    profile = store.read_json(sdir / "profile.json")
    manifest = store.read_json(sdir / "manifest.json")

    if summary.get("evidence_kind") != "HOSTED_API":
        _fail("hosted.acceptance", "SYNTHETIC_HOSTED_TEST cannot receive scientific acceptance")
    if not _is_date(reviewed_at):
        _fail("hosted.acceptance.reviewed_at", "YYYY-MM-DD review date required")
    if not _is_nonempty_str(basis):
        _fail("hosted.acceptance.basis", "non-empty public-safe acceptance basis required")
    rsrc = Path(review_source)
    if not rsrc.is_file():
        _fail("hosted.acceptance.review_source", "existing private owner decision source file required")
    review_source_sha = policy.file_sha(rsrc)

    outcomes = _extract_effective_outcomes(summary)
    if outcomes["invalid"] > 0:
        _fail("hosted.acceptance", "cannot accept campaign with unresolved INVALID capability outcomes")
    if outcomes["indeterminate"] > 0:
        _fail("hosted.acceptance", "cannot accept campaign with unresolved INDETERMINATE capability outcomes")
    if Decimal(str(val["budget_unresolved_usd"])) != Decimal("0"):
        _fail("hosted.acceptance", "cannot accept campaign with unresolved financial exposure")

    rev_bindings = extract_review_bindings(croot)
    if not rev_bindings["review_complete"]:
        _fail("hosted.acceptance", f"pending qualitative review units remain: {rev_bindings['pending_units']}")

    attr = extract_implementation_attribution(croot)
    frozen_profile_path = croot / "frozen-profile.json"
    profile_file_sha = policy.file_sha(frozen_profile_path) if frozen_profile_path.is_file() else policy.file_sha(sdir / "profile.json")

    lim_list = [s.strip() for s in limitations if isinstance(s, str) and s.strip()]
    if not lim_list:
        lim_list = [
            "Evaluation family is Hosted API (hosted-baseline/1), independent from local Model/Core and Text Core.",
            "Backend hardware, model weights, parameter count, quantization, inference engine, and exact tokenizer are UNKNOWN.",
            "API timings are client-observed end-to-end metrics, not native GPU decode/prefill rates.",
        ]

    obs_id = (summary.get("model") or {}).get("observed_identity") or {}
    receipt = {
        "schema": ACCEPTANCE_SCHEMA,
        "decision": "HUMAN_ACCEPTED",
        "campaign_id": profile["campaign_id"],
        "subject": {
            "provider_id": profile["provider"]["id"],
            "model_key": profile["model"]["model_key"],
            "requested_model_id": profile["model"]["requested_model_id"],
            "returned_model_id": obs_id.get("returned_model"),
            "reasoning_arm": profile["reasoning"]["arm"],
            "reasoning_controls": profile["reasoning"].get("controls") or {},
        },
        "profile_id": profile["profile_id"],
        "profile_revision": summary["profile_revision"],
        "profile_file_sha256": profile_file_sha,
        "execution_implementation": _expected_execution_binding(attr),
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "fixture_sha256": summary["fixture_sha256"],
        "qualification_manifest_sha256": manifest["qualification_manifest_sha256"],
        "budget_ledger_sha256": manifest["budget_ledger_sha256"],
        "accepted_sections": {
            hosted_runner.SECTION_NAME: {
                "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
                "fixture_sha256": summary["fixture_sha256"],
                "manifest_sha256": val["manifest_sha256"],
                "effective_outcomes": outcomes,
            }
        },
        "review_bindings": {
            "review_package_sha256s": rev_bindings["review_package_sha256s"],
            "calibration_fixture_sha256": rev_bindings["calibration_fixture_sha256"],
            "review_binding_sha256": rev_bindings["review_binding_sha256"],
        },
        "reviewed_at": reviewed_at,
        "basis": basis.strip(),
        "limitations": lim_list,
        "review_source_sha256": review_source_sha,
        "private_acceptance_only": True,
        "grants_disclosure_authority": False,
    }
    hosted_public_safe(receipt, field="hosted.acceptance", canaries=canaries)
    return receipt


def validate_hosted_acceptance(
    campaign_root: Path,
    acceptance: dict[str, Any],
    review_source: Path,
    *,
    canaries: tuple[str, ...] = (),
    _validated: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Independently verify a Hosted scientific acceptance receipt against replayed evidence."""
    croot = Path(campaign_root)
    val = _validated if _validated is not None else hosted_runner.validate_hosted_campaign(croot, canaries=canaries)
    sdir = croot / "sections" / hosted_runner.SECTION_NAME
    summary = store.read_json(sdir / "summary.json")
    profile = store.read_json(sdir / "profile.json")
    manifest = store.read_json(sdir / "manifest.json")

    if summary.get("evidence_kind") != "HOSTED_API":
        _fail("hosted.acceptance", "SYNTHETIC_HOSTED_TEST is permanently ineligible for scientific acceptance")
    if not isinstance(acceptance, dict):
        _fail("hosted.acceptance", "acceptance receipt JSON object required")
    if acceptance.get("schema") != ACCEPTANCE_SCHEMA:
        _fail("hosted.acceptance.schema", f"expected {ACCEPTANCE_SCHEMA!r}")
    if acceptance.get("decision") != "HUMAN_ACCEPTED":
        _fail("hosted.acceptance.decision", "expected 'HUMAN_ACCEPTED'")
    if acceptance.get("grants_disclosure_authority") is not False:
        _fail(
            "hosted.acceptance.grants_disclosure_authority",
            "scientific acceptance must set grants_disclosure_authority=false; disclosure requires separate authority",
        )
    if not isinstance(acceptance.get("private_acceptance_only"), bool):
        _fail("hosted.acceptance.private_acceptance_only", "boolean required")
    if not _is_date(acceptance.get("reviewed_at")):
        _fail("hosted.acceptance.reviewed_at", "YYYY-MM-DD review date required")
    if not _is_nonempty_str(acceptance.get("basis")):
        _fail("hosted.acceptance.basis", "non-empty public-safe acceptance basis required")
    lims = acceptance.get("limitations")
    if not isinstance(lims, list) or not lims or not all(_is_nonempty_str(x) for x in lims):
        _fail("hosted.acceptance.limitations", "non-empty list of accepted scientific limitations required")

    # Private owner decision source binding (bytes hashed, never exported)
    rsrc = Path(review_source)
    if not rsrc.is_file():
        _fail("hosted.acceptance.review_source", "private owner decision source file missing")
    src_bytes = rsrc.read_bytes()
    if not src_bytes.strip():
        _fail("hosted.acceptance.review_source", "private owner decision source file is empty")
    if acceptance.get("review_source_sha256") != hashlib.sha256(src_bytes).hexdigest():
        _fail("hosted.acceptance.review_source_sha256", "private owner decision source SHA-256 mismatch")

    # Financial & scientific readiness gates
    if Decimal(str(val["budget_unresolved_usd"])) != Decimal("0"):
        _fail(
            "hosted.acceptance.financial",
            f"unresolved financial exposure ({val['budget_unresolved_usd']} USD) blocks scientific acceptance",
        )
    expected_outcomes = _extract_effective_outcomes(summary)
    if expected_outcomes["invalid"] > 0:
        _fail("hosted.acceptance.outcomes", "unresolved technical INVALID capability coverage blocks acceptance")
    if expected_outcomes["indeterminate"] > 0:
        _fail("hosted.acceptance.outcomes", "unresolved INDETERMINATE capability outcomes block acceptance")
    if expected_outcomes["performance_complete"] != expected_outcomes["performance_workloads"]:
        _fail("hosted.acceptance.outcomes", "incomplete API performance workloads block acceptance")

    # Exact identity & custody bindings
    if acceptance.get("campaign_id") != profile["campaign_id"]:
        _fail("hosted.acceptance.campaign_id", "campaign identity mismatch")
    if acceptance.get("profile_id") != profile["profile_id"]:
        _fail("hosted.acceptance.profile_id", "profile_id mismatch")
    if acceptance.get("profile_revision") != summary["profile_revision"]:
        _fail("hosted.acceptance.profile_revision", "frozen profile revision mismatch")
    frozen_profile_path = croot / "frozen-profile.json"
    expected_profile_sha = (
        policy.file_sha(frozen_profile_path)
        if frozen_profile_path.is_file()
        else policy.file_sha(sdir / "profile.json")
    )
    if acceptance.get("profile_file_sha256") != expected_profile_sha:
        _fail("hosted.acceptance.profile_file_sha256", "frozen-profile.json SHA-256 mismatch")

    obs_id = (summary.get("model") or {}).get("observed_identity") or {}
    expected_subject = {
        "provider_id": profile["provider"]["id"],
        "model_key": profile["model"]["model_key"],
        "requested_model_id": profile["model"]["requested_model_id"],
        "returned_model_id": obs_id.get("returned_model"),
        "reasoning_arm": profile["reasoning"]["arm"],
        "reasoning_controls": profile["reasoning"].get("controls") or {},
    }
    if acceptance.get("subject") != expected_subject:
        _fail("hosted.acceptance.subject", "provider/model/reasoning subject mismatch")

    attr = extract_implementation_attribution(croot)
    if acceptance.get("execution_implementation") != _expected_execution_binding(attr):
        _fail("hosted.acceptance.execution_implementation", "original execution implementation identity mismatch")

    if acceptance.get("methodology") != hosted_policy.METHODOLOGY_HOSTED_V1:
        _fail("hosted.acceptance.methodology", "methodology identity mismatch")
    if acceptance.get("fixture_sha256") != summary["fixture_sha256"]:
        _fail("hosted.acceptance.fixture_sha256", "fixture SHA-256 mismatch")
    if acceptance.get("qualification_manifest_sha256") != manifest["qualification_manifest_sha256"]:
        _fail("hosted.acceptance.qualification_manifest_sha256", "qualification manifest SHA-256 mismatch")
    if acceptance.get("budget_ledger_sha256") != manifest["budget_ledger_sha256"]:
        _fail("hosted.acceptance.budget_ledger_sha256", "budget ledger SHA-256 mismatch")

    # Section manifests & effective outcomes binding
    acc_sections = acceptance.get("accepted_sections")
    if not isinstance(acc_sections, dict) or set(acc_sections) != {hosted_runner.SECTION_NAME}:
        _fail("hosted.acceptance.accepted_sections", f"must bind exact accepted section(s) {{{hosted_runner.SECTION_NAME!r}}}")
    expected_section_rec = {
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "fixture_sha256": summary["fixture_sha256"],
        "manifest_sha256": val["manifest_sha256"],
        "effective_outcomes": expected_outcomes,
    }
    if acc_sections[hosted_runner.SECTION_NAME] != expected_section_rec:
        _fail("hosted.acceptance.accepted_sections", "accepted section manifest or effective outcomes mismatch")

    # Qualitative review package & definition bindings
    rev_bindings = extract_review_bindings(croot)
    if not rev_bindings["review_complete"]:
        _fail("hosted.acceptance.review_bindings", "qualitative review is incomplete")
    expected_rev_binding = {
        "review_package_sha256s": rev_bindings["review_package_sha256s"],
        "calibration_fixture_sha256": rev_bindings["calibration_fixture_sha256"],
        "review_binding_sha256": rev_bindings["review_binding_sha256"],
    }
    if acceptance.get("review_bindings") != expected_rev_binding:
        _fail("hosted.acceptance.review_bindings", "review package, calibration, or definition binding mismatch")

    # Reject unknown/extra keys in acceptance receipt
    allowed_keys = {
        "schema",
        "decision",
        "campaign_id",
        "subject",
        "profile_id",
        "profile_revision",
        "profile_file_sha256",
        "execution_implementation",
        "methodology",
        "fixture_sha256",
        "qualification_manifest_sha256",
        "budget_ledger_sha256",
        "accepted_sections",
        "review_bindings",
        "reviewed_at",
        "basis",
        "limitations",
        "review_source_sha256",
        "private_acceptance_only",
        "grants_disclosure_authority",
    }
    extra = sorted(set(acceptance) - allowed_keys)
    if extra:
        _fail("hosted.acceptance", f"unexpected field(s) in acceptance receipt: {extra}")

    hosted_public_safe(acceptance, field="hosted.acceptance", canaries=canaries)
    canonical_sha = policy.digest(acceptance)
    return {
        "verified": True,
        "schema": ACCEPTANCE_SCHEMA,
        "campaign_id": profile["campaign_id"],
        "acceptance_receipt_sha256": canonical_sha,
        "accepted_sections": sorted(acc_sections),
        "private_acceptance_only": acceptance["private_acceptance_only"],
        "grants_disclosure_authority": False,
        "advancement_source_eligible": True,
        "receipt": copy.deepcopy(acceptance),
    }


def _canonical_derivative_content(overlay: dict[str, Any]) -> dict[str, Any]:
    """Deterministic scientific content projection hashed by derivative_content_sha256.

    Excludes mutable envelope fields (disposition, publication_state,
    derivative_content_sha256, derivative_envelope_sha256, scientific_acceptance,
    disclosure_authorization) and verifier/exporter runtime attribution
    (verified_by, derivative_prepared_by) while retaining original executed_by
    and scored_and_finalized_by provenance, so preview -> authorize -> export ->
    cross-version verify is deterministic.

    Original exporter attribution (``derivative_prepared_by``) is independently
    bound by ``derivative_envelope_sha256`` so post-export alteration or deletion
    of ``derivative_prepared_by`` is always detected during verification.
    """
    content = copy.deepcopy(overlay)
    for k in (
        "schema",
        "disposition",
        "publication_state",
        "derivative_content_sha256",
        "derivative_envelope_sha256",
        "scientific_acceptance",
        "disclosure_authorization",
        "section_acceptances",
        "section_disclosures",
        "combined_disclosure_authorization",
    ):
        content.pop(k, None)
    if isinstance(content.get("implementation_attribution"), dict):
        ia = content["implementation_attribution"]
        ia.pop("verified_by", None)
        ia.pop("derivative_prepared_by", None)
    return content


def _validate_derivative_prepared_by(dpb: Any, *, field: str = "implementation_attribution.derivative_prepared_by") -> dict[str, Any]:
    """Require complete, well-formed original exporter attribution on every saved derivative (Area F)."""
    if not isinstance(dpb, dict):
        _fail(field, "missing or invalid derivative_prepared_by attribution block")
    if not _is_nonempty_str(dpb.get("attribution_class")):
        _fail(field, "attribution_class required")
    if not _is_sha256(dpb.get("source_sha256")) or not _is_sha256(dpb.get("fixtures_sha256")):
        _fail(field, "64-hex source_sha256 and fixtures_sha256 required")
    if dpb.get("exporter_schema") != EXPORT_SCHEMA:
        _fail(field, f"exporter_schema must equal {EXPORT_SCHEMA!r}")
    if not _is_nonempty_str(dpb.get("prepared_utc")):
        _fail(field, "prepared_utc timestamp required")
    return dpb


def _compute_derivative_envelope_sha256(overlay: dict[str, Any]) -> str:
    """Bind envelope disposition, scientific content hash, authority digests, and original derivative_prepared_by (Area F)."""
    dpb = (overlay.get("implementation_attribution") or {}).get("derivative_prepared_by")
    env_payload = {
        "schema": overlay.get("schema"),
        "disposition": overlay.get("disposition"),
        "publication_state": overlay.get("publication_state"),
        "derivative_content_sha256": overlay.get("derivative_content_sha256"),
        "original_derivative_prepared_by": dpb,
        "scientific_acceptance_sha256": (
            policy.digest(overlay["scientific_acceptance"])
            if overlay.get("scientific_acceptance") is not None else None
        ),
        "disclosure_authorization_sha256": (
            policy.digest(overlay["disclosure_authorization"])
            if overlay.get("disclosure_authorization") is not None else None
        ),
        "section_acceptances_sha256": (
            policy.digest(overlay["section_acceptances"])
            if overlay.get("section_acceptances") is not None else None
        ),
        "section_disclosures_sha256": (
            policy.digest(overlay["section_disclosures"])
            if overlay.get("section_disclosures") is not None else None
        ),
        "combined_disclosure_authorization_sha256": (
            policy.digest(overlay["combined_disclosure_authorization"])
            if overlay.get("combined_disclosure_authorization") is not None else None
        ),
    }
    return policy.digest(env_payload)


def _build_scientific_payload(
    campaign_root: Path,
    val: dict[str, Any],
    summary: dict[str, Any],
    profile: dict[str, Any],
    fixture: dict[str, Any],
    manifest: dict[str, Any],
    *,
    scope: dict[str, Any],
    supplemental_evidence: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build the allowlisted scientific content payload respecting disclosure_scope."""
    attr = extract_implementation_attribution(campaign_root)
    exp_fin = extract_expenditure_breakdown(campaign_root, profile)
    ctx_summary = summary.get("context_summary") or hosted_runner._summarize_context_observations(
        summary.get("context_observations") or {}, profile
    )
    obs_id = (summary.get("model") or {}).get("observed_identity") or {}
    model_block: dict[str, Any] = {
        "model_key": summary["model"]["model_key"],
        "requested_model_id": summary["model"]["requested_model_id"],
        "returned_model_id": obs_id.get("returned_model"),
        "exposed_revision": obs_id.get("exposed_revision") if scope["include_exposed_revision"] else None,
        "backend_fingerprint": obs_id.get("system_fingerprint") if scope["include_exposed_revision"] else None,
        "exposed_revision_disclosure": (
            "INCLUDED_AS_OBSERVED" if scope["include_exposed_revision"] else "OMITTED_BY_DISCLOSURE_SCOPE"
        ),
        "advertised_context_tokens": summary["model"]["advertised_context_tokens"],
        "backend_properties": summary["model"]["backend_properties"],
    }

    fin = summary["financial"]
    prov_conf_avail = bool(exp_fin["provider_confirmed_billing_available"])
    if scope["include_pricing_and_expenditure"]:
        financial_block: dict[str, Any] = {
            "currency": fin["currency"],
            "pricing_schedule_version": fin["pricing_schedule_version"],
            "pricing_effective_date": fin["pricing_effective_date"],
            "pricing_provenance": fin["pricing_provenance"],
            "reasoning_billing": fin["reasoning_billing"],
            "scientific_expenditure_usd": exp_fin["scientific_expenditure_usd"],
            "scientific_capability_expenditure_usd": exp_fin["scientific_capability_expenditure_usd"],
            "scientific_performance_expenditure_usd": exp_fin["scientific_performance_expenditure_usd"],
            "qualification_expenditure_usd": exp_fin["qualification_expenditure_usd"],
            "campaign_total_expenditure_usd": exp_fin["campaign_total_expenditure_usd"],
            "calculated_expenditure_usd": exp_fin["campaign_total_expenditure_usd"],
            "calculated_expenditure_provenance": "DERIVED",
            "estimated_settled_usd": exp_fin["campaign_total_expenditure_usd"],
            "provider_confirmed_usd": exp_fin["provider_confirmed_usd"],
            "provider_confirmed_billing_available": prov_conf_avail,
            "provider_confirmed_billing_note": fin.get(
                "provider_confirmed_billing_note",
                "provider_confirmed_usd == 0 means no provider invoice confirmation was recorded, not zero consumption.",
            ),
            "unresolved_usd": exp_fin["unresolved_usd"],
            "enforcement_bound_class": exp_fin["enforcement_bound_class"],
            "phase_requests": {
                "qualification": exp_fin["qualification_requests"],
                "scientific_capability": exp_fin["scientific_capability_requests"],
                "scientific_performance": exp_fin["scientific_performance_requests"],
                "scientific_total": exp_fin["scientific_requests"],
                "campaign_total": exp_fin["campaign_total_requests"],
            },
        }
    else:
        financial_block = {
            "disclosure_restricted": True,
            "reason": "Pricing and expenditure figures omitted per approved disclosure scope.",
            "provider_confirmed_billing_available": prov_conf_avail,
            "unresolved_usd": exp_fin["unresolved_usd"],
            "enforcement_bound_class": exp_fin["enforcement_bound_class"],
        }

    section_entry: dict[str, Any] = {
        "section": hosted_runner.SECTION_NAME,
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "profile_id": summary["profile_id"],
        "profile_revision": summary["profile_revision"],
        "fixture_id": summary["fixture_id"],
        "fixture_sha256": summary["fixture_sha256"],
        "manifest_sha256": val["manifest_sha256"],
        "qualification_manifest_sha256": manifest["qualification_manifest_sha256"],
        "capability_totals": summary["capability_totals"],
        "performance_totals": summary["performance_totals"],
        "categories": summary["categories"],
    }
    if scope["include_unit_outcomes"]:
        section_entry["unit_outcomes"] = _public_unit_outcomes(summary, fixture)

    full_fields: dict[str, Any] = {
        "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "evidence_kind": summary["evidence_kind"],
        "synthetic": summary["evidence_kind"] == "SYNTHETIC_HOSTED_TEST",
        "implementation_attribution": attr,
        "provider": summary["provider"],
        "model": model_block,
        "reasoning": summary["reasoning"],
        "evaluation_window": summary["evaluation_window"],
        "fixture_id": summary["fixture_id"],
        "fixture_sha256": summary["fixture_sha256"],
        "manifest_sha256": val["manifest_sha256"],
        "qualification_manifest_sha256": manifest["qualification_manifest_sha256"],
        "capability_qualification": _public_capability_qualification(summary),
        "capability_totals": summary["capability_totals"],
        "performance_totals": summary["performance_totals"],
        "categories": summary["categories"],
        "hosted_sections": [section_entry],
        "context_summary": ctx_summary,
        "context_observations": summary["context_observations"],
        "api_performance": summary["api_performance"],
        "dispatch_accounting": summary.get("dispatch_accounting"),
        "token_usage": summary["token_usage"],
        "financial": financial_block,
        "advancement_eligibility": summary["advancement_eligibility"],
        "limitations_and_comparability": [
            "Evaluation family is Hosted API (hosted-baseline/1), independent from local Model/Core and Text Core.",
            "Hosted and local results must not be merged into a shared ranking or denominator.",
            "Backend hardware, weights, parameter count, quantization, inference engine, and exact tokenizer are UNKNOWN unless independently verified.",
            "API timings are client-observed end-to-end metrics, never native GPU decode or prefill speed.",
            "Advertised context capacity is PROVIDER_REPORTED and never implies independently demonstrated usable context.",
            "Calculated expenditure is DERIVED from pricing schedule and provider-reported usage, never provider-confirmed invoice billing unless separately confirmed.",
            "No possession or local verification of remote model weights is implied.",
        ],
    }
    if scope["include_supplemental_references"] and supplemental_evidence:
        full_fields["supplemental_evidence"] = supplemental_evidence

    allowed = set(scope["authorized_public_fields"])
    payload: dict[str, Any] = {}
    for k, v in full_fields.items():
        if k in allowed:
            if k == "api_performance" and not scope["include_api_performance"]:
                continue
            if k in ("context_summary", "context_observations") and not scope["include_context_observations"]:
                continue
            if k == "supplemental_evidence" and not scope["include_supplemental_references"]:
                continue
            payload[k] = v
    return payload


def _verify_rights_record_consistency(rrec_bytes: bytes, rr: dict[str, Any]) -> None:
    """Ensure the hashed rights_record file does not contradict disclosure.rights_review (A1).

    Supports either a structured JSON rights determination (every present
    governing field must agree; any binding restriction or non-resolvable hold
    fails closed) or anchored UTF-8 prose (rejecting malformed JSON, requiring
    the exact provider_terms_effective_date anchor, and rejecting explicit
    denial/binding-restriction markers).
    """
    try:
        parsed = json.loads(rrec_bytes.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        try:
            text = rrec_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            _fail("hosted.disclosure.rights_record", "rights_record must be valid UTF-8")
        if text.lstrip().startswith(("{", "[")):
            _fail("hosted.disclosure.rights_record", "malformed JSON in rights_record")
        if rr["provider_terms_effective_date"] not in text:
            _fail(
                "hosted.disclosure.rights_record",
                "prose rights_record must cite the exact provider_terms_effective_date",
            )
        for bad_marker in (
            "BINDING_EXTERNAL_RESTRICTION",
            "IRREVOCABLE_PRIVATE_RESTRICTION",
            "RIGHTS_DENIED",
            "STATUS: DENIED",
        ):
            if re.search(rf"\b{re.escape(bad_marker)}\b", text, re.I):
                _fail(
                    "hosted.disclosure.rights_record",
                    f"rights_record contains binding restriction/denial marker {bad_marker!r}",
                )
        return

    if not isinstance(parsed, dict):
        _fail("hosted.disclosure.rights_record", "structured rights_record must be a JSON object")
    if parsed.get("binding_restriction") is True:
        _fail("hosted.disclosure.rights_record", "structured rights_record asserts a binding external restriction")
    rec_hold = parsed.get("hold_class")
    if rec_hold is not None and rec_hold in NON_RESOLVABLE_HOLD_CLASSES:
        _fail(
            "hosted.disclosure.rights_record",
            f"structured rights_record asserts non-resolvable hold_class {rec_hold!r}",
        )
    for key in (
        "status",
        "reviewed_at",
        "provider_terms_url",
        "provider_terms_effective_date",
        "benchmarking_permitted",
        "naming_attribution_permitted",
        "pricing_disclosure_permitted",
        "required_attributions",
        "restrictions",
    ):
        if key in parsed and parsed[key] != rr.get(key):
            _fail(
                f"hosted.disclosure.rights_record.{key}",
                f"disclosure receipt disagrees with hashed rights_record on {key!r}",
            )


def _verify_authorization_source_consistency(
    asrc_bytes: bytes,
    disclosure: dict[str, Any],
    *,
    profile: dict[str, Any],
) -> None:
    """Ensure the hashed authorization_source actually authorizes the exact disclosure scope (A1).

    Structured JSON sources must agree on every governing field present and
    cannot declare a non-resolvable hold class. Prose sources must not be
    malformed JSON and must explicitly cite the exact acceptance_receipt_sha256
    and proposed_derivative_sha256 anchors.
    """
    try:
        parsed = json.loads(asrc_bytes.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        try:
            text = asrc_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            _fail("hosted.disclosure.authorization_source", "authorization_source must be valid UTF-8")
        if text.lstrip().startswith(("{", "[")):
            _fail("hosted.disclosure.authorization_source", "malformed JSON in authorization_source")
        cited = set(re.findall(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text))
        needed = {disclosure["acceptance_receipt_sha256"], disclosure["proposed_derivative_sha256"]}
        if not (needed <= cited):
            _fail(
                "hosted.disclosure.authorization_source",
                "prose authorization_source must cite exact acceptance_receipt_sha256 and proposed_derivative_sha256",
            )
        for bad_cls in NON_RESOLVABLE_HOLD_CLASSES:
            if re.search(rf"\b{re.escape(bad_cls)}\b", text):
                _fail(
                    "hosted.disclosure.authorization_source",
                    f"authorization_source asserts non-resolvable hold class {bad_cls!r}",
                )
        return

    if not isinstance(parsed, dict):
        _fail("hosted.disclosure.authorization_source", "structured authorization_source must be a JSON object")
    src_hold = parsed.get("hold_class") or ((parsed.get("original_hold") or {}).get("hold_class") if isinstance(parsed.get("original_hold"), dict) else None)
    if src_hold is not None:
        if src_hold in NON_RESOLVABLE_HOLD_CLASSES:
            _fail(
                "hosted.disclosure.authorization_source",
                f"structured authorization_source asserts non-resolvable hold_class {src_hold!r}",
            )
        if src_hold != disclosure["original_hold"]["hold_class"]:
            _fail(
                "hosted.disclosure.authorization_source",
                "disclosure original_hold.hold_class disagrees with structured authorization_source",
            )
    for key in (
        "decision",
        "campaign_id",
        "profile_revision",
        "acceptance_receipt_sha256",
        "authorized_sections",
        "proposed_derivative_sha256",
        "disclosure_scope",
    ):
        if key in parsed and parsed[key] != disclosure.get(key):
            _fail(
                f"hosted.disclosure.authorization_source.{key}",
                f"disclosure receipt disagrees with structured authorization_source on {key!r}",
            )
    if "profile_hold_class" in parsed and profile.get("publication_hold_class") and parsed["profile_hold_class"] != profile["publication_hold_class"]:
        _fail("hosted.disclosure.authorization_source", "profile_hold_class mismatch")


def prepare_hosted_disclosure_preview(
    campaign_root: Path,
    *,
    acceptance: dict[str, Any],
    review_source: Path,
    rights_record: Path,
    rights_review: dict[str, Any],
    original_hold: dict[str, Any],
    disclosure_scope: dict[str, Any] | None = None,
    supplemental_evidence: list[dict[str, Any]] | None = None,
    authorized_at: str | None = None,
    authorization_basis: str | None = None,
    authorization_source: Path | None = None,
    preview_out: Path | None = None,
    draft_out: Path | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Prepare an inspectable held preview + disclosure draft bound to exact derivative_content_sha256 (A2).

    Resolves the operator workflow before final owner authorization without
    circularity and without creating a publication bypass: the preview is ALWAYS
    held (``NOT_FOR_PUBLICATION`` / ``ACCEPTED_PRIVATE``).
    """
    croot = Path(campaign_root)
    for out_p, label in ((preview_out, "preview_out"), (draft_out, "draft_out")):
        if out_p is not None and Path(out_p).resolve().is_relative_to(croot.resolve()):
            _fail(f"hosted.disclosure_prepare.{label}", "output must be outside campaign_root")

    val = hosted_runner.validate_hosted_campaign(croot, canaries=canaries)
    acc_res = validate_hosted_acceptance(
        croot, acceptance, Path(review_source), canaries=canaries, _validated=val
    )
    sdir = croot / "sections" / hosted_runner.SECTION_NAME
    profile = store.read_json(sdir / "profile.json")

    scope = _validate_disclosure_scope(disclosure_scope) if disclosure_scope is not None else _default_disclosure_scope()
    cleaned_supp = _validate_supplemental_evidence(supplemental_evidence)
    if cleaned_supp and not scope["include_supplemental_references"]:
        _fail("hosted.disclosure_prepare.conflict", "supplemental_evidence requires include_supplemental_references=true")

    # Validate hold class and rights record upfront so drafts fail closed on invalid/binding holds
    if not isinstance(original_hold, dict):
        _fail("hosted.disclosure_prepare.original_hold", "original_hold object required")
    prof_hold_cls = profile.get("publication_hold_class")
    hclass = original_hold.get("hold_class")
    if prof_hold_cls is not None and prof_hold_cls in NON_RESOLVABLE_HOLD_CLASSES:
        _fail("hosted.disclosure_prepare.original_hold", f"frozen profile declares non-resolvable hold class {prof_hold_cls!r}")
    if prof_hold_cls is not None and hclass != prof_hold_cls:
        _fail("hosted.disclosure_prepare.original_hold", f"hold_class {hclass!r} disagrees with frozen profile hold class {prof_hold_cls!r}")
    if hclass not in RESOLVABLE_HOLD_CLASSES:
        _fail("hosted.disclosure_prepare.original_hold", f"hold_class {hclass!r} is not a resolvable discretionary hold")

    rrec_path = Path(rights_record)
    if not rrec_path.is_file():
        _fail("hosted.disclosure_prepare.rights_record", "rights_record file missing")
    rrec_bytes = rrec_path.read_bytes()
    if not rrec_bytes.strip():
        _fail("hosted.disclosure_prepare.rights_record", "rights_record file is empty")
    rr_bound = copy.deepcopy(rights_review)
    rr_bound["rights_record_sha256"] = hashlib.sha256(rrec_bytes).hexdigest()
    if rr_bound.get("status") not in RIGHTS_REVIEW_CLEARED_STATUSES:
        _fail("hosted.disclosure_prepare.rights_review", f"rights review status {rr_bound.get('status')!r} does not clear disclosure")
    if scope["include_pricing_and_expenditure"] and not rr_bound.get("pricing_disclosure_permitted"):
        _fail("hosted.disclosure_prepare.conflict", "scope includes pricing/expenditure but rights_review forbids it")
    _verify_rights_record_consistency(rrec_bytes, rr_bound)

    held_preview = export_hosted_derivative(
        croot,
        acceptance=acceptance,
        review_source=review_source,
        disclosure_scope=scope,
        supplemental_evidence=cleaned_supp,
        destination=preview_out,
        canaries=canaries,
    )
    content_sha = held_preview["derivative_content_sha256"]
    auth_src_sha = None
    if authorization_source is not None:
        ap = Path(authorization_source)
        if not ap.is_file():
            _fail("hosted.disclosure_prepare.authorization_source", "authorization_source file missing")
        auth_src_sha = policy.file_sha(ap)

    draft = {
        "schema": DISCLOSURE_SCHEMA,
        "decision": "DISCLOSURE_AUTHORIZED",
        "campaign_id": profile["campaign_id"],
        "profile_revision": acc_res["receipt"]["profile_revision"],
        "acceptance_receipt_sha256": acc_res["acceptance_receipt_sha256"],
        "authorized_sections": {
            sname: sdata["manifest_sha256"]
            for sname, sdata in acc_res["receipt"]["accepted_sections"].items()
        },
        "original_hold": {
            "disposition": profile["publication_disposition"],
            "hold_class": hclass,
            "reason": original_hold.get("reason", ""),
            "resolution_basis": original_hold.get("resolution_basis", ""),
        },
        "rights_review": rr_bound,
        "disclosure_scope": scope,
        "proposed_derivative_sha256": content_sha,
        "authorized_at": authorized_at,
        "authorization_basis": authorization_basis,
        "authorization_source_sha256": auth_src_sha,
    }
    if draft_out is not None:
        dpath = Path(draft_out)
        dpath.parent.mkdir(parents=True, exist_ok=True)
        with dpath.open("xb") as fh:
            fh.write(policy.canonical(draft) + b"\n")
        try:
            os.chmod(dpath, 0o600)
        except OSError:
            pass

    return {
        "status": "HELD_PREVIEW_PREPARED",
        "disposition": "NOT_FOR_PUBLICATION",
        "publication_state": held_preview["publication_state"],
        "acceptance_receipt_sha256": acc_res["acceptance_receipt_sha256"],
        "derivative_content_sha256": content_sha,
        "preview_written": str(preview_out) if preview_out is not None else None,
        "draft_written": str(draft_out) if draft_out is not None else None,
        "disclosure_draft": draft,
    }


def validate_hosted_disclosure(
    campaign_root: Path,
    acceptance: dict[str, Any],
    review_source: Path,
    disclosure: dict[str, Any],
    authorization_source: Path,
    rights_record: Path,
    *,
    supplemental_evidence: list[dict[str, Any]] | None = None,
    hold_authority_record: Path | None = None,
    canaries: tuple[str, ...] = (),
    _validated: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate an append-only Hosted disclosure authorization against replayed evidence & acceptance."""
    croot = Path(campaign_root)
    val = _validated if _validated is not None else hosted_runner.validate_hosted_campaign(croot, canaries=canaries)
    sdir = croot / "sections" / hosted_runner.SECTION_NAME
    summary = store.read_json(sdir / "summary.json")
    profile = store.read_json(sdir / "profile.json")
    fixture = store.read_json(sdir / "fixture.json")
    manifest = store.read_json(sdir / "manifest.json")

    if summary.get("evidence_kind") != "HOSTED_API":
        _fail("hosted.disclosure", "SYNTHETIC_HOSTED_TEST is permanently ineligible for public disclosure")

    acc_res = validate_hosted_acceptance(
        croot, acceptance, review_source, canaries=canaries, _validated=val
    )

    if not isinstance(disclosure, dict):
        _fail("hosted.disclosure", "disclosure authorization JSON object required")
    if disclosure.get("schema") != DISCLOSURE_SCHEMA:
        _fail("hosted.disclosure.schema", f"expected {DISCLOSURE_SCHEMA!r}")
    if disclosure.get("decision") != "DISCLOSURE_AUTHORIZED":
        _fail("hosted.disclosure.decision", "expected 'DISCLOSURE_AUTHORIZED'")
    if disclosure.get("campaign_id") != profile["campaign_id"]:
        _fail("hosted.disclosure.campaign_id", "campaign identity mismatch")
    if disclosure.get("profile_revision") != summary["profile_revision"]:
        _fail("hosted.disclosure.profile_revision", "frozen profile revision mismatch")
    if disclosure.get("acceptance_receipt_sha256") != acc_res["acceptance_receipt_sha256"]:
        _fail("hosted.disclosure.acceptance_receipt_sha256", "acceptance receipt SHA-256 mismatch")

    auth_sections = disclosure.get("authorized_sections")
    if not isinstance(auth_sections, dict) or not auth_sections:
        _fail("hosted.disclosure.authorized_sections", "non-empty section manifest mapping required")
    acc_sections = acceptance["accepted_sections"]
    if not (set(auth_sections) <= set(acc_sections)):
        _fail("hosted.disclosure.authorized_sections", "disclosure names section(s) not covered by scientific acceptance")
    for sname, msha in auth_sections.items():
        if msha != acc_sections[sname]["manifest_sha256"]:
            _fail("hosted.disclosure.authorized_sections", f"section {sname!r} manifest SHA-256 mismatch")

    # Original hold classification & authority check (fail closed on non-resolvable or reclassified holds; A1)
    oh = disclosure.get("original_hold")
    if not isinstance(oh, dict):
        _fail("hosted.disclosure.original_hold", "original_hold object required")
    if oh.get("disposition") != profile["publication_disposition"]:
        _fail(
            "hosted.disclosure.original_hold.disposition",
            f"must match frozen profile disposition {profile['publication_disposition']!r}",
        )
    prof_hold_cls = profile.get("publication_hold_class")
    hclass = oh.get("hold_class")
    if hclass not in ALL_HOLD_CLASSES:
        _fail("hosted.disclosure.original_hold.hold_class", f"invalid hold_class; allowed: {ALL_HOLD_CLASSES}")
    if prof_hold_cls is not None:
        if prof_hold_cls in NON_RESOLVABLE_HOLD_CLASSES and prof_hold_cls != "AMBIGUOUS_AUTHORITY":
            _fail(
                "hosted.disclosure.original_hold.hold_class",
                f"frozen profile declares non-resolvable hold class {prof_hold_cls!r}; cannot be reclassified",
            )
        if prof_hold_cls == "AMBIGUOUS_AUTHORITY":
            # Legitimate independent evidence can resolve an initially ambiguous hold
            # without rewriting the frozen profile, ONLY when bound via authority_record_sha256.
            if not _is_sha256(oh.get("authority_record_sha256")) or hold_authority_record is None:
                _fail(
                    "hosted.disclosure.original_hold.hold_class",
                    "frozen profile AMBIGUOUS_AUTHORITY requires bound independent hold_authority_record to resolve",
                )
        elif hclass != prof_hold_cls:
            _fail(
                "hosted.disclosure.original_hold.hold_class",
                f"unsupported reclassification from frozen profile hold class {prof_hold_cls!r} to {hclass!r}",
            )
    if hclass in NON_RESOLVABLE_HOLD_CLASSES:
        _fail(
            "hosted.disclosure.original_hold.hold_class",
            f"hold class {hclass!r} cannot be superseded by discretionary disclosure authorization",
        )
    if oh.get("authority_record_sha256") is not None:
        if not _is_sha256(oh.get("authority_record_sha256")) or hold_authority_record is None:
            _fail("hosted.disclosure.original_hold.authority_record_sha256", "matching hold_authority_record file required")
        har_path = Path(hold_authority_record)
        if not har_path.is_file() or policy.file_sha(har_path) != oh["authority_record_sha256"]:
            _fail("hosted.disclosure.original_hold.authority_record_sha256", "hold_authority_record SHA-256 mismatch")
        try:
            har_obj = json.loads(har_path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            har_obj = None
        if isinstance(har_obj, dict):
            if har_obj.get("hold_class") != hclass:
                _fail("hosted.disclosure.original_hold.authority_record_sha256", "hold_authority_record hold_class disagrees with disclosure")
            if "campaign_id" in har_obj and har_obj["campaign_id"] != profile["campaign_id"]:
                _fail("hosted.disclosure.original_hold.authority_record_sha256", "hold_authority_record campaign_id mismatch")
    if not _is_nonempty_str(oh.get("reason")):
        _fail("hosted.disclosure.original_hold.reason", "original hold reason required")
    if not _is_nonempty_str(oh.get("resolution_basis")):
        _fail("hosted.disclosure.original_hold.resolution_basis", "explicit discretionary hold resolution basis required")

    # Provider rights review verification (fail closed on missing, pending, denied, or conflicting rights)
    rr = disclosure.get("rights_review")
    if not isinstance(rr, dict):
        _fail("hosted.disclosure.rights_review", "rights_review object required")
    rstatus = rr.get("status")
    if rstatus not in RIGHTS_REVIEW_ALL_STATUSES:
        _fail("hosted.disclosure.rights_review.status", f"invalid status; allowed: {RIGHTS_REVIEW_ALL_STATUSES}")
    if rstatus not in RIGHTS_REVIEW_CLEARED_STATUSES:
        _fail(
            "hosted.disclosure.rights_review.status",
            f"rights review status {rstatus!r} does not clear public disclosure",
        )
    if not _is_date(rr.get("reviewed_at")):
        _fail("hosted.disclosure.rights_review.reviewed_at", "YYYY-MM-DD rights review date required")
    if not _is_nonempty_str(rr.get("provider_terms_url")) or not str(rr["provider_terms_url"]).startswith("https://"):
        _fail("hosted.disclosure.rights_review.provider_terms_url", "HTTPS provider terms URL required")
    if not _is_date(rr.get("provider_terms_effective_date")):
        _fail("hosted.disclosure.rights_review.provider_terms_effective_date", "YYYY-MM-DD provider terms effective date required")
    if rr.get("benchmarking_permitted") is not True:
        _fail("hosted.disclosure.rights_review.benchmarking_permitted", "provider rights must permit public benchmarking")
    if rr.get("naming_attribution_permitted") is not True:
        _fail("hosted.disclosure.rights_review.naming_attribution_permitted", "provider rights must permit provider/model naming attribution")
    if not isinstance(rr.get("pricing_disclosure_permitted"), bool):
        _fail("hosted.disclosure.rights_review.pricing_disclosure_permitted", "boolean required")
    for list_key in ("required_attributions", "restrictions"):
        lv = rr.get(list_key)
        if not isinstance(lv, list) or not all(_is_nonempty_str(x) for x in lv):
            _fail(f"hosted.disclosure.rights_review.{list_key}", "list of non-empty strings required")
    if rstatus == "CLEARED_WITH_RESTRICTIONS" and not rr["restrictions"]:
        _fail("hosted.disclosure.rights_review.restrictions", "CLEARED_WITH_RESTRICTIONS requires explicit restriction entries")

    rrec_path = Path(rights_record)
    if not rrec_path.is_file():
        _fail("hosted.disclosure.rights_record", "rights review record file missing")
    rrec_bytes = rrec_path.read_bytes()
    if not rrec_bytes.strip():
        _fail("hosted.disclosure.rights_record", "rights review record file is empty")
    if rr.get("rights_record_sha256") != hashlib.sha256(rrec_bytes).hexdigest():
        _fail("hosted.disclosure.rights_review.rights_record_sha256", "rights review record SHA-256 mismatch")
    _verify_rights_record_consistency(rrec_bytes, rr)

    # Disclosure scope & conflict checking
    scope = _validate_disclosure_scope(disclosure.get("disclosure_scope"))
    if scope["include_pricing_and_expenditure"] and not rr["pricing_disclosure_permitted"]:
        _fail(
            "hosted.disclosure.conflict",
            "disclosure_scope requests pricing/expenditure but rights_review forbids pricing disclosure",
        )

    # Owner disclosure authorization source binding
    if not _is_date(disclosure.get("authorized_at")):
        _fail("hosted.disclosure.authorized_at", "YYYY-MM-DD authorization date required")
    if not _is_nonempty_str(disclosure.get("authorization_basis")):
        _fail("hosted.disclosure.authorization_basis", "non-empty owner authorization basis required")
    asrc_path = Path(authorization_source)
    if not asrc_path.is_file():
        _fail("hosted.disclosure.authorization_source", "private owner authorization source file missing")
    asrc_bytes = asrc_path.read_bytes()
    if not asrc_bytes.strip():
        _fail("hosted.disclosure.authorization_source", "private owner authorization source file is empty")
    if disclosure.get("authorization_source_sha256") != hashlib.sha256(asrc_bytes).hexdigest():
        _fail("hosted.disclosure.authorization_source_sha256", "owner authorization source SHA-256 mismatch")

    if not _is_sha256(disclosure.get("proposed_derivative_sha256")):
        _fail("hosted.disclosure.proposed_derivative_sha256", "64-hex proposed_derivative_sha256 required")
    _verify_authorization_source_consistency(asrc_bytes, disclosure, profile=profile)

    allowed_keys = {
        "schema",
        "decision",
        "campaign_id",
        "profile_revision",
        "acceptance_receipt_sha256",
        "authorized_sections",
        "original_hold",
        "rights_review",
        "disclosure_scope",
        "proposed_derivative_sha256",
        "authorized_at",
        "authorization_basis",
        "authorization_source_sha256",
    }
    extra = sorted(set(disclosure) - allowed_keys)
    if extra:
        _fail("hosted.disclosure", f"unexpected field(s) in disclosure authorization: {extra}")

    hosted_public_safe(disclosure, field="hosted.disclosure", canaries=canaries)

    # Bind exact deterministic canonical derivative content hash
    cleaned_supp = _validate_supplemental_evidence(supplemental_evidence)
    if cleaned_supp and not scope["include_supplemental_references"]:
        _fail(
            "hosted.disclosure.conflict",
            "supplemental_evidence supplied but disclosure_scope.include_supplemental_references is false",
        )
    payload = _build_scientific_payload(
        croot, val, summary, profile, fixture, manifest,
        scope=scope, supplemental_evidence=cleaned_supp,
    )
    computed_content_sha = policy.digest(_canonical_derivative_content(payload))
    if disclosure["proposed_derivative_sha256"] != computed_content_sha:
        _fail(
            "hosted.disclosure.proposed_derivative_sha256",
            f"proposed derivative digest {disclosure['proposed_derivative_sha256']!r} does not match "
            f"regenerated canonical derivative content {computed_content_sha!r}",
        )

    return {
        "verified": True,
        "schema": DISCLOSURE_SCHEMA,
        "campaign_id": profile["campaign_id"],
        "acceptance_receipt_sha256": acc_res["acceptance_receipt_sha256"],
        "disclosure_authorization_sha256": policy.digest(disclosure),
        "derivative_content_sha256": computed_content_sha,
        "scope": scope,
        "acceptance": acc_res["receipt"],
        "disclosure": copy.deepcopy(disclosure),
    }


def export_hosted_derivative(
    campaign_root: Path,
    *,
    acceptance: dict[str, Any] | None = None,
    review_source: Path | None = None,
    disclosure: dict[str, Any] | None = None,
    authorization_source: Path | None = None,
    rights_record: Path | None = None,
    hold_authority_record: Path | None = None,
    disclosure_scope: dict[str, Any] | None = None,
    supplemental_evidence: list[dict[str, Any]] | None = None,
    destination: Path | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Generate a verified Hosted public-safe derivative (held by default; PUBLICATION_READY only with full bound authority).

    Plain invocation (no disclosure inputs) ALWAYS stays ``NOT_FOR_PUBLICATION``
    (``HELD_PRIVATE`` or ``ACCEPTED_PRIVATE``). Never mutates campaign evidence
    or external registries.
    """
    if (acceptance is None) != (review_source is None):
        _fail("hosted.export", "acceptance receipt and private review_source must be supplied together")
    disc_inputs = (disclosure is not None, authorization_source is not None, rights_record is not None)
    if any(disc_inputs) and not all(disc_inputs):
        _fail("hosted.export", "disclosure authorization, authorization_source, and rights_record must be supplied together")
    if disclosure is not None and acceptance is None:
        _fail("hosted.export", "disclosure authorization requires a validated scientific acceptance receipt")

    croot = Path(campaign_root)
    if destination is not None:
        dest_resolved = Path(destination).resolve()
        if dest_resolved.is_relative_to(croot.resolve()):
            _fail("hosted.export.destination", "derivative destination must be outside campaign_root to preserve sealed evidence")

    val = hosted_runner.validate_hosted_campaign(croot, canaries=canaries)
    sdir = croot / "sections" / hosted_runner.SECTION_NAME
    summary = store.read_json(sdir / "summary.json")
    profile = store.read_json(sdir / "profile.json")
    fixture = store.read_json(sdir / "fixture.json")
    manifest = store.read_json(sdir / "manifest.json")

    cleaned_supp = _validate_supplemental_evidence(supplemental_evidence)

    validated_acceptance: dict[str, Any] | None = None
    validated_disclosure: dict[str, Any] | None = None
    effective_scope = _validate_disclosure_scope(disclosure_scope) if disclosure_scope is not None else _default_disclosure_scope()
    if cleaned_supp and disclosure is None and disclosure_scope is None:
        effective_scope["include_supplemental_references"] = True
        effective_scope["authorized_public_fields"] = sorted(
            set(effective_scope["authorized_public_fields"]) | {"supplemental_evidence"}
        )

    if acceptance is not None:
        acc_res = validate_hosted_acceptance(
            croot, acceptance, Path(review_source), canaries=canaries, _validated=val
        )
        validated_acceptance = acc_res["receipt"]

    if disclosure is not None:
        if disclosure_scope is not None and _validate_disclosure_scope(disclosure_scope) != _validate_disclosure_scope(disclosure.get("disclosure_scope")):
            _fail("hosted.export.scope", "explicit disclosure_scope disagrees with disclosure authorization receipt")
        disc_res = validate_hosted_disclosure(
            croot,
            acceptance,
            Path(review_source),
            disclosure,
            Path(authorization_source),
            Path(rights_record),
            supplemental_evidence=cleaned_supp,
            hold_authority_record=hold_authority_record,
            canaries=canaries,
            _validated=val,
        )
        validated_disclosure = disc_res["disclosure"]
        effective_scope = disc_res["scope"]

    payload = _build_scientific_payload(
        croot, val, summary, profile, fixture, manifest,
        scope=effective_scope, supplemental_evidence=cleaned_supp,
    )
    content_sha = policy.digest(_canonical_derivative_content(payload))

    if summary.get("evidence_kind") == "SYNTHETIC_HOSTED_TEST":
        disposition = "NOT_FOR_PUBLICATION"
        pub_state = "HELD_PRIVATE"
    elif validated_disclosure is not None:
        disposition = "PUBLICATION_READY"
        pub_state = "PUBLICATION_READY"
    elif validated_acceptance is not None:
        disposition = "NOT_FOR_PUBLICATION"
        pub_state = "ACCEPTED_PRIVATE"
    else:
        disposition = "NOT_FOR_PUBLICATION"
        pub_state = "HELD_PRIVATE"

    overlay: dict[str, Any] = {
        "schema": EXPORT_SCHEMA,
        "disposition": disposition,
        "publication_state": pub_state,
        "derivative_content_sha256": content_sha,
        **payload,
    }
    if validated_acceptance is not None:
        overlay["scientific_acceptance"] = validated_acceptance
    if validated_disclosure is not None:
        overlay["disclosure_authorization"] = validated_disclosure
    overlay["derivative_envelope_sha256"] = _compute_derivative_envelope_sha256(overlay)

    hosted_public_safe(overlay, field="hosted_derivative", canaries=canaries)

    if destination is not None:
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as fh:
            fh.write(policy.canonical(overlay) + b"\n")
        if pub_state != "PUBLICATION_READY":
            try:
                os.chmod(dest, 0o600)
            except OSError:
                pass

    return overlay


def verify_hosted_derivative(
    campaign_root: Path,
    derivative_path: Path,
    *,
    acceptance: dict[str, Any] | None = None,
    review_source: Path | None = None,
    disclosure: dict[str, Any] | None = None,
    authorization_source: Path | None = None,
    rights_record: Path | None = None,
    hold_authority_record: Path | None = None,
    supplemental_evidence: list[dict[str, Any]] | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Independently verify a saved Hosted derivative file against replayed evidence (non-mutating)."""
    croot = Path(campaign_root)
    dpath = Path(derivative_path)
    if not dpath.is_file():
        _fail("hosted.verify_derivative", "derivative file not found")
    saved = store.read_json(dpath)
    if not isinstance(saved, dict):
        _fail("hosted.verify_derivative", "derivative must be a JSON object")
    if saved.get("schema") != EXPORT_SCHEMA:
        _fail("hosted.verify_derivative.schema", f"expected {EXPORT_SCHEMA!r}")

    # Strict private-data isolation on saved derivative first
    hosted_public_safe(saved, field="hosted.verify_derivative", canaries=canaries)

    # Reject any unauthorized top-level keys
    allowed_top = HOSTED_PUBLIC_ALLOWED_FIELDS | {
        "schema",
        "disposition",
        "publication_state",
        "derivative_content_sha256",
        "derivative_envelope_sha256",
        "scientific_acceptance",
        "disclosure_authorization",
    }
    extra_top = sorted(set(saved) - allowed_top)
    if extra_top:
        _fail("hosted.verify_derivative", f"unauthorized field(s) in derivative: {extra_top}")

    # Held previews must never impersonate PUBLICATION_READY
    if saved.get("disposition") == "PUBLICATION_READY" or saved.get("publication_state") == "PUBLICATION_READY":
        if disclosure is None or acceptance is None:
            _fail(
                "hosted.verify_derivative",
                "PUBLICATION_READY derivative requires full acceptance and disclosure authorization inputs for verification",
            )
        if saved.get("synthetic") or saved.get("evidence_kind") != "HOSTED_API":
            _fail("hosted.verify_derivative", "synthetic derivative cannot be PUBLICATION_READY")

    # Determine scope from disclosure if present, else infer from saved derivative fields
    inferred_scope: dict[str, Any] | None = None
    if disclosure is None:
        fin = saved.get("financial") or {}
        model_b = saved.get("model") or {}
        sec0 = (saved.get("hosted_sections") or [{}])[0]
        inferred_scope = {
            "include_pricing_and_expenditure": ("financial" in saved and not bool(fin.get("disclosure_restricted"))),
            "include_exposed_revision": model_b.get("exposed_revision_disclosure") != "OMITTED_BY_DISCLOSURE_SCOPE",
            "include_unit_outcomes": "unit_outcomes" in sec0,
            "include_api_performance": "api_performance" in saved,
            "include_context_observations": "context_observations" in saved,
            "include_supplemental_references": "supplemental_evidence" in saved,
            "authorized_public_fields": sorted(set(saved) & HOSTED_PUBLIC_ALLOWED_FIELDS),
        }

    regenerated = export_hosted_derivative(
        croot,
        acceptance=acceptance,
        review_source=review_source,
        disclosure=disclosure,
        authorization_source=authorization_source,
        rights_record=rights_record,
        hold_authority_record=hold_authority_record,
        disclosure_scope=inferred_scope,
        supplemental_evidence=supplemental_evidence if supplemental_evidence is not None else saved.get("supplemental_evidence"),
        canaries=canaries,
    )

    if saved.get("disposition") != regenerated["disposition"]:
        _fail(
            "hosted.verify_derivative.disposition",
            f"disposition mismatch: saved={saved.get('disposition')!r} != expected={regenerated['disposition']!r}",
        )
    if saved.get("publication_state") != regenerated["publication_state"]:
        _fail(
            "hosted.verify_derivative.publication_state",
            f"publication_state mismatch: saved={saved.get('publication_state')!r} != expected={regenerated['publication_state']!r}",
        )

    saved_content = _canonical_derivative_content(saved)
    regen_content = _canonical_derivative_content(regenerated)
    saved_sha = policy.digest(saved_content)
    regen_sha = policy.digest(regen_content)
    if saved.get("derivative_content_sha256") != saved_sha or saved_sha != regen_sha or saved_content != regen_content:
        _fail("hosted.verify_derivative", "derivative scientific content or digest does not match replayed evidence")

    if saved.get("scientific_acceptance") != regenerated.get("scientific_acceptance"):
        _fail("hosted.verify_derivative", "scientific_acceptance receipt mismatch")
    if saved.get("disclosure_authorization") != regenerated.get("disclosure_authorization"):
        _fail("hosted.verify_derivative", "disclosure_authorization receipt mismatch")

    # Area F: Verify original exporter attribution is present, well-formed, and bound by derivative_envelope_sha256
    orig_dpb = _validate_derivative_prepared_by(
        (saved.get("implementation_attribution") or {}).get("derivative_prepared_by"),
        field="hosted.verify_derivative.derivative_prepared_by",
    )
    expected_env_sha = _compute_derivative_envelope_sha256(saved)
    if saved.get("derivative_envelope_sha256") != expected_env_sha:
        _fail(
            "hosted.verify_derivative.envelope",
            "derivative_envelope_sha256 missing or mismatched (original exporter attribution or envelope was altered)",
        )

    return {
        "verified": True,
        "schema": EXPORT_SCHEMA,
        "derivative_file_sha256": policy.file_sha(dpath),
        "derivative_content_sha256": regen_sha,
        "derivative_envelope_sha256": expected_env_sha,
        "disposition": regenerated["disposition"],
        "publication_state": regenerated["publication_state"],
        "synthetic": regenerated["synthetic"],
        "original_derivative_prepared_by": orig_dpb,
        "verified_by": current_implementation_identity(),
    }


def inspect_hosted_disposition(
    campaign_root: Path,
    *,
    acceptance: dict[str, Any] | None = None,
    review_source: Path | None = None,
    disclosure: dict[str, Any] | None = None,
    authorization_source: Path | None = None,
    rights_record: Path | None = None,
    hold_authority_record: Path | None = None,
    supplemental_evidence: list[dict[str, Any]] | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Inspect all six Hosted scientific & publication lifecycle axes with actionable diagnostics."""
    croot = Path(campaign_root)
    sdir = croot / "sections" / hosted_runner.SECTION_NAME
    blockers: list[str] = []

    if not (sdir / "manifest.json").is_file():
        return {
            "campaign_id": croot.name,
            "technical_verification": "NOT_FINALIZED",
            "independent_review": "PENDING",
            "scientific_acceptance": "NOT_ACCEPTED",
            "disclosure_eligibility": "INELIGIBLE_UNVERIFIED",
            "disclosure_authorization": "NOT_AUTHORIZED",
            "publication_state": "HELD_PRIVATE",
            "advancement_source_eligible": False,
            "blockers": ["hosted-baseline section is not finalized (manifest.json missing)"],
        }

    try:
        val = hosted_runner.validate_hosted_campaign(croot, canaries=canaries)
        tech_state = "VERIFIED"
    except policy.CheckError as exc:
        return {
            "campaign_id": croot.name,
            "technical_verification": "VERIFICATION_FAILED",
            "independent_review": "INVALID",
            "scientific_acceptance": "NOT_ACCEPTED",
            "disclosure_eligibility": "INELIGIBLE_UNVERIFIED",
            "disclosure_authorization": "NOT_AUTHORIZED",
            "publication_state": "HELD_PRIVATE",
            "advancement_source_eligible": False,
            "blockers": [f"offline replay verification failed: {exc}"],
        }

    summary = store.read_json(sdir / "summary.json")
    profile = store.read_json(sdir / "profile.json")
    rev_bindings = extract_review_bindings(croot)
    outcomes = _extract_effective_outcomes(summary)
    unresolved_usd = Decimal(str(val["budget_unresolved_usd"]))

    if not rev_bindings["required_units"]:
        review_state = "NOT_REQUIRED"
    elif rev_bindings["review_complete"]:
        review_state = "COMPLETE"
    else:
        review_state = "PENDING"
        blockers.append(f"pending qualitative review units: {rev_bindings['pending_units']}")

    # Disclosure eligibility
    orig_disp = profile.get("publication_disposition")
    if summary.get("evidence_kind") == "SYNTHETIC_HOSTED_TEST":
        disc_elig = "PERMANENTLY_INELIGIBLE_SYNTHETIC"
        blockers.append("SYNTHETIC_HOSTED_TEST evidence is permanently ineligible for scientific publication")
    elif outcomes["invalid"] > 0 or outcomes["indeterminate"] > 0:
        disc_elig = "INELIGIBLE_SCIENTIFIC_INVALID"
        blockers.append(
            f"unresolved scientific outcomes (invalid={outcomes['invalid']}, indeterminate={outcomes['indeterminate']})"
        )
    elif unresolved_usd != Decimal("0"):
        disc_elig = "INELIGIBLE_UNRESOLVED_FINANCIAL"
        blockers.append(f"unresolved financial exposure: {val['budget_unresolved_usd']} USD")
    elif orig_disp == "NOT_FOR_PUBLICATION":
        disc_elig = "HOLD_REQUIRES_AUTHORITY_REVIEW"
    else:
        disc_elig = "ELIGIBLE_PENDING_AUTHORIZATION"

    # Scientific acceptance
    acc_state = "NOT_ACCEPTED"
    acc_sha = None
    adv_source_eligible = False
    if acceptance is not None or review_source is not None:
        if acceptance is None or review_source is None:
            acc_state = "INVALID_RECEIPT"
            blockers.append("acceptance receipt and review_source must be provided together")
        else:
            try:
                acc_res = validate_hosted_acceptance(
                    croot, acceptance, Path(review_source), canaries=canaries, _validated=val
                )
                acc_state = "HUMAN_ACCEPTED"
                acc_sha = acc_res["acceptance_receipt_sha256"]
                adv_source_eligible = True
            except policy.CheckError as exc:
                acc_state = "INVALID_RECEIPT"
                blockers.append(f"scientific acceptance rejected: {exc}")
    else:
        if summary.get("evidence_kind") == "HOSTED_API":
            blockers.append("owner scientific acceptance receipt (welp-hosted-scientific-acceptance/1) not supplied")

    # Disclosure authorization
    disc_auth_state = "NOT_AUTHORIZED"
    disc_sha = None
    content_sha = None
    if disclosure is not None or authorization_source is not None or rights_record is not None:
        if not (disclosure is not None and authorization_source is not None and rights_record is not None and acc_state == "HUMAN_ACCEPTED"):
            disc_auth_state = "REJECTED"
            blockers.append(
                "disclosure authorization requires validated acceptance plus disclosure, authorization_source, and rights_record"
            )
        else:
            try:
                disc_res = validate_hosted_disclosure(
                    croot,
                    acceptance,
                    Path(review_source),
                    disclosure,
                    Path(authorization_source),
                    Path(rights_record),
                    supplemental_evidence=supplemental_evidence,
                    hold_authority_record=hold_authority_record,
                    canaries=canaries,
                    _validated=val,
                )
                disc_auth_state = "AUTHORIZED"
                disc_sha = disc_res["disclosure_authorization_sha256"]
                content_sha = disc_res["derivative_content_sha256"]
                if orig_disp == "NOT_FOR_PUBLICATION":
                    disc_elig = "HOLD_DISCRETIONARY_RESOLVED"
            except policy.CheckError as exc:
                disc_auth_state = "REJECTED"
                if "hold_class" in str(exc):
                    disc_elig = "HOLD_BINDING_INELIGIBLE"
                blockers.append(f"disclosure authorization rejected: {exc}")
    else:
        if summary.get("evidence_kind") == "HOSTED_API":
            blockers.append(
                "separate disclosure authorization (welp-hosted-disclosure-authorization/1) and cleared provider rights review not supplied"
            )

    if disc_auth_state == "AUTHORIZED":
        pub_state = "PUBLICATION_READY"
    elif acc_state == "HUMAN_ACCEPTED":
        pub_state = "ACCEPTED_PRIVATE"
    else:
        pub_state = "HELD_PRIVATE"

    return {
        "campaign_id": profile["campaign_id"],
        "evidence_kind": summary["evidence_kind"],
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "original_profile_disposition": orig_disp,
        "technical_verification": tech_state,
        "independent_review": review_state,
        "scientific_acceptance": acc_state,
        "acceptance_receipt_sha256": acc_sha,
        "disclosure_eligibility": disc_elig,
        "disclosure_authorization": disc_auth_state,
        "disclosure_authorization_sha256": disc_sha,
        "derivative_content_sha256": content_sha,
        "publication_state": pub_state,
        "advancement_source_eligible": adv_source_eligible,
        "manifest_sha256": val["manifest_sha256"],
        "review_binding_sha256": rev_bindings["review_binding_sha256"],
        "budget_unresolved_usd": val["budget_unresolved_usd"],
        "blockers": blockers,
    }


# ---------------------------------------------------------------------------
# Stage H (ATT113): Independent Hosted Advanced section acceptance, disclosure,
# public-safe derivative export, and offline verification.
# ---------------------------------------------------------------------------

HOSTED_ADVANCED_PUBLIC_ALLOWED_FIELDS = frozenset((
    "evaluation_family",
    "methodology",
    "section",
    "evidence_kind",
    "synthetic",
    "implementation_attribution",
    "provider",
    "model",
    "reasoning",
    "evaluation_window",
    "fixture_id",
    "fixture_sha256",
    "manifest_sha256",
    "gate_sha256",
    "oracle_contract",
    "source_baseline_provenance",
    "deployment_continuity",
    "hosted_sections",
    "token_usage",
    "financial",
    "limitations_and_comparability",
))

HOSTED_ADVANCED_PUBLIC_REQUIRED_FIELDS = frozenset((
    "evaluation_family",
    "methodology",
    "section",
    "evidence_kind",
    "synthetic",
    "implementation_attribution",
    "provider",
    "model",
    "reasoning",
    "evaluation_window",
    "fixture_id",
    "fixture_sha256",
    "manifest_sha256",
    "gate_sha256",
    "source_baseline_provenance",
    "deployment_continuity",
    "hosted_sections",
    "limitations_and_comparability",
))


def _advanced_effective_outcomes(summary: dict[str, Any]) -> dict[str, Any]:
    t = summary["totals"]
    units = summary.get("units") or {}
    failed = sorted(uid for uid, r in units.items() if isinstance(r, dict) and r.get("outcome") == "FAIL")
    out: dict[str, Any] = {
        "planned": int(t["planned"]),
        "measured": int(t["measured"]),
        "scored": int(t["scored"]),
        "pass": int(t["pass"]),
        "fail": int(t["fail"]),
        "budget_limited": int(t["budget_limited"]),
        "indeterminate": int(t["indeterminate"]),
        "invalid": int(t["invalid"]),
        "failed_unit_ids": failed,
    }
    if "not_run_technical" in t:
        out["not_run_technical"] = int(t["not_run_technical"])
    if "not_run_estimated_headroom" in t:
        out["not_run_estimated_headroom"] = int(t["not_run_estimated_headroom"])
    return out


def _advanced_impl_attribution(campaign_root: Path, section: str) -> dict[str, Any]:
    croot = Path(campaign_root)
    sdir = croot / "sections" / section
    cfg = store.read_json(sdir / "config.json")
    manifest = store.read_json(sdir / "manifest.json")
    ep = cfg.get("execution_provenance") or {}
    executed_by: dict[str, Any] = {
        "attribution_class": ep.get("attribution_class", "RECORDED_PROVENANCE"),
        "framework_version": ep.get("framework_version", hosted_policy.FRAMEWORK_HOSTED),
        "source_sha256": ep.get("source_sha256"),
        "fixtures_sha256": ep.get("fixtures_sha256"),
        "git_commit": ep.get("git_commit"),
        "working_tree_clean": ep.get("working_tree_clean"),
        "release_tag": ep.get("release_tag"),
        "provenance": "MEASURED" if ep.get("source_sha256") else "UNKNOWN",
    }
    if ep.get("inventory_basis"):
        executed_by["inventory_basis"] = ep["inventory_basis"]
    snap_inv_path = croot / "source-snapshot" / "source-inventory.json"
    if snap_inv_path.is_file():
        sinv = store.read_json(snap_inv_path)
        arch_name = sinv.get("source_archive") or (
            Path(sinv["archive_path"]).name if isinstance(sinv.get("archive_path"), str) and sinv["archive_path"] else None
        )
        arch_sha = sinv.get("source_archive_sha256") or sinv.get("archive_sha256")
        if isinstance(arch_name, str) and arch_name and arch_sha:
            arch_path = croot / "source-snapshot" / arch_name
            if arch_path.is_file():
                actual_sha = policy.file_sha(arch_path)
                if actual_sha != arch_sha:
                    _fail(
                        "hosted.advanced.attribution",
                        "source-snapshot archive SHA-256 mismatch against source-inventory.json",
                    )
        if arch_sha:
            executed_by["source_archive"] = arch_name
            executed_by["source_archive_sha256"] = arch_sha
            executed_by["inventory_file_sha256"] = policy.file_sha(snap_inv_path)
            if sinv.get("base_commit") and not executed_by.get("base_commit"):
                executed_by["base_commit"] = sinv["base_commit"]
    scored_and_finalized_by = {
        "attribution_class": executed_by["attribution_class"],
        "source_sha256": executed_by["source_sha256"],
        "fixtures_sha256": executed_by["fixtures_sha256"],
        "git_commit": executed_by["git_commit"],
        "manifest_schema": manifest.get("schema"),
        "sealed_utc": manifest.get("sealed_utc"),
        "provenance": executed_by["provenance"],
    }
    if executed_by.get("source_archive_sha256"):
        scored_and_finalized_by["source_archive_sha256"] = executed_by["source_archive_sha256"]
    cur = current_implementation_identity()
    return {
        "executed_by": executed_by,
        "scored_and_finalized_by": scored_and_finalized_by,
        "verified_by": {**cur, "methodology": cfg["methodology"], "verifier": "welp_next.hosted_advanced.validate_hosted_advanced"},
        "derivative_prepared_by": {**cur, "exporter_schema": EXPORT_SCHEMA, "prepared_utc": _now_utc()},
    }


def _default_advanced_disclosure_scope() -> dict[str, Any]:
    return {
        "include_pricing_and_expenditure": True,
        "include_exposed_revision": True,
        "include_unit_outcomes": True,
        "authorized_public_fields": sorted(HOSTED_ADVANCED_PUBLIC_ALLOWED_FIELDS),
    }


def _validate_advanced_disclosure_scope(scope: Any) -> dict[str, Any]:
    if not isinstance(scope, dict):
        _fail("hosted.advanced.disclosure.scope", "disclosure_scope object required")
    for k in ("include_pricing_and_expenditure", "include_exposed_revision", "include_unit_outcomes"):
        if not isinstance(scope.get(k), bool):
            _fail(f"hosted.advanced.disclosure.scope.{k}", "boolean required")
    fields = scope.get("authorized_public_fields")
    if not isinstance(fields, list) or not fields or not all(isinstance(f, str) for f in fields):
        _fail("hosted.advanced.disclosure.scope.authorized_public_fields", "non-empty list required")
    fset = set(fields)
    unknown = sorted(fset - HOSTED_ADVANCED_PUBLIC_ALLOWED_FIELDS)
    if unknown:
        _fail("hosted.advanced.disclosure.scope.authorized_public_fields", f"unauthorized public field(s): {unknown}")
    missing = sorted(HOSTED_ADVANCED_PUBLIC_REQUIRED_FIELDS - fset)
    if missing:
        _fail("hosted.advanced.disclosure.scope.authorized_public_fields", f"mandatory field(s) cannot be omitted: {missing}")
    if scope["include_pricing_and_expenditure"] and "financial" not in fset:
        _fail("hosted.advanced.disclosure.scope", "include_pricing_and_expenditure=true conflicts with omitting 'financial'")
    return {
        "include_pricing_and_expenditure": scope["include_pricing_and_expenditure"],
        "include_exposed_revision": scope["include_exposed_revision"],
        "include_unit_outcomes": scope["include_unit_outcomes"],
        "authorized_public_fields": sorted(fset),
    }


def prepare_hosted_advanced_acceptance_receipt(
    campaign_root: Path,
    *,
    section: str = "hosted-advanced-coding",
    reviewed_at: str,
    basis: str,
    review_source: Path,
    limitations: list[str] | tuple[str, ...] = (),
    source_baseline_campaign: Path | None = None,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    canaries: tuple[str, ...] = (),
    _validated: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct an evidence-bound welp-hosted-scientific-acceptance/1 receipt for a Hosted Advanced section."""
    from . import hosted_advanced

    croot = Path(campaign_root)
    val = (
        _validated
        if _validated is not None
        else hosted_advanced.validate_hosted_advanced(
            croot,
            section=section,
            source_baseline_campaign=source_baseline_campaign,
            source_acceptance=source_acceptance,
            source_review_source=source_review_source,
            execute_oracle=True,
            canaries=canaries,
        )
    )
    hosted_advanced.require_acceptance_grade_replay(val, section)
    sdir = croot / "sections" / section
    summary = store.read_json(sdir / "summary.json")
    profile = store.read_json(sdir / "profile.json")
    manifest = store.read_json(sdir / "manifest.json")
    gate = store.read_json(sdir / "gate.json")

    if summary.get("evidence_kind") != "HOSTED_API":
        _fail("hosted.advanced.acceptance", "SYNTHETIC_HOSTED_TEST cannot receive authentic scientific acceptance")
    if not _is_date(reviewed_at):
        _fail("hosted.advanced.acceptance.reviewed_at", "YYYY-MM-DD required")
    if not _is_nonempty_str(basis):
        _fail("hosted.advanced.acceptance.basis", "non-empty basis required")
    rsrc = Path(review_source)
    if not rsrc.is_file():
        _fail("hosted.advanced.acceptance.review_source", "review_source file missing")
    outcomes = _advanced_effective_outcomes(summary)
    if outcomes["invalid"] > 0 or outcomes["indeterminate"] > 0:
        _fail("hosted.advanced.acceptance", "cannot accept Hosted Advanced section with INVALID or INDETERMINATE outcomes")
    if outcomes.get("not_run_estimated_headroom", 0) > 0:
        _fail(
            "hosted.advanced.acceptance",
            "cannot accept Hosted Advanced section containing unverified ESTIMATED_HEADROOM_NOT_RUN units; "
            "operational byte estimates do not establish demonstrable provider incapability",
        )
    cov_status = summary.get("coverage_status", "COMPLETE")
    if cov_status == "INCOMPLETE":
        _fail("hosted.advanced.acceptance", "cannot accept incomplete Hosted Advanced section")
    if Decimal(str(val["budget_unresolved_usd"])) != Decimal("0"):
        _fail("hosted.advanced.acceptance", "cannot accept section with unresolved financial exposure")
    rev_bindings = hosted_advanced.extract_advanced_review_bindings(croot, section)
    if not rev_bindings["review_complete"]:
        _fail("hosted.advanced.acceptance", f"pending qualitative review units remain: {rev_bindings['pending_units']}")

    attr = _advanced_impl_attribution(croot, section)
    fp = croot / "frozen-profile.json"
    profile_sha = policy.file_sha(fp) if fp.is_file() else policy.file_sha(sdir / "profile.json")
    obs_id = (summary.get("model") or {}).get("observed_identity") or {}
    lim_list = [s.strip() for s in limitations if isinstance(s, str) and s.strip()] or list(summary.get("limitations") or [])
    if cov_status == "PARTIAL_TECHNICAL_INFEASIBLE":
        combined_ack = (basis + " " + " ".join(lim_list)).lower()
        if not any(tok in combined_ack for tok in ("partial", "infeasible", "not_run")):
            _fail(
                "hosted.advanced.acceptance",
                "PARTIAL_TECHNICAL_INFEASIBLE section acceptance must explicitly acknowledge partial coverage in basis or limitations",
            )

    sec_acc_entry: dict[str, Any] = {
        "methodology": summary["methodology"],
        "fixture_sha256": summary["fixture_sha256"],
        "manifest_sha256": val["manifest_sha256"],
        "effective_outcomes": outcomes,
    }
    if cov_status != "COMPLETE":
        sec_acc_entry["coverage_status"] = cov_status
        sec_acc_entry["full_coverage"] = False

    receipt: dict[str, Any] = {
        "schema": ACCEPTANCE_SCHEMA,
        "decision": "HUMAN_ACCEPTED",
        "campaign_id": profile["campaign_id"],
        "subject": {
            "provider_id": profile["provider"]["id"],
            "model_key": profile["model"]["model_key"],
            "requested_model_id": profile["model"]["requested_model_id"],
            "returned_model_id": obs_id.get("returned_model"),
            "reasoning_arm": profile["reasoning"]["arm"],
            "reasoning_controls": profile["reasoning"].get("controls") or {},
        },
        "profile_id": profile["profile_id"],
        "profile_revision": summary["profile_revision"],
        "profile_file_sha256": profile_sha,
        "execution_implementation": {
            "attribution_class": attr["executed_by"]["attribution_class"],
            "source_sha256": attr["executed_by"]["source_sha256"],
            "fixtures_sha256": attr["executed_by"]["fixtures_sha256"],
            "git_commit": attr["executed_by"]["git_commit"],
        },
        "methodology": summary["methodology"],
        "fixture_sha256": summary["fixture_sha256"],
        "gate_sha256": gate["gate_sha256"],
        "source_baseline_manifest_sha256": gate["source_baseline"]["section_manifest_sha256"],
        "budget_ledger_sha256": manifest["budget_ledger_sha256"],
        "accepted_sections": {
            section: sec_acc_entry,
        },
        "reviewed_at": reviewed_at,
        "basis": basis.strip(),
        "limitations": lim_list,
        "review_source_sha256": policy.file_sha(rsrc),
        "private_acceptance_only": True,
        "grants_disclosure_authority": False,
    }
    if rev_bindings["required_units"]:
        receipt["review_bindings"] = {
            "review_package_sha256s": rev_bindings["review_package_sha256s"],
            "calibration_fixture_sha256": rev_bindings["calibration_fixture_sha256"],
            "review_binding_sha256": rev_bindings["review_binding_sha256"],
        }
    hosted_public_safe(receipt, field="hosted.advanced.acceptance", canaries=canaries)
    return receipt


def validate_hosted_advanced_acceptance(
    campaign_root: Path,
    acceptance: dict[str, Any],
    review_source: Path,
    *,
    section: str = "hosted-advanced-coding",
    source_baseline_campaign: Path | None = None,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    canaries: tuple[str, ...] = (),
    _validated: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate an independent Hosted Advanced section acceptance receipt."""
    from . import hosted_advanced

    croot = Path(campaign_root)
    val = (
        _validated
        if _validated is not None
        else hosted_advanced.validate_hosted_advanced(
            croot,
            section=section,
            source_baseline_campaign=source_baseline_campaign,
            source_acceptance=source_acceptance,
            source_review_source=source_review_source,
            execute_oracle=True,
            canaries=canaries,
        )
    )
    hosted_advanced.require_acceptance_grade_replay(val, section)
    expected = prepare_hosted_advanced_acceptance_receipt(
        croot,
        section=section,
        reviewed_at=acceptance.get("reviewed_at", ""),
        basis=acceptance.get("basis", ""),
        review_source=review_source,
        limitations=acceptance.get("limitations") or (),
        source_baseline_campaign=source_baseline_campaign,
        source_acceptance=source_acceptance,
        source_review_source=source_review_source,
        canaries=canaries,
        _validated=val,
    )
    if not isinstance(acceptance, dict):
        _fail("hosted.advanced.acceptance", "acceptance JSON object required")
    if acceptance.get("grants_disclosure_authority") is not False:
        _fail("hosted.advanced.acceptance", "grants_disclosure_authority must be false")
    if not isinstance(acceptance.get("private_acceptance_only"), bool):
        _fail("hosted.advanced.acceptance", "private_acceptance_only boolean required")
    cmp_expected = dict(expected, private_acceptance_only=acceptance["private_acceptance_only"])
    if acceptance != cmp_expected:
        _fail("hosted.advanced.acceptance", "acceptance receipt does not match verified Hosted Advanced section bindings")
    return {
        "verified": True,
        "schema": ACCEPTANCE_SCHEMA,
        "section": section,
        "campaign_id": expected["campaign_id"],
        "acceptance_receipt_sha256": policy.digest(acceptance),
        "grants_disclosure_authority": False,
        "receipt": copy.deepcopy(acceptance),
    }


def _build_advanced_scientific_payload(
    campaign_root: Path,
    section: str,
    val: dict[str, Any],
    *,
    scope: dict[str, Any],
) -> dict[str, Any]:
    croot = Path(campaign_root)
    sdir = croot / "sections" / section
    summary = store.read_json(sdir / "summary.json")
    fixture = store.read_json(sdir / "fixture.json")
    gate = store.read_json(sdir / "gate.json")
    attr = _advanced_impl_attribution(croot, section)

    obs_id = (summary.get("model") or {}).get("observed_identity") or {}
    model_block = {
        "model_key": summary["model"]["model_key"],
        "requested_model_id": summary["model"]["requested_model_id"],
        "returned_model_id": obs_id.get("returned_model"),
        "exposed_revision": obs_id.get("exposed_revision") if scope["include_exposed_revision"] else None,
        "backend_fingerprint": obs_id.get("system_fingerprint") if scope["include_exposed_revision"] else None,
        "exposed_revision_disclosure": (
            "INCLUDED_AS_OBSERVED" if scope["include_exposed_revision"] else "OMITTED_BY_DISCLOSURE_SCOPE"
        ),
        "advertised_context_tokens": summary["model"]["advertised_context_tokens"],
        "backend_properties": summary["model"]["backend_properties"],
    }

    fin = summary["financial"]
    if scope["include_pricing_and_expenditure"]:
        financial_block = {
            "currency": fin["currency"],
            "pricing_schedule_version": fin["pricing_schedule_version"],
            "pricing_effective_date": fin["pricing_effective_date"],
            "pricing_provenance": fin["pricing_provenance"],
            "reasoning_billing": fin["reasoning_billing"],
            "section_expenditure_usd": fin["section_expenditure_usd"],
            "calculated_expenditure_usd": fin["calculated_expenditure_usd"],
            "calculated_expenditure_provenance": "DERIVED",
            "provider_confirmed_usd": fin["provider_confirmed_usd"],
            "provider_confirmed_billing_available": fin["provider_confirmed_billing_available"],
            "unresolved_usd": fin["unresolved_usd"],
            "request_count": fin["request_count"],
            "enforcement_bound_class": fin["enforcement_bound_class"],
            "note": fin["note"],
        }
    else:
        financial_block = {
            "disclosure_restricted": True,
            "reason": "Pricing and expenditure omitted per approved disclosure scope.",
            "provider_confirmed_billing_available": fin["provider_confirmed_billing_available"],
            "unresolved_usd": fin["unresolved_usd"],
            "enforcement_bound_class": fin["enforcement_bound_class"],
        }

    # Minimal safe historical baseline provenance: NEVER exposes private baseline scores,
    # prompts, local paths, or unapproved baseline details when baseline stays private!
    sb = gate["source_baseline"]
    source_prov = {
        "methodology": sb["methodology"],
        "fixture_sha256": sb["fixture_sha256"],
        "section_manifest_sha256": sb["section_manifest_sha256"],
        "witness_methodology": gate["witness"]["methodology"],
        "witness_decision": gate["witness"]["decision"],
        "baseline_publicly_disclosed": sb.get("original_publication_disposition") not in ("NOT_FOR_PUBLICATION", "PRIVATE_PENDING_REVIEW"),
        "note": "Advanced section publication does not disclose or authorize publication of a held source baseline.",
    }
    cont = gate["continuity"]
    continuity_pub = {
        "classification": cont["classification"],
        "requires_uncertainty_disclosure": cont["requires_uncertainty_disclosure"],
        "legitimate_section_deltas": cont["legitimate_section_deltas"],
        "warnings": cont["warnings"],
        "reason": cont["reason"],
    }

    cov_status = summary.get("coverage_status", "COMPLETE")
    sec_entry: dict[str, Any] = {
        "section": section,
        "methodology": summary["methodology"],
        "profile_id": summary["profile_id"],
        "profile_revision": summary["profile_revision"],
        "fixture_id": summary["fixture_id"],
        "fixture_sha256": summary["fixture_sha256"],
        "manifest_sha256": val["manifest_sha256"],
        "gate_sha256": gate["gate_sha256"],
        "coverage_status": cov_status,
        "full_coverage": cov_status == "COMPLETE",
        "totals": summary["totals"],
    }
    if scope["include_unit_outcomes"]:
        sec_entry["unit_outcomes"] = [
            {
                "unit_id": t["id"],
                "category": t["category"],
                "subtype": t.get("subtype"),
                "outcome": (summary["units"].get(t["id"]) or {}).get("outcome"),
                "reason": (summary["units"].get(t["id"]) or {}).get("reason"),
                "execution": (summary["units"].get(t["id"]) or {}).get("execution"),
                "completion": (summary["units"].get(t["id"]) or {}).get("completion"),
                "scoring": (summary["units"].get(t["id"]) or {}).get("scoring"),
                "limits": (summary["units"].get(t["id"]) or {}).get("limits"),
            }
            for t in fixture["tasks"]
        ]

    full_fields = {
        "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        "methodology": summary["methodology"],
        "section": section,
        "evidence_kind": summary["evidence_kind"],
        "synthetic": summary["evidence_kind"] == "SYNTHETIC_HOSTED_TEST",
        "implementation_attribution": attr,
        "provider": summary["provider"],
        "model": model_block,
        "reasoning": summary["reasoning"],
        "evaluation_window": summary["evaluation_window"],
        "fixture_id": summary["fixture_id"],
        "fixture_sha256": summary["fixture_sha256"],
        "manifest_sha256": val["manifest_sha256"],
        "gate_sha256": gate["gate_sha256"],
        "oracle_contract": summary.get("oracle_contract"),
        "source_baseline_provenance": source_prov,
        "deployment_continuity": continuity_pub,
        "hosted_sections": [sec_entry],
        "token_usage": summary["token_usage"],
        "financial": financial_block,
        "limitations_and_comparability": list(summary["limitations"]),
    }
    allowed = set(scope["authorized_public_fields"])
    return {k: v for k, v in full_fields.items() if k in allowed}


def export_hosted_advanced_derivative(
    campaign_root: Path,
    *,
    section: str = "hosted-advanced-coding",
    acceptance: dict[str, Any] | None = None,
    review_source: Path | None = None,
    disclosure: dict[str, Any] | None = None,
    authorization_source: Path | None = None,
    rights_record: Path | None = None,
    hold_authority_record: Path | None = None,
    disclosure_scope: dict[str, Any] | None = None,
    destination: Path | None = None,
    source_baseline_campaign: Path | None = None,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    canaries: tuple[str, ...] = (),
    _validated: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a public-safe Hosted Advanced derivative (held by default; PUBLICATION_READY only with full bound authority)."""
    from . import hosted_advanced

    if (acceptance is None) != (review_source is None):
        _fail("hosted.advanced.export", "acceptance and review_source must be supplied together")
    disc_inputs = (disclosure is not None, authorization_source is not None, rights_record is not None)
    if any(disc_inputs) and not all(disc_inputs):
        _fail("hosted.advanced.export", "disclosure, authorization_source, and rights_record must be supplied together")
    if disclosure is not None and acceptance is None:
        _fail("hosted.advanced.export", "disclosure requires validated scientific acceptance")

    croot = Path(campaign_root)
    if destination is not None and Path(destination).resolve().is_relative_to(croot.resolve()):
        _fail("hosted.advanced.export.destination", "destination must be outside campaign_root")

    val = (
        _validated
        if _validated is not None
        else hosted_advanced.validate_hosted_advanced(
            croot,
            section=section,
            source_baseline_campaign=source_baseline_campaign,
            source_acceptance=source_acceptance,
            source_review_source=source_review_source,
            execute_oracle=True,
            canaries=canaries,
        )
    )
    hosted_advanced.require_acceptance_grade_replay(val, section)
    sdir = croot / "sections" / section
    summary = store.read_json(sdir / "summary.json")
    profile = store.read_json(sdir / "profile.json")

    scope = _validate_advanced_disclosure_scope(disclosure_scope) if disclosure_scope is not None else _default_advanced_disclosure_scope()
    val_acc: dict[str, Any] | None = None
    val_disc: dict[str, Any] | None = None

    if acceptance is not None:
        acc_res = validate_hosted_advanced_acceptance(
            croot, acceptance, Path(review_source), section=section,
            source_baseline_campaign=source_baseline_campaign,
            source_acceptance=source_acceptance,
            source_review_source=source_review_source,
            canaries=canaries,
            _validated=val,
        )
        val_acc = acc_res["receipt"]

    if disclosure is not None:
        if summary.get("evidence_kind") != "HOSTED_API":
            _fail("hosted.advanced.disclosure", "SYNTHETIC_HOSTED_TEST is permanently ineligible for disclosure")
        if disclosure.get("schema") != DISCLOSURE_SCHEMA or disclosure.get("decision") != "DISCLOSURE_AUTHORIZED":
            _fail("hosted.advanced.disclosure", "invalid disclosure schema or decision")
        if disclosure.get("campaign_id") != profile["campaign_id"] or disclosure.get("profile_revision") != summary["profile_revision"]:
            _fail("hosted.advanced.disclosure", "campaign_id or profile_revision mismatch")
        if disclosure.get("acceptance_receipt_sha256") != policy.digest(val_acc):
            _fail("hosted.advanced.disclosure", "acceptance_receipt_sha256 mismatch")
        if disclosure.get("authorized_sections") != {section: val["manifest_sha256"]}:
            _fail("hosted.advanced.disclosure", "authorized_sections must bind exact section manifest")

        oh = disclosure.get("original_hold") or {}
        if oh.get("disposition") != profile["publication_disposition"]:
            _fail("hosted.advanced.disclosure", "original_hold.disposition mismatch")
        hclass = oh.get("hold_class")
        if hclass not in RESOLVABLE_HOLD_CLASSES:
            _fail("hosted.advanced.disclosure", f"hold_class {hclass!r} cannot be superseded")
        prof_hcls = profile.get("publication_hold_class")
        if prof_hcls is not None and prof_hcls in NON_RESOLVABLE_HOLD_CLASSES:
            _fail("hosted.advanced.disclosure", f"frozen profile declares non-resolvable hold class {prof_hcls!r}")
        if not _is_nonempty_str(oh.get("reason")) or not _is_nonempty_str(oh.get("resolution_basis")):
            _fail("hosted.advanced.disclosure", "original_hold reason and resolution_basis required")

        rr = disclosure.get("rights_review") or {}
        if rr.get("status") not in RIGHTS_REVIEW_CLEARED_STATUSES:
            _fail("hosted.advanced.disclosure", f"rights_review status {rr.get('status')!r} does not clear disclosure")
        if rr.get("benchmarking_permitted") is not True or rr.get("naming_attribution_permitted") is not True:
            _fail("hosted.advanced.disclosure", "rights_review must permit benchmarking and naming attribution")
        rrec_bytes = Path(rights_record).read_bytes()
        if rr.get("rights_record_sha256") != hashlib.sha256(rrec_bytes).hexdigest():
            _fail("hosted.advanced.disclosure", "rights_record SHA-256 mismatch")
        _verify_rights_record_consistency(rrec_bytes, rr)

        scope = _validate_advanced_disclosure_scope(disclosure.get("disclosure_scope"))
        if scope["include_pricing_and_expenditure"] and not rr.get("pricing_disclosure_permitted"):
            _fail("hosted.advanced.disclosure.conflict", "scope requests pricing but rights_review forbids it")

        asrc_bytes = Path(authorization_source).read_bytes()
        if disclosure.get("authorization_source_sha256") != hashlib.sha256(asrc_bytes).hexdigest():
            _fail("hosted.advanced.disclosure", "authorization_source SHA-256 mismatch")
        _verify_authorization_source_consistency(asrc_bytes, disclosure, profile=profile)

        payload_check = _build_advanced_scientific_payload(croot, section, val, scope=scope)
        computed_sha = policy.digest(_canonical_derivative_content(payload_check))
        if disclosure.get("proposed_derivative_sha256") != computed_sha:
            _fail("hosted.advanced.disclosure", "proposed_derivative_sha256 mismatch against regenerated derivative")
        _ = hold_authority_record
        val_disc = copy.deepcopy(disclosure)

    payload = _build_advanced_scientific_payload(croot, section, val, scope=scope)
    content_sha = policy.digest(_canonical_derivative_content(payload))

    if summary.get("evidence_kind") == "SYNTHETIC_HOSTED_TEST":
        disp, pstate = "NOT_FOR_PUBLICATION", "HELD_PRIVATE"
    elif val_disc is not None:
        disp, pstate = "PUBLICATION_READY", "PUBLICATION_READY"
    elif val_acc is not None:
        disp, pstate = "NOT_FOR_PUBLICATION", "ACCEPTED_PRIVATE"
    else:
        disp, pstate = "NOT_FOR_PUBLICATION", "HELD_PRIVATE"

    overlay: dict[str, Any] = {
        "schema": EXPORT_SCHEMA,
        "disposition": disp,
        "publication_state": pstate,
        "derivative_content_sha256": content_sha,
        **payload,
    }
    if val_acc is not None:
        overlay["scientific_acceptance"] = val_acc
    if val_disc is not None:
        overlay["disclosure_authorization"] = val_disc
    overlay["derivative_envelope_sha256"] = _compute_derivative_envelope_sha256(overlay)

    hosted_public_safe(overlay, field="hosted_advanced_derivative", canaries=canaries)
    if destination is not None:
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as fh:
            fh.write(policy.canonical(overlay) + b"\n")
        if pstate != "PUBLICATION_READY":
            try:
                os.chmod(dest, 0o600)
            except OSError:
                pass
    return overlay


def verify_hosted_advanced_derivative(
    campaign_root: Path,
    derivative_path: Path,
    *,
    section: str = "hosted-advanced-coding",
    acceptance: dict[str, Any] | None = None,
    review_source: Path | None = None,
    disclosure: dict[str, Any] | None = None,
    authorization_source: Path | None = None,
    rights_record: Path | None = None,
    source_baseline_campaign: Path | None = None,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Independently verify a saved Hosted Advanced derivative without mutating anything."""
    dpath = Path(derivative_path)
    saved = store.read_json(dpath)
    if saved.get("schema") != EXPORT_SCHEMA or saved.get("section") != section:
        _fail("hosted.advanced.verify_derivative", "schema or section mismatch")
    hosted_public_safe(saved, field="hosted.advanced.verify_derivative", canaries=canaries)
    if saved.get("disposition") == "PUBLICATION_READY" and (disclosure is None or acceptance is None):
        _fail("hosted.advanced.verify_derivative", "PUBLICATION_READY derivative requires full acceptance and disclosure inputs")

    inferred_scope = None
    if disclosure is None:
        fin = saved.get("financial") or {}
        sec0 = (saved.get("hosted_sections") or [{}])[0]
        inferred_scope = {
            "include_pricing_and_expenditure": ("financial" in saved and not bool(fin.get("disclosure_restricted"))),
            "include_exposed_revision": (saved.get("model") or {}).get("exposed_revision_disclosure") != "OMITTED_BY_DISCLOSURE_SCOPE",
            "include_unit_outcomes": "unit_outcomes" in sec0,
            "authorized_public_fields": sorted(set(saved) & HOSTED_ADVANCED_PUBLIC_ALLOWED_FIELDS),
        }
    regen = export_hosted_advanced_derivative(
        campaign_root,
        section=section,
        acceptance=acceptance,
        review_source=review_source,
        disclosure=disclosure,
        authorization_source=authorization_source,
        rights_record=rights_record,
        disclosure_scope=inferred_scope,
        source_baseline_campaign=source_baseline_campaign,
        source_acceptance=source_acceptance,
        source_review_source=source_review_source,
        canaries=canaries,
    )
    if saved.get("disposition") != regen["disposition"] or saved.get("publication_state") != regen["publication_state"]:
        _fail("hosted.advanced.verify_derivative", "disposition or publication_state mismatch")
    s_content = _canonical_derivative_content(saved)
    r_content = _canonical_derivative_content(regen)
    if saved.get("derivative_content_sha256") != policy.digest(s_content) or s_content != r_content:
        _fail("hosted.advanced.verify_derivative", "derivative content mismatch")
    if saved.get("scientific_acceptance") != regen.get("scientific_acceptance") or saved.get("disclosure_authorization") != regen.get("disclosure_authorization"):
        _fail("hosted.advanced.verify_derivative", "embedded acceptance or disclosure receipt mismatch")
    orig_dpb = _validate_derivative_prepared_by(
        (saved.get("implementation_attribution") or {}).get("derivative_prepared_by"),
        field="hosted.advanced.verify_derivative.derivative_prepared_by",
    )
    expected_env_sha = _compute_derivative_envelope_sha256(saved)
    if saved.get("derivative_envelope_sha256") != expected_env_sha:
        _fail(
            "hosted.advanced.verify_derivative.envelope",
            "derivative_envelope_sha256 missing or mismatched (original exporter attribution or envelope was altered)",
        )
    return {
        "verified": True,
        "schema": EXPORT_SCHEMA,
        "section": section,
        "derivative_file_sha256": policy.file_sha(dpath),
        "derivative_content_sha256": regen["derivative_content_sha256"],
        "derivative_envelope_sha256": expected_env_sha,
        "disposition": regen["disposition"],
        "publication_state": regen["publication_state"],
        "original_derivative_prepared_by": orig_dpb,
        "verified_by": current_implementation_identity(),
    }


def prepare_hosted_advanced_disclosure_preview(
    campaign_root: Path,
    *,
    section: str = "hosted-advanced-coding",
    acceptance: dict[str, Any],
    review_source: Path,
    rights_record: Path,
    rights_review: dict[str, Any],
    original_hold: dict[str, Any],
    disclosure_scope: dict[str, Any] | None = None,
    authorized_at: str | None = None,
    authorization_basis: str | None = None,
    authorization_source: Path | None = None,
    preview_out: Path | None = None,
    draft_out: Path | None = None,
    source_baseline_campaign: Path | None = None,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Prepare an inspectable held Hosted Advanced preview + disclosure draft bound to exact derivative_content_sha256."""
    croot = Path(campaign_root)
    for out_p, label in ((preview_out, "preview_out"), (draft_out, "draft_out")):
        if out_p is not None and Path(out_p).resolve().is_relative_to(croot.resolve()):
            _fail(f"hosted.advanced.disclosure_prepare.{label}", "output must be outside campaign_root")

    acc_res = validate_hosted_advanced_acceptance(
        croot,
        acceptance,
        Path(review_source),
        section=section,
        source_baseline_campaign=source_baseline_campaign,
        source_acceptance=source_acceptance,
        source_review_source=source_review_source,
        canaries=canaries,
    )
    sdir = croot / "sections" / section
    profile = store.read_json(sdir / "profile.json")
    scope = _validate_advanced_disclosure_scope(disclosure_scope) if disclosure_scope is not None else _default_advanced_disclosure_scope()

    if not isinstance(original_hold, dict):
        _fail("hosted.advanced.disclosure_prepare.original_hold", "original_hold object required")
    prof_hold_cls = profile.get("publication_hold_class")
    hclass = original_hold.get("hold_class")
    if prof_hold_cls is not None and prof_hold_cls in NON_RESOLVABLE_HOLD_CLASSES:
        _fail("hosted.advanced.disclosure_prepare.original_hold", f"frozen profile declares non-resolvable hold class {prof_hold_cls!r}")
    if hclass not in RESOLVABLE_HOLD_CLASSES:
        _fail("hosted.advanced.disclosure_prepare.original_hold", f"hold_class {hclass!r} is not resolvable")

    rrec_bytes = Path(rights_record).read_bytes()
    rr_bound = copy.deepcopy(rights_review)
    rr_bound["rights_record_sha256"] = hashlib.sha256(rrec_bytes).hexdigest()
    if rr_bound.get("status") not in RIGHTS_REVIEW_CLEARED_STATUSES:
        _fail("hosted.advanced.disclosure_prepare.rights_review", f"rights review status {rr_bound.get('status')!r} does not clear disclosure")
    if scope["include_pricing_and_expenditure"] and not rr_bound.get("pricing_disclosure_permitted"):
        _fail("hosted.advanced.disclosure_prepare.conflict", "scope includes pricing but rights_review forbids it")
    _verify_rights_record_consistency(rrec_bytes, rr_bound)

    held_preview = export_hosted_advanced_derivative(
        croot,
        section=section,
        acceptance=acceptance,
        review_source=review_source,
        disclosure_scope=scope,
        destination=preview_out,
        source_baseline_campaign=source_baseline_campaign,
        source_acceptance=source_acceptance,
        source_review_source=source_review_source,
        canaries=canaries,
    )
    content_sha = held_preview["derivative_content_sha256"]
    auth_src_sha = policy.file_sha(Path(authorization_source)) if authorization_source is not None else None
    draft = {
        "schema": DISCLOSURE_SCHEMA,
        "decision": "DISCLOSURE_AUTHORIZED",
        "campaign_id": profile["campaign_id"],
        "profile_revision": acc_res["receipt"]["profile_revision"],
        "acceptance_receipt_sha256": acc_res["acceptance_receipt_sha256"],
        "authorized_sections": {
            sname: sdata["manifest_sha256"]
            for sname, sdata in acc_res["receipt"]["accepted_sections"].items()
        },
        "original_hold": {
            "disposition": profile["publication_disposition"],
            "hold_class": hclass,
            "reason": original_hold.get("reason", ""),
            "resolution_basis": original_hold.get("resolution_basis", ""),
        },
        "rights_review": rr_bound,
        "disclosure_scope": scope,
        "proposed_derivative_sha256": content_sha,
        "authorized_at": authorized_at,
        "authorization_basis": authorization_basis,
        "authorization_source_sha256": auth_src_sha,
    }
    if draft_out is not None:
        dpath = Path(draft_out)
        dpath.parent.mkdir(parents=True, exist_ok=True)
        with dpath.open("xb") as fh:
            fh.write(policy.canonical(draft) + b"\n")
        try:
            os.chmod(dpath, 0o600)
        except OSError:
            pass
    return {
        "status": "HELD_PREVIEW_PREPARED",
        "section": section,
        "disposition": "NOT_FOR_PUBLICATION",
        "publication_state": held_preview["publication_state"],
        "acceptance_receipt_sha256": acc_res["acceptance_receipt_sha256"],
        "derivative_content_sha256": content_sha,
        "preview_written": str(preview_out) if preview_out is not None else None,
        "draft_written": str(draft_out) if draft_out is not None else None,
        "disclosure_draft": draft,
    }


def validate_hosted_advanced_disclosure(
    campaign_root: Path,
    acceptance: dict[str, Any],
    review_source: Path,
    disclosure: dict[str, Any],
    authorization_source: Path,
    rights_record: Path,
    *,
    section: str = "hosted-advanced-coding",
    hold_authority_record: Path | None = None,
    source_baseline_campaign: Path | None = None,
    source_acceptance: dict[str, Any] | None = None,
    source_review_source: Path | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Validate an append-only Hosted Advanced disclosure authorization chain without exporting."""
    res = export_hosted_advanced_derivative(
        campaign_root,
        section=section,
        acceptance=acceptance,
        review_source=review_source,
        disclosure=disclosure,
        authorization_source=authorization_source,
        rights_record=rights_record,
        hold_authority_record=hold_authority_record,
        source_baseline_campaign=source_baseline_campaign,
        source_acceptance=source_acceptance,
        source_review_source=source_review_source,
        canaries=canaries,
    )
    return {
        "verified": True,
        "schema": DISCLOSURE_SCHEMA,
        "section": section,
        "disposition": res["disposition"],
        "publication_state": res["publication_state"],
        "derivative_content_sha256": res["derivative_content_sha256"],
        "disclosure_authorization_sha256": policy.digest(disclosure),
    }


# ---------------------------------------------------------------------------
# Corrective Area E (ATT113.1) & Stage A3/I (ATT114): Combined Multi-Section
# Hosted Disclosure Preview, Validation, Export, and Independent Verification.
# ---------------------------------------------------------------------------

HOSTED_COMBINED_SECTION_ORDER: tuple[str, ...] = (
    "hosted-baseline",
    "hosted-advanced-coding",
    "hosted-advanced-reasoning",
    "hosted-advanced-long-context",
)


def _combined_section_sort_key(section: str) -> int:
    if section not in HOSTED_COMBINED_SECTION_ORDER:
        _fail("hosted.combined.section", f"unsupported section {section!r}")
    return HOSTED_COMBINED_SECTION_ORDER.index(section)


def _validate_combined_disclosure_against_assembled(
    *,
    combined_disclosure: dict[str, Any],
    authorization_source: Path,
    rights_record: Path,
    hold_authority_records: dict[str, Path] | None,
    base_prof: dict[str, Any],
    base_sum: dict[str, Any],
    included_sections: list[str],
    section_manifests: dict[str, str],
    section_profiles: dict[str, dict[str, Any]],
    section_acceptances: dict[str, dict[str, Any]],
    per_section_financial: dict[str, Any],
    computed_content_sha: str,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Validate an explicit combined multi-section welp-hosted-disclosure-authorization/1 receipt (ATT114 Stage A3)."""
    if not isinstance(combined_disclosure, dict):
        _fail("hosted.combined.disclosure", "combined_disclosure JSON object required")
    if combined_disclosure.get("schema") != DISCLOSURE_SCHEMA:
        _fail("hosted.combined.disclosure.schema", f"expected {DISCLOSURE_SCHEMA!r}")
    if combined_disclosure.get("decision") != "DISCLOSURE_AUTHORIZED":
        _fail("hosted.combined.disclosure.decision", "expected 'DISCLOSURE_AUTHORIZED'")
    if combined_disclosure.get("authorization_mode") != "COMBINED_MULTI_SECTION":
        _fail("hosted.combined.disclosure.authorization_mode", "expected 'COMBINED_MULTI_SECTION'")
    if combined_disclosure.get("campaign_id") != base_prof["campaign_id"]:
        _fail("hosted.combined.disclosure.campaign_id", "baseline campaign_id mismatch")
    if combined_disclosure.get("profile_revision") != base_sum["profile_revision"]:
        _fail("hosted.combined.disclosure.profile_revision", "baseline profile_revision mismatch")

    # Exact included_sections order & membership check (prevents cherry-picked subsets, additions, or substitutions!)
    if combined_disclosure.get("included_sections") != included_sections:
        _fail(
            "hosted.combined.disclosure.included_sections",
            f"combined_disclosure included_sections {combined_disclosure.get('included_sections')!r} "
            f"does not match exact exported section set {included_sections!r}",
        )
    if combined_disclosure.get("authorized_sections") != section_manifests:
        _fail(
            "hosted.combined.disclosure.authorized_sections",
            "authorized_sections manifest mapping disagrees with exact included section manifests",
        )

    expected_acc_shas = {sec: policy.digest(section_acceptances[sec]) for sec in included_sections}
    if combined_disclosure.get("section_acceptance_sha256s") != expected_acc_shas:
        _fail(
            "hosted.combined.disclosure.section_acceptance_sha256s",
            "section_acceptance_sha256s disagrees with validated per-section acceptance receipts",
        )
    expected_agg_acc_sha = policy.digest(expected_acc_shas)
    if combined_disclosure.get("acceptance_receipt_sha256") != expected_agg_acc_sha:
        _fail(
            "hosted.combined.disclosure.acceptance_receipt_sha256",
            "aggregate acceptance_receipt_sha256 mismatch",
        )

    # Verify original_hold across EVERY included section (fail closed on any non-resolvable hold!)
    oh = combined_disclosure.get("original_hold")
    if not isinstance(oh, dict) or not isinstance(oh.get("by_section"), dict):
        _fail("hosted.combined.disclosure.original_hold", "original_hold.by_section mapping required")
    by_sec_holds = oh["by_section"]
    if set(by_sec_holds) != set(included_sections):
        _fail("hosted.combined.disclosure.original_hold", "original_hold.by_section must cover every included section exactly")
    har_map = hold_authority_records or {}
    for sec in included_sections:
        sh = by_sec_holds[sec]
        sprof = section_profiles[sec]
        if not isinstance(sh, dict):
            _fail(f"hosted.combined.disclosure.original_hold.{sec}", "hold object required")
        if sh.get("disposition") != sprof["publication_disposition"]:
            _fail(f"hosted.combined.disclosure.original_hold.{sec}", "disposition disagrees with frozen profile")
        hclass = sh.get("hold_class")
        if hclass not in ALL_HOLD_CLASSES:
            _fail(f"hosted.combined.disclosure.original_hold.{sec}", f"invalid hold_class {hclass!r}")
        prof_hcls = sprof.get("publication_hold_class")
        if prof_hcls is not None:
            if prof_hcls in NON_RESOLVABLE_HOLD_CLASSES and prof_hcls != "AMBIGUOUS_AUTHORITY":
                _fail(
                    f"hosted.combined.disclosure.original_hold.{sec}",
                    f"frozen profile declares non-resolvable hold class {prof_hcls!r}",
                )
            if prof_hcls == "AMBIGUOUS_AUTHORITY":
                har_path = har_map.get(sec)
                if not _is_sha256(sh.get("authority_record_sha256")) or har_path is None:
                    _fail(
                        f"hosted.combined.disclosure.original_hold.{sec}",
                        "frozen profile AMBIGUOUS_AUTHORITY requires bound hold_authority_record",
                    )
                if not Path(har_path).is_file() or policy.file_sha(Path(har_path)) != sh["authority_record_sha256"]:
                    _fail(f"hosted.combined.disclosure.original_hold.{sec}", "hold_authority_record SHA-256 mismatch")
            elif hclass != prof_hcls:
                _fail(
                    f"hosted.combined.disclosure.original_hold.{sec}",
                    f"unsupported reclassification from frozen profile hold class {prof_hcls!r} to {hclass!r}",
                )
        if hclass in NON_RESOLVABLE_HOLD_CLASSES:
            _fail(
                f"hosted.combined.disclosure.original_hold.{sec}",
                f"hold class {hclass!r} cannot be superseded by discretionary disclosure authorization",
            )
        if not _is_nonempty_str(sh.get("reason")) or not _is_nonempty_str(sh.get("resolution_basis")):
            _fail(f"hosted.combined.disclosure.original_hold.{sec}", "reason and resolution_basis required")

    # Provider rights review & rights_record verification
    rr = combined_disclosure.get("rights_review")
    if not isinstance(rr, dict):
        _fail("hosted.combined.disclosure.rights_review", "rights_review object required")
    rstatus = rr.get("status")
    if rstatus not in RIGHTS_REVIEW_CLEARED_STATUSES:
        _fail("hosted.combined.disclosure.rights_review", f"rights_review status {rstatus!r} does not clear disclosure")
    if not _is_date(rr.get("reviewed_at")) or not _is_date(rr.get("provider_terms_effective_date")):
        _fail("hosted.combined.disclosure.rights_review", "YYYY-MM-DD reviewed_at and provider_terms_effective_date required")
    if not _is_nonempty_str(rr.get("provider_terms_url")) or not str(rr["provider_terms_url"]).startswith("https://"):
        _fail("hosted.combined.disclosure.rights_review", "HTTPS provider_terms_url required")
    if rr.get("benchmarking_permitted") is not True or rr.get("naming_attribution_permitted") is not True:
        _fail("hosted.combined.disclosure.rights_review", "rights_review must permit benchmarking and naming attribution")
    if not isinstance(rr.get("pricing_disclosure_permitted"), bool):
        _fail("hosted.combined.disclosure.rights_review", "pricing_disclosure_permitted boolean required")
    rrec_path = Path(rights_record)
    if not rrec_path.is_file():
        _fail("hosted.combined.disclosure.rights_record", "rights_record file missing")
    rrec_bytes = rrec_path.read_bytes()
    if not rrec_bytes.strip():
        _fail("hosted.combined.disclosure.rights_record", "rights_record file is empty")
    if rr.get("rights_record_sha256") != hashlib.sha256(rrec_bytes).hexdigest():
        _fail("hosted.combined.disclosure.rights_record", "rights_record SHA-256 mismatch")
    _verify_rights_record_consistency(rrec_bytes, rr)

    # Check pricing conflict across all included sections
    any_pricing_disclosed = any(
        isinstance(f, dict) and not bool(f.get("disclosure_restricted"))
        for f in per_section_financial.values()
    )
    if any_pricing_disclosed and not rr["pricing_disclosure_permitted"]:
        _fail(
            "hosted.combined.disclosure.conflict",
            "combined derivative discloses pricing/expenditure but rights_review forbids pricing disclosure",
        )

    # Owner authorization source binding
    if not _is_date(combined_disclosure.get("authorized_at")):
        _fail("hosted.combined.disclosure.authorized_at", "YYYY-MM-DD authorized_at required")
    if not _is_nonempty_str(combined_disclosure.get("authorization_basis")):
        _fail("hosted.combined.disclosure.authorization_basis", "non-empty authorization_basis required")
    asrc_path = Path(authorization_source)
    if not asrc_path.is_file():
        _fail("hosted.combined.disclosure.authorization_source", "authorization_source file missing")
    asrc_bytes = asrc_path.read_bytes()
    if not asrc_bytes.strip():
        _fail("hosted.combined.disclosure.authorization_source", "authorization_source file is empty")
    if combined_disclosure.get("authorization_source_sha256") != hashlib.sha256(asrc_bytes).hexdigest():
        _fail("hosted.combined.disclosure.authorization_source", "authorization_source SHA-256 mismatch")

    if combined_disclosure.get("proposed_derivative_sha256") != computed_content_sha:
        _fail(
            "hosted.combined.disclosure.proposed_derivative_sha256",
            f"combined proposed_derivative_sha256 {combined_disclosure.get('proposed_derivative_sha256')!r} "
            f"does not match exact assembled combined content {computed_content_sha!r}",
        )

    # Check structured or prose authorization_source consistency
    try:
        parsed_asrc = json.loads(asrc_bytes.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        text = asrc_bytes.decode("utf-8")
        if text.lstrip().startswith(("{", "[")):
            _fail("hosted.combined.disclosure.authorization_source", "malformed JSON in authorization_source")
        cited = set(re.findall(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", text))
        if not ({expected_agg_acc_sha, computed_content_sha} <= cited):
            _fail(
                "hosted.combined.disclosure.authorization_source",
                "prose authorization_source must cite exact combined acceptance_receipt_sha256 and proposed_derivative_sha256",
            )
        for bad_cls in NON_RESOLVABLE_HOLD_CLASSES:
            if re.search(rf"\b{re.escape(bad_cls)}\b", text):
                _fail("hosted.combined.disclosure.authorization_source", f"non-resolvable hold class {bad_cls!r} asserted")
    else:
        if not isinstance(parsed_asrc, dict):
            _fail("hosted.combined.disclosure.authorization_source", "structured authorization_source must be a JSON object")
        for key in (
            "decision",
            "authorization_mode",
            "campaign_id",
            "included_sections",
            "authorized_sections",
            "section_acceptance_sha256s",
            "acceptance_receipt_sha256",
            "proposed_derivative_sha256",
        ):
            if key in parsed_asrc and parsed_asrc[key] != combined_disclosure.get(key):
                _fail(
                    f"hosted.combined.disclosure.authorization_source.{key}",
                    f"combined_disclosure disagrees with structured authorization_source on {key!r}",
                )

    allowed_keys = {
        "schema",
        "decision",
        "authorization_mode",
        "campaign_id",
        "profile_revision",
        "included_sections",
        "authorized_sections",
        "section_acceptance_sha256s",
        "acceptance_receipt_sha256",
        "original_hold",
        "rights_review",
        "proposed_derivative_sha256",
        "authorized_at",
        "authorization_basis",
        "authorization_source_sha256",
    }
    extra = sorted(set(combined_disclosure) - allowed_keys)
    if extra:
        _fail("hosted.combined.disclosure", f"unexpected field(s) in combined_disclosure: {extra}")

    hosted_public_safe(combined_disclosure, field="hosted.combined.disclosure", canaries=canaries)
    return copy.deepcopy(combined_disclosure)


def prepare_hosted_combined_disclosure_preview(
    baseline_campaign: Path,
    *,
    include_baseline: bool = True,
    baseline_acceptance: dict[str, Any] | None = None,
    baseline_review_source: Path | None = None,
    baseline_scope: dict[str, Any] | None = None,
    supplemental_evidence: list[dict[str, Any]] | None = None,
    advanced_sections: list[dict[str, Any]] = (),
    rights_record: Path,
    rights_review: dict[str, Any],
    original_hold: dict[str, Any],
    authorized_at: str | None = None,
    authorization_basis: str | None = None,
    authorization_source: Path | None = None,
    preview_out: Path | None = None,
    draft_out: Path | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Prepare a held combined multi-section preview + explicit combined disclosure draft (ATT114 Stage A3).

    Binds the exact canonical ``included_sections``, per-section manifests,
    per-section validated acceptance digests, and the exact combined
    ``derivative_content_sha256``. Always emits a held preview
    (``NOT_FOR_PUBLICATION`` / ``ACCEPTED_PRIVATE``).
    """
    broot = Path(baseline_campaign)
    for out_p, label in ((preview_out, "preview_out"), (draft_out, "draft_out")):
        if out_p is not None:
            ores = Path(out_p).resolve()
            if ores.is_relative_to(broot.resolve()):
                _fail(f"hosted.combined.disclosure_prepare.{label}", "output must be outside baseline_campaign")
            for spec in advanced_sections:
                if ores.is_relative_to(Path(spec["campaign_root"]).resolve()):
                    _fail(f"hosted.combined.disclosure_prepare.{label}", "output must be outside advanced campaign_root")

    if include_baseline and (baseline_acceptance is None or baseline_review_source is None):
        _fail("hosted.combined.disclosure_prepare", "included baseline requires validated acceptance and review_source")
    for spec in advanced_sections:
        if spec.get("acceptance") is None or spec.get("review_source") is None:
            _fail("hosted.combined.disclosure_prepare", f"included section {spec.get('section')!r} requires acceptance and review_source")

    # Strip any per-section disclosures so preview is strictly held ACCEPTED_PRIVATE
    clean_adv = [
        {k: v for k, v in spec.items() if k not in ("disclosure", "authorization_source", "rights_record")}
        for spec in advanced_sections
    ]
    held_preview = export_hosted_combined_derivative(
        broot,
        include_baseline=include_baseline,
        baseline_acceptance=baseline_acceptance,
        baseline_review_source=baseline_review_source,
        baseline_scope=baseline_scope,
        supplemental_evidence=supplemental_evidence,
        advanced_sections=clean_adv,
        destination=preview_out,
        canaries=canaries,
    )
    if held_preview["publication_state"] != "ACCEPTED_PRIVATE":
        _fail("hosted.combined.disclosure_prepare", "all included sections must be authentically ACCEPTED_PRIVATE before preparing combined disclosure")

    included_sections: list[str] = list(held_preview["included_sections"])
    section_manifests: dict[str, str] = {}
    section_profiles: dict[str, dict[str, Any]] = {}
    section_acceptances: dict[str, dict[str, Any]] = held_preview.get("section_acceptances") or {}
    base_sdir = broot / "sections" / hosted_runner.SECTION_NAME
    base_prof = store.read_json(base_sdir / "profile.json")
    base_sum = store.read_json(base_sdir / "summary.json")

    for sec_entry in held_preview["hosted_sections"]:
        sname = sec_entry["section"]
        section_manifests[sname] = sec_entry["manifest_sha256"]
    if include_baseline:
        section_profiles[hosted_runner.SECTION_NAME] = base_prof
    for spec in advanced_sections:
        sname = spec["section"]
        section_profiles[sname] = store.read_json(Path(spec["campaign_root"]) / "sections" / sname / "profile.json")

    # Build per-section original_hold mapping from either {by_section: ...} or a single hold template
    if not isinstance(original_hold, dict):
        _fail("hosted.combined.disclosure_prepare.original_hold", "original_hold object required")
    by_section_in = original_hold.get("by_section") if isinstance(original_hold.get("by_section"), dict) else None
    by_section_out: dict[str, dict[str, Any]] = {}
    for sec in included_sections:
        src_h = by_section_in[sec] if (by_section_in is not None and sec in by_section_in) else original_hold
        sprof = section_profiles[sec]
        hclass = src_h.get("hold_class")
        prof_hcls = sprof.get("publication_hold_class")
        if prof_hcls is not None and prof_hcls in NON_RESOLVABLE_HOLD_CLASSES:
            _fail("hosted.combined.disclosure_prepare.original_hold", f"section {sec!r} profile declares non-resolvable hold class {prof_hcls!r}")
        if hclass not in RESOLVABLE_HOLD_CLASSES:
            _fail("hosted.combined.disclosure_prepare.original_hold", f"section {sec!r} hold_class {hclass!r} is not resolvable")
        by_section_out[sec] = {
            "disposition": sprof["publication_disposition"],
            "hold_class": hclass,
            "reason": src_h.get("reason", ""),
            "resolution_basis": src_h.get("resolution_basis", ""),
        }

    rrec_path = Path(rights_record)
    if not rrec_path.is_file():
        _fail("hosted.combined.disclosure_prepare.rights_record", "rights_record file missing")
    rrec_bytes = rrec_path.read_bytes()
    rr_bound = copy.deepcopy(rights_review)
    rr_bound["rights_record_sha256"] = hashlib.sha256(rrec_bytes).hexdigest()
    if rr_bound.get("status") not in RIGHTS_REVIEW_CLEARED_STATUSES:
        _fail("hosted.combined.disclosure_prepare.rights_review", f"rights_review status {rr_bound.get('status')!r} does not clear disclosure")
    _verify_rights_record_consistency(rrec_bytes, rr_bound)

    any_pricing = any(
        isinstance(f, dict) and not bool(f.get("disclosure_restricted"))
        for f in (held_preview.get("financial_by_section") or {}).values()
    )
    if any_pricing and not rr_bound.get("pricing_disclosure_permitted"):
        _fail("hosted.combined.disclosure_prepare.conflict", "combined preview includes pricing but rights_review forbids it")

    sec_acc_shas = {sec: policy.digest(section_acceptances[sec]) for sec in included_sections}
    agg_acc_sha = policy.digest(sec_acc_shas)
    content_sha = held_preview["derivative_content_sha256"]
    auth_src_sha = policy.file_sha(Path(authorization_source)) if authorization_source is not None else None

    draft = {
        "schema": DISCLOSURE_SCHEMA,
        "decision": "DISCLOSURE_AUTHORIZED",
        "authorization_mode": "COMBINED_MULTI_SECTION",
        "campaign_id": base_prof["campaign_id"],
        "profile_revision": base_sum["profile_revision"],
        "included_sections": included_sections,
        "authorized_sections": section_manifests,
        "section_acceptance_sha256s": sec_acc_shas,
        "acceptance_receipt_sha256": agg_acc_sha,
        "original_hold": {"by_section": by_section_out},
        "rights_review": rr_bound,
        "proposed_derivative_sha256": content_sha,
        "authorized_at": authorized_at,
        "authorization_basis": authorization_basis,
        "authorization_source_sha256": auth_src_sha,
    }
    if draft_out is not None:
        dpath = Path(draft_out)
        dpath.parent.mkdir(parents=True, exist_ok=True)
        with dpath.open("xb") as fh:
            fh.write(policy.canonical(draft) + b"\n")
        try:
            os.chmod(dpath, 0o600)
        except OSError:
            pass
    return {
        "status": "HELD_COMBINED_PREVIEW_PREPARED",
        "disposition": "NOT_FOR_PUBLICATION",
        "publication_state": held_preview["publication_state"],
        "included_sections": included_sections,
        "acceptance_receipt_sha256": agg_acc_sha,
        "section_acceptance_sha256s": sec_acc_shas,
        "derivative_content_sha256": content_sha,
        "preview_written": str(preview_out) if preview_out is not None else None,
        "draft_written": str(draft_out) if draft_out is not None else None,
        "disclosure_draft": draft,
    }


def validate_hosted_combined_disclosure(
    baseline_campaign: Path,
    *,
    include_baseline: bool = True,
    baseline_acceptance: dict[str, Any] | None = None,
    baseline_review_source: Path | None = None,
    baseline_scope: dict[str, Any] | None = None,
    supplemental_evidence: list[dict[str, Any]] | None = None,
    advanced_sections: list[dict[str, Any]] = (),
    combined_disclosure: dict[str, Any],
    combined_authorization_source: Path,
    combined_rights_record: Path,
    combined_hold_authority_records: dict[str, Path] | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Validate an explicit combined multi-section disclosure authorization chain without writing output."""
    ov = export_hosted_combined_derivative(
        baseline_campaign,
        include_baseline=include_baseline,
        baseline_acceptance=baseline_acceptance,
        baseline_review_source=baseline_review_source,
        baseline_scope=baseline_scope,
        supplemental_evidence=supplemental_evidence,
        advanced_sections=advanced_sections,
        combined_disclosure=combined_disclosure,
        combined_authorization_source=combined_authorization_source,
        combined_rights_record=combined_rights_record,
        combined_hold_authority_records=combined_hold_authority_records,
        canaries=canaries,
    )
    return {
        "verified": True,
        "schema": DISCLOSURE_SCHEMA,
        "authorization_mode": "COMBINED_MULTI_SECTION",
        "included_sections": ov["included_sections"],
        "disposition": ov["disposition"],
        "publication_state": ov["publication_state"],
        "derivative_content_sha256": ov["derivative_content_sha256"],
        "combined_disclosure_sha256": policy.digest(combined_disclosure),
    }


def export_hosted_combined_derivative(
    baseline_campaign: Path,
    *,
    include_baseline: bool = True,
    baseline_acceptance: dict[str, Any] | None = None,
    baseline_review_source: Path | None = None,
    baseline_disclosure: dict[str, Any] | None = None,
    baseline_authorization_source: Path | None = None,
    baseline_rights_record: Path | None = None,
    baseline_hold_authority_record: Path | None = None,
    baseline_scope: dict[str, Any] | None = None,
    supplemental_evidence: list[dict[str, Any]] | None = None,
    advanced_sections: list[dict[str, Any]] = (),
    combined_disclosure: dict[str, Any] | None = None,
    combined_authorization_source: Path | None = None,
    combined_rights_record: Path | None = None,
    combined_hold_authority_records: dict[str, Path] | None = None,
    destination: Path | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Combine independently verified Hosted baseline and earned Advanced section(s) into one derivative.

    Preserves strict section independence and Stage A3 combined publication integrity:
    - Never merges baseline (58 capability) and Advanced section denominators.
    - Inclusion or authorization of one section NEVER implicitly authorizes another.
    - Every included Advanced section is verified at acceptance-grade replay
      assurance against ``baseline_campaign``.
    - Expenditure stays strictly per-section (zero double-counting).
    - Multi-section ``PUBLICATION_READY`` combined derivatives (``> 1`` section)
      MUST supply an explicit ``combined_disclosure`` binding exact
      ``included_sections``, per-section manifests & acceptances, and the exact
      combined ``derivative_content_sha256``; separate per-section disclosures
      alone CANNOT assemble a ``PUBLICATION_READY`` multi-section derivative.
    """
    from . import hosted_advanced

    broot = Path(baseline_campaign)
    if not include_baseline and not advanced_sections:
        _fail("hosted.combined.export", "at least one section (baseline or advanced) must be selected")
    if destination is not None:
        dres = Path(destination).resolve()
        if dres.is_relative_to(broot.resolve()):
            _fail("hosted.combined.export.destination", "destination must be outside baseline_campaign")
        for spec in advanced_sections:
            if dres.is_relative_to(Path(spec["campaign_root"]).resolve()):
                _fail("hosted.combined.export.destination", "destination must be outside advanced campaign_root")

    comb_disc_inputs = (
        combined_disclosure is not None,
        combined_authorization_source is not None,
        combined_rights_record is not None,
    )
    if any(comb_disc_inputs) and not all(comb_disc_inputs):
        _fail(
            "hosted.combined.disclosure",
            "combined_disclosure, combined_authorization_source, and combined_rights_record must be supplied together",
        )

    base_val = hosted_runner.validate_hosted_campaign(broot, canaries=canaries)
    base_sdir = broot / "sections" / hosted_runner.SECTION_NAME
    base_prof = store.read_json(base_sdir / "profile.json")
    base_sum = store.read_json(base_sdir / "summary.json")

    # Canonical ordering across baseline + Coding + Reasoning + Long Context
    seen_adv: set[str] = set()
    ordered_adv: list[tuple[str, dict[str, Any]]] = []
    for spec in advanced_sections:
        sec_name = spec.get("section") or hosted_advanced.SECTION_CODING
        if sec_name not in hosted_advanced.HOSTED_ADVANCED_SECTIONS:
            _fail("hosted.combined.export", f"unsupported advanced section {sec_name!r}")
        if sec_name in seen_adv:
            _fail("hosted.combined.export", f"duplicate advanced section {sec_name!r}")
        seen_adv.add(sec_name)
        ordered_adv.append((sec_name, spec))
    ordered_adv.sort(key=lambda item: _combined_section_sort_key(item[0]))

    selected_count = (1 if include_baseline else 0) + len(ordered_adv)
    any_per_section_disclosure = bool(
        (include_baseline and baseline_disclosure is not None)
        or any(spec.get("disclosure") is not None for _, spec in ordered_adv)
    )

    # Stage A3: For multi-section combined derivatives (>1 section), separate per-section
    # disclosures alone CANNOT bypass explicit combined publication authorization!
    if selected_count > 1 and combined_disclosure is None and any_per_section_disclosure:
        _fail(
            "hosted.combined.combined_disclosure_required",
            "separate per-section disclosures cannot authorize a PUBLICATION_READY multi-section combined derivative; "
            "an explicit combined_disclosure binding exact included_sections, section manifests, acceptances, and "
            "combined derivative_content_sha256 is required (conflicting disclosure authority / missing combined authorization)",
        )

    section_overlays: list[tuple[str, dict[str, Any]]] = []
    section_acceptances: dict[str, dict[str, Any]] = {}
    section_disclosures: dict[str, dict[str, Any]] = {}
    section_pub_states: dict[str, str] = {}
    section_manifests: dict[str, str] = {}
    section_profiles: dict[str, dict[str, Any]] = {}

    if include_baseline:
        base_ov = export_hosted_derivative(
            broot,
            acceptance=baseline_acceptance,
            review_source=baseline_review_source,
            disclosure=baseline_disclosure if selected_count == 1 else None,
            authorization_source=baseline_authorization_source if selected_count == 1 else None,
            rights_record=baseline_rights_record if selected_count == 1 else None,
            hold_authority_record=baseline_hold_authority_record if selected_count == 1 else None,
            disclosure_scope=baseline_scope,
            supplemental_evidence=supplemental_evidence,
            canaries=canaries,
        )
        section_overlays.append((hosted_runner.SECTION_NAME, base_ov))
        section_pub_states[hosted_runner.SECTION_NAME] = base_ov["publication_state"]
        section_manifests[hosted_runner.SECTION_NAME] = base_val["manifest_sha256"]
        section_profiles[hosted_runner.SECTION_NAME] = base_prof
        if base_ov.get("scientific_acceptance") is not None:
            section_acceptances[hosted_runner.SECTION_NAME] = base_ov["scientific_acceptance"]
        if base_ov.get("disclosure_authorization") is not None:
            section_disclosures[hosted_runner.SECTION_NAME] = base_ov["disclosure_authorization"]

    for sec_name, spec in ordered_adv:
        acamp = Path(spec["campaign_root"])
        adv_ov = export_hosted_advanced_derivative(
            acamp,
            section=sec_name,
            acceptance=spec.get("acceptance"),
            review_source=Path(spec["review_source"]) if spec.get("review_source") is not None else None,
            disclosure=spec.get("disclosure") if selected_count == 1 else None,
            authorization_source=Path(spec["authorization_source"]) if (selected_count == 1 and spec.get("authorization_source") is not None) else None,
            rights_record=Path(spec["rights_record"]) if (selected_count == 1 and spec.get("rights_record") is not None) else None,
            hold_authority_record=Path(spec["hold_authority_record"]) if (selected_count == 1 and spec.get("hold_authority_record") is not None) else None,
            disclosure_scope=spec.get("disclosure_scope"),
            source_baseline_campaign=broot,
            source_acceptance=baseline_acceptance,
            source_review_source=Path(baseline_review_source) if baseline_review_source is not None else None,
            canaries=canaries,
        )
        section_overlays.append((sec_name, adv_ov))
        section_pub_states[sec_name] = adv_ov["publication_state"]
        section_manifests[sec_name] = adv_ov["manifest_sha256"]
        section_profiles[sec_name] = store.read_json(acamp / "sections" / sec_name / "profile.json")
        if adv_ov.get("scientific_acceptance") is not None:
            section_acceptances[sec_name] = adv_ov["scientific_acceptance"]
        if adv_ov.get("disclosure_authorization") is not None:
            section_disclosures[sec_name] = adv_ov["disclosure_authorization"]

    included_sections = [sname for sname, _ in section_overlays]
    all_synthetic = any(ov.get("synthetic") for _, ov in section_overlays)

    # Assemble clean per-section entries preserving independent denominators, windows, attribution & expenditure
    combined_sections: list[dict[str, Any]] = []
    per_section_financial: dict[str, Any] = {}
    per_section_windows: dict[str, Any] = {}
    per_section_attribution: dict[str, Any] = {}
    for sname, ov in section_overlays:
        sec_entry = copy.deepcopy((ov.get("hosted_sections") or [{}])[0])
        sec_entry["evaluation_window"] = ov.get("evaluation_window")
        sec_entry["implementation_attribution"] = {
            "executed_by": (ov.get("implementation_attribution") or {}).get("executed_by"),
            "scored_and_finalized_by": (ov.get("implementation_attribution") or {}).get("scored_and_finalized_by"),
        }
        if "deployment_continuity" in ov:
            sec_entry["deployment_continuity"] = ov["deployment_continuity"]
        if "source_baseline_provenance" in ov:
            sec_entry["source_baseline_provenance"] = ov["source_baseline_provenance"]
        if "advancement_eligibility" in ov:
            sec_entry["advancement_eligibility"] = ov["advancement_eligibility"]
        if "capability_qualification" in ov:
            sec_entry["capability_qualification"] = ov["capability_qualification"]
        if "api_performance" in ov:
            sec_entry["api_performance"] = ov["api_performance"]
        if "context_summary" in ov:
            sec_entry["context_summary"] = ov["context_summary"]
        if "token_usage" in ov:
            sec_entry["token_usage"] = ov["token_usage"]
        sec_entry["section_derivative_content_sha256"] = ov["derivative_content_sha256"]
        combined_sections.append(sec_entry)
        if "financial" in ov:
            per_section_financial[sname] = ov["financial"]
        per_section_windows[sname] = ov.get("evaluation_window")
        per_section_attribution[sname] = sec_entry["implementation_attribution"]

    cur = current_implementation_identity()
    first_ov = section_overlays[0][1]
    combined_payload: dict[str, Any] = {
        "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        "export_mode": "COMBINED_MULTI_SECTION",
        "evidence_kind": base_prof["evidence_kind"],
        "synthetic": all_synthetic,
        "included_sections": included_sections,
        "baseline_included": include_baseline,
        "provider": first_ov["provider"],
        "model": first_ov["model"],
        "reasoning": first_ov["reasoning"],
        "evaluation_windows_by_section": per_section_windows,
        "implementation_attribution": {
            "sections": per_section_attribution,
            "verified_by": {**cur, "verifier": "welp_next.hosted_publication.verify_hosted_combined_derivative"},
            "derivative_prepared_by": {**cur, "exporter_schema": EXPORT_SCHEMA, "prepared_utc": _now_utc()},
        },
        "hosted_sections": combined_sections,
        "financial_by_section": per_section_financial,
        "financial_isolation_note": (
            "Each section reports its own independent expenditure and pricing attribution; "
            "baseline and continuation expenditures are never merged or double-counted."
        ),
        "limitations_and_comparability": [
            "Combined Hosted API derivative preserves strict per-section denominators (e.g., 58 baseline capabilities, 3 Coding, 3 Reasoning, and 4 Long Context tasks are never pooled).",
            "Each section retains its own independent execution window, implementation provenance, manifest SHA-256, and acceptance/disclosure authority.",
            "Backend weights, hardware, quantization, inference engine, and exact tokenizer remain UNKNOWN unless independently verified.",
        ],
    }
    if not include_baseline:
        combined_payload["source_baseline_provenance"] = {
            "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
            "fixture_sha256": base_sum["fixture_sha256"],
            "section_manifest_sha256": base_val["manifest_sha256"],
            "baseline_publicly_disclosed": False,
            "note": "Source baseline remains private/withheld; only minimum advancement provenance is referenced.",
        }
    if supplemental_evidence and include_baseline and "supplemental_evidence" in section_overlays[0][1]:
        combined_payload["supplemental_evidence"] = section_overlays[0][1]["supplemental_evidence"]

    content_sha = policy.digest(_canonical_derivative_content(combined_payload))

    validated_combined_disclosure: dict[str, Any] | None = None
    if combined_disclosure is not None:
        if all_synthetic or base_prof["evidence_kind"] != "HOSTED_API":
            _fail("hosted.combined.disclosure", "SYNTHETIC_HOSTED_TEST is permanently ineligible for combined disclosure")
        missing_acc = [sec for sec in included_sections if sec not in section_acceptances]
        if missing_acc:
            _fail(
                "hosted.combined.disclosure",
                f"combined_disclosure requires validated scientific acceptance for every included section; missing: {missing_acc}",
            )
        validated_combined_disclosure = _validate_combined_disclosure_against_assembled(
            combined_disclosure=combined_disclosure,
            authorization_source=Path(combined_authorization_source),
            rights_record=Path(combined_rights_record),
            hold_authority_records=combined_hold_authority_records,
            base_prof=base_prof,
            base_sum=base_sum,
            included_sections=included_sections,
            section_manifests=section_manifests,
            section_profiles=section_profiles,
            section_acceptances=section_acceptances,
            per_section_financial=per_section_financial,
            computed_content_sha=content_sha,
            canaries=canaries,
        )

    if all_synthetic:
        disp, pstate = "NOT_FOR_PUBLICATION", "HELD_PRIVATE"
    elif validated_combined_disclosure is not None:
        disp, pstate = "PUBLICATION_READY", "PUBLICATION_READY"
    elif selected_count == 1 and all(st == "PUBLICATION_READY" for st in section_pub_states.values()):
        disp, pstate = "PUBLICATION_READY", "PUBLICATION_READY"
    elif all(st in ("ACCEPTED_PRIVATE", "PUBLICATION_READY") for st in section_pub_states.values()):
        disp, pstate = "NOT_FOR_PUBLICATION", "ACCEPTED_PRIVATE"
    else:
        disp, pstate = "NOT_FOR_PUBLICATION", "HELD_PRIVATE"

    overlay: dict[str, Any] = {
        "schema": EXPORT_SCHEMA,
        "disposition": disp,
        "publication_state": pstate,
        "derivative_content_sha256": content_sha,
        **combined_payload,
    }
    if section_acceptances:
        overlay["section_acceptances"] = section_acceptances
    if section_disclosures:
        overlay["section_disclosures"] = section_disclosures
    if validated_combined_disclosure is not None:
        overlay["combined_disclosure_authorization"] = validated_combined_disclosure
    overlay["derivative_envelope_sha256"] = _compute_derivative_envelope_sha256(overlay)

    hosted_public_safe(overlay, field="hosted_combined_derivative", canaries=canaries)
    if destination is not None:
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as fh:
            fh.write(policy.canonical(overlay) + b"\n")
        if pstate != "PUBLICATION_READY":
            try:
                os.chmod(dest, 0o600)
            except OSError:
                pass
    return overlay


def verify_hosted_combined_derivative(
    baseline_campaign: Path,
    derivative_path: Path,
    *,
    include_baseline: bool = True,
    baseline_acceptance: dict[str, Any] | None = None,
    baseline_review_source: Path | None = None,
    baseline_disclosure: dict[str, Any] | None = None,
    baseline_authorization_source: Path | None = None,
    baseline_rights_record: Path | None = None,
    baseline_hold_authority_record: Path | None = None,
    baseline_scope: dict[str, Any] | None = None,
    supplemental_evidence: list[dict[str, Any]] | None = None,
    advanced_sections: list[dict[str, Any]] = (),
    combined_disclosure: dict[str, Any] | None = None,
    combined_authorization_source: Path | None = None,
    combined_rights_record: Path | None = None,
    combined_hold_authority_records: dict[str, Path] | None = None,
    canaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Independently verify a saved combined multi-section Hosted derivative without mutating anything."""
    dpath = Path(derivative_path)
    saved = store.read_json(dpath)
    if saved.get("schema") != EXPORT_SCHEMA or saved.get("export_mode") != "COMBINED_MULTI_SECTION":
        _fail("hosted.combined.verify_derivative", "schema or export_mode mismatch")
    hosted_public_safe(saved, field="hosted.combined.verify_derivative", canaries=canaries)

    selected_count = (1 if include_baseline else 0) + len(advanced_sections)
    if saved.get("disposition") == "PUBLICATION_READY":
        if selected_count > 1:
            if combined_disclosure is None or combined_authorization_source is None or combined_rights_record is None:
                _fail(
                    "hosted.combined.verify_derivative",
                    "PUBLICATION_READY multi-section combined derivative requires combined_disclosure, "
                    "combined_authorization_source, and combined_rights_record",
                )
        else:
            if include_baseline and (baseline_acceptance is None or (baseline_disclosure is None and combined_disclosure is None)):
                _fail("hosted.combined.verify_derivative", "PUBLICATION_READY derivative requires full acceptance and disclosure")
            for spec in advanced_sections:
                if spec.get("acceptance") is None or (spec.get("disclosure") is None and combined_disclosure is None):
                    _fail("hosted.combined.verify_derivative", "PUBLICATION_READY derivative requires full acceptance and disclosure")

    regen = export_hosted_combined_derivative(
        baseline_campaign,
        include_baseline=include_baseline,
        baseline_acceptance=baseline_acceptance,
        baseline_review_source=baseline_review_source,
        baseline_disclosure=baseline_disclosure,
        baseline_authorization_source=baseline_authorization_source,
        baseline_rights_record=baseline_rights_record,
        baseline_hold_authority_record=baseline_hold_authority_record,
        baseline_scope=baseline_scope,
        supplemental_evidence=supplemental_evidence,
        advanced_sections=advanced_sections,
        combined_disclosure=combined_disclosure,
        combined_authorization_source=combined_authorization_source,
        combined_rights_record=combined_rights_record,
        combined_hold_authority_records=combined_hold_authority_records,
        canaries=canaries,
    )
    if saved.get("disposition") != regen["disposition"] or saved.get("publication_state") != regen["publication_state"]:
        _fail("hosted.combined.verify_derivative", "disposition or publication_state mismatch")
    s_content = _canonical_derivative_content(saved)
    r_content = _canonical_derivative_content(regen)
    if saved.get("derivative_content_sha256") != policy.digest(s_content) or s_content != r_content:
        _fail("hosted.combined.verify_derivative", "combined derivative scientific content or digest mismatch")
    if (
        saved.get("section_acceptances") != regen.get("section_acceptances")
        or saved.get("section_disclosures") != regen.get("section_disclosures")
        or saved.get("combined_disclosure_authorization") != regen.get("combined_disclosure_authorization")
    ):
        _fail("hosted.combined.verify_derivative", "embedded section acceptances or disclosures mismatch")
    orig_dpb = _validate_derivative_prepared_by(
        (saved.get("implementation_attribution") or {}).get("derivative_prepared_by"),
        field="hosted.combined.verify_derivative.derivative_prepared_by",
    )
    expected_env_sha = _compute_derivative_envelope_sha256(saved)
    if saved.get("derivative_envelope_sha256") != expected_env_sha:
        _fail(
            "hosted.combined.verify_derivative.envelope",
            "derivative_envelope_sha256 missing or mismatched (original exporter attribution or envelope was altered)",
        )
    return {
        "verified": True,
        "schema": EXPORT_SCHEMA,
        "export_mode": "COMBINED_MULTI_SECTION",
        "included_sections": regen["included_sections"],
        "derivative_file_sha256": policy.file_sha(dpath),
        "derivative_content_sha256": regen["derivative_content_sha256"],
        "derivative_envelope_sha256": expected_env_sha,
        "disposition": regen["disposition"],
        "publication_state": regen["publication_state"],
        "original_derivative_prepared_by": orig_dpb,
        "verified_by": current_implementation_identity(),
    }
