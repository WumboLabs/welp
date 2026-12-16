import copy
from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import patch

from welp_next import advanced_tool_use, diagnostic, native_fit_qualification as qualification
from welp_next import policy, runner, store

import support
from test_advanced_tool_use import SyntheticToolMeter, echo_provider, make_profile, payload_seq


class NativeFitQualification(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir('native-fit-qualification')
        self.addCleanup(support.shutil.rmtree, self.work)
        self.root = self.work / 'technical'
        self.original = make_profile(self.work, self.work / 'original')
        self.original['runtime']['context_capacity'] = 16384
        self.original['budgets']['max_tokens'] = 4096
        self.original['reasoning']['controls'] = {'chat_template_kwargs': {'enable_thinking': False}}
        self.profile = {**self.original, 'campaign_root': str(self.root), 'campaign_id': self.root.name,
                        'framework': {'version': policy.FRAMEWORK_M2, 'methodology': qualification.VERSION}}
        user = {'role': 'user', 'content': 'Read the color of the toy block.'}
        assistant = {'role': 'assistant', 'tool_calls': [
            {'id': 'sample', 'type': 'function', 'function': {'name': 'color', 'arguments': '{}'}}]}
        tool = {'role': 'tool', 'content': 'blue', 'tool_call_id': 'sample'}
        base = {'messages': [user], 'tools': [{'type': 'function', 'function': {'name': 'color',
                'description': 'Read a toy block color', 'parameters': {'type': 'object', 'properties': {}}}}],
                'tool_choice': 'auto'}
        self.inventory = {'initial': {'request': base, 'prompt_tokens': 32},
                          'continuation': {'request': {**base, 'messages': [user, assistant, tool]}, 'prompt_tokens': 48},
                          'exact': {'request': {**base, 'messages': [{'role': 'user', 'content': 'Exact'}]},
                                    'prompt_tokens': 12288},
                          'overflow': {'request': {**base, 'messages': [{'role': 'user', 'content': 'Overflow'}]},
                                       'prompt_tokens': 12289}}
        self.bodies = {}
        self.metadata_failure = None
        self.override_counts = {}

    def start(self, *, mismatch=False, missing_usage=False):
        tasks = {k: {'id': k, **self.inventory[k]['request']} for k in ('initial', 'exact', 'overflow')}
        payloads = {}
        def response(count):
            result = support.envelope('blue', 'stop')
            if missing_usage:
                result['usage'].pop('prompt_tokens')
            else:
                result['usage']['prompt_tokens'] = count + (1 if mismatch else 0)
            return result
        payloads['initial'] = payload_seq(response(32), response(48))
        payloads['exact'] = payload_seq(response(12288))
        payloads['overflow'] = payload_seq(response(12289))
        self.server = support.SyntheticEndpoint(tasks_by_id=tasks, payloads=payloads,
                                                echo_provider=lambda: echo_provider(self.profile))
        self.server.start()
        self.addCleanup(self.server.stop)
        self.original['runtime']['serve']['endpoint'] = self.server.endpoint_url
        self.bodies = {k: runner.request_body(self.profile, row['request']) for k, row in self.inventory.items()}
        self.path = self.work / 'authority.json'
        resource = {'admitted': True, 'evidence_kind': 'SOFTWARE_TEST', 'profile_sha256': policy.digest(self.profile)}
        now = datetime.now(timezone.utc)
        self.authority = {'kind': qualification.VERSION, 'owner_reference': 'SOFTWARE_TEST',
                          'implementation': qualification._source(), 'evidence_root': str(self.root),
                          'deployment_profile_sha256': policy.digest(self.original),
                          'profile_sha256': policy.digest(self.profile),
                          'resource_admission_sha256': policy.digest(resource),
                          'requests_sha256': policy.digest(self.inventory),
                          'not_before_utc': (now - timedelta(seconds=2)).isoformat(),
                          'expires_utc': (now + timedelta(minutes=2)).isoformat(),
                          'limits': {'generations': 3, 'metadata': 10, 'wall_seconds': 110,
                                     'generation_seconds': 10, 'reserve': 4096, 'capacity': 16384}}
        self.bundle = {'profile': self.profile, 'deployment_profile': self.original,
                       'authority': self.authority, 'requests': self.inventory, 'resource_admission': resource}
        self.path.write_bytes(policy.canonical(self.bundle))
        self.sha = policy.digest(self.authority)

    def run_qualification(self):
        def count(body):
            key, = (k for k, v in self.bodies.items() if body == v)
            return self.override_counts.get(key, self.inventory[key]['prompt_tokens'])
        self.meter = SyntheticToolMeter(count, self.metadata_failure)
        with patch('welp_next.context._post_json', side_effect=self.meter):
            return qualification.run(self.path, self.sha)

    def test_boundary_and_correlated_history_share_the_exact_sent_requests(self):
        self.start()
        result = self.run_qualification()
        self.assertEqual(result['status'], 'QUALIFIED')
        self.assertFalse(result['model_science_eligible'])
        self.assertEqual((result['metadata_intents'], result['generation_intents'], result['generation_responses']), (10, 3, 3))
        sent = [json.loads(p['request']) for p in self.server.posts]
        renders = [p for path, p in self.meter.calls if path == '/apply-template']
        self.assertEqual(sent, renders[:3])
        self.assertEqual(renders, [self.bodies[k] for k in qualification.CASES])
        self.assertEqual(sent[1]['messages'][2]['tool_call_id'], sent[1]['messages'][1]['tool_calls'][0]['id'])
        self.assertEqual(sent[1]['chat_template_kwargs'], {'enable_thinking': False})
        self.assertEqual(sent[1]['tool_choice'], 'auto')
        self.assertEqual(result['cases']['exact'], {'disposition': 'PARITY', 'input_tokens': 12288})
        self.assertEqual(result['cases']['overflow'], {'disposition': 'GEOMETRY_INFEASIBLE', 'input_tokens': 12289})
        self.assertFalse(list(qualification._path(self.root, 'overflow').glob('generation-*')))
        self.assertEqual(qualification.verify(self.root, self.sha), result)
        with self.assertRaises(FileExistsError):
            self.run_qualification()
        self.assertEqual(len(self.server.posts), 3)

    def test_first_exchange_rejection_has_no_intent_or_forward(self):
        self.start()
        self.override_counts['initial'] = 12289
        result = self.run_qualification()
        self.assertEqual(result['cases']['initial']['disposition'], 'CONTROL_MISMATCH')
        self.assertEqual(result['generation_intents'], 0)
        self.assertFalse(self.server.posts)
        self.assertEqual(qualification.verify(self.root, self.sha), result)

    def test_malformed_meter_preserves_genuine_earlier_exchange(self):
        self.start()
        self.metadata_failure = lambda route, body: (
            {'tokens': [False]} if route == '/tokenize' and 'tool_call_id' in body['content'] else None)
        result = self.run_qualification()
        self.assertEqual(result['cases']['initial']['disposition'], 'PARITY')
        self.assertEqual(result['cases']['continuation']['disposition'], 'METER_FAILURE')
        self.assertEqual((result['generation_intents'], result['generation_responses'], len(self.server.posts)), (1, 1, 1))
        self.assertEqual(qualification.verify(self.root, self.sha), result)

    def test_authority_revoked_during_intent_write_never_forwards(self):
        self.start()
        commit = store.generation_intent

        def revoke(*args, **kwargs):
            commit(*args, **kwargs)
            self.path.unlink()

        with patch.object(store, 'generation_intent', side_effect=revoke):
            result = self.run_qualification()
        self.assertEqual(result['cases']['initial']['disposition'], 'UNKNOWN_GENERATION')
        self.assertEqual((result['generation_intents'], result['generation_responses'], len(self.server.posts)), (1, 0, 0))
        self.assertEqual(qualification.verify(self.root, self.sha), result)

    def test_generation_mismatch_keeps_original_raw_and_stops(self):
        self.start(mismatch=True)
        result = self.run_qualification()
        self.assertEqual(result['cases']['initial']['disposition'], 'PROMPT_ACCOUNTING_MISMATCH')
        self.assertEqual((result['generation_intents'], result['generation_responses'], len(self.server.posts)), (1, 1, 1))
        self.assertEqual(qualification.verify(self.root, self.sha), result)

    def test_authority_separation_and_changed_inventory_refuse_before_contact(self):
        self.start()
        with self.assertRaisesRegex(policy.CheckError, 'explicit technical authority'):
            qualification.run(self.path, 'f' * 64)
        with self.assertRaisesRegex(policy.CheckError, 'Advanced'):
            advanced_tool_use.plan(self.profile)
        with self.assertRaisesRegex(policy.CheckError, 'scored tasks'):
            runner.execute(self.profile, {}, self.root, '', {})
        with self.assertRaisesRegex(policy.CheckError, 'diagnostic'):
            diagnostic.plan(self.profile)
        bundle = copy.deepcopy(self.bundle)
        bundle['requests']['initial']['request']['messages'][0]['content'] = 'changed'
        self.path.write_bytes(policy.canonical(bundle))
        with self.assertRaisesRegex(policy.CheckError, 'mismatched authority'):
            qualification.run(self.path, self.sha)
        self.assertFalse(self.root.exists())
        self.assertFalse(self.server.posts)

    def test_resealed_wrong_fit_cannot_be_reconstructed(self):
        self.start()
        self.run_qualification()
        fix = qualification._path(self.root, 'overflow') / 'native-fit-0001.json'
        fit = store.read_json(fix)
        fix.write_bytes(policy.canonical({**fit, 'decision': 'FIT'}))
        manifest = self.root / 'manifest.json'
        seal = store.read_json(manifest)
        seal['files'][str(fix.relative_to(self.root))] = policy.file_sha(fix)
        manifest.write_bytes(policy.canonical(seal))
        with self.assertRaisesRegex(policy.CheckError, 'derived decision mismatch'):
            qualification.verify(self.root, self.sha)
