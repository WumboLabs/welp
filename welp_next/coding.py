"""Advanced Coding section — gated Model-side specialist section.

Purpose (SPEC §4.1/§4.7): measure the ability to produce, debug, modify and
verify functioning software — distinct from the Agentic repository task, which
evaluates autonomous multi-step execution and decision-making. The section
reuses the accepted M2 coding machinery verbatim: sandbox-executed frozen
unittest oracles (`coding_sandbox` scorer + `sandbox` boundary), profile
task budgets (`policy.task_budget`; coding category override), decisive
format-failure rules, and attempt accounting. Attempts are committed under
the M2 methodology pin by `runner.execute`; this module owns the section
inventory (three frozen authored tasks, versioned by methodology: the
historical `fixtures/coding/advanced-tasks.json` and the corrected
`fixtures/coding/advanced-tasks-v2.json`), the advancement gate, and section
status/report/recovery.

Gate: the section runs only on a recorded `ADVANCE` decision for `coding`
(e.g. capability-witness/2) computed by `m3.decisions` from the campaign's
finalized baseline, or an explicit EXPLORATORY authorization — never on a
caller assertion. Weak baselines defer; they are never permanently
disqualified (SPEC §4.5).

Fault attribution stays with the existing outcome machinery: model failures
are FAIL, boundary unavailability is INVALID, transport deadline is
BUDGET-limited, device events are fatal safety stops.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys

from . import m3, policy, preflight, reporting, runner, store

SECTION = 'coding'
# Versioned section inventory. coding-advanced/1 is the frozen historical
# inventory: its advanced-repair-multi-01 task asserted a failing suite while
# supplying an already-correct app/cart.py, so an unchanged echo passed the
# frozen oracle (confirmed in the 2026-11-18 Batch 03 scientific review). It
# is retained byte-identical for offline reconstruction of its finalized
# sections and is no longer dispatchable. coding-advanced/2 is the prospective
# corrected construct — the same three tasks with a genuinely defective
# supplied file — and is the default for new dispatch.
METHODOLOGY = 'coding-advanced/1'
DEFAULT_METHODOLOGY = 'coding-advanced/2'
FIXTURE_RELPATH = 'fixtures/coding/advanced-tasks.json'
METHODOLOGIES = {
    METHODOLOGY: {'fixture': FIXTURE_RELPATH, 'dispatch': False},
    DEFAULT_METHODOLOGY: {'fixture': 'fixtures/coding/advanced-tasks-v2.json',
                          'dispatch': True},
}
_ALLOWED_CONFIG_KEYS = frozenset({'methodology'})


def _fail(field, message):
    raise policy.CheckError(f'{field}: {message}', field=field)


def section_path(campaign):
    return Path(campaign) / 'sections' / SECTION


def load_tasks(methodology=None):
    """Version-specific frozen inventory. Without a selection the current
    dispatchable methodology loads; coding-advanced/1 loads only to
    reconstruct its preserved historical sections."""
    methodology = methodology or DEFAULT_METHODOLOGY
    spec = METHODOLOGIES.get(methodology)
    if spec is None:
        _fail('coding.methodology', f'unsupported methodology {methodology!r}')
    fixture = json.loads((policy.PROJECT_ROOT / spec['fixture']).read_text())
    if fixture.get('schema_version') != 1 or not fixture.get('tasks'):
        _fail('coding.fixture', 'unsupported fixture')
    if fixture.get('methodology', METHODOLOGY) != methodology:
        _fail('coding.fixture', 'fixture/methodology mismatch')
    tasks = {t['id']: t for t in fixture['tasks']}
    if len(tasks) != len(fixture['tasks']):
        _fail('coding.fixture', 'duplicate task identities')
    return fixture, tasks


def _core_source_evidence(source, recorded, *, replay_root=None):
    """Offline verification with the implementation recorded by the Baseline."""
    replay = replay_root if replay_root is not None else os.environ.get('WELP_BASELINE_REPLAY_ROOT')
    if not replay:
        return m3.baseline_evidence(source)
    return _pinned_replay(source, recorded, replay)


_REPLAY_SCRIPT = """
import json, sys
root, campaign, section = sys.argv[1:]
sys.path.append(root)
from welp_next import policy
try:
    if section:
        from welp_next import release_validation
        result = release_validation.validate_section(campaign, section)
    else:
        from welp_next import m3
        inputs = json.load(sys.stdin)
        result = (m3.baseline_evidence(campaign) if inputs is None
                  else m3.decisions(campaign, inputs))
