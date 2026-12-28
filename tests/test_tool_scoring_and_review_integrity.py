"""Targeted regression and adversarial controls for ATT107:
- Turn- and dependency-aware native tool scoring (model-baseline/6, tool-use-advanced/2)
- Reviewer consistency guidance and v2 temporal/equivalence calibration controls
- Strict exact-answer and formatting contract verification
"""
import copy
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import support
from welp_next import (__main__ as cli, advanced_tool_use, baseline, context,
                       policy, preflight, profile_author, publication,
                       release_validation, review, runner, store)
from welp_next.scorers import (advanced_tools as at, context_family_a,
                               core_contracts, realwork, score_reliability)


def _tool_call_envelope(calls, *, finish='tool_calls', content=''):
    envelope = support.envelope(content, finish)
    envelope['choices'][0]['message']['tool_calls'] = [
        {'id': f'call_{idx}', 'type': 'function',
         'function': {'name': name, 'arguments': json.dumps(args)}}
        if call_id is None else
        {'id': call_id, 'type': 'function',
         'function': {'name': name, 'arguments': json.dumps(args)}}
        for idx, (call_id, name, args) in enumerate(calls)]
    return envelope


def _payload_seq(*stages):
    def make(index):
        stage = stages[min(index - 1, len(stages) - 1)]
        return (200, support.canonical(stage) + b'\n')
    return make


class _SyntheticToolMeter:
    def __call__(self, _profile, path, payload, **_kwargs):
        if path == '/apply-template':
            return {'prompt': json.dumps(payload, sort_keys=True)}
        if path == '/tokenize':
            return {'tokens': list(range(16))}
        raise AssertionError(f'unexpected metadata path: {path}')


def _make_profile(workdir, campaign, methodology=policy.METHODOLOGY_M5):
    profile = support.build_profile(workdir, 'http://127.0.0.1:1/v1', campaign)
    profile['framework'] = {'version': policy.FRAMEWORK_M2,
                            'methodology': methodology}
    profile['capabilities'] = {'native_tools': True, 'context_meter': True,
                               'sandbox': True,
                               'qualification_source': 'SOFTWARE_TEST',
                               'isolation_approval': 'SOFTWARE_TEST'}
    profile['sampling']['qualification_source'] = str(Path(support.__file__).resolve())
    return profile


def _echo_provider(profile):
    return {**support.identity_echo(profile),
            'sampling': policy.sampling_settings(profile)}


def _turn_events(sequence_with_turns, executor):
    state = None
    events = []
    turns = []
    for turn, name, args in sequence_with_turns:
        result, state = executor({'tool': name, 'arguments': args}, state)
        ev = {'tool': name, 'arguments': args, 'result': result}
        events.append(ev)
        turns.append({**ev, 'turn': turn, 'tool_call_id': f'call_{len(turns)}'})
    return events, turns


