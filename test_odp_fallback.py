"""No network. Synthetic failures and a separate digest-verified saved grant."""
import json
from unittest.mock import Mock

import httpx
import pytest

from patent_reader import odp_local as odp
from odp_fallback import FallbackReader, cooldown
from patent_reader import sources
from patent_reader.cache import Cache
from patent_reader.private import PrivateReader
from patent_reader.service import Unresolved
from test_api import synthetic
from test_odp_local import ED, KEY, provider


def failure(status):
    req = httpx.Request('GET','https://example.invalid/')
    return httpx.HTTPStatusError('blocked', request=req,
                                 response=httpx.Response(status, request=req))


@pytest.fixture
def reader(tmp_path, monkeypatch):
    monkeypatch.setattr(odp.time, 'sleep', lambda _: None)
    monkeypatch.setattr(sources, 'verify_pdf', lambda data, key, publication_date=None: data.decode())
    monkeypatch.setattr(sources, 'sheets', lambda *a, **kw: ([dict(data=b'x',page=2,printed=[1,1])], '', False))
    instance = FallbackReader(Cache(tmp_path), provider())
    instance.fetch = Mock(side_effect=synthetic)
    return instance


def simulate(reader, outcome):
    def fetch(key, kind):
        if kind == 'pdf':
            return synthetic(key, kind)
        if isinstance(outcome, Exception):
            raise outcome
        return sources.Download(outcome, 'https://example.invalid/', 'fixture')
    reader.fetch = Mock(side_effect=fetch)


def test_primary_cache_and_private_are_anonymous(reader):
    with pytest.raises(LookupError):
        reader.open(ED,'cached')
    assert not reader.fetch.called
    result = reader.open(ED)
    assert result['complete'] and 'html' in result and 'xml' not in result
    simulate(reader, failure(403))
    assert reader.open(ED)['revision']==result['revision']
    assert not reader.fetch.called
    assert 'text' not in PrivateReader(reader).open(ED)
    assert reader.provider.calls==0


@pytest.mark.parametrize('outcome', [
    failure(403), failure(404), failure(429), failure(503), httpx.ReadTimeout('timeout'),
    b'<html>challenge</html>', b'', synthetic(ED,'html').data.split(b'<section itemprop="claims"')[0],
    synthetic(ED,'html').data.replace(b'class="claim"', b'class="unknown"'),
])
def test_automatic_switch_and_recovery(reader, outcome):
    simulate(reader, outcome)
    result = reader.open(ED)
    assert result['complete'] and result['errors']=={}
    assert result['text']['version'].endswith(':google-fallback')
    assert 'html' not in result and 'xml' in result
    assert sorted(c.args[1] for c in reader.fetch.call_args_list)==['html','pdf']
    assert reader.provider.calls==4
    again = FallbackReader(reader.cache, provider())
    again.fetch = Mock(side_effect=synthetic)
    assert again.open('1,234,567')['revision']==result['revision']
    assert again.open(ED,'cached')['revision']==result['revision']
    assert not again.fetch.called
    restored = again.open(ED,'refresh')
    assert 'html' in restored and 'xml' not in restored and again.provider.calls==0
    assert reader.cache.find(ED,result['revision'])['xml']==result['xml']


def test_no_switch_for_formatting_or_pdf_errors(reader):
    def fetch(key, kind):
        if kind=='pdf':
            raise failure(503)
        data=synthetic(key,kind).data.replace(b'>B<',b'><unknown>B</unknown><')
        return sources.Download(data,'https://example.invalid/','fixture')
    reader.fetch=fetch
    result=reader.open(ED)
    assert result['status']['pdf']=='missing' and result['status']['text']=='review'
    assert reader.provider.calls==0


def test_wrong_google_edition_never_substituted(reader):
    simulate(reader,synthetic('US1234568B2','html').data)
    with pytest.raises(Unresolved):
        reader.open(ED)
    assert reader.provider.calls==0 and reader.cache.find(ED) is None


