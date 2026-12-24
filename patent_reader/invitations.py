"""Hosted admission store and operator CLI. Never log raw credentials."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from typing import Iterator
from urllib.parse import urlsplit

from .traffic import Traffic

DAY = 86400
REMEMBER = 90 * DAY
IDLE = 2 * 3600
LEVELS = (0, 1, 2, 3, 6, 7)
WORDS = ('amber apple birch brook cedar cloud coral dune fern field frost grape hill iris '
         'jade lake lemon maple marble mint moon ocean olive orbit pearl pine plum rain '
         'river sand sky stone sun tiger tulip wave').split()


def token() -> str:
    return secrets.token_urlsafe(32)


def fingerprint(value: str) -> str:
    return sha256(value.encode()).hexdigest()


class Invitations:
    def __init__(self, path: Path, origin: str, *, pilot: bool = False, admin_levels: bool = False):
        url = urlsplit(origin)
        if (not url.hostname or not re.fullmatch(r'[a-z0-9.-]+', url.hostname)
                or origin != 'https://' + url.hostname + (f':{url.port}' if url.port else '')):
            raise ValueError('Configure an exact HTTPS origin without a trailing slash')
        self.pilot = pilot
        self.public_levels = not pilot or admin_levels
        self.odp = None
        self.traffic = Traffic()
        self.origin = origin
        self.host = url.hostname
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            # Bind a fresh store to one admission mode before creating credentials.
            # Never migrate, prune or re-enable readers from a pre-pilot store.
            db.execute('BEGIN IMMEDIATE')
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                # Claim even a non-pilot store before executescript commits the lock.
                db.execute('CREATE TABLE policy (id INTEGER PRIMARY KEY, paused INTEGER NOT NULL)')
                if pilot:
                    db.execute('CREATE TABLE pilot_store (origin TEXT NOT NULL)')
                    db.execute('INSERT INTO pilot_store VALUES (?)', (origin,))
            else:
                marked = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pilot_store'").fetchone()
                if bool(marked) != pilot or (pilot and db.execute(
                        'SELECT origin FROM pilot_store').fetchall() != [(origin,)]):
                    raise RuntimeError('Admission store does not match pilot mode or origin')
            db.executescript('''
                CREATE TABLE IF NOT EXISTS policy (id INTEGER PRIMARY KEY, paused INTEGER NOT NULL);
                INSERT OR IGNORE INTO policy VALUES (1, 0);
                CREATE TABLE IF NOT EXISTS entrance (
                    id INTEGER PRIMARY KEY, level INTEGER NOT NULL, delay INTEGER NOT NULL,
                    revision INTEGER NOT NULL);
                INSERT OR IGNORE INTO entrance VALUES (1, 6, 5, 0);
                CREATE TABLE IF NOT EXISTS challenges (
                    digest TEXT PRIMARY KEY, answer TEXT NOT NULL, issued REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS operators (
                    digest TEXT PRIMARY KEY, active INTEGER NOT NULL, expires INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS admissions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL,
                    invite TEXT UNIQUE, expires INTEGER NOT NULL,
                    visitor TEXT UNIQUE, remembered INTEGER, session TEXT,
                    started INTEGER, activity INTEGER);
                CREATE INDEX IF NOT EXISTS admission_expiry ON admissions(coalesce(remembered, expires));
                CREATE TABLE IF NOT EXISTS roster (id INTEGER PRIMARY KEY, version INTEGER NOT NULL);
                INSERT OR IGNORE INTO roster VALUES (1, 0);
                CREATE TRIGGER IF NOT EXISTS added AFTER INSERT ON admissions
                    BEGIN UPDATE roster SET version=version+1; END;
                CREATE TRIGGER IF NOT EXISTS removed AFTER DELETE ON admissions
                    BEGIN UPDATE roster SET version=version+1; END;
                CREATE TRIGGER IF NOT EXISTS redeemed AFTER UPDATE OF visitor ON admissions
                    BEGIN UPDATE roster SET version=version+1; END;
            ''')
            if self.policy(db)['resume'] not in LEVELS[:-1]:
                raise RuntimeError('Invalid saved admission level')
            if not self.public_levels and self.policy(db)['resume'] != 6:
                raise RuntimeError('Pilot requires invitation-only admission')
        self.prune()

    def prune(self) -> None:
        now = int(time.time())
        with self.connection() as db:
            db.execute('DELETE FROM admissions WHERE coalesce(remembered, expires)<=?', (now,))
            db.execute('DELETE FROM operators WHERE expires<=?', (now,))
            db.execute('DELETE FROM challenges WHERE issued<=?', (now - 600,))
        self.traffic.expire()

    def reset_access(self, version: int, revision: int) -> bool:
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            policy = self.policy(db)
            if (policy['revision'] != revision or
                    db.execute('SELECT version FROM roster WHERE id=1').fetchone()[0] != version):
                return False
            self._set(db, 6, policy['delay'], False)
            db.execute('DELETE FROM admissions')
            return True

    @classmethod
    def configured(cls) -> 'Invitations':
        mode = os.environ.get('PATENT_READER_PILOT', '0')
        if mode not in ('0', '1'):
            raise RuntimeError('Invalid pilot setting')
        levels = os.environ.get('PATENT_READER_ADMIN_LEVELS', '0')
        if levels not in ('0', '1'):
            raise RuntimeError('Invalid admin levels setting')
        return cls(Path(os.environ['PATENT_READER_ACCESS_DB']), os.environ['PATENT_READER_ORIGIN'],
                   pilot=mode == '1', admin_levels=levels == '1')

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path)
        try:
            with db:
                yield db
        finally:
            db.close()

    def issue(self, label: str = '', hours: int = 24) -> str:
        return self.issue_record(label, hours)[1]

    def issue_record(self, label: str, hours: int) -> tuple[int, str]:
        if not 1 <= hours <= 24 * 90:
            raise ValueError('Choose a lifetime between 1 and 2160 hours')
        code = token()
        with self.connection() as db:
            result = db.execute('INSERT INTO admissions(label, invite, expires) VALUES (?,?,?)',
                                (label, fingerprint(code), int(time.time()) + hours * 3600))
            assert result.lastrowid is not None
            return result.lastrowid, self.origin + '/invite#' + code

    @staticmethod
    def policy(db: sqlite3.Connection) -> dict:
        paused, level, delay, revision = db.execute("""
            SELECT paused, level, delay, revision FROM policy JOIN entrance USING(id) WHERE id=1
        """).fetchone()
        return dict(level=7 if paused else level, resume=level, delay=delay, revision=revision)

    def configure(self, level: int, delay: int, revision: int) -> bool:
        if not self.public_levels and level not in (6, 7):
            return False
        if level not in LEVELS or not 1 <= delay <= 300:
            raise ValueError('Invalid admission policy')
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            current = self.policy(db)
            if current['revision'] != revision:
                return False
            self._set(db, current['resume'] if level == 7 else level, delay, level == 7)
            return True

    @staticmethod
    def _set(db: sqlite3.Connection, level: int, delay: int, paused: bool) -> None:
        db.execute('UPDATE policy SET paused=? WHERE id=1', (paused,))
        db.execute('UPDATE entrance SET level=?, delay=?, revision=revision+1 WHERE id=1',
                   (level, delay))
        db.execute('DELETE FROM challenges')

    def entrance(self) -> dict:
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            policy = self.policy(db)
            level = policy['level']
            info = dict(level=level, revision=policy['revision'])
            if level in (2, 3):
                key = token()
                answer = f'{secrets.choice(WORDS)}-{secrets.choice(WORDS)}-{secrets.randbelow(1000):03d}'
                now = time.time()
                db.execute('DELETE FROM challenges WHERE issued<=?', (now - 600,))
                db.execute('INSERT INTO challenges VALUES (?,?,?)',
                           (fingerprint(key), fingerprint(answer), now))
                info.update(key=key, code=answer, delay=policy['delay'] if level == 3 else 0)
            return info

    def admit(self, level: int, revision: int, key: str = '', answer: str = '') -> tuple[str, str] | None:
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            policy = self.policy(db)
            if not self.public_levels or level not in (0, 1, 2, 3) or level != policy['level'] or revision != policy['revision']:
                return None
            now = time.time()
            if level in (2, 3):
                delay = policy['delay'] if level == 3 else 0
                used = db.execute("""DELETE FROM challenges WHERE digest=? AND answer=?
                    AND issued>? AND issued<=?""",
                    (fingerprint(key), fingerprint(answer.strip().lower()), now - 600, now - delay))
                if used.rowcount != 1:
                    return None
            visitor, session = token(), token()
            started = int(now)
            db.execute("""INSERT INTO admissions(label, expires, visitor, remembered, session, started, activity)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (f'Level {level}', started, fingerprint(visitor), started + REMEMBER,
                 fingerprint(session), started, started))
            return visitor, session

    def redeem(self, code: str) -> tuple[str, str] | None:
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}', code):
            return None
        visitor, session = token(), token()
        now = int(time.time())
        with self.connection() as db:
            changed = db.execute('''UPDATE admissions SET invite=NULL, visitor=?, remembered=?,
                session=?, started=?, activity=? WHERE invite=? AND expires>?
                AND (SELECT paused FROM policy WHERE id=1)=0
                AND (SELECT level FROM entrance WHERE id=1)=6''',
                (fingerprint(visitor), now + REMEMBER, fingerprint(session), now, now,
                 fingerprint(code), now))
            return (visitor, session) if changed.rowcount == 1 else None

    def recognize(self, visitor: str, session: str) -> tuple[str, str] | None:
        if not visitor:
            return None
        now = int(time.time())
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            key = fingerprint(visitor)
            row = db.execute('''SELECT session, started, activity FROM admissions
                WHERE visitor=? AND remembered>?''', (key, now)).fetchone()
            if not row:
                return None
            previous, started, activity = row
            if (not secrets.compare_digest(previous, fingerprint(session))
                    or now >= started + DAY or now >= activity + IDLE):
                session, started = token(), now
            db.execute('''UPDATE admissions SET remembered=?, session=?, started=?, activity=?
                       WHERE visitor=?''', (now + REMEMBER, fingerprint(session), started, now, key))
            return visitor, session

    def forget(self, visitor: str) -> None:
        with self.connection() as db:
            db.execute('DELETE FROM admissions WHERE visitor=?', (fingerprint(visitor),))

    def pause(self, paused: bool) -> None:
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            current = self.policy(db)
            self._set(db, current['resume'], current['delay'], paused)

    def revoke(self, record: int) -> bool:
        with self.connection() as db:
            return db.execute('DELETE FROM admissions WHERE id=?', (record,)).rowcount == 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    create = commands.add_parser('create')
    create.add_argument('--label', default='')
    create.add_argument('--hours', type=int, default=24)
    commands.add_parser('revoke').add_argument('id', type=int)
    for command in ('list', 'pause', 'resume'):
        commands.add_parser(command)
    args = parser.parse_args()
    store = Invitations.configured()
    if args.action == 'create':
        print(store.issue(args.label, args.hours))
    elif args.action == 'revoke':
        if not store.revoke(args.id):
            parser.error('Unknown invitation or browser ID')
    elif args.action == 'list':
        with store.connection() as db:
            print('Admission level', store.policy(db)['level'])
            for row in db.execute("""SELECT id, label,
                CASE WHEN coalesce(remembered, expires)<=? THEN 'expired'
                WHEN visitor IS NULL THEN 'pending' ELSE 'admitted' END,
                datetime(coalesce(remembered, expires), 'unixepoch') FROM admissions ORDER BY id""",
                (int(time.time()),)):
                print(*row, 'UTC', sep='  ')
    else:
        store.pause(args.action == 'pause')


if __name__ == '__main__':
    main()
