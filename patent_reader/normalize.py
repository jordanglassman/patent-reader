"""Produce offline JSON documents and an audit CSV from a retrieval snapshot."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Iterator

from .google_html import normalize
from .model import Document


def documents(snapshot: Path, evidence: Path) -> Iterator[Document]:
    hashes = {}
    with (evidence / 'requests.jsonl').open() as stream:
        for line in stream:
            event = json.loads(line)
            if event.get('status') == 200 and event.get('name') == 'record.html':
                hashes[event['key']] = event['sha256']
    with (evidence / 'observations.csv').open() as stream:
        for row in csv.DictReader(stream):
            key, edition = row['key'], row['edition']
            if not all(re.fullmatch('US[A-Z0-9]+', value) for value in (key, edition)):
                raise ValueError(f'Unresolved record {key!r} / {edition!r}')
            path = snapshot / key / 'record.html'
            data = path.read_bytes() if path.is_file() else None
            if data is not None and hashlib.sha256(data).hexdigest() != hashes.get(key):
                raise ValueError(f'Unverified HTML snapshot for {key}')
            yield normalize(data, edition)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('snapshot', 'evidence', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    report = csv.writer(sys.stdout, lineterminator='\n')
    report.writerow(['edition', 'revision', 'sections', 'claim_blocks', 'paragraph_labels',
                     'math', 'tables', 'warnings'])
    for doc in documents(args.snapshot, args.evidence):
        (args.output / f'{doc.edition}.json').write_text(doc.serialize(), encoding='utf-8')
        counts = Counter(node.kind for node in doc.walk())
        warnings = Counter(w.code for w in doc.diagnostics)
        report.writerow([doc.edition, doc.revision, ' '.join(n.kind for n in doc.sections),
                         counts['claim'], sum(bool(n.label) for n in doc.walk('paragraph')),
                         counts['math'], counts['table'],
                         ' '.join(f'{k}={v}' for k, v in sorted(warnings.items()))])


if __name__ == '__main__':
    main()
