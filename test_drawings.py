"""Synthetic layouts and sheet-header controls."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from detect import classify, parse_label
from drawings import inspect_scans


class SheetTests(unittest.TestCase):
    def test_header_styles(self):
        self.assertEqual(parse_label(b'Sheet 4 of 10'), [4, 10])
        self.assertEqual(parse_label(b'4 Sheets-Sheet 2'), [2, 4])
        self.assertEqual(parse_label(b'Sheet lof4'), [1, 4])
        self.assertIsNone(parse_label(b'Page 1 of 10'))

    def test_inconsistent_sequences(self):
        for labels in ([[1, 3], None, [3, 3]], [[2, 2], [1, 2]],
                       [[1, 2], [2, 3]], [[1, 2], [1, 2]], [[1, 2], None, [2, 2]]):
            self.assertTrue(classify(labels, [0]*len(labels), False)[1])

    def test_cover_and_front_matter(self):
        labels = [None, None, [1, 2], [2, 2], None]
        self.assertEqual(classify(labels, [10]*5, True), ([3, 4], ''))

    def test_no_drawing_is_uncertain(self):
        pages, warning = classify([None]*3, [15, 50, 42], True)
        self.assertEqual(pages, [])
        self.assertTrue(warning)

    def test_historical_candidates(self):
        pages, warning = classify([None]*3, [10, 20, 55], False)
        self.assertEqual(pages, [1, 2])
        self.assertTrue(warning)

    @patch('drawings.label', return_value=[1, 1])
    def test_sideways_pixels_unchanged(self, _):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'source.pbm'
            im = Image.new('1', (300, 200), 1)
            im.paste(0, (0, 0, 70, 20))
            im = im.transpose(Image.Transpose.ROTATE_90)
            im.save(path)
            dest = Path(tmp)/'out'
            record = inspect_scans([path], path, dest)['sheets'][0]
            with Image.open(dest/record['file']) as result:
                self.assertEqual(result.size, im.size)
                self.assertEqual(result.tobytes(), im.tobytes())

    def test_unreadable_leading_label_is_a_candidate_only(self):
        labels = [None, [2, 2], None]
        pages, warning = classify(labels, [15, 12, 53], False)
        self.assertEqual(pages, [1, 2])
        self.assertTrue(warning)
        self.assertIsNone(labels[0])
        self.assertEqual(classify(labels, [15, 12, 53], True)[0], [2])
        self.assertEqual(classify(labels, [50, 12, 53], False)[0], [2])

    def test_sparse_illustrated_cover(self):
        from detect import printed_cover
        with patch('detect.read_band', return_value=b'United States Patent [19]'):
            self.assertTrue(printed_cover(Image.new('1', (300, 400))))
        pages, warning = classify([None]*4, [10, 3, 4, 59], True)
        self.assertEqual(pages, [2, 3])
        self.assertTrue(warning)
