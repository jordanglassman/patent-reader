"""Synthetic Google PDF selection and isolation tests. No external requests."""
from threading import Barrier
from unittest.mock import Mock

import httpx
import os
import pytest

from patent_reader import sources
from patent_reader.private import PrivateReader
from patent_reader.service import early_pdf, early_text, prefer_public_pdf
from test_api import reader, synthetic
from test_odp_hosted import pilot

ED = 'US1234567B2'
URL = 'https://patentimages.storage.googleapis.com/aa/00/ff/0123456789abcd/US1234567.pdf'


def linked(key, kind):
    result = synthetic(key, kind)
    if kind == 'pdf':
        return result
    return sources.Download(result.data + f'<a itemprop="pdfLink" href="{URL}"></a>'.encode(),
                            result.url, result.at)


def install(reader, monkeypatch):
    reader.fetch = Mock(side_effect=linked)
    reader.google_fetch = Mock(return_value=sources.Download(ED.encode(), URL, 'fixture'))
    monkeypatch.setattr(sources, 'verify_google_scan', Mock())


@pytest.mark.parametrize('bad', ['http:', 'https://localhost/', 'https://patentimages.storage.googleapis.com@localhost/',
                                  URL+'?x', URL+'#x', URL.replace('/aa/', '/../'),
                                  URL.replace('1234567', '1234568'), URL.replace('.pdf', 'B1.pdf'),
                                  URL.replace('.com/', '.com.evil/'), URL.replace('/ff/', '/%2e/'),
                                  URL.replace('.com/', '.com:443/')])
def test_reject_untrusted_target(bad, monkeypatch):
    monkeypatch.setattr(httpx, 'stream', Mock(side_effect=AssertionError))
    with pytest.raises(ValueError):
        sources.download_google(bad, ED)
    assert sources.google_pdf_url(linked(ED, 'html').data +
                                  f'<meta name="citation_pdf_url" content="{bad}">'.encode(), ED) is None


@pytest.mark.parametrize('private', [False, True])
def test_first_choice_cache_and_private(reader, monkeypatch, private):
    install(reader, monkeypatch)
    active = PrivateReader(reader) if private else reader
    charges = []
    doc = active.open('US1234567', before_fetch=charges.append)
    assert charges == [2] and doc['pdf']['url'] == URL
    reader.google_fetch.assert_called_once_with(URL, ED)
    reader.fetch.assert_called_once_with('US1234567', 'html')
    if private:
        assert reader.cache.find(ED) is None
    else:
        assert reader.open(ED)['revision'] == doc['revision']
        assert reader.fetch.call_count == reader.google_fetch.call_count == 1


@pytest.mark.parametrize('issue', ['timeout', 'identity', 'geometry', 'header'])
def test_rejected_candidate_never_offered(reader, monkeypatch, issue):
    install(reader, monkeypatch)
    if issue == 'timeout':
        reader.google_fetch.side_effect = httpx.ReadTimeout('offline')
    elif issue == 'identity':
        reader.google_fetch.return_value = sources.Download(b'US1234568B2', URL, 'fixture')
    elif issue == 'geometry':
        sources.verify_google_scan.side_effect = sources.InvalidPdf()
    else:
        reader.google_fetch.side_effect = sources.UnrecognizedHeader()
    charges = []
    offered = []
    text = early_text.set(lambda *_: None)
    pdf = early_pdf.set(lambda e, sha, data: offered.append(data))
    try:
        doc = reader.open(ED, before_fetch=charges.append)
    finally:
        early_text.reset(text)
        early_pdf.reset(pdf)
    assert charges == [2, 1] and doc['pdf']['url'].endswith('/pdf')
    assert offered == [ED.encode()] and 'preview' not in doc
    assert [c.args[1] for c in reader.fetch.call_args_list] == ['html', 'pdf']