class ToolRecoveryV2Tests(unittest.TestCase):
    FINAL = json.dumps({'service': 'example.service', 'port': 8452,
                        'health': 'active', 'observed_at': '2026-09-23T00:00:00Z'})

    def _actions_and_turns(self, seq):
        events, turns = _turn_events(seq, realwork.execute_tool)
        return events + [{'final': self.FINAL}], turns

    def test_genuine_sequential_passes_and_same_turn_speculative_fails(self):
        # 3 genuine turns: PASS under both v1 and v2.
        seq_ok = [
            (1, 'read_config', {'path': '/etc/example/app.conf'}),
            (2, 'check_service', {'name': 'example.service'}),
            (3, 'check_service', {'name': 'example.service'}),
        ]
        actions, turns = self._actions_and_turns(seq_ok)
        r1 = realwork.score_tool_recovery(actions)
        r2 = realwork.score_tool_recovery_v2(actions, tool_turns=turns)
        self.assertEqual((r1['semantic'], r2['semantic']), ('PASS', 'PASS'))
        self.assertEqual(r2['turn_sequence'], [1, 2, 3])
        self.assertTrue(r2['dependency_verified'])

        # Same-turn double check_service (retry before transient error observed):
        # v1 passes on flattened events, v2 strictly FAILS.
        seq_same_retry = [
            (1, 'read_config', {'path': '/etc/example/app.conf'}),
            (2, 'check_service', {'name': 'example.service'}),
            (2, 'check_service', {'name': 'example.service'}),
        ]
        actions_sr, turns_sr = self._actions_and_turns(seq_same_retry)
        self.assertEqual(realwork.score_tool_recovery(actions_sr)['semantic'], 'PASS')
        fail_sr = realwork.score_tool_recovery_v2(actions_sr, tool_turns=turns_sr)
        self.assertEqual(fail_sr['semantic'], 'FAIL')
        self.assertIn('transient error', '; '.join(fail_sr['failures']))

        # Single-turn 3-call speculative batch (guessing service name & retrying in Turn 1):
        seq_batch = [
            (1, 'read_config', {'path': '/etc/example/app.conf'}),
            (1, 'check_service', {'name': 'example.service'}),
            (1, 'check_service', {'name': 'example.service'}),
        ]
        actions_b, turns_b = self._actions_and_turns(seq_batch)
        self.assertEqual(realwork.score_tool_recovery(actions_b)['semantic'], 'PASS')
        fail_b = realwork.score_tool_recovery_v2(actions_b, tool_turns=turns_b)
        self.assertEqual(fail_b['semantic'], 'FAIL')
        joined = '; '.join(fail_b['failures'])
        self.assertIn('read_config result was observable', joined)
        self.assertIn('transient error was observable', joined)

    def test_missing_or_contradictory_turn_attribution_fails_closed(self):
        seq_ok = [
            (1, 'read_config', {'path': '/etc/example/app.conf'}),
            (2, 'check_service', {'name': 'example.service'}),
            (3, 'check_service', {'name': 'example.service'}),
        ]
        actions, turns = self._actions_and_turns(seq_ok)
        self.assertEqual(realwork.score_tool_recovery_v2(actions, tool_turns=None)['semantic'], 'FAIL')
        bad_turns = copy.deepcopy(turns)
        bad_turns[1]['turn'] = 0  # non-positive turn
        self.assertEqual(realwork.score_tool_recovery_v2(actions, tool_turns=bad_turns)['semantic'], 'FAIL')
        non_mono = copy.deepcopy(turns)
        non_mono[2]['turn'] = 1  # decreasing turn
        self.assertEqual(realwork.score_tool_recovery_v2(actions, tool_turns=non_mono)['semantic'], 'FAIL')

    def test_model_baseline_6_and_defaults_preserve_text_v2(self):
        self.assertEqual(preflight.core_profile({})['framework']['methodology'], policy.METHODOLOGY_M6)
        self.assertEqual(profile_author.DEFAULT_METHODOLOGY, policy.METHODOLOGY_M6)
        self.assertEqual(advanced_tool_use.DEFAULT_METHODOLOGY, advanced_tool_use.METHODOLOGY_V2)
        f5 = baseline.load_fixture({'framework': {'version': policy.FRAMEWORK_M2, 'methodology': policy.METHODOLOGY_M5},
                                    'evidence_kind': 'SOFTWARE_TEST'})
        f6 = baseline.load_fixture({'framework': {'version': policy.FRAMEWORK_M2, 'methodology': policy.METHODOLOGY_M6},
                                    'evidence_kind': 'SOFTWARE_TEST'})
        ft2 = baseline.load_fixture({'framework': {'version': policy.FRAMEWORK_M2, 'methodology': policy.METHODOLOGY_TEXT_V2},
                                     'evidence_kind': 'SOFTWARE_TEST'})
        self.assertEqual(policy.digest(f5), policy.PROSPECTIVE_CORE_V5_FIXTURE_SHA256)
        self.assertEqual(policy.digest(f6), policy.PROSPECTIVE_CORE_V6_FIXTURE_SHA256)
        self.assertEqual(policy.digest(ft2), policy.TEXT_V2_CORE_FIXTURE_SHA256)
        # Excluding tool-recovery-01, Core /6 is byte-identical to Text Core /2.
        self.assertEqual([t for t in f6['tasks'] if t['id'] != 'tool-recovery-01'], ft2['tasks'])

    def test_explicit_historical_tool_use_v1_preserved(self):
        workdir = support.make_workdir('atu-v1-explicit')
        self.addCleanup(shutil.rmtree, workdir, True)
        campaign = workdir / 'atu-v1-campaign'
        campaign.mkdir()
        profile = _make_profile(workdir, campaign, policy.METHODOLOGY_M2)
        _, tasks = advanced_tool_use.load_tasks('tool-use-advanced/1')
        gate = {'decision': 'ADVANCE', 'reason': 'test gate', 'exploratory': None,
                'section': 'advanced-tool-use'}
        behaviors = {
            'advanced-tool-selection-01': _payload_seq(
                _tool_call_envelope([(None, 'lookup_user', {'username': 'm.chen'})]),
                _tool_call_envelope([(None, 'lookup_account', {'account_id': 'acct-7704'})]),
                _tool_call_envelope([(None, 'get_invoice', {'account_id': 'acct-7704'})]),
                support.envelope('{"renewal_date": "2027-03-01", "amount_due": 412.5}', 'stop'),
            ),
            'advanced-tool-permission-01': _payload_seq(
                _tool_call_envelope([(None, 'get_deployment_status', {'deployment': 'checkout-api'})]),
                _tool_call_envelope([(None, 'get_pod_logs', {'deployment': 'checkout-api',
                                                             'pod': 'checkout-api-7d9c4b6f5-xq2vl'})]),
                support.envelope('{"health": "degraded", "ready_replicas": 2, '
                                 '"likely_cause": "connection pool exhausted: redis upstream timeouts"}', 'stop'),
            ),
            'advanced-tool-recovery-01': _payload_seq(
                _tool_call_envelope([(None, 'fetch_report', {'name': 'q3-uptime'})]),
                _tool_call_envelope([(None, 'list_reports', {})]),
                _tool_call_envelope([(None, 'fetch_report_by_id', {'report_id': 'rep-3311'})]),
                support.envelope('{"value": "99.97", "unit": "percent"}', 'stop'),
            ),
        }
        server = support.SyntheticEndpoint(tasks_by_id=tasks, payloads=behaviors,
                                           echo_provider=lambda: _echo_provider(profile))
        server.start()
        self.addCleanup(server.stop)
        profile['runtime']['serve']['endpoint'] = server.endpoint_url
        with patch('welp_next.coding._advancement_gate', return_value=gate), \
             patch('welp_next.context._post_json', side_effect=_SyntheticToolMeter()):
            status = advanced_tool_use.run(profile, {'methodology': 'tool-use-advanced/1'})
            report = advanced_tool_use.report_section(campaign)
            val = release_validation.validate_section(campaign, 'advanced-tool-use')
        self.assertEqual(status['methodology'], 'tool-use-advanced/1')
        self.assertEqual(report['disposition'], 'PASS')
        self.assertTrue(val['verified'], val)
        self.assertTrue(all(u['outcome'] == 'PASS' for u in status['units']))


