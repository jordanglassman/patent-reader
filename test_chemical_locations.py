"""Synthetic barriers and optional blind replay of saved US claim scans."""
from io import BytesIO
import os
from pathlib import Path
import shutil

from lxml import html
import numpy as np
from PIL import Image
import pytest

from patent_reader import chemistry, chemical_pdf
from patent_reader.chemical_locations import Block, Target, locate, targets, terminal
from patent_reader.cache import Cache
from patent_reader.service import Reader
from test_api import LocalClient


def test_synthetic_repeated_size_and_disagreement():
    diagram = Block(4, 400, 500, 700, 300, 5000, 280)
    prose = Block(4, 330, 910, 860, 110, 9000, 100)
    earlier = Block(3, 400, 500, 700, 300, 5000, 280)
    target = Target('last', 701, 307, 100)
    assert locate([target], [earlier, prose, diagram, prose]) == {'last': (diagram.region(),)}
    assert not locate([target], [diagram, prose, prose])
    assert not locate([target], [diagram, prose, Block(4, 350, 1200, 500, 400, 6000, 390), prose])
    assert not locate([target], [Block(4, 350, 500, 700, 300, 5000, 80), prose])


def test_synthetic_terminal_and_invalid_source():
    mask = np.zeros((3300, 2560), dtype=bool)
    for i in range(5):
        mask[1000:1016, 657+i*55:673+i*55] = True
    assert terminal(mask)
    mask[1018:1025, 500] = True
    assert not terminal(mask)
    root = html.fromstring('''<article><section itemprop="claims"><chemistry>
        <img id="a" img-content="chem" inline="no"></chemistry> following synthetic text
        <img id="missing"> more synthetic text</section></article>''')
    assert not targets(root, {'a': (700, 300)})


# Checked against provider images, surrounding printed formula numbers and scans.
# Withhold both kinds of reviewed location from the reader during replay.
SAMPLES = {
    'US11878977B2': {i: 30 for i in range(34, 39)},
    'US10899736B2': {35: 43, 36: 43, 37: 44, 38: 44, 39: 44, 40: 44, 41: 44, 42: 45, 43: 45},
    'US12286443B2': {},
    'US20190233392A1': {44: 29},
    'US20200369669A1': {},
    'US20240300963A1': {215: 65, 216: 65, 217: 65},
    'US20260382516A1': {},
    'US20260367509A1': {123: 79, 124: 79},
    'US20260358288A1': {9: 13},
}


@pytest.mark.skipif(not os.getenv('CHEMICAL_PDF_CACHE'), reason='Requires offline nine-document copy')
def test_nine_no_review_table(tmp_path, monkeypatch):
    root = Path(os.environ['CHEMICAL_PDF_CACHE'])
    shutil.copyfile(root/'index.sqlite3', tmp_path/'index.sqlite3')
    (tmp_path/'objects').symlink_to((root/'objects').resolve())
    cache = Cache(tmp_path)
    monkeypatch.setattr(chemistry, 'REVIEWED', {})
    monkeypatch.setattr(chemistry, 'REGIONS', {})
    monkeypatch.setattr(chemical_pdf, 'REGIONS', {})
    monkeypatch.setattr(chemistry, 'download', lambda _: pytest.fail('network'))
    api = LocalClient(Reader(cache, offline=True))
    for edition, original in SAMPLES.items():
        expected = {**original, **EARLIER.get(edition, {})}
        record = cache.find(edition)
        base = f"/v1/documents/{edition}/{record['revision']}/chemistry/"
        entries = api.get(base+'index').json()
        assert entries
        found = {}
        for asset in entries.values():
            assert not asset['page'] and not asset['excerpt']
            if not asset['locate']:
                continue
            response = api.get(base + asset['token'] + '/pdf')
            if response.status_code == 404:
                continue
            assert response.status_code == 200
            assert 'no-store' in response.headers['cache-control']
            with Image.open(BytesIO(response.content)) as image:
                image.verify()
            found[int(asset['token'][-5:])] = int(response.headers['X-Chemistry-Candidate-Page'])
        assert found == expected, edition


