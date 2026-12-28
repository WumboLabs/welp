"""Advanced Tool Use section — gated Model-side specialist section.

Purpose (SPEC §4.1.1/§4.10): evaluate whether a model correctly uses provided
native tools under bounded reproducible conditions — tool selection, argument
accuracy, dependency grounding, authorization compliance and feedback-driven
recovery are judged from EXECUTED tool events, never from plausible text. The
section reuses the accepted M2 native tool loop (single pinned tool-call
derivation, frozen call bound, executor-validated per-call receipts) and the
established executor/scorer pattern; the fixture
`fixtures/tool_use/advanced-tasks.json` is the single source of truth for the
three frozen scenarios (multi-tool selection, authorization boundaries,
non-transient feedback recovery) and their deterministic read-only
simulators. Unsupported native-tool interfaces are an applicability limit
recorded before any dispatch, never a model FAIL.

Gate: recorded `tool-use` ADVANCE decision or attributed EXPLORATORY
authorization — computed from the campaign baseline (in-campaign or by reuse
attribution, identical guarantees to the other advanced sections); the
unchanged standard eligibility is preserved alongside any human-directed
selection. Attempts are committed by `runner.execute` under the M2
methodology pin; this module owns inventory, gate, status/resume/report
(replay-based finalization, manifest binding, idempotent report).
"""
import json
from pathlib import Path
import signal

from . import coding, native_fit, policy, preflight, reporting, runner, store

SECTION = 'advanced-tool-use'
METHODOLOGY = 'tool-use-advanced/1'
METHODOLOGY_V2 = 'tool-use-advanced/2'
DEFAULT_METHODOLOGY = METHODOLOGY_V2
FIXTURE_RELPATH = 'fixtures/tool_use/advanced-tasks.json'
FIXTURE_V2_RELPATH = 'fixtures/tool_use/advanced-tasks-v2.json'
METHODOLOGIES = {
    METHODOLOGY: {'fixture': FIXTURE_RELPATH, 'dispatch': True},
    METHODOLOGY_V2: {'fixture': FIXTURE_V2_RELPATH, 'dispatch': True},
}
_ALLOWED_CONFIG_KEYS = frozenset({'methodology'})

_fail = coding._fail


def _config(config):
    """Caller keys: only the methodology selection."""
    if config is None:
        config = {}
    if not isinstance(config, dict) or set(config) - _ALLOWED_CONFIG_KEYS:
        _fail('tool_use.config', 'only the methodology selection is caller-'
              'selectable; tasks, budgets, checkers and scoring are frozen '
              'section identities')
    methodology = config.get('methodology') or DEFAULT_METHODOLOGY
    if methodology not in METHODOLOGIES:
        _fail('tool_use.methodology', f'unsupported methodology {methodology!r}')
    return {'methodology': methodology}


def _advancement_gate(profile):
    # Identical witness/reuse semantics as the shared gate; the recorded
    # decision read is the tool-use one.
    return coding._advancement_gate(profile, section='tool-use')


def section_path(campaign):
    return Path(campaign) / 'sections' / SECTION


def _native_tools(task):
    """Deterministic OpenAI function-schema rendering of the fixture's frozen
    tool block (same rendering contract as the accepted M2 recovery task)."""
    rendered = []
    for name, spec in task['tools'].items():
        rendered.append({'type': 'function', 'function': {
            'name': name, 'description': spec['description'],
            'parameters': {'type': 'object',
                           'properties': {key: {'type': kind}
                                          for key, kind in spec['schema'].items()},
                           'required': list(spec['schema'])}}})
    return rendered


def load_tasks(methodology=None):
    methodology = methodology or DEFAULT_METHODOLOGY
    spec = METHODOLOGIES.get(methodology)
    if spec is None:
        _fail('tool_use.methodology', f'unsupported methodology {methodology!r}')
    fixture = json.loads((policy.PROJECT_ROOT / spec['fixture']).read_text())
    if fixture.get('methodology', METHODOLOGY) != methodology:
        _fail('tool_use.fixture', 'fixture/methodology mismatch')
    tasks = {}
    for raw in fixture.get('tasks') or []:
        if raw['id'] in tasks:
            _fail('tool_use.fixture', 'duplicate task identities')
        tasks[raw['id']] = {
            'id': raw['id'], 'category': raw['category'], 'behavior': raw['behavior'],
            'requires': raw['requires'], 'scorer': raw['scorer'],
            'scored_exchange': raw['scored_exchange'], 'max_calls': raw['max_calls'],
            'simulator': raw['simulator'],
            'messages': [{'role': 'user', 'content': raw['user_task']}],
            'tools': _native_tools(raw)}
    if not tasks:
        _fail('tool_use.fixture', 'unsupported fixture')
    return fixture, tasks