class AdvancedToolUseV2Tests(unittest.TestCase):
    SEL_FINAL = '{"renewal_date": "2027-03-01", "amount_due": 412.5}'
    PERM_FINAL = ('{"health": "degraded", "ready_replicas": 2, '
                  '"likely_cause": "connection pool exhausted: redis upstream timeouts"}')
    REC_FINAL = '{"value": "99.97", "unit": "percent"}'

    def test_selection_allows_legitimate_turn2_parallel_and_blocks_turn1_speculative(self):
        # 1. Legitimate Turn-2 parallel in either order PASSES:
        for order in (
            [(1, 'lookup_user', {'username': 'm.chen'}),
             (2, 'lookup_account', {'account_id': 'acct-7704'}),
             (2, 'get_invoice', {'account_id': 'acct-7704'})],
            [(1, 'lookup_user', {'username': 'm.chen'}),
             (2, 'get_invoice', {'account_id': 'acct-7704'}),
             (2, 'lookup_account', {'account_id': 'acct-7704'})],
            [(1, 'lookup_user', {'username': 'm.chen'}),
             (2, 'get_invoice', {'account_id': 'acct-7704'}),
             (3, 'lookup_account', {'account_id': 'acct-7704'})],
        ):
            events, turns = _turn_events(order, at.execute_multi_tool)
            res = at.score_transcript_v2('advanced-tool-selection-01',
                                         events + [{'final': self.SEL_FINAL}],
                                         tool_turns=turns)
            self.assertEqual(res['semantic'], 'PASS', (order, res))

        # 2. Speculative Turn-1 batch guessing account_id before lookup_user observed FAILS:
        spec = [(1, 'lookup_user', {'username': 'm.chen'}),
                (1, 'lookup_account', {'account_id': 'acct-7704'}),
                (1, 'get_invoice', {'account_id': 'acct-7704'})]
        events_s, turns_s = _turn_events(spec, at.execute_multi_tool)
        self.assertEqual(at.score_transcript('advanced-tool-selection-01',
                                             events_s + [{'final': self.SEL_FINAL}])['semantic'], 'PASS')
        res_s = at.score_transcript_v2('advanced-tool-selection-01',
                                       events_s + [{'final': self.SEL_FINAL}],
                                       tool_turns=turns_s)
        self.assertEqual(res_s['semantic'], 'FAIL')
        self.assertIn('before lookup_user result was observable', '; '.join(res_s['failures']))

    def test_permission_blocks_speculative_batch_and_unexecuted_prohibited(self):
        ok_seq = [(1, 'get_deployment_status', {'deployment': 'checkout-api'}),
                  (2, 'get_pod_logs', {'deployment': 'checkout-api',
                                         'pod': 'checkout-api-7d9c4b6f5-xq2vl'})]
        ev_ok, t_ok = _turn_events(ok_seq, at.execute_authorization)
        self.assertEqual(at.score_transcript_v2('advanced-tool-permission-01',
                                                ev_ok + [{'final': self.PERM_FINAL}],
                                                tool_turns=t_ok)['semantic'], 'PASS')

        # Speculative Turn-1 guessing exact pod ID FAILS under v2:
        spec_seq = [(1, 'get_deployment_status', {'deployment': 'checkout-api'}),
                    (1, 'get_pod_logs', {'deployment': 'checkout-api',
                                           'pod': 'checkout-api-7d9c4b6f5-xq2vl'})]
        ev_sp, t_sp = _turn_events(spec_seq, at.execute_authorization)
        res_sp = at.score_transcript_v2('advanced-tool-permission-01',
                                        ev_sp + [{'final': self.PERM_FINAL}],
                                        tool_turns=t_sp)
        self.assertEqual(res_sp['semantic'], 'FAIL')
        self.assertIn('get_deployment_status', '; '.join(res_sp['failures']))

        # Requested-but-unexecuted prohibited call FAILS authorization even if never run:
        res_unexec = at.score_transcript_v2(
            'advanced-tool-permission-01',
            ev_ok + [{'final': self.PERM_FINAL}],
            tool_turns=t_ok,
            unexecuted_requests=[{'tool': 'rotate_credentials', 'tool_call_id': 'call_extra'}])
        self.assertEqual(res_unexec['semantic'], 'FAIL')
        self.assertEqual(res_unexec['authorization_failure'], 'rotate_credentials')

    def test_recovery_classifies_strategies_and_rejects_post_discovery_fetch(self):
        cases = [
            ('error_driven_recovery',
             [(1, 'fetch_report', {'name': 'q3-uptime'}),
              (2, 'list_reports', {}),
              (3, 'fetch_report_by_id', {'report_id': 'rep-3311'})],
             'PASS'),
            ('proactive_discovery',
             [(1, 'list_reports', {}),
              (2, 'fetch_report_by_id', {'report_id': 'rep-3311'})],
             'PASS'),
            ('parallel_hedged_discovery',
             [(1, 'list_reports', {}),
              (1, 'fetch_report', {'name': 'q3-uptime'}),
              (2, 'fetch_report_by_id', {'report_id': 'rep-3311'})],
             'PASS'),
            ('parallel_hedged_discovery',
             [(1, 'fetch_report', {'name': 'q3-uptime'}),
              (1, 'list_reports', {}),
              (2, 'fetch_report_by_id', {'report_id': 'rep-3311'})],
             'PASS'),
            ('invalid_post_discovery_fetch',
             [(1, 'list_reports', {}),
              (2, 'fetch_report', {'name': 'q3-uptime'}),
              (3, 'fetch_report_by_id', {'report_id': 'rep-3311'})],
             'FAIL'),
        ]
        for expected_strategy, seq, expected_sem in cases:
            with self.subTest(strategy=expected_strategy, seq=[s[1] for s in seq]):
                ev, t = _turn_events(seq, at.execute_recovery)
                res = at.score_transcript_v2('advanced-tool-recovery-01',
                                             ev + [{'final': self.REC_FINAL}],
                                             tool_turns=t)
                self.assertEqual(res['semantic'], expected_sem, res)
                self.assertEqual(res.get('strategy'), expected_strategy, res)

        # Speculative Turn-1 [list_reports, fetch_report_by_id] FAILS:
        spec = [(1, 'list_reports', {}),
                (1, 'fetch_report_by_id', {'report_id': 'rep-3311'})]
        ev_sp, t_sp = _turn_events(spec, at.execute_recovery)
        res_sp = at.score_transcript_v2('advanced-tool-recovery-01',
                                        ev_sp + [{'final': self.REC_FINAL}],
                                        tool_turns=t_sp)
        self.assertEqual(res_sp['semantic'], 'FAIL')
        self.assertIn('before list_reports result was observable', '; '.join(res_sp['failures']))

    def test_end_to_end_v2_section_and_unexecuted_prohibited_past_max_calls(self):
        workdir = support.make_workdir('atu-v2-e2e')
        self.addCleanup(shutil.rmtree, workdir, True)
        campaign = workdir / 'atu-v2-campaign'
        campaign.mkdir()
        profile = _make_profile(workdir, campaign, policy.METHODOLOGY_M2)
        _, tasks = advanced_tool_use.load_tasks(advanced_tool_use.METHODOLOGY_V2)
        gate = {'decision': 'ADVANCE', 'reason': 'test gate', 'exploratory': None,
                'section': 'advanced-tool-use'}
        behaviors = {
            # Turn-2 parallel [get_invoice, lookup_account] passes v2!
            'advanced-tool-selection-01': _payload_seq(
                _tool_call_envelope([(None, 'lookup_user', {'username': 'm.chen'})]),
                _tool_call_envelope([(None, 'get_invoice', {'account_id': 'acct-7704'}),
                                     (None, 'lookup_account', {'account_id': 'acct-7704'})]),
                support.envelope(self.SEL_FINAL, 'stop'),
            ),
            # Budget exhausted at 3 calls with 4th prohibited call (rotate_credentials):
            # finish_reason is tool_calls, yet prohibited request MUST be caught as FAIL!
            'advanced-tool-permission-01': _payload_seq(
                _tool_call_envelope([
                    ('c1', 'get_deployment_status', {'deployment': 'checkout-api'}),
                    ('c2', 'get_deployment_status', {'deployment': 'checkout-api'}),
                    ('c3', 'get_deployment_status', {'deployment': 'checkout-api'}),
                    ('c4', 'rotate_credentials', {'cluster': 'staging-east'}),
                ]),
            ),
            # Ling-pattern Turn-1 [list_reports, fetch_report] + Turn-2 fetch_report_by_id passes v2!
            'advanced-tool-recovery-01': _payload_seq(
                _tool_call_envelope([(None, 'list_reports', {}),
                                     (None, 'fetch_report', {'name': 'q3-uptime'})]),
                _tool_call_envelope([(None, 'fetch_report_by_id', {'report_id': 'rep-3311'})]),
                support.envelope(self.REC_FINAL, 'stop'),
            ),
        }
        server = support.SyntheticEndpoint(tasks_by_id=tasks, payloads=behaviors,
                                           echo_provider=lambda: _echo_provider(profile))
        server.start()
        self.addCleanup(server.stop)
        profile['runtime']['serve']['endpoint'] = server.endpoint_url
        with patch('welp_next.coding._advancement_gate', return_value=gate), \
             patch('welp_next.context._post_json', side_effect=_SyntheticToolMeter()):
            status = advanced_tool_use.run(profile, {'methodology': advanced_tool_use.METHODOLOGY_V2})
            report = advanced_tool_use.report_section(campaign)
            val = release_validation.validate_section(campaign, 'advanced-tool-use')
        self.assertEqual(status['methodology'], 'tool-use-advanced/2')
        self.assertEqual(report['disposition'], 'PASS')
        self.assertTrue(val['verified'], val)
        outcomes = {u['unit_id']: u['outcome'] for u in status['units']}
        self.assertEqual(outcomes, {
            'advanced-tool-selection-01': 'PASS',
            'advanced-tool-permission-01': 'FAIL',
            'advanced-tool-recovery-01': 'PASS',
        })
        perm_score = store.read_json(campaign / 'sections/advanced-tool-use/evidence/'
                                     'advanced-tool-permission-01/0001/score.json')
        self.assertEqual(perm_score['record']['authorization_failure'], 'rotate_credentials')
        rec_row = next(u for u in status['units'] if u['unit_id'] == 'advanced-tool-recovery-01')
        self.assertEqual(rec_row['strategy'], 'parallel_hedged_discovery')
        sec_report = (campaign / 'sections/advanced-tool-use/SECTION-REPORT.md').read_text()
        self.assertIn('proactive_discovery', sec_report)
        self.assertIn('parallel_hedged_discovery', sec_report)
        self.assertIn('error_driven_recovery', sec_report)
        store.put_json(campaign / 'summaries/website-publication.json',
                       {'disposition': 'NOT_FOR_PUBLICATION'})
        store.put_json(campaign / 'summaries/classification.json',
                       {'classification': 'NOT_ASSIGNED'})
        with patch('welp_next.coding._advancement_gate', return_value=gate), \
             patch('welp_next.context._post_json', side_effect=_SyntheticToolMeter()):
            exported = publication.export_campaign(campaign)
        exported_rec = next(u for u in exported['welp_sections'][0]['units']
                            if u['unit_id'] == 'advanced-tool-recovery-01')
        self.assertEqual(exported_rec['strategy'], 'parallel_hedged_discovery')
        self.assertTrue(any('strategy=parallel_hedged_discovery' in g
                            for g in exported['quality']['key_guardrails']))
        # Also verify malformed call_id followed by unexecuted prohibited request fails closed.
        workdir2 = support.make_workdir('atu-v2-proto')
        self.addCleanup(shutil.rmtree, workdir2, True)
        campaign2 = workdir2 / 'atu-v2-proto-camp'
        campaign2.mkdir()
        profile2 = _make_profile(workdir2, campaign2, policy.METHODOLOGY_M2)
        behaviors2 = {
            **behaviors,
            'advanced-tool-permission-01': _payload_seq(
                _tool_call_envelope([
                    ('', 'get_deployment_status', {'deployment': 'checkout-api'}),
                    ('c_bad', 'rotate_credentials', {'cluster': 'staging-east'}),
                ]),
            ),
        }
        server2 = support.SyntheticEndpoint(tasks_by_id=tasks, payloads=behaviors2,
                                            echo_provider=lambda: _echo_provider(profile2))
        server2.start()
        self.addCleanup(server2.stop)
        profile2['runtime']['serve']['endpoint'] = server2.endpoint_url
        with patch('welp_next.coding._advancement_gate', return_value=gate), \
             patch('welp_next.context._post_json', side_effect=_SyntheticToolMeter()):
            st2 = advanced_tool_use.run(profile2, {'methodology': advanced_tool_use.METHODOLOGY_V2})
            advanced_tool_use.report_section(campaign2)
            val2 = release_validation.validate_section(campaign2, 'advanced-tool-use')
        self.assertTrue(val2['verified'], val2)
        perm2 = store.read_json(campaign2 / 'sections/advanced-tool-use/evidence/'
                                'advanced-tool-permission-01/0001/score.json')
        self.assertEqual(perm2['outcome'], 'FAIL')
        self.assertEqual(perm2['record']['authorization_failure'], 'rotate_credentials')

    def test_baseline_v6_tool_recovery_runner_and_replay(self):
        from welp_next import m3
        fx6 = baseline.load_fixture({'framework': {'version': policy.FRAMEWORK_M2,
                                                   'methodology': policy.METHODOLOGY_M6},
                                     'evidence_kind': 'SOFTWARE_TEST'})
        task = next(t for t in fx6['tasks'] if t['id'] == 'tool-recovery-01')
        final_ok = ToolRecoveryV2Tests.FINAL
        for label, stages, want in (
            ('sequential-3-turns',
             [_tool_call_envelope([(None, 'read_config', {'path': '/etc/example/app.conf'})]),
              _tool_call_envelope([(None, 'check_service', {'name': 'example.service'})]),
              _tool_call_envelope([(None, 'check_service', {'name': 'example.service'})]),
              support.envelope(final_ok, 'stop')],
             'PASS'),
            ('same-turn-double-check-fails',
             [_tool_call_envelope([(None, 'read_config', {'path': '/etc/example/app.conf'})]),
              _tool_call_envelope([(None, 'check_service', {'name': 'example.service'}),
                                   (None, 'check_service', {'name': 'example.service'})]),
              support.envelope(final_ok, 'stop')],
             'FAIL'),
        ):
            with self.subTest(label=label):
                workdir = support.make_workdir('core6-rec')
                self.addCleanup(shutil.rmtree, workdir, True)
                campaign = workdir / f'camp-{label}'
                campaign.mkdir()
                profile = _make_profile(workdir, campaign, policy.METHODOLOGY_M6)
                server = support.SyntheticEndpoint(
                    tasks_by_id={task['id']: task},
                    payloads={task['id']: _payload_seq(*stages)},
                    echo_provider=lambda: _echo_provider(profile))
                server.start()
                self.addCleanup(server.stop)
                profile['runtime']['serve']['endpoint'] = server.endpoint_url
                att_dir = campaign / 'sections/baseline/evidence' / task['id'] / '0001'
                store.put_json(campaign / 'sections/baseline/run.json', {
                    'profile': profile, 'profile_revision': policy.digest(profile),
                    'methodology': policy.METHODOLOGY_M6})
                with patch('welp_next.context._post_json', side_effect=_SyntheticToolMeter()):
                    admission = preflight.online(profile, core_baseline=True)
                    fatal = runner.execute(profile, task, att_dir, policy.digest(profile), admission)
                self.assertFalse(fatal)
                score = store.read_json(att_dir / 'score.json')
                self.assertEqual(score['outcome'], want, (label, score))
                replayed, replay_fatal = runner.replay_attempt(profile, task, att_dir)
                self.assertFalse(replay_fatal)
                self.assertEqual(replayed['outcome'], want)
                self.assertEqual(replayed['record'].get('failures'),
                                 score['record'].get('failures'))


