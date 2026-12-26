"""Offline certificate barriers and saved claim-image regression checks."""
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess

import pytest
from PIL import Image

from patent_reader import chemical_locations as loc, chemistry
from patent_reader.cache import Cache, digest
from patent_reader.service import Reader
from test_api import LocalClient

CERT = b'UNITED STATES PATENT AND TRADEMARK OFFICE\nCERTIFICATE OF CORRECTION\nPATENT NO. : 9,123,456 B2'


FIRST = CERT + b' Page 1 of 3'
SECOND = b'CERTIFICATE OF CORRECTION (continued) Page 2 of 3\nU.S. Pat. No. 9,123,456 B2'
LAST = SECOND.replace(b'2 of 3', b'3 of 3')


@pytest.mark.parametrize('tail,edition,expected', [
    ([CERT], 'US9123456B2', 3),
    ([CERT, CERT], 'US9123456B2', 3),
    ([CERT], 'US9123457B2', None),
    ([CERT], 'US9123456B1', None),
    ([CERT], 'US20260000001A1', None),
    ([b'unreadable', CERT], 'US9123456B2', None),
    ([b'Disclaimer\n9,123,456 B2\nDisclaimer filed'], 'US9123456B2', None),
    ([FIRST, SECOND, LAST], 'US9123456B2', 3),
    ([FIRST, SECOND], 'US9123456B2', None),
    ([SECOND, LAST], 'US9123456B2', None),
    ([FIRST, LAST], 'US9123456B2', None),
    ([FIRST, SECOND, SECOND, LAST], 'US9123456B2', None),
    ([FIRST, LAST, SECOND], 'US9123456B2', None),
    ([FIRST, SECOND.replace(b'of 3', b'of 4'), LAST], 'US9123456B2', None),
    ([FIRST, SECOND.replace(b'B2', b'B1'), LAST], 'US9123456B2', None),
    ([FIRST, SECOND.replace(b'456', b'457'), LAST], 'US9123456B2', None),
    ([FIRST, SECOND.replace(b'2 of', b'| of'), LAST], 'US9123456B2', None),
    ([FIRST, SECOND, LAST.replace(b'3 of 3', b'13 of 13')], 'US9123456B2', None),
    ([CERT, SECOND, LAST], 'US9123456B2', None),
    ([FIRST, CERT, LAST], 'US9123456B2', None),
    ([CERT]*5, 'US9123456B2', None),
])
def test_synthetic_trailing_pages(monkeypatch, tail, edition, expected):
    def render(width):
        image = Image.new('1', (width, 3300), 1)
        image.putpixel((1250, 210), 0)
        image.putpixel((1250, 280), 0)
        buf = BytesIO()
        image.save(buf, 'PPM')
        return buf.getvalue()

    pages = [render(2560), render(2550)]
    def run(args, **kwargs):
        if args[0] == 'pdfinfo':
            return subprocess.CompletedProcess(args, 0, f'Pages: {2+len(tail)}'.encode())
        page = int(args[args.index('-f')+1])
        return subprocess.CompletedProcess(args, 0, pages[int(page > 2)])

    headers = list(tail)
    monkeypatch.setattr(loc.subprocess, 'run', run)
    monkeypatch.setattr(loc.subprocess, 'check_output', lambda *a, **kw: headers.pop())
    monkeypatch.setattr(loc, 'terminal', lambda mask: True)
    monkeypatch.setattr(loc, 'locate', lambda targets, printed: {'test': ((2, 0, 0, 1, 1),)})
    targets = [loc.Target('test', 300, 250, 50)]
    hits, first = loc.scan(b'synthetic', targets, 'B' in edition, edition)
    assert first == expected
    assert bool(hits) == bool(expected)
    if expected:
        headers[:] = [b'unknown', *tail]
        monkeypatch.setattr(loc, 'terminal', lambda mask: False)
        assert loc.scan(b'synthetic', targets, True, edition) == ({}, None)


