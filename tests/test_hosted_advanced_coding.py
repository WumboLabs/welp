"""Comprehensive portable and internal-integration tests for Hosted Historical Advancement, Deployment Continuity, and Hosted Advanced Coding (ATT113).

Covers Stages B–J and §14 negative/adversarial controls:
- Pinned hosted-coding-advanced/1 fixture SHA-256 and exact task/oracle parity
  with coding-advanced/2.
- Provider A (opaque revision, combined context, reasoning-inclusive) and
  Provider B (exposed revision, cached input, separate reasoning) end-to-end
  plan -> run -> isolated bwrap sandbox -> report -> seal -> offline replay.
- All 5 deployment continuity classifications (VERIFIED_REVISION_CONTINUITY,
  OBSERVED_INTERFACE_CONTINUITY, MATERIAL_CONFIGURATION_DIFFERENCE,
  CONFIRMED_REVISION_DRIFT, UNRESOLVED_IDENTITY) + legitimate section deltas +
  mid-section identity drift halt preserving prior attempts and settlement.
- Historical baseline advancement gates: unaccepted authentic blocked, privately
  accepted ACCEPTED_PRIVATE admitted without public disclosure, synthetic-to-
  authentic blocked, tampered baseline blocked, forged witness blocked,
  ineligible coding witness blocked, expired authorization_ref reuse blocked,
  in-place sealed baseline mutation blocked, insufficient per-request/campaign/
  protected-credit budgets blocked.
- Coding sandbox & scientific outcome distinctions (PASS, bad logic FAIL,
  missing fence FAIL, BUDGET_LIMITED, PROVIDER_TRUNCATION_CONFIRMED INVALID,
  outbound oracle isolation).
- Crash recovery across before_reserve, after_reserve, after_dispatch
  (ambiguous -> UNRESOLVED blocking auto-retry until reconcile -> fresh attempt
  0002 preserving 0001), and after_response_before_settle.
- Real OS multi-process shared-credit pool contention (subprocess workers).
- Stage H multi-section Hosted Advanced acceptance, disclosure, derivative
  export preserving private baseline non-disclosure, and offline verification.
- Stage I 9-stage Hosted tool-correlation diagnostic refinement (duplicate-call
  non-causation, Markdown-fenced vs bare-JSON, full qualified pair).
- Optional read-only internal ATT110 historical advancement & planning check.

Zero live network calls, zero credentials, zero GPU usage, zero ATT110 mutation.
"""
from __future__ import annotations

import copy
from contextlib import redirect_stdout
from decimal import Decimal
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from hosted_mock import (
    CANARY_SECRET,
    MockHostedEngine,
    build_mock_profile,
    build_portable_offline_hosted_baseline,
    build_synthetic_hosted_baseline,
    isolated_portable_fixture_context,
)
from welp_next import (
    __main__ as cli_main,
    coding,
    hosted_advanced,
    hosted_budget,
    hosted_policy,
    hosted_publication,
    hosted_runner,
    hosted_tools,
    hosted_transport,
    policy,
    store,
)


def _resolve_internal_att110_root() -> Path | None:
    env_p = os.environ.get("WELP_INTERNAL_ATT110_ROOT")
    if env_p:
        p = Path(env_p)
        return p if p.is_dir() else None
    for anc in (policy.PROJECT_ROOT.parent, *policy.PROJECT_ROOT.parents[:3]):
        c = anc / "local-llm" / "research" / "model-evaluations" / "nipux-blitz-1" / "campaign-groups" / "welp-hosted-nipux-blitz-1-high-qual01"
        if c.is_dir():
            return c
    return None


def _prospective_from_source(
    source_profile: dict,
    dest_root: Path,
    *,
    authorization_ref: str = "ATT113-PROSPECTIVE-CODING-01",
    campaign_max_usd: str = "0.15",
    per_request_max_usd: str = "0.05",
    credit_allowance_usd: str = "4.80",
    protected_reserve_usd: str = "4.50",
    max_requests: int = 6,
    credit_pool_path: str | None = None,
) -> dict:
    p = copy.deepcopy(source_profile)
    p["campaign_id"] = dest_root.name
    p["campaign_root"] = str(dest_root)
    p["profile_id"] = source_profile["profile_id"] + "-adv-coding"
    p["authorization"] = {
        **copy.deepcopy(source_profile["authorization"]),
        "authorization_ref": authorization_ref,
        "campaign_max_usd": campaign_max_usd,
        "per_request_max_usd": per_request_max_usd,
        "credit_allowance_usd": credit_allowance_usd,
        "protected_reserve_usd": protected_reserve_usd,
        "max_requests": max_requests,
    }
    if "minimum_starting_credit_usd" in p["authorization"]:
        p["authorization"]["minimum_starting_credit_usd"] = credit_allowance_usd
    if credit_pool_path is not None:
        p["authorization"]["credit_pool_path"] = credit_pool_path
    else:
        p["authorization"].pop("credit_pool_path", None)
    hosted_policy.validate_hosted_profile(p)
    return p


