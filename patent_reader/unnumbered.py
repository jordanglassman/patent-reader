"""Independent evidence for a single unnumbered US application drawing page."""
from datetime import datetime
from io import BytesIO
from pathlib import Path
import re

from lxml import html
from PIL import Image

from detect import read_band
from . import figures, paragraph_labels

VERSION = 'single-drawing-3'


def singular_intro(section, lines: list) -> bool:
    """Allow a singular preamble only when the sole reference is in the next item."""
    if len(lines) != 2 or len(section.xpath('.//figref')) != 1:
        return False
    headings = section.xpath('./heading')
    if len(headings) != 1 or ' '.join(headings[0].text_content().lower().split()) != (
            'brief description of the figure'):
        return False
    refs = lines[1].xpath('./div/figref')
    if len(refs) != 1:
        return False
    intro = ' '.join(lines[0].text_content().split())
    if not re.match(r'^The accompanying figure\b', intro, re.I) or re.search(r'\d', intro):
        return False
    # The caption can contain numbers such as formulation examples 1a and 1b.
    # Reject extra figure references, plurals and sheet references.
    caption = ' '.join(lines[1].xpath('.//text()[not(ancestor::figref)]')).strip()
    if re.search(r'\b(?:figs?|figures?|sheets?)\b', caption, re.I):
        return False
    if re.match(r'(?:and\b|to\b|through\b|[,/&–-])\s*\d', caption, re.I):
        return False
    return not re.search(r'\b(?:figs?|figures|sheets?)\b|\bfigure\s+[a-z]\b', intro, re.I)


def described_figures(source: bytes) -> list[str]:
    """Accept only a complete list of individual numbered figure descriptions."""
    root = html.fromstring(source, parser=html.HTMLParser(encoding='utf-8', no_network=True))
    sections = root.xpath('//description-of-drawings')
    if len(sections) != 1:
        return []
    lines = sections[0].xpath('./li')
    if len(lines) == 2 and not lines[0].xpath('.//figref') and len(lines[1].xpath('.//figref')) == 1:
        intro = ' '.join(lines[0].text_content().split())
        if (intro.startswith(('The accompanying drawings constituting ', 'To illustrate the technical solutions '))
                and not re.search(r'\d|\b(?:figs?|figures?|sheets?)\b', intro, re.I)):
            lines = lines[1:]
    if singular_intro(sections[0], lines):
        lines = lines[1:]
    if len(lines) != len(sections[0].xpath('.//figref')):
        return []
    labels = []
    for line in lines:
        refs = line.xpath('./div/figref')
        if len(refs) != 1:
            return []
        match = re.fullmatch(r'FIG\.?\s*(\d+)', refs[0].text_content().strip(), re.I)
        if not match or match[1] != str(len(labels) + 1):
            return []
        if re.match(r'\s*(?:(?:and|to|through|or)\s+|[-–,/]\s*)(?:fig\.?\s*)?\d', refs[0].tail or '', re.I):
            return []
        labels.append(match[1])
    return labels


def verify(sheet: Path, following: Path, edition: str, published: str, source: bytes) -> bool:
    if not re.fullmatch(r'US\d{11}A1', edition) or not paragraph_labels.HEADER_FONT.is_file():
        return False
    expected = described_figures(source)
    if not expected:
        return False
    with Image.open(following) as page:
        if paragraph_labels.page_labels(page)[:2] != ['[0001]', '[0002]']:
            return False
    with Image.open(sheet) as page:
        w, h = page.size
        band = page.crop((int(w*.07), int(h*.058), int(w*.94), int(h*.095)))
        header = ' '.join(read_band(band, '7').decode('ascii', errors='replace').split())
        # No intervening sheet count or unreadable tokens. Tesseract reads A1 as Al.
        match = re.fullmatch(
            r'Patent Application Publication ([A-Z][a-z]{2})\.? (\d{1,2}, \d{4}) US (\d{4})/(\d{7}) A[1l]',
            header)
        if not match or f'US{match[3]}{match[4]}A1' != edition:
            return False
        if datetime.strptime(f'{match[1]} {match[2]}', '%b %d, %Y').date().isoformat() != published:
            return False
        ink = page.crop((100, 350, w-100, h-100)).getextrema() if (w, h) == (2560, 3300) else None
        png = BytesIO()
        page.save(png, format='PNG')
    labels = [hit['label'] for hit in figures.detect(png.getvalue())]
    if labels or expected != ['1']:
        return labels == expected
    # A single uncaptioned or rotated diagram can be verified independently
    # by the exact cover and sheet filenames, plus the structured references.
    if ink != (0, 255):
        return False
    root = html.fromstring(source, parser=html.HTMLParser(encoding='utf-8', no_network=True))
    prefix = edition + '-' + published.replace('-', '') + '-D'
    images = root.xpath('//*[@itemprop="images"]//img/@src')
    refs = root.xpath('//figref')
    ids = root.xpath('//dd[@itemprop="publicationNumber"]')
    if len(ids) != 1 or ids[0].text_content().strip() != edition:
        return False
    return (len(refs) >= 2 and all(re.fullmatch(r'FIG\.?\s*1', ref.text_content().strip(), re.I)
                                   for ref in refs)
            and [url.rsplit('/', 1)[-1] for url in images] ==
            [prefix+'00000.png', prefix+'00001.png'])
