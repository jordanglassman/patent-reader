"""Offline Folio input guards and visually inspected scan excerpts."""
import json
from pathlib import Path

import pytest

from patent_reader.cache import Cache
from patent_reader.folio import body_text, scan_map


def test_unknown_fingerprint_and_edition_never_borrow_a_map(tmp_path):
    cache = Cache(tmp_path)
    assert scan_map(cache, dict(pdf=dict(sha256='0'*64))) is None
    sha = 'b9f5b95efd9fbafb07c6f932871386c182755c78c7cbc4081d9edf54b300a4b7'
    assert scan_map(cache, dict(edition='synthetic', pdf=dict(sha256=sha))) is None


def test_synthetic_math_indentation_and_text_runs():
    def node(kind, *children, op=None):
        return dict(kind=kind, children=children, attributes={'operator': op})

    def run(value):
        return dict(kind='text', text=value)

    tree = dict(sections=[node('abstract', run('excluded')),
                          node('description', run('before '), node('math', run('\n  '),
                               node('operand', run(' x '), op='mtext'), run('  '))),
                          node('claims', run(' after'))])
    assert body_text(tree) == 'before  x  after'


# Read from the visible sheet, using gutter ticks 20 and 65. Trailing
# discretionary hyphens are outside the structured-text excerpt.
@pytest.mark.parametrize('edition,page,fragment,end_page,col,last', [
    ('US12500000B2', 14, 'using artificial intelligence', 14, 2, 'a patch-level score for each patch'),
    ('US12600000B2', 11, 'area for setting up the stacked workpieces', 11, 2, 'platform according'),
    ('US8326735B2', 8, 'An exotic product could have', 9, 4, 'future may be applicable'),
    ('US8429346B1', 9, 'managing data in a storage environment', 9, 2, 'example, a multi-head drive'),
    ('US8734792B2', 28, 'anti-CD22 monoclonal antibodies', 29, 4, 'CMRIT treatment groups.'),
])
def test_reviewed_lines(edition, page, fragment, end_page, col, last):
    root = Path('runs/m3-pair')
    if not (root / 'index.sqlite3').exists():
        pytest.skip('Local grant fixtures absent')
    cache = Cache(root)
    record = cache.find(edition)
    if not record:
        pytest.skip('Local grant fixture absent')
    result = json.loads(scan_map(cache, record))
    text = body_text(json.loads(cache.read(record['text']['sha256']))).encode('utf-16-le')
    assert result['id'] == edition
    assert result['pdfSha256'] == record['pdf']['sha256']
    for p, c, n, expected in [(page, 1, 20, fragment), (end_page, col, 67, last)]:
        row, = [r for r in result['ranges'] if (r['page'],r['col'],r['line']) == (p,c,n)]
        assert expected in text[row['start']*2:row['end']*2].decode('utf-16-le')
        line, = [r for r in result['lines'] if (r['col'],r['line']) == (c,n)]
        assert line['status'] == 'mapped'
        assert line['x'] < 1240 if c % 2 else line['x'] > 1290
        assert abs((3300 - line['y'] - line['h']/2) - (326.5 + n*41.6)) < 18


def test_page_nine_row_count_without_local_cache():
    """Measured ink bounds, US8429346B1 p. 9, col. 2, in source pixels."""
    from patent_reader.folio_verify import Band, Column, audit_column, local_matches

    tops = [352, 395, 439, 483, 526, 570, 614, 657, 701, 745, 788, 832,
            876, 919, 963, 1007, 1050, 1098, 1138, 1181, 1225]
    bands = [Band(y, y + (30 if y == 1098 else 34)) for y in tops]
    column = Column(bands, {5: 534, 10: 742, 15: 950, 20: 1158, 25: 1366},
                    41.57802197802199, 326.15384615384687)
    # The 15–20 interval looks consistent on its own. The independent
    # audit must still reject the shift from the preceding interval.
    assert local_matches(column) == {**{i: i+1 for i in range(4, 10)},
                                     **{i: i+2 for i in range(13, 19)}}
    # Include the old algorithm's disputed 15 and 16. Indexes are zero-based.
    candidates = {n: dict(y=3300-bands[i].bottom, h=34)
                  for n, i in [(9, 8), (10, 9), (15, 13), (16, 14), (20, 18)]}
    assert audit_column(column, candidates) == dict.fromkeys(range(11, 20), 'row_count')


def test_synthetic_irregular_runs_and_blank():
    from patent_reader.folio_verify import Band, Column, audit_column, local_matches

    bands = [Band(i*40-15, i*40+16) for i in range(5, 11)]
    ticks = {5: 200, 10: 400}
    assert len(local_matches(Column(bands, ticks, 40, 0))) == 6
    for replacement in [[], [Band(265, 274)], [Band(272, 303)]]:
        assert not local_matches(Column(bands[:2]+replacement+bands[3:], ticks, 40, 0))
    blank = Column(bands[:2]+bands[3:], ticks, 40, 0)
    assert not audit_column(blank, {})
    assert audit_column(blank, {5: dict(y=3085, h=31)}) == {5: 'row_bounds'}
    assert audit_column(blank, {6: dict(y=3084, h=31)}) == {6: 'tick_disagreement'}
    assert not local_matches(Column(bands, {5: 200}, 40, 0))


