"""One reviewed v1.6.0 Core continuity decision; never grants execution."""
import ast
import copy
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from . import policy, runner

# Content identities of the accepted qualification and predecessor proofs, not
# paths to the private campaign evidence. The operator supplies those paths.
_LEGACY = '757b2d4e7dc7c5b2db129bdb488248cb6e89000369449b92c47d0005d9dadf58'
_LEGACY_RECEIPT = '4013e7e53039e1c5690b23cc6006c8f74dc7fe5a6bfb03a71c99d62796304e95'
_V4 = 'a20253343aee73902f2febe06b51bfb5b2ecb33ed1fd9b5fcaa99088054896d7'
_ATT40 = 'ce7585486c92bf8468081bb1f825e4255b9c53c613793445b1727d3e99ae7a4a'
_REPLAY = {'source': '16d6b22f1e0c49adef0eb21d965a6922645f24008ee2421cf2539a05453fd326',
           'fixtures': '7fe6fefbda23359519e21052fceaf8365476a35d6e5d9fd985e691ffbbf4d1af'}
_ROUTES = ((0, 'advanced-tool-use', '8cb971a3cb43a95921de9a29cd41af2195f504c718da8ca39e009e7604886072'),
           (2, 'advanced-reasoning', '581156f166c938999155c399d2879ae9110f9f08c9dbb321928e21344b45d202'))
_OPERATIONAL_TESTS = {
    'coding': 'test_core_v4_advanced.CoreV4Advanced.test_ordinary_coding',
    'long-context': 'test_core_v4_advanced.CoreV4Advanced.test_ordinary_long_context',
    'reasoning': 'test_core_v4_advanced.CoreV4Advanced.test_ordinary_reasoning',
    'tool-use': 'test_core_v4_advanced.CoreV4Advanced.test_ordinary_tool_use',
}
# These are the scientific/native boundary mechanisms, not the intentionally
# changed authorization and planning wrappers. Their dependencies are pinned
# below as whole scorer files, fixtures, and policy contracts.
_FUNCTIONS = {
    'advanced_tool_use.py': ('_native_tools', 'load_tasks', '_identity', '_validate_attempt'),
    'advanced_reasoning.py': ('load_tasks', '_identity', '_validate_attempt'),
    'runner.py': ('wants_streaming', '_native_llama_cpp', 'request_body', '_dispatch',
                  '_fatal_condition', 'assess_response', 'reconstruct_response',
                  '_timings', '_usage_source', '_followups', '_repetitions',
                  '_reject_preloaded_answers', '_assistant_message', '_message_tool_calls',
                  '_tool_content', '_tool_executor', '_parse_tool_call', '_tool_bound',
                  '_run_tool', '_sandbox_record', '_repeat_summary', 'attempt_exchanges',
                  'conversation_messages', '_validate_tool_events', '_validate_sandbox_record'),
    'policy.py': ('task_budget', 'sampling_settings', 'validate_echo', 'derive_outcome'),
    'baseline.py': ('_scorer', '_facets_for', '_evaluate_probe_check', '_score_probe',
                    '_reject_duplicate_keys', '_json_schema_check', '_json_type_matches',
                    '_score_advanced_tool_use'),
}
_FILES = ('scoring.py', 'scorers/score_reliability.py', 'scorers/safety_review.py',
          'scorers/advanced_tools.py', 'scorers/quality_checks.py')
_FIXTURES = ('fixtures/tool_use/advanced-tasks.json', 'fixtures/reasoning/advanced-tasks.json')


def _require(condition, message):
    if not condition:
        raise policy.CheckError('release.continuity: ' + message)


def _path(value):
    _require(isinstance(value, str) and Path(value).is_absolute(), 'absolute local path required')
    return Path(value).resolve()


def _bound(binding, expected=None):
    path = _path(binding['path'])
    digest = policy.file_sha(path)
    _require(digest == binding['sha256'] and (expected is None or digest == expected),
             'accepted input digest mismatch')
    return path


def _json(path):
    return json.loads(path.read_bytes())


def _inventory(root):
    inventory = runner.observed_inventory(root / 'welp_next', root / 'fixtures')
    _require(all(inventory[k]['complete'] for k in ('source', 'fixtures')), 'incomplete implementation inventory')
    return inventory


def _identity(inventory):
    return {key: inventory[key]['snapshot_sha256'] for key in ('source', 'fixtures')}


