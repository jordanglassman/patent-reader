"""Build a runtime-only archive from the project root after npm run build."""
from hashlib import sha256
from pathlib import Path
import tarfile


def main() -> None:
    files = [Path(name) for name in (
        'requirements.txt', 'requirements-probe.txt', 'probe.py', 'detect.py', 'drawings.py',
        'patent_reader/admin.html', 'patent_reader/admin_access.html',
        'patent_reader/admission.html', 'deploy/check_reader.py', 'web/dist/index.html')]
    files.extend(Path('patent_reader').glob('*.py'))
    for directory in ('assets', 'wasm'):
        files.extend(p for p in Path('web/dist', directory).glob('*')
                     if p.suffix in {'.css', '.woff2', '.js', '.mjs', '.wasm'} or p.name.startswith('LICENSE'))
    if not any(p.match('web/dist/assets/pdf.worker*.mjs') for p in files):
        raise ValueError('Missing PDF.js worker. Rebuild the reader before packaging.')
    target = Path('runs/patent-reader.tar.gz')
    target.parent.mkdir(exist_ok=True)
    with tarfile.open(target, 'w:gz') as archive:
        for path in sorted(files):
            if path.is_symlink() or not path.is_file() or path.resolve() != path.absolute():
                raise ValueError(path)
            archive.add(path, recursive=False)
    print(sha256(target.read_bytes()).hexdigest(), target)


if __name__ == '__main__':
    main()
