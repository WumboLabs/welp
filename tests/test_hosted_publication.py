"""Portable and internal-integration tests for Hosted scientific acceptance and publication (ATT112 + ATT113 A1–A4).

Portable test coverage (runs unconditionally on any clean isolated checkout with
zero private campaign files, zero credentials, and zero network access):
- Synthetic permanent publication exclusion & non-finalized/unresolved blocks.
- Adversarial private-data isolation across nested keys, values, canaries, and
  canonical JSON.
- Offline HOSTED_API acceptance, private ACCEPTED_PRIVATE advancement eligibility,
  discretionary hold resolution, all 4 non-resolvable hold classes, rights review
  gates, pricing disclosure scope, supplemental attribution, 16 forged-acceptance
  vectors, tampered manifests/unresolved finance, and CLI lifecycle.
- A1: Structured & anchored-prose consistency verification for rights_record and
  authorization_source, profile-declared binding hold anti-reclassification, and
  AMBIGUOUS_AUTHORITY resolution only via bound independent hold_authority_record.
- A2: Non-circular hosted disclosure-prepare held preview + disclosure draft ->
  owner authorization -> PUBLICATION_READY -> verify-derivative.
- A3: Exact immutable source_sha256/fixtures_sha256 + clean/dirty attribution and
  cross-version derivative verification preserving original derivative_prepared_by.

Internal integration coverage (runs automatically when local-llm internal
evidence is present on the host; zero hardcoded user home paths, private scores,
or private financial totals in public source):
- Read-only internal baseline disposition, immutable snapshot attribution,
  phase-split expenditure reconciliation, and byte-identical preservation of
  all sealed campaign files before and after testing.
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
import tempfile
import unittest

from hosted_mock import (
    CANARY_SECRET,
    build_portable_offline_hosted_baseline,
    build_synthetic_hosted_baseline,
    isolated_portable_fixture_context,
)
from welp_next import (
    __main__ as cli_main,
    hosted_budget,
    hosted_publication,
    policy,
    store,
)

ATT110_SEALED_RELPATHS = (
    "frozen-profile.json",
    "budget/ledger.jsonl",
    "qualification/manifest.json",
    "sections/hosted-baseline/manifest.json",
    "public-safe-held-export.json",
)


def _resolve_internal_att110_root() -> Path | None:
    env_p = os.environ.get("WELP_INTERNAL_ATT110_ROOT")
    if env_p:
        p = Path(env_p)
        return p if p.is_dir() else None
    ws_root = os.environ.get("WELP_WORKSPACE_ROOT")
    candidates = []
    if ws_root:
        candidates.append(Path(ws_root))
    # Relative sibling lookup from repo root or worktree root (no hardcoded user home path)
    for anc in (policy.PROJECT_ROOT.parent, *policy.PROJECT_ROOT.parents[:3]):
        candidates.append(anc / "local-llm")
    for base in candidates:
        c = base / "research" / "model-evaluations" / "nipux-blitz-1" / "campaign-groups" / "welp-hosted-nipux-blitz-1-high-qual01"
        if c.is_dir():
            return c
    return None


def _make_test_authority_bundle(
    work_dir: Path,
    camp: Path,
    *,
    hold_class: str = "QUALIFICATION_PRIVATE_HOLD",
    rights_status: str = "CLEARED",
    benchmarking_permitted: bool = True,
    naming_permitted: bool = True,
    pricing_permitted: bool = True,
    include_pricing: bool = True,
    include_supplemental: bool = False,
    supplemental_evidence: list[dict] | None = None,
    restrictions: list[str] | None = None,
    extra_fields: list[str] | None = None,
    omit_fields: set[str] | None = None,
    structured_rights: bool = True,
    structured_auth: bool = True,
    hold_authority_record: Path | None = None,
) -> dict[str, object]:
    """Create isolated test-only acceptance, rights, and disclosure fixtures in work_dir."""
    work_dir.mkdir(parents=True, exist_ok=True)
    rev_src = work_dir / "test-owner-acceptance.txt"
    rev_src.write_text("TEST-ONLY SIMULATED OWNER ACCEPTANCE RECORD (NOT PRODUCTION).\n", encoding="utf-8")

    acc = hosted_publication.prepare_hosted_acceptance_receipt(
        camp,
        reviewed_at="2026-12-30",
        basis="Test-only simulated scientific acceptance of verified hosted-baseline/1 evidence.",
        review_source=rev_src,
        limitations=[
            "Hosted API evaluation measures externally observable service behavior only.",
            "Backend weights, hardware, quantization, and tokenizer remain UNKNOWN.",
        ],
    )
    acc_path = work_dir / "acceptance.json"
    store.put_json(acc_path, acc)

    fields = set(hosted_publication.HOSTED_PUBLIC_ALLOWED_FIELDS)
    if not include_supplemental:
        fields.discard("supplemental_evidence")
    if omit_fields:
        fields -= omit_fields
    if extra_fields:
        fields |= set(extra_fields)

    scope = {
        "include_pricing_and_expenditure": include_pricing,
        "include_exposed_revision": True,
        "include_unit_outcomes": True,
        "include_api_performance": True,
        "include_context_observations": True,
        "include_supplemental_references": include_supplemental,
        "authorized_public_fields": sorted(fields),
    }

    proposed_sha = "0" * 64
    try:
        preview = hosted_publication.export_hosted_derivative(
            camp,
            acceptance=acc,
            review_source=rev_src,
            disclosure_scope=scope,
            supplemental_evidence=supplemental_evidence,
        )
        proposed_sha = preview["derivative_content_sha256"]
    except policy.CheckError:
        pass

    profile = store.read_json(camp / "sections" / "hosted-baseline" / "profile.json")
    acc_res = hosted_publication.validate_hosted_acceptance(camp, acc, rev_src)
    sec_manifest_sha = acc["accepted_sections"]["hosted-baseline"]["manifest_sha256"]

    rr_payload = {
        "status": rights_status,
        "reviewed_at": "2026-12-30",
        "provider_terms_url": "https://api.example.test/terms",
        "provider_terms_effective_date": "2026-12-28",
        "benchmarking_permitted": benchmarking_permitted,
        "naming_attribution_permitted": naming_permitted,
        "pricing_disclosure_permitted": pricing_permitted,
        "required_attributions": ["Evaluated via public commercial API during recorded evaluation window."],
        "restrictions": list(restrictions) if restrictions is not None else [],
    }
    rights_rec = work_dir / "test-rights-review.json"
    if structured_rights:
        store.put_json(rights_rec, rr_payload)
    else:
        rights_rec.write_text(
            f"Rights determination reviewed 2026-12-30 for terms effective 2026-12-28: {rights_status}.\n",
            encoding="utf-8",
        )

    auth_src = work_dir / "test-owner-disclosure-auth.json"
    if structured_auth:
        store.put_json(auth_src, {
            "decision": "DISCLOSURE_AUTHORIZED",
            "campaign_id": acc["campaign_id"],
            "profile_revision": acc["profile_revision"],
            "acceptance_receipt_sha256": acc_res["acceptance_receipt_sha256"],
            "authorized_sections": {"hosted-baseline": sec_manifest_sha},
            "hold_class": hold_class,
            "proposed_derivative_sha256": proposed_sha,
            "disclosure_scope": scope,
        })
    else:
        auth_src.write_text(
            f"Owner authorizes public derivative {proposed_sha} for acceptance {acc_res['acceptance_receipt_sha256']}.\n",
            encoding="utf-8",
        )

    oh: dict[str, object] = {
        "disposition": profile["publication_disposition"],
        "hold_class": hold_class,
        "reason": "Original campaign frozen as private qualification pending review and rights check.",
        "resolution_basis": "Test-only simulated discretionary hold resolution after acceptance and rights review.",
    }
    if hold_authority_record is not None:
        oh["authority_record_sha256"] = policy.file_sha(hold_authority_record)

    disc = {
        "schema": hosted_publication.DISCLOSURE_SCHEMA,
        "decision": "DISCLOSURE_AUTHORIZED",
        "campaign_id": acc["campaign_id"],
        "profile_revision": acc["profile_revision"],
        "acceptance_receipt_sha256": acc_res["acceptance_receipt_sha256"],
        "authorized_sections": {"hosted-baseline": sec_manifest_sha},
        "original_hold": oh,
        "rights_review": {
            **rr_payload,
            "rights_record_sha256": policy.file_sha(rights_rec),
        },
        "disclosure_scope": scope,
        "proposed_derivative_sha256": proposed_sha,
        "authorized_at": "2026-12-30",
        "authorization_basis": "Test-only simulated explicit owner disclosure authorization.",
        "authorization_source_sha256": policy.file_sha(auth_src),
    }
    disc_path = work_dir / "disclosure.json"
    store.put_json(disc_path, disc)

    return {
        "acceptance": acc,
        "acceptance_path": acc_path,
        "review_source": rev_src,
        "disclosure": disc,
        "disclosure_path": disc_path,
        "authorization_source": auth_src,
        "rights_record": rights_rec,
        "rights_review": rr_payload,
        "original_hold": oh,
        "scope": scope,
        "proposed_sha": proposed_sha,
    }


class HostedPublicationPortableTests(unittest.TestCase):
    """100% portable Hosted acceptance, disclosure, A1–A3, CLI, and adversarial tests (zero private files)."""

    _shared_tmp: Path | None = None
    _shared_offline_camp: Path | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._shared_tmp = Path(tempfile.mkdtemp(prefix="welp_att113_pub_shared_"))
        cls._shared_offline_camp, _ = build_portable_offline_hosted_baseline(
            cls._shared_tmp / "portable-hosted-base"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._shared_tmp is not None:
            shutil.rmtree(cls._shared_tmp, ignore_errors=True)

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="welp_att113_pub_case_"))
        self.camp = self._shared_offline_camp
        assert self.camp is not None
        self._ctx = isolated_portable_fixture_context()
        self._ctx.__enter__()

    def tearDown(self) -> None:
        self._ctx.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_synthetic_campaign_permanently_ineligible_for_acceptance_and_publication(self):
        camp, _ = build_synthetic_hosted_baseline(self.tmp / "synth-camp")
        disp = hosted_publication.inspect_hosted_disposition(camp, canaries=(CANARY_SECRET,))
        self.assertEqual(disp["technical_verification"], "VERIFIED")
        self.assertEqual(disp["disclosure_eligibility"], "PERMANENTLY_INELIGIBLE_SYNTHETIC")
        self.assertEqual(disp["publication_state"], "HELD_PRIVATE")
        self.assertFalse(disp["advancement_source_eligible"])

        exp = hosted_publication.export_hosted_derivative(camp, canaries=(CANARY_SECRET,))
        self.assertEqual(exp["schema"], hosted_publication.EXPORT_SCHEMA)
        self.assertEqual(exp["disposition"], "NOT_FOR_PUBLICATION")
        self.assertEqual(exp["publication_state"], "HELD_PRIVATE")
        self.assertTrue(exp["synthetic"])

        rsrc = self.tmp / "rsrc.txt"
        rsrc.write_text("owner decision", encoding="utf-8")
        with self.assertRaises(policy.CheckError) as ctx:
            hosted_publication.prepare_hosted_acceptance_receipt(
                camp, reviewed_at="2026-12-30", basis="attempted synthetic acceptance", review_source=rsrc
            )
        self.assertIn("SYNTHETIC_HOSTED_TEST", str(ctx.exception))

        with self.assertRaises(policy.CheckError) as ctx2:
            hosted_publication.validate_hosted_acceptance(
                camp, {"schema": hosted_publication.ACCEPTANCE_SCHEMA, "decision": "HUMAN_ACCEPTED"}, rsrc
            )
        self.assertIn("SYNTHETIC_HOSTED_TEST", str(ctx2.exception))

    def test_adversarial_private_data_isolation_catches_all_leak_classes(self):
        clean = {
            "schema": hosted_publication.EXPORT_SCHEMA,
            "evaluation_family": "Hosted API",
            "provider": {"id": "example", "name": "Example", "protocol": "openai-chat-completions/1"},
            "notes": ["Safe public statement."],
        }
        hosted_publication.hosted_public_safe(clean, canaries=(CANARY_SECRET,))

        for bad_key, bad_val in (
            ("credentials", {"source": "env"}),
            ("project_id", "anything"),
            ("credit_allowance_usd", "4.75"),
            ("protected_reserve_usd", "4.50"),
            ("remaining_spendable_usd", "0.23"),
            ("provider_request_id", "abc"),
            ("outgoing_messages", [{"role": "user", "content": "hi"}]),
            ("visible_answer", "42"),
            ("reasoning_content", "step 1"),
            ("tool_calls", []),
            ("reviewer_id", "subagent-1"),
            ("authorization_ref", "REF-1"),
            ("campaign_root", "relative"),
        ):
            with self.subTest(bad_key=bad_key):
                with self.assertRaises(policy.CheckError):
                    hosted_publication.hosted_public_safe({"nested": {bad_key: bad_val}}, canaries=(CANARY_SECRET,))

        for bad_str in (
            f"leaked {CANARY_SECRET}",
            "Bearer eyJhbGciOiJIUzI1NiJ9.abcdef",
            "key sk-proj-1234567890abcdef1234",
            "project proj_TESTSYNTHETIC000001",
            "request req_TESTSYNTHETIC000001",
            "tool call_00112233445566778899aabb",
            "path /home/example-user/private/welp",
            "host WumboJetsII",
            "ip 192.168.1.42",
            "uri file:///tmp/secret",
            "dir .local/state/wumbolabs-nipux-private",
        ):
            with self.subTest(bad_str=bad_str):
                with self.assertRaises(policy.CheckError):
                    hosted_publication.hosted_public_safe({"note": bad_str}, canaries=(CANARY_SECRET,))

    def test_a1_authority_classification_integrity_and_reclassification_blocked(self):
        # 1. Contradictory structured JSON rights_record (says DENIED / binding_restriction=True)
        #    MUST fail closed even when rights_record_sha256 matches!
        b = _make_test_authority_bundle(self.tmp / "contradict_rights", self.camp)
        bad_rr_file = self.tmp / "contradict_rights" / "denied-rights.json"
        store.put_json(bad_rr_file, {
            "status": "DENIED",
            "benchmarking_permitted": False,
            "binding_restriction": True,
        })
        disc_bad_rr = copy.deepcopy(b["disclosure"])
        disc_bad_rr["rights_review"]["rights_record_sha256"] = policy.file_sha(bad_rr_file)
        with self.assertRaises(policy.CheckError) as ctx_rr:
            hosted_publication.validate_hosted_disclosure(
                self.camp, b["acceptance"], b["review_source"],
                disc_bad_rr, b["authorization_source"], bad_rr_file,
            )
        self.assertIn("rights_record", str(ctx_rr.exception))

        # 2. Contradictory structured JSON authorization_source (asserts BINDING_EXTERNAL_RESTRICTION)
        #    MUST fail closed even when authorization_source_sha256 matches!
        bad_auth = self.tmp / "contradict_rights" / "bad-auth.json"
        store.put_json(bad_auth, {
            "decision": "DISCLOSURE_AUTHORIZED",
            "campaign_id": b["acceptance"]["campaign_id"],
            "hold_class": "BINDING_EXTERNAL_RESTRICTION",
            "proposed_derivative_sha256": b["proposed_sha"],
        })
        disc_bad_auth = copy.deepcopy(b["disclosure"])
        disc_bad_auth["authorization_source_sha256"] = policy.file_sha(bad_auth)
        with self.assertRaises(policy.CheckError) as ctx_au:
            hosted_publication.validate_hosted_disclosure(
                self.camp, b["acceptance"], b["review_source"],
                disc_bad_auth, bad_auth, b["rights_record"],
            )
        self.assertIn("authorization_source", str(ctx_au.exception))

        # 3. Unanchored prose authorization_source (missing acceptance/derivative SHA-256) MUST fail closed!
        unanchored = self.tmp / "contradict_rights" / "unanchored.txt"
        unanchored.write_text("Sure, go ahead and publish whatever you want.\n", encoding="utf-8")
        disc_unanc = copy.deepcopy(b["disclosure"])
        disc_unanc["authorization_source_sha256"] = policy.file_sha(unanchored)
        with self.assertRaises(policy.CheckError) as ctx_un:
            hosted_publication.validate_hosted_disclosure(
                self.camp, b["acceptance"], b["review_source"],
                disc_unanc, unanchored, b["rights_record"],
            )
        self.assertIn("cite exact acceptance_receipt_sha256", str(ctx_un.exception))

        # 4. Frozen profile declaring BINDING_EXTERNAL_RESTRICTION CANNOT be reclassified to DISCRETIONARY_OWNER_HOLD!
        bound_camp, _ = build_portable_offline_hosted_baseline(
            self.tmp / "bound-hold-camp",
            publication_disposition="NOT_FOR_PUBLICATION",
            publication_hold_class="BINDING_EXTERNAL_RESTRICTION",
        )
        bb = _make_test_authority_bundle(
            self.tmp / "bound_auth", bound_camp, hold_class="DISCRETIONARY_OWNER_HOLD"
        )
        with self.assertRaises(policy.CheckError) as ctx_bh:
            hosted_publication.validate_hosted_disclosure(
                bound_camp, bb["acceptance"], bb["review_source"],
                bb["disclosure"], bb["authorization_source"], bb["rights_record"],
            )
        self.assertIn("frozen profile declares non-resolvable hold class", str(ctx_bh.exception))

        # 5. Frozen profile declaring AMBIGUOUS_AUTHORITY remains blocked without independent
        #    hold_authority_record, and resolves cleanly ONLY when bound!
        amb_camp, _ = build_portable_offline_hosted_baseline(
            self.tmp / "amb-hold-camp",
            publication_disposition="NOT_FOR_PUBLICATION",
            publication_hold_class="AMBIGUOUS_AUTHORITY",
        )
        ba = _make_test_authority_bundle(
            self.tmp / "amb_auth_fail", amb_camp, hold_class="DISCRETIONARY_OWNER_HOLD"
        )
        with self.assertRaises(policy.CheckError) as ctx_amb:
            hosted_publication.validate_hosted_disclosure(
                amb_camp, ba["acceptance"], ba["review_source"],
                ba["disclosure"], ba["authorization_source"], ba["rights_record"],
            )
        self.assertIn("AMBIGUOUS_AUTHORITY requires bound independent hold_authority_record", str(ctx_amb.exception))

        har = self.tmp / "amb_auth_ok" / "hold-authority-record.json"
        har.parent.mkdir(parents=True, exist_ok=True)
        store.put_json(har, {
            "campaign_id": amb_camp.name,
            "hold_class": "DISCRETIONARY_OWNER_HOLD",
            "basis": "Independent review of original owner instruction confirms discretionary qualification hold.",
        })
        ba_ok = _make_test_authority_bundle(
            self.tmp / "amb_auth_ok", amb_camp,
            hold_class="DISCRETIONARY_OWNER_HOLD",
            hold_authority_record=har,
        )
        res_ok = hosted_publication.validate_hosted_disclosure(
            amb_camp, ba_ok["acceptance"], ba_ok["review_source"],
            ba_ok["disclosure"], ba_ok["authorization_source"], ba_ok["rights_record"],
            hold_authority_record=har,
        )
        self.assertTrue(res_ok["verified"])

    def test_a2_non_circular_disclosure_prepare_and_a3_cross_version_attribution(self):
        # A2: Prepare held preview + disclosure draft BEFORE final owner authorization
        b = _make_test_authority_bundle(self.tmp / "a2_prep", self.camp)
        preview_out = self.tmp / "a2_prep" / "held-preview.json"
        draft_out = self.tmp / "a2_prep" / "disclosure-draft.json"
        prep = hosted_publication.prepare_hosted_disclosure_preview(
            self.camp,
            acceptance=b["acceptance"],
            review_source=b["review_source"],
            rights_record=b["rights_record"],
            rights_review=b["rights_review"],
            original_hold=b["original_hold"],
            disclosure_scope=b["scope"],
            preview_out=preview_out,
            draft_out=draft_out,
        )
        self.assertEqual(prep["disposition"], "NOT_FOR_PUBLICATION")
        self.assertEqual(prep["publication_state"], "ACCEPTED_PRIVATE")
        self.assertTrue(preview_out.is_file() and draft_out.is_file())
        self.assertEqual(prep["derivative_content_sha256"], b["proposed_sha"])

        # Now owner signs off using exact proposed_derivative_sha256 from preview -> PUBLICATION_READY
        pub_out = self.tmp / "a2_prep" / "public-ready.json"
        pub = hosted_publication.export_hosted_derivative(
            self.camp,
            acceptance=b["acceptance"],
            review_source=b["review_source"],
            disclosure=b["disclosure"],
            authorization_source=b["authorization_source"],
            rights_record=b["rights_record"],
            destination=pub_out,
        )
        self.assertEqual(pub["disposition"], "PUBLICATION_READY")
        self.assertEqual(pub["derivative_content_sha256"], prep["derivative_content_sha256"])

        # A3: Verify immutable source_sha256/fixtures_sha256 present on verified_by and derivative_prepared_by
        ia = pub["implementation_attribution"]
        self.assertEqual(len(ia["verified_by"]["source_sha256"]), 64)
        self.assertEqual(len(ia["verified_by"]["fixtures_sha256"]), 64)
        self.assertEqual(len(ia["derivative_prepared_by"]["source_sha256"]), 64)
        # Area F: Mutating derivative_prepared_by AFTER export without envelope match MUST fail closed!
        tampered = copy.deepcopy(pub)
        tampered["implementation_attribution"]["derivative_prepared_by"]["source_sha256"] = "1" * 64
        tampered["implementation_attribution"]["derivative_prepared_by"]["release_tag"] = "v1.11.99-tampered"
        tampered_path = self.tmp / "a2_prep" / "tampered-exporter-derivative.json"
        store.put_json(tampered_path, tampered)
        with self.assertRaises(policy.CheckError) as ctx_tamp:
            hosted_publication.verify_hosted_derivative(
                self.camp,
                tampered_path,
                acceptance=b["acceptance"],
                review_source=b["review_source"],
                disclosure=b["disclosure"],
                authorization_source=b["authorization_source"],
                rights_record=b["rights_record"],
            )
        self.assertIn("derivative_envelope_sha256", str(ctx_tamp.exception))

        # Legitimate cross-version derivative prepared by an older WELP build (with its own valid envelope hash):
        older = copy.deepcopy(pub)
        older["implementation_attribution"]["derivative_prepared_by"]["source_sha256"] = "1" * 64
        older["implementation_attribution"]["derivative_prepared_by"]["release_tag"] = "v1.11.99-older"
        older["derivative_envelope_sha256"] = hosted_publication._compute_derivative_envelope_sha256(older)
        older_path = self.tmp / "a2_prep" / "older-exporter-derivative.json"
        store.put_json(older_path, older)
        ver = hosted_publication.verify_hosted_derivative(
            self.camp,
            older_path,
            acceptance=b["acceptance"],
            review_source=b["review_source"],
            disclosure=b["disclosure"],
            authorization_source=b["authorization_source"],
            rights_record=b["rights_record"],
        )
        self.assertTrue(ver["verified"])
        # Original derivative attribution is preserved while verifier records its own current identity!
        self.assertEqual(ver["original_derivative_prepared_by"]["release_tag"], "v1.11.99-older")
        self.assertEqual(ver["verified_by"]["source_sha256"], ia["verified_by"]["source_sha256"])

    def test_private_acceptance_hold_classes_forged_receipts_and_cli_portable(self):
        # 1. Unaccepted stays HELD_PRIVATE; privately accepted stays ACCEPTED_PRIVATE & advancement eligible
        d0 = hosted_publication.inspect_hosted_disposition(self.camp)
        self.assertEqual(d0["publication_state"], "HELD_PRIVATE")
        self.assertEqual(d0["disclosure_eligibility"], "HOLD_REQUIRES_AUTHORITY_REVIEW")
        self.assertFalse(d0["advancement_source_eligible"])

        b = _make_test_authority_bundle(self.tmp / "priv", self.camp, structured_auth=False, structured_rights=False)
        d1 = hosted_publication.inspect_hosted_disposition(
            self.camp, acceptance=b["acceptance"], review_source=b["review_source"]
        )
        self.assertEqual(d1["publication_state"], "ACCEPTED_PRIVATE")
        self.assertTrue(d1["advancement_source_eligible"])

        # Anchored prose authorization + anchored prose rights record succeeds cleanly
        pub = hosted_publication.export_hosted_derivative(
            self.camp,
            acceptance=b["acceptance"],
            review_source=b["review_source"],
            disclosure=b["disclosure"],
            authorization_source=b["authorization_source"],
            rights_record=b["rights_record"],
        )
        self.assertEqual(pub["disposition"], "PUBLICATION_READY")

        # 2. All non-resolvable hold classes, bad rights statuses, pricing conflict, unauthorized fields fail closed
        for bad_hold in hosted_publication.NON_RESOLVABLE_HOLD_CLASSES:
            with self.subTest(hold=bad_hold):
                bh = _make_test_authority_bundle(self.tmp / f"h_{bad_hold}", self.camp, hold_class=bad_hold)
                with self.assertRaises(policy.CheckError):
                    hosted_publication.validate_hosted_disclosure(
                        self.camp, bh["acceptance"], bh["review_source"],
                        bh["disclosure"], bh["authorization_source"], bh["rights_record"],
                    )
        for bad_r in ("PENDING", "DENIED", "UNKNOWN"):
            with self.subTest(rights=bad_r):
                br = _make_test_authority_bundle(self.tmp / f"r_{bad_r}", self.camp, rights_status=bad_r)
                with self.assertRaises(policy.CheckError):
                    hosted_publication.validate_hosted_disclosure(
                        self.camp, br["acceptance"], br["review_source"],
                        br["disclosure"], br["authorization_source"], br["rights_record"],
                    )
        bc = _make_test_authority_bundle(self.tmp / "conf", self.camp, pricing_permitted=False, include_pricing=True)
        with self.assertRaises(policy.CheckError):
            hosted_publication.validate_hosted_disclosure(
                self.camp, bc["acceptance"], bc["review_source"],
                bc["disclosure"], bc["authorization_source"], bc["rights_record"],
            )
        bf = _make_test_authority_bundle(self.tmp / "ufield", self.camp, extra_fields=["raw_responses"])
        with self.assertRaises(policy.CheckError):
            hosted_publication.validate_hosted_disclosure(
                self.camp, bf["acceptance"], bf["review_source"],
                bf["disclosure"], bf["authorization_source"], bf["rights_record"],
            )

        # 3. Restricted pricing scope omits prices and verifies cleanly
        brp = _make_test_authority_bundle(
            self.tmp / "noprice", self.camp,
            rights_status="CLEARED_WITH_RESTRICTIONS",
            pricing_permitted=False,
            include_pricing=False,
            restrictions=["Commercial pricing restricted."],
        )
        np_out = self.tmp / "noprice" / "pub.json"
        np_doc = hosted_publication.export_hosted_derivative(
            self.camp,
            acceptance=brp["acceptance"],
            review_source=brp["review_source"],
            disclosure=brp["disclosure"],
            authorization_source=brp["authorization_source"],
            rights_record=brp["rights_record"],
            destination=np_out,
        )
        self.assertTrue(np_doc["financial"]["disclosure_restricted"])
        self.assertNotIn("scientific_expenditure_usd", np_doc["financial"])
        self.assertTrue(hosted_publication.verify_hosted_derivative(
            self.camp, np_out,
            acceptance=brp["acceptance"], review_source=brp["review_source"],
            disclosure=brp["disclosure"], authorization_source=brp["authorization_source"],
            rights_record=brp["rights_record"],
        )["verified"])

        # 4. All 16 forged acceptance receipt mutations rejected
        base_acc = b["acceptance"]
        mutations = [
            ("decision", lambda a: a.__setitem__("decision", "PENDING")),
            ("grants_disclosure", lambda a: a.__setitem__("grants_disclosure_authority", True)),
            ("campaign_id", lambda a: a.__setitem__("campaign_id", "other")),
            ("profile_rev", lambda a: a.__setitem__("profile_revision", "a" * 64)),
            ("profile_sha", lambda a: a.__setitem__("profile_file_sha256", "b" * 64)),
            ("methodology", lambda a: a.__setitem__("methodology", "model-baseline/6")),
            ("fixture", lambda a: a.__setitem__("fixture_sha256", "c" * 64)),
            ("exec_impl", lambda a: a["execution_implementation"].__setitem__("source_archive_sha256", "d" * 64)),
            ("qual_manifest", lambda a: a.__setitem__("qualification_manifest_sha256", "e" * 64)),
            ("ledger_sha", lambda a: a.__setitem__("budget_ledger_sha256", "f" * 64)),
            ("sec_manifest", lambda a: a["accepted_sections"]["hosted-baseline"].__setitem__("manifest_sha256", "1" * 64)),
            ("outcomes", lambda a: a["accepted_sections"]["hosted-baseline"]["effective_outcomes"].__setitem__("pass", 58)),
            ("rev_pkg", lambda a: a["review_bindings"].__setitem__("review_package_sha256s", ["2" * 64])),
            ("rev_bind", lambda a: a["review_bindings"].__setitem__("review_binding_sha256", "3" * 64)),
            ("rev_src", lambda a: a.__setitem__("review_source_sha256", "4" * 64)),
            ("extra_key", lambda a: a.__setitem__("bypass", True)),
        ]
        for label, mut in mutations:
            with self.subTest(mutation=label):
                bad = copy.deepcopy(base_acc)
                mut(bad)
                with self.assertRaises(policy.CheckError):
                    hosted_publication.validate_hosted_acceptance(self.camp, bad, b["review_source"])

        # 5. CLI destination-inside-campaign guard + disclosure-prepare CLI
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc_bad = cli_main.main([
                "hosted", "export", "--campaign", str(self.camp),
                "-o", str(self.camp / "illegal.json"), "--json",
            ])
        self.assertNotEqual(rc_bad, 0)
        self.assertFalse((self.camp / "illegal.json").exists())

        rr_json = self.tmp / "cli_rr.json"
        oh_json = self.tmp / "cli_oh.json"
        store.put_json(rr_json, b["rights_review"])
        store.put_json(oh_json, b["original_hold"])
        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc_dp = cli_main.main([
                "hosted", "disclosure-prepare",
                "--campaign", str(self.camp),
                "--acceptance", str(b["acceptance_path"]),
                "--review-source", str(b["review_source"]),
                "--rights-record", str(b["rights_record"]),
                "--rights-review-json", str(rr_json),
                "--original-hold-json", str(oh_json),
                "--preview-out", str(self.tmp / "cli-prev.json"),
                "--draft-out", str(self.tmp / "cli-draft.json"),
                "--json",
            ])
        self.assertEqual(rc_dp, 0)
        dp_out = json.loads(buf2.getvalue())
        self.assertEqual(dp_out["disposition"], "NOT_FOR_PUBLICATION")
        self.assertEqual(dp_out["derivative_content_sha256"], b["proposed_sha"])

    def test_isolated_tampered_manifests_unresolved_finance_and_nonfinalized_portable(self):
        copy_root = self.tmp / "iso-copy"
        shutil.copytree(self.camp, copy_root)
        b = _make_test_authority_bundle(self.tmp / "iso_auth", copy_root)

        # Tampered qualification manifest
        qcopy = self.tmp / "iso-q"
        shutil.copytree(copy_root, qcopy)
        qm = qcopy / "qualification" / "manifest.json"
        qm.write_text(qm.read_text(encoding="utf-8") + " ", encoding="utf-8")
        with self.assertRaises(policy.CheckError):
            hosted_publication.validate_hosted_acceptance(qcopy, b["acceptance"], b["review_source"])

        # Non-finalized section
        nfcopy = self.tmp / "iso-nf"
        shutil.copytree(copy_root, nfcopy)
        (nfcopy / "sections" / "hosted-baseline" / "manifest.json").unlink()
        self.assertEqual(hosted_publication.inspect_hosted_disposition(nfcopy)["technical_verification"], "NOT_FINALIZED")

        # Unresolved financial exposure > $0 blocks acceptance
        ufcopy = self.tmp / "iso-uf"
        shutil.copytree(copy_root, ufcopy)
        prof = store.read_json(ufcopy / "sections" / "hosted-baseline" / "profile.json")
        led = hosted_budget.ExpenditureLedger(ufcopy / "budget", prof)
        led.reserve(
            "extra-unres-portable",
            unit_id="Q01",
            exchange_kind="capability",
            request_body={"messages": [{"role": "user", "content": "hi"}], "max_completion_tokens": 64},
            max_completion_tokens=64,
        )
        led.mark_dispatched("extra-unres-portable")
        led.mark_unresolved("extra-unres-portable", reason="ambiguous_timeout")
        mpath = ufcopy / "sections" / "hosted-baseline" / "manifest.json"
        m = store.read_json(mpath)
        m["budget_ledger_sha256"] = policy.file_sha(ufcopy / "budget" / "ledger.jsonl")
        mpath.unlink()
        store.put_json(mpath, m)
        self.assertEqual(hosted_publication.inspect_hosted_disposition(ufcopy)["disclosure_eligibility"], "INELIGIBLE_UNRESOLVED_FINANCIAL")
        with self.assertRaises(policy.CheckError) as ctx_uf:
            hosted_publication.prepare_hosted_acceptance_receipt(
                ufcopy, reviewed_at="2026-12-30", basis="must block", review_source=b["review_source"]
            )
        self.assertIn("unresolved financial exposure", str(ctx_uf.exception))


_INTERNAL_ATT110 = _resolve_internal_att110_root()


@unittest.skipUnless(_INTERNAL_ATT110 is not None, "Internal ATT110 evidence not present on this checkout (portable coverage runs unconditionally)")
class HostedPublicationInternalATT110Tests(unittest.TestCase):
    """Read-only internal integration check against retained ATT110 evidence (never mutates ATT110)."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="welp_att113_att110_ro_"))
        assert _INTERNAL_ATT110 is not None
        snap_tars = sorted((_INTERNAL_ATT110 / "source-snapshot").glob("*.tar.gz"))
        self.assertTrue(snap_tars)
        self.snap_tar = snap_tars[0]
        relpaths = list(ATT110_SEALED_RELPATHS) + [str(self.snap_tar.relative_to(_INTERNAL_ATT110))]
        self.before = {rel: policy.file_sha(_INTERNAL_ATT110 / rel) for rel in relpaths}

    def tearDown(self) -> None:
        assert _INTERNAL_ATT110 is not None
        after = {rel: policy.file_sha(_INTERNAL_ATT110 / rel) for rel in self.before}
        shutil.rmtree(self.tmp, ignore_errors=True)
        self.assertEqual(after, self.before, "Internal baseline evidence was mutated!")

    def test_att110_readonly_snapshot_attribution_phase_costs_and_preservation(self):
        assert _INTERNAL_ATT110 is not None
        disp = hosted_publication.inspect_hosted_disposition(_INTERNAL_ATT110)
        self.assertEqual(disp["technical_verification"], "VERIFIED")
        self.assertEqual(disp["independent_review"], "COMPLETE")
        self.assertEqual(disp["publication_state"], "HELD_PRIVATE")
        self.assertEqual(disp["disclosure_eligibility"], "HOLD_REQUIRES_AUTHORITY_REVIEW")

        plain = hosted_publication.export_hosted_derivative(_INTERNAL_ATT110)
        self.assertEqual(plain["disposition"], "NOT_FOR_PUBLICATION")
        sci = Decimal(plain["financial"]["scientific_expenditure_usd"])
        qual = Decimal(plain["financial"]["qualification_expenditure_usd"])
        tot = Decimal(plain["financial"]["campaign_total_expenditure_usd"])
        self.assertGreater(sci, Decimal("0"))
        self.assertGreater(qual, Decimal("0"))
        self.assertEqual(sci + qual, tot)
        self.assertEqual(
            plain["implementation_attribution"]["executed_by"]["source_archive_sha256"],
            policy.file_sha(self.snap_tar),
        )
        raw_sum = store.read_json(_INTERNAL_ATT110 / "sections" / "hosted-baseline" / "summary.json")
        self.assertEqual(plain["capability_totals"]["pass"], raw_sum["capability_totals"]["pass"])
        self.assertEqual(plain["capability_totals"]["fail"], raw_sum["capability_totals"]["fail"])


if __name__ == "__main__":
    unittest.main()
