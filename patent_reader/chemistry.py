"""Revision-bound Google US chemistry assets. No client-supplied upstream URLs."""
from collections import OrderedDict
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, replace
import http.client
import io
import re
import sqlite3
from threading import Lock
import time
from weakref import WeakKeyDictionary

from lxml import etree, html
from PIL import Image

from .cache import Cache, digest
from .chemical_locations import Target, targets
from .chemical_pdf import REGIONS, Excerpts

HOST = 'patentimages.storage.googleapis.com'
LIMIT = 4_000_000
# Page links only. Require identical parsed claims, including all text, image
# URLs, numbering, order and attributes. Never reuse regions by page number.
REVIEWED = {
    ('US11597701B2', 'b5c9133d0fdb5f8dc119e7debc40a81a863f8d2053eac78a4d2d590150a69db2'): (
        {'dfe2b7ba10a99e3e1de6a4904f7fa0df6e1d5b14d33104a2310c63cee1d91136',
         '3ca038f90818f4cc54dc7df793b9be5f0a870ec1d9f9ea815533689eac388cb5'},
        {'EMI-C00385': 201, 'EMI-C00386': 201, 'EMI-C00387': 202,
         'EMI-C00388': 203, 'CUSTOM-CHARACTER-00015': 202, 'CUSTOM-CHARACTER-00016': 203}),
    ('US20260382726A1', '37dbe6e05967b0ac4d217cfdfd258ef696d7761287cc0268f2014c27ac91642f'): (
        {'0dc10de9ca24beb2315a6b9942ab938b1f0dd347f008e2c1bee0a6b8f7f4d3e5'},
        {'EMI-C00140': 66, 'EMI-C00141': 66, 'EMI-C00142': 67}),
}


# Visually checked in printed context, including repeated symbols. Only use
# these page numbers with the reviewed claims and PDF pair above.
DESCRIPTION_PAGES = {
    ('US11597701B2', '40483af90654b7ae7f2855105ea022fa44d7ecba8dd5d6f8b5fbb32d4f90f802'):
        {
            **{f'EMI-C{i:05d}': page for i, page in enumerate((3, 7, 7, 7, 7, 8, 9, 9), 2)},
            **{f'CUSTOM-CHARACTER-{i:05d}': page for i, page in enumerate(
                (24, 49, 49, 50, 50, 56, 56, 57, 57, 70, 186, 187, 188, 191), 1)},
        },
}


def reviewed_pages(root: html.HtmlElement, edition: str, pdf: str) -> dict[str, int]:
    if not pdf or not any(ed == edition for ed, _ in REVIEWED):
        return {}
    claims = root.xpath('//section[@itemprop="claims"]')
    if len(claims) != 1:
        return {}
    key = edition, digest(etree.tostring(claims[0], with_tail=False))
    review = REVIEWED.get(key)
    if not review or pdf not in review[0]:
        return {}
    # An extra copy outside the claims would make a token ambiguous.
    ids = root.xpath('//*[@id]/@id')
    if any(ids.count(token) != 1 for token in review[1]):
        return {}
    pages = review[1].copy()
    description = root.xpath('//section[@itemprop="description"]')
    if len(description) == 1:
        key = edition, digest(etree.tostring(description[0], with_tail=False))
        for token, page in DESCRIPTION_PAGES.get(key, {}).items():
            if ids.count(token) == 1:
                pages[token] = page
    return pages


@dataclass(frozen=True)
class Asset:
    path: str
    url: str
    width: int
    height: int
    page: int | None
    excerpt_end: int | None = None
    target: Target | None = None


def validated_images(root: html.HtmlElement, edition: str) -> dict[str, tuple[html.HtmlElement, str, int, int]]:
    """Shared admission checks for normalization and on-demand downloads."""
    match = re.fullmatch(r'US(\d+)(A1|A9|A|B[12])', edition)
    if not match:
        return {}
    number, kind = match.groups()
    prefix = edition if kind in ('A1', 'A9') else 'US' + number
    # Some grants use eight digits only in the basename. Preserve the source
    # URL verbatim for retrieval and caching, including its exact directory.
    if kind in ('A', 'B1', 'B2') and len(number) < 8 and not number.startswith('0'):
        prefix = '(?:' + prefix + '|US' + number.zfill(8) + ')'
    result = {}
    for node in root.xpath('//section//chemistry//img | //section//img[@img-content="character"]'):
        token = node.get('id', '')
        symbol = node.get('img-content') == 'character'
        if not re.fullmatch(r'CUSTOM-CHARACTER-\d{5}' if symbol else r'EMI-C\d{5}', token):
            continue
        url = node.get('src', '')
        filename = prefix + r'-\d{8}-' + (r'P\d{5}' if symbol else token[4:]) + r'\.png'
        if (node.getparent().get('href') != url or
                not re.fullmatch('https://' + re.escape(HOST) + '/(?:' + edition +
                                 r'|[a-f0-9]{2}/[a-f0-9]{2}/[a-f0-9]{2}/[a-f0-9]{14})/' + filename, url)):
            continue
        dims = [node.get(k, '') for k in ('wi', 'he')]
        if not all(re.fullmatch(r'\d{1,3}\.\d{2}mm', value) for value in dims):
            continue
        w, h = (round(float(value[:-2]) * 300 / 25.4) for value in dims)
        if not (0 < w <= 4096 and 0 < h <= 4096 and w*h <= 10_000_000):
            continue
        if token in result or len(result) >= 2000:
            return {}
        result[token] = (node, url, w, h)
    return result


