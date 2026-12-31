"""Comprehensive CPU-only regression suite for ATT115 Stage A1-A5 preflight items.

Covers:
- A1: Exact 64-character SHA-256 verification and full corpus reconstruction of
  ``advanced-lc-extended-integration-01`` (seed 11401, 128,934 UTF-8 bytes, 6 markers,
  distractors, reference facts, pinned ``hosted-long-context-advanced/1`` digest).
- A2: Long Context context admission, operational-estimate vs demonstrable-infeasibility
  separation, near-boundary estimates, provider rejection, partial coverage acceptance
  enforcement (rejecting unverified ESTIMATED_HEADROOM_NOT_RUN; requiring explicit partial
  acknowledgement for authoritative TECHNICAL_INFEASIBLE_NOT_RUN), and replay rejection
  of mislabeled infeasibility.
- A3: Suite-wide consolidated financial & request-limit enforcement via
  ``initialize_shared_suite_pool()``, shared continuity probe accounting, real OS
  multi-process racing near shared monetary and request caps, unresolved cross-section
  exposure, external balance tightening, reconciliation, forbidden historical refs,
  rogue authorization_ref rejection, and pool-policy rollback tamper detection.
- A5: Hosted Advanced Tool Use (NOT_ELIGIBLE / NOT_APPLICABLE) and Hosted Agentic
  (DEFERRED) disposition reconciliation preserving ATT110's INCONCLUSIVE qualification
  separately from ATT111.1's UNSUPPORTED diagnostic.

Zero live network calls. Zero provider expenditure. Zero credential access.
"""
from __future__ import annotations

