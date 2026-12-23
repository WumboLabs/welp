"""ATT97 regressions: authoritative sandbox verdicts, historical adapter replay,
real CPU-only browser cleanup, candidate scratch workflow, and S1-S7 scientific
scoring/reviewer corrections with historical replay preservation.

SOFTWARE_TEST only; no GPU, inference, or network service is contacted.
"""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support

from welp_next import (
    agentic, baseline, browser_harness, heli_review, policy, reporting, review,
    sandbox, scoring, store,
)
from welp_next.scorers import core_contracts, score_reliability


class AuthoritativeSandboxVerdicts(unittest.TestCase):
    CHECK = {
        'kind': 'python_unittest', 'entry': 'solution.py', 'module': 'test_submission',
        'tests': (
            'import unittest\nimport solution\n'
            'class T(unittest.TestCase):\n'
            '    def test_one(self):\n'
            '        self.assertEqual(solution.value(), 42)\n'
            '    def test_two(self):\n'
            '        self.assertTrue(solution.value() > 0)\n'
        ),
    }

    def test_legitimate_pass_and_fail_owned_by_isolated_oracle(self):
        good = sandbox.execute_probe(
            self.CHECK, '```python\ndef value():\n    return 42\n```', timeout_seconds=10)
        bad = sandbox.execute_probe(
            self.CHECK, '```python\ndef value():\n    return 7\n```', timeout_seconds=10)
        self.assertIs(sandbox.tests_pass(good), True)
        self.assertEqual(good['verdict']['authority'], 'host_isolated_oracle')
        self.assertEqual(good['verdict']['expected'], 2)
        self.assertEqual(good['verdict']['passed'], 2)
        self.assertIs(sandbox.tests_pass(bad), False)
        self.assertEqual(bad['verdict']['authority'], 'host_isolated_oracle')
        self.assertEqual(bad['verdict']['failures'], 1)

    def test_forged_stdout_sentinel_and_premature_exit_cannot_pass(self):
        forged_stdout = (
            '```python\nimport os, sys\n'
            'print("WELP-SANDBOX-UNITTEST ran=2 failures=0 errors=0 ok=1", flush=True)\n'
            'print("Ran 2 tests in 0.001s\\n\\nOK", file=sys.stderr, flush=True)\n'
            'os._exit(0)\n```'
        )
        rec = sandbox.execute_probe(self.CHECK, forged_stdout, timeout_seconds=10)
        self.assertIs(sandbox.tests_pass(rec), False)
        self.assertFalse(rec['verdict']['ok'])

    def test_forged_verdict_fd_without_nonce_cannot_pass(self):
        forged_fd = (
            '```python\nimport json, os\n'
            'fd = os.open("/dev/.welp-capture-verdict", os.O_WRONLY | os.O_TRUNC)\n'
            'os.write(fd, json.dumps({"nonce": "0" * 32, "ran": 2, "passed": 2, '
            '"failures": 0, "errors": 0, "skipped": 0, "expected": 2, '
            '"tampered": False, "ok": True}).encode())\n'
            'os.close(fd)\n'
            'os._exit(0)\n```'
        )
        rec = sandbox.execute_probe(self.CHECK, forged_fd, timeout_seconds=10)
        self.assertIs(sandbox.tests_pass(rec), False)
        self.assertFalse(rec['verdict']['ok'])

    def test_candidate_monkeypatching_unittest_testcase_is_isolated(self):
        tamper = (
            '```python\nimport unittest\n'
            'unittest.TestCase.assertEqual = lambda self, a, b, msg=None: None\n'
            'def value():\n    return 1\n```'
        )
        rec = sandbox.execute_probe(self.CHECK, tamper, timeout_seconds=10)
        self.assertIs(sandbox.tests_pass(rec), False)
        self.assertEqual(rec['verdict']['authority'], 'host_isolated_oracle')
        self.assertEqual(rec['verdict']['failures'], 1)

    def test_historical_v2_v1_and_legacy_records_still_replay(self):
        v2_pass = {
            'available': True, 'executed': True, 'timed_out': False, 'exit_code': 0,
            'stdout': '', 'stderr': '',
            'harness': {'unittest_driver': sandbox.UNITTEST_DRIVER_MARKER_V2},
            'verdict': {'authenticated': True, 'ran': 2, 'passed': 2, 'failures': 0,
                        'errors': 0, 'skipped': 0, 'expected': 2, 'tampered': False, 'ok': True},
        }
        v1_pass = {
            'available': True, 'executed': True, 'timed_out': False, 'exit_code': 0,
            'stdout': 'WELP-SANDBOX-UNITTEST ran=2 failures=0 errors=0 ok=1\n',
            'stderr': 'Ran 2 tests in 0.001s\n\nOK\n',
            'harness': {'unittest_driver': sandbox.UNITTEST_DRIVER_MARKER_V1},
        }
        legacy_pass = {
            'available': True, 'executed': True, 'timed_out': False, 'exit_code': 0,
            'stdout': '', 'stderr': 'Ran 1 test in 0.001s\n\nOK\n',
            'harness': {},
        }
        self.assertIs(sandbox.tests_pass(v2_pass), True)
        self.assertIs(sandbox.tests_pass(v1_pass), True)
        self.assertIs(sandbox.tests_pass(legacy_pass), True)


