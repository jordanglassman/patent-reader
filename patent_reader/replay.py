"""Seed a local cache from logged M1 inputs, without outbound requests."""
import argparse
import csv
import json
from pathlib import Path

from .cache import Cache, digest
from .service import Reader
from .sources import Download, identifier


class Snapshot:
    def __init__(self, root: Path, evidence: Path):
        self.root = root
        with (evidence / 'observations.csv').open() as stream:
            self.keys = {row['edition']: row['key'] for row in csv.DictReader(stream) if row['edition']}
        self.events = {}
        with (evidence / 'requests.jsonl').open() as stream:
            for line in stream:
                event = json.loads(line)
                if event.get('status') == 200:
                    self.events[event['key'], event['name']] = event

    def __call__(self, edition: str, kind: str) -> Download:
        key = self.keys[edition]
        if identifier(key) != key:
            raise ValueError('Invalid snapshot key')
        name = {'html': 'record.html', 'pdf': 'uspto.pdf'}[kind]
        event = self.events.get((key, name))
        if not event:
            raise ValueError('No successful request')
        data = (self.root / key / name).read_bytes()
        if digest(data) != event['sha256']:
            raise ValueError('Snapshot digest mismatch')
        return Download(data, event['url'], event['at'])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('evidence', type=Path)
    parser.add_argument('cache', type=Path)
    parser.add_argument('editions', nargs='*')
    args = parser.parse_args()
    source = Snapshot(args.snapshot, args.evidence)
    reader = Reader(Cache(args.cache), fetch=source)
    for edition in args.editions or source.keys:
        if edition not in source.keys:
            parser.error(f'Unknown snapshot edition {edition}')
        result = reader.open(edition)
        print(edition, result['status'], result['errors'], flush=True)


if __name__ == '__main__':
    main()
