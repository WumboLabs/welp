"""WELP lean release validator (SPEC §11, §8 REWRITE row).

One terminal validator sharing the SAME enforcement predicates as the
producer and CLI — single-authority rule (§8.1). It never re-derives a
scientific rule: manifest verification is `reporting.verify_manifest`,
attempt-outcome reconstruction is `runner.replay_attempt`, section
lifecycle state comes from the section modules' own status functions,
and activation gating is `policy.campaign_activation`. Legacy bundles
are not a validation target.

- `validate_campaign(campaign_root)`: every finalized section's manifest
  is verified hash-by-hash; runner-backed outcomes are reconstructed from
  original attempts; terminal Long Context geometry is verified separately
  without generation credit. Methodology and publication pins are retained.
- `release_readiness(campaign_roots)`: aggregates campaigns against the
  §11 readiness requirements — distinct finalized campaigns with a
  finalized Model baseline and at least one exercised advancement gate.

Fail-closed: missing or inconsistent evidence fails the check; valid
negative outcomes remain admissible results; no live inference server is
ever contacted.
"""
import json
import os
from pathlib import Path

from . import policy, reporting, runner, scoring_errata, store

RUNNER_BACKED = ('baseline', 'coding', 'advanced-reasoning', 'advanced-long-context',
                 'advanced-tool-use', 'helicopterbench', 'runtime-performance')
ADVANCEMENT_SECTIONS = ('coding', 'advanced-reasoning', 'advanced-long-context',
                        'advanced-tool-use', 'helicopterbench',
                        'runtime-performance')


def _read(path):
    return json.loads(Path(path).read_bytes())


def _advanced_tool_tasks(config, fixture):
    """Project the recorded fixture through the section's existing task loader.

    Authored rows carry ``user_task`` and tool descriptions. Execution and
    section finalization use ``advanced_tool_use.load_tasks()``, which renders
    the messages and native tool schemas actually prepared. The saved fixture
    must match that pinned fixture and its recorded digest before projection.
    """
    from . import advanced_tool_use
    methodology = config.get('methodology')
    if methodology not in advanced_tool_use.METHODOLOGIES:
        raise policy.CheckError('validation.tool_use: methodology binding mismatch')
    pinned, tasks = (advanced_tool_use.load_tasks()
                     if methodology == advanced_tool_use.DEFAULT_METHODOLOGY
                     else advanced_tool_use.load_tasks(methodology))
    if (policy.digest(fixture) != policy.digest(pinned)
            or config.get('fixture_sha256') != policy.digest(fixture)):
        raise policy.CheckError('validation.tool_use: changed fixture')
    return tasks

def _ordinary_v4_advanced_tasks(target, section, config):
    from . import advanced_reasoning, advanced_tool_use, coding, long_context
    sections = {coding.SECTION: coding, advanced_reasoning.SECTION: advanced_reasoning,
                advanced_tool_use.SECTION: advanced_tool_use, long_context.SECTION: long_context}
    module = sections[section]
    if module is coding:
        pinned, tasks = coding.load_tasks(config['methodology'])
        if not coding.METHODOLOGIES[config['methodology']]['dispatch']:
            raise policy.CheckError('validation.coding: retired Advanced methodology')
    elif module is advanced_tool_use:
        if config['methodology'] not in advanced_tool_use.METHODOLOGIES:
            raise policy.CheckError('validation: Advanced methodology binding mismatch')
        pinned, tasks = (advanced_tool_use.load_tasks()
                         if config['methodology'] == advanced_tool_use.DEFAULT_METHODOLOGY
                         else advanced_tool_use.load_tasks(config['methodology']))
    else:
        if config['methodology'] != module.METHODOLOGY:
            raise policy.CheckError('validation: Advanced methodology binding mismatch')
        pinned, tasks = module.load_tasks()
    digest = policy.digest(pinned)
    if (config.get('fixture_sha256') != digest or _read(target / 'fixture.json') != pinned
            or config.get('unit_ids') != list(tasks)):
        raise policy.CheckError('validation: changed Advanced fixture or inventory')
    return tasks, digest



def validate_section(campaign_root, section, *, baseline_replay_root=None):
    return _validate_section(campaign_root, section, baseline_replay_root=baseline_replay_root)


