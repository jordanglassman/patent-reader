"""Anonymous public inputs. All outbound locations are constructed locally."""
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time

import httpx
from lxml import html

from drawings import SharedScans, extract
from probe import normalize
from . import historical


@dataclass(frozen=True)
class Download:
    data: bytes
    url: str
    at: str


# Recognition only. Never route foreign identifiers through a US provider.
FOREIGN_PREFIXES = frozenset("""
    AR AT AU BE BR CA CH CL CN CO CZ DE DK EA EP ES FI FR GB HK HU ID IE IL IN
    IT JP KR MX MY NL NO NZ OA PH PL PT RO RU SE SG SU TH TR TW UA VN WO ZA
""".split())


class UnsupportedJurisdiction(ValueError):
    def __init__(self, publication: str):
        self.publication = publication
        super().__init__('Only US documents are supported')


def identifier(value: str) -> str:
    value = value.strip()
    if value.startswith('https://patents.google.com/patent/'):
        value = value.split('?', 1)[0].split('#', 1)[0]
    else:
        value = re.sub(r'\s+', '', value)
    if not value.isascii():
        raise ValueError('Unsupported identifier')
    url = re.fullmatch(r'https://patents\.google\.com/patent/([A-Za-z0-9]+)(?:/[a-z]{2}(?:-[A-Za-z]+)?)?/?', value)
    candidate = (url[1] if url else value).upper()
    match = re.fullmatch(r'([A-Z]{2})-?[0-9]{1,12}(?:[/-][0-9]{1,8})?(?:[A-Z][0-9]?)?', candidate)
    if match and match[1] in FOREIGN_PREFIXES:
        raise UnsupportedJurisdiction(candidate.replace('/', '').replace('-', ''))
    return normalize(value)


def number(edition: str) -> str:
    return re.match(r'US[0-9]+', edition)[0]


def download(key: str, kind: str) -> Download:
    if identifier(key) != key:
        raise ValueError('Invalid source key')
    if kind == 'html':
        url = f'https://patents.google.com/patent/{key}/en'
    elif kind == 'pdf':
        url = 'https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/' + number(key)[2:].zfill(7)
    else:
        raise ValueError('Unknown artifact')
    return _download(url)


def google_pdf_url(data: bytes, edition: str) -> str | None:
    """Use only unambiguous first-party links from edition-checked HTML."""
    root = html.fromstring(data, parser=html.HTMLParser(encoding='utf-8', no_network=True))
    links = set(root.xpath('//a[@itemprop="pdfLink"]/@href | //meta[@name="citation_pdf_url"]/@content'))
    if len(links) != 1:
        return None
    url = str(links.pop())
    return url if _google_asset(url, edition) else None


def _google_asset(url: str, edition: str) -> bool:
    if not re.fullmatch(r'US[0-9]+(?:A[19]?|B[12])', edition):
        return False
    match = re.fullmatch(r'https://patentimages\.storage\.googleapis\.com/'
                         r'(?:[0-9a-f]{2}/){3}[0-9a-f]{14}/(US[0-9]+(?:A[19]?|B[12])?)\.pdf', url)
    return bool(match and match[1] in (edition, number(edition)))


def download_google(url: str, edition: str) -> Download:
    if not _google_asset(url, edition):
        raise ValueError('Invalid Google PDF location')
    return _download(url)


def _download(url: str) -> Download:
    started = time.monotonic()
    at = datetime.now(timezone.utc).isoformat()
    with httpx.stream('GET', url, timeout=20, trust_env=False, follow_redirects=False) as response:
        response.raise_for_status()
        data = bytearray()
        for block in response.iter_bytes(65536):
            if len(data) + len(block) > 64_000_000 or time.monotonic() - started > 60:
                raise ValueError('Download limit exceeded')
            data.extend(block)
    return Download(bytes(data), url, at)


