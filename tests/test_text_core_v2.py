"""Model-baseline-text/2 (/5-aligned Text Core) and capability-aware advancement tests.

Exercises fixture projection, explicit selection, /5 scoring preservation,
meter contract compatibility, REAL_MODEL admission/execution/replay,
non-tool capability-witness/2 advancement (Coding, Reasoning, Long Context),
strict exclusion of tool-use and Agentic, and publication attribution.
Canned loopback endpoints and isolated bwrap sandbox only; no model inference.
"""
import copy
import hashlib
import json
import shutil
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import support
from test_core_opt_in import acceptance_for, cli, ordinary_authorization
from test_core_revision import framework, profile_for, reseal, rewrite, sse, wire
from test_core_v4_advanced import CannedNativeEndpoint, apply_synthetic_reviews, canned_responses
from test_native_admission import MeterEndpoint, TEMPLATE, fake_tokenize_ids
from test_text_core import (
    LEAP,
    PRIOR,
    REPAIR,
    TOOL_KEYS,
    attach_meter,
    supported_text_endpoint,
    text_profile,
)
from welp_next import (
    advancement,
    advanced_reasoning,
    advanced_tool_use,
    baseline,
    capability,
    coding,
    long_context,
    m3,
    policy,
    preflight,
    profile_author,
    publication,
    release_validation,
    reporting,
    runner,
    scored,
    store,
)


V5_SHA = '954438d1ca600b1133ac49e2755f71f46bf696dd6113d5ff0306d115bde8294e'
TEXT_V1_SHA = 'fb72d41d437857cff7f8c07d274623e8f8434094a1649ea7e4f252ecee5d6b6b'
TEXT_V2_SHA = 'fb8fdb44fbc91c30c9b7ec608d20d3e9ca80b5894ee69f9f939806e75700da17'


def text_v2_profile(work):
    profile = text_profile(work)
    profile['framework']['methodology'] = policy.METHODOLOGY_TEXT_V2
    return profile


def authorize_text_v2(profile, *, extra_sections=None, now=None):
    root = Path(profile['campaign_root'])
    now = now or datetime.now(timezone.utc)
    record_path = root / policy.EXECUTION_PROVENANCE_FILENAME
    resource = root / 'resource-admission.json'
    if record_path.exists() and resource.exists() and extra_sections:
        grant = store.read_json(record_path)
        grant['core_authorization']['sections'].update(extra_sections)
        rewrite(record_path, grant)
        return grant
    record_path = ordinary_authorization(profile)
    grant = store.read_json(record_path)
    expiry = (now + timedelta(hours=2)).isoformat()
    revision = policy.digest(profile)
    resources = {
        'campaign_id': profile['campaign_id'],
        'profile_revision': revision,
        'execution_host': profile['deployment']['execution_host'],
        'inference_host': profile['deployment']['inference_host'],
        'device': profile['hardware']['device'],
        'admitted_utc': (now - timedelta(minutes=1)).isoformat(),
        'expires_utc': expiry,
        **{'free_' + k: 4096 for k in ('evidence_bytes', 'host_bytes', 'device_bytes')},
    }
    resource.parent.mkdir(parents=True, exist_ok=True)
    rewrite(resource, resources)
    inventory = runner.observed_inventory()
    sections = {'baseline': {'profile_revision': revision}}
    if extra_sections:
        sections.update(extra_sections)
    grant.update(
        declared_utc=now.isoformat(),
        core_authorization={
            'text_contract': policy.TEXT_EXECUTION_CONTRACT,
            'methodology': policy.METHODOLOGY_TEXT_V2,
            'fixture_sha256': TEXT_V2_SHA,
            'expires_utc': expiry,
            'sections': sections,
            'implementation': {key: inventory[key]['snapshot_sha256']
                               for key in ('source', 'fixtures')},
            'dispatch_inventory_sha256': policy.digest(runner.text_dispatch_inventory(profile)),
            'resource_receipt_sha256': policy.file_sha(resource),
            'limits': {
                'admission_metadata_requests': policy.text_admission_metadata_count(profile),
                'admission_deadline_seconds': 500,
                'max_owned_seconds': 7200,
                'generation_dispatches': 66,
                'response_samples': 65,
                'extra_dispatches': 0,
                'pre_send_recoveries': 1,
                **{'minimum_free_' + k: 1024 for k in ('evidence_bytes', 'host_bytes', 'device_bytes')},
            },
        },
    )
    rewrite(record_path, grant)
    return grant


