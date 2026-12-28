"""Resolve one edition, recover its artifacts independently and publish atomically."""
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from contextvars import ContextVar
from copy import deepcopy
import json
from functools import partial
import subprocess
from time import monotonic
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .private import MemoryCache

from .resources import jobs
from .model import Document

import httpx
from lxml import etree

from . import google_html, historical, no_drawings, paragraph_labels, sources, unnumbered
from .cache import Cache
from .folio_fonts import digit_version

DRAWING_VERSION = 'scanned-pages-2'
# RETRIEVAL.md documents the full-PDF visual reviews. Never infer absence
# from a zero count, or carry this decision over to a changed PDF.
# Both saved files have identical decoded scans on every page, in order.
GOOGLE_NO_SHEETS = {
    '3ca038f90818f4cc54dc7df793b9be5f0a870ec1d9f9ea815533689eac388cb5': 'US11597701B2',
}
NO_SHEETS = {
    **GOOGLE_NO_SHEETS,
    'dfe2b7ba10a99e3e1de6a4904f7fa0df6e1d5b14d33104a2310c63cee1d91136': 'US11597701B2',
    '0dc10de9ca24beb2315a6b9942ab938b1f0dd347f008e2c1bee0a6b8f7f4d3e5': 'US20260382726A1',
    '9577f7b32731e13063843ba426cf4dca32ef206aa47b9e7538129211b4dad94f': 'US20010000001A1',
    '40a4583aedb8ff3fc2ec930ba3f481224bdbae8c953d3b1ff2f1162b03fc7693': 'US7067468B2',
}
# These reviewed exceptions depend on an exact USPTO PDF hash.
USPTO_REVIEWS = (set(NO_SHEETS.values()) - set(GOOGLE_NO_SHEETS.values())) | {
    historical.EDITION, google_html.INLINE_CLAIM_PAIR[0], *(key[0] for key in google_html.REVIEWS),
}
FAILURES = (ValueError, OSError, subprocess.SubprocessError, httpx.HTTPError, etree.LxmlError)


# July 2025 link availability study (RETRIEVAL.md). These are routing hints
# only. Never use them to infer an edition, date or PDF identity.
USPTO_GRANT_FROM = 12_369_503
USPTO_APPLICATION_FROM = 2025_0241218


def prefer_public_pdf(key: str) -> bool:
    """Choose the initial transport from a normalized US identifier."""
    if key.endswith('A') or key in USPTO_REVIEWS:
        return True
    digits = sources.number(key)[2:]
    if len(digits) == 11:
        return int(digits) >= USPTO_APPLICATION_FROM
    return int(digits) >= USPTO_GRANT_FROM


def candidate_url(source: bytes, edition: str, date: str | None) -> str | None:
    if not date or prefer_public_pdf(edition):
        return None
    return sources.google_pdf_url(source, edition)


def core_metadata(metadata: dict) -> bool:
    return all(metadata.get(field) for field in ('title', 'publication_date', 'inventors'))


class Unresolved(Exception):
    pass


class NeedsProcessing(Exception):
    pass


def usable_text(tree: dict) -> bool:
    """Minor formatting warnings alone never justify an authenticated request."""
    if any(d['code'] in ('malformed_html', 'ambiguous_content', 'invalid_claim',
                         'orphan_claim_text', 'claim_count_conflict', 'duplicate_section')
           for d in tree['diagnostics']):
        return False

    def has_text(node: dict) -> bool:
        return bool(node['text'].strip()) or any(map(has_text, node['children']))

    def has_claim(node: dict) -> bool:
        return (node['kind']=='claim' and has_text(node)) or any(map(has_claim, node['children']))

    sections = {s['kind']: s for s in tree['sections']}
    return ('description' in sections and has_text(sections['description'])
            and 'claims' in sections and has_claim(sections['claims']))


# Request-local, never attached to the shared reader or saved in the cache.
early_pdf: ContextVar[Callable[[str, str, bytes], None] | None] = ContextVar('early_pdf', default=None)
early_text: ContextVar[Callable[[dict, bytes], None] | None] = ContextVar('early_text', default=None)


