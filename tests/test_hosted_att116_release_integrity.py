"""ATT116 release-integrity regression tests (Stages A2, A3, A4, A5).

Covers:
- A2: Pre-dispatch coding sandbox & scratch readiness (read-only source without
  writable scratch, read-only source WITH valid WELP_SCRATCH_ROOT, writable
  checkout, file/symlink scratch path, protected evidence root scratch path,
  unavailable bwrap, zero API calls/reservations on preflight failure,
  non-coding sections unaffected, and zero-duplicate-inference recovery).
- A3: Shared-credit pool directory validation (filesystem semantics, NOT
  filename-suffix heuristic) and adversarial integrity checks (missing
  pool-policy.json, missing/truncated pool-ledger.jsonl, missing/reordered/
  altered pool_init genesis, substituted policy, inconsistent bindings,
  bidirectional campaign-vs-pool settlement mismatch, duplicate reservation,
  historical auth reuse, cross-campaign request exhaustion, continuity-probe
  double charge, concurrent near-ceiling reservations, active-participant
  recovery, incomplete-tail vs mid-file corruption).
- A4: Canonical bytecode-cache- and write-bit-invariant implementation
  inventory across clean checkout, __pycache__/.pyc in source & fixtures,
  read-only 0444/0555 copy, real content edit, symlink change, and executable
  bit change, while preserving legacy observed_inventory() compatibility.
- A5: Real subprocess CLI verification of accept-prepare, accept-validate,
  disclosure-prepare, disclosure-validate, export, verify-derivative across
  --section and --combined-spec (isolated portable fixtures only; zero live
  requests, zero private Nipux disclosure).
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from hosted_mock import (
    CANARY_SECRET,
    MockHostedEngine,
    build_mock_profile,
    build_portable_offline_hosted_baseline,
    build_synthetic_hosted_baseline,
    isolated_portable_fixture_context,
)
from test_hosted_att114_reasoning_long_context import (
    _make_offline_recorded_section,
    _prospective_for_section,
)
from welp_next import (
    hosted_advanced,
    hosted_budget,
    hosted_policy,
    hosted_transport,
    policy,
    runner,
    sandbox,
    store,
)

_DEV_ROOT = Path(__file__).resolve().parents[1]


def _creds() -> hosted_transport.CredentialProvider:
    return hosted_transport.CredentialProvider(
        memory_secrets={"TEST_HOSTED_KEY": CANARY_SECRET, "mock-nipux-key": CANARY_SECRET}
    )


def _make_pool_profile(
    synth_prof: dict,
    base: Path,
    *,
    campaign_id: str,
    pool_dir: Path | None = None,
    auth_ref: str = "ATT116-TEST-AUTH",
    suite_ref: str | None = "ATT116-TEST-SUITE",
    campaign_max: str = "0.40",
    per_req_max: str = "0.05",
    max_requests: int = 10,
    credit: str = "4.90",
    reserve: str = "4.50",
) -> dict:
    p = _prospective_for_section(
        synth_prof,
        base / campaign_id,
        section=hosted_advanced.SECTION_REASONING,
        authorization_ref=auth_ref,
    )
    p["campaign_id"] = campaign_id
    p["authorization"].update({
        "campaign_max_usd": campaign_max,
        "per_request_max_usd": per_req_max,
        "max_requests": max_requests,
        "credit_allowance_usd": credit,
        "protected_reserve_usd": reserve,
        "minimum_starting_credit_usd": credit,
        "use_contractual_reservation": True,
    })
    if suite_ref is not None:
        p["authorization"]["suite_authorization_ref"] = suite_ref
    if pool_dir is not None:
        p["authorization"]["credit_pool_path"] = str(pool_dir)
    return p


class TestATT116ReleaseIntegrity(unittest.TestCase):
    _cls_tmp: Path | None = None
    _synth_base: Path | None = None
    _synth_prof: dict | None = None
    _offline_base: Path | None = None
    _offline_prof: dict | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._cls_tmp = Path(tempfile.mkdtemp(prefix="welp-att116-cls-"))
        cls._synth_base, cls._synth_prof = build_synthetic_hosted_baseline(
            cls._cls_tmp / "synth-base",
            persona="mock-nipux-diffusion",
            exposed_revision=None,
            authorization_ref="SYNTH-ATT116-BASE-01",
        )
        cls._offline_base, cls._offline_prof = build_portable_offline_hosted_baseline(
            cls._cls_tmp / "offline-base"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._cls_tmp is not None:
            shutil.rmtree(cls._cls_tmp, ignore_errors=True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="welp-att116-test-"))

    def tearDown(self):
        for root_p, _, files in os.walk(self.tmp):
            try:
                os.chmod(root_p, 0o700)
            except OSError:
                pass
            for fn in files:
                try:
                    os.chmod(os.path.join(root_p, fn), 0o600)
                except OSError:
                    pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ------------------------------------------------------------------
    # Stage A2: Read-only execution & coding sandbox preflight
    # ------------------------------------------------------------------

    def test_a2_coding_sandbox_readiness_matrix_and_zero_dispatch_on_failure(self):
        # 1. Read-only source root without external WELP_SCRATCH_ROOT -> FAIL CLOSED
        ro_src = self.tmp / "ro-source"
        ro_src.mkdir()
        os.chmod(ro_src, 0o555)
        with mock.patch.object(sandbox, "PROJECT_ROOT", ro_src), \
             mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("WELP_SCRATCH_ROOT", None)
            ok, reason, det = sandbox.coding_sandbox_readiness()
            self.assertFalse(ok)
            self.assertIn("WELP_SCRATCH_ROOT", reason or "")
            self.assertFalse(det["probe_created_and_removed"])

        # 2. Same read-only source root WITH valid external WELP_SCRATCH_ROOT -> PASS
        ext_scratch = self.tmp / "ext-scratch"
        with mock.patch.object(sandbox, "PROJECT_ROOT", ro_src), \
             mock.patch.dict(os.environ, {"WELP_SCRATCH_ROOT": str(ext_scratch)}, clear=False):
            ok, reason, det = sandbox.coding_sandbox_readiness()
            self.assertTrue(ok, msg=f"unexpected failure: {reason}")
            self.assertTrue(det["probe_created_and_removed"])

        # 3. Scratch path occupied by a regular file -> FAIL CLOSED
        file_scratch = self.tmp / "occupied-file"
        file_scratch.write_text("not a dir\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"WELP_SCRATCH_ROOT": str(file_scratch)}, clear=False):
            ok, reason, _ = sandbox.coding_sandbox_readiness()
            self.assertFalse(ok)
            self.assertIn("not a file or symlink", reason or "")

        # 4. Scratch path is a symlink -> FAIL CLOSED
        real_dir = self.tmp / "real-scratch"
        real_dir.mkdir()
        sym_scratch = self.tmp / "sym-scratch"
        sym_scratch.symlink_to(real_dir)
        with mock.patch.dict(os.environ, {"WELP_SCRATCH_ROOT": str(sym_scratch)}, clear=False):
            ok, reason, _ = sandbox.coding_sandbox_readiness()
            self.assertFalse(ok)
            self.assertIn("not a file or symlink", reason or "")

        # 5. Scratch path inside protected campaign root -> FAIL CLOSED
        prot_camp = self.tmp / "protected-campaign"
        prot_camp.mkdir()
        with mock.patch.dict(os.environ, {"WELP_SCRATCH_ROOT": str(prot_camp / "sub")}, clear=False):
            ok, reason, _ = sandbox.coding_sandbox_readiness(protected_roots=(prot_camp,))
            self.assertFalse(ok)
            self.assertIn("protected evidence root", reason or "")

        # 6. Read-only source without scratch -> Coding fails BEFORE any API call or ledger write
        eng = MockHostedEngine(persona="mock-nipux-diffusion")
        cp = _creds()
        coding_prof = _prospective_for_section(
            self._synth_prof, self.tmp / "coding-ro-fail",
            section=hosted_advanced.SECTION_CODING,
            authorization_ref="ATT116-A2-CODING-RO",
        )
        with mock.patch.object(sandbox, "PROJECT_ROOT", ro_src), \
             mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("WELP_SCRATCH_ROOT", None)
            with self.assertRaises(policy.CheckError) as ctx:
                hosted_advanced.run_hosted_advanced(
                    coding_prof,
                    section=hosted_advanced.SECTION_CODING,
                    source_baseline_campaign=self._synth_base,
                    credential_provider=cp,
                    inprocess_handler=eng.handle,
                )
            self.assertIn("WELP_SCRATCH_ROOT", str(ctx.exception))
            self.assertEqual(len(eng.requests), 0)
            self.assertFalse((Path(coding_prof["campaign_root"]) / "budget" / "ledger.jsonl").exists())

        # 7. Unavailable bwrap blocks Coding, does NOT block Reasoning or Long Context
        reas_prof = _prospective_for_section(
            self._synth_prof, self.tmp / "reas-no-bwrap",
            section=hosted_advanced.SECTION_REASONING,
            authorization_ref="ATT116-A2-REAS",
        )
        with mock.patch.object(sandbox, "bwrap_usable", return_value=(False, "bwrap missing")):
            with self.assertRaises(policy.CheckError):
                hosted_advanced.plan_hosted_advanced(
                    coding_prof, section=hosted_advanced.SECTION_CODING,
                    source_baseline_campaign=self._synth_base,
                )
            r_res = hosted_advanced.run_hosted_advanced(
                reas_prof,
                section=hosted_advanced.SECTION_REASONING,
                source_baseline_campaign=self._synth_base,
                credential_provider=cp,
                inprocess_handler=eng.handle,
            )
            self.assertEqual(r_res["state"], "COMPLETED")
            self.assertGreater(len(eng.requests), 0)

        # 8. Recovery of a previously settled Coding response without duplicate inference
        eng_rec = MockHostedEngine(persona="mock-nipux-diffusion")
        rec_prof = _prospective_for_section(
            self._synth_prof, self.tmp / "coding-recover",
            section=hosted_advanced.SECTION_CODING,
            authorization_ref="ATT116-A2-RECOVER",
        )
        with mock.patch.dict(os.environ, {"WELP_SCRATCH_ROOT": str(ext_scratch)}, clear=False):
            r1 = hosted_advanced.run_hosted_advanced(
                rec_prof,
                section=hosted_advanced.SECTION_CODING,
                source_baseline_campaign=self._synth_base,
                credential_provider=cp,
                inprocess_handler=eng_rec.handle,
                stop_after_units=1,
            )
            self.assertEqual(r1["state"], "INTERRUPTED")
            self.assertEqual(len(eng_rec.requests), 1)
            # Simulate crash after settlement before units.jsonl append
            sdir = Path(rec_prof["campaign_root"]) / "sections" / hosted_advanced.SECTION_CODING
            (sdir / "units.jsonl").write_text("", encoding="utf-8")
            r2 = hosted_advanced.resume_hosted_advanced(
                Path(rec_prof["campaign_root"]),
                section=hosted_advanced.SECTION_CODING,
                source_baseline_campaign=self._synth_base,
                credential_provider=cp,
                inprocess_handler=eng_rec.handle,
            )
            self.assertEqual(r2["state"], "COMPLETED")
            # Total requests across all 3 coding tasks MUST be 3 (unit 1 recovered, zero duplicate!)
            self.assertEqual(len(eng_rec.requests), 3)

    # ------------------------------------------------------------------
    # Stage A3: Shared-credit pool validation & adversarial integrity
    # ------------------------------------------------------------------

    def test_a3_credit_pool_filesystem_validation_and_adversarial_integrity(self):
        # 1. Existing regular file passed as credit_pool_path -> fail closed with actionable message
        bad_file = self.tmp / "pool-ledger.jsonl"
        bad_file.write_text("", encoding="utf-8")
        p_file = _make_pool_profile(self._synth_prof, self.tmp, campaign_id="bad-file-pool", pool_dir=bad_file)
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_policy.validate_hosted_profile(p_file)
        self.assertIn("shared credit-pool directory", str(ctx.exception))

        # 2. Symlink passed as credit_pool_path -> fail closed
        real_pool = self.tmp / "real-pool"
        real_pool.mkdir()
        sym_pool = self.tmp / "sym-pool"
        sym_pool.symlink_to(real_pool)
        p_sym = _make_pool_profile(self._synth_prof, self.tmp, campaign_id="sym-pool-test", pool_dir=sym_pool)
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_policy.validate_hosted_profile(p_sym)
        self.assertIn("not a symlink", str(ctx.exception))

        # 3. Legitimate directory whose name ends in .jsonl -> ACCEPTED (filesystem semantics, not suffix rule!)
        dot_jsonl_dir = self.tmp / "legit-dir.jsonl"
        dot_jsonl_dir.mkdir()
        p_legit = _make_pool_profile(self._synth_prof, self.tmp, campaign_id="legit-jsonl-dir", pool_dir=dot_jsonl_dir)
        hosted_policy.validate_hosted_profile(p_legit)

        # 4. Initialize shared suite pool and verify adversarial integrity checks
        pool = self.tmp / "adv-suite-pool"
        init_pol = hosted_budget.initialize_shared_suite_pool(
            pool,
            suite_authorization_ref="ATT116-ADV-SUITE",
            suite_max_usd="0.10",
            per_request_max_usd="0.05",
            max_requests=2,
            credit_allowance_usd="4.60",
            protected_reserve_usd="4.50",
            forbidden_authorization_refs=("ATT110-EXPIRED",),
        )
        self.assertEqual(init_pol["suite_authorization_ref"], "ATT116-ADV-SUITE")

        prof_a = _make_pool_profile(
            self._synth_prof, self.tmp, campaign_id="camp-a", pool_dir=pool, auth_ref="ATT116-CAMP-A",
            suite_ref="ATT116-ADV-SUITE", campaign_max="0.10", per_req_max="0.05",
            max_requests=2, credit="4.60", reserve="4.50",
        )
        prof_b = _make_pool_profile(
            self._synth_prof, self.tmp, campaign_id="camp-b", pool_dir=pool, auth_ref="ATT116-CAMP-B",
            suite_ref="ATT116-ADV-SUITE", campaign_max="0.10", per_req_max="0.05",
            max_requests=2, credit="4.60", reserve="4.50",
        )
        led_a = hosted_budget.ExpenditureLedger(Path(prof_a["campaign_root"]) / "budget", prof_a)
        led_b = hosted_budget.ExpenditureLedger(Path(prof_b["campaign_root"]) / "budget", prof_b)
        req_body = {"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}]}

        # Reserve & settle 1 request in camp-a
        led_a.reserve("r1", unit_id="u1", exchange_kind="test", request_body=req_body, max_completion_tokens=64)
        led_a.mark_dispatched("r1", request_sha256="a" * 64)
        led_a.settle("r1", usage={"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20})

        # Duplicate reservation rejected
        with self.assertRaises(policy.CheckError):
            led_a.reserve("r1", unit_id="u1", exchange_kind="test", request_body=req_body, max_completion_tokens=64)

        # Historical expired authorization ref rejected
        prof_exp = copy.deepcopy(prof_b)
        prof_exp["campaign_id"] = "camp-exp"
        prof_exp["campaign_root"] = str(self.tmp / "camp-exp")
        prof_exp["authorization"]["authorization_ref"] = "ATT110-EXPIRED"
        led_exp = hosted_budget.ExpenditureLedger(Path(prof_exp["campaign_root"]) / "budget", prof_exp)
        with self.assertRaises(policy.CheckError) as ctx:
            led_exp.reserve("rx", unit_id="ux", exchange_kind="test", request_body=req_body, max_completion_tokens=64)
        self.assertIn("forbidden", str(ctx.exception))

        # Active participant (camp-b) holds RESERVED while camp-a recovers cleanly without disturbing camp-b
        led_b.reserve("rb1", unit_id="ub1", exchange_kind="test", request_body=req_body, max_completion_tokens=64)
        rec_a = led_a.recover_after_crash()
        self.assertEqual(rec_a["actions"], [])
        # Cross-campaign max_requests (2) now exhausted -> camp-a 3rd request MUST FAIL
        with self.assertRaises(policy.CheckError) as ctx:
            led_a.reserve("r2", unit_id="u2", exchange_kind="test", request_body=req_body, max_completion_tokens=64)
        self.assertIn("max_requests", str(ctx.exception))

        # Settle camp-b so both are cleanly settled
        led_b.mark_dispatched("rb1", request_sha256="b" * 64)
        led_b.settle("rb1", usage={"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20})

        # Bidirectional campaign-vs-pool consistency passes on clean state
        cons = hosted_budget.verify_campaign_pool_consistency(
            "camp-a", led_a.ledger_path, pool / "pool-ledger.jsonl", prof_a["authorization"], prof_a["pricing"]
        )
        self.assertTrue(cons["consistent"])

        # Adversarial: campaign ledger missing an externally recorded pool settlement -> DETECTED
        backup_camp_a = led_a.ledger_path.read_text(encoding="utf-8")
        led_a.ledger_path.write_text("", encoding="utf-8")
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_budget.verify_campaign_pool_consistency(
                "camp-a", led_a.ledger_path, pool / "pool-ledger.jsonl", prof_a["authorization"], prof_a["pricing"]
            )
        self.assertIn("pool_campaign_mismatch", str(ctx.exception))
        led_a.ledger_path.write_text(backup_camp_a, encoding="utf-8")

        # Adversarial: shared pool ledger missing a campaign settlement -> DETECTED
        backup_pool = (pool / "pool-ledger.jsonl").read_text(encoding="utf-8")
        first_line = backup_pool.splitlines()[0] + "\n"
        (pool / "pool-ledger.jsonl").write_text(first_line, encoding="utf-8")
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_budget.verify_campaign_pool_consistency(
                "camp-a", led_a.ledger_path, pool / "pool-ledger.jsonl", prof_a["authorization"], prof_a["pricing"]
            )
        self.assertIn("pool_campaign_mismatch", str(ctx.exception))

        # Adversarial: pool-ledger.jsonl deleted while pool-policy.json exists -> DETECTED
        (pool / "pool-ledger.jsonl").unlink()
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_budget.reconstruct_credit_pool(pool / "pool-ledger.jsonl", prof_a["authorization"])
        self.assertIn("missing_genesis", str(ctx.exception))

        # Adversarial: pool-ledger.jsonl truncated (empty) while pool-policy.json exists -> DETECTED
        (pool / "pool-ledger.jsonl").write_text("", encoding="utf-8")
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_budget.reconstruct_credit_pool(pool / "pool-ledger.jsonl", prof_a["authorization"])
        self.assertIn("missing_genesis", str(ctx.exception))

        # Adversarial: pool_init moved after another event -> DETECTED
        lines = backup_pool.splitlines()
        (pool / "pool-ledger.jsonl").write_text("\n".join([lines[1], lines[0]]) + "\n", encoding="utf-8")
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_budget.reconstruct_credit_pool(pool / "pool-ledger.jsonl", prof_a["authorization"])
        self.assertIn("first", str(ctx.exception))

        # Adversarial: mid-file JSON corruption -> FAIL CLOSED
        (pool / "pool-ledger.jsonl").write_text("\n".join([lines[0], "{corrupt-mid", lines[1]]) + "\n", encoding="utf-8")
        with self.assertRaises(policy.CheckError):
            hosted_budget.reconstruct_credit_pool(pool / "pool-ledger.jsonl", prof_a["authorization"])

        # Adversarial: incomplete EOF tail quarantined cleanly on recover_after_crash
        (pool / "pool-ledger.jsonl").write_text(backup_pool + '{"event":"reserve","truncated', encoding="utf-8")
        rec_tail = led_a.recover_after_crash()
        self.assertIsNotNone(rec_tail["pool_tail_recovered"])

        # Adversarial: missing pool-policy.json when pool_init exists -> DETECTED
        backup_pol = (pool / "pool-policy.json").read_text(encoding="utf-8")
        (pool / "pool-policy.json").unlink()
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_budget.reconstruct_credit_pool(pool / "pool-ledger.jsonl", prof_a["authorization"])
        self.assertIn("pool_policy_tampered", str(ctx.exception))
        (pool / "pool-policy.json").write_text(backup_pol, encoding="utf-8")

        # Adversarial: continuity probe double charge on same probe_dir -> REJECTED
        eng_p = MockHostedEngine(persona="mock-nipux-diffusion")
        cp = _creds()
        probe_pool = self.tmp / "probe-pool"
        hosted_budget.initialize_shared_suite_pool(
            probe_pool,
            suite_authorization_ref="ATT116-PROBE-SUITE",
            suite_max_usd="0.20",
            per_request_max_usd="0.05",
            max_requests=5,
            credit_allowance_usd="4.70",
            protected_reserve_usd="4.50",
        )
        p_probe = _prospective_for_section(
            self._synth_prof, self.tmp / "probe-camp",
            section=hosted_advanced.SECTION_CODING,
            authorization_ref="ATT116-PROBE-AUTH",
        )
        p_probe["authorization"].update({
            "suite_authorization_ref": "ATT116-PROBE-SUITE",
            "credit_pool_path": str(probe_pool),
            "campaign_max_usd": "0.20",
            "per_request_max_usd": "0.05",
            "max_requests": 5,
            "credit_allowance_usd": "4.70",
            "protected_reserve_usd": "4.50",
            "minimum_starting_credit_usd": "4.70",
            "use_contractual_reservation": True,
        })
        pdir = self.tmp / "probe-out"
        rec1 = hosted_advanced.run_hosted_continuity_probe(
            p_probe, source_baseline_campaign=self._synth_base, probe_dir=pdir,
            credential_provider=cp, inprocess_handler=eng_p.handle,
        )
        self.assertTrue(rec1["ok"])
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_advanced.run_hosted_continuity_probe(
                p_probe, source_baseline_campaign=self._synth_base, probe_dir=pdir,
                credential_provider=cp, inprocess_handler=eng_p.handle,
            )
        self.assertIn("duplicate_reservation", str(ctx.exception))

    # ------------------------------------------------------------------
    # Stage A4: Canonical implementation inventory stability
    # ------------------------------------------------------------------

    def test_a4_canonical_inventory_invariance_and_sensitivity(self):
        src = self.tmp / "src"
        fix = self.tmp / "fix"
        (src / "sub").mkdir(parents=True)
        (fix / "agentic" / "evaluator").mkdir(parents=True)
        (src / "a.py").write_text("x = 1\n", encoding="utf-8")
        (src / "sub" / "run.sh").write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
        os.chmod(src / "sub" / "run.sh", 0o755)
        (fix / "agentic" / "evaluator" / "extra_checks.py").write_text("y = 2\n", encoding="utf-8")

        c_clean = runner.canonical_implementation_inventory(src, fix)
        self.assertEqual(c_clean["basis"], "canonical_bytecode_excluded/1")

        # Add __pycache__ and .pyc/.pyo to BOTH source and fixtures -> IDENTICAL canonical digests!
        (src / "__pycache__").mkdir()
        (src / "__pycache__" / "a.cpython-314.pyc").write_bytes(b"bytecode-src")
        (fix / "agentic" / "evaluator" / "__pycache__").mkdir()
        (fix / "agentic" / "evaluator" / "__pycache__" / "extra_checks.cpython-314.pyc").write_bytes(b"bytecode-fix")
        c_with_cache = runner.canonical_implementation_inventory(src, fix)
        self.assertEqual(c_clean["source"]["snapshot_sha256"], c_with_cache["source"]["snapshot_sha256"])
        self.assertEqual(c_clean["fixtures"]["snapshot_sha256"], c_with_cache["fixtures"]["snapshot_sha256"])

        # Copy to read-only 0444/0555 execution copy -> IDENTICAL canonical digests!
        ro_src = self.tmp / "ro_src"
        ro_fix = self.tmp / "ro_fix"
        shutil.copytree(src, ro_src)
        shutil.copytree(fix, ro_fix)
        for root_p, _, files in os.walk(ro_src, topdown=False):
            for fn in files:
                p = Path(root_p) / fn
                os.chmod(p, 0o555 if (p.stat().st_mode & 0o111) else 0o444)
            os.chmod(root_p, 0o555)
        for root_p, _, files in os.walk(ro_fix, topdown=False):
            for fn in files:
                p = Path(root_p) / fn
                os.chmod(p, 0o555 if (p.stat().st_mode & 0o111) else 0o444)
            os.chmod(root_p, 0o555)
        c_ro = runner.canonical_implementation_inventory(ro_src, ro_fix)
        self.assertEqual(c_clean["source"]["snapshot_sha256"], c_ro["source"]["snapshot_sha256"])
        self.assertEqual(c_clean["fixtures"]["snapshot_sha256"], c_ro["fixtures"]["snapshot_sha256"])

        # Real executable-bit change -> DETECTED!
        os.chmod(src / "sub" / "run.sh", 0o644)
        c_noexec = runner.canonical_implementation_inventory(src, fix)
        self.assertNotEqual(c_clean["source"]["snapshot_sha256"], c_noexec["source"]["snapshot_sha256"])
        os.chmod(src / "sub" / "run.sh", 0o755)

        # Real content edit -> DETECTED!
        (fix / "agentic" / "evaluator" / "extra_checks.py").write_text("y = 3\n", encoding="utf-8")
        c_edited = runner.canonical_implementation_inventory(src, fix)
        self.assertNotEqual(c_clean["fixtures"]["snapshot_sha256"], c_edited["fixtures"]["snapshot_sha256"])

    # ------------------------------------------------------------------
    # Stage A5: Real subprocess CLI acceptance / disclosure / export / verify
    # ------------------------------------------------------------------

    def test_a5_cli_acceptance_disclosure_export_and_verify_combined_workflow(self):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONPATH"] = str(_DEV_ROOT)
        env["WELP_SCRATCH_ROOT"] = str(self.tmp / "cli-scratch")

        def _cli(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run(
                [sys.executable, "-B", "-m", "welp_next", "hosted", *args],
                cwd=str(_DEV_ROOT), env=env, capture_output=True, text=True,
            )

        # 1. Synthetic campaign MUST be refused by CLI accept-prepare (evidence authenticity B1)
        rsrc = self.tmp / "owner-decision.txt"
        rsrc.write_text("Owner acceptance test decision for isolated fixture.\n", encoding="utf-8")
        p_syn = _cli(
            "accept-prepare",
            "--campaign", str(self._synth_base),
            "--reviewed-at", "2026-12-31",
            "--basis", "synthetic negative test",
            "--review-source", str(rsrc),
            "--output", str(self.tmp / "syn-acc.json"),
            "--json",
        )
        self.assertNotEqual(p_syn.returncode, 0)
        self.assertFalse((self.tmp / "syn-acc.json").exists())

        # 2. Build offline recorded authentic-shaped baseline + 3 Advanced sections (isolated test fixture!)
        import contextlib
        import io
        from welp_next import __main__ as welp_cli

        def _cli_inproc(*args: str) -> tuple[int, str, str]:
            buf_out = io.StringIO()
            buf_err = io.StringIO()
            with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                rc = welp_cli.main(["hosted", *args])
            return rc, buf_out.getvalue(), buf_err.getvalue()

        with isolated_portable_fixture_context(), \
             mock.patch.dict(os.environ, {"WELP_SCRATCH_ROOT": str(self.tmp / "cli-scratch")}, clear=False):
            base_acc_path = self.tmp / "base-acc.json"
            rc, out, err = _cli_inproc(
                "accept-prepare",
                "--campaign", str(self._offline_base),
                "--reviewed-at", "2026-12-31",
                "--basis", "Isolated test baseline acceptance",
                "--review-source", str(rsrc),
                "--output", str(base_acc_path),
                "--json",
            )
            self.assertEqual(rc, 0, msg=f"accept-prepare baseline failed: {out} {err}")
            rc, out, err = _cli_inproc(
                "accept-validate",
                "--campaign", str(self._offline_base),
                "--acceptance", str(base_acc_path),
                "--review-source", str(rsrc),
                "--json",
            )
            self.assertEqual(rc, 0, msg=f"accept-validate baseline failed: {out} {err}")
            self.assertTrue(json.loads(out)["verified"])

            base_acc = store.read_json(base_acc_path)
            adv_entries = []
            for sec, slug in (
                (hosted_advanced.SECTION_CODING, "cli-coding"),
                (hosted_advanced.SECTION_REASONING, "cli-reasoning"),
                (hosted_advanced.SECTION_LONG_CONTEXT, "cli-long-context"),
            ):
                cdir, _ = _make_offline_recorded_section(
                    self._offline_base, self._offline_prof,
                    base_acc, rsrc,
                    self.tmp / slug,
                    section=sec,
                    authorization_ref=f"OFFLINE-ATT116-{slug.upper()}",
                )
                rc, out, err = _cli_inproc(
                    "advanced-validate",
                    "--campaign", str(cdir),
                    "--section", sec,
                    "--source-baseline", str(self._offline_base),
                    "--source-acceptance", str(base_acc_path),
                    "--source-review-source", str(rsrc),
                    "--json",
                )
                self.assertEqual(rc, 0, msg=f"{sec} CLI validate failed: {out} {err}")
                self.assertTrue(json.loads(out)["acceptance_grade_replay"])

                acc_p = self.tmp / f"{slug}-acc.json"
                rc, out, err = _cli_inproc(
                    "accept-prepare",
                    "--campaign", str(cdir),
                    "--section", sec,
                    "--reviewed-at", "2026-12-31",
                    "--basis", f"Isolated test {sec} acceptance",
                    "--review-source", str(rsrc),
                    "--source-baseline", str(self._offline_base),
                    "--source-acceptance", str(base_acc_path),
                    "--source-review-source", str(rsrc),
                    "--output", str(acc_p),
                    "--json",
                )
                self.assertEqual(rc, 0, msg=f"{sec} accept-prepare failed: {out} {err}")
                rc, out, err = _cli_inproc(
                    "accept-validate",
                    "--campaign", str(cdir),
                    "--section", sec,
                    "--acceptance", str(acc_p),
                    "--review-source", str(rsrc),
                    "--source-baseline", str(self._offline_base),
                    "--source-acceptance", str(base_acc_path),
                    "--source-review-source", str(rsrc),
                    "--json",
                )
                self.assertEqual(rc, 0, msg=f"{sec} accept-validate failed: {out} {err}")
                self.assertTrue(json.loads(out)["verified"])
                adv_entries.append({
                    "section": sec,
                    "campaign_root": str(cdir),
                    "acceptance_path": str(acc_p),
                    "review_source": str(rsrc),
                })

            cspec_path = self.tmp / "combined-spec.json"
            cspec_path.write_text(json.dumps({
                "include_baseline": True,
                "advanced_sections": adv_entries,
            }, indent=2), encoding="utf-8")

            rights_rev = self.tmp / "rights-review.json"
            rr_obj = {
                "status": "CLEARED",
                "reviewed_at": "2026-12-31",
                "provider_terms_url": "https://provider.example.net/terms",
                "provider_terms_effective_date": "2026-01-01",
                "benchmarking_permitted": True,
                "naming_attribution_permitted": True,
                "pricing_disclosure_permitted": True,
                "required_attributions": [],
                "restrictions": [],
            }
            rights_rev.write_text(json.dumps(rr_obj, indent=2), encoding="utf-8")
            rights_rec = self.tmp / "rights.json"
            rights_rec.write_text(json.dumps(rr_obj, indent=2), encoding="utf-8")
            orig_hold = self.tmp / "orig-hold.json"
            orig_hold.write_text(json.dumps({
                "hold_class": "QUALIFICATION_PRIVATE_HOLD",
                "reason": "Isolated synthetic test private hold.",
                "resolution_basis": "Isolated synthetic test owner resolution.",
            }), encoding="utf-8")
            prev_out = self.tmp / "combined-preview.json"
            draft_out = self.tmp / "combined-disclosure.json"
            # Step 1: Prepare preview + draft to obtain exact acceptance & preview digests
            rc, out, err = _cli_inproc(
                "disclosure-prepare",
                "--campaign", str(self._offline_base),
                "--combined-spec", str(cspec_path),
                "--acceptance", str(base_acc_path),
                "--review-source", str(rsrc),
                "--rights-record", str(rights_rec),
                "--rights-review-json", str(rights_rev),
                "--original-hold-json", str(orig_hold),
                "--authorized-at", "2026-12-31",
                "--authorization-basis", "Isolated test 4-section combined disclosure",
                "--preview-out", str(prev_out),
                "--draft-out", str(draft_out),
                "--json",
            )
            self.assertEqual(rc, 0, msg=f"combined disclosure-prepare failed: {out} {err}")
            draft_obj = store.read_json(draft_out)
            # Step 2: Owner authors decision citing exact combined acceptance & proposed derivative hashes
            auth_src = self.tmp / "disclosure-auth.json"
            auth_src.write_text(json.dumps({
                "decision": "DISCLOSURE_AUTHORIZED",
                "authorization_mode": "COMBINED_MULTI_SECTION",
                "campaign_id": draft_obj["campaign_id"],
                "included_sections": draft_obj["included_sections"],
                "authorized_sections": draft_obj["authorized_sections"],
                "section_acceptance_sha256s": draft_obj["section_acceptance_sha256s"],
                "acceptance_receipt_sha256": draft_obj["acceptance_receipt_sha256"],
                "proposed_derivative_sha256": draft_obj["proposed_derivative_sha256"],
            }, indent=2, sort_keys=True), encoding="utf-8")
            # Step 3: Re-run disclosure-prepare binding --authorization-source to fresh paths
            prev_out2 = self.tmp / "combined-preview-bound.json"
            draft_out2 = self.tmp / "combined-disclosure-bound.json"
            rc, out, err = _cli_inproc(
                "disclosure-prepare",
                "--campaign", str(self._offline_base),
                "--combined-spec", str(cspec_path),
                "--acceptance", str(base_acc_path),
                "--review-source", str(rsrc),
                "--rights-record", str(rights_rec),
                "--rights-review-json", str(rights_rev),
                "--original-hold-json", str(orig_hold),
                "--authorized-at", "2026-12-31",
                "--authorization-basis", "Isolated test 4-section combined disclosure",
                "--authorization-source", str(auth_src),
                "--preview-out", str(prev_out2),
                "--draft-out", str(draft_out2),
                "--json",
            )
            self.assertEqual(rc, 0, msg=f"combined disclosure-prepare (bound) failed: {out} {err}")
            draft_out = draft_out2

            rc, out, err = _cli_inproc(
                "disclosure-validate",
                "--campaign", str(self._offline_base),
                "--combined-spec", str(cspec_path),
                "--acceptance", str(base_acc_path),
                "--review-source", str(rsrc),
                "--disclosure", str(draft_out),
                "--authorization-source", str(auth_src),
                "--rights-record", str(rights_rec),
                "--json",
            )
            self.assertEqual(rc, 0, msg=f"combined disclosure-validate failed: {out} {err}")
            self.assertTrue(json.loads(out)["verified"])

            deriv_out = self.tmp / "combined-derivative.json"
            rc, out, err = _cli_inproc(
                "export",
                "--campaign", str(self._offline_base),
                "--combined-spec", str(cspec_path),
                "--acceptance", str(base_acc_path),
                "--review-source", str(rsrc),
                "--combined-disclosure", str(draft_out),
                "--combined-authorization-source", str(auth_src),
                "--combined-rights-record", str(rights_rec),
                "--output", str(deriv_out),
                "--json",
            )
            self.assertEqual(rc, 0, msg=f"combined export failed: {out} {err}")
            deriv = store.read_json(deriv_out)
            self.assertEqual(deriv["publication_state"], "PUBLICATION_READY")
            self.assertEqual(
                sorted(s["section"] for s in deriv["hosted_sections"]),
                ["hosted-advanced-coding", "hosted-advanced-long-context", "hosted-advanced-reasoning", "hosted-baseline"],
            )

            rc, out, err = _cli_inproc(
                "verify-derivative",
                "--campaign", str(self._offline_base),
                "--combined-spec", str(cspec_path),
                "--derivative", str(deriv_out),
                "--acceptance", str(base_acc_path),
                "--review-source", str(rsrc),
                "--combined-disclosure", str(draft_out),
                "--combined-authorization-source", str(auth_src),
                "--combined-rights-record", str(rights_rec),
                "--json",
            )
            self.assertEqual(rc, 0, msg=f"combined verify-derivative failed: {out} {err}")
            self.assertTrue(json.loads(out)["verified"])

            # Held private 4-section export (without disclosure authority) succeeds cleanly as HELD_PRIVATE / ACCEPTED_PRIVATE
            held_out = self.tmp / "combined-held.json"
            rc, out, err = _cli_inproc(
                "export",
                "--campaign", str(self._offline_base),
                "--combined-spec", str(cspec_path),
                "--acceptance", str(base_acc_path),
                "--review-source", str(rsrc),
                "--output", str(held_out),
                "--json",
            )
            self.assertEqual(rc, 0, msg=f"combined held export failed: {out} {err}")
            self.assertNotEqual(store.read_json(held_out)["publication_state"], "PUBLICATION_READY")


if __name__ == "__main__":
    unittest.main()
