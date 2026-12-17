"""Opt-in public retrieval for the frozen Folio benchmark. No map generation."""
import argparse
import json
from pathlib import Path
from time import sleep

import httpx

from patent_reader.cache import digest
from patent_reader.sources import download


def fetch(sample: str = 'folio1') -> None:
    for key in (Path('evidence') / sample / 'keys.txt').read_text().splitlines():
        folder = Path('runs') / sample / key
        folder.mkdir(parents=True, exist_ok=True)
        for kind in ('pdf', 'html'):
            file = folder / kind
            if file.exists():
                continue
            try:
                response = download(key, kind)
            except httpx.HTTPStatusError as error:
                print(key, kind, error.response.status_code, flush=True)
                if error.response.status_code in (401, 403, 429):
                    raise
            else:
                file.write_bytes(response.data)
                (folder / (kind+'.json')).write_text(json.dumps(dict(
                    url=response.url, at=response.at, sha256=digest(response.data))))
                print(key, kind, len(response.data), flush=True)
            sleep(2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", choices=("folio1", "folio2", "folio3", "folio4"), default="folio1")
    fetch(parser.parse_args().sample)
