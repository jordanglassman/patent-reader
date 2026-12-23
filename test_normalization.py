"""Synthetic controls and separate checks against reviewed December snapshots."""
import csv
from pathlib import Path

import pytest

from fidelity import claim_blocks, records
from patent_reader.google_html import normalize
from patent_reader.normalize import documents

ROOT = Path('runs/20261212T193126Z')
EVIDENCE = Path('evidence/2026-12-12')
ID = b'<dd itemprop="publicationNumber">US0A</dd>'


def section(name, body):
    return f'<section itemprop="{name}"><div itemprop="content">{body}</div></section>'.encode()


def codes(doc):
    return {d.code for d in doc.diagnostics}


@pytest.mark.parametrize('data', [None, b'', b'%PDF-1.7' + ID + section('claims', 'X')])
def test_no_structured_source(data):
    doc = normalize(data, 'US0A')
    assert not doc.sections
    assert codes(doc) == {'structured_text_unavailable'}


@pytest.mark.parametrize('data', [ID + ID, b'', ID.replace(b'US0A', b'US0B1')])
def test_identity(data):
    doc = normalize(data + section('description', 'X'), 'US0A')
    assert not doc.sections and 'identity_conflict' in codes(doc)


def test_partial_and_ambiguous():
    description = section('description', 'X')
    doc = normalize(ID + description + description + section('claims', '')[:-10], 'US0A')
    assert {'duplicate_section', 'empty_section', 'missing_section', 'malformed_html'} <= codes(doc)
    assert not list(doc.walk('description'))


def test_synthetic_structure():
    data = ID + section('description', """
    <heading>H</heading><p>A<sub>2</sub>B<sup>3</sup>C</p>
    <table><tr><td rowspan="2" colspan="3"></td></tr></table>
    <math><mfrac><mi>a</mi><mi>b</mi></mfrac></math>""")
    doc = normalize(data, 'US0A')
    assert [n.kind for n in next(doc.walk('paragraph')).children] == [
        'text', 'subscript', 'text', 'superscript', 'text']
    assert next(doc.walk('heading')).content() == 'H'
    assert next(doc.walk('cell')).attributes == {'rowspan': '2', 'colspan': '3'}
    frac = next(doc.walk('math_element'))
    assert frac.attributes['operator'] == 'mfrac'
    assert [n.content() for n in frac.children] == ['a', 'b']
    assert doc.serialize() == normalize(data, 'US0A').serialize()
    assert doc.revision != normalize(data + b' ', 'US0A').revision


def test_malformed_content():
    doc = normalize(ID + section('description', """
        <table><tr><td onclick="bad()" rowspan="-1">X</td></tr></table>
        <script>bad()</script><unknown>Y</unknown>"""), 'US0A')
    assert {'invalid_span', 'blocked_content', 'unsupported_element'} <= codes(doc)
    assert 'bad()' not in doc.serialize()
    assert next(doc.walk('unsupported')).content() == ''
    assert doc.sections[0].content().strip().endswith('Y')


def test_number_conflicts():
    doc = normalize(ID + section('claims', """
        <div class="claim-text">X</div><div class="claim" num="1">2. Y</div>""") +
        section('description', """
        <para-num num="[0001]"></para-num><div class="description-line" num="0002">A</div>
        <ul><li num="1">X</li></ul>
        <para-num num="[0003]"></para-num><div class="description-line" num="0003">B</div>"""), 'US0A')
    assert {'claim_sequence_conflict', 'orphan_claim_text', 'paragraph_sequence_conflict',
            'paragraph_label_conflict'} <= codes(doc)
    assert next(doc.walk('item')).label is None


def test_snapshot_integrity(tmp_path):
    (tmp_path / 'observations.csv').write_text('key,edition\nUS0A,US0A\n')
    (tmp_path / 'requests.jsonl').write_text('')
    assert 'structured_text_unavailable' in codes(next(documents(tmp_path, tmp_path)))
    (tmp_path / 'US0A').mkdir()
    (tmp_path / 'US0A/record.html').write_bytes(ID)
    with pytest.raises(ValueError, match='Unverified'):
        list(documents(tmp_path, tmp_path))


