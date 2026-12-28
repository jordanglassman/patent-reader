"""Require evidence for every page before clearing a US drawing warning."""
from datetime import date
from functools import lru_cache
from pathlib import Path
import re

from lxml import etree, html
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from detect import read_band
from . import grant_notices, folio_headers, paragraph_labels, sources
from .folio_fonts import FONT

VERSION = 'no-drawings-6'


EXTERNAL_FIGURES = re.compile(
    r'\b(?:figs?\.|figures?)\s*\d+[a-z]?(?:\s*[-–]\s*\d+[a-z]?)?\s+of\s+'
    r'(?P<publication>WO\s?(?:\d{2}|[12]\d{3})/\d{6}(?:\s?A[12])?'
    r'|EP\s?\d{7}\s?[AB][12]'
    r'|US\s?(?:[12]\d{3}/?\d{7}\s?A[19]|\d{7,8}\s?B[12]))\b', re.I)


def without_external_figures(text: str, edition: str) -> str:
    """Only disregard explicit citations to a different publication."""
    def replace(match: re.Match[str]) -> str:
        publication = re.sub(r'[\s/]', '', match['publication']).upper()
        return match[0] if publication[:-2] == edition[:-2] else ''
    return EXTERNAL_FIGURES.sub(replace, text)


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
        # Reject real figure references even when process terminology also occurs.
        text = re.sub(r'(?i)\b(?:drawing with an electron beam|'
                      r'drawing or the like with an electron beam|significant figures|'
                      r'drawing of a molecule|drawings of the structures)\b', '', text)
        text = re.sub(r'(?i)\bdrawing \(exposure\)(?=\s)', '', text)
        if edition.endswith('A1'):
            # Exclude only explicit external citations and generic sentences.
            # Any other figure mention or structured figure evidence still vetoes absence.
            text = without_external_figures(text, edition)
            text = text.replace('All values in the text and figures are expressed as mean±SEM.', '')
            text = text.replace(
                'The details of one or more embodiments of the invention are set forth in the '
                'accompanying drawings and the description below. Other features, objects, and '
                'advantages of the invention will be apparent from the description and drawings, '
                'and from the claims.', '')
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
    for i, (block, n) in enumerate(zip(blocks, numbers)):
        if n in (str(expected), f'{expected:05d}'):
            expected += 1
            continue
        # A duplicate printed claim carries a disambiguating suffix in HTML.
        # Leave the text processor's independent claim conflict intact.
        if (edition.endswith('A1') and i and numbers[i-1] == f'{expected-1:05d}'
                and n == f'{expected-1:05d}-1'
                and re.match(rf'^{expected-1}\.\s', block.text_content().strip())):
            continue
        # Some applications group consecutive cancelled claims into one block.
        group = re.fullmatch(r'(\d{1,5})-(\d{1,5})', n)
        if not edition.endswith('A1') or not group or int(group[1]) != expected or int(group[2]) <= expected:
            return None
        label = rf'{group[1]}\.-{group[2]}\.\s*\(cancell?ed\)'
        compact = rf'{int(group[1])}-{int(group[2])}\.\s*\(cancell?ed\)'
        if not re.fullmatch(f'(?:{label}|{compact})', block.text_content().strip(), re.I):
            return None
        expected = int(group[2]) + 1
    return len(numbers)


def declaration(cover: Image.Image, count: int, *, single: bool = False) -> bool:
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
    if top - rows[last] < h * .008 or not h * .007 <= bottom - top <= h * .014:
        return False
    xs = np.flatnonzero(ink[top:bottom].any(axis=0))
    center = (xs[0] + xs[-1]) / 2 + w / 2
    if not (.65 * w < center < .72 * w and .12 * w < xs[-1] - xs[0] < .22 * w):
        return False
    band = column.crop((0, top - 12, column.width, bottom + 12))
    label = '1 Drawing Sheet' if single else 'No Drawings'
    expected = f"{count} Claim{'s' if count != 1 else ''}, {label}".encode()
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


