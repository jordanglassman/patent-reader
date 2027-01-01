"""Build a small public crosswalk from explicitly selected public validation inputs."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from patent_reader.family import supported
from patent_reader.sources import inspect_html


def build(records: list[tuple[str, bytes]]) -> dict[str, list[str]]:
    serials: dict[str, set[str]] = defaultdict(set)
    for edition, source in records:
        if not supported(edition):
            continue
        _, meta = inspect_html(source, edition)
        serial = meta['application_number']
        if serial and re.fullmatch(r'US[0-9]{2}/[0-9]{3},[0-9]{3}', serial):
            serials[edition].add(serial[2:])
    result: dict[str, list[str]] = defaultdict(list)
    for edition, numbers in sorted(serials.items()):
        if len(numbers) == 1:
            result[next(iter(numbers))].append(edition)
    return dict(sorted(result.items()))


def load(path: Path) -> tuple[str, bytes]:
    if path.suffix == '.html':
        return path.stem, path.read_bytes()
    record = json.loads(path.read_bytes())
    digest = record['html']['sha256']
    if not re.fullmatch('[a-f0-9]{64}', digest):
        raise ValueError('Invalid source hash')
    source = (path.parent/'objects'/digest).read_bytes()
    if sha256(source).hexdigest() != digest:
        raise ValueError('Source mismatch')
    return record['edition'], source


if __name__ == '__main__':
    if not sys.argv[1:]:
        raise SystemExit('Provide reviewed public document.json or EDITION.html inputs')
    index = build([load(Path(arg)) for arg in sys.argv[1:]])
    print('{\n' + ',\n'.join(f'  "{k}": {json.dumps(v)}' for k, v in index.items()) + '\n}')