def test_synthetic_continuation_requires_adjacent_columns_and_context():
    from dataclasses import replace
    first = Block(4, 1350, 1800, 760, 1220, 26000, 1200)
    second = Block(5, 350, 460, 810, 520, 13000, 500, continued=True)
    prose = Block(5, 330, 1050, 860, 110, 9000, 100)
    target = Target('image', 810, 1800, 100, standalone=True)
    def match(a=first, b=second, t=target):
        return locate([t], [a, b, prose])
    assert [part[0] for part in match()['image']] == [4, 5]
    assert not match(b=replace(second, continued=False))
    assert not match(b=replace(second, page=6))
    assert not match(a=replace(first, x=400))
    assert not match(a=replace(first, continued=True))
    assert not match(a=replace(first, ink=90000))
    assert not match(t=replace(target, standalone=False))
    assert not match(t=replace(target, following=800))
    assert not match(t=replace(target, height=2600))
    assert not locate([target], [first, prose, second, prose])
    assert not locate([target], [second, prose])


# Snapshot of additional suggestions, separate from reviewed positions.
EARLIER = {
    'US11878977B2': {24: 23, 25: 23, 26: 23, 27: 23, 28: 24},
    'US12286443B2': {367: 131, 368: 132, 369: 132},
    'US20190233392A1': {33: 26, 34: 26, 35: 27, 36: 27, 37: 27, 38: 27, 39: 28, 40: 28, 41: 28},
    'US20200369669A1': {321: 86, 322: 87, 323: 87},
    'US20240300963A1': {209: 63, 210: 63, 211: 64, 212: 64},
    'US20260358288A1': {1: 8, 2: 8},
}


def test_synthetic_restart_in_description_and_after_barrier():
    def formula(token):
        return f'<chemistry><img id="{token}" inline="no" img-content="chem"></chemistry>'
    prose = 'a' * 100
    root = html.fromstring(f'''<article>
        <section itemprop="description">{formula("d")}{prose}{formula("e")}{prose}</section>
        <section itemprop="claims">{formula("a")}{prose}{formula("b")}{prose}
        <img id="unsupported">{prose}{formula("c")}{prose}</section></article>''')
    items = targets(root, {token: (700, 300) for token in 'abcde'})
    assert [t.token for t in items if t.suffix] == ['c']
    assert [(t.token, t.neighbor) for t in items if t.neighbor] == [('a', 'b'), ('d', 'e')]
    assert items[-1].remaining == 600
    assert not targets(root, {'a': (700, 300), 'e': (700, 300)})


def test_synthetic_pair_rejects_ambiguity_and_crossings():
    from dataclasses import replace
    from patent_reader.chemical_locations import earlier
    a = Target('a', 700, 300, 100, suffix=False, neighbor='b', remaining=200)
    b = Target('b', 500, 260, 100, suffix=False, remaining=100)
    first = Block(3, 400, 500, 700, 300, 5000, 280)
    second = Block(3, 400, 1000, 500, 260, 5000, 245)
    prose = Block(3, 330, 820, 860, 110, 9000, 100)
    blocks = [first, prose, second, replace(prose, y=1320)]
    assert earlier([b, a], blocks, {}) == {'a': (first.region(),), 'b': (second.region(),)}
    assert not earlier([a], blocks, {})
    assert not earlier([b, replace(a, following=200)], blocks, {})
    assert not earlier([b, replace(a, remaining=500)], blocks, {})
    assert not earlier([b, a], [replace(first, continued=True), *blocks[1:]], {})
    assert not earlier([b, a, replace(a, token='duplicate')], blocks, {})
    assert not earlier([b, a], blocks, {'b': (first.region(),)})
    anchor = Target('tail', 400, 300, 100)
    assert not earlier([anchor, b, a], blocks, {'tail': (first.region(),)})