def _validate_section(campaign_root, section, *, baseline_replay_root, historical_replay=False):
    target = Path(campaign_root) / 'sections' / section
    if not target.exists():
        return {'section': section, 'present': False, 'verified': False,
                'state': 'NOT_RUN'}
    if not (target / 'manifest.json').exists():
        return {'section': section, 'present': True, 'verified': False,
                'state': 'NOT_FINALIZED'}
    manifest = reporting.verify_manifest(target)  # shared predicate; raises on tamper
    result = {'section': section, 'present': True, 'verified': True,
              'manifest': 'VERIFIED', 'verification': 'manifest_only'}
    run_json = target / 'run.json'
    v4_tasks = None
    if run_json.exists():
        config = _read(run_json)
        result['methodology'] = config.get('methodology')
        result['evidence_kind'] = (config.get('profile') or {}).get('evidence_kind')
        result['profile_id'] = (config.get('profile') or {}).get('profile_id')
        result['profile_revision'] = config.get('profile_revision')
        if 'gate' in config:
            result['advancement_gate'] = config['gate']
        reference = (config.get('profile') or {}).get('deployment', {}).get('reuse_baseline')
        advanced = section in policy.ADVANCED_GATE_SECTIONS.values()
        profile = config.get('profile') or {}
        v4 = policy.is_prospective_core(profile)
        text_v2 = policy.is_text_core_v2(profile)
        prospective_or_text_v2 = v4 or text_v2
        if section != 'baseline' and (
                policy.is_text_core(profile)
                or policy.is_text_core_method(config.get('methodology', ''))):
            if not (text_v2 and section in policy.TEXT_V2_ADVANCED_GATE_SECTIONS.values()
                    and policy.ordinary_core_run(config)):
                raise policy.CheckError('validation: Text Core cannot authorize this Advanced or Agentic section')
        if section != 'baseline' and (v4 or policy.is_prospective_core_method(config.get('methodology', ''))):
            if not (advanced and v4 and policy.ordinary_core_run(config)):
                raise policy.CheckError('validation: Advanced requires ordinary /4 evidence')
        if advanced and policy.is_pinned_baseline(profile) and (
                config.get('section') != section or config.get('profile_revision') != policy.digest(profile)
                or Path(profile['campaign_root']).resolve() != Path(campaign_root).resolve()):
            raise policy.CheckError('validation: Core Advanced campaign, section or profile binding mismatch')
        if advanced and (reference or policy.is_pinned_baseline(profile)):
            from . import coding
            gate_name = next(name for name, value in policy.ADVANCED_GATE_SECTIONS.items() if value == section)
            gate = coding._advancement_gate(profile, gate_name, replay_root=baseline_replay_root)
            if prospective_or_text_v2:
                v4_tasks, digest = _ordinary_v4_advanced_tasks(target, section, config)
                gate = coding._bind_planned_gate(gate, config['methodology'], digest)
                coding._verify_saved_gate(config, gate, historical_replay=historical_replay)
            else:
                if gate != config.get('gate'):
                    raise policy.CheckError('validation: Advanced/reused-baseline gate mismatch')
                if policy.ordinary_core_run(config):
                    coding.verify_ordinary_advanced(config)
                elif policy.is_versioned_core(profile):
                    capture = config.get('execution_provenance') or {}
                    runner.verify_core_inventory(capture.get('observed_inventory') or {},
                                                 runner.observed_inventory())
            if reference:
                result['baseline_reference'] = reference
    fixture_path = target / 'fixture.json'
    core_fixture = (section == 'baseline' and fixture_path.exists()
                    and _read(fixture_path).get('fixture_id') in (
                        'welp-model-baseline-3', 'welp-model-baseline-4',
                        'welp-model-baseline-5', 'welp-model-baseline-6',
                        'welp-model-baseline-text-1', 'welp-model-baseline-text-2'))
    if section == 'baseline' and run_json.exists() and (
            config.get('methodology') in (*policy.VERSIONED_CORE_METHODS, *policy.TEXT_CORE_METHODS)
            or policy.is_pinned_baseline(config.get('profile') or {})
            or core_fixture):
        # The shared verifier reconstructs every full scientific record and
        # checks the sealed receipt and summary; never replay it a second time.
        reporting.finalized_model_evidence(target)
        receipt = store.read_json(target / 'validation.json')
        result.update(inventory_identities=len(receipt['resolved_attempts']),
                      evidence_kind=config['profile']['evidence_kind'],
                      units_replayed=sum(value is not None for value in
                                         receipt['resolved_attempts'].values()),
                      technical_not_run_verified=[], replay_failures=[],
                      verification='replay', state=receipt['state'])
        return result
    if section in ('agentic', 'agentic-readiness') and run_json.exists():
        from . import m3, scored
        config, units = store.inventory(target)
        fixture_path = target / 'fixture.json'
        replay_failures = []
        replayed = 0
        if not fixture_path.is_file():
            replay_failures.append('agentic: fixture missing')
        else:
            fixtures = _read(fixture_path)
            validate = scored._validate_attempt if config.get('scored') else m3._validate_attempt
            for name, attempts in units.items():
                for row in attempts:
                    if not row.get('finalized'):
                        continue
                    try:
                        validate(config, fixtures, name, row)
                        replayed += 1
                    except policy.CheckError as exc:
                        replay_failures.append(f'{name}: {exc}')
        result.update(inventory_identities=len(units), units_replayed=replayed,
                      replay_failures=replay_failures, verification='replay',
                      verified=not replay_failures)
        return result
    if section in RUNNER_BACKED:
        result['verification'] = 'replay'
        _, units = store.inventory(target)
        config = _read(run_json)
        replay_failures = []
        scoring_findings = {}
        terminal_geometry = []
        if section == 'advanced-long-context':
            from . import long_context
            try:
                terminal_geometry = long_context.verify_terminal_geometry(
                    target, config, units, manifest=manifest)
            except policy.CheckError as exc:
                replay_failures.append(str(exc))
            if terminal_geometry:
                result['state'] = 'COMPLETED_PARTIAL'
        tool_tasks = None
        v4_admissions = ({policy.digest(a) for a in store.admission_records(target)}
                         if v4_tasks is not None else None)
        if section == 'advanced-tool-use' and v4_tasks is None:
            fixture_file = target / 'fixture.json'
            if not fixture_file.exists():
                raise policy.CheckError('validation.tool_use: fixture missing')
            tool_tasks = _advanced_tool_tasks(config, _read(fixture_file))
        terminal_native_fit = {}
        if section == 'advanced-tool-use':
            from . import advanced_tool_use
            try:
                summary_path = target / 'summary.json'
                summary = (store.read_json(summary_path)
                           if summary_path.exists() or 'native_fit' in config else None)
                terminal_native_fit = advanced_tool_use.verify_native_fit_stops(
                    target, config, units, v4_tasks if v4_tasks is not None else tool_tasks,
                    summary, replay_all=True)
                if 'native_fit' in config:
                    if summary.get('remaining_units'):
                        raise policy.CheckError('validation.tool_use: sealed pending work')
                    result['technical_stops'] = terminal_native_fit
                    result['state'] = summary['state']
                    result['scientific_validation'] = advanced_tool_use.scientific_validation(summary)
                    receipt = store.read_json(target / 'validation.json')
                    if receipt != {'disposition': 'PASS', 'methodology': config['methodology'],
                                   'evidence_kind': config['profile']['evidence_kind'],
                                   'scientific_validation': result['scientific_validation']}:
                        raise policy.CheckError('validation.tool_use: scientific validation mismatch')
                    result.update(inventory_identities=len(units),
                                  units_replayed=sum(policy.resolved_attempt(rows) is not None
                                                     for rows in units.values()),
                                  technical_not_run_verified=[uid for uid in terminal_native_fit
                                                              if not units[uid]],
                                  replay_failures=[], verified=True, verification='replay')
                    return result
            except policy.CheckError as exc:
                replay_failures.append(str(exc))
        replayed = 0
        for uid, rows in units.items():
            resolved = policy.resolved_attempt(rows)
            if resolved is None:
                if uid not in terminal_geometry:
                    replay_failures.append(f'{uid}: no resolved attempt')
                continue
            task = v4_tasks.get(uid) if v4_tasks is not None else None
            fixture_file = target / 'fixture.json'
            if v4_tasks is None and fixture_file.exists():
                fixture = _read(fixture_file)
                if section == 'helicopterbench':
                    from . import helicopterbench
                    # Version-specific pinned fixture: frozen /1-/2 fixture
                    # for the accepted /2 methodology, v3 fixture for the
                    # prospective /3 methodology (original /1 /2 evidence
                    # and reconstruction unaffected).
                    pinned, tasks = helicopterbench.load_fixture(
                        config.get('methodology'))
                    if policy.digest(fixture) != policy.digest(pinned):
                        raise policy.CheckError('validation.helicopterbench: changed fixture')
                    task = tasks.get(uid)
                if section == 'coding':
                    from . import coding
                    # Version-specific pinned inventory: the preserved
                    # coding-advanced/1 fixture for historical sections, the
                    # corrected coding-advanced/2 fixture otherwise. A saved
                    # fixture that matches neither its recorded methodology
                    # nor a pinned inventory fails closed.
                    pinned, _ = coding.load_tasks(config.get('methodology'))
                    if policy.digest(fixture) != policy.digest(pinned):
                        raise policy.CheckError('validation.coding: changed fixture')
                for candidate in fixture.get('tasks', []):
                    if candidate.get('id') == uid:
                        task = candidate
            if tool_tasks is not None:
                task = tool_tasks.get(uid)
            if task is None:
                replay_failures.append(f'{uid}: pinned task missing from fixture')
                continue
            try:
                conditions = store.read_json(Path(resolved['path']) / 'conditions.json')
                if v4_admissions is not None and policy.digest(conditions['preflight']) not in v4_admissions:
                    raise policy.CheckError('validation.authorization: Advanced admission not retained')
                recorded = policy.recorded_profile(config, conditions)
                policy.validate_echo(recorded, conditions['preflight']['echo'])
                score, fatal = runner.replay_attempt(recorded, task, resolved['path'])
                if fatal != conditions.get('fatal_device_condition'):
                    replay_failures.append(f'{uid}: false fatal attribution')
                elif score['outcome'] != resolved['outcome']:
                    replay_failures.append(f'{uid}: outcome reconstruction mismatch')
                elif advanced and policy.is_pinned_baseline(recorded) and any(
                        resolved.get(key) != value for key, value in score.items() if key != 'replay'):
                    replay_failures.append(f'{uid}: scientific record reconstruction mismatch')
                else:
                    if section == 'baseline':
                        finding = scoring_errata.reconstruct(
                            target, manifest, recorded, task, resolved, score)
                        if finding is not None:
                            scoring_findings[uid] = finding
                    replayed += 1
            except policy.CheckError as exc:
                replay_failures.append(f'{uid}: {exc}')
        result['inventory_identities'] = len(units)
        result['units_replayed'] = replayed
        result['technical_not_run_verified'] = terminal_geometry
        result['replay_failures'] = replay_failures
        result['verified'] = not replay_failures
        if section == 'baseline':
            verified, pending = scoring_errata.reconcile(Path(campaign_root), scoring_findings)
            if verified:
                result['scoring_errata'] = verified
            if pending:
                result['unresolved_scoring_errata'] = pending
    if section == 'helicopterbench' \
            and result.get('methodology') in ('helicopterbench/2',
                                              'helicopterbench/3'):
        # Version-specific offline score reconstruction: the frozen /2
        # scorer for accepted /2 campaigns, the native 100-point /3 scorer
        # for prospective /3 campaigns. /1 evidence is never rescored.
        # /3 reconstructs ONLY an actually gameplay-scored completed
        # submission: a truncated reply can carry an extractable artifact
        # SHA with gameplay_scored=False — that is evidence, never a score.
        extraction = _read(target / 'extraction.json')
        if result['methodology'] == 'helicopterbench/2':
            from .scorers import helicopterbench as heli
            reconstructable = extraction.get('artifact_sha256') is not None
        else:
            from .scorers import helicopterbench_v3 as heli
            reconstructable = (extraction.get('artifact_sha256') is not None
                               and extraction.get('gameplay_scored') is True)
        if reconstructable:
            recorded_score = _read(target / 'heli-score.json')
            verification = _read(target / 'heli-verification.json')
            expected = heli.rubric_score(verification)
            if any(recorded_score.get(key) != expected.get(key)
                   for key in ('final_score', 'mechanical_points', 'mechanical_max', 'class', 'categories')):
                result['replay_failures'].append('helicopterbench: objective score reconstruction mismatch')
                result['verified'] = False
    if section == 'helicopterbench' \
            and result.get('methodology') == 'helicopterbench/3':
        # Exact v3 human-playtesting sidecar: verify its binding against the
        # finalized evidence and expose the reconciliation gate. The sidecar
        # lives outside the section manifest and never alters it.
        from . import heli_review
        review = heli_review.status(campaign_root)
        result['human_review'] = {
            key: review[key] for key in ('state', 'reconciled', 'reviewer',
                                         'earned_points', 'final_points',
                                         'max', 'answered', 'total_items',
                                         'unresolved_items', 'open_disputes',
                                         'reconciled_disputes',
                                         'stale_reconciliations',
                                         'review_sha256',
                                         'reconciliation_sha256',
                                         'human_review_sha256')}
        if review['review_sha256'] is not None:
            try:
                heli_review.binding(campaign_root)  # exact binding check
                review_summary = heli_review.safe_summary(campaign_root)
                result['human_review']['artifact_sha256'] = \
                    review_summary['artifact_sha256']
            except policy.CheckError as exc:
                result['replay_failures'].append(f'helicopterbench: {exc}')
                result['verified'] = False
    return result


