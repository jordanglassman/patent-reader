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