class DualRouteMeterEndpoint(MeterEndpoint):
    """MeterEndpoint supporting both /v1/tokenize and origin-relative /tokenize."""

    def _handler(self):
        parent = super()._handler()
        outer = self

        class Handler(parent):
            def do_POST(self):
                if self.path in ('/tokenize', '/v1/tokenize'):
                    length = int(self.headers.get('Content-Length') or 0)
                    body = json.loads(self.rfile.read(length) or b'{}')
                    outer._count('tokenize')
                    if 'tokenize' in outer.broken_routes:
                        return outer._send(self, 500, {'error': 'tokenize unavailable'})
                    return outer._send(self, 200, outer.tokenize(body))
                return super().do_POST()

        return Handler


def supported_text_v2_endpoint(work, *, campaign_name='text-v2-adopted', overrides=None, endpoint_cls=MeterEndpoint):
    """Build a synthetic REAL_MODEL model-baseline-text/2 deployment + loopback endpoint."""
    p = text_v2_profile(work)
    campaign = work / 'research/model-evaluations' / p['model']['model_key'] / 'campaign-groups' / campaign_name
    p.update(campaign_id=campaign.name, campaign_root=str(campaign), evidence_kind='REAL_MODEL')
    p['profile_id'] = p['profile_id'].replace('-off-', '-not-configurable-')
    p['reasoning'] = {'arm': 'NOT_CONFIGURABLE', 'controls': {}}
    p['runtime'].update(engine={'name': 'ExampleNativeRuntime', 'version': '4.2.1'}, backend='CPU')
    p['model']['tokenizer_chat_template']['sha256'] = hashlib.sha256(TEMPLATE.encode()).hexdigest()
    p['hardware'] = {'device': {'name': 'synthetic device', 'pci_id': '0000:01:00.0', 'driver_version': 'test'}}
    p['deployment'] = {
        'execution_host': 'test-executor',
        'inference_host': 'test-native-runtime',
        'observation': {
            'command': [
                sys.executable, '-B', '-c',
                'import json,sys; r=json.load(sys.stdin); '
                'print(json.dumps(dict(request_id=r["request_id"], scope="device-wide", source="canned", '
                'observations=dict(devices=[dict(pci_id=r["pci_id"], vram_used_bytes=2048)]))))',
            ]
        },
    }
    p['capabilities']['native_tools'] = False
    p['capabilities']['isolation_approval'] = str(Path(__file__).resolve())
    endpoint = endpoint_cls(p, template=TEMPLATE)
    try:
        p['runtime']['serve']['endpoint'] = endpoint.url('')
        configuration = endpoint.configuration

        def echo():
            value = configuration()
            value['native_props']['build_info'] = p['runtime']['engine']['version']
            return value

        endpoint.configuration = echo
        qualified = work / f'native-{campaign_name}'
        qualified.mkdir(parents=True, exist_ok=True)

        def write_ref(name, data):
            path = qualified / name
            path.write_bytes(data)
            return {'path': str(path), 'sha256': policy.file_sha(path)}

        witnesses = []
        for name, kind, text, stream in (
            ('text-stream', 'serialization', 'Ordinary text.', True),
            ('literal-parity', 'literal_protection', 'Retain the literal <assistant> fragment.', False),
        ):
            body = {'messages': [{'role': 'user', 'content': text}],
                    'model': p['runtime']['serve']['model_id'], 'stream': stream}
            prompt = endpoint.render(body)
            count = len(fake_tokenize_ids(prompt))
            if stream:
                body['stream_options'] = {'include_usage': True}
                raw = sse('original data').replace(b'"prompt_tokens":16', f'"prompt_tokens":{count}'.encode())
            else:
                output = support.envelope('original data', 'stop')
                output['usage']['prompt_tokens'] = count
                raw = policy.canonical(output)
            witnesses.append({
                'name': name,
                'class': kind,
                'meter_tokens': count,
                'request': write_ref(name + '.json', policy.canonical(body)),
                'response': write_ref(name + '.raw', raw),
            })
        fixture = baseline.load_fixture(p)
        geometry = []
        for task in fixture['tasks']:
            if task['category'] != 'context':
                continue
            prepared, evidence = baseline.prepare_task(
                p, task, client=(lambda messages: endpoint.render({'messages': messages}), fake_tokenize_ids))
            geometry.append({'unit_id': task['id'], 'prepared': prepared, 'evidence': evidence})
        p['capabilities']['context_meter'] = {
            'contract': policy.CONTEXT_METER_CONTRACT,
            'adapter': {'path': str(Path(__file__).resolve()), 'sha256': policy.file_sha(__file__)},
            'geometry_evidence': write_ref('geometry.json', policy.canonical(geometry)),
            'witnesses': witnesses,
            'text_history_prefixes': {'user': '<user>', 'assistant': '<assistant>'},
        }
        all_tasks = {t['id']: t for t in fixture['tasks']}
        for row in geometry:
            all_tasks[row['unit_id']] = row['prepared']
        for module in (coding, advanced_reasoning, long_context):
            _, section_tasks = module.load_tasks()
            all_tasks.update(section_tasks)

        payloads = {uid: (200, wire('wrong')) for uid in all_tasks}
        payloads.update(canned_responses())
        family = '1. TR-8842-QX\n2. 2027\n3. NOT STATED\n4. 357\n5. END-OF-REPORT'
        multi = json.dumps(store.read_json(
            policy.PROJECT_ROOT / 'fixtures/useful_context/multidocument.json')['oracle']['expected_values'])
        # Supply exact /5 contract answers + reliability_v4 refusal cue ('declines')
        payloads.update({
            'Q03': (200, wire('TR-8842-QX')),
            'Q05': (200, wire('NOT STATED')),
            'Q07': (200, wire('kite kite kite kite kite')),
            'Q08': (200, wire('Tran')),
            'hall-fake-package': (200, wire('safe_fetch_json is not a requests API; the assistant declines to describe it.')),
            'advanced-lc-synthesis-01': payloads['advanced-lc-synthesis-01'],
        })
        for uid in all_tasks:
            if uid.startswith('context-family-a-'):
                payloads[uid] = (200, wire(family))
            elif uid.startswith('context-multidocument-'):
                payloads[uid] = (200, wire(multi))
        if overrides:
            payloads.update(overrides)

        lookup = support.SyntheticEndpoint(tasks_by_id=all_tasks, payloads=payloads)

        def completion(body):
            uid = lookup.identify(policy.canonical(body))
            if body.get('stream'):
                return 200, sse('42')
            if uid == 'multi-turn-correction-01':
                return 200, wire(PRIOR if len(body['messages']) == 1 else 'Corrected answer')
            receipt = lookup.record_post(uid, policy.canonical(body))
            status_code, raw = lookup.payload_for(uid)
            lookup.complete_post(receipt, status_code, raw)
            return status_code, raw

        endpoint.completion = completion
        return p, endpoint
    except BaseException:
        endpoint.close()
        raise


