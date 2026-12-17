"""Build the reader's public test pool from hash-pinned retrieval evidence."""
from collections import defaultdict
from collections.abc import Iterator
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re

from lxml import html

from patent_reader.sources import inspect_html

OUTPUT = Path('web/src/randomEditions.json')
LATEST = OUTPUT.with_name('latestApplications.json')
SAMPLE = Path('evidence/random-applications.json')
EDITION = re.compile(r'US(?:[1-9][0-9]{0,7}(?:A|B[12])|[12][0-9]{10}A[19])')


def snapshots() -> Iterator[tuple[str, Path, str]]:
    # Never include the personal Library in a distributable artifact.
    log = Path('evidence/2026-12-12/requests.jsonl')
    for row in map(json.loads, log.read_text().splitlines()):
        if row.get('name') == 'record.html' and row.get('status') == 200:
            yield row['key'], Path('runs/20261212T193126Z') / row['key'] / 'record.html', row['sha256']
    for i in range(1, 5):
        entries = json.loads(Path(f'evidence/folio{i}/inputs.json').read_text())
        for key, entry in entries.items():
            if 'sha256' in entry.get('html', {}):
                yield key, Path(f'runs/folio{i}') / key / 'html', entry['html']['sha256']
    for key, entry in json.loads(SAMPLE.read_text()).items():
        yield key, Path('runs/random') / key, entry['sha256']


def publications(data: bytes) -> Iterator[tuple[str, date]]:
    root = html.fromstring(data, parser=html.HTMLParser(encoding='utf-8', no_network=True))
    for row in root.xpath('//tr[.//*[@itemprop="publicationDate"]]'):
        number = row.xpath('normalize-space(.//*[@itemprop="publicationNumber"])')
        if not EDITION.fullmatch(number) or f'/patent/{number}/en' not in row.xpath('.//a/@href'):
            continue
        published = row.xpath('normalize-space(.//*[@itemprop="publicationDate"])')
        try:
            yield number, date.fromisoformat(published)
        except ValueError:
            continue


def catalog() -> tuple[list[str], list[str]]:
    direct = set()
    sample = json.loads(SAMPLE.read_text())
    dates = defaultdict(set)
    for key, path, expected in snapshots():
        data = path.read_bytes()
        if sha256(data).hexdigest() != expected:
            raise ValueError(f'Changed retrieval snapshot for {key}')
        edition, metadata = inspect_html(data, key)
        if key in sample and metadata['publication_date'] != sample[key]['publication_date']:
            raise ValueError(f'Changed publication date for {key}')
        direct.add(edition)
        if metadata['publication_date']:
            dates[edition].add(date.fromisoformat(metadata['publication_date']))
        for number, published in publications(data):
            dates[number].add(published)
    verified = {n: next(iter(days)) for n, days in dates.items() if len(days) == 1}
    applications = {n for n in verified if n.endswith(('A1', 'A9'))}
    latest = max(verified[n] for n in applications)
    recent = sorted(n for n in applications if latest - verified[n] <= timedelta(days=35))
    # Keep directly inspected grants and sample the rest without favoring low numbers.
    grants = sorted(verified.keys() - applications,
                    key=lambda n: (n not in direct, sha256(n.encode()).digest()))
    return sorted(applications.union(grants[:400])), recent


if __name__ == '__main__':
    editions, recent = catalog()
    OUTPUT.write_text(json.dumps(editions, indent=2) + '\n')
    LATEST.write_text(json.dumps(recent, indent=2) + '\n')
    print(f'{len(editions)} published US editions including {len(recent)} recent applications')
