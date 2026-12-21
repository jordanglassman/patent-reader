"""Validate the three previous releases before retiring redundant static-only copies."""
import argparse
import hashlib
import re
import shutil
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

PREFIX = 'patent-reader-before-'


def revision(path: Path) -> str:
    value = path.read_text().strip()
    if not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('Invalid release digest')
    return value


def verify(archive: Path, digest: str, previous: Path) -> None:
    if previous.is_symlink() or any(path.is_symlink() for path in previous.rglob('*')):
        raise ValueError('Unexpected link in previous static files')
    if archive.is_symlink() or hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise ValueError('Archive digest mismatch')
    with TemporaryDirectory() as tmp, tarfile.open(archive) as package:
        entries = package.getmembers()
        if (any(not m.isfile() or m.name.startswith('/') or '..' in Path(m.name).parts
                or m.name != Path(m.name).as_posix() for m in entries)
                or len({m.name for m in entries}) != len(entries)):
            raise ValueError('Unexpected archive entry')
        package.extractall(tmp, filter='data')
        root = Path(tmp)
        for name in ('patent_reader/api.py', 'requirements.txt', 'web/dist/index.html'):
            if not (root / name).is_file():
                raise ValueError('Incomplete release')
        static = root / 'web/dist'
        expected = {p.relative_to(static) for p in static.rglob('*') if p.is_file()}
        if expected != {p.relative_to(previous) for p in previous.rglob('*') if p.is_file()}:
            raise ValueError('Unexpected static file set')
        for asset in static.rglob('*'):
            if asset.is_file() and asset.read_bytes() != (previous / asset.relative_to(root / 'web/dist')).read_bytes():
                raise ValueError('Previous static files do not match the archive')


def static_only(folder: Path) -> bool:
    if not (folder / 'dist/index.html').is_file():
        return False
    for item in folder.rglob('*'):
        if item.is_symlink():
            return False
        name = item.relative_to(folder).as_posix()
        if item.is_dir():
            if name not in ('web', 'dist', 'web/dist', 'dist/assets', 'dist/wasm',
                            'web/dist/assets', 'web/dist/wasm'):
                return False
        elif not item.is_file() or not (
            name in ('REVISION', 'candidate.tar.gz', 'release.tar.gz', 'rollback.tar.gz', 'dist/index.html', 'web/dist/index.html')
            or re.fullmatch(r'(web/)?dist/(assets|wasm)/[^/]+\.(js|css|mjs|wasm|woff2)', name)
            or re.fullmatch(r'(web/)?dist/wasm/LICENSE[\w.-]*', name)
        ):
            return False
    return True


def rotate(base: Path, current: str, apply: bool = False) -> None:
    history = [current]
    for _ in range(3):
        folder = base / (PREFIX + history[-1][:12])
        if folder.is_symlink():
            raise ValueError('Unexpected backup link')
        old = revision(folder / 'REVISION')
        if old in history:
            raise ValueError('Repeated revision')
        source = base / (PREFIX + old[:12])
        if source.is_symlink():
            raise ValueError('Unexpected archive link')
        archive = folder / 'rollback.tar.gz'
        if not archive.exists():
            archive = source / 'candidate.tar.gz'
            if not archive.exists():
                archive = source / 'release.tar.gz'
        verify(archive, old, folder / 'dist')
        print('Verified previous release', old[:12])
        history.append(old)
    # Keep the oldest required archive with the rollback it belongs to.
    keep = [base / (PREFIX + digest[:12]) for digest in history[:3]]
    oldest = keep[-1] / 'rollback.tar.gz'
    if apply and not oldest.exists():
        with archive.open('rb') as src, oldest.open('xb') as dst:
            shutil.copyfileobj(src, dst)
        verify(oldest, history[-1], keep[-1] / 'dist')
    for folder in sorted(base.glob(PREFIX + '*')):
        if folder in keep or not re.fullmatch(PREFIX + '[0-9a-f]{12}', folder.name):
            continue
        if folder.is_symlink() or not static_only(folder):
            continue
        if (folder / 'dist/index.html').stat().st_mtime_ns >= (keep[-1] / 'dist/index.html').stat().st_mtime_ns:
            continue
        revision(folder / 'REVISION')
        print('Retire static copy' if apply else 'Would retire static copy', folder.name)
        if apply:
            shutil.rmtree(folder)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    rotate(Path('/var/backups'), revision(Path('/opt/patent-reader/REVISION')), args.apply)
