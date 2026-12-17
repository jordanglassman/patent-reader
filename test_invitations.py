"""Synthetic HTTPS clients and isolated admission databases. No live traffic."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from patent_reader.api import create_app
from patent_reader.admission import SESSION, VISITOR
from patent_reader.invitations import DAY, IDLE, REMEMBER, Invitations
from patent_reader.cache import Cache
from patent_reader.service import Reader

ORIGIN = 'https://reader.example'
HEADERS = {'Origin': ORIGIN}


@pytest.fixture
def store(tmp_path):
    return Invitations(tmp_path/'admissions.sqlite3', ORIGIN)


@pytest.fixture
def client(store, tmp_path):
    cache = Cache(tmp_path/'cache')
    cache.editions = Mock(side_effect=AssertionError('private inventory exposed'))
    app = create_app(Reader(cache, offline=True), access=store)
    return TestClient(app, base_url=ORIGIN)


def code(store):
    return store.issue().split('#')[1]


def test_gate_and_revocation(store, client):
    secret = code(store)
    for path in ['/', '/invite', '/invite']:
        page = client.get(path)
        assert 'Private access' in page.text and 'src="/assets' not in page.text
        assert page.headers['referrer-policy'] == 'no-referrer'
        assert 'noindex' in page.headers['x-robots-tag']
        assert 'no-store' in page.headers['cache-control']
    for path in ['/v1/library', '/v1/documents/test/rev/pdf', '/assets/x.js', '/openapi.json',
                 '/v1/documents/test/rev/pdf/pages/1', '/index.html', '/v1/documents/test/rev/folio']:
        assert client.get(path).status_code == 401
    assert client.post('/v1/documents', headers=HEADERS).status_code == 401
    assert client.post('/access/redeem', content=secret).status_code == 403
    assert client.post('/access/redeem', headers={'origin':'https://other.example'},
                       content=secret).status_code == 403
    assert client.get('http://reader.example/').status_code == 403
    assert client.post('/access/redeem', headers=HEADERS, content='x'*43).status_code == 403
    response = client.post('/access/redeem', headers=HEADERS, content=secret)
    assert response.status_code == 204
    for cookie in response.headers.get_list('set-cookie'):
        assert all(attr in cookie for attr in ('HttpOnly', 'Secure', 'Path=/', 'SameSite=lax'))
    assert len(client.cookies[VISITOR]) == len(client.cookies[SESSION]) == 43
    for value in [secret, client.cookies[VISITOR], client.cookies[SESSION]]:
        assert value.encode() not in store.path.read_bytes()
    store.pause(True)
    assert client.get('/v1/library').json() == dict(privateLibrary=True, editions=[], offline=True)
    assert store.revoke(1)
    assert client.get('/v1/library').status_code == 401


def test_atomic_single_use_paused_and_expired(store, monkeypatch):
    monkeypatch.setattr('patent_reader.invitations.time.time', lambda: 100)
    secret = code(store)
    store.pause(True)
    assert store.redeem(secret) is None
    store.pause(False)
    with ThreadPoolExecutor(6) as pool:
        assert sum(bool(p) for p in pool.map(store.redeem, [secret]*6)) == 1
    expired = code(store)
    revoked = code(store)
    assert store.revoke(3) and not store.redeem(revoked)
    monkeypatch.setattr('patent_reader.invitations.time.time', lambda: 100 + DAY)
    assert not store.redeem(expired)


def test_renewal_and_forget(store, client):
    assert client.post('/access/redeem', content=code(store), headers=HEADERS).status_code == 204
    visitor, session = client.cookies[VISITOR], client.cookies[SESSION]
    client.cookies.delete(SESSION)
    assert client.get('/v1/library').is_success and client.cookies[SESSION] != session
    assert client.post('/access/forget', headers=HEADERS).status_code == 204
    assert VISITOR not in client.cookies and SESSION not in client.cookies
    assert not store.recognize(visitor, session)


def test_rolling_expiration(store, monkeypatch):
    now = 100
    monkeypatch.setattr('patent_reader.invitations.time.time', lambda: now)
    visitor, session = store.redeem(code(store))
    assert not store.recognize('', session)
    for _ in range(23):
        now += 3600
        assert store.recognize(visitor, session) == (visitor, session)
    now += 3600
    _, renewed = store.recognize(visitor, session)
    assert renewed != session
    now += IDLE
    assert store.recognize(visitor, renewed)[1] != renewed
    now += REMEMBER - 1
    assert store.recognize(visitor, '')
    now += REMEMBER
    assert not store.recognize(visitor, '')


def test_configuration_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setenv('PATENT_READER_ORIGIN', ORIGIN)
    with pytest.raises(RuntimeError):
        create_app()
    for origin in ['http://reader.example', 'https://reader.example/path', 'https://*.example']:
        with pytest.raises(ValueError):
            Invitations(tmp_path/'access.sqlite3', origin)
