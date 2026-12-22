"""Restricted ODP transport and verified XML publications."""
from collections.abc import Callable
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from datetime import date, datetime, timezone
import json
import re
from threading import Lock
import time
from urllib.parse import urlencode, urljoin, urlsplit

import httpx
from lxml import etree

from patent_reader import redbook, sources
from patent_reader.model import Document

API = 'https://api.uspto.gov/api/'
APPS = API + 'v1/patent/applications/'
PUBLIC = {'data.uspto.gov', 'bulkdata.uspto.gov'}
MAX_REQUESTS = 300
MAX_XML = 16 * 1024**2


class Missing(Exception):
    """The service did not supply this publication."""


class Unavailable(Exception):
    """A transport error, limit or suspended key."""


class ProviderFailure(Unavailable):
    """No request or response data is retained."""

    def __init__(self, status: int, retry_after: str = ''):
        self.status = status
        self.delay = 0
        try:
            if retry_after.isascii() and retry_after.isdigit():
                self.delay = min(int(retry_after[:16]), 2**40)
            elif retry_after:
                self.delay = max(0, int(parsedate_to_datetime(retry_after).timestamp() - time.time()) + 1)
        except (ValueError, TypeError, OverflowError, OSError):
            pass


class Conflict(Exception):
    """A conflicting or untrusted result must not trigger silent substitution."""


@dataclass(frozen=True)
class Publication:
    raw: bytes
    document: Document
    metadata: dict
    at: str


def _date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, '%Y%m%d').date().isoformat() if len(value) == 8 else None
    except ValueError:
        return None


def _name(book: etree._Element) -> str:
    return book.findtext('orgname') or ' '.join(
        book.findtext(k, '').strip() for k in ('first-name', 'middle-name', 'last-name', 'suffix')
        if book.findtext(k))


def publication(raw: bytes, key: str, serial: str, expected_date: str | None = None) -> Publication:
    """Validate identifiers before exposing XML metadata or the normalized tree."""
    if not raw or len(raw) > MAX_XML or b'<!ENTITY' in raw or b'\0' in raw:
        raise Conflict()
    try:
        root = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, load_dtd=False,
                                                     no_network=True, remove_comments=True, remove_pis=True))
        bib, = root.xpath('./us-bibliographic-data-grant|./us-bibliographic-data-application')
        ref, = bib.findall('publication-reference/document-id')
        application, = bib.findall('application-reference/document-id')
        number = ref.findtext('doc-number', '')
        if not re.fullmatch('[0-9]{1,12}', number):
            raise Conflict()
        edition = f'US{int(number)}' + ref.findtext('kind', '')
        published = _date(ref.findtext('date'))
        if (key not in (edition, sources.number(edition)) or not published
                or (expected_date and published != expected_date)
                or application.findtext('country') != 'US'
                or [n.text for n in application.findall('doc-number')] != [serial]):
            raise Conflict()
        doc = redbook.normalize(raw, edition, published)
        if not doc.sections or any(w.code in ('duplicate_section', 'ambiguous_content') for w in doc.diagnostics):
            raise Conflict()
        if not list(doc.walk('claim')) or not any(s.kind == 'description' and s.content().strip() for s in doc.sections):
            raise Missing()
        title = bib.find('invention-title')
        inventors = bib.xpath('./us-parties/inventors/inventor/addressbook | '
                              './parties/applicants/applicant[@app-type="applicant-inventor"]/addressbook')
        applicants = bib.xpath('./us-parties/us-applicants/us-applicant/addressbook | '
                               './parties/applicants/applicant/addressbook')
        app = edition.endswith(('A1', 'A9'))
        prior = bib.xpath('./us-related-documents/related-publication/document-id[country="US" and kind="A1"]/date/text()')
        pub_date = published if app else _date(prior[0]) if len(prior) == 1 else None
        metadata = dict(title=' '.join(''.join(title.itertext()).split()) if title is not None else None,
                        publication_date=published, application_number=f'US{serial[:2]}/{serial[2:5]},{serial[5:]}',
                        filing_date=_date(application.findtext('date')), application_publication_date=pub_date,
                        grant_date=None if app else published,
                        inventors=list(filter(None, map(_name, inventors))),
                        applicants=list(filter(None, map(_name, applicants))))
        return Publication(raw, doc, metadata, datetime.now(timezone.utc).isoformat())
    except (ValueError, etree.LxmlError, AttributeError, TypeError):
        raise Conflict() from None


def _route(url: str) -> bool:
    """Return whether the key may be sent. Never forward it to file hosts."""
    if not isinstance(url, str) or not url.isascii() or re.search(r'[\x00-\x20\\#]', url):
        raise Conflict()
    p = urlsplit(url)
    if p.scheme != 'https' or '..' in p.path:
        raise Conflict()
    if p.netloc == 'api.uspto.gov' and url.startswith(API) and '%' not in p.path:
        return True
    if p.netloc in PUBLIC:
        return False
    raise Conflict()