def test_page_nine_cached_text_and_disputed_offsets():
    root = Path('runs/m3-pair')
    if not (root / 'index.sqlite3').exists():
        pytest.skip('Local grant fixtures absent')
    cache = Cache(root)
    record = cache.find('US8429346B1')
    if not record:
        pytest.skip('Local grant fixture absent')
    result = json.loads(scan_map(cache, record))
    text = body_text(json.loads(cache.read(record['text']['sha256']))).encode('utf-16-le')
    spans = {r['line']: r for r in result['ranges'] if r['page'] == 9 and r['col'] == 2}
    for n, excerpt in [(9, 'example, according to conventional applications, upon'),
                       (10, 'receiving a storage access request, a respective host computer'),
                       (20, 'A storage area network can also be logically divided into')]:
        r = spans[n]
        assert text[2*r['start']:2*r['end']].decode('utf-16-le') == excerpt
    lines = {r['line']: r for r in result['lines'] if r['page'] == 9 and r['col'] == 2}
    for n in range(11, 20):
        assert (n in spans) == (n != 12)
        assert lines[n]['status'] == 'approximate'
        assert lines[n]['reason'] == 'row_count'
    gap = text[2*spans[10]['end']:2*spans[20]['start']].decode('utf-16-le')
    assert 'the client has access to the shared' in gap
    assert lines[12]['between'] and 'y' not in lines[12]
    assert 'servers are able to promptly retrieve data' in gap
    assert text[2*spans[17]['end']:2*spans[18]['start']] == b''
    for n in [10, 20]:
        assert lines[n]['status'] == 'mapped'


@pytest.mark.parametrize('defect', ['none', 'missing_text', 'extra_ink', 'no_anchor', 'too_far'])
def test_synthetic_approximation_requires_contiguous_evidence(defect):
    from patent_reader.folio_verify import Band, Column, approximate_runs

    bands = [Band(i*40-15, i*40+16) for i in range(1, 4)]
    if defect == 'extra_ink':
        bands.insert(1, Band(58, 62))
    if defect == 'too_far':
        bands[1] = Band(100, 131)
    col = Column(bands, {5: 200}, 40, 0)
    group = {i: dict(status='mapped', y=3300-i*40-16, h=31) for i in range(1,4)}
    group[2].update(status='unresolved', reason='off_grid')
    if defect == 'no_anchor':
        group[3]['status'] = 'unresolved'
    spans = {i: dict(start=2*i-2, end=2*i-1) for i in group}
    source = 'a b c' if defect != 'missing_text' else 'aXb c'
    approximate_runs(col, group, spans, source.encode('utf-16-le'))
    assert group[2]['status'] == ('approximate' if defect == 'none' else 'unresolved')


def test_reviewed_line_twenty_between_gutter_marks():
    """US9246398B2 p42 and US10409358B1 p9 share these measured col 1 bands."""
    from patent_reader.folio_verify import Band, Column, audit_column, local_matches

    tops = [1125, 1169, 1212, 1256, 1300, 1343, 1387, 1431, 1474, 1518, 1562]
    rows = [Band(top, top + 34) for top in tops]
    column = Column(rows, {20: 1158, 25: 1366, 30: 1573}, 41.6, 326)
    assert local_matches(column) == dict(enumerate(range(20, 31)))
    boxes = {n: dict(y=3300-row.bottom, h=34) for n, row in enumerate(rows, 20)}
    assert not audit_column(column, boxes)
    # Synthetic shift to the next printed row must fail even in isolation.
    assert audit_column(column, {20: boxes[21]})[20] == 'tick_disagreement'


def test_bounded_region_tolerance():
    from patent_reader.folio_scan import region_tolerance

    # US7149966B2 p6 and US9246398B2 p42, observed ink vs local font.
    assert region_tolerance('freestyle-editing', 1, 244) == 244 - 238
    assert region_tolerance('gain k2', 2, 101) == 108 - 101
    # Synthetic controls. Preserve the ordinary limits elsewhere.
    assert region_tolerance('a-b', 1, 45) == 5
    assert region_tolerance('1234-5678', 1, 205) == 5
    assert region_tolerance('ordinary', 1, 210) == 5
    assert region_tolerance('two words', 2, 101) == 6
    assert region_tolerance('item 12', 2, 101) == 6
    assert region_tolerance('k2', 1, 36) == 5