def grant_pages(scans: list[Path], edition: str, count: int, declared: bool,
                pdf: Path | None = None) -> bool:
    number = f'US {int(edition[2:-2]):,} {edition[-2:]}'
    expected = 1
    for position, path in enumerate(scans, 2):
        with Image.open(path) as page:
            if page.mode != '1':
                return False
            left = folio_headers.header(page)
            if page.size not in folio_headers.COLUMN_SHIFT and expected == 1:
                return False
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
            elif left is None and expected > 1 and pdf is not None:
                # Only a fully verified suffix can follow the last column pair.
                trailing = list(range(position, len(scans) + 2))
                if len(trailing) > grant_notices.MAX_CERTIFICATE_PAGES:
                    return False
                notices = grant_notices.detect(pdf, edition, '', position-1, trailing)
                return trailing == [n for notice in notices if notice['kind'] == 'correction'
                                    for n in range(notice['page'], notice.get('endPage', notice['page'])+1)]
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
        normal = 13 <= ys[0] <= 16 and 46 <= ys[-1] <= 49
        raised = 10 <= ys[0] <= 12 and 43 <= ys[-1] <= 46
        if not (13 <= end-start <= 23 and (normal or raised)):
            return None
        mask = folio_headers._mask(Image.fromarray(glyph))
        digit = page_digit(mask)
        if digit is None and raised:
            # The older serif 1 has a flag at upper left, unlike capital I.
            errors = np.abs(page_templates()-mask).mean(axis=(1, 2))
            best, second = errors.argsort()[:2]
            if (best == 1 and errors[1] < .11 and errors[second]-errors[1] > .03
                    and mask[:5, :7].max() > .5 and mask[:5, -5:].max() < .25):
                digit = 1
            elif best == 8 and errors[8] < .15 and errors[second]-errors[8] > .12:
                digit = 8
        if digit is None or (not i and digit == 0):
            return None
        value = 10*value + digit
    return value


def raised_counter(page: Image.Image, digits: int) -> bool:
    """Require the isolated, raised numeral shapes of older application headers."""
    ink = ~np.asarray(page.crop((1170, 282, 1355, 348)))
    runs = paragraph_labels._runs(ink.any(axis=0))
    if len(runs) != digits or abs((runs[0][0]+runs[-1][1])/2 - 92.5) > 4:
        return False
    for start, end in runs:
        ys = np.flatnonzero(ink[:, start:end].any(axis=1))
        if not (13 <= end-start <= 23 and 10 <= ys[0] <= 12 and 43 <= ys[-1] <= 46):
            return False
    return True


def counter_matches(page: Image.Image, number: int) -> bool:
    counter = page.crop((1170, 282, 1355, 348))
    return all(read_band(counter, mode).strip() == str(number).encode() for mode in ('7', '6'))


def application_pages(scans: list[Path], edition: str, gaps: list[dict] | None = None) -> bool:
    """Accept one corroborated skip only if the caller can preserve the warning."""
    gap = None
    reference = None
    reference_size = None
    for position, path in enumerate(scans, 1):
        with Image.open(path) as page:
            if page.mode != '1' or page.size not in (folio_headers.SIZE, (2550, 3300)):
                return False
            number = printed_page(page)
            band = page.crop((200, 120, 2300, 282))
            expected = position + int(gap is not None)
            if (gaps is not None and gap is None and number == position + 1
                    and 1 < position < len(scans) and page.size == reference_size
                    and band.tobytes() == reference):
                with Image.open(scans[position-2]) as previous:
                    if not (counter_matches(previous, position-1) and counter_matches(page, number)):
                        return False
                gap = dict(beforePage=position, afterPage=position+1,
                           beforePrinted=position-1, afterPrinted=number)
                continue
            # Never overrule a readable conflict. On narrower scans verify both
            # the running header and counter, even if the template recognized it.
            if number is not None and number != expected:
                return False
            if reference is not None and page.size != reference_size:
                if page.size != (2550, 3300) or band.getextrema()[0] != 0:
                    return False
                if not counter_matches(page, expected):
                    return False
                if read_band(band, '6').decode('ascii', 'replace') != header:
                    return False
                continue
            if number is None:
                # Some serif fonts reject a raised 5. Require the original
                # header, full digit geometry and two exact counter readings.
                if (reference is None or band.tobytes() != reference
                        or not raised_counter(page, len(str(expected)))
                        or not counter_matches(page, expected)):
                    return False
            if position == 1:
                if paragraph_labels.page_labels(page)[:2] != ['[0001]', '[0002]']:
                    return False
                header = read_band(band, '6').decode('ascii', 'replace')
                # The exact cover has already been verified. A serif 1 can
                # read as lowercase l in the repeated running header.
                if not re.match(rf'^US {edition[2:6]}/{edition[6:-2]} A[1l]\s', header):
                    return False
                reference = band.tobytes()
                reference_size = page.size
            elif band.tobytes() != reference:
                return False
    if gap and gaps is not None:
        gaps.append(gap)
    return reference is not None


