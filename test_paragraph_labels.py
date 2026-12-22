"""Independent printed-label controls and offline publication regressions."""
import json
from pathlib import Path
import shutil
from unittest.mock import Mock

from PIL import Image
import pytest

from patent_reader import paragraph_labels as labels
from patent_reader.cache import Cache
from patent_reader.google_html import normalize
from patent_reader.service import Reader

LOCAL = Path('runs/m3-pair')
SNAPSHOT = Path('runs/20261212T193126Z')
REQUIRES_SCAN = pytest.mark.skipif(
    not (labels.HEADER_FONT.is_file() and shutil.which('pdfimages') and shutil.which('pdfinfo')),
    reason='Requires Poppler and the local digit template font')


def synthetic(middle='<li num="0002">B</li>'):
    body = f'''<dd itemprop="publicationNumber">US0A1</dd>
    <section itemprop="description"><div itemprop="content">
    <para-num num="[0001]"></para-num><div class="description-line" num="0001">A</div>
    <ul>{middle}</ul>
    <para-num num="[0003]"></para-num><div class="description-line" num="0003">C</div>
    </div></section>'''
    return normalize(body.encode(), 'US0A1')


READINGS = [(2, '[0001]'), (2, '[0002]'), (3, '[0003]')]


@pytest.mark.parametrize('readings', [
    [], READINGS[:-1], READINGS[::-1], READINGS + [READINGS[-1]],
    [READINGS[0], READINGS[0], READINGS[2]],
    [READINGS[0], (2, '[0004]'), READINGS[2]],
    [READINGS[0], (4, '[0002]'), READINGS[2]],
])
def test_synthetic_failed_check_is_atomic(readings):
    doc = synthetic()
    before = doc.serialize()
    assert any(d.code == 'check_list_label' for d in doc.diagnostics)
    assert not labels.verify(doc, readings)
    assert doc.serialize() == before


def test_synthetic_continuation_and_unrelated_diagnostics():
    doc = synthetic('<li num="0002">B</li><li num="0000">continued</li>')
    assert not labels.verify(doc, READINGS)
    assert 'check_list_label' in {d.code for d in doc.diagnostics}
    doc = synthetic()
    assert labels.verify(doc, READINGS)
    assert {d.code for d in doc.diagnostics} == {'missing_section'}
    assert list(doc.walk('paragraph'))[1].label == '[0002]'
    assert labels.page_labels(Image.new('1', (512, 512))) == []


@REQUIRES_SCAN
def test_saved_indented_labels_and_offline_reopen(tmp_path, monkeypatch):
    if not (LOCAL/'index.sqlite3').exists():
        pytest.skip('Requires local publication cache')
    saved = Cache(LOCAL)
    edition = 'US20260100000A1'
    record = saved.find(edition, '457603c37b8168e966556b353fcc52f55ea69409a8371cd2b229c810a0e4d4bb')
    if not record:
        pytest.skip('Requires original six-warning revision')
    cache = Cache(tmp_path)
    for ref in [record['html'], record['pdf'], record['text'], *record['drawings']['sheets']]:
        cache.put(saved.read(ref['sha256']))
    before = json.loads(cache.read(record['text']['sha256']))
    assert [d['code'] for d in before['diagnostics']] == ['check_list_label']*6
    rev = record.pop('revision')
    assert cache.publish(record) == rev
    reader = Reader(cache, Mock(side_effect=AssertionError), offline=True)
    real_scan = labels.scan
    monkeypatch.setattr(labels, 'scan', Mock(side_effect=OSError))
    assert reader.open(edition)['status']['text'] == 'review'
    scan = Mock(wraps=real_scan)
    monkeypatch.setattr(labels, 'scan', scan)
    opened = reader.open(edition)
    assert opened['status']['text'] == 'ready'
    assert opened['pdf']['sha256'] in opened['text']['version']
    assert reader.open(edition) == opened
    assert scan.call_count == 1
    assert cache.find(edition, rev)['text'] == record['text']
    after = json.loads(cache.read(opened['text']['sha256']))
    assert not after['diagnostics']

    def walk(nodes):
        for node in nodes:
            yield node
            yield from walk(node['children'])
    nodes = list(walk(after['sections']))
    actual = {n['label']: n['attributes']['pdf_page'] for n in nodes
              if n['attributes'].get('label_source') == 'verified_pdf'}
    # Visually checked against PDF pages 20, 21 and 23.
    assert actual == {'[0081]': '20', '[0083]': '20', '[0088]': '21', '[0089]': '21',
                      '[0096]': '21', '[0110]': '23'}
    assert sum(n['kind'] == 'math' for n in nodes) == 14
    for n in nodes:
        if n['attributes'].get('label_source') == 'verified_pdf':
            n['label'] = n['attributes'].pop('source_label')
            n['attributes'].pop('pdf_page')
            n['attributes']['label_source'] = 'numbered_item'
    assert before['sections'] == after['sections']