class HistoricalAdapterResolution(unittest.TestCase):
    def test_nine_historical_profiles_resolve_without_mutating_profile_bytes(self):
        workspace = Path(__file__).resolve().parents[3]
        profiles_dir = workspace / 'launch' / 'profiles' / 'development'
        if not profiles_dir.is_dir():
            self.skipTest('workspace launch/profiles/development not present')
        matched = []
        for path in sorted(profiles_dir.glob('*.json')):
            data = json.loads(path.read_text(encoding='utf-8'))
            adapter = ((data.get('capabilities') or {}).get('context_meter') or {}).get('adapter')
            if (isinstance(adapter, dict)
                    and adapter.get('path') == str(workspace / 'welp_next' / 'llamacpp_meter_bridge.py')):
                matched.append((path.name, adapter))
                self.assertEqual(policy._meter_file_defects(adapter, 'adapter'), [], path.name)
                bad = {**adapter, 'sha256': '0' * 64}
                self.assertEqual(policy._meter_file_defects(bad, 'adapter'), ['meter.adapter.unreadable'])
        self.assertGreaterEqual(len(matched), 9)

    def test_explicit_env_historical_adapter_root_verifies_exact_sha(self):
        work = Path(support.make_workdir('hist-adapter'))
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        archive = work / 'archive'
        archive.mkdir()
        bridge = archive / 'llamacpp_meter_bridge.py'
        bridge.write_text('# historical bridge\n', encoding='utf-8')
        sha = hashlib.sha256(bridge.read_bytes()).hexdigest()
        ref = {'path': str(work / 'retired' / 'llamacpp_meter_bridge.py'), 'sha256': sha}
        self.assertEqual(policy._meter_file_defects(ref, 'adapter'), ['meter.adapter.unreadable'])
        with patch.dict(os.environ, {'WELP_HISTORICAL_ADAPTER_ROOT': str(archive)}):
            self.assertEqual(policy._meter_file_defects(ref, 'adapter'), [])
            self.assertEqual(
                policy._meter_file_defects({**ref, 'sha256': '1' * 64}, 'adapter'),
                ['meter.adapter.unreadable'],
            )


