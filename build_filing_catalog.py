"""Build a local catalog from the validated PatentsView and weekly study databases."""
import argparse
import csv
from datetime import date
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory


def build(history: Path, weekly: Path, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as stage:
        target = Path(stage) / 'catalog.db'
        db = sqlite3.connect(target, uri=True)
        try:
            load(db, history, weekly)
        finally:
            db.close()
        target.replace(output)


def load(db: sqlite3.Connection, history: Path, weekly: Path) -> None:
    db.executescript("""
        PRAGMA cache_size=-96000;
        PRAGMA temp_store=FILE;
        CREATE TABLE releases(source TEXT PRIMARY KEY, digest TEXT, records INTEGER, withdrawals INTEGER);
        CREATE TABLE filings(serial TEXT, edition TEXT, day TEXT, source TEXT,
                             PRIMARY KEY(serial,edition)) WITHOUT ROWID;
    """)
    for alias, path in [('pv', history), ('w', weekly/'weekly.db'), ('f', weekly/'week38-full.db')]:
        db.execute(f'ATTACH ? AS {alias}', (path.resolve().as_uri()+'?mode=ro',))
    with (weekly/'manifest.tsv').open() as stream:
        for row in csv.DictReader(stream, delimiter='\t'):
            db.execute('INSERT INTO releases VALUES (?,?,?,?)',
                       (row['archive'], row['sha256'], int(row['records']),
                        None if row['withdrawals']=='unknown' else int(row['withdrawals'])))
    db.executescript("""
        CREATE TEMP VIEW updates AS SELECT * FROM w.docs UNION ALL SELECT * FROM f.docs;
        CREATE TEMP VIEW batches AS SELECT name,sha,rows FROM w.weeks UNION ALL
                                    SELECT name,sha,rows FROM f.weeks;
    """)
    def count(sql: str) -> int:
        return db.execute(sql).fetchone()[0]
    if (count('SELECT count(*) FROM releases') != 105 or
        count('SELECT count(*) FROM batches') != 105 or
        count('SELECT count(*) FROM releases JOIN batches ON source=name AND digest=sha AND records=rows') != 105 or
        count('SELECT count(*) FROM w.checked JOIN releases ON name=source WHERE missing=0 AND extra=0') != 104 or
        count('SELECT count(*) FROM (SELECT source,count(*) n FROM updates GROUP BY source) JOIN releases USING(source) WHERE n=records') != 105 or
        count("SELECT count(*) FROM updates WHERE issue IS NOT ''") or
        count("SELECT count(*) FROM pv.mappings") != 17854498):
        raise ValueError('Incomplete or inconsistent research snapshot')
    dates = {date.fromisoformat(d) for d, in db.execute('SELECT DISTINCT day FROM updates')}
    if len(dates)!=105 or any(d.year!=2026 or d.weekday() not in (1,3) for d in dates):
        raise ValueError('Unexpected publication schedule')
    db.executescript("""
        INSERT INTO releases VALUES ('PatentsView-2025',NULL,17854498,NULL);
        INSERT INTO filings SELECT serial,edition,day,'PatentsView-2025' FROM pv.mappings
          WHERE withdrawn='0' AND length(serial)=8 AND serial NOT GLOB '*[^0-9]*'
          AND serial!='00000000' AND (
            (length(edition)=15 AND substr(edition,-2) IN ('A1','A9')) OR
            (length(edition) BETWEEN 5 AND 12 AND substr(edition,-2) IN ('B1','B2')) OR
            (length(edition) BETWEEN 4 AND 11 AND substr(edition,-1)='A'));
        INSERT INTO filings SELECT serial,edition,substr(day,1,4)||'-'||substr(day,5,2)||'-'||substr(day,7),source
          FROM updates WHERE substr(edition,-2) IN ('A1','A9','B1','B2') AND serial!='00000000'
          AND length(serial)=8 AND serial NOT GLOB '*[^0-9]*';
        CREATE UNIQUE INDEX identity_check ON filings(edition);
        PRAGMA user_version=1;
    """)
    if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
        raise ValueError('Catalog verification failed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('history', type=Path)
    parser.add_argument('weekly', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    build(args.history, args.weekly, args.output)
