"""Hosted API evaluation policy, frozen profiles, provenance, and inventory.

Establishes the prospective ``hosted-baseline/1`` methodology (public family:
``Hosted API``) as an independent evaluation route alongside Ordinary
Model/Core (``model-baseline/6``) and Text Core (``model-baseline-text/2``).

Core invariants:
- Never weakens native deployment admission or fabricates local runtime facts.
- Distinguishes MEASURED, PROVIDER_REPORTED, INDEPENDENTLY_VERIFIED, DERIVED,
  and UNKNOWN provenance explicitly.
- Separates capability states (ADVERTISED, AVAILABLE, OBSERVED, QUALIFIED,
  UNSUPPORTED, INCONCLUSIVE, NOT_TESTED); accepted request parameters never
  imply provider compliance.
- Enforces external-data safety (synthetic/public inputs only) and blocks
  embedded credentials anywhere in profiles or outgoing payloads.
- Structurally isolates SYNTHETIC_HOSTED_TEST runs to loopback/in-process
  transports and NOT_FOR_PUBLICATION dispositions so CPU-only verification
  cannot contact external providers or consume credits.

Stdlib only; raises :class:`welp_next.policy.CheckError`.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import ipaddress
import re
from typing import Any
from urllib.parse import urlsplit

from . import baseline, policy

FRAMEWORK_HOSTED = policy.FRAMEWORK_M2
METHODOLOGY_HOSTED_V1 = "hosted-baseline/1"
EVALUATION_FAMILY = "Hosted API"
HOSTED_PROTOCOL = "openai-chat-completions/1"
HOSTED_CONTEXT_SCHEDULE = "hosted-practical-context/1"
HOSTED_TOOL_CONTRACT = "hosted-tool-correlation/1"
HOSTED_SCHEMA_VERSION = 1

HOSTED_EVIDENCE_KINDS = ("HOSTED_API", "SYNTHETIC_HOSTED_TEST")

PROVENANCE_CLASSES = (
    "MEASURED",
    "PROVIDER_REPORTED",
    "INDEPENDENTLY_VERIFIED",
    "DERIVED",
    "UNKNOWN",
)

BOUND_PROVENANCE_CLASSES = (
    "OBSERVED_USAGE",
    "PROVIDER_REPORTED_USAGE",
    "PLANNING_ESTIMATE",
    "CONSERVATIVE_OPERATIONAL_ESTIMATE",
    "DOCUMENTED_CONTRACTUAL_LIMIT",
    "INDEPENDENTLY_VERIFIED_BOUND",
    "PROVIDER_ENFORCED_LIMIT",
    "UNKNOWN_MAXIMUM_EXPOSURE",
)

CONTEXT_INTEGRITY_CLASSES = (
    "ACCEPTED_NO_DISCREPANCY",
    "TRUNCATION_CONFIRMED",
    "TRUNCATION_SUSPECTED",
    "USAGE_DISCREPANCY",
    "CONTEXT_REJECTED",
    "UNKNOWN",
)

COMPLETION_TERMINATION_CLASSES = (
    "NORMAL_STOP",
    "LEGITIMATE_BUDGET_LIMITED",
    "PROVIDER_TRUNCATION_CONFIRMED",
    "CREDIT_EXHAUSTION_CONFIRMED",
    "CONTEXT_CAPACITY_EXHAUSTION",
    "UNEXPECTED_EARLY_LENGTH_TERMINATION",
    "UNKNOWN",
)

HOSTED_COMPLETION_BUDGET_CONTRACT = "hosted-core-equivalent-budgets/1"
HOSTED_CORE_EQUIVALENT_BUDGETS = {
    "contract": HOSTED_COMPLETION_BUDGET_CONTRACT,
    "standard_max_completion_tokens": 4096,
    "reasoning_max_completion_tokens": 4096,
    "coding_max_completion_tokens": 12288,
    "standard_timeout_seconds": 180.0,
    "coding_timeout_seconds": 300.0,
}

CAPABILITY_STATES = (
    "ADVERTISED",
    "AVAILABLE",
    "OBSERVED",
    "QUALIFIED",
    "UNSUPPORTED",
    "INCONCLUSIVE",
    "NOT_TESTED",
)

CAPABILITY_NAMES = (
    "text_generation",
    "multi_turn_history",
    "streaming",
    "usage_reporting",
    "reasoning_controls",
    "structured_output",
    "completion_limits",
    "tool_generation",
    "tool_result_association",
    "practical_context",
    "error_and_rate_limit",
)

# Fixed UTF-8 byte target bands corresponding to the 3072/4096/6144/8192
# practical-context checkpoints (conservative ~4 bytes/token text bands).
HOSTED_CONTEXT_BANDS = {
    3072: {"target_bytes": 12288, "band_label": "band-3072-12288B"},
    4096: {"target_bytes": 16384, "band_label": "band-4096-16384B"},
    6144: {"target_bytes": 24576, "band_label": "band-6144-24576B"},
    8192: {"target_bytes": 32768, "band_label": "band-8192-32768B"},
}

HOSTED_BACKEND_UNKNOWN_FIELDS = (
    "hardware",
    "weights",
    "parameter_count",
    "quantization",
    "inference_engine",
    "tokenizer",
)

HOSTED_REASONING_ARMS = ("ON", "OFF", "NOT_CONFIGURABLE")
HOSTED_BILLING_MODES = ("included_in_completion", "separate_rate")
HOSTED_CREDENTIAL_SOURCES = ("env", "file", "memory_provider")
HOSTED_PUBLICATION_DISPOSITIONS = (
    "NOT_FOR_PUBLICATION",
    "PRIVATE_PENDING_REVIEW",
    "PUBLIC_ELIGIBLE_PENDING_ACCEPTANCE",
)
HOSTED_PUBLICATION_HOLD_CLASSES = (
    "DEFAULT_DEVELOPMENT_HOLD",
    "PENDING_SCIENTIFIC_REVIEW",
    "DISCRETIONARY_OWNER_HOLD",
    "QUALIFICATION_PRIVATE_HOLD",
    "BINDING_EXTERNAL_RESTRICTION",
    "IRREVOCABLE_PRIVATE_RESTRICTION",
    "SYNTHETIC_EXCLUSION",
    "AMBIGUOUS_AUTHORITY",
)

# Pinned canonical digest for the 60-identity hosted-baseline/1 fixture.
# Superseded ATT109 preliminary digest (prior to pinning Core-equivalent completion
# budget contract before authentic outputs) is preserved for historical reference.
HOSTED_V1_SUPERSEDED_PRELIMINARY_SHA256 = "1bb538721adee6cde485aae27d72895fb4f18dc22ed2f0e77b98161f6f0b6fb3"
HOSTED_V1_FIXTURE_SHA256 = "06e8683999a6d44ed54fa8e2386d05a12551f702cf2d0ad43b0c4e5a4baa2d3c"

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,95}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_FORBIDDEN_CREDENTIAL_KEYS = re.compile(
    r"^(?:api[_-]?key|apikey|access[_-]?token|auth[_-]?token|secret|password|"
    r"passwd|bearer|private[_-]?key|token)$",
    re.I,
)
_SECRET_VALUE_RE = re.compile(
    r"\b(?:sk-(?:ant-|proj-)?[A-Za-z0-9_-]{16,}|nipux_[A-Za-z0-9_-]{8,}|"
    r"ghp_[A-Za-z0-9]{20,}|gho_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
    r"AIza[0-9A-Za-z_-]{35}|Bearer\s+[A-Za-z0-9._~+/-]{8,})\b|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    re.I,
)
_EXTERNAL_PRIVATE_DATA_RE = re.compile(
    r"(?:^|[\s\"'()\[\]{}:;,=])/(?:home|data|mnt|root|Users)/|"
    r"file://|"
    r"\.ssh/|\bid_(?:rsa|ed25519|ecdsa)\b|\.local/state/|wumbolabs-nipux-private|"
    r"(?:^|[\s\"'()\[\]{}/])(?:\.env|credentials\.json)\b|"
    r"\b(?:WumboJetsII|WumboServer|WumboMobile|HiveMindVault)\b|"
    r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b|"
    r"\b(?:f[cd][0-9a-f]{2}|fe80):[0-9a-f:]*",
    re.I,
)


def _fail(field: str, message: str) -> None:
    raise policy.CheckError(f"{field}: {message}", field=field)


def validate_credit_pool_path(raw_path: Any, *, field: str = "authorization.credit_pool_path") -> Path:
    """Validate shared credit-pool directory semantics using actual filesystem checks (ATT116 Stage A3).

    Accepts a directory path (existing or not-yet-created) and fails closed if
    the path (or an existing ancestor) is a regular file, symlink, or other
    non-directory inode — e.g. when a caller accidentally passes
    ``.../pool-ledger.jsonl`` instead of the shared pool directory. Never uses
    a brittle filename-suffix-only rule.
    """
    import os as _os
    from pathlib import Path as _Path
    import stat as _stat

    if not isinstance(raw_path, str) or not raw_path.strip():
        _fail(field, "non-empty filesystem directory path string or null required")
    p = _Path(raw_path.strip())
    # Check target path itself first (without following symlinks)
    try:
        st = _os.lstat(p)
    except FileNotFoundError:
        st = None
    except NotADirectoryError as exc:
        _fail(
            field,
            f"credit_pool_path {raw_path!r} has a non-directory parent component ({exc}); "
            "pass the shared credit-pool directory path, not a file path",
        )
    except OSError as exc:
        _fail(field, f"credit_pool_path {raw_path!r} cannot be inspected ({exc})")

    if st is not None:
        if _stat.S_ISLNK(st.st_mode):
            _fail(
                field,
                f"credit_pool_path {raw_path!r} must be a real directory, not a symlink",
            )
        if not _stat.S_ISDIR(st.st_mode):
            _fail(
                field,
                f"credit_pool_path {raw_path!r} must reference the shared credit-pool directory, "
                "not an existing file (pass the containing pool directory rather than pool-ledger.jsonl)",
            )
    else:
        # Walk up to nearest existing ancestor to reject non-directory parents cleanly
        anc = p.parent
        while anc != anc.parent:
            try:
                ast = _os.lstat(anc)
            except FileNotFoundError:
                anc = anc.parent
                continue
            except OSError as exc:
                _fail(field, f"credit_pool_path ancestor {str(anc)!r} unreadable ({exc})")
            if not _stat.S_ISDIR(ast.st_mode):
                _fail(
                    field,
                    f"credit_pool_path {raw_path!r} has non-directory ancestor {str(anc)!r}; "
                    "pass a valid shared credit-pool directory path",
                )
            break
    return p


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def parse_decimal(value: Any, field: str, *, allow_zero: bool = True) -> Decimal:
    """Parse an exact non-negative Decimal from string/int (rejects float/bool)."""
    if isinstance(value, bool) or isinstance(value, float):
        _fail(field, "must be an exact decimal string or integer, never float/bool")
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, (str, int)):
        try:
            dec = Decimal(str(value).strip())
        except (InvalidOperation, ValueError):
            _fail(field, f"invalid decimal value {value!r}")
    else:
        _fail(field, f"expected decimal string or integer, got {type(value).__name__}")
    if not dec.is_finite():
        _fail(field, "must be finite")
    if allow_zero:
        if dec < 0:
            _fail(field, "must be non-negative")
    else:
        if dec <= 0:
            _fail(field, "must be strictly positive")
    return dec


def scan_for_secrets(value: Any, *, field: str = "profile", canaries: tuple[str, ...] = ()) -> None:
    """Fail closed if any credential-like key, secret literal, or canary appears."""
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(k, str) and (
                _FORBIDDEN_CREDENTIAL_KEYS.match(k)
                or (k.lower() == "authorization" and isinstance(v, str))
            ):
                _fail(f"{field}.{k}", "embedded credential key is forbidden")
            scan_for_secrets(v, field=f"{field}.{k}", canaries=canaries)
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            scan_for_secrets(item, field=f"{field}[{i}]", canaries=canaries)
    elif isinstance(value, str):
        if _SECRET_VALUE_RE.search(value):
            _fail(field, "credential-like secret value detected")
        for canary in canaries:
            if canary and canary in value:
                _fail(field, "credential canary detected in serialized data")


def validate_external_input_safety(value: Any, *, field: str = "request",
                                   canaries: tuple[str, ...] = ()) -> None:
    """Verify outgoing hosted request payloads contain only safe synthetic/public data."""
    scan_for_secrets(value, field=field, canaries=canaries)
    if isinstance(value, dict):
        for k, v in value.items():
            validate_external_input_safety(v, field=f"{field}.{k}", canaries=canaries)
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            validate_external_input_safety(item, field=f"{field}[{i}]", canaries=canaries)
    elif isinstance(value, str):
        if _EXTERNAL_PRIVATE_DATA_RE.search(value):
            _fail(field, "private host/filesystem/network marker prohibited in external hosted request")


def validate_endpoint_origin(origin: Any, evidence_kind: str, *, field: str = "provider.endpoint_origin") -> str:
    """Enforce HTTPS public origin for HOSTED_API and loopback/inprocess ONLY for synthetic tests."""
    if not isinstance(origin, str) or not origin.strip():
        _fail(field, "non-empty endpoint origin required")
    origin = origin.strip().rstrip("/")
    parsed = urlsplit(origin)
    if parsed.username or parsed.password:
        _fail(field, "userinfo/credentials in URL are prohibited")
    if parsed.query or parsed.fragment:
        _fail(field, "endpoint origin must not contain query or fragment")
    if parsed.path not in ("", "/"):
        _fail(field, "endpoint_origin must be scheme://host[:port] without path")
    host = parsed.hostname or ""
    if not host:
        _fail(field, "missing hostname")
    if evidence_kind == "SYNTHETIC_HOSTED_TEST":
        if parsed.scheme == "inprocess":
            return origin
        if parsed.scheme == "http" and host in ("127.0.0.1", "localhost"):
            if parsed.port is None:
                _fail(field, "loopback synthetic test endpoint requires an explicit port")
            return origin
        _fail(field, "SYNTHETIC_HOSTED_TEST is restricted strictly to inprocess:// or http://127.0.0.1:<port>")
    # Real HOSTED_API requires HTTPS to a non-private, non-loopback, non-reserved host.
    if parsed.scheme != "https":
        _fail(field, "HOSTED_API requires https:// endpoint origin")
    lhost = host.lower().rstrip(".")
    if (
        lhost in ("localhost", "example", "test", "invalid", "local", "internal")
        or lhost.endswith((".local", ".localhost", ".test", ".invalid", ".example", ".internal"))
    ):
        _fail(field, "HOSTED_API forbids local, private, or RFC 2606/6761 reserved test hostnames")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            _fail(field, "HOSTED_API forbids private/loopback IP literals")
    elif "." not in host:
        _fail(field, "HOSTED_API requires a fully qualified domain name")
    return origin


def _validate_provenance_field(obj: Any, field: str) -> None:
    if not isinstance(obj, dict):
        _fail(field, "must be a provenance-tagged object {value, provenance}")
    prov = obj.get("provenance")
    if prov not in PROVENANCE_CLASSES:
        _fail(f"{field}.provenance", f"must be one of {PROVENANCE_CLASSES}")


def validate_pricing_schedule(pricing: Any, *, field: str = "pricing") -> None:
    if not isinstance(pricing, dict):
        _fail(field, "pricing schedule object required")
    if not isinstance(pricing.get("schedule_version"), str) or not pricing["schedule_version"].strip():
        _fail(f"{field}.schedule_version", "non-empty schedule_version required")
    eff = pricing.get("effective_date")
    if not isinstance(eff, str) or not _DATE_RE.match(eff):
        _fail(f"{field}.effective_date", "YYYY-MM-DD effective_date required")
    if pricing.get("currency") != "USD":
        _fail(f"{field}.currency", "only USD pricing is currently supported")
    if pricing.get("provenance") not in PROVENANCE_CLASSES or pricing.get("provenance") == "UNKNOWN":
        _fail(f"{field}.provenance", "pricing provenance must be known (not UNKNOWN)")
    parse_decimal(pricing.get("input_per_million"), f"{field}.input_per_million")
    parse_decimal(pricing.get("output_per_million"), f"{field}.output_per_million")
    if pricing.get("cached_input_per_million") is not None:
        parse_decimal(pricing.get("cached_input_per_million"), f"{field}.cached_input_per_million")
    rb = pricing.get("reasoning_billing")
    if rb not in HOSTED_BILLING_MODES:
        _fail(f"{field}.reasoning_billing", f"must be one of {HOSTED_BILLING_MODES}")
    if rb == "separate_rate":
        if pricing.get("reasoning_per_million") is None:
            _fail(f"{field}.reasoning_per_million", "required when reasoning_billing is separate_rate")
        parse_decimal(pricing.get("reasoning_per_million"), f"{field}.reasoning_per_million")
    elif pricing.get("reasoning_per_million") is not None:
        parse_decimal(pricing.get("reasoning_per_million"), f"{field}.reasoning_per_million")
    extra = pricing.get("extra_rates")
    if extra is not None:
        if not isinstance(extra, dict):
            _fail(f"{field}.extra_rates", "must be an object mapping category -> per-unit decimal string")
        for k, v in extra.items():
            if not isinstance(k, str) or not k:
                _fail(f"{field}.extra_rates", "keys must be non-empty strings")
            parse_decimal(v, f"{field}.extra_rates.{k}")
    if pricing.get("minimum_charge_usd") is not None:
        parse_decimal(pricing.get("minimum_charge_usd"), f"{field}.minimum_charge_usd")
    for cap_field in (
        "documented_max_input_tokens",
        "documented_max_completion_tokens",
        "documented_combined_context_tokens",
    ):
        if pricing.get(cap_field) is not None:
            val = pricing[cap_field]
            if not _is_int(val) or val < 1:
                _fail(f"{field}.{cap_field}", "positive integer or null required")
    bp = pricing.get("billing_policy")
    if bp is not None:
        if not isinstance(bp, dict):
            _fail(f"{field}.billing_policy", "object required")
        if bp.get("provenance") not in PROVENANCE_CLASSES:
            _fail(f"{field}.billing_policy.provenance", f"must be one of {PROVENANCE_CLASSES}")
        nb_statuses = bp.get("non_billable_http_statuses") or []
        if not isinstance(nb_statuses, list) or not all(_is_int(s) and 100 <= s <= 599 for s in nb_statuses):
            _fail(f"{field}.billing_policy.non_billable_http_statuses", "list of valid HTTP status integers required")
        nb_codes = bp.get("non_billable_error_codes") or []
        if not isinstance(nb_codes, list) or not all(isinstance(c, str) and c.strip() for c in nb_codes):
            _fail(f"{field}.billing_policy.non_billable_error_codes", "list of non-empty error code strings required")
        if (nb_statuses or nb_codes) and bp.get("provenance") == "UNKNOWN":
            _fail(f"{field}.billing_policy.provenance", "non-billable error classes require documented provenance (not UNKNOWN)")


def validate_authorization(auth: Any, evidence_kind: str, *, field: str = "authorization") -> None:
    if not isinstance(auth, dict):
        _fail(field, "authorization object required")
    for key in ("authorized_by", "authorization_ref"):
        if not isinstance(auth.get(key), str) or not auth[key].strip():
            _fail(f"{field}.{key}", "non-empty string required")
    camp_max = parse_decimal(auth.get("campaign_max_usd"), f"{field}.campaign_max_usd", allow_zero=False)
    req_max = parse_decimal(auth.get("per_request_max_usd"), f"{field}.per_request_max_usd", allow_zero=False)
    credit = parse_decimal(auth.get("credit_allowance_usd"), f"{field}.credit_allowance_usd", allow_zero=False)
    reserve = parse_decimal(auth.get("protected_reserve_usd"), f"{field}.protected_reserve_usd", allow_zero=True)
    if req_max > camp_max:
        _fail(f"{field}.per_request_max_usd", "cannot exceed campaign_max_usd")
    if reserve >= credit:
        _fail(f"{field}.protected_reserve_usd", "must be strictly less than credit_allowance_usd")
    if not _is_int(auth.get("max_requests")) or auth["max_requests"] < 1:
        _fail(f"{field}.max_requests", "positive integer required")
    credit_only = auth.get("credit_only_required")
    if not isinstance(credit_only, bool):
        _fail(f"{field}.credit_only_required", "boolean required")
    prepaid = auth.get("provider_prepaid_enforcement")
    if not isinstance(prepaid, dict):
        _fail(f"{field}.provider_prepaid_enforcement", "object {verified, mechanism, provenance} required")
    if not isinstance(prepaid.get("verified"), bool):
        _fail(f"{field}.provider_prepaid_enforcement.verified", "boolean required")
    if prepaid.get("provenance") not in PROVENANCE_CLASSES:
        _fail(f"{field}.provider_prepaid_enforcement.provenance", f"must be in {PROVENANCE_CLASSES}")
    if evidence_kind == "HOSTED_API" and credit_only and not prepaid["verified"]:
        _fail(
            f"{field}.provider_prepaid_enforcement",
            "credit-only HOSTED_API execution requires verified provider-side prepaid/hard-cap enforcement",
        )
    if auth.get("credit_pool_path") is not None:
        validate_credit_pool_path(auth["credit_pool_path"], field=f"{field}.credit_pool_path")
    if auth.get("suite_authorization_ref") is not None:
        if not isinstance(auth["suite_authorization_ref"], str) or not auth["suite_authorization_ref"].strip():
            _fail(f"{field}.suite_authorization_ref", "non-empty string or null required")
    if auth.get("allow_operational_estimate_bounds") is not None:
        if not isinstance(auth["allow_operational_estimate_bounds"], bool):
            _fail(f"{field}.allow_operational_estimate_bounds", "boolean required")
        if evidence_kind == "HOSTED_API" and credit_only and auth["allow_operational_estimate_bounds"] is True:
            _fail(
                f"{field}.allow_operational_estimate_bounds",
                "credit-only HOSTED_API forbids heuristic operational-estimate bounds; "
                "contractual or verified maximum exposure is required",
            )
    if auth.get("provider_enforced_request_max_usd") is not None:
        parse_decimal(auth["provider_enforced_request_max_usd"], f"{field}.provider_enforced_request_max_usd", allow_zero=False)
        if evidence_kind == "HOSTED_API" and not prepaid["verified"]:
            _fail(
                f"{field}.provider_enforced_request_max_usd",
                "provider_enforced_request_max_usd requires verified provider_prepaid_enforcement",
            )
    if auth.get("minimum_starting_credit_usd") is not None:
        min_start = parse_decimal(auth["minimum_starting_credit_usd"], f"{field}.minimum_starting_credit_usd", allow_zero=False)
        if credit < min_start:
            _fail(
                f"{field}.credit_allowance_usd",
                f"credit_allowance_usd (${credit}) is below minimum_starting_credit_usd (${min_start})",
            )
    if auth.get("use_contractual_reservation") is not None:
        if not isinstance(auth["use_contractual_reservation"], bool):
            _fail(f"{field}.use_contractual_reservation", "boolean required")
        if evidence_kind == "HOSTED_API" and credit_only and auth["use_contractual_reservation"] is False:
            _fail(
                f"{field}.use_contractual_reservation",
                "credit-only HOSTED_API requires contractual pre-dispatch reservation; cannot be disabled",
            )


def validate_hosted_profile(profile: Any, *, canaries: tuple[str, ...] = ()) -> None:
    """Validate a frozen hosted deployment profile fail-closed."""
    if not isinstance(profile, dict):
        _fail("profile", "JSON object required")
    scan_for_secrets(profile, field="profile", canaries=canaries)
    if profile.get("schema_version") != HOSTED_SCHEMA_VERSION:
        _fail("schema_version", f"expected {HOSTED_SCHEMA_VERSION}")
    ek = profile.get("evidence_kind")
    if ek not in HOSTED_EVIDENCE_KINDS:
        _fail("evidence_kind", f"must be one of {HOSTED_EVIDENCE_KINDS}")
    fw = profile.get("framework")
    if not isinstance(fw, dict):
        _fail("framework", "object required")
    if fw.get("version") != FRAMEWORK_HOSTED:
        _fail("framework.version", f"expected {FRAMEWORK_HOSTED!r}")
    if fw.get("methodology") != METHODOLOGY_HOSTED_V1:
        _fail("framework.methodology", f"expected {METHODOLOGY_HOSTED_V1!r}")
    if fw.get("evaluation_family") != EVALUATION_FAMILY:
        _fail("framework.evaluation_family", f"expected {EVALUATION_FAMILY!r}")
    for slug_key in ("profile_id", "campaign_id"):
        val = profile.get(slug_key)
        if not isinstance(val, str) or not _SLUG_RE.match(val):
            _fail(slug_key, "must follow lowercase-hyphen convention")
    if not isinstance(profile.get("campaign_root"), str) or not profile["campaign_root"].strip():
        _fail("campaign_root", "non-empty campaign_root required")
    if not profile["campaign_root"].rstrip("/").endswith("/" + profile["campaign_id"]):
        _fail("campaign_root", f"must end with campaign_id {profile['campaign_id']!r}")

    # Provider section
    prov = profile.get("provider")
    if not isinstance(prov, dict):
        _fail("provider", "object required")
    if not isinstance(prov.get("id"), str) or not _SLUG_RE.match(prov["id"]):
        _fail("provider.id", "lowercase-hyphen provider id required")
    if not isinstance(prov.get("name"), str) or not prov["name"].strip():
        _fail("provider.name", "non-empty provider name required")
    if prov.get("protocol") != HOSTED_PROTOCOL:
        _fail("provider.protocol", f"expected {HOSTED_PROTOCOL!r}")
    validate_endpoint_origin(prov.get("endpoint_origin"), ek)
    chat_path = prov.get("chat_completions_path")
    if not isinstance(chat_path, str) or not chat_path.startswith("/"):
        _fail("provider.chat_completions_path", "must start with '/'")

    # Model & identity provenance
    model = profile.get("model")
    if not isinstance(model, dict):
        _fail("model", "object required")
    if not isinstance(model.get("model_key"), str) or not _SLUG_RE.match(model["model_key"]):
        _fail("model.model_key", "lowercase-hyphen model_key required")
    if not isinstance(model.get("requested_model_id"), str) or not model["requested_model_id"].strip():
        _fail("model.requested_model_id", "non-empty requested_model_id required")
    if model.get("advertised_context_tokens") is not None:
        _validate_provenance_field(model["advertised_context_tokens"], "model.advertised_context_tokens")
        val = model["advertised_context_tokens"].get("value")
        if val is not None and (not _is_int(val) or val < 1):
            _fail("model.advertised_context_tokens.value", "positive integer or null required")
    backend = model.get("backend_properties")
    if not isinstance(backend, dict):
        _fail("model.backend_properties", "object required")
    for bkey in HOSTED_BACKEND_UNKNOWN_FIELDS:
        if bkey not in backend:
            _fail(f"model.backend_properties.{bkey}", "required explicit provenance entry")
        _validate_provenance_field(backend[bkey], f"model.backend_properties.{bkey}")

    # Reasoning, sampling, budgets, streaming, tools, structured_output
    reasoning = profile.get("reasoning")
    if not isinstance(reasoning, dict) or reasoning.get("arm") not in HOSTED_REASONING_ARMS:
        _fail("reasoning.arm", f"must be one of {HOSTED_REASONING_ARMS}")
    if not isinstance(reasoning.get("controls"), dict):
        _fail("reasoning.controls", "object required")
    for rkey in reasoning["controls"]:
        if rkey in policy.RESERVED_REQUEST_KEYS:
            _fail(f"reasoning.controls.{rkey}", "reserved request key not permitted in reasoning controls")
    if reasoning.get("supported_efforts") is not None:
        supp = reasoning["supported_efforts"]
        if not isinstance(supp, list) or not supp or not all(isinstance(x, str) and x.strip() for x in supp):
            _fail("reasoning.supported_efforts", "non-empty list of effort strings required")
        # Extract requested effort from reasoning_effort or nested reasoning.effort
        req_effort = reasoning["controls"].get("reasoning_effort")
        if req_effort is None and isinstance(reasoning["controls"].get("reasoning"), dict):
            req_effort = reasoning["controls"]["reasoning"].get("effort")
        if req_effort is not None and req_effort not in supp:
            _fail(
                "reasoning.controls.reasoning_effort",
                f"unsupported reasoning effort {req_effort!r}; provider supports {supp}",
            )
    if reasoning.get("contrast_controls") is not None:
        cc = reasoning["contrast_controls"]
        if not isinstance(cc, dict):
            _fail("reasoning.contrast_controls", "object required")
        for rkey in cc:
            if rkey in policy.RESERVED_REQUEST_KEYS:
                _fail(f"reasoning.contrast_controls.{rkey}", "reserved request key not permitted")
        if reasoning.get("supported_efforts") is not None:
            c_eff = cc.get("reasoning_effort")
            if c_eff is None and isinstance(cc.get("reasoning"), dict):
                c_eff = cc["reasoning"].get("effort")
            if c_eff is not None and c_eff not in reasoning["supported_efforts"]:
                _fail("reasoning.contrast_controls", f"unsupported contrast effort {c_eff!r}")

    sampling = profile.get("sampling")
    if not isinstance(sampling, dict):
        _fail("sampling", "object required")
    if not _is_num(sampling.get("temperature")) or not 0 <= sampling["temperature"] <= 2:
        _fail("sampling.temperature", "number in [0, 2] required")
    if sampling.get("top_p") is not None and (not _is_num(sampling["top_p"]) or not 0 < sampling["top_p"] <= 1):
        _fail("sampling.top_p", "number in (0, 1] required")
    if sampling.get("seed") is not None and not _is_int(sampling["seed"]):
        _fail("sampling.seed", "integer required")

    budgets = profile.get("budgets")
    if not isinstance(budgets, dict):
        _fail("budgets", "object required")
    if not _is_int(budgets.get("max_completion_tokens")) or budgets["max_completion_tokens"] < 1:
        _fail("budgets.max_completion_tokens", "positive integer required")
    if not _is_num(budgets.get("timeout_seconds")) or budgets["timeout_seconds"] <= 0:
        _fail("budgets.timeout_seconds", "positive number required")
    if not isinstance(budgets.get("note"), str) or not budgets["note"].strip():
        _fail("budgets.note", "before-output budget note required")
    if budgets.get("by_category") is not None:
        if not isinstance(budgets["by_category"], dict):
            _fail("budgets.by_category", "object required")
        for cat, ov in budgets["by_category"].items():
            if not isinstance(ov, dict):
                _fail(f"budgets.by_category.{cat}", "object required")
            if "max_completion_tokens" in ov and (not _is_int(ov["max_completion_tokens"]) or ov["max_completion_tokens"] < 1):
                _fail(f"budgets.by_category.{cat}.max_completion_tokens", "positive integer required")
            if "timeout_seconds" in ov and (not _is_num(ov["timeout_seconds"]) or ov["timeout_seconds"] <= 0):
                _fail(f"budgets.by_category.{cat}.timeout_seconds", "positive number required")

    # Completion budget contract (Core-equivalent default enforcement: 4096 standard/reasoning, 12288 coding)
    std_cap = int(budgets["max_completion_tokens"])
    by_cat = budgets.get("by_category") or {}
    reas_cap = int((by_cat.get("reasoning") or {}).get("max_completion_tokens", std_cap))
    code_cap = int((by_cat.get("coding") or {}).get("max_completion_tokens", std_cap))
    below_core = (
        std_cap < HOSTED_CORE_EQUIVALENT_BUDGETS["standard_max_completion_tokens"]
        or reas_cap < HOSTED_CORE_EQUIVALENT_BUDGETS["reasoning_max_completion_tokens"]
        or code_cap < HOSTED_CORE_EQUIVALENT_BUDGETS["coding_max_completion_tokens"]
    )
    if below_core:
        lim_disp = budgets.get("budget_limitation_disposition")
        prov_lim = budgets.get("provider_max_completion_limit")
        if ek == "HOSTED_API":
            if lim_disp != "PROVIDER_CAP_BELOW_CORE_EQUIVALENT" or not _is_int(prov_lim) or prov_lim < 1:
                _fail(
                    "budgets",
                    "hosted-baseline/1 requires Core-equivalent completion allowances "
                    "(>=4096 standard/reasoning, >=12288 coding) unless an explicit "
                    "provider_max_completion_limit and budget_limitation_disposition="
                    "'PROVIDER_CAP_BELOW_CORE_EQUIVALENT' are declared",
                )
        elif lim_disp not in (None, "PROVIDER_CAP_BELOW_CORE_EQUIVALENT", "SYNTHETIC_TEST_OVERRIDE"):
            _fail("budgets.budget_limitation_disposition", f"invalid disposition {lim_disp!r}")

    # Pricing & authorization
    validate_pricing_schedule(profile.get("pricing"))
    if profile["pricing"]["reasoning_billing"] == "separate_rate":
        if not _is_int(budgets.get("max_reasoning_tokens")) or budgets["max_reasoning_tokens"] < 1:
            _fail("budgets.max_reasoning_tokens", "positive integer bound required for separate_rate reasoning billing")
    validate_authorization(profile.get("authorization"), ek)
    # Fail closed on strict HOSTED_API credit-only if no contractual/provider input ceiling exists.
    # No operational-estimate override can bypass strict credit-only contractual enforcement.
    if ek == "HOSTED_API" and profile["authorization"]["credit_only_required"]:
        has_contractual_input = (
            profile["pricing"].get("documented_combined_context_tokens") is not None
            or profile["pricing"].get("documented_max_input_tokens") is not None
            or ((profile["model"].get("advertised_context_tokens") or {}).get("value") is not None
                and (profile["model"].get("advertised_context_tokens") or {}).get("provenance") in ("PROVIDER_REPORTED", "INDEPENDENTLY_VERIFIED"))
            or profile["authorization"].get("provider_enforced_request_max_usd") is not None
        )
        if not has_contractual_input:
            _fail(
                "authorization",
                "credit-only HOSTED_API requires a documented contractual input ceiling or "
                "verified provider-enforced per-request cap (UNKNOWN_MAXIMUM_EXPOSURE fails closed)",
            )

    # Credentials declaration (reference only, never secret value)
    creds = profile.get("credentials")
    if not isinstance(creds, dict):
        _fail("credentials", "object {source, ref} required")
    if creds.get("source") not in HOSTED_CREDENTIAL_SOURCES:
        _fail("credentials.source", f"must be one of {HOSTED_CREDENTIAL_SOURCES}")
    if ek == "HOSTED_API" and creds.get("source") == "memory_provider":
        _fail(
            "credentials.source",
            "HOSTED_API forbids test-only 'memory_provider' credentials; use 'env' or 'file'",
        )
    if not isinstance(creds.get("ref"), str) or not creds["ref"].strip():
        _fail("credentials.ref", "non-empty credential reference required")

    # Capabilities declarations
    caps = profile.get("capabilities")
    if not isinstance(caps, dict):
        _fail("capabilities", "object required")
    for cname, cstate in caps.items():
        if cname not in CAPABILITY_NAMES:
            _fail(f"capabilities.{cname}", f"unknown hosted capability; allowed: {CAPABILITY_NAMES}")
        if isinstance(cstate, dict):
            st = cstate.get("state")
        else:
            st = cstate
        if st not in CAPABILITY_STATES:
            _fail(f"capabilities.{cname}", f"invalid capability state {st!r}")

    # Sensitivity & publication disposition
    if profile.get("sensitivity") != "SYNTHETIC_AND_PUBLIC_ONLY":
        _fail("sensitivity", "hosted profiles must declare 'SYNTHETIC_AND_PUBLIC_ONLY'")
    pub = profile.get("publication_disposition")
    if pub not in HOSTED_PUBLICATION_DISPOSITIONS:
        _fail("publication_disposition", f"must be one of {HOSTED_PUBLICATION_DISPOSITIONS}")
    if ek == "SYNTHETIC_HOSTED_TEST" and pub != "NOT_FOR_PUBLICATION":
        _fail("publication_disposition", "SYNTHETIC_HOSTED_TEST must remain NOT_FOR_PUBLICATION")
    hold_cls = profile.get("publication_hold_class")
    if hold_cls is not None:
        if hold_cls not in HOSTED_PUBLICATION_HOLD_CLASSES:
            _fail("publication_hold_class", f"must be one of {HOSTED_PUBLICATION_HOLD_CLASSES}")
        if ek == "SYNTHETIC_HOSTED_TEST" and hold_cls != "SYNTHETIC_EXCLUSION":
            _fail("publication_hold_class", "SYNTHETIC_HOSTED_TEST hold class must be 'SYNTHETIC_EXCLUSION'")


def freeze_hosted_profile(spec: dict) -> tuple[dict, dict]:
    """Build and validate a complete, versioned frozen hosted deployment profile."""
    if not isinstance(spec, dict):
        _fail("spec", "JSON object required")
    prof = copy.deepcopy(spec)
    prof.setdefault("schema_version", HOSTED_SCHEMA_VERSION)
    ek = prof.setdefault("evidence_kind", "HOSTED_API")
    prof["framework"] = {
        "version": FRAMEWORK_HOSTED,
        "methodology": METHODOLOGY_HOSTED_V1,
        "evaluation_family": EVALUATION_FAMILY,
    }
    prov = prof.setdefault("provider", {})
    prov.setdefault("protocol", HOSTED_PROTOCOL)
    prov.setdefault("chat_completions_path", "/v1/chat/completions")

    model = prof.setdefault("model", {})
    model.setdefault("expected_returned_model_id", model.get("requested_model_id"))
    model.setdefault("exposed_revision", {"value": None, "provenance": "UNKNOWN"})
    model.setdefault("backend_fingerprint", {"value": None, "provenance": "UNKNOWN"})
    model.setdefault("advertised_context_tokens", {"value": None, "provenance": "UNKNOWN"})
    bp = model.setdefault("backend_properties", {})
    for bkey in HOSTED_BACKEND_UNKNOWN_FIELDS:
        bp.setdefault(bkey, {"value": None, "provenance": "UNKNOWN"})

    prof.setdefault("reasoning", {"arm": "NOT_CONFIGURABLE", "controls": {}, "observable_field": None})
    prof["reasoning"].setdefault("controls", {})
    prof.setdefault("sampling", {"temperature": 0.0, "top_p": 1.0, "seed": 42})
    prof.setdefault("budgets", {
        "max_completion_tokens": HOSTED_CORE_EQUIVALENT_BUDGETS["standard_max_completion_tokens"],
        "timeout_seconds": HOSTED_CORE_EQUIVALENT_BUDGETS["standard_timeout_seconds"],
        "note": "Core-equivalent hosted-baseline/1 completion allowances frozen before outputs.",
        "by_category": {
            "reasoning": {
                "max_completion_tokens": HOSTED_CORE_EQUIVALENT_BUDGETS["reasoning_max_completion_tokens"],
                "timeout_seconds": HOSTED_CORE_EQUIVALENT_BUDGETS["standard_timeout_seconds"],
            },
            "coding": {
                "max_completion_tokens": HOSTED_CORE_EQUIVALENT_BUDGETS["coding_max_completion_tokens"],
                "timeout_seconds": HOSTED_CORE_EQUIVALENT_BUDGETS["coding_timeout_seconds"],
            },
        },
    })
    pricing = prof.setdefault("pricing", {})
    pricing.setdefault("billing_policy", {
        "non_billable_http_statuses": [],
        "non_billable_error_codes": [],
        "provenance": "UNKNOWN",
    })
    prof.setdefault("streaming", {"enabled_for_performance": True, "include_usage": True})
    prof.setdefault("tools", {"declared": False, "parallel_tool_calls": False})
    prof.setdefault("structured_output", {"declared": True, "response_format_mode": "json_object"})
    prof.setdefault("sensitivity", "SYNTHETIC_AND_PUBLIC_ONLY")
    if ek == "SYNTHETIC_HOSTED_TEST":
        prof.setdefault("publication_disposition", "NOT_FOR_PUBLICATION")
    else:
        prof.setdefault("publication_disposition", "PRIVATE_PENDING_REVIEW")

    caps = prof.setdefault("capabilities", {})
    for cname in CAPABILITY_NAMES:
        caps.setdefault(cname, {"state": "NOT_TESTED", "provenance": "UNKNOWN"})

    prof.setdefault("evaluation_window", {
        "frozen_utc": datetime.now(timezone.utc).isoformat(),
        "started_utc": None,
        "ended_utc": None,
    })

    validate_hosted_profile(prof)
    meta = {
        "profile_id": prof["profile_id"],
        "campaign_id": prof["campaign_id"],
        "methodology": METHODOLOGY_HOSTED_V1,
        "evaluation_family": EVALUATION_FAMILY,
        "evidence_kind": prof["evidence_kind"],
        "profile_revision": policy.digest(prof),
    }
    return prof, meta


def verify_hosted_exchange_provenance(
    profile: dict[str, Any],
    exchange: dict[str, Any],
    *,
    field: str = "hosted.exchange",
) -> None:
    """Enforce structural transport-vs-evidence_kind provenance consistency.

    - For ``HOSTED_API``: forbids synthetic/inprocess/loopback transport records,
      forbids ``memory_provider`` credentials, and requires any recorded
      ``observed_identity.endpoint_origin`` to match the validated HTTPS origin.
    - Note (trust boundary): offline structural checks reject synthetic transport
      and relabeled profiles, while external provider exchange authenticity also
      depends on trusted host execution custody and owner acceptance/disclosure
      authority.
    """
    if not isinstance(exchange, dict):
        return
    ek = profile.get("evidence_kind")
    if ek != "HOSTED_API":
        return
    if (profile.get("credentials") or {}).get("source") == "memory_provider":
        _fail(field, "HOSTED_API campaign cannot use test-only memory_provider credentials")
    tmode = exchange.get("transport_mode")
    if tmode is not None and tmode != "https_network":
        _fail(
            field,
            f"HOSTED_API forbids non-HTTPS/synthetic transport_mode {tmode!r} in recorded exchange evidence",
        )
    if exchange.get("synthetic_transport") is True:
        _fail(field, "HOSTED_API forbids synthetic_transport=true exchange evidence")
    expected_origin = (profile.get("provider") or {}).get("endpoint_origin", "").rstrip("/")
    obs_origin = ((exchange.get("observed_identity") or {}).get("endpoint_origin") or "").rstrip("/")
    if obs_origin and expected_origin and obs_origin != expected_origin:
        _fail(
            field,
            f"exchange observed endpoint_origin {obs_origin!r} disagrees with profile origin {expected_origin!r}",
        )


def detect_identity_drift(profile: dict, observed: dict, baseline_observed: dict | None = None) -> dict:
    """Detect model-alias drift, fingerprint changes, revision shifts, or endpoint drift."""
    drifts: list[dict] = []
    expected_origin = profile["provider"]["endpoint_origin"].rstrip("/")
    obs_origin = (observed.get("endpoint_origin") or expected_origin).rstrip("/")
    if obs_origin != expected_origin:
        drifts.append({
            "kind": "DRIFT_ENDPOINT",
            "severity": "MATERIAL",
            "expected": expected_origin,
            "observed": obs_origin,
        })

    expected_model = (
        profile["model"].get("expected_returned_model_id")
        or profile["model"]["requested_model_id"]
    )
    obs_model = observed.get("returned_model")
    if obs_model is not None and obs_model != expected_model:
        drifts.append({
            "kind": "DRIFT_MODEL_ID",
            "severity": "MATERIAL",
            "expected": expected_model,
            "observed": obs_model,
        })
    if baseline_observed:
        base_model = baseline_observed.get("returned_model")
        if base_model and obs_model and obs_model != base_model:
            if not any(d["kind"] == "DRIFT_MODEL_ID" for d in drifts):
                drifts.append({
                    "kind": "DRIFT_MODEL_ID",
                    "severity": "MATERIAL",
                    "expected": base_model,
                    "observed": obs_model,
                })
        base_fp = baseline_observed.get("system_fingerprint")
        obs_fp = observed.get("system_fingerprint")
        if base_fp and obs_fp and obs_fp != base_fp:
            drifts.append({
                "kind": "DRIFT_FINGERPRINT",
                "severity": "ADVISORY",
                "expected": base_fp,
                "observed": obs_fp,
            })
        base_rev = baseline_observed.get("exposed_revision")
        obs_rev = observed.get("exposed_revision")
        if base_rev and obs_rev and obs_rev != base_rev:
            drifts.append({
                "kind": "DRIFT_REVISION",
                "severity": "MATERIAL",
                "expected": base_rev,
                "observed": obs_rev,
            })

    if any(d["severity"] == "MATERIAL" for d in drifts):
        action = "HALT_MATERIAL_DRIFT"
    elif drifts:
        action = "CONTINUE_WITH_NOTE"
    else:
        action = "CONTINUE"
    return {"drifted": bool(drifts), "action": action, "drifts": drifts}


def _adapt_context_task_for_hosted(task: dict) -> dict:
    checkpoint = task["context_checkpoint"]
    band = HOSTED_CONTEXT_BANDS[checkpoint]
    adapted = copy.deepcopy(task)
    adapted["id"] = task["id"].replace("-v3-", "-hosted1-")
    adapted["requires"] = ["practical_context"]
    adapted["context_schedule"] = HOSTED_CONTEXT_SCHEDULE
    adapted["target_band_bytes"] = band["target_bytes"]
    adapted["band_label"] = band["band_label"]
    adapted["native_token_evidence"] = False
    return adapted


def load_hosted_fixture(*, verify_pin: bool = True) -> dict:
    """Assemble and verify the deterministic 60-identity hosted-baseline/1 inventory.

    Reuses the 52 non-context tasks of model-baseline-text/2 (50 capability
    identities + 2 performance workloads) verbatim in content and scoring, and
    adapts the 8 practical-context identities (6 Family A + 2 Multi-Document)
    to the deterministic hosted-practical-context/1 UTF-8 byte-band schedule.
    """
    parent_fixture = baseline.load_fixture({
        "evidence_kind": "SOFTWARE_TEST",
        "framework": {
            "version": policy.FRAMEWORK_M2,
            "methodology": policy.METHODOLOGY_TEXT_V2,
        },
    })
    hosted_tasks: list[dict] = []
    for task in parent_fixture["tasks"]:
        if task["category"] == "context":
            t = _adapt_context_task_for_hosted(task)
        elif task["category"] == "tool_use":
            t = copy.deepcopy(task)
            t["textual_tool_proxy"] = True
            t["native_tool_credit"] = False
        elif task["category"] == "performance":
            t = copy.deepcopy(task)
            t["workload_class"] = "hosted_api_performance"
            t["method"] = {
                **dict(t.get("method") or {}),
                "protocol": HOSTED_PROTOCOL,
                "measurement_scope": "hosted_api_client_observed",
                "native_hardware_claim": False,
            }
        else:
            t = copy.deepcopy(task)
        validate_external_input_safety(t.get("messages"), field=f"fixture.{t['id']}.messages")
        hosted_tasks.append(t)

    capability_count = sum(1 for t in hosted_tasks if t["category"] != "performance")
    perf_count = sum(1 for t in hosted_tasks if t["category"] == "performance")
    samples = sum(t.get("repetitions", 1) for t in hosted_tasks)
    dispatches = sum(
        (2 if t.get("scorer") == "multi_turn" else t.get("repetitions", 1))
        for t in hosted_tasks
    )
    fixture = {
        "fixture_id": "welp-hosted-baseline-1",
        "version": "1.0.0",
        "framework": FRAMEWORK_HOSTED,
        "methodology": METHODOLOGY_HOSTED_V1,
        "evaluation_family": EVALUATION_FAMILY,
        "parent_methodology": policy.METHODOLOGY_TEXT_V2,
        "parent_fixture_sha256": policy.TEXT_V2_CORE_FIXTURE_SHA256,
        "context_schedule": HOSTED_CONTEXT_SCHEDULE,
        "tool_correlation_contract": HOSTED_TOOL_CONTRACT,
        "completion_budget_contract": copy.deepcopy(HOSTED_CORE_EQUIVALENT_BUDGETS),
        "status": "PROSPECTIVE / FROZEN BEFORE OUTPUTS",
        "totals": {
            "tasks": len(hosted_tasks),
            "capability_identities": capability_count,
            "performance_workloads": perf_count,
            "response_samples": samples,
            "nominal_dispatches": dispatches,
        },
        "categories": {
            name: sum(1 for t in hosted_tasks if t["category"] == name)
            for name in baseline.CATEGORIES
        },
        "tasks": hosted_tasks,
    }
    digest = policy.digest(fixture)
    if verify_pin and HOSTED_V1_FIXTURE_SHA256 != "PENDING_PIN" and digest != HOSTED_V1_FIXTURE_SHA256:
        _fail("hosted_fixture", f"digest mismatch: got {digest}, expected {HOSTED_V1_FIXTURE_SHA256}")
    return fixture


def hosted_fixture_sha256() -> str:
    return policy.digest(load_hosted_fixture())


def hosted_advancement_eligibility(
    effective_scores: dict[str, dict],
    capabilities: dict[str, dict],
    fixture: dict | None = None,
) -> dict:
    """Evaluate future Hosted Advanced route eligibility using capability-witness/2 principles.

    - coding / reasoning / long-context: require complete measurement + witness pass.
    - tool-use: NEVER earned from textual proxies; requires QUALIFIED
      tool_result_association under hosted-tool-correlation/1 AND textual proxy passes.
    - agentic: explicitly DEFERRED for hosted APIs.
    """
    from . import advancement

    if fixture is None:
        fixture = load_hosted_fixture()
    by_cat: dict[str, list[str]] = {}
    for task in fixture["tasks"]:
        by_cat.setdefault(task["category"], []).append(task["id"])

    def _cap_state(name: str) -> str:
        raw = capabilities.get(name)
        if isinstance(raw, dict):
            return str(raw.get("state", "NOT_TESTED"))
        return str(raw or "NOT_TESTED")

    def _all_measured(ids: list[str]) -> bool:
        return bool(ids) and all(
            (effective_scores.get(uid) or {}).get("execution") == "VALID"
            for uid in ids
        )

    def _cat_map(route: str) -> str:
        return {
            "coding": "coding",
            "reasoning": "reasoning",
            "long-context": "context",
            "tool-use": "tool_use",
        }[route]

    decisions: dict[str, dict] = {}
    for route in ("coding", "reasoning", "long-context"):
        cat = _cat_map(route)
        ids = by_cat.get(cat, [])
        groups = advancement.resolve_witness_identities(advancement.WITNESSES[route], ids)
        if route == "long-context":
            # Map hosted-practical-context/1 8192-band witness task IDs
            mapped = []
            for grp in groups:
                mapped.append(tuple(re.sub(r"-v\d+-", "-hosted1-", uid) for uid in grp))
            groups = tuple(mapped)
        measured = _all_measured(ids)
        witness = advancement.witness_resolution(effective_scores, groups)
        if not measured:
            decisions[route] = {
                "route": f"hosted-advanced-{route}",
                "decision": "NOT_ELIGIBLE",
                "reason": f"category '{cat}' measurement coverage incomplete",
            }
        elif witness is True:
            decisions[route] = {
                "route": f"hosted-advanced-{route}",
                "decision": "ADVANCE_ELIGIBLE",
                "reason": f"capability-witness/2 prerequisites satisfied for hosted {route}",
            }
        elif witness is False:
            decisions[route] = {
                "route": f"hosted-advanced-{route}",
                "decision": "NOT_ELIGIBLE",
                "reason": f"required hosted {route} witness failed",
            }
        else:
            decisions[route] = {
                "route": f"hosted-advanced-{route}",
                "decision": "DEFERRED",
                "reason": f"required hosted {route} witness unresolved (indeterminate/budget-limited)",
            }

    # Hosted Advanced Tool Use requires genuine hosted-tool-correlation/1 qualification.
    tool_assoc_state = _cap_state("tool_result_association")
    proxy_ids = by_cat.get("tool_use", [])
    proxies_passed = bool(proxy_ids) and all(
        (effective_scores.get(uid) or {}).get("outcome") == "PASS" for uid in proxy_ids
    )
    if tool_assoc_state != "QUALIFIED":
        decisions["tool-use"] = {
            "route": "hosted-advanced-tool-use",
            "decision": "NOT_APPLICABLE" if tool_assoc_state == "UNSUPPORTED" else "NOT_ELIGIBLE",
            "reason": (
                f"tool_result_association state is {tool_assoc_state}; "
                "textual tool proxies never grant native/hosted tool advancement credit"
            ),
        }
    elif not proxies_passed:
        decisions["tool-use"] = {
            "route": "hosted-advanced-tool-use",
            "decision": "NOT_ELIGIBLE",
            "reason": "hosted tool correlation qualified, but baseline textual tool proxy prerequisites did not pass",
        }
    else:
        decisions["tool-use"] = {
            "route": "hosted-advanced-tool-use",
            "decision": "ADVANCE_ELIGIBLE",
            "reason": "hosted-tool-correlation/1 QUALIFIED and baseline tool proxy prerequisites satisfied",
        }

    decisions["agentic"] = {
        "route": "hosted-agentic",
        "decision": "DEFERRED",
        "reason": "hosted Agentic evaluation is explicitly deferred beyond hosted-baseline/1",
    }
    return {
        "methodology": "hosted-advancement-witness/1",
        "based_on": advancement.WITNESS_VERSION,
        "decisions": decisions,
    }
