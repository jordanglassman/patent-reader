"""Offline EPO preview regression checks. Synthetic structures first, real replay opt-in."""
from io import BytesIO
import os
from pathlib import Path
from zipfile import ZipFile

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from epo_preview import CATALOG, EuropeanPreview, key, load, preview, unpack
from patent_reader import epo
from patent_reader.api import create_app
from patent_reader.cache import Cache, digest

SYNTHETIC = b'''<ep-patent-document country="EP" doc-number="0000000" kind="A1" date-publ="20200101">
<SDOBI><B100><B190>EP</B190><B110>0000000</B110><B130>A1</B130>
<B140><date>20200101</date></B140></B100></SDOBI>
<description lang="en"><p num="0001">Example</p></description>
<claims lang="de"><claim num="1"><claim-text>Excluded</claim-text></claim></claims>
<claims lang="en"><claim num="0001"><claim-text>Example</claim-text></claim></claims>
</ep-patent-document>'''


def test_language_labels_and_partial_input():
    root = epo.parse(SYNTHETIC, 'EP0000000A1', '2020-01-01')
    doc = epo.normalize(root, 'EP0000000A1', digest(SYNTHETIC), 0)
    assert next(doc.walk('claim')).content() == '1. Example'
    assert not next(doc.walk('paragraph')).label
    assert [(d.code, d.location) for d in doc.diagnostics] == [('missing_section', 'abstract')]


@pytest.mark.parametrize('raw', [b'<', b'<!ENTITY x SYSTEM "file:///dummy">', SYNTHETIC.replace(
    b'<B130>A1', b'<B130>B1'), SYNTHETIC.replace(b'country="EP"', b'country="US"'),
    SYNTHETIC.replace(b'20200101', b'20200202')])
def test_invalid_identity(raw):
    with pytest.raises(ValueError):
        epo.parse(raw, 'EP0000000A1', '2020-01-01')


def test_conflict_and_path_handling(tmp_path):
    assert key('EP 0 066 899 B1') == 'EP0066899B1'
    assert key('https://patents.google.com/patent/EP0066899B1/en?q=x') == 'EP0066899B1'
    cache = Cache(tmp_path)
    for kind in ('A1', 'B1'):
        cache.publish(dict(edition='EP0000000'+kind, number='EP0000000'))
    with pytest.raises(ValueError, match='Multiple'):
        EuropeanPreview(cache).open('EP0000000')
    for bad in ('WO2020012442', 'EP12345678', 'https://example.org/patent/EP0066899B1/en'):
        with pytest.raises(ValueError):
            key(bad)
    for member in ('../image.tif', 'extra.xml', 'data.pdf'):
        data = BytesIO()
        with ZipFile(data, 'w') as archive:
            archive.writestr(member, b'test')
        with pytest.raises(ValueError):
            unpack(data.getvalue(), dict(xml='bad', pdf='bad'))


@pytest.fixture(scope='module')
def saved():
    if not os.environ.get('EP'):
        pytest.skip('Set EP to the offline Phase A EPO directory')
    return Path(os.environ['EP'])


def test_saved_collection(saved, tmp_path):
    reader = preview(Cache(tmp_path), saved)
    client = TestClient(create_app(reader, session_tick=lambda: None), base_url='http://localhost')
    library = client.get('/v1/library').json()
    assert library['offline'] and library['editions'] == sorted(CATALOG)
    full = images = labels = claims = 0
    for edition, pin in CATALOG.items():
        response = client.post('/v1/documents', json=dict(identifier=edition))
        assert response.status_code == 200
        d = response.json()
        assert d['edition'] == edition and d['metadata']['publication_date'] == pin['date']
        assert d['metadata']['inventors'] and d['metadata']['title']
        if 'pdf' not in pin:
            assert d['metadata']['related_wo'].startswith('WO')
            assert not d['complete'] and not any(k in d for k in ('pdf', 'text', 'drawings'))
            continue
        full += 1
        assert d['complete']
        if edition == 'EP0143580A1':
            assert d['status']['drawings'] == 'confirmed_absent'
        if edition.endswith('B1'):
            assert d['metadata']['proprietors']
        assert digest(client.get(d['pdf']['href']).content) == pin['pdf']
        assert client.get(d['pdf']['href'].removesuffix('pdf')+'folio').status_code == 404
        tree = client.get(d['text']['href']).json()
        assert tree['source_sha256'] == pin['xml'] and not tree['diagnostics']
        sections = {s['kind']: s for s in tree['sections']}
        assert ('abstract' in sections) == edition.endswith(('A1','A2'))
        blocks = [c for c in sections['claims']['children'] if c['kind'] == 'claim']
        assert [c['label'] for c in blocks] == list(map(str, range(1, len(blocks)+1)))
        claims += len(blocks)
        if edition == 'EP0066899B1':
            assert len(blocks) == 5
        count = sum(bool(p['label']) for p in sections['description']['children'])
        assert count == pin['labels']
        labels += count
        sheets = d.get('drawings', {}).get('sheets', [])
        assert len(sheets) == pin['images']
        for n, sheet in enumerate(sheets, 1):
            assert sheet['page'] == n and sheet['printed'] is None
            data = client.get(sheet['href']).content
            assert digest(data) == sheet['sha256']
            Image.open(BytesIO(data), formats=['PNG']).verify()
            images += 1
    assert (full, images, labels, claims) == (12, 80, 973, 135)


def test_corruption_isolated(saved, tmp_path):
    edition = 'EP3267333A1'
    cache = Cache(tmp_path / 'cache')
    (tmp_path / (edition+'.xml')).write_bytes((saved / (edition+'.xml')).read_bytes())
    for ext in ('.pdf', '.zip'):
        (tmp_path / (edition + ext)).write_bytes(b'bad')
    load(cache, tmp_path, edition)
    record = EuropeanPreview(cache).open(edition)
    assert 'text' in record and 'pdf' not in record and 'drawings' not in record
    assert record['status']['text'] == 'review'
    (tmp_path / (edition+'.xml')).write_bytes(SYNTHETIC)
    with pytest.raises(ValueError):
        load(cache, tmp_path, edition)
    assert cache.find(edition)['revision'] == record['revision']
