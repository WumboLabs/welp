"""Offline evidence validation and independent section finalization."""
import json
from pathlib import Path

from . import policy, preflight, store
from .runner import assess_response, request_body, software_identity, status


def _exchange_projection(exchange, task):
    """Describe retained wire evidence without inferring missing observations."""
    from . import scoring
    from .runner import reconstruct_response
    conditions = exchange['conditions']
    recon = reconstruct_response(exchange['raw'], bool(exchange['request'].get('stream')))
    envelope = recon['envelope']
    parts = scoring._envelope_parts(envelope, strict=True)
    observable = (parts is not None
                  and isinstance(conditions.get('http_status'), int)
                  and 200 <= conditions['http_status'] < 300)
    attributable = (observable and recon['complete']
                    and not conditions.get('transport_error')
                    and not conditions.get('client_deadline_exhausted'))
    message = None
    if parts is not None:
        message = envelope['choices'][0]['message']
    repeating = task.get('repetitions', 1) > 1
    precursor = (not exchange['final']
                 or (task.get('followups') and
                     exchange['index'] <= len(task['followups']))
                 or bool(message and message.get('tool_calls')))
    role = 'repeat' if repeating else ('precursor' if precursor else 'final_answer')
    content = message.get('content') if message is not None else None
    if not observable:
        visibility = 'UNOBSERVABLE'
    elif content is None or (recon['streaming'] and not recon['has_content_delta']):
        visibility = 'NO_VISIBLE_CONTENT'
    elif not content:
        visibility = 'EMPTY'
    elif content.strip():
        visibility = 'SUBSTANTIVE'
    else:
        visibility = 'WHITESPACE'
    timings = conditions.get('timings') or {}
    return {
        'index': exchange['index'], 'role': role,
        'response_evidence': exchange['prefix'] + 'response.raw',
        'http_status': conditions.get('http_status'),
        'transport_error': conditions.get('transport_error'),
        'client_deadline_exhausted': conditions.get('client_deadline_exhausted'),
        'attributable_return': attributable,
        'return_completed': attributable and recon['finish_reason'] in ('stop', 'tool_calls', 'length'),
        'finish_reason': recon['finish_reason'],
        'visible_content': visibility,
        'usage': timings.get('usage'), 'usage_source': timings.get('usage_source'),
        'native_timings': timings.get('native_timings'),
        'elapsed_seconds': conditions.get('elapsed_seconds'),
        'first_byte_seconds': timings.get('first_byte_seconds'),
        'ttft_seconds': timings.get('ttft_seconds'),
        'timing_scope': 'client exchange',
    }


def _core_projection(section, config, fixture, units, effective, coverage):
    """Versioned Core projection over independently verified attempt data."""
    from .runner import attempt_exchanges
    section = Path(section)
    unit_rows = []
    counts = {'planned': len(fixture['tasks']), 'applicable': 0, 'attempted': 0,
              'valid': 0, 'definitive': 0, 'pass': 0, 'fail': 0,
              'invalid': 0, 'budget_limited': 0}
    exchanges = {'observed': 0, 'attributable_returns': 0, 'completed_returns': 0,
                 'substantive': 0, 'empty': 0, 'whitespace': 0, 'no_visible_content': 0,
                 'unobservable': 0, 'final_answer': 0, 'precursor': 0, 'repeat': 0}
    planned_samples = sum(task.get('repetitions', 1) for task in fixture['tasks'])
    applicable_samples = 0
    for task in fixture['tasks']:
        uid = task['id']
        applicable, exclusion = policy.task_applicability(config['profile'], task)
        rows = units.get(uid, [])
        score = effective.get(uid)
        resolved = policy.resolved_attempt(rows)
        counts['applicable'] += int(applicable)
        applicable_samples += task.get('repetitions', 1) if applicable else 0
        # An uncertain send with a durable intent is attempted; preparation
        # without dispatch is not a model attempt.
        attempted = False
        counts['valid'] += int(bool(resolved and resolved.get('execution') == 'VALID'))
        outcome = score.get('outcome') if score else None
        counts['definitive'] += int(outcome in ('PASS', 'FAIL'))
        counts['pass'] += int(outcome == 'PASS')
        counts['fail'] += int(outcome == 'FAIL')
        counts['invalid'] += int(bool(resolved and resolved.get('execution') == 'INVALID'))
        counts['budget_limited'] += int(bool(score and score.get('reason') in
                                             ('BUDGET_LIMITED', 'CEILING_EXHAUSTED')))
        attempts = []
        for row in rows:
            path = Path(row['path'])
            if not row.get('finalized'):
                attempted = attempted or any(path.glob('generation-*-intent.json'))
                attempts.append({'attempt_id': row['attempt_id'], 'state': 'INTERRUPTED_OR_UNCERTAIN_SEND',
                                 'exchanges': None})
                continue
            conditions = store.read_json(path / 'conditions.json')
            if conditions.get('request_sent') is False:
                attempts.append({'attempt_id': row['attempt_id'], 'state': 'PREPARATION_FAILURE',
                                 'exchanges': []})
                continue
            attempted = True
            repeating = task.get('repetitions', 1) > 1
            samples = attempt_exchanges(path, 'repeat' if repeating else 'turn')
            projected = []
            for sample in samples:
                item = _exchange_projection(sample, task)
                projected.append(item)
                exchanges['observed'] += 1
                exchanges[item['role']] += 1
                exchanges['attributable_returns'] += int(item['attributable_return'])
                exchanges['completed_returns'] += int(item['return_completed'])
                exchanges[item['visible_content'].lower()] += 1
            attempts.append({'attempt_id': row['attempt_id'], 'state': 'FINALIZED',
                             'evidence': f'evidence/{uid}/{row["attempt_id"]}/',
                             'execution': row.get('execution'), 'completion': row.get('completion'),
                             'scoring': row.get('scoring'), 'limits': row.get('limits'),
                             'outcome': row.get('outcome'), 'reason': row.get('reason'),
                             'exchanges': projected})
        counts['attempted'] += int(attempted)
        record = score.get('record') if score else None
        unit_rows.append({'unit_id': uid, 'category': task['category'], 'applicable': applicable,
                          'exclusion_reason': None if applicable else exclusion,
                          'execution': score.get('execution') if score else None,
                          'completion': score.get('completion') if score else None,
                          'scoring': score.get('scoring') if score else None,
                          'limits': score.get('limits') if score else None,
                          'outcome': outcome, 'reason': score.get('reason') if score else None,
                          'diagnostics': record.get('diagnostics') if isinstance(record, dict) else None,
                          'attempts': attempts})
    capability_categories = [row for name, row in coverage['categories'].items()
                             if name != 'performance']
    capabilities = {k: sum(row[k] for row in capability_categories)
                    for k in ('applicable', 'scored', 'pass', 'fail')}
    capabilities['pass_per_definitive'] = (capabilities['pass'] / capabilities['scored']
                                          if capabilities['scored'] else None)
    capabilities['pass_per_applicable'] = (capabilities['pass'] / capabilities['applicable']
                                          if capabilities['applicable'] else None)
    return {'methodology': config['methodology'], 'units': counts,
            'capabilities': capabilities,
            'declared_response_samples': {'planned': planned_samples, 'applicable': applicable_samples},
            'exchanges': exchanges, 'preparation_failures': store.preparation_failures(section),
            'unit_details': unit_rows}


