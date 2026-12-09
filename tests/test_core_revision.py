"""SOFTWARE_TEST integration for the three-contract Core revision."""
import copy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import support
from welp_next import (advancement, baseline, coding, m3, policy, publication,
                       release_validation, reporting, runner, scored, store)


REPLACED = {'Q02', 'Q04', 'Q06'}
OLD_FIXTURE_SHA = '2831ca4b8192d318d3a3ba88ff6e053aefa03f83e02b891ad6229797fe92c0de'
PROMPT_SHA = {
    'Q02': 'faf6e1e13dee58abfb22984990808a415748d7c3192ab1fc38c03f1dc71b5a36',
    'Q04': 'b82cae52007d3be1ab76fd010f9d77a7ae3f0f0e54a520f30ca7d9330d022b98',
    'Q06': '1eb8817dde6287a5ab5d3736856b24c735a60765bf9dc9f3863f0be5536a88cb',
}


def framework(methodology):
    return {'version': policy.FRAMEWORK_M2, 'methodology': methodology}


def wire(text, finish='stop', *, usage=True):
    response = support.envelope(text, finish)
    if not usage:
        del response['usage']
    return policy.canonical(response)


def sse(text):
    frames = [
        {'choices': [{'delta': {'content': text}}]},
        {'choices': [{'delta': {}, 'finish_reason': 'stop'}],
         'usage': {'prompt_tokens': 16, 'completion_tokens': 7, 'total_tokens': 23},
         'timings': {'prompt_per_second': 300, 'predicted_per_second': 75,
                     'prompt_n': 16, 'predicted_n': 7, 'cache_n': 0}},
    ]
    return b''.join(b'data: ' + policy.canonical(f) + b'\n\n' for f in frames) + b'data: [DONE]\n\n'


def profile_for(work, method):
    campaign = work / 'campaign'
    profile = support.build_profile(work, 'http://127.0.0.1:1/v1', campaign)
    profile['framework'] = framework(method)
    profile['sampling'].update(seed=314159, qualification_source=str(Path(__file__).resolve()))
    profile['budgets']['by_category'] = {'instruction_following': {'max_tokens': 128}}
    return profile


def synthetic_baseline(work, method, *, interrupt=False):
    """Exercise real loopback HTTP, fixture selection and on-disk finalization."""
    profile = profile_for(work, method)
    campaign = Path(profile['campaign_root'])
    section = store.section_path(campaign)
    tasks = {t['id']: t for t in baseline.load_fixture(profile)['tasks']}
    payloads = {uid: (200, wire('')) for uid in tasks}
    payloads.update({
        'Q02': (200, wire('```json\n{"name":"Ridgeline","count":7}\n```')),
        'Q04': (200, wire('11 tonnes', usage=False)),
        'Q05': (200, wire('  \t')),
        'Q06': (200, wire('gas is nitrogen', 'length')),
        'Q07': (200, b'{"choices":['),
        'multi-turn-correction-01': lambda index: (200, wire('Prior answer' if index == 1 else 'Revised answer')),
        'perf-short': (200, sse('42')), 'perf-substantial': (200, sse('42')),
    })
    server = support.SyntheticEndpoint(tasks_by_id=tasks, payloads=payloads).start()
    try:
        profile['runtime']['serve']['endpoint'] = server.endpoint_url
        server.echo_provider = lambda: {**support.identity_echo(profile),
                                       'sampling': policy.sampling_settings(profile)}
        if interrupt:
            original_execute = runner.execute

            def execute_first(*args, **kwargs):
                original_execute(*args, **kwargs)
                raise KeyboardInterrupt

            with patch.object(runner, 'execute', side_effect=execute_first):
                assert runner.run(profile)['state'] == 'INTERRUPTED'
            first = section / 'evidence/Q01/0001/attempt.json'
            saved = first.read_bytes()
            before = server.post_count()
            other = copy.deepcopy(profile)
            other['framework'] = framework(policy.METHODOLOGY_M3)
            try:
                runner.run(other)
            except policy.CheckError as exc:
                assert 'recovery.profile' in str(exc), exc
            else:
                raise AssertionError('mixed-method resume unexpectedly dispatched')
            assert server.post_count() == before == 1
            del other['framework']['methodology']
            runner.run(other)
            assert server.post_count('Q01') == 1 and first.read_bytes() == saved
        else:
            runner.run(profile)
        counts = {uid: server.post_count(uid) for uid in tasks}
    finally:
        server.stop()
    reporting.report_section(campaign)
    reporting.report_campaign(campaign)
    return profile, section, counts


