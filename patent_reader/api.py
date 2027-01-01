"""Loopback and invitation-only API factories. GET routes never contact an upstream."""
import asyncio
from hashlib import sha256
import json
import os
import secrets
import sqlite3
from collections.abc import Callable
from contextlib import asynccontextmanager
from threading import Event, Thread
import subprocess
import sys
import shutil
from pathlib import Path
from typing import Literal

from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .cache import Cache
from . import eviction, reprocess
from .admission import VISITOR, authorize
from .invitations import fingerprint
from .chemistry import Images, Unavailable
from .private import Capacity, Sessions
from .invitations import Invitations
from .figures import sheet_figures
from .family import publications
from .folio import scan_map
from .representative import representative
from .pdf_pages import render_page
from .contract import Manifest, Metadata
from .resources import Busy, jobs
from .traffic import Limited, Window
from .text_encoding import MIN_BYTES, PreviewGzip, accepts_gzip, text_response
from .mail_quota import MailQuota
from .github_reports import GitHubReports
from .bug_reports import DiagnosticReport, Mailbox, Report, automatic_enabled, send_once
from .service import Reader, Unresolved, early_pdf, early_text
from .sources import UnsupportedJurisdiction
from .epo_transport import PublicationUnavailable, transfer_charge


# Only the pre-paint theme bootstrap in web/index.html runs inline.
READER_CSP = (
    "default-src 'none'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; "
    "form-action 'self'; connect-src 'self'; img-src 'self' blob: data:; font-src 'self' data:; "
    "style-src 'self' 'unsafe-inline'; worker-src 'self'; "
    "script-src 'self' 'wasm-unsafe-eval' 'sha256-kwX8giSfMi6QKb9u4nq//Ae3TROH0GQu6TQ5nPL772o='"
)


class FilingRequest(BaseModel):
    serial: str = Field(pattern=r'^[0-9]{2}/[0-9]{3},[0-9]{3}$')


class OpenRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=1024)
    related_ep: str | None = Field(default=None, pattern=r'^EP[0-9]{7}(A[12]|B1)@[0-9a-f]{64}$')
    mode: Literal['open', 'cached', 'retry', 'refresh'] = 'open'


