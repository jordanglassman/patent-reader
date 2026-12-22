"""Offline transport tests with synthetic data. Real fixtures are separate at the end."""
import asyncio
from threading import Event
from unittest.mock import Mock

import httpx
import pytest
from lxml import etree

from patent_reader import odp_local as odp
from odp_preview import LocalReader, ORIGIN, local_app
from patent_reader import sources
from patent_reader.cache import Cache
from patent_reader.private import PrivateReader
from patent_reader.service import Unresolved
from test_api import synthetic

KEY = 'synthetic-private-test'
ED = 'US1234567B2'
SERIAL = '12345678'
XML = b'''<us-patent-grant dtd-version="v4.7" date-publ="20200102">
<us-bibliographic-data-grant>
<publication-reference><document-id><country>US</country><doc-number>01234567</doc-number>
<kind>B2</kind><date>20200102</date></document-id></publication-reference>
<application-reference><document-id><country>US</country><doc-number>12345678</doc-number>
<date>20181230</date></document-id></application-reference>
<invention-title>Synthetic only</invention-title>
<us-parties><inventors><inventor><addressbook><first-name>A</first-name><last-name>Example</last-name>
</addressbook></inventor></inventors></us-parties></us-bibliographic-data-grant>
<abstract><p>Abstract</p></abstract><description><p>Body</p></description>
<claims><claim num="00001"><claim-text>1. Example.</claim-text></claim></claims></us-patent-grant>'''


@pytest.fixture(autouse=True)
def fixture(monkeypatch):
    monkeypatch.setattr(odp.time, 'sleep', lambda _: None)
    monkeypatch.setattr(sources, 'verify_pdf', lambda data, key, publication_date=None: data.decode())
    monkeypatch.setattr(sources, 'sheets', lambda *a, **kw: ([dict(data=b'x', page=2, printed=[1,1])], '', False))


def transport(request):
    if request.url.host == 'data.uspto.gov':
        assert 'x-api-key' not in request.headers
        assert 'cookie' not in request.headers
        return httpx.Response(200, content=XML)
    assert request.url.host == 'api.uspto.gov'
    assert request.headers['x-api-key'] == KEY
    item = dict(applicationNumberText=SERIAL)
    if request.url.path.endswith('/search'):
        assert request.url.params['q'] == 'applicationMetaData.patentNumber:1234567'
        item['applicationMetaData'] = dict(patentNumber='1234567', grantDate='2020-01-02')
    elif request.url.path.endswith('/associated-documents'):
        item['grantDocumentMetaData'] = dict(fileLocationURI=odp.APPS+'file')
    else:
        assert request.url.path.endswith('/file')
        return httpx.Response(302, headers={'Location':'https://data.uspto.gov/xml?temporary=secret',
                                            'Set-Cookie':'example=value; Domain=uspto.gov'})
    return httpx.Response(200, json=dict(count=1, patentFileWrapperDataBag=[item]))


def provider(handler=transport):
    return odp.Provider(KEY, transport=httpx.MockTransport(handler))


def test_headers_and_metadata():
    source = provider().resolve('1,234,567')
    assert source.document.edition == ED
    assert source.metadata['inventors'] == ['A Example']
    assert source.metadata['filing_date'] == '2018-12-30'
    assert source.metadata['application_number'] == 'US12/345,678'
    assert source.metadata['grant_date'] == '2020-01-02'


@pytest.mark.parametrize('location', [
    'http://api.uspto.gov/api/test', 'https://api.uspto.gov.invalid/api/test',
    'https://api.uspto.gov@evil.example/api/test', 'https://api.uspto.gov/api/file',
    'https://data.uspto.gov:8080/test', 'https://data.uspto.gov/x?echo='+KEY,
])
def test_block_untrusted_redirects(location):
    def redirect(req):
        assert req.url.host == 'api.uspto.gov'
        return httpx.Response(302, headers={'location':location}) if req.url.path.endswith('/file') else transport(req)
    p = provider(redirect)
    with pytest.raises(odp.Conflict):
        p.resolve(ED)
    assert p.calls == 3


@pytest.mark.parametrize('status', [401,403,429,500,503])
def test_suspend_without_retry(status):
    p = provider(lambda req: httpx.Response(status, content=KEY.encode()))
    for _ in range(2):
        with pytest.raises(odp.Unavailable):
            p.resolve(ED)
    assert p.pause_reason == f'HTTP {status}' and p.calls == 1


def test_ambiguous_or_conflicting_input():
    def duplicate(req):
        data = transport(req).json()
        data['count'] = 2
        data['patentFileWrapperDataBag'] *= 2
        return httpx.Response(200,json=data)
    with pytest.raises(odp.Conflict):
        provider(duplicate).resolve(ED)
    for raw in (XML.replace(b'B2',b'B1'), XML.replace(SERIAL.encode(),b'00000001'), b'<!ENTITY x>'):
        with pytest.raises(odp.Conflict):
            odp.publication(raw,ED,SERIAL)
    with pytest.raises(odp.Conflict):
        odp.publication(XML,ED,SERIAL,'2021-01-01')


