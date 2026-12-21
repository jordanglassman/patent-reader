"""Synthetic, disposable release folders only."""
from hashlib import sha256
from pathlib import Path
import os
import tarfile

import pytest

from deploy.rollback import PREFIX, rotate


def releases(tmp_path: Path) -> list[Path]:
    root = tmp_path / 'build'
    files = ['web/dist/index.html', 'requirements.txt', 'patent_reader/api.py']
    previous = 'a' * 64
    folders = []
    for i in range(6):
        archive = tmp_path / 'package.tar.gz'
        with tarfile.open(archive, 'w:gz') as tar:
            for name in files:
                item = root / name
                item.parent.mkdir(parents=True, exist_ok=True)
                item.write_text(str(i))
                tar.add(item, arcname=name)
        digest = sha256(archive.read_bytes()).hexdigest()
        folder = tmp_path / (PREFIX + digest[:12])
        (folder / 'dist').mkdir(parents=True)
        (folder / 'REVISION').write_text(previous)
        (folder / 'candidate.tar.gz').write_bytes(archive.read_bytes())
        index = folder / 'dist/index.html'
        index.write_text(str(i - 1))
        os.utime(index, (i+1, i+1))
        previous = digest
        folders.append(folder)
    return folders


def test_retains_three_and_preserves_unrelated_backups(tmp_path):
    folders = releases(tmp_path)
    (folders[0] / 'data').mkdir()
    (folders[1] / 'config').write_text('keep')
    current = sha256((folders[5] / 'candidate.tar.gz').read_bytes()).hexdigest()
    rotate(tmp_path, current)
    assert all(p.exists() for p in folders)
    rotate(tmp_path, current, True)
    assert [p.exists() for p in folders] == [True, True, False, True, True, True]
    rotate(tmp_path, current, True)


@pytest.mark.parametrize('broken', ['candidate.tar.gz', 'dist/index.html', 'REVISION'])
def test_failure_keeps_all_backups(tmp_path, broken):
    folders = releases(tmp_path)
    current = sha256((folders[5] / 'candidate.tar.gz').read_bytes()).hexdigest()
    (folders[3] / broken).write_text('damaged')
    with pytest.raises(ValueError):
        rotate(tmp_path, current, True)
    assert all(p.exists() for p in folders)


@pytest.mark.parametrize('kind', ['extra', 'symlink'])
def test_static_copy_must_be_exact(tmp_path, kind):
    folders = releases(tmp_path)
    current = sha256((folders[5] / 'candidate.tar.gz').read_bytes()).hexdigest()
    index = folders[5]/'dist/index.html'
    if kind == 'extra':
        (index.parent/'old.js').write_text('obsolete')
    else:
        target = tmp_path/'other'
        index.rename(target)
        index.symlink_to(target)
    with pytest.raises(ValueError):
        rotate(tmp_path, current, True)
    assert all(p.exists() for p in folders)
