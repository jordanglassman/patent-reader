"""Loopback-only replay of the frozen European Publication Server study."""
import argparse
from base64 import b64encode
from collections.abc import Callable
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from PIL import Image
import uvicorn

from patent_reader import epo
from patent_reader.api import create_app
from patent_reader.cache import Cache, digest
from patent_reader.service import Reader
from patent_reader.private import MemoryCache

CATALOG = json.loads(Path(__file__).with_name('evidence').joinpath('epo-preview.json').read_text())
LIMIT = 64 * 1024**2


def key(value: str) -> str:
    text = value.strip()
    link = re.fullmatch(r'https://patents\.google\.com/patent/(EP[0-9A-Z]+)(?:/[a-z]{2})?/?(?:[?#].*)?', text, re.I)
    text = link[1] if link else re.sub(r'[ ,\-]', '', text)
    match = re.fullmatch(r'EP([0-9]{1,7})(A[12]|B1)?', text.upper())
    if not match:
        raise ValueError('Enter a saved EP number with kind A1, A2 or B1.')
    return 'EP' + match[1].zfill(7) + (match[2] or '')


def checked(path: Path, expected: str) -> bytes:
    if path.is_symlink() or path.stat().st_size > LIMIT:
        raise ValueError('Unsafe EPO input')
    data = path.read_bytes()
    if digest(data) != expected:
        raise ValueError('Changed EPO input')
    return data


def unpack(data: bytes, expected: dict | None = None) -> dict[str, bytes]:
    if not data.startswith(b'PK\x03\x04') or len(data) > LIMIT:
        raise ValueError('Invalid EPO archive')
    with ZipFile(BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > 256 or sum(m.file_size for m in members) > LIMIT:
            raise ValueError('Excessive EPO archive')
        files: dict[str, bytes] = {}
        for m in members:
            if m.flag_bits & 1 or m.compress_type not in (0, 8):
                raise ValueError('Unsupported archive encoding')
            if m.filename in ('TOC.xml', 'disclaimer.txt'):
                continue
            if m.filename in files or not re.fullmatch(r'[a-zA-Z0-9_-]+\.(xml|pdf|tif|png)', m.filename):
                raise ValueError('Unexpected archive member')
            files[m.filename] = archive.read(m)
        for ext in ('xml', 'pdf'):
            items = [v for k, v in files.items() if k.endswith('.' + ext)]
            if expected is None and ext == 'pdf' and not items:
                continue
            if len(items) != 1 or (expected is not None and digest(items[0]) != expected[ext]):
                raise ValueError('Mismatched EPO package')
        return files


def png(data: bytes) -> bytes:
    with Image.open(BytesIO(data), formats=['TIFF', 'PNG']) as im:
        if im.width * im.height > 25_000_000 or im.n_frames != 1:
            raise ValueError('Invalid EPO image')
        out = BytesIO()
        im.save(out, format='PNG')
        return out.getvalue()


def load(cache: Cache, folder: Path, edition: str) -> None:
    pin = CATALOG[edition]
    raw = checked(folder / (edition + '.xml'), pin['xml'])
    root = epo.parse(raw, edition, pin['date'])
    base = ('https://data.epo.org/publication-server/rest/v1.2/patents/' +
            edition[:9] + 'NW' + edition[9:] + '/document.')
    record = dict(edition=edition, number=edition[:9], metadata=epo.metadata(root, pin['date']),
                  xml=dict(sha256=cache.put(raw), url=base+'xml', at='2026-12-23'))
    if 'pdf' in pin:
        try:
            pdf = checked(folder / (edition + '.pdf'), pin['pdf'])
            record['pdf'] = dict(sha256=cache.put(pdf), url=base+'pdf', at='2026-12-23')
        except (ValueError, OSError):
            pass  # Preserve independent XML even if its companion is damaged.
    # Reviewed all 17 pages of this exact Phase A PDF, including the search report.
    if edition == 'EP0143580A1' and 'pdf' in record and root.find('drawings') is None:
        record['drawings'] = dict(version='epo-no-sheets-1:' + pin['pdf'], sheets=[],
                                  warning='', confirmed_absent=True)
    illustrations: dict[str, str] = {}
    if 'zip' in pin:
        try:
            files = unpack(checked(folder / (edition + '.zip'), pin['zip']), pin)
            names = root.xpath('./drawings/figure/img/@file')
            if len(names) != pin['images'] or len(set(names)) != len(names):
                raise ValueError('Drawing count mismatch')
            sheets = [dict(page=i, printed=None, sha256=cache.put(png(files[name])))
                      for i, name in enumerate(names, 1)]
            record['drawings'] = dict(version='epo-images-1:' + pin['zip'], sheets=sheets, warning='')
            for name in root.xpath('./abstract//img/@file'):
                illustrations[name] = b64encode(png(files[name])).decode('ascii')
        except (ValueError, KeyError, BadZipFile, OSError):
            pass  # Missing drawings are reported independently in the manifest.
    if root.find('description') is not None or root.find('claims') is not None:
        paired = 'pdf' in record
        doc = epo.normalize(root, edition, pin['xml'], pin['labels'] if paired else 0,
                            reviewed_split=paired, illustrations=illustrations)
        record['text'] = dict(sha256=cache.put(doc.serialize().encode()),
                              version=epo.VERSION + ':' + pin['xml'],
                              warnings=sorted({d.code for d in doc.diagnostics}))
    cache.publish(record)


class EuropeanPreview(Reader):
    ep_preview = True

    def __init__(self, cache: Cache):
        super().__init__(cache, offline=True, fetch=self.offline_only)

    @staticmethod
    def offline_only(*args: object) -> None:
        raise RuntimeError('The EPO preview does not permit network retrieval')

    def open(self, value: str, mode: str = 'open', *, before_fetch: Callable | None = None) -> dict:
        record = self.cache.find(key(value))
        if not record:
            raise LookupError('EP publication unavailable offline')
        return self.describe(record, {})

    def private_snapshot(self, cache: MemoryCache, value: str, mode: str) -> dict:
        cache.seed(self.cache, key(value))
        return EuropeanPreview(cache).open(value, mode)


def preview(cache: Cache, folder: Path) -> EuropeanPreview:
    for edition in CATALOG:
        try:
            load(cache, folder, edition)
        except (ValueError, OSError) as exc:
            print(f'{edition} withheld · {exc}')
    if not cache.editions():
        raise ValueError('No verified EPO records in study folder')
    return EuropeanPreview(cache)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        reader = preview(Cache(Path(temp)), args.folder)
        app = create_app(reader, session_tick=lambda: None)
        uvicorn.run(app, host='127.0.0.1', port=18682, access_log=False)
