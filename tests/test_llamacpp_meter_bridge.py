"""Exercise the bridge over real loopback sockets, without model inference."""
import hashlib
import http.client
import json
import select
import threading
import time
import unittest
from contextlib import closing, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from welp_next import llamacpp_meter_bridge, runner


_USAGE = {'prompt_tokens': 5, 'completion_tokens': 11, 'total_tokens': 16}
_CALL = {'id': 'call-native', 'type': 'function',
         'function': {'name': 'lookup', 'arguments': '{"id":1}'}}
_TOOL = {'role': 'tool', 'tool_call_id': 'call-native', 'content': '{"ok":true}'}
_REASONING = b'data: {"choices":[{"delta":{"reasoning_content":"native thought"}}]}\n\n'


def _completion(message):
    return json.dumps({'choices': [{'message': message, 'finish_reason':
                                   'tool_calls' if 'tool_calls' in message else 'stop'}],
                       'usage': _USAGE,
                       'timings': {'prompt_per_second': 30, 'predicted_per_second': 12}}).encode()


class _Probe:
    def __init__(self):
        self.started = threading.Event()
        self.stop = threading.Event()
        self.finish = threading.Event()
        self.admitted_at = self.ended_at = None
        self.cancelled = False


class MeterBridgeTest(unittest.TestCase):
    def setUp(self):
        self.probes = {}
        self.slot = threading.Lock()
        self.requests = []
        self.props = {'model_alias': 'test-alias', 'model_path': '/test-model',
                      'chat_template': 'native template', 'build_info': 'b123',
                      'default_generation_settings': {'n_ctx': 1024, 'params': {'seed': 42}}}
        fixture = self

        class Native(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *_):
                pass

            def reply(self, status, raw):
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def chunk(self, raw):
                self.wfile.write(f'{len(raw):x}\r\n'.encode() + raw + b'\r\n')

            def do_GET(self):
                self.reply(200, json.dumps(fixture.props).encode())

            def do_POST(self):
                raw = self.rfile.read(int(self.headers['Content-Length']))
                fixture.requests.append(raw)
                body = json.loads(raw)
                tag = body.get('probe')
                if tag == 'error':
                    self.reply(422, b'{"error":"native rejection"}')
                    return
                if tag in fixture.probes:
                    probe = fixture.probes[tag]
                    with fixture.slot if tag != 'unrelated' else nullcontext():
                        probe.admitted_at = time.monotonic()
                        try:
                            if body.get('stream'):
                                self.send_response(200)
                                self.send_header('Content-Type', 'text/event-stream')
                                self.send_header('Transfer-Encoding', 'chunked')
                                self.send_header('Connection', 'close')
                                self.end_headers()
                                self.chunk(_REASONING)
                            probe.started.set()
                            until = time.monotonic() + 2
                            while not probe.finish.is_set() and time.monotonic() < until:
                                if select.select([self.connection], [], [], .01)[0]:
                                    probe.cancelled = True
                                    return
                            if body.get('stream'):
                                self.chunk(b'data: ' + json.dumps({'usage': _USAGE}).encode() + b'\n\n'
                                           b'data: [DONE]\n\n')
                                self.chunk(b'')
                            else:
                                self.reply(200, _completion({'content': 'complete'}))
                        except OSError:
                            probe.cancelled = True
                        finally:
                            probe.ended_at = time.monotonic()
                            probe.stop.set()
                    return
                if body.get('tools') and body['messages'][-1]['role'] != 'tool':
                    self.reply(200, _completion({'content': None, 'reasoning_content': 'native thought',
                                                 'tool_calls': [_CALL]}))
                else:
                    self.reply(200, _completion({'content': '{"ok":true}',
                                                 'reasoning_content': 'native thought'}))

        self.native = ThreadingHTTPServer(('127.0.0.1', 0), Native)
        self._serve(self.native)
        self.config = {'listen': ['127.0.0.1', 0], 'upstream': self.native.server_address,
                       'model_alias': 'test-alias', 'model_path': '/test-model',
                       'template_sha256': hashlib.sha256(b'native template').hexdigest(),
                       'artifact_sha256': 'f' * 64, 'engine': {'name': 'llama.cpp', 'version': 'b123-test'},
                       'backend': 'test', 'sampling': {'seed': 42}, 'reasoning': {'arm': 'ON'},
                       'context_capacity': 1024}
        self.bridge = llamacpp_meter_bridge.MeterBridge(self.config)
        self._serve(self.bridge)
        self.profile = self._profile(self.bridge)

    def _serve(self, server):
        worker = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01})
        worker.start()

        def close():
            server.shutdown()
            server.server_close()
            worker.join()

        self.addCleanup(close)

    @staticmethod
    def _profile(server):
        return {'runtime': {'serve': {'endpoint': f'http://127.0.0.1:{server.server_port}/v1'}}}

    def _client(self):
        return http.client.HTTPConnection(*self.bridge.server_address, timeout=2)

    def _probe(self, name):
        self.probes[name] = probe = _Probe()
        self.addCleanup(probe.finish.set)
        return probe

    def _send(self, client, body):
        client.request('POST', '/v1/chat/completions', body=json.dumps(body).encode())

    def test_metadata_and_native_nonstream_tool_continuation(self):
        with closing(self._client()) as client:
            client.request('GET', '/welp-configuration?check=1')
            with client.getresponse() as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(json.load(response)['native_props'], self.props)
            self.props['build_info'] = ''
            client.request('GET', '/welp-configuration')
            with client.getresponse() as response:
                self.assertEqual(response.status, 503)
                self.assertEqual(json.load(response)['error'], 'native build differs')

        body = {'messages': [{'role': 'user', 'content': 'test'}], 'tools': [_CALL],
                'response_format': {'type': 'json_object'}, 'chat_template_kwargs': {'enable_thinking': True}}
        with closing(self._client()) as client:
            raw = json.dumps(body, indent=2).encode()
            client.request('POST', '/v1/chat/completions', body=raw)
            with client.getresponse() as response:
                self.assertEqual(response.status, 200)
                native = response.read()
            message = {'content': None, 'reasoning_content': 'native thought', 'tool_calls': [_CALL]}
            self.assertEqual(native, _completion(message))
            body['messages'] += [{'role': 'assistant', **message}, _TOOL]
            self._send(client, body)
            with client.getresponse() as response:
                self.assertEqual(response.read(), _completion({'content': '{"ok":true}',
                                                               'reasoning_content': 'native thought'}))
            self.assertEqual(self.requests[0], raw)
            self.assertEqual(json.loads(self.requests[1]), body)

    def test_native_stream_keeps_usage_and_done(self):
        probe = self._probe('stream')
        probe.finish.set()
        exchange = runner._http_exchange(self.profile, {'probe': 'stream', 'stream': True}, 2)
        self.assertIsNone(exchange['error'])
        self.assertEqual(exchange['status'], 200)
        self.assertTrue(exchange['raw'].startswith(_REASONING))
        self.assertTrue(exchange['raw'].endswith(b'data: [DONE]\n\n'))
        self.assertEqual(runner.reconstruct_response(exchange['raw'], streaming=True)['usage'], _USAGE)
        self.assertIsNotNone(exchange['ttft_seconds'])

    def test_client_deadline_releases_native_slot_and_keeps_usage_unavailable(self):
        for stream in (False, True):
            with self.subTest(stream=stream):
                abandoned = self._probe('abandoned')
                next_probe = self._probe('next')
                next_probe.finish.set()
                exchange = runner._http_exchange(self.profile, {'probe': 'abandoned', 'stream': stream}, .25)
                deadline_observed = time.monotonic()
                next_result = runner._http_exchange(self.profile, {'probe': 'next'}, 1)
                self.assertTrue(abandoned.started.is_set())
                self.assertTrue(abandoned.stop.is_set())
                self.assertTrue(abandoned.cancelled)
                self.assertLessEqual(abandoned.ended_at, next_probe.admitted_at)
                self.assertLess(next_probe.admitted_at - deadline_observed, 1)
                self.assertIsNone(next_result['error'])
                self.assertEqual(runner.reconstruct_response(next_result['raw'])['usage'], _USAGE)
                self.assertTrue(exchange['timed_out'])
                self.assertIn('client deadline', exchange['error'])
                self.assertEqual(exchange['raw'], _REASONING if stream else b'')
                self.assertEqual(exchange['status'], 200 if stream else None)
                recon = runner.reconstruct_response(exchange['raw'], streaming=stream)
                timings = runner._timings(exchange, recon['usage'], runner._usage_source(exchange, recon['usage']))
                self.assertFalse(timings['usage'])
                self.assertEqual(timings['usage_source'], 'UNAVAILABLE')
                self.assertIsNone(timings['native_timings'])
                self.assertEqual(timings['tokens_per_second']['generation'], runner.UNKNOWN)

    def test_explicit_disconnect_isolated_from_normal_completion(self):
        for stream in (False, True):
            with self.subTest(stream=stream):
                aborted = self._probe('aborted')
                unrelated = self._probe('unrelated')
                with closing(self._client()) as client, closing(self._client()) as other:
                    self._send(client, {'probe': 'aborted', 'stream': stream})
                    self._send(other, {'probe': 'unrelated'})
                    self.assertTrue(aborted.started.wait(1))
                    self.assertTrue(unrelated.started.wait(1))
                    response = client.getresponse() if stream else None
                    if response is not None:
                        self.assertEqual(response.read(len(_REASONING)), _REASONING)
                        response.close()
                    client.close()
                    unrelated.finish.set()
                    with other.getresponse() as response:
                        self.assertEqual(response.read(), _completion({'content': 'complete'}))
                    self.assertTrue(aborted.stop.wait(1))
                    self.assertTrue(aborted.cancelled)
                    self.assertFalse(unrelated.cancelled)

    def test_completion_disconnect_race_does_not_hold_the_slot(self):
        for name in ('race-1', 'race-2', 'race-3'):
            probe = self._probe(name)
            with closing(self._client()) as client:
                self._send(client, {'probe': name})
                self.assertTrue(probe.started.wait(1))
                probe.finish.set()
            self.assertTrue(probe.stop.wait(1))
        next_probe = self._probe('after-race')
        next_probe.finish.set()
        result = runner._http_exchange(self.profile, {'probe': 'after-race'}, 1)
        self.assertEqual(runner.reconstruct_response(result['raw'])['usage'], _USAGE)

    def test_upstream_timeout_is_not_client_budget_and_releases_slot(self):
        slow = self._probe('slow')
        bridge = llamacpp_meter_bridge.MeterBridge(self.config, upstream_timeout=.15)
        self._serve(bridge)
        exchange = runner._http_exchange(self._profile(bridge), {'probe': 'slow'}, 2)
        self.assertEqual(exchange['status'], 504)
        self.assertFalse(exchange['timed_out'])
        self.assertEqual(exchange['error'], 'HTTP 504')
        self.assertTrue(slow.stop.wait(1))
        self.assertTrue(slow.cancelled)
        rejected = runner._http_exchange(self.profile, {'probe': 'error'}, 2)
        self.assertEqual(rejected['status'], 422)
        self.assertEqual(rejected['raw'], b'{"error":"native rejection"}')
