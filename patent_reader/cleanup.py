"""Explicit operator cleanup. Recompute the preview before committing any removal."""
from contextlib import closing
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .cache import Cache, digest
from .cache_stats import DERIVATIVES, references

_SECRET = secrets.token_bytes(32)


class Cleanup(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    action: Literal['editions', 'older', 'unreferenced', 'maps']
    editions: list[str] = Field(default_factory=list, max_length=50)
    confirmation: str | None = Field(None, pattern=r'^[0-9]{10}\.[0-9a-f]{64}$')

    @model_validator(mode='after')
    def validate_selection(self):
        if (bool(self.editions) != (self.action == 'editions')
                or len(set(self.editions)) != len(self.editions)
                or any(not re.fullmatch(r'US[0-9]{1,11}(?:A[19]?|B[12])', e) for e in self.editions)):
            raise ValueError('Expected distinct full US edition identifiers')
        return self


class Changed(Exception):
    pass


def _folio_owner(cache: Cache, blob: str) -> str | None:
    """Historical processor keys are opaque. Only a verified positive map names its edition."""
    data = cache.read(blob)
    if not data:
        return None
    try:
        mapping = json.loads(data)
    except ValueError:
        return None
    if isinstance(mapping, dict) and isinstance(mapping.get('id'), str):
        return mapping['id']
    return None


def cleanup(cache: Cache, request: Cleanup, operator: str) -> dict:
    with cache.guard(cleanup=True), closing(sqlite3.connect(cache.index)) as db:
        db.execute('BEGIN IMMEDIATE')
        selected = set(request.editions)
        latest = dict(db.execute('SELECT edition,max(rowid) FROM revisions GROUP BY edition'))
        if selected - latest.keys():
            raise LookupError('Unknown edition')
        removed, retained = set(), set()
        revisions = []
        for row, edition, revision, data in db.execute(
                'SELECT rowid,edition,revision,manifest FROM revisions ORDER BY rowid'):
            record = json.loads(data)
            if digest(data) != revision or record['edition'] != edition:
                raise ValueError('Damaged cache index')
            drop = edition in selected or (request.action == 'older' and latest[edition] != row)
            if drop:
                revisions.append(revision)
            for key, _ in references(record):
                (removed if drop else retained).add(key)

        # Do not let the order of the map tables affect sheet ownership.
        lost_inputs = removed - retained
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        maps = []
        deleted = set(revisions)
        for table, column, _ in DERIVATIVES:
            if table not in tables:
                continue
            for key, blob in db.execute(f'SELECT key,{column} FROM {table} ORDER BY key'):
                source = key.rsplit(':', 1)[-1]
                drop = (request.action == 'maps'
                        or (table == 'cover_matches' and source in deleted)
                        or (table in ('figure_maps', 'chemistry_images') and source in lost_inputs)
                        or (table == 'folio_maps' and bool(selected) and _folio_owner(cache, blob) in selected))
                if drop:
                    maps.append((table, key, blob))
                if blob:
                    (removed if drop else retained).add(blob)

        files = []
        with os.scandir(cache.blobs) as entries:
            for entry in entries:
                name = entry.name
                if (name in retained or (request.action != 'unreferenced' and name not in removed)
                        or not re.fullmatch('[0-9a-f]{64}', name) or not entry.is_file(follow_symlinks=False)):
                    continue
                stat = entry.stat(follow_symlinks=False)
                files.append((name, stat.st_size, stat.st_mtime_ns))
        result = dict(editions=len(selected), revisions=len(revisions), maps=len(maps),
                      files=len(files), bytes=sum(size for _, size, _ in files))
        now = int(time.time())
        expires = int(request.confirmation[:10]) if request.confirmation else now + 300
        plan = json.dumps([operator, expires, request.action, sorted(selected), revisions,
                           maps, sorted(files)]).encode()
        token = f'{expires}.' + hmac.digest(_SECRET, plan, 'sha256').hex()
        if not request.confirmation:
            return dict(result, confirmation=token)
        if now >= expires or not hmac.compare_digest(token, request.confirmation):
            raise Changed
        return apply_removals(cache, db, selected, revisions, maps, files)


def apply_removals(cache: Cache, db: sqlite3.Connection, selected: set[str], revisions: list[str],
                   maps: list[tuple], files: list[tuple]) -> dict:
    """Caller holds the exclusive cache guard and has checked every retained reference."""
    result = dict(editions=len(selected), revisions=len(revisions), maps=len(maps),
                  files=len(files), bytes=sum(size for _, size, _ in files))
    db.executemany('DELETE FROM superseded WHERE revision=?', [(r,) for r in revisions])
    db.executemany('DELETE FROM revisions WHERE revision=?', [(r,) for r in revisions])
    db.executemany('DELETE FROM edition_access WHERE edition=?', [(e,) for e in selected])
    for table, key, _ in maps:
        db.execute(f'DELETE FROM {table} WHERE key=?', (key,))
    # Commit first. A crash leaves unreferenced files, never broken retained links.
    db.commit()
    failed = 0
    for name, size, _ in files:
        try:
            (cache.blobs / name).unlink()
        except OSError:
            failed += 1
            result['bytes'] -= size
            result['files'] -= 1
    return dict(result, failed=failed)