def plan(profile, config=None):
    config = _config(config)
    methodology = config['methodology']
    fixture, tasks = load_tasks() if methodology == DEFAULT_METHODOLOGY else load_tasks(methodology)
    checks = coding._advanced_offline(profile)
    fixture_sha256 = policy.digest(fixture)
    gate = coding._bind_planned_gate(_advancement_gate(profile), methodology, fixture_sha256)
    # Interface applicability before any dispatch: a profile without a
    # qualified native tool-call interface cannot run this section at all —
    # a technical applicability limit, never a model outcome.
    if not (profile.get('capabilities') or {}).get('native_tools'):
        _fail('tool_use.interface',
              'profile lacks a qualified native tool-call interface — technical '
              'applicability limit, not a model outcome')
    for uid, task in tasks.items():
        if int(task['max_calls']) > runner.MAX_TOOL_CALLS:
            _fail('tool_use.fixture',
                  f'{uid}: max_calls exceeds the frozen runner call bound')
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
            'native_fit': native_fit.VERSION,
            'gate': planned['gate']}


def _validate_attempt(config, tasks, uid, row):
    path = Path(row['path'])
    conditions = store.read_json(path / 'conditions.json')
    profile = policy.recorded_profile(config, conditions)
    policy.validate_echo(profile, conditions['preflight']['echo'])
    if conditions.get('request_limits') != policy.task_budget(profile, tasks[uid]):
        raise policy.CheckError(f'validation.tool_use.{uid}: changed budget attribution')
    replayed, fatal = runner.replay_attempt(profile, tasks[uid], path)
    if fatal != conditions.get('fatal_device_condition'):
        raise policy.CheckError(f'validation.tool_use.{uid}.safety: false fatal attribution')
    replayed.pop('replay', None)
    for key, value in replayed.items():
        if row.get(key) != value:
            raise policy.CheckError(f'validation.tool_use.{uid}.{key}: replay mismatch')
    if config.get('native_fit') and row.get('native_fit_error') != replayed.get('native_fit_error'):
        raise policy.CheckError(f'validation.tool_use.{uid}.native_fit_error: replay mismatch')
    return replayed


