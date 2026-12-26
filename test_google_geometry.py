"""Offline paired editions. Local artifacts never enter the repository."""
import json
from pathlib import Path

import os
import pytest

from patent_reader import folio, google_html, paragraph_labels, sources
from patent_reader.cache import Cache
from patent_reader.scan_geometry import scan_crop

ROOT = Path(os.getenv('GOOGLE_PDF_FIXTURES', 'runs/google'))


@pytest.mark.parametrize('edition', ['US10927914B2', 'US11166997B2', 'US12311137B2',
                                     'US8672134B2', 'US20010000002A1', 'US20040000001A1'])
def test_saved_pair(edition, tmp_path):
    paths = [ROOT / f'{edition}.{ext}' for ext in ('uspto', 'google', 'html')]
    if not all(p.is_file() for p in paths):
        pytest.skip('Local saved PDF pair and HTML required')
    public, google, html = paths
    drawings = sources.sheets(public.read_bytes())
    assert drawings == sources.sheets(google.read_bytes())
    assert drawings[0] and not drawings[1]
    if edition.endswith('A1'):
        labels = paragraph_labels.scan(public)
        assert len(labels) == (113 if edition == 'US20010000002A1' else 24)
        assert labels == paragraph_labels.scan(google)
        return
    cache = Cache(tmp_path)
    raw = google_html.normalize(html.read_bytes(), edition).serialize()
    text = folio.body_text(json.loads(raw))

    def mapped(path):
        record = dict(edition=edition, pdf=dict(sha256=cache.put(path.read_bytes())),
                      text=dict(sha256=cache.put(raw.encode())))
        return json.loads(folio.scan_map(cache, record))

    reference, candidate = mapped(public), mapped(google)
    assert candidate.pop('pdfSha256') != reference.pop('pdfSha256')
    crop = candidate.pop('scanCrop')
    assert crop == (0 if edition == 'US8672134B2' else 5)
    candidate['width'] += 2*crop
    for line in candidate['lines']:
        if 'x' in line:
            line['x'] += crop
    assert reference == candidate
    if edition == 'US8672134B2':
        assert candidate['notices'] == [
            dict(page=n, kind='correction', evidence='reviewed') for n in (20, 21)]
    if edition == 'US11166997B2':
        row = next(r for r in reference['ranges'] if (r['page'], r['col'], r['line']) == (10, 10, 11))
        assert 'centrifuged to recover the biomass' in text[row['start']:row['end']]


def test_synthetic_scaled_geometry():
    info = 'Pages: 2\n' + ''.join(
        f'Page {p} rot: 0\nPage {p} MediaBox: 0.00 0.00 612.00 792.00\n'
        f'Page {p} CropBox: 0.00 0.00 612.00 792.00\n' for p in (1, 2))
    images = ''.join(f'{p} 0 image 2560 3300 gray 1 1 ccitt no 7 0 300 300\n' for p in (1, 2))
    size = (2560, 3300)
    assert scan_crop(info, images, size) == 5
    assert scan_crop(info.replace('612.00', '614.40'), images, size) == 0
    for before, after in [('rot: 0', 'rot: 90'), ('612.00', '614.40'), ('0.00', '1.00'),
                          ('792.00', '791.99'), ('CropBox', 'TrimBox')]:
        assert scan_crop(info.replace(before, after, 1), images, size) is None
    for bad in [images*2, images.splitlines()[0], images.replace('2 0 image', '1 0 image'),
                images.replace('300 300', '299 300'), images.replace('gray', 'rgb'),
                images.replace('2560', '2550'), images.replace('image', 'mask')]:
        assert scan_crop(info, bad, size) is None