class Reader:
    ep_preview = False

    def __init__(self, cache: Cache, fetch: Callable = sources.download, offline: bool = False,
                 *, allow_preview: bool = True, parallel_fetch: bool = True,
                 google_fetch: Callable[[str, str], sources.Download] | None = None):
        self.google_fetch = google_fetch
        self.parallel_fetch = parallel_fetch
        self.allow_preview = allow_preview
        self.cache = cache
        self.fetch = fetch
        self.offline = offline

    def google_transport(self) -> Callable[[str, str], sources.Download] | None:
        # A fixture or an offline adapter must never acquire a live second transport.
        return self.google_fetch or (sources.download_google if self.fetch is sources.download else None)

    @staticmethod
    def _candidate(fetch: Callable, url: str, edition: str, date: str) -> sources.Download:
        asset = fetch(url, edition)
        if asset.url != url or sources.verify_pdf(asset.data, edition, date) != edition:
            raise sources.ConflictingEdition()
        sources.verify_google_scan(asset.data, edition)
        return asset

    def private_snapshot(self, cache: 'MemoryCache', value: str, mode: str) -> dict:
        cache.seed(self.cache, sources.identifier(value))
        return Reader(cache, self.fetch, offline=True).open(value, mode)

    def open(self, value: str, mode: str = 'open', *, before_fetch: Callable[[int], None] | None = None) -> dict:
        key = sources.identifier(value)
        if mode in ('open', 'cached'):
            try:
                return self._open(key, mode, check_only=True)
            except NeedsProcessing:
                pass
        # Re-read after waiting. Another request may already have populated the cache.
        with jobs.job(('open', sources.number(key))):
            return self._open(key, mode, before_fetch=before_fetch)

    def _open(self, key: str, mode: str, check_only: bool = False,
              before_fetch: Callable[[int], None] | None = None) -> dict:
        with self.cache.guard(), ExitStack() as downloads:
            old = self.cache.find(key)
            if not old and (self.offline or mode == 'cached'):
                raise LookupError('Edition is not cached')
            record = deepcopy(old) if old else {}
            record.pop('revision', None)
            errors = {}
            if record.get('preview') and self.cache.read(record['preview']['sha256']) is None:
                record.pop('preview')
                record.pop('pdf_issue', None)
            contacted_source = False
            html_data = None
            pdf_data = None
            provisional = None
            online = not self.offline and mode != 'cached'
            edition = record.get('edition')
            google = self.google_transport()
            pending_pdf = None
            pending_google = None
            pool = None
            if online and not old and not check_only and self.parallel_fetch:
                if before_fetch:
                    before_fetch(2)
                pool = downloads.enter_context(ThreadPoolExecutor(max_workers=1))
                if google is None or prefer_public_pdf(key):
                    started = monotonic()
                    pending_pdf = pool.submit(self.fetch, key, 'pdf')
            for kind in ('html', 'pdf'):
                ref = record.get(kind)
                data = self.cache.read(ref['sha256']) if ref else None
                if data is None:
                    record.pop(kind, None)
                warnings = record.get('text', {}).get('warnings', [])
                retry_text = kind == 'html' and mode == 'retry' and (
                    any(w != 'chemical_image_reference' for w in warnings)
                    or not core_metadata(record.get('metadata', {})))
                preview_cached = kind == 'pdf' and record.get('preview') and mode == 'open'
                if online and ((data is None and not preview_cached) or mode == 'refresh' or retry_text):
                    if check_only:
                        raise NeedsProcessing
                    pending = pending_pdf if kind == 'pdf' else None
                    if before_fetch and pool is None:
                        before_fetch(1)
                    verified = None
                    if kind == 'pdf' and google and pending is None:
                        # A saved text-only edition must also be able to recover on Retry.
                        date = record.get('metadata', {}).get('publication_date')
                        url = (candidate_url(html_data, edition, date)
                               if not pool and html_data and edition and data is None else None)
                        try:
                            if pending_google is not None:
                                verified = pending_google.result()
                            elif url and date and edition:
                                verified = self._candidate(google, url, edition, date)
                        except FAILURES:
                            # A rejected Google candidate is never a preview.
                            if before_fetch:
                                before_fetch(1)
                    try:
                        contacted_source = True
                        if kind == 'pdf' and pending is None:
                            started = monotonic()
                        try:
                            result = verified or (pending.result() if pending is not None
                                                  else self.fetch(edition or key, kind))
                        except httpx.RemoteProtocolError:
                            # Retry a quick disconnect once from byte zero. Don't double a slow
                            # download, repeat a rejection, or replace an existing good PDF.
                            if kind != 'pdf' or data is not None or monotonic() - started >= 5:
                                raise
                            if before_fetch:
                                before_fetch(1)
                            result = self.fetch(edition or key, kind)
                        if kind == 'html':
                            resolved, metadata = sources.inspect_html(result.data, edition or key)
                        elif verified is not None:
                            resolved = edition
                        else:
                            date = record.get('metadata', {}).get('publication_date')
                            if date and edition and edition.endswith(('A', 'A1', 'A9')) and html_data:
                                resolved = sources.verify_pdf(result.data, edition, date)
                            else:
                                resolved = sources.verify_pdf(result.data, edition or key)
                    except FAILURES as exc:
                        errors[kind] = type(exc).__name__
                        if kind == 'pdf' and data is None:
                            if isinstance(exc, sources.UnrecognizedHeader) and html_data and edition:
                                record['preview'] = dict(url=result.url, at=result.at,
                                                         sha256=self.cache.put(result.data))
                            elif isinstance(exc, (sources.ConflictingEdition, sources.InvalidPdf)):
                                record.pop('preview', None)
                            if not record.get('preview') or isinstance(exc, sources.UnrecognizedHeader):
                                record['pdf_issue'] = errors[kind]
                    else:
                        if kind == 'pdf':
                            record.pop('pdf_issue', None)
                            record.pop('preview', None)
                        edition = resolved
                        data = result.data
                        record[kind] = dict(url=result.url, at=result.at, sha256=self.cache.put(data))
                        if kind == 'html':
                            record['metadata'] = metadata
                            if pool and pending_pdf is None:
                                date = metadata.get('publication_date')
                                url = candidate_url(data, edition, date) if google else None
                                if url and google and date:
                                    pending_google = pool.submit(self._candidate, google, url, edition, date)
                                else:
                                    started = monotonic()
                                    pending_pdf = pool.submit(self.fetch, edition, 'pdf')
                            emit = early_text.get()
                            if (emit and self.allow_preview and not old and mode == 'open'
                                    and metadata.get('publication_date')):
                                # No PDF evidence yet. Never save this tentative normalization.
                                provisional = google_html.normalize(data, edition)
                                payload = provisional.serialize().encode()
                                if usable_text(json.loads(payload)):
                                    emit(metadata, payload)
                if data is None:
                    reason = record.get('pdf_issue') if kind == 'pdf' else None
                    errors.setdefault(kind, reason or 'missing_or_corrupt')
                    if kind == 'html':
                        record.pop('metadata', None)
                        record.pop('text', None)
                    else:
                        record.pop('drawings', None)
                elif kind == 'html':
                    html_data = data
                    # Upgrade older manifests locally, leaving the saved revision intact.
                    if 'application_number' not in record.get('metadata', {}):
                        if check_only:
                            raise NeedsProcessing
                        _, record['metadata'] = sources.inspect_html(data, edition or key)
                else:
                    pdf_data = data
            if not edition:
                raise Unresolved(errors)
            # Only an independently verified, matching PDF can accompany streamed text.
            offer = early_pdf.get()
            if offer and provisional and provisional.edition == edition and pdf_data is not None:
                offer(edition, record['pdf']['sha256'], pdf_data)
            self._process(record, edition, html_data, pdf_data, mode, errors, check_only, provisional)
            record.update(edition=edition, number=sources.number(edition))
            status = self.status(record)
            # Never displace a usable revision with a degraded refresh.
            if old and mode == 'refresh' and (errors or any(
                    state in ('ready', 'confirmed_absent') and status[k] not in ('ready', 'confirmed_absent') for k, state in self.status(old).items())):
                previous = self.previous_intact(old)
                if previous:
                    self.cache.record_open(edition, None)
                    return self.describe(old, dict(errors, refresh='previous_revision_retained'))
            if old and dict(record, revision=old['revision']) == old:
                record['revision'] = old['revision']
            else:
                if check_only:
                    raise NeedsProcessing
                record['revision'] = self.cache.publish(record)
            self.cache.record_open(edition, not contacted_source if mode in ('open', 'cached') else None)
            return self.describe(record, errors)

    def previous_intact(self, record: dict) -> bool:
        refs = [record[k] for k in ('html', 'pdf', 'preview', 'text') if k in record]
        refs.extend(record.get('drawings', {}).get('sheets', []))
        return all(self.cache.read(ref['sha256']) is not None for ref in refs)

    def _process(self, record: dict, edition: str, html: bytes | None, pdf: bytes | None,
                 mode: str, errors: dict, check_only: bool = False,
                 provisional: Document | None = None) -> None:
        with ExitStack() as stack:
            shared = None
            if (not check_only and html is not None and pdf is not None
                    and edition.endswith(('A1', 'A9')) and paragraph_labels.HEADER_FONT.is_file()):
                shared = sources.SharedScans(stack)
            if pdf is not None:
                self._drawings(record, edition, pdf, mode, errors, check_only, shared=shared)
            if html is not None:
                self._text(record, edition, html, check_only, provisional, shared=shared)

    def _text(self, record: dict, edition: str, data: bytes, check_only: bool = False,
              provisional: Document | None = None, *, shared: sources.SharedScans | None = None) -> None:
        pdf_sha256 = record.get('pdf', {}).get('sha256')
        version = google_html.text_version(edition, record['html']['sha256'], pdf_sha256, data)
        old = record.get('text', {})
        can_check = bool(pdf_sha256 and edition.endswith(('A1', 'A9'))
                         and paragraph_labels.HEADER_FONT.is_file())
        digits = digit_version(paragraph_labels.HEADER_FONT)
        checked_version = f'{version}:{paragraph_labels.VERSION}:{digits}:{pdf_sha256}'
        needs_check = can_check and paragraph_labels.PENDING.intersection(old.get('warnings', []))
        if ((old.get('version') == version and not needs_check or
             can_check and old.get('version') == checked_version)
                and self.cache.read(old['sha256']) is not None):
            return
        if check_only:
            raise NeedsProcessing
        if provisional and provisional.revision == version and provisional.edition == edition:
            doc = provisional
        else:
            doc = google_html.normalize(data, edition, pdf_sha256=pdf_sha256)
        if can_check and (any(d.code in paragraph_labels.PENDING for d in doc.diagnostics)
                          or any(n.attributes.get('label_source') == 'trailing_item'
                                 for n in doc.walk('item'))):
            # Reader.open has already digest-checked this edition's PDF.
            try:
                with self.cache.pdf_path(pdf_sha256) as pdf:
                    if shared and shared.sha256 == pdf_sha256:
                        try:
                            readings = paragraph_labels.scan(pdf, shared=shared)
                        except FAILURES:
                            # A damaged temporary scan cannot supply a partial label sequence.
                            readings = paragraph_labels.scan(pdf)
                    else:
                        readings = paragraph_labels.scan(pdf)
            except FAILURES:
                pass  # Retain the provisional labels and retry on the next open.
            else:
                paragraph_labels.verify(doc, readings)
                doc.revision = checked_version
        record['text'] = dict(version=doc.revision, sha256=self.cache.put(doc.serialize().encode()),
                              warnings=sorted({w.code for w in doc.diagnostics}))

    def _drawings(self, record: dict, edition: str, data: bytes, mode: str, errors: dict,
                  check_only: bool = False, *, shared: sources.SharedScans | None = None) -> None:
        version = f'{DRAWING_VERSION}:{digit_version(paragraph_labels.HEADER_FONT)}:{record["pdf"]["sha256"]}'
        reviewed_drawing = (edition == historical.EDITION and record['pdf']['sha256'] == historical.PDF)
        if reviewed_drawing:
            version += ':reviewed-page-1'
        if NO_SHEETS.get(record['pdf']['sha256']) == edition:
            record['drawings'] = dict(version=version, warning='', sheets=[], confirmed_absent=True)
            return
        old = record.get('drawings', {})
        candidate_version = version + ':paragraph-boundary-1'
        source = record.get('html', {}).get('sha256')
        published = record.get('metadata', {}).get('publication_date')
        corroborate = bool(edition.endswith('A1') and source and published)
        if corroborate:
            candidate_version += f':{unnumbered.VERSION}:{source}'

        check_absence = bool(source and edition.endswith(('B1', 'B2', 'A1')))
        absence_version = f'{candidate_version}:{no_drawings.VERSION}:{source}'
        if check_absence and edition.endswith('A1'):
            absence_version += ':' + digit_version(no_drawings.FONT)

        def sheet_version(sheets: list[dict], warning: str) -> str:
            if check_absence and (not sheets or warning or any(s['printed'] is None for s in sheets)):
                return absence_version
            if warning or (corroborate and any(s['printed'] is None for s in sheets)):
                return candidate_version
            return version

        expected = sheet_version(old.get('sheets', []), old.get('warning', ''))
        valid = old.get('version') == expected and all(
            self.cache.read(s['sha256']) is not None for s in old['sheets'])
        if valid and not (mode in ('retry', 'refresh') and old['warning']):
            return
        if check_only:
            raise NeedsProcessing
        try:
            verify_single = None
            if corroborate:
                verify_single = partial(unnumbered.verify, edition=edition, published=published,
                                        source=self.cache.read(source) or b'')
            gaps: list[dict] = []
            verify_layout = None
            if check_absence:
                verify_layout = partial(no_drawings.verified_layout, edition=edition, published=published, gaps=gaps,
                                        source=self.cache.read(source) or b'')
            images, warning, absent = sources.sheets(
                data, verify_single=verify_single, verify_layout=verify_layout, shared=shared)
        except FAILURES as exc:
            errors['drawings'] = type(exc).__name__
            if not valid:
                record.pop('drawings', None)
            return
        if reviewed_drawing and [image['page'] for image in images] == [1]:
            warning = ''
        sheets = [dict(page=s['page'], printed=s['printed'], sha256=self.cache.put(s['data']))
                  for s in images]
        record['drawings'] = dict(version=sheet_version(sheets, warning), warning=warning, sheets=sheets)
        if absent and not sheets and not warning:
            record['drawings']['confirmed_absent'] = True
            if gaps:
                record['drawings']['pageGap'] = gaps[0]

    @staticmethod
    def status(record: dict) -> dict:
        states = {k: 'ready' if k in record else 'missing' for k in ('metadata', 'text', 'pdf', 'drawings')}
        if 'metadata' in record and not core_metadata(record['metadata']):
            states['metadata'] = 'review'
        if record.get('text', {}).get('warnings'):
            states['text'] = 'review'
        drawings = record.get('drawings')
        if drawings and drawings.get('confirmed_absent'):
            states['drawings'] = 'confirmed_absent'
            if drawings.get('pageGap') and 'pdf' in record:
                states['pdf'] = 'review'
        elif drawings and (drawings['warning'] or not drawings['sheets']):
            states['drawings'] = 'review'
        return states

    def describe(self, record: dict, errors: dict) -> dict:
        states = self.status(record)
        base = f"/v1/documents/{record['edition']}/{record['revision']}"
        result = dict(record, status=states, errors=errors,
                      complete=all(state in ('ready', 'confirmed_absent') for state in states.values()))
        result.pop('pdf_issue', None)
        if states['pdf'] == 'review':
            result['pdf'] = dict(record['pdf'], pageGap=record['drawings']['pageGap'])
            result['drawings'] = dict(record['drawings'])
            result['drawings'].pop('pageGap')
        for kind in ('text', 'pdf', 'preview'):
            if kind in result:
                result[kind]['href'] = f'{base}/{kind}'
        for sheet in result.get('drawings', {}).get('sheets', []):
            sheet['href'] = f"{base}/sheet-{sheet['page']}"
        return result
