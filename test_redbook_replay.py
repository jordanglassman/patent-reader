"""Real, locally saved Level 1C inputs. No downloads or normal cache writes."""
from collections import Counter
import csv
import json

from lxml import etree
import pytest

from patent_reader import folio, folio_layout, google_html, sources
from patent_reader.cache import Cache
from redbook_replay import BASE, STUDY, ROOT, checked, samples

pytestmark = pytest.mark.skipif(not (BASE/'level1c-manifest.json').exists(), reason='Local Level 1C study absent')


def compact(text: str) -> str:
    return ''.join(text.split())


def test_all_100_offline_sources():
    totals = Counter()
    for item in samples():
        doc = item.document()
        assert doc.edition == item.edition
        assert len({n.id for n in doc.walk()}) == len(list(doc.walk()))
        assert doc.sections
        if not item.xml_digest:
            totals['fallback'] += 1
            assert doc.source_sha256 == item.html_digest
            assert doc.revision.startswith(google_html.VERSION)
            continue
        raw = checked(STUDY/f'{item.edition}.xml', item.xml_digest)
        assert doc.source_sha256 == item.xml_digest
        root = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True))
        assert [s.kind for s in doc.sections] == ['abstract', 'description', 'claims']
        assert {w.code for w in doc.diagnostics} <= {'missing_structure_image'}
        for n in doc.sections:
            preamble = root.find('us-claim-statement') if n.kind == 'claims' else None
            prefix = '' if preamble is None else ''.join(preamble.itertext())
            assert compact(n.content()) == compact(prefix + ''.join(root.find(n.kind).itertext())), item.edition
        claims = list(doc.walk('claim'))
        for claim, original in zip(claims, root.findall('claims/claim'), strict=True):
            assert claim.label == original.get('num')
            assert claim.content() == ''.join(original.itertext())
        paragraphs = [n.label for n in doc.walk('paragraph') if n.label]
        if item.edition.endswith('A1'):
            assert paragraphs == [f'[{i:04d}]' for i in range(1, len(paragraphs)+1)]
        else:
            assert not paragraphs
        for kind, tag in [('math', 'math'), ('table', 'tgroup'), ('row', 'row'),
                          ('claim_part', 'claim-text'), ('claim_reference', 'claim-ref')]:
            assert len(list(doc.walk(kind))) == sum(len(s.findall('.//'+tag)) for s in root
                                                    if s.tag in ('abstract', 'description', 'claims'))
        tree = json.loads(doc.serialize())
        text = folio.body_text(tree)
        assert folio_layout.structure(tree, text).claims_start is not None
        totals.update(xml=1, claims=len(claims), labels=len(paragraphs),
                      math=len(list(doc.walk('math'))), tables=len(list(doc.walk('table'))),
                      images=len(doc.diagnostics))
    assert totals == dict(xml=79, fallback=21, claims=1385, math=61, tables=113,
                          labels=6652, images=206)


@pytest.mark.parametrize('edition,page,end,first,last', [
    ('US12500000B2', 14, 14, 'using artificial intelligence', 'a patch-level score for each patch'),
    ('US12600000B2', 11, 11, 'area for setting up the stacked workpieces', 'platform according'),
])
def test_xml_folio_reviewed_lines(tmp_path, edition, page, end, first, last):
    # Same visually reviewed coordinates and excerpts as test_folio.test_reviewed_lines.
    item = next(item for item in samples() if item.edition == edition)
    pdf = item.pdf()
    assert sources.verify_pdf(pdf, edition, item.date) == edition
    cache = Cache(tmp_path)
    doc = item.document()
    record = dict(edition=edition, pdf=dict(sha256=cache.put(pdf)),
                  text=dict(sha256=cache.put(doc.serialize().encode())))
    mapping = json.loads(folio.scan_map(cache, record))
    text = folio.body_text(json.loads(doc.serialize())).encode('utf-16-le')
    for p, c, line, phrase in [(page, 1, 20, first), (end, 2, 67, last)]:
        row, = [r for r in mapping['ranges'] if (r['page'], r['col'], r['line']) == (p,c,line)]
        assert phrase in text[2*row['start']:2*row['end']].decode('utf-16-le')
        assert any((r['col'], r['line'], r['status']) == (c,line,'mapped') for r in mapping['lines'])


def test_folio1_xml_line_replay(tmp_path):
    """Previously reviewed first-column and cross-page probes. Never reuse HTML offsets."""
    references = ROOT / 'evidence/folio1/references.psv'
    with references.open() as stream:
        rows = {r['key']: r for r in csv.DictReader(stream, delimiter='|')}
    cache = Cache(tmp_path)
    checked_lines = 0
    failures = []
    for item in samples():
        row = rows.get(sources.number(item.edition))
        if not row or not item.xml_digest:
            continue
        pdf = item.pdf()
        assert sources.verify_pdf(pdf, item.edition, item.date) == item.edition
        tree = item.document().serialize()
        record = dict(edition=item.edition, pdf=dict(sha256=cache.put(pdf)),
                      text=dict(sha256=cache.put(tree.encode())))
        mapping = json.loads(folio.scan_map(cache, record))
        text = folio.body_text(json.loads(tree)).encode('utf-16-le')
        for key, phrase in row.items():
            if ':' not in key or phrase == '!ambiguous':
                continue
            col, line = map(int, key.split(':'))
            page = int(row['first_page']) + (col - 1) // 2
            spans = [v for v in mapping['ranges'] if (v['page'], v['col'], v['line']) == (page, col, line)]
            excerpt = ''.join(text[v['start']*2:v['end']*2].decode('utf-16-le') for v in spans)
            checked_lines += 1
            if compact(phrase) not in compact(excerpt):
                failures.append((item.edition, key, 'different' if spans else 'unavailable'))
    assert checked_lines == 64
    assert not failures
