"""Append-only reconciliation of ordered quality checks in finalized baselines."""
import hashlib
import json
from pathlib import Path
import re

from . import baseline, policy, runner

SCHEMA = 'welp-ordered-json-erratum/1'
_PREFIX = 'ordered-json-'


def reconstruct(section, manifest, profile, task, resolved, original):
    """Return a finding only when lost source order changes a scored verdict."""
    check = task.get('check') or {}
    if (task.get('scorer') != 'quality' or check.get('method') != 'json_object_exact'
            or 'key_order' in check or original['outcome'] not in ('PASS', 'FAIL')):
        return None
    source_task = baseline.ordered_quality_source(task)
    saved_order = list(check['keys'])
    source_order = source_task['check']['key_order']
    if saved_order == source_order:
        return None
    path = Path(resolved['path'])
    corrected, fatal = runner.replay_attempt(profile, source_task, path)
    if (fatal or corrected['outcome'] not in ('PASS', 'FAIL')
            or any(resolved.get(k) != v for k, v in original.items())
            or any(corrected[k] != original[k] for k in ('execution', 'completion', 'limits', 'reason'))):
        raise policy.CheckError('scoring_errata.replay: not an isolated scoring-order discrepancy')
    if corrected['outcome'] == original['outcome']:
        return None
    evidence_paths = ['fixture.json'] + [str((path / file).relative_to(section))
                                        for file in ('request.json', 'response.raw', 'score.json')]
    return {
        'campaign_id': section.parents[1].name, 'section': section.name,
        'unit_id': task['id'], 'attempt_id': path.name,
        'manifest_sha256': policy.file_sha(section / 'manifest.json'),
        'source_fixture': source_task['source']['path'],
        'source_fixture_sha256': source_task['source']['sha256'],
        'evidence': {name: manifest['files'][name] for name in evidence_paths},
        'saved_key_order': saved_order, 'source_key_order': source_order,
        'original_outcome': original['outcome'], 'source_oracle_outcome': corrected['outcome'],
    }


def reconcile(campaign, findings):
    """Verify sidecar contents against findings reconstructed from sealed bytes."""
    verified = {}
    for path in sorted((campaign / 'errata').glob(f'{_PREFIX}*.json')):
        uid = path.stem.removeprefix(_PREFIX)
        if uid not in findings:
            raise policy.CheckError(f'scoring_errata.binding: no demonstrated discrepancy for {uid}')
        raw = path.read_bytes()
        try:
            document = json.loads(raw)
        except ValueError as exc:
            raise policy.CheckError(f'scoring_errata.document: malformed JSON for {uid}') from exc
        if (not isinstance(document, dict) or document.get('schema') != SCHEMA
                or document.get('reconciliation') != findings[uid]):
            raise policy.CheckError(f'scoring_errata.binding: {uid} differs from reconstructed evidence')
        attribution = document.get('attribution')
        if (not isinstance(attribution, dict)
                or not all(isinstance(attribution.get(k), str) and attribution[k].strip()
                           for k in ('finding_id', 'author', 'recorded_at', 'review_reference', 'review_sha256'))
                or not re.fullmatch(r'[A-Z0-9]+(?:-[A-Z0-9]+)*', attribution['finding_id'])
                or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', attribution['recorded_at'])
                or not re.fullmatch(r'[a-f0-9]{64}', attribution['review_sha256'])):
            raise policy.CheckError(f'scoring_errata.attribution: incomplete attribution for {uid}')
        verified[uid] = {**findings[uid], 'attribution': attribution,
                         'erratum_sha256': hashlib.sha256(raw).hexdigest()}
    return verified, {uid: finding for uid, finding in findings.items() if uid not in verified}
