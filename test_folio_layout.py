"""Synthetic scan geometry only. No source patent or citation reference."""
import re

from patent_reader.folio_layout import Layout, equation_matches, table_matches
from patent_reader.folio_verify import Column


def row(n, center, height, start, stop, width=899):
    return (dict(col=1, line=n, y=3300-center-(height+1)//2, h=height, w=width),
            start, stop, True)


def test_table_requires_unique_complete_body_and_observed_tick():
    text = 'p abc abcd abcde abcdef abcdefg z'
    table = [m.span() for m in re.finditer(r'\S+', text)][1:-1]
    layout = Layout(tables=[table])
    rows = [row(7, 300, 5, 0, 1)]
    rows.extend(row(i+7, 301+33*i, 19, i, i+1, 400) for i in range(1, 6))
    rows.append(row(13, 500, 5, 6, 7))
    widths = [899, 30, 40, 50, 60, 70, 899]
    assign = {0: (0, 1), 6: (len(text)-1, len(text))}
    column = Column([], {10: 400}, 42, 0)

    def matches():
        return list(table_matches(text, layout, rows, widths, {1: column},
                                  lambda word: 10*len(word), assign))

    assert matches() == [(rows[3][0], table[2])]
    layout.tables.append(table.copy())
    assert not matches()
    layout.tables.pop()
    column.ticks[10] = 415.5
    assert not matches()  # two nearly equidistant rows
    column.ticks.clear()
    assert not matches()
    column.ticks[10] = 400
    widths[1] += 10
    assert not matches()  # mismatch elsewhere invalidates the entire table
    widths[1] -= 10
    del assign[6]
    assert not matches()


def test_equations_require_paired_labels_widths_anchors_and_grid():
    rows = [row(n, 40*n, 25, a, b) for n, (a, b) in
            enumerate([(0, 1), (1, 3), (3, 5), (5, 6)], 9)]
    widths = [10, 30, 30, 30, 30, 10]
    column = Column([], {10: 400, 15: 600}, 40, 0)

    def matches(label='(2)', anchored=True):
        text = f'a\nx=1  (1)\ny=2  {label}\nz'
        assign = {0: (0, 1)}
        if anchored:
            assign[5] = (len(text)-1, len(text))
        return [text[a:b] for _, (a, b) in equation_matches(
            text, rows, widths, assign, lambda word: 10*len(word), {1: column})]

    assert matches() == ['x=1  (1)', 'y=2  (2)']
    assert not matches('')
    assert not matches('(3)')
    assert not matches(anchored=False)
    widths[3] += 5
    assert not matches()
    widths[3] -= 5
    column.ticks[15] += 25
    assert not matches()
    del column.ticks[15]
    assert not matches()


def test_ruled_table_start_requires_six_matching_rows_and_no_rival():
    # Synthetic continuation body, with one numeric column per measured word.
    text = 'p ' + ' '.join(['a bb ccc dddd eeeee'] * 7) + ' z'
    spans = [m.span() for m in re.finditer('a bb ccc dddd eeeee', text)]
    layout = Layout(tables=[spans])
    widths = [899] + [10,20,30,40,50] * 6
    rows = [row(10, 370, 5, 0, 1)]
    rows.extend(row(10+i, 400+i*33, 20, 1+i*5, 6+i*5) for i in range(6))
    assign = {0: (0,1), 31: (len(text)-1, len(text))}
    column = Column([], {10: 400}, 40, 0)

    def matches():
        return list(table_matches(text, layout, rows, widths, {1: column},
                                  lambda word: 10*len(word), assign))

    assert matches() == [(rows[1][0], spans[0])]
    layout.tables.append(spans.copy())
    assert not matches()
    layout.tables.pop()
    widths[-1] += 10
    assert not matches()
    widths[-1] -= 10
    column.ticks.clear()
    assert not matches()


def test_adjacent_cells_keep_literal_offsets_and_inline_words():
    from patent_reader.folio import body_text
    from patent_reader.folio_layout import structure

    def block(kind, *children):
        return dict(kind=kind, attributes={}, children=[
            dict(kind='text', text=c, attributes={}, children=[]) if isinstance(c,str) else c
            for c in children])

    row = block('row', block('header_cell', 'Fe', block('subscript','2')),
                block('cell'), block('cell','30 mg'))
    malformed = block('row', block('cell','a'), 'orphan', block('cell','b'))
    tree = dict(sections=[block('description','𝛼',block('table',row,malformed)),block('claims','end')])
    text = body_text(tree)
    assert text == '𝛼Fe230 mgaorphanbend'
    layout = structure(tree,text)
    assert layout.row_words(text,1,9) == ['Fe2','30','mg']
    assert layout.row_words(text,9,17) == ['aorphanb']
    assert layout.claims_start == text.index('end')
