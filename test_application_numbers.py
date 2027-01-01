"""Synthetic filing boundaries and reviewed public serial pair."""
import json
from pathlib import Path
from build_application_index import build
from patent_reader.cache import Cache
from patent_reader.service import Reader
from test_api import LocalClient


def test_crosswalk_conflicts():
    html = b'<dd itemprop="publicationNumber">US1234567B2</dd><dd itemprop="applicationNumber">US18/123,456</dd>'
    assert build([('US1234567B2', html)]) == {'18/123,456': ['US1234567B2']}
    assert not build([('US1234567B2', html), ('US1234567B2', html.replace(b'123,456', b'123,457'))])
    index = json.loads(Path('web/src/applicationNumbers.json').read_text())
    assert index['18/680,514'] == ['US12530348B2', 'US20250370996A1']


def test_serial_only_matches_latest_exact_local_metadata(tmp_path):
    cache = Cache(tmp_path)
    client = LocalClient(Reader(cache, offline=True))
    def lookup(serial):
        return client.post('/v1/applications', json={'serial': serial})
    def publish(serial):
        cache.publish(dict(edition='US1234567B2', number='US1234567', metadata=dict(application_number=serial)))
    publish('US18/123,456')
    assert lookup('18/123,456').json() == ['US1234567B2']
    assert lookup('18123456').status_code == 422
    assert lookup('18/123,457').json() == []
    publish('US18/123,457')
    assert lookup('18/123,456').json() == []
    assert client.post('/v1/private/applications', json={'serial': '18/123,457'}).status_code in (404, 405)