except (policy.CheckError, OSError) as exc:
    sys.exit(str(exc))
print(json.dumps(result))
"""


def _pinned_replay(source, recorded, replay, *, section=None, inputs=None, baseline_replay_root=None):
    """Only operator-selected builds; never import a recorded source_root."""
    root = Path(replay).resolve()
    if (not Path(replay).is_absolute() or root.is_relative_to(Path(source).resolve())
            or (root / 'welp_next').is_symlink() or (root / 'fixtures').is_symlink()):
        _fail('validation.replay', 'trusted absolute replay root outside the campaign required')
    observed = runner.observed_inventory(root / 'welp_next', root / 'fixtures')
    saved = (recorded.get('execution_provenance') or {}).get('observed_inventory') or {}
    runner.verify_core_inventory(saved, observed)
    if section in (None, 'baseline'):
        # Older pinned verifiers reconstruct paths literally from their argument.
        target = store.section_path(source)
        sealed = store.read_json(target / 'model-summary.json')
        source = reporting._summary_section(target, sealed).parent.parent
    try:
        # -B alone still reads unmeasured __pycache__ entries.
        return json.loads(subprocess.check_output([
            sys.executable, '-I', '-S', '-B', '-X', 'pycache_prefix=/dev/null',
            '-c', _REPLAY_SCRIPT, str(root), str(source), section or ''],
            input=policy.canonical(inputs), stderr=subprocess.PIPE, timeout=120,
            env=(None if baseline_replay_root is None else
                 dict(os.environ, WELP_BASELINE_REPLAY_ROOT=str(baseline_replay_root)))))
    except subprocess.CalledProcessError as exc:
        _fail('validation.replay', 'pinned verifier failed: ' + exc.stderr.decode(errors='replace').strip())
    except (subprocess.TimeoutExpired, ValueError) as exc:
        _fail('validation.replay', f'pinned verifier failed: {exc}')


def _is_core_advanced_method(profile):
    return policy.is_prospective_core(profile) or policy.is_text_core_v2(profile)


def _core_advancement_gate(profile, section, source, reference, *, replay_root=None):
    if policy.is_text_core(profile) and (
            not policy.is_text_core_v2(profile)
            or section not in policy.TEXT_V2_ADVANCED_GATE_SECTIONS):
        _fail('coding.baseline', 'Text Core cannot authorize Advanced')
    if not policy.is_core_real_baseline(profile):
        _fail('coding.baseline', 'Core Advanced requires canonical REAL_MODEL evidence')
    prospective = _is_core_advanced_method(profile)
    policy.validate_profile(profile, core_baseline=True)
    baseline = store.section_path(source)
    if prospective and not (baseline / 'manifest.json').is_file():
        _fail('coding.baseline', 'prospective Core requires a finalized source Baseline')
    manifest = policy.file_sha(baseline / 'manifest.json')
    if reference is not None and manifest != reference['section_manifest_sha256']:
        _fail('coding.baseline', 'recorded manifest identity mismatch')
    config = store.read_json(baseline / 'run.json')
    recorded = config['profile']
    if policy.is_text_core(recorded) and (
            not policy.is_text_core_v2(recorded)
            or section not in policy.TEXT_V2_ADVANCED_GATE_SECTIONS):
        _fail('coding.baseline', 'Text Core cannot supply Advanced evidence')
    if not policy.compatible_profiles(recorded, profile):
        _fail('coding.baseline', 'incompatible scientific configuration')
    revision = policy.digest(profile)
    if source.resolve() == Path(profile['campaign_root']).resolve() and revision != config['profile_revision']:
        _fail('coding.baseline', 'same-campaign Core profile revision mismatch')
    evidence = _core_source_evidence(source, config, replay_root=replay_root)
    if (evidence['profile_revision'] != policy.digest(recorded)
            or evidence['manifest_sha256'] != manifest):
        _fail('coding.baseline', 'verified Baseline binding mismatch')
    value = m3._decision_record(evidence, {})
    ordinary_source = prospective and policy.ordinary_core_run(config)
    if prospective:
        witness = source / 'decisions' / (value['decision_sha256'] + '.json')
        if ((not ordinary_source or witness.is_file()) and
                (not witness.is_file() or store.read_json(witness) != value)):
            _fail('coding.baseline.witness', 'missing or altered canonical /4 witness decision')
    decisions = value['decisions']
    decision = decisions['result']['decisions'][section]['standard_eligibility']
    if decision['decision'] != 'ADVANCE':
        _fail(f'{section}.advancement', f'{decision["decision"]}; requires a canonical ADVANCE decision')
    gate = {'decision': 'ADVANCE', 'reason': decision['reason'], 'exploratory': None,
            'section': policy.ADVANCED_GATE_SECTIONS[section], 'campaign_id': profile['campaign_id'],
            'profile_id': profile['profile_id'], 'profile_revision': revision,
            'baseline': {key: evidence[key] for key in (
                'campaign_id', 'campaign_root', 'manifest_sha256', 'framework', 'methodology',
                'fixture_id', 'fixture_version', 'fixture_sha256', 'profile_id', 'profile_revision',
                'evidence_kind')},
            'witness_methodology': value['methodology'],
            'witness_definition_sha256': decisions['definition_sha256'],
            'witness_decision_sha256': value['decision_sha256']}
    if prospective:
        inventory = config['execution_provenance']['observed_inventory']
        gate['baseline']['implementation'] = {
            tree: inventory[tree]['snapshot_sha256'] for tree in ('source', 'fixtures')}
        gate['offline_only'] = not ordinary_source
    return gate


def _bind_planned_gate(gate, methodology, fixture_sha256):
    if 'offline_only' in gate:
        return {**gate, 'target_methodology': methodology,
                'target_fixture_sha256': fixture_sha256}
    return gate


def _require_live_advanced_method(profile, gate):
    if (_is_core_advanced_method(profile)
            and gate.get('offline_only') is not False):
        method = profile['framework']['methodology']
        _fail('methodology.scope', f'{method} qualification source is offline planning only')


def _verify_saved_gate(config, gate, *, historical_replay=False):
    _require_live_advanced_method(config['profile'], gate)
    if policy.is_pinned_baseline(config['profile']) and config.get('gate') != gate:
        _fail('coding.advancement', 'recorded Core Advanced gate mismatch')
    if _is_core_advanced_method(config['profile']) and (
            not policy.ordinary_core_run(config)
            or config['profile_revision'] != gate['profile_revision']
            or config['section'] != gate['section']
            or config['methodology'] != gate['target_methodology']
            or config['fixture_sha256'] != gate['target_fixture_sha256']):
        _fail('coding.advancement', 'ordinary Core Advanced target binding mismatch')
    if policy.ordinary_core_run(config):
        verify_ordinary_advanced(config, historical_replay=historical_replay)


def verify_ordinary_advanced(config, *, historical_replay=False):
    capture = config['execution_provenance']
    record = capture['campaign_record']
    gate = policy.digest(config['gate'])
    receipt = {'grant': record, 'sha256': policy.digest(record), 'checked_utc': capture['captured_at']}
    if not policy.valid_core_baseline_receipt(config['profile'], receipt,
                                              section=config['section'], gate_sha256=gate):
        _fail('validation.authorization', 'invalid recorded ordinary Advanced authorization')
    if _is_core_advanced_method(config['profile']):
        runner.verify_prospective_grant(receipt, capture, profile=config['profile'],
                                        section=config['section'])
    if not historical_replay:
        runner.verify_core_inventory(capture['observed_inventory'], runner.observed_inventory())


def _require_advanced_execution(profile, section, gate):
    _require_live_advanced_method(profile, gate)
    if policy.is_core_real_baseline(profile):
        return policy.require_core_advanced_activation(profile, section, policy.digest(gate))
    return None


def _advanced_provenance(profile, activation):
    capture = runner.dispatch_provenance(profile)
    if _is_core_advanced_method(profile):
        runner.verify_prospective_grant(activation, capture)
    return capture


def _advanced_online(profile, section, gate):
    if policy.is_core_real_baseline(profile):
        return preflight.online(profile, advanced_section=section, gate_sha256=policy.digest(gate))
    return preflight.online(profile)


def _advanced_offline(profile):
    if policy.is_pinned_baseline(profile):
        return preflight.offline(profile, core_baseline=True)
    return preflight.offline(profile)


def _advancement_gate(profile, section='coding', *, replay_root=None):
    """Recorded advancement decision for a Model-side advanced section:
    ADVANCE, or EXPLORATORY with its operator attribution. The decision is
    computed from the campaign's finalized baseline — held in the campaign
    itself or, when the profile records `deployment.reuse_baseline`, in the
    referenced campaign by manifest-bound attribution (verified in place,
    never copied; same guarantees as the scored route's baseline reuse).
    Everything else blocks before any dispatch."""
    if policy.is_text_core(profile) and (
            not policy.is_text_core_v2(profile)
            or section not in policy.TEXT_V2_ADVANCED_GATE_SECTIONS):
        _fail('coding.baseline', 'Text Core cannot authorize Advanced')
    if policy.is_native_fit_qualification(profile):
        _fail('coding.baseline', 'technical native-fit qualification cannot authorize Advanced')
    if (_is_core_advanced_method(profile)
            and not policy.is_core_real_baseline(profile)):
        method = profile['framework']['methodology']
        _fail('coding.baseline', f'{method} requires canonical REAL_MODEL evidence for Advanced planning')
    campaign = Path(profile['campaign_root'])
    reference = (profile.get('deployment') or {}).get('reuse_baseline')
    if reference is not None and (not isinstance(reference, dict)
                                  or not reference.get('campaign_root')
                                  or not reference.get('section_manifest_sha256')):
        _fail('coding.baseline', 'recorded reuse attribution requires campaign_root and section_manifest_sha256')
    if policy.is_pinned_baseline(profile):
        source = campaign if reference is None else Path(reference['campaign_root'])
        return _core_advancement_gate(profile, section, source, reference, replay_root=replay_root)
    # Recorded HUMAN_DIRECTED/EXPLORATORY authorization for this section
    # (operator attribution from the authorizing handoff). It never fabricates
    # an ADVANCE: the standard eligibility decision is computed unchanged and
    # preserved alongside the EXPLORATORY selection.
    recorded_exploratory = (profile.get('deployment') or {}).get('exploratory_authorization')
    exploratory_inputs = ({section: dict(recorded_exploratory)}
                          if isinstance(recorded_exploratory, dict) else None)
    if reference is not None:
        baseline_section = Path(reference['campaign_root']) / 'sections' / 'baseline'
        if policy.file_sha(baseline_section / 'manifest.json') != reference['section_manifest_sha256']:
            _fail('coding.baseline', 'recorded manifest identity mismatch')
        config, model = reporting.finalized_model_evidence(baseline_section)
        if policy.is_text_core(config['profile']) or config.get('methodology') == policy.METHODOLOGY_TEXT:
            _fail('coding.baseline', 'Text Core cannot supply Advanced evidence')
        if not policy.compatible_profiles(config['profile'], profile):
            _fail('coding.baseline', 'incompatible scientific configuration')
        evidence = {'profile_id': config['profile']['profile_id'],
                    'profile_revision': config['profile_revision'],
                    'evidence_kind': config['profile']['evidence_kind'],
                    'manifest_sha256': reference['section_manifest_sha256'],
                    'methodology': config['profile']['framework']['methodology'],
                    'fixture_sha256': config['fixture_sha256'],
                    'task_categories': {task['id']: task['category'] for task in
                                        store.read_json(baseline_section / 'fixture.json')['tasks']},
                    'effective_scores': model['effective_scores'],
                    'coverage': model['coverage']}
        from . import advancement
        bound = advancement.bound_decisions(evidence, exploratory=exploratory_inputs)
        decision = bound['result']['decisions'][section]
        standard = decision['decision']
        reason = decision['reason']
        authorization = decision.get('exploratory_authorization')
        standard_eligibility = decision.get('standard_eligibility')
    else:
        value = m3.decisions(campaign, {'exploratory': exploratory_inputs} if exploratory_inputs else None,
                             for_advanced=True)
        decision = value['decisions']['result']['decisions'][section]
        standard = decision['decision']
        reason = decision['reason']
        authorization = decision.get('exploratory_authorization')
        standard_eligibility = decision.get('standard_eligibility')
    if standard == 'ADVANCE':
        return {'decision': 'ADVANCE', 'reason': reason, 'exploratory': None}
    if standard == 'EXPLORATORY':
        if not authorization or not authorization.get('operator') \
                or not authorization.get('authorization'):
            _fail('coding.advancement', 'EXPLORATORY decision lacks recorded operator attribution')
        return {'decision': 'EXPLORATORY', 'reason': reason,
                'exploratory': authorization, 'standard_decision': standard,
                'standard_eligibility': standard_eligibility}
    raise policy.CheckError(
        f'{section}.advancement: {standard}; this section requires a recorded '
        'ADVANCE decision (capability evidence) or EXPLORATORY authorization — '
        'weak baselines defer and are never permanently disqualified')


def _config(config):
    """Caller keys: only the methodology selection. Tasks, budgets, checkers
    and scoring stay frozen section identities."""
    if config is None:
        config = {}
    if not isinstance(config, dict) or set(config) - _ALLOWED_CONFIG_KEYS:
        _fail('coding.config', 'only the methodology selection is caller-'
              'selectable; tasks, budgets, checkers and scoring are frozen '
              'section identities')
    return {'methodology': config.get('methodology') or DEFAULT_METHODOLOGY}


def plan(profile, config=None):
    config = _config(config)
    methodology = config['methodology']
    if methodology not in METHODOLOGIES:
        _fail('coding.methodology', f'unsupported methodology {methodology!r}')
    if not METHODOLOGIES[methodology]['dispatch']:
        _fail('coding.methodology',
              f'{methodology} new dispatch is refused: its multi-file repair '
              f'task supplied an already-correct target; dispatch '
              f'{DEFAULT_METHODOLOGY} instead. Finalized {methodology} '
              'sections still verify and report offline.')
    fixture, tasks = load_tasks(methodology)
    checks = _advanced_offline(profile)
    fixture_sha256 = policy.digest(fixture)
    gate = _bind_planned_gate(_advancement_gate(profile), methodology, fixture_sha256)
    if 'sandbox' in {requirement for task in tasks.values()
                     for requirement in task.get('requires', [])} \
            and profile.get('capabilities', {}).get('sandbox') is not True:
        _fail('coding.sandbox', 'INTEGRATION_BLOCKED isolation not qualified')
    return {'section': SECTION, 'methodology': methodology,
            'evidence_kind': profile['evidence_kind'],
            'profile_revision': policy.digest(profile),
            'unit_ids': list(tasks), 'fixture_sha256': fixture_sha256,
            'gate': gate, 'preflight': checks, 'config': config}


def _identity(profile, fixture, tasks, planned):
    return {'profile': profile, 'profile_revision': policy.digest(profile),
            'methodology': planned['methodology'], 'section': SECTION,
            'unit_ids': list(tasks), 'fixture_sha256': policy.digest(fixture),
            'software': runner.software_identity(),
            'admission_version': policy.ADMISSION_VERSION,
            'gate': planned['gate']}


def _validate_attempt(config, tasks, uid, row):
    path = Path(row['path'])
    conditions = store.read_json(path / 'conditions.json')
    profile = policy.recorded_profile(config, conditions)
    policy.validate_echo(profile, conditions['preflight']['echo'])
    if conditions.get('request_limits') != policy.task_budget(profile, tasks[uid]):
        raise policy.CheckError(f'validation.coding.{uid}: changed budget attribution')
    replayed, fatal = runner.replay_attempt(profile, tasks[uid], path)
    if fatal != conditions.get('fatal_device_condition'):
        raise policy.CheckError(f'validation.coding.{uid}.safety: false fatal attribution')
    replayed.pop('replay', None)
    for key, value in replayed.items():
        if row.get(key) != value:
            raise policy.CheckError(f'validation.coding.{uid}.{key}: replay mismatch')


def run(profile, config=None):
    campaign = Path(profile['campaign_root'])
    target = section_path(campaign)
    config = _config(config)
    fixture, tasks = load_tasks(config['methodology'])
    if (target / 'manifest.json').exists():
        reporting.verify_manifest(target)
        saved = store.read_json(target / 'run.json')
        if not policy.compatible_profiles(saved['profile'], profile):
            raise policy.CheckError('recovery.coding: changed finalized configuration')
        if saved.get('methodology') != config['methodology']:
            raise policy.CheckError('recovery.coding: changed finalized methodology')
        return status(campaign)
    planned = plan(profile, config)
    identity = _identity(profile, fixture, tasks, planned)
    activation = _require_advanced_execution(profile, SECTION, planned['gate'])
    with store.locked(campaign):
        if (target / 'run.json').exists():
            saved = store.read_json(target / 'run.json')
            if (not policy.compatible_profiles(saved['profile'], profile)
                    or saved['fixture_sha256'] != identity['fixture_sha256']
                    or saved.get('methodology') != identity['methodology']):
                raise policy.CheckError('recovery.coding: changed scientific configuration')
            _verify_saved_gate(saved, identity['gate'])
        else:
            # Fail-closed prospective execution provenance: a NEW dispatch
            # declares its own campaign provenance; inherited historical
            # metadata cannot pass. Resume/replay never re-evaluates the gate.
            identity['execution_provenance'] = _advanced_provenance(profile, activation)
            for name, value in (('profile.json', profile),
                                ('fixture.json', fixture),
                                ('run.json', identity)):
                reporting.ensure_json(target / name, value)
        _, units = store.inventory(target)
        if not any(policy.unit_pending(rows) for rows in units.values()):
            return status(campaign)
        store.check_preparation(target)
        try:
            admission = _advanced_online(profile, SECTION, identity['gate'])
        except policy.CheckError as exc:
            failure = dict(getattr(exc, 'evidence', {}))
            failure.update(ok=False, error=str(exc),
                           profile_revision=identity['profile_revision'])
            store.record_admission(target, failure)
            raise
        store.record_admission(target, admission)
        stop = False
        def interrupted(signum, frame):
            nonlocal stop
            if stop:
                raise KeyboardInterrupt
            stop = True
        previous = signal.signal(signal.SIGINT, interrupted)
        try:
            for uid, task in tasks.items():
                while not stop and policy.unit_pending(store.attempts(target, uid)):
                    path = store.new_attempt(target, uid, preparing=True)
                    store.append_event(target, {'event': 'PREPARING', 'unit_id': uid,
                                               'attempt_id': path.name, 'at': runner.now()})
                    try:
                        fatal = runner.execute(profile, task, path,
                                              identity['profile_revision'], admission)
                    except KeyboardInterrupt:
                        stop = True
                        break
                    if fatal:
                        stop = True
                        break
                    store.append_event(target, {
                        'event': 'PREPARATION_FAILED' if store.preparation_only(path)
                        else 'FINALIZED', 'unit_id': uid, 'attempt_id': path.name,
                        'at': runner.now()})
                    if store.preparation_only(path):
                        stop = True
                        break
        finally:
            signal.signal(signal.SIGINT, previous)
            if stop:
                store.append_event(target, {'event': 'INTERRUPTED', 'at': runner.now()})
        return status(campaign)


def status(campaign):
    target = section_path(campaign)
    if not (target / 'run.json').exists():
        return {'section': SECTION, 'state': 'NOT_RUN', 'units': [], 'finalized': False}
    config, units = store.inventory(target)
    rows = []
    for uid, attempts in units.items():
        resolved = policy.resolved_attempt(attempts)
        rows.append({'unit_id': uid, 'attempts': len(attempts),
                     'resolved_attempt': resolved['attempt_id'] if resolved else None,
                     'outcome': resolved['outcome'] if resolved else 'NOT_RUN',
                     'reason': resolved.get('reason') if resolved else None,
                     'partial_progress': resolved.get('record', {}).get('tests_pass')
                     if resolved else None,
                     'pending': policy.unit_pending(attempts)})
    admissions = store.admission_records(target)
    blocked = bool(admissions) and admissions[-1].get('ok') is False
    return {'section': SECTION, 'state': policy.section_state(units, blocked=blocked),
            'profile_id': config['profile']['profile_id'],
            'evidence_kind': config['profile']['evidence_kind'],
            'methodology': config['methodology'], 'units': rows,
            'preparation_failures': store.preparation_failures(target),
            'remaining_units': [r['unit_id'] for r in rows if r['pending']],
            'finalized': (target / 'manifest.json').exists()}


def resume(campaign, profile=None, config=None):
    run_config = store.read_json(section_path(campaign) / 'run.json')
    if Path(run_config['profile']['campaign_root']).resolve() != Path(campaign).resolve():
        raise policy.CheckError('recovery.coding: wrong campaign')
    if run_config['methodology'] not in METHODOLOGIES:
        raise policy.CheckError('recovery.coding: methodology mismatch')
    if config is None:
        # No explicit selection: reuse the frozen run methodology, so an
        # interrupted section never changes construct on recovery.
        selection = {'methodology': run_config['methodology']}
    else:
        selection = _config(config)
        if selection['methodology'] != run_config['methodology']:
            raise policy.CheckError('recovery.coding: methodology mismatch')
    profile = profile or run_config['profile']
    if Path(profile['campaign_root']).resolve() != Path(campaign).resolve():
        raise policy.CheckError('recovery.coding: wrong campaign')
    return run(profile, selection)


def report_section(campaign):
    target = section_path(campaign)
    with store.locked(campaign):
        if (target / 'manifest.json').exists():
            reporting.verify_manifest(target)
            return {'disposition': 'PASS', 'report': str(target / 'SECTION-REPORT.md'),
                    'already_finalized': True}
        config, units = store.inventory(target)
        fixture, tasks = load_tasks(config['methodology'])
        profile = config['profile']
        _verify_saved_gate(config, plan(profile, {'methodology': config['methodology']})['gate'])
        summary = status(campaign)
        if summary['remaining_units']:
            raise policy.CheckError('finalization.coding: pending work; resume first')
        for uid, attempts in units.items():
            for row in attempts:
                if not row.get('finalized'):
                    continue
                _validate_attempt(config, tasks, uid, row)
        reporting.ensure_json(target / 'validation.json', {
            'disposition': 'PASS', 'methodology': config['methodology'],
            'evidence_kind': profile['evidence_kind'],
            'scientific_validation': 'EXECUTED'})
        reporting.ensure_json(target / 'summary.json', summary)
        text = ('# WELP — advanced coding\n\n'
                'Sandbox-executed frozen oracles decide; a no-code-block reply is '
                'a decisive format FAIL; unavailable isolation is INVALID, never '
                'a model failure; transport deadlines are budget-limited.\n\n'
                f'Execution: {summary["state"]}. Independent offline reconstruction: PASS.\n\n'
                '```json\n' + json.dumps(summary, indent=2, sort_keys=True) + '\n```\n')
        report = target / 'SECTION-REPORT.md'
        if report.exists():
            if report.read_text() != text:
                raise policy.CheckError('finalization.report: refusing rewrite')
        else:
            store.put(report, text.encode())
        files = reporting.manifest_files(target)
        store.put_json(target / 'manifest.json', {'schema_version': 1, 'files': files,
                                                'profile_revision': config['profile_revision']})
        reporting.verify_manifest(target)
        return {'disposition': 'PASS', 'report': str(target / 'SECTION-REPORT.md'),
                'state': summary['state'], 'scientific_validation': 'EXECUTED'}
