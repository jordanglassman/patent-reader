"""Synthetic boundaries for the local public catalog."""
import asyncio
from pathlib import Path
import sqlite3
import httpx
import pytest

from patent_reader.api import create_app
from patent_reader.filings import choices
from build_filing_catalog import build


def test_filing_routes(tmp_path, monkeypatch):
    path = tmp_path / 'public.db'
    with sqlite3.connect(path) as db:
        db.executescript("""
            PRAGMA user_version=1;
            CREATE TABLE filings(serial,edition,day,source);
            INSERT INTO filings VALUES
                ('09123456','US12345678B2','2026-09-22','ipg260922.zip'),
                ('09123456','US20250000001A1','2025-01-02','PatentsView-2025'),
                ('09123456','US20250000002A9','2025-05-15','PatentsView-2025'),
                ('09123456','USD111111S1','2025-05-15','PatentsView-2025'),
                ('09123457','US12345679B1','2026-01-20','other');
        """)
    monkeypatch.setenv('PATENT_READER_FILING_INDEX', str(path))
    monkeypatch.setenv('PATENT_READER_CACHE', str(tmp_path/'cache'))
    monkeypatch.setenv('PATENT_READER_OFFLINE', '1')
    app = create_app()
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            body = {'serial': '09/123,456'}
            assert (await client.get('/v1/library')).json()['filingIndex']
            regular = await client.post('/v1/filings', json=body)
            assert 'no-store' in regular.headers['cache-control']
            assert [r['edition'] for r in regular.json()] == ['US20250000001A1','US20250000002A9','US12345678B2']
            assert regular.json()[-1]['withdrawalUnchecked']
            assert (await client.post('/v1/filings', json={'serial':'09123456'})).status_code == 422
            assert (await client.post('/v1/filings', json={'serial':'00/000,000'})).json() == []
            assert (await client.post('/v1/private/filings', json=body)).status_code == 410
            session = (await client.post('/v1/private')).json()
            headers = {'X-Reader-Session':session['token']}
            assert session['filingIndex']
            assert (await client.post('/v1/private/filings', json=body, headers=headers)).json() == regular.json()
            assert (await client.post('/v1/filings', json=body, headers=headers)).status_code == 400
            await client.post('/v1/private/end', headers=headers)
            assert (await client.post('/v1/private/filings', json=body, headers=headers)).status_code == 410
            path.rename(tmp_path/'unavailable')
            assert (await client.post('/v1/filings', json=body)).status_code == 503
            assert not path.exists()
    asyncio.run(check())


def test_missing_sources_preserve_previous_catalog(tmp_path: Path):
    output = tmp_path/'prior.db'
    output.write_bytes(b'prior')
    with pytest.raises(sqlite3.Error):
        build(tmp_path/'missing.db', tmp_path, output)
    assert output.read_bytes() == b'prior'
