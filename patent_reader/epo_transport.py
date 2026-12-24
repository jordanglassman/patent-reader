"""Anonymous, bounded European Publication Server client. No browser state or redirects."""
from collections.abc import Callable
from contextlib import closing
from contextvars import ContextVar
from datetime import timezone
from email.utils import parsedate_to_datetime
from math import ceil
from pathlib import Path
import re
import sqlite3
from threading import Lock
import time

import httpx

from .traffic import Limited

transfer_charge: ContextVar[Callable[[int], None] | None] = ContextVar('transfer_charge', default=None)


class HostedLimit(Limited):
    """A browser or site budget cannot be downgraded to a partial PDF result."""


WEEK = 7 * 86400
MAX_FILE = 64 * 1024**2
BUDGET = 4_000_000_000
PER_MINUTE = 30


def url(edition: str, ext: str) -> str:
    if not re.fullmatch('EP[0-9]{7}(?:A[12]|B1)', edition) or ext not in ('zip','pdf','xml'):
        raise ValueError('Invalid EPO request')
    return ('https://data.epo.org/publication-server/rest/v1.2/patents/' +
            edition[:9] + 'NW' + edition[9:] + '/document.' + ext)


class PublicationUnavailable(LookupError):
    """The public provider had no matching publication."""


class Budget:
    """Account for in-flight and interrupted transfers without storing identifiers."""
    def __init__(self, path: Path, *, per_minute: int | None = None, allowance: int | None = None):
        self.per_minute = per_minute
        self.allowance = allowance
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS transfers
                (started REAL, expires REAL, bytes INTEGER, cooldown REAL)''')
            db.execute('CREATE INDEX IF NOT EXISTS expiry ON transfers(expires)')
            db.execute('CREATE INDEX IF NOT EXISTS starts ON transfers(started)')

    def reserve(self, now: float) -> int:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM transfers WHERE expires<=? AND cooldown<=?', (now, now))
            wait = db.execute('SELECT max(cooldown) FROM transfers').fetchone()[0] or 0
            count, first = db.execute('SELECT count(*),min(started) FROM transfers WHERE started>?',
                                      (now-60,)).fetchone()
            if count >= (self.per_minute or PER_MINUTE):
                wait = max(wait, first + 60)
            remaining = (self.allowance or BUDGET) - MAX_FILE
            for expires, size in db.execute(
                    'SELECT expires,bytes FROM transfers WHERE expires>? ORDER BY expires DESC', (now,)):
                remaining -= size
                if remaining < 0:
                    wait = max(wait, expires)
                    break
            if wait > now:
                raise Limited(ceil(wait-now))
            # Leave the maximum charged if the process dies while reading.
            return db.execute('INSERT INTO transfers VALUES (?,?,?,0)',
                              (now, now+WEEK+120, MAX_FILE)).lastrowid

    def finish(self, ticket: int, size: int, now: float, cooldown: int) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('UPDATE transfers SET bytes=?,expires=?,cooldown=? WHERE rowid=?',
                       (size, now+WEEK, now+cooldown, ticket))


def retry_seconds(value: str) -> int:
    if re.fullmatch('[0-9]{1,10}', value):
        return max(60, int(value))
    try:
        stamp = parsedate_to_datetime(value)
        return max(60, ceil(stamp.astimezone(timezone.utc).timestamp()-time.time()))
    except (TypeError, ValueError, OverflowError):
        return 300


class BoundedClient:
    spacing = 1.0

    def __init__(self, budget: Budget, transport: httpx.BaseTransport | None = None):
        self.budget = budget
        self.transport = transport
        self.lock = Lock()
        with closing(sqlite3.connect(budget.path)) as db:
            latest = db.execute('SELECT max(started) FROM transfers').fetchone()[0] or 0
        self.next_start = time.monotonic() + min(self.spacing, max(0, latest + self.spacing - time.time()))

    def _transfer(self, target: str) -> bytes | None:
        charge = transfer_charge.get()
        if charge is not None:
            try:
                charge(1)
            except Limited as exc:
                raise HostedLimit(exc.seconds) from exc
        with self.lock:
            time.sleep(max(0, self.next_start-time.monotonic()))
            ticket = self.budget.reserve(time.time())
            start = time.monotonic()
            self.next_start = start + self.spacing
            cooldown = 0
            size = MAX_FILE
            try:
                with httpx.Client(transport=self.transport, trust_env=False, timeout=20,
                                  headers={'Accept-Encoding': 'identity'}, follow_redirects=False) as client:
                    with client.stream('GET', target) as reply:
                        status = reply.status_code
                        if status != 200:
                            # No error body is consumed. Allow for bytes already buffered.
                            size = min(MAX_FILE, max(65536, int(reply.headers.get('content-length', str(MAX_FILE)))))
                        if status in (401, 403, 429, 503):
                            cooldown = retry_seconds(reply.headers.get('Retry-After', ''))
                            raise Limited(cooldown)
                        if status in (404, 410, 500):
                            return None
                        if status != 200 or reply.headers.get('content-encoding','identity') != 'identity':
                            raise ValueError('Unexpected publication response')
                        if int(reply.headers.get('content-length', '0')) > MAX_FILE:
                            raise ValueError('Oversized publication response')
                        buf = bytearray()
                        for block in reply.iter_raw():
                            if len(buf)+len(block) > MAX_FILE or time.monotonic()-start > 60:
                                raise ValueError('publication transfer limit exceeded')
                            buf.extend(block)
                        size = len(buf)
                        return bytes(buf)
            finally:
                self.budget.finish(ticket, size, time.time(), cooldown)


class EpoClient(BoundedClient):
    def get(self, edition: str, ext: str) -> bytes | None:
        return self._transfer(url(edition, ext))
