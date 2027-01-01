"""Hosted integration with disposable admission data and offline provider transports."""
import os
from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient
import httpx
import pytest

from patent_reader import epo_transport
from patent_reader.api import create_app, create_hosted_app
from patent_reader.cache import Cache
from patent_reader.invitations import Invitations
from patent_reader.service import Reader
from patent_reader.traffic import Window

ORIGIN = 'https://reader.example'


def admit(app, access):
    browser = TestClient(app, base_url=ORIGIN, headers={'origin': ORIGIN})
    assert browser.get('/v1/library').status_code == 401
    assert browser.post('/access/redeem', content=access.issue().split('#')[1]).status_code == 204
    return browser


def test_packaged_factory_capabilities(tmp_path, monkeypatch):
    monkeypatch.setenv('PATENT_READER_ACCESS_DB', str(tmp_path/'access.db'))
    monkeypatch.setenv('PATENT_READER_CACHE', str(tmp_path/'cache'))
    monkeypatch.setenv('PATENT_READER_ORIGIN', ORIGIN)
    monkeypatch.setenv('PATENT_READER_PILOT', '0')
    monkeypatch.setenv('PATENT_READER_OFFLINE', '1')
    c = admit(create_hosted_app(), Invitations(tmp_path/'access.db', ORIGIN))
    library = c.get('/v1/library').json()
    assert library['woEnabled'] and library['privateLibrary'] and library['editions'] == []
    assert c.post("/v1/applications", json={"serial": "18/680,514"}).status_code in (404, 405)
    assert c.post('/v1/private').json()['woEnabled']
    for ed in ('EP3785419B1', 'WO2023108697A1', 'US12500000B2'):
        assert c.post('/v1/documents', json={'identifier': ed}).status_code == 404


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    calls = []

    def respond(req):
        calls.append(req.url.path)
        assert not {'cookie', 'authorization', 'x-api-key'}.intersection(req.headers)
        if 'EP3820579' in req.url.path and req.url.path.endswith('.xml') and os.getenv('EP'):
            path = Path(os.environ['EP'])/'EP3820579A1.xml'
        elif 'WO2020012442' in req.url.path and os.getenv('WO'):
            path = Path(os.environ['WO'])/('WO2020012442.pdf' if req.url.path.endswith('.pdf')
                                          else 'WO2020012442.html')
        else:
            return httpx.Response(404)
        return httpx.Response(200, stream=httpx.ByteStream(path.read_bytes()))

    original = epo_transport.BoundedClient.__init__
    def initialize(self, budget):
        original(self, budget, httpx.MockTransport(respond))
        self.spacing = 0
    monkeypatch.setattr(epo_transport.BoundedClient, '__init__', initialize)
    access = Invitations(tmp_path/'access.db', ORIGIN)
    us = Reader(Cache(tmp_path/'cache'), fetch=Mock(side_effect=AssertionError('unexpected US fetch')))
    app = create_app(us, access=access, hosted_international=True)
    return app, access, us, calls


def test_fetch_budget_shared_across_authorities_and_private_tabs(hosted):
    app, access, us, calls = hosted
    c = admit(app, access)
    other = admit(app, access)
    access.traffic.fetches = Window(3600, 3, 2)
    h = {'X-Reader-Session': c.post('/v1/private').json()['token']}
    ep = dict(identifier='EP1234567B1')
    assert c.post('/v1/documents', json=ep, headers={'origin':'https://other.example'}).status_code == 403
    assert c.post('/v1/documents', json=ep).status_code == 404
    assert len(calls) == 2  # ZIP miss plus XML fallback
    for ed in ('WO2023108697A1','US12500000B2'):
        r = c.post('/v1/private/documents', json=dict(identifier=ed), headers=h)
        assert r.status_code == 429 and int(r.headers['retry-after']) > 0
    assert len(calls) == 2
    assert other.post('/v1/documents', json=dict(identifier='WO2023108697A1')).status_code == 404
    assert other.post('/v1/documents', json=ep).status_code == 429
    assert len(calls) == 3
    us.fetch.assert_not_called()


@pytest.mark.skipif(not (os.getenv('WO') and os.getenv('EP')), reason='Saved international samples required')
@pytest.mark.parametrize('private', [False, True])
def test_link_checks_and_budget_on_every_transfer(hosted, private):
    app, access, us, calls = hosted
    c = admit(app, access)
    path = '/v1/private/documents' if private else '/v1/documents'
    headers = {'X-Reader-Session': c.post('/v1/private').json()['token']} if private else {}
    access.traffic.fetches = Window(3600, 100, 3)
    def post(ed, **fields):
        return c.post(path, json=dict(identifier=ed, **fields), headers=headers)
    ep = post('EP3820579A1').json()
    source = ep['edition']+'@'+ep['revision']
    assert len(calls) == 2
    assert post('WO2023108697', related_ep=source).status_code == 422
    assert post('WO2020012442', related_ep=ep['edition']+'@'+'0'*64).status_code == 422
    assert len(calls) == 2
    denied = post('WO2020012442', related_ep=source)
    assert denied.status_code == 429 and len(calls) == 3
    assert not us.cache.find('WO2020012442')
    access.traffic.fetches.per_browser = 5
    result = post('WO2020012442', related_ep=source).json()
    assert result['edition'] == 'WO2020012442A1' and result['status']['pdf'] == 'ready'
    assert len(calls) == 5 and len(access.traffic.opens.events) == 5
    assert c.get('/v1/library').json()['editions'] == []
    if private:
        assert us.cache.editions() == []
        assert c.get(result['pdf']['href']).status_code == 410
        assert c.get(result['pdf']['href'], headers=headers).status_code == 200
    else:
        assert post('WO2020012442', related_ep=source, mode='refresh').json()['revision'] == result['revision']
        assert len(calls) == 5
    access.traffic.opens.per_browser = 1
    assert post('WO2020012442', related_ep=source).status_code == 429
    assert len(calls) == 5


def test_combined_restart_preserves_unrestricted_pilot(tmp_path, monkeypatch):
    for key, value in dict(ACCESS_DB=str(tmp_path/'access.db'), CACHE=str(tmp_path/'cache'),
                           ORIGIN=ORIGIN, PILOT='1', ADMIN_LEVELS='1', OFFLINE='0',
                           ODP_PERSISTENT='1').items():
        monkeypatch.setenv('PATENT_READER_' + key, value)
    monkeypatch.setattr('patent_reader.odp_controls.service_key', lambda *args: None)
    monkeypatch.setattr('patent_reader.api.Mailbox.configured', lambda: Mock())
    monkeypatch.setattr('patent_reader.api.automatic_enabled', lambda *args: True)
    access = Invitations.configured()
    assert access.configure(0, 5, access.entrance()['revision'])
    before = access.entrance()
    browser = TestClient(create_hosted_app(), base_url=ORIGIN, headers={'origin': ORIGIN})
    assert browser.get('/v1/library').status_code == 401
    assert browser.get('/').status_code == 200
    library = browser.get('/v1/library').json()
    assert library['unrestricted'] and library['woEnabled'] and library['automaticReports']
    assert library['editions'] == [] and library['privateLibrary']
    assert access.entrance() == before
