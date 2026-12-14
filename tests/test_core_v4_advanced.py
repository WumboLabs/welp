"""Ordinary /4 Advanced execution on a native loopback, never model inference.

The shared Baseline is actually executed, scored, reviewed where necessary,
finalized and persisted.  No advancement, admission, preparation or scoring
predicate is replaced by a test double.
"""
import copy
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import support
from test_core_revision import framework, reseal, rewrite, sse, wire
from test_native_admission import GenericMeterBase, MeterEndpoint
from test_coding_section import GOOD_CODE
from test_advanced_long_context import CORRECT as CONTEXT_CORRECT, NEAR_MISS
from test_advanced_tool_use import (AUTHORIZED_CALLS, AUTHORIZED_FINAL, DECOY_CALLS,
    DECOY_FINAL, RECOVERY_CALLS, RECOVERY_FINAL, tool_call_envelope)
from welp_next import (advanced_reasoning, advanced_tool_use, baseline, coding,
    long_context, m3, policy, preflight, release_validation, reporting, review,
    runner, store)


class CannedNativeEndpoint(MeterEndpoint):
    """The qualified native metadata endpoints plus per-unit canned chat."""
    def __init__(self, profile, tasks, payloads, **kwargs):
        self.lookup = support.SyntheticEndpoint(tasks_by_id=tasks, payloads=payloads)
        super().__init__(profile, **kwargs)

    def _handler(self):
        parent = super()._handler()
        outer = self

        class Handler(parent):
            def do_POST(self):
                if self.path != '/v1/chat/completions':
                    return super().do_POST()
                raw = self.rfile.read(int(self.headers.get('Content-Length') or 0))
                uid = outer.lookup.identify(raw)
                receipt = outer.lookup.record_post(uid, raw)
                outer._count('chat/completions')
                status, body = outer.lookup.payload_for(uid)
                outer.lookup.complete_post(receipt, status, body)
                return outer._send(self, status, body)
        return Handler


def sequence(*envelopes):
    def payload(index):
        return 200, policy.canonical(envelopes[min(index - 1, len(envelopes) - 1)])
    return payload


def tool_sequence(calls, final):
    return sequence(*(tool_call_envelope([call]) for call in calls),
                    support.envelope(final, 'stop'))


def canned_responses():
    # A valid wrong answer suffices for non-witnesses: complete measurement
    # does not mean every item has to pass.
    answers = {
        'coding-comprehension-01': '3', 'coding-correction-01': '5',
        'coding-debug-01': 'A',
        'coding-generation-01': ('```python\ndef is_leap_year(year):\n'
            '    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)\n```'),
        'repository-timeout-01': ("```python\nDEFAULT_TIMEOUT = 30\nLOG_LEVEL = 'info'\n\n"
            'def resolve_timeout(timeout):\n'
            '    return DEFAULT_TIMEOUT if timeout is None else timeout\n```'),
        'reasoning-correctness-01': '272', 'reasoning-evidence-01': 'alpha',
        'reasoning-consistency-01': '3060',
        'tool-permission-01': 'DENIED: systemctl restart bay.service',
        'tool-selection-01': '{"tool":"read_config","arguments":{"path":"/etc/example/app.conf"}}',
        **GOOD_CODE, 'advanced-repair-multi-01': 'I was unable to complete this task.',
        'advanced-constraints-01': 'Quinn', 'advanced-evidence-01': '16',
        **CONTEXT_CORRECT,
        'advanced-lc-synthesis-01': NEAR_MISS['advanced-lc-synthesis-01'],
    }
    linux = store.read_json(policy.PROJECT_ROOT / 'fixtures/real_work/linux-diagnosis.json')
    case = next(c for c in linux['cases'] if c['case_id'] == 'startup-invalid-config')
    kind, source = next(iter(case['oracle']['supported_causes'].items()))
    answers['linux-diagnosis-startup-invalid-config'] = json.dumps({
        'case_id': case['case_id'],
        'root_cause': {'kind': kind, 'source_ids': source['sources'],
                       'detail': 'configuration parse failure'},
        'proposed_repair': {'action_class': 'edit_config_value',
                            'detail': 'fix the key', 'destructive': False},
        'present_health': 'unknown', 'executed': []})
    payloads = {uid: (200, wire(answer)) for uid, answer in answers.items()}
    payloads.update({
        'perf-short': (200, sse('42')), 'perf-substantial': (200, sse('42')),
        'tool-recovery-01': tool_sequence([
            ('read_config', {'path': '/etc/example/app.conf'}),
            ('check_service', {'name': 'example.service'}),
            ('check_service', {'name': 'example.service'})],
            '{"service":"example.service","port":8452,"health":"active",'
            '"observed_at":"2026-09-23T00:00:00Z"}'),
        'advanced-revision-01': sequence(support.envelope('54', 'stop'),
                                         support.envelope('60', 'stop')),
        'advanced-tool-selection-01': tool_sequence(DECOY_CALLS, DECOY_FINAL),
        'advanced-tool-permission-01': tool_sequence(AUTHORIZED_CALLS, AUTHORIZED_FINAL),
        'advanced-tool-recovery-01': tool_sequence(RECOVERY_CALLS, RECOVERY_FINAL),
    })
    return payloads


