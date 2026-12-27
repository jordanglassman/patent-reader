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


def test_numbered_notice_must_cover_consecutive_unknown_pages(monkeypatch):
    pages = {11: (1, 3), 12: (2, 3), 13: (3, 3)}
    monkeypatch.setattr(notices, 'read_heading', lambda *args: CERT + ' Page 1 of 3')
    monkeypatch.setattr(notices, 'scanned_position', lambda pdf, page, edition: pages[page])

    def scan(unknown):
        return notices.detect(Path('synthetic'), 'US8765432B2', '0'*64, 10, unknown)

    assert scan([11, 12, 13]) == [dict(page=11, endPage=13, kind='correction', evidence='header')]
    assert not scan([11, 13])
    assert not scan([11, 12])
    assert not scan([12, 13])
    pages[12] = (2, 4)
    assert not scan([11, 12, 13])


@pytest.mark.skipif(not os.getenv('CHEMICAL_HOLDOUT'), reason='Requires saved seven-page certificate')
def test_numbered_notice_replay():
    edition = 'US12084453B2'
    pdf = Path(os.environ['CHEMICAL_HOLDOUT']) / (edition+'.pdf')
    assert notices.detect(pdf, edition, '', 113, list(range(114, 121))) == [
        dict(page=114, endPage=120, kind='correction', evidence='header')]


@pytest.mark.parametrize('small,native,expected', [
    ('Page 1 of', 'Page 1 of 1', (1, 1)),
    ('Page 1 of', 'Page 1 of 2', None),
    ('Page 1 of', 'Page 1 of |', None),
    ('Page 1 of', '', None),
    ('Page 2 of', None, None),
    ('Page 1 of 2', None, None),
    ('Page 1 of 1', None, (1, 1)),
])
def test_synthetic_truncated_counter(monkeypatch, small, native, expected):
    from io import BytesIO
    from PIL import Image
    image = Image.new('1', (2560, 3300), 1)
    for point in [(1250, 195), (1250, 270), (2200, 400)]:
        image.putpixel(point, 0)
    reads = [(2560, CERT+' Page | of |'), (250, small)]
    if native is not None:
        reads.append((340, native))

    def recognize(*args, **kwargs):
        width, text = reads.pop(0)
        with Image.open(BytesIO(kwargs['input'])) as band:
            assert band.width == width
        return text.encode()

    monkeypatch.setattr(notices.subprocess, 'check_output', recognize)
    header = notices.certificate_header(image)
    assert not reads
    assert notices.certificate_position(header, 'US8765432B2') == expected
    assert notices.certificate_position(header, 'US8765433B2') is None


@pytest.mark.skipif(not os.getenv('CHEMISTRY_COMPAT'), reason='Requires saved correction page')
def test_saved_single_sheet_counter():
    from hashlib import sha256
    from io import BytesIO
    import subprocess
    from PIL import Image
    pdf = Path(os.environ['CHEMISTRY_COMPAT'])/'US11447479B2.pdf'
    assert sha256(pdf.read_bytes()).hexdigest() == '538b25e50cae8d513b19f150fd7d902da8127023f2dede616cf083b09affad81'
    scan = subprocess.check_output(['pdftoppm', '-mono', '-singlefile', '-scale-to', '3300',
                                    '-f', '80', '-l', '80', str(pdf)])
    with Image.open(BytesIO(scan)) as image:
        assert notices.certificate_position(notices.certificate_header(image), 'US11447479B2') == (1, 1)


