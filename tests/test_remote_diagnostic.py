"""SOFTWARE_TEST observations only; no SSH, NVIDIA access or real inference."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support
from welp_next import advancement, diagnostic, policy, preflight, remote, runner, store

BIN = '/data/ai/llama.cpp-sm120/970b51ce7c9ba5fff0726c5e9994f1c2f0e4eedc/bin'


def fixture(work):
    p = support.build_profile(work, 'http://127.0.0.1:18974', work / 'diagnostic', max_tokens=128)
    p['framework'] = {'version': policy.FRAMEWORK_M2, 'methodology': policy.METHODOLOGY_DIAGNOSTIC}
    p['evidence_kind'] = 'TECHNICAL_DIAGNOSTIC'
    p['profile_id'] = p['profile_id'].replace('-cuda-off-', '-cuda-on-')
    p['reasoning'] = {'arm': 'ON', 'controls': {'chat_template_kwargs': {'enable_thinking': True}}}
    p['sampling']['qualification_source'] = str(work / 'qualification.json')
    store.put_json(work / 'qualification.json', {'evidence_kind': 'SOFTWARE_TEST', 'not_model_science': True})
    p['qualification'] = {'path': str(work / 'qualification.json'), 'sha256': policy.file_sha(work / 'qualification.json')}
    p['runtime']['engine'] = {'name': 'llama.cpp', 'version': 'b11827-test', 'path': BIN + '/llama-server', 'sha256': 'a' * 64}
    command = BIN + '/llama-server --jinja --reasoning on'
    p['runtime']['serve'].update(command=command, sha256=hashlib.sha256(command.encode()).hexdigest(),
                                 echo_path='/props', pid=123, model_id='synthetic-echo')
    p['hardware']['device'] = {'name': 'NVIDIA GeForce RTX 5070', 'pci_id': '0000:0a:00.0', 'driver_version': '595.91.07'}
    stat = {'dev': 1, 'ino': 2, 'size': 100, 'mtime_ns': 3, 'ctime_ns': 4}
    libs = {BIN + '/libggml-cuda.so.0.27.0': 'b' * 64, BIN + '/libllama-server-impl.so': 'c' * 64}
    d = {'mode': 'ssh-local-forward', 'execution_host': 'execution-host', 'inference_host': 'inference-host',
         'remote_serve_port': 8088,
         'remote_uid': 1000, 'model_path': '/models/active/Qwen3.5-9B-Q4_K_M.gguf',
         'boot_id_sha256': 'd' * 64, 'ssh_sha256': 'e' * 64, 'server_start_ticks': '456',
         'tunnel': {'pid': 321, 'start_ticks': '654'}, 'library_sha256': libs, 'model_stat': stat}
    p['deployment'] = d
    proc = {'pid': 123, 'uid': 1000, 'start_ticks': '456', 'executable': BIN + '/llama-server',
            'executable_sha256': 'a' * 64, 'argv': command.split(),
            'listeners': [{'local_address': '0100007F:1F98', 'state': '0A'}],
            'backend_libraries': list(libs), 'library_sha256': libs,
            'cuda_visible_device_pci': '0000:0a:00.0', 'ptx_jit_disabled': True}
    props = {'build_info': 'b11827-test', 'model_path': d['model_path'], 'model_alias': 'synthetic-echo',
             'chat_template': (work / 'chat-template.txt').read_text(), 'total_slots': 1,
             'default_generation_settings': {'n_ctx': 8192, 'params': {'temperature': .2, 'top_p': .95, 'seed': 42}}}
    observation = {'execution_host': 'execution-host', 'collector': 'authenticated-ssh/1',
                   'nonce': 'f' * 48, 'requested_at': 100., 'received_at': 101.,
                   'tunnel': {'pid': 321, 'uid': 1000, 'start_ticks': '654', 'executable': '/usr/bin/ssh',
                              'executable_sha256': 'e' * 64, 'argv': policy.forward_argv(p),
                              'listeners': [{'local_address': '0100007F:4A1E', 'state': '0A'}]},
                   'remote': {'hostname': 'inference-host', 'uid': 1000, 'boot_id_sha256': 'd' * 64,
                              'nonce': 'f' * 48, 'observed_at': 100.5, 'process': proc, 'props': props,
                              'model': {'path': d['model_path'], 'mapped': True, 'stat': stat,
                                        'sha256': p['model']['artifact']['sha256']},
                              'devices': [{**p['hardware']['device'], 'power_limit_w': 200.,
                                           'enforced_power_limit_w': 200., 'temperature_c': 40,
                                           'vram_free_bytes': 4 << 30}],
                              'compute_processes': [{'pid': 123, 'pci_id': '0000:0a:00.0'}],
                              'host': {'mem_available_bytes': 10 << 30}, 'kernel': []}}
    echo = {'props': copy.deepcopy(props), 'process': copy.deepcopy(proc), 'deployment': observation,
            'template_probe': {'request': {'messages': [{'role': 'user', 'content': 'WELP preflight template rendering only.'}],
                                           **p['reasoning']['controls']}, 'response': {'prompt': '<think>\n'}}}
    return p, echo


class RemoteDiagnostic(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir('remote-diagnostic')
        self.addCleanup(support.shutil.rmtree, self.work, True)
        self.profile, self.echo = fixture(self.work)





    def test_diagnostic_cannot_select_model_baseline_or_manufacture_advancement(self):
        with self.assertRaises(policy.CheckError):
            runner.plan(self.profile)
        with self.assertRaisesRegex(policy.CheckError, 'advancement.evidence_kind'):
            advancement.decide({'status': 'SOFTWARE_TEST', 'categories': {}}, evidence_kind='TECHNICAL_DIAGNOSTIC')
        for kind in ('REAL_MODEL', 'SOFTWARE_TEST'):
            p = copy.deepcopy(self.profile)
            p['evidence_kind'] = kind
            with self.assertRaisesRegex(policy.CheckError, 'evidence_kind'):
                policy.validate_profile(p)


    def envelope(self, content='', finish='stop', calls=None, n=2):
        message = {'role': 'assistant', 'content': content, 'reasoning_content': 'SOFTWARE_TEST thought'}
        if calls:
            message['tool_calls'] = calls
        return {'model': 'synthetic-echo', 'system_fingerprint': 'b11827-test',
                'choices': [{'message': message, 'finish_reason': finish}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': n, 'total_tokens': 10+n},
                'timings': {'predicted_n': n}, '__verbose': {'tokens_predicted': n, 'tokens': list(range(n))}}

    def call(self, ident, path):
        return {'id': ident, 'type': 'function', 'function': {'name': 'read_file', 'arguments': json.dumps({'path': path})}}

    def run_synthetic(self):
        packets = [self.envelope('READY'), self.envelope('', 'length', n=1),
                   self.envelope('', 'tool_calls', [self.call('original-missing-id', 'missing.txt')]),
                   self.envelope('', 'tool_calls', [self.call('original-recovery-id', 'receipt.txt')]),
                   self.envelope('qualified-native-tool')]
        requests = []
        def exchange(profile, body, timeout):
            requests.append(copy.deepcopy(body))
            envelope = packets.pop(0)
            return {'started_at': 'SOFTWARE_TEST', 'raw': policy.canonical(envelope), 'status': 200,
                    'headers': {}, 'error': None, 'timed_out': False, 'streaming': False,
                    'first_byte_seconds': .01, 'ttft_seconds': None, 'latency_seconds': .02}
        admission = {'ok': True, 'echo': self.echo}
        with patch.object(preflight, 'online', return_value=admission), \
             patch.object(context := diagnostic.context, 'token_client', return_value=(lambda messages: '<think>\n', lambda text: [1, 2])), \
             patch.object(runner, '_http_exchange', side_effect=exchange):
            result = diagnostic.run(self.profile)
        self.assertEqual(result['state'], 'COMPLETED')
        self.assertEqual(len(requests), 5)
        return requests

    def test_original_native_tool_ids_feedback_limits_and_offline_recovery(self):
        requests = self.run_synthetic()
        section = diagnostic.section_path(self.profile['campaign_root'])
        capture = store.read_json(section / 'run.json')['execution_provenance']
        self.assertEqual(capture['framework'], runner.software_identity())
        self.assertIsNone(capture['declared_environment'])  # fixture declares none
        self.assertEqual(requests[1]['max_tokens'], 1)
        self.assertEqual(requests[3]['messages'][-1]['tool_call_id'], 'original-missing-id')
        self.assertFalse(json.loads(requests[3]['messages'][-1]['content'])['ok'])
        self.assertEqual(requests[4]['messages'][-1]['tool_call_id'], 'original-recovery-id')
        with patch.object(runner, '_http_exchange', side_effect=AssertionError('no generation during report/finalized resume')):
            report = diagnostic.report(self.profile['campaign_root'])
            self.assertTrue(report['technical_checks_pass'])
            self.assertFalse(report['scientific_credit'])
            self.assertEqual(report['units']['length-exhaustion']['reason'], 'BUDGET_LIMITED')
            self.assertEqual(diagnostic.report(self.profile['campaign_root']), report)
            self.assertEqual(diagnostic.resume(self.profile['campaign_root'])['state'], 'COMPLETED')

    def test_rehashed_forged_feedback_id_cannot_survive_offline_reconstruction(self):
        self.run_synthetic()
        section = diagnostic.section_path(self.profile['campaign_root'])
        path = section / 'evidence/native-tool-feedback/0001'
        req = path / 'exchange-0003-request.json'
        body = store.read_json(req)
        body['messages'][-1]['tool_call_id'] = 'forged-feedback-id'
        req.write_bytes(policy.canonical(body))
        attempt_path = path / 'attempt.json'
        attempt = store.read_json(attempt_path)
        attempt['files'][req.name] = policy.file_sha(req)
        attempt_path.write_bytes(policy.canonical(attempt))
        with self.assertRaisesRegex(policy.CheckError, 'diagnostic.request'):
            diagnostic.report(self.profile['campaign_root'])

    def test_accounting_identity_and_length_failures_never_become_semantic_failures(self):
        for mutate in ('accounting', 'model', 'length'):
            body = diagnostic._body(self.profile, 'natural-completion', diagnostic._messages()['natural-completion'])
            env = self.envelope('READY')
            if mutate == 'accounting':
                env['usage']['completion_tokens'] = 999
            elif mutate == 'model':
                env['model'] = 'different-model'
            else:
                env = self.envelope('', 'length', n=128)
            rows = [{'body': body, 'raw': policy.canonical(env), 'conditions': {'http_status': 200}}]
            result = diagnostic._evaluate(self.profile, 'natural-completion', rows)
            self.assertEqual(result['outcome'], 'NOT_EVALUABLE' if mutate == 'length' else 'INVALID')


    def test_interrupted_report_publication_resumes_without_reexecution_or_rewrite(self):
        self.run_synthetic()
        original = store.put
        def interrupted(path, value):
            if Path(path).name == 'SECTION-REPORT.md':
                raise OSError('SOFTWARE_TEST interrupted publication')
            return original(path, value)
        with patch.object(store, 'put', side_effect=interrupted):
            with self.assertRaisesRegex(OSError, 'interrupted publication'):
                diagnostic.report(self.profile['campaign_root'])
        with patch.object(runner, '_http_exchange', side_effect=AssertionError('offline report only')):
            receipt = diagnostic.report(self.profile['campaign_root'])
            self.assertTrue(receipt['technical_checks_pass'])
            self.assertEqual(diagnostic.report(self.profile['campaign_root']), receipt)


class NativeTokenAccountingCurrentRuntime(unittest.TestCase):
    """deployment-diagnostic/1 native inclusive token accounting against the
    CURRENT qualified llama.cpp response shapes, and a native reasoning
    protocol whose generation rides the reasoning channel.

    Retained 2026-10-23 diagnostic evidence shows the historical runtime
    emitted `__verbose` unconditionally; the current b12556 family emits it
    only when the request sets `verbose` — the request must therefore pin the
    witnesses that native_accounting checks, and a deployment that cannot
    provide them must fail closed instead of passing silently. The retained
    LFM3-1.7B probes show the opposite family shape: with a reasoning-ON
    protocol, a short containment cap is consumed by `reasoning_content`
    (empty `content`, finish `length`) — budget exhaustion, never an
    accounting, harness or semantic failure."""

    def setUp(self):
        self.work = support.make_workdir('native-accounting-current')
        self.addCleanup(support.shutil.rmtree, self.work, True)
        self.profile, _ = fixture(self.work)

    def body(self, uid):
        return diagnostic._body(self.profile, uid, diagnostic._messages()[uid])

    def rows(self, uid, envelope):
        return [{'body': self.body(uid), 'raw': policy.canonical(envelope),
                 'conditions': {'http_status': 200}}]

    def envelope(self, uid, *, n, finish, content='', reasoning='', tokens=None,
                 verbose=True):
        cap = self.body(uid)['max_tokens']
        token_ids = tokens if tokens is not None else list(range(n))
        envelope = {'model': 'synthetic-echo', 'system_fingerprint': 'b12556-test',
                    'choices': [{'message': {'role': 'assistant', 'content': content,
                                             'reasoning_content': reasoning},
                                 'finish_reason': finish}],
                    'usage': {'prompt_tokens': 10, 'completion_tokens': n,
                              'total_tokens': 10 + n},
                    'timings': {'predicted_n': n}}
        if verbose:
            envelope['__verbose'] = {'tokens_predicted': n, 'tokens': token_ids,
                                     'truncated': finish == 'length'}
        return envelope

    def test_request_pins_both_native_accounting_witness_flags(self):
        for uid in diagnostic.UNIT_IDS:
            body = self.body(uid)
            self.assertIs(body['return_tokens'], True)
            self.assertIs(body['verbose'], True)

    def test_reasoning_channel_cap_exhaustion_is_budget_never_a_failure(self):
        # LFM3-shaped short-cap exchange: the whole budget (here the unit's
        # 1-token containment cap) is spent on native reasoning, `content` is
        # empty and the server truncates at the cap.
        reasoning = 'We need to compute 17 * 23 and 144 / 12 before answering.'
        result = diagnostic._evaluate(self.profile, 'length-exhaustion', self.rows(
            'length-exhaustion',
            self.envelope('length-exhaustion', n=1, finish='length', reasoning=reasoning)))
        self.assertTrue(result['checks']['exchange-1.native_accounting'])
        self.assertTrue(result['checks']['explicit_length_limit'])
        self.assertTrue(result['checks']['expected_length_exhaustion'])
        self.assertTrue(result['diagnostic_checks_pass'])
        self.assertEqual(result['outcome'], 'NOT_EVALUABLE')
        self.assertEqual(result['reason'], 'BUDGET_LIMITED')
        self.assertEqual(result['limits'], 'BUDGET')
        self.assertNotEqual(result['integration_error'], 'NATIVE_ACCOUNTING_OR_ATTRIBUTION_FAILURE')
        observed = result['observed'][0]
        self.assertEqual(observed['content'], '')
        self.assertEqual(observed['reasoning_content'], reasoning)
        self.assertEqual(len(observed['generated_token_ids']), 1)

    def test_reasoning_first_completion_scores_content_at_full_budget(self):
        # Same protocol at the unit budget: reasoning channel first, then the
        # exact witness content — accounting is reasoning-inclusive and the
        # content check never inspects the reasoning channel (family-agnostic).
        result = diagnostic._evaluate(self.profile, 'natural-completion', self.rows(
            'natural-completion',
            self.envelope('natural-completion', n=45, finish='stop', content='READY',
                          reasoning='brief think block', tokens=list(range(45)))))
        self.assertTrue(result['checks']['exchange-1.native_accounting'])
        self.assertTrue(result['checks']['natural_completion'])
        self.assertTrue(result['checks']['diagnostic_content'])
        self.assertEqual(result['outcome'], 'PASS')
        self.assertEqual(result['scoring'], 'SCORED_PASS')

    def test_alternate_native_reasoning_channel_name_is_recorded(self):
        # A deployment that names its native reasoning channel `reasoning`
        # instead of `reasoning_content` is the same legitimate protocol shape.
        envelope = self.envelope('natural-completion', n=45, finish='stop', content='READY',
                                 reasoning='brief think block', tokens=list(range(45)))
        envelope['choices'][0]['message'] = {'role': 'assistant', 'content': 'READY',
                                             'reasoning': 'brief think block'}
        result = diagnostic._evaluate(self.profile, 'natural-completion', self.rows(
            'natural-completion', envelope))
        self.assertEqual(result['scoring'], 'SCORED_PASS')
        self.assertEqual(result['observed'][0]['reasoning'], 'brief think block')

    def test_missing_verbose_witness_fails_accounting_closed(self):
        # A server that ignores the pinned request flags returns usage/timings
        # parity but no `__verbose` block: the token-identity witness is gone
        # and the accounting check must fail closed, not pass on two counters.
        result = diagnostic._evaluate(self.profile, 'natural-completion', self.rows(
            'natural-completion',
            self.envelope('natural-completion', n=45, finish='stop', content='READY',
                          tokens=list(range(45)), verbose=False)))
        self.assertFalse(result['checks']['exchange-1.native_accounting'])
        self.assertEqual(result['outcome'], 'INVALID')
        self.assertEqual(result['integration_error'], 'NATIVE_ACCOUNTING_OR_ATTRIBUTION_FAILURE')

    def test_native_accounting_predicate_is_reasoning_inclusive_and_bounded(self):
        # Retained LFM3 probe shape: 64 generated tokens, all reported under
        # the reasoning channel; usage, native timings and the token-id list
        # agree; the inclusive predicate accepts it exactly at the cap.
        tokens = list(range(64))
        envelope = {'usage': {'completion_tokens': 64},
                    'timings': {'predicted_n': 64},
                    '__verbose': {'tokens_predicted': 64, 'tokens': tokens}}
        self.assertTrue(diagnostic.native_accounting(envelope, 64))
        self.assertTrue(diagnostic.native_accounting(envelope, 4096))
        self.assertFalse(diagnostic.native_accounting(envelope, 63))
        self.assertFalse(diagnostic.native_accounting({**envelope, 'usage': {'completion_tokens': 0}}, 64))
        no_verbose = {'usage': {'completion_tokens': 64}, 'timings': {'predicted_n': 64}}
        self.assertFalse(diagnostic.native_accounting(no_verbose, 64))
        drifting = {**envelope, '__verbose': {'tokens_predicted': 64, 'tokens': tokens[:63]}}
        self.assertFalse(diagnostic.native_accounting(drifting, 64))


if __name__ == '__main__':
    unittest.main()
