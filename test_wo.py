"""Offline adapter tests. WO and EP opt into replaying locally saved source files."""
import os
from pathlib import Path
from unittest.mock import Mock

from fastapi.testclient import TestClient
import httpx
import pytest

from epo_preview import load
from patent_reader import google_html, wo
from patent_reader.api import create_app
from patent_reader.cache import Cache
from patent_reader.epo_transport import Budget
from patent_reader.traffic import Limited
from wo_live import InternationalReader

NUMBER = 'WO2020012442'
EDITION = NUMBER + 'A1'


def test_input_and_pdf_boundaries(tmp_path):
    assert wo.key('wo 2020/012442') == NUMBER
    assert wo.key('https://patents.google.com/patent/WO2020012442A1/en?q=x') == EDITION
    for bad in ('WO2020012442A3', 'WO202001244', 'EP3820579A1', 'https://example.org/'+EDITION):
        with pytest.raises(ValueError):
            wo.key(bad)
    url = 'https://patentimages.storage.googleapis.com/aa/bb/cc/0123456789abcd/' + EDITION + '.pdf'
    assert wo.pdf_url(url, EDITION)
    client = wo.Client(Budget(tmp_path/'budget'), httpx.MockTransport(lambda r: pytest.fail()))
    for bad in (url+'?x', url.replace('https:', 'http:'), url.replace('A1', 'A2'),
                url.replace('googleapis.com', 'googleapis.com.example.org')):
        with pytest.raises(ValueError):
            client.pdf(bad, EDITION)


def test_wo_cooldown_survives_restart(tmp_path):
    requests = []
    def reply(req):
        requests.append(req)
        return httpx.Response(429, headers={'Retry-After': '120'})
    for _ in range(2):
        client = wo.Client(Budget(tmp_path/'budget'), httpx.MockTransport(reply))
        with pytest.raises(Limited):
            client.page(NUMBER)
    assert len(requests) == 1
    assert str(requests[0].url) == 'https://patents.google.com/patent/'+NUMBER+'/en'
    assert not {'authorization', 'cookie'}.intersection(requests[0].headers)


@pytest.fixture
def saved():
    if not os.environ.get('WO'):
        pytest.skip('Set WO for local source replay')
    return Path(os.environ['WO'])


@pytest.mark.parametrize('stem,count', [('WO2003079141A2', 10), ('WO2019209925', 26),
                                        (NUMBER, 20), ('WO2021008425', 26),
                                        ('WO2022056845', 49), ('WO2024072964', 26)])
def test_saved_publications(saved, stem, count):
    raw = (saved/(stem+'.html')).read_bytes()
    pdf = (saved/(stem+'.pdf')).read_bytes()
    edition, meta, target = wo.inspect(raw, stem)
    assert target and wo.verified(pdf, edition, meta['publication_date'])
    assert not wo.verified(pdf, edition, '2000-01-01')
    assert not wo.verified(pdf[:100], edition, meta['publication_date'])
    with pytest.raises(ValueError):
        wo.inspect(raw, stem[:12]+('A2' if edition.endswith('A1') else 'A1'))
    doc = google_html.normalize(raw, edition, international=True)
    claims = [n for section in doc.sections for n in section.walk('claim')]
    assert len(claims) == count
    assert claims[0].content().strip().startswith('1.')
    if stem == 'WO2021008425':
        assert meta['wo_translation'] == 'Chinese'
        assert '一种系统启动方法' not in claims[0].content()
    if stem == 'WO2019209925':
        assert 'claim_sequence_conflict' in {d.code for d in doc.diagnostics}


def test_ep_reference_conflict_cache_and_partial_pdf(saved, tmp_path):
    if not os.environ.get('EP'):
        pytest.skip('Set EP for the linked EPO source')
    cache = Cache(tmp_path)
    ep = 'EP3820579A1'
    load(cache, Path(os.environ['EP']), ep)
    source = ep + '@' + cache.find(ep)['revision']
    raw = (saved/(NUMBER+'.html')).read_bytes()
    provider = Mock()
    reader = InternationalReader(cache, Mock(), provider)
    c = TestClient(create_app(reader, session_tick=lambda: None), base_url='http://localhost')
    def open_link(number=NUMBER, ref=source):
        return c.post('/v1/documents', json={'identifier': number, 'related_ep': ref})
    assert open_link(ref=ep+'@'+'0'*64).status_code == 422
    assert open_link('WO2020012443').status_code == 422
    provider.page.assert_not_called()
    for changed in (raw.replace(b'PCT/IB2019/055977', b'PCT/IB2019/055978'),
                    raw.replace(b'2020-01-16', b'2020-01-17')):
        provider.page.return_value = changed
        assert open_link().status_code == 502
        assert not cache.find(NUMBER)
    provider.pdf.assert_not_called()
    provider.page.return_value = raw
    provider.pdf.side_effect = Limited(60)
    result = open_link().json()
    assert result['errors']['pdf'] == 'wo_limited'
    assert 'wo_ocr' in cache.find(NUMBER)['text']['warnings']
    provider.reset_mock()
    assert reader.open(EDITION)['revision'] == result['revision']
    assert open_link().json()['revision'] == result['revision']
    provider.page.assert_not_called()
    provider.pdf.side_effect = None
    provider.pdf.return_value = (saved/(NUMBER+'.pdf')).read_bytes()
    upgraded = reader.open(EDITION, 'retry')
    assert upgraded['status']['pdf'] == 'ready'
    assert len(upgraded['drawings']['sheets']) == 5
    provider.pdf.return_value = b'damaged'
    assert reader.open(EDITION, 'refresh')['revision'] == upgraded['revision']
    assert cache.find(EDITION, result['revision'])


def test_synthetic_metadata_only_and_conflicting_identity(tmp_path):
    raw = b"""<article><meta itemprop="kindCode" content="A1">
    <meta itemprop="numberWithoutCodes" content="2000000000">
    <dd itemprop="publicationNumber">WO2000000000A1</dd><dd itemprop="countryCode">WO</dd>
    <dd itemprop="applicationNumber">synthetic</dd>
    <dd><time itemprop="publicationDate" datetime="2000-02-02">2000-02-02</time></dd></article>"""
    provider = Mock()
    provider.page.return_value = raw
    record = wo.retrieve(Cache(tmp_path), provider, 'WO2000000000')
    assert not {'pdf', 'drawings', 'text'}.intersection(record)
    provider.pdf.assert_not_called()
    for changed in (raw.replace(b'>WO<', b'>EP<'), raw.replace(b'"A1"', b'"A2"'),
                    raw.replace(b'2000-02-02', b'2001-02-02'), raw + raw, b'<html>'):
        with pytest.raises(ValueError):
            wo.inspect(changed, 'WO2000000000')


def test_synthetic_unreviewed_cover_checks_kind_and_date(monkeypatch):
    run = Mock()
    monkeypatch.setattr(wo.subprocess, 'run', run)
    data = b'%PDF-synthetic%%EOF'
    run.return_value.stdout = b'WO 2000/000000 A2 (02.02.2000)'
    assert wo.verified(data, 'WO2000000000A2', '2000-02-02')
    assert not wo.verified(data, 'WO2000000000A1', '2000-02-02')
    assert not wo.verified(data, 'WO2000000000A2', '2000-02-03')
    run.return_value.stdout = b'WO 2000/000000 A2'
    assert not wo.verified(data, 'WO2000000000A2', '2000-02-02')
