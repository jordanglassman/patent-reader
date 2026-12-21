"""Local-only Level 2B preview. This entry point is excluded from the release archive."""
from concurrent.futures import Future, ThreadPoolExecutor
import getpass
import json
import os
from pathlib import Path
import resource
import shutil
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from typing import TYPE_CHECKING, Protocol
import warnings

import uvicorn
from fastapi import FastAPI, Request, Response

ROOT = Path(__file__).resolve().parent
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from odp_local import Conflict, Missing, Provider, Publication, Unavailable
from patent_reader import redbook, sources
from patent_reader.api import create_app
from patent_reader.cache import Cache
from patent_reader.resources import jobs
from patent_reader.service import FAILURES, Reader, Unresolved

if TYPE_CHECKING:
    from odp_admin import Operator


class Resolver(Protocol):
    def resolve(self, identifier: str) -> Publication: ...


PORT = 18682
ORIGIN = f'http://127.0.0.1:{PORT}'
HOME = ROOT/'runs/odp-level-2b'
DIST = HOME/'web'
VERSION = 'local-odp-1:' + redbook.VERSION + ':'


class LocalReader(Reader):
    """PrivateReader inherits only the ordinary anonymous fetch function."""

    def __init__(self, cache: Cache, provider: Resolver):
        super().__init__(cache)
        self.provider = provider

    def open(self, value: str, mode: str = 'open') -> dict:
        key = sources.identifier(value)
        with jobs.job(('open', sources.number(key))), self.cache.guard():
            old = self.cache.find(key)
            if old:
                key = old['edition']
            if mode in ('cached', 'open') and old:
                if 'xml' not in old:
                    result = super()._open(key, 'cached')
                    result['errors']['odp'] = 'cached_html'
                    return result
                version = old['text']['version']
                if (version.startswith(VERSION) and self.previous_intact(old)
                        and self.cache.read(old['xml']['sha256']) is not None):
                    self.cache.record_open(key, True)
                    return self.describe(old, {})
            if mode == 'cached':
                raise LookupError('Verified edition unavailable offline')
            if shutil.disk_usage(self.cache.blobs).free < 2 * 1024**3:
                raise OSError('Local storage reserve reached')
            with ThreadPoolExecutor(max_workers=1) as pool:
                pdf = pool.submit(self.fetch, key, 'pdf')
                try:
                    source = self.provider.resolve(key)
                except Conflict:
                    if old and self.previous_intact(old):
                        return self.describe(old, {'odp': 'conflict', 'refresh': 'previous_revision_retained'})
                    raise Unresolved({'odp': 'identity_or_payload_conflict'}) from None
                except (Missing, Unavailable) as exc:
                    reason = 'no_xml' if isinstance(exc, Missing) else 'unavailable'
                    if old and 'xml' in old:
                        if self.previous_intact(old):
                            return self.describe(old, {'odp': reason, 'refresh': 'previous_revision_retained'})
                        raise Unresolved({'odp': reason}) from None

                    def anonymous(identifier: str, kind: str) -> sources.Download:
                        return pdf.result() if kind == 'pdf' else self.fetch(identifier, kind)

                    fallback = Reader(self.cache, anonymous)._open(key, mode)
                    fallback['errors']['odp'] = reason
                    return fallback

                edition = source.document.edition
                if old and old.get('metadata', {}).get('publication_date') not in (None, source.metadata['publication_date']):
                    raise Unresolved({'odp': 'publication_date_conflict'})
                record, errors = self.xml_record(source, pdf, mode)
                if old and self.previous_intact(old) and (errors or any(
                        state in ('ready', 'confirmed_absent') and self.status(record)[name] != state
                        for name, state in self.status(old).items())):
                    return self.describe(old, dict(errors, refresh='previous_revision_retained'))
                record['revision'] = self.cache.publish(record)
                self.cache.record_open(edition, False)
                return self.describe(record, errors)

    def xml_record(self, source: Publication, pdf: Future[sources.Download], mode: str) -> tuple[dict, dict]:
        """Build an unpublished candidate using the independent full PDF."""
        doc = source.document
        edition = doc.edition
        record = dict(edition=edition, number=sources.number(edition), metadata=source.metadata,
                      xml=dict(sha256=self.cache.put(source.raw), at=source.at),
                      text=dict(version='local-odp-1:' + doc.revision,
                                sha256=self.cache.put(doc.serialize().encode()),
                                warnings=sorted({w.code for w in doc.diagnostics})))
        return record, self.attach_pdf(record, pdf, mode)

    def attach_pdf(self, record: dict, pdf: Future[sources.Download], mode: str) -> dict:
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
            self._drawings(record, edition, asset.data, mode, errors)
        return errors


