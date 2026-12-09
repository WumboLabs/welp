"""Lean release validator (SPEC §11/§8 REWRITE row) and the campaign-bound
activation-record correction: shared predicates only, fail-closed,
honest negative outcomes, no live inference."""
import copy
import json
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from welp_next import __main__ as cli
from welp_next import coding, m3, policy, release_validation, store
from welp_next import runtime_performance as perf
import support


def run_section(content='No game here, sorry.', label='release'):
    """Fast finalized section campaign (artifact-deficient: no sandbox run)."""
    workdir = support.make_workdir(f'release-{label}')
    campaign = workdir / f'{label}-campaign'
    campaign.mkdir()
    profile = support.build_profile(workdir, 'http://127.0.0.1:1/v1', campaign)
    profile['framework'] = {'version': policy.FRAMEWORK_M2,
                            'methodology': policy.METHODOLOGY_M2}
    profile['sampling']['qualification_source'] = \
        str(Path(support.__file__).resolve())
    fixture, tasks = perf.load_fixture()
    server = support.SyntheticEndpoint(
        tasks_by_id=tasks,
        payloads={uid: (200, support.canonical(support.envelope(content, 'stop')) + b'\n')
                  for uid in tasks},
        echo_provider=lambda: {**support.identity_echo(profile),
                               'sampling': policy.sampling_settings(profile)})
    server.start()
    try:
        profile['runtime']['serve']['endpoint'] = server.endpoint_url
        perf.run(profile)
    finally:
        server.stop()
    perf.report_section(campaign)
    return campaign, profile


class ReleaseValidation(unittest.TestCase):
    def test_finalized_section_passes_with_replay(self):
        campaign, profile = run_section(label='pass')
        record = release_validation.validate_campaign(campaign)
        self.assertTrue(record['all_finalized_sections_verified'])
        result = record['sections'][0]
        self.assertEqual(result['section'], 'runtime-performance')
        self.assertTrue(result['verified'])
        self.assertEqual(result['units_replayed'], 2)
        self.assertEqual(result['replay_failures'], [])
        self.assertEqual(result['advancement_gate']['decision'], 'ADVANCE')
        # publication dispositions are a campaign-report concern: a
        # section-only campaign reports honestly that none were emitted
        self.assertIsNone(record['publication_disposition'])
        self.assertFalse(record['publication_disposition_emitted'])

    def test_tampered_evidence_fails_closed(self):
        campaign, _ = run_section(label='tamper')
        section = campaign / 'sections' / 'runtime-performance'
        score = section / 'evidence' / 'perf-short' / '0001' / 'score.json'
        score.write_bytes(score.read_bytes() + b'\n')  # one-byte material alteration
        with self.assertRaises(policy.CheckError):
            release_validation.validate_campaign(campaign)

    def test_invalid_outcomes_close_normally_without_credit(self):
        # artifact-deficient replies on sanity workloads are unusable
        # repeated responses: the accepted disposition is INVALID with a
        # bounded retry, both attempts closing INVALID — no scientific
        # credit, and the validator still admits them as verified records
        campaign, _ = run_section(label='negative')
        record = release_validation.validate_campaign(campaign)
        self.assertTrue(record['all_finalized_sections_verified'])
        status = perf.status(campaign)
        self.assertEqual(status['units'][0]['outcome'], 'INVALID')
        self.assertEqual(status['units'][1]['outcome'], 'INVALID')
        self.assertEqual(status['state'], 'COMPLETED_PARTIAL')

    def test_evaluation_detection_and_readiness_aggregation(self):
        # pure aggregation over validator records: a finalized, replay-
        # verified baseline with an exercised gate counts as one evaluation
        verified_baseline = {'section': 'baseline', 'present': True, 'verified': True,
                             'profile_id': 'p-1'}
        gated = {'section': 'runtime-performance', 'present': True, 'verified': True,
                 'profile_id': 'p-1', 'advancement_gate': {'decision': 'ADVANCE'}}
        entry = release_validation._evaluation_from_record(
            {'campaign': 'c1', 'sections': [verified_baseline, gated],
             'all_finalized_sections_verified': True})
        self.assertIsNotNone(entry)
        self.assertTrue(entry['advancement_decisions_exercised'])
        self.assertIsNone(release_validation._evaluation_from_record(
            {'campaign': 'c2', 'sections': [dict(verified_baseline, verified=False)],
             'all_finalized_sections_verified': False}))
        # a baseline without an exercised gate records the evaluation but
        # does not satisfy the exercised-gate requirement
        without_gate = release_validation._evaluation_from_record(
            {'campaign': 'c3', 'sections': [dict(verified_baseline),
                                            dict(gated, advancement_gate=None)],
             'all_finalized_sections_verified': True})
        self.assertIsNotNone(without_gate)
        self.assertFalse(without_gate['advancement_decisions_exercised'])
        from unittest.mock import patch
        baseline_only = {
            'campaign': 'c3', 'campaign_root': '/c3',
            'sections': [verified_baseline],
            'all_finalized_sections_verified': True}
        with patch.object(release_validation, 'validate_campaign',
                          return_value=baseline_only):
            readiness = release_validation.release_readiness(['/c3'] * 3)
        self.assertFalse(readiness['requirement_three_diverse_real_model_evaluations']['met'])
        specialist = {
            'campaign': 'specialist', 'campaign_root': '/specialist',
            'sections': [dict(gated, baseline_reference={'campaign_root': '/c3'})],
            'all_finalized_sections_verified': True}
        with patch.object(release_validation, 'validate_campaign',
                          side_effect=[baseline_only, specialist]):
            readiness = release_validation.release_readiness(['/c3', '/specialist'])
        self.assertEqual(readiness['distinct_evaluations_with_baseline_and_gate'], 1)

    def test_cli_validate_subcommand(self):
        campaign, _ = run_section(label='cli')
        import contextlib, io
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = cli.main(['validate', '--campaign', str(campaign), '--json'])
        self.assertEqual(code, 0)
        record = json.loads(buffer.getvalue())
        self.assertTrue(record['all_finalized_sections_verified'])