def inspect_html(data: bytes, key: str) -> tuple[str, dict]:
    root = html.fromstring(data, parser=html.HTMLParser(encoding='utf-8', no_network=True))
    ids = root.xpath('//dd[@itemprop="publicationNumber"]')
    edition = ids[0].text_content().strip() if len(ids) == 1 else ''
    if (not re.fullmatch(r'US[0-9]+(?:A[19]?|B[12])', edition)
            or identifier(edition) != edition or key not in (edition, number(edition))):
        raise ValueError('Edition mismatch')

    def values(xpath: str) -> list[str]:
        return [' '.join(n.text_content().split()) for n in root.xpath(xpath) if n.text_content().strip()]

    def unique(items: list[str]) -> str | None:
        return items[0] if len(set(items)) == 1 else None

    def iso(value: str | None) -> str | None:
        if value:
            try:
                return datetime.strptime(value, '%Y-%m-%d').date().isoformat()
            except ValueError:
                pass
        return None

    publication = iso(unique(values('//dd/time[@itemprop="publicationDate"]')))
    filing = iso(unique(values('//dd/time[@itemprop="filingDate"]')))
    applications = set(values('//dd[@itemprop="directAssociations"]//*[@itemprop="publicationNumber"]'))
    applicants = values('//dd[@itemprop="applicant"]')
    filed_by = []
    grants = []
    published = []
    for event in root.xpath('//dd[@itemprop="events"]'):
        kind = event.xpath('normalize-space(./*[@itemprop="type"])')
        day = iso(event.xpath('normalize-space(./time[@itemprop="date"])'))
        if not day:
            continue
        if kind == 'filed' and day == filing:
            title = event.xpath('normalize-space(./*[@itemprop="title"])')
            prefix = 'Application filed by '
            if title.startswith(prefix) and title[len(prefix):] not in ('Individual', 'Unknown'):
                filed_by.append(title[len(prefix):])
        elif kind == 'granted':
            grants.append(day)
        elif kind == 'publication':
            link = event.xpath('normalize-space(./*[@itemprop="documentId"])')
            match = re.fullmatch(r'patent/(US\d{11}A1)/en', link)
            if match and match[1] in applications:
                published.append(day)

    is_application = edition.endswith(('A1', 'A9'))
    return edition, dict(
        title=unique(values('//article/*[@itemprop="title"]')),
        inventors=values('//dd[@itemprop="inventor"]'),
        publication_date=publication,
        application_number=unique(values('//dd[@itemprop="applicationNumber"]')),
        filing_date=filing,
        applicants=applicants or list(dict.fromkeys(filed_by)),
        applicant_from_filing=bool(filed_by and not applicants),
        application_publication_date=publication if is_application else unique(published),
        grant_date=unique(grants) if is_application or grants else publication,
    )


class UnrecognizedHeader(ValueError):
    """A readable PDF without an identifiable edition in the cover band."""


class ConflictingEdition(ValueError):
    """A different or ambiguous edition must never be offered as a preview."""


class InvalidPdf(ValueError):
    """The response is not a complete PDF."""


def ambiguous_grant_suffix(band: str, key: str) -> bool:
    """A scanned A can resemble 4. Never infer a kind code from that glyph."""
    return bool(re.fullmatch(r'US[1-9]\d*A', key)
                and len(re.findall(r'US\s*\d', band)) == 1
                and re.search(rf'^US0*{key[2:-1]}4[.,]?$', band, re.MULTILINE))


def cover_edition(band: str, key: str, publication_date: str | None = None) -> str:
    """A bare printed grant number requires independent structured corroboration."""
    # Keep ambiguous OCR readings as constraints, never as proof of identity.
    uncertain = set()
    matches = set()
    numbers = set()
    dates = set()
    for line in band.splitlines():
        compact = re.sub(r'[ ,/]', '', line)
        match = re.search(r'US0*([1-9][0-9]*)(A[19]?|B[12])\.?$', compact)
        if match:
            matches.add('US' + match[1] + match[2])
        ambiguous = re.search(r'(US[12][0-9]{10})A[lI]\.?$', compact)
        if ambiguous:
            uncertain.add(ambiguous[1] + 'A1')
        label = re.search(r'Patent Number:\s*([1-9]\d{0,2}(?:,\d{3})+)\.?\s*$', line)
        if label:
            numbers.add('US' + label[1].replace(',', ''))
        date = re.search(r'Date of Patent:\s*\*?([A-Z][a-z]{2})[.,]? (\d{1,2}), (\d{4})\.?\s*$', line)
        if date:
            try:
                dates.add(datetime.strptime(' '.join(date.groups()), '%b %d %Y').date().isoformat())
            except ValueError as exc:
                raise ConflictingEdition('Unreadable PDF grant date') from exc
        published = re.search(r'Pub\. Date:\s*([A-Z][a-z]{2,8})\.? (\d{1,2}), (\d{4})\.?\s*$', line)
        if published and publication_date:
            try:
                day = datetime.strptime(' '.join((published[1][:3], *published.groups()[1:])), '%b %d %Y')
            except ValueError:
                continue
            if day.date().isoformat() != publication_date:
                raise ConflictingEdition('PDF publication date mismatch')
    if publication_date and dates - {publication_date}:
        raise ConflictingEdition('PDF grant date mismatch')
    if uncertain and uncertain != matches:
        raise ConflictingEdition('Unconfirmed PDF publication suffix')
    if (not matches and re.fullmatch(r'US[1-9]\d*A', key)
            and numbers == {number(key)} and dates == {publication_date}
            and not re.search(r'US\s*0*\d', band)):
        return key
    if not matches:
        bare = {'US' + n.replace(',', '') for n in re.findall(
            r'(?<![\d,])[1-9]\d{0,2}(?:,\d{3}){1,}(?![\d,])', band)}
        if (any(n != number(key) for n in numbers | bare)
                or (publication_date and dates - {publication_date})
                or re.search(r'US\s*0*\d', band)):
            raise ConflictingEdition('Conflicting or ambiguous PDF identifier')
        raise UnrecognizedHeader('Unrecognized PDF cover layout')
    if len(matches) != 1:
        raise ConflictingEdition('Multiple PDF identifiers')
    edition = matches.pop()
    if (identifier(edition) != edition or key not in (edition, number(edition))
            or numbers and numbers != {number(edition)}):
        raise ConflictingEdition('PDF edition mismatch')
    return edition


