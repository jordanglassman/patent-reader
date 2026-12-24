"""Anonymous WO editions from Google Patents. Never query PATENTSCOPE."""
from contextvars import ContextVar
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import subprocess

import httpx
from lxml import html

from . import epo, google_html, wo_drawings
from .cache import Cache, digest
from .epo_transport import BoundedClient, HostedLimit, PublicationUnavailable
from .pdf_pages import render_page
from .service import Unresolved
from .traffic import Limited

VERSION = 'wo-google-2'
REVIEWS = json.loads(Path(__file__).resolve().parents[1].joinpath('evidence/wo-sheets.json').read_text())
REFERENCE: ContextVar[tuple[str, str, str] | None] = ContextVar('wo_reference', default=None)
CONFLICT = 'This WO publication does not match the EP reference.'
INVALID = 'Enter a WO publication number with a four-digit year and six-digit serial, optionally followed by A1 or A2.'


def key(value: str) -> str:
    value = value.strip()
    link = re.fullmatch(r'https://patents\.google\.com/patent/(WO[0-9A-Z]+)(?:/[a-z]{2})?/?(?:[?#].*)?', value, re.I)
    compact = re.sub(r'\s+', '', link[1] if link else value).upper()
    match = re.fullmatch(r'WO([0-9]{4})[/-]?([0-9]{6})(A[12])?', compact)
    if not match:
        raise ValueError(INVALID)
    return 'WO' + match[1] + match[2] + (match[3] or '')


def reference(cache: Cache, source: str, requested: str) -> tuple[str, str, str]:
    edition, revision = source.split('@')
    record = cache.find(edition, revision)
    if not record or not record.get('xml'):
        raise ValueError(CONFLICT)
    root = epo.parse(cache.read(record['xml']['sha256']) or b'', edition, record['metadata']['publication_date'])
    def field(path: str) -> str:
        nodes = root.findall('.//' + path)
        if len(nodes) != 1 or not nodes[0].text:
            raise ValueError(CONFLICT)
        return nodes[0].text
    number = field('B871/dnum/pnum')
    published = field('B871/date')
    application = field('B861/dnum/anum')
    if number != key(requested) or not re.fullmatch('WO[0-9]{10}', number):
        raise ValueError(CONFLICT)
    return number, date.fromisoformat(published).isoformat(), application


def check_link(record: dict) -> None:
    expected = REFERENCE.get()
    if expected is not None:
        m = record['metadata']
        application = (m.get('application_number') or '').removeprefix('PCT/').replace('/', '')
        if (record['number'], m['publication_date'], application) != expected:
            raise Unresolved({'wo': 'relationship_conflict'})


def pdf_url(value: str, edition: str) -> bool:
    return bool(re.fullmatch(r'https://patentimages\.storage\.googleapis\.com/(?:[0-9a-f]{2}/){3}'
                             r'[0-9a-f]{14}/' + re.escape(edition) + r'\.pdf', value))


class Client(BoundedClient):
    spacing = 2.0

    def page(self, requested: str) -> bytes | None:
        return self._transfer('https://patents.google.com/patent/' + key(requested) + '/en')

    def pdf(self, target: str, edition: str) -> bytes | None:
        if not pdf_url(target, key(edition)):
            raise ValueError('Invalid WO PDF URL')
        return self._transfer(target)


def inspect(data: bytes, requested: str) -> tuple[str, dict, str]:
    if not data or len(data) > 16 * 1024**2:
        raise ValueError('Invalid WO HTML')
    root = html.fromstring(data, parser=html.HTMLParser(encoding='utf-8', no_network=True))
    def values(xpath: str) -> list[str]:
        return [' '.join(e.text_content().split()) for e in root.xpath(xpath) if e.text_content().strip()]
    def one(name: str) -> str:
        found = values('//dd[@itemprop="' + name + '"]')
        if len(found) != 1:
            raise ValueError('Missing or ambiguous WO metadata')
        return found[0]
    edition = one('publicationNumber')
    if (not re.fullmatch('WO[0-9]{10}A[12]', edition) or requested not in (edition, edition[:-2])
            or one('countryCode') != 'WO' or root.xpath('//meta[@itemprop="kindCode"]/@content') != [edition[-2:]]
            or root.xpath('//meta[@itemprop="numberWithoutCodes"]/@content') != [edition[2:-2]]):
        raise ValueError('WO edition mismatch')
    def day(field: str) -> str | None:
        times = root.xpath('//dd/time[@itemprop="'+field+'"]')
        if len(times) == 1 and times[0].get('datetime') == times[0].text_content().strip():
            return date.fromisoformat(times[0].get('datetime')).isoformat()
        return None
    published = day('publicationDate')
    if not published or published[:4] != edition[2:6]:
        raise ValueError('WO publication date mismatch')
    titles = values('//article/*[@itemprop="title"]')
    sources = set(root.xpath('//section[@itemprop="claims" or @itemprop="description"]//*[@load-source]/@load-source'))
    languages = set(values('//section//*[@itemprop="translatedLanguage"]'))
    translated = ', '.join(sorted(languages)) or None
    if root.xpath('//*[@class="google-src-text"]') and not translated:
        raise ValueError('Unidentified translation')
    origin = 'WIPO-OCR' if 'WIPO-OCR' in sources else 'WIPO-XML' if sources == {'WIPO-XML'} else 'Google Patents'
    m = dict(title=titles[0] if len(titles)==1 else None, publication_date=published,
             application_publication_date=published, application_number=one('applicationNumber'),
             filing_date=day('filingDate'), inventors=values('//dd[@itemprop="inventor"]'),
             applicants=values('//dd[@itemprop="applicant"]'), wo_source=origin, wo_translation=translated)
    links = root.xpath('//a[@itemprop="pdfLink"]/@href')
    if (len(links) != 1 or not pdf_url(links[0], edition)
            or root.xpath('//meta[@name="citation_pdf_url"]/@content') != links):
        return edition, m, ''
    return edition, m, links[0]


