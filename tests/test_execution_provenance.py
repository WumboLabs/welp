"""Prospective execution provenance: fail-closed dispatch capture of supplied
environment metadata plus the directly measured local inventory.

Regression for inherited provenance: fresh campaign
profiles derived from an accepted baseline deployment profile silently
inherited its historical ``environment`` source-inventory hash and operator
authorization wording. The framework now requires, at every NEW REAL_MODEL
dispatch, a campaign-bound ``campaign-provenance.json`` record declaring THIS
campaign's operator authorization and source inventory; a profile carrying
inherited historical values cannot dispatch unless they match that record,
and a record copied from another campaign never verifies. The declared
inventory stays supplied evidence, recorded verbatim and never
equality-vetoed against measurement. Every NEW dispatch also records ``observed_inventory``: a
directly measured on-disk snapshot of the local framework source and fixture
trees (deterministic per-file identities, symlinks as symlinks, absent or
unreadable entries recorded honestly), kept strictly separate from the
supplied declaration and claiming nothing about interpreter-loaded bytes.
Non-REAL_MODEL dispatches capture without a record, and identities recorded
before this contract resume unchanged — no retroactive capture and no
rewrite of historical evidence.
"""
import contextlib
import errno
import hashlib
import json
import os
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import support  # noqa: E402
from welp_next import coding, policy, runner, store  # noqa: E402

#: Prior campaign shape: the stale metadata a derived profile could
#: inherit verbatim. Dispatch refuses such values unless the campaign record
#: declares exactly the same, freshly authored, campaign-bound declaration.
STALE_ENVIRONMENT = {
    'operator_authorization':
        'prior campaign authorization',
    'welp_source_inventory_sha256':
        '1' * 64,
}
FRESH_AUTHORIZATION = 'fresh campaign authorization'
DECLARED_INVENTORY = {
    'path': '/sample/project/source-inventory.sha256',
    'sha256': '0' * 64,
}


