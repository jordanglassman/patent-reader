"""Level 2C. Local terminal only, no web server or persistent reader cache."""
import getpass
import json
import os
from pathlib import Path
import resource
import shutil
import sys
from tempfile import TemporaryDirectory, NamedTemporaryFile
from time import monotonic
import warnings

import httpx

ROOT = Path(__file__).resolve().parent
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from patent_reader.odp_local import Provider
from odp_preview import LocalReader, VERSION
from patent_reader import sources
from patent_reader.cache import Cache
from patent_reader.service import FAILURES, Reader, Unresolved
from redbook_replay import Sample, samples

HOME = ROOT / 'runs/odp-level-2c'
# Indices in the digest-pinned Level 1C manifest. Keep older misses in the denominator.
GROUPS = {
    'recent_grants': (14, 15, 16, 17, 18, 19),
    'recent_applications': (20, 21, 22, 23, 24, 25),
    'historical_grants': (2, 3, 4, 5, 6, 7),
    'early_applications': (8, 9, 10, 11, 12, 13),
    'transition_grants': (26, 62, 61, 27, 43, 28),
    'other_xml': (0, 1, 34, 35, 36, 37),
}


def plan() -> list[tuple[str, Sample, tuple[str, str]]]:
    cases = list(samples())
    result = []
    for i in range(6):
        for j, (group, positions) in enumerate(GROUPS.items()):
            order = ('odp', 'html') if (i+j) % 2 == 0 else ('html', 'odp')
            result.append((group, cases[positions[i]], order))
    if len({s.edition for _, s, _ in result}) != 36:
        raise ValueError('Invalid benchmark manifest')
    return result


class TimedProvider(Provider):
    seconds = 0.0

    def resolve(self, identifier: str):
        start = monotonic()
        try:
            return super().resolve(identifier)
        finally:
            self.seconds += monotonic() - start


class PublicFetch:
    def __init__(self):
        self.events = []
        self.pause = None

    def __call__(self, key: str, kind: str) -> sources.Download:
        start = monotonic()
        event = dict(kind=kind)
        try:
            asset = sources.download(key, kind)
            event['bytes'] = len(asset.data)
            return asset
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            event['http'] = status
            if status in (401, 403, 429) or status >= 500:
                self.pause = f'{kind} HTTP {status}'
            raise
        finally:
            event['seconds'] = round(monotonic()-start, 4)
            self.events.append(event)


def measure(reader: Reader, provider: TimedProvider, public: PublicFetch,
            sample: Sample, phase: str) -> dict:
    calls, elapsed = provider.calls, provider.seconds
    public.events.clear()
    start = monotonic()
    try:
        record = reader.open(sample.edition, 'open' if phase == 'cold' else 'cached')
    except (Unresolved, LookupError, *FAILURES) as exc:
        info = dict(error=type(exc).__name__)
    else:
        text = record.get('text', {})
        xml = text.get('version', '').startswith(VERSION)
        info = dict(source='xml' if xml else 'html' if text else 'missing',
                    identity_ok=record['edition'] == sample.edition and
                    record.get('metadata', {}).get('publication_date') == sample.date,
                    xml_match=record['xml']['sha256'] == sample.xml_digest if xml else None,
                    status=record['status'], errors=record['errors'], preview=bool(record.get('preview')),
                    complete=record['complete'], warnings=text.get('warnings', []),
                    sheets=len(record.get('drawings', {}).get('sheets', [])),
                    revision=record['revision'])
    info.update(seconds=round(monotonic()-start, 4), odp_calls=provider.calls-calls,
                odp_seconds=round(provider.seconds-elapsed, 4), public=list(public.events),
                pause=provider.pause_reason or public.pause)
    return info


def run(provider: TimedProvider, cases: list[tuple[str, Sample, tuple[str, str]]]) -> None:
    with NamedTemporaryFile('w', dir=HOME, prefix='paired-', suffix='.jsonl', delete=False) as log:
        print('Local results', Path(log.name).name, flush=True)
        for index, (group, sample, order) in enumerate(cases, 1):
            print(f'{index}/{len(cases)} {sample.edition}', flush=True)
            for route in order:
                with TemporaryDirectory(dir=HOME) as tmp:
                    cache = Cache(Path(tmp))
                    reader = LocalReader(cache, provider) if route == 'odp' else Reader(cache)
                    public = PublicFetch()
                    reader.fetch = public
                    for phase in ('cold', 'warm'):
                        row = measure(reader, provider, public, sample, phase)
                        row.update(group=group, edition=sample.edition, date=sample.date,
                                   prior_xml=bool(sample.xml_digest), first=order[0], route=route, phase=phase)
                        print(json.dumps(row), file=log, flush=True)
                        if row['pause']:
                            raise SystemExit(f"Paused ({row['pause']}). Partial results saved.")
                        if phase == 'warm' and (row['public'] or row['odp_calls']):
                            raise SystemExit('Unexpected cached network access. Partial results saved.')
    print('Level 2C finished. Local results saved.')


def main() -> None:
    if not sys.stdin.isatty() or len(sys.argv) != 1:
        raise SystemExit('Use Level-2C.command in Terminal without arguments.')
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    warnings.simplefilter('error', getpass.GetPassWarning)
    cases = plan()
    HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    if shutil.disk_usage(HOME).free < 3 * 1024**3:
        raise SystemExit('Less than 3 GiB available.')
    print('36 public editions, two routes each. Control-C stops after saving completed measurements.')
    run(TimedProvider(getpass.getpass('Personal ODP key for this session only (hidden): ')), cases)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit('Stopped. Completed measurements remain local.') from None
    except Exception as exc:
        raise SystemExit('Benchmark stopped: '+type(exc).__name__) from None