def _contracts(candidate, original):
    for filename, names in _FUNCTIONS.items():
        def functions(root):
            tree = ast.parse((root / 'welp_next' / filename).read_bytes())
            return {node.name: ast.dump(node, include_attributes=False) for node in tree.body
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        old, new = functions(original), functions(candidate)
        _require(all(name in old and old[name] == new.get(name) for name in names),
                 f'changed historical scientific/native contract: {filename}')
    for name in _FILES:
        _require((original / 'welp_next' / name).read_bytes() == (candidate / 'welp_next' / name).read_bytes(),
                 f'changed historical scorer: {name}')
    for name in _FIXTURES:
        _require((original / name).read_bytes() == (candidate / name).read_bytes(),
                 f'changed historical Advanced fixture: {name}')


def _publication(binding, inventory, candidate):
    path = _bound(binding)
    _require(path == candidate / 'PUBLICATION-MANIFEST.json', 'manifest is not from the candidate tree')
    manifest = _json(path)
    _require(manifest['schema'] == 'welp-public-source-manifest/1'
             and 'v1.6.0' in manifest['release'], 'not the v1.6.0 publication manifest')
    files = manifest['files']
    rows = {row['path']: row for row in files}
    _require(len(rows) == len(files), 'duplicate publication manifest paths')
    for name, row in rows.items():
        rel = Path(name)
        _require(isinstance(name, str) and not rel.is_absolute() and '..' not in rel.parts
                 and rel.parts and str(rel) == name, 'unsafe publication manifest path')
        file = candidate / rel
        _require(file.resolve() == file and file.is_file() and not file.is_symlink()
                 and file.stat().st_size == row['bytes']
                 and file.stat().st_mode & 0o777 == row['mode']
                 and policy.file_sha(file) == row['sha256'], 'publication manifest file mismatch')
    for tree, prefix in (('source', 'welp_next/'), ('fixtures', 'fixtures/')):
        entries = inventory[tree]['entries']
        _require(all('sha256' in row or row == {'type': 'excluded_bytecode_cache'}
                     for row in entries.values()), 'non-regular candidate implementation entry')
        actual = {prefix + name: row for name, row in entries.items() if 'sha256' in row}
        published = {name: row for name, row in rows.items() if name.startswith(prefix)}
        _require(actual.keys() == published.keys() and all(
            all(published[name].get(key) == value for key, value in row.items())
            for name, row in actual.items()), 'publication manifest does not bind candidate implementation')
    return policy.file_sha(path)


def _operational(receipt_binding, log_binding, implementation, manifest_sha):
    receipt = _json(_bound(receipt_binding))
    log_path = _bound(log_binding)
    _require(receipt['schema'] == 'welp-v1.6.0-model-free-operational/1'
             and receipt['implementation'] == implementation
             and receipt['publication_manifest_sha256'] == manifest_sha
             and receipt['log_sha256'] == policy.file_sha(log_path), 'operational proof binding mismatch')
    regression = receipt['regression']
    _require(type(regression['executed']) is int and regression['executed'] > 0
             and type(regression['passed']) is int and regression['passed'] == regression['executed']
             and all(type(regression[key]) is int and regression[key] == 0
                     for key in ('failures', 'errors', 'skips', 'warnings')),
             'operational regression is not complete and passing')
    tests = receipt['tests']
    _require(tests == _OPERATIONAL_TESTS, 'operational route controls incomplete')
    log = log_path.read_text()
    successes = re.findall(r'^test_\w+ \(([^()]+)\) \.\.\. ok\s*$', log, re.MULTILINE)
    _require(len(successes) == regression['executed'] and len(set(successes)) == len(successes)
             and all(isinstance(name, str) and name in successes for name in tests.values())
             and re.search(r'^Ran ' + str(regression['executed']) + r' tests? in .+s\s*$', log, re.MULTILINE)
             and re.search(r'^OK\s*$', log, re.MULTILINE)
             and not re.search(r'\b\w*Warning:', log, re.IGNORECASE),
             'operational log does not prove the named passing tests')
    return {'receipt_sha256': receipt_binding['sha256'], 'log_sha256': receipt['log_sha256'],
            'tests': tests, 'regression': regression}


def _child(root, script, args, env=None):
    try:
        data = subprocess.check_output([sys.executable, '-I', '-S', '-B', '-c', script,
                                        str(root), *args], env=env, timeout=120)
        return json.loads(data)
    except (subprocess.SubprocessError, ValueError) as exc:
        raise policy.CheckError(f'release.continuity: pinned offline replay failed: {exc}') from exc


_PLAN_SCRIPT = '''
import json, sys
sys.path.insert(0,sys.argv[1])
from unittest.mock import patch
from welp_next import advanced_reasoning, advanced_tool_use, preflight, runner, store
module = advanced_tool_use if sys.argv[2] == 'advanced-tool-use' else advanced_reasoning
with (patch.object(runner, '_http_exchange', side_effect=AssertionError('network forbidden')),
      patch.object(preflight, 'open_request', side_effect=AssertionError('network forbidden')),
      patch.object(store, 'locked', side_effect=AssertionError('campaign mutation forbidden'))):
 print(json.dumps(module.plan(json.loads(sys.argv[3]))))
'''


def core_continuity_readiness(record_path, record):
    """Verify the explicit, candidate-bound historical mechanism provision."""
    from .release_validation import core_release_readiness
    try:
        _require(record['schema'] == 'welp-core-release-qualification/1'
                 and record['decision'] == 'HUMAN_ACCEPTED', 'owner-reviewed record required')
        c = record['continuity']
        _require(set(record) == {'schema', 'decision', 'continuity'}, 'unexpected qualification fields')
        candidate = Path(__file__).resolve().parents[1]
        inventory = _inventory(candidate)
        implementation = _identity(inventory)
        _require(implementation == c['candidate']['implementation'], 'candidate implementation mismatch')
        manifest_sha = _publication(c['candidate']['publication_manifest'], inventory, candidate)
        operational = _operational(c['operational_receipt'], c['operational_log'], implementation, manifest_sha)
        replay = _path(c['legacy_replay_root'])
        _require(_identity(_inventory(replay)) == _REPLAY, 'historical replay implementation mismatch')
        _contracts(candidate, replay)
        legacy_path = _bound(c['legacy_qualification'], _LEGACY)
        legacy_receipt = _json(_bound(c['legacy_receipt'], _LEGACY_RECEIPT))
        legacy = core_release_readiness(legacy_path)
        _require(legacy == legacy_receipt and legacy['ready'] is True, 'historical qualification receipt changed')
        v4_path = _bound(c['v4_qualification'], _V4)
        v4_record = _json(v4_path)
        v4 = core_release_readiness(v4_path)
        _require(len(v4['baselines']) == 3 and not v4['advanced'] and not v4['ready']
                 and all(row['methodology'] == policy.METHODOLOGY_M4 for row in v4['baselines']),
                 'accepted /4 Baseline cohort mismatch')
        proof = _json(_bound(c['att40_receipt'], _ATT40))
        historical = []
        for index, section, manifest in _ROUTES:
            old_baseline = legacy['baselines'][index]
            baseline = v4['baselines'][index]
            prior = [item for item in legacy['advanced'] if item['section'] == section
                     and item['manifest_sha256'] == manifest]
            _require(len(prior) == 1 and prior[0]['baseline_manifest_sha256'] == old_baseline['manifest_sha256'],
                     'historical route or Baseline binding mismatch')
            old_profile = _json(Path(old_baseline['campaign_root']) / 'sections/baseline/run.json')['profile']
            profile = _json(Path(baseline['campaign_root']) / 'sections/baseline/run.json')['profile']
            _require(all(old_profile.get(key) == profile.get(key)
                         for key in ('model', 'runtime', 'hardware', 'deployment')),
                     'historical and /4 deployments differ')
            cohort = proof['cohort'][index]
            branches = [row for row in cohort['branches'] if row['section'] == section]
            _require(len(branches) == 1 and cohort['source_manifest_sha256'] == baseline['manifest_sha256']
                     and cohort['witness_decision_sha256'] == baseline['witness_sha256'],
                     'ATT40 source binding mismatch')
            branch = branches[0]
            raw_target = Path(branch['target_root'])
            _require(raw_target.is_absolute() and not raw_target.is_symlink(), 'invalid ATT40 target')
            target = raw_target.resolve()
            _require(not target.exists(), 'ATT40 target is no longer pristine')
            recipient = copy.deepcopy(profile)
            recipient.update(campaign_id=target.name, campaign_root=str(target))
            recipient.setdefault('deployment', {})['reuse_baseline'] = {
                'campaign_root': baseline['campaign_root'], 'section_manifest_sha256': baseline['manifest_sha256']}
            _require(policy.digest(recipient) == branch['target_profile_revision'], 'ATT40 target profile changed')
            env = dict(os.environ, WELP_BASELINE_REPLAY_ROOT=v4_record['baselines'][index]['replay_root'])
            planned = _child(candidate, _PLAN_SCRIPT, [section, json.dumps(recipient)], env=env)
            _require(planned['gate'] == branch['gate'] and policy.digest(planned['gate']) == branch['gate_sha256']
                     and planned['fixture_sha256'] == branch['fixture_sha256'] == prior[0]['fixture_sha256']
                     and planned['profile_revision'] == branch['target_profile_revision']
                     and planned['preflight']['ok'] is True
                     and planned['preflight']['contact'] == {'endpoint': False, 'gpu': False},
                     'candidate does not reproduce the exact ATT40 /4 gate')
            historical.append({'section': section, 'legacy_manifest_sha256': manifest,
                               'legacy_outcomes': prior[0]['outcomes'],
                               'recorded_legacy_implementation': prior[0]['implementation'],
                               'legacy_verification': 'canonical with pinned source Baseline',
                               'v4_baseline_manifest_sha256': baseline['manifest_sha256'],
                               'v4_gate_sha256': branch['gate_sha256'], 'v4_execution_credit': 0})
        return {'qualification_sha256': policy.file_sha(record_path), 'ready': True,
                'basis': 'v1.6.0 reviewed historical mechanism continuity',
                'candidate_implementation': implementation, 'publication_manifest_sha256': manifest_sha,
                'baseline_coverage': v4['baseline_coverage'], 'witness_coverage': v4['witness_coverage'],
                'advanced_coverage': v4['advanced_coverage'], 'baselines': v4['baselines'], 'advanced': [],
                'historical_mechanism_coverage': historical, 'v4_advanced_executions': 0,
                'operational_proof': operational}
    except policy.CheckError:
        raise
    except (KeyError, TypeError, ValueError, OSError, SyntaxError) as exc:
        raise policy.CheckError(f'release.continuity: invalid record or missing evidence: {exc}') from exc