def test_no_link_uses_public_pdf(reader, monkeypatch):
    install(reader, monkeypatch)
    reader.fetch.side_effect = synthetic
    assert reader.open(ED)['pdf']['url'].endswith('/pdf')
    reader.google_fetch.assert_not_called()


def test_double_failure_preserves_text_only(reader, monkeypatch):
    install(reader, monkeypatch)
    reader.fetch.side_effect = [linked(ED, 'html'), OSError()]
    reader.google_fetch.side_effect = sources.UnrecognizedHeader()
    doc = reader.open(ED)
    assert 'text' in doc and 'pdf' not in doc and 'preview' not in doc
    assert doc['errors']['pdf'] == 'OSError'


@pytest.mark.parametrize('limited', [True, False])
def test_hosted_google_and_fallback_budget(pilot, monkeypatch, limited):
    reader, operator, browser, store = pilot
    assert operator.post('/admin/odp', json=dict(action='enable', revision=0)).status_code == 204
    install(reader, monkeypatch)
    store.traffic.fetches.per_browser = 2
    if limited:
        reader.google_fetch.side_effect = OSError()
    response = browser.post('/v1/documents', json=dict(identifier=ED))
    assert response.status_code == (429 if limited else 200)
    reader.fetch.assert_called_once_with(ED, 'html')
    if limited:
        assert reader.cache.find(ED) is None
    else:
        assert response.json()['pdf']['url'] == URL
    assert reader.provider.snapshot()['counts'] == {}


def test_google_pdf_with_secondary_xml(reader, monkeypatch):
    from patent_reader.odp_reader import FallbackReader
    from test_odp_local import provider

    monkeypatch.setattr('patent_reader.odp_local.time.sleep', lambda _: None)
    active = FallbackReader(reader.cache, provider())
    install(active, monkeypatch)
    partial = linked(ED, 'html').data.replace(b'class="claim"', b'class="unknown"')
    active.fetch.return_value = sources.Download(partial, 'https://example.invalid/html', 'fixture')
    active.fetch.side_effect = None
    verify = Mock(wraps=sources.verify_pdf)
    monkeypatch.setattr(sources, 'verify_pdf', verify)
    result = active.open(ED)
    assert 'xml' in result and result['pdf']['url'] == URL
    active.fetch.assert_called_once_with(ED, 'html')
    active.google_fetch.assert_called_once_with(URL, ED)
    assert verify.call_count == 2 and verify.call_args.args[2] == result['metadata']['publication_date']


def test_anonymous_asset_download(monkeypatch):
    response = httpx.Response(200, content=b'fixture', request=httpx.Request('GET', URL))
    from contextlib import nullcontext
    stream = Mock(return_value=nullcontext(response))
    monkeypatch.setattr(httpx, 'stream', stream)
    assert sources.download_google(URL, ED).data == b'fixture'
    assert stream.call_args.args == ('GET', URL)
    assert not stream.call_args.kwargs['trust_env'] and not stream.call_args.kwargs['follow_redirects']


def test_reviewed_editions_stay_on_public_pdf(reader, monkeypatch):
    install(reader, monkeypatch)
    monkeypatch.setattr('patent_reader.service.USPTO_REVIEWS', {ED})
    assert reader.open('US1234567')['pdf']['url'].endswith('/pdf')
    reader.google_fetch.assert_not_called()


