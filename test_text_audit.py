"""Synthetic structure tests and snapshot checks for directly reviewed labels."""
import unittest
from pathlib import Path

from lxml import html

from text_audit import audit, paragraph_labels


class TextAuditTests(unittest.TestCase):
    def test_numbered_list_and_wrapper(self):
        block = html.fromstring('''<section><para-num num="[0001]"></para-num>
            <ul><li num="0000"><ul><li num="0002">X</li></ul></li></ul>
            <para-num num="[0003]"></para-num></section>''')
        self.assertEqual(paragraph_labels(block), (['0001','0002','0003'], ['0002']))

    def test_list_alone_is_not_a_paragraph_sequence(self):
        self.assertEqual(paragraph_labels(html.fromstring('<ul><li num="1">X</li></ul>')), ([], []))

    def test_duplicate_and_empty_claims(self):
        doc = html.fromstring('''<section itemprop="claims"><span itemprop="count">2</span>
            <div itemprop="content"><div class="claim" num="1">1. X</div>
            <div class="claim" num="1">1. </div></div></section>''')
        self.assertIn('review claim sequence', audit(doc)['review'])
        self.assertIn('body', audit(doc)['review'])

    def test_missing_description(self):
        self.assertIn('check description', audit(html.fromstring('<html/>'))['review'])

    @unittest.skipUnless(Path('runs/20261212T193126Z').exists(), 'requires local pass one HTML')
    def test_reviewed_html(self):
        def record(key):
            path = Path('runs/20261212T193126Z')/key/'record.html'
            return audit(html.fromstring(path.read_bytes()))
        old = record('US20050000001A1')
        self.assertEqual((old['claim_blocks'], old['last_label']), (20, '00022'))
        self.assertIn('review claim sequence', old['review'])
        self.assertEqual(record('US20260050000A1')['list_candidates'], '0003')
        math = record('US20260100000')
        self.assertEqual(math['list_candidates'], '0081 0083 0088 0089 0096 0110')
        self.assertEqual(math['math'], 14)