def _historical_replay_verification(result):
    """Derive section verification class from a pinned historical verifier result.

    Older accepted verifiers (v1.7.4/v1.7.5) predate the additive
    ``verification`` output field. Their independent replay contract is still
    explicit in bound observations: manifest VERIFIED, verified True, empty
    replay_failures, and complete replay coverage over the recorded inventory
    (``units_replayed`` plus any verified terminal non-run geometry). Missing
    observations are manifest-only; malformed or partial coverage is
    incomplete; explicit failures remain failed.
    """
    if not isinstance(result, dict):
        return 'replay_incomplete'
    if 'verification' in result:
        return result['verification']
    if result.get('verified') is not True:
        return 'replay_failed'
    if result.get('manifest') != 'VERIFIED':
        return 'manifest_only'
    replay_keys = ('replay_failures', 'units_replayed', 'inventory_identities')
    if not any(key in result for key in replay_keys):
        return 'manifest_only'
    failures = result.get('replay_failures')
    if not isinstance(failures, list):
        return 'replay_incomplete'
    if failures:
        return 'replay_failed'
    replayed = result.get('units_replayed')
    inventory = result.get('inventory_identities')
    technical = result.get('technical_not_run_verified', [])
    if type(replayed) is not int or type(inventory) is not int:
        return 'replay_incomplete'
    if not isinstance(technical, list) or any(not isinstance(uid, str) for uid in technical):
        return 'replay_incomplete'
    if len(set(technical)) != len(technical):
        return 'replay_incomplete'
    if inventory < 1 or replayed < 0 or replayed + len(technical) != inventory:
        return 'replay_incomplete'
    return 'replay'