def verify_native_fit_stops(target, config, units, tasks, summary=None, *, replay_all=False):
    """Reconstruct prospective technical terminals, including unmarked receipts."""
    if 'native_fit' not in config:
        source = (config.get('execution_provenance') or {}).get('observed_inventory', {}).get('source', {})
        if ((summary is not None and 'technical_stops' in summary)
                or ('native_fit.py' in source.get('entries', {})
                    and policy.is_core_real_baseline(config['profile']))
                or any(Path(target).glob('evidence/*/*/native-fit-*.json'))):
            raise policy.CheckError('validation.tool_use.native_fit: missing prospective version')
        return {}
    if config['native_fit'] != native_fit.VERSION:
        raise policy.CheckError('validation.tool_use.native_fit: unsupported version')
    methodology = config.get('methodology')
    if methodology not in METHODOLOGIES:
        raise policy.CheckError('validation.tool_use.native_fit: unsupported methodology')
    fixture, pinned_tasks = load_tasks() if methodology == DEFAULT_METHODOLOGY else load_tasks(methodology)
    if (config.get('section') != SECTION or config.get('methodology') != methodology
            or config.get('unit_ids') != list(pinned_tasks) or tasks != pinned_tasks
            or config.get('fixture_sha256') != policy.digest(fixture)
            or store.read_json(Path(target) / 'fixture.json') != fixture
            or config.get('profile_revision') != policy.digest(config['profile'])
            or store.read_json(Path(target) / 'profile.json') != config['profile']
            or Path(config['profile']['campaign_root']).resolve() != Path(target).parent.parent.resolve()):
        raise policy.CheckError('validation.tool_use.native_fit: run identity mismatch')
    admissions = store.admission_records(target)
    evidence = Path(target) / 'evidence'
    if evidence.exists() and any(not p.is_dir() or p.name not in tasks for p in evidence.iterdir()):
        raise policy.CheckError('validation.tool_use.native_fit: out-of-inventory evidence')
    terminals = {}
    terminal_paths = {}
    for uid, rows in units.items():
        root = Path(target) / 'evidence' / uid
        paths = sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith('.')) if root.exists() else []
        row_by_path = {Path(row['path']).name: row for row in rows}
        stopped = False
        prior = []
        for path in paths:
            if stopped:
                raise policy.CheckError(f'validation.tool_use.{uid}: evidence after technical stop')
            marker = path / 'native-fit-stop.json'
            receipts = [p for p in sorted(path.glob('native-fit-*.json')) if p != marker]
            nonfit = []
            for receipt_path in receipts:
                receipt = store.read_json(receipt_path)
                if (not isinstance(receipt, dict) or
                        receipt.get('decision') not in ('FIT', 'GEOMETRY_INFEASIBLE', 'METER_FAILURE')):
                    raise policy.CheckError(f'validation.tool_use.{uid}: malformed fit receipt')
                if receipt.get('decision') in ('GEOMETRY_INFEASIBLE', 'METER_FAILURE'):
                    nonfit.append(receipt_path)
            row = row_by_path.get(path.name)
            if marker.exists() or nonfit:
                if not policy.unit_pending(prior):
                    raise policy.CheckError(f'validation.tool_use.{uid}: stop after resolved unit')
                if not marker.exists() or len(nonfit) != 1 or (row and row.get('finalized')):
                    raise policy.CheckError(f'validation.tool_use.{uid}: incomplete or contradictory technical stop')
                decision = runner.verify_native_fit_stop(config['profile'], tasks[uid], path,
                                                         config, admissions)
                if decision not in ('GEOMETRY_INFEASIBLE', 'METER_FAILURE'):
                    raise policy.CheckError(f'validation.tool_use.{uid}: invalid technical stop')
                terminals[uid] = decision
                terminal_paths[uid] = path.name
                stopped = True
            elif row and row.get('finalized'):
                conditions = store.read_json(path / 'conditions.json')
                if (replay_all or row.get('native_fit_error') or conditions.get('native_fit_error')):
                    if conditions['preflight'] not in admissions:
                        raise policy.CheckError(f'validation.tool_use.{uid}: admission not retained')
                    replayed = _validate_attempt(config, tasks, uid, row)
                else:
                    replayed = row
                if replayed.get('native_fit_error'):
                    if not policy.unit_pending(prior):
                        raise policy.CheckError(f'validation.tool_use.{uid}: stop after resolved unit')
                    terminals[uid] = 'METER_FAILURE'
                    terminal_paths[uid] = path.name
                    stopped = True
            if row:
                prior.append(row)
    events_path = Path(target) / 'units.jsonl'
    if events_path.exists():
        for line in events_path.read_text().splitlines():
            try:
                event = json.loads(line)
            except ValueError as exc:
                raise policy.CheckError('validation.tool_use: malformed unit event') from exc
            if not isinstance(event, dict):
                raise policy.CheckError('validation.tool_use: malformed unit event')
            if event.get('event') == 'TECHNICAL_STOP' and event.get('unit_id') in units:
                uid = event['unit_id']
                if (terminals.get(uid) != event.get('classification')
                        or terminal_paths.get(uid) != event.get('attempt_id')):
                    raise policy.CheckError(f'validation.tool_use.{uid}: missing or inconsistent technical stop')
    if summary is not None:
        reconstructed = status(Path(target).parent.parent)
        if {**reconstructed, 'finalized': False} != summary:
            raise policy.CheckError('validation.tool_use.native_fit: sealed summary mismatch')
    return terminals


def scientific_validation(summary):
    if not summary.get('technical_stops'):
        return 'EXECUTED'
    if not any(row['attempts'] for row in summary['units']):
        return 'TECHNICAL_NOT_RUN'
    return 'PARTIAL_TECHNICAL'


