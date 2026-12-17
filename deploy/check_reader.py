"""Check US20260380856A1 using two pre-downloaded public files. No network access."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from patent_reader.api import configure_pdf_tools
from patent_reader.cache import Cache
from patent_reader.folio_fonts import FONT, HEADER_FONT, italic_for
from patent_reader.representative import representative
from patent_reader.service import Reader
from patent_reader.sources import Download


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('html', type=Path)
    parser.add_argument('pdf', type=Path)
    args = parser.parse_args()
    configure_pdf_tools()
    edition = 'US20260380856A1'

    def fetch(key: str, kind: str) -> Download:
        if key != edition:
            raise ValueError('Unexpected publication')
        path = {'html': args.html, 'pdf': args.pdf}[kind]
        return Download(path.read_bytes(), 'offline:' + kind, 'local check')

    with TemporaryDirectory() as tmp:
        cache = Cache(Path(tmp))
        doc = Reader(cache, fetch).open(edition)
        print(doc['edition'], doc['status'], doc['errors'])
        pages = doc.get('drawings', {}).get('sheets', [])
        print('Sheets:', len(pages))
        if [s['printed'] for s in pages] != [[i, 23] for i in range(1, 24)]:
            raise SystemExit('Review the drawing sequence')
        tree = json.loads(cache.read(doc['text']['sha256']))
        if not doc['complete'] or tree['edition'] != edition:
            raise SystemExit('Review document diagnostics')
        print('Representative page:', (representative(cache, doc) or {}).get('page'))
        print('Folio regular, bold and italic:', FONT, HEADER_FONT, italic_for(FONT))
        if not all(face.is_file() for face in (FONT, HEADER_FONT, italic_for(FONT))):
            raise SystemExit('Install the full scan font family before deployment')
        print('Printed paragraph digit font present:', HEADER_FONT.is_file())
        print('Document processing passed. Citation accuracy requires separate testing.')


if __name__ == '__main__':
    main()
