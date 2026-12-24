"""Local EP reader. Only the official European Publication Server is contacted."""
from base64 import b64encode
from collections.abc import Callable
from copy import deepcopy
from datetime import date, datetime, timezone
from pathlib import Path
import re
import subprocess
from zipfile import BadZipFile, LargeZipFile
import zlib

import httpx
from PIL import Image
from lxml import etree
import uvicorn

from epo_preview import CATALOG, key, png, unpack
from patent_reader import epo
from patent_reader.api import create_app
from patent_reader.cache import Cache, digest
from patent_reader.cache_stats import references
from patent_reader.contract import Manifest
from patent_reader.epo_transport import Budget, EpoClient, PublicationUnavailable, url
from patent_reader.private import MemoryCache
from patent_reader.resources import jobs
from patent_reader.service import Reader, Unresolved
from patent_reader.traffic import Limited

VERSION = 'ep-live-1'
FAILURES = (ValueError, KeyError, OSError, BadZipFile, LargeZipFile, zlib.error,
            httpx.HTTPError, Image.DecompressionBombError)


def verified_pdf(data: bytes, edition: str, published: str) -> bool:
    if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-2048:]:
        return False
    if CATALOG.get(edition, {}).get('pdf') == digest(data) and CATALOG[edition]['date'] == published:
        return True
    try:
        cover = subprocess.run(['pdftotext', '-layout', '-f', '1', '-l', '1', '-', '-'],
                               input=data, capture_output=True, check=True, timeout=10).stdout.decode()
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return False
    header = re.sub(r'\s+', '', cover[:2200])
    numbers = re.findall(r'\(11\)(EP[0-9]{7}[AB][0-9])', header)
    field = '43' if edition[9] == 'A' else '45'
    dates = re.findall(r'\(' + field + r'\).{0,400}?([0-9]{2}\.[0-9]{2}\.[0-9]{4})', header)
    return numbers == [edition] and dates == [date.fromisoformat(published).strftime('%d.%m.%Y')]


def artwork(root: etree._Element, files: dict[str, bytes], cache: Cache, record: dict, package_hash: str) -> dict[str, str]:
    names = root.xpath('./drawings/figure/img/@file')
    if len(names) != len(set(names)) or len(names) != len(root.xpath('./drawings//img')):
        raise ValueError('Unclear drawing sequence')
    images = {}
    remaining = 96 * 1024**2
    if len(names) + len(root.xpath('./abstract//img')) > 256:
        raise ValueError('Too many EPO images')
    for name in names + root.xpath('./abstract//img/@file'):
        if name in images:
            continue
        image = png(files[name])
        remaining -= len(image)
        if remaining < 0:
            raise ValueError('Drawing limit exceeded')
        images[name] = image
    if names:
        sheets = [dict(page=i, printed=None, sha256=cache.put(images[name]))
                  for i, name in enumerate(names, 1)]
        record['drawings'] = dict(version='epo-images-1:' + package_hash, sheets=sheets, warning='')
    return {name: b64encode(images[name]).decode('ascii') for name in root.xpath('./abstract//img/@file')}


def retrieve(cache: Cache, client: EpoClient, edition: str) -> dict:
    package = client.get(edition, 'zip')
    files = unpack(package) if package else {}
    raw = next((v for k, v in files.items() if k.endswith('.xml')), None)
    if raw is None:
        raw = client.get(edition, 'xml')
    if not raw:
        raise PublicationUnavailable('EPO publication not found')
    root = epo.parse(raw, edition, None)
    published = date.fromisoformat(root.get('date-publ')).isoformat()
    lang = root.get('lang')
    if lang not in ('en', 'fr', 'de'):
        raise ValueError('Unsupported publication language')
    metadata = epo.metadata(root, published)
    metadata['epo_language'] = lang
    at = datetime.now(timezone.utc).isoformat()
    source = url(edition, 'zip' if files else 'xml')
    xml_hash = digest(raw)
    record = dict(edition=edition, number=edition[:9], processor=VERSION, metadata=metadata,
                  xml=dict(sha256=xml_hash, url=source, at=at))
    pdf = next((v for k, v in files.items() if k.endswith('.pdf')), None)
    text = root.find('description') is not None or root.find('claims') is not None
    if not text and pdf is None and metadata.get('related_wo') and root.find('abstract') is None:
        metadata['epo_bibliography_only'] = True
    elif pdf is None:
        try:
            pdf = client.get(edition, 'pdf')
        except httpx.HTTPError:
            pdf = None
        source = url(edition, 'pdf')
    pin = CATALOG.get(edition, {})
    verified = bool(pdf and verified_pdf(pdf, edition, published))
    paired = bool(pdf) and verified and pin.get('xml') == xml_hash and pin.get('pdf') == digest(pdf)
    if verified and pdf:
        record['pdf'] = dict(sha256=cache.put(pdf), url=source, at=at)
    elif pdf:
        record['pdf_issue'] = 'unverified_ep'
    illustrations = {}
    if package and not record.get('pdf_issue') and not metadata.get('epo_bibliography_only'):
        try:
            illustrations = artwork(root, files, cache, record, digest(package))
        except FAILURES:
            record['image_issue'] = True
    if paired and edition == 'EP0143580A1' and root.find('drawings') is None:
        record['drawings'] = dict(version='epo-no-sheets-1:' + pin['pdf'], sheets=[],
                                  warning='', confirmed_absent=True)
    if text or root.find('abstract') is not None:
        doc = epo.normalize(root, edition, xml_hash, pin['labels'] if paired else 0,
                            reviewed_split=paired, illustrations=illustrations)
        if doc.sections:
            record['text'] = dict(sha256=cache.put(doc.serialize().encode()),
                                  version=epo.VERSION + ':' + xml_hash,
                                  warnings=sorted({d.code for d in doc.diagnostics}))
    cache.put(raw)
    return record


