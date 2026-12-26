"""Folio scan adapter. Discover printed columns from the cached edition."""
from functools import lru_cache
import json
from pathlib import Path
import sqlite3
from contextlib import closing
import re
from tempfile import TemporaryDirectory
from threading import Lock

from .resources import jobs
from . import grant_notices
from .cache import Cache, saved_analysis, digest
from .folio_fonts import FONT, italic_for

_lock = Lock()


def literal(node: dict) -> str:
    if node['kind'] == 'text':
        return node['text']
    # Match math.ts: indentation between MathML operands is not rendered.
    children = node['children']
    op = node['attributes'].get('operator')
    if (node['kind'] == 'math' or op) and op not in ('mi', 'mo', 'mn', 'mtext'):
        children = [c for c in children if c['kind'] != 'text' or c['text'].strip()]
    return ''.join(map(literal, children))


def body_text(tree: dict) -> str:
    return ''.join(literal(s) for s in tree['sections'] if s['kind'] in ('description', 'claims'))


@lru_cache(maxsize=1)
def processor() -> str:
    import numpy
    import scipy
    import PIL
    from .folio_headers import HEADER_FONT, poppler_version
    italic = italic_for(FONT)
    versions = (numpy.__version__, scipy.__version__, PIL.__version__, poppler_version())
    return digest(Path(__file__).read_bytes() + Path(__file__).with_name('folio_layout.py').read_bytes()
                  + (italic.read_bytes() if italic.is_file() else b'') + Path(__file__).with_name('folio_scan.py').read_bytes()
                  + Path(__file__).with_name('folio_verify.py').read_bytes()
                  + Path(__file__).with_name('folio_headers.py').read_bytes()
                  + Path(__file__).with_name('scan_geometry.py').read_bytes()
                  + Path(grant_notices.__file__).read_bytes()
                  + HEADER_FONT.read_bytes() + FONT.read_bytes() + str(versions).encode())


def scan_map(cache: Cache, record: dict) -> bytes | None:
    edition = record.get('edition', '')
    if not re.fullmatch(r'US[0-9]+(?:A|B[12])', edition) or not record.get('text') or not record.get('pdf'):
        return None
    from .folio_headers import HEADER_FONT, discover
    if not FONT.is_file() or not HEADER_FONT.is_file():
        return None
    pdf_key = record['pdf']['sha256']
    text_key = record['text']['sha256']
    key = digest((edition + processor() + pdf_key + text_key).encode())
    cached = saved_analysis(cache, 'folio_maps', key)
    if cached is not None:
        return cached or None
    with jobs.job('folio'), _lock, closing(sqlite3.connect(cache.index)) as db:
        db.execute('CREATE TABLE IF NOT EXISTS folio_maps (key TEXT PRIMARY KEY, blob TEXT NOT NULL)')
        row = db.execute('SELECT blob FROM folio_maps WHERE key=?', (key,)).fetchone()
        if row and (cached := cache.read(row[0])) is not None:
            return cached or None
        from .folio_scan import align
        from .folio_layout import structure
        pdf, raw = cache.read(pdf_key), cache.read(text_key)
        if not pdf or not raw:
            raise ValueError('Missing citation input')
        tree = json.loads(raw)
        if tree['edition'] != edition:
            raise ValueError('Wrong text edition')
        text = body_text(tree)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'source.pdf'
            path.write_bytes(pdf)
            sheets, unknown = discover(path)
            result = align(sheets, text, FONT, structure(tree, text), edition=edition) if sheets and text.strip() else None
            if result and result['ranges'] and unknown:
                notices = grant_notices.detect(path, edition, pdf_key, max(s.page for s in sheets), unknown)
                if notices:
                    result['notices'] = notices
        data = b''
        if result and result['ranges']:
            result.update(id=edition, pdfSha256=pdf_key, textSha256=digest(text.encode()),
                          width=sheets[0].size[0], height=sheets[0].size[1], processor=processor(),
                          headers=[dict(page=s.page, left=s.left, right=s.left+1) for s in sheets],
                          unknownPages=unknown)
            crop = sheets[0].crop
            if crop is not None:
                result['scanCrop'] = crop
                result['width'] -= 2*crop
                for line in result['lines']:
                    if 'x' in line:
                        line['x'] -= crop
            data = json.dumps(result, separators=(',', ':')).encode()
        # Cache negative results too. A zero-byte blob signals PDF.js fallback.
        with db:
            db.execute('INSERT OR REPLACE INTO folio_maps VALUES (?,?)', (key, cache.put(data)))
        return data or None
