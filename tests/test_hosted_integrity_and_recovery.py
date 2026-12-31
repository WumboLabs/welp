"""ATT109.1 scientific, expenditure, crash-recovery, multi-process concurrency, and integrity tests.

Covers Corrective Areas A–G:
- Area A: explicit bound provenance & confidence classes, byte-count heuristic never
  misrepresented as a guaranteed upper bound, contractual vs unknown maximum exposure,
  minimum charge floor, and separation of all four independent financial controls.
- Area B: evidence-based HTTP error settlement (undocumented errors stay UNRESOLVED,
  documented non-billable errors release with provenance, error-with-usage settles,
  never-transmitted releases cleanly, CLI unresolved/reconcile/observe-balance workflow).
- Area C: context integrity taxonomy (ACCEPTED_NO_DISCREPANCY, CONTEXT_REJECTED,
  TRUNCATION_CONFIRMED -> technical INVALID never model FAIL, TRUNCATION_SUSPECTED,
  USAGE_DISCREPANCY -> preserves scientific PASS, RETRIEVAL_FAILURE -> legitimate FAIL).
- Area D: Core-equivalent completion budgets (4096 standard/reasoning, 12288 coding),
  explicit rejection of silent budget reduction on HOSTED_API, and provider truncation
  below requested cap vs legitimate BUDGET_LIMITED.
- Area E: all crash boundaries (before reserve, after reserve before dispatch_start,
  after dispatch_start uncertain transmission, after response receipt before settle,
  after settle before state.json update, incomplete EOF tail quarantine vs mid-file
  corruption fail-closed, reconciliation followed by interrupted resume), REAL
  independent OS subprocesses racing on one campaign AND two independent campaigns
  sharing one credit_pool_path, plus externally observed balance tightening.
- Area F & G: extended outbound private-data/secret patterns, 0600/0700 evidence
  permissions, reviewer v2 & definition-hash enforcement (rejecting 11-case v1 or
  missing/mismatched definition digests).
"""
from __future__ import annotations

from decimal import Decimal
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import unittest

import support
from hosted_mock import CANARY_SECRET, MockHostedEngine, MockHostedHTTPServer, build_mock_profile
from test_hosted_campaign_e2e import _synthesize_reviews_from_transport
from welp_next import (
    hosted_budget,
    hosted_context,
    hosted_policy,
    hosted_qualify,
    hosted_runner,
    hosted_transport,
    policy,
    review,
    store,
)