def test_synthetic_wide_diagram_requires_gutter_and_preserves_label():
    from patent_reader.chemical_locations import wide_bands
    mask = np.zeros((3300, 2560), dtype=bool)
    mask[500:520, 2110:2130] = True
    mask[570:970, 350:2080:35] = True
    mask[650:654, 350:2080] = True
    mask[1200:1210, 350:550] = True
    bands, total = wide_bands(mask, 5, 7000)
    assert len(bands) == 1 and total > 9000
    block, ink = bands[0]
    assert (block.y, block.width, block.height, ink) == (500, 1780, 470, 9000)
    # Two independent columns must never be combined by a shared baseline.
    mask[:, 1236:1290] = False
    assert not wide_bands(mask, 5, 0)[0]


def test_synthetic_wide_ambiguity_prose_and_order():
    from dataclasses import replace
    from patent_reader.chemical_locations import wide_locations
    target = Target('a', 1400, 420, 100, True, False, remaining=100)
    band = Block(3, 380, 550, 1398, 412, 15000, 391)
    def match(bands, items=(target,), known=None):
        return wide_locations(list(items), bands, known or {}, list(items))
    assert match([(band, 9100)]) == {'a': (band.region(),)}
    assert not match([(band, 4000)])
    assert not match([(band, 9100), (replace(band, page=2), 8900)])
    assert not match([(band, 9100)], (target, replace(target, token='b')))
    anchor = replace(target, token='b', remaining=50)
    assert not wide_locations([target], [(band, 9100)], {'b': (band.region(),)}, [target, anchor])


def test_synthetic_wide_claim_source_rejects_groups_and_inline_images():
    def source(images):
        return html.fromstring('<article><section itemprop="claims"><p>Formula '
                               + images + ' following text' * 8 + '</p></section></article>')
    image = '<chemistry><img id="a" inline="no" img-content="chem"></chemistry>'
    sizes = {'a': (1500, 455)}
    assert [t.token for t in targets(source(image), sizes)] == ['a']
    assert not targets(source(image.replace('"no"', '"yes"')), sizes)
    assert not targets(source(image + '<img id="unknown">'), sizes)
    assert not targets(source(image.replace('</chemistry>', '<img id="unknown"></chemistry>')), sizes)


def test_synthetic_thin_zigzag_requires_continuous_alternating_strokes():
    from patent_reader.chemical_locations import chain_end
    band = np.zeros((38, 240), dtype=bool)
    x = np.arange(240)
    y = 8 + abs(x % 80 - 40) // 2
    for shift in range(4):
        band[y+shift, x] = True
    assert chain_end(band)
    assert not chain_end(band[:, :100])
    assert not chain_end(np.tile(band[:, :1], (1, 240)))  # horizontal rule
    assert not chain_end(np.ones_like(band))
    broken = band.copy()
    broken[:, 173:176] = False
    assert not chain_end(broken)
    band[0, 173] = True
    assert not chain_end(band)


def test_synthetic_short_lead_requires_grant_break_geometry_and_prose():
    from dataclasses import replace
    first = Block(9, 1305, 3000, 240, 38, 960, 38, chain=True)
    second = Block(10, 335, 360, 885, 545, 12000, 535, continued=True)
    prose = Block(10, 330, 970, 850, 120, 9500, 100)
    target = Target('example', 890, 650, 100, standalone=True)

    def match(a=first, b=second, t=target):
        return locate([t], [a, b, prose])

    assert [r[0] for r in match()['example']] == [9, 10]
    assert not match(a=replace(first, chain=False))
    assert not match(a=replace(first, y=2620))
    assert not match(b=replace(second, continued=False))
    assert not match(b=replace(second, page=11))
    assert not match(b=replace(second, y=460))
    assert not match(b=replace(second, width=700))
    assert not match(b=replace(second, ink=50000))
    assert not match(t=replace(target, standalone=False))
    assert not match(t=replace(target, height=800))
    assert not match(t=replace(target, following=220))
    assert not locate([target], [first, prose, second, prose])