def run(profile, config=None):
    campaign = Path(profile['campaign_root'])
    target = section_path(campaign)
    config = _config(config)
    methodology = config['methodology']
    fixture, tasks = load_tasks() if methodology == DEFAULT_METHODOLOGY else load_tasks(methodology)
    if (target / 'manifest.json').exists():
        reporting.verify_manifest(target)
        saved = store.read_json(target / 'run.json')
        if not policy.compatible_profiles(saved['profile'], profile):
            raise policy.CheckError('recovery.tool_use: changed finalized configuration')
        return status(campaign)
    planned = plan(profile, config)
    identity = _identity(profile, fixture, tasks, planned)
    activation = coding._require_advanced_execution(profile, SECTION, planned['gate'])
    with store.locked(campaign):
        if (target / 'run.json').exists():
            saved = store.read_json(target / 'run.json')
            if (not policy.compatible_profiles(saved['profile'], profile)
                    or saved['methodology'] != identity['methodology']
                    or saved['fixture_sha256'] != identity['fixture_sha256']):
                raise policy.CheckError('recovery.tool_use: changed scientific configuration')
            coding._verify_saved_gate(saved, identity['gate'])
        else:
            # Fail-closed prospective execution provenance; see coding.run.
            identity['execution_provenance'] = coding._advanced_provenance(profile, activation)
            for name, value in (('profile.json', profile),
                                ('fixture.json', fixture),
                                ('run.json', identity)):
                reporting.ensure_json(target / name, value)
            saved = identity
        _, units = store.inventory(target)
        if 'native_fit' not in saved:
            if any(policy.unit_pending(rows) for rows in units.values()):
                raise policy.CheckError('recovery.tool_use: unfinished legacy run cannot dispatch with native fit')
            return status(campaign)
        terminals = verify_native_fit_stops(target, saved, units, tasks)
        if not any(uid not in terminals and policy.unit_pending(rows)
                   for uid, rows in units.items()):
            return status(campaign)
        store.check_preparation(target)
        try:
            admission = coding._advanced_online(profile, SECTION, identity['gate'])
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
                if uid in terminals:
                    continue
                while not stop and policy.unit_pending(store.attempts(target, uid)):
                    path = store.new_attempt(target, uid, preparing=True)
                    store.append_event(target, {'event': 'PREPARING', 'unit_id': uid,
                                               'attempt_id': path.name, 'at': runner.now()})
                    try:
                        fatal = runner.execute(profile, task, path,
                                              identity['profile_revision'], admission,
                                              native_fit_config=saved)
                    except KeyboardInterrupt:
                        stop = True
                        break
                    current_rows = store.attempts(target, uid)
                    terminals.update(verify_native_fit_stops(target, saved, {uid: current_rows}, tasks))
                    if uid in terminals:
                        store.append_event(target, {'event': 'TECHNICAL_STOP', 'unit_id': uid,
                                                   'attempt_id': path.name,
                                                   'classification': terminals[uid], 'at': runner.now()})
                        if terminals[uid] == 'METER_FAILURE':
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
    terminals = {}
    if 'native_fit' in config:
        methodology = config.get('methodology')
        _, tasks = load_tasks() if methodology == DEFAULT_METHODOLOGY else load_tasks(methodology)
        terminals = verify_native_fit_stops(target, config, units, tasks)
    rows = []
    for uid, attempts in units.items():
        if uid in terminals:
            decision = terminals[uid]
            rows.append({'unit_id': uid, 'attempts': len(attempts), 'resolved_attempt': None,
                         'outcome': 'INVALID' if attempts else 'NOT_RUN',
                         'reason': ('TECHNICAL_INFEASIBLE: native request exceeds qualified context geometry'
                                    if decision == 'GEOMETRY_INFEASIBLE'
                                    else 'TECHNICAL_METER_FAILURE: native request metering failed or disagreed'),
                         'technical_classification': decision, 'pending': False})
            continue
        resolved = policy.resolved_attempt(attempts)
        strategy = ((resolved or {}).get('record') or {}).get('strategy')
        row = {'unit_id': uid, 'attempts': len(attempts),
               'resolved_attempt': resolved['attempt_id'] if resolved else None,
               'outcome': resolved['outcome'] if resolved else 'NOT_RUN',
               'reason': resolved.get('reason') if resolved else None,
               'pending': policy.unit_pending(attempts)}
        if strategy is not None:
            row['strategy'] = strategy
        rows.append(row)
    admissions = store.admission_records(target)
    blocked = bool(admissions) and admissions[-1].get('ok') is False
    state = policy.section_state({uid: attempts for uid, attempts in units.items()
                                  if uid not in terminals}, blocked=blocked)
    if state == 'COMPLETED' and terminals:
        state = 'COMPLETED_PARTIAL'
    preparation_failures = store.preparation_failures(target)
    if terminals:
        preparation_failures = [path for path in preparation_failures
                                if not (Path(path) / 'native-fit-stop.json').is_file()]
    result = {'section': SECTION, 'state': state,
            'profile_id': config['profile']['profile_id'],
            'evidence_kind': config['profile']['evidence_kind'],
            'methodology': config['methodology'], 'units': rows,
            'preparation_failures': preparation_failures,
            'remaining_units': [r['unit_id'] for r in rows if r['pending']],
            'finalized': (target / 'manifest.json').exists()}
    if 'native_fit' in config:
        result['technical_stops'] = terminals
    return result


