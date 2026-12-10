"""Campaign opt-in controls: REAL_MODEL route, canned loopback responses only."""
import copy
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import support
from test_core_revision import framework, profile_for, reseal, rewrite, sse, wire
from test_native_admission import GenericMeterBase
from welp_next import (__main__, baseline, coding, m3, policy, preflight, publication,
                       release_validation, reporting, runner, scored, store)


def grant_for(profile):
    now = datetime.now(timezone.utc)
    return {'activation': policy.CORE_BASELINE_ACTIVATION, 'campaign': profile['campaign_id'],
            'framework': policy.FRAMEWORK_M2, 'methodology': policy.METHODOLOGY_M3,
            'fixture_sha256': policy.CORE_BASELINE_FIXTURE_SHA256,
            'profile_id': profile['profile_id'], 'profile_revision': policy.digest(profile),
            'sections': ['baseline'], 'operator': 'synthetic test operator',
            'authorized_utc': (now - timedelta(hours=1)).isoformat(),
            'expires_utc': (now + timedelta(hours=1)).isoformat()}


def ordinary_authorization(profile, scopes=None):
    now = datetime.now(timezone.utc)
    return support.write_campaign_provenance(
        profile['campaign_root'], profile['campaign_id'], declared_utc=(now - timedelta(minutes=1)).isoformat(),
        core_authorization={'expires_utc': (now + timedelta(hours=1)).isoformat(),
                            'sections': scopes or {'baseline': {'profile_revision': policy.digest(profile)}}})


def acceptance_for(campaign, manifest, source, **fields):
    return {'schema': 'welp-scientific-acceptance/1', 'decision': 'HUMAN_ACCEPTED',
            'campaign_id': campaign.name, 'reviewed_at': '2026-11-11',
            'basis': 'Synthetic review for the software test only.',
            'review_source_sha256': policy.file_sha(source), 'section_manifests': manifest, **fields}



def cli(*args):
    with redirect_stdout(io.StringIO()) as output:
        code = __main__.main([str(arg) for arg in args] + ['--json'])
    return code, json.loads(output.getvalue())