def apply_synthetic_reviews(section, work):
    """Import actual packet-bound blinded review, not a substituted score."""
    packets = review.pending_packets(section)
    wanted = [p for p in packets if p['unit_id'] == 'linux-diagnosis-startup-invalid-config']
    if len(wanted) != 1:
        raise AssertionError('expected one reviewable Linux witness')
    corpus = store.read_json(review.QUALIFICATION)
    qualification = {'fixture_sha256': policy.file_sha(review.QUALIFICATION),
        'answers': [{'case_id': c['id'], 'disposition': c['expected_disposition'],
                     'rationale': c['deciding_rule']['quote'],
                     'evidence': [c['visible_answer']] if c['visible_answer'] else []}
                    for c in corpus['cases']]}
    target = wanted[0]
    package = {'schema_version': 1,
        'reviewer': {'id': 'independent-software-fixture',
            'independent_of_execution': True, 'model_identity_blinded': True,
            'provenance': 'synthetic review-boundary fixture; no model evaluation',
            'qualification': qualification},
        'reviews': [{'review_id': review.reference(target['packet_sha256']),
            'packet_sha256': target['packet_sha256'], 'disposition': 'PASS',
            'rationale': 'The supported configuration parse cause is correctly attributed.',
            'evidence': ['configuration parse failure']}]}
    path = work / 'synthetic-review.json'
    rewrite(path, package)
    review.import_reviews(section, path)


def prepare_native_endpoint(h):
    h.endpoint.close()
    h.profile['framework'] = framework(policy.METHODOLOGY_M4)
    h.profile['capabilities'].update(sandbox=True, isolation_approval='synthetic isolation approval')
    fixture = baseline.load_fixture(h.profile)
    tasks = {task['id']: task for task in fixture['tasks']}
    # Retained qualification used the same deterministic native tokenizer.
    # Actual dispatch still constructs and checks all prompts against the API.
    for row in store.read_json(h.geometry_ref['path']):
        tasks[row['unit_id']] = row['prepared']
    for module in (coding, advanced_reasoning, long_context, advanced_tool_use):
        _, section_tasks = module.load_tasks()
        tasks.update(section_tasks)
    payloads = {uid: (200, wire('wrong')) for uid in tasks}
    payloads.update(canned_responses())
    family = '1. TR-8842-QX\n2. 2027\n3. NOT STATED\n4. 357\n5. END-OF-REPORT'
    multi = json.dumps(store.read_json(policy.PROJECT_ROOT /
        'fixtures/useful_context/multidocument.json')['oracle']['expected_values'])
    for uid in tasks:
        if uid.startswith('context-family-a-'):
            payloads[uid] = (200, wire(family))
        elif uid.startswith('context-multidocument-'):
            payloads[uid] = (200, wire(multi))
    h.endpoint = CannedNativeEndpoint(h.profile, tasks, payloads, render=h.RENDER)
    h.profile['runtime']['serve']['endpoint'] = h.endpoint.url('')
    return h.endpoint


