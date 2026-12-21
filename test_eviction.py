"""Disposable synthetic caches. No reader data or live requests."""
from contextlib import closing
import sqlite3
from types import SimpleNamespace

import pytest

from patent_reader import eviction
from patent_reader.cache import Cache
from patent_reader.eviction import DAY, Policy, check, maintain, save, settings


@pytest.fixture
def store(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    now = [1700000000]
    disk = SimpleNamespace(total=10000000, free=9000000)
    monkeypatch.setattr(eviction.time, 'time', lambda: now[0])
    monkeypatch.setattr(eviction.shutil, 'disk_usage', lambda _: disk)
    monkeypatch.setattr(eviction, 'GIB', 100000)
    return cache, now, disk


def policy(**values):
    return Policy(**(dict(enabled=True, limit=4, target=3, reserve=1, days=30) | values))


def publish(cache, key, data, shared=None):
    record = dict(edition=key, number=key, text=dict(sha256=cache.put(data)))
    if shared:
        record['pdf'] = dict(sha256=shared)
    return cache.publish(record)


def test_disabled_preview_and_lru_across_restart(store, tmp_path):
    cache, now, disk = store
    limits = policy(limit=5, target=4)
    shared = cache.put(b'shared')
    for i in range(3):
        publish(cache, str(i), bytes([i])*160000, shared)
        cache.record_open(str(i), True)
        now[0] += 1
    now[0] += 2 * DAY
    cache.record_open('0', True)
    assert maintain(cache) is None
    assert maintain(cache, limits)['bytes'] == 160000
    assert len(cache.editions()) == 3
    save(cache, limits)
    cache = Cache(tmp_path)
    with cache.guard():
        assert check(cache, None) is None
    state = check(cache, None)
    assert state and settings(cache)['report']['editions'] == 1
    assert cache.editions() == ['0', '2']
    assert cache.read(shared) == b'shared'
    save(cache, policy(enabled=False))
    assert check(cache, state) is None


def test_low_space_analysis_before_editions_and_protection(store):
    cache, now, disk = store
    text = cache.put(b'protected')
    publish(cache, 'old', b'old')
    cache.record_open('old', True)
    now[0] += 2*DAY
    publish(cache, 'unknown', b'protected')
    publish(cache, 'recent', b'recent')
    cache.record_open('recent', True)
    with closing(sqlite3.connect(cache.index)) as db, db:
        db.execute('CREATE TABLE folio_maps (key TEXT PRIMARY KEY, blob TEXT)')
        db.execute('INSERT INTO folio_maps VALUES (?,?)', ('map', cache.put(b'analysis')))
        db.execute('INSERT INTO folio_maps VALUES (?,?)', ('shared', text))
    save(cache, policy())
    stamp = check(cache, None)
    disk.free = 99995
    check(cache, stamp)
    assert settings(cache)['report']['bytes'] == 8
    assert len(cache.editions()) == 3
    disk.free = 100
    result = maintain(cache)
    assert result['shortfall'] > 0 and result['editions'] == 1
    assert cache.editions() == ['recent', 'unknown'] and cache.read(text) == b'protected'


def test_revision_age_reactivation_and_daily_sweep(store):
    cache, now, disk = store
    first = publish(cache, 'x', b'first')
    now[0] += 100*DAY
    second = publish(cache, 'x', b'second')
    save(cache, policy())
    state = check(cache, None)
    assert cache.find('x', first)
    now[0] += 29*DAY
    assert publish(cache, 'x', b'first') == first
    now[0] += 2*DAY
    state = check(cache, state)
    assert cache.find('x', second)
    now[0] += 30*DAY
    check(cache, state)
    assert not cache.find('x', second) and cache.find('x')['revision'] == first
    assert settings(cache)['report']['bytes'] == 6


def test_new_files_trigger_maintenance_and_damaged_index_aborts(store):
    cache, now, disk = store
    save(cache, policy())
    stamp = check(cache, None)
    key = cache.put(b'orphan')
    check(cache, stamp)
    assert cache.read(key) is None
    publish(cache, 'x', b'text')
    with closing(sqlite3.connect(cache.index)) as db, db:
        db.execute("UPDATE revisions SET revision='broken'")
    orphan = cache.put(b'untouched')
    with pytest.raises(ValueError):
        maintain(cache)
    assert cache.read(orphan) == b'untouched'


def test_background_worker_runs_without_a_reader_request(tmp_path, monkeypatch):
    import time
    from fastapi.testclient import TestClient
    from patent_reader.api import create_app
    from patent_reader.service import Reader

    cache = Cache(tmp_path)
    key = cache.put(b'unreferenced')
    save(cache, policy(reserve=0))
    monkeypatch.setattr(eviction, 'POLL_SECONDS', .02)
    with TestClient(create_app(Reader(cache, offline=True))):
        deadline = time.monotonic() + 3
        while not settings(cache)['report'] and time.monotonic() < deadline:
            time.sleep(.02)
    assert settings(cache)['report']['files'] == 1
    assert cache.read(key) is None


def test_legacy_retirement_migration_and_missing_latest_input(store, tmp_path):
    cache, now, disk = store
    first = publish(cache, 'x', b'first')
    latest = publish(cache, 'x', b'latest')
    with closing(sqlite3.connect(cache.index)) as db, db:
        db.execute('DROP TABLE superseded')
    now[0] += 100 * DAY
    cache = Cache(tmp_path)
    save(cache, policy())
    assert maintain(cache)['revisions'] == 0
    now[0] += 31 * DAY
    (cache.blobs / cache.find('x', latest)['text']['sha256']).unlink()
    assert maintain(cache)['revisions'] == 0 and cache.find('x', first)
    cache.put(b'latest')
    assert maintain(cache)['revisions'] == 1


def test_daily_access_migration_and_midnight_protection(store, tmp_path):
    cache, now, disk = store
    day = now[0] // DAY * DAY
    publish(cache, 'sample', b'x' * 160000)
    with closing(sqlite3.connect(cache.index)) as db, db:
        db.execute('INSERT INTO edition_access VALUES (?,?)', ('sample', day + DAY - 1))
    cache = Cache(tmp_path)
    with closing(sqlite3.connect(cache.index)) as db:
        assert db.execute('SELECT * FROM edition_access').fetchall() == [('sample', day)]
        now[0] = day + DAY - 1
        cache.record_open('sample', True)
        cache.record_open('sample', True)
        assert db.execute('SELECT * FROM edition_access').fetchall() == [('sample', day)]
        assert db.execute('SELECT hits FROM cache_usage').fetchone() == (2,)
    disk.free = 0
    now[0] += 2
    assert maintain(cache, policy())['editions'] == 0
    now[0] += DAY
    assert maintain(cache, policy())['editions'] == 1
    assert cache.editions() == ['sample']


def test_idle_cleanup_preview_shared_objects_and_unknown_age(store):
    cache, now, disk = store
    shared = cache.put(b'shared')
    xml = cache.put(b'xml')
    cache.publish(dict(edition='old', number='old', xml=dict(sha256=xml), pdf=dict(sha256=shared)))
    cache.record_open('old', True)
    publish(cache, 'unknown', b'unscheduled')
    assert maintain(cache, policy())['files'] == 0
    now[0] += 30 * DAY
    publish(cache, 'current', b'opened', shared)
    cache.record_open('current', True)
    with closing(sqlite3.connect(cache.index)) as db, db:
        db.execute('CREATE TABLE folio_maps (key TEXT PRIMARY KEY, blob TEXT)')
        db.execute('INSERT INTO folio_maps VALUES (?,?)', ('map', cache.put(b'{"id":"old"}')))
    assert maintain(cache, policy())['editions'] == 0
    limits = policy(idle_days=30)
    preview = maintain(cache, limits)
    assert preview['editions'] == preview['maps'] == 1
    assert cache.read(xml) == b'xml' and cache.find('old')
    save(cache, limits)
    assert maintain(cache)['files'] == 2
    assert cache.read(xml) is None and cache.read(shared) == b'shared'
    assert cache.editions() == ['current', 'unknown']
    with closing(sqlite3.connect(cache.index)) as db:
        assert db.execute("SELECT count(*) FROM edition_access WHERE edition='old'").fetchone() == (0,)


def test_disk_reserve_checks_new_files_only(store):
    cache, now, disk = store
    key = cache.put(b'existing')
    save(cache, policy())
    disk.free = eviction.GIB + 2
    assert cache.put(b'existing') == key
    with pytest.raises(OSError, match='reserve'):
        cache.put(b'new')
    assert cache.read(key) == b'existing'
    save(cache, policy(enabled=False))
    assert cache.put(b'new')
    with pytest.raises(ValueError):
        policy(idle_days=1)
