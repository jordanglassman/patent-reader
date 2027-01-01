"""Apply local USPTO bibliographic weekly ZIPs to a new public catalog version."""
import argparse
from collections import Counter
from contextlib import closing
from datetime import date, timedelta
import hashlib
import os
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from typing import BinaryIO, Iterator
from zipfile import ZipFile

from lxml import etree, html


def release(name: str) -> tuple[str, date, int]:
    if name == 'ipg260922.zip':
        return 'g', date(2026, 9, 22), -1
    match = re.fullmatch(r'ip([ag])b([0-9]{8})_wk([0-9]{2})(?:_r([1-9][0-9]*))?\.zip', name)
    if not match:
        raise ValueError(f'Unexpected release name {name}')
    stream, stamp, week, revision = match.groups()
    day = date.fromisoformat(stamp)
    if day.weekday() != (1 if stream == 'g' else 3) or int(week) != (day.timetuple().tm_yday-1)//7+1:
        raise ValueError(f'Unexpected publication schedule {name}')
    return stream, day, int(revision or 0)


def records(stream: BinaryIO) -> Iterator[bytes]:
    pending = b''
    while chunk := stream.read(1024 * 1024):
        parts = (pending + chunk).split(b'<?xml ')
        for part in parts[:-1]:
            if part.strip():
                yield b'<?xml ' + part
        pending = parts[-1]
        if len(pending) > 16 * 1024 * 1024:
            raise ValueError('Oversized bibliographic record')
    if pending.strip():
        yield b'<?xml ' + pending


def read_week(z: ZipFile, stream: str, day: date) -> tuple[list[tuple[str, str]], int]:
    stamp = day.strftime('%Y%m%d')
    stem = f'ip{stream}b{stamp}'
    if (sorted(z.namelist()) != [stem+'.xml', stem+'lst.txt', stem+'rpt.html']
            or sum(member.file_size for member in z.infolist()) > 512 * 1024**2):
        raise ValueError('Unexpected archive contents')
    report = html.fromstring(z.read(stem+'rpt.html'), parser=html.HTMLParser(no_network=True))
    total, = [row for row in report.xpath('//table[1]/tr') if 'Total' in row.text_content()]
    count, withdrawn = (int(cell.text_content().strip().replace(',', '')) for cell in total[2:4])
    excluded = []
    for table in report.xpath('//table'):
        lines = [row.text_content().strip() for row in table.xpath('./tr|./tbody/tr')]
        if lines and 'withdrawn' in lines[0].lower():
            for line in lines[1:]:
                if stream == 'g' and line != stamp and re.fullmatch('[A-Z]*[0-9]+', line):
                    excluded.append(line)
                elif stream == 'a' and re.fullmatch('[0-9]{11}[A-Z][0-9]', line):
                    excluded.append(line[:-2])
    ids = z.read(stem+'lst.txt').decode('utf-8-sig').split()
    if ids and ids[-1] == stamp:
        ids.pop()
    rows = []
    numbers = []
    parser = etree.XMLParser(no_network=True, load_dtd=False, resolve_entities=False)
    tag = 'us-patent-grant' if stream == 'g' else 'us-patent-application'
    with z.open(stem+'.xml') as xml:
        for raw in records(xml):
            root = etree.fromstring(raw, parser)
            if root.tag != tag or root.get('status') != 'PRODUCTION' or root.get('date-publ') != stamp:
                raise ValueError('Unexpected document type, status or date')
            bib = root[0]
            pub = bib.find('publication-reference/document-id')
            app = bib.find('application-reference/document-id')
            if pub is None or app is None:
                raise ValueError('Missing publication or application')
            serial = app.findtext('doc-number') or ''
            number = pub.findtext('doc-number') or ''
            kind = pub.findtext('kind') or ''
            series = bib.findtext('us-application-series-code')
            if (app.findtext('country') != 'US' or pub.findtext('country') != 'US'
                    or pub.findtext('date') != stamp or not re.fullmatch('[0-9]{8}', serial)
                    or (series and series != serial[:2]) or not re.fullmatch('[A-Z]*[0-9]+', number)
                    or not re.fullmatch('[A-Z][0-9]', kind)
                    or (kind in ('A1', 'A9') and (stream != 'a' or not re.fullmatch('[0-9]{11}', number)))
                    or (kind in ('B1', 'B2') and (stream != 'g' or not re.fullmatch('[0-9]{1,8}', number)))):
                raise ValueError('Invalid filing identity')
            numbers.append(number)
            rows.append((serial, 'US'+number+kind))
    listed = numbers + excluded if stream == 'g' else numbers
    if (not rows or len(rows) != count or len(excluded) != withdrawn
            or len(set(numbers + excluded)) != count + withdrawn or Counter(ids) != Counter(listed)):
        raise ValueError('Report, withdrawals, list and XML disagree')
    return rows, withdrawn


def apply_week(db: sqlite3.Connection, path: Path) -> None:
    stream, day, revision = release(path.name)
    releases = {release(name)[:2]: (name, digest) for name, digest in db.execute(
        "SELECT source,digest FROM releases WHERE source!='PatentsView-2025'")}
    prior = releases.get((stream, day))
    with path.open('rb') as raw:
        digest = hashlib.file_digest(raw, 'sha256').hexdigest()
        if prior == (path.name, digest):
            return
        if prior:
            if revision <= release(prior[0])[2]:
                raise ValueError('Conflicting or stale release')
        elif day != max(d for s, d in releases if s == stream) + timedelta(days=7):
            raise ValueError('Missing or out-of-order week')
        raw.seek(0)
        with ZipFile(raw) as archive:
            rows, withdrawals = read_week(archive, stream, day)
    if prior:
        db.execute('DELETE FROM filings WHERE source=?', (prior[0],))
        db.execute('DELETE FROM releases WHERE source=?', (prior[0],))
    db.execute('INSERT INTO releases VALUES (?,?,?,?)', (path.name, digest, len(rows), withdrawals))
    db.executemany('INSERT INTO filings VALUES (?,?,?,?)', (
        (serial, edition, day.isoformat(), path.name) for serial, edition in rows
        if serial != '00000000' and edition.endswith(('A1', 'A9', 'B1', 'B2'))))


def update(current: Path, output: Path, archives: list[Path]) -> None:
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    if not archives:
        raise ValueError('No updates supplied')
    with TemporaryDirectory(dir=output.parent) as stage:
        target = Path(stage)/'catalog.db'
        shutil.copyfile(current, target)
        with closing(sqlite3.connect(target)) as db, db:
            if db.execute('PRAGMA user_version').fetchone() != (1,):
                raise ValueError('Unknown catalog schema')
            for path in sorted(archives, key=lambda p: release(p.name)):
                apply_week(db, path)
            if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise ValueError('Catalog verification failed')
        os.link(target, output)  # Publish only a complete version, never overwrite another build.


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('current', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('archives', type=Path, nargs='+')
    args = parser.parse_args()
    update(args.current, args.output, args.archives)
