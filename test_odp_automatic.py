"""Offline hosted policy checks with synthetic credentials and publications."""
import sqlite3
import time

from fastapi.testclient import TestClient
import httpx
import pytest

from patent_reader import odp_controls as oc
from patent_reader.api import create_hosted_app
from patent_reader.invitations import Invitations
from patent_reader.odp_local import MAX_REQUESTS, Unavailable
from test_admin import activate, HEADERS, ORIGIN
from patent_reader.odp_reader import PilotReader
from test_odp_local import ED, KEY, transport


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr('patent_reader.odp_local.time.sleep', lambda _: None)
    path = tmp_path/'odp-limits.sqlite3'
    budget = oc.Budget(path)
    budget.read(charge=True)
    budget.policy(initialize=True)
    return path


def start(path, handler=transport, key=KEY):
    return oc.Controls(path, key, automatic=True, transport=httpx.MockTransport(handler))


def test_persistent_stop_restart_and_budgets(ledger, monkeypatch):
    now = time.time()
    monkeypatch.setattr(time, 'time', lambda: now)
    c = start(ledger)
    assert c.snapshot()['enabled'] and c.snapshot()['sessionLimit'] is None
    c._provider.calls = MAX_REQUESTS
    assert c.resolve(ED).document.edition == ED
    assert start(ledger).snapshot()['limits']['daily'] == 5
    c.change('disable', 0)
    stopped = start(ledger)
    with pytest.raises(sqlite3.Error):
        oc.Budget(ledger, existing=True).policy(initialize=True)
    with pytest.raises(oc.Denied):
        stopped.resolve(ED)
    with pytest.raises(ValueError):
        stopped.change('enable', c.generation())
    stopped.change('enable', stopped.generation())
    now += 7200
    assert stopped.authorized(stopped.generation())
    assert start(ledger).snapshot()['enabled']
    stopped.change('limits', stopped.generation(), (1, 6))
    with pytest.raises(oc.Denied):
        stopped.resolve(ED)
    assert stopped.snapshot()['limits']['hourly'] == 1
    now += 86400
    assert start(ledger).snapshot()['limits']['daily'] == 0


@pytest.mark.parametrize('code', [429, 503, 0])
def test_cooldown_restart_and_recovery(ledger, monkeypatch, code):
    now = time.time()
    monkeypatch.setattr(time, 'time', lambda: now)

    def fail(request):
        if not code:
            raise httpx.ConnectTimeout('synthetic')
        return httpx.Response(code, headers={'Retry-After': '601'})

    c = start(ledger, fail)
    with pytest.raises(Unavailable):
        c.resolve(ED)
    retry = c.snapshot()['retryAt']
    assert retry >= now + (601 if code else 60)
    restarted = start(ledger)
    with pytest.raises(oc.Denied):
        restarted.resolve(ED)
    assert restarted.snapshot()['limits']['daily'] == 2
    now = retry
    assert restarted.resolve(ED).document.edition == ED
    assert oc.Budget(ledger).policy() == (1, 0, 0)


@pytest.mark.parametrize('code', [401, 403])
def test_auth_denial_stays_off(ledger, code):
    c = start(ledger, lambda request: httpx.Response(code))
    with pytest.raises(Unavailable):
        c.resolve(ED)
    assert not start(ledger).snapshot()['enabled']
    assert c.snapshot()['counts']['authFailures'] == 1


def test_missing_credential_and_policy_fail_closed(ledger, tmp_path):
    c = start(ledger, key=None)
    assert not c.authorized(c.generation())
    c.change('disable')
    assert not start(ledger).snapshot()['enabled']
    missing = tmp_path/'missing'
    assert not start(missing).snapshot()['enabled'] and not missing.exists()
    oc.Budget(missing)
    assert not start(missing).snapshot()['enabled']
    with sqlite3.connect(ledger) as db:
        db.execute('DROP TABLE odp_policy')
    assert not start(ledger).snapshot()['enabled']


def test_factory_operator_and_private_isolation(ledger, monkeypatch, tmp_path):
    for name, value in dict(PILOT='1', ORIGIN=ORIGIN, CACHE=str(tmp_path/'cache'),
                            ACCESS_DB=str(tmp_path/'pilot.db'), ODP_PERSISTENT='1', OFFLINE='0').items():
        monkeypatch.setenv('PATENT_READER_'+name, value)
    monkeypatch.setattr(oc, 'service_key', lambda directory: KEY if directory == '/run/patent-reader-odp' else None)
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', lambda self, request: transport(request))
    def fail_google(*args):
        raise OSError('Synthetic Google outage')

    original = PilotReader.__init__

    def configure(reader, *args):
        original(reader, *args)
        reader.fetch = fail_google

    monkeypatch.setattr(PilotReader, '__init__', configure)
    reader = create_hosted_app()
    op = TestClient(reader, base_url=ORIGIN, headers=HEADERS)
    store = Invitations(tmp_path/'pilot.db', ORIGIN, pilot=True)
    activate(store, op)
    status = op.get('/admin/status').json()['odp']
    assert status['automatic'] and status['enabled'] and status['loaded']
    browser = TestClient(reader, base_url=ORIGIN, headers=HEADERS)
    store.pause(False)
    assert browser.post('/access/redeem', content=store.issue().split('#')[1]).status_code == 204
    store.pause(True)
    token = browser.post('/v1/private').json()['token']
    assert browser.post('/v1/private/documents', json=dict(identifier=ED),
                        headers={'x-reader-session': token}).status_code == 502
    assert op.get('/admin/status').json()['odp']['counts'] == {}
    response = browser.post('/v1/documents', json=dict(identifier=ED))
    assert response.json()['text']['version'].endswith(':google-fallback')
    assert KEY not in response.text and KEY not in op.get('/admin/status').text
    assert op.post('/admin/odp', json=dict(action='disable', revision=0)).status_code == 204
    assert not start(ledger).snapshot()['enabled']
    revision = op.get('/admin/status').json()['odp']['revision']
    assert op.post('/admin/odp', json=dict(action='enable', revision=revision)).status_code == 409
    assert op.post('/admin/odp', json=dict(action='enable', revision=revision, automatic=True)).status_code == 204
    assert start(ledger).snapshot()['enabled']
