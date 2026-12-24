"""Synthetic hosted operator and reader separation, without external traffic."""
import pytest
from fastapi.testclient import TestClient

from patent_reader import admin
from patent_reader.api import create_app
from patent_reader.cache import Cache
from patent_reader.invitations import DAY, Invitations
from patent_reader.service import Reader

ORIGIN = 'https://reader.example'
HEADERS = {'origin': ORIGIN}


@pytest.fixture
def site(tmp_path):
    store = Invitations(tmp_path/'access.db', ORIGIN)
    app = create_app(Reader(Cache(tmp_path/'cache'), offline=True), access=store)
    return store, TestClient(app, base_url=ORIGIN), TestClient(app, base_url=ORIGIN)


def activate(store, client):
    code = admin.issue(store).split('#')[1]
    response = client.post('/admin/activate', headers=HEADERS, content=code)
    assert response.status_code == 204
    assert all(s in response.headers['set-cookie'] for s in ('Secure', 'HttpOnly', 'SameSite=strict'))
    assert code.encode() not in store.path.read_bytes()
    assert client.cookies[admin.COOKIE].encode() not in store.path.read_bytes()
    return code


def test_reader_is_never_operator(site):
    store, operator, guest = site
    invite = store.issue().split('#')[1]
    assert guest.post('/admin/activate', headers=HEADERS, content=invite).status_code == 403
    assert guest.post('/access/redeem', headers=HEADERS, content=invite).status_code == 204
    assert guest.get('/v1/library').status_code == 200
    assert 'Create invitation' not in guest.get('/admin').text
    assert guest.get('/admin/status').status_code == 401
    assert guest.get('/admin/cache').status_code == 401
    for path in ['pause', 'resume', 'revoke/1', 'invitations', 'logout']:
        assert guest.post('/admin/'+path, headers=HEADERS).status_code == 401
    code = activate(store, operator)
    assert guest.post('/admin/activate', headers=HEADERS, content=code).status_code == 403
    assert operator.get('/v1/library').status_code == 401
    assert 'Create invitation' in operator.get('/admin').text
    assert operator.post('/admin/pause').status_code == 403
    assert operator.post('/admin/pause', headers={'origin':'https://elsewhere.example'}).status_code == 403
    assert operator.get('http://reader.example/admin/status').status_code == 403
    assert operator.get('/admin/pause').status_code == 405
    key = operator.cookies[admin.COOKIE]
    assert operator.post('/admin/logout', headers=HEADERS).status_code == 204
    operator.cookies.set(admin.COOKIE, key)
    assert operator.get('/admin/status').status_code == 401


def test_policy_activity_and_revocation(site):
    store, operator, guest = site
    activate(store, operator)
    def post(path, **data):
        return operator.post('/admin/'+path, headers=HEADERS, json=data)
    for data in (dict(hours=True), dict(hours=0), dict(hours=2161), dict(hours=1, label='x'*81),
                 dict(hours=24, admin=True)):
        assert post('invitations', **data).status_code == 422
    link = post('invitations', hours=3, label='Tablet').json()['url']
    assert link.startswith(ORIGIN+'/invite#')
    view = operator.get('/admin/status')
    assert 'no-store' in view.headers['cache-control']
    row, = view.json()['entries']
    assert set(row) == {'id','label','state','expiry'}
    assert row['label']=='Tablet' and row['state']=='Pending'
    assert abs(row['expiry']-view.json()['now']-10800) <= 1
    def redeem():
        return guest.post('/access/redeem', headers=HEADERS, content=link.split('#')[1])
    assert post('pause').status_code == 204
    assert redeem().status_code == 403
    assert post('resume').status_code == 204
    assert redeem().status_code == 204
    post('pause')
    assert guest.get('/v1/library').status_code == 200
    data = operator.get('/admin/status').json()
    assert data['activeDay']==1 and data['entries'][0]['state']=='Admitted'
    assert data['free']>0 and data['cacheBytes']>0 and data['editions']==0
    assert post('revoke/1').status_code == 204
    assert guest.get('/v1/library').status_code == 401