import copy
from decimal import Decimal
import hashlib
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
from test_hosted_att113_1_integrity import _prospective_from, _reseal_section_manifest
from test_hosted_att114_reasoning_long_context import _make_offline_recorded_section, _prospective_for_section
from welp_next import (
    hosted_advanced,
    hosted_advanced_fixtures,
    hosted_budget,
    hosted_context,
    hosted_policy,
    hosted_publication,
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
        if (c / "sections" / "hosted-baseline" / "manifest.json").is_file():
            return c
    return None


class HostedATT115PreflightIntegrityTests(unittest.TestCase):
    """Portable CPU-only verification of all five ATT115 Stage A preflight items."""

    _cls_tmp: Path | None = None
    _synth_base: Path | None = None
    _synth_prof: dict | None = None
    _offline_base: Path | None = None
    _offline_prof: dict | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._cls_tmp = Path(tempfile.mkdtemp(prefix="welp-att115-cls-"))
        cls._synth_base, cls._synth_prof = build_synthetic_hosted_baseline(
            cls._cls_tmp / "synth-att115-base",
            persona="mock-nipux-diffusion",
            exposed_revision=None,
            authorization_ref="SYNTH-ATT115-BASE-01",
        )
        cls._offline_base, cls._offline_prof = build_portable_offline_hosted_baseline(
            cls._cls_tmp / "offline-att115-base"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._cls_tmp is not None:
            shutil.rmtree(cls._cls_tmp, ignore_errors=True)

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="welp-att115-"))
        self.repo_root = Path(__file__).resolve().parents[1]

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ------------------------------------------------------------------
    # Stage A1: Complete 64-char SHA-256 & Full Extended Corpus Verification
    # ------------------------------------------------------------------
    def test_a1_extended_long_context_exact_64_char_digest_and_corpus_reconstruction(self):
        lfix = hosted_advanced_fixtures.load_hosted_long_context_fixture(verify_pin=True)
        self.assertEqual(
            policy.digest(lfix),
            "6a17c6fc7a08ada74ef42778a925ab4f5ba1db7a71b7c0733fdbffa715e91d29",
        )
        ext = next(t for t in lfix["tasks"] if t["id"] == "advanced-lc-extended-integration-01")
        raw_bytes = ext["messages"][0]["content"].encode("utf-8")
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()

        # Complete 64-hex SHA-256 (correcting ATT114 narrative 62-char typo without altering frozen fixture)
        self.assertEqual(len(actual_sha), 64)
        self.assertEqual(
            actual_sha,
            "5bf586966bd4d0885a2c25aa1e19e37ef22169f06f15a5ed00ed66cccccfe624",
        )
        self.assertEqual(len(raw_bytes), 128934)
        cm = ext["hosted_corpus_metadata"]
        self.assertEqual(cm["seed"], 11401)
        self.assertEqual(cm["content_sha256"], actual_sha)
        self.assertEqual(cm["utf8_bytes"], 128934)
        self.assertAlmostEqual(cm["occupancy_pct"], 98.3688, places=3)
        self.assertLessEqual(cm["max_placement_error_pp"], 0.50)

        # All 6 authoritative & distractor notices present uniquely in increasing order
        expected_ids = [
            "directive-alpha",
            "directive-beta",
            "amendment-1",
            "draft-proposal",
            "audit-note-7",
            "amendment-2",
        ]
        offsets = [cm["record_byte_offsets"][k] for k in expected_ids]
        self.assertEqual(offsets, sorted(offsets))
        self.assertEqual(len(set(offsets)), 6)

        # Expected reference facts preserved verbatim
        self.assertEqual(
            ext["check"]["values"],
            {
                "failover_target": "relay-kestrel-07",
                "effective_batch_size": 325,
                "authoritative_batch_source": "amendment-1",
                "escalation_phone": "UNKNOWN",
            },
        )
        ver = hosted_advanced_fixtures.verify_long_context_corpus_integrity(ext, ext["messages"])
        self.assertEqual(ver["content_sha256"], actual_sha)
        self.assertTrue(ver["verified"])

    # ------------------------------------------------------------------
    # Stage A2: Long Context Admission Uncertainty, Representative Controls & Partial Acceptance
    # ------------------------------------------------------------------
    def test_a2_long_context_admission_controls_and_partial_coverage_acceptance(self):
        assert self._synth_base and self._synth_prof and self._offline_base and self._offline_prof
        lfix = hosted_advanced_fixtures.load_hosted_long_context_fixture(verify_pin=True)
        ext_task = next(t for t in lfix["tasks"] if t["id"] == "advanced-lc-extended-integration-01")

        # 1. Operational estimate only (no authoritative count) -> ESTIMATED_INSUFFICIENT_HEADROOM (proves_provider_incapability=False!)
        p_16k = copy.deepcopy(self._synth_prof)
        p_16k["model"]["advertised_context_tokens"] = {"value": 16000, "provenance": "PROVIDER_REPORTED"}
        p_16k["pricing"]["documented_combined_context_tokens"] = 16000
        adm_est = hosted_context.assess_hosted_context_admission(p_16k, ext_task["messages"], requested_completion_allowance=4096)
        self.assertFalse(adm_est["admitted"])
        self.assertEqual(adm_est["admission_status"], "ESTIMATED_INSUFFICIENT_HEADROOM")
        self.assertFalse(adm_est["demonstrable_technical_infeasibility"])
        self.assertTrue(adm_est["estimated_insufficient_headroom"])
        self.assertFalse(adm_est["proves_provider_incapability"])
        self.assertEqual(adm_est["infeasibility_basis"], "OPERATIONAL_ESTIMATE_ONLY")

        # 2. Highly compressible input at 16k with authoritative count proving it FITS -> ADMITTED!
        adm_comp = hosted_context.assess_hosted_context_admission(
            p_16k, ext_task["messages"], requested_completion_allowance=4096, authoritative_input_tokens=9500
        )
        self.assertTrue(adm_comp["admitted"])
        self.assertEqual(adm_comp["admission_status"], "ADMITTED")
        self.assertEqual(adm_comp["authoritative_input_provenance"], "PROVIDER_AUTHORITATIVE_COUNT")

        # 3. High-density tokenization with authoritative count exceeding 16k -> BLOCKED_DEMONSTRABLE_TECHNICAL_INFEASIBILITY!
        adm_auth_blk = hosted_context.assess_hosted_context_admission(
            p_16k, ext_task["messages"], requested_completion_allowance=4096, authoritative_input_tokens=14000
        )
        self.assertFalse(adm_auth_blk["admitted"])
        self.assertEqual(adm_auth_blk["admission_status"], "BLOCKED_DEMONSTRABLE_TECHNICAL_INFEASIBILITY")
        self.assertTrue(adm_auth_blk["demonstrable_technical_infeasibility"])
        self.assertTrue(adm_auth_blk["proves_provider_incapability"])
        self.assertEqual(adm_auth_blk["infeasibility_basis"], "AUTHORITATIVE_PROVIDER_COUNT")

        # 4. Mathematically impossible context (declared_combined <= requested_completion_allowance) -> demonstrable!
        p_4k = copy.deepcopy(self._synth_prof)
        p_4k["model"]["advertised_context_tokens"] = {"value": 4096, "provenance": "PROVIDER_REPORTED"}
        p_4k["pricing"]["documented_combined_context_tokens"] = 4096
        adm_imp = hosted_context.assess_hosted_context_admission(p_4k, ext_task["messages"], requested_completion_allowance=4096)
        self.assertFalse(adm_imp["admitted"])
        self.assertEqual(adm_imp["admission_status"], "BLOCKED_DEMONSTRABLE_TECHNICAL_INFEASIBILITY")
        self.assertTrue(adm_imp["demonstrable_technical_infeasibility"])

        # 5. Near-boundary input estimate (min bytes/6 fits, typical bytes/4 exceeds headroom) -> ADMITTED_NEAR_BOUNDARY_ESTIMATE!
        p_30k = copy.deepcopy(self._synth_prof)
        p_30k["model"]["advertised_context_tokens"] = {"value": 30000, "provenance": "PROVIDER_REPORTED"}
        p_30k["pricing"]["documented_combined_context_tokens"] = 30000
        adm_nb = hosted_context.assess_hosted_context_admission(p_30k, ext_task["messages"], requested_completion_allowance=4096)
        self.assertTrue(adm_nb["admitted"])
        self.assertEqual(adm_nb["admission_status"], "ADMITTED_NEAR_BOUNDARY_ESTIMATE")
        self.assertTrue(adm_nb["near_boundary_estimate"])
        self.assertTrue(adm_nb["near_boundary_warnings"])

        # 6. Unknown context capacity -> ADMITTED_WITH_UNKNOWN_CONTEXT_CAPACITY
        p_unk = copy.deepcopy(self._synth_prof)
        p_unk["model"]["advertised_context_tokens"] = {"value": None, "provenance": "UNKNOWN"}
        p_unk["pricing"].pop("documented_combined_context_tokens", None)
        p_unk["pricing"].pop("documented_max_input_tokens", None)
        adm_unk = hosted_context.assess_hosted_context_admission(p_unk, ext_task["messages"], requested_completion_allowance=4096)
        self.assertTrue(adm_unk["admitted"])
        self.assertEqual(adm_unk["admission_status"], "ADMITTED_WITH_UNKNOWN_CONTEXT_CAPACITY")

        # 7. Runtime provider context_length_exceeded rejection -> CONTEXT_REJECTED / INVALID (never model FAIL!)
        rej_dir = self.tmp / "lc-prov-rej"
        rej_prof = _prospective_for_section(
            self._synth_prof, rej_dir, section=hosted_advanced.SECTION_LONG_CONTEXT, authorization_ref="A2-PROV-REJ"
        )
        eng_rej = MockHostedEngine(persona="mock-nipux-diffusion", long_context_mode="pass")
        eng_rej.context_reject_bytes = 100000  # Rejects only the 128 KiB task at runtime!
        cp = hosted_transport.CredentialProvider(memory_secrets={rej_prof["credentials"]["ref"]: CANARY_SECRET})
        hosted_advanced.run_hosted_advanced(
            rej_prof, section=hosted_advanced.SECTION_LONG_CONTEXT,
            source_baseline_campaign=self._synth_base, credential_provider=cp, inprocess_handler=eng_rej.handle,
        )
        rep_rej = hosted_advanced.report_hosted_advanced(rej_dir, section=hosted_advanced.SECTION_LONG_CONTEXT, finalize=True)
        self.assertEqual(rep_rej["summary"]["units"]["advanced-lc-extended-integration-01"]["outcome"], "INVALID")
        self.assertEqual(
            rep_rej["summary"]["context_observations"]["advanced-lc-extended-integration-01"]["input_integrity_classification"],
            "CONTEXT_REJECTED",
        )
        self.assertEqual(rep_rej["summary"]["totals"]["pass"], 3)
        self.assertEqual(rep_rej["summary"]["totals"]["invalid"], 1)
        self.assertEqual(rep_rej["summary"]["totals"]["fail"], 0)

        # 8. Partial coverage acceptance rules (authentic offline fixture):
        #    - PARTIAL_ESTIMATED_HEADROOM -> REFUSED for acceptance!
        #    - PARTIAL_TECHNICAL_INFEASIBLE (authoritative count) -> REFUSED without partial ack; ACCEPTED strictly as partial with ack!
        with isolated_portable_fixture_context():
            rev_base = self.tmp / "a2-base-rev.txt"
            rev_base.write_text("Owner accepts baseline.\n", encoding="utf-8")
            base_acc = hosted_publication.prepare_hosted_acceptance_receipt(
                self._offline_base, reviewed_at="2026-12-31", basis="Verified baseline.", review_source=rev_base
            )

            # 8a. Partial estimated headroom (no authoritative count) -> REFUSED by acceptance!
            p_est_base = copy.deepcopy(self._offline_prof)
            p_est_base["model"]["advertised_context_tokens"] = {"value": 16000, "provenance": "PROVIDER_REPORTED"}
            p_est_base["pricing"]["documented_combined_context_tokens"] = 16000
            camp_est = self.tmp / "a2-auth-est"
            _make_offline_recorded_section(
                self._offline_base, p_est_base, base_acc, rev_base, camp_est,
                section=hosted_advanced.SECTION_LONG_CONTEXT, authorization_ref="A2-AUTH-EST",
            )
            r_est = self.tmp / "a2-est-rev.txt"
            r_est.write_text("Owner partial review.\n", encoding="utf-8")
            with self.assertRaises(policy.CheckError) as ctx_est_acc:
                hosted_publication.prepare_hosted_advanced_acceptance_receipt(
                    camp_est, section=hosted_advanced.SECTION_LONG_CONTEXT,
                    reviewed_at="2026-12-31", basis="Partial estimated headroom.", review_source=r_est,
                )
            self.assertIn("ESTIMATED_HEADROOM_NOT_RUN", str(ctx_est_acc.exception))

            # 8b. Adversarial: relabeling ESTIMATED_HEADROOM_NOT_RUN as TECHNICAL_INFEASIBLE_NOT_RUN + resealing -> CAUGHT by replay!
            tamp_est = self.tmp / "a2-tamp-est"
            shutil.copytree(camp_est, tamp_est)
            tsdir = tamp_est / "sections" / hosted_advanced.SECTION_LONG_CONTEXT
            upath = tsdir / "units.jsonl"
            upath.write_text(upath.read_text(encoding="utf-8").replace("ESTIMATED_HEADROOM_NOT_RUN", "TECHNICAL_INFEASIBLE_NOT_RUN"), encoding="utf-8")
            _reseal_section_manifest(tsdir)
            with self.assertRaises(policy.CheckError) as ctx_tamp:
                hosted_advanced.validate_hosted_advanced(tamp_est, section=hosted_advanced.SECTION_LONG_CONTEXT)
            self.assertIn("ESTIMATED_HEADROOM_NOT_RUN", str(ctx_tamp.exception))

            # 8c. Authoritative TECHNICAL_INFEASIBLE_NOT_RUN (2/4 run, 2 demonstrably infeasible via authoritative count):
            p_ti_base = copy.deepcopy(p_est_base)
            p_ti_base["context_authoritative_counts"] = {
                "advanced-lc-retrieval-01": 9000,
                "advanced-lc-synthesis-01": 9000,
                "advanced-lc-retention-01": 14000,
                "advanced-lc-extended-integration-01": 24000,
            }
            camp_ti = self.tmp / "a2-auth-ti"
            _make_offline_recorded_section(
                self._offline_base, p_ti_base, base_acc, rev_base, camp_ti,
                section=hosted_advanced.SECTION_LONG_CONTEXT, authorization_ref="A2-AUTH-TI",
            )
            # Refused if basis/limitations hide partial status
            with self.assertRaises(policy.CheckError):
                hosted_publication.prepare_hosted_advanced_acceptance_receipt(
                    camp_ti, section=hosted_advanced.SECTION_LONG_CONTEXT,
                    reviewed_at="2026-12-31", basis="Everything passed completely.",
                    limitations=["Backend unknown."], review_source=r_est,
                )
            # Accepted strictly as PARTIAL_TECHNICAL_INFEASIBLE with full_coverage=False when explicitly acknowledged!
            ti_acc = hosted_publication.prepare_hosted_advanced_acceptance_receipt(
                camp_ti, section=hosted_advanced.SECTION_LONG_CONTEXT,
                reviewed_at="2026-12-31",
                basis="Partial coverage accepted: 2/4 bands passed, 2/4 demonstrably infeasible (not_run).",
                review_source=r_est,
            )
            sec_acc = ti_acc["accepted_sections"][hosted_advanced.SECTION_LONG_CONTEXT]
            self.assertEqual(sec_acc["coverage_status"], "PARTIAL_TECHNICAL_INFEASIBLE")
            self.assertFalse(sec_acc["full_coverage"])
            self.assertEqual(sec_acc["effective_outcomes"]["measured"], 2)
            self.assertEqual(sec_acc["effective_outcomes"]["not_run_technical"], 2)
            ti_der = hosted_publication.export_hosted_advanced_derivative(
                camp_ti, section=hosted_advanced.SECTION_LONG_CONTEXT,
                acceptance=ti_acc, review_source=r_est,
            )
            self.assertEqual(ti_der["hosted_sections"][0]["coverage_status"], "PARTIAL_TECHNICAL_INFEASIBLE")
            self.assertFalse(ti_der["hosted_sections"][0]["full_coverage"])

    # ------------------------------------------------------------------
    # Stage A3: Suite-Wide Financial & Request-Limit Enforcement + Multi-Process Racing
    # ------------------------------------------------------------------
    def test_a3_suite_wide_financial_and_request_enforcement_multiprocess_and_recovery(self):
        assert self._synth_base and self._synth_prof
        pool_dir = self.tmp / "suite-pool"
        sref = "ATT115-SUITE-AUTH-TEST"

        # 1. Initialize shared suite pool ($0.40 max, $0.035 per-req, 15 max requests, $4.90 credit, $4.50 reserve)
        pol = hosted_budget.initialize_shared_suite_pool(
            pool_dir,
            suite_authorization_ref=sref,
            suite_max_usd="0.40",
            per_request_max_usd="0.035",
            max_requests=15,
            credit_allowance_usd="4.90",
            protected_reserve_usd="4.50",
            minimum_starting_credit_usd="4.90",
            forbidden_authorization_refs=("ATT110-NIPUX-LIVE", "ATT111.1-DIAG"),
        )
        self.assertEqual(pol["suite_max_usd"], "0.4")
        self.assertEqual(pol["max_requests"], 15)

        # Refuses re-initializing existing pool with inflated limits!
        with self.assertRaises(policy.CheckError):
            hosted_budget.initialize_shared_suite_pool(
                pool_dir,
                suite_authorization_ref=sref,
                suite_max_usd="0.80",
                per_request_max_usd="0.035",
                max_requests=30,
                credit_allowance_usd="5.50",
                protected_reserve_usd="4.50",
            )

        # 2. Build 3 section profiles sharing this pool and run shared continuity probe + all 3 sections!
        def _suite_prof(dest: Path, sec: str, auth_ref: str) -> dict:
            p = _prospective_for_section(
                self._synth_prof, dest, section=sec, authorization_ref=auth_ref,
                campaign_max_usd="0.40", per_request_max_usd="0.035",
                credit_allowance_usd="4.90", protected_reserve_usd="4.50", max_requests=15,
            )
            p["authorization"]["credit_pool_path"] = str(pool_dir)
            p["authorization"]["suite_authorization_ref"] = sref
            return p

        profs = {
            hosted_advanced.SECTION_CODING: _suite_prof(self.tmp / "s-coding", hosted_advanced.SECTION_CODING, "ATT115-C"),
            hosted_advanced.SECTION_REASONING: _suite_prof(self.tmp / "s-reasoning", hosted_advanced.SECTION_REASONING, "ATT115-R"),
            hosted_advanced.SECTION_LONG_CONTEXT: _suite_prof(self.tmp / "s-long-context", hosted_advanced.SECTION_LONG_CONTEXT, "ATT115-LC"),
        }
        suite_plan = hosted_advanced.plan_hosted_advanced_suite(
            profs, source_baseline_campaign=self._synth_base, include_shared_continuity_probe=True
        )
        self.assertIsNotNone(suite_plan["shared_suite_pool"])
        self.assertTrue(suite_plan["shared_suite_pool"]["guaranteed_nominal_suite_coverage"])
        self.assertEqual(suite_plan["shared_suite_pool"]["pool_max_requests"], 15)

        cp = hosted_transport.CredentialProvider(memory_secrets={self._synth_prof["credentials"]["ref"]: CANARY_SECRET})
        eng = MockHostedEngine(persona="mock-nipux-diffusion")

        # Shared continuity probe consumes 1 slot from the SAME suite pool!
        probe_res = hosted_advanced.run_hosted_continuity_probe(
            profs[hosted_advanced.SECTION_CODING],
            source_baseline_campaign=self._synth_base,
            probe_dir=self.tmp / "s-probe",
            credential_provider=cp,
            inprocess_handler=eng.handle,
        )
        self.assertTrue(probe_res["ok"])
        pst1 = hosted_budget.reconstruct_credit_pool(pool_dir / "pool-ledger.jsonl", profs[hosted_advanced.SECTION_CODING]["authorization"])
        self.assertEqual(pst1["pool_request_count"], 1)

        # Run all 3 sections sequentially on the SAME pool (3 coding + 4 reasoning + 4 long-context = 11 -> total 12!)
        for sec in hosted_advanced.HOSTED_ADVANCED_SECTION_ORDER:
            res = hosted_advanced.run_hosted_advanced(
                profs[sec], section=sec, source_baseline_campaign=self._synth_base,
                credential_provider=cp, inprocess_handler=eng.handle,
            )
            self.assertEqual(res["state"], "COMPLETED")
        pst_all = hosted_budget.reconstruct_credit_pool(pool_dir / "pool-ledger.jsonl", profs[hosted_advanced.SECTION_CODING]["authorization"])
        self.assertEqual(pst_all["pool_request_count"], 12)
        self.assertEqual(pst_all["pool_remaining_requests"], 3)
        self.assertLessEqual(Decimal(pst_all["pool_committed_usd"]), Decimal("0.40"))

        # 3. Rogue continuation with newly invented authorization_ref (wrong suite_authorization_ref) -> REJECTED!
        rogue_p = _suite_prof(self.tmp / "s-rogue", hosted_advanced.SECTION_CODING, "BRAND-NEW-UNAUTH")
        rogue_p["authorization"]["suite_authorization_ref"] = "MANUFACTURED-SUITE-REF"
        rogue_led = hosted_budget.ExpenditureLedger(self.tmp / "s-rogue" / "budget", rogue_p)
        with self.assertRaises(policy.CheckError) as ctx_rogue:
            rogue_led.reserve("r-1", unit_id="u1", exchange_kind="test", request_body={"messages": []}, max_completion_tokens=64)
        self.assertIn("suite_authorization_ref", str(ctx_rogue.exception))

        # 4. Forbidden historical authorization_ref (ATT110-NIPUX-LIVE) -> REJECTED!
        forb_p = _suite_prof(self.tmp / "s-forb", hosted_advanced.SECTION_CODING, "ATT110-NIPUX-LIVE")
        forb_led = hosted_budget.ExpenditureLedger(self.tmp / "s-forb" / "budget", forb_p)
        with self.assertRaises(policy.CheckError) as ctx_forb:
            forb_led.reserve("f-1", unit_id="u1", exchange_kind="test", request_body={"messages": []}, max_completion_tokens=64)
        self.assertIn("forbidden", str(ctx_forb.exception))

        # 5. Tampering / rolling back pool-policy.json after pool_init -> CAUGHT!
        pol_path = pool_dir / "pool-policy.json"
        orig_pol_bytes = pol_path.read_bytes()
        tampered_pol = json.loads(orig_pol_bytes.decode("utf-8"))
        tampered_pol["suite_max_usd"] = "9.99"
        tampered_pol["max_requests"] = 999
        pol_path.write_text(json.dumps(tampered_pol), encoding="utf-8")
        with self.assertRaises(policy.CheckError) as ctx_ptamp:
            hosted_budget.reconstruct_credit_pool(pool_dir / "pool-ledger.jsonl", profs[hosted_advanced.SECTION_CODING]["authorization"])
        self.assertIn("pool_init", str(ctx_ptamp.exception))
        pol_path.write_bytes(orig_pol_bytes)

        # 6. Cross-section UNRESOLVED exposure + external balance reduction + reconciliation!
        pool_u = self.tmp / "pool-unres"
        hosted_budget.initialize_shared_suite_pool(
            pool_u, suite_authorization_ref="S-UNRES", suite_max_usd="0.06",
            per_request_max_usd="0.035", max_requests=4,
            credit_allowance_usd="4.90", protected_reserve_usd="4.50",
        )
        p_a = _prospective_for_section(
            self._synth_prof, self.tmp / "u-a", section=hosted_advanced.SECTION_CODING, authorization_ref="U-A",
            campaign_max_usd="0.06", per_request_max_usd="0.035", credit_allowance_usd="4.90", protected_reserve_usd="4.50", max_requests=4,
        )
        p_a["authorization"]["credit_pool_path"] = str(pool_u)
        p_a["authorization"]["suite_authorization_ref"] = "S-UNRES"
        p_a["authorization"]["use_contractual_reservation"] = True
        p_b = _prospective_for_section(
            self._synth_prof, self.tmp / "u-b", section=hosted_advanced.SECTION_REASONING, authorization_ref="U-B",
            campaign_max_usd="0.06", per_request_max_usd="0.035", credit_allowance_usd="4.90", protected_reserve_usd="4.50", max_requests=4,
        )
        p_b["authorization"]["credit_pool_path"] = str(pool_u)
        p_b["authorization"]["suite_authorization_ref"] = "S-UNRES"
        p_b["authorization"]["use_contractual_reservation"] = True
        led_a = hosted_budget.ExpenditureLedger(self.tmp / "u-a" / "budget", p_a)
        led_b = hosted_budget.ExpenditureLedger(self.tmp / "u-b" / "budget", p_b)
        # Section A reserves $0.0311296 and goes UNRESOLVED -> remaining pool = $0.0288704 (< $0.0311296 coding, > $0.0278528 reasoning)
        led_a.reserve("ua-1", unit_id="u1", exchange_kind="advanced_coding", request_body={"messages": []}, max_completion_tokens=12288)
        led_a.mark_dispatched("ua-1")
        led_a.mark_unresolved("ua-1", reason="timeout")
        # Section B attempting a $0.0311296 reserve FAILS CLOSED because Section A's unresolved reserve is locked!
        with self.assertRaises(policy.CheckError) as ctx_unres:
            led_b.reserve("ub-big", unit_id="u2", exchange_kind="advanced_coding", request_body={"messages": []}, max_completion_tokens=12288)
        self.assertIn("pool_limit_exceeded", str(ctx_unres.exception))
        # Reconcile Section A as $0.001 -> unlocks remaining pool cleanly!
        led_a.reconcile_unresolved("ua-1", provider_confirmed_usd="0.001", reconciled_by="owner", note="verified invoice")
        # External balance reduction to $4.52 leaves only $0.02 above $4.50 protected reserve -> blocks $0.0278528!
        led_a.record_external_balance_observation("4.52", observed_by="owner", note="portal check")
        with self.assertRaises(policy.CheckError) as ctx_ext:
            led_b.reserve("ub-after-ext", unit_id="u2", exchange_kind="advanced_reasoning", request_body={"messages": []}, max_completion_tokens=4096)
        self.assertIn("pool_limit_exceeded", str(ctx_ext.exception))

        # 7. Real OS Multi-Process Racing near BOTH shared monetary cap AND shared request cap!
        race_pool = self.tmp / "race-pool"
        hosted_budget.initialize_shared_suite_pool(
            race_pool,
            suite_authorization_ref="RACE-SUITE",
            suite_max_usd="0.10",        # Fits at most 3 x $0.0311296 = $0.0933888 (4th exceeds $0.10!)
            per_request_max_usd="0.035",
            max_requests=3,              # Also enforces max_requests=3 across 6 racing OS workers!
            credit_allowance_usd="4.90",
            protected_reserve_usd="4.50",
        )
        worker_script = self.tmp / "race_worker.py"
        worker_script.write_text(
            "import json, sys\n"
            "from pathlib import Path\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from welp_next import hosted_budget, policy\n"
            "prof = json.loads(Path(sys.argv[2]).read_text())\n"
            "wid = sys.argv[3]\n"
            "led = hosted_budget.ExpenditureLedger(Path(prof['campaign_root']) / 'budget', prof)\n"
            "ok = 0\n"
            "for i in range(2):\n"
            "    try:\n"
            "        led.reserve(f'{wid}-{i}', unit_id=f'u-{i}', exchange_kind='race', request_body={'messages': []}, max_completion_tokens=12288)\n"
            "        ok += 1\n"
            "    except policy.CheckError:\n"
            "        pass\n"
            "print(ok)\n",
            encoding="utf-8",
        )
        procs = []
        for idx in range(6):
            wp = _prospective_for_section(
                self._synth_prof, self.tmp / f"race-w{idx}", section=hosted_advanced.SECTION_CODING,
                authorization_ref=f"RACE-W{idx}", campaign_max_usd="0.10", per_request_max_usd="0.035",
                credit_allowance_usd="4.90", protected_reserve_usd="4.50", max_requests=3,
            )
            wp["authorization"]["credit_pool_path"] = str(race_pool)
            wp["authorization"]["suite_authorization_ref"] = "RACE-SUITE"
            wp["authorization"]["use_contractual_reservation"] = True
            wpp = self.tmp / f"race-prof-{idx}.json"
            store.put_json(wpp, wp)
            procs.append(subprocess.Popen(
                [sys.executable, "-B", str(worker_script), str(self.repo_root), str(wpp), f"w{idx}"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            ))
        total_ok = 0
        for proc in procs:
            out, err = proc.communicate(timeout=30)
            self.assertEqual(proc.returncode, 0, err)
            total_ok += int(out.strip())
        # Strictly <= 3 across 6 concurrent OS processes (12 total attempts)!
        self.assertEqual(total_ok, 3)
        rpst = hosted_budget.reconstruct_credit_pool(race_pool / "pool-ledger.jsonl", wp["authorization"])
        self.assertEqual(rpst["pool_request_count"], 3)
        self.assertEqual(rpst["pool_remaining_requests"], 0)
        self.assertLessEqual(Decimal(rpst["pool_committed_usd"]), Decimal("0.10"))

    # ------------------------------------------------------------------
    # Stage A5: Hosted Tool Use (NOT_ELIGIBLE) vs Hosted Agentic (DEFERRED) Reconciliation
    # ------------------------------------------------------------------
    def test_a5_tool_use_not_eligible_and_agentic_deferred_reconciliation(self):
        hfix = hosted_policy.load_hosted_fixture(verify_pin=True)
        # All 58 capabilities pass, tool_result_association = INCONCLUSIVE (as in ATT110)
        scores = {
            t["id"]: {**policy.derive_outcome("VALID", "COMPLETE", "SCORED_PASS", "NONE")}
            for t in hfix["tasks"] if t["category"] != "performance"
        }
        caps_inc = {"tool_result_association": {"state": "INCONCLUSIVE", "provenance": "MEASURED"}}
        adv_inc = hosted_policy.hosted_advancement_eligibility(scores, caps_inc, hfix)
        self.assertEqual(adv_inc["decisions"]["coding"]["decision"], "ADVANCE_ELIGIBLE")
        self.assertEqual(adv_inc["decisions"]["reasoning"]["decision"], "ADVANCE_ELIGIBLE")
        self.assertEqual(adv_inc["decisions"]["long-context"]["decision"], "ADVANCE_ELIGIBLE")
        self.assertEqual(adv_inc["decisions"]["tool-use"]["decision"], "NOT_ELIGIBLE")
        self.assertEqual(adv_inc["decisions"]["agentic"]["decision"], "DEFERRED")

        # Separate UNSUPPORTED capability state still yields NOT_APPLICABLE on tool-use and DEFERRED on agentic
        caps_uns = {"tool_result_association": {"state": "UNSUPPORTED", "provenance": "MEASURED"}}
        adv_uns = hosted_policy.hosted_advancement_eligibility(scores, caps_uns, hfix)
        self.assertEqual(adv_uns["decisions"]["tool-use"]["decision"], "NOT_APPLICABLE")
        self.assertEqual(adv_uns["decisions"]["agentic"]["decision"], "DEFERRED")

        # When internal ATT110 campaign is present, verify its sealed summary preserves INCONCLUSIVE -> NOT_ELIGIBLE & DEFERRED!
        att110 = _resolve_internal_att110_root()
        if att110 is not None:
            s = store.read_json(att110 / "sections" / "hosted-baseline" / "summary.json")
            decs = s["advancement_eligibility"]["decisions"]
            self.assertEqual(decs["tool-use"]["decision"], "NOT_ELIGIBLE")
            self.assertIn("INCONCLUSIVE", decs["tool-use"]["reason"])
            self.assertEqual(decs["agentic"]["decision"], "DEFERRED")


if __name__ == "__main__":
    unittest.main()
