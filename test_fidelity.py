"""Synthetic controls plus offline checks against manually inspected PDF pages."""
import unittest
from pathlib import Path

from lxml import html

from fidelity import (claim_blocks, inline_scripts, inspect, math_signature,
                      records, sequence_status, table_grid)

ROOT = Path('runs/20261212T193126Z')


class Controls(unittest.TestCase):
    def test_script_scope(self):
        a = html.fromstring('<div>X<sub>2</sub>Y</div>')
        b = html.fromstring('<div>X<sup>2</sup>Y</div>')
        self.assertEqual(a.text_content(), b.text_content())
        self.assertNotEqual(inline_scripts(a), inline_scripts(b))

    def test_fraction_is_not_concatenation(self):
        a = html.fromstring('<math><mfrac><mi>a</mi><mi>b</mi></mfrac></math>')
        b = html.fromstring('<math><mi>a</mi><mi>b</mi></math>')
        self.assertNotEqual(math_signature(a), math_signature(b))

    def test_spans_and_empty_cells(self):
        table = html.fromstring('<table><tr><td rowspan="2">X</td><td colspan="2"></td></tr></table>')
        self.assertEqual(table_grid(table), [[('2', '1', 'X'), ('1', '2', '')]])

    def test_detached_content(self):
        doc = html.fromstring("""<main><section itemprop="description">
            <para-num num="[0001]"></para-num><div num="0002">X</div></section>
            <section itemprop="claims"><div class="claim-text">Y</div></section></main>""")
        row = inspect(doc)
        self.assertIn('check paragraph attachment', row['review'])
        self.assertEqual(row['orphaned'], 1)

    def test_claim_gaps_and_ranges(self):
        for blocks in [[('1','1. X'), ('3','3. Y')], [('1-2','1-3. X')],
                       [('1','1.')], [('1-3','1-3. X'), ('3','3. Y')]]:
            self.assertTrue(sequence_status(blocks).startswith('check'))
        self.assertEqual(sequence_status([('01-03','1–3. X'), ('4','4. Y')]),
                         'ordered with grouped range')


