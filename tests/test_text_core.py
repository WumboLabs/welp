"""Text Core software controls using only canned loopback responses.

The meter serves deterministic metadata and generation; Coding submissions run
through WELP's real disposable sandbox. No model or accelerator is used.
"""
import hashlib
import copy
import json
import os
import shutil
import sys
import unittest
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import support
from test_core_opt_in import acceptance_for, cli, ordinary_authorization
from test_core_revision import profile_for, reseal, rewrite, sse, wire
from test_native_admission import MeterEndpoint, TEMPLATE, fake_tokenize_ids
from welp_next import (baseline, coding, m3, policy, preflight, publication,
                       release_validation, reporting, runner, scored, store)


FIXTURE_SHA = 'fb72d41d437857cff7f8c07d274623e8f8434094a1649ea7e4f252ecee5d6b6b'
PARENT_SHA = 'e1cfa829be0c8affbb299b0f19777fa34235a9c8e701d6f9b35475d8890d7c9b'
PRIOR = 'The original assistant answer is retained verbatim.'
LEAP = ('```python\ndef is_leap_year(year):\n'
        '    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)\n```')
REPAIR = ("```python\nDEFAULT_TIMEOUT = 30\nLOG_LEVEL = 'info'\n\n"
          'def resolve_timeout(timeout):\n'
          '    return DEFAULT_TIMEOUT if timeout is None else timeout\n```')
TOOL_KEYS = ('tools', 'tool_choice', 'parallel_tool_calls', 'functions', 'function_call')


def text_profile(work):
    profile = profile_for(work, policy.METHODOLOGY_TEXT)
    profile['runtime']['context_capacity'] = 16384
    profile['context'] = {'target': 16384}
    profile['coverage'] = {'requirement': 'full'}
    profile['capabilities'] = {
        'context_meter': True, 'sandbox': True, 'text_history': True,
        'streaming': True, 'qualification_source': 'SOFTWARE_TEST',
        'isolation_approval': str(Path(__file__).resolve()),
    }
    return profile


def attach_meter(profile):
    meter = MeterEndpoint(profile)
    configuration = meter.configuration
    meter.configuration = lambda: {**configuration(), **support.identity_echo(profile),
                                  'sampling': policy.sampling_settings(profile),
                                  'capabilities': {'text_history': True, 'streaming': True}}
    profile['runtime']['serve']['endpoint'] = meter.url('')
    return meter


def supported_text_endpoint(work):
    """Exercise the REAL_MODEL gates with synthetic native evidence and no model."""
    p = text_profile(work)
    campaign = work / 'research/model-evaluations' / p['model']['model_key'] / 'campaign-groups/text-adopted'
    p.update(campaign_id=campaign.name, campaign_root=str(campaign), evidence_kind='REAL_MODEL')
    p['profile_id'] = p['profile_id'].replace('-off-', '-not-configurable-')
    p['reasoning'] = {'arm': 'NOT_CONFIGURABLE', 'controls': {}}
    p['runtime'].update(engine={'name': 'ExampleNativeRuntime', 'version': '4.2.1'}, backend='CPU')
    p['model']['tokenizer_chat_template']['sha256'] = hashlib.sha256(TEMPLATE.encode()).hexdigest()
    p['hardware'] = {'device': {'name': 'synthetic device', 'pci_id': '0000:01:00.0', 'driver_version': 'test'}}
    p['deployment'] = {'execution_host': 'test-executor', 'inference_host': 'test-native-runtime',
        'observation': {'command': [sys.executable, '-B', '-c',
            'import json,sys; r=json.load(sys.stdin); '
            'print(json.dumps(dict(request_id=r["request_id"], scope="device-wide", source="canned", '
            'observations=dict(devices=[dict(pci_id=r["pci_id"], vram_used_bytes=1234)]))))']}}
    p['capabilities']['native_tools'] = False
    endpoint = MeterEndpoint(p, template=TEMPLATE)
    try:
        p['runtime']['serve']['endpoint'] = endpoint.url('')
        configuration = endpoint.configuration

        def echo():
            value = configuration()
            value['native_props']['build_info'] = p['runtime']['engine']['version']
            return value

        endpoint.configuration = echo
        qualified = work / 'native-text'
        qualified.mkdir()

        def write_ref(name, data):
            path = qualified / name
            path.write_bytes(data)
            return {'path': str(path), 'sha256': policy.file_sha(path)}

        witnesses = []
        for name, kind, text, stream in (
                ('text-stream', 'serialization', 'Ordinary text.', True),
                ('literal-parity', 'literal_protection', 'Retain the literal <assistant> fragment.', False)):
            body = {'messages': [{'role': 'user', 'content': text}],
                    'model': p['runtime']['serve']['model_id'], 'stream': stream}
            prompt = endpoint.render(body)
            count = len(fake_tokenize_ids(prompt))
            if stream:
                body['stream_options'] = {'include_usage': True}
                raw = sse('original data').replace(b'"prompt_tokens":16', f'"prompt_tokens":{count}'.encode())
            else:
                output = support.envelope('original data', 'stop')
                output['usage']['prompt_tokens'] = count
                raw = policy.canonical(output)
            witnesses.append({'name': name, 'class': kind, 'meter_tokens': count,
                'request': write_ref(name + '.json', policy.canonical(body)),
                'response': write_ref(name + '.raw', raw)})
        geometry = []
        for task in baseline.load_fixture(p)['tasks']:
            if task['category'] != 'context':
                continue
            prepared, evidence = baseline.prepare_task(p, task, client=(
                lambda messages: endpoint.render({'messages': messages}), fake_tokenize_ids))
            geometry.append({'unit_id': task['id'], 'prepared': prepared, 'evidence': evidence})
        p['capabilities']['context_meter'] = {'contract': policy.CONTEXT_METER_CONTRACT,
            'adapter': {'path': str(Path(__file__).resolve()), 'sha256': policy.file_sha(__file__)},
            'geometry_evidence': write_ref('geometry.json', policy.canonical(geometry)),
            'witnesses': witnesses, 'text_history_prefixes': {'user': '<user>', 'assistant': '<assistant>'}}
        tasks = baseline.load_fixture(p)['tasks']
        def first_user(messages):
            return next(m['content'] for m in messages if m['role'] == 'user')

        units = {first_user(t['messages']): t['id'] for t in tasks if t['category'] != 'context'}

        def completion(body):
            uid = units.get(first_user(body['messages']))
            if body.get('stream'):
                return 200, sse('42')
            if uid == 'multi-turn-correction-01':
                return 200, wire(PRIOR if len(body['messages']) == 1 else 'Corrected answer')
            text = {'coding-generation-01': LEAP, 'repository-timeout-01': REPAIR}.get(uid, '42')
            # A rubric-dependent task remains explicitly budget-limited;
            # a final answer would require an independent human adjudication.
            return 200, wire(text, finish='length' if uid in ('Q10', 'git-amend') else 'stop')

        endpoint.completion = completion
        return p, endpoint
    except BaseException:
        endpoint.close()
        raise


