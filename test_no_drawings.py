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
from patent_reader.contract import Manifest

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


def test_compact_cancelled_claims_require_complete_sequence():
    edition = 'US20240000001A1'
    source = HTML.replace(EDITION.encode(), edition.encode()).replace(
        b'"00001">A', b'"1-3">1-3. (canceled)').replace(b'"00002"', b'"4"')
    assert no_drawings.claim_count(source, edition) == 2
    for bad in (source.replace(b'1-3.', b'1-2.'), source.replace(b'"4"', b'"5"'),
                source.replace(b'Example', b'Significant figures and Fig. 2')):
        assert no_drawings.claim_count(bad, edition) is None


def test_corrections_must_account_for_entire_suffix(tmp_path, monkeypatch):
    path = tmp_path/'scan.pbm'
    Image.new('1', (2560, 3300), 1).save(path)
    detect = Mock()
    monkeypatch.setattr(no_drawings.grant_notices, 'detect', detect)
    for notices, ok in [
        ([], False), ([dict(kind='correction', page=3)], False),
        ([dict(kind='disclaimer', page=3, endPage=4)], False),
        ([dict(kind='correction', page=3, endPage=4)], True),
    ]:
        detect.return_value = notices
        monkeypatch.setattr(no_drawings.folio_headers, 'header', Mock(side_effect=[1, None]))
        assert no_drawings.grant_pages([path]*3, EDITION, 2, True, path) is ok


def test_single_grant_requires_sheet_and_following_columns(tmp_path, monkeypatch):
    path = tmp_path/'scan.pbm'
    page = Image.new('1', (2560, 3300), 1)
    ImageDraw.Draw(page).rectangle((900, 900, 1200, 1200), fill=0)
    page.save(path)
    source = HTML.replace(b'Example', b'<figref>FIG. 1</figref>')
    monkeypatch.setattr(no_drawings, 'declaration', lambda image, count, single: single and count == 2)
    for columns, result in [([None, 1, 1, 3], [2]), ([None, 3], None), ([None, 1, 1, 5], None)]:
        monkeypatch.setattr(no_drawings.folio_headers, 'header', Mock(side_effect=columns))
        monkeypatch.setattr(no_drawings, 'read_band', Mock(side_effect=[
            b'US 1,234,567 B2', b'U.S. Patent Jan. 2, 2024 US 1,234,567 B2']))
        assert no_drawings.verified_layout([path]*4, path, edition=EDITION, source=source,
                                           published='2024-01-02') == result


def test_mixed_scan_sizes_do_not_override_conflicting_digits(tmp_path, monkeypatch):
    pages = []
    for width in (2560, 2550):
        path = tmp_path/f'{width}.pbm'
        Image.new('1', (width, 3300), 0).save(path)
        pages.append(path)
    edition = 'US20240000001A1'
    header = b'US 2024/0000001 A1 Jan. 2, 2024'
    monkeypatch.setattr(no_drawings.paragraph_labels, 'page_labels', lambda image: ['[0001]', '[0002]'])
    for second, read, accepted in [
        (None, [b'2', b'2', header], True), (2, [b'2', b'2', header], True),
        (3, [], False), (2, [b'2', b'3'], False), (2, [b'2', b'2', b'other'], False),
        (None, [b'2', b'3'], False), (None, [b'2', b'2', b'other'], False),
    ]:
        monkeypatch.setattr(no_drawings, 'printed_page', Mock(side_effect=[1, second]))
        monkeypatch.setattr(no_drawings, 'read_band', Mock(side_effect=[header, *read]))
        assert no_drawings.application_pages(pages, edition) is accepted


def test_ambiguous_suffix_cannot_hide_other_identifier(tmp_path, monkeypatch):
    path = tmp_path/'cover.pbm'
    Image.new('1', (2560, 3300), 1).save(path)
    edition = 'US20240000001A1'
    source = HTML.replace(EDITION.encode(), edition.encode())
    monkeypatch.setattr(sources, 'verify_pdf', Mock(return_value=edition))
    monkeypatch.setattr(no_drawings, 'read_band', Mock(return_value=b'US 2024/0000001 Al\nUS 1,234,567 B2'))
    with pytest.raises(sources.ConflictingEdition):
        no_drawings.verify([path, path], edition=edition, source=source, pdf=path, published='2024-01-02')


@pytest.mark.skipif(not os.getenv('DRAWING_PANEL'), reason='Requires offline drawing replay manifests')
def test_expanded_drawing_replay():
    """Check the reader manifests against the independently reviewed PDF positions."""
    root = Path(os.environ['DRAWING_PANEL'])
    expected = {
        'US12364702B2': [3], 'US20260360142A1': [2], 'US20260362844A1': [2],
        'US20260383169A1': [2], 'US20260384550A1': [2],
    }
    gaps = {'US20110178063A1', 'US20240208972A1'}
    documents = {}
    for batch, size in [('affected', 34), ('unchanged', 131)]:
        queue = json.loads((root/batch/'queue.json').read_bytes())
        assert len(queue) == size and not documents.keys() & queue.keys()
        for edition, revision in queue.items():
            doc = json.loads((root/batch/'render'/edition/'document.json').read_bytes())
            assert doc['revision'] == revision
            assert Manifest.model_validate(doc).model_dump(mode='json', exclude_unset=True) == doc
            documents[edition] = doc
            state = doc['status']['drawings']
            if batch == 'affected':
                target = 'ready' if edition in expected else 'confirmed_absent'
                assert state == target, edition
                assert [s['page'] for s in doc['drawings']['sheets']] == expected.get(edition, [])
            else:
                assert state in ('ready', 'confirmed_absent')
            assert bool(doc['drawings']['warning']) == (state == 'review')
            if edition in gaps:
                assert doc['status']['pdf'] == 'review' and not doc['complete']
                assert doc['pdf']['pageGap'] == dict(beforePage=104, afterPage=105,
                                                    beforePrinted=103, afterPrinted=105)
            else:
                assert 'pageGap' not in doc['pdf'] and doc['status']['pdf'] == 'ready'
    assert expected.keys() | gaps <= documents.keys()
    assert 'claim_sequence_conflict' in documents['US20200192223A1']['text']['warnings']