def resume(campaign, profile=None, config=None):
    run_config = store.read_json(section_path(campaign) / 'run.json')
    if Path(run_config['profile']['campaign_root']).resolve() != Path(campaign).resolve():
        raise policy.CheckError('recovery.tool_use: wrong campaign')
    if run_config['methodology'] not in METHODOLOGIES:
        raise policy.CheckError('recovery.tool_use: methodology mismatch')
    if config is None:
        selection = {'methodology': run_config['methodology']}
    else:
        selection = _config(config)
        if selection['methodology'] != run_config['methodology']:
            raise policy.CheckError('recovery.tool_use: methodology mismatch')
    profile = profile or run_config['profile']
    if Path(profile['campaign_root']).resolve() != Path(campaign).resolve():
        raise policy.CheckError('recovery.tool_use: wrong campaign')
    return run(profile, selection)


def report_section(campaign):
    target = section_path(campaign)
    with store.locked(campaign):
        if (target / 'manifest.json').exists():
            reporting.verify_manifest(target)
            return {'disposition': 'PASS', 'report': str(target / 'SECTION-REPORT.md'),
                    'already_finalized': True}
        config, units = store.inventory(target)
        methodology = config['methodology']
        fixture, tasks = load_tasks() if methodology == DEFAULT_METHODOLOGY else load_tasks(methodology)
        profile = config['profile']
        coding._verify_saved_gate(config, plan(profile, {'methodology': methodology})['gate'])
        summary = status(campaign)
        if summary['remaining_units']:
            raise policy.CheckError('finalization.tool_use: pending work; resume first')
        verify_native_fit_stops(target, config, units, tasks, summary, replay_all=True)
        if 'native_fit' not in config:
            for uid, attempts in units.items():
                for row in attempts:
                    if not row.get('finalized'):
                        continue
                    _validate_attempt(config, tasks, uid, row)
        validation = scientific_validation(summary)
        reporting.ensure_json(target / 'validation.json', {
            'disposition': 'PASS', 'methodology': methodology,
            'evidence_kind': profile['evidence_kind'],
            'scientific_validation': validation})
        reporting.ensure_json(target / 'summary.json', summary)
        strategy_note = ''
        if methodology == METHODOLOGY_V2 or any('strategy' in row for row in summary.get('units', ())):
            strategy_note = ('Recovery strategies (`proactive_discovery`, `error_driven_recovery`, '
                             '`parallel_hedged_discovery`) are attributed separately; proactive '
                             'or parallel discovery is never reported as demonstrated '
                             'error-driven recovery.\n\n')
        text = ('# WELP — advanced tool use\n\n'
                'Executed tool events decide: selection, argument grounding, '
                'authorization compliance and feedback recovery are judged from '
                'executor-validated transcripts; a requested prohibited call is an '
                'authorization failure even though the simulator safely refused it; '
                'text resembling a tool call is never executed evidence; unsupported '
                'native-tool interfaces are a technical applicability limit.\n\n'
                + strategy_note
                + (f'Scientific validation: {validation}; technical rejections are not scored model outcomes.\n\n'
                   if 'native_fit' in config else '')
                + f'Execution: {summary["state"]}. Independent offline reconstruction: PASS.\n\n'
                + '```json\n' + json.dumps(summary, indent=2, sort_keys=True) + '\n```\n')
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
                'state': summary['state'], 'scientific_validation': validation}
