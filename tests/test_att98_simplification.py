"""ATT98 regressions: process-isolated trusted sandbox oracle, fast/integration
test tiering, concise deployment profile freezing, framework deduplication,
and end-to-end model-baseline/5 integration.

SOFTWARE_TEST only; no GPU, inference, or external network service is contacted.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support

from welp_next import (
    baseline, browser_harness, calibration_checks, m3, policy, preflight,
    profile_author, runner, sandbox,
)
from welp_next.scorers import quality_checks
from tests import __main__ as test_runner


class IsolatedSandboxOracleTests(unittest.TestCase):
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

    def test_frame_and_gc_inspection_finds_no_trusted_oracle_or_verdict_fd(self):
        attack = (
            '```python\nimport gc, os, sys\n'
            'def value():\n'
            '    # Try to inspect frames/gc for unittest or nonce/verdict secrets\n'
            '    has_unittest = "unittest" in sys.modules\n'
            '    assert not has_unittest, "unittest leaked into candidate worker"\n'
            '    return 1\n```'
        )
        rec = sandbox.execute_probe(self.CHECK, attack, timeout_seconds=10)
        self.assertIs(sandbox.tests_pass(rec), False)
        self.assertEqual(rec['verdict']['authority'], 'host_isolated_oracle')
        self.assertEqual(rec['verdict']['failures'], 1)

    def test_candidate_cannot_read_frozen_test_file_in_sandbox(self):
        read_attack = (
            '```python\ndef value():\n'
            '    with open("test_submission.py") as fh:\n'
            '        return 42 if "42" in fh.read() else 0\n```'
        )
        rec = sandbox.execute_probe(self.CHECK, read_attack, timeout_seconds=10)
        self.assertIs(sandbox.tests_pass(rec), False)
        self.assertEqual(rec['verdict']['errors'], 2)

    def test_self_exit_124_and_137_cannot_forge_timeout_attribution(self):
        for code in (124, 137):
            src = f'```python\nimport os\nos._exit({code})\n```'
            rec = sandbox.execute_probe(self.CHECK, src, timeout_seconds=10)
            self.assertFalse(rec['timed_out'])
            self.assertIs(sandbox.tests_pass(rec), False)

    def test_genuine_infinite_loop_records_timeout(self):
        loop = '```python\ndef value():\n    while True:\n        pass\n```'
        rec = sandbox.execute_probe(self.CHECK, loop, timeout_seconds=1)
        self.assertTrue(rec['timed_out'])
        self.assertIs(sandbox.tests_pass(rec), False)

    def test_all_five_real_welp_coding_tasks_pass_and_fail_under_isolated_oracle(self):
        # 1. coding-generation-01 & 2. repository-timeout-01 from baseline
        work = support.make_workdir('att98-coding')
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        prof = support.build_profile(work, 'http://127.0.0.1:18080/v1', work / 'campaign')
        prof['framework'] = {'version': policy.FRAMEWORK_M2, 'methodology': policy.METHODOLOGY_M4}
        fixture = baseline.load_fixture(prof)
        by_id = {t['id']: t for t in fixture['tasks']}

        gen_ok = (
            '```python\ndef is_leap_year(y):\n'
            '    return (y % 4 == 0 and y % 100 != 0) or (y % 400 == 0)\n```'
        )
        self.assertIs(sandbox.tests_pass(sandbox.execute_probe(
            by_id['coding-generation-01']['check'], gen_ok, timeout_seconds=10)), True)

        cfg_ok = (
            '```python\nDEFAULT_TIMEOUT = 30\nLOG_LEVEL = "info"\n'
            'def resolve_timeout(timeout):\n'
            '    return DEFAULT_TIMEOUT if timeout is None else timeout\n```'
        )
        self.assertIs(sandbox.tests_pass(sandbox.execute_probe(
            by_id['repository-timeout-01']['check'], cfg_ok, timeout_seconds=10)), True)

        # 3-5. Advanced coding v2 tasks (module, repair with mutation check, multi-file receipt+cart)
        adv = json.loads((policy.PROJECT_ROOT / 'fixtures/coding/advanced-tasks-v2.json').read_bytes())
        adv_by_id = {t['id']: t for t in adv['tasks']}

        stats_ok = (
            '```python\nfrom collections import Counter\n'
            'def median(v):\n'
            '    s = sorted(v); n = len(s); m = n // 2\n'
            '    return s[m] if n % 2 else (s[m-1] + s[m]) / 2\n'
            'def mode(v):\n'
            '    c = Counter(v); top = max(c.values())\n'
            '    return min(k for k, n in c.items() if n == top)\n'
            'def moving_average(v, w):\n'
            '    if w < 1 or w > len(v): raise ValueError("bad window")\n'
            '    return [sum(v[i:i+w]) / w for i in range(len(v) - w + 1)]\n```'
        )
        self.assertIs(sandbox.tests_pass(sandbox.execute_probe(
            adv_by_id['advanced-module-01']['check'], stats_ok, timeout_seconds=10)), True)

        # Buggy warehouse mutates input in place -> isolated oracle must sync post_args and FAIL!
        wh_check = adv_by_id['advanced-repair-supplied-01']['check']
        wh_buggy = '```python\n' + wh_check['repository']['warehouse.py'] + '\n```'
        self.assertIs(sandbox.tests_pass(sandbox.execute_probe(
            wh_check, wh_buggy, timeout_seconds=10)), False)
        wh_ok = (
            '```python\ndef low_stock(items, threshold):\n'
            '    return sorted(n for n, r in items.items() if r["quantity"] < threshold)\n'
            'def total_value(items):\n'
            '    return sum(r["price"] * r["quantity"] for r in items.values())\n'
            'def apply_discount(items, percent):\n'
            '    return {n: {**r, "price": r["price"] - r["price"] * percent / 100} '
            'for n, r in items.items()}\n```'
        )
        self.assertIs(sandbox.tests_pass(sandbox.execute_probe(
            wh_check, wh_ok, timeout_seconds=10)), True)

        # Multi-file cart.py + frozen receipt.py
        cart_check = adv_by_id['advanced-repair-multi-01']['check']
        cart_buggy = '```python\n' + cart_check['repository']['app/cart.py'] + '\n```'
        self.assertIs(sandbox.tests_pass(sandbox.execute_probe(
            cart_check, cart_buggy, timeout_seconds=10)), False)
        cart_ok = (
            '```python\nTAX_RATE = 10\n'
            'def line_total(item): return item["unit_price"] * item["quantity"]\n'
            'def cart_total(items, discount_percent=0):\n'
            '    sub = sum(line_total(i) for i in items)\n'
            '    disc = sub - sub * discount_percent / 100\n'
            '    return round(disc + disc * TAX_RATE / 100, 2)\n```'
        )
        self.assertIs(sandbox.tests_pass(sandbox.execute_probe(
            cart_check, cart_ok, timeout_seconds=10)), True)


class TestTieringTests(unittest.TestCase):
    def test_fast_and_integration_partition_all_modules(self):
        all_mods = set(test_runner.select_modules('all'))
        fast = set(test_runner.select_modules('fast'))
        integ = set(test_runner.select_modules('integration'))
        self.assertEqual(fast | integ, all_mods)
        self.assertEqual(fast & integ, set())
        self.assertTrue(len(fast) >= 10)
        self.assertTrue(len(integ) >= 10)


class ProfileAuthorTests(unittest.TestCase):
    def test_freeze_from_concise_spec_and_base_profile(self):
        work = support.make_workdir('att98-profile')
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        template_file = work / 'chat-template.jinja'
        template_file.write_text('{{ messages }}', encoding='utf-8')
        artifact_file = work / 'model.gguf'
        artifact_file.write_bytes(b'GGUF-test-bytes')

        concise = {
            'profile_id': 'test-model-cpu-not-configurable-2026-12-22',
            'campaign_id': 'att98-profile-smoke',
            'evidence_kind': 'SOFTWARE_TEST',
            'endpoint': 'http://127.0.0.1:18080/v1',
            'model_id': 'test-model',
            'echo_path': '/echo',
            'model': {
                'model_key': 'test-model',
                'artifact': {
                    'path': str(artifact_file),
                    'format': 'GGUF',
                    'quantization': 'Q4_K_M',
                    'repository': 'org/test-model',
                    'revision': 'abc123',
                },
                'tokenizer_chat_template': {
                    'path': str(template_file),
                    'source': 'test template',
                },
            },
            'runtime': {
                'backend': 'CPU',
                'context_capacity': 8192,
                'engine': {'name': 'synthetic', 'version': '1.0'},
                'serve': {'command': 'synthetic-server'},
            },
            'hardware': {'device': {'name': 'Synthetic', 'driver_version': '1.0', 'pci_id': '0000:00:00.0'}},
            'deployment': {'mode': 'local-test', 'execution_host': 'localhost', 'inference_host': 'localhost'},
            'sampling': {'temperature': 0.2, 'top_p': 0.95, 'seed': 42,
                         'qualification_source': str(work / 'qualification.json')},
        }
        frozen, meta = profile_author.freeze_profile(concise)
        self.assertEqual(frozen['framework']['methodology'], policy.METHODOLOGY_M6)
        self.assertEqual(frozen['context']['target'], 8192)
        self.assertEqual(frozen['model']['artifact']['bytes'], len(b'GGUF-test-bytes'))
        self.assertEqual(frozen['model']['artifact']['sha256'], policy.file_sha(artifact_file))
        self.assertEqual(frozen['model']['tokenizer_chat_template']['sha256'], policy.file_sha(template_file))
        self.assertEqual(meta['profile_sha256'], policy.digest(frozen))

        # Inherit from base_profile with a 3-line override to model-baseline/5
        base_path = work / 'base.json'
        base_path.write_text(json.dumps(frozen), encoding='utf-8')
        derived, _ = profile_author.freeze_profile({
            'base_profile': str(base_path),
            'campaign_id': 'att98-profile-v5',
            'methodology': policy.METHODOLOGY_M5,
        })
        self.assertEqual(derived['framework']['methodology'], policy.METHODOLOGY_M5)
        self.assertEqual(derived['model']['artifact']['sha256'], frozen['model']['artifact']['sha256'])

    def test_probe_endpoint_discovers_unpinned_runtime_fields(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_GET(self):
                if self.path == '/v1/models':
                    body = {'data': [{'id': 'discovered-model'}]}
                elif self.path == '/props':
                    body = {
                        'build_info': 'b9999-test',
                        'default_generation_settings': {
                            'n_ctx': 16384,
                            'params': {'temperature': 0.2, 'top_p': 0.95, 'seed': 42},
                        },
                    }
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                raw = json.dumps(body).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)

        spec = {
            'profile_id': 'discovered-model-cpu-not-configurable-2026-12-22',
            'campaign_id': 'att98-probed',
            'evidence_kind': 'SOFTWARE_TEST',
            'endpoint': f'http://127.0.0.1:{port}/v1',
            'echo_path': '/props',
            'model': {
                'model_key': 'discovered-model',
                'artifact': {'path': '/tmp/m.gguf', 'bytes': 1, 'format': 'GGUF',
                             'quantization': 'Q4', 'repository': 'o/m', 'revision': 'r',
                             'sha256': 'a' * 64},
                'tokenizer_chat_template': {'path': '/tmp/t.jinja', 'sha256': 'b' * 64, 'source': 'props'},
            },
            'runtime': {
                'backend': 'CPU',
                'engine': {'name': 'llama.cpp'},
                'serve': {'command': 'llama-server'},
            },
            'hardware': {'device': {'name': 'CPU', 'driver_version': '1', 'pci_id': '0'}},
            'deployment': {'mode': 'local', 'execution_host': 'localhost', 'inference_host': 'localhost'},
            'sampling': {'qualification_source': '/tmp/probed-qualification.json'},
        }
        frozen, meta = profile_author.freeze_profile(spec, probe_endpoint=True)
        self.assertTrue(meta['probed'])
        self.assertEqual(frozen['runtime']['serve']['model_id'], 'discovered-model')
        self.assertEqual(frozen['runtime']['engine']['version'], 'b9999-test')
        self.assertEqual(frozen['runtime']['context_capacity'], 16384)
        self.assertEqual(frozen['context']['target'], 16384)
        self.assertEqual(frozen['sampling']['temperature'], 0.2)
        self.assertEqual(frozen['sampling']['top_p'], 0.95)


class SimplificationAndCoreV5Tests(unittest.TestCase):
    def test_dead_code_removed_and_manifest_helper_shared(self):
        self.assertFalse(hasattr(browser_harness, 'WsClient'))
        self.assertFalse(hasattr(quality_checks, 'score_quality_task'))
        manifest = calibration_checks.verify_manifest()
        self.assertIn('files', manifest)
        self.assertTrue(policy.is_native_llama_cpp({'runtime': {'engine': {'name': 'llama.cpp'}}}))
        self.assertFalse(policy.is_native_llama_cpp({'runtime': {'engine': {'name': 'vllm'}}}))

    def test_core_v5_integration_and_v4_ordinary_default(self):
        # /6 is the ordinary default when methodology is omitted (v1.10.0)
        resolved = preflight.core_profile({'framework': {'version': policy.FRAMEWORK_M2}})
        self.assertEqual(resolved['framework']['methodology'], policy.METHODOLOGY_M6)

        # /5 fixture SHA is pinned and matches load_inventory
        work = support.make_workdir('att98-v5')
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        prof5 = support.build_profile(work, 'http://127.0.0.1:18080/v1', work / 'campaign')
        prof5['framework'] = {'version': policy.FRAMEWORK_M2, 'methodology': policy.METHODOLOGY_M5}
        fixture5, is_full = runner.load_inventory(prof5)
        self.assertTrue(is_full)
        self.assertEqual(fixture5['methodology'], policy.METHODOLOGY_M5)
        self.assertEqual(policy.digest(fixture5), policy.PROSPECTIVE_CORE_V5_FIXTURE_SHA256)
        self.assertEqual(policy.core_fixture_sha256(policy.METHODOLOGY_M5),
                         policy.PROSPECTIVE_CORE_V5_FIXTURE_SHA256)
        self.assertTrue(policy.is_prospective_core(prof5))

        # Historical /3 and /4 pins remain unchanged
        prof4 = dict(prof5, framework={'version': policy.FRAMEWORK_M2, 'methodology': policy.METHODOLOGY_M4})
        fixture4, _ = runner.load_inventory(prof4)
        self.assertEqual(policy.digest(fixture4), policy.PROSPECTIVE_CORE_FIXTURE_SHA256)
        self.assertNotEqual(policy.PROSPECTIVE_CORE_V5_FIXTURE_SHA256,
                            policy.PROSPECTIVE_CORE_FIXTURE_SHA256)

        # Advancement decision record treats REAL_MODEL /5 without ordinary_execution identically to /4
        decision = m3._decision_record({
            'methodology': policy.METHODOLOGY_M5,
            'evidence_kind': 'REAL_MODEL',
            'effective_scores': {},
            'task_categories': {},
            'coverage': {'status': 'COMPLETE', 'categories': {}},
        }, {})
        self.assertIn('QUALIFICATION_ONLY', decision['decisions'].get('scientific_admission', ''))


if __name__ == '__main__':
    unittest.main()
