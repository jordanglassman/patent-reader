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


class SyntheticBatchTests(unittest.TestCase):
    def test_empty_header_preserves_page_positions(self):
        from drawings import batch_headers
        bands = [Image.new('1', (40, 10), 1) for _ in range(3)]
        with patch('drawings.subprocess.run') as run:
            run.return_value.stdout = b'Sheet 1 of 2\n\f\fSheet 2 of 2\n'
            self.assertEqual(batch_headers(bands), [[1, 2], None, [2, 2]])
            run.assert_called_once()

    def test_ambiguous_output_or_failure_rechecks_every_header(self):
        from drawings import batch_headers
        bands = [Image.new('1', (40, 10), 1) for _ in range(2)]
        for failure in (None, OSError):
            with patch('drawings.subprocess.run', side_effect=failure) as run, \
                    patch('drawings.read_band', side_effect=[b'', b'Sheet 1 of 1']) as single:
                run.return_value.stdout = b'Sheet 1 of 1'
                self.assertEqual(batch_headers(bands), [None, [1, 1]])
                self.assertEqual(single.call_count, 2)

    def test_skipped_pages_and_batch_boundary(self):
        from drawings import sheet_labels
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.pbm'
            band = Image.new('1', (100, 120), 1)
            band.save(path)
            expected = [[i + 1, 13] for i in range(13)]
            with patch('drawings.header_band', side_effect=[band]*12 + [None, band, None]), \
                    patch('drawings.batch_headers', side_effect=[expected[:12], expected[12:]]):
                self.assertEqual(sheet_labels([path]*15), expected[:12] + [None, expected[12], None])

    def test_complete_sequence_skips_density(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'test.pbm'
            Image.new('1', (100, 120), 1).save(path)
            with patch('drawings.sheet_labels', return_value=[None, [1, 1], None, None]), \
                    patch('drawings.density', side_effect=AssertionError):
                result = inspect_scans([path]*4, path, Path(tmp)/'out')
                self.assertEqual([s['page'] for s in result['sheets']], [2])
