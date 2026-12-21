"""Google-first personal reader. Intentionally excluded from the hosted package."""
from concurrent.futures import Future, ThreadPoolExecutor
from email.utils import parsedate_to_datetime
import getpass
import json
import os
from pathlib import Path
import resource
import shutil
import socket
import sys
from threading import Lock
import time
import warnings

import httpx
from lxml import etree, html
import uvicorn

ROOT = Path(__file__).resolve().parent
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from odp_admin import Operator, PATH
from odp_controls import Controls
from odp_local import Conflict, Missing, Unavailable
from odp_preview import LocalReader, PORT, Resolver, VERSION, local_app
from patent_reader import sources
from patent_reader.cache import Cache
from patent_reader.private import MemoryCache
from patent_reader.resources import jobs
from patent_reader.service import Reader, Unresolved

HOME = ROOT/'runs/odp-fallback'
WEB = HOME/'web'


def usable_text(tree: dict) -> bool:
    """Minor formatting warnings alone never justify an authenticated request."""
    if any(d['code'] in ('malformed_html', 'ambiguous_content', 'invalid_claim',
                         'orphan_claim_text', 'claim_count_conflict', 'duplicate_section')
           for d in tree['diagnostics']):
        return False

    def has_text(node: dict) -> bool:
        return bool(node['text'].strip()) or any(map(has_text, node['children']))

    def has_claim(node: dict) -> bool:
        return (node['kind']=='claim' and has_text(node)) or any(map(has_claim, node['children']))

    sections = {s['kind']: s for s in tree['sections']}
    return ('description' in sections and has_text(sections['description'])
            and 'claims' in sections and has_claim(sections['claims']))


