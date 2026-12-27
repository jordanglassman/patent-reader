"""Synthetic boundaries plus an opt-in, network-free saved document replay."""
import io
import json
import os
from pathlib import Path

from PIL import Image
import pytest

from patent_reader import chemistry as chem
from patent_reader.cache import Cache
from patent_reader.private import MemoryCache
from patent_reader.service import Reader
from test_api import LocalClient

EDITION = 'US1234567B2'
TOKEN = 'EMI-C00001'
URL = 'https://patentimages.storage.googleapis.com/ab/01/f2/1234567890abcd/US1234567-20000101-C00001.png'


def synthetic(cache, url=URL):
    source = f'''<dd itemprop="publicationNumber">{EDITION}</dd>
        <section itemprop="claims"><chemistry><a href="{url}"><img id="{TOKEN}"
        src="{url}" wi="2.54mm" he="2.54mm"></a></chemistry></section>'''.encode()
    sha = cache.put(source)
    rev = cache.publish(dict(edition=EDITION, number='1234567', html=dict(sha256=sha),
                             text=dict(version='google-html-4:' + sha, sha256=cache.put(b'{}'))))
    return cache.find(EDITION, rev)


def png(width=30):
    data = io.BytesIO()
    image = Image.new('1', (width, 30))
    image.putpixel((1, 1), 255)
    image.save(data, 'PNG')
    return data.getvalue()


@pytest.mark.parametrize('bad', [URL+'?q=1', URL.replace('1234567-', '1234568-'),
                                  URL.replace('.com/', '.com.example/'), URL.replace('https:', 'http:')])
def test_synthetic_rejects_noncanonical_source(bad):
    cache = MemoryCache()
    assert not chem.Images().entries(cache, synthetic(cache, bad))


def test_synthetic_validation_and_private_cache(monkeypatch):
    cache = MemoryCache()
    record = synthetic(cache)
    images = chem.Images()
    asset = images.entries(cache, record)[TOKEN]
    for raw in [png(29), b'not an image', png()[:40]]:
        with pytest.raises(chem.Unavailable):
            chem.validate(asset, raw)
    monkeypatch.setattr(chem, 'download', lambda a: png())
    charges = []
    a = images.load(cache, record, TOKEN, False, lambda: charges.append(1))
    assert images.load(cache, record, TOKEN, False, pytest.fail) == a
    assert charges == [1]
    other = MemoryCache()
    with pytest.raises(chem.Unavailable):
        images.load(other, synthetic(other), TOKEN, True, pytest.fail)


