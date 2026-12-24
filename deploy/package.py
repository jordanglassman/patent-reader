"""Build a runtime-only archive from the project root after npm run build."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import tarfile


def check_pdf(files: list[Path]) -> None:
    workers = [p for p in files if p.match('web/dist/assets/pdf.worker*.mjs')]
    if len(workers) != 1:
        raise ValueError('Missing or ambiguous PDF.js worker. Rebuild the reader before packaging.')
    version = json.loads(Path('web/package-lock.json').read_text())['packages']['node_modules/pdfjs-dist']['version']
    dependency = Path('web/node_modules/pdfjs-dist')
    installed = json.loads((dependency/'package.json').read_text())['version']
    bundles = [p for p in files if p.match('web/dist/assets/index-*.js')]
    if (not re.fullmatch(r'\d+\.\d+\.\d+', version) or tuple(map(int, version.split('.'))) < (6, 2, 108)
            or installed != version or len(bundles) != 1 or version.encode() not in bundles[0].read_bytes()
            or workers[0].read_bytes() != (dependency/'legacy/build/pdf.worker.min.mjs').read_bytes()):
        raise ValueError('PDF.js build does not match the patched lock. Run npm ci and rebuild.')


def build(target: Path) -> str:
    files = [Path(name) for name in (
        'requirements.txt', 'requirements-probe.txt', 'probe.py', 'detect.py', 'drawings.py',
        'epo_preview.py', 'epo_live.py', 'wo_live.py',
        'evidence/epo-preview.json', 'evidence/wo-sheets.json',
        'patent_reader/admin.html', 'patent_reader/admin_access.html',
        'patent_reader/admission.html', 'deploy/check_reader.py', 'deploy/logging.json',
        'deploy/requirements.lock', 'deploy/verify_release.py', 'web/dist/index.html')]
    files.extend(Path('patent_reader').glob('*.py'))
    for directory in ('assets', 'wasm'):
        files.extend(p for p in Path('web/dist', directory).glob('*')
                     if p.suffix in {'.css', '.woff2', '.js', '.mjs', '.wasm'} or p.name.startswith('LICENSE'))
    for path in files:
        if path.is_symlink() or not path.is_file() or path.resolve() != path.absolute():
            raise ValueError(path)
    check_pdf(files)
    target.parent.mkdir(exist_ok=True)
    with tarfile.open(target, 'w:gz') as archive:
        hashes = {}
        for path in sorted(files):
            data = path.read_bytes()
            hashes[path.as_posix()] = sha256(data).hexdigest()
            entry = tarfile.TarInfo(path.as_posix())
            entry.size = len(data)
            archive.addfile(entry, BytesIO(data))
        content = json.dumps(hashes, sort_keys=True).encode()
        entry = tarfile.TarInfo('deploy/release.json')
        entry.size = len(content)
        archive.addfile(entry, BytesIO(content))
    return sha256(target.read_bytes()).hexdigest()


def main() -> None:
    target = Path('runs/patent-reader.tar.gz')
    print(build(target), target)


if __name__ == '__main__':
    main()
