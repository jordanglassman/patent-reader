"""Read-only public filing lookup. No reading history or network access."""
from contextlib import closing
from datetime import date
from pathlib import Path
import sqlite3

from .family import supported


def choices(path: Path, serial: str) -> list[dict]:
    key = serial.replace('/', '').replace(',', '')
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if db.execute('PRAGMA user_version').fetchone() != (1,):
            raise ValueError('Unknown filing catalog')
        rows = db.execute("""
            SELECT edition, day, source FROM filings
            WHERE serial=? ORDER BY day, edition
        """, (key,)).fetchall()
    return [dict(edition=edition, day=date.fromisoformat(day).isoformat(),
                 withdrawalUnchecked=source == 'ipg260922.zip')
            for edition, day, source in rows if supported(edition)]