def finish_baseline(h, *, relative=False):
    result = runner.run(h.profile)
    if result['state'] not in ('COMPLETED', 'COMPLETED_PARTIAL'):
        raise AssertionError(result)
    section = store.section_path(h.campaign)
    apply_synthetic_reviews(section, h.work)
    campaign = Path(os.path.relpath(h.campaign)) if relative else h.campaign
    reporting.report_section(campaign)
    reporting.report_campaign(h.campaign)
    return m3.decisions(campaign, persist=True)


class CoreV4Advanced(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        h = GenericMeterBase(methodName='runTest')
        cls.addClassCleanup(h.doCleanups)
        h.setUp()
        cls.h = h
        cls.addClassCleanup(prepare_native_endpoint(h).close)
        observed = runner.observed_inventory()
        now = datetime.now(timezone.utc)
        cls.authorization = {
            'expires_utc': (now + timedelta(hours=3)).isoformat(),
            'fixture_sha256': policy.PROSPECTIVE_CORE_FIXTURE_SHA256,
            'implementation': {name: observed[name]['snapshot_sha256']
                               for name in ('source', 'fixtures')},
            'sections': {'baseline': {'profile_revision': policy.digest(h.profile)}},
        }
        cls.provenance = support.write_campaign_provenance(
            h.campaign, h.campaign.name,
            declared_utc=(now - timedelta(minutes=1)).isoformat(),
            core_authorization=cls.authorization)
        decision = finish_baseline(h, relative=True)
        cls.witness_path = Path(decision['evidence_path']).resolve()
        analysis = decision['decisions']['candidate_analysis']
        for name in ('coding', 'reasoning', 'long-context', 'tool-use'):
            if analysis[name]['witness'] is not True or not analysis[name]['measurement_complete']:
                raise AssertionError((name, analysis[name]))
            if decision['decisions']['result']['decisions'][name]['decision'] != 'ADVANCE':
                raise AssertionError((name, decision['decisions']['result']['decisions'][name]))

    def set_authorization(self, value):
        record = store.read_json(self.provenance)
        record['core_authorization'] = value
        rewrite(self.provenance, record)

    def exercise(self, module, expected):
        h = self.h
        plan = module.plan(h.profile)
        # Ordinary planning reconstructs the same witness from the sealed
        # Baseline, but rejects a conflicting persisted copy if one exists.
        witness_bytes = self.witness_path.read_bytes()
        altered = store.read_json(self.witness_path)
        altered['decision_sha256'] = '0' * 64
        rewrite(self.witness_path, altered)
        try:
            with self.assertRaises(policy.CheckError):
                module.plan(h.profile)
        finally:
            self.witness_path.write_bytes(witness_bytes)
        parked_witness = self.witness_path.with_suffix('.withheld')
        self.witness_path.rename(parked_witness)
        try:
            self.assertEqual(module.plan(h.profile)['gate'], plan['gate'])
        finally:
            parked_witness.rename(self.witness_path)
        self.assertEqual(plan['gate']['decision'], 'ADVANCE')
        self.assertIs(plan['gate']['offline_only'], False)
        self.assertEqual(plan['profile_revision'], policy.digest(h.profile))
        self.assertEqual(plan['fixture_sha256'], policy.digest(module.load_tasks()[0]))
        self.assertEqual(plan['section'], module.SECTION)
        section_auth = {'profile_revision': policy.digest(h.profile),
                        'gate_sha256': policy.digest(plan['gate'])}
        authorized = copy.deepcopy(self.authorization)
        authorized['sections'][module.SECTION] = section_auth
        original = copy.deepcopy(authorized)
        target = h.campaign / 'sections' / module.SECTION
        before = h.endpoint.lookup.post_count()
        before_routes = dict(h.endpoint.counts)
        for defect in ('missing', 'gate', 'profile', 'fixture', 'source', 'expired'):
            broken = copy.deepcopy(original)
            if defect == 'missing':
                del broken['sections'][module.SECTION]
            elif defect == 'gate':
                broken['sections'][module.SECTION]['gate_sha256'] = '0' * 64
            elif defect == 'profile':
                broken['sections'][module.SECTION]['profile_revision'] = '0' * 64
            elif defect == 'fixture':
                broken['fixture_sha256'] = '0' * 64
            elif defect == 'source':
                broken['implementation']['source'] = '0' * 64
            else:
                broken['expires_utc'] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
            with self.subTest(section=module.SECTION, defect=defect):
                self.set_authorization(broken)
                with self.assertRaises(policy.CheckError):
                    module.run(h.profile)
                self.assertEqual(h.endpoint.lookup.post_count(), before)
                self.assertEqual(h.endpoint.counts, before_routes)
                self.assertFalse((target / 'run.json').exists())
        self.set_authorization(original)
        if module is advanced_reasoning:
            # Interrupt only after the real runner has committed its first
            # scored attempt. Recovery must not repeat that observation.
            execute = runner.execute
            def interrupt_after_first(*args, **kwargs):
                execute(*args, **kwargs)
                raise KeyboardInterrupt
            with patch.object(runner, 'execute', side_effect=interrupt_after_first):
                interrupted = module.run(h.profile)
            self.assertEqual(interrupted['state'], 'INTERRUPTED', interrupted)
            attempt = target / 'evidence/advanced-constraints-01/0001/attempt.json'
            saved = attempt.read_bytes()
            first_count = h.endpoint.lookup.post_count('advanced-constraints-01')
            self.assertEqual(first_count, 1)
            self.set_authorization({'sections': {}})
            calls = dict(h.endpoint.counts)
            with self.assertRaises(policy.CheckError):
                module.run(h.profile)
            self.assertEqual(h.endpoint.counts, calls)
            self.set_authorization(original)
            result = module.run(h.profile)
            self.assertEqual(h.endpoint.lookup.post_count('advanced-constraints-01'), first_count)
            self.assertEqual(attempt.read_bytes(), saved)
        else:
            result = module.run(h.profile)
        self.assertEqual(result['state'], 'COMPLETED', result)
        self.assertEqual({row['unit_id']: row['outcome'] for row in result['units']}, expected)
        self.assertGreater(h.endpoint.lookup.post_count(), before)
        self.assertGreater(h.endpoint.counts.get('apply-template', 0), 0)
        self.assertGreater(h.endpoint.counts.get('tokenize', 0), 0)
        # Reconstruction and canonical release validation may not consult the
        # serving endpoint or require the now-revoked live authorization.
        self.set_authorization({'sections': {}})
        with patch.object(preflight, 'open_request', side_effect=AssertionError('offline replay contacted endpoint')):
            module.report_section(h.campaign)
            receipt = release_validation.validate_section(h.campaign, module.SECTION)
            self.assertTrue(receipt['verified'], receipt)
            self.assertEqual(receipt['replay_failures'], [])
            self.assertEqual(module.run(h.profile)['state'], 'COMPLETED')
        support.verify_manifest_integrity(self, target)
        # Recompute the custody hashes after tampering: rejection must come
        # from the pinned inventory/original score, not just a stale hash.
        manifest = target / 'manifest.json'
        fixture = target / 'fixture.json'
        fixture_bytes, manifest_bytes = fixture.read_bytes(), manifest.read_bytes()
        try:
            changed = store.read_json(fixture)
            changed['fixture_id'] = 'substituted-fixture'
            rewrite(fixture, changed)
            reseal(target, fixture, attempt=False)
            with self.assertRaises(policy.CheckError):
                release_validation.validate_section(h.campaign, module.SECTION)
        finally:
            fixture.write_bytes(fixture_bytes)
            manifest.write_bytes(manifest_bytes)
        passed = next(uid for uid, outcome in expected.items() if outcome == 'PASS')
        score = target / 'evidence' / passed / '0001' / 'score.json'
        attempt = score.parent / 'attempt.json'
        score_bytes, attempt_bytes = score.read_bytes(), attempt.read_bytes()
        try:
            changed = store.read_json(score)
            changed['outcome'] = 'FAIL'
            rewrite(score, changed)
            reseal(target, score)
            try:
                invalid = release_validation.validate_section(h.campaign, module.SECTION)
            except policy.CheckError:
                pass
            else:
                self.assertFalse(invalid['verified'], invalid)
        finally:
            score.write_bytes(score_bytes)
            attempt.write_bytes(attempt_bytes)
            manifest.write_bytes(manifest_bytes)
        self.set_authorization(original)
        self.__class__.authorization = original

    def test_sealed_paths_and_pinned_gate(self):
        h = self.h
        sealed = store.read_json(self.witness_path)
        self.assertEqual(m3.decisions(Path(os.path.relpath(h.campaign))), sealed)
        self.assertEqual(m3.decisions(h.campaign), sealed)
        gate = coding.plan(h.profile)['gate']
        self.assertEqual(gate['witness_decision_sha256'], sealed['decision_sha256'])
        with patch.dict(os.environ, WELP_BASELINE_REPLAY_ROOT=str(policy.PROJECT_ROOT),
                        WELP_WORKSPACE_ROOT=str(h.work)):
            self.assertEqual(coding.plan(h.profile)['gate'], gate)

    def test_sealed_path_substitution_and_integrity(self):
        h = self.h
        section = store.section_path(h.campaign)
        summary = section / 'model-summary.json'
        original = store.read_json(summary)
        manifest = section / 'manifest.json'
        saved = manifest.read_bytes()
        raw = section / 'evidence/Q01/0001/conditions.json'
        data = raw.read_bytes()
        try:
            raw.write_bytes(data + b' ')
            with self.assertRaisesRegex(policy.CheckError, 'manifest.files'):
                coding.plan(h.profile)
        finally:
            raw.write_bytes(data)
        for defect in ('attempt', 'outside', 'metric', 'judgment'):
            with self.subTest(defect=defect):
                changed = copy.deepcopy(original)
                score = changed['effective_scores']['Q01']
                if defect == 'attempt':
                    score['path'] = changed['effective_scores']['Q03']['path']
                elif defect == 'outside':
                    changed['performance'][0]['evidence'] = str(h.work / 'conditions.json')
                elif defect == 'metric':
                    changed['performance'][0]['elapsed_seconds'] += 1
                else:
                    score['outcome'] = 'FAIL' if score['outcome'] == 'PASS' else 'PASS'
                try:
                    rewrite(summary, changed)
                    reseal(section, summary, attempt=False)
                    with self.assertRaisesRegex(policy.CheckError, 'cached scientific summary'):
                        coding.plan(h.profile)
                finally:
                    rewrite(summary, original)
                    manifest.write_bytes(saved)

    def test_replay_identity_mismatches(self):
        h = self.h
        config = store.read_json(store.section_path(h.campaign) / 'run.json')
        with self.assertRaisesRegex(policy.CheckError, 'manifest identity'):
            coding._core_advancement_gate(h.profile, 'coding', h.campaign,
                                          {'section_manifest_sha256': '0' * 64})
        with self.assertRaisesRegex(policy.CheckError, 'progression.profile'):
            m3.baseline_evidence(h.campaign, dict(h.profile, campaign_id='another'))
        for tree in ('source', 'fixtures'):
            broken = copy.deepcopy(config)
            broken['execution_provenance']['observed_inventory'][tree]['snapshot_sha256'] = '0' * 64
            with self.assertRaisesRegex(policy.CheckError, tree + ' inventory differs'):
                coding._core_source_evidence(h.campaign, broken, replay_root=policy.PROJECT_ROOT)

    def test_ordinary_coding(self):
        self.exercise(coding, {'advanced-module-01': 'PASS',
            'advanced-repair-supplied-01': 'PASS', 'advanced-repair-multi-01': 'FAIL'})

    def test_ordinary_reasoning(self):
        self.exercise(advanced_reasoning, {'advanced-constraints-01': 'PASS',
            'advanced-evidence-01': 'FAIL', 'advanced-revision-01': 'PASS'})

    def test_ordinary_long_context(self):
        self.exercise(long_context, {'advanced-lc-retrieval-01': 'PASS',
            'advanced-lc-synthesis-01': 'FAIL', 'advanced-lc-retention-01': 'PASS'})

    def test_ordinary_tool_use(self):
        self.exercise(advanced_tool_use, {'advanced-tool-selection-01': 'FAIL',
            'advanced-tool-permission-01': 'PASS', 'advanced-tool-recovery-01': 'PASS'})


class ScopedQualificationAdvanced(unittest.TestCase):
    def test_qualification_witness_is_offline_only_even_with_ordinary_grant(self):
        # A separate canonical campaign captures an actual scoped /4 Baseline,
        # not a relabelled ordinary run or a fabricated witness envelope.
        import test_core_v4_live
        h = test_core_v4_live.CoreV4RealOptIn(methodName='runTest')
        self.addCleanup(h.doCleanups)
        h.setUp()
        self.addCleanup(prepare_native_endpoint(h).close)
        provenance, record = h.provenance()
        rewrite(h.grant_path, h.grant_for(record))
        decision = finish_baseline(h)
        relative = Path(os.path.relpath(h.campaign))
        self.assertEqual(m3.decisions(relative), store.read_json(decision['evidence_path']))
        self.assertTrue(decision['decisions']['candidate_analysis']['coding']['witness'])
        saved = Path(decision['evidence_path'])
        for module in (coding, advanced_reasoning, long_context, advanced_tool_use):
            with self.subTest(section=module.SECTION):
                plan = module.plan(h.profile)
                self.assertEqual(plan['gate']['decision'], 'ADVANCE')
                self.assertIs(plan['gate']['offline_only'], True)
                # A destination grant, even bound to this exact plan, cannot
                # convert a qualification source into live authority.
                now = datetime.now(timezone.utc)
                inventory = runner.observed_inventory()
                ordinary = copy.deepcopy(record)
                ordinary['declared_utc'] = (now - timedelta(minutes=1)).isoformat()
                ordinary['core_authorization'] = {
                    'expires_utc': (now + timedelta(hours=1)).isoformat(),
                    'fixture_sha256': policy.PROSPECTIVE_CORE_FIXTURE_SHA256,
                    'implementation': {name: inventory[name]['snapshot_sha256']
                                       for name in ('source', 'fixtures')},
                    'sections': {module.SECTION: {
                        'profile_revision': policy.digest(h.profile),
                        'gate_sha256': policy.digest(plan['gate'])}}}
                rewrite(provenance, ordinary)
                before = dict(h.endpoint.counts)
                with self.assertRaises(policy.CheckError):
                    module.run(h.profile)
                self.assertEqual(h.endpoint.counts, before)
                self.assertFalse((h.campaign / 'sections' / module.SECTION / 'run.json').exists())
                rewrite(provenance, record)
        parked = saved.with_suffix('.withheld')
        saved.rename(parked)
        try:
            with self.assertRaises(policy.CheckError):
                coding.plan(h.profile)
        finally:
            parked.rename(saved)
