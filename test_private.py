"""Private session isolation, using synthetic documents and no external requests."""
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from patent_reader import api, figures, private, representative
from patent_reader.invitations import Invitations
from test_api import reader

ROOT = '/v1/private'
OPEN = ROOT + '/documents'
BODY = dict(identifier='1234567')
ORIGIN = 'https://reader.example'


def start(client):
    response = client.post(ROOT)
    assert response.status_code == 200 and 'no-store' in response.headers['cache-control']
    return {'X-Reader-Session': response.json()['token']}


def snapshot(path):
    return {p.relative_to(path): p.read_bytes() for p in path.rglob('*') if p.is_file()}


def test_private_routes_do_not_touch_shared_storage(reader, tmp_path, monkeypatch):
    client = TestClient(api.create_app(reader), base_url='http://localhost')
    before = snapshot(tmp_path)
    headers = start(client)
    assert client.post(OPEN, json=BODY).status_code == 410
    assert client.post('/v1/documents', json=BODY, headers=headers).status_code == 400
    doc = client.post(OPEN, json=BODY, headers=headers).json()
    assert doc['complete']
    assert headers['X-Reader-Session'] not in str(doc)
    monkeypatch.setattr(figures, 'detect', Mock(return_value=[]))
    monkeypatch.setattr(representative, 'locate', Mock(return_value=None))
    monkeypatch.setattr(api, 'scan_map', lambda cache, rec: cache.read(rec['text']['sha256']))
    monkeypatch.setattr(api, 'render_page', lambda data, page: b'image')
    other = start(client)
    base = doc['pdf']['href'].removesuffix('pdf')
    for asset in ['text','pdf','sheet-2','figures/2','representative','folio','pdf/pages/1']:
        url = base + asset
        assert url.startswith(OPEN + '/')
        assert client.get(url, headers=headers).status_code == 200
        assert client.get(url, headers=other).status_code == 404
        assert client.get(url).status_code == 410
    assert client.post(OPEN, headers=headers, json=dict(identifier='2001/0000000')).status_code == 200
    assert client.get(base+'pdf', headers=headers).status_code == 404
    assert client.post(ROOT+'/end', headers=headers).status_code == 204
    assert client.post(OPEN, json=BODY, headers=headers).status_code == 410
    assert snapshot(tmp_path) == before
    assert client.get(base.replace(ROOT, '/v1')+'pdf').status_code == 404


def test_offline_private_is_read_only_and_expires(reader, tmp_path, monkeypatch):
    saved = reader.open('1234567')
    reader.offline = True
    reader.fetch = Mock(side_effect=AssertionError)
    before = snapshot(tmp_path)
    client = TestClient(api.create_app(reader), base_url='http://localhost')
    now = private.monotonic()
    headers = start(client)
    doc = client.post(OPEN, headers=headers, json=BODY).json()
    assert doc['revision'] == saved['revision']
    assert client.post(OPEN, headers=headers, json=dict(identifier='US1A')).status_code == 404
    monkeypatch.setattr(private, 'monotonic', lambda: now + private.IDLE + 10)
    assert client.get(doc['pdf']['href'], headers=headers).status_code == 410
    reader.fetch.assert_not_called()
    assert snapshot(tmp_path) == before


def test_private_admission_binding(reader, tmp_path):
    access = Invitations(tmp_path/'access.db', ORIGIN)
    app = api.create_app(reader, access=access)
    a,b = [TestClient(app, base_url=ORIGIN,headers={'origin':ORIGIN}) for _ in range(2)]
    for client in [a,b]:
        assert client.post(ROOT).status_code == 401
        assert client.post('/access/redeem',content=access.issue().split('#')[1]).status_code == 204
    h = start(a)
    assert b.post(OPEN, headers=h, json=BODY).status_code == 410
    doc = a.post(OPEN, headers=h, json=BODY).json()
    assert b.get(doc['text']['href'], headers=h).status_code == 410
    assert a.post('/access/forget').status_code == 204
    assert a.get(doc['text']['href'],headers=h).status_code == 401


def test_private_temporary_pdf_removed_on_error(monkeypatch,tmp_path):
    monkeypatch.setattr(private, 'TemporaryDirectory', lambda: __import__('tempfile').TemporaryDirectory(dir=tmp_path))
    cache = private.MemoryCache()
    key = cache.put(b'synthetic')
    with pytest.raises(ValueError):
        with cache.pdf_path(key) as path:
            assert path.read_bytes() == b'synthetic'
            raise ValueError
    assert not list(tmp_path.iterdir())
    monkeypatch.setattr(private, 'MAX_BYTES', 1)
    with pytest.raises(private.Capacity):
        cache.put(b'different')


def test_private_real_snapshot(tmp_path, monkeypatch):
    import tempfile
    from test_api import ROOT as source, EVIDENCE
    from patent_reader.replay import Snapshot
    from patent_reader.cache import Cache
    from patent_reader.service import Reader

    if not source.exists():
        pytest.skip('requires local M1 snapshot')
    scratch = tmp_path / 'scratch'
    scratch.mkdir()
    monkeypatch.setattr(tempfile, 'tempdir', str(scratch))
    regular = Reader(Cache(tmp_path / 'cache'), Snapshot(source, EVIDENCE))
    client = TestClient(api.create_app(regular), base_url='http://localhost')
    before = snapshot(tmp_path)
    headers = start(client)
    doc = client.post(OPEN, headers=headers, json={'identifier': 'US20040000001A1'}).json()
    assert doc['complete'] and len(doc['drawings']['sheets']) == 4
    page = client.get(doc['pdf']['href'] + '/pages/1', headers=headers)
    assert page.content.startswith(b'\x89PNG')
    assert client.post(ROOT + '/end', headers=headers).status_code == 204
    assert snapshot(tmp_path) == before
    assert not list(scratch.iterdir())