# Visually checked physical pages in the two grants, independent of the detector.
ADDITIONS = {
    'US10851116B2': (61, {}),
    'US11352357B2': (172, {}),
    'US12084453B2': (114, {}),
    'US11905292B2': (82, {**dict.fromkeys(range(214, 216), 78),
                          **dict.fromkeys(range(216, 224), 79),
                          **dict.fromkeys(range(224, 233), 80),
                          **dict.fromkeys(range(233, 238), 81)}),
    'US12364699B2': (46, {14: 44, 15: 45, 16: 45, 17: 45}),
}


# First pages of confirmed breaks and the earlier matches they unlock.
SPLIT_REPLAY = {
    'US12780867B2': {158: 117},
    'US20220213105A1': {206: 63, 207: 63, 208: 64, 209: 64, 210: 64, 211: 64},
    'US20230024521A1': {70: 35},
}
CONTINUATIONS = {('US12780867B2', 'EMI-C00158'): '118',
                 ('US20220213105A1', 'EMI-C00211'): '65', ('US20230024521A1', 'EMI-C00070'): '35'}


# Regression snapshot of suggestions only. Physical page, first and last image number.
EARLIER = {
    'US10844057B2': [(25, 59, 59), (26, 60, 64), (27, 67, 70)],
    'US10851116B2': [(58, 128, 129)],
    'US11352357B2': [(169, 750, 755), (170, 756, 760), (171, 761, 761)],
    'US12084453B2': [(111, 214, 215)],
    'US11713315B2': [(29, 47, 49), (30, 50, 50)],
    'US11905292B2': [(75, 185, 186), (75, 188, 191), (76, 192, 199), (77, 200, 207), (78, 208, 213)],
    'US12071439B2': [(53, 120, 125), (54, 126, 128), (54, 131, 132)],
    'US12428426B2': [(67, 157, 158), (67, 160, 161), (68, 162, 169), (69, 170, 176), (70, 177, 181)],
    'US20150158864A1': [(146, 359, 359), (147, 360, 360), (148, 361, 361), (149, 362, 362),
                        (150, 363, 363), (151, 364, 365), (152, 366, 366), (153, 367, 367)],
    'US20150329542A1': [(170, 193, 193), (171, 194, 194), (172, 195, 195), (173, 196, 196),
                        (174, 197, 198), (175, 199, 200)],
    'US20170360794A1': [(62, 121, 122)],
    'US20230024521A1': [(34, 68, 69)],
    'US20260227696A1': [(109, 164, 165), (110, 166, 166)],
    'US20260339207A1': [(85, 139, 142)],
    'US20260347361A1': [(97, 206, 207)],
}


# Physical pages checked against the isolated diagrams in claims 14/15 and 1/18/27.
WIDE = {
    'US20230181743A1': {235: 167, 236: 168},
    'US20260199255A1': {63: 52, 65: 53, 67: 54},
}