@unittest.skipUnless(ROOT.exists(), 'requires the local 24-record snapshot')
class ReviewedPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = dict(records(ROOT, Path('evidence/2026-12-12')))

    def test_first_paragraphs(self):
        # First description page of each of the twelve application publications.
        apps = {k: inspect(d) for k, d in self.docs.items() if k.endswith('A1')}
        self.assertEqual(len(apps), 12)
        for edition, row in apps.items():
            early = edition.startswith('US2001')
            self.assertEqual(row['first_marker'], '[1]' if early else '[0001]', edition)
            self.assertEqual(row['inline_prefixes'], row['explicit'] if early else 0, edition)
        # PDF p16 [0055]. The prefix is attached to the figure reference in HTML.
        line = self.docs['US20010000002A1'].xpath('//div[@class="description-line"][@num="55"]')[0]
        self.assertTrue(line.text_content().strip().startswith('55.FIG. 1'))

    def test_scripts(self):
        # PDF p4 [0029] and second publication pp13–14 [0027].
        def paragraph(edition, number):
            node = self.docs[edition].xpath('//div[@class="description-line"][@num=$n]', n=number)[0]
            return inline_scripts(node)
        chemistry = paragraph('US20010000001A1', '29')
        for formula in ('C<sub>3</sub>H<sub>7</sub>Br',
                        'CH<sub>3</sub>CH<sub>2</sub>CH<sub>2</sub>Br',
                        'CH<sub>3</sub>NO<sub>2</sub>'):
            self.assertIn(formula, chemistry)
        units = paragraph('US20010000002A1', '27')
        self.assertEqual(units.count('0.5 g/m<sup>2 </sup>'), 2)

    def test_table_crossing_pages(self):
        # PDF pp10–11. The repeated caption is separate from the three-column grid.
        tables = self.docs['US20020000001A1'].xpath('//table[@class="description-table"]')
        self.assertEqual(len(tables), 2)
        self.assertEqual(tables[0].text_content().strip(), 'LIST OF REFERENCE NUMBERS')
        grid = table_grid(tables[1])
        self.assertEqual([[cell[2].split()[0] for cell in row] for row in grid[:-1]],
                         [s.split() for s in ('10 11 13','14 15 16','17 18 19','21 22 23',
                                              '24 32 33','34 35 36','37 38 39','40 41 50','51')])
        self.assertEqual(grid[4][-1][2], '33 - Dual Visor (bottom)')
        self.assertEqual(grid[5][0][2], '34 - Color (Red)')
        self.assertEqual(grid[-1], [('1', '3', '')])

    def test_optical_equations(self):
        # PDF pp20–21 and 23. Preserve the published symbols, including x in the
        # second tangent denominator. These signatures are only comparison aids.
        actual = [math_signature(n) for n in self.docs['US20260100000A1'].xpath('//math')]
        self.assertEqual(actual, [
            'sub(R|F)=frac(n-1|BC)',
            'sub(R|B,1)=frac(n-1|S+C-BC)',
            'sub(R|B,2)=frac(n-1|S-BC)',
            'sup(R|*)=frac(sup(n|*)-1|Bsup(C|*))',
            'θ=sup(tan|-1)(frac(sub(x|gc)-sub(x|sc)|sub(z|gc)-sub(z|sc)))',
            'ϕ=sup(tan|-1)(frac(sub(y|gc)-sub(y|sc)|sub(z|gc)-sub(x|sc)))',
            'z=sup([subsup(R|F|2)-(sup(x|′2)+sup(y|′2))]|1/2)-sub(R|F)',
            'where', 'sup(x|′)=x+Δ', 'sup(y|′)=y+Δy',
            'z=sup({sup([sup((subsup(R|B,2|2)-sup(x|′2))|1/2)+(sub(R|B,1)-sub(R|B,2))]|2)-sup(y|′2)}|1/2)-(sub(R|B,1)+t)',
            '[table(tr(sup(x|′))|tr(sup(y|′))|tr(1))]=[table(tr(cosα|-sinα|Δx)|tr(sinα|cosα|Δy)|tr(0|0|1))][table(tr(x)|tr(y)|tr(1))]',
            'θ=sup(sin|-1)frac(r|R)',
            'frac(1|f)=(n-1)[frac(1|sub(R|1))-frac(1|sub(R|2))+frac((n-1)d|nsub(R|1)sub(R|2))]frac(R|2),'])

    def test_equations_in_table(self):
        # PDF pp14 and 16. Conditions alternate with the corresponding actions.
        doc = self.docs['US20260150000A1']
        self.assertEqual(math_signature(doc.xpath('//math')[0]),
                         'table(tr(sub(L|h)(tp,lt)=sub(F|n)(CN,CB,RR,RS,SC…)|(1)))')
        rows = [r for r in doc.xpath('//table[@class="description-table"]//tr')
                if r.text_content().strip()]
        self.assertEqual(len(rows), 6)
        for i, suffix in enumerate(('>(n-1)', '≤(n-1)', '>(n-2)')):
            expr = math_signature(rows[2*i].xpath('.//math')[0])
            self.assertTrue(expr.endswith('subsup(∑|i|n)sub(L|i_s)' + suffix))
            self.assertEqual(' '.join(rows[2*i+1].text_content().split()),
                             f'Select the Case {i+1} // Select the mode shown in FIG. {i+5}')

    def test_claim_boundaries(self):
        # US20010000001A1 p6, US20050000001A1 p16 and US12600000B2 p15.
        claims = claim_blocks(self.docs['US20010000001A1'])
        self.assertTrue(claims[0][1].endswith('sec-butanol, ethanol, and methanol.'))
        self.assertTrue(claims[1][1].startswith('2. The solvent mixture of claim 1'))
        self.assertTrue(claims[7][1].endswith('about 1 wt. % of said solvent mixture.'))
        self.assertTrue(claims[8][1].startswith('9. A method for cleaning'))
        self.assertTrue(claims[-1][1].startswith('16. The method of claim 15'))
        grouped = claim_blocks(self.docs['US20050000001A1'])
        self.assertEqual(len(grouped), 20)
        self.assertTrue(grouped[6][1].endswith('said one jeans leg.'))
        self.assertEqual(grouped[7], ('08-10', '8-10. (Cancelled)'))
        self.assertTrue(grouped[8][1].startswith('11. A novelty jeans'))
        self.assertEqual(sequence_status(grouped), 'ordered with grouped range')
        grant = claim_blocks(self.docs['US12600000B2'])
        self.assertTrue(grant[-2][1].endswith('in the predetermined direction.'))
        self.assertTrue(grant[-1][1].startswith('6. A working system, comprising:'))
        self.assertTrue(grant[-1][1].endswith('in a vertical direction.'))
