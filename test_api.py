"""Offline integration tests. Synthetic fixtures exercise failures, never patent facts."""
from pathlib import Path
from unittest.mock import Mock

import asyncio

import httpx
import pytest

from patent_reader import google_html, service, sources
from patent_reader.api import create_app
from patent_reader.cache import Cache, digest
from patent_reader.replay import Snapshot
from patent_reader.service import Reader
from patent_reader.sources import Download

BASE = 'http://127.0.0.1'
ROOT = Path('runs/20261212T193126Z')
EVIDENCE = Path('evidence/2026-12-12')


class LocalClient:
    def __init__(self, reader):
        self.transport = httpx.ASGITransport(app=create_app(reader))

    async def send(self, method, url, **kwargs):
        async with httpx.AsyncClient(transport=self.transport, base_url=BASE) as api:
            return await api.request(method, url, **kwargs)

    def get(self, url):
        return asyncio.run(self.send('GET', url))

    def post(self, url, **kwargs):
        return asyncio.run(self.send('POST', url, **kwargs))


def request(api, value, mode='open'):
    return api.post('/v1/documents', json={'identifier': value, 'mode': mode})


def synthetic(key, kind):
    edition = {'US1234567': 'US1234567B2', 'US20010000000': 'US20010000000A1'}.get(key, key)
    if kind == 'html':
        data = f'''<article><span itemprop="title">X</span><dd itemprop="inventor">Y</dd>
        <dd><time itemprop="publicationDate">2020-01-02</time></dd>
        <dd itemprop="publicationNumber">{edition}</dd>
        <section itemprop="abstract"><div itemprop="content">A</div></section>
        <section itemprop="description"><div itemprop="content">B</div></section>
        <section itemprop="claims"><div itemprop="content">
        <div class="claim" num="01">1. C</div></div></section></article>'''.encode()
    else:
        data = edition.encode()
    return Download(data, 'https://example.invalid/' + kind, 'synthetic')


@pytest.fixture
def reader(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, 'verify_pdf', lambda data, key, publication_date=None: data.decode())
    monkeypatch.setattr(sources, 'sheets', Mock(return_value=(
        [dict(data=b'image', page=2, printed=[1, 1])], '', False)))
    return Reader(Cache(tmp_path), Mock(side_effect=synthetic))


def test_aliases_restart_and_kind_conflict(reader, tmp_path):
    api = LocalClient(reader)
    record = request(api, 'US 1,234,567 B2').json()
    assert record['complete']
    for key in ('1234567', 'https://patents.google.com/patent/US1234567B2/en?q=x'):
        assert request(api, key).json() == record
    assert reader.fetch.call_count == 2
    other = request(api, '2001/0000000').json()
    assert other['revision'] != record['revision']
    offline = LocalClient(Reader(Cache(tmp_path), Mock(side_effect=AssertionError), offline=True))
    for doc in (record, other):
        assert request(offline, doc['number']).json() == doc
        for asset in [doc['text'], doc['pdf'], *doc['drawings']['sheets']]:
            assert digest(offline.get(asset['href']).content) == asset['sha256']
    assert request(offline, 'US1A').status_code == 404
    assert request(api, 'US1234567B1').json()['edition'] == 'US1234567B1'
    assert request(api, '1234567').status_code == 422


def test_input_boundaries(reader):
    api = LocalClient(reader)
    for value in ['https://example.org/patent/US1A', 'US123456789', '12/345,678']:
        assert request(api, value).status_code == 422
    for header in [{'host': 'example.org'}, {'origin': 'https://example.org'}]:
        assert api.post('/v1/documents', headers=header, json={'identifier': '1'}).status_code in (400, 403)
    assert request(api, '1', 'cached').status_code == 404
    reader.fetch.assert_not_called()


def only_artifact(available, download):
    def fetch(key, kind):
        if kind != available:
            raise OSError
        return download
    return fetch


def test_unresolved_and_partial(reader):
    reader.fetch.side_effect = OSError
    api = LocalClient(reader)
    assert request(api, '1234567').status_code == 502
    reader.fetch.side_effect = only_artifact('html', synthetic('1234567', 'html'))
    # No matching HTML identity and no PDF.
    assert request(api, '1234567').status_code == 502
    reader.fetch.side_effect = only_artifact('html', synthetic('US1234567', 'html'))
    result = request(api, '1234567').json()
    assert not result['complete'] and result['status']['pdf'] == 'missing'
    reader.fetch.side_effect = synthetic
    assert request(api, '1234567', 'retry').json()['complete']
    assert reader.fetch.call_count == 7