@pytest.mark.parametrize('edition,expected', [
    ('US10409358B1', ['html', 'google']),
    ('US20150195767A1', ['html', 'google']),
    ('US20250213434A1', ['html', 'google', 'pdf']),  # mixed image widths
    ('US12500000B2', ['html', 'pdf']),  # no candidate URL
])
def test_saved_open(edition, expected):
    """Real, local-only assets. Verify provenance and derived data on both routes."""
    from pathlib import Path
    from patent_reader import paragraph_labels
    from patent_reader.cache import digest
    from patent_reader.private import MemoryCache
    from patent_reader.service import Reader

    root = Path(os.getenv('GOOGLE_PDF_FIXTURES', 'runs/google'))
    paths = {ext: root / f'{edition}.{ext}' for ext in ('html', 'google', 'uspto')}
    if not all(paths[k].is_file() for k in ('html', 'uspto')) or (
            'google' in expected and not paths['google'].is_file()):
        pytest.skip('Requires local PDF retrieval study')
    calls = []
    charges = []

    def anonymous(key, kind):
        assert key == edition
        calls.append(kind)
        data = paths['html' if kind == 'html' else 'uspto'].read_bytes()
        return sources.Download(data, 'https://offline.invalid/' + kind, 'fixture')

    def google(url, key):
        assert key == edition
        calls.append('google')
        return sources.Download(paths['google'].read_bytes(), url, 'fixture')

    doc = Reader(MemoryCache(), anonymous, google_fetch=google).open(edition, before_fetch=charges.append)
    if expected == ['html', 'pdf']:
        assert sorted(calls) == expected  # concurrent requests may start in either order
    else:
        assert calls == expected
    assert charges == ([2, 1] if len(expected) == 3 else [2])
    chosen = 'google' if calls[-1] == 'google' else 'uspto'
    assert doc['pdf']['sha256'] == digest(paths[chosen].read_bytes())
    if chosen == 'google':
        baseline = sources.sheets(paths['uspto'].read_bytes())[0]
        assert [(s['page'], s['printed'], s['sha256']) for s in doc['drawings']['sheets']] == [
            (s['page'], s['printed'], digest(s['data'])) for s in baseline]
        if edition.endswith('A1'):
            labels = paragraph_labels.scan(paths['uspto'])
            assert labels and paragraph_labels.scan(paths['google']) == labels


@pytest.mark.parametrize('identifier,public', [
    ('12,369,502 B2', False), ('12,369,503', True), ('US12369504B1', True),
    ('2025/0241214', False), ('US20250241217A1', False), ('2025/0241218', True),
    ('https://patents.google.com/patent/US20250241218A1/en', True),
    ('US20260000001A1', True), ('US20240000001A9', False), ('US1A', True),
])
def test_adaptive_number_ranges(identifier, public):
    assert prefer_public_pdf(sources.identifier(identifier)) is public


@pytest.mark.parametrize('edition,public', [
    ('US12369502B2', False), ('US12369503B2', True),
    ('US20250241214A1', False), ('US20250241218A1', True),
])
@pytest.mark.parametrize('private', [False, True])
def test_adaptive_cold_open(reader, monkeypatch, edition, public, private):
    # Synthetic link on both sides, including where the live survey found none.
    number = sources.number(edition)
    url = URL.replace(ED[:-2], number)
    overlap = Barrier(2, timeout=3)
    charges = []

    def fetch(key, kind):
        assert charges == [2]
        if public:
            overlap.wait()
        result = synthetic(edition, kind)
        if kind == 'html':
            data = result.data + f'<a itemprop="pdfLink" href="{url}"></a>'.encode()
            return sources.Download(data, result.url, result.at)
        assert public
        return result

    monkeypatch.setattr(sources, 'verify_google_scan', Mock())
    reader.fetch = Mock(side_effect=fetch)
    reader.google_fetch = Mock(return_value=sources.Download(edition.encode(), url, 'fixture'))
    active = PrivateReader(reader) if private else reader
    doc = active.open(number if private else edition, before_fetch=charges.append)
    assert charges == [2] and doc['edition'] == edition
    if public:
        reader.google_fetch.assert_not_called()
        assert reader.fetch.call_count == 2 and doc['pdf']['url'].endswith('/pdf')
    else:
        reader.google_fetch.assert_called_once_with(url, edition)
        assert reader.fetch.call_count == 1 and doc['pdf']['url'] == url
    if private:
        assert reader.cache.find(edition) is None
    else:
        assert reader.open(number, before_fetch=charges.append)['revision'] == doc['revision']
        assert charges == [2]


