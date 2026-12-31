"""Exact Decimal hosted pricing, defensible expenditure bounds, crash-safe ledger, and shared credit pools.

Implements ATT109 §13 + ATT109.1 Corrective Areas A, B, and E:
- Exact ``decimal.Decimal`` arithmetic (no binary floats anywhere in financial paths).
- Explicit separation of bound provenance & confidence classes:
  ``OBSERVED_USAGE``, ``PROVIDER_REPORTED_USAGE``, ``PLANNING_ESTIMATE``,
  ``CONSERVATIVE_OPERATIONAL_ESTIMATE``, ``DOCUMENTED_CONTRACTUAL_LIMIT``,
  ``INDEPENDENTLY_VERIFIED_BOUND``, ``PROVIDER_ENFORCED_LIMIT``, and
  ``UNKNOWN_MAXIMUM_EXPOSURE``. A byte-count heuristic is NEVER represented
  as a guaranteed mathematical upper bound.
- Explicit separation of the four independent expenditure protections:
  (1) provider-side prepaid account credit protection,
  (2) owner-authorized campaign cap,
  (3) owner-authorized per-request cap,
  (4) retained protected credit reserve (enforced across shared credit pools).
- Crash-safe state machine with explicit ``reserve`` -> ``dispatch_start`` ->
  (``settle`` | ``release_zero_charge`` | ``unresolved`` -> ``reconcile``)
  events, EOF-only incomplete-tail quarantine, authoritative ``ledger.jsonl``
  over mutable ``state.json``, and zero silent retries after uncertain dispatch.
- Optional cross-campaign filesystem credit-pool coordination
  (``authorization.credit_pool_path``) using ``fcntl.flock`` + ``fsync`` so
  concurrent independent processes/campaigns sharing one provider credit
  allowance cannot double-claim the same spendable balance or protected reserve.

Stdlib only; raises :class:`welp_next.policy.CheckError`.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import fcntl
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from . import hosted_policy, policy

ONE_MILLION = Decimal("1000000")
USD_QUANT = Decimal("0.000000000001")  # 1e-12 USD exact precision
PROTOCOL_INPUT_OVERHEAD_MARGIN = 256
SUITE_POOL_POLICY_SCHEMA = "welp.hosted-suite-pool-policy/1"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fail(field: str, message: str) -> None:
    raise policy.CheckError(f"{field}: {message}", field=field)


def _d(val: Any, field: str = "amount", *, allow_zero: bool = True) -> Decimal:
    return hosted_policy.parse_decimal(val, field, allow_zero=allow_zero)


def _is_nonneg_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val >= 0


def format_usd(amount: Decimal) -> str:
    """Format an exact Decimal USD amount cleanly without scientific notation."""
    q = amount.quantize(USD_QUANT, rounding=ROUND_HALF_UP)
    s = format(q, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def estimate_input_bound(
    request_body: dict,
    *,
    provider_counted_input_tokens: int | None = None,
    documented_max_input_tokens: int | None = None,
) -> dict:
    """Classify input-token bounds with explicit provenance and guarantee flags.

    Distinguishes:
    - ``INDEPENDENTLY_VERIFIED_BOUND`` when an authoritative provider token-count
      endpoint supplies an explicit input token count.
    - ``CONSERVATIVE_OPERATIONAL_ESTIMATE`` (UTF-8 payload bytes + 256 overhead
      margin): a practical operational pacing heuristic, explicitly marked
      ``operational_is_guaranteed_upper_bound: False`` because opaque remote
      providers may inject hidden system prompts, chat templates, tool schema
      expansion, or custom tokenization.
    - ``DOCUMENTED_CONTRACTUAL_LIMIT`` when the provider documents a maximum
      billable input context window (``documented_max_input_tokens``), versus
      ``UNKNOWN_MAXIMUM_EXPOSURE`` when no ceiling is documented.
    """
    raw = policy.canonical(request_body)
    utf8_bytes = len(raw)
    heuristic_bound = utf8_bytes + PROTOCOL_INPUT_OVERHEAD_MARGIN

    if provider_counted_input_tokens is not None:
        if not _is_nonneg_int(provider_counted_input_tokens):
            _fail("budget.input_bound", "provider_counted_input_tokens must be a non-negative integer")
        op_tokens = max(heuristic_bound, provider_counted_input_tokens)
        op_class = "INDEPENDENTLY_VERIFIED_BOUND"
        op_guaranteed = True
        op_basis = "max(utf8_bytes_plus_256_margin, provider_authoritative_token_count)"
    else:
        op_tokens = heuristic_bound
        op_class = "CONSERVATIVE_OPERATIONAL_ESTIMATE"
        op_guaranteed = False
        op_basis = (
            "utf8_bytes_plus_256_heuristic_not_a_guaranteed_upper_bound_for_opaque_providers"
        )

    if documented_max_input_tokens is not None:
        if not _is_nonneg_int(documented_max_input_tokens) or documented_max_input_tokens < 1:
            _fail("budget.input_bound", "documented_max_input_tokens must be a positive integer")
        contract_tokens: int | None = int(documented_max_input_tokens)
        contract_class = "DOCUMENTED_CONTRACTUAL_LIMIT"
    elif provider_counted_input_tokens is not None:
        contract_tokens = int(provider_counted_input_tokens)
        contract_class = "INDEPENDENTLY_VERIFIED_BOUND"
    else:
        contract_tokens = None
        contract_class = "UNKNOWN_MAXIMUM_EXPOSURE"

    return {
        "request_sha256": hashlib.sha256(raw).hexdigest(),
        "request_utf8_bytes": utf8_bytes,
        "operational_input_tokens": op_tokens,
        "operational_bound_class": op_class,
        "operational_is_guaranteed_upper_bound": op_guaranteed,
        "operational_basis": op_basis,
        # Kept as alias to operational_input_tokens for clean structured reporting;
        # always accompanied by explicit bound_class and guaranteed_upper_bound.
        "worst_case_input_tokens": op_tokens,
        "contractual_max_input_tokens": contract_tokens,
        "contractual_bound_class": contract_class,
    }


# Keep short alias for internal callers
estimate_worst_case_input_tokens = estimate_input_bound


def compute_charge(pricing: dict, usage: dict) -> dict:
    """Compute exact Decimal USD charge from validated provider usage.

    Enforces:
    - Non-negative integer token counts (booleans rejected).
    - ``total_tokens == prompt_tokens + completion_tokens`` when present.
    - ``cached_tokens <= prompt_tokens``.
    - ``reasoning_tokens <= completion_tokens`` when ``included_in_completion``
      (never double-billed).
    - Optional ``minimum_charge_usd`` floor when declared in pricing schedule.
    """
    hosted_policy.validate_pricing_schedule(pricing)
    if not isinstance(usage, dict):
        _fail("budget.usage", "usage object required")
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")
    total_tokens = usage.get("total_tokens")
    if not _is_nonneg_int(prompt_tokens) or not _is_nonneg_int(completion_tokens):
        _fail("budget.usage", "prompt_tokens and completion_tokens must be non-negative integers")
    if total_tokens is not None:
        if not _is_nonneg_int(total_tokens) or total_tokens != prompt_tokens + completion_tokens:
            _fail("budget.usage", "contradictory total_tokens != prompt_tokens + completion_tokens")

    cached_raw = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    if cached_raw is None and "cached_tokens" in usage:
        cached_raw = usage.get("cached_tokens")
    cached_tokens_reported = cached_raw is not None
    cached_tokens = cached_raw if cached_tokens_reported else 0
    if not _is_nonneg_int(cached_tokens):
        _fail("budget.usage", "cached_tokens must be a non-negative integer")
    if cached_tokens > prompt_tokens:
        _fail("budget.usage", "contradictory cached_tokens > prompt_tokens")

    reasoning_tokens = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    if reasoning_tokens is None:
        reasoning_tokens = usage.get("reasoning_tokens")
    if reasoning_tokens is not None and not _is_nonneg_int(reasoning_tokens):
        _fail("budget.usage", "reasoning_tokens must be a non-negative integer")

    in_rate = _d(pricing["input_per_million"], "pricing.input_per_million") / ONE_MILLION
    out_rate = _d(pricing["output_per_million"], "pricing.output_per_million") / ONE_MILLION
    cached_rate_raw = pricing.get("cached_input_per_million")
    cached_rate = (_d(cached_rate_raw, "pricing.cached_input_per_million") / ONE_MILLION
                   if cached_rate_raw is not None else in_rate)

    non_cached_input = prompt_tokens - cached_tokens
    input_usd = Decimal(non_cached_input) * in_rate
    cached_usd = Decimal(cached_tokens) * cached_rate
    output_usd = Decimal(completion_tokens) * out_rate

    reasoning_billing = pricing["reasoning_billing"]
    reasoning_usd = Decimal("0")
    if reasoning_billing == "included_in_completion":
        if reasoning_tokens is not None and reasoning_tokens > completion_tokens:
            _fail("budget.usage", "contradictory reasoning_tokens > completion_tokens for inclusive billing")
    elif reasoning_billing == "separate_rate":
        r_rate = _d(pricing["reasoning_per_million"], "pricing.reasoning_per_million") / ONE_MILLION
        if reasoning_tokens is None:
            _fail("budget.usage", "separate_rate reasoning billing requires provider reasoning_tokens count")
        reasoning_usd = Decimal(reasoning_tokens) * r_rate
    else:
        _fail("pricing.reasoning_billing", f"unsupported reasoning_billing {reasoning_billing!r}")

    extra_usd = Decimal("0")
    extra_breakdown: dict[str, str] = {}
    extra_rates = pricing.get("extra_rates") or {}
    extra_usage = usage.get("extra_billable") or {}
    if not isinstance(extra_usage, dict):
        _fail("budget.usage", "extra_billable must be an object")
    for k, qty in extra_usage.items():
        if k not in extra_rates:
            _fail("budget.usage", f"unpriced billable category {k!r}")
        q_dec = _d(qty, f"usage.extra_billable.{k}")
        r_dec = _d(extra_rates[k], f"pricing.extra_rates.{k}")
        cost = q_dec * r_dec
        extra_usd += cost
        extra_breakdown[k] = format_usd(cost)

    subtotal_usd = input_usd + cached_usd + output_usd + reasoning_usd + extra_usd
    min_charge_raw = pricing.get("minimum_charge_usd")
    min_charge = _d(min_charge_raw, "pricing.minimum_charge_usd") if min_charge_raw is not None else Decimal("0")
    total_usd = max(subtotal_usd, min_charge)
    return {
        "currency": "USD",
        "prompt_tokens": prompt_tokens,
        "non_cached_input_tokens": non_cached_input,
        "cached_tokens": cached_tokens,
        "cached_tokens_reported": cached_tokens_reported,
        "cached_tokens_provenance": (
            "PROVIDER_REPORTED" if cached_tokens_reported else "NOT_REPORTED_ASSUMED_ZERO_FOR_COST"
        ),
        "completion_tokens": completion_tokens,
        "reasoning_tokens": reasoning_tokens,
        "derived_non_reasoning_completion_tokens": (
            (completion_tokens - reasoning_tokens)
            if (reasoning_billing == "included_in_completion" and isinstance(reasoning_tokens, int))
            else None
        ),
        "reasoning_billing": reasoning_billing,
        "input_usd": format_usd(input_usd),
        "cached_input_usd": format_usd(cached_usd),
        "output_usd": format_usd(output_usd),
        "reasoning_usd": format_usd(reasoning_usd),
        "extra_usd": format_usd(extra_usd),
        "extra_breakdown": extra_breakdown,
        "minimum_charge_applied": total_usd > subtotal_usd,
        "total_usd": format_usd(total_usd),
        "provenance": "DERIVED",
        "usage_provenance": "PROVIDER_REPORTED_USAGE",
    }


def compute_worst_case_reserve(
    pricing: dict,
    request_body: dict,
    *,
    max_completion_tokens: int,
    max_reasoning_tokens: int | None = None,
    provider_counted_input_tokens: int | None = None,
    documented_max_input_tokens: int | None = None,
    documented_combined_context_tokens: int | None = None,
    provider_enforced_request_max_usd: str | None = None,
    extra_billable_worst_case: dict | None = None,
) -> dict:
    """Compute both operational reserve estimate and contractual/verified maximum ceiling.

    Never misrepresents a byte-count heuristic as a guaranteed mathematical
    upper bound:
    - ``operational_reserve_usd`` is the conservative operational estimate
      (``UTF-8 bytes + 256`` + full completion cap).
    - ``contractual_ceiling_usd`` is the exact provider-contractual maximum
      exposure:
      * When ``documented_combined_context_tokens`` is declared (e.g. Nipux's
        combined 262,144 input+output context limit), computes the exact global
        maximum of ``in * in_rate + out * out_rate`` subject to
        ``in + out <= combined_ctx`` and ``0 <= out <= max_completion_tokens``
        (plus separate reasoning / extra fees / minimum charge).
      * Otherwise when ``documented_max_input_tokens`` is declared, sums
        ``documented_max_input_tokens * in_rate + max_completion_tokens * out_rate``.
      * Otherwise when ``provider_enforced_request_max_usd`` is declared, uses
        that verified provider-enforced cap.
      * Otherwise ``None`` with ``contractual_bound_class == "UNKNOWN_MAXIMUM_EXPOSURE"``.
    """
    hosted_policy.validate_pricing_schedule(pricing)
    if not _is_nonneg_int(max_completion_tokens) or max_completion_tokens < 1:
        _fail("budget.reserve", "bounded positive max_completion_tokens required before dispatch")
    if pricing["reasoning_billing"] == "separate_rate":
        if not _is_nonneg_int(max_reasoning_tokens) or (max_reasoning_tokens or 0) < 1:
            _fail("budget.reserve", "separate_rate reasoning billing requires positive max_reasoning_tokens bound")

    doc_combined = (
        documented_combined_context_tokens
        if documented_combined_context_tokens is not None
        else pricing.get("documented_combined_context_tokens")
    )
    doc_max_in = (
        documented_max_input_tokens
        if documented_max_input_tokens is not None
        else pricing.get("documented_max_input_tokens")
    )
    input_est = estimate_input_bound(
        request_body,
        provider_counted_input_tokens=provider_counted_input_tokens,
        documented_max_input_tokens=doc_combined if doc_combined is not None else doc_max_in,
    )
    in_rate = _d(pricing["input_per_million"], "pricing.input_per_million") / ONE_MILLION
    cached_rate_raw = pricing.get("cached_input_per_million")
    cached_rate = (_d(cached_rate_raw, "pricing.cached_input_per_million") / ONE_MILLION
                   if cached_rate_raw is not None else in_rate)
    # Conservative financial bounds always use the maximum applicable input rate.
    max_in_rate = max(in_rate, cached_rate)
    out_rate = _d(pricing["output_per_million"], "pricing.output_per_million") / ONE_MILLION
    # Operational reserve assumes worst-case input rate (0% cache discount) and 100% completion cap usage.
    in_usd = Decimal(input_est["operational_input_tokens"]) * max_in_rate
    out_usd = Decimal(max_completion_tokens) * out_rate
    reason_usd = Decimal("0")
    if pricing["reasoning_billing"] == "separate_rate":
        r_rate = _d(pricing["reasoning_per_million"], "pricing.reasoning_per_million") / ONE_MILLION
        reason_usd = Decimal(max_reasoning_tokens or 0) * r_rate
    extra_usd = Decimal("0")
    extra_rates = pricing.get("extra_rates") or {}
    for k, qty in (extra_billable_worst_case or {}).items():
        if k not in extra_rates:
            _fail("budget.reserve", f"unpriced extra billable category {k!r}")
        extra_usd += _d(qty, f"extra.{k}") * _d(extra_rates[k], f"pricing.extra_rates.{k}")

    min_charge = (
        _d(pricing["minimum_charge_usd"], "pricing.minimum_charge_usd")
        if pricing.get("minimum_charge_usd") is not None else Decimal("0")
    )
    op_total = max(in_usd + out_usd + reason_usd + extra_usd, min_charge)

    # Contractual ceiling (strictly separate from heuristic operational estimate!)
    contractual_ceiling_usd: str | None = None
    contractual_bound_class = input_est["contractual_bound_class"]
    contractual_input_tokens: int | None = None
    contractual_output_tokens: int | None = None
    if provider_enforced_request_max_usd is not None:
        prov_cap = _d(provider_enforced_request_max_usd, "authorization.provider_enforced_request_max_usd", allow_zero=False)
        contractual_ceiling_usd = format_usd(prov_cap)
        contractual_bound_class = "PROVIDER_ENFORCED_LIMIT"
    elif doc_combined is not None:
        eff_comp = min(int(max_completion_tokens), int(doc_combined))
        doc_max_comp = pricing.get("documented_max_completion_tokens")
        if isinstance(doc_max_comp, int) and doc_max_comp > 0:
            eff_comp = min(eff_comp, doc_max_comp)
        rem_in = max(0, int(doc_combined) - eff_comp)
        # Global maximum over in + out <= doc_combined, 0 <= out <= eff_comp
        cand_max_out = Decimal(rem_in) * max_in_rate + Decimal(eff_comp) * out_rate
        cand_all_in = Decimal(int(doc_combined)) * max_in_rate
        if cand_max_out >= cand_all_in:
            base_c = cand_max_out
            contractual_input_tokens = rem_in
            contractual_output_tokens = eff_comp
        else:
            base_c = cand_all_in
            contractual_input_tokens = int(doc_combined)
            contractual_output_tokens = 0
        c_total = max(base_c + reason_usd + extra_usd, min_charge)
        contractual_ceiling_usd = format_usd(c_total)
        contractual_bound_class = "DOCUMENTED_CONTRACTUAL_LIMIT"
    elif input_est["contractual_max_input_tokens"] is not None:
        eff_comp = max_completion_tokens
        doc_max_comp = pricing.get("documented_max_completion_tokens")
        if isinstance(doc_max_comp, int) and doc_max_comp > 0:
            eff_comp = min(eff_comp, doc_max_comp)
        c_in = Decimal(input_est["contractual_max_input_tokens"]) * max_in_rate
        c_out = Decimal(eff_comp) * out_rate
        c_total = max(c_in + c_out + reason_usd + extra_usd, min_charge)
        contractual_ceiling_usd = format_usd(c_total)
        contractual_input_tokens = int(input_est["contractual_max_input_tokens"])
        contractual_output_tokens = int(eff_comp)

    guaranteed = bool(
        input_est["operational_is_guaranteed_upper_bound"]
        or contractual_bound_class in ("INDEPENDENTLY_VERIFIED_BOUND", "PROVIDER_ENFORCED_LIMIT")
    )
    return {
        **input_est,
        "max_completion_tokens": max_completion_tokens,
        "max_reasoning_tokens": max_reasoning_tokens,
        "worst_case_input_usd": format_usd(in_usd),
        "worst_case_output_usd": format_usd(out_usd),
        "worst_case_reasoning_usd": format_usd(reason_usd),
        "worst_case_extra_usd": format_usd(extra_usd),
        "operational_reserve_usd": format_usd(op_total),
        "worst_case_usd": format_usd(op_total),
        "bound_class": input_est["operational_bound_class"],
        "guaranteed_upper_bound": guaranteed,
        "contractual_ceiling_usd": contractual_ceiling_usd,
        "contractual_bound_class": contractual_bound_class,
        "contractual_input_tokens": contractual_input_tokens,
        "contractual_output_tokens": contractual_output_tokens,
    }


def effective_spendable_limit(authorization: dict, *, observed_external_balance_usd: Decimal | None = None) -> Decimal:
    camp_max = _d(authorization["campaign_max_usd"], "authorization.campaign_max_usd")
    credit = _d(authorization["credit_allowance_usd"], "authorization.credit_allowance_usd")
    reserve = _d(authorization["protected_reserve_usd"], "authorization.protected_reserve_usd")
    effective_credit = min(credit, observed_external_balance_usd) if observed_external_balance_usd is not None else credit
    credit_spendable = effective_credit - reserve
    if credit_spendable <= 0:
        _fail("authorization", "available credit minus protected_reserve_usd leaves no spendable budget")
    return min(camp_max, credit_spendable)


def _derive_enforcement_bound_class(
    authorization: dict,
    pricing: dict | None = None,
    *,
    evidence_kind: str | None = None,
    reservations: dict[str, dict] | None = None,
    model: dict | None = None,
) -> tuple[str, str, list[str], bool]:
    """Derive active financial protection bound class from ledger evidence or validated contract.

    Returns ``(bound_class, derivation_source, enforced_bases, consistent)``.
    Never hard-codes ``CONSERVATIVE_OPERATIONAL_ESTIMATE`` when contractual or
    provider-enforced reservations actually governed dispatch.
    """
    if reservations:
        bases = sorted({
            str(rec.get("reservation_basis") or rec.get("bound_class") or "UNKNOWN_MAXIMUM_EXPOSURE")
            for rec in reservations.values()
        })
        if len(bases) == 1:
            return bases[0], "ledger_reservations", bases, True
        return "MIXED_RESERVATION_BOUNDS", "ledger_reservations", bases, False

    strict_credit_hosted = (
        evidence_kind == "HOSTED_API" and bool(authorization.get("credit_only_required"))
    )
    use_contractual = authorization.get("use_contractual_reservation")
    if strict_credit_hosted:
        use_contractual = True
    elif use_contractual is None:
        if evidence_kind is not None:
            use_contractual = (evidence_kind == "HOSTED_API")
        else:
            use_contractual = bool(
                authorization.get("provider_enforced_request_max_usd") is not None
                or (isinstance(pricing, dict) and (
                    pricing.get("documented_combined_context_tokens") is not None
                    or pricing.get("documented_max_input_tokens") is not None
                ))
            )

    if use_contractual:
        if authorization.get("provider_enforced_request_max_usd") is not None:
            return "PROVIDER_ENFORCED_LIMIT", "profile_contract", ["PROVIDER_ENFORCED_LIMIT"], True
        has_doc_cap = isinstance(pricing, dict) and (
            pricing.get("documented_combined_context_tokens") is not None
            or pricing.get("documented_max_input_tokens") is not None
        )
        if not has_doc_cap and isinstance(model, dict):
            adv_ctx = model.get("advertised_context_tokens") or {}
            has_doc_cap = (
                isinstance(adv_ctx.get("value"), int)
                and adv_ctx.get("provenance") in ("PROVIDER_REPORTED", "INDEPENDENTLY_VERIFIED")
            )
        if has_doc_cap:
            return "DOCUMENTED_CONTRACTUAL_LIMIT", "profile_contract", ["DOCUMENTED_CONTRACTUAL_LIMIT"], True
        if not strict_credit_hosted and authorization.get("allow_operational_estimate_bounds", False):
            return "CONSERVATIVE_OPERATIONAL_ESTIMATE", "profile_contract", ["CONSERVATIVE_OPERATIONAL_ESTIMATE"], True
        return "UNKNOWN_MAXIMUM_EXPOSURE", "profile_contract", ["UNKNOWN_MAXIMUM_EXPOSURE"], True

    return "CONSERVATIVE_OPERATIONAL_ESTIMATE", "profile_contract", ["CONSERVATIVE_OPERATIONAL_ESTIMATE"], True


def describe_expenditure_protections(
    authorization: dict,
    pricing: dict | None = None,
    *,
    evidence_kind: str | None = None,
    reservations: dict[str, dict] | None = None,
    model: dict | None = None,
) -> dict:
    """Explicitly distinguish the four independent financial protection layers."""
    prepaid = authorization.get("provider_prepaid_enforcement") or {}
    verified = bool(prepaid.get("verified"))
    enforced_class, source, bases, consistent = _derive_enforcement_bound_class(
        authorization,
        pricing,
        evidence_kind=evidence_kind,
        reservations=reservations,
        model=model,
    )
    return {
        "account_credit_ceiling": {
            "control": "provider_prepaid_enforcement",
            "verified": verified,
            "bound_class": "PROVIDER_ENFORCED_LIMIT" if verified else "UNKNOWN_MAXIMUM_EXPOSURE",
            "protects": "prevents debt/overdraft beyond provider prepaid balance",
            "enforces_campaign_cap": False,
            "enforces_per_request_cap": False,
            "enforces_protected_reserve": False,
        },
        "campaign_limit": {
            "control": "client_atomic_ledger",
            "limit_usd": str(authorization["campaign_max_usd"]),
            "bound_class": enforced_class,
            "derivation_source": source,
            "enforced_bases": bases,
            "consistent": consistent,
            "protects": "enforces owner-authorized campaign ceiling via pre-dispatch reservations",
        },
        "per_request_limit": {
            "control": "client_pre_dispatch_gate",
            "limit_usd": str(authorization["per_request_max_usd"]),
            "bound_class": enforced_class,
            "derivation_source": source,
            "enforced_bases": bases,
            "consistent": consistent,
            "protects": "blocks individual requests whose reserve exceeds per_request_max_usd",
        },
        "protected_credit_reserve": {
            "control": "shared_credit_pool_ledger" if authorization.get("credit_pool_path") else "single_campaign_ledger",
            "reserve_usd": str(authorization["protected_reserve_usd"]),
            "shared_pool_configured": bool(authorization.get("credit_pool_path")),
            "limitation": (
                "Unannounced concurrent spend outside WELP on the same provider account "
                "cannot be observed between explicit balance observations."
            ),
        },
    }


def _fsync_append_jsonl(path: Path, event: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = (json.dumps(event, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_APPEND, 0o600)
    try:
        os.write(fd, line)
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.tmp"
    raw = (json.dumps(payload, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("utf-8")
    fd = os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    try:
        os.write(fd, raw)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)


def _quarantine_incomplete_tail(ledger_path: Path, quarantine_path: Path) -> dict | None:
    """Detect and quarantine an EOF-only incomplete final line after an unclean crash.

    NEVER repairs mid-file corruption (which always fails closed).
    """
    if not ledger_path.is_file():
        return None
    raw = ledger_path.read_bytes()
    if not raw or raw.endswith(b"\n"):
        # Check if last non-empty line is valid JSON; if invalid JSON WITH newline, fail closed!
        return None
    last_nl = raw.rfind(b"\n")
    tail = raw[last_nl + 1:]
    try:
        json.loads(tail.decode("utf-8"))
        # Complete valid JSON missing only trailing newline -> normalize newline safely
        with ledger_path.open("ab") as fh:
            fh.write(b"\n")
            fh.flush()
            os.fsync(fh.fileno())
        return None
    except Exception:
        # Genuine incomplete trailing write at EOF (crash mid-write) -> quarantine & truncate!
        prefix = raw[: last_nl + 1] if last_nl >= 0 else b""
        fd = os.open(ledger_path, os.O_WRONLY | os.O_TRUNC, 0o600)
        try:
            if prefix:
                os.write(fd, prefix)
            os.fsync(fd)
        finally:
            os.close(fd)
        record = {
            "recovered_utc": _now(),
            "ledger_path": str(ledger_path),
            "truncated_bytes": len(tail),
            "tail_sha256": hashlib.sha256(tail).hexdigest(),
            "action": "quarantined_incomplete_eof_tail_and_truncated",
        }
        _atomic_write_json(quarantine_path, record)
        return record


def initialize_shared_suite_pool(
    pool_dir: Path,
    *,
    suite_authorization_ref: str,
    suite_max_usd: str,
    per_request_max_usd: str,
    max_requests: int,
    credit_allowance_usd: str,
    protected_reserve_usd: str,
    minimum_starting_credit_usd: str | None = None,
    forbidden_authorization_refs: tuple[str, ...] | list[str] = (),
) -> dict:
    """Atomically initialize an immutable shared suite financial authorization pool (ATT115 Stage A3).

    Binds one combined monetary ceiling (``suite_max_usd``), one per-request cap
    (``per_request_max_usd``), one shared billable request ceiling
    (``max_requests``), one credit allowance + protected reserve, and one
    ``suite_authorization_ref`` into BOTH ``pool-policy.json`` and an immutable
    ``pool_init`` genesis event in ``pool-ledger.jsonl``. Refuses re-initializing
    an existing pool with altered limits (preventing state rollback or limit
    inflation across independently created continuation campaigns).
    """
    if not isinstance(suite_authorization_ref, str) or not suite_authorization_ref.strip():
        _fail("budget.suite_pool", "non-empty suite_authorization_ref required")
    norm_ref = suite_authorization_ref.strip()
    forb = {str(x).strip().lower() for x in forbidden_authorization_refs if str(x).strip()}
    if norm_ref.lower() in forb:
        _fail(
            "budget.suite_pool",
            f"suite_authorization_ref {norm_ref!r} matches a forbidden/expired historical authorization",
        )
    s_max = _d(suite_max_usd, "suite_pool.suite_max_usd", allow_zero=False)
    req_max = _d(per_request_max_usd, "suite_pool.per_request_max_usd", allow_zero=False)
    credit = _d(credit_allowance_usd, "suite_pool.credit_allowance_usd", allow_zero=False)
    reserve = _d(protected_reserve_usd, "suite_pool.protected_reserve_usd", allow_zero=True)
    if req_max > s_max:
        _fail("budget.suite_pool", "per_request_max_usd cannot exceed suite_max_usd")
    if reserve >= credit:
        _fail("budget.suite_pool", "protected_reserve_usd must be strictly less than credit_allowance_usd")
    if s_max > (credit - reserve):
        _fail(
            "budget.suite_pool",
            f"suite_max_usd (${format_usd(s_max)}) exceeds available credit above protected reserve (${format_usd(credit - reserve)})",
        )
    if not _is_nonneg_int(max_requests) or max_requests < 1:
        _fail("budget.suite_pool", "positive integer max_requests required")
    min_start = (
        format_usd(_d(minimum_starting_credit_usd, "suite_pool.minimum_starting_credit_usd", allow_zero=False))
        if minimum_starting_credit_usd is not None else format_usd(credit)
    )

    pdir = hosted_policy.validate_credit_pool_path(str(pool_dir), field="budget.suite_pool.pool_dir")
    pdir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(pdir, 0o700)
    except OSError:
        pass
    lock_path = pdir / "pool.lock"
    ledger_path = pdir / "pool-ledger.jsonl"
    policy_path = pdir / "pool-policy.json"

    pol_body = {
        "schema": SUITE_POOL_POLICY_SCHEMA,
        "suite_authorization_ref": norm_ref,
        "suite_max_usd": format_usd(s_max),
        "per_request_max_usd": format_usd(req_max),
        "max_requests": int(max_requests),
        "credit_allowance_usd": format_usd(credit),
        "protected_reserve_usd": format_usd(reserve),
        "minimum_starting_credit_usd": min_start,
        "forbidden_authorization_refs": sorted(forb),
    }
    pol_sha = policy.digest(pol_body)
    full_pol = {**pol_body, "policy_sha256": pol_sha}

    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        if policy_path.is_file():
            existing = json.loads(policy_path.read_text(encoding="utf-8"))
            if existing.get("policy_sha256") != pol_sha:
                _fail(
                    "budget.suite_pool",
                    "existing shared suite pool policy differs; cannot overwrite or inflate active suite authorization",
                )
            return existing
        if ledger_path.is_file() and ledger_path.read_text(encoding="utf-8").strip():
            _fail(
                "budget.suite_pool",
                "pool-ledger.jsonl already has events without matching pool-policy.json; refusing rollback/re-init",
            )
        _atomic_write_json(policy_path, full_pol)
        _fsync_append_jsonl(ledger_path, {
            "event": "pool_init",
            "utc": _now(),
            "policy": pol_body,
            "policy_sha256": pol_sha,
        })
        return full_pol
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def reconstruct_credit_pool(
    pool_ledger_path: Path,
    authorization: dict,
    *,
    pool_policy: dict | None = None,
) -> dict:
    """Reconstruct shared multi-campaign credit pool totals & suite limits from pool-ledger.jsonl."""
    credit = _d(authorization["credit_allowance_usd"], "authorization.credit_allowance_usd")
    protected = _d(authorization["protected_reserve_usd"], "authorization.protected_reserve_usd")
    entries: dict[str, dict] = {}
    observed_balances: list[dict] = []
    genesis_policy: dict | None = None
    genesis_sha: str | None = None
    first_event_seen = False

    if pool_ledger_path.is_file():
        for lineno, raw_line in enumerate(pool_ledger_path.read_text(encoding="utf-8").splitlines(), 1):
            if not raw_line.strip():
                continue
            try:
                ev = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                _fail("budget.pool_ledger", f"corrupt JSON on line {lineno}: {exc}")
            kind = ev.get("event")
            if kind == "pool_init":
                if genesis_policy is not None:
                    _fail("budget.pool_ledger", f"duplicate pool_init event on line {lineno}")
                if first_event_seen:
                    _fail("budget.pool_ledger", f"pool_init genesis event must appear first (found on line {lineno})")
                pol = ev.get("policy")
                psha = ev.get("policy_sha256")
                if not isinstance(pol, dict) or policy.digest(pol) != psha:
                    _fail("budget.pool_ledger", f"corrupt pool_init policy digest on line {lineno}")
                genesis_policy = pol
                genesis_sha = psha
                first_event_seen = True
                continue
            first_event_seen = True
            if kind == "external_balance_observation":
                bal = _d(ev.get("observed_balance_usd"), f"pool[{lineno}].observed_balance_usd")
                observed_balances.append({
                    "utc": ev.get("utc"),
                    "observed_balance_usd": format_usd(bal),
                    "observed_by": ev.get("observed_by"),
                    "note": ev.get("note"),
                    "committed_at_observation_usd": ev.get("committed_at_observation_usd", "0"),
                })
                continue
            key = f"{ev.get('campaign_id')}::{ev.get('reservation_id')}"
            if kind == "reserve":
                if key in entries:
                    _fail("budget.pool_ledger", f"duplicate pool reservation {key!r} on line {lineno}")
                entries[key] = {
                    "campaign_id": ev.get("campaign_id"),
                    "reservation_id": ev.get("reservation_id"),
                    "status": "RESERVED",
                    "reserved_usd": format_usd(_d(ev.get("reserved_usd"), f"pool[{lineno}].reserved_usd")),
                    "settled_usd": None,
                }
            elif kind == "dispatch_start":
                rec = entries.get(key)
                if rec is None or rec["status"] != "RESERVED":
                    _fail("budget.pool_ledger", f"invalid dispatch_start for {key!r} on line {lineno}")
                rec["status"] = "DISPATCHED"
            elif kind == "settle":
                rec = entries.get(key)
                if rec is None or rec["status"] not in ("RESERVED", "DISPATCHED"):
                    _fail("budget.pool_ledger", f"invalid settle for {key!r} on line {lineno}")
                rec["status"] = "SETTLED"
                rec["settled_usd"] = format_usd(_d(ev.get("settled_usd"), f"pool[{lineno}].settled_usd"))
            elif kind == "unresolved":
                rec = entries.get(key)
                if rec is None or rec["status"] not in ("RESERVED", "DISPATCHED"):
                    _fail("budget.pool_ledger", f"invalid unresolved for {key!r} on line {lineno}")
                rec["status"] = "UNRESOLVED"
            elif kind == "release_zero_charge":
                rec = entries.get(key)
                if rec is None or rec["status"] not in ("RESERVED", "DISPATCHED"):
                    _fail("budget.pool_ledger", f"invalid release_zero_charge for {key!r} on line {lineno}")
                rec["status"] = "RELEASED_ZERO_CHARGE"
                rec["settled_usd"] = "0"
            elif kind == "reconcile":
                rec = entries.get(key)
                if rec is None or rec["status"] not in ("UNRESOLVED", "DISPATCHED"):
                    _fail("budget.pool_ledger", f"invalid reconcile for {key!r} on line {lineno}")
                rec["status"] = "RECONCILED"
                rec["settled_usd"] = format_usd(_d(ev.get("settled_usd"), f"pool[{lineno}].settled_usd"))
            else:
                _fail("budget.pool_ledger", f"unknown event {kind!r} on line {lineno}")

    # Cross-check supplied/on-disk pool_policy against immutable pool_init genesis event (ATT116 Stage A3)
    disk_pol_path = pool_ledger_path.parent / "pool-policy.json"
    checked_pol = pool_policy
    if checked_pol is None and disk_pol_path.is_file():
        try:
            checked_pol = json.loads(disk_pol_path.read_text(encoding="utf-8"))
        except Exception as exc:
            _fail("budget.pool_policy_tampered", f"unreadable pool-policy.json: {exc}")

    # An initialized suite pool (schema == SUITE_POOL_POLICY_SCHEMA) MUST have a matching pool_init genesis event!
    if isinstance(checked_pol, dict) and checked_pol.get("schema") == SUITE_POOL_POLICY_SCHEMA:
        if not pool_ledger_path.is_file():
            _fail(
                "budget.pool_ledger_missing_genesis",
                "pool-ledger.jsonl is missing for initialized suite pool (pool-policy.json exists without genesis ledger)",
            )
        if genesis_sha is None:
            _fail(
                "budget.pool_ledger_missing_genesis",
                "pool-ledger.jsonl is missing required pool_init genesis event for initialized suite pool",
            )
        pol_body_cmp = {k: v for k, v in checked_pol.items() if k != "policy_sha256"}
        if checked_pol.get("policy_sha256") != genesis_sha or policy.digest(pol_body_cmp) != genesis_sha:
            _fail(
                "budget.pool_policy_tampered",
                "pool-policy.json disagrees with immutable pool_init genesis digest in pool-ledger.jsonl",
            )

    eff_pol = genesis_policy
    if pool_policy is not None:
        if genesis_sha is not None:
            pol_body_cmp = {k: v for k, v in pool_policy.items() if k != "policy_sha256"}
            if pool_policy.get("policy_sha256") != genesis_sha or policy.digest(pol_body_cmp) != genesis_sha:
                _fail(
                    "budget.pool_policy_tampered",
                    "pool-policy.json disagrees with immutable pool_init genesis digest in pool-ledger.jsonl",
                )
        if eff_pol is None:
            eff_pol = pool_policy
    elif genesis_sha is not None:
        if not disk_pol_path.is_file():
            _fail("budget.pool_policy_tampered", "pool-policy.json missing for initialized suite pool")
        disk_pol = json.loads(disk_pol_path.read_text(encoding="utf-8"))
        disk_body_cmp = {k: v for k, v in disk_pol.items() if k != "policy_sha256"}
        if disk_pol.get("policy_sha256") != genesis_sha or policy.digest(disk_body_cmp) != genesis_sha:
            _fail("budget.pool_policy_tampered", "on-disk pool-policy.json disagrees with immutable pool_init digest")
    elif eff_pol is None and checked_pol is not None:
        eff_pol = checked_pol

    if eff_pol is not None:
        if eff_pol.get("credit_allowance_usd") is not None:
            credit = min(credit, _d(eff_pol["credit_allowance_usd"], "pool_policy.credit_allowance_usd"))
        if eff_pol.get("protected_reserve_usd") is not None:
            protected = max(protected, _d(eff_pol["protected_reserve_usd"], "pool_policy.protected_reserve_usd"))

    suite_max_usd_dec: Decimal | None = None
    suite_per_req_dec: Decimal | None = None
    suite_max_req: int | None = None
    suite_auth_ref: str | None = None
    if eff_pol is not None:
        if eff_pol.get("suite_max_usd") is not None:
            suite_max_usd_dec = _d(eff_pol["suite_max_usd"], "pool_policy.suite_max_usd")
        if eff_pol.get("per_request_max_usd") is not None:
            suite_per_req_dec = _d(eff_pol["per_request_max_usd"], "pool_policy.per_request_max_usd")
        if eff_pol.get("max_requests") is not None:
            suite_max_req = int(eff_pol["max_requests"])
        if eff_pol.get("suite_authorization_ref") is not None:
            suite_auth_ref = str(eff_pol["suite_authorization_ref"])

    settled = sum((_d(r["settled_usd"]) for r in entries.values() if r["status"] in ("SETTLED", "RECONCILED")), Decimal("0"))
    outstanding = sum((_d(r["reserved_usd"]) for r in entries.values() if r["status"] in ("RESERVED", "DISPATCHED")), Decimal("0"))
    unresolved = sum((_d(r["reserved_usd"]) for r in entries.values() if r["status"] == "UNRESOLVED"), Decimal("0"))
    committed = settled + outstanding + unresolved

    effective_pool_ceiling = credit - protected
    if suite_max_usd_dec is not None:
        effective_pool_ceiling = min(effective_pool_ceiling, suite_max_usd_dec)

    if observed_balances:
        latest = observed_balances[-1]
        obs_bal = _d(latest["observed_balance_usd"])
        committed_at_obs = _d(latest["committed_at_observation_usd"])
        spend_since_obs = max(Decimal("0"), committed - committed_at_obs)
        remaining_from_obs = obs_bal - protected - spend_since_obs
        remaining_pool = min(effective_pool_ceiling - committed, remaining_from_obs)
    else:
        remaining_pool = effective_pool_ceiling - committed

    req_count = len(entries)
    rem_requests = (suite_max_req - req_count) if suite_max_req is not None else None
    unresolved_ids = sorted(k for k, r in entries.items() if r["status"] == "UNRESOLVED")
    participants = sorted({str(r["campaign_id"]) for r in entries.values() if r.get("campaign_id")})

    return {
        "currency": "USD",
        "policy_sha256": genesis_sha,
        "suite_authorization_ref": suite_auth_ref,
        "suite_max_usd": format_usd(suite_max_usd_dec) if suite_max_usd_dec is not None else None,
        "suite_per_request_max_usd": format_usd(suite_per_req_dec) if suite_per_req_dec is not None else None,
        "pool_max_requests": suite_max_req,
        "pool_request_count": req_count,
        "pool_remaining_requests": rem_requests,
        "credit_allowance_usd": format_usd(credit),
        "protected_reserve_usd": format_usd(protected),
        "pool_spendable_limit_usd": format_usd(effective_pool_ceiling),
        "pool_settled_usd": format_usd(settled),
        "pool_outstanding_reserved_usd": format_usd(outstanding),
        "pool_unresolved_usd": format_usd(unresolved),
        "pool_unresolved_ids": unresolved_ids,
        "pool_committed_usd": format_usd(committed),
        "pool_remaining_spendable_usd": format_usd(remaining_pool),
        "participants": participants,
        "observed_balances": observed_balances,
        "entries": entries,
    }


def verify_campaign_pool_consistency(
    campaign_id: str,
    campaign_ledger_path: Path,
    pool_ledger_path: Path,
    authorization: dict,
    pricing: dict,
    *,
    pool_policy: dict | None = None,
) -> dict:
    """Verify bidirectional consistency between a campaign ledger and its shared credit pool (ATT116 Stage A3).

    Detects:
    - A campaign settlement or reservation missing from ``pool-ledger.jsonl``.
    - A shared pool entry for ``campaign_id`` missing from the campaign's ``ledger.jsonl``.
    - Status or amount discrepancies between the two ledgers for the same ``reservation_id``.
    """
    camp_st = reconstruct_ledger(campaign_ledger_path, authorization, pricing)
    pool_st = reconstruct_credit_pool(pool_ledger_path, authorization, pool_policy=pool_policy)
    camp_res = camp_st.get("reservations") or {}
    is_probe_ledger = any(str(k).startswith("continuity-probe-") for k in camp_res)
    pool_for_camp = {
        rec["reservation_id"]: rec
        for rec in (pool_st.get("entries") or {}).values()
        if rec.get("campaign_id") == campaign_id
        and (is_probe_ledger or not str(rec.get("reservation_id", "")).startswith("continuity-probe-"))
    }

    missing_in_pool = sorted(set(camp_res) - set(pool_for_camp))
    if missing_in_pool:
        _fail(
            "budget.pool_campaign_mismatch",
            f"shared pool ledger is missing {len(missing_in_pool)} reservation(s) recorded in campaign "
            f"{campaign_id!r}: {missing_in_pool[:5]}",
        )
    missing_in_campaign = sorted(set(pool_for_camp) - set(camp_res))
    if missing_in_campaign:
        _fail(
            "budget.pool_campaign_mismatch",
            f"campaign ledger {campaign_id!r} is missing {len(missing_in_campaign)} reservation(s) "
            f"recorded in shared pool ledger: {missing_in_campaign[:5]}",
        )
    for rid, crec in camp_res.items():
        prec = pool_for_camp[rid]
        if crec.get("status") != prec.get("status"):
            _fail(
                "budget.pool_campaign_mismatch",
                f"status mismatch on {campaign_id}::{rid}: campaign={crec.get('status')!r} != pool={prec.get('status')!r}",
            )
        if _d(crec["reserved_usd"]) != _d(prec["reserved_usd"]):
            _fail(
                "budget.pool_campaign_mismatch",
                f"reserved_usd mismatch on {campaign_id}::{rid}: campaign={crec['reserved_usd']} != pool={prec['reserved_usd']}",
            )
        if crec.get("status") in ("SETTLED", "RECONCILED"):
            if _d(crec["settled_usd"]) != _d(prec["settled_usd"]):
                _fail(
                    "budget.pool_campaign_mismatch",
                    f"settled_usd mismatch on {campaign_id}::{rid}: campaign={crec['settled_usd']} != pool={prec['settled_usd']}",
                )
    return {
        "consistent": True,
        "campaign_id": campaign_id,
        "checked_reservations": len(camp_res),
        "campaign_settled_usd": camp_st["settled_usd"],
        "pool_settled_usd": pool_st["pool_settled_usd"],
    }


class ExpenditureLedger:
    """Atomic, file-locked, crash-recoverable hosted expenditure ledger.

    ``ledger.jsonl`` is strictly authoritative over mutable ``state.json``.
    Optionally coordinates with a shared multi-campaign credit pool at
    ``authorization.credit_pool_path`` using strict lock ordering
    (pool lock -> campaign lock) to prevent deadlock across independent OS processes.
    """

    def __init__(self, ledger_dir: Path, profile: dict):
        hosted_policy.validate_hosted_profile(profile)
        self.dir = Path(ledger_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.dir, 0o700)
        except OSError:
            pass
        self.lock_path = self.dir / "budget.lock"
        self.ledger_path = self.dir / "ledger.jsonl"
        self.state_path = self.dir / "state.json"
        self.quarantine_path = self.dir / "corrupt-tail-recovery.json"
        self.auth_snapshot_path = self.dir / "authorization-snapshot.json"
        self.pricing_snapshot_path = self.dir / "pricing-snapshot.json"
        self.profile = profile
        self.campaign_id = profile["campaign_id"]
        self.pricing = profile["pricing"]
        self.authorization = profile["authorization"]
        self.evidence_kind = profile["evidence_kind"]
        self.spendable_limit = effective_spendable_limit(self.authorization)
        self.per_request_max = _d(self.authorization["per_request_max_usd"], "authorization.per_request_max_usd")
        self.max_requests = int(self.authorization["max_requests"])

        pool_raw = self.authorization.get("credit_pool_path")
        self.pool_dir = (
            hosted_policy.validate_credit_pool_path(pool_raw, field="authorization.credit_pool_path")
            if pool_raw else None
        )
        if self.pool_dir is not None:
            self.pool_dir.mkdir(parents=True, exist_ok=True)
            try:
                os.chmod(self.pool_dir, 0o700)
            except OSError:
                pass
            self.pool_lock_path = self.pool_dir / "pool.lock"
            self.pool_ledger_path = self.pool_dir / "pool-ledger.jsonl"
            self.pool_quarantine_path = self.pool_dir / "pool-corrupt-tail-recovery.json"
            self.pool_policy_path = self.pool_dir / "pool-policy.json"
        else:
            self.pool_lock_path = None
            self.pool_ledger_path = None
            self.pool_quarantine_path = None
            self.pool_policy_path = None

    def _with_locks(self, fn):
        """Acquire locks in deterministic order: optional shared pool lock -> campaign lock."""
        pool_fd = None
        if self.pool_lock_path is not None:
            pool_fd = os.open(self.pool_lock_path, os.O_CREAT | os.O_RDWR, 0o600)
            fcntl.flock(pool_fd, fcntl.LOCK_EX)
        camp_fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(camp_fd, fcntl.LOCK_EX)
            return fn()
        finally:
            try:
                fcntl.flock(camp_fd, fcntl.LOCK_UN)
            finally:
                os.close(camp_fd)
            if pool_fd is not None:
                try:
                    fcntl.flock(pool_fd, fcntl.LOCK_UN)
                finally:
                    os.close(pool_fd)

    def _append_event(self, event: dict, *, pool_event: dict | None = None) -> None:
        _fsync_append_jsonl(self.ledger_path, event)
        if self.pool_ledger_path is not None and pool_event is not None:
            _fsync_append_jsonl(self.pool_ledger_path, pool_event)

    def _write_state(self, state: dict) -> None:
        _atomic_write_json(self.state_path, state)

    def state(self) -> dict:
        def _op():
            st = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            if self.pool_ledger_path is not None:
                st["credit_pool"] = reconstruct_credit_pool(self.pool_ledger_path, self.authorization)
            return st
        return self._with_locks(_op)

    def recover_after_crash(self, *, evidence_root: Path | None = None) -> dict:
        """Safe crash recovery: quarantine incomplete EOF tail, resolve orphaned entries.

        - Incomplete non-newline EOF tail -> quarantined & truncated (mid-file corruption fails closed).
        - ``RESERVED`` (crash before ``dispatch_start`` -> never transmitted) -> released as zero charge.
        - ``DISPATCHED`` (crash during/after transmission):
          * If retained valid ``exchange.json`` + ``usage.json`` exists for that reservation -> settled once.
          * Otherwise -> marked ``UNRESOLVED`` (full reserve locked, ``auto_retry_allowed: False``).
        - Rebuilds mutable ``state.json`` from authoritative ``ledger.jsonl``.
        """
        def _op():
            tail_rec = _quarantine_incomplete_tail(self.ledger_path, self.quarantine_path)
            pool_tail = (
                _quarantine_incomplete_tail(self.pool_ledger_path, self.pool_quarantine_path)
                if self.pool_ledger_path is not None else None
            )
            st = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            actions: list[dict] = []

            for rid, rec in list(st["reservations"].items()):
                if rec["status"] == "RESERVED":
                    ev = {
                        "event": "release_zero_charge",
                        "utc": _now(),
                        "reservation_id": rid,
                        "reason": "crash_before_transmission",
                        "settlement_basis": "crash_before_transmission",
                        "provenance": "MEASURED",
                        "http_status": None,
                    }
                    pev = {"event": "release_zero_charge", "utc": ev["utc"], "campaign_id": self.campaign_id, "reservation_id": rid}
                    self._append_event(ev, pool_event=pev)
                    actions.append({"reservation_id": rid, "from": "RESERVED", "to": "RELEASED_ZERO_CHARGE"})
                elif rec["status"] == "DISPATCHED":
                    # Check if a completed valid exchange with usage was already written to disk before crash
                    retained = self._find_retained_exchange(evidence_root, rid, rec.get("unit_id"))
                    if retained is not None and retained.get("ok") and retained.get("usage"):
                        charge = compute_charge(self.pricing, retained["usage"])
                        ev = {
                            "event": "settle",
                            "utc": _now(),
                            "reservation_id": rid,
                            "provider_request_id": retained.get("provider_request_id"),
                            "usage": retained["usage"],
                            "charge": charge,
                            "estimated_usd": charge["total_usd"],
                            "provider_confirmed_usd": None,
                            "settled_usd": charge["total_usd"],
                            "charge_provenance": "DERIVED",
                            "exceeded_reservation": _d(charge["total_usd"]) > _d(rec["reserved_usd"]),
                            "recovered_from_retained_exchange": True,
                        }
                        pev = {
                            "event": "settle", "utc": ev["utc"], "campaign_id": self.campaign_id,
                            "reservation_id": rid, "settled_usd": charge["total_usd"],
                        }
                        self._append_event(ev, pool_event=pev)
                        actions.append({"reservation_id": rid, "from": "DISPATCHED", "to": "SETTLED"})
                    else:
                        ev = {
                            "event": "unresolved",
                            "utc": _now(),
                            "reservation_id": rid,
                            "reserved_usd": rec["reserved_usd"],
                            "reason": "crash_uncertain_transmission",
                            "settlement_class": "CRASH_UNCERTAIN_TRANSMISSION",
                            "detail": {"note": "process terminated after dispatch_start without confirmed settlement"},
                            "auto_retry_allowed": False,
                        }
                        pev = {"event": "unresolved", "utc": ev["utc"], "campaign_id": self.campaign_id, "reservation_id": rid}
                        self._append_event(ev, pool_event=pev)
                        actions.append({"reservation_id": rid, "from": "DISPATCHED", "to": "UNRESOLVED"})

            rebuilt = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            self._write_state(rebuilt)
            return {
                "tail_recovered": tail_rec,
                "pool_tail_recovered": pool_tail,
                "actions": actions,
                "state": rebuilt,
            }

        return self._with_locks(_op)

    def _find_retained_exchange(self, evidence_root: Path | None, reservation_id: str, unit_id: str | None) -> dict | None:
        """Scan ALL attempt directories for a retained complete exchange matching reservation_id.

        Supports crash recovery both when ``financial.json`` was written and when the
        process crashed after storing ``exchange.json`` + ``usage.json`` + ``response.json``
        but before settlement or ``financial.json`` creation.
        """
        if evidence_root is None or not unit_id:
            return None
        udir = Path(evidence_root) / unit_id
        if not udir.is_dir():
            return None
        attempt_dirs = sorted(p for p in udir.iterdir() if p.is_dir())
        for edir in attempt_dirs:
            # 1. Match directly via *exchange.json carrying reservation_id (covers pre-settlement crashes!)
            for ex_path in sorted(edir.glob("*exchange.json")):
                try:
                    ex = json.loads(ex_path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if ex.get("reservation_id") != reservation_id:
                    continue
                prefix = ex_path.name[:-len("exchange.json")]
                us_path = edir / f"{prefix}usage.json"
                if us_path.is_file():
                    try:
                        us = json.loads(us_path.read_text(encoding="utf-8"))
                    except Exception:
                        continue
                    return {**ex, "usage": us, "attempt_id": edir.name}
            # 2. Fallback: match via *financial.json (backward compatible with hosted-baseline/1)
            for fpath in sorted(edir.glob("*financial.json")):
                try:
                    fin = json.loads(fpath.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if fin.get("reservation_id") != reservation_id:
                    continue
                prefix = fpath.name[:-len("financial.json")]
                ex_path = edir / f"{prefix}exchange.json"
                us_path = edir / f"{prefix}usage.json"
                if ex_path.is_file() and us_path.is_file():
                    try:
                        ex = json.loads(ex_path.read_text(encoding="utf-8"))
                        us = json.loads(us_path.read_text(encoding="utf-8"))
                    except Exception:
                        continue
                    return {**ex, "usage": us, "attempt_id": edir.name}
        return None

    def record_external_balance_observation(
        self,
        observed_balance_usd: str,
        *,
        observed_by: str,
        note: str,
    ) -> dict:
        """Record an externally observed provider credit balance to tighten remaining spendable caps."""
        if not observed_by or not note:
            _fail("budget.balance_observation", "observed_by and note required")
        bal = _d(observed_balance_usd, "budget.observed_balance_usd")

        def _op():
            st = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            ev = {
                "event": "external_balance_observation",
                "utc": _now(),
                "observed_balance_usd": format_usd(bal),
                "observed_by": observed_by,
                "note": note,
                "committed_at_observation_usd": st["committed_usd"],
            }
            pev = None
            if self.pool_ledger_path is not None:
                pst = reconstruct_credit_pool(self.pool_ledger_path, self.authorization)
                pev = {
                    **ev,
                    "committed_at_observation_usd": pst["pool_committed_usd"],
                }
            self._append_event(ev, pool_event=pev)
            new_state = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            self._write_state(new_state)
            return {**ev, "remaining_spendable_usd": new_state["remaining_spendable_usd"]}

        return self._with_locks(_op)

    def reserve(
        self,
        reservation_id: str,
        *,
        unit_id: str,
        exchange_kind: str,
        request_body: dict,
        max_completion_tokens: int,
        max_reasoning_tokens: int | None = None,
        provider_counted_input_tokens: int | None = None,
        extra_billable_worst_case: dict | None = None,
    ) -> dict:
        """Atomically validate limits (campaign + shared pool) and persist pre-dispatch reservation."""
        if not isinstance(reservation_id, str) or not reservation_id.strip():
            _fail("budget.reservation_id", "non-empty reservation_id required")
        hosted_policy.validate_authorization(self.authorization, self.evidence_kind)

        doc_combined = self.pricing.get("documented_combined_context_tokens")
        doc_max_in = self.pricing.get("documented_max_input_tokens")
        if doc_combined is None and doc_max_in is None:
            adv_ctx = (self.profile.get("model") or {}).get("advertised_context_tokens") or {}
            if isinstance(adv_ctx.get("value"), int) and adv_ctx.get("provenance") in ("PROVIDER_REPORTED", "INDEPENDENTLY_VERIFIED"):
                doc_max_in = adv_ctx["value"]

        wc = compute_worst_case_reserve(
            self.pricing,
            request_body,
            max_completion_tokens=max_completion_tokens,
            max_reasoning_tokens=max_reasoning_tokens,
            provider_counted_input_tokens=provider_counted_input_tokens,
            documented_max_input_tokens=doc_max_in,
            documented_combined_context_tokens=doc_combined,
            provider_enforced_request_max_usd=self.authorization.get("provider_enforced_request_max_usd"),
            extra_billable_worst_case=extra_billable_worst_case,
        )
        # Stage A/B (ATT111.1): Strict HOSTED_API credit-only pre-dispatch authorization
        # MUST ALWAYS reserve the defensible contractual/verified maximum exposure.
        # Conflicting weaker options (use_contractual_reservation=False,
        # allow_operational_estimate_bounds=True) and UNKNOWN_MAXIMUM_EXPOSURE always fail closed.
        strict_credit_hosted = (
            self.evidence_kind == "HOSTED_API" and bool(self.authorization["credit_only_required"])
        )
        if strict_credit_hosted:
            if self.authorization.get("use_contractual_reservation") is False:
                _fail(
                    "authorization.use_contractual_reservation",
                    "credit-only HOSTED_API requires contractual pre-dispatch reservation; cannot be disabled",
                )
            if self.authorization.get("allow_operational_estimate_bounds") is True:
                _fail(
                    "authorization.allow_operational_estimate_bounds",
                    "credit-only HOSTED_API forbids heuristic operational-estimate bounds",
                )
            if wc["contractual_bound_class"] == "UNKNOWN_MAXIMUM_EXPOSURE":
                _fail(
                    "budget.unknown_maximum_exposure",
                    "cannot dispatch under strict credit-only HOSTED_API authorization without "
                    "a documented contractual ceiling, authoritative counter, or verified provider cap",
                )
            use_contractual = True
        else:
            use_contractual = self.authorization.get("use_contractual_reservation")
            if use_contractual is None:
                use_contractual = (self.evidence_kind == "HOSTED_API")

        op_usd = _d(wc["operational_reserve_usd"], "budget.operational_reserve_usd")
        if use_contractual and wc["contractual_ceiling_usd"] is not None:
            con_usd = _d(wc["contractual_ceiling_usd"], "budget.contractual_ceiling_usd")
            if wc["contractual_bound_class"] == "PROVIDER_ENFORCED_LIMIT":
                reserve_usd = con_usd
            else:
                reserve_usd = max(op_usd, con_usd)
            reservation_basis = wc["contractual_bound_class"]
        else:
            reserve_usd = op_usd
            reservation_basis = wc["bound_class"]

        reserve_usd_str = format_usd(reserve_usd)
        if reserve_usd > self.per_request_max:
            _fail(
                "budget.per_request_max_usd",
                f"pre-dispatch reserve ${reserve_usd_str} ({reservation_basis}) exceeds "
                f"per_request_max_usd ${format_usd(self.per_request_max)}",
            )

        def _op():
            # Enforce immutable authorization & pricing binding across the life of this ledger.
            if self.auth_snapshot_path.is_file():
                saved_auth = json.loads(self.auth_snapshot_path.read_text(encoding="utf-8"))
                if policy.digest(saved_auth) != policy.digest(self.authorization):
                    _fail("budget.authorization_drift", "authorization cannot be modified on an active ledger")
            else:
                _atomic_write_json(self.auth_snapshot_path, self.authorization)
            if self.pricing_snapshot_path.is_file():
                saved_pricing = json.loads(self.pricing_snapshot_path.read_text(encoding="utf-8"))
                if policy.digest(saved_pricing) != policy.digest(self.pricing):
                    _fail("budget.pricing_drift", "pricing schedule cannot be modified on an active ledger")
            else:
                _atomic_write_json(self.pricing_snapshot_path, self.pricing)

            st = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            if reservation_id in st["reservations"]:
                _fail("budget.duplicate_reservation", f"reservation_id {reservation_id!r} already exists")
            if st["request_count"] >= self.max_requests:
                _fail("budget.max_requests", f"authorized max_requests ({self.max_requests}) exhausted")
            remaining = _d(st["remaining_spendable_usd"])
            if reserve_usd > remaining:
                _fail(
                    "budget.limit_exceeded",
                    f"committed ${st['committed_usd']} + reserve ${reserve_usd_str} ({reservation_basis}) "
                    f"exceeds spendable limit ${st['spendable_limit_usd']} "
                    f"(remaining=${st['remaining_spendable_usd']}, protected_reserve=${self.authorization['protected_reserve_usd']})",
                )
            # Shared multi-campaign credit & suite authorization pool check (ATT115 Stage A3)!
            if self.pool_ledger_path is not None:
                cur_credit = _d(self.authorization["credit_allowance_usd"], "authorization.credit_allowance_usd")
                cur_reserve = _d(self.authorization["protected_reserve_usd"], "authorization.protected_reserve_usd")
                cur_camp_max = _d(self.authorization["campaign_max_usd"], "authorization.campaign_max_usd")
                cur_per_req = self.per_request_max
                cur_max_req = self.max_requests
                ppol = None
                if self.pool_policy_path is not None and self.pool_policy_path.is_file():
                    ppol = json.loads(self.pool_policy_path.read_text(encoding="utf-8"))
                    saved_credit = _d(ppol["credit_allowance_usd"], "pool_policy.credit_allowance_usd")
                    saved_reserve = _d(ppol["protected_reserve_usd"], "pool_policy.protected_reserve_usd")
                    if cur_credit > saved_credit or cur_reserve < saved_reserve:
                        _fail(
                            "budget.pool_policy_conflict",
                            f"campaign credit_allowance_usd=${format_usd(cur_credit)} / "
                            f"protected_reserve_usd=${format_usd(cur_reserve)} weakens shared pool "
                            f"limits (credit<=${format_usd(saved_credit)}, reserve>=${format_usd(saved_reserve)})",
                        )
                    if ppol.get("suite_max_usd") is not None:
                        saved_smax = _d(ppol["suite_max_usd"], "pool_policy.suite_max_usd")
                        if cur_camp_max > saved_smax:
                            _fail(
                                "budget.pool_policy_conflict",
                                f"campaign_max_usd (${format_usd(cur_camp_max)}) exceeds shared suite_max_usd (${format_usd(saved_smax)})",
                            )
                    if ppol.get("per_request_max_usd") is not None:
                        saved_pr = _d(ppol["per_request_max_usd"], "pool_policy.per_request_max_usd")
                        if cur_per_req > saved_pr or reserve_usd > saved_pr:
                            _fail(
                                "budget.pool_per_request_max_usd",
                                f"per-request cap/reserve (${format_usd(max(cur_per_req, reserve_usd))}) exceeds shared suite per_request_max_usd (${format_usd(saved_pr)})",
                            )
                    if ppol.get("max_requests") is not None:
                        saved_mreq = int(ppol["max_requests"])
                        if cur_max_req > saved_mreq:
                            _fail(
                                "budget.pool_policy_conflict",
                                f"campaign max_requests ({cur_max_req}) exceeds shared suite max_requests ({saved_mreq})",
                            )
                    if ppol.get("suite_authorization_ref"):
                        expected_sref = str(ppol["suite_authorization_ref"]).strip()
                        got_sref = str(
                            self.authorization.get("suite_authorization_ref")
                            or self.authorization.get("authorization_ref")
                            or ""
                        ).strip()
                        if got_sref != expected_sref:
                            _fail(
                                "budget.pool_authorization_ref_mismatch",
                                f"campaign suite_authorization_ref {got_sref!r} does not match shared suite pool authorization {expected_sref!r}",
                            )
                    forb_refs = {str(x).strip().lower() for x in (ppol.get("forbidden_authorization_refs") or [])}
                    if str(self.authorization.get("authorization_ref") or "").strip().lower() in forb_refs:
                        _fail(
                            "budget.pool_forbidden_authorization_ref",
                            f"campaign authorization_ref {self.authorization.get('authorization_ref')!r} is forbidden/expired by shared suite policy",
                        )
                elif self.pool_policy_path is not None:
                    _atomic_write_json(self.pool_policy_path, {
                        "credit_allowance_usd": format_usd(cur_credit),
                        "protected_reserve_usd": format_usd(cur_reserve),
                        "created_by_campaign_id": self.campaign_id,
                    })
                pst = reconstruct_credit_pool(self.pool_ledger_path, self.authorization, pool_policy=ppol)
                verify_campaign_pool_consistency(
                    self.campaign_id,
                    self.ledger_path,
                    self.pool_ledger_path,
                    self.authorization,
                    self.pricing,
                    pool_policy=ppol,
                )
                if pst["pool_max_requests"] is not None and pst["pool_request_count"] >= pst["pool_max_requests"]:
                    _fail(
                        "budget.pool_max_requests_exceeded",
                        f"shared suite max_requests ({pst['pool_max_requests']}) exhausted across participants {pst['participants']}",
                    )
                pool_rem = _d(pst["pool_remaining_spendable_usd"])
                if reserve_usd > pool_rem:
                    _fail(
                        "budget.pool_limit_exceeded",
                        f"shared credit pool remaining ${pst['pool_remaining_spendable_usd']} "
                        f"(pool_committed=${pst['pool_committed_usd']}, suite_max=${pst['suite_max_usd']}, "
                        f"protected_reserve=${pst['protected_reserve_usd']}) cannot cover reserve ${reserve_usd_str}",
                    )

            event = {
                "event": "reserve",
                "utc": _now(),
                "reservation_id": reservation_id,
                "unit_id": unit_id,
                "exchange_kind": exchange_kind,
                "pricing_schedule_version": self.pricing["schedule_version"],
                "worst_case": wc,
                "reserved_usd": reserve_usd_str,
                "reservation_basis": reservation_basis,
                "operational_reserve_usd": wc["operational_reserve_usd"],
                "bound_class": wc["bound_class"],
                "guaranteed_upper_bound": wc["guaranteed_upper_bound"],
                "contractual_ceiling_usd": wc["contractual_ceiling_usd"],
                "contractual_bound_class": wc["contractual_bound_class"],
            }
            pev = {
                "event": "reserve",
                "utc": event["utc"],
                "campaign_id": self.campaign_id,
                "reservation_id": reservation_id,
                "reserved_usd": reserve_usd_str,
            }
            self._append_event(event, pool_event=pev)
            new_state = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            self._write_state(new_state)
            return {
                "reservation_id": reservation_id,
                "reserved_usd": reserve_usd_str,
                "reservation_basis": reservation_basis,
                "worst_case": wc,
                "remaining_spendable_usd": new_state["remaining_spendable_usd"],
            }

        return self._with_locks(_op)

    def mark_dispatched(self, reservation_id: str, *, request_sha256: str | None = None) -> dict:
        """Persist durable pre-transmission boundary marker (RESERVED -> DISPATCHED)."""
        def _op():
            st = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            rec = st["reservations"].get(reservation_id)
            if rec is None:
                _fail("budget.dispatch_start", f"unknown reservation_id {reservation_id!r}")
            if rec["status"] != "RESERVED":
                _fail("budget.dispatch_start", f"reservation {reservation_id!r} already {rec['status']}")
            event = {
                "event": "dispatch_start",
                "utc": _now(),
                "reservation_id": reservation_id,
                "request_sha256": request_sha256 or rec.get("request_sha256"),
            }
            pev = {
                "event": "dispatch_start",
                "utc": event["utc"],
                "campaign_id": self.campaign_id,
                "reservation_id": reservation_id,
            }
            self._append_event(event, pool_event=pev)
            new_state = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            self._write_state(new_state)
            return event

        return self._with_locks(_op)

    def settle(
        self,
        reservation_id: str,
        usage: dict,
        *,
        provider_confirmed_usd: str | None = None,
        provider_request_id: str | None = None,
    ) -> dict:
        """Settle a previously reserved/dispatched request with validated usage."""
        charge = compute_charge(self.pricing, usage)
        estimated = _d(charge["total_usd"], "budget.estimated_usd")
        confirmed_dec = (
            _d(provider_confirmed_usd, "budget.provider_confirmed_usd")
            if provider_confirmed_usd is not None else None
        )
        effective = confirmed_dec if confirmed_dec is not None else estimated

        def _op():
            st = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            rec = st["reservations"].get(reservation_id)
            if rec is None:
                _fail("budget.settle", f"unknown reservation_id {reservation_id!r}")
            if rec["status"] not in ("RESERVED", "DISPATCHED"):
                _fail("budget.duplicate_settlement", f"reservation {reservation_id!r} already {rec['status']}")
            reserved = _d(rec["reserved_usd"])
            overrun = effective > reserved
            event = {
                "event": "settle",
                "utc": _now(),
                "reservation_id": reservation_id,
                "provider_request_id": provider_request_id,
                "usage": usage,
                "charge": charge,
                "estimated_usd": charge["total_usd"],
                "provider_confirmed_usd": format_usd(confirmed_dec) if confirmed_dec is not None else None,
                "settled_usd": format_usd(effective),
                "charge_provenance": "PROVIDER_REPORTED" if confirmed_dec is not None else "DERIVED",
                "exceeded_reservation": overrun,
            }
            pev = {
                "event": "settle",
                "utc": event["utc"],
                "campaign_id": self.campaign_id,
                "reservation_id": reservation_id,
                "settled_usd": format_usd(effective),
            }
            self._append_event(event, pool_event=pev)
            new_state = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            self._write_state(new_state)
            if overrun:
                _fail(
                    "budget.reservation_overrun",
                    f"actual charge ${format_usd(effective)} exceeded reserved ${rec['reserved_usd']}",
                )
            return {**event, "remaining_spendable_usd": new_state["remaining_spendable_usd"]}

        return self._with_locks(_op)

    def mark_unresolved(
        self,
        reservation_id: str,
        *,
        reason: str,
        settlement_class: str = "UNRESOLVED_UNKNOWN_BILLING",
        http_status: int | None = None,
        provider_request_id: str | None = None,
        detail: dict | None = None,
    ) -> dict:
        """Keep full reservation locked on uncertain billable outcome (forbids auto-retry)."""
        def _op():
            st = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            rec = st["reservations"].get(reservation_id)
            if rec is None:
                _fail("budget.unresolved", f"unknown reservation_id {reservation_id!r}")
            if rec["status"] not in ("RESERVED", "DISPATCHED"):
                _fail("budget.unresolved", f"reservation {reservation_id!r} already {rec['status']}")
            event = {
                "event": "unresolved",
                "utc": _now(),
                "reservation_id": reservation_id,
                "reserved_usd": rec["reserved_usd"],
                "reason": reason,
                "settlement_class": settlement_class,
                "http_status": http_status,
                "provider_request_id": provider_request_id,
                "detail": detail or {},
                "auto_retry_allowed": False,
            }
            pev = {
                "event": "unresolved",
                "utc": event["utc"],
                "campaign_id": self.campaign_id,
                "reservation_id": reservation_id,
            }
            self._append_event(event, pool_event=pev)
            new_state = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            self._write_state(new_state)
            return event

        return self._with_locks(_op)

    def release_zero_charge(
        self,
        reservation_id: str,
        *,
        reason: str,
        http_status: int | None = None,
        settlement_basis: str = "never_transmitted",
        provenance: str = "MEASURED",
        provider_request_id: str | None = None,
    ) -> dict:
        """Release a reservation ONLY with explicit non-transmission or documented zero-charge basis."""
        allowed_bases = (
            "never_transmitted",
            "documented_non_billable_error",
            "confirmed_zero_usage",
            "crash_before_transmission",
        )
        if settlement_basis not in allowed_bases:
            _fail("budget.release", f"settlement_basis must be one of {allowed_bases}")
        if provenance not in hosted_policy.PROVENANCE_CLASSES or provenance == "UNKNOWN":
            _fail("budget.release", "zero-charge release requires known provenance (not UNKNOWN)")

        def _op():
            st = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            rec = st["reservations"].get(reservation_id)
            if rec is None:
                _fail("budget.release", f"unknown reservation_id {reservation_id!r}")
            if rec["status"] not in ("RESERVED", "DISPATCHED"):
                _fail("budget.release", f"reservation {reservation_id!r} already {rec['status']}")
            event = {
                "event": "release_zero_charge",
                "utc": _now(),
                "reservation_id": reservation_id,
                "reason": reason,
                "settlement_basis": settlement_basis,
                "provenance": provenance,
                "http_status": http_status,
                "provider_request_id": provider_request_id,
            }
            pev = {
                "event": "release_zero_charge",
                "utc": event["utc"],
                "campaign_id": self.campaign_id,
                "reservation_id": reservation_id,
            }
            self._append_event(event, pool_event=pev)
            new_state = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            self._write_state(new_state)
            return event

        return self._with_locks(_op)

    def reconcile_unresolved(
        self,
        reservation_id: str,
        *,
        usage: dict | None = None,
        provider_confirmed_usd: str | None = None,
        zero_charge: bool = False,
        reconciled_by: str,
        note: str,
    ) -> dict:
        """Explicitly reconcile an UNRESOLVED (or orphaned DISPATCHED) reservation."""
        if not reconciled_by or not note:
            _fail("budget.reconcile", "reconciled_by and note required")
        charge = compute_charge(self.pricing, usage) if usage is not None else None
        if zero_charge:
            if provider_confirmed_usd is not None or usage is not None:
                _fail("budget.reconcile", "zero_charge cannot be combined with usage or provider_confirmed_usd")
            effective = Decimal("0")
        else:
            if charge is None and provider_confirmed_usd is None:
                _fail("budget.reconcile", "provide usage, provider_confirmed_usd, or zero_charge=True")
            effective = (
                _d(provider_confirmed_usd, "budget.provider_confirmed_usd")
                if provider_confirmed_usd is not None else _d(charge["total_usd"])
            )

        def _op():
            st = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            rec = st["reservations"].get(reservation_id)
            if rec is None or rec["status"] not in ("UNRESOLVED", "DISPATCHED"):
                _fail("budget.reconcile", f"reservation {reservation_id!r} is not UNRESOLVED/DISPATCHED")
            event = {
                "event": "reconcile",
                "utc": _now(),
                "reservation_id": reservation_id,
                "reconciled_by": reconciled_by,
                "note": note,
                "zero_charge_confirmed": bool(zero_charge),
                "usage": usage,
                "charge": charge,
                "estimated_usd": charge["total_usd"] if charge else None,
                "provider_confirmed_usd": (
                    "0" if zero_charge
                    else format_usd(effective) if provider_confirmed_usd is not None else None
                ),
                "settled_usd": format_usd(effective),
            }
            pev = {
                "event": "reconcile",
                "utc": event["utc"],
                "campaign_id": self.campaign_id,
                "reservation_id": reservation_id,
                "settled_usd": format_usd(effective),
            }
            self._append_event(event, pool_event=pev)
            new_state = reconstruct_ledger(self.ledger_path, self.authorization, self.pricing)
            self._write_state(new_state)
            return event

        return self._with_locks(_op)


def reconstruct_ledger(ledger_path: Path, authorization: dict, pricing: dict) -> dict:
    """Independently replay authoritative ledger.jsonl from scratch without API access."""
    hosted_policy.validate_pricing_schedule(pricing)
    spendable = effective_spendable_limit(authorization)
    camp_max = _d(authorization["campaign_max_usd"], "authorization.campaign_max_usd")
    credit = _d(authorization["credit_allowance_usd"], "authorization.credit_allowance_usd")
    protected = _d(authorization["protected_reserve_usd"], "authorization.protected_reserve_usd")

    reservations: dict[str, dict] = {}
    settled_estimated_total = Decimal("0")
    settled_confirmed_total = Decimal("0")
    settled_effective_total = Decimal("0")
    observed_balances: list[dict] = []
    events_count = 0

    if ledger_path.exists():
        raw_text = ledger_path.read_text(encoding="utf-8")
        for lineno, raw_line in enumerate(raw_text.splitlines(), 1):
            if not raw_line.strip():
                continue
            try:
                ev = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                _fail("budget.ledger", f"corrupt JSON on line {lineno}: {exc}")
            if not isinstance(ev, dict):
                _fail("budget.ledger", f"non-object event on line {lineno}")
            events_count += 1
            kind = ev.get("event")
            if kind == "external_balance_observation":
                bal = _d(ev.get("observed_balance_usd"), f"ledger[{lineno}].observed_balance_usd")
                observed_balances.append({
                    "utc": ev.get("utc"),
                    "observed_balance_usd": format_usd(bal),
                    "observed_by": ev.get("observed_by"),
                    "note": ev.get("note"),
                    "committed_at_observation_usd": ev.get("committed_at_observation_usd", "0"),
                })
                continue

            rid = ev.get("reservation_id")
            if not isinstance(rid, str) or not rid:
                _fail("budget.ledger", f"missing reservation_id on line {lineno}")
            if kind == "reserve":
                if rid in reservations:
                    _fail("budget.ledger", f"duplicate reservation_id {rid!r} on line {lineno}")
                r_usd = _d(ev.get("reserved_usd"), f"ledger[{lineno}].reserved_usd")
                reservations[rid] = {
                    "reservation_id": rid,
                    "unit_id": ev.get("unit_id"),
                    "exchange_kind": ev.get("exchange_kind"),
                    "status": "RESERVED",
                    "reserved_usd": format_usd(r_usd),
                    "reservation_basis": ev.get("reservation_basis") or ev.get("bound_class"),
                    "bound_class": ev.get("bound_class"),
                    "guaranteed_upper_bound": ev.get("guaranteed_upper_bound"),
                    "contractual_ceiling_usd": ev.get("contractual_ceiling_usd"),
                    "settled_usd": None,
                    "estimated_usd": None,
                    "provider_confirmed_usd": None,
                    "provider_request_id": None,
                    "request_sha256": (ev.get("worst_case") or {}).get("request_sha256"),
                }
            elif kind == "dispatch_start":
                rec = reservations.get(rid)
                if rec is None or rec["status"] != "RESERVED":
                    _fail("budget.ledger", f"invalid dispatch_start for {rid!r} on line {lineno}")
                rec["status"] = "DISPATCHED"
                if ev.get("request_sha256"):
                    rec["request_sha256"] = ev["request_sha256"]
            elif kind == "settle":
                rec = reservations.get(rid)
                if rec is None or rec["status"] not in ("RESERVED", "DISPATCHED"):
                    _fail("budget.ledger", f"invalid settle for {rid!r} on line {lineno}")
                recomputed = compute_charge(pricing, ev.get("usage"))
                if recomputed["total_usd"] != ev.get("estimated_usd"):
                    _fail("budget.ledger", f"tampered estimated_usd for {rid!r} on line {lineno}")
                est = _d(recomputed["total_usd"])
                conf_raw = ev.get("provider_confirmed_usd")
                conf = _d(conf_raw) if conf_raw is not None else None
                eff = conf if conf is not None else est
                if format_usd(eff) != ev.get("settled_usd"):
                    _fail("budget.ledger", f"tampered settled_usd for {rid!r} on line {lineno}")
                rec["status"] = "SETTLED"
                rec["estimated_usd"] = recomputed["total_usd"]
                rec["provider_confirmed_usd"] = format_usd(conf) if conf is not None else None
                rec["settled_usd"] = format_usd(eff)
                rec["provider_request_id"] = ev.get("provider_request_id")
                settled_estimated_total += est
                if conf is not None:
                    settled_confirmed_total += conf
                settled_effective_total += eff
            elif kind == "unresolved":
                rec = reservations.get(rid)
                if rec is None or rec["status"] not in ("RESERVED", "DISPATCHED"):
                    _fail("budget.ledger", f"invalid unresolved transition for {rid!r} on line {lineno}")
                rec["status"] = "UNRESOLVED"
                rec["reason"] = ev.get("reason")
                rec["settlement_class"] = ev.get("settlement_class")
                rec["http_status"] = ev.get("http_status")
                rec["provider_request_id"] = ev.get("provider_request_id")
            elif kind == "release_zero_charge":
                rec = reservations.get(rid)
                if rec is None or rec["status"] not in ("RESERVED", "DISPATCHED"):
                    _fail("budget.ledger", f"invalid release_zero_charge for {rid!r} on line {lineno}")
                rec["status"] = "RELEASED_ZERO_CHARGE"
                rec["settled_usd"] = "0"
                rec["reason"] = ev.get("reason")
                rec["settlement_basis"] = ev.get("settlement_basis")
                rec["provenance"] = ev.get("provenance")
                rec["provider_request_id"] = ev.get("provider_request_id")
            elif kind == "reconcile":
                rec = reservations.get(rid)
                if rec is None or rec["status"] not in ("UNRESOLVED", "DISPATCHED"):
                    _fail("budget.ledger", f"invalid reconcile for {rid!r} on line {lineno}")
                eff = _d(ev.get("settled_usd"), f"ledger[{lineno}].settled_usd")
                rec["status"] = "RECONCILED"
                rec["settled_usd"] = format_usd(eff)
                rec["reconciled_by"] = ev.get("reconciled_by")
                rec["reconcile_note"] = ev.get("note")
                if ev.get("provider_confirmed_usd") is not None:
                    conf = _d(ev["provider_confirmed_usd"])
                    rec["provider_confirmed_usd"] = format_usd(conf)
                    settled_confirmed_total += conf
                if ev.get("estimated_usd") is not None:
                    est = _d(ev["estimated_usd"])
                    rec["estimated_usd"] = format_usd(est)
                    settled_estimated_total += est
                settled_effective_total += eff
            else:
                _fail("budget.ledger", f"unknown ledger event {kind!r} on line {lineno}")

    outstanding_reserved = sum(
        (_d(r["reserved_usd"]) for r in reservations.values() if r["status"] in ("RESERVED", "DISPATCHED")),
        Decimal("0"),
    )
    unresolved = sum(
        (_d(r["reserved_usd"]) for r in reservations.values() if r["status"] == "UNRESOLVED"),
        Decimal("0"),
    )
    committed = settled_effective_total + outstanding_reserved + unresolved
    remaining = spendable - committed

    # Tighten remaining spendable if an external balance observation showed lower credit!
    if observed_balances:
        latest = observed_balances[-1]
        obs_bal = _d(latest["observed_balance_usd"])
        committed_at_obs = _d(latest["committed_at_observation_usd"])
        spend_since_obs = max(Decimal("0"), committed - committed_at_obs)
        remaining_from_obs = obs_bal - protected - spend_since_obs
        remaining = min(remaining, remaining_from_obs)

    if spendable - committed < 0:
        _fail(
            "budget.ledger",
            f"reconstructed committed expenditure ${format_usd(committed)} exceeds spendable limit ${format_usd(spendable)}",
        )
    provider_confirmed_available = any(
        r.get("provider_confirmed_usd") is not None for r in reservations.values()
    )
    derived_credit_lb = credit - committed
    if observed_balances:
        latest = observed_balances[-1]
        obs_bal = _d(latest["observed_balance_usd"])
        committed_at_obs = _d(latest["committed_at_observation_usd"])
        spend_since_obs = max(Decimal("0"), committed - committed_at_obs)
        derived_credit_lb = min(derived_credit_lb, obs_bal - spend_since_obs)

    return {
        "currency": "USD",
        "authoritative_source": "ledger.jsonl",
        "events_count": events_count,
        "request_count": len(reservations),
        "max_requests": int(authorization["max_requests"]),
        "campaign_max_usd": format_usd(camp_max),
        "credit_allowance_usd": format_usd(credit),
        "protected_reserve_usd": format_usd(protected),
        "spendable_limit_usd": format_usd(spendable),
        "settled_usd": format_usd(settled_effective_total),
        "estimated_settled_usd": format_usd(settled_estimated_total),
        "provider_confirmed_usd": format_usd(settled_confirmed_total),
        "provider_confirmed_billing_available": provider_confirmed_available,
        "outstanding_reserved_usd": format_usd(outstanding_reserved),
        "unresolved_usd": format_usd(unresolved),
        "committed_usd": format_usd(committed),
        "remaining_spendable_usd": format_usd(max(Decimal("0"), remaining)),
        "derived_remaining_credit_lower_bound_usd": format_usd(max(Decimal("0"), derived_credit_lb)),
        "exact_account_balance_status": (
            "OBSERVED_AT_CHECKPOINT" if observed_balances else "UNKNOWN"
        ),
        "external_balance_tightened": bool(observed_balances and remaining < (spendable - committed)),
        "observed_balances": observed_balances,
        "protections": describe_expenditure_protections(
            authorization, pricing, reservations=reservations
        ),
        "unresolved_ids": sorted(rid for rid, r in reservations.items() if r["status"] == "UNRESOLVED"),
        "dispatched_ids": sorted(rid for rid, r in reservations.items() if r["status"] == "DISPATCHED"),
        "outstanding_ids": sorted(rid for rid, r in reservations.items() if r["status"] in ("RESERVED", "DISPATCHED")),
        "reservations": reservations,
    }
