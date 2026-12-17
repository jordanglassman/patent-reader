"""Acquire the fixed holdout serially from the public USPTO PDF endpoint."""
from pathlib import Path
import json
from probe import fetch

root = Path('runs/holdout50')
evidence = Path('evidence/holdout50')


def download():
    root.mkdir(parents=True, exist_ok=True)
    for key in (evidence/'keys.txt').read_text().splitlines():
        folder = root/key
        folder.mkdir(exist_ok=True)
        if (folder/'ready').exists():
            continue
        url = 'https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/' + key[2:].zfill(7)
        data = fetch(folder, 'uspto.pdf', url)
        if data in (401, 403, 429):
            raise RuntimeError(f'Access stopped at {key}')
        if isinstance(data, bytes) and data.startswith(b'%PDF-'):
            (folder/'ready').touch()
        else:
            print('Check', key, flush=True)
    with (root/'requests.jsonl').open('w') as out:
        for path in sorted(root.glob('US*/events.jsonl')):
            for event in path.read_text().splitlines():
                print(json.dumps(dict(key=path.parent.name, **json.loads(event))), file=out)


if __name__ == '__main__':
    download()