class CoreReleaseQualification(unittest.TestCase):
    """Synthetic bindings at the already-tested offline replay interfaces."""

    def setUp(self):
        self.work = support.make_workdir('core-release')
        self.addCleanup(shutil.rmtree, self.work)
        self.record_path = self.work / 'qualification.json'
        self.record = {'schema': 'welp-core-release-qualification/1',
                       'decision': 'HUMAN_ACCEPTED', 'baselines': [], 'advanced': []}
        self.evidence = {}
        self.witness = {}
        self.verified = self.enterContext(patch.object(
            release_validation, 'validate_section', return_value={'verified': True, 'units_replayed': 1}))
        self.enterContext(patch.object(coding, '_core_source_evidence',
                                       side_effect=lambda root, *args, **kw: self.evidence[root]))
        self.enterContext(patch.object(m3, '_decision_record',
                                       side_effect=lambda evidence, inputs: self.witness[evidence['campaign_id']]))
        self.rows = self.enterContext(patch.object(store, 'attempts', side_effect=self.advanced_attempts))
        for i in range(3):
            root = self.work / f'campaign-{i}'
            profile = {'campaign_id': root.name, 'campaign_root': str(root),
                       'evidence_kind': 'REAL_MODEL', 'framework': {'methodology': policy.METHODOLOGY_M3},
                       'model': {'artifact': {'sha256': policy.digest(i)}}}
            revision = policy.digest(profile)
            target = root / 'sections/baseline'
            manifest = self.write(target / 'manifest.json', {'profile_revision': revision})
            self.write(target / 'run.json', {'profile': profile, 'profile_revision': revision})
            self.write(target / 'validation.json', {'state': 'COMPLETED_PARTIAL' if i == 0 else 'COMPLETED'})
            scores = {'task': self.score('FAIL'), 'perf': self.score('PASS')}
            categories = {'task': 'coding', 'perf': 'performance'}
            evidence = dict(campaign_id=root.name, campaign_root=str(root), manifest_sha256=manifest,
                            profile_revision=revision, methodology=policy.METHODOLOGY_M3,
                            fixture_sha256=policy.CORE_BASELINE_FIXTURE_SHA256,
                            task_categories=categories, effective_scores=scores,
                            coverage={'categories': {'coding': {'missing': [], 'excluded': {}, 'indeterminate': 0}}})
            self.evidence[root] = evidence
            decisions = {k: {'decision': 'NOT_ELIGIBLE'} for k in policy.ADVANCED_GATE_SECTIONS}
            decisions['long-context']['decision'] = 'NOT_APPLICABLE'
            decisions['coding']['decision'] = 'DEFERRED'
            kind = ('tool-use', 'reasoning', None)[i]
            if kind:
                decisions[kind]['decision'] = 'ADVANCE'
            decision = {'decisions': {'definition_sha256': policy.digest('definition'),
                                      'result': {'decisions': decisions}}, 'baseline': evidence['manifest_sha256']}
            witness = decision['decision_sha256'] = policy.digest(decision)
            self.witness[root.name] = decision
            self.write(root / 'decisions' / (witness + '.json'), decision)
            baseline = dict(campaign_root=str(root), manifest_sha256=manifest, profile_revision=revision,
                            witness_sha256=witness, replay_root=str(self.work), supplemental_coding=[])
            self.record['baselines'].append(baseline)
            if i == 0:
                scores['task'] = self.score('INVALID', execution='INVALID', reason='EXECUTION_FAILURE')
                evidence['coverage']['categories']['coding']['missing'] = ['task']
                original = target / 'evidence/task/0001'
                attempt_manifest = self.write(original / 'attempt.json', {'unit_id': 'task'})
                boundary = {'available': False, 'executed': False,
                            'reason': 'sandbox execution failed: Exception occurred in preexec_fn.'}
                self.write(original / 'sandbox-execution.json', {'record': boundary})
                receipt = {k: evidence[k] for k in (
                    'manifest_sha256', 'profile_revision', 'fixture_sha256', 'methodology')}
                receipt.update(scope='PRIVATE_SUPPLEMENTAL_ONLY', campaign=root.name, unit='task',
                               attempt='0001', fatal=False, execution={'executed': True}, score=self.score('PASS'),
                               source={'attempt': '0001', 'attempt_manifest_sha256': attempt_manifest,
                                       'original_boundary': boundary})
                path = self.work / 'supplement.json'
                baseline['supplemental_coding'].append({'path': str(path), 'sha256': self.write(path, receipt)})
            if not kind:
                continue
            successor = root.with_name(root.name + '-advanced')
            section = policy.ADVANCED_GATE_SECTIONS[kind]
            target = successor / 'sections' / section
            profile = dict(profile, campaign_id=successor.name, campaign_root=str(successor))
            revision = policy.digest(profile)
            gate = {'decision': 'ADVANCE', 'witness_decision_sha256': witness,
                    'baseline': {'campaign_root': str(root), 'manifest_sha256': manifest}}
            inventory = {'complete': True, 'entries': {}, 'snapshot_sha256': policy.digest({})}
            self.record['advanced'].append(dict(
                campaign_root=str(successor), section=section, profile_revision=revision,
                manifest_sha256=self.write(target / 'manifest.json', {'profile_revision': revision}),
                gate_sha256=policy.digest(gate), implementation=dict.fromkeys(('source', 'fixtures'), policy.digest({}))))
            self.write(target / 'run.json', dict(
                profile=profile, profile_revision=revision, unit_ids=['advanced-task'],
                methodology=section + '/1', fixture_sha256=policy.digest(section), gate=gate,
                execution_provenance={'observed_inventory': dict.fromkeys(('source', 'fixtures'), inventory)}))
            self.write(target / 'summary.json', {'state': 'COMPLETED'})

    @staticmethod
    def score(outcome, **fields):
        return {'outcome': outcome, 'execution': 'VALID', 'completion': 'COMPLETE',
                'attempt_id': '0001', 'reason': None, **fields}

    @staticmethod
    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(policy.canonical(value) + b'\n')
        return policy.file_sha(path)

    def advanced_attempts(self, path, uid):
        config = store.read_json(path / 'run.json')
        return [self.score('FAIL', profile_revision=config['profile_revision'], finalized=True)]

    def validate(self):
        self.write(self.record_path, self.record)
        return release_validation.core_release_readiness(self.record_path)

    def test_negative_outcomes_and_ineligible_baseline_qualify(self):
        self.write(self.record_path, self.record)
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()) as output:
            code = cli.main(['validate', '--qualification', str(self.record_path), '--json'])
        value = json.loads(output.getvalue())
        self.assertEqual(code, 0, value)
        self.assertTrue(value['ready'])
        self.assertEqual(value['baseline_coverage']['verified'], 3)
        self.assertEqual(value['witness_coverage']['verified'], 3)
        self.assertEqual(value['advanced_coverage']['verified_deployments'], 2)
        self.assertEqual(value['baselines'][0]['state'], 'COMPLETED_PARTIAL')
        self.assertEqual(value['baselines'][0]['capability_outcomes'], {'PASS': 0, 'FAIL': 0, 'INVALID': 1})
        self.assertEqual(value['baselines'][0]['supplemental_coding'][0]['supplemental_outcome'], 'PASS')
        self.assertEqual(value['advanced'][0]['outcomes'], {'advanced-task': 'FAIL'})

    def test_two_witnesses_to_advance_do_not_replace_missing_executions(self):
        self.record['advanced'].pop()
        value = self.validate()
        self.assertFalse(value['ready'])
        self.assertEqual(value['witness_coverage']['verified'], 3)
        self.assertEqual(value['advanced_coverage']['verified_deployments'], 1)

    def test_duplicate_deployments_and_unverified_advancement_are_rejected(self):
        original = self.record['baselines'][-1]
        with self.subTest('duplicate campaign'):
            self.record['baselines'][-1] = self.record['baselines'][0]
            with self.assertRaisesRegex(policy.CheckError, 'duplicate Baseline campaign'):
                self.validate()
        self.record['baselines'][-1] = original
        self.verified.return_value = {'verified': True, 'units_replayed': 0}
        with self.assertRaisesRegex(policy.CheckError, 'missing or invalid Advanced execution'):
            self.validate()
        root = Path(original['campaign_root'])
        run = root / 'sections/baseline/run.json'
        config = store.read_json(run)
        config['profile']['model']['artifact']['sha256'] = policy.digest(0)
        revision = policy.digest(config['profile'])
        original['profile_revision'] = self.evidence[root]['profile_revision'] = revision
        self.write(run, {**config, 'profile_revision': revision})
        with self.assertRaisesRegex(policy.CheckError, 'duplicate Baseline model artifact'):
            self.validate()

    def test_borrowed_gate_and_changed_witness_are_rejected(self):
        original = self.record['advanced'][0]['gate_sha256']
        self.record['advanced'][0]['gate_sha256'] = self.record['advanced'][1]['gate_sha256']
        with self.assertRaisesRegex(policy.CheckError, 'Advanced witness binding mismatch'):
            self.validate()
        self.record['advanced'][0]['gate_sha256'] = original
        row = self.record['baselines'][1]
        path = Path(row['campaign_root']) / 'decisions' / (row['witness_sha256'] + '.json')
        self.write(path, {'decision_sha256': row['witness_sha256']})
        with self.assertRaisesRegex(policy.CheckError, 'canonical witness decision mismatch'):
            self.validate()

    def test_coding_receipt_does_not_waive_another_or_unaccepted_gap(self):
        source, other, _ = self.record['baselines']
        receipt = source['supplemental_coding'].pop()
        with self.assertRaisesRegex(policy.CheckError, 'unaccepted technical coverage gaps'):
            self.validate()
        source['supplemental_coding'].append(receipt)
        other['supplemental_coding'].append(receipt)
        with self.assertRaisesRegex(policy.CheckError, 'does not match a canonical execution failure'):
            self.validate()
        other['supplemental_coding'].clear()
        Path(receipt['path']).write_text('{}')
        with self.assertRaisesRegex(policy.CheckError, 'receipt digest mismatch'):
            self.validate()


if __name__ == '__main__':
    unittest.main()