def test_short_sheet_needs_consecutive_marks_and_matching_prior_grid():
    from patent_reader.folio_scan import short_grid
    from patent_reader.folio_verify import Column

    prior = Column([], {i: 326 + 41.6*i for i in range(5, 30, 5)}, 41.6, 326)
    assert short_grid([(5, 533.5)], prior, 768) == (41.6, 326)
    assert short_grid([(5, 534), (10, 742)], prior, 914) == (41.6, 326)
    for ticks in [[], [(10, 742)], [(5, 534), (15, 950)], [(5, 537)], [(5, 534)]*2]:
        assert short_grid(ticks, prior, 750) is None
    assert short_grid([(5, 534)], prior, 2100) is None
    assert short_grid([(5, 534)], Column([], {5: 534}, 41.6, 326), 740) is None


@pytest.mark.parametrize('gap', [False, True])
def test_single_marker_limits_verified_prefix(gap):
    from patent_reader.folio_verify import Band, Column, verify

    # US6037895A p29, col 23. Measured rows with synthetic text.
    rows = [Band(y, y+34) for y in [352, 398, 443, 493]]
    column = Column(rows, {5: 533.5}, 41.6, 326, 3408)
    group = [dict(col=23, line=i, y=3408-row.bottom, h=34, status='mapped')
             for i, row in enumerate(rows, 1)]
    spans = [dict(col=23, line=i, start=i*2-2, end=i*2-1) for i in range(1, 5)]
    text = 'aXb c d' if gap else 'a b c d'
    result = verify(group, spans, {23: column}, text.encode('utf-16-le'))
    assert result == ([] if gap else spans[:3])
    assert group[-1]['status'] == 'unresolved'


@pytest.mark.parametrize('defect', ['none', 'missing_tick', 'gap', 'bad_box', 'missing_span'])
def test_local_recovery_after_row_collision(defect):
    from patent_reader.folio_verify import Band, Column, verify

    # US8086509B2 p47, col 34 and US10927914B2 p11, col 10 share
    # these measured bounds. Synthetic offsets isolate the geometry test.
    tops = [747, 786, 826, 865, 905, 944, 984, 1023, 1063, 1102, 1142]
    ticks = {10: 742, 15: 950, 20: 1158}
    if defect == 'missing_tick':
        del ticks[15]
    column = Column([Band(y, y+34) for y in tops], ticks, 41.6, 326)
    group = [dict(col=34, line=i, y=3300-y-34, h=34, status='mapped')
             for i, y in enumerate(tops[-6:], 15)]
    spans = [dict(col=34, line=i+15, start=i*2, end=i*2+1) for i in range(6)]
    if defect == 'bad_box':
        group[2]['y'] += 1
    if defect == 'missing_span':
        spans.pop(2)
    text = 'aXb c d e f' if defect == 'gap' else 'a b c d e f'
    verify(group, spans, {34: column}, text.encode('utf-16-le'))
    assert group[-1]['status'] == 'mapped'
    expected = 'approximate' if defect == 'none' else 'unresolved'
    assert all(l['status'] == expected for l in group[:-1])


def test_reviewed_reference_and_heading_gap(tmp_path: Path) -> None:
    from PIL import Image
    from patent_reader.folio_headers import discover
    from patent_reader.folio_scan import reviewed_rows

    root = Path('runs/m3-pair')
    if not (root / 'index.sqlite3').exists():
        pytest.skip('Requires reviewed US7417077B2 inputs')
    cache = Cache(root)
    record = cache.find('US7417077B2', 'e81cef35dcaff7ae781bbd2c98c8367c9d2f57be6e63a5c8e495c5f516dc9363')
    if not record:
        pytest.skip('Requires reviewed US7417077B2 inputs')
    text = body_text(json.loads(cache.read(record['text']['sha256'])))
    path = tmp_path / 'source.pdf'
    path.write_bytes(cache.read(record['pdf']['sha256']))
    sheets, _ = discover(path)
    sheet = next(s for s in sheets if s.page == 7)
    with Image.open(sheet.path) as image:
        assert len(reviewed_rows(record['edition'], sheet, image, text)) == 4
        assert not reviewed_rows(record['edition'], sheet, image, text + ' ')
        assert not reviewed_rows('US0A', sheet, image, text)
        image.putpixel((0, 0), 0 if image.getpixel((0, 0)) else 255)
        assert not reviewed_rows(record['edition'], sheet, image, text)
    result = json.loads(scan_map(cache, record))
    rows = {r['line']: text[r['start']:r['end']] for r in result['ranges'] if r['col'] == 4}
    assert rows[32] == "L. C Chow, A. O'Young, N. K. Tsao, W. E. Brown, J. Dent."
    assert rows[49] == 'FIG. 1 shows the effects of α-tricalcium phosphate on'
    assert rows[58].endswith('mineral substi') and rows[59].startswith('tute material')
    assert 57 not in rows
    assert next(l for l in result['lines'] if l['col'] == 4 and l['line'] == 57)['status'] == 'blank'
