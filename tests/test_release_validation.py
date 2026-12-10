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
from welp_next import baseline, coding, m3, policy, release_continuity, release_validation, store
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
        self.replay = self.enterContext(patch.object(
            coding, '_core_source_evidence',
            side_effect=lambda root, *args, **kw: self.evidence[root]))
        self.decision = self.enterContext(patch.object(
            m3, '_decision_record',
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

    def convert_to_v4(self, index):
        row = self.record['baselines'][index]
        root = Path(row['campaign_root'])
        target = root / 'sections/baseline'
        config = store.read_json(target / 'run.json')
        config['profile']['framework'] = {'version': policy.FRAMEWORK_M2,
                                          'methodology': policy.METHODOLOGY_M4}
        revision = policy.digest(config['profile'])
        config['profile_revision'] = row['profile_revision'] = revision
        self.write(target / 'run.json', config)
        fixture = baseline.load_fixture(config['profile'])
        self.write(target / 'fixture.json', fixture)
        categories = {task['id']: task['category'] for task in fixture['tasks']}
        coverage = {}
        for category in set(categories.values()):
            count = sum(value == category for value in categories.values())
            coverage[category] = {'status': 'COMPLETE', 'planned': count, 'applicable': count,
                                  'measured': count, 'scored': 0 if category == 'performance' else count,
                                  'missing': [], 'excluded': {}, 'indeterminate': 0,
                                  'unscored': [], 'budget_limited': 0}
        self.evidence[root].update(
            profile_revision=revision, methodology=policy.METHODOLOGY_M4,
            fixture_sha256=policy.PROSPECTIVE_CORE_FIXTURE_SHA256,
            task_categories=categories,
            effective_scores={uid: self.score('FAIL') for uid in categories},
            coverage={'status': 'COMPLETE', 'categories': coverage})
        row['supplemental_coding'] = []

    def v4_cohort(self):
        for index in range(3):
            self.convert_to_v4(index)
        self.record['advanced'] = []

    def test_v4_complete_baselines_and_witnesses_are_not_release_ready(self):
        self.v4_cohort()
        value = self.validate()
        self.assertFalse(value['ready'])
        self.assertEqual(value['baseline_coverage'], {'required': 3, 'verified': 3})
        self.assertEqual(value['witness_coverage'], {'required': 3, 'verified': 3})
        self.assertEqual(value['advanced_coverage']['verified_deployments'], 0)
        self.assertEqual(value['advanced_coverage']['verified_routes'], [])
        self.assertTrue(all(row['planned'] == 61 for row in value['baselines']))
        self.assertEqual(value['baselines'][0]['methodology'], policy.METHODOLOGY_M4)
        for row in self.record['baselines']:
            root = Path(row['campaign_root'])
            config = store.read_json(root / 'sections/baseline/run.json')
            self.replay.assert_any_call(root, config, replay_root=self.work)
            self.decision.assert_any_call(self.evidence[root], {})

    def test_v4_advanced_target_is_refused_without_validation(self):
        row = self.record['advanced'][0]
        target = Path(row['campaign_root']) / 'sections' / row['section']
        config = store.read_json(target / 'run.json')
        config['profile']['framework']['methodology'] = policy.METHODOLOGY_M4
        config['profile_revision'] = row['profile_revision'] = policy.digest(config['profile'])
        self.write(target / 'run.json', config)
        with self.assertRaisesRegex(policy.CheckError, '/4 Advanced evidence is not permitted'):
            self.validate()
        self.verified.assert_not_called()

    def test_v4_requires_exact_inventory_complete_coverage_and_no_exception(self):
        receipt = self.record['baselines'][0]['supplemental_coding'][0]
        self.v4_cohort()
        root = Path(self.record['baselines'][0]['campaign_root'])
        evidence = self.evidence[root]
        uid = next(iter(evidence['task_categories']))
        with self.subTest('missing identity'):
            category = evidence['task_categories'].pop(uid)
            score = evidence['effective_scores'].pop(uid)
            with self.assertRaisesRegex(policy.CheckError, 'complete canonical Baseline coverage'):
                self.validate()
            evidence['task_categories'][uid] = category
            evidence['effective_scores'][uid] = score
        with self.subTest('unscored canonical coverage'):
            coverage = evidence['coverage']['categories'][category]
            coverage['unscored'] = [uid]
            with self.assertRaisesRegex(policy.CheckError, 'complete canonical Baseline coverage'):
                self.validate()
            coverage['unscored'] = []
        with self.subTest('measurement gap'):
            coverage['measurement_gaps'] = {uid: ['latency']}
            with self.assertRaisesRegex(policy.CheckError, 'unaccepted technical coverage gaps'):
                self.validate()
            del coverage['measurement_gaps']
        with self.subTest('supplemental coding'):
            self.record['baselines'][0]['supplemental_coding'] = [receipt]
            with self.assertRaisesRegex(policy.CheckError, 'without supplemental coding'):
                self.validate()

    def test_v4_cannot_mix_methods_or_borrow_advanced_credit(self):
        self.convert_to_v4(0)
        with self.assertRaisesRegex(policy.CheckError, 'mixed Baseline methodologies'):
            self.validate()
        self.convert_to_v4(1)
        self.convert_to_v4(2)
        with patch.object(release_validation, '_qualified_advanced') as advanced:
            with self.assertRaisesRegex(policy.CheckError, '/4 Advanced evidence is not permitted'):
                self.validate()
            advanced.assert_not_called()

    def test_v4_rejects_changed_witness_and_unpinned_fixture(self):
        self.v4_cohort()
        row = self.record['baselines'][0]
        root = Path(row['campaign_root'])
        path = root / 'decisions' / (row['witness_sha256'] + '.json')
        original = store.read_json(path)
        self.write(path, {'decision_sha256': row['witness_sha256']})
        with self.assertRaisesRegex(policy.CheckError, 'canonical witness decision mismatch'):
            self.validate()
        self.write(path, original)
        fixture = store.read_json(root / 'sections/baseline/fixture.json')
        fixture['tasks'][0]['id'] = 'substituted'
        self.write(root / 'sections/baseline/fixture.json', fixture)
        with self.assertRaisesRegex(policy.CheckError, 'complete canonical Baseline coverage'):
            self.validate()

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


class ContinuityProof(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir('continuity-proof')
        self.addCleanup(shutil.rmtree, self.work)
        self.log = self.work / 'suite.log'
        self.receipt = self.work / 'receipt.json'
        self.implementation = {'source': policy.digest('candidate'), 'fixtures': policy.digest('fixtures')}
        self.manifest = policy.digest('manifest')
        self.tests = dict(release_continuity._OPERATIONAL_TESTS)
        self.log.write_text(''.join(
            f"{name.rsplit('.', 1)[-1]} ({name}) ... ok\n"
            for name in self.tests.values()) + '\nRan 4 tests in 0.010s\n\nOK\n')
        self.record = {
            'schema': 'welp-v1.6.0-model-free-operational/1',
            'implementation': self.implementation, 'publication_manifest_sha256': self.manifest,
            'regression': {'executed': 4, 'passed': 4, 'failures': 0,
                           'errors': 0, 'skips': 0, 'warnings': 0},
            'tests': self.tests, 'log_sha256': policy.file_sha(self.log)}

    def evaluate(self):
        self.receipt.write_bytes(policy.canonical(self.record))
        return release_continuity._operational(
            {'path': str(self.receipt), 'sha256': policy.file_sha(self.receipt)},
            {'path': str(self.log), 'sha256': policy.file_sha(self.log)},
            self.implementation, self.manifest)

    def test_operational_receipt_requires_the_exact_controls_and_log(self):
        self.assertEqual(self.evaluate()['regression']['executed'], 4)
        self.record['tests']['reasoning'] = 'other.Suite.test_pass'
        with self.assertRaisesRegex(policy.CheckError, 'route controls incomplete'):
            self.evaluate()
        self.record['tests'] = dict(release_continuity._OPERATIONAL_TESTS)
        self.log.write_text(self.log.read_text().replace('test_ordinary_reasoning', 'test_other_reasoning'))
        self.record['log_sha256'] = policy.file_sha(self.log)
        with self.assertRaisesRegex(policy.CheckError, 'log does not prove'):
            self.evaluate()

    def test_operational_receipt_cannot_be_borrowed_or_hide_skips(self):
        self.record['implementation'] = {'source': policy.digest('other'), 'fixtures': self.implementation['fixtures']}
        with self.assertRaisesRegex(policy.CheckError, 'proof binding mismatch'):
            self.evaluate()
        self.record['implementation'] = self.implementation
        self.record['regression']['skips'] = 1
        with self.assertRaisesRegex(policy.CheckError, 'not complete and passing'):
            self.evaluate()

    def test_publication_manifest_binds_tests_as_well_as_implementation(self):
        entries = {}
        for name in ('welp_next/example.py', 'fixtures/example.json', 'tests/test_example.py'):
            path = self.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)
            entries[name] = {'path': name, 'bytes': path.stat().st_size,
                             'mode': path.stat().st_mode & 0o777, 'sha256': policy.file_sha(path)}
        manifest = self.work / 'PUBLICATION-MANIFEST.json'
        manifest.write_bytes(policy.canonical({'schema': 'welp-public-source-manifest/1',
                                               'release': 'WELP v1.6.0',
                                               'files': list(entries.values())}))
        inventory = {}
        for key, prefix, name in (('source', 'welp_next/', 'example.py'),
                                  ('fixtures', 'fixtures/', 'example.json')):
            inventory[key] = {'entries': {name: {k: v for k, v in entries[prefix + name].items()
                                                if k != 'path'}}}
        binding = {'path': str(manifest), 'sha256': policy.file_sha(manifest)}
        release_continuity._publication(binding, inventory, self.work)
        (self.work / 'tests/test_example.py').write_text('different')
        with self.assertRaisesRegex(policy.CheckError, 'publication manifest file mismatch'):
            release_continuity._publication(binding, inventory, self.work)

    def test_continuity_is_not_selected_by_an_unreviewed_record(self):
        path = self.work / 'qualification.json'
        path.write_bytes(policy.canonical({'schema': 'welp-core-release-qualification/1',
                                           'decision': 'DRAFT', 'continuity': {}}))
        with self.assertRaisesRegex(policy.CheckError, 'owner-reviewed record required'):
            release_validation.core_release_readiness(path)


if __name__ == '__main__':
    unittest.main()