@pytest.fixture(scope='module')
def reviewed():
    if not ROOT.exists():
        pytest.skip('requires the local 24-record snapshot')
    docs = {doc.edition: doc for doc in documents(ROOT, EVIDENCE)}
    assert len(docs) == 24
    return docs


def test_claims_and_structure(reviewed):
    total = 0
    for edition, source in records(ROOT, EVIDENCE):
        doc = reviewed[edition]
        ids = [n.id for n in doc.walk()]
        assert len(ids) == len(set(ids))
        expected = claim_blocks(source)
        assert [(n.label, ' '.join(n.content().split())) for n in doc.walk('claim')] == expected, edition
        total += len(expected)
        if expected:
            assert [n.kind for n in doc.sections] == ['abstract', 'description', 'claims']
        else:
            assert [n.kind for n in doc.sections] == ['description']
            assert {d.location for d in doc.diagnostics} == {'abstract', 'claims'}
        for tag, kind in [('sub', 'subscript'), ('sup', 'superscript'), ('heading', 'heading'),
                          ('td', 'cell'), ('math', 'math')]:
            originals = source.xpath('//section//*[@itemprop="content"]//' + tag)
            nodes = list(doc.walk(kind))
            assert len(originals) == len(nodes), (edition, tag)
            for el, node in zip(originals, nodes):
                assert node.content() == el.text_content()
                if tag == 'td':
                    for attr in ('rowspan', 'colspan'):
                        assert el.get(attr) == node.attributes.get(attr)
                if tag == 'math':
                    assert math_tree(node) == source_tree(el)
    assert total == 392
    grouped = list(reviewed['US20050000001A1'].walk('claim'))[7]
    assert (grouped.label, grouped.content().strip()) == ('08-10', '8-10. (Cancelled)')


def math_tree(node):
    return (node.attributes.get('operator', node.kind), node.content(),
            [math_tree(n) for n in node.children if n.kind != 'text'])


def source_tree(el):
    return el.tag, el.text_content(), [source_tree(c) for c in el]


def test_paragraphs(reviewed):
    paragraphs = [p for d in reviewed.values() for p in d.walk('paragraph') if p.label]
    assert len(paragraphs) == 982
    assert sum('inline_prefix' in p.attributes for p in paragraphs) == 150
    assert sum('hidden_label' in p.attributes for p in paragraphs) == 162
    assert [p.label for p in paragraphs if p.attributes['label_source'] == 'numbered_item'] == [
        '0003', '0081', '0083', '0088', '0089', '0096', '0110']
    p = next(p for p in reviewed['US20010000002A1'].walk('paragraph') if p.label == '[55]')
    assert p.content().strip().startswith('FIG. 1')
    for edition, doc in reviewed.items():
        labels = [p.label for p in doc.walk('paragraph') if p.label]
        if edition.endswith('A1'):
            assert [int(label.strip('[]')) for label in labels] == list(range(1, len(labels)+1))
        else:
            assert not labels


def test_passage_outcomes(reviewed):
    with (EVIDENCE/'passages.csv').open() as stream:
        refs = {r['edition']: r for r in csv.DictReader(stream)}
    with (EVIDENCE/'passage-results.csv').open() as stream:
        for row in csv.DictReader(stream):
            doc = reviewed[row['edition']]
            desc = ' '.join(next(doc.walk('description')).content().split())
            claims = list(doc.walk('claim'))
            last = ' '.join(claims[-1].content().split()) if claims else desc
            for field, text in [('early', desc), ('middle', desc), ('final', last)]:
                assert str(refs[doc.edition][field] in text) == row[field], (doc.edition, field)


