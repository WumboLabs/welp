"""Advanced Long Context section: gate, geometry, execution, attribution.

All model observations are SOFTWARE_TEST against the synthetic thread-server;
no authentic model evaluation is claimed. Fault-attribution tests pin: decoy/
superseded/stale answers are valid FAILs, empty answers are NOT_EVALUABLE,
unsupported geometry blocks as technical applicability (never model FAIL),
and human-directed/EXPLORATORY preserves the standard eligibility result.
"""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from welp_next import advancement, long_context, policy, release_validation, reporting, store
import support


def gate_envelope(decision, authorization=None):
    return {'decisions': {'result': {'decisions': {'long-context': {
        'decision': decision, 'reason': 'recorded test decision',
        'exploratory_authorization': authorization}}}}}


def payload(content):
    return (200, support.canonical(support.envelope(content, 'stop')) + b'\n')


def make_profile(workdir, campaign, server_url=None, capacity=16384):
    profile = support.build_profile(workdir, server_url or 'http://127.0.0.1:1/v1', campaign)
    profile['framework'] = {'version': policy.FRAMEWORK_M2,
                            'methodology': policy.METHODOLOGY_M2}
    profile['runtime']['context_capacity'] = capacity
    profile['context'] = {'target': min(16384, capacity)}
    profile['capabilities'] = {'native_tools': True, 'context_meter': True,
                               'sandbox': True,
                               'qualification_source': 'SOFTWARE_TEST',
                               'isolation_approval': 'SOFTWARE_TEST'}
    profile['sampling']['qualification_source'] = \
        str(Path(support.__file__).resolve())
    return profile


def echo_provider(profile):
    return {**support.identity_echo(profile),
            'sampling': policy.sampling_settings(profile)}


CORRECT = {
    'advanced-lc-retrieval-01': '{"access_code":"TR-7741-KD","crates_2027":213,"contact_extension":"x-4471"}',
    'advanced-lc-synthesis-01': '{"effective_quota_gb":64,"maintenance_frequency":"monthly","superseded_document":"policy-v1"}',
    'advanced-lc-retention-01': '{"site_name":"Harborview","retention_days":90,"admin_contact":"a.ferrar@depot.example"}',
}
NEAR_MISS = {
    'advanced-lc-retrieval-01': '{"access_code":"TR-1188-QS","crates_2027":305,"contact_extension":"x-7710"}',
    'advanced-lc-synthesis-01': '{"effective_quota_gb":40,"maintenance_frequency":"weekly","superseded_document":"maintenance-v1"}',
    'advanced-lc-retention-01': '{"site_name":"Harborview","retention_days":30,"admin_contact":"a.ferrar@depot.example"}',
}