def test_no_date_conflict_or_bad_refresh(reader):
    first=reader.open(ED)
    simulate(reader,synthetic(ED,'html').data.replace(b'2020-01-02',b'2020-01-03'))
    assert reader.open(ED,'refresh')['revision']==first['revision']
    assert reader.provider.calls==0
    simulate(reader,failure(404))
    reader.provider=provider(lambda r:httpx.Response(429))
    result=reader.open(ED,'refresh')
    assert result['revision']==first['revision'] and result['errors']['odp']=='unavailable'
    assert reader.provider.calls==1


def test_both_down_preserve_pdf_and_retry(reader):
    simulate(reader,failure(429))
    reader.provider=provider(lambda r:httpx.Response(404))
    partial=reader.open(ED)
    assert partial['errors']['odp']=='no_xml' and 'pdf' in partial and 'text' not in partial
    reader.provider=provider()
    success=reader.open(ED,'retry')
    assert success['complete'] and 'xml' in success
    assert sum(c.args[1]=='html' for c in reader.fetch.call_args_list)==1
    assert cooldown(httpx.Response(429,headers={'Retry-After':'180'}))==180


def test_double_failure_and_offline(reader):
    reader.offline=True
    with pytest.raises(LookupError):
        reader.open(ED)
    assert reader.provider.calls==0 and not reader.fetch.called
    reader.offline=False
    reader.fetch=Mock(side_effect=httpx.ReadTimeout(KEY))
    reader.provider=provider(lambda r:httpx.Response(503))
    with pytest.raises(Unresolved) as caught:
        reader.open(ED)
    assert KEY not in str(caught.value)
    assert reader.cache.find(ED) is None


def test_saved_grant_during_block(tmp_path):
    from redbook_replay import BASE, samples
    from lxml import etree
    from redbook_replay import STUDY, checked

    if not (BASE/'level1c-manifest.json').exists():
        pytest.skip('Saved study absent')
    sample = next(s for s in samples() if s.edition=='US12500000B2')
    raw = checked(STUDY/(sample.edition+'.xml'),sample.xml_digest)
    serial = etree.fromstring(raw).findtext('./*/application-reference/document-id/doc-number')
    def handler(req):
        record = dict(applicationNumberText=serial)
        if req.url.path.endswith('/search'):
            record['applicationMetaData']=dict(patentNumber='12500000',grantDate=sample.date)
        elif req.url.path.endswith('/associated-documents'):
            record['grantDocumentMetaData']=dict(fileLocationURI=odp.APPS+'file')
        else:
            return httpx.Response(200,content=raw)
        return httpx.Response(200,json=dict(patentFileWrapperDataBag=[record]))
    instance=FallbackReader(Cache(tmp_path),provider(handler))
    def fetch(key,kind):
        if kind=='html':
            raise failure(403)
        return sources.Download(sample.pdf(),'https://example.invalid/','fixture')
    instance.fetch=Mock(side_effect=fetch)
    from unittest.mock import patch
    with patch.object(sources, 'sheets', wraps=sources.sheets) as extract:
        record=instance.open('12,500,000')
    extract.assert_called_once()
    assert record['complete'] and record['edition']==sample.edition
    assert record['pdf']['sha256']==sample.pdf_digest and record['xml']['sha256']==sample.xml_digest
    assert instance.cache.read(record['text']['sha256']).decode()==sample.document().serialize()
    assert len(record['drawings']['sheets'])==11 and instance.fetch.call_count==2
    assert KEY not in json.dumps(record)


@pytest.mark.parametrize('blocked', [True,False])
def test_only_pdf_retry_does_not_repeat_text_lookup(reader, blocked):
    def fetch(key,kind):
        if kind=='pdf' or blocked:
            raise failure(403)
        return synthetic(key,kind)
    reader.fetch=fetch
    first=reader.open(ED)
    assert 'pdf' not in first and 'text' in first
    calls=reader.provider.calls
    reader.fetch=Mock(side_effect=synthetic)
    charge = Mock()
    result = reader.open(ED, 'retry', before_fetch=charge)
    charge.assert_called_once_with(1)
    assert result['complete'] and result['text']['sha256']==first['text']['sha256']
    reader.fetch.assert_called_once_with(ED,'pdf')
    assert reader.provider.calls==calls