def verify_pdf(data: bytes, key: str, publication_date: str | None = None) -> str:
    """Accept an exact reviewed scan or inspect the upper-right identifier band."""
    # This drawing-first grant prints only a bare number and date. Both
    # pages 1 and 2 independently identify the exact reviewed PDF.
    if sha256(data).hexdigest() == historical.PDF:
        if (key not in (historical.EDITION, number(historical.EDITION))
                or publication_date not in (None, historical.DATE)):
            raise ConflictingEdition('PDF edition mismatch')
        return historical.EDITION
    if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-1024:]:
        raise InvalidPdf('Invalid PDF')
    with TemporaryDirectory() as tmp:
        pdf = Path(tmp) / 'source.pdf'
        pdf.write_bytes(data)
        subprocess.run(['pdfinfo', str(pdf)], check=True, capture_output=True, timeout=15)
        def read_header(scale: int, mode: int) -> str:
            crop = subprocess.run(['pdftoppm', '-singlefile', '-scale-to', str(scale),
                                   '-x', str(scale*36//100), '-y', '0', '-W', str(scale*44//100),
                                   '-H', str(scale*144//1000), '-gray', str(pdf)],
                                  check=True, capture_output=True, timeout=20)
            result = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', str(mode)],
                                    input=crop.stdout, check=True, capture_output=True, timeout=15)
            return result.stdout.decode()

        band = read_header(2500, 6)
        if publication_date and ambiguous_grant_suffix(band, key):
            # Independently verify the labeled number and date before retrying.
            labels = re.sub(rf'^US0*{key[2:-1]}4[.,]?$', '', band, flags=re.MULTILINE)
            try:
                cover_edition(labels, key, publication_date)
            except UnrecognizedHeader as exc:
                raise ConflictingEdition('Unconfirmed PDF grant suffix') from exc
            reread = read_header(3500, 6)
            if (len(re.findall(r'US\s*\d', reread)) != 1
                    or not re.search(rf'^US0*{key[2:]}\.?$', reread, re.MULTILINE)):
                raise ConflictingEdition('Unconfirmed PDF grant suffix')
            return cover_edition(reread, key, publication_date)
        # Sparse layout can separate the printed identifier from the barcode.
        # Retry only ambiguous A1 suffixes and require a literal match in the reread.
        compact = re.sub(r'[ ,/]', '', band)
        if (re.fullmatch(r'US[12][0-9]{10}(?:A1)?', key)
                and re.search(rf'{number(key)}A[lI]\.?$', compact, re.MULTILINE)
                and not re.search(rf'{number(key)}A1\.?$', compact, re.MULTILINE)):
            band += '\n' + read_header(2500, 11)
            if not re.search(rf'{number(key)}A1\.?$', re.sub(r'[ ,/]', '', band), re.MULTILINE):
                # A higher resolution often separates the last 1 from a narrow l.
                band += '\n' + read_header(3000, 6)
    return cover_edition(band, key, publication_date)


def sheets(data: bytes, *, verify_single: Callable[[Path, Path], bool] | None = None,
           verify_layout: Callable[[list[Path], Path], list[int] | None] | None = None,
           shared: SharedScans | None = None) -> tuple[list[dict], str, bool]:
    with TemporaryDirectory() as tmp:
        pdf = Path(tmp) / 'source.pdf'
        pdf.write_bytes(data)
        folder = Path(tmp) / 'images'
        index = extract(pdf, folder, verify_single=verify_single, verify_layout=verify_layout, shared=shared)
        return [dict(page=s['page'], printed=s['printed'], data=(folder/s['file']).read_bytes())
                for s in index['sheets']], index['warning'], index.get('confirmed_absent', False)


def verify_google_scan(data: bytes, edition: str) -> None:
    """Limit automatic selection to the scan layouts supported by the reader."""
    from .scan_geometry import application_scan, scan_crop

    with TemporaryDirectory() as tmp:
        pdf = Path(tmp) / 'google.pdf'
        pdf.write_bytes(data)

        def output(*args: str) -> str:
            return subprocess.run([*args, str(pdf)], check=True, capture_output=True,
                                  timeout=20).stdout.decode(errors='replace')

        info = output('pdfinfo', '-box', '-f', '1', '-l', '501')
        inventory = output('pdfimages', '-list', '-l', '501')
        supported = (application_scan(info, inventory) if edition.endswith(('A1', 'A9'))
                     else scan_crop(info, inventory, (2560, 3300)) is not None)
        if not supported:
            raise InvalidPdf('Unsupported Google PDF geometry')