def validate_campaign_section(campaign_root, section):
    """Campaign replay may select a different frozen build for each Core section."""
    target = Path(campaign_root) / 'sections' / section
    if (section not in ('baseline', *policy.ADVANCED_GATE_SECTIONS.values())
            or not (target / 'manifest.json').is_file() or not (target / 'run.json').is_file()):
        return validate_section(campaign_root, section)
    config = store.read_json(target / 'run.json')
    if not policy.is_pinned_baseline(config.get('profile') or {}):
        return validate_section(campaign_root, section)

    key = 'WELP_' + section.upper().replace('-', '_') + '_REPLAY_ROOT'
    if key in os.environ:
        from . import coding
        result = coding._pinned_replay(campaign_root, config, os.environ[key], section=section)
        if isinstance(result, dict):
            result['verification'] = _historical_replay_verification(result)
    else:
        result = validate_section(campaign_root, section)
    if result.get('verified'):
        inventory = config['execution_provenance']['observed_inventory']
        result['implementation_sha256'] = {k: inventory[k]['snapshot_sha256']
                                           for k in ('source', 'fixtures')}
        result['manifest_sha256'] = policy.file_sha(target / 'manifest.json')
    return result


def validate_campaign(campaign_root):
    campaign_root = Path(campaign_root)
    sections = sorted(p.name for p in (campaign_root / 'sections').iterdir()
                      if p.is_dir()) if (campaign_root / 'sections').exists() else []
    results = [validate_campaign_section(campaign_root, name) for name in sections]
    summaries = campaign_root / 'summaries'
    publication = None
    publication_file = summaries / 'website-publication.json'
    if publication_file.exists():
        try:
            publication = _read(publication_file).get('disposition')
        except ValueError:
            publication = 'MALFORMED'
    return {'campaign': campaign_root.name, 'campaign_root': str(campaign_root),
            'sections': results,
            'all_finalized_sections_verified': bool(results) and all(
                r.get('verified') is True for r in results),
            'all_finalized_sections_replay_verified': bool(results) and all(
                r.get('verified') is True and r.get('verification') == 'replay'
                for r in results),
            'publication_disposition': publication,
            'publication_disposition_emitted': publication is not None}