class Provider:
    def __init__(self, key: str, *, transport: httpx.BaseTransport | None = None,
                 reserve: Callable[[bool], None] | None = None, automatic: bool = False):
        if automatic and reserve is None:
            raise ValueError('Automatic fallback requires durable budgets')
        self._automatic = automatic
        if not re.fullmatch('[!-~]{12,256}', key):
            raise ValueError('Invalid key format')
        self._key = key
        self._reserve = reserve
        self._lock = Lock()
        self._transport = transport
        self._last = 0.0
        self.calls = 0
        self.pause_reason: str | None = None

    def _get(self, client: httpx.Client, url: str, *, xml: bool = False) -> bytes:
        # Only the XML locator can redirect, once, to an anonymous USPTO host.
        for hop in range(2):
            if self.pause_reason or (not self._automatic and self.calls >= MAX_REQUESTS):
                self.pause_reason = self.pause_reason or 'local request limit'
                raise Unavailable()
            authenticated = _route(url)
            if authenticated != (hop == 0) or self._key in url:
                raise Conflict()
            if authenticated:
                time.sleep(max(0, self._last + 1 - time.monotonic()))
                self._last = time.monotonic()
            client.cookies.clear()
            headers = {'Accept-Encoding': 'identity'}
            if authenticated:
                headers['X-API-KEY'] = self._key
            start = time.monotonic()
            # Recheck after pacing, including the anonymous XML redirect.
            if self._reserve:
                self._reserve(authenticated)
            self.calls += 1
            with client.stream('GET', url, headers=headers) as response:
                status = response.status_code
                if status in (401, 403, 429) or status >= 500:
                    if self._automatic:
                        raise ProviderFailure(status, response.headers.get('retry-after', ''))
                    self.pause_reason = f'HTTP {status}'
                    raise Unavailable()
                if status == 404:
                    raise Missing()
                if xml and hop == 0 and response.is_redirect and response.headers.get('location'):
                    url = urljoin(url, response.headers['location'])
                    continue
                if status != 200 or response.headers.get('content-encoding', 'identity') != 'identity':
                    raise Conflict()
                data = bytearray()
                limit = MAX_XML if xml else 4 * 1024**2
                for chunk in response.iter_bytes(65536):
                    if len(data) + len(chunk) > limit or time.monotonic() - start > 60:
                        raise Unavailable()
                    data.extend(chunk)
                if self._key.encode() in data:
                    raise Conflict()
                return bytes(data)
        raise Conflict()

    def _lookup(self, client: httpx.Client, key: str) -> Publication:
        digits = sources.number(key)[2:]
        app = len(digits) == 11
        field = 'earliestPublicationNumber' if app else 'patentNumber'
        target = digits
        if app:
            target = key + 'A1' if key == 'US' + digits else key
        query = urlencode({'q': 'applicationMetaData.' + field + ':' + target, 'limit': 5})
        data = json.loads(self._get(client, APPS+'search?'+query))
        items = data['patentFileWrapperDataBag']
        if not isinstance(items, list) or int(data.get('count', len(items))) != len(items):
            raise Conflict()
        if not items:
            raise Missing()
        match, = [item for item in items if item['applicationMetaData'].get(field) == target]
        serial = match['applicationNumberText']
        if not re.fullmatch('[0-9]{8}', serial):
            raise Conflict()
        date_field = 'earliestPublicationDate' if app else 'grantDate'
        stamp = match['applicationMetaData'].get(date_field)
        expected = date.fromisoformat(stamp).isoformat() if stamp else None
        data = json.loads(self._get(client, APPS+serial+'/associated-documents'))
        record, = data['patentFileWrapperDataBag']
        if record.get('applicationNumberText') != serial:
            raise Conflict()
        loc = record.get('pgpubDocumentMetaData' if app else 'grantDocumentMetaData') or {}
        url = loc.get('fileLocationURI')
        if not url or urlsplit(url).path.lower().endswith('.zip'):
            raise Missing()
        raw = self._get(client, url, xml=True)
        return publication(raw, target if app else key, serial, expected)

    def resolve(self, identifier: str) -> Publication:
        key = sources.identifier(identifier)
        try:
            with self._lock, httpx.Client(transport=self._transport, trust_env=False,
                                          follow_redirects=False, timeout=20) as client:
                return self._lookup(client, key)
        except httpx.HTTPError:
            if self._automatic:
                raise ProviderFailure(0) from None
            raise Unavailable() from None
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            raise Conflict() from None
