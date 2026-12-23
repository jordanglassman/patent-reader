"""Shared local or hosted SES allowance. Store only attempt times, never report data."""
from contextlib import closing, contextmanager
from collections.abc import Iterator
from dataclasses import dataclass
import fcntl
from math import ceil
from pathlib import Path
import sqlite3
from time import time

from .traffic import Limited, Window

DAY = 86400


@dataclass(frozen=True)
class MailQuota:
    path: Path
    daily: int
    manual_reserve: int

    @classmethod
    def hosted(cls, directory: Path) -> 'MailQuota':
        return cls(directory / 'report-quota.sqlite3', 150, 20)

    @classmethod
    def local(cls) -> 'MailQuota':
        return cls(Path.home() / '.config' / 'citedref' / 'report-quota.sqlite3', 30, 5)

    @contextmanager
    def attempt(self, hourly: Window, owner: str, *, automatic: bool) -> Iterator[None]:
        # Do not wait for SMTP on another request or keep a write transaction open
        # across the network call. A process exit releases this lock automatically.
        with self.path.with_suffix('.lock').open('ab') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Limited(1) from None
            with closing(sqlite3.connect(self.path, timeout=1)) as db:
                now = time()
                with db:
                    db.execute('CREATE TABLE IF NOT EXISTS attempts (finished REAL)')
                    db.execute('DELETE FROM attempts WHERE finished <= ?', (now - DAY,))
                    # Under the exclusive lock any unfinished reservation is from
                    # an interrupted worker. Count it as having just completed.
                    db.execute('UPDATE attempts SET finished = ? WHERE finished IS NULL', (now,))
                times = [row[0] for row in db.execute('SELECT finished FROM attempts ORDER BY finished')]
                cap = self.daily - self.manual_reserve if automatic else self.daily
                if len(times) >= cap:
                    raise Limited(max(1, ceil(times[-cap] + DAY - now)))
                if times and now < times[-1] + 1:
                    raise Limited(ceil(times[-1] + 1 - now))
                with db:
                    hourly.take(owner)
                    db.execute('INSERT INTO attempts VALUES (NULL)')
                try:
                    yield
                finally:
                    # Even a timeout may have delivered mail. Start the one-second
                    # gap after the attempt finishes, including slow TLS handshakes.
                    with db:
                        db.execute('UPDATE attempts SET finished = ? WHERE finished IS NULL',
                                   (max(now, time()),))