def test_parallel_cache_refresh_and_private(tmp_path):
    started = Event()
    def public(key,kind):
        started.set()
        return synthetic(key,kind)
    def handler(req):
        assert started.wait(2)
        return transport(req)
    reader = LocalReader(Cache(tmp_path), provider(handler))
    reader.fetch = Mock(side_effect=public)
    first = reader.open(ED)
    assert first['complete'] and first['text']['version'].startswith('local-odp-')
    reader.fetch.assert_called_once_with(ED,'pdf')
    again = LocalReader(Cache(tmp_path), provider())
    assert again.open('1234567')['revision'] == first['revision']
    assert again.provider.calls == 0
    assert PrivateReader(reader).open(ED)['text']['version'].startswith('google-html')
    assert reader.provider.calls == 4
    reader.provider = provider(lambda req: httpx.Response(404))
    kept = reader.open(ED, 'refresh')
    assert kept['revision'] == first['revision'] and 'refresh' in kept['errors']
    for file in tmp_path.rglob('*'):
        if file.is_file():
            assert KEY.encode() not in file.read_bytes() and b'temporary=secret' not in file.read_bytes()


def test_fallback_and_conflict(tmp_path):
    reader = LocalReader(Cache(tmp_path), provider(lambda req:httpx.Response(404)))
    reader.fetch = Mock(side_effect=synthetic)
    with pytest.raises(LookupError):
        reader.open(ED,'cached')
    assert reader.provider.calls == 0
    result = reader.open(ED)
    assert result['errors']['odp']=='no_xml' and result['text']['version'].startswith('google-html')
    assert reader.fetch.call_count == 2
    reader.provider = provider(lambda req:httpx.Response(200,json={'broken':'payload'}))
    with pytest.raises(Unresolved):
        reader.open('US1234568B2')
    assert reader.fetch.call_count == 3


def test_loopback_guard(tmp_path, monkeypatch):
    monkeypatch.setattr('odp_preview.DIST',tmp_path)
    (tmp_path/'index.html').write_text('offline')
    reader = LocalReader(Cache(tmp_path),provider())
    reader.fetch = synthetic
    app = local_app(reader)
    async def check():
        tr = httpx.ASGITransport(app=app,client=('127.0.0.1',12345))
        async with httpx.AsyncClient(transport=tr,base_url=ORIGIN) as c:
            for headers in ({},{'origin':'https://example.org'},{'origin':ORIGIN,'sec-fetch-site':'cross-site'},
                            {'origin':ORIGIN,'host':'localhost'}):
                assert (await c.post('/v1/documents',json={'identifier':ED},headers=headers)).status_code==403
            assert reader.provider.calls==0
            res=await c.post('/v1/documents',json={'identifier':ED},headers={'origin':ORIGIN})
            assert res.status_code==200
            assert 'xml' not in res.json() and KEY not in res.text
    asyncio.run(check())


def test_saved_xml_metadata():
    from redbook_replay import BASE, STUDY, samples, checked
    if not (BASE/'level1c-manifest.json').exists():
        pytest.skip('Local XML snapshots absent')
    count = 0
    for case in samples():
        if not case.xml_digest:
            continue
        raw = checked(STUDY/(case.edition+'.xml'),case.xml_digest)
        serial = etree.fromstring(raw).findtext('./*/application-reference/document-id/doc-number')
        source = odp.publication(raw,case.edition,serial,case.date)
        assert source.metadata['inventors'] and source.metadata['title']
        assert source.document.edition==case.edition
        count+=1
    assert count==79


def test_inconsistent_empty_results():
    for items in ([], None, {}):
        with pytest.raises(odp.Conflict):
            provider(lambda req: httpx.Response(200, json=dict(
                count=1, patentFileWrapperDataBag=items))).resolve(ED)


def test_local_comparison(tmp_path, monkeypatch):
    import json
    import odp_preview as preview

    monkeypatch.setattr(preview, 'HOME', tmp_path)
    def fake_open(self, edition, mode):
        xml = isinstance(self, LocalReader) and edition != 'US4000000A'
        return dict(text=dict(version=preview.VERSION if xml else 'google-html'),
                    status=dict(text='ready'), errors={}, confidential=KEY)

    monkeypatch.setattr(preview.Reader, 'open', fake_open)
    monkeypatch.setattr(LocalReader, 'open', fake_open)
    preview.compare(provider())
    log, = tmp_path.iterdir()
    assert KEY not in log.read_text()
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(rows) == 10
    assert sum(row['source'] == 'xml' for row in rows) == 4
    assert [row['phase'] for row in rows] == ['cold', 'warm'] * 5