def write_provenance(campaign, campaign_id, *, authorization=FRESH_AUTHORIZATION,
                     source_inventory=DECLARED_INVENTORY, **overrides):
    record = {'schema_version': 1, 'campaign': campaign_id,
              'operator': 'operator-test', 'authorization': authorization,
              'reason': 'fresh campaign execution provenance declaration',
              'declared_utc': '2026-11-28T12:00:00+00:00',
              'source_inventory': source_inventory}
    record.update(overrides)
    (Path(campaign) / policy.EXECUTION_PROVENANCE_FILENAME).write_text(
        json.dumps(record, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    return record


class CaptureSemantics(unittest.TestCase):
    """runner.execution_provenance: declared values, framework facts only."""

    def test_captures_declared_environment_verbatim(self):
        capture = runner.execution_provenance({'environment': dict(STALE_ENVIRONMENT)})
        self.assertEqual(capture['declared_environment'], STALE_ENVIRONMENT)
        # Framework-measured facts: a parseable dispatch timestamp, the
        # readable implementation attribution and the directly measured local
        # inventory. Nothing else is invented.
        datetime.fromisoformat(capture['captured_at'])
        self.assertEqual(capture['framework'], runner.software_identity())
        observed = capture['observed_inventory']
        self.assertEqual(observed['basis'], 'local_on_disk_snapshot')
        self.assertEqual(observed['loaded_code'], 'NOT_MEASURED')
        self.assertTrue(observed['source']['complete'])
        self.assertTrue(observed['fixtures']['complete'])
        self.assertIn('welp_next.runner', observed['imported_modules'])
        self.assertEqual(set(capture), {'captured_at', 'framework',
                                        'declared_environment',
                                        'observed_inventory'})

    def test_capture_is_a_copy_not_an_alias(self):
        environment = {'operator_authorization': 'current assignment'}
        profile = {'environment': environment}
        capture = runner.execution_provenance(profile)
        self.assertIsNot(capture['declared_environment'], environment)
        capture['declared_environment']['operator_authorization'] = 'tampered'
        self.assertEqual(environment['operator_authorization'], 'current assignment')

    def test_absent_environment_records_none(self):
        capture = runner.execution_provenance({})
        self.assertIsNone(capture['declared_environment'])
        datetime.fromisoformat(capture['captured_at'])

    def test_non_mapping_environment_records_none(self):
        # validate_profile rejects a non-object environment block; the capture
        # stays honest instead of crashing ahead of that fail-closed check.
        self.assertIsNone(
            runner.execution_provenance({'environment': 'stale'})['declared_environment'])


class RecordVerification(unittest.TestCase):
    """policy.campaign_execution_provenance: binding and shape, or None."""

    def setUp(self):
        self.workdir = support.make_workdir('provenance-record')
        self.addCleanup(support.shutil.rmtree, self.workdir, True)
        self.campaign = self.workdir / 'campaign'
        self.campaign.mkdir()

    def test_verified_record_round_trip(self):
        write_provenance(self.campaign, 'campaign')
        record = policy.campaign_execution_provenance(str(self.campaign), 'campaign')
        self.assertEqual(record['authorization'], FRESH_AUTHORIZATION)
        self.assertEqual(record['source_inventory'], DECLARED_INVENTORY)

    def test_missing_or_foreign_record_is_none(self):
        self.assertIsNone(
            policy.campaign_execution_provenance(str(self.campaign), 'campaign'))
        write_provenance(self.campaign, 'other-campaign')
        self.assertIsNone(
            policy.campaign_execution_provenance(str(self.campaign), 'campaign'))

    def test_malformed_records_are_none(self):
        for overrides in ({'schema_version': 2}, {'reason': None},
                          {'declared_utc': 'not-a-timestamp'},
                          {'source_inventory': {'path': '/x'}},  # sha256 missing
                          {'source_inventory': '08-welp-source-and-fixtures'},
                          {'operator': ''}):
            write_provenance(self.campaign, 'campaign', **overrides)
            self.assertIsNone(
                policy.campaign_execution_provenance(str(self.campaign), 'campaign'),
                overrides)
        # Explicit null inventory (nothing declared for this campaign) is a
        # valid, non-inheriting declaration.
        write_provenance(self.campaign, 'campaign', source_inventory=None)
        self.assertIsNotNone(
            policy.campaign_execution_provenance(str(self.campaign), 'campaign'))


class ObservedInventory(unittest.TestCase):
    """runner.observed_inventory: measured on-disk identity, honest errors."""

    def setUp(self):
        self.workdir = support.make_workdir('provenance-observed')
        self.addCleanup(support.shutil.rmtree, self.workdir, True)
        self.source = self.workdir / 'welp_next-tree'
        self.fixtures = self.workdir / 'fixtures-tree'
        (self.source / 'deep').mkdir(parents=True)
        (self.fixtures).mkdir()
        self.py = self.source / 'x.py'
        self.py.write_bytes(b'print("dispatch inventory")\n')
        self.nested = self.source / 'deep' / 'nested.json'
        self.nested.write_bytes(b'{}')
        self.fixture_file = self.fixtures / 'quality.json'
        self.fixture_file.write_bytes(b'{"tasks": []}')
        patcher = patch.multiple(runner, SOURCE_ROOT=self.source,
                                 FIXTURES_ROOT=self.fixtures)
        patcher.start()
        self.addCleanup(patcher.stop)

    def observed(self):
        return runner.observed_inventory()

    def test_regular_files_have_deterministic_identities(self):
        first, second = self.observed(), self.observed()
        self.assertEqual(first, second)
        self.assertEqual(first['source_root'], str(self.source))
        self.assertEqual(first['fixtures_root'], str(self.fixtures))
        entry = first['source']['entries']['x.py']
        self.assertEqual(entry['sha256'],
                         hashlib.sha256(b'print("dispatch inventory")\n').hexdigest())
        self.assertEqual(entry['bytes'], len(b'print("dispatch inventory")\n'))
        self.assertEqual(entry['mode'], self.py.stat().st_mode & 0o777)
        self.assertEqual(first['source']['entries']['deep/nested.json']['sha256'],
                         hashlib.sha256(b'{}').hexdigest())
        for name in ('source', 'fixtures'):
            self.assertTrue(first[name]['complete'], name)
            self.assertEqual(first[name]['snapshot_sha256'],
                             policy.digest(first[name]['entries']))
        self.assertEqual(set(first['fixtures']['entries']), {'quality.json'})
        self.assertNotIn('error', first['source'])

    def test_empty_fixture_file_identity(self):
        self.fixtures.joinpath('empty.json').write_bytes(b'')
        observed = self.observed()
        self.assertEqual(observed['fixtures']['entries']['empty.json']['sha256'],
                         hashlib.sha256(b'').hexdigest())

    def test_content_change_changes_the_measured_digest(self):
        before = self.observed()['source']['snapshot_sha256']
        self.py.write_bytes(b'changed content\n')
        after = self.observed()['source']['snapshot_sha256']
        self.assertNotEqual(before, after)
        # The fixture tree is measured separately and stays stable.
        self.assertEqual(self.observed()['fixtures']['snapshot_sha256'],
                         policy.digest(self.observed()['fixtures']['entries']))

    def test_symlinks_are_recorded_not_followed(self):
        os.symlink('x.py', self.source / 'link.py')
        os.symlink('missing-target.py', self.source / 'dangling.py')
        entries = self.observed()['source']['entries']
        self.assertEqual(entries['link.py'], {'type': 'symlink', 'target': 'x.py'})
        self.assertEqual(entries['dangling.py'],
                         {'type': 'symlink', 'target': 'missing-target.py'})
        self.assertTrue(self.observed()['source']['complete'])

    def test_unreadable_file_is_recorded_not_dropped(self):
        if os.geteuid() == 0:
            self.skipTest('root reads every file; error behavior untestable')
        self.py.chmod(0o000)
        self.addCleanup(self.py.chmod, 0o644)
        observed = self.observed()
        entry = observed['source']['entries']['x.py']
        self.assertIsNone(entry['sha256'])
        self.assertIn('error', entry)
        self.assertFalse(observed['source']['complete'])
        # The manifest including its honest error is still deterministic.
        self.assertEqual(observed['source']['snapshot_sha256'],
                         policy.digest(observed['source']['entries']))

    def test_unreadable_directory_is_recorded_not_dropped(self):
        if os.geteuid() == 0:
            self.skipTest('root reads every directory; error behavior untestable')
        hidden = self.source / 'deep'
        hidden.chmod(0o000)
        self.addCleanup(hidden.chmod, 0o755)
        observed = self.observed()
        self.assertEqual(observed['source']['entries']['deep/']['type'],
                         'unreadable_directory')
        self.assertNotIn('deep/nested.json', observed['source']['entries'])
        self.assertFalse(observed['source']['complete'])

    def test_special_file_is_recorded_not_read(self):
        try:
            os.mkfifo(self.fixtures / 'pipe', 0o600)
        except (OSError, AttributeError):
            self.skipTest('mkfifo unavailable')
        entry = self.observed()['fixtures']['entries']['pipe']
        self.assertEqual(entry, {'type': 'special', 'mode': 0o600})

    def test_absent_root_is_recorded_honestly(self):
        with patch.object(runner, 'FIXTURES_ROOT',
                          self.workdir / 'fixtures-absent'):
            observed = runner.observed_inventory()
        self.assertFalse(observed['fixtures']['complete'])
        self.assertEqual(observed['fixtures']['entries'], {})
        self.assertIn('fixtures-absent', observed['fixtures']['error'])
        self.assertEqual(observed['fixtures']['snapshot_sha256'],
                         policy.digest({}))
        # The source tree is still measured; absence is per-root, not global.
        self.assertTrue(observed['source']['complete'])

    def test_truncation_is_flagged_not_silent(self):
        for i in range(4):
            (self.source / f'filler-{i}.txt').write_bytes(b'x')
        with patch.object(runner, 'INVENTORY_MAX_FILES', 2):
            observed = runner.observed_inventory()
        self.assertTrue(observed['source']['entries']['__inventory_truncated__'])
        self.assertFalse(observed['source']['complete'])

    def test_source_bytecode_cache_is_excluded_with_recorded_marker(self):
        cache = self.source / '__pycache__'
        cache.mkdir()
        (cache / 'x.cpython-314.pyc').write_bytes(b'bytecode bytes')
        observed = self.observed()
        self.assertEqual(observed['source']['entries']['__pycache__/'],
                         {'type': 'excluded_bytecode_cache'})
        self.assertNotIn('__pycache__/x.cpython-314.pyc',
                         observed['source']['entries'])
        self.assertTrue(observed['source']['complete'])
        # Cache content does not affect the measured source digest.
        (cache / 'x.cpython-314.pyc').write_bytes(b'different bytecode')
        self.assertEqual(self.observed()['source']['snapshot_sha256'],
                         observed['source']['snapshot_sha256'])

    def test_fixture_tree_keeps_every_content_directory(self):
        # The exclusion is source-only: a fixture tree's __pycache__ (e.g. a
        # repository fixture) is fixture CONTENT and stays measured.
        cache = self.fixtures / '__pycache__'
        cache.mkdir()
        (cache / 'fixture-artifact.pyc').write_bytes(b'fixture content')
        observed = self.observed()
        self.assertEqual(
            observed['fixtures']['entries']['__pycache__/fixture-artifact.pyc'][
                'sha256'],
            hashlib.sha256(b'fixture content').hexdigest())
        self.assertNotIn('__pycache__/', observed['fixtures']['entries'])

    def test_racing_entry_degrades_capture_without_crashing(self):
        # DirEntry predicates/stat can raise mid-race; the capture must
        # record the honest error instead of crashing the dispatch.
        class RacyEntry:
            name = 'racy.py'
            path = str(self.source / 'racy.py')
            def is_symlink(self):
                raise OSError(errno.EIO, 'raced away')
        def fake_scandir(path):
            @contextlib.contextmanager
            def listing():
                yield iter([RacyEntry()] if str(path) == str(self.source) else [])
            return listing()
        with patch('welp_next.runner.os.scandir', fake_scandir):
            entries, complete, error = runner._inventory_tree(self.source)
            # The degraded manifest is still deterministic.
            observed_digest = runner.observed_inventory()['source']['snapshot_sha256']
        self.assertEqual(entries['racy.py'],
                         {'type': 'entry_error', 'error': '[Errno 5] raced away'})
        self.assertFalse(complete)
        self.assertIsNone(error)
        self.assertEqual(observed_digest, policy.digest(entries))

    def test_imported_modules_are_listed_without_content_claims(self):
        observed = self.observed()
        module = observed['imported_modules']['welp_next.runner']
        self.assertEqual(set(module), {'file'})
        self.assertTrue(str(module['file']).endswith('runner.py'))
        self.assertNotEqual(observed['loaded_code'], 'MEASURED')


class ObservedDispatchTiming(unittest.TestCase):
    """The measured inventory is taken at each NEW dispatch and never
    recomputed, refreshed or rewritten on resume."""

    def setUp(self):
        self.workdir = support.make_workdir('provenance-observed-timing')
        self.addCleanup(support.shutil.rmtree, self.workdir, True)
        self.source = self.workdir / 'welp_next-tree'
        self.fixtures = self.workdir / 'fixtures-tree'
        (self.source / 'welp_next').mkdir(parents=True)
        self.fixtures.mkdir()
        self.task = self.source / 'welp_next' / 'dispatched.py'
        self.task.write_bytes(b'inventory v1\n')
        self.fixture_file = self.fixtures / 'task.json'
        self.fixture_file.write_bytes(b'{"id": 1}\n')
        patcher = patch.multiple(runner, SOURCE_ROOT=self.source,
                                 FIXTURES_ROOT=self.fixtures)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.campaign = self.workdir / 'campaign'
        self.section = self.campaign / 'sections' / 'baseline'
        self.profile = support.build_profile(self.workdir, 'http://127.0.0.1:1/v1',
                                             self.campaign)

    def test_measurement_is_live_at_each_new_dispatch(self):
        first = runner.execution_provenance({})['observed_inventory']
        self.assertEqual(
            first['source']['entries']['welp_next/dispatched.py']['sha256'],
            hashlib.sha256(b'inventory v1\n').hexdigest())
        self.task.write_bytes(b'inventory v2\n')
        second = runner.execution_provenance({})['observed_inventory']
        self.assertNotEqual(first['source']['snapshot_sha256'],
                            second['source']['snapshot_sha256'])
        self.assertEqual(
            second['source']['entries']['welp_next/dispatched.py']['sha256'],
            hashlib.sha256(b'inventory v2\n').hexdigest())

    def test_new_dispatch_records_snapshot_resume_never_refreshes(self):
        config = runner.initialize(self.profile, self.section)
        run_path = self.section / 'run.json'
        recorded = store.read_json(run_path)['execution_provenance']
        self.assertEqual(recorded['observed_inventory']['source']['snapshot_sha256'],
                         config['execution_provenance']['observed_inventory'][
                             'source']['snapshot_sha256'])
        # The tree changes after dispatch; a resume must NOT re-measure or
        # rewrite the recorded identity.
        self.task.write_bytes(b'inventory changed after dispatch\n')
        before = run_path.read_bytes()
        again = runner.initialize(self.profile, self.section)
        self.assertEqual(run_path.read_bytes(), before)
        self.assertEqual(
            again['execution_provenance']['observed_inventory'][
                'source']['snapshot_sha256'],
            recorded['observed_inventory']['source']['snapshot_sha256'])
        self.assertNotEqual(
            again['execution_provenance']['observed_inventory'][
                'source']['snapshot_sha256'],
            runner.observed_inventory()['source']['snapshot_sha256'])

    def test_real_model_dispatch_records_measurement_alongside_declaration(self):
        self.profile['evidence_kind'] = 'REAL_MODEL'
        self.profile['coverage'] = {'requirement': 'partial'}
        self.campaign.mkdir()
        write_provenance(self.campaign, self.profile['campaign_id'])
        config = runner.initialize(self.profile, self.section)
        capture = config['execution_provenance']
        self.assertEqual(capture['campaign_record']['authorization'],
                         FRESH_AUTHORIZATION)
        self.assertEqual(capture['declared_environment'], None)
        observed = capture['observed_inventory']
        self.assertEqual(observed['fixtures']['entries']['task.json']['sha256'],
                         hashlib.sha256(b'{"id": 1}\n').hexdigest())
        self.assertEqual(observed['fixtures']['snapshot_sha256'],
                         runner.observed_inventory()['fixtures']['snapshot_sha256'])
        self.assertEqual(observed['basis'], 'local_on_disk_snapshot')


class BaselineDispatchCapture(unittest.TestCase):
    """runner.initialize persists capture for a NEW dispatch only."""

    def setUp(self):
        self.workdir = support.make_workdir('provenance-baseline')
        self.addCleanup(support.shutil.rmtree, self.workdir, True)
        self.campaign = self.workdir / 'campaign'
        self.section = self.campaign / 'sections' / 'baseline'
        self.profile = support.build_profile(self.workdir, 'http://127.0.0.1:1/v1',
                                             self.campaign)
        self.profile['environment'] = dict(STALE_ENVIRONMENT)

    def test_new_dispatch_persists_capture(self):
        config = runner.initialize(self.profile, self.section)
        saved = store.read_json(self.section / 'run.json')
        for value in (config, saved):
            capture = value['execution_provenance']
            self.assertEqual(capture['declared_environment'], STALE_ENVIRONMENT)
            datetime.fromisoformat(capture['captured_at'])
            self.assertNotIn('campaign_record', capture)
            self.assertEqual(capture['observed_inventory']['basis'],
                             'local_on_disk_snapshot')
            self.assertTrue(
                capture['observed_inventory']['source']['complete'])
        # The recorded identity keeps the profile itself byte-equal: the
        # capture never mutates the profile or its revision attribution.
        self.assertEqual(saved['profile'], self.profile)
        self.assertEqual(saved['profile_revision'], policy.digest(self.profile))

    def test_resume_returns_recorded_capture_without_rewrite(self):
        runner.initialize(self.profile, self.section)
        path = self.section / 'run.json'
        before = path.read_bytes()
        again = runner.initialize(self.profile, self.section)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(again['execution_provenance']['declared_environment'],
                         STALE_ENVIRONMENT)

    def test_pre_contract_identity_resumes_without_capture(self):
        # A run identity recorded before this contract (no execution
        # provenance block) resumes unchanged: no retroactive capture is
        # manufactured and no historical evidence is rewritten.
        runner.initialize(self.profile, self.section)
        path = self.section / 'run.json'
        saved = store.read_json(path)
        saved.pop('execution_provenance')
        # store.put is append-only; this simulation of a run identity recorded
        # before the contract deliberately rewrites the test-workdir evidence.
        path.write_bytes(policy.canonical(saved) + b'\n')
        before = path.read_bytes()
        again = runner.initialize(self.profile, self.section)
        self.assertEqual(path.read_bytes(), before)
        self.assertNotIn('execution_provenance', again)


class RealModelDispatchGate(unittest.TestCase):
    """A NEW REAL_MODEL dispatch fails closed without its own campaign
    provenance record; inherited historical metadata cannot dispatch."""

    def setUp(self):
        self.workdir = support.make_workdir('provenance-realmodel')
        self.addCleanup(support.shutil.rmtree, self.workdir, True)
        self.campaign = self.workdir / 'campaign'
        self.section = self.campaign / 'sections' / 'baseline'
        self.profile = support.build_profile(self.workdir, 'http://127.0.0.1:1/v1',
                                             self.campaign)
        self.profile['evidence_kind'] = 'REAL_MODEL'
        self.profile['coverage'] = {'requirement': 'partial'}
        self.campaign.mkdir()

    def test_new_dispatch_without_record_is_refused_before_evidence(self):
        self.profile['environment'] = dict(STALE_ENVIRONMENT)
        with self.assertRaises(policy.CheckError) as ctx:
            runner.initialize(self.profile, self.section)
        self.assertIn('execution_provenance', str(ctx.exception))
        self.assertIn('campaign-provenance.json', str(ctx.exception))
        # Fail-closed before any evidence: the section directory (created by
        # the repeatable-initialization convention) holds no recorded files.
        self.assertEqual(list(self.section.iterdir()), [])

    def test_campaign_record_admits_dispatch_and_is_recorded(self):
        write_provenance(self.campaign, self.profile['campaign_id'])
        config = runner.initialize(self.profile, self.section)
        saved = store.read_json(self.section / 'run.json')
        for value in (config, saved):
            record = value['execution_provenance']['campaign_record']
            self.assertEqual(record['authorization'], FRESH_AUTHORIZATION)
            self.assertEqual(record['source_inventory'], DECLARED_INVENTORY)
            datetime.fromisoformat(value['execution_provenance']['captured_at'])
        self.assertEqual(saved['profile_revision'], policy.digest(self.profile))

    def test_stale_inherited_authorization_wording_is_refused(self):
        self.profile['environment'] = dict(STALE_ENVIRONMENT)
        write_provenance(self.campaign, self.profile['campaign_id'])
        with self.assertRaises(policy.CheckError) as ctx:
            runner.initialize(self.profile, self.section)
        self.assertIn('operator_authorization', str(ctx.exception))
        self.assertIn('historical profile wording', str(ctx.exception))

    def test_stale_inherited_inventory_hash_is_refused(self):
        self.profile['environment'] = {
            'welp_source_inventory_sha256': STALE_ENVIRONMENT[
                'welp_source_inventory_sha256']}
        write_provenance(self.campaign, self.profile['campaign_id'],
                         source_inventory=dict(DECLARED_INVENTORY,
                                               sha256='9' * 64))
        with self.assertRaises(policy.CheckError) as ctx:
            runner.initialize(self.profile, self.section)
        self.assertIn('welp_source_inventory_sha256', str(ctx.exception))
        self.assertIn('historical inventory', str(ctx.exception))

    def test_profile_inventory_with_undeclared_record_is_refused(self):
        self.profile['environment'] = {
            'welp_source_inventory_sha256': STALE_ENVIRONMENT[
                'welp_source_inventory_sha256']}
        write_provenance(self.campaign, self.profile['campaign_id'],
                         source_inventory=None)
        with self.assertRaises(policy.CheckError) as ctx:
            runner.initialize(self.profile, self.section)
        self.assertIn('declares no source inventory', str(ctx.exception))

    def test_matching_fresh_declaration_dispatches(self):
        self.profile['environment'] = {
            'operator_authorization': FRESH_AUTHORIZATION,
            'welp_source_inventory_sha256': DECLARED_INVENTORY['sha256'],
        }
        write_provenance(self.campaign, self.profile['campaign_id'])
        config = runner.initialize(self.profile, self.section)
        self.assertEqual(
            config['execution_provenance']['campaign_record']['authorization'],
            FRESH_AUTHORIZATION)

    def test_copied_record_from_another_campaign_is_refused(self):
        write_provenance(self.campaign, 'other-campaign')
        with self.assertRaises(policy.CheckError) as ctx:
            runner.initialize(self.profile, self.section)
        self.assertIn('campaign-provenance.json', str(ctx.exception))

    def test_resume_of_recorded_identity_never_re_gates(self):
        write_provenance(self.campaign, self.profile['campaign_id'])
        runner.initialize(self.profile, self.section)
        path = self.section / 'run.json'
        saved = store.read_json(path)
        saved.pop('execution_provenance')
        path.write_bytes(policy.canonical(saved) + b'\n')
        # The record file is gone and the identity predates the contract:
        # recovery must proceed unchanged, without demanding provenance.
        (self.campaign / policy.EXECUTION_PROVENANCE_FILENAME).unlink()
        before = path.read_bytes()
        again = runner.initialize(self.profile, self.section)
        self.assertEqual(path.read_bytes(), before)
        self.assertNotIn('execution_provenance', again)


class ActualDispatchCapture(unittest.TestCase):
    """A real section dispatch persists the capture into recorded evidence."""

    def test_coding_run_persists_capture_into_run_identity(self):
        workdir = support.make_workdir('provenance-dispatch')
        self.addCleanup(support.shutil.rmtree, workdir, True)
        campaign = workdir / 'coding-campaign'
        campaign.mkdir()
        profile = support.build_profile(workdir, 'http://127.0.0.1:1/v1', campaign)
        profile['framework'] = {'version': policy.FRAMEWORK_M2,
                                'methodology': policy.METHODOLOGY_M2}
        profile['capabilities'] = {'native_tools': True, 'context_meter': True,
                                   'sandbox': True,
                                   'qualification_source': 'SOFTWARE_TEST',
                                   'isolation_approval': 'SOFTWARE_TEST'}
        profile['sampling']['qualification_source'] = \
            str(Path(support.__file__).resolve())
        profile['environment'] = dict(STALE_ENVIRONMENT)
        fixture, tasks = coding.load_tasks()
        def payload(content):
            return (200, support.canonical(
                support.envelope(content, 'stop')) + b'\n')
        payloads = {uid: payload('I was unable to complete this task.')
                    for uid in tasks}
        server = support.SyntheticEndpoint(
            tasks_by_id=tasks, payloads=payloads,
            echo_provider=lambda: {**support.identity_echo(profile),
                                   'sampling': policy.sampling_settings(profile)})
        server.start()
        self.addCleanup(server.stop)
        profile['runtime']['serve']['endpoint'] = server.endpoint_url
        gate = {'decisions': {'result': {'decisions': {'coding': {
            'decision': 'ADVANCE', 'reason': 'recorded test decision',
            'exploratory_authorization': None}}}}}
        section = campaign / 'sections' / 'coding'
        with patch('welp_next.m3.decisions', return_value=gate):
            coding.run(profile)
        saved = store.read_json(section / 'run.json')
        capture = saved['execution_provenance']
        # The ACTUAL dispatch recorded what the profile declared, bound to
        # this dispatch time. SOFTWARE_TEST captures without a record; the
        # framework asserts nothing about the declared values' currency.
        self.assertEqual(capture['declared_environment'], STALE_ENVIRONMENT)
        datetime.fromisoformat(capture['captured_at'])
        self.assertEqual(capture['framework'], runner.software_identity())
        self.assertNotIn('campaign_record', capture)
        # The ACTUAL dispatch measured the real local trees at dispatch time:
        # the recorded fixtures manifest equals a fresh measurement of the
        # unchanged tree, per file and in aggregate.
        live = runner.observed_inventory()
        self.assertEqual(capture['observed_inventory']['fixtures'],
                         live['fixtures'])
        self.assertEqual(capture['observed_inventory']['source']['snapshot_sha256'],
                         live['source']['snapshot_sha256'])
        # The captured profile itself is byte-equal: no retroactive rewrite.
        self.assertEqual(saved['profile'], profile)
        recorded = store.read_json(section / 'profile.json')
        self.assertEqual(recorded['environment'], STALE_ENVIRONMENT)


if __name__ == '__main__':
    unittest.main()
