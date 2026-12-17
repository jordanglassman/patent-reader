"""The test button draws only from published edition records."""
import json

import pytest

from build_random_editions import EDITION, LATEST, OUTPUT, catalog, publications, snapshots
from patent_reader.sources import identifier


def test_synthetic_publication_evidence():
    row = b'''<table><tr><td><span itemprop="publicationNumber">US1234567B2</span>
        <a href="/patent/US1234567B2/en">link</a></td>
        <td itemprop="publicationDate">2015-05-05</td></tr></table>'''
    assert [number for number, day in publications(row)] == ['US1234567B2']
    assert not list(publications(row.replace(b'2015-05-05', b'2015-02-30')))
    assert not list(publications(row.replace(b'B2/en', b'B1/en')))
    assert not list(publications(row.replace(b'US1234567B2', b'US1234567')))


def test_test_catalog():
    editions = json.loads(OUTPUT.read_text())
    assert editions == sorted(set(editions))
    assert all(EDITION.fullmatch(e) and identifier(e) == e for e in editions)
    applications = {e for e in editions if e.endswith(('A1', 'A9'))}
    assert len(applications) > 3 * (len(editions) - len(applications))
    assert set(json.loads(LATEST.read_text())) < applications
    assert 'US20260390806A1' in applications
    assert any(e.endswith('B2') for e in editions)


def test_rebuild_catalog():
    if not all(path.exists() for _, path, _ in snapshots()):
        pytest.skip('Requires the public retrieval snapshots')
    assert catalog() == (json.loads(OUTPUT.read_text()), json.loads(LATEST.read_text()))
