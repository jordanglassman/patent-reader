"""Compare independent page annotations to the detector's output for this snapshot."""
import csv
import json
import sys
from pathlib import Path

from drawings import digest


def verify(evidence, output):
    source = {}
    for line in (evidence/'requests.jsonl').read_text().splitlines():
        event = json.loads(line)
        if event['name'] == 'uspto.pdf':
            source[event['key']] = event['sha256']
    with (evidence/'reference.csv').open() as stream:
        refs = list(csv.DictReader(stream))
    if set(source) != {r['key'] for r in refs} or len(refs) != len(source):
        raise ValueError('Reference set does not match snapshot')
    rows = []
    for ref in refs:
        key = ref['key']
        folder = output/key
        data = json.loads((folder/'index.json').read_text())
        if data['pdf_sha256'] != source[key] or data['page_count'] != int(ref['pages']):
            raise ValueError(f'{key} PDF changed')
        expected = list(range(int(ref['first']), int(ref['last'])+1)) if ref['first'] else []
        actual = []
        for item in data['sheets']:
            if item['sha256'] != digest(folder/item['file']):
                raise ValueError(f'{key} PNG changed')
            actual.append(item['page'])
        status = 'review' if data['warning'] else 'sequence'
        if status == 'sequence' and any(
            item['printed'] != [i, len(expected)] for i, item in enumerate(data['sheets'], 1)
        ):
            raise ValueError(f'{key} inconsistent labels')
        rows.append([key, len(expected), len(actual), len(set(expected)-set(actual)),
                     len(set(actual)-set(expected)), actual == expected, status])
    with (output/'comparison.csv').open('w') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(['key','expected','extracted','missed','extra','order_matches','status'])
        writer.writerows(rows)
    print(len(rows), 'records,', sum(r[2] for r in rows), 'images,',
          sum(r[-1]=='review' for r in rows), 'review flags')
    return all(r[-2] for r in rows)


if __name__ == '__main__':
    sys.exit(0 if verify(Path(sys.argv[1]), Path(sys.argv[2])) else 1)
