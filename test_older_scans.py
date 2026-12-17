"""Historical cover and geometry controls, plus offline end-to-end regressions."""
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
import pytest

from patent_reader.cache import Cache, digest
from patent_reader.folio import FONT
from patent_reader.folio_headers import HEADER_FONT, LEGACY_SIZE, Sheet, consistent, shifted_pair
from patent_reader.folio_verify import Band, Column, paper_neighbors
from patent_reader.sources import Download, cover_edition


def test_reviewed_cover_bands_and_synthetic_conflicts():
    band = '[11] Patent Number: 4,548,249\n[45] Date of Patent: Oct. 22, 1985.'
    assert cover_edition(band, 'US4548249A', '1985-10-22') == 'US4548249A'
    assert cover_edition('US005679388A.\n[11] Patent Number: 5,679,388', 'US5679388') == 'US5679388A'
    for key, date in [('US4548249A', None), ('US4548249A', '1985-10-23'),
                      ('US4548249', '1985-10-22'), ('US4548249B1', '1985-10-22'),
                      ('US4548248A', '1985-10-22')]:
        with pytest.raises(ValueError):
            cover_edition(band, key, date)
    for prefix in ['US004548249B2', 'US004548249?', 'Patent Number: 4,548,240',
                   'Date of Patent: Oct. 23, 1985', 'US005679388A.']:
        with pytest.raises(ValueError):
            cover_edition(prefix+'\n'+band, 'US4548249A', '1985-10-22')


@pytest.mark.skipif(not HEADER_FONT.exists(), reason='Local digit font absent')
def test_synthetic_paper_header_isolation():
    font = ImageFont.truetype(str(HEADER_FONT), 50)
    def sample(left, right):
        im = Image.new('1', LEGACY_SIZE, 1)
        draw = ImageDraw.Draw(im)
        draw.text((666, 198), left, font=font, anchor='ms', fill=0)
        draw.text((1615, 201), right, font=font, anchor='ms', fill=0)
        return shifted_pair(im)
    assert sample('3', '4')[0] == 3
    for n in (9, 13, 23, 27, 49, 51):
        assert sample(str(n), str(n+1))[0] == n
    for left, right in [('I','2'), ('3','6'), ('4','5'), ('3',''), ('13','16'),
                        ('03','04'), ('13','4'), ('I3','14'), ('113','114')]:
        assert sample(left, right) is None
    first = Sheet(3, 1, Path('synthetic'), LEGACY_SIZE, (720,191,1672,193))
    assert not consistent([first])


@pytest.mark.parametrize('gap', ['none', 'text', 'geometry'])
def test_synthetic_paper_continuation_requires_complete_text(gap):
    rows = [Band(i*40-7, i*40+24) for i in range(3,6)] + [Band(242,273)]
    if gap == "geometry":
        rows[-1] = Band(250, 281)
    column = Column(rows, {5:200,10:400}, 40, 0, 3408, True)
    group = {i: dict(y=3408-r.bottom, status='mapped') for i,r in enumerate(rows,3)}
    group[6].update(status='unresolved',reason='off_grid')
    spans = {i:dict(start=2*i-6,end=2*i-5) for i in group}
    text = 'a b cXd' if gap == 'text' else 'a b c d'
    paper_neighbors(column,group,spans,text.encode('utf-16-le'))
    assert group[6]['status'] == ('approximate' if gap == 'none' else 'unresolved')


@pytest.mark.parametrize('key,first,count', [('US4548249',4,3), ('US5159751',3,3), ('US5679388',3,4)])
def test_offline_older_grant_api(tmp_path, key, first, count):
    from test_api import LocalClient, Reader, request
    root = Path('runs/folio2')/key
    if not (root/'pdf').exists() or not (root/'html').exists() or not FONT.exists() or not HEADER_FONT.exists():
        pytest.skip('Local snapshots or fonts absent')
    inputs = json.loads(Path('evidence/folio2/inputs.json').read_text())[key]
    def fetch(edition, kind):
        data = (root/kind).read_bytes()
        assert digest(data) == inputs[kind]['sha256']
        return Download(data, inputs[kind]['url'], inputs[kind]['at'])
    api = LocalClient(Reader(Cache(tmp_path), fetch=fetch))
    doc = request(api, key).json()
    assert doc['edition'] == key+'A' and doc['status']['pdf'] == 'ready'
    url = doc['pdf']['href'].removesuffix('/pdf')+'/folio'
    result = api.get(url).json()
    assert result['headers'] == [dict(page=first+i,left=2*i+1,right=2*i+2) for i in range(count)]
    assert result['id'] == key+'A'
    assert LocalClient(Reader(Cache(tmp_path),offline=True)).get(url).json() == result