def test_synthetic_group_source_requires_adjacent_images_in_one_grant_claim():
    def parse(between='', parent='claim', grant=True):
        root = html.fromstring(f'''<section itemprop="claims"><div class="{parent}">Choose one
            <div><chemistry><img id="a" inline="no" img-content="chem"></chemistry>
            {between}<chemistry><img id="b" inline="no" img-content="chem"></chemistry></div>
            final synthetic prose only</div></section>''')
        result = targets(root, {'a': (865, 1500), 'b': (880, 1100)}, grant=grant)
        return {t.token: t.group_slot for t in result if t.group_slot}
    assert parse() == {'a': 1, 'b': 2}
    assert not parse('intervening text')
    assert not parse('<img id="unknown">')
    assert not parse(parent='paragraph')
    assert not parse(grant=False)


def test_synthetic_group_requires_both_distinct_assignments_and_continuation():
    from dataclasses import replace
    from patent_reader.chemical_locations import grouped_locations
    a = Target('a', 865, 1500, 0, group_slot=1)
    b = Target('b', 880, 1100, 50, group_slot=2)
    stack = Block(6, 1315, 1850, 865, 1200, 26000, 1170, group_rows=3)
    middle = Block(7, 340, 360, 850, 440, 9700, 410, continued=True, group_rows=1)
    end = Block(7, 335, 845, 880, 365, 8600, 365, group_rows=1)
    tail = Block(7, 370, 1280, 690, 80, 4600, 52)

    def match(first=stack, cue=middle, last=end, prose=tail, pair=(b, a)):
        return grouped_locations(list(pair), [first, cue, last, prose])

    _, x, _, right, bottom = end.region()
    assert match() == {'a': (stack.region(),), 'b': ((7, x, middle.region()[2], right, bottom),)}
    assert not match(pair=(b,))
    assert not match(pair=(b, replace(a, width=880)))
    assert not match(first=replace(stack, group_rows=1))
    assert not match(first=replace(stack, page=5))
    assert not match(cue=replace(middle, continued=False))
    assert not match(cue=replace(middle, group_rows=0))
    assert not match(last=replace(end, x=1400))
    assert not match(prose=replace(tail, ink=1200))
    assert not match(pair=(replace(b, height=1800), a))


def test_synthetic_group_rows_require_a_centered_separator():
    from patent_reader.chemical_locations import group_rows
    mask = np.zeros((440, 930), dtype=bool)
    mask[:27, 390:540] = True
    for y in range(35, 400):
        start = 30 + (y-35)*2
        mask[y, start:start+20] = True
    # Widen the synthetic strokes to cover a full diagram footprint.
    mask[155:158, 30:890] = True
    assert group_rows(mask, True) == 0
    mask[420:440, 450:490] = True
    assert group_rows(mask, True) == 1
    mask[420:440, 450:490] = False
    mask[420:440, 300:340] = True
    assert group_rows(mask, True) == 0


def test_synthetic_tall_group_requires_consecutive_source_images():
    def parse(between='', inline='no', tail=''):
        root = html.fromstring(f'''<section itemprop="claims"><div class="claim">List
            <div><chemistry><img id="a" inline="no" img-content="chem"></chemistry>
            {between}<chemistry><img id="b" inline="{inline}" img-content="chem"></chemistry></div>
            {tail}</div></section>''')
        return [(t.token, t.stack_slot) for t in targets(root, {'a': (750, 2600), 'b': (805, 1700)})
                if t.stack_slot]
    assert parse() == [('a', 1), ('b', 2)]
    assert not parse('other text')
    assert not parse('<img id="missing">')
    assert not parse('<br>')
    assert not parse(inline='yes')
    assert not parse(tail='x'*1001)


def test_synthetic_tall_partition_rejects_multiple_complete_paths():
    from patent_reader.chemical_locations import stack_partition
    group = [Target('a', 750, 1600, 0), Target('b', 805, 1600, 0)]
    rows = [(750, 640), (720, 640), (690, 300), (805, 640), (720, 640)]
    # The middle diagram could be on either side of the source boundary.
    assert not stack_partition(group, rows)
    assert stack_partition(group, rows[:2]+rows[3:]) == [2, 4]
    assert not stack_partition(group, rows[::-1])


