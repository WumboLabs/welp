"""Prospective /4 opt-in integration using canned native loopback responses only.

These tests never run a model: metadata, tokenization, and generation are all
provided by the synthetic endpoint used by the existing native admission tests.
"""
import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import support
from test_core_opt_in import cli, ordinary_authorization
from test_core_revision import framework, reseal, rewrite, sse, wire
from test_native_admission import GenericMeterBase
from welp_next import coding, m3, policy, preflight, publication, release_validation, reporting, runner, scored, store


class CoreV4RealOptIn(GenericMeterBase):
    def build_real_profile(self, *args, **kwargs):
        profile = super().build_real_profile(*args, **kwargs)
        profile['framework'] = framework(policy.METHODOLOGY_M4)
        return profile

    def apply_declaration(self, *, requirement='partial'):
        self.profile.update(
            capabilities={'sandbox': True, 'isolation_approval': 'synthetic isolated checks',
                          'native_tools': True, 'qualification_source': 'synthetic native witness',
                          'context_meter': {'contract': policy.CONTEXT_METER_CONTRACT,
                                            'adapter': self.adapter_ref, 'geometry_evidence': self.geometry_ref,
                                            'witnesses': self.witnesses}},
            coverage={'requirement': requirement})
        policy.validate_profile(self.profile, core_baseline=True)

    def provenance(self):
        path = support.write_campaign_provenance(self.campaign, self.campaign.name)
        return path, store.read_json(path)

    def grant_for(self, record):
        now = datetime.now(timezone.utc)
        observed = runner.observed_inventory()
        return {'activation': policy.CORE_BASELINE_ACTIVATION, 'campaign': self.profile['campaign_id'],
                'framework': policy.FRAMEWORK_M2, 'methodology': policy.METHODOLOGY_M4,
                'fixture_sha256': policy.PROSPECTIVE_CORE_FIXTURE_SHA256,
                'profile_id': self.profile['profile_id'], 'profile_revision': policy.digest(self.profile),
                'sections': ['baseline'], 'operator': 'synthetic test operator',
                'authorized_utc': (now - timedelta(hours=1)).isoformat(),
                'expires_utc': (now + timedelta(hours=1)).isoformat(),
                'implementation': {name: observed[name]['snapshot_sha256'] for name in ('source', 'fixtures')},
                'campaign_record_sha256': policy.digest(record)}

    @property
    def grant_path(self):
        return self.campaign / policy.CORE_BASELINE_ACTIVATION_FILENAME

    def assert_no_contact(self, action):
        before = dict(self.endpoint.counts)
        with patch.object(preflight, 'open_request', side_effect=AssertionError('unexpected endpoint contact')):
            with self.assertRaises(policy.CheckError):
                action()
        self.assertEqual(self.endpoint.counts, before)

    def ordinary_record(self, sections=None):
        now = datetime.now(timezone.utc)
        inventory = runner.observed_inventory()
        scope = {'expires_utc': (now + timedelta(hours=1)).isoformat(),
                 'fixture_sha256': policy.PROSPECTIVE_CORE_FIXTURE_SHA256,
                 'implementation': {name: inventory[name]['snapshot_sha256']
                                    for name in ('source', 'fixtures')},
                 'sections': sections or {'baseline': {'profile_revision': policy.digest(self.profile)}}}
        path = support.write_campaign_provenance(
            self.campaign, self.campaign.name,
            declared_utc=(now - timedelta(minutes=1)).isoformat(), core_authorization=scope)
        return path, store.read_json(path)

    def test_ordinary_baseline_admission_requires_exact_implementation_and_fixture(self):
        path, record = self.ordinary_record()
        auth = record['core_authorization']
        for field, value in (
                ('fixture_sha256', policy.CORE_BASELINE_FIXTURE_SHA256),
                ('implementation', {}),
                ('implementation', {**auth['implementation'], 'source': '0' * 64}),
                ('implementation', {**auth['implementation'], 'fixtures': '0' * 64}),
                ('implementation', {**auth['implementation'], 'extra': '0' * 64}),
                ('sections', {'baseline': {'profile_revision': '0' * 64}})):
            with self.subTest(field=field, value=value):
                rewrite(path, {**record, 'core_authorization': {**auth, field: value}})
                self.assert_no_contact(lambda: preflight.online(self.profile, core_baseline=True))
        for field in ('fixture_sha256', 'implementation'):
            with self.subTest(missing=field):
                altered = copy.deepcopy(record)
                del altered['core_authorization'][field]
                rewrite(path, altered)
                self.assert_no_contact(lambda: preflight.online(self.profile, core_baseline=True))
        rewrite(path, record)
        evidence = preflight.online(self.profile, core_baseline=True)
        self.assertTrue(evidence['ok'])
        self.assertEqual(evidence['core_baseline_activation']['grant'], record)
        self.assertTrue(policy.valid_core_baseline_receipt(
            self.profile, evidence['core_baseline_activation']))

    def test_ordinary_advanced_receipts_are_scoped_to_each_gate(self):
        revision = policy.digest(self.profile)
        sections = {name: {'profile_revision': revision, 'gate_sha256': policy.digest(name)}
                    for name in policy.ADVANCED_GATE_SECTIONS.values()}
        path, record = self.ordinary_record(sections)
        for section, scope in sections.items():
            with self.subTest(section=section):
                gate = scope['gate_sha256']
                self.assert_no_contact(lambda: preflight.online(
                    self.profile, advanced_section=section, gate_sha256='0' * 64))
                evidence = preflight.online(self.profile, advanced_section=section, gate_sha256=gate)
                self.assertTrue(evidence['ok'])
                self.assertNotIn('core_baseline_activation', evidence)
                receipt = evidence['core_advanced_activation']
                self.assertEqual(receipt['grant'], record)
                self.assertTrue(policy.valid_core_baseline_receipt(
                    self.profile, receipt, section=section, gate_sha256=gate))
                self.assertFalse(policy.valid_core_baseline_receipt(
                    self.profile, receipt, section='baseline'))
                self.assertFalse(policy.valid_core_baseline_receipt(
                    self.profile, receipt, section=section, gate_sha256='0' * 64))
                intent = {'accounting': policy.ATTEMPT_ACCOUNTING,
                          'core_advanced_activation': {'sha256': receipt['sha256'],
                                                       'checked_utc': receipt['checked_utc']}}
                self.assertTrue(policy.valid_core_baseline_intent(
                    self.profile, receipt, intent, section=section, gate_sha256=gate))
                self.assertFalse(policy.valid_core_baseline_intent(
                    self.profile, receipt, intent, section=section, gate_sha256='0' * 64))
        altered = copy.deepcopy(record)
        altered['core_authorization']['sections']['coding']['fixture_sha256'] = '0' * 64
        rewrite(path, altered)
        self.assert_no_contact(lambda: preflight.online(
            self.profile, advanced_section='coding', gate_sha256=sections['coding']['gate_sha256']))

    def test_ordinary_revocation_after_durable_intent_prevents_generation(self):
        path, record = self.ordinary_record()
        self.endpoint.completion = lambda body: (
            200, sse('42') if body.get('stream') else wire('canned synthetic response'))
        original_intent = store.generation_intent

        def revoke_after_intent(*args, **kwargs):
            original_intent(*args, **kwargs)
            path.unlink()

        with patch.object(store, 'generation_intent', side_effect=revoke_after_intent):
            result = runner.run(self.profile)
        self.assertEqual(result['state'], 'INTERRUPTED')
        self.assertEqual(self.endpoint.counts.get('chat/completions', 0), 0)
        attempt = store.section_path(self.campaign) / 'evidence/Q01/0001'
        intent = store.read_json(attempt / 'generation-0001-intent.json')
        self.assertEqual(intent['core_baseline_activation']['sha256'], policy.digest(record))
        self.assert_no_contact(lambda: runner.run(self.profile))
        rewrite(path, record)
        changed = copy.deepcopy(record)
        changed['core_authorization']['implementation']['source'] = '0' * 64
        rewrite(path, changed)
        self.assert_no_contact(lambda: runner.run(self.profile))
        renewed = copy.deepcopy(record)
        renewed['core_authorization']['expires_utc'] = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        rewrite(path, renewed)
        result = runner.run(self.profile)
        self.assertIn(result['state'], ('COMPLETED', 'COMPLETED_PARTIAL'))
        self.assertFalse((attempt / 'attempt.json').exists())
        self.assertFalse((attempt / 'response.raw').exists())
        self.assertEqual(store.read_json(attempt / 'generation-0001-intent.json'), intent)
        self.assertTrue(policy.evidence_complete(attempt.with_name('0002')))
        config = store.read_json(store.section_path(self.campaign) / 'run.json')
        self.assertTrue(policy.ordinary_core_run(config))
        self.assertEqual(config['core_baseline_activation']['grant'], record)
        self.assertEqual(store.read_json(attempt.parent.parent / 'Q02/0001/conditions.json')
                         ['preflight']['core_baseline_activation']['sha256'], policy.digest(renewed))
        path.unlink()
        with patch.object(preflight, 'open_request', side_effect=AssertionError('offline replay contacted endpoint')):
            reporting.report_section(self.campaign)
            self.assertTrue(release_validation.validate_section(self.campaign, 'baseline')['verified'])

    def test_profile_selector_and_saved_methodology_pins(self):
        explicit = support.write_profile(self.work, self.profile)
        for section in policy.ADVANCED_GATE_SECTIONS.values():
            with self.subTest(section=section):
                loaded = preflight.load_profile(explicit, core_baseline=True, section=section)
                self.assertEqual(loaded['framework']['methodology'], policy.METHODOLOGY_M4)
                with self.assertRaises(policy.CheckError):
                    preflight.load_profile(explicit, section=section)
        for section in ('runtime-performance', 'helicopterbench'):
            with self.subTest(section=section), self.assertRaises(policy.CheckError):
                preflight.load_profile(explicit, core_baseline=True, section=section)
        unpinned = copy.deepcopy(self.profile)
        del unpinned['framework']['methodology']
        self.assertEqual(preflight.core_profile(unpinned)['framework']['methodology'], policy.METHODOLOGY_M4)
        section = store.section_path(self.campaign)
        section.mkdir(parents=True)
        for methodology in (policy.METHODOLOGY_M2, policy.METHODOLOGY_M3, policy.METHODOLOGY_M4):
            with self.subTest(methodology=methodology):
                saved = copy.deepcopy(self.profile)
                saved['framework']['methodology'] = methodology
                rewrite(section / 'run.json', {'profile': saved})
                self.assertEqual(preflight.core_profile(unpinned)['framework']['methodology'], methodology)
                self.assertEqual(preflight.core_profile(
                    unpinned, 'advanced-reasoning')['framework']['methodology'], methodology)

    def test_planning_and_all_grant_bindings_fail_before_contact(self):
        profile_path = support.write_profile(self.work, self.profile)
        with patch.object(preflight, 'open_request', side_effect=AssertionError('planning contacted endpoint')):
            code, plan = cli('plan', '--profile', profile_path)
        self.assertEqual(code, 0, plan)
        self.assertEqual(plan['framework']['methodology'], policy.METHODOLOGY_M4)
        self.assertEqual(plan['fixture_sha256'], policy.PROSPECTIVE_CORE_FIXTURE_SHA256)
        self.assertFalse(plan['preflight']['contact']['endpoint'])
        self.assertFalse(self.endpoint.counts)
        self.assert_no_contact(lambda: runner.run(self.profile))
        self.assert_no_contact(lambda: preflight.online(self.profile, core_baseline=True))
        # Ordinary /3-style campaign authorization is never an alternative /4 grant.
        ordinary_authorization(self.profile)
        self.assert_no_contact(lambda: runner.run(self.profile))
        provenance_path, record = self.provenance()
        grant = self.grant_for(record)
        self.grant_path.write_bytes(b'{')
        self.assert_no_contact(lambda: runner.run(self.profile))
        for field, value in {
            'activation': 'other', 'campaign': 'other', 'framework': policy.FRAMEWORK,
            'methodology': policy.METHODOLOGY_M3, 'fixture_sha256': policy.CORE_BASELINE_FIXTURE_SHA256,
            'profile_id': 'other', 'profile_revision': '0' * 64, 'sections': ['baseline', 'coding'],
            'operator': ' ', 'authorized_utc': grant['expires_utc'], 'expires_utc': grant['authorized_utc'],
            'implementation': {}, 'campaign_record_sha256': '0' * 64,
        }.items():
            with self.subTest(field=field):
                rewrite(self.grant_path, {**grant, field: value})
                self.assert_no_contact(lambda: runner.run(self.profile))
        for field in ('implementation', 'campaign_record_sha256'):
            with self.subTest(missing=field):
                altered = copy.deepcopy(grant)
                del altered[field]
                rewrite(self.grant_path, altered)
                self.assert_no_contact(lambda: runner.run(self.profile))
        for component in ('source', 'fixtures'):
            with self.subTest(component=component):
                altered = copy.deepcopy(grant)
                altered['implementation'][component] = '0' * 64
                rewrite(self.grant_path, altered)
                self.assert_no_contact(lambda: runner.run(self.profile))
        rewrite(self.grant_path, grant)
        changed_profile = copy.deepcopy(self.profile)
        changed_profile['runtime']['engine']['version'] += '-changed'
        self.assert_no_contact(lambda: runner.run(changed_profile))
        rewrite(provenance_path, {**record, 'reason': 'changed provenance'})
        self.assert_no_contact(lambda: runner.run(self.profile))
        provenance_path.unlink()
        self.assert_no_contact(lambda: runner.run(self.profile))
        self.assertFalse((store.section_path(self.campaign) / 'run.json').exists())

    def test_authorization_interval_is_half_open(self):
        _, record = self.provenance()
        grant = self.grant_for(record)
        start = datetime.fromisoformat(grant['authorized_utc'])
        end = datetime.fromisoformat(grant['expires_utc'])
        def receipt(at):
            return {'grant': grant, 'sha256': policy.digest(grant), 'checked_utc': at.isoformat()}
        for at, valid in ((start - timedelta(microseconds=1), False), (start, True),
                          (end - timedelta(microseconds=1), True), (end, False)):
            with self.subTest(at=at):
                self.assertEqual(policy.valid_core_baseline_receipt(self.profile, receipt(at)), valid)

    def test_changed_measured_implementation_blocks_native_and_fresh_dispatch(self):
        _, record = self.provenance()
        grant = self.grant_for(record)
        rewrite(self.grant_path, grant)
        observed = runner.observed_inventory()
        for tree in ('source', 'fixtures'):
            with self.subTest(tree=tree):
                changed = copy.deepcopy(observed)
                changed[tree]['entries']['synthetic-changed-file'] = {'bytes': 1, 'sha256': '0' * 64, 'mode': 0o644}
                changed[tree]['snapshot_sha256'] = policy.digest(changed[tree]['entries'])
                with patch.object(runner, 'observed_inventory', return_value=changed):
                    self.assert_no_contact(lambda: preflight.online(self.profile, core_baseline=True))
                    self.assert_no_contact(lambda: runner.run(self.profile))
        self.assertFalse((store.section_path(self.campaign) / 'run.json').exists())

    def test_revocation_recovery_replay_and_downstream_boundaries(self):
        provenance_path, record = self.provenance()
        grant = self.grant_for(record)
        rewrite(self.grant_path, grant)
        self.endpoint.completion = lambda body: (
            200, sse('42') if body.get('stream') else wire('canned synthetic response'))
        section = store.section_path(self.campaign)
        original_intent = store.generation_intent

        def revoke_after_intent(*args, **kwargs):
            original_intent(*args, **kwargs)
            self.grant_path.unlink()

        with patch.object(store, 'generation_intent', side_effect=revoke_after_intent):
            status = runner.run(self.profile)
        self.assertEqual(status['state'], 'INTERRUPTED', status)
        self.assertEqual(self.endpoint.counts.get('chat/completions', 0), 0)
        attempt = section / 'evidence/Q01/0001'
        self.assertTrue((attempt / 'generation-0001-intent.json').is_file())
        self.assertFalse((attempt / 'response.raw').exists())
        self.assert_no_contact(lambda: runner.run(self.profile))
        # A fresh ordinary authorization cannot revive a grant-based /4 run.
        ordinary_authorization(self.profile)
        self.assert_no_contact(lambda: runner.run(self.profile))
        rewrite(provenance_path, record)
        expired = {**grant, 'expires_utc': (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()}
        rewrite(self.grant_path, expired)
        self.assert_no_contact(lambda: runner.run(self.profile))
        rewrite(self.grant_path, {**grant, 'implementation': {**grant['implementation'], 'source': '0' * 64}})
        self.assert_no_contact(lambda: runner.run(self.profile))
        rewrite(self.grant_path, grant)
        wrong = copy.deepcopy(self.profile)
        wrong['framework'] = framework(policy.METHODOLOGY_M3)
        self.assert_no_contact(lambda: runner.run(wrong))
        # A newly scoped grant cannot resume a scientifically compatible but
        # byte-different profile into the existing /4 capture.
        same_science = copy.deepcopy(self.profile)
        same_science['runtime']['engine']['version'] += '-changed'
        self.assertTrue(policy.compatible_profiles(self.profile, same_science))
        rewrite(self.grant_path, {**grant, 'profile_revision': policy.digest(same_science)})
        self.assert_no_contact(lambda: runner.run(same_science))
        rewrite(self.grant_path, grant)
        status = runner.run(self.profile)
        self.assertIn(status['state'], ('COMPLETED', 'COMPLETED_PARTIAL'), status)
        self.assertGreater(self.endpoint.counts.get('chat/completions', 0), 0)
        intent = store.read_json(attempt / 'generation-0001-intent.json')
        self.assertEqual(intent['core_baseline_activation']['sha256'], policy.digest(grant))
        self.grant_path.unlink()
        provenance_path.unlink()
        self.endpoint.close()
        with patch.object(preflight, 'open_request', side_effect=AssertionError('offline replay contacted endpoint')):
            reporting.report_section(self.campaign)
            reporting.report_campaign(self.campaign)
            config, model = reporting.finalized_model_evidence(section)
            self.assertEqual(config['profile'], self.profile)
            self.assertEqual(config['profile_revision'], policy.digest(self.profile))
            self.assertEqual(config['core_baseline_activation']['sha256'], policy.digest(grant))
            self.assertEqual(config['fixture_sha256'], policy.PROSPECTIVE_CORE_FIXTURE_SHA256)
            self.assertTrue(release_validation.validate_section(self.campaign, 'baseline')['verified'])
            decision = m3.decisions(self.campaign)
            self.assertEqual(decision['baseline']['profile_revision'], policy.digest(self.profile))
            self.assertEqual(decision['decisions']['scientific_admission'],
                             'QUALIFICATION_ONLY; no Advanced execution or release credit')
            self.assertEqual(decision['baseline']['methodology'], policy.METHODOLOGY_M4)
            self.assertEqual(decision['baseline']['evidence_kind'], 'REAL_MODEL')
            self.assertEqual(publication.export_campaign(self.campaign)['disposition'], 'NOT_FOR_PUBLICATION')
            with self.assertRaises(policy.CheckError):
                publication.export_campaign(self.campaign, acceptance={}, review_source=Path(__file__))
            with self.assertRaisesRegex(policy.CheckError, 'do not authorize Advanced'):
                m3.decisions(self.campaign, for_advanced=True)
            with self.assertRaisesRegex(policy.CheckError, 'missing or altered canonical /4 witness'):
                coding.plan(self.profile)
            persisted = Path(m3.decisions(self.campaign, persist=True)['evidence_path'])
            witness = store.read_json(persisted)
            rewrite(persisted, {**witness, 'inputs': {'priorities': ['coding']}})
            with self.assertRaisesRegex(policy.CheckError, 'missing or altered canonical /4 witness'):
                coding.plan(self.profile)
            rewrite(persisted, witness)
            decision = witness['decisions']['result']['decisions']['coding']['standard_eligibility']['decision']
            self.assertNotEqual(decision, 'ADVANCE')
            with self.assertRaisesRegex(policy.CheckError, f'coding.advancement: {decision}'):
                coding.plan(self.profile)
            for gate, args in ((scored._baseline, (self.profile,)),
                               (m3._progression, (self.campaign, self.profile, 'agentic'))):
                with self.subTest(gate=gate.__name__), self.assertRaises(policy.CheckError):
                    gate(*args)
            changed_profile = copy.deepcopy(self.profile)
            changed_profile['runtime']['engine']['version'] += '-changed'
            with self.assertRaisesRegex(policy.CheckError, 'progression.profile'):
                m3.baseline_evidence(self.campaign, changed_profile)
            self.assertTrue(model['effective_scores'])
        # Resealing the file list cannot make an altered durable intent authentic.
        path = section / 'evidence/Q02/0001/generation-0001-intent.json'
        original = path.read_bytes()
        attempt_record = (path.parent / 'attempt.json').read_bytes()
        manifest = (section / 'manifest.json').read_bytes()
        try:
            value = store.read_json(path)
            value['request']['seed'] = 999
            rewrite(path, value)
            reseal(section, path)
            with self.assertRaises(policy.CheckError):
                release_validation.validate_section(self.campaign, 'baseline')
        finally:
            path.write_bytes(original)
            (path.parent / 'attempt.json').write_bytes(attempt_record)
            (section / 'manifest.json').write_bytes(manifest)

    def test_canonical_campaign_location_is_not_borrowable(self):
        # A matching grant cannot turn a noncanonical profile into an authorized capture.
        self.profile['campaign_root'] = str(self.work / 'outside-canonical-root')
        self.profile['campaign_id'] = 'outside-canonical-root'
        self.campaign = Path(self.profile['campaign_root'])
        _, record = self.provenance()
        rewrite(self.grant_path, self.grant_for(record))
        self.assert_no_contact(lambda: runner.run(self.profile))
