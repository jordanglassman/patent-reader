"""Mixed-library checks. Public source adapters are replayed without a network."""
import os
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from patent_reader import reprocess
from patent_reader.api import create_app
from patent_reader.cache import Cache, digest
from patent_reader.combined import CombinedReader
from patent_reader.bug_reports import Report
from patent_reader.replay import Snapshot


def client(reader):
    return TestClient(create_app(reader), base_url='http://localhost')


def test_combined_boundaries(tmp_path):
    reader = CombinedReader(Cache(tmp_path), fetch=Mock())
    provider = reader.international
    provider.client = Mock()
    provider.google = Mock()
    with pytest.raises(RuntimeError):
        create_app(reader, access=Mock())
    c = client(reader)
    for name in ('EP3785419', 'EP3785419A3', 'WO2020012442A3', 'CN109797436B',
                 'https://example.org/patent/EP3785419B1', 'WO2020012442A1?x=1'):
        assert c.post('/v1/documents', json={'identifier':name}).status_code == 422
    for name in ('EP3785419B1', 'WO2023108697A1', 'US12500000B2'):
        assert c.post('/v1/documents', json={'identifier':name, 'mode':'cached'}).status_code == 404
        assert Report(category='Other', description='Synthetic', edition=name).edition == name
    assert not reader.fetch.mock_calls and not provider.client.mock_calls and not provider.google.mock_calls


def test_live_miss_has_no_us_fallback(tmp_path):
    reader = CombinedReader(Cache(tmp_path), fetch=Mock())
    provider = reader.international
    provider.client = Mock(get=Mock(return_value=None))
    provider.google = Mock(page=Mock(return_value=None))
    c = client(reader)
    for value in ('EP3785419B1', 'WO2023108697A1'):
        res = c.post('/v1/documents', json={'identifier': value})
        assert res.status_code == 404 and res.json()['detail'] == 'Publication unavailable'
    assert not reader.fetch.mock_calls
    assert reader.cache.editions() == []


def test_offline_never_contacts_sources(tmp_path):
    reader = CombinedReader(Cache(tmp_path), offline=True, fetch=Mock())
    provider = reader.international
    provider.client = Mock()
    provider.google = Mock()
    c = client(reader)
    session = c.post('/v1/private').json()
    for name in ('EP3785419B1','WO2023108697A1','US12500000B2'):
        for mode in ('open','retry','refresh'):
            payload = dict(identifier=name, mode=mode)
            assert c.post('/v1/documents',json=payload).status_code == 404
            assert c.post('/v1/private/documents',json=payload,
                          headers={'X-Reader-Session':session['token']}).status_code == 404
    assert not reader.fetch.mock_calls and not provider.client.mock_calls and not provider.google.mock_calls


def test_mixed_sources_restart_and_private_switch(tmp_path):
    if not os.environ.get('WO') or not os.environ.get('EP'):
        pytest.skip('Set WO and EP for public snapshot replay')
    snapshots = Path(os.environ['WO'])
    ep = 'EP3785419B1'
    wo = 'WO2023108697A1'
    us = 'US12500000B2'
    cache = Cache(tmp_path)
    reader = CombinedReader(cache, fetch=Snapshot(Path('runs/20261212T193126Z'), Path('evidence/2026-12-12')))
    provider = reader.international
    provider.client = Mock(get=Mock(return_value=(Path(os.environ['EP'])/(ep+'.zip')).read_bytes()))
    provider.google = Mock(page=Mock(return_value=(snapshots/(wo+'.html')).read_bytes()),
                           pdf=Mock(return_value=(snapshots/(wo+'.pdf')).read_bytes()))
    c = client(reader)
    docs = {}
    for edition in (us, ep, wo):
        response = c.post('/v1/documents', json=dict(identifier=edition))
        assert response.status_code == 200, response.text[:120]
        doc = docs[edition] = response.json()
        assert doc['edition'] == edition and doc['status']['pdf'] == 'ready'
        for ref in (doc['text'], doc['pdf'], doc['drawings']['sheets'][0]):
            assert digest(c.get(ref['href']).content) == ref['sha256']
        if edition != us:
            assert reprocess.rebuild(reader,edition) == 'skipped'
    assert cache.editions() == sorted(docs)
    assert provider.client.get.call_count == provider.google.page.call_count == provider.google.pdf.call_count == 1
    offline = client(CombinedReader(Cache(tmp_path),offline=True))
    session = offline.post('/v1/private').json()
    headers = {'X-Reader-Session':session['token']}
    old = None
    for edition in (us,ep,wo,us):
        body = dict(identifier=edition)
        assert offline.post('/v1/documents',json=body).json()['revision'] == docs[edition]['revision']
        doc = offline.post('/v1/private/documents',json=body,headers=headers).json()
        if old:
            assert offline.get(old,headers=headers).status_code == 404
        old = doc['pdf']['href']
        assert old.startswith('/v1/private/')
        assert offline.get(old).status_code == 410
        assert digest(offline.get(old,headers=headers).content) == doc['pdf']['sha256']
