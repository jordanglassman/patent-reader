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


@pytest.mark.parametrize('tail,edition,expected', [
    ([CERT], 'US9123456B2', 3),
    ([CERT, CERT], 'US9123456B2', 3),
    ([CERT], 'US9123457B2', None),
    ([CERT], 'US9123456B1', None),
    ([CERT], 'US20260000001A1', None),
    ([b'unreadable', CERT], 'US9123456B2', None),
    ([b'Disclaimer\n9,123,456 B2\nDisclaimer filed'], 'US9123456B2', None),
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
    'US11905292B2': (82, {**dict.fromkeys(range(214, 216), 78),
                          **dict.fromkeys(range(216, 224), 79),
                          **dict.fromkeys(range(224, 233), 80),
                          **dict.fromkeys(range(233, 238), 81)}),
    'US12364699B2': (46, {14: 44, 15: 45, 16: 45, 17: 45}),
}


# First page of the two confirmed breaks and five earlier matches unlocked by them.
SPLIT_REPLAY = {
    'US20220213105A1': {206: 63, 207: 63, 208: 64, 209: 64, 210: 64, 211: 64},
    'US20230024521A1': {70: 35},
}
CONTINUATIONS = {('US20220213105A1', 'EMI-C00211'): '65', ('US20230024521A1', 'EMI-C00070'): '35'}


@pytest.mark.skipif(not os.getenv('CHEMICAL_HOLDOUT'), reason='Requires saved 24-document holdout')
def test_saved_correction_replay(tmp_path, monkeypatch):
    root = Path(os.environ['CHEMICAL_HOLDOUT'])
    cache = Cache(tmp_path)
    monkeypatch.setattr(chemistry, 'download', lambda _: pytest.fail('network'))
    api = LocalClient(Reader(cache, offline=True))
    events = {(r[0], r[-1]) for r in map(str.split, (root/'events').read_text().splitlines())}
    editions = sorted(p.stem for p in root.glob('US*.ok'))
    assert len(editions) == 24 and set(ADDITIONS) <= set(editions)
    previous = added = unlocked = 0
    for edition in editions:
        old = json.loads((root/(edition+'.json')).read_text())['hits']
        cert, extra = ADDITIONS.get(edition, (None, {}))
        expected = {k: v[0][0] for k, v in old.items()}
        expected.update({f'EMI-C{i:05d}': page for i, page in extra.items()})
        expected.update({f'EMI-C{i:05d}': page for i, page in SPLIT_REPLAY.get(edition, {}).items()})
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
            elif cert:
                if os.getenv('CHEMICAL_CORRECTION_BASELINE'):
                    saved = Path(os.environ['CHEMICAL_CORRECTION_BASELINE'])/f'{edition}-{token}.png'
                    assert digest(response.content) == digest(saved.read_bytes())
                added += 1
            else:
                unlocked += 1
        assert found == expected, edition
    assert (previous, added, unlocked) == (53, 28, 7)