def test_complete_section_text(reviewed):
    # Restore separated label runs before comparing against the provider.
    def restore(node):
        parts = [restore(child) for child in node.children]
        if 'hidden_label' in node.attributes:
            parts.insert(int(node.attributes['hidden_label_index']), node.attributes['hidden_label'])
        return node.attributes.get('inline_prefix', '') + node.text + ''.join(parts)

    for edition, source in records(ROOT, EVIDENCE):
        for node in reviewed[edition].sections:
            original, = source.xpath('//section[@itemprop=$name]//*[@itemprop="content"]',
                                     name=node.kind)
            assert restore(node).split() == original.text_content().split(), (edition, node.kind)


def test_underlining_preserves_text_and_scope():
    doc = normalize(ID + section('description', '<p><u>A</u>bc <u>D</u>ef</p>'), 'US0A')
    assert 'unsupported_element' not in codes(doc)
    assert [n.content() for n in doc.walk('underline')] == ['A', 'D']
    assert next(doc.walk('paragraph')).content() == 'Abc Def'


def test_math_layout_controls():
    # Synthetic examples covering known presentation markup and unsupported cases.
    doc = normalize(ID + section('description', '''
        <math><mstyle displaystyle="true"><munderover><mo>∑</mo><mn>0</mn><mi>n</mi>
        </munderover></mstyle><mtable columnalign="left"><mtr><mtd><maligngroup/>
        <mi>N</mi><msub><malignmark/><mi>t</mi></msub></mtd></mtr></mtable></math>
    '''.replace('<maligngroup/>','<maligngroup></maligngroup>').replace('<malignmark/>','<malignmark></malignmark>')), 'US0A')
    assert codes(doc) == {'missing_section'}
    assert next(doc.walk('math_element')).attributes['displaystyle'] == 'true'
    bad = normalize(ID + section('description', '''
        <math><mstyle mathvariant="unrecognized"><unknown>Q</unknown></mstyle>
        <mrow><mi>N</mi><malignmark></malignmark></mrow></math>'''), 'US0A')
    assert {'unsupported_math_layout', 'unsupported_element'} <= codes(bad)
    assert 'Q' in next(bad.walk('math')).content()


def test_reviewed_radar_edition():
    from patent_reader.cache import Cache
    import json
    from collections import Counter
    from lxml import html

    folder = Path('runs/m3-pair')
    if not (folder/'index.sqlite3').exists():
        pytest.skip('requires the saved warning revision')
    cache = Cache(folder)
    edition = 'US20230008565A1'
    original = cache.find(edition, 'b41c5b4e5fda48713bd9c17a76af125378ced2f2aa8c8b11857c525cb71cbfef')
    if not original:
        pytest.skip('requires the saved warning revision')
    before = json.loads(cache.read(original['text']['sha256']))
    assert Counter(w['code'] for w in before['diagnostics']) == {
        'unsupported_element': 107, 'check_list_label': 2}
    raw = cache.read(original['html']['sha256'])
    pdf = original['pdf']['sha256']
    assert cache.read(pdf)
    doc = normalize(raw, edition, pdf_sha256=pdf)
    assert not doc.diagnostics
    source = html.fromstring(raw, parser=html.HTMLParser(encoding='utf-8', remove_comments=True))
    equations = list(doc.walk('math'))
    assert len(equations) == len(source.xpath('//math')) == 121
    for node, element in zip(equations, source.xpath('//math')):
        assert node.content() == element.text_content()
    operators = Counter(n.attributes['operator'] for n in doc.walk('math_element'))
    assert (operators['mstyle'], operators['malignmark'], operators['maligngroup']) == (92,8,7)
    verified = [n for n in doc.walk('paragraph') if n.attributes.get('label_source') == 'reviewed_pdf']
    assert [p.label for p in verified] == ['[0294]', '[0295]']
    for p in verified:
        assert p.attributes['pdf_page'] == '75'
        assert p.content() == source.xpath(p.source_path)[0].text_content()
    for changed, checksum in [(raw, None), (raw, '0'*64), (raw+b' ', pdf)]:
        other = normalize(changed, edition, pdf_sha256=checksum)
        assert other.revision != doc.revision
        assert [w.code for w in other.diagnostics] == ['check_list_label']*2