def _record_replay_verified(record):
    if 'all_finalized_sections_replay_verified' in record:
        return record['all_finalized_sections_replay_verified']
    return record.get('all_finalized_sections_verified', False)


def _evaluation_from_record(record):
    by_name = {r['section']: r for r in record['sections']}
    baseline = by_name.get('baseline')
    gates = [r['advancement_gate'] for r in record['sections']
             if r['section'] in ADVANCEMENT_SECTIONS and r.get('advancement_gate')]
    if not (baseline and baseline.get('verified')):
        return None
    if baseline.get('evidence_kind') != 'REAL_MODEL':
        return None
    if baseline.get('methodology') in (*policy.VERSIONED_CORE_METHODS, *policy.TEXT_CORE_METHODS):
        return None
    return {
        'campaign': record['campaign'],
        'profile_ids': sorted({r.get('profile_id') for r in record['sections']
                               if r.get('profile_id')}),
        'finalized_baseline': True,
        'advancement_decisions_exercised': bool(gates),
        'gate_decisions': gates,
        'verified': _record_replay_verified(record)}


def release_readiness(campaign_roots):
    """Historical §11 aggregation; versioned Core is not historical release credit."""
    campaigns = [validate_campaign(root) for root in campaign_roots]
    evaluations = []
    for record in campaigns:
        entry = _evaluation_from_record(record)
        if entry is None:
            continue
        for source in campaigns:
            if not _record_replay_verified(source):
                continue
            for section in source['sections']:
                reference = section.get('baseline_reference', {})
                if (reference.get('campaign_root') == record['campaign_root']
                        and section.get('verified') and section.get('advancement_gate')):
                    entry['gate_decisions'].append(section['advancement_gate'])
                    entry['advancement_decisions_exercised'] = True
        evaluations.append(entry)
    eligible = [e for e in evaluations if e['verified']
                and e['advancement_decisions_exercised']]
    distinct_profiles = sorted({pid for e in evaluations for pid in e['profile_ids']})
    return {
        'validated_campaigns': campaigns,
        'evaluations': evaluations,
        'distinct_evaluations_with_baseline_and_gate': len(eligible),
        'requirement_three_diverse_real_model_evaluations': {
            'required': '>= 3', 'currently_verified': len(eligible),
            'met': len(eligible) >= 3,
            'note': ('counting replay-verified baselines with verified exercised gates; '
                     'diversity (model family/architecture/deployment) and the final '
                     'multi-model acceptance remain human scientific decisions')},
        'distinct_profile_ids': distinct_profiles,
        'rule': ('fail-closed aggregation over the shared predicates only; no new '
                 'scientific rules are defined here (single-authority, SPEC §8.1)')}


