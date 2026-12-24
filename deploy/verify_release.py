"""Check an extracted, independently authenticated release before starting Uvicorn."""
from hashlib import sha256
import json
from pathlib import Path


def verify(root: Path) -> None:
    manifest = root / 'deploy/release.json'
    if manifest.is_symlink() or manifest.resolve() != manifest.absolute():
        raise ValueError('Unexpected manifest link')
    expected = json.loads(manifest.read_text())
    required = {
        'web/dist/index.html', 'patent_reader/api.py', 'deploy/logging.json',
        'deploy/verify_release.py', 'deploy/requirements.lock',
        'patent_reader/combined.py', 'patent_reader/epo.py', 'patent_reader/epo_transport.py',
        'patent_reader/wo.py', 'patent_reader/wo_drawings.py',
        'epo_preview.py', 'epo_live.py', 'wo_live.py',
        'evidence/epo-preview.json', 'evidence/wo-sheets.json',
    }
    if not isinstance(expected, dict) or not required.issubset(expected):
        raise ValueError('Incomplete release manifest')
    for name, digest in expected.items():
        path = root / name
        if (Path(name).is_absolute() or '..' in Path(name).parts
                or path.resolve() != path.absolute() or not path.is_file()
                or sha256(path.read_bytes()).hexdigest() != digest):
            raise ValueError('Release file mismatch')
    for directory in ('web/dist', 'patent_reader', 'deploy', 'evidence'):
        for path in (root / directory).rglob('*'):
            if path.is_symlink() or (not path.is_dir() and path != manifest
                                     and path.relative_to(root).as_posix() not in expected):
                raise ValueError('Unexpected release file')


if __name__ == '__main__':
    verify(Path.cwd())