@REQUIRES_SCAN
@pytest.mark.parametrize('edition, count', [('US20010000001A1', 37), ('US20010000002A1', 113)])
def test_early_inline_prefixes_without_manual_review(edition, count):
    folder = SNAPSHOT/edition
    if not (folder/'uspto.pdf').exists():
        pytest.skip('Requires offline M1 snapshot')
    doc = normalize((folder/'record.html').read_bytes(), edition)
    assert [d.code for d in doc.diagnostics] == ['check_inline_prefix']*count
    original = [p.content() for p in doc.walk('paragraph')]
    assert labels.verify(doc, labels.scan(folder/'uspto.pdf'))
    assert not doc.diagnostics
    assert [p.content() for p in doc.walk('paragraph')] == original
    numbered = [p for p in doc.walk('paragraph') if p.label]
    assert [p.label for p in numbered] == [f'[{n:04d}]' for n in range(1, count+1)]
    for n, node in enumerate(numbered, 1):
        assert node.attributes['source_label'] == f'[{n}]'
        assert node.attributes['inline_prefix'].strip() == f'{n}.'


def test_synthetic_trailing_list_needs_all_printed_labels():
    html = b'''<dd itemprop="publicationNumber">US0A1</dd>
        <section itemprop="description"><div itemprop="content">
        <para-num num="[0001]"></para-num><div class="description-line" num="0001">A</div>
        <ul><li num="0002">B</li><li num="0003">C</li></ul></div></section>'''
    doc = normalize(html, 'US0A1')
    assert all(n.label is None for n in doc.walk('item'))
    before = doc.serialize()
    assert not labels.verify(doc, READINGS[:-1])
    assert doc.serialize() == before
    assert labels.verify(doc, READINGS)
    assert [(n.label, n.content()) for n in doc.walk('paragraph')] == [
        ('[0001]', 'A'), ('[0002]', 'B'), ('[0003]', 'C')]


@REQUIRES_SCAN
@pytest.mark.parametrize('edition, count', [('US20260373745A1', 144), ('US20260389400A1', 199),
                                             ('US20260385799A1', 249)])
def test_recent_list_labels(edition, count):
    folder = Path('runs/recent100') / edition
    if not (folder/'pdf').exists():
        pytest.skip('Requires recent application snapshot')
    doc = normalize((folder/'html').read_bytes(), edition)
    assert 'check_list_label' in {d.code for d in doc.diagnostics}
    assert labels.verify(doc, labels.scan(folder/'pdf'))
    assert not doc.diagnostics
    assert [n.label for n in doc.walk('paragraph') if n.label] == [
        f'[{i:04d}]' for i in range(1, count+1)]


