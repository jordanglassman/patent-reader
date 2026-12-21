"""Local operator endpoint. Independent of the hosted operator database."""
import json
from pathlib import Path
import secrets
import sqlite3

from fastapi import Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

from odp_controls import Controls

PATH = '/admin/odp'


class Operator:
    def __init__(self, controls: Controls):
        self.controls = controls
        self._token = secrets.token_urlsafe(32)

    def link(self, origin: str) -> str:
        return origin + PATH + '#' + self._token

    async def dispatch(self, request: Request) -> Response:
        if request.method == 'GET' and request.url.path == PATH:
            nonce = secrets.token_urlsafe(24)
            page = Path(__file__).with_name('odp_admin.html').read_text().replace('NONCE', nonce)
            return HTMLResponse(page, headers={'Content-Security-Policy':
                f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})
        if request.url.path != PATH + '/state' or request.method not in ('GET','POST'):
            return Response(status_code=404)
        auth = request.headers.get('authorization','')
        if not auth.isascii() or not secrets.compare_digest(auth, 'Bearer '+self._token):
            return Response(status_code=403)
        if request.method == 'POST':
            if request.headers.get('content-type') != 'application/json':
                return Response(status_code=415)
            data = bytearray()
            async for chunk in request.stream():
                if len(data)+len(chunk)>512:
                    return Response(status_code=413)
                data.extend(chunk)
            try:
                payload = json.loads(data)
                if not isinstance(payload, dict):
                    raise ValueError()
                action = payload['action']
                fields = {'action'}
                limits = None
                if action in ('enable','limits'):
                    fields.add('revision')
                if action == 'limits':
                    fields.update(('hourly','daily'))
                    limits = (payload['hourly'],payload['daily'])
                if set(payload) != fields:
                    raise ValueError()
                await run_in_threadpool(self.controls.change, action, payload.get('revision'), limits)
            except (KeyError, ValueError, TypeError, RecursionError):
                return Response(status_code=409)
            except sqlite3.Error:
                return Response(status_code=503)
        return JSONResponse(await run_in_threadpool(self.controls.snapshot))
