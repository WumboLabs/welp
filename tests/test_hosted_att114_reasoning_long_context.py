"""Comprehensive CPU-only verification for ATT114:
- Stage A1-A3 integration boundaries (credential vs transport, mandatory acceptance-grade
  replay assurance across all 3 Hosted Advanced sections, explicit combined publication
  authorization integrity).
- Stage B-C: hosted-reasoning-advanced/1 (3 parent tasks, 4 nominal dispatches, multi-turn
  crash recovery, no CoT scoring, no bwrap dependency, blinded 15-case v2 review support).
- Stage D: hosted-long-context-advanced/1 (3 parent bands + deterministic 128 KiB band,
  partial TECHNICAL_INFEASIBLE_NOT_RUN coverage, adversarial corpus tampering, no bwrap).
- Stage H-J: complete 4-section Hosted lifecycle across two mock providers, consolidated
  suite planning, 4-section combined acceptance/disclosure/export/verification, and real
  subprocess CLI workflow.
- Stage M: offline ATT110 Nipux Blitz-1 3-section earned advancement & exact ATT115
  contractual financial arithmetic (cleanly skipped on portable checkouts).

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
import tempfile
import unittest
from unittest import mock

from hosted_mock import (
    CANARY_SECRET,
    MockHostedEngine,
    build_blinded_review_package_v2,
    build_mock_profile,
    build_portable_offline_hosted_baseline,
    build_synthetic_hosted_baseline,
    isolated_portable_fixture_context,
)
from test_hosted_att113_1_integrity import (
    _prospective_from,
    _reseal_section_manifest,
)
from welp_next import (
    hosted_advanced,
    hosted_advanced_fixtures,
    hosted_budget,
    hosted_policy,
    hosted_publication,
    hosted_qualify,
    hosted_runner,
    hosted_transport,
    policy,
    review,
    sandbox,
    store,
)


def _run_cli(argv: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        ["python3", "-B", "-m", "welp_next", *argv],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
    )


def _prospective_for_section(
    base_prof: dict,
    dest: Path,
    *,
    section: str,
    authorization_ref: str,
    advertised_context_tokens: int | None = None,
    documented_combined: int | None = None,
    campaign_max_usd: str = "1.50",
    per_request_max_usd: str = "0.50",
    credit_allowance_usd: str = "4.00",
    protected_reserve_usd: str = "0.50",
    max_requests: int = 20,
) -> dict:
    p = _prospective_from(
        base_prof,
        dest,
        authorization_ref=authorization_ref,
        campaign_max_usd=campaign_max_usd,
        per_request_max_usd=per_request_max_usd,
        credit_allowance_usd=credit_allowance_usd,
        protected_reserve_usd=protected_reserve_usd,
        max_requests=max_requests,
    )
    sec_slug = section.replace("hosted-advanced-", "")
    p["campaign_id"] = dest.name
    p["profile_id"] = f"{dest.name}-{sec_slug}-p"
    if advertised_context_tokens is not None:
        p["model"]["advertised_context_tokens"] = {
            "value": int(advertised_context_tokens),
            "provenance": "PROVIDER_REPORTED",
        }
    if documented_combined is not None:
        p["pricing"]["documented_combined_context_tokens"] = int(documented_combined)
        p["pricing"].pop("documented_max_input_tokens", None)
    return p


def _make_offline_recorded_section(
    base_camp: Path,
    base_prof: dict,
    base_acc: dict,
    base_rev: Path,
    dest: Path,
    *,
    section: str,
    authorization_ref: str,
    coding_mode: str = "pass",
    reasoning_mode: str = "pass",
    long_context_mode: str = "pass",
    exposed_revision: str | None = "rev-offline-2026-12-30",
    finalize: bool = True,
) -> tuple[Path, dict]:
    """Build an offline recorded HOSTED_API Advanced section under isolated_portable_fixture_context."""
    prof = _prospective_for_section(base_prof, dest, section=section, authorization_ref=authorization_ref)
    eng = MockHostedEngine(
        persona="mock-nipux-diffusion",
        coding_mode=coding_mode,
        reasoning_mode=reasoning_mode,
        long_context_mode=long_context_mode,
        exposed_revision=exposed_revision,
    )
    orig_consume = hosted_transport.HostedTransport._consume_http

    def _offline_consume(self_t, url, req_headers, body_bytes, *, timeout_seconds, secret, stream, started_utc, t0):
        resp = eng.handle(url, req_headers, body_bytes, timeout_seconds)
        rec = self_t._consume_inprocess(
            resp, secret=secret, stream=stream, started_utc=started_utc, t0=t0,
            request_sha256=policy.digest(json.loads(body_bytes.decode("utf-8"))),
        )
        rec["transport_mode"] = "https_network"
        rec["synthetic_transport"] = False
        return rec

    hosted_transport.HostedTransport._consume_http = _offline_consume  # type: ignore[method-assign]
    try:
        cp = hosted_transport.CredentialProvider(env={"WELP_PORTABLE_FIXTURE_API_KEY": CANARY_SECRET})
        res = hosted_advanced.run_hosted_advanced(
            prof,
            section=section,
            source_baseline_campaign=base_camp,
            source_acceptance=base_acc,
            source_review_source=base_rev,
            credential_provider=cp,
        )
    finally:
        hosted_transport.HostedTransport._consume_http = orig_consume  # type: ignore[method-assign]
    assert res["state"] in ("COMPLETED", "COMPLETED_PARTIAL"), res
    if finalize:
        hosted_advanced.report_hosted_advanced(dest, section=section, finalize=True)
    return dest, prof


def _build_calibrated_v2_review_package(transport_path: Path, dispositions: dict[str, str]) -> dict:
    """Build a valid 15/15 calibrated qualitative-qualification-v2.json review package."""
    tdoc = store.read_json(transport_path)
    qdoc = store.read_json(review.QUALIFICATION_V2)
    q_cases = qdoc["cases"]
    responses = [
        {"case_id": c["case_id"], "disposition": c["expected_disposition"]}
        for c in q_cases
    ]
    ctx_defs = tdoc.get(review.DEFINITIONS_KEY) or {}
    task_defs = tdoc.get(review.TASK_REVIEW_DEFINITIONS_KEY) or {}
    entries = []
    for pkt in tdoc["packets"]:
        rid = pkt["review_id"]
        entry = {
            "review_id": rid,
            "packet_sha256": pkt["packet_sha256"],
            "disposition": dispositions.get(rid, "PASS"),
            "rationale": "Verified strictly against supplied evidence.",
            "evidence": [pkt["visible_answer"][:80] or "(empty)"],
        }
        if rid in ctx_defs:
            entry[review.DEFINITIONS_DIGEST_KEY] = ctx_defs[rid][review.DEFINITIONS_DIGEST_KEY]
        if rid in task_defs:
            entry[review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY] = task_defs[rid][review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY]
        entries.append(entry)
    return {
        "schema_version": 1,
        "reviewer": {
            "id": "blinded-cal-reviewer-v2",
            "qualification": {
                "fixture_id": qdoc["fixture_id"],
                "version": qdoc["version"],
                "fixture_sha256": policy.file_sha(review.QUALIFICATION_V2),
                "responses": responses,
            },
        },
        "reviews": entries,
    }


def _make_combined_disclosure_bundle(
    work_dir: Path,
    baseline_campaign: Path,
    *,
    include_baseline: bool,
    baseline_acceptance: dict | None,
    baseline_review_source: Path | None,
    advanced_sections: list[dict],
    include_pricing: bool = True,
) -> dict:
    work_dir.mkdir(parents=True, exist_ok=True)
    rr = {
        "status": "CLEARED",
        "reviewed_at": "2026-12-30",
        "provider_terms_url": "https://provider.example.net/terms",
        "provider_terms_effective_date": "2026-01-01",
        "benchmarking_permitted": True,
        "naming_attribution_permitted": True,
        "pricing_disclosure_permitted": include_pricing,
        "required_attributions": [],
        "restrictions": [],
    }
    rr_path = work_dir / "rights-record.json"
    store.put_json(rr_path, rr)
    hold = {
        "hold_class": "QUALIFICATION_PRIVATE_HOLD",
        "reason": "Initial private qualification hold.",
        "resolution_basis": "Owner approved combined multi-section derivative after review.",
    }
    prep = hosted_publication.prepare_hosted_combined_disclosure_preview(
        baseline_campaign,
        include_baseline=include_baseline,
        baseline_acceptance=baseline_acceptance,
        baseline_review_source=baseline_review_source,
        advanced_sections=advanced_sections,
        rights_record=rr_path,
        rights_review=rr,
        original_hold=hold,
        authorized_at="2026-12-30",
        authorization_basis="Owner authorizes exact combined multi-section publication.",
        preview_out=work_dir / "combined-preview.json",
        draft_out=work_dir / "combined-draft.json",
    )
    draft = copy.deepcopy(prep["disclosure_draft"])
    auth_src = work_dir / "combined-auth-source.json"
    store.put_json(auth_src, {
        "decision": "DISCLOSURE_AUTHORIZED",
        "authorization_mode": "COMBINED_MULTI_SECTION",
        "campaign_id": draft["campaign_id"],
        "included_sections": draft["included_sections"],
        "authorized_sections": draft["authorized_sections"],
        "section_acceptance_sha256s": draft["section_acceptance_sha256s"],
        "acceptance_receipt_sha256": draft["acceptance_receipt_sha256"],
        "proposed_derivative_sha256": draft["proposed_derivative_sha256"],
    })
    draft["authorization_source_sha256"] = policy.file_sha(auth_src)
    disc_path = work_dir / "combined-disclosure.json"
    store.put_json(disc_path, draft)
    return {
        "prep": prep,
        "disclosure": draft,
        "disclosure_path": disc_path,
        "auth_src": auth_src,
        "rights_record": rr_path,
        "rights_review": rr,
        "original_hold": hold,
    }


class HostedATT114PortableTests(unittest.TestCase):
    """Portable CPU-only ATT114 test suite across Stages A1-A3, B-D, H-J."""

    _cls_tmp: Path | None = None
    _synth_base_a: Path | None = None
    _synth_prof_a: dict | None = None
    _synth_base_b: Path | None = None
    _synth_prof_b: dict | None = None
    _offline_base: Path | None = None
    _offline_prof: dict | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._cls_tmp = Path(tempfile.mkdtemp(prefix="welp-att114-cls-"))

        # Provider A: mock-nipux-diffusion (opaque revision -> OBSERVED_INTERFACE_CONTINUITY)
        cls._synth_base_a, cls._synth_prof_a = build_synthetic_hosted_baseline(
            cls._cls_tmp / "synth-a-base",
            persona="mock-nipux-diffusion",
            exposed_revision=None,
            authorization_ref="SYNTH-A-BASE-01",
        )

        # Provider B: mock-acme-cached (immutable revision -> VERIFIED_REVISION_CONTINUITY)
        cls._synth_base_b, cls._synth_prof_b = build_synthetic_hosted_baseline(
            cls._cls_tmp / "synth-b-base",
            persona="mock-acme-cached",
            exposed_revision="rev-2026.12.29-a",
            authorization_ref="SYNTH-B-BASE-01",
        )

        # Offline recorded HOSTED_API baseline (for authentic acceptance & combined publication tests)
        cls._offline_base, cls._offline_prof = build_portable_offline_hosted_baseline(cls._cls_tmp / "offline-base")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._cls_tmp is not None:
            shutil.rmtree(cls._cls_tmp, ignore_errors=True)

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="welp-att114-"))
        self.repo_root = Path(__file__).resolve().parents[1]

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ------------------------------------------------------------------
    # Stage B & C: Fixture Freezing, Multi-Turn Crash, CoT Exclusion, Review
    # ------------------------------------------------------------------
    def test_stage_c_reasoning_fixture_multiturn_crash_cot_adversarial_and_review(self):
        assert self._synth_base_a and self._synth_prof_a

        # 1. Verify pinned hosted-reasoning-advanced/1 fixture properties
        rfix = hosted_advanced.load_hosted_reasoning_fixture(verify_pin=True)
        self.assertEqual(policy.digest(rfix), hosted_advanced.HOSTED_REASONING_V1_FIXTURE_SHA256)
        self.assertEqual(rfix["methodology"], "hosted-reasoning-advanced/1")
        self.assertEqual(rfix["totals"]["tasks"], 3)
        self.assertEqual(rfix["totals"]["response_samples"], 3)
        self.assertEqual(rfix["totals"]["nominal_dispatches"], 4)
        self.assertEqual(rfix["totals"]["conditional_followup_dispatches"], 1)

        # 2. Plan & run hosted-advanced-reasoning WITHOUT bwrap (must never require bwrap!)
        dest = self.tmp / "reas-pass"
        prof = _prospective_for_section(self._synth_prof_a, dest, section=hosted_advanced.SECTION_REASONING, authorization_ref="ATT114-R-01")
        eng = MockHostedEngine(persona="mock-nipux-diffusion", reasoning_mode="pass", emit_reasoning=True)
        cp = hosted_transport.CredentialProvider(memory_secrets={prof["credentials"]["ref"]: CANARY_SECRET})
        with mock.patch.object(sandbox, "bwrap_usable", return_value=(False, "bwrap disabled")):
            plan = hosted_advanced.plan_hosted_advanced(prof, section=hosted_advanced.SECTION_REASONING, source_baseline_campaign=self._synth_base_a)
            self.assertEqual(plan["nominal_dispatches"], 4)
            self.assertFalse(plan["requires_sandbox"])
            self.assertEqual(plan["required_replay_assurance"], "INDEPENDENT_DETERMINISTIC_SCORER_EXECUTED")

            # Inject crash strictly between Turn 1 settle and Turn 2 dispatch of advanced-revision-01!
            crashed = hosted_advanced.run_hosted_advanced(
                prof,
                section=hosted_advanced.SECTION_REASONING,
                source_baseline_campaign=self._synth_base_a,
                credential_provider=cp,
                inprocess_handler=eng.handle,
                inject_crash_stage="after_turn1_before_turn2:advanced-revision-01",
            )
            self.assertEqual(crashed["state"], "INTERRUPTED")
            self.assertEqual(len(eng.requests), 3)  # 2 single-turn tasks + Turn 1 of revision

            # Resume MUST execute ONLY Turn 2 (total dispatches = 4, zero duplicate Turn 1!)
            resumed = hosted_advanced.resume_hosted_advanced(
                dest,
                section=hosted_advanced.SECTION_REASONING,
                source_baseline_campaign=self._synth_base_a,
                credential_provider=cp,
                inprocess_handler=eng.handle,
            )
            self.assertEqual(resumed["state"], "COMPLETED")
            self.assertEqual(len(eng.requests), 4)

            rep = hosted_advanced.report_hosted_advanced(dest, section=hosted_advanced.SECTION_REASONING, finalize=True)
            self.assertEqual(rep["summary"]["totals"]["pass"], 3)
            self.assertEqual(rep["summary"]["totals"]["fail"], 0)
            self.assertEqual(rep["summary"]["token_usage"]["metered_exchanges"], 4)

            val = hosted_advanced.validate_hosted_advanced(
                dest, section=hosted_advanced.SECTION_REASONING, source_baseline_campaign=self._synth_base_a
            )
            self.assertTrue(val["verified"])
            self.assertTrue(val["acceptance_grade_replay"])
            self.assertEqual(val["replay_assurance"], "INDEPENDENT_DETERMINISTIC_SCORER_EXECUTED")
            self.assertTrue(val["unit_oracle_verifications"]["advanced-revision-01"]["multi_turn_verified"])

        # 3. Diagnostic execute_oracle=False -> MANIFEST_AND_STORED_SCORER_ONLY, acceptance_grade_replay=False, rejected by gate!
        diag = hosted_advanced.validate_hosted_advanced(dest, section=hosted_advanced.SECTION_REASONING, execute_oracle=False)
        self.assertEqual(diag["replay_assurance"], "MANIFEST_AND_STORED_SCORER_ONLY")
        self.assertFalse(diag["acceptance_grade_replay"])
        with self.assertRaises(policy.CheckError):
            hosted_advanced.require_acceptance_grade_replay(diag, hosted_advanced.SECTION_REASONING)

        # 4. Adversarial multi-turn threading tampering (alter Turn 2 assistant message + reseal manifest) -> CAUGHT!
        tampered = self.tmp / "reas-tampered-mt"
        shutil.copytree(dest, tampered)
        sdir = tampered / "sections" / hosted_advanced.SECTION_REASONING
        edir = sdir / "evidence" / "advanced-revision-01" / "0001"
        t2_req = store.read_json(edir / "turn-02-request.json")
        t2_req["messages"][1]["content"] = "FORGED_TURN1_ASSISTANT_REPLY"
        (edir / "turn-02-request.json").unlink()
        store.put_json(edir / "turn-02-request.json", t2_req)
        (edir / "request.json").unlink()
        store.put_json(edir / "request.json", t2_req)
        _reseal_section_manifest(sdir)
        with self.assertRaises(policy.CheckError) as ctx_mt:
            hosted_advanced.validate_hosted_advanced(tampered, section=hosted_advanced.SECTION_REASONING)
        self.assertIn("threading", str(ctx_mt.exception))

        # 5. Fault modes: CoT-only correct answer fails; stale Turn 1 fails; budget-limited vs provider-truncated distinct!
        for mode, uid, exp_outcome, exp_reason in (
            ("cot_only_wrong_visible", "advanced-constraints-01", "FAIL", None),
            ("stale_turn1", "advanced-revision-01", "FAIL", None),
            ("budget_limited", "advanced-constraints-01", "NOT_EVALUABLE", "BUDGET_LIMITED"),
            ("provider_truncated", "advanced-constraints-01", "INVALID", "PROVIDER_TRUNCATION_CONFIRMED"),
        ):
            with self.subTest(reasoning_mode=mode):
                d = self.tmp / f"reas-mode-{mode.replace('_', '-')}"
                p = _prospective_for_section(self._synth_prof_a, d, section=hosted_advanced.SECTION_REASONING, authorization_ref=f"R-MODE-{mode}")
                e = MockHostedEngine(persona="mock-nipux-diffusion", reasoning_mode=mode, emit_reasoning=True)
                hosted_advanced.run_hosted_advanced(
                    p, section=hosted_advanced.SECTION_REASONING, source_baseline_campaign=self._synth_base_a,
                    credential_provider=cp, inprocess_handler=e.handle,
                )
                r = hosted_advanced.report_hosted_advanced(d, section=hosted_advanced.SECTION_REASONING, finalize=True)
                self.assertEqual(r["summary"]["units"][uid]["outcome"], exp_outcome)
                self.assertEqual(r["summary"]["units"][uid]["reason"], exp_reason)
                v = hosted_advanced.validate_hosted_advanced(d, section=hosted_advanced.SECTION_REASONING)
                self.assertTrue(v["verified"])

        # 6. Blinded 15-case v2 qualitative review path on Hosted Advanced (simulated RUBRIC_INDETERMINATE unit)
        rev_camp = self.tmp / "reas-review"
        shutil.copytree(dest, rev_camp)
        rsdir = rev_camp / "sections" / hosted_advanced.SECTION_REASONING
        (rsdir / "manifest.json").unlink()
        # Mark one unit as review_required (simulating a rubric/indeterminate outcome)
        u_edir = rsdir / "evidence" / "advanced-constraints-01" / "0001"
        sc = store.read_json(u_edir / "score.json")
        sc.update(policy.derive_outcome("VALID", "COMPLETE", "NOT_SCOREABLE", "NONE"))
        sc["reason"] = "RUBRIC_INDETERMINATE"
        sc["record"] = {"review_required": True, "mechanical_pass": True}
        (u_edir / "score.json").unlink()
        store.put_json(u_edir / "score.json", sc)

        t_out = self.tmp / "adv-review-transport.json"
        exp_rev = hosted_advanced.export_hosted_advanced_reviews(rev_camp, t_out, section=hosted_advanced.SECTION_REASONING)
        self.assertEqual(exp_rev["pending_count"], 1)
        t_text = t_out.read_text(encoding="utf-8")
        # Strictly blinded: zero provider/model/campaign/section leaks!
        for forbidden in ("mock-nipux-diffusion", "blitz-1", "synth-a-base", "hosted-advanced-reasoning", "advanced-constraints-01"):
            self.assertNotIn(forbidden, t_text)

        # Reject v1/uncalibrated reviewer package
        bad_pkg = build_blinded_review_package_v2(t_out)
        bad_pkg["reviewer"]["qualification"]["fixture_sha256"] = policy.file_sha(review.QUALIFICATION)
        bad_pkg_path = self.tmp / "bad-v1-review.json"
        store.put_json(bad_pkg_path, bad_pkg)
        with self.assertRaises(policy.CheckError):
            hosted_advanced.report_hosted_advanced(rev_camp, section=hosted_advanced.SECTION_REASONING, reviews=bad_pkg_path, finalize=False)

        # Accept calibrated 15/15 v2 reviewer package and finalize
        good_pkg = build_blinded_review_package_v2(t_out)
        good_pkg_path = self.tmp / "good-v2-review.json"
        store.put_json(good_pkg_path, good_pkg)
        rep_rev = hosted_advanced.report_hosted_advanced(
            rev_camp, section=hosted_advanced.SECTION_REASONING, reviews=good_pkg_path, finalize=True
        )
        self.assertEqual(rep_rev["summary"]["units"]["advanced-constraints-01"]["outcome"], "PASS")
        self.assertEqual(rep_rev["summary"]["units"]["advanced-constraints-01"]["reason"], "REVIEWED_PASS")
        self.assertTrue(rep_rev["summary"]["review_bindings"]["review_complete"])
        self.assertEqual(rep_rev["summary"]["review_bindings"]["calibration_fixture_sha256"], policy.file_sha(review.QUALIFICATION_V2))

    # ------------------------------------------------------------------
    # Stage D: Long Context 48/48/72/128 KiB, Partial Technical Infeasibility, Corpus Tampering
    # ------------------------------------------------------------------
    def test_stage_d_long_context_corpus_partial_infeasibility_faults_and_adversarial_replay(self):
        assert self._synth_base_a and self._synth_prof_a

        # 1. Verify pinned hosted-long-context-advanced/1 fixture properties
        lfix = hosted_advanced.load_hosted_long_context_fixture(verify_pin=True)
        self.assertEqual(policy.digest(lfix), hosted_advanced.HOSTED_LONG_CONTEXT_V1_FIXTURE_SHA256)
        self.assertEqual(lfix["methodology"], "hosted-long-context-advanced/1")
        self.assertEqual(lfix["totals"]["tasks"], 4)
        self.assertEqual(lfix["totals"]["nominal_dispatches"], 4)
        ext = [t for t in lfix["tasks"] if t["id"] == hosted_advanced_fixtures.EXTENDED_LC_TASK_ID][0]
        cm = ext["hosted_corpus_metadata"]
        self.assertGreaterEqual(cm["occupancy_pct"], 97.0)
        self.assertLessEqual(cm["occupancy_pct"], 100.0)
        self.assertLessEqual(cm["max_placement_error_pp"], 0.50)
        self.assertIsNone(cm["native_token_evidence"])
        self.assertEqual(cm["usable_context_ceiling"], "UNKNOWN")

        # 2. Full 4/4 PASS execution & offline replay WITHOUT bwrap!
        dest = self.tmp / "lc-pass"
        prof = _prospective_for_section(self._synth_prof_a, dest, section=hosted_advanced.SECTION_LONG_CONTEXT, authorization_ref="ATT114-LC-01")
        eng = MockHostedEngine(persona="mock-nipux-diffusion", long_context_mode="pass")
        cp = hosted_transport.CredentialProvider(memory_secrets={prof["credentials"]["ref"]: CANARY_SECRET})
        with mock.patch.object(sandbox, "bwrap_usable", return_value=(False, "bwrap disabled")):
            plan = hosted_advanced.plan_hosted_advanced(prof, section=hosted_advanced.SECTION_LONG_CONTEXT, source_baseline_campaign=self._synth_base_a)
            self.assertEqual(plan["admitted_count"], 4)
            self.assertEqual(plan["nominal_dispatches"], 4)
            self.assertFalse(plan["partial_technical_infeasibility"])
            res = hosted_advanced.run_hosted_advanced(
                prof, section=hosted_advanced.SECTION_LONG_CONTEXT, source_baseline_campaign=self._synth_base_a,
                credential_provider=cp, inprocess_handler=eng.handle,
            )
            self.assertEqual(res["state"], "COMPLETED")
            rep = hosted_advanced.report_hosted_advanced(dest, section=hosted_advanced.SECTION_LONG_CONTEXT, finalize=True)
            self.assertEqual(rep["summary"]["coverage_status"], "COMPLETE")
            self.assertEqual(rep["summary"]["totals"]["pass"], 4)
            self.assertEqual(rep["summary"]["totals"]["not_run_technical"], 0)
            val = hosted_advanced.validate_hosted_advanced(
                dest, section=hosted_advanced.SECTION_LONG_CONTEXT, source_baseline_campaign=self._synth_base_a
            )
            self.assertTrue(val["verified"])
            self.assertTrue(val["acceptance_grade_replay"])
            self.assertEqual(val["replay_assurance"], "INDEPENDENT_CORPUS_AND_ORACLE_RECONSTRUCTED")
            for uid in (
                "advanced-lc-retrieval-01",
                "advanced-lc-synthesis-01",
                "advanced-lc-retention-01",
                "advanced-lc-extended-integration-01",
            ):
                self.assertTrue(val["unit_oracle_verifications"][uid]["corpus_reconstructed"])

        # 3. Partial context admission: provider declared 16k without authoritative count -> ESTIMATED_HEADROOM_NOT_RUN (never falsely claims proven incapability!)
        p_dest = self.tmp / "lc-partial"
        p_prof = _prospective_for_section(
            self._synth_prof_a, p_dest,
            section=hosted_advanced.SECTION_LONG_CONTEXT,
            authorization_ref="ATT114-LC-PARTIAL",
            advertised_context_tokens=16000,
            documented_combined=16000,
        )
        eng_p = MockHostedEngine(persona="mock-nipux-diffusion", long_context_mode="pass")
        p_plan = hosted_advanced.plan_hosted_advanced(p_prof, section=hosted_advanced.SECTION_LONG_CONTEXT, source_baseline_campaign=self._synth_base_a)
        self.assertTrue(p_plan["partial_technical_infeasibility"])
        self.assertEqual(p_plan["admitted_count"], 2)
        self.assertEqual(p_plan["nominal_dispatches"], 2)
        self.assertEqual(
            p_plan["technical_infeasible_units"],
            ["advanced-lc-retention-01", "advanced-lc-extended-integration-01"],
        )
        p_res = hosted_advanced.run_hosted_advanced(
            p_prof, section=hosted_advanced.SECTION_LONG_CONTEXT, source_baseline_campaign=self._synth_base_a,
            credential_provider=cp, inprocess_handler=eng_p.handle,
        )
        self.assertEqual(p_res["state"], "COMPLETED_PARTIAL")
        self.assertEqual(len(eng_p.requests), 2)  # ZERO dispatches for skipped bands!
        p_rep = hosted_advanced.report_hosted_advanced(p_dest, section=hosted_advanced.SECTION_LONG_CONTEXT, finalize=True)
        self.assertEqual(p_rep["summary"]["coverage_status"], "PARTIAL_ESTIMATED_HEADROOM")
        self.assertEqual(p_rep["summary"]["totals"]["pass"], 2)
        self.assertEqual(p_rep["summary"]["totals"]["fail"], 0)
        self.assertEqual(p_rep["summary"]["totals"]["not_run_estimated_headroom"], 2)
        self.assertEqual(p_rep["summary"]["totals"]["not_run_technical"], 0)
        self.assertEqual(p_rep["summary"]["units"]["advanced-lc-extended-integration-01"]["outcome"], "NOT_RUN")
        self.assertEqual(p_rep["summary"]["units"]["advanced-lc-extended-integration-01"]["reason"], "ESTIMATED_HEADROOM_NOT_RUN")
        p_val = hosted_advanced.validate_hosted_advanced(p_dest, section=hosted_advanced.SECTION_LONG_CONTEXT)
        self.assertTrue(p_val["verified"])
        self.assertEqual(p_val["coverage_status"], "PARTIAL_ESTIMATED_HEADROOM")

        # 4. Zero admissible bands (advertised_context_tokens=8192) -> plan FAILS CLOSED!
        zero_prof = _prospective_for_section(
            self._synth_prof_a, self.tmp / "lc-zero",
            section=hosted_advanced.SECTION_LONG_CONTEXT,
            authorization_ref="ATT114-LC-ZERO",
            advertised_context_tokens=8192,
            documented_combined=8192,
        )
        with self.assertRaises(policy.CheckError) as ctx_z:
            hosted_advanced.plan_hosted_advanced(zero_prof, section=hosted_advanced.SECTION_LONG_CONTEXT, source_baseline_campaign=self._synth_base_a)
        self.assertIn("zero", str(ctx_z.exception))

        # 5. Fault modes: draft decoy, missing UNKNOWN, malformed JSON -> FAIL; provider truncation -> INVALID!
        for mode, uid, exp_outcome, exp_reason in (
            ("draft_decoy", "advanced-lc-extended-integration-01", "FAIL", None),
            ("missing_unknown", "advanced-lc-extended-integration-01", "FAIL", None),
            ("malformed_json", "advanced-lc-retrieval-01", "FAIL", None),
            ("budget_limited", "advanced-lc-retrieval-01", "NOT_EVALUABLE", "BUDGET_LIMITED"),
            ("provider_truncated", "advanced-lc-retrieval-01", "INVALID", "PROVIDER_TRUNCATION_CONFIRMED"),
        ):
            with self.subTest(long_context_mode=mode):
                d = self.tmp / f"lc-mode-{mode.replace('_', '-')}"
                p = _prospective_for_section(self._synth_prof_a, d, section=hosted_advanced.SECTION_LONG_CONTEXT, authorization_ref=f"LC-M-{mode}")
                e = MockHostedEngine(persona="mock-nipux-diffusion", long_context_mode=mode)
                hosted_advanced.run_hosted_advanced(
                    p, section=hosted_advanced.SECTION_LONG_CONTEXT, source_baseline_campaign=self._synth_base_a,
                    credential_provider=cp, inprocess_handler=e.handle,
                )
                r = hosted_advanced.report_hosted_advanced(d, section=hosted_advanced.SECTION_LONG_CONTEXT, finalize=True)
                self.assertEqual(r["summary"]["units"][uid]["outcome"], exp_outcome)
                self.assertEqual(r["summary"]["units"][uid]["reason"], exp_reason)
                v = hosted_advanced.validate_hosted_advanced(d, section=hosted_advanced.SECTION_LONG_CONTEXT)
                self.assertTrue(v["verified"])

        # 6. Adversarial corpus tampering (alter 1 char in 128 KiB request.json + reseal manifest) -> CAUGHT!
        tamp_lc = self.tmp / "lc-tampered-corpus"
        shutil.copytree(dest, tamp_lc)
        lsdir = tamp_lc / "sections" / hosted_advanced.SECTION_LONG_CONTEXT
        ledir = lsdir / "evidence" / hosted_advanced_fixtures.EXTENDED_LC_TASK_ID / "0001"
        req = store.read_json(ledir / "request.json")
        req["messages"][0]["content"] = req["messages"][0]["content"].replace("relay-kestrel-07", "relay-tampered-07", 1)
        (ledir / "request.json").unlink()
        store.put_json(ledir / "request.json", req)
        _reseal_section_manifest(lsdir)
        with self.assertRaises(policy.CheckError):
            hosted_advanced.validate_hosted_advanced(tamp_lc, section=hosted_advanced.SECTION_LONG_CONTEXT)

    # ------------------------------------------------------------------
    # Stage A1-A3 + Stage H-J: Full 4-Section Lifecycle, Multi-Provider, Combined Pub & CLI
    # ------------------------------------------------------------------
    def test_stage_a_h_i_j_four_section_lifecycle_combined_publication_and_cli(self):
        assert self._synth_base_b and self._synth_prof_b and self._offline_base and self._offline_prof

        # 1. Provider B (mock-acme-cached, VERIFIED_REVISION_CONTINUITY) completes ALL 3 Advanced sections + suite planner!
        profs_b: dict[str, dict] = {}
        camps_b: dict[str, Path] = {}
        cp_b = hosted_transport.CredentialProvider(memory_secrets={self._synth_prof_b["credentials"]["ref"]: CANARY_SECRET})
        obs_b = {"returned_model": "acme-pro-v2", "exposed_revision": "rev-2026.12.29-a"}
        for sec in hosted_advanced.HOSTED_ADVANCED_SECTION_ORDER:
            cpath = self.tmp / f"provb-{sec}"
            p = _prospective_for_section(self._synth_prof_b, cpath, section=sec, authorization_ref=f"PROVB-{sec}")
            p["model"]["exposed_revision"] = {"value": "rev-2026.12.29-a", "provenance": "PROVIDER_REPORTED"}
            profs_b[sec] = p
            camps_b[sec] = cpath

        suite_plan = hosted_advanced.plan_hosted_advanced_suite(
            profs_b,
            source_baseline_campaign=self._synth_base_b,
            prospective_observed_identity=obs_b,
            include_shared_continuity_probe=True,
        )
        self.assertEqual(suite_plan["sections"], list(hosted_advanced.HOSTED_ADVANCED_SECTION_ORDER))
        self.assertEqual(suite_plan["consolidated_totals"]["planned_tasks"], 10)  # 3 + 3 + 4
        self.assertEqual(suite_plan["consolidated_totals"]["scientific_nominal_dispatches"], 11)  # 3 + 4 + 4
        self.assertEqual(suite_plan["consolidated_totals"]["shared_continuity_probes"], 1)
        self.assertEqual(suite_plan["consolidated_totals"]["combined_nominal_dispatches"], 12)

        for sec in hosted_advanced.HOSTED_ADVANCED_SECTION_ORDER:
            eng_b = MockHostedEngine(persona="mock-acme-cached", exposed_revision="rev-2026.12.29-a")
            res = hosted_advanced.run_hosted_advanced(
                profs_b[sec], section=sec, source_baseline_campaign=self._synth_base_b,
                prospective_observed_identity=obs_b,
                credential_provider=cp_b, inprocess_handler=eng_b.handle,
            )
            self.assertEqual(res["state"], "COMPLETED")
            hosted_advanced.report_hosted_advanced(camps_b[sec], section=sec, finalize=True)
            v = hosted_advanced.validate_hosted_advanced(camps_b[sec], section=sec, source_baseline_campaign=self._synth_base_b)
            self.assertEqual(v["continuity_classification"], "VERIFIED_REVISION_CONTINUITY")
            self.assertTrue(v["acceptance_grade_replay"])

        # Synthetic 4-section combined export ALWAYS stays HELD_PRIVATE / NOT_FOR_PUBLICATION!
        synth_comb = hosted_publication.export_hosted_combined_derivative(
            self._synth_base_b,
            include_baseline=True,
            advanced_sections=[
                {"section": sec, "campaign_root": camps_b[sec]}
                for sec in reversed(hosted_advanced.HOSTED_ADVANCED_SECTION_ORDER)  # verify canonical sorting!
            ],
        )
        self.assertEqual(synth_comb["disposition"], "NOT_FOR_PUBLICATION")
        self.assertEqual(synth_comb["publication_state"], "HELD_PRIVATE")
        self.assertEqual(
            synth_comb["included_sections"],
            ["hosted-baseline", "hosted-advanced-coding", "hosted-advanced-reasoning", "hosted-advanced-long-context"],
        )

        # 2. Authentic offline-recorded 4-section lifecycle + Stage A2/A3 enforcement!
        with isolated_portable_fixture_context():
            rev_base = self.tmp / "base-owner-review.txt"
            rev_base.write_text("Owner accepts offline baseline.\n", encoding="utf-8")
            base_acc = hosted_publication.prepare_hosted_acceptance_receipt(
                self._offline_base, reviewed_at="2026-12-30", basis="Verified baseline.", review_source=rev_base
            )

            adv_camps: dict[str, Path] = {}
            adv_accs: dict[str, dict] = {}
            adv_revs: dict[str, Path] = {}
            for sec in hosted_advanced.HOSTED_ADVANCED_SECTION_ORDER:
                cpath = self.tmp / f"auth-{sec}"
                _make_offline_recorded_section(
                    self._offline_base, self._offline_prof, base_acc, rev_base, cpath,
                    section=sec, authorization_ref=f"AUTH-4SEC-{sec}",
                )
                rfile = self.tmp / f"rev-{sec}.txt"
                rfile.write_text(f"Owner accepts {sec}.\n", encoding="utf-8")
                acc = hosted_publication.prepare_hosted_advanced_acceptance_receipt(
                    cpath, section=sec, reviewed_at="2026-12-30", basis=f"Verified {sec}.",
                    review_source=rfile, source_baseline_campaign=self._offline_base,
                    source_acceptance=base_acc, source_review_source=rev_base,
                )
                adv_camps[sec] = cpath
                adv_accs[sec] = acc
                adv_revs[sec] = rfile

                # Stage A2: Diagnostic execute_oracle=False replay MUST be rejected by acceptance & export!
                diag_val = hosted_advanced.validate_hosted_advanced(cpath, section=sec, execute_oracle=False)
                self.assertEqual(diag_val["replay_assurance"], "MANIFEST_AND_STORED_SCORER_ONLY")
                with self.assertRaises(policy.CheckError) as ctx_a2:
                    hosted_publication.prepare_hosted_advanced_acceptance_receipt(
                        cpath, section=sec, reviewed_at="2026-12-30", basis="diag",
                        review_source=rfile, _validated=diag_val,
                    )
                self.assertIn("replay_assurance", str(ctx_a2.exception))
                with self.assertRaises(policy.CheckError):
                    hosted_publication.export_hosted_advanced_derivative(cpath, section=sec, _validated=diag_val)

            adv_specs_all = [
                {
                    "section": sec,
                    "campaign_root": adv_camps[sec],
                    "acceptance": adv_accs[sec],
                    "review_source": adv_revs[sec],
                }
                for sec in hosted_advanced.HOSTED_ADVANCED_SECTION_ORDER
            ]

            # Held 4-section combined preview -> ACCEPTED_PRIVATE / NOT_FOR_PUBLICATION
            held4 = hosted_publication.export_hosted_combined_derivative(
                self._offline_base,
                include_baseline=True,
                baseline_acceptance=base_acc,
                baseline_review_source=rev_base,
                advanced_sections=adv_specs_all,
            )
            self.assertEqual(held4["disposition"], "NOT_FOR_PUBLICATION")
            self.assertEqual(held4["publication_state"], "ACCEPTED_PRIVATE")

            # Stage A3: Explicit 4-section combined_disclosure authorizes PUBLICATION_READY!
            comb_auth = _make_combined_disclosure_bundle(
                self.tmp / "comb4-auth",
                self._offline_base,
                include_baseline=True,
                baseline_acceptance=base_acc,
                baseline_review_source=rev_base,
                advanced_sections=adv_specs_all,
            )
            cval_disc = hosted_publication.validate_hosted_combined_disclosure(
                self._offline_base,
                include_baseline=True,
                baseline_acceptance=base_acc,
                baseline_review_source=rev_base,
                advanced_sections=adv_specs_all,
                combined_disclosure=comb_auth["disclosure"],
                combined_authorization_source=comb_auth["auth_src"],
                combined_rights_record=comb_auth["rights_record"],
            )
            self.assertTrue(cval_disc["verified"])

            out4 = self.tmp / "four-section-public.json"
            pub4 = hosted_publication.export_hosted_combined_derivative(
                self._offline_base,
                include_baseline=True,
                baseline_acceptance=base_acc,
                baseline_review_source=rev_base,
                advanced_sections=adv_specs_all,
                combined_disclosure=comb_auth["disclosure"],
                combined_authorization_source=comb_auth["auth_src"],
                combined_rights_record=comb_auth["rights_record"],
                destination=out4,
            )
            self.assertEqual(pub4["disposition"], "PUBLICATION_READY")
            self.assertEqual(pub4["publication_state"], "PUBLICATION_READY")
            self.assertEqual(
                pub4["included_sections"],
                ["hosted-baseline", "hosted-advanced-coding", "hosted-advanced-reasoning", "hosted-advanced-long-context"],
            )
            # Independent denominators: 58, 3, 3, 4 (never pooled!)
            self.assertEqual(pub4["hosted_sections"][0]["capability_totals"]["capability_identities"], 58)
            self.assertEqual(pub4["hosted_sections"][1]["totals"]["planned"], 3)
            self.assertEqual(pub4["hosted_sections"][2]["totals"]["planned"], 3)
            self.assertEqual(pub4["hosted_sections"][3]["totals"]["planned"], 4)
            self.assertEqual(set(pub4["financial_by_section"]), set(pub4["included_sections"]))

            # Verify saved 4-section combined derivative
            ver4 = hosted_publication.verify_hosted_combined_derivative(
                self._offline_base,
                out4,
                include_baseline=True,
                baseline_acceptance=base_acc,
                baseline_review_source=rev_base,
                advanced_sections=adv_specs_all,
                combined_disclosure=comb_auth["disclosure"],
                combined_authorization_source=comb_auth["auth_src"],
                combined_rights_record=comb_auth["rights_record"],
            )
            self.assertTrue(ver4["verified"])

            # Stage A3 Negative 1: Cherry-picked subset using 4-section combined_disclosure -> FAIL CLOSED!
            with self.assertRaises(policy.CheckError) as ctx_sub:
                hosted_publication.export_hosted_combined_derivative(
                    self._offline_base,
                    include_baseline=True,
                    baseline_acceptance=base_acc,
                    baseline_review_source=rev_base,
                    advanced_sections=adv_specs_all[:1],  # only Coding, omitting Reasoning & Long Context!
                    combined_disclosure=comb_auth["disclosure"],
                    combined_authorization_source=comb_auth["auth_src"],
                    combined_rights_record=comb_auth["rights_record"],
                )
            self.assertIn("included_sections", str(ctx_sub.exception))

            # Stage A3 Negative 2: Unauthorized addition (using 2-section combined_disclosure to export 4 sections) -> FAIL CLOSED!
            comb2_auth = _make_combined_disclosure_bundle(
                self.tmp / "comb2-auth",
                self._offline_base,
                include_baseline=True,
                baseline_acceptance=base_acc,
                baseline_review_source=rev_base,
                advanced_sections=adv_specs_all[:1],
            )
            with self.assertRaises(policy.CheckError):
                hosted_publication.export_hosted_combined_derivative(
                    self._offline_base,
                    include_baseline=True,
                    baseline_acceptance=base_acc,
                    baseline_review_source=rev_base,
                    advanced_sections=adv_specs_all,
                    combined_disclosure=comb2_auth["disclosure"],
                    combined_authorization_source=comb2_auth["auth_src"],
                    combined_rights_record=comb2_auth["rights_record"],
                )

            # Stage A3 Negative 3: Substituted section manifest (another Reasoning run with different manifest) -> FAIL CLOSED!
            alt_reas, _ = _make_offline_recorded_section(
                self._offline_base, self._offline_prof, base_acc, rev_base,
                self.tmp / "auth-alt-reas",
                section=hosted_advanced.SECTION_REASONING,
                authorization_ref="AUTH-ALT-REAS",
                reasoning_mode="wrong_answer",
            )
            alt_rev = self.tmp / "alt-rev.txt"
            alt_rev.write_text("Owner accepts alt reasoning.\n", encoding="utf-8")
            alt_acc = hosted_publication.prepare_hosted_advanced_acceptance_receipt(
                alt_reas, section=hosted_advanced.SECTION_REASONING, reviewed_at="2026-12-30",
                basis="Alt reasoning.", review_source=alt_rev,
                source_baseline_campaign=self._offline_base, source_acceptance=base_acc, source_review_source=rev_base,
            )
            sub_specs = [
                adv_specs_all[0],
                {"section": hosted_advanced.SECTION_REASONING, "campaign_root": alt_reas, "acceptance": alt_acc, "review_source": alt_rev},
                adv_specs_all[2],
            ]
            with self.assertRaises(policy.CheckError):
                hosted_publication.export_hosted_combined_derivative(
                    self._offline_base,
                    include_baseline=True,
                    baseline_acceptance=base_acc,
                    baseline_review_source=rev_base,
                    advanced_sections=sub_specs,
                    combined_disclosure=comb_auth["disclosure"],
                    combined_authorization_source=comb_auth["auth_src"],
                    combined_rights_record=comb_auth["rights_record"],
                )

            # Stage A3 Negative 4: Verify saved PUBLICATION_READY 4-section file WITHOUT combined_disclosure -> FAIL CLOSED!
            with self.assertRaises(policy.CheckError):
                hosted_publication.verify_hosted_combined_derivative(
                    self._offline_base,
                    out4,
                    include_baseline=True,
                    baseline_acceptance=base_acc,
                    baseline_review_source=rev_base,
                    advanced_sections=adv_specs_all,
                )

        # 3. Stage J: Real subprocess CLI tests across Reasoning, Long Context, Suite Planner, and Combined Export!
        suite_spec_path = self.tmp / "suite-spec.json"
        sec_prof_paths = {}
        for sec in hosted_advanced.HOSTED_ADVANCED_SECTION_ORDER:
            pp = self.tmp / f"cli-prof-{sec}.json"
            store.put_json(pp, profs_b[sec])
            sec_prof_paths[sec] = str(pp)
        store.put_json(suite_spec_path, {"sections": sec_prof_paths})

        p_suite = _run_cli([
            "hosted", "advanced-plan-suite",
            "--suite-spec", str(suite_spec_path),
            "--source-baseline", str(self._synth_base_b),
            "--with-continuity-probe",
            "--json",
        ], self.repo_root)
        self.assertEqual(p_suite.returncode, 0, p_suite.stderr + p_suite.stdout)
        sp_doc = json.loads(p_suite.stdout)
        self.assertEqual(sp_doc["consolidated_totals"]["combined_nominal_dispatches"], 12)

        for sec, exp_assurance in hosted_advanced.REQUIRED_REPLAY_ASSURANCE_BY_SECTION.items():
            p_val = _run_cli([
                "hosted", "advanced-validate",
                "--campaign", str(camps_b[sec]),
                "--section", sec,
                "--source-baseline", str(self._synth_base_b),
                "--json",
            ], self.repo_root)
            self.assertEqual(p_val.returncode, 0, p_val.stderr + p_val.stdout)
            vdoc = json.loads(p_val.stdout)
            self.assertTrue(vdoc["verified"])
            self.assertEqual(vdoc["replay_assurance"], exp_assurance)

        # Combined 4-section held CLI export & verify-derivative
        cspec_path = self.tmp / "cli-comb4-spec.json"
        store.put_json(cspec_path, {
            "include_baseline": True,
            "advanced_sections": [
                {"section": sec, "campaign_root": str(camps_b[sec])}
                for sec in hosted_advanced.HOSTED_ADVANCED_SECTION_ORDER
            ],
        })
        cli_comb_out = self.tmp / "cli-comb4-held.json"
        p_exp = _run_cli([
            "hosted", "export",
            "--campaign", str(self._synth_base_b),
            "--combined-spec", str(cspec_path),
            "-o", str(cli_comb_out),
            "--json",
        ], self.repo_root)
        self.assertEqual(p_exp.returncode, 0, p_exp.stderr + p_exp.stdout)
        p_ver = _run_cli([
            "hosted", "verify-derivative",
            "--campaign", str(self._synth_base_b),
            "--combined-spec", str(cspec_path),
            "--derivative", str(cli_comb_out),
            "--json",
        ], self.repo_root)
        self.assertEqual(p_ver.returncode, 0, p_ver.stderr + p_ver.stdout)
        ver_doc = json.loads(p_ver.stdout)
        self.assertTrue(ver_doc["verified"])
        self.assertEqual(
            ver_doc["included_sections"],
            ["hosted-baseline", "hosted-advanced-coding", "hosted-advanced-reasoning", "hosted-advanced-long-context"],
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


_INTERNAL_ATT110 = _resolve_internal_att110_root()


@unittest.skipUnless(_INTERNAL_ATT110 is not None, "Internal ATT110 evidence not present on this checkout (portable coverage runs unconditionally)")
class HostedATT114InternalATT110SuiteTests(unittest.TestCase):
    """Internal integration test verifying ATT110 Nipux Blitz-1 3-section offline planning & exact ATT115 financials."""

    def test_att110_offline_three_section_suite_plan_and_att115_exact_financials(self):
        assert _INTERNAL_ATT110 is not None
        att110_camp = _INTERNAL_ATT110

        tmp = Path(tempfile.mkdtemp(prefix="welp-att114-att110-"))
        try:
            orig_manifest_sha = policy.file_sha(att110_camp / "sections" / "hosted-baseline" / "manifest.json")
            rev_src = tmp / "att110-private-acceptance.txt"
            rev_src.write_text("Private owner acceptance of internal retained hosted-baseline/1 campaign.\n", encoding="utf-8")
            acc = hosted_publication.prepare_hosted_acceptance_receipt(
                att110_camp,
                reviewed_at="2026-12-30",
                basis="Owner privately accepted internal retained hosted-baseline/1 campaign.",
                review_source=rev_src,
            )

            src_prof = store.read_json(att110_camp / "sections" / "hosted-baseline" / "profile.json")
            sec_profs: dict[str, dict] = {}
            for sec, auth_ref in (
                (hosted_advanced.SECTION_CODING, "ATT115-NIPUX-CODING-PLAN"),
                (hosted_advanced.SECTION_REASONING, "ATT115-NIPUX-REASONING-PLAN"),
                (hosted_advanced.SECTION_LONG_CONTEXT, "ATT115-NIPUX-LONG-CONTEXT-PLAN"),
            ):
                p = copy.deepcopy(src_prof)
                slug = sec.replace("hosted-advanced-", "")
                cid = f"welp-hosted-nipux-blitz-1-high-{slug}-plan"
                p["campaign_id"] = cid
                p["profile_id"] = f"nipux-blitz-1-high-{slug}-plan"
                p["campaign_root"] = str(tmp / cid)
                p["authorization"]["authorization_ref"] = auth_ref
                p["authorization"]["campaign_max_usd"] = "0.20"
                p["authorization"]["per_request_max_usd"] = "0.035"
                p["authorization"]["credit_allowance_usd"] = "4.98"
                p["authorization"]["protected_reserve_usd"] = "4.50"
                p["authorization"]["max_requests"] = 8
                sec_profs[sec] = p

            suite = hosted_advanced.plan_hosted_advanced_suite(
                sec_profs,
                source_baseline_campaign=att110_camp,
                source_acceptance=acc,
                source_review_source=rev_src,
                include_shared_continuity_probe=True,
                continuity_probe_max_completion_tokens=64,
            )
            self.assertEqual(suite["sections"], list(hosted_advanced.HOSTED_ADVANCED_SECTION_ORDER))
            self.assertEqual(suite["section_plans"][hosted_advanced.SECTION_CODING]["financial_plan"]["combined_nominal_contractual_max_usd"], "0.0933888")
            self.assertEqual(suite["section_plans"][hosted_advanced.SECTION_REASONING]["financial_plan"]["combined_nominal_contractual_max_usd"], "0.1114112")
            self.assertEqual(suite["section_plans"][hosted_advanced.SECTION_LONG_CONTEXT]["financial_plan"]["combined_nominal_contractual_max_usd"], "0.1114112")
            self.assertEqual(suite["consolidated_totals"]["scientific_nominal_dispatches"], 11)
            self.assertEqual(suite["consolidated_totals"]["shared_continuity_probes"], 1)
            self.assertEqual(suite["consolidated_totals"]["combined_nominal_dispatches"], 12)
            self.assertEqual(suite["consolidated_totals"]["scientific_combined_contractual_max_usd"], "0.3162112")
            self.assertEqual(Decimal(suite["shared_continuity_probe"]["contractual_ceiling_usd"]), Decimal("0.0262400"))
            self.assertEqual(suite["consolidated_totals"]["total_with_probe_contractual_max_usd"], "0.3424512")

            # Verify ATT110 continuity is strictly OBSERVED_INTERFACE_CONTINUITY (opaque backend revision!)
            for sec in hosted_advanced.HOSTED_ADVANCED_SECTION_ORDER:
                self.assertEqual(
                    suite["section_plans"][sec]["gate"]["continuity"]["classification"],
                    "OBSERVED_INTERFACE_CONTINUITY",
                )

            # Verify ATT110 sealed campaign was completely untouched
            self.assertEqual(
                policy.file_sha(att110_camp / "sections" / "hosted-baseline" / "manifest.json"),
                orig_manifest_sha,
            )
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