def cooldown(response: httpx.Response) -> float:
    value = response.headers.get('retry-after', '').strip()
    if value.isdigit() and len(value) <= 10:
        return max(60, int(value))
    try:
        return max(60, parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        return 60


class FallbackReader(LocalReader):
    """Only regular, online opens in the separate personal process can reach ODP."""

    requires_pairing = True

    def __init__(self, cache: Cache, provider: Resolver):
        super().__init__(cache, provider)
        self._lock = Lock()
        self._blocked_until = 0.0

    def google(self, key: str) -> sources.Download:
        with self._lock:
            if time.monotonic() < self._blocked_until:
                raise OSError('Google cooldown')
        try:
            return self.fetch(key, 'html')
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (403, 429, 503):
                with self._lock:
                    self._blocked_until = max(self._blocked_until, time.monotonic()+cooldown(exc.response))
            raise

    def open(self, value: str, mode: str = 'open') -> dict:
        generation = self.provider.generation() if isinstance(self.provider, Controls) else None
        key = sources.identifier(value)
        with jobs.job(('open', sources.number(key))), self.cache.guard():
            old = self.cache.find(key)
            if old:
                key = old['edition']
            if self.offline or mode == 'cached' or (mode == 'open' and old and old.get('text')):
                if old and 'xml' in old:
                    if old['text']['version'].startswith(VERSION) and self.intact(old):
                        self.cache.record_open(key, True)
                        return self.describe(old, {})
                    if self.offline or mode == 'cached':
                        raise LookupError('Verified XML unavailable offline')
                else:
                    return Reader(self.cache, offline=True).open(key, 'cached')
            if shutil.disk_usage(self.cache.blobs).free < 2 * 1024**3:
                raise OSError('Local storage reserve reached')
            with ThreadPoolExecutor(max_workers=1) as pool:
                pdf = pool.submit(self.fetch, key, 'pdf')
                if mode == 'retry' and old and self.intact(old):
                    state = self.status(old)
                    if (state['text'] == state['metadata'] == 'ready'
                            and (state['pdf'] == 'missing' or state['drawings'] in ('missing', 'review'))):
                        candidate = {k:v for k,v in old.items() if k not in (
                            'revision', 'preview', 'pdf_issue', 'pdf', 'drawings')}
                        errors = self.attach_pdf(candidate, pdf, mode)
                        return self.commit_candidate(old, candidate, errors)
                return self.resolve(key, mode, old, pdf, generation)

    def intact(self, record: dict) -> bool:
        return self.previous_intact(record) and (
            'xml' not in record or self.cache.read(record['xml']['sha256']) is not None)

    def resolve(self, key: str, mode: str, old: dict | None, pdf: Future[sources.Download],
                generation: int | None) -> dict:
        # Stage the primary result so a partial response cannot overwrite a good XML revision.
        stage = MemoryCache()
        received = None

        def fetch(identifier: str, kind: str) -> sources.Download:
            nonlocal received
            if kind == 'pdf':
                return pdf.result()
            received = self.google(identifier)
            return received

        try:
            errors = Reader(stage, fetch).open(key)['errors']
        except Unresolved as exc:
            errors = exc.args[0]
        record = stage.find(key)
        date = (old or {}).get('metadata', {}).get('publication_date')
        published = (record or {}).get('metadata', {}).get('publication_date')
        if date and published and date != published:
            return self.retain(old, {'html': 'publication_date_conflict'})
        if received and 'html' in errors:
            # A missing identifier can be a block page. A stated, rejected identity
            # is a conflict. Never follow its links or use it to choose a related edition.
            try:
                page = html.fromstring(received.data, parser=html.HTMLParser(no_network=True))
            except (etree.LxmlError, ValueError):
                pass
            else:
                if page.xpath('//dd[@itemprop="publicationNumber"][normalize-space()]'):
                    return self.retain(old, {'html': 'identity_conflict'})

        if record and 'text' in record and usable_text(json.loads(stage.objects[record['text']['sha256']])):
            return self.commit_candidate(old, record, errors, stage)

        # Pin any resolved edition (including an independently verified PDF).
        target = record['edition'] if record else key
        try:
            controls = self.provider if isinstance(self.provider, Controls) else None
            source = (controls.resolve(target, expected=generation) if controls
                      else self.provider.resolve(target))
            if (target not in (source.document.edition, sources.number(source.document.edition))
                    or (published or date) and source.metadata['publication_date'] != (published or date)):
                raise Conflict()
            if controls is not None:
                assert generation is not None
                with controls.staging():
                    pending = MemoryCache()
                    candidate, issues = LocalReader(pending, controls).xml_record(source, pdf, mode)
                    candidate['text']['version'] += ':google-fallback'
                    return controls.publish(generation,
                        lambda: self.commit_candidate(old, candidate, issues, pending))
        except (Missing, Unavailable, Conflict) as exc:
            errors['odp'] = ('no_xml' if isinstance(exc, Missing) else
                             'conflict' if isinstance(exc, Conflict) else 'unavailable')
            if not record or (old and old.get('text') and self.intact(old)):
                return self.retain(old, errors)
            return self.commit_candidate(old, record, errors, stage)
        candidate, issues = self.xml_record(source, pdf, mode)
        candidate['text']['version'] += ':google-fallback'
        return self.commit_candidate(old, candidate, issues)

    def retain(self, old: dict | None, errors: dict) -> dict:
        if old and self.intact(old):
            return self.describe(old, dict(errors, refresh='previous_revision_retained'))
        raise Unresolved(errors)

    def commit_candidate(self, old: dict | None, record: dict, errors: dict,
                         stage: MemoryCache | None = None) -> dict:
        if old and self.intact(old):
            status = self.status(record)
            if any(state in ('ready','confirmed_absent') and status[k] != state
                   for k,state in self.status(old).items()):
                return self.retain(old, errors)
        if stage:
            for data in stage.objects.values():
                self.cache.put(data)
        record.pop('revision', None)
        record['revision'] = self.cache.publish(record)
        self.cache.record_open(record['edition'], False)
        return self.describe(record, errors)


def main() -> None:
    if sys.argv[1:] not in ([], ['--with-odp']) or not sys.stdin.isatty() or not sys.stdout.isatty() or any(
            k in os.environ for k in ('PATENT_READER_ACCESS_DB','PATENT_READER_ORIGIN','PATENT_READER_OFFLINE')):
        raise SystemExit('Run Fallback.command in Terminal. Use --with-odp only for an authorized personal session.')
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    warnings.simplefilter('error', getpass.GetPassWarning)
    os.umask(0o077)
    if not (WEB/'index.html').is_file():
        raise SystemExit('Build the fallback frontend first. See LOCAL_API.md.')
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    if HOME.is_symlink() or HOME.stat().st_uid != os.getuid() or HOME.stat().st_mode & 0o077:
        raise SystemExit('The fallback folder must be private to the current user.')
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(('127.0.0.1', PORT))
        listener.listen()
        print('Personal localhost only. Fallback starts disabled.')
        if '--with-odp' in sys.argv:
            print('When enabled, Google failures send publication numbers to the personal ODP account.')
            controls = Controls(HOME/'limits.sqlite3', getpass.getpass('Personal ODP key (hidden): '))
        else:
            controls = Controls(HOME/'limits.sqlite3')
        operator = Operator(controls, PORT)
        app = local_app(FallbackReader(Cache(HOME/'cache'), controls), dist=WEB, operator=operator)
        print('Private links expire in 10 minutes. Do not share. Control-C stops both sessions.')
        print('Reader:', operator.reader.issue('/pair'))
        print('Administrator:', operator.admin.issue(PATH), flush=True)
        config = uvicorn.Config(app, access_log=False, proxy_headers=False, lifespan='on', log_level='warning')
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit('Reader stopped: '+type(exc).__name__) from None
