"""Text publication projections and acceptance at the independently tested replay boundary."""
import copy
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

import support
from test_core_opt_in import acceptance_for
from test_core_revision import profile_for, rewrite
from welp_next import baseline, policy, publication, release_validation, reporting, store


class TextPublication(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir('publication-text')
        self.addCleanup(shutil.rmtree, self.work)
        self.profile = profile_for(self.work, policy.METHODOLOGY_TEXT)
        self.profile.update(evidence_kind='REAL_MODEL', coverage={'requirement': 'full'},
                            context={'target': 16384})
        self.profile['runtime']['context_capacity'] = 16384
        self.campaign = Path(self.profile['campaign_root'])
        self.section = store.section_path(self.campaign)
        self.section.mkdir(parents=True)
        (self.section / 'manifest.json').write_text('synthetic manifest')
        (self.section / 'SECTION-REPORT.md').write_text('synthetic report')
        summaries = self.campaign / 'summaries'
        summaries.mkdir()
        rewrite(summaries / 'website-publication.json', {'disposition': 'NOT_FOR_PUBLICATION'})
        rewrite(summaries / 'classification.json', {'classification': 'NOT_ASSIGNED'})
        tasks = baseline.load_fixture(self.profile)['tasks']
        self.config = {
            'profile': self.profile, 'profile_revision': policy.digest(self.profile),
            'methodology': policy.METHODOLOGY_TEXT, 'fixture_sha256': policy.TEXT_CORE_FIXTURE_SHA256,
            'unit_ids': [task['id'] for task in tasks], 'excluded_units': {},
            'execution_provenance': {
                'campaign_record': {'core_authorization': {'text_contract': 'text-core/1'}},
                'observed_inventory': {name: {'snapshot_sha256': char * 64}
                                       for name, char in (('source', 'a'), ('fixtures', 'b'))}}}
        self.units = {}
        self.resolved = {}
        categories = {}
        for task in tasks:
            uid, category = task['id'], task['category']
            row = categories.setdefault(category, {
                'planned': 0, 'applicable': 0, 'measured': 0, 'scored': 0,
                'pass': 0, 'fail': 0, 'budget_limited': 0, 'indeterminate': 0,
                'excluded': {}, 'missing': [], 'unscored': [], 'status': 'COMPLETE'})
            row['planned'] += 1
            row['applicable'] += 1
            row['measured'] += 1
            score = policy.derive_outcome('VALID', 'COMPLETE', 'SCORED_PASS', 'NONE')
            if category != 'performance':
                row['scored'] += 1
                row['pass'] += 1
            path = self.work / 'attempts' / uid
            path.mkdir(parents=True)
            (path / 'generation-0001-intent.json').touch()
            self.units[uid] = [dict(score, finalized=True, path=str(path))]
            self.resolved[uid] = dict(score)
        self.model = {'effective_scores': self.resolved,
                      'coverage': {'status': 'COMPLETE', 'categories': categories},
                      'performance': [], 'memory': {}}
        self.validation = {'sections': [{'section': 'baseline'}],
                           'all_finalized_sections_verified': True}
        self.source = self.work / 'private-decision'
        self.source.write_text('Synthetic owner review; never a real acceptance.')
        self.receipt = acceptance_for(self.campaign, {
            'baseline': policy.file_sha(self.section / 'manifest.json')}, self.source)

    def export(self, **kwargs):
        # The validator and finalized_model_evidence are exercised end-to-end in
        # Text Core tests; these controls isolate their publication consumer.
        with patch.object(release_validation, 'validate_campaign', return_value=self.validation), \
             patch.object(store, 'inventory', return_value=(self.config, self.units)), \
             patch.object(reporting, 'finalized_model_evidence', return_value=(self.config, self.model)):
            return publication.export_campaign(self.campaign, **kwargs)

    def accept(self):
        return self.export(acceptance=self.receipt, review_source=self.source)

    def test_export_and_accept_preserve_separate_counts_and_original_findings(self):
        cap = self.model['coverage']['categories']['instruction_following']
        uid = next(task for task in self.config['unit_ids'] if task.startswith('Q'))
        fail = policy.derive_outcome('VALID', 'COMPLETE', 'SCORED_FAIL', 'NONE')
        self.resolved[uid].update(fail)
        self.units[uid][0].update(fail)
        cap['pass'] -= 1
        cap['fail'] += 1
        self.model['coverage']['status'] = 'COMPLETE_WITH_DOCUMENTED_LIMITATIONS'
        value = self.export()
        section, = value['welp_sections']
        categories = section['coverage']['categories']
        self.assertEqual(sum(r['planned'] for r in categories.values()), 60)
        self.assertEqual(categories['textual tool proxies']['planned'], 2)
        self.assertNotIn('tool_use', categories)
        self.assertEqual(categories['performance']['planned'], 2)
        self.assertNotIn('tool-recovery-01', {row['unit_id'] for row in section['units']})
        self.assertEqual(next(row['outcome'] for row in section['units'] if row['unit_id'] == uid), 'FAIL')
        self.assertIn('58 planned capabilities, 58 applicable, 58 measured, 58 definitively scored',
                      ' '.join(value['quality']['key_guardrails']))
        self.assertIn('Text Core performance COMPLETE: 2 planned, 2 applicable, 2 fully measured workloads.',
                      ' '.join(value['quality']['key_guardrails']))
        accepted = self.accept()
        self.assertEqual(accepted['welp_sections'], value['welp_sections'])
        self.assertEqual(accepted['scientific_acceptance'], self.receipt)
        self.assertEqual(accepted['disposition'], 'WEBSITE_READY')
        self.assertIn('separate owner authorization', accepted['reason'])
        with self.assertRaisesRegex(policy.CheckError, 'original replay-verified Text'):
            publication.accepted_export(value, self.receipt, self.source)
        with self.assertRaisesRegex(policy.CheckError, 'original replay-verified Text'):
            publication._accepted_export(value, self.receipt, self.source, verified_ordinary_core=True)
        other = copy.deepcopy(value)
        other['welp_sections'][0]['methodology'] = policy.METHODOLOGY_M4
        other['welp']['snapshot'] = policy.METHODOLOGY_M4
        other['profile_conditions'][0]['framework']['methodology'] = policy.METHODOLOGY_M4
        with self.assertRaisesRegex(policy.CheckError, 'original replay-verified ordinary'):
            publication._accepted_export(other, self.receipt, self.source, verified_text_core=True)

    def test_unsupported_routes_explicit_holds_and_unverified_campaign_are_rejected(self):
        record = self.config['execution_provenance']['campaign_record']
        for change in ({}, {'text_contract': 'text-core/other'}):
            record['core_authorization'] = change
            with self.subTest(change=change), self.assertRaisesRegex(policy.CheckError, 'Text Core export is not authorized'):
                self.export()
        record['core_authorization'] = {'text_contract': 'text-core/1'}
        self.profile['evidence_kind'] = 'SOFTWARE_TEST'
        with self.assertRaisesRegex(policy.CheckError, 'Text Core export is not authorized'):
            self.export()
        self.profile['evidence_kind'] = 'REAL_MODEL'
        visibility = self.campaign / 'summaries/website-publication.json'
        rewrite(visibility, {'disposition': 'NOT_FOR_PUBLICATION', 'reason': 'Private owner hold'})
        with self.assertRaisesRegex(policy.CheckError, 'explicit Text Core nonpublication hold'):
            self.export()
        rewrite(visibility, {'disposition': 'WEBSITE_BLOCKED'})
        with self.assertRaisesRegex(policy.CheckError, 'exceptional website hold'):
            self.accept()
        self.validation['all_finalized_sections_verified'] = False
        with self.assertRaisesRegex(policy.CheckError, 'replay-verified'):
            self.export()

    def test_partial_missing_excluded_and_unreviewed_rubric_block_acceptance(self):
        coverage = self.model['coverage']
        original = copy.deepcopy(coverage)
        for defect in ('partial', 'missing', 'excluded', 'rubric', 'invalid'):
            self.model['coverage'] = coverage = copy.deepcopy(original)
            category = coverage['categories']['instruction_following']
            uid = next(task for task in self.config['unit_ids'] if task.startswith('Q'))
            old = copy.deepcopy(self.resolved[uid])
            if defect == 'partial':
                coverage['status'] = 'PARTIALLY_COMPLETE'
            elif defect == 'missing':
                category['measured'] -= 1
                category['missing'] = [uid]
            elif defect == 'excluded':
                category['excluded'] = {uid: 'UNSUPPORTED'}
                category['applicable'] -= 1
                category['measured'] -= 1
            elif defect == 'rubric':
                coverage['status'] = 'COMPLETE_WITH_DOCUMENTED_LIMITATIONS'
                category.update(scored=category['scored'] - 1, **{'pass': category['pass'] - 1},
                                indeterminate=1, unscored=[uid])
                self.resolved[uid].update(policy.derive_outcome('VALID', 'COMPLETE', 'NOT_SCOREABLE', 'NONE'),
                                          reason='RUBRIC_INDETERMINATE')
            else:
                self.resolved[uid].update(outcome='INVALID', execution='INVALID')
            with self.subTest(defect=defect), self.assertRaises(policy.CheckError):
                self.accept()
            self.resolved[uid] = old
            self.model['effective_scores'] = self.resolved

    def test_unscorable_and_budget_limited_require_the_original_documented_review(self):
        category = self.model['coverage']['categories']['instruction_following']
        unscorable, limited = [uid for uid in self.config['unit_ids'] if uid.startswith('Q')][:2]
        outcomes = {
            unscorable: policy.derive_outcome('VALID', 'INCOMPLETE', 'NOT_SCOREABLE', 'NONE'),
            limited: policy.derive_outcome('VALID', 'INCOMPLETE', 'NOT_SCOREABLE', 'BUDGET')}
        for uid, score in outcomes.items():
            self.resolved[uid].update(score)
            self.units[uid][0].update(score)
        category.update(scored=category['scored'] - 2, **{'pass': category['pass'] - 2},
                        budget_limited=1, indeterminate=1, unscored=[unscorable, limited])
        self.model['coverage']['status'] = 'COMPLETE_WITH_DOCUMENTED_LIMITATIONS'
        with self.assertRaisesRegex(policy.CheckError, 'basis must acknowledge'):
            self.accept()
        self.receipt['basis'] = 'Accepted with the unscorable outcome retained.'
        with self.assertRaisesRegex(policy.CheckError, 'original owner decision'):
            self.accept()
        self.source.write_text(f'{unscorable}: UNSCORABLE_ANSWER\n')
        self.receipt['review_source_sha256'] = policy.file_sha(self.source)
        accepted = self.accept()
        summary = ' '.join(accepted['quality']['key_guardrails'])
        self.assertIn('58 applicable, 56 definitively scored', summary)
        self.assertIn('1 BUDGET_LIMITED, 1 indeterminate (UNSCORABLE_ANSWER)', summary)
        rows = {row['unit_id']: row for row in accepted['welp_sections'][0]['units']}
        self.assertEqual(rows[unscorable]['reason'], 'UNSCORABLE_ANSWER')
        self.assertEqual(rows[limited]['reason'], 'BUDGET_LIMITED')

    def test_receipt_and_private_source_are_bound(self):
        for change in ({'campaign_id': 'other'}, {'section_manifests': {'baseline': '0' * 64}},
                       {'review_source_sha256': '0' * 64}, {'decision': 'PENDING_HUMAN_REVIEW'}):
            receipt = dict(self.receipt, **change)
            with self.subTest(change=change), self.assertRaises(policy.CheckError):
                self.export(acceptance=receipt, review_source=self.source)
        self.source.write_text('Changed original decision')
        with self.assertRaisesRegex(policy.CheckError, 'decision source mismatch'):
            self.accept()