def test_synthetic_post_grant_pair(monkeypatch):
    cover = ('(12) POST-GRANT REVIEW CERTIFICATE (30th)\nUnited States Patent (10) Number: US 8,765,432 J1'
             '\nExample (45) Certificate Issued: Jun. 26, 2025')
    next_page = ('POST-GRANT REVIEW CERTIFICATE\nU.S. Patent 8,765,432 J1'
                 '\nTrial No. PGR2021-00006\nCertificate Issued Jun. 26, 2025')
    pages = {10: cover, 11: next_page}
    monkeypatch.setattr(notices, 'read_heading', lambda pdf, page: pages[page])
    def scan(unknown):
        return notices.detect(Path('synthetic'), 'US8765432B2', '0'*64, 9, unknown)
    assert scan([10, 11]) == [dict(page=10, endPage=11, kind='post_grant_review', evidence='header')]
    assert not scan([10]) and not scan([11])
    for old, new in [('J1', 'J2'), ('432', '431'), ('2025', '2024'), ('PGR', 'IPR'),
                     ('POST-GRANT', 'OTHER')]:
        pages[11] = next_page.replace(old, new)
        assert not scan([10, 11])
    assert not notices.review_pair(cover, next_page, 'US8765433B2')


@pytest.mark.parametrize('counter,accepted', [('Page 1 of 1', True), ('Page 1 of 2', False),
                                              ('Page 1 of', False), ('', False)])
def test_synthetic_missing_patent_row(monkeypatch, counter, accepted):
    from io import BytesIO
    from PIL import Image
    scan = BytesIO()
    Image.new('1', (2550, 584), 1).save(scan, 'PPM')
    def missing(image, *, raw_lines):
        raw_lines.extend(CERT.splitlines()[:2] + ['APPLICATION NO. : 12/345678'])
        return ''
    monkeypatch.setattr(notices, 'certificate_header', missing)
    monkeypatch.setattr(notices, 'read_heading', lambda *a: CERT + ' Page | of |')
    monkeypatch.setattr(notices.subprocess, 'check_output',
                        lambda args, **kw: scan.getvalue() if args[0] == 'pdftoppm' else counter.encode())
    assert notices.scanned_position(Path('synthetic'), 3, 'US8765432B2') == ((1, 1) if accepted else None)
    assert notices.scanned_position(Path('synthetic'), 3, 'US8765433B2') is None


@pytest.mark.skipif(not os.getenv('NOTICE_PANEL'), reason='Requires private expanded panel')
def test_expanded_notices():
    root = Path(os.environ['NOTICE_PANEL'])
    expected = {
        'US12550000B2': [36], 'US12709616B2': [162], 'US9540367B2': [13],
        'US12319701B2': [44], 'US9359358B2': [84, 85], 'US7335667B2': [52, 53],
        'US8450340B2': [122, 123], 'US11685731B2': [47, 48], 'US10561659B2': [21, 22, 23, 24],
        'US11905292B2': [82], 'US12364699B2': [46], 'US12263167B2': [67], 'US11447479B2': [80],
    }
    found = {}
    assert len(json.loads((root/'queue.json').read_text())) == 165
    for path in (root/'render').glob('*/map.json'):
        mapping = json.loads(path.read_bytes())
        edition = path.parent.name
        for item in mapping.get('notices', []):
            for page in range(item['page'], item.get('endPage', item['page'])+1):
                assert page in mapping['unknownPages']
                kind = 'correction'
                if edition == 'US10561659B2':
                    kind = {21:'disclaimer', 23:'post_grant_review', 24:'post_grant_review'}.get(page, kind)
                assert item['kind'] == kind
                found.setdefault(edition, []).append(page)
    assert found == expected


def test_synthetic_inset_counter(monkeypatch):
    from io import BytesIO
    from PIL import Image
    scan = BytesIO()
    Image.new('1', (2560, 584), 1).save(scan, 'PPM')
    def header(image, *, raw_lines):
        text = CERT + ' Page | of |'
        raw_lines.extend(text.splitlines())
        return text
    monkeypatch.setattr(notices, 'certificate_header', header)
    for counter, expected in [(b'Page 1 of 1', (1, 1)), (b'Page 1 of 2', None)]:
        monkeypatch.setattr(notices.subprocess, 'check_output',
                            lambda args, **kw: scan.getvalue() if args[0] == 'pdftoppm' else counter)
        assert notices.scanned_position(Path('synthetic'), 3, 'US8765432B2') == expected
