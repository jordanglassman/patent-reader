"""Offline page detection, rejection controls and independently read excerpts."""
from pathlib import Path
from unittest.mock import Mock

from PIL import Image, ImageDraw, ImageFont
import pytest

from patent_reader.folio_headers import HEADER_FONT, Sheet, consistent, eligible_pages, header


def test_synthetic_header_sequences():
    def page(n, left):
        return Sheet(n, left, Path('synthetic'))

    first, third = page(7, 1), page(9, 5)
    assert consistent([first, third]) == [first, third]  # never fill page 8
    assert consistent([third]) == []
    assert consistent([third, page(10, 7)]) == [third, page(10, 7)]
    assert consistent([first, first]) == []
    assert consistent([first, page(8, 1)]) == []
    assert consistent([first, page(8, 5)]) == []
    assert consistent([page(1, 5), page(2, 7)]) == []


@pytest.mark.skipif(not HEADER_FONT.exists(), reason='Local scan header font absent')
def test_synthetic_header_digits():
    font = ImageFont.truetype(str(HEADER_FONT), 50)

    def sample(left, right, shift=0):
        image = Image.new('1', (2560, 3300), 1)
        for x, value in [(775, left), (1748, right)]:
            ImageDraw.Draw(image).text((x+shift, 330), value, font=font, anchor='ms', fill=0)
        return image

    assert header(sample('1', '2')) == 1
    assert header(sample('11', '12')) == 11
    assert header(sample('99', '100')) == 99
    for left, right in [('2', '3'), ('3', '6'), ('7', ''), ('01', '02'), ('I', '2')]:
        assert header(sample(left, right)) is None
    assert header(sample('1', '2', 25)) is None
    assert header(sample('1', '2').convert('L')) is None


def test_synthetic_unsupported_pdf_geometry():
    info = '''Page  4 rot: 0
Page  4 MediaBox:  0.00 0.00 2560.00 3300.00
Page  4 CropBox:  0.00 0.00 2560.00 3300.00'''
    image = '4 0 image 2560 3300 gray 1 1 ccitt no 12 0 72 72 52K 4%\n'
    assert eligible_pages(info, image) == {4}
    assert not eligible_pages(info, image*2)
    assert not eligible_pages(info.replace('rot: 0', 'rot: 90'), image)
    assert not eligible_pages(info.replace('2560.00', '2550.00'), image)
    assert not eligible_pages(info, image.replace('72 72', '70 70'))
    assert not eligible_pages(info, '')


def test_automatic_new_grant_and_cached_reopen(tmp_path, monkeypatch):
    from test_api import ROOT, EVIDENCE, Cache, LocalClient, Reader, Snapshot, request
    from patent_reader import folio_headers
    from patent_reader.folio import body_text

    if not (ROOT/'US12650000'/'uspto.pdf').exists() or not HEADER_FONT.exists():
        pytest.skip('Local retrieval snapshot or scan font absent')
    cache = Cache(tmp_path)
    api = LocalClient(Reader(cache, fetch=Snapshot(ROOT, EVIDENCE)))
    edition = 'US12650000B2'
    doc = request(api, edition).json()
    url = doc['pdf']['href'].removesuffix('/pdf') + '/folio'
    response = api.get(url)
    assert response.status_code == 200
    mapping = response.json()
    assert mapping['id'] == edition and mapping['pdfSha256'] == doc['pdf']['sha256']
    assert mapping['headers'][0] == dict(page=7, left=1, right=2)
    assert mapping['headers'][-1] == dict(page=15, left=17, right=18)
    assert not mapping['unknownPages']
    row, = [r for r in mapping['ranges'] if (r['page'], r['col'], r['line']) == (7, 1, 20)]
    text = body_text(api.get(doc['text']['href']).json()).encode('utf-16-le')
    assert text[2*row['start']:2*row['end']].decode('utf-16-le') == (
        'such as a blade, is attached to the vehicle between the front')
    monkeypatch.setattr(folio_headers, 'discover', Mock(side_effect=AssertionError))
    restarted = LocalClient(Reader(Cache(tmp_path), offline=True))
    assert restarted.get(url).content == response.content


def test_synthetic_unrecognized_scan_is_cached_and_bound_to_edition(tmp_path, monkeypatch):
    from patent_reader import folio_headers
    from patent_reader.folio import FONT, scan_map
    from patent_reader.cache import Cache

    if not HEADER_FONT.exists() or not FONT.exists():
        pytest.skip('Local scan fonts absent')
    cache = Cache(tmp_path)
    text = cache.put(b'{"edition":"US1234567B2","sections":[{"kind":"description","attributes":{},"children":[{"kind":"text","text":"synthetic"}]}]}')
    record = dict(edition='US1234567B2', pdf=dict(sha256=cache.put(b'synthetic')),
                  text=dict(sha256=text))
    discover = Mock(return_value=([], []))
    monkeypatch.setattr(folio_headers, 'discover', discover)
    assert scan_map(cache, record) is None
    assert scan_map(cache, record) is None
    discover.assert_called_once()
    with pytest.raises(ValueError, match='Wrong text edition'):
        scan_map(cache, dict(record, edition='US1234567B1'))
    assert scan_map(cache, dict(record, edition='US20230000001A1')) is None


def test_synthetic_legacy_page_requires_matching_boxes_image_and_layout():
    info = '''Page  4 rot: 0
Page  4 MediaBox:  0.00 0.00 2320.00 3408.00
Page  4 CropBox:  0.00 0.00 2320.00 3408.00'''
    image = '4 0 image 2320 3408 gray 1 1 ccitt no 12 0 72 72 52K 4%\n'
    assert eligible_pages(info, image) == {4}
    assert not eligible_pages(info.replace('2320.00 3408.00', '2560.00 3300.00', 1), image)
    assert not eligible_pages(info, image.replace('2320 3408', '2560 3300'))
    assert not eligible_pages(info.replace('rot: 0', 'rot: 90'), image)
    assert not consistent([Sheet(4, 1, Path('legacy'), (2320, 3408)),
                           Sheet(5, 3, Path('modern'))])


@pytest.mark.skipif(not HEADER_FONT.exists(), reason='Local scan header font absent')
def test_synthetic_legacy_headers_require_both_shifted_numbers():
    font = ImageFont.truetype(str(HEADER_FONT), 50)
    image = Image.new('1', (2320, 3408), 1)
    draw = ImageDraw.Draw(image)
    draw.text((698, 330), '3', font=font, anchor='ms', fill=0)
    assert header(image) is None
    draw.text((1671, 330), '4', font=font, anchor='ms', fill=0)
    assert header(image) == 3
    assert header(image.crop((0, 0, 2320, 3300))) is None
