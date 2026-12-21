"""Synthetic Red Book structure tests. No published wording or coordinates."""
from hashlib import sha256
import pytest
from patent_reader.redbook import normalize
from redbook_replay import Sample

ED = 'US20260000001A1'
DAY = '2026-01-01'


def xml(body: str = '<p num="0001">Example</p>') -> bytes:
    return f'''<us-patent-application dtd-version="v4.6" date-publ="20260101">
    <us-bibliographic-data-application><publication-reference><document-id>
    <country>US</country><doc-number>20260000001</doc-number><kind>A1</kind><date>20260101</date>
    </document-id></publication-reference></us-bibliographic-data-application>
    <abstract><p num="0000">Synthetic</p></abstract><description>{body}</description>
    <us-claim-statement>Test preamble</us-claim-statement>
    <claims><claim id="C1" num="00001"><claim-text>1. One
    <claim-text>part</claim-text></claim-text></claim>
    <claim num="02-04"><claim-text>2-4. (Canceled)</claim-text></claim>
    <claim num="00005"><claim-text>5. The device of <claim-ref idref="C1">claim 1</claim-ref>.</claim-text></claim></claims>
    </us-patent-application>'''.encode()


def test_structure_and_provenance():
    raw = xml('<heading>Test</heading><p num="0001">a<sub>1</sub><sup>+</sup> b'
              '<ul><li num="0002">next</li></ul></p>')
    doc = normalize(raw, ED, DAY)
    assert not doc.diagnostics
    assert doc.source_sha256 == sha256(raw).hexdigest()
    assert doc.serialize() == normalize(raw, ED, DAY).serialize()
    assert doc.revision != normalize(xml(), ED, DAY).revision
    assert [n.label for n in doc.walk('paragraph')] == [None, '[0001]', '[0002]']
    assert [n.label for n in doc.walk('claim')] == ['00001', '02-04', '00005']
    assert next(doc.walk('claim_reference')).attributes['idref'] == 'C1'
    assert next(doc.walk('subscript')).content() == '1'
    assert next(doc.walk('superscript')).content() == '+'
    assert next(doc.walk('preamble')).content() == 'Test preamble'
    assert len({n.id for n in doc.walk()}) == len(list(doc.walk()))


@pytest.mark.parametrize('raw,code', [
    (None, 'structured_text_unavailable'), (b'%PDF-1.4', 'structured_text_unavailable'),
    (xml()[:-15], 'malformed_xml'),
    (b'<!DOCTYPE a [<!ENTITY e SYSTEM "file:///no">]>'+xml(), 'unsafe_xml'),
    (xml().replace(b'US<', b'CA<'), 'identity_conflict'),
    (xml().replace(b'20260101', b'20260102'), 'identity_conflict'),
    (xml().replace(b'A1<', b'A9<'), 'identity_conflict'),
    (xml().replace(b'v4.6', b'v5.0'), 'unsupported_xml_version'),
])
def test_refuse_unverifiable_xml(raw, code):
    doc = normalize(raw, ED, DAY)
    assert not doc.sections and doc.diagnostics[0].code == code


def test_partial_and_unsafe_sections():
    raw = xml('<p num="0003"><script>bad</script>safe<chemistry><img file="x.tif"/></chemistry></p>')
    raw = raw.replace(b'<abstract>', b'<abstract/><abstract>').replace(b'num="00005"', b'num="00006"')
    doc = normalize(raw, ED, DAY)
    assert [s.kind for s in doc.sections] == ['description', 'claims']
    assert doc.sections[0].content() == 'safe'
    assert {w.code for w in doc.diagnostics} == {
        'duplicate_section', 'blocked_content', 'missing_structure_image',
        'paragraph_sequence_conflict', 'claim_sequence_conflict'}
    assert 'missing_section' in {w.code for w in normalize(xml().replace(
        b'<abstract><p num="0000">Synthetic</p></abstract>', b''), ED, DAY).diagnostics}


def test_named_cals_columns_and_math():
    raw = xml('<p num="0001"><table><tgroup cols="2"><colspec colname="a"/><colspec colname="b"/>'
              '<thead><row><entry namest="a" nameend="b">H</entry></row></thead>'
              '<tbody><row><entry morerows="1">A</entry><entry>B</entry></row><row><entry>C</entry>'
              '</row></tbody></tgroup></table><math><mfrac><mi>x</mi><mn>2</mn></mfrac></math></p>')
    doc = normalize(raw, ED, DAY)
    assert not doc.diagnostics
    assert next(doc.walk('header_cell')).attributes['colspan'] == '2'
    assert next(doc.walk('cell')).attributes['rowspan'] == '2'
    assert [n.attributes['operator'] for n in doc.walk('math_element')] == ['mfrac','mi','mn']
    assert normalize(raw.replace(b'nameend="b"', b'nameend="z"'), ED, DAY).diagnostics[0].code == 'invalid_span'


def test_missing_verified_file_never_triggers_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr('redbook_replay.STUDY', tmp_path)
    sample = Sample(ED, DAY, tmp_path/'unused', '', '', sha256(xml()).hexdigest(), 'verified')
    with pytest.raises(FileNotFoundError):
        sample.document()
    (tmp_path/(ED+'.xml')).write_bytes(xml()+b' ')
    with pytest.raises(ValueError, match='digest mismatch'):
        sample.document()


def test_offset_column_and_labels_are_preserved_without_double_counting():
    raw = xml('<p num="0001"><table><tgroup cols="2"><colspec colname="offset"/><colspec colname="1"/>'
              '<tbody><row><entry/><entry namest="offset" nameend="1">title</entry></row></tbody>'
              '</tgroup></table></p>')
    doc = normalize(raw, ED, DAY)
    cell, = doc.walk('cell')
    assert cell.content() == 'title' and cell.attributes['colspan'] == '2'
    assert not doc.diagnostics


def test_malformed_nested_section_and_ambiguous_publication():
    doc = normalize(xml('<claims><p>bad</p></claims>'), ED, DAY)
    assert [s.kind for s in doc.sections] == ['abstract', 'claims']
    assert doc.diagnostics[0].code == 'ambiguous_content'
    assert not normalize(xml().replace(b'<kind>', b'<kind>A9</kind><kind>'), ED, DAY).sections
    assert not normalize(xml(), ED, '2026-02-31').sections