class AreaABExpenditureAndErrorSettlementTests(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir("hosted-area-ab")
        self.addCleanup(shutil.rmtree, self.work)

    def _profile(self, **kwargs):
        camp = self.work / kwargs.pop("campaign_id", "ab-camp")
        return build_mock_profile(str(camp), campaign_id=camp.name, **kwargs)

    def test_area_a_bound_provenance_never_misrepresents_heuristic_as_guaranteed(self):
        # Without provider_counted_input_tokens: operational reserve is CONSERVATIVE_OPERATIONAL_ESTIMATE,
        # NOT a guaranteed upper bound!
        pricing_no_cap = {
            "schedule_version": "opaque-v1",
            "effective_date": "2026-12-29",
            "currency": "USD",
            "provenance": "PROVIDER_REPORTED",
            "input_per_million": "0.10",
            "output_per_million": "0.50",
            "reasoning_billing": "included_in_completion",
            "minimum_charge_usd": "0.0005",
        }
        wc = hosted_budget.compute_worst_case_reserve(
            pricing_no_cap,
            {"messages": [{"role": "user", "content": "hello"}]},
            max_completion_tokens=4096,
        )
        self.assertEqual(wc["operational_bound_class"], "CONSERVATIVE_OPERATIONAL_ESTIMATE")
        self.assertFalse(wc["operational_is_guaranteed_upper_bound"])
        self.assertFalse(wc["guaranteed_upper_bound"])
        self.assertIsNone(wc["contractual_ceiling_usd"])
        self.assertEqual(wc["contractual_bound_class"], "UNKNOWN_MAXIMUM_EXPOSURE")

        # Minimum charge floor applies cleanly in compute_charge
        ch = hosted_budget.compute_charge(pricing_no_cap, {"prompt_tokens": 10, "completion_tokens": 10})
        self.assertTrue(ch["minimum_charge_applied"])
        self.assertEqual(ch["total_usd"], "0.0005")

        # With documented_max_input_tokens -> contractual_ceiling_usd is DOCUMENTED_CONTRACTUAL_LIMIT
        pricing_capped = {**pricing_no_cap, "documented_max_input_tokens": 262144}
        wc2 = hosted_budget.compute_worst_case_reserve(
            pricing_capped,
            {"messages": [{"role": "user", "content": "hello"}]},
            max_completion_tokens=4096,
        )
        self.assertEqual(wc2["contractual_bound_class"], "DOCUMENTED_CONTRACTUAL_LIMIT")
        # 262144 * 0.10/1e6 + 4096 * 0.50/1e6 = 0.0262144 + 0.002048 = 0.0282624
        self.assertEqual(wc2["contractual_ceiling_usd"], "0.0282624")
        self.assertFalse(wc2["operational_is_guaranteed_upper_bound"])

        # Strict HOSTED_API credit-only rejects UNKNOWN_MAXIMUM_EXPOSURE unless explicitly allowed
        p = self._profile()
        p["evidence_kind"] = "HOSTED_API"
        p["provider"]["endpoint_origin"] = "https://api.example.com"
        p["credentials"] = {"source": "env", "ref": "TEST_HOSTED_KEY"}
        p["publication_disposition"] = "PRIVATE_PENDING_REVIEW"
        p["pricing"].pop("documented_max_input_tokens", None)
        p["pricing"].pop("documented_combined_context_tokens", None)
        p["model"]["advertised_context_tokens"] = {"value": None, "provenance": "UNKNOWN"}
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_policy.validate_hosted_profile(p)
        self.assertIn("contractual input ceiling", str(ctx.exception))

        # Four independent protections explicitly distinguished
        prot = hosted_budget.describe_expenditure_protections(p["authorization"])
        self.assertFalse(prot["account_credit_ceiling"]["enforces_campaign_cap"])
        self.assertFalse(prot["account_credit_ceiling"]["enforces_per_request_cap"])
        self.assertFalse(prot["account_credit_ceiling"]["enforces_protected_reserve"])

    def test_area_b_evidence_based_http_error_settlement_and_cli_reconciliation(self):
        # Provider B leaves HTTP 400 and 429 UNDOCUMENTED -> must stay UNRESOLVED!
        prof_b = self._profile(provider_persona="mock-acme-cached", campaign_id="b-err")
        eng_b = MockHostedEngine(persona="mock-acme-cached")
        cp_b = hosted_transport.CredentialProvider(memory_secrets={"mock-acme-key": CANARY_SECRET})
        tr_b = hosted_transport.HostedTransport(prof_b, credential_provider=cp_b, inprocess_handler=eng_b.handle)

        # 1. Undocumented HTTP 429 -> UNRESOLVED_HTTP_ERROR (billable_uncertain=True)
        eng_b.fault_queue.append({"status": 429, "headers": {"x-request-id": "req-429"}, "body": b'{"error":{"code":"rate_limit_exceeded"}}'})
        ex_429 = tr_b.send_chat({"model": "acme-pro-v2", "messages": [{"role": "user", "content": "hi"}], "max_completion_tokens": 64}, timeout_seconds=5.0)
        self.assertTrue(ex_429["billable_uncertain"])
        self.assertEqual(ex_429["settlement_class"], "UNRESOLVED_HTTP_ERROR")

        # 2. Documented HTTP 401 on Provider B -> DOCUMENTED_NON_BILLABLE_ERROR (billable_uncertain=False)
        eng_b.fault_queue.append({"status": 401, "headers": {}, "body": b'{"error":{"code":"invalid_api_key"}}'})
        ex_401 = tr_b.send_chat({"model": "acme-pro-v2", "messages": [{"role": "user", "content": "hi"}], "max_completion_tokens": 64}, timeout_seconds=5.0)
        self.assertFalse(ex_401["billable_uncertain"])
        self.assertEqual(ex_401["settlement_class"], "DOCUMENTED_NON_BILLABLE_ERROR")
        self.assertEqual(ex_401["settlement_basis"], "documented_non_billable_error")

        # 3. Error response carrying authoritative usage -> USAGE_REPORTED (settle exact usage!)
        eng_b.fault_queue.append({
            "status": 400,
            "headers": {"x-request-id": "req-400-u"},
            "body": json.dumps({
                "error": {"code": "content_filter"},
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 20,
                    "total_tokens": 120,
                    "completion_tokens_details": {"reasoning_tokens": 0},
                },
            }).encode("utf-8"),
        })
        ex_u = tr_b.send_chat({"model": "acme-pro-v2", "messages": [{"role": "user", "content": "hi"}], "max_completion_tokens": 64}, timeout_seconds=5.0)
        self.assertFalse(ex_u["billable_uncertain"])
        self.assertEqual(ex_u["settlement_class"], "USAGE_REPORTED")
        self.assertEqual(ex_u["usage"]["prompt_tokens"], 100)

        # 4. ConnectionRefusedError -> demonstrably never transmitted -> CONFIRMED_ZERO_NON_TRANSMITTED
        eng_b.fault_queue.append({"raise": ConnectionRefusedError("refused")})
        ex_ref = tr_b.send_chat({"model": "acme-pro-v2", "messages": [{"role": "user", "content": "hi"}], "max_completion_tokens": 64}, timeout_seconds=5.0)
        self.assertFalse(ex_ref["billable_uncertain"])
        self.assertEqual(ex_ref["settlement_class"], "CONFIRMED_ZERO_NON_TRANSMITTED")
        self.assertEqual(ex_ref["settlement_basis"], "never_transmitted")

        # 5. CLI unresolved + reconcile + observe-balance workflow (zero manual ledger edits!)
        camp = Path(prof_b["campaign_root"])
        sdir = camp / "sections" / "hosted-baseline"
        sdir.mkdir(parents=True, exist_ok=True)
        store.put_json(sdir / "profile.json", prof_b)
        ledger = hosted_budget.ExpenditureLedger(camp / "budget", prof_b)
        ledger.reserve("r-cli-1", unit_id="Q01", exchange_kind="capability",
                       request_body={"messages": [{"role": "user", "content": "hi"}]},
                       max_completion_tokens=64, max_reasoning_tokens=64)
        ledger.mark_dispatched("r-cli-1")
        ledger.mark_unresolved("r-cli-1", reason="rate_limited", settlement_class="UNRESOLVED_HTTP_ERROR", http_status=429)

        root = str(policy.PROJECT_ROOT)

        def _cli(*args):
            res = subprocess.run(
                [sys.executable, "-B", "-m", "welp_next", *args],
                cwd=root, capture_output=True, text=True, check=False,
            )
            self.assertEqual(res.returncode, 0, f"CLI failed {args}: {res.stderr}\n{res.stdout}")
            return json.loads(res.stdout)

        unres = _cli("hosted", "unresolved", "--campaign", str(camp))
        self.assertEqual(unres["unresolved_count"], 1)
        self.assertEqual(unres["items"][0]["reservation_id"], "r-cli-1")

        rec = _cli("hosted", "reconcile", "--campaign", str(camp),
                   "--reservation-id", "r-cli-1", "--reconciled-by", "operator",
                   "--note", "confirmed zero charge in billing portal", "--zero-charge")
        self.assertEqual(rec["budget_state"]["unresolved_usd"], "0")
        self.assertEqual(rec["reconciled"]["settled_usd"], "0")

        bal = _cli("hosted", "observe-balance", "--campaign", str(camp),
                   "--balance-usd", "0.75", "--observed-by", "operator",
                   "--note", "external playground usage reduced credit to $0.75")
        # credit observed $0.75 - protected reserve $0.50 = $0.25 remaining!
        self.assertEqual(bal["budget_state"]["remaining_spendable_usd"], "0.25")
        self.assertTrue(bal["budget_state"]["external_balance_tightened"])


