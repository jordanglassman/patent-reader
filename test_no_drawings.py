"""Synthetic conflict cases and an independent replay of a reviewed cover."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from drawings import inspect_scans
from patent_reader import no_drawings, service, sources
from patent_reader.cache import Cache, digest

# Synthetic structural fixtures only.
EDITION = 'US1234567B2'
HTML = b'''<dd itemprop="publicationNumber">US1234567B2</dd>
<section itemprop="description">Example</section>
<section itemprop="claims"><span itemprop="count">2</span>
<div class="claim" num="00001">A</div><div class="claim" num="00002">B</div></section>'''


@pytest.mark.parametrize('bad', [
    b'', b'<broken', HTML.replace(b'B2', b'B1'), HTML.replace(b'00002', b'00003'),
    HTML.replace(b'>2<', b'>3<'), HTML.replace(b'Example', b''),
    HTML.replace(b'Example', b'FIG. 1'), HTML.replace(b'Example', b'Figures'),
    HTML + b'<figref/>', HTML + b'<description-of-drawings/>', HTML + b'<div itemprop="images"/>',
])
def test_synthetic_missing_or_conflicting_html(bad: bytes) -> None:
    assert no_drawings.claim_count(HTML, EDITION) == 2
    assert no_drawings.claim_count(bad, EDITION) is None


def test_synthetic_declaration_requires_isolation_and_agreement(monkeypatch) -> None:
    image = Image.new('1', (2560, 3300), 1)
    draw = ImageDraw.Draw(image)
    draw.rectangle((1300, 1700, 2180, 1730), fill=0)
    draw.rectangle((1550, 1825, 1945, 1857), fill=0)
    read = Mock()
    monkeypatch.setattr(no_drawings, 'read_band', read)
    exact = b'2 Claims, No Drawings'
    for bad in (b'No Drawings', b'3 Claims, No Drawings', b'2 Claims, 10 Drawings',
                b'2 Claims, No Drawings except Fig. 1', b'2 Claims, No Drawing Sheets'):
        read.side_effect = [exact, bad]
        assert not no_drawings.declaration(image, 2)
    read.side_effect = [exact, exact]
    assert no_drawings.declaration(image, 2)
    draw.rectangle((1300, 1790, 2180, 1820), fill=0)
    assert not no_drawings.declaration(image, 2)


def test_synthetic_candidates_and_ocr_failure_keep_warning(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / 'synthetic.pbm'
    Image.new('1', (200, 300), 0).save(path)
    monkeypatch.setattr('drawings.label', lambda image: None)
    check = Mock(side_effect=OSError)
    result = inspect_scans([path, path], path, tmp_path/'failed', verify_absent=check)
    assert result['warning'] and not result.get('confirmed_absent')
    check.assert_called_once()
    check.reset_mock()
    monkeypatch.setattr('drawings.label', Mock(side_effect=[None, [1, 2]]))
    result = inspect_scans([path, path], path, tmp_path/'conflict', verify_absent=check)
    assert result['warning'] and len(result['sheets']) == 1
    check.assert_not_called()
    monkeypatch.setattr('drawings.label', lambda image: None)
    monkeypatch.setattr('drawings.density', Mock(side_effect=[10, 5]))
    monkeypatch.setattr('patent_reader.paragraph_labels.page_labels', lambda image: [])
    result = inspect_scans([path, path], path, tmp_path/'sparse', verify_absent=check)
    assert result['warning'] and result['sheets'][0]['page'] == 2
    # Without sheet labels, the full-sequence verifier may inspect sparse
    # candidates. Its failure must leave the original candidate intact.
    check.assert_called_once()


def test_synthetic_identity_and_page_sequence(tmp_path: Path, monkeypatch) -> None:
    scan = tmp_path / 'synthetic.pbm'
    Image.new('1', (2560, 3300), 1).save(scan)
    scans = [scan] * 3
    monkeypatch.setattr(no_drawings, 'declaration', lambda image, count: True)
    read = Mock(return_value=b'US 1,234,567 B2')
    monkeypatch.setattr(no_drawings, 'read_band', read)
    header = Mock(side_effect=[1, 3])
    monkeypatch.setattr(no_drawings.folio_headers, 'header', header)
    assert no_drawings.verify(scans, edition=EDITION, source=HTML)
    for pair in ([3, 1], [1, 5], [1, None], [1, 1]):
        header.side_effect = pair
        assert not no_drawings.verify(scans, edition=EDITION, source=HTML)
    read.return_value = b'US 1,234,568 B2'
    with pytest.raises(sources.ConflictingEdition):
        no_drawings.verify(scans, edition=EDITION, source=HTML)
    assert not no_drawings.verify(scans[:1], edition=EDITION, source=HTML)
    assert not no_drawings.verify(scans, edition='US1234567A', source=HTML)


# Reviewed real inputs. Disable the manual exception to exercise recognition.
ROOT = Path('runs/m3-pair/objects')
PDF = '40a4583aedb8ff3fc2ec930ba3f481224bdbae8c953d3b1ff2f1162b03fc7693'
SOURCE = '792dd64195fe0c3e8d438989b31d2efa92d2f4e3ee0b4d77efd7b5f406effead'


@pytest.mark.skipif(not (ROOT/PDF).exists() or not (ROOT/SOURCE).exists(),
                    reason='requires reviewed US7067468B2 snapshot')
def test_real_grant_without_manual_exception(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(service, 'NO_SHEETS', {})
    pdf, source = (ROOT/PDF).read_bytes(), (ROOT/SOURCE).read_bytes()
    assert digest(pdf) == PDF and digest(source) == SOURCE
    cache = Cache(tmp_path)
    edition, metadata = sources.inspect_html(source, 'US7067468B2')
    record = dict(edition=edition, number=sources.number(edition), metadata=metadata,
                  pdf=dict(sha256=cache.put(pdf)), html=dict(sha256=cache.put(source)))
    cache.publish(record)
    reader = service.Reader(cache, Mock(side_effect=AssertionError), offline=True)
    doc = reader.open(edition)
    assert doc['status']['drawings'] == 'confirmed_absent'
    assert no_drawings.VERSION in doc['drawings']['version']
    assert not doc['drawings']['warning'] and not doc['drawings']['sheets']
    assert reader.open(edition) == doc
    # Synthetic conflicts against the reviewed inputs must invalidate the decision.
    changed = cache.find(edition)
    changed.pop('revision')
    changed['html']['sha256'] = cache.put(source + b'<figref/>')
    cache.publish(changed)
    assert reader.open(edition)['status']['drawings'] == 'review'
    monkeypatch.setattr(no_drawings.folio_headers, 'header', Mock(side_effect=[1, 3, None]))
    record['drawings'] = doc['drawings']
    monkeypatch.setattr(no_drawings, 'VERSION', 'changed')
    cache.publish(record)
    assert reader.open(edition)['status']['drawings'] == 'review'
    reader.fetch.assert_not_called()


def test_synthetic_front_matter_must_match_number_and_page(tmp_path, monkeypatch):
    scan = tmp_path/'page.pbm'
    Image.new('1', (2560, 3300), 1).save(scan)
    for band, expected in [(b'US 1,234,567 B2\nPage 2', True),
                           (b'US 1,234,568 B2\nPage 2', False),
                           (b'US 1,234,567 B2\nPage 3', False),
                           (b'US 1,234,567 B2\nSheet 2', False)]:
        monkeypatch.setattr(no_drawings.folio_headers, 'header', Mock(side_effect=[None, 1]))
        monkeypatch.setattr(no_drawings, 'read_band', Mock(return_value=band))
        assert no_drawings.grant_pages([scan, scan], EDITION, 2, True) is expected
    monkeypatch.setattr(no_drawings.folio_headers, 'header', lambda _: None)
    assert not no_drawings.grant_pages([scan], EDITION, 2, True)


APP = 'US20200000001A1'


def test_synthetic_application_evidence(tmp_path, monkeypatch):
    scan = tmp_path/'page.pbm'
    image = Image.new('1', (2560, 3300), 1)
    image.save(scan)
    assert no_drawings.printed_page(image) is None
    monkeypatch.setattr(no_drawings, 'read_band', Mock(return_value=b'US 2020/0000001 A1 Jan. 2, 2020'))
    monkeypatch.setattr(no_drawings.paragraph_labels, 'page_labels', lambda _: ['[0001]', '[0002]'])
    for numbers in ([1, 2], [2, 3], [1, 1], [1, 3], [1, None]):
        monkeypatch.setattr(no_drawings, 'printed_page', Mock(side_effect=numbers))
        assert no_drawings.application_pages([scan, scan], APP) == (numbers == [1, 2])
    other = tmp_path/'other.pbm'
    image.putpixel((450, 210), 0)
    image.save(other)
    monkeypatch.setattr(no_drawings, 'printed_page', Mock(side_effect=[1, 2]))
    assert not no_drawings.application_pages([scan, other], APP)
    monkeypatch.setattr(no_drawings, 'printed_page', lambda _: 1)
    monkeypatch.setattr(no_drawings.paragraph_labels, 'page_labels', lambda _: [])
    assert not no_drawings.application_pages([scan], APP)


def test_synthetic_grouped_cancellations_and_drawing_conflict():
    source = HTML.replace(EDITION.encode(), APP.encode()).replace(b'00002">B', b'02-04">02.-04. (canceled)')
    assert no_drawings.claim_count(source, APP) == 2
    process = source.replace(b'Example', b'Drawing (light exposure) was carried out on a resist film.')
    assert no_drawings.claim_count(process, APP) == 2
    assert no_drawings.claim_count(process.replace(b'film.', b'film. See Fig. 2.'), APP) is None
    for bad in [source.replace(b'04. (', b'05. ('), source.replace(b'canceled', b'active'),
                source.replace(b'Example', b'Accompanying drawing'), source + b'<figref/>']:
        assert no_drawings.claim_count(bad, APP) is None


@pytest.mark.skipif(not os.getenv('NO_SHEETS_CACHE'), reason='Requires local nine-edition cache')
@pytest.mark.parametrize('edition,expected', [
    ('US11878977B2', 0), ('US10899736B2', 0), ('US12286443B2', 0),
    ('US20190233392A1', 0), ('US20200369669A1', 0), ('US20240300963A1', 0),
    ('US20260367509A1', 0), ('US20260382516A1', 12), ('US20260358288A1', 3),
])
def test_nine_saved_editions(tmp_path, monkeypatch, edition, expected):
    root = Path(os.environ['NO_SHEETS_CACHE'])
    with closing(sqlite3.connect(f'file:{root}/index.sqlite3?mode=ro', uri=True)) as db:
        row = db.execute('SELECT manifest FROM revisions WHERE edition=? ORDER BY rowid DESC LIMIT 1',
                         (edition,)).fetchone()
    record = json.loads(row[0])
    original = record.pop('drawings')
    cache = Cache(tmp_path)
    for kind in ('html', 'pdf', 'text'):
        key = record[kind]['sha256']
        assert cache.put((root/'objects'/key).read_bytes()) == key
    # Force fresh processing even for already approved drawing sheets.
    record['drawings'] = dict(original, version='outdated')
    before = cache.publish(record)
    monkeypatch.setattr(service, 'NO_SHEETS', {})
    reader = service.Reader(cache, Mock(side_effect=AssertionError), offline=True)
    doc = reader.open(edition, 'cached')
    assert doc['status']['drawings'] == ('ready' if expected else 'confirmed_absent')
    assert not doc['drawings']['warning']
    assert len(doc['drawings']['sheets']) == expected
    saved = cache.find(edition)
    if expected:
        assert saved['drawings']['sheets'] == original['sheets']
    for kind in ('pdf', 'html', 'text', 'metadata'):
        assert saved[kind] == record[kind]
    assert cache.find(edition, before)['drawings'] == record['drawings']
    assert reader.open(edition, 'cached') == doc
    reader.fetch.assert_not_called()


def test_synthetic_linux_rejects_letter_and_ambiguous_glyph(monkeypatch):
    import numpy as np
    masks = no_drawings.page_templates()
    monkeypatch.setattr(no_drawings, 'FONT', Path('LiberationSerif-Regular.ttf'))
    assert no_drawings.page_digit(masks[10]) is None
    assert no_drawings.page_digit(np.zeros_like(masks[0])) is None
    assert no_drawings.page_digit((masks[1]+masks[10])/2) is None
    assert no_drawings.page_digit((masks[3]+masks[8])/2) is None


@pytest.mark.skipif(not os.getenv('CHEMISTRY_COMPAT'), reason='Requires saved application pages')
def test_saved_application_page_digits(tmp_path):
    import subprocess
    root = Path(os.environ['CHEMISTRY_COMPAT'])
    edition = 'US20260265235A1'
    source = (root/(edition+'.html')).read_bytes()
    pdf = root/(edition+'.pdf')
    assert digest(source) == '67768cfe093b181eb95b8f67d761978a4cf0eabf310b28b24fc1b2b6005ee942'
    assert digest(pdf.read_bytes()) == '1cb1a2cf906a93b396eaf0304748e5b1d2a081058b2080ad5f949fc6d0e5b369'
    subprocess.run(['pdfimages', str(pdf), str(tmp_path/'scan')], check=True)
    scans = sorted(tmp_path.glob('scan-*'))
    assert len(scans) == 55
    assert no_drawings.verify(scans, edition=edition, source=source)
    for invalid in (scans[:1]+scans[2:], scans[:2]+scans[1:], scans[:1]+[scans[2], scans[1]]+scans[3:]):
        assert not no_drawings.verify(invalid, edition=edition, source=source)