def authorize_text(profile):
    root = Path(profile['campaign_root'])
    now = datetime.now(timezone.utc)
    record_path = ordinary_authorization(profile)
    grant = store.read_json(record_path)
    resource = root / 'resource-admission.json'
    expiry = (now + timedelta(hours=1)).isoformat()
    revision = policy.digest(profile)
    resources = {'campaign_id': profile['campaign_id'], 'profile_revision': revision,
                 'execution_host': profile['deployment']['execution_host'],
                 'inference_host': profile['deployment']['inference_host'],
                 'device': profile['hardware']['device'], 'admitted_utc': (now - timedelta(minutes=1)).isoformat(),
                 'expires_utc': expiry, **{'free_' + k: 4096 for k in ('evidence_bytes','host_bytes','device_bytes')}}
    resource.parent.mkdir(parents=True, exist_ok=True)
    rewrite(resource, resources)
    inventory = runner.observed_inventory()
    grant.update(declared_utc=now.isoformat(), core_authorization={
        'text_contract': policy.TEXT_EXECUTION_CONTRACT, 'methodology': policy.METHODOLOGY_TEXT,
        'fixture_sha256': FIXTURE_SHA, 'expires_utc': expiry,
        'sections': {'baseline': {'profile_revision': revision}},
        'implementation': {key: inventory[key]['snapshot_sha256'] for key in ('source', 'fixtures')},
        'dispatch_inventory_sha256': policy.digest(runner.text_dispatch_inventory(profile)),
        'resource_receipt_sha256': policy.file_sha(resource),
        'limits': {'admission_metadata_requests': policy.text_admission_metadata_count(profile),
                   'admission_deadline_seconds': 500, 'max_owned_seconds': 3600,
                   'generation_dispatches': 66, 'response_samples': 65, 'extra_dispatches': 0,
                   'pre_send_recoveries': 1,
                   **{'minimum_free_' + k: 1024 for k in ('evidence_bytes','host_bytes','device_bytes')}}})
    rewrite(record_path, grant)
    return grant