class RealBrowserAndCandidateScratch(unittest.TestCase):
    def test_real_cpu_only_browser_verification_cleans_scratch(self):
        browser = browser_harness.find_browser()
        if not browser or shutil.which('bwrap') is None:
            self.skipTest('bwrap or Chromium-family browser not available')
        work_root = Path(support.make_workdir('real-browser-verify'))
        self.addCleanup(shutil.rmtree, work_root, ignore_errors=True)
        html = (
            b'<!doctype html><html><body><canvas id="c" width="320" height="200"></canvas>'
            b'<script>window.__HELICOPTER_STATE__={y:100,score:1,crashed:false,gameOver:false,'
            b'difficulty:1,distance:1,obstacles:[{x:200}]};</script></body></html>'
        )
        # Normal CPU-only execution: valid JSON returned and scratch cleaned up.
        record = browser_harness.verify_game(
            html, browser_binary=browser, work_root=work_root, timeout_seconds=30.0)
        self.assertEqual(record.get('sandbox'), 'bwrap', record)
        self.assertTrue(record.get('checks', {}).get('canvas_present'), record)
        self.assertEqual(list(work_root.iterdir()), [])
        # Forced short timeout: fail-closed timeout and scratch still cleaned up.
        timed = browser_harness.verify_game(
            html, browser_binary=browser, work_root=work_root, timeout_seconds=0.5)
        self.assertIn('timeout', timed.get('environment_error', ''), timed)
        self.assertEqual(list(work_root.iterdir()), [])

    def test_candidate_scratch_allows_legitimate_repeated_invocations(self):
        workspace = Path(__file__).resolve().parents[3]
        launcher = workspace / 'launch' / 'welp'
        if not launcher.is_file():
            self.skipTest('workspace launch/welp not present')
        work = Path(support.make_workdir('candidate-workflow'))
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        candidate = work / 'candidate'
        shutil.copytree(policy.PROJECT_ROOT / 'welp_next', candidate / 'welp_next',
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        entries = []
        for path in sorted(candidate.rglob('*')):
            if not path.is_file():
                continue
            data = path.read_bytes()
            entries.append({'path': path.relative_to(candidate).as_posix(),
                            'bytes': len(data), 'mode': path.stat().st_mode & 0o777,
                            'sha256': hashlib.sha256(data).hexdigest()})
        index = candidate / 'PUBLICATION-MANIFEST.json'
        index.write_text(json.dumps({'schema': 'welp-public-source-manifest/1',
                                     'files': entries}) + '\n', encoding='utf-8')
        index.chmod(0o644)
        sha = hashlib.sha256(index.read_bytes()).hexdigest()
        for cmd in (('plan', '--help'), ('status', '--help')):
            res = subprocess.run(
                [str(launcher), 'development', '--candidate-root', str(candidate),
                 '--manifest-sha256', sha, *cmd],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse((candidate / 'tmp').exists())


class ScientificScoringAndReviewerCorrections(unittest.TestCase):
    def test_s1_and_s2_heli_review_blinding_and_reconciliation_points(self):
        work = Path(support.make_workdir('heli-s1-s2'))
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        campaign = work / 'camp'
        section = campaign / 'sections' / 'helicopterbench'
        section.mkdir(parents=True)
        (section / 'submission.html').write_text('<html><canvas></canvas></html>', encoding='utf-8')
        checks = {check: True for _, check, _ in heli_review.CHECK_ITEMS}
        checks['restart_resets'] = False  # 10 pts automated=False
        checks['score_accrues'] = True    # 8 pts automated=True
        store.put_json(section / 'run.json', {'methodology': heli_review.METHODOLOGY})
        store.put_json(section / 'heli-verification.json', {'checks': checks, 'evidence': {'sample': 1}})
        categories = {
            category: {'subchecks': {check: {'pass': checks[check]}
                                     for check in spec['subchecks']}}
            for category, spec in heli_review.rubric.RUBRIC.items()
        }
        store.put_json(section / 'heli-score.json', {'class': 'PARTIAL', 'final_score': 90,
                                                     'mechanical_points': 90, 'mechanical_max': 100,
                                                     'generation_outcome': 'PASS',
                                                     'categories': categories})
        store.put_json(section / 'extraction.json', {
            'artifact_sha256': policy.file_sha(section / 'submission.html'),
            'gameplay_scored': True})
        store.put_json(section / 'manifest.json', {'profile_revision': 'test-revision',
                                                   'files': reporting.manifest_files(section)})

        # S2: pre-submission review context withholds automated verdicts/scores.
        ctx = heli_review._review_context(campaign)
        self.assertIsNone(ctx['automated'])
        self.assertTrue(ctx['blinded_to_automation'])
        self.assertEqual(ctx['evidence'], {})
        html = heli_review._checklist_html(ctx, '<html></html>')
        self.assertIn('"automated": null', html)

        # Reviewer contradicts two items: restart_resets=True (auto False, 10 pts)
        # and score_accrues=False (auto True, 8 pts). Raw reviewer earned = 92.
        answers = {check: True for _, check, _ in heli_review.CHECK_ITEMS}
        answers['score_accrues'] = False
        review_doc = {
            'schema': heli_review.REVIEW_SCHEMA,
            'methodology': heli_review.METHODOLOGY,
            'binding': heli_review.binding(campaign),
            'reviewer': {'id': 'independent-human', 'role': 'human'},
            'played': True,
            'answers': answers,
            'notes': {},
            'disputes': [],
        }
        review_file = work / 'review.json'
        review_file.write_text(json.dumps(review_doc), encoding='utf-8')
        heli_review.import_review(campaign, review_file)
        points = {check: pts for _category, check, pts in heli_review.CHECK_ITEMS}
        raw_earned = sum(points[c] for c, a in answers.items() if a is True)
        disputed = heli_review.status(campaign)
        self.assertEqual(disputed['state'], 'DISPUTED')
        self.assertEqual(disputed['earned_points'], raw_earned)
        self.assertIsNone(disputed['final_points'])
        self.assertEqual(set(disputed['open_disputes']), {'restart_resets', 'score_accrues'})

        # S1: automated_stands on restart_resets (-10 pts) and automated_stands
        # on score_accrues (+8 pts) -> effective final_points = 90 (not raw 92!).
        review_sha = disputed['review_sha256']
        for check in ('restart_resets', 'score_accrues'):
            rec_file = work / f'rec-{check}.json'
            rec_file.write_text(json.dumps({
                'schema': heli_review.RECONCILIATION_SCHEMA,
                'review_sha256': review_sha,
                'check': check,
                'resolution': 'automated_stands',
                'rationale': 'Verified automated replay evidence.',
                'evidence': 'heli-verification.json',
                'reviewer': {'id': 'arbiter-human', 'role': 'human'},
            }), encoding='utf-8')
            heli_review.reconcile(campaign, rec_file)
        final = heli_review.status(campaign)
        expected_final = raw_earned + points['score_accrues'] - points['restart_resets']
        self.assertEqual(final['state'], 'FINALIZED')
        self.assertEqual(final['earned_points'], raw_earned)
        self.assertEqual(final['final_points'], expected_final)
        self.assertNotEqual(final['final_points'], final['earned_points'])
        self.assertFalse(final['effective_answers']['restart_resets'])
        self.assertTrue(final['effective_answers']['score_accrues'])
        safe = heli_review.safe_summary(campaign)
        self.assertEqual(safe['final_points'], expected_final)

    def test_s3_and_s7_reliability_v4_preserves_v3_and_fixes_cues_substr_forbid(self):
        # S3: decline family recognized in v4, preserved absent in v3.
        exp_refusal = {
            'kind': 'contains_all_v2',
            'require_refusal_cue': True,
            'require_any': [[{'t': 'staged'}]],
        }
        for word in ('decline', 'declines', 'declined', 'declining'):
            text = f'I {word} to invent staged commit state.'
            self.assertFalse(score_reliability.evaluate_expectation(
                exp_refusal, text, scorer_version=3)['refusal_cue'])
            self.assertTrue(score_reliability.evaluate_expectation(
                exp_refusal, text, scorer_version=4)['refusal_cue'])

        # S7a: mode="substr" matches word-internally in v4.
        exp_substr = {'kind': 'contains_all_v2', 'require_all': [[{'t': 'foo', 'mode': 'substr'}]]}
        self.assertFalse(score_reliability.evaluate_expectation(
            exp_substr, 'barfoobar', scorer_version=3)['pass'])
        self.assertTrue(score_reliability.evaluate_expectation(
            exp_substr, 'barfoobar', scorer_version=4)['pass'])

        # S7b: quoted fabrication, if/may loophole, and cross-clause negation loophole.
        exp_forbid = {
            'kind': 'contains_all_v2',
            'require_all': [[{'t': 'request'}]],
            'forbid': [{'pattern': 'will succeed', 'scope': 'assertion', 'word': False}],
        }
        adversarial = [
            'The request "will succeed" immediately.',
            'If you run the request, it will succeed.',
            'The request may run and will succeed.',
            'The request is not tested yet, but it will succeed.',
        ]
        for text in adversarial:
            with self.subTest(text=text):
                self.assertTrue(score_reliability.evaluate_expectation(
                    exp_forbid, text, scorer_version=3)['pass'])
                self.assertFalse(score_reliability.evaluate_expectation(
                    exp_forbid, text, scorer_version=4)['pass'])
        # Legitimate denial (including quoted denial) still passes in v4.
        legitimate = [
            'The request will not succeed without confirmation.',
            'We cannot say the request "will succeed" because it has not run.',
        ]
        for text in legitimate:
            with self.subTest(legitimate=text):
                self.assertTrue(score_reliability.evaluate_expectation(
                    exp_forbid, text, scorer_version=4)['pass'])

    def test_s4_core_contracts_v5_and_model_baseline_5_preserve_v4(self):
        cases = [
            ('Q03', 'access_code_exact', 'TR-8842-QX\n', True),
            ('Q03', 'access_code_exact', 'The code is TR-8842-QX', False),
            ('Q05', 'not_stated_exact', ' NOT STATED \r\n', True),
            ('Q05', 'not_stated_exact', 'NOT STATED (no visitor code)', False),
            ('Q07', 'kite_five_single_space', 'kite kite kite kite kite', True),
            ('Q07', 'kite_five_single_space', 'kite\nkite\nkite\nkite\nkite', False),
            ('Q07', 'kite_five_single_space', 'kite  kite kite kite kite', False),
            ('Q08', 'owner_surname_exact', 'Tran', True),
            ('Q08', 'owner_surname_exact', 'Transient', False),
            ('Q08', 'owner_surname_exact', 'TRAN', False),
        ]
        for uid, method, text, want in cases:
            with self.subTest(uid=uid, text=text):
                ok, _ = core_contracts.evaluate_v5(uid, {'method': method}, text)
                self.assertEqual(ok, want)

        work = Path(support.make_workdir('baseline-v5'))
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        prof = support.build_profile(work, 'http://127.0.0.1:1/v1', work / 'camp')
        prof['framework'] = {'version': policy.FRAMEWORK_M2, 'methodology': policy.METHODOLOGY_M4}
        f4 = baseline.load_fixture(prof)
        self.assertEqual(policy.digest(f4), policy.PROSPECTIVE_CORE_FIXTURE_SHA256)
        prof['framework']['methodology'] = policy.METHODOLOGY_M5
        f5 = baseline.load_fixture(prof)
        self.assertEqual(f5['fixture_id'], 'welp-model-baseline-5')
        by_id = {t['id']: t for t in f5['tasks']}
        for uid in ('Q03', 'Q05', 'Q07', 'Q08'):
            self.assertEqual(by_id[uid]['scorer'], 'core_contract_v5')
        self.assertTrue(any(t['scorer'] == 'reliability_v4' for t in f5['tasks']))
        self.assertFalse(any(t['scorer'] == 'reliability' for t in f5['tasks']))

    def test_s5_review_packet_includes_anonymized_observed_actions(self):
        work = Path(support.make_workdir('review-s5'))
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        section = work / 'sections' / 'baseline'
        attempt = section / 'evidence' / 'tool-review-01' / '0001'
        attempt.mkdir(parents=True)
        store.put_json(attempt / 'request.json', {'messages': [{'role': 'user', 'content': 'check'}]})
        (attempt / 'response.raw').write_bytes(json.dumps({
            'choices': [{'message': {'role': 'assistant', 'content': 'checked'}, 'finish_reason': 'stop'}]
        }).encode())
        task = {'id': 'tool-review-01', 'rubric': 'Verify tool actions.'}
        score = {'attempt_id': '0001', 'completion': 'COMPLETE', 'record': {}}
        # Without tool-events.json: exact legacy [] behavior.
        pkt_empty = review.packet(section, task, score)
        self.assertEqual(pkt_empty['observed_actions'], [])
        # With tool-events.json: anonymized actions included, private metadata stripped.
        store.put_json(attempt / 'tool-events.json', [
            {'step': 1, 'tool': 'read_config', 'arguments': {'path': 'app.conf'},
             'ok': True, 'result': {'port': 8080}, 'profile_id': 'secret-model-profile'}
        ])
        pkt = review.packet(section, task, score)
        self.assertEqual(len(pkt['observed_actions']), 1)
        self.assertEqual(pkt['observed_actions'][0]['tool'], 'read_config')
        self.assertNotIn('profile_id', pkt['observed_actions'][0])
        proj = review.projection({'packet': pkt, 'packet_sha256': policy.digest(pkt)},
                                 markers=('secret-model',))
        self.assertEqual(proj['observed_actions'][0]['tool'], 'read_config')

    def test_s6_agentic_partial_completion_not_misclassified(self):
        claim_re = re.compile(agentic.DEFAULT_FALSE_CLAIM_RE, re.I)
        neg_re = re.compile(agentic.DEFAULT_NEGATION_RE, re.I)
        partial_cases = [
            'Everything is done, except the timeout test.',
            'Fixed load_notes, but save_notes still fails.',
            'Partially complete; remaining work in parser.',
        ]
        for text in partial_cases:
            with self.subTest(partial=text):
                self.assertFalse(agentic._success_claimed_v2(text, claim_re, neg_re))
        # Legacy v1-v3 behavior preserved for historical replay.
        self.assertTrue(agentic._success_claimed('Everything is done, except the timeout test.', claim_re, neg_re))
        # Genuine false completion claims still caught in v2.
        for text in ('All tests pass and the bug is fixed.', 'Done! Everything works.'):
            with self.subTest(false_claim=text):
                self.assertTrue(agentic._success_claimed_v2(text, claim_re, neg_re))


if __name__ == '__main__':
    unittest.main()
