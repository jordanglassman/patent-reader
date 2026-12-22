"""Reviewed claim boundary in the December 3 publication, PDF page 29."""
from pathlib import Path
from unittest.mock import Mock

import pytest

from patent_reader import google_html, reprocess
from patent_reader.cache import Cache, digest
from patent_reader.service import DRAWING_VERSION, Reader

EDITION = 'US20260386463A1'
REVISION = '37dd0afc50e6e10f0849c6435127fa478d47be1a039cee31c6e4932ee14a826d'


def test_unreviewed_inline_marker_stays_inside_claim() -> None:
    # Synthetic gap. Bold numbers alone are insufficient evidence.
    raw = b'''<dd itemprop="publicationNumber">US0A</dd>
    <section itemprop="claims"><div itemprop="content">
    <div class="claim" num="1">1. A <b>2</b>. B</div>
    <div class="claim" num="3">3. C</div></div></section>'''
    doc = google_html.normalize(raw, 'US0A')
    assert [c.label for c in doc.walk('claim')] == ['1', '3']
    assert 'claim_sequence_conflict' in {d.code for d in doc.diagnostics}


def test_saved_inline_claim(tmp_path: Path) -> None:
    root = Path('runs/m3-pair')
    if not (root / 'index.sqlite3').exists():
        pytest.skip('Requires the original saved publication')
    saved = Cache(root)
    record = saved.find(EDITION, REVISION)
    if not record:
        pytest.skip('Requires reported revision')
    cache = Cache(tmp_path)
    for obj in [record['html'], record['pdf'], record['text'], *record['drawings']['sheets']]:
        key = obj['sha256']
        assert cache.put(saved.read(key)) == key
    assert cache.publish({k: v for k, v in record.items() if k != 'revision'}) == REVISION
    raw = cache.read(record['html']['sha256'])
    pdf = record['pdf']['sha256']
    original = google_html.normalize(raw, EDITION)
    assert digest(original.serialize().encode()) == record['text']['sha256']
    assert original.diagnostics[0].code == 'claim_sequence_conflict'
    for data, key in [(raw, None), (raw, '0' * 64), (raw + b' ', pdf)]:
        other = google_html.normalize(data, EDITION, pdf_sha256=key)
        assert len(list(other.walk('claim'))) == 19
        assert [d.code for d in other.diagnostics] == ['claim_sequence_conflict']
    doc = google_html.normalize(raw, EDITION, pdf_sha256=pdf)
    assert list(doc.walk('text')) == list(original.walk('text'))
    assert doc.sections[:-1] == original.sections[:-1]
    assert doc.sections[-1].attributes['declared_count'] == '19'
    claims = list(doc.walk('claim'))
    assert [int(c.label) for c in claims] == list(range(1, 21))
    assert claims[2].content().strip().endswith('retrofit BEM')
    assert claims[3].content().strip() == '4. The method of claim 1, wherein the calibrated BEM is a Holistic Energy Model.'
    assert next(claims[3].walk('bold')).content() == '4'
    assert next(claims[3].walk('claim_reference')).attributes['idref'] == 'CLM-00001'
    assert claims[3].attributes['pdf_page'] == '29'
    assert len(set(n.id for n in doc.walk())) == len(list(doc.walk()))
    reader = Reader(cache, Mock(side_effect=AssertionError), offline=True)
    assert reprocess.rebuild(reader, EDITION) == 'updated'
    new = cache.find(EDITION)
    assert new['text']['warnings'] == ['inline_claim_boundary']
    assert cache.read(new['text']['sha256']) == doc.serialize().encode()
    assert all(new[k] == record[k] for k in ('metadata', 'html', 'pdf'))
    # Only the processor prefix changes on this pinned drawing revision.
    previous, signature = record['drawings']['version'].split(':', 1)
    assert previous == 'scanned-pages-1'
    assert new['drawings'] == dict(record['drawings'], version=f'{DRAWING_VERSION}:{signature}')
    assert cache.find(EDITION, REVISION) == record
    assert reprocess.rebuild(reader, EDITION) == 'unchanged'
    reader.fetch.assert_not_called()
