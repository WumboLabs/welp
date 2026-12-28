"""Offline public-safe export for the existing WumboLabs registry/site consumer.

No network or evidence mutation. Ordinary exports retain visibility. A separately
recorded, evidence-bound HUMAN_ACCEPTED review admits routine public-safe closeout.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from . import policy, release_validation, reporting, store

DISPOSITIONS = {'WEBSITE_READY', 'WEBSITE_BLOCKED', 'NOT_FOR_PUBLICATION', 'WEBSITE_PUBLISHED'}
FACETS = ('outcome', 'reason', 'execution', 'completion', 'scoring', 'limits')
PERFORMANCE_GAP_LABELS = {
    'prompt_throughput': 'native prompt throughput',
    'generation_throughput': 'native generation throughput',
    'token_usage': 'token usage',
    'ttft': 'time to first token',
    'latency': 'latency',
    'memory_consumption': 'sampled device memory',
}


_PRIVATE_VALUE = re.compile(
    r'(?:^|[\s"\'()\[\]{}:;,=])/(?:home|data|mnt|tmp|var|opt|root|srv|etc|Users)/|'
    r'~[/\\]|\.ssh/|'
    r'https?://(?:127\.|localhost|10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.)|'
    r'\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b|'
    r'\b[\w.-]+\.local\b|'
    r'GPU-[0-9a-f-]{20,}|'
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----|'
    r'\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|password|passwd|secret|bearer|'
    r'credential|private[_-]?key)\b[\s"\']*[:=]|'
    r'\bBearer\s+[A-Za-z0-9._~+/-]{8,}\b',
    re.I)
_PRIVATE_KEY_NAME = re.compile(
    r'^(?:api[_-]?key|apikey|access[_-]?token|auth[_-]?token|password|passwd|secret|'
    r'bearer|authorization|credential|private[_-]?key)$', re.I)


def public_safe(value):
    """Reject private attribution instead of trying to redact arbitrary bytes."""
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                if _PRIVATE_KEY_NAME.match(key):
                    raise policy.CheckError(
                        'publication.public_safety: private key requires operator review')
                public_safe(key)
            public_safe(item)
    elif isinstance(value, list):
        for item in value:
            public_safe(item)
    elif isinstance(value, str) and _PRIVATE_VALUE.search(value):
        raise policy.CheckError('publication.public_safety: private value requires operator review')


def _dispatched(attempt):
    path = Path(attempt['path'])
    return (any(path.glob('generation-*-intent.json'))
            or ((path / 'response.raw').exists() and not (path / 'trial-boundary.json').exists()))


def _unit_rows(config, units, resolved):
    """Public outcome rows, including identities without an effective score.

    Applicability comes from the frozen inventory, not current runtime support.
    No missing or excluded identity acquires a numeric score.
    """
    excluded = config.get('excluded_units') or {}
    rows = []
    for uid in sorted(set(config['unit_ids']) | set(excluded) | set(resolved)):
        result = resolved.get(uid)
        attempts = units.get(uid, [])
        original = policy.resolved_attempt(attempts)
        reason = excluded.get(uid)
        applicable = uid not in excluded
        applicability = ('APPLICABLE' if applicable else
                         'INTEGRATION_BLOCKED' if reason.startswith('INTEGRATION_BLOCKED:')
                         else 'UNSUPPORTED' if reason.startswith('UNSUPPORTED:')
                         else 'EXCLUDED')
        facets = ({k: result.get(k) for k in FACETS} if result is not None else
                  {**policy.derive_outcome('NOT_RUN', 'NOT_APPLICABLE',
                                          'NOT_APPLICABLE', 'NONE'),
                   'reason': reason or 'No finalized measurement'})
        attempted = any(_dispatched(attempt) for attempt in attempts)
        impact = ('EXCLUDED_NO_MEASUREMENT' if not applicable else
                  'NO_FINALIZED_MEASUREMENT' if result is None else
                  'INVALID_MEASUREMENT' if result.get('execution') != 'VALID' else
                  'VALID_UNSCORED_MEASUREMENT' if result.get('scoring') not in
                  ('SCORED_PASS', 'SCORED_FAIL') else 'MEASURED_AND_SCORED')
        row = {'unit_id': uid, **facets,
               'technical_applicability': applicability,
               'exclusion_reason': reason, 'coverage_impact': impact,
               'attempted': attempted, 'recorded_attempts': len(attempts),
               'original_outcome': original.get('outcome') if original else None,
               'original_result': ({k: original.get(k) for k in FACETS}
                                   if original else None)}
        strategy = ((result or {}).get('record') or {}).get('strategy')
        if strategy is not None:
            row['strategy'] = strategy
        rows.append(row)
    return rows


def _public_performance_observations(model):
    coverage = model['coverage']
    partial = coverage['status'] == 'PARTIALLY_COMPLETE'
    gaps = coverage['categories'].get('performance', {}).get('measurement_gaps', {})
    observations = []
    for row in model['performance']:
        if row['category'] != 'performance':
            continue
        item = {k: row[k] for k in ('unit_id', 'sample', 'elapsed_seconds', 'timings')}
        if partial:
            # Project unavailable metrics without altering the replayed observation.
            # In particular, the shared renderer expects cache metadata or null.
            timing = dict(item['timings'])
            if timing.get('cache_state') == 'UNKNOWN':
                timing['cache_state'] = None
            unavailable = gaps.get(row['unit_id'], ())
            prefix = f"repeat-{row['sample']}:"
            for kind in ('prompt', 'generation'):
                if prefix + kind + '_throughput' in unavailable:
                    timing['tokens_per_second'] = dict(timing['tokens_per_second'], **{kind: None})
                    if kind == 'prompt' and timing.get('native_timings'):
                        timing['native_timings'] = dict(timing['native_timings'], prompt_per_second=None)
            if prefix + 'ttft' in unavailable:
                timing['ttft_seconds'] = None
            if prefix + 'latency' in unavailable:
                timing['latency_seconds'] = None
            item['timings'] = timing
        observations.append(item)
    return observations


def _partial_baseline_binding(section):
    """Identify the only supported partial acceptance scope, after offline replay."""
    if policy.is_text_core_method(section.get('methodology') or ''):
        raise policy.CheckError('publication.acceptance: partial Text Core performance is not eligible')
    coverage = section['coverage']
    categories = coverage['categories']
    performance = categories.get('performance', {})
    missing = performance.get('missing', [])
    gaps = performance.get('measurement_gaps', {})
    rows = {row['unit_id']: row for row in section['units']}
    if (coverage['status'] != 'PARTIALLY_COMPLETE'
            or len(categories) < 2 or not missing or set(missing) != set(gaps)
            or any(row['excluded'] or row['indeterminate']
                   or row['planned'] != row['applicable']
                   or (name != 'performance' and
                       (row['missing'] or row['measured'] != row['applicable']))
                   for name, row in categories.items())
            or performance['measured'] + len(missing) != performance['applicable']
            or len(rows) != len(section['units'])
            or len(rows) != sum(row['planned'] for row in categories.values())
            or any(row['execution'] != 'VALID' or not row['attempted']
                   for row in rows.values())):
        raise policy.CheckError(
            'publication.acceptance: partial baseline requires resolved capability '
            'identities and valid observations for every planned workload, with no exclusions')
    # These are missing metrics on valid observations, not absent timing files,
    # shortened repeats, or another missing prerequisite for reconstruction.
    for uid, metrics in gaps.items():
        row = rows.get(uid)
        if (not row or not (
                (row['completion'] == 'COMPLETE' and row['outcome'] in ('PASS', 'FAIL'))
                or (row['completion'], row['outcome'], row['reason']) ==
                ('INCOMPLETE', 'NOT_EVALUABLE', 'BUDGET_LIMITED'))
                or not metrics or any(
                    gap != 'memory_consumption' and not re.fullmatch(
                        r'repeat-[1-9]\d*:(?:prompt_throughput|generation_throughput|'
                        r'token_usage|ttft|latency)', gap) for gap in metrics)):
            raise policy.CheckError(
                'publication.acceptance: partial baseline has missing performance evidence '
                'rather than an unavailable measurement on a resolved workload')
    return {**{key: section[key] for key in ('profile_id', 'profile_revision')},
            'status': coverage['status'], 'measurement_gaps': gaps}


def _check_partial_review(binding, review):
    extra = {'unavailable_because', 'supported_conclusions', 'unsupported_conclusions'}
    if (not isinstance(review, dict) or set(review) != binding.keys() | extra
            or any(review[key] != value for key, value in binding.items())):
        raise policy.CheckError(
            'publication.acceptance: explicit partial_coverage review must bind the exact '
            'baseline profile, original coverage status and unavailable measurements')
    reasons = review['unavailable_because']
    if (not isinstance(reasons, dict) or reasons.keys() != binding['measurement_gaps'].keys()
            or not all(isinstance(text, str) and text.strip() for text in (
                *reasons.values(), review['supported_conclusions'],
                review['unsupported_conclusions']))):
        raise policy.CheckError(
            'publication.acceptance: partial review requires each unavailability basis '
            'and explicit supported and unsupported conclusions')

def _complete_baseline_coverage(section):
    """Apply the ordinary complete-baseline coverage rules to replayed evidence."""
    coverage = section.get('coverage') or {}
    categories = coverage.get('categories') or {}
    if policy.is_text_core_method(section.get('methodology') or '') and (
            not categories or any(row.get('excluded') or row.get('planned') != row.get('applicable')
                                  or row.get('measured') != row.get('applicable')
                                  for row in categories.values())
            or sum(row['planned'] for row in categories.values()) != len(section['units'])):
        raise policy.CheckError('publication.acceptance: incomplete mandatory Text Core inventory')
    if section.get('methodology') in policy.VERSIONED_CORE_METHODS and any(
            row.get('excluded') for name, row in categories.items() if name != 'performance'):
        raise policy.CheckError('publication.acceptance: incomplete mandatory Core capability coverage')
    if (coverage.get('status') not in ('COMPLETE', 'COMPLETE_WITH_DOCUMENTED_LIMITATIONS')
            or not categories or any(row.get('missing') for row in categories.values())):
        raise policy.CheckError('publication.acceptance: incomplete or unresolved mandatory baseline evidence')
    if section.get('coverage_requirement') == 'full' and any(
            row.get('excluded') for row in categories.values()):
        raise policy.CheckError('publication.acceptance: required full baseline coverage is incomplete')
    return categories


def _require_reused_v4_baseline(source, config):
    """Permit public Advanced credit only from an independently eligible /4 source.

    Its gate has already replayed the source, including its saved model summary.
    A partial performance observation may support capability credit, but an
    unscorable capability requires a source-specific owner decision, which this
    export does not have; target review cannot silently supply that authority.
    """
    visibility = store.read_json(Path(source) / 'summaries/website-publication.json')
    if visibility.get('disposition') not in ('WEBSITE_READY', 'WEBSITE_PUBLISHED'):
        raise policy.CheckError('publication.source: reused /4 Baseline has a nonpublication hold')
    _, units = store.inventory(store.section_path(source))
    model = store.read_json(store.section_path(source) / 'model-summary.json')
    section = {'methodology': (config['profile'].get('framework') or {}).get('methodology', policy.METHODOLOGY_M4),
               'coverage': model['coverage'],
               'coverage_requirement': policy.coverage_requirement(config['profile']),
               'profile_id': config['profile']['profile_id'],
               'profile_revision': config['profile_revision'],
               'units': _unit_rows(config, units, model['effective_scores'])}
    if any(any(row.get(key) == 'INVALID' for key in ('outcome', 'execution'))
           for row in section['units']):
        raise policy.CheckError('publication.source: reused /4 Baseline has INVALID coverage')
    if section['coverage'].get('status') == 'PARTIALLY_COMPLETE':
        _partial_baseline_binding(section)
    else:
        categories = _complete_baseline_coverage(section)
        if (any(row.get('indeterminate') for row in categories.values())
                or any(row.get('reason') == 'UNSCORABLE_ANSWER' for row in section['units'])):
            raise policy.CheckError(
                'publication.source: reused /4 unscorable outcomes need an independently bound source review')


def export_campaign(campaign, *, acceptance=None, review_source=None, review_context=None):
    """Replay original evidence before exporting it or applying owner acceptance."""
    if (acceptance is None) != (review_source is None):
        raise policy.CheckError('publication.acceptance: receipt and decision source are both required')
    if review_context is not None and acceptance is None:
        raise policy.CheckError('publication.acceptance: review context requires a decision receipt')
    campaign = Path(campaign)
    validated = release_validation.validate_campaign(campaign)
    replay_verified = validated.get('all_finalized_sections_replay_verified',
                                    validated['all_finalized_sections_verified'])
    if not validated['sections'] or not replay_verified:
        raise policy.CheckError(
            'publication.validation: every section must be finalized and independently replay-verified')
    visibility = store.read_json(campaign / 'summaries/website-publication.json')
    disposition = visibility.get('disposition')
    if disposition not in DISPOSITIONS:
        raise policy.CheckError('publication.disposition: existing public visibility disposition required')
    sections = []
    profiles = {}
    baseline_evidence = None
    baseline_config = None
    baseline_model = None
    qualification = False
    ordinary_core = False
    verified_text_core = False
    for record in validated['sections']:
        section = campaign / 'sections' / record['section']
        config, units = store.inventory(section)
        profile = config['profile']
        text_core = (policy.is_text_core(profile)
                     or policy.is_text_core_method(config.get('methodology') or ''))
        if text_core:
            if not policy.is_supported_text_run(config):
                raise policy.CheckError('publication.disposition: Text Core export is not authorized')
            if (section.name != 'baseline' and (
                    not policy.is_text_core_v2(profile)
                    or section.name not in policy.TEXT_V2_ADVANCED_GATE_SECTIONS.values())):
                raise policy.CheckError('publication.disposition: Text Core export does not permit this section')
            if section.name in policy.TEXT_V2_ADVANCED_GATE_SECTIONS.values():
                source = config['gate']['baseline']['campaign_root']
                source_config = store.read_json(store.section_path(source) / 'run.json')
                if (not policy.is_supported_text_run(source_config)
                        or not policy.is_text_core_v2(source_config['profile'])):
                    raise policy.CheckError('publication.disposition: Text Core Advanced source is not authorized')
                if (Path(source).resolve() != campaign.resolve()
                        and (disposition != 'NOT_FOR_PUBLICATION' or acceptance is not None)):
                    _require_reused_v4_baseline(source, source_config)
            if (disposition == 'NOT_FOR_PUBLICATION' and visibility.get('reason')
                    and visibility['reason'] !=
                    'Existing campaign visibility retained; export does not authorize publication.'):
                raise policy.CheckError('publication.disposition: explicit Text Core nonpublication hold')
            verified_text_core = True
        prospective = policy.is_prospective_core(profile)
        if policy.is_versioned_core(profile):
            ordinary = policy.ordinary_core_run(config)
            if ordinary and section.name in policy.ADVANCED_GATE_SECTIONS.values():
                # The validator has reconstructed and bound this source before
                # we inspect its sealed authorization route. A private
                # qualifying Baseline must not be made public via a successor.
                source = config['gate']['baseline']['campaign_root']
                source_config = store.read_json(store.section_path(source) / 'run.json')
                ordinary = policy.ordinary_core_run(source_config)
                if (ordinary and policy.is_prospective_core(source_config['profile'])
                        and Path(source).resolve() != campaign.resolve()
                        and (disposition != 'NOT_FOR_PUBLICATION' or acceptance is not None)):
                    _require_reused_v4_baseline(source, source_config)
            if ordinary:
                ordinary_core = True
            else:
                if disposition != 'NOT_FOR_PUBLICATION' or acceptance is not None:
                    message = ('model-baseline/4 is not eligible for publication: qualification only'
                               if prospective else
                               '/3 qualification only permits unpublished exports without acceptance')
                    raise policy.CheckError('publication.disposition: ' + message)
                qualification = True
        profiles[profile['profile_id']] = profile
        model = None
        if section.name == 'baseline':
            # Pinned validation already reproduced the entire sealed model,
            # not just its manifest. Older M2 still needs that second check.
            if 'implementation_sha256' in record:
                model = store.read_json(section / 'model-summary.json')
            else:
                _, model = reporting.finalized_model_evidence(section)
            baseline_config, baseline_model = config, model
            resolved = model['effective_scores']
            baseline_evidence = (units, resolved)
        else:
            resolved = {uid: policy.resolved_attempt(attempts) for uid, attempts in units.items()}
        rows = _unit_rows(config, units, resolved)
        item = {'section': section.name, 'profile_id': profile['profile_id'],
                'profile_revision': config['profile_revision'],
                'methodology': config.get('methodology') or profile['framework']['methodology'],
                'evidence_kind': profile['evidence_kind'], 'units': rows,
                'manifest_sha256': policy.file_sha(section / 'manifest.json'),
                'report_sha256': policy.file_sha(section / 'SECTION-REPORT.md')}
        if policy.is_versioned_core(profile) or text_core:
            item['fixture_sha256'] = config['fixture_sha256']
            if text_core or ordinary:
                inventories = config['execution_provenance']['observed_inventory']
                item['implementation_sha256'] = {name: inventories[name]['snapshot_sha256']
                                                 for name in ('source', 'fixtures')}
        if config.get('gate'):
            item['advancement'] = {k: config['gate'].get(k) for k in ('decision',)}
            if text_core:
                item['advancement']['baseline_methodology'] = config['gate']['baseline']['methodology']
        if model is not None:
            item['coverage'] = model['coverage']
            if text_core:
                coverage = model['coverage']
                item['coverage'] = {**coverage, 'categories': {
                    ('textual tool proxies' if name == 'tool_use' else name): value
                    for name, value in coverage['categories'].items()}}
            item['coverage_requirement'] = policy.coverage_requirement(profile)
            item['performance_observations'] = _public_performance_observations(model)
            performance = item['coverage']['categories'].get('performance', {})
            missing_metrics = performance.get('measurement_gaps', {})
            for row in rows:
                if row['unit_id'] in missing_metrics:
                    row['coverage_impact'] = 'VALID_OBSERVATION_INCOMPLETE_MEASUREMENT'
            item['memory'] = model['memory']
            if record.get('scoring_errata'):
                item['scoring_errata'] = {
                    uid: {**{k: finding[k] for k in (
                        'attempt_id', 'manifest_sha256', 'source_fixture_sha256',
                        'saved_key_order', 'source_key_order', 'original_outcome',
                        'source_oracle_outcome', 'erratum_sha256')},
                          'finding_id': finding['attribution']['finding_id']}
                    for uid, finding in record['scoring_errata'].items()}
            if record.get('unresolved_scoring_errata'):
                item['unresolved_scoring_errata'] = sorted(record['unresolved_scoring_errata'])
        path = section / 'heli-score.json'
        if path.exists():
            item['objective_benchmark'] = store.read_json(path)
        if item['methodology'] == 'helicopterbench/3':
            from . import heli_review
            item['human_benchmark_review'] = heli_review.safe_summary(campaign)
        if section.name == 'runtime-performance':
            observations = []
            for uid, result in resolved.items():
                if result is None:
                    continue
                path = Path(result['path'])
                for sample in sorted(path.glob('*conditions.json')):
                    conditions = store.read_json(sample)
                    observations.append({'unit_id': uid, 'timings': conditions.get('timings')})
            item['performance_observations'] = observations
            summary = store.read_json(section / 'performance-summary.json')
            item['performance_summary'] = {k: summary[k] for k in (
                'overall', 'workloads', 'timing_interpretation') if k in summary}
        sections.append(item)
    first = next(iter(profiles.values()))
    artifact = first['model']['artifact']
    classification_path = campaign / 'summaries/classification.json'
    if (not classification_path.exists() and baseline_model is not None
            and disposition == 'NOT_FOR_PUBLICATION'):
        # Section-only finalization need not have written a campaign summary.
        # Acceptance changes visibility, not the verified classification.
        classification = baseline_model['classification']
    else:
        classification = store.read_json(classification_path).get('classification')
    identity = {'model_id': first['model']['model_key'], 'profile_id': first['profile_id'],
                'event_id': campaign.name, 'event_type': 'welp-recharacterization',
                'event_date': first['profile_id'][-10:]}
    evidence = visibility.get('canonical_evidence') or {
        'state': 'PENDING_HUMAN_GATE', 'proposed_repo': 'WumboLabs/evaluations'}
    evidence = {k: v for k, v in evidence.items()
                if k in ('state', 'repo', 'proposed_repo', 'commit', 'path', 'url')}
    if qualification and evidence.get('state') != 'PENDING_HUMAN_GATE':
        raise policy.CheckError('publication.citation: qualification cannot have public evidence')
    if disposition == 'WEBSITE_PUBLISHED' and evidence.get('state') != 'PUBLISHED':
        raise policy.CheckError('publication.citation: published disposition lacks immutable evidence')
    if evidence.get('state') == 'PUBLISHED':
        commit = evidence.get('commit', '')
        path = evidence.get('path', '')
        if (evidence.get('repo') != 'WumboLabs/evaluations'
                or not re.fullmatch(r'[0-9a-f]{40}', commit)
                or not re.fullmatch(r'[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*', path)
                or any(part in ('.', '..') for part in path.split('/'))):
            raise policy.CheckError('publication.citation: exact central commit and safe path required')
    elif evidence.get('state') != 'PENDING_HUMAN_GATE' or any(k in evidence for k in ('commit', 'path', 'url')):
        raise policy.CheckError('publication.citation: pending evidence cannot invent a public citation')
    result = {
        'schema': 'wumbolabs-labs-publication/1', 'campaign': campaign.name,
        'identity': identity, 'publication_date': identity['event_date'],
        'website_record_slug': 'eval-' + campaign.name,
        'disposition': disposition,
        'reason': visibility.get('reason') or 'Existing campaign visibility retained; export does not authorize publication.',
        'model': {'display_name': identity['model_id']},
        'artifact': {'tested': identity['model_id'], 'precision': artifact.get('quantization', 'UNKNOWN'),
                     'format': artifact['format'], 'revision': artifact['revision'], 'sha256': artifact['sha256'],
                     'shards': [{k: shard[k] for k in ('bytes', 'sha256')}
                                for shard in artifact.get('shards', [])]},
        'runtime': {'engine': first['runtime']['engine']['name'],
                    'version': first['runtime']['engine']['version'], 'backend': first['runtime']['backend']},
        'hardware': {'gpu': first.get('hardware', {}).get('device', {}).get('name', 'UNKNOWN')},
        'welp': {'outcome': 'Finalized independent section findings',
                 'classification': classification or 'NOT_ASSIGNED', 'snapshot': first['framework']['methodology']},
        'context': {'practical_default_tokens': None, 'envelope_complete': False,
                    'configured_capacity_tokens': first['runtime']['context_capacity'],
                    'native_maximum_disposition': 'NOT_CLAIMED'},
        'quality': {'constrained_result': 'See configuration-specific section findings; no composite model score.',
                    'capability_highlights': [s['section'] + ': ' + str(len(s['units'])) + ' recorded identities' for s in sections],
                    'key_guardrails': ['Model and Agentic findings are independent.',
                                       'Performance is deployment-attributed, never model-quality credit.',
                                       'Missing metrics remain unknown; boundary memory samples are not true peaks.']},
        'localmaxxing': {'status': 'BLOCKED', 'note': 'No submission or service-state claim is made by this export.'},
        'canonical_evidence': evidence, 'welp_sections': sections,
        'profile_conditions': [{
            'profile_id': p['profile_id'], 'artifact_sha256': p['model']['artifact']['sha256'],
            'framework': p['framework'], 'runtime': {'engine': p['runtime']['engine']['name'],
                'version': p['runtime']['engine']['version'], 'backend': p['runtime']['backend']},
                'serve_model_id': p['runtime']['serve']['model_id'],
            'context_capacity': p['runtime']['context_capacity'], 'reasoning': p['reasoning'],
            'sampling': {k: v for k, v in p['sampling'].items() if k != 'qualification_source'},
            'template_sha256': p['model']['tokenizer_chat_template']['sha256']}
            for p in profiles.values()],
        'public_summary': 'Finalized configuration-specific WELP sections with original negative and limited outcomes retained. No composite model score, public release or operational activation is implied.'}
    for section in sections:
        if section['section'] == 'baseline' and policy.is_text_core_method(section.get('methodology') or ''):
            coverage = section['coverage']
            categories = coverage['categories']
            capabilities = [row for name, row in categories.items() if name != 'performance']
            totals = {key: sum(row[key] for row in capabilities)
                      for key in ('planned', 'applicable', 'measured', 'scored', 'pass',
                                  'fail', 'budget_limited', 'indeterminate')}
            result['quality']['key_guardrails'].append(
                ('Text Core coverage {status}: {planned} planned capabilities, '
                 '{applicable} applicable, {measured} measured, {scored} definitively scored; '
                 '{pass} PASS, {fail} FAIL, {budget_limited} budget/ceiling-limited, '
                 '{indeterminate} indeterminate. Performance workloads are separate.')
                .format(status=coverage['status'], **totals))
            result['quality']['key_guardrails'].append(
                'Textual tool proxies test text responses only; they do not establish native tool use.')
            performance = categories['performance']
            result['quality']['key_guardrails'].append(
                f"Text Core performance {performance['status']}: {performance['planned']} planned, "
                f"{performance['applicable']} applicable, {performance['measured']} fully measured workloads.")
            if section.get('methodology') == policy.METHODOLOGY_TEXT_V2:
                result['quality']['key_guardrails'].append(
                    'Text Core /2 excludes native tool execution (tool-recovery-01); native Tool Use and Agentic are NOT_APPLICABLE.')
        adv_baseline_method = (section.get('advancement') or {}).get('baseline_methodology')
        if policy.is_text_core_method(adv_baseline_method or ''):
            result['quality']['key_guardrails'].append(
                f"{section['section']} ({section['methodology']}) advanced from {adv_baseline_method} via capability-witness/2.")
        for row in section.get('units') or ():
            strategy = row.get('strategy')
            if strategy:
                result['quality']['key_guardrails'].append(
                    f"{section['section']} ({section['methodology']}) {row['unit_id']} strategy={strategy}: "
                    "proactive_discovery and parallel_hedged_discovery are distinct from error_driven_recovery.")
        performance = (section.get('coverage') or {}).get('categories', {}).get('performance', {})
        if gaps := performance.get('measurement_gaps'):
            result['quality']['key_guardrails'].append(
                f"Model/Core performance: {performance['measured']}/{performance['applicable']} "
                "required workloads fully measured. Unavailable measurements are not zero.")
            for uid, metrics in gaps.items():
                labels = sorted({PERFORMANCE_GAP_LABELS.get(field, field)
                                 for field in (metric.split(':')[-1] for metric in metrics)})
                result['quality']['key_guardrails'].append(
                    f"{uid}: unavailable measurements include {', '.join(labels)}.")
        for uid, erratum in section.get('scoring_errata', {}).items():
            result['quality']['key_guardrails'].append(
                f"{erratum['finding_id']} ({section['section']} {uid}): recorded "
                f"{erratum['original_outcome']} used the wrong key order. The unchanged answer "
                f"replays as {erratum['source_oracle_outcome']} under the pinned source check. "
                "Section rows and totals remain as recorded.")
        if section.get('unresolved_scoring_errata'):
            result['quality']['key_guardrails'].append(
                f"{section['section']} has unreconciled ordered-check findings; "
                "the recorded outcomes are not an unqualified scientific result.")
    decisions = []
    for path in sorted((campaign / 'decisions').glob('*.json')):
        from . import m3
        saved = store.read_json(path)
        replay = os.environ.get('WELP_BASELINE_REPLAY_ROOT')
        if replay and baseline_config and policy.is_pinned_baseline(baseline_config['profile']):
            from . import coding
            reconstructed = coding._pinned_replay(
                campaign, baseline_config, replay, inputs=saved['inputs'])
        else:
            reconstructed = m3.decisions(campaign, saved['inputs'])
        if saved != reconstructed:
            raise policy.CheckError('publication.advancement: decision does not reproduce')
        decisions.append({
            'decision_sha256': saved['decision_sha256'],
            'source_sha256': policy.file_sha(path),
            'methodology': saved['methodology'],
            'decisions': {name: {k: row.get(k) for k in (
                'decision', 'standard_eligibility', 'reason', 'scheduling')}
                for name, row in saved['decisions']['result']['decisions'].items()}})
    if decisions:
        result['capability_advancement'] = decisions
    public_safe(result)
    if acceptance is not None:
        return _accepted_export(result, acceptance, review_source, baseline_evidence,
                                verified_ordinary_core=ordinary_core and not qualification,
                                verified_text_core=verified_text_core, review_context=review_context)
    return result


def _documented_limitations(section, evidence, source, basis):
    """Qualify only indeterminate identities backed by the replayed baseline."""
    def require(condition, message):
        if not condition:
            raise policy.CheckError('publication.acceptance: ' + message)

    require(evidence is not None, 'documented limitations require canonical baseline replay')
    coverage = section['coverage']
    require(coverage['status'] == 'COMPLETE_WITH_DOCUMENTED_LIMITATIONS',
            'indeterminate capability outcomes require documented-limitations coverage')
    units, resolved = evidence
    require(set(units) == set(resolved),
            'every applicable identity needs a finalized measurement')
    for uid, attempts in units.items():
        attempt = policy.resolved_attempt(attempts)
        require(attempt is not None and attempt is attempts[-1]
                and resolved[uid]['execution'] == 'VALID' and _dispatched(attempt),
                f'{uid}: required valid dispatched attempt or final lifecycle state is missing')

    expected = policy.derive_outcome('VALID', 'INCOMPLETE', 'NOT_SCOREABLE', 'NONE')
    totals = dict.fromkeys(('applicable', 'scored', 'pass', 'fail', 'budget_limited', 'indeterminate'), 0)
    unscorable = []
    for name, row in coverage['categories'].items():
        require(not row['missing'] and row['measured'] == row['applicable'],
                f'{name}: incomplete mandatory measurements')
        if name == 'performance':
            continue
        limited = 0
        indeterminate = 0
        for uid in row['unscored']:
            score = resolved.get(uid, {})
            if score.get('reason') in ('BUDGET_LIMITED', 'CEILING_EXHAUSTED'):
                limited += 1
                continue
            require(all(score.get(key) == expected[key] for key in FACETS),
                    f'{uid}: not a finalized valid UNSCORABLE_ANSWER outcome')
            indeterminate += 1
            unscorable.append(uid)
        require(row['budget_limited'] == limited and row['indeterminate'] == indeterminate
                and row['scored'] == row['pass'] + row['fail']
                and row['applicable'] == row['scored'] + limited + indeterminate,
                f'{name}: inconsistent capability counts')
        for key in totals:
            totals[key] += row[key]

    require(unscorable and re.search(r'\bunscorable\b|\bUNSCORABLE_ANSWER\b', basis, re.I),
            'acceptance basis must acknowledge the unscorable outcome(s)')
    # Match affirmative, explicit acknowledgments in the hashed original
    # decision, not just mentions elsewhere or the operator's receipt summary.
    for uid in unscorable:
        identity = rf'`?{re.escape(uid)}`?'
        acknowledgment = (
            rf'^[ \t]*(?:[-*][ \t]+)?(?:{identity}: *`?(?:NOT_EVALUABLE */ *)?UNSCORABLE_ANSWER`?'
            rf'|The indeterminate Core outcome was {identity}, with an unscorable answer)\.?[ \t]*\r?$')
        require(re.search(acknowledgment.encode(), source, re.M | re.I),
                f'{uid}: original owner decision must acknowledge UNSCORABLE_ANSWER')
    return ('Model/Core capabilities: {applicable} applicable, {scored} definitively scored; '
            '{pass} PASS, {fail} FAIL, {budget_limited} BUDGET_LIMITED, '
            '{indeterminate} indeterminate (UNSCORABLE_ANSWER).').format(**totals)


def accepted_export(export, acceptance, review_source, *, review_context=None):
    """Apply an operator-recorded scientific decision, never an approval flag.

    The operator must obtain the actual human decision before recording it.
    The private decision source and exact reviewed manifests/visibility are bound
    by hashes; the public receipt contains neither private source bytes nor names.
    This does not authenticate a reviewer or replace scientific review.
    """
    return _accepted_export(export, acceptance, review_source, review_context=review_context)


def _accepted_export(export, acceptance, review_source, baseline_evidence=None, *,
                     verified_ordinary_core=False, verified_text_core=False, review_context=None):
    def require(condition, message):
        if not condition:
            raise policy.CheckError('publication.acceptance: ' + message)

    require(acceptance.get('schema') == 'welp-scientific-acceptance/1',
            'recognized review receipt required')
    require(acceptance.get('decision') == 'HUMAN_ACCEPTED',
            'unresolved scientific review')
    require(acceptance.get('campaign_id') == export['campaign'],
            'review belongs to another campaign')
    require(re.fullmatch(r'\d{4}-\d{2}-\d{2}', acceptance.get('reviewed_at', '')),
            'review date required')
    require(isinstance(acceptance.get('basis'), str) and acceptance['basis'].strip(),
            'scientific acceptance basis required')
    source = Path(review_source).read_bytes()
    require(acceptance.get('review_source_sha256') == hashlib.sha256(source).hexdigest(),
            'original human decision source mismatch')
    original_sections = export.get('welp_sections') or []
    text_core = (any(policy.is_text_core_method(s.get('methodology') or '') for s in original_sections)
                 or policy.is_text_core_method((export.get('welp') or {}).get('snapshot') or '')
                 or any(policy.is_text_core(p) for p in export.get('profile_conditions', ())))
    require(not text_core or verified_text_core,
            'Text Core is not eligible for scientific acceptance without original replay-verified Text campaign evidence')
    require(not (text_core and any(
            s.get('section') in ('advanced-tool-use', 'agentic-readiness', 'agentic')
            for s in original_sections)),
            'Text Core cannot supply native Tool Use or Agentic findings')
    core = (any(s.get('methodology') in policy.VERSIONED_CORE_METHODS for s in original_sections)
            or (export.get('welp') or {}).get('snapshot') in policy.VERSIONED_CORE_METHODS
            or any(policy.is_versioned_core(p) for p in export.get('profile_conditions', ())))
    require(not core or verified_ordinary_core,
            'Core acceptance needs original replay-verified ordinary campaign evidence')
    manifests = acceptance.get('section_manifests')
    require(isinstance(manifests, dict) and manifests,
            'review must identify the accepted finalized sections')
    available = {s['section']: s for s in original_sections}
    require(len(available) == len(original_sections)
            and set(manifests) <= set(available),
            'review names unknown or duplicate sections')
    require(all(manifests[name] == available[name]['manifest_sha256']
                for name in manifests),
            'review does not cover the exact finalized sections')
    exclusions = acceptance.get('excluded_sections', {})
    require(isinstance(exclusions, dict)
            and set(exclusions) == set(available) - set(manifests),
            'every omitted section requires an explicit owner deferral')
    optional = {'coding', 'advanced-reasoning', 'advanced-long-context',
                'advanced-tool-use', 'agentic-readiness', 'agentic',
                'helicopterbench'}
    excluded_sections = []
    for name, decision in exclusions.items():
        require(name in optional, 'mandatory baseline/performance cannot be omitted')
        require(isinstance(decision, dict)
                and set(decision) == {'manifest_sha256', 'status', 'reason'}
                and decision['manifest_sha256'] == available[name]['manifest_sha256']
                and decision['status'] == 'DEFERRED_BY_OWNER'
                and isinstance(decision['reason'], str) and decision['reason'].strip(),
                'owner deferral must bind the original manifest and public-safe basis')
        item = {k: available[name][k] for k in (
            'section', 'methodology', 'profile_id', 'profile_revision',
            'manifest_sha256', 'report_sha256') if k in available[name]}
        excluded_sections.append(dict(item, **decision, accepted=False))
    sections = [s for s in original_sections if s['section'] in manifests]
    require(sections and all(s.get('evidence_kind') == 'REAL_MODEL' for s in sections),
            'only actual model findings can enter public scientific closeout')
    errata = {}
    partial_binding = None
    documented_limitations = None
    for section in sections:
        if section['section'] != 'baseline':
            continue
        require(not section.get('unresolved_scoring_errata'),
                'unresolved baseline scoring discrepancy')
        errata = {uid: item['erratum_sha256'] for uid, item in
                  section.get('scoring_errata', {}).items()}
        coverage = section.get('coverage') or {}
        has_unscorable = any(row.get('reason') == 'UNSCORABLE_ANSWER' for row in section['units'])
        if coverage.get('status') == 'PARTIALLY_COMPLETE':
            require(not has_unscorable, 'partial performance cannot waive unscorable capability outcomes')
            partial_binding = _partial_baseline_binding(section)
            continue
        categories = _complete_baseline_coverage(section)
        if any(row.get('indeterminate') for row in categories.values()):
            documented_limitations = _documented_limitations(
                section, baseline_evidence, source, acceptance['basis'])
        else:
            require(not has_unscorable,
                    'baseline unscorable outcome is missing from the indeterminate counts')
    require(acceptance.get('scoring_errata_sha256', {}) == errata,
            'acceptance does not bind the exact baseline scoring errata')
    require(all(not any(u.get(k) == 'INVALID' for k in ('outcome', 'execution'))
                for s in sections for u in s['units']),
            'unresolved technical INVALID coverage requires correction')
    partial_review = acceptance.get('partial_coverage')
    if partial_binding is not None:
        _check_partial_review(partial_binding, partial_review)
    else:
        require('partial_coverage' not in acceptance,
                'partial_coverage review is only for an eligible PARTIALLY_COMPLETE baseline')
    human_review_sha = None
    for section in sections:
        if section.get('methodology') != 'helicopterbench/3':
            continue
        human = section.get('human_benchmark_review')
        if isinstance(human, dict) and human.get('state') == 'NOT_APPLICABLE_NO_SUBMISSION':
            objective = section.get('objective_benchmark') or {}
            require(human.get('artifact_sha256') is None
                    and objective.get('final_score') is None
                    and objective.get('mechanical_points') is None
                    and objective.get('categories') is None,
                    'no-submission disposition cannot conceal a scored game')
            continue
        require(isinstance(human, dict) and human.get('state') == 'FINALIZED',
                'HelicopterBench /3 requires a completed attributed human review')
        require(human.get('unresolved_items') == []
                and human.get('open_disputes') == [],
                'HelicopterBench /3 material questions/disagreements remain unresolved')
        require(type(human.get('final_points')) is int and 0 <= human['final_points'] <= 100,
                'HelicopterBench /3 human score is not finalized')
        human_review_sha = human.get('human_review_sha256')
        require(isinstance(human_review_sha, str)
                and re.fullmatch(r'[0-9a-f]{64}', human_review_sha),
                'HelicopterBench /3 exact human-review identity required')
        require(acceptance.get('helicopterbench_human_review_sha256') == human_review_sha,
                'acceptance does not bind the exact reconciled human review')
    # Existing explicit privacy/scope holds cannot disappear through acceptance.
    require(export['disposition'] != 'WEBSITE_BLOCKED',
            'resolve the exceptional website hold before closeout')
    require(export['disposition'] != 'NOT_FOR_PUBLICATION' or export.get('reason') ==
            'Existing campaign visibility retained; export does not authorize publication.',
            'an explicit nonpublication hold needs separate correction')
    public_safe(export)
    receipt = {k: acceptance[k] for k in (
        'schema', 'decision', 'campaign_id', 'reviewed_at', 'basis',
        'review_source_sha256', 'section_manifests')}
    if human_review_sha is not None:
        receipt['helicopterbench_human_review_sha256'] = human_review_sha
    if errata:
        receipt['scoring_errata_sha256'] = errata
    if exclusions:
        receipt['excluded_sections'] = exclusions
    if partial_binding is not None:
        receipt['partial_coverage'] = partial_review
    public_safe(receipt)
    require((review_context is None) == ('review_context_sha256' not in acceptance),
            'review context and its digest must be supplied together')
    require(review_context is None or partial_binding is not None,
            'review context is only supported for an explicit partial-coverage prose decision')
    if partial_binding is not None:
        try:
            decision = json.loads(source)
        except (ValueError, UnicodeDecodeError):
            try:
                approval = source.decode('utf-8')
            except UnicodeDecodeError as exc:
                raise policy.CheckError('publication.acceptance: original prose decision must be UTF-8') from exc
            require(approval.strip() and not approval.lstrip().startswith(('{', '[')),
                    'original prose decision must be nonempty, not malformed JSON')
            scope = approval
            if review_context is not None:
                context = Path(review_context).read_bytes()
                require(acceptance['review_context_sha256'] == hashlib.sha256(context).hexdigest(),
                        'original reviewed context mismatch')
                try:
                    scope = context.decode('utf-8')
                except UnicodeDecodeError as exc:
                    raise policy.CheckError('publication.acceptance: original reviewed context must be UTF-8') from exc
                receipt['review_context_sha256'] = acceptance['review_context_sha256']
            identities = {partial_binding['profile_revision'], *manifests.values(),
                          *(item['manifest_sha256'] for item in exclusions.values()),
                          *errata.values()}
            if human_review_sha is not None:
                identities.add(human_review_sha)
            cited = set(re.findall(r'(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])', scope))
            require(identities <= cited and re.search(r'\bPARTIALLY_COMPLETE\b', scope),
                    'original prose decision or its reviewed context does not bind the exact partial scope')
        else:
            require(review_context is None,
                    'structured owner decisions must match the receipt without review context')
            require(decision == {k: v for k, v in receipt.items()
                                 if k not in ('schema', 'reviewed_at', 'review_source_sha256')},
                    'original owner decision does not explicitly authorize the exact partial scope')
    result = dict(export, disposition='WEBSITE_READY',
                  scientific_acceptance=receipt,
                  reason='HUMAN_ACCEPTED scientific review; routine public-safe publication is standing-authorized.')
    if verified_ordinary_core or verified_text_core:
        result['reason'] = 'HUMAN_ACCEPTED scientific review; publication requires separate owner authorization.'
    if exclusions:
        result['welp_sections'] = sections
        result['excluded_sections'] = excluded_sections
        result['acceptance_scope'] = 'SELECTED_SECTIONS_ONLY'
        result['quality'] = dict(export.get('quality') or {},
            capability_highlights=[s['section'] + ': ' + str(len(s['units']))
                                   + ' recorded identities' for s in sections])
        result['public_summary'] = (
            'Only the explicitly accepted independent sections are public findings. '
            'Owner-deferred sections retain historical manifest attribution, '
            'not accepted scores. Original negative and limited outcomes remain.')
    if partial_binding is not None:
        quality = result.get('quality') or {}
        result['quality'] = dict(quality, key_guardrails=[
            *quality.get('key_guardrails', ()),
            *(f"{uid}: {basis}" for uid, basis in partial_review['unavailable_because'].items()),
            f"Supported conclusions: {partial_review['supported_conclusions']}",
            f"Not established: {partial_review['unsupported_conclusions']}",
        ])
    if documented_limitations is not None:
        quality = result.get('quality') or {}
        result['quality'] = dict(quality, key_guardrails=[
            *quality.get('key_guardrails', ()), documented_limitations])
    if exclusions or partial_binding is not None or documented_limitations is not None:
        public_safe(result)
    return result


def attach_gameplay(campaign, export, descriptor):
    """Verify event-specific captured bytes; never generate substitute footage."""
    identity = export['identity']
    section = next((s for s in export['welp_sections']
                    if s['section'] == 'helicopterbench'), None)
    if section is None:
        raise policy.CheckError('publication.media: no HelicopterBench section')
    extraction = store.read_json(Path(campaign) / 'sections/helicopterbench/extraction.json')
    expected = {
        'event_id': identity['event_id'], 'profile_id': section['profile_id'],
        'methodology': section['methodology'],
        'game_sha256': extraction['artifact_sha256'],
        'model_artifact_sha256': export['artifact']['sha256']}
    if any(descriptor.get(k) != v for k, v in expected.items()):
        raise policy.CheckError('publication.media: event/profile/artifact attribution mismatch')
    video = Path(descriptor['video_path'])
    if policy.file_sha(video) != descriptor.get('sha256'):
        raise policy.CheckError('publication.media: captured video checksum mismatch')
    try:
        probe = json.loads(subprocess.check_output([
            'ffprobe', '-v', 'error', '-show_streams', '-show_format',
            '-of', 'json', str(video)], timeout=30))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise policy.CheckError('publication.media: MP4 format verification failed') from exc
    stream = next((s for s in probe['streams'] if s.get('codec_type') == 'video'), {})
    if (stream.get('codec_name') != 'h264'
            or 'mp4' not in probe['format']['format_name'].split(',')
            or float(probe['format'].get('duration', 0)) <= 0):
        raise policy.CheckError('publication.media: positive-duration H.264 MP4 required')
    media = dict(expected, sha256=descriptor['sha256'],
                 url=f"/media/evaluations/{identity['event_id']}/gameplay.mp4",
                 duration_seconds=float(probe['format']['duration']),
                 width=stream['width'], height=stream['height'],
                 label='Actual independently executed gameplay from the evaluated generated artifact.')
    public_safe(media)
    return dict(export, gameplay_media=media)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('campaign', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--acceptance', type=Path,
                        help='external evidence-bound HUMAN_ACCEPTED review receipt')
    parser.add_argument('--review-source', type=Path,
                        help='private original human decision source (hashed, never exported)')
    parser.add_argument('--review-context', type=Path,
                        help='private original scope explicitly approved in a linked prose reply (hashed, never exported)')
    parser.add_argument('--gameplay-media', type=Path,
                        help='event-bound captured MP4 descriptor; requires ffprobe')
    parser.add_argument('--gameplay-unavailable-reason',
                        help='why genuine footage is unavailable; never substitute a demonstration')
    args = parser.parse_args(argv)
    if args.destination.resolve().is_relative_to(args.campaign.resolve()):
        raise policy.CheckError('publication.destination: export must not mutate its scientific source')
    value = export_campaign(args.campaign,
                            acceptance=store.read_json(args.acceptance) if args.acceptance else None,
                            review_source=args.review_source, review_context=args.review_context)
    if args.gameplay_media and args.gameplay_unavailable_reason:
        raise policy.CheckError('publication.media: captured footage and unavailable reason are exclusive')
    if args.gameplay_media:
        value = attach_gameplay(args.campaign, value, store.read_json(args.gameplay_media))
    elif args.gameplay_unavailable_reason:
        public_safe(args.gameplay_unavailable_reason)
        value['gameplay_unavailable_reason'] = args.gameplay_unavailable_reason
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    with args.destination.open('xb') as target:
        target.write(policy.canonical(value) + b'\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
