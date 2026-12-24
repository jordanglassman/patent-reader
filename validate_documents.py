"""Offline US reader replay. The source cache is only read when freezing a new run."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from uuid import uuid4
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from patent_reader import folio, sources
from patent_reader.cache import Cache, digest
from patent_reader.cache_stats import references
from patent_reader.service import Reader

ROOT = Path(__file__).resolve().parent


class Problem(Exception):
    """Stable diagnostic code. Never include source contents or URLs."""


def require(condition: object, code: str) -> None:
    if not condition:
        raise Problem(code)


def save(path: Path, data: dict) -> None:
    tmp = path.with_suffix('.part')
    tmp.write_text(json.dumps(data, sort_keys=True, indent=2) + '\n')
    tmp.replace(path)


def read_object(folder: Path, key: str) -> bytes:
    require(re.fullmatch('[a-f0-9]{64}', key), 'invalid_digest')
    path = folder / key
    require(path.is_file() and not path.is_symlink(), 'missing_object')
    data = path.read_bytes()
    require(digest(data) == key, 'corrupt_object')
    return data


def freeze(source: Path, run: Path, expected: int | None) -> None:
    require(not run.is_relative_to(source) and not source.is_relative_to(run), 'overlap')
    require(not (source/'objects').is_symlink(), 'source_symlink')
    require(not run.exists(), 'run_exists')
    with closing(sqlite3.connect((source/'index.sqlite3').as_uri()+'?mode=ro', uri=True)) as db:
        require(db.execute('pragma quick_check').fetchone() == ('ok',), 'damaged_index')
        rows = db.execute('''SELECT edition,revision,manifest FROM revisions WHERE rowid IN
            (SELECT max(rowid) FROM revisions GROUP BY edition) ORDER BY edition''').fetchall()
    require(rows and (expected is None or len(rows) == expected), 'unexpected_count')
    require(all(re.fullmatch(r'US[0-9]+(?:A1|A|B1|B2)', e) for e, _, _ in rows), 'unsupported_edition')
    run.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=run.parent) as scratch:
        stage = Path(scratch)
        objects = stage/'objects'
        objects.mkdir()
        frozen = {}
        for edition, rev, raw in rows:
            require(digest(raw) == rev, 'manifest_hash')
            doc = json.loads(raw)
            require(doc['edition'] == edition, 'manifest_identity')
            (objects/rev).write_bytes(raw)
            for key, _ in references(doc):
                data = read_object(source/'objects', key)
                (objects/key).write_bytes(data)
            frozen[edition] = rev
        save(stage/'queue.json', frozen)
        (stage/'results').mkdir()
        stage.rename(run)


def validate_sheets(doc: dict, count: int) -> None:
    sheets = doc['drawings']['sheets']
    pages = [s['page'] for s in sheets]
    require(pages == sorted(set(pages)) and all(1 <= p <= count for p in pages), 'sheet_order')
    require(not (pages and doc['drawings'].get('confirmed_absent')), 'absence_conflict')
    if not doc['drawings']['warning'] and any(s['printed'] for s in sheets):
        require(all(s['printed'] == [i, len(sheets)] for i,s in enumerate(sheets,1)), 'sheet_labels')


def validate_map(raw: bytes, record: dict, tree: dict, pages: int) -> dict:
    data = json.loads(raw)
    text = folio.body_text(tree)
    require(data['id'] == record['edition'] and data['pdfSha256'] == record['pdf']['sha256']
            and data['textSha256'] == digest(text.encode()), 'map_identity')
    length = len(text.encode('utf-16-le')) // 2
    cols = {}
    for h in data['headers']:
        require(1 <= h['page'] <= pages and h['right'] == h['left']+1, 'map_header')
        cols[h['page']] = (h['left'], h['right'])
    lines = {(l['col'],l['line']): l for l in data['lines']}
    end = 0
    for r in data['ranges']:
        l = lines.get((r['col'],r['line']))
        require(l and l['page'] == r['page'] and l['col'] in cols.get(l['page'], ()), 'map_row')
        require(end <= r['start'] < r['end'] <= length, 'map_span')
        end = r['end']
        for start, extent, limit in [('x','w','width'),('y','h','height')]:
            require(0 <= l[start] < l[start]+l[extent] <= data[limit], 'map_geometry')
    require(end, 'empty_map')
    return dict(ranges=len(data['ranges']), unknown_pages=len(data['unknownPages']))


def replay(run: Path, edition: str, rev: str, dest: Path, result: dict) -> None:
    objects = run/'objects'
    old = json.loads(read_object(objects, rev))
    require(old['edition'] == edition, 'edition')
    for key, _ in references(old):
        read_object(objects, key)

    def fetch(request: str, kind: str) -> sources.Download:
        require(request == edition and kind in ('html','pdf'), 'unexpected_fetch')
        item = old[kind]
        return sources.Download(data=read_object(objects, item['sha256']), url=item['url'], at=item['at'])

    cache = Cache(dest)
    reader = Reader(cache, fetch=fetch)
    result['stage'] = 'prepare'
    start = perf_counter()
    opened = reader.open(edition)
    result['prepare_ms'] = round((perf_counter()-start)*1000)
    result['artifacts'] = opened['status']
    require(not opened['errors'] and 'missing' not in opened['status'].values(), 'incomplete_replay')
    doc = cache.find(edition)
    require(doc and doc['edition'] == edition, 'wrong_edition')
    result['stage'] = 'compare'
    result['regenerated'] = doc['revision']
    changed = [k for k in ('html','pdf','text','drawings','metadata') if old.get(k) != doc.get(k)]
    result['changed'] = changed
    require(not changed and doc['revision'] == rev, 'revision_drift')
    require(reader.previous_intact(doc), 'regenerated_hash')
    tree = json.loads(cache.read(doc['text']['sha256']))
    require(tree['edition'] == edition and tree['source_sha256'] == doc['html']['sha256'], 'text_identity')
    require(tree['sections'], 'empty_text')
    result['stage'] = 'sheets'
    info = subprocess.check_output(['pdfinfo', str(cache.blobs/doc['pdf']['sha256'])], timeout=20)
    pages = int(re.search(rb'(?m)^Pages:\s+(\d+)', info)[1])
    validate_sheets(doc, pages)
    result.update(pages=pages, sheets=len(doc['drawings']['sheets']))
    issues = ['text.'+w for w in doc['text'].get('warnings', [])]
    for k,v in opened['status'].items():
        if v == 'review' and (k != 'text' or not issues):
            issues.append(k+'.review')
    result['issues'] = issues
    result['diagnostics'] = dict(Counter(d['code'] for d in tree.get('diagnostics', [])))
    result['processors'] = {k:doc[k]['version'] for k in ('text','drawings')}
    result['drawing_warning'] = doc['drawings']['warning']
    result['stage'] = 'warm'
    start = perf_counter()
    warm = reader.open(edition,'cached')
    result['warm_ms'] = round((perf_counter()-start)*1000, 2)
    require(opened == warm, 'warm_drift')
    if not edition.endswith('A1'):
        result['stage'] = 'citations'
        start = perf_counter()
        raw = folio.scan_map(cache, doc)
        require(raw == folio.scan_map(cache, doc), 'map_drift')
        result['map_ms'] = round((perf_counter()-start)*1000)
        if raw:
            result['citations'] = validate_map(raw, doc, tree, pages)
            result['map_sha256'] = digest(raw)
            (dest/'map.json').write_bytes(raw)
            if result['citations']['unknown_pages']:
                issues.append('citations.unknown_pages')
        else:
            issues.append('citations.no_scan_map')
    save(dest/'document.json', opened)
    result['document_sha256'] = digest((dest/'document.json').read_bytes())
    result.update(stage='done', status='review' if issues else 'passed')


def worker(run: Path, edition: str, rev: str, dest: Path) -> dict:
    def deny(event: str, args: tuple) -> None:
        if event in ('socket.connect','socket.getaddrinfo','socket.sendto'):
            raise Problem('network_denied')
    sys.addaudithook(deny)
    result = dict(edition=edition, revision=rev, stage='inputs', status='failed', issues=[])
    start = perf_counter()
    try:
        replay(run, edition, rev, dest, result)
    except Exception as exc:
        result['issues'].append(result['stage']+'.'+(str(exc) if isinstance(exc, Problem) else type(exc).__name__))
    result['elapsed_ms'] = round((perf_counter()-start)*1000)
    return result


def fingerprint() -> str:
    files = [Path(__file__), ROOT/'drawings.py', ROOT/'detect.py', ROOT/'probe.py',
             *sorted((ROOT/'patent_reader').glob('*.py'))]
    return digest((''.join(digest(p.read_bytes()) for p in files)+folio.processor()).encode())


def safe_queue(run: Path) -> dict[str,str]:
    queue = json.loads((run/'queue.json').read_text())
    require(queue and all(re.fullmatch(r'US[0-9]+(?:A1|A|B1|B2)', e) and
                          re.fullmatch('[a-f0-9]{64}', r) for e,r in queue.items()), 'invalid_queue')
    return queue


def intact(run: Path, row: dict) -> bool:
    if row['status'] == 'failed':
        return True
    try:
        raw = read_object(run/'objects', row['revision'])
        folder = run/'render'/row['edition']
        doc = json.loads(raw)
        if digest((folder/'document.json').read_bytes()) != row['document_sha256']:
            return False
        for key, _ in references(doc):
            for directory in (run,folder):
                read_object(directory/'objects',key)
        return not row.get('map_sha256') or digest((folder/'map.json').read_bytes()) == row['map_sha256']
    except (Problem, OSError, ValueError):
        return False


def execute(run: Path, jobs: int, limit: int | None, retry: set[str]) -> dict:
    queue = safe_queue(run)
    require(retry <= queue.keys(), 'unknown_retry')
    version = fingerprint()
    results = run/'results'
    pending = []
    done = {}
    for e,rev in queue.items():
        path = results/(e+'.json')
        row = json.loads(path.read_text()) if path.exists() else {}
        if (e not in retry and row.get('fingerprint') == version and row.get('revision') == rev
                and row.get('edition') == e and intact(run,row)):
            done[e] = row
        else:
            pending.append(e)

    def one(e: str) -> dict:
        rev = queue[e]
        with TemporaryDirectory(dir=run) as tmp:
            dest = Path(tmp)
            try:
                proc = subprocess.run([sys.executable,'-B',__file__,'--worker',str(run),e,rev,tmp],
                                      timeout=180, capture_output=True, check=True)
                row = json.loads(proc.stdout)
            except (subprocess.SubprocessError, ValueError) as exc:
                row = dict(edition=e, revision=rev, status='failed', stage='worker',
                           issues=['worker.'+type(exc).__name__])
            if row['status'] != 'failed':
                target = run/'render'/e
                target.parent.mkdir(exist_ok=True)
                if target.exists():
                    (run/'previous').mkdir(exist_ok=True)
                    target.rename(run/'previous'/(e+'-'+uuid4().hex))
                dest.rename(target)
            row['fingerprint'] = version
            save(results/(e+'.json'), row)
            return row

    if pending and (run/'summary.json').exists():
        (run/'summary.json').rename(run/('summary-'+uuid4().hex+'.json'))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for row in pool.map(one, pending[:limit]):
            done[row['edition']] = row
            print(len(done), '/', len(queue), row['edition'], row['status'], flush=True)
    groups = defaultdict(list)
    for e,row in done.items():
        for code in row['issues']:
            groups[code].append(e)
    summary = dict(fingerprint=version,total=len(queue), pending=sorted(queue.keys()-done.keys()),
                   processed=len(pending[:limit]), counts=dict(Counter(x['status'] for x in done.values())),
                   issues={k:sorted(v) for k,v in groups.items()}, results=done)
    save(run/'summary.json', summary)
    return summary


def main() -> int:
    os.umask(0o077)
    if sys.argv[1:2] == ['--worker']:
        _,_,root,e,rev,tmp = sys.argv
        print(json.dumps(worker(Path(root),e,rev,Path(tmp))))
        return 0
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=Path)
    parser.add_argument('--source',type=Path,help='Freeze a new run from this local cache')
    parser.add_argument('--expect',type=int)
    parser.add_argument('--jobs',type=int,choices=range(1,5),default=2)
    parser.add_argument('--limit',type=int)
    parser.add_argument('--retry',action='append',default=[],metavar='EDITION')
    args = parser.parse_args()
    run = args.run.resolve()
    if args.limit is not None and args.limit < 1:
        parser.error('--limit must be positive')
    if args.source:
        freeze(args.source.resolve(),run,args.expect)
    with (run/'queue.json').open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        result = execute(run,args.jobs,args.limit,set(args.retry))
    print(result['counts'], 'pending',len(result['pending']))
    return 1 if result['counts'].get('failed') else 2 if result['pending'] else 0


if __name__ == '__main__':
    sys.exit(main())
