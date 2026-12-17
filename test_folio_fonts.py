"""Synthetic font paths and ambiguity checks, independent of installed faces."""
from pathlib import Path

import numpy as np

from patent_reader import folio_headers as headers
from patent_reader.folio_fonts import digit_version, italic_for, select


def test_linux_profile_does_not_mix_families(tmp_path):
    mac, linux = tmp_path/'mac', tmp_path/'linux'
    first, second = linux/'liberation2', linux/'liberation'
    for folder in (mac, first, second):
        folder.mkdir(parents=True)
    (first/'LiberationSerif-Regular.ttf').touch()
    regular, bold = second/'LiberationSerif-Regular.ttf', second/'LiberationSerif-Bold.ttf'
    regular.touch()
    bold.touch()
    assert select(None, mac, linux) == (regular, bold)
    assert italic_for(regular) == second/'LiberationSerif-Italic.ttf'
    (mac/'Times New Roman.ttf').touch()
    (mac/'Times New Roman Bold.ttf').touch()
    default, _ = select(None, mac, linux)
    assert italic_for(default) == mac/'Times New Roman Italic.ttf'
    assert select(str(second), mac, linux) == (regular, bold)
    _, missing = select(str(first), mac, linux)
    assert not missing.exists()
    assert digit_version(missing) == 'absent'
    assert digit_version(bold) != digit_version(missing)


def test_linux_rejects_digit_tie_and_capital_i(monkeypatch):
    monkeypatch.setattr(headers, 'HEADER_FONT', Path('LiberationSerif-Bold.ttf'))
    templates = np.ones((11, 2, 34, 22))
    monkeypatch.setattr(headers, '_scan_templates', lambda: templates)
    mask = np.zeros((34, 22))
    templates[1] = 0
    assert headers.digit(mask) == 1
    templates[10] = 0
    assert headers.digit(mask) is None
    templates[10] = 1
    templates[7] = 0
    assert headers.digit(mask) is None