class TextFixtureAndAdmission(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir('text-core-admission')
        self.addCleanup(shutil.rmtree, self.work)
        self.profile = text_profile(self.work)
        self.meter = attach_meter(self.profile)
        self.addCleanup(self.meter.close)

    def test_exact_pinned_design_and_parent_projection(self):
        fixture = baseline.load_fixture(self.profile)
        parent_profile = copy.deepcopy(self.profile)
        parent_profile['framework']['methodology'] = policy.METHODOLOGY_M4
        parent = baseline.load_fixture(parent_profile)
        self.assertEqual(policy.METHODOLOGY_TEXT, 'model-baseline-text/1')
        self.assertEqual(policy.TEXT_CORE_FIXTURE_SHA256, FIXTURE_SHA)
        self.assertEqual(policy.digest(fixture), FIXTURE_SHA)
        self.assertEqual(policy.digest(parent), PARENT_SHA)
        self.assertEqual(fixture['tasks'], [t for t in parent['tasks']
                                            if t['id'] != 'tool-recovery-01'])
        self.assertEqual(fixture['totals'], {'tasks': 60, 'measurements': 65})
        self.assertEqual(len({t['id'] for t in fixture['tasks']}), 60)
        path = support.write_profile(self.work, self.profile)
        code, plan = cli('plan', '--profile', path)
        self.assertEqual(code, 0, plan)
        self.assertEqual(plan['fixture_sha256'], FIXTURE_SHA)
        self.assertEqual(plan['inventory_ids'], [t['id'] for t in fixture['tasks']])
        default = copy.deepcopy(self.profile)
        del default['framework']['methodology']
        code, plan = cli('plan', '--profile', support.write_profile(
            self.work, default, name='default.json'))
        self.assertEqual(code, 0, plan)
        self.assertEqual(plan['framework']['methodology'], policy.METHODOLOGY_M4)

    def test_precommitment_refuses_missing_dependencies_without_generation(self):
        variants = {}
        for cap in ('context_meter', 'sandbox', 'text_history', 'streaming'):
            changed = copy.deepcopy(self.profile)
            changed['capabilities'].pop(cap)
            variants[cap] = changed
        changed = copy.deepcopy(self.profile)
        changed['runtime']['context_capacity'] = 8192
        variants['context reserve'] = changed
        changed = copy.deepcopy(self.profile)
        changed['framework']['methodology'] = policy.METHODOLOGY_M4
        variants['equivalent no-tool /4'] = changed
        for name, profile in variants.items():
            with self.subTest(name=name):
                before = self.meter.counts.get('chat/completions', 0)
                profile['campaign_root'] = str(self.work / ('blocked-' + name.replace(' ', '-').replace('/', '-')))
                profile['campaign_id'] = Path(profile['campaign_root']).name
                path = support.write_profile(self.work, profile, name='blocked.json')
                code, result = cli('run', '--section', 'baseline', '--profile', path)
                self.assertNotEqual(code, 0, result)
                self.assertEqual(self.meter.counts.get('chat/completions', 0), before)
                self.assertFalse((store.section_path(profile['campaign_root']) / 'run.json').exists())

    def test_failed_sandbox_probe_blocks_before_endpoint(self):
        with patch('welp_next.sandbox.probe', side_effect=OSError('synthetic sandbox launch failure')):
            with self.assertRaisesRegex(policy.CheckError, 'sandbox.probe'):
                runner.run(self.profile)
        self.assertEqual(self.meter.counts.get('chat/completions', 0), 0)
        self.assertFalse(self.meter.route_log)
        section = store.section_path(self.profile['campaign_root'])
        self.assertFalse((section / 'evidence').exists())
        self.assertEqual(runner.status(self.profile['campaign_root'])['state'], 'BLOCKED')

    def test_missing_or_false_echo_capability_blocks_generation(self):
        configuration = self.meter.configuration
        for value in (None, {'text_history': False, 'streaming': True},
                      {'text_history': True, 'streaming': False}):
            with self.subTest(capabilities=value):
                def echo():
                    observed = configuration()
                    if value is None:
                        observed.pop('capabilities')
                    else:
                        observed['capabilities'] = value
                    return observed
                self.meter.configuration = echo
                with self.assertRaises(policy.CheckError):
                    preflight.online(self.profile, core_baseline=True)
                self.assertEqual(self.meter.counts.get('chat/completions', 0), 0)

    def test_tool_request_controls_rejected_even_when_inert(self):
        task = baseline.load_fixture(self.profile)['tasks'][0]
        values = {'tools': [], 'tool_choice': 'none', 'parallel_tool_calls': False,
                  'functions': [], 'function_call': 'none'}
        for key, value in values.items():
            with self.subTest(key=key):
                changed = copy.deepcopy(self.profile)
                changed['reasoning']['controls'][key] = value
                with self.assertRaises(policy.CheckError):
                    policy.validate_profile(changed, core_baseline=True)
                with self.assertRaises(policy.CheckError):
                    runner.request_body(changed, task)
                self.assertEqual(self.meter.counts.get('chat/completions', 0), 0)

    def test_real_model_denied_even_with_ordinary_core_authorization(self):
        real = copy.deepcopy(self.profile)
        real['evidence_kind'] = 'REAL_MODEL'
        provenance_path = ordinary_authorization(real)
        now = datetime.now(timezone.utc)
        observed = runner.observed_inventory()
        grant = {'activation': policy.CORE_BASELINE_ACTIVATION,
                 'campaign': real['campaign_id'], 'framework': policy.FRAMEWORK_M2,
                 'methodology': policy.METHODOLOGY_M4,
                 'fixture_sha256': policy.PROSPECTIVE_CORE_FIXTURE_SHA256,
                 'profile_id': real['profile_id'], 'profile_revision': policy.digest(real),
                 'sections': ['baseline'], 'operator': 'synthetic test operator',
                 'authorized_utc': (now - timedelta(hours=1)).isoformat(),
                 'expires_utc': (now + timedelta(hours=1)).isoformat(),
                 'implementation': {name: observed[name]['snapshot_sha256']
                                    for name in ('source', 'fixtures')},
                 'campaign_record_sha256': policy.digest(store.read_json(provenance_path))}
        rewrite(Path(real['campaign_root']) / policy.CORE_BASELINE_ACTIVATION_FILENAME, grant)
        with patch.object(preflight, 'open_request', side_effect=AssertionError('unexpected contact')):
            with self.assertRaisesRegex(policy.CheckError, 'capabilities.context_meter'):
                runner.run(real)
        self.assertEqual(self.meter.counts.get('chat/completions', 0), 0)


class TextCoreEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = support.make_workdir('text-core-e2e')
        cls.addClassCleanup(shutil.rmtree, cls.work)
        cls.profile = text_profile(cls.work)
        cls.campaign = Path(cls.profile['campaign_root'])
        cls.section = store.section_path(cls.campaign)
        cls.fixture = baseline.load_fixture(cls.profile)
        cls.tasks = {t['id']: t for t in cls.fixture['tasks']}
        cls.meter = attach_meter(cls.profile)
        cls.addClassCleanup(cls.meter.close)
        cls.requests = []
        cls.responses = []
        first_messages = {policy.canonical(t['messages'][0]): uid
                          for uid, t in cls.tasks.items() if t['category'] != 'context'}

        def completion(body):
            messages = body['messages']
            uid = first_messages.get(policy.canonical(messages[0]), 'context')
            cls.requests.append((uid, copy.deepcopy(body)))
            if body.get('stream'):
                raw = sse('42')
            elif uid == 'multi-turn-correction-01':
                raw = wire(PRIOR if len(messages) == 1 else 'Revised answer')
            else:
                answer = {'coding-generation-01': LEAP, 'repository-timeout-01': REPAIR}.get(uid, '42')
                raw = wire(answer)
            cls.responses.append(raw)
            return 200, raw

        cls.meter.completion = completion
        cls.profile_path = support.write_profile(cls.work, cls.profile)
        code, plan = cli('plan', '--profile', cls.profile_path)
        if code:
            raise AssertionError(plan)
        cls.plan = plan
        generation_intent = store.generation_intent

        def interrupt_after_intent(path, *args, **kwargs):
            generation_intent(path, *args, **kwargs)
            if path.parent.name == 'Q02':
                raise KeyboardInterrupt

        with patch.object(store, 'generation_intent', side_effect=interrupt_after_intent):
            code, result = cli('run', '--section', 'baseline', '--profile', cls.profile_path)
        if code != 130 or result['state'] != 'INTERRUPTED':
            raise AssertionError(result)
        cls.saved = (cls.section / 'evidence/Q01/0001/attempt.json').read_bytes()
        cls.abandoned = cls.section / 'evidence/Q02/0001/generation-0001-intent.json'
        cls.saved_intent = cls.abandoned.read_bytes()
        if (cls.abandoned.parent / 'response.raw').exists():
            raise AssertionError('interrupted intent was unexpectedly sent')
        code, status = cli('status', '--campaign', cls.campaign)
        if code or status['state'] != 'INTERRUPTED':
            raise AssertionError(status)
        other = copy.deepcopy(cls.profile)
        other['framework']['methodology'] = policy.METHODOLOGY_M4
        before = len(cls.requests)
        try:
            runner.run(other)
        except policy.CheckError:
            pass
        else:
            raise AssertionError('cross-method resume was admitted')
        if len(cls.requests) != before:
            raise AssertionError('cross-method resume dispatched')
        code, result = cli('resume', '--campaign', cls.campaign)
        if code or result['state'] != 'COMPLETED':
            raise AssertionError(result)
        code, status = cli('status', '--campaign', cls.campaign)
        if code or status['state'] != 'COMPLETED':
            raise AssertionError(status)
        cls.meter.close()
        code, report = cli('report', '--section', 'baseline', '--campaign', cls.campaign)
        if code:
            raise AssertionError(report)
        reporting.report_campaign(cls.campaign)
        code, validated = cli('validate', '--campaign', cls.campaign)
        if code or not validated['all_finalized_sections_verified']:
            raise AssertionError(validated)

    def test_full_accounting_conversation_and_receipts(self):
        self.assertEqual(self.plan['inventory_ids'], list(self.tasks))
        self.assertEqual(len(self.requests), 66)
        self.assertEqual((self.section / 'evidence/Q01/0001/attempt.json').read_bytes(), self.saved)
        self.assertEqual(self.abandoned.read_bytes(), self.saved_intent)
        self.assertFalse((self.abandoned.parent / 'response.raw').exists())
        config, rows = store.inventory(self.section)
        self.assertEqual(config['methodology'], policy.METHODOLOGY_TEXT)
        self.assertEqual(config['fixture_sha256'], FIXTURE_SHA)
        self.assertEqual(config['profile_revision'], policy.digest(self.profile))
        self.assertEqual(set(rows), set(self.tasks))
        self.assertEqual([r['finalized'] for r in rows['Q02']], [False, True])
        self.assertTrue(all(len(attempts) == 1 for uid, attempts in rows.items() if uid != 'Q02'))
        self.assertNotIn('tool-recovery-01', rows)
        receipts = list((self.section / 'prepreparation' / policy.digest(self.profile)).glob('*.json'))
        context_ids = {t['id'] for t in self.fixture['tasks'] if t['category'] == 'context'}
        self.assertEqual(len(receipts), 8)
        self.assertEqual({store.read_json(p)['unit_id'] for p in receipts}, context_ids)
        for path in receipts:
            receipt = store.read_json(path)
            attempt = self.section / 'evidence' / receipt['unit_id'] / '0001'
            prepared = store.read_json(attempt / 'preparation.json')
            self.assertEqual(prepared['prepared_task'], receipt['prepared_task'])
            self.assertEqual(prepared['construction_evidence'], receipt['construction_evidence'])
            baseline.validate_preparation(self.profile, self.tasks[receipt['unit_id']],
                                          prepared['prepared_task'], prepared['construction_evidence'])
        first_generation = self.meter.route_log.index('chat/completions')
        self.assertIn('tokenize', self.meter.route_log[:first_generation])
        self.assertNotIn('tokenize', self.meter.route_log[first_generation:])
        sandbox_records = {}
        for uid in ('coding-generation-01', 'repository-timeout-01'):
            attempt = self.section / 'evidence' / uid / '0001'
            record = store.read_json(attempt / 'sandbox-execution.json')['record']
            self.assertTrue(record['available'], record)
            self.assertTrue(record['executed'], record)
            self.assertEqual(record['exit_code'], 0, record)
            sandbox_records[uid] = {key: record[key] for key in ('available', 'executed', 'exit_code')}
            self.assertEqual(store.read_json(attempt / 'score.json')['outcome'], 'PASS')
        conversation = [body for uid, body in self.requests if uid == 'multi-turn-correction-01']
        self.assertEqual(len(conversation), 2)
        self.assertEqual([m['role'] for m in conversation[1]['messages']], ['user', 'assistant', 'user'])
        self.assertEqual(conversation[1]['messages'][1]['content'], PRIOR)
        for uid, body in self.requests:
            self.assertTrue(set(body).isdisjoint(TOOL_KEYS), (uid, body.keys()))
            self.assertTrue(all(m['role'] in ('system', 'user', 'assistant') for m in body['messages']))
        retained = []
        scored_samples = 0
        for uid in self.tasks:
            attempt = Path(rows[uid][-1]['path'])
            phase = 'repeat' if self.tasks[uid].get('repetitions', 1) > 1 else 'turn'
            exchanges = runner.attempt_exchanges(attempt, phase)
            retained.extend(exchange['raw'] for exchange in exchanges)
            scored_samples += len(exchanges) - (uid == 'multi-turn-correction-01')
            intents = sorted(attempt.glob('generation-*-intent.json'))
            self.assertEqual(len(intents), len(exchanges), uid)
            for intent, exchange in zip(intents, exchanges):
                self.assertEqual(store.read_json(intent)['request'], exchange['request'])
                self.assertEqual(store.read_json(intent)['accounting'], policy.ATTEMPT_ACCOUNTING)
        self.assertEqual(scored_samples, 65)
        self.assertEqual(Counter(retained), Counter(self.responses))
        measurements = {}
        for uid in ('perf-short', 'perf-substantial'):
            attempt = self.section / 'evidence' / uid / '0001'
            exchanges = runner.attempt_exchanges(attempt, 'repeat')
            measurements[uid] = []
            self.assertEqual(len(exchanges), 3)
            for exchange in exchanges:
                self.assertTrue(exchange['request']['stream'])
                self.assertEqual(exchange['raw'], sse('42'))
                timings = exchange['conditions']['timings']
                self.assertEqual(timings['usage_source'], 'sse_usage_frame')
                self.assertIsInstance(timings['ttft_seconds'], (int, float))
                self.assertEqual(timings['native_timings']['prompt_per_second'], 300)
                self.assertEqual(timings['native_timings']['predicted_per_second'], 75)
                self.assertEqual(timings['usage']['prompt_tokens'], 16)
                self.assertEqual(timings['usage']['completion_tokens'], 7)
                measurements[uid].append({key: timings[key] for key in (
                    'ttft_seconds', 'first_byte_seconds', 'latency_seconds',
                    'usage', 'usage_source', 'tokens_per_second', 'cache_state')})
        if os.environ.get('WELP_TEXT_CORE_ACCOUNTING') == '1':
            conditions = store.read_json(self.section / 'evidence/Q01/0001/conditions.json')
            checks = conditions['preflight']['checks']
            probe = next(c for c in checks if c['name'] == 'sandbox.probe')
            model = store.read_json(self.section / 'model-summary.json')
            print('TEXT_CORE_ACCOUNTING=' + json.dumps({
                'evidence_kind': self.profile['evidence_kind'],
                'methodology': config['methodology'], 'fixture_sha256': config['fixture_sha256'],
                'profile_revision': config['profile_revision'], 'fixture_ids': list(self.tasks),
                'scored_samples': scored_samples, 'dispatches': len(self.requests),
                'raw_responses': len(retained), 'context_ids': sorted(context_ids),
                'method_counts': dict(Counter(score['outcome'] for score in model['effective_scores'].values())),
                'committed_attempts': len(rows),
                'abandoned_intents': len(list(self.abandoned.parent.glob('generation-*-intent.json'))),
                'sandbox_probe_status': probe['status'], 'coding': sandbox_records,
                'streaming_measurements': measurements,
            }, sort_keys=True), flush=True)

    def test_offline_replay_and_denied_downstream_uses(self):
        with patch.object(preflight, 'open_request', side_effect=AssertionError('offline replay contacted endpoint')):
            receipt = release_validation.validate_section(self.campaign, 'baseline')
            self.assertTrue(receipt['verified'])
            self.assertEqual(receipt['methodology'], policy.METHODOLOGY_TEXT)
            config, model = reporting.finalized_model_evidence(self.section)
            for uid, task in self.tasks.items():
                replayed, fatal = runner.replay_attempt(self.profile, task,
                    self.section / 'evidence' / uid / ('0002' if uid == 'Q02' else '0001'))
                self.assertFalse(fatal, uid)
                self.assertEqual(replayed['outcome'], model['effective_scores'][uid]['outcome'], uid)
        support.verify_manifest_integrity(self, self.section)
        self.assertEqual(config['profile'], self.profile)
        with self.assertRaises(policy.CheckError):
            m3.baseline_evidence(self.campaign)
        with self.assertRaises(policy.CheckError):
            m3.decisions(self.campaign, for_advanced=True)
        for gate, args in ((coding._advancement_gate, (self.profile,)),
                           (scored._baseline, (self.profile,)),
                           (m3._progression, (self.campaign, self.profile, 'agentic'))):
            with self.subTest(gate=gate.__name__), self.assertRaises(policy.CheckError):
                gate(*args)
        release = release_validation.release_readiness([self.campaign])
        self.assertEqual(release['distinct_evaluations_with_baseline_and_gate'], 0)
        self.assertFalse(release['requirement_three_diverse_real_model_evaluations']['met'])
        with self.assertRaisesRegex(policy.CheckError, 'Text Core export is not authorized'):
            publication.export_campaign(self.campaign)
        source = self.work / 'synthetic-review.json'
        source.write_text('Synthetic acceptance for the software test only.')
        receipt = acceptance_for(self.campaign, {
            'baseline': policy.file_sha(self.section / 'manifest.json')}, source)
        rewrite(source, {k: v for k, v in receipt.items()
                         if k not in ('schema', 'reviewed_at', 'review_source_sha256')})
        receipt['review_source_sha256'] = policy.file_sha(source)
        with self.assertRaisesRegex(policy.CheckError, 'Text Core export is not authorized'):
            publication.export_campaign(self.campaign, acceptance=receipt, review_source=source)
        with self.assertRaisesRegex(policy.CheckError, 'Text Core is not eligible for scientific acceptance'):
            publication._accepted_export({'campaign': self.campaign.name, 'profile_conditions': [self.profile]},
                                         receipt, source)
        with self.assertRaisesRegex(policy.CheckError, 'Text Core cannot supply canonical release'):
            release_validation._qualified_run(
                self.section, {'manifest_sha256': policy.file_sha(self.section / 'manifest.json')})

    def test_resealed_substitutions_and_extra_evidence_fail_closed(self):
        config = store.read_json(self.section / 'run.json')
        fixture = store.read_json(self.section / 'fixture.json')
        for key, value in (('methodology', policy.METHODOLOGY_M4),
                           ('fixture_sha256', '0' * 64), ('profile_revision', '0' * 64)):
            changed = copy.deepcopy(config)
            changed[key] = value
            with self.subTest(key=key), self.assertRaises(policy.CheckError):
                runner.validate_core_run(changed, fixture)
        preparation = self.section / 'evidence/Q01/0001/preparation.json'
        intent = self.section / 'evidence/Q01/0001/generation-0001-intent.json'
        for path, change in ((preparation, lambda v: v['prepared_task']['messages'][0].update(content='tampered')),
                             (intent, lambda v: v['request'].update(max_tokens=1))):
            files = (path, path.parent / 'attempt.json', self.section / 'manifest.json')
            originals = [p.read_bytes() for p in files]
            try:
                value = store.read_json(path)
                change(value)
                if path == preparation:
                    value['prepared_sha256'] = policy.digest(value['prepared_task'])
                rewrite(path, value)
                reseal(self.section, path)
                with self.subTest(path=path.name), self.assertRaises(policy.CheckError):
                    release_validation.validate_section(self.campaign, 'baseline')
            finally:
                for p, data in zip(files, originals):
                    p.write_bytes(data)
        extra = self.section / 'evidence' / 'tool-recovery-01' / '0001'
        manifest = self.section / 'manifest.json'
        original = manifest.read_bytes()
        intent_bytes = self.abandoned.read_bytes()
        try:
            changed = store.read_json(self.abandoned)
            changed['request']['tool_choice'] = 'none'
            rewrite(self.abandoned, changed)
            reseal(self.section, self.abandoned, attempt=False)
            with self.assertRaisesRegex(policy.CheckError, 'changed Text SOFTWARE_TEST dispatch intent'):
                release_validation.validate_section(self.campaign, 'baseline')
        finally:
            self.abandoned.write_bytes(intent_bytes)
            manifest.write_bytes(original)
        try:
            shutil.copytree(self.section / 'evidence' / 'Q01' / '0001', extra)
            value = store.read_json(manifest)
            value['files'] = {str(p.relative_to(self.section)): policy.file_sha(p)
                              for p in self.section.rglob('*') if p.is_file() and p != manifest}
            rewrite(manifest, value)
            with self.assertRaises(policy.CheckError):
                release_validation.validate_section(self.campaign, 'baseline')
        finally:
            shutil.rmtree(extra.parent)
            manifest.write_bytes(original)


class SupportedTextAuthorization(unittest.TestCase):
    def test_resource_grant_recovery_and_full_shared_path(self):
        work = support.make_workdir('text-adopted')
        self.addCleanup(shutil.rmtree, work)
        profile, endpoint = supported_text_endpoint(work)
        self.addCleanup(endpoint.close)
        campaign = Path(profile['campaign_root'])
        section = store.section_path(campaign)
        grant = authorize_text(profile)
        active = campaign / policy.EXECUTION_PROVENANCE_FILENAME
        resource = campaign / 'resource-admission.json'
        checked_resource = resource.read_bytes()

        def invalid_scope(**overrides):
            return {**grant, 'core_authorization': {**grant['core_authorization'], **overrides}}

        denied = [
            invalid_scope(text_contract=None),
            invalid_scope(expires_utc=runner.now()),
            invalid_scope(revoked_utc=runner.now()),
            invalid_scope(methodology=policy.METHODOLOGY_M4),
            invalid_scope(sections={'baseline': {'profile_revision': '0'*64}}),
            invalid_scope(dispatch_inventory_sha256='0'*64),
        ]
        with patch.object(preflight, 'WORKSPACE_ROOT', work):
            plan = runner.plan(profile)
            self.assertEqual(plan['unit_ids'], [t['id'] for t in baseline.load_fixture(profile)['tasks']])
            self.assertEqual(plan['dispatch_inventory_sha256'],
                             grant['core_authorization']['dispatch_inventory_sha256'])
            for value in [None, *denied]:
                if value is None:
                    active.unlink()
                else:
                    rewrite(active, value)
                with self.assertRaisesRegex(policy.CheckError, 'authorization'):
                    runner.run(profile)
            rewrite(active, grant)
            foreign = copy.deepcopy(profile)
            foreign['runtime']['backend'] = 'DifferentBackend'
            with self.assertRaisesRegex(policy.CheckError, 'authorization'):
                runner.run(foreign)
            bad_receipt = store.read_json(resource)
            bad_receipt['free_device_bytes'] = 100
            rewrite(resource, bad_receipt)
            rewrite(active, invalid_scope(resource_receipt_sha256=policy.file_sha(resource)))
            with self.assertRaisesRegex(policy.CheckError, 'insufficient resource admission'):
                runner.run(profile)
            self.assertFalse(endpoint.route_log)
            resource.write_bytes(checked_resource)
            rewrite(active, grant)
            original = store.generation_intent

            def before_dispatch(path, *args, **kwargs):
                original(path, *args, **kwargs)
                if path.parent.name == 'Q02':
                    raise KeyboardInterrupt

            with patch.object(store, 'generation_intent', side_effect=before_dispatch):
                self.assertEqual(runner.run(profile)['interruption'], 'SIGINT')
            self.assertEqual(endpoint.counts['chat/completions'], 1)
            self.assertEqual(sum(endpoint.counts.values()), 39)  # 38 metadata and one completion
            for altered in (invalid_scope(revoked_utc=runner.now()), invalid_scope(expires_utc=runner.now()),
                            grant | {'reason': 'not the original grant'}):
                rewrite(active, altered)
                with self.assertRaisesRegex(policy.CheckError, 'authorization|changed resume authority'):
                    runner.run(profile)
            rewrite(active, grant)
            self.assertEqual(runner.run(profile)['state'], 'COMPLETED')
            self.assertEqual(endpoint.counts['chat/completions'], 66)
            self.assertEqual(sum(endpoint.counts.values()) - 66, 38)
        self.assertEqual(len(list(section.glob('evidence/*/*/generation-*-dispatch.json'))), 66)
        self.assertEqual(len(list(section.glob('evidence/*/*/generation-*-intent.json'))), 67)
        self.assertFalse((section / 'evidence/Q02/0001/generation-0001-dispatch.json').exists())
        endpoint.close()
        active.unlink()
        with patch.object(preflight, 'open_request', side_effect=AssertionError('offline network access')):
            reporting.report_section(campaign)
            report = release_validation.validate_section(campaign, 'baseline')
            reporting.report_campaign(campaign)
            draft = publication.export_campaign(campaign)
            scope = draft['welp_sections'][0]
            unscorable = [row['unit_id'] for row in scope['units'] if row['reason'] == 'UNSCORABLE_ANSWER']
            source = work / 'synthetic-owner-review.md'
            source.write_text('Synthetic review: budget-limited and unscorable outcomes are not failures.\n' +
                              ''.join(f'{uid}: NOT_EVALUABLE / UNSCORABLE_ANSWER\n' for uid in unscorable))
            receipt = acceptance_for(campaign, {'baseline': scope['manifest_sha256']}, source)
            receipt['basis'] = 'Synthetic review acknowledges budget limits and any unscorable outcomes.'
            accepted = publication.export_campaign(campaign, acceptance=receipt, review_source=source)
            self.assertEqual(accepted['disposition'], 'WEBSITE_READY')
            self.assertEqual(accepted['welp_sections'][0]['methodology'], policy.METHODOLOGY_TEXT)
            self.assertEqual(draft['disposition'], 'NOT_FOR_PUBLICATION')
            self.assertEqual(store.read_json(campaign / 'summaries/website-publication.json')['disposition'],
                             'NOT_FOR_PUBLICATION')
        self.assertEqual(report['units_replayed'], 60)
        self.assertTrue(policy.is_supported_text_run(store.read_json(section / 'run.json')))

    def test_misrendered_native_history_cannot_dispatch(self):
        work = support.make_workdir('text-history')
        self.addCleanup(shutil.rmtree, work)
        profile, endpoint = supported_text_endpoint(work)
        self.addCleanup(endpoint.close)
        authorize_text(profile)
        render = endpoint.render
        endpoint.render = lambda body: render(body).replace('<assistant>', '<user>') \
            if any(message['role'] == 'assistant' for message in body['messages']) else render(body)
        with patch.object(preflight, 'WORKSPACE_ROOT', work):
            with self.assertRaisesRegex(policy.CheckError, 'serve.protocol') as caught:
                runner.run(profile)
        checks = caught.exception.evidence['checks']
        self.assertIn('serve.text.native_history',
                      next(check for check in checks if check['name'] == 'serve.protocol')['detail']['defects'])
        self.assertNotIn('chat/completions', endpoint.counts)


class TextTransport(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir('text-transport')
        self.addCleanup(shutil.rmtree, self.work)
        self.profile = text_profile(self.work)
        self.meter = attach_meter(self.profile)
        self.addCleanup(self.meter.close)
        self.tasks = {t['id']: t for t in baseline.load_fixture(self.profile)['tasks']}

    def run_attempt(self, uid, raw):
        task = self.tasks[uid]
        section = store.section_path(self.profile['campaign_root'])
        path = store.new_attempt(section, uid, preparing=True)
        admission = preflight.online(self.profile, core_baseline=True)
        self.meter.completion = lambda body: (200, raw)
        with patch.object(runner, '_run_tool', side_effect=AssertionError('tool executed')):
            runner.execute(self.profile, task, path, policy.digest(self.profile), admission)
        replayed, fatal = runner.replay_attempt(self.profile, task, path)
        self.assertFalse(fatal)
        self.assertEqual(replayed['outcome'], store.read_json(path / 'score.json')['outcome'])
        return path, store.read_json(path / 'score.json')

    def test_native_envelopes_and_misdelivered_stream_are_invalid(self):
        native = [
            {'role': 'assistant', 'content': '42', 'tool_calls': [
                {'id': 'c1', 'type': 'function', 'function': {'name': 'read_file', 'arguments': '{}'}}]},
            {'role': 'assistant', 'content': '42', 'function_call': {'name': 'read_file', 'arguments': '{}'}},
            {'role': 'tool', 'tool_call_id': 'c1', 'content': '42'},
            {'role': 'function', 'name': 'read_file', 'content': '42'},
        ]
        for index, message in enumerate(native):
            with self.subTest(message=message):
                self.profile['campaign_root'] = str(self.work / f'bad-{index}')
                self.profile['campaign_id'] = f'bad-{index}'
                response = support.envelope('42', 'stop')
                response['choices'][0]['message'] = message
                raw = policy.canonical(response)
                before = self.meter.counts.get('chat/completions', 0)
                path, score = self.run_attempt('multi-turn-correction-01', raw)
                self.assertEqual(score['execution'], 'INVALID')
                self.assertEqual((path / 'response.raw').read_bytes(), raw)
                self.assertEqual(self.meter.counts.get('chat/completions', 0) - before, 1)
        self.profile['campaign_root'] = str(self.work / 'missing-history')
        self.profile['campaign_id'] = 'missing-history'
        missing = support.envelope('ignored', 'stop')
        missing['choices'][0]['message']['content'] = None
        before = self.meter.counts.get('chat/completions', 0)
        _, score = self.run_attempt('multi-turn-correction-01', policy.canonical(missing))
        self.assertEqual(score['execution'], 'INVALID')
        self.assertEqual(self.meter.counts.get('chat/completions', 0) - before, 1)
        tool_delta = (b'data: ' + policy.canonical({'choices': [{'delta': {
            'tool_calls': [{'index': 0, 'id': 'c1', 'type': 'function',
                            'function': {'name': 'read_file', 'arguments': '{}'}}]}}]})
            + b'\n\ndata: [DONE]\n\n')
        for index, raw in enumerate((wire('42'), sse('42').replace(b'data: [DONE]\n\n', b''),
                                     tool_delta)):
            with self.subTest(stream=index):
                self.profile['campaign_root'] = str(self.work / f'bad-stream-{index}')
                self.profile['campaign_id'] = f'bad-stream-{index}'
                before = self.meter.counts.get('chat/completions', 0)
                path, score = self.run_attempt('perf-short', raw)
                self.assertEqual(score['execution'], 'INVALID')
                self.assertEqual((path / 'response.raw').read_bytes(), raw)
                self.assertEqual(self.meter.counts.get('chat/completions', 0) - before, 1)

    def test_json_text_proxy_is_not_native_execution(self):
        raw = wire('{"action":"read_file","path":"README.md"}')
        path, score = self.run_attempt('tool-selection-01', raw)
        self.assertEqual(score['execution'], 'VALID')
        self.assertEqual((path / 'response.raw').read_bytes(), raw)
        self.assertFalse((path / 'tool-events.json').exists())

    def test_budget_and_missing_answer_do_not_become_technical_failures(self):
        for name, raw, reason in (
                ('budget', wire('unfinished', finish='length'), 'BUDGET_LIMITED'),
                ('empty', wire(''), 'UNSCORABLE_ANSWER')):
            with self.subTest(name=name):
                self.profile['campaign_root'] = str(self.work / name)
                self.profile['campaign_id'] = name
                _, score = self.run_attempt('Q01', raw)
                self.assertEqual((score['execution'], score['reason']), ('VALID', reason))


if __name__ == '__main__':
    unittest.main()
