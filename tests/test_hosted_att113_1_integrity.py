"""ATT113.1 — Comprehensive Hosted Advanced Scientific, Execution & Publication Integrity Tests.

100% portable, CPU-only, zero live network calls, zero private host data.
Covers Corrective Areas A–H:
- Area A: Synthetic vs authentic isolation, unpatched production CLI rejection of
  portable RFC 2606 fixtures, transport_mode / memory_provider / relabeling checks.
- Area B: Independent bwrap coding oracle execution during offline replay,
  fail-closed sandbox unavailability, and internally consistent manifest-resealed
  adversarial tampering controls (forged PASS/FAIL, extraction mismatch, altered
  oracle/repo hashes, forged BUDGET_LIMITED, timeout).
- Area C: All 12 C1 deployment continuity & fingerprint cases, C2 runtime/resume
  drift (response 1/2/3, disappeared revision, opaque fingerprint warnings,
  substituted gate/profile), and C3 reusable context admission & post-dispatch
  truncation/discrepancy taxonomy.
- Area D: All 12 crash boundaries including zero-duplicate-inference recovery
  across pre-settlement/post-settlement/post-score crashes, real OS subprocess
  interruption, multi-process shared-credit pool coordination with heterogeneous
  pricing/ceilings/unresolved reserves/external balance tightening/crash recovery,
  and D4 authorization identity enforcement.
- Area E: Complete 10-case multi-section disclosure-scope matrix, combined
  baseline + Advanced Coding derivative generation & verification, section
  independence, and real subprocess CLI operator lifecycle tests.
- Area F: Immutable original exporter attribution bound by derivative_envelope_sha256,
  post-export tamper/deletion detection, and cross-version verifier attribution.
- Area H: Independent financial planning arithmetic ($0.0311296 / $0.0933888 /
  $0.0262400 / $0.1196288) and spending-ceiling vs guaranteed-coverage semantics.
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
from unittest import mock

from welp_next import (
    hosted_advanced,
    hosted_budget,
    hosted_context,
    hosted_policy,
    hosted_publication,
    hosted_runner,
    hosted_transport,
    policy,
    sandbox,
    store,
)
from hosted_mock import (
    CANARY_SECRET,
    MockHostedEngine,
    build_mock_profile,
    build_portable_offline_hosted_baseline,
    build_synthetic_hosted_baseline,
    isolated_portable_fixture_context,
)


def _reseal_section_manifest(sdir: Path) -> str:
    """Recompute an internally consistent manifest.json after adversarial evidence tampering."""
    mpath = sdir / "manifest.json"
    m = store.read_json(mpath)
    files: dict[str, str] = {}
    for p in sorted(sdir.rglob("*")):
        if p.is_file() and p.name != "manifest.json":
            files[p.relative_to(sdir).as_posix()] = policy.file_sha(p)
    m["files"] = files
    m["file_count"] = len(files)
    mpath.unlink()
    store.put_json(mpath, m)
    return policy.file_sha(mpath)


def _prospective_from(
    src_prof: dict,
    dest_root: Path,
    *,
    authorization_ref: str,
    campaign_max_usd: str = "0.15",
    per_request_max_usd: str = "0.035",
    credit_allowance_usd: str = "4.70",
    protected_reserve_usd: str = "4.50",
    max_requests: int = 6,
    credit_pool_path: str | None = None,
) -> dict:
    p = copy.deepcopy(src_prof)
    p["campaign_id"] = dest_root.name
    p["profile_id"] = f"{dest_root.name}-coding-p"
    p["campaign_root"] = str(dest_root)
    p["authorization"]["authorization_ref"] = authorization_ref
    p["authorization"]["campaign_max_usd"] = campaign_max_usd
    p["authorization"]["per_request_max_usd"] = per_request_max_usd
    p["authorization"]["credit_allowance_usd"] = credit_allowance_usd
    p["authorization"]["minimum_starting_credit_usd"] = credit_allowance_usd
    p["authorization"]["protected_reserve_usd"] = protected_reserve_usd
    p["authorization"]["max_requests"] = max_requests
    if credit_pool_path is not None:
        p["authorization"]["credit_pool_path"] = credit_pool_path
    else:
        p["authorization"].pop("credit_pool_path", None)
    return p


def _run_cli_subprocess(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(cwd)
    return subprocess.run(
        [sys.executable, "-B", "-m", "welp_next", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def _make_offline_recorded_advanced(
    base_camp: Path,
    base_prof: dict,
    base_acc: dict,
    base_rev_src: Path,
    dest_root: Path,
    *,
    authorization_ref: str = "OFFLINE-ADV-CODING-01",
    coding_mode: str = "pass",
    finalize: bool = True,
) -> tuple[Path, dict]:
    """Run an offline recorded-exchange hosted-coding-advanced/1 continuation strictly inside isolated test context."""
    p_auth = _prospective_from(
        base_prof,
        dest_root,
        authorization_ref=authorization_ref,
        campaign_max_usd="0.15",
        per_request_max_usd="0.035",
        credit_allowance_usd="4.70",
        protected_reserve_usd="4.50",
    )
    eng = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode=coding_mode, emit_reasoning=True)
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

    with isolated_portable_fixture_context():
        hosted_transport.HostedTransport._consume_http = _offline_consume  # type: ignore[method-assign]
        try:
            cp = hosted_transport.CredentialProvider(env={"WELP_PORTABLE_FIXTURE_API_KEY": CANARY_SECRET})
            hosted_advanced.run_hosted_advanced(
                p_auth,
                source_baseline_campaign=base_camp,
                source_acceptance=base_acc,
                source_review_source=base_rev_src,
                credential_provider=cp,
            )
            if finalize:
                hosted_advanced.report_hosted_advanced(dest_root, finalize=True)
        finally:
            hosted_transport.HostedTransport._consume_http = orig_consume  # type: ignore[method-assign]
    return dest_root, p_auth


def _make_baseline_disclosure_bundle(work: Path, camp: Path, acc: dict, rev_src: Path, *, include_pricing: bool = True, include_supp: bool = False, supp_items=None):
    work.mkdir(parents=True, exist_ok=True)
    rr_doc = {
        "status": "CLEARED" if include_pricing else "CLEARED_WITH_RESTRICTIONS",
        "reviewed_at": "2026-12-30",
        "provider_terms_url": "https://api.example.test/terms",
        "provider_terms_effective_date": "2026-12-28",
        "benchmarking_permitted": True,
        "naming_attribution_permitted": True,
        "pricing_disclosure_permitted": include_pricing,
        "required_attributions": ["Evaluated via Hosted API."],
        "restrictions": [] if include_pricing else ["Pricing withheld per terms."],
    }
    rr_path = work / "rights.json"
    store.put_json(rr_path, rr_doc)
    scope = hosted_publication._default_disclosure_scope()
    scope["include_pricing_and_expenditure"] = include_pricing
    scope["include_supplemental_references"] = include_supp
    if include_supp:
        scope["authorized_public_fields"] = sorted(set(scope["authorized_public_fields"]) | {"supplemental_evidence"})
    else:
        scope["authorized_public_fields"] = sorted(set(scope["authorized_public_fields"]) - {"supplemental_evidence"})
    prof = store.read_json(camp / "sections" / "hosted-baseline" / "profile.json")
    oh = {
        "disposition": prof["publication_disposition"],
        "hold_class": "QUALIFICATION_PRIVATE_HOLD",
        "reason": "Private qualification hold.",
        "resolution_basis": "Owner authorizes public derivative.",
    }
    prep = hosted_publication.prepare_hosted_disclosure_preview(
        camp,
        acceptance=acc,
        review_source=rev_src,
        rights_record=rr_path,
        rights_review=rr_doc,
        original_hold=oh,
        disclosure_scope=scope,
        supplemental_evidence=supp_items if include_supp else None,
    )
    auth_src = work / "auth-src.json"
    sec_msha = acc["accepted_sections"]["hosted-baseline"]["manifest_sha256"]
    store.put_json(auth_src, {
        "decision": "DISCLOSURE_AUTHORIZED",
        "campaign_id": acc["campaign_id"],
        "profile_revision": acc["profile_revision"],
        "acceptance_receipt_sha256": policy.digest(acc),
        "authorized_sections": {"hosted-baseline": sec_msha},
        "hold_class": "QUALIFICATION_PRIVATE_HOLD",
        "proposed_derivative_sha256": prep["derivative_content_sha256"],
        "disclosure_scope": scope,
    })
    disc = copy.deepcopy(prep["disclosure_draft"])
    disc["authorized_at"] = "2026-12-30"
    disc["authorization_basis"] = "Owner disclosure authorization."
    disc["authorization_source_sha256"] = policy.file_sha(auth_src)
    return {"disclosure": disc, "auth_src": auth_src, "rights_record": rr_path, "scope": scope}


def _make_advanced_disclosure_bundle(
    work: Path,
    camp: Path,
    acc: dict,
    rev_src: Path,
    *,
    source_baseline_campaign: Path,
    source_acceptance: dict,
    source_review_source: Path,
    include_pricing: bool = True,
):
    work.mkdir(parents=True, exist_ok=True)
    rr_doc = {
        "status": "CLEARED" if include_pricing else "CLEARED_WITH_RESTRICTIONS",
        "reviewed_at": "2026-12-30",
        "provider_terms_url": "https://api.example.test/terms",
        "provider_terms_effective_date": "2026-12-28",
        "benchmarking_permitted": True,
        "naming_attribution_permitted": True,
        "pricing_disclosure_permitted": include_pricing,
        "required_attributions": ["Evaluated via Hosted API."],
        "restrictions": [] if include_pricing else ["Pricing withheld per terms."],
    }
    rr_path = work / "adv-rights.json"
    store.put_json(rr_path, rr_doc)
    scope = hosted_publication._default_advanced_disclosure_scope()
    scope["include_pricing_and_expenditure"] = include_pricing
    prof = store.read_json(camp / "sections" / "hosted-advanced-coding" / "profile.json")
    oh = {
        "disposition": prof["publication_disposition"],
        "hold_class": "QUALIFICATION_PRIVATE_HOLD",
        "reason": "Private qualification hold.",
        "resolution_basis": "Owner authorizes Advanced Coding derivative.",
    }
    prep = hosted_publication.prepare_hosted_advanced_disclosure_preview(
        camp,
        acceptance=acc,
        review_source=rev_src,
        rights_record=rr_path,
        rights_review=rr_doc,
        original_hold=oh,
        disclosure_scope=scope,
        source_baseline_campaign=source_baseline_campaign,
        source_acceptance=source_acceptance,
        source_review_source=source_review_source,
    )
    auth_src = work / "adv-auth-src.json"
    sec_msha = acc["accepted_sections"]["hosted-advanced-coding"]["manifest_sha256"]
    store.put_json(auth_src, {
        "decision": "DISCLOSURE_AUTHORIZED",
        "campaign_id": acc["campaign_id"],
        "profile_revision": acc["profile_revision"],
        "acceptance_receipt_sha256": policy.digest(acc),
        "authorized_sections": {"hosted-advanced-coding": sec_msha},
        "hold_class": "QUALIFICATION_PRIVATE_HOLD",
        "proposed_derivative_sha256": prep["derivative_content_sha256"],
        "disclosure_scope": scope,
    })
    disc = copy.deepcopy(prep["disclosure_draft"])
    disc["authorized_at"] = "2026-12-30"
    disc["authorization_basis"] = "Owner Advanced Coding disclosure authorization."
    disc["authorization_source_sha256"] = policy.file_sha(auth_src)
    return {"disclosure": disc, "auth_src": auth_src, "rights_record": rr_path, "scope": scope}


class HostedATT1131IntegrityTests(unittest.TestCase):
    """Comprehensive portable verification of ATT113.1 Corrective Areas A–H."""

    _shared_tmp: Path | None = None
    _synth_base: Path | None = None
    _synth_prof: dict | None = None
    _offline_base: Path | None = None
    _offline_prof: dict | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._shared_tmp = Path(tempfile.mkdtemp(prefix="welp_att113_1_shared_"))
        cls._synth_base, cls._synth_prof = build_synthetic_hosted_baseline(
            cls._shared_tmp / "synth-base",
            persona="mock-nipux-diffusion",
            exposed_revision="rev-2026-12-30-a",
            authorization_ref="SYNTH-BASE-ATT113-1",
        )
        cls._offline_base, cls._offline_prof = build_portable_offline_hosted_baseline(
            cls._shared_tmp / "offline-base",
            authorization_ref="OFFLINE-BASE-ATT113-1",
        )

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._shared_tmp is not None:
            shutil.rmtree(cls._shared_tmp, ignore_errors=True)

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="welp_att113_1_case_"))
        self.repo_root = Path(__file__).resolve().parents[1]

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ------------------------------------------------------------------
    # Area A: Synthetic vs Authentic Trust Boundary & CLI Rejection
    # ------------------------------------------------------------------
    def test_area_a_synthetic_authentic_isolation_and_production_cli_rejection(self):
        assert self._offline_base and self._offline_prof and self._synth_base and self._synth_prof

        # 1. Unpatched production CLI MUST reject the portable https://api.example.test fixture!
        proc = _run_cli_subprocess(
            ["hosted", "validate", "--campaign", str(self._offline_base), "--json"],
            self.repo_root,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("RFC 2606", proc.stdout)

        # 2. Unpatched HostedTransport rejects inprocess_handler on HOSTED_API!
        real_looking = copy.deepcopy(self._offline_prof)
        real_looking["provider"]["endpoint_origin"] = "https://api.provider-example.net"
        eng = MockHostedEngine(persona="mock-nipux-diffusion")
        with self.assertRaises(policy.CheckError) as ctx_inp:
            hosted_transport.HostedTransport(real_looking, inprocess_handler=eng.handle)
        self.assertIn("inprocess_handler is forbidden for HOSTED_API", str(ctx_inp.exception))

        # 3. HOSTED_API forbids memory_provider credentials and reserved RFC 2606/6761 TLDs!
        bad_mem = copy.deepcopy(real_looking)
        bad_mem["credentials"] = {"source": "memory_provider", "ref": "k"}
        with self.assertRaises(policy.CheckError) as ctx_mem:
            hosted_policy.validate_hosted_profile(bad_mem)
        self.assertIn("memory_provider", str(ctx_mem.exception))

        for bad_origin in (
            "https://api.example.test",
            "https://foo.invalid",
            "https://foo.example",
            "https://svc.internal",
            "https://box.local",
        ):
            with self.subTest(bad_origin=bad_origin):
                with self.assertRaises(policy.CheckError):
                    hosted_policy.validate_endpoint_origin(bad_origin, "HOSTED_API")

        # 4. Synthetic campaign relabeled as HOSTED_API -> rejected at transport_mode & provenance layers!
        relabeled = self.tmp / "relabeled-synth"
        shutil.copytree(self._synth_base, relabeled)
        sdir = relabeled / "sections" / "hosted-baseline"
        for pfile in (relabeled / "frozen-profile.json", relabeled / "qualification" / "profile.json", sdir / "profile.json"):
            if pfile.is_file():
                p = store.read_json(pfile)
                p["evidence_kind"] = "HOSTED_API"
                p["provider"]["endpoint_origin"] = "https://api.provider-example.net"
                p["credentials"] = {"source": "env", "ref": "K"}
                pfile.unlink()
                store.put_json(pfile, p)
        _reseal_section_manifest(sdir)
        # Even after rewriting profile + resealing manifest, exchange.json still has transport_mode='inprocess'!
        with self.assertRaises(policy.CheckError) as ctx_rel:
            hosted_runner.validate_hosted_campaign(relabeled)
        self.assertTrue(
            "transport_mode" in str(ctx_rel.exception) or "qualification" in str(ctx_rel.exception)
        )

        # 5. Direct exchange provenance check catches synthetic_transport=True and endpoint mismatch
        with self.assertRaises(policy.CheckError):
            hosted_policy.verify_hosted_exchange_provenance(
                real_looking, {"transport_mode": "inprocess", "synthetic_transport": True}
            )
        with self.assertRaises(policy.CheckError):
            hosted_policy.verify_hosted_exchange_provenance(
                real_looking, {"transport_mode": "http_loopback", "synthetic_transport": True}
            )
        with self.assertRaises(policy.CheckError):
            hosted_policy.verify_hosted_exchange_provenance(
                real_looking,
                {"transport_mode": "https_network", "observed_identity": {"endpoint_origin": "http://127.0.0.1:9999"}},
            )

        # 6. Synthetic Advanced continuation linked to authentic source AND vice versa -> REJECTED!
        with isolated_portable_fixture_context():
            synth_adv = _prospective_from(self._synth_prof, self.tmp / "s-adv", authorization_ref="CROSS-1")
            with self.assertRaises(policy.CheckError) as ctx_c1:
                hosted_advanced.plan_hosted_advanced(synth_adv, source_baseline_campaign=self._offline_base)
            self.assertIn("strictly isolated", str(ctx_c1.exception))

            auth_adv = _prospective_from(self._offline_prof, self.tmp / "a-adv", authorization_ref="CROSS-2")
            with self.assertRaises(policy.CheckError) as ctx_c2:
                hosted_advanced.plan_hosted_advanced(auth_adv, source_baseline_campaign=self._synth_base)
            self.assertIn("strictly isolated", str(ctx_c2.exception))

    # ------------------------------------------------------------------
    # Area B: Independent bwrap Coding Oracle Execution & Adversarial Controls
    # ------------------------------------------------------------------
    def test_area_b_independent_coding_oracle_replay_and_adversarial_controls(self):
        assert self._synth_base and self._synth_prof
        dest = self.tmp / "coding-oracle-base"
        prof = _prospective_from(self._synth_prof, dest, authorization_ref="ORACLE-BASE-01")
        eng = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass", exposed_revision="rev-2026-12-30-a")
        cp = hosted_transport.CredentialProvider(memory_secrets={prof["credentials"]["ref"]: CANARY_SECRET})
        res = hosted_advanced.run_hosted_advanced(
            prof, source_baseline_campaign=self._synth_base, credential_provider=cp, inprocess_handler=eng.handle
        )
        self.assertEqual(res["state"], "COMPLETED")
        hosted_advanced.report_hosted_advanced(dest)

        # 1. Default replay independently executes the frozen bwrap oracle!
        val = hosted_advanced.validate_hosted_advanced(dest, source_baseline_campaign=self._synth_base)
        self.assertTrue(val["verified"])
        self.assertTrue(val["oracle_independently_executed"])
        self.assertEqual(val["replay_assurance"], "INDEPENDENT_SANDBOX_ORACLE_EXECUTED")
        for uid in ("advanced-module-01", "advanced-repair-supplied-01", "advanced-repair-multi-01"):
            self.assertTrue(val["unit_oracle_verifications"][uid]["oracle_executed"])
            self.assertTrue(val["unit_oracle_verifications"][uid]["tests_pass"])

        # 2. Explicit execute_oracle=False reports honest MANIFEST_AND_STORED_SCORER_ONLY (never claims oracle executed!)
        val_no = hosted_advanced.validate_hosted_advanced(dest, execute_oracle=False)
        self.assertFalse(val_no["oracle_independently_executed"])
        self.assertEqual(val_no["replay_assurance"], "MANIFEST_AND_STORED_SCORER_ONLY")

        # 3. Sandbox unavailable -> FAILS CLOSED (never silently downgrades to manifest-only!)
        with mock.patch.object(sandbox, "bwrap_usable", return_value=(False, "bwrap binary missing")):
            with self.assertRaises(policy.CheckError) as ctx_sb:
                hosted_advanced.validate_hosted_advanced(dest, execute_oracle=True)
            self.assertIn("sandbox_unavailable", str(ctx_sb.exception))

        # 4. Adversarial: Stored PASS paired with broken submission + CONSISTENTLY RESEALED MANIFEST -> CAUGHT BY ORACLE!
        bad_pass = self.tmp / "adv-forged-pass"
        shutil.copytree(dest, bad_pass)
        sdir = bad_pass / "sections" / "hosted-advanced-coding"
        edir = sdir / "evidence" / "advanced-module-01" / "0001"
        resp = store.read_json(edir / "response.json")
        broken_code = "```python\ndef parse_duration(text):\n    return -999\n```\n"
        resp["choices"][0]["message"]["content"] = broken_code
        (edir / "response.json").unlink()
        store.put_json(edir / "response.json", resp)
        sb = store.read_json(edir / "sandbox-execution.json")
        sb["submission_sha256"] = hashlib.sha256(broken_code.encode("utf-8")).hexdigest()
        sb["record"]["extracted"] = sandbox.extract_code(broken_code)
        sb["record"]["harness"]["code"] = sb["record"]["extracted"]["code"]
        (edir / "sandbox-execution.json").unlink()
        store.put_json(edir / "sandbox-execution.json", sb)
        _reseal_section_manifest(sdir)
        # Manifest hashes now match 100% — ONLY independent bwrap oracle catches the forged PASS!
        with self.assertRaises(policy.CheckError) as ctx_fp:
            hosted_advanced.validate_hosted_advanced(bad_pass, execute_oracle=True)
        self.assertIn("independent bwrap oracle verdict mismatch", str(ctx_fp.exception))

        # 5. Adversarial: Stored FAIL paired with a VALID passing submission + resealed manifest -> CAUGHT BY ORACLE!
        bad_fail = self.tmp / "adv-forged-fail"
        shutil.copytree(dest, bad_fail)
        sdir2 = bad_fail / "sections" / "hosted-advanced-coding"
        edir2 = sdir2 / "evidence" / "advanced-module-01" / "0001"
        sb2 = store.read_json(edir2 / "sandbox-execution.json")
        sb2["record"]["verdict"]["ok"] = False
        sb2["record"]["verdict"]["passed"] = 0
        sb2["record"]["verdict"]["failures"] = sb2["record"]["verdict"]["ran"]
        (edir2 / "sandbox-execution.json").unlink()
        store.put_json(edir2 / "sandbox-execution.json", sb2)
        sc2 = store.read_json(edir2 / "score.json")
        sc2["outcome"] = "FAIL"
        sc2["scoring"] = "FAIL"
        (edir2 / "score.json").unlink()
        store.put_json(edir2 / "score.json", sc2)
        sum2 = store.read_json(sdir2 / "summary.json")
        sum2["units"]["advanced-module-01"]["outcome"] = "FAIL"
        sum2["totals"]["pass"] = 2
        sum2["totals"]["fail"] = 1
        (sdir2 / "summary.json").unlink()
        store.put_json(sdir2 / "summary.json", sum2)
        _reseal_section_manifest(sdir2)
        with self.assertRaises(policy.CheckError) as ctx_ff:
            hosted_advanced.validate_hosted_advanced(bad_fail, execute_oracle=True)
        self.assertIn("independent bwrap oracle verdict mismatch", str(ctx_ff.exception))

        # 6. Adversarial: Modified check_sha256 / oracle identity + resealed manifest -> CAUGHT!
        bad_chk = self.tmp / "adv-bad-check"
        shutil.copytree(dest, bad_chk)
        sdir3 = bad_chk / "sections" / "hosted-advanced-coding"
        edir3 = sdir3 / "evidence" / "advanced-module-01" / "0001"
        sb3 = store.read_json(edir3 / "sandbox-execution.json")
        sb3["check_sha256"] = "0" * 64
        (edir3 / "sandbox-execution.json").unlink()
        store.put_json(edir3 / "sandbox-execution.json", sb3)
        _reseal_section_manifest(sdir3)
        with self.assertRaises(policy.CheckError) as ctx_chk:
            hosted_advanced.validate_hosted_advanced(bad_chk, execute_oracle=True)
        self.assertIn("check_sha256 disagrees", str(ctx_chk.exception))

        # 7. Adversarial: Changed supplied repository hash in harness.files_sha256 + resealed manifest -> CAUGHT!
        bad_repo = self.tmp / "adv-bad-repo"
        shutil.copytree(dest, bad_repo)
        sdir4 = bad_repo / "sections" / "hosted-advanced-coding"
        edir4 = sdir4 / "evidence" / "advanced-repair-supplied-01" / "0001"
        sb4 = store.read_json(edir4 / "sandbox-execution.json")
        first_file = next(iter(sb4["record"]["harness"]["files_sha256"]))
        sb4["record"]["harness"]["files_sha256"][first_file] = "f" * 64
        (edir4 / "sandbox-execution.json").unlink()
        store.put_json(edir4 / "sandbox-execution.json", sb4)
        _reseal_section_manifest(sdir4)
        with self.assertRaises(policy.CheckError) as ctx_repo:
            hosted_advanced.validate_hosted_advanced(bad_repo, execute_oracle=True)
        self.assertIn("supplied repository/test file hash mismatch", str(ctx_repo.exception))

        # 8. Adversarial: Forged BUDGET_LIMITED on a NORMAL_STOP response + resealed manifest -> CAUGHT!
        bad_bl = self.tmp / "adv-forged-bl"
        shutil.copytree(dest, bad_bl)
        sdir5 = bad_bl / "sections" / "hosted-advanced-coding"
        edir5 = sdir5 / "evidence" / "advanced-module-01" / "0001"
        sc5 = store.read_json(edir5 / "score.json")
        sc5["termination_class"] = "LEGITIMATE_BUDGET_LIMITED"
        sc5["outcome"] = "NOT_EVALUABLE"
        sc5["reason"] = "BUDGET_LIMITED"
        (edir5 / "score.json").unlink()
        store.put_json(edir5 / "score.json", sc5)
        _reseal_section_manifest(sdir5)
        with self.assertRaises(policy.CheckError) as ctx_bl:
            hosted_advanced.validate_hosted_advanced(bad_bl, execute_oracle=True)
        self.assertIn("termination_class mismatch", str(ctx_bl.exception))

        # 9. Sandbox timeout submission (infinite loop in isolated bwrap) -> safely terminated & replayed!
        dest_to = self.tmp / "coding-sandbox-timeout"
        p_to = _prospective_from(self._synth_prof, dest_to, authorization_ref="ORACLE-TIMEOUT-01")
        p_to["budgets"]["by_category"]["coding"]["timeout_seconds"] = 2.0
        eng_to = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass", exposed_revision="rev-2026-12-30-a")
        orig_res = eng_to._resolve_reply
        to_calls = {"n": 0}

        def _timeout_first(body):
            to_calls["n"] += 1
            if to_calls["n"] == 1:
                return {
                    "content": "```python\nwhile True:\n    pass\n```\n",
                    "finish_reason": "stop",
                    "completion_tokens": 20,
                    "reasoning": None,
                }
            return orig_res(body)

        eng_to._resolve_reply = _timeout_first  # type: ignore[method-assign]
        hosted_advanced.run_hosted_advanced(
            p_to, source_baseline_campaign=self._synth_base, credential_provider=cp, inprocess_handler=eng_to.handle
        )
        hosted_advanced.report_hosted_advanced(dest_to)
        val_to = hosted_advanced.validate_hosted_advanced(dest_to, execute_oracle=True)
        self.assertTrue(val_to["verified"])
        self.assertTrue(val_to["unit_oracle_verifications"]["advanced-module-01"]["timed_out"])

    # ------------------------------------------------------------------
    # Area C: 12 Continuity Cases, Runtime/Resume Drift & Context Admission
    # ------------------------------------------------------------------
    def test_area_c_continuity_12_cases_runtime_resume_drift_and_context_admission(self):
        assert self._synth_base and self._synth_prof
        src_p = copy.deepcopy(self._synth_prof)
        prosp_p = _prospective_from(src_p, self.tmp / "c-prosp", authorization_ref="C-AUTH-01")
        mid = src_p["model"]["requested_model_id"]

        # C1 Case 1: Matching immutable revision -> VERIFIED_REVISION_CONTINUITY
        c1 = hosted_advanced.assess_deployment_continuity(
            src_p, {"returned_model": mid, "exposed_revision": "rev-1", "system_fingerprint": "fp-1"},
            prosp_p, {"returned_model": mid, "exposed_revision": "rev-1", "system_fingerprint": "fp-1"},
        )
        self.assertEqual(c1["classification"], "VERIFIED_REVISION_CONTINUITY")
        self.assertTrue(c1["admissible"])
        self.assertFalse(c1["requires_uncertainty_disclosure"])

        # C1 Case 2: Matching immutable revision + changed system_fingerprint -> STILL VERIFIED_REVISION_CONTINUITY with warning!
        c2 = hosted_advanced.assess_deployment_continuity(
            src_p, {"returned_model": mid, "exposed_revision": "rev-1", "system_fingerprint": "fp-1"},
            prosp_p, {"returned_model": mid, "exposed_revision": "rev-1", "system_fingerprint": "fp-2"},
        )
        self.assertEqual(c2["classification"], "VERIFIED_REVISION_CONTINUITY")
        self.assertTrue(c2["admissible"])
        self.assertTrue(any("system_fingerprint" in w for w in c2["warnings"]))

        # C1 Case 3: Changed immutable revision -> CONFIRMED_REVISION_DRIFT (blocked)
        c3 = hosted_advanced.assess_deployment_continuity(
            src_p, {"returned_model": mid, "exposed_revision": "rev-1"},
            prosp_p, {"returned_model": mid, "exposed_revision": "rev-2"},
        )
        self.assertEqual(c3["classification"], "CONFIRMED_REVISION_DRIFT")
        self.assertFalse(c3["admissible"])

        # C1 Case 4: Previously exposed revision disappearing -> OBSERVED_INTERFACE_CONTINUITY + warning!
        c4 = hosted_advanced.assess_deployment_continuity(
            src_p, {"returned_model": mid, "exposed_revision": "rev-1"},
            prosp_p, {"returned_model": mid, "exposed_revision": None},
        )
        self.assertEqual(c4["classification"], "OBSERVED_INTERFACE_CONTINUITY")
        self.assertEqual(c4["revision_visibility"], "PREVIOUSLY_EXPOSED_REVISION_DISAPPEARED")
        self.assertTrue(c4["requires_uncertainty_disclosure"])
        self.assertTrue(any("disappeared" in w for w in c4["warnings"]))

        # C1 Case 5: Newly exposed revision after opaque baseline -> OBSERVED_INTERFACE_CONTINUITY
        c5 = hosted_advanced.assess_deployment_continuity(
            src_p, {"returned_model": mid, "exposed_revision": None},
            prosp_p, {"returned_model": mid, "exposed_revision": "rev-new"},
        )
        self.assertEqual(c5["classification"], "OBSERVED_INTERFACE_CONTINUITY")
        self.assertEqual(c5["revision_visibility"], "NEWLY_EXPOSED_REVISION_AFTER_OPAQUE_BASELINE")

        # C1 Case 6: Opaque system_fingerprint changing between windows -> OBSERVED_INTERFACE_CONTINUITY (NOT drift!)
        c6 = hosted_advanced.assess_deployment_continuity(
            src_p, {"returned_model": mid, "exposed_revision": None, "system_fingerprint": "fp-a"},
            prosp_p, {"returned_model": mid, "exposed_revision": None, "system_fingerprint": "fp-b"},
        )
        self.assertEqual(c6["classification"], "OBSERVED_INTERFACE_CONTINUITY")
        self.assertTrue(c6["admissible"])
        self.assertTrue(any("system_fingerprint" in w for w in c6["warnings"]))

        # C1 Case 7: Missing/malformed returned_model -> UNRESOLVED_IDENTITY (blocked)
        c7 = hosted_advanced.assess_deployment_continuity(
            src_p, {"returned_model": mid}, prosp_p, {"returned_model": ""},
        )
        self.assertEqual(c7["classification"], "UNRESOLVED_IDENTITY")
        self.assertFalse(c7["admissible"])

        # C1 Case 8: Requested vs observed returned_model disagreement -> UNRESOLVED_IDENTITY (blocked)
        c8 = hosted_advanced.assess_deployment_continuity(
            src_p, {"returned_model": mid}, prosp_p, {"returned_model": "some-other-model"},
        )
        self.assertEqual(c8["classification"], "UNRESOLVED_IDENTITY")
        self.assertFalse(c8["admissible"])

        # C1 Case 9 & 10: Changed reasoning, seed, or system_prompt -> MATERIAL_CONFIGURATION_DIFFERENCE (blocked)
        p_seed = copy.deepcopy(prosp_p)
        p_seed["sampling"]["seed"] = 999
        self.assertEqual(
            hosted_advanced.assess_deployment_continuity(src_p, None, p_seed)["classification"],
            "MATERIAL_CONFIGURATION_DIFFERENCE",
        )
        p_sys = copy.deepcopy(prosp_p)
        p_sys["system_prompt"] = "Extra hidden system prompt"
        self.assertEqual(
            hosted_advanced.assess_deployment_continuity(src_p, None, p_sys)["classification"],
            "MATERIAL_CONFIGURATION_DIFFERENCE",
        )

        # C1 Case 11 & 12: Pricing schedule change & credential rotation -> ADMITTED
        p_ok = copy.deepcopy(prosp_p)
        p_ok["pricing"]["schedule_version"] = "updated-2026-12-31"
        p_ok["credentials"]["ref"] = "rotated-key-ref"
        c11 = hosted_advanced.assess_deployment_continuity(src_p, None, p_ok)
        self.assertTrue(c11["admissible"])
        self.assertIn("pricing_schedule", c11["legitimate_section_deltas"])
        self.assertIn("credential_reference", c11["legitimate_section_deltas"])

        # C2: Runtime response #1 drift AND mid-section revision disappearance halt cleanly;
        #     mid-section opaque fingerprint shift records warning without false drift halt;
        #     substituted gate.json on resume fails closed!
        dest_d1 = self.tmp / "c2-drift-resp1"
        p_d1 = _prospective_from(self._synth_prof, dest_d1, authorization_ref="C2-D1")
        eng_d1 = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass")
        eng_d1.drift_model_after = 1
        eng_d1.drift_model_name = "wrong-model-r1"
        cp = hosted_transport.CredentialProvider(memory_secrets={p_d1["credentials"]["ref"]: CANARY_SECRET})
        r_d1 = hosted_advanced.run_hosted_advanced(
            p_d1, source_baseline_campaign=self._synth_base, credential_provider=cp, inprocess_handler=eng_d1.handle
        )
        self.assertEqual(r_d1["state"], "HALTED_IDENTITY_DRIFT")

        # Mid-section exposed_revision disappearing on response #2 -> HALTED_IDENTITY_DRIFT!
        dest_dis = self.tmp / "c2-rev-disappear"
        p_dis = _prospective_from(self._synth_prof, dest_dis, authorization_ref="C2-DIS")
        eng_dis = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass", exposed_revision="rev-2026-12-30-a")
        call_n = {"n": 0}
        orig_dis = eng_dis.handle

        def _drop_rev_on_second(url, hdrs, body_bytes, timeout_s):
            call_n["n"] += 1
            out = orig_dis(url, hdrs, body_bytes, timeout_s)
            if call_n["n"] >= 2 and out.get("status") == 200 and isinstance(out.get("body"), (bytes, bytearray)):
                obj = json.loads(out["body"].decode("utf-8"))
                obj.pop("revision", None)
                out["body"] = json.dumps(obj).encode("utf-8")
                hdrs_out = dict(out.get("headers") or {})
                hdrs_out.pop("x-model-revision", None)
                out["headers"] = hdrs_out
            return out

        r_dis = hosted_advanced.run_hosted_advanced(
            p_dis, source_baseline_campaign=self._synth_base, credential_provider=cp, inprocess_handler=_drop_rev_on_second
        )
        self.assertEqual(r_dis["state"], "HALTED_IDENTITY_DRIFT")
        self.assertEqual(r_dis["completed_units"], 1)

        # Mid-section fingerprint change on versioned model -> completes with explicit identity_warnings!
        dest_fp = self.tmp / "c2-fp-warn"
        p_fp = _prospective_from(self._synth_prof, dest_fp, authorization_ref="C2-FP")
        eng_fp = MockHostedEngine(
            persona="mock-nipux-diffusion", coding_mode="pass",
            exposed_revision="rev-2026-12-30-a",
        )
        eng_fp.drift_fingerprint_after = 2
        orig_handle = eng_fp.handle

        def _with_initial_fp(url, hdrs, body_bytes, timeout_s):
            out = orig_handle(url, hdrs, body_bytes, timeout_s)
            if out.get("status") == 200 and isinstance(out.get("body"), (bytes, bytearray)):
                obj = json.loads(out["body"].decode("utf-8"))
                obj.setdefault("system_fingerprint", "fp_initial_001")
                out["body"] = json.dumps(obj).encode("utf-8")
            return out

        r_fp = hosted_advanced.run_hosted_advanced(
            p_fp, source_baseline_campaign=self._synth_base, credential_provider=cp, inprocess_handler=_with_initial_fp
        )
        self.assertEqual(r_fp["state"], "COMPLETED")
        rep_fp = hosted_advanced.report_hosted_advanced(dest_fp)
        self.assertGreaterEqual(len(rep_fp["summary"]["identity_warnings"]), 1)

        # Substituted gate.json on resume -> REJECTED!
        dest_sub = self.tmp / "c2-sub-gate"
        p_sub = _prospective_from(self._synth_prof, dest_sub, authorization_ref="C2-SUB")
        eng_sub = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass", exposed_revision="rev-2026-12-30-a")
        hosted_advanced.run_hosted_advanced(
            p_sub, source_baseline_campaign=self._synth_base, credential_provider=cp,
            inprocess_handler=eng_sub.handle, stop_after_units=1,
        )
        gpath = dest_sub / "sections" / "hosted-advanced-coding" / "gate.json"
        gdoc = store.read_json(gpath)
        gdoc["prospective_profile_id"] = "tampered-profile"
        gpath.unlink()
        store.put_json(gpath, gdoc)
        with self.assertRaises(policy.CheckError) as ctx_sub:
            hosted_advanced.resume_hosted_advanced(
                dest_sub, source_baseline_campaign=self._synth_base, credential_provider=cp, inprocess_handler=eng_sub.handle
            )
        self.assertIn("gate.json was altered", str(ctx_sub.exception))

        # C3: Context admission (adequate headroom, insufficient context, unknown context, post-dispatch observation)
        fixture = hosted_advanced.load_hosted_coding_fixture()
        adm_ok = hosted_context.assess_hosted_context_admission(
            prosp_p, fixture["tasks"][0]["messages"], requested_completion_allowance=12288
        )
        self.assertTrue(adm_ok["admitted"])
        self.assertEqual(adm_ok["admission_status"], "ADMITTED")
        self.assertFalse(adm_ok["input_occupancy_estimate"]["establishes_exact_rendered_tokens"])
        self.assertFalse(adm_ok["input_occupancy_estimate"]["establishes_usable_context_ceiling"])

        p_tiny_ctx = copy.deepcopy(prosp_p)
        p_tiny_ctx["pricing"]["documented_combined_context_tokens"] = 8192
        adm_bad = hosted_context.assess_hosted_context_admission(
            p_tiny_ctx, fixture["tasks"][0]["messages"], requested_completion_allowance=12288
        )
        self.assertFalse(adm_bad["admitted"])
        self.assertEqual(adm_bad["admission_status"], "BLOCKED_DEMONSTRABLE_TECHNICAL_INFEASIBILITY")
        with self.assertRaises(policy.CheckError) as ctx_small:
            hosted_advanced.plan_hosted_advanced(p_tiny_ctx, source_baseline_campaign=self._synth_base)
        self.assertIn("hosted.advanced.context", str(ctx_small.exception))

        p_unk_ctx = copy.deepcopy(prosp_p)
        p_unk_ctx["pricing"].pop("documented_combined_context_tokens", None)
        p_unk_ctx["pricing"].pop("documented_max_input_tokens", None)
        p_unk_ctx["model"]["advertised_context_tokens"] = {"value": None, "provenance": "UNKNOWN"}
        adm_unk = hosted_context.assess_hosted_context_admission(
            p_unk_ctx, fixture["tasks"][0]["messages"], requested_completion_allowance=12288
        )
        self.assertTrue(adm_unk["admitted"])
        self.assertEqual(adm_unk["admission_status"], "ADMITTED_WITH_UNKNOWN_CONTEXT_CAPACITY")

        # Post-dispatch context observation taxonomy
        big_msg = [{"role": "user", "content": "word " * 1000}]
        obs_rej = hosted_context.build_general_context_observation(
            prosp_p, {"messages": big_msg}, {"ok": False, "error_class": "context_length_exceeded"}, None
        )
        self.assertEqual(obs_rej["input_integrity_classification"], "CONTEXT_REJECTED")
        obs_conf = hosted_context.build_general_context_observation(
            prosp_p, {"messages": big_msg},
            {"ok": True, "usage": {"prompt_tokens": 500, "completion_tokens": 50},
             "envelope": {"provider_truncation": {"input_truncated": True}}},
            {"outcome": "FAIL"},
        )
        self.assertEqual(obs_conf["input_integrity_classification"], "TRUNCATION_CONFIRMED")
        obs_susp = hosted_context.build_general_context_observation(
            prosp_p, {"messages": big_msg},
            {"ok": True, "usage": {"prompt_tokens": 5, "completion_tokens": 50}, "envelope": {}},
            {"outcome": "FAIL"},
        )
        self.assertEqual(obs_susp["input_integrity_classification"], "TRUNCATION_SUSPECTED")
        obs_disc = hosted_context.build_general_context_observation(
            prosp_p, {"messages": big_msg},
            {"ok": True, "usage": {"prompt_tokens": 5, "completion_tokens": 50}, "envelope": {}},
            {"outcome": "PASS"},
        )
        self.assertEqual(obs_disc["input_integrity_classification"], "USAGE_DISCREPANCY")

    # ------------------------------------------------------------------
    # Area D: All Crash Boundaries, Zero-Duplicate Inference, Multi-Process Pool & D4
    # ------------------------------------------------------------------
    def test_area_d_crash_boundaries_zero_duplicate_inference_multiprocess_pool_and_d4(self):
        assert self._synth_base and self._synth_prof
        cp = hosted_transport.CredentialProvider(memory_secrets={self._synth_prof["credentials"]["ref"]: CANARY_SECRET})

        # D1 Boundary #2 (after_reserve before dispatch_start) -> released as zero charge on resume!
        d_res = self.tmp / "crash-after-reserve"
        p_res = _prospective_from(self._synth_prof, d_res, authorization_ref="CRASH-RES-01")
        eng = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass", exposed_revision="rev-2026-12-30-a")
        r1 = hosted_advanced.run_hosted_advanced(
            p_res, source_baseline_campaign=self._synth_base, credential_provider=cp,
            inprocess_handler=eng.handle, inject_crash_stage="after_reserve:advanced-module-01",
        )
        self.assertEqual(r1["state"], "INTERRUPTED")
        self.assertEqual(len(eng.requests), 0)
        # Resume releases untransmitted reservation cleanly and finishes all 3 tasks with 3 total calls!
        r2 = hosted_advanced.resume_hosted_advanced(
            d_res, source_baseline_campaign=self._synth_base, credential_provider=cp, inprocess_handler=eng.handle
        )
        self.assertEqual(r2["state"], "COMPLETED")
        self.assertEqual(len(eng.requests), 3)
        hosted_advanced.report_hosted_advanced(d_res)
        self.assertTrue(hosted_advanced.validate_hosted_advanced(d_res)["verified"])

        # D1 Boundary #7 (after_response_before_settle) -> deterministically settles retained exchange
        # AND finishes scoring locally with ZERO duplicate provider call (total calls == 3, NOT 4)!
        d_pre_settle = self.tmp / "crash-pre-settle"
        p_ps = _prospective_from(self._synth_prof, d_pre_settle, authorization_ref="CRASH-PRESET-01")
        eng_ps = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass", exposed_revision="rev-2026-12-30-a")
        hosted_advanced.run_hosted_advanced(
            p_ps, source_baseline_campaign=self._synth_base, credential_provider=cp,
            inprocess_handler=eng_ps.handle, inject_crash_stage="after_response_before_settle:advanced-module-01",
        )
        self.assertEqual(len(eng_ps.requests), 1)
        # Corrupt/delete mutable state.json to verify authoritative ledger.jsonl reconstruction!
        (d_pre_settle / "budget" / "state.json").unlink()
        r_ps = hosted_advanced.resume_hosted_advanced(
            d_pre_settle, source_baseline_campaign=self._synth_base, credential_provider=cp, inprocess_handler=eng_ps.handle
        )
        self.assertEqual(r_ps["state"], "COMPLETED")
        self.assertEqual(len(eng_ps.requests), 3, "MUST NOT duplicate already-received inference on resume!")
        hosted_advanced.report_hosted_advanced(d_pre_settle)
        val_ps = hosted_advanced.validate_hosted_advanced(d_pre_settle)
        self.assertTrue(val_ps["verified"])
        self.assertEqual(val_ps["budget_unresolved_usd"], "0")

        # D1 Boundary #8 (after_settle_before_financial) & #9 (after_score_before_units) -> ZERO duplicate inference!
        for stage in ("after_settle_before_financial:advanced-module-01", "after_score_before_units:advanced-module-01"):
            with self.subTest(stage=stage):
                slug = stage.split(":")[0].replace("_", "-")
                d_st = self.tmp / f"crash-{slug}"
                p_st = _prospective_from(self._synth_prof, d_st, authorization_ref=f"CRASH-{slug.upper()}")
                eng_st = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass", exposed_revision="rev-2026-12-30-a")
                hosted_advanced.run_hosted_advanced(
                    p_st, source_baseline_campaign=self._synth_base, credential_provider=cp,
                    inprocess_handler=eng_st.handle, inject_crash_stage=stage,
                )
                self.assertEqual(len(eng_st.requests), 1)
                r_st = hosted_advanced.resume_hosted_advanced(
                    d_st, source_baseline_campaign=self._synth_base, credential_provider=cp, inprocess_handler=eng_st.handle
                )
                self.assertEqual(r_st["state"], "COMPLETED")
                self.assertEqual(len(eng_st.requests), 3, f"Duplicate inference occurred on {stage}!")
                hosted_advanced.report_hosted_advanced(d_st)
                self.assertTrue(hosted_advanced.validate_hosted_advanced(d_st)["verified"])

        # D1 Boundary #6 (after_response_before_evidence) -> ambiguous transmission -> HALTED_UNRESOLVED_FINANCIAL!
        d_noev = self.tmp / "crash-no-evidence"
        p_noev = _prospective_from(self._synth_prof, d_noev, authorization_ref="CRASH-NOEV-01")
        eng_noev = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass", exposed_revision="rev-2026-12-30-a")
        hosted_advanced.run_hosted_advanced(
            p_noev, source_baseline_campaign=self._synth_base, credential_provider=cp,
            inprocess_handler=eng_noev.handle, inject_crash_stage="after_response_before_evidence:advanced-module-01",
        )
        r_noev = hosted_advanced.resume_hosted_advanced(
            d_noev, source_baseline_campaign=self._synth_base, credential_provider=cp, inprocess_handler=eng_noev.handle
        )
        self.assertEqual(r_noev["state"], "HALTED_UNRESOLVED_FINANCIAL")

        # D1 Real OS subprocess SIGKILL interruption mid-dispatch -> recovers as UNRESOLVED safely!
        d_sig = self.tmp / "crash-real-sigkill"
        p_sig = _prospective_from(self._synth_prof, d_sig, authorization_ref="CRASH-SIGKILL-01")
        p_sig_path = self.tmp / "psig.json"
        store.put_json(p_sig_path, p_sig)
        sig_script = (
            "import json, os, signal, sys; from pathlib import Path; "
            "from welp_next import hosted_budget; "
            "p = json.loads(Path(sys.argv[1]).read_text()); "
            "led = hosted_budget.ExpenditureLedger(Path(p['campaign_root'])/'budget', p); "
            "led.reserve('sig-r1', unit_id='advanced-module-01', exchange_kind='advanced_coding', "
            "request_body={'messages':[{'role':'user','content':'hi'}]}, max_completion_tokens=12288); "
            "led.mark_dispatched('sig-r1'); "
            "os.kill(os.getpid(), signal.SIGKILL)"
        )
        env = dict(os.environ, PYTHONPATH=str(self.repo_root))
        kp = subprocess.run([sys.executable, "-B", "-c", sig_script, str(p_sig_path)], env=env, capture_output=True)
        self.assertNotEqual(kp.returncode, 0)
        led_sig = hosted_budget.ExpenditureLedger(d_sig / "budget", p_sig)
        rec_sig = led_sig.recover_after_crash()
        self.assertEqual(rec_sig["actions"][0]["to"], "UNRESOLVED")
        self.assertEqual(rec_sig["state"]["unresolved_ids"], ["sig-r1"])

        # D3: Multi-process shared credit pool with heterogeneous pricing, unresolved exposure,
        # external balance reduction, and recovery of campaign A NEVER releasing campaign B's reservation!
        pool_dir = self.tmp / "shared-pool-d3"
        c_a = self.tmp / "pool-camp-a"
        c_b = self.tmp / "pool-camp-b"
        p_a = _prospective_from(
            self._synth_prof, c_a, authorization_ref="POOL-A",
            campaign_max_usd="0.10", per_request_max_usd="0.05",
            credit_allowance_usd="4.60", protected_reserve_usd="4.50",
            credit_pool_path=str(pool_dir),
        )
        p_b = _prospective_from(
            self._synth_prof, c_b, authorization_ref="POOL-B",
            campaign_max_usd="0.08", per_request_max_usd="0.05",
            credit_allowance_usd="4.60", protected_reserve_usd="4.50",
            credit_pool_path=str(pool_dir),
        )
        p_b["pricing"]["output_per_million"] = "0.75"
        p_a["authorization"]["use_contractual_reservation"] = True
        p_b["authorization"]["use_contractual_reservation"] = True
        store.put_json(self.tmp / "pa.json", p_a)
        store.put_json(self.tmp / "pb.json", p_b)

        # Spawn real OS subprocess for Campaign B holding a DISPATCHED reservation,
        # while Campaign A crashes and recovers -> B's reservation remains intact in pool!
        worker_script = (
            "import json, sys; from pathlib import Path; "
            "from welp_next import hosted_budget; "
            "p = json.loads(Path(sys.argv[1]).read_text()); "
            "led = hosted_budget.ExpenditureLedger(Path(p['campaign_root'])/'budget', p); "
            "t = led.reserve(sys.argv[2], unit_id='u1', exchange_kind='advanced_coding', "
            "request_body={'messages':[{'role':'user','content':'hi'}]}, max_completion_tokens=12288); "
            "led.mark_dispatched(sys.argv[2]); "
            "print(json.dumps(t))"
        )
        env = dict(os.environ, PYTHONPATH=str(self.repo_root))
        pb_res = subprocess.run(
            [sys.executable, "-B", "-c", worker_script, str(self.tmp / "pb.json"), "b-res-1"],
            capture_output=True, text=True, env=env, check=True,
        )
        pa_res = subprocess.run(
            [sys.executable, "-B", "-c", worker_script, str(self.tmp / "pa.json"), "a-res-1"],
            capture_output=True, text=True, env=env, check=True,
        )
        self.assertTrue(json.loads(pb_res.stdout)["reserved_usd"])
        self.assertTrue(json.loads(pa_res.stdout)["reserved_usd"])

        # Campaign A runs recover_after_crash -> marks a-res-1 UNRESOLVED, MUST NOT touch b-res-1!
        led_a = hosted_budget.ExpenditureLedger(c_a / "budget", p_a)
        led_a.recover_after_crash()
        pst = hosted_budget.reconstruct_credit_pool(pool_dir / "pool-ledger.jsonl", p_b["authorization"])
        self.assertEqual(pst["entries"][f"{c_a.name}::a-res-1"]["status"], "UNRESOLVED")
        self.assertEqual(pst["entries"][f"{c_b.name}::b-res-1"]["status"], "DISPATCHED")

        # External balance reduction tightens pool remaining spendable immediately across campaigns!
        led_a.record_external_balance_observation("4.52", observed_by="operator", note="external spend")
        pst2 = hosted_budget.reconstruct_credit_pool(pool_dir / "pool-ledger.jsonl", p_b["authorization"])
        self.assertLessEqual(Decimal(pst2["pool_remaining_spendable_usd"]), Decimal("0.02"))
        # Campaign B (which didn't record 4.52 locally) is blocked by shared pool_limit_exceeded!
        led_b = hosted_budget.ExpenditureLedger(c_b / "budget", p_b)
        with self.assertRaises(policy.CheckError) as ctx_pool:
            led_b.reserve(
                "b-res-2", unit_id="u2", exchange_kind="advanced_coding",
                request_body={"messages": [{"role": "user", "content": "hi"}]}, max_completion_tokens=12288,
            )
        self.assertIn("pool_limit_exceeded", str(ctx_pool.exception))

        # D4: Normalized duplicate authorization_ref & stale copied pre-spend authorization rejected!
        p_norm = _prospective_from(
            self._synth_prof, self.tmp / "d4-norm",
            authorization_ref=f"  {self._synth_prof['authorization']['authorization_ref'].lower()}  ",
        )
        with self.assertRaises(policy.CheckError) as ctx_d4n:
            hosted_advanced.plan_hosted_advanced(p_norm, source_baseline_campaign=self._synth_base)
        self.assertIn("cannot reuse historical baseline authorization_ref", str(ctx_d4n.exception))

        p_copy_stale = copy.deepcopy(self._synth_prof)
        p_copy_stale["campaign_id"] = "d4-stale-copy"
        p_copy_stale["profile_id"] = "d4-stale-copy-p"
        p_copy_stale["campaign_root"] = str(self.tmp / "d4-stale-copy")
        p_copy_stale["authorization"]["authorization_ref"] = "ONLY-CHANGED-REF"
        with self.assertRaises(policy.CheckError) as ctx_d4s:
            hosted_advanced.plan_hosted_advanced(p_copy_stale, source_baseline_campaign=self._synth_base)
        self.assertIn("stale pre-spend historical credit_allowance_usd", str(ctx_d4s.exception))

    # ------------------------------------------------------------------
    # Areas E & F: Combined Multi-Section Matrix, Exporter Attribution & CLI
    # ------------------------------------------------------------------
    def test_area_e_f_combined_multisection_matrix_exporter_attribution_and_cli(self):
        assert self._offline_base and self._offline_prof
        with isolated_portable_fixture_context():
            rev_base = self.tmp / "base-rev.txt"
            rev_base.write_text("Owner private scientific acceptance of offline baseline.\n", encoding="utf-8")
            base_acc = hosted_publication.prepare_hosted_acceptance_receipt(
                self._offline_base, reviewed_at="2026-12-30",
                basis="Accepted baseline.", review_source=rev_base,
            )
            adv_camp, _ = _make_offline_recorded_advanced(
                self._offline_base, self._offline_prof, base_acc, rev_base,
                self.tmp / "adv-coding-e", authorization_ref="E-ADV-01",
            )
            rev_adv = self.tmp / "adv-rev.txt"
            rev_adv.write_text("Owner scientific acceptance of Advanced Coding.\n", encoding="utf-8")
            adv_acc = hosted_publication.prepare_hosted_advanced_acceptance_receipt(
                adv_camp, reviewed_at="2026-12-30",
                basis="Accepted Advanced Coding.", review_source=rev_adv,
                source_baseline_campaign=self._offline_base,
                source_acceptance=base_acc, source_review_source=rev_base,
            )

            b_disc = _make_baseline_disclosure_bundle(self.tmp / "b_disc", self._offline_base, base_acc, rev_base)
            a_disc = _make_advanced_disclosure_bundle(
                self.tmp / "a_disc", adv_camp, adv_acc, rev_adv,
                source_baseline_campaign=self._offline_base,
                source_acceptance=base_acc, source_review_source=rev_base,
            )

            # E2 Case 4: Combined authorized baseline + authorized Advanced Coding -> PUBLICATION_READY!
            comb_out = self.tmp / "combined-public.json"
            # ATT114 Stage A3: Separate per-section disclosures alone MUST FAIL CLOSED for multi-section PUBLICATION_READY!
            with self.assertRaises(policy.CheckError) as ctx_bypass:
                hosted_publication.export_hosted_combined_derivative(
                    self._offline_base,
                    include_baseline=True,
                    baseline_acceptance=base_acc,
                    baseline_review_source=rev_base,
                    baseline_disclosure=b_disc["disclosure"],
                    baseline_authorization_source=b_disc["auth_src"],
                    baseline_rights_record=b_disc["rights_record"],
                    advanced_sections=[{
                        "section": "hosted-advanced-coding",
                        "campaign_root": adv_camp,
                        "acceptance": adv_acc,
                        "review_source": rev_adv,
                        "disclosure": a_disc["disclosure"],
                        "authorization_source": a_disc["auth_src"],
                        "rights_record": a_disc["rights_record"],
                    }],
                )
            self.assertIn("combined_disclosure", str(ctx_bypass.exception))

            # Explicit combined_disclosure bound via prepare_hosted_combined_disclosure_preview authorizes PUBLICATION_READY!
            def _make_combined_auth(work_dir: Path, *, include_pricing: bool = True, include_supp: bool = False):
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
                hold_obj = {
                    "hold_class": "QUALIFICATION_PRIVATE_HOLD",
                    "reason": "Initial private qualification hold.",
                    "resolution_basis": "Owner approved combined derivative after review.",
                }
                b_scope = None
                a_scope = None
                if not include_pricing:
                    b_scope = hosted_publication._default_disclosure_scope()
                    b_scope["include_pricing_and_expenditure"] = False
                    b_scope["authorized_public_fields"] = [f for f in b_scope["authorized_public_fields"] if f != "financial"]
                    a_scope = hosted_publication._default_advanced_disclosure_scope()
                    a_scope["include_pricing_and_expenditure"] = False
                    a_scope["authorized_public_fields"] = [f for f in a_scope["authorized_public_fields"] if f != "financial"]
                adv_entry = {
                    "section": "hosted-advanced-coding",
                    "campaign_root": adv_camp,
                    "acceptance": adv_acc,
                    "review_source": rev_adv,
                }
                if a_scope is not None:
                    adv_entry["disclosure_scope"] = a_scope
                prep = hosted_publication.prepare_hosted_combined_disclosure_preview(
                    self._offline_base,
                    include_baseline=True,
                    baseline_acceptance=base_acc,
                    baseline_review_source=rev_base,
                    baseline_scope=b_scope,
                    advanced_sections=[adv_entry],
                    rights_record=rr_path,
                    rights_review=rr,
                    original_hold=hold_obj,
                    authorized_at="2026-12-30",
                    authorization_basis="Owner authorizes combined baseline + coding publication.",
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
                return {
                    "disclosure": draft,
                    "auth_src": auth_src,
                    "rights_record": rr_path,
                    "b_scope": b_scope,
                    "adv_entry": adv_entry,
                }

            c_auth = _make_combined_auth(self.tmp / "c_auth_full", include_pricing=True)
            comb = hosted_publication.export_hosted_combined_derivative(
                self._offline_base,
                include_baseline=True,
                baseline_acceptance=base_acc,
                baseline_review_source=rev_base,
                advanced_sections=[c_auth["adv_entry"]],
                combined_disclosure=c_auth["disclosure"],
                combined_authorization_source=c_auth["auth_src"],
                combined_rights_record=c_auth["rights_record"],
                destination=comb_out,
            )
            self.assertEqual(comb["disposition"], "PUBLICATION_READY")
            self.assertEqual(comb["included_sections"], ["hosted-baseline", "hosted-advanced-coding"])
            self.assertEqual(len(comb["hosted_sections"]), 2)
            # Strict denominator separation: 58 baseline capabilities and 3 coding tasks NEVER pooled!
            self.assertEqual(comb["hosted_sections"][0]["capability_totals"]["capability_identities"], 58)
            self.assertEqual(comb["hosted_sections"][1]["totals"]["planned"], 3)
            self.assertIn("hosted-baseline", comb["financial_by_section"])
            self.assertIn("hosted-advanced-coding", comb["financial_by_section"])

            # Verify combined derivative cleanly
            cver = hosted_publication.verify_hosted_combined_derivative(
                self._offline_base, comb_out,
                include_baseline=True,
                baseline_acceptance=base_acc,
                baseline_review_source=rev_base,
                advanced_sections=[c_auth["adv_entry"]],
                combined_disclosure=c_auth["disclosure"],
                combined_authorization_source=c_auth["auth_src"],
                combined_rights_record=c_auth["rights_record"],
            )
            self.assertTrue(cver["verified"])
            self.assertEqual(cver["derivative_envelope_sha256"], comb["derivative_envelope_sha256"])

            # Area F: Deleting or altering derivative_prepared_by AFTER export -> REJECTED!
            for tamper_kind in ("mutate_source_sha", "delete_dpb"):
                with self.subTest(tamper_kind=tamper_kind):
                    t_doc = copy.deepcopy(comb)
                    if tamper_kind == "mutate_source_sha":
                        t_doc["implementation_attribution"]["derivative_prepared_by"]["source_sha256"] = "9" * 64
                    else:
                        del t_doc["implementation_attribution"]["derivative_prepared_by"]
                    t_path = self.tmp / f"comb-tamper-{tamper_kind}.json"
                    store.put_json(t_path, t_doc)
                    with self.assertRaises(policy.CheckError):
                        hosted_publication.verify_hosted_combined_derivative(
                            self._offline_base, t_path,
                            include_baseline=True,
                            baseline_acceptance=base_acc,
                            baseline_review_source=rev_base,
                            advanced_sections=[c_auth["adv_entry"]],
                            combined_disclosure=c_auth["disclosure"],
                            combined_authorization_source=c_auth["auth_src"],
                            combined_rights_record=c_auth["rights_record"],
                        )

            # E2 Case 3: Privately accepted baseline (include_baseline=False) + authorized Advanced Coding!
            adv_only = hosted_publication.export_hosted_combined_derivative(
                self._offline_base,
                include_baseline=False,
                baseline_acceptance=base_acc,
                baseline_review_source=rev_base,
                advanced_sections=[{
                    "section": "hosted-advanced-coding",
                    "campaign_root": adv_camp,
                    "acceptance": adv_acc,
                    "review_source": rev_adv,
                    "disclosure": a_disc["disclosure"],
                    "authorization_source": a_disc["auth_src"],
                    "rights_record": a_disc["rights_record"],
                }],
            )
            self.assertEqual(adv_only["disposition"], "PUBLICATION_READY")
            self.assertEqual(adv_only["included_sections"], ["hosted-advanced-coding"])
            self.assertFalse(adv_only["source_baseline_provenance"]["baseline_publicly_disclosed"])
            self.assertNotIn("hosted-baseline", adv_only["financial_by_section"])

            # E2 Case 5 & 8: Conflicting authority (authorized baseline + held Advanced Coding) -> FAIL CLOSED!
            with self.assertRaises(policy.CheckError) as ctx_conf:
                hosted_publication.export_hosted_combined_derivative(
                    self._offline_base,
                    include_baseline=True,
                    baseline_acceptance=base_acc,
                    baseline_review_source=rev_base,
                    baseline_disclosure=b_disc["disclosure"],
                    baseline_authorization_source=b_disc["auth_src"],
                    baseline_rights_record=b_disc["rights_record"],
                    advanced_sections=[{
                        "section": "hosted-advanced-coding",
                        "campaign_root": adv_camp,
                        "acceptance": adv_acc,
                        "review_source": rev_adv,
                    }],
                )
            self.assertIn("conflicting disclosure authority", str(ctx_conf.exception))

            # E2 Case 6: Held baseline + held Advanced -> ACCEPTED_PRIVATE / NOT_FOR_PUBLICATION!
            held_comb = hosted_publication.export_hosted_combined_derivative(
                self._offline_base,
                include_baseline=True,
                baseline_acceptance=base_acc,
                baseline_review_source=rev_base,
                advanced_sections=[{
                    "section": "hosted-advanced-coding",
                    "campaign_root": adv_camp,
                    "acceptance": adv_acc,
                    "review_source": rev_adv,
                }],
            )
            self.assertEqual(held_comb["disposition"], "NOT_FOR_PUBLICATION")
            self.assertEqual(held_comb["publication_state"], "ACCEPTED_PRIVATE")

            # E2 Case 7: Incomplete/unfinalized Advanced continuation -> FAIL CLOSED!
            incomp_camp, _ = _make_offline_recorded_advanced(
                self._offline_base, self._offline_prof, base_acc, rev_base,
                self.tmp / "adv-incomp", authorization_ref="E-ADV-INCOMP", finalize=False,
            )
            with self.assertRaises(policy.CheckError):
                hosted_publication.export_hosted_combined_derivative(
                    self._offline_base,
                    include_baseline=True,
                    baseline_acceptance=base_acc,
                    baseline_review_source=rev_base,
                    advanced_sections=[{"section": "hosted-advanced-coding", "campaign_root": incomp_camp}],
                )

            # E2 Case 9 & 10: Pricing withheld + supplemental withheld
            c_noprice = _make_combined_auth(self.tmp / "c_auth_np", include_pricing=False)
            comb_np = hosted_publication.export_hosted_combined_derivative(
                self._offline_base,
                include_baseline=True,
                baseline_acceptance=base_acc,
                baseline_review_source=rev_base,
                baseline_scope=c_noprice["b_scope"],
                advanced_sections=[c_noprice["adv_entry"]],
                combined_disclosure=c_noprice["disclosure"],
                combined_authorization_source=c_noprice["auth_src"],
                combined_rights_record=c_noprice["rights_record"],
            )
            self.assertEqual(comb_np["disposition"], "PUBLICATION_READY")
            self.assertNotIn("hosted-baseline", comb_np["financial_by_section"])
            self.assertNotIn("hosted-advanced-coding", comb_np["financial_by_section"])
            self.assertNotIn("supplemental_evidence", comb_np)

        # E4: Real subprocess CLI tests (synthetic campaign end-to-end CLI without any monkey-patching!)
        assert self._synth_base and self._synth_prof
        cli_adv = self.tmp / "cli-subproc-adv"
        cli_prof = _prospective_from(self._synth_prof, cli_adv, authorization_ref="CLI-SUB-01")
        cli_prof_path = self.tmp / "cli-sub-prof.json"
        store.put_json(cli_prof_path, cli_prof)
        p_plan = _run_cli_subprocess([
            "hosted", "advanced-plan",
            "--profile", str(cli_prof_path),
            "--source-baseline", str(self._synth_base),
            "--json",
        ], self.repo_root)
        self.assertEqual(p_plan.returncode, 0, p_plan.stderr + p_plan.stdout)
        pdoc = json.loads(p_plan.stdout)
        self.assertEqual(pdoc["methodology"], "hosted-coding-advanced/1")
        self.assertIn("combined_nominal_contractual_max_usd", pdoc["financial_plan"])
        self.assertIn("context_admission", pdoc)

        # Execute synthetic advanced section, then validate & export held derivative via REAL CLI subprocess!
        eng_cli = MockHostedEngine(persona="mock-nipux-diffusion", coding_mode="pass", exposed_revision="rev-2026-12-30-a")
        cp_cli = hosted_transport.CredentialProvider(memory_secrets={cli_prof["credentials"]["ref"]: CANARY_SECRET})
        hosted_advanced.run_hosted_advanced(
            cli_prof, source_baseline_campaign=self._synth_base, credential_provider=cp_cli, inprocess_handler=eng_cli.handle
        )
        hosted_advanced.report_hosted_advanced(cli_adv)

        p_val = _run_cli_subprocess([
            "hosted", "advanced-validate",
            "--campaign", str(cli_adv),
            "--source-baseline", str(self._synth_base),
            "--json",
        ], self.repo_root)
        self.assertEqual(p_val.returncode, 0, p_val.stderr + p_val.stdout)
        vdoc = json.loads(p_val.stdout)
        self.assertTrue(vdoc["verified"])
        self.assertTrue(vdoc["oracle_independently_executed"])

        # Real CLI held default export for advanced section + destination-inside-campaign rejection!
        held_out = self.tmp / "cli-adv-held.json"
        p_exp = _run_cli_subprocess([
            "hosted", "export",
            "--campaign", str(cli_adv),
            "--section", "hosted-advanced-coding",
            "-o", str(held_out),
            "--json",
        ], self.repo_root)
        self.assertEqual(p_exp.returncode, 0, p_exp.stderr + p_exp.stdout)
        edoc = json.loads(p_exp.stdout)
        self.assertEqual(edoc["disposition"], "NOT_FOR_PUBLICATION")
        self.assertEqual(edoc["publication_state"], "HELD_PRIVATE")

        p_bad_dest = _run_cli_subprocess([
            "hosted", "export",
            "--campaign", str(cli_adv),
            "--section", "hosted-advanced-coding",
            "-o", str(cli_adv / "inside-bad.json"),
            "--json",
        ], self.repo_root)
        self.assertNotEqual(p_bad_dest.returncode, 0)

    # ------------------------------------------------------------------
    # Area H: Exact Financial Planning Arithmetic & Ceiling Semantics
    # ------------------------------------------------------------------
    def test_area_h_financial_planning_arithmetic_and_ceiling_semantics(self):
        assert self._synth_base and self._synth_prof
        # Nipux historical planning assumptions:
        # 262,144 combined context, $0.10/1M input, $0.01/1M cached, $0.50/1M output inclusive reasoning
        pricing = {
            "schedule_version": "nipux-hist-planning",
            "effective_date": "2026-12-29",
            "currency": "USD",
            "provenance": "PROVIDER_REPORTED",
            "input_per_million": "0.10",
            "cached_input_per_million": "0.01",
            "output_per_million": "0.50",
            "reasoning_billing": "included_in_completion",
            "documented_combined_context_tokens": 262144,
        }
        dummy_req = {"model": "blitz-1", "messages": [{"role": "user", "content": "x"}]}
        b_code = hosted_budget.compute_worst_case_reserve(pricing, dummy_req, max_completion_tokens=12288)
        b_probe = hosted_budget.compute_worst_case_reserve(pricing, dummy_req, max_completion_tokens=64)

        self.assertEqual(b_code["contractual_ceiling_usd"], "0.0311296")
        self.assertEqual(b_probe["contractual_ceiling_usd"], "0.02624")
        three_coding = Decimal(b_code["contractual_ceiling_usd"]) * 3
        four_total = three_coding + Decimal(b_probe["contractual_ceiling_usd"])
        self.assertEqual(hosted_budget.format_usd(three_coding), "0.0933888")
        self.assertEqual(hosted_budget.format_usd(four_total), "0.1196288")

        # Verify plan_hosted_advanced distinguishes spending ceiling vs guaranteed nominal completion coverage!
        p_008 = _prospective_from(
            self._synth_prof, self.tmp / "plan-008", authorization_ref="PLAN-008",
            campaign_max_usd="0.08", per_request_max_usd="0.035",
            credit_allowance_usd="4.60", protected_reserve_usd="4.50", max_requests=6,
        )
        p_008["pricing"] = copy.deepcopy(pricing)
        plan_008 = hosted_advanced.plan_hosted_advanced(p_008, source_baseline_campaign=self._synth_base)
        self.assertEqual(plan_008["financial_plan"]["max_single_request_contractual_usd"], "0.0311296")
        self.assertEqual(plan_008["financial_plan"]["combined_nominal_contractual_max_usd"], "0.0933888")
        self.assertFalse(plan_008["financial_plan"]["guaranteed_nominal_completion_coverage"])

        p_012 = _prospective_from(
            self._synth_prof, self.tmp / "plan-012", authorization_ref="PLAN-012",
            campaign_max_usd="0.12", per_request_max_usd="0.035",
            credit_allowance_usd="4.65", protected_reserve_usd="4.50", max_requests=6,
        )
        p_012["pricing"] = copy.deepcopy(pricing)
        plan_012 = hosted_advanced.plan_hosted_advanced(p_012, source_baseline_campaign=self._synth_base)
        self.assertEqual(plan_012["financial_plan"]["combined_nominal_contractual_max_usd"], "0.0933888")
        self.assertTrue(plan_012["financial_plan"]["guaranteed_nominal_completion_coverage"])
        self.assertEqual(plan_012["financial_plan"]["contingency_requests"], 3)


if __name__ == "__main__":
    unittest.main()
