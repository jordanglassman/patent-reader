"""Offline transport checks. Publication content and ticket values here are synthetic."""
import asyncio
import gzip
import json
import zlib
from hashlib import sha256

import pytest
from fastapi import Request

from patent_reader.text_encoding import PreviewGzip, accepts_gzip, text_response
from test_api import LocalClient, reader

ED = 'US1234567B2'


@pytest.mark.parametrize('header,allowed', [
    ('br, GZip; q=0.5', True), ('gzip;q=1.000, deflate', True),
    ('br, gzip;q=0, *;q=1', False), ('gzip; q=0.000', False),
    ('identity', False), ('xgzip', False), ('', False), ('gzip;q=bogus', False),
])
def test_negotiation(header, allowed):
    request = Request({'type': 'http', 'headers': [(b'accept-encoding', header.encode())]})
    assert accepts_gzip(request) is allowed
    assert 'content-encoding' not in text_response(request, b'{}').headers


@pytest.mark.parametrize('offer', [True, False])
def test_frames_visible_without_buffering_or_compressing_ticket(offer):
    preview = ('{"tree":"' + 'Δ' * 50000 + '"}\n').encode()
    ticket = b'{"verifiedPdf":{"ticket":"' + b'x' * 43 + b'"}}\n'
    last = b'{"manifest":{}}\n' if offer else b'{"error":503}\n'
    encoder = PreviewGzip()
    decoder = zlib.decompressobj(31)
    wire = encoder.preview(preview)
    assert len(wire) < len(preview) // 10
    assert decoder.decompress(wire) == preview and not decoder.eof
    if offer:
        chunk = encoder.store(ticket)
        assert ticket in chunk
        assert decoder.decompress(chunk) == ticket and not decoder.eof
        wire += chunk
    end = encoder.store(last, final=True)
    assert decoder.decompress(end) == last and decoder.eof
    assert gzip.decompress(wire + end) == preview + (ticket if offer else b'') + last


@pytest.mark.parametrize('private', [True, False])
def test_only_text_compressed_and_hash_preserved(reader, private):
    client = LocalClient(reader)
    prefix = '/v1/private' if private else '/v1'
    headers = {'Accept-Encoding': 'gzip', 'Accept': 'application/x-ndjson'}
    if private:
        session = client.post('/v1/private')
        assert 'content-encoding' not in session.headers
        headers['X-Reader-Session'] = session.json()['token']
    opened = client.post(prefix + '/documents', headers=headers, json={'identifier': ED})
    assert opened.headers['content-encoding'] == 'gzip'
    assert 'accept-encoding' in opened.headers['vary'].lower()
    first, last = [json.loads(line) for line in opened.iter_lines()]
    manifest = last['manifest']

    def get(asset, encoding='gzip'):
        return asyncio.run(client.send('GET', asset, headers={**headers, 'Accept-Encoding': encoding}))

    ref = manifest['text']
    plain = get(ref['href'], 'br, gzip;q=0')
    encoded = get(ref['href'])
    assert 'content-encoding' not in plain.headers
    assert encoded.headers['content-encoding'] == 'gzip'
    for response in [encoded, plain]:
        assert 'accept-encoding' in response.headers['vary'].lower()
        assert 'no-store' in response.headers['cache-control']
        assert sha256(response.content).hexdigest() == ref['sha256']
        assert response.json() == first['tree']
    assert int(encoded.headers['content-length']) < len(plain.content)
    for path in [manifest['pdf']['href'], ref['href'].removesuffix('text') + 'sheet-2']:
        response = get(path)
        assert response.status_code == 200 and 'content-encoding' not in response.headers
    if private:
        assert reader.cache.find(ED) is None
        assert client.get(ref['href']).status_code == 410


def test_identity_stream_still_works(reader):
    response = LocalClient(reader).post('/v1/documents', json={'identifier': ED},
        headers={'Accept': 'application/x-ndjson', 'Accept-Encoding': 'identity'})
    assert 'content-encoding' not in response.headers
    assert [list(json.loads(line)) for line in response.iter_lines()] == [['preview', 'tree'], ['manifest']]
