"""Synthetic heading tests and a private, opt-in check of three visually reviewed pages."""
import json
import os
from pathlib import Path

import pytest

from patent_reader import grant_notices as notices

CERT = 'UNITED STATES PATENT AND TRADEMARK OFFICE\nCERTIFICATE OF CORRECTION\nPATENT NO. : 8,765,432 B2'
DISCLAIMER = 'Disclaimer\n8,765,432 B2 - Example\nDisclaimer filed'


@pytest.mark.parametrize('text,kind', [(CERT,'correction'),(DISCLAIMER,'disclaimer')])
def test_synthetic_headers(text, kind):
    assert notices.heading(text,'US8765432B2') == kind
    for invalid in ('US8765433B2','US8765432B1','US8765432A1','EP8765432B2'):
        assert notices.heading(text,invalid) is None
    assert notices.heading('Ordinary discussion of\n'+text,'US8765432B2') is None
    assert notices.heading(text.replace('8,765,432','8,765,43?'),'US8765432B2') is None


def test_incomplete_headings():
    for text in (CERT.split('\n',1)[1], DISCLAIMER.split('Disclaimer filed')[0],
                 'Disclaimer', 'CERTIFICATE OF CORRECTION', ''):
        assert notices.heading(text,'US8765432B2') is None


def test_trailing_only_and_failure_isolation(monkeypatch):
    seen = []
    def probe(path, page):
        seen.append(page)
        if page == 11:
            raise OSError
        return CERT if page == 12 else DISCLAIMER
    monkeypatch.setattr(notices,'read_heading',probe)
    hits = notices.detect(Path('synthetic'), 'US8765432B2', '0'*64, 10, [1,9,11,12,13])
    assert seen == [11,12,13]
    assert hits == [dict(page=12,kind='correction',evidence='header'),
                    dict(page=13,kind='disclaimer',evidence='header')]


def test_reviewed_exception_is_exact(monkeypatch):
    monkeypatch.setattr(notices,'read_heading',lambda *args:'')
    edition,sha,page = next(iter(notices.REVIEWED))
    for e,key,p in [(edition,'0'*64,page),('US5509854A',sha,page),(edition,sha,page+1)]:
        assert not notices.detect(Path('synthetic'), e,key,8,[p])


@pytest.mark.skipif(not os.getenv('PHASE_B_RUN'),reason='Requires saved US validation run')
def test_reviewed_notice_pages():
    root = Path(os.environ['PHASE_B_RUN'])
    results = json.loads((root/'summary.json').read_text())['results']
    ui = json.loads((root/'browser.json').read_text())['results']
    expected = {
        'US5509853A': [(9, 'correction')],
        'US7417077B2': [(14, 'correction')],
        'US9501456B2': [(10, 'disclaimer')],
    }
    found = {}
    for e, row in results.items():
        if row.get('map_sha256'):
            data = json.loads((root/'render'/e/'map.json').read_text())
            if data.get('notices'):
                found[e] = [(n['page'], n['kind']) for n in data['notices']]
                assert all(p in data['unknownPages'] for p,_ in found[e])
    assert len(results)==len(ui)==66
    assert found == expected
    assert {r['edition']:[(n['page'],n['kind']) for n in r['notices']]
            for r in ui if r.get('notices')} == expected
