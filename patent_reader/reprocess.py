"""Upgrade saved artifacts offline, one edition at a time, without recording opens."""
from contextlib import closing
from copy import deepcopy
import fcntl
import json
import logging
from pathlib import Path
import sqlite3
from threading import Event
import time

from . import figures, folio, google_html, paragraph_labels, representative, service, sources
from .resources import Busy, jobs
from .cache import Cache, RevisionChanged, digest, manifest_bytes
from .folio_fonts import digit_version

POLL_SECONDS = 3
log = logging.getLogger(__name__)


def signature() -> str:
    # Include edition-specific version rules and reviewed evidence, which can
    # change without a global text version bump.
    files = ('google_html.py', 'reviewed_labels.py', 'historical.py', 'no_drawings.py', 'sources.py', 'service.py')
    versions = [google_html.VERSION, paragraph_labels.VERSION, service.DRAWING_VERSION,
                service.unnumbered.VERSION,
                digit_version(paragraph_labels.HEADER_FONT), figures.VERSION, representative.VERSION]
    try:
        versions.append(folio.processor())
    except (ImportError, *service.FAILURES):
        versions.append('unavailable')
    return digest(json.dumps(versions).encode() + b''.join(Path(__file__).with_name(f).read_bytes()
                                                          for f in files))


def status(cache: Cache) -> dict:
    with closing(sqlite3.connect(cache.index)) as db:
        row = db.execute('SELECT report FROM reprocessing WHERE id=1').fetchone()
    return json.loads(row[0]) if row else dict(state='waiting')


def queue(cache: Cache) -> None:
    with closing(sqlite3.connect(cache.index)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT report FROM reprocessing WHERE id=1').fetchone()
        if not row or json.loads(row[0])['state'] not in ('queued', 'running'):
            db.execute('INSERT OR REPLACE INTO reprocessing VALUES (1,NULL,?)',
                       (json.dumps(dict(state='queued')),))


def _analysis(cache: Cache, old: dict, record: dict) -> None:
    if 'pdf' not in record:
        return
    if 'text' in record and record['edition'].endswith(('A', 'B1', 'B2')):
        folio.scan_map(cache, record)
    # Revisit previously requested figure tools. Avoid running label recognition
    # on every sheet of a document whose drawings were never viewed.
    sheets = record.get('drawings', {}).get('sheets', [])
    if not sheets:
        return
    with closing(sqlite3.connect(cache.index)) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'cover_matches' in tables and db.execute(
                'SELECT 1 FROM cover_matches WHERE key LIKE ?', ('%:' + old['revision'],)).fetchone():
            representative.representative(cache, record)
        if 'figure_maps' in tables:
            previous = {s['page']: s['sha256'] for s in old.get('drawings', {}).get('sheets', [])}
            for sheet in sheets:
                key = sheet['sha256']
                if db.execute('SELECT 1 FROM figure_maps WHERE key LIKE ?',
                              ('%:' + previous.get(sheet['page'], key),)).fetchone():
                    png = cache.read(key)
                    if png is None:
                        raise ValueError('Missing drawing')
                    figures.sheet_figures(cache, key, png)


def rebuild(reader: service.Reader, edition: str) -> str:
    """Use only the latest saved inputs. Never enter the retrieval pipeline."""
    # EP and WO have independent text, PDF and drawing versions.
    if edition.startswith(('EP', 'WO')):
        return 'skipped'
    cache = reader.cache
    with cache.guard():
        old = cache.find(edition)
        if not old or not ('html' in old or 'pdf' in old):
            return 'skipped'
        record = deepcopy(old)
        record.pop('revision')
        html = cache.read(old['html']['sha256']) if 'html' in old else None
        pdf = cache.read(old['pdf']['sha256']) if 'pdf' in old else None
        if ('html' in old and html is None) or ('pdf' in old and pdf is None):
            return 'skipped'
        if html is not None:
            _, metadata = sources.inspect_html(html, edition)
            previous_date = old.get('metadata', {}).get('publication_date')
            if pdf is not None and previous_date and metadata.get('publication_date') != previous_date:
                return 'review'
            record['metadata'] = metadata
        errors = {}
        reader._process(record, edition, html, pdf, 'cached', errors)
        if errors:
            return 'failed'
        states = reader.status(record)
        if any(state in ('ready', 'confirmed_absent') and states[k] not in ('ready', 'confirmed_absent')
               for k, state in reader.status(old).items()):
            return 'review'
        revision = digest(manifest_bytes(record))
        _analysis(cache, old, dict(record, revision=revision))
        if revision == old['revision']:
            return 'unchanged'
        cache.publish(record, expected=old['revision'])
        return 'updated'


def run(reader: service.Reader, version: str, stop: Event) -> bool:
    cache = reader.cache
    with cache.index.with_suffix('.reprocess.lock').open('ab') as lock, closing(sqlite3.connect(cache.index)) as db:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        row = db.execute('SELECT signature FROM reprocessing WHERE id=1').fetchone()
        if row == (version,):
            return True
        editions = cache.editions()
        report = dict(state='running', total=len(editions), checked=0, updated=0, unchanged=0,
                      skipped=0, review=0, failed=0)

        def save(completed: str | None = None) -> None:
            with db:
                db.execute('INSERT OR REPLACE INTO reprocessing VALUES (1,?,?)',
                           (completed, json.dumps(report)))

        save()
        for edition in editions:
            if stop.is_set():
                return False
            try:
                while not stop.is_set():
                    try:
                        with jobs.job('maintenance', background=True):
                            result = rebuild(reader, edition)
                        break
                    except Busy:
                        stop.wait(0.5)
                else:
                    return False
            except RevisionChanged:
                result = 'skipped'
            except Exception as exc:
                # One malformed snapshot must not prevent the remaining upgrades.
                log.warning('Offline reprocessing failed (%s)', type(exc).__name__)
                result = 'failed'
            report[result] += 1
            report['checked'] += 1
            save()
        report.update(state='complete', at=int(time.time()))
        save(version)
        return True


def worker(reader: service.Reader, stop: Event) -> None:
    version = signature()
    started = False
    while not stop.wait(POLL_SECONDS):
        try:
            # Only compare processor signatures at startup. A second service
            # sharing the cache may already have installed a newer release.
            if not started or status(reader.cache)['state'] in ('queued', 'running'):
                started = run(reader, version, stop)
        except (OSError, sqlite3.Error):
            log.warning('Could not run cache updates. Retrying.')
