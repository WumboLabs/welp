"""ATT96 stabilization regressions: sandbox verdict/timeout, browser/JSON
bounds, manifest/symlink integrity, observation environment, release
verification distinction, public_safe handling, forward argv and scratch.

SOFTWARE_TEST only; no GPU, inference, or network service is contacted.
"""
import hashlib
import importlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import support

from welp_next import (
    browser_harness, observation, policy, publication,
    release_validation, reporting, sandbox, store,
)


def _candidate_manifest(root):
    entries = []
    for path in sorted(root.rglob('*')):
        if not path.is_file() or path.name == 'PUBLICATION-MANIFEST.json':
            continue
        rel = path.relative_to(root).as_posix()
        data = path.read_bytes()
        entries.append({'path': rel, 'bytes': len(data),
                        'mode': path.stat().st_mode & 0o777,
                        'sha256': hashlib.sha256(data).hexdigest()})
    return {'schema': 'welp-public-source-manifest/1', 'files': entries}


class SandboxVerdictAndTimeout(unittest.TestCase):
    CHECK = {
        'kind': 'python_unittest', 'entry': 'solution.py', 'module': 'test_submission',
        'tests': ('import unittest\nimport solution\n'
                  'class T(unittest.TestCase):\n'
                  '    def test_ok(self):\n'
                  '        self.assertTrue(solution.ok())\n'),
    }

    def test_trusted_driver_accepts_pass_and_fail(self):
        good = sandbox.execute_probe(
            self.CHECK, '```python\ndef ok():\n    return True\n```', timeout_seconds=10)
        bad = sandbox.execute_probe(
            self.CHECK, '```python\ndef ok():\n    return False\n```', timeout_seconds=10)
        self.assertIs(sandbox.tests_pass(good), True)
        self.assertIs(sandbox.tests_pass(bad), False)

    def test_candidate_forged_ok_and_early_exit_does_not_pass(self):
        forged = sandbox.execute_probe(
            self.CHECK,
            '```python\nimport os\nprint("OK", flush=True)\nos._exit(0)\n```',
            timeout_seconds=10)
        self.assertIsNot(sandbox.tests_pass(forged), True)
        self.assertNotIn('WELP-SANDBOX-UNITTEST', forged.get('stdout') or '')

    def test_candidate_exit_124_is_not_a_timeout(self):
        record = sandbox.execute_probe(
            self.CHECK, '```python\nimport os\nos._exit(124)\n```', timeout_seconds=10)
        self.assertFalse(record['timed_out'])
        self.assertEqual(record['exit_code'], 124)
        self.assertIsNot(sandbox.tests_pass(record), True)

    def test_real_deadline_writes_host_timeout_marker(self):
        record = sandbox.execute_probe(
            self.CHECK, '```python\nimport time\ntime.sleep(30)\n```', timeout_seconds=1)
        self.assertTrue(record['timed_out'])


class BrowserAndDriverBounds(unittest.TestCase):
    def test_bounded_result_json_is_always_valid(self):
        record = {'checks': {'canvas_present': True}, 'environment': {},
                  'evidence': {'review_screenshots_b64': ['A' * 150000, 'B' * 150000]}}
        with patch.object(sys, 'argv', ['heli_cdp_driver.py', '/tmp/html', '/tmp/result', '/bin/true']):
            sys.modules.pop('welp_next.heli_cdp_driver', None)
            driver = importlib.import_module('welp_next.heli_cdp_driver')
        bounded = driver._bounded_result_json(record)
        self.assertLessEqual(len(bounded), driver.RESULT_LIMIT_BYTES)
        decoded = json.loads(bounded)
        self.assertEqual(decoded['checks'], record['checks'])
        omitted = decoded['evidence']['review_screenshots_omitted']
        self.assertEqual(omitted['count'], 2)
        self.assertEqual(omitted['bytes'], [150000, 150000])

    def test_browser_profile_is_tmpfs_and_scratch_is_removed(self):
        work_root = Path(support.make_workdir('browser-harness'))
        self.addCleanup(shutil.rmtree, work_root, ignore_errors=True)
        captured = {}

        class FakePopen:
            def __init__(self, argv, **kwargs):
                captured['argv'] = list(argv)
                captured['kwargs'] = kwargs
                fd = kwargs['pass_fds'][0]
                os.write(fd, b'{"checks":{"canvas_present":true}}')
                self.returncode = 0
                self.pid = 4242

            def communicate(self, input=None, timeout=None):
                return (b'', b'')

        with patch.object(browser_harness.subprocess, 'Popen', FakePopen):
            record = browser_harness.verify_game(
                b'<html></html>', browser_binary=sys.executable,
                work_root=work_root, timeout_seconds=5)
        self.assertEqual(record['checks'], {'canvas_present': True})
        argv = captured['argv']
        self.assertIn('--tmpfs', argv)
        self.assertIn('/profile', argv)
        self.assertNotIn('--bind', argv)
        self.assertEqual(list(work_root.iterdir()), [])


