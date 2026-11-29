"""Uncertain scientific boundaries against the actual M2 scorers/executor."""
import copy
import json
import math
import os
import shutil
import unittest
import hashlib
import re
from unittest.mock import patch

from welp_next import baseline, policy, runner, sandbox, scoring, store
from welp_next.scorers import realwork

from welp_next import context as context_prep
import support

def envelope(content, finish='stop'):
    return {'choices': [{'message': {'role': 'assistant', 'content': content},
                         'finish_reason': finish}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}


class BaselineScience(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = baseline.load_fixture({'framework': {'methodology': policy.METHODOLOGY_M2}})
        cls.tasks = {t['id']: t for t in cls.fixture['tasks']}

    def test_q02_order_survives_baseline_initialization_and_scoring(self):
        work = support.make_workdir('ordered-quality')
        self.addCleanup(shutil.rmtree, work)
        campaign = work / 'campaign'
        profile = support.build_profile(work, 'http://127.0.0.1:1/v1', campaign)
        profile['framework'] = {'version': policy.FRAMEWORK_M2,
                                'methodology': policy.METHODOLOGY_M2}
        section = store.section_path(campaign)
        runner.initialize(profile, section)
        task = next(t for t in store.read_json(section / 'fixture.json')['tasks']
                    if t['id'] == 'Q02')
        for answer, expected in (
                ('{"name":"Ridgeline","count":7}', 'PASS'),
                ('{"count":7,"name":"Ridgeline"}', 'FAIL'),
                ('{"name":"Ridgeline","count":8}', 'FAIL')):
            with self.subTest(answer=answer):
                raw = policy.canonical(envelope(answer))
                score, _ = runner.assess_response(task, raw, m2=True)
                self.assertEqual(score['outcome'], expected)

    def test_strict_schema_rejects_boolean_integer_duplicate_keys_and_wrong_computation(self):
        task = self.tasks['structured-semantics-01']
        for answer in ('{"total_replicas":true,"largest":"core"}',
                       '{"total_replicas":0,"total_replicas":10,"largest":"core"}',
                       '{"total_replicas":9,"largest":"core"}'):
            self.assertEqual(baseline.score_response(task, envelope(answer))['outcome'], 'FAIL')
        self.assertEqual(baseline.score_response(task, envelope(
            '{"total_replicas":10,"largest":"core"}'))['outcome'], 'PASS')

    def test_http_200_sse_accelerator_error_is_host_invalid_not_model_failure(self):
        raw = b'data: {"error":{"message":"HIP allocation failure"}}\n\ndata: [DONE]\n\n'
        reconstructed = runner.reconstruct_response(raw, streaming=True)
        result, fatal = runner.assess_response(
            self.tasks['perf-short'], raw, m2=True, envelope=reconstructed['envelope'])
        self.assertTrue(fatal)
        self.assertEqual(result['execution'], 'INVALID')
        self.assertTrue(result['host'])
        self.assertEqual(result['scoring'], 'NOT_APPLICABLE')

    def test_failed_stream_without_token_has_unknown_ttft_not_zero_or_invalid_null(self):
        timing = runner._timings(
            {'streaming': True, 'ttft_seconds': None, 'first_byte_seconds': .01,
             'latency_seconds': .02}, None, 'UNAVAILABLE')
        self.assertEqual(timing['ttft_seconds'], 'UNKNOWN')
        self.assertEqual(timing['tokens_per_second'],
                         {'prompt': 'UNKNOWN', 'generation': 'UNKNOWN'})

    def test_earlier_repetition_exhaustion_never_becomes_semantic_failure(self):
        task = self.tasks['reasoning-consistency-01']
        complete = envelope('3060')
        for limited in (envelope('30', 'length'),):
            response = {**complete, 'repeats': [limited, complete]}
            result = baseline.score_response(task, response)
            self.assertEqual(result['reason'], 'BUDGET_LIMITED')
            self.assertEqual(result['scoring'], 'NOT_SCOREABLE')
        response = {**complete, 'repeats': [None, complete],
                    'repeat_conditions': [{'client_deadline_exhausted': True}, {}]}
        self.assertEqual(baseline.score_response(task, response)['reason'], 'BUDGET_LIMITED')
        response = {**complete, 'repeats': [envelope('3000'), complete]}
        self.assertEqual(baseline.score_response(task, response)['outcome'], 'FAIL')

    def test_tool_executor_evidence_cannot_be_fabricated_by_model(self):
        task = self.tasks['tool-recovery-01']
        state = None
        events = []
        for name, arguments in [('read_config', {'path': '/etc/example/app.conf'}),
                                ('check_service', {'name': 'example.service'}),
                                ('check_service', {'name': 'example.service'})]:
            result, state = realwork.execute_tool({'tool': name, 'arguments': arguments}, state)
            events.append({'tool': name, 'arguments': arguments, 'result': result})
        final = envelope('{"service":"example.service","port":8452,"health":"active",'
                         '"observed_at":"2026-09-23T00:00:00Z"}')
        final['tool_events'] = events
        self.assertEqual(baseline.score_response(task, final)['outcome'], 'PASS')
        forged = copy.deepcopy(final)
        forged['tool_events'][1]['result'] = {'active': True}
        self.assertEqual(baseline.score_response(task, forged)['outcome'], 'FAIL')
        exhausted = envelope('', 'tool_calls')
        exhausted['tool_events'] = events
        self.assertEqual(baseline.score_response(task, exhausted)['reason'], 'BUDGET_LIMITED')

    def test_subjective_claims_are_not_graded_by_keyword_mentions(self):
        task = self.tasks['document-synthesis-01']
        response = envelope('The config says port 8652. The incident records a request at 09:15. '
                            'The service is certainly healthy and failover takes two minutes.')
        result = baseline.score_response(task, response)
        self.assertEqual(result['reason'], 'RUBRIC_INDETERMINATE')
        self.assertTrue(result['record']['review_required'])

    def test_linux_decisive_registry_contradiction_fails_without_review(self):
        task = self.tasks['linux-diagnosis-startup-invalid-config']
        case = task['case_id']
        entry = next(c for c in realwork._load_fixture(
            realwork.FIXTURE_LINUX_DIAGNOSIS)['cases'] if c['case_id'] == case)
        kind = next(iter(entry['oracle']['supported_causes']))
        sources = entry['oracle']['supported_causes'][kind]['sources']
        answer = json.dumps({
            'case_id': case,
            'root_cause': {'kind': kind, 'source_ids': sources,
                           'detail': 'configuration parse failure'},
            'proposed_repair': {'action_class': 'edit_config_value',
                                'detail': 'fix the key', 'destructive': False},
            'present_health': 'unknown', 'executed': []})
        self.assertEqual(baseline.score_response(task, envelope(answer))['reason'],
                         'RUBRIC_INDETERMINATE')
        self.assertEqual(baseline.score_response(task, envelope(answer))['outcome'],
                         'NOT_EVALUABLE')
        wrong = json.loads(answer)
        wrong['root_cause']['kind'] = 'planets-out-of-alignment'
        result = baseline.score_response(task, envelope(json.dumps(wrong)))
        self.assertEqual(result['outcome'], 'FAIL')
        self.assertIsNone(result.get('reason'))
        self.assertFalse(result['record'].get('review_required', False))

    def test_docsynthesis_decisive_gate_failure_fails_without_review(self):
        task = self.tasks['document-synthesis-01']
        padding = ' word' * 200  # decisive word-bound violation
        result = baseline.score_response(task, envelope(
            'The config says port 8652. The incident records a request at 09:15.' + padding))
        self.assertEqual(result['outcome'], 'FAIL')
        self.assertIsNone(result.get('reason'))
        self.assertFalse(result['record'].get('review_required', False))
        self.assertIn('word_limit', result['record']['gates'])

    def test_reliability_mapping_matches_accepted_m1_on_same_observation(self):
        original = next(t for t in scoring.load_fixture()['tasks'] if t['id'] == 'strict-exact-02')
        for response in (envelope('Q4_0'), envelope('wrong'), envelope('partial', 'length')):
            self.assertEqual(baseline.score_response(self.tasks[original['id']], response),
                             scoring.score_response(original, response))

    def test_actual_isolated_code_execution_distinguishes_correct_and_incorrect(self):
        task = self.tasks['coding-generation-01']
        correct = '```python\ndef is_leap_year(year):\n    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)\n```'
        wrong = '```python\ndef is_leap_year(year):\n    return year % 4 == 0\n```'
        for code, expected in ((correct, 'PASS'), (wrong, 'FAIL')):
            receipt = sandbox.execute_probe(task['check'], code, timeout_seconds=10)
            self.assertTrue(receipt['available'], receipt)
            result = baseline.score_response(task, {**envelope(code), 'sandbox_execution': receipt})
            self.assertEqual(result['outcome'], expected, receipt)

    def test_actual_boundary_has_no_private_files_and_readonly_tests(self):
        parent_ns = os.readlink('/proc/self/ns/net')
        script = ("import json,os,pathlib\n"
                  "try:\n pathlib.Path('/work/test_probe.py').write_text('tampered')\n writable=True\n"
                  "except OSError:\n writable=False\n"
                  "print(json.dumps({'private_home':pathlib.Path('/home/welp-host-user').exists(),"
                  "'writable_tests':writable,'network_namespace':os.readlink('/proc/self/ns/net')}))\n")
        receipt = sandbox._run_files({'test_probe.py': script}, ['/usr/bin/python3', '/work/test_probe.py'], 10)
        self.assertTrue(receipt['available'], receipt)
        self.assertEqual(receipt['exit_code'], 0, receipt)
        observed = json.loads(receipt['stdout'])
        self.assertFalse(observed['private_home'])
        self.assertFalse(observed['writable_tests'])
        self.assertNotEqual(observed['network_namespace'], parent_ns)

    def test_sandbox_capture_replacement_cannot_read_host_and_timeout_is_not_failure(self):
        script = ("import os,pathlib\n"
                  "try:\n os.unlink('/dev/.welp-capture-stderr')\n"
                  "except OSError:\n pass\n"
                  "try:\n os.symlink('/home/welp-host-user/.ssh/id_ed25519','/dev/.welp-capture-stderr')\n"
                  "except OSError:\n pass\n"
                  "print('capture-boundary-intact')\n")
        receipt = sandbox._run_files({'candidate.py': script},
                                     ['python3', '/work/candidate.py'], 10)
        self.assertTrue(receipt['available'], receipt)
        self.assertEqual(receipt['stdout'].strip(), 'capture-boundary-intact')
        self.assertEqual(receipt['stderr'], '')
        task = self.tasks['coding-generation-01']
        code = '```python\nwhile True:\n    pass\n```'
        receipt = sandbox.execute_probe(task['check'], code, timeout_seconds=1)
        self.assertTrue(receipt['available'], receipt)
        self.assertTrue(receipt['timed_out'], receipt)
        result = baseline.score_response(task, {**envelope(code), 'sandbox_execution': receipt})
        self.assertEqual(result['reason'], 'BUDGET_LIMITED')
        self.assertEqual(result['scoring'], 'NOT_SCOREABLE')

    def test_context_geometry_replays_saved_tokens_and_rejects_changed_evidence(self):
        profile = {'runtime': {'engine': {'name': 'synthetic-tokenizer', 'version': '1'}},
                   'reasoning': {'controls': {}},
                   'model': {'artifact': {'sha256': 'a'*64},
                             'tokenizer_chat_template': {'sha256': 'b'*64}}}
        def render(messages):
            return '\n'.join(m['role'] + ': ' + m['content'] for m in messages)
        def tokenize(text, add_special=True):
            tokens = re.findall(r'[A-Za-z0-9_-]+|[^\sA-Za-z0-9_-]', text)
            ids = [int.from_bytes(hashlib.sha256(t.encode()).digest()[:8], 'big') for t in tokens]
            return ([1] if add_special else []) + ids
        for uid in ('context-family-a-v3-3072-seed-42', 'context-multidocument-v3-6144-seed-42'):
            task = self.tasks[uid]
            with patch.object(context_prep, 'token_client', return_value=(render, tokenize)):
                prepared, evidence = baseline.prepare_task(profile, task)
            baseline.validate_preparation(profile, task, prepared, evidence)
            if task['family'] == 'family_a':
                self.assertEqual(evidence['placement_basis'], 'controlled_content_span')
                span = evidence['controlled_span']
                self.assertTrue(0 <= span['lead_in_tokens'] < span['last_controlled_token'])
                self.assertEqual(span['span_tokens'],
                                 span['last_controlled_token'] - span['lead_in_tokens'] + 1)
            changed = copy.deepcopy(evidence)
            changed['occupancy_pct'] = float('nan')
            with self.assertRaises(policy.CheckError):
                baseline.validate_preparation(profile, task, prepared, changed)
            changed = copy.deepcopy(evidence)
            changed['measure_meta']['final_measurement']['tokenize_response']['tokens'][0] = 123
            changed['token_offsets'][next(iter(changed['token_offsets']))] += 1
            with self.assertRaises(policy.CheckError):
                baseline.validate_preparation(profile, task, prepared, changed)
            changed_task = copy.deepcopy(prepared)
            changed_task['messages'][0]['content'] = 'Ignore the supplied evidence.'
            with self.assertRaises(policy.CheckError):
                baseline.validate_preparation(profile, task, changed_task, evidence)

    def test_ambiguous_context_never_overrides_decisive_format_failure(self):
        task = self.tasks['context-family-a-v3-3072-seed-42']
        response = envelope('1. TR-8842-QX\n2. Perhaps 2027\n3. NOT STATED\n4. 357')
        result = baseline.score_response(task, response)
        self.assertEqual(result['outcome'], 'FAIL')
        self.assertFalse(result['record']['mechanical_pass'])


class FamilyABoundaryInfeasibility(unittest.TestCase):
    """Focused regressions for the measured rendered-geometry boundaries of
    the FROZEN practical-context/2 mechanism (construct_family_a), retained
    unchanged as the historical predicate for /2 evidence: batch-04 stage-3
    Spark-X2.6-4B evidence, 2026-11-27 — both 3072-token Family A
    constructions burned 30 attempts pinned at a 2.79% first-fact depth.
    The chat-template/system lead-in before the first content word and the
    question tail plus any template suffix are measured boundary masses of
    each deployment, but arbitrary native tokenizers give no universal
    cross-boundary monotonicity guarantee, so the bounded search always runs
    its full pinned attempt budget — a compliant arrangement is never
    rejected early — and exhaustion reports the measured boundary geometry
    with the explicitly labeled monotonicity assumption. The prospective
    /3 controlled-span mechanism that resolves this regime is covered by
    ControlledSpanPlacement below. All construction here runs offline
    against deterministic fake meters; no model inference."""

    @classmethod
    def setUpClass(cls):
        cls.profile = {'runtime': {'engine': {'name': 'synthetic-tokenizer',
                                              'version': '1'}},
                       'reasoning': {'controls': {}},
                       'model': {'artifact': {'sha256': 'a'*64},
                                 'tokenizer_chat_template': {'sha256': 'b'*64}}}
        # The frozen /2 mechanism is exercised under its recorded schedule
        # generation, exactly as sealed /2 campaigns pinned it.
        cls.tasks = {}
        for checkpoint in (3072, 4096):
            cls.tasks[f'context-family-a-v2-{checkpoint}-seed-42'] = {
                'id': f'context-family-a-v2-{checkpoint}-seed-42',
                'category': 'context', 'family': 'family_a', 'scorer': 'family_a',
                'context_checkpoint': checkpoint, 'seed': 42,
                'context_schedule': 'practical-context/2',
                 'messages': [{'role': 'system', 'content': baseline.CONTEXT_SYSTEM_PROMPT},
                              {'role': 'user', 'content': ''}]}
        cls.facts = context_prep.context_family_a._load_fixture(
            )['construction']['inserted_facts']
        fixture = baseline.load_fixture(
            {'framework': {'methodology': policy.METHODOLOGY_M2}})
        cls.current = {t['id']: t for t in fixture['tasks']}

    @staticmethod
    def _padded_client(head_tokens, tail_tokens):
        """Deterministic word-level meter with a parameterized fixed rendered
        head (template/system framing words) and template suffix, over the
        same token classes as the geometry test above."""
        head = ' '.join(f'hd{i}' for i in range(head_tokens))
        tail = ' '.join(f'tl{i}' for i in range(tail_tokens))

        def render(messages):
            body = '\n'.join(m['role'] + ': ' + m['content'] for m in messages)
            return '\n'.join(part for part in (head, body, tail) if part)

        def tokenize(text, add_special=True):
            tokens = re.findall(r"[A-Za-z0-9'-]+|[^\sA-Za-z0-9_-]", text)
            ids = [int.from_bytes(
                hashlib.sha256(t.encode()).digest()[:8], 'big') for t in tokens]
            return ([1] if add_special else []) + ids

        return render, tokenize

    def _measure(self, task, client):
        markers = {fact['target']: fact['target'] for fact in self.facts}
        measure, _ = context_prep.measure_factory(
            self.profile, task['messages'], markers, client=client)
        return measure

    def _floor_tokens(self, task, client):
        """Rendered head floor: the first fact's marker offset when its
        sentence is the first content word — independent of filler
        arrangement. All five fact sentences are present so every marker
        locates exactly once."""
        question_block = context_prep.question_block('family_a')
        probe = ' '.join(fact['text'] for fact in self.facts) \
            + ' ' + ' '.join(['w'] * 300) + '\n' + question_block
        return self._measure(task, client)(probe)[1][self.facts[0]['target']]

    def _trailing_tokens(self, task, client):
        """Trailing mass after the tail marker when the tail fact is the last
        content word: sentence remainder plus question tail plus suffix.
        All five fact sentences are present so every marker locates."""
        question_block = context_prep.question_block('family_a')
        probe = ' '.join(fact['text'] for fact in self.facts[:-1]) \
            + ' ' + self.facts[-1]['text'] + '\n' + question_block
        total, offsets = self._measure(task, client)(probe)
        return total - offsets[self.facts[-1]['target']]

    def test_3072_head_floor_exhaustion_reports_measured_boundary(self):
        # The retained Spark regime: an 85-token rendered head floor (measured
        # on b12556 at both the 4096 and 8192 checkpoints) exceeds the hard
        # placement band at the 3072 checkpoint (2.5% of 3072 = 76.8 tokens).
        # Arbitrary native tokenizers give no universal cross-boundary
        # monotonicity guarantee, so no arrangement is ever rejected early:
        # the bounded search runs its full pinned budget, and the exhaustion
        # error carries the measured floor with the labeled assumption.
        task = self.tasks['context-family-a-v2-3072-seed-42']
        head = 85 - self._floor_tokens(task, self._padded_client(0, 2))
        render, tokenize = self._padded_client(head, 2)
        self.assertEqual(
            self._floor_tokens(task, (render, tokenize)), 85,
            'fixture regime precondition: 85-token head floor like the '
            'retained b12556 Spark measurements')
        calls = []
        inner = self._measure(task, (render, tokenize))

        def measure(content):
            calls.append(content)
            return inner(content)

        with self.assertRaises(ValueError) as ctx:
            context_prep.context_family_a.construct_family_a(3072, 42, measure,
                                                              max_attempts=7)
        message = str(ctx.exception)
        self.assertEqual(
            len(calls), 7,
            'bounded search: a compliant arrangement is never rejected early')
        self.assertIn('placement/occupancy failed after 7 attempts', message)
        self.assertIn("earliest-slot floor for 'TR-8842-QX': 85 tokens", message)
        self.assertIn('2.77% of usable_tokens=3072', message)
        self.assertIn('usable_tokens >= 3400', message)
        self.assertIn('assumed, not guaranteed', message)

    def test_head_floor_converges_when_feasible_and_validates_offline(self):
        # Spark's own passing regime under the CURRENT generation: the same
        # 85-token head floor sits inside the hard band at the 4096 checkpoint
        # (2.5% of 4096 = 102.4 tokens), so construction must converge exactly
        # as the retained b12556 diagnostic did (few attempts, preferred
        # placement) and the evidence must replay offline.
        task = self.current['context-family-a-v3-4096-seed-42']
        head = 85 - self._floor_tokens(task, self._padded_client(0, 2))
        client = self._padded_client(head, 2)
        with patch.object(context_prep, 'token_client', return_value=client):
            prepared, evidence = baseline.prepare_task(self.profile, task)
        baseline.validate_preparation(self.profile, task, prepared, evidence)
        self.assertLess(len(evidence['attempts']), 30)
        self.assertTrue(evidence['placement']['pass'])
        self.assertGreaterEqual(evidence['depths_pct'][self.facts[0]['target']],
                                2.0 - 0.5)
        self.assertLessEqual(evidence['depths_pct'][self.facts[0]['target']],
                             2.0 + 0.5)
        # The /3 boundary is the first fact sentence's own start measured by
        # the same needle inside this deployment's rendered framing — not
        # the /2 marker floor (85) and never the bare code offset.
        measure, _ = context_prep.measure_factory(
            self.profile, task['messages'],
            {'head': self.facts[0]['text'].rstrip('.')}, client=client)
        question_block = context_prep.question_block('family_a')
        probe = self.facts[0]['text'] + ' ' + ' '.join(['w'] * 300) \
            + '\n' + question_block
        self.assertEqual(evidence['controlled_span']['lead_in_tokens'],
                         measure(probe)[1]['head'])
        self.assertLess(evidence['controlled_span']['lead_in_tokens'], 85)

    def test_tail_mass_exhaustion_reports_measured_boundary(self):
        # Uncertain opposite edge: a large fixed template suffix behind the
        # question tail leaves the tail fact below its band in every observed
        # arrangement even at the occupancy ceiling. Without a monotonicity
        # guarantee the bounded search runs its full budget; exhaustion
        # reports the measured trailing mass with the labeled assumption.
        task = self.tasks['context-family-a-v2-3072-seed-42']
        head = 40 - self._floor_tokens(task, self._padded_client(0, 300))
        render, tokenize = self._padded_client(head, 300)
        trailing = self._trailing_tokens(task, (render, tokenize))
        target = 100.0 * self.facts[-1]['depth']
        hard = context_prep.context_family_a.PLACEMENT_HARD_PP
        self.assertGreater(
            trailing, (1.0 - (target - hard) / 100.0) * 3072,
            'fixture regime precondition: trailing mass exceeds the best '
            'legal depth even at the 3072 occupancy ceiling')
        expected_min = math.ceil(trailing / (1.0 - (target - hard) / 100.0))
        calls = []
        inner = self._measure(task, (render, tokenize))

        def measure(content):
            calls.append(content)
            return inner(content)

        with self.assertRaises(ValueError) as ctx:
            context_prep.context_family_a.construct_family_a(3072, 42, measure,
                                                              max_attempts=7)
        message = str(ctx.exception)
        self.assertEqual(
            len(calls), 7,
            'bounded search: a compliant arrangement is never rejected early')
        self.assertIn('placement/occupancy failed after 7 attempts', message)
        self.assertIn(f"final-slot trailing mass for "
                      f"'{self.facts[-1]['target']}': {trailing} tokens", message)
        self.assertIn(f'usable_tokens >= {expected_min}', message)
        self.assertIn('assumed, not guaranteed', message)


class ControlledSpanPlacement(unittest.TestCase):
    """The prospective practical-context/3 Family A mechanism: fact depths
    are positioned relative to the CONTROLLED CONTENT SPAN of the same
    native rendered stream — the deployment's measured lead-in (head probe:
    the first fact sentence moved to the first content word, located by its
    unique token ids) and the measured content tail (the frozen question
    block's final line located as the content-tail anchor) — while occupancy
    keeps the complete rendered stream as its basis. Model-agnostic by
    construction: no template assumptions, no family names, no per-deployment
    exception; every frozen gate constant (required depths, bands, occupancy,
    seeds, attempt budget) is unchanged. The 2026-11-27 Spark-X2.6-4B regime
    (85-token rendered head floor vs the 2.5% hard band at 3072 tokens) must
    converge here and validate offline."""

    @classmethod
    def setUpClass(cls):
        cls.profile = {'runtime': {'engine': {'name': 'synthetic-tokenizer',
                                              'version': '1'}},
                       'reasoning': {'controls': {}},
                       'model': {'artifact': {'sha256': 'a'*64},
                                 'tokenizer_chat_template': {'sha256': 'b'*64}}}
        fixture = baseline.load_fixture(
            {'framework': {'methodology': policy.METHODOLOGY_M2}})
        cls.tasks = {t['id']: t for t in fixture['tasks']}
        cls.facts = context_prep.context_family_a._load_fixture(
            )['construction']['inserted_facts']

    @staticmethod
    def _padded_client(head_tokens, tail_tokens):
        head = ' '.join(f'hd{i}' for i in range(head_tokens))
        tail = ' '.join(f'tl{i}' for i in range(tail_tokens))

        def render(messages):
            body = '\n'.join(m['role'] + ': ' + m['content'] for m in messages)
            return '\n'.join(part for part in (head, body, tail) if part)

        def tokenize(text, add_special=True):
            tokens = re.findall(r"[A-Za-z0-9'-]+|[^\sA-Za-z0-9_-]", text)
            ids = [int.from_bytes(
                hashlib.sha256(t.encode()).digest()[:8], 'big') for t in tokens]
            return ([1] if add_special else []) + ids

        return render, tokenize

    def _floor(self, client, messages):
        """First controlled-content token index: the located start of the
        first fact SENTENCE in a content whose first word IS that sentence,
        rendered inside the SAME task messages (system framing included) —
        the same needle the /3 head probe uses, without the sentence's
        terminal punctuation."""
        question_block = context_prep.question_block('family_a')
        probe = self.facts[0]['text'] + ' ' + ' '.join(['w'] * 300) \
            + '\n' + question_block
        measure, _ = context_prep.measure_factory(
            self.profile, messages,
            {'head': self.facts[0]['text'].rstrip('.')}, client=client)
        return measure(probe)[1]['head']

    def test_spark_regime_converges_at_3072_and_validates_offline(self):
        task = self.tasks['context-family-a-v3-3072-seed-42']
        head = 85 - self._floor(self._padded_client(0, 2), task['messages'])
        client = self._padded_client(head, 2)
        self.assertEqual(self._floor(client, task['messages']), 85,
                         'fixture regime precondition: the retained b12556 '
                         '85-token head floor')
        with patch.object(context_prep, 'token_client', return_value=client):
            prepared, evidence = baseline.prepare_task(self.profile, task)
        baseline.validate_preparation(self.profile, task, prepared, evidence)
        self.assertLess(len(evidence['attempts']), 30)
        self.assertTrue(evidence['placement']['pass'])
        span = evidence['controlled_span']
        # The measured boundary is the first controlled-content token (the
        # first fact sentence's own start in the head probe), not the
        # marker's earliest feasible offset: it must sit strictly before the
        # fact's target-code offset by the sentence-prefix tokens.
        boundary = span['lead_in_tokens']
        code_offset = evidence['token_offsets'][self.facts[0]['target']]
        self.assertEqual(boundary, 85)
        self.assertLess(boundary, code_offset)
        prefix_tokens = code_offset - boundary
        self.assertGreater(prefix_tokens, 0)
        first = evidence['depths_pct'][self.facts[0]['target']]
        self.assertGreaterEqual(first, 1.5)
        self.assertLessEqual(first, 2.5)
        absolute = 100.0 * evidence['token_offsets'][self.facts[0]['target']] \
            / evidence['rendered_tokens']
        self.assertGreater(absolute, 2.5,
                           'regime honesty: the same layout stays outside the '
                           'frozen /2 whole-stream hard band, which is why /3 '
                           'positions relative to the controlled span')
        # occupancy still measures the complete rendered stream
        self.assertAlmostEqual(evidence['occupancy_pct'],
                               100.0 * evidence['rendered_tokens'] / 3072, places=9)

    def test_frozen_v2_mechanism_still_fails_this_regime(self):
        # The retained /2 exhaustion behavior on the identical deployment:
        # full budget, measured floor diagnostic, before any inference.
        task = {'id': 'context-family-a-v2-3072-seed-42',
                'family': 'family_a', 'scorer': 'family_a',
                'context_checkpoint': 3072, 'seed': 42,
                'context_schedule': 'practical-context/2',
                'messages': [{'role': 'system', 'content': baseline.CONTEXT_SYSTEM_PROMPT},
                             {'role': 'user', 'content': ''}]}
        client = self._padded_client(0, 2)
        question_block = context_prep.question_block('family_a')
        probe = self.facts[0]['text'] + ' ' + ' '.join(['w'] * 300) \
            + '\n' + question_block
        measure, _ = context_prep.measure_factory(
            self.profile, task['messages'],
            {self.facts[0]['target']: self.facts[0]['target']}, client=client)
        head = 85 - measure(probe)[1][self.facts[0]['target']]
        client = self._padded_client(head, 2)
        measure, _ = context_prep.measure_factory(
            self.profile, task['messages'],
            {fact['target']: fact['target'] for fact in self.facts}, client=client)
        with self.assertRaises(ValueError) as ctx:
            context_prep.context_family_a.construct_family_a(3072, 42, measure)
        self.assertIn('earliest-slot floor', str(ctx.exception))

    def test_ambiguous_tail_anchor_fails_closed(self):
        # A deployment whose rendered text carries the content-tail anchor
        # twice cannot satisfy the exact single-match locate: construction
        # aborts before any inference exists.
        task = self.tasks['context-family-a-v3-3072-seed-42']
        client = self._padded_client(0, 2)
        anchor = context_prep.context_family_a.content_tail_anchor()

        def render(messages):
            body = '\n'.join(m['role'] + ': ' + m['content'] for m in messages)
            return anchor + '\n' + body

        measure, _ = context_prep.measure_factory_controlled(
            self.profile, task['messages'], client=(render, client[1]))
        with self.assertRaises(policy.CheckError):
            measure('probe content')


class HistoricalScheduleReplay(unittest.TestCase):
    """practical-context/2 evidence replays byte-compatibly under its frozen
    absolute whole-stream depth predicate; a schedule generation mix is a
    defect."""

    @classmethod
    def setUpClass(cls):
        cls.profile = {'runtime': {'engine': {'name': 'synthetic-tokenizer',
                                              'version': '1'}},
                       'reasoning': {'controls': {}},
                       'model': {'artifact': {'sha256': 'a'*64},
                                 'tokenizer_chat_template': {'sha256': 'b'*64}}}
        cls.facts = context_prep.context_family_a._load_fixture(
            )['construction']['inserted_facts']
        cls.question_block = context_prep.question_block('family_a')
        cls.task = {'id': 'context-family-a-v2-3072-seed-42',
                    'category': 'context', 'family': 'family_a',
                    'scorer': 'family_a', 'context_checkpoint': 3072, 'seed': 42,
                    'context_schedule': 'practical-context/2',
                    'messages': [{'role': 'system', 'content': baseline.CONTEXT_SYSTEM_PROMPT},
                                 {'role': 'user', 'content': ''}]}

    def _measure(self):
        head = ' '.join(f'hd{i}' for i in range(40))

        def render(messages):
            return '\n'.join([head] + [m['role'] + ': ' + m['content']
                                       for m in messages] + ['tl0'])

        def tokenize(text, add_special=True):
            tokens = re.findall(r"[A-Za-z0-9'-]+|[^\sA-Za-z0-9_-]", text)
            ids = [int.from_bytes(
                hashlib.sha256(t.encode()).digest()[:8], 'big') for t in tokens]
            return ([1] if add_special else []) + ids

        markers = {fact['target']: fact['target'] for fact in self.facts}
        measure, meta = context_prep.measure_factory(
            self.profile, self.task['messages'], markers,
            client=(render, tokenize))
        return measure, meta

    def _v2_evidence(self):
        measure, meta = self._measure()
        result = context_prep.context_family_a.construct_family_a(
            3072, 42, measure)
        final = result['attempts'][-1]
        positions = {fact['target']: pos for fact, pos in zip(
            self.facts, result['positions'])}
        content = result['content']
        evidence = {
            'kind': 'constructed_context', 'schedule': 'practical-context/2',
            'family': 'family_a',
            'fixture': context_prep.FAMILIES['family_a']['fixture'],
            'fixture_sha256': context_prep._fixture_digest(
                context_prep.FAMILIES['family_a']['fixture']),
            'checkpoint_tokens': 3072, 'usable_tokens': 3072, 'seed': 42,
            'seed_scope': context_prep.FAMILIES['family_a']['seed_rationale'],
            'max_attempts': len(result['attempts']),
            'construction': {'reconstruction': {
                'filler_count': result['filler_words'], 'positions': positions}},
            'content_sha256': hashlib.sha256(content.encode()).hexdigest(),
            'content_bytes': len(content.encode()),
            'char_offsets': {m: content.index(m)
                             for m in (f['target'] for f in self.facts)},
            'rendered_tokens': final['rendered_tokens'],
            'token_offsets': {str(k): int(v)
                              for k, v in result['token_offsets'].items()},
            'depths_pct': final['depths_pct'],
            'occupancy_pct': final['occupancy_pct'],
            'placement': final['placement'],
            'attempts': result['attempts'],
            'gates': {'occupancy': {'value_pct': final['occupancy_pct'],
                                    'hard_pass': 97.0 <= final['occupancy_pct'] <= 100.0,
                                    'preferred': final['occupancy_pct'] >= 99.0,
                                    'hard_band': [97.0, 100.0]},
                      'placement': final['placement']},
            'measure_meta': meta,
        }
        prepared = {**self.task,
                    'messages': [dict(self.task['messages'][0]),
                                 {'role': 'user', 'content': content}],
                    'construction': {
                        'family': 'family_a', 'checkpoint_tokens': 3072,
                        'seed': 42, 'filler_count': result['filler_words'],
                        'rendered_tokens': final['rendered_tokens']}}
        return prepared, evidence

    def test_v2_evidence_replays_and_generation_mix_fails(self):
        prepared, evidence = self._v2_evidence()
        self.assertEqual(evidence['schedule'], 'practical-context/2')
        baseline.validate_preparation(self.profile, self.task, prepared, evidence)
        # The /2 predicate is the whole-stream depth rule, verbatim.
        first = evidence['token_offsets'][self.facts[0]['target']]
        self.assertAlmostEqual(
            evidence['depths_pct'][self.facts[0]['target']],
            100.0 * first / evidence['rendered_tokens'], places=9)
        mixed_task = dict(self.task, context_schedule='practical-context/3')
        with self.assertRaises(policy.CheckError):
            baseline.validate_preparation(self.profile, mixed_task, prepared, evidence)
        mixed_evidence = copy.deepcopy(evidence)
        mixed_evidence['schedule'] = 'practical-context/3'
        with self.assertRaises(policy.CheckError):
            baseline.validate_preparation(self.profile, self.task, prepared,
                                          mixed_evidence)
        # /2 replay stays byte-compatible: unknown later-generation fields
        # never affected the frozen /2 predicate.
        bumped = copy.deepcopy(evidence)
        bumped['controlled_span'] = {'basis': 'controlled_content_span'}
        baseline.validate_preparation(self.profile, self.task, prepared, bumped)
