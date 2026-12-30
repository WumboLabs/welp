"""WELP successor M1 central enforcement policy — single authority.

This module is the ONLY place where profile validity, facet→outcome
derivation, attempt resolution, section state, evidence completeness, and
fatal device/host error detection are defined (SPEC §8.1 single-authority
rule). Consumers: CLI, runner, preflight, (later) the validator.

Methodology pin for M1: ``baseline-reliability-slice/1`` — the 20-task
reliability v3 slice, seed 42, ONE request per task. This is a deliberately
limited slice; no legacy paired-lane/two-seed measurement design is
imported here.

Budget rule (SPEC invariant 1, fixed-before-testing): ``budgets`` are
preselected from a recorded qualification package. The fixture's
``generation_budget.answer_budget`` is an answer allowance observed in the
fixture corpus — it is NEVER accepted as a generation cap or as a
qualification source, and profiles must carry the before-output budget
note (``budgets.note``) recording that budgets were fixed before outputs.

Return structures (explicit):

    canonical(value) -> bytes           # sorted, compact, UTF-8 JSON
    digest(value) -> str                # sha256 hex of canonical(value)
    file_sha(path) -> str               # streamed sha256 hex of file bytes
    validate_profile(profile) -> None   # raises CheckError on any defect
    derive_outcome(execution, completion, scoring, limits) -> dict:
        {"execution": str, "completion": str, "scoring": str, "limits": str,
         "outcome": "PASS"|"FAIL"|"NOT_EVALUABLE"|"INVALID"|"NOT_RUN",
         "reason": None|"BUDGET_LIMITED"|"CEILING_EXHAUSTED"|
                   "RUBRIC_INDETERMINATE"|"UNSCORABLE_ANSWER"|
                   "EXECUTION_FAILURE"|"NOT_RUN"}
    resolved_attempt(attempts) -> dict | None
    unit_pending(attempts) -> bool
    section_state(units, interrupted=False, blocked=False) ->
        "INTERRUPTED" | "BLOCKED" | "COMPLETED_PARTIAL" | "COMPLETED"
    evidence_complete(attempt_dir) -> bool   # predicate, never raises
    fatal_device_error(text) -> bool
    fatal_error_categories(text) -> list[str]
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shlex
from urllib.parse import urlsplit
import re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

# ---------------------------------------------------------------------------
# Pinned constants (single source of truth)

FRAMEWORK = "welp/1.0.0-alpha-m1"
METHODOLOGY = "baseline-reliability-slice/1"
FRAMEWORK_M2 = "welp/1.0.0-alpha-m2"
METHODOLOGY_M2 = "model-baseline/2"
METHODOLOGY_M3 = "model-baseline/3"
METHODOLOGY_M4 = "model-baseline/4"
METHODOLOGY_M5 = "model-baseline/5"
METHODOLOGY_M6 = "model-baseline/6"
METHODOLOGY_TEXT = "model-baseline-text/1"
METHODOLOGY_TEXT_V2 = "model-baseline-text/2"
METHODOLOGY_HOSTED_V1 = "hosted-baseline/1"
TEXT_CORE_METHODS = (METHODOLOGY_TEXT, METHODOLOGY_TEXT_V2)
PROSPECTIVE_CORE_METHODS = (METHODOLOGY_M4, METHODOLOGY_M5, METHODOLOGY_M6)
VERSIONED_CORE_METHODS = (METHODOLOGY_M3, METHODOLOGY_M4, METHODOLOGY_M5, METHODOLOGY_M6)
FULL_BASELINE_METHODS = (METHODOLOGY_M2, *VERSIONED_CORE_METHODS, *TEXT_CORE_METHODS)
CORE_BASELINE_FIXTURE_SHA256 = "97c88fdd2bafff2f0fec31a149ca1649c8048f925f2eff0fb916bab06e32b69b"
PROSPECTIVE_CORE_FIXTURE_SHA256 = "e1cfa829be0c8affbb299b0f19777fa34235a9c8e701d6f9b35475d8890d7c9b"
PROSPECTIVE_CORE_V5_FIXTURE_SHA256 = "954438d1ca600b1133ac49e2755f71f46bf696dd6113d5ff0306d115bde8294e"
PROSPECTIVE_CORE_V6_FIXTURE_SHA256 = "24516ea906a88194263b94601cbb7cdfd692f636862b98fd3636bdaf85bc535b"
TEXT_CORE_FIXTURE_SHA256 = "fb72d41d437857cff7f8c07d274623e8f8434094a1649ea7e4f252ecee5d6b6b"
TEXT_V2_CORE_FIXTURE_SHA256 = "fb8fdb44fbc91c30c9b7ec608d20d3e9ca80b5894ee69f9f939806e75700da17"
TEXT_EXECUTION_CONTRACT = "text-core/1"
_TEXT_DISPATCH_LIMITS = {
    "generation_dispatches": 66, "response_samples": 65,
    "extra_dispatches": 0, "pre_send_recoveries": 1,
}
_TEXT_RESOURCE_FLOORS = ("evidence_bytes", "host_bytes", "device_bytes")
CORE_BASELINE_ACTIVATION_FILENAME = "core-baseline-activation.json"
CORE_BASELINE_ACTIVATION = "core-baseline-opt-in/1"
CORE_ADVANCED_ACTIVATION = "core-advanced-opt-in/1"
ADVANCED_GATE_SECTIONS = {"coding": "coding", "reasoning": "advanced-reasoning",
                          "long-context": "advanced-long-context", "tool-use": "advanced-tool-use"}
TEXT_V2_ADVANCED_GATE_SECTIONS = {"coding": "coding", "reasoning": "advanced-reasoning",
                                  "long-context": "advanced-long-context"}
METHODOLOGY_AGENTIC = "agentic-offline/1"
METHODOLOGY_AGENTIC_PRELIVE = "agentic-offline/2"
METHODOLOGY_AGENTIC_PROPOSED = "agentic-offline/3"
METHODOLOGY_DIAGNOSTIC = "deployment-diagnostic/1"
METHODOLOGY_NATIVE_FIT_QUALIFICATION = "native-fit-qualification/1"
NATIVE_FIT_QUALIFICATION_KIND = "NATIVE_FIT_QUALIFICATION"
METHODOLOGY_CALIBRATION = "agentic-calibration/1"
SCORED_METHODOLOGY = "agentic/3"
SCHEMA_VERSION = 1
PROJECT_ROOT = Path(__file__).resolve().parents[1]
MAX_ATTEMPTS = 2
M1_SEED = 42
DEFAULT_TEMPERATURE = 0.2
DEFAULT_TOP_P = 0.95

#: ``runtime.backend`` is a supplied deployment condition (SPEC §3.1/§3.2):
#: the operating agent records the executed backend identity and WELP reports
#: it verbatim. It is not an admission vocabulary — no enumeration here, only
#: a nonempty recorded identity.
MODEL_EVIDENCE_KINDS = ("REAL_MODEL", "SOFTWARE_TEST")
EVIDENCE_KINDS = (*MODEL_EVIDENCE_KINDS, "TECHNICAL_DIAGNOSTIC", "CALIBRATION",
                  NATIVE_FIT_QUALIFICATION_KIND)
REASONING_ARMS = ("ON", "OFF", "NOT_CONFIGURABLE")

#: Explicit baseline-coverage precommitment carried in the profile under
#: ``coverage.requirement``. ``full`` = the complete required baseline: the
#: plan may exclude no required identity and the declared meter evidence must
#: cover every required context unit BEFORE the first scored request (SPEC
#: §10.1: all native constructions pass before scored inference). ``partial``
#: keeps the historical pinned-exclusion behavior. Absent means ``partial``.
COVERAGE_REQUIREMENTS = ("full", "partial")

#: Generic qualified context-meter contract (any qualified engine; the native
#: llama.cpp ``/props`` route keeps its own historical contract). Both
#: declared transports bind adapter, geometry and original usage witnesses.
CONTEXT_METER_CONTRACT = "context-meter/1"
PAIRED_METER_CONTRACT = "context-meter-paired/1"
TOKEN_METER_CONTRACT = "context-meter-tokens/1"
SINGLE_ROUTE_METER_CONTRACTS = (PAIRED_METER_CONTRACT, TOKEN_METER_CONTRACT)
METER_WITNESS_CLASSES = ("serialization", "literal_protection", "tool_continuation")

#: Facet vocabularies (SPEC §5.1). Exactly these values, nothing else.
EXECUTION_FACETS = ("VALID", "INVALID", "NOT_RUN")
COMPLETION_FACETS = ("COMPLETE", "INCOMPLETE", "NOT_APPLICABLE")
SCORING_FACETS = ("SCORED_PASS", "SCORED_FAIL", "NOT_SCOREABLE", "NOT_APPLICABLE")
LIMITS_FACETS = ("NONE", "BUDGET", "CEILING", "HOST")

#: Outcome classes whose execution facet is VALID (never rerun).
VALID_OUTCOMES = ("PASS", "FAIL", "NOT_EVALUABLE")

#: Profile control keys that must never reach the rendered request: identity,
#: transcript, streaming, and generation-budget/sampling channels are owned by
#: the runner from the profile's dedicated fields. ``max_completion_tokens``
#: is the OpenAI alias of ``max_tokens`` — same hazard, same rejection.
RESERVED_REQUEST_KEYS = frozenset(
    {
        "model",
        "messages",
        "stream",
        "max_tokens",
        "max_completion_tokens",
        "temperature",
        "top_p",
        "seed",
    }
)

#: Budget-source names that identify fixture answer allowances, never a
#: preselected qualification.
FORBIDDEN_BUDGET_SOURCES = frozenset({"answer_budget", "generation_budget"})

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_PCI_ID = re.compile(r"^[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-9a-f]$")
_KEY_TOKEN = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")
_CAMPAIGN_ID = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")

#: sanity bound for streamed hashing (never load files into memory; refuse to
#: hash absurd "files" such as a mis-pointed FIFO/proc node — regular files
#: larger than 16 TiB are treated as a profile error).
FILE_SHA_MAX_BYTES = 1 << 44
_CHUNK = 1 << 20


class CheckError(ValueError):
    """Raised for any fail-closed policy violation. ``field`` names the
    offending profile field or check name when known."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


# ---------------------------------------------------------------------------
# Canonical hashing


def canonical(value: Any) -> bytes:
    """Sorted, compact, UTF-8 JSON encoding of ``value``."""
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def digest(value: Any) -> str:
    """SHA-256 hex digest of canonical(value)."""
    return hashlib.sha256(canonical(value)).hexdigest()


def file_sha(path: str | Path) -> str:
    """Streamed SHA-256 hex of a regular local file (1 MiB chunks; memory
    bounded regardless of artifact size). Raises CheckError when the path is
    not an existing regular file or exceeds FILE_SHA_MAX_BYTES."""
    p = Path(path)
    try:
        st = p.stat()
    except OSError as exc:
        raise CheckError(f"artifact hashing: cannot stat {p}: {exc}") from exc
    if not _stat_regular(st):
        raise CheckError(f"artifact hashing: not a regular file: {p}")
    if st.st_size > FILE_SHA_MAX_BYTES:
        raise CheckError(
            f"artifact hashing: file exceeds {FILE_SHA_MAX_BYTES} bytes: {p}"
        )
    h = hashlib.sha256()
    try:
        with p.open("rb") as fh:
            while True:
                chunk = fh.read(_CHUNK)
                if not chunk:
                    break
                h.update(chunk)
    except OSError as exc:
        raise CheckError(f"artifact hashing: read failed for {p}: {exc}") from exc
    return h.hexdigest()


def _stat_regular(st: Any) -> bool:
    import stat as _stat

    return _stat.S_ISREG(st.st_mode)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)



def is_m2(profile: dict) -> bool:
    return profile.get("framework", {}).get("methodology") == METHODOLOGY_M2


def is_core_qualification(profile: dict) -> bool:
    return profile.get("framework", {}).get("methodology") == METHODOLOGY_M3


def is_versioned_core(profile: dict) -> bool:
    return profile.get("framework", {}).get("methodology") in VERSIONED_CORE_METHODS


def is_prospective_core_method(methodology: str) -> bool:
    return methodology in PROSPECTIVE_CORE_METHODS


def is_prospective_core(profile: dict) -> bool:
    return is_prospective_core_method((profile.get("framework") or {}).get("methodology", ""))


def core_fixture_sha256(methodology: str) -> str:
    if methodology == METHODOLOGY_M6:
        return PROSPECTIVE_CORE_V6_FIXTURE_SHA256
    if methodology == METHODOLOGY_M5:
        return PROSPECTIVE_CORE_V5_FIXTURE_SHA256
    if methodology == METHODOLOGY_M4:
        return PROSPECTIVE_CORE_FIXTURE_SHA256
    if methodology == METHODOLOGY_TEXT:
        return TEXT_CORE_FIXTURE_SHA256
    if methodology == METHODOLOGY_TEXT_V2:
        return TEXT_V2_CORE_FIXTURE_SHA256
    return CORE_BASELINE_FIXTURE_SHA256


def is_native_llama_cpp(profile: dict) -> bool:
    """True when the profile explicitly declares the native llama.cpp engine."""
    return ((profile.get("runtime") or {}).get("engine") or {}).get("name") == "llama.cpp"


def is_text_core_method(methodology: str) -> bool:
    return methodology in TEXT_CORE_METHODS


def is_text_core(profile: dict) -> bool:
    return is_text_core_method((profile.get("framework") or {}).get("methodology", ""))


def is_text_core_v2(profile: dict) -> bool:
    return (profile.get("framework") or {}).get("methodology") == METHODOLOGY_TEXT_V2


def advanced_gate_sections_for(profile: dict) -> dict[str, str]:
    """Permitted Advanced sections for a Core profile methodology."""
    if is_text_core_v2(profile):
        return TEXT_V2_ADVANCED_GATE_SECTIONS
    if is_text_core(profile):
        return {}
    return ADVANCED_GATE_SECTIONS


def is_pinned_baseline(profile: dict) -> bool:
    return is_versioned_core(profile) or is_text_core(profile)


def is_full_baseline(profile: dict) -> bool:
    """Shared execution and evidence protocol, not a scientific equivalence."""
    return profile.get("framework", {}).get("methodology") in FULL_BASELINE_METHODS


def is_core_real_baseline(profile: dict) -> bool:
    return is_pinned_baseline(profile) and profile.get("evidence_kind") == "REAL_MODEL"


def is_live_text(profile: dict) -> bool:
    return is_text_core(profile) and profile.get("evidence_kind") == "REAL_MODEL"


def text_admission_metadata_count(profile):
    # Models/configuration, two deterministic render/count pairs, each
    # qualified witness, history (and optional reasoning contrast), 8
    # Context and 5 Coding render/reserve pairs. No generations here.
    witnesses = context_meter_declaration(profile)["witnesses"]
    trips = 1 if paired_meter(profile) else 2
    return 2 + trips * (16 + len(witnesses)) + ("controls_contrast" in profile["reasoning"])


def is_supported_text_run(config):
    """Classify the original route after replay, never a detached export."""
    profile = config.get("profile") or {}
    if not is_live_text(profile):
        return False
    record = (config.get("execution_provenance") or {}).get("campaign_record")
    auth = (record.get("core_authorization") or {}) if _ordinary_core_record(record) else {}
    recorded_method = auth.get("methodology")
    return (_ordinary_core_record(record)
            and auth.get("text_contract") == TEXT_EXECUTION_CONTRACT
            and (recorded_method is None or recorded_method == profile["framework"]["methodology"]))


def _valid_text_limits(profile, scopes):
    limits = scopes["limits"]
    expected = _TEXT_DISPATCH_LIMITS | {"admission_metadata_requests": text_admission_metadata_count(profile)}
    return (isinstance(limits, dict)
            and set(limits) == set(expected) | {"admission_deadline_seconds", "max_owned_seconds"}
            | {"minimum_free_" + key for key in _TEXT_RESOURCE_FLOORS}
            and all(type(v) is int for v in limits.values())
            and all(limits[key] == value for key, value in expected.items())
            and 0 < limits["admission_deadline_seconds"] < limits["max_owned_seconds"]
            and all(limits["minimum_free_" + key] > 0 for key in _TEXT_RESOURCE_FLOORS))


