"""Checks against the unchanged USPTO snapshot when present."""
import json
import tempfile
import unittest
from pathlib import Path

from drawings import extract


class PublishedSheets(unittest.TestCase):
    @unittest.skipUnless(Path('runs/holdout50').exists(), 'requires local holdout PDFs')
    def test_historical_ranges(self):
        hashes = {r['key']: r['sha256'] for r in map(json.loads, Path(
            'evidence/holdout50/requests.jsonl').read_text().splitlines())}
        for key, expected in [('US334744', [1, 2]), ('US1965530', [1, 2]),
                              ('US3739959', [2, 3]), ('US4941077', [2])]:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as tmp:
                result = extract(Path('runs/holdout50') / key / 'uspto.pdf', Path(tmp)/'out')
                self.assertEqual(result['pdf_sha256'], hashes[key])
                self.assertEqual([s['page'] for s in result['sheets']], expected)
                if any(s['printed'] is None for s in result['sheets']):
                    self.assertTrue(result['warning'])