def test_reviewed_list_continuations_are_explicit(monkeypatch):
    # Synthetic control. Only the reviewed fragment belongs to the preceding item.
    from patent_reader.cache import digest
    from patent_reader.reviewed_labels import REVIEWS, PrintedLabel
    data = ID + section('description', '''
        <para-num num="[0001]"></para-num><div class="description-line" num="0001">A</div>
        <ul><li id="a" num="0002">B</li><li id="b" num="0000">C</li>
        <li id="c" num="0000">D</li><li id="d" num="0003">E</li></ul>
        <para-num num="[0004]"></para-num><div class="description-line" num="0004">F</div>''')
    key = ('US0A', digest(data), 'test')
    monkeypatch.setitem(REVIEWS, key, {'a': PrintedLabel(1, '[0002]', ('b',))})
    result = normalize(data, 'US0A', pdf_sha256='test')
    assert [p.content() for p in result.walk('paragraph')] == ['A', 'BC', 'E', 'F']
    assert next(result.walk('item')).content() == 'D'
    assert 'check_list_label' in codes(result)
    monkeypatch.setitem(REVIEWS, key, {'a': PrintedLabel(1, '[0002]')})
    assert normalize(data, 'US0A', pdf_sha256='test').revision != result.revision


def test_us20230176187_list_pages():
    import json
    from patent_reader.cache import Cache
    folder = Path('runs/m3-pair')
    if not (folder/'index.sqlite3').exists():
        pytest.skip('requires the local publication snapshot')
    cache = Cache(folder)
    edition = 'US20230176187A1'
    old = cache.find(edition, 'fa3546397d1fd93f51785910be67d37bdecfea04b42546731495c7be502dbbf1')
    if not old:
        pytest.skip('requires archived list warning')
    before = json.loads(cache.read(old['text']['sha256']))
    assert [w['code'] for w in before['diagnostics']] == ['check_list_label'] * 16
    raw = cache.read(old['html']['sha256'])
    pdf = old['pdf']['sha256']
    assert cache.read(pdf)
    doc = normalize(raw, edition, pdf_sha256=pdf)
    assert not doc.diagnostics
    reviewed = [p for p in doc.walk('paragraph') if p.attributes.get('label_source') == 'reviewed_pdf']
    numbers = [*range(53, 59), *range(79, 86), 87, 88, 89]
    assert [p.label for p in reviewed] == [f'[{n:04}]' for n in numbers]
    assert [p.attributes['pdf_page'] for p in reviewed] == ['19']*6 + ['21']*10
    assert reviewed[6].content() == reviewed[7].content() == 'α: frequency sweep rate'
    assert [len(list(p.walk('math'))) for p in reviewed[-3:]] == [1, 1, 1]
    assert reviewed[-3].content().endswith('is satisfied,')
    assert reviewed[-2].content().endswith('the pth chirp)')
    for data, checksum in [(raw, None), (raw, '0'*64), (raw+b' ', pdf)]:
        other = normalize(data, edition, pdf_sha256=checksum)
        assert [w.code for w in other.diagnostics] == ['check_list_label'] * 16
        assert other.revision != doc.revision
        assert [n.text for n in other.walk('text')] == [n.text for n in doc.walk('text')]


