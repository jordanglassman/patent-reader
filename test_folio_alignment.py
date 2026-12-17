"""Synthetic geometry tests for the fourth scan replay."""
import re

import numpy as np
import pytest

from patent_reader.folio_layout import Layout, equation_matches, numeric_table_ticks
from patent_reader.folio_scan import claim_windows, paper_grid
from patent_reader.folio_verify import Band, Column, verified_table_tick, recover_tick_neighbors


def test_claim_window_requires_unique_bidirectional_fit():
    source = np.array([24,73,82,51,130,56,93,114,23,72,137,57,100,113])
    expected = list(enumerate(range(len(source))))
    assert claim_windows(source, source, False) == expected
    assert claim_windows(source-4, source, True) == expected
    assert not claim_windows(source-4, source, False)
    assert not claim_windows(source, np.tile(source,2), False)
    assert not claim_windows(np.tile(source,2), source, False)
    assert not claim_windows(source[:-1], source, True)
    assert not claim_windows(source+10, source, True)
    assert not claim_windows(np.ones(14), np.ones(14), True)


def test_compressed_pitch_requires_full_consistent_sheet():
    ticks = [(n, 242+40.3*n) for n in range(5,66,5)]
    assert paper_grid(ticks,237)
    assert not paper_grid(ticks[:-1],237)
    assert not paper_grid(ticks[1:],237)
    assert not paper_grid(ticks[:6]+[(35,1659)]+ticks[7:],237)


def test_single_numbered_equation_needs_two_anchors_and_grid():
    text = 'a\nx=1  (3)\nb'
    column = Column([], {10:400, 15:600}, 40, 0)
    rows = [(dict(col=1, line=i, h=25, w=800, y=3300-40*i-13),a,b,True)
            for i,(a,b) in enumerate([(0,1),(1,3),(3,4)],9)]
    assign = {0:(0,1),3:(len(text)-1,len(text))}
    widths = [10,30,30,10]

    def matches():
        return list(equation_matches(text,rows,widths,assign,lambda w: len(w)*10,{1:column}))

    assert matches() == [(rows[1][0], (2,len(text)-2))]
    widths[2] += 6
    assert not matches()
    widths[2] -= 6
    del column.ticks[10]
    assert not matches()
    column.ticks[10] = 400
    del assign[3]
    assert not matches()


def test_dense_table_check_uses_the_unique_closest_physical_row():
    text = 'p ' + ' '.join(f'{i} aa bbb ' + 'c'*(i+1) for i in range(7)) + ' z'
    spans = [m.span() for m in re.finditer(r'\d aa bbb c+',text)]
    layout = Layout(tables=[spans])
    bands = [Band(365+i*33,384+i*33) for i in range(7)]
    column = Column(bands, {10:400}, 40, 0)
    rows = [(dict(col=1,line=round(b.center/40),y=3300-b.bottom,h=19,
                  status='approximate',reason='table'), 1+4*i,5+4*i,True)
            for i,b in enumerate(bands)]
    widths = [10] + [len(word)*10 for word in text.split()[1:]]
    assign = {0:(0,1),29:(len(text)-1,len(text))}

    def matches():
        return list(numeric_table_ticks(text,layout,rows,widths,{1:column},
                                        lambda word: 10*len(word),assign))

    line = rows[1][0]
    assert matches() == [(line,spans[1])]
    assert verified_table_tick(column,line)
    assert not verified_table_tick(column,dict(line,y=line['y']+1))
    assert not verified_table_tick(column,dict(line,reason='row_count'))
    layout.tables.append(spans.copy())
    assert not matches()
    layout.tables.pop()
    column.ticks[10] = 390
    assert not matches()
    assert not verified_table_tick(column,line)
    column.ticks[10] = 400
    widths[-2] += 12
    assert not matches()


@pytest.mark.parametrize('defect',['none','tie','source_gap','extra_row','missing_word_break'])
def test_drift_must_have_continuous_print_and_text(defect):
    bands = [Band(y,y+34) for y in (701,745,788,832)]
    group = {n:dict(y=3300-b.bottom,h=34,status='mapped') for n,b in zip((9,10,11,13),bands)}
    group[11].update(status='unresolved', reason='row_count')
    spans = {9:dict(start=0,end=1),10:dict(start=2,end=3),11:dict(start=4,end=5),
             13:dict(start=6 if defect=='missing_word_break' else 5,end=7)}
    if defect == 'extra_row':
        bands.insert(1, Band(736,739))
    column = Column(bands,{10:739.5 if defect=='tie' else 742},41.58,326)
    text = 'a bXcde' if defect == 'source_gap' else 'a b cde'
    recover_tick_neighbors(column,group,spans,text.encode('utf-16-le'))
    assert group[11]['status'] == ('approximate' if defect=='none' else 'unresolved')