def test_synthetic_tall_list_requires_complete_print_and_source():
    from dataclasses import replace
    from patent_reader.chemical_locations import stack_locations
    group = [Target('a', 750, 1400, 0, stack_slot=1, stack_size=2),
             Target('b', 805, 1400, 0, stack_slot=2, stack_size=2)]
    prose = Block(6, 320, 400, 860, 75, 10000, 70)
    rows = [Block(6, 370, 550+i*650, w, 600, 9500, 580)
            for i, w in enumerate([750, 720, 805, 730])]
    marks = Block(6, 650, 3140, 238, 16, 350, 16)
    printed = [prose, *rows, marks]
    assert set(stack_locations(group[::-1], printed)) == {'a', 'b'}
    assert not stack_locations(group[:1], printed)
    assert not stack_locations(group, printed[1:])
    assert not stack_locations(group, [prose, *rows[:-1], marks])
    assert not stack_locations(group, [prose, *rows, prose, marks])
    assert not stack_locations(group, [prose, *rows[:2], replace(rows[2], page=8), rows[3], marks])
    assert not stack_locations(group, [prose, *rows[:2], replace(rows[2], continued=True), rows[3], marks])


def test_synthetic_pair_requires_two_complete_aligned_rows():
    from patent_reader.chemical_locations import paired_rows
    band = np.zeros((520, 600), dtype=bool)
    for y in (0, 270):
        band[y:y+250, :6] = True
        band[y:y+250, -6:] = True
    assert paired_rows(band, 1300, 1900) == ((600, 250, 3000),)*2
    assert not paired_rows(band, 1300, 1890)
    band[250:270, 0] = True
    assert not paired_rows(band, 1300, 1900)
    band[200:320] = False
    band[390:410] = False
    assert not paired_rows(band, 1300, 1900)


def test_synthetic_print_spacing_needs_anchor_order_and_prose():
    from dataclasses import replace
    from patent_reader.chemical_locations import spaced_locations
    last = Target('last', 600, 600, 200, standalone=True)
    other = Target('other', 550, 600, 100, standalone=True, neighbor='last')
    exact = Target('exact', 800, 400, 100, standalone=True, neighbor='other')
    targets = [last, other, exact]
    anchor = Block(4, 1400, 460, 800, 400, 9000, 400)
    middle = Block(4, 1650, 1100, 550, 520, 6000, 500, paired=((550, 250, 3000),)*2)
    final = Block(4, 1600, 1900, 600, 520, 6000, 500, paired=((600, 250, 3000),)*2)
    def match(a=anchor, b=middle, c=final, source=targets):
        return spaced_locations(source, [
            a, Block(4, 1320, 930, 880, 80, 9000, 80),
            b, Block(4, 1320, 1700, 880, 80, 9000, 80),
            c, Block(4, 1320, 2500, 880, 160, 18000, 160)])
    assert set(match()) == {'exact', 'other', 'last'}
    assert not match(a=replace(anchor, height=420))
    assert not match(b=replace(middle, paired=()))
    assert not match(c=replace(final, continued=True))
    assert not match(c=replace(final, width=580))
    assert not match(c=replace(final, page=5))
    assert not match(source=[last, replace(other, following=200), exact])
    assert not match(source=[last, replace(other, neighbor=None), exact])
    assert not match(source=[last, replace(other, standalone=False), exact])
    assert not match(source=[last, replace(other, height=800), exact])

    # A wider gap between the same two diagrams may corroborate an earlier
    # source slot. A different second diagram must stay unresolved.
    repeated = Target('repeat', 600, 600, 100, standalone=True, neighbor='exact')
    a = Block(4, 600, 500, 600, 250, 3000, 250)
    b = replace(a, y=980)
    prose = Block(4, 330, 1400, 870, 80, 9000, 80)
    def repeat(second):
        return spaced_locations(targets+[repeated], [
            a, second, prose, anchor, Block(4, 1320, 930, 880, 80, 9000, 80),
            middle, Block(4, 1320, 1700, 880, 80, 9000, 80),
            final, Block(4, 1320, 2500, 880, 160, 18000, 160)])
    assert 'repeat' in repeat(b)
    assert 'repeat' not in repeat(replace(b, ink=3500))
    assert 'repeat' not in repeat(replace(b, height=220))
    assert 'repeat' not in repeat(replace(b, page=3))