def catalog(source: bytes, edition: str, pdf: str) -> dict[str, Asset]:
    root = html.fromstring(source, parser=html.HTMLParser(encoding='utf-8', no_network=True, remove_comments=True))
    if [a.text_content().strip() for a in root.xpath('//dd[@itemprop="publicationNumber"]')] != [edition]:
        return {}
    pair = (digest(source), pdf)
    pages = reviewed_pages(root, edition, pdf)
    regions = REGIONS.get(pair, {})
    images = validated_images(root, edition)
    result = {}
    for token, (node, url, w, h) in images.items():
        parts = regions.get(token)
        page = parts[0][0] if parts else pages.get(token)
        result[token] = Asset(node.getroottree().getpath(node), url, w, h, page, parts[-1][0] if parts else None)
    sizes = {k: (v.width, v.height) for k, v in result.items()}
    grant = edition.endswith(('B1', 'B2'))
    for target in targets(root, sizes, grant=grant):
        if target.width > 910 and grant:
            continue
        result[target.token] = replace(result[target.token], target=target)
    return result


class Unavailable(Exception):
    def __init__(self, status: int):
        self.status = status


def download(asset: Asset) -> bytes:
    # No redirects, account, cookies, environment credentials or browser headers.
    with closing(http.client.HTTPSConnection(HOST, timeout=7)) as conn:
        conn.request('GET', asset.url.removeprefix('https://' + HOST),
                     headers={'Accept': 'image/png', 'User-Agent': 'CitedReferences/1.0'})
        res = conn.getresponse()
        if res.status in (401, 403, 429, 503):
            raise Unavailable(429 if res.status in (429, 503) else 403)
        if res.status != 200 or res.headers.get_content_type() != 'image/png':
            raise Unavailable(404)
        return res.read(LIMIT + 1)


def validate(asset: Asset, data: bytes) -> bytes:
    if len(data) > LIMIT or not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise Unavailable(422)
    try:
        with Image.open(io.BytesIO(data), formats=['PNG']) as image:
            if image.size != (asset.width, asset.height) or image.mode not in ('1', 'L') or image.is_animated:
                raise Unavailable(422)
            image.verify()
        with Image.open(io.BytesIO(data), formats=['PNG']) as image:
            image.load()
            if image.getextrema()[0] == image.getextrema()[1]:
                raise Unavailable(422)
            buf = io.BytesIO()
            Image.frombytes(image.mode, image.size, image.tobytes()).save(buf, 'PNG')
            return buf.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, EOFError) as exc:
        raise Unavailable(422) from exc


class Images:
    """One paced transfer at a time. Bound metadata and isolate private caches."""
    def __init__(self) -> None:
        self.lock = Lock()
        self.transfer = Lock()
        self.excerpts = Excerpts()
        self.catalogs: WeakKeyDictionary = WeakKeyDictionary()
        self.private: WeakKeyDictionary = WeakKeyDictionary()
        self.denied: WeakKeyDictionary = WeakKeyDictionary()
        self.next_start = 0.0

    def entries(self, cache: Cache, record: dict) -> dict[str, Asset]:
        sha = (record.get('html') or {}).get('sha256')
        if not record['edition'].startswith('US') or not sha or not (record.get('text') or {}).get('version', '').startswith('google-html-4:' + sha):
            return {}
        key = record['revision']
        with self.lock:
            entries = self.catalogs.setdefault(cache, OrderedDict())
            if key not in entries:
                data = cache.read(sha)
                if not data:
                    return {}
                entries[key] = catalog(data, record['edition'], (record.get('pdf') or {}).get('sha256', ''))
                if len(entries) > 8:
                    entries.popitem(last=False)
            return entries[key]

    def load(self, cache: Cache, record: dict, token: str, offline: bool, charge: Callable) -> bytes:
        asset = self.entries(cache, record).get(token)
        if not asset:
            raise Unavailable(404)
        sha = record['html']['sha256']
        key = f'chem1:{asset.width}x{asset.height}:' + digest(asset.url.encode()) + ':' + sha
        with self.transfer:
            memory = cache.index == ':memory:'
            if memory:
                keys = self.private.setdefault(cache, {})
                blob = keys.get(key)
            else:
                with closing(sqlite3.connect(cache.index)) as db, db:
                    db.execute('CREATE TABLE IF NOT EXISTS chemistry_images (key TEXT PRIMARY KEY, digest TEXT NOT NULL)')
                    row = db.execute('SELECT digest FROM chemistry_images WHERE key=?', (key,)).fetchone()
                    blob = row[0] if row else None
            if blob and (saved := cache.read(blob)):
                return saved
            if offline:
                raise Unavailable(404)
            denied = self.denied.setdefault(cache, OrderedDict())
            if denied.get(sha, 0) > time.monotonic():
                raise Unavailable(403)
            wait = self.next_start - time.monotonic()
            if wait > 1:
                raise Unavailable(429)
            if wait > 0:
                time.sleep(wait)
            charge()
            self.next_start = time.monotonic() + 1
            try:
                png = validate(asset, download(asset))
            except Unavailable as exc:
                if exc.status == 403:
                    denied[sha] = time.monotonic() + 86400
                    if len(denied) > 256:
                        denied.popitem(last=False)
                if exc.status == 429:
                    self.next_start = time.monotonic() + 3600
                raise
            except (OSError, http.client.HTTPException) as exc:
                raise Unavailable(503) from exc
            blob = cache.put(png)
            if memory:
                keys[key] = blob
            else:
                with closing(sqlite3.connect(cache.index)) as db, db:
                    db.execute('INSERT OR REPLACE INTO chemistry_images VALUES (?,?)', (key, blob))
            return png
