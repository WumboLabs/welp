"""Offline-verifiable admission of an Advanced Tool Use generation request.

Only ``record`` contacts the metadata endpoint.  A receipt retains the native
responses; ``verify`` derives the decision again from those responses and the
saved admission rather than trusting a reported token count.
"""
import base64
import http.client
import json
import re
import urllib.error
from pathlib import Path

from . import context, policy

VERSION = 'advanced-tool-native-fit/1'
_SECTION = 'advanced-tool-use'
_METHODS = frozenset(('tool-use-advanced/1', 'tool-use-advanced/2'))
TECHNICAL_SECTION = 'native-fit-qualification'
_HEX = re.compile(r'^[0-9a-f]{64}$')
_TRANSPORT = (OSError, TimeoutError, urllib.error.URLError, http.client.HTTPException,
              UnicodeDecodeError, json.JSONDecodeError)


def _fail(message):
    raise policy.CheckError('native_fit: ' + message)


def _bindings(profile, body, admission, config, path, step):
    if not all(isinstance(v, dict) for v in (profile, body, admission, config)):
        _fail('profile, request, admission and section identity must be objects')
    if type(step) is not int or step < 1:
        _fail('invalid exchange')
    technical = policy.is_native_fit_qualification(profile)
    section = TECHNICAL_SECTION if technical else _SECTION
    if technical:
        methodology = policy.METHODOLOGY_NATIVE_FIT_QUALIFICATION
        if config.get('methodology') != methodology:
            _fail('invalid section, gate or fixture identity')
    else:
        methodology = config.get('methodology')
        if methodology not in _METHODS:
            _fail('invalid section, gate or fixture identity')
    binding_key = 'authority_sha256' if technical else 'gate_sha256'
    authority = config.get('authority') if technical else config.get('gate')
    path = Path(path)
    if (len(path.parents) < 3 or path.parent.parent.name != 'evidence'
            or path.parents[2].name != section or not path.name.isdigit()
            or int(path.name) < 1 or path.parent.name not in config.get('unit_ids', [])):
        _fail('invalid unit or attempt path')
    if (config.get('section') != section
            or config.get('native_fit') != VERSION
            or not isinstance(authority, dict)
            or not isinstance(config.get('fixture_sha256'), str)
            or not _HEX.fullmatch(config['fixture_sha256'])):
        _fail('invalid section, gate or fixture identity')
    try:
        compatible = policy.compatible_profiles(profile, config['profile'])
        capacity = profile['runtime']['context_capacity']
        reserve = body['max_tokens']
        echo = admission['echo']
        profile_sha = policy.digest(profile)
        if (not compatible or config.get('profile_revision') != policy.digest(config['profile'])
                or admission.get('profile_revision') != profile_sha
                or admission.get('evidence_kind') != profile['evidence_kind']
                or admission.get('methodology') != profile['framework']['methodology']
                or admission.get('stage') != 'online' or admission.get('ok') is not True
                or not isinstance(echo, dict)):
            _fail('incompatible profile or admission')
        if type(capacity) is not int or capacity < 1 or type(reserve) is not int or reserve < 1:
            _fail('invalid capacity or submission reserve')
        if not isinstance(body.get('messages'), list) or not isinstance(body.get('tools'), list):
            _fail('request is not a native tool conversation')
        if body.get('model') != profile['runtime']['serve']['model_id']:
            _fail('request model mismatch')
        return {'profile_sha256': profile_sha, 'admission_sha256': policy.digest(admission),
                'echo_sha256': policy.digest(echo), 'request_sha256': policy.digest(body),
                binding_key: policy.digest(authority),
                'fixture_sha256': config['fixture_sha256'], 'section': section,
                'unit_id': path.parent.name, 'attempt_id': path.name, 'exchange': step,
                'submission_reserve': reserve, 'context_capacity': capacity}
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, policy.CheckError):
            raise
        raise policy.CheckError('native_fit: malformed identity or geometry') from exc


