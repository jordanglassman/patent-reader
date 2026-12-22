"""Run in isolated Linux staging with Caddy. Only synthetic loopback traffic."""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest


class Sink(BaseHTTPRequestHandler):
    """Consume the full body so both framing modes exercise Caddy's reader."""

    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_POST(self) -> None:
        if 'Content-Length' in self.headers:
            size = int(self.headers['Content-Length'])
            if len(self.rfile.read(size)) != size:
                return
        else:
            while True:
                line = self.rfile.readline().strip()
                if not line:
                    return
                size = int(line, 16)
                if len(self.rfile.read(size + 2)) != size + 2:
                    return
                if not size:
                    break
        self.send_response(204)
        self.end_headers()


@unittest.skipUnless(shutil.which('caddy'), 'Caddy required for proxy integration')
class ProxyTest(unittest.TestCase):
    def test_size_boundary_and_outage(self) -> None:
        with ThreadingHTTPServer(('127.0.0.1', 0), Sink) as upstream, TemporaryDirectory() as tmp:
            with socket.socket() as reservation:
                reservation.bind(('127.0.0.1', 0))
                port = reservation.getsockname()[1]
            template = Path('deploy/Caddyfile').read_text()
            # Retain shared snippets and the actual reader route. No admin API or public TLS.
            head, sites = template.split('www.citedref.com {')
            route = sites.split('\ncitedref.com {')[1]
            config = (head.replace('{', '{\n\tadmin off', 1)
                      + f'http://127.0.0.1:{port} {{\n\tbind 127.0.0.1'
                      + route.replace('127.0.0.1:8000', f'127.0.0.1:{upstream.server_port}'))
            path = Path(tmp) / 'Caddyfile'
            path.write_text(config)
            env = dict(os.environ, XDG_CONFIG_HOME=tmp, XDG_DATA_HOME=tmp, HOME=tmp)
            proxy = subprocess.Popen(['caddy', 'run', '--config', str(path), '--adapter', 'caddyfile'],
                                     cwd=tmp, env=env)
            try:
                for _ in range(100):
                    self.assertIsNone(proxy.poll())
                    try:
                        with socket.create_connection(('127.0.0.1', port), timeout=1):
                            break
                    except ConnectionRefusedError:
                        time.sleep(.05)
                else:
                    self.fail('Proxy failed to start')

                def post(n: int, chunked: bool, status: int, message: bytes) -> None:
                    client = HTTPConnection('127.0.0.1', port, timeout=5)
                    try:
                        body = b'x' * n
                        client.request('POST', '/', iter([body[:8000], body[8000:]]) if chunked else body)
                        response = client.getresponse()
                        self.assertEqual(response.status, status)
                        self.assertEqual(response.read(), message)
                        if status >= 400:
                            self.assertIn('no-store', response.headers['Cache-Control'])
                            self.assertEqual(response.headers['Referrer-Policy'], 'no-referrer')
                            self.assertIn("frame-ancestors 'none'", response.headers['Content-Security-Policy'])
                    finally:
                        client.close()

                worker = Thread(target=upstream.serve_forever, daemon=True)
                worker.start()
                try:
                    for streamed in (False, True):
                        post(16000, streamed, 204, b'')
                        for size in (16001, 20000):
                            post(size, streamed, 413, b'Request too large')
                finally:
                    upstream.shutdown()
                    worker.join()
                upstream.server_close()
                post(20, False, 502, b'Request unavailable')
            finally:
                proxy.terminate()
                proxy.wait(timeout=10)


if __name__ == '__main__':
    unittest.main()
