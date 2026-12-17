"""Render manually confirmed sheet pages without network or direct image access."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path


def render(pdf, digest, pages, output):
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != digest:
        raise ValueError('unreviewed PDF revision')
    if not pages or pages != sorted(set(pages)) or pages[0] < 1:
        raise ValueError('expected ascending unique one-based pages')
    output.mkdir()
    records = []
    for page in pages:
        name = f'page-{page:04}.png'
        target = output / name
        subprocess.run(['pdftoppm', '-singlefile', '-png', '-r', '150',
                        '-f', str(page), '-l', str(page), str(pdf),
                        str(target.with_suffix(''))], check=True, timeout=30)
        records.append(dict(page=page, file=name, sha256=hashlib.sha256(target.read_bytes()).hexdigest()))
    (output / 'index.json').write_text(json.dumps(dict(pdf_sha256=digest, sheets=records), indent=2))


if __name__ == '__main__':
    render(Path(sys.argv[1]), sys.argv[2], list(map(int, sys.argv[3:])), Path('runs/sheets'))