def test_pdf_only(reader):
    reader.fetch.side_effect = only_artifact('pdf', synthetic('US1234567', 'pdf'))
    result = reader.open('1234567')
    assert result['status']['pdf'] == 'ready' and result['status']['text'] == 'missing'
    assert 'text' not in result and not result['complete']


def test_failed_drawing_recovery(reader):
    sources.sheets.side_effect = ValueError
    record = reader.open('1234567')
    assert not record['complete'] and record['status']['drawings'] == 'missing'
    sources.sheets.side_effect = None
    assert reader.open('1234567', 'retry')['complete']
    assert reader.fetch.call_count == 2


def test_unconfirmed_empty(reader):
    sources.sheets.return_value = [], '', False
    result = reader.open('1234567')
    assert not result['complete'] and result['status']['drawings'] == 'review'


def test_corrupt_objects_and_versions(reader, monkeypatch):
    api = LocalClient(reader)
    doc = reader.open('1234567')
    for ref in [doc['text'], doc['drawings']['sheets'][0]]:
        (reader.cache.blobs/ref['sha256']).write_bytes(b'corrupt')
        assert api.get(ref['href']).status_code == 409
        assert reader.open('1234567', 'cached')['complete']
        assert digest(api.get(ref['href']).content) == ref['sha256']
    assert reader.fetch.call_count == 2
    monkeypatch.setattr(google_html, 'VERSION', 'new')
    rebuilt = reader.open('1234567', 'cached')
    assert rebuilt['text']['sha256'] != doc['text']['sha256']
    assert rebuilt['drawings']["version"] == doc['drawings']['version']
    assert sources.sheets.call_count == 2
    monkeypatch.setattr(service, 'DRAWING_VERSION', 'new')
    assert reader.open('1234567', 'cached')['drawings']['version'].startswith('new:')
    assert sources.sheets.call_count == 3 and reader.fetch.call_count == 2
    (reader.cache.blobs/doc['pdf']['sha256']).unlink()
    damaged = reader.open('1234567', 'cached')
    assert not damaged['complete'] and 'drawings' not in damaged
    assert reader.open('1234567', 'retry')['complete']
    assert reader.fetch.call_count == 3


def test_refresh_interruption(reader, monkeypatch):
    doc = reader.open('1234567')
    reader.fetch.side_effect = OSError
    kept = reader.open('1234567', 'refresh')
    assert kept['revision'] == doc['revision'] and 'refresh' in kept['errors']
    changed = synthetic('US1234567', 'html')
    different = Download(changed.data + b' ', changed.url, 'later')
    reader.fetch.side_effect = [different, synthetic('US1234567', 'pdf')]
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'replace', Mock(side_effect=OSError))
        with pytest.raises(OSError):
            reader.open('1234567', 'refresh')
    assert reader.open('1234567', 'cached') == doc
    reader.fetch.side_effect = [different, synthetic('US1234567', 'pdf')]
    refreshed = reader.open('1234567', 'refresh')
    assert refreshed['revision'] != doc['revision']
    assert LocalClient(reader).get(doc['text']['href']).status_code == 200


@pytest.mark.skipif(not ROOT.exists(), reason='requires local M1 snapshot')
def test_real_snapshot(tmp_path):
    reader = Reader(Cache(tmp_path), Snapshot(ROOT, EVIDENCE))
    doc = reader.open('US20040000001A1')
    assert doc['complete'] and [s['page'] for s in doc['drawings']['sheets']] == [2, 3, 4, 5]
    with pytest.raises(ValueError):
        sources.verify_pdf(reader.cache.read(doc['pdf']['sha256']), 'US20040000002A1')
    empty = reader.open('US20010000001A1')
    assert empty['status']['drawings'] == 'confirmed_absent'
    assert empty['status']['text'] == 'ready'
    offline = LocalClient(Reader(Cache(tmp_path), Mock(side_effect=AssertionError), offline=True))
    assert request(offline, '2004/0000001').json() == doc
    pages = doc['pdf']['href'] + '/pages/'
    assert offline.get(pages + '7').content.startswith(b'\x89PNG')
    assert offline.get(pages + '0').status_code == 404
    assert offline.get(pages + '8').status_code == 422
    for ref in [doc['pdf'], doc['text'], *doc['drawings']['sheets']]:
        assert digest(offline.get(ref['href']).content) == ref['sha256']


