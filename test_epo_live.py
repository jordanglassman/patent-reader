"""No network. Synthetic transport, plus opt-in replay of real EPO packages."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import os
from pathlib import Path
import sqlite3
import time
from unittest.mock import Mock
from zipfile import ZipFile

from fastapi.testclient import TestClient
import httpx
import pytest

from epo_live import LiveReader, verified_pdf
from patent_reader import epo_transport as ep
from patent_reader.api import create_app
from patent_reader.cache import Cache
from patent_reader.service import Unresolved
from patent_reader.traffic import Limited
from test_epo import SYNTHETIC

ED = 'EP1234567A1'
XML = SYNTHETIC.replace(b'0000000', b'1234567').replace(b'country=', b'lang="en" country=')


def package(xml=XML, pdf=None):
    buf = BytesIO()
    with ZipFile(buf, 'w') as archive:
        archive.writestr('test.xml', xml)
        if pdf:
            archive.writestr('test.pdf', pdf)
    return buf.getvalue()


def test_persistent_week(tmp_path, monkeypatch):
    path = tmp_path/'budget'
    monkeypatch.setattr(ep, 'BUDGET', ep.MAX_FILE + 10)
    b = ep.Budget(path)
    t = b.reserve(100)
    b.finish(t, 11, 101, 0)
    with pytest.raises(Limited) as denied:
        ep.Budget(path).reserve(102)
    assert denied.value.seconds == ep.WEEK - 1
    ticket = b.reserve(101 + ep.WEEK)
    # Outstanding reservation must survive an interrupted download.
    with pytest.raises(Limited):
        ep.Budget(path).reserve(130 + ep.WEEK)
    b.finish(ticket, 5, ep.WEEK+131, 0)
    b.reserve(132 + ep.WEEK)


def test_rolling_request_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(ep, 'PER_MINUTE', 2)
    b = ep.Budget(tmp_path/'ledger')
    b.reserve(10)
    b.reserve(11)
    with pytest.raises(Limited) as err:
        b.reserve(12)
    assert err.value.seconds == 58
    b.reserve(70)


@pytest.mark.parametrize('status', [403,429,503])
def test_throttling_across_private_regular_and_restart(tmp_path, status):
    path = tmp_path/'rate'
    requests = []

    def reply(req):
        assert str(req.url) == 'https://data.epo.org/publication-server/rest/v1.2/patents/EP1234567NWA1/document.zip'
        assert not {'cookie','authorization'} & set(req.headers)
        requests.append(req)
        return httpx.Response(status, headers={'Retry-After':'105'})

    def client():
        reader = LiveReader(Cache(tmp_path/'cache'), ep.EpoClient(ep.Budget(path), httpx.MockTransport(reply)))
        return TestClient(create_app(reader), base_url='http://localhost')

    c = client()
    token = c.post('/v1/private').json()['token']
    r = c.post('/v1/private/documents', headers={'X-Reader-Session':token}, json={'identifier':ED})
    assert r.status_code == 429 and r.headers['Retry-After']=='105'
    assert client().post('/v1/documents', json={'identifier':ED}).status_code == 429
    assert len(requests)==1
    assert ED.encode() not in path.read_bytes()


def test_private_isolation_and_concurrent_miss(tmp_path):
    cache = Cache(tmp_path)
    transport = Mock()
    transport.get.side_effect = lambda *a: (time.sleep(.05),package(pdf=b"invalid"))[1]
    r = LiveReader(cache, transport)
    c = TestClient(create_app(r), base_url='http://localhost')
    token = c.post('/v1/private').json()['token']
    headers = {'X-Reader-Session': token}
    response = c.post('/v1/private/documents', json={'identifier':ED},headers=headers)
    assert response.status_code == 200
    href = response.json()['text']['href']
    assert c.get(href, headers=headers).status_code==200 and c.get(href).status_code==410
    assert not cache.editions() and not list(cache.blobs.iterdir())
    with ThreadPoolExecutor(5) as pool:
        docs = list(pool.map(r.open,[ED]*5))
    assert transport.get.call_count == 2
    assert len({d['revision'] for d in docs}) == 1
    transport.get.side_effect = Limited(300)
    assert LiveReader(Cache(tmp_path), transport).open(ED) == docs[0]
    assert transport.get.call_count == 2
    assert c.post('/v1/private/documents', json={'identifier':ED},headers=headers).status_code==429
    assert c.get(href, headers=headers).status_code==200


def test_failed_refresh_corruption_and_identity(tmp_path):
    t = Mock()
    t.get.side_effect = [package(), None, package(XML.replace(b'1234567', b'1234568')), package(), None]
    r = LiveReader(Cache(tmp_path), t)
    for bad in ('EP1234567', 'US1234567B1', 'EP0000000A1', 'https://example.org/EP1234567A1'):
        with pytest.raises(ValueError):
            r.open(bad)
    with pytest.raises(LookupError):
        r.open(ED,'cached')
    assert not t.get.called
    doc = r.open(ED)
    assert 'refresh' in r.open(ED,'refresh')['errors']
    assert r.open(ED) == doc
    path = r.cache.blobs/doc['text']['sha256']
    path.write_bytes(b'broken')
    with pytest.raises(LookupError):
        r.open(ED,'cached')
    assert r.open(ED)['text']['sha256'] == doc['text']['sha256']
    assert path.read_bytes() != b'broken'


def test_fallback_language_and_unverified_pdf(tmp_path):
    t = Mock()
    t.get.side_effect = [None, XML.replace(b'lang="en"', b'lang="de"',1), b'%PDF-invalid']
    r = LiveReader(Cache(tmp_path),t)
    d = r.open(ED)
    assert d['metadata']['epo_language']=='de'
    raw = r.cache.read(d['text']['sha256'])
    assert b'Excluded' in raw and b'Example' not in raw
    assert 'pdf' not in d and d['errors']['pdf']=='unverified_ep'
    assert [call.args[1] for call in t.get.call_args_list] == ['zip','xml','pdf']


def test_redirect_rejected(tmp_path):
    transport = Mock(return_value=httpx.Response(302,headers={'Location':'https://example.org/'}))
    c = ep.EpoClient(ep.Budget(tmp_path/'budget'),httpx.MockTransport(transport))
    with pytest.raises(ValueError):
        c.get(ED,'zip')
    assert transport.call_count==1


def test_unknown_archive_rejected(tmp_path):
    t = Mock()
    t.get.return_value = b'not zip'
    with pytest.raises(Unresolved):
        LiveReader(Cache(tmp_path), t).open(ED)
    assert t.get.call_count==1


def test_real_package(tmp_path):
    if 'EP' not in os.environ:
        pytest.skip('Saved European publication files required')
    p = Path(os.environ['EP'])
    t = Mock()
    t.get.return_value = (p/'EP3267333A1.zip').read_bytes()
    r = LiveReader(Cache(tmp_path), t)
    d = r.open('EP 3 267 333 A1')
    assert d['complete'] and len(d['drawings']['sheets'])==2
    pdf = (p/'EP3267333A1.pdf').read_bytes()
    assert not verified_pdf(pdf, 'EP3267333A1','2018-01-11')
    assert not verified_pdf(pdf, ED,'2018-01-10')
    t.get.return_value = package((p/'EP3267333A1.xml').read_bytes(),b'%PDF-invalid')
    assert r.open('EP3267333A1','refresh')['errors']['refresh']=='incomplete'
    assert r.open('EP3267333A1')==d


def test_limit_is_shared_between_simultaneous_reservations(tmp_path, monkeypatch):
    monkeypatch.setattr(ep, 'BUDGET', ep.MAX_FILE)
    ledger = ep.Budget(tmp_path/'budget')

    def reserve(_):
        try:
            return ledger.reserve(100)
        except Limited:
            return None

    with ThreadPoolExecutor(4) as pool:
        assert sum(ticket is not None for ticket in pool.map(reserve, range(4))) == 1


def test_unpinned_cover_and_truncation(monkeypatch):
    from types import SimpleNamespace
    import epo_live
    monkeypatch.setattr(epo_live.subprocess, 'run', lambda *a, **kw: SimpleNamespace(
        stdout=b'(11) EP 1 234 567 A1 (43) Date of publication: 01.01.2020'))
    pdf = b'%PDF-synthetic\n%%EOF'
    assert verified_pdf(pdf, ED, '2020-01-01')
    assert not verified_pdf(pdf[:-5], ED, '2020-01-01')
    assert not verified_pdf(pdf, ED, '2020-01-02')
    assert not verified_pdf(pdf, 'EP1234567B1', '2020-01-01')
