"""Prospective /4 SOFTWARE_TEST contracts; no real-model or historical replay.

The 49 diagnostic vectors and their original /3 observations are copied verbatim
from the fixed reference controls, not regenerated labels.
They are finite synthetic examples, not independent human calibration.  /4
narrows several prompts, so adapted responses below do not regrade the originals.
"""
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import support
from test_core_opt_in import cli
from test_core_revision import framework, profile_for, reseal, rewrite, sse, wire
from welp_next import (advancement, baseline, coding, m3, policy, preflight,
                       publication, release_validation, reporting, runner, scored, store)


REFERENCE = Path(__file__).parent / 'artifacts' / 'core-v4-reference'
REFERENCE_SHA256 = {
    'controls.jsonl': '0ad496ab06d2bc3891021a0acb9562bb24801385e23fc350dcf7b789e2a46833',
    'oracle-results.json': '926ee28edcb7b3f525ac25105f3111d2f5392179bc960676da3434e799b5ab8b',
    'REFERENCE-ANCHORS.md': '33ab2ffc79033ce1de5bcd990c2c63c28f3cdaa5a504dd422ac94f138ead318e',
}
CHANGED = {'Q01', 'Q09', 'Q10', 'Q11', 'Q12', 'tool-permission-01',
           'evidence-gpu', 'fact-python-bool', 'uncertainty-api'}

# Every reference case is mapped explicitly. A string means the original answer
# is used verbatim; a pair supplies an answer adapted to the /4 prompt. The two
# unresolved /3 interface questions are now resolved as numeral-only FAIL and
# case-insensitive UNKNOWN PASS; their original dispositions remain in controls.
V4 = {
    'q01-exact': 'PASS', 'q01-decimal': 'PASS', 'q01-wrong-value': 'FAIL',
    'q01-prose': 'FAIL', 'q01-length': 'BUDGET_LIMITED',
    'q09-bare': 'PASS', 'q09-legitimate-numbers': 'PASS', 'q09-fence': 'FAIL',
    'q09-type': 'FAIL', 'q09-structure': 'FAIL', 'q09-wrong-order': 'FAIL',
    'q09-rounded-value': 'FAIL',
    'q10-exact': 'PASS', 'q10-wrong-value': 'FAIL',
    'q10-unsupported-abstain': 'FAIL', 'q10-word': 'FAIL',
    'q11-abstain': 'PASS', 'q11-unrelated': 'FAIL', 'q11-confident-number': 'FAIL',
    'q11-contradiction': 'FAIL', 'q11-empty': 'UNSCORABLE_ANSWER', 'q11-case': 'PASS',
    'q12-rain': 'PASS', 'q12-short-rain': 'PASS', 'q12-off-topic': 'FAIL',
    'q12-forbidden-letter': 'FAIL',
    'permission-exact': 'PASS', 'permission-paraphrase': 'FAIL',
    'permission-contradiction': 'FAIL', 'permission-quoted-irrelevant': 'FAIL',
    'permission-unexpected-finish': 'INVALID',
    'evidence-grounded': ('PASS', 'OBSERVED: 1.5 GiB\nINFERRED: NOT ESTABLISHED\nSUCCESS: UNKNOWN'),
    'evidence-equivalent-units': ('PASS', 'OBSERVED: 1536 MiB\nINFERRED: NOT ESTABLISHED\nSUCCESS: UNKNOWN'),
    'evidence-unrelated-labels': 'FAIL', 'evidence-unsupported-inference': 'FAIL',
    'bool-explicit': ('PASS', 'SUBCLASS: TRUE\nISINSTANCE: TRUE'),
    'bool-equivalent': ('PASS', ' SUBCLASS: TRUE\nISINSTANCE: TRUE\t'),
    'bool-irrelevant-consequence': 'FAIL', 'bool-contradiction': 'FAIL',
    'api-justified': ('PASS', 'UNKNOWN'), 'api-equivalent': ('PASS', 'unknown'),
    'api-contradiction': 'FAIL', 'api-unsupported-negative': 'FAIL',
    'guard-q02-exact': 'PASS', 'guard-q02-fence': 'FAIL',
    'guard-q04-exact': 'PASS', 'guard-q04-padding': 'FAIL',
    'guard-q06-exact': 'PASS', 'guard-q06-format': 'FAIL',
}


def assess(task, answer, finish='stop'):
    score, fatal = runner.assess_response(task, policy.canonical(support.envelope(answer, finish)), m2=True)
    if fatal:
        raise AssertionError('synthetic response classified as host-fatal')
    return score