def test_anonymous_request(monkeypatch):
    stream = Mock()
    stream.return_value.__enter__ = Mock(return_value=Mock(iter_bytes=Mock(return_value=[b'input'])))
    stream.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(httpx, 'stream', stream)
    assert sources.download('US1A', 'pdf').data == b'input'
    assert stream.call_args.args == ('GET', 'https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/0000001')
    assert stream.call_args.kwargs['trust_env'] is False
    assert stream.call_args.kwargs['follow_redirects'] is False
    with pytest.raises(ValueError):
        sources.download('https://patents.google.com/patent/US1A', 'html')
    stream.assert_called_once()


def test_local_library(reader, tmp_path):
    offline = LocalClient(Reader(Cache(tmp_path), Mock(side_effect=AssertionError), offline=True))
    assert offline.get('/v1/library').json() == {'offline': True, 'editions': []}
    reader.open('1234567')
    assert offline.get('/v1/library').json() == {'offline': True, 'editions': ['US1234567B2']}


def test_application_suffix_requires_exact_confirmation():
    # Reviewed first-pass cover readings from US20260380856A1.
    key = 'US20260380856A1'
    day = '2026-11-26'
    band = ('US 20260380856 Al\ntion (10) Pub. No:: US 2026/0380856 Al\n'
            '(43) Pub. Date: Nov. 26, 2026\n')
    confirmed = band + 'US 2026/0380856 A1'
    assert sources.cover_edition(confirmed, key, day) == key
    # Synthetic conflicts and unresolved readings must stay withheld.
    for disputed in (band, confirmed.replace('0380856 Al', '0380857 Al'),
                     confirmed.replace(' A1', ' A9'), confirmed.replace('26, ', '25, '),
                     confirmed + '\nUS 2026/0380857 A1'):
        with pytest.raises(sources.ConflictingEdition):
            sources.cover_edition(disputed, key, day)


def test_recent_application_cover_replay(tmp_path):
    key = 'US20260380856A1'
    root = Path('runs/random')
    if not (root / (key + '.pdf')).exists() or not (root / key).exists():
        pytest.skip('Requires the local November 26 application snapshot')
    pdf = (root / (key + '.pdf')).read_bytes()
    assert digest(pdf) == '06d5118b84499e72d6e7d69df833a2a21a5da50f3c730bf366abc9ab1db75eb5'
    html = (root / key).read_bytes()
    assert digest(html) == 'e890342af62ad2f5885fd306badcd9f8889e762ee3adfff8f2812da65de48084'
    def fetch(edition, kind):
        assert edition == key
        return Download(html if kind == 'html' else pdf, 'offline', 'snapshot')
    doc = Reader(Cache(tmp_path), fetch).open(key)
    assert doc['complete']
    assert doc['status']['drawings'] == 'ready'
    assert [s['printed'] for s in doc['drawings']['sheets']] == [[i, 23] for i in range(1, 24)]


def test_bibliography_upgrade_and_optional_fields(reader):
    doc = reader.open('US1234567B2')
    assert doc['status']['metadata'] == 'ready'
    assert doc['metadata']['application_number'] is None
    old = reader.cache.find(doc['edition'])
    old.pop('revision')
    html = reader.cache.read(old['html']['sha256']).replace(b'</article>', b'''
      <dd itemprop="applicationNumber">US01/234,567</dd>
      <dd><time itemprop="filingDate">2018-03-01</time></dd>
      <dd itemprop="assigneeCurrent">Other party</dd>
      <dd itemprop="events"><time itemprop="date">2018-03-01</time>
      <span itemprop="title">Application filed by Filing party</span>
      <span itemprop="type">filed</span></dd>
      </article>''')
    old['html']['sha256'] = reader.cache.put(html)
    old['metadata'] = {k: old['metadata'][k] for k in ('title', 'inventors', 'publication_date')}
    reader.cache.publish(old)
    reader.fetch.reset_mock()
    upgraded = reader.open(doc['edition'], 'cached')
    reader.fetch.assert_not_called()
    meta = upgraded['metadata']
    assert meta['applicants'] == ['Filing party'] and meta['applicant_from_filing']
    assert meta['application_number'] == 'US01/234,567'
    assert meta['filing_date'] == '2018-03-01'
    assert meta['application_publication_date'] is None
    assert meta['grant_date'] == '2020-01-02'