def test_reviewed_solvent_prefixes():
    """US20010000001A1, visually checked PDF pages 2–5 against saved HTML."""
    edition = 'US20010000001A1'
    source = 'a1f4f5c47226a1546b47c5683d7f087ae32140219847a610383a5ecfc2386a8a'
    pdf = '9577f7b32731e13063843ba426cf4dca32ef206aa47b9e7538129211b4dad94f'
    path = Path('runs/m3-pair/objects') / source
    if not path.exists():
        path = ROOT / edition / 'record.html'
    if not path.exists():
        pytest.skip('Requires saved solvent publication HTML')
    raw = path.read_bytes()
    original = normalize(raw, edition)
    assert [d.code for d in original.diagnostics] == ['check_inline_prefix'] * 37
    verified = normalize(raw, edition, pdf_sha256=pdf)
    assert not verified.diagnostics
    assert verified.source_sha256 == source
    assert verified.revision != original.revision
    paragraphs = [p for p in verified.walk('paragraph') if p.label]
    assert len(paragraphs) == 37
    for i, p in enumerate(paragraphs, 1):
        assert p.label == f'[{i:04d}]'
        assert p.attributes['source_label'] == f'[{i}]'
        assert p.attributes['inline_prefix'] == f'{i}. '
        assert p.attributes['pdf_page'] == str(2 if i <= 9 else 3 if i <= 22 else 4 if i <= 30 else 5)
    assert [p.children for p in verified.walk('paragraph')] == [
        p.children for p in original.walk('paragraph')]
    for data, digest in [(raw, '0'*64), (raw+b' ', pdf)]:
        changed = normalize(data, edition, pdf_sha256=digest)
        assert [d.code for d in changed.diagnostics] == ['check_inline_prefix'] * 37
        assert changed.revision != verified.revision


def test_dotted_cancelled_range():
    from patent_reader.claims import sequence_status
    # First visible range on US20260390268A1 and synthetic mismatch controls.
    assert sequence_status([('01-78', '1.-78. (canceled)')]) == 'ordered with grouped range'
    for label in ['01-77', '02-78', '01']:
        assert not sequence_status([(label, '1.-78. (canceled)')]).startswith('ordered')


def test_synthetic_small_caps_do_not_hide_unknown_elements():
    data = ID + section('description', '<p>A<smallcaps>b<i>c</i> </smallcaps>D<unknown>X</unknown></p>')
    doc = normalize(data, 'US0A')
    assert next(doc.walk('paragraph')).content() == 'Abc DX'
    caps, = doc.walk('small_caps')
    assert next(caps.walk('italic')).content() == 'c'
    assert [d.location.rsplit('/', 1)[-1] for d in doc.diagnostics
            if d.code == 'unsupported_element'] == ['unknown']


def test_saved_small_caps_upgrade_preserves_text_and_structure(tmp_path):
    import json
    from patent_reader.cache import Cache
    from patent_reader.service import Reader

    root = Path('runs/m3-pair')
    if not (root/'index.sqlite3').exists():
        pytest.skip('Local cache absent')
    original = Cache(root)
    edition = 'US8293508B2'
    revision = 'a675e6332e5fcd97b1739b99ed949a5c1e6e325be5845aa26a5a296923b2fbc7'
    record = original.find(edition, revision)
    if not record:
        pytest.skip('Original small-caps revision absent')
    assert record['html']['sha256'] == 'ed55b9d53649c38a3b5780843816d2b3f81e87aae2b2cdfe757e066df0db84d6'
    assert record['pdf']['sha256'] == '8cc6872bcacab15296b41d53402dc7b16b8a8784987ad24ef19631a87e65cd6c'
    cache = Cache(tmp_path)
    for ref in [record['html'], record['pdf'], record['text'], *record['drawings']['sheets']]:
        assert cache.put(original.read(ref['sha256'])) == ref['sha256']
    before = json.loads(cache.read(record['text']['sha256']))
    assert [d['code'] for d in before['diagnostics']] == ['unsupported_element'] * 11
    record.pop('revision')
    assert cache.publish(record) == revision
    reader = Reader(cache, offline=True)
    result = reader.open(edition)
    assert result['status']['text'] == 'ready'
    assert result['revision'] != revision
    assert reader.open(edition)['revision'] == result['revision']
    assert cache.find(edition, revision)['text'] == record['text']
    after = json.loads(cache.read(result['text']['sha256']))
    assert not after['diagnostics']
    # Reviewed PDF page 13, column 7. Only the eleven inline kinds should change.
    def restore(node):
        if node['kind'] == 'small_caps':
            node['kind'] = 'unsupported'
            yield node['source_path']
        for child in node['children']:
            yield from restore(child)
    changed = [path for section in after['sections'] for path in restore(section)]
    assert changed == [d['location'] for d in before['diagnostics']]
    assert after['sections'] == before['sections']


