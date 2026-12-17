"""Start two offline server processes and compare cached aliases and asset digests."""
import argparse
import csv
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import httpx

from patent_reader.cache import digest


def check(root: Path, editions: list[str]) -> list[dict]:
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        command = [sys.executable, '-m', 'uvicorn', 'patent_reader.api:create_app',
                   '--factory', '--fd', str(listener.fileno()), '--no-access-log', '--log-level', 'error']
        env = dict(os.environ, PATENT_READER_OFFLINE='1', PATENT_READER_CACHE=str(root))
        server = subprocess.Popen(command, env=env, pass_fds=(listener.fileno(),))
        try:
            with httpx.Client(base_url=f'http://127.0.0.1:{port}', trust_env=False, timeout=60) as client:
                for _ in range(100):
                    if server.poll() is not None:
                        raise RuntimeError('Server exited')
                    try:
                        client.get('/openapi.json').raise_for_status()
                        break
                    except httpx.ConnectError:
                        time.sleep(.1)
                else:
                    raise RuntimeError('Server startup timed out')
                rows = []
                for edition in editions:
                    def resolve(key: str) -> dict:
                        return client.post('/v1/documents', json={'identifier': key}).raise_for_status().json()
                    doc = resolve(edition)
                    if doc['edition'] != edition or not doc['complete']:
                        raise ValueError(f'Incomplete or wrong edition for {edition}')
                    for alias in (doc['number'][2:], f'https://patents.google.com/patent/{edition}/en'):
                        if resolve(alias) != doc:
                            raise ValueError('Inconsistent alias')
                    sheets = doc['drawings']['sheets']
                    for item in [doc['pdf'], doc['text'], *sheets]:
                        data = client.get(item['href']).raise_for_status().content
                        if digest(data) != item['sha256']:
                            raise ValueError('Damaged asset')
                    rows.append(dict(edition=edition, revision=doc['revision'], html=doc['html']['sha256'],
                                     pdf=doc['pdf']['sha256'], sheets=len(sheets), assets=2+len(sheets)))
                return rows
        finally:
            server.terminate()
            server.wait(timeout=10)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cache', type=Path)
    parser.add_argument('editions', nargs='+')
    args = parser.parse_args()
    rows = check(args.cache, args.editions)
    if rows != check(args.cache, args.editions) or len({r['revision'] for r in rows}) != len(rows):
        raise ValueError('Revision mismatch')
    report = csv.DictWriter(sys.stdout, list(rows[0]), lineterminator='\n')
    report.writeheader()
    report.writerows(rows)