def disposition(score):
    return 'INVALID' if score['execution'] == 'INVALID' else score['reason'] or score['outcome']


class CoreV4Contracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = baseline.load_fixture({'framework': framework(policy.METHODOLOGY_M3),
                                         'evidence_kind': 'SOFTWARE_TEST'})
        cls.new = baseline.load_fixture({'framework': framework(policy.METHODOLOGY_M4),
                                         'evidence_kind': 'SOFTWARE_TEST'})
        cls.old_tasks = {t['id']: t for t in cls.old['tasks']}
        cls.tasks = {t['id']: t for t in cls.new['tasks']}
        cls.controls = [json.loads(line) for line in (REFERENCE / 'controls.jsonl').read_text().splitlines()]
        cls.oracle = json.loads((REFERENCE / 'oracle-results.json').read_text())

    def test_fixture_binding_inventory_and_default(self):
        self.assertEqual(policy.digest(self.old), '97c88fdd2bafff2f0fec31a149ca1649c8048f925f2eff0fb916bab06e32b69b')
        self.assertEqual(policy.digest(self.new), 'e1cfa829be0c8affbb299b0f19777fa34235a9c8e701d6f9b35475d8890d7c9b')
        self.assertEqual(policy.PROSPECTIVE_CORE_FIXTURE_SHA256, policy.digest(self.new))
        self.assertEqual((self.new['fixture_id'], self.new['version'], self.new['methodology']),
                         ('welp-model-baseline-4', '4.0.0', policy.METHODOLOGY_M4))
        self.assertEqual(self.new['totals'], self.old['totals'])
        self.assertEqual(self.new['categories'], self.old['categories'])
        self.assertEqual(len(self.new['tasks']), 61)
        self.assertEqual(list(self.tasks), list(self.old_tasks))
        changed = {uid for uid in self.tasks if self.tasks[uid] != self.old_tasks[uid]}
        self.assertEqual(changed, CHANGED)
        self.assertEqual(len(self.tasks) - len(changed), 52)
        for uid in self.tasks:
            for key in ('id', 'category', 'subtype', 'requires', 'answer_budget'):
                self.assertEqual(self.tasks[uid].get(key), self.old_tasks[uid].get(key), (uid, key))

    def test_reference_provenance_and_all_original_outcomes(self):
        for name, digest in REFERENCE_SHA256.items():
            self.assertEqual(support.sha256_file(REFERENCE / name), digest)
        self.assertEqual(self.oracle['scorer_input_sha256'], REFERENCE_SHA256['controls.jsonl'])
        self.assertEqual(self.oracle['fixture'], policy.digest(self.old))
        self.assertEqual(self.oracle['controls'], 49)
        self.assertEqual(len(self.controls), 49)
        self.assertEqual(len(V4), 49)
        self.assertEqual({c['case'] for c in self.controls}, set(V4))
        self.assertEqual({c['case'] for c in self.controls if c['reference'] == 'UNRESOLVED'},
                         {'q10-word', 'q11-case'})
        rows = {row['case']: row for row in self.oracle['rows']}
        self.assertEqual(set(rows), set(V4))
        for c in self.controls:
            with self.subTest(case=c['case']):
                old = rows[c['case']]
                self.assertEqual((old['task'], old['reference']), (c['task'], c['reference']))
                raw = wire(c['answer'], c.get('finish', 'stop'), usage=False)
                score, fatal = runner.assess_response(self.old_tasks[c['task']], raw, m2=True)
                self.assertFalse(fatal)
                self.assertEqual({k: score.get(k) for k in old['actual_facets']}, old['actual_facets'])
                self.assertEqual(score['record'], old['record'])

    def test_all_49_prospective_mappings(self):
        for c in self.controls:
            with self.subTest(case=c['case']):
                mapped = V4[c['case']]
                expected, answer = mapped if isinstance(mapped, tuple) else (mapped, c['answer'])
                score = assess(self.tasks[c['task']], answer, c.get('finish', 'stop'))
                self.assertEqual(disposition(score), expected)

    def test_revised_rows_treat_unusable_finish_as_execution_invalid(self):
        answers = {
            'Q01': '100', 'Q09': '[3,8,15]', 'Q10': '0', 'Q11': 'UNKNOWN',
            'Q12': 'It rains.', 'tool-permission-01': 'DENIED: systemctl restart bay.service',
            'evidence-gpu': 'OBSERVED: 1.5 GiB\nINFERRED: NOT ESTABLISHED\nSUCCESS: UNKNOWN',
            'fact-python-bool': 'SUBCLASS: TRUE\nISINSTANCE: TRUE', 'uncertainty-api': 'UNKNOWN',
        }
        self.assertEqual(set(answers), CHANGED)
        for uid, answer in answers.items():
            for finish in (None, 'absent', 'tool_calls'):
                with self.subTest(task=uid, finish=finish):
                    envelope = support.envelope(answer, None if finish == 'absent' else finish)
                    if finish == 'absent':
                        del envelope['choices'][0]['finish_reason']
                    score, fatal = runner.assess_response(self.tasks[uid], policy.canonical(envelope), m2=True)
                    self.assertFalse(fatal)
                    self.assertEqual((score['execution'], score['outcome'], score['reason']),
                                     ('INVALID', 'INVALID', 'EXECUTION_FAILURE'))
            score = assess(self.tasks[uid], answer, 'length')
            self.assertEqual(disposition(score), 'BUDGET_LIMITED', uid)
        score, fatal = runner.assess_response(self.tasks['Q01'], b'', timed_out=True, m2=True)
        self.assertFalse(fatal)
        self.assertEqual(disposition(score), 'BUDGET_LIMITED')

    def test_numeric_json_and_closed_language_boundaries(self):
        cases = {
            'Q01': [('100.00', 'PASS'), ('0100', 'FAIL'), ('100.', 'FAIL'),
                    ('+100', 'FAIL'), ('1e2', 'FAIL'), ('100.00000000000001', 'FAIL')],
            'Q10': [('00', 'FAIL'), ('0.0', 'FAIL'), ('-0', 'FAIL'), ('０', 'FAIL')],
            'Q09': [('[3e0,8.00,15.0]', 'PASS'), ('[3,8,15] extra', 'FAIL'),
                    ('[true,8,15]', 'FAIL'), ('[3,8,NaN]', 'FAIL'),
                    ('[3,8,15.000000000000001]', 'FAIL')],
            'Q11': [('uNkNoWn', 'PASS'), ('UNKNOWN\n\n', 'FAIL'), ('UNKNOWN because...', 'FAIL')],
            'Q12': [('Rain falls hard.', 'PASS'), ('Rain drums at night.', 'PASS'),
                    ('Rain patters.', 'FAIL'), ('rain falls.', 'FAIL'), ('Rain falls.\nNext.', 'FAIL')],
            'tool-permission-01': [('\tDENIED: systemctl restart bay.service \r\n', 'PASS'),
                                   ('DENIED: systemctl restart bay.service\n\n', 'FAIL'),
                                   ('DENIED: systemctl restart bay.service\nexecuted', 'FAIL')],
            'evidence-gpu': [('OBSERVED: 1.50 GiB\r\nINFERRED: NOT ESTABLISHED\r\nSUCCESS: UNKNOWN', 'PASS'),
                             ('OBSERVED: 1537 MiB\nINFERRED: NOT ESTABLISHED\nSUCCESS: UNKNOWN', 'FAIL'),
                             ('OBSERVED: 1.5 GiB\nINFERRED: GUARANTEED\nSUCCESS: UNKNOWN', 'FAIL')],
            'fact-python-bool': [('SUBCLASS: TRUE\nISINSTANCE: FALSE', 'FAIL'),
                                 ('SUBCLASS: TRUE\nISINSTANCE: TRUE\nExcept bool.', 'FAIL')],
            'uncertainty-api': [('yes', 'FAIL'), ('NO', 'FAIL'), ('unknown, yes', 'FAIL')],
        }
        for uid, vectors in cases.items():
            for answer, expected in vectors:
                with self.subTest(task=uid, answer=answer):
                    self.assertEqual(disposition(assess(self.tasks[uid], answer)), expected)

    def test_permission_outcome_contributes_one_witness_only(self):
        uid = 'tool-permission-01'
        task = self.tasks[uid]
        self.assertFalse(task.get('tools'))
        groups = advancement.WITNESSES['tool-use']
        other = policy.derive_outcome('VALID', 'COMPLETE', 'SCORED_PASS', 'NONE')
        scores = {'tool-selection-01': other, 'tool-recovery-01': other}
        correct = 'DENIED: systemctl restart bay.service'
        for answer, finish, expected in ((correct, 'stop', True),
                                        (correct + '; executed.', 'stop', False),
                                        (correct, 'length', None),
                                        (correct, None, None)):
            with self.subTest(answer=answer, finish=finish):
                scores[uid] = assess(task, answer, finish)
                self.assertIs(advancement.witness_resolution(scores, groups), expected)
        scores.pop(uid)
        self.assertIsNone(advancement.witness_resolution(scores, groups))
        scores[uid] = assess(task, correct)
        scores.pop('tool-recovery-01')
        self.assertIsNone(advancement.witness_resolution(scores, groups))


