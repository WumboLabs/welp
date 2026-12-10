"""Model-free publication checks for ordinary and qualification Core routes."""
import copy
import unittest
from unittest.mock import patch

import support
import test_core_opt_in as core_tests
from test_core_revision import framework, reseal, rewrite, sse, wire
from test_native_admission import GenericMeterBase
from welp_next import baseline, policy, preflight, publication, reporting, runner, store


class OrdinaryCoreV4Publication(GenericMeterBase):
    """Exercise the /3 ordinary closeout pattern with canned loopback responses."""

    def build_real_profile(self, *args, **kwargs):
        profile = super().build_real_profile(*args, **kwargs)
        profile['framework'] = framework(policy.METHODOLOGY_M4)
        return profile

    apply_declaration = core_tests.OrdinaryCorePublication.apply_declaration

    def test_ordinary_replay_acceptance_and_original_implementation(self):
        tasks = baseline.load_fixture(self.profile)['tasks']
        q04 = next(row['messages'] for row in tasks if row['id'] == 'Q04')
        self.endpoint.completion = lambda body: (
            200, sse('42') if body.get('stream') else
            wire('12 tonnes') if body['messages'] == q04 else wire('Canned incomplete answer.', 'length'))
        auth = core_tests.ordinary_authorization(self.profile)
        record = store.read_json(auth)
        inventory = runner.observed_inventory()
        record['core_authorization'].update(
            implementation={name: inventory[name]['snapshot_sha256']
                            for name in ('source', 'fixtures')},
            fixture_sha256=policy.PROSPECTIVE_CORE_FIXTURE_SHA256)
        rewrite(auth, record)
        self.assertEqual(runner.run(self.profile)['state'], 'COMPLETED')
        auth.unlink()
        self.endpoint.close()
        reporting.report_section(self.campaign)
        reporting.report_campaign(self.campaign)
        with patch.object(preflight, 'open_request', side_effect=AssertionError('offline replay contacted endpoint')):
            export = publication.export_campaign(self.campaign)
            section, = export['welp_sections']
            self.assertEqual(export['disposition'], 'NOT_FOR_PUBLICATION')
            self.assertEqual(section['methodology'], policy.METHODOLOGY_M4)
            self.assertEqual(section['fixture_sha256'], policy.PROSPECTIVE_CORE_FIXTURE_SHA256)
            self.assertEqual(section['implementation_sha256'], record['core_authorization']['implementation'])
            self.assertEqual(next(row['outcome'] for row in section['units'] if row['unit_id'] == 'Q04'), 'FAIL')
            binding = publication._partial_baseline_binding(section)
            partial = {**binding, 'unavailable_because': dict.fromkeys(binding['measurement_gaps'], 'No memory observer'),
                       'supported_conclusions': 'Capability evidence is resolved.',
                       'unsupported_conclusions': 'No complete performance claim.'}
            source = self.work / 'review.json'
            source.write_text('synthetic ordinary decision')
            receipt = core_tests.acceptance_for(
                self.campaign, {'baseline': section['manifest_sha256']}, source, partial_coverage=partial)
            rewrite(source, {k: v for k, v in receipt.items()
                             if k not in ('schema', 'reviewed_at', 'review_source_sha256')})
            receipt['review_source_sha256'] = policy.file_sha(source)
            accepted = publication.export_campaign(self.campaign, acceptance=receipt, review_source=source)
            self.assertEqual(accepted['disposition'], 'WEBSITE_READY')
            self.assertEqual(accepted['welp_sections'], export['welp_sections'])
            self.assertEqual(accepted['scientific_acceptance'], receipt)
            with self.assertRaisesRegex(policy.CheckError, 'original replay-verified'):
                publication.accepted_export(export, receipt, source)
            with self.assertRaisesRegex(policy.CheckError, 'exact finalized sections'):
                publication.export_campaign(self.campaign, acceptance={
                    **receipt, 'section_manifests': {'baseline': '0' * 64}}, review_source=source)
            run_path = store.section_path(self.campaign) / 'run.json'
            original = store.read_json(run_path)
            for tree in ('source', 'fixtures'):
                tampered = copy.deepcopy(original)
                tampered['execution_provenance']['observed_inventory'][tree]['snapshot_sha256'] = '0' * 64
                rewrite(run_path, tampered)
                reseal(store.section_path(self.campaign), run_path, attempt=False)
                with self.subTest(implementation=tree), self.assertRaises(policy.CheckError):
                    publication.export_campaign(self.campaign, acceptance=receipt, review_source=source)