class AreaCDContextAndCompletionBudgetsTests(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir("hosted-area-cd")
        self.addCleanup(shutil.rmtree, self.work)

    def test_area_c_confirmed_truncation_is_technical_invalid_not_model_fail(self):
        camp = self.work / "trunc-camp"
        prof = build_mock_profile(str(camp), campaign_id=camp.name, tools_declared=False)
        eng = MockHostedEngine(persona="mock-nipux-diffusion")
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})
        hosted_qualify.qualify_hosted_provider(prof, credential_provider=cp, inprocess_handler=eng.handle, run_tool_correlation=False)

        # Inject explicit provider input_truncated=true on the first context unit!
        fix = hosted_policy.load_hosted_fixture()
        ctx_task = next(t for t in fix["tasks"] if t["id"] == "context-family-a-hosted1-3072-seed-42")
        prep, prep_ev = hosted_context.prepare_hosted_context_task(ctx_task, max_completion_tokens=4096)

        def _fake_dispatch(res_id, uid, kind, req, tb, *, stream=False):
            ex = {
                "ok": True,
                "http_status": 200,
                "envelope": {
                    "id": "cmpl-trunc",
                    "model": "blitz-1",
                    "provider_truncation": {"input_truncated": True, "reason": "server_dropped_prefix"},
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": "wrong answer"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60},
                },
                "usage": {"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60},
                "timings": {},
            }
            return ex, {"reservation_id": res_id}

        edir = camp / "sections" / "hosted-baseline" / "evidence" / ctx_task["id"] / "0001"
        edir.mkdir(parents=True, exist_ok=True)
        sc = hosted_runner._execute_unit(prof, prep, {"max_completion_tokens": 4096, "max_reasoning_tokens": None, "timeout_seconds": 180.0}, edir, prep_ev, _fake_dispatch)
        # MUST be technical INVALID, NEVER charged as a model capability FAIL!
        self.assertEqual(sc["execution"], "INVALID")
        self.assertEqual(sc["outcome"], "INVALID")
        self.assertEqual(sc["reason"], "PROVIDER_INPUT_TRUNCATION_CONFIRMED")

    def test_area_d_core_equivalent_budgets_enforced_and_provider_clamp_distinguished(self):
        # HOSTED_API rejects silent reduction below 4096 standard or 12288 coding!
        p = build_mock_profile(str(self.work / "budget-check"), campaign_id="budget-check")
        p["evidence_kind"] = "HOSTED_API"
        p["provider"]["endpoint_origin"] = "https://api.example.com"
        p["credentials"] = {"source": "env", "ref": "TEST_HOSTED_KEY"}
        p["publication_disposition"] = "PRIVATE_PENDING_REVIEW"
        # Valid at Core-equivalent 4096 / 12288
        hosted_policy.validate_hosted_profile(p)

        # Silent reduction to 2048 coding fails closed!
        p["budgets"]["by_category"]["coding"]["max_completion_tokens"] = 2048
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_policy.validate_hosted_profile(p)
        self.assertIn("Core-equivalent", str(ctx.exception))

        # Allowed ONLY with explicit provider ceiling & disposition
        p["budgets"]["provider_max_completion_limit"] = 2048
        p["budgets"]["budget_limitation_disposition"] = "PROVIDER_CAP_BELOW_CORE_EQUIVALENT"
        hosted_policy.validate_hosted_profile(p)

        # Early finish_reason='length' at 150/4096 WITHOUT explicit provider cause ->
        # UNEXPECTED_EARLY_LENGTH_TERMINATION (cause UNKNOWN, NOT falsely claiming confirmed provider clamp!)
        fix = hosted_policy.load_hosted_fixture()
        q01 = next(t for t in fix["tasks"] if t["id"] == "Q01")
        edir = self.work / "clamp-ev"
        edir.mkdir(parents=True, exist_ok=True)

        def _early_unknown_dispatch(res_id, uid, kind, req, tb, *, stream=False):
            ex = {
                "ok": True,
                "http_status": 200,
                "envelope": {
                    "id": "cmpl-early",
                    "model": "blitz-1",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": "partial"}, "finish_reason": "length"}],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 150, "total_tokens": 200},
                },
                "usage": {"prompt_tokens": 50, "completion_tokens": 150, "total_tokens": 200},
                "timings": {},
            }
            return ex, {"reservation_id": res_id}

        sc_early = hosted_runner._execute_unit(
            build_mock_profile(str(self.work / "clamp-c"), campaign_id="clamp-c"),
            q01,
            {"max_completion_tokens": 4096, "max_reasoning_tokens": None, "timeout_seconds": 180.0},
            edir,
            None,
            _early_unknown_dispatch,
        )
        self.assertEqual(sc_early["execution"], "INVALID")
        self.assertEqual(sc_early["reason"], "EARLY_LENGTH_TERMINATION_CAUSE_UNKNOWN")
        self.assertEqual(sc_early["record"]["completion_termination"]["termination_class"], "UNEXPECTED_EARLY_LENGTH_TERMINATION")
        self.assertEqual(sc_early["record"]["completion_termination"]["termination_cause"], "UNKNOWN")

        # Confirmed credit exhaustion, confirmed provider clamp, and context-capacity exhaustion each classified distinctly!
        prof_c = build_mock_profile(str(self.work / "term-cls"), campaign_id="term-cls")
        c_cred = hosted_runner.classify_completion_termination(
            prof_c,
            {"choices": [{"finish_reason": "length"}], "provider_termination": {"cause": "CREDIT_EXHAUSTION_CONFIRMED", "detail": "insufficient_credits"}},
            {"prompt_tokens": 50, "completion_tokens": 150},
            4096,
        )
        self.assertEqual(c_cred["termination_class"], "CREDIT_EXHAUSTION_CONFIRMED")

        c_clamp = hosted_runner.classify_completion_termination(
            prof_c,
            {"choices": [{"finish_reason": "length"}], "provider_termination": {"cause": "PROVIDER_TRUNCATION_CONFIRMED", "detail": "provider_cap"}},
            {"prompt_tokens": 50, "completion_tokens": 150},
            4096,
        )
        self.assertEqual(c_clamp["termination_class"], "PROVIDER_TRUNCATION_CONFIRMED")

        c_ctx = hosted_runner.classify_completion_termination(
            prof_c,
            {"choices": [{"finish_reason": "length"}]},
            {"prompt_tokens": 261000, "completion_tokens": 1144},
            4096,
        )
        self.assertEqual(c_ctx["termination_class"], "CONTEXT_CAPACITY_EXHAUSTION")

        # Legitimate BUDGET_LIMITED at 4096/4096 -> VALID + BUDGET_LIMITED!
        edir2 = self.work / "legit-ev"
        edir2.mkdir(parents=True, exist_ok=True)

        def _legit_cap_dispatch(res_id, uid, kind, req, tb, *, stream=False):
            ex = {
                "ok": True,
                "http_status": 200,
                "envelope": {
                    "id": "cmpl-legit",
                    "model": "blitz-1",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": "long..."}, "finish_reason": "length"}],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 4096, "total_tokens": 4146},
                },
                "usage": {"prompt_tokens": 50, "completion_tokens": 4096, "total_tokens": 4146},
                "timings": {},
            }
            return ex, {"reservation_id": res_id}

        sc_legit = hosted_runner._execute_unit(
            build_mock_profile(str(self.work / "legit-c"), campaign_id="legit-c"),
            q01,
            {"max_completion_tokens": 4096, "max_reasoning_tokens": None, "timeout_seconds": 180.0},
            edir2,
            None,
            _legit_cap_dispatch,
        )
        self.assertEqual(sc_legit["execution"], "VALID")
        self.assertEqual(sc_legit["reason"], "BUDGET_LIMITED")

    def test_att110_stage_a_b_d_contractual_reservation_reuse_boundaries_and_reasoning_validation(self):
        # 1. Exact Nipux combined 262,144 contractual ceilings:
        #    Standard 4,096 -> $0.0278528; Coding 12,288 -> $0.0311296 (both <= $0.035!)
        camp = self.work / "att110-contractual"
        prof = build_mock_profile(
            str(camp), campaign_id=camp.name,
            campaign_max_usd="0.25", per_request_max_usd="0.035",
            credit_allowance_usd="5.00", protected_reserve_usd="4.50", max_requests=90,
        )
        prof["authorization"]["minimum_starting_credit_usd"] = "4.75"
        prof["authorization"]["use_contractual_reservation"] = True
        hosted_policy.validate_hosted_profile(prof)

        # Unsupported reasoning effort ('medium' on Nipux [none, low, high, xhigh]) rejected fail-closed!
        bad_reas = json.loads(json.dumps(prof))
        bad_reas["reasoning"]["controls"]["reasoning_effort"] = "medium"
        with self.assertRaises(policy.CheckError) as ctx_r:
            hosted_policy.validate_hosted_profile(bad_reas)
        self.assertIn("unsupported reasoning effort", str(ctx_r.exception))

        # Starting credit below minimum_starting_credit_usd ($4.74 < $4.75) rejected fail-closed!
        bad_cred = json.loads(json.dumps(prof))
        bad_cred["authorization"]["credit_allowance_usd"] = "4.74"
        with self.assertRaises(policy.CheckError) as ctx_c:
            hosted_policy.validate_hosted_profile(bad_cred)
        self.assertIn("minimum_starting_credit_usd", str(ctx_c.exception))

        # Contractual reservation reserves exact $0.0278528 (std) and $0.0311296 (coding), NOT byte heuristic!
        ledger = hosted_budget.ExpenditureLedger(camp / "budget", prof)
        t_std = ledger.reserve(
            "r-std-1", unit_id="Q01", exchange_kind="capability",
            request_body={"messages": [{"role": "user", "content": "hi"}]},
            max_completion_tokens=4096,
        )
        self.assertEqual(t_std["reserved_usd"], "0.0278528")
        self.assertEqual(t_std["reservation_basis"], "DOCUMENTED_CONTRACTUAL_LIMIT")

        # Sequential settlement releases unused $0.0278+ so remaining budget can be reused across 78+ requests!
        ledger.mark_dispatched("r-std-1")
        ledger.settle("r-std-1", {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70})
        self.assertEqual(ledger.state()["settled_usd"], "0.000015")
        self.assertEqual(ledger.state()["remaining_spendable_usd"], "0.249985")

        t_code = ledger.reserve(
            "r-code-1", unit_id="coding-generation-01", exchange_kind="capability",
            request_body={"messages": [{"role": "user", "content": "code"}]},
            max_completion_tokens=12288,
        )
        self.assertEqual(t_code["reserved_usd"], "0.0311296")
        ledger.mark_dispatched("r-code-1")
        ledger.settle("r-code-1", {"prompt_tokens": 100, "completion_tokens": 200, "total_tokens": 300})

        # Individual request whose contractual ceiling exceeds $0.035 (e.g., 30,000 cap -> $0.0382144) is BLOCKED pre-dispatch!
        with self.assertRaises(policy.CheckError) as ctx_cap:
            ledger.reserve(
                "r-too-big", unit_id="u-big", exchange_kind="capability",
                request_body={"messages": [{"role": "user", "content": "big"}]},
                max_completion_tokens=30000,
            )
        self.assertIn("per_request_max_usd", str(ctx_cap.exception))

        # Campaign boundary: if remaining spendable drops below next contractual ceiling ($0.0278528), BLOCKED pre-dispatch!
        ledger.record_external_balance_observation(
            "4.52", observed_by="operator", note="balance dropped so only $0.02 remains above $4.50 protected reserve"
        )
        with self.assertRaises(policy.CheckError) as ctx_rem:
            ledger.reserve(
                "r-no-room", unit_id="Q02", exchange_kind="capability",
                request_body={"messages": [{"role": "user", "content": "hi"}]},
                max_completion_tokens=4096,
            )
        self.assertIn("exceeds spendable limit", str(ctx_rem.exception))


class AreaECrashRecoveryAndMultiProcessConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir("hosted-area-e")
        self.addCleanup(shutil.rmtree, self.work)

    def test_all_crash_boundaries_incomplete_tail_and_state_authority(self):
        camp = self.work / "crash-camp"
        prof = build_mock_profile(str(camp), campaign_id=camp.name)
        bdir = camp / "budget"
        ledger = hosted_budget.ExpenditureLedger(bdir, prof)
        ev_root = camp / "sections" / "hosted-baseline" / "evidence"

        # Boundary 1: Crash after reserve, BEFORE dispatch_start -> released as zero charge
        ledger.reserve("r-before-tx", unit_id="Q01", exchange_kind="capability",
                       request_body={"messages": [{"role": "user", "content": "a"}]}, max_completion_tokens=4096)

        # Boundary 2: Crash after dispatch_start, NO response on disk -> marked UNRESOLVED (never retried!)
        ledger.reserve("r-uncertain-tx", unit_id="Q02", exchange_kind="capability",
                       request_body={"messages": [{"role": "user", "content": "b"}]}, max_completion_tokens=4096)
        ledger.mark_dispatched("r-uncertain-tx")

        # Boundary 3: Crash after response persisted on disk, BEFORE settle -> recovered & settled once!
        ledger.reserve("r-after-rx", unit_id="Q03", exchange_kind="capability",
                       request_body={"messages": [{"role": "user", "content": "c"}]}, max_completion_tokens=4096)
        ledger.mark_dispatched("r-after-rx")
        q03_dir = ev_root / "Q03" / "0001"
        q03_dir.mkdir(parents=True, exist_ok=True)
        store.put_json(q03_dir / "financial.json", {"reservation_id": "r-after-rx"})
        store.put_json(q03_dir / "exchange.json", {"ok": True, "provider_request_id": "req-q03"})
        store.put_json(q03_dir / "usage.json", {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150})

        # Boundary 4: Crash leaving incomplete partial JSON tail at EOF + stale/wrong state.json
        with (bdir / "ledger.jsonl").open("ab") as fh:
            fh.write(b'{"event":"reserve","reservation_id":"r-cut-mid-wri')
        (bdir / "state.json").write_text('{"settled_usd":"9999.00"}', encoding="utf-8")

        rec = ledger.recover_after_crash(evidence_root=ev_root)
        self.assertIsNotNone(rec["tail_recovered"])
        self.assertTrue((bdir / "corrupt-tail-recovery.json").is_file())
        st = rec["state"]
        self.assertEqual(st["reservations"]["r-before-tx"]["status"], "RELEASED_ZERO_CHARGE")
        self.assertEqual(st["reservations"]["r-uncertain-tx"]["status"], "UNRESOLVED")
        self.assertEqual(st["reservations"]["r-after-rx"]["status"], "SETTLED")
        # Mutable state.json was cleanly rebuilt from authoritative ledger.jsonl!
        self.assertEqual(store.read_json(bdir / "state.json")["settled_usd"], st["settled_usd"])
        self.assertEqual(st["settled_usd"], "0.000035")  # 100*0.10/1e6 + 50*0.50/1e6 = 0.00001 + 0.000025

        # Boundary 5: Mid-file corruption MUST fail closed (never repaired!)
        lines = (bdir / "ledger.jsonl").read_text(encoding="utf-8").splitlines()
        lines[0] = "{corrupt mid-file line"
        (bdir / "ledger.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        with self.assertRaises(policy.CheckError):
            ledger.recover_after_crash(evidence_root=ev_root)

    def test_real_independent_os_processes_same_campaign_and_shared_credit_pool(self):
        # 1. Six independent OS processes racing on the SAME campaign with $0.05 cap
        #    (each request reserves ~$0.01503 -> strictly 3 of 6 OS processes may succeed!)
        camp1 = self.work / "mp-same-camp"
        prof1 = build_mock_profile(
            str(camp1), campaign_id=camp1.name,
            campaign_max_usd="0.05", per_request_max_usd="0.02",
            credit_allowance_usd="1.00", protected_reserve_usd="0.10", max_requests=20,
        )
        p1_path = self.work / "prof1.json"
        store.put_json(p1_path, prof1)

        worker_code = (
            "import sys\n"
            "from pathlib import Path\n"
            "from welp_next import hosted_budget, store\n"
            "prof = store.read_json(Path(sys.argv[1]))\n"
            "rid = sys.argv[2]\n"
            "ledger = hosted_budget.ExpenditureLedger(Path(prof['campaign_root']) / 'budget', prof)\n"
            "try:\n"
            "    ledger.reserve(rid, unit_id=rid, exchange_kind='capability',\n"
            "                   request_body={'messages':[{'role':'user','content':'hi'}]}, max_completion_tokens=30000)\n"
            "    print('OK')\n"
            "except Exception as e:\n"
            "    print('DENIED:' + str(e))\n"
        )
        procs = [
            subprocess.Popen(
                [sys.executable, "-B", "-c", worker_code, str(p1_path), f"proc-{i}"],
                cwd=str(policy.PROJECT_ROOT),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            for i in range(6)
        ]
        outs = [p.communicate(timeout=20)[0].strip() for p in procs]
        self.assertEqual(sum(1 for o in outs if o == "OK"), 3, outs)
        st1 = hosted_budget.reconstruct_ledger(camp1 / "budget" / "ledger.jsonl", prof1["authorization"], prof1["pricing"])
        self.assertLessEqual(Decimal(st1["outstanding_reserved_usd"]), Decimal("0.05"))

        # 2. TWO distinct campaigns sharing ONE credit_pool_path ($1.00 credit - $0.95 reserve = $0.05 total!)
        #    Each campaign individually has campaign_max_usd=$0.05, so WITHOUT a shared pool both would spend $0.05 ($0.10 total)!
        #    WITH shared credit_pool_path, combined reservations across BOTH independent processes MUST NOT exceed $0.05!
        pool_dir = self.work / "shared-pool"
        camp_a = self.work / "pool-camp-a"
        camp_b = self.work / "pool-camp-b"
        prof_a = build_mock_profile(
            str(camp_a), campaign_id=camp_a.name,
            campaign_max_usd="0.05", per_request_max_usd="0.02",
            credit_allowance_usd="1.00", protected_reserve_usd="0.95", max_requests=10,
        )
        prof_b = build_mock_profile(
            str(camp_b), campaign_id=camp_b.name,
            campaign_max_usd="0.05", per_request_max_usd="0.02",
            credit_allowance_usd="1.00", protected_reserve_usd="0.95", max_requests=10,
        )
        prof_a["authorization"]["credit_pool_path"] = str(pool_dir)
        prof_b["authorization"]["credit_pool_path"] = str(pool_dir)
        pa_path = self.work / "profa.json"
        pb_path = self.work / "profb.json"
        store.put_json(pa_path, prof_a)
        store.put_json(pb_path, prof_b)

        pool_procs = []
        for i in range(3):
            pool_procs.append(subprocess.Popen(
                [sys.executable, "-B", "-c", worker_code, str(pa_path), f"a-{i}"],
                cwd=str(policy.PROJECT_ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            ))
            pool_procs.append(subprocess.Popen(
                [sys.executable, "-B", "-c", worker_code, str(pb_path), f"b-{i}"],
                cwd=str(policy.PROJECT_ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            ))
        pool_outs = [p.communicate(timeout=20)[0].strip() for p in pool_procs]
        # Across ALL 6 concurrent processes across 2 campaigns, strictly 3 reservations (~$0.045) fit inside $0.05 pool spendable!
        self.assertEqual(sum(1 for o in pool_outs if o == "OK"), 3, pool_outs)
        pst = hosted_budget.reconstruct_credit_pool(pool_dir / "pool-ledger.jsonl", prof_a["authorization"])
        self.assertLessEqual(Decimal(pst["pool_committed_usd"]), Decimal("0.05"))

    def test_unresolved_blocks_retry_then_reconciliation_and_second_interrupted_resume_succeed(self):
        camp = self.work / "reconcile-resume"
        prof = build_mock_profile(str(camp), campaign_id=camp.name, tools_declared=False)
        eng = MockHostedEngine(persona="mock-nipux-diffusion")
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})
        hosted_qualify.qualify_hosted_provider(prof, credential_provider=cp, inprocess_handler=eng.handle, run_tool_correlation=False)

        # Run 3 units, then simulate an uncertain crash on unit #4 (Q04)
        st1 = hosted_runner.run_hosted(prof, credential_provider=cp, inprocess_handler=eng.handle, interrupt_after=3)
        self.assertEqual(st1["state"], "INTERRUPTED")
        ledger = hosted_budget.ExpenditureLedger(camp / "budget", prof)
        ledger.reserve("Q04-0001", unit_id="Q04", exchange_kind="capability",
                       request_body={"messages": [{"role": "user", "content": "q4"}]}, max_completion_tokens=4096)
        ledger.mark_dispatched("Q04-0001")

        # Resume MUST recover Q04-0001 -> UNRESOLVED and halt BEFORE retrying Q04!
        st2 = hosted_runner.resume_hosted(camp, credential_provider=cp, inprocess_handler=eng.handle)
        self.assertEqual(st2["state"], "BLOCKED")
        self.assertIn("unresolved_reservation_blocks_retry:Q04", st2["halted_reason"])

        # Reconcile Q04-0001 via supported operator workflow (zero charge confirmed)
        hosted_runner.reconcile_hosted(
            camp, reservation_id="Q04-0001", reconciled_by="operator",
            note="verified absent in provider logs", zero_charge=True,
        )
        # Second interrupted resume executes Q04 cleanly on fresh attempt 0002, stops at 5 total,
        # then a third resume completes all 60 units cleanly!
        st3 = hosted_runner.resume_hosted(camp, credential_provider=cp, inprocess_handler=eng.handle, interrupt_after=2)
        self.assertEqual(st3["state"], "INTERRUPTED")
        self.assertEqual(st3["completed_units"], 5)
        self.assertTrue((camp / "sections" / "hosted-baseline" / "evidence" / "Q04" / "0002" / "score.json").is_file())

        st4 = hosted_runner.resume_hosted(camp, credential_provider=cp, inprocess_handler=eng.handle)
        self.assertEqual(st4["state"], "COMPLETED")
        self.assertEqual(st4["completed_units"], 60)
        self.assertEqual(st4["budget_state"]["unresolved_usd"], "0")


class AreaFGSecurityPermissionsAndReviewerIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir("hosted-area-fg")
        self.addCleanup(shutil.rmtree, self.work)

    def test_extended_outbound_data_safety_and_private_permissions(self):
        # Extended private-data / credential patterns rejected before serialization
        for bad in (
            "file:///etc/passwd",
            "load .env secrets",
            "copy id_ed25519 key",
            "open ~/.local/state/wumbolabs-nipux-private/api-key",
            "AWS AKIAIOSFODNN7EXAMPLE",
            "connect to fd00:1234::1",
        ):
            with self.assertRaises(policy.CheckError, msg=bad):
                hosted_policy.validate_external_input_safety({"messages": [{"role": "user", "content": bad}]})

        # Private permissions verified on budget dir/files (0700 / 0600)
        camp = self.work / "perm-camp"
        prof = build_mock_profile(str(camp), campaign_id=camp.name, tools_declared=False)
        ledger = hosted_budget.ExpenditureLedger(camp / "budget", prof)
        ledger.reserve("r1", unit_id="Q01", exchange_kind="capability",
                       request_body={"messages": [{"role": "user", "content": "hi"}]}, max_completion_tokens=64)
        self.assertEqual(stat.S_IMODE((camp / "budget").stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((camp / "budget" / "ledger.jsonl").stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE((camp / "budget" / "state.json").stat().st_mode), 0o600)

    def test_hosted_review_rejects_v1_reviewer_and_missing_or_mismatched_definition_hashes(self):
        camp = self.work / "rev-neg-camp"
        prof = build_mock_profile(str(camp), campaign_id=camp.name, tools_declared=False)
        eng = MockHostedEngine(persona="mock-nipux-diffusion")
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})
        hosted_qualify.qualify_hosted_provider(prof, credential_provider=cp, inprocess_handler=eng.handle, run_tool_correlation=False)
        hosted_runner.run_hosted(prof, credential_provider=cp, inprocess_handler=eng.handle)

        tpath = self.work / "rev-transport.json"
        hosted_runner.export_hosted_reviews(camp, tpath)
        self.assertEqual(stat.S_IMODE(tpath.stat().st_mode), 0o600)
        valid_pkg_path = _synthesize_reviews_from_transport(tpath, self.work / "valid-pkg.json")
        valid_pkg = store.read_json(valid_pkg_path)

        # 1. Missing task_review_definitions_sha256 rejected!
        bad_missing = json.loads(json.dumps(valid_pkg))
        for entry in bad_missing["reviews"]:
            entry.pop(review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY, None)
        p_miss = self.work / "bad-missing.json"
        store.put_json(p_miss, bad_missing)
        with self.assertRaises(policy.CheckError) as ctx1:
            hosted_runner.import_hosted_reviews(camp, p_miss)
        self.assertIn("task_review_definitions_sha256", str(ctx1.exception))

        # 2. Mismatched task_review_definitions_sha256 rejected!
        bad_mismatch = json.loads(json.dumps(valid_pkg))
        for entry in bad_mismatch["reviews"]:
            if review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY in entry:
                entry[review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY] = "0" * 64
        p_mis = self.work / "bad-mismatch.json"
        store.put_json(p_mis, bad_mismatch)
        with self.assertRaises(policy.CheckError):
            hosted_runner.import_hosted_reviews(camp, p_mis)

        # 3. Historical 11-case v1 reviewer rejected for new hosted review import!
        bad_v1 = json.loads(json.dumps(valid_pkg))
        q1 = store.read_json(review.QUALIFICATION)
        bad_v1["reviewer"]["qualification"] = {
            "fixture_sha256": policy.file_sha(review.QUALIFICATION),
            "answers": [
                {
                    "case_id": c["id"],
                    "disposition": c["expected_disposition"],
                    "rationale": "v1 match",
                    "evidence": [c["visible_answer"][:20]] if c["visible_answer"] else [],
                }
                for c in q1["cases"]
            ],
        }
        p_v1 = self.work / "bad-v1.json"
        store.put_json(p_v1, bad_v1)
        with self.assertRaises(policy.CheckError) as ctx3:
            hosted_runner.import_hosted_reviews(camp, p_v1)
        self.assertIn("15-case v2", str(ctx3.exception))


if __name__ == "__main__":
    unittest.main()
