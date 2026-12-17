"""Local display fallback for browsers that cannot paint a scanned PDF page."""
import subprocess
from threading import BoundedSemaphore

_slots = BoundedSemaphore(2)


def render_page(data: bytes, page: int) -> bytes:
    if page < 1:
        raise ValueError('Expected a one-based page number')
    with _slots:
        result = subprocess.run(
            ['pdftoppm', '-f', str(page), '-l', str(page), '-singlefile',
             '-scale-to', '2400', '-png', '-'],
            input=data, capture_output=True, timeout=20, check=True,
        )
    if not result.stdout.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('Invalid rendered page')
    return result.stdout
