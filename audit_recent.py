"""Offline recent-application replay. Reads only hash-pinned public snapshots."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import json
import re
import csv
import subprocess
from io import BytesIO
from datetime import date

from lxml import html
from PIL import Image

from patent_reader.cache import Cache, digest
from patent_reader.service import Reader
from patent_reader.sources import Download
from patent_reader.representative import representative

ROOT = Path('runs/recent100')
LOG = Path('evidence/recent100')


def events():
    return {(r['key'], r['kind']): r for r in
            map(json.loads, (LOG / 'requests.jsonl').read_text().splitlines())}


def replay(key):
    refs = events()
    folder = ROOT / key

    def fetch(edition, kind):
        assert edition == key
        ref = refs[key, kind]
        if 'error' in ref:
            raise OSError(ref['error'])
        data = (folder / kind).read_bytes()
        assert digest(data) == ref['sha256']
        return Download(data, 'offline:' + kind, ref['at'])

    cache = Cache(folder / 'cache')
    doc = Reader(cache, fetch).open(key)
    for kind in ('html', 'pdf'):
        if kind in doc and doc[kind]['sha256'] != refs[key, kind].get('sha256'):
            raise ValueError(f'Unexpected cached {kind} for {key}')
    if doc.get('drawings', {}).get('sheets'):
        doc['representative'] = representative(cache, doc)
    return check(key, doc, cache)


def content(node):
    """Include stored source-only labels in their original position for comparison."""
    attrs = node['attributes']
    parts = [content(c) for c in node['children']]
    if 'hidden_label' in attrs:
        parts.insert(int(attrs['hidden_label_index']), attrs['hidden_label'])
    return attrs.get('inline_prefix', '') + node['text'] + ''.join(parts)


def cover_check(folder, meta):
    # Read only bibliographic fields on the left of the front page.
    crop = subprocess.check_output(['pdftoppm', '-singlefile', '-scale-to', '2600',
            '-x', '225', '-y', '355', '-W', '775', '-H', '1020', '-gray', folder/'pdf'])
    text = subprocess.run(['tesseract', 'stdin', 'stdout', '--psm', '6'],
            input=crop, check=True, capture_output=True, timeout=30).stdout.decode()
    numbers = re.findall(r'\b[0-9]{2}/[0-9]{3},[0-9]{3}\b', text)
    number = (meta.get('application_number') or '').removeprefix('US')
    filing = meta.get('filing_date')
    day = date.fromisoformat(filing) if filing else None
    date_seen = bool(day and re.search(day.strftime('%b') + r'[a-z]*\.?\s*0?' +
                     str(day.day) + r',?\s*' + str(day.year), text))
    return number in numbers, date_seen


def check(key, m, cache):
    folder = ROOT / key
    raw = (folder/'html').read_bytes()
    if digest(raw) != m['html']['sha256'] or ('pdf' in m and
            digest((folder / 'pdf').read_bytes()) != m['pdf']['sha256']):
        raise ValueError(f'Changed snapshot for {key}')
    source = html.fromstring(raw.decode())
    tree = json.loads(cache.read(m['text']['sha256']))
    assert tree['edition'] == key == m['edition'] and tree['source_sha256'] == digest(raw)
    matches = []
    for name in ('abstract', 'description', 'claims'):
        blocks = source.xpath(f'//section[@itemprop="{name}"]//*[@itemprop="content"]')
        stored = [s for s in tree['sections'] if s['kind'] == name]
        if len(blocks) == len(stored) == 1 and blocks[0].text_content().split() == content(stored[0]).split():
            matches.append(name)

    def dc(field, predicate=''):
        return [' '.join(v.split()) for v in source.xpath(
            f'//meta[@name="DC.{field}"{predicate}]/@content')]

    meta = m['metadata']
    mismatch = [name for name, check in (
        ('title', dc('title') == [meta['title']]),
        ('inventors', dc('contributor', ' and @scheme="inventor"') == meta['inventors']),
        ('filing', dc('date', ' and @scheme="dateSubmitted"') == [meta['filing_date']]),
        ('publication', dc('date', ' and not(@scheme)') == [meta['publication_date']]),
    ) if not check]
    drawing = m.get('drawings', {})
    sheets = drawing.get('sheets', [])
    pages = [s['page'] for s in sheets]
    sequence = bool(pages and pages == list(range(pages[0], pages[0]+len(pages))) and
                    all(s['printed'] == [i, len(pages)] for i, s in enumerate(sheets, 1)))
    for s in sheets:
        with Image.open(BytesIO(cache.read(s['sha256']))) as image:
            image.load()
    rep = (m.get('representative') or {}).get('page')
    assert not rep or rep in pages
    number, filing = cover_check(folder, meta) if 'pdf' in m else (None, None)
    return dict(edition=key, date=meta['publication_date'], **m['status'],
                error=' '.join(m['errors'].values()), warnings=' '.join(m['text']['warnings']),
                matching_sections=len(matches), dc_discrepancy=' '.join(mismatch),
                named_applicant=bool(meta['applicants']), cover_number=number, cover_filing=filing,
                sheets=len(sheets), sequence=sequence, representative_page=rep, ready=m['complete'])


def main() -> None:
    keys = (LOG / 'manifest.txt').read_text().splitlines()
    if len(keys) != 100 or len(set(keys)) != 100 or not all(
            re.fullmatch(r'US[0-9]{11}A1', key) for key in keys):
        raise ValueError('Expected 100 distinct US application publication IDs')
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(replay, keys))
    with (ROOT / 'replay.csv').open('w') as output:
        writer = csv.DictWriter(output, list(rows[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows), 'records,', sum(row['ready'] for row in rows), 'ready')


if __name__ == '__main__':
    main()