def test_expiry(site, monkeypatch):
    store, operator, guest = site
    monkeypatch.setattr(admin.time, 'time', lambda: 100)
    code = admin.issue(store).split('#')[1]
    activate(store, operator)
    monkeypatch.setattr(admin.time, 'time', lambda: 100+DAY)
    assert guest.post('/admin/activate', headers=HEADERS, content=code).status_code == 403
    monkeypatch.setattr(admin.time, 'time', lambda: 100+admin.LIFETIME)
    assert operator.get('/admin/status').status_code == 401


def test_cache_statistics_are_aggregate_only(site, tmp_path):
    store, operator, guest = site
    cache = Cache(tmp_path/'cache')
    cache.publish(dict(edition='synthetic-private', number='secret-number'))
    cache.record_open('synthetic-private', True)
    assert guest.get('/admin/cache').status_code == 401
    activate(store, operator)
    result = operator.get('/admin/cache')
    assert 'no-store' in result.headers['cache-control']
    assert result.json()['recent'] == result.json()['hits'] == 1
    assert 'synthetic-private' not in result.text and 'secret-number' not in result.text


def test_cleanup_requires_operator_origin_and_fresh_preview(site, tmp_path):
    store, operator, guest = site
    cache = Cache(tmp_path/'cache')
    url = '/admin/cache/cleanup'
    op = dict(action='unreferenced')
    assert guest.post(url, headers=HEADERS, json=op).status_code == 401
    activate(store, operator)
    assert operator.post(url, json=op).status_code == 403
    def post(**params):
        return operator.post(url, headers=HEADERS, json=params)
    assert post(action='editions', editions=['../invalid']).status_code == 422
    assert post(action='editions', editions=['US1234567B2']).status_code == 404
    ref = cache.put(b'temporary')
    with cache.guard():
        assert post(**op).status_code == 423
    preview = post(**op).json()
    assert preview['bytes'] == 9 and cache.read(ref) == b'temporary'
    cache.publish(dict(edition='US1234567B2', number='US1234567', text=dict(sha256=ref)))
    assert post(**op, confirmation=preview['confirmation']).status_code == 409
    assert cache.read(ref) == b'temporary'
    op = dict(action='editions', editions=['US1234567B2'])
    preview = post(**op).json()
    assert post(**op, confirmation=preview['confirmation']).json()['bytes'] == 9
    assert cache.find('US1234567B2') is None and cache.read(ref) is None


def test_operator_policy_controls(site, tmp_path):
    store, operator, guest = site
    url = '/admin/cache/policy'
    policy = dict(enabled=True, limit=4, target=3, reserve=0, days=10)
    assert guest.post(url, headers=HEADERS, json=policy).status_code == 401
    activate(store, operator)
    assert operator.post(url, json=policy).status_code == 403
    for bad in [dict(target=4), dict(days=0), dict(reserve=-1), dict(enabled='yes')]:
        assert operator.post(url, headers=HEADERS, json=policy | bad).status_code == 422
    cache = Cache(tmp_path/'cache')
    key = cache.put(b'preview')
    preview = operator.post('/admin/cache/preview', headers=HEADERS, json=policy)
    assert preview.json()['bytes'] == 7 and cache.read(key) == b'preview'
    assert not operator.get('/admin/cache').json()['policy']['enabled']
    assert operator.post(url, headers=HEADERS, json=policy).status_code == 204
    assert operator.get('/admin/cache').json()['policy'] == policy | dict(idle_days=0)


def test_reprocessing_requires_operator_and_origin(site):
    store, operator, guest = site
    path = '/admin/cache/updates'
    assert guest.get(path).status_code == 401
    assert guest.post(path, headers=HEADERS).status_code == 401
    activate(store, operator)
    assert operator.post(path).status_code == 403
    assert operator.post(path, headers=HEADERS).status_code == 202
    assert operator.get(path).json() == {'state':'queued'}


