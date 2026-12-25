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
    assert api.post(url).status_code == 404
    assert api.post(base + 'EMI-C00009').status_code == 404
    assert URL not in api.get(base + 'index').text
    monkeypatch.setattr(chem, 'download', lambda a: png())
    response = LocalClient(Reader(cache)).post(url)
    assert response.status_code == 200
    assert response.headers['content-type'] == 'image/png'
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
