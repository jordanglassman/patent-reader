"""Single-worker ODP budgets and operator controls."""
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
import os
from pathlib import Path
import secrets
import sqlite3
from threading import Lock
import time

import httpx

from patent_reader.odp_local import Conflict, MAX_REQUESTS, Missing, Provider, ProviderFailure, Publication, Unavailable


class Denied(Unavailable):
    """No new provider work is authorized."""


class Budget:
    """Durable counters and optional pilot policy. Never store queries, credentials, responses or URLs."""

    def __init__(self, path: Path, *, existing: bool = False):
        self.path = path.absolute().as_uri() + '?mode=rw'
        fd = None
        if not existing:
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
        if fd is None:
            if path.is_symlink() or not path.is_file() or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
                raise OSError('Unsafe budget file')
            # Never reset a damaged or empty ledger on startup.
            self.read()
            return
        os.close(fd)
        with closing(sqlite3.connect(self.path, uri=True)) as db, db:
            db.execute('''CREATE TABLE budget (
                id INTEGER PRIMARY KEY CHECK(id=1), hour INTEGER NOT NULL,
                hourly INTEGER NOT NULL, daily INTEGER NOT NULL,
                hour_limit INTEGER NOT NULL, day_limit INTEGER NOT NULL)''')
            db.execute('INSERT INTO budget VALUES (1, ?, 0, 0, 60, 200)',
                       (int(time.time()//3600),))

    def policy(self, *, initialize: bool = False,
               update: tuple[int, int, int] | None = None) -> tuple[int, int, int]:
        with closing(sqlite3.connect(self.path, uri=True, timeout=0.25)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if initialize:
                # A second initialization must never undo an emergency stop.
                db.execute('CREATE TABLE odp_policy (id INTEGER PRIMARY KEY CHECK(id=1), '
                           'enabled INTEGER NOT NULL, retry INTEGER NOT NULL, failures INTEGER NOT NULL)')
                db.execute('INSERT INTO odp_policy VALUES (1, 1, 0, 0)')
            if update is not None:
                db.execute('UPDATE odp_policy SET enabled=?, retry=?, failures=? WHERE id=1', update)
            row = db.execute('SELECT enabled, retry, failures FROM odp_policy WHERE id=1').fetchone()
            if (not row or any(type(n) is not int for n in row) or row[0] not in (0, 1)
                    or not 0 <= row[1] <= 2**42 or not 0 <= row[2] <= 6):
                raise sqlite3.DatabaseError('Invalid fallback policy')
            return row

    def read(self, *, charge: bool = False, limits: tuple[int, int] | None = None) -> dict:
        now = int(time.time()//3600)
        with closing(sqlite3.connect(self.path, timeout=0.25, uri=True)) as db, db:
            db.execute('BEGIN IMMEDIATE' if charge or limits else 'BEGIN')
            row = db.execute('SELECT hour, hourly, daily, hour_limit, day_limit FROM budget WHERE id=1').fetchone()
            if not row:
                raise sqlite3.DatabaseError('Missing budget')
            hour, hourly, daily, per_hour, per_day = row
            if (not all(type(n) is int for n in row) or not 0 <= hourly <= daily <= MAX_REQUESTS
                    or not 1 <= per_hour <= per_day <= MAX_REQUESTS or now < hour):
                raise sqlite3.DatabaseError('Invalid budget or clock')
            if now != hour:
                hourly = 0
            if now//24 != hour//24:
                daily = 0
            if limits is not None:
                per_hour, per_day = limits
                if (type(per_hour) is not int or type(per_day) is not int
                        or not 1 <= per_hour <= per_day <= MAX_REQUESTS):
                    raise ValueError('Invalid limits')
            if charge:
                if hourly >= per_hour or daily >= per_day:
                    raise Denied()
                hourly += 1
                daily += 1
            if charge or limits:
                db.execute('UPDATE budget SET hour=?,hourly=?,daily=?,hour_limit=?,day_limit=? WHERE id=1',
                           (now, hourly, daily, per_hour, per_day))
            return dict(hourly=hourly, daily=daily, hourLimit=per_hour, dayLimit=per_day,
                        hourReset=(now+1)*3600, dayReset=(now//24+1)*86400)


class Controls:
    """The network lock is separate so emergency stop never waits for a lookup."""

    def __init__(self, path: Path, key: str | None = None, *, transport: httpx.BaseTransport | None = None,
                 automatic: bool = False):
        self.automatic = automatic
        self._retry = self._failures = 0
        self._state = Lock()
        self._queue = Lock()
        self._epoch = secrets.randbits(48) if automatic else 0
        self._deadline = float('inf')
        self._staging = 0
        self._active = None
        self._before_fetch: Callable[[], None] | None = None
        self._enabled = False
        self._fault = False
        self._counts: Counter[str] = Counter()
        try:
            self._budget = Budget(path, existing=automatic)
            if automatic:
                enabled, self._retry, self._failures = self._budget.policy()
                self._enabled = bool(enabled)
        except (OSError, sqlite3.Error):
            self._budget = None
            self._fault = True
        self._provider = Provider(key, transport=transport, reserve=self._reserve, automatic=automatic) if key else None

    def authorized(self, epoch: int) -> bool:
        with self._state:
            return self._valid(epoch)

    def generation(self) -> int:
        with self._state:
            return self._epoch

    @contextmanager
    def staging(self) -> Iterator[None]:
        with self._state:
            self._staging += 1
        try:
            yield
        finally:
            with self._state:
                self._staging -= 1

    def publish(self, epoch: int, commit: Callable[[], dict]) -> dict:
        # Serialize just the final transfer and publication with policy changes.
        # No network I/O or PDF analysis while holding the state lock.
        with self._state:
            if not self._valid(epoch):
                self._counts['interrupted'] += 1
                self._counts['denied'] += 1
                raise Denied()
            result = commit()
            if 'xml' in result and 'refresh' not in result['errors']:
                self._counts['published'] += 1
            return result

    def _valid(self, epoch: int | None) -> bool:
        return bool(self._enabled and epoch == self._epoch and self._provider and not self._fault
                    and time.monotonic() < self._deadline and time.time() >= self._retry)

    def _reserve(self, authenticated: bool) -> None:
        with self._state:
            if self._budget is None or not self._valid(self._active):
                raise Denied()
            try:
                if self._before_fetch:
                    self._before_fetch()
                self._budget.read(charge=True)
            except sqlite3.Error:
                self._fault = True
                self._enabled = False
                raise Denied() from None
            self._counts['api' if authenticated else 'redirects'] += 1

    def _save(self, enabled: bool, retry: int, failures: int) -> None:
        if self.automatic:
            try:
                if self._budget is None:
                    raise sqlite3.DatabaseError('Policy unavailable')
                self._budget.policy(update=(int(enabled), retry, failures))
            except sqlite3.Error:
                self._fault = True
                self._enabled = False
                raise
        self._enabled, self._retry, self._failures = enabled, retry, failures

    def _provider_failure(self, error: ProviderFailure) -> None:
        # Called under the state lock. Never re-enable after a concurrent stop.
        if error.status in (401, 403):
            self._counts['authFailures'] += 1
            self._save(False, 0, 0)
            self._epoch += 1
            return
        failures = min(6, self._failures + 1)
        delay = max(60 * 2**(failures - 1), error.delay, 300 if error.status == 429 else 0)
        self._save(self._enabled, int(time.time()) + 1 + delay, failures)

    def change(self, action: str, revision: int | None = None,
               limits: tuple[int, int] | None = None, *, deadline: float = float('inf')) -> None:
        with self._state:
            # A stop always wins over a stale page. Invalidate queued requests too.
            if action in ('disable','forget'):
                self._enabled = False
                self._save(False, self._retry, self._failures)
                if action == 'forget':
                    self._provider = None
            elif type(revision) is not int or revision != self._epoch:
                raise ValueError('Stale revision')
            elif self._budget is None or self._fault:
                raise ValueError('Budget unavailable')
            elif action == 'enable' and self._provider and not self._provider.pause_reason and not self._enabled:
                self._budget.read()
                if time.monotonic() >= deadline:
                    raise ValueError('Expired authorization')
                self._deadline = deadline
                self._save(True, self._retry, self._failures)
            elif action == 'limits' and limits is not None:
                self._budget.read(limits=limits)
            else:
                raise ValueError('Invalid action')
            self._epoch += 1

    def snapshot(self) -> dict:
        with self._state:
            try:
                limits = self._budget.read() if self._budget else None
            except sqlite3.Error:
                self._fault = True
                self._enabled = False
                limits = None
            provider = self._provider
            pause = provider.pause_reason if provider else None
            if self._fault:
                pause = 'Budget storage or clock error'
            elif not provider:
                pause = 'Credential unavailable' if self.automatic else 'No session key'
            elif self._enabled and time.monotonic() >= self._deadline:
                pause = 'Authorization expired'
            elif not self._enabled:
                pause = 'Disabled'
            elif self._retry > time.time():
                pause = 'Cooling down'
            elif not self.automatic and self._counts['api'] + self._counts['redirects'] >= MAX_REQUESTS:
                pause = 'Session limit'
            elif limits and limits['daily'] >= limits['dayLimit']:
                pause = 'Daily limit'
            elif limits and limits['hourly'] >= limits['hourLimit']:
                pause = 'Hourly limit'
            return dict(automatic=self.automatic, retryAt=self._retry if self._retry > time.time() else None,
                        enabled=self._enabled, loaded=bool(provider), revision=self._epoch,
                        active=self._active is not None or self._staging > 0, limits=limits, sessionLimit=None if self.automatic else MAX_REQUESTS,
                        status=pause or 'Ready', canEnable=bool(provider and not provider.pause_reason
                        and not self._fault and not self._enabled), counts=dict(self._counts))

    def resolve(self, identifier: str, *, expected: int | None = None,
                before_fetch: Callable[[], None] | None = None) -> Publication:
        with self._state:
            epoch = self._epoch if expected is None else expected
            self._counts['attempts'] += 1
            if not self._valid(epoch):
                self._counts['denied'] += 1
                if epoch != self._epoch:
                    self._counts['interrupted'] += 1
                raise Denied()
        with self._queue:
            with self._state:
                provider = self._provider
                if not self._valid(epoch) or provider is None:
                    self._counts['denied'] += 1
                    self._counts['interrupted'] += 1
                    raise Denied()
                self._active = epoch
                self._before_fetch = before_fetch
            outcome = 'errors'
            try:
                result = provider.resolve(identifier)
                with self._state:
                    if not self._valid(epoch):
                        raise Denied()
                    if self._failures:
                        try:
                            self._save(self._enabled, 0, 0)
                        except sqlite3.Error:
                            raise Denied() from None
                outcome = 'verified'
                return result
            except ProviderFailure as error:
                with self._state:
                    try:
                        self._provider_failure(error)
                    except sqlite3.Error:
                        raise Denied() from None
                raise
            except Denied:
                outcome = 'denied'
                raise
            except Missing:
                outcome = 'missing'
                raise
            except Conflict:
                outcome = 'conflicts'
                raise
            finally:
                with self._state:
                    if outcome == 'denied' and not self._valid(epoch):
                        self._counts['interrupted'] += 1
                    self._counts[outcome] += 1
                    self._active = None
                    self._before_fetch = None


def _systemd_acl(fd: int, info: os.stat_result) -> bool:
    """Accept only systemd's read-only root + named service user ACL on Linux."""
    import stat
    import struct
    import sys

    uid = os.geteuid()
    if (sys.platform != 'linux' or uid == 0 or info.st_uid != 0
            or stat.S_IMODE(info.st_mode) != 0o440
            or not os.fstatvfs(fd).f_flag & os.ST_RDONLY):
        return False
    # Linux POSIX ACL v2. The group mode bits are the mask, not a group grant.
    # Reject any additional named users/groups, other permissions or unknown ABI.
    unset = 0xffffffff
    entries = (
        (0x01, 4, unset),  # owner
        (0x02, 4, uid),    # named service account
        (0x04, 0, unset),  # owning group
        (0x10, 4, unset),  # mask
        (0x20, 0, unset),  # other
    )
    expected = struct.pack('<I', 2) + b''.join(struct.pack('<HHI', *entry) for entry in entries)
    return os.getxattr(fd, 'system.posix_acl_access') == expected


def service_key(directory: str | None = None) -> str | None:
    """Read only the named, private service credential. Never accept raw environment keys."""
    import stat

    directory = directory or os.environ.get('CREDENTIALS_DIRECTORY')
    if not directory or not Path(directory).is_absolute():
        return None
    try:
        fd = os.open(Path(directory) / 'odp-key', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid not in (0, os.geteuid())
                    or info.st_size > 258 or (info.st_mode & 0o077 and not _systemd_acl(fd, info))):
                return None
            key = f.read(259).decode('ascii').removesuffix('\n')
            return key if 12 <= len(key) <= 256 and all('!' <= c <= '~' for c in key) else None
    except (OSError, UnicodeError):
        return None
