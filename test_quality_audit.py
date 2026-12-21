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
def test_table_spacing_diagnostic(tmp_path, edition, targets):
    """Experimental alignment input only. Keep the original reader and document untouched."""
    import re
    import subprocess
    from copy import deepcopy
    from quality_audit import Cache, checked, citations, google_html, probes, sources

    sample = next(s for s in samples() if s.edition==edition)
    pdf = sample.pdf()
    assert sources.verify_pdf(pdf,edition,sample.date)==edition
    pages = int(re.search(r'Pages:\s+(\d+)',subprocess.check_output(['pdfinfo','-'],input=pdf).decode())[1])
    xml = sample.document()
    html = google_html.normalize(checked(sample.html,sample.html_digest),edition,pdf_sha256=sample.pdf_digest)
    pins = probes(sources.number(edition))
    translated = translate(xml,html,pins)
    trial = deepcopy(xml)
    for row in trial.walk('row'):
        cells = row.children
        row.children = []
        for i,cell in enumerate(cells):
            if i:
                row.children.append(Node('text',f'{row.id}.test{i}',row.source_path,text=' '))
            row.children.append(cell)
    cache = Cache(tmp_path)
    pdf_key = cache.put(pdf)
    baseline = citations(cache,xml,pdf_key,pages,translated)
    spaced = citations(cache,trial,pdf_key,pages,translated)
    assert spaced == citations(cache,html,pdf_key,pages,pins)
    assert {b['label'] for b,a in zip(baseline,spaced,strict=True) if b!=a}==targets
    for b,a in zip(baseline,spaced,strict=True):
        if b['label'] in targets:
            assert b['selection']==b['lookup']=='unavailable'
            assert a['selection']==a['lookup']=='approx_correct'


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
