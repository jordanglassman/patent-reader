"""Gate all hosted HTTP routes, including static files and document assets."""
from pathlib import Path
import secrets

from fastapi import Request, Response
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from .cache import Cache
from .invitations import Invitations, REMEMBER

VISITOR = '__Host-reader-visitor'
SESSION = '__Host-reader-session'


def screen() -> Response:
    nonce = secrets.token_urlsafe()
    page = Path(__file__).with_name('admission.html').read_text().replace('NONCE', nonce)
    return HTMLResponse(page, headers={'Content-Security-Policy':
        f"default-src 'none'; connect-src 'self'; script-src 'nonce-{nonce}'; "
        f"style-src 'nonce-{nonce}'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})


async def authorize(store: Invitations, request: Request, call_next, cache: Cache) -> Response:
    path = request.url.path
    if (request.url.scheme != 'https' or 'https://' + request.headers.get('host', '') != store.origin
            or (request.method not in ('GET', 'HEAD') and request.headers.get('origin') != store.origin)):
        return Response(status_code=403)
    if path == '/admin' or path.startswith('/admin/'):
        from .admin import handle
        return await handle(store, cache, request)
    visitor = request.cookies.get(VISITOR, '')
    session = request.cookies.get(SESSION, '')
    if path == '/access/forget' and request.method == 'POST':
        await run_in_threadpool(store.forget, visitor)
        response = Response(status_code=204)
        for name in (VISITOR, SESSION):
            response.delete_cookie(name, secure=True, httponly=True, samesite='lax')
        response.headers['Clear-Site-Data'] = '"storage", "cache"'
        return response

    pair = await run_in_threadpool(store.recognize, visitor, session)
    if path == '/access/redeem' and request.method == 'POST':
        if not pair:
            if request.headers.get('content-length') != '43':
                return Response(status_code=403)
            code = (await request.body()).decode('ascii', errors='replace')
            pair = await run_in_threadpool(store.redeem, code)
        response = Response(status_code=204 if pair else 403)
    elif not pair:
        return screen() if request.method == 'GET' and path in ('/', '/invite') else Response(status_code=401)
    elif path == '/invite':
        # Explicit empty fragment prevents carrying the invitation into the reader.
        response = Response(status_code=303, headers={'Location': '/#'})
    else:
        response = await call_next(request)
    if pair:
        response.set_cookie(VISITOR, pair[0], max_age=REMEMBER, secure=True, httponly=True, samesite='lax')
        if pair[1] != session:
            response.set_cookie(SESSION, pair[1], secure=True, httponly=True, samesite='lax')
    return response