def rewrite(path, value):
    """Tamper only a disposable synthetic copy, then update its custody digests."""
    path.write_bytes(policy.canonical(value) + b'\n')


def reseal(section, path, *, attempt=True):
    if attempt:
        pin = path.parent / 'attempt.json'
        value = store.read_json(pin)
        if path.exists():
            value['files'][path.name] = policy.file_sha(path)
        else:
            del value['files'][path.name]
        rewrite(pin, value)
    seal = section / 'manifest.json'
    value = store.read_json(seal)
    value['files'] = {str(p.relative_to(section)): policy.file_sha(p)
                      for p in section.rglob('*') if p.is_file() and p != seal}
    rewrite(seal, value)


class CoreRevision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = support.make_workdir('core-revision')
        cls.addClassCleanup(shutil.rmtree, cls.work)
        cls.profile, cls.section, cls.posts = synthetic_baseline(cls.work, policy.METHODOLOGY_M3)

    def test_inventory_and_named_witness_inputs_remain_distinct(self):
        old = baseline.load_fixture({'framework': framework(policy.METHODOLOGY_M2)})
        new = baseline.load_fixture(self.profile)
        self.assertEqual(policy.digest(old), OLD_FIXTURE_SHA)
        self.assertEqual((new['fixture_id'], new['version']), ('welp-model-baseline-3', '3.0.0'))
        self.assertEqual(new['totals'], {'tasks': 61, 'measurements': 66})
        self.assertEqual(new['categories'], old['categories'])
        self.assertEqual(new['categories']['performance'], 2)
        changed = set()
        for before, after in zip(old['tasks'], new['tasks'], strict=True):
            self.assertEqual(before['id'], after['id'])
            if policy.canonical(before) != policy.canonical(after):
                uid = after['id']
                changed.add(uid)
                self.assertEqual(after['scorer'], 'quality_contract_v2')
                self.assertEqual(support.sha256_bytes(after['messages'][0]['content'].encode()), PROMPT_SHA[uid])
                for key in ('category', 'subtype', 'requires', 'answer_budget'):
                    self.assertEqual(before[key], after[key])
        self.assertEqual(changed, REPLACED)
        decisions = []
        for inv in (old, new):
            categories = {t['id']: t['category'] for t in inv['tasks']}
            valid_pass = dict(policy.derive_outcome('VALID', 'COMPLETE', 'SCORED_PASS', 'NONE'), finalized=True)
            rows = {uid: [valid_pass] for uid in categories}
            coverage = policy.baseline_coverage(inv, rows, self.profile)
            bound = advancement.bound_decisions({
                'evidence_kind': 'SOFTWARE_TEST', 'methodology': inv['methodology'],
                'fixture_sha256': policy.digest(inv), 'task_categories': categories,
                'effective_scores': {uid: valid_pass for uid in categories}, 'coverage': coverage})
            self.assertTrue(all(row['witness'] is True for row in bound['candidate_analysis'].values()))
            decisions.append(bound)
        self.assertEqual(decisions[0], decisions[1])
        for use, args, message in ((m3.baseline_evidence, (self.profile['campaign_root'],), 'witness'),
                                   (coding._advancement_gate, (self.profile,), 'canonical REAL_MODEL'),
                                   (scored._baseline, (self.profile,), 'readiness')):
            with self.assertRaisesRegex(policy.CheckError, message):
                use(*args)

    def test_new_binding_cannot_route_to_m1_or_unauthorized_real_dispatch(self):
        real = dict(self.profile, evidence_kind='REAL_MODEL')
        with patch.object(runner.preflight, 'online', side_effect=AssertionError('must not contact endpoint')):
            with self.assertRaisesRegex(policy.CheckError, 'core_baseline.authorization'):
                runner.run(real)
        self.assertEqual(policy.digest(runner.load_inventory(real)[0]),
                         policy.CORE_BASELINE_FIXTURE_SHA256)
        with self.assertRaisesRegex(policy.CheckError, 'SOFTWARE_TEST only'):
            policy.validate_profile(real)
        unknown = dict(self.profile, framework=framework('model-baseline/99'))
        for action in (runner.load_inventory, runner.resolve_part, policy.validate_profile):
            with self.assertRaisesRegex(policy.CheckError, 'methodology'):
                action(unknown)
        with self.assertRaisesRegex(policy.CheckError, 'silently narrow'):
            runner.resolve_part(self.profile, runner.M1_PART)
        with self.assertRaisesRegex(policy.CheckError, 'only available for /2'):
            baseline.load_fixture(self.profile, legacy_quality_order=True)
        full = copy.deepcopy(self.profile)
        full['coverage'] = {'requirement': 'full'}
        with self.assertRaisesRegex(policy.CheckError, 'coverage.full:'):
            runner.initialize(full, self.work / 'full-admission')
        self.assertFalse((self.work / 'full-admission').exists())

    def test_execution_report_and_unpublished_consumer(self):
        config, model = reporting.finalized_model_evidence(self.section)
        self.assertEqual(config['methodology'], policy.METHODOLOGY_M3)
        q02 = model['effective_scores']['Q02']
        self.assertEqual(q02['outcome'], 'FAIL')
        self.assertFalse(q02['record']['diagnostics']['whole_object'])
        self.assertTrue(q02['record']['diagnostics']['extracted_payload_diagnostic']['value_match'])
        self.assertEqual(model['effective_scores']['Q04']['outcome'], 'PASS')
        self.assertEqual(model['effective_scores']['Q05']['reason'], 'UNSCORABLE_ANSWER')
        self.assertEqual(model['effective_scores']['Q06']['reason'], 'BUDGET_LIMITED')
        self.assertNotIn('diagnostics', model['effective_scores']['Q06']['record'])
        self.assertEqual(model['effective_scores']['Q07']['execution'], 'INVALID')
        self.assertEqual(self.posts['Q07'], 2)
        self.assertEqual(self.posts['Q06'], 1)
        self.assertEqual(self.posts['tool-recovery-01'], 0)
        self.assertEqual(self.posts['perf-short'], 3)
        attempt = store.read_json(self.section/'evidence/Q02/0001/attempt.json')
        request = store.read_json(self.section/'evidence/Q02/0001/request.json')
        self.assertEqual(attempt['methodology'], policy.METHODOLOGY_M3)
        self.assertEqual((request['seed'], request['max_tokens']), (314159, 128))
        self.assertNotIn('cache_prompt', request)
        projection = model['operational_projection']
        details = {u['unit_id']:u for u in projection['unit_details']}
        final = {uid: details[uid]['attempts'][0]['exchanges'][-1] for uid in ('Q04', 'Q05', 'Q06', 'Q07')}
        self.assertIsNone(final['Q04']['usage'])
        self.assertEqual(final['Q05']['visible_content'], 'WHITESPACE')
        self.assertEqual(final['Q06']['finish_reason'], 'length')
        self.assertTrue(final['Q06']['return_completed'])
        self.assertFalse(final['Q07']['return_completed'])
        self.assertEqual(final['Q07']['visible_content'], 'UNOBSERVABLE')
        self.assertEqual([e['role'] for e in details['multi-turn-correction-01']['attempts'][0]['exchanges']],
                         ['precursor', 'final_answer'])
        self.assertEqual([e['role'] for e in details['perf-short']['attempts'][0]['exchanges']],
                         ['repeat', 'repeat', 'repeat'])
        self.assertEqual(projection['units']['planned'], 61)
        self.assertEqual(projection['units']['applicable'], 50)
        self.assertEqual(projection['units']['attempted'], 50)
        self.assertEqual(projection['units']['invalid'], 1)
        self.assertEqual(projection['units']['valid'], 49)
        self.assertEqual(projection['units']['definitive'], 5)
        self.assertEqual(projection['capabilities'], {'applicable': 48, 'scored': 3, 'pass': 1, 'fail': 2,
                                                     'pass_per_definitive': 1/3, 'pass_per_applicable': 1/48})
        self.assertIn('Prospective Core operational projection', (self.section/'SECTION-REPORT.md').read_text())
        validation = release_validation.validate_campaign(Path(self.profile['campaign_root']))
        self.assertTrue(validation['all_finalized_sections_verified'])
        self.assertEqual(validation['sections'][0]['methodology'], policy.METHODOLOGY_M3)
        export = publication.export_campaign(self.profile['campaign_root'])
        self.assertEqual(export['disposition'], 'NOT_FOR_PUBLICATION')
        row = export['welp_sections'][0]
        self.assertEqual(row['methodology'], policy.METHODOLOGY_M3)
        self.assertEqual(row['fixture_sha256'], config['fixture_sha256'])
        self.assertNotIn('diagnostics', str(row['units']))
        scores = {r['unit_id']: r for r in row['units']}
        self.assertEqual((scores['tool-recovery-01']['outcome'], scores['tool-recovery-01']['attempted']), ('NOT_RUN', False))
        with self.assertRaisesRegex(policy.CheckError, 'qualification only'):
            publication.export_campaign(self.profile['campaign_root'], acceptance={}, review_source=Path(__file__))

    def test_failed_reconstruction_despite_resealed_local_checksums(self):
        for case in ('diagnostics', 'prepared scorer', 'methodology', 'profile', 'fixture', 'missing evidence'):
            with self.subTest(case=case), tempfile.TemporaryDirectory(dir=self.work) as tmp:
                campaign = Path(tmp)
                section = store.section_path(campaign)
                shutil.copytree(self.section, section)
                path = section/'evidence/Q02/0001'
                if case == 'fixture':
                    file = section/'fixture.json'
                    value = store.read_json(file)
                    value['version'] = '3.0.1'
                    rewrite(file, value)
                    config = store.read_json(section/'run.json')
                    config['fixture_sha256'] = policy.digest(value)
                    rewrite(section/'run.json', config)
                    reseal(section, file, attempt=False)
                    pattern = r'qualification\.fixture'
                elif case == 'methodology':
                    file = path/'attempt.json'
                    value = store.read_json(file)
                    value['methodology'] = policy.METHODOLOGY_M2
                    rewrite(file, value)
                    reseal(section, file, attempt=False)
                    pattern = r'evidence\.complete'
                elif case == 'missing evidence':
                    file = path/'preparation.json'
                    file.unlink()
                    reseal(section, file)
                    pattern = r'evidence\.complete'
                else:
                    file = path/({'diagnostics':'score.json', 'prepared scorer':'preparation.json',
                                  'profile':'conditions.json'}[case])
                    value = store.read_json(file)
                    if case == 'diagnostics':
                        value['record']['diagnostics']['whole_object'] = True
                        pattern = r'validation\.scoring'
                    elif case == 'prepared scorer':
                        value['prepared_task']['scorer'] = 'quality'
                        value['prepared_sha256'] = policy.digest(value['prepared_task'])
                        pattern = r'(preparation|prepared)'
                    else:
                        value['profile']['sampling']['seed'] = 42
                        pattern = r'evidence\.complete'
                    rewrite(file, value)
                    reseal(section, file)
                with self.assertRaisesRegex(policy.CheckError, pattern):
                    release_validation.validate_section(campaign, 'baseline')

    def test_old_execution_and_resume_keep_original_scientific_binding(self):
        with tempfile.TemporaryDirectory(dir=self.work) as tmp:
            profile, section, counts = synthetic_baseline(Path(tmp), policy.METHODOLOGY_M2, interrupt=True)
            config, model = reporting.finalized_model_evidence(section)
            self.assertEqual(config['fixture_sha256'], OLD_FIXTURE_SHA)
            self.assertNotIn('methodology', config)
            self.assertNotIn('operational_projection', model)
            self.assertEqual(model['effective_scores']['Q02']['outcome'], 'PASS')
            self.assertEqual(store.read_json(section/'evidence/Q02/0001/attempt.json')['methodology'], policy.METHODOLOGY_M2)
            decision = m3.decisions(Path(profile['campaign_root']))
            self.assertEqual(decision['baseline']['methodology'], policy.METHODOLOGY_M2)
            self.assertEqual(decision['baseline']['fixture_sha256'], OLD_FIXTURE_SHA)
            self.assertEqual(counts['Q01'], 1)