def test_recent_high_resolution_cover():
    key = 'US20260390248A1'
    path = Path('runs/recent100') / key / 'pdf'
    if not path.exists():
        pytest.skip('Requires December 3 cover snapshot')
    pdf = path.read_bytes()
    assert sources.verify_pdf(pdf, key, '2026-12-03') == key
    with pytest.raises(sources.ConflictingEdition):
        sources.verify_pdf(pdf, key, '2026-12-02')


@pytest.mark.parametrize('key, pages', [('US20260367509A1', []), ('US20260362844A1', [2])])
def test_unlabelled_drawing_candidates(key, pages):
    path = Path('runs/recent100') / key / 'pdf'
    if not path.exists() or not service.paragraph_labels.HEADER_FONT.is_file():
        pytest.skip('Requires local recent-publication snapshots and digit template')
    sheets, warning, absent = sources.sheets(path.read_bytes())
    assert warning and not absent
    assert [s['page'] for s in sheets] == pages


def test_hosted_pdf_dependencies(monkeypatch):
    from patent_reader import api
    monkeypatch.setattr(api.sys, 'platform', 'darwin')
    monkeypatch.setenv('PATH', '/usr/bin:/bin:/usr/sbin:/sbin')
    monkeypatch.setattr(Path, 'is_dir', lambda p: str(p) == '/opt/homebrew/bin')
    monkeypatch.setattr(api.shutil, 'which', lambda name: '/opt/homebrew/bin' in api.os.get_exec_path())
    api.configure_pdf_tools()
    api.configure_pdf_tools()
    assert api.os.get_exec_path() == ['/usr/bin', '/bin', '/usr/sbin', '/sbin', '/opt/homebrew/bin']
    monkeypatch.setattr(api.shutil, 'which', lambda name: name != 'pdfinfo')
    with pytest.raises(RuntimeError, match='pdfinfo'):
        api.configure_pdf_tools()


def test_preview_missing_pdf_retry(tmp_path, monkeypatch):
    """Replay the 21 provisional labels with launchd's original search path."""
    from patent_reader import api
    key = 'US20170265100A1'
    root = Path('runs/preview-regression')
    if (api.sys.platform != 'darwin' or not service.paragraph_labels.HEADER_FONT.exists()
            or not all((root / f'{key}.{ext}').exists() for ext in ('html', 'pdf'))):
        pytest.skip('Requires local preview snapshots and macOS PDF tools')
    html = (root / f'{key}.html').read_bytes()
    pdf = (root / f'{key}.pdf').read_bytes()
    assert digest(html) == '7ca8aa5268b51e69f784d6fd38a728bb933acd89bb0a27c54c80ba642c08cd20'
    assert digest(pdf) == '4ae20b84df389c87e0d96dc1b9cbb2d222ff3270b0d6272683f7f07f3f479568'
    fetch = Mock(side_effect=lambda edition, kind: Download(
        html if kind == 'html' else pdf, 'offline', 'snapshot'))
    cache = Cache(tmp_path)
    reader = Reader(cache, fetch)
    monkeypatch.setenv('PATH', '/usr/bin:/bin:/usr/sbin:/sbin')
    before = reader.open(key)
    assert before['errors']['pdf'] == 'FileNotFoundError'
    assert before['text']['warnings'] == ['check_list_label']
    assert before['text']['sha256'] == 'e249b7c092b352311fff67c279b5a80b0e22d3ffba58f6770b8eb7c0ae265cf9'
    saved = cache.find(key, before['revision'])
    fetch.reset_mock()
    api.configure_pdf_tools()
    after = reader.open(key)
    fetch.assert_called_once_with(key, 'pdf')
    assert after['complete'] and not after['errors']
    assert after['html'] == before['html']
    assert after['text']['warnings'] == []
    assert cache.read(after['text']['sha256']).count(b'"verified_pdf"') == 21
    assert cache.find(key, before['revision']) == saved