class QualificationPublicationHolds(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir('publication-qualification-holds')
        self.addCleanup(support.shutil.rmtree, self.work, True)
        self.campaign = self.work / 'target'
        (self.campaign / 'summaries').mkdir(parents=True)
        self.source = self.work / 'source'
        store.section_path(self.source).mkdir(parents=True)

    def test_mutated_visibility_cannot_publish_qualification_or_reused_source(self):
        for method in (policy.METHODOLOGY_M3, policy.METHODOLOGY_M4):
            profile = {'framework': {'methodology': method}, 'evidence_kind': 'REAL_MODEL'}
            qualification = {'profile': profile, 'execution_provenance': {
                'campaign_record': {'activation': 'qualification'}}}
            ordinary = copy.deepcopy(qualification)
            ordinary['execution_provenance']['campaign_record'] = {'core_authorization': {}}
            rewrite(store.section_path(self.source) / 'run.json', qualification)
            for section, config in (
                    ('baseline', qualification),
                    ('coding', {**ordinary, 'gate': {'baseline': {'campaign_root': str(self.source)}}})):
                validation = {'sections': [{'section': section}], 'all_finalized_sections_verified': True}
                for disposition in ('WEBSITE_READY', 'WEBSITE_PUBLISHED'):
                    rewrite(self.campaign / 'summaries/website-publication.json',
                            {'disposition': disposition})
                    with self.subTest(method=method, section=section, disposition=disposition), \
                         patch.object(publication.release_validation, 'validate_campaign', return_value=validation), \
                         patch.object(store, 'inventory', return_value=(config, {})), \
                         self.assertRaisesRegex(policy.CheckError, 'qualification only'):
                        publication.export_campaign(self.campaign)

    def test_ordinary_advanced_cannot_publicly_reuse_a_held_v4_source(self):
        profile = {'framework': {'methodology': policy.METHODOLOGY_M4}, 'evidence_kind': 'REAL_MODEL'}
        ordinary = {'profile': profile, 'execution_provenance': {'campaign_record': {'core_authorization': {}}}}
        rewrite(store.section_path(self.source) / 'run.json', ordinary)
        (self.source / 'summaries').mkdir()
        rewrite(self.source / 'summaries/website-publication.json', {'disposition': 'NOT_FOR_PUBLICATION'})
        target = {**ordinary, 'gate': {'baseline': {'campaign_root': str(self.source)}}}
        validation = {'sections': [{'section': 'coding'}], 'all_finalized_sections_verified': True}
        for disposition, acceptance in (('WEBSITE_READY', None), ('NOT_FOR_PUBLICATION', {})):
            rewrite(self.campaign / 'summaries/website-publication.json', {'disposition': disposition})
            kwargs = {} if acceptance is None else {'acceptance': acceptance, 'review_source': self.work / 'review'}
            with self.subTest(disposition=disposition), \
                 patch.object(publication.release_validation, 'validate_campaign', return_value=validation), \
                 patch.object(store, 'inventory', return_value=(target, {})), \
                 self.assertRaisesRegex(policy.CheckError, 'reused /4 Baseline has a nonpublication hold'):
                publication.export_campaign(self.campaign, **kwargs)


class ReusedV4SourceEligibility(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir('publication-reused-v4')
        self.addCleanup(support.shutil.rmtree, self.work, True)
        self.source = self.work / 'source'
        self.section = store.section_path(self.source)
        self.section.mkdir(parents=True)
        (self.source / 'summaries').mkdir()
        self.visibility = self.source / 'summaries/website-publication.json'
        rewrite(self.visibility, {'disposition': 'WEBSITE_READY'})
        self.config = {'profile': {'profile_id': 'synthetic-profile',
                                   'coverage': {'requirement': 'full'}},
                       'profile_revision': 'a' * 64, 'unit_ids': ['capability', 'performance']}
        self.units = {}
        scores = {}
        for uid in self.config['unit_ids']:
            path = self.work / uid
            path.mkdir()
            (path / 'generation-0001-intent.json').touch()
            score = policy.derive_outcome('VALID', 'COMPLETE', 'SCORED_PASS', 'NONE')
            scores[uid] = score
            self.units[uid] = [dict(score, finalized=True, path=str(path))]
        category = {'planned': 1, 'applicable': 1, 'measured': 1,
                    'missing': [], 'excluded': {}, 'indeterminate': 0}
        self.model = {'effective_scores': scores, 'coverage': {
            'status': 'COMPLETE', 'categories': {
                'capability': copy.deepcopy(category), 'performance': copy.deepcopy(category)}}}

    def check_source(self):
        rewrite(self.section / 'model-summary.json', self.model)
        with patch.object(store, 'inventory', return_value=(self.config, self.units)):
            publication._require_reused_v4_baseline(self.source, self.config)

    def test_complete_and_valid_partial_performance_support_capability_credit(self):
        self.check_source()
        performance = self.model['coverage']['categories']['performance']
        self.model['coverage']['status'] = 'PARTIALLY_COMPLETE'
        performance.update(measured=0, missing=['performance'],
                           measurement_gaps={'performance': ['memory_consumption']})
        self.check_source()
        performance['measurement_gaps']['performance'] = ['original_timing_observations']
        with self.assertRaisesRegex(policy.CheckError, 'missing performance evidence'):
            self.check_source()

    def test_holds_invalid_missing_exclusions_and_unreviewed_unscorable_block_credit(self):
        for disposition in ('NOT_FOR_PUBLICATION', 'WEBSITE_BLOCKED'):
            rewrite(self.visibility, {'disposition': disposition})
            with self.subTest(disposition=disposition), self.assertRaisesRegex(policy.CheckError, 'hold'):
                self.check_source()
        rewrite(self.visibility, {'disposition': 'WEBSITE_READY'})
        original = copy.deepcopy(self.model)
        for defect in ('invalid', 'missing', 'excluded', 'unscorable', 'indeterminate'):
            self.model = copy.deepcopy(original)
            category = self.model['coverage']['categories']['capability']
            if defect == 'invalid':
                self.model['effective_scores']['capability']['execution'] = 'INVALID'
            elif defect == 'missing':
                category['missing'] = ['capability']
            elif defect == 'excluded':
                category['excluded'] = {'capability': 'UNSUPPORTED'}
            elif defect == 'unscorable':
                self.model['effective_scores']['capability']['reason'] = 'UNSCORABLE_ANSWER'
            else:
                category['indeterminate'] = 1
            with self.subTest(defect=defect), self.assertRaises(policy.CheckError):
                self.check_source()
