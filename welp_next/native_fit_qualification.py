"""One-shot, non-scored qualification of the shared native-fit dispatch."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import signal
import sys
import time

from . import advanced_tool_use, native_fit, policy, preflight, reporting, runner, store

SECTION = native_fit.TECHNICAL_SECTION
VERSION = policy.METHODOLOGY_NATIVE_FIT_QUALIFICATION
CASES = ('initial', 'continuation', 'exact', 'overflow')


def _fail(message):
    raise policy.CheckError(f'{SECTION}: {message}')


def _utc(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() != timedelta(0):
        _fail('authority requires UTC timestamps')
    return parsed


def _now():
    return datetime.now(timezone.utc)


def _scope(bundle, root):
    try:
        profile, original = bundle['profile'], bundle['deployment_profile']
        authority, inventory, resource = (bundle[k] for k in ('authority', 'requests', 'resource_admission'))
        policy.validate_profile(original, core_baseline=True)
        policy.validate_profile(profile)
        if not policy.is_native_fit_qualification(profile):
            _fail('expected a technical qualification profile')
        synthetic = original['evidence_kind'] == 'SOFTWARE_TEST'
        if (original['evidence_kind'] not in policy.MODEL_EVIDENCE_KINDS
                or profile['evidence_kind'] != ('SOFTWARE_TEST' if synthetic else policy.NATIVE_FIT_QUALIFICATION_KIND)
                or profile != {**original, **{k: profile[k] for k in ('profile_id', 'campaign_id', 'campaign_root',
                                                                    'framework', 'evidence_kind')}}
                or root != Path(profile['campaign_root']).resolve()
                or root == Path(original['campaign_root']).resolve()):
            _fail('qualification must retain the original deployment in a separate evidence root')
        if not synthetic and policy.context_meter_declaration(profile) is None:
            _fail('authentic qualification requires an admitted native meter')
        if profile.get('capabilities', {}).get('native_tools') is not True:
            _fail('native tools are not qualified')
        limits = authority['limits']
        reserve = policy.task_budget(profile, {})['max_tokens']
        capacity = profile['runtime']['context_capacity']
        if (authority['kind'] != VERSION or authority['evidence_root'] != str(root)
                or authority['deployment_profile_sha256'] != policy.digest(original)
                or authority['profile_sha256'] != policy.digest(profile)
                or authority['requests_sha256'] != policy.digest(inventory)
                or authority['resource_admission_sha256'] != policy.digest(resource)
                or not isinstance(authority['owner_reference'], str) or not authority['owner_reference'].strip()
                or resource['admitted'] is not True or resource['evidence_kind'] != profile['evidence_kind']
                or resource['profile_sha256'] != policy.digest(profile)
                or any(type(limits[k]) is not int for k in ('generations', 'metadata', 'wall_seconds', 'generation_seconds'))
                or limits['generations'] != 3 or not 1 <= limits['metadata'] <= 64
                or not 1 <= limits['generation_seconds'] <= policy.task_budget(profile, {})['timeout_seconds']
                or not limits['generation_seconds'] <= limits['wall_seconds'] <= 900
                or limits['reserve'] != reserve or limits['capacity'] != capacity):
            _fail('mismatched authority, inventory, admission or operating limits')
        begin, end = (_utc(authority[k]) for k in ('not_before_utc', 'expires_utc'))
        if not timedelta(0) < end - begin <= timedelta(minutes=15):
            _fail('invalid authority window')
        if not isinstance(inventory, dict) or set(inventory) != set(CASES):
            _fail('expected exactly the four qualification controls')
        if not synthetic and (reserve, capacity) != (4096, 16384):
            _fail('unsupported authentic qualification geometry')
        _, tasks = advanced_tool_use.load_tasks()
        scored = [runner.request_body(profile, task)['messages'] for task in tasks.values()]
        for name in CASES:
            row = inventory[name]
            count, task = row['prompt_tokens'], row['request']
            body = runner.request_body(profile, task)
            if (set(row) != {'prompt_tokens', 'request'} or not isinstance(task, dict)
                    or set(task) != {'messages', 'tools', 'tool_choice'}
                    or type(count) is not int or count < 1 or not task['tools'] or not task['tool_choice']
                    or body['max_tokens'] != reserve or body['stream'] is not False
                    or task['messages'] in scored or not isinstance(task['messages'], list)
                    or not task['messages'] or task['messages'][0]['role'] != 'user'):
                _fail('invalid technical request inventory')
            boundary = capacity - reserve
            if (name == 'exact' and count != boundary or name == 'overflow' and count != boundary + 1
                    or name in CASES[:2] and count >= boundary):
                _fail('inventory does not bind the expected boundary')
        first, follow = (inventory[name]['request'] for name in CASES[:2])
        messages = follow['messages']
        if (len(first['messages']) != 1 or len(messages) != 3 or first['messages'] != messages[:1]
                or follow['tools'] != first['tools'] or follow['tool_choice'] != first['tool_choice']
                or messages[1]['role'] != 'assistant' or messages[2]['role'] != 'tool'
                or not any(call['id'] == messages[2]['tool_call_id'] and call['id']
                           for call in messages[1]['tool_calls'])
                or inventory['continuation']['prompt_tokens'] <= inventory['initial']['prompt_tokens']):
            _fail('expected a correlated, schema-identical tool continuation')
        return {'profile': profile, 'profile_revision': policy.digest(profile), 'authority': authority,
                'section': SECTION, 'methodology': VERSION, 'native_fit': native_fit.VERSION,
                'fixture_sha256': policy.digest(inventory), 'unit_ids': CASES}
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        if isinstance(exc, policy.CheckError):
            raise
        raise policy.CheckError(f'{SECTION}: malformed qualification scope') from exc


def _source():
    observed = runner.observed_inventory()
    if not all(observed[k]['complete'] for k in ('source', 'fixtures')):
        _fail('incomplete implementation inventory')
    return {k: observed[k]['snapshot_sha256'] for k in ('source', 'fixtures')}


def _path(root, name):
    return root / SECTION / 'evidence' / name / '0001'


def _response_result(exchange, recon, fit):
    if runner._fatal_condition(exchange['raw'], exchange['error'], recon['envelope']):
        return 'FATAL_DEVICE_CONDITION'
    if (exchange['error'] or type(exchange['status']) is not int or exchange['status'] != 200
            or not recon['complete']):
        return 'GENERATION_FAILURE'
    if (recon['usage'] or {}).get('prompt_tokens') is None or runner._fit_usage_error(recon, fit):
        return 'PROMPT_ACCOUNTING_MISMATCH'
    return 'PARITY'


def _expected(name, row, fit):
    return (fit['input_tokens'] == row['prompt_tokens']
            and fit['decision'] == ('GEOMETRY_INFEASIBLE' if name == 'overflow' else 'FIT'))


def run(bundle_path, expected_sha256):
    bundle_path = Path(bundle_path)
    raw_bundle = bundle_path.read_bytes()
    bundle_file_sha = hashlib.sha256(raw_bundle).hexdigest()
    bundle = json.loads(raw_bundle)
    if not isinstance(bundle, dict) or policy.digest(bundle.get('authority')) != expected_sha256:
        _fail('expected explicit technical authority digest')
    root = Path(bundle['profile']['campaign_root']).resolve()
    config = _scope(bundle, root)
    profile, authority = config['profile'], config['authority']
    limits = authority['limits']
    start, expires = (_utc(authority[k]) for k in ('not_before_utc', 'expires_utc'))
    deadline = min((expires - _now()).total_seconds(), limits['wall_seconds']) + time.monotonic()
    metadata_count = 0
    case = 'admission'

    def check_grant(*, dispatch=False):
        now = _now()
        try:
            unchanged = policy.file_sha(bundle_path) == bundle_file_sha
        except FileNotFoundError:
            unchanged = False
        if (not unchanged
                or not start <= now < expires
                or time.monotonic() + (limits['generation_seconds'] if dispatch else 0) >= deadline):
            _fail('technical authority changed, expired or cannot fit the next operation')
        return {'sha256': expected_sha256, 'checked_utc': now.isoformat()}

    def before_metadata(route, payload, timeout):
        nonlocal metadata_count
        grant = check_grant()
        if metadata_count >= limits['metadata'] or time.monotonic() + timeout >= deadline:
            _fail('metadata allowance or deadline exhausted')
        metadata_count += 1
        store.put_json(root / 'metadata' / f'{metadata_count:04d}.json',
                       {'case': case, 'route': route, 'payload_sha256': policy.digest(payload), **grant})

    def expired(signum, frame):
        _fail('technical qualification wall clock expired')

    check_grant()
    if _source() != authority['implementation']:
        _fail('implementation differs from technical authority')
    # Offline preflight verifies routing and retained deployment files before any contact.
    preflight.offline(profile)
    with store.locked(root):
        store.put_json(root / 'scope.json', bundle)  # No restarting, including after interruption.
        previous = signal.signal(signal.SIGALRM, expired)
        signal.setitimer(signal.ITIMER_REAL, max(1e-6, deadline - time.monotonic()))
        try:
            admission = preflight.online(profile, before_metadata=before_metadata)
            store.put_json(root / 'admission.json', admission)
            qualified = native_fit.qualify(profile, admission)
            for case in CASES:
                row = bundle['requests'][case]
                body = runner.request_body(profile, row['request'])
                path = _path(root, case)

                def check_fit(fit):
                    if fit['decision'] != 'METER_FAILURE' and not _expected(case, row, fit):
                        _fail('observed native count or boundary differs from the authorized control')

                fit, exchange, recon, _, _ = runner._guarded_native_exchange(
                    profile, body, admission, config, path, 1, limits['generation_seconds'],
                    qualified=qualified, check_grant=check_grant,
                    before_metadata=before_metadata, check_fit=check_fit)
                if exchange is None:
                    if fit['decision'] != 'GEOMETRY_INFEASIBLE':
                        break
                else:
                    raw = exchange.pop('raw')
                    store.put(path / 'response.raw', raw)
                    store.put_json(path / 'exchange.json', exchange)
                    if _response_result({**exchange, 'raw': raw}, recon, fit) != 'PARITY':
                        break
        except policy.CheckError as exc:
            store.put_json(root / 'stop.json', {'case': case, 'reason': str(exc)})
            if hasattr(exc, 'evidence'):
                store.put_json(root / 'admission-failure.json', exc.evidence)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
        result = _reconstruct(root, expected_sha256)
        store.put_json(root / 'result.json', result)
        files = reporting.manifest_files(root)
        store.put_json(root / 'manifest.json', {'files': files})
        return result


def _admission_routes(profile, admission):
    """Project the exact metadata traffic of admitted native profiles."""
    rows = [('/models', None), (profile['runtime']['serve']['echo_path'], None)]
    echo = admission['echo']
    declaration = policy.context_meter_declaration(profile)
    if declaration is not None:
        probe = echo['meter_probe']
        route = policy.meter_prompt_path(profile)
        pairs = [(probe['request'], probe['tokenize_request']), (probe['request'], probe['repeat_tokenize_request'])]
        pairs.extend((witness['render_request'], witness['tokenize_request']) for witness in probe['witness_replay'])
        for request, tokens in pairs:
            rows.append((route, request))
            if tokens is not None:
                rows.append(('/tokenize', tokens))
        if policy.native_configuration(profile) and 'controls_contrast' in profile['reasoning']:
            rows.append((route, echo['contrast_probe']['render_request']))
    elif profile['runtime']['engine']['name'] == 'llama.cpp':
        probe = echo['template_probe']
        rows.extend([('/apply-template', probe['request']), ('/tokenize', {
            'content': probe['response']['prompt'], 'add_special': True, 'parse_special': True})])
        if 'controls_contrast' in profile['reasoning']:
            rows.append(('/apply-template', echo['contrast_probe']['request']))
    return [(route, policy.digest(payload)) for route, payload in rows]


def _reconstruct(root, expected_sha256):
    bundle = store.read_json(root / 'scope.json')
    config = _scope(bundle, root)
    profile, authority = config['profile'], config['authority']
    if policy.digest(authority) != expected_sha256:
        _fail('retained authority differs from the independent pin')
    begin, end = (_utc(authority[k]) for k in ('not_before_utc', 'expires_utc'))

    def valid_check(row):
        return (row['sha256'] == expected_sha256 and begin <= _utc(row['checked_utc']) < end)

    admission_path = root / 'admission.json'
    admission = store.read_json(admission_path) if admission_path.exists() else None
    qualified = bool(admission and native_fit.qualify(profile, admission))
    cases = {}
    intents = responses = 0
    stop = False
    stage = 'INCOMPLETE'
    meter_routes = []
    expected_paths = set()
    for name in CASES:
        path = _path(root, name)
        if not path.exists():
            stop = True
            continue
        if stop or not admission:
            _fail('evidence after a stop or without admission')
        fit_path = runner._fit_path(path, 1)
        expected_paths.add(fit_path)
        row = bundle['requests'][name]
        body = runner.request_body(profile, row['request'])
        fit = native_fit.verify(profile, body, admission, config, path, 1,
                                store.read_json(fit_path), qualified=qualified)
        if fit['meter'] is not None:
            meter_routes.append((name, policy.meter_prompt_path(profile), policy.digest(body)))
            token_request = fit['meter']['tokenize_request']
            if token_request is not None:
                meter_routes.append((name, '/tokenize', policy.digest(token_request)))
        disposition = fit['decision']
        if disposition != 'METER_FAILURE' and not _expected(name, row, fit):
            disposition = 'CONTROL_MISMATCH'
        intent_path = path / 'generation-0001-intent.json'
        raw_path, exchange_path = path / 'response.raw', path / 'exchange.json'
        if intent_path.exists():
            expected_paths.add(intent_path)
            intent = store.read_json(intent_path)
            if (disposition != 'FIT' or intent['request'] != body
                    or intent.get('native_fit_sha256') != policy.digest(fit)
                    or intent.get('accounting') != policy.ATTEMPT_ACCOUNTING
                    or not valid_check(intent['technical_authority'])
                    or not begin.timestamp() <= intent['epoch'] < end.timestamp()):
                _fail('generation intent is not bound to a valid fit and authority')
            intents += 1
        if raw_path.exists() and exchange_path.exists() and intent_path.exists():
            expected_paths.update((raw_path, exchange_path))
            raw = raw_path.read_bytes()
            response = store.read_json(exchange_path)
            if response.get('streaming') is not False:
                _fail('generation response stream does not match the request')
            disposition = _response_result({**response, 'raw': raw}, runner.reconstruct_response(raw), fit)
            responses += 1
        elif raw_path.exists() and intent_path.exists():
            expected_paths.add(raw_path)  # A crash may leave original raw bytes without transport conditions.
            disposition = 'UNKNOWN_GENERATION'
        elif disposition == 'FIT':
            disposition = 'UNKNOWN_GENERATION' if intent_path.exists() else 'NO_GENERATION_INTENT'
        cases[name] = {'disposition': disposition, 'input_tokens': fit['input_tokens']}
        stop = disposition not in ('PARITY', 'GEOMETRY_INFEASIBLE')
    evidence_root = root / SECTION / 'evidence'
    if any(p.is_symlink() for p in evidence_root.rglob('*')):
        _fail('unexpected symlink in generation evidence')
    actual_paths = {p for p in evidence_root.rglob('*') if p.is_file()}
    if actual_paths != expected_paths:
        _fail('unexpected generation, score or fit evidence')
    metadata = sorted((root / 'metadata').glob('*.json'))
    if len(metadata) > authority['limits']['metadata'] or intents > authority['limits']['generations']:
        _fail('retained requests exceed their authority')
    metered = []
    admitted = []
    for index, path in enumerate(metadata, 1):
        receipt = store.read_json(path)
        if path.name != f'{index:04d}.json' or not valid_check(receipt):
            _fail('invalid metadata accounting')
        if receipt['case'] == 'admission' and not metered:
            admitted.append((receipt['route'], receipt['payload_sha256']))
        else:
            metered.append((receipt['case'], receipt['route'], receipt['payload_sha256']))
    if (metered[:len(meter_routes)] != meter_routes
            or (admission and admitted != _admission_routes(profile, admission))):
        _fail('metadata accounting does not reconstruct the admission and fit receipts')
    if [v['disposition'] for v in cases.values()] == ['PARITY'] * 3 + ['GEOMETRY_INFEASIBLE']:
        if (intents != 3 or responses != 3 or metered != meter_routes or (root / 'stop.json').exists()):
            _fail('inconsistent completed qualification accounting')
        stage = 'QUALIFIED'
    return {'version': VERSION, 'status': stage, 'evidence_kind': profile['evidence_kind'],
            'model_science_eligible': False, 'cases': cases, 'metadata_intents': len(metadata),
            'generation_intents': intents, 'generation_responses': responses}


def verify(root, expected_sha256):
    root = Path(root).resolve()
    reporting.verify_manifest(root)
    result = _reconstruct(root, expected_sha256)
    if result != store.read_json(root / 'result.json'):
        _fail('summary is not independently reproducible')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('run', 'verify'))
    parser.add_argument('path', type=Path, help='bound authority bundle (run) or technical evidence root (verify)')
    parser.add_argument('--authority-sha256', required=True)
    args = parser.parse_args(argv)
    try:
        action = run if args.action == 'run' else verify
        result = action(args.path, args.authority_sha256)
    except (OSError, ValueError, policy.CheckError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result['status'] == 'QUALIFIED' else 2


if __name__ == '__main__':
    raise SystemExit(main())