def require_text_resource(profile, grant):
    """Bind the operator's independent resource admission, not an HTTP attestation."""
    path = Path(profile["campaign_root"]) / "resource-admission.json"
    scopes = grant["core_authorization"]
    try:
        raw = path.read_bytes()
        receipt = json.loads(raw)
        expected = {"campaign_id": profile["campaign_id"],
                    "profile_revision": scopes["sections"]["baseline"]["profile_revision"],
                    "execution_host": profile["deployment"]["execution_host"],
                    "inference_host": profile["deployment"]["inference_host"],
                    "device": profile["hardware"]["device"]}
        if (scopes["resource_receipt_sha256"] == hashlib.sha256(raw).hexdigest()
                and all(receipt[key] == value for key, value in expected.items())
                and datetime.fromisoformat(receipt["admitted_utc"]) <= datetime.fromisoformat(grant["declared_utc"])
                < datetime.fromisoformat(scopes["expires_utc"]) <= datetime.fromisoformat(receipt["expires_utc"])
                and all(type(receipt["free_" + key]) is int
                        and receipt["free_" + key] >= scopes["limits"]["minimum_free_" + key]
                        for key in _TEXT_RESOURCE_FLOORS)):
            return
    except (OSError, KeyError, TypeError, ValueError):
        pass
    raise CoreBaselineAuthorizationError("text_core.authorization: missing, changed or insufficient resource admission")


def require_core_qualification(profile: dict, *, core_baseline=False) -> None:
    """Recognize versioned Core evidence; live grants are checked separately."""
    if is_text_core(profile):
        if profile["framework"].get("version") != FRAMEWORK_M2:
            _fail("framework.version", "unknown framework/methodology pair")
        method = profile["framework"]["methodology"]
        if not core_baseline:
            _fail("methodology.scope", f"{method} requires a Core execution route")
        if profile.get("evidence_kind") not in MODEL_EVIDENCE_KINDS:
            _fail("evidence_kind", f"{method} requires SOFTWARE_TEST or scoped REAL_MODEL")
        return
    if is_versioned_core(profile):
        if profile["framework"].get("version") != FRAMEWORK_M2:
            _fail("framework.version", "unknown framework/methodology pair")
        method = profile["framework"]["methodology"]
        if method in (METHODOLOGY_M4, METHODOLOGY_M5, METHODOLOGY_M6):
            if not core_baseline:
                _fail("methodology.scope", f"{method} is Baseline only")
            if profile.get("evidence_kind") not in MODEL_EVIDENCE_KINDS:
                _fail("evidence_kind", f"{method} requires SOFTWARE_TEST or scoped REAL_MODEL")
            return
        if profile.get("evidence_kind") != "SOFTWARE_TEST" and not (
                core_baseline and is_core_real_baseline(profile)):
            _fail("evidence_kind", f"{METHODOLOGY_M3} is SOFTWARE_TEST only outside baseline opt-in")


def is_diagnostic(profile: dict) -> bool:
    return profile.get("framework", {}).get("methodology") == METHODOLOGY_DIAGNOSTIC


def is_native_fit_qualification(profile: dict) -> bool:
    return profile.get("framework", {}).get("methodology") == METHODOLOGY_NATIVE_FIT_QUALIFICATION


def is_calibration(profile: dict) -> bool:
    return profile.get("framework", {}).get("methodology") == METHODOLOGY_CALIBRATION


def forward_argv(profile: dict) -> list[str]:
    """Deterministic SSH local-forward argv derived from the profile's own
    declared endpoint port, inference host and remote serving port."""
    deployment = profile.get("deployment") or {}
    endpoint = urlsplit((profile.get("runtime") or {}).get("serve", {}).get("endpoint", ""))
    host = deployment.get("inference_host")
    remote_port = deployment.get("remote_serve_port")
    if (endpoint.hostname not in ("127.0.0.1", "localhost") or endpoint.port is None
            or not isinstance(host, str) or not host
            or not isinstance(remote_port, int) or isinstance(remote_port, bool)
            or not 0 < remote_port < 65536):
        raise CheckError("deployment.ssh_forward: endpoint port, inference_host and remote_serve_port required")
    return ["/usr/bin/ssh", "-N", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=15",
            "-o", "ServerAliveCountMax=3", "-L",
            f"127.0.0.1:{endpoint.port}:127.0.0.1:{remote_port}", host]



def task_applicability(profile: dict, task: dict) -> tuple[bool, str]:
    """Technical applicability only; never inferred from a model answer."""

    capabilities = profile.get("capabilities", {})
    for requirement in task.get("requires", []):
        if requirement == "native_tools":
            if (capabilities.get("native_tools") is not True or
                    not capabilities.get("qualification_source")):
                return False, "UNSUPPORTED: no qualified native tool interface declared"
        elif requirement == "context_meter":
            native = (is_native_llama_cpp(profile)
                      and profile["runtime"]["serve"]["echo_path"] == "/props")
            synthetic_meter = (profile.get("evidence_kind") == "SOFTWARE_TEST"
                               and capabilities.get("context_meter") is True)
            # Generic qualified meter (context-meter/1): a user-authorized,
            # engine-agnostic declaration. Admission here only recognizes the
            # declaration; the binding verification is meter_evidence_defects
            # (hashed witnesses vs original native responses) offline and the
            # live render/tokenize probe in preflight.online — never the
            # declaration alone and never an engine-name exception.
            generic_meter = context_meter_declaration(profile) is not None
            if not native and not synthetic_meter and not generic_meter:
                return False, "INTEGRATION_BLOCKED: no rendered-token context meter"
        elif requirement == "sandbox":
            if (capabilities.get("sandbox") is not True
                    or not capabilities.get("isolation_approval")):
                return False, "INTEGRATION_BLOCKED: approved isolated code executor not declared"
        else:
            _fail("task.requires", f"unknown deployment requirement {requirement!r}")
    checkpoint = task.get("context_checkpoint")
    if checkpoint is not None:
        headroom = task_budget(profile, task)["max_tokens"]
        if checkpoint + headroom > usable_context_capacity(profile):
            return False, "UNSUPPORTED: checkpoint plus fixed generation reserve exceeds qualified capacity"
    return True, ""


def _performance_timing_gaps(timing: dict) -> list[str]:
    """Required serving measurements, never a speed/quality threshold."""
    gaps = []
    for name in ("prompt", "generation"):
        value = timing.get("tokens_per_second", {}).get(name)
        if not _is_num(value) or not math.isfinite(value) or value <= 0:
            gaps.append(name + "_throughput")
    latency = timing.get("latency_seconds")
    if not _is_num(latency) or not math.isfinite(latency) or latency <= 0:
        gaps.append("latency")
    usage = timing.get("usage")
    if not isinstance(usage, dict) or any(
        not _is_int(usage.get(k)) or usage[k] <= 0
        for k in ("prompt_tokens", "completion_tokens")
    ):
        gaps.append("token_usage")
    ttft = timing.get("ttft_seconds")
    if timing.get("streaming") and (
        not _is_num(ttft) or not _is_num(latency) or not 0 <= ttft <= latency
    ):
        gaps.append("ttft")
    return gaps


def performance_gaps(score: dict, profile: dict, task: dict) -> list[str]:
    path = Path(score.get("path", ""))
    try:
        if task.get("repetitions", 1) > 1:
            receipt = json.loads((path / "repetitions.json").read_bytes())
            timings = [r["timings"] for r in receipt["repeats"]]
            if len(timings) != task["repetitions"]:
                return ["required_repetitions"]
        else:
            timings = [json.loads((path / "conditions.json").read_bytes())["timings"]]
    except (OSError, ValueError, KeyError, TypeError):
        return ["original_timing_observations"]
    gaps = [f"repeat-{i}:{field}" for i, timing in enumerate(timings, 1)
            for field in _performance_timing_gaps(timing or {})]
    from . import observation
    memory = any(observation.device_memory(profile, observation.read_snapshot(profile, path, name))
                 is not None for name in observation.NAMES)
    if not memory:
        gaps.append("memory_consumption")
    return gaps


def baseline_coverage(fixture: dict, units: dict, profile: dict) -> dict:
    """Every fixed applicable identity is required, not an overall percentage.

    Negative scored answers satisfy evidence coverage. Budgets, unreviewed
    answers and missing measurements remain separate from correctness scores.
    """
    if not isinstance(units, dict):
        _fail("coverage.units", "expected unit id to attempt-list mapping")
    categories = {}
    for task in fixture["tasks"]:
        category = task["category"]
        row = categories.setdefault(category, {
            "planned": 0, "applicable": 0, "measured": 0, "scored": 0,
            "pass": 0, "fail": 0, "budget_limited": 0, "indeterminate": 0,
            "excluded": {}, "missing": [], "unscored": []})
        row["planned"] += 1
        applicable, reason = task_applicability(profile, task)
        uid = task["id"]
        if not applicable:
            row["excluded"][uid] = reason
            continue
        row["applicable"] += 1
        score = resolved_attempt(units.get(uid, []))
        if score is None or score.get("execution") != "VALID":
            row["missing"].append(uid)
            continue
        row["measured"] += 1
        if category == "performance":
            gaps = performance_gaps(score, profile, task)
            if gaps:
                row["measured"] -= 1
                row["missing"].append(uid)
                row.setdefault("measurement_gaps", {})[uid] = gaps
            continue
        if score.get("scoring") in ("SCORED_PASS", "SCORED_FAIL"):
            row["scored"] += 1
            row["pass" if score["scoring"] == "SCORED_PASS" else "fail"] += 1
        else:
            row["unscored"].append(uid)
            if score.get("reason") in ("BUDGET_LIMITED", "CEILING_EXHAUSTED"):
                row["budget_limited"] += 1
            else:
                row["indeterminate"] += 1
    for category, row in categories.items():
        if not row["applicable"]:
            state = "UNSUPPORTED_OR_NON_EVALUABLE"
        elif row["missing"]:
            state = "PARTIALLY_COMPLETE"
        elif row["unscored"] or row["excluded"]:
            state = "COMPLETE_WITH_DOCUMENTED_LIMITATIONS"
        else:
            state = "COMPLETE"
        row["status"] = state
        row["minimum_measurement_coverage_met"] = bool(row["applicable"]) and not row["missing"]
        row["minimum_scoring_coverage_met"] = bool(row["applicable"]) and not row["missing"] and not row["unscored"]
        if category == "performance":
            row["minimum_scoring_coverage_met"] = None
    states = {r["status"] for r in categories.values()}
    overall = ("PARTIALLY_COMPLETE" if "PARTIALLY_COMPLETE" in states else
               "COMPLETE_WITH_DOCUMENTED_LIMITATIONS" if states - {"COMPLETE"} else "COMPLETE")
    return {"status": overall, "categories": categories,
            "rule": "Every fixed applicable task identity; one result per identity, no duplicated credit",
            "classification": None, "advancement": "NOT_CALIBRATED"}


# ---------------------------------------------------------------------------
# Coverage precommitment and the generic qualified context meter


def coverage_requirement(profile: dict) -> str:
    """The profile's explicit baseline-coverage precommitment.

    Absent (all historical profiles) means ``partial``: excluded identities
    are pinned in the run identity exactly as before. ``full`` additionally
    requires the complete required baseline before the first scored request.
    """
    requirement = (profile.get("coverage") or {}).get("requirement", "partial")
    if requirement not in COVERAGE_REQUIREMENTS:
        _fail("coverage.requirement", f"must be one of {COVERAGE_REQUIREMENTS}")
    return requirement


def exclusion_cause(reason: str) -> str:
    """Precise plan cause for an excluded identity: an integration gap in the
    qualified deployment, an unsupported model/runtime condition, or an
    unclassified reason. Never silently merged."""
    if isinstance(reason, str) and reason.startswith("INTEGRATION_BLOCKED"):
        return "integration"
    if isinstance(reason, str) and reason.startswith("UNSUPPORTED"):
        return "unsupported"
    return "unclassified"


def context_meter_declaration(profile: dict) -> dict | None:
    """The declared generic qualified context meter, or None. A legacy boolean
    ``capabilities.context_meter`` is NOT a declaration: it keeps only its
    historical native-llama.cpp / SOFTWARE_TEST meanings."""
    declaration = (profile.get("capabilities") or {}).get("context_meter")
    return declaration if isinstance(declaration, dict) else None


def meter_contract(profile: dict) -> str | None:
    return (context_meter_declaration(profile) or {}).get("contract")


def paired_meter(profile: dict) -> bool:
    return meter_contract(profile) in SINGLE_ROUTE_METER_CONTRACTS


def strict_paired_meter(profile: dict) -> bool:
    return meter_contract(profile) == PAIRED_METER_CONTRACT


def meter_origin_relative(profile: dict) -> bool:
    return meter_contract(profile) == TOKEN_METER_CONTRACT


def native_configuration(profile: dict) -> bool:
    return profile["runtime"]["serve"].get("configuration") == "native-properties"


def usable_context_capacity(profile: dict) -> int:
    capacity = profile["runtime"]["context_capacity"]
    return capacity - context_meter_declaration(profile)["context_margin"] if paired_meter(profile) else capacity


def meter_prompt_path(profile: dict) -> str:
    return "/tokenize" if paired_meter(profile) else "/apply-template"


def meter_token_request(prompt: str, *, add_special=True) -> dict:
    return {"content": prompt, "add_special": add_special, "parse_special": True}


def paired_token_ids(profile: dict, response: object) -> list[int] | None:
    """Check the native token vector and geometry without treating `fits` as authority."""
    if not isinstance(response, dict) or "error" in response:
        return None
    ids = response.get("tokens")
    margin = context_meter_declaration(profile)["context_margin"]
    slack = response.get("context_slack")
    slack_ok = (type(slack) is int and slack == margin
                if strict_paired_meter(profile) or "context_slack" in response
                else True)
    if (not isinstance(ids, list) or any(type(n) is not int or n < 0 for n in ids)
            or type(response.get("count")) is not int or response["count"] != len(ids)
            or type(response.get("max_model_len")) is not int
            or response["max_model_len"] != profile["runtime"]["context_capacity"]
            or not slack_ok):
        return None
    return ids


def meter_observation_ids(profile: dict, observation: dict, *, response_key="render_response") -> list[int] | None:
    """Read the native vector from a retained single-route or two-route observation."""
    rendered = observation.get(response_key)
    if not isinstance(rendered, dict):
        return None
    request, response = observation.get("tokenize_request"), observation.get("tokenize_response")
    if paired_meter(profile):
        if request is not None or response is not None:
            return None
        strict = strict_paired_meter(profile)
        if strict or "prompt" in rendered:
            if not isinstance(rendered.get("prompt"), str) or not rendered["prompt"]:
                return None
        ids = paired_token_ids(profile, rendered)
        if not ids:
            return None
        if strict or "remaining_context_tokens" in rendered:
            room = rendered.get("remaining_context_tokens")
            if type(room) is not int or room != max(0, usable_context_capacity(profile) - len(ids)):
                return None
        return ids
    if not isinstance(rendered.get("prompt"), str):
        return None
    if request != meter_token_request(rendered["prompt"]) or not isinstance(response, dict):
        return None
    ids = response.get("tokens")
    return ids if isinstance(ids, list) and all(type(n) is int and n >= 0 for n in ids) else None


def _validate_file_reference(value: Any, field: str) -> None:
    ref = _mapping(value, field)
    _abs_path(ref.get("path"), field + ".path")
    _hex64(ref.get("sha256"), field + ".sha256")


