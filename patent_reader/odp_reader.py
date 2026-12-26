"""Shared Google-first reader for the paired preview and opt-in pilot."""
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from functools import partial
from email.utils import parsedate_to_datetime
import json
import shutil
from threading import Lock
import time
from typing import Protocol

import httpx
from lxml import etree, html

from . import redbook, sources
from .cache import Cache
from .odp_controls import Controls
from .odp_local import Conflict, Missing, Publication, Unavailable
from .private import MemoryCache
from .resources import jobs
from .service import FAILURES, Reader, Unresolved, usable_text

VERSION = 'local-odp-1:' + redbook.VERSION + ':'


class Resolver(Protocol):
    def resolve(self, identifier: str) -> Publication: ...


class XmlReader(Reader):
    """PrivateReader inherits only the ordinary anonymous fetch function."""

    def __init__(self, cache: Cache, provider: Resolver):
        super().__init__(cache)
        self.provider = provider

    def xml_record(self, source: Publication, pdf: Future[sources.Download], mode: str,
                   primary: MemoryCache | None = None) -> tuple[dict, dict]:
        """Build an unpublished candidate using the independent full PDF."""
        doc = source.document
        edition = doc.edition
        record = dict(edition=edition, number=sources.number(edition), metadata=source.metadata,
                      xml=dict(sha256=self.cache.put(source.raw), at=source.at),
                      text=dict(version='local-odp-1:' + doc.revision,
                                sha256=self.cache.put(doc.serialize().encode()),
                                warnings=sorted({w.code for w in doc.diagnostics})))
        return record, self.attach_pdf(record, pdf, mode, primary)

    def attach_pdf(self, record: dict, pdf: Future[sources.Download], mode: str,
                   primary: MemoryCache | None = None) -> dict:
        edition = record['edition']
        errors = {}
        try:
            asset = pdf.result()
            if sources.verify_pdf(asset.data, edition, record['metadata']['publication_date']) != edition:
                raise sources.ConflictingEdition()
        except FAILURES as exc:
            errors['pdf'] = type(exc).__name__
        else:
            record['pdf'] = dict(sha256=self.cache.put(asset.data), at=asset.at, url=asset.url)
            if primary is not None:
                self._reuse_sheets(record, primary)
            self._drawings(record, edition, asset.data, mode, errors)
        return errors

    def _reuse_sheets(self, record: dict, primary: MemoryCache) -> None:
        # Only after verification against the XML publication date. Empty and
        # unnumbered results may depend on corroboration from the HTML.
        previous = primary.find(record['edition'])
        if not previous or previous.get('pdf', {}).get('sha256') != record['pdf']['sha256']:
            return
        drawings = previous.get('drawings')
        if not drawings or drawings['warning'] or not drawings['sheets']:
            return
        if 'html' in previous and any(s['printed'] is None for s in drawings['sheets']):
            return
        for sheet in drawings['sheets']:
            data = primary.read(sheet['sha256'])
            if data is None or self.cache.put(data) != sheet['sha256']:
                return
        # The normal drawing cache check still validates version and sheet hashes.
        record['drawings'] = drawings