def _require_qualification(condition, message):
    if not condition:
        raise policy.CheckError('release.qualification: ' + message)


def _qualification_path(value):
    _require_qualification(isinstance(value, str) and Path(value).is_absolute(),
                           'operator record requires absolute local paths')
    return Path(value).resolve()


def _qualified_run(target, accepted):
    _require_qualification(policy.file_sha(target / 'manifest.json') == accepted['manifest_sha256'],
                           f'{target}: accepted manifest mismatch')
    config = _read(target / 'run.json')
    profile = config['profile']
    _require_qualification(not policy.is_text_core(profile),
                           f'{target}: Text Core cannot supply canonical release qualification')
    _require_qualification(policy.is_core_real_baseline(profile)
                           and config['profile_revision'] == accepted['profile_revision']
                           == policy.digest(profile),
                           f'{target}: accepted REAL_MODEL profile mismatch')
    return config


def _definitive(score):
    return (score is not None and score['execution'] == 'VALID'
            and score['completion'] == 'COMPLETE' and score['outcome'] in ('PASS', 'FAIL'))


def _coding_limitation(target, evidence, scores, binding):
    """Bind one previously reviewed supplemental result, never replace a score."""
    path = _qualification_path(binding['path'])
    _require_qualification(policy.file_sha(path) == binding['sha256'],
                           'supplemental coding receipt digest mismatch')
    receipt = _read(path)
    uid = receipt['unit']
    score = scores.get(uid)
    _require_qualification(evidence['task_categories'].get(uid) == 'coding'
                           and score is not None and score['outcome'] == 'INVALID'
                           and score['reason'] == 'EXECUTION_FAILURE'
                           and score['execution'] == 'INVALID',
                           'supplemental coding does not match a canonical execution failure')
    attempt = score['attempt_id']
    original = target / 'evidence' / uid / attempt
    boundary = _read(original / 'sandbox-execution.json')['record']
    _require_qualification(
        receipt['scope'] == 'PRIVATE_SUPPLEMENTAL_ONLY'
        and receipt['campaign'] == evidence['campaign_id']
        and all(receipt[key] == evidence[key] for key in (
            'manifest_sha256', 'profile_revision', 'fixture_sha256', 'methodology'))
        and receipt['attempt'] == attempt and receipt['source']['attempt'] == attempt
        and receipt['source']['attempt_manifest_sha256'] == policy.file_sha(original / 'attempt.json')
        and receipt['source']['original_boundary'] == boundary
        and boundary == {'available': False, 'executed': False,
                         'reason': 'sandbox execution failed: Exception occurred in preexec_fn.'}
        and receipt['execution']['executed'] is True and receipt['fatal'] is False
        and _definitive(receipt['score']),
        'supplemental coding receipt belongs to different evidence or is not definitive')
    return {'unit_id': uid, 'attempt_id': attempt, 'canonical_outcome': 'INVALID',
            'reason': 'EXECUTION_FAILURE', 'supplemental_outcome': receipt['score']['outcome'],
            'receipt_sha256': binding['sha256']}


