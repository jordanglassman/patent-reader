"""Synthetic layout checks plus visually reviewed local drawing sheets."""
from pathlib import Path
import shutil
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from patent_reader import figures
from patent_reader.cache import Cache
from patent_reader.service import Reader
from test_api import LocalClient


def test_synthetic_rotated_labels_and_low_confidence():
    tsv = ('level\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n'
           '5\t1\t1\t1\t10\t50\t10\t20\t91\tFIG.\n'
           '5\t1\t1\t1\t20\t50\t10\t20\t89\t4B\n')
    assert figures.labels(tsv, (100, 200), 270) == [('4B', .3, .8)]
    assert figures.labels(tsv.replace('89', '44'), (100, 200), 0) == []
    assert figures.labels(tsv.replace('4B', '4B below'), (100, 200), 0) == []


@pytest.mark.parametrize('vertical', [True, False])
def test_synthetic_shared_bounds_and_continuous_ink(vertical):
    image = Image.new('L', (500, 500), 255)
    pen = ImageDraw.Draw(image)
    pen.rectangle((100, 100, 200, 200), fill=0)
    pen.rectangle((100, 300, 200, 400), fill=0)
    hits = [('4A', .3, .3), ('4B', .3, .7)]
    if not vertical:
        image = image.transpose(Image.Transpose.TRANSPOSE)
        hits = [(label, y, x) for label, x, y in hits]
    bounds = figures.regions(image, hits)
    axis = int(vertical)
    assert bounds['4A'][axis]+bounds['4A'][axis+2] < bounds['4B'][axis]
    assert figures.regions(image, hits[:1]) == {}
    assert figures.regions(Image.new('L', image.size, 0), hits) == {}


def test_only_manifest_sheets_can_be_analyzed_and_cache_is_versioned(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    sha = cache.put(b'synthetic')
    revision = cache.publish(dict(edition='fixture', number='fixture', pdf=dict(sha256=sha),
                                  drawings=dict(sheets=[dict(page=3, sha256=sha)])))
    client = LocalClient(Reader(cache, offline=True))
    detector = Mock(return_value=[dict(label='4A', box=None)])
    monkeypatch.setattr(figures, 'detect', detector)
    base = f'/v1/documents/fixture/{revision}/figures/'
    assert client.get(base+'4').status_code == 404
    detector.assert_not_called()
    for _ in range(2):
        assert client.get(base+'3').json() == dict(pdfSha256=sha, page=3, figures=detector.return_value)
    detector.assert_called_once_with(b'synthetic')
    monkeypatch.setattr(figures, 'VERSION', 'next')
    assert client.get(base+'3').status_code == 200
    assert detector.call_count == 2
    (cache.blobs/sha).write_bytes(b'corrupt')
    assert client.get(base+'3').status_code == 409


@pytest.mark.parametrize('sha,upper,lower', [
    # US8429346B1 page 3 and US20230008565A1 page 12 (sideways lettering).
    ('33f0b5c7fe84e4b91d7679f8bd0488e70d8649b7294ccedbb61bca3a659de736', '2', '3'),
    ('29ee9eb964c47cae5dc2577755d8295bc3668d9d6b9825735db721298e585d89', '11B', '11A'),
])
def test_reviewed_shared_sheets(sha, upper, lower):
    path = Path('runs/m3-pair/objects') / sha
    if not path.is_file() or not shutil.which('tesseract'):
        pytest.skip('Local verified sheet and Tesseract required')
    png = Cache(path.parent.parent).read(sha)
    boxes = {f['label']: f['box'] for f in figures.detect(png)}
    assert set(boxes) == {upper, lower}
    assert boxes[upper][1] + boxes[upper][3]/2 < .4
    assert boxes[lower][1] + boxes[lower][3]/2 > .6


def test_synthetic_numerals_exclude_headers_captions_and_unreliable_tokens():
    tsv = ('level\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n'
           '5\t1\t1\t1\t10\t50\t10\t20\t91\tFIG.\n'
           '5\t1\t1\t1\t20\t50\t10\t20\t89\t4B\n'
           '5\t2\t1\t1\t20\t2\t10\t20\t99\t2025\n'
           '5\t3\t1\t1\t25\t50\t10\t20\t84\t100\n'
           '5\t4\t1\t1\t40\t50\t10\t20\t95\t10a\n'
           '5\t5\t1\t1\t50\t50\t10\t20\t95\t10.5\n')
    assert figures.numeral_boxes(tsv, (100, 200), 0) == [dict(label='10a', box=[.4, .25, .1, .1])]
    rotated = tsv.splitlines()[0] + '\n' + tsv.splitlines()[5]
    for angle, box in [(90, [.65, .4, .1, .1]), (270, [.25, .5, .1, .1])]:
        assert figures.numeral_boxes(rotated, (100, 200), angle)[0]['box'] == pytest.approx(box)


def test_numerals_are_on_demand_and_separate_from_figure_cache(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    sha = cache.put(b'synthetic')
    rev = cache.publish(dict(edition='fixture', number='fixture', pdf=dict(sha256=sha),
                             drawings=dict(sheets=[dict(page=3, sha256=sha)])))
    client = LocalClient(Reader(cache, offline=True))
    detector = Mock(return_value=[dict(label='42', box=[.1, .2, .1, .1])])
    monkeypatch.setattr(figures, 'detect_numerals', detector)
    monkeypatch.setattr(figures, 'detect', lambda _: [])
    base = f'/v1/documents/fixture/{rev}/figures/'
    assert client.get(base+'3').json()['figures'] == []
    assert client.get(base+'4?numerals=true').status_code == 404
    detector.assert_not_called()
    for _ in range(2):
        assert client.get(base+'3?numerals=true').json() == dict(pdfSha256=sha, page=3, numerals=detector.return_value)
    detector.assert_called_once_with(b'synthetic')
    assert client.get(base+'3').json()['figures'] == []


def test_synthetic_scale_agreement_and_conflicting_labels():
    first = dict(label='210', box=[.4, .5, .03, .02])
    nearby = dict(label='210', box=[.401, .5, .03, .02])
    separate = dict(label='210', box=[.6, .5, .03, .02])
    conflict = dict(nearby, label='218')
    assert figures.combine_numerals([(52, first)], [(82, nearby)]) == [nearby]
    assert figures.combine_numerals([(52, first)], [(79, nearby)]) == []
    assert figures.combine_numerals([(96, first)], [(92, conflict)]) == []
    assert figures.combine_numerals([(96, first)], [(92, nearby), (90, separate)]) == [first, separate]
    assert figures.combine_numerals([(52, first)], [(82, separate)]) == []


def test_reviewed_page_four_numerals():
    # US12500000B2, reviewed labels on the second drawing sheet.
    path = Path('runs/m3-pair/objects/f591f8a8e94000109c560a47087b5e30d7986f18ae7661b73cd85e6d22e31f6e')
    if not path.is_file() or not shutil.which('tesseract'):
        pytest.skip('Saved drawing and Tesseract required')
    hits = figures.detect_numerals(path.read_bytes())
    for label in ('200', '210', '218'):
        assert sum(hit['label'] == label for hit in hits) == 1
