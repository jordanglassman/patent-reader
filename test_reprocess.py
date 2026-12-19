"""Offline cache upgrades from synthetic source fixtures."""
from contextlib import closing
import sqlite3
from threading import Event
from unittest.mock import Mock

from patent_reader import figures, folio, google_html, representative, reprocess, service, sources
from patent_reader.cache_stats import inventory
from test_api import reader


def test_upgrades_are_local_idempotent_and_do_not_count_as_opens(reader, monkeypatch):
    edition = reader.open('1234567')['edition']
    cache = reader.cache
    original = cache.find(edition)
    before = inventory(cache)
    reader.fetch = Mock(side_effect=AssertionError)
    monkeypatch.setattr(folio, 'scan_map', Mock())
    monkeypatch.setattr(google_html, 'VERSION', 'changed')
    version = reprocess.signature()
    reprocess.run(reader, version, Event())
    updated = cache.find(edition)
    assert updated['text']['version'].startswith('changed:')
    assert updated['drawings'] == original['drawings']
    assert updated['html'] == original['html'] and updated['pdf'] == original['pdf']
    assert cache.find(edition, original['revision']) == original
    assert reprocess.status(cache)['updated'] == 1
    assert sources.sheets.call_count == 1
    folio.scan_map.assert_called_once_with(cache, updated)
    reprocess.run(reader, version, Event())
    assert folio.scan_map.call_count == 1
    reprocess.queue(cache)
    assert reprocess.status(cache)['state'] == 'queued'
    reprocess.run(reader, version, Event())
    assert reprocess.status(cache)['unchanged'] == 1
    monkeypatch.setattr(service, 'DRAWING_VERSION', 'second')
    reprocess.run(reader, reprocess.signature(), Event())
    assert cache.find(edition)['drawings']['version'].startswith('second:')
    assert sources.sheets.call_count == 2
    after = inventory(cache)
    assert after['revisions'] == before['revisions'] + 2
    assert all(before[k] == after[k] for k in ('hits', 'misses', 'recent'))
    reader.fetch.assert_not_called()


def test_failed_or_degraded_rebuild_never_displaces_previous_revision(reader, monkeypatch):
    old = reader.open('1234567')
    key = old['edition']
    reader.fetch = Mock(side_effect=AssertionError)
    monkeypatch.setattr(service, 'DRAWING_VERSION', 'new')
    sources.sheets.side_effect = ValueError
    assert reprocess.rebuild(reader, key) == 'failed'
    sources.sheets.side_effect = None
    sources.sheets.return_value = [], 'uncertain', False
    assert reprocess.rebuild(reader, key) == 'review'
    assert reader.cache.find(key)['revision'] == old['revision']
    (reader.cache.blobs/old['html']['sha256']).unlink()
    assert reprocess.rebuild(reader, key) == 'skipped'
    reader.fetch.assert_not_called()


def test_concurrent_refresh_wins_and_another_edition_still_updates(reader, monkeypatch):
    key = reader.open('1234567')['edition']
    other = reader.open('2001/0000000')['edition']
    reader.fetch = Mock(side_effect=AssertionError)
    monkeypatch.setattr(google_html, 'VERSION', 'changed')
    def refresh(cache, record):
        concurrent = cache.find(key)
        concurrent.pop('revision')
        concurrent['html']['at'] = 'concurrent'
        cache.publish(concurrent)
    monkeypatch.setattr(folio, 'scan_map', refresh)
    reprocess.run(reader, 'new', Event())
    assert reader.cache.find(key)['html']['at'] == 'concurrent'
    assert reader.cache.find(other)['text']['version'].startswith('changed:')
    assert reprocess.status(reader.cache)['skipped'] == 1
    reader.fetch.assert_not_called()


def test_figure_tools_reuse_versioned_cache(reader, monkeypatch):
    doc = reader.open('2001/0000000')
    cache = reader.cache
    record = cache.find(doc['edition'])
    sha = record['drawings']['sheets'][0]['sha256']
    monkeypatch.setattr(figures, 'detect', Mock(return_value=[]))
    monkeypatch.setattr(representative, 'locate', Mock(return_value=None))
    figures.sheet_figures(cache, sha, cache.read(sha))
    representative.representative(cache, record)
    monkeypatch.setattr(figures, 'VERSION', 'new')
    monkeypatch.setattr(representative, 'VERSION', 'new')
    for _ in range(2):
        assert reprocess.rebuild(reader, doc['edition']) == 'unchanged'
    assert figures.detect.call_count == representative.locate.call_count == 2


def test_damaged_edition_and_interrupted_run(reader, monkeypatch):
    key = reader.open('1234567')['edition']
    reader.open('2001/0000000')
    with closing(sqlite3.connect(reader.cache.index)) as db, db:
        db.execute("UPDATE revisions SET manifest=? WHERE edition=?", (b'broken', key))
    stop = Event()
    stop.set()
    reprocess.run(reader, 'v1', stop)
    assert reprocess.status(reader.cache)['checked'] == 0
    stop.clear()
    reprocess.run(reader, 'v1', stop)
    result = reprocess.status(reader.cache)
    assert result['checked'] == 2 and result['failed'] == result['unchanged'] == 1


def test_held_date_change_does_not_relabel_saved_pdf(reader, monkeypatch):
    old = reader.open('2001/0000000')
    key = old['edition']
    changed = dict(old['metadata'], publication_date='2021-01-02')
    monkeypatch.setattr(sources, 'inspect_html', Mock(return_value=(key, changed)))
    assert reprocess.rebuild(reader, key) == 'review'
    assert reader.cache.find(key)['revision'] == old['revision']


def test_html_only_upgrade_never_treats_preview_as_verified(reader, monkeypatch):
    original = reader.open('1234567')
    cache = reader.cache
    key = original['edition']
    partial = cache.find(key)
    partial.pop('revision')
    partial['preview'] = partial.pop('pdf')
    partial.pop('drawings')
    partial['pdf_issue'] = 'UnrecognizedHeader'
    cache.publish(partial)
    reader.fetch = Mock(side_effect=AssertionError)
    monkeypatch.setattr(google_html, 'VERSION', 'changed')
    monkeypatch.setattr(folio, 'scan_map', Mock(side_effect=AssertionError))
    assert reprocess.rebuild(reader, key) == 'updated'
    record = cache.find(key)
    assert record['preview'] == partial['preview'] and 'pdf' not in record and 'drawings' not in record
    assert record['pdf_issue'] == 'UnrecognizedHeader'
    assert sources.sheets.call_count == 1
    reader.fetch.assert_not_called()


def test_shared_cache_has_only_one_worker(reader, monkeypatch):
    import fcntl
    reader.open('2001/0000000')
    cache = reader.cache
    with cache.index.with_suffix('.reprocess.lock').open('ab') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert not reprocess.run(reader, 'v', Event())
        assert reprocess.status(cache)['state'] == 'waiting'
    assert reprocess.run(reader, 'v', Event())
    assert reprocess.status(cache)['state'] == 'complete'