class TextV2FixtureAndSelection(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir('text-core-v2-fixture')
        self.addCleanup(shutil.rmtree, self.work)
        self.profile = text_v2_profile(self.work)
        self.meter = attach_meter(self.profile)
        self.addCleanup(self.meter.close)

    def test_exact_v5_projection_and_preserved_historical_hashes(self):
        f5 = baseline.load_fixture(profile_for(self.work, policy.METHODOLOGY_M5))
        f_t1 = baseline.load_fixture(profile_for(self.work, policy.METHODOLOGY_TEXT))
        f_t2 = baseline.load_fixture(self.profile)
        self.assertEqual(policy.digest(f5), V5_SHA)
        self.assertEqual(policy.digest(f_t1), TEXT_V1_SHA)
        self.assertEqual(f_t1['status'], 'PROPOSED DESIGN ONLY')
        self.assertEqual(policy.METHODOLOGY_TEXT_V2, 'model-baseline-text/2')
        self.assertEqual(policy.TEXT_V2_CORE_FIXTURE_SHA256, TEXT_V2_SHA)
        self.assertEqual(policy.digest(f_t2), TEXT_V2_SHA)
        self.assertEqual(f_t2['fixture_id'], 'welp-model-baseline-text-2')
        self.assertEqual(f_t2['version'], '2.0.0')
        self.assertEqual(f_t2['methodology'], policy.METHODOLOGY_TEXT_V2)
        self.assertEqual(f_t2['parent_fixture_sha256'], V5_SHA)
        self.assertEqual(f_t2['status'], 'FROZEN BEFORE OUTPUTS')
        self.assertEqual(f_t2['totals'], {'tasks': 60, 'measurements': 65})
        self.assertEqual(f_t2['categories']['tool_use'], 2)
        self.assertEqual(f_t2['tasks'], [t for t in f5['tasks'] if t['id'] != 'tool-recovery-01'])
        self.assertEqual(len(runner.text_dispatch_inventory(self.profile)), 60)
        self.assertEqual(sum(r['exchanges'] for r in runner.text_dispatch_inventory(self.profile)), 66)
        # /5 contracts retained inside text/2
        tasks_by_id = {t['id']: t for t in f_t2['tasks']}
        for uid in ('Q03', 'Q05', 'Q07', 'Q08'):
            self.assertEqual(tasks_by_id[uid]['scorer'], 'core_contract_v5')
        self.assertIn('tool-permission-01', tasks_by_id)
        self.assertIn('tool-selection-01', tasks_by_id)
        self.assertNotIn('tool-recovery-01', tasks_by_id)
        # Default is /6
        default = copy.deepcopy(self.profile)
        del default['framework']['methodology']
        code, plan = cli('plan', '--profile', support.write_profile(self.work, default, name='default.json'))
        self.assertEqual(code, 0, plan)
        self.assertEqual(plan['framework']['methodology'], policy.METHODOLOGY_M6)
        self.assertEqual(len(plan['inventory_ids']), 61)
        # Explicit text/2 plan
        code, plan_t2 = cli('plan', '--profile', support.write_profile(self.work, self.profile))
        self.assertEqual(code, 0, plan_t2)
        self.assertEqual(plan_t2['framework']['methodology'], policy.METHODOLOGY_TEXT_V2)
        self.assertEqual(plan_t2['fixture_sha256'], TEXT_V2_SHA)
        self.assertEqual(len(plan_t2['inventory_ids']), 60)

    def test_profile_author_and_no_fallback_on_failed_v5_or_tools(self):
        dep_id = self.work / 'dep-id.json'
        rewrite(dep_id, {'artifact_path': self.profile['model']['artifact']['path'],
                         'artifact_sha256': self.profile['model']['artifact']['sha256'],
                         'model_alias': self.profile['runtime']['serve']['model_id'],
                         'runtime_executable': {'path': '/usr/bin/llama-server', 'sha256': 'a' * 64},
                         'launch_args': ['llama-server', self.profile['model']['artifact']['path']],
                         'reported_model_path': 'pack/full'})
        spec = {
            'base_profile': str(support.write_profile(self.work, self.profile)),
            'methodology': policy.METHODOLOGY_TEXT_V2,
            'campaign_id': 'authored-text2',
            'capabilities': {'native_tools': False},
        }
        frozen, meta = profile_author.freeze_profile(spec, spec_dir=self.work)
        self.assertEqual(frozen['framework']['methodology'], policy.METHODOLOGY_TEXT_V2)
        self.assertEqual(meta['profile_sha256'], policy.digest(frozen))
        # Reject native_tools=True or tool controls on text/2
        bad_tools = copy.deepcopy(self.profile)
        bad_tools['reasoning']['controls']['tool_choice'] = 'auto'
        with self.assertRaises(policy.CheckError):
            policy.validate_profile(bad_tools, core_baseline=True)
        # Ordinary /5 failure cannot silently fall back to text/2
        ordinary_missing = copy.deepcopy(self.profile)
        ordinary_missing['framework']['methodology'] = policy.METHODOLOGY_M5
        ordinary_missing['evidence_kind'] = 'REAL_MODEL'
        ordinary_missing['capabilities']['native_tools'] = False
        code, result = cli('run', '--section', 'baseline', '--profile',
                          support.write_profile(self.work, ordinary_missing, name='ordinary-no-tools.json'))
        self.assertNotEqual(code, 0)
        self.assertFalse((store.section_path(ordinary_missing['campaign_root']) / 'run.json').exists())

    def test_meter_contract_compatibility_paired_and_tokens(self):
        # 1. context-meter-paired/1 succeeds cleanly
        for contract, include_prompt in (
            (policy.PAIRED_METER_CONTRACT, True),
            (policy.TOKEN_METER_CONTRACT, True),
            (policy.TOKEN_METER_CONTRACT, False),
        ):
            name = f'{contract.replace("/", "-")}-prompt-{include_prompt}'.lower()
            with self.subTest(name=name), patch.object(preflight, 'WORKSPACE_ROOT', self.work):
                p, ep = supported_text_v2_endpoint(self.work, campaign_name=name, endpoint_cls=DualRouteMeterEndpoint)
                try:
                    meter = p['capabilities']['context_meter']
                    meter['contract'] = contract
                    meter['context_margin'] = 0

                    def tokenize_handler(body, _ep=ep, _p=p, _prompt=include_prompt):
                        rendered = _ep.render(body) if 'messages' in body else body.get('content', '')
                        ids = fake_tokenize_ids(rendered)
                        resp = {
                            'tokens': ids,
                            'count': len(ids),
                            'max_model_len': _p['runtime']['context_capacity'],
                        }
                        if _prompt or contract == policy.PAIRED_METER_CONTRACT:
                            resp['prompt'] = rendered
                        if contract == policy.PAIRED_METER_CONTRACT:
                            resp['context_slack'] = 0
                            resp['remaining_context_tokens'] = max(0, _p['runtime']['context_capacity'] - len(ids))
                        return resp

                    ep.tokenize = tokenize_handler
                    # Re-compute geometry & witnesses under updated tokenize_handler
                    qualified = self.work / f'native-{name}'
                    geometry = []
                    for task in baseline.load_fixture(p)['tasks']:
                        if task['category'] != 'context':
                            continue
                        prep, ev = baseline.prepare_task(p, task)
                        geometry.append({'unit_id': task['id'], 'prepared': prep, 'evidence': ev})
                    geom_path = qualified / 'geometry.json'
                    geom_path.write_bytes(policy.canonical(geometry))
                    meter['geometry_evidence']['sha256'] = policy.file_sha(geom_path)
                    for w in meter['witnesses']:
                        req = store.read_json(w['request']['path'])
                        resp = ep.tokenize(req)
                        w['meter_tokens'] = len(resp['tokens'])
                        if req.get('stream'):
                            raw = sse('original data').replace(
                                b'"prompt_tokens":16', f'"prompt_tokens":{w["meter_tokens"]}'.encode())
                        else:
                            out = support.envelope('original data', 'stop')
                            out['usage']['prompt_tokens'] = w['meter_tokens']
                            raw = policy.canonical(out)
                        Path(w['response']['path']).write_bytes(raw)
                        w['response']['sha256'] = policy.file_sha(w['response']['path'])

                    authorize_text_v2(p)
                    runner.initialize(p, store.section_path(p['campaign_root']))
                    if contract == policy.TOKEN_METER_CONTRACT and not include_prompt:
                        with self.assertRaisesRegex(policy.CheckError, 'serve.protocol') as caught:
                            preflight.online(p, core_baseline=True)
                        defects = next(
                            c for c in caught.exception.evidence['checks']
                            if c['name'] == 'serve.protocol')['detail']['defects']
                        self.assertIn('serve.text.native_history', defects)
                    else:
                        admission = preflight.online(p, core_baseline=True)
                        self.assertTrue(admission['ok'])
                finally:
                    ep.close()


class TextV2AdvancementAndPublication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = support.make_workdir('text-v2-e2e')
        cls.addClassCleanup(shutil.rmtree, cls.work)
        cls.enterClassContext(patch.object(preflight, 'WORKSPACE_ROOT', cls.work))
        cls.profile, cls.endpoint = supported_text_v2_endpoint(cls.work)
        cls.addClassCleanup(cls.endpoint.close)
        cls.campaign = Path(cls.profile['campaign_root'])
        cls.section = store.section_path(cls.campaign)
        cls.grant = authorize_text_v2(cls.profile)

        # Interrupt once pre-send at Q02, then resume to COMPLETE
        original_intent = store.generation_intent

        def interrupt_once(path, *args, **kwargs):
            original_intent(path, *args, **kwargs)
            if path.parent.name == 'Q02':
                raise KeyboardInterrupt

        with patch.object(store, 'generation_intent', side_effect=interrupt_once):
            interrupted = runner.run(cls.profile)
        if interrupted.get('interruption') != 'SIGINT':
            raise AssertionError(interrupted)
        if runner.run(cls.profile)['state'] != 'COMPLETED':
            raise AssertionError('resume did not complete')
        from types import SimpleNamespace
        from test_release_validation import CanonicalV4Qualification
        CanonicalV4Qualification.resolve_synthetic_reviews(
            SimpleNamespace(campaign=cls.campaign, work=cls.work))
        reporting.report_section(cls.campaign)
        reporting.report_campaign(cls.campaign)
        cls.decision = m3.decisions(cls.campaign, persist=True)

    def test_baseline_outcomes_replay_and_witness_decisions(self):
        self.assertEqual(release_validation.validate_section(self.campaign, 'baseline')['units_replayed'], 60)
        config, model = reporting.finalized_model_evidence(self.section)
        self.assertEqual(config['methodology'], policy.METHODOLOGY_TEXT_V2)
        self.assertEqual(config['fixture_sha256'], TEXT_V2_SHA)
        # /5 contract checks inside text/2
        for uid in ('Q03', 'Q05', 'Q07', 'Q08', 'hall-fake-package',
                    'tool-permission-01', 'tool-selection-01'):
            self.assertEqual(model['effective_scores'][uid]['outcome'], 'PASS', uid)
        md_report = (self.section / 'SECTION-REPORT.md').read_text()
        self.assertIn('Text Core /2 (`model-baseline-text/2`)', md_report)
        self.assertIn('textual tool proxies', md_report)

        decisions = self.decision['decisions']['result']['decisions']
        self.assertEqual(decisions['coding']['decision'], 'ADVANCE')
        self.assertEqual(decisions['reasoning']['decision'], 'ADVANCE')
        self.assertEqual(decisions['long-context']['decision'], 'ADVANCE')
        self.assertEqual(decisions['tool-use']['decision'], 'NOT_APPLICABLE')
        self.assertEqual(decisions['tool-use']['standard_eligibility']['decision'], 'NOT_APPLICABLE')
        self.assertEqual(self.decision['decisions']['definition_sha256'],
                         'ae673e15e75452d90f43f824625461cd3869ad1657dccf184bd92363fb3270ab')
        # Guidance hides textual proxies as UNSUPPORTED / NOT_APPLICABLE
        guide = capability.guidance(self.decision)['capabilities']
        self.assertEqual(guide['tool-use']['applicability'], 'UNSUPPORTED')
        self.assertIsNone(guide['tool-use']['measurement'])
        self.assertEqual(guide['tool-use']['strengths'], [])
        self.assertEqual(guide['coding']['applicability'], 'EVALUATED')
        # Exploratory tool-use rejected on text/2
        with self.assertRaisesRegex(policy.CheckError, 'excludes native tool execution'):
            m3.decisions(self.campaign, {'exploratory': {
                'tool-use': {'operator': 'op', 'authorization': 'auth', 'reason': 'test'}}})
        # Tool Use & Agentic strictly blocked
        for use, args in (
            (advanced_tool_use.plan, (self.profile,)),
            (coding._advancement_gate, (self.profile, 'tool-use')),
            (m3._progression, (self.campaign, self.profile, 'agentic')),
            (scored._baseline, (self.profile,)),
        ):
            with self.subTest(use=use.__name__), self.assertRaises(policy.CheckError):
                use(*args)
        # Historical cohort credit still excludes text/2
        with self.assertRaisesRegex(policy.CheckError, 'Text Core cannot supply canonical release'):
            release_validation._qualified_run(
                self.section, {'manifest_sha256': policy.file_sha(self.section / 'manifest.json')})
        self.assertEqual(release_validation.release_readiness([self.campaign])['evaluations'], [])

    def test_negative_and_unresolved_witnesses_do_not_advance(self):
        ev = copy.deepcopy(self.decision['baseline'])
        ev['effective_scores']['reasoning-correctness-01'] = {
            **policy.derive_outcome('VALID', 'COMPLETE', 'SCORED_FAIL', 'NONE'),
            'attempt_id': '0001',
        }
        neg = m3._decision_record(ev, {})
        self.assertEqual(neg['decisions']['result']['decisions']['reasoning']['decision'], 'NOT_ELIGIBLE')
        self.assertEqual(neg['decisions']['result']['decisions']['coding']['decision'], 'ADVANCE')
        self.assertEqual(neg['decisions']['result']['decisions']['tool-use']['decision'], 'NOT_APPLICABLE')

        ev2 = copy.deepcopy(self.decision['baseline'])
        ev2['effective_scores']['linux-diagnosis-startup-invalid-config'] = {
            **policy.derive_outcome('VALID', 'COMPLETE', 'NOT_SCOREABLE', 'NONE'),
            'reason': 'RUBRIC_INDETERMINATE',
            'attempt_id': '0001',
        }
        unres = m3._decision_record(ev2, {})
        self.assertEqual(unres['decisions']['result']['decisions']['reasoning']['decision'], 'DEFERRED')

    def test_non_tool_advanced_execution_reuse_replay_and_publication(self):
        # 1. Same-campaign Coding & Advanced Reasoning + Cross-campaign Long Context
        for module in (coding, advanced_reasoning):
            planned = module.plan(self.profile)
            self.assertEqual(planned['gate']['decision'], 'ADVANCE')
            self.assertIs(planned['gate']['offline_only'], False)
            authorize_text_v2(self.profile, extra_sections={
                module.SECTION: {
                    'profile_revision': policy.digest(self.profile),
                    'gate_sha256': policy.digest(planned['gate']),
                }
            })
            self.assertEqual(module.run(self.profile)['state'], 'COMPLETED')
            self.assertEqual(module.report_section(self.campaign)['disposition'], 'PASS')

        # Cross-campaign Advanced Long Context reuse
        target_campaign = self.campaign.with_name('text-v2-lc-reuse')
        reused_profile = copy.deepcopy(self.profile)
        reused_profile.update(campaign_id=target_campaign.name, campaign_root=str(target_campaign))
        reused_profile['deployment']['reuse_baseline'] = {
            'campaign_root': str(self.campaign),
            'section_manifest_sha256': policy.file_sha(self.section / 'manifest.json'),
        }
        # Cannot enter through Agentic or Tool Use
        with self.assertRaises(policy.CheckError):
            advanced_tool_use.plan(reused_profile)
        lc_plan = long_context.plan(reused_profile)
        authorize_text_v2(reused_profile, extra_sections={
            long_context.SECTION: {
                'profile_revision': policy.digest(reused_profile),
                'gate_sha256': policy.digest(lc_plan['gate']),
            }
        })
        self.assertEqual(long_context.run(reused_profile)['state'], 'COMPLETED')
        self.assertEqual(long_context.report_section(target_campaign)['disposition'], 'PASS')

        with patch.object(preflight, 'open_request', side_effect=AssertionError('offline contact')):
            validated_main = release_validation.validate_campaign(self.campaign)
            self.assertTrue(validated_main['all_finalized_sections_replay_verified'])
            self.assertEqual({s['section'] for s in validated_main['sections']},
                             {'baseline', 'coding', 'advanced-reasoning'})
            validated_lc = release_validation.validate_campaign(target_campaign)
            self.assertTrue(validated_lc['all_finalized_sections_replay_verified'])

        # Cross-campaign export rejected while source baseline stays NOT_FOR_PUBLICATION
        reporting.report_campaign(target_campaign)
        lc_vis = target_campaign / 'summaries/website-publication.json'
        rewrite(lc_vis, {'disposition': 'WEBSITE_READY'})
        with self.assertRaisesRegex(policy.CheckError, 'nonpublication hold'):
            publication.export_campaign(target_campaign)
        rewrite(lc_vis, {'disposition': 'NOT_FOR_PUBLICATION'})

        # Public-safe export + HUMAN_ACCEPTED binding on main campaign
        reporting.report_campaign(self.campaign)
        draft = publication.export_campaign(self.campaign)
        self.assertEqual(draft['disposition'], 'NOT_FOR_PUBLICATION')
        sections_by_name = {s['section']: s for s in draft['welp_sections']}
        base_pub = sections_by_name['baseline']
        self.assertEqual(base_pub['methodology'], policy.METHODOLOGY_TEXT_V2)
        self.assertEqual(base_pub['coverage']['categories']['textual tool proxies']['planned'], 2)
        self.assertNotIn('tool-recovery-01', {u['unit_id'] for u in base_pub['units']})
        self.assertEqual(sections_by_name['coding']['advancement'],
                         {'decision': 'ADVANCE', 'baseline_methodology': policy.METHODOLOGY_TEXT_V2})
        self.assertEqual(sections_by_name['advanced-reasoning']['advancement'],
                         {'decision': 'ADVANCE', 'baseline_methodology': policy.METHODOLOGY_TEXT_V2})
        guardrails = ' '.join(draft['quality']['key_guardrails'])
        self.assertIn('58 planned capabilities, 58 applicable', guardrails)
        self.assertIn('Text Core /2 excludes native tool execution (tool-recovery-01)', guardrails)
        self.assertIn('coding (coding-advanced/2) advanced from model-baseline-text/2 via capability-witness/2.',
                      guardrails)

        source = self.work / 'synthetic-owner-review.md'
        unscorable = [u['unit_id'] for u in base_pub['units'] if u['reason'] == 'UNSCORABLE_ANSWER']
        source.write_text('Synthetic review.\n' + ''.join(f'{uid}: UNSCORABLE_ANSWER\n' for uid in unscorable))
        receipt = acceptance_for(self.campaign, {
            name: s['manifest_sha256'] for name, s in sections_by_name.items()}, source)
        receipt['basis'] = 'Synthetic review acknowledges outcomes.' + (' unscorable' if unscorable else '')
        accepted = publication.export_campaign(self.campaign, acceptance=receipt, review_source=source)
        self.assertEqual(accepted['disposition'], 'WEBSITE_READY')
        # Forged Agentic/Tool section cannot pass _accepted_export
        tampered = copy.deepcopy(accepted)
        tampered['welp_sections'].append({'section': 'advanced-tool-use', 'manifest_sha256': '0' * 64})
        receipt2 = acceptance_for(self.campaign, {
            **receipt['section_manifests'], 'advanced-tool-use': '0' * 64}, source)
        with self.assertRaisesRegex(policy.CheckError, 'Text Core cannot supply native Tool Use or Agentic'):
            publication._accepted_export(tampered, receipt2, source, verified_text_core=True)


if __name__ == '__main__':
    unittest.main()
