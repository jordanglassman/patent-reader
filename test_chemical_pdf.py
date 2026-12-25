"""Synthetic failure cases and optional local, network-free publication replay."""
import io
import os
from pathlib import Path
import shutil

from PIL import Image
import pytest

from patent_reader import chemical_pdf as pdf, chemistry
from patent_reader.cache import Cache
from patent_reader.service import Reader
from test_api import LocalClient


@pytest.mark.parametrize('point', [None, (10, 30), (59, 30), (30, 10), (30, 59)])
def test_synthetic_blank_or_cut_edge(monkeypatch, point):
    scan = Image.new('L', (420, 500), 255)
    if point:
        scan.putpixel(point, 0)
    out = io.BytesIO()
    scan.save(out, 'PNG')
    monkeypatch.setattr(pdf, 'render_page', lambda data, page: out.getvalue())
    with pytest.raises(ValueError):
        pdf.extract(b'', [(1, 10, 10, 60, 60)])


@pytest.mark.skipif(not os.getenv('CHEMICAL_PDF_CACHE'), reason='Requires offline nine-document copy')
def test_saved_nine(tmp_path, monkeypatch):
    root = Path(os.environ['CHEMICAL_PDF_CACHE'])
    shutil.copyfile(root/'index.sqlite3', tmp_path/'index.sqlite3')
    (tmp_path/'objects').symlink_to((root/'objects').resolve())
    cache = Cache(tmp_path)
    api = LocalClient(Reader(cache, offline=True))
    monkeypatch.setattr(chemistry, 'download', lambda _: pytest.fail('upstream transfer'))
    samples = {
        'US11878977B2': (18, 0), 'US10899736B2': (16, 0), 'US12286443B2': (191, 0),
        'US20190233392A1': (16, 0), 'US20200369669A1': (156, 0), 'US20240300963A1': (104, 0),
        'US20260382516A1': (108, 6), 'US20260367509A1': (123, 2), 'US20260358288A1': (9, 1),
    }
    for edition, (first, count) in samples.items():
        record = cache.find(edition)
        base = f"/v1/documents/{edition}/{record['revision']}/chemistry/"
        entries = api.get(base + 'index').json()
        assert sum(asset['excerpt'] for asset in entries.values()) == count
        if not count:
            # Replay every cached provider image for this HTML revision.
            import sqlite3
            from contextlib import closing
            from patent_reader.cache import digest
            with closing(sqlite3.connect(cache.index)) as db:
                keys = dict(db.execute('SELECT key, digest FROM chemistry_images'))
            saved = 0
            for token, asset in chemistry.Images().entries(cache, record).items():
                key = (f'chem1:{asset.width}x{asset.height}:' + digest(asset.url.encode())
                       + ':' + record['html']['sha256'])
                if key in keys:
                    assert digest(api.post(base + token).content) == keys[key]
                    saved += 1
            assert saved > 0
        for i in range(count or 1):
            token = f'EMI-C{first+i:05d}'
            original = api.post(base + token)
            excerpt = api.get(base + token + '/pdf')
            assert original.status_code == (404 if count else 200)
            assert excerpt.status_code == (200 if count else 404)
            with Image.open(io.BytesIO((excerpt if count else original).content)) as image:
                image.verify()
            if count:
                assert 'no-store' in excerpt.headers['cache-control']
                changed = dict(record, pdf={'sha256': '0'*64})
                assert pdf.Excerpts().load(cache, changed, token) is None
        assert api.get(base + 'EMI-C99999/pdf').status_code == 404


def test_synthetic_multipage_order_and_isolation(monkeypatch):
    from patent_reader.private import MemoryCache
    calls = []

    def render(data, page):
        calls.append(page)
        scan = Image.new('L', (420, 500), 255)
        scan.putpixel((20, 20), page)
        out = io.BytesIO()
        scan.save(out, 'PNG')
        return out.getvalue()

    cache = MemoryCache()
    key = cache.put(b'synthetic')
    record = {'html': {'sha256': 'a'*64}, 'pdf': {'sha256': key}}
    parts = [(3, 10, 10, 60, 60), (4, 10, 10, 60, 60)]
    monkeypatch.setitem(pdf.REGIONS, ('a'*64, key), {'test': parts})
    monkeypatch.setattr(pdf, 'render_page', render)
    images = pdf.Excerpts()
    result = images.load(cache, record, 'test')
    with Image.open(io.BytesIO(result)) as im:
        assert im.getpixel((10, 10)) == 3
        assert im.getpixel((10, 84)) == 4
    assert images.load(cache, record, 'test') == result
    assert images.load(MemoryCache(), record, 'test') is None
    assert images.load(cache, dict(record, html={'sha256': 'b'*64}), 'test') is None
    assert calls == [3, 4]