class GeometryAndGate(unittest.TestCase):
    def setUp(self):
        self.workdir = support.make_workdir('lc-gate')
        self.campaign = self.workdir / 'lc-campaign'
        self.campaign.mkdir()
        self.profile = make_profile(self.workdir, self.campaign)

    def test_geometry_gate_blocks_unsupported_checkpoint(self):
        small = make_profile(self.workdir, self.campaign, capacity=8192)
        # The 12288-token retention checkpoint plus reserve cannot fit 8192:
        # a technical applicability limit, never a model outcome.
        with patch('welp_next.m3.decisions', return_value=gate_envelope('ADVANCE')):
            with self.assertRaises(policy.CheckError) as ctx:
                long_context.plan(small)
        self.assertIn('long_context.geometry', str(ctx.exception))
        self.assertIn('technical', str(ctx.exception).lower() or 'applicability')

    def test_gate_blocks_deferred_context_witness(self):
        # The accepted M2 context witness is DEFERRED: it must block standard
        # advancement and never fabricate eligibility.
        with patch('welp_next.m3.decisions', return_value=gate_envelope('DEFERRED')):
            with self.assertRaises(policy.CheckError) as ctx:
                long_context.plan(self.profile)
            self.assertIn('long-context.advancement: DEFERRED', str(ctx.exception))

    def test_exploratory_requires_attribution_and_advance_plans(self):
        with patch('welp_next.m3.decisions', return_value=gate_envelope(
                'EXPLORATORY', authorization={})):
            with self.assertRaises(policy.CheckError) as ctx:
                long_context.plan(self.profile)
            self.assertIn('attribution', str(ctx.exception))
        with patch('welp_next.m3.decisions', return_value=gate_envelope('ADVANCE')):
            value = long_context.plan(self.profile)
        self.assertEqual(value['unit_ids'], ['advanced-lc-retrieval-01',
                                             'advanced-lc-synthesis-01',
                                             'advanced-lc-retention-01'])
        self.assertEqual(value['gate']['decision'], 'ADVANCE')

    def test_exploratory_with_attribution_plans_and_preserves_standard(self):
        profile = self.profile
        profile['deployment'] = {'exploratory_authorization': {
            'operator': 'operator', 'authorization': 'handoff 2026-11-06',
            'reason': 'authorized specialist testing despite DEFERRED witness'}}
        with patch('welp_next.m3.decisions', return_value=gate_envelope(
                'EXPLORATORY', authorization=profile['deployment']['exploratory_authorization'])):
            value = long_context.plan(profile)
        self.assertEqual(value['gate']['decision'], 'EXPLORATORY')
        self.assertIsNotNone(value['gate']['exploratory'])
        self.assertEqual(value['gate']['standard_decision'], 'EXPLORATORY')

    def test_reuse_exploratory_passes_recorded_authorization_to_witness(self):
        # The real mechanism path: the recorded operator authorization is
        # passed into the evidence-bound witness computation for THIS section
        # only, and the unchanged standard eligibility (DEFERRED) is preserved
        # in the gate result rather than fabricated as ADVANCE.
        profile = self.profile
        authorization = {'operator': 'operator (handoff 2026-11-06)',
                         'authorization': 'HUMAN_DIRECTED/EXPLORATORY for the bounded '
                                          'advanced long-context inventory',
                         'reason': 'controlled reference-model verification of the section'}
        profile['deployment'] = {
            'reuse_baseline': {'campaign_root': '/accepted/m2-campaign',
                               'section_manifest_sha256': 'a' * 64},
            'exploratory_authorization': authorization}
        captured = {}
        config = {'profile': {'profile_id': 'p1', 'evidence_kind': 'MODEL_MEASURED',
                              'framework': {'methodology': policy.METHODOLOGY_M2}},
                  'profile_revision': 1, 'fixture_sha256': 'f' * 64}
        model = {'effective_scores': {}, 'coverage': {}}

        def spy(evidence, **kwargs):
            captured['exploratory'] = kwargs.get('exploratory')
            return {'result': {'decisions': {'long-context': {
                'decision': 'EXPLORATORY', 'reason': 'recorded human-directed selection',
                'exploratory_authorization': authorization,
                'standard_eligibility': {'decision': 'DEFERRED',
                                         'reason': 'context witness budget-limited'}}}}}

        with patch.object(policy, 'file_sha', return_value='a' * 64), \
             patch.object(policy, 'compatible_profiles', return_value=True), \
             patch.object(reporting, 'finalized_model_evidence',
                          return_value=(config, model)), \
             patch.object(store, 'read_json', return_value={'tasks': [
                 {'id': 'context-a', 'category': 'context'}]}), \
             patch.object(advancement, 'bound_decisions', spy):
            gate = long_context._advancement_gate(profile)
        self.assertEqual(captured['exploratory'], {'long-context': authorization})
        self.assertEqual(gate['decision'], 'EXPLORATORY')
        self.assertEqual(gate['standard_eligibility']['decision'], 'DEFERRED')
        self.assertEqual(gate['exploratory']['operator'], authorization['operator'])


class ConstructionDeterminism(unittest.TestCase):
    def test_fixture_contexts_are_deterministic_and_placement_frozen(self):
        fixture, tasks = long_context.load_tasks()
        for task in fixture['tasks']:
            self.assertGreater(task['context_words'], 5000)
            self.assertLess(task['context_chars'], 100000)
            content = task['messages'][0]['content']
            self.assertEqual(content.count('\n\n'), 1)
            self.assertTrue(content.rstrip().endswith('only the JSON object.'))
        # Every record depth is preserved in the frozen metadata.
        t1 = fixture['tasks'][0]['record_depths']
        self.assertEqual(sorted(t1.values()), [0.03, 0.22, 0.41, 0.58, 0.79, 0.96])


