"""Synthetic evidence checks and opt-in replay of the reported publication."""
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

from PIL import Image
import pytest

from drawings import inspect_scans
from patent_reader import reprocess, sources, unnumbered
from patent_reader.cache import Cache, digest
from patent_reader.service import Reader

EDITION = 'US20250213434A1'
PDF = 'cd4a780fbe6e4b81918453f3c7df137775f318138757d85ac37c34e0fbe81e0b'
HTML = 'ae719ac96f0bd7bf41a48d97e73053afffd6c794866b5de2bdbdff40924dafa4'
ROOT = Path('runs') / EDITION
HEADER = b'Patent Application Publication Jul. 3, 2025 US 2025/0213434 Al'
# Synthetic markup with the two reviewed figure references.
DESCRIPTIONS = b'''<description-of-drawings>
<li><div><figref>FIG. <b>1</b></figref></div></li>
<li><div><figref>FIG. <b>2</b></figref></div></li></description-of-drawings>'''


def test_single_sheet_requires_independent_evidence(tmp_path, monkeypatch):
    page = tmp_path / 'synthetic.pbm'
    Image.new('1', (200, 300), 0).save(page)
    monkeypatch.setattr(unnumbered.paragraph_labels, 'HEADER_FONT', page)
    boundary = Mock(return_value=['[0001]', '[0002]'])
    monkeypatch.setattr(unnumbered.paragraph_labels, 'page_labels', boundary)
    header = Mock(return_value=HEADER)
    monkeypatch.setattr(unnumbered, 'read_band', header)
    labels = Mock(return_value=[{'label': '1'}, {'label': '2'}])
    monkeypatch.setattr(unnumbered.figures, 'detect', labels)

    def check(source=DESCRIPTIONS):
        return unnumbered.verify(page, page, EDITION, '2025-07-03', source)

    assert check()
    assert not check(b'<html/>')
    assert not check(DESCRIPTIONS.replace(b'2', b'3'))
    for conflict in (b' Sheet 1 of 2', b' unreadable'):
        header.return_value = HEADER.replace(b' US', conflict + b' US')
        assert not check()
    header.return_value = HEADER.replace(b'3434', b'3435')
    assert not check()
    header.return_value = HEADER.replace(b'Jul. 3', b'Jul. 4')
    assert not check()
    header.return_value = HEADER
    boundary.return_value = ['[0002]', '[0003]']
    assert not check()
    boundary.return_value = ['[0001]', '[0002]']
    labels.return_value = [{'label': '1'}]
    assert not check()


def test_dense_page_and_conflicting_sheet_counts(tmp_path, monkeypatch):
    page = tmp_path / 'dense.pbm'
    Image.new('1', (200, 300), 0).save(page)
    monkeypatch.setattr('drawings.label', lambda image: None)
    verify = Mock(return_value=True)
    result = inspect_scans([page]*3, page, tmp_path/'verified', verify_single=verify)
    assert not result['warning']
    assert [(s['page'], s['printed']) for s in result['sheets']] == [(2, None)]
    verify.side_effect = OSError
    result = inspect_scans([page]*3, page, tmp_path/'failed', verify_single=verify)
    assert result['warning'] and not result['sheets']
    monkeypatch.setattr('drawings.label', Mock(side_effect=[None, [1, 2], None]))
    verify.reset_mock()
    result = inspect_scans([page]*3, page, tmp_path/'conflict', verify_single=verify)
    assert result['warning']
    verify.assert_not_called()


@pytest.mark.skipif(not (ROOT/PDF).exists() or not (ROOT/HTML).exists(),
                    reason='Requires the two original cached inputs')
def test_us20250213434a1_offline_upgrade(tmp_path):
    pdf, source = (ROOT/PDF).read_bytes(), (ROOT/HTML).read_bytes()
    assert digest(pdf) == PDF and digest(source) == HTML
    images, warning = sources.sheets(pdf)
    assert not images and warning
    cache = Cache(tmp_path)
    edition, metadata = sources.inspect_html(source, EDITION)
    assert edition == EDITION
    old = cache.publish(dict(edition=EDITION, number=sources.number(EDITION), metadata=metadata,
        pdf=dict(sha256=cache.put(pdf)), html=dict(sha256=cache.put(source)),
        drawings=dict(version='scanned-pages-1:9e66c25e20868756bf12eb24a520a4552727c9cd108f577f7ae33e3c0110e39c:'
                      + PDF + ':paragraph-boundary-1', sheets=[], warning=warning)))
    reader = Reader(cache, Mock(side_effect=AssertionError), offline=True)
    assert reprocess.rebuild(reader, EDITION) == 'updated'
    doc = reader.open(EDITION)
    assert doc['complete'] and doc['status']['drawings'] == 'ready'
    sheet, = doc['drawings']['sheets']
    assert sheet['page'] == 2 and sheet['printed'] is None
    png = cache.read(sheet['sha256'])
    assert Image.open(BytesIO(png)).size == (2560, 3300)
    assert [hit['label'] for hit in unnumbered.figures.detect(png)] == ['1', '2']
    assert cache.find(EDITION, old)['drawings']['warning'] == warning
    assert reprocess.rebuild(reader, EDITION) == 'unchanged'
    reader.fetch.assert_not_called()
