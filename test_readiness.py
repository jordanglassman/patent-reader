"""Local-only release guardrails using synthetic request and log values."""
import ast
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys

from fastapi.testclient import TestClient

from patent_reader.api import READER_CSP, create_app
from patent_reader.cache import Cache
from patent_reader.invitations import Invitations
from patent_reader.service import Reader


def test_hosted_headers_cover_reader_denials_and_admin(tmp_path):
    origin = 'https://reader.example'
    store = Invitations(tmp_path/'access', origin)
    app = create_app(Reader(Cache(tmp_path/'cache'), offline=True), access=store)
    client = TestClient(app, base_url=origin)
    for response in [client.get('/admin'), client.get('/'), client.get('/v1/library'),
                     client.get('/', headers={'origin': 'https://other.invalid'})]:
        assert response.headers['strict-transport-security'] == 'max-age=31536000'
        assert response.headers['cross-origin-resource-policy'] == 'same-origin'
        assert 'camera=()' in response.headers['permissions-policy']
        assert 'no-store' in response.headers['cache-control']
        assert "frame-ancestors 'none'" in response.headers['content-security-policy']
    assert "script-src 'nonce-" in client.get('/').headers['content-security-policy']
    store.configure(0, 5, 0)
    assert client.get('/').headers['content-security-policy'] == READER_CSP
    script = re.search(r'<script>(.*?)</script>', Path('web/index.html').read_text(), re.S)[1]
    assert 'sha256-' + b64encode(sha256(script.encode()).digest()).decode() in READER_CSP
    assert "'unsafe-inline'" not in READER_CSP.split('script-src')[1]
    assert "'unsafe-eval'" not in READER_CSP


def test_service_log_does_not_render_request_or_exception():
    service = Path('deploy/patent-reader.service').read_text()
    assert '--no-access-log --log-config /opt/patent-reader/deploy/logging.json' in service
    assert 'LimitCORE=0' in service and '--workers 1 ' in service
    assert 'exclude http.log.access http.log.error http.handlers.reverse_proxy' in Path('deploy/Caddyfile').read_text()
    result = subprocess.run([sys.executable, '-B', '-c', """
import logging, uvicorn
uvicorn.Config('patent_reader.api:create_hosted_app', log_config='deploy/logging.json', access_log=False)
logging.getLogger('uvicorn.access').warning('synthetic path')
try:
    raise ValueError('synthetic secret')
except ValueError:
    logging.getLogger('uvicorn.error').exception('synthetic %s', 'cookie', stack_info=True)
logging.getLogger('patent_reader.eviction').warning('synthetic publication')
"""], capture_output=True, text=True, check=True)
    assert not result.stdout
    assert result.stderr.splitlines() == ['ERROR uvicorn service exception',
                                         'WARNING patent_reader cache maintenance']


def test_proxy_errors_and_redirects_have_separate_privacy_policy():
    proxy = Path('deploy/Caddyfile').read_text()
    assert 'www.citedref.com {\n\timport private_response' in proxy
    assert 'handle_errors {\n\t\timport private_response' in proxy
    assert 'respond "Request unavailable" {err.status_code}' in proxy
    # Only the matcher may inspect the internal error. Never echo it.
    assert 'respond @oversize "Request too large" 413' in proxy
    assert 'max_size 16KB' in proxy
    for line in proxy.splitlines():
        if '{err.message}' in line:
            assert line.strip().startswith('@oversize expression ')
            assert '{err.status_code} == 502' in line
            assert "endsWith('HTTP 413: http: request body too large')" in line
    for header in ('Cache-Control "no-store"', 'Referrer-Policy "no-referrer"',
                   'Strict-Transport-Security "max-age=31536000"', "default-src 'none'"):
        assert header in proxy
    unit = Path('deploy/patent-reader.service').read_text()
    assert 'ExecStartPre=/opt/patent-reader/.venv/bin/python -IB /opt/patent-reader/deploy/verify_release.py' in unit


def test_hosted_sources_avoid_pillow_imagemath():
    """Reassess GHSA-rr9w-vmjp-9cg9 before introducing these imports."""
    files = [Path(name) for name in ('detect.py', 'drawings.py', 'probe.py',
                                     'deploy/check_reader.py', 'deploy/verify_release.py')]
    files.extend(Path('patent_reader').glob('*.py'))
    for path in files:
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                prefix = node.module + '.' if isinstance(node, ast.ImportFrom) and node.module else ''
                for alias in node.names:
                    name = prefix + alias.name
                    assert not name.startswith(('PIL.ImageMath', 'PIL._imagingmath')), (path, name)
