"""Synthetic publications and offline requests only."""
import asyncio
import json
from threading import Event
from unittest.mock import Mock

from fastapi import HTTPException
import pytest

from patent_reader.api import progressive_open
from patent_reader.service import early_text
from test_api import LocalClient, reader, synthetic
from test_odp_hosted import pilot
from test_odp_fallback import reader as fallback, failure, simulate

ED = 'US1234567B2'
ACCEPT = {'Accept': 'application/x-ndjson'}


def test_first_frame_precedes_pdf_and_cache_publication(reader):
    release = Event()

    def gated(key, kind):
        if kind == 'pdf':
            assert release.wait(5)
        return synthetic(key, kind)

    reader.fetch = Mock(side_effect=gated)

    async def check():
        response = await progressive_open(lambda: reader.open(ED))
        frames = response.body_iterator
        try:
            first = json.loads(await anext(frames))
            assert first['tree']['edition'] == ED
            assert 'manifest' not in first
            assert reader.cache.find(ED) is None
        finally:
            release.set()
        final = json.loads(await anext(frames))['manifest']
        assert final['complete']
        assert first['preview']['sha256'] == final['text']['sha256']
        assert json.loads(reader.cache.read(final['text']['sha256'])) == first['tree']
        with pytest.raises(StopAsyncIteration):
            await anext(frames)

    asyncio.run(check())
    assert reader.fetch.call_count == 2
    cached = LocalClient(reader).post('/v1/documents', json=dict(identifier=ED), headers=ACCEPT)
    assert cached.json()['edition'] == ED and reader.fetch.call_count == 2


def test_preview_does_not_change_final_revision(reader, tmp_path):
    from patent_reader.cache import Cache
    from patent_reader.service import Reader

    expected = Reader(Cache(tmp_path/'control'), synthetic).open(ED)
    api = LocalClient(reader)
    response = api.post('/v1/documents', json=dict(identifier=ED), headers=ACCEPT)
    assert 'no-store' in response.headers['cache-control']
    frames = [json.loads(line) for line in response.iter_lines()]
    assert len(frames) == 2
    assert frames[1]['manifest']['revision'] == expected['revision']
    assert api.post('/v1/documents', json=dict(identifier='EP1234567'), headers=ACCEPT).status_code == 422


def test_fallback_and_rejected_identity_never_preview(fallback):
    emit = Mock()
    token = early_text.set(emit)
    try:
        simulate(fallback, failure(404))
        assert 'xml' in fallback.open(ED)
        simulate(fallback, synthetic('US1234568B2', 'html').data)
        assert 'html' in fallback.open(ED, 'refresh')['errors']
        emit.assert_not_called()
    finally:
        early_text.reset(token)


def test_private_preview_and_storage_isolation(reader):
    api = LocalClient(reader)
    token = api.post('/v1/private').json()['token']
    response = api.post('/v1/private/documents', json=dict(identifier=ED),
                        headers={**ACCEPT, 'x-reader-session': token})
    first, last = map(json.loads, response.iter_lines())
    assert first['tree']['edition'] == ED
    assert last['manifest']['text']['href'].startswith('/v1/private/')
    assert reader.cache.find(ED) is None


def test_error_after_preview_is_sanitized(reader):
    def fail(key, kind):
        if kind == 'pdf':
            raise HTTPException(429, 'do not disclose')
        return synthetic(key, kind)

    reader.fetch = fail
    response = LocalClient(reader).post('/v1/documents', json=dict(identifier=ED), headers=ACCEPT)
    assert 'do not disclose' not in response.text
    assert json.loads(response.text.splitlines()[-1]) == {'error': 429}
    assert reader.cache.find(ED) is None


@pytest.mark.parametrize('change', ['wrong_id', 'no_date', 'missing_claims'])
def test_do_not_stream_unverified_or_incomplete_sources(reader, change):
    def fetch(key, kind):
        result = synthetic(key, kind)
        if kind == 'pdf':
            return result
        data = result.data
        if change == 'wrong_id':
            data = data.replace(ED.encode(), b'US1234568B2')
        elif change == 'no_date':
            data = data.replace(b'2020-01-02', b'')
        else:
            data = data.split(b'<section itemprop="claims">')[0] + b'</article>'
        return type(result)(data, result.url, result.at)

    reader.fetch = fetch
    result = LocalClient(reader).post('/v1/documents', json=dict(identifier=ED), headers=ACCEPT)
    assert result.headers['content-type'] == 'application/json'
    assert result.json()['edition'] == ED


def test_admitted_stream_uses_one_open_and_two_fetches(pilot):
    reader, operator, browser, store = pilot
    assert operator.post('/admin/odp', json=dict(action='enable', revision=0)).status_code == 204
    reader.fetch = Mock(side_effect=synthetic)
    response = browser.post('/v1/documents', json=dict(identifier=ED), headers=ACCEPT)
    first, last = map(json.loads, response.iter_lines())
    assert 'no-store' in response.headers['cache-control']
    assert first['tree']['edition'] == last['manifest']['edition'] == ED
    assert len(store.traffic.opens.events) == 1 and len(store.traffic.fetches.events) == 2
    assert reader.provider.snapshot()['counts'] == {}
    assert reader.fetch.call_count == 2
