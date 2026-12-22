"""One-time browser pairing for the personal process. No hosted credentials."""
from hashlib import sha256
import json
from pathlib import Path
import secrets
import sqlite3
from threading import Lock
import time

from fastapi import Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from patent_reader.odp_controls import Controls

PATH = '/admin/odp'
PAIR_SECONDS = 600
ADMIN_SECONDS = 3600
READER_SECONDS = 4 * 3600


def digest(value: str) -> bytes:
    return sha256(value.encode()).digest()


class Grant:
    """All operations are serialized by Operator. Only digests survive issuance."""
    def __init__(self, role: str, lifetime: int, port: int):
        self.host = f'{role}-{secrets.token_hex(16)}.localhost:{port}'
        self.origin = 'http://' + self.host
        self.cookie = 'odp-' + role
        self.lifetime = lifetime
        self.code = self.session = b''
        self.deadline = 0.0
        self.issued = False

    def issue(self, path: str) -> str:
        if self.issued:
            raise ValueError('Pairing link already issued')
        self.issued = True
        code = secrets.token_urlsafe(32)
        self.code = digest(code)
        self.deadline = time.monotonic() + PAIR_SECONDS
        return self.origin + path + '#' + code

    def revoke(self) -> None:
        self.code = self.session = b''
        self.deadline = 0.0

    def valid(self, request: Request) -> bool:
        return (time.monotonic() < self.deadline and
                secrets.compare_digest(self.session, digest(request.cookies.get(self.cookie, ''))))

    def activate(self, code: str) -> Response:
        if time.monotonic() >= self.deadline or not secrets.compare_digest(self.code, digest(code)):
            return Response(status_code=403)
        self.code = b''
        token = secrets.token_urlsafe(32)
        self.session = digest(token)
        self.deadline = time.monotonic() + self.lifetime
        response = Response(status_code=204)
        response.set_cookie(self.cookie, token, httponly=True, samesite='strict')
        return response


def page(filename: str) -> HTMLResponse:
    nonce = secrets.token_urlsafe(24)
    html = Path(__file__).with_name(filename).read_text().replace('NONCE', nonce)
    return HTMLResponse(html, headers={'Content-Security-Policy':
        f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})


class Operator:
    def __init__(self, controls: Controls, port: int):
        self.controls = controls
        self.reader = Grant('reader', READER_SECONDS, port)
        self.admin = Grant('admin', ADMIN_SECONDS, port)
        self.lock = Lock()

    def expire(self) -> None:
        with self.lock:
            for grant in (self.admin, self.reader):
                if grant.deadline and time.monotonic() >= grant.deadline:
                    grant.revoke()
                    self.controls.change('forget' if grant is self.admin else 'disable')

    def _dispatch(self, request: Request, admin: bool, body: bytes) -> Response:
        grant = self.admin if admin else self.reader
        path = request.url.path
        base = PATH if admin else '/pair'
        if request.method == 'POST' and path == base + '/activate':
            return grant.activate(body.decode('ascii'))
        if not grant.valid(request):
            return Response(status_code=403)
        if not admin:
            return Response(status_code=404)
        if path == PATH + '/logout' and request.method == 'POST':
            grant.revoke()
            self.controls.change('forget')
            response = Response(status_code=204)
            response.delete_cookie(grant.cookie, httponly=True, samesite='strict')
            return response
        if path != PATH + '/state' or request.method not in ('GET', 'POST'):
            return Response(status_code=404)
        paired = bool(self.reader.session and self.reader.deadline > time.monotonic())
        if request.method == 'POST':
            if request.headers.get('content-type') != 'application/json':
                return Response(status_code=415)
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise ValueError()
            action = payload['action']
            fields = {'action'}
            limits = None
            if action in ('enable', 'limits'):
                fields.add('revision')
            if action == 'limits':
                fields.update(('hourly', 'daily'))
                limits = (payload['hourly'], payload['daily'])
            if set(payload) != fields:
                raise ValueError()
            if action == 'revoke-reader':
                self.reader.revoke()
                paired = False
                action = 'disable'
            if action == 'enable' and not paired:
                raise ValueError()
            self.controls.change(action, payload.get('revision'), limits,
                                 deadline=min(self.reader.deadline, grant.deadline))
        state = self.controls.snapshot()
        state.update(readerPaired=paired, canEnable=paired and state['canEnable'],
                     remaining=max(0, int(grant.deadline - time.monotonic())))
        return JSONResponse(state)

    async def dispatch(self, request: Request, admin: bool) -> Response:
        if request.method == 'GET' and request.url.path == (PATH if admin else '/pair'):
            return page('odp_admin.html' if admin else 'odp_pair.html')
        body = bytearray()
        if request.method == 'POST':
            async for chunk in request.stream():
                if len(body) + len(chunk) > 512:
                    return Response(status_code=413)
                body.extend(chunk)

        def apply() -> Response:
            with self.lock:
                try:
                    return self._dispatch(request, admin, bytes(body))
                except (KeyError, ValueError, TypeError, RecursionError):
                    return Response(status_code=409)
                except sqlite3.Error:
                    return Response(status_code=503)

        return await run_in_threadpool(apply)
