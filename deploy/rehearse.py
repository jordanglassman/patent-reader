"""Offline, disposable archive and host-loss drill. Run from the repository root."""
import asyncio
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from time import monotonic


def require(condition: bool, stage: str) -> None:
    if not condition:
        raise RuntimeError('Recovery check failed at ' + stage)


async def exercise(source: Path, scratch: Path) -> None:
    # Imported only inside the extracted release, with the source tree off sys.path.
    import httpx
    from patent_reader import admin, api
    from patent_reader.cache import Cache
    from patent_reader.cache_stats import inventory
    from patent_reader.invitations import Invitations
    from patent_reader.replay import Snapshot
    from patent_reader.service import Reader

    require(Path(api.__file__).resolve().parent == Path.cwd()/'patent_reader', 'isolated runtime')
    origin = 'https://rehearsal.invalid'
    snapshot = scratch/'snapshot'
    snapshot.mkdir(mode=0o700)
    sample = Snapshot(source/'runs/20261212T193126Z', source/'evidence/2026-12-12')
    writer = Reader(Cache(snapshot/'cache'), fetch=sample)
    editions = ('US12500000B2', 'US20010000001A1')
    for edition in editions:
        require(writer.open(edition)['complete'], 'seed')
    old = Invitations(snapshot/'access.db', origin)
    stale = old.issue().split('#')[1]
    operator = admin.issue(old).split('#')[1]
    pair = old.redeem(old.issue().split('#')[1])
    require(bool(pair), 'fixture admission')
    old.configure(0, 5, 0)
    # Restore cache only. Leave the old access database quarantined.
    restored = scratch/'restored'
    restored.mkdir(mode=0o700)
    cache = Cache(shutil.copytree(snapshot/'cache', restored/'cache'))
    require(inventory(cache)['missing'] == 0, 'cache references')
    store = Invitations(restored/'access.db', origin)
    require(store.entrance()['level'] == 6 and not store.recognize(*pair), 'fresh policy')
    app = api.create_app(Reader(cache, offline=True), access=store)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin,
                                 headers={'Origin': origin}) as client:
        for route, code in [('/access/redeem', stale), ('/admin/activate', operator)]:
            require((await client.post(route, content=code)).status_code == 403, 'stale credentials')
        record, url = store.issue_record('disposable', 1)
        require((await client.post('/access/redeem', content=url.split('#')[1])).status_code == 204, 'fresh link')
        require((await client.get('/')).status_code == 200, 'static reader')
        for edition in editions:
            doc = (await client.post('/v1/documents', json={'identifier': edition})).json()
            require(doc['edition'] == edition and doc['complete'], 'offline open')
            for key in ('pdf', 'text'):
                asset = await client.get(doc[key]['href'])
                require(asset.is_success and asset.content == cache.read(doc[key]['sha256']), 'asset integrity')
        token = (await client.post('/v1/private')).json()['token']
        headers = {'X-Reader-Session': token}
        require((await client.post('/v1/private/end', headers=headers)).status_code == 204, 'private exit')
        require((await client.post('/v1/private/documents', headers=headers,
                                   json={'identifier': editions[0]})).status_code == 410, 'expired tab')
        store.revoke(record)
        require((await client.get('/v1/library')).status_code == 401, 'revocation')


def main() -> None:
    from deploy.package import build
    from deploy.rollback import verify
    start = monotonic()
    with TemporaryDirectory() as tmp:
        scratch = Path(tmp).resolve()
        archive = scratch/'candidate.tar.gz'
        digest = build(archive)
        verify(archive, digest, Path('web/dist'))
        runtime = scratch/'release'
        with tarfile.open(archive) as package:
            package.extractall(runtime, filter='data')
        require(not any(runtime.glob('odp*')) and not (runtime/'runs').exists(), 'package scope')
        subprocess.run([sys.executable, '-IB', str(Path(__file__).resolve()), '--extracted', str(scratch)],
                       cwd=runtime, check=True, timeout=180)
    print(f'Offline archive recovery passed in {monotonic()-start:.1f}s. No deployed host checked.')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--extracted':
        scratch = Path(sys.argv[2])
        require(Path.cwd() == scratch/'release' and (scratch/'candidate.tar.gz').is_file(), 'scratch directory')
        sys.path.insert(0, str(Path.cwd()))
        asyncio.run(exercise(Path(__file__).resolve().parents[1], scratch))
    else:
        main()
