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
    assert client.get('/v1/library').json() == dict(privateLibrary=True, unrestricted=False, editions=[], offline=True)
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


def test_public_modes_and_stale_forms(store, client):
    invite = code(store)
    def post(**body):
        return client.post('/access/enter', headers=HEADERS, json=body)

    assert post(level=1, revision=0).status_code == 403
    assert store.configure(1, 5, 0)
    assert not store.redeem(invite)
    assert client.get('/v1/library').status_code == 401
    assert client.post('/access/enter', json=dict(level=1, revision=1)).status_code == 403
    assert post(level=True, revision=1).status_code == 422
    assert post(level=0, revision=1).status_code == 422
    assert post(level=1, revision=0).status_code == 403
    assert post(level=1, revision=1).status_code == 204
    store.pause(True)
    assert client.get('/v1/library').is_success
    client.cookies.clear()
    assert post(level=1, revision=1).status_code == 403
    assert store.configure(0, 5, 2)
    assert client.get('/admin/status').status_code == 401
    client.get('/')
    assert VISITOR in client.cookies and client.get('/v1/library').is_success
    assert client.get('/admin/status').status_code == 401
    assert client.get('/v1/library').json()['unrestricted'] is True
    assert store.configure(6, 5, 3)
    assert client.get('/v1/library').json()['unrestricted'] is False
    assert store.redeem(invite)


def test_code_delay_single_use_and_expiry(store, client, monkeypatch):
    now = 1000
    monkeypatch.setattr('patent_reader.invitations.time.time', lambda: now)
    assert store.configure(3, 10, 0)
    info = store.entrance()
    key, answer = info['key'], info['code']
    assert key.encode() not in store.path.read_bytes() and answer.encode() not in store.path.read_bytes()
    payload = dict(level=3, revision=1, key=key, answer=' ' + answer.upper() + ' ')
    assert client.post('/access/enter', headers=HEADERS, json=payload).status_code == 403
    now += 10
    assert not store.admit(3, 1, key, 'wrong')
    assert not store.admit(2, 1, key, answer)
    with ThreadPoolExecutor(5) as pool:
        assert sum(bool(x) for x in pool.map(lambda _: store.admit(**payload), range(5))) == 1
    assert client.post('/access/enter', headers=HEADERS, json=payload).status_code == 403
    assert store.configure(2, 10, 1)
    old = store.entrance()
    now += 600
    assert not store.admit(2, 2, old['key'], old['code'])
    old = store.entrance()
    store.pause(True)
    store.pause(False)
    assert not store.admit(2, 4, old['key'], old['code'])
    current = store.entrance()
    assert store.admit(2, 4, current['key'], current['code'])


def test_upgrade_remains_paused(tmp_path):
    import sqlite3
    from contextlib import closing
    path = tmp_path / 'legacy.db'
    with closing(sqlite3.connect(path)) as db:
        db.executescript('CREATE TABLE policy(id INTEGER PRIMARY KEY, paused INTEGER NOT NULL);'
                         'INSERT INTO policy VALUES(1,1);')
    upgraded = Invitations(path, ORIGIN)
    assert upgraded.entrance()['level'] == 7
    upgraded.pause(False)
    assert upgraded.entrance()['level'] == 6


def test_purge_on_poll_and_restart(store, monkeypatch):
    now = 100
    monkeypatch.setattr('patent_reader.invitations.time.time', lambda: now)
    store.issue('expired', 1)
    link = store.issue('pending', 2)
    browser = store.redeem(code(store))
    assert store.configure(2, 5, 0)
    store.entrance()
    now += 3600
    store.prune()
    with store.connection() as db:
        assert db.execute('SELECT count(*) FROM challenges').fetchone() == (0,)
        assert db.execute('SELECT count(*) FROM admissions').fetchone() == (2,)
    assert store.recognize(*browser)
    assert store.configure(6, 5, 1)
    assert store.redeem(link.split('#')[1])
    now += REMEMBER
    restarted = Invitations(store.path, ORIGIN)
    with restarted.connection() as db:
        assert db.execute('SELECT count(*) FROM admissions').fetchone() == (0,)