def _validate_meter_declaration(declaration: dict, capacity: int) -> None:
    """Structural validation; content verification runs at admission."""
    contracts = (CONTEXT_METER_CONTRACT, *SINGLE_ROUTE_METER_CONTRACTS)
    if declaration.get("contract") not in contracts:
        _fail("capabilities.context_meter.contract", f"must be one of {contracts}")
    if declaration["contract"] in SINGLE_ROUTE_METER_CONTRACTS:
        margin = declaration.get("context_margin")
        if type(margin) is not int or not 0 <= margin < capacity:
            _fail("capabilities.context_meter.context_margin", "must be an integer below native capacity")
    for key in ("adapter", "geometry_evidence"):
        _validate_file_reference(declaration.get(key),
                                 f"capabilities.context_meter.{key}")
    if declaration.get("deployment_identity") is not None:
        _validate_file_reference(declaration["deployment_identity"],
                                 "capabilities.context_meter.deployment_identity")
    witnesses = declaration.get("witnesses")
    if not isinstance(witnesses, list) or not witnesses:
        _fail("capabilities.context_meter.witnesses", "must be a nonempty list")
    for index, witness in enumerate(witnesses):
        field = f"capabilities.context_meter.witnesses[{index}]"
        witness = _mapping(witness, field)
        _nonempty_str(witness.get("name"), field + ".name")
        if witness.get("class") not in METER_WITNESS_CLASSES:
            _fail(field + ".class", f"must be one of {METER_WITNESS_CLASSES}")
        _validate_file_reference(witness.get("request"), field + ".request")
        _validate_file_reference(witness.get("response"), field + ".response")
        _int_at_least(witness.get("meter_tokens"), 1, field + ".meter_tokens")


def _meter_json(path: str) -> tuple[Any, str | None]:
    try:
        return json.loads(Path(path).read_bytes()), None
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        return None, str(exc)


def _historical_adapter_candidates(path: str) -> list[Path]:
    """Supported historical replay roots for a retired root-level adapter path.

    Preserves the profile's original recorded path and SHA-256 attribution:
    candidates are only admitted when their exact SHA-256 matches the profile's
    pinned digest.
    """
    declared = Path(path)
    candidates: list[Path] = []
    env_root = os.environ.get("WELP_HISTORICAL_ADAPTER_ROOT", "").strip()
    if env_root:
        root = Path(env_root)
        if root.is_absolute() and not root.is_symlink() and root.is_dir():
            candidates.extend((root / declared.name, root / "welp_next" / declared.name))
    # Retired canonical-root welp_next/<file> preserved under the workspace archive.
    if len(PROJECT_ROOT.parents) >= 2 and PROJECT_ROOT.parent.name == "worktrees":
        workspace = PROJECT_ROOT.parents[1]
        if declared.parent == workspace / "welp_next":
            candidates.append(
                workspace / "tmp" / "repository-consolidation-stabilization"
                / "root-stale-snapshot" / "welp_next" / declared.name
            )
    return candidates


def _deployment_identity_doc(profile: dict) -> tuple[dict | None, list[str]]:
    """Verify optional hashed artifact + loaded-runtime identity evidence.

    Used when a native endpoint's properties cannot report the absolute
    artifact path directly (e.g. omitted or non-absolute runtime default).
    Never overrides an explicit contradictory absolute path from the endpoint.
    """
    declaration = context_meter_declaration(profile)
    ref = (declaration or {}).get("deployment_identity")
    if ref is None:
        return None, []
    defects = _meter_file_defects(ref, "deployment_identity")
    if defects:
        return None, defects
    doc, error = _meter_json(str(ref.get("path", "")))
    if error is not None or not isinstance(doc, dict):
        return None, ["meter.deployment_identity.body"]
    artifact = profile["model"]["artifact"]
    exe = doc.get("runtime_executable")
    args = doc.get("launch_args")
    reported = doc.get("reported_model_path")
    checks = [
        ("artifact_path", doc.get("artifact_path") == artifact["path"]),
        ("artifact_sha256", doc.get("artifact_sha256") == artifact["sha256"]),
        ("model_alias", doc.get("model_alias") == profile["runtime"]["serve"]["model_id"]),
        ("runtime_executable", isinstance(exe, dict)
         and isinstance(exe.get("path"), str) and exe["path"].startswith("/")
         and bool(_HEX64.fullmatch(str(exe.get("sha256"))))),
        ("launch_args", isinstance(args, list) and bool(args)
         and all(isinstance(item, str) for item in args)
         and artifact["path"] in args),
        ("reported_model_path", reported is None
         or (isinstance(reported, str) and bool(reported.strip()) and not reported.startswith("/"))),
    ]
    bad = [f"meter.deployment_identity.{name}" for name, ok in checks if not ok]
    return (None if bad else doc), bad


def _meter_file_defects(reference: Any, name: str) -> list[str]:
    """Hashed-evidence check: the declared file must exist and hash-match."""
    if not isinstance(reference, dict):
        return [f"meter.{name}.reference"]
    path, sha = reference.get("path"), reference.get("sha256")
    if not isinstance(path, str) or not path.strip() or not _HEX64.fullmatch(str(sha)):
        return [f"meter.{name}.identity"]
    try:
        if file_sha(path) != sha:
            return [f"meter.{name}.sha256"]
        return []
    except (OSError, ValueError):
        if name == "adapter":
            for candidate in _historical_adapter_candidates(path):
                try:
                    if not candidate.is_symlink() and file_sha(candidate) == sha:
                        return []
                except (OSError, ValueError):
                    continue
        return [f"meter.{name}.unreadable"]


def _witness_native_prompt_tokens(raw: bytes) -> int | None:
    """``usage.prompt_tokens`` from one ORIGINAL retained response body: a
    JSON envelope, or an SSE stream whose frames carry usage (last wins)."""
    def _from_usage(usage):
        if isinstance(usage, dict) and _is_int(usage.get("prompt_tokens")) \
                and usage["prompt_tokens"] > 0:
            return usage["prompt_tokens"]
        return None

    try:
        envelope = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        envelope = None
    if isinstance(envelope, dict):
        value = _from_usage(envelope.get("usage"))
        if value is not None:
            return value
    value = None
    for line in raw.splitlines():
        if not line.startswith(b"data:"):
            continue
        payload = line[5:].strip()
        if payload == b"[DONE]":
            break
        try:
            frame = json.loads(payload)
        except (ValueError, UnicodeDecodeError):
            continue
        if isinstance(frame, dict):
            candidate = _from_usage(frame.get("usage"))
            if candidate is not None:
                value = candidate
    return value


def meter_evidence_defects(profile: dict) -> list[str]:
    """Offline verification of a declared generic context meter. Accepts no
    asserted verdict: every declared file must exist and hash-match, each
    witness's meter count must equal the native ``usage.prompt_tokens`` of
    the SAME hashed original response, witness requests must carry the
    profile's model/sampler/reasoning contract, and the geometry records must
    be passed native constructions bound to this deployment's engine/artifact/
    template identity. No endpoint contact; the live compatibility probe runs
    in preflight.online."""
    declaration = context_meter_declaration(profile)
    if declaration is None:
        return []
    defects = []

    def check(name, ok):
        if not ok:
            defects.append("meter." + name)

    check("contract", declaration.get("contract") in (CONTEXT_METER_CONTRACT, *SINGLE_ROUTE_METER_CONTRACTS))
    for key in ("adapter", "geometry_evidence"):
        defects.extend(_meter_file_defects(declaration.get(key), key))
    _, identity_defects = _deployment_identity_doc(profile)
    defects.extend(identity_defects)
    witnesses = declaration.get("witnesses")
    if not isinstance(witnesses, list) or not witnesses:
        check("witnesses", False)
        return defects
    model_id = profile["runtime"]["serve"]["model_id"]
    samplers = sampling_settings(profile)
    controls = profile["reasoning"]["controls"]
    classes = set()
    live_text = is_live_text(profile)
    text_stream = False
    for index, witness in enumerate(witnesses):
        prefix = f"witness[{index}]"
        if not isinstance(witness, dict):
            check(prefix, False)
            continue
        if isinstance(witness.get("class"), str):
            classes.add(witness["class"])
        for key in ("request", "response"):
            defects.extend(_meter_file_defects(witness.get(key), f"{prefix}.{key}"))
        request, error = _meter_json(str((witness.get("request") or {}).get("path", "")))
        if error is not None or not isinstance(request, dict):
            check(prefix + ".request.body", False)
        else:
            if is_text_core(profile):
                try:
                    require_text_request(request)
                except CheckError:
                    check(prefix + ".request.native_tool_protocol", False)
            check(prefix + ".request.model", request.get("model") == model_id)
            for key, want in samplers.items():
                if key in request:
                    check(f"{prefix}.request.sampling.{key}", request[key] == want)
            for key, want in controls.items():
                check(f"{prefix}.request.control.{key}", request.get(key) == want)
        response = witness.get("response")
        if isinstance(response, dict):
            try:
                raw = Path(response["path"]).read_bytes()
            except (OSError, ValueError):
                raw = None
            native_tokens = _witness_native_prompt_tokens(raw) if raw is not None else None
            check(prefix + ".parity",
                  native_tokens is not None
                  and witness.get("meter_tokens") == native_tokens)
            if live_text and raw is not None and isinstance(request, dict):
                from .runner import reconstruct_response, _text_exchange_defect
                stream = request.get("stream") is True
                recon = reconstruct_response(raw, streaming=stream, text_only=True)
                defect = _text_exchange_defect(recon, None, needs_history=False, authentic=True)
                check(prefix + ".response.text_protocol", recon["complete"] and not defect)
                options = request.get("stream_options")
                text_stream |= (stream and not defect and recon["complete"] and recon["has_content_delta"]
                                and isinstance(options, dict) and options.get("include_usage") is True
                                and all(recon["native_timings"][key] > 0
                                        for key in ("prompt_per_second", "predicted_per_second")))
        else:
            check(prefix + ".response.reference", False)
    check("witness.classes", {
        # serialization + literal/control-token protection are mandatory for
        # every qualified meter; the tool-continuation witness is required
        # only when the qualified profile actually declares native tools.
        "serialization", "literal_protection",
        *({"tool_continuation"} if (profile.get("capabilities") or {}).get("native_tools") is True else set()),
    } <= classes)
    if live_text:
        check("streaming.witness", text_stream)
    defects.extend(_geometry_rows_defects(profile, declaration))
    return defects


def _geometry_rows_defects(profile: dict, declaration: dict) -> list[str]:
    """Every geometry record must be a passed native construction bound to
    this deployment's engine/artifact/template identity."""
    reference = declaration.get("geometry_evidence")
    if not isinstance(reference, dict):
        return ["meter.geometry.reference"]
    rows, error = _meter_json(str(reference.get("path", "")))
    if error is not None or not isinstance(rows, list) or not rows:
        return ["meter.geometry.records"]
    defects = []
    engine = profile["runtime"]["engine"]
    expected_meta = {
        "engine": f"{engine['name']}/{engine['version']}",
        "model_sha256": profile["model"]["artifact"]["sha256"],
        "template_sha256": profile["model"]["tokenizer_chat_template"]["sha256"],
    }
    for index, row in enumerate(rows):
        prefix = f"meter.geometry[{index}]"
        if not isinstance(row, dict) or not isinstance(row.get("unit_id"), str):
            defects.append(prefix + ".unit_id")
            continue
        evidence = row.get("evidence")
        prepared = row.get("prepared")
        construction = (prepared or {}).get("construction") if isinstance(prepared, dict) else None
        meta = (evidence or {}).get("measure_meta") if isinstance(evidence, dict) else None
        gates = (evidence or {}).get("gates") if isinstance(evidence, dict) else None
        if not isinstance(evidence, dict) or evidence.get("kind") != "constructed_context":
            defects.append(prefix + ".evidence")
            continue
        if not isinstance(construction, dict) or not isinstance(meta, dict):
            defects.append(prefix + ".identity")
            continue
        for field, want in expected_meta.items():
            if meta.get(field) != want:
                defects.append(f"{prefix}.{field}")
        rendered = evidence.get("rendered_tokens")
        occupancy = evidence.get("occupancy_pct")
        if (construction.get("rendered_tokens") != rendered
                or not _is_int(rendered) or rendered <= 0
                or not _is_num(occupancy) or not math.isfinite(occupancy)
                or not 97.0 <= occupancy <= 100.0):
            defects.append(prefix + ".occupancy")
        if not ((gates or {}).get("occupancy") or {}).get("hard_pass") \
                or not ((gates or {}).get("placement") or {}).get("pass"):
            defects.append(prefix + ".gates")
    return defects


def geometry_coverage_defects(profile: dict, fixture: dict) -> list[str]:
    """Bind the declared geometry evidence to THIS fixture's required context
    units and re-validate each record with the unchanged M2 predicate
    (baseline.validate_preparation): byte-exact reconstruction, geometry
    re-derivation from the recorded token evidence, gates, and the retained
    tokenizer identity bound to this deployment. Also checks the CURRENT
    completion reserve against the qualified capacity for every recorded
    construction. Offline; no endpoint. Without a declared meter there is
    nothing to bind — an empty list lets the native/synthetic route prove
    geometry live before the first scored generation."""
    required = {task["id"]: task for task in fixture["tasks"]
                if "context_meter" in (task.get("requires") or [])}
    if not required:
        return []
    declaration = context_meter_declaration(profile)
    if declaration is None:
        return []
    reference = declaration.get("geometry_evidence")
    rows, error = _meter_json(str((reference or {}).get("path", ""))) \
        if isinstance(reference, dict) else (None, "missing")
    if error is not None or not isinstance(rows, list):
        return ["meter.geometry.records"]
    qualified = {}
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("unit_id"), str):
            qualified.setdefault(row["unit_id"], row)
    defects = []
    from . import baseline
    capacity = usable_context_capacity(profile)
    for uid, task in sorted(required.items()):
        row = qualified.get(uid)
        if row is None:
            defects.append(f"meter.geometry.coverage: {uid} has no qualified native construction")
            continue
        prepared = row.get("prepared")
        evidence = row.get("evidence")
        if not isinstance(prepared, dict) or not isinstance(evidence, dict):
            defects.append(f"meter.geometry.coverage: {uid} record is incomplete")
            continue
        try:
            baseline.validate_preparation(profile, task, prepared, evidence)
        except CheckError as exc:
            defects.append(f"meter.geometry.validation: {uid}: {exc}")
            continue
        rendered = evidence.get("rendered_tokens")
        reserve = task_budget(profile, task)["max_tokens"]
        if _is_int(rendered) and rendered + reserve > capacity:
            defects.append(f"meter.geometry.capacity: {uid} rendered {rendered} plus "
                           f"generation reserve {reserve} exceeds qualified capacity {capacity}")
    return defects

# ---------------------------------------------------------------------------
# Profile validation (structural + internal-consistency, fail-closed)


def _fail(field: str, message: str) -> None:
    raise CheckError(f"{field}: {message}", field=field)


def _mapping(container: Any, field: str) -> dict:
    if not isinstance(container, dict):
        _fail(field, "must be a JSON object")
    return container


def _at(profile: dict, dotted: str) -> Any:
    cur: Any = profile
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _need(profile: dict, dotted: str, field: str | None = None) -> Any:
    value = _at(profile, dotted)
    if value is None:
        _fail(field or dotted, "required field missing")
    return value


