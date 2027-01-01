"""Exercise the installed hosted factory with disposable admissions and cache."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import httpx


def smoke() -> None:
    stage = len(sys.argv) == 2 and sys.argv[1] == 'stage'
    origin = 'https://localhost:24762' if stage else 'https://citedref.com'
    root = Path.cwd()
    sys.path.insert(0, str(root))
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        os.environ.update(PATENT_READER_CACHE=str(temp/'cache'), PATENT_READER_OFFLINE='1',
                          PATENT_READER_ORIGIN=origin, PATENT_READER_ACCESS_DB=str(temp/'pilot.db'),
                          PATENT_READER_PILOT='1')
        from patent_reader.invitations import Invitations
        store = Invitations.configured()
        store.pause(False)
        code = store.issue().split('#')[1]
        if stage:
            process = subprocess.Popen([sys.executable, "-B", "-m", "uvicorn", "patent_reader.api:create_hosted_app", "--factory", "--no-access-log"])
            import atexit
            atexit.register(process.terminate)
            import ssl
            context = ssl.create_default_context(cafile='/tmp/cert')
            client = httpx.Client(base_url=origin, verify=context, trust_env=False)
        else:
            from patent_reader.api import create_hosted_app
            from fastapi.testclient import TestClient
            client = TestClient(create_hosted_app(), base_url=origin)
        client.headers['Origin'] = origin
        with client:
            for _ in range(100):
                try:
                    if client.get('/v1/library').status_code == 401:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(.1)
            else:
                raise RuntimeError('Admission gate failed')
            assert client.post('/access/redeem', content=code).status_code == 204
            assert client.get('/v1/library').json()['filingIndex']
            session = client.post('/v1/private', json={}).json()
            assert session['filingIndex']
            headers = {'X-Reader-Session': session['token']}
            for prefix, auth in [('', {}), ('private/', headers)]:
                start = time.monotonic()
                answer = client.post('/v1/'+prefix+'filings', headers=auth, json={'serial':'18/680,514'})
                assert 'no-store' in answer.headers['cache-control']
                assert [r['edition'] for r in answer.json()] == ['US20250370996A1','US12530348B2']
                print(prefix or 'regular', round((time.monotonic()-start)*1000, 2), 'ms')
            assert client.post('/v1/private/end', headers=headers, json={}).status_code == 204
            assert client.post('/v1/private/filings', headers=headers, json={'serial':'18/680,514'}).status_code == 410


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Checks require assertions')
    smoke()
