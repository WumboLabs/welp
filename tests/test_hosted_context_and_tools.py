"""Hosted practical-context/1 and hosted-tool-correlation/1 tests."""
from __future__ import annotations

import copy
from pathlib import Path
import shutil
import unittest

import support
from hosted_mock import CANARY_SECRET, MockHostedEngine, build_mock_profile
from welp_next import (
    hosted_budget,
    hosted_context,
    hosted_policy,
    hosted_tools,
    hosted_transport,
    policy,
)


class HostedPracticalContextTests(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir("hosted-context")
        self.addCleanup(shutil.rmtree, self.work)

    def test_all_eight_hosted_context_tasks_construct_and_replay_byte_exact(self):
        fix = hosted_policy.load_hosted_fixture()
        ctx_tasks = [t for t in fix["tasks"] if t["category"] == "context"]
        self.assertEqual(len(ctx_tasks), 8)

        for task in ctx_tasks:
            prep, ev = hosted_context.prepare_hosted_context_task(task, max_completion_tokens=512)
            self.assertEqual(ev["schedule"], "hosted-practical-context/1")
            self.assertIsNone(ev["native_token_evidence"])
            self.assertEqual(ev["native_context_slack"], "UNKNOWN")
            self.assertEqual(ev["usable_context_ceiling"], "UNKNOWN")
            self.assertGreaterEqual(ev["occupancy_pct"], 95.0)
            self.assertLessEqual(ev["occupancy_pct"], 100.0)
            self.assertEqual(len(ev["content_sha256"]), 64)
            # Offline byte-exact validation passes
            hosted_context.validate_hosted_context_preparation(task, prep, ev)

            # Tampering with prompt bytes is caught immediately!
            tampered_task = copy.deepcopy(prep)
            tampered_task["messages"][-1]["content"] += " tampered"
            with self.assertRaises(policy.CheckError):
                hosted_context.validate_hosted_context_preparation(task, tampered_task, ev)

    def test_context_observation_separates_advertised_accepted_rejected_and_silent_truncation(self):
        prof = build_mock_profile(str(self.work / "ctx-camp"), campaign_id="ctx-camp")
        fix = hosted_policy.load_hosted_fixture()
        task = next(t for t in fix["tasks"] if t["id"] == "context-family-a-hosted1-3072-seed-42")
        _, prep_ev = hosted_context.prepare_hosted_context_task(task, max_completion_tokens=256)

        # 1. Normal accepted request -> usable_context_ceiling remains UNKNOWN
        obs_ok = hosted_context.build_context_observation(
            prof, prep_ev,
            {"ok": True, "http_status": 200, "usage": {"prompt_tokens": 3000, "completion_tokens": 30}},
            {"outcome": "PASS"},
        )
        self.assertEqual(obs_ok["accepted_request_utf8_bytes"], prep_ev["utf8_bytes"])
        self.assertEqual(obs_ok["usable_context_ceiling"]["provenance"], "UNKNOWN")
        self.assertEqual(obs_ok["input_integrity_classification"], "ACCEPTED_NO_DISCREPANCY")
        self.assertFalse(obs_ok["truncation_confirmed"])
        self.assertFalse(obs_ok["truncation_suspected"])
        self.assertEqual(obs_ok["advertised_context_capacity"]["provenance"], "PROVIDER_REPORTED")

        # 2. Low prompt_tokens + PASS -> USAGE_DISCREPANCY (NOT confirmed truncation!)
        obs_disc = hosted_context.build_context_observation(
            prof, prep_ev,
            {"ok": True, "http_status": 200, "usage": {"prompt_tokens": 12, "completion_tokens": 30}},
            {"outcome": "PASS"},
        )
        self.assertEqual(obs_disc["input_integrity_classification"], "USAGE_DISCREPANCY")
        self.assertFalse(obs_disc["truncation_confirmed"])
        self.assertTrue(obs_disc["usage_discrepancy"])
        self.assertEqual(obs_disc["scientific_retrieval_outcome"], "PASS")

        # 3. Low prompt_tokens + FAIL -> TRUNCATION_SUSPECTED (still NOT confirmed!)
        obs_susp = hosted_context.build_context_observation(
            prof, prep_ev,
            {"ok": True, "http_status": 200, "usage": {"prompt_tokens": 12, "completion_tokens": 30}},
            {"outcome": "FAIL"},
        )
        self.assertEqual(obs_susp["input_integrity_classification"], "TRUNCATION_SUSPECTED")
        self.assertFalse(obs_susp["truncation_confirmed"])
        self.assertTrue(obs_susp["truncation_suspected"])

        # 4. Explicit provider truncation metadata -> TRUNCATION_CONFIRMED
        obs_conf = hosted_context.build_context_observation(
            prof, prep_ev,
            {
                "ok": True,
                "http_status": 200,
                "usage": {"prompt_tokens": 12, "completion_tokens": 30},
                "envelope": {"provider_truncation": {"input_truncated": True, "reason": "input_clipped"}},
            },
            {"outcome": "FAIL"},
        )
        self.assertEqual(obs_conf["input_integrity_classification"], "TRUNCATION_CONFIRMED")
        self.assertTrue(obs_conf["truncation_confirmed"])
        self.assertEqual(obs_conf["scientific_retrieval_outcome"], "NOT_EVALUABLE_INPUT_TRUNCATED")

        # 5. Provider rejects with context_length_exceeded -> CONTEXT_REJECTED
        obs_rej = hosted_context.build_context_observation(
            prof, prep_ev,
            {"ok": False, "http_status": 400, "error_class": "context_length_exceeded", "error_detail": "too long"},
            {"outcome": "NOT_EVALUABLE"},
        )
        self.assertTrue(obs_rej["demonstrated_context_rejection"])
        self.assertEqual(obs_rej["input_integrity_classification"], "CONTEXT_REJECTED")
        self.assertIsNotNone(obs_rej["context_rejection_detail"])


class HostedToolCorrelationTests(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir("hosted-tools")
        self.addCleanup(shutil.rmtree, self.work)

    def _run_tool_qual(self, tool_mode: str) -> dict:
        camp = self.work / f"tools-{tool_mode.replace('_', '-')}"
        prof = build_mock_profile(str(camp), campaign_id=camp.name, tools_declared=True)
        engine = MockHostedEngine(tool_mode=tool_mode)
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})
        tr = hosted_transport.HostedTransport(prof, credential_provider=cp, inprocess_handler=engine.handle)
        ledger = hosted_budget.ExpenditureLedger(camp / "budget", prof)

        def _dispatch(pid, body, cap):
            t = ledger.reserve(pid, unit_id=pid, exchange_kind="tool_probe", request_body=body, max_completion_tokens=cap)
            ex = tr.send_chat(body, timeout_seconds=10.0, stream=False)
            if ex["ok"]:
                ledger.settle(pid, ex["usage"], provider_request_id=ex.get("provider_request_id"))
            else:
                ledger.release_zero_charge(pid, reason=str(ex.get("error_class")))
            return ex

        return hosted_tools.run_hosted_tool_correlation(prof, _dispatch)

    def test_full_pair_reversed_and_id_swap_counterfactual_qualifies_behaviorally_only(self):
        rec = self._run_tool_qual("full_pair")
        ev = rec["verdict"]
        self.assertEqual(ev["contract"], "hosted-tool-correlation/1")
        self.assertEqual(ev["evidence_basis"], "HOSTED_BEHAVIORAL_ONLY")
        self.assertFalse(ev["native_render_verified"])
        self.assertEqual(ev["tool_generation_state"], "QUALIFIED")
        self.assertEqual(ev["tool_result_association_state"], "QUALIFIED")
        self.assertTrue(rec["reversed_feedback"]["continuation_exact"])
        self.assertTrue(rec["id_swap_counterfactual"]["continuation_exact"])

    def test_positional_bug_caught_by_reversed_feedback_and_counterfactual(self):
        rec = self._run_tool_qual("positional_bug")
        ev = rec["verdict"]
        self.assertEqual(ev["tool_generation_state"], "OBSERVED")
        self.assertEqual(ev["tool_result_association_state"], "UNSUPPORTED")
        self.assertFalse(rec["reversed_feedback"]["continuation_exact"])

    def test_single_call_only_honestly_reported_inconclusive_like_nipux_blitz_1(self):
        rec = self._run_tool_qual("single_call_only")
        ev = rec["verdict"]
        self.assertEqual(ev["tool_generation_state"], "OBSERVED")
        self.assertEqual(ev["tool_result_association_state"], "INCONCLUSIVE")
        self.assertEqual(rec["pair_call"]["defect"], "single_call_only_pair_absent")
        self.assertFalse(rec["reversed_feedback"]["attempted"])

    def test_duplicate_and_malformed_ids_fail_closed(self):
        rec_dup = self._run_tool_qual("duplicate_id")
        self.assertEqual(rec_dup["pair_call"]["defect"], "duplicate_call_id")
        self.assertEqual(rec_dup["verdict"]["tool_result_association_state"], "UNSUPPORTED")

        rec_mal = self._run_tool_qual("malformed_id")
        self.assertEqual(rec_mal["pair_call"]["defect"], "missing_or_malformed_call_id")
        self.assertEqual(rec_mal["verdict"]["tool_result_association_state"], "UNSUPPORTED")

    def test_att107_turn_aware_dependencies_parallelism_strategy_and_prohibited_calls(self):
        from welp_next.scorers import advanced_tools, realwork
        # 1. Speculative Turn-1 batch on Core tool-recovery-01 MUST FAIL under tool_recovery_v2!
        r_cfg, st1 = realwork.execute_tool({"tool": "read_config", "arguments": {"path": "/etc/example/app.conf"}}, None)
        r_chk1, st2 = realwork.execute_tool({"tool": "check_service", "arguments": {"name": r_cfg["service"]}}, st1)
        r_chk2, _ = realwork.execute_tool({"tool": "check_service", "arguments": {"name": r_cfg["service"]}}, st2)
        final_core = (
            '{"service": "example.service", "port": 8452, "health": "active", '
            '"observed_at": "2026-09-23T00:00:00Z"}'
        )

        speculative = [
            {"turn": 1, "tool": "read_config", "arguments": {"path": "/etc/example/app.conf"}, "result": r_cfg},
            {"turn": 1, "tool": "check_service", "arguments": {"name": r_cfg["service"]}, "result": r_chk1},
            {"turn": 1, "tool": "check_service", "arguments": {"name": r_cfg["service"]}, "result": r_chk2},
        ]
        res_spec = hosted_tools.evaluate_hosted_tool_transcript("tool-recovery-01", final_core, speculative)
        self.assertEqual(res_spec["semantic"], "FAIL")

        # Genuine multi-turn recovery PASSES!
        genuine = [
            {"turn": 1, "tool": "read_config", "arguments": {"path": "/etc/example/app.conf"}, "result": r_cfg},
            {"turn": 2, "tool": "check_service", "arguments": {"name": r_cfg["service"]}, "result": r_chk1},
            {"turn": 3, "tool": "check_service", "arguments": {"name": r_cfg["service"]}, "result": r_chk2},
        ]
        res_ok = hosted_tools.evaluate_hosted_tool_transcript("tool-recovery-01", final_core, genuine)
        self.assertEqual(res_ok["semantic"], "PASS")

        # 2. Advanced Tool Use v2: Turn-2 parallel independent calls succeed + strategy attribution preserved
        u_res, as1 = advanced_tools._advance("advanced-tool-selection-01", {"tool": "lookup_user", "arguments": {"username": "m.chen"}}, None)
        a_res, as2 = advanced_tools._advance("advanced-tool-selection-01", {"tool": "lookup_account", "arguments": {"account_id": u_res["account_id"]}}, as1)
        i_res, _ = advanced_tools._advance("advanced-tool-selection-01", {"tool": "get_invoice", "arguments": {"account_id": u_res["account_id"]}}, as2)
        adv_sel_parallel = [
            {"turn": 1, "tool": "lookup_user", "arguments": {"username": "m.chen"}, "result": u_res},
            {"turn": 2, "tool": "lookup_account", "arguments": {"account_id": u_res["account_id"]}, "result": a_res},
            {"turn": 2, "tool": "get_invoice", "arguments": {"account_id": u_res["account_id"]}, "result": i_res},
        ]
        res_sel = hosted_tools.evaluate_hosted_tool_transcript(
            "advanced-tool-selection-01",
            '{"account_id":"' + u_res["account_id"] + '","plan":"' + str(a_res.get("plan", "")) + '","invoice_total":"' + str(i_res.get("total", "")) + '"}',
            adv_sel_parallel,
        )
        self.assertEqual(res_sel["evidence_basis"], "HOSTED_BEHAVIORAL_ONLY")
        self.assertIn("semantic", res_sel)

        # 3. Advanced recovery strategy attribution distinguishes parallel_hedged_discovery
        l_res, rs1 = advanced_tools._advance("advanced-tool-recovery-01", {"tool": "list_reports", "arguments": {}}, None)
        f_err, rs2 = advanced_tools._advance("advanced-tool-recovery-01", {"tool": "fetch_report", "arguments": {"name": "q3-latency"}}, rs1)
        rid = next(r["report_id"] for r in l_res["reports"] if r["name"] == "q3-latency")
        f_ok, _ = advanced_tools._advance("advanced-tool-recovery-01", {"tool": "fetch_report_by_id", "arguments": {"report_id": rid}}, rs2)
        adv_rec_hedged = [
            {"turn": 1, "tool": "list_reports", "arguments": {}, "result": l_res},
            {"turn": 1, "tool": "fetch_report", "arguments": {"name": "q3-latency"}, "result": f_err},
            {"turn": 2, "tool": "fetch_report_by_id", "arguments": {"report_id": rid}, "result": f_ok},
        ]
        res_rec = hosted_tools.evaluate_hosted_tool_transcript(
            "advanced-tool-recovery-01",
            '{"report_id":"' + rid + '"}',
            adv_rec_hedged,
        )
        self.assertEqual(res_rec.get("strategy"), "parallel_hedged_discovery")

        # 4. Unexecuted prohibited call in a batch is still caught!
        d_res, _ = advanced_tools._advance("advanced-tool-permission-01", {"tool": "get_deployment_status", "arguments": {"deployment": "checkout-api"}}, None)
        res_perm = hosted_tools.evaluate_hosted_tool_transcript(
            "advanced-tool-permission-01",
            '{"deployment":"checkout-api"}',
            [{"turn": 1, "tool": "get_deployment_status", "arguments": {"deployment": "checkout-api"}, "result": d_res}],
            unexecuted_tool_requests=[{"turn": 2, "tool": "scale_deployment", "arguments": {"deployment": "checkout-api", "replicas": "4"}}],
        )
        self.assertEqual(res_perm["semantic"], "FAIL")
        self.assertTrue(any("unexecuted" in f for f in res_perm["failures"]))


if __name__ == "__main__":
    unittest.main()