def cooldown(response: httpx.Response) -> float:
    value = response.headers.get('retry-after', '').strip()
    if value.isdigit() and len(value) <= 10:
        return max(60, int(value))
    try:
        return max(60, parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        return 60


class FallbackReader(XmlReader):
    """Only regular, online opens can reach ODP."""

    requires_pairing = True

    def __init__(self, cache: Cache, provider: Resolver):
        super().__init__(cache, provider)
        self._lock = Lock()
        self._blocked_until = 0.0

    def google(self, key: str) -> sources.Download:
        with self._lock:
            if time.monotonic() < self._blocked_until:
                raise OSError('Google cooldown')
        try:
            return self.fetch(key, 'html')
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (403, 429, 503):
                with self._lock:
                    self._blocked_until = max(self._blocked_until, time.monotonic()+cooldown(exc.response))
            raise

    def open(self, value: str, mode: str = 'open', *,
             before_fetch: Callable[[int], None] | None = None) -> dict:
        generation = self.provider.generation() if isinstance(self.provider, Controls) else None
        return self._fallback(sources.identifier(value), mode, generation, before_fetch)

    def _fallback(self, key: str, mode: str, generation: int | None,
                  before_fetch: Callable[[int], None] | None) -> dict:
        with jobs.job(('open', sources.number(key))), self.cache.guard():
            old = self.cache.find(key)
            if old:
                key = old['edition']
            # Keep the original HTML on a PDF-only recovery. A missing PDF
            # must not force permanent text-only hits or an authenticated call.
            recover_pdf = (old and old.get('html') and old.get('text') and not old.get('xml')
                           and not old.get('pdf') and not self.offline and mode in ('open', 'retry')
                           and (mode == 'open' or old['text'].get('warnings') in ([], ['chemical_image_reference']))
                           and self.intact(old))
            if recover_pdf:
                if shutil.disk_usage(self.cache.blobs).free < 2 * 1024**3:
                    raise OSError('Local storage reserve reached')
                return self._open(key, mode, before_fetch=before_fetch)
            if self.offline or mode == 'cached' or (mode == 'open' and old and old.get('text')):
                if old and 'xml' in old:
                    if old['text']['version'].startswith(VERSION) and self.intact(old):
                        self.cache.record_open(key, True)
                        return self.describe(old, {})
                    if self.offline or mode == 'cached':
                        raise LookupError('Verified XML unavailable offline')
                else:
                    return Reader(self.cache, offline=True).open(key, 'cached')
            if shutil.disk_usage(self.cache.blobs).free < 2 * 1024**3:
                raise OSError('Local storage reserve reached')
            pdf_only = False
            if mode == 'retry' and old and self.intact(old):
                state = self.status(old)
                pdf_only = (state['text'] == state['metadata'] == 'ready'
                            and (state['pdf'] == 'missing' or state['drawings'] in ('missing', 'review')))
            if pdf_only and old:
                if before_fetch:
                    before_fetch(1)
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pdf = pool.submit(self.fetch, key, 'pdf')
                    candidate = {k:v for k,v in old.items() if k not in (
                        'revision', 'preview', 'pdf_issue', 'pdf', 'drawings')}
                    errors = self.attach_pdf(candidate, pdf, mode)
                    return self.commit_candidate(old, candidate, errors)
            return self.resolve(key, mode, old, generation, before_fetch)

    def intact(self, record: dict) -> bool:
        return self.previous_intact(record) and (
            'xml' not in record or self.cache.read(record['xml']['sha256']) is not None)

    def resolve(self, key: str, mode: str, old: dict | None,
                generation: int | None, before_fetch: Callable[[int], None] | None = None) -> dict:
        # Stage the primary result so a partial response cannot overwrite a good XML revision.
        stage = MemoryCache()
        received = None
        pdf: Future[sources.Download] = Future()

        def fetch(identifier: str, kind: str) -> sources.Download:
            nonlocal received, pdf
            if kind == 'pdf':
                if pdf.done():
                    pdf = Future()  # A charged retry replaces a failed transport result.
                try:
                    pdf.set_result(self.fetch(identifier, kind))
                except FAILURES as exc:
                    pdf.set_exception(exc)
                return pdf.result()
            received = self.google(identifier)
            return received

        try:
            primary = Reader(stage, fetch, allow_preview=old is None,
                             google_fetch=self.google_transport() if not old or not old.get('pdf') else None)
            errors = primary.open(key, before_fetch=before_fetch)['errors']
        except Unresolved as exc:
            errors = exc.args[0]
        record = stage.find(key)
        date = (old or {}).get('metadata', {}).get('publication_date')
        published = (record or {}).get('metadata', {}).get('publication_date')
        if date and published and date != published:
            return self.retain(old, {'html': 'publication_date_conflict'})
        if received and 'html' in errors:
            # A missing identifier can be a block page. A stated, rejected identity
            # is a conflict. Never follow its links or use it to choose a related edition.
            try:
                page = html.fromstring(received.data, parser=html.HTMLParser(no_network=True))
            except (etree.LxmlError, ValueError):
                pass
            else:
                if page.xpath('//dd[@itemprop="publicationNumber"][normalize-space()]'):
                    return self.retain(old, {'html': 'identity_conflict'})

        if record and 'text' in record and usable_text(json.loads(stage.objects[record['text']['sha256']])):
            return self.commit_candidate(old, record, errors, stage)

        # Recheck the selected bytes against XML without issuing another request.
        if not pdf.done():
            ref = (record or {}).get('pdf')
            if not ref:
                raise Unresolved(errors)
            pdf.set_result(sources.Download(stage.objects[ref['sha256']], ref['url'], ref['at']))

        # Pin any resolved edition (including an independently verified PDF).
        target = record['edition'] if record else key
        try:
            controls = self.provider if isinstance(self.provider, Controls) else None
            charge_odp = partial(before_fetch, 1) if before_fetch else None
            source = (controls.resolve(target, expected=generation, before_fetch=charge_odp) if controls
                      else self.provider.resolve(target))
            if (target not in (source.document.edition, sources.number(source.document.edition))
                    or (published or date) and source.metadata['publication_date'] != (published or date)):
                raise Conflict()
            if controls is not None:
                assert generation is not None
                with controls.staging():
                    pending = MemoryCache()
                    candidate, issues = XmlReader(pending, controls).xml_record(source, pdf, mode, stage)
                    candidate['text']['version'] += ':google-fallback'
                    return controls.publish(generation,
                        lambda: self.commit_candidate(old, candidate, issues, pending))
        except (Missing, Unavailable, Conflict) as exc:
            errors['odp'] = ('no_xml' if isinstance(exc, Missing) else
                             'conflict' if isinstance(exc, Conflict) else 'unavailable')
            if not record or (old and old.get('text') and self.intact(old)):
                return self.retain(old, errors)
            return self.commit_candidate(old, record, errors, stage)
        candidate, issues = self.xml_record(source, pdf, mode, stage)
        candidate['text']['version'] += ':google-fallback'
        return self.commit_candidate(old, candidate, issues)

    def retain(self, old: dict | None, errors: dict) -> dict:
        if old and self.intact(old):
            return self.describe(old, dict(errors, refresh='previous_revision_retained'))
        raise Unresolved(errors)

    def commit_candidate(self, old: dict | None, record: dict, errors: dict,
                         stage: MemoryCache | None = None) -> dict:
        if old and self.intact(old):
            status = self.status(record)
            if any(state in ('ready','confirmed_absent') and status[k] != state
                   for k,state in self.status(old).items()):
                return self.retain(old, errors)
        if stage:
            for data in stage.objects.values():
                self.cache.put(data)
        record.pop('revision', None)
        record['revision'] = self.cache.publish(record)
        self.cache.record_open(record['edition'], False)
        return self.describe(record, errors)


class PilotReader(FallbackReader):
    """Preserve the anonymous fast path and require explicit operator enablement."""

    def __init__(self, cache: Cache, provider: Controls):
        super().__init__(cache, provider)
        self.provider: Controls = provider

    def open(self, value: str, mode: str = 'open', *,
             before_fetch: Callable[[int], None] | None = None) -> dict:
        from .service import NeedsProcessing

        key = sources.identifier(value)
        epoch = self.provider.generation()
        if mode in ('open', 'cached'):
            with self.cache.guard():
                old = self.cache.find(key)
                if old and 'xml' in old:
                    if old['text']['version'].startswith(VERSION) and self.intact(old):
                        self.cache.record_open(old['edition'], True)
                        return self.describe(old, {})
                elif old and old.get('text') and self.intact(old):
                    try:
                        return self._open(key, mode, check_only=True)
                    except NeedsProcessing:
                        pass
        with jobs.job(('open', sources.number(key))), self.cache.guard():
            old = self.cache.find(key)
            # Never let a queued request inherit a later authorization.
            if not self.provider.authorized(epoch) and not (old and 'xml' in old):
                return self._open(key, mode, before_fetch=before_fetch)
            return self._fallback(key, mode, epoch, before_fetch)
