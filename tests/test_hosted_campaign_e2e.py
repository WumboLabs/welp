"""End-to-end CPU-only multi-provider hosted-baseline/1 campaign, replay, review, and CLI tests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import support
from hosted_mock import CANARY_SECRET, MockHostedEngine, MockHostedHTTPServer, build_mock_profile
from welp_next import (
    hosted_policy,
    hosted_qualify,
    hosted_runner,
    hosted_transport,
    policy,
    review,
    store,
)


def _synthetic_v2_reviewer() -> dict:
    """Valid 15-case v2 calibrated anonymous reviewer identity for CPU-only testing."""
    qfix = store.read_json(review.QUALIFICATION_V2)
    answers = []
    for case in qfix["cases"]:
        va = case["visible_answer"]
        quote = va[: min(30, len(va))] if va else ""
        answers.append({
            "case_id": case["id"],
            "disposition": case["expected_disposition"],
            "rationale": f"Synthetic calibration match for {case['id']}.",
            "evidence": [quote] if quote else [],
        })
    return {
        "id": "synthetic-calibrated-reviewer-v2",
        "independent_of_execution": True,
        "model_identity_blinded": True,
        "provenance": "CPU-only synthetic ATT109 verification",
        "qualification": {
            "fixture_sha256": policy.file_sha(review.QUALIFICATION_V2),
            "answers": answers,
        },
    }


def _synthesize_reviews_from_transport(transport_path: Path, out_path: Path) -> Path:
    """Build a valid blinded review judgment package from an exported transport file."""
    doc = store.read_json(transport_path)
    ctx_defs = doc.get(review.DEFINITIONS_KEY) or {}
    task_defs = doc.get(review.TASK_REVIEW_DEFINITIONS_KEY) or {}
    judgments = []
    for pkt in doc["packets"]:
        rid = pkt["review_id"]
        ans = pkt["visible_answer"]
        quote = ans[: min(40, len(ans))] if ans else ""
        entry = {
            "review_id": rid,
            "packet_sha256": pkt["packet_sha256"],
            "disposition": "PASS",
            "rationale": "Visible answer satisfies the supplied rubric and evidence definitions.",
            "evidence": [quote] if quote else [],
        }
        if rid in ctx_defs:
            entry[review.DEFINITIONS_DIGEST_KEY] = ctx_defs[rid][review.DEFINITIONS_DIGEST_KEY]
        if rid in task_defs:
            entry[review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY] = task_defs[rid][review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY]
        judgments.append(entry)
    pkg = {
        "schema_version": 1,
        "reviewer": _synthetic_v2_reviewer(),
        "reviews": judgments,
    }
    store.put_json(out_path, pkg)
    return out_path


class HostedCampaignEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir("hosted-e2e")
        self.addCleanup(shutil.rmtree, self.work)

    def test_provider_a_nipux_diffusion_full_60_unit_http_interrupt_resume_review_replay_export(self):
        # Provider A: mock-nipux-diffusion over REAL localhost HTTP server, single_call_only tool mode
        engine = MockHostedEngine(
            persona="mock-nipux-diffusion",
            tool_mode="single_call_only",
            split_utf8_stream=True,
            expected_bearer=CANARY_SECRET,
        )
        server = MockHostedHTTPServer(engine)
        self.addCleanup(server.close)

        camp = self.work / "nipux-mock-e2e"
        prof = build_mock_profile(
            str(camp),
            provider_persona="mock-nipux-diffusion",
            endpoint_origin=server.origin,
            campaign_id=camp.name,
            profile_id="mock-nipux-blitz-1-e2e",
            tools_declared=True,
        )
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})

        # 1. Offline plan before qualification
        plan = hosted_runner.plan_hosted(prof)
        self.assertEqual(plan["methodology"], "hosted-baseline/1")
        self.assertEqual(plan["evaluation_family"], "Hosted API")
        self.assertEqual(plan["fixture_sha256"], hosted_policy.HOSTED_V1_FIXTURE_SHA256)
        self.assertEqual(plan["planned_count"], 60)
        self.assertFalse(plan["qualification_present"])

        # Cannot run before qualification!
        with self.assertRaises(policy.CheckError):
            hosted_runner.run_hosted(prof, credential_provider=cp)

        # 2. Technical qualification (probes + tool correlation -> single_call_only INCONCLUSIVE)
        qual = hosted_qualify.qualify_hosted_provider(prof, credential_provider=cp, run_tool_correlation=True)
        self.assertTrue(qual["baseline_admissible"])
        self.assertEqual(qual["capabilities"]["text_generation"]["state"], "QUALIFIED")
        self.assertEqual(qual["capabilities"]["streaming"]["state"], "QUALIFIED")
        self.assertEqual(qual["capabilities"]["reasoning_controls"]["state"], "QUALIFIED")
        self.assertEqual(qual["capabilities"]["completion_limits"]["state"], "QUALIFIED")
        self.assertEqual(qual["capabilities"]["tool_generation"]["state"], "OBSERVED")
        self.assertEqual(qual["capabilities"]["tool_result_association"]["state"], "INCONCLUSIVE")

        # 3. Interrupted run (first 8 units) -> status -> resume_hosted finishes all 60!
        part = hosted_runner.run_hosted(prof, credential_provider=cp, interrupt_after=8)
        self.assertEqual(part["state"], "INTERRUPTED")
        self.assertEqual(part["completed_units"], 8)
        self.assertEqual(len(part["remaining_units"]), 52)

        st = hosted_runner.status_hosted(camp)
        self.assertEqual(st["completed_units"], 8)
        self.assertFalse(st["finalized"])

        done = hosted_runner.resume_hosted(camp, credential_provider=cp)
        self.assertEqual(done["state"], "COMPLETED")
        self.assertEqual(done["completed_units"], 60)
        self.assertEqual(done["remaining_units"], [])

        # 4. Blinded 15-case v2 qualitative review export + import
        transport_path = self.work / "nipux-review-transport.json"
        exp_rev = hosted_runner.export_hosted_reviews(camp, transport_path)
        self.assertGreater(exp_rev["pending_count"], 0)
        # Verify reviewer blindness: provider/model/profile identifiers must NOT leak into transport!
        t_text = transport_path.read_text(encoding="utf-8")
        self.assertNotIn("mock-nipux-diffusion", t_text)
        self.assertNotIn(CANARY_SECRET, t_text)
        self.assertIn("qualitative-qualification-v2.json", t_text)

        pkg_path = _synthesize_reviews_from_transport(transport_path, self.work / "nipux-review-pkg.json")

        # 5. Report + finalize
        rep = hosted_runner.report_hosted(camp, reviews=pkg_path, finalize=True)
        self.assertEqual(rep["disposition"], "PASS")
        s = rep["summary"]
        self.assertEqual(s["capability_totals"]["capability_identities"], 58)
        self.assertEqual(s["performance_totals"], {"workloads": 2, "complete": 2})
        # Textual tool proxies NEVER grant hosted-advanced-tool-use eligibility!
        self.assertEqual(s["advancement_eligibility"]["decisions"]["tool-use"]["decision"], "NOT_ELIGIBLE")
        self.assertEqual(s["advancement_eligibility"]["decisions"]["agentic"]["decision"], "DEFERRED")
        # Non-tool routes ARE eligible when witnesses pass
        self.assertEqual(s["advancement_eligibility"]["decisions"]["coding"]["decision"], "ADVANCE_ELIGIBLE")
        self.assertEqual(s["advancement_eligibility"]["decisions"]["reasoning"]["decision"], "ADVANCE_ELIGIBLE")
        self.assertEqual(s["advancement_eligibility"]["decisions"]["long-context"]["decision"], "ADVANCE_ELIGIBLE")
        # Unknown backend properties preserved explicitly
        for bfield in hosted_policy.HOSTED_BACKEND_UNKNOWN_FIELDS:
            self.assertEqual(s["model"]["backend_properties"][bfield]["provenance"], "UNKNOWN")

        # 6. 100% offline independent replay (zero server needed!)
        server.close()
        val = hosted_runner.validate_hosted_campaign(camp, canaries=(CANARY_SECRET,))
        self.assertTrue(val["verified"])
        self.assertEqual(val["units_replayed"], 60)

        # 7. Public-safe export enforces NOT_FOR_PUBLICATION on synthetic test + zero canary leaks
        pub = hosted_runner.export_hosted_public(camp, canaries=(CANARY_SECRET,))
        self.assertEqual(pub["disposition"], "NOT_FOR_PUBLICATION")
        self.assertTrue(pub["synthetic"])
        self.assertEqual(pub["evaluation_family"], "Hosted API")
        self.assertNotIn(CANARY_SECRET, json.dumps(pub))

        # 8. Evidence tampering caught on offline replay!
        score_file = camp / "sections" / "hosted-baseline" / "evidence" / "Q01" / "0001" / "score.json"
        sc = store.read_json(score_file)
        sc["outcome"] = "FAIL"
        score_file.write_text(json.dumps(sc), encoding="utf-8")
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_runner.validate_hosted_campaign(camp)
        self.assertIn("tampered", str(ctx.exception))

    def test_provider_b_acme_cached_separate_reasoning_and_qualified_tool_advancement(self):
        # Provider B: distinct pricing ($0.25/$0.05 cached/$1.00 + $0.40 separate reasoning),
        # system_fingerprint, x-model-revision, and full paired tool correlation!
        engine = MockHostedEngine(
            persona="mock-acme-cached",
            tool_mode="full_pair",
            emit_reasoning=True,
        )
        camp = self.work / "acme-mock-e2e"
        prof = build_mock_profile(
            str(camp),
            provider_persona="mock-acme-cached",
            endpoint_origin="inprocess://mock-acme",
            campaign_id=camp.name,
            profile_id="mock-acme-pro-v2-e2e",
            tools_declared=True,
        )
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-acme-key": CANARY_SECRET})

        qual = hosted_qualify.qualify_hosted_provider(
            prof, credential_provider=cp, inprocess_handler=engine.handle, run_tool_correlation=True
        )
        self.assertTrue(qual["baseline_admissible"])
        self.assertEqual(qual["capabilities"]["tool_generation"]["state"], "QUALIFIED")
        self.assertEqual(qual["capabilities"]["tool_result_association"]["state"], "QUALIFIED")
        self.assertEqual(qual["observed_identity"]["system_fingerprint"], "fp_acme_20261229")
        self.assertEqual(qual["observed_identity"]["exposed_revision"], "rev-2026.12.29-a")

        done = hosted_runner.run_hosted(prof, credential_provider=cp, inprocess_handler=engine.handle)
        self.assertEqual(done["state"], "COMPLETED")
        self.assertEqual(done["completed_units"], 60)

        tpath = self.work / "acme-review-transport.json"
        hosted_runner.export_hosted_reviews(camp, tpath)
        pkg = _synthesize_reviews_from_transport(tpath, self.work / "acme-review-pkg.json")

        rep = hosted_runner.report_hosted(camp, reviews=pkg, finalize=True)
        s = rep["summary"]
        # With tool_result_association == QUALIFIED under hosted-tool-correlation/1, tool-use IS eligible!
        self.assertEqual(s["advancement_eligibility"]["decisions"]["tool-use"]["decision"], "ADVANCE_ELIGIBLE")
        self.assertEqual(s["advancement_eligibility"]["decisions"]["agentic"]["decision"], "DEFERRED")
        self.assertGreater(s["token_usage"]["cached_tokens"], 0)
        self.assertEqual(s["financial"]["reasoning_billing"], "separate_rate")

        val = hosted_runner.validate_hosted_campaign(camp, canaries=(CANARY_SECRET,))
        self.assertTrue(val["verified"])
        self.assertEqual(val["units_replayed"], 60)

    def test_parameter_acceptance_without_observable_effect_yields_inconclusive(self):
        # Provider accepts reasoning_effort and max_completion_tokens without honoring them!
        engine = MockHostedEngine(
            persona="mock-nipux-diffusion",
            emit_reasoning=False,
            enforce_completion_cap=False,
        )
        camp = self.work / "param-no-effect"
        prof = build_mock_profile(
            str(camp),
            endpoint_origin="inprocess://mock-no-effect",
            campaign_id=camp.name,
            tools_declared=False,
        )
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})
        qual = hosted_qualify.qualify_hosted_provider(
            prof, credential_provider=cp, inprocess_handler=engine.handle, run_tool_correlation=False
        )
        # Critical ATT109 §7 invariant: parameter acceptance != QUALIFIED!
        self.assertEqual(qual["capabilities"]["reasoning_controls"]["state"], "INCONCLUSIVE")
        self.assertEqual(qual["capabilities"]["completion_limits"]["state"], "INCONCLUSIVE")

    def test_cli_hosted_freeze_plan_qualify_validate_over_loopback_http(self):
        engine = MockHostedEngine(persona="mock-nipux-diffusion", expected_bearer=CANARY_SECRET)
        server = MockHostedHTTPServer(engine)
        self.addCleanup(server.close)

        camp = self.work / "cli-hosted-camp"
        spec = build_mock_profile(
            str(camp),
            endpoint_origin=server.origin,
            campaign_id=camp.name,
            profile_id="cli-hosted-prof",
            tools_declared=False,
        )
        spec["credentials"] = {"source": "env", "ref": "WELP_CLI_TEST_KEY"}
        spec_path = self.work / "spec.json"
        prof_path = self.work / "profile.json"
        store.put_json(spec_path, spec)

        env = dict(os.environ, WELP_CLI_TEST_KEY=CANARY_SECRET)
        root = str(policy.PROJECT_ROOT)

        def _cli(*args):
            res = subprocess.run(
                [sys.executable, "-B", "-m", "welp_next", *args],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, f"CLI failed {args}: {res.stderr}\n{res.stdout}")
            return json.loads(res.stdout)

        fr = _cli("hosted", "freeze", str(spec_path), "--output", str(prof_path))
        self.assertEqual(fr["methodology"], "hosted-baseline/1")

        pl = _cli("hosted", "plan", "--profile", str(prof_path))
        self.assertEqual(pl["planned_count"], 60)

        ql = _cli("hosted", "qualify", "--profile", str(prof_path))
        self.assertTrue(ql["baseline_admissible"])


if __name__ == "__main__":
    unittest.main()