@pytest.mark.parametrize('value, publication', [
    ('https://patents.google.com/patent/CN109797436B/en?q=(cell+free+nucleic+acids)&oq=cell+free+nucleic+acids',
     'CN109797436B'),
    ('cn 109797436 b', 'CN109797436B'),
    ('https://patents.google.com/patent/CN109797436B/zh#claims', 'CN109797436B'),
    ('EP 1234567 A1', 'EP1234567A1'),
    ('WO 2024/123456 A1', 'WO2024123456A1'),
    ('JP2020123456A', 'JP2020123456A'),
])
def test_non_us_warning_before_retrieval(reader, value, publication):
    response = request(LocalClient(reader), value)
    assert response.status_code == 422
    assert response.json() == {'detail': {'code': 'non_us', 'publication': publication}}
    reader.fetch.assert_not_called()


def test_invalid_inputs_are_not_classified_as_foreign(reader):
    for value in ['https://example.org/patent/CN109797436B/en', 'US123456789',
                  'CN', 'RE12345', 'PP12345', 'ZZ12345', 'CN109797436B/extra']:
        response = request(LocalClient(reader), value)
        assert response.status_code == 422
        assert isinstance(response.json()['detail'], str)
    reader.fetch.assert_not_called()


def test_cache_access_and_hit_accounting(reader, tmp_path, monkeypatch):
    from patent_reader.cache_stats import inventory
    from patent_reader import cache
    monkeypatch.setattr(cache.time, 'time', lambda: 100)
    api = LocalClient(reader)
    assert request(api, 'US1A', 'cached').status_code == 404
    assert inventory(reader.cache)['since'] is None
    first = request(api, 'US1234567').json()
    assert request(api, first['edition'], 'cached').json() == first
    assert request(api, first['edition'], 'retry').status_code == 200
    assert request(api, first['edition'], 'refresh').status_code == 200
    stats = inventory(Cache(tmp_path))
    assert stats['hits'] == stats['misses'] == stats['recent'] == 1
    assert stats['since'] == 100 and stats['unknown'] == 0
    monkeypatch.setattr(cache.time, 'time', lambda: 31*86400)
    assert api.get(first['pdf']['href']).status_code == 200
    assert inventory(reader.cache)['recent'] == 0
    reader.offline = True
    assert request(api, first['edition']).status_code == 200
    stats = inventory(reader.cache)
    assert stats['hits'] == 2 and stats['recent'] == 1


def test_reviewed_no_drawings_requires_both_edition_and_digest(tmp_path: Path, monkeypatch) -> None:
    """Synthetic detector failure with identity pairs from the cover review."""
    pdf = '40a4583aedb8ff3fc2ec930ba3f481224bdbae8c953d3b1ff2f1162b03fc7693'
    reader = Reader(Cache(tmp_path), offline=True)
    monkeypatch.setattr(sources, 'sheets', Mock(return_value=([], 'Unverified sequence', False)))
    for edition, key, expected in (
        ('US7067468B2', pdf, 'confirmed_absent'),
        ('US7067468B2', '0' * 64, 'review'),
        ('US1234567B2', pdf, 'review'),
        ('US11597701B2', '0' * 64, 'review'),
        ('US20260382726A1', '0' * 64, 'review'),
        ('US20260382726A1', pdf, 'review'),
    ):
        record = {'pdf': {'sha256': key}}
        reader._drawings(record, edition, b'', 'cached', {})
        assert reader.status(record)['drawings'] == expected
        assert bool(record['drawings']['warning']) == (expected == 'review')