def test_adaptive_denial_precedes_both_requests(reader, monkeypatch):
    install(reader, monkeypatch)
    reserve = Mock(side_effect=PermissionError)
    with pytest.raises(PermissionError):
        reader.open('US12369503B2', before_fetch=reserve)
    reserve.assert_called_once_with(2)
    reader.fetch.assert_not_called()
    reader.google_fetch.assert_not_called()


@pytest.mark.parametrize('previous_public', [True, False])
def test_changed_preference_preserves_cached_pdf(reader, monkeypatch, previous_public):
    install(reader, monkeypatch)
    if previous_public:
        # Simulate a public-only release without changing the synthetic HTML.
        reader.google_fetch = None
    first = reader.open(ED)
    assert first['pdf']['url'].endswith('/pdf') == previous_public
    monkeypatch.setattr('patent_reader.service.prefer_public_pdf', lambda _: not previous_public)
    reader.fetch = Mock(side_effect=AssertionError)
    reader.google_fetch = Mock(side_effect=AssertionError)
    charges = []
    second = reader.open(sources.number(ED), before_fetch=charges.append)
    assert second['revision'] == first['revision'] and second['pdf'] == first['pdf']
    assert charges == []
    reader.fetch.assert_not_called()
    reader.google_fetch.assert_not_called()


@pytest.mark.parametrize('failure', [False, True])
def test_cached_text_recovers_selected_pdf_without_refetching_html(reader, monkeypatch, failure):
    install(reader, monkeypatch)
    reader.google_fetch.side_effect = OSError()
    reader.fetch.side_effect = [linked(ED, 'html'), OSError()]
    partial = reader.open(ED)
    assert 'pdf' not in partial
    reader.fetch.side_effect = linked
    reader.google_fetch.side_effect = OSError() if failure else None
    charges = []
    doc = reader.open(ED, 'retry', before_fetch=charges.append)
    assert doc['pdf']['url'] == (synthetic(ED, 'pdf').url if failure else URL)
    assert charges == ([1, 1] if failure else [1])
    assert reader.cache.find(ED, partial['revision'])['text']['sha256'] == doc['text']['sha256']
    assert reader.google_fetch.call_count == 2
    assert [call.args[1] for call in reader.fetch.call_args_list].count('html') == 1


def test_hosted_disconnect_after_rejected_scan_is_metered(pilot, monkeypatch):
    reader, operator, browser, store = pilot
    assert operator.post('/admin/odp', json=dict(action='enable', revision=0)).status_code == 204
    install(reader, monkeypatch)
    reader.google_fetch.side_effect = sources.InvalidPdf()
    reader.fetch.side_effect = [linked(ED, 'html'), httpx.RemoteProtocolError('closed'), synthetic(ED, 'pdf')]
    store.traffic.fetches.per_browser = 4
    response = browser.post('/v1/documents', json=dict(identifier=ED))
    assert response.status_code == 200 and response.json()['pdf']['url'].endswith('/pdf')
    assert reader.fetch.call_count == 3
    assert reader.provider.snapshot()['counts'] == {}