@pytest.mark.skipif(not os.getenv('CHEMICAL_HOLDOUT'), reason='Requires saved 24-document holdout')
def test_saved_correction_replay(tmp_path, monkeypatch):
    root = Path(os.environ['CHEMICAL_HOLDOUT'])
    cache = Cache(tmp_path)
    monkeypatch.setattr(chemistry, 'download', lambda _: pytest.fail('network'))
    api = LocalClient(Reader(cache, offline=True))
    events = {(r[0], r[-1]) for r in map(str.split, (root/'events').read_text().splitlines())}
    editions = sorted(p.stem for p in root.glob('US*.ok'))
    assert len(editions) == 24 and set(ADDITIONS) <= set(editions)
    from functools import lru_cache
    from patent_reader import chemical_pdf
    monkeypatch.setattr(chemical_pdf, 'render_page', lru_cache(2)(chemical_pdf.render_page))
    previous = added = unlocked = 0
    for edition in editions:
        old = json.loads((root/(edition+'.json')).read_text())['hits']
        cert, extra = ADDITIONS.get(edition, (None, {}))
        expected = {k: v[0][0] for k, v in old.items()}
        expected.update({f'EMI-C{i:05d}': page for i, page in extra.items()})
        expected.update({f'EMI-C{i:05d}': page for i, page in SPLIT_REPLAY.get(edition, {}).items()})
        earlier = {f'EMI-C{i:05d}': page for page, start, end in EARLIER.get(edition, [])
                   for i in range(start, end+1)}
        expected.update(earlier)
        wide = {f'EMI-C{i:05d}': page for i, page in WIDE.get(edition, {}).items()}
        expected.update(wide)
        if edition == 'US11459333B2':
            expected.update({'EMI-C00076': 31, 'EMI-C00077': 32})
        source = cache.put((root/(edition+'.html')).read_bytes())
        pdf = cache.put((root/(edition+'.pdf')).read_bytes())
        assert (edition, source) in events and (edition, pdf) in events
        revision = cache.publish(dict(edition=edition, number=edition[:-2],
            html=dict(sha256=source), pdf=dict(sha256=pdf),
            text=dict(version='google-html-4:' + source, sha256=cache.put(b'{}'))))
        base = f'/v1/documents/{edition}/{revision}/chemistry/'
        index = api.get(base+'index').json()
        assert index
        found = {}
        for asset in index.values():
            if not asset['locate']:
                continue
            token = asset['token']
            response = api.get(base+token+'/pdf')
            if response.status_code == 404:
                continue
            assert response.status_code == 200
            found[token] = int(response.headers['X-Chemistry-Candidate-Page'])
            assert response.headers.get('X-Chemistry-Correction-Page') == (str(cert) if cert else None)
            assert response.headers.get('X-Chemistry-Continuation-Page') == CONTINUATIONS.get((edition, token))
            with Image.open(BytesIO(response.content)) as image:
                image.verify()
            if token in old:
                assert digest(response.content) == digest((root/f'{edition}-{token}.png').read_bytes())
                previous += 1
            elif edition == 'US11459333B2':
                # Check all five structures and the printed separator in the actual PNGs.
                with Image.open(BytesIO(response.content)) as crop:
                    ink = crop.convert('L').point(lambda v: 255 if v < 190 else 0)
                    count = 3 if token == 'EMI-C00076' else 2
                    for i in range(count):
                        band = ink.crop((0, i*crop.height//count, crop.width, (i+1)*crop.height//count))
                        bounds = band.getbbox()
                        assert bounds and bounds[2]-bounds[0] > crop.width*.85
                    if count == 2:
                        assert ink.crop((crop.width*2//5, crop.height//2,
                                         crop.width*3//5, crop.height*54//100)).getbbox()
            elif edition == 'US12780867B2':
                # Confirm both the short opening fragment and the larger continuation.
                with Image.open(BytesIO(response.content)) as crop:
                    ink = crop.convert('L').point(lambda v: 255 if v < 190 else 0)
                    lead = ink.crop((0, 0, crop.width, crop.height // 10)).getbbox()
                    assert lead and 0 < lead[0] < lead[2] < crop.width // 3
                    assert ink.crop((0, crop.height // 3, crop.width, crop.height)).getbbox()
            elif token in wide:
                assert image.width > image.height * 2
            elif token in earlier:
                if edition != 'US12084453B2' and os.getenv('CHEMICAL_EARLIER_BASELINE'):
                    saved = Path(os.environ['CHEMICAL_EARLIER_BASELINE'])/f'{edition}-{token}.png'
                    assert digest(response.content) == digest(saved.read_bytes())
                assert found[token] == earlier[token]
            elif cert:
                if os.getenv('CHEMICAL_CORRECTION_BASELINE'):
                    saved = Path(os.environ['CHEMICAL_CORRECTION_BASELINE'])/f'{edition}-{token}.png'
                    assert digest(response.content) == digest(saved.read_bytes())
                added += 1
            else:
                if os.getenv('CHEMICAL_SPLIT_BASELINE'):
                    saved = Path(os.environ['CHEMICAL_SPLIT_BASELINE'])/f'{edition}-{token}.png'
                    assert digest(response.content) == digest(saved.read_bytes())
                unlocked += 1
        assert found == expected, edition
    assert (previous, added, unlocked) == (53, 28, 7)
