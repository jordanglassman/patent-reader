"""Synthetic controls followed by saved, separately reviewed references."""
import pytest

from patent_reader.model import Document, Node
from quality_audit import (audit, compare, math_tree, rows, samples, translate)
from redbook_replay import BASE


def text(value):
    return Node('text','t','',text=value)


def synthetic(prefix='', body='A B'):
    doc = Document('synthetic',None,'test')
    doc.sections = [Node('abstract','a',''),Node('description','d','',children=[text('abc')]),
                    Node('claims','c','',children=[
                        Node('preamble','p','',children=[text(prefix)]),
                        Node('claim','k','',label='1',children=[text(body)])])]
    return doc


def test_claim_word_breaks_and_labels():
    a,b = synthetic(),synthetic(body='AB')
    assert compare(a,b)['claim'] and not compare(a,b)['claim_spaces']
    next(a.walk('claim')).label='2'
    assert not compare(a,b)['claim']
    b.sections.pop()
    with pytest.raises(ValueError):
        compare(a,b)


def test_only_exact_preamble_translation():
    pins = [dict(position=0,phrase='ab'),dict(position=3,phrase='AB')]
    assert [r['position'] for r in translate(synthetic('x y'),synthetic(),pins)] == [0,5]
    assert pins[1]['position']==3
    with pytest.raises(ValueError):
        translate(synthetic('x','other'),synthetic(),pins)
    with pytest.raises(ValueError):
        translate(synthetic('x'),synthetic(),[dict(position=2,phrase='cA')])


def test_layout_and_cell_boundaries():
    a,b = synthetic(),synthetic()
    for d,n in [(a,'1'),(b,'2')]:
        cell = Node('cell','cell','',attributes={'colspan':n},children=[text('x')])
        d.sections[1].children.append(Node('row','r','',children=[cell]))
    assert rows(a,False)==rows(b,False) and rows(a,True)!=rows(b,True)
    x = Node('math_element','m','',attributes={'operator':'mspace','width':'0.3em'})
    y = Node('math_element','m','',attributes={'operator':'mspace'})
    assert math_tree(x,False)==math_tree(y,False)
    assert math_tree(x,True)!=math_tree(y,True)


@pytest.mark.skipif(not (BASE/'level1c-manifest.json').exists(),reason='Saved local panel absent')
def test_saved_claim_seven_and_table(tmp_path):
    s=next(s for s in samples() if s.edition=='US20180000016A1')
    result=audit(s,{},tmp_path)
    assert result['same']['claim'] and not result['same']['claim_spaces']
    assert result['same']['nonempty_cells'] and not result['same']['row_spans']
    assert result['XML']['printed_sequence'] and result['HTML']['printed_sequence']


@pytest.mark.skipif(not (BASE/'level1c-manifest.json').exists(),reason='Saved local panel absent')
@pytest.mark.parametrize('edition,targets',[
    ('US7019912B2', {'6:60'}),
    ('US9359325B2', {'42:30'}),
    ('US7008692B2', {'13:15','14:30'}),
    ('US11166997B2', {'22:10'}),
])
def test_table_cell_offsets(tmp_path, edition, targets):
    """Measure cells separately without adding spaces to the document or its offsets."""
    import re
    import subprocess
    from quality_audit import Cache, checked, citations, google_html, probes, sources

    sample = next(s for s in samples() if s.edition==edition)
    pdf = sample.pdf()
    assert sources.verify_pdf(pdf,edition,sample.date)==edition
    pages = int(re.search(r'Pages:\s+(\d+)',subprocess.check_output(['pdfinfo','-'],input=pdf).decode())[1])
    xml = sample.document()
    html = google_html.normalize(checked(sample.html,sample.html_digest),edition,pdf_sha256=sample.pdf_digest)
    pins = probes(sources.number(edition))
    translated = translate(xml,html,pins)
    original = xml.serialize()
    cache = Cache(tmp_path)
    pdf_key = cache.put(pdf)
    actual = citations(cache,xml,pdf_key,pages,translated)
    assert xml.serialize() == original
    assert actual == citations(cache,html,pdf_key,pages,pins)
    assert {a['label'] for a in actual if a['type']=='table' and
            a['selection']==a['lookup']=='approx_correct'} == targets


