"""ATT111 Hosted API Integrity Closeout regression tests (CPU-only, stdlib only).

Covers ATT111 Stages A-G & §13:
- Stage A: actual failed-predicate reporting (literal ASCII hyphen vs Unicode en dash).
- Stage B & G: honest tool-correlation distinctions, non-assertion of unverified provider
  causation, explicit parallel tool-call controls (required/auto, parallel true/false),
  reversed-feedback correlation, and ID-only counterfactuals.
- Stage C: discounted cached-token pricing ($0.01/M vs $0.10/M), subset non-double-counting,
  missing cached-token honest provenance, inclusive reasoning non-double-billing, and
  maximum-rate conservative financial bounds.
- Stage D: derived financial protection bound classes (contractual, operational, unknown,
  mixed), independent practical-context maxima with originating task provenance,
  provider-reported vs calculated vs provider-confirmed billing terminology, dispatch
  accounting, and derived non-reasoning completion usage.
- Stage F: matched reasoning-control qualification (identical prompt/params/cap, differing
  only in reasoning control) and honest INCONCLUSIVE when controls are ignored.
- Stage I: offline replay, synthetic vs authentic isolation, missing/tampered evidence.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import tempfile
import unittest

from hosted_mock import CANARY_SECRET, MockHostedEngine, build_mock_profile
from welp_next import (
    baseline,
    hosted_budget,
    hosted_policy,
    hosted_qualify,
    hosted_runner,
    hosted_tools,
    hosted_transport,
    policy,
)


class HostedATT111CloseoutTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    # --- Stage A: actual failed-predicate diagnostics & ASCII hyphen vs Unicode en dash ---

    def test_stage_a_probe_diagnostics_ascii_hyphen_vs_unicode_en_dash(self):
        spec = {
            "method": "contains",
            "values": ["Tuesday 06:00-08:00"],
            "forbid": ["Wednesday"],
            "max_chars": 200,
        }
        en_dash_answer = (
            "The maintenance window is Tuesday 06:00\u201308:00, "
            "as recorded in the Harborview deployment record."
        )
        self.assertEqual(len(en_dash_answer), 95)
        diag = hosted_runner.diagnose_probe_check(spec, en_dash_answer)
        self.assertFalse(diag["max_chars_exceeded"])
        self.assertEqual(diag["observed_chars"], 95)
        self.assertEqual(diag["max_chars"], 200)
        self.assertEqual(diag["missing_values"], ["Tuesday 06:00-08:00"])
        self.assertEqual(diag["forbidden_hits"], [])
        self.assertIn("required_literal_missing", diag["failed_predicates"])
        self.assertNotIn("max_chars_exceeded", " ".join(diag["failed_predicates"]))
        self.assertIn("unicode_dash_near_miss", diag)
        self.assertEqual(diag["unicode_dash_near_miss"]["observed_unicode_dashes"], ["U+2013"])

        # Frozen scoring contract remains strict: Unicode en dash MUST still FAIL,
        # while exact ASCII hyphen PASSES.
        fix = hosted_policy.load_hosted_fixture()
        task = next(t for t in fix["tasks"] if t["id"] == "instruction-conflict-01")
        env_fail = {"choices": [{"message": {"content": en_dash_answer}, "finish_reason": "stop"}]}
        sc_fail = baseline.score_response(task, env_fail)
        self.assertEqual(sc_fail["outcome"], "FAIL")

        ascii_answer = en_dash_answer.replace("\u2013", "-")
        env_pass = {"choices": [{"message": {"content": ascii_answer}, "finish_reason": "stop"}]}
        sc_pass = baseline.score_response(task, env_pass)
        self.assertEqual(sc_pass["outcome"], "PASS")
        diag_pass = hosted_runner.diagnose_probe_check(spec, ascii_answer)
        self.assertEqual(diag_pass["failed_predicates"], [])
        self.assertNotIn("unicode_dash_near_miss", diag_pass)

        # Length failure is cleanly distinguished when max_chars is genuinely exceeded
        long_answer = "Tuesday 06:00-08:00 " + ("x" * 210)
        diag_long = hosted_runner.diagnose_probe_check(spec, long_answer)
        self.assertTrue(diag_long["max_chars_exceeded"])
        self.assertEqual(diag_long["missing_values"], [])
        self.assertTrue(any(p.startswith("max_chars_exceeded:") for p in diag_long["failed_predicates"]))

    # --- Stage C: cached-token pricing, missing provenance, inclusive reasoning, conservative bounds ---

    def test_stage_c_cached_token_pricing_and_conservative_bounds(self):
        pricing = {
            "schedule_version": "nipux-public-docs-2026-12-30-v2",
            "effective_date": "2026-12-30",
            "currency": "USD",
            "provenance": "PROVIDER_REPORTED",
            "input_per_million": "0.10",
            "cached_input_per_million": "0.01",
            "output_per_million": "0.50",
            "reasoning_billing": "included_in_completion",
            "documented_combined_context_tokens": 262144,
        }
        # Cached tokens are a subset of prompt_tokens (never double-counted), and
        # reasoning tokens are included in completion_tokens (never double-billed).
        usage_cached = {
            "prompt_tokens": 1000,
            "completion_tokens": 200,
            "total_tokens": 1200,
            "prompt_tokens_details": {"cached_tokens": 400},
            "completion_tokens_details": {"reasoning_tokens": 120},
        }
        ch = hosted_budget.compute_charge(pricing, usage_cached)
        self.assertEqual(ch["non_cached_input_tokens"], 600)
        self.assertEqual(ch["cached_tokens"], 400)
        self.assertTrue(ch["cached_tokens_reported"])
        self.assertEqual(ch["cached_tokens_provenance"], "PROVIDER_REPORTED")
        self.assertEqual(ch["input_usd"], "0.00006")
        self.assertEqual(ch["cached_input_usd"], "0.000004")
        self.assertEqual(ch["output_usd"], "0.0001")
        self.assertEqual(ch["reasoning_usd"], "0")
        self.assertEqual(ch["derived_non_reasoning_completion_tokens"], 80)
        self.assertEqual(ch["total_usd"], "0.000164")

        # Missing cached_tokens is represented honestly as not reported (assumed 0 for cost)
        usage_missing = {"prompt_tokens": 1000, "completion_tokens": 200, "total_tokens": 1200}
        ch_missing = hosted_budget.compute_charge(pricing, usage_missing)
        self.assertFalse(ch_missing["cached_tokens_reported"])
        self.assertEqual(ch_missing["cached_tokens_provenance"], "NOT_REPORTED_ASSUMED_ZERO_FOR_COST")
        self.assertEqual(ch_missing["total_usd"], "0.0002")

        # Conservative reserve uses maximum applicable input rate (0% cache discount on discounted cache)
        wc_nipux = hosted_budget.compute_worst_case_reserve(
            pricing, {"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}]},
            max_completion_tokens=1024,
        )
        # 261,120 * $0.10/M + 1,024 * $0.50/M = $0.026624
        self.assertEqual(wc_nipux["contractual_ceiling_usd"], "0.026624")
        self.assertEqual(wc_nipux["contractual_bound_class"], "DOCUMENTED_CONTRACTUAL_LIMIT")

        # Unusual schedule where cached rate > standard rate still uses max applicable rate
        higher_cache_pricing = {**pricing, "cached_input_per_million": "0.20"}
        wc_high = hosted_budget.compute_worst_case_reserve(
            higher_cache_pricing, {"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}]},
            max_completion_tokens=1024,
        )
        # 261,120 * $0.20/M + 1,024 * $0.50/M = 0.052224 + 0.000512 = 0.052736
        self.assertEqual(wc_high["contractual_ceiling_usd"], "0.052736")

    # --- Stage D1: derived financial protection bound classes (contractual, operational, unknown, mixed) ---

    def test_stage_d1_financial_protection_labels_derived_not_hardcoded(self):
        base_auth = {
            "authorized_by": "owner",
            "authorization_ref": "ATT111",
            "campaign_max_usd": "0.25",
            "per_request_max_usd": "0.035",
            "credit_allowance_usd": "4.75",
            "protected_reserve_usd": "4.50",
            "max_requests": 20,
            "credit_only_required": True,
            "provider_prepaid_enforcement": {
                "verified": True,
                "mechanism": "prepaid_402",
                "provenance": "PROVIDER_REPORTED",
            },
        }
        pricing_doc = {
            "schedule_version": "s1",
            "effective_date": "2026-12-30",
            "currency": "USD",
            "provenance": "PROVIDER_REPORTED",
            "input_per_million": "0.10",
            "cached_input_per_million": "0.01",
            "output_per_million": "0.50",
            "reasoning_billing": "included_in_completion",
            "documented_combined_context_tokens": 262144,
        }
        # 1. Contractual profile contract
        p_con = hosted_budget.describe_expenditure_protections(
            {**base_auth, "use_contractual_reservation": True},
            pricing_doc,
            evidence_kind="HOSTED_API",
        )
        self.assertEqual(p_con["campaign_limit"]["bound_class"], "DOCUMENTED_CONTRACTUAL_LIMIT")
        self.assertEqual(p_con["per_request_limit"]["bound_class"], "DOCUMENTED_CONTRACTUAL_LIMIT")
        self.assertEqual(p_con["campaign_limit"]["derivation_source"], "profile_contract")
        self.assertTrue(p_con["campaign_limit"]["consistent"])

        # 2. Operational-estimate-only synthetic profile
        p_op = hosted_budget.describe_expenditure_protections(
            base_auth, pricing_doc, evidence_kind="SYNTHETIC_HOSTED_TEST"
        )
        self.assertEqual(p_op["campaign_limit"]["bound_class"], "CONSERVATIVE_OPERATIONAL_ESTIMATE")

        # 3. Unknown maximum exposure when contractual ceiling absent and operational bounds not opted in
        pricing_nocap = {k: v for k, v in pricing_doc.items() if k != "documented_combined_context_tokens"}
        p_unk = hosted_budget.describe_expenditure_protections(
            {**base_auth, "use_contractual_reservation": True},
            pricing_nocap,
            evidence_kind="HOSTED_API",
        )
        self.assertEqual(p_unk["campaign_limit"]["bound_class"], "UNKNOWN_MAXIMUM_EXPOSURE")

        # 4. Mixed ledger reservations explicitly surfaced as inconsistent
        mixed_res = {
            "r1": {"reservation_basis": "DOCUMENTED_CONTRACTUAL_LIMIT", "bound_class": "CONSERVATIVE_OPERATIONAL_ESTIMATE"},
            "r2": {"reservation_basis": "CONSERVATIVE_OPERATIONAL_ESTIMATE", "bound_class": "CONSERVATIVE_OPERATIONAL_ESTIMATE"},
        }
        p_mix = hosted_budget.describe_expenditure_protections(base_auth, pricing_doc, reservations=mixed_res)
        self.assertEqual(p_mix["campaign_limit"]["bound_class"], "MIXED_RESERVATION_BOUNDS")
        self.assertEqual(p_mix["campaign_limit"]["derivation_source"], "ledger_reservations")
        self.assertFalse(p_mix["campaign_limit"]["consistent"])
        self.assertEqual(
            p_mix["campaign_limit"]["enforced_bases"],
            ["CONSERVATIVE_OPERATIONAL_ESTIMATE", "DOCUMENTED_CONTRACTUAL_LIMIT"],
        )

        # 5. Live ledger reconstruction preserves contractual basis end-to-end
        prof = build_mock_profile(
            str(self.root / "camp-d1"), campaign_id="camp-d1",
            campaign_max_usd="0.25", per_request_max_usd="0.035",
            credit_allowance_usd="4.75", protected_reserve_usd="4.50",
        )
        prof["authorization"]["use_contractual_reservation"] = True
        ledger = hosted_budget.ExpenditureLedger(self.root / "camp-d1" / "budget", prof)
        ledger.reserve(
            "req-1", unit_id="u1", exchange_kind="capability",
            request_body={"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}]},
            max_completion_tokens=1024,
        )
        st = ledger.state()
        self.assertEqual(st["protections"]["campaign_limit"]["bound_class"], "DOCUMENTED_CONTRACTUAL_LIMIT")
        self.assertEqual(st["protections"]["campaign_limit"]["derivation_source"], "ledger_reservations")
        self.assertTrue(st["protections"]["campaign_limit"]["consistent"])
        self.assertFalse(st["provider_confirmed_billing_available"])
        self.assertEqual(st["exact_account_balance_status"], "UNKNOWN")

    # --- Stage D2: independent practical-context maxima ---

    def test_stage_d2_independent_context_maxima_not_conflated(self):
        prof = build_mock_profile(str(self.root / "camp-d2"), campaign_id="camp-d2")
        obs = {
            "context-family-a-hosted1-8192-seed-42": {
                "band_label": "band-8192-32768B",
                "accepted_request_utf8_bytes": 32333,
                "provider_reported_input_tokens": 5153,
                "content_sha256": "aaa",
            },
            "context-multidocument-hosted1-8192-seed-42": {
                "band_label": "band-8192-32768B",
                "accepted_request_utf8_bytes": 32245,
                "provider_reported_input_tokens": 10410,
                "content_sha256": "bbb",
            },
        }
        cs = hosted_runner._summarize_context_observations(obs, prof)
        self.assertFalse(cs["maxima_originated_from_same_request"])
        self.assertEqual(cs["max_accepted_utf8_input"]["unit_id"], "context-family-a-hosted1-8192-seed-42")
        self.assertEqual(cs["max_accepted_utf8_input"]["accepted_request_utf8_bytes"], 32333)
        self.assertEqual(cs["max_accepted_utf8_input"]["provider_reported_input_tokens"], 5153)
        self.assertEqual(cs["max_provider_reported_input"]["unit_id"], "context-multidocument-hosted1-8192-seed-42")
        self.assertEqual(cs["max_provider_reported_input"]["provider_reported_input_tokens"], 10410)
        self.assertEqual(cs["max_provider_reported_input"]["accepted_request_utf8_bytes"], 32245)
        self.assertEqual(cs["usable_context_ceiling"]["provenance"], "UNKNOWN")
        self.assertEqual(cs["advertised_context_capacity"]["provenance"], "PROVIDER_REPORTED")

    # --- Stage F: matched reasoning-control qualification & ignored control -> INCONCLUSIVE ---

    def test_stage_f_matched_reasoning_contrast_and_ignored_control(self):
        croot_ok = self.root / "camp-f-ok"
        prof_ok = build_mock_profile(str(croot_ok), campaign_id="camp-f-ok", tools_declared=False)
        engine_ok = MockHostedEngine(persona="mock-nipux-diffusion", emit_reasoning=True)
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})
        q_ok = hosted_qualify.qualify_hosted_provider(
            prof_ok, credential_provider=cp, inprocess_handler=engine_ok.handle, run_tool_correlation=False,
        )
        p_reas = q_ok["probes"]["reasoning-control"]
        self.assertTrue(p_reas["matched_contrast"])
        self.assertEqual(p_reas["matched_request_diff_keys"], ["reasoning_effort"])
        self.assertTrue(p_reas["contrast_verified"])
        self.assertEqual(q_ok["capabilities"]["reasoning_controls"]["state"], "QUALIFIED")
        self.assertIn("reasoning-control-baseline", q_ok["probes"])
        # Offline reconstruction must agree
        rec_ok = hosted_qualify.reconstruct_qualification(croot_ok / "qualification")
        self.assertTrue(rec_ok["verified"])

        # Now simulate a provider that ignores reasoning_effort (emits identical reasoning on none and high)
        croot_ign = self.root / "camp-f-ignored"
        prof_ign = build_mock_profile(str(croot_ign), campaign_id="camp-f-ignored", tools_declared=False)
        engine_ign = MockHostedEngine(persona="mock-nipux-diffusion", emit_reasoning=True)
        engine_ign.ignore_reasoning_control = True
        q_ign = hosted_qualify.qualify_hosted_provider(
            prof_ign, credential_provider=cp, inprocess_handler=engine_ign.handle, run_tool_correlation=False,
        )
        self.assertTrue(q_ign["probes"]["reasoning-control"]["matched_contrast"])
        self.assertFalse(q_ign["probes"]["reasoning-control"]["contrast_verified"])
        self.assertEqual(q_ign["capabilities"]["reasoning_controls"]["state"], "INCONCLUSIVE")

    # --- Stage B & G: parallel tool-call controls, negative control, counterfactual, causation honesty ---

    def test_stage_b_g_parallel_tool_diagnostic_and_honest_causation(self):
        croot = self.root / "camp-g"
        prof = build_mock_profile(str(croot), campaign_id="camp-g", tools_declared=True)
        # Engine emits single call under tool_choice=required, pair under tool_choice=auto,
        # and <=1 call when parallel_tool_calls=False!
        engine = MockHostedEngine(persona="mock-nipux-diffusion", tool_mode="auto_parallel_required_single")
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})
        transport = hosted_transport.HostedTransport(prof, credential_provider=cp, inprocess_handler=engine.handle)
        ledger = hosted_budget.ExpenditureLedger(croot / "budget", prof)

        def _dispatch(name, body, cap):
            ledger.reserve(name, unit_id=name, exchange_kind="qualification_probe", request_body=body, max_completion_tokens=cap)
            ex = transport.send_chat(body, timeout_seconds=30.0, stream=False,
                                     on_before_send=lambda sha: ledger.mark_dispatched(name, request_sha256=sha))
            ledger.settle(name, ex["usage"], provider_request_id=ex.get("provider_request_id"))
            return ex

        diag = hosted_tools.run_parallel_tool_diagnostic(prof, _dispatch, max_completion_tokens=256)
        self.assertEqual(diag["evidence_basis"], "HOSTED_BEHAVIORAL_ONLY")
        self.assertFalse(diag["native_render_verified"])
        self.assertIn("do not independently establish hidden provider prompts", diag["provider_causation_note"])

        # Case A: required + parallel=True -> 1 call only (not pair)
        case_req = diag["cases"]["required_parallel_true"]
        self.assertEqual(case_req["emitted_call_count"], 1)
        self.assertFalse(case_req["pair_valid"])
        self.assertFalse(case_req["reversed_feedback"]["attempted"])

        # Case B: auto + parallel=True -> 2 calls, reversed feedback + ID-only counterfactual both pass!
        case_auto = diag["cases"]["auto_parallel_true"]
        self.assertEqual(case_auto["emitted_call_count"], 2)
        self.assertTrue(case_auto["pair_valid"])
        self.assertTrue(case_auto["reversed_feedback"]["continuation_exact"])
        self.assertTrue(case_auto["id_swap_counterfactual"]["continuation_exact"])

        # Case C: auto + parallel=False negative control -> <=1 call
        case_neg = diag["cases"]["auto_parallel_false"]
        self.assertEqual(case_neg["emitted_call_count"], 1)
        self.assertTrue(case_neg["negative_control_single_or_fewer"])
        self.assertEqual(diag["qualified_cases"], ["auto_parallel_true"])

        # Check verdict fields preserve ATT110 compatibility while exposing single_call vs reversed/cf states
        single_only_rec = {
            "single_call": {"call_valid": True, "continuation_exact": False},
            "pair_call": {"call_valid": False, "count": 1, "defect": "single_call_only_pair_absent"},
            "reversed_feedback": {"attempted": False, "continuation_exact": False},
            "id_swap_counterfactual": {"attempted": False, "continuation_exact": False},
        }
        verdict = hosted_tools.evaluate_tool_correlation_evidence(single_only_rec)
        self.assertEqual(verdict["tool_generation_state"], "INCONCLUSIVE")
        self.assertEqual(verdict["tool_result_association_state"], "INCONCLUSIVE")
        self.assertTrue(verdict["single_call_generated"])
        self.assertFalse(verdict["single_call_continuation_exact"])
        self.assertEqual(verdict["pair_emitted_count"], 1)
        self.assertEqual(verdict["reversed_feedback_state"], "NOT_TESTED")
        self.assertEqual(verdict["id_swap_counterfactual_state"], "NOT_TESTED")

        # Fenced JSON helper distinguishes semantic association from strict bare-JSON compliance
        fenced = '```json\n{"Oslo": "saffron-47", "Rome": "cobalt-93"}\n```'
        ok_strict, _ = hosted_tools._parse_exact_json_map(fenced, hosted_tools.OPAQUE_PAIR_CODES)
        ok_sem, parsed_sem, used_fence = hosted_tools._parse_fenced_json_map(fenced, hosted_tools.OPAQUE_PAIR_CODES)
        self.assertFalse(ok_strict)
        self.assertTrue(ok_sem)
        self.assertTrue(used_fence)
        self.assertEqual(parsed_sem, hosted_tools.OPAQUE_PAIR_CODES)

    # --- Stage D3/D4/D5 & Synthetic Isolation + Replay Tamper Check ---

    def test_stage_d_end_to_end_reporting_and_tamper_detection(self):
        croot = self.root / "camp-e2e-d"
        prof = build_mock_profile(
            str(croot), provider_persona="mock-nipux-diffusion",
            campaign_id="camp-e2e-d", tools_declared=False,
            campaign_max_usd="2.00", per_request_max_usd="0.50",
        )
        prof["authorization"]["use_contractual_reservation"] = True
        engine = MockHostedEngine(persona="mock-nipux-diffusion", emit_reasoning=True)
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})
        hosted_qualify.qualify_hosted_provider(
            prof, credential_provider=cp, inprocess_handler=engine.handle, run_tool_correlation=False,
        )
        run_res = hosted_runner.run_hosted(prof, credential_provider=cp, inprocess_handler=engine.handle)
        self.assertEqual(run_res["state"], "COMPLETED")

        rep = hosted_runner.report_hosted(croot)
        summ = rep["summary"]
        # D1: contractual bound class derived from ledger reservations
        self.assertEqual(summ["financial"]["protections"]["campaign_limit"]["bound_class"], "DOCUMENTED_CONTRACTUAL_LIMIT")
        # D2: context_summary present with originating unit ids
        self.assertIn("context_summary", summ)
        self.assertEqual(summ["context_summary"]["units_observed"], 8)
        # D3: provider_confirmed_billing_available False with explicit note
        self.assertFalse(summ["financial"]["provider_confirmed_billing_available"])
        self.assertIn("NOT mean zero consumption", summ["financial"]["provider_confirmed_billing_note"])
        # D4: explicit dispatch accounting
        da = summ["dispatch_accounting"]
        self.assertEqual(da["scientific_dispatches"], 66)
        self.assertEqual(da["qualification_exchanges"], 8)  # 7 base + 1 matched reasoning contrast
        self.assertEqual(da["billable_inference_requests_total"], 74)
        # D5: derived non-reasoning completion usage
        self.assertIn("derived_non_reasoning_completion_tokens", summ["token_usage"])
        self.assertEqual(summ["token_usage"]["derived_non_reasoning_completion_provenance"], "DERIVED")
        # Stage A: check_diagnostics recorded on probe unit
        ic_score = json.loads((croot / "sections/hosted-baseline/evidence/instruction-conflict-01/0001/score.json").read_text())
        self.assertIn("check_diagnostics", ic_score["record"])

        # Synthetic export remains strictly NOT_FOR_PUBLICATION
        exp = hosted_runner.export_hosted_public(croot, canaries=(CANARY_SECRET,))
        self.assertEqual(exp["disposition"], "NOT_FOR_PUBLICATION")
        self.assertTrue(exp["synthetic"])
        self.assertEqual(exp["financial"]["enforcement_bound_class"], "DOCUMENTED_CONTRACTUAL_LIMIT")
        self.assertIn("context_summary", exp)

        # Offline replay succeeds before tampering and fails closed after tampering
        val = hosted_runner.validate_hosted_campaign(croot, canaries=(CANARY_SECRET,))
        self.assertTrue(val["verified"])
        self.assertEqual(val["units_replayed"], 60)

        # Tamper one evidence file -> must fail closed
        target = croot / "sections/hosted-baseline/evidence/Q01/0001/score.json"
        target.write_text(target.read_text() + " ", encoding="utf-8")
        with self.assertRaises(policy.CheckError):
            hosted_runner.validate_hosted_campaign(croot)


if __name__ == "__main__":
    unittest.main()