def test_admission_selector(site):
    store, operator, guest = site
    path = '/admin/admission'
    change = dict(level=3, delay=10, revision=0)
    assert guest.post(path, headers=HEADERS, json=change).status_code == 401
    activate(store, operator)

    def status():
        return operator.get('/admin/status').json()['admission']

    def apply(**updates):
        return operator.post(path, headers=HEADERS, json=change | updates).status_code

    assert status() == dict(level=6, resume=6, delay=5, revision=0)
    assert operator.post(path, json=change).status_code == 403
    for invalid in [dict(level=i) for i in (True, '2', 4, 5, 8, -1)] + [
            dict(delay=0), dict(delay=301), dict(delay=1.5), dict(admin=True)]:
        assert apply(**invalid) == 422
    assert apply() == 204
    assert apply(level=0) == 409
    assert status() == dict(level=3, resume=3, delay=10, revision=1)
    assert apply(level=7, revision=1) == 204
    assert status()['resume'] == 3 and status()['level'] == 7
    store.pause(False)
    assert status()['level'] == 3
    assert Invitations(store.path, ORIGIN).entrance()['delay'] == 10


def test_reset_is_atomic_and_includes_other_pages(site):
    store, operator, guest = site
    activate(store, operator)
    assert store.configure(0, 5, 0)
    guest.get('/')
    for _ in range(51):
        link = store.issue()
    first = operator.get('/admin/status').json()
    assert len(first['entries']) == 50 and first['pages'] == 2
    assert (first['pending'], first['admitted'], first['activeDay']) == (51, 1, 1)
    assert len(operator.get('/admin/status/Pending/2').json()['entries']) == 1
    browser, = operator.get('/admin/status/Admitted/1').json()['entries']
    assert 'activity' not in browser and browser['expiry'] % DAY == 0
    path = '/admin/reset-access'
    payload = dict(version=first['version'], revision=first['admission']['revision'], confirm=True)
    assert guest.post(path, headers=HEADERS, json=payload).status_code == 401
    assert operator.post(path, json=payload).status_code == 403
    assert operator.post(path, headers=HEADERS, json=dict(payload, confirm=False)).status_code == 422
    store.issue()
    assert operator.post(path, headers=HEADERS, json=payload).status_code == 409
    payload['version'] = operator.get('/admin/status').json()['version']
    store.pause(True)
    assert operator.post(path, headers=HEADERS, json=payload).status_code == 409
    assert guest.get('/v1/library').is_success
    payload['revision'] = store.entrance()['revision']
    assert operator.post(path, headers=HEADERS, json=payload).status_code == 204
    assert guest.get('/v1/library').status_code == 401
    assert store.entrance()['level'] == 6 and not store.redeem(link.split('#')[1])
    assert operator.get('/admin/status').json()['entries'] == []
    assert operator.post(path, headers=HEADERS, json=payload).status_code == 409


def test_separate_admin_and_activation_budgets(site):
    from patent_reader.traffic import Window
    store, operator, guest = site
    store.traffic.activation = Window(60, 1)
    store.traffic.requests = Window(60, 1)
    guest.get('/')
    assert guest.get('/').status_code == 429
    activate(store, operator)
    assert guest.post('/admin/activate', headers=HEADERS, content='x'*43).status_code == 429
    assert operator.get('/admin/status').is_success


