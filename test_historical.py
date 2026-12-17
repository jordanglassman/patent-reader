"""Reviewed 1935 drawing-first scan and structured description regressions."""
import json
from pathlib import Path

import pytest

from patent_reader import historical, sources
from patent_reader.cache import Cache
from patent_reader.google_html import normalize
from patent_reader.replay import Snapshot
from patent_reader.service import Reader

ROOT = Path('runs/20261212T193126Z')
SAVED = Path('runs/m3-pair')
REVISION = 'f225b1f2f274e6c48bb0dab30cd797f6a90ad8c9c6c63740c8073a3acbf43f5f'
ED = 'US2000000A'


@pytest.fixture
def snapshot():
    if not (ROOT/ED/'uspto.pdf').exists():
        pytest.skip('Requires original public snapshot')
    return Snapshot(ROOT, Path('evidence/2026-12-12'))


def test_reviewed_drawing_first_identity(snapshot):
    pdf = snapshot(ED, 'pdf').data
    assert sources.verify_pdf(pdf, ED, '1935-04-30') == ED
    assert sources.verify_pdf(pdf, 'US2000000') == ED
    for edition, date in [('US2000001A', historical.DATE), ('US2000000B1', historical.DATE),
                          (ED, '1935-05-01')]:
        with pytest.raises(ValueError):
            sources.verify_pdf(pdf, edition, date)
    with pytest.raises(ValueError):
        sources.verify_pdf(pdf+b'\n', ED, historical.DATE)


def test_reviewed_claims_preserve_all_runs(snapshot):
    raw = snapshot(ED, 'html').data
    original = normalize(raw, ED)
    doc = normalize(raw, ED, pdf_sha256=historical.PDF)
    assert doc.revision != original.revision
    assert [s.kind for s in doc.sections] == ['description', 'claims']
    assert ''.join(s.content() for s in doc.sections) == original.sections[0].content()
    paragraphs = list(original.walk('paragraph'))
    claims = list(doc.walk('claim'))
    assert [c.label for c in claims] == ['1', '2', '3']
    assert [c.content() for c in claims] == [
        paragraphs[-5].content(), paragraphs[-4].content()+'\n'+paragraphs[-3].content(),
        paragraphs[-2].content()]
    assert [(d.code, d.location) for d in doc.diagnostics] == [
        ('incomplete_claim', claims[1].source_path), ('historical_transcription', doc.sections[0].source_path)]
    for data, pdf in [(raw, None), (raw, '0'*64), (raw+b' ', historical.PDF)]:
        other = normalize(data, ED, pdf_sha256=pdf)
        assert not list(other.walk('claim'))
        assert [d.location for d in other.diagnostics if d.code == 'missing_section'] == ['abstract', 'claims']


def test_replay_saved_revision(tmp_path, snapshot):
    if not (SAVED/'index.sqlite3').exists():
        pytest.skip('Requires saved warning revision')
    saved = Cache(SAVED)
    record = saved.find(ED, REVISION)
    if not record:
        pytest.skip('Requires saved warning revision')
    cache = Cache(tmp_path)
    for artifact in ('html', 'text'):
        cache.put(saved.read(record[artifact]['sha256']))
    assert 'pdf' not in record
    assert {d['location'] for d in json.loads(cache.read(record['text']['sha256']))['diagnostics']} == {'abstract', 'claims'}
    record.pop('revision')
    assert cache.publish(record) == REVISION

    def fetch(key, kind):
        assert (key, kind) == (ED, 'pdf')
        return snapshot(key, kind)

    opened = Reader(cache, fetch).open(ED)
    assert opened['html'] == record['html']
    assert opened['status'] == dict(text='review', metadata='ready', pdf='ready', drawings='ready')
    assert opened['pdf']['sha256'] == historical.PDF
    assert opened['text']['warnings'] == ['historical_transcription', 'incomplete_claim']
    assert [s['page'] for s in opened['drawings']['sheets']] == [1]
    assert cache.read(opened['drawings']['sheets'][0]['sha256']).startswith(b'\x89PNG')
    assert Reader(cache, offline=True).open(ED) == opened
    assert cache.find(ED, REVISION)['text'] == record['text']


@pytest.mark.parametrize('edition', ['US1A', 'US1000000A', 'US3000000A', 'US4000000A', 'US5000000A'])
def test_unrecognized_scan_preview_is_isolated(tmp_path, snapshot, edition):
    from test_api import LocalClient, request
    cache = Cache(tmp_path)
    api = LocalClient(Reader(cache, snapshot))
    result = request(api, edition).json()
    assert result['errors']['pdf'] == 'UnrecognizedHeader'
    assert result['metadata']['publication_date']
    assert 'pdf' not in result and 'drawings' not in result
    assert not result['complete'] and result['status']['pdf'] == 'missing'
    assert result['status']['text'] != 'missing'
    preview = result['preview']['href']
    assert api.get(preview).content == snapshot(edition, 'pdf').data
    base = preview.removesuffix('preview')
    for route in ('pdf', 'pdf/pages/1', 'folio', 'representative', 'figures/1', 'sheet-1'):
        assert api.get(base + route).status_code == 404
    if edition == 'US1000000A':
        assert api.get(preview + '/pages/1').content.startswith(b'\x89PNG')
    offline = LocalClient(Reader(cache, offline=True))
    assert request(offline, edition, 'cached').json() == result


def test_conflict_and_invalid_pdf_are_never_previewed(tmp_path, snapshot):
    from patent_reader.sources import Download
    for n, (data, reason) in enumerate([(snapshot(ED, 'pdf').data, 'ConflictingEdition'),
                                        (b'not a PDF', 'InvalidPdf')]):
        def fetch(key, kind):
            if kind == 'html':
                return snapshot(key, kind)
            return Download(data, 'https://example.invalid/', 'synthetic')
        reader = Reader(Cache(tmp_path / str(n)), fetch)
        result = reader.open('US3000000A')
        assert result['errors']['pdf'] == reason
        assert 'text' in result and 'pdf' not in result and 'preview' not in result
        assert reader.open('US3000000A', 'cached')['errors']['pdf'] == reason
