"""Hosted fallback integration with synthetic publications and zero live traffic."""
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from patent_reader import admin, sources
from patent_reader.api import create_app, create_hosted_app
from patent_reader.cache import Cache
from patent_reader.invitations import Invitations
from patent_reader.odp_controls import Controls, service_key
from patent_reader.odp_reader import PilotReader
from test_admin import activate, ORIGIN, HEADERS
from test_api import synthetic
from test_odp_local import ED, KEY, transport


@pytest.fixture(params=[False, True], ids=['us-only', 'combined'])
def pilot(tmp_path, monkeypatch, request):
    monkeypatch.setattr('patent_reader.odp_local.time.sleep', lambda _: None)
    monkeypatch.setattr(sources, 'verify_pdf', lambda data, key, publication_date=None: data.decode())
    monkeypatch.setattr(sources, 'sheets', lambda *a, **kw: ([dict(data=b'x',page=2,printed=[1,1])], '', False))
    store = Invitations(tmp_path/'pilot.db', ORIGIN, pilot=True)
    controls = Controls(tmp_path/'budget.db', KEY, transport=httpx.MockTransport(transport))
    reader = PilotReader(Cache(tmp_path/'cache'), controls)
    reader.fetch = Mock(side_effect=OSError)
    app = create_app(reader, access=store, hosted_international=request.param)
    operator, browser = (TestClient(app, base_url=ORIGIN, headers=HEADERS) for _ in range(2))
    activate(store, operator)
    store.pause(False)
    assert browser.post('/access/redeem', content=store.issue().split('#')[1]).status_code == 204
    store.pause(True)
    return reader, operator, browser, store


def test_hosted_controls_and_fallback(pilot):
    reader, operator, browser, store = pilot
    payload = dict(identifier=ED, mode='open')
    enable = dict(action='enable', revision=0)
    assert browser.post('/admin/odp', json=enable).status_code == 401
    assert operator.post('/admin/odp', json=enable, headers={'origin': 'https://other.example'}).status_code == 403
    assert operator.post('/admin/odp', json=dict(enable, key=KEY)).status_code == 422
    assert browser.post('/v1/documents', json=payload).status_code == 502
    assert reader.provider.snapshot()['counts'] == {}
    assert operator.post('/admin/odp', json=enable).status_code == 204
    assert operator.post('/admin/odp', json=enable).status_code == 409
    private = browser.post('/v1/private').json()['token']
    assert browser.post('/v1/private/documents', json=payload,
                        headers={'x-reader-session': private}).status_code == 502
    assert reader.provider.snapshot()['counts'] == {}
    before = len(store.traffic.fetches.events)
    result = browser.post('/v1/documents', json=payload)
    assert result.status_code == 200
    doc = result.json()
    assert doc['text']['version'].endswith(':google-fallback')
    assert 'xml' not in doc and 'html' not in doc and KEY not in result.text
    assert browser.get(doc['text']['href']).json()['edition'] == ED
    assert len(store.traffic.fetches.events) - before == 6
    status = operator.get('/admin/status')
    assert KEY not in status.text and ED not in status.text
    assert status.json()['odp']['counts']['published'] == 1
    assert status.json()['odp']['limits']['hourly'] == 4
    assert status.json()['paused']
    assert operator.post('/admin/odp', json=dict(action='disable', revision=0)).status_code == 204
    reader.fetch = Mock(side_effect=AssertionError)
    cached = browser.post('/v1/documents', json=payload).json()
    assert cached == dict(doc, errors={})
    assert cached['status']['pdf'] == 'missing'
    assert not reader.provider.snapshot()['enabled']
    assert operator.post('/admin/odp', json=enable).status_code == 409


def test_google_success_and_rate_limit(pilot):
    reader, operator, browser, store = pilot
    assert operator.post('/admin/odp', json=dict(action='enable', revision=0)).status_code == 204
    reader.fetch = synthetic
    assert browser.post('/v1/documents', json=dict(identifier=ED)).json()['html']
    assert reader.provider.snapshot()['counts'] == {}
    store.traffic.fetches.per_browser = 4
    reader.fetch = Mock(side_effect=OSError)
    assert browser.post('/v1/documents', json=dict(identifier='US1234568B2')).status_code == 429
    assert reader.provider.snapshot()['limits']['hourly'] == 0