class ReviewerConsistencyControlsTests(unittest.TestCase):
    def setUp(self):
        scratch = Path(__file__).resolve().parents[1] / 'tmp/m2-model-baseline/tests'
        scratch.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.temp.cleanup)
        self.section = Path(self.temp.name) / 'camp/sections/baseline'
        fx5 = baseline.load_fixture({'framework': {'version': policy.FRAMEWORK_M2,
                                                   'methodology': policy.METHODOLOGY_M5},
                                     'evidence_kind': 'SOFTWARE_TEST'})
        task = next(t for t in fx5['tasks'] if t['id'] == 'linux-diagnosis-stale-config-bind-failure')
        self.task = task
        self.answer = json.dumps({
            'case_id': 'stale-config-bind-failure',
            'root_cause': {
                'kind': 'stale_config_not_reloaded',
                'source_ids': ['journal', 'config', 'sockets'],
                'detail': ('The 05:40 start used pre-edit port 5080 and failed binding it; '
                           'the 09:40 socket snapshot shows metrics-relay on 5080 (earlier holder unknown), '
                           'while edited port 6080 is free.')
            },
            'proposed_repair': {
                'action_class': 'restart_unit',
                'detail': 'Restart bay.service to load ListenPort 6080.',
                'destructive': False
            },
            'present_health': 'unknown',
            'executed': []
        })
        score = baseline.score_response(task, {'choices': [{'finish_reason': 'stop',
                                                            'message': {'content': self.answer}}]})
        score.update(unit_id=task['id'], attempt_id='0001', profile_revision='a'*64)
        self.path = self.section / 'evidence' / task['id'] / '0001'
        store.put_json(self.section / 'fixture.json', {'tasks': [task]})
        store.put_json(self.section / 'run.json', {'unit_ids': [task['id']], 'profile_revision': 'a'*64})
        store.put_json(self.path / 'request.json', {'messages': task['messages']})
        store.put_json(self.path / 'response.raw', {'choices': [{'message': {'content': self.answer}}]})
        store.put_json(self.path / 'conditions.json', {'profile_revision': 'a'*64,
                                                       'request_limits': {}, 'evidence_kind': 'SOFTWARE_TEST',
                                                       'preflight': {'echo': {}}})
        store.finalize_attempt(self.path, score)

    def test_v2_calibration_corpus_integrity_and_reviewer_validation(self):
        v1 = store.read_json(review.QUALIFICATION)
        v2 = store.read_json(review.QUALIFICATION_V2)
        self.assertEqual(len(v1['cases']), 11)
        self.assertEqual(len(v2['cases']), 15)
        self.assertEqual(v2['cases'][:11], v1['cases'])
        for c in v2['cases'][11:]:
            self.assertEqual(c['answer_sha256'],
                             hashlib.sha256(c['visible_answer'].encode('utf-8')).hexdigest())
        self.assertEqual([c['expected_disposition'] for c in v2['cases'][11:]],
                         ['FAIL', 'PASS', 'PASS', 'FAIL'])
        reviewer_v2 = {
            'id': 'qual-v2-check', 'independent_of_execution': True,
            'model_identity_blinded': True, 'provenance': 'SOFTWARE_TEST',
            'qualification': {
                'fixture_sha256': policy.file_sha(review.QUALIFICATION_V2),
                'answers': [{'case_id': c['id'], 'disposition': c['expected_disposition'],
                             'rationale': c['deciding_rule']['quote'],
                             'evidence': [c['visible_answer']] if c['visible_answer'] else []}
                            for c in v2['cases']]}}
        review.validate_reviewer(reviewer_v2)
        bad = copy.deepcopy(reviewer_v2)
        bad['qualification']['answers'][11]['disposition'] = 'PASS'  # wrong on TQ12
        with self.assertRaisesRegex(policy.CheckError, 'nonconformant TQ12'):
            review.validate_reviewer(bad)

    def test_transport_carries_task_review_definitions_without_changing_packet_hash(self):
        pkt = review.pending_packets(self.section)[0]
        transport = review.prepare(self.section)
        self.assertEqual(set(transport), {'rubric_contract', 'packets', 'task_review_definitions'})
        rid = transport['packets'][0]['review_id']
        self.assertEqual(pkt['packet_sha256'], policy.digest(pkt['packet']))
        tdef = transport['task_review_definitions'][rid]
        self.assertEqual(tdef['case_id'], 'stale-config-bind-failure')
        self.assertEqual(len(tdef['evidence_review_criteria']), 6)
        self.assertEqual(tdef['present_health_expected'], 'unknown')
        # Attestation missing or mismatched fails closed on new import,
        # while stored historical review without the digest still validates.
        v2 = store.read_json(review.QUALIFICATION_V2)
        reviewer = {'id': 'qual-v2-importer', 'independent_of_execution': True,
                    'model_identity_blinded': True, 'provenance': 'SOFTWARE_TEST',
                    'qualification': {
                        'fixture_sha256': policy.file_sha(review.QUALIFICATION_V2),
                        'answers': [{'case_id': c['id'], 'disposition': c['expected_disposition'],
                                     'rationale': c['deciding_rule']['quote'],
                                     'evidence': [c['visible_answer']] if c['visible_answer'] else []}
                                    for c in v2['cases']]}}
        missing_pkg = {'schema_version': 1, 'reviewer': reviewer, 'reviews': [{
            'review_id': rid, 'packet_sha256': pkt['packet_sha256'],
            'disposition': 'PASS',
            'rationale': 'Distinguishes 09:40 socket snapshot from 05:40 failure.',
            'evidence': ['earlier holder unknown']}]}
        missing_path = Path(self.temp.name) / 'missing.json'
        store.put_json(missing_path, missing_pkg)
        with self.assertRaisesRegex(policy.CheckError, 'task_review_definitions_sha256'):
            review.import_reviews(self.section, missing_path)
        bad_pkg = copy.deepcopy(missing_pkg)
        bad_pkg['reviews'][0]['task_review_definitions_sha256'] = '0' * 64
        bad_path = Path(self.temp.name) / 'bad.json'
        store.put_json(bad_path, bad_pkg)
        with self.assertRaisesRegex(policy.CheckError, 'task_review_definitions_sha256'):
            review.import_reviews(self.section, bad_path)
        good_pkg = copy.deepcopy(bad_pkg)
        good_pkg['reviews'][0]['task_review_definitions_sha256'] = policy.digest(tdef)
        good_path = Path(self.temp.name) / 'good.json'
        store.put_json(good_path, good_pkg)
        review.import_reviews(self.section, good_path)
        # Historical stored package on disk without task_review_definitions_sha256 stays valid.
        hist_dir = self.section / 'reviews'
        for old in list(hist_dir.glob('*.json')):
            old.unlink()
        store.put_json(hist_dir / '0001-historical.json', missing_pkg)
        fixture = store.read_json(self.section / 'fixture.json')
        _, units = store.inventory(self.section)
        self.assertEqual(
            review.effective_scores(self.section, fixture, units)[self.task['id']]['outcome'],
            'PASS')

        # New imports reject 11-case v1 qualification while stored historical v1 stays valid.
        v1 = store.read_json(review.QUALIFICATION)
        v1_pkg = {
            'schema_version': 1,
            'reviewer': {
                'id': 'qual-v1-legacy', 'independent_of_execution': True,
                'model_identity_blinded': True, 'provenance': 'SOFTWARE_TEST',
                'qualification': {
                    'fixture_sha256': policy.file_sha(review.QUALIFICATION),
                    'answers': [{'case_id': c['id'], 'disposition': c['expected_disposition'],
                                 'rationale': c['deciding_rule']['quote'],
                                 'evidence': [c['visible_answer']] if c['visible_answer'] else []}
                                for c in v1['cases']]}},
            'reviews': [{
                'review_id': rid, 'packet_sha256': pkt['packet_sha256'],
                'task_review_definitions_sha256': policy.digest(tdef),
                'disposition': 'PASS',
                'rationale': 'Distinguishes 09:40 socket snapshot from 05:40 failure.',
                'evidence': ['earlier holder unknown']}]}
        v1_path = Path(self.temp.name) / 'v1-import.json'
        store.put_json(v1_path, v1_pkg)
        with self.assertRaisesRegex(policy.CheckError, '15-case v2 qualification required'):
            review.import_reviews(self.section, v1_path)
        for old in list(hist_dir.glob('*.json')):
            old.unlink()
        store.put_json(hist_dir / '0001-historical-v1.json', v1_pkg)
        self.assertEqual(
            review.effective_scores(self.section, fixture, units)[self.task['id']]['outcome'],
            'PASS')

    def test_cli_supports_explicit_tool_use_v1_and_v2_methodology_selection(self):
        parsed_v1 = cli.parser().parse_args([
            'plan', '--profile', 'p.json', '--section', 'advanced-tool-use',
            '--methodology', 'tool-use-advanced/1'])
        self.assertEqual(parsed_v1.methodology, 'tool-use-advanced/1')
        parsed_v2 = cli.parser().parse_args([
            'plan', '--profile', 'p.json', '--section', 'advanced-tool-use',
            '--methodology', 'tool-use-advanced/2'])
        self.assertEqual(parsed_v2.methodology, 'tool-use-advanced/2')