@pytest.mark.parametrize('phrase', [
    'Illustrated in FIGS. 30-40 of WO05/044354.',
    'See Figure 2 of EP 1234567 A1.',
    'See Fig. 4 of US 2021/0000001 A1.',
    'See Figs. 1–3 of US1234567B2.',
    'All values in the text and figures are expressed as mean±SEM.',
    'The details of one or more embodiments of the invention are set forth in the accompanying drawings '
    'and the description below. Other features, objects, and advantages of the invention will be '
    'apparent from the description and drawings, and from the claims.',
])
def test_application_reference_exceptions_keep_local_evidence(phrase):
    source = HTML.replace(EDITION.encode(), APP.encode()).replace(b'Example', phrase.encode())
    assert no_drawings.claim_count(source, APP) == 2
    for conflict in (b' See FIG. 1.', b' See accompanying drawings.', b'<figref/>',
                     b' See Figure 2 of US 2020/0000001 A1.', b' See FIG. 4 of WO12/3.'):
        with_local = source.replace(b'</section>', conflict+b'</section>', 1)
        assert no_drawings.claim_count(with_local, APP) is None


def test_duplicate_claim_needs_matching_printed_number():
    source = HTML.replace(EDITION.encode(), APP.encode()).replace(
        b'00002">B', b'00001-1">1. Second claim')
    assert no_drawings.claim_count(source, APP) == 2
    assert no_drawings.claim_count(source.replace(b'1. Second', b'2. Second'), APP) is None
    assert no_drawings.claim_count(source.replace(b'00001-1', b'00001-2'), APP) is None


@pytest.mark.parametrize('numbers,readings,accepted', [
    ([1, 2, 4, 5], [True, True], True),
    ([1, 2, 4, 5], [True, False], False),
    ([1, 2, 4, 6], [True, True], False),
    ([1, 2, 4, 4], [True, True], False),
    ([1, 2, 5, 6], [], False),
    ([1, 2, 4], [], False),
    ([1, 2, None, 4], [], False),
])
def test_isolated_printed_gap_requires_corroboration(tmp_path, monkeypatch, numbers, readings, accepted):
    path = tmp_path/'synthetic.pbm'
    Image.new('1', (2560, 3300), 1).save(path)
    monkeypatch.setattr(no_drawings, 'read_band', Mock(return_value=b'US 2020/0000001 A1 Jan. 2, 2020'))
    monkeypatch.setattr(no_drawings.paragraph_labels, 'page_labels', lambda _: ['[0001]', '[0002]'])
    monkeypatch.setattr(no_drawings, 'printed_page', Mock(side_effect=numbers))
    monkeypatch.setattr(no_drawings, 'counter_matches', Mock(side_effect=readings))
    gaps = []
    assert no_drawings.application_pages([path]*len(numbers), APP, gaps) is accepted
    assert gaps == ([dict(beforePage=3, afterPage=4, beforePrinted=2, afterPrinted=4)] if accepted else [])
    if accepted:
        monkeypatch.setattr(no_drawings, 'printed_page', Mock(side_effect=numbers))
        assert not no_drawings.application_pages([path]*len(numbers), APP)


def test_raised_counter_requires_independent_readings_and_same_header(tmp_path, monkeypatch):
    # Synthetic shape fixture. Simulate a failed font match without relying on a platform font.
    first, second = tmp_path/'first.pbm', tmp_path/'second.pbm'
    page = Image.new('1', (2560, 3300), 1)
    page.save(first)
    assert not no_drawings.raised_counter(page, 1)
    ImageDraw.Draw(page).rectangle((1254, 293, 1270, 326), fill=0)
    page.save(second)
    assert no_drawings.raised_counter(page, 1)
    assert not no_drawings.raised_counter(page, 2)
    header = b'US 2020/0000001 A1 Jan. 2, 2020'
    monkeypatch.setattr(no_drawings.paragraph_labels, 'page_labels', lambda _: ['[0001]', '[0002]'])

    def verify(number, readings):
        monkeypatch.setattr(no_drawings, 'printed_page', Mock(side_effect=[1, number]))
        monkeypatch.setattr(no_drawings, 'read_band', Mock(side_effect=[header, *readings]))
        return no_drawings.application_pages([first, second], APP)

    assert verify(None, [b'2', b'2'])
    assert not verify(None, [b'2', b'3'])
    assert not verify(3, [])
    page.putpixel((450, 210), 0)
    page.save(second)
    assert not verify(None, [])