def test_credential_and_factory(tmp_path, monkeypatch):
    monkeypatch.setenv('CREDENTIALS_DIRECTORY', str(tmp_path))
    monkeypatch.setenv('PATENT_READER_PILOT', '1')
    monkeypatch.setenv('PATENT_READER_ORIGIN', ORIGIN)
    monkeypatch.setenv('PATENT_READER_CACHE', str(tmp_path/'cache'))
    monkeypatch.setenv('PATENT_READER_ACCESS_DB', str(tmp_path/'pilot.db'))
    monkeypatch.delenv('PATENT_READER_OFFLINE', raising=False)
    path = tmp_path/'odp-key'
    assert service_key() is None
    path.write_text(KEY)
    path.chmod(0o644)
    assert service_key() is None
    path.chmod(0o400)
    assert service_key() == KEY
    app = create_hosted_app()
    client = TestClient(app, base_url=ORIGIN)
    activate(Invitations(tmp_path/'pilot.db', ORIGIN, pilot=True), client)
    status = client.get('/admin/status').json()['odp']
    assert status['loaded'] and not status['enabled']
    path.rename(tmp_path/'other')
    path.symlink_to(tmp_path/'other')
    assert service_key() is None


def test_systemd_credential_acl(tmp_path, monkeypatch):
    """Synthetic Linux xattrs matching the systemd 255 isolated boot."""
    import os
    import sys
    import struct
    from types import SimpleNamespace
    from patent_reader.odp_controls import _systemd_acl

    info = SimpleNamespace(st_uid=0, st_mode=0o100440)
    monkeypatch.setattr(sys, 'platform', 'linux')
    monkeypatch.setattr(os, 'geteuid', lambda: 996)
    monkeypatch.setattr(os, 'fstatvfs', lambda fd: SimpleNamespace(f_flag=os.ST_RDONLY))
    def acl(uid=996, group=0):
        return struct.pack('<I', 2) + b''.join(struct.pack('<HHI', tag, perm, who)
            for tag, perm, who in [(1, 4, 0xffffffff), (2, 4, uid), (4, group, 0xffffffff),
                                   (16, 4, 0xffffffff), (32, 0, 0xffffffff)])
    for invalid in (b'', acl(999), acl(group=4), acl()[:-1], acl()+b'extra'):
        monkeypatch.setattr(os, 'getxattr', lambda fd, name: invalid, raising=False)
        assert not _systemd_acl(17, info)
    monkeypatch.setattr(os, 'getxattr', lambda fd, name: acl(), raising=False)
    assert _systemd_acl(17, info)
    assert not _systemd_acl(17, SimpleNamespace(st_uid=996, st_mode=0o100440))
    assert not _systemd_acl(17, SimpleNamespace(st_uid=0, st_mode=0o100444))
    monkeypatch.setattr(os, 'fstatvfs', lambda fd: SimpleNamespace(f_flag=0))
    assert not _systemd_acl(17, info)


@pytest.mark.parametrize('enabled', [True, False])
@pytest.mark.parametrize('total,per_browser', [(3, 10), (10, 3)])
def test_hosted_cold_open_needs_both_allowances(pilot, enabled, total, per_browser):
    from patent_reader.traffic import Window

    reader, operator, browser, store = pilot
    if enabled:
        assert operator.post('/admin/odp', json=dict(action='enable', revision=0)).is_success
    limit = store.traffic.fetches = Window(3600, total, per_browser)
    reader.fetch.side_effect = synthetic
    assert browser.post('/v1/documents', json=dict(identifier=ED)).is_success
    assert len(limit.events) == reader.fetch.call_count == 2
    session = browser.post('/v1/private').json()['token']
    for prefix in ['/v1/private', '/v1']:
        headers = {'Accept': 'application/x-ndjson', 'X-Reader-PDF': '1'}
        if prefix.endswith('private'):
            headers['X-Reader-Session'] = session
        response = browser.post(prefix+'/documents', headers=headers, json=dict(identifier='US20010000000A1'))
        assert response.status_code == 429 and int(response.headers['retry-after']) > 0
    assert browser.post('/v1/documents', json=dict(identifier=ED)).is_success
    assert len(limit.events) == reader.fetch.call_count == 2
    assert reader.provider.snapshot()['counts'] == {}
