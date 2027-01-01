"""Synthetic future archives, deliberately separate from public source fixtures."""
import sqlite3
from zipfile import ZipFile

import pytest

from update_filing_catalog import update


@pytest.fixture
def current(tmp_path):
    path = tmp_path/'current.db'
    with sqlite3.connect(path) as db:
        db.executescript("""
            PRAGMA user_version=1;
            CREATE TABLE releases(source PRIMARY KEY,digest,records,withdrawals);
            INSERT INTO releases VALUES ('ipgb20261229_wk52.zip','prior',1,0);
            CREATE TABLE filings(serial,edition UNIQUE,day,source);
            INSERT INTO filings VALUES ('09123456','US12345678B2','2026-12-29','ipgb20261229_wk52.zip');
        """)
    return path


def batch(folder, stamp='20270105', week='01', revision='', number='12345679',
          serial='09123457', withdrawn='12345680'):
    stem = 'ipgb'+stamp
    path = folder/f'{stem}_wk{week}{revision}.zip'
    with ZipFile(path, 'w') as z:
        z.writestr(stem+'rpt.html', f"""<table><tr><td>Total</td><td></td><td>1</td><td>1</td></tr>
            </table><table><tr><td>Withdrawn</td></tr><tr><td>{withdrawn}</td></tr></table>""")
        z.writestr(stem+'lst.txt', f'{number} {withdrawn} {stamp}')
        z.writestr(stem+'.xml', f"""<?xml version="1.0"?>
            <us-patent-grant status="PRODUCTION" date-publ="{stamp}"><bib>
            <publication-reference><document-id><country>US</country><date>{stamp}</date>
            <doc-number>{number}</doc-number><kind>B2</kind></document-id></publication-reference>
            <application-reference><document-id><country>US</country><doc-number>{serial}</doc-number>
            </document-id></application-reference></bib></us-patent-grant>""")
    return path


def test_refresh_revision_and_replay(tmp_path, current):
    first = batch(tmp_path)
    next_db = tmp_path/'next.db'
    corrected = batch(tmp_path, revision='_r1', serial='09123458')
    update(current, next_db, [corrected, first, first])
    with sqlite3.connect(next_db) as db:
        assert db.execute('select serial from filings order by serial').fetchall() == [('09123456',), ('09123458',)]
        assert db.execute('select source from releases where withdrawals=1').fetchall() == [(corrected.name,)]
    with pytest.raises(ValueError):
        update(next_db, tmp_path/'stale.db', [first])
    with pytest.raises(FileExistsError):
        update(next_db, current, [first])


@pytest.mark.parametrize('changes', [
    dict(stamp='20270112', week='02'), dict(number='12345678'),
    dict(withdrawn='12345679'), dict(serial='bad'),
])
def test_reject_invalid_release(tmp_path, current, changes):
    prior = current.read_bytes()
    output = tmp_path/'bad.db'
    with pytest.raises((ValueError, sqlite3.IntegrityError)):
        update(current, output, [batch(tmp_path, **changes)])
    assert current.read_bytes() == prior
    assert not output.exists()