def test_synthetic_html_notation_is_inert_and_versioned():
    raw = ID + section('description', '''
        <p>A<sub>2<sub2>−</sub2></sub>B<sup2>+</sup2></p>
        <math><mspace width="0.3em" height="0.3ex"></mspace>
        <mspace width="999em" height="url(private)" onclick="bad"></mspace></math>
        <chemistry><img src="https://example.invalid/private"></chemistry>
        <img alt="unrelated">
    ''')
    doc = normalize(raw, 'US0A')
    assert ':notation-1' in doc.revision
    assert ':notation-1' not in normalize(ID+section('description','<p>plain</p>'),'US0A').revision
    assert [n.content() for n in doc.walk('subscript')] == ['2−','−']
    assert next(doc.walk('superscript')).content()=='+'
    first, second = doc.walk('math_element')
    assert first.attributes == dict(operator='mspace',width='0.3em',height='0.3ex')
    assert second.attributes == dict(operator='mspace')
    assert 'unsupported_math_layout' in codes(doc)
    assert sum(d.code=='missing_structure_image' for d in doc.diagnostics)==1
    assert sum(n.attributes.get('missing_structure')=='true' for n in doc.walk())==1
    assert 'example.invalid' not in doc.serialize()


# Synthetic MathML, separate from the saved edition below.
BAR_ROW = r'''<mrow><semantics definitionurl="" encoding=""><mo>❘</mo>
<annotation encoding="Mathematica">"\[LeftBracketingBar]"</annotation></semantics>
<msub><mi>x</mi><mn>0</mn></msub><semantics><mo>❘</mo>
<annotation encoding="Mathematica">"\[RightBracketingBar]"</annotation></semantics></mrow>'''


def test_paired_math_bars_keep_operators_and_operand_order():
    raw = ID + section('description', f'<math><mfrac><mn>1</mn>{BAR_ROW}</mfrac></math>')
    doc = normalize(raw, 'US0A')
    assert codes(doc) == {'missing_section'}
    assert doc.revision.endswith(':math-bars-1')
    assert ':math-bars-1' not in normalize(ID + section('description', 'X'), 'US0A').revision
    assert ''.join(next(doc.walk('math')).content().split()) == '1❘x0❘'
    bars = [n for n in doc.walk('math_element') if n.attributes['operator'] == 'mo']
    assert [n.source_path.split('/')[-2:] for n in bars] == [
        ['semantics[1]', 'mo'], ['semantics[2]', 'mo']]


@pytest.mark.parametrize('bad', [
    BAR_ROW.replace('RightBracketingBar', 'LeftBracketingBar'),
    BAR_ROW.replace('Mathematica', 'unknown', 1),
    BAR_ROW.replace('<mo>❘</mo>', '', 1),
    BAR_ROW.replace('</annotation>', '</annotation>extra', 1),
    BAR_ROW.replace('<mo>', '<mo stretchy="true">', 1),
    BAR_ROW.replace('</semantics>', '<mi>y</mi></semantics>', 1),
])
def test_unverified_bar_markup_retains_content_and_warning(bad):
    doc = normalize(ID + section('description', f'<math>{bad}</math>'), 'US0A')
    assert 'unsupported_element' in codes(doc)
    assert 'LeftBracketingBar' in next(doc.walk('math')).content()


def test_saved_us12647040_equations():
    # Reviewed on PDF page 13, column 11. No source artifacts in Git.
    import hashlib

    digest = '6b33ddfe72987b6d6e6ac1fb0473617536924ce9ea31e71b836a056fb8e486e8'
    path = Path('runs/m3-pair/objects') / digest
    if not path.is_file():
        pytest.skip('Saved US12647040B2 HTML absent')
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == digest
    doc = normalize(raw, 'US12647040B2')
    assert not doc.diagnostics
    equations, = [n for n in doc.walk('math') if '∫' in n.content()]
    text = ''.join(equations.content().split())
    assert text.count('❘Ipk❘') == 3
    assert text.endswith('(1)(2)')
    assert 'BracketingBar' not in doc.serialize()
