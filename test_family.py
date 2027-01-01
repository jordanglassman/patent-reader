"""Synthetic relationship boundaries and independently checked published identifiers."""
from pathlib import Path

import pytest

from patent_reader.cache import Cache
from patent_reader.family import publications
from patent_reader.service import Reader
from test_api import LocalClient


EDITION = 'US12500000B2'
HEADER = b'<dd itemprop="publicationNumber">US12500000B2</dd><dd itemprop="applicationNumber">US18/649,982</dd>'


def row(kind='parentApps', relation='Continuation', target='US11972870B2', link=None):
    return (f'<table><tr itemprop="{kind}"><td><span itemprop="applicationNumber">US17/971,778</span>'
            f'<span itemprop="relationType">{relation}</span><a href="/patent/{link or target}/en">'
            f'<span itemprop="representativePublication">{target}</span></a></td></tr></table>').encode()


def test_synthetic_conflicting_and_unsupported_targets():
    for source in (row(link='US11482335B2'), row(target='EP1234567A1'), row(target='US123'),
                   row(relation='Unknown'), row()+row('childApps'), row()+row(relation='Division')):
        assert publications(HEADER+source, EDITION) == dict(links=[], incomplete=True)
    for kind in ('appsClaimingPriority', 'forwardReferences', 'backwardReferences', 'similarDocuments'):
        assert not publications(HEADER+row(kind), EDITION)['links']
    with pytest.raises(ValueError):
        publications(HEADER+row(), 'US11111111B2')


def test_synthetic_revision_and_grouping(tmp_path):
    cache = Cache(tmp_path)
    sha = cache.put(HEADER+row()+row()+row('childApps', 'Division', 'US11482335B2').replace(
        b'US17/971,778', b'US19/123,456'))
    rev = cache.publish(dict(edition=EDITION, number='US12500000', html=dict(sha256=sha)))
    client = LocalClient(Reader(cache, offline=True))
    url = f'/v1/documents/{EDITION}/{rev}/family'
    result = client.get(url).json()
    assert result['edition'] == EDITION and result['revision'] == rev
    assert [(item['group'], item['relation']) for item in result['links']] == [
        ('parent', 'Continuation'), ('child', 'Divisional')]
    assert client.get(url.replace('/v1/', '/v1/private/')).status_code != 200
    assert client.get(url.replace(rev, '0'*64)).status_code == 404
    (cache.blobs/sha).write_bytes(b'corrupt')
    assert client.get(url).status_code == 409


def test_saved_grant_family():
    path = Path('runs/m3-pair')
    if not (path/'index.sqlite3').exists():
        pytest.skip('Offline cache unavailable')
    cache = Cache(path)
    doc = cache.find(EDITION)
    if not doc:
        pytest.skip('Saved grant absent')
    family = publications(cache.read(doc['html']['sha256']), EDITION)
    pairs = {(v['edition'], v['group']) for v in family['links']}
    assert ('US20250062032A1', 'edition') in pairs
    assert ('US11972870B2', 'parent') in pairs
    assert ('US11482335B2', 'family') in pairs


def test_reported_continuation_conflict():
    # CR-DF689B3A2D04. Reduced markup with verified identifiers and opening words.
    edition = 'US20260117133A1'
    header = HEADER.replace(EDITION.encode(), edition.encode()).replace(b'18/649,982', b'19/421,552')
    opening = (b'<ul class="description"><li><div class="description-line">'
               b'This application is a continuation of and claims priority to U.S. Ser. No. 18/680,514 '
               b'</div></li></ul>')
    wrong = row(target='US12516258B2').replace(b'17/971,778', b'18/650,514')
    member = row('applications', '', 'US12530348B2').replace(b'17/971,778', b'18/680,514')
    family = b'<section itemprop="family">' + member + b'</section>'
    priority = member.replace(b'"applications"', b'"appsClaimingPriority"')
    source = header + opening + wrong + family
    result = publications(source + priority, edition)
    assert result == dict(parentConflict=True, incomplete=True, links=[
        dict(group='parent', application='US18/680,514', edition='US12530348B2', relation='Continuation')])

    # Synthetic boundaries. No guessed parent or promotion from family alone.
    for extra in (b'', priority + priority, priority.replace(b'12530348', b'12530347', 1)):
        result = publications(source + extra, edition)
        assert result['parentConflict'] and result['incomplete']
        assert [item['group'] for item in result['links']] == ['family']
    assert not publications(header + opening + wrong + priority, edition)['links']
    for other in (b'', opening.replace(b'is a continuation of and ', b'')):
        assert publications(header + other + family + priority, edition)['links'][0]['group'] == 'family'