class ManifestAndSymlinkIntegrity(unittest.TestCase):
    def test_nested_manifest_is_bound_and_excluded_only_at_root(self):
        root = Path(support.make_workdir('manifest-nested'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        section = root / 'section'
        nested = section / 'nested'
        nested.mkdir(parents=True)
        (section / 'evidence.txt').write_text('value')
        (nested / 'manifest.json').write_text('{"nested": true}')
        files = reporting.manifest_files(section)
        self.assertIn('nested/manifest.json', files)
        self.assertNotIn('manifest.json', files)
        store.put_json(section / 'manifest.json', {'schema_version': 1, 'files': files})
        reporting.verify_manifest(section)
        (nested / 'manifest.json').write_text('{"nested": false}')
        with self.assertRaisesRegex(policy.CheckError, 'manifest.files'):
            reporting.verify_manifest(section)

    def test_manifest_files_rejects_symlink(self):
        root = Path(support.make_workdir('manifest-symlink'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / 'real.txt').write_text('x')
        (root / 'link.txt').symlink_to(root / 'real.txt')
        with self.assertRaisesRegex(policy.CheckError, 'manifest.symlink'):
            reporting.manifest_files(root)

    def test_evidence_complete_rejects_symlinked_required_file(self):
        root = Path(support.make_workdir('attempt-symlink'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        target = root / 'real.json'
        target.write_text('{}')
        for name in policy.REQUIRED_EVIDENCE_FILES:
            (root / name).symlink_to(target)
        self.assertFalse(policy.evidence_complete(root))


class ObservationEnvironment(unittest.TestCase):
    def test_collector_does_not_inherit_bearer_token(self):
        work = Path(support.make_workdir('observation-env'))
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        script = (
            'import json,sys,os\n'
            'r=json.load(sys.stdin)\n'
            'print(json.dumps({"request_id":r["request_id"],"scope":"device-wide",'
            '"source":{"collector":"env-check","saw_bearer":'
            '"WELP_RUNTIME_BEARER_TOKEN" in os.environ},'
            '"observations":{"devices":[]}}))\n')
        profile = {'deployment': {'observation': {
            'command': [sys.executable, '-B', '-c', script], 'timeout_seconds': 5}},
            'hardware': {'device': {'pci_id': '0000:00:00.0'}}}
        task = {'id': 'perf-short', 'category': 'performance'}
        destination = work / 'attempt'
        destination.mkdir()
        with patch.dict(os.environ, {'WELP_RUNTIME_BEARER_TOKEN': 'secret-value'}):
            observation.capture(profile, task, destination, 'before')
        snapshot = store.read_json(destination / 'gpu-before.json')
        self.assertEqual(snapshot['status'], 'OBSERVED', snapshot)
        self.assertFalse(snapshot['source']['saw_bearer'])


class VerificationDistinctionAndSafety(unittest.TestCase):
    def test_manifest_only_section_is_distinct_from_replay_verified(self):
        campaign = Path(support.make_workdir('manifest-only-campaign'))
        self.addCleanup(shutil.rmtree, campaign, ignore_errors=True)
        section = campaign / 'sections' / 'diagnostic'
        section.mkdir(parents=True)
        (section / 'evidence.txt').write_text('diagnostic')
        files = reporting.manifest_files(section)
        store.put_json(section / 'manifest.json', {'files': files})
        record = release_validation.validate_campaign(campaign)
        result = record['sections'][0]
        self.assertTrue(result['verified'])
        self.assertEqual(result['verification'], 'manifest_only')
        self.assertTrue(record['all_finalized_sections_verified'])
        self.assertFalse(record['all_finalized_sections_replay_verified'])

    def test_release_readiness_ignores_software_test_baseline(self):
        baseline = {'section': 'baseline', 'present': True, 'verified': True,
                    'profile_id': 'p-1', 'evidence_kind': 'SOFTWARE_TEST'}
        self.assertIsNone(release_validation._evaluation_from_record(
            {'campaign': 'c', 'sections': [baseline],
             'all_finalized_sections_verified': True,
             'all_finalized_sections_replay_verified': True}))
        real = {**baseline, 'evidence_kind': 'REAL_MODEL'}
        self.assertIsNotNone(release_validation._evaluation_from_record(
            {'campaign': 'c', 'sections': [real],
             'all_finalized_sections_verified': True,
             'all_finalized_sections_replay_verified': True}))

    def test_public_safe_rejects_private_keys_and_values(self):
        publication.public_safe({'model': 'qwen3.5-9b', 'url': 'https://github.com/WumboLabs/welp'})
        for value in ({'api_key': 'value'}, {'note': '/opt/private/file'},
                      {'note': 'Bearer abcdefgh12345678'},
                      {'note': 'http://192.168.1.20/x'}, {'note': 'host.local'},
                      {'note': '-----BEGIN PRIVATE KEY-----'}):
            with self.subTest(value=value):
                with self.assertRaisesRegex(policy.CheckError, 'publication.public_safety'):
                    publication.public_safe(value)

    def test_forward_argv_uses_declared_host_and_ports(self):
        profile = {'runtime': {'serve': {'endpoint': 'http://127.0.0.1:20001'}},
                   'deployment': {'inference_host': 'example-host', 'remote_serve_port': 18080}}
        argv = policy.forward_argv(profile)
        self.assertIn('127.0.0.1:20001:127.0.0.1:18080', argv)
        self.assertIn('example-host', argv)
        self.assertNotIn('wumboserver', argv)
        bad = {'runtime': {'serve': {'endpoint': 'http://127.0.0.1:20001'}},
               'deployment': {'inference_host': 'example-host'}}
        with self.assertRaises(policy.CheckError):
            policy.forward_argv(bad)


class CandidateScratch(unittest.TestCase):
    def setUp(self):
        bases = (Path(__file__).resolve().parents[3], Path(__file__).resolve().parents[1])
        path = next((base / 'launch' / 'welp' for base in bases
                     if (base / 'launch' / 'welp').is_file()), None)
        if path is None:
            self.skipTest('workspace launch/welp is not present in this source tree')
        loader = importlib.machinery.SourceFileLoader('launch_welp_att96', str(path))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        self.verified_candidate = module.verified_candidate

    def test_candidate_scratch_content_is_refused(self):
        root = Path(support.make_workdir('candidate-scratch'))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / 'welp_next').mkdir()
        (root / 'welp_next' / '__init__.py').write_text('')
        (root / 'welp_next' / '__main__.py').write_text('')
        index = root / 'PUBLICATION-MANIFEST.json'
        index.write_text(json.dumps(_candidate_manifest(root)) + '\n')
        index.chmod(0o644)
        sha = hashlib.sha256(index.read_bytes()).hexdigest()
        self.assertEqual(self.verified_candidate(str(root), sha), root.resolve())
        scratch = root / 'tmp'
        scratch.mkdir()
        (scratch / 'unverified.py').write_text('print("unverified")\n')
        with self.assertRaisesRegex(ValueError, 'unexpected candidate scratch content'):
            self.verified_candidate(str(root), sha)


if __name__ == '__main__':
    unittest.main()
