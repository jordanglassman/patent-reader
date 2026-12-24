"""Hosted operator access. Only the server CLI can issue an operator link."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import time

from fastapi import Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from .resources import overview
from .cache import Cache
from . import eviction, reprocess
from .cache_stats import inventory
from .cleanup import Changed, Cleanup, cleanup
from .invitations import DAY, LEVELS, Invitations, fingerprint, token

COOKIE = '__Host-reader-admin'
LIFETIME = 7 * DAY


def issue(store: Invitations) -> str:
    code = token()
    with store.connection() as db:
        db.execute('DELETE FROM operators WHERE expires<=?', (int(time.time()),))
        db.execute('INSERT INTO operators VALUES (?, 0, ?)', (fingerprint(code), int(time.time()) + DAY))
    return store.origin + '/admin#' + code


def activate(store: Invitations, code: str) -> Response:
    session, now = token(), int(time.time())
    with store.connection() as db:
        changed = db.execute('''UPDATE operators SET digest=?, active=1, expires=?
            WHERE digest=? AND active=0 AND expires>?''',
            (fingerprint(session), now + LIFETIME, fingerprint(code), now))
        if not changed.rowcount:
            return Response(status_code=403)
    response = Response(status_code=204)
    response.set_cookie(COOKIE, session, secure=True, httponly=True, samesite='strict',
                        path='/', max_age=LIFETIME)
    return response


PAGE_SIZE = 50


def summary(store: Invitations, cache: Cache, state: str = 'All', page_number: int = 1) -> dict:
    now = int(time.time())
    with store.connection() as db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN')
        admission = store.policy(db)
        version = db.execute('SELECT version FROM roster WHERE id=1').fetchone()[0]
        pending, admitted, active = db.execute("""
            SELECT count(invite), count(visitor), count(CASE WHEN activity>? THEN 1 END)
            FROM admissions WHERE coalesce(remembered, expires)>?""", (now-DAY, now)).fetchone()
        count = {'All': pending + admitted, 'Pending': pending, 'Admitted': admitted}[state]
        pages = max(1, (count + PAGE_SIZE - 1) // PAGE_SIZE)
        page_number = min(page_number, pages)
        # A precise rolling expiry would disclose the last request time.
        entries = [dict(row) for row in db.execute("""
            SELECT id, label, CASE WHEN visitor IS NULL THEN expires ELSE remembered-remembered%? END AS expiry,
                   CASE WHEN visitor IS NULL THEN 'Pending' ELSE 'Admitted' END AS state
            FROM admissions WHERE coalesce(remembered, expires)>?
            AND (?='All' OR (visitor IS NULL)=(?='Pending'))
            ORDER BY id DESC LIMIT ? OFFSET ?""",
            (DAY, now, state, state, PAGE_SIZE, (page_number-1)*PAGE_SIZE))]
    with closing(sqlite3.connect(cache.index)) as db:
        editions = db.execute('SELECT count(DISTINCT edition) FROM revisions').fetchone()[0]
    disk = shutil.disk_usage(cache.blobs)
    size = cache.index.stat().st_size
    with os.scandir(cache.blobs) as files:
        for item in files:
            if re.fullmatch('[a-f0-9]{64}', item.name):
                size += item.stat(follow_symlinks=False).st_size
    return dict(odp=store.odp.snapshot() if store.odp else None,
                resources=overview(), pilot=store.pilot, publicLevels=store.public_levels,
                paused=admission['level'] == 7, admission=admission, entries=entries, now=now, editions=editions, cacheBytes=size,
                free=disk.free, total=disk.total,
                activeDay=active, admitted=admitted, pending=pending, version=version,
                page=page_number, pages=pages)


class AdmissionPolicy(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    level: int
    delay: int = Field(ge=1, le=300)
    revision: int = Field(ge=0)


class ResetAccess(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    version: int = Field(ge=0)
    revision: int = Field(ge=0)
    confirm: bool


class OdpAction(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    action: str
    automatic: bool = False
    revision: int = Field(ge=0)


class Invite(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    label: str = Field(default='', max_length=80)
    hours: int = Field(ge=1, le=2160)


def page(name: str) -> Response:
    nonce = secrets.token_urlsafe()
    html = Path(__file__).with_name(name).read_text().replace('NONCE', nonce)
    return HTMLResponse(html, headers={'Content-Security-Policy':
        f"default-src 'none'; connect-src 'self'; script-src 'nonce-{nonce}'; "
        f"style-src 'nonce-{nonce}'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"})


def dispatch(store: Invitations, cache: Cache, method: str, path: str, cookie: str, body: bytes) -> Response:
    if method == 'POST' and path == '/admin/activate':
        if not re.fullmatch(rb'[\w-]{43}', body):
            return Response(status_code=403)
        return activate(store, body.decode('ascii'))
    key = fingerprint(cookie)
    with store.connection() as db:
        authorized = db.execute('SELECT 1 FROM operators WHERE digest=? AND active=1 AND expires>?',
                                (key, int(time.time()))).fetchone()
    if not authorized:
        if method == 'GET' and path in ('/admin', '/admin/'):
            return page('admin_access.html')
        return Response(status_code=401)
    if method == 'GET':
        if path in ('/admin', '/admin/'):
            return page('admin.html')
        if path == '/admin/cache/updates':
            return JSONResponse(reprocess.status(cache))
        if path == '/admin/cache':
            return JSONResponse(dict(inventory(cache), **eviction.settings(cache)))
        match = re.fullmatch(r'/admin/status/(All|Pending|Admitted)/([1-9][0-9]{0,8})', path)
        if match:
            return JSONResponse(summary(store, cache, match[1], int(match[2])))
        if path == '/admin/status':
            return JSONResponse(summary(store, cache))
    if method != 'POST':
        return Response(status_code=405)
    if path == '/admin/odp' and store.odp and store.pilot:
        try:
            command = OdpAction.model_validate_json(body)
            if command.action not in ('enable', 'disable'):
                return Response(status_code=422)
            # An older dashboard only offered one hour. Never extend that consent.
            if command.action == 'enable' and command.automatic != store.odp.automatic:
                return Response(status_code=409)
            deadline = float('inf') if store.odp.automatic else time.monotonic() + 3600
            store.odp.change(command.action, command.revision, deadline=deadline)
        except ValidationError:
            return Response(status_code=422)
        except (ValueError, sqlite3.Error):
            return Response(status_code=409)
        return Response(status_code=204)
    if path == '/admin/cache/updates':
        reprocess.queue(cache)
        return Response(status_code=202, content='{}', media_type='application/json')
    if path in ('/admin/cache/policy', '/admin/cache/preview'):
        try:
            policy = eviction.Policy.model_validate_json(body)
        except ValidationError:
            return Response(status_code=422)
        try:
            if path.endswith('/preview'):
                return JSONResponse(eviction.maintain(cache, policy))
            eviction.save(cache, policy)
            return Response(status_code=204)
        except BlockingIOError:
            return Response(status_code=423)
        except ValueError:
            return Response(status_code=422)
        except (OSError, sqlite3.Error):
            return Response(status_code=503)
    if path == '/admin/cache/cleanup':
        try:
            operation = Cleanup.model_validate_json(body)
        except ValidationError:
            return Response(status_code=422)
        try:
            return JSONResponse(cleanup(cache, operation, key))
        except BlockingIOError:
            return Response(status_code=423)
        except Changed:
            return Response(status_code=409)
        except LookupError:
            return Response(status_code=404)
        except (OSError, ValueError, sqlite3.Error):
            return Response(status_code=503)
    if path == '/admin/logout':
        with store.connection() as db:
            db.execute('DELETE FROM operators WHERE digest=?', (key,))
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite='strict')
        return response
    if path == '/admin/reset-access':
        try:
            reset = ResetAccess.model_validate_json(body)
        except ValidationError:
            return Response(status_code=422)
        if not reset.confirm:
            return Response(status_code=422)
        return Response(status_code=204 if store.reset_access(reset.version, reset.revision) else 409)
    if path == '/admin/admission':
        try:
            settings = AdmissionPolicy.model_validate_json(body)
        except ValidationError:
            return Response(status_code=422)
        if settings.level not in LEVELS:
            return Response(status_code=422)
        if not store.public_levels and settings.level not in (6, 7):
            return Response(status_code=403)
        changed = store.configure(settings.level, settings.delay, settings.revision)
        return Response(status_code=204 if changed else 409)
    if path == '/admin/invitations':
        try:
            invitation = Invite.model_validate_json(body)
        except ValidationError:
            return Response(status_code=422)
        record, url = store.issue_record(invitation.label.strip(), invitation.hours)
        return JSONResponse(dict(id=record, url=url))
    if path in ('/admin/pause', '/admin/resume'):
        store.pause(path == '/admin/pause')
        return Response(status_code=204)
    match = re.fullmatch(r'/admin/revoke/([1-9][0-9]{0,17})', path)
    if match:
        return Response(status_code=204 if store.revoke(int(match[1])) else 404)
    return Response(status_code=404)


async def handle(store: Invitations, cache: Cache, request: Request) -> Response:
    # Called only after the shared HTTPS, Host and exact Origin checks.
    body = bytearray()
    if request.method == 'POST':
        async for chunk in request.stream():
            if len(body) + len(chunk) > 2048:
                return Response(status_code=413)
            body.extend(chunk)
    return await run_in_threadpool(dispatch, store, cache, request.method, request.url.path,
                                   request.cookies.get(COOKIE, ''), bytes(body))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['create', 'revoke-all'])
    action = parser.parse_args().action
    store = Invitations.configured()
    if action == 'create':
        print(issue(store))
    else:
        with store.connection() as db:
            db.execute('DELETE FROM operators')


if __name__ == '__main__':
    main()