def verified(data: bytes, edition: str, published: str) -> bool:
    if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]:
        return False
    pin = REVIEWS.get(edition, {})
    if pin.get('pdf') == digest(data):
        return pin['date'] == published
    # Limit recognition to the cover publication fields. Never read patent text by OCR.
    for scale in (2100, 2600):
        band = subprocess.run(['pdftoppm', '-scale-to', str(scale), '-f', '1', '-l', '1',
                               '-singlefile', '-H', str(scale//5), '-gray', '-'],
                              input=data, capture_output=True, timeout=12, check=True).stdout
        text = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', '6'], input=band,
                              capture_output=True, timeout=10, check=True).stdout.decode()
        ids = re.findall(r'\bWO\s*([0-9]{4})\s*/\s*([0-9]{6})\s*A([12Il])\b', text, re.I)
        normalized = {'WO'+y+n+'A'+('2' if k=='2' else '1') for y,n,k in ids}
        dates = set(re.findall(r'[0-9]{2}\.[0-9]{2}\.[0-9]{4}', text))
        if normalized and normalized != {edition}:
            return False
        if dates and dates != {date.fromisoformat(published).strftime('%d.%m.%Y')}:
            return False
        if normalized and dates:
            return True
    return False


def retrieve(cache: Cache, client: Client, requested: str) -> dict:
    raw = client.page(requested)
    if not raw:
        raise PublicationUnavailable('WO publication unavailable')
    edition, metadata, target = inspect(raw, requested)
    at = datetime.now(timezone.utc).isoformat()
    record = dict(edition=edition, number=edition[:-2], processor=VERSION, metadata=metadata)
    check_link(record)
    doc = google_html.normalize(raw, edition, international=True)
    doc.revision = VERSION + ':' + digest(raw)
    if metadata['wo_source'] == 'WIPO-OCR':
        doc.warn('wo_ocr', 'description/claims')
    if metadata['wo_translation']:
        doc.warn('wo_translation', 'description/claims')
    record['html'] = dict(url='https://patents.google.com/patent/'+requested+'/en',
                          at=at, sha256=cache.put(raw))
    if doc.sections:
        record['text'] = dict(sha256=cache.put(doc.serialize().encode()), version=doc.revision,
                              warnings=sorted({d.code for d in doc.diagnostics}))
    if not target:
        return record
    try:
        pdf = client.pdf(target, edition)
        if not pdf or not verified(pdf, edition, metadata['publication_date']):
            record['pdf_issue'] = 'unverified_wo'
            return record
        record['pdf'] = dict(sha256=cache.put(pdf), at=at, url=target)
        extract_drawings(cache, record, pdf)
    except HostedLimit:
        raise
    except Limited:
        record['pdf_issue'] = 'wo_limited'
    except (OSError, httpx.HTTPError, subprocess.SubprocessError, ValueError):
        if 'pdf' not in record:
            record['pdf_issue'] = 'unverified_wo'
    return record


def extract_drawings(cache: Cache, record: dict, pdf: bytes) -> None:
    checksum = record['pdf']['sha256']
    if digest(pdf) != checksum:
        raise ValueError('WO PDF checksum mismatch')
    pin = REVIEWS.get(record['edition'], {})
    reviewed = pin.get('pdf') == checksum
    pages = (list(range(pin['first'], pin['last']+1)) if reviewed else wo_drawings.detect(pdf))
    if pages:
        sheets = []
        remaining = 80 * 1024**2
        for index, page in enumerate(pages, 1):
            image = render_page(pdf, page)
            remaining -= len(image)
            if remaining < 0:
                raise ValueError('WO drawing limit reached')
            sheets.append(dict(page=page, printed=None if reviewed else [index, len(pages)],
                               sha256=cache.put(image)))
        version = 'wo-reviewed-1' if reviewed else wo_drawings.VERSION
        record['drawings'] = dict(version=version+':'+checksum, sheets=sheets, warning='')
    record['wo_drawing_check'] = wo_drawings.VERSION+':'+checksum
