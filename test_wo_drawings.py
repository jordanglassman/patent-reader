"""Synthetic structural cases and opt-in replay of independently reviewed WO pages."""
import json
import os
from pathlib import Path
import subprocess
from unittest.mock import Mock

import pytest

from patent_reader import wo, wo_drawings
from patent_reader.cache import Cache, digest
from patent_reader.wo_drawings import Mark, sequence
from wo_live import InternationalReader

SAMPLE = json.loads(Path(__file__).with_name('evidence').joinpath('wo-margin-validation.json').read_text())


def test_synthetic_fraction_sequences():
    run = {Mark(10, 105, 1, 3), Mark(11, 110, 2, 3), Mark(12, 95, 3, 3)}
    assert sequence(run, 14) == [10, 11, 12]
    assert sequence({Mark(4, 1410, 1, 2), Mark(5, 1412, 2, 2)}, 5) == [4, 5]
    assert not sequence(run, 22)  # Outside the supported trailing pages
    assert not sequence({Mark(10, 105, 1, 1)}, 10)
    assert not sequence(run | {Mark(13, 101, 4, 4)}, 14)
    assert not sequence(run | {Mark(10, 105, 1, 2), Mark(11, 105, 2, 2)}, 14)
    incomplete = run - {Mark(11, 110, 2, 3)}
    assert not sequence(incomplete, 14)
    for bad in [Mark(11, 110, 1, 3), Mark(12, 110, 2, 3),
                Mark(11, 110, 2, 4), Mark(11, 1412, 2, 3)]:
        assert not sequence(incomplete | {bad}, 14)


def test_synthetic_cache_failure_and_retry(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    ed = 'WO2000000000A1'
    pdf = dict(sha256=cache.put(b'synthetic'), at='test', url='test')
    record = dict(edition=ed, number=ed[:-2], processor=wo.VERSION, pdf=pdf)
    revision = cache.publish(record)
    reader = InternationalReader(cache, Mock(), Mock())
    check = Mock(return_value=[8, 9])
    monkeypatch.setattr(wo_drawings, 'detect', check)
    monkeypatch.setattr(wo, 'render_page', Mock(side_effect=[b'one', subprocess.TimeoutExpired('render', 1)]))
    assert reader.open(ed, 'cached')['revision'] == revision
    assert 'drawings' not in cache.find(ed)
    monkeypatch.setattr(wo, 'render_page', Mock(side_effect=[b'one', b'two']))
    doc = reader.open(ed)
    assert [s['printed'] for s in doc['drawings']['sheets']] == [[1, 2], [2, 2]]
    assert cache.find(ed, revision)['pdf'] == pdf
    assert reader.open(ed)['revision'] == doc['revision'] != revision
    assert check.call_count == 2
    reader.google.page.assert_not_called()
    with pytest.raises(ValueError):
        wo.extract_drawings(cache, record, b'wrong bytes')


@pytest.mark.parametrize('edition', SAMPLE)
def test_saved_margin_sequence(edition):
    if not os.environ.get('WO_MARGINS'):
        pytest.skip('Set WO_MARGINS to the saved WO PDF directory')
    expected = SAMPLE[edition]
    assert edition not in wo.REVIEWS
    pdf = (Path(os.environ['WO_MARGINS'])/(edition+'.pdf')).read_bytes()
    assert digest(pdf) == expected['pdf']
    pages = wo_drawings.detect(pdf)
    if expected['first'] == expected['last']:
        # An isolated fraction cannot independently establish a drawing run.
        assert pages == []
        return
    assert pages == list(range(expected['first'], expected['last']+1))
