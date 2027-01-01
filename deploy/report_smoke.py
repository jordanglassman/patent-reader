"""Check report delivery on disposable admissions only. Use no real reader data."""
from pathlib import Path
import os
import sys
import tempfile
import time

import httpx

sys.path.insert(0, str(Path.cwd()))
from patent_reader import github_reports as gh
from patent_reader.api import create_hosted_app
from patent_reader.invitations import Invitations


def simulate():
    rows = []

    def reply(request):
        import json
        if request.method == 'GET':
            if request.url.path.endswith('/issues'):
                return httpx.Response(200, json=[])  # Simulate delayed listing.
            if request.url.path.endswith('/issues/1'):
                return httpx.Response(200, json=rows[0])
            return httpx.Response(200, json=dict(id=gh.REPO_ID, full_name=gh.REPOSITORY,
                                  private=True, visibility='private', has_issues=True, archived=False))
        data = json.loads(request.content)
        if request.method == 'POST':
            rows.append(dict(number=len(rows)+1, state='open', **data))
            return httpx.Response(201, json=rows[-1])
        assert request.method == 'PATCH' and len(rows) == 1
        rows[0].update(data)
        return httpx.Response(200, json=rows[0])

    gh.GitHubReports.client = lambda self: httpx.Client(transport=httpx.MockTransport(reply))
    gh.RUNTIME = Path(os.environ['PATENT_READER_ACCESS_DB']).parent/'synthetic'
    gh.RUNTIME.write_text('github_pat_'+'x'*30)
    gh.RUNTIME.chmod(0o400)
    import uvicorn
    uvicorn.run(create_hosted_app(), host='127.0.0.1', port=8000, access_log=False)


def run(stage):
    from contextlib import ExitStack
    import subprocess
    import ssl
    origin = 'https://localhost:24762' if stage else 'https://citedref.com'
    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        os.environ.update(PATENT_READER_CACHE=folder+'/cache', PATENT_READER_OFFLINE='0',
                          PATENT_READER_ACCESS_DB=folder+'/pilot.db', PATENT_READER_PILOT='1',
                          PATENT_READER_ORIGIN=origin, PATENT_READER_GITHUB_REPORTS='1',
                          PATENT_READER_AUTOMATIC_REPORTS='1')
        store = Invitations.configured()
        store.pause(False)
        if stage:
            process = subprocess.Popen([sys.executable, '-IB', __file__, 'simulate'])
            stack.callback(process.wait, timeout=8)
            stack.callback(process.terminate)
            client = httpx.Client(base_url=origin, verify=ssl.create_default_context(cafile='/tmp/cert'),
                                  trust_env=False)
        else:
            from fastapi.testclient import TestClient
            client = TestClient(create_hosted_app(), base_url=origin)
        path = '/v1/bug-reports'
        with client:
            client.headers['Origin'] = origin
            for _ in range(100):
                try:
                    if client.get(path).status_code == 401:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(.1)
            else:
                raise RuntimeError('Missing admission gate')
            assert client.post('/access/redeem', content=store.issue().split('#')[1]).status_code == 204
            assert client.get(path).json() == dict(enabled=True, automatic=True, delivery='github')
            assert client.get('/v1/library').json()['reportDelivery'] == 'github'
            sample = ('Cited References bug report\nStage: Reader startup\nServer: online · Reader API v1\n'
                      'Reproduce: Synthetic deployment check\nObserved: Release smoke test ' +
                      os.environ['REPORT_CHECK_ID'] + '\nExpected: Two submissions, one private test issue.')
            data = dict(diagnostics=sample)
            path += '/automatic'
            assert client.post(path, headers={'X-Reader-Session':'private'}, json=data).status_code == 403
            first = client.post(path, json=data)
            assert first.status_code == 204
            time.sleep(1.2)
            second = client.post(path, json=data)
            assert second.status_code == 204
            assert first.headers['X-Report-Reference'] == second.headers['X-Report-Reference']
            print('Verified private reporting', first.headers['X-Report-Reference'], flush=True)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError
    mode, = sys.argv[1:]
    if mode == 'simulate':
        simulate()
    elif mode in ('stage', 'live'):
        run(mode == 'stage')
    else:
        raise ValueError