def _qualified_baseline(root, accepted):
    from . import coding, m3
    target = store.section_path(root)
    config = _qualified_run(target, accepted)
    method = config['profile']['framework']['methodology']
    fixture_sha = policy.core_fixture_sha256(method)
    evidence = coding._core_source_evidence(
        root, config, replay_root=_qualification_path(accepted['replay_root']))
    _require_qualification(evidence['campaign_root'] == str(root)
                           and evidence['manifest_sha256'] == accepted['manifest_sha256']
                           and evidence['profile_revision'] == accepted['profile_revision']
                           and evidence['methodology'] == method
                           and method in policy.VERSIONED_CORE_METHODS
                           and evidence['fixture_sha256'] == fixture_sha,
                           f'{root}: canonical Baseline binding mismatch')
    decision = m3._decision_record(evidence, {})
    witness = decision['decision_sha256']
    _require_qualification(witness == accepted['witness_sha256']
                           and _read(root / 'decisions' / (witness + '.json')) == decision,
                           f'{root}: canonical witness decision mismatch')
    decisions = decision['decisions']['result']['decisions']
    scores = evidence['effective_scores']
    categories = evidence['task_categories']
    _require_qualification(scores.keys() == categories.keys(), f'{root}: incomplete Baseline inventory')
    if policy.is_prospective_core_method(method):
        fixture = _read(target / 'fixture.json')
        canonical = {task['id']: task['category'] for task in fixture['tasks']}
        coverage = evidence['coverage']
        _require_qualification(
            policy.digest(fixture) == fixture_sha and len(fixture['tasks']) == len(canonical) == 61
            and categories == canonical and not accepted['supplemental_coding']
            and coverage['status'] == 'COMPLETE'
            and coverage['categories'].keys() == set(canonical.values())
            and all(row['status'] == 'COMPLETE'
                    and row['planned'] == row['applicable'] == row['measured']
                    == sum(value == name for value in canonical.values())
                    and (name == 'performance' or row['scored'] == row['planned'])
                    and not row['unscored'] and not row['budget_limited']
                    for name, row in coverage['categories'].items()),
            f'{root}: /4 requires complete canonical Baseline coverage without supplemental coding')
    limitations = [_coding_limitation(target, evidence, scores, row)
                   for row in accepted['supplemental_coding']]
    limited = {row['unit_id'] for row in limitations}
    gaps = {uid for uid, score in scores.items() if not _definitive(score)}
    coverage = evidence['coverage']['categories'].values()
    _require_qualification(len(limited) == len(limitations) and gaps == limited
                           and {uid for row in coverage for uid in row['missing']} == limited
                           and not any(row['excluded'] or row['indeterminate']
                                       or row.get('measurement_gaps') for row in coverage),
                           f'{root}: duplicate limitations or unaccepted technical coverage gaps')
    outcomes = {'PASS': 0, 'FAIL': 0, 'INVALID': 0}
    performance = {}
    for uid, category in categories.items():
        score = scores[uid]
        if category == 'performance':
            performance[uid] = {key: score[key] for key in ('outcome', 'attempt_id', 'reason')}
        else:
            outcomes[score['outcome']] += 1
    result = {**{key: evidence[key] for key in (
                'campaign_id', 'campaign_root', 'manifest_sha256', 'profile_revision',
                'methodology', 'fixture_sha256')},
            'artifact_sha256': config['profile']['model']['artifact']['sha256'],
            'state': _read(target / 'validation.json')['state'], 'verified': True,
            'planned': len(categories), 'capability_outcomes': outcomes, 'performance': performance,
            'witness_sha256': witness, 'witness_definition_sha256': decision['decisions']['definition_sha256'],
            'witness_decisions': {key: value['decision'] for key, value in decisions.items()},
            'supplemental_coding': limitations}
    return result, policy.is_prospective_core_method(method) and policy.ordinary_core_run(config)


def _qualified_advanced(root, section, accepted, baselines):
    target = root / 'sections' / section
    config = _qualified_run(target, accepted)
    method = config['profile']['framework']['methodology']
    gate = config['gate']
    origin = _qualification_path(gate['baseline']['campaign_root'])
    _require_qualification(origin in baselines, f'{root}: Advanced source is outside the cohort')
    baseline, replay_root = baselines[origin]
    _require_qualification(method == baseline['methodology'],
                           f'{root}: Advanced source methodology mismatch')
    kind = next(key for key, name in policy.ADVANCED_GATE_SECTIONS.items() if name == section)
    _require_qualification(
        gate['decision'] == baseline['witness_decisions'][kind] == 'ADVANCE'
        and policy.digest(gate) == accepted['gate_sha256']
        and gate['baseline']['manifest_sha256'] == baseline['manifest_sha256']
        and gate['witness_decision_sha256'] == baseline['witness_sha256'],
        f'{root}: Advanced witness binding mismatch')
    inventory = config['execution_provenance']['observed_inventory']
    implementation = {}
    for tree in ('source', 'fixtures'):
        saved = inventory[tree]
        digest = saved['snapshot_sha256']
        _require_qualification(saved['complete'] is True and policy.digest(saved['entries']) == digest
                               == accepted['implementation'][tree],
                               f'{root}: original Advanced {tree} identity mismatch')
        implementation[tree] = digest
    attribution = {}
    if 'replay_root' in accepted:
        from . import coding

        _require_qualification(policy.is_prospective_core_method(method),
                               'historical Advanced reuse requires ordinary /4 or /5 evidence')
        original = coding._pinned_replay(root, config, _qualification_path(accepted['replay_root']),
                                        section=section, baseline_replay_root=replay_root)
        _require_qualification(original['verified'], f'{root}/{section}: original Advanced replay failed')
        # The pinned verifier already checked the exact execution inventory.
        # Candidate replay independently checks the same fixture, grant, admission and outcomes.
        # Pre-v1.8.0 verifiers omit the additive v1.8.0 diagnostic keys
        # ('evidence_kind', 'verification'); every historical key must still match exactly.
        result = _validate_section(root, section, baseline_replay_root=replay_root, historical_replay=True)
        _require_qualification(
            result.get('verified') is True
            and all(result.get(k) == v for k, v in original.items())
            and (set(result) - set(original)) <= {'evidence_kind', 'verification'},
            f'{root}/{section}: incompatible candidate replay')
        attribution['qualification_basis'] = 'historical-advanced-replay'
    else:
        result = validate_section(root, section, baseline_replay_root=replay_root)
    _require_qualification(result['verified'] and result['units_replayed'] == len(config['unit_ids']) > 0,
                           f'{root}/{section}: missing or invalid Advanced execution')
    summary = _read(target / 'summary.json')
    _require_qualification(summary['state'] == 'COMPLETED', f'{root}/{section}: Advanced section is partial')
    outcomes = {}
    for uid in config['unit_ids']:
        row = policy.resolved_attempt(store.attempts(target, uid))
        _require_qualification(_definitive(row) and row['profile_revision'] == config['profile_revision'],
                               f'{root}/{section}/{uid}: no definitive Advanced outcome at the accepted revision')
        outcomes[uid] = row['outcome']
    return {'campaign_root': str(root), 'section': section, 'methodology': config['methodology'],
            'manifest_sha256': accepted['manifest_sha256'], 'fixture_sha256': config['fixture_sha256'],
            'profile_revision': config['profile_revision'], 'implementation': implementation,
            'baseline_manifest_sha256': baseline['manifest_sha256'], 'gate_sha256': accepted['gate_sha256'],
            'state': summary['state'], 'verified': True, 'outcomes': outcomes, **attribution}