def local_app(reader: LocalReader, *, dist: Path | None = None,
              operator: 'Operator | None' = None) -> FastAPI:
    if getattr(reader, 'requires_pairing', False) and (not operator or reader.provider is not operator.controls):
        raise ValueError('Personal fallback requires its own paired operator')
    app = create_app(reader, static_root=dist or DIST,
                     local_host=operator.reader.host.split(':')[0] if operator else None,
                     session_tick=operator.expire if operator else None)

    @app.middleware('http')
    async def loopback(request: Request, call_next):
        host = request.headers.get('host')
        admin = bool(operator and host == operator.admin.host)
        expected = (operator.admin.host if admin else operator.reader.host) if operator else f'127.0.0.1:{PORT}'
        if (not request.client or request.client.host != '127.0.0.1' or host != expected
                or request.headers.get('sec-fetch-site') not in (None, 'none', 'same-origin')
                or (request.method not in ('GET', 'HEAD') and request.headers.get('origin') != 'http://' + expected)):
            return Response(status_code=403)
        if operator and (admin or request.url.path in ('/pair', '/pair/activate')):
            response = await operator.dispatch(request, admin)
            response.headers['Cache-Control'] = 'no-store'
            response.headers['X-Content-Type-Options'] = 'nosniff'
            response.headers['X-Robots-Tag'] = 'noindex'
        else:
            if operator and not operator.reader.valid(request):
                return Response('Pair this browser with a fresh Terminal reader link.', status_code=403,
                                headers={'Cache-Control': 'no-store'})
            response = await call_next(request)
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        return response

    return app


def compare(provider: Provider) -> None:
    """Only public reference cases. Record timings and outcomes, never URLs or response bodies."""
    with TemporaryDirectory(dir=HOME) as tmp:
        path = Path(tmp)
        readers = {'odp': LocalReader(Cache(path/'xml'), provider), 'html': Reader(Cache(path/'html'))}
        with (HOME/(path.name+'-timings.jsonl')).open('x') as log:
            for ed, order in [('US12500000B2', ('odp', 'html')), ('US20260100000A1', ('html', 'odp')),
                              ('US4000000A', ('odp',))]:
                for route in order:
                    for phase in ('cold', 'warm'):
                        before = monotonic()
                        try:
                            result = readers[route].open(ed, 'cached' if phase == 'warm' else 'open')
                            version = result.get('text', {}).get('version', '')
                            info = dict(source='xml' if version.startswith(VERSION) else 'html' if version else 'missing',
                                        status=result['status'], fallback=result['errors'].get('odp'))
                        except (Unresolved, LookupError, *FAILURES) as exc:
                            info = dict(error=type(exc).__name__)
                        info.update(pause=provider.pause_reason, calls=provider.calls, edition=ed, route=route, phase=phase, seconds=round(monotonic()-before, 3))
                        print(json.dumps(info), file=log, flush=True)
                        print(ed, route, phase, info.get('source', 'failed'), info['seconds'], 's', flush=True)
                        if provider.pause_reason:
                            raise SystemExit(f'ODP paused ({provider.pause_reason}). Review local results.')


def main() -> None:
    if not sys.stdin.isatty() or sys.argv[1:] not in ([], ['--compare']):
        raise SystemExit('Use the Level 2B Terminal launcher.')
    if any(k in os.environ for k in ('PATENT_READER_ACCESS_DB', 'PATENT_READER_ORIGIN', 'PATENT_READER_OFFLINE')):
        raise SystemExit('Incompatible server settings.')
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    warnings.simplefilter('error', getpass.GetPassWarning)
    if not (DIST/'index.html').is_file():
        raise SystemExit('Build the separate Level 2B frontend first.')
    if '--compare' in sys.argv:
        print('Benchmarking US12500000B2, US20260100000A1 and US4000000A before serving the preview.')
    provider = Provider(getpass.getpass('Personal ODP key for this session only (hidden): '))
    if '--compare' in sys.argv:
        compare(provider)
    reader = LocalReader(Cache(HOME/'cache'), provider)
    print('Local preview at', ORIGIN, '· Control-C to stop', flush=True)
    uvicorn.run(local_app(reader), host='127.0.0.1', port=PORT, access_log=False, proxy_headers=False,
                lifespan='off', log_level='warning')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit('Preview stopped: '+type(exc).__name__) from None
