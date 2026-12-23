"""Paired metering must retain native IDs, geometry and the exact request."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_native_admission import GenericMeterBase, support
from welp_next import context, native_fit, policy


class PairedMeter(unittest.TestCase):
    def setUp(self):
        work = support.make_workdir('paired-meter')
        self.addCleanup(support.shutil.rmtree, work, True)
        stub = SimpleNamespace(work=work, campaign=work / 'paired-meter-campaign', REASONING_CONTROLS={})
        self.profile = GenericMeterBase.build_real_profile(stub, 'Native', capacity=16384)
        reference = {'path': self.profile['model']['artifact']['path'],
                     'sha256': self.profile['model']['artifact']['sha256']}
        self.profile['capabilities'] = {'context_meter': {
            'contract': policy.PAIRED_METER_CONTRACT, 'context_margin': 8,
            'adapter': reference, 'geometry_evidence': reference,
            'witnesses': [{'name': 'test', 'class': 'serialization', 'request': reference,
                           'response': reference, 'meter_tokens': 3}],
        }}
        self.body = {'model': self.profile['runtime']['serve']['model_id'],
                     'messages': [{'role': 'user', 'content': 'Quote <think>'}],
                     'tools': [], 'max_tokens': 16373, 'response_format': {'type': 'json_object'}}
        self.response = {'prompt': '<think> with a literal <think>', 'tokens': [8, 7, 6], 'count': 3,
                         'max_model_len': 16384, 'context_slack': 8, 'remaining_context_tokens': 16373,
                         'fits': False}  # WELP derives fit from the observed IDs and fixed reserve.
        rev = policy.digest(self.profile)
        self.admission = {'stage': 'online', 'ok': True, 'profile_revision': rev, 'echo': {},
                          'methodology': policy.METHODOLOGY_M2, 'evidence_kind': 'REAL_MODEL'}
        self.config = {'profile': self.profile, 'profile_revision': rev, 'section': 'advanced-tool-use',
                       'methodology': 'tool-use-advanced/1', 'native_fit': native_fit.VERSION,
                       'fixture_sha256': 'a' * 64, 'gate': {}, 'unit_ids': ['case']}
        self.path = Path('sections/advanced-tool-use/evidence/case/0001')

    def fit(self, body, response):
        args = (self.profile, body, self.admission, self.config, self.path, 1)
        with patch('welp_next.context._post_json', return_value=response) as post:
            receipt = native_fit.record(*args, qualified=True)
        post.assert_called_once_with(self.profile, '/tokenize', body, same_origin=True)
        self.assertEqual(native_fit.verify(*args, receipt, qualified=True), receipt)
        return receipt

    def test_unmodified_exact_body_and_reserve_boundary_replay(self):
        fit = self.fit(self.body, self.response)
        self.assertEqual(fit['decision'], 'FIT')
        self.assertEqual(fit['meter']['render_response'], self.response)
        self.assertIsNone(fit['meter']['tokenize_request'])
        over = self.fit({**self.body, 'max_tokens': 16374}, {**self.response, 'fits': True})
        self.assertEqual((over['decision'], over['submission_reserve']), ('GEOMETRY_INFEASIBLE', 16374))
        forged = deepcopy(fit)
        forged['meter']['render_response']['tokens'].append(9)
        with self.assertRaisesRegex(policy.CheckError, 'malformed tokens'):
            native_fit.verify(self.profile, self.body, self.admission, self.config, self.path, 1,
                              forged, qualified=True)

    def test_bad_paired_geometry_or_ids_never_fit(self):
        for field, wrong in [('count', True), ('max_model_len', 31), ('context_slack', 0),
                             ('remaining_context_tokens', 22), ('tokens', [True, 7, 6]), ('prompt', '')]:
            with self.subTest(field=field):
                receipt = self.fit(self.body, {**self.response, field: wrong})
                self.assertEqual((receipt['decision'], receipt['input_tokens']), ('METER_FAILURE', None))

    def test_nonexact_call_keeps_openai_controls_for_paired_transport(self):
        with patch('welp_next.context._post_json', return_value=self.response) as post:
            observed = context.measure_native_request(self.profile, self.body)
        post.assert_called_once_with(self.profile, '/tokenize', self.body, same_origin=True)
        self.assertEqual(policy.meter_observation_ids(self.profile, observed), [8, 7, 6])

    def test_strict_paired_contract_still_rejects_omitted_fields(self):
        for omitted in ('context_slack', 'remaining_context_tokens', 'prompt'):
            with self.subTest(omitted=omitted):
                trimmed = {k: v for k, v in self.response.items() if k != omitted}
                receipt = self.fit(self.body, trimmed)
                self.assertEqual((receipt['decision'], receipt['input_tokens']), ('METER_FAILURE', None))


class TokenIdsMeter(PairedMeter):
    def setUp(self):
        super().setUp()
        self.profile['capabilities']['context_meter']['contract'] = policy.TOKEN_METER_CONTRACT
        self.response = {'tokens': [8, 7, 6], 'count': 3, 'max_model_len': 16384}
        rev = policy.digest(self.profile)
        self.admission = {**self.admission, 'profile_revision': rev}
        self.config = {**self.config, 'profile': self.profile, 'profile_revision': rev}

    def test_unmodified_exact_body_and_reserve_boundary_replay(self):
        fit = self.fit(self.body, self.response)
        self.assertEqual(fit['decision'], 'FIT')
        self.assertEqual(fit['meter']['method'], policy.TOKEN_METER_CONTRACT)
        self.assertEqual(fit['meter']['render_response'], self.response)
        self.assertIsNone(fit['meter']['tokenize_request'])
        over = self.fit({**self.body, 'max_tokens': 16374}, self.response)
        self.assertEqual((over['decision'], over['submission_reserve']), ('GEOMETRY_INFEASIBLE', 16374))
        forged = deepcopy(fit)
        forged['meter']['render_response']['tokens'].append(9)
        with self.assertRaisesRegex(policy.CheckError, 'malformed tokens'):
            native_fit.verify(self.profile, self.body, self.admission, self.config, self.path, 1,
                              forged, qualified=True)

    def test_bad_paired_geometry_or_ids_never_fit(self):
        for field, wrong in [('count', True), ('max_model_len', 31), ('context_slack', 0),
                             ('remaining_context_tokens', 22), ('tokens', [True, 7, 6]), ('prompt', '')]:
            with self.subTest(field=field):
                receipt = self.fit(self.body, {**self.response, field: wrong})
                self.assertEqual((receipt['decision'], receipt['input_tokens']), ('METER_FAILURE', None))

    def test_strict_paired_contract_still_rejects_omitted_fields(self):
        self.assertEqual(policy.meter_contract(self.profile), policy.TOKEN_METER_CONTRACT)
        bad = deepcopy(self.profile)
        del bad['capabilities']['context_meter']['context_margin']
        with self.assertRaisesRegex(policy.CheckError, 'context_margin'):
            policy.validate_profile(bad)

    def test_native_properties_admission_with_token_ids_contract(self):
        p = deepcopy(self.profile)
        p['runtime']['serve']['configuration'] = 'native-properties'
        p['runtime']['serve']['echo_path'] = '/props'
        p['reasoning'] = {'arm': 'ON', 'controls': {'reasoning_effort': 'low'},
                          'controls_contrast': {'reasoning_effort': 'none'}}
        template = '{{ messages }}'
        p['model']['tokenizer_chat_template']['sha256'] = policy.hashlib.sha256(template.encode()).hexdigest()
        req = {'messages': [{'role': 'user', 'content': 'WELP preflight template rendering only.'}],
               'reasoning_effort': 'low'}
        contrast_req = {**req, 'reasoning_effort': 'none'}
        base_props = {
            'model_alias': p['runtime']['serve']['model_id'],
            'model_path': 'pack/full',
            'build_info': 'Strata ik2',
            'chat_template': template,
            'default_generation_settings': {
                'n_ctx': 16384,
                'params': {'temperature': p['sampling']['temperature'],
                           'top_p': p['sampling']['top_p'], 'seed': p['sampling']['seed']},
            },
        }
        w_sha = p['capabilities']['context_meter']['witnesses'][0]['request']['sha256']
        echo = {
            'admission_version': policy.ADMISSION_VERSION,
            'configuration': base_props,
            'meter_probe': {
                'request': req, 'render_response': self.response,
                'tokenize_request': None, 'tokenize_response': None,
                'repeat_render_response': self.response,
                'repeat_tokenize_request': None, 'repeat_tokenize_response': None,
                'witness_replay': [{
                    'name': 'test', 'request_sha256': w_sha,
                    'render_request': {}, 'render_response': self.response,
                    'tokenize_request': None, 'tokenize_response': None, 'live_tokens': 3,
                }],
            },
            'contrast_probe': {
                'render_request': contrast_req,
                'render_response': {'tokens': [8, 7], 'count': 2, 'max_model_len': 16384},
                'tokenize_request': None, 'tokenize_response': None,
            },
        }
        self.assertEqual(policy.protocol_defects(p, echo), ['serve.meter.model.identity'])
        # Omitted model_path without deployment_identity also fails closed (alias alone is insufficient).
        no_path = deepcopy(echo)
        del no_path['configuration']['model_path']
        self.assertEqual(policy.protocol_defects(p, no_path), ['serve.meter.model.identity'])

        # Direct absolute artifact path still passes without deployment_identity.
        direct_abs = deepcopy(echo)
        direct_abs['configuration']['model_path'] = p['model']['artifact']['path']
        self.assertEqual(policy.protocol_defects(p, direct_abs), [])

        # Hashed deployment_identity establishes identity when native /props reports a placeholder or omits model_path.
        work = Path(p['campaign_root']).parent
        id_path = work / 'deployment-identity.json'
        id_doc = {
            'artifact_path': p['model']['artifact']['path'],
            'artifact_sha256': p['model']['artifact']['sha256'],
            'model_alias': p['runtime']['serve']['model_id'],
            'runtime_executable': {'path': '/opt/runtime/engine', 'sha256': 'b' * 64},
            'launch_args': ['--model', p['model']['artifact']['path'], '--max-context', '16384', '--serve'],
            'reported_model_path': 'pack/full',
        }
        id_bytes = policy.canonical(id_doc)
        id_path.write_bytes(id_bytes)
        p['capabilities']['context_meter']['deployment_identity'] = {
            'path': str(id_path), 'sha256': policy.hashlib.sha256(id_bytes).hexdigest(),
        }
        self.assertEqual(policy.protocol_defects(p, echo), [])

        # Explicit contradictory absolute model_path is ALWAYS rejected even with deployment_identity.
        wrong_abs = deepcopy(echo)
        wrong_abs['configuration']['model_path'] = '/other/model.gguf'
        self.assertIn('serve.meter.model.identity', policy.protocol_defects(p, wrong_abs))

        # Unexpected relative placeholder mismatching reported_model_path fails closed.
        wrong_rel = deepcopy(echo)
        wrong_rel['configuration']['model_path'] = 'other/path'
        self.assertIn('serve.meter.model.identity', policy.protocol_defects(p, wrong_rel))

        # Tampered deployment_identity file fails closed.
        id_path.write_bytes(policy.canonical({**id_doc, 'artifact_sha256': 'c' * 64}))
        self.assertIn('serve.meter.model.identity', policy.protocol_defects(p, echo))
        self.assertIn('meter.deployment_identity.sha256', policy.meter_evidence_defects(p))
        id_path.write_bytes(id_bytes)

        # Missing artifact path in launch_args fails closed.
        bad_args_doc = {**id_doc, 'launch_args': ['--max-context', '16384', '--serve']}
        bad_bytes = policy.canonical(bad_args_doc)
        id_path.write_bytes(bad_bytes)
        p['capabilities']['context_meter']['deployment_identity']['sha256'] = policy.hashlib.sha256(bad_bytes).hexdigest()
        self.assertIn('serve.meter.model.identity', policy.protocol_defects(p, echo))
        self.assertIn('meter.deployment_identity.launch_args', policy.meter_evidence_defects(p))
        id_path.write_bytes(id_bytes)
        p['capabilities']['context_meter']['deployment_identity']['sha256'] = policy.hashlib.sha256(id_bytes).hexdigest()

        # Identical contrast token vector fails closed.
        same_contrast = deepcopy(echo)
        same_contrast['contrast_probe']['render_response'] = self.response
        self.assertIn('serve.meter.reasoning', policy.protocol_defects(p, same_contrast))

    def test_generation_prompt_usage_divergence_fails_closed(self):
        from welp_next import runner
        # +2 token prefill/history divergence fails guarded native-fit usage reconciliation.
        receipt = self.fit(self.body, self.response)
        self.assertIsNone(runner._fit_usage_error({'usage': {'prompt_tokens': 3}}, receipt))
        self.assertIsNotNone(runner._fit_usage_error({'usage': {'prompt_tokens': 5}}, receipt))
        # Offline admission witness parity rejects a +2 token generation-vs-meter mismatch.
        work = Path(self.profile['campaign_root']).parent
        req_path = work / 'w.req.json'
        resp_path = work / 'w.resp.json'
        req_bytes = policy.canonical({'model': self.profile['runtime']['serve']['model_id'],
                                      'messages': [{'role': 'user', 'content': 'hi'}]})
        resp_bytes = policy.canonical({'usage': {'prompt_tokens': 5, 'completion_tokens': 1}})
        req_path.write_bytes(req_bytes)
        resp_path.write_bytes(resp_bytes)
        p = deepcopy(self.profile)
        p['capabilities']['context_meter']['witnesses'] = [{
            'name': 'prefill_drift', 'class': 'serialization',
            'request': {'path': str(req_path), 'sha256': policy.hashlib.sha256(req_bytes).hexdigest()},
            'response': {'path': str(resp_path), 'sha256': policy.hashlib.sha256(resp_bytes).hexdigest()},
            'meter_tokens': 3,
        }]
        self.assertIn('meter.witness[0].parity', policy.meter_evidence_defects(p))

    def test_token_ids_meter_posts_origin_relative_while_paired_stays_endpoint_relative(self):
        captured = []
        class _FakeResp:
            def __init__(self, body):
                self._body = body
            def read(self):
                return self._body
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        def fake_open(req, timeout=None):
            captured.append(req.full_url)
            return _FakeResp(policy.canonical(self.response))

        self.profile['runtime']['serve']['endpoint'] = 'http://127.0.0.1:43210/v1'
        with patch('welp_next.preflight.open_request', side_effect=fake_open):
            context._post_json(self.profile, '/tokenize', self.body, same_origin=True)
        self.assertEqual(captured[-1], 'http://127.0.0.1:43210/tokenize')

        paired_profile = deepcopy(self.profile)
        paired_profile['capabilities']['context_meter']['contract'] = policy.PAIRED_METER_CONTRACT
        with patch('welp_next.preflight.open_request', side_effect=fake_open):
            context._post_json(paired_profile, '/tokenize', self.body, same_origin=True)
        self.assertEqual(captured[-1], 'http://127.0.0.1:43210/v1/tokenize')