def test_entry_and_request_limits_do_not_block_forget(store, client, monkeypatch):
    from patent_reader import traffic
    now = 0
    monkeypatch.setattr(traffic, 'monotonic', lambda: now)
    store.traffic.entry = traffic.Window(60, 1)
    assert store.configure(0, 5, 0)
    client.get('/')
    other = TestClient(client.app, base_url=ORIGIN)
    assert other.get('/').status_code == 429
    store.traffic.requests = traffic.Window(60, 5, 1)
    assert client.get('/v1/library').is_success
    limited = client.get('/v1/library')
    assert limited.status_code == 429 and limited.headers['retry-after'] == '60'
    assert client.post('/access/forget', headers=HEADERS).status_code == 204
    now += 60
    assert other.get('/').is_success and VISITOR in other.cookies


def test_rolling_budget_is_atomic(monkeypatch):
    from patent_reader import traffic
    now = 1
    monkeypatch.setattr(traffic, 'monotonic', lambda: now)
    limit = traffic.Window(60, 5, 3)

    def attempt(owner):
        try:
            limit.take(owner)
            return True
        except traffic.Limited:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, ['a'] * 20)) == 3
        assert sum(pool.map(attempt, ['b'] * 20)) == 2
    assert not attempt('c')
    now += 60
    limit.expire()
    assert not limit.events and not limit.counts and attempt('c')


def test_pair_reservations_compete_for_last_three_slots():
    from patent_reader.traffic import Window, Limited

    limit = Window(60, 3, 3)

    def reserve(owner):
        try:
            limit.take(owner, 2)
            return True
        except Limited:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(reserve, map(str, range(20)))) == 1
    assert len(limit.events) == 2
    limit.take('last')
    assert len(limit.events) == 3


def test_retry_after_covers_both_slots_and_both_windows(monkeypatch):
    from patent_reader import traffic

    limit = traffic.Window(60, 4, 2)
    monkeypatch.setattr(traffic, 'monotonic', lambda: now)
    for now, owner in enumerate(('b', 'a', 'b', 'a')):
        limit.take(owner)
    for now, owner, delay in [(4, 'a', 59), (4, 'c', 57), (62, 'a', 1)]:
        with pytest.raises(traffic.Limited) as denied:
            limit.take(owner, 2)
        assert denied.value.seconds == delay
    now = 63
    limit.take('a', 2)
    assert limit.counts == {'a': 2}


def test_hosted_catalog_requires_explicit_configuration_and_admission(store, tmp_path, monkeypatch):
    import sqlite3
    reader = Reader(Cache(tmp_path/'cache'), offline=True)
    path = tmp_path/'runs'/'filings.db'
    path.parent.mkdir()
    with sqlite3.connect(path) as db:
        db.executescript("""
            PRAGMA user_version=1;
            CREATE TABLE filings(serial,edition,day,source);
            INSERT INTO filings VALUES ('09123456','US12345678B2','2026-01-20','synthetic');
        """)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('PATENT_READER_FILING_INDEX', raising=False)
    limited = TestClient(create_app(reader, access=store), base_url=ORIGIN, headers=HEADERS)
    assert limited.post('/access/redeem', content=code(store)).status_code == 204
    assert 'filingIndex' not in limited.get('/v1/library').json()
    assert limited.post('/v1/filings', json={'serial': '09/123,456'}).status_code in (404, 405)
    monkeypatch.setenv('PATENT_READER_FILING_INDEX', 'runs/filings.db')
    with pytest.raises(ValueError):
        create_app(reader, access=store)
    monkeypatch.setenv('PATENT_READER_FILING_INDEX', str(path))
    client = TestClient(create_app(reader, access=store), base_url=ORIGIN, headers=HEADERS)
    body = {'serial': '09/123,456'}
    assert client.post('/v1/filings', json=body).status_code == 401
    assert client.post('/access/redeem', content=code(store)).status_code == 204
    assert client.get('/v1/library').json()['filingIndex']
    assert client.post('/v1/filings', json=body).json()[0]['edition'] == 'US12345678B2'
    assert client.post('/v1/private/filings', json=body).status_code == 410
    path.rename(tmp_path/'offline.db')
    assert client.post('/v1/filings', json=body).status_code == 503