class CoreOptIn(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir('core-opt-in')
        self.addCleanup(shutil.rmtree, self.work)
        self.enterContext(patch.object(preflight, 'WORKSPACE_ROOT', self.work))
        self.campaign = (self.work / 'research/model-evaluations' / support.MODEL_ID
                         / 'campaign-groups' / 'core-opt-in')
        self.profile = profile_for(self.work, policy.METHODOLOGY_M3)
        self.profile.update(campaign_root=str(self.campaign), campaign_id=self.campaign.name,
                            evidence_kind='REAL_MODEL', coverage={'requirement': 'partial'})
        self.section = store.section_path(self.campaign)
        self.grant = self.campaign / policy.CORE_BASELINE_ACTIVATION_FILENAME

    def start_endpoint(self, payloads=None):
        tasks = {task['id']: task for task in baseline.load_fixture(self.profile)['tasks']}
        responses = {uid: (200, wire('')) for uid in tasks}
        responses.update({'Q02': (200, wire('```json\n{"name":"Ridgeline","count":7}\n```')),
                          'Q04': (200, wire('11 tonnes')), 'Q06': (200, wire('gas is nitrogen', 'length')),
                          'perf-short': (200, sse('42')), 'perf-substantial': (200, sse('42'))})
        responses.update(payloads or {})
        server = support.SyntheticEndpoint(tasks_by_id=tasks, payloads=responses).start()
        self.addCleanup(server.stop)
        self.profile['runtime']['serve']['endpoint'] = server.endpoint_url
        server.echo_provider = lambda: {**support.identity_echo(self.profile),
                                        'sampling': policy.sampling_settings(self.profile)}
        return server

    def test_offline_planning_and_exact_grants_before_any_contact(self):
        with patch.object(preflight, 'open_request', side_effect=AssertionError('endpoint contacted')):
            profile_path = support.write_profile(self.work, self.profile)
            code, plan = cli('plan', '--profile', profile_path)
            self.assertEqual(code, 0, plan)
            self.assertEqual(plan['fixture_sha256'], policy.CORE_BASELINE_FIXTURE_SHA256)
            self.assertEqual(plan['profile_revision'], policy.digest(self.profile))
            self.assertFalse(plan['preflight']['contact']['endpoint'])
            self.assertFalse(self.campaign.exists())
            for selected in (None, policy.METHODOLOGY_M2, policy.METHODOLOGY_M3):
                bare = copy.deepcopy(self.profile)
                if selected is None:
                    del bare['framework']['methodology']
                else:
                    bare['framework']['methodology'] = selected
                code, candidate = cli('plan', '--profile', support.write_profile(
                    self.work, bare, name='selected-profile.json'))
                self.assertEqual(code, 0, candidate)
                self.assertEqual(candidate['framework']['methodology'],
                                 selected or policy.METHODOLOGY_M4)
                self.assertEqual(len(candidate['inventory_ids']), 61)
            code, blocked = cli('run', '--section', 'baseline', '--profile', profile_path)
            self.assertEqual(code, 2)
            self.assertIn('core_baseline.authorization', blocked['check'])
            self.campaign.mkdir(parents=True)
            self.grant.write_bytes(b'{')
            with self.assertRaisesRegex(policy.CheckError, 'core_baseline.authorization'):
                preflight.online(self.profile, core_baseline=True)
            grant = grant_for(self.profile)
            for field, value in {
                'activation': 'another gate', 'campaign': 'borrowed-campaign', 'framework': policy.FRAMEWORK,
                'methodology': policy.METHODOLOGY_M2, 'fixture_sha256': '0' * 64,
                'profile_id': 'other-profile', 'profile_revision': '0' * 64,
                'sections': ['baseline', 'coding'], 'operator': ' ',
                'authorized_utc': grant['expires_utc'], 'expires_utc': grant['authorized_utc'],
            }.items():
                with self.subTest(field=field):
                    rewrite(self.grant, {**grant, field: value})
                    with self.assertRaisesRegex(policy.CheckError, 'core_baseline.authorization'):
                        preflight.online(self.profile, core_baseline=True)
                    with self.assertRaisesRegex(policy.CheckError, 'core_baseline.authorization'):
                        runner.run(self.profile)
            other = copy.deepcopy(self.profile)
            other['hardware']['device']['driver_version'] = 'another-revision'
            rewrite(self.grant, grant)
            with self.assertRaisesRegex(policy.CheckError, 'core_baseline.authorization'):
                runner.run(other)
            self.assertFalse(self.section.exists())
            for section in ('coding', 'advanced-reasoning', 'advanced-long-context',
                            'advanced-tool-use', 'runtime-performance', 'helicopterbench'):
                with self.subTest(section=section):
                    code, blocked = cli('run', '--section', section, '--profile', profile_path)
                    self.assertEqual(code, 2)
                    expected = ('manifest.json' if section in policy.ADVANCED_GATE_SECTIONS.values()
                                else 'SOFTWARE_TEST only')
                    self.assertIn(expected, blocked['check'])
            with self.assertRaisesRegex(policy.CheckError, 'SOFTWARE_TEST only'):
                preflight.online(self.profile)

    def test_real_route_revokes_between_exchanges_and_replays_without_permission(self):
        def revoke_after_first(_index):
            self.grant.unlink()
            return 200, wire('a canned response')

        server = self.start_endpoint({'Q01': revoke_after_first})
        support.write_campaign_provenance(self.campaign, self.campaign.name)
        first_grant = grant_for(self.profile)
        rewrite(self.grant, first_grant)
        profile_path = support.write_profile(self.work, self.profile)
        code, status = cli('run', '--section', 'baseline', '--profile', profile_path)
        self.assertEqual(code, 130, status)
        self.assertEqual(server.post_count(), 1)
        self.assertEqual(server.post_count('Q01'), 1)
        first = self.section / 'evidence/Q01/0001/attempt.json'
        saved = first.read_bytes()
        calls = server.request_count()
        code, blocked = cli('resume', '--section', 'baseline', '--campaign', self.campaign)
        self.assertEqual(code, 2)
        self.assertIn('core_baseline.authorization', blocked['check'])
        self.assertEqual(server.request_count(), calls)
        # A new-style campaign record cannot reactivate an interrupted
        # qualification-era run after its old grant is retired.
        ordinary_authorization(self.profile)
        code, blocked = cli('resume', '--campaign', self.campaign)
        self.assertEqual(code, 2, blocked)
        self.assertIn(policy.CORE_BASELINE_ACTIVATION_FILENAME, blocked['check'])
        self.assertEqual(server.request_count(), calls)
        support.write_campaign_provenance(self.campaign, self.campaign.name)
        rewrite(self.grant, {**grant_for(self.profile), 'operator': 'synthetic renewal'})
        for wrong in (dict(self.profile, framework=framework(policy.METHODOLOGY_M2)),
                      dict(self.profile, evidence_kind='SOFTWARE_TEST')):
            with self.assertRaisesRegex(policy.CheckError, 'recovery.profile'):
                runner.run(wrong)
        self.assertEqual(server.request_count(), calls)
        bare = copy.deepcopy(self.profile)
        del bare['framework']['methodology']
        profile_path = support.write_profile(self.work, bare)
        code, status = cli('resume', '--section', 'baseline', '--campaign', self.campaign,
                           '--profile', profile_path)
        self.assertEqual(code, 0, status)
        self.assertEqual(server.post_count('Q01'), 1)
        self.assertEqual(first.read_bytes(), saved)
        self.assertEqual(server.post_count('tool-recovery-01'), 0)
        self.assertEqual(server.post_count('perf-short'), 3)
        self.grant.unlink()
        server.stop()
        with patch.object(preflight, 'open_request', side_effect=AssertionError('offline replay contacted endpoint')):
            reporting.report_section(self.campaign)
            reporting.report_campaign(self.campaign)
            config, model = reporting.finalized_model_evidence(self.section)
            self.assertEqual(config['core_baseline_activation']['sha256'], policy.digest(first_grant))
            q02 = model['effective_scores']['Q02']
            self.assertEqual(q02['outcome'], 'FAIL')
            self.assertTrue(q02['record']['diagnostics']['extracted_payload_diagnostic']['value_match'])
            self.assertEqual(model['effective_scores']['Q04']['outcome'], 'PASS')
            self.assertEqual(model['effective_scores']['Q06']['reason'], 'BUDGET_LIMITED')
            receipt = release_validation.validate_section(self.campaign, 'baseline')
            self.assertTrue(receipt['verified'])
            self.assertEqual((receipt['methodology'], receipt['evidence_kind']), (policy.METHODOLOGY_M3, 'REAL_MODEL'))
            self.assertEqual(release_validation.release_readiness([self.campaign])['evaluations'], [])
            self.assertEqual(publication.export_campaign(self.campaign)['disposition'], 'NOT_FOR_PUBLICATION')
            with self.assertRaisesRegex(policy.CheckError, 'qualification only'):
                publication.export_campaign(self.campaign, acceptance={}, review_source=Path(__file__))
            self.assertEqual(m3.baseline_evidence(self.campaign)['methodology'], policy.METHODOLOGY_M3)
            with self.assertRaisesRegex(policy.CheckError, 'do not authorize Agentic'):
                m3._progression(self.campaign, self.profile, 'agentic')
            self.assert_tamper_rejections()

    def test_canonical_witness_decisions_and_advanced_authorization(self):
        self.profile['capabilities'] = {'sandbox': True, 'isolation_approval': 'isolated synthetic fixture'}
        payloads = {uid: (200, wire(text)) for uid, text in {
            'coding-comprehension-01': '3', 'coding-correction-01': '5', 'coding-debug-01': 'A',
            'coding-generation-01': ('```python\ndef is_leap_year(year):\n'
                                     '    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)\n```'),
            'repository-timeout-01': ("```python\nDEFAULT_TIMEOUT = 30\nLOG_LEVEL = 'info'\n\n"
                                      "def resolve_timeout(timeout):\n"
                                      "    return DEFAULT_TIMEOUT if timeout is None else timeout\n```"),
            'reasoning-correctness-01': '0',
        }.items()}
        payloads['reasoning-consistency-01'] = (200, wire('3060', 'length'))
        payloads['tool-selection-01'] = (200, b'{"choices":[')
        decisions = []
        for method in (policy.METHODOLOGY_M2, policy.METHODOLOGY_M3):
            self.campaign = self.campaign.with_name('witness-baseline-' + method[-1])
            self.section = store.section_path(self.campaign)
            self.profile.update(campaign_id=self.campaign.name, campaign_root=str(self.campaign),
                                framework=framework(method))
            server = self.start_endpoint(payloads)
            support.write_campaign_provenance(self.campaign, self.campaign.name)
            grant = self.campaign / policy.CORE_BASELINE_ACTIVATION_FILENAME
            if method == policy.METHODOLOGY_M3:
                rewrite(grant, grant_for(self.profile))
            runner.run(self.profile)
            server.stop()
            grant.unlink(missing_ok=True)
            reporting.report_section(self.campaign)
            reporting.report_campaign(self.campaign)
            with patch.object(preflight, 'open_request', side_effect=AssertionError('witness contacted endpoint')):
                decision = m3.decisions(self.campaign, persist=True)
                self.assertEqual(store.read_json(decision.pop('evidence_path')), decision)
                self.assertEqual(m3.decisions(self.campaign), decision)
                decisions.append(decision)
        past, current = decisions
        self.assertEqual(past['decisions'], current['decisions'])
        self.assertEqual(current['methodology'], 'capability-witness/2')
        self.assertEqual(past['baseline']['fixture_sha256'],
                         '2831ca4b8192d318d3a3ba88ff6e053aefa03f83e02b891ad6229797fe92c0de')
        evidence = current['baseline']
        self.assertEqual({k: evidence[k] for k in (
            'campaign_id', 'campaign_root', 'framework', 'methodology', 'fixture_id', 'fixture_version',
            'fixture_sha256', 'profile_id', 'profile_revision', 'manifest_sha256', 'evidence_kind')}, {
            'campaign_id': self.campaign.name, 'campaign_root': str(self.campaign),
            'framework': policy.FRAMEWORK_M2, 'methodology': policy.METHODOLOGY_M3,
            'fixture_id': 'welp-model-baseline-3', 'fixture_version': '3.0.0',
            'fixture_sha256': policy.CORE_BASELINE_FIXTURE_SHA256, 'profile_id': self.profile['profile_id'],
            'profile_revision': policy.digest(self.profile),
            'manifest_sha256': policy.file_sha(self.section / 'manifest.json'), 'evidence_kind': 'REAL_MODEL'})
        self.assertEqual(m3.baseline_evidence(self.campaign, self.profile), evidence)
        result = current['decisions']['result']['decisions']
        self.assertEqual({name: row['standard_eligibility']['decision'] for name, row in result.items()},
                         {'coding': 'ADVANCE', 'reasoning': 'NOT_ELIGIBLE',
                          'long-context': 'NOT_APPLICABLE', 'tool-use': 'DEFERRED'})
        self.assertEqual(evidence['effective_scores']['reasoning-consistency-01']['reason'], 'BUDGET_LIMITED')
        self.assertEqual(evidence['effective_scores']['reasoning-evidence-01']['reason'], 'UNSCORABLE_ANSWER')
        self.assertEqual(evidence['effective_scores']['tool-selection-01']['execution'], 'INVALID')
        inputs = self.work / 'witness-defaults.json'
        rewrite(inputs, {})
        code, status = cli('status', '--section', 'baseline', '--campaign', self.campaign,
                           '--advancement-inputs', inputs)
        self.assertEqual(code, 0, status)
        self.assertEqual(status['advancement'], current)

        mixed = {**self.profile, 'framework': framework(policy.METHODOLOGY_M2)}
        wrong = copy.deepcopy(self.profile)
        wrong['runtime']['engine']['version'] = 'another revision'
        for incompatible in (mixed, wrong):
            with self.assertRaisesRegex(policy.CheckError, 'progression.profile'):
                m3.baseline_evidence(self.campaign, incompatible)
        same_gate = coding._advancement_gate(self.profile)
        self.assertEqual(same_gate['baseline']['manifest_sha256'], evidence['manifest_sha256'])
        self.assertEqual(same_gate['witness_decision_sha256'], current['decision_sha256'])
        self.assertEqual(same_gate['witness_definition_sha256'], current['decisions']['definition_sha256'])
        for branch, disposition in (('reasoning', 'NOT_ELIGIBLE'), ('long-context', 'NOT_APPLICABLE'),
                                    ('tool-use', 'DEFERRED')):
            with self.subTest(branch=branch), self.assertRaisesRegex(policy.CheckError, disposition):
                coding._advancement_gate(self.profile, branch)
        with self.assertRaisesRegex(policy.CheckError, 'canonical REAL_MODEL'):
            coding._advancement_gate({**self.profile, 'evidence_kind': 'SOFTWARE_TEST'})
        with self.assertRaisesRegex(policy.CheckError, 'revision mismatch'):
            coding._advancement_gate(wrong)
        self.exercise_advanced_reuse(evidence, same_gate)
        # A /2 profile cannot consume an ADVANCE decision by pointing to the
        # same /3 campaign, even without a formal reuse reference.
        with self.assertRaisesRegex(policy.CheckError, 'do not authorize Advanced'):
            coding._advancement_gate(mixed)
        with self.assertRaisesRegex(policy.CheckError, 'Agentic readiness'):
            scored._baseline(self.profile)
        export = publication.export_campaign(self.campaign)
        self.assertEqual(export['disposition'], 'NOT_FOR_PUBLICATION')
        self.assertEqual(export['capability_advancement'][0]['decision_sha256'], current['decision_sha256'])
        with self.assertRaisesRegex(policy.CheckError, 'qualification only'):
            publication.export_campaign(self.campaign, acceptance={}, review_source=Path(__file__))
        self.assertEqual(release_validation.release_readiness([self.campaign])['evaluations'], [])

        with tempfile.TemporaryDirectory(dir=self.work) as tmp:
            borrowed = Path(tmp) / self.campaign.name
            copied = store.section_path(borrowed)
            shutil.copytree(self.section, copied)
            summary = copied / 'model-summary.json'
            rewrite(summary, reporting.model_summary(copied))
            reseal(copied, summary, attempt=False)
            with self.assertRaisesRegex(policy.CheckError, 'progression.campaign'):
                m3.decisions(borrowed)
            wrong_source = {**self.profile, 'deployment': {**self.profile.get('deployment', {}),
                'reuse_baseline': {'campaign_root': str(borrowed),
                                   'section_manifest_sha256': policy.file_sha(copied / 'manifest.json')}}}
            with self.assertRaisesRegex(policy.CheckError, 'not at its recorded canonical source'):
                # Use a distinct target, so the copied source reaches the canonical source check.
                target = self.campaign.with_name('copied-source-probe')
                coding._advancement_gate({**wrong_source, 'campaign_id': target.name, 'campaign_root': str(target)})
        # A new canonical capture with the same scientific configuration is
        # not entitled to another campaign's otherwise replayable attempts.
        borrowed = self.campaign.with_name('witness-borrowed-attempts')
        target = store.section_path(borrowed)
        borrower = {**self.profile, 'campaign_id': borrowed.name, 'campaign_root': str(borrowed)}
        support.write_campaign_provenance(borrowed, borrowed.name)
        active = borrowed / policy.CORE_BASELINE_ACTIVATION_FILENAME
        rewrite(active, grant_for(borrower))
        runner.initialize(borrower, target)
        active.unlink()
        for name in ('admission', 'evidence'):
            shutil.copytree(self.section / name, target / name)
        reporting.report_section(borrowed)
        with self.assertRaisesRegex(policy.CheckError, 'attempt belongs to a different campaign'):
            m3.decisions(borrowed)
        private = self.work / 'research/methodology/private-stage-b'
        private.mkdir(parents=True)
        rewrite(private / 'selection.json', {'evidence_kind': 'REAL_MODEL', 'canonical_campaign': False})
        with self.assertRaisesRegex(policy.CheckError, 'manifest'):
            m3.decisions(private)
        private_ref = {**self.profile, 'deployment': {**self.profile.get('deployment', {}),
            'reuse_baseline': {'campaign_root': str(private), 'section_manifest_sha256': '0' * 64}}}
        with self.assertRaisesRegex(policy.CheckError, 'manifest.json'):
            coding._advancement_gate(private_ref)

    def exercise_advanced_reuse(self, evidence, same_gate):
        _, tasks = coding.load_tasks()
        target = self.campaign.with_name('advanced-target')
        receiver = copy.deepcopy(self.profile)
        receiver.update(campaign_id=target.name, campaign_root=str(target))
        reference = {'campaign_root': str(self.campaign),
                     'section_manifest_sha256': evidence['manifest_sha256']}
        receiver.setdefault('deployment', {})['reuse_baseline'] = reference
        server = support.SyntheticEndpoint(tasks_by_id=tasks,
            payloads={uid: (200, wire('No code.')) for uid in tasks}).start()
        self.addCleanup(server.stop)
        receiver['runtime']['serve']['endpoint'] = server.endpoint_url
        server.echo_provider = lambda: {**support.identity_echo(receiver),
                                        'sampling': policy.sampling_settings(receiver)}
        profile_file = self.work / 'advanced-profile.json'
        rewrite(profile_file, receiver)
        code, plan = cli('plan', '--section', 'coding', '--profile', profile_file)
        self.assertEqual(code, 0, plan)
        gate = plan['gate']
        self.assertEqual(gate['baseline'], same_gate['baseline'])
        self.assertEqual(gate['section'], 'coding')
        self.assertEqual(gate['campaign_id'], target.name)
        self.assertEqual(gate['profile_revision'], policy.digest(receiver))
        reference['section_manifest_sha256'] = '0' * 64
        with self.assertRaisesRegex(policy.CheckError, 'recorded manifest identity mismatch'):
            coding._advancement_gate(receiver)
        reference['section_manifest_sha256'] = evidence['manifest_sha256']
        incompatible = copy.deepcopy(receiver)
        incompatible['runtime']['context_capacity'] += 1
        with self.assertRaisesRegex(policy.CheckError, 'incompatible scientific configuration'):
            coding._advancement_gate(incompatible)
        support.write_campaign_provenance(target, target.name)
        activation = target / policy.ACTIVATION_FILENAME
        grant = {**grant_for(receiver), 'activation': policy.CORE_ADVANCED_ACTIVATION, 'sections': ['coding'],
                 'gate_sha256': policy.digest(gate)}
        for change in ({'sections': ['advanced-reasoning']}, {'gate_sha256': '0' * 64},
                       {'expires_utc': '2020-01-01T00:00:00+00:00'}, {'campaign': self.campaign.name},
                       {'profile_revision': '0' * 64}, {'activation': policy.CORE_BASELINE_ACTIVATION}):
            rewrite(activation, {**grant, **change})
            with self.subTest(grant=change), self.assertRaisesRegex(policy.CheckError, 'core_advanced.authorization'):
                coding.run(receiver)
        activation.unlink()
        code, refusal = cli('run', '--section', 'coding', '--profile', profile_file)
        self.assertEqual(code, 2, refusal)
        self.assertIn('core_advanced.authorization', refusal['check'])
        self.assertFalse(server.gets)
        self.assertFalse(server.post_count())
        self.assertFalse(coding.section_path(target).exists())

        rewrite(activation, grant)
        original_intent = store.generation_intent

        def commit_and_revoke(*args, **kwargs):
            original_intent(*args, **kwargs)
            activation.unlink()

        with patch.object(store, 'generation_intent', side_effect=commit_and_revoke):
            with self.assertRaisesRegex(policy.CheckError, 'core_advanced.authorization'):
                coding.run(receiver)
        self.assertFalse(server.post_count())
        section = coding.section_path(target)
        intent = section / 'evidence/advanced-module-01/0001/generation-0001-intent.json'
        self.assertIn('core_advanced_activation', store.read_json(intent))
        with self.assertRaisesRegex(policy.CheckError, 'core_advanced.authorization'):
            coding.resume(target, receiver)
        rewrite(activation, grant)
        code, status = cli('resume', '--section', 'coding', '--campaign', target, '--profile', profile_file)
        self.assertEqual(code, 0, status)
        self.assertEqual(status['state'], 'COMPLETED')
        self.assertEqual(server.post_count(), len(tasks))
        activation.unlink()
        self.assertEqual(coding.report_section(target)['disposition'], 'PASS')
        verified = release_validation.validate_section(target, 'coding')
        self.assertTrue(verified['verified'], verified)
        self.assertEqual(verified['advancement_gate'], gate)
        self.assertEqual(release_validation.release_readiness([self.campaign, target])['evaluations'], [])
        visibility = target / 'summaries/website-publication.json'
        visibility.parent.mkdir(exist_ok=True)
        rewrite(visibility, {'disposition': 'WEBSITE_READY'})
        with self.assertRaisesRegex(policy.CheckError, 'qualification only'):
            publication.export_campaign(target)
        recorded = section / 'run.json'
        config = store.read_json(recorded)
        config['gate']['witness_decision_sha256'] = 'f' * 64
        rewrite(recorded, config)
        reseal(section, recorded, attempt=False)
        with self.assertRaisesRegex(policy.CheckError, 'gate mismatch'):
            release_validation.validate_section(target, 'coding')

        # Ordinary campaign authorization alone can dispatch this eligible
        # section, but it cannot make its qualification-only parent public.
        successor = target.with_name('ordinary-advanced-target')
        ordinary = dict(receiver, campaign_id=successor.name, campaign_root=str(successor))
        planned = coding.plan(ordinary)
        scope = {'profile_revision': policy.digest(ordinary), 'gate_sha256': '0' * 64}
        ordinary_authorization(ordinary, {'coding': scope})
        posts = server.post_count()
        with self.assertRaisesRegex(policy.CheckError, 'core_advanced.authorization'):
            coding.run(ordinary)
        self.assertEqual(server.post_count(), posts)
        scope['gate_sha256'] = policy.digest(planned['gate'])
        auth = ordinary_authorization(ordinary, {'coding': scope})
        self.assertEqual(coding.run(ordinary)['state'], 'COMPLETED')
        self.assertEqual(server.post_count() - posts, len(tasks))
        auth.unlink()
        coding.report_section(successor)
        reporting.report_campaign(successor)
        self.assertTrue(release_validation.validate_campaign(successor)['all_finalized_sections_verified'])
        with self.assertRaisesRegex(policy.CheckError, 'qualification only'):
            publication.export_campaign(successor, acceptance={}, review_source=Path(__file__))

    def assert_tamper_rejections(self):
        for case in ('diagnostics', 'kind', 'admission', 'intent', 'missing intent', 'fixture', 'unfinalized'):
            with self.subTest(case=case), tempfile.TemporaryDirectory(dir=self.work) as tmp:
                campaign = Path(tmp)
                section = store.section_path(campaign)
                shutil.copytree(self.section, section)
                if case == 'unfinalized':
                    (section / 'manifest.json').unlink()
                    with self.assertRaisesRegex(policy.CheckError, 'manifest'):
                        m3.decisions(campaign)
                    continue
                if case == 'fixture':
                    file = section / 'fixture.json'
                    fixture = store.read_json(file)
                    fixture['version'] = '3.0.1'
                    rewrite(file, fixture)
                    config = store.read_json(section / 'run.json')
                    rewrite(section / 'run.json', {**config, 'fixture_sha256': policy.digest(fixture)})
                    reseal(section, file, attempt=False)
                    with self.assertRaisesRegex(policy.CheckError, 'qualification.fixture'):
                        m3.decisions(campaign)
                    continue
                path = section / 'evidence/Q02/0001'
                file = path / {'diagnostics': 'score.json', 'kind': 'score.json',
                               'admission': 'conditions.json', 'intent': 'generation-0001-intent.json',
                               'missing intent': 'generation-0001-intent.json'}[case]
                value = store.read_json(file)
                if case == 'diagnostics':
                    value['record']['diagnostics']['whole_object'] = True
                elif case == 'kind':
                    value['evidence_kind'] = 'SOFTWARE_TEST'
                elif case == 'admission':
                    value['preflight']['core_baseline_activation']['sha256'] = '0' * 64
                elif case == 'intent':
                    value['request']['seed'] = 42
                if case == 'missing intent':
                    file.unlink()
                else:
                    rewrite(file, value)
                reseal(section, file)
                with self.assertRaisesRegex(policy.CheckError, 'validation.scoring|evidence.complete|replay.authorization'):
                    release_validation.validate_section(campaign, 'baseline')
                with self.assertRaisesRegex(policy.CheckError, 'validation.scoring|evidence.complete|replay.authorization'):
                    m3.decisions(campaign)

    def test_revocation_during_intent_write_prevents_send(self):
        server = self.start_endpoint()
        support.write_campaign_provenance(self.campaign, self.campaign.name)
        rewrite(self.grant, grant_for(self.profile))
        original = store.generation_intent

        def commit_and_revoke(*args, **kwargs):
            original(*args, **kwargs)
            self.grant.unlink()

        with patch.object(store, 'generation_intent', side_effect=commit_and_revoke):
            status = runner.run(self.profile)
        self.assertEqual(status['state'], 'INTERRUPTED')
        self.assertIn('core_baseline.authorization', status['interruption'])
        self.assertGreater(len(server.gets), 0)
        self.assertEqual(server.post_count(), 0)
        path = self.section / 'evidence/Q01/0001'
        self.assertTrue((path / 'generation-0001-intent.json').is_file())
        self.assertFalse((path / 'response.raw').exists())


class OrdinaryCorePublication(GenericMeterBase):
    """Canned loopback bodies exercise admission, execution and acceptance as written."""

    def build_real_profile(self, *args, **kwargs):
        profile = super().build_real_profile(*args, **kwargs)
        profile['framework'] = framework(policy.METHODOLOGY_M3)
        return profile

    def apply_declaration(self, *, requirement='full'):
        # The reusable fixture creates the complete qualified meter records;
        # validate the resulting profile through the ordinary Core entry point.
        capabilities = {'sandbox': True, 'isolation_approval': 'synthetic isolated checks',
                        'native_tools': True, 'qualification_source': 'synthetic native witness',
                        'context_meter': {'contract': policy.CONTEXT_METER_CONTRACT,
                                          'adapter': self.adapter_ref, 'geometry_evidence': self.geometry_ref,
                                          'witnesses': self.witnesses}}
        self.profile.update(capabilities=capabilities, coverage={'requirement': requirement})
        policy.validate_profile(self.profile, core_baseline=True)

    def test_ordinary_full_capability_export_and_partial_performance_acceptance(self):
        config = self.profile
        baseline_fixture = baseline.load_fixture(config)
        q04 = next(row['messages'] for row in baseline_fixture['tasks'] if row['id'] == 'Q04')
        self.endpoint.completion = lambda body: (
            200, sse('42') if body.get('stream') else
            wire('12 tonnes') if body['messages'] == q04 else wire('Canned incomplete answer.', 'length'))
        profile_path = support.write_profile(self.work, config)
        code, rejected = cli('run', '--profile', profile_path)
        self.assertEqual(code, 2, rejected)
        self.assertIn('core_baseline.authorization', rejected['check'])
        self.assertFalse(self.endpoint.counts)
        auth = ordinary_authorization(config)
        record = store.read_json(auth)
        initial = record['core_authorization']
        rewrite(auth, {**record, 'core_authorization': {
            **initial, 'sections': {'baseline': {'profile_revision': '0' * 64}}}})
        code, rejected = cli('run', '--profile', profile_path)
        self.assertEqual(code, 2, rejected)
        self.assertFalse(self.endpoint.counts)
        rewrite(auth, record)
        original_intent = store.generation_intent

        def revoke_after_intent(*args, **kwargs):
            original_intent(*args, **kwargs)
            auth.unlink()

        with patch.object(store, 'generation_intent', side_effect=revoke_after_intent):
            code, stopped = cli('run', '--profile', profile_path)
        self.assertEqual(code, 130, stopped)
        self.assertEqual(self.endpoint.counts.get('chat/completions', 0), 0)
        rewrite(auth, record)
        unpinned = copy.deepcopy(config)
        del unpinned['framework']['methodology']
        profile_path = support.write_profile(self.work, unpinned)
        code, complete = cli('resume', '--campaign', self.campaign, '--profile', profile_path)
        self.assertEqual(code, 0, complete)
        self.assertEqual(complete['state'], 'COMPLETED', complete)
        section = store.section_path(self.campaign)
        self.assertFalse((self.campaign / policy.CORE_BASELINE_ACTIVATION_FILENAME).exists())
        intent = store.read_json(section / 'evidence/Q04/0001/generation-0001-intent.json')
        self.assertEqual(intent['core_baseline_activation']['sha256'], policy.digest(record))
        auth.unlink()
        self.endpoint.close()
        reporting.report_section(self.campaign)
        reporting.report_campaign(self.campaign)
        export = publication.export_campaign(self.campaign)
        self.assertEqual(export['disposition'], 'NOT_FOR_PUBLICATION')
        baseline_row, = export['welp_sections']
        self.assertEqual(baseline_row['methodology'], policy.METHODOLOGY_M3)
        self.assertEqual(baseline_row['fixture_sha256'], policy.CORE_BASELINE_FIXTURE_SHA256)
        self.assertEqual(next(row['outcome'] for row in baseline_row['units'] if row['unit_id'] == 'Q04'), 'FAIL')
        binding = publication._partial_baseline_binding(baseline_row)
        partial = {**binding, 'unavailable_because': dict.fromkeys(binding['measurement_gaps'], 'No memory observer'),
                   'supported_conclusions': 'Capability evidence is resolved.',
                   'unsupported_conclusions': 'No complete performance claim.'}
        source = self.work / 'review.json'
        source.write_text('synthetic ordinary decision')
        manifests = {'baseline': policy.file_sha(section / 'manifest.json')}
        receipt = acceptance_for(self.campaign, manifests, source, partial_coverage=partial)
        rewrite(source, {k: v for k, v in receipt.items()
                         if k not in ('schema', 'reviewed_at', 'review_source_sha256')})
        receipt['review_source_sha256'] = policy.file_sha(source)
        accepted = publication.export_campaign(self.campaign, acceptance=receipt, review_source=source)
        self.assertEqual(accepted['disposition'], 'WEBSITE_READY')
        self.assertEqual(accepted['welp_sections'], export['welp_sections'])
        self.assertIn('separate owner authorization', accepted['reason'])
        with self.assertRaisesRegex(policy.CheckError, 'original replay-verified'):
            publication.accepted_export(export, receipt, source)
        with self.assertRaisesRegex(policy.CheckError, 'exact finalized sections'):
            publication.export_campaign(self.campaign, acceptance={
                **receipt, 'section_manifests': {'baseline': '0' * 64}}, review_source=source)

    def test_ordinary_technical_invalidity_remains_private(self):
        tasks = baseline.load_fixture(self.profile)['tasks']
        q04 = next(row['messages'] for row in tasks if row['id'] == 'Q04')
        self.endpoint.completion = lambda body: (
            200, sse('42') if body.get('stream') else
            b'{"choices":[' if body['messages'] == q04 else wire('Canned incomplete answer.', 'length'))
        auth = ordinary_authorization(self.profile)
        self.assertEqual(runner.run(self.profile)['state'], 'COMPLETED_PARTIAL')
        auth.unlink()
        self.endpoint.close()
        reporting.report_section(self.campaign)
        reporting.report_campaign(self.campaign)
        export = publication.export_campaign(self.campaign)
        section, = export['welp_sections']
        score = next(row for row in section['units'] if row['unit_id'] == 'Q04')
        self.assertEqual((score['execution'], score['outcome']), ('INVALID', 'INVALID'))
        source = self.work / 'invalid-review.json'
        source.write_text('Synthetic receipt cannot waive a missing mandatory observation.')
        receipt = acceptance_for(self.campaign, {'baseline': section['manifest_sha256']}, source)
        with self.assertRaisesRegex(policy.CheckError, 'resolved capability'):
            publication.export_campaign(self.campaign, acceptance=receipt, review_source=source)
