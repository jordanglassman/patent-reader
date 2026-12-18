"""Independent evidence for a single unnumbered US application drawing page."""
from datetime import datetime
from io import BytesIO
from pathlib import Path
import re

from lxml import html
from PIL import Image

from detect import read_band
from . import figures, paragraph_labels

VERSION = 'single-drawing-1'


def described_figures(source: bytes) -> list[str]:
    """Accept only a complete list of individual numbered figure descriptions."""
    root = html.fromstring(source, parser=html.HTMLParser(encoding='utf-8', no_network=True))
    sections = root.xpath('//description-of-drawings')
    if len(sections) != 1:
        return []
    lines = sections[0].xpath('./li')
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
        png = BytesIO()
        page.save(png, format='PNG')
    return [hit['label'] for hit in figures.detect(png.getvalue())] == expected