@REQUIRES_SCAN
def test_saved_open_extracts_once_and_discards_temporary_pages(tmp_path, monkeypatch):
    from patent_reader import sources
    from patent_reader.private import PrivateReader

    folder = Path('runs/recent100/US20260373745A1')
    if not (folder/'pdf').is_file():
        pytest.skip('Requires saved application')
    def fetch(key, kind):
        return sources.Download((folder/kind).read_bytes(), 'https://example.invalid/', 'fixture')

    run = Mock(wraps=labels.subprocess.run)
    scan = Mock(wraps=labels.scan)
    monkeypatch.setattr(labels.subprocess, 'run', run)
    monkeypatch.setattr(labels, 'scan', scan)
    regular = Reader(Cache(tmp_path), fetch)
    reader = PrivateReader(regular)
    result = reader.open(folder.name)
    assert result['status']['text'] == 'ready'
    assert regular.cache.find(folder.name) is None
    operations = [call.args[0] for call in run.call_args_list if call.args[0][0] == 'pdfimages']
    assert sum('-list' in op for op in operations) == 1
    assert sum('-list' not in op for op in operations) == 1
    scan.assert_called_once()
    shared = scan.call_args.kwargs['shared']
    assert shared.sha256 == result['pdf']['sha256']
    assert shared.paths and not shared.paths[0].parent.exists()
    tree = json.loads(reader.cache.read(result['text']['sha256']))
    assert not tree['diagnostics']
    assert tree == json.loads(_standalone_tree(folder, result['text']['version']))


def _standalone_tree(folder: Path, version: str) -> str:
    from patent_reader.cache import digest
    doc = normalize((folder/'html').read_bytes(), folder.name, pdf_sha256=digest((folder/'pdf').read_bytes()))
    assert labels.verify(doc, labels.scan(folder/'pdf'))
    doc.revision = version
    return doc.serialize()


@pytest.mark.parametrize('fault', ['missing', 'reordered', 'wrong_size', 'rotated', 'cropped'])
def test_synthetic_shared_page_checks(tmp_path, monkeypatch, fault):
    from contextlib import ExitStack
    from drawings import SharedScans

    info = 'Pages: 2\n'
    inventory = 'header\nheader\n'
    files = []
    for i in (1, 2):
        info += (f'Page {i} rot: 0\nPage {i} MediaBox: 0.00 0.00 2560.00 3300.00\n'
                 f'Page {i} CropBox: 0.00 0.00 2560.00 3300.00\n')
        inventory += f'{i} 0 image 2560 3300 gray 1 1 ccitt no 1 0 72 72\n'
        path = tmp_path/f'scan-{i:03}-{i-1:03}.pbm'
        Image.new('1', (2560, 3300)).save(path)
        files.append(path)
    if fault == 'rotated':
        info = info.replace('2 rot: 0', '2 rot: 90')
    elif fault == 'cropped':
        info = info.replace('2 CropBox: 0.00', '2 CropBox: 1.00')
    elif fault == 'missing':
        files.pop()
    elif fault == 'reordered':
        files.reverse()
    else:
        Image.new('1', (100, 100)).save(files[1])
    monkeypatch.setattr(labels.subprocess, 'run', Mock(return_value=Mock(stdout=info.encode())))
    monkeypatch.setattr(labels, 'page_labels', Mock(side_effect=AssertionError))
    with ExitStack() as stack:
        shared = SharedScans(stack, 'synthetic', inventory.encode(), tuple(files))
        if fault in ('rotated', 'cropped'):
            assert labels.scan(tmp_path/'test.pdf', shared=shared) == []
        else:
            with pytest.raises(ValueError):
                labels.scan(tmp_path/'test.pdf', shared=shared)


@pytest.mark.parametrize('fault', ['other_pdf', 'read_error'])
def test_synthetic_standalone_labels_after_shared_scan_failure(tmp_path, monkeypatch, fault):
    from contextlib import ExitStack
    from drawings import SharedScans
    from patent_reader import google_html

    cache = Cache(tmp_path)
    pdf = cache.put(b'synthetic PDF')
    record = dict(pdf=dict(sha256=pdf), html=dict(sha256=cache.put(b'html')))
    doc = synthetic()
    monkeypatch.setattr(google_html, 'normalize', Mock(return_value=doc))
    monkeypatch.setattr(labels, 'HEADER_FONT', Path(__file__))
    scan = Mock(side_effect=[OSError(), READINGS] if fault == 'read_error' else [READINGS])
    monkeypatch.setattr(labels, 'scan', scan)
    with ExitStack() as stack:
        shared = SharedScans(stack, pdf if fault == 'read_error' else 'other')
        Reader(cache)._text(record, doc.edition, b'html', shared=shared)
    assert [c.kwargs for c in scan.call_args_list] == (
        [{'shared': shared}, {}] if fault == 'read_error' else [{}])
    assert 'check_list_label' not in record['text']['warnings']
