"""Synthetic storage accounting. No external retrieval."""
from contextlib import closing
import sqlite3

from patent_reader.cache import Cache
from patent_reader.cache_stats import inventory


def test_shared_objects_revisions_and_optional_derivatives(tmp_path):
    cache = Cache(tmp_path)
    pdf = cache.put(b'pdf')
    record = dict(edition='example', number='example', pdf=dict(sha256=pdf),
                  drawings=dict(sheets=[dict(sha256=cache.put(b'sheet'))]))
    cache.publish(record)
    cache.publish(dict(record, html=dict(sha256=cache.put(b'html'))))
    cache.publish(dict(edition='other', number='other', preview=dict(sha256=pdf),
                       text=dict(sha256='0'*64)))
    cache.put(b'unlinked')
    (cache.blobs/'partial').write_bytes(b'staging')
    with closing(sqlite3.connect(cache.index)) as db, db:
        db.execute('CREATE TABLE folio_maps (key TEXT PRIMARY KEY, blob TEXT)')
        db.execute('INSERT INTO folio_maps VALUES (?, ?)', ('x', cache.put(b'folio')))
        db.execute('CREATE TABLE figure_maps (key TEXT PRIMARY KEY, digest TEXT)')
        db.execute('INSERT INTO figure_maps VALUES (?, ?)', ('y', cache.put(b'fig')))
    stats = inventory(cache)
    assert stats['editions'] == stats['unknown'] == 2
    assert stats['revisions'] == 3 and stats['files'] == 6 and stats['missing'] == 1
    assert stats['sizes'] == dict(shared=3, drawings=5, html=4, unreferenced=8,
                                  folio=5, figures=3, index=cache.index.stat().st_size)
    assert stats['cacheBytes'] == sum(stats['sizes'].values())
