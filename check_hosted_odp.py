"""Manual, fixed-sample pilot smoke test. No listener, cloud host or production access."""
import getpass
import json
import logging
import os
from pathlib import Path
import resource
import sys
from tempfile import TemporaryDirectory
import warnings

ROOT = Path(__file__).resolve().parent
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from patent_reader import admin, sources
from patent_reader.api import create_app
from patent_reader.cache import Cache
from patent_reader.invitations import Invitations
from patent_reader.odp_controls import Controls
from patent_reader.odp_reader import PilotReader
from redbook_replay import samples

ORIGIN = 'https://pilot.invalid'
PANEL = ('US12500000B2', 'US20260000001A1')


def require(condition: bool) -> None:
    if not condition:
        raise RuntimeError('Check failed')


def check(controls: Controls, root: Path) -> None:
    fixtures = {s.edition: s for s in samples() if s.edition in PANEL}

    def blocked(key: str, kind: str) -> sources.Download:
        if kind == 'html':
            raise OSError('Simulated Google failure')
        return sources.Download(fixtures[key].pdf(), 'https://fixture.invalid/pdf', 'saved')

    reader = PilotReader(Cache(root/'cache'), controls)
    reader.fetch = blocked
    store = Invitations(root/'test.db', ORIGIN, pilot=True)
    app = create_app(reader, access=store)
    admin_client, guest = (TestClient(app, base_url=ORIGIN, headers={'origin': ORIGIN}) for _ in range(2))
    require(admin_client.post('/admin/activate', content=admin.issue(store).split('#')[1]).status_code == 204)
    store.pause(False)
    require(guest.post('/access/redeem', content=store.issue().split('#')[1]).status_code == 204)
    store.pause(True)
    require(admin_client.post('/admin/odp', json=dict(action='enable', revision=controls.generation())).status_code == 204)
    for edition in PANEL:
        response = guest.post('/v1/documents', json=dict(identifier=edition))
        require(response.status_code == 200)
        doc = response.json()
        require(doc['edition'] == edition and doc['text']['version'].endswith(':google-fallback'))
        require(doc['metadata']['publication_date'] == fixtures[edition].date)
        require(doc['pdf']['sha256'] == fixtures[edition].pdf_digest)
        require(guest.get(doc['text']['href']).json()['edition'] == edition)
        counts = controls.snapshot()['counts']
        warm = guest.post('/v1/documents', json=dict(identifier=edition))
        require(warm.json()['revision'] == doc['revision'] and controls.snapshot()['counts'] == counts)
    require(admin_client.post('/admin/odp', json=dict(action='disable', revision=0)).status_code == 204)
    require(not controls.snapshot()['enabled'])


def main() -> None:
    if sys.argv[1:] != ['--personal'] or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit('Run the personal check from Terminal.')
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    logging.disable(logging.CRITICAL)
    warnings.simplefilter('error', getpass.GetPassWarning)
    result = dict(passed=False)
    print('Local hosted ODP check. Two public documents, at most eight USPTO requests.')
    print('No production traffic. Ctrl-C cancels. Input is hidden.', flush=True)
    try:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            key = getpass.getpass('Personal USPTO ODP API key: ')
            if not key:
                return
            controls = Controls(root/'limits.db', key)
            del key
            controls.change('limits', 0, limits=(8,8))
            try:
                check(controls, root)
                result['passed'] = True
            finally:
                status = controls.snapshot()
                result.update(counts=status['counts'], status=status['status'])
                controls.change('forget')
    except Exception:
        pass
    path = ROOT/'runs'/'hosted-odp-result.json'
    with path.open('x') as f:
        json.dump(result, f)
    print('Check passed.' if result['passed'] else 'Check did not pass. Return to Codex for review.')


if __name__ == '__main__':
    main()
