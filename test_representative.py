"""Synthetic cover comparisons and visually checked local PDF drawings."""
from io import BytesIO
from pathlib import Path
import shutil
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from patent_reader import representative as rep
from patent_reader.cache import Cache
from patent_reader.service import Reader
from test_api import LocalClient


def png(image):
    stream = BytesIO()
    image.save(stream, format='PNG')
    return stream.getvalue()


def test_synthetic_cover_match_cache_and_ambiguity(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    blank = Image.new('L', (480, 640), 255)
    assert rep.cover_art(blank) is None
    art = Image.new('L', (220, 240), 255)
    draw = ImageDraw.Draw(art)
    draw.rectangle((0, 0, 219, 239), outline=0, width=5)
    draw.ellipse((10, 10, 130, 120), fill=0)
    draw.line((20, 220, 181, 124), fill=0, width=7)
    cover = blank.copy()
    ImageDraw.Draw(cover).rectangle((10, 30, 450, 290), fill=0)
    cover.paste(art, (130, 350))
    render = Mock(return_value=png(cover))
    monkeypatch.setattr(rep, 'render_page', render)
    sheet = blank.copy()
    sheet.paste(art.rotate(90, expand=True), (80, 200))
    pdf = cache.put(b'synthetic')
    sheets = [dict(page=2, sha256=cache.put(png(blank))), dict(page=3, sha256=cache.put(png(sheet)))]
    record = dict(edition='fixture', number='fixture', pdf=dict(sha256=pdf), drawings=dict(sheets=sheets))
    client = LocalClient(Reader(cache, offline=True))

    def compare():
        revision = cache.publish(record)
        return client.get(f'/v1/documents/fixture/{revision}/representative')

    assert compare().json()['match']['page'] == 3
    assert compare().json()['pdfSha256'] == pdf
    render.assert_called_once_with(b'synthetic', 1)
    sheets.append(dict(page=4, sha256=sheets[1]['sha256']))
    assert compare().json()['match'] is None
    sheets.pop()
    sheets[0]['sha256'] = '0'*64
    assert compare().status_code == 503


@pytest.mark.parametrize('edition,sha,page', [
    ('US20260384463A1', '46857a7bc8a4728ed9be48510e9b055d6a1044d73d09ac0a49e7fdaca7c27ef7', 2),
    ('US12500000B2', 'b9f5b95efd9fbafb07c6f932871386c182755c78c7cbc4081d9edf54b300a4b7', 4),
    ('US8326735B2', 'cfb95f832eca55a0b74560f39b581eaa959e05d99c7202803d2a5204fb90100e', 7),
    ('US8429346B1', '51e2f7e3c12ad1931e2255f76c42d0feb209e85e456a9b387ef6a30e20a31d4d', 4),
    ('US12600000B2', '5f08158b2829a287eea9a5dc3f78b128c77164a6f82e12528a01e2c98f0c152b', 6),
])
def test_reviewed_cover_art(edition, sha, page):
    root = Path('runs/m3-pair')
    if not (root/'index.sqlite3').exists() or not shutil.which('pdftoppm'):
        pytest.skip('Local drawings and Poppler required')
    cache = Cache(root)
    record = cache.find(edition)
    if not record or record.get('pdf', {}).get('sha256') != sha:
        pytest.skip('Reviewed edition unavailable')
    assert rep.locate(cache, record)['page'] == page


def test_synthetic_short_front_matter_requires_clear_separation() -> None:
    cover = Image.new('L', (480, 640), 255)
    draw = ImageDraw.Draw(cover)
    draw.rectangle((40, 30, 440, 230), fill=0)
    draw.rectangle((60, 320, 420, 520), fill=0)
    assert rep.cover_art(cover).size == (361, 201)
    # A small break between lines of front matter is insufficient.
    draw.rectangle((60, 240, 420, 320), fill=0)
    assert rep.cover_art(cover) is None
