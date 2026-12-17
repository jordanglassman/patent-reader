"""Frozen blind sample and synthetic input guards. No private fixtures required."""
import csv
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

import benchmark_folio
from patent_reader.cache import Cache, digest


@pytest.mark.parametrize('sample, size, probes', [('folio2', 16, 99), ('folio3', 8, 51), ('folio4', 20, 64)])
def test_followup_has_independent_references_and_complete_outcomes(sample, size, probes):
    root = Path('evidence') / sample
    cases = json.loads((root/'cases.json').read_text())
    keys = (root/'keys.txt').read_text().splitlines()
    assert cases['processor'] == (root/'processor.txt').read_text().strip()
    assert len(set(keys)) == len(keys) == size
    assert set(keys) == set(cases['cases']) == set(json.loads((root/'inputs.json').read_text()))
    for i in range(1, int(sample.removeprefix('folio'))):
        earlier = Path(f'evidence/folio{i}/keys.txt').read_text().splitlines()
        assert set(keys).isdisjoint(earlier)
    pins = json.loads((root/'positions.json').read_text())
    expected = {}
    with (root/'references.psv').open() as stream:
        for row in csv.DictReader(stream, delimiter='|'):
            key, col, line = row['key'], row['column'], int(row['line'])
            start = f'{col}:{line}'
            positions = pins.pop(f'{key}/{start}')
            assert len(positions) == 1 + bool(row['next'])
            assert all(isinstance(i, int) and i >= 0 for i in positions)
            target = (row['page'], row['type'])
            assert 1 <= int(row['page']) <= cases['cases'][key].get('pages', int(row['page']))
            expected[key, start] = target
            if row['next']:
                assert positions[1] > positions[0]
                expected[key, f'{col}:{line+1}'] = target
                expected[key, f'{start}–{line+1}'] = target
    assert not pins
    assert {key for key, _ in expected} == set(keys)
    with (root/'scores.tsv').open() as stream:
        scores = list(csv.DictReader(stream, delimiter='\t'))
    assert len(scores) == len(expected) == probes
    assert expected == {(s['key'], s['query']): (s['page'], s['type']) for s in scores}


def test_fourth_sample_matches_frozen_draw_and_layout_targets():
    import random
    root = Path('evidence/folio4')
    rng = random.Random(20261216)
    lenses = ['US7804652', 'US6522476']
    drawn = [f'US{rng.randrange(n, n+450000)}' for n in range(4500000, 12600000, 450000)]
    assert (root/'keys.txt').read_text().splitlines() == lenses + drawn
    with (root/'references.psv').open() as stream:
        rows = list(csv.DictReader(stream, delimiter='|'))
    assert [r['key'] for r in rows if r['type'] == 'claim' and r['next']] == lenses + drawn
    for kind in ('table', 'equation'):
        assert [r['key'] for r in rows if r['type'] == kind and not r['next']] == lenses


def test_synthetic_unverified_identity_never_runs_mapping(tmp_path, monkeypatch):
    folder = tmp_path/'synthetic'
    folder.mkdir()
    inputs = {}
    for kind in ('html', 'pdf'):
        (folder/kind).write_bytes(b'synthetic')
        inputs[kind] = dict(sha256=digest(b'synthetic'))
    monkeypatch.setattr(benchmark_folio, 'inspect_html', Mock(return_value=('synthetic', {})))
    monkeypatch.setattr(benchmark_folio, 'verify_pdf', Mock(side_effect=ValueError('Unverified PDF edition')))
    monkeypatch.setattr(benchmark_folio, 'scan_map', Mock(side_effect=AssertionError))
    cache = Cache(tmp_path/'cache')
    result = benchmark_folio.prepare('synthetic', inputs, cache, tmp_path)
    assert result['status'] == 'identity_unverified'
    (folder/'pdf').write_bytes(b'changed')
    with pytest.raises(ValueError, match='digest mismatch'):
        benchmark_folio.prepare('synthetic', inputs, cache, tmp_path)