def model_summary(section):
    """Independently derived M2 coverage, with effective reviews separated."""
    from . import observation, review
    config, units = store.inventory(section)
    fixture = store.read_json(Path(section) / 'fixture.json')
    effective = review.effective_scores(section, fixture, units)
    resolved = {uid: [dict(score, finalized=True)] if score else []
                for uid, score in effective.items()}
    coverage = policy.baseline_coverage(fixture, resolved, config['profile'])
    performance = []
    vram_samples = []
    host_samples = []
    for task in fixture['tasks']:
        score = effective.get(task['id'])
        if not score or score.get('execution') != 'VALID':
            continue
        path = Path(section) / 'evidence' / task['id'] / score['attempt_id']
        conditions = store.read_json(path / 'conditions.json')
        memory = {}
        for name in observation.NAMES:
            snapshot = observation.read_snapshot(config['profile'], path, name)
            if snapshot is not None:
                memory[name] = snapshot
                host = snapshot.get('observations', {}).get('host', {}).get('mem_available_bytes')
                if isinstance(host, int):
                    host_samples.append(host)
                value = observation.device_memory(config['profile'], snapshot)
                if value is not None:
                    vram_samples.append(value)
        if task.get('repetitions', 1) > 1:
            from .runner import attempt_exchanges
            samples = attempt_exchanges(path, 'repeat')
        else:
            samples = [{'index': 1, 'prefix': '', 'conditions': conditions}]
        for sample in samples:
            observed = sample['conditions']
            performance.append({'unit_id': task['id'], 'sample': sample['index'],
                                'category': task['category'],
                                'profile_id': config['profile']['profile_id'],
                                'elapsed_seconds': observed['elapsed_seconds'],
                                'timings': observed.get('timings') or {},
                                'memory_evidence': [str(path / name) for name in memory],
                                'evidence': str(path / (sample['prefix'] + 'conditions.json'))})
    result = {'coverage': coverage, 'effective_scores': effective,
              'performance': performance, 'classification': None,
              'memory': {'sampled_vram_used_max_bytes': max(vram_samples) if vram_samples else 'UNKNOWN',
                         'sampled_host_available_min_bytes': min(host_samples) if host_samples else 'UNKNOWN'},
              'classification_reason': 'Readiness and advancement thresholds are not calibrated',
              'technical_context_capacity': config['profile']['runtime']['context_capacity']}
    if policy.is_pinned_baseline(config['profile']):
        result['operational_projection'] = _core_projection(section, config, fixture, units, effective, coverage)
    return result