def verify(scans: list[Path], *, edition: str, source: bytes, pdf: Path | None = None,
           published: str | None = None, gaps: list[dict] | None = None) -> bool:
    """Only called on an identified cover without any printed sheet labels."""
    if len(scans) < 2 or not re.fullmatch(r'US(?:[1-9][0-9]*B[12]|[12]\d{10}A1)', edition):
        return False
    count = claim_count(source, edition)
    if not count:
        return False
    with Image.open(scans[0]) as cover:
        if cover.mode != '1' or cover.size not in folio_headers.COLUMN_SHIFT:
            return False
        band = read_band(cover.crop((1200, 0, 2530, 460)), '6').decode('ascii', errors='replace')
        try:
            matched = sources.cover_edition(band, edition)
        except sources.ConflictingEdition:
            # Reuse the PDF verifier's independent literal suffix check
            # only when the cover has the correct number and ambiguous A1.
            ids = re.findall(r'US([0-9]+A[1lI])\.?$', re.sub(r'[ ,/]', '', band), re.M)
            if (not edition.endswith('A1') or not ids or not pdf or not published
                    or any('US'+v[:-1]+'1' != edition for v in ids)
                    or not all(v[-1] in 'lI' for v in ids)):
                raise
            literal = sources.verify_pdf(pdf.read_bytes(), edition, published)
            # Keep every constraint from the original crop, including conflicts.
            matched = sources.cover_edition(band + '\n' + literal, edition, published)
        if matched != edition:
            return False
        if edition.endswith('A1'):
            return application_pages(scans[1:], edition, gaps)
        return grant_pages(scans[1:], edition, count, declaration(cover, count), pdf)


def verified_layout(scans: list[Path], pdf: Path, *, edition: str, source: bytes,
                    published: str | None, gaps: list[dict] | None = None) -> list[int] | None:
    """Return verified drawing positions, an empty list for proven absence, or None."""
    if verify(scans, edition=edition, source=source, pdf=pdf, published=published, gaps=gaps):
        return []
    if not published or not re.fullmatch(r'US[1-9][0-9]*B[12]', edition) or len(scans) < 3:
        return None
    try:
        root = html.fromstring(source, parser=html.HTMLParser(encoding='utf-8', no_network=True))
    except etree.LxmlError:
        return None
    ids = root.xpath('//dd[@itemprop="publicationNumber"]')
    claims = root.xpath('//section[@itemprop="claims"]//*[@class="claim" and @num]')
    counts = root.xpath('//section[@itemprop="claims"]//*[@itemprop="count"]')
    if (len(ids) != 1 or ids[0].text_content().strip() != edition or not claims
            or len(counts) != 1 or counts[0].text_content().strip() != str(len(claims))
            or not root.xpath('//figref')):
        return None
    with Image.open(scans[0]) as cover:
        if (cover.mode != '1' or cover.size != folio_headers.SIZE or
                not declaration(cover, len(claims), single=True)):
            return None
        band = read_band(cover.crop((1200, 0, 2530, 460)), '6').decode('ascii', 'replace')
        if sources.cover_edition(band, edition) != edition:
            return None
    number = f'US {int(edition[2:-2]):,} {edition[-2:]}'
    for position, path in enumerate(scans[1:-1], 2):
        with Image.open(path) as page:
            if page.mode != '1' or page.size != folio_headers.SIZE or folio_headers.header(page):
                return None
            header = ' '.join(read_band(page.crop((140, 130, 2420, 350)), '6').decode('ascii', 'replace').split())
            if header == f'{number} Page {position}':
                continue
            issued = date.fromisoformat(published)
            if (header != f'U.S. Patent {issued:%b}. {issued.day}, {issued.year} {number}'
                    or page.crop((100, 350, 2460, 3200)).getextrema() != (0, 255)):
                return None
        # The sole sheet must immediately precede the first printed column pair.
        with Image.open(scans[position]) as following:
            if folio_headers.header(following) != 1:
                return None
        return [position] if grant_pages(scans[position:], edition, len(claims), True) else None
    return None
