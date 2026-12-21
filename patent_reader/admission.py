"""Gate all hosted HTTP routes, including static files and document assets."""
import json
from pathlib import Path
import secrets

from fastapi import Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from .cache import Cache
from .invitations import Invitations, REMEMBER, fingerprint

VISITOR = '__Host-reader-visitor'
SESSION = '__Host-reader-session'


class Entry(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    level: int = Field(ge=1, le=3)
    revision: int = Field(ge=0)
    key: str = Field(default='', max_length=43)
    answer: str = Field(default='', max_length=64)


def screen(info: dict) -> Response:
    nonce = secrets.token_urlsafe()
    page = Path(__file__).with_name('admission.html').read_text().replace('NONCE', nonce)
    return HTMLResponse(page.replace('ENTRY_INFO', json.dumps(info)), headers={'Content-Security-Policy':
        f"default-src 'none'; img-src data:; connect-src 'self'; script-src 'nonce-{nonce}'; "
        f"style-src 'nonce-{nonce}'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})


async def authorize(store: Invitations, request: Request, call_next, cache: Cache) -> Response:
    path = request.url.path
    if (request.url.scheme != 'https' or 'https://' + request.headers.get('host', '') != store.origin
            or (request.method not in ('GET', 'HEAD') and request.headers.get('origin') != store.origin)):
        return Response(status_code=403)
    if path == '/admin' or path.startswith('/admin/'):
        store.traffic.admin.take()
        if path == '/admin/activate':
            store.traffic.activation.take()
        from .admin import handle
        return await handle(store, cache, request)
    visitor = request.cookies.get(VISITOR, '')
    session = request.cookies.get(SESSION, '')
    if path == '/access/forget' and request.method == 'POST':
        store.traffic.forget.take()
        if visitor:
            await run_in_threadpool(store.forget, visitor)
        response = Response(status_code=204)
        for name in (VISITOR, SESSION):
            response.delete_cookie(name, secure=True, httponly=True, samesite='lax')
        response.headers['Clear-Site-Data'] = '"storage", "cache"'
        return response

    store.traffic.requests.take(fingerprint(visitor) if visitor else '')
    pair = await run_in_threadpool(store.recognize, visitor, session)
    if not pair and path in ('/', '/invite', '/access/enter', '/access/redeem'):
        store.traffic.entry.take()
    if not pair and request.method == 'GET' and path in ('/', '/invite'):
        info = await run_in_threadpool(store.entrance)
        if info['level'] != 0 or request.query_params.get('forgot') == '1':
            return screen(info)
        pair = await run_in_threadpool(store.admit, 0, info['revision'])
    if path == '/access/enter' and request.method == 'POST':
        if not pair:
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > 512:
                    return Response(status_code=413)
                body.extend(chunk)
            try:
                entry = Entry.model_validate_json(body)
            except ValidationError:
                return Response(status_code=422)
            pair = await run_in_threadpool(store.admit, **entry.model_dump())
        response = Response(status_code=204 if pair else 403)
    elif path == '/access/redeem' and request.method == 'POST':
        if not pair:
            if request.headers.get('content-length') != '43':
                return Response(status_code=403)
            code = (await request.body()).decode('ascii', errors='replace')
            pair = await run_in_threadpool(store.redeem, code)
        response = Response(status_code=204 if pair else 403)
    elif not pair:
        return Response(status_code=401)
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