@pytest.mark.parametrize('edition,revision', [
    ('US7067468B2', '0b79e63591f4c513431e62340d62229695c9c9a6a1841112d0eed99a4903197b'),
    ('US11597701B2', 'c53284440516910efb2cff6335e1ad6203c78161d594bd915d8eb7440f925fcc'),
    ('US20260382726A1', '6ed07c5cc05eeb811e7ae745fbe57ed869da6d06d567d2a5ab79d04d56e9c288'),
])
def test_saved_drawing_warning(tmp_path: Path, edition: str, revision: str) -> None:
    """Replay the reported revision in isolation with its original, digest-checked inputs."""
    import json
    import sqlite3
    from contextlib import closing

    root = Path('runs/m3-pair')
    if not (root / 'index.sqlite3').exists():
        pytest.skip('requires local reviewed snapshot')
    with closing(sqlite3.connect(f'file:{root}/index.sqlite3?mode=ro', uri=True)) as db:
        row = db.execute('SELECT manifest FROM revisions WHERE revision=?', (revision,)).fetchone()
    if not row:
        pytest.skip('reported revision not retained')
    cache = Cache(tmp_path)
    record = json.loads(row[0])
    assert cache.publish(record) == revision
    for kind in ('html', 'pdf', 'text'):
        key = record[kind]['sha256']
        assert cache.put((root / 'objects' / key).read_bytes()) == key
    reader = Reader(cache, Mock(side_effect=AssertionError), offline=True)
    assert reader.status(record)['drawings'] == 'review'
    updated = reader.open(edition, 'cached')
    assert updated['status']['drawings'] == 'confirmed_absent'
    if edition == 'US7067468B2':
        assert updated['complete']
    else:
        assert not updated['complete'] and updated['status']['text'] == 'review'
        assert updated['text']['warnings'] == ['chemical_image_reference']
    assert not updated['drawings']['sheets'] and not updated['drawings']['warning']
    saved = cache.find(edition)
    for kind in ('html', 'pdf', 'metadata'):
        assert saved[kind] == record[kind]
    previous = json.loads(cache.read(record['text']['sha256']))
    current = json.loads(cache.read(saved['text']['sha256']))
    def runs(node):
        yield node['id'], node['source_path'], node['text'], node['label'], node['attributes']
        for child in node['children']:
            yield from runs(child)
    assert [list(runs(s)) for s in previous['sections']] == [list(runs(s)) for s in current['sections']]
    assert cache.find(edition, revision)['text'] == record['text']
    assert cache.find(edition, revision)['drawings'] == record['drawings']
    assert reader.open(edition, 'cached') == updated


def test_hosted_retrieval_limits_across_tabs_and_cache(reader, tmp_path):
    from fastapi.testclient import TestClient
    from patent_reader.invitations import Invitations
    from patent_reader.traffic import Window
    origin = 'https://reader.example'
    store = Invitations(tmp_path/'access.db', origin)
    store.traffic.fetches = Window(3600, 4, 2)
    app = create_app(reader, access=store)
    clients = [TestClient(app, base_url=origin, headers={'origin': origin}) for _ in range(2)]
    for client in clients:
        assert client.post('/access/redeem', content=store.issue().split('#')[1]).is_success
    a, b = clients
    assert request(a, '1234567').is_success
    assert request(a, '1234567').is_success
    assert request(a, '20010000000').status_code == 429
    token = a.post('/v1/private').json()['token']
    assert a.post('/v1/private').is_success
    assert a.post('/v1/private').status_code == 429
    limited = a.post('/v1/private/documents', headers={'X-Reader-Session': token},
                     json={'identifier': '1234567'})
    assert limited.status_code == 429 and int(limited.headers['retry-after']) > 0
    assert reader.fetch.call_count == 2
    assert request(b, '20010000000').is_success
    assert reader.fetch.call_count == 4
    store.traffic.opens = Window(60, 2, 1)
    assert request(b, '1234567').is_success
    assert request(b, '1234567').status_code == 429
    assert request(a, '1234567').is_success


@pytest.mark.parametrize('parallel', [True, False])
def test_pdf_disconnect_retries_once_and_charges_each_fetch(reader, parallel):
    reader.parallel_fetch = parallel
    calls, charges = [], []

    def fetch(key, kind):
        calls.append(kind)
        if kind == 'pdf' and calls.count('pdf') == 1:
            raise httpx.RemoteProtocolError('synthetic truncated response')
        return synthetic(key, kind)

    reader.fetch = fetch
    result = reader.open('US1234567B2', before_fetch=charges.append)
    assert result['status']['pdf'] == 'ready'
    assert result['errors'] == {}
    assert sorted(calls) == ['html', 'pdf', 'pdf']
    assert charges == ([2, 1] if parallel else [1, 1, 1])


@pytest.mark.parametrize('elapsed,attempts', [(1, 2), (60, 1)])
def test_pdf_disconnect_retains_text_and_never_publishes_partial_file(reader, monkeypatch, elapsed, attempts):
    def fetch(key, kind):
        if kind == 'pdf':
            raise httpx.RemoteProtocolError('synthetic disconnect')
        return synthetic(key, kind)

    reader.fetch = fetch
    monkeypatch.setattr(service, 'monotonic', Mock(side_effect=[0, elapsed]))
    charges = []
    result = reader.open('US1234567B2', before_fetch=charges.append)
    assert result['status']['text'] == 'ready'
    assert result['errors']['pdf'] == 'RemoteProtocolError'
    assert 'pdf' not in result and 'preview' not in result
    assert sum(charges) == 1 + attempts
