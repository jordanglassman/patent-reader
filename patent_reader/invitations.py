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

DAY = 86400
REMEMBER = 90 * DAY
IDLE = 2 * 3600


def token() -> str:
    return secrets.token_urlsafe(32)


def fingerprint(value: str) -> str:
    return sha256(value.encode()).hexdigest()


class Invitations:
    def __init__(self, path: Path, origin: str):
        url = urlsplit(origin)
        if (not url.hostname or not re.fullmatch(r'[a-z0-9.-]+', url.hostname)
                or origin != 'https://' + url.hostname + (f':{url.port}' if url.port else '')):
            raise ValueError('Configure an exact HTTPS origin without a trailing slash')
        self.origin = origin
        self.host = url.hostname
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS policy (id INTEGER PRIMARY KEY, paused INTEGER NOT NULL);
                INSERT OR IGNORE INTO policy VALUES (1, 0);
                CREATE TABLE IF NOT EXISTS operators (
                    digest TEXT PRIMARY KEY, active INTEGER NOT NULL, expires INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS admissions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL,
                    invite TEXT UNIQUE, expires INTEGER NOT NULL,
                    visitor TEXT UNIQUE, remembered INTEGER, session TEXT,
                    started INTEGER, activity INTEGER);
            ''')

    @classmethod
    def configured(cls) -> 'Invitations':
        return cls(Path(os.environ['PATENT_READER_ACCESS_DB']), os.environ['PATENT_READER_ORIGIN'])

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

    def redeem(self, code: str) -> tuple[str, str] | None:
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}', code):
            return None
        visitor, session = token(), token()
        now = int(time.time())
        with self.connection() as db:
            changed = db.execute('''UPDATE admissions SET invite=NULL, visitor=?, remembered=?,
                session=?, started=?, activity=? WHERE invite=? AND expires>?
                AND (SELECT paused FROM policy WHERE id=1)=0''',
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
            db.execute('UPDATE policy SET paused=? WHERE id=1', (paused,))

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
            print('Paused' if db.execute('SELECT paused FROM policy').fetchone()[0] else 'Invite only')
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
