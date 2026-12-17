"""Synthetic snapshots only. Verify cleanup never mutates retained revisions."""
from contextlib import closing
import sqlite3

import pytest

from patent_reader.cache import Cache
from patent_reader.cleanup import Changed, Cleanup, cleanup


def test_cleanup_retains_shared_files_and_latest(tmp_path):
    cache = Cache(tmp_path)
    shared = cache.put(b'shared')
    spare = cache.put(b'orphan')
    first, second = 'US1234567B2', 'US1234568B2'
    def publish(edition, text):
        return cache.publish(dict(edition=edition, number=edition[:-2], pdf=dict(sha256=shared),
                                  text=dict(sha256=cache.put(text))))
    old = publish(first, b'old')
    current = publish(first, b'current')
    other = publish(second, b'current')
    cache.record_open(first, True)
    with closing(sqlite3.connect(cache.index)) as db, db:
        db.execute('CREATE TABLE cover_matches (key TEXT PRIMARY KEY, digest TEXT)')
        db.execute('INSERT INTO cover_matches VALUES (?,?)', ('v:'+old, cache.put(b'cover')))
        db.execute('CREATE TABLE folio_maps (key TEXT PRIMARY KEY, blob TEXT)')
        db.execute('INSERT INTO folio_maps VALUES (?,?)', ('key', shared))
        owned = b'{"id":"US1234567B2"}'
        db.execute('INSERT INTO folio_maps VALUES (?,?)', ('owned', cache.put(owned)))
    def apply(action, editions=None):
        operation = Cleanup(action=action, editions=editions or [])
        plan = cleanup(cache, operation, 'one')
        operation.confirmation = plan.pop('confirmation')
        with pytest.raises(Changed):
            cleanup(cache, operation, 'two')
        assert cleanup(cache, operation, 'one') == dict(plan, failed=0)
        return plan
    assert apply('older')['bytes'] == 8
    assert cache.find(first, old) is None and cache.find(first)['revision'] == current
    assert apply('editions', [first])['bytes'] == len(owned)
    assert cache.find(first) is None and cache.find(second)['revision'] == other
    assert cache.read(shared) == b'shared' and cache.read(spare) == b'orphan'
    assert apply('maps')['bytes'] == 0
    assert cache.read(shared) == b'shared'
    assert apply('unreferenced')['bytes'] == 6
    assert cache.read(spare) is None
    with closing(sqlite3.connect(cache.index)) as db:
        assert not db.execute('SELECT * FROM edition_access').fetchall()
    publish(first, b'current')
    assert apply('editions', [first, second])['bytes'] == 13
    assert cache.editions() == []


def test_cleanup_skips_symlinks_and_staging_and_expires(tmp_path, monkeypatch):
    from patent_reader import cleanup as module
    cache = Cache(tmp_path)
    temporary = cache.blobs/'staging'
    temporary.write_bytes(b'temp')
    (cache.blobs/('a'*64)).symlink_to(temporary)
    ref = cache.put(b'unused')
    operation = Cleanup(action='unreferenced')
    preview = cleanup(cache, operation, 'test')
    assert preview['bytes'] == 6
    operation.confirmation = preview['confirmation']
    monkeypatch.setattr(module.time, 'time', lambda: 9999999999)
    with pytest.raises(Changed):
        cleanup(cache, operation, 'test')
    assert cache.read(ref) == b'unused' and temporary.is_file()


def test_failed_unlink_is_reported_and_recoverable(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    edition = 'US1234567B2'
    blob = cache.put(b'synthetic')
    cache.publish(dict(edition=edition, number=edition[:-2], html=dict(sha256=blob)))
    operation = Cleanup(action='editions', editions=[edition])
    operation.confirmation = cleanup(cache, operation, 'test')['confirmation']
    def denied(path):
        raise PermissionError
    monkeypatch.setattr(type(tmp_path), 'unlink', denied)
    result = cleanup(cache, operation, 'test')
    assert result['failed'] == 1 and result['bytes'] == result['files'] == 0
    assert cache.find(edition) is None
    assert cleanup(cache, Cleanup(action='unreferenced'), 'test')['bytes'] == 9