class ExecutionAndAttribution(unittest.TestCase):
    def _run(self, behaviors, capacity=16384, measure=None):
        workdir = support.make_workdir('lc-exec')
        campaign = workdir / 'lc-campaign'
        campaign.mkdir()
        profile = make_profile(workdir, campaign, capacity=capacity)
        fixture, tasks = long_context.load_tasks()
        payloads = {uid: payload(content) for uid, content in behaviors.items()}
        server = support.SyntheticEndpoint(tasks_by_id=tasks, payloads=payloads,
                                           echo_provider=lambda: echo_provider(profile))
        server.start()
        try:
            profile['runtime']['serve']['endpoint'] = server.endpoint_url
            measure = measure or (lambda profile, task, admission: 100)
            with patch('welp_next.m3.decisions', return_value=gate_envelope('ADVANCE')), \
                 patch.object(long_context, '_native_prompt_tokens', measure):
                long_context.run(profile)
            status = long_context.status(campaign)
            report = None
            if status['state'] in ('COMPLETED', 'COMPLETED_PARTIAL'):
                with patch('welp_next.m3.decisions', return_value=gate_envelope('ADVANCE')):
                    report = long_context.report_section(campaign)
            return status, report, campaign, tasks
        finally:
            server.stop()

    def test_correct_answers_pass_and_finalize(self):
        status, report, campaign, tasks = self._run(CORRECT)
        self.assertEqual(status['state'], 'COMPLETED')
        outcomes = {u['unit_id']: u['outcome'] for u in status['units']}
        self.assertEqual(outcomes, {'advanced-lc-retrieval-01': 'PASS',
                                    'advanced-lc-synthesis-01': 'PASS',
                                    'advanced-lc-retention-01': 'PASS'})
        self.assertEqual(report['disposition'], 'PASS')
        support.verify_manifest_integrity(self, campaign / 'sections' / 'advanced-long-context')
        replay = release_validation.validate_section(campaign, 'advanced-long-context')
        self.assertTrue(replay['verified'], replay)
        self.assertEqual(replay['units_replayed'], 3)
        self.assertEqual(replay['technical_not_run_verified'], [])

    def test_decoy_superseded_stale_answers_are_valid_fails(self):
        status, report, campaign, tasks = self._run(NEAR_MISS)
        self.assertEqual(status['state'], 'COMPLETED')
        for u in status['units']:
            self.assertEqual(u['outcome'], 'FAIL', u['unit_id'])
            self.assertIsNone(u['reason'])

    def test_empty_answers_are_unscorable_never_model_fails(self):
        behaviors = {uid: '' for uid in CORRECT}
        status, report, campaign, tasks = self._run(behaviors)
        for u in status['units']:
            self.assertEqual(u['outcome'], 'NOT_EVALUABLE')
            self.assertEqual(u['reason'], 'UNSCORABLE_ANSWER')

    def _run_partial(self):
        # 15900 + the 512-token reserve exceeds capacity. The other tasks fit.
        def measure(profile, task, admission):
            return 15900 if task['id'] == 'advanced-lc-retention-01' else 100
        return self._run(CORRECT, measure=measure)

    def test_infeasible_geometry_is_technical_not_run_and_others_execute(self):
        status, report, campaign, tasks = self._run_partial()
        self.assertEqual(status['state'], 'COMPLETED_PARTIAL')
        rows = {u['unit_id']: u for u in status['units']}
        self.assertEqual(rows['advanced-lc-retention-01']['outcome'], 'NOT_RUN')
        self.assertIn('TECHNICAL_INFEASIBLE', rows['advanced-lc-retention-01']['reason'])
        self.assertEqual(rows['advanced-lc-retention-01']['attempts'], 0)
        self.assertFalse(rows['advanced-lc-retention-01']['pending'])
        self.assertEqual(rows['advanced-lc-retrieval-01']['outcome'], 'PASS')
        self.assertEqual(rows['advanced-lc-synthesis-01']['outcome'], 'PASS')
        self.assertEqual(status['remaining_units'], [])
        section = campaign / 'sections' / 'advanced-long-context'
        receipt = store.read_json(section / 'geometry-advanced-lc-retention-01.json')
        self.assertFalse(receipt['feasible'])
        self.assertEqual(receipt['disposition'], 'TECHNICAL_INFEASIBLE_NOT_RUN')
        manifest_before = (section / 'manifest.json').read_bytes()
        replay = release_validation.validate_section(campaign, 'advanced-long-context')
        self.assertTrue(replay['verified'], replay)
        self.assertEqual(replay['state'], 'COMPLETED_PARTIAL')
        self.assertEqual(replay['inventory_identities'], 3)
        self.assertEqual(replay['units_replayed'], 2)
        self.assertEqual(replay['technical_not_run_verified'], ['advanced-lc-retention-01'])
        self.assertEqual((section / 'manifest.json').read_bytes(), manifest_before)

    def test_replay_rejects_unbound_or_contradictory_terminal_geometry(self):
        _, _, campaign, _ = self._run_partial()
        section = campaign / 'sections' / 'advanced-long-context'
        uid = 'advanced-lc-retention-01'
        receipt = section / f'geometry-{uid}.json'
        summary = section / 'summary.json'
        log = section / 'units.jsonl'
        manifest = section / 'manifest.json'
        admission = max((section / 'admission').glob('*.json'))
        original = {p: p.read_bytes() for p in (receipt, summary, log, manifest, admission)}

        def write_json(path, obj):
            path.write_bytes(policy.canonical(obj) + b'\n')

        def change(path, **fields):
            write_json(path, {**store.read_json(path), **fields})

        receipt.unlink()
        try:
            with self.assertRaisesRegex(policy.CheckError, 'manifest.files'):
                release_validation.validate_section(campaign, 'advanced-long-context')
        finally:
            receipt.write_bytes(original[receipt])

        cases = {
            'missing unit': 'no resolved attempt',
            'missing receipt': 'absent, feasible or inconsistent geometry receipt',
            'feasible arithmetic': 'absent, feasible or inconsistent geometry receipt',
            'incorrect reserve': 'absent, feasible or inconsistent geometry receipt',
            'incorrect capacity': 'absent, feasible or inconsistent geometry receipt',
            'wrong admission': 'online admission does not bind the recorded profile',
            'contradictory summary': 'sealed partial coverage does not reconstruct',
            'contradictory dispatch': 'missing or contradictory non-dispatch evidence',
            'attempt evidence': 'missing or contradictory non-dispatch evidence',
        }
        for case, message in cases.items():
            with self.subTest(case=case):
                evidence = section / 'evidence' / uid
                try:
                    if case in ('missing unit', 'missing receipt'):
                        receipt.unlink()
                    if case == 'missing unit':
                        change(summary, technical_not_run=[])
                        log.write_bytes(b''.join(
                            line for line in original[log].splitlines(keepends=True)
                            if json.loads(line)['unit_id'] != uid))
                    elif case == 'feasible arithmetic':
                        change(receipt, native_prompt_tokens=15872)
                    elif case == 'incorrect reserve':
                        change(receipt, completion_reserve_tokens=511)
                    elif case == 'incorrect capacity':
                        change(receipt, context_capacity_tokens=16383)
                    elif case == 'wrong admission':
                        change(admission, profile_revision='0' * 64)
                    elif case == 'contradictory summary':
                        change(summary, state='COMPLETED')
                    elif case == 'contradictory dispatch':
                        log.write_bytes(original[log] + policy.canonical(
                            {'event': 'STARTED', 'unit_id': uid, 'attempt_id': '0001'}) + b'\n')
                    elif case == 'attempt evidence':
                        evidence.mkdir()
                        (evidence / '0001').mkdir()
                        write_json(evidence / '0001' / 'generation-0001-intent.json', {})

                    # Recompute the synthetic manifest to exercise semantics
                    # independently of the separate manifest-integrity check.
                    change(manifest, files={
                        str(p.relative_to(section)): policy.file_sha(p)
                        for p in section.rglob('*') if p.is_file() and p != manifest
                    })
                    replay = release_validation.validate_section(campaign, 'advanced-long-context')
                    self.assertFalse(replay['verified'], replay)
                    self.assertEqual(replay['technical_not_run_verified'], [])
                    self.assertTrue(any(message in failure for failure in replay['replay_failures']), replay)
                finally:
                    if case == 'attempt evidence':
                        (evidence / '0001' / 'generation-0001-intent.json').unlink()
                        (evidence / '0001').rmdir()
                        evidence.rmdir()
                    for path, data in original.items():
                        path.write_bytes(data)

    def test_idempotent_finalization_without_new_inference(self):
        status, report, campaign, tasks = self._run(CORRECT)
        section = campaign / 'sections' / 'advanced-long-context'
        manifest_before = (section / 'manifest.json').read_bytes()
        with patch('welp_next.m3.decisions', return_value=gate_envelope('ADVANCE')):
            again = long_context.report_section(campaign)
        self.assertTrue(again['already_finalized'])
        self.assertTrue(again['already_finalized'])
        self.assertEqual((section / 'manifest.json').read_bytes(), manifest_before)


if __name__ == '__main__':
    unittest.main()