def test_pilot_store_is_separate_and_restricts_operator_changes(tmp_path, monkeypatch):
    previous = Invitations(tmp_path/'old', ORIGIN)
    previous.configure(0, 5, 0)
    pair = previous.admit(0, 1)
    old_operator = admin.issue(previous).split('#')[1]
    before = previous.path.read_bytes()
    monkeypatch.setenv('PATENT_READER_ACCESS_DB', str(previous.path))
    monkeypatch.setenv('PATENT_READER_ORIGIN', ORIGIN)
    monkeypatch.setenv('PATENT_READER_PILOT', 'yes')
    with pytest.raises(RuntimeError, match='Invalid pilot'):
        Invitations.configured()
    monkeypatch.setenv('PATENT_READER_PILOT', '1')
    with pytest.raises(RuntimeError, match='pilot mode'):
        Invitations.configured()
    assert previous.path.read_bytes() == before

    monkeypatch.setenv('PATENT_READER_ACCESS_DB', str(tmp_path/'pilot'))
    store = Invitations.configured()
    assert pair and not store.recognize(*pair)
    app = create_app(Reader(Cache(tmp_path/'cache'), offline=True), access=store)
    client = TestClient(app, base_url=ORIGIN)
    assert client.post('/admin/activate', headers=HEADERS, content=old_operator).status_code == 403
    activate(store, client)
    assert client.get('/admin/status').json()['pilot'] is True
    for level in (0, 1, 2, 3):
        assert not store.configure(level, 5, 0)
        assert client.post('/admin/admission', headers=HEADERS,
                           json=dict(level=level, delay=5, revision=0)).status_code == 403
    assert store.configure(7, 5, 0)
    reopened = Invitations.configured()
    assert reopened.entrance()['level'] == 7
    reopened.pause(False)
    assert reopened.entrance()['level'] == 6
    assert reopened.redeem(reopened.issue().split('#')[1])
    for origin in (ORIGIN, 'https://other.example'):
        with pytest.raises(RuntimeError, match='pilot mode'):
            Invitations(store.path, origin, pilot=origin != ORIGIN)


def test_full_selector_keeps_pilot_paused_until_authorized_change(tmp_path, monkeypatch):
    for key, value in [('PILOT', '1'), ('ACCESS_DB', str(tmp_path/'pilot')), ('ORIGIN', ORIGIN)]:
        monkeypatch.setenv('PATENT_READER_'+key, value)
    monkeypatch.delenv('PATENT_READER_ADMIN_LEVELS', raising=False)
    store = Invitations.configured()
    pair = store.redeem(store.issue().split('#')[1])
    store.pause(True)
    monkeypatch.setenv('PATENT_READER_ADMIN_LEVELS', 'yes')
    with pytest.raises(RuntimeError, match='admin levels'):
        Invitations.configured()
    monkeypatch.setenv('PATENT_READER_ADMIN_LEVELS', '1')
    store = Invitations.configured()
    app = create_app(Reader(Cache(tmp_path/'cache'), offline=True), access=store)
    operator = TestClient(app, base_url=ORIGIN)
    guest = TestClient(app, base_url=ORIGIN)
    activate(store, operator)
    info = operator.get('/admin/status').json()
    assert info['pilot'] and info['publicLevels'] and info['paused']
    assert info['admission']['resume'] == 6 and store.recognize(*pair)
    assert guest.get('/v1/library').status_code == 401
    assert not store.admit(0, info['admission']['revision'])
    body = dict(level=0, delay=5, revision=info['admission']['revision'])
    def change(client, data, headers=HEADERS):
        return client.post('/admin/admission', headers=headers, json=data).status_code
    assert change(guest, body) in (401, 403)
    assert change(operator, body, {'origin': 'https://other.example'}) == 403
    assert change(operator, dict(body, level=4)) == 422
    assert change(operator, dict(body, revision=0)) == 409
    assert store.entrance()['level'] == 7
    for level in (0, 7, 1, 2, 3, 6, 7):
        revision = store.entrance()['revision']
        assert change(operator, dict(body, level=level, revision=revision)) == 204
        assert change(operator, dict(body, level=0, revision=revision)) == 409
        reopened = Invitations.configured()
        assert reopened.entrance()['level'] == level
        if level == 0:
            assert guest.get('/').status_code == 200
            assert guest.get('/v1/library').json()['unrestricted']
            assert guest.get('/admin/status').status_code == 401
            assert change(guest, dict(body, revision=revision+1)) in (401, 403)
            with pytest.raises(RuntimeError, match='invitation-only'):
                Invitations(store.path, ORIGIN, pilot=True)
        if level == 7:
            assert not reopened.admit(0, revision+1)
            assert guest.get('/v1/library').status_code == 200
    assert store.recognize(*pair)
    assert TestClient(app, base_url=ORIGIN).get('/v1/library').status_code == 401