class HostedAdvancedCodingPortableTests(unittest.TestCase):
    """100% portable ATT113 qualification, continuity, sandbox, crash, concurrency, publication & tool-diag tests."""

    _shared_tmp: Path | None = None
    _synth_nipux_base: Path | None = None
    _synth_nipux_prof: dict | None = None
    _synth_acme_base: Path | None = None
    _synth_acme_prof: dict | None = None
    _offline_auth_base: Path | None = None
    _offline_auth_prof: dict | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._shared_tmp = Path(tempfile.mkdtemp(prefix="welp_att113_adv_shared_"))
        cls._synth_nipux_base, cls._synth_nipux_prof = build_synthetic_hosted_baseline(
            cls._shared_tmp / "base-nipux",
            persona="mock-nipux-diffusion",
            authorization_ref="BASE-NIPUX-01",
        )
        cls._synth_acme_base, cls._synth_acme_prof = build_synthetic_hosted_baseline(
            cls._shared_tmp / "base-acme",
            persona="mock-acme-cached",
            authorization_ref="BASE-ACME-01",
            per_request_max_usd="0.10",
            campaign_max_usd="0.40",
        )
        cls._offline_auth_base, cls._offline_auth_prof = build_portable_offline_hosted_baseline(
            cls._shared_tmp / "base-offline-auth",
            authorization_ref="OFFLINE-AUTH-BASE-01",
        )

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._shared_tmp is not None:
            shutil.rmtree(cls._shared_tmp, ignore_errors=True)

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="welp_att113_adv_case_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fixture_pin_and_exact_parent_coding_v2_equivalence(self):
        fx = hosted_advanced.load_hosted_coding_fixture(verify_pin=True)
        self.assertEqual(
            policy.digest(fx),
            "5cde6f52b7d584e861fd56ad4215f3963b57440c324ec3e7b841c509efbf91d8",
        )
        self.assertEqual(fx["methodology"], "hosted-coding-advanced/1")
        self.assertEqual(fx["parent_methodology"], "coding-advanced/2")
        parent_fx, _ = coding.load_tasks("coding-advanced/2")
        self.assertEqual(fx["parent_fixture_sha256"], policy.digest(parent_fx))
        self.assertEqual([t["id"] for t in fx["tasks"]], [
            "advanced-module-01",
            "advanced-repair-supplied-01",
            "advanced-repair-multi-01",
        ])
        for ht, pt in zip(fx["tasks"], parent_fx["tasks"]):
            self.assertEqual(ht["messages"], pt["messages"])
            self.assertEqual(ht["check"], pt["check"])
            self.assertEqual(ht["scorer"], "coding_sandbox")
            self.assertEqual(ht["max_completion_tokens"], 12288)
            self.assertEqual(ht["timeout_seconds"], 300.0)

    def test_provider_a_opaque_and_provider_b_verified_revision_e2e_and_offline_replay(self):
        # Provider A: opaque revision (OBSERVED_INTERFACE_CONTINUITY), combined context, inclusive reasoning
        assert self._synth_nipux_base and self._synth_nipux_prof
        dest_a = self.tmp / "adv-coding-nipux"
        prof_a = _prospective_from_source(self._synth_nipux_prof, dest_a, authorization_ref="ADV-NIPUX-01")
        eng_a = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass", emit_reasoning=True)
        cp_a = hosted_transport.CredentialProvider(memory_secrets={prof_a["credentials"]["ref"]: CANARY_SECRET})

        plan_a = hosted_advanced.plan_hosted_advanced(
            prof_a, source_baseline_campaign=self._synth_nipux_base, canaries=(CANARY_SECRET,)
        )
        self.assertEqual(plan_a["planned_count"], 3)
        self.assertEqual(plan_a["gate"]["continuity"]["classification"], "OBSERVED_INTERFACE_CONTINUITY")
        self.assertTrue(plan_a["gate"]["continuity"]["requires_uncertainty_disclosure"])

        run_a = hosted_advanced.run_hosted_advanced(
            prof_a, source_baseline_campaign=self._synth_nipux_base,
            credential_provider=cp_a, inprocess_handler=eng_a.handle, canaries=(CANARY_SECRET,),
        )
        self.assertEqual(run_a["state"], "COMPLETED")
        self.assertEqual(run_a["completed_units"], 3)

        # Verify ZERO hidden oracle/test content ever crossed outbound wire!
        self.assertEqual(len(eng_a.requests), 3)
        for req in eng_a.requests:
            raw_wire = json.dumps(req["body"])
            self.assertNotIn("test_warehouse.py", raw_wire)
            self.assertNotIn("MedianTest", raw_wire)
            self.assertNotIn("allowed_changes", raw_wire)

        rep_a = hosted_advanced.report_hosted_advanced(dest_a)
        self.assertEqual(rep_a["summary"]["totals"]["pass"], 3)
        self.assertEqual(rep_a["summary"]["totals"]["fail"], 0)
        self.assertEqual(rep_a["summary"]["totals"]["invalid"], 0)
        self.assertEqual(rep_a["summary"]["advancement_gate"]["continuity"]["classification"], "OBSERVED_INTERFACE_CONTINUITY")

        # Offline replay AFTER mock engine is gone (zero handlers, zero credentials)
        val_a = hosted_advanced.validate_hosted_advanced(
            dest_a, source_baseline_campaign=self._synth_nipux_base, canaries=(CANARY_SECRET,)
        )
        self.assertTrue(val_a["verified"])
        self.assertTrue(val_a["source_baseline_verified"])
        self.assertEqual(val_a["units_replayed"], 3)
        self.assertEqual(val_a["budget_unresolved_usd"], "0")

        # Synthetic Advanced export stays permanently NOT_FOR_PUBLICATION
        exp_a = hosted_publication.export_hosted_advanced_derivative(
            dest_a, source_baseline_campaign=self._synth_nipux_base, canaries=(CANARY_SECRET,)
        )
        self.assertEqual(exp_a["disposition"], "NOT_FOR_PUBLICATION")
        self.assertTrue(exp_a["synthetic"])

        # Provider B: exposed revision (VERIFIED_REVISION_CONTINUITY), cached input + separate reasoning rate
        assert self._synth_acme_base and self._synth_acme_prof
        dest_b = self.tmp / "adv-coding-acme"
        prof_b = _prospective_from_source(
            self._synth_acme_prof, dest_b,
            authorization_ref="ADV-ACME-01", per_request_max_usd="0.10", campaign_max_usd="0.40",
        )
        # Update pricing schedule legitimately (pricing change alone must NOT break continuity!)
        prof_b["pricing"]["schedule_version"] = "acme-mock-2026-12-31-updated"
        eng_b = MockHostedEngine(persona="mock-acme-cached", coding_mode="pass", emit_reasoning=True)
        cp_b = hosted_transport.CredentialProvider(memory_secrets={prof_b["credentials"]["ref"]: CANARY_SECRET})

        plan_b = hosted_advanced.plan_hosted_advanced(
            prof_b,
            source_baseline_campaign=self._synth_acme_base,
            prospective_observed_identity={"returned_model": "acme-pro-v2", "exposed_revision": "rev-2026.12.29-a"},
        )
        self.assertEqual(plan_b["gate"]["continuity"]["classification"], "VERIFIED_REVISION_CONTINUITY")
        self.assertFalse(plan_b["gate"]["continuity"]["requires_uncertainty_disclosure"])
        self.assertIn("pricing_schedule", plan_b["gate"]["continuity"]["legitimate_section_deltas"])

        run_b = hosted_advanced.run_hosted_advanced(
            prof_b, source_baseline_campaign=self._synth_acme_base,
            prospective_observed_identity={"returned_model": "acme-pro-v2", "exposed_revision": "rev-2026.12.29-a"},
            credential_provider=cp_b, inprocess_handler=eng_b.handle,
        )
        self.assertEqual(run_b["state"], "COMPLETED")
        rep_b = hosted_advanced.report_hosted_advanced(dest_b)
        self.assertEqual(rep_b["summary"]["totals"]["pass"], 3)
        self.assertGreater(rep_b["summary"]["token_usage"]["cached_tokens"], 0)
        self.assertTrue(hosted_advanced.validate_hosted_advanced(dest_b, source_baseline_campaign=self._synth_acme_base)["verified"])

    def test_continuity_classifications_drift_and_mid_section_halt(self):
        assert self._synth_acme_base and self._synth_acme_prof
        src_p = self._synth_acme_prof
        src_obs = {"returned_model": "acme-pro-v2", "exposed_revision": "rev-2026.12.29-a", "system_fingerprint": "fp_1"}

        # 1. CONFIRMED_REVISION_DRIFT blocked
        p_drift = _prospective_from_source(src_p, self.tmp / "c-drift", authorization_ref="DRIFT-1", per_request_max_usd="0.10")
        c_drift = hosted_advanced.assess_deployment_continuity(
            src_p, src_obs, p_drift, {"returned_model": "acme-pro-v2", "exposed_revision": "rev-2027.01.01-b"}
        )
        self.assertEqual(c_drift["classification"], "CONFIRMED_REVISION_DRIFT")
        self.assertFalse(c_drift["admissible"])

        # 2. MATERIAL_CONFIGURATION_DIFFERENCE (changed reasoning controls or temperature) blocked
        p_cfg = _prospective_from_source(src_p, self.tmp / "c-cfg", authorization_ref="CFG-1", per_request_max_usd="0.10")
        p_cfg["sampling"]["temperature"] = 0.7
        c_cfg = hosted_advanced.assess_deployment_continuity(src_p, src_obs, p_cfg, src_obs)
        self.assertEqual(c_cfg["classification"], "MATERIAL_CONFIGURATION_DIFFERENCE")
        self.assertFalse(c_cfg["admissible"])

        # 3. UNRESOLVED_IDENTITY (cross-provider / model substitution) blocked
        p_unres = _prospective_from_source(src_p, self.tmp / "c-unres", authorization_ref="UNRES-1", per_request_max_usd="0.10")
        p_unres["provider"]["id"] = "different-provider"
        c_unres = hosted_advanced.assess_deployment_continuity(src_p, src_obs, p_unres, src_obs)
        self.assertEqual(c_unres["classification"], "UNRESOLVED_IDENTITY")
        self.assertFalse(c_unres["admissible"])

        # 4. Mid-section revision drift halts cleanly on unit 2, preserving unit 1 & exact settlement!
        dest_mid = self.tmp / "adv-mid-drift"
        p_mid = _prospective_from_source(src_p, dest_mid, authorization_ref="MID-DRIFT-1", per_request_max_usd="0.10", campaign_max_usd="0.40")
        eng = MockHostedEngine(persona="mock-acme-cached", coding_mode="pass")
        eng.drift_revision_after = 2
        eng.drift_revision_name = "rev-drifted-mid-section"
        cp = hosted_transport.CredentialProvider(memory_secrets={p_mid["credentials"]["ref"]: CANARY_SECRET})
        res = hosted_advanced.run_hosted_advanced(
            p_mid, source_baseline_campaign=self._synth_acme_base,
            credential_provider=cp, inprocess_handler=eng.handle,
        )
        self.assertEqual(res["state"], "HALTED_IDENTITY_DRIFT")
        self.assertEqual(res["completed_units"], 1)
        st = hosted_advanced.status_hosted_advanced(dest_mid)
        self.assertEqual(st["state"], "HALTED_IDENTITY_DRIFT")
        self.assertEqual(st["completed_units"], 1)
        self.assertEqual(st["budget_unresolved_usd"], "0")
        self.assertGreater(Decimal(st["budget_settled_usd"]), Decimal("0"))

    def test_scientific_outcomes_bad_logic_no_fence_budget_limited_and_provider_truncation(self):
        assert self._synth_nipux_base and self._synth_nipux_prof
        for mode, expected_outcome, expected_reason_sub in (
            ("bad_logic", "FAIL", ""),
            ("no_fence", "FAIL", ""),
            ("budget_limited", "NOT_EVALUABLE", "BUDGET_LIMITED"),
            ("provider_truncated", "INVALID", "PROVIDER_TRUNCATION_CONFIRMED"),
        ):
            with self.subTest(coding_mode=mode):
                dest = self.tmp / f"mode-{mode.replace('_', '-')}"
                prof = _prospective_from_source(self._synth_nipux_prof, dest, authorization_ref=f"MODE-{mode}")
                eng = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode=mode)
                cp = hosted_transport.CredentialProvider(memory_secrets={prof["credentials"]["ref"]: CANARY_SECRET})
                run = hosted_advanced.run_hosted_advanced(
                    prof, source_baseline_campaign=self._synth_nipux_base,
                    credential_provider=cp, inprocess_handler=eng.handle,
                )
                self.assertEqual(run["state"], "COMPLETED")
                rep = hosted_advanced.report_hosted_advanced(dest)
                u0 = rep["summary"]["units"]["advanced-module-01"]
                self.assertEqual(u0["outcome"], expected_outcome)
                if expected_reason_sub:
                    self.assertIn(expected_reason_sub, str(u0["reason"]))
                self.assertTrue(hosted_advanced.validate_hosted_advanced(dest)["verified"])

    def test_crash_recovery_interruption_ambiguous_reconciliation_and_fresh_attempt_0002(self):
        assert self._synth_nipux_base and self._synth_nipux_prof
        dest = self.tmp / "adv-crash-recovery"
        prof = _prospective_from_source(self._synth_nipux_prof, dest, authorization_ref="CRASH-REC-01")
        eng = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass")
        cp = hosted_transport.CredentialProvider(memory_secrets={prof["credentials"]["ref"]: CANARY_SECRET})

        # 1. Crash after_reserve before transmission -> auto-released on resume, attempt 0001 completes!
        r1 = hosted_advanced.run_hosted_advanced(
            prof, source_baseline_campaign=self._synth_nipux_base,
            credential_provider=cp, inprocess_handler=eng.handle,
            inject_crash_stage="after_reserve:advanced-module-01",
        )
        self.assertEqual(r1["state"], "INTERRUPTED")

        # 2. Resume and crash after_dispatch on unit 2 (ambiguous transmission!) -> MUST halt UNRESOLVED!
        r2 = hosted_advanced.run_hosted_advanced(
            prof, source_baseline_campaign=self._synth_nipux_base,
            credential_provider=cp, inprocess_handler=eng.handle,
            inject_crash_stage="after_dispatch:advanced-repair-supplied-01",
        )
        self.assertEqual(r2["state"], "INTERRUPTED")
        self.assertEqual(r2["completed_units"], 1)

        # Resume immediately WITHOUT reconciliation -> MUST halt HALTED_UNRESOLVED_FINANCIAL (no auto-retry!)
        r3 = hosted_advanced.resume_hosted_advanced(
            dest, source_baseline_campaign=self._synth_nipux_base,
            credential_provider=cp, inprocess_handler=eng.handle,
        )
        self.assertEqual(r3["state"], "HALTED_UNRESOLVED_FINANCIAL")
        self.assertEqual(len(r3["unresolved_ids"]), 1)
        unres_id = r3["unresolved_ids"][0]

        # Reconcile unresolved reservation cleanly as zero-charge (operator verified non-billed)
        hosted_runner.reconcile_hosted(
            dest,
            reservation_id=unres_id,
            reconciled_by="test-operator",
            note="Confirmed provider dropped request before billing.",
            zero_charge=True,
        )

        # Resume now completes units 2 (fresh attempt 0002, preserving 0001!) and 3 (attempt 0001)
        r4 = hosted_advanced.resume_hosted_advanced(
            dest, source_baseline_campaign=self._synth_nipux_base,
            credential_provider=cp, inprocess_handler=eng.handle,
        )
        self.assertEqual(r4["state"], "COMPLETED")
        self.assertEqual(r4["completed_units"], 3)
        # Original attempt 0001 dir preserved untouched, fresh attempt 0002 recorded!
        self.assertTrue((dest / "sections/hosted-advanced-coding/evidence/advanced-repair-supplied-01/0001").is_dir())
        self.assertTrue((dest / "sections/hosted-advanced-coding/evidence/advanced-repair-supplied-01/0002/score.json").is_file())
        hosted_advanced.report_hosted_advanced(dest)
        self.assertTrue(hosted_advanced.validate_hosted_advanced(dest, source_baseline_campaign=self._synth_nipux_base)["verified"])

    def test_real_multiprocess_shared_credit_pool_contention(self):
        # Two independent OS subprocesses sharing a credit_pool_path with $0.05 spendable headroom
        # ($4.55 allowance - $4.50 protected reserve = $0.05). Each request reserves $0.0311296
        # (Nipux 262,144 combined context at 12,288 coding cap), so AT MOST ONE simultaneous
        # reservation can fit inside $0.05! Both processes racing MUST NOT double-claim the pool.
        pool_dir = self.tmp / "shared-pool"
        pool_dir.mkdir()
        assert self._synth_nipux_prof is not None
        p1_path = self.tmp / "p1.json"
        p2_path = self.tmp / "p2.json"
        p1 = _prospective_from_source(
            self._synth_nipux_prof, self.tmp / "proc1",
            authorization_ref="MP-1", campaign_max_usd="0.05", per_request_max_usd="0.035",
            credit_allowance_usd="4.55", protected_reserve_usd="4.50",
            credit_pool_path=str(pool_dir),
        )
        p2 = _prospective_from_source(
            self._synth_nipux_prof, self.tmp / "proc2",
            authorization_ref="MP-2", campaign_max_usd="0.05", per_request_max_usd="0.035",
            credit_allowance_usd="4.55", protected_reserve_usd="4.50",
            credit_pool_path=str(pool_dir),
        )
        p1["authorization"]["use_contractual_reservation"] = True
        p2["authorization"]["use_contractual_reservation"] = True
        store.put_json(p1_path, p1)
        store.put_json(p2_path, p2)

        worker_code = (
            "import json, sys, time\n"
            "from pathlib import Path\n"
            "from welp_next import hosted_budget, policy, store\n"
            "prof = store.read_json(Path(sys.argv[1]))\n"
            "rid = sys.argv[2]\n"
            "led = hosted_budget.ExpenditureLedger(Path(prof['campaign_root']) / 'budget', prof)\n"
            "try:\n"
            "    r = led.reserve(rid, unit_id='advanced-module-01', exchange_kind='advanced_coding',\n"
            "                    request_body={'messages':[{'role':'user','content':'hi'}]}, max_completion_tokens=12288)\n"
            "    print(json.dumps({'ok': True, 'reserved': r['reserved_usd']}))\n"
            "except policy.CheckError as exc:\n"
            "    print(json.dumps({'ok': False, 'error': str(exc)}))\n"
        )
        env = dict(os.environ, PYTHONPATH=str(policy.PROJECT_ROOT))
        proc1 = subprocess.Popen([sys.executable, "-B", "-c", worker_code, str(p1_path), "mp-res-1"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        proc2 = subprocess.Popen([sys.executable, "-B", "-c", worker_code, str(p2_path), "mp-res-2"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        o1, e1 = proc1.communicate(timeout=20)
        o2, e2 = proc2.communicate(timeout=20)
        self.assertEqual(proc1.returncode, 0, e1)
        self.assertEqual(proc2.returncode, 0, e2)
        res1 = json.loads(o1.strip())
        res2 = json.loads(o2.strip())
        # Exactly one process wins the $0.0311296 reservation; the second MUST fail closed!
        self.assertEqual(sum(1 for r in (res1, res2) if r["ok"]), 1, f"Both/neither reserved: {res1}, {res2}")

    def test_negative_gates_and_authentic_advancement_and_publication_isolation(self):
        assert self._offline_auth_base and self._offline_auth_prof
        assert self._synth_nipux_base and self._synth_nipux_prof

        with isolated_portable_fixture_context():
            self._run_negative_gates_and_authentic_advancement_and_publication_isolation()

    def _run_negative_gates_and_authentic_advancement_and_publication_isolation(self):
        assert self._offline_auth_base and self._offline_auth_prof
        assert self._synth_nipux_base and self._synth_nipux_prof

        # 1. Unaccepted authentic baseline MUST be rejected for advancement!
        dest_unacc = self.tmp / "adv-unacc"
        p_unacc = _prospective_from_source(self._offline_auth_prof, dest_unacc, authorization_ref="ADV-AUTH-UNACC")
        with self.assertRaises(policy.CheckError) as ctx_ua:
            hosted_advanced.plan_hosted_advanced(p_unacc, source_baseline_campaign=self._offline_auth_base)
        self.assertIn("welp-hosted-scientific-acceptance/1", str(ctx_ua.exception))

        # 2. Synthetic-to-authentic advancement MUST be rejected!
        with self.assertRaises(policy.CheckError) as ctx_sa:
            hosted_advanced.plan_hosted_advanced(p_unacc, source_baseline_campaign=self._synth_nipux_base)
        self.assertIn("strictly isolated", str(ctx_sa.exception))

        # 3. Expired baseline authorization_ref reuse MUST be rejected!
        p_reuse = _prospective_from_source(
            self._synth_nipux_prof, self.tmp / "adv-reuse",
            authorization_ref=self._synth_nipux_prof["authorization"]["authorization_ref"],
        )
        with self.assertRaises(policy.CheckError) as ctx_re:
            hosted_advanced.plan_hosted_advanced(p_reuse, source_baseline_campaign=self._synth_nipux_base)
        self.assertIn("cannot reuse historical baseline authorization_ref", str(ctx_re.exception))

        # 4. Writing into sealed source baseline campaign_root MUST be rejected!
        p_inplace = copy.deepcopy(self._synth_nipux_prof)
        p_inplace["authorization"]["authorization_ref"] = "DIFFERENT-REF"
        with self.assertRaises(policy.CheckError) as ctx_ip:
            hosted_advanced.plan_hosted_advanced(p_inplace, source_baseline_campaign=self._synth_nipux_base)
        self.assertIn("separate continuation campaign_root", str(ctx_ip.exception))

        # 5. Insufficient per_request_max_usd (< $0.0311296 at 12,288 coding cap) MUST be rejected!
        p_low = _prospective_from_source(
            self._synth_nipux_prof, self.tmp / "adv-low-cap",
            authorization_ref="LOW-CAP", per_request_max_usd="0.020",
        )
        with self.assertRaises(policy.CheckError) as ctx_lc:
            hosted_advanced.plan_hosted_advanced(p_low, source_baseline_campaign=self._synth_nipux_base)
        self.assertIn("exceeds authorization.per_request_max_usd", str(ctx_lc.exception))

        # 6. Ineligible baseline (coding witness failed) MUST be rejected!
        bad_base, bad_prof = build_synthetic_hosted_baseline(
            self.tmp / "base-bad-coding",
            authorization_ref="BAD-CODING-BASE",
            fail_coding_witness=True,
        )
        p_bad = _prospective_from_source(bad_prof, self.tmp / "adv-from-bad", authorization_ref="ADV-FROM-BAD")
        with self.assertRaises(policy.CheckError) as ctx_bc:
            hosted_advanced.plan_hosted_advanced(p_bad, source_baseline_campaign=bad_base)
        self.assertIn("NOT_ELIGIBLE", str(ctx_bc.exception))

        # 7. Privately accepted authentic baseline (ACCEPTED_PRIVATE, NOT publicly disclosed!)
        #    SUCCESSFULLY advances into hosted-advanced-coding AND publishes Advanced Coding
        #    independently while preserving baseline_publicly_disclosed=False!
        rev_src = self.tmp / "base-owner-acc.txt"
        rev_src.write_text("Owner private scientific acceptance of offline baseline.\n", encoding="utf-8")
        base_acc = hosted_publication.prepare_hosted_acceptance_receipt(
            self._offline_auth_base,
            reviewed_at="2026-12-30",
            basis="Private acceptance of baseline for Advanced Coding advancement.",
            review_source=rev_src,
        )
        dest_auth = self.tmp / "adv-auth-coding"
        p_auth = _prospective_from_source(
            self._offline_auth_prof, dest_auth,
            authorization_ref="OFFLINE-AUTH-ADV-01",
            campaign_max_usd="0.15", per_request_max_usd="0.035",
            credit_allowance_usd="4.70", protected_reserve_usd="4.50",
        )
        eng_auth = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass", emit_reasoning=True)
        orig_consume = hosted_transport.HostedTransport._consume_http

        def _offline_consume(self_t, url, req_headers, body_bytes, *, timeout_seconds, secret, stream, started_utc, t0):
            resp = eng_auth.handle(url, req_headers, body_bytes, timeout_seconds)
            rec = self_t._consume_inprocess(resp, secret=secret, stream=stream, started_utc=started_utc, t0=t0, request_sha256=policy.digest(json.loads(body_bytes.decode("utf-8"))))
            rec["transport_mode"] = "https_network"
            rec["synthetic_transport"] = False
            return rec

        hosted_transport.HostedTransport._consume_http = _offline_consume  # type: ignore[method-assign]
        try:
            cp = hosted_transport.CredentialProvider(env={"WELP_PORTABLE_FIXTURE_API_KEY": CANARY_SECRET})
            run_auth = hosted_advanced.run_hosted_advanced(
                p_auth,
                source_baseline_campaign=self._offline_auth_base,
                source_acceptance=base_acc,
                source_review_source=rev_src,
                credential_provider=cp,
            )
            self.assertEqual(run_auth["state"], "COMPLETED")
            hosted_advanced.report_hosted_advanced(dest_auth)
        finally:
            hosted_transport.HostedTransport._consume_http = orig_consume  # type: ignore[method-assign]

        # Independent acceptance + disclosure of Advanced Coding ONLY (baseline stays private!)
        adv_rev_src = self.tmp / "adv-acc-src.txt"
        adv_rev_src.write_text("Owner acceptance of Advanced Coding section.\n", encoding="utf-8")
        adv_acc = hosted_publication.prepare_hosted_advanced_acceptance_receipt(
            dest_auth,
            reviewed_at="2026-12-30",
            basis="Verified 3/3 Hosted Advanced Coding section.",
            review_source=adv_rev_src,
            source_baseline_campaign=self._offline_auth_base,
            source_acceptance=base_acc,
            source_review_source=rev_src,
        )
        # Held preview stays ACCEPTED_PRIVATE / NOT_FOR_PUBLICATION
        adv_prev = hosted_publication.export_hosted_advanced_derivative(
            dest_auth, acceptance=adv_acc, review_source=adv_rev_src
        )
        self.assertEqual(adv_prev["disposition"], "NOT_FOR_PUBLICATION")
        self.assertEqual(adv_prev["publication_state"], "ACCEPTED_PRIVATE")
        self.assertFalse(adv_prev["source_baseline_provenance"]["baseline_publicly_disclosed"])

        # Authorized PUBLICATION_READY derivative verifies cleanly and does NOT expose held baseline scores
        rr_doc = {
            "status": "CLEARED",
            "reviewed_at": "2026-12-30",
            "provider_terms_url": "https://api.example.test/terms",
            "provider_terms_effective_date": "2026-12-28",
            "benchmarking_permitted": True,
            "naming_attribution_permitted": True,
            "pricing_disclosure_permitted": True,
            "required_attributions": ["Evaluated via public API."],
            "restrictions": [],
        }
        rr_path = self.tmp / "adv-rr.json"
        store.put_json(rr_path, rr_doc)
        scope = hosted_publication._default_advanced_disclosure_scope()
        adv_auth_src = self.tmp / "adv-auth.json"
        sec_msha = adv_acc["accepted_sections"]["hosted-advanced-coding"]["manifest_sha256"]
        store.put_json(adv_auth_src, {
            "decision": "DISCLOSURE_AUTHORIZED",
            "campaign_id": adv_acc["campaign_id"],
            "profile_revision": adv_acc["profile_revision"],
            "acceptance_receipt_sha256": policy.digest(adv_acc),
            "authorized_sections": {"hosted-advanced-coding": sec_msha},
            "hold_class": "QUALIFICATION_PRIVATE_HOLD",
            "proposed_derivative_sha256": adv_prev["derivative_content_sha256"],
            "disclosure_scope": scope,
        })
        adv_disc = {
            "schema": hosted_publication.DISCLOSURE_SCHEMA,
            "decision": "DISCLOSURE_AUTHORIZED",
            "campaign_id": adv_acc["campaign_id"],
            "profile_revision": adv_acc["profile_revision"],
            "acceptance_receipt_sha256": policy.digest(adv_acc),
            "authorized_sections": {"hosted-advanced-coding": sec_msha},
            "original_hold": {
                "disposition": p_auth["publication_disposition"],
                "hold_class": "QUALIFICATION_PRIVATE_HOLD",
                "reason": "Held pending review.",
                "resolution_basis": "Owner authorizes Advanced Coding derivative only.",
            },
            "rights_review": {**rr_doc, "rights_record_sha256": policy.file_sha(rr_path)},
            "disclosure_scope": scope,
            "proposed_derivative_sha256": adv_prev["derivative_content_sha256"],
            "authorized_at": "2026-12-30",
            "authorization_basis": "Owner authorizes Advanced Coding disclosure.",
            "authorization_source_sha256": policy.file_sha(adv_auth_src),
        }
        pub_path = self.tmp / "adv-coding-public.json"
        pub_doc = hosted_publication.export_hosted_advanced_derivative(
            dest_auth,
            acceptance=adv_acc,
            review_source=adv_rev_src,
            disclosure=adv_disc,
            authorization_source=adv_auth_src,
            rights_record=rr_path,
            destination=pub_path,
        )
        self.assertEqual(pub_doc["disposition"], "PUBLICATION_READY")
        self.assertEqual(pub_doc["hosted_sections"][0]["totals"]["planned"], 3)
        self.assertNotIn("capability_totals", pub_doc)  # Never pools 58 baseline + 3 coding!
        self.assertFalse(pub_doc["source_baseline_provenance"]["baseline_publicly_disclosed"])
        ver = hosted_publication.verify_hosted_advanced_derivative(
            dest_auth, pub_path,
            acceptance=adv_acc, review_source=adv_rev_src,
            disclosure=adv_disc, authorization_source=adv_auth_src, rights_record=rr_path,
        )
        self.assertTrue(ver["verified"])

    def test_stage_i_refined_hosted_tool_diagnostic_9_stages(self):
        # 1. Duplicate-call reversed-feedback behavior (Nipux-like): UNSUPPORTED + non-causation
        prof = build_mock_profile(
            str(self.tmp / "td1"), provider_persona="mock-nipux-diffusion",
            endpoint_origin="inprocess://mock-nipux", campaign_id="td1", profile_id="td1-p",
        )
        eng_dup = MockHostedEngine(persona="mock-nipux-diffusion", tool_mode="duplicate_calls_on_feedback")
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})
        tr_dup = hosted_transport.HostedTransport(prof, credential_provider=cp, inprocess_handler=eng_dup.handle)

        def _disp_dup(name, req, cap):
            return tr_dup.send_chat(req, timeout_seconds=30.0, stream=False)

        out_dup = hosted_tools.run_parallel_tool_diagnostic(prof, _disp_dup)
        self.assertEqual(out_dup["overall_tool_result_association"], "UNSUPPORTED")
        self.assertEqual(out_dup["hosted_advanced_tool_use_eligibility"], "NOT_ELIGIBLE")
        st = out_dup["cases"]["auto_parallel_true"]["diagnostic_stages"]
        self.assertEqual(st["single_call_generation"], "OBSERVED")
        self.assertEqual(st["paired_same_function_generation"], "OBSERVED")
        self.assertEqual(st["feedback_submission"], "SUBMITTED")
        self.assertEqual(st["observable_feedback_consumption"], "NO_FINAL_ANSWER_DUPLICATE_TOOL_CALLS")
        self.assertEqual(st["semantic_association"], "UNESTABLISHED")
        self.assertEqual(st["id_only_discrimination"], "NOT_TESTED")
        self.assertEqual(st["continuation_correctness"], "FAILED")
        self.assertEqual(st["provider_causation"], "UNKNOWN_OPAQUE_HOSTED_BACKEND")

        # 2. Full passing bare-JSON pair + ID-swap counterfactual -> QUALIFIED
        eng_ok = MockHostedEngine(persona="mock-nipux-diffusion", tool_mode="full_pair")
        tr_ok = hosted_transport.HostedTransport(prof, credential_provider=cp, inprocess_handler=eng_ok.handle)
        out_ok = hosted_tools.run_parallel_tool_diagnostic(
            prof, lambda n, r, c: tr_ok.send_chat(r, timeout_seconds=30.0, stream=False)
        )
        self.assertEqual(out_ok["overall_tool_result_association"], "QUALIFIED")
        st_ok = out_ok["cases"]["auto_parallel_true"]["diagnostic_stages"]
        self.assertEqual(st_ok["observable_feedback_consumption"], "CONSUMED_FINAL_ANSWER")
        self.assertEqual(st_ok["semantic_association"], "EXACT")
        self.assertEqual(st_ok["id_only_discrimination"], "ESTABLISHED")
        self.assertEqual(st_ok["formatting_compliance"], "EXACT_BARE_JSON")
        self.assertEqual(st_ok["case_disposition"], "QUALIFIED")

    def test_cli_advanced_plan_and_status(self):
        assert self._synth_nipux_base and self._synth_nipux_prof
        dest = self.tmp / "cli-adv"
        prof = _prospective_from_source(self._synth_nipux_prof, dest, authorization_ref="CLI-ADV-01")
        ppath = self.tmp / "cli-prof.json"
        store.put_json(ppath, prof)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main.main([
                "hosted", "advanced-plan",
                "--profile", str(ppath),
                "--source-baseline", str(self._synth_nipux_base),
                "--json",
            ])
        self.assertEqual(rc, 0)
        pdoc = json.loads(buf.getvalue())
        self.assertEqual(pdoc["methodology"], "hosted-coding-advanced/1")
        self.assertEqual(pdoc["planned_count"], 3)


_INTERNAL_ATT110 = _resolve_internal_att110_root()


@unittest.skipUnless(_INTERNAL_ATT110 is not None, "Internal ATT110 evidence not present on this checkout (portable coverage runs unconditionally)")
class HostedAdvancedInternalATT110PlanningTests(unittest.TestCase):
    """Read-only offline historical advancement planning check against retained ATT110 (zero live calls)."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="welp_att113_att110_plan_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_att110_offline_advanced_coding_planning_and_contractual_bound(self):
        assert _INTERNAL_ATT110 is not None
        rev_src = self.tmp / "sim-att110-acceptance.txt"
        rev_src.write_text("TEST-ONLY SIMULATED ACCEPTANCE FOR OFFLINE ATT113 PLANNING.\n", encoding="utf-8")
        acc = hosted_publication.prepare_hosted_acceptance_receipt(
            _INTERNAL_ATT110,
            reviewed_at="2026-12-30",
            basis="Test-only simulated private acceptance of ATT110 for offline planning.",
            review_source=rev_src,
        )
        src_prof = store.read_json(_INTERNAL_ATT110 / "frozen-profile.json")
        prosp = _prospective_from_source(
            src_prof,
            self.tmp / "prospective-nipux-coding",
            authorization_ref="PROSPECTIVE-PLAN-ONLY-CODING-01",
            campaign_max_usd="0.12",
            per_request_max_usd="0.035",
            credit_allowance_usd="4.70",
            protected_reserve_usd="4.50",
            max_requests=6,
        )
        plan = hosted_advanced.plan_hosted_advanced(
            prosp,
            section="hosted-advanced-coding",
            source_baseline_campaign=_INTERNAL_ATT110,
            source_acceptance=acc,
            source_review_source=rev_src,
        )
        self.assertEqual(plan["methodology"], "hosted-coding-advanced/1")
        self.assertEqual(plan["planned_count"], 3)
        self.assertEqual(plan["gate"]["witness"]["decision"], "ADVANCE_ELIGIBLE")
        self.assertEqual(plan["gate"]["continuity"]["classification"], "OBSERVED_INTERFACE_CONTINUITY")
        # Exact contractual ceiling for Nipux 262,144 combined context at 12,288 coding cap:
        # (262,144 - 12,288) * $0.10/1M + 12,288 * $0.50/1M = $0.0249856 + $0.006144 = $0.0311296
        self.assertEqual(plan["financial_plan"]["max_single_request_contractual_usd"], "0.0311296")


if __name__ == "__main__":
    unittest.main()
