"""Exact Decimal pricing, pre-dispatch reservations, credit protection, and ledger replay tests."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
from pathlib import Path
import shutil
import unittest

import support
from hosted_mock import build_mock_profile
from welp_next import hosted_budget, hosted_policy, policy


class HostedPricingAndBudgetTests(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir("hosted-budget")
        self.addCleanup(shutil.rmtree, self.work)

    def _profile(self, **kwargs):
        camp = self.work / kwargs.pop("campaign_id", "budget-camp")
        return build_mock_profile(str(camp), campaign_id=camp.name, **kwargs)

    def test_exact_decimal_inclusive_vs_separate_reasoning_and_cached_tokens(self):
        # 1. Nipux-style included_in_completion: reasoning tokens NOT double-billed!
        nipux_pricing = {
            "schedule_version": "nipux-2026-12-29",
            "effective_date": "2026-12-29",
            "currency": "USD",
            "provenance": "PROVIDER_REPORTED",
            "input_per_million": "0.10",
            "output_per_million": "0.50",
            "reasoning_billing": "included_in_completion",
        }
        # Reconcile Javi's retained Nipux diagnostic totals: 356 in, 643 out (113 reasoning)
        charge = hosted_budget.compute_charge(
            nipux_pricing,
            {"prompt_tokens": 356, "completion_tokens": 643, "reasoning_tokens": 113},
        )
        # 356 * 0.10 / 1e6 + 643 * 0.50 / 1e6 = 0.0000356 + 0.0003215 = 0.000357100000
        self.assertEqual(charge["total_usd"], "0.0003571")
        self.assertEqual(charge["reasoning_usd"], "0")

        # 2. Separate-rate reasoning + cached input tokens + extra rates
        acme_pricing = {
            "schedule_version": "acme-2026-12-29",
            "effective_date": "2026-12-29",
            "currency": "USD",
            "provenance": "PROVIDER_REPORTED",
            "input_per_million": "0.25",
            "cached_input_per_million": "0.05",
            "output_per_million": "1.00",
            "reasoning_billing": "separate_rate",
            "reasoning_per_million": "0.40",
            "extra_rates": {"web_search": "0.0025"},
        }
        charge2 = hosted_budget.compute_charge(
            acme_pricing,
            {
                "prompt_tokens": 1000,
                "cached_tokens": 400,
                "completion_tokens": 500,
                "reasoning_tokens": 200,
                "extra_billable": {"web_search": 2},
            },
        )
        # uncached input: 600 * 0.25/1e6 = 0.00015
        # cached input:   400 * 0.05/1e6 = 0.00002
        # output:         500 * 1.00/1e6 = 0.00050
        # reasoning:      200 * 0.40/1e6 = 0.00008
        # extra:          2 * 0.0025     = 0.00500
        # total = 0.005750000000
        self.assertEqual(charge2["total_usd"], "0.00575")
        self.assertEqual(charge2["cached_input_usd"], "0.00002")
        self.assertEqual(charge2["reasoning_usd"], "0.00008")
        self.assertEqual(charge2["extra_usd"], "0.005")

    def test_rejects_float_negative_missing_pricing_and_unbounded_tokens(self):
        # Float pricing rejected
        with self.assertRaises(policy.CheckError):
            hosted_policy.parse_decimal(0.10, "pricing.input_per_million")
        # Negative pricing rejected
        with self.assertRaises(policy.CheckError):
            hosted_policy.parse_decimal("-0.01", "pricing.input_per_million")
        # Missing separate reasoning_per_million rejected
        p = self._profile(provider_persona="mock-acme-cached")
        del p["pricing"]["reasoning_per_million"]
        with self.assertRaises(policy.CheckError):
            hosted_policy.validate_hosted_profile(p)
        # Missing max_reasoning_tokens for separate_rate rejected
        p2 = self._profile(provider_persona="mock-acme-cached")
        del p2["budgets"]["max_reasoning_tokens"]
        with self.assertRaises(policy.CheckError):
            hosted_policy.validate_hosted_profile(p2)
        # Unbounded completion tokens rejected in worst-case reserve
        p3 = self._profile()
        with self.assertRaises(policy.CheckError):
            hosted_budget.compute_worst_case_reserve(p3["pricing"], {"messages": []}, max_completion_tokens=0)

    def test_credit_only_prepaid_enforcement_gate_for_live_hosted_api(self):
        p = self._profile()
        p["evidence_kind"] = "HOSTED_API"
        p["provider"]["endpoint_origin"] = "https://api.example.com"
        p["credentials"] = {"source": "env", "ref": "TEST_HOSTED_KEY"}
        p["publication_disposition"] = "PRIVATE_PENDING_REVIEW"
        p["authorization"]["credit_only_required"] = True
        p["authorization"]["provider_prepaid_enforcement"]["verified"] = False
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_policy.validate_hosted_profile(p)
        self.assertIn("provider-side prepaid", str(ctx.exception))

        # Succeeds when verified=True
        p["authorization"]["provider_prepaid_enforcement"]["verified"] = True
        hosted_policy.validate_hosted_profile(p)

    def test_reserve_boundaries_per_request_campaign_protected_reserve_and_max_requests(self):
        # Credit $1.00, protected_reserve $0.80 -> spendable limit is $0.20 (even though campaign_max is $0.50)
        p = self._profile(
            campaign_max_usd="0.50",
            per_request_max_usd="0.15",
            credit_allowance_usd="1.00",
            protected_reserve_usd="0.80",
            max_requests=2,
        )
        ledger = hosted_budget.ExpenditureLedger(Path(p["campaign_root"]) / "budget", p)
        self.assertEqual(hosted_budget.effective_spendable_limit(p["authorization"]), Decimal("0.20"))

        # Request exceeding per_request_max_usd ($0.15) is refused pre-dispatch
        with self.assertRaises(policy.CheckError) as ctx:
            ledger.reserve("r-huge", unit_id="u1", exchange_kind="capability",
                           request_body={"messages": [{"role": "user", "content": "hi"}]},
                           max_completion_tokens=400000)  # 400k * $0.50/M = $0.20 > $0.15
        self.assertIn("per_request_max_usd", str(ctx.exception))

        # Two valid small reservations succeed, third exceeds max_requests=2
        ledger.reserve("r1", unit_id="u1", exchange_kind="capability",
                       request_body={"messages": [{"role": "user", "content": "a"}]},
                       max_completion_tokens=1000)
        ledger.settle("r1", {"prompt_tokens": 10, "completion_tokens": 20})
        ledger.reserve("r2", unit_id="u2", exchange_kind="capability",
                       request_body={"messages": [{"role": "user", "content": "b"}]},
                       max_completion_tokens=1000)
        ledger.settle("r2", {"prompt_tokens": 10, "completion_tokens": 20})
        with self.assertRaises(policy.CheckError) as ctx:
            ledger.reserve("r3", unit_id="u3", exchange_kind="capability",
                           request_body={"messages": [{"role": "user", "content": "c"}]},
                           max_completion_tokens=1000)
        self.assertIn("max_requests", str(ctx.exception))

    def test_ambiguous_timeout_preserves_full_reserve_forbids_retry_and_reconciles(self):
        p = self._profile(
            campaign_max_usd="0.10",
            per_request_max_usd="0.08",
            credit_allowance_usd="1.00",
            protected_reserve_usd="0.10",
            max_requests=10,
        )
        bdir = Path(p["campaign_root"]) / "budget"
        ledger = hosted_budget.ExpenditureLedger(bdir, p)
        t1 = ledger.reserve("r-timeout", unit_id="u1", exchange_kind="capability",
                            request_body={"messages": [{"role": "user", "content": "hello"}]},
                            max_completion_tokens=120000)  # ~$0.06003
        unres = ledger.mark_unresolved("r-timeout", reason="ambiguous_timeout")
        self.assertFalse(unres["auto_retry_allowed"])
        self.assertEqual(unres["reserved_usd"], t1["reserved_usd"])

        # Remaining spendable (~$0.03997) blocks a second $0.06 reservation!
        with self.assertRaises(policy.CheckError) as ctx:
            ledger.reserve("r-second", unit_id="u2", exchange_kind="capability",
                           request_body={"messages": [{"role": "user", "content": "hello"}]},
                           max_completion_tokens=120000)
        self.assertIn("exceeds spendable limit", str(ctx.exception))

        # Explicit operator reconciliation settles exact provider-confirmed amount and frees unused reserve
        rec = ledger.reconcile_unresolved(
            "r-timeout",
            provider_confirmed_usd="0.0012",
            reconciled_by="test-owner",
            note="portal-receipt-42",
        )
        self.assertEqual(rec["provider_confirmed_usd"], "0.0012")
        st = ledger.state()
        self.assertEqual(st["unresolved_usd"], "0")
        self.assertEqual(st["provider_confirmed_usd"], "0.0012")

        # Now the second reservation succeeds!
        ledger.reserve("r-second", unit_id="u2", exchange_kind="capability",
                       request_body={"messages": [{"role": "user", "content": "hello"}]},
                       max_completion_tokens=120000)

    def test_duplicate_reservation_duplicate_settlement_overrun_and_tamper_detection(self):
        p = self._profile()
        bdir = Path(p["campaign_root"]) / "budget"
        ledger = hosted_budget.ExpenditureLedger(bdir, p)
        ledger.reserve("r-dup", unit_id="u1", exchange_kind="capability",
                       request_body={"messages": [{"role": "user", "content": "x"}]},
                       max_completion_tokens=100)
        with self.assertRaises(policy.CheckError):
            ledger.reserve("r-dup", unit_id="u1", exchange_kind="capability",
                           request_body={"messages": [{"role": "user", "content": "x"}]},
                           max_completion_tokens=100)
        # Normal settlement + duplicate settlement rejection
        ledger.settle("r-dup", {"prompt_tokens": 10, "completion_tokens": 50})
        with self.assertRaises(policy.CheckError):
            ledger.settle("r-dup", {"prompt_tokens": 10, "completion_tokens": 50})

        # Reservation overrun records the audit event AND fails closed!
        ledger.reserve("r-over", unit_id="u2", exchange_kind="capability",
                       request_body={"messages": [{"role": "user", "content": "x"}]},
                       max_completion_tokens=100)
        with self.assertRaises(policy.CheckError) as ctx_over:
            ledger.settle("r-over", {"prompt_tokens": 10, "completion_tokens": 500000})
        self.assertIn("exceeded reserved", str(ctx_over.exception))

        # Offline reconstruction matches state
        rebuilt = hosted_budget.reconstruct_ledger(bdir / "ledger.jsonl", p["authorization"], p["pricing"])
        self.assertEqual(rebuilt["settled_usd"], ledger.state()["settled_usd"])

        # Tampering with ledger entry (altering settled charge) is caught on offline replay!
        raw_lines = (bdir / "ledger.jsonl").read_text(encoding="utf-8").splitlines()
        tampered = json.loads(raw_lines[-1])
        tampered["estimated_usd"] = "0.000000000001"
        raw_lines[-1] = json.dumps(tampered)
        (bdir / "ledger.jsonl").write_text("\n".join(raw_lines) + "\n", encoding="utf-8")
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_budget.reconstruct_ledger(bdir / "ledger.jsonl", p["authorization"], p["pricing"])
        self.assertIn("tampered", str(ctx.exception))

    def test_concurrent_reservations_never_exceed_budget_cap(self):
        # Allow exactly $0.05 total; each request reserves ~$0.015 -> at most 3 of 10 threads may succeed!
        p = self._profile(
            campaign_max_usd="0.05",
            per_request_max_usd="0.02",
            credit_allowance_usd="1.00",
            protected_reserve_usd="0.10",
            max_requests=20,
        )
        bdir = Path(p["campaign_root"]) / "budget"
        ledger = hosted_budget.ExpenditureLedger(bdir, p)

        def _try(idx: int) -> bool:
            try:
                ledger.reserve(
                    f"conc-{idx}",
                    unit_id=f"u-{idx}",
                    exchange_kind="capability",
                    request_body={"messages": [{"role": "user", "content": "hi"}]},
                    max_completion_tokens=30000,  # $0.01503
                )
                return True
            except policy.CheckError:
                return False

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(_try, range(10)))
        self.assertEqual(sum(results), 3)
        st = hosted_budget.reconstruct_ledger(bdir / "ledger.jsonl", p["authorization"], p["pricing"])
        self.assertLessEqual(Decimal(st["outstanding_reserved_usd"]), Decimal("0.05"))


if __name__ == "__main__":
    unittest.main()