def qualify(profile, admission):
    """Check the evidenced route once per attempt or offline replay.

    The caller may reuse the result only with the identical profile and
    admission; receipt bindings independently retain both digests.
    """
    try:
        echo = admission['echo']
        configuration = echo.get('configuration')
        if isinstance(configuration, dict) and configuration.get('source') == (
                'WELP llama.cpp meter bridge; native props retained unmodified'):
            # Upstream /props n_ctx is n_ctx_slot, not total server context.
            props = configuration.get('native_props')
            settings = props.get('default_generation_settings') if isinstance(props, dict) else None
            if (not isinstance(settings, dict) or type(settings.get('n_ctx')) is not int
                    or settings['n_ctx'] != profile['runtime']['context_capacity']):
                return False
        if policy.protocol_defects(profile, echo):
            return False
        if isinstance(configuration, dict) and not policy.native_configuration(profile):
            expected = policy.expected_echo(profile)
            if any(configuration.get(key) != expected[key] for key in ('engine', 'backend')):
                return False
        declaration = policy.context_meter_declaration(profile)
        if profile['evidence_kind'] == 'SOFTWARE_TEST':
            # Synthetic profiles do not claim a real native tool parity proof.
            # Their observed configuration must nevertheless be the full echo.
            configuration = echo.get('configuration')
            capabilities = profile.get('capabilities') or {}
            return (isinstance(configuration, dict)
                    and not policy.echo_defects(profile, configuration)
                    and capabilities.get('native_tools') is True
                    and (capabilities.get('context_meter') is True or declaration is not None))
        if (profile['evidence_kind'] not in ('REAL_MODEL', policy.NATIVE_FIT_QUALIFICATION_KIND)
                or declaration is None):
            return False
        if ((profile.get('capabilities') or {}).get('native_tools') is not True
                or policy.meter_evidence_defects(profile)):
            return False
        probe = echo['meter_probe']
        witnesses = declaration['witnesses']
        replay = probe['witness_replay']
        if len(replay) != len(witnesses):
            return False
        rows = {row['name']: row for row in replay}
        if len(rows) != len(replay) or len({w['name'] for w in witnesses}) != len(witnesses):
            return False
        continuation = False
        for witness in witnesses:
            row = rows[witness['name']]
            request = json.loads(Path(witness['request']['path']).read_bytes())
            ids = policy.meter_observation_ids(profile, row)
            if (row.get('render_request') != request or not ids
                    or len(ids) != witness['meter_tokens'] or row.get('live_tokens') != len(ids)):
                return False
            if witness['class'] == 'tool_continuation':
                messages = request.get('messages')
                if isinstance(request.get('tools'), list) and request['tools'] and isinstance(messages, list):
                    calls = set()
                    for message in messages:
                        if not isinstance(message, dict):
                            continue
                        if message.get('role') == 'assistant' and isinstance(message.get('tool_calls'), list):
                            calls.update(call['id'] for call in message['tool_calls']
                                         if isinstance(call, dict) and isinstance(call.get('id'), str)
                                         and call['id'])
                        elif message.get('role') == 'tool' and message.get('tool_call_id') in calls:
                            continuation = True
        return continuation
    except (KeyError, TypeError, ValueError, OSError, AttributeError):
        return False


def _exception_evidence(exc):
    if isinstance(exc, urllib.error.HTTPError):
        try:
            raw = base64.b64encode(exc.read()).decode('ascii')
        except (OSError, http.client.HTTPException) as read_error:
            return {'kind': 'http', 'status': exc.code, 'raw_base64': None,
                    'read_error': str(read_error)}
        return {'kind': 'http', 'status': exc.code, 'raw_base64': raw}
    if isinstance(exc, json.JSONDecodeError):
        return {'kind': 'invalid_json', 'raw': exc.doc}
    if isinstance(exc, UnicodeDecodeError):
        return {'kind': 'invalid_utf8', 'raw_base64': base64.b64encode(exc.object).decode('ascii')}
    return {'kind': 'transport', 'detail': str(exc)}


