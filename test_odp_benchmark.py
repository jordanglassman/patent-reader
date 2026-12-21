"""No live requests. Saved study cases and simulated provider responses."""
import json
from pathlib import Path

import httpx
import pytest
from lxml import etree

import odp_benchmark as b
from redbook_replay import BASE, STUDY, checked

KEY = 'synthetic-local-credential'


def panel():
    if not (BASE/'level1c-manifest.json').exists():
        pytest.skip('Local study absent')
    return b.plan()


def test_balance():
    cases = panel()
    assert len(set(s.edition for _, s, _ in cases)) == 36
    assert sum(bool(s.xml_digest) for _, s, _ in cases) == 20
    for group in b.GROUPS:
        assert sum(order[0]=='odp' for name, _, order in cases if group==name) == 3


def rows(path: Path):
    log, = path.iterdir()
    assert log.stat().st_mode & 0o077 == 0
    text = log.read_text()
    assert KEY not in text and 'https://' not in text
    return [json.loads(line) for line in text.splitlines()]


def test_saved_pair(monkeypatch, tmp_path):
    cases = [x for x in panel() if x[1].edition in ('US12500000B2','US4000000A')]
    cases[1] = (*cases[1][:2], ('html', 'odp'))
    samples = {s.edition:s for _,s,_ in cases}
    grant = samples['US12500000B2']
    xml = checked(STUDY/(grant.edition+'.xml'), grant.xml_digest)
    serial = etree.fromstring(xml).findtext('./*/application-reference/document-id/doc-number')

    def mock(request):
        record = dict(applicationNumberText=serial)
        if request.url.path.endswith('/search'):
            if request.url.params['q'].endswith(':4000000'):
                return httpx.Response(404)
            record['applicationMetaData'] = dict(patentNumber='12500000',grantDate=grant.date)
        elif request.url.path.endswith('/associated-documents'):
            record['grantDocumentMetaData'] = dict(fileLocationURI='https://api.uspto.gov/api/mock')
        else:
            return httpx.Response(200, content=xml)
        return httpx.Response(200,json=dict(patentFileWrapperDataBag=[record]))

    def fetch(key, kind):
        s = samples[key]
        data = s.pdf() if kind=='pdf' else checked(s.html,s.html_digest)
        return b.sources.Download(data, 'https://example.invalid/'+KEY, 'fixture')

    monkeypatch.setattr(b, 'HOME', tmp_path)
    monkeypatch.setattr(b.sources, 'download', fetch)
    b.run(b.TimedProvider(KEY, transport=httpx.MockTransport(mock)), cases)
    results = rows(tmp_path)
    assert len(results)==8
    assert results[0]['xml_match'] and results[0]['odp_calls']==3
    assert results[6]['errors']['odp']=='no_xml'
    assert all(r['identity_ok'] for r in results)
    for cold, warm in zip(results[::2], results[1::2]):
        assert cold['revision']==warm['revision']
        assert cold['public'] and not warm['public'] and not warm['odp_calls']


@pytest.mark.parametrize('origin', ['odp', 'public'])
def test_pause_and_partial_results(monkeypatch, tmp_path, origin):
    sample = b.Sample('US1234567B2','2020-01-02',tmp_path,'','',None,'synthetic')
    monkeypatch.setattr(b, 'HOME', tmp_path)

    def fetch(key, kind):
        if origin=='public':
            httpx.Response(429,request=httpx.Request('GET','https://example.invalid/'+KEY)).raise_for_status()
        raise ValueError(KEY)

    monkeypatch.setattr(b.sources, 'download', fetch)
    transport = httpx.MockTransport(lambda r:httpx.Response(429 if origin=='odp' else 404))
    b_provider = b.TimedProvider(KEY,transport=transport)
    with pytest.raises(SystemExit,match='429'):
        b.run(b_provider,[('synthetic',sample,('odp','html'))])
    row, = rows(tmp_path)
    assert row['pause'].endswith('429') and row['error']=='Unresolved'