def test_synthetic_paper_grid_requires_a_consistent_run():
    from patent_reader.folio_scan import paper_grid
    ticks = [(n, 310+n*42.2) for n in range(5, 66, 5)]
    assert paper_grid(ticks, 300)
    assert paper_grid(ticks[6:], 300)
    assert not paper_grid(ticks[8:], 300)
    assert not paper_grid(ticks[6:-1], 300)
    assert not paper_grid(ticks + [ticks[-1]], 300)
    assert not paper_grid(ticks, 200)
    assert not paper_grid(ticks[:-1]+[(65, ticks[-1][1]+19)], 300)


@pytest.mark.parametrize('defect', ['none', 'tie', 'omission', 'extra_row', 'wrong_box', 'missing_tick'])
def test_synthetic_local_run_stays_qualified(defect):
    from patent_reader.folio_verify import recover_tick_neighbors
    bands = [Band(y, y+31) for y in (350, 390, 430)]
    group = {n: dict(y=3408-b.bottom, h=31, status='unresolved', reason='row_count')
             for n,b in enumerate(bands, 9)}
    spans = {n: dict(start=2*i, end=2*i+1) for i,n in enumerate(group)}
    ticks = {10: 385 if defect == 'tie' else 398}
    if defect == 'extra_row':
        bands.insert(1, Band(383, 387))
    if defect == 'wrong_box':
        group[11]['h'] += 1
    if defect == 'missing_tick':
        ticks.clear()
    column = Column(bands, ticks, 40, 0, 3408, True)
    text = 'aXb c' if defect == 'omission' else 'a b c'
    recover_tick_neighbors(column, group, spans, text.encode('utf-16-le'))
    assert {l['status'] for l in group.values()} == {'approximate' if defect == 'none' else 'unresolved'}


def test_us5279576a_cover_retry(monkeypatch):
    """Replay the two observed header readings, then simulate conflicting evidence."""
    from subprocess import CompletedProcess
    from patent_reader import sources

    first = 'US0052795764,\n(11) Patent Number: 5,279,576\n[45] Date of Patent: Jan, 18, 1994'
    second = 'US005279576A\n[11] Patent Number: 5,279,576\n[45] Date of Patent: Jan. 18, 1994'

    def check(low, high, date='1994-01-18'):
        def run(args, **kwargs):
            if args[0] == 'pdftoppm':
                output = {'2500': low, '3500': high}[args[3]].encode()
            else:
                output = kwargs.get('input', b'')
            return CompletedProcess(args, 0, stdout=output)
        monkeypatch.setattr(sources.subprocess, 'run', run)
        return sources.verify_pdf(b'%PDF-synthetic\n%%EOF', 'US5279576A', date)

    assert check(first, second) == 'US5279576A'
    for low in [first.replace('5,279,576', '5,279,577'), first.splitlines()[0],
                first.replace('18,', '19,'), first + '\nUS005279577A']:
        with pytest.raises(sources.ConflictingEdition):
            check(low, second)
    for high in [first, second.replace('576A', '577A'), second.replace('18,', '19,'),
                 second.replace('576A', '576B2'), second + '\nUS005279577A']:
        with pytest.raises(sources.ConflictingEdition):
            check(first, high)
    with pytest.raises(sources.ConflictingEdition):
        check(first, second, None)


def test_us5279576a_saved_revision_recovery(tmp_path):
    from patent_reader.service import Reader

    root = Path('runs/m3-pair')
    key = 'US5279576A'
    revision = 'efc5cdc33e1ef85da6cd403a0c4957dcbc96270c1dab877f5693927703acd711'
    pdf_hash = '172bd9e728be555b9d0312db6f5a015c825bf768a8c96ee7f8911a794a3a9549'
    if not (root/'objects'/pdf_hash).is_file():
        pytest.skip('Local US5279576A snapshot absent')
    source = Cache(root)
    old = source.find(key, revision)
    if not old:
        pytest.skip('Reported revision absent')
    assert old.pop('revision') == revision and old['pdf_issue'] == 'ConflictingEdition'
    cache = Cache(tmp_path)
    for kind in ('html', 'text'):
        assert cache.put(source.read(old[kind]['sha256'])) == old[kind]['sha256']
    assert cache.publish(old) == revision

    def fetch(edition, kind):
        assert (edition, kind) == (key, 'pdf')
        ref = source.find(key, '1cf8260b8c82658a751da1200923641524dfd38828327ccef953bc1ab9894c82')['pdf']
        assert ref['sha256'] == pdf_hash
        return Download(source.read(pdf_hash), ref['url'], ref['at'])

    doc = Reader(cache, fetch=fetch).open(key)
    assert not doc['errors'] and doc['status']['pdf'] == doc['status']['drawings'] == 'ready'
    recovered = cache.find(key)
    assert recovered['text'] == old['text']
    assert [sheet['page'] for sheet in recovered['drawings']['sheets']] == [2, 3, 4, 5]
    assert cache.find(key, revision)['pdf_issue'] == 'ConflictingEdition'