def test_synthetic_api_offline_and_reopen(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    record = synthetic(cache)
    base = f"/v1/documents/{EDITION}/{record['revision']}/chemistry/"
    api = LocalClient(Reader(cache, offline=True))
    url = base + TOKEN
    monkeypatch.setattr(chem, 'download', lambda a: pytest.fail('network'))
    assert LocalClient(Reader(cache)).get(url + '/cached').status_code == 404
    assert api.post(url).status_code == 404
    assert api.post(base + 'EMI-C00009').status_code == 404
    assert URL not in api.get(base + 'index').text
    monkeypatch.setattr(chem, 'download', lambda a: png())
    response = LocalClient(Reader(cache)).post(url)
    assert response.status_code == 200
    assert response.headers['content-type'] == 'image/png'
    monkeypatch.setattr(chem, 'download', lambda a: pytest.fail('network'))
    cached = LocalClient(Reader(cache)).get(url + '/cached')
    assert cached.content == response.content
    assert 'no-store' in cached.headers['cache-control']
    assert api.get(url.replace(record['revision'], '0'*64) + '/cached').status_code == 404
    assert api.post(url).content == response.content
    assert api.post(url.replace(record['revision'], '0'*64)).status_code == 404


@pytest.mark.parametrize('status', [403, 429])
def test_synthetic_stops_on_denial(monkeypatch, status):
    cache = MemoryCache()
    record = synthetic(cache)
    images = chem.Images()
    calls = []
    def deny(asset):
        calls.append(asset)
        raise chem.Unavailable(status)
    monkeypatch.setattr(chem, 'download', deny)
    for _ in range(2):
        with pytest.raises(chem.Unavailable) as error:
            images.load(cache, record, TOKEN, False, lambda: None)
        assert error.value.status == status
    assert len(calls) == 1


@pytest.mark.skipif(not os.getenv('CHEMISTRY_IMAGES'), reason='Requires saved anonymous sample')
def test_saved_chemistry(tmp_path, monkeypatch):
    folder = Path(os.environ['CHEMISTRY_IMAGES'])
    sample = {r['name']: r for r in map(json.loads, (folder/'log.jsonl').read_text().splitlines())}
    charged = []
    def replay(asset):
        name = asset.url.split('/')[-1]
        row = sample[name]
        if row['status'] != 200:
            raise chem.Unavailable(row['status'])
        data = (folder/name).read_bytes()
        assert chem.digest(data) == row['sha']
        return data
    monkeypatch.setattr(chem, 'download', replay)
    cache = Cache(tmp_path)
    images = chem.Images()
    reopened = chem.Images()
    for edition, count in [('US11597701B2', 403), ('US20260382726A1', 150)]:
        root = Path(os.environ['PHASE_B_RUN'])/'render'/edition
        doc = json.loads((root/'document.json').read_bytes())
        for k in ('html', 'text'):
            sha = doc[k]['sha256']
            assert cache.put((root/'objects'/sha).read_bytes()) == sha
        tree = json.loads(cache.read(doc['text']['sha256']))
        paths = {x['location'] for x in tree['diagnostics']}
        entries = images.entries(cache, doc)
        assert len(entries) == count and all(x.path in paths for x in entries.values())
        for token, a in entries.items():
            if a.url.split('/')[-1] not in sample:
                continue
            images.next_start = 0  # No wall-clock delay in replay
            if edition.endswith('B2'):
                data = images.load(cache, doc, token, False, lambda: charged.append(token))
                assert reopened.load(cache, doc, token, True, pytest.fail) == data
            else:
                for t in (token, 'EMI-C00141'):
                    with pytest.raises(chem.Unavailable) as error:
                        images.load(cache, doc, t, False, lambda: charged.append(t))
                    assert error.value.status == 403
    assert len(charged) == 24


def test_synthetic_cleanup_removes_owned_images(tmp_path, monkeypatch):
    from patent_reader.cleanup import Cleanup, cleanup
    cache = Cache(tmp_path)
    record = synthetic(cache)
    monkeypatch.setattr(chem, 'download', lambda a: png())
    image = chem.Images().load(cache, record, TOKEN, False, lambda: None)
    key = chem.digest(image)
    assert cache.read(key) == image
    operation = Cleanup(action='editions', editions=[EDITION])
    operation.confirmation = cleanup(cache, operation, 'test')['confirmation']
    assert not cleanup(cache, operation, 'test')['failed']
    assert cache.read(key) is None


def test_synthetic_transport_does_not_follow_redirects_or_send_credentials(monkeypatch):
    cache = MemoryCache()
    record = synthetic(cache)
    asset = chem.Images().entries(cache, record)[TOKEN]
    events = []
    class Redirect:
        status = 302
        def __init__(self, host, timeout):
            assert host == 'patentimages.storage.googleapis.com' and timeout == 7
        def request(self, method, path, headers):
            events.append((method, path))
            assert set(headers) == {'Accept', 'User-Agent'}
        def getresponse(self):
            return self
        def close(self):
            pass
    monkeypatch.setattr(chem.http.client, 'HTTPSConnection', Redirect)
    with pytest.raises(chem.Unavailable):
        chem.download(asset)
    assert events == [('GET', URL.removeprefix('https://' + chem.HOST))]


def test_synthetic_pacing_across_tabs(monkeypatch):
    images = chem.Images()
    clock = [10.0]
    starts = []
    def advance(seconds):
        clock[0] += seconds
    def fetch(asset):
        starts.append(clock[0])
        return png()
    monkeypatch.setattr(chem.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(chem.time, 'sleep', advance)
    monkeypatch.setattr(chem, 'download', fetch)
    for cache in [MemoryCache(), MemoryCache()]:
        images.load(cache, synthetic(cache), TOKEN, False, lambda: None)
    assert starts == [10.0, 11.0]


@pytest.mark.skipif(not os.getenv('CHEMICAL_FRESH'), reason='Requires second saved chemistry sample')
def test_saved_fresh_chemistry_replay(tmp_path, monkeypatch):
    from functools import lru_cache
    from patent_reader import chemical_pdf

    root = Path(os.environ['CHEMICAL_FRESH'])
    records = sorted(root.glob('US*.ok'))
    assert len(records) == 24
    events = {(r[0], r[-1]) for r in map(str.split, (root/'events').read_text().splitlines())}
    cache = Cache(tmp_path)
    api = LocalClient(Reader(cache, offline=True))
    monkeypatch.setattr(chem, 'download', lambda _: pytest.fail('network'))
    monkeypatch.setattr(chemical_pdf, 'render_page', lru_cache(2)(chemical_pdf.render_page))
    # Visually inspected PDF candidates, not verified source images.
    extra = {251: 107, 252: 108, 259: 109, 260: 110, 266: 111, 267: 111,
             268: 111, 269: 111, 270: 111, 271: 111, 272: 112, 273: 112}
    # Physical page spans checked against the printed lists, including
    # same-page column changes. None means a single fragment.
    stacks = {
        'US11635686B2': (159, [(89, 90), (90, 90), (90, 91)]),
        'US20050090529A1': (292, [(179, 180), (180, 180), (180, 181), (181, 181),
                                  (181, 182), (182, 182), (182, 183), (183, 183),
                                  (184, 184), (184, None)]),
        'US20200048262A1': (574, [(195, 195), (195, None)]),
    }
    previous = added = 0
    for record in records:
        edition = record.stem
        old = json.loads(record.with_suffix('.json').read_text())['hits']
        expected = {k: v['page'] for k, v in old.items()}
        start, spans = stacks.get(edition, (0, []))
        groups = {f'EMI-C{i:05d}': span for i, span in enumerate(spans, start)}
        expected.update({token: span[0] for token, span in groups.items()})
        if edition == 'US20260265235A1':
            expected.update({f'EMI-C{i:05d}': 52 for i in range(180, 184)})
        if edition == 'US9000161B2':
            expected.update({f'EMI-C{i:05d}': page for i, page in extra.items()})
        source = cache.put(record.with_suffix('.html').read_bytes())
        pdf = cache.put(record.with_suffix('.pdf').read_bytes())
        assert (edition, source) in events and (edition, pdf) in events
        revision = cache.publish(dict(edition=edition, number=edition[:-2],
            html=dict(sha256=source), pdf=dict(sha256=pdf),
            text=dict(version='google-html-4:' + source, sha256=cache.put(b'{}'))))
        base = f'/v1/documents/{edition}/{revision}/chemistry/'
        index = api.get(base+'index').json()
        if edition in ('US9000161B2', 'US8309718B2'):
            assert len(index) == (272 if edition == 'US9000161B2' else 352)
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
            if edition == 'US20260265235A1':
                # Labels and diagrams stay together on physical page 52.
                import numpy as np
                with Image.open(io.BytesIO(response.content)) as crop:
                    rows = np.flatnonzero((np.asarray(crop.convert('L')) < 190).any(axis=1))
                    runs = np.split(rows, np.flatnonzero(np.diff(rows) > 6)+1)
                    assert len(runs) == (1 if token == 'EMI-C00181' else 2)
                    assert all(len(run) > 170 for run in runs)
                    if len(runs) == 2:
                        gap = runs[1][0]-runs[0][-1]
                        assert gap > 150 if token == 'EMI-C00180' else 6 < gap < 25
            if token in groups:
                end = groups[token][1]
                assert response.headers.get('X-Chemistry-Continuation-Page') == (str(end) if end else None)
                with Image.open(io.BytesIO(response.content)) as crop:
                    assert crop.height > crop.width
            if token in old:
                assert response.content == (root/f'{edition}-{token}.png').read_bytes()
                previous += 1
            else:
                with Image.open(io.BytesIO(response.content)) as image:
                    image.verify()
                added += 1
        assert found == expected, edition
    assert (previous, added) == (216, 31)


@pytest.mark.parametrize('kind', ['A', 'B1', 'B2'])
def test_synthetic_padded_grant(kind):
    edition = 'US1234567' + kind
    url = URL.replace('US1234567-', 'US01234567-')
    source = f'''<dd itemprop="publicationNumber">{edition}</dd>
        <section><chemistry><a href="{url}"><img id="{TOKEN}" src="{url}"
        wi="2.54mm" he="2.54mm"></a></chemistry></section>'''
    assert chem.catalog(source.encode(), edition, '')[TOKEN].url == url
    assert not chem.catalog(source.replace(url, URL, 1).encode(), edition, '')
    for bad in ['001234567', '01234568', '00123456']:
        assert not chem.catalog(source.replace('01234567-', bad+'-').encode(), edition, '')
    for bad in [url.replace('C00001', 'C00002'), url.replace('.com/', '.com.example/')]:
        assert not chem.catalog(source.replace(url, bad).encode(), edition, '')


@pytest.mark.parametrize('kind', ['A1', 'A9'])
def test_synthetic_application_requires_exact_edition(kind):
    edition = 'US20260123456' + kind
    url = URL.replace('US1234567-', edition+'-')
    source = f'''<dd itemprop="publicationNumber">{edition}</dd>
        <section><chemistry><a href="{url}"><img id="{TOKEN}" src="{url}"
        wi="2.54mm" he="2.54mm"></a></chemistry></section>'''
    assert chem.catalog(source.encode(), edition, '')[TOKEN].url == url
    for bad in [edition[:-2], 'US020260123456'+kind]:
        assert not chem.catalog(source.replace(edition+'-', bad+'-').encode(), edition, '')


def test_synthetic_padded_url_cached_verbatim(monkeypatch):
    url = URL.replace('US1234567-', 'US01234567-')
    cache = MemoryCache()
    record = synthetic(cache, url)
    images = chem.Images()
    calls = []
    monkeypatch.setattr(chem, 'download', lambda a: calls.append(a.url) or png())
    result = images.load(cache, record, TOKEN, False, lambda: None)
    assert images.load(cache, record, TOKEN, True, pytest.fail) == result
    assert calls == [url]


def test_synthetic_image_references_are_distinct_from_unsupported_markup():
    from patent_reader.google_html import normalize
    from test_api import synthetic as document

    stem = URL.split('/')[-1][:-4]
    symbol = URL.replace('C00001.png', 'P00001.png')
    fragment = f'''before<chemistry id="chem"><div class="patent-image"><a href="{URL}"><img
        id="{TOKEN}" img-content="chem" wi="2.54mm" he="2.54mm" src="{URL}"></a></div>
        <attachments><attachment attachment-type="cdx" file="{stem}.CDX" idref="chem"></attachment>
        <attachment attachment-type="mol" file="{stem}.MOL" idref="chem"></attachment>
        </attachments></chemistry>between<a href="{symbol}"><img id="CUSTOM-CHARACTER-00001"
        img-content="character" wi="2.54mm" he="2.54mm" src="{symbol}"></a>after'''

    def parse(markup):
        return normalize(document(EDITION, 'html').data.replace(b'>B<', b'>' + markup.encode() + b'<'), EDITION)

    doc = parse(fragment)
    assert ':image-references-1' in doc.revision
    assert [d.code for d in doc.diagnostics] == ['chemical_image_reference'] * 2
    assert ''.join(doc.sections[1].content().split()) == 'beforebetweenafter'
    for bad in [fragment.replace('.CDX', '.UNKNOWN'), fragment.replace('</attachment>', 'note</attachment>'),
                fragment + '<a>unknown</a>', fragment.replace('2.54mm', 'bad'), fragment + fragment]:
        assert 'unsupported_element' in {d.code for d in parse(bad).diagnostics}
    assert 'missing_structure_image' in {d.code for d in parse(fragment.replace('2.54mm', 'bad')).diagnostics}