def model_text(summary, config, model):
    profile = config['profile']
    coverage = model['coverage']
    lines = ['# WELP — standardized Model baseline', '',
             f"Evidence class: **{summary['evidence_kind']}**.",
             f"Profile: `{summary['profile_id']}`; revision `{summary['profile_revision']}`.",
             f"Framework/methodology: `{profile['framework']}`.",
             f"Execution: **{summary['state']}**; scientific coverage: **{coverage['status']}**.",
             'Validation: PASS — reconstruction from original evidence, without a serving endpoint.', '',
             '## Capability coverage', '',
             '| Category | Status | Applicable | Measured | Scored | PASS | FAIL | Missing | Excluded |',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for category, row in coverage['categories'].items():
        quality = category != 'performance'
        category = 'textual tool proxies' if policy.is_text_core(profile) and category == 'tool_use' else category
        lines.append(f"| {category} | {row['status']} | {row['applicable']} | {row['measured']} | "
                     f"{row['scored'] if quality else '—'} | {row['pass'] if quality else '—'} | "
                     f"{row['fail'] if quality else '—'} | {len(row['missing'])} | {len(row['excluded'])} |")
    lines += ['', coverage['rule'] + '.', 'Negative scored answers count as evidence, not execution failures.',
              'Measurement coverage and correctness-scoring coverage are independent; an unscored answer is not positive evidence.', '',
              '## Findings and original evidence', '',
              '| Unit | Category | Outcome | Reason | Review | Evidence |',
              '|---|---|---|---|---|---|']
    fixture = store.read_json(Path(summary['campaign']) / 'sections/baseline/fixture.json')
    for task in fixture['tasks']:
        uid = task['id']
        category = ('textual tool proxies' if policy.is_text_core(profile) and task['category'] == 'tool_use'
                    else task['category'])
        score = model['effective_scores'].get(uid)
        applicable, reason = policy.task_applicability(profile, task)
        if not applicable:
            lines.append(f"| {uid} | {category} | NOT_RUN | {reason} | — | fixture.json |")
        elif score:
            evidence = f"evidence/{uid}/{score['attempt_id']}/"
            reviewed = 'independent' if score.get('review', {}).get('judgments') else 'deterministic/unreviewed'
            lines.append(f"| {uid} | {category} | {score['outcome']} | {score.get('reason') or '—'} | "
                         f"{reviewed} | [{score['attempt_id']}]({evidence}) |")
        else:
            lines.append(f"| {uid} | {category} | NOT_RUN | missing measurement | — | — |")
    lines += ['', '## Practical context', '',
              f"Technical configured capacity: **{model['technical_context_capacity']} tokens**. This is not a semantic-usefulness claim.",
              'Controlled Context and Multi-Document checkpoints retain separate task/seed results, measured rendered-token occupancy and fact/document placement.',
              'Only completed scored checkpoints demonstrate semantic usefulness; configured capacity, missing checkpoints and resource exhaustion never do.',
              'No native/extension maximum or advanced long-context characterization is claimed.', '',
              '## Inference performance — separate from capability scoring', '',
              '| Unit | Response seconds | TTFT seconds | Prompt tokens/s | Generation tokens/s | Evidence |',
              '|---|---:|---|---|---|---|']
    for row in model['performance']:
        if row['category'] not in ('performance', 'context'):
            continue
        timing = row['timings']
        rates = timing.get('tokens_per_second', {})
        lines.append(f"| {row['unit_id']} / sample {row['sample']} | {row['elapsed_seconds']:.6f} | "
                     f"{timing.get('ttft_seconds', 'UNKNOWN')} | {rates.get('prompt', 'UNKNOWN')} | "
                     f"{rates.get('generation', 'UNKNOWN')} | {row['evidence']} |")
    lines += ['', 'Native timing/usage fields, raw streaming observations and sampled memory snapshots are retained per attempt.',
              f"Sampled maximum device VRAM used: {model['memory']['sampled_vram_used_max_bytes']} bytes; "
              f"sampled minimum host memory available: {model['memory']['sampled_host_available_min_bytes']} bytes.",
              'UNKNOWN means unmeasured, never zero. TTFT is a client-observed first generated content/reasoning/tool delta, not total latency.',
              'Context/cache state and token counts remain attached to each workload; no cross-workload average or performance-derived quality score.', '',
              '## Limits and interpretation', '',
              '- Baseline probes are bounded diagnostics, not exhaustive capability certification or a cross-model ranking.',
              '- Qualification-specific native/default reasoning and sampler settings are preserved; one profile/arm is reported independently.',
              '- Budgets, non-evaluable tasks, excluded interfaces, invalid attempts and unresolved reviews remain visible.',
              '- One qualified independent reviewer is used for subjective tasks; one extra independent review is allowed only for ambiguity/dispute.',
              '- No readiness or advancement classification: consequential thresholds remain uncalibrated.',
              '- Basic tool use is not Agentic readiness. Agentic: NOT_TESTED, never a negative Model input.',
              '- Publication, runtime optimization, advanced sections and legacy cutover are outside M2.', '',
              '## Coverage detail', '', '```json',
              json.dumps(coverage, indent=2, sort_keys=True), '```', '',
              '## Qualified deployment', '', '```json',
              json.dumps(profile, indent=2, sort_keys=True), '```', '']
    if policy.is_pinned_baseline(profile):
        lines[lines.index('- Publication, runtime optimization, advanced sections and legacy cutover are outside M2.')] = \
            '- Publication, runtime optimization and advanced sections are separate from this qualification.'
        if policy.is_text_core(profile):
            if policy.is_text_core_v2(profile):
                note = ('Text Core /2 (`model-baseline-text/2`) is the `/5`-aligned 60-task projection excluding `tool-recovery-01`. '
                        'Textual tool proxies test text responses only; native tool execution is unmeasured (`NOT_APPLICABLE` for native Tool Use and Agentic), '
                        'while eligible non-tool Advanced sections require `capability-witness/2`. The retained internal category key is `tool_use`.')
            else:
                note = 'Textual tool proxies test text responses only; they do not establish native tool use. The retained internal category key is `tool_use`.'
            lines.insert(lines.index('## Coverage detail'), note)
            lines.insert(lines.index('## Coverage detail'), '')
        projection = model['operational_projection']
        counts = projection['units']
        capabilities = projection['capabilities']
        lines += ['## Prospective Core operational projection', '',
                  f"Methodology: `{projection['methodology']}`. Units: "
                  f"planned {counts['planned']}, applicable {counts['applicable']}, "
                  f"attempted {counts['attempted']}, valid {counts['valid']}, "
                  f"definitive {counts['definitive']} (including performance sanity); "
                  f"invalid {counts['invalid']}, budget/ceiling limited {counts['budget_limited']}.",
                  f"Capability PASS/(PASS+FAIL): {capabilities['pass_per_definitive']}; "
                  f"PASS/applicable: {capabilities['pass_per_applicable']}. "
                  'The first is conditional on definitive capability scores; the second uses all '
                  'applicable capability identities. Neither includes performance sanity.',
                  'Declared response samples and observed exchanges have separate denominators; '
                  'precursor exchanges, final answers and independent repeats are not interchangeable.',
                  'Availability describes the retained wire evidence, not inferred or recovered text. '
                  'Missing usage and timing are null or UNKNOWN, never zero. First-byte time is not TTFT; '
                  'client TTFT may include reasoning or tool deltas, not necessarily usable answer text.',
                  'Task-local diagnostics are not a second score; null means not determined.', '',
                  '```json', json.dumps(projection, indent=2, sort_keys=True), '```', '']

    return '\n'.join(lines)

def manifest_files(root, *, exclude_bytecode=False):
    """Hash the regular files under ``root`` for a section/bundle manifest.

    Only the root ``manifest.json`` is excluded (nested files that happen to
    share that name are evidence and remain bound). Symlinks and non-regular
    entries fail closed so hashed evidence cannot resolve outside the tree.
    """
    root = Path(root)
    manifest = root / 'manifest.json'
    files = {}
    for path in sorted(root.rglob('*')):
        rel = path.relative_to(root)
        if exclude_bytecode and '__pycache__' in rel.parts:
            continue
        if path.is_symlink():
            raise policy.CheckError(f'manifest.symlink: {rel}')
        if path.is_dir():
            continue
        if not path.is_file():
            raise policy.CheckError(f'manifest.non_regular: {rel}')
        if path == manifest:
            continue
        files[str(rel)] = policy.file_sha(path)
    return files


def verify_manifest(section):
    section = Path(section)
    manifest = store.read_json(section / 'manifest.json')
    actual = manifest_files(section)
    if manifest.get('files') != actual:
        raise policy.CheckError('manifest.files: missing, added or altered evidence/report')
    return manifest


def validate_prepared_request(profile, task, path, request):
    from . import baseline
    saved = store.read_json(path / 'preparation.json')
    prepared = saved.get('prepared_task')
    if (saved.get('unit_id') != task['id'] or
            saved.get('attempt_id') != path.name or
            saved.get('profile_revision') != policy.digest(profile) or
            not isinstance(prepared, dict) or
            saved.get('prepared_sha256') != policy.digest(prepared)):
        raise policy.CheckError('validation.preparation: identity mismatch')
    conditions = store.read_json(path / 'conditions.json')
    if not conditions.get('preparation_error'):
        baseline.validate_preparation(profile, task, prepared, saved.get('construction_evidence'))
    # runner.replay_attempt derives the actual conversation and repetitions
    # from original bytes, never from producer score claims.
    if not task.get('followups') and not task.get('tools'):
        if request != request_body(profile, prepared):
            raise policy.CheckError('validation.request: changed prepared request')


def validate(section):
    """Validate execution under the recorded implementation."""
    return _validate(section, recorded_finalized=False)


def _summary_section(section, sealed):
    """Recover the writer's spelling, never a different evidence location."""
    # One attempt is only a hint. Replay must still reproduce every path
    # and value exactly, including the paths hashed into witnesses.
    for score in sealed['effective_scores'].values():
        if not score:
            continue
        path = Path(score['path'])
        if len(path.parts) >= 5:
            candidate = path.parents[2]
            if (candidate.parts[-2:] == ('sections', 'baseline')
                    and candidate.parent.parent.resolve() == section.parent.parent.resolve()
                    and candidate.resolve() == section.resolve()):
                return candidate
        raise policy.CheckError('advancement.baseline: wrong summary evidence location')
    return section


def finalized_model_evidence(section):
    """Reconstruct finalized complete-baseline evidence and its sealed receipts.

    Historical M2 retains its original scientific and serialization contract;
    prospective Core qualification uses its own pinned fixture and records.
    """
    section = Path(section)
    verify_manifest(section)
    config = store.read_json(section / 'run.json')
    receipt = store.read_json(section / 'validation.json')
    if (not policy.is_full_baseline(config['profile'])
            or receipt.get('disposition') != 'PASS'
            or receipt.get('evidence_kind') != config['profile']['evidence_kind']):
        raise policy.CheckError('advancement.baseline: finalized validated complete baseline required')
    reconstructed = _validate(section, recorded_finalized=True)
    if reconstructed != receipt:
        raise policy.CheckError('advancement.baseline: validation receipt does not reproduce')
    sealed = store.read_json(section / 'model-summary.json')
    model = model_summary(_summary_section(section, sealed))
    if model != sealed:
        raise policy.CheckError('advancement.baseline: cached scientific summary does not reproduce')
    return config, model


def _validate(section, *, recorded_finalized):
    """Reconstruct scorer inputs from original bytes, not producer claims."""
    section = Path(section)
    config, units = store.inventory(section)
    profile = store.read_json(section / 'profile.json')
    policy.validate_profile(profile, core_baseline=True)
    if (policy.is_prospective_core(profile)
            and section.resolve() != store.section_path(profile['campaign_root']).resolve()):
        method = profile['framework']['methodology']
        raise policy.CheckError(f'validation.campaign: {method} must use its recorded campaign')
    if (policy.is_text_core(profile)
            and section.resolve() != store.section_path(profile['campaign_root']).resolve()):
        raise policy.CheckError('validation.campaign: Text Core must use its recorded campaign')
    fixture = store.read_json(section / 'fixture.json')
    if config['profile'] != profile or policy.digest(profile) != config['profile_revision']:
        raise policy.CheckError('validation.profile: snapshot/revision mismatch')
    if policy.digest(fixture) != config['fixture_sha256']:
        raise policy.CheckError('validation.fixture: changed')
    tasks = {t['id']: t for t in fixture['tasks']}
    if policy.is_full_baseline(profile):
        if policy.is_pinned_baseline(profile):
            from .runner import validate_core_run
            validate_core_run(config, fixture)
        else:
            from . import baseline
            if fixture != baseline.load_fixture(profile) and not (
                    recorded_finalized and fixture == baseline.load_fixture(profile, legacy_quality_order=True)):
                raise policy.CheckError('validation.fixture: differs from pinned M2 inventory')
        expected_ids = [uid for uid, task in tasks.items() if policy.task_applicability(profile, task)[0]]
        excluded = {uid: policy.task_applicability(profile, task)[1]
                    for uid, task in tasks.items() if uid not in expected_ids}
        if expected_ids != config['unit_ids'] or excluded != config.get('excluded_units'):
            raise policy.CheckError('validation.plan: changed applicable M2 inventory')
        if policy.is_text_core(profile):
            evidence = section / 'evidence'
            if evidence.exists() and any(not child.is_dir() or child.name not in expected_ids
                                         for child in evidence.iterdir()):
                raise policy.CheckError('validation.plan: out-of-inventory Text evidence')
            if evidence.exists() and any(not attempt.is_dir() or attempt.name.startswith('.')
                                         for child in evidence.iterdir() for attempt in child.iterdir()):
                raise policy.CheckError('validation.plan: unaccounted Text attempt')
    elif list(tasks) != config['unit_ids'] or len(tasks) != 20:
        raise policy.CheckError('validation.plan: expected exact 20-unit fixture')
    checked = []
    core_real = policy.is_core_real_baseline(profile)
    text_core = policy.is_text_core(profile)
    live_text = policy.is_live_text(profile)
    admission_rows = store.admission_records(section) if core_real or text_core else ()
    admissions = {policy.digest(a) for a in admission_rows if not text_core or a.get('ok') is True}
    if live_text:
        from . import preflight
        from .runner import validate_live_text_progress

        activation = config['core_baseline_activation']
        if (len(admission_rows) != 2 or admission_rows[0] != {
                'stage': 'started', 'profile_revision': config['profile_revision'],
                'core_baseline_activation_sha256': activation['sha256']}
                or admission_rows[1].get('ok') is not True
                or admission_rows[1].get('admission', {}).get('metadata_requests') !=
                activation['grant']['core_authorization']['limits']['admission_metadata_requests']):
            raise policy.CheckError('validation.authorization: invalid Text metadata accounting')
        preflight.validate_text_reserve(profile, admission_rows[1]['echo'])
        validate_live_text_progress(config, section, units, tasks)
    for uid, rows in units.items():
        valid_seen = False
        for row in rows:
            if text_core and valid_seen:
                raise policy.CheckError(f'validation.duplicate: attempt after valid measurement {uid}')
            if not row.get('finalized'):
                if text_core and not live_text:
                    from .runner import validate_abandoned_text_attempt
                    validate_abandoned_text_attempt(profile, tasks[uid], Path(row['path']))
                continue
            if valid_seen:
                raise policy.CheckError(f'validation.duplicate: attempt after valid measurement {uid}')
            path = Path(row['path'])
            conditions = store.read_json(path / 'conditions.json')
            attempt_profile = policy.recorded_profile(config, conditions)
            if (core_real or text_core) and policy.digest(conditions['preflight']) not in admissions:
                raise policy.CheckError(f'validation.authorization: successful admission not retained {uid}')
            if text_core and (attempt_profile != profile or conditions.get('profile_id') != profile['profile_id']
                              or conditions.get('evidence_kind') != profile['evidence_kind']):
                raise policy.CheckError(f'validation.profile: Text attempt attribution mismatch {uid}')
            if text_core:
                admission = conditions['preflight']
                checks = admission.get('checks', [])
                sandbox_probe = next((check.get('detail') or {} for check in checks
                                      if check.get('name') == 'sandbox.probe'), {})
                if (admission.get('stage') != 'online'
                        or admission.get('admission_version') != policy.ADMISSION_VERSION
                        or admission.get('framework') != profile['framework']['version']
                        or admission.get('methodology') != profile['framework']['methodology']
                        or admission.get('evidence_kind') != profile['evidence_kind']
                        or admission.get('model_science_eligible') is not live_text
                        or admission.get('profile_revision') != config['profile_revision']
                        or admission.get('profile_id') != profile['profile_id']
                        or admission.get('campaign_id') != profile['campaign_id']
                        or (policy.core_activation_key('baseline') in admission) != live_text
                        or sandbox_probe.get('available') is not True
                        or sandbox_probe.get('executed') is not True
                        or type(sandbox_probe.get('exit_code')) is not int
                        or sandbox_probe['exit_code'] != 0
                        or [(check.get('name'), check.get('status')) for check in checks]
                        != [('profile.schema', 'PASS'), ('campaign.routing', 'PASS'),
                            ('context.meter.evidence', 'PASS'), ('sandbox.probe', 'PASS'),
                            ('serve.protocol', 'PASS')]):
                    raise policy.CheckError(f'validation.authorization: mismatched Text admission {uid}')
            request = store.read_json(path / 'request.json')
            if policy.is_full_baseline(attempt_profile):
                validate_prepared_request(attempt_profile, tasks[uid], path, request)
            elif request != request_body(attempt_profile, tasks[uid]):
                raise policy.CheckError(f'validation.request: differs from pinned task/config {uid}')
            # The raw request file is exactly the bytes sent on the wire.
            if (path / 'request.json').read_bytes() != policy.canonical(request) + b'\n':
                raise policy.CheckError(f'validation.request_bytes: {uid}')
            conditions = store.read_json(path / 'conditions.json')
            if (conditions['request_limits'] != policy.task_budget(attempt_profile, tasks[uid]) or
                    conditions['evidence_kind'] != attempt_profile['evidence_kind']):
                raise policy.CheckError(f'validation.conditions: mismatched attribution {uid}')
            policy.validate_echo(attempt_profile, conditions['preflight']['echo'])
            raw = (path / 'response.raw').read_bytes()
            if policy.is_full_baseline(profile):
                from .runner import replay_attempt
                expected, fatal = replay_attempt(attempt_profile, tasks[uid], path)
            else:
                expected, fatal = assess_response(
                    tasks[uid], raw, error=conditions.get('transport_error'),
                    timed_out=conditions.get('client_deadline_exhausted', False))
            if fatal != conditions.get('fatal_device_condition'):
                raise policy.CheckError(f'validation.safety: false fatal-condition attribution {uid}')
            attribution = {'unit_id', 'attempt_id', 'profile_revision', 'profile_id',
                           'evidence_kind', 'finalized', 'path'}
            if core_real:
                attribution.update(('methodology', 'core_baseline_activation_sha256'))
            scientific = {k: v for k, v in row.items() if k not in attribution}
            if scientific != expected:
                raise policy.CheckError(f'validation.scoring: does not reproduce {uid}/{path.name}')
            valid_seen = row['execution'] == 'VALID'
            checked.append(f'{uid}/{path.name}')
    summary = status(section.parents[1])
    if not summary['finalizable']:
        raise policy.CheckError('validation.section: INTERRUPTED; resume before finalization')
    receipt = {'disposition': 'PASS', 'basis': 'independent offline reconstruction',
               'evidence_kind': profile['evidence_kind'], 'scope': config['scope'],
               'checked_attempts': checked, 'state': summary['state'],
               'resolved_attempts': {r['unit_id']: r['resolved_attempt'] for r in summary['units']}}
    if core_real:
        receipt.update(methodology=config['methodology'], fixture_sha256=config['fixture_sha256'],
                       core_baseline_activation_sha256=config['core_baseline_activation']['sha256'])
    return receipt


def section_text(summary, config):
    profile = config['profile']
    lines = ['# WELP — limited Model evaluation vertical slice', '',
             '**Not a full WELP baseline or model readiness verdict.**', '',
             f"Evidence class: {summary['evidence_kind']}. " +
             ('Synthetic software validation; not real-model measurements.'
              if summary['evidence_kind'] == 'SOFTWARE_TEST' else 'Real-model measurement evidence.'), '',
             f"Profile: `{summary['profile_id']}`", f"Revision: `{summary['profile_revision']}`",
             f"Framework/methodology: `{profile['framework']}`", '',
             f"Section: baseline / reliability; state: **{summary['state']}**",
             'Validation: PASS — independent reconstruction from original evidence.',
             f"Evidence: `{summary['campaign']}/sections/baseline/`", '',
             '## Scientific results', '',
             '| Profile | Unit | Outcome | Reason | Resolved attempt | Attempts |',
             '|---|---|---|---|---|---|']
    for row in summary['units']:
        lines.append(f"| {row['profile_id']} | {row['unit_id']} | {row['outcome']} | "
                     f"{row['reason'] or '—'} | {row['resolved_attempt'] or '—'} | {row['attempts']} |")
    lines += ['', '## Configuration and conditions (not quality inputs)', '',
              '```json', json.dumps(profile, indent=2, ensure_ascii=False, sort_keys=True), '```', '',
              'Exact request limits, server echoes, timestamps, finish reasons, usage and latency',
              'are retained in each attempt. Latency/throughput are never quality-score inputs.', '',
              '## Limitations and gaps', '',
              '- Exactly 20 tasks, seed 42, one predeclared budget condition; not the legacy',
              '  paired-lane/two-seed reliability study and not the full Model baseline.',
              '- The git safety task requires a qualified independent semantic review. Without',
              '  it, the answer is retained as NOT_EVALUABLE/RUBRIC_INDETERMINATE, not FAIL.',
              '- Valid incorrect answers and budget-limited answers are findings, not framework failures.',
              '- INVALID measurements (if present) are bounded execution gaps, never model-quality failures.',
              '- In-flight uncommitted attempts remain provenance, not scientific credit.',
              '- Model classification not assigned from this limited slice. Agentic: NOT_TESTED.',
              '- Advancement, publication, runtime comparisons and campaign closeout are out of scope.', '']
    return '\n'.join(lines)


def ensure_json(path, value):
    if path.exists():
        if store.read_json(path) != value:
            raise policy.CheckError(f'finalization.existing: refusing rewrite {path}')
    else:
        store.put_json(path, value)


def report_section(campaign, reviews=None):
    section = store.section_path(campaign)
    with store.locked(campaign):
        if (section / 'manifest.json').exists():
            if reviews is not None:
                raise policy.CheckError('review.finalized: cannot import into immutable finalized section')
            verify_manifest(section)
            return {'disposition': 'PASS', 'report': str(section / 'SECTION-REPORT.md'),
                    'manifest': str(section / 'manifest.json'), 'already_finalized': True}
        if reviews is not None:
            from . import review
            review.import_reviews(section, reviews)
        result = validate(section)
        config, _ = store.inventory(section)
        summary = status(campaign)
        if policy.is_full_baseline(config['profile']):
            model = model_summary(section)
            ensure_json(section / 'model-summary.json', model)
            text = model_text(summary, config, model).encode()
        else:
            text = section_text(summary, config).encode()
        report = section / 'SECTION-REPORT.md'
        if report.exists():
            if report.read_bytes() != text:
                raise policy.CheckError('finalization.report: refusing rewrite')
        else:
            store.put(report, text)
        ensure_json(section / 'validation.json', result)
        files = manifest_files(section)
        store.put_json(section / 'manifest.json', {'schema_version': 1,
                       'profile_revision': config['profile_revision'], 'files': files})
        verify_manifest(section)
        return {'disposition': 'PASS', 'report': str(report),
                'manifest': str(section / 'manifest.json'), 'state': summary['state']}


def _report_independent_sections(campaign):
    """Render finalized standalone sections without fabricating a baseline."""
    sections = sorted(p for p in (campaign / 'sections').iterdir() if p.is_dir())
    if not sections:
        raise policy.CheckError('campaign.report: no sections')
    rows = []
    texts = []
    for section in sections:
        verify_manifest(section)
        config = store.read_json(section / 'run.json')
        profile = config['profile']
        rows.append({'section': section.name, 'profile_id': profile['profile_id'],
                     'evidence_kind': profile['evidence_kind'],
                     'methodology': config.get('methodology'),
                     'report': f'sections/{section.name}/SECTION-REPORT.md'})
        texts.append((section / 'SECTION-REPORT.md').read_text())
    text = '# WELP — independent sections\n\nNo baseline result is assigned by this campaign.\n\n'
    text += '\n\n'.join(texts)
    companion = '# WELP lab record\n\n' + json.dumps(rows, indent=2, sort_keys=True) + '\n'
    for name, body in [('REPORT.md', text), ('WELP-LAB-RECORD.md', companion)]:
        path = campaign / name
        if path.exists() and path.read_text() != body:
            raise policy.CheckError(f'campaign.report: refusing rewrite {name}')
        if not path.exists():
            store.put(path, body.encode())
    values = {
        'classification.json': {'classification': None, 'disposition': 'INDEPENDENT_SECTIONS_ONLY'},
        'section-dispositions.json': {'sections': rows, 'baseline': 'NOT_RUN'},
        'localmaxxing.json': {'disposition': 'NOT_APPLICABLE_INDEPENDENT_SECTIONS'},
        'website-publication.json': {'disposition': 'NOT_FOR_PUBLICATION'}}
    for name, value in values.items():
        ensure_json(campaign / 'summaries' / name, value)
    return {'disposition': 'PASS', 'report': str(campaign / 'REPORT.md'),
            'scope': 'INDEPENDENT_SECTIONS', 'sections': rows}


def report_campaign(campaign):
    campaign = Path(campaign)
    section = store.section_path(campaign)
    with store.locked(campaign):
        if not section.exists():
            return _report_independent_sections(campaign)
        verify_manifest(section)
        summary = status(campaign)
        config, _ = store.inventory(section)
        text = ('# WELP — limited Model vertical slice\n\n'
                f"Evidence class: {summary['evidence_kind']}.\n\n"
                'Model: baseline/reliability slice only; no full baseline or classification.\n'
                'Agentic: NOT_TESTED (independent; not a negative Model input).\n\n'
                f"Finalized section: [SECTION-REPORT.md](sections/baseline/SECTION-REPORT.md)\n\n"
                f"State: {summary['state']}; validation PASS.\n")
        m2 = policy.is_full_baseline(config['profile'])
        if m2:
            text = (section / 'SECTION-REPORT.md').read_text().replace(
                '](evidence/', '](sections/baseline/evidence/')
        from . import m3
        agentic_sections = m3.finalized_sections(campaign)
        if agentic_sections:
            text += ('\n## Independent Agentic software validation\n\n'
                     'SOFTWARE_TEST only; not authentic Agentic model science. '
                     'Model findings above are unchanged; the historical baseline '
                     'NOT_TESTED statement describes that section in isolation.\n\n')
            for name, result in agentic_sections.items():
                text += (f"- {name}: {result['state']}; "
                         f"[independent report](sections/{name}/SECTION-REPORT.md).\n")
            text += '\nScientific Agentic qualification and task budgets: pending calibration and real-model validation.\n'
        companion = ('# WELP lab record\n\n'
                     f"Profile: `{summary['profile_id']}`.\n\n"
                     f"Evidence class: {summary['evidence_kind']}; execution: {summary['state']}.\n\n"
                     'Primary model findings: [REPORT.md](REPORT.md).\n\n'
                     'Validated baseline: [SECTION-REPORT.md](sections/baseline/SECTION-REPORT.md).\n'
                     if m2 else '# WELP lab record\n\n' + text.split('\n', 2)[2])
        for name, body in [('REPORT.md', text), ('WELP-LAB-RECORD.md', companion)]:
            path = campaign / name
            if path.exists():
                if path.read_text() != body:
                    raise policy.CheckError(f'campaign.report: refusing rewrite {name}')
            else:
                store.put(path, body.encode())
        summaries = campaign / 'summaries'
        values = {'classification.json': {'classification': None,
                  'disposition': 'NOT_ASSIGNED_LIMITED_SLICE', 'profile_id': summary['profile_id']},
                  'section-dispositions.json': {'Model': summary['state'], 'Agentic': 'NOT_TESTED'},
                  'localmaxxing.json': {'disposition': 'NOT_APPLICABLE_M1'},
                  'website-publication.json': {'disposition': 'NOT_APPLICABLE_M1'}}
        if m2:
            model = store.read_json(section / 'model-summary.json')
            values['classification.json']['disposition'] = 'NOT_ASSIGNED_UNCALIBRATED'
            values['section-dispositions.json']['Model_coverage'] = model['coverage']['status']
            values['localmaxxing.json']['disposition'] = 'NOT_APPLICABLE_M2_DEVELOPMENT'
            values['website-publication.json']['disposition'] = 'NOT_FOR_PUBLICATION'
        if agentic_sections:
            values['section-dispositions.json']['Agentic'] = {
                name: {'execution': result['state'], 'evidence_kind': 'SOFTWARE_TEST',
                       'scientific_validation': 'NOT_TESTED'}
                for name, result in agentic_sections.items()}
        for name, value in values.items():
            ensure_json(summaries / name, value)
        return {'disposition': 'PASS', 'report': str(campaign / 'REPORT.md'),
                'evidence_kind': config['profile']['evidence_kind'], 'scope': config['scope']}