def test_conflicting_xml_cannot_replace_cached_fallback(reader):
    simulate(reader,failure(403))
    first=reader.open(ED)
    reader.provider=provider(lambda r:httpx.Response(200,json={'unexpected':'wrong'}))
    kept=reader.open(ED,'refresh')
    assert kept['revision']==first['revision'] and kept['errors']['odp']=='conflict'
    assert reader.cache.find(ED)['revision']==first['revision']


def test_saved_html_trigger_panel():
    from redbook_replay import BASE, samples, checked, google_html
    from odp_fallback import usable_text
    if not (BASE/'level1c-manifest.json').exists():
        pytest.skip('Saved study absent')
    triggers=[]
    total=0
    for sample in samples():
        raw=checked(sample.html,sample.html_digest)
        doc=google_html.normalize(raw,sample.edition,pdf_sha256=sample.pdf_digest)
        if not usable_text(json.loads(doc.serialize())):
            triggers.append(sample.edition)
        total+=1
    assert total==100
    assert set(triggers)=={'US1A','US1000000A','US3000000A'}


def test_drawing_upgrade_preserves_cached_xml_and_prior_revision(reader, monkeypatch):
    from patent_reader import folio, reprocess, service

    simulate(reader, failure(503))
    with monkeypatch.context() as previous:
        previous.setattr(service, 'DRAWING_VERSION', 'scanned-pages-1')
        reader.open(ED)
    old = reader.cache.find(ED)
    assert 'xml' in old and 'html' not in old
    reader.fetch = Mock(side_effect=AssertionError)
    monkeypatch.setattr(reader.provider, 'resolve', Mock(side_effect=AssertionError))
    monkeypatch.setattr(folio, 'scan_map', Mock())
    assert reprocess.rebuild(reader, ED) == 'updated'
    new = reader.cache.find(ED)
    assert new['drawings']['version'].startswith(service.DRAWING_VERSION + ':')
    assert new['drawings']['sheets'] == old['drawings']['sheets']
    assert new['drawings']['warning'] == old['drawings']['warning']
    for kind in ('metadata', 'xml', 'pdf', 'text'):
        assert new[kind] == old[kind]
    assert reader.cache.find(ED, old['revision']) == old
    assert reader.intact(old) and reader.intact(new)
    assert reader.open(ED, 'cached')['revision'] == new['revision']
    assert reprocess.rebuild(reader, ED) == 'unchanged'
    reader.fetch.assert_not_called()
    reader.provider.resolve.assert_not_called()


def test_synthetic_xml_reuses_drawings_only_after_date_verification(reader, monkeypatch):
    simulate(reader, failure(404))
    verify = Mock(wraps=sources.verify_pdf)
    extract = Mock(wraps=sources.sheets)
    monkeypatch.setattr(sources, 'verify_pdf', verify)
    monkeypatch.setattr(sources, 'sheets', extract)
    doc = reader.open(ED)
    assert 'xml' in doc and doc['complete']
    assert verify.call_count == 2 and verify.call_args.args[-1] == '2020-01-02'
    extract.assert_called_once()
    assert reader.cache.read(doc['drawings']['sheets'][0]['sha256']) == b'x'


def test_synthetic_rejected_pdf_cannot_reuse_primary_drawings(reader, monkeypatch):
    simulate(reader, failure(404))
    monkeypatch.setattr(sources, 'verify_pdf', Mock(side_effect=[ED, sources.ConflictingEdition()]))
    doc = reader.open(ED)
    assert 'xml' in doc and 'pdf' not in doc and 'drawings' not in doc
    assert doc['errors']['pdf'] == 'ConflictingEdition'


def test_synthetic_unnumbered_html_evidence_does_not_cross_to_xml(reader, monkeypatch):
    simulate(reader, synthetic(ED, 'html').data.split(b'<section itemprop="claims"')[0])
    extract = Mock(side_effect=[
        ([dict(data=b'primary', page=2, printed=None)], '', False),
        ([], 'Review', False),
    ])
    monkeypatch.setattr(sources, 'sheets', extract)
    doc = reader.open(ED)
    assert 'xml' in doc and not doc['drawings']['sheets']
    assert extract.call_count == 2