def _result(profile, bindings, meter, error, qualified):
    """Validate native stages and derive the only permissible decision."""
    if not qualified:
        if meter is not None or error != {'stage': 'qualification', 'kind': 'unsupported'}:
            _fail('unsupported route evidence mismatch')
        return None, 'METER_FAILURE'
    if not isinstance(meter, dict) or set(meter) != {
            'method', 'request_sha256', 'render_request', 'render_response',
            'tokenize_request', 'tokenize_response', 'input_tokens', 'context_capacity'}:
        _fail('malformed meter evidence')
    paired = policy.paired_meter(profile)
    method = policy.meter_contract(profile) if paired else 'native_apply_template_tokenize_with_tools'
    if (meter['method'] != method
            or meter['request_sha256'] != bindings['request_sha256']
            or policy.digest(meter['render_request']) != bindings['request_sha256']
            or meter['context_capacity'] != bindings['context_capacity']):
        _fail('meter request or geometry mismatch')
    rendered = meter['render_response']
    prompt = rendered.get('prompt') if isinstance(rendered, dict) else None
    token_request = meter['tokenize_request']
    tokenized = meter['tokenize_response']
    if error is not None:
        if not isinstance(error, dict) or error.get('stage') not in (('render',) if paired else ('render', 'tokenize')):
            _fail('malformed meter error')
        kind = error.get('kind')
        if kind == 'transport':
            valid_error = set(error) == {'stage', 'kind', 'detail'} and isinstance(error['detail'], str)
        elif kind == 'invalid_json':
            valid_error = set(error) == {'stage', 'kind', 'raw'} and isinstance(error['raw'], str)
            if valid_error:
                try:
                    json.loads(error['raw'])
                except ValueError:
                    pass
                else:
                    valid_error = False
        elif kind == 'http':
            valid_error = (type(error.get('status')) is int and 100 <= error['status'] <= 599)
            if error.get('raw_base64') is None:
                valid_error = (valid_error
                               and set(error) == {'stage', 'kind', 'status', 'raw_base64', 'read_error'}
                               and isinstance(error['read_error'], str))
            else:
                valid_error = valid_error and set(error) == {'stage', 'kind', 'status', 'raw_base64'}
                try:
                    base64.b64decode(error['raw_base64'], validate=True)
                except (ValueError, TypeError, KeyError):
                    valid_error = False
        elif kind == 'invalid_utf8':
            valid_error = set(error) == {'stage', 'kind', 'raw_base64'}
            try:
                raw = base64.b64decode(error['raw_base64'], validate=True)
                try:
                    raw.decode('utf-8')
                except UnicodeDecodeError:
                    pass
                else:
                    valid_error = False
            except (ValueError, TypeError, KeyError):
                valid_error = False
        else:
            valid_error = False
        if (not valid_error or meter['input_tokens'] is not None
                or tokenized is not None
                or (error['stage'] == 'render' and (rendered is not None or token_request is not None))
                or (error['stage'] == 'tokenize' and (not isinstance(prompt, str) or not prompt
                    or 'error' in rendered
                    or token_request != {'content': prompt, 'add_special': True, 'parse_special': True}))):
            _fail('inconsistent failed meter stage')
        return None, 'METER_FAILURE'
    if paired:
        if token_request is not None or tokenized is not None:
            _fail('paired meter must not retain a separate tokenize exchange')
    elif not isinstance(prompt, str) or not prompt or (isinstance(rendered, dict) and 'error' in rendered):
        if token_request is not None or tokenized is not None or meter['input_tokens'] is not None:
            _fail('inconsistent malformed render')
        return None, 'METER_FAILURE'
    elif policy.canonical(token_request) != policy.canonical(policy.meter_token_request(prompt)):
        _fail('tokenizer request mismatch')
    ids = policy.meter_observation_ids(profile, meter)
    if not ids or (isinstance(tokenized, dict) and 'error' in tokenized):
        if meter['input_tokens'] is not None:
            _fail('inconsistent malformed tokens')
        return None, 'METER_FAILURE'
    count = len(ids)
    if type(meter['input_tokens']) is not int or meter['input_tokens'] != count:
        _fail('native token count mismatch')
    return count, ('FIT' if count + bindings['submission_reserve'] <= policy.usable_context_capacity(profile)
                   else 'GEOMETRY_INFEASIBLE')


def _receipt(profile, bindings, meter, error, qualified):
    count, decision = _result(profile, bindings, meter, error, qualified)
    return {'version': VERSION, **bindings, 'meter': meter, 'error': error,
            'input_tokens': count, 'decision': decision}


def record(profile, body, admission, config, path, step, *, qualified=None,
           before_metadata=None):
    bindings = _bindings(profile, body, admission, config, path, step)
    if qualified is None:
        qualified = qualify(profile, admission)
    if type(qualified) is not bool:
        _fail('invalid precomputed qualification')
    if not qualified:
        return _receipt(profile, bindings, None, {'stage': 'qualification', 'kind': 'unsupported'}, False)
    try:
        options = {} if before_metadata is None else {'before_metadata': before_metadata}
        meter = context.measure_native_request(profile, body, exact=True, **options)
        error = None
    except _TRANSPORT as exc:
        meter = exc.native_measurement
        error = {'stage': exc.native_stage, **_exception_evidence(exc)}
    return _receipt(profile, bindings, meter, error, True)


def verify(profile, body, admission, config, path, step, receipt, *, qualified=None):
    bindings = _bindings(profile, body, admission, config, path, step)
    if not isinstance(receipt, dict):
        _fail('receipt must be an object')
    if qualified is None:
        qualified = qualify(profile, admission)
    if type(qualified) is not bool:
        _fail('invalid precomputed qualification')
    expected = _receipt(profile, bindings, receipt.get('meter'), receipt.get('error'), qualified)
    if policy.canonical(receipt) != policy.canonical(expected):
        _fail('receipt binding or derived decision mismatch')
    return receipt