async def progressive_open(operation: Callable[[], dict], *, compress: bool = False,
                           pending: dict[str, tuple[str, Reader, bytes]] | None = None,
                           owner_id: str = '', active: Reader | None = None) -> dict | Response:
    """One bounded open. Until text is ready the ordinary HTTP error contract applies."""
    loop = asyncio.get_running_loop()
    first = loop.create_future()
    verified = loop.create_future()
    ticket = secrets.token_urlsafe(32) if pending is not None else ''

    def register(edition: str, digest: str, data: bytes) -> None:
        if pending is None or active is None or not first.done() or task.done() or verified.done():
            return
        pending[ticket] = (owner_id, active, data)
        verified.set_result((edition, digest))

    def offer(edition: str, digest: str, data: bytes) -> None:
        loop.call_soon_threadsafe(register, edition, digest, data)

    def emit(metadata: dict, payload: bytes) -> None:
        header = json.dumps(dict(title=metadata.get('title'), sha256=sha256(payload).hexdigest(),
                                 metadata=Metadata.model_validate(metadata).model_dump(exclude_unset=True)))
        frame = b'{"preview":' + header.encode() + b',"tree":' + payload + b'}\n'
        loop.call_soon_threadsafe(first.set_result, frame)

    def run() -> dict:
        token = early_text.set(emit)
        pdf_token = early_pdf.set(offer if pending is not None else None)
        try:
            return operation()
        finally:
            early_pdf.reset(pdf_token)
            early_text.reset(token)

    task = asyncio.create_task(run_in_threadpool(run))
    if pending is not None:
        # A stalled stream must not retain the PDF after processing.
        task.add_done_callback(lambda _: pending.pop(ticket, None))
    try:
        await asyncio.wait((first, task), return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        task.cancel()
        raise
    if not first.done():
        return task.result()

    headers = {'Vary': 'Accept-Encoding'}
    encoder = PreviewGzip() if compress and len(first.result()) >= MIN_BYTES else None
    if encoder:
        headers['Content-Encoding'] = 'gzip'

    async def frames():
        try:
            preview = first.result()
            yield await run_in_threadpool(encoder.preview, preview) if encoder else preview
            if pending is not None and active is not None:
                await asyncio.wait((verified, task), return_when=asyncio.FIRST_COMPLETED)
                if verified.done() and not task.done():
                    edition, digest = verified.result()
                    offer_frame = (json.dumps(dict(verifiedPdf=dict(
                        edition=edition, sha256=digest, ticket=ticket))) + '\n').encode()
                    yield encoder.store(offer_frame) if encoder else offer_frame
            result = await task
            manifest = Manifest.model_validate(result).model_dump_json(exclude_unset=True)
            last = b'{"manifest":' + manifest.encode() + b'}\n'
        except (HTTPException, Capacity, Busy) as exc:
            status = exc.status_code if isinstance(exc, HTTPException) else 413 if isinstance(exc, Capacity) else 503
            last = json.dumps(dict(error=status)).encode() + b'\n'
        finally:
            if not task.done():
                task.cancel()

        yield encoder.store(last, final=True) if encoder else last

    return StreamingResponse(frames(), media_type='application/x-ndjson', headers=headers)


def configure_pdf_tools() -> None:
    """macOS launch agents typically inherit only the system executable paths."""
    if sys.platform == 'darwin':
        paths = os.environ.get('PATH', os.defpath).split(os.pathsep)
        for folder in ('/opt/homebrew/bin', '/usr/local/bin'):
            if folder not in paths and Path(folder).is_dir():
                paths.append(folder)
        os.environ['PATH'] = os.pathsep.join(paths)
    tools = ('pdfinfo', 'pdftoppm', 'pdfimages', 'tesseract')
    missing = [name for name in tools if not shutil.which(name)]
    if missing:
        raise RuntimeError('Missing hosted PDF tools on PATH: ' + ', '.join(missing))


def create_hosted_app() -> FastAPI:
    configure_pdf_tools()
    access = Invitations.configured()
    if not access.pilot or os.environ.get('PATENT_READER_OFFLINE') == '1':
        return create_app(access=access, hosted_international=True)
    from .odp_controls import Controls, service_key
    from .odp_reader import PilotReader
    cache = Cache(Path(os.environ['PATENT_READER_CACHE']))
    automatic = os.environ.get('PATENT_READER_ODP_PERSISTENT') == '1'
    key = service_key('/run/patent-reader-odp') if automatic else service_key()
    controls = Controls(access.path.with_name('odp-limits.sqlite3'), key, automatic=automatic)
    return create_app(PilotReader(cache, controls), access=access, hosted_international=True)


def create_app(reader: Reader | None = None, *, access: Invitations | None = None,
               static_root: Path | None = None, local_host: str | None = None,
               hosted_international: bool = False, session_tick: Callable[[], None] | None = None) -> FastAPI:
    if access is None and any(name in os.environ for name in (
            'PATENT_READER_ACCESS_DB', 'PATENT_READER_ORIGIN')):
        raise RuntimeError('Hosted settings require patent_reader.api:create_hosted_app')
    local_reader = reader is None and access is None and local_host is None
    if reader is None:
        root = Path(os.environ.get('PATENT_READER_CACHE', 'runs/cache'))
        factory = Reader
        if local_reader:
            from .combined import CombinedReader
            factory = CombinedReader
        reader = factory(Cache(root), offline=os.environ.get('PATENT_READER_OFFLINE') == '1')

    if access is not None and (reader.ep_preview or getattr(reader, 'wo_enabled', False)):
        raise RuntimeError('European preview is local only')
    if access is not None:
        from .odp_reader import PilotReader
        if isinstance(reader, PilotReader):
            if not access.pilot or reader.offline:
                raise RuntimeError('ODP requires an online invitation-only pilot')
            access.odp = reader.provider
        elif getattr(reader, 'requires_pairing', False):
            raise RuntimeError('Personal fallback cannot serve hosted requests')
        if hosted_international:
            # Wrap only after validating the US provider and wiring its admin controls.
            from .combined import CombinedReader
            reader = CombinedReader(reader.cache, offline=reader.offline, fetch=reader.fetch, us_reader=reader)
    configured_catalog = os.environ.get('PATENT_READER_FILING_INDEX')
    catalog = Path(configured_catalog or 'runs/filings.db')
    if access and configured_catalog and not catalog.is_absolute():
        raise ValueError('Hosted filing index requires an absolute path')
    # Keep the route available during an outage. Never substitute reading history.
    indexed = (bool(configured_catalog) and (access is not None or local_reader)
               or local_reader and catalog.is_file())
    images = Images()
    sessions = Sessions(reader)
    mail = github = None
    if access and not reader.offline:
        if os.environ.get('PATENT_READER_GITHUB_REPORTS') == '1':
            try:
                github = GitHubReports.production()
            except (ValueError, OSError):
                pass  # Keep reading available without sending to another destination.
        else:
            mail = Mailbox.configured()
    if local_reader and not reader.offline:
        try:
            github = GitHubReports.local()
            if github is None:
                mail = Mailbox.local()
        except (OSError, ValueError):
            pass  # Invalid queue configuration must never reroute reports to email.
    reports = Window(3600, 30, 5)
    diagnostics = Window(3600, 20, 8 if access else None)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop = Event()

        def poll() -> None:
            previous = None
            while not stop.wait(eviction.POLL_SECONDS):
                sessions.expire()
                if session_tick:
                    session_tick()
                    continue
                if access:
                    try:
                        access.prune()
                    except sqlite3.Error:
                        # Keep cache maintenance running and retry at the next poll.
                        print('Admission cleanup unavailable', file=sys.stderr)
                previous = eviction.check(reader.cache, previous)

        worker = Thread(target=poll, name='cache-maintenance', daemon=True)
        updates = Thread(target=reprocess.worker, args=(reader, stop), name='cache-updates', daemon=True)
        worker.start()
        if not session_tick:
            updates.start()
        try:
            yield
        finally:
            stop.set()
            worker.join()
            if not session_tick:
                updates.join()

    app = FastAPI(lifespan=lifespan, title='Cited References', version='1', swagger_ui_oauth2_redirect_url=None,
                  docs_url=None, redoc_url=None)
    hosts = [local_host] if local_host else ['127.0.0.1', 'localhost']
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[access.host] if access else hosts)

    @app.middleware('http')
    async def guard(request: Request, call_next):
        origin = request.headers.get('origin')
        if not access and origin and origin != str(request.base_url).rstrip('/'):
            return Response(status_code=403)
        if access:
            try:
                if origin and origin != access.origin:
                    response = Response(status_code=403)
                else:
                    response = await authorize(access, request, call_next, reader.cache)
            except Limited as exc:
                response = JSONResponse({'detail': 'Too many requests'}, status_code=429,
                                        headers={'Retry-After': str(exc.seconds)})
            response.headers.setdefault('Content-Security-Policy', READER_CSP)
            response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=(), payment=(), usb=()'
            response.headers['Cross-Origin-Resource-Policy'] = 'same-origin'
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'
            response.headers['X-Robots-Tag'] = 'noindex, nofollow, nosnippet'
            response.headers['Referrer-Policy'] = 'no-referrer'
            response.headers['X-Frame-Options'] = 'DENY'
        else:
            response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    if access is None:
        @app.post('/v1/applications')
        def applications(body: FilingRequest) -> list[str]:
            return reader.cache.filing_editions(body.serial)

    @app.get('/v1/library')
    def library(request: Request) -> dict:
        if access:
            with access.connection() as db:
                unrestricted = access.policy(db)['level'] == 0
            result = dict(offline=reader.offline, editions=[], privateLibrary=True, unrestricted=unrestricted)
        else:
            result = dict(offline=reader.offline, editions=reader.cache.editions())
            if reader.ep_preview:
                result['europeanPreview'] = True
        if getattr(reader, 'wo_enabled', False):
            result['woEnabled'] = True
        if indexed:
            result['filingIndex'] = True
        if can_automate(request):
            result['automaticReports'] = True
            if github:
                result['reportDelivery'] = 'github'
        return result

    def owner(request: Request) -> str:
        return fingerprint(request.cookies.get(VISITOR, '')) if access else ''

    def report_available(request: Request) -> bool:
        if mail is None and github is None:
            return False
        if access:
            return True
        return (tuple(request.scope.get('server') or ()) == ('127.0.0.1', 8000)
                and request.client is not None and request.client.host == '127.0.0.1'
                and request.headers.get('host') in ('127.0.0.1:8000', 'localhost:8000'))

    def can_automate(request: Request) -> bool:
        return (report_available(request) and 'x-reader-session' not in request.headers
                and (local_reader or bool(access and access.pilot))
                and automatic_enabled(access is not None))

    @app.get('/v1/bug-reports')
    def report_status(request: Request) -> dict:
        if report_available(request) and (local_reader or (access and access.pilot)):
            status = {'enabled': True, 'automatic': can_automate(request)}
            if github:
                return {**status, 'delivery': 'github'}
            return status
        return {'enabled': report_available(request)}

    @app.post('/v1/bug-reports/automatic')
    @app.post('/v1/bug-reports')
    async def submit_report(request: Request) -> Response:
        if not report_available(request):
            return Response(status_code=503)
        automatic = request.url.path.endswith('/automatic')
        if automatic and not can_automate(request):
            return Response(status_code=403)
        if not access and request.headers.get('origin') != str(request.base_url).rstrip('/'):
            return Response(status_code=403)
        if request.headers.get('content-type', '').split(';')[0] != 'application/json':
            return Response(status_code=415)
        body = bytearray()
        try:
            async for chunk in request.stream():
                if len(body) + len(chunk) > (16000 if automatic else 8192):
                    return Response(status_code=413)
                body.extend(chunk)
        except ClientDisconnect:
            # Caddy can terminate the stream when it rejects an oversized body.
            return Response(status_code=400)
        try:
            report = (DiagnosticReport if automatic else Report).model_validate_json(body)
        except ValueError:
            return Response(status_code=422)
        try:
            receipts = (access.path if access else reader.cache.index).with_name('automatic-reports.sqlite3')
            quota = MailQuota.hosted(access.path.parent) if access else MailQuota.local()
            limit = diagnostics if automatic else reports
            if github:
                if isinstance(report, Report) and report.edition and 'x-reader-session' in request.headers:
                    return Response(status_code=403)
                reference = await run_in_threadpool(github.send, report, quota, limit,
                                                    owner(request) if access else 'local')
            else:
                reference = await run_in_threadpool(send_once, mail, report, receipts, limit, quota,
                                                    owner(request) if access else 'local')
            if reference is None:
                return Response(status_code=200)
        except Limited as exc:
            return Response(status_code=429, headers={'Retry-After': str(exc.seconds)})
        except (OSError, ValueError, RuntimeError, sqlite3.Error):
            return Response(status_code=502)
        return Response(status_code=204, headers={'X-Report-Reference': reference})

    @app.post('/v1/private')
    def start_private(request: Request) -> dict:
        try:
            visitor = owner(request)
            result = dict(token=sessions.start(visitor), offline=reader.offline,
                          sessionLimit=sessions.limit(visitor))
            if indexed:
                result['filingIndex'] = True
            if reader.ep_preview:
                result['europeanPreview'] = True
            if getattr(reader, 'wo_enabled', False):
                result['woEnabled'] = True
            return result
        except Capacity:
            raise HTTPException(429, 'Too many private tabs')

    @app.post('/v1/private/end')
    def end_private(request: Request) -> Response:
        sessions.get(owner(request), request.headers.get('x-reader-session', ''), end=True)
        return Response(status_code=204)

    def active_reader(request: Request) -> Reader:
        token = request.headers.get('x-reader-session', '')
        if request.url.path.startswith('/v1/private/'):
            private = sessions.get(owner(request), token)
            if not private:
                raise HTTPException(410, 'Private session ended')
            return private
        if token:
            raise HTTPException(400, 'Private requests require a private route')
        return reader

    if indexed:
        from .filings import choices

        @app.post('/v1/filings', dependencies=[Depends(active_reader)])
        @app.post('/v1/private/filings', dependencies=[Depends(active_reader)])
        def public_filings(body: FilingRequest) -> list[dict]:
            try:
                return choices(catalog, body.serial)
            except (ValueError, OSError, sqlite3.Error):
                raise HTTPException(503, 'Filing catalog unavailable') from None

    def protected_cache(active: Reader = Depends(active_reader)):
        cache = active.cache
        with cache.guard():
            yield cache

    @app.exception_handler(Busy)
    async def processing_busy(request: Request, exc: Busy) -> JSONResponse:
        return JSONResponse({'detail': 'Processing busy. Retry shortly.'}, status_code=503,
                            headers={'Retry-After': '5'})

    @app.exception_handler(Capacity)
    async def private_limit(request: Request, exc: Capacity) -> JSONResponse:
        return JSONResponse({'detail': 'Document exceeds private memory limit'}, status_code=413)

    documents = APIRouter()
    # Event-loop only. At most one single-use offer per running open.
    pending_pdfs: dict[str, tuple[str, Reader, bytes]] = {}

    @documents.get('/opening-pdf')
    async def opening_pdf(request: Request, active: Reader = Depends(active_reader)):
        ticket = request.headers.get('x-reader-pdf', '')
        entry = pending_pdfs.get(ticket)
        if not entry or entry[0] != owner(request) or entry[1] is not active:
            raise HTTPException(404, 'PDF offer unavailable')
        del pending_pdfs[ticket]
        return Response(entry[2], media_type='application/pdf',
                        headers={'Content-Disposition': 'attachment'})

    @documents.post('/documents', response_model=Manifest, response_model_exclude_unset=True)
    async def open_document(request: Request, body: OpenRequest, active: Reader = Depends(active_reader)):
        if (request.headers.get('accept') == 'application/x-ndjson' and body.mode == 'open'
                and not active.offline):
            return await progressive_open(
                lambda: resolve_document(request, body, active),
                compress=accepts_gzip(request),
                pending=pending_pdfs if request.headers.get('x-reader-pdf') == '1' else None,
                owner_id=owner(request), active=active)
        return await run_in_threadpool(resolve_document, request, body, active)

    def resolve_document(request: Request, body: OpenRequest, active: Reader) -> dict:
        try:
            mode = body.mode
            if access and not reader.offline and mode in ('cached', 'refresh'):
                mode = 'open'
            with jobs.measure_open():
                charge = None
                if access:
                    key = owner(request)
                    access.traffic.opens.take(key)
                    charge = lambda count: access.traffic.fetches.take(key, count)
                # The same international clients serve all tabs. Bind the owner
                # to this request only, including related and private opens.
                token = transfer_charge.set(charge)
                try:
                    if body.related_ep is not None:
                        if not getattr(reader, 'wo_enabled', False):
                            raise ValueError('WO navigation unavailable')
                        return reader.open_related(active, body.identifier, body.related_ep, mode)
                    return active.open(body.identifier, mode, before_fetch=charge)
                finally:
                    transfer_charge.reset(token)
        except Limited as exc:
            raise HTTPException(429, 'Usage limit reached', headers={'Retry-After': str(exc.seconds)}) from exc
        except UnsupportedJurisdiction as exc:
            detail: dict[str, str | bool] = dict(code='non_us', publication=exc.publication)
            if getattr(reader, 'wo_enabled', False):
                detail['international'] = True
            raise HTTPException(422, detail) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except PublicationUnavailable as exc:
            raise HTTPException(404, 'Publication unavailable') from exc
        except LookupError as exc:
            raise HTTPException(404, 'Not cached') from exc
        except Unresolved as exc:
            raise HTTPException(502, exc.args[0]) from exc
        except OSError as exc:
            raise HTTPException(503, 'Local storage unavailable') from exc

    @documents.get('/documents/{edition}/{revision}/chemistry/index')
    def image_index(edition: str, revision: str, cache: Cache = Depends(protected_cache)) -> dict:
        record = cache.find(edition, revision)
        if not record or record['edition'] != edition:
            raise HTTPException(404)
        return {asset.path: dict(token=token, width=asset.width, height=asset.height,
                                 page=asset.page, excerpt=asset.excerpt_end is not None,
                                 excerptEnd=asset.excerpt_end,
                                 locate=asset.target is not None and asset.page is None)
                for token, asset in images.entries(cache, record).items()}

    @documents.get('/documents/{edition}/{revision}/chemistry/{token}/pdf')
    def chemistry_excerpt(edition: str, revision: str, token: str,
                          cache: Cache = Depends(protected_cache)) -> Response:
        record = cache.find(edition, revision)
        if not record or record['edition'] != edition:
            raise HTTPException(404)
        entries = images.entries(cache, record)
        if token not in entries:
            raise HTTPException(404)
        asset = entries[token]
        candidate = None
        headers = {'Cache-Control': 'no-store'}
        if asset.target and not asset.page:
            wanted = [item.target for item in reversed(entries.values()) if item.target]
            locations, correction = images.excerpts.candidates(cache, record, wanted)
            candidate = locations.get(token)
            if candidate:
                headers['X-Chemistry-Candidate-Page'] = str(candidate[0][0])
                if len(candidate) > 1:
                    headers['X-Chemistry-Continuation-Page'] = str(candidate[-1][0])
                if correction:
                    headers['X-Chemistry-Correction-Page'] = str(correction)
        png = images.excerpts.load(cache, record, token, candidate)
        if not png:
            raise HTTPException(404, 'PDF excerpt unavailable')
        return Response(png, media_type='image/png', headers=headers)

    @documents.get('/documents/{edition}/{revision}/chemistry/{token}/cached')
    def cached_chemical_image(edition: str, revision: str, token: str,
                              cache: Cache = Depends(protected_cache)) -> Response:
        record = cache.find(edition, revision)
        if not record or record['edition'] != edition:
            raise HTTPException(404)
        try:
            png = images.load(cache, record, token, offline=True, charge=lambda: None)
        except Unavailable as exc:
            raise HTTPException(exc.status, 'Image not cached') from exc
        return Response(png, media_type='image/png', headers={'Cache-Control': 'no-store'})

    @documents.post('/documents/{edition}/{revision}/chemistry/{token}')
    def chemical_image(request: Request, edition: str, revision: str, token: str,
                       cache: Cache = Depends(protected_cache)) -> Response:
        record = cache.find(edition, revision)
        if not record or record['edition'] != edition:
            raise HTTPException(404)

        def charge() -> None:
            if access:
                access.traffic.fetches.take(owner(request))

        try:
            png = images.load(cache, record, token, reader.offline, charge)
        except Unavailable as exc:
            raise HTTPException(exc.status, 'Image unavailable') from exc
        except Limited as exc:
            raise HTTPException(429, 'Usage limit reached', headers={'Retry-After': str(exc.seconds)}) from exc
        return Response(png, media_type='image/png')

    @documents.get('/documents/{edition}/{revision}/{asset}')
    def get_asset(request: Request, edition: str, revision: str, asset: str,
                  cache: Cache = Depends(protected_cache)) -> Response:
        record = cache.find(edition, revision)
        if record is None:
            raise HTTPException(404)
        if edition.startswith(('EP', 'WO')) and asset in ('folio', 'representative'):
            raise HTTPException(404)
        if asset == 'family' and edition.startswith('WO'):
            raise HTTPException(404)
        if asset == 'family':
            if not record.get('html'):
                raise HTTPException(404)
            data = cache.read(record['html']['sha256'])
            if not data:
                raise HTTPException(409, 'Source unavailable')
            try:
                family = publications(data, edition)
            except ValueError as exc:
                raise HTTPException(409, 'Family information unavailable') from exc
            return JSONResponse(dict(edition=edition, revision=revision, **family))
        if asset == 'representative':
            if not record.get('pdf') or not (record.get('drawings') or {}).get('sheets'):
                raise HTTPException(404)
            try:
                match = representative(cache, record)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                raise HTTPException(503, 'Cover comparison unavailable') from exc
            return JSONResponse(dict(pdfSha256=record['pdf']['sha256'], match=match))
        if asset == 'folio':
            if not record.get('text') or not record.get('pdf'):
                raise HTTPException(404)
            try:
                mapping = scan_map(cache, record)
            except (ImportError, OSError, ValueError, subprocess.SubprocessError) as exc:
                raise HTTPException(422, 'Could not align the printed columns') from exc
            return Response(mapping, media_type='application/json') if mapping else Response(status_code=204)
        if asset in ('text', 'pdf', 'preview'):
            ref = record.get(asset)
            mime = 'application/json' if asset == 'text' else 'application/pdf'
        else:
            ref = next((s for s in record.get('drawings', {}).get('sheets', [])
                        if asset == f"sheet-{s['page']}"), None)
            mime = 'image/png'
        if not ref:
            raise HTTPException(404)
        data = cache.read(ref['sha256'])
        if data is None:
            raise HTTPException(409, 'Damaged or missing artifact. Reopen to repair.')
        if asset == 'text':
            return text_response(request, data)
        return Response(data, media_type=mime)

    @documents.get('/documents/{edition}/{revision}/figures/{page}')
    def get_figures(edition: str, revision: str, page: int, numerals: bool = False,
                    cache: Cache = Depends(protected_cache)) -> dict:
        record = cache.find(edition, revision)
        if not record or not record.get('pdf'):
            raise HTTPException(404)
        sheet = next((s for s in (record.get('drawings') or {}).get('sheets', [])
                      if s['page'] == page), None)
        if not sheet:
            raise HTTPException(404)
        png = cache.read(sheet['sha256'])
        if png is None:
            raise HTTPException(409, 'Missing or damaged drawing sheet')
        try:
            if numerals:
                hits = sheet_figures(cache, sheet['sha256'], png, numerals=True)
                return dict(pdfSha256=record['pdf']['sha256'], page=page, numerals=hits)
            figures = sheet_figures(cache, sheet['sha256'], png)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise HTTPException(503, 'Local figure recognition unavailable') from exc
        return dict(pdfSha256=record['pdf']['sha256'], page=page, figures=figures)

    @documents.get('/documents/{edition}/{revision}/{asset}/pages/{page}')
    def get_page(request: Request, edition: str, revision: str, asset: str, page: int,
                 cache: Cache = Depends(protected_cache)) -> Response:
        if page < 1 or asset not in ('pdf', 'preview'):
            raise HTTPException(404)
        pdf = get_asset(request, edition, revision, asset, cache)
        try:
            with jobs.job(object()):
                image = render_page(bytes(pdf.body), page)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise HTTPException(422, 'Cannot render this PDF page locally') from exc
        return Response(image, media_type='image/png')

    app.include_router(documents, prefix='/v1')
    app.include_router(documents, prefix='/v1/private')

    dist = static_root or Path(__file__).resolve().parents[1] / 'web' / 'dist'
    if (dist / 'index.html').is_file():
        app.mount('/', StaticFiles(directory=dist, html=True), name='reader')
    return app
