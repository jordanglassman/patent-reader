"""Synthetic markup only. No patent text or coordinates used as ground truth."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from probe import normalize, parse, fetch
from inspect_run import structure
from sheets import render


class ProbeTests(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(normalize('US 1,000,000'), 'US1000000')
        self.assertEqual(normalize('2002/0000001'), 'US20020000001')
        self.assertEqual(normalize('https://patents.google.com/patent/US1A/en'), 'US1A')

    def test_ambiguous_and_invalid(self):
        for value in ['12/345,678', 'US', '2002/1', 'US123456789', 'https://other/patent/US1A']:
            with self.assertRaises(ValueError):
                normalize(value)

    def test_external_asset(self):
        with self.assertRaises(ValueError):
            fetch(None, 'asset', 'https://patentimages.storage.googleapis.com.invalid/file')

    def test_wrong_record(self):
        for data in [b'<html>Error</html>', b'<dd itemprop="publicationNumber">US1A</dd>']:
            with self.assertRaises(ValueError):
                parse(data, 'US1000000A')

    def test_partial(self):
        doc, _ = parse(b'<dd itemprop="publicationNumber">US1A</dd>', 'US1')
        self.assertEqual(structure(doc)['claims'], 0)

    def test_claim_count_discrepancy(self):
        doc, _ = parse(b"""<dd itemprop="publicationNumber">US1A</dd>
            <section itemprop="claims"><span itemprop="count">2</span>
            <div itemprop="content"><div class="claim" num="1">X</div></div></section>""", 'US1')
        data = structure(doc)
        self.assertEqual((data['declared'], data['numbered']), ('2', 1))

    def test_unverified_pdf(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'test.pdf'
            path.write_bytes(b'bad')
            with self.assertRaises(ValueError):
                render(path, 'incorrect', [1], Path(folder))

    def test_denial_stops_remaining_images(self):
        from unittest.mock import patch
        from probe import collect
        data = b"""<dd itemprop="publicationNumber">US1A</dd>
            <meta itemprop="full" content="one"><meta itemprop="full" content="two">"""
        with TemporaryDirectory() as folder, patch('probe.fetch', side_effect=[None, data, 403]) as request:
            collect(Path(folder) / 'record', 'US1A')
            self.assertEqual(request.call_count, 3)

    def test_public_requests_ignore_saved_login(self):
        import requests
        from unittest.mock import patch
        from probe import anonymous
        with patch('requests.sessions.get_netrc_auth', return_value=('test', 'synthetic')) as lookup:
            with requests.Session() as session:
                prepared = session.prepare_request(requests.Request(
                    'GET', 'https://image-ppubs.uspto.gov/', auth=anonymous))
            lookup.assert_not_called()
            self.assertNotIn('Authorization', prepared.headers)