def test_report_rejects_damage_and_incomplete_input(tmp_path, monkeypatch):
    import quality_report
    from patent_reader.cache import digest
    monkeypatch.setattr(quality_report,'samples',lambda: [])
    path = tmp_path/(digest(b'')+'.jsonl')
    path.write_bytes(b'')
    with pytest.raises(ValueError,match='Incomplete'):
        list(quality_report.report(path))
    path.write_bytes(b'{}')
    with pytest.raises(ValueError,match='digest'):
        list(quality_report.report(path))


@pytest.mark.skipif(not (BASE/'level1c-manifest.json').exists(),reason='Saved local panel absent')
def test_saved_chemistry_and_notation_agree_without_remote_images():
    from lxml import etree, html
    from redbook_replay import STUDY, checked, google_html

    expected = {'US7960591B2': (1, []), 'US9359325B2': (72, [1]),
                'US20260358288A1': (9, [19]), 'US20260367509A1': (124, [1,6])}
    for s in samples():
        if s.edition not in expected and s.edition not in ('US8975923B2','US9246398B2'):
            continue
        data = checked(s.html,s.html_digest)
        h = google_html.normalize(data,s.edition,pdf_sha256=s.pdf_digest)
        x = s.document()
        if s.edition in expected:
            raw = checked(STUDY/(s.edition+'.xml'),s.xml_digest)
            root = etree.fromstring(raw,etree.XMLParser(no_network=True,resolve_entities=False))
            names = root.xpath('//chemistry//img/@file')
            count, claims = expected.pop(s.edition)
            assert len(names)==count and names==html.fromstring(data).xpath('//chemistry//img/@file')
            for doc in (x,h):
                def marked(node):
                    return node.attributes.get('missing_structure')=='true'
                assert sum(marked(n) for n in doc.walk())==count
                paths = {n.source_path for n in doc.walk() if marked(n)}
                assert {w.location for w in doc.diagnostics
                        if w.code in ('missing_structure_image', 'chemical_image_reference')
                        and w.location in paths} == paths
                assert [int(c.label) for c in doc.walk('claim') if any(map(marked,c.walk()))]==claims
        assert compare(x,h)['subscript']
        assert not any(w.code=='unsupported_math_layout' for w in h.diagnostics)
        def spaces(doc):
            return [n.attributes for n in doc.walk('math_element') if n.attributes.get('operator')=='mspace']
        assert spaces(x)==spaces(h)
    assert not expected


@pytest.mark.skipif(not (BASE/'level1c-manifest.json').exists(),reason='Saved local panel absent')
def test_additional_reviewed_table_rows(tmp_path):
    """Post-development visual checks of US12311137B2 PDF pages 14, 15 and 16."""
    import re
    import subprocess
    from quality_audit import Cache, checked, citations, google_html, sources

    s = next(s for s in samples() if s.edition=='US12311137B2')
    pdf = s.pdf()
    assert sources.verify_pdf(pdf,s.edition,s.date)==s.edition
    pages = int(re.search(r'Pages:\s+(\d+)',subprocess.check_output(['pdfinfo','-'],input=pdf).decode())[1])
    cache = Cache(tmp_path)
    key = cache.put(pdf)
    targets = [
        dict(label=label,phrase=phrase,position=pos,first=9,sample='level2e',type='table')
        for label,phrase,pos in [
            ('11:20','0.00283 0.01307 361.84 318.93',25842),
            ('13:30','0.00341 0.01742 410.85 418.63',31936),
            ('15:45','0.00378 0.01678 343.92 347.81',38292),
        ]
    ]
    h = google_html.normalize(checked(s.html,s.html_digest),s.edition,pdf_sha256=s.pdf_digest)
    for doc in (s.document(),h):
        results = citations(cache,doc,key,pages,targets)
        assert [r['page'] for r in results]==[14,15,16]
        assert all(r['selection']==r['lookup']=='approx_correct' for r in results)