class LiveReader(Reader):
    ep_preview = True

    def __init__(self, cache: Cache, client: EpoClient):
        super().__init__(cache, fetch=client.get)
        self.client = client

    def private_snapshot(self, cache: MemoryCache, value: str, mode: str) -> dict:
        # The quota database is the only shared state. Do not seed from disk.
        return LiveReader(cache, self.client).open(value, 'open')

    def describe(self, record: dict, errors: dict) -> dict:
        if record.get('pdf_issue'):
            errors['pdf'] = record['pdf_issue']
        if record.get('image_issue'):
            errors['drawings'] = 'epo_images'
        return super().describe(record, errors)

    def identifier(self, value: str) -> str:
        try:
            edition = key(value)
        except ValueError:
            raise ValueError('Enter an EP number with kind A1, A2 or B1.') from None
        if len(edition) != 11 or edition[2:9] == '0000000':
            raise ValueError('Include the EP publication kind A1, A2 or B1.')

        return edition

    def download(self, edition: str) -> dict:
        return retrieve(self.cache, self.client, edition)

    def processor(self, edition: str) -> str:
        return VERSION

    def cached_record(self, record: dict) -> dict:
        return self.describe(record, {})

    def open(self, value: str, mode: str = 'open', *, before_fetch: Callable | None = None) -> dict:
        edition = self.identifier(value)

        def saved() -> dict | None:
            previous = self.cache.find(edition)
            if previous and all(self.cache.read(k) is not None for k, _ in references(previous)):
                return previous
            return None

        previous = saved()
        if previous and (mode == 'cached' or (mode == 'open' and previous.get('processor') == self.processor(edition))):
            return self.cached_record(previous)
        if mode == 'cached':
            raise LookupError('Not cached')
        lane = edition[:12] if edition.startswith('WO') else edition
        with jobs.job(('live-publication', lane)):
            current = saved()
            if current and (not previous or previous['revision'] != current['revision']):
                return self.describe(current, {})
            try:
                record = self.download(edition)
                if current and (any(k in current and k not in record for k in ('pdf','text','drawings'))
                                or (current.get('text') and not current['text']['warnings']
                                    and record['text']['warnings'])
                                or current['metadata']['publication_date'] != record['metadata']['publication_date']
                                or (current.get('drawings', {}).get('sheets') and
                                    len(record['drawings']['sheets']) < len(current['drawings']['sheets']))):
                    return self.describe(current, {'refresh': 'incomplete'})
                Manifest.model_validate(self.describe(dict(deepcopy(record), revision='pending'), {}))
                record['revision'] = self.cache.publish(record)
                return self.describe(record, {})
            except Limited:
                raise
            except (LookupError, *FAILURES) as exc:
                if current:
                    return self.describe(current, {'refresh': 'failed'})
                if isinstance(exc, LookupError) and not isinstance(exc, KeyError):
                    raise
                raise Unresolved({'wo' if edition.startswith('WO') else 'epo': 'unavailable'}) from exc


def local_app(folder: Path):
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    reader = LiveReader(Cache(folder/'library'), EpoClient(Budget(folder/'ep-traffic.sqlite3')))
    return create_app(reader, session_tick=lambda: None)


if __name__ == '__main__':
    uvicorn.run(local_app(Path(__file__).parent/'runs'), host='127.0.0.1', port=18683, access_log=False)
