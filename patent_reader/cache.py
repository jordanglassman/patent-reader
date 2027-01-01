"""Immutable content files and transactional edition manifests."""
from contextlib import closing, contextmanager
from collections.abc import Iterator
import fcntl
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import shutil
import time
from tempfile import NamedTemporaryFile


DAY = 86400


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest_bytes(record: dict) -> bytes:
    return json.dumps(record, sort_keys=True).encode()


class RevisionChanged(Exception):
    """A foreground refresh superseded the background snapshot."""


class Cache:
    def __init__(self, root: Path):
        self.blobs = root / 'objects'
        self.blobs.mkdir(parents=True, exist_ok=True)
        self.index = root / 'index.sqlite3'
        with closing(sqlite3.connect(self.index)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS revisions (
                revision TEXT PRIMARY KEY, edition TEXT NOT NULL, number TEXT NOT NULL,
                manifest BLOB NOT NULL)''')
            db.execute('CREATE INDEX IF NOT EXISTS by_number ON revisions(number)')
            db.execute('''CREATE TABLE IF NOT EXISTS reprocessing (
                id INTEGER PRIMARY KEY CHECK(id=1), signature TEXT, report TEXT NOT NULL)''')
            db.execute('''CREATE TABLE IF NOT EXISTS cache_policy (
                id INTEGER PRIMARY KEY CHECK(id=1), settings TEXT NOT NULL, report TEXT)''')
            db.execute('''CREATE TABLE IF NOT EXISTS superseded (
                revision TEXT PRIMARY KEY, since INTEGER NOT NULL)''')
            # A legacy revision's real retirement time is unknown. Start its clock
            # at migration rather than using its source publication or file date.
            db.execute('''INSERT OR IGNORE INTO superseded
                SELECT revision, ? FROM revisions WHERE rowid NOT IN
                (SELECT max(rowid) FROM revisions GROUP BY edition)''', (int(time.time()),))

            db.execute("""CREATE TABLE IF NOT EXISTS edition_access (
                edition TEXT PRIMARY KEY, last_open INTEGER NOT NULL)""")
            # Keep the schema compatible with previous readers. Discard clock
            # precision on legacy rows without touching documents or hit counts.
            db.execute('UPDATE edition_access SET last_open=last_open-last_open%? WHERE last_open%? != 0',
                       (DAY, DAY))
            db.execute("""CREATE TABLE IF NOT EXISTS cache_usage (
                id INTEGER PRIMARY KEY CHECK(id=1), since INTEGER NOT NULL,
                hits INTEGER NOT NULL, misses INTEGER NOT NULL)""")

    @contextmanager
    def guard(self, *, cleanup: bool = False) -> Iterator[None]:
        """Protect multi-file operations across local and hosted reader processes."""
        with self.index.with_suffix('.lock').open('ab') as lock:
            mode = fcntl.LOCK_EX | fcntl.LOCK_NB if cleanup else fcntl.LOCK_SH
            fcntl.flock(lock, mode)
            yield

    @contextmanager
    def pdf_path(self, key: str) -> Iterator[Path]:
        yield self.blobs / key

    def record_open(self, edition: str, hit: bool | None) -> None:
        """Persist only the latest UTC day per edition and aggregate regular opens."""
        now = int(time.time())
        try:
            with closing(sqlite3.connect(self.index, timeout=0.25)) as db, db:
                db.execute("""INSERT INTO edition_access VALUES (?, ?)
                    ON CONFLICT(edition) DO UPDATE SET last_open=max(last_open, excluded.last_open)""",
                    (edition, now - now % DAY))
                if hit is not None:
                    db.execute("""INSERT INTO cache_usage VALUES (1, ?, ?, ?)
                        ON CONFLICT(id) DO UPDATE SET hits=hits+excluded.hits,
                        misses=misses+excluded.misses""", (now, int(hit), int(not hit)))
        except sqlite3.Error:
            logging.getLogger(__name__).warning('Could not record aggregate cache usage')

    def editions(self) -> list[str]:
        with closing(sqlite3.connect(self.index)) as db:
            return [row[0] for row in db.execute(
                'SELECT DISTINCT edition FROM revisions ORDER BY edition')]

    def put(self, data: bytes) -> str:
        key = digest(data)
        if self.read(key) == data:
            return key
        # Apply the configured reserve to new blobs only. Existing hits still work.
        with closing(sqlite3.connect(self.index)) as db:
            row = db.execute('SELECT settings FROM cache_policy WHERE id=1').fetchone()
        if row:
            from .eviction import GIB, Policy
            limits = Policy.model_validate_json(row[0])
            if limits.enabled and shutil.disk_usage(self.blobs).free < limits.reserve * GIB + len(data):
                raise OSError('Cache disk reserve reached')
        with NamedTemporaryFile(dir=self.blobs, delete=False) as stream:
            path = Path(stream.name)
            try:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
                stream.close()
                path.replace(self.blobs / key)
            finally:
                path.unlink(missing_ok=True)
        return key

    def read(self, key: str) -> bytes | None:
        if not re.fullmatch('[a-f0-9]{64}', key):
            return None
        try:
            data = (self.blobs / key).read_bytes()
        except FileNotFoundError:
            return None
        return data if digest(data) == key else None

    def publish(self, record: dict, *, expected: str | None = None) -> str:
        data = manifest_bytes(record)
        revision = digest(data)
        with closing(sqlite3.connect(self.index)) as db, db:
            if expected is not None:
                db.execute('BEGIN IMMEDIATE')
                latest = db.execute('SELECT revision FROM revisions WHERE edition=? ORDER BY rowid DESC LIMIT 1',
                                    (record['edition'],)).fetchone()
                if latest != (expected,):
                    raise RevisionChanged
            db.execute('''INSERT OR IGNORE INTO superseded
                SELECT revision, ? FROM revisions WHERE edition=? ORDER BY rowid DESC LIMIT 1''',
                (int(time.time()), record['edition']))
            db.execute('DELETE FROM superseded WHERE revision=?', (revision,))
            db.execute('INSERT OR REPLACE INTO revisions VALUES (?,?,?,?)',
                       (revision, record['edition'], record['number'], data))
        return revision

    def filing_editions(self, serial: str) -> list[str]:
        """Exact latest filing metadata for the single-user local library only."""
        with closing(sqlite3.connect(self.index)) as db:
            rows = db.execute("""
                SELECT edition, revision, manifest FROM revisions
                WHERE rowid IN (SELECT max(rowid) FROM revisions GROUP BY edition)
                AND json_extract(CAST(manifest AS TEXT), '$.metadata.application_number') = ?
                ORDER BY edition""", ('US' + serial,))
            return [edition for edition, revision, data in rows
                    if re.fullmatch(r'US(?:[0-9]{11}A[19]|[0-9]{1,8}(?:A|B[12]))', edition)
                    and digest(data) == revision and json.loads(data).get('edition') == edition]

    def find(self, key: str, revision: str | None = None) -> dict | None:
        with closing(sqlite3.connect(self.index)) as db:
            if revision:
                rows = db.execute('SELECT revision,manifest FROM revisions WHERE edition=? AND revision=?',
                                  (key, revision)).fetchall()
            else:
                rows = db.execute('''SELECT revision,manifest FROM revisions
                    WHERE rowid IN (SELECT max(rowid) FROM revisions
                    WHERE edition=? OR number=? GROUP BY edition)''', (key, key)).fetchall()
        if len(rows) > 1:
            raise ValueError('Multiple cached editions. Include the kind code.')
        if not rows:
            return None
        checksum, data = rows[0]
        if digest(data) != checksum:
            raise OSError('Damaged cache index')
        return dict(json.loads(data), revision=checksum)


def saved_analysis(cache: Cache, table: str, key: str) -> bytes | None:
    """Read a completed result without waiting for unrelated processing."""
    if cache.index == ':memory:':
        return None
    column = {'folio_maps': 'blob', 'figure_maps': 'digest', 'cover_matches': 'digest'}[table]
    with closing(sqlite3.connect(cache.index)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            return None
        row = db.execute(f'SELECT {column} FROM {table} WHERE key=?', (key,)).fetchone()
        return cache.read(row[0]) if row else None
