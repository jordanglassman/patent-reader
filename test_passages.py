"""Synthetic controls and offline regression checks for the reviewed sample."""
import csv
import unittest
from pathlib import Path

from lxml import html

from passages import EVIDENCE, check, report


class PassageTests(unittest.TestCase):
    reference = dict(early='alpha beta', middle='gamma', final='delta', printed_last_claim='2')

    def test_whitespace_and_leading_zeroes(self):
        doc = html.fromstring('''<main><section itemprop="description">alpha
            beta gamma</section><section itemprop="claims">
            <div class="claim" num="002">delta</div></section></main>''')
        self.assertEqual(check(doc, self.reference),
                         dict(early=True, middle=True, final=True, last_label='match'))

    def test_earlier_claim_cannot_mask_truncation(self):
        doc = html.fromstring('''<main><section itemprop="description">gamma alpha beta</section>
            <section itemprop="claims"><div class="claim" num="1">delta</div>
            <div class="claim" num="3">other</div></section></main>''')
        result = check(doc, self.reference)
        self.assertFalse(result['middle'])
        self.assertFalse(result['final'])
        self.assertEqual(result['last_label'], 'review')

    def test_unstructured_match_stays_flagged(self):
        doc = html.fromstring('<section itemprop="description">alpha beta gamma delta</section>')
        result = check(doc, self.reference)
        self.assertTrue(result['final'])
        self.assertEqual(result['last_label'], 'no structured claims')

    @unittest.skipUnless(Path('runs/20261212T193126Z').is_dir(), 'requires local HTML and PDF snapshot')
    def test_reviewed_snapshot(self):
        with (EVIDENCE/'passage-results.csv').open() as stream:
            expected = list(csv.DictReader(stream))
        rows = report(Path('runs/20261212T193126Z'), EVIDENCE)
        self.assertEqual(len(rows), 24)
        self.assertEqual([{k:str(v) for k,v in row.items()} for row in rows], expected)
