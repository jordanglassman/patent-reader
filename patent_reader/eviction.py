"""Opt-in cache maintenance. All decisions use a single locked cache snapshot."""
from collections import Counter, defaultdict
from contextlib import closing
import json
import logging
import os
import re
import shutil
import sqlite3
import time

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .cache import Cache, digest
from .cache_stats import DERIVATIVES, references
from .cleanup import apply_removals, _folio_owner

GIB = 1024 ** 3
DAY = 86400
POLL_SECONDS = 60


class Policy(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    enabled: bool
    limit: int = Field(ge=1, le=100000)
    target: int = Field(ge=1, le=100000)
    reserve: int = Field(ge=0, le=100000)
    days: int = Field(ge=1, le=3650)
    idle_days: int = Field(default=0, ge=0, le=3650)

    @model_validator(mode='after')
    def check_retention(self):
        if self.idle_days == 1:
            raise ValueError('Today and yesterday are protected')
        return self

    @model_validator(mode='after')
    def check_target(self):
        if self.target >= self.limit:
            raise ValueError('Cleanup target must be below the limit')
        return self


DEFAULT = Policy(enabled=False, limit=40, target=32, reserve=15, days=30)


def settings(cache: Cache) -> dict:
    with closing(sqlite3.connect(cache.index)) as db:
        row = db.execute('SELECT settings,report FROM cache_policy WHERE id=1').fetchone()
    return dict(policy=(Policy.model_validate_json(row[0]) if row else DEFAULT).model_dump(),
                report=json.loads(row[1]) if row and row[1] else None)


def save(cache: Cache, policy: Policy) -> None:
    with cache.guard(cleanup=True), closing(sqlite3.connect(cache.index)) as db, db:
        if policy.enabled and policy.reserve * GIB >= shutil.disk_usage(cache.blobs).total:
            raise ValueError('Reserve exceeds disk capacity')
        db.execute('INSERT OR REPLACE INTO cache_policy VALUES (1,?,NULL)', (policy.model_dump_json(),))


def _plan(cache: Cache, db: sqlite3.Connection, policy: Policy, now: int, free: int):
    # Count references across every revision and all three derived-data tables.
    counts = Counter()
    documents = defaultdict(list)
    retired = dict(db.execute('SELECT revision,since FROM superseded'))
    for edition, rev, raw in db.execute('SELECT edition,revision,manifest FROM revisions ORDER BY rowid'):
        record = json.loads(raw)
        if digest(raw) != rev or record['edition'] != edition:
            raise ValueError('Damaged cache index')
        keys = {key for key, _ in references(record)}
        counts.update(keys)
        documents[edition].append((rev, keys))

    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    maps = []
    for table, column, _ in DERIVATIVES:
        if table in tables:
            for key, blob in db.execute(f'SELECT key,{column} FROM {table} ORDER BY key'):
                maps.append((table, key, blob))
                counts[blob] += 1

    objects = {}
    with os.scandir(cache.blobs) as entries:
        for entry in entries:
            if re.fullmatch('[a-f0-9]{64}', entry.name) and entry.is_file(follow_symlinks=False):
                objects[entry.name] = entry.stat(follow_symlinks=False).st_size
    size = cache.index.stat().st_size + sum(objects.values())
    need = max(0, policy.reserve * GIB - free,
               size - policy.target * GIB if size >= policy.limit * GIB else 0)
    files = [(key, length, None) for key, length in objects.items() if not counts[key]]
    savings = sum(length for _, length, _ in files)

    def release(keys) -> None:
        nonlocal savings
        for key in keys:
            counts[key] -= 1
            if counts[key] == 0 and key in objects:
                files.append((key, objects[key], None))
                savings += objects[key]

    revisions = []
    for history in documents.values():
        # Keep older fallback copies if the latest revision lacks a referenced file.
        if not history[-1][1].issubset(objects):
            continue
        for rev, keys in history[:-1]:
            if retired.get(rev, now) <= now - policy.days * DAY:
                revisions.append(rev)
                release(keys)

    removed = set(revisions)
    editions = set()
    today = now - now % DAY
    eligible = list(db.execute("""
        SELECT edition, last_open FROM edition_access
        WHERE last_open < ? ORDER BY last_open, edition""", (today - DAY,)))

    def remove_edition(edition: str) -> None:
        if edition not in documents or edition in editions:
            return
        editions.add(edition)
        for rev, keys in documents[edition]:
            if rev not in removed:
                revisions.append(rev)
                removed.add(rev)
                release(keys)

    # An explicit idle limit applies even with ample disk space.
    if policy.idle_days:
        for edition, last in eligible:
            if last <= today - policy.idle_days * DAY:
                remove_edition(edition)

    lost = {key for key, count in counts.items() if not count}
    discarded = []
    for item in sorted(maps, key=lambda row: objects.get(row[2], 0), reverse=True):
        table, key, blob = item
        source = key.rsplit(':', 1)[-1]
        if (savings < need or (table == 'cover_matches' and source in removed)
                or (table in ('figure_maps', 'chemistry_images') and source in lost)
                or (table == 'folio_maps' and editions and _folio_owner(cache, blob) in editions)):
            discarded.append(item)
            release([blob])

    for edition, _ in eligible:
        if savings >= need:
            break
        remove_edition(edition)
    return editions, revisions, discarded, files, need, savings


def maintain(cache: Cache, preview: Policy | None = None) -> dict | None:
    """A supplied policy is always a dry run. The worker only uses saved settings."""
    with cache.guard(cleanup=True), closing(sqlite3.connect(cache.index)) as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT settings FROM cache_policy WHERE id=1').fetchone()
        policy = preview or (Policy.model_validate_json(row[0]) if row else DEFAULT)
        if preview is None and not policy.enabled:
            return None
        now = int(time.time())
        free = shutil.disk_usage(cache.blobs).free
        editions, revisions, maps, files, need, savings = _plan(cache, db, policy, now, free)
        if preview is not None:
            return dict(editions=len(editions), revisions=len(revisions), maps=len(maps),
                        files=len(files), bytes=savings, shortfall=max(0, need-savings))
        result = apply_removals(cache, db, editions, revisions, maps, files)
        result.update(at=now, shortfall=max(0, need-result['bytes'],
                      policy.reserve * GIB - shutil.disk_usage(cache.blobs).free))
        with db:
            db.execute('UPDATE cache_policy SET report=? WHERE id=1', (json.dumps(result),))
        return result


def check(cache: Cache, previous: tuple | None) -> tuple | None:
    """Poll cheaply between daily passes. Retry a busy cache on the next tick."""
    try:
        state = settings(cache)
        policy = Policy.model_validate(state['policy'])
        if not policy.enabled:
            return None

        def stamp() -> tuple:
            return (cache.blobs.stat().st_mtime_ns, int(time.time()) // DAY,
                    shutil.disk_usage(cache.blobs).free < policy.reserve * GIB, policy)
        if previous != stamp() or state['report'] is None:
            maintain(cache)
            return stamp()
    except BlockingIOError:
        pass
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
        logging.getLogger(__name__).warning('Automatic cache maintenance failed')
    return previous
