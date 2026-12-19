"""Conservative cover declarations for verified US grant scans."""
from pathlib import Path
import re

from lxml import etree, html
import numpy as np
from PIL import Image

from detect import read_band
from . import folio_headers, sources

VERSION = 'grant-no-drawings-1'


def claim_count(source: bytes, edition: str) -> int | None:
    """Require a matching, complete numbered list and veto figure evidence."""
    try:
        root = html.fromstring(source, parser=html.HTMLParser(encoding='utf-8', no_network=True))
    except etree.LxmlError:
        return None
    ids = root.xpath('//dd[@itemprop="publicationNumber"]')
    claims = root.xpath('//section[@itemprop="claims"]')
    description = root.xpath('//section[@itemprop="description"]')
    if (len(ids) != 1 or ids[0].text_content().strip() != edition
            or len(claims) != 1 or len(description) != 1
            or not description[0].text_content().strip()
            or root.xpath('//figref | //description-of-drawings | //*[@itemprop="images"]')):
        return None
    for section in (description[0], claims[0]):
        if re.search(r'\b(?:figs?\.?\s*\d|figures?\b|drawings?\b)', section.text_content(), re.I):
            return None
    counts = claims[0].xpath('.//*[@itemprop="count"]')
    blocks = claims[0].xpath('.//*[@class="claim" and @num]')
    numbers = [block.get('num') for block in blocks]
    if any(not block.text_content().strip() for block in blocks):
        return None
    if not numbers or len(counts) != 1 or counts[0].text_content().strip() != str(len(numbers)):
        return None
    if any(n != f'{i:05d}' for i, n in enumerate(numbers, 1)):
        return None
    return len(numbers)


def declaration(cover: Image.Image, count: int) -> bool:
    """Read only the isolated final line in the cover's right column."""
    w, h = cover.size
    column = cover.crop((w // 2, h // 3, w * 9 // 10, h))
    ink = ~np.asarray(column)
    rows = np.flatnonzero(ink.any(axis=1))
    breaks = np.flatnonzero(np.diff(rows) > 1)
    if not len(breaks):
        return False
    last = breaks[-1]
    top, bottom = int(rows[last + 1]), int(rows[-1]) + 1
    if top - rows[last] < h * .012 or not h * .007 <= bottom - top <= h * .014:
        return False
    xs = np.flatnonzero(ink[top:bottom].any(axis=0))
    center = (xs[0] + xs[-1]) / 2 + w / 2
    if not (.65 * w < center < .72 * w and .12 * w < xs[-1] - xs[0] < .22 * w):
        return False
    band = column.crop((0, top - 16, column.width, bottom + 16))
    expected = f"{count} Claim{'s' if count != 1 else ''}, No Drawings".encode()
    return all(b' '.join(read_band(band, mode).split()) == expected for mode in ('7', '6'))


def verify(scans: list[Path], *, edition: str, source: bytes) -> bool:
    """Called only on an empty scan result with a barcode and no sheet labels."""
    if len(scans) < 2 or not re.fullmatch(r'US[1-9][0-9]*B[12]', edition):
        return False
    count = claim_count(source, edition)
    if not count:
        return False
    with Image.open(scans[0]) as cover:
        if cover.mode != '1' or cover.size != folio_headers.SIZE or not declaration(cover, count):
            return False
        band = read_band(cover.crop((1200, 0, 2530, 460)), '6').decode('ascii', errors='replace')
        if sources.cover_edition(band, edition) != edition:
            return False
    # Account for every remaining page without OCR of specifications or claims.
    for i, path in enumerate(scans[1:]):
        with Image.open(path) as page:
            if folio_headers.header(page) != 2 * i + 1:
                return False
    return True
