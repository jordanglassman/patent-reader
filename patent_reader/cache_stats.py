"""Operator-only cache accounting. Never return keys or per-edition activity."""
from collections.abc import Iterator
from contextlib import closing
import json
import os
import re
import sqlite3
import time

from .cache import Cache, digest

DERIVATIVES = (
    ('folio_maps', 'blob', 'folio'),
    ('figure_maps', 'digest', 'figures'),
    ('chemistry_images', 'digest', 'figures'),
    ('cover_matches', 'digest', 'figures'),
)


def references(record: dict) -> Iterator[tuple[str, str]]:
    for kind in ('html', 'xml', 'text', 'pdf', 'preview'):
        if kind in record:
            yield record[kind]['sha256'], kind
    for sheet in record.get('drawings', {}).get('sheets', []):
        yield sheet['sha256'], 'drawings'


def inventory(cache: Cache) -> dict:
    now = int(time.time())
    kinds: dict[str, str] = {}
    revisions = 0

    def reference(key: str, kind: str) -> None:
        if kinds.setdefault(key, kind) != kind:
            kinds[key] = 'shared'

    with closing(sqlite3.connect(cache.index)) as db:
        db.execute('BEGIN')
        usage = db.execute('SELECT since,hits,misses FROM cache_usage').fetchone()
        editions, tracked, recent = db.execute("""
            SELECT count(*), count(last_open), coalesce(sum(last_open>=?),0)
            FROM (SELECT DISTINCT edition FROM revisions) LEFT JOIN edition_access USING(edition)
            """, (now - now % 86400 - 29 * 86400,)).fetchone()
        for revision, data in db.execute('SELECT revision,manifest FROM revisions'):
            if digest(data) != revision:
                raise OSError('Damaged cache index')
            revisions += 1
            record = json.loads(data)
            for key, kind in references(record):
                reference(key, kind)
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table, column, kind in DERIVATIVES:
            if table in tables:
                for key, in db.execute(f'SELECT {column} FROM {table}'):
                    if key:
                        reference(key, kind)

    sizes = dict(index=cache.index.stat().st_size)
    files = 0
    with os.scandir(cache.blobs) as entries:
        for entry in entries:
            if not re.fullmatch('[a-f0-9]{64}', entry.name) or not entry.is_file(follow_symlinks=False):
                continue
            kind = kinds.pop(entry.name, 'unreferenced')
            sizes[kind] = sizes.get(kind, 0) + entry.stat(follow_symlinks=False).st_size
            files += 1
    since, hits, misses = usage or (None, 0, 0)
    return dict(editions=editions, revisions=revisions, files=files, sizes=sizes,
                cacheBytes=sum(sizes.values()), missing=len(kinds), recent=recent,
                unknown=editions-tracked, since=since, hits=hits, misses=misses)
