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
