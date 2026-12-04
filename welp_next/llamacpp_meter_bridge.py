"""Loopback llama.cpp configuration echo and request bridge (Linux).

Run with `python -m welp_next.llamacpp_meter_bridge CONFIG.json`.
The bridge forwards native payloads without rewriting them.
"""
import hashlib
import http.client
import json
import select
import socket
import sys
import threading
from contextlib import closing, contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from pathlib import Path


@contextmanager
def _cancel_on_disconnect(downstream, upstream):
    """Keep the transport cancellable even while HTTPResponse owns its socket file."""
    cancelled = threading.Event()
    wake, done = socket.socketpair()
    with wake, done:
        poll = select.poll()
        # Don't consume client bytes or wake on pipelined data. This bridge
        # serves one request per connection; a peer FIN is abandonment.
        poll.register(downstream, select.POLLRDHUP)
        poll.register(wake, select.POLLIN)

        def watch():
            if any(fd == wake.fileno() for fd, _ in poll.poll()):
                return
            cancelled.set()
            with suppress(OSError):
                upstream.shutdown(socket.SHUT_RDWR)
            with suppress(OSError):
                downstream.shutdown(socket.SHUT_RDWR)

        watcher = threading.Thread(target=watch)
        watcher.start()
        try:
            yield cancelled
        finally:
            done.close()
            watcher.join()


def _same_sampler(got, want):
    if type(want) is int:
        return type(got) is int and got == want
    return type(got) in (int, float) and abs(got - want) <= 1e-7


def _configuration(config, props):
    if not isinstance(props, dict):
        raise ValueError('native /props is not an object')
    if props.get('model_alias') != config['model_alias'] or props.get('model_path') != config['model_path']:
        raise ValueError('native model identity differs from the qualified deployment')
    template = props.get('chat_template')
    if not isinstance(template, str) or hashlib.sha256(template.encode()).hexdigest() != config['template_sha256']:
        raise ValueError('native chat template differs from the qualified native template')
    settings = props.get('default_generation_settings') or {}
    if settings.get('n_ctx') != config['context_capacity']:
        raise ValueError('native context differs')
    for key, want in config['sampling'].items():
        if not _same_sampler((settings.get('params') or {}).get(key), want):
            raise ValueError(f'native sampler default differs: {key}')
    build = props.get('build_info')
    if not isinstance(build, str) or not build or not config['engine']['version'].startswith(build):
        raise ValueError('native build differs')
    return {'artifact_sha256': config['artifact_sha256'], 'backend': config['backend'],
            'engine': config['engine'], 'sampling': config['sampling'], 'reasoning': config['reasoning'],
            'context_capacity': settings['n_ctx'],
            'source': 'WELP llama.cpp meter bridge; native props retained unmodified', 'native_props': props}


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def _reply(self, status, value):
        raw = json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _forward(self):
        self.close_connection = True
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length < 0 or self.headers.get('Transfer-Encoding'):
                raise ValueError('expected a Content-Length framed request')
            body = self.rfile.read(length) if self.command == 'POST' else None
        except OSError:
            return  # downstream went away during upload
        except ValueError as error:
            with suppress(OSError):
                self._reply(400, {'error': str(error)})
            return
        if body is not None and len(body) != length:
            return

        echo = self.command == 'GET' and self.path.partition('?')[0] == self.server.echo_path
        path = '/props' if echo else self.path
        timeout = 30 if echo else self.server.upstream_timeout
        headers = {'Connection': 'close'}
        if body is not None:
            headers['Content-Type'] = self.headers.get('Content-Type', 'application/json')
        cancelled = None
        committed = False
        try:
            with closing(http.client.HTTPConnection(*self.server.upstream, timeout=timeout)) as connection:
                connection.connect()
                # Retain the actual socket: getresponse() may detach it from
                # HTTPConnection when the response is connection-delimited.
                with _cancel_on_disconnect(self.connection, connection.sock) as cancelled:
                    connection.request(self.command, path, body=body, headers=headers)
                    with connection.getresponse() as response:
                        if echo:
                            if response.status != 200:
                                raise ValueError('native /props unavailable')
                            value = _configuration(self.server.config, json.loads(response.read()))
                            committed = True
                            self._reply(200, value)
                            return
                        committed = True
                        self.send_response(response.status)
                        content_type = response.getheader('Content-Type')
                        if content_type:
                            self.send_header('Content-Type', content_type)
                        if not response.chunked and (length := response.getheader('Content-Length')):
                            self.send_header('Content-Length', length)
                        self.end_headers()
                        while chunk := response.read1(65536):
                            self.wfile.write(chunk)
        except (OSError, http.client.HTTPException, ValueError) as error:
            if committed or (cancelled is not None and cancelled.is_set()):
                return  # never append an error envelope to a native response
            status = 504 if isinstance(error, TimeoutError) else 503
            with suppress(OSError):
                self._reply(status, {'error': str(error)})

    do_GET = _forward
    do_POST = _forward


class MeterBridge(ThreadingHTTPServer):
    def __init__(self, config, *, upstream_timeout=310):
        self.config = config
        self.upstream = tuple(config['upstream'])
        self.echo_path = config.get('echo_path', '/welp-configuration')
        self.upstream_timeout = upstream_timeout
        listen = tuple(config['listen'])
        if not all(IPv4Address(address[0]).is_loopback for address in (listen, self.upstream)):
            raise ValueError('both bridge addresses must be IPv4 loopback')
        super().__init__(listen, _Handler)


def main():
    config = json.loads(Path(sys.argv[1]).read_text())
    with MeterBridge(config) as server:
        print(f'LLAMACPP_METER_BRIDGE_READY {server.server_address} -> {server.upstream}', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
