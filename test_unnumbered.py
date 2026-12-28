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
    images, warning, absent = sources.sheets(pdf)
    assert not images and warning and not absent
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


def assert_text_preserved(cache, old, current):
    """The saved reports predate printed-labels-4. Compare all content across versions."""
    import json

    before = json.loads(cache.read(old['text']['sha256']))
    after = json.loads(cache.read(current['text']['sha256']))
    assert before.pop('revision') == old['text']['version']
    assert after.pop('revision') == current['text']['version']
    assert before == after
    assert current['text']['warnings'] == old['text']['warnings']


# Second, independent capture of the same publication from the stale local worker.
REPORTED = 'bcb43d2ed4a6e1053ffe1fc169202d4e5d6b9ded3821219b79fc8869847e35d5'
SNAPSHOT = ROOT / REPORTED


@pytest.mark.skipif(not (SNAPSHOT / 'manifest.json').exists(), reason='Requires saved local bug report snapshot')
def test_reported_revision_upgrades_without_refresh(tmp_path: Path) -> None:
    import json

    manifest = (SNAPSHOT / 'manifest.json').read_bytes()
    assert digest(manifest) == REPORTED
    old = json.loads(manifest)
    assert old['edition'] == EDITION
    assert old['html']['sha256'] == 'a1f661e87206c086d297c1cab453138935a424c1d153d06f62ad68c020b7dcb8'
    assert old['pdf']['sha256'] == 'c8abf07fd5170c174b0c55e85cce6b6962ce5c154be52694c966d375e18b5ffe'
    cache = Cache(tmp_path)
    for kind in ('html', 'pdf', 'text'):
        key = old[kind]['sha256']
        assert cache.put((SNAPSHOT / key).read_bytes()) == key
    assert cache.publish(old) == REPORTED
    reader = Reader(cache, Mock(side_effect=AssertionError), offline=True)
    assert reader.status(old)['drawings'] == 'review'
    assert not old['drawings']['sheets'] and old['drawings']['warning']
    assert reprocess.rebuild(reader, EDITION) == 'updated'
    current = cache.find(EDITION)
    assert reader.status(current)['drawings'] == 'ready'
    sheet, = current['drawings']['sheets']
    assert sheet['page'] == 2 and sheet['printed'] is None
    assert [hit['label'] for hit in unnumbered.figures.detect(cache.read(sheet['sha256']))] == ['1', '2']
    for kind in ('html', 'pdf', 'metadata'):
        assert current[kind] == old[kind]
    assert_text_preserved(cache, old, current)
    assert cache.find(EDITION, REPORTED)['drawings'] == old['drawings']
    assert reprocess.rebuild(reader, EDITION) == 'unchanged'
    reader.fetch.assert_not_called()


# Synthetic markup for a singular introduction followed by one numbered description.
def test_singular_introduction_does_not_mask_extra_figures():
    source = b'''<description-of-drawings><heading>Brief description of the figure</heading>
    <li><div>The accompanying FIGURE illustrates the example.</div></li>
    <li><div><figref>FIG. <b>1</b></figref> shows examples 1a and 1b.</div></li></description-of-drawings>'''
    assert unnumbered.described_figures(source) == ['1']
    for conflict in (b'Figure 2', b'Figures', b'Sheet two', b'<figref>FIG. 2</figref>'):
        assert not unnumbered.described_figures(source.replace(b'the example', conflict))
    assert not unnumbered.described_figures(source.replace(b'1', b'2'))
    assert not unnumbered.described_figures(source.replace(b'shows', b'and Fig. 2 show'))
    assert not unnumbered.described_figures(source.replace(b'shows', b'and 2 show'))


def test_us20260363976a1_saved_revision(tmp_path):
    import json

    edition = 'US20260363976A1'
    revision = 'c787bb27d7095bac0f69369b820d7b7a68320a6de0e50d6a1ca731644a214409'
    snapshot = Path('runs') / edition / revision
    if not (snapshot / 'manifest.json').exists():
        pytest.skip('Requires the private saved revision')
    old = json.loads((snapshot / 'manifest.json').read_bytes())
    cache = Cache(tmp_path)
    sheet, = old['drawings']['sheets']
    for artifact in (old['html'], old['text'], old['pdf'], sheet):
        key = artifact['sha256']
        assert cache.put((snapshot / key).read_bytes()) == key
    assert cache.publish(old) == revision
    reader = Reader(cache, Mock(side_effect=AssertionError), offline=True)
    assert reader.status(old)['drawings'] == 'review'
    opened = reader.open(edition, mode='cached')
    assert opened['complete'] and opened['status']['drawings'] == 'ready'
    new = cache.find(edition)
    assert reader.status(new)['drawings'] == 'ready'
    assert new['drawings']['sheets'] == [sheet]
    assert sheet['page'] == 2 and sheet['printed'] is None
    assert not new['drawings']['warning']
    for kind in ('html', 'pdf', 'metadata'):
        assert new[kind] == old[kind]
    assert_text_preserved(cache, old, new)
    assert cache.find(edition, revision)['drawings'] == old['drawings']
    assert reprocess.rebuild(reader, edition) == 'unchanged'
    reader.fetch.assert_not_called()


def test_unlabelled_diagram_requires_matching_source_inventory(tmp_path, monkeypatch):
    from PIL import ImageDraw
    page = tmp_path/'synthetic.pbm'
    scan = Image.new('1', (2560, 3300), 1)
    ImageDraw.Draw(scan).rectangle((700, 800, 1600, 2200), fill=0)
    scan.save(page)
    monkeypatch.setattr(unnumbered.paragraph_labels, 'HEADER_FONT', page)
    monkeypatch.setattr(unnumbered.paragraph_labels, 'page_labels', lambda _: ['[0001]', '[0002]'])
    monkeypatch.setattr(unnumbered, 'read_band', lambda *_: HEADER)
    monkeypatch.setattr(unnumbered.figures, 'detect', lambda _: [])
    source = b'''<dd itemprop="publicationNumber">US20250213434A1</dd>
    <div itemprop="images"><img src="US20250213434A1-20250703-D00000.png">
    <img src="US20250213434A1-20250703-D00001.png"></div>
    <description-of-drawings><li>The accompanying drawings constituting a part of this example</li>
    <li><div><figref>FIG. 1</figref> shows a diagram</div></li></description-of-drawings>
    <figref>FIG. 1</figref>'''
    assert unnumbered.verify(page, page, EDITION, '2025-07-03', source)
    for old, new in [(b'D00001', b'D00002'), (b' shows', b' and 2 show'),
                     (b'a part', b'2 sheets'), (b'FIG. 1</figref> shows', b'FIG. 3</figref> shows')]:
        assert not unnumbered.verify(page, page, EDITION, '2025-07-03', source.replace(old, new))
