"""Synthetic XML structures and opt-in local copies of publicly hosted samples."""
import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from lxml import etree

from xml_probe import associated, comparison, locate, read_record, request

# Synthetic structural control only. No patent wording.
SKELETON = b"""<?xml version="1.0"?>
<!DOCTYPE us-patent-grant SYSTEM "ignored.dtd">
<us-patent-grant><us-bibliographic-data-grant><publication-reference>
<document-id><country>US</country><doc-number>08672134</doc-number><kind>B2</kind>
</document-id></publication-reference></us-bibliographic-data-grant></us-patent-grant>
"""
SAMPLES = Path('runs/xml')


class XmlProbeTests(unittest.TestCase):
    def test_multi_record_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'test.zip'
            with zipfile.ZipFile(path, 'w') as z:
                z.writestr('full.xml', SKELETON.replace(b'B2', b'B1') + SKELETON)
            self.assertEqual(locate(path, 'US8672134B2')[0], SKELETON)
            with self.assertRaises(ValueError):
                locate(path, 'US8672134A1')

    def test_reject_shell_entity_and_truncation(self):
        for data in [b'<html/>', SKELETON[:-10], SKELETON.replace(b'<country>US',b'<country>XX'),
                     SKELETON.replace(b'SYSTEM "ignored.dtd"', b'[<!ENTITY x "sample">]')]:
            with self.assertRaises((ValueError, etree.XMLSyntaxError)):
                read_record(data)

    @patch('xml_probe.ODP_ENABLED', True)
    @patch('xml_probe.requests.get')
    def test_key_stays_on_official_api(self, get):
        with self.assertRaises(ValueError):
            request('https://other.invalid/api/document', 'synthetic', None)
        get.assert_not_called()

    @patch('xml_probe.request')
    def test_wrong_document_is_not_saved(self, fetch):
        fetch.side_effect = [json.dumps({'patentFileWrapperDataBag': [
            {'applicationNumberText':'12936568',
             'grantDocumentMetaData':{'documentUrl':'https://api.uspto.gov/api/test'}}]}),
            SKELETON.replace(b'B2', b'B1')]
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                associated('US8672134B2', None, Path(tmp))
            self.assertFalse(list(Path(tmp).glob('*.xml')))

    @unittest.skipUnless((SAMPLES/'ipg08672134.xml').exists(), 'requires local XML samples')
    def test_sample_comparison(self):
        sources = [json.loads(line) for line in Path('evidence/xml/sources.jsonl').read_text().splitlines()]
        hashes = {r['sha256'] for r in sources}
        expected = json.loads(Path('evidence/xml/comparison.json').read_text())
        for name, report in zip(['ipa20180000016.xml','ipg08672134.xml'],expected,strict=True):
            raw = (SAMPLES/name).read_bytes()
            edition, root = read_record(raw)
            html = (SAMPLES/edition/'record.html').read_bytes()
            for data in (raw, html, (SAMPLES/edition/'uspto.pdf').read_bytes()):
                self.assertIn(hashlib.sha256(data).hexdigest(), hashes)
            self.assertEqual(comparison(root, html), report)
            if edition == 'US8672134B2':
                # Original text only. Correction certificate is on PDF page 20.
                self.assertIn(b'slidably mounted in the,', raw)
                self.assertIn(b'slidably mounted in the,', html)
            else:
                self.assertIn(b'NH<sub>4</sub><sup>+</sup>', raw)
                self.assertIn(b'NH<sub>4</sub> <sup>+</sup>', html)


class InteractiveProbeTests(unittest.TestCase):
    @patch('xml_probe.ODP_ENABLED', True)
    @patch('xml_probe.requests.get')
    def test_access_denied_stops_without_logging_key(self, get):
        from authenticated_probe import run
        response = get.return_value.__enter__.return_value
        response.status_code = 401
        response.iter_content.return_value = [b'unauthorized']
        with tempfile.TemporaryDirectory() as tmp, patch('builtins.print', wraps=print):
            run(Path(tmp), 'synthetic-secret')
            self.assertEqual(get.call_count, 1)
            self.assertFalse(get.call_args.kwargs['allow_redirects'])
            for file in Path(tmp).iterdir():
                self.assertNotIn('synthetic-secret', file.read_text())

    @patch('xml_probe.requests.get')
    def test_default_rejects_live_access_even_with_key(self, get):
        with self.assertRaises(PermissionError):
            request('https://api.uspto.gov/api/test', 'synthetic', None)
        get.assert_not_called()
