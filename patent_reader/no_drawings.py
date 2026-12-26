"""Require evidence for every page before clearing a US drawing warning."""
from functools import lru_cache
from pathlib import Path
import re

from lxml import etree, html
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from detect import read_band
from . import folio_headers, paragraph_labels, sources
from .folio_fonts import FONT

VERSION = 'no-drawings-3'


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
        text = ' '.join(section.text_content().split())
        if edition.endswith('A1'):
            # Process verbs in lithography, not references to drawing sheets.
            text = re.sub(r'(?i)\belectron beam for drawing without using a mask pattern\b'
                          r'|\bdrawing \(light exposure\) was carried out\b', '', text)
        if re.search(r'\b(?:figs?\.?\s*\d|figures?\b|drawings?\b)', text, re.I):
            return None
    counts = claims[0].xpath('.//*[@itemprop="count"]')
    blocks = claims[0].xpath('.//*[@class="claim" and @num]')
    numbers = [block.get('num') for block in blocks]
    if any(not block.text_content().strip() for block in blocks):
        return None
    if not numbers or len(counts) != 1 or counts[0].text_content().strip() != str(len(numbers)):
        return None
    expected = 1
    for block, n in zip(blocks, numbers):
        if n == f'{expected:05d}':
            expected += 1
            continue
        # Some applications group consecutive cancelled claims into one block.
        group = re.fullmatch(r'(\d{1,5})-(\d{1,5})', n)
        if not edition.endswith('A1') or not group or int(group[1]) != expected or int(group[2]) <= expected:
            return None
        label = rf'{group[1]}\.-{group[2]}\.\s*\(cancell?ed\)'
        if not re.fullmatch(label, block.text_content().strip(), re.I):
            return None
        expected = int(group[2]) + 1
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


def continued_declaration(page: Image.Image, count: int) -> bool:
    """An abstract can end on the left of the second front-matter page."""
    column = page.crop((240, 350, 1250, 1200))
    ink = ~np.asarray(column)
    rows = paragraph_labels._runs(ink.any(axis=1))
    expected = f"{count} Claim{'s' if count != 1 else ''}, No Drawings".encode()
    for i, (top, bottom) in enumerate(rows[1:-1], 1):
        if not (28 <= bottom-top <= 40 and top-rows[i-1][1] >= 40 and rows[i+1][0]-bottom >= 40):
            continue
        xs = np.flatnonzero(ink[top:bottom].any(axis=0))
        if abs((xs[0]+xs[-1])/2 + 240 - 776) > 15 or not 310 <= xs[-1]-xs[0] <= 525:
            continue
        band = column.crop((0, top-16, column.width, bottom+16))
        return all(b' '.join(read_band(band, mode).split()) == expected for mode in ('7', '6'))
    return False


def grant_pages(scans: list[Path], edition: str, count: int, declared: bool) -> bool:
    number = f'US {int(edition[2:-2]):,} {edition[-2:]}'
    expected = 1
    for position, path in enumerate(scans, 2):
        with Image.open(path) as page:
            if page.mode != '1' or page.size != folio_headers.SIZE:
                return False
            left = folio_headers.header(page)
            if left is None and expected == 1:
                # A sparse references page may be a drawing candidate. Require
                # the full publication identifier AND its printed page number.
                header = read_band(page.crop((830, 140, 1700, 344)), '6').decode('ascii', 'replace')
                if ' '.join(header.split()) != f'{number} Page {position}':
                    return False
                if position == 2 and not declared:
                    declared = continued_declaration(page, count)
                if not declared:
                    return False
            elif left == expected and declared:
                expected += 2
            else:
                return False
    return expected > 1


@lru_cache(maxsize=1)
def page_templates() -> np.ndarray:
    font = ImageFont.truetype(str(FONT), 50)
    masks = []
    for char in '0123456789I':
        glyph = Image.new('1', (60, 70))
        ImageDraw.Draw(glyph).text((0, 0), char, font=font, fill=1)
        masks.append(folio_headers._mask(glyph))
    return np.stack(masks)


def page_digit(mask: np.ndarray) -> int | None:
    templates = page_templates()
    if FONT.name == 'LiberationSerif-Regular.ttf':
        # Compare stroke placement across different serif shapes, as for
        # grant headers. Keep the capital I as a separate negative control.
        from scipy.ndimage import gaussian_filter
        delta = gaussian_filter(templates-mask, (0, 1.3, 1.3))
        errors = (delta**2).mean(axis=(1, 2))
        best, second = errors[:10].argsort()[:2]
        if errors[best] > .11 or errors[second]-errors[best] < .035:
            return None
        if best == 1:
            # A printed one has a left flag and no upper right crossbar.
            if mask[:5, :7].max() < .5 or mask[:5, -5:].max() > .25:
                return None
        if errors[10]-errors[best] < .008:
            return None
    else:
        errors = np.abs(templates-mask).mean(axis=(1, 2))
        best, second = errors.argsort()[:2]
        if best == 10 or errors[best] > .14 or errors[second]-errors[best] < .07:
            return None
    return int(best)


def printed_page(page: Image.Image) -> int | None:
    """Classify the centered page number independently of its expected position."""
    ink = ~np.asarray(page.crop((1170, 282, 1355, 348)))
    runs = paragraph_labels._runs(ink.any(axis=0))
    if not 1 <= len(runs) <= 3 or abs((runs[0][0]+runs[-1][1])/2 - 92.5) > 4:
        return None
    value = 0
    for i, (start, end) in enumerate(runs):
        glyph = ink[:, start:end]
        ys = np.flatnonzero(glyph.any(axis=1))
        if not (13 <= end-start <= 23 and 13 <= ys[0] <= 16 and 46 <= ys[-1] <= 49):
            return None
        mask = folio_headers._mask(Image.fromarray(glyph))
        digit = page_digit(mask)
        if digit is None or (not i and digit == 0):
            return None
        value = 10*value + digit
    return value


def application_pages(scans: list[Path], edition: str) -> bool:
    reference = None
    for position, path in enumerate(scans, 1):
        with Image.open(path) as page:
            if page.mode != '1' or page.size != folio_headers.SIZE or printed_page(page) != position:
                return False
            band = page.crop((200, 120, 2300, 282))
            if position == 1:
                if paragraph_labels.page_labels(page)[:2] != ['[0001]', '[0002]']:
                    return False
                header = read_band(band, '6').decode('ascii', 'replace')
                # The exact cover has already been verified. A serif 1 can
                # read as lowercase l in the repeated running header.
                if not re.match(rf'^US {edition[2:6]}/{edition[6:-2]} A[1l]\s', header):
                    return False
                reference = band.tobytes()
            elif band.tobytes() != reference:
                return False
    return reference is not None


def verify(scans: list[Path], *, edition: str, source: bytes) -> bool:
    """Only called on an identified cover without any printed sheet labels."""
    if len(scans) < 2 or not re.fullmatch(r'US(?:[1-9][0-9]*B[12]|[12]\d{10}A1)', edition):
        return False
    count = claim_count(source, edition)
    if not count:
        return False
    with Image.open(scans[0]) as cover:
        if cover.mode != '1' or cover.size != folio_headers.SIZE:
            return False
        band = read_band(cover.crop((1200, 0, 2530, 460)), '6').decode('ascii', errors='replace')
        if sources.cover_edition(band, edition) != edition:
            return False
        if edition.endswith('A1'):
            return application_pages(scans[1:], edition)
        return grant_pages(scans[1:], edition, count, declaration(cover, count))
