"""ATT111.1 Stage C — Strict Hosted Financial Enforcement positive & negative tests.

Verifies fail-closed pre-dispatch contractual financial enforcement across
hosted_policy, hosted_budget, hosted_qualify, hosted_runner, CLI, and both
synthetic provider personas, proving blocked requests NEVER reach the mock server.
Stdlib only; zero live network calls.
"""
from __future__ import annotations

import copy
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from hosted_mock import CANARY_SECRET, MockHostedEngine, build_mock_profile
from welp_next import (
    hosted_budget,
    hosted_policy,
    hosted_qualify,
    hosted_runner,
    hosted_transport,
    policy,
)


def _strict_hosted_profile(
    campaign_root: str,
    *,
    campaign_id: str = "strict-hosted-camp",
    campaign_max_usd: str = "0.050",
    per_request_max_usd: str = "0.030",
    credit_allowance_usd: str = "4.55",
    protected_reserve_usd: str = "4.50",
    minimum_starting_credit_usd: str | None = "4.55",
    max_requests: int = 10,
    documented_combined_context_tokens: int | None = 262144,
    documented_max_input_tokens: int | None = None,
    use_contractual_reservation: bool | None = None,
    allow_operational_estimate_bounds: bool | None = None,
    provider_enforced_request_max_usd: str | None = None,
    prepaid_verified: bool = True,
    credit_only_required: bool = True,
    cached_input_per_million: str = "0.01",
    reasoning_billing: str = "included_in_completion",
    reasoning_per_million: str | None = None,
    extra_rates: dict | None = None,
    advertised_context: int | None = 262144,
) -> dict:
    pricing: dict = {
        "schedule_version": "nipux-public-docs-2026-12-30-v2",
        "effective_date": "2026-12-30",
        "currency": "USD",
        "provenance": "PROVIDER_REPORTED",
        "input_per_million": "0.10",
        "cached_input_per_million": cached_input_per_million,
        "output_per_million": "0.50",
        "reasoning_billing": reasoning_billing,
    }
    if documented_combined_context_tokens is not None:
        pricing["documented_combined_context_tokens"] = documented_combined_context_tokens
    if documented_max_input_tokens is not None:
        pricing["documented_max_input_tokens"] = documented_max_input_tokens
    if reasoning_per_million is not None:
        pricing["reasoning_per_million"] = reasoning_per_million
    if extra_rates is not None:
        pricing["extra_rates"] = extra_rates

    auth: dict = {
        "authorized_by": "owner",
        "authorization_ref": "ATT111.1-TEST",
        "campaign_max_usd": campaign_max_usd,
        "per_request_max_usd": per_request_max_usd,
        "credit_allowance_usd": credit_allowance_usd,
        "protected_reserve_usd": protected_reserve_usd,
        "max_requests": max_requests,
        "credit_only_required": credit_only_required,
        "provider_prepaid_enforcement": {
            "verified": prepaid_verified,
            "mechanism": "prepaid_402_hard_stop",
            "provenance": "PROVIDER_REPORTED",
        },
    }
    if minimum_starting_credit_usd is not None:
        auth["minimum_starting_credit_usd"] = minimum_starting_credit_usd
    if use_contractual_reservation is not None:
        auth["use_contractual_reservation"] = use_contractual_reservation
    if allow_operational_estimate_bounds is not None:
        auth["allow_operational_estimate_bounds"] = allow_operational_estimate_bounds
    if provider_enforced_request_max_usd is not None:
        auth["provider_enforced_request_max_usd"] = provider_enforced_request_max_usd

    budgets: dict = {
        "max_completion_tokens": 4096,
        "timeout_seconds": 180.0,
        "note": "Core-equivalent completion allowances.",
        "by_category": {
            "reasoning": {"max_completion_tokens": 4096, "timeout_seconds": 180.0},
            "coding": {"max_completion_tokens": 12288, "timeout_seconds": 300.0},
        },
    }
    if reasoning_billing == "separate_rate":
        budgets["max_reasoning_tokens"] = 1024

    return {
        "schema_version": 1,
        "evidence_kind": "HOSTED_API",
        "framework": {
            "version": policy.FRAMEWORK_M2,
            "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
            "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        },
        "profile_id": f"{campaign_id}-prof",
        "campaign_id": campaign_id,
        "campaign_root": campaign_root,
        "provider": {
            "id": "nipux",
            "name": "Nipux",
            "protocol": hosted_policy.HOSTED_PROTOCOL,
            "endpoint_origin": "https://api.nipux.com",
            "chat_completions_path": "/v1/chat/completions",
        },
        "model": {
            "model_key": "nipux-blitz-1",
            "requested_model_id": "blitz-1",
            "expected_returned_model_id": "blitz-1",
            "advertised_context_tokens": (
                {"value": advertised_context, "provenance": "PROVIDER_REPORTED"}
                if advertised_context is not None
                else {"value": None, "provenance": "UNKNOWN"}
            ),
            "backend_properties": {
                k: {"value": None, "provenance": "UNKNOWN"}
                for k in hosted_policy.HOSTED_BACKEND_UNKNOWN_FIELDS
            },
        },
        "reasoning": {
            "arm": "ON",
            "controls": {"reasoning_effort": "high"},
            "contrast_controls": {"reasoning_effort": "none"},
            "supported_efforts": ["none", "low", "high", "xhigh"],
            "observable_field": "reasoning_content",
        },
        "sampling": {"temperature": 0.0, "top_p": 1.0, "seed": 42},
        "budgets": budgets,
        "pricing": pricing,
        "authorization": auth,
        "credentials": {"source": "env", "ref": "TEST_STRICT_KEY"},
        "capabilities": {k: {"state": "NOT_TESTED", "provenance": "UNKNOWN"} for k in hosted_policy.CAPABILITY_NAMES},
        "sensitivity": "SYNTHETIC_AND_PUBLIC_ONLY",
        "publication_disposition": "NOT_FOR_PUBLICATION",
    }


class HostedFinancialEnforcementTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_strict_hosted_contractual_enabled_omitted_disabled_and_operational_override_rejected(self):
        # 1. Explicit use_contractual_reservation=True -> valid
        p_on = _strict_hosted_profile(str(self.root / "c-on"), campaign_id="c-on", use_contractual_reservation=True)
        hosted_policy.validate_hosted_profile(p_on)

        # 2. Omitted use_contractual_reservation -> valid & defaults to contractual enforcement!
        p_omit = _strict_hosted_profile(str(self.root / "c-omit"), campaign_id="c-omit", use_contractual_reservation=None)
        hosted_policy.validate_hosted_profile(p_omit)
        ledger = hosted_budget.ExpenditureLedger(self.root / "c-omit" / "budget", p_omit)
        ticket = ledger.reserve(
            "r1", unit_id="u1", exchange_kind="qualification_probe",
            request_body={"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}]},
            max_completion_tokens=1024,
        )
        # Contractual ceiling $0.026624 > operational heuristic $0.0005451
        self.assertEqual(ticket["reserved_usd"], "0.026624")
        self.assertEqual(ticket["reservation_basis"], "DOCUMENTED_CONTRACTUAL_LIMIT")
        self.assertGreater(Decimal(ticket["reserved_usd"]), Decimal(ticket["worst_case"]["operational_reserve_usd"]))

        # 3. Attempting use_contractual_reservation=False on strict credit-only HOSTED_API -> REJECTED!
        p_dis = _strict_hosted_profile(str(self.root / "c-dis"), campaign_id="c-dis", use_contractual_reservation=False)
        with self.assertRaises(policy.CheckError) as ctx_dis:
            hosted_policy.validate_hosted_profile(p_dis)
        self.assertIn("use_contractual_reservation", str(ctx_dis.exception))

        # Even bypassing profile validation, ExpenditureLedger.reserve() rejects it fail-closed!
        p_dis_valid = copy.deepcopy(p_on)
        ledger_dis = hosted_budget.ExpenditureLedger(self.root / "c-dis2" / "budget", p_dis_valid)
        ledger_dis.authorization["use_contractual_reservation"] = False
        with self.assertRaises(policy.CheckError) as ctx_dis2:
            ledger_dis.reserve(
                "r-bad", unit_id="u1", exchange_kind="qualification_probe",
                request_body={"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}]},
                max_completion_tokens=1024,
            )
        self.assertIn("use_contractual_reservation", str(ctx_dis2.exception))

        # 4. Attempting allow_operational_estimate_bounds=True on strict credit-only HOSTED_API -> REJECTED!
        p_op = _strict_hosted_profile(
            str(self.root / "c-op"), campaign_id="c-op",
            allow_operational_estimate_bounds=True,
        )
        with self.assertRaises(policy.CheckError) as ctx_op:
            hosted_policy.validate_hosted_profile(p_op)
        self.assertIn("allow_operational_estimate_bounds", str(ctx_op.exception))

        # 5. Unknown contractual ceiling (UNKNOWN_MAXIMUM_EXPOSURE) fails closed even with allow_operational_estimate_bounds=True!
        p_unk = _strict_hosted_profile(
            str(self.root / "c-unk"), campaign_id="c-unk",
            documented_combined_context_tokens=None,
            documented_max_input_tokens=None,
            advertised_context=None,
            allow_operational_estimate_bounds=True,
        )
        with self.assertRaises(policy.CheckError):
            hosted_policy.validate_hosted_profile(p_unk)

        p_unk2 = _strict_hosted_profile(
            str(self.root / "c-unk2"), campaign_id="c-unk2",
            documented_combined_context_tokens=None,
            documented_max_input_tokens=None,
            advertised_context=None,
        )
        with self.assertRaises(policy.CheckError) as ctx_unk2:
            hosted_policy.validate_hosted_profile(p_unk2)
        self.assertIn("UNKNOWN_MAXIMUM_EXPOSURE", str(ctx_unk2.exception))

    def test_provider_enforced_request_max_usd_requires_verified_enforcement(self):
        # Verified provider-enforced cap works even without documented context ceiling
        p_ver = _strict_hosted_profile(
            str(self.root / "c-pe-ok"), campaign_id="c-pe-ok",
            documented_combined_context_tokens=None,
            advertised_context=None,
            provider_enforced_request_max_usd="0.009",
            campaign_max_usd="0.01",
            per_request_max_usd="0.01",
            prepaid_verified=True,
        )
        hosted_policy.validate_hosted_profile(p_ver)
        ledger = hosted_budget.ExpenditureLedger(self.root / "c-pe-ok" / "budget", p_ver)
        t = ledger.reserve(
            "r1", unit_id="u1", exchange_kind="qualification_probe",
            request_body={"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}]},
            max_completion_tokens=1024,
        )
        self.assertEqual(t["reserved_usd"], "0.009")
        self.assertEqual(t["reservation_basis"], "PROVIDER_ENFORCED_LIMIT")

        # Unverified provider enforcement MUST reject provider_enforced_request_max_usd!
        p_unver = _strict_hosted_profile(
            str(self.root / "c-pe-bad"), campaign_id="c-pe-bad",
            provider_enforced_request_max_usd="0.009",
            prepaid_verified=False,
            credit_only_required=False,
        )
        with self.assertRaises(policy.CheckError) as ctx_u:
            hosted_policy.validate_hosted_profile(p_unver)
        self.assertIn("provider_enforced_request_max_usd", str(ctx_u.exception))

    def test_exact_per_request_campaign_protected_and_zero_transmission_on_block(self):
        # Exact boundary for Nipux cap=1024: contractual ceiling is EXACTLY $0.026624.
        # Below boundary ($0.026623999999) MUST block BEFORE transmission (0 mock server hits!).
        eng = MockHostedEngine(persona="mock-nipux-diffusion")
        cp = hosted_transport.CredentialProvider(memory_secrets={"strict-key": CANARY_SECRET})

        cp = hosted_transport.CredentialProvider(env={"TEST_STRICT_KEY": CANARY_SECRET})
        eng = MockHostedEngine(persona="mock-nipux-diffusion")
        p_tight = _strict_hosted_profile(
            str(self.root / "c-tight"), campaign_id="c-tight",
            campaign_max_usd="0.050",
            per_request_max_usd="0.026623999999",
            credit_allowance_usd="4.55",
            protected_reserve_usd="4.50",
            minimum_starting_credit_usd="4.55",
        )
        orig_consume = hosted_transport.HostedTransport._consume_http

        def _fake_http(self_t, url, req_headers, body_bytes, *, timeout_seconds, secret, stream, started_utc, t0):
            resp = eng.handle(url, req_headers, body_bytes, timeout_seconds)
            return self_t._consume_inprocess(resp, secret=secret, stream=stream, started_utc=started_utc, t0=t0, request_sha256=policy.digest(json.loads(body_bytes.decode("utf-8"))))

        hosted_transport.HostedTransport._consume_http = _fake_http  # type: ignore[method-assign]
        try:
            with self.assertRaises(policy.CheckError) as ctx_req:
                hosted_qualify.qualify_hosted_provider(
                    p_tight, credential_provider=cp, run_tool_correlation=False,
                )
            # Direct pre-dispatch gate with per_request_max_usd=$0.01 -> ZERO requests reach HTTP layer!
            eng2 = MockHostedEngine(persona="mock-nipux-diffusion")
            eng = eng2
            p_001 = _strict_hosted_profile(
                str(self.root / "c-001"), campaign_id="c-001",
                campaign_max_usd="0.01",
                per_request_max_usd="0.01",
                credit_allowance_usd="4.55",
                protected_reserve_usd="4.50",
            )
            with self.assertRaises(policy.CheckError) as ctx_001:
                hosted_qualify.qualify_hosted_provider(
                    p_001, credential_provider=cp, run_tool_correlation=False,
                )
            self.assertIn("per_request_max_usd", str(ctx_001.exception))
            self.assertEqual(len(eng2.requests), 0, "Blocked request MUST NOT reach HTTP layer!")
        finally:
            hosted_transport.HostedTransport._consume_http = orig_consume  # type: ignore[method-assign]

        # Exact $0.026624 per-request cap and $0.050 campaign cap -> sequential reserve+settle works,
        # and exact protected credit floor ($4.54 < $4.55 minimum_starting_credit_usd) fails closed!
        p_low_start = _strict_hosted_profile(
            str(self.root / "c-low"), campaign_id="c-low",
            credit_allowance_usd="4.54",
            protected_reserve_usd="4.50",
            minimum_starting_credit_usd="4.55",
        )
        with self.assertRaises(policy.CheckError) as ctx_ls:
            hosted_policy.validate_hosted_profile(p_low_start)
        self.assertIn("minimum_starting_credit_usd", str(ctx_ls.exception))

        # Exact $0.026624 allowed, then unresolved lock blocks second $0.026624 under $0.050 campaign cap
        p_exact = _strict_hosted_profile(
            str(self.root / "c-exact"), campaign_id="c-exact",
            campaign_max_usd="0.050",
            per_request_max_usd="0.026624",
            credit_allowance_usd="4.55",
            protected_reserve_usd="4.50",
        )
        led = hosted_budget.ExpenditureLedger(self.root / "c-exact" / "budget", p_exact)
        t1 = led.reserve(
            "r1", unit_id="u1", exchange_kind="qualification_probe",
            request_body={"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}]},
            max_completion_tokens=1024,
        )
        self.assertEqual(t1["reserved_usd"], "0.026624")
        led.mark_dispatched("r1")
        led.mark_unresolved("r1", reason="ambiguous_timeout")
        # Remaining spendable = 0.050 - 0.026624 = 0.023376 < 0.026624 -> blocked pre-dispatch!
        with self.assertRaises(policy.CheckError) as ctx_unr:
            led.reserve(
                "r2", unit_id="u2", exchange_kind="qualification_probe",
                request_body={"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}]},
                max_completion_tokens=1024,
            )
        self.assertIn("exceeds spendable limit", str(ctx_unr.exception))

    def test_pricing_provenance_cached_rates_reasoning_modes_and_extra_fees(self):
        # Missing/UNKNOWN pricing provenance rejected
        p_unk_pr = _strict_hosted_profile(str(self.root / "c-pr"), campaign_id="c-pr")
        p_unk_pr["pricing"]["provenance"] = "UNKNOWN"
        with self.assertRaises(policy.CheckError):
            hosted_policy.validate_hosted_profile(p_unk_pr)

        # Separate-rate reasoning + extra fee categories + higher cached rate
        p_sep = _strict_hosted_profile(
            str(self.root / "c-sep"), campaign_id="c-sep",
            cached_input_per_million="0.15",
            reasoning_billing="separate_rate",
            reasoning_per_million="0.40",
            extra_rates={"tool_call_fee": "0.001"},
            campaign_max_usd="0.20",
            per_request_max_usd="0.10",
            credit_allowance_usd="5.00",
            protected_reserve_usd="4.50",
        )
        hosted_policy.validate_hosted_profile(p_sep)
        wc = hosted_budget.compute_worst_case_reserve(
            p_sep["pricing"],
            {"model": "blitz-1", "messages": [{"role": "user", "content": "x"}]},
            max_completion_tokens=1024,
            max_reasoning_tokens=1024,
            extra_billable_worst_case={"tool_call_fee": 2},
        )
        # max_in_rate = max(0.10, 0.15) = 0.15/M; 261,120 * 0.15/M + 1024 * 0.50/M + 1024 * 0.40/M + 0.002
        # = 0.039168 + 0.000512 + 0.0004096 + 0.002 = 0.0420896
        self.assertEqual(wc["contractual_ceiling_usd"], "0.0420896")

        ch = hosted_budget.compute_charge(
            p_sep["pricing"],
            {
                "prompt_tokens": 1000,
                "cached_tokens": 200,
                "completion_tokens": 100,
                "reasoning_tokens": 50,
                "extra_billable": {"tool_call_fee": 2},
            },
        )
        # 800*0.10/M + 200*0.15/M + 100*0.50/M + 50*0.40/M + 0.002 = 0.00008 + 0.00003 + 0.00005 + 0.00002 + 0.002 = 0.00218
        self.assertEqual(ch["total_usd"], "0.00218")

    def test_authorization_mutation_rejected_across_qualify_ledger_and_resume(self):
        croot = self.root / "camp-mut"
        prof = build_mock_profile(
            str(croot), provider_persona="mock-acme-cached",
            campaign_id="camp-mut", tools_declared=False,
            campaign_max_usd="2.00", per_request_max_usd="0.50",
        )
        eng = MockHostedEngine(persona="mock-acme-cached")
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-acme-key": CANARY_SECRET})
        hosted_qualify.qualify_hosted_provider(
            prof, credential_provider=cp, inprocess_handler=eng.handle, run_tool_correlation=False,
        )
        req_count_after_qual = len(eng.requests)

        # Mutate authorization between qualify and run -> MUST fail closed with zero new mock server calls!
        weakened = copy.deepcopy(prof)
        weakened["authorization"]["campaign_max_usd"] = "9.99"
        with self.assertRaises(policy.CheckError) as ctx_run:
            hosted_runner.run_hosted(weakened, credential_provider=cp, inprocess_handler=eng.handle)
        self.assertIn("authorization_drift", str(ctx_run.exception))
        self.assertEqual(len(eng.requests), req_count_after_qual)

        # Mutate authorization directly on active ExpenditureLedger -> MUST fail closed!
        led_mut = hosted_budget.ExpenditureLedger(croot / "budget", weakened)
        with self.assertRaises(policy.CheckError) as ctx_led:
            led_mut.reserve(
                "r-mut", unit_id="u1", exchange_kind="capability",
                request_body={"model": "acme-pro-v2", "messages": [{"role": "user", "content": "x"}]},
                max_completion_tokens=64,
                max_reasoning_tokens=1024,
            )
        self.assertIn("authorization_drift", str(ctx_led.exception))

        # Run partial campaign, then attempt resume with modified authorization -> MUST fail closed!
        res_part = hosted_runner.run_hosted(prof, credential_provider=cp, inprocess_handler=eng.handle, interrupt_after=2)
        self.assertEqual(res_part["state"], "INTERRUPTED")
        req_count_after_part = len(eng.requests)
        prof_path = croot / "sections/hosted-baseline/profile.json"
        saved = json.loads(prof_path.read_text(encoding="utf-8"))
        saved["authorization"]["campaign_max_usd"] = "9.99"
        prof_path.write_text(json.dumps(saved), encoding="utf-8")
        with self.assertRaises(policy.CheckError):
            hosted_runner.resume_hosted(croot, credential_provider=cp, inprocess_handler=eng.handle)
        self.assertEqual(len(eng.requests), req_count_after_part)

    def test_cli_hosted_freeze_rejects_weakened_strict_profile(self):
        spec = _strict_hosted_profile(
            str(self.root / "cli-bad"), campaign_id="cli-bad",
            use_contractual_reservation=False,
        )
        sp = self.root / "bad-spec.json"
        outp = self.root / "bad-prof.json"
        sp.write_text(json.dumps(spec), encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "welp_next", "hosted", "freeze", str(sp), "-o", str(outp)],
            cwd=str(policy.PROJECT_ROOT),
            capture_output=True, text=True,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("use_contractual_reservation", (proc.stdout + proc.stderr))
        self.assertFalse(outp.exists())

    def test_multiprocess_shared_pool_contractual_enforcement(self):
        pool_dir = self.root / "shared-pool"
        # Two OS processes sharing credit=$4.55, protected=$4.50 -> $0.050 pool spendable.
        # Each process reserves $0.026624 (Nipux contractual cap=1024) -> AT MOST ONE process may succeed!
        script = f"""
import json, sys
from pathlib import Path
sys.path.insert(0, {str(policy.PROJECT_ROOT)!r})
sys.path.insert(0, {str(policy.PROJECT_ROOT / 'tests')!r})
from test_hosted_financial_enforcement import _strict_hosted_profile
from welp_next import hosted_budget, policy

cid = sys.argv[1]
croot = Path({str(self.root)!r}) / cid
p = _strict_hosted_profile(
    str(croot), campaign_id=cid,
    campaign_max_usd="0.050", per_request_max_usd="0.030",
    credit_allowance_usd="4.55", protected_reserve_usd="4.50",
)
p["authorization"]["credit_pool_path"] = {str(pool_dir)!r}
led = hosted_budget.ExpenditureLedger(croot / "budget", p)
try:
    t = led.reserve(f"r-{{cid}}", unit_id="u1", exchange_kind="qualification_probe",
                    request_body={{"model": "blitz-1", "messages": [{{"role": "user", "content": "hi"}}]}},
                    max_completion_tokens=1024)
    print("OK:" + t["reserved_usd"])
except policy.CheckError as exc:
    print("BLOCKED:" + str(exc))
"""
        p1 = subprocess.Popen([sys.executable, "-B", "-c", script, "mp-a"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        p2 = subprocess.Popen([sys.executable, "-B", "-c", script, "mp-b"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        out1, err1 = p1.communicate(timeout=30)
        out2, err2 = p2.communicate(timeout=30)
        self.assertEqual(p1.returncode, 0, err1)
        self.assertEqual(p2.returncode, 0, err2)
        outs = [out1.strip(), out2.strip()]
        ok_count = sum(o.startswith("OK:0.026624") for o in outs)
        blk_count = sum(o.startswith("BLOCKED:") and "pool" in o for o in outs)
        self.assertEqual(ok_count, 1, f"Expected exactly 1 contractual reservation across shared pool: {outs}")
        self.assertEqual(blk_count, 1, f"Expected exactly 1 pool block: {outs}")

        # A third campaign trying to join the SAME shared pool with a weaker protected_reserve_usd
        # ($4.40 < $4.50) or inflated credit_allowance_usd ($5.00 > $4.55) MUST fail closed!
        p_weak_pool = _strict_hosted_profile(
            str(self.root / "mp-weak"), campaign_id="mp-weak",
            campaign_max_usd="0.050", per_request_max_usd="0.030",
            credit_allowance_usd="4.55", protected_reserve_usd="4.40",
        )
        p_weak_pool["authorization"]["credit_pool_path"] = str(pool_dir)
        led_weak = hosted_budget.ExpenditureLedger(self.root / "mp-weak" / "budget", p_weak_pool)
        with self.assertRaises(policy.CheckError) as ctx_wp:
            led_weak.reserve(
                "r-weak", unit_id="u1", exchange_kind="qualification_probe",
                request_body={"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}]},
                max_completion_tokens=1024,
            )
        self.assertIn("pool_policy_conflict", str(ctx_wp.exception))


if __name__ == "__main__":
    unittest.main()