def _nonempty_str(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(field, "must be a nonempty string")
    return value


def _abs_path(value: Any, field: str) -> str:
    _nonempty_str(value, field)
    if not value.startswith("/"):
        _fail(field, f"must be an absolute local path, got {value!r}")
    return value


def _hex64(value: Any, field: str) -> str:
    _nonempty_str(value, field)
    if not _HEX64.match(value):
        _fail(field, "must be a 64-char lowercase hex SHA-256")
    return value


def _int_at_least(value: Any, minimum: int, field: str) -> int:
    if not _is_int(value) or value < minimum:
        _fail(field, f"must be an integer >= {minimum}")
    return value


def _scan_reserved_controls(node: Any, path: str) -> None:
    """Reject reserved request keys anywhere inside reasoning.controls."""
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(key, str) and key in RESERVED_REQUEST_KEYS:
                _fail(
                    f"{path}.{key}",
                    f"profile control overrides reserved request key "
                    f"'{key}'; request identity, transcript, streaming, "
                    f"generation budget and sampling are runner-owned",
                )
            _scan_reserved_controls(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, item in enumerate(node):
            _scan_reserved_controls(item, f"{path}[{i}]")


TEXT_TOOL_FIELDS = frozenset({
    "tools", "tool_choice", "parallel_tool_calls", "tool_calls", "tool_call_id",
    "function_call", "function_calls", "functions",
})


def require_text_request(body: Any) -> None:
    """Reject native tool protocol, without interpreting ordinary text content."""
    def scan(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in TEXT_TOOL_FIELDS:
                    _fail(f"{path}.{key}", "native tool protocol is not permitted for Text")
                if key == "role" and value in ("tool", "function"):
                    _fail(f"{path}.role", "native tool roles are not permitted for Text")
                scan(value, f"{path}.{key}")
        elif isinstance(node, list):
            for index, value in enumerate(node):
                scan(value, f"{path}[{index}]")
    scan(body, "request")


def _validate_profile_id(profile: dict) -> None:
    profile_id = _nonempty_str(_need(profile, "profile_id"), "profile_id")
    if not _KEY_TOKEN.match(profile_id) or ".." in profile_id:
        _fail(
            "profile_id",
            "lowercase-hyphen convention; segments of [a-z0-9.]; got "
            f"{profile_id!r}",
        )
    model_key = _nonempty_str(_need(profile, "model.model_key"), "model.model_key")
    if not profile_id.startswith(model_key + "-"):
        _fail("profile_id", f"must start with model key {model_key!r}")
    arm = _need(profile, "reasoning.arm")
    arm_token = str(arm).lower().replace("_", "-")
    date_part = profile_id[-10:]
    try:
        datetime.strptime(date_part, "%Y-%m-%d")
    except ValueError:
        _fail("profile_id", "must end with a valid YYYY-MM-DD date")
    suffix = f"-{arm_token}-{date_part}"
    if not profile_id.endswith(suffix):
        _fail("profile_id", f"must end with {suffix!r} for reasoning.arm")
    device_backend = profile_id[len(model_key) + 1:-len(suffix)]
    if not device_backend:
        _fail("profile_id", "missing <device-backend> segment before reasoning arm")


def _validate_campaign_root(profile: dict) -> None:
    campaign_id = _nonempty_str(_need(profile, "campaign_id"), "campaign_id")
    if not _CAMPAIGN_ID.match(campaign_id):
        _fail("campaign_id", "lowercase-hyphen convention")
    root = _abs_path(_need(profile, "campaign_root"), "campaign_root")
    normalized = PurePosixPath(root)
    if normalized.name != campaign_id:
        _fail(
            "campaign_root",
            f"must be the full campaign directory ending in campaign_id "
            f"{campaign_id!r}, got {root!r}",
        )


def _validate_sampling(profile: dict) -> None:
    sampling = _mapping(_need(profile, "sampling"), "sampling")
    # sampling is spread into the request body: temperature/top_p/seed are
    # the legitimate sampler keys here; any other reserved request
    # identity/transcript/budget key is rejected offline (named).
    for key in sampling:
        if key in RESERVED_REQUEST_KEYS - {"temperature", "top_p", "seed"}:
            _fail(
                f"sampling.{key}",
                f"sampling overrides reserved request key '{key}'; request "
                f"identity, transcript, streaming and generation budget are "
                f"runner-owned (only temperature/top_p/seed are valid here)",
            )
    temperature = sampling.get("temperature")
    if not _is_num(temperature) or not (0.0 <= float(temperature) <= 2.0):
        _fail("sampling.temperature", "must be a number in [0, 2]")
    top_p = sampling.get("top_p")
    if not _is_num(top_p) or not (0.0 < float(top_p) <= 1.0):
        _fail("sampling.top_p", "must be a number in (0, 1]")
    seed = _need(profile, "sampling.seed")
    if not _is_int(seed):
        _fail("sampling.seed", "must be an integer")
    configured = (is_full_baseline(profile) or is_diagnostic(profile)
                  or is_calibration(profile) or is_native_fit_qualification(profile))
    if not configured and seed != M1_SEED:
        _fail("sampling.seed", f"M1 methodology pins seed {M1_SEED}")
    if configured or float(temperature) != DEFAULT_TEMPERATURE or float(top_p) != DEFAULT_TOP_P:
        # Deviations from methodology defaults require recorded qualification
        # support: an explicit source path inside the sampling record.
        source = sampling.get("qualification_source")
        if not isinstance(source, str) or not source.startswith("/"):
            _fail(
                "sampling.qualification_source",
                f"sampling deviates from the methodology defaults "
                f"({DEFAULT_TEMPERATURE}/{DEFAULT_TOP_P}); an absolute "
                f"qualification_source path recording that deviation is "
                f"required",
            )


def _validate_budgets(profile: dict) -> None:
    import math

    budgets = _mapping(_need(profile, "budgets"), "budgets")
    _int_at_least(budgets.get("max_tokens"), 1, "budgets.max_tokens")
    timeout = budgets.get("timeout_seconds")
    if (
        not _is_num(timeout)
        or not math.isfinite(float(timeout))
        or float(timeout) <= 0
    ):
        _fail(
            "budgets.timeout_seconds",
            "must be a finite number > 0 (NaN/Infinity rejected)",
        )
    source = budgets.get("qualification_source")
    _nonempty_str(source, "budgets.qualification_source")
    if source.strip().lower() in FORBIDDEN_BUDGET_SOURCES:
        _fail(
            "budgets.qualification_source",
            "fixture answer_budget/generation_budget is an answer allowance, "
            "never a preselected generation-budget source",
        )
    note = budgets.get("note")
    _nonempty_str(note, "budgets.note")
    overrides = budgets.get("by_category", {})
    if (not isinstance(overrides, dict)
            or (overrides and not (is_full_baseline(profile) or is_native_fit_qualification(profile)))):
        _fail("budgets.by_category", "M2 category budget object required")
    for category, values in overrides.items():
        if not isinstance(category, str) or not isinstance(values, dict):
            _fail("budgets.by_category", "category names map to budget objects")
        if set(values) - {"max_tokens", "timeout_seconds"}:
            _fail("budgets.by_category", "only token and time limits may be overridden")
        if "max_tokens" in values:
            _int_at_least(values["max_tokens"], 1, "budgets.by_category.max_tokens")
        seconds = values.get("timeout_seconds", timeout)
        if not _is_num(seconds) or not math.isfinite(seconds) or seconds <= 0:
            _fail("budgets.by_category.timeout_seconds", "finite positive deadline required")


def task_budget(profile: dict, task: dict) -> dict:
    """Fixed qualified category budget; no data-dependent ceiling changes."""
    budgets = dict(profile["budgets"])
    overrides = budgets.get("by_category", {}).get(task.get("category"), {})
    budgets.update(overrides)
    return budgets


def _validate_serve(profile: dict) -> None:
    serve = _mapping(_need(profile, "runtime.serve"), "runtime.serve")
    endpoint = _nonempty_str(serve.get("endpoint"), "runtime.serve.endpoint")
    _validate_local_endpoint(endpoint)
    if serve.get("auth") not in (None, "bearer-env"):
        _fail("runtime.serve.auth", "only bearer-env is supported")
    if serve.get("configuration") not in (None, "native-properties"):
        _fail("runtime.serve.configuration", "only native-properties is supported")
    if native_configuration(profile) and not paired_meter(profile):
        _fail("runtime.serve.configuration", "native-properties requires paired metering")
    _nonempty_str(serve.get("model_id"), "runtime.serve.model_id")
    echo_path = _nonempty_str(serve.get("echo_path"), "runtime.serve.echo_path")
    if not echo_path.startswith("/") or echo_path.startswith("//"):
        _fail(
            "runtime.serve.echo_path",
            "must be an absolute endpoint-relative path beginning with '/'",
        )
    if any(c in echo_path for c in "?# \t\r\n"):
        _fail("runtime.serve.echo_path", "must be a plain path without query/fragment/whitespace")


def _validate_local_endpoint(endpoint: str) -> None:
    from urllib.parse import urlsplit

    parts = urlsplit(endpoint)
    if parts.scheme not in ("http", "https"):
        _fail("runtime.serve.endpoint", f"scheme must be http/https, got {endpoint!r}")
    host = (parts.hostname or "").lower()
    if host not in ("127.0.0.1", "localhost", "::1"):
        _fail(
            "runtime.serve.endpoint",
            f"local (loopback) endpoints only, got host {host!r}",
        )
    if "@" in parts.netloc:
        _fail("runtime.serve.endpoint", "userinfo is not allowed in the endpoint")
    if parts.query or parts.fragment:
        _fail("runtime.serve.endpoint", "query/fragment not allowed in the endpoint")


def validate_profile(profile: dict, *, core_baseline=False) -> None:
    """Full structural + internal-consistency validation. Raises CheckError
    naming the offending field on the first defect; returns None when valid.

    Known framework/methodology pairs are checked together. M1 remains the
    accepted reliability slice; M2 fixes the complete Model inventory.
    SOFTWARE_TEST requires full structure and artifact; REAL_MODEL also
    requires hardware evidence and qualification provenance.
    """
    _mapping(profile, "profile")
    schema_version = _need(profile, "schema_version")
    if not _is_int(schema_version) or schema_version != SCHEMA_VERSION:
        _fail("schema_version", f"must be {SCHEMA_VERSION}")

    framework = _mapping(_need(profile, "framework"), "framework")
    version = _nonempty_str(framework.get("version"), "framework.version")
    methodology = _nonempty_str(framework.get("methodology"), "framework.methodology")
    if (version, methodology) not in (
        (FRAMEWORK, METHODOLOGY), (FRAMEWORK_M2, METHODOLOGY_M2),
        (FRAMEWORK_M2, METHODOLOGY_M3),
        (FRAMEWORK_M2, METHODOLOGY_M4),
        (FRAMEWORK_M2, METHODOLOGY_M5),
        (FRAMEWORK_M2, METHODOLOGY_M6),
        (FRAMEWORK_M2, METHODOLOGY_TEXT),
        (FRAMEWORK_M2, METHODOLOGY_TEXT_V2),
        (FRAMEWORK_M2, METHODOLOGY_DIAGNOSTIC), (FRAMEWORK_M2, METHODOLOGY_CALIBRATION),
        (FRAMEWORK_M2, METHODOLOGY_NATIVE_FIT_QUALIFICATION),
    ):
        _fail("framework.version", "unknown framework/methodology pair")

    evidence_kind = _nonempty_str(_need(profile, "evidence_kind"), "evidence_kind")
    if evidence_kind not in EVIDENCE_KINDS:
        _fail("evidence_kind", f"must be one of {EVIDENCE_KINDS}")
    require_core_qualification(profile, core_baseline=core_baseline)
    real = evidence_kind == "REAL_MODEL"
    if (is_diagnostic(profile) != (evidence_kind == "TECHNICAL_DIAGNOSTIC")):
        _fail("evidence_kind", "technical diagnostics require their disjoint methodology/evidence kind")
    if ((evidence_kind == NATIVE_FIT_QUALIFICATION_KIND and not is_native_fit_qualification(profile))
            or (is_native_fit_qualification(profile)
                and evidence_kind not in (NATIVE_FIT_QUALIFICATION_KIND, "SOFTWARE_TEST"))):
        _fail("evidence_kind", "native-fit qualification cannot supply Model science or other diagnostics")
    if evidence_kind == "CALIBRATION" and not is_calibration(profile):
        _fail("evidence_kind", "calibration evidence requires its disjoint methodology")
    if is_calibration(profile) and evidence_kind not in ("CALIBRATION", "SOFTWARE_TEST"):
        _fail("evidence_kind", "calibration cannot supply Model science or protocol diagnostics")

    _validate_profile_id(profile)
    _validate_campaign_root(profile)

    model = _mapping(_need(profile, "model"), "model")
    model_key = _nonempty_str(model.get("model_key"), "model.model_key")
    if not _KEY_TOKEN.match(model_key) or ".." in model_key:
        _fail("model.model_key", "lowercase key token ([a-z0-9.-])")
    artifact = _mapping(_need(profile, "model.artifact"), "model.artifact")
    _abs_path(artifact.get("path"), "model.artifact.path")
    _nonempty_str(artifact.get("format"), "model.artifact.format")
    _nonempty_str(artifact.get("revision"), "model.artifact.revision")
    _hex64(artifact.get("sha256"), "model.artifact.sha256")
    template = _mapping(
        _need(profile, "model.tokenizer_chat_template"),
        "model.tokenizer_chat_template",
    )
    _nonempty_str(template.get("source"), "model.tokenizer_chat_template.source")
    _hex64(
        template.get("sha256"), "model.tokenizer_chat_template.sha256"
    )
    template_path = template.get("path")
    if template_path is not None:
        _abs_path(template_path, "model.tokenizer_chat_template.path")

    runtime = _mapping(_need(profile, "runtime"), "runtime")
    engine = _mapping(_need(profile, "runtime.engine"), "runtime.engine")
    _nonempty_str(engine.get("name"), "runtime.engine.name")
    _nonempty_str(engine.get("version"), "runtime.engine.version")
    # Supplied deployment condition, reported verbatim (SPEC §3.1); never an
    # admission vocabulary. Only a nonempty recorded identity is required.
    _nonempty_str(_need(profile, "runtime.backend"), "runtime.backend")
    _validate_serve(profile)
    _int_at_least(
        _need(profile, "runtime.context_capacity"), 1, "runtime.context_capacity"
    )

    # Hardware, transport and owner qualification records are supplied conditions,
    # not an OS/process attestation contract. Preserve them without launch gates.
    for key in ("hardware", "deployment", "qualification", "environment"):
        if key in profile and not isinstance(profile[key], dict):
            _fail(key, "optional condition metadata must be an object")

    reasoning = _mapping(_need(profile, "reasoning"), "reasoning")
    arm = _nonempty_str(reasoning.get("arm"), "reasoning.arm")
    if arm not in REASONING_ARMS:
        _fail("reasoning.arm", f"must be one of {REASONING_ARMS}")
    controls = reasoning.get("controls")
    if controls is None:
        _fail("reasoning.controls", "required (may be an empty object)")
    if not isinstance(controls, dict):
        _fail("reasoning.controls", "must be a JSON object")
    _scan_reserved_controls(controls, "reasoning.controls")
    if is_text_core(profile):
        require_text_request(controls)

    # Optional operator-declared contrasting controls for the SAME arm's
    # reasoning configuration (from the deployment's retained qualification).
    # When declared, native reasoning admission requires recorded pair
    # evidence that the deployment renders them DIFFERENTLY — control
    # honoring is observed, never inferred from the request echo. Profiles
    # without the declaration keep their historical admission predicates.
    contrast = reasoning.get("controls_contrast")
    if contrast is not None:
        if not isinstance(contrast, dict):
            _fail("reasoning.controls_contrast", "must be a JSON object")
        _scan_reserved_controls(contrast, "reasoning.controls_contrast")
        if is_text_core(profile):
            require_text_request(contrast)
        if contrast == controls:
            _fail("reasoning.controls_contrast",
                  "must differ from reasoning.controls")
        for key in set(contrast) & set(profile["sampling"]):
            if key != "qualification_source":
                _fail(f"reasoning.controls_contrast.{key}",
                      "cannot override a fixed sampler parameter")

    _validate_sampling(profile)
    for key in set(controls) & set(profile["sampling"]):
        if key != "qualification_source":
            _fail(f"reasoning.controls.{key}", "cannot override a fixed sampler parameter")

    context = _mapping(_need(profile, "context"), "context")
    target = _int_at_least(context.get("target"), 1, "context.target")
    capacity = _need(profile, "runtime.context_capacity")
    if target > capacity:
        _fail(
            "context.target",
            f"context target {target} exceeds runtime.context_capacity "
            f"{capacity}",
        )

    _validate_budgets(profile)

    capabilities = profile.get("capabilities")
    if capabilities is not None:
        _mapping(capabilities, "capabilities")
        meter = capabilities.get("context_meter")
        if isinstance(meter, dict):
            if evidence_kind not in ("REAL_MODEL", NATIVE_FIT_QUALIFICATION_KIND):
                _fail("capabilities.context_meter",
                      "a declared generic context meter requires REAL_MODEL or native-fit qualification evidence")
            _validate_meter_declaration(meter, capacity)
    coverage = profile.get("coverage")
    if coverage is not None:
        _mapping(coverage, "coverage")
        if coverage.get("requirement", "partial") not in COVERAGE_REQUIREMENTS:
            _fail("coverage.requirement", f"must be one of {COVERAGE_REQUIREMENTS}")
    if is_text_core(profile):
        if coverage is None or coverage.get("requirement") != "full":
            _fail("coverage.requirement", "Text requires explicit full coverage")
        for key in ("text_history", "streaming"):
            if not isinstance(capabilities, dict) or capabilities.get(key) is not True:
                _fail(f"capabilities.{key}", "Text requires this capability")

        if real:
            _validate_supported_text_profile(profile)


def _validate_supported_text_profile(profile):
    meter = context_meter_declaration(profile)
    if meter is None:
        _fail("capabilities.context_meter", "live Text requires qualified native-meter evidence")
    if profile["capabilities"].get("native_tools") is not False:
        _fail("capabilities.native_tools", "live Text must declare native tools disabled")
    names = [w["name"] for w in meter["witnesses"]]
    if len(set(names)) != len(names):
        _fail("capabilities.context_meter.witnesses", "duplicate witness name")
    prefixes = _mapping(meter.get("text_history_prefixes"), "capabilities.context_meter.text_history_prefixes")
    if set(prefixes) != {"user", "assistant"} or not all(isinstance(value, str) and value.strip()
                                                         for value in prefixes.values()) \
            or prefixes["user"] == prefixes["assistant"]:
        _fail("capabilities.context_meter.text_history_prefixes", "distinct native user and assistant prefixes required")
    reasoning = profile["reasoning"]
    if reasoning["arm"] == "NOT_CONFIGURABLE":
        if reasoning["controls"] or "controls_contrast" in reasoning:
            _fail("reasoning", "nonconfigurable Text cannot force reasoning controls")
    elif not reasoning["controls"] or "controls_contrast" not in reasoning:
        _fail("reasoning", "configurable Text requires native controls and a render contrast")
    deployment = _mapping(profile.get("deployment"), "deployment")
    for name in ("execution_host", "inference_host"):
        _nonempty_str(deployment.get(name), f"deployment.{name}")
    device = _mapping((profile.get("hardware") or {}).get("device"), "hardware.device")
    for name in ("name", "pci_id", "driver_version"):
        _nonempty_str(device.get(name), f"hardware.device.{name}")
    observer = _mapping(deployment.get("observation"), "deployment.observation")
    if not isinstance(observer.get("command"), list) or not observer["command"] or not all(
            isinstance(arg, str) and arg for arg in observer["command"]):
        _fail("deployment.observation.command", "a device-memory observation command is required")


# ---------------------------------------------------------------------------
# Serving-endpoint admission echo (single authority; used by preflight.online
# and by offline report validation of the SAVED observed echo)


#: Exact-echo contract; native llama.cpp uses observed /props below.
ECHO_FIELDS = (
    "artifact_sha256",
    "engine",
    "backend",
    "device",
    "sampling",
    "reasoning",
    "context_capacity",
    "serve_sha256",
)


def sampling_settings(profile: dict) -> dict:
    """Actual sampler parameters; qualification provenance is not an API parameter."""
    validate_profile(profile, core_baseline=True)  # pure projection, not dispatch admission
    return {key: value for key, value in profile["sampling"].items()
            if key != "qualification_source"}


def expected_echo(profile: dict) -> dict:
    """The canonical expected admission echo for ``profile``: exact values
    the serving stack must return. Fields the profile does not carry
    (hardware.device on a SOFTWARE_TEST profile) are omitted."""
    validate_profile(profile, core_baseline=True)  # pure projection, not dispatch admission
    expected: dict = {
        "artifact_sha256": profile["model"]["artifact"]["sha256"],
        "serve_sha256": profile["runtime"]["serve"].get("sha256"),
        "backend": profile["runtime"]["backend"],
        "engine": {
            "name": profile["runtime"]["engine"]["name"],
            "version": profile["runtime"]["engine"]["version"],
        },
        "sampling": sampling_settings(profile),
        "reasoning": {
            "arm": profile["reasoning"]["arm"],
            "controls": profile["reasoning"]["controls"],
        },
        "context_capacity": profile["runtime"]["context_capacity"],
    }
    if is_text_core(profile):
        expected["capabilities"] = {
            key: profile["capabilities"][key] for key in ("text_history", "streaming")
        }
    device = (profile.get("hardware") or {}).get("device")
    if device:
        expected["device"] = {
            "name": device["name"],
            "pci_id": device["pci_id"],
            "driver_version": device["driver_version"],
        }
    return expected


ADMISSION_VERSION = "scientific-protocol/1"
ATTEMPT_ACCOUNTING = "generation-dispatch/1"


def scientific_configuration(profile: dict) -> dict:
    """Conditions which must remain compatible within one scientific sample.

    Full supplied profiles are retained separately. Paths, server incarnations,
    OS/build versions and transport binaries are not scientific identities.
    The GPU backend is a supplied deployment condition per
    SPEC §3.2 (recorded verbatim, e.g. CUDA/HIP/Vulkan/CPU/Metal) — it is
    recorded in the profile, bound into every attempt's
    profile-revision digest and reported in the conditions annex, but it is
    not one of §3.3's material scientific identities (artifact, template,
    reasoning, samplers, context, interfaces, budgets).
    """
    artifact = profile["model"]["artifact"]
    budgets = profile["budgets"]
    return {
        "framework": profile["framework"], "evidence_kind": profile["evidence_kind"],
        "model_key": profile["model"]["model_key"],
        "artifact": {key: artifact.get(key) for key in ("sha256", "format", "revision", "quantization")},
        "template_sha256": profile["model"]["tokenizer_chat_template"]["sha256"],
        "engine": profile["runtime"]["engine"]["name"],
        "model_id": profile["runtime"]["serve"]["model_id"],
        "context_capacity": profile["runtime"]["context_capacity"],
        "context": profile["context"], "reasoning": profile["reasoning"],
        "sampling": sampling_settings(profile),
        "coverage": {"requirement": coverage_requirement(profile)},
        "budgets": {key: budgets[key] for key in ("max_tokens", "timeout_seconds", "by_category") if key in budgets},
        "capabilities": profile.get("capabilities", {}),
    }


def compatible_profiles(left: dict, right: dict) -> bool:
    return scientific_configuration(left) == scientific_configuration(right)


def recorded_profile(config: dict, conditions: dict) -> dict:
    """Check attribution against the actual, hash-bound attempt conditions."""
    profile = conditions.get("profile", config["profile"])
    if (conditions.get("profile_revision") != digest(profile)
            or not compatible_profiles(profile, config["profile"])):
        raise CheckError("evidence.profile_revision: incompatible or changed attempt conditions")
    if is_text_core(profile):
        if (conditions.get("profile_revision") != config.get("profile_revision")
                or digest(config["profile"]) != config.get("profile_revision")
                or any(profile.get(key) != config["profile"].get(key)
                       for key in ("campaign_id", "campaign_root", "profile_id"))):
            raise CheckError("evidence.profile_revision: changed Text profile or campaign binding")
    if is_core_real_baseline(profile):
        section_name = config.get('section', 'baseline')
        admission = conditions['preflight']
        receipt = admission.get(core_activation_key(section_name)) or {}
        ordinary = ordinary_core_run(config)
        if is_live_text(profile) and section_name == 'baseline' and receipt.get("sha256") != config["core_baseline_activation"]["sha256"]:
            raise CheckError("evidence.authorization: changed Text qualification grant")
        if is_prospective_core(profile) or (is_live_text(profile) and section_name != 'baseline'):
            current = receipt.get("grant") or {}
            if ordinary:
                original = config["execution_provenance"]["campaign_record"]["core_authorization"]
                scoped = current.get("core_authorization") or {}
                pin_keys = ("implementation", "fixture_sha256") + (
                    ("text_contract", "methodology") if is_live_text(profile) else ())
                same_pins = all(scoped.get(key) == original.get(key) for key in pin_keys)
            else:
                original = config["core_baseline_activation"]["grant"]
                same_pins = all(current.get(key) == original[key]
                                for key in ("implementation", "campaign_record_sha256"))
            if conditions["profile_revision"] != config["profile_revision"] or not same_pins:
                raise CheckError("evidence.authorization: changed prospective Core implementation or profile binding")
        if ordinary_core_receipt(receipt) != ordinary or (
                ordinary and any(profile[key] != config['profile'][key]
                                 for key in ('campaign_id', 'campaign_root', 'profile_id'))):
            raise CheckError("evidence.authorization: changed Core campaign or authorization route")
    return profile


def _generic_meter_defects(profile: dict, echo: object) -> list[str]:
    """Generic qualified-meter route checks on the OBSERVED (or saved) echo.

    Template-agnostic by contract: no reasoning markup is forced (model-native
    reasoning representation is the qualification's business — the historical
    llama.cpp ``<think>`` suffix checks stay untouched on their own route).
    Verified here: the live adapter echo's retained NATIVE template identity,
    the NATIVE context geometry, the probe echo identity, real token IDs,
    render/tokenize determinism, and the LIVE REPLAY of every retained
    qualification witness — each original witness request re-serialized
    through the live meter must reproduce the count that the offline
    verification bound to that request's original native response. The same
    predicate runs at admission and offline finalization over the saved echo."""
    defects = []

    def check(name, ok):
        if not ok:
            defects.append("serve.meter." + name)

    if not isinstance(echo, dict):
        return ["serve.meter.body"]
    configuration = echo.get("configuration")
    probe = echo.get("meter_probe")
    if not isinstance(configuration, dict) or not isinstance(probe, dict):
        return ["serve.meter.observations.missing"]
    direct = native_configuration(profile)
    native_props = configuration if direct else configuration.get("native_props")
    settings = (native_props or {}).get("default_generation_settings") if \
        isinstance(native_props, dict) else None
    check("template.identity", isinstance(native_props, dict)
          and isinstance(native_props.get("chat_template"), str)
          and hashlib.sha256(native_props["chat_template"].encode()).hexdigest() ==
          profile["model"]["tokenizer_chat_template"]["sha256"])
    check("context.geometry", isinstance(settings, dict)
          and type(settings.get("n_ctx")) is int
          and settings["n_ctx"] == profile["runtime"]["context_capacity"])
    expected_request = {"messages": [{"role": "user",
                                      "content": "WELP preflight template rendering only."}],
                        **profile["reasoning"]["controls"]}
    prompt_required = meter_contract(profile) != TOKEN_METER_CONTRACT
    rendered = probe.get("render_response")
    prompt = rendered.get("prompt") if isinstance(rendered, dict) else None
    tokens = meter_observation_ids(profile, probe)
    check("render.echo", probe.get("request") == expected_request
          and (not prompt_required or (isinstance(prompt, str) and bool(prompt))))
    check("tokenize", bool(tokens))
    if direct:
        model_path = native_props.get("model_path")
        artifact_path = profile["model"]["artifact"]["path"]
        if model_path == artifact_path:
            path_ok = True
        elif isinstance(model_path, str) and model_path.startswith("/"):
            path_ok = False
        else:
            identity_doc, id_defects = _deployment_identity_doc(profile)
            path_ok = (identity_doc is not None and not id_defects
                       and model_path == identity_doc["reported_model_path"])
        check("model.identity", native_props.get("model_alias") == profile["runtime"]["serve"]["model_id"]
              and path_ok)
        build = native_props.get("build_info")
        check("build", isinstance(build, str) and bool(build.strip()))
        params = settings.get("params") if isinstance(settings, dict) else None
        for key, want in sampling_settings(profile).items():
            check("sampling." + key, isinstance(params, dict) and _native_sampler_matches(params.get(key), want))
        if profile["reasoning"]["controls"] and not is_live_text(profile):
            controls = profile["reasoning"].get("controls_contrast")
            alternate = echo.get("contrast_probe") or {}
            response = alternate.get("render_response")
            alternate_tokens = meter_observation_ids(profile, alternate)
            contrast_differs = (isinstance(response, dict) and response.get("prompt") != prompt
                                if prompt_required else alternate_tokens != tokens)
            check("reasoning", controls is not None
                  and alternate.get("render_request") == {**expected_request, **controls}
                  and bool(alternate_tokens)
                  and contrast_differs)
    repeat = {key: probe.get("repeat_" + key)
              for key in ("render_response", "tokenize_request", "tokenize_response")}
    repeated = repeat["render_response"]
    repeat_prompt = repeated.get("prompt") if isinstance(repeated, dict) else None
    check("determinism", bool(tokens)
          and (not prompt_required or repeat_prompt == prompt)
          and meter_observation_ids(profile, repeat) == tokens)
    witnesses = (context_meter_declaration(profile) or {}).get("witnesses") or []
    replay = probe.get("witness_replay")
    check("witness.replay", isinstance(replay, list) and len(replay) == len(witnesses))
    if isinstance(replay, list):
        declared = {w.get("name"): w for w in witnesses if isinstance(w, dict)}
        seen = set()
        for row in replay:
            if not isinstance(row, dict):
                check("witness.replay.row", False)
                continue
            name = row.get("name") if isinstance(row.get("name"), str) else None
            seen.add(name)
            witness = declared.get(name)
            row_rendered = row.get("render_response")
            row_prompt = row_rendered.get("prompt") if isinstance(row_rendered, dict) else None
            row_tokens = meter_observation_ids(profile, row)
            check(f"witness.replay.{name}", witness is not None
                  and row.get("request_sha256") == (witness.get("request") or {}).get("sha256")
                  and (not prompt_required or (isinstance(row_prompt, str) and bool(row_prompt)))
                  and bool(row_tokens)
                  and len(row_tokens) == row.get("live_tokens") == witness.get("meter_tokens"))
        check("witness.replay.names", seen == set(declared))
    return defects


def text_history_probe(profile):
    # Unique text markers; the actual native render must retain each role.
    return {"messages": [
        {"role": "user", "content": "WELP history probe first user."},
        {"role": "assistant", "content": "WELP history probe actual assistant."},
        {"role": "user", "content": "WELP history probe final user."},
    ], **profile["reasoning"]["controls"]}


def _authentic_text_protocol_defects(profile, echo):
    config = echo.get("configuration") or {}
    direct = native_configuration(profile)
    props = config if direct else config.get("native_props") or {}
    history = echo.get("text_history") or {}
    probe = text_history_probe(profile)
    prompt = (history.get("response") or {}).get("prompt")
    tokens = meter_observation_ids(profile, history, response_key="response")
    defects = []
    if not direct and (not isinstance(props, dict)
                       or props.get("build_info") != profile["runtime"]["engine"]["version"]
                       or props.get("model_alias") != profile["runtime"]["serve"]["model_id"]):
        defects.append("serve.text.native_identity")
    prefixes = context_meter_declaration(profile)["text_history_prefixes"]
    fragments = [prefixes[m["role"]] + m["content"] for m in probe["messages"]]
    cursor = 0
    if not isinstance(prompt, str):
        return defects + ["serve.text.native_history"]
    for fragment, message in zip(fragments, probe["messages"]):
        at = prompt.find(fragment, cursor)
        if at < 0 or prompt.count(message["content"]) != 1:
            return defects + ["serve.text.native_history"]
        cursor = at + len(fragment)
    if history.get("request") != probe or not tokens:
        defects.append("serve.text.native_history")
    contrast = profile["reasoning"].get("controls_contrast")
    if contrast is not None:
        alternate = (history.get("contrast_response") or {}).get("prompt")
        if (history.get("contrast_request") != {**probe, **contrast}
                or not isinstance(alternate, str) or not alternate or alternate == prompt):
            defects.append("serve.text.native_reasoning")
    elif "contrast_request" in history or "contrast_response" in history:
        defects.append("serve.text.native_reasoning")
    return defects


def _native_sampler_matches(got, want):
    if type(want) is int:
        return type(got) is int and got == want
    return type(got) in (int, float) and type(want) in (int, float) and math.isclose(got, want, rel_tol=0, abs_tol=1e-7)


def protocol_defects(profile: dict, echo: object) -> list[str]:
    """Scientific endpoint checks only; never claim independent GPU attestation."""
    if not isinstance(echo, dict) or echo.get("admission_version") != ADMISSION_VERSION:
        return ["serve.protocol.observation"]
    native = is_native_llama_cpp(profile)
    if context_meter_declaration(profile) is not None:
        # Declared generic qualified meter: this route applies to ANY engine
        # (llama.cpp included when the operator declares a meter) and checks
        # model-native reasoning representation — no forced markup.
        defects = _generic_meter_defects(profile, echo)
        if not native_configuration(profile):
            observed = echo.get("configuration")
            expected = expected_echo(profile)
            keys = ("artifact_sha256", "sampling", "reasoning", "context_capacity")
            if is_text_core(profile) and not is_live_text(profile):
                keys += ("capabilities",)
            defects = ["serve.echo." + key for key in keys
                       if not isinstance(observed, dict) or observed.get(key) != expected[key]] + defects
        if is_live_text(profile):
            defects.extend(_authentic_text_protocol_defects(profile, echo))
        return defects
    if not native:
        observed = echo.get("configuration")
        expected = expected_echo(profile)
        keys = ("artifact_sha256", "sampling", "reasoning", "context_capacity")
        if is_text_core(profile):
            keys += ("capabilities",)
        return ["serve.echo." + key for key in keys
                if not isinstance(observed, dict) or observed.get(key) != expected[key]]
    props, probe = echo.get("props"), echo.get("template_probe")
    if not isinstance(props, dict) or not isinstance(probe, dict):
        return ["serve.native.observations.missing"]
    defects = []
    def check(name, ok):
        if not ok:
            defects.append("serve.native." + name)
    serve = profile["runtime"]["serve"]
    model_id = serve["model_id"]
    check("model.identity", model_id in (props.get("model_alias"), props.get("model_path")))
    template = props.get("chat_template")
    check("template.identity", isinstance(template, str) and
          hashlib.sha256(template.encode()).hexdigest() == profile["model"]["tokenizer_chat_template"]["sha256"])
    settings = props.get("default_generation_settings") or {}
    check("context", settings.get("n_ctx") == profile["runtime"]["context_capacity"])
    params = settings.get("params") or {}
    for key, want in sampling_settings(profile).items():
        check("sampling." + key, _native_sampler_matches(params.get(key), want))
    expected_probe = {"messages": [{"role": "user", "content": "WELP preflight template rendering only."}],
                      **profile["reasoning"]["controls"]}
    prompt = (probe.get("response") or {}).get("prompt")
    arm = profile["reasoning"]["arm"]
    contrast = profile["reasoning"].get("controls_contrast")
    if contrast is not None:
        # Prospective model-agnostic gate: the DECLARED contrast controls
        # must render DIFFERENTLY (recorded pair evidence) — an ignoring
        # server fails closed. No markup suffix or controls vocabulary is
        # assumed; the retained template sha still binds the render above.
        pair = echo.get("contrast_probe") or {}
        contrast_prompt = (pair.get("response") or {}).get("prompt")
        expected_contrast = {"messages": [{"role": "user", "content": "WELP preflight template rendering only."}],
                             **contrast}
        check("reasoning", probe.get("request") == expected_probe
              and isinstance(prompt, str) and bool(prompt)
              and pair.get("request") == expected_contrast
              and isinstance(contrast_prompt, str) and bool(contrast_prompt)
              and prompt != contrast_prompt)
    else:
        suffix = "<think>\n" if arm == "ON" else "<think>\n\n</think>\n\n"
        check("reasoning", probe.get("request") == expected_probe and isinstance(prompt, str)
              and (arm not in ("ON", "OFF") or prompt.endswith(suffix)))
    tokens = (echo.get("tokenizer_probe") or {}).get("tokens")
    check("tokenizer", isinstance(tokens, list) and bool(tokens)
          and all(type(token) is int for token in tokens))
    return defects

def _native_llama_defects(profile: dict, echo: object) -> list[str]:
    """Validate saved native /props, template rendering and local process facts.

    These are separately attributed observations, not a fabricated server echo.
    The same predicate runs at admission and offline finalization.
    """
    defects = []

    def check(name, ok):
        if not ok:
            defects.append("serve.native." + name)

    if not isinstance(echo, dict):
        return ["serve.native.body"]
    props = echo.get("props")
    proc = echo.get("process")
    probe = echo.get("template_probe")
    if not all(isinstance(x, dict) for x in (props, proc, probe)):
        return ["serve.native.observations.missing"]
    engine = profile["runtime"]["engine"]
    serve = profile["runtime"]["serve"]
    check("engine.identity", bool(engine.get("path")) and
          bool(re.fullmatch(r"[0-9a-f]{64}", str(engine.get("sha256", "")))) and
          proc.get("executable") == engine.get("path") and
          proc.get("executable_sha256") == engine.get("sha256") and
          props.get("build_info") == engine["version"])
    check("process.pid", proc.get("pid") == serve.get("pid") and serve.get("pid") is not None)
    try:
        argv = shlex.split(serve["command"])
    except ValueError:
        argv = []
    check("process.command", bool(argv) and proc.get("argv") == argv and
          argv[0] == engine.get("path"))
    model_path = (profile["deployment"]["model_path"] if "deployment" in profile
                  else profile["model"]["artifact"]["path"])
    check("model.path", props.get("model_path") == model_path and
          (serve["model_id"] == model_path or (
              "deployment" in profile and serve["model_id"] == props.get("model_alias"))))
    template = props.get("chat_template")
    check("template.identity", isinstance(template, str) and
          hashlib.sha256(template.encode()).hexdigest() ==
          profile["model"]["tokenizer_chat_template"]["sha256"])
    settings = props.get("default_generation_settings") or {}
    check("context", isinstance(settings, dict) and
          type(settings.get("n_ctx")) is int and
          settings["n_ctx"] == profile["runtime"]["context_capacity"] and
          props.get("total_slots") == 1)
    params = settings.get("params", {}) if isinstance(settings, dict) else {}
    for key, want in sampling_settings(profile).items():
        got = params.get(key) if isinstance(params, dict) else None
        # llama.cpp serializes float32 sampler values; seed/integer identity is exact.
        ok = (type(got) is int and got == want) if type(want) is int else (
            type(got) in (float, int) and type(want) in (float, int) and
            math.isclose(got, want, rel_tol=0, abs_tol=1e-7))
        check("sampling." + key, ok)
    arm = profile["reasoning"]["arm"]
    rendered = probe.get("response", {})
    prompt = rendered.get("prompt") if isinstance(rendered, dict) else None
    contrast = profile["reasoning"].get("controls_contrast")
    if contrast is not None:
        # Same prospective model-agnostic gate as live admission: the saved
        # echo must carry the recorded declared/contrast render pair with
        # DISTINCT prompts. Profiles without a declared contrast keep the
        # historical predicate below (archived replay unchanged).
        expected_probe = {"messages": [{"role": "user",
                                        "content": "WELP preflight template rendering only."}],
                          **profile["reasoning"]["controls"]}
        expected_contrast = {"messages": [{"role": "user",
                                           "content": "WELP preflight template rendering only."}],
                             **contrast}
        pair = echo.get("contrast_probe") or {}
        contrast_prompt = (pair.get("response") or {}).get("prompt")
        reasoning_ok = (arm in ("ON", "OFF") and
                        probe.get("request") == expected_probe and
                        isinstance(prompt, str) and bool(prompt) and
                        pair.get("request") == expected_contrast and
                        isinstance(contrast_prompt, str) and bool(contrast_prompt) and
                        prompt != contrast_prompt)
    else:
        controls = {"chat_template_kwargs": {"enable_thinking": arm == "ON"}}
        expected_probe = {"messages": [{"role": "user",
                                        "content": "WELP preflight template rendering only."}],
                          **controls}
        suffix = "<think>\n" if arm == "ON" else "<think>\n\n</think>\n\n"
        reasoning_ok = (arm in ("ON", "OFF") and
                        profile["reasoning"]["controls"] == controls and
                        probe.get("request") == expected_probe and isinstance(prompt, str) and
                        prompt.endswith(suffix))
    check("reasoning", reasoning_ok and "--jinja" in argv and
          any(argv[i:i+2] == ["--reasoning", arm.lower()] for i in range(len(argv))))
    port = (profile["deployment"].get("remote_serve_port")
            if "deployment" in profile else urlsplit(serve["endpoint"]).port)
    listeners = proc.get("listeners", [])
    check("endpoint.owner", isinstance(listeners, list) and any(
        isinstance(row, dict) and row.get("local_address") ==
        f"0100007F:{port:04X}" and row.get("state") == "0A"
        for row in listeners) if port is not None else False)
    libraries = proc.get("backend_libraries", [])
    if "deployment" in profile:
        check("remote", not remote_observation_defects(profile, echo.get("deployment"), full=True))
        check("remote.process", proc == ((echo.get("deployment") or {}).get("remote") or {}).get("process"))
        remote_props = ((echo.get("deployment") or {}).get("remote") or {}).get("props", {})
        check("remote.props", all(props.get(k) == remote_props.get(k) for k in (
            "build_info", "model_path", "model_alias", "chat_template", "total_slots",
            "default_generation_settings")))
    else:
        check("backend", profile["runtime"]["backend"] == "HIP" and
              isinstance(libraries, list) and any(
                  isinstance(p, str) and Path(p).parent == Path(engine.get("path", "")).parent and
                  Path(p).name.startswith("libggml-hip.so") for p in libraries))
    return defects


def remote_observation_defects(profile: dict, observation: object, *, full=False) -> list[str]:
    """Shared live/offline remote attribution and safety predicates, not approvals."""
    if not isinstance(observation, dict):
        return ["deployment.observation.missing"]
    defects = []

    def check(name, ok):
        if not ok:
            defects.append("deployment." + name)

    d = profile["deployment"]
    remote = observation.get("remote") or {}
    if (not isinstance(remote, dict) or not isinstance(observation.get("tunnel"), dict) or
            not isinstance(remote.get("process"), dict) or not isinstance(remote.get("model"), dict) or
            not isinstance(remote.get("host"), dict) or any(
                not isinstance(remote.get(key), list) or
                any(not isinstance(row, dict) for row in remote[key])
                for key in ("devices", "compute_processes", "kernel"))):
        return ["deployment.observation.schema"]
    proc = remote.get("process") or {}
    tunnel = observation.get("tunnel") or {}
    check("hosts", observation.get("execution_host") == d["execution_host"] and
          remote.get("hostname") == d["inference_host"] and
          remote.get("boot_id_sha256") == d["boot_id_sha256"] and
          remote.get("uid") == d["remote_uid"])
    start, end = (observation.get(k) for k in ("requested_at", "received_at"))
    measured = remote.get("observed_at")
    check("freshness", all(_is_num(x) and math.isfinite(x) for x in (start, end, measured)) and
          0 <= end - start <= 120 and start - 5 <= measured <= end + 5)
    nonce = observation.get("nonce")
    check("collector", observation.get("collector") == "authenticated-ssh/1" and
          isinstance(nonce, str) and len(nonce) == 48 and remote.get("nonce") == nonce)
    expected_argv = None
    try:
        expected_argv = forward_argv(profile)
    except CheckError:
        pass
    check("tunnel.identity", tunnel.get("pid") == d["tunnel"]["pid"] and
          tunnel.get("start_ticks") == d["tunnel"]["start_ticks"] and
          tunnel.get("uid") == 1000 and tunnel.get("executable") == "/usr/bin/ssh" and
          tunnel.get("executable_sha256") == d["ssh_sha256"] and
          expected_argv is not None and tunnel.get("argv") == expected_argv)
    engine, serve = profile["runtime"]["engine"], profile["runtime"]["serve"]
    local_port = urlsplit(serve["endpoint"]).port
    remote_port = d.get("remote_serve_port")
    check("tunnel.listener", local_port is not None and any(
          row.get("local_address") == f"0100007F:{local_port:04X}" and
          row.get("state") == "0A" for row in tunnel.get("listeners", []) if isinstance(row, dict)))
    check("server.identity", proc.get("pid") == serve["pid"] and
          proc.get("start_ticks") == d["server_start_ticks"] and
          proc.get("uid") == d["remote_uid"] and proc.get("executable") == engine["path"] and
          proc.get("executable_sha256") == engine["sha256"] and
          proc.get("argv") == shlex.split(serve["command"]))
    check("server.listener", isinstance(remote_port, int) and not isinstance(remote_port, bool) and
          any(row.get("local_address") == f"0100007F:{remote_port:04X}" and
              row.get("state") == "0A" for row in proc.get("listeners", []) if isinstance(row, dict)))
    libs = proc.get("library_sha256", {})
    check("libraries", isinstance(libs, dict) and bool(libs) and
          any(Path(p).name == "libggml-cuda.so.0.27.0" for p in libs) and
          any(Path(p).name == "libllama-server-impl.so" for p in libs) and
          all(Path(p).parent == Path(engine["path"]).parent and
              d["library_sha256"].get(p) == sha for p, sha in libs.items()) and
          all(not Path(p).name.startswith("libggml") or Path(p).name.endswith(".0.27.0")
              for p in libs) and
          sorted(libs) == sorted(proc.get("backend_libraries", [])))
    model = remote.get("model") or {}
    check("model.identity", model.get("path") == d["model_path"] and model.get("mapped") is True and
          model.get("stat") == d["model_stat"] and
          (not full or model.get("sha256") == profile["model"]["artifact"]["sha256"]))
    pci = profile["hardware"]["device"]["pci_id"]
    devices = remote.get("devices", [])
    gpu = next((x for x in devices if x.get("pci_id") == pci), {}) if isinstance(devices, list) else {}
    check("gpu.identity", gpu.get("name") == profile["hardware"]["device"]["name"] and
          gpu.get("driver_version") == profile["hardware"]["device"]["driver_version"] and
          pci == "0000:0a:00.0" and proc.get("cuda_visible_device_pci") == pci and
          proc.get("ptx_jit_disabled") is True)
    check("gpu.safety", gpu.get("power_limit_w") == 200 and gpu.get("enforced_power_limit_w") == 200 and
          _is_num(gpu.get("temperature_c")) and gpu["temperature_c"] < 80 and
          _is_int(gpu.get("vram_free_bytes")) and gpu["vram_free_bytes"] > 256 << 20)
    compute = remote.get("compute_processes")
    check("gpu.owner", isinstance(compute, list) and
          any(x.get("pid") == serve["pid"] and x.get("pci_id") == pci for x in compute) and
          all((x.get("pci_id") != pci or x.get("pid") == serve["pid"]) and
              (x.get("pid") != serve["pid"] or x.get("pci_id") == pci) for x in compute))
    host = remote.get("host") or {}
    check("host.memory", _is_int(host.get("mem_available_bytes")) and
          host["mem_available_bytes"] >= 2 << 30)
    kernel = remote.get("kernel")
    check("kernel", isinstance(kernel, list) and not any(
          re.search(r"NV_ERR|NVRM.*Xid|GPU.*reset|fallen off|out of memory|oom.kill|page allocation failure",
                    str(x.get("message", "")), re.I) for x in kernel))
    return defects



def echo_defects(profile: dict, echo: object) -> list[str]:
    """Named defects in an OBSERVED echo versus the profile. Extra unknown
    keys in the echo body are tolerated (only the eight identity fields are
    compared); compared sub-objects must match exactly. Defect names look
    like ``serve.echo.<field>.missing`` / ``serve.echo.<field>.mismatch``.
    Empty list == valid echo."""
    if isinstance(echo, dict) and echo.get("admission_version") == ADMISSION_VERSION:
        return protocol_defects(profile, echo)
    if (is_native_llama_cpp(profile) and
            profile["runtime"]["serve"]["echo_path"] == "/props"):
        return _native_llama_defects(profile, echo)
    expected = expected_echo(profile)
    if not isinstance(echo, dict):
        return ["serve.echo.body.not_object"]
    defects: list[str] = []
    for field in (*ECHO_FIELDS, *(("capabilities",) if is_text_core(profile) else ())):
        if field not in expected:
            continue
        want = expected[field]
        if field not in echo:
            defects.append(f"serve.echo.{field}.missing")
            continue
        got = echo[field]
        if field == "context_capacity":
            ok = isinstance(got, int) and not isinstance(got, bool) and got == want
        elif isinstance(want, dict):
            ok = isinstance(got, dict) and got == want
        else:
            ok = isinstance(got, str) and got == want
        if not ok:
            defects.append(f"serve.echo.{field}.mismatch")
    return defects


def validate_echo(profile: dict, echo: object) -> None:
    """Fail-closed echo validation against ``profile``.

    Two consumers, one authority: (1) preflight.online on the genuinely
    observed HTTP echo before anything is admitted; (2) offline report
    validation re-checking the SAVED admission echo (conditions.preflight /
    admission['echo']) against the pinned profile — no endpoint contact.
    Raises CheckError naming every defect; returns None when the echo
    matches exactly."""
    defects = echo_defects(profile, echo)
    if defects:
        raise CheckError(
            "admission echo invalid: " + ", ".join(defects), field=defects[0]
        )


# ---------------------------------------------------------------------------
# Facet → outcome derivation (SPEC §5.1; derived ONCE, here)


def _check_facet(value: Any, vocab: tuple[str, ...], field: str) -> str:
    if not isinstance(value, str) or value not in vocab:
        _fail(field, f"must be one of {vocab}")
    return value


def derive_outcome(execution: str, completion: str, scoring: str, limits: str) -> dict:
    """Derive the single primary outcome from the four recorded facets.

    Enforcement rules (fail-closed, CheckError on violation):
      * facets must use the exact §5.1 vocabularies;
      * limits=HOST forces execution=INVALID (host exhaustion is never a
        model measurement) — a contradictory pair is rejected;
      * execution=NOT_RUN requires the inert completion/scoring/limits
        values (NOT_APPLICABLE/NOT_APPLICABLE/NONE).

    Derivation: INVALID→INVALID/EXECUTION_FAILURE; NOT_RUN→NOT_RUN/NOT_RUN;
    VALID + COMPLETE + SCORED_FAIL→FAIL requires a complete substantive
    answer validly judged incorrect. Incomplete answers cannot carry
    SCORED_PASS/SCORED_FAIL. Budget/ceiling exhaustion with an incomplete
    answer is NOT_EVALUABLE; a complete subjective unjudged answer is
    RUBRIC_INDETERMINATE; an empty answer is UNSCORABLE_ANSWER.
    reason=None.
    """
    execution = _check_facet(execution, EXECUTION_FACETS, "execution")
    completion = _check_facet(completion, COMPLETION_FACETS, "completion")
    scoring = _check_facet(scoring, SCORING_FACETS, "scoring")
    limits = _check_facet(limits, LIMITS_FACETS, "limits")

    if limits == "HOST" and execution != "INVALID":
        _fail(
            "execution",
            "limits=HOST forces execution=INVALID; recorded facets "
            f"contradict ({execution=})",
        )
    if execution == "NOT_RUN" and (
        completion != "NOT_APPLICABLE" or scoring != "NOT_APPLICABLE" or limits != "NONE"
    ):
        _fail(
            "execution",
            "NOT_RUN requires inert facets "
            "(completion=NOT_APPLICABLE, scoring=NOT_APPLICABLE, limits=NONE)",
        )

    result = {
        "execution": execution,
        "completion": completion,
        "scoring": scoring,
        "limits": limits,
    }

    if execution == "INVALID":
        result["outcome"] = "INVALID"
        result["reason"] = "EXECUTION_FAILURE"
        return result
    if execution == "NOT_RUN":
        result["outcome"] = "NOT_RUN"
        result["reason"] = "NOT_RUN"
        return result

    # execution == VALID
    if limits == "CEILING":
        if completion == "INCOMPLETE" and scoring == "NOT_SCOREABLE":
            result["outcome"] = "NOT_EVALUABLE"
            result["reason"] = "CEILING_EXHAUSTED"
            return result
        _fail("limits", "CEILING requires completion=INCOMPLETE, scoring=NOT_SCOREABLE")
    if completion == "COMPLETE" and scoring in ("SCORED_PASS", "SCORED_FAIL"):
        result["outcome"] = "PASS" if scoring == "SCORED_PASS" else "FAIL"
        result["reason"] = None
        return result
    if completion == "INCOMPLETE" and scoring in ("SCORED_PASS", "SCORED_FAIL"):
        _fail("facets", "incomplete task cannot carry a completed correctness judgment")
    if completion == "INCOMPLETE" and scoring == "NOT_SCOREABLE":
        if limits == "BUDGET":
            result["outcome"] = "NOT_EVALUABLE"
            result["reason"] = "BUDGET_LIMITED"
        elif limits == "NONE":
            result["outcome"] = "NOT_EVALUABLE"
            result["reason"] = "UNSCORABLE_ANSWER"
        else:  # limits == "HOST" handled above
            result["outcome"] = "NOT_EVALUABLE"
            result["reason"] = "UNSCORABLE_ANSWER"
        return result
    if completion == "COMPLETE" and scoring == "NOT_SCOREABLE":
        result["outcome"] = "NOT_EVALUABLE"
        result["reason"] = "RUBRIC_INDETERMINATE"
        return result
    _fail(
        "facets",
        f"unsupported facet combination for the M1 methodology: "
        f"execution={execution}, completion={completion}, scoring={scoring}, "
        f"limits={limits}",
    )


# ---------------------------------------------------------------------------
# Attempt resolution / unit / section state


def _row_outcome(row: dict) -> str | None:
    outcome = row.get("outcome")
    if outcome is None:
        score = row.get("score")
        if isinstance(score, dict):
            outcome = score.get("outcome")
    return outcome if isinstance(outcome, str) else None


def resolved_attempt(attempts: list[dict]) -> dict | None:
    """Fixed precedence: the LAST finalized attempt whose outcome is a VALID
    execution (PASS/FAIL/NOT_EVALUABLE — a legitimate negative is never
    rerun); otherwise the LAST finalized INVALID attempt; otherwise None.
    Rows with finalized=False (in-flight interruptions) are ignored — they
    are provenance, never resolution input."""
    last_valid: dict | None = None
    last_invalid: dict | None = None
    for row in attempts:
        if not isinstance(row, dict) or row.get("finalized") is not True:
            continue
        outcome = _row_outcome(row)
        if outcome in VALID_OUTCOMES:
            last_valid = row
        elif outcome == "INVALID":
            last_invalid = row
    return last_valid if last_valid is not None else last_invalid


def unit_pending(attempts: list[dict]) -> bool:
    """True while the unit still owes execution: no finalized VALID attempt
    and fewer than MAX_ATTEMPTS finalized INVALID attempts. In-flight
    (non-finalized) rows are ignored for the count — an interrupted in-flight
    attempt may be retried without charging the invalid-attempt bound; all
    attempts remain recorded."""
    if not isinstance(attempts, list):
        _fail("attempts", "must be a list of attempt rows")
    valid = False
    invalid = 0
    for row in attempts:
        if not isinstance(row, dict) or row.get("finalized") is not True:
            continue
        outcome = _row_outcome(row)
        if outcome in VALID_OUTCOMES:
            valid = True
        elif outcome == "INVALID":
            invalid += 1
    return not valid and invalid < MAX_ATTEMPTS


def safety_stopped(units: dict[str, list[dict]]) -> bool:
    """A durable fatal observation stops recovery even if its marker was not written."""
    return any(row.get("fatal_device_condition") or
               (row.get("finalized") and row.get("limits") == "HOST")
               for rows in units.values() for row in rows)


def section_state(units: dict[str, list[dict]], interrupted: bool = False, blocked: bool = False) -> str:
    """Exactly one terminal state for a section (SPEC §5.2).

    Fatal safety stops are INTERRUPTED; failed environmental admission is
    BLOCKED; otherwise pending work is INTERRUPTED and exhausted invalid
    attempts yield COMPLETED_PARTIAL. Without gaps, COMPLETED applies to any
    mix of PASS/FAIL/NOT_EVALUABLE. M1 assigns no model classification.
    """
    if not isinstance(units, dict):
        _fail("units", "must be a mapping of unit id -> attempt list")
    if interrupted:
        return "INTERRUPTED"
    if blocked:
        return "BLOCKED"
    gaps = False
    for unit_id, attempts in units.items():
        if unit_pending(attempts):
            return "INTERRUPTED"
        resolved = resolved_attempt(attempts)
        if resolved is None:
            gaps = True
            continue
        outcome = _row_outcome(resolved)
        if outcome in ("INVALID", "NOT_RUN"):
            gaps = True
    if gaps:
        return "COMPLETED_PARTIAL"
    return "COMPLETED"


# ---------------------------------------------------------------------------
# Evidence completeness (the shared predicate)


REQUIRED_EVIDENCE_FILES = (
    "request.json",
    "response.raw",
    "conditions.json",
    "score.json",
    "attempt.json",
)
#: files covered by attempt.json.files (attempt.json itself is the commit
#: record, not a member of its own map)
HASHED_EVIDENCE_FILES = (
    "request.json",
    "response.raw",
    "conditions.json",
    "score.json",
)


def evidence_complete(attempt_dir: Path) -> bool:
    """Predicate: is ``attempt_dir`` a finalized, fully intact attempt?

    Verifies: all five required files exist and parse; attempt.json has
    finalized=true, unit_id, attempt_id, profile_revision (64-hex) and a
    ``files`` map covering EXACTLY the four hashed evidence files with
    matching streamed SHA-256s; attempt_id equals the directory name;
    conditions.json is an object carrying profile_revision (equal to the
    attempt's), request_limits (object), evidence_kind (known kind) and
    preflight.echo (object — its CONTENT is validated offline by
    preflight-side policy.validate_echo against the pinned profile);
    score.json carries the four facets plus an outcome that derive_outcome
    re-derives identically, and binds the same
    unit_id/attempt_id/profile_revision. Returns False (never raises) on
    any defect, including missing/malformed score facets or conditions
    structure."""
    d = Path(attempt_dir)
    if d.is_symlink() or not d.is_dir():
        return False
    for name in REQUIRED_EVIDENCE_FILES:
        if (d / name).is_symlink() or not (d / name).is_file():
            return False
    try:
        attempt = json.loads((d / "attempt.json").read_text(encoding="utf-8"))
        request = json.loads((d / "request.json").read_text(encoding="utf-8"))
        conditions = json.loads((d / "conditions.json").read_text(encoding="utf-8"))
        score = json.loads((d / "score.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return False
    if not isinstance(attempt, dict) or not isinstance(score, dict):
        return False
    if not isinstance(request, (dict, list)):
        return False
    if not isinstance(conditions, dict):
        return False
    if attempt.get("finalized") is not True:
        return False
    unit_id = attempt.get("unit_id")
    attempt_id = attempt.get("attempt_id")
    profile_revision = attempt.get("profile_revision")
    if not isinstance(unit_id, str) or not unit_id:
        return False
    if not isinstance(attempt_id, str) or attempt_id != d.name:
        return False
    if not isinstance(profile_revision, str) or not _HEX64.match(profile_revision):
        return False
    # conditions.json required structure (fail closed, not merely parsed)
    if not isinstance(conditions.get("profile_revision"), str) or (
        conditions["profile_revision"] != profile_revision
    ):
        return False
    if not isinstance(conditions.get("request_limits"), dict):
        return False
    if conditions.get("evidence_kind") not in EVIDENCE_KINDS:
        return False
    preflight_cond = conditions.get("preflight")
    if not isinstance(preflight_cond, dict) or not isinstance(
        preflight_cond.get("echo"), dict
    ):
        return False
    files = attempt.get("files")
    if not isinstance(files, dict) or not set(HASHED_EVIDENCE_FILES) <= set(files):
        return False
    if any(not isinstance(name, str) or Path(name).name != name or name in (".", "..")
           for name in files):
        return False
    methodology = attempt.get("methodology")
    preflight_method = preflight_cond.get("methodology")
    profile = conditions.get("profile")
    framework = profile.get("framework") if isinstance(profile, dict) else None
    profile_method = framework.get("methodology") if isinstance(framework, dict) else None
    core = profile_method in VERSIONED_CORE_METHODS or (
        is_text_core_method(profile_method or "") and is_live_text(profile))
    core_real = core and is_core_real_baseline(profile)
    if core or methodology in VERSIONED_CORE_METHODS or preflight_method in VERSIONED_CORE_METHODS:
        if (not core or methodology != profile_method
                or preflight_method != methodology
                or framework.get("version") != FRAMEWORK_M2
                or profile.get("evidence_kind") not in MODEL_EVIDENCE_KINDS
                or conditions["evidence_kind"] != profile["evidence_kind"]
                or score.get("evidence_kind") != profile["evidence_kind"]
                or digest(profile) != profile_revision
                or not profile.get("profile_id")
                or conditions.get("profile_id") != profile["profile_id"]
                or score.get("profile_id") != profile["profile_id"]):
            return False
    if core_real:
        try:
            scope = d.parents[2].name
            gate_sha256 = core_gate_sha256(profile, d.parents[2])
            activation_key = core_activation_key(scope)
        except (CheckError, IndexError):
            return False
        receipt = preflight_cond.get(activation_key)
        if (not valid_core_baseline_receipt(profile, receipt, section=scope, gate_sha256=gate_sha256)
                or preflight_cond.get("ok") is not True
                or preflight_cond.get("stage") != "online"
                or preflight_cond.get("framework") != FRAMEWORK_M2
                or preflight_cond.get("campaign_id") != profile.get("campaign_id")
                or preflight_cond.get("profile_id") != profile["profile_id"]
                or preflight_cond.get("profile_revision") != profile_revision
                or preflight_cond.get("evidence_kind") != "REAL_MODEL"
                or score.get("methodology") != methodology
                or score.get(activation_key + "_sha256") != receipt["sha256"]):
            return False
        try:
            intents = sorted(d.glob("generation-*-intent.json"))
            if not intents or any(not valid_core_baseline_intent(
                    profile, receipt, json.loads(intent.read_bytes()),
                    section=scope, gate_sha256=gate_sha256) for intent in intents):
                return False
        except (OSError, ValueError):
            return False
    if any(entry.is_symlink() for entry in d.iterdir()):
        return False
    extended = (preflight_method in FULL_BASELINE_METHODS
                or set(files) != set(HASHED_EVIDENCE_FILES))
    if extended and set(files) != {p.name for p in d.iterdir()
                                   if p.is_file() and p.name != "attempt.json"}:
        return False
    for name in files:
        recorded = files[name]
        if not isinstance(recorded, str) or not _HEX64.match(recorded):
            return False
        try:
            if (d / name).is_symlink() or not (d / name).is_file():
                return False
            if file_sha(d / name) != recorded:
                return False
        except CheckError:
            return False
    if methodology not in (None, METHODOLOGY, *FULL_BASELINE_METHODS,
                           METHODOLOGY_AGENTIC, METHODOLOGY_AGENTIC_PRELIVE,
                           METHODOLOGY_AGENTIC_PROPOSED, METHODOLOGY_DIAGNOSTIC,
                           METHODOLOGY_CALIBRATION, SCORED_METHODOLOGY):
        return False
    if methodology in FULL_BASELINE_METHODS:
        if "preparation.json" not in files:
            return False
        try:
            prepared = json.loads((d / "preparation.json").read_bytes())
            if (prepared["unit_id"] != unit_id or prepared["attempt_id"] != attempt_id
                    or prepared["profile_revision"] != profile_revision
                    or not isinstance(prepared["prepared_task"], dict)
                    or "construction_evidence" not in prepared
                    or prepared["prepared_sha256"] != digest(prepared["prepared_task"])):
                return False
        except (OSError, ValueError, KeyError, TypeError):
            return False
        if core_real and prepared.get(activation_key + "_sha256") != receipt["sha256"]:
            return False
    # score.json binding + re-derivation
    if (
        score.get("unit_id") != unit_id
        or score.get("attempt_id") != attempt_id
        or score.get("profile_revision") != profile_revision
    ):
        return False
    facets = score.get("facets") if isinstance(score.get("facets"), dict) else score
    try:
        derived = derive_outcome(
            facets.get("execution"),
            facets.get("completion"),
            facets.get("scoring"),
            facets.get("limits"),
        )
    except (CheckError, AttributeError, TypeError):
        return False
    if score.get("outcome") != derived["outcome"]:
        return False
    if "reason" in score and score.get("reason") != derived["reason"]:
        return False
    return True


# ---------------------------------------------------------------------------
# Fatal device/host error text detection


_FATAL_PATTERNS: tuple[tuple[str, str], ...] = (
    ("cuda_oom", r"cuda.{0,60}out of memory|out of memory.{0,60}cuda|\bcuda_oom\b"),
    (
        "cuda_error",
        r"\bcuda(error)?\b.{0,60}\b(error|fault|assert|illegal|unlaunch|"
        r"initialization)\b|\b(error|fault|assert|illegal).{0,60}\bcuda\b",
    ),
    ("nvidia_xid", r"\bxid\b"),
    ("device_assert", r"device[- ]side assert|device assert|illegal memory access"),
    (
        "hip",
        r"\bhip(error|err)?\b.{0,60}\b(out of memory|error|fault|alloc|allocation|"
        r"deinit|loss|lost)\b|hiperror|hipoutofmemory|hipallocation|"
        r"\bhip\b.{0,40}\boom\b",
    ),
    (
        "vulkan_device_lost",
        r"device ?lost|vk_?error_?device_?lost|vulkan.{0,24}device.{0,24}lost|"
        r"vk_error_out_of_(?:device|host)_memory",
    ),
    (
        "amdgpu_reset_fault_ras",
        r"amdgpu.{0,60}(reset|fault|ras)|(reset|fault|ras).{0,60}amdgpu|"
        r"\bgpu reset\b|\bvm fault\b|\bpage fault\b",
    ),
    (
        "ras_ecc",
        r"\bras\b.{0,40}uncorrectable|uncorrectable.{0,40}\bras\b|"
        r"\becc\b.{0,24}(error|uncorrectable)|uncorrectable\s+ecc",
    ),
    (
        "host_oom",
        r"\bout of memory\b|\boom\b|std::bad_alloc|bad_alloc|"
        r"cannot allocate memory",
    ),
)

_COMPILED_FATAL = tuple(
    (name, re.compile(pattern, re.IGNORECASE)) for name, pattern in _FATAL_PATTERNS
)


def fatal_error_categories(text: str) -> list[str]:
    """Categories of fatal device/host conditions matched in ``text``
    (server-side HTTP error text — parent calls this only on error text,
    never on model prose). Empty list when nothing fatal matches."""
    if not isinstance(text, str) or not text:
        return []
    return [name for name, rx in _COMPILED_FATAL if rx.search(text)]


def fatal_device_error(text: str) -> bool:
    """True when ``text`` (HTTP error text from the serving stack) matches a
    fatal accelerator device-safety or host-resource condition (SPEC §5.2):
    CUDA OOM/Xid, HIP allocation failure/device loss, Vulkan device loss,
    amdgpu reset/fault/RAS, ECC uncorrectable, host OOM. Ordinary model
    prose and non-fatal HTTP errors do not match."""
    return bool(fatal_error_categories(text))


# ---------------------------------------------------------------------------
# Campaign-bound execution activation (corrected 2026-11-08)
#
# The gated live routes (scored Agentic `agentic/3`; live calibration
# contrast `agentic-calibration/1`) are authorized by a recorded
# campaign-directory activation file — never by mutating module source
# state. The former source-delta gate (temporarily editing module flags)
# exposed concurrent importers to a temporarily authorized process and
# made unrelated test/CLI behavior depend on edit timing. Fail-closed: a
# missing record, a wrong campaign/methodology binding, or a malformed
# shape means inactive; no caller argument can substitute for the record.

ACTIVATION_FILENAME = "campaign-activation.json"


def campaign_activation(campaign_root, expected_campaign, expected_methodology, *, filename=ACTIVATION_FILENAME):
    """Verified campaign-activation record, or None (fail-closed inactive).

    The record must bind exactly one campaign and one gated methodology,
    name the activated sections, and carry operator attribution:
    ``{"activation": <gate id>, "campaign": <id>, "methodology": <pin>,
    "sections": [<str>...], "operator": <str>, "authorized_utc": <str>}``.
    """
    path = Path(campaign_root or "") / filename
    try:
        record = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    if record.get("campaign") != expected_campaign:
        return None
    if record.get("methodology") != expected_methodology:
        return None
    if (not isinstance(record.get("sections"), list) or not record["sections"]
            or not all(isinstance(s, str) and s for s in record["sections"])):
        return None
    if not isinstance(record.get("operator"), str) or not record["operator"]:
        return None
    if not isinstance(record.get("authorized_utc"), str) or not record["authorized_utc"]:
        return None
    return record


class CoreBaselineAuthorizationError(CheckError):
    """Not a model failure or a failed native admission probe."""


def core_activation_key(section):
    if section == "baseline":
        return "core_baseline_activation"
    if section in ADVANCED_GATE_SECTIONS.values():
        return "core_advanced_activation"
    _fail("core_advanced.authorization", "unsupported execution section")


def core_gate_sha256(profile, target):
    section = target.name
    if section == "baseline":
        return None
    core_activation_key(section)
    try:
        config = json.loads((target / "run.json").read_bytes())
        gate = config["gate"]
        if (config["section"] != section or gate["section"] != section
                or gate["decision"] != "ADVANCE" or gate["campaign_id"] != profile["campaign_id"]
                or gate["profile_revision"] != digest(profile)):
            raise ValueError("wrong gate scope")
        return digest(gate)
    except (OSError, KeyError, TypeError, ValueError):
        _fail("core_advanced.authorization", "missing or mismatched recorded Advanced gate")


def _core_grant_valid(profile, grant, observed_at, *, section="baseline", gate_sha256=None):
    if not is_core_real_baseline(profile) or is_live_text(profile) or not isinstance(grant, dict):
        return False
    methodology = profile["framework"]["methodology"]
    prospective = is_prospective_core_method(methodology)
    if prospective and section != "baseline":
        return False
    expected = {
        "activation": CORE_BASELINE_ACTIVATION, "campaign": profile.get("campaign_id"),
        "framework": FRAMEWORK_M2, "methodology": methodology,
        "fixture_sha256": core_fixture_sha256(methodology),
        "profile_id": profile.get("profile_id"),
        "profile_revision": digest(profile), "sections": ["baseline"],
    }
    if prospective:
        implementation = grant.get("implementation")
        if (not isinstance(implementation, dict) or set(implementation) != {"source", "fixtures"}
                or any(not isinstance(h, str) or not _HEX64.fullmatch(h) for h in implementation.values())
                or not _HEX64.fullmatch(str(grant.get("campaign_record_sha256", "")))):
            return False
    if section != "baseline":
        if section not in ADVANCED_GATE_SECTIONS.values() or not _HEX64.fullmatch(gate_sha256 or ""):
            return False
        expected.update(activation=CORE_ADVANCED_ACTIVATION, sections=[section], gate_sha256=gate_sha256)
    if (profile["framework"].get("version") != FRAMEWORK_M2
            or not all(grant.get(k) == v for k, v in expected.items())
            or not isinstance(grant.get("operator"), str) or not grant["operator"].strip()):
        return False
    try:
        start = datetime.fromisoformat(grant["authorized_utc"])
        stop = datetime.fromisoformat(grant["expires_utc"])
        return start <= observed_at < stop
    except (KeyError, ValueError, TypeError):
        return False

def _ordinary_core_record(record):
    return isinstance(record, dict) and "core_authorization" in record and "activation" not in record


def _ordinary_core_valid(profile, record, observed_at, section, gate_sha256):
    if not (is_core_real_baseline(profile) and _ordinary_core_record(record)
            and profile["framework"].get("version") == FRAMEWORK_M2
            and valid_campaign_execution_provenance(record, profile["campaign_id"])
            and record["operator"].strip() and record["authorization"].strip()):
        return False
    expected = {"profile_revision": digest(profile)}
    if section != "baseline":
        if not _HEX64.fullmatch(gate_sha256 or "") or section not in ADVANCED_GATE_SECTIONS.values():
            return False
        expected["gate_sha256"] = gate_sha256
    try:
        scopes = record["core_authorization"]
        live_text = is_live_text(profile)
        method = profile["framework"]["methodology"]
        if live_text or is_prospective_core(profile):
            implementation = scopes["implementation"]
            fixture_sha = core_fixture_sha256(method)
            if (scopes["fixture_sha256"] != fixture_sha
                    or not isinstance(implementation, dict) or set(implementation) != {"source", "fixtures"}
                    or any(not isinstance(h, str) or not _HEX64.fullmatch(h)
                           for h in implementation.values())):
                return False
        if live_text:
            allowed_sections = {"baseline", *advanced_gate_sections_for(profile).values()}
            if (section not in allowed_sections
                    or scopes.get("text_contract") != TEXT_EXECUTION_CONTRACT
                    or scopes.get("methodology") != method
                    or not set(scopes["sections"]) <= allowed_sections
                    or "revoked_utc" in scopes):
                return False
            if section == "baseline" and (
                    not _valid_text_limits(profile, scopes)
                    or not _HEX64.fullmatch(str(scopes.get("dispatch_inventory_sha256", "")))
                    or not _HEX64.fullmatch(str(scopes.get("resource_receipt_sha256", "")))):
                return False
        start = datetime.fromisoformat(record["declared_utc"])
        stop = datetime.fromisoformat(scopes["expires_utc"])
        if live_text and section == "baseline" and (
                stop - start).total_seconds() > scopes["limits"]["max_owned_seconds"]:
            return False
        return scopes["sections"][section] == expected and start <= observed_at < stop
    except (KeyError, TypeError, ValueError):
        return False


def ordinary_core_run(config):
    """The mode is sealed in the original run capture, not the live record."""
    profile = config.get("profile") or {}
    return (is_core_real_baseline(profile)
            and _ordinary_core_record((config.get("execution_provenance") or {}).get("campaign_record")))


def ordinary_core_receipt(receipt):
    return isinstance(receipt, dict) and _ordinary_core_record(receipt.get("grant"))


def _core_campaign_mode(root):
    # All initialized Core sections in a campaign keep their original route.
    # This also prevents adding an ordinary section to a historical Baseline.
    modes = set()
    for section in ("baseline", *ADVANCED_GATE_SECTIONS.values()):
        path = root / "sections" / section / "run.json"
        try:
            config = json.loads(path.read_bytes())
            if not isinstance(config, dict) or not isinstance(config.get("profile"), dict):
                raise ValueError("missing recorded profile")
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            raise CoreBaselineAuthorizationError(f"core.authorization: unreadable run identity: {path}") from exc
        if is_core_real_baseline(config["profile"]):
            modes.add(ordinary_core_run(config))
    if len(modes) > 1:
        raise CoreBaselineAuthorizationError("core.authorization: mixed recorded authorization routes")
    return modes.pop() if modes else None


def _valid_core_authorization(profile, record, observed_at, section, gate_sha256):
    if _ordinary_core_record(record):
        return _ordinary_core_valid(profile, record, observed_at, section, gate_sha256)
    return _core_grant_valid(profile, record, observed_at, section=section, gate_sha256=gate_sha256)


def valid_core_baseline_receipt(profile, receipt, *, section="baseline", gate_sha256=None):
    """Verify recorded authorization at capture time, without reading a live grant."""
    if not isinstance(receipt, dict):
        return False
    try:
        observed_at = datetime.fromisoformat(receipt["checked_utc"])
        grant = receipt["grant"]
        return (observed_at.utcoffset() is not None
                and _valid_core_authorization(profile, grant, observed_at, section, gate_sha256)
                and digest(grant) == receipt.get("sha256"))
    except (KeyError, ValueError, TypeError):
        return False


def valid_core_baseline_intent(profile, admission, intent, *, section="baseline", gate_sha256=None):
    if not isinstance(intent, dict) or intent.get("accounting") != ATTEMPT_ACCOUNTING:
        return False
    checked = intent.get(core_activation_key(section))
    return (isinstance(checked, dict) and checked.get("sha256") == admission["sha256"]
            and valid_core_baseline_receipt(profile, {**checked, "grant": admission["grant"]},
                                           section=section, gate_sha256=gate_sha256))


def require_core_baseline_activation(profile, *, expected=None):
    """Read the active ordinary authorization or preserved qualification grant."""
    return _require_core_activation(profile, "baseline", None, CORE_BASELINE_ACTIVATION_FILENAME, expected)


def require_core_advanced_activation(profile, section, gate_sha256, *, expected=None):
    if section not in advanced_gate_sections_for(profile).values():
        _fail("core_advanced.authorization", "unsupported execution section")
    return _require_core_activation(profile, section, gate_sha256, ACTIVATION_FILENAME, expected)


def _require_core_activation(profile, section, gate_sha256, filename, expected):
    field = core_activation_key(section).removesuffix("_activation") + ".authorization"
    root = Path(profile["campaign_root"])
    record = campaign_execution_provenance(root, profile["campaign_id"])
    methodology = profile["framework"]["methodology"]
    prospective = methodology == METHODOLOGY_M4
    if is_live_text(profile):
        ordinary = True  # Never fall back to an activation from another Core method.
    elif expected is not None:
        # Already admitted: only the identical receipt remains usable.
        ordinary = _ordinary_core_record(record) and digest(record) == expected
    else:
        ordinary = _core_campaign_mode(root)
        if ordinary is None:
            # Retired qualification grants are never a new ordinary route.
            legacy = any(root.glob(CORE_BASELINE_ACTIVATION_FILENAME.removesuffix(".json") + "*.json")) \
                or any(root.glob(ACTIVATION_FILENAME.removesuffix(".json") + "*.json"))
            ordinary = _ordinary_core_record(record) and not legacy
    grant = record if ordinary else campaign_activation(
        root, profile["campaign_id"], methodology, filename=filename)
    checked = datetime.now(timezone.utc)
    if (_ordinary_core_record(grant) != ordinary
            or not _valid_core_authorization(profile, grant, checked, section, gate_sha256)
            or (prospective and not ordinary
                and (record is None or grant["campaign_record_sha256"] != digest(record)))):
        source = EXECUTION_PROVENANCE_FILENAME if ordinary else filename
        raise CoreBaselineAuthorizationError(f"{field}: missing, expired, or mismatched {source}")
    sha = digest(grant)
    if expected is not None and sha != expected:
        raise CoreBaselineAuthorizationError(f"{field}: authorization changed; resume with fresh admission")
    if is_live_text(profile) and section == "baseline":
        require_text_resource(profile, grant)
    return {"grant": grant, "sha256": sha, "checked_utc": checked.isoformat()}


#: Campaign-scoped execution provenance record (fail-closed prospective
#: dispatch provenance). Unlike activation it gates no scientific route: it
#: binds a fresh campaign's declared operator authorization and source
#: inventory so a new campaign cannot dispatch on historical metadata
#: inherited through a derived deployment profile.
EXECUTION_PROVENANCE_FILENAME = "campaign-provenance.json"


def campaign_execution_provenance(campaign_root, expected_campaign):
    """Verified campaign-provenance.json record, or None (fail-closed).

    Required shape: ``{"schema_version": 1, "campaign": <id>, "operator":
    <str>, "authorization": <str>, "reason": <str>, "declared_utc":
    <ISO-8601>, "source_inventory": None | {"path": <str>, "sha256":
    <hex64>}}``. The record binds exactly one campaign, so a record copied
    from another campaign never verifies. The source inventory is SUPPLIED
    evidence declared by the author; it is never equality-checked against
    measurement — the run capture separately records the directly measured
    local on-disk snapshot (runner.observed_inventory). This is attribution
    unless it contains the scoped ``core_authorization`` used by new ordinary
    Core runs. Historical records replace no section activation.
    """
    path = Path(campaign_root or "") / EXECUTION_PROVENANCE_FILENAME
    try:
        record = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    return record if valid_campaign_execution_provenance(record, expected_campaign) else None


def valid_campaign_execution_provenance(record, expected_campaign):
    """Validate the same recorded provenance shape during offline replay."""
    if not isinstance(record, dict) or record.get("schema_version") != 1:
        return False
    if record.get("campaign") != expected_campaign:
        return False
    for key in ("operator", "authorization", "reason", "declared_utc"):
        if not isinstance(record.get(key), str) or not record[key]:
            return False
    try:
        datetime.fromisoformat(record["declared_utc"])
    except ValueError:
        return False
    if "source_inventory" not in record:
        return False
    inventory = record["source_inventory"]
    if inventory is not None:
        if (not isinstance(inventory, dict)
                or not isinstance(inventory.get("path"), str)
                or not inventory["path"]
                or not _HEX64.fullmatch(str(inventory.get("sha256", "")))):
            return False
    return True