def test_saved_chemistry_report_recovers_all_reviewed_links(tmp_path):
    from pathlib import Path
    from patent_reader import chemistry
    from patent_reader.cache import Cache, digest
    from patent_reader.service import Reader

    root = Path(os.getenv('GOOGLE_PDF_FIXTURES', 'runs/google'))
    edition = 'US11597701B2'
    if not os.getenv('CHEMISTRY_REPORT') or not (root / (edition + '.google')).is_file():
        pytest.skip('Requires local report HTML and saved PDF pair')
    source = Path(os.environ['CHEMISTRY_REPORT']).read_bytes()
    assert digest(source) == 'fa69bc71e9c6f2d0b6e522ab1bed9d238c7ca7534e09ace25a09e17a8ed7d660'
    google = (root / (edition + '.google')).read_bytes()
    public = (root / (edition + '.uspto')).read_bytes()
    cache = Cache(tmp_path)
    url = sources.google_pdf_url(source, edition)
    calls = []

    def offline(key, kind):
        calls.append(kind)
        if kind == 'pdf':
            raise OSError('offline interruption')
        return sources.Download(source, 'https://example.invalid/html', 'fixture')

    # Simulate the previous reader retaining usable HTML after losing the PDF.
    old = Reader(cache, offline).open(edition)
    assert 'pdf' not in old
    transport = Mock(return_value=sources.Download(google, url, 'fixture'))
    active = Reader(cache, offline, google_fetch=transport)
    charges = []
    doc = active.open(edition, before_fetch=charges.append)
    assert charges == [1] and sorted(calls) == ['html', 'pdf']
    assert doc['pdf']['sha256'] == digest(google) and doc['pdf']['url'] == url
    assert doc['text']['warnings'] == ['chemical_image_reference']
    assert doc['status']['drawings'] == 'confirmed_absent'
    assert cache.find(edition, old['revision'])['html'] == doc['html']
    assert active.open(edition)['revision'] == doc['revision']
    transport.assert_called_once_with(url, edition)
    expected = {'EMI-C00385': 201, 'EMI-C00386': 201, 'EMI-C00387': 202, 'EMI-C00388': 203,
                'CUSTOM-CHARACTER-00015': 202, 'CUSTOM-CHARACTER-00016': 203}

    claims_only = expected.copy()
    expected.update({'EMI-C00002': 3, 'EMI-C00003': 7, 'EMI-C00004': 7, 'EMI-C00005': 7,
                     'EMI-C00006': 7, 'EMI-C00007': 8, 'EMI-C00008': 9, 'EMI-C00009': 9})
    for i, page in enumerate((24, 49, 49, 50, 50, 56, 56, 57, 57, 70, 186, 187, 188, 191), 1):
        expected[f'CUSTOM-CHARACTER-{i:05d}'] = page

    def links(data, pdf):
        entries = chemistry.catalog(data, edition, digest(pdf))
        return {token: a.page for token, a in entries.items() if a.page}

    assert len(chemistry.catalog(source, edition, digest(google))) == 403
    for pdf in (public, google):
        assert links(source, pdf) == expected
        assert links((root / (edition + '.html')).read_bytes(), pdf) == expected
    modified = source.replace(b'itemprop="description" itemscope>', b'itemprop="description" itemscope>edit', 1)
    assert links(modified, google) == claims_only
    duplicate = source + b'<div id="CUSTOM-CHARACTER-00001"></div>'
    assert 'CUSTOM-CHARACTER-00001' not in links(duplicate, google)
    assert not links(source, google + b'changed')
    changed = source.replace(b'itemprop="claims" itemscope>', b'itemprop="claims" itemscope>altered', 1)
    assert changed != source and not links(changed, google)
    assert not links(source + b'<div id="EMI-C00385"></div>', google)


@pytest.mark.parametrize('mode', ['open', 'retry'])
def test_hosted_recover_missing_pdf_from_cached_html(pilot, monkeypatch, mode):
    reader, operator, browser, store = pilot
    assert operator.post('/admin/odp', json=dict(action='enable', revision=0)).status_code == 204
    install(reader, monkeypatch)
    reader.google_fetch.side_effect = OSError()
    reader.fetch.side_effect = [linked(ED, 'html'), OSError()]
    first = browser.post('/v1/documents', json=dict(identifier=ED)).json()
    assert first['status']['pdf'] == 'missing'
    reader.google_fetch.side_effect = None
    reader.fetch.side_effect = AssertionError('must not refetch text or the failed public PDF')
    before = len(store.traffic.fetches.events)
    recovered = browser.post('/v1/documents', json=dict(identifier=ED, mode=mode)).json()
    assert recovered['pdf']['url'] == URL
    assert first['text']['sha256'] == recovered['text']['sha256']
    assert len(store.traffic.fetches.events) == before + 1
    assert reader.provider.snapshot()['counts'] == {}