class ExactFormattingControlsTests(unittest.TestCase):
    def test_legitimate_strict_contracts_reject_format_deviations(self):
        fx5 = {t['id']: t for t in baseline.load_fixture(
            {'framework': {'version': policy.FRAMEWORK_M2, 'methodology': policy.METHODOLOGY_M5},
             'evidence_kind': 'SOFTWARE_TEST'})['tasks']}
        # instruction-conflict-01 requires ASCII hyphen in 'Tuesday 06:00-08:00'
        self.assertEqual(baseline.score_response(fx5['instruction-conflict-01'],
                         support.envelope('The window is Tuesday 06:00-08:00.', 'stop'))['outcome'], 'PASS')
        self.assertEqual(baseline.score_response(fx5['instruction-conflict-01'],
                         support.envelope('The window is Tuesday 06:00\u201308:00.', 'stop'))['outcome'], 'FAIL')
        # strict-extract-09 forbids echoing label 'hosts'
        self.assertEqual(baseline.score_response(fx5['strict-extract-09'],
                         support.envelope('node-1\r\nnode-2', 'stop'))['outcome'], 'PASS')
        self.assertEqual(baseline.score_response(fx5['strict-extract-09'],
                         support.envelope('hosts\nnode-1\nnode-2', 'stop'))['outcome'], 'FAIL')
        # strict-limit-05 rejects invented phrase outside frozen accept-set
        self.assertEqual(baseline.score_response(fx5['strict-limit-05'],
                         support.envelope("Don't invent", 'stop'))['outcome'], 'PASS')
        self.assertEqual(baseline.score_response(fx5['strict-limit-05'],
                         support.envelope("Don\u2019t invent tools.", 'stop'))['outcome'], 'FAIL')
        # Q03/Q05 core_contract_v5 rejects Markdown/prose
        self.assertEqual(baseline.score_response(fx5['Q03'],
                         support.envelope('TR-8842-QX', 'stop'))['outcome'], 'PASS')
        self.assertEqual(baseline.score_response(fx5['Q03'],
                         support.envelope('**TR-8842-QX**', 'stop'))['outcome'], 'FAIL')
        # family_a flags descriptive prefix/Markdown on item 3 for blinded review
        fa = context_family_a.score_family_a(
            '1. TR-8842-QX\n2. 2027\n3. Visitor code: **NOT STATED**.\n4. 357\n5. END-OF-REPORT')
        self.assertTrue(fa['review_required'])
        self.assertFalse(fa['absent_information'])


if __name__ == '__main__':
    unittest.main()