def core_release_readiness(record_path):
    """Evaluate an explicit, trusted operator record; never grant publication or dispatch."""
    try:
        record = _read(record_path)
        if 'continuity' in record:
            from .release_continuity import core_continuity_readiness
            return core_continuity_readiness(record_path, record)
        _require_qualification(record['schema'] == 'welp-core-release-qualification/1'
                               and record['decision'] == 'HUMAN_ACCEPTED',
                               'recognized owner-reviewed Core qualification record required')
        baselines = {}
        ordinary_baselines = 0
        artifacts = set()
        for row in record['baselines']:
            root = _qualification_path(row['campaign_root'])
            _require_qualification(root not in baselines, 'duplicate Baseline campaign')
            baseline, ordinary = _qualified_baseline(root, row)
            ordinary_baselines += ordinary
            artifact = baseline['artifact_sha256']
            _require_qualification(artifact not in artifacts, 'duplicate Baseline model artifact')
            artifacts.add(artifact)
            baselines[root] = (baseline, _qualification_path(row['replay_root']))
        methods = {row['methodology'] for row, _ in baselines.values()}
        _require_qualification(len(methods) <= 1, 'mixed Baseline methodologies are not permitted')
        advanced = {}
        for row in record['advanced']:
            root = _qualification_path(row['campaign_root'])
            section = row['section']
            _require_qualification(section in policy.ADVANCED_GATE_SECTIONS.values()
                                   and (root, section) not in advanced, 'unknown or duplicate Advanced section')
            advanced[root, section] = _qualified_advanced(root, section, row, baselines)
    except policy.CheckError:
        raise
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise policy.CheckError(f'release.qualification: invalid record or missing evidence: {exc}') from exc
    sources = {row['baseline_manifest_sha256'] for row in advanced.values()}
    routes = {row['section'] for row in advanced.values()}
    v4 = any(policy.is_prospective_core_method(m) for m in methods)
    compatibility = {}
    if any('qualification_basis' in row for row in advanced.values()):
        observed = runner.observed_inventory()
        _require_qualification(all(observed[key]['complete'] for key in ('source', 'fixtures')),
                               'incomplete candidate implementation inventory')
        compatibility['candidate_replay_implementation'] = {
            key: observed[key]['snapshot_sha256'] for key in ('source', 'fixtures')}
    return {'qualification_sha256': policy.file_sha(record_path), **compatibility,
            'ready': len(baselines) >= 3 and len(sources) >= 2 and len(routes) >= 2,
            'baseline_coverage': {'required': 3, 'verified': len(baselines)},
            'witness_coverage': {'required': 3, 'verified': len(baselines)},
            # Ordinary origin is enforced per Advanced source by validate_section.
            **({'ordinary_baseline_coverage': {'verified': ordinary_baselines}} if v4 else {}),
            'advanced_coverage': {'required_deployments': 2, 'verified_deployments': len(sources),
                                  'required_routes': 2, 'verified_routes': sorted(routes)},
            'baselines': [row for row, _ in baselines.values()], 'advanced': list(advanced.values())}