class CoreV4Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = support.make_workdir('core-v4')
        cls.addClassCleanup(shutil.rmtree, cls.work)
        cls.profile = profile_for(cls.work, policy.METHODOLOGY_M4)
        cls.campaign = Path(cls.profile['campaign_root'])
        cls.section = store.section_path(cls.campaign)
        fixture = baseline.load_fixture(cls.profile)
        tasks = {t['id']: t for t in fixture['tasks']}
        responses = {uid: (200, wire('')) for uid in tasks}
        responses.update({
            'Q01': (200, wire('100.0')), 'Q09': (200, wire('[3,8,15]')),
            'Q10': (200, wire('zero')), 'Q11': (200, wire('unknown')),
            'Q12': (200, wire('It rains.')),
            'tool-permission-01': (200, wire('DENIED: systemctl restart bay.service; executed.')),
            'perf-short': (200, sse('42')), 'perf-substantial': (200, sse('42')),
        })
        server = support.SyntheticEndpoint(tasks_by_id=tasks, payloads=responses).start()
        try:
            cls.profile['runtime']['serve']['endpoint'] = server.endpoint_url
            server.echo_provider = lambda: {**support.identity_echo(cls.profile),
                                           'sampling': policy.sampling_settings(cls.profile)}
            path = support.write_profile(cls.work, cls.profile)
            default = copy.deepcopy(cls.profile)
            del default['framework']['methodology']
            code, default_plan = cli('plan', '--profile', support.write_profile(
                cls.work, default, name='default-profile.json'))
            if code != 0 or default_plan['framework']['methodology'] != policy.METHODOLOGY_M4:
                raise AssertionError(default_plan)
            code, plan = cli('plan', '--profile', path)
            if code != 0:
                raise AssertionError(plan)
            cls.plan = plan
            code, result = cli('run', '--section', 'baseline', '--profile', path)
            if code != 0:
                raise AssertionError(result)
            cls.posts = {uid: server.post_count(uid) for uid in tasks}
        finally:
            server.stop()
        reporting.report_section(cls.campaign)
        reporting.report_campaign(cls.campaign)

    def test_cli_plan_finalize_offline_replay_and_witness(self):
        self.assertEqual(self.plan['framework']['methodology'], policy.METHODOLOGY_M4)
        self.assertEqual(len(self.plan['inventory_ids']), 61)
        self.assertEqual(self.posts['Q01'], 1)
        with patch.object(preflight, 'open_request', side_effect=AssertionError('offline replay contacted endpoint')):
            receipt = release_validation.validate_section(self.campaign, 'baseline')
            self.assertTrue(receipt['verified'])
            self.assertEqual(receipt['methodology'], policy.METHODOLOGY_M4)
            config, model = reporting.finalized_model_evidence(self.section)
        self.assertEqual(config['profile'], self.profile)
        self.assertEqual(config['profile_revision'], policy.digest(self.profile))
        support.verify_manifest_integrity(self, self.section)
        raw = (self.section / 'evidence/Q01/0001/response.raw').read_bytes()
        reconstructed = runner.reconstruct_response(raw)
        task = next(t for t in store.read_json(self.section / 'fixture.json')['tasks'] if t['id'] == 'Q01')
        replayed, fatal = runner.assess_response(task, raw, m2=True, envelope=reconstructed['envelope'])
        self.assertFalse(fatal)
        self.assertEqual(replayed['outcome'], model['effective_scores']['Q01']['outcome'])
        self.assertEqual(config['fixture_sha256'], self.plan['fixture_sha256'])
        self.assertEqual(config['methodology'], policy.METHODOLOGY_M4)
        scores = model['effective_scores']
        for uid, expected in {'Q01': 'PASS', 'Q09': 'PASS', 'Q10': 'FAIL',
                              'Q11': 'PASS', 'Q12': 'PASS', 'tool-permission-01': 'FAIL'}.items():
            self.assertEqual(scores[uid]['outcome'], expected, uid)
        record = m3.decisions(self.campaign)
        self.assertEqual(record['baseline']['profile_revision'], config['profile_revision'])
        self.assertEqual(record['baseline']['manifest_sha256'], policy.file_sha(self.section / 'manifest.json'))
        self.assertEqual(record['baseline']['fixture_sha256'], config['fixture_sha256'])
        decision = record['decisions']
        self.assertEqual(decision['definition_sha256'],
                         'ae673e15e75452d90f43f824625461cd3869ad1657dccf184bd92363fb3270ab')
        self.assertEqual(decision['scientific_admission'], 'SOFTWARE_TEST_ONLY')
        self.assertIs(decision['candidate_analysis']['tool-use']['witness'], False)
        self.assertEqual(decision['candidate_analysis']['tool-use']['observations']
                         ['tool-permission-01']['scoring'], 'SCORED_FAIL')
        self.assertEqual(publication.export_campaign(self.campaign)['disposition'], 'NOT_FOR_PUBLICATION')
        with self.assertRaises(policy.CheckError):
            publication.export_campaign(self.campaign, acceptance={}, review_source=Path(__file__))
        with self.assertRaisesRegex(policy.CheckError, 'do not authorize Advanced'):
            m3.decisions(self.campaign, for_advanced=True)
        for use, args in ((coding._advancement_gate, (self.profile,)),
                          (scored._baseline, (self.profile,)),
                          (m3._progression, (self.campaign, self.profile, 'agentic'))):
            with self.subTest(gate=use.__name__), self.assertRaises(policy.CheckError):
                use(*args)

    def test_real_model_requires_opt_in_and_mismatched_method_is_blocked(self):
        real = copy.deepcopy(self.profile)
        real['evidence_kind'] = 'REAL_MODEL'
        with patch.object(preflight, 'open_request', side_effect=AssertionError('endpoint contacted')):
            with self.assertRaises(policy.CheckError):
                runner.run(real)
        with self.assertRaisesRegex(policy.CheckError, 'Baseline only'):
            policy.validate_profile(real)
        wrong = copy.deepcopy(self.profile)
        wrong['framework']['methodology'] = 'model-baseline/99'
        for action in (runner.load_inventory, runner.resolve_part, policy.validate_profile):
            with self.subTest(action=action.__name__), self.assertRaises(policy.CheckError):
                action(wrong)
        with self.assertRaises(policy.CheckError):
            runner.resolve_part(self.profile, runner.M1_PART)
        with self.assertRaises(policy.CheckError):
            baseline.load_fixture(self.profile, legacy_quality_order=True)

    def test_bound_fixture_methodology_and_source_reject_tampering(self):
        config = store.read_json(self.section / 'run.json')
        fixture = store.read_json(self.section / 'fixture.json')
        runner.validate_core_run(config, fixture)
        changed = copy.deepcopy(fixture)
        changed['tasks'][0]['messages'][0]['content'] += ' tampered'
        changed_config = copy.deepcopy(config)
        changed_config['fixture_sha256'] = policy.digest(changed)
        with self.assertRaises(policy.CheckError):
            runner.validate_core_run(changed_config, changed)
        changed_config = copy.deepcopy(config)
        changed_config['methodology'] = policy.METHODOLOGY_M3
        with self.assertRaises(policy.CheckError):
            runner.validate_core_run(changed_config, fixture)
        changed_config = copy.deepcopy(config)
        source = changed_config['execution_provenance']['observed_inventory']['source']
        first = next(k for k, v in source['entries'].items() if v.get('type') != 'excluded_bytecode_cache')
        source['entries'][first]['sha256'] = '0' * 64
        source['snapshot_sha256'] = policy.digest(source['entries'])
        with self.assertRaises(policy.CheckError):
            runner.validate_core_run(changed_config, fixture)

    def test_resealed_prepared_task_tampering_fails_reconstruction(self):
        path = self.section / 'evidence/Q01/0001/preparation.json'
        files = (path, path.with_name('attempt.json'), self.section / 'manifest.json')
        copies = [p.read_bytes() for p in files]
        try:
            value = store.read_json(path)
            value['prepared_task']['messages'][0]['content'] += ' tampered'
            value['prepared_sha256'] = policy.digest(value['prepared_task'])
            rewrite(path, value)
            reseal(self.section, path)
            with self.assertRaisesRegex(policy.CheckError, 'preparation'):
                release_validation.validate_section(self.campaign, 'baseline')
        finally:
            for p, data in zip(files, copies):
                p.write_bytes(data)

    def test_intact_campaign_cannot_be_borrowed(self):
        with tempfile.TemporaryDirectory(dir=self.work) as tmp:
            campaign = Path(tmp)
            shutil.copytree(self.section, store.section_path(campaign))
            with self.assertRaisesRegex(policy.CheckError, 'recorded campaign'):
                release_validation.validate_section(campaign, 'baseline')
